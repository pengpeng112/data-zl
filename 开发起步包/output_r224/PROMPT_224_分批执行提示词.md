> 类别：待办

# 224 号分批执行计划 —— 可直接复制的简洁提示词（B0 → B3）

> **使用顺序**：请按 **B0 → B1 → B2 → （您登录工作台签批 & 账号治理裁决）→ B3 → （完成后交回我核查）** 的顺序，每次新开或续用会话复制对应一段提示词给执行 AI 即可。

---

## 提示词 1 · 批次 B0（P0 紧急清理 8.83 磁盘 + 刷新 187 + 修正 223 §4.3，预计 1.0–1.5h）

```text
请严格阅读并遵守根级 AGENTS.md，再阅读以下文件：
1. 开发起步包/224_生产磁盘治理工作台修复与223终验闭环分批执行计划.md（§0、§0.5 与 §1 批次 B0）
2. 开发起步包/output_r224/checkpoint.json 与 224_总执行交接与核查总账.md

现在执行 **224 批次 B0**（我已授予 D1 清理授权）：
1. 开工前先跑 `python tools/ai_handoff.py status` 与 `git status --short`，然后用 `ai_handoff.py claim` 登记本批 scope；
2. 登录 10.10.8.83，先校验 `data_asset_pre_r223_r1_20261205_0715.dump` 与 `data_asset_pre_r223_r4hot_20261205_1657.dump` 均存在且记录 sha256（缺一立即停手）；
3. 严格按 B0 S0.2/S0.3 白名单，仅删除指定的 3 份 12-05 中间重复备份、7 个 3-4 个月前退出的孤儿数据资产容器、悬空层及旧 Docker 镜像（严禁删 hdis-drill、t1-stage 与保留清单内 3 个镜像）；
4. 验收 `df -h /` 使用率 <75% 且可用 ≥15G、`data-asset-api` healthy、`verify_overlay.sh` 输出 `OVERLAY_OK count=12`；
5. 只读查 8.83 刷新 `开发起步包/187_平台各系统数据探索情况总说明.md` 页首与 §1 全表，并按 S0.5 修正 `223` 计划 §4.3 镜像标签与回滚 overlay 步骤；
6. 禁止修改任何业务代码、禁止改 PG 数据、禁止 git commit/push；
7. 写齐 `output_r224/b0_disk_and_sync/执行记录_B0.md`、`execution_trace.json`，回填 `224_总执行交接与核查总账.md` 与 `checkpoint.json`（B0=DONE），跑 `check_doc_index.py`（error=0）后释锁，向我汇报 B0 实测前后对比与异常项。
```

---

## 提示词 2 · 批次 B1（工作台 4 处修复 + S121 安全化 + 本地分域提交 + 生产热更新，预计 2.0–2.5h）

```text
请严格阅读并遵守根级 AGENTS.md、backend/AGENTS.md、frontend/AGENTS.md，再阅读：
1. 开发起步包/224_生产磁盘治理工作台修复与223终验闭环分批执行计划.md（§0、§0.5 与 §2 批次 B1）
2. 开发起步包/output_r224/checkpoint.json 与 224_总执行交接与核查总账.md
3. 锁死测试文件：`frontend/tests/fix1GovernancePermissionsAndRace.test.ts`、`governanceWorkbenchDay4.test.ts`、`welcomeAiGovernancePulseDay5.test.ts`、`polish1TableDetailAndHeaders.test.ts`

确认 B0=DONE 后，执行 **224 批次 B1**（我已授予 D3 修复发版与 D5 本地分域提交授权）：
1. 双检 + `ai_handoff.py claim` 占位；绝不改动 `tools/dev_env.sh` 的 13 个他人域保护文件，绝不改动 `backend/app/api/v1/permissions.py` 的 133 目录与默认授权；
2. 按 §2 S1.1–S1.4 依次完成：
   - `security.py` 新增 `require_any_permission`，`relation_reviews.py` 兼容 `asset.relation.review` 与 `relation:review`；
   - `RelationRiskWorkbench.vue` 接入多选 + `batchReviewRelationRisk` 批量批准/拒绝，如实按 `results` 统计成败；
   - `relation-review/index.vue` 顶部增加“本页改正式主表/草稿请去快审工作台”提示，Toast 改为读取后端真实 `updated`；
   - `governance_workbench_service.py` 与 `ValueDomainColumnCluster.vue` 落定锁内校验 `deprecated`、硬拦截占位含义返回 409（`placeholder_ids`）与文案明示“本页可审项”；
   - `backend/app/main.py` 对 `sanjia_monitor` 做 `ImportError` 安全条件挂载；
3. 按 S1.5 补齐后端与前端测试，在 `data_asset_test` 隔离库（禁止连生产库跑单测）跑通新增与既有测试、`pnpm run typecheck && build && vitest run`、`check_migrations_tracked.py`（68 环）、`check_openapi_drift.py` 与 13 保护文件 0 diff；
4. 按 S1.6 做**仅本地 `git commit`**（分域提交、排除临时/PII/13 保护文件；**严禁 `git push` 或 `git tag`**）；
5. 按 S1.7 先宿主机全量 `pg_dump` 备份，再严格排除 `reporting_pipeline` 与 `t1_daily_run.py` 打包构建 `data-asset:r224-YYYYMMDD` 上线；切容器后**必须立即跑 `apply_overlay.sh` → `docker restart data-asset-api` → `verify_overlay.sh`（OVERLAY_OK count=12）** 并发布前端与完成 7 项冒烟；
6. 写齐 B1 四件留痕（执行记录、trace、总账、checkpoint `B1=DONE`）并释锁，向我汇报 B1 验证结果、Commit ID 与生产冒烟实况。
```

---

## 提示词 3 · 批次 B2（污染脚本根治 + 253 行回填 + D4 裁决落库 + 工作台指引，预计 2.0–2.5h）

```text
请严格阅读并遵守根级 AGENTS.md，再阅读：
1. 开发起步包/224_生产磁盘治理工作台修复与223终验闭环分批执行计划.md（§0、§0.5 与 §3 批次 B2）
2. 开发起步包/output_r224/checkpoint.json 与 224_总执行交接与核查总账.md

确认 B1=DONE 后，执行 **224 批次 B2**（我已授予 D4 四项裁决授权）：
1. 双检 + `ai_handoff.py claim` 占位；严禁替我做任何 `confirmed`/`approved`/`rejected`/`formal` 终态签批，严禁触碰 HRP；
2. 按 §3 S2.1–S2.2 修复 `output_r222/scripts/collect_vd_safe.py`（彻底删除 L370–380 无条件跨字典盲配，改为显式表.列字典锚定；失败查询与耗时计入预算；先落盘结果再标 `done`）与 `import_vd_safe.py`（拒绝无锚定 `dict_meaning`；新增 `--backfill-placeholder` 仅回填 `pending` 占位行且复跑归零），并用离线用例验证修复效果；
3. 若当前不在 `22:00–06:00` 夜间窗口，请先完成离线部分和脚本准备并询问我是否豁免窗口后再跑 S2.3 对 4 系统 253 行的安全重采与 `--backfill-placeholder` 回填（如在夜间窗口直接按只读限量规范执行）；
4. 写前先对 8.83 PG 全量 `pg_dump` 备份（`chmod 600` 记 sha16），编写 `output_r224/scripts/b2_apply_d4_rulings.py` 先 `--mode dry-run` 再单事务执行 D4 裁决并复跑归零：
   - 登记 JHEMR 147 条 L0 保留与 PACS 7 条（id=3016–3022）白名单保留；
   - 精准撤回 R3 87 条无探针证据结构草稿（断言行数 `== 87` 且逐条写审计 `before_data`）；
   - 按完整物理键（含 system/source/有序列名）全字段核对 S3.2 296 条既有草稿，100% 匹配者升级为 `confidence='A', validation_status='declared_fk'`（保持 `draft` 不变），未匹配清单单列输出；放行 13 条字典确认自引用外键入 `draft`；
   - 对 `graph_diag_raw.json` 中仅在 `asset_tables` 精确唯一命中的可确定孤儿端点（裸表名/DOCARE owner/大小写）做规范化并重验 `orphan_references` 下降；
5. 生成 `output_r224/b2_data_and_signoff/B2_工作台签批操作指引.md`，明确我在新版 `/asset/governance-workbench` 的签批步骤（含分类双人提案审批提醒）；
6. 写齐 B2 四件留痕（checkpoint 置 `WAIT_USER_SIGNOFF_THEN_B3`）并释锁，向我交付操作指引，等待我完成工作台签批。
```

---

## 提示词 4 · 批次 B3（方案 A 恢复身份夜跑 + 真全链路终验 + 工单与 0E0W 收官，预计 1.5–2.0h）

> ⚠️ **发送时机**：请先按 B2 指引登录更新后的 `/asset/governance-workbench` 完成三类批量签批，再把下面提示词发给执行 AI。

```text
我已在升级后的平台工作台完成 B2 指引的三类签批（若需要账号治理裁决复核包请在本批先导出给我操作，若我已完成次日夜跑核对请一并查验）。
请严格阅读并遵守根级 AGENTS.md，再阅读：
1. 开发起步包/224_生产磁盘治理工作台修复与223终验闭环分批执行计划.md（§0、§0.5 与 §4 批次 B3）
2. 开发起步包/output_r224/checkpoint.json 与 224_总执行交接与核查总账.md

确认 B2=DONE 后，执行 **224 批次 B3**（我已授予 D2 方案 A 与 D6 exports 目录整理授权）：
1. 双检 + `ai_handoff.py claim` 占位；严禁私改生产 `identity_cb_max_deactivate` 阈值；
2. 按 §4 S3.1 处理方案 A：只读导出 8 增量+309 `disabled` 的脱敏分批复核表供我账号治理裁决，并核查 `asset_identity_scheduler_runs` 与 `asset_identity_sync_batches`（若当晚未重跑或仍熔断，先停在等待复验，**严禁谎报恢复或改阈值**）；
3. 按 §4 S3.2–S3.3 执行 B1 发版后的**用户签批精准时间窗回读**与真·全链路只读终验 `r224_fullchain_verify.py`（须实测 `column_count IS NULL`+差值漂移均=0、工作台 3 接口+AI Pulse+Sanjia 真实响应 200、12 系统 `system-context`、Copilot 寻径、`scan_sql_risk_pro('HIS.LAB_RESULT')` 精确命中 `big_table_unbounded`、值域 0 PII & 白名单外 0 超长 JSON、同步离线资产包并做线上/本地**逐键集合 0 差异**+`manifest --verify` ok，**不运行 `--regenerate-148`**）；
4. 按 §4 S3.4 先只读查明 `8.83` 上 `SDDW_PROD` 的 `credential_ref` 映射再更新外部协作工单（将 CORE2DB 收紧为 31 表最小权限）；同时按 D6 整理 `取数/exports/47..62` 目录缺失 `.md` 与分层结构（绝不删任何原件），使 `python tools/check_doc_index.py` 达成 **`error 0 / warn 0`**；
5. 按 §4 S3.5 跑 `ai_navigator.py --build`、`check_instruction_drift.py`、`13 保护文件 0 diff` 与**分开的** `pytest tools/tests/ -q`、`pytest backend/tests/test_ai_navigator.py -q`；仅当签批、夜跑、真终验全部实证通过时才将 224 与 `55`/`README.md`/`checkpoint.json` 置 `ALL_DONE`（否则如实标 `PARTIAL_WAITING_USER` 并写清剩余项）；
6. 写齐 B3 四件留痕并释锁，向我汇总最终账目。
```

---

## 提示词 5 · 执行完成后交回我（主 AI）做最终核查（极简版）

```text
另一个 AI 已按 224 号计划执行完成，请你在只读核查模式下全面核查 `开发起步包/output_r224/224_总执行交接与核查总账.md`、`checkpoint.json`、各批 `执行记录_B*.md`、10.10.8.83 现场库/磁盘/容器/夜跑结果及本地 Git/测试状态（必要时可再次调用本机 codex 只读复核），确认是否真正全部闭环且无遗留问题。
```
