# 222 T2 Dry-Run 报告（2026-12-05，只读，未写库）

**stop=False**

## 1. HIS 身份方案（2B 由用户二选一）
- 值域键重合断言：overlap=0（须为 0）
- **方案甲（推荐）** 总影响行数 0：asset_column_value_domains=0、asset_relations(from)=0、asset_relations(to)=0、asset_relation_reviews(from)=0、asset_relation_reviews(to)=0、asset_data_sources=0
- 方案乙：仅 canonical 1 行（单独执行不改善 AI 查询，须另发版）

## 2. NULL 端点补齐：deterministic_exact 可补 759 条；skipped 15 条（ambiguous/unmapped 不猜）

## 3. 元数据差量（只增不删）
| 来源 | 映射schema | 新表 | 新列 | 补列表 | 补列 | 冲突跳过 | 新schema未导入 |
|---|---|---|---|---|---|---|---|
| 来源1_资产包 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 来源2_fancyhis | 2 | 0 | 0 | 0 | 0 | 1 | 0 |
| r205:cardionet_sqlserver_10_10_10_80 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:ecg_sqlserver_10_10_10_80 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:his_source_10_10_10_15 | 15 | 184 | 2686 | 0 | 0 | 0 | 73 |
| r205:jhemr_vastbase_10_10_8_177 | 6 | 6 | 163 | 810 | 12773 | 6 | 1 |
| r205:lis_sqlserver_10_10_10_73 | 1 | 15 | 88 | 738 | 8049 | 0 | 0 |
- 合计：新表 205 / 新列 2937 / 补列 20822 / 冲突 7 / 新 schema 未导入 74
- 0 列表预计减少：已有表补列覆盖 1548 张（column_count 现状 NULL 13,644 + 0 共 294，见 T1）

## 4. column_count 重算：计划原 SQL 影响 0 行；四键修正版影响 3244 行（2B 建议用四键版，原因见 summary）

## 副作用说明
- 新增表/列不会自动有安全分级（210 号分类）：完成分级前按平台策略可能被拒绝导出；是否补跑分类候选由用户决定。
- 新表 include_status='candidate'、source='r222-t2-r205'；新列注释仅来源 2（fancyhis live）带，r205 列注释留空。
- 文档联动（若 2B 选方案甲）：见 t2_his_identity_plans.json plan_a.doc_sync_list。
