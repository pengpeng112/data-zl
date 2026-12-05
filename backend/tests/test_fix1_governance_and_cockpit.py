# -*- coding: utf-8 -*-
"""PKG-FIX-1：驾驶舱死链、关系拒绝理由、conflicted_only 过滤与冲突证据对抗测试。

覆盖 F1-S4 后端合同（≥10 例）：
  1. cockpit dashboard_assets 活动链接指向真实前端路由（P1-02）：
     数据源登记 → /asset/systems；元数据快照 → /metadata/snapshots；
     响应中不得再出现 /asset/sources 或 /metadata-changes/snapshots 死链；
  2. reject 接口 note 落库（review_note 追加 [reject] 段）+ 审计留痕（P1-04）；
     note 缺省时不崩溃且不追加空段；
  3. column-groups?conflicted_only=true 聚合层精确过滤（P1-03 配套）：
     仅返回 conflicted>0 的字段组；与 keyword/sort 组合不串组；默认值回归不变；
  4. 值域详情 evidences 完整性（P1-06 后半）：source_type/source_system/
     observed_meaning/sample_count/snippet_ref/observed_at 全字段返回，
     供多源冲突证据对比对话框消费；404 负例；
  5. resolve-conflict 的 reason 写入版本链 evidence_ref（裁决留档契约）。
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.db import engine
from app.models.asset import AssetRelationReview
from app.models.asset_system import AssetDataSource
from app.models.governance import MetadataSnapshot
from app.models.governance_base import GovernAuditLog
from app.models.value_domain import (
    AssetColumnValueDomain,
    AssetColumnValueDomainEvidence,
)
from app.services import cockpit_stats_service as css

ADMIN_T = {"Authorization": "Bearer test-token-p5-auth-2026"}

# 前端 router/modules 已注册的真实路由（防死链白名单；改动路由时同步维护）
REAL_FRONTEND_ROUTES = {
    "/asset/systems",
    "/metadata/snapshots",
    "/asset/quality",
    "/identity/sync-diffs",
}


@pytest.fixture()
def db_session():
    Session = sessionmaker(bind=engine)
    s = Session()
    try:
        yield s
    finally:
        s.close()


def _vd(db, *, system="FIX1", source="SRC1", schema="S1", table="T1",
        column="C1", code="1", meaning="含义1", status="pending",
        conflict="none"):
    row = AssetColumnValueDomain(
        system_code=system, source_code=source, schema_name=schema,
        table_name=table, column_name=column, code=code, meaning=meaning,
        domain_kind="enum", status=status, conflict_status=conflict)
    db.add(row)
    db.flush()
    return row


def _ev(db, domain_id, *, stype="live_probe", sample=10, meaning=None,
        system="FIX1", snippet=None):
    db.add(AssetColumnValueDomainEvidence(
        domain_id=domain_id, source_type=stype, sample_count=sample,
        observed_meaning=meaning, source_system=system, snippet_ref=snippet))
    return domain_id


# =====================================================================
# 组 1：cockpit 活动死链修复（P1-02）
# =====================================================================

class TestCockpitActivityLinks:

    def _seed_for_activities(self, db):
        db.add(AssetDataSource(system_code="FIX1_SYS", source_code="fix1_src",
                               source_name_cn="FIX1测试源", enabled=True))
        db.add(MetadataSnapshot(label="fix1-snap", scope="full"))
        db.commit()

    def test_activity_hrefs_point_to_real_routes(self, db_session):
        """数据源登记→/asset/systems；元数据快照→/metadata/snapshots（真实路由）。"""
        self._seed_for_activities(db_session)
        d = css.dashboard_assets(db_session)
        hrefs = {a["title"]: a["href"] for a in d["activities"]}
        assert hrefs.get("数据源登记") == "/asset/systems"
        assert hrefs.get("元数据快照") == "/metadata/snapshots"

    def test_no_dead_links_in_any_activity(self, db_session):
        """全量活动链接均在真实路由白名单内；历史死链字符串零残留。"""
        self._seed_for_activities(db_session)
        db_session.add(AssetRelationReview(
            from_table="A", to_table="B", review_status="draft"))
        db_session.commit()
        d = css.dashboard_assets(db_session)
        assert d["activities"], "应至少产生一条活动"
        for a in d["activities"]:
            assert a["href"] in REAL_FRONTEND_ROUTES, a
            assert a["href"] != "/asset/sources"
            assert a["href"] != "/metadata-changes/snapshots"

    def test_summary_endpoint_carries_fixed_links(self, client, db_session):
        """/dashboard/summary 端到端：响应 activities 不含死链（防 service 外旁路）。"""
        self._seed_for_activities(db_session)
        r = client.get("/api/v1/dashboard/summary", headers=ADMIN_T)
        assert r.status_code == 200, r.text
        for a in r.json()["data"]["activities"]:
            assert a["href"] in REAL_FRONTEND_ROUTES, a


# =====================================================================
# 组 2：关系拒绝理由传递（P1-04）
# =====================================================================

class TestRelationRejectNote:

    def _draft(self, db):
        row = AssetRelationReview(
            from_table="HIS.PAT_VISIT", from_columns="PATIENT_ID",
            to_table="HIS.PAT_MASTER_INDEX", to_columns="PATIENT_ID",
            join_condition="HIS.PAT_VISIT.PATIENT_ID = HIS.PAT_MASTER_INDEX.PATIENT_ID",
            validation_status="sample_pass", source_evidence="plan4",
            confidence="B", review_status="draft")
        db.add(row)
        db.commit()
        return row

    def test_reject_note_persisted_and_audited(self, client, db_session):
        """note 落库 review_note（[reject] 段）+ 审计 action=reject 留痕。"""
        row = self._draft(db_session)
        r = client.post(f"/api/v1/relation-reviews/{row.id}/reject",
                        headers=ADMIN_T, json={"note": "键类型不匹配，样本对不上"})
        assert r.status_code == 200, r.text
        assert r.json()["data"]["review_status"] == "rejected"
        db_session.rollback()
        fresh = db_session.get(AssetRelationReview, row.id)
        assert fresh.review_status == "rejected"
        assert "键类型不匹配，样本对不上" in (fresh.review_note or "")
        assert "[reject]" in fresh.review_note
        audits = db_session.query(GovernAuditLog).filter(
            GovernAuditLog.action == "reject",
            GovernAuditLog.entity_ref == str(row.id)).all()
        assert audits, "拒绝必须写审计"

    def test_reject_without_note_no_crash_no_empty_segment(self, client, db_session):
        """无 note（空 body / note=None）不崩溃，且不追加空 [reject] 段。"""
        row = self._draft(db_session)
        r = client.post(f"/api/v1/relation-reviews/{row.id}/reject",
                        headers=ADMIN_T, json={})
        assert r.status_code == 200, r.text
        db_session.rollback()
        fresh = db_session.get(AssetRelationReview, row.id)
        assert fresh.review_status == "rejected"
        assert "[reject]" not in (fresh.review_note or "")

    def test_reject_missing_review_404(self, client, db_session):
        r = client.post("/api/v1/relation-reviews/999999/reject",
                        headers=ADMIN_T, json={"note": "x"})
        assert r.status_code == 404


# =====================================================================
# 组 3：column-groups conflicted_only（P1-03 配套）
# =====================================================================

class TestColumnGroupsConflictedOnly:

    def _seed(self, db):
        # 组A：含 1 条冲突码值；组B：无冲突；组C：含 2 条冲突
        _vd(db, table="TA", column="CA", code="1")
        _vd(db, table="TA", column="CA", code="2", conflict="conflicted")
        _vd(db, table="TB", column="CB", code="1")
        _vd(db, table="TC", column="CC", code="1", conflict="conflicted")
        _vd(db, table="TC", column="CC", code="2", conflict="conflicted")
        db.commit()

    def test_conflicted_only_returns_only_conflicted_groups(self, client, db_session):
        self._seed(db_session)
        r = client.get("/api/v1/value-domains/column-groups",
                       params={"conflicted_only": "true"}, headers=ADMIN_T)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["total"] == 2
        tables = {i["table_name"] for i in d["items"]}
        assert tables == {"TA", "TC"}
        assert all(i["conflicted"] >= 1 for i in d["items"])

    def test_default_keeps_all_groups_regression(self, client, db_session):
        """默认 conflicted_only=False：全量组返回（Day4 行为回归不变）。"""
        self._seed(db_session)
        r = client.get("/api/v1/value-domains/column-groups", headers=ADMIN_T)
        d = r.json()["data"]
        assert d["total"] == 3
        assert {i["table_name"] for i in d["items"]} == {"TA", "TB", "TC"}

    def test_conflicted_only_with_keyword_combined(self, client, db_session):
        """与 keyword 组合：过滤在聚合层发生，不串组。"""
        self._seed(db_session)
        r = client.get("/api/v1/value-domains/column-groups",
                       params={"conflicted_only": "true", "keyword": "TC"},
                       headers=ADMIN_T)
        d = r.json()["data"]
        assert d["total"] == 1
        assert d["items"][0]["table_name"] == "TC"
        assert d["items"][0]["conflicted"] == 2

    def test_conflicted_only_empty_when_none(self, client, db_session):
        _vd(db_session, table="TNone", column="CNone", code="1")
        db_session.commit()
        r = client.get("/api/v1/value-domains/column-groups",
                       params={"conflicted_only": "true"}, headers=ADMIN_T)
        d = r.json()["data"]
        assert d["total"] == 0 and d["items"] == []


# =====================================================================
# 组 4：值域详情冲突证据完整性（P1-06 后半）
# =====================================================================

class TestValueDomainDetailEvidences:

    def test_detail_returns_full_evidence_fields(self, client, db_session):
        """详情 evidences 含对话框契约全部字段（多源并排对比的数据底座）。"""
        row = _vd(db_session, table="TD", column="CD", code="5",
                  meaning="含义甲", conflict="conflicted")
        _ev(db_session, row.id, stype="live_probe", sample=120,
            meaning="含义甲", snippet="q=fix1&row=1")
        _ev(db_session, row.id, stype="sql_rule", sample=3,
            meaning="含义乙（冲突）", system="SRC2", snippet="rule#42")
        db_session.commit()
        r = client.get(f"/api/v1/value-domains/{row.id}", headers=ADMIN_T)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        evs = d["evidences"]
        assert len(evs) == 2
        by_type = {e["source_type"]: e for e in evs}
        assert set(by_type) == {"live_probe", "sql_rule"}
        live = by_type["live_probe"]
        assert live["observed_meaning"] == "含义甲"
        assert live["sample_count"] == 120
        assert live["snippet_ref"] == "q=fix1&row=1"
        assert live["source_system"] == "FIX1"
        assert "observed_at" in live  # 字段在契约内（值可为 None）
        conflict = by_type["sql_rule"]
        assert conflict["observed_meaning"] == "含义乙（冲突）"
        assert conflict["source_system"] == "SRC2"

    def test_detail_missing_404(self, client, db_session):
        r = client.get("/api/v1/value-domains/999999", headers=ADMIN_T)
        assert r.status_code == 404

    def test_resolve_conflict_reason_into_version_chain(self, client, db_session):
        """裁决 reason 写入版本链 evidence_ref；解除后状态 pending 可再确认。"""
        row = _vd(db_session, table="TR", column="CR", code="9",
                  meaning="旧含义", conflict="conflicted")
        _ev(db_session, row.id, stype="live_probe", sample=10, meaning="观测含义")
        db_session.commit()
        r = client.patch(f"/api/v1/value-domains/{row.id}/resolve-conflict",
                         headers=ADMIN_T,
                         json={"meaning": "观测含义", "reason": "两源采样对比采纳 live_probe"})
        assert r.status_code == 200, r.text
        assert r.json()["data"]["conflict_status"] == "none"
        v = client.get(f"/api/v1/value-domains/{row.id}/versions", headers=ADMIN_T)
        items = v.json()["data"]["items"]
        resolve_versions = [i for i in items if i["change_reason"] == "resolve_conflict"]
        assert resolve_versions
        assert "两源采样对比采纳 live_probe" in resolve_versions[0]["evidence_ref"]
