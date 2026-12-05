# 代码路由地图（AI 导航缓存，非权威）
> 由 tools/ai_navigator.py --build 生成于 2026-11-09T11:13:23.504546+00:00；路由/权限以 frontend/src/router 与 backend/app/api/v1 当前代码为准。

## 一、前端页面导航（分区 → 路由 → 标题 → 视图 → 权限码 → API 模块）

| 分区 | 路由 path | 页面标题 | 视图文件 | auths | API 模块 |
|---|---|---|---|---|---|
| 人员与权限 | `/identity/accounts` | 业务系统账号 | frontend/src/views/identity/accounts/index.vue | identity.account.view | identity |
| 人员与权限 | `/identity/authorizations` | 人员授权 | frontend/src/views/identity/authorizations/index.vue | identity.role.grant | permissions |
| 人员与权限 | `/identity/departments` | 科室基线 | frontend/src/views/identity/departments/index.vue | identity.dept.view | identity |
| 人员与权限 | `/identity/local-accounts` | 平台本地账号 | frontend/src/views/identity/local-accounts/index.vue | identity.local_account.manage、identity.role.manage | identity、permissions、auth-admin |
| 人员与权限 | `/identity/permission-requests` | 权限申请与审批 | frontend/src/views/identity/permission-requests/index.vue | identity.permission_request.view | permissions |
| 人员与权限 | `/identity/persons` | 人员管理 | frontend/src/views/identity/persons/index.vue | identity.person.view | identity |
| 人员与权限 | `/identity/roles` | 平台角色权限 | frontend/src/views/identity/roles/index.vue | identity.role.manage、identity.role.grant | permissions |
| 人员与权限 | `/identity/sync-diffs` | 人员同步差异 | frontend/src/views/identity/sync-diffs/index.vue | identity.sync_diff.view | identity、asset |
| 人员与权限 | `/identity/sync-logs` | 人员同步日志 | frontend/src/views/identity/sync-logs/index.vue | identity.sync_diff.view | identity |
| 工作台 | `/asset/overview` | 资产统计 | frontend/src/views/asset/overview/index.vue | asset.overview.view | asset |
| 工作台 | `/asset/system-map` | 平台能力全景 | frontend/src/views/asset/system-map/index.vue | asset.overview.view | asset、ops |
| 工作台 | `/welcome` | 运行总览 | frontend/src/views/welcome/index.vue | - | asset、ops |
| 工作台 | `/workbench` | 日常工作台 | frontend/src/views/workbench/index.vue | - | quality、ops |
| 平台运维 | `/asset/admin` | 治理基础配置 | frontend/src/views/asset/admin/index.vue | asset.admin.view | admin |
| 平台运维 | `/asset/ai-tools` | AI接入与协作 | frontend/src/views/asset/ai-tools/index.vue | asset.ai_draft.view | asset |
| 平台运维 | `/ops/audit` | 操作审计 | frontend/src/views/ops/audit/index.vue | ops.audit.view | ops、dict |
| 平台运维 | `/ops/runs` | 运维任务 | frontend/src/views/ops/runs/index.vue | ops.run.view | ops |
| 平台运维 | `/ops/scheduler-board` | 调度看板 | frontend/src/views/ops/scheduler-board/index.vue | govern.executor.manage | ops |
| 平台运维 | `/ops/sql-workbench` | 受控SQL运维 | frontend/src/views/ops/sql-workbench/index.vue | ops.sql.view | ops |
| 平台运维 | `/ops/tools` | 运维工具模板 | frontend/src/views/ops/tools/index.vue | ops.tool.manage | ops |
| 异常页面 | `/error/403` | 403 | frontend/src/views/error/403.vue | - | - |
| 异常页面 | `/error/404` | 404 | frontend/src/views/error/404.vue | - | - |
| 异常页面 | `/error/500` | 500 | frontend/src/views/error/500.vue | - | - |
| 查询与指标 | `/asset/ai-sql` | AI辅助编写 | frontend/src/views/asset/ai-sql/index.vue | ai.context.read | asset |
| 查询与指标 | `/asset/queries` | 查询、指标与产品 | frontend/src/views/query-center/queries/index.vue | query.view | query-center |
| 查询与指标 | `/asset/queries/accuracy` | 准确性与反馈 | frontend/src/views/query-center/accuracy/index.vue | query.view | query-center |
| 标准与关系 | `/asset/ai-context` | AI上下文预览（隐藏） | frontend/src/views/asset/ai-context/index.vue | asset.ai_context.view | asset |
| 标准与关系 | `/asset/relation-rates` | 关系验证统计（隐藏） | frontend/src/views/asset/relation-rates/index.vue | asset.relation.view | asset |
| 标准与关系 | `/asset/relation-recipes` | 关系配方 | frontend/src/views/asset/relation-recipes/index.vue | asset.recipe.view | recipes |
| 标准与关系 | `/asset/relation-review` | 关系复核 | frontend/src/views/asset/relation-review/index.vue | asset.relation.review | asset |
| 标准与关系 | `/dict/general` | 通用字典 | frontend/src/views/dict/general/index.vue | dict.general.view | asset、dict |
| 标准与关系 | `/dict/mappings` | 编码映射 | frontend/src/views/dict/mappings/index.vue | dict.mapping.view、dict.medical.view | dict |
| 标准与关系 | `/dict/medical` | 诊断手术字典 | frontend/src/views/dict/medical/index.vue | dict.medical.view | asset、dict |
| 标准与关系 | `/dict/sync-diffs` | 字典同步差异 | frontend/src/views/dict/sync-diffs/index.vue | dict.sync_diff.view | dict、asset |
| 标准与关系 | `/value-domains` | 值域知识库 | frontend/src/views/asset/value-domains/index.vue | value_domain.read | asset |
| 质量治理 | `/asset/ai-quality` | AI质量分析 | frontend/src/views/asset/ai-quality/index.vue | asset.quality.ai.view | asset |
| 质量治理 | `/asset/quality` | 元数据质控 | frontend/src/views/asset/quality/index.vue | asset.quality.view | asset |
| 质量治理 | `/probe-findings` | 探查发现 | frontend/src/views/asset/probe-findings/index.vue | probe.finding.read | probe、quality |
| 质量治理 | `/quality/controls` | 质控清单 | frontend/src/views/quality/controls/index.vue | quality.control.read | quality |
| 质量治理 | `/quality/issues` | 质量台账 | frontend/src/views/quality/issues/index.vue | quality.issue.read | quality |
| 质量治理 | `/quality/issues/:id` | 问题详情（隐藏） | frontend/src/views/quality/issue-detail/index.vue | quality.issue.read | quality |
| 质量治理 | `/quality/issues/department` | 科室质量任务（隐藏） | frontend/src/views/quality/issues/index.vue | quality.issue.read | quality |
| 质量治理 | `/quality/issues/mine` | 我的质量任务（隐藏） | frontend/src/views/quality/issues/index.vue | quality.issue.read | quality |
| 质量治理 | `/quality/observations` | 观测记录 | frontend/src/views/quality/observations/index.vue | quality.observation.read | quality |
| 资产目录 | `/asset/graph` | 关系图谱 | frontend/src/views/asset/graph/index.vue | asset.graph.view | asset |
| 资产目录 | `/asset/lineage` | 血缘与影响 | frontend/src/views/asset/lineage/index.vue | asset.lineage.view | asset |
| 资产目录 | `/asset/systems` | 系统与数据资源 | frontend/src/views/asset/systems/index.vue | asset.system.view | asset、metadata |
| 资产目录 | `/asset/tables` | 表与字段 | frontend/src/views/asset/tables/index.vue | asset.table.view | asset |
| 资产目录 | `/asset/tables/:schema/:table` | 表详情（隐藏） | frontend/src/views/asset/table-detail/index.vue | asset.table.view | asset |
| 资产目录 | `/datasets` | 数据集目录 | frontend/src/views/datasets/catalog/index.vue | ds.read | datasets |
| 资产目录 | `/metadata/changes` | 元数据变更 | frontend/src/views/metadata-changes/changes/index.vue | metadata.change.view | metadata |
| 资产目录 | `/metadata/diff` | 快照对比（隐藏） | frontend/src/views/metadata-changes/diff/index.vue | metadata.diff.view | asset、metadata |
| 资产目录 | `/metadata/snapshots` | 快照管理（隐藏） | frontend/src/views/metadata-changes/snapshots/index.vue | metadata.snapshot.view | asset、metadata |
| （全屏/兼容路由 remaining.ts） | `/access-denied` | 403（隐藏） | frontend/src/views/error/403.vue | - | - |
| （全屏/兼容路由 remaining.ts） | `/login` | 登录（隐藏） | frontend/src/views/login/index.vue | - | asset、user |
| （全屏/兼容路由 remaining.ts） | `/redirect/:path(.*)` | Redirect | frontend/src/layout/redirect.vue | - | - |
| （全屏/兼容路由 remaining.ts） | `/server-error` | 500（隐藏） | frontend/src/views/error/500.vue | - | - |

## 二、后端 API 模块导航（模块 → 路由前缀 → 文件 → 核心 Service）

| API 模块 | 路由前缀 | 文件 | 核心 Service |
|---|---|---|---|
| admin | `/api/v1/admin` | backend/app/api/v1/admin.py | asset_catalog |
| ai | `/api/v1/ai` | backend/app/api/v1/ai.py | data_masking、db_connectors、value_domain_service 等8个 |
| ai_accuracy | `/api/v1/ai` | backend/app/api/v1/ai_accuracy.py | ai_feedback_service、query_evaluation_service |
| ai_quality | `/api/v1/quality/ai` | backend/app/api/v1/ai_quality.py | ai_quality_payload、ai_quality_result、dify_quality_client 等10个 |
| auth | `/api/v1/auth` | backend/app/api/v1/auth.py | auth_service、subject_policy |
| candidates | `/api/v1/candidates` | backend/app/api/v1/candidates.py | relation_identity |
| data_products | `/api/v1/data-products` | backend/app/api/v1/data_products.py | data_product_service、metric_result_import |
| datasets | `/api/v1/datasets` | backend/app/api/v1/datasets.py | dataset_pipeline、dataset_products、dataset_security |
| dict_general_api | `/api/v1/dictionaries` | backend/app/api/v1/dict_general_api.py | - |
| dict_medical_api | `/api/v1/dict-medical` | backend/app/api/v1/dict_medical_api.py | infect_diag_dict、dict_medical_push、medical_code_source_collector 等4个 |
| dict_medical_import_api | `/api/v1/dict-medical/imports` | backend/app/api/v1/dict_medical_import_api.py | dict_medical_import |
| dict_medical_push_api | `/api/v1/dict-medical/push/plans` | backend/app/api/v1/dict_medical_push_api.py | dict_medical_push |
| governance | `/api/v1/govern` | backend/app/api/v1/governance.py | data_masking |
| governance_ops | `/api/v1/govern` | backend/app/api/v1/governance_ops.py | identity_sync_action_gate |
| graph | `/api/v1/graph` | backend/app/api/v1/graph.py | asset_catalog、data_masking |
| graph_analysis | `/api/v1/graph-analysis` | backend/app/api/v1/graph_analysis.py | graph_sync |
| health | `-` | backend/app/api/v1/health.py | - |
| identity | `/api/v1/identity` | backend/app/api/v1/identity.py | identity_dept_labels、identity_person_labels、identity_hmac 等7个 |
| identity_sync | `/api/v1/identity-sync` | backend/app/api/v1/identity_sync.py | identity_nightly_scheduler、identity_sync_orchestrator、identity_hmac 等5个 |
| lineage | `/api/v1/lineage` | backend/app/api/v1/lineage.py | lineage_ingest、object_identity、query_validation_service |
| metadata_changes | `/api/v1` | backend/app/api/v1/metadata_changes.py | credentials、data_masking、db_connectors 等5个 |
| metrics | `/api/v1/metrics` | backend/app/api/v1/metrics.py | metric_service、metric_calculation_orchestrator |
| ops_tools | `/api/v1/ops` | backend/app/api/v1/ops_tools.py | data_masking、ops_event_log、ops_executor 等5个 |
| permission_requests | `/api/v1/permission-requests` | backend/app/api/v1/permission_requests.py | subject_policy |
| permissions | `/api/v1/permissions` | backend/app/api/v1/permissions.py | data_masking、effective_permissions、subject_policy |
| probe | `-` | backend/app/api/v1/probe.py | probe_service |
| quality | `/api/v1/quality` | backend/app/api/v1/quality.py | quality_rule_engine、quality_sql_runner、data_masking 等7个 |
| quality_controls | `/api/v1/quality-controls` | backend/app/api/v1/quality_controls.py | quality_execution_service、quality_governance_service |
| quality_issues | `/api/v1/quality-issues` | backend/app/api/v1/quality_issues.py | quality_governance_service、quality_governance_adapters、quality_execution_service |
| quality_notifications | `/api/v1/quality-notifications` | backend/app/api/v1/quality_notifications.py | quality_execution_service |
| quality_observations | `/api/v1/quality-observations` | backend/app/api/v1/quality_observations.py | quality_governance_service |
| quality_runs | `/api/v1/quality-runs` | backend/app/api/v1/quality_runs.py | quality_execution_service |
| quality_vendors | `/api/v1/quality-vendors` | backend/app/api/v1/quality_vendors.py | - |
| queries | `/api/v1/queries` | backend/app/api/v1/queries.py | core_metric_import、query_gate、query_impact 等10个 |
| recipes | `/api/v1/recipes` | backend/app/api/v1/recipes.py | recipe_service |
| relation_reviews | `/api/v1/relation-reviews` | backend/app/api/v1/relation_reviews.py | relation_review_service |
| relations | `/api/v1/relations` | backend/app/api/v1/relations.py | his_source_authority、relation_metrics、relation_identity |
| tables | `/api/v1` | backend/app/api/v1/tables.py | asset_catalog |
| value_domains | `/api/v1/value-domains` | backend/app/api/v1/value_domains.py | value_domain_service |

## 三、他人域保护文件黑名单（13 个，任何任务禁止修改；来源 tools/dev_env.sh）

- frontend/src/layout/index.vue
- frontend/src/layout/components/lay-content/index.vue
- frontend/src/layout/components/lay-setting/index.vue
- frontend/src/layout/hooks/useDataThemeChange.ts
- frontend/src/layout/hooks/useTag.ts
- frontend/src/store/modules/app.ts
- frontend/src/layout/captureMode.ts
- frontend/tests/competitionCaptureMode.test.ts
- tools/capture_ai_patrol_gif.py
- tools/capture_competition_ai_demos.py
- tools/capture_competition_screens.py
- tools/capture_four_governance_screens.py
- tools/capture_governance_gifs.py

## 四、常用验收命令

- **前端门禁**：`cd frontend && pnpm run typecheck && pnpm exec vitest run && pnpm run build（必须 pnpm）`
- **后端测试**：`cd backend && .venv/Scripts/python.exe -m pytest tests/ -q（隔离库须先 source tools/dev_env.sh 推导 APP_TEST_DB_URL）`
- **纯逻辑子集**：`.venv/Scripts/python.exe -m pytest tests/db_guard tests/alembic_env -q（无库门禁）`
- **迁移链**：`python tools/check_migrations_tracked.py`
- **目录自检**：`python tools/check_doc_index.py --check --json`
- **文档导航重建**：`python tools/ai_navigator.py --build`
