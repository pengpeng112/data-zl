"""105 平台补丁回归：Oracle 字符时间列、DATE 指纹、PG 引号/别名。"""
import datetime as dt
import unittest

from app.services.reporting_pipeline.readback_types import ColumnMeta, _encode_for_hash
from app.services.reporting_pipeline.source_factory import (
    OracleProjectionQueryBuilder,
    PgProjectionQueryBuilder,
    _oracle_outer_name,
)
from app.services.reporting_pipeline.target_factory import OracleTargetConnection


class _Cursor:
    def __init__(self, log):
        self.log = log
        self.description = []

    def execute(self, sql, params=None):
        self.log.append((sql, params))

    def executemany(self, sql, rows):
        self.log.append((sql, rows))

    def fetchall(self):
        return [("SYSTEM_TIME",)]

    def close(self):
        pass


class _Conn:
    def __init__(self):
        self.log = []

    def cursor(self):
        return _Cursor(self.log)


class TestOracleCharTimeBinding(unittest.TestCase):
    def test_insert_formats_datetime_for_varchar_column(self):
        conn = _Conn()
        target = OracleTargetConnection(lambda: conn)
        target.insert_rows(
            "DBOPER.EMR_DEATH_RECORD",
            ["ID", "SYSTEM_TIME"],
            [{"ID": "1", "SYSTEM_TIME": dt.datetime(2026, 11, 16, 7, 15, 1)}],
        )
        dml = [x for x in conn.log if x[0].startswith("INSERT")][-1]
        self.assertEqual(dml[1][0]["system_time"], "2026-11-16 07:15:01")
        self.assertIsInstance(dml[1][0]["system_time"], str)

    def test_alter_session_runs_before_transaction(self):
        conn = _Conn()
        target = OracleTargetConnection(lambda: conn)
        target.begin()
        self.assertIn("NLS_DATE_FORMAT", conn.log[0][0])
        self.assertIn("SET TRANSACTION", conn.log[1][0])


class TestReadbackDateFingerprint(unittest.TestCase):
    def test_plain_date_does_not_use_sep(self):
        meta = ColumnMeta("D", "DATE")
        self.assertEqual(_encode_for_hash(dt.date(2026, 1, 2), meta), b"\x00T2026-01-02")


class _F:
    def __init__(self, src, tgt):
        self.source_expression = src
        self.target_column = tgt
        self.name = tgt


class _Spec:
    canonical_table = "EMR_BLOOD_DIALY_ORDER"
    source_object = "public.v_EMR_BLOOD_DIALY_ORDER"
    projection = [_F("USAGE", "USAGE_"), _F("ID", "ID")]
    anchor_column = "ORDER_DATE"
    stable_key = ["ID"]


class TestPgProjection(unittest.TestCase):
    def test_quotes_mixed_case_and_alias(self):
        from app.services.reporting_pipeline.planner import TimeWindow
        start = dt.datetime(2026, 11, 1, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        sql, _ = PgProjectionQueryBuilder(_Spec())(
            TimeWindow(start, start + dt.timedelta(days=1)), None, 100)
        self.assertIn('FROM "public"."v_EMR_BLOOD_DIALY_ORDER"', sql)
        self.assertIn('"USAGE" AS "USAGE_"', sql)
        self.assertIn('"ORDER_DATE" >= %s', sql)


class TestOracleOuterName(unittest.TestCase):
    def test_folds_expression_alias_in_outer_select(self):
        from app.services.reporting_pipeline.planner import TimeWindow

        self.assertEqual(_oracle_outer_name("DATETIME AS VISIT_DATE"), "VISIT_DATE")
        self.assertEqual(_oracle_outer_name("NULL as EXTRA_COL"), "EXTRA_COL")
        self.assertEqual(_oracle_outer_name("ID"), "ID")

        class _OraSpec:
            canonical_table = "EMR_OUTPATIENT_RECIPE_ITEM"
            source_object = "ODS.V_EMR_OUTPATIENT_RECIPE_ITEM"
            projection = [
                _F("ID", "ID"),
                _F("DATETIME AS VISIT_DATE", "VISIT_DATE"),
            ]
            anchor_column = "DATETIME"
            stable_key = ["ID"]

        start = dt.datetime(2026, 11, 16, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        sql, _ = OracleProjectionQueryBuilder(_OraSpec())(
            TimeWindow(start, start + dt.timedelta(days=1)), None, 100
        )
        self.assertTrue(sql.startswith("SELECT ID, VISIT_DATE FROM (SELECT ID, DATETIME AS VISIT_DATE FROM"))


if __name__ == "__main__":
    unittest.main()
