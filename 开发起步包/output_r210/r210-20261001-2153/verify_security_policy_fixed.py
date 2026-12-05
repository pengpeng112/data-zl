"""210 S9：策略缺口修复验证（无数据库；对照 audit 期 policy_gap_reproduction.json）。

复跑同一组观察，期望全部反转：
- invalid_label_gateway_allowed      True → False（deny_invalid_policy）
- export_forbidden_label_gateway_allowed True → False（deny_export_forbidden）
- blocked_column_gateway_allowed     True → False（deny_column）
- future_grant_active                True → False（deny_not_yet_valid）
- usage_widening_requires_approval   False → True（change_requires_approval）

输出 fixed_policy_verification.json；不覆盖核查期原始证据。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["APP_ENV"] = "test"
os.environ["APP_DB_URL"] = "postgresql+psycopg://plan193-pure-logic-sentinel/test"
os.environ["APP_TEST_DB_URL"] = os.environ["APP_DB_URL"]

from app.models.dataset import AssetDsClassification, AssetDsGrant
from app.services import dataset_security as sec


class FakeScalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


class FakeSession:
    def __init__(self, classifications, grants):
        self._cls = classifications
        self._grants = grants

    def scalars(self, stmt):
        txt = str(stmt)
        if "asset_ds_classifications" in txt:
            return FakeScalars(self._cls)
        if "asset_ds_grants" in txt:
            return FakeScalars(self._grants)
        return FakeScalars([])


def main() -> None:
    now = datetime.now(timezone.utc)
    grant = AssetDsGrant(
        principal="synthetic-user", purpose_code="research",
        resource_type="dataset_version", resource_ref="dataset:SYNTH:1",
        status="active", operations=["read", "export", "train"],
        legal_basis_ref="synthetic-basis", approved_by="synthetic-reviewer",
        valid_from=now + timedelta(days=1), valid_until=now + timedelta(days=2),
        column_scope={"allow": ["allowed_column"]},
        row_scope={"patients": ["SYNTH-P1"]})

    def gateway(labels, operation="read", columns=None):
        cls = AssetDsClassification(
            object_type="dataset_version", object_ref="dataset:SYNTH:1",
            labels=labels, protection_level="P4", status="active", version=1)
        return sec.enforce_read(
            FakeSession([cls], [grant]), "synthetic-user", "research",
            "dataset:SYNTH:1", operation=operation,
            requested_columns=columns, now=now)

    malformed = {"protection_level": "P0", "personal_info": "unknown_enum",
                 "usage_constraints": {"purposes": ["research"]}}
    labels = {"protection_level": "P3", "personal_info": "sensitive_personal",
              "usage_constraints": {"purposes": ["research"], "export_allowed": False}}
    wider = {**labels, "usage_constraints": {
        "purposes": ["research", "external"], "export_allowed": True}}
    observations = {
        "invalid_label_gateway_allowed": gateway(malformed).allowed,
        "invalid_label_decision": gateway(malformed).decision,
        "export_forbidden_label_gateway_allowed": gateway(labels, "export").allowed,
        "export_forbidden_decision": gateway(labels, "export").decision,
        "blocked_column_gateway_allowed": gateway(labels, columns=["forbidden_column"]).allowed,
        "blocked_columns": gateway(labels, columns=["forbidden_column"]).columns_blocked,
        "future_grant_active": sec.grant_active(grant, now=now)[0],
        "future_grant_decision": sec.grant_active(grant, now=now)[1],
        "usage_widening_requires_approval": sec.change_requires_approval(
            sec.resolve_policy(labels), sec.resolve_policy(wider))[0],
    }
    expected = {
        "invalid_label_gateway_allowed": False,
        "export_forbidden_label_gateway_allowed": False,
        "blocked_column_gateway_allowed": False,
        "future_grant_active": False,
        "usage_widening_requires_approval": True,
    }
    all_fixed = all(observations[k] == v for k, v in expected.items())
    result = {
        "status": "FIXED_BEHAVIOR_VERIFIED" if all_fixed else "REGRESSION",
        "database_connections": 0,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "expected": expected,
        "observations": observations,
        "note": "run against 210 S3 fixed dataset_security; original gaps preserved in ../policy_gap_reproduction.json",
    }
    target = Path(__file__).with_name("fixed_policy_verification.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if all_fixed else 1)


if __name__ == "__main__":
    main()
