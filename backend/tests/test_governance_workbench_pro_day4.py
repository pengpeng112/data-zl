"""PKG-DAY4-PRO D4-S4：治理快审工作台真实 PG 集成测试（分类/值域/关系）。

前置：APP_TEST_DB_URL=data_asset_test（根 conftest autouse TRUNCATE 清库）。
覆盖计划 §六 D4-S4 六组最低矩阵：
1. ≥350 条分类记录（250 干扰 + 100 目标）：SQL 过滤命中后段、分页无重无漏、
   include_pending/多筛选与旧 list 兼容。
2. rule_matched/undecided/unknown 的 JSON 各形状（缺字段/no_rule_hit/畸形/P4 反例）；
   列表与 summary 同口径；superseded/retired 历史版本不膨胀。
3. 职责分离：A 提案→A 自审整批 403+独立拒绝审计留存→B 批准 active+confirmed；
   无 active 候选提案仍 pending（批路径 force_review）。
4. 批量护栏：100 上限、重复 ID、混自审无部分写入、hash 失效、active 版本漂移、
   重复提交、并发 CAS（同 pytest 进程两个独立 DB session）、非法标签、
   candidate 不覆盖 confirmed。
5. 值域：一列多证据不放大计数、完整源键隔离、batch-confirm 正常/冲突整批回滚/
   版本快照/权限不足/resolve 后 confirm/并发冲突（锁线程）。
6. 关系三桶及优先级、未知证据不 safe、zero_sample/dup_both_sides 护栏、
   API 绕过前端仍受控、approved≠formal、缺列硬拒绝。

并发场景在同一个 pytest 进程内用独立 SessionLocal/后台线程验证，不启动第二份 pytest。
"""
from __future__ import annotations

import hashlib
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.main import app
from app.models.asset import AssetRelation, AssetRelationReview
from app.models.dataset import AssetDsClassification
from app.models.governance import ApiKey
from app.models.governance_base import AssetRolePermission, AssetUserRole, GovernAuditLog
from app.models.value_domain import (
    AssetColumnValueDomain,
    AssetColumnValueDomainEvidence,
)
from app.core.db import SessionLocal

ADMIN_T = {"Authorization": "Bearer test-token-p5-auth-2026"}
PROPOSER_TOKEN = "r4a-proposer-token"
REVIEWER_TOKEN = "r4b-reviewer-token"
VD_READER_TOKEN = "r4-vd-reader-token"

P3 = {"protection_level": "P3", "personal_info": "personal",
      "usage_constraints": {"purposes": ["research"], "export_allowed": True,
                            "training_allowed": True}}
P2 = {"protection_level": "P2", "personal_info": "sensitive_personal",
      "usage_constraints": {"purposes": ["research"], "export_allowed": False,
                            "training_allowed": False}}


def _tok(t: str) -> dict:
    return {"Authorization": f"Bearer {t}"}


def _sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def seed_day4_identities(db):
    """提案人 A（manage）/审批人 B（review）/值域只读员三身份（仅隔离库）。"""
    for key_name, token, ident in [
        ("r4a-proposer", PROPOSER_TOKEN, "r4a-proposer"),
        ("r4b-reviewer", REVIEWER_TOKEN, "r4b-reviewer"),
        ("r4-vd-reader", VD_READER_TOKEN, "r4-vd-reader"),
    ]:
        row = db.query(ApiKey).filter(ApiKey.key_name == key_name).first()
        if not row:
            row = ApiKey(key_name=key_name)
            db.add(row)
        row.token_hash = _sha(token)
        row.token = None
        row.user_identifier = ident
        row.enabled = True
    perms = {
        # A 为双帽用户（manage+review）：用于验证"有审批权仍不得自审"的职责分离层
        "r4a-proposer": ["ds.read", "ds.classification.manage", "ds.classification.review"],
        "r4b-reviewer": ["ds.read", "ds.classification.review"],
        "r4-vd-reader": ["value_domain.read"],
    }
    for role, codes in perms.items():
        db.query(AssetRolePermission).filter(AssetRolePermission.role_code == role).delete()
        for code in codes:
            db.add(AssetRolePermission(role_code=role, resource=code, action="access"))
        exists = db.query(AssetUserRole).filter(
            AssetUserRole.user_identifier == role,
            AssetUserRole.role_code == role).first()
        if not exists:
            db.add(AssetUserRole(user_identifier=role, role_code=role, status="active"))
    db.commit()


# ---------- 分类 fixture ----------

def _cls(db, *, ref: str, source: str = "manual", status: str = "active",
         evidence: dict | None = None, labels: dict | None = None,
         version: int = 1, obj_type: str = "table", pk: dict | None = None):
    row = AssetDsClassification(
        object_type=obj_type, object_ref=ref, labels=labels or P3,
        protection_level=(labels or P3)["protection_level"],
        status=status, version=version,
        classified_by="seed", label_source=source,
        classification_schema_version="b02_v1",
        object_physical_key=pk or {"source_code": "ods_8_216", "schema_name": "HIS",
                                   "table_name": ref.split(":")[-1]},
        evidence=evidence)
    db.add(row)
    return row


@pytest.fixture
def cls_pool(db_session):
    """350 条候选：前 250 干扰（undecided）+ 后 100 目标（rule_matched, TEG 关键字）。"""
    for i in range(250):
        _cls(db_session, ref=f"table:distractor:{i:03d}",
             source="candidate", obj_type="table" if i % 3 else "column",
             evidence={"name_signal": False, "domain": "", "comment": ""})
    target_ids = []
    for i in range(100):
        row = _cls(db_session, ref=f"table:TEG_target:{i:03d}", source="candidate",
                   evidence={"name_signal": True, "domain": "检验", "comment": "TEG"},
                   labels=P3)
        db_session.flush()
        target_ids.append(row.id)
    db_session.commit()
    return {"target_ids": target_ids}


# =====================================================================
# 组 1：分类 SQL 分页与兼容
# =====================================================================

class TestClassificationPaging:

    def test_paged_keyword_total_and_items(self, client, db_session, cls_pool):
        seed_day4_identities(db_session)
        r = client.get("/api/v1/datasets/classifications",
                       params={"paged": "true", "keyword": "TEG_target",
                               "limit": 50, "offset": 0}, headers=ADMIN_T)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["total"] == 100 and d["limit"] == 50 and d["offset"] == 0
        assert len(d["items"]) == 50
        assert all("TEG_target" in i["object_ref"] for i in d["items"])
        # 稳定 order_by(id desc)：第一页应为目标段最大 id
        ids = [i["id"] for i in d["items"]]
        assert ids == sorted(ids, reverse=True)

    def test_paging_no_dup_no_miss_350(self, client, db_session, cls_pool):
        seed_day4_identities(db_session)
        seen = []
        for page in range(4):
            r = client.get("/api/v1/datasets/classifications",
                           params={"paged": "true", "limit": 100, "offset": page * 100},
                           headers=ADMIN_T)
            d = r.json()["data"]
            assert d["total"] == 350
            seen.extend(i["id"] for i in d["items"])
        assert len(seen) == 350 and len(set(seen)) == 350  # 无重复无漏

    def test_match_mode_filter_sql_side(self, client, db_session, cls_pool):
        seed_day4_identities(db_session)
        r = client.get("/api/v1/datasets/classifications",
                       params={"paged": "true", "match_mode": "rule_matched",
                               "limit": 500}, headers=ADMIN_T)
        assert r.status_code == 200
        d = r.json()["data"]
        assert d["total"] == 100
        assert all(i["match_mode"] == "rule_matched" for i in d["items"])
        r2 = client.get("/api/v1/datasets/classifications",
                        params={"paged": "true", "match_mode": "undecided",
                                "limit": 500}, headers=ADMIN_T)
        assert r2.json()["data"]["total"] == 250

    def test_legacy_list_compat_and_multifilter(self, client, db_session, cls_pool):
        seed_day4_identities(db_session)
        # 旧模式默认 data:list + limit200 上限
        r = client.get("/api/v1/datasets/classifications", headers=ADMIN_T)
        assert r.status_code == 200
        data = r.json()["data"]
        assert isinstance(data, list) and len(data) == 200
        # object_type SQL 过滤（旧参数语义保留）
        r2 = client.get("/api/v1/datasets/classifications",
                        params={"object_type": "column", "limit": 500}, headers=ADMIN_T)
        cols = r2.json()["data"]
        assert cols and all(c["object_type"] == "column" for c in cols)
        # 多筛选叠加：column + label_source=candidate + protection_level
        r3 = client.get("/api/v1/datasets/classifications",
                        params={"object_type": "column", "label_source": "candidate",
                                "protection_level": "P3", "limit": 500}, headers=ADMIN_T)
        assert all(c["object_type"] == "column" and c["label_source"] == "candidate"
                   and c["protection_level"] == "P3" for c in r3.json()["data"])

    def test_include_pending_false_excludes_pending(self, client, db_session):
        seed_day4_identities(db_session)
        _cls(db_session, ref="table:inc:1", status="active")
        _cls(db_session, ref="table:inc:2", status="pending_approval")
        db_session.commit()
        r = client.get("/api/v1/datasets/classifications",
                       params={"include_pending": "false"}, headers=ADMIN_T)
        statuses = {i["status"] for i in r.json()["data"]}
        assert statuses == {"active"}
        r2 = client.get("/api/v1/datasets/classifications",
                        params={"include_pending": "true"}, headers=ADMIN_T)
        assert any(i["status"] == "pending_approval" for i in r2.json()["data"])


# =====================================================================
# 组 2：规则命中口径 + summary 同口径 + 历史版本不膨胀
# =====================================================================

class TestMatchModeCaliber:

    def _seed_shapes(self, db):
        _cls(db, ref="table:mm:hit", source="candidate",
             evidence={"name_signal": True, "domain": "", "comment": ""})
        _cls(db, ref="table:mm:domain", source="candidate",
             evidence={"name_signal": False, "domain": "  ", "comment": "注释命中"})
        _cls(db, ref="table:mm:nohit", source="candidate",
             evidence={"name_signal": False, "domain": "", "comment": ""})
        _cls(db, ref="table:mm:noruleflag", source="candidate",
             evidence={"no_rule_hit": True})
        _cls(db, ref="table:mm:suggundec", source="candidate",
             evidence={"suggestion_level": "undecided"})
        _cls(db, ref="table:mm:null", source="candidate", evidence=None)
        _cls(db, ref="table:mm:malformed", source="candidate",
             evidence=["not", "an", "object"])
        _cls(db, ref="table:mm:emptydict", source="candidate", evidence={})
        # P4 反例：只有 P4 无证据不能算 rule_matched
        _cls(db, ref="table:mm:p4noevidence", source="candidate", labels={
            "protection_level": "P4", "personal_info": "none",
            "usage_constraints": {"purposes": [], "export_allowed": False,
                                  "training_allowed": False}},
            evidence={"name_signal": False, "domain": "", "comment": ""})
        # 历史版本：同对象 superseded/retired 不计当前
        _cls(db, ref="table:mm:hist", source="candidate", version=1,
             status="superseded",
             evidence={"name_signal": True, "domain": "", "comment": ""})
        _cls(db, ref="table:mm:hist", source="candidate", version=2,
             evidence={"name_signal": False, "domain": "", "comment": ""})
        db.commit()

    def test_bucket_shapes_list_and_summary_consistent(self, client, db_session):
        seed_day4_identities(db_session)
        self._seed_shapes(db_session)
        r = client.get("/api/v1/datasets/classifications",
                       params={"paged": "true", "match_mode": "rule_matched",
                               "limit": 100}, headers=ADMIN_T)
        refs = {i["object_ref"] for i in r.json()["data"]["items"]}
        # 列表按行显示：mm:hist 的 superseded v1（rule_matched 形状）也在列表中
        assert refs == {"table:mm:hit", "table:mm:domain", "table:mm:hist"}
        r2 = client.get("/api/v1/datasets/classifications",
                        params={"paged": "true", "match_mode": "undecided",
                                "limit": 100}, headers=ADMIN_T)
        refs2 = {i["object_ref"] for i in r2.json()["data"]["items"]}
        assert {"table:mm:nohit", "table:mm:noruleflag", "table:mm:suggundec",
                "table:mm:p4noevidence"} <= refs2
        r3 = client.get("/api/v1/datasets/classifications",
                        params={"paged": "true", "match_mode": "unknown",
                                "limit": 100}, headers=ADMIN_T)
        refs3 = {i["object_ref"] for i in r3.json()["data"]["items"]}
        assert {"table:mm:null", "table:mm:malformed", "table:mm:emptydict"} <= refs3
        # summary 同一规则表达式，但桶仅计当前有效候选（active+candidate，
        # superseded v1 不膨胀：mm:hist 当前 v2 为 undecided）
        s = client.get("/api/v1/datasets/classifications/summary",
                       headers=ADMIN_T).json()["data"]
        assert s["rule_matched_candidates"] == 2
        assert s["undecided_candidates"] == len(refs2)
        assert s["unknown_candidates"] == len(refs3)
        assert s["by_match_mode"]["rule_matched"] == s["rule_matched_candidates"]
        # 历史版本不膨胀：mm:hist 只按当前 active(v2, undecided) 计一次
        assert "table:mm:hist" in refs2

    def test_summary_current_objects_dedup(self, client, db_session):
        seed_day4_identities(db_session)
        _cls(db_session, ref="table:dd:1", version=1, status="superseded")
        _cls(db_session, ref="table:dd:1", version=2, status="active",
             source="confirmed")
        _cls(db_session, ref="table:dd:2", version=1, status="retired")
        _cls(db_session, ref="table:dd:3", version=1, status="active")
        _cls(db_session, ref="table:dd:4", version=1, status="pending_approval")
        db_session.commit()
        s = client.get("/api/v1/datasets/classifications/summary",
                       headers=ADMIN_T).json()["data"]
        assert s["current_effective_objects"] == 2  # dd:1 + dd:3
        assert s["confirmed"] == 1
        assert s["pending_approval"] == 1


# =====================================================================
# 组 3：职责分离批提案→批审批闭环
# =====================================================================

def _mk_candidate(db, ref: str, labels=None, source="candidate"):
    row = _cls(db, ref=ref, source=source, labels=labels or P3,
               evidence={"name_signal": True, "domain": "x", "comment": "y"})
    db.commit()
    db.refresh(row)
    return row


class TestBatchProposeReviewSeparation:

    def test_a_propose_a_selfreview_403_b_approve(self, client, db_session):
        seed_day4_identities(db_session)
        cand = _mk_candidate(db_session, "table:sod:1")
        r = client.post("/api/v1/datasets/classifications/batch-propose",
                        headers=_tok(PROPOSER_TOKEN),
                        json={"items": [{
                            "candidate_id": cand.id,
                            "expected_active_version": cand.version,
                            "expected_candidate_version": cand.version,
                            "labels": P3, "reason": "人工核对标签"}]})
        assert r.status_code == 200, r.text
        prop = r.json()["data"]["items"][0]
        assert prop["status"] == "pending_approval"
        pid, pv, phash = prop["proposal_id"], prop["version"], prop["proposal_hash"]

        # A 自审 → 整批 403，且独立拒绝审计留存
        r2 = client.post("/api/v1/datasets/classifications/batch-review",
                         headers=_tok(PROPOSER_TOKEN),
                         json={"items": [{"proposal_id": pid, "expected_version": pv,
                                          "proposal_hash": phash,
                                          "decision": "approve", "reason": "x"}]})
        assert r2.status_code == 403, r2.text
        # 平台异常契约：dict detail 会被序列化为 JSON 字符串（双编码）
        det = r2.json()["detail"]
        if isinstance(det, str):
            det = json.loads(det)
        assert det["self_proposal_ids"] == [pid]
        denial = db_session.query(GovernAuditLog).filter(
            GovernAuditLog.action == "batch_review:deny").all()
        assert denial and denial[-1].operator == "r4a-proposer"

        # 候选行未被改动：仍 active+candidate（不原地转正）
        db_session.rollback()
        fresh = db_session.get(AssetDsClassification, cand.id)
        assert fresh.status == "active" and fresh.label_source == "candidate"

        # B 批准 → 候选 superseded、提案 active+confirmed、变更申请 approved
        r3 = client.post("/api/v1/datasets/classifications/batch-review",
                         headers=_tok(REVIEWER_TOKEN),
                         json={"items": [{"proposal_id": pid, "expected_version": pv,
                                          "proposal_hash": phash,
                                          "decision": "approve", "reason": "同意"}]})
        assert r3.status_code == 200, r3.text
        assert r3.json()["data"]["approved"] == 1
        db_session.rollback()
        cand2 = db_session.get(AssetDsClassification, cand.id)
        prop2 = db_session.get(AssetDsClassification, pid)
        assert cand2.status == "superseded"
        assert prop2.status == "active" and prop2.label_source == "confirmed"
        from app.models.governance_base import GovernChangeRequest
        cr = db_session.query(GovernChangeRequest).filter(
            GovernChangeRequest.entity_ref == "table:sod:1",
            GovernChangeRequest.request_type == "classification_batch_promote").one()
        assert cr.approval_status == "approved"

    def test_b_self_rejection_flow_and_audit(self, client, db_session):
        seed_day4_identities(db_session)
        cand = _mk_candidate(db_session, "table:sod:reject")
        prop = client.post("/api/v1/datasets/classifications/batch-propose",
                           headers=_tok(PROPOSER_TOKEN),
                           json={"items": [{
                               "candidate_id": cand.id,
                               "expected_active_version": 1,
                               "expected_candidate_version": 1,
                               "labels": P3, "reason": "r"}]}).json()["data"]["items"][0]
        r = client.post("/api/v1/datasets/classifications/batch-review",
                        headers=_tok(REVIEWER_TOKEN),
                        json={"items": [{"proposal_id": prop["proposal_id"],
                                         "expected_version": prop["version"],
                                         "proposal_hash": prop["proposal_hash"],
                                         "decision": "reject", "reason": "证据不足"}]})
        assert r.status_code == 200 and r.json()["data"]["rejected"] == 1
        db_session.rollback()
        row = db_session.get(AssetDsClassification, prop["proposal_id"])
        assert row.status == "retired"
        audits = db_session.query(GovernAuditLog).filter(
            GovernAuditLog.action == "batch_review_reject",
            GovernAuditLog.entity_ref == "table:sod:reject").all()
        assert audits  # 本人拒绝流：拒绝审计留痕

    def test_no_active_candidate_still_pending_force_review(self, client, db_session):
        """无降级冲突的提案（旧 needs 判定无需审批场景）批路径仍 force_review。"""
        seed_day4_identities(db_session)
        cand = _mk_candidate(db_session, "table:sod:force")
        r = client.post("/api/v1/datasets/classifications/batch-propose",
                        headers=_tok(PROPOSER_TOKEN),
                        json={"items": [{
                            "candidate_id": cand.id,
                            "expected_active_version": cand.version,
                            "expected_candidate_version": cand.version,
                            "labels": P3, "reason": "同标签转正"}]})
        prop = r.json()["data"]["items"][0]
        assert prop["status"] == "pending_approval"  # 即使标签不变也独立审批


# =====================================================================
# 组 4：批量护栏（上限/重复/混批/hash/漂移/并发/非法标签/覆盖 confirmed）
# =====================================================================

class TestBatchGuardrails:

    def _propose(self, client, cand, labels=P3, token=PROPOSER_TOKEN):
        return client.post(
            "/api/v1/datasets/classifications/batch-propose", headers=_tok(token),
            json={"items": [{"candidate_id": cand.id,
                             "expected_active_version": cand.version,
                             "expected_candidate_version": cand.version,
                             "labels": labels, "reason": "r"}]})

    def test_limit_100_and_duplicate_ids(self, client, db_session):
        seed_day4_identities(db_session)
        r = client.post("/api/v1/datasets/classifications/batch-propose",
                        headers=_tok(PROPOSER_TOKEN), json={"items": [
                            {"candidate_id": 1, "expected_active_version": 1,
                             "expected_candidate_version": 1, "labels": P3}
                        ] * 101})
        assert r.status_code == 422
        cand = _mk_candidate(db_session, "table:g:dup")
        r2 = client.post("/api/v1/datasets/classifications/batch-propose",
                         headers=_tok(PROPOSER_TOKEN), json={"items": [
                             {"candidate_id": cand.id, "expected_active_version": 1,
                              "expected_candidate_version": 1, "labels": P3},
                             {"candidate_id": cand.id, "expected_active_version": 1,
                              "expected_candidate_version": 1, "labels": P3}]})
        assert r2.status_code == 422 and "重复" in r2.json()["detail"]["items"][0]["error"]

    def test_mixed_self_items_no_partial_write(self, client, db_session):
        seed_day4_identities(db_session)
        c1 = _mk_candidate(db_session, "table:g:mix1")
        c2 = _mk_candidate(db_session, "table:g:mix2")
        # B 先就 c2 提案（B 无 manage 权 → 403；改用 admin 以 B 身份不可行）——
        # 构造混批：A 对 c1 提案；admin 对 c2 提案；A 尝试同时审两案 → 含自审整批 403
        p1 = self._propose(client, c1).json()["data"]["items"][0]
        r_p2 = self._propose(client, c2, token="test-token-p5-auth-2026",
                             labels=P2)
        assert r_p2.status_code == 200, r_p2.text
        p2 = r_p2.json()["data"]["items"][0]
        r = client.post("/api/v1/datasets/classifications/batch-review",
                        headers=_tok(PROPOSER_TOKEN),
                        json={"items": [
                            {"proposal_id": p1["proposal_id"],
                             "expected_version": p1["version"],
                             "proposal_hash": p1["proposal_hash"],
                             "decision": "approve"},
                            {"proposal_id": p2["proposal_id"],
                             "expected_version": p2["version"],
                             "proposal_hash": p2["proposal_hash"],
                             "decision": "approve"}]})
        assert r.status_code == 403
        db_session.rollback()
        # 无部分写入：两个提案都仍 pending，两个候选都仍 active
        for pid in (p1["proposal_id"], p2["proposal_id"]):
            assert db_session.get(AssetDsClassification, pid).status == "pending_approval"
        for c in (c1, c2):
            fresh = db_session.get(AssetDsClassification, c.id)
            assert fresh.status == "active" and fresh.label_source == "candidate"

    def test_hash_invalid_and_version_drift(self, client, db_session):
        seed_day4_identities(db_session)
        c1 = _mk_candidate(db_session, "table:g:hash")
        p1 = self._propose(client, c1).json()["data"]["items"][0]
        r = client.post("/api/v1/datasets/classifications/batch-review",
                        headers=_tok(REVIEWER_TOKEN),
                        json={"items": [{"proposal_id": p1["proposal_id"],
                                         "expected_version": p1["version"],
                                         "proposal_hash": "deadbeef",
                                         "decision": "approve"}]})
        assert r.status_code == 409 and "hash" in r.text
        # active 版本漂移：expected_version 过期
        r2 = client.post("/api/v1/datasets/classifications/batch-review",
                         headers=_tok(REVIEWER_TOKEN),
                         json={"items": [{"proposal_id": p1["proposal_id"],
                                          "expected_version": 99,
                                          "proposal_hash": p1["proposal_hash"],
                                          "decision": "approve"}]})
        assert r2.status_code == 409 and "expected_version" in r2.text

    def test_double_submit_conflict(self, client, db_session):
        seed_day4_identities(db_session)
        cand = _mk_candidate(db_session, "table:g:dbl")
        first = self._propose(client, cand)
        assert first.status_code == 200
        second = self._propose(client, cand)
        assert second.status_code == 409  # 已存在 v2 提案，先处置

    def test_concurrent_second_approver_cas_409(self, client, db_session):
        """两个审批员并发：同 pytest 进程两个独立 DB session，锁线程复现交错。"""
        seed_day4_identities(db_session)
        cand = _mk_candidate(db_session, "table:g:cas")
        prop = self._propose(client, cand).json()["data"]["items"][0]
        pid = prop["proposal_id"]

        s2 = SessionLocal()  # 独立 DB session（不与 client 共享）
        s2.execute(select(AssetDsClassification).where(
            AssetDsClassification.id == pid).with_for_update())
        result = {}

        def _approve():
            c = TestClient(app)
            result["r"] = c.post(
                "/api/v1/datasets/classifications/batch-review",
                headers=_tok(REVIEWER_TOKEN),
                json={"items": [{"proposal_id": pid,
                                 "expected_version": prop["version"],
                                 "proposal_hash": prop["proposal_hash"],
                                 "decision": "approve"}]})

        t = threading.Thread(target=_approve)
        t.start()
        time.sleep(0.8)  # client 线程 Phase1 通过后阻塞在 Phase2 行锁
        s2.execute(text(
            "UPDATE asset.asset_ds_classifications SET status='retired' "
            "WHERE id = :pid"), {"pid": pid})
        s2.commit()
        s2.close()
        t.join(timeout=30)
        assert result["r"].status_code == 409, result["r"].text
        assert "已被处置" in result["r"].text

    def test_illegal_labels_rejected(self, client, db_session):
        seed_day4_identities(db_session)
        cand = _mk_candidate(db_session, "table:g:badlabel")
        r = self._propose(client, cand, labels={"protection_level": "P9"})
        assert r.status_code == 422 and "标签非法" in r.text

    def test_candidate_cannot_override_confirmed(self, client, db_session):
        seed_day4_identities(db_session)
        conf = _cls(db_session, ref="table:g:conf", source="confirmed")
        db_session.commit()
        db_session.refresh(conf)
        # confirmed active 行不是候选 → 批提案拒绝
        r = client.post("/api/v1/datasets/classifications/batch-propose",
                        headers=_tok(PROPOSER_TOKEN),
                        json={"items": [{"candidate_id": conf.id,
                                         "expected_active_version": 1,
                                         "expected_candidate_version": 1,
                                         "labels": P2}]})
        assert r.status_code in (409, 422)
        db_session.rollback()
        assert db_session.get(AssetDsClassification, conf.id).label_source == "confirmed"


# =====================================================================
# 组 5：值域 column-groups 与 batch-confirm
# =====================================================================

def _vd(db, *, system="SYS4", source="SRC4", schema="S4", table="T4",
        column="C4", code="1", meaning="含义1", status="pending",
        conflict="none"):
    row = AssetColumnValueDomain(
        system_code=system, source_code=source, schema_name=schema,
        table_name=table, column_name=column, code=code, meaning=meaning,
        domain_kind="enum", status=status, conflict_status=conflict)
    db.add(row)
    db.flush()
    return row


def _ev(db, domain_id, *, stype="live_probe", sample=100, meaning=None):
    db.add(AssetColumnValueDomainEvidence(
        domain_id=domain_id, source_type=stype, sample_count=sample,
        observed_meaning=meaning, source_system="SYS4"))


class TestValueDomainColumnGroups:

    def test_multi_evidence_no_inflation_and_key_isolation(self, client, db_session):
        seed_day4_identities(db_session)
        d1 = _vd(db_session, code="1")           # 列 C4：3 码值
        d2 = _vd(db_session, code="2", status="confirmed")
        _vd(db_session, code="3", conflict="conflicted")
        _vd(db_session, source="OTHER_SRC", column="C4", code="1")  # 完整键隔离
        for _ in range(3):  # 同码值 3 条证据（重叠采样）
            _ev(db_session, d1.id, sample=50)
        _ev(db_session, d2.id, stype="manual", sample=1)
        db_session.commit()
        r = client.get("/api/v1/value-domains/column-groups",
                       params={"system_code": "SYS4", "source_code": "SRC4"},
                       headers=ADMIN_T)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["total"] == 1
        g = d["items"][0]
        assert g["total_codes"] == 3  # 主表计数不被证据行放大
        assert g["status_counts"] == {"pending": 2, "confirmed": 1, "deprecated": 0}
        assert g["conflicted"] == 1
        grp = g
        assert grp["evidence_count"] == 4  # d1×3 + d2×1
        live = [s for s in grp["evidence_sources"] if s["source_type"] == "live_probe"]
        assert live[0]["sample_count_cumulative"] == 150  # 累计口径，非唯一样本
        assert "累计" in grp["sample_note"]

    def test_sort_conflicted_first_and_pagination(self, client, db_session):
        seed_day4_identities(db_session)
        _vd(db_session, table="TA", column="CA")
        _vd(db_session, table="TB", column="CB", conflict="conflicted")
        _vd(db_session, table="TC", column="CC")
        db_session.commit()
        r = client.get("/api/v1/value-domains/column-groups",
                       params={"sort": "conflicted_first"}, headers=ADMIN_T)
        items = r.json()["data"]["items"]
        assert items[0]["conflicted"] == 1 and items[0]["table_name"] == "TB"
        r2 = client.get("/api/v1/value-domains/column-groups",
                        params={"page_size": 2, "page": 1}, headers=ADMIN_T)
        assert r2.json()["data"]["total"] == 3 and len(r2.json()["data"]["items"]) == 2


class TestValueDomainBatchConfirm:

    def test_conflict_whole_batch_rollback(self, client, db_session):
        seed_day4_identities(db_session)
        ok = _vd(db_session, table="TB1", code="1")
        bad = _vd(db_session, table="TB2", code="2", conflict="conflicted")
        db_session.commit()
        r = client.post("/api/v1/value-domains/batch-confirm",
                        headers=ADMIN_T,
                        json={"ids": [ok.id, bad.id], "reason": "批量确认"})
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["conflicted_ids"] == [bad.id]
        db_session.rollback()
        assert db_session.get(AssetColumnValueDomain, ok.id).status == "pending"  # 无部分确认

    def test_normal_confirm_with_no_change_and_versions(self, client, db_session):
        seed_day4_identities(db_session)
        p = _vd(db_session, table="TN1", code="1")
        c = _vd(db_session, table="TN2", code="2", status="confirmed")
        db_session.commit()
        r = client.post("/api/v1/value-domains/batch-confirm",
                        headers=ADMIN_T,
                        json={"ids": [p.id, c.id], "reason": "人工复核一致"})
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["confirmed"] == [p.id] and d["no_change"] == [c.id]
        v = client.get(f"/api/v1/value-domains/{p.id}/versions", headers=ADMIN_T)
        reasons = [i["change_reason"] for i in v.json()["data"]["items"]]
        assert "batch_confirm" in reasons  # 版本快照留痕

    def test_deprecated_and_missing_and_dup_and_permission(self, client, db_session):
        seed_day4_identities(db_session)
        dep = _vd(db_session, table="TD1", code="1", status="deprecated")
        db_session.commit()
        r = client.post("/api/v1/value-domains/batch-confirm", headers=ADMIN_T,
                        json={"ids": [dep.id], "reason": "x"})
        assert r.status_code == 409 and "deprecated" in r.text
        r2 = client.post("/api/v1/value-domains/batch-confirm", headers=ADMIN_T,
                         json={"ids": [999999], "reason": "x"})
        assert r2.status_code == 404
        ok = _vd(db_session, table="TD2", code="1")
        db_session.commit()
        r3 = client.post("/api/v1/value-domains/batch-confirm", headers=ADMIN_T,
                         json={"ids": [ok.id, ok.id], "reason": "x"})
        assert r3.status_code == 422
        # 只读员（value_domain.read）无 confirm 权限 → 403
        r4 = client.post("/api/v1/value-domains/batch-confirm",
                         headers=_tok(VD_READER_TOKEN),
                         json={"ids": [ok.id], "reason": "x"})
        assert r4.status_code == 403

    def test_resolve_then_confirm(self, client, db_session):
        seed_day4_identities(db_session)
        row = _vd(db_session, table="TR1", code="1", conflict="conflicted")
        db_session.commit()
        r = client.patch(f"/api/v1/value-domains/{row.id}/resolve-conflict",
                         headers=ADMIN_T,
                         json={"meaning": "裁决后含义", "reason": "以词典为准"})
        assert r.status_code == 200
        assert r.json()["data"]["status"] == "pending"  # 解除冲突≠已确认
        r2 = client.post("/api/v1/value-domains/batch-confirm", headers=ADMIN_T,
                         json={"ids": [row.id], "reason": "裁决后确认"})
        assert r2.status_code == 200

    def test_concurrent_conflict_marks_batch_409(self, client, db_session):
        seed_day4_identities(db_session)
        row = _vd(db_session, table="TC1", code="1")
        db_session.commit()
        s2 = SessionLocal()
        s2.execute(select(AssetColumnValueDomain).where(
            AssetColumnValueDomain.id == row.id).with_for_update())
        result = {}

        def _confirm():
            c = TestClient(app)
            result["r"] = c.post("/api/v1/value-domains/batch-confirm",
                                 headers=ADMIN_T,
                                 json={"ids": [row.id], "reason": "并发"})

        t = threading.Thread(target=_confirm)
        t.start()
        time.sleep(0.8)
        s2.execute(text("UPDATE asset.asset_column_value_domains "
                        "SET conflict_status='conflicted' WHERE id=:i"),
                   {"i": row.id})
        s2.commit()
        s2.close()
        t.join(timeout=30)
        assert result["r"].status_code == 409  # 锁定后复核捕获并发冲突


# =====================================================================
# 组 6：关系风险分桶与防误转正
# =====================================================================

def _rev(db, *, ft="HIS.PAT_VISIT", fc="PATIENT_ID", tt="HIS.PAT_MASTER_INDEX",
         tc="PATIENT_ID", vs="sample_pass", ev="plan4 text", conf="A", note=None):
    row = AssetRelationReview(
        from_table=ft, from_columns=fc, to_table=tt, to_columns=tc,
        join_condition=f"{ft}.{fc} = {tt}.{tc}",
        validation_status=vs, source_evidence=ev, confidence=conf,
        review_note=note, review_status="draft")
    db.add(row)
    db.flush()
    return row


class TestRelationRiskBuckets:

    def test_three_buckets_and_priority(self, client, db_session):
        seed_day4_identities(db_session)
        _rev(db_session)                                   # safe：正样本+两端可核实
        _rev(db_session, ft="HIS.LAB_TEST_MASTER", fc="PATIENT_ID,VISIT_ID",
             tt="HIS.PAT_VISIT", tc="PATIENT_ID,VISIT_ID",
             vs="not_tested")                             # caution：待验证
        _rev(db_session, fc="", ev="")                     # risk：列缺失
        db_session.commit()
        s = client.get("/api/v1/relation-reviews/risk-buckets", headers=ADMIN_T)
        assert s.status_code == 200, s.text
        d = s.json()["data"]["buckets"]
        assert d == {"safe": 1, "caution": 1, "risk": 1}
        # 列表 bucket= 过滤与统计一致（分页前过滤）
        for b, expect in (("risk", 1), ("caution", 1), ("safe", 1)):
            r = client.get("/api/v1/relation-reviews",
                           params={"bucket": b, "page_size": 50}, headers=ADMIN_T)
            items = r.json()["data"]["items"]
            assert len(items) == expect
            assert all(i["risk_bucket"] == b for i in items)

    def test_unknown_evidence_not_safe_and_confidence_a(self, client, db_session):
        seed_day4_identities(db_session)
        # 纯文本证据 + confidence A + 正样本：SQL 桶按结构事实可为 safe，
        # 但行级精确解析器必须给 caution（证据格式未知/未声明 validated）
        row = _rev(db_session, ev="legacy string evidence", conf="A")
        db_session.commit()
        _rev(db_session, vs=None, ev="x", conf="A")  # confidence A 无正样本验证
        db_session.commit()
        s2 = client.get("/api/v1/relation-reviews/risk-buckets", headers=ADMIN_T).json()
        assert s2["data"]["buckets"] == {"safe": 1, "caution": 1, "risk": 0}
        from app.services.governance_workbench_service import resolve_relation_risk
        risk = resolve_relation_risk(db_session, row)
        assert risk["bucket"] == "caution"
        assert any(w["code"] == "evidence_unparseable" for w in risk["warnings"])

    def test_dup_both_sides_structural_and_json(self, client, db_session):
        seed_day4_identities(db_session)
        _rev(db_session, ft="HIS.PAT_VISIT", fc="PATIENT_ID",
             tt="HIS.PAT_MASTER_INDEX", tc="PATIENT_ID")
        db_session.flush()
        # 反向同列集合既有关系 → dup_both_sides=risk（优先级压过 sample_pass）
        db_session.add(AssetRelation(
            from_table="HIS.PAT_MASTER_INDEX", from_columns="PATIENT_ID",
            to_table="HIS.PAT_VISIT", to_columns="PATIENT_ID",
            join_condition="rev", confidence="B"))
        # JSON 结构化 dup 信号（SQL 不解析文本 JSON：桶按结构为 safe；
        # 精确解析器必须给 risk —— 审批门禁比列表桶更严）
        json_dup = _rev(db_session, ft="HIS.LAB_TEST_MASTER", fc="PATIENT_ID,VISIT_ID",
                        tt="HIS.PAT_VISIT", tc="PATIENT_ID,VISIT_ID",
                        ev='{"dup_both_sides": true, "validated": true}')
        db_session.commit()
        s = client.get("/api/v1/relation-reviews/risk-buckets", headers=ADMIN_T).json()
        assert s["data"]["buckets"]["risk"] == 1      # 结构 dup
        assert s["data"]["buckets"]["safe"] == 1      # JSON dup 行 SQL 结构合规
        from app.services.governance_workbench_service import resolve_relation_risk
        risk = resolve_relation_risk(db_session, json_dup)
        assert risk["bucket"] == "risk"
        assert any(w["code"] == "dup_both_sides" for w in risk["warnings"])

    def test_zero_sample_needs_risk_ack_and_no_formal_promotion(self, client, db_session):
        seed_day4_identities(db_session)
        # 单列组合避开种子 900002（两列）→ 走新建候选路径
        row = _rev(db_session, ft="HIS.LAB_TEST_MASTER", fc="PATIENT_ID",
                   tt="HIS.PAT_VISIT", tc="PATIENT_ID",
                   ev='{"zero_sample": true, "validated": false}')
        db_session.commit()
        rid = row.id
        r = client.post(f"/api/v1/relation-reviews/{rid}/approve",
                        headers=ADMIN_T, json={"note": "n"})
        assert r.status_code == 400 and r.json()["detail"]["error_code"] == "risk_ack_required"
        # 带 risk_ack + reason → 允许参考批准；created_candidate 不进 formal
        r2 = client.post(f"/api/v1/relation-reviews/{rid}/approve",
                         headers=ADMIN_T,
                         json={"note": "知晓零样本风险，参考使用",
                               "risk_ack": {"acknowledged": True}})
        assert r2.status_code == 200, r2.text
        d = r2.json()["data"]
        assert d["action"] == "created_candidate"
        assert d["relation_layer"] == "candidate"  # formal 不提升
        assert d["risk_bucket"] == "caution"

    def test_hard_risk_missing_columns_rejected_even_with_ack(self, client, db_session):
        seed_day4_identities(db_session)
        row = _rev(db_session, fc="", tc="PATIENT_ID")
        db_session.commit()
        r = client.post(f"/api/v1/relation-reviews/{row.id}/approve",
                        headers=ADMIN_T,
                        json={"note": "带原因", "risk_ack": {"acknowledged": True}})
        assert r.status_code == 400 and r.json()["detail"]["error_code"] == "risk_blocked"

    def test_batch_approve_risk_gate_and_approved_not_formal(self, client, db_session):
        seed_day4_identities(db_session)
        bad = _rev(db_session, fc="", tc="PATIENT_ID")            # 硬风险
        # 单列组合避开种子 formal/两列候选 → 新建候选路径（approved≠formal）
        good = _rev(db_session, ft="HIS.LAB_TEST_MASTER", fc="PATIENT_ID",
                    tt="HIS.PAT_VISIT", tc="PATIENT_ID")
        db_session.commit()
        r = client.post("/api/v1/relation-reviews/batch", headers=ADMIN_T,
                        json={"review_ids": [bad.id, good.id], "action": "approve",
                              "note": "批量"})
        d = r.json()["data"]["results"]
        by_id = {x["review_id"]: x for x in d}
        assert by_id[bad.id]["ok"] is False
        assert by_id[bad.id]["error_code"] == "risk_blocked"
        assert by_id[good.id]["ok"] is True
        # good 批准后：review=approved，新建关系仍非 formal（approved≠formal）
        db_session.rollback()
        fresh = db_session.get(AssetRelationReview, good.id)
        assert fresh.review_status == "approved"
        rel = db_session.get(AssetRelation, fresh.source_relation_id)
        assert (rel.relation_layer or "").lower() != "formal"

    def test_linked_formal_preserves_existing_layers(self, client, db_session):
        """链接既有 formal：approve 只改治理状态，不制造验证事实/不伪造层级。"""
        seed_day4_identities(db_session)
        _rev(db_session)  # 匹配 conftest 种子 formal 900001（PAT_VISIT→PAT_MASTER_INDEX）
        db_session.commit()
        rows = db_session.query(AssetRelationReview).all()
        r = client.post(f"/api/v1/relation-reviews/{rows[-1].id}/approve",
                        headers=ADMIN_T, json={"note": "链接既有"})
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["action"] == "linked_formal"
        assert d["validation_status"] == "verified"  # 既有验证事实原样保留（非本次制造）
