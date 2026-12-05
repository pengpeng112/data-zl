# -*- coding: utf-8 -*-
"""PKG-DAY2-PRO 浏览器演示 seed（本包专属，幂等，仅隔离库）。

硬断言 data_asset_test；不修改 213 历史证据。产出：
DATA_CENTER 与 DC 两系统（页面默认 DATA_CENTER，pytest fixture 用 DC）
+ R1 三表 + formal 关系 + confirmed 值域（双系统各一份）。
用法（Git Bash dev_env 同进程）：
  backend/.venv/Scripts/python.exe 开发起步包/output_r215/day2_ai_sql_pro/tests/seed_day2_browser.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal, engine  # noqa: E402
from app.models.asset import AssetColumn, AssetRelation, AssetTable  # noqa: E402
from app.models.asset_system import AssetDataSource, AssetSystem  # noqa: E402
from app.models.value_domain import AssetColumnValueDomain  # noqa: E402

db_name = engine.url.database
assert db_name == "data_asset_test", f"非隔离测试库，拒绝执行：{db_name}"

SYSTEMS = ("DATA_CENTER", "DC")


def main() -> None:
    db = SessionLocal()
    try:
        for code in SYSTEMS:
            src = "ods_a" if code == "DC" else "ods_dc"  # source_code 全局唯一
            if not db.scalar(select(AssetSystem.id).where(AssetSystem.system_code == code)):
                db.add(AssetSystem(system_code=code, system_name_cn="数据中心", status="active"))
            if not db.scalar(select(AssetDataSource.id).where(
                    AssetDataSource.system_code == code, AssetDataSource.source_code == src)):
                db.add(AssetDataSource(system_code=code, source_code=src,
                                       source_name_cn="ODS-" + code, db_type="oracle"))
        db.commit()

        tables = {
            "VISITS": ("病案首页", {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数",
                                   "DISCHARGE_DISPOSITION": "离院方式",
                                   "DISCHARGE_DATE_TIME": "出院时间"}, "PATIENT_ID,VISIT_ID"),
            "EXAM_MASTER": ("检查主记录", {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数",
                                          "EXAM_NO": "检查号", "EXAM_CLASS": "检查类别"}, "EXAM_NO"),
            "EXAM_REPORT": ("检查报告", {"EXAM_NO": "检查号"}, "EXAM_NO"),
        }
        for code in SYSTEMS:
            for table, (cn, columns, pk) in tables.items():
                if not db.scalar(select(AssetTable.id).where(
                        AssetTable.system_code == code, AssetTable.schema_name == "R1",
                        AssetTable.table_name == table)):
                    db.add(AssetTable(system_code=code, source_code=("ods_a" if code == "DC" else "ods_dc"), schema_name="R1",
                                      table_name=table, table_name_cn=cn, pk=pk, domain="demo"))
                for col, col_cn in columns.items():
                    if not db.scalar(select(AssetColumn.id).where(
                            AssetColumn.system_code == code, AssetColumn.schema_name == "R1",
                            AssetColumn.table_name == table, AssetColumn.column_name == col)):
                        db.add(AssetColumn(system_code=code, source_code=("ods_a" if code == "DC" else "ods_dc"),
                                           schema_name="R1", table_name=table,
                                           column_name=col, column_name_cn=col_cn))
            db.commit()
            rels = [
                ("VISITS", "EXAM_NO", "EXAM_MASTER", "EXAM_NO",
                 "R1.VISITS.EXAM_NO = R1.EXAM_MASTER.EXAM_NO"),
                ("VISITS", "PATIENT_ID+VISIT_ID", "EXAM_MASTER", "PATIENT_ID+VISIT_ID",
                 "R1.VISITS.PATIENT_ID = R1.EXAM_MASTER.PATIENT_ID AND R1.VISITS.VISIT_ID = R1.EXAM_MASTER.VISIT_ID"),
                ("EXAM_MASTER", "EXAM_NO", "EXAM_REPORT", "EXAM_NO",
                 "R1.EXAM_MASTER.EXAM_NO = R1.EXAM_REPORT.EXAM_NO"),
            ]
            for ft, fc, tt, tc, cond in rels:
                if not db.scalar(select(AssetRelation.id).where(
                        AssetRelation.from_system_code == code,
                        AssetRelation.to_system_code == code,
                        AssetRelation.from_table_name == ft,
                        AssetRelation.to_table_name == tt,
                        AssetRelation.from_columns == fc, AssetRelation.to_columns == tc)):
                    db.add(AssetRelation(
                        from_system_code=code, to_system_code=code,
                        from_source_code=("ods_a" if code == "DC" else "ods_dc"), to_source_code=("ods_a" if code == "DC" else "ods_dc"),
                        from_schema_name="R1", from_table_name=ft, from_columns=fc,
                        to_schema_name="R1", to_table_name=tt, to_columns=tc,
                        join_condition=cond, relation_layer="formal",
                        validation_status="validated", cardinality="1:N"))
            db.commit()
            for code_v, meaning in (("1", "医嘱离院"), ("4", "非医嘱离院"), ("5", "死亡")):
                if not db.scalar(select(AssetColumnValueDomain.id).where(
                        AssetColumnValueDomain.system_code == code,
                        AssetColumnValueDomain.schema_name == "R1",
                        AssetColumnValueDomain.table_name == "VISITS",
                        AssetColumnValueDomain.column_name == "DISCHARGE_DISPOSITION",
                        AssetColumnValueDomain.code == code_v)):
                    db.add(AssetColumnValueDomain(
                        system_code=code, source_code=("ods_a" if code == "DC" else "ods_dc"), schema_name="R1",
                        table_name="VISITS", column_name="DISCHARGE_DISPOSITION",
                        code=code_v, meaning=meaning, status="confirmed",
                        conflict_status="none"))
            db.commit()

        n = {}
        n["systems"] = len(db.scalars(select(AssetSystem.system_code)).all())
        n["tables_R1"] = len(db.scalars(select(AssetTable.id).where(
            AssetTable.system_code.in_(SYSTEMS), AssetTable.schema_name == "R1")).all())
        n["relations"] = len(db.scalars(select(AssetRelation.id).where(
            AssetRelation.from_system_code.in_(SYSTEMS))).all())
        n["value_domains"] = len(db.scalars(select(AssetColumnValueDomain.id).where(
            AssetColumnValueDomain.system_code.in_(SYSTEMS))).all())
        print(json.dumps({"ok": True, "db": db_name, **n}, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()
