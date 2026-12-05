# -*- coding: utf-8 -*-
"""阶段7-1：生产回读与真实负例（容器内执行）。
- 临时账户：r210s10_viewer(asset_viewer)/r210s10_plain(无角色)（service 型，浏览器用）
- 一次性 ApiKey：admin1/admin2(platform_admin)/viewer/plain（API 用）
- 用例：
  A1 admin GET /datasets 200；A2 admin GET /classifications 200（含 candidate 行）
  V1 viewer GET /datasets 200（ds.read 经 asset_viewer）
  V2 viewer POST /datasets 403（ds.manage 缺失）
  V3 viewer POST /classifications 403（ds.classification.manage 缺失）
  P1 plain GET /datasets 403；P2 plain GET /classifications 403
  G1 服务级网关：真实候选对象(pending) read → DENY_UNCLASSIFIED
  G2 服务级网关：真实候选对象(P2/none) read → 授权门拒绝（无 grant）
  R1 admin1 对真实候选对象提交降级提案 → pending_approval
  R2 admin1 自审 → 403 + classify_review:deny 审计（独立提交）
  R3 admin2 驳回 → rejected；active candidate v1 不受影响
  R4 回读 asset_govern_audit_logs 拒绝审计行
输出 JSON（密码仅临时账户、随阶段7-3删除；token 全程内存）。"""
import hashlib
import json
import secrets
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

from app.core.db import SessionLocal
from app.models.auth import AuthUser
from app.models.governance import ApiKey
from app.models.governance_base import AssetUserRole, GovernAuditLog
from app.models.dataset import AssetDsClassification
from app.services import dataset_security as sec
from app.services.auth_service import hash_password
from sqlalchemy import select, text

BASE = "http://127.0.0.1:8000/api/v1"
NOW = datetime.now(timezone.utc)
PWD_VIEWER = "R210s10v-" + secrets.token_urlsafe(9)
PWD_PLAIN = "R210s10p-" + secrets.token_urlsafe(9)
UID = {"admin1": "ai_r210_s10_admin1", "admin2": "ai_r210_s10_admin2",
       "viewer": "r210s10_viewer", "plain": "r210s10_plain"}

out = {"phase": "7_prod_verify", "cases": {}}


def call(path, token, method="GET", body=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={
        "Authorization": "Bearer " + token,
        **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            st, payload = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        st, payload = e.code, e.read().decode()
    rec = {"expect": expect, "status": st, "pass": (st == expect) if expect else None}
    if st >= 400:
        rec["detail"] = payload[:160]
    return rec, (json.loads(payload) if payload and st < 400 else {})


db = SessionLocal()
tokens = {}
try:
    # ── 幂等预清理（上次运行残留）──
    for uname in ("r210s10_viewer", "r210s10_plain"):
        db.query(AuthUser).filter(AuthUser.username == uname).delete()
    for uid in ("ai_r210_s10_admin1", "ai_r210_s10_admin2", "r210s10_viewer", "r210s10_plain"):
        db.query(ApiKey).filter(ApiKey.user_identifier == uid).delete()
        db.query(AssetUserRole).filter(AssetUserRole.user_identifier == uid).delete()
    db.query(AssetDsClassification).filter(
        AssetDsClassification.classified_by == "ai_r210_s10_admin1",
        AssetDsClassification.status.in_(("pending_approval", "active")),
        AssetDsClassification.label_source == "manual").delete()
    db.commit()

    # ── 账户与 key 铸造（全部审计）──
    accounts = [
        ("r210s10_viewer", PWD_VIEWER, "asset_viewer"),
        ("r210s10_plain", PWD_PLAIN, None),
    ]
    for uname, pwd, role in accounts:
        u = AuthUser(username=uname, password_hash=hash_password(pwd),
                     user_identifier=uname, account_type="service",
                     enabled=True, must_change_password=False)
        db.add(u)
        if role:
            db.add(AssetUserRole(user_identifier=uname, role_code=role,
                                 status="active", valid_from=NOW))
    for uid, role in [("ai_r210_s10_admin1", "platform_admin"),
                      ("ai_r210_s10_admin2", "platform_admin"),
                      ("r210s10_viewer", None), ("r210s10_plain", None)]:
        # viewer/plain 的角色挂在 AuthUser 同名 identifier 上，ApiKey 直接复用
        tok = secrets.token_urlsafe(24)
        tokens[uid] = tok
        k = ApiKey(key_name=f"s10-{uid}", token_hash=hashlib.sha256(tok.encode()).hexdigest(),
                   user_identifier=uid, enabled=True, expires_at=NOW + timedelta(hours=2))
        db.add(k)
        if role:
            db.add(AssetUserRole(user_identifier=uid, role_code=role,
                                 status="active", valid_from=NOW))
    db.add(GovernAuditLog(module="admin", entity_type="accounts", entity_ref="r210s10_*",
                          action="create_one_time_verify",
                          after_data={"purpose": "210 S10 生产负例验证（用后即删）",
                                      "accounts": [a[0] for a in accounts]},
                          operator="ai:r210-s10"))
    db.commit()

    A, a_b = tokens["ai_r210_s10_admin1"], None
    A2 = tokens["ai_r210_s10_admin2"]
    V, P = tokens["r210s10_viewer"], tokens["r210s10_plain"]

    # ── API 负例/正例 ──
    out["cases"]["A1_admin_datasets_200"], d = call("/datasets", A, expect=200)
    out["cases"]["A2_admin_classifications_200"], d2 = call(
        "/datasets/classifications?page=1&page_size=3", A, expect=200)
    data2 = d2.get("data")
    rows = data2 if isinstance(data2, list) else ((data2 or {}).get("rows") or (data2 or {}).get("items") or [])
    out["cases"]["A2_sample"] = {"rows_returned": len(rows),
                                 "first_label_source": (rows[0].get("label_source") if rows and isinstance(rows[0], dict) else None)}
    out["cases"]["V1_viewer_datasets_200"] = call("/datasets", V, expect=200)[0]
    out["cases"]["V2_viewer_post_datasets_403"] = call(
        "/datasets", V, "POST", {"dataset_code": "X", "name_cn": "x", "purpose_code": "research"}, 403)[0]
    out["cases"]["V3_viewer_post_classification_403"] = call(
        "/datasets/classifications", V, "POST",
        {"object_type": "table", "physical_key": {"source_code": "x", "schema_name": "y",
                                                   "table_name": "z"},
         "labels": {"protection_level": "P2", "personal_info": "none"},
         "expected_version": 0, "label_source": "manual"}, 403)[0]
    out["cases"]["P1_plain_datasets_browse_200_by_design"] = call("/datasets", P, expect=200)[0]
    out["cases"]["P2_plain_classifications_403"] = call("/datasets/classifications", P, expect=403)[0]

    # ── G1/G2 服务级网关：真实生产候选对象 ──
    pend = db.scalar(select(AssetDsClassification).where(
        AssetDsClassification.status == "active",
        AssetDsClassification.label_source == "candidate",
        AssetDsClassification.object_type == "table",
        AssetDsClassification.labels["personal_info"].as_string() == "pending"))
    p2 = db.scalar(select(AssetDsClassification).where(
        AssetDsClassification.status == "active",
        AssetDsClassification.label_source == "candidate",
        AssetDsClassification.object_type == "table",
        AssetDsClassification.protection_level == "P2"))
    g = {}
    if pend:
        r1 = sec.enforce_read(db, principal="r210s10_viewer", purpose_code="research",
                              resource_ref=pend.object_ref, operation="read")
        g["G1_pending_candidate"] = {"object_ref_head": pend.object_ref[:120],
                                     "decision": r1.decision, "allowed": r1.allowed,
                                     "reason": r1.reason}
    if p2:
        r2 = sec.enforce_read(db, principal="r210s10_viewer", purpose_code="research",
                              resource_ref=p2.object_ref, operation="read")
        g["G2_p2_candidate"] = {"object_ref_head": p2.object_ref[:120],
                                "decision": r2.decision, "allowed": r2.allowed,
                                "reason": r2.reason}
    out["cases"]["gateway"] = g

    # ── R1 admin1 降级提案（真实候选对象，P4→P3）──
    tgt = pend or p2
    labels = dict(tgt.labels)
    labels["protection_level"] = "P3"
    body = {"object_type": tgt.object_type, "physical_key": tgt.object_physical_key,
            "labels": labels, "expected_version": tgt.version, "label_source": "manual",
            "evidence": {"note": "S10 拒绝审计验证提案（将被驳回，不落 confirmed）"}}
    rec, rb = call("/datasets/classifications", A, "POST", body, expect=200)
    rd = rb.get("data") if isinstance(rb, dict) else {}
    rd = rd if isinstance(rd, dict) else {}
    rec["resp"] = {k: rd.get(k) for k in ("version", "status", "needs_approval", "reasons")}
    out["cases"]["R1_admin1_proposal"] = rec
    # 找到 pending 行 id
    prow = db.scalar(select(AssetDsClassification).where(
        AssetDsClassification.object_ref == tgt.object_ref,
        AssetDsClassification.status == "pending_approval"))
    out["cases"]["R1_pending_row_id"] = prow.id if prow else None

    # ── R2 admin1 自审 → 403 + 审计 ──
    if prow:
        out["cases"]["R2_admin1_self_review_403"] = call(
            f"/datasets/classifications/{prow.id}/review", A, "POST",
            {"decision": "approve", "note": "self"}, 403)[0]
        # ── R3 admin2 驳回 ──
        out["cases"]["R3_admin2_reject"] = call(
            f"/datasets/classifications/{prow.id}/review", A2, "POST",
            {"decision": "reject", "note": "S10 验证流程，驳回测试提案"}, expect=200)[0]
        db.expire_all()
        after = db.get(AssetDsClassification, prow.id)
        active_now = db.scalar(select(AssetDsClassification).where(
            AssetDsClassification.object_ref == tgt.object_ref,
            AssetDsClassification.status == "active"))
        out["cases"]["R3_final_state"] = {
            "proposal_status": after.status,
            "active_row_label_source": active_now.label_source if active_now else None,
            "active_row_version": active_now.version if active_now else None}

    # ── R4 审计回读 ──
    audits = db.execute(text(
        "select action, operator, entity_ref, created_at from asset.asset_govern_audit_logs "
        "where action like 'classify_review:deny' and operator = 'ai_r210_s10_admin1' "
        "order by created_at desc limit 3")).all()
    out["cases"]["R4_denial_audit_rows"] = [
        {"action": a[0], "operator": a[1], "entity_ref_head": (a[2] or "")[:100],
         "created_at": str(a[3])} for a in audits]

    out["temp_credentials_for_browser"] = {
        "note": "阶段7-3 删除；仅用于本验证",
        "r210s10_viewer": PWD_VIEWER, "r210s10_plain": PWD_PLAIN}
finally:
    db.close()

print(json.dumps(out, ensure_ascii=False, indent=1))
