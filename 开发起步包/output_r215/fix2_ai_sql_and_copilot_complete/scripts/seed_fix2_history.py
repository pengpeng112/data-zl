# -*- coding: utf-8 -*-
"""FIX2 实拍辅助：向隔离演示库插 1 条 ai_sql_generate 历史演示行（幂等删除重插）。

仅用于 data_asset_test 隔离库实拍演示历史回填按钮；硬校验库名，防误连生产。
"""
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]  # .../output_r215/fix2_ai_sql_and_copilot_complete/scripts -> repo root
sys.path.insert(0, str(REPO / "backend"))

from app.core.db import SessionLocal  # noqa: E402
from app.models.ai_collab import AiToolCall  # noqa: E402

DEMO_SHA = "fix2-demo-history"


def main() -> None:
    url = os.environ.get("APP_DB_URL", "")
    if "data_asset_test" not in url:
        raise SystemExit("refuse: APP_DB_URL must point at data_asset_test (isolated demo db)")

    db = SessionLocal()
    try:
        old = (
            db.query(AiToolCall)
            .filter(AiToolCall.tool_name == "ai_sql_generate")
            .filter(AiToolCall.request["question_sha256"].as_string() == DEMO_SHA)
            .all()
        )
        for row in old:
            db.delete(row)
        db.add(
            AiToolCall(
                session_key="ai-sql:platform-admin",
                tool_name="ai_sql_generate",
                request={
                    "question_summary": "按离院方式统计病案首页人次，限制 100 行",
                    "question_sha256": DEMO_SHA,
                    "system_code": "DATA_CENTER",
                    "source_code": None,
                    "dialect": "oracle",
                    "selected_tables": ["R1.VISITS"],
                    "auto_selected": False,
                    "context_digest": {"tables": 1, "relations": 0, "value_domains": 3, "payload_bytes": 2048},
                },
                response_summary="fix2 demo history row (generated=0 chars; blocked=False)",
            )
        )
        db.commit()
        remain = (
            db.query(AiToolCall)
            .filter(AiToolCall.request["question_sha256"].as_string() == DEMO_SHA)
            .count()
        )
        print(json.dumps({"ok": True, "db": "data_asset_test", "rows": remain}))
    finally:
        db.close()


if __name__ == "__main__":
    main()
