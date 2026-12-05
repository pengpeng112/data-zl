# -*- coding: utf-8 -*-
"""223-R4 S4.1 补充：账号态启停动作（每晚报 24 里的另一部分）只读脱敏分解。"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.services.identity_sync_orchestrator import select_account_state_actions  # noqa: E402

OUT = Path("/tmp/r224/r4/out")
OUT.mkdir(parents=True, exist_ok=True)
DIGITS = re.compile(r"\d")


def mask(s):
    s = str(s or "")
    return DIGITS.sub("*", s)[:16] if len(s) > 4 else "***"


db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
res = select_account_state_actions(db)
db.rollback()
keys = {k: (len(v) if isinstance(v, list) else v) for k, v in res.items() if not isinstance(v, dict)}
print("result_counts:", json.dumps(keys, ensure_ascii=False, default=str))
dis = res.get("disables") or []
rows = []
for d in dis:
    rows.append({
        "person_masked": mask(d.get("person_code") or d.get("emp_no")),
        "action": d.get("action"),
        "targets": d.get("retry_targets") or d.get("targets") or sorted(set(d.get("done_targets") or set()) | set(d.get("retry_targets") or set())),
        "safe_fields": sorted(k for k in d.keys() if k in ("action", "rule_version", "transition_seq", "reason_code", "desired_state")),
    })
(OUT / "account_state_actions_masked.json").write_text(
    json.dumps({"counts": keys, "disables_masked": rows}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("disables=%d by_action=%s" % (len(dis), dict(Counter((r["action"] or "?") for r in rows))))
for r in rows:
    print(" ", r["person_masked"], r["action"], r["targets"], r["safe_fields"])
