# PKG-DAY1-PRO 至 PKG-DAY5-PRO 交接与复核指引（供复核 AI 使用）

> 类别：执行交接与复核入口（215 配套；本文档只指路与给核查项，**各包 checkpoint 是状态唯一权威**，本文不复制状态）
> 写给人：被用户指派复核本批工作的 AI。审阅任务**只读、无需 claim**；发现差异只报告，不修改、不移动、不重跑生产动作。
> 交接人会话：pkg-day5-pro（ZCode / GLM-5.3）；交接时间：2026-11-17；基线提交：927bc7c；全程零 Git commit/push、零生产动作、零 Alembic 新迁移。

---

## 一、合同与阅读顺序（切片阅读，禁止整读大文件）

1. 本文件（复核入口）
2. 四包合同：`开发起步包/output_r215/任务包修订_20261113/Day2至Day5_长任务执行计划_修订版.md`（§三 共用合同 / §四—§七 各包验收标准）
3. 依次读各包 `checkpoint.json` + `执行报告.md`（Day1—Day5，路径见下表）
4. 按复核重点（§四）抽证据文件核对

## 二、五包状态总表（结论以各包 checkpoint 为准）

| 包 | 结论 | 包目录（开发起步包/output_r215/ 下） | 关键证据 |
|---|---|---|---|
| DAY1 | LOCAL_VERIFIED（2026-11-09 历史） | `day1_nav_and_debt_cleanup/` | t1/t4/t5 回执、前端 API 漂移分类处置表 |
| DAY2 | LOCAL_VERIFIED_WITH_EXCEPTIONS | `day2_ai_sql_pro/` | 25P 真实 PG、vitest 372、浏览器 4 截图、503 负例 |
| DAY3 | LOCAL_VERIFIED_WITH_EXCEPTIONS | `day3_ai_copilot_pro/` | tool_capability_matrix.json、25P、Copilot 抽屉 |
| DAY4 | LOCAL_VERIFIED_WITH_EXCEPTIONS | `day4_governance_workbench_pro/` | 31P+174P、三工作台、契约 §10、SHA256 清单 |
| DAY5 | LOCAL_VERIFIED_WITH_EXCEPTIONS | `day5_cockpit_and_full_closure/` | 见 §三 |

五包关键门槛均满足（Day1 证据在位、Day2/3/4 checkpoint 均 PASS），Day5 全套因此可称 LOCAL_VERIFIED；例外项见 §五。

## 三、Day5 交付速览（本次复核重点）

**三服务拆分**（1534/1729/2437 → 377/130/847，目标 ≤750/750/850）：
- `backend/app/services/quality_execution_parts/`（11 模块）+ 门面 377 行
- `backend/app/services/jhemr_identity_parts/`（constants/helpers/errors + Mixin×4，门面单一类身份）+ 门面 130 行
- `backend/app/services/identity_sync_parts/`（5 模块）+ 门面 847 行
- patch 契约保全：5 个字符串 patch 靶点函数留在门面源文件；parts 内经"函数内延迟导入门面"调用（调用时解析门面命名空间）
- 守卫测试：`backend/tests/test_service_split_day5.py`（10P：is 身份/patch 对抗/行数预算/无 exec/白名单不变）

**治理驾驶舱**：
- `backend/app/services/cockpit_stats_service.py`（新）：dashboard_assets（旧字段不变）+ ai_governance_pulse（六节逐节故障隔离，异常节 available=false+rollback 恢复会话）
- `backend/app/api/v1/tables.py`：dashboard_summary 委派 service + 新端点 `/api/v1/dashboard/ai-pulse`（OpenAPI 基线 431 paths/206 schemas，审阅后 update-baseline）
- `frontend/src/views/welcome/components/AiGovernancePulseSection.vue`（新）：四入口+四待办，权限控制、0 分母不显示百分比、复用 summary 不发新增请求
- `frontend/src/views/asset/governance-workbench/index.vue`：消费 `?tab/status/conflicted/bucket`（白名单校验+router.replace 清理）
- 测试：`backend/tests/test_cockpit_pro_day5.py` 14P；`frontend/tests/welcomeAiGovernancePulseDay5.test.ts` 8P

**验收结果**：
- vitest 400/400；typecheck 双过；build 三预算 PASS（main 661.5/700、graph 404.6/430、CSS 107.5/110 KB gzip）
- 浏览器 14 截图双视口（`day5_cockpit_and_full_closure/screenshots/`）+ 审批员 B 权限负例 + **库回读 12 项与 UI 逐一一致**（`baseline/db_readback_pulse.json`）
- 工程检查：13 保护文件 13/13、目录 0E/0W、迁移链 68 环零新迁移、导航 build/pack 冒烟过、修改域 ruff 净
- 全量 pytest 单进程 56:12：**2636P/18F/3S/22E**（分类见 §五）

## 四、建议核查项（按怀疑点直接查证）

1. **行数与无作弊**：`wc -l` 三门面；`grep -c "exec(" ` 三门面；对照 `test_service_split_day5.py::test_line_budgets_day5`
2. **patch 靶点在门面**：`grep -n "^def _apply_cdms_target" backend/app/services/identity_sync_orchestrator.py` 应命中；parts 延迟导入见 `identity_sync_parts/candidate_actions.py` 内 `from ..identity_sync_orchestrator import`
3. **统计口径**：读 `cockpit_stats_service.py` 头部注释字典 vs `test_cockpit_pro_day5.py` 逐条断言；确认 governance_progress 调 `governance_workbench_service.classification_summary`（不复制 SQL）
4. **旧字段不变**：`test_cockpit_pro_day5.py::test_dashboard_assets_fields_unchanged`；或 git diff tables.py 确认 dashboard_summary 委派后响应键齐全
5. **库回读互证**：`baseline/db_readback_pulse.json` 12 项与截图 02/13 中 UI 数字对读
6. **保护文件**：比对 `baseline/protected_files_sha256.json` 与 `protected_files_sha256_after.json`（应 13/13 一致）
7. **前端不发新增请求**：`welcomeAiGovernancePulseDay5.test.ts::无新增首屏请求` 断言 getDashboardAiPulse 零调用
8. **OpenAPI**：`tools/check_openapi_drift.py`（应零漂移；基线已含本包 +1 路径）
9. **修改文件清单完整性**：`day5_cockpit_and_full_closure/修改文件SHA256.json`（11 改+30 增）逐路径 `git status` 核对是否还有本包域内未列改动

## 五、已知问题与分类账（复核时勿当"新发现"；欢迎复核归类是否恰当）

**Day5 全量 pytest 18F/22E 分类**（--lf 复跑取证，报告 §7）：
- 35 项 ENVIRONMENT_BLOCKED（PRE_EXISTING）：`test_tickets_reports`(11F)+`test_maintenance_runtime`(1F)+`test_seed_bundle`(14E)+`test_full_chain_cli_isolated_pg`(8E)+1 个收集错误文件（已 --ignore）——同源根因：引用 `开发起步包/output_r189/...` 下 2026-11-04 三甲工作区独立时迁出的产物（如 `77项任务候选种子.json`），git 基线 HEAD 即缺失。修复归属三甲工作区，不在本五包范围。
- 1F PRE_EXISTING：`test_relation_endpoints_migration::test_updated_at_changes_on_edit`——Windows 应用层时钟回拨 0.7ms 致 `after>=before` 稳定失败（3/3 复现；本包零改动 relation 域；Day4 验收时未复现）。
- 瞬态：test_run_guard 2F 复跑通过（advisory lock 守卫，Day1 checkpoint 有同款环境扰动记录）；另 3F 复跑通过但测试名因日志管道截断未留名（证据缺口已如实记录）。
- **本包引入失败：0**（三服务影响域/守卫/驾驶舱在局部回归与 --lf 中全过）。

**Day5 功能留账**：
- 治理直达筛选参数竞态：URL 消费/校验/清理/tab 落地已实证；首请求已携带 `status=pending_approval`（XHR 桩取证）；但存在第二个无参数请求覆盖结果的竞态，页面最终显示全量列表。已定位到 keep-alive+初始导航时序层，修复留待下包。复核建议：可从"父组件清理 query 与子组件消费的时序"角度独立验证。
- console 逐条采集未做（IAB 环境限制；零崩溃零 pageerror 已观测）。
- Copilot"生成 SQL"链路浏览器级成功验证待院内 LLM 在线（Day2 起遗留例外；本地引擎+降级已实测真实标注）。

**Day2—4 遗留例外**（各包 checkpoint"exceptions"节）：Day2 生成链路待院内 LLM；Day3 模型润色待真实院内 LLM；Day4 文本 JSON 信号只在审批门禁生效（PG14 限制）/IAB el-button click 环境特性/27 万存量规模性能未测。

## 六、复核边界与红线（重要）

- 审阅任务只读：**无需 ai_handoff claim**；不移动/重命名/整理任何文件；不修代码。
- 不重复执行生产动作；本批全程仅在隔离库 `data_asset_test`（经 tools/dev_env.sh 隧道 127.0.0.1:15432）演练，无生产统计/发布/迁移/commit。
- **复跑测试须知**（若复核需要）：必须先 `source tools/dev_env.sh`（Git Bash 同进程）拿 APP_TEST_DB_URL；pytest autouse fixture 会 `TRUNCATE ... RESTART IDENTITY CASCADE`——只允许对已核实的隔离库跑；跑完如需恢复演示样本按 `day5_cockpit_and_full_closure/browser/start_stack.sh` §1 三 seed（幂等）。单进程运行，保留 `tests/_run_guard.py` advisory lock；不要与其他进程同库并行。
- 快速只读核查（不碰库）：`tools/check_doc_index.py --check --json`、`tools/check_migrations_tracked.py`、`tools/check_openapi_drift.py`、`tools/ai_navigator.py --build`。
- 凭据脱敏：本批所有报告/截图/证据不含明文凭据；隔离库管理员 platform-admin 与审批员 B 账号仅存在于隔离库（口令在各包 browser/start_stack.sh 与 Day3/Day4 交接中，属测试库范围）。

## 七、发现问题的记录方式

复核发现请按"位置（文件:行/测试名）+ 期望 vs 实际 + 分类建议（本包引入 / PRE_EXISTING / ENVIRONMENT / 复核方法误差）"输出清单，交回用户裁定；不要自行修改任何文件。若复核结论与本报告分类不一致，以可复现证据为准并在清单中给出复现命令。
