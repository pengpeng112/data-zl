"""PKG-DAY4-PRO：三类治理快审共享服务（分类/值域/关系）。

定位（计划 §六）：人工快审能力的共享校验/换绑/聚合逻辑，供
datasets.py / value_domains.py / relation_reviews.py 路由薄壳调用；
不向三个主 API 文件继续堆核心逻辑。全部状态机复用既有语义：

分类（AssetDsClassification）
- status（active|superseded|retired|pending_approval）与 label_source
  （manual|candidate|confirmed）是两个维度：candidate≠pending_approval、
  active≠confirmed，本服务任何路径不做二者互换推断。
- 批量候选转正一律独立审批（force_review）：不原地把 candidate 改
  confirmed，不循环调用内部 commit 的路由函数；批审全批预检+单事务
  全有或全无（混自审整批 403、过期/hash/CAS 冲突整批 409）。
- 拒绝审计独立事务提交：主体事务回滚后记录仍在。

规则命中口径（match_mode，evidence JSONB 的 SQL 表达式）
- rule_matched：evidence 为 JSON 对象且存在明确命中信号——
  name_signal=true（JSON 布尔）、domain/comment 为非空白字符串。
  生产候选生成器（r210 S6 导入链路）实测形状即 {name_signal, domain,
  comment}，样本 270,787 条（2026-11-16 复核，day4 baseline 留档）。
- undecided：evidence 明确无命中——no_rule_hit=true 或
  suggestion_level=undecided，或具备生成器规范键但全部为负值。
- unknown：evidence 缺失/非对象/无任何可识别依据键。
- protection_level 不参与判定（只有 P4 不能证明规则命中）。

值域（AssetColumnValueDomain）
- column-groups 聚合先主表计数、再按页键批量聚合证据，避免证据 join
  使 pending/confirmed 数量翻倍；sample 口径为"每来源累计观测计数"，
  不是唯一患者/唯一样本数。

关系风险分桶（AssetRelationReview）
- SQL 谓词（relation_risk_bucket_expr）供 risk-buckets 统计与
  list bucket= 过滤共用，分页前执行；仅基于结构化事实：
  端点/列完整性（列缺失或无法成对→risk）、反向重复（dup→risk）、
  validation_status 正样本词表、两端在注册表可核实（计数=1）。
- confidence 不参与 safe 判定（confidence A 不自动判 safe）。
- PG14 无 pg_input_is_valid，source_evidence/review_note 的结构化
  JSON 信号只在 Python 精确解析器（resolve_relation_risk）中处理：
  未知/不可解析格式归 caution（证据不足），绝不因字符串含 "pass"
  判 safe。审批门禁（assert_approvable_risk）以精确解析器为准，
  比严格于 SQL 桶时以门禁为准（防绕过 UI）。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, case, func, literal, or_, select, text
from sqlalchemy.orm import Session

from ..models.asset import AssetRelationReview
from ..models.dataset import AssetDsClassification, AssetDsDataset, AssetDsDatasetVersion
from ..models.governance_base import GovernAuditLog, GovernChangeRequest
from ..models.value_domain import (
    AssetColumnValueDomain,
    AssetColumnValueDomainEvidence,
)
from . import dataset_security as sec
from . import value_domain_service as vds

MATCH_MODES = ("rule_matched", "undecided", "unknown")

# =====================================================================
# Part 1：分类——规则命中 SQL 表达式 / 共享筛选 / 汇总
# =====================================================================


def classification_match_mode_expr():
    """rule_matched/undecided/unknown 的共享 SQL 表达式（模块 docstring 口径）。"""
    ev = AssetDsClassification.evidence
    jt = func.jsonb_typeof

    def _txt(key: str):
        return ev.op("->>")(key)

    def _node(key: str):
        return ev.op("->")(key)

    name_hit = and_(
        jt(_node("name_signal")) == "boolean", _txt("name_signal") == "true"
    )
    domain_hit = and_(
        jt(_node("domain")) == "string",
        func.btrim(func.coalesce(_txt("domain"), "")) != "",
    )
    comment_hit = and_(
        jt(_node("comment")) == "string",
        func.btrim(func.coalesce(_txt("comment"), "")) != "",
    )
    positive = or_(name_hit, domain_hit, comment_hit)
    no_rule_hit = and_(
        jt(_node("no_rule_hit")) == "boolean", _txt("no_rule_hit") == "true"
    )
    undecided_level = _txt("suggestion_level") == "undecided"
    # 生成器规范形状（键存在且类型正确）但无正信号 → 明确无命中
    has_shape = or_(
        jt(_node("name_signal")) == "boolean",
        jt(_node("domain")) == "string",
        jt(_node("comment")) == "string",
        jt(_node("no_rule_hit")) == "boolean",
        jt(_node("suggestion_level")) == "string",
    )
    return case(
        (ev.is_(None), literal("unknown")),
        (jt(ev) != "object", literal("unknown")),
        (positive, literal("rule_matched")),
        (or_(no_rule_hit, undecided_level, has_shape), literal("undecided")),
        else_=literal("unknown"),
    )


def apply_classification_filters(
    stmt,
    *,
    object_type: str | None = None,
    include_pending: bool = True,
    status: str | None = None,
    label_source: str | None = None,
    protection_level: str | None = None,
    match_mode: str | None = None,
    keyword: str | None = None,
):
    """分类列表/汇总共用的 SQL WHERE 构造（全部在数据库执行，不 Python 过滤）。"""
    if object_type:
        stmt = stmt.where(AssetDsClassification.object_type == object_type)
    if not include_pending:
        stmt = stmt.where(AssetDsClassification.status == "active")
    if status:
        stmt = stmt.where(AssetDsClassification.status == status)
    if label_source:
        stmt = stmt.where(AssetDsClassification.label_source == label_source)
    if protection_level:
        stmt = stmt.where(AssetDsClassification.protection_level == protection_level)
    if match_mode:
        if match_mode not in MATCH_MODES:
            raise HTTPException(
                status_code=422, detail=f"match_mode 仅允许 {list(MATCH_MODES)}"
            )
        stmt = stmt.where(classification_match_mode_expr() == match_mode)
    if keyword:
        kw = f"%{keyword}%"
        pk = AssetDsClassification.object_physical_key
        # 参数化 ilike，不拼 SQL；物理键 JSONB 按实际 PG 表达式取可读字段
        stmt = stmt.where(
            or_(
                AssetDsClassification.object_ref.ilike(kw),
                pk.op("->>")("table_name").ilike(kw),
                pk.op("->>")("column_name").ilike(kw),
                pk.op("->>")("schema_name").ilike(kw),
                pk.op("->>")("source_code").ilike(kw),
            )
        )
    return stmt


def classification_item_payload(row: AssetDsClassification, match_mode: str | None) -> dict:
    return {
        "id": row.id,
        "object_type": row.object_type,
        "object_ref": row.object_ref,
        "version": row.version,
        "status": row.status,
        "label_source": row.label_source,
        "protection_level": row.protection_level,
        "labels": row.labels,
        "classified_by": row.classified_by,
        "evidence": row.evidence,
        "retention_until": row.retention_until.isoformat() if row.retention_until else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "match_mode": match_mode,
        "proposal_hash": row.proposal_hash,
    }


def classification_summary(db: Session) -> dict:
    """当前有效分类对象统计（superseded/retired 不计当前；维度可重叠，不做假加总）。

    PKG-FIX-3 S3 性能修订（27 万行实测，零迁移）：主聚合查询原先把
    classification_match_mode_expr（多层 JSONB typeof/->>/btrim CASE）在
    3 个 FILTER 聚合里各算一遍，Aggregate 单段即 ~4.2s（temp 溢出 9MB）。
    现主查询剥离全部 JSONB 计算（只留 distinct 计数与状态计数），
    rule_matched/undecided/unknown_candidates 复用下方 by_match 分组查询
    （active+candidate 口径与本函数原 FILTER 完全一致），单表扫描次数不变。
    对象去重改为子查询 DISTINCT (object_type, object_ref)：两列均 NOT NULL 且
    值域不含分隔符 \x1f，与原 count(distinct concat_ws) 计数严格等价；
    走 uq_ds_cls_object_version 唯一索引 index-only 扫描 + Unique 节点，
    免除 27 万行 concat_ws 哈希/排序溢出（实测该段 2.97s → 毫秒级）。
    """
    active = AssetDsClassification.status == "active"
    active_pairs = (
        select(AssetDsClassification.object_type, AssetDsClassification.object_ref)
        .where(active)
        .distinct()
        .subquery()
    )
    row = db.execute(
        select(
            select(func.count()).select_from(active_pairs).scalar_subquery()
            .label("objects"),
            func.count().filter(
                and_(active, AssetDsClassification.label_source == "confirmed")
            ).label("confirmed"),
            func.count().filter(
                AssetDsClassification.status == "pending_approval"
            ).label("pending_approval"),
        ).select_from(AssetDsClassification)
    ).one()

    by_level = {
        r[0]: r[1]
        for r in db.execute(
            select(AssetDsClassification.protection_level, func.count())
            .where(active).group_by(AssetDsClassification.protection_level)
        ).all()
    }
    source_key = func.coalesce(
        AssetDsClassification.object_physical_key.op("->>")("source_code"), "unknown"
    )
    by_source = {
        r[0]: r[1]
        for r in db.execute(
            select(source_key, func.count()).where(active).group_by(source_key)
        ).all()
    }
    expr = classification_match_mode_expr().label("mm")
    candidate = AssetDsClassification.label_source == "candidate"
    by_match = {
        r[0]: r[1]
        for r in db.execute(
            select(expr, func.count())
            .where(active, candidate).group_by(expr)
        ).all()
    }
    return {
        "current_effective_objects": int(row.objects or 0),
        "confirmed": int(row.confirmed or 0),
        "pending_approval": int(row.pending_approval or 0),
        "rule_matched_candidates": int(by_match.get("rule_matched") or 0),
        "undecided_candidates": int(by_match.get("undecided") or 0),
        "unknown_candidates": int(by_match.get("unknown") or 0),
        "by_protection_level": by_level,
        "by_source": by_source,
        "by_match_mode": by_match,
        "dimensions_note": (
            "current_effective_objects 按 (object_type,object_ref) 去重且仅计 status=active；"
            "rule_matched/undecided/unknown_candidates 是其中 label_source=candidate 的交叉维度，"
            "三者之和=当前有效候选对象数；confirmed 为 active 且 label_source=confirmed 的行数；"
            "pending_approval 为待审批提案行数（不在当前有效口径内）。各维度可重叠，不做加总。"
        ),
    }


# =====================================================================
# Part 2：分类——批提案 / 批审（全批预检 + 单事务全有或全无）
# =====================================================================


def classification_proposal_hash(ref: str, version: int, labels: dict) -> str:
    """提案绑定 hash（与单条审批口径一致；datasets.py 复用同一实现）。"""
    payload = json.dumps({"ref": ref, "version": version, "labels": labels},
                         sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def audit_denial_standalone(db: Session, action: str, entity_ref: str, operator: str,
                            detail: dict | None = None) -> None:
    """拒绝审计：独立事务提交，业务事务回滚后仍可回读（210 F09 语义）。"""
    db.add(GovernAuditLog(module="dataset", entity_type="classification",
                          entity_ref=entity_ref, action=action, operator=operator,
                          after_data={"detail": detail or {}}))
    try:
        db.commit()
    except Exception:
        db.rollback()


def _item_errors(status_code: int, errors: list[dict], message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"message": message, "items": errors})


def _object_occupied(db: Session, row: AssetDsClassification):
    return db.scalar(select(AssetDsClassification).where(
        AssetDsClassification.object_type == row.object_type,
        AssetDsClassification.object_ref == row.object_ref,
        AssetDsClassification.version == row.version + 1))


def batch_propose_classifications(db: Session, principal: str, items: list[dict]) -> dict:
    """候选批量转正提案：一律独立审批（force_review），不原地把 candidate 改 confirmed。

    items 每项：candidate_id / expected_active_version / expected_candidate_version /
    labels（人工确认标签）/ reason。
    """
    if not isinstance(items, list) or not (1 <= len(items) <= 100):
        raise HTTPException(status_code=422, detail="items 必须为 1—100 项")
    seen_ids: set[int] = set()
    for it in items:
        cid = it.get("candidate_id") if isinstance(it, dict) else None
        if not isinstance(cid, int):
            raise _item_errors(422, [{"candidate_id": cid, "error": "candidate_id 必须为整数"}],
                               "批提案校验失败")
        if cid in seen_ids:
            raise _item_errors(422, [{"candidate_id": cid, "error": "candidate_id 重复"}],
                               "批提案校验失败")
        seen_ids.add(cid)

    # ---- Phase 1：只读预检（无写入）----
    plans = []
    seen_objects: set[tuple[str, str]] = set()
    for it in items:
        cid = it["candidate_id"]
        err = None
        row = db.get(AssetDsClassification, cid)
        if row is None:
            err = "候选不存在"
        elif row.status != "active" or row.label_source != "candidate":
            err = f"不是当前有效候选（status={row.status}, label_source={row.label_source}）"
        if err is None and it.get("expected_candidate_version") != row.version:
            err = f"expected_candidate_version 不匹配（当前 v{row.version}）"
        if err is None and it.get("expected_active_version") != row.version:
            err = f"expected_active_version 不匹配（对象当前 active v{row.version}）"
        if err is None:
            try:
                labels = sec.validate_labels(it.get("labels") or {})
                nxt = sec.resolve_policy(labels, strict=True)
            except sec.PolicyValidationError as e:
                err = f"标签非法: {e}"
        if err is None:
            obj_key = (row.object_type, row.object_ref)
            if obj_key in seen_objects:
                err = "同对象在批内重复提交"
            else:
                seen_objects.add(obj_key)
        if err is None and row.object_type == "dataset_version":
            parts = row.object_ref.split(":")
            code, vid = parts[1], int(parts[2])
            v = db.get(AssetDsDatasetVersion, vid)
            d = db.get(AssetDsDataset, v.dataset_id) if (v and v.dataset_id) else None
            if v is None or d is None or d.dataset_code != code:
                err = "对象键指向不存在的 dataset/version"
        if err is None and _object_occupied(db, row) is not None:
            err = f"已存在 v{row.version + 1} 变更提案，先处置"
        if err is not None:
            raise _item_errors(
                409 if ("不匹配" in err or "已存在" in err) else 422,
                [{"candidate_id": cid, "error": err}], "批提案校验失败（整批未写入）")
        plans.append([row, labels, nxt, str(it.get("reason") or "")[:500]])

    # ---- Phase 2：稳定顺序锁定当前候选行（=当前 active 行）并复核 CAS ----
    plans.sort(key=lambda p: (p[0].object_ref, p[0].id))
    db.scalars(
        select(AssetDsClassification)
        .where(AssetDsClassification.id.in_([p[0].id for p in plans]))
        .with_for_update().order_by(AssetDsClassification.object_ref)
        .execution_options(populate_existing=True)
    ).all()
    for row, _, _, _ in plans:
        db.refresh(row)
        if row.status != "active" or row.label_source != "candidate":
            raise _item_errors(409, [{"candidate_id": row.id,
                                      "error": "锁定后复核失败：候选已被变更"}],
                               "批提案 CAS 冲突（整批未写入）")
        if _object_occupied(db, row) is not None:
            raise _item_errors(409, [{"candidate_id": row.id,
                                      "error": f"锁定后复核失败：已存在 v{row.version + 1} 提案"}],
                               "批提案 CAS 冲突（整批未写入）")

    # ---- Phase 3：单事务创建全部提案（一律 pending_approval，不判断 needs）----
    results = []
    for row, labels, nxt, reason in plans:
        proposal = AssetDsClassification(
            object_type=row.object_type, object_ref=row.object_ref,
            labels=labels, protection_level=nxt.protection_level,
            version=row.version + 1, prev_version=row.version,
            classified_by=principal, classification_schema_version="b02_v1",
            object_physical_key=row.object_physical_key,
            label_source="manual",
            evidence={"supersedes_candidate_id": row.id,
                      "superseded_label_source": row.label_source,
                      "reason": reason},
            status="pending_approval",
            proposal_hash=classification_proposal_hash(
                row.object_ref, row.version + 1, labels),
        )
        db.add(proposal)
        db.flush()
        db.add(GovernChangeRequest(
            module="dataset", entity_type="classification", entity_ref=row.object_ref,
            request_type="classification_batch_promote",
            request_payload={"labels": labels,
                             "from_version": row.version, "to_version": proposal.version,
                             "proposal_hash": proposal.proposal_hash,
                             "supersedes_candidate_id": row.id},
            requested_by=principal, approval_status="pending", note=reason,
        ))
        db.add(GovernAuditLog(
            module="dataset", entity_type="classification", entity_ref=row.object_ref,
            action="batch_propose", operator=principal,
            after_data={"detail": {"proposal_id": proposal.id,
                                   "from_candidate": row.id,
                                   "to_version": proposal.version,
                                   "protection_level": nxt.protection_level,
                                   "reason": reason}}))
        results.append({
            "candidate_id": row.id, "proposal_id": proposal.id,
            "object_ref": row.object_ref, "version": proposal.version,
            "protection_level": nxt.protection_level,
            "proposal_hash": proposal.proposal_hash, "status": "pending_approval",
        })
    db.add(GovernAuditLog(
        module="dataset", entity_type="classification", entity_ref="batch",
        action="batch_propose_summary", operator=principal,
        after_data={"detail": {"count": len(results)}}))
    db.commit()
    return {"proposed": len(results), "items": results,
            "policy": "all_or_nothing", "force_review": True}


def batch_review_classifications(db: Session, principal: str, items: list[dict],
                                 note: str | None = None) -> dict:
    """批审批：全批预检 + 单事务全有或全无；混自审整批 403，任何冲突整批 409。"""
    if not isinstance(items, list) or not (1 <= len(items) <= 100):
        raise HTTPException(status_code=422, detail="items 必须为 1—100 项")
    seen: set[int] = set()
    for it in items:
        pid = it.get("proposal_id") if isinstance(it, dict) else None
        if not isinstance(pid, int) or pid in seen:
            raise _item_errors(422, [{"proposal_id": it.get("proposal_id") if isinstance(it, dict) else None,
                                      "error": "proposal_id 必须为不重复整数"}],
                               "批审批校验失败")
        seen.add(pid)

    # ---- Phase 1：只读预检 ----
    rows: list[AssetDsClassification] = []
    self_items: list[int] = []
    for it in items:
        pid = it["proposal_id"]
        err = None
        row = db.get(AssetDsClassification, pid)
        if row is None or row.status != "pending_approval":
            err = "待审批提案不存在"
        if err is None and row.classified_by == principal:
            self_items.append(pid)
            continue
        if err is None and it.get("expected_version") != row.version:
            err = f"expected_version 不匹配（当前 v{row.version}）"
        if err is None and it.get("proposal_hash") != classification_proposal_hash(
                row.object_ref, row.version, row.labels):
            err = "提案 hash 失效（内容已变动）"
        if err is None and it.get("decision") not in ("approve", "reject"):
            err = "decision 必须为 approve|reject"
        if err is None:
            try:
                sec.validate_labels(row.labels)
                sec.resolve_policy(row.labels, strict=True)
            except sec.PolicyValidationError as e:
                err = f"标签非法: {e}"
        if err is not None:
            raise _item_errors(409, [{"proposal_id": pid, "error": err}],
                               "批审批校验失败（整批未写入）")
        rows.append(row)

    if self_items:
        # 混入自审 → 整批 403；拒绝审计独立提交（业务零写入，回读仍在）
        audit_denial_standalone(db, "batch_review:deny", "batch", principal,
                                {"reason": "审批人与提案人相同（职责分离）",
                                 "self_items": self_items, "batch_size": len(items)})
        raise HTTPException(status_code=403,
                            detail={"message": "批内含本人提案，整批拒绝（职责分离）",
                                    "self_proposal_ids": self_items})

    # ---- Phase 2：稳定顺序锁定（提案行 + 各对象当前 active 行）----
    rows.sort(key=lambda r: (r.object_ref, r.id))
    locked_map = {
        r.id: r for r in db.scalars(
            select(AssetDsClassification)
            .where(AssetDsClassification.id.in_([r.id for r in rows]))
            .with_for_update().order_by(AssetDsClassification.object_ref,
                                        AssetDsClassification.id)
            .execution_options(populate_existing=True)).all()
    }
    obj_refs = sorted({r.object_ref for r in rows})
    active_by_ref: dict[str, AssetDsClassification] = {}
    for a in db.scalars(
            select(AssetDsClassification).where(
                AssetDsClassification.object_ref.in_(obj_refs),
                AssetDsClassification.status == "active",
            ).with_for_update().order_by(AssetDsClassification.object_ref)
            .execution_options(populate_existing=True)).all():
        active_by_ref[a.object_ref] = a  # 同对象唯一 active（部分唯一索引兜底）

    for row in rows:
        cur = locked_map.get(row.id)
        if cur is None or cur.status != "pending_approval":
            raise _item_errors(409, [{"proposal_id": row.id,
                                      "error": "锁定后复核失败：提案已被处置"}],
                               "批审批 CAS 冲突（整批未写入）")
        it = next(x for x in items if x["proposal_id"] == row.id)
        if it["decision"] == "approve" and row.prev_version is not None:
            cur_active = active_by_ref.get(row.object_ref)
            if cur_active is None or cur_active.version != row.prev_version:
                raise _item_errors(
                    409, [{"proposal_id": row.id,
                           "error": "提案过期（对象 active 版本已变动，需重提）"}],
                    "批审批 CAS 冲突（整批未写入）")

    # ---- Phase 3：单事务执行全部决策 ----
    from . import dataset_products as prod  # 局部导入避免环

    outcomes = []
    for row in rows:
        it = next(x for x in items if x["proposal_id"] == row.id)
        reason = str(it.get("reason") or note or "")[:500]
        if it["decision"] == "approve":
            prev_active = active_by_ref.get(row.object_ref)
            if prev_active is not None and prev_active.id != row.id:
                prev_active.status = "superseded"
                prod.record_revocation(db, "policy", row.object_ref,
                                       "标签被新版本取代（批审批）", principal,
                                       target_id=prev_active.id)
            row.status = "active"
            row.label_source = "confirmed"
            row.effective_at = datetime.now(timezone.utc)
            active_by_ref[row.object_ref] = row
            outcome = {"proposal_id": row.id, "decision": "approve",
                       "status": "active", "version": row.version}
        else:
            row.status = "retired"
            outcome = {"proposal_id": row.id, "decision": "reject", "status": "retired"}
        cr = db.scalar(select(GovernChangeRequest).where(
            GovernChangeRequest.entity_ref == row.object_ref,
            GovernChangeRequest.requested_by == row.classified_by,
            GovernChangeRequest.approval_status == "pending",
            GovernChangeRequest.request_type.in_(
                ["classification_change", "classification_batch_promote"]),
        ).order_by(GovernChangeRequest.id.desc()))
        if cr is not None:
            cr.approval_status = "approved" if it["decision"] == "approve" else "rejected"
            cr.approved_by = principal
            cr.after_data = {"proposal_id": row.id, "final_version": row.version,
                             "status": row.status}
        db.add(GovernAuditLog(
            module="dataset", entity_type="classification", entity_ref=row.object_ref,
            action=f"batch_review_{it['decision']}", operator=principal,
            after_data={"detail": {"proposal_id": row.id, "version": row.version,
                                   "reason": reason}}))
        outcomes.append(outcome)

    db.add(GovernAuditLog(
        module="dataset", entity_type="classification", entity_ref="batch",
        action="batch_review_summary", operator=principal,
        after_data={"detail": {"approved": sum(1 for o in outcomes if o["decision"] == "approve"),
                               "rejected": sum(1 for o in outcomes if o["decision"] == "reject"),
                               "batch_size": len(outcomes)}}))
    db.commit()
    approved = sum(1 for o in outcomes if o["decision"] == "approve")
    return {"approved": approved, "rejected": len(outcomes) - approved,
            "items": outcomes, "policy": "all_or_nothing"}


# =====================================================================
# Part 3：值域——字段聚类 column-groups / batch-confirm
# =====================================================================


_GROUP_KEYS = (
    AssetColumnValueDomain.system_code,
    AssetColumnValueDomain.source_code,
    AssetColumnValueDomain.schema_name,
    AssetColumnValueDomain.table_name,
    AssetColumnValueDomain.column_name,
)


def column_groups(db: Session, *, sort: str = "conflicted_first",
                  keyword: str | None = None, system_code: str | None = None,
                  source_code: str | None = None, table_name: str | None = None,
                  column_name: str | None = None, conflicted_only: bool = False,
                  page: int = 1, page_size: int = 20) -> dict:
    """按完整键 (system/source/schema/table/column) 分组聚合。

    聚合先主表（分页），再对本页键批量聚合证据——不做证据 join，避免
    pending/confirmed 数量翻倍。sample_count 为每来源累计观测计数口径。
    PKG-FIX-1：conflicted_only=True 时在聚合层 HAVING 仅保留 conflicted>0 的字段组。
    """
    stmt = select(
        *_GROUP_KEYS,
        func.count().label("total_codes"),
        func.count().filter(AssetColumnValueDomain.status == "pending").label("pending"),
        func.count().filter(AssetColumnValueDomain.status == "confirmed").label("confirmed"),
        func.count().filter(AssetColumnValueDomain.status == "deprecated").label("deprecated"),
        func.count().filter(
            AssetColumnValueDomain.conflict_status == "conflicted").label("conflicted"),
        func.max(AssetColumnValueDomain.updated_at).label("last_updated"),
    ).select_from(AssetColumnValueDomain).group_by(*_GROUP_KEYS)
    if conflicted_only:
        stmt = stmt.having(
            func.count().filter(
                AssetColumnValueDomain.conflict_status == "conflicted") > 0)
    if keyword:
        kw = f"%{keyword}%"
        stmt = stmt.where(or_(
            AssetColumnValueDomain.system_code.ilike(kw),
            AssetColumnValueDomain.source_code.ilike(kw),
            AssetColumnValueDomain.table_name.ilike(kw),
            AssetColumnValueDomain.column_name.ilike(kw),
        ))
    if system_code:
        stmt = stmt.where(AssetColumnValueDomain.system_code == system_code)
    if source_code:
        stmt = stmt.where(AssetColumnValueDomain.source_code == source_code)
    if table_name:
        stmt = stmt.where(AssetColumnValueDomain.table_name == table_name)
    if column_name:
        stmt = stmt.where(AssetColumnValueDomain.column_name == column_name)

    if sort == "conflicted_first":
        order = [func.count().filter(
            AssetColumnValueDomain.conflict_status == "conflicted").desc(),
            func.count().filter(AssetColumnValueDomain.status == "pending").desc(),
            *_GROUP_KEYS]
    elif sort == "pending_first":
        order = [func.count().filter(
            AssetColumnValueDomain.status == "pending").desc(),
            *_GROUP_KEYS]
    else:
        raise HTTPException(status_code=422,
                            detail="sort 仅允许 conflicted_first|pending_first")

    total = db.scalar(select(func.count()).select_from(
        stmt.order_by(None).subquery())) or 0
    rows = db.execute(
        stmt.order_by(*order).offset((page - 1) * page_size).limit(page_size)
    ).all()

    # 本页键的证据批量聚合（按组分键，不与主表 join）
    keys = [(r[0], r[1], r[2], r[3], r[4]) for r in rows]
    ev_by_group: dict[tuple, dict] = {}
    if keys:
        from sqlalchemy import tuple_
        ev_rows = db.execute(
            select(
                *_GROUP_KEYS,
                AssetColumnValueDomainEvidence.source_type,
                func.count().label("evidence_count"),
                func.sum(func.coalesce(
                    AssetColumnValueDomainEvidence.sample_count, 0)).label("sample_sum"),
                func.max(AssetColumnValueDomainEvidence.observed_at).label("last_observed"),
            )
            .select_from(AssetColumnValueDomain)
            .join(AssetColumnValueDomainEvidence,
                  AssetColumnValueDomainEvidence.domain_id == AssetColumnValueDomain.id)
            .where(tuple_(*_GROUP_KEYS).in_(keys))
            .group_by(*_GROUP_KEYS, AssetColumnValueDomainEvidence.source_type)
        ).all()
        for er in ev_rows:
            g = (er[0], er[1], er[2], er[3], er[4])
            slot = ev_by_group.setdefault(g, {"evidence_count": 0, "sources": []})
            slot["evidence_count"] += int(er[6] or 0)
            slot["sources"].append({
                "source_type": er[5],
                "evidence_count": int(er[6] or 0),
                "sample_count_cumulative": int(er[7] or 0),
                "last_observed_at": er[8].isoformat() if er[8] else None,
            })

    items = []
    for r in rows:
        g = (r[0], r[1], r[2], r[3], r[4])
        ev = ev_by_group.get(g, {"evidence_count": 0, "sources": []})
        items.append({
            "system_code": r[0], "source_code": r[1], "schema_name": r[2],
            "table_name": r[3], "column_name": r[4],
            "total_codes": int(r[5]), "status_counts": {
                "pending": int(r[6]), "confirmed": int(r[7]), "deprecated": int(r[8]),
            },
            "conflicted": int(r[9]),
            "last_updated": r[10].isoformat() if r[10] else None,
            "evidence_count": ev["evidence_count"],
            "evidence_sources": sorted(ev["sources"], key=lambda s: -s["evidence_count"]),
            "sample_note": "sample_count_cumulative 为该来源多次观测的累计计数，"
                           "非唯一患者/唯一样本数；重叠采样不抵扣。",
        })
    return {"total": int(total), "page": page, "page_size": page_size, "items": items}


# 224 B1：占位含义词表（与前端 ValueDomainColumnCluster.isPlaceholderMeaning 同口径）。
# 空含义/纯空白或命中占位前缀的行禁止批量确认放行——防采集半成品/AI 占位文本
# 被人工误签为 confirmed（治理终态零 AI 代签红线的人工侧防呆）。
# 224 B4a：补 `实测取值` 前缀与 4 个占位子串——8.83 库内 2,169 条
# `实测取值（含义待人工/字典确认）` 类占位行此前仅按前缀拦截漏网（BLOCKED=0）。
_PLACEHOLDER_MEANING_PREFIXES = (
    "待人工核实", "待确认", "待补充", "未填写", "待业务确认",
    "实测取值", "PLACEHOLDER",
)
_PLACEHOLDER_MEANING_SUBSTRINGS = (
    "含义待人工", "含义待字典", "业务语义待确认", "语义待人工确认",
)


def is_placeholder_meaning(meaning: str | None) -> bool:
    """占位含义判定：空/纯空白，或命中占位前缀（大小写不敏感），或含占位子串。

    防误伤红线：`待激活`/`待修改密码`/`待病案室审核`/`待科主任审核` 等
    真实业务含义不以占位前缀开头且不含占位子串，必须返回 False。
    """
    txt = str(meaning or "").strip()
    if not txt:
        return True
    upper = txt.upper()
    if upper.startswith(tuple(p.upper() for p in _PLACEHOLDER_MEANING_PREFIXES)):
        return True
    return any(s in txt for s in _PLACEHOLDER_MEANING_SUBSTRINGS)


def batch_confirm_value_domains(db: Session, principal: str, ids: list[int],
                                reason: str) -> dict:
    """值域批量确认：1—200 去重 ID，理由必填；全批预检+单事务；
    任一 conflicted 整批 409；已 confirmed 幂等 no_change；
    deprecated 与占位含义在锁内校验（224 B1），整批 409 拒绝。"""
    if not isinstance(ids, list) or not (1 <= len(ids) <= 200):
        raise HTTPException(status_code=422, detail="ids 必须为 1—200 项")
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="ids 存在重复项")
    if not str(reason or "").strip():
        raise HTTPException(status_code=422, detail="reason 必填")

    rows_map = {r.id: r for r in db.scalars(
        select(AssetColumnValueDomain).where(AssetColumnValueDomain.id.in_(ids))
        .order_by(AssetColumnValueDomain.id)).all()}
    missing = [i for i in ids if i not in rows_map]
    if missing:
        raise HTTPException(status_code=404, detail={"message": "部分值域不存在",
                                                     "missing_ids": missing})

    # 锁定后复核冲突（并发追加对立证据会先行取得行锁并置 conflicted）
    locked = db.scalars(
        select(AssetColumnValueDomain).where(AssetColumnValueDomain.id.in_(ids))
        .with_for_update().order_by(AssetColumnValueDomain.id)
        .execution_options(populate_existing=True)).all()
    conflicts = [r.id for r in locked if r.conflict_status == "conflicted"]
    if conflicts:
        raise HTTPException(status_code=409, detail={
            "message": "整批拒绝：存在未裁决冲突，请先取消该项或 resolve-conflict",
            "conflicted_ids": sorted(conflicts)})
    # 224 B1：deprecated 校验移入锁内——并发废弃竞态下以锁定行状态为准，
    # 锁外旧读取可能已过期。
    deprecated = [r.id for r in locked if r.status == "deprecated"]
    if deprecated:
        raise HTTPException(status_code=409, detail={
            "message": "整批拒绝：含 deprecated 条目", "deprecated_ids": sorted(deprecated)})
    # 224 B1：占位含义硬拦截——空含义/占位文本绝不放行为 confirmed。
    placeholders = sorted(r.id for r in locked if is_placeholder_meaning(r.meaning))
    if placeholders:
        raise HTTPException(status_code=409, detail={
            "message": "整批拒绝：含占位含义条目，请先补义后再确认",
            "placeholder_ids": placeholders})

    confirmed_ids, no_change_ids = [], []
    for r in locked:
        if r.status == "confirmed":
            no_change_ids.append(r.id)
            continue
        before = vds.snapshot_of(r)
        r.status = "confirmed"
        r.confirmed_by = principal
        r.confirmed_at = datetime.now(timezone.utc)
        vds.next_version(db, r, change_reason="batch_confirm", actor=principal,
                         evidence_ref=reason)
        db.add(GovernAuditLog(
            module="value_domain", entity_type="column_value_domain",
            entity_ref=str(r.id), action="batch_confirm", operator=principal,
            before_data=before, after_data=vds.snapshot_of(r), reason=reason))
        confirmed_ids.append(r.id)
    db.add(GovernAuditLog(
        module="value_domain", entity_type="column_value_domain", entity_ref="batch",
        action="batch_confirm_summary", operator=principal,
        after_data={"confirmed": len(confirmed_ids), "no_change": len(no_change_ids),
                    "total": len(ids)}, reason=reason))
    db.commit()
    return {"confirmed": confirmed_ids, "no_change": no_change_ids,
            "policy": "all_or_nothing",
            "note": "resolve-conflict 仅解除冲突，confirmed 状态仍需本接口或单条 confirm"}


# =====================================================================
# Part 4：关系风险分桶（SQL 共享谓词 + Python 精确解析器 + 审批门禁）
# =====================================================================

# validation_status 正样本词表（198/127 口径：sample_pass/sample_verified/verified）
_RISK_POSITIVE_VALIDATION = ("sample_pass", "sample_verified", "verified")

_REV = "asset_relation_reviews"  # 主查询表名（不使用别名）


def _norm_tokens_sql(colref: str) -> str:
    """SQL 片段：列文本 → 排序 token 数组（大写、去空白、+|; 归一为逗号、去空项）。"""
    inner = (
        "array_remove(string_to_array(regexp_replace(translate("
        f"upper(coalesce({colref}, '')), '+|;', ',,'), '\\s', '', 'g'), ','), '')"
    )
    return f"(SELECT array_agg(d ORDER BY d) FROM unnest({inner}) AS d)"


def _token_count_sql(colref: str) -> str:
    inner = (
        "array_remove(string_to_array(regexp_replace(translate("
        f"upper(coalesce({colref}, '')), '+|;', ',,'), '\\s', '', 'g'), ','), '')"
    )
    return f"coalesce(cardinality({inner}), 0)"


def _dup_reversed_exists_sql() -> str:
    """dup_both_sides：asset_relations 存在同端点反向且同列 token 集合的关系。"""
    ft = f"coalesce({_REV}.from_table, '')"
    tt = f"coalesce({_REV}.to_table, '')"
    fc = f"coalesce({_REV}.from_columns, '')"
    tc = f"coalesce({_REV}.to_columns, '')"
    ar_fc = "coalesce(_ar.from_columns, '')"
    ar_tc = "coalesce(_ar.to_columns, '')"
    return (
        "EXISTS (SELECT 1 FROM asset.asset_relations _ar "
        f"WHERE upper(btrim(coalesce(_ar.from_table, ''))) = upper(btrim({tt})) "
        f"AND upper(btrim(coalesce(_ar.to_table, ''))) = upper(btrim({ft})) "
        f"AND {_norm_tokens_sql(ar_fc)} = {_norm_tokens_sql(tc)} "
        f"AND {_norm_tokens_sql(ar_tc)} = {_norm_tokens_sql(fc)})"
    )


def _endpoint_resolvable_sql(colref: str) -> str:
    """端点在注册表可核实：asset_tables 匹配计数恰为 1（限定唯一，防裸名歧义）。"""
    return (
        "(SELECT count(*) FROM asset.asset_tables _t "
        "WHERE upper(coalesce(_t.schema_name, '') || '.' || upper(coalesce(_t.table_name, ''))) "
        f"= upper(btrim({colref})) "
        f"OR upper(coalesce(_t.table_name, '')) = upper(btrim({colref}))) = 1"
    )


def relation_risk_bucket_expr():
    """safe|caution|risk 共享 SQL 谓词（risk>caution>safe 优先级）。

    - risk：端点缺失、列缺失/无法成对（任一侧 token 数为 0 或两侧不等）、
      反向重复（dup_both_sides）。
    - caution：validation_status 非正样本（含缺失/未知值=待验证或证据不足）、
      端点不可核实（注册表匹配计数≠1）。
    - safe：列成对 + 端点齐 + validation_status∈正样本 + 两端可核实 + 无反向重复。
    - confidence 与 review_note/source_evidence 文本内容不参与 SQL 判定
      （confidence A 不自动 safe；文本 JSON 信号在 Python 解析器中处理）。
    """
    from sqlalchemy import literal_column

    ft = f"coalesce({_REV}.from_table, '')"
    tt = f"coalesce({_REV}.to_table, '')"
    fc = f"coalesce({_REV}.from_columns, '')"
    tc = f"coalesce({_REV}.to_columns, '')"
    missing_endpoint = literal_column(f"(btrim({ft}) = '' OR btrim({tt}) = '')")
    unpaired = literal_column(
        f"({_token_count_sql(fc)} = 0 OR {_token_count_sql(tc)} = 0 "
        f"OR {_token_count_sql(fc)} <> {_token_count_sql(tc)})")
    dup_reversed = literal_column(_dup_reversed_exists_sql())
    positive_validation = literal_column(
        "upper(coalesce(asset_relation_reviews.validation_status, '')) "
        "IN ('SAMPLE_PASS', 'SAMPLE_VERIFIED', 'VERIFIED')")
    endpoints_resolvable = literal_column(
        f"({_endpoint_resolvable_sql(ft)} AND {_endpoint_resolvable_sql(tt)})")

    return case(
        (missing_endpoint, literal("risk")),
        (unpaired, literal("risk")),
        (dup_reversed, literal("risk")),
        (~positive_validation, literal("caution")),
        (~endpoints_resolvable, literal("caution")),
        else_=literal("safe"),
    )


def relation_risk_stats(db: Session) -> dict:
    expr = relation_risk_bucket_expr().label("bucket")
    rows = db.execute(
        select(expr, func.count())
        .select_from(AssetRelationReview).group_by(expr)
    ).all()
    buckets = {"safe": 0, "caution": 0, "risk": 0}
    for b, c in rows:
        buckets[b if b in buckets else "caution"] = int(c)
    by_status = {
        r[0] or "unknown": r[1]
        for r in db.execute(select(AssetRelationReview.review_status, func.count())
                            .group_by(AssetRelationReview.review_status)).all()
    }
    return {
        "buckets": buckets,
        "total": sum(buckets.values()),
        "by_review_status": by_status,
        "priority": "risk>caution>safe",
        "note": "统计与列表共用同一 SQL 谓词（分页前过滤）；approved≠formal≠verified，"
                "三者不互相伪造；confidence A 不自动判 safe。",
    }


# ---- Python 精确解析器（结构化 JSON 信号；未知格式归 caution）----


def _parse_structured(value: str | None) -> dict | list | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not (stripped.startswith("{") or stripped.startswith("[")):
        return None
    try:
        return json.loads(stripped)
    except ValueError:
        return None


def resolve_relation_risk(db: Session, review: AssetRelationReview) -> dict:
    """行级精确风险解析：结构化事实 + 结构化 JSON 信号。

    返回 {bucket, warnings: [{code, detail, evidence}]}，优先级 risk>caution>safe；
    未知证据格式归 caution（证据不足），不因字符串含 pass 判 safe。
    """
    warnings: list[dict] = []
    bucket = "safe"

    def _worst(new_bucket: str, code: str, detail: str, evidence: str):
        nonlocal bucket
        rank = {"safe": 0, "caution": 1, "risk": 2}
        if rank[new_bucket] > rank[bucket]:
            bucket = new_bucket
        warnings.append({"code": code, "detail": detail, "evidence": evidence})

    from .relation_review_service import normalize_column_tokens
    from_tok = normalize_column_tokens(review.from_columns)
    to_tok = normalize_column_tokens(review.to_columns)
    if not (review.from_table or "").strip() or not (review.to_table or "").strip():
        _worst("risk", "missing_endpoint", "端点表名缺失", "structural")
    if not from_tok or not to_tok or len(from_tok) != len(to_tok):
        _worst("risk", "missing_columns",
               f"列缺失或无法成对（from={len(from_tok)}, to={len(to_tok)}）", "structural")

    dup = db.execute(text(
        f"SELECT {_dup_reversed_exists_sql()} "
        f"FROM asset.{_REV} WHERE {_REV}.id = :rid"
    ), {"rid": review.id}).scalar()
    if dup:
        _worst("risk", "dup_both_sides",
               "存在同端点反向同列集合的既有关系（双向重复）", "asset_relations")

    vs = (review.validation_status or "").strip().lower()
    if vs not in _RISK_POSITIVE_VALIDATION:
        _worst("caution", "not_positively_validated",
               f"validation_status={vs or '缺失'}（无正样本验证）", "validation_status")

    for field in ("source_evidence", "review_note"):
        raw = (getattr(review, field, None) or "").strip()
        parsed = _parse_structured(raw)
        if parsed is None:
            if field == "source_evidence" and raw:
                _worst("caution", "evidence_unparseable",
                       f"{field} 为未知格式（非结构化 JSON）", field)
            continue
        if isinstance(parsed, dict):
            if parsed.get("dup_both_sides") is True:
                _worst("risk", "dup_both_sides", "结构化信号：双向重复", field)
            if parsed.get("zero_sample") is True:
                _worst("caution", "zero_sample", "结构化信号：零样本验证", field)
            extraction = parsed.get("extraction") or parsed.get("static_extraction")
            if extraction == "static":
                _worst("caution", "static_extraction_only", "仅静态提取，无运行验证", field)
            if parsed.get("validated") is not True:
                _worst("caution", "evidence_not_validated",
                       "结构化证据未声明 validated=true", field)

    return {"bucket": bucket, "warnings": warnings}


def assert_approvable_risk(db: Session, review: AssetRelationReview, *,
                           risk_ack: dict | None, reason: str | None) -> dict:
    """approve/batch 共用风险门禁（防绕过 UI）。

    - risk 桶（端点缺失/列缺失/dup_both_sides）→ 硬拒绝 400，不进入候选/formal。
    - caution 桶中显式负信号（zero_sample/静态提取/结构化未验证）→ 参考批准
      必须携带 risk_ack.acknowledged=true 与 reason，审计留痕；formal 仍不提升。
    - caution 桶中仅"证据格式未知/无正样本验证"（如历史纯文本证据）→ 沿用现有
      人工批准语义（approve_review 保持 linked_candidate_no_promote，不提升 formal）。
    - 新建候选的两端身份完整性硬拒绝由 relation_review_service.approve_review
      既有 missing_fields 逻辑承担（198 F05/T10），本门禁不重复实现。
    """
    risk = resolve_relation_risk(db, review)
    hard_codes = {"missing_endpoint", "missing_columns", "dup_both_sides"}
    hard = [w for w in risk["warnings"] if w["code"] in hard_codes]
    if hard:
        raise HTTPException(status_code=400, detail={
            "message": "关系存在硬风险，拒绝批准（缺列/端点缺失/双向重复）",
            "error_code": "risk_blocked", "risk_warnings": hard})
    ack_codes = {"zero_sample", "static_extraction_only", "evidence_not_validated"}
    need_ack = [w for w in risk["warnings"] if w["code"] in ack_codes]
    if need_ack:
        ack = risk_ack or {}
        if ack.get("acknowledged") is not True or not str(reason or "").strip():
            raise HTTPException(status_code=400, detail={
                "message": "该关系带显式风险信号，参考批准需 risk_ack.acknowledged=true 与 reason",
                "error_code": "risk_ack_required", "risk_warnings": need_ack})
    return risk
