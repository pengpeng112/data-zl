"""S117/S121/S124 生产容错补丁回归：行级规则、SAVEPOINT 跳过、熔断、版本账排除与规则加载。"""
from __future__ import annotations

import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.reporting_pipeline.apply_port import (
    ApplyPlan,
    ApplyPort,
    ApplyRequest,
    ApplyResult,
    InMemoryVersionRegistry,
    TargetCommitCredential,
    VersionGuard,
    VersionScope,
)
from app.services.reporting_pipeline import contracts as c
from app.services.reporting_pipeline.contracts import ContractViolation
from app.services.reporting_pipeline.production_runtime import _load_dboper_check_rules
from app.services.reporting_pipeline.quality import (
    ModIntRule,
    PrecisionRule,
    QualityService,
    QUARANTINED,
    RangeRule,
    RegexRule,
    VALID,
)
from app.services.reporting_pipeline.readback_types import ColumnMeta
from app.services.reporting_pipeline.target_executor import (
    ExecutorTargetConfig,
    FakeTargetConnection,
    SqlTargetApplyExecutor,
)
from app.services.reporting_pipeline.target_factory import OracleTargetConnection


class _BadRowError(RuntimeError):
    def __init__(self, msg: str, ora_code: str = "ORA-02290", column: str = "COL1"):
        super().__init__(msg)
        self.ora_code = ora_code
        self.column = column


def _make_request(rows: list[dict]) -> ApplyRequest:
    manifest = c.BatchManifest(
        batch_id="b-s121",
        attempt_id="a-1",
        task_id="T_TEST",
        config_version="v1",
        definition_fingerprint=None,
        source_identity="s",
        window_fingerprint="win:2026-12-16/2026-12-17",
        source_visibility_cutoff="cut",
        rows=c.RowClassification(source_read_rows=len(rows), valid=len(rows)),
        pagination_complete=True,
        end_reason=c.EndReason.WINDOW_COMPLETE,
        shard_count=1,
        file_count=1,
        total_bytes=128,
        schema_version="v1",
        type_contract_version="t1",
        payload_sha256="0" * 64,
    )
    return ApplyRequest(
        manifest=manifest,
        quality_verified=True,
        approval_ref="OPR-TEST-S121",
        executor_id="sql-target-apply-1",
        target_object="10.10.8.74:1521/orcl.DBOPER.T_TEST",
        allowed_operations=("INSERT", "UPDATE"),
        idempotency_key_columns=("ID",),
        rows=tuple(rows),
        column_meta={
            "ID": ColumnMeta("ID", "VARCHAR2"),
            "VAL": ColumnMeta("VAL", "VARCHAR2"),
        },
        mode="MERGE",
        row_version_evidences={(r["ID"],): f"fp-{r['ID']}" for r in rows},
    )


class TestS121QualityRules(unittest.TestCase):
    def _svc(self) -> QualityService:
        return QualityService(group_key_columns=("ID",))

    def test_range_regex_modint_and_oracle_rounding(self):
        svc = self._svc()
        rows = [
            # 0: 全合法（含 Oracle ROUND_HALF_UP 小数舍入）
            {"ID": "1", "AGE_M": "05", "SCORE": Decimal("99.5"), "ZIP": "250000", "SN": 3, "AMT": Decimal("999.994")},
            # 1: lexical BETWEEN '0' AND '11' 命中字典序越界 '2' > '11'
            {"ID": "2", "AGE_M": "2", "SCORE": Decimal("10"), "ZIP": "250000", "SN": 1, "AMT": Decimal("1.0")},
            # 2: Regex 失败
            {"ID": "3", "AGE_M": "01", "SCORE": Decimal("10"), "ZIP": "ABC", "SN": 1, "AMT": Decimal("1.0")},
            # 3: ModInt 非正整数
            {"ID": "4", "AGE_M": "01", "SCORE": Decimal("10"), "ZIP": "250000", "SN": Decimal("1.5"), "AMT": Decimal("1.0")},
            # 4: NUMBER(5,2) 舍入后 1000.00 >= 10^3 越界
            {"ID": "5", "AGE_M": "01", "SCORE": Decimal("10"), "ZIP": "250000", "SN": 2, "AMT": Decimal("999.995")},
        ]
        out = svc.verify(
            rows,
            rules=[
                RangeRule(column="AGE_M", min_val="0", max_val="11", lexical=True),
                RangeRule(column="SCORE", min_val=0, max_val=100, lexical=False),
                RegexRule(column="ZIP", pattern=r"^[0-9]{6}$"),
                ModIntRule(column="SN"),
                PrecisionRule(column="AMT", precision=5, scale=2),
            ],
            known_parent_keys={(str(i),) for i in range(1, 6)},
        )
        self.assertEqual(out.classifications[0], VALID)
        self.assertEqual(out.classifications[1], QUARANTINED)
        self.assertEqual(out.classifications[2], QUARANTINED)
        self.assertEqual(out.classifications[3], QUARANTINED)
        self.assertEqual(out.classifications[4], QUARANTINED)


class TestS121SavepointResilient(unittest.TestCase):
    def test_oracle_savepoint_skips_whitelist_bad_row_and_commits_good_rows(self):
        class _FakeOraCursor:
            def __init__(self, log: list):
                self.log = log
                self.description = []

            def execute(self, sql, params=None):
                self.log.append((sql, params))
                if sql.startswith("INSERT") and isinstance(params, dict) and params.get("id") == "BAD":
                    raise RuntimeError("ORA-02290: check constraint (DBOPER.CK_VAL) violated")

            def executemany(self, sql, rows):
                self.log.append(("MANY", len(rows)))
                if any(r.get("id") == "BAD" for r in rows):
                    raise RuntimeError("ORA-02290: check constraint (DBOPER.CK_VAL) violated")

            def fetchall(self):
                return []

            def close(self):
                pass

        class _FakeOraConn:
            def __init__(self):
                self.log: list = []

            def cursor(self):
                return _FakeOraCursor(self.log)

        raw = _FakeOraConn()
        conn = OracleTargetConnection(lambda: raw)
        affected, skipped = conn.insert_rows_resilient(
            "DBOPER.T_TEST",
            ["ID", "VAL"],
            [{"ID": "OK1", "VAL": "a"}, {"ID": "BAD", "VAL": "x"}, {"ID": "OK2", "VAL": "b"}],
            key_columns=("ID",),
        )
        self.assertEqual(affected, 2)
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0]["key"], ("BAD",))
        self.assertEqual(skipped[0]["ora_code"], "ORA-02290")
        self.assertTrue(any(x[0] == "ROLLBACK TO SAVEPOINT sp_r189_row" for x in raw.log))

    def test_executor_skips_bad_row_and_circuit_breaks_above_20pct(self):
        cfg = ExecutorTargetConfig(
            target_instance="10.10.8.74:1521/orcl",
            tenant="DBOPER",
            table="DBOPER.T_TEST",
            key_columns=("ID",),
            write_columns=("ID", "VAL"),
            receipt_table="DBOPER.ASSET_T1_RECEIPTS",
        )
        # 1) 小样本单行坏行 -> 跳过坏行、提交好行
        conn = FakeTargetConnection()
        conn.row_error_injector = (
            lambda row, op: (_ for _ in ()).throw(_BadRowError("ORA-02290"))
            if row["ID"] == "BAD"
            else None
        )
        ex = SqlTargetApplyExecutor(lambda: conn, cfg, simulation=True)
        rows = [{"ID": "OK1", "VAL": "1"}, {"ID": "BAD", "VAL": "x"}, {"ID": "OK2", "VAL": "2"}]
        plan = ApplyPlan([(("OK1",), "INSERT"), (("BAD",), "INSERT"), (("OK2",), "INSERT")], {})
        res = ex.execute(_make_request(rows), plan)
        self.assertTrue(res.committed)
        self.assertEqual(res.rows_affected, 2)
        self.assertEqual(len(res.skipped_rows), 1)
        self.assertEqual(res.skipped_rows[0]["key"], ("BAD",))
        self.assertIn(("OK1",), conn.rows)
        self.assertIn(("OK2",), conn.rows)
        self.assertNotIn(("BAD",), conn.rows)

        # 2) >=20 行且 >20% 跳行 -> 触发熔断整批回滚
        conn2 = FakeTargetConnection()
        conn2.row_error_injector = (
            lambda row, op: (_ for _ in ()).throw(_BadRowError("ORA-02290"))
            if int(row["ID"]) <= 25
            else None
        )
        ex2 = SqlTargetApplyExecutor(lambda: conn2, cfg, simulation=True)
        rows2 = [{"ID": str(i), "VAL": "v"} for i in range(1, 51)]
        plan2 = ApplyPlan([((str(i),), "INSERT") for i in range(1, 51)], {})
        with pytest.raises(ContractViolation, match="ROW_SKIP_CIRCUIT_BREAKER"):
            ex2.execute(_make_request(rows2), plan2)
        self.assertEqual(conn2.rows, {})
        self.assertEqual(conn2.receipts, {})

    def test_apply_port_excludes_skipped_keys_from_version_ledger(self):
        class _SkipExec:
            executor_id = "sql-target-apply-1"

            def execute(self, request, plan):
                return ApplyResult(
                    committed=True,
                    operation_id="op-skip-1",
                    rows_affected=1,
                    credential=TargetCommitCredential(
                        operation_id="op-skip-1",
                        batch_id=request.manifest.batch_id,
                        manifest_hash=request.manifest.payload_sha256,
                        target_object=request.target_object,
                        scope_summary="MERGE:keys=2",
                        rows_affected=1,
                        committed=True,
                    ),
                    skipped_rows=(
                        {
                            "key": ("BAD",),
                            "op": "INSERT",
                            "ora_code": "ORA-02290",
                            "column": "VAL",
                            "reason": "check",
                        },
                    ),
                )

        reg = InMemoryVersionRegistry()
        port = ApplyPort(
            whitelisted_executors=("sql-target-apply-1",),
            approved_refs={"OPR-TEST-S121"},
            version_guard=VersionGuard(reg),
            enforce_fence=False,
        )
        req = _make_request([{"ID": "OK1", "VAL": "1"}, {"ID": "BAD", "VAL": "x"}])
        port.apply(req, _SkipExec(), {})
        sim_scope = VersionScope("_sim", "_sim", "_sim")
        self.assertEqual(reg.current_version(sim_scope, ("OK1",)), "fp-OK1")
        self.assertIsNone(reg.current_version(sim_scope, ("BAD",)))

    def test_load_dboper_check_rules_and_missing_fallback(self):
        self.assertEqual(_load_dboper_check_rules("/nonexistent/dboper_check_rules_xyz.json"), {})
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rules.json"
            p.write_text(json.dumps({"charset": "gbk", "tables": {"T_TEST": {"checks": []}}}), encoding="utf-8")
            doc = _load_dboper_check_rules(str(p))
            self.assertEqual(doc["charset"], "gbk")
            self.assertIn("T_TEST", doc["tables"])
