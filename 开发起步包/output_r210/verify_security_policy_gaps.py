"""Reproduce current policy gaps without database access; not acceptance tests.

Run with backend/.venv/Scripts/python.exe from repository root.
Synthetic policy labels only. Sentinel URLs prevent accidentally importing production DB.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["APP_ENV"] = "test"
os.environ["APP_DB_URL"] = "postgresql+psycopg://plan193-pure-logic-sentinel/test"
os.environ["APP_TEST_DB_URL"] = os.environ["APP_DB_URL"]

from app.models.dataset import AssetDsClassification, AssetDsGrant
from app.services import dataset_security as sec


class FakeSession:
    """Return in-memory objects; SQL expressions are never executed."""

    def __init__(self, classification, grant):
        self.rows = iter([classification, grant])

    def scalar(self, statement):
        return next(self.rows)


def main() -> None:
    now = datetime.now(timezone.utc)
    grant = AssetDsGrant(principal="synthetic-user", purpose_code="research",
                         resource_type="dataset_version", resource_ref="dataset:SYNTH:1",
                         status="active", operations=["read", "export", "train"],
                         legal_basis_ref="synthetic-basis", approved_by="synthetic-reviewer",
                         valid_from=now + timedelta(days=1), valid_until=now + timedelta(days=2),
                         column_scope={"allow": ["allowed_column"]}, row_scope={"patient_ids": ["SYNTH-P1"]})
    def gateway(labels, operation="read", columns=None):
        cls = AssetDsClassification(object_type="dataset_version", object_ref="dataset:SYNTH:1", labels=labels, protection_level="P4", status="active", version=1)
        return sec.enforce_read(FakeSession(cls, grant), "synthetic-user", "research", "dataset:SYNTH:1", operation=operation, requested_columns=columns, now=now)
    malformed = {"protection_level": "P0", "personal_info": "unknown_enum", "usage_constraints": {"purposes": ["research"]}}
    labels = {"protection_level": "P3", "personal_info": "sensitive_personal", "usage_constraints": {"purposes": ["research"], "export_allowed": False}}
    wider = {**labels, "usage_constraints": {"purposes": ["research", "external"], "export_allowed": True}}
    observations = {
        "invalid_label_gateway_allowed": gateway(malformed).allowed,
        "export_forbidden_label_gateway_allowed": gateway(labels, "export").allowed,
        "blocked_column_gateway_allowed": gateway(labels, columns=["forbidden_column"]).allowed,
        "blocked_columns": gateway(labels, columns=["forbidden_column"]).columns_blocked,
        "future_grant_active": sec.grant_active(grant, now=now)[0],
        "usage_widening_requires_approval": sec.downgrade_requires_approval(sec.resolve_policy(labels), sec.resolve_policy(wider)),
    }
    result = {"status": "CURRENT_BEHAVIOR_REPRODUCED", "database_connections": 0, "observed_at": now.isoformat(), "observations": observations, "note": "True allow flags and false approval flag reproduce gaps, not passing security acceptance."}
    target = Path(__file__).with_name("policy_gap_reproduction.json")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
