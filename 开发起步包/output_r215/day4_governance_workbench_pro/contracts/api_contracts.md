# PKG-DAY4-PRO 契约定版（D4-S6）

版本：v1.0，2026-11-16。本文件是 Day4 六个新端点与两条扩展 GET 的**唯一口径定版**；
Day5 驾驶舱复用本文的 summary 聚合与筛选参数，不得复制另一套统计 SQL。

## 1. 分类清单分页（GET /api/v1/datasets/classifications）

- **兼容模式（默认，paged=false）**：`data` 为 list（默认 limit 200，上限 500）。
  旧参数 `object_type`/`include_pending` 语义保留。**全部筛选（含旧参数）已在数据库
  WHERE 执行**（修复 210 时期 limit(200) 后 Python 过滤缺陷），稳定 `order_by(id desc)`。
- **分页模式（paged=true）**：`data = {items, total, limit, offset}` 信封（定版采用
  paged=true 方案，不让客户端猜 list/dict）。total 复用相同 WHERE（含 match_mode
  表达式），不含 limit/offset。
- 新筛选参数：`status` / `label_source` / `protection_level` / `match_mode` /
  `keyword`（参数化 ilike 匹配 object_ref 及 object_physical_key→>
  table_name/column_name/schema_name/source_code）。
- item 载荷在旧字段上新增 `match_mode`（行级三桶）与 `proposal_hash`
  （待审批行批审入参；旧行/无提案行为 null）。历史版本行（superseded/retired）
  仍按行返回，各带自身 match_mode。

### match_mode 口径（共享 SQL 表达式 `classification_match_mode_expr`）

- `rule_matched`：evidence 为 JSON 对象且存在明确命中信号——`name_signal=true`
  （JSON 布尔）或 `domain`/`comment` 为非空白字符串。生产候选生成器实测形状
  {name_signal, domain, comment}（270,787 条样本复核，2026-11-16）。
- `undecided`：`no_rule_hit=true` 或 `suggestion_level=undecided`，或具备生成器
  规范键但全部负值（明确无命中）。
- `unknown`：evidence 缺失 / 非对象 / 无任何可识别依据键。
- `protection_level` 不参与判定（只有 P4 不能证明规则命中）。
- **列表与 summary 复用同一表达式**；summary 的三桶只计 status=active 且
  label_source=candidate 的当前有效候选（历史版本不膨胀），列表按行显示。

## 2. 分类汇总（GET /api/v1/datasets/classifications/summary，权限 ds.read）

返回 current_effective_objects（(object_type,object_ref) 去重、仅 active）、
confirmed、pending_approval、rule_matched/undecided/unknown_candidates、
by_protection_level、by_source（object_physical_key->>'source_code'，空→unknown 桶）、
by_match_mode、dimensions_note（维度可重叠、不做假加总）。

## 3. 批提案（POST .../classifications/batch-propose，ds.classification.manage）

- 请求 `{items:[{candidate_id, expected_active_version, expected_candidate_version,
  labels, reason}]}`，1—100 项、candidate_id 去重。
- 语义：候选批量转正**一律独立审批（force_review）**——创建 status=pending_approval、
  label_source=manual 的新行（version+1、proposal_hash、GovernChangeRequest），不原地
  把 candidate 改 confirmed，不调用单条路由函数；"当前无 active/旧 needs 判定无需审批"
  场景同样走审批。
- 全批预检（只读）→ 稳定顺序锁定候选行 → 锁定后复核 CAS（含 occupied 复查）→
  单事务写入。任何条目失败整批拒绝（422 形状/校验、409 版本/占用），无部分写入。
- candidate 不能覆盖 confirmed：目标行必须 status=active 且 label_source=candidate。
- 响应 items 含 proposal_id/version/proposal_hash，供批审入参。

## 4. 批审批（POST .../classifications/batch-review，ds.classification.review）

- 请求 `{items:[{proposal_id, expected_version, proposal_hash, decision, reason}], note?}`，
  1—100 项去重。**全批预检+单事务全有或全无**：
  - 混入本人提案 → **整批 403**，拒绝审计独立事务提交（业务零写入时仍可回读）；
  - 过期（expected_version 不匹配）/ hash 失效 / 提案行非 pending / active 版本漂移
    → **整批 409** 并列 item 错误；
  - approve：prev active→superseded + revocation 传播 + 行→active+confirmed +
    GovernChangeRequest→approved，同一事务；reject：行→retired（沿用既有语义）。
- 锁定顺序：按 (object_ref, id)；active 行锁防两个审批员同时通过/双 pending 双 active
  （部分唯一索引 uq_ds_cls_single_active 兜底）。
- 职责分离按真实 principal（认证上下文），不信 body 作者字段。

## 5. 值域字段聚类（GET /api/v1/value-domains/column-groups，value_domain.read）

- 完整键 (system/source/schema/table/column) 分组；`sort=conflicted_first|pending_first`
  （默认冲突优先）；keyword 匹配 system/source/table/column；page/page_size（≤100）；
  total 与列表同条件。
- **聚合两段式**：主表先分组分页（total_codes / status_counts / conflicted /
  last_updated），再对本页键批量聚合证据（evidence_count、evidence_sources[]、
  每来源 sample_count_cumulative 与 last_observed_at）——不做证据 join，
  pending/confirmed 计数不翻倍；sample 为**每来源累计观测口径**（非唯一样本）。
- 静态路由注册在 /{domain_id} 之前（FastAPI 路由顺序，防字符串被当整数校验）。

## 6. 值域批量确认（POST /api/v1/value-domains/batch-confirm，value_domain.confirm）

- 请求 `{ids:[1..200 去重], reason 必填}`；全批预检+单事务：
  - 任一 `conflicted` → **整批 409** 返回 conflicted_ids（UI 指导取消该项或先裁决）；
  - `deprecated` → 整批 409；不存在 → 404 missing_ids；重复/超限/空理由 → 422；
  - 已 confirmed → 幂等 no_change（不新增版本）；
  - 锁行（FOR UPDATE, populate_existing）后复核冲突，防确认与并发新冲突。
- 每行复用 vds.next_version 版本快照（change_reason=batch_confirm）+ 审计。
- resolve-conflict（既有接口）仅解除冲突并采纳含义，**不等于已确认**；后续确认步骤不可省略。

## 7. 关系风险分桶（GET /api/v1/relation-reviews/risk-buckets + list bucket= 过滤）

- 三桶 `safe|caution|risk`，优先级 **risk>caution>safe**；统计端点与列表 bucket=
  过滤**共用同一 SQL 谓词**（`relation_risk_bucket_expr`），分页前执行，统计=列表一致。
- SQL 谓词（仅结构化事实，PG14 无安全 JSON 文本解析故不入 SQL）：
  - risk：端点缺失；列缺失/无法成对（token 数为 0 或两侧不等，+|; 归一）；
    反向重复 dup_both_sides（asset_relations 存在同端点反向且同列 token 集合）。
  - caution：validation_status 非正样本（缺失/未知=待验证）；两端在 asset_tables
    注册表可核实计数≠1。
  - safe：列成对+端点齐+validation_status∈{sample_pass, sample_verified, verified}
    +两端可核实+无反向重复。
  - **confidence 不参与 safe 判定**（confidence A 不自动 safe）。
- 行级精确解析器（Python，`resolve_relation_risk`）额外解析 source_evidence/review_note
  结构化 JSON 信号：dup_both_sides→risk、zero_sample/静态提取/未 validated→caution；
  **未知/不可解析格式归 caution（证据不足），绝不因字符串含 "pass" 判 safe**。
  审批门禁以精确解析器为准（比 SQL 桶更严时以门禁为准，防绕过 UI）。
- list 响应 item 新增 `risk_bucket`（行级标注）。

## 8. 关系审批门禁（approve 与 /batch 同用，防绕过前端）

- risk 桶（缺端点/缺列/dup_both_sides）→ 硬拒绝 400 `risk_blocked`，不进候选/formal。
- caution 桶中**显式负信号**（zero_sample/static_extraction/evidence_not_validated）
  → 参考批准必须 `risk_ack.acknowledged=true` + note（reason），否则 400
  `risk_ack_required`；带 ack 批准留审计（after_data 含 risk_bucket/risk_warnings/risk_ack）。
- caution 桶仅"证据格式未知/无正样本"（历史纯文本证据）→ 沿用现有人工批准语义
  （approve_review 保持 created_candidate/linked_*_no_promote，**formal 不提升**）。
- 新建候选的两端身份完整性硬拒绝由 relation_review_service.approve_review 既有
  missing_fields 逻辑承担（198 F05/T10），门禁不重复实现。
- relation /batch 保持逐项结果契约：硬风险/缺 ack 条目 ok=false 带 error_code 与
  risk_warnings，其余条目照常。

## 9. approved ≠ formal ≠ verified（展示契约）

- approved=治理审批结果（review_status）；formal=关系层（relation_layer）；
  verified=验证事实（validation_status）。三者不互相伪造：批准只改治理状态，
  不制造验证事实、不提升 formal。UI 常驻提示该口径。

## 10. 交给 Day5 的复用清单（不复制统计 SQL）

- 治理待办直达：`GET /datasets/classifications/summary`（confirmed/pending_approval/
  三桶）+ 列表筛选参数 `{status:'pending_approval'}` 或 `{match_mode, label_source:'candidate',
  status:'active'}`；值域 `conflicted` 维度走 `/value-domains?conflicted=true` 计数或
  column-groups 分组口径（须注明 conflicted 是交叉维度）；关系三桶走
  `/relation-reviews/risk-buckets`（buckets 字段）。
- 全部参数名与口径以本文为准；Day5 驾驶舱 governance_progress 直接调用上述端点，
  不得另写 SQL 或前端 mock 计数。
