# B4a 执行记录：占位值域拦截漏网 P1 补丁修复与证据对齐（2026-12-06）

- 执行 AI：ZCode（GLM-5.3）·开工 16:45 ·收工 17:20 前后
- 用户授权范围：本补丁代码修复、本地仅 commit、热更新发布 `r224b`、删除 8.83 上 2 份中间旧备份（`pre_r223_r4hot` / `pre_r224_b1`）
- 红线遵守：零 `git push`/`tag`；`permissions.py` 133 目录零改动；13 保护文件 0 diff；`identity_cb_max_deactivate` 阈值未动；零 AI 代签终态

## 1. P1 漏网 Bug 与修复

**Bug**：B1 的占位拦截仅按 5 个前缀（待人工核实/待确认/待补充/未填写/待业务确认）+ PLACEHOLDER 判定，8.83 库内 2,169 条 `实测取值（含义待人工/字典确认）` 类占位行前缀为 `实测取值` 不在词表，`BLOCKED=0` 全部漏网。

**修复（两端同口径）**：
- `backend/app/services/governance_workbench_service.py`：`_PLACEHOLDER_MEANING_PREFIXES` 补 `实测取值`、`PLACEHOLDER`；新增 `_PLACEHOLDER_MEANING_SUBSTRINGS`（含义待人工/含义待字典/业务语义待确认/语义待人工确认）；判定统一 strip 后前缀（大小写不敏感）+ 子串扫描。
- `frontend/src/views/asset/governance-workbench/ValueDomainColumnCluster.vue`：`PLACEHOLDER_PREFIXES` 同步扩词表 + `PLACEHOLDER_SUBSTRINGS` 同口径。

## 2. 测试与门禁（隔离库 data_asset_test，单进程）

| 门禁 | 结果 |
|---|---|
| 后端 `test_governance_workbench_r224.py` + `test_fix1_governance_and_cockpit.py` + `test_governance_workbench_pro_day4.py` | **55 passed**（新增 B4a 5 例：正例 4 样本 + 防误伤 5 词 + 空白/大小写 + 前导空白 + 集成 409） |
| `pnpm run typecheck` | 双过（tsc --noEmit && vue-tsc --noEmit） |
| `pnpm run build` | 0 错误，gzip 三包预算内 |
| `pnpm exec vitest run --maxWorkers=2` | **69 文件 467 例全绿**（新增 B4a 扩词表过滤用例 1 例） |
| `check_migrations_tracked.py` | 68 环 head=b8c9d0e1f2a3 零新增 |
| `check_openapi_drift.py`（backend venv） | 与基线一致，0 漂移 |
| 13 保护文件 | 0 diff |

## 3. 8.83 备份清理（授权内，删前双核对）

- sha256 全量核对 4 份：保留件 `pre_r223_r1=b6305b6e2092e19d…`、`pre_r224_b2=665d473b8fb30335…` 与 B0/B2 checkpoint 留痕逐一相同 → 完好；待删件删前指纹留痕 `pre_r223_r4hot=7b5a08f509fa2e58…`、`pre_r224_b1=27640711c5cf2d2a…`。
- 显式文件名 `rm -f` 两份（无通配符）；`r1`/`b2`/表级 dump/t1-stage 未触碰。
- 磁盘：81%(13G free) → **76%(16G free)**，净释 ~3.4G，**≥15G 门禁恢复达标**。

## 4. 发布 `data-asset:r224b-20261206` + 前端 `r224b-20261206`（223 §4.3 修订版 7 步）

1. 打包 `r224b_dist.tar.gz`（1.7M，本地/远端 sha16=**20ef3764cd2c588f** 一致；严格排除 `reporting_pipeline`/`t1_daily_run.py`/`__pycache__`，包内断言 0 命中；alembic 两份迁移文件名含 reporting_pipeline 字样属链上迁移正常包含）→ 解包 `/opt/data-asset/hotpatch/r224b-20261206/`；
2. 复用写前回滚点：`pre_r224_b2_20261206_0752.dump`（07:56，晚于 B1/B2 全部落库，sha16 已核）**不重复打 1.7G dump**（磁盘刚清至 76%，r224b 为纯代码热更零数据变更）；
3. `docker build` 基底 `r212d-lob-20261105` → `data-asset:r224b-20261206`（bf75ad574057）；**9 文件 sha256 与基底逐一 SAME**（8 reporting_pipeline + t1_daily_run.py）；grep B4a 新词表关键词命中（含义待人工×2/含义待字典×1/实测取值×3）；
4. 切容器 `run_data_asset_api.sh` → **立即** `apply_overlay.sh`（OVERLAY_APPLIED count=12, py_compile OK）→ `docker restart` → `verify_overlay.sh` = **OVERLAY_OK count=12**；
5. 前端原子发布：`release_frontend.sh r224b-20261206` → current→r224b-20261206 / previous→r224-20261206；
6. 健康验收：容器 healthy、`/api/v1/health` 200。

## 5. 线上实测（r224b 容器内只读扫描）

```
pending_total=3266
BLOCKED_BY_B4a=2195  （≥2169 断言 PASS）
  分布：前缀实测取值=2169 / 含义待字典=3 / 业务语义待确认=12 / 语义待人工确认=11
probe=待激活 hits=1 false_positive=0
probe=待修改密码 hits=1 false_positive=0
probe=待病案室审核 hits=1 false_positive=0
probe=待科主任审核 hits=1 false_positive=0
probe=正常入库 hits=0
→ ALL_ASSERTS_PASS（SET TRANSACTION READ ONLY，零写入）
```

修复前同类扫描 `BLOCKED=0`（仅前缀词表）→ 修复后 **2,195**，漏网 2,169 条 `实测取值` 主体全数拦截，另捕获 26 条子串占位。

## 6. 终验证据对齐与清场

- r224b 容器内重跑 `r224_fullchain_verify.py`：**10/10 asserts 全 true**（generated_at=2026-12-06T09:05:51Z）；JSON 已 scp 覆盖回 `output_r224/b3_closure/r224_fullchain_verify.json`；
- 清场：宿主机删 `/tmp/r224/pack.tar`(19.8M)/旧 `dist/`(6M)/`r224b` 中转件；保留 `/tmp/r224/in|out|state`（540K，S2.3 今晚所需轻量脚本与白名单）；容器内 `/tmp/r224/out` 保留待 S2.3 后清场；
- `df -h /` = **76%（16G free ≥ 15G）**。

## 7. 文档与提交

- `55_系统未完成事项统一执行计划.md` L15 顶部状态 `PLAN_READY` → `PARTIAL_WAITING_USER`（与下表 224 行一致）；
- `b3_closure/执行记录_B3.md` 补注 `RUN-2a3383b5c959` 的 `candidates_deactivate=24 > 20`（candidates_total=21 为去重总数，熔断维度计数 24）；
- B2/B3/B4a 改动仅本地 `git commit`（排除 >5MB 大包、人名 PDF、13 保护文件），零 push/tag。
- 当前为白天（~17:10），**S2.3 夜间重采保持待今晚 22:00–06:00 执行不动**。
