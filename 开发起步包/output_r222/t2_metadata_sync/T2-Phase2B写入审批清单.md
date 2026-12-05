> 类别：证据（222-T2 审批包）

# T2-Phase2B 写入审批清单（生成于 2026-11-22，Phase2A Dry-Run 完成，**未写库**）

> 红线重申：以下任何一步都需要你在回复中点名批准（如"批准 T2-Phase2B，选方案甲"）。批准前本包不执行任何写库动作。

## 0. Dry-Run 总数字（详见 `out/dry_run_summary.json` 与 `out/dry_run_report.md`）

| 项 | 数 |
|---|---|
| HIS 方案甲影响行数（总） | **1,513**（值域 488 + 关系端点 38/37 + 草稿 128/128 + 数据源 0 + 引用 36/598/41/13/6 + canonical 1） |
| HIS 方案乙影响行数 | 1（仅 canonical；须另发版才生效） |
| 值域键重合断言 | overlap=0 ✓（方案前置条件满足） |
| NULL 端点补齐 | deterministic_exact **759** 条可补五元组；skipped 15 条（ambiguous/unmapped 不猜） |
| 元数据新表 / 新列 | **256 / 6,286**（来源1 资产包 7 表 342 列；来源2 fancyhis 174 表 3,991 列带注释；r205 各源 75 表 1,953 列） |
| 已有表补列 | **17,137** 列 / 1,400 表（his_source 6,098、docare 5,902、mobile_nursing 2,362、paperless 1,745 为主力——0 列表治理主收益） |
| 冲突跳过 | 1（`FXJCPT.CDA_DICTIONARY` 属 DATA_CENTER，符合预期） |
| 无列视图（本批不导） | **1,036** 条（导入即制造 0 列表；清单 `out/t2_views_pending_no_columns.csv`） |
| 平台无对应的新 schema | **94** 个不导入（清单 `out/t2_new_schemas_not_imported.csv`；his_source 75 + docare 4 + ods 若干等，S6.2 工单裁决） |
| column_count 重算 | 影响 10,326 行（计划原 SQL 与四键版行数一致；2B 用**四键版**防 LIS/ECG 共 dbo 串数） |
| 红线核查 | stop=False（首跑 3 条红线经归因修正：无列视图 1,036 不导 + 来源2/3 去重 289；详见脚本注释与 summary） |

## 1. 请逐项批准（回复格式："批准 T2-Phase2B，选方案甲/乙；其余按清单默认"）

| # | 事项 | 默认方案 | 需你决定 |
|---|---|---|---|
| 1 | **备份**（S2.4）：宿主机 `pg_dump -Fc` → `/opt/data-asset/backup/data_asset_pre_r222_t2_<ts>.dump`，回执 `t2_backup_receipt.json` | 执行 | 必批（写库前置） |
| 2 | **HIS 身份方案** | **方案甲**（推荐：1,513 行 UPDATE + canonical 1 行，零发版即生效） | 二选一；选甲则附 5 项文档联动（hisuser SKILL / context_his_source.json / 216 / sjzc 技能 / value_domains.json 重导） |
| 3 | **NULL 端点补齐**：759 条 UPDATE（补全 from/to 五元组） | 执行 | 必批；15 条 skipped 不动 |
| 4 | **元数据写入**（每源一个事务，来源1→2→3 顺序；只增不删；新表 `candidate`/`r222-t2-r205`） | 执行 | 必批；任一事务行数与 dry-run 不一致即回滚停手 |
| 5 | **column_count 重算**：四键版 UPDATE 10,326 行 | 执行 | 必批 |
| 6 | 无列视图 1,036 条 | **不导入**（推荐） | 如需导入另批（会加重 0 列表） |
| 7 | 94 个新 schema | **不导入**（推荐），列入 S6.2 工单 | 如需纳入另批 |
| 8 | 资产包重导 + 双端对账（S2.6） | 方案甲批准后执行 | 含 `tables.csv` 表头核对 / manifest --verify / 双端计数差 0 |

## 2. 写入执行顺序（获批后）

```
备份 → HIS 方案(1事务) → NULL 端点(1事务) → 元数据(每源1事务: pkg → fancyhis → r205逐源)
→ column_count(1事务) → 复跑 dry-run 全零验证 → 资产包重导 → checkpoint T2=DONE
```

每个事务写一条 `asset_govern_audit_logs`（operator=`r222-t2-sync`，带源与计数）。

## 3. 副作用说明

- 新增表/列**不自动获得安全分级**（210 号）：完成分级前按平台策略可能被拒绝导出；是否补跑分类候选由你另行决定。
- 新列注释仅来源 2（fancyhis live）带，r205 列注释留空（r205 columns.csv 无注释列）。
- 方案甲的文档联动若不执行，`hisuser-readonly-sql` 技能与 sjzc 全局技能里的"HIS_SOURCE"描述将与平台不一致（提示语会引导到 HIS）。
