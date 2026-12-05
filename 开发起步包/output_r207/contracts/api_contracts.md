# 207 核心契约（A1 冻结后实施，主AI统一维护）

date: 2026-09-28。本文件为 207 两批开发的接口/数据契约快照，前端（Luna）与后端（主AI）按此对齐。

## 1. 数据契约（migration c4d5e6f7b8a9）

新表（asset schema）：
- `asset_quality_control_revisions`：(control_id,version) 唯一；definition_snapshot=完整口径快照（_jsonable 序列化，Decimal→float）；origin=current|backfill。
- `asset_quality_runs`：run_code 唯一；幂等索引 `(control_id, COALESCE(NULLIF(idempotency_key,''),'row:'||id))`（空键回退行 id，父子行不冲突）；status CHECK 8态；purpose CHECK check|recheck；父（parent_run_id NULL）+子（每检测器一子单）。
- `asset_quality_vendors`：vendor_code 唯一；status active|disabled；lock_version 乐观锁。
- `asset_quality_notifications`：idempotency_key 唯一（同事件重试不重复发）。

增量列：
- controls：source_code/schedule_enabled('true'/'false' 字符串)/next_run_at/last_run_at/freshness_hours/recheck_policy(auto|manual)/sla_hours/execution_plan(JSONB)；verification_policy 扩 String(32) + CHECK(manual|auto_recheck_manual_close)。
- issues：primary_vendor_code/supervisor_user_identifier/vendor_promised_at/next_followup_at/original_due_at/remediation_submitted_at/last_verification_run_id/recheck_substatus(none|pending|passed|failed|blocked)/recheck_note/recheck_pass_streak/escalation_level。recheck_* 为系统字段，通用 PATCH 不可编辑。
- 约束扩展：issue_events.event_type CHECK +6 类（followup_added/reminded/recheck_passed/recheck_failed/recheck_blocked/run_linked）；observations.historical_precision CHECK +external_upload。
- 权限种子：quality.run.read / quality.run.manage / quality.vendor.manage / quality.notification.read（platform_admin+quality_admin）。

## 2. 运行链语义

- 状态机：queued→(waiting_window)→running→succeeded|partial|failed|cancelled|blocked；**运行成功≠数据通过**（数据结论在 result_summary.status 与观测六态）。
- 幂等：同 (control_id, idempotency_key) 父单 → duplicate 返回原单；观测幂等键 run_key=f"qr:{child_run_id}:{attempt}"。
- 领取：乐观 UPDATE rowcount 守卫（queued / waiting_window 到窗 / running 租约过期接管 attempt+1）；租约 lease_owner+lease_expires_at；执行前校验租约归属（迟到回写拒绝）。
- 退避：CONNECTION/TIMEOUT 类错误最多 max_attempts-1 次自动退避重试（30s×2^n 上限 300s）；语法/权限/口径 → blocked；观测写失败 → 子单 failed 零半建状态（T33）。
- 窗口门禁：settings.quality_execution_allowed_hours（"0-6,22"；空=不限）；清单 execution_plan.allowed_hours 可覆盖；到窗由 promote_waiting_runs 提升。
- 调度：enqueue_due_scheduled_runs 幂等键 f"schedule:{control_code}:{slot%Y%m%d%H}"；next_run_at 用 CronTrigger 推进，**错过窗口只补一个安全任务**；调度 tick 默认 OFF（settings.quality_execution_scheduler_enabled）。

## 3. 观测与可信复测

- 六态 pass/fail/no_data/error/blocked/skipped；no_data 按清单 no_data_policy 折算（pass/fail/blocked）。
- source_kind=quality_run 仅平台 worker 服务层写入；HTTP /quality-observations/ingest 拒绝该来源且强制 historical_precision=external_upload（F06）。
- scope_key=compute_scope_key(规范结构 sha256[:40]，"sk:" 前缀)；monitoring_gap 用 "monitoring:" 前缀独立归并（F08）。
- accepted_risk 未到期抑制复发建单（观测照记 outcome=risk_suppressed）；到期重新发现走复发链（F10）。
- 复测：request-verification 同事务创建 recheck 父单（idem=f"recheck:{issue_id}:{lock_version}"）并记 remediation_submitted_at；无自动检测器 → manual_required 不造空执行单（F02）。
- 复测结论（worker，recheck_applied 幂等守卫）：全 pass 且分母>0 → waiting_verify 保持 + recheck_substatus=passed + streak+1；有 fail → in_progress 退回 + failed + streak=0 + 通知经办；error/blocked/no_data → blocked（不退回不关闭）。
- 关闭证据 evaluate_trusted_recheck（policy=auto_recheck_manual_close 强制，管理员不豁免）：recheck 父单绑定本 issue + scope 一致 + status=succeeded + finished_at≥remediation_submitted_at + substatus=passed + streak≥required_pass_count + 修订版本==当前清单版本 + 无更新 FAIL 观测。policy=manual → 人工路径须 manual_evidence_note 或观测引用。

## 4. 跨源比对（quality_cross_source）

- compare_keyed_datasets：键字符串规范（保留前导零/去空白/复合键元组）；重复键单列不默默去重；双向缺失 a_only/b_only；码值映射后逐字段比对，未知映射单列 unmapped_codes。
- cross_source_verdict：两侧键集皆空 → NO_DATA；阈值（missing/mismatch/dup>0）判 fail；counts_equal 仅数量对账不宣称逐键一致。
- 执行器：probe_template result_mapping.sides（≥2 个 {source_code,sql}）→ fetch_readonly_rows 各侧 ≤1000 行受控区原键比对，产物仅聚合+摘要（患者明细不出服务端）。

## 5. API 增量（/api/v1）

- POST /quality-controls/{id}/preflight（control.run；静态预检不连源库）
- POST /quality-controls/{id}/run（control.run；202+run_id/status/next_window/blocked_reasons/children；版本冲突409）
- GET /quality-controls/coverage（control.read；注册于 /{control_id} 之前）
- GET /quality-runs、GET /quality-runs/{id}（run.read）、POST /{id}/cancel（manage或发起者）、POST /{id}/retry（manage，202）
- POST /quality-issues/batch-assign（issue.assign；≤50 项逐条反馈，单级事务）
- POST /quality-issues/{id}/followups（issue.handle；延期必填理由保原截止）、POST /{id}/remind（issue.assign；同日幂等）
- /quality-vendors CRUD+stats（vendor.manage 写）；/quality-notifications（notification.read；mine+池；scan 手动兜底 vendor.manage）
- 分派：persons 分页+多科室+has_login；服务端解析姓名快照；无效身份/无登录经办 422（F12）；explicit_fields 支持清空旧经办。

## 6. 部署形态

- worker：backend/scripts/quality_worker_207.py（--once/--interval；容器/服务器内常驻；本机不直连源库）。
- inline 演示：settings.quality_execution_inline=True 时 /run 在持久化后同步走同一条领取/执行链（仅隔离/本地验收，生产必须 False）。
- 夜跑挂接：_run_quality_nightly 后置 sync_quality_findings（F04 常态入账）；调度 tick 默认关闭。
