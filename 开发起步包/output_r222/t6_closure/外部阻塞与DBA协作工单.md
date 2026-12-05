> 类别：证据（222-T6 外部协作工单）

# 外部阻塞与 DBA 协作工单（生成于 2026-11-22，222-T6-S6.2）

> 用途：汇总 222 全周期摸排出的外部阻塞项，供网络科/厂商/DBA 协办与用户裁决。编号 W1–W7，处置列注明建议责任方。

| # | 事项 | 现状（实测） | 需要动作 | 建议责任方 |
|---|---|---|---|---|
| W1 | `INFECTION_SURVEILLANCE`（10.10.9.45 Oracle 12c）列采集异常 | 750 表仅 53 列；`C##NIS5` 456 表 + `C##NIS6` 291 表无列，`ORA-03156` | 请厂商/DBA 允许 `C##XLYY` 读 `ALL_TAB_COLUMNS` 或提供结构导出 | 杏林厂商 / DBA |
| W2 | `BRONCHOSCOPY`（10.10.8.240）0 表空登记 | 早期登记未复核 | 连通性复核后决定采集或停用 | 网络科 + 用户裁决 |
| W3 | `LIS_CACHE`（10.10.10.70:1972） | 网络阻断（Cache 非 SQL，连接法见 190 号） | 网络开通后按 190 号连接采集 | 网络科 |
| W4 | `OUTPATIENT_APPT`（10.10.8.161） | r205 探索时 `Connection refused`；平台有 2026-09-17 快照（94 表/1,829 列） | 确认是否停服；在服则复核连通与快照时点 | 应用科 |
| W5 | `HRP` | 正式库 10.10.10.22 服务名未知（listener 通，ORA-12514）；测试库 10.10.10.23 统计信息缺失致字典查询每条约 13 秒 | 向用友要服务名；测试库补统计或限采 | 用友 / DBA |
| W6 | `TRANSFUSION_NEW`（10.10.8.7）凭据为 `sa`（高权限） | 220 号：厂商限权账号只能看 4 个视图，平台现用 sa 只读校验 | 请熙恒给 `Xiheng_user` 授 `VIEW DEFINITION + SELECT`，替换凭据里的 sa | 熙恒厂商 |
| W7 | 本机开发 PG（10.20.1.153:5432/data_asset，alembic 停在 `t6a7b8c9d0e1`） | 与生产 head（`b8c9d0e1f2a3`）不一致，不能当生产基线 | 用户决定停用或重建到生产 head | 用户裁决 |

## 附：本批数据裁决清单（222 内部，随批闭环，无需外部）

| # | 事项 | 数量 | 出处 | 待裁决点 |
|---|---|---|---|---|
| D1 | T2"平台无对应的新 schema" | 94 个 | `output_r222/t2_metadata_sync/out/t2_new_schemas_not_imported.csv` | 是否纳入采集（his_source 75：ACCT/CP/CPR/DRUG_RATIONAL 等；ods 若干） |
| D2 | T2 无列视图 | 1,036 条 | `.../out/t2_views_pending_no_columns.csv` | 默认不导入（导入即制造 0 列表）；如需另批 |
| D3 | T5 FK 父列未解决 | **0 条**（S5.1b 无对象，可跳过） | `output_r222/t5_relations/fk_parent_cols_unresolved.csv` | 无 |
| D4 | T5 FK 可恢复条目 | 23 条 | `.../fk_dropped.csv` recoverable_after_t2=True | T2-Phase2B 批准回灌后重跑 S5.1 自动恢复 |
| D5 | T1 决策包 A / T5 一页纸总包 | 4 冲突 + 20 列转正 + A12/B916/C80 | `output_r222/t1_human_decisions/`、`output_r222/t5_relations/一页纸关系复核总包.md` | 用户在平台界面逐条操作（见 `t6_closure/操作清单.md`） |
