# PKG-FIX-3 总收官验收报告（Day1 → Day5 → Fix1 → Fix3 全周期）

> 执行日期：2026-11-19 ｜ 执行会话：pkg-fix-3（ZCode / GLM-5.3）
> 铁律遵守：零修改 13 个他人域保护文件（13/13 SHA256 一致，附取证）；零新增 Alembic 迁移（68 环链不变，head=b8c9d0e1f2a3）；零连接 10.10.* 生产库（全程仅 8.83 隧道隔离库 data_asset_test）；零删测试/零弱化断言/零 --ignore（全部失败以根治或根因处置闭环）。

---

## 一、PKG-FIX-3 本包六阶段结果

| 阶段 | 内容 | 结果 |
|---|---|---|
| F3-S0 | 启动检查 | 无并发 pytest；`ai_handoff claim pkg-fix-3`（scope 随任务扩登记 3 次）；证据目录建 `开发起步包/output_r215/fix3_zero_failure_and_scale_closure/`；隧道复用 15432 |
| F3-S1 | `AssetRelation.updated_at` 跨机时钟偏差根治 | 根因与任务包判断一致（server_default=PG 服务器时钟 vs 编辑写应用时钟，PG 快 1~3s）。修复：`asset.py` 补 ORM 侧 `default=_utc_now`（同 Day1 `AssetDsGrant.valid_from` 范式，`server_default` 保留兜底）+ `relations.py` 三处编辑改 `_monotonic_updated_at`（max(应用时钟, 行内现值)，任何偏移方向单调不退）。**隔离库连续 5 次 `pytest tests/test_relation_endpoints_migration.py -q` = 5×6 passed 稳定 100%**（证据 f3s1_updated_at_fix_5runs.txt） |
| F3-S2 | 5 个三甲管道测试外迁路径解析 | 基线（完整落盘）：`19 failed + 28 errors`（47 项，含任务包预告的 36 项 + 新发现 11 项）。根因两类：① r189 死路径 32 项；② `test_b1_batch1_pipeline.py` 模块级把 `APP_TEST_DB_URL` 覆写为 sqlite 不恢复，毒化同进程后续集成目录 15 项（Day5 字母序未显形、本包验证顺序 unit→integration 暴露）。修复：新增 `backend/tests/_r189_path_helper.py`（① env `SANJIA_OUTPUT_R189_DIR` → ② 仓内原路径 → ③ E 盘已登记外迁路径，三处均无时 `pytest.skip(allow_module_level)` 不炸收集）改 5 文件；b1 导入块包 try/finally 恢复 env。**修复后 `pytest backend/tests/reporting_pipeline_unit backend/tests/reporting_pipeline_integration -q` = 542 passed / 0 failed / 0 errors**（本机 E 盘实存 → 100% 真实运行；2 skipped 为既有 Windows ACL 平台项） |
| F3-S3 | 27 万级分类分页/聚合压测 | 灌入 270,787 行（262,841 undecided + 6,424 rule_matched + 880 unknown + 400 confirmed + 242 pending，Day4 生产分布口径）。**优化前 summary 4678ms / dashboard 4743ms 超标**；EXPLAIN 定位：① 3 个 FILTER 聚合重复算 JSONB CASE；② `count(distinct concat_ws)` 哈希溢出（temp 9MB）。零迁移纯 SQL 优化（summary 剥离 JSONB+复用 by_match；distinct 改子查询命中 `uq_ds_cls_object_version` index-only；分页 total 改同 WHERE 裸 count）。**优化后全场景 p50 < 1.5s：summary 707ms / dashboard 740ms / rule_matched 首页 637ms / 25 万深翻页 772ms / keyword 1245ms**；Day4 口径回归 31P+14P 全过；压测行全部清理（回执 270,787 行，断言=灌入数）；DDL 建议（pg_trgm/函数索引）留报告供生产维护窗口采纳，本包未执行 |
| F3-S4 | 全仓单进程 pytest 0F/0E | 三次运行闭环：R1 因 SSH 隧道中断异常终止（89% 起 47E 连坐 + 76% 处 3F；隧道重建后 identity 域复跑 101P 全绿证实为环境连坐非代码）；R2 完整跑完 `2719 passed / 4 failed / 3 skipped`（59:44，完整日志落盘），4F 根因=测试自身 cwd 相对路径缺陷（从仓库根启动时 `alembic/versions/...`、`app/services/...` 解析失败），修 `test_identity_sync.py::TestMigrationStructure`（3 例）与 `test_service_split_day5.py::test_line_budgets_day5`（1 例）改 `__file__` 锚定（断言不弱化）；R3 终跑结果见 §二。种子恢复见 §四 |
| F3-S5 | 前端全量门禁 + 工程守护 | typecheck（tsc+vue-tsc）双过；vitest **432 passed / 65 文件**；build 59.2s，三 gzip 预算 **main 661.6≤700 / graph 404.6≤430 / CSS 108.3≤110 全 PASS**；`check_doc_index --check --json` **0 error / 0 warn**（33 info）；`check_migrations_tracked` **68 环全绿**；`check_openapi_drift` **0 漂移 / 0 前端悬空**；`ai_navigator --build` OK（9 pitfalls / 地图 135 行）；13 保护文件 SHA256 终检 **13/13 一致**（旧基线 12/13，1 差异经 git 取证=已提交 4c5720d（214 号，先于本周期），基线已按 dev_env.sh 规则刷新，取证存档） |
| F3-S6 | 总收官交付 | 本报告 + 分域 Commit 建议清单 + ai_handoff release |

---

## 二、全周期最终测试总账（全部来自实际运行回执）

### 2.1 后端全量（F3-S4 终跑 R3，完整日志 `full_pytest.log`）

**`2723 passed, 3 skipped, 0 failed, 0 errors`（耗时 1:02:36）**

命令：`backend/.venv/Scripts/python.exe -m pytest backend/tests -q --durations=15`（仓库根启动，无任何 --ignore；脱离会话进程跑完防中断；stdout/stderr 双文件完整落盘，log 8555 字节 + stderr 0 字节，F/E 汇总行数 0）

三轮轨迹：R1 隧道中断异常终止（环境连坐，非代码）→ R2 `2719P/4F/3S`（4F=测试 cwd 相对路径缺陷，`__file__` 锚定修复）→ **R3 终局 0F/0E**。3 skipped 为既有 Windows ACL 平台项（test_maintenance_adapters ×2）+ 平台约定项，Day5 以来口径一致。

### 2.2 分阶段通过数（全周期）

| 包 | 后端新增/回归 | 前端 | 备注 |
|---|---|---|---|
| Day1 | 导航 9P + 既有修复 | identityStatusLabels 8P | OpenAPI 漂移清零 |
| Day2 | 本包 25P+AI SQL 8P+导航 12P+安全权限 21P | 372P 全量 | 三预算 660.9/404.6/109.7 |
| Day3 | D3 25P+回归合计 70P | 381P | CSS 110.0=110 零余量 |
| Day4 | 三工作台+分页（350 行正确性） | — | LOCAL_VERIFIED_WITH_EXCEPTIONS（27 万性能留账） |
| Day5 | 三服务拆分（行预算门禁）+驾驶舱 | — | 影响域基线 441P；全量 2636P/18F/22E（当时的既有债） |
| Fix1 | test_fix1 13P | fix1 17P | 权限/竞态/证据抽屉 |
| Fix2 | test_fix2 29P | fix2 15P | Copilot/调度器深补 |
| **Fix3（本包）** | **S1 5×6P；S2 542P/0F/0E；S3 回归 45P；S4 终跑见 §2.1** | **432P 全量** | **27 万压测全场景 <1.5s** |

### 2.3 27 万级压测耗时表（p50/p95，ms；详见 f3s3_perf_270k.txt/.json）

| 场景 | 优化前 | 优化后 | 判定 |
|---|---|---|---|
| classifications/summary | 4678 / 4742 | **707 / 753** | ✅ |
| rule_matched 首页 limit50 | 624 / 675 | **637 / 662** | ✅ |
| undecided 深翻页 offset250000 | 922 / 1004 | **772 / 874** | ✅ |
| keyword=COL_123 | 1247 / 1279 | **1245 / 1320** | ✅（贴线） |
| dashboard/summary（含 ai_governance_pulse） | 4743 / 4838 | **740 / 846** | ✅ |

### 2.4 构建体积表（F3-S5 实测）

| 指标 | 实测 gzip | 预算 | 判定 |
|---|---|---|---|
| main entry js | 661.6 KB | ≤700 | PASS |
| graph async js | 404.6 KB | ≤430 | PASS |
| total css | 108.3 KB | ≤110 | PASS |

---

## 三、全周期功能清单（Day1 → Fix3 索引）

- **Day1**：AI 极简导航（`tools/ai_navigator.py` + 9 单测）；213 停用人员枚举中文化与状态标签统一（前端 8 测）；OpenAPI 路径漂移清零；`AssetDsGrant.valid_from` 跨机时钟偏差修复（plan193 14 例 WIP 失败根治）。
- **Day2**：多系统 SQL 编写（`ai_sql_enhancer.py`：多源歧义候选不取首行、组合键就诊粒度、fail-closed 不降级正则）；推荐工作台；浏览器双视口验收。
- **Day3**：资产工具读取/最短关联路径/问答助手（`ai_asset_copilot.py`）；只读分发器（执行类结构化拒绝）；模型幻觉闸与证据回退；竞态序号防旧响应；Markdown 安全渲染；copilot→SQL 交接骨架标脏禁送审。
- **Day4**：分类 SQL 分页（全筛选 DB WHERE + 稳定排序 + total 信封）；三类治理快审工作台（批量通过全有或全无、本人提案隔离、审计+ChangeRequest）；350 行正确性验证（27 万性能留账 → 本包 Fix3 清账）。
- **Day5**：三服务拆分（quality_execution_service 1534→377 行、jhemr_identity_adapter 1729→130 行，parts 包 11+4 模块，行预算门禁测试）；治理驾驶舱（ai_governance_pulse 四卡逐节故障隔离、空库=0+available）；`/dashboard/summary` 聚合真实指标。
- **Fix1**：驾驶舱与快审权限纠偏（角色画像精确显隐）；竞态根治（慢全量晚到丢弃）；多源冲突证据对比对话框；视觉收口（后端 13P+前端 17P）。
- **Fix2**：AI 写 SQL 与 Copilot 深度补完（`ai_asset_copilot.py` 全量重写 294→560 行；调度器 5 处；双表寻径器/避坑 Tab/存草稿/历史回填/三页头 AI 入口；后端 29P+前端 15P+12 张双视口截图）。
- **Fix3（本包）**：见 §一。

---

## 四、隔离库种子恢复（浏览器演示就绪）

全量 pytest 完成后按惯例重跑三个幂等演示种子（显式 `APP_TEST_DB_URL` + `APP_DB_URL` 同源指向 data_asset_test，`PYTHONPATH=backend`），回执与 Day5 验收时逐字一致：

- `seed_platform_rbac.py`：**seed_ok roles=9 permissions=268 catalog=133**（legacy_allow rows found=0 repaired=0）
- `seed_day2_browser.py`：**ok=true**（systems=2 tables_R1=6 relations=6 value_domains=6）
- `seed_day4_browser.py`：**seed_day4_ok classifications=36 value_domains=5 relation_objects=6 approver_b=gov-approver-b**

隔离库已恢复为可直接打开浏览器演示的就绪状态。

---

## 五、《工作区改动分域归属与 Git Commit 建议清单》

> 机器可读版：`f3s6_git_classification.json`（快照 `f3s6_git_status_porcelain.txt`，共 912 项）。
> 本任务不执行 git commit/push（按铁律）；以下为管理员一键审阅的建议分组。

### 5.1 A 组：Day1~Fix3 周期产出（建议按序提交）

**A1. Fix3 本包代码修复（backend，13 文件）——建议单列一个 commit**
| 文件 | 内容 |
|---|---|
| `backend/app/models/asset.py` | S1：AssetTable/AssetRelation 时间戳补 ORM 应用时钟 default |
| `backend/app/api/v1/relations.py` | S1：三处编辑改 `_monotonic_updated_at` 单调不退 |
| `backend/tests/_r189_path_helper.py` | S2 新增：r189 外迁路径三级解析 + 模块级跳过 |
| `backend/tests/reporting_pipeline_unit/test_controlled_field_update_bulk.py` | S2：BULK_PATH 解析改助手 |
| `backend/tests/reporting_pipeline_unit/test_seed_bundle.py` | S2：PACKAGE_DIR 解析改助手 |
| `backend/tests/reporting_pipeline_unit/test_tickets_reports.py` | S2：PACKAGE_DIR 解析改助手 |
| `backend/tests/reporting_pipeline_unit/test_maintenance_runtime.py` | S2：doctor 默认配置指解析路径 + skipif |
| `backend/tests/reporting_pipeline_unit/test_b1_batch1_pipeline.py` | S2：模块级 env 覆写加 try/finally 恢复（毒化根因） |
| `backend/tests/reporting_pipeline_integration/test_full_chain_cli_isolated_pg.py` | S2：SOURCE_CONFIG_DIR 解析改助手 |
| `backend/app/services/governance_workbench_service.py` | S3：summary 剥离 JSONB + distinct 子查询化（4678→707ms） |
| `backend/app/api/v1/datasets.py` | S3：分页 total 同 WHERE 裸 count（注：该文件另含 Day1~Day4 既有未提交改动，见 A2 混合说明） |
| `backend/tests/test_identity_sync.py` | S4：TestMigrationStructure 3 例 __file__ 锚定（注：该文件另含历史会话改动） |
| `backend/tests/test_service_split_day5.py` | S4：line_budgets 路径 __file__ 锚定 |

**A2. Day1~Fix2 周期既有未提交代码**（`A2_后端代码` 65 项中除上表 13 文件、`A3_前端代码` 58 项、`A4_工具` 11 项）：属 Day1~Fix2 各包产出（ai.py/datasets.py/permissions.py/relation_reviews.py/tables.py/value_domains.py/models/dataset.py/ai_asset_copilot.py/ai_tool_dispatcher.py/cockpit_stats_service.py + 前端 api 层/视图/路由 + tools/ai_navigator.py 等）。**混合文件提示**：`datasets.py`、`test_identity_sync.py`、`conftest.py`、`tools/check_doc_index.py`、`tools/check_openapi_drift.py` 同时含 Day1 之前的历史会话改动（213/210 等），建议管理员按报告 §三 对照各包执行报告（`开发起步包/output_r215/day*/执行报告.md`、`fix*/执行报告.md`）归属；无法逐 hunk 拆分时不影响提交正确性（各包测试全绿基线一致）。
**A3. 证据与文档**：`开发起步包/output_r215/` 全部（151 项，day1~fix3 证据、报告、openapi_baseline.json、本包 fix3 目录）+ `开发起步包/output_domain_baseline.txt`（S5 刷新，附取证 f3s5_13_protected_files_sha256.txt）。

### 5.2 B 组：工作区历史既有改动（非本周期，单独评估提交）

- `B1_历史证据目录` 601 项：`开发起步包/output_*` 既有各编号证据目录（output_r170/r189 之外的历史包未跟踪文件等）。
- `B2_起步包顶层文档` 48 项：README/55/INDEX/AGENTS.md 等（含三甲外迁当日登记与各历史任务回写，部分已含本周期 Fix2~Fix3 的行——提交时随 A 组一起或单独均需人工确认）。
- `B3_仓库根与其他` 174 项：`.agents/skills/`（8 个技能修订）、`.gitignore`、根文档、`取数/`、`运维处置/` 等历史会话产出（F 盘本仓多任务并存的工作区常态）。

### 5.3 C 组：三甲外迁删除项（707 项，2026-11-04 既定迁移）

`开发起步包/output_r189/` 整树 + 88/189/191/195/218×4 编号资产（已迁至 `E:/三甲复审/6、数管中心三甲数据上报/三甲复审数据接口规范+值域2.3`，`check_doc_index.py MIGRATED_EXTERNAL_WHITELIST` 同源登记，检查 0 error 0 warn 已验证）。建议作为独立 commit（纯删除+登记），不与 A/B 混提。

---

## 六、遗留与建议

1. **pg_trgm/函数索引 DDL**（f3s3_perf_270k.txt §四）：keyword 与 match_mode 如需再压（<0.8s），生产维护窗口逐例批准后执行；当前纯写法已全部达标。
2. **SSH 隧道稳定性**：R1 中断实证 47E 连坐形态；长跑全量前建议 `dev_env.sh` 隧道自检 + ServerAliveInterval（已设 30s）。
3. **`tools/fancyhis_src_build_candidates.py` 等 A4 未跟踪工具**：非本周期产出，随 B3 历史项一并评估。

## 七、最终裁定

**LOCAL_VERIFIED_FULL_GREEN**——Day1~Fix3 全周期收官达成：

- 后端全仓 **2723 passed / 0 failed / 0 errors**（R3 终跑，完整日志落盘；含 Fix3 修复的 47 项 F/E 清零与 4 项 cwd 缺陷根治）
- 前端 **432 passed**（65 文件）+ typecheck 双过 + build 三 gzip 预算全 PASS
- 27 万级压测全场景 p50 < 1.5s（Day4 例外留账 #3 清账，summary 4678→707ms）
- 工程守护四件套全绿（doc_index 0E0W / 迁移 68 环 / OpenAPI 0 漂移 / navigator OK）+ 13 保护文件 13/13 一致（附取证）
- 隔离库已恢复浏览器演示就绪（三种子回执与 Day5 一致）
- 铁律零违反：零迁移、零生产库连接、零删测试/弱化断言/--ignore、零触碰他人域

待管理员事项：按 §五 分域清单审阅提交（本任务未执行任何 git commit/push）；§六 DDL 建议留生产维护窗口逐例批准。
