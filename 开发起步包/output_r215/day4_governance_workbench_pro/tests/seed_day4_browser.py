# -*- coding: utf-8 -*-
"""PKG-DAY4-PRO 浏览器演示 seed（本包专属，幂等，仅隔离库）。

硬断言 data_asset_test。唯一前缀 d4wb。产出：
1. 分类候选 ~36 条：rule_matched（TEG 命中）/undecided（无命中形状）/
   unknown（evidence 缺失）三桶 + 各保护级分布；
2. 值域字段聚类样本：两列多码值（一列含冲突+多来源证据，一列全 pending）；
3. 关系复核草稿三桶样本：safe/caution/risk（列缺失）+ zero_sample JSON +
   反向重复既有关系（结构 dup）；
4. 审批员 B 本地账号 gov-approver-b（角色仅治理审批权限码，非 platform_admin）。
用法（Git Bash dev_env 同进程）：
  backend/.venv/Scripts/python.exe 开发起步包/output_r215/day4_governance_workbench_pro/tests/seed_day4_browser.py
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal, engine  # noqa: E402
from app.models.asset import AssetRelation, AssetRelationReview, AssetTable  # noqa: E402
from app.models.auth import AuthUser  # noqa: E402
from app.models.dataset import AssetDsClassification  # noqa: E402
from app.models.governance_base import AssetRolePermission, AssetUserRole  # noqa: E402
from app.models.value_domain import (  # noqa: E402
    AssetColumnValueDomain,
    AssetColumnValueDomainEvidence,
)
from app.services import auth_service  # noqa: E402

db_name = engine.url.database
assert db_name == "data_asset_test", f"非隔离测试库，拒绝执行：{db_name}"

PREFIX = "d4wb"
B_USER = "gov-approver-b"
B_PASSWORD = "Day4@2026b"

P3 = {"protection_level": "P3", "personal_info": "personal",
      "usage_constraints": {"purposes": ["research"], "export_allowed": True,
                            "training_allowed": True}}
P2 = {"protection_level": "P2", "personal_info": "sensitive_personal",
      "usage_constraints": {"purposes": ["research"], "export_allowed": False,
                            "training_allowed": False}}
P4 = {"protection_level": "P4", "personal_info": "none",
      "usage_constraints": {"purposes": [], "export_allowed": False,
                            "training_allowed": False}}


def seed_classifications(db) -> int:
    n = 0
    specs = []
    for i in range(12):  # rule_matched：TEG 命中（name_signal/domain/comment）
        specs.append((f"table:{PREFIX}:TEG:{i:02d}", P3,
                      {"name_signal": True, "domain": "检验", "comment": "血栓弹力图"}))
    for i in range(12):  # undecided：生成器形状全负
        specs.append((f"table:{PREFIX}:plain:{i:02d}", P4 if i % 3 == 0 else P3,
                      {"name_signal": False, "domain": "", "comment": ""}))
    for i in range(8):  # unknown：evidence 缺失/畸形
        specs.append((f"table:{PREFIX}:dark:{i:02d}", P2,
                      None if i % 2 else ["畸形"]))
    for i in range(4):  # undecided：no_rule_hit 显式
        specs.append((f"table:{PREFIX}:norule:{i:02d}", P3, {"no_rule_hit": True}))
    for ref, labels, ev in specs:
        if db.scalar(select(AssetDsClassification.id).where(
                AssetDsClassification.object_ref == ref,
                AssetDsClassification.status == "active")):
            continue
        db.add(AssetDsClassification(
            object_type="table", object_ref=ref, labels=labels,
            protection_level=labels["protection_level"], status="active",
            version=1, classified_by=f"{PREFIX}-generator", label_source="candidate",
            classification_schema_version="b02_v1",
            object_physical_key={"source_code": "ods_8_216", "schema_name": "HIS",
                                 "table_name": ref.split(":")[-1]},
            evidence=ev))
        n += 1
    return n


def _vd(db, *, column, code, meaning, status="pending", conflict="none"):
    row = db.scalar(select(AssetColumnValueDomain).where(
        AssetColumnValueDomain.system_code == f"{PREFIX}SYS",
        AssetColumnValueDomain.source_code == f"{PREFIX}SRC",
        AssetColumnValueDomain.table_name == f"{PREFIX}_T1",
        AssetColumnValueDomain.column_name == column,
        AssetColumnValueDomain.code == code))
    if row:
        return row, False
    row = AssetColumnValueDomain(
        system_code=f"{PREFIX}SYS", source_code=f"{PREFIX}SRC", schema_name="HIS",
        table_name=f"{PREFIX}_T1", column_name=column, code=code, meaning=meaning,
        domain_kind="enum", status=status, conflict_status=conflict)
    db.add(row)
    db.flush()
    return row, True


def seed_value_domains(db) -> int:
    n = 0
    # 列 DISCHARGE_MODE：3 码值（1 pending 多来源证据 + 1 confirmed + 1 冲突）
    p, created = _vd(db, column="DISCHARGE_MODE", code="1", meaning="医嘱离院")
    if created:
        n += 1
        for st, sample in (("live_probe", 1200), ("dict_table", 1), ("live_probe", 300)):
            db.add(AssetColumnValueDomainEvidence(
                domain_id=p.id, source_type=st, sample_count=sample,
                observed_meaning="医嘱离院", source_system=f"{PREFIX}SYS"))
    c, created = _vd(db, column="DISCHARGE_MODE", code="2", meaning="非医嘱离院",
                     status="confirmed")
    if created:
        n += 1
    x, created = _vd(db, column="DISCHARGE_MODE", code="4", meaning="非医嘱离院（新观测）",
                     conflict="conflicted")
    if created:
        n += 1
        db.add(AssetColumnValueDomainEvidence(
            domain_id=x.id, source_type="cross_system", sample_count=88,
            observed_meaning="死亡", source_system=f"{PREFIX}SYS"))
    # 列 SEX_CODE：2 码值全 pending（干净整列确认演示）
    for code, meaning in (("1", "男"), ("2", "女")):
        _, created = _vd(db, column="SEX_CODE", code=code, meaning=meaning)
        if created:
            n += 1
    return n


def _rev(db, *, ft, fc, tt, tc, vs, ev, note=None):
    exists = db.scalar(select(AssetRelationReview.id).where(
        AssetRelationReview.from_table == ft,
        AssetRelationReview.from_columns == fc,
        AssetRelationReview.to_table == tt,
        AssetRelationReview.to_columns == tc,
        AssetRelationReview.source_evidence == ev))
    if exists:
        return False
    db.add(AssetRelationReview(
        from_table=ft, from_columns=fc, to_table=tt, to_columns=tc,
        join_condition=f"{ft}.{fc.split(',')[0]} = {tt}.{tc.split(',')[0]}",
        validation_status=vs, source_evidence=ev, confidence="B",
        review_note=note, review_status="draft"))
    return True


def seed_relations(db) -> int:
    n = 0
    # 注册表可核实端点：保证 PAT_VISIT / PAT_MASTER_INDEX / LAB_TEST_MASTER 存在
    for schema, table in (("HIS", "PAT_VISIT"), ("HIS", "PAT_MASTER_INDEX"),
                          ("HIS", "LAB_TEST_MASTER")):
        if not db.scalar(select(AssetTable.id).where(
                AssetTable.schema_name == schema, AssetTable.table_name == table)):
            db.add(AssetTable(schema_name=schema, table_name=table,
                              source_code="his_source_10_10_10_15", system_code="HIS",
                              column_count=2, domain="test"))
    # safe：正样本 + 两端注册表可核实
    n += _rev(db, ft="HIS.PAT_VISIT", fc="PATIENT_ID", tt="HIS.PAT_MASTER_INDEX",
              tc="PATIENT_ID", vs="sample_pass", ev=f"{PREFIX} 正样本验证通过")
    # caution：待验证
    n += _rev(db, ft="HIS.LAB_TEST_MASTER", fc="PATIENT_ID,VISIT_ID", tt="HIS.PAT_VISIT",
              tc="PATIENT_ID,VISIT_ID", vs="not_tested", ev=f"{PREFIX} 静态提取未验证")
    # caution：零样本 JSON 信号
    n += _rev(db, ft="HIS.LAB_TEST_MASTER", fc="PATIENT_ID", tt="HIS.PAT_VISIT",
              tc="PATIENT_ID", vs="sample_pass",
              ev='{"zero_sample": true, "validated": false}')
    # risk：列缺失
    n += _rev(db, ft="HIS.PAT_VISIT", fc="", tt="HIS.PAT_MASTER_INDEX",
              tc="PATIENT_ID", vs="sample_pass", ev=f"{PREFIX} 端点列缺失")
    # risk：反向重复（结构 dup）——既有反向关系
    if not db.scalar(select(AssetRelation.id).where(
            AssetRelation.from_table == "HIS.PAT_MASTER_INDEX",
            AssetRelation.to_table == "HIS.EXAM_MASTER")):
        db.add(AssetRelation(
            from_table="HIS.PAT_MASTER_INDEX", from_columns="PATIENT_ID",
            to_table="HIS.EXAM_MASTER", to_columns="PATIENT_ID",
            join_condition="HIS.PAT_MASTER_INDEX.PATIENT_ID = HIS.EXAM_MASTER.PATIENT_ID",
            confidence="B"))
        n += 1
    n += _rev(db, ft="HIS.EXAM_MASTER", fc="PATIENT_ID", tt="HIS.PAT_MASTER_INDEX",
              tc="PATIENT_ID", vs="sample_pass", ev=f"{PREFIX} 与既有 formal 反向重复")
    return n


def seed_approver_b(db) -> str:
    user = db.query(AuthUser).filter(AuthUser.username == B_USER).first()
    if not user:
        user = auth_service.create_local_user(
            db, username=B_USER, password=B_PASSWORD,
            user_identifier=B_USER, must_change_password=False, enabled=True)
    else:
        auth_service.change_password(db, user, old_password=None,
                                     new_password=B_PASSWORD, force=True)
        user.enabled = True
        user.must_change_password = False
        user.locked_until = None
        user.failed_login_count = 0
    perms = ["ds.read", "ds.classification.review", "value_domain.read",
             "value_domain.confirm", "relation:review", "asset.relation.review"]
    db.query(AssetRolePermission).filter(AssetRolePermission.role_code == B_USER).delete()
    for code in perms:
        db.add(AssetRolePermission(role_code=B_USER, resource=code, action="access"))
    if not db.query(AssetUserRole).filter(
            AssetUserRole.user_identifier == B_USER,
            AssetUserRole.role_code == B_USER).first():
        db.add(AssetUserRole(user_identifier=B_USER, role_code=B_USER,
                             granted_by=f"{PREFIX}-seed"))
    return B_USER


def main() -> None:
    db = SessionLocal()
    try:
        n1 = seed_classifications(db)
        n2 = seed_value_domains(db)
        n3 = seed_relations(db)
        seed_approver_b(db)
        db.commit()
        print(f"seed_day4_ok classifications={n1} value_domains={n2} "
              f"relation_objects={n3} approver_b={B_USER}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
