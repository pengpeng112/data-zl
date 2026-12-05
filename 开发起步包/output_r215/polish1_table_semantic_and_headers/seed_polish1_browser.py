# -*- coding: utf-8 -*-
"""PKG-POLISH-1 浏览器演示 seed（本包专属，幂等，仅隔离库）。

硬断言 data_asset_test。产出（单系统 DATA_CENTER，避免图邻居端点多物理端点 409）：
- R1.VISITS/EXAM_MASTER/EXAM_REPORT 三表（含中文表名/业务描述/include_status/review_status）；
- 字段中文治理成果：column_name_cn / business_desc_cn / value_desc_cn / is_sensitive；
- 结构化四元组关系（from_table/to_table 满串留空——正是旧代码误算 0 的场景）；
- DISCHARGE_DISPOSITION confirmed 值域（4=非医嘱离院 5=死亡）。
用法（Git Bash dev_env 同进程）：
  backend/.venv/Scripts/python.exe 开发起步包/output_r215/polish1_table_semantic_and_headers/seed_polish1_browser.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal, engine  # noqa: E402
from app.models.asset import AssetColumn, AssetRelation, AssetTable  # noqa: E402
from app.models.asset_system import AssetDataSource, AssetSystem  # noqa: E402
from app.models.value_domain import AssetColumnValueDomain  # noqa: E402

db_name = engine.url.database
assert db_name == "data_asset_test", f"非隔离测试库，拒绝执行：{db_name}"

SYSTEM = "DATA_CENTER"
SOURCE = "ods_polish1"

TABLES = {
    "VISITS": {
        "cn": "病案首页",
        "desc": "住院病案首页主表，记录一次住院的离院方式、费用与诊断汇总",
        "pk": "PATIENT_ID,VISIT_ID",
        "columns": {
            "PATIENT_ID": ("患者编号", "全院唯一患者主索引", None, True),
            "VISIT_ID": ("就诊次数", "同患者第 N 次住院", None, False),
            "DISCHARGE_DISPOSITION": ("离院方式", None, "4=非医嘱离院；5=死亡（2025-05 起）", False),
            "DEATH_DATE_TIME": ("死亡时间", None, None, False),
        },
    },
    "EXAM_MASTER": {
        "cn": "检查主记录",
        "desc": "检查/检验申请主记录，EXAM_CLASS 存中文（CT/磁共振）",
        "pk": "EXAM_NO",
        "columns": {
            "EXAM_NO": ("检查号", "检查唯一业务键", None, False),
            "EXAM_CLASS": ("检查类别", None, "存中文：CT、磁共振等，勿 join 字典码", False),
        },
    },
    "EXAM_REPORT": {
        "cn": "检查报告",
        "desc": "检查报告正文；无 PATIENT_ID，必须经 EXAM_NO 关联检查主记录",
        "pk": "EXAM_NO",
        "columns": {
            "EXAM_NO": ("检查号", "关联 EXAM_MASTER.EXAM_NO", None, False),
        },
    },
}

# 结构化四元组关系：from_table/to_table 满串留空（旧代码只匹配满串 → 误算 0）
RELS = [
    ("VISITS", "PATIENT_ID+VISIT_ID", "EXAM_MASTER", "PATIENT_ID+VISIT_ID",
     "R1.VISITS.PATIENT_ID = R1.EXAM_MASTER.PATIENT_ID AND R1.VISITS.VISIT_ID = R1.EXAM_MASTER.VISIT_ID", "N:1"),
    ("EXAM_MASTER", "EXAM_NO", "EXAM_REPORT", "EXAM_NO",
     "R1.EXAM_MASTER.EXAM_NO = R1.EXAM_REPORT.EXAM_NO", "1:N"),
]


def main() -> None:
    db = SessionLocal()
    try:
        if not db.scalar(select(AssetSystem.id).where(AssetSystem.system_code == SYSTEM)):
            db.add(AssetSystem(system_code=SYSTEM, system_name_cn="数据中心", system_type="ODS", status="active"))
        if not db.scalar(select(AssetDataSource.id).where(
                AssetDataSource.system_code == SYSTEM, AssetDataSource.source_code == SOURCE)):
            db.add(AssetDataSource(system_code=SYSTEM, source_code=SOURCE,
                                   source_name_cn="POLISH1演示ODS", db_type="oracle", enabled=True,
                                   write_policy="readonly"))
        db.commit()

        for tname, meta in TABLES.items():
            row = db.scalar(select(AssetTable).where(
                AssetTable.system_code == SYSTEM, AssetTable.schema_name == "R1",
                AssetTable.table_name == tname))
            if not row:
                row = AssetTable(system_code=SYSTEM, source_code=SOURCE, schema_name="R1",
                                 table_name=tname, namespace_name=None)
                db.add(row)
            row.table_name_cn = meta["cn"]
            row.business_desc_cn = meta["desc"]
            row.pk = meta["pk"]
            row.domain = "病案"
            row.include_status = "included"
            row.review_status = "reviewed"
            row.column_count = len(meta["columns"])
            row.comment = meta["desc"]
            db.commit()

            for col, (cn, business, value, sensitive) in meta["columns"].items():
                crow = db.scalar(select(AssetColumn).where(
                    AssetColumn.system_code == SYSTEM, AssetColumn.schema_name == "R1",
                    AssetColumn.table_name == tname, AssetColumn.column_name == col))
                if not crow:
                    crow = AssetColumn(system_code=SYSTEM, source_code=SOURCE, schema_name="R1",
                                       table_name=tname, column_name=col, namespace_name=None,
                                       column_id=list(meta["columns"]).index(col) + 1,
                                       data_type="VARCHAR2", nullable="Y")
                    db.add(crow)
                crow.column_name_cn = cn
                crow.business_desc_cn = business
                crow.value_desc_cn = value
                crow.is_sensitive = sensitive
            db.commit()

        for ft, fc, tt, tc, cond, card in RELS:
            rel = db.scalar(select(AssetRelation).where(
                AssetRelation.from_system_code == SYSTEM,
                AssetRelation.from_schema_name == "R1", AssetRelation.from_table_name == ft,
                AssetRelation.from_columns == fc,
                AssetRelation.to_schema_name == "R1", AssetRelation.to_table_name == tt,
                AssetRelation.to_columns == tc))
            if not rel:
                rel = AssetRelation(from_table=None, to_table=None)
                db.add(rel)
            rel.from_system_code = SYSTEM
            rel.from_source_code = SOURCE
            rel.from_schema_name = "R1"
            rel.from_table_name = ft
            rel.from_columns = fc
            rel.to_system_code = SYSTEM
            rel.to_source_code = SOURCE
            rel.to_schema_name = "R1"
            rel.to_table_name = tt
            rel.to_columns = tc
            rel.join_condition = cond
            rel.cardinality = card
            rel.relation_layer = "formal"
            rel.validation_status = "validated"
            rel.confidence = "A"
        db.commit()

        for code_v, meaning, kind in (
            ("4", "非医嘱离院", "enum"),
            ("5", "死亡", "enum"),
            ("1", "医嘱离院", "enum"),
        ):
            vd = db.scalar(select(AssetColumnValueDomain.id).where(
                AssetColumnValueDomain.system_code == SYSTEM,
                AssetColumnValueDomain.schema_name == "R1",
                AssetColumnValueDomain.table_name == "VISITS",
                AssetColumnValueDomain.column_name == "DISCHARGE_DISPOSITION",
                AssetColumnValueDomain.code == code_v))
            if not vd:
                db.add(AssetColumnValueDomain(
                    system_code=SYSTEM, source_code=SOURCE, schema_name="R1",
                    table_name="VISITS", column_name="DISCHARGE_DISPOSITION",
                    code=code_v, meaning=meaning, domain_kind=kind,
                    status="confirmed", conflict_status="none"))
        db.commit()

        n_tables = len(db.scalars(select(AssetTable.id).where(
            AssetTable.system_code == SYSTEM, AssetTable.schema_name == "R1")).all())
        n_rels = len(db.scalars(select(AssetRelation.id).where(
            AssetRelation.from_system_code == SYSTEM,
            AssetRelation.from_schema_name == "R1")).all())
        n_vd = len(db.scalars(select(AssetColumnValueDomain.id).where(
            AssetColumnValueDomain.system_code == SYSTEM)).all())
        print(json.dumps({"ok": True, "db": db_name, "tables_R1": n_tables,
                          "structured_relations": n_rels, "value_domains": n_vd},
                         ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()
