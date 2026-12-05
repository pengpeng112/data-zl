# 222 T2 Dry-Run 报告（2026-11-22，只读，未写库）

**stop=True**，原因：红线：来源2_fancyhis 新表 563 > 平台 his_source_10_10_10_15 现有 1241 的 30%；红线：r205:his_source_10_10_10_15 新表 549 > 平台 his_source_10_10_10_15 现有 1241 的 30%；红线：r205:ods_8_216 新表 428 > 平台 ods_8_216 现有 701 的 30%

## 1. HIS 身份方案（2B 由用户二选一）
- 值域键重合断言：overlap=0（须为 0）
- **方案甲（推荐）** 总影响行数 1513：asset_column_value_domains=488、asset_relations(from)=38、asset_relations(to)=37、asset_relation_reviews(from)=128、asset_relation_reviews(to)=128、asset_data_sources=0、extra:asset_relation_recipes.source_system=36、extra:asset_column_value_domain_evidences.source_system=598、extra:asset_dict_medical_push_actions.target_system=41、extra:asset_dict_medical_push_runs.target_system=13、extra:asset_dict_sync_outbox.target_system=6
- 方案乙：仅 canonical 1 行（单独执行不改善 AI 查询，须另发版）

## 2. NULL 端点补齐：deterministic_exact 可补 759 条；skipped 15 条（ambiguous/unmapped 不猜）

## 3. 元数据差量（只增不删）
| 来源 | 映射schema | 新表 | 新列 | 补列表 | 补列 | 冲突跳过 | 新schema未导入 |
|---|---|---|---|---|---|---|---|
| 来源1_资产包 | 4 | 7 | 342 | 0 | 0 | 0 | 0 |
| 来源2_fancyhis | 2 | 563 | 3991 | 0 | 0 | 1 | 0 |
| r205:adverse_event_10_10_10_50 | 9 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:bloodnew_sqlserver_10_10_8_7 | {'skipped': '计划点名不导入源'} |
| r205:cardionet_sqlserver_10_10_10_80 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| r205:core2db_mysql_10_10_8_135 | 1 | 2 | 18 | 0 | 0 | 0 | 0 |
| r205:dialysis_postgresql_10_10_10_88 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:docare_oracle_10_10_10_68 | 3 | 2 | 0 | 437 | 5902 | 0 | 4 |
| r205:drg_postgresql_10_10_10_107 | 7 | 4 | 0 | 0 | 0 | 0 | 1 |
| r205:ecg_sqlserver_10_10_10_80 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| r205:emergency_clinic_10_10_10_120 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:hearing_test_postgresql_10_10_9_187 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:his_source_10_10_10_15 | 13 | 549 | 4596 | 503 | 6098 | 0 | 75 |
| r205:hisbase_oracle_10_10_10_14 | {'skipped': '计划点名不导入源'} |
| r205:hrp_10_10_10_23 | {'skipped': '计划点名不导入源'} |
| r205:interconnect_10_10_10_5 | 12 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:jhemr_vastbase_10_10_8_177 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| r205:lis_sqlserver_10_10_10_73 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| r205:mandala_emr_oracle_10_10_10_177 | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| r205:mobile_nursing_oracle_10_10_10_125 | 1 | 1 | 74 | 140 | 2362 | 0 | 0 |
| r205:mr_mgmt_10_10_10_55 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:oa_sqlserver_10_10_10_69 | 2 | 19 | 685 | 6 | 8 | 0 | 0 |
| r205:occupational_disease_sqlserver_10_10_8_96 | 1 | 0 | 0 | 1 | 1 | 0 | 0 |
| r205:ods_8_216 | 23 | 428 | 480 | 6 | 9 | 0 | 8 |
| r205:outpatient_mysql_10_10_8_161 | {'skipped': '计划点名不导入源'} |
| r205:pacs_mysql_10_10_10_191 | 10 | 0 | 0 | 165 | 1012 | 0 | 0 |
| r205:paperless_cdms_oracle_10_10_10_93 | 1 | 3 | 42 | 142 | 1745 | 0 | 0 |
| r205:pathology_sqlserver_10_10_9_41 | 1 | 1 | 4 | 0 | 0 | 0 | 1 |
| r205:physical_exam_sqlserver_10_10_10_96 | 3 | 3 | 21 | 0 | 0 | 0 | 0 |
| r205:queue_mysql_10_10_8_163 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:research_mysql_10_10_8_200 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:sddw_oracle_10_10_10_152 | 7 | 0 | 0 | 0 | 0 | 0 | 0 |
| r205:ultrasound_endoscopy_sqlserver_10_10_10_161 | {'skipped': '计划点名不导入源'} |
- 合计：新表 1582 / 新列 10253 / 补列 17137 / 冲突 1 / 新 schema 未导入 94
- 0 列表预计减少：已有表补列覆盖 1400 张（column_count 现状 NULL 13,644 + 0 共 294，见 T1）

## 4. column_count 重算：计划原 SQL 影响 10326 行；四键修正版影响 10326 行（2B 建议用四键版，原因见 summary）

## 副作用说明
- 新增表/列不会自动有安全分级（210 号分类）：完成分级前按平台策略可能被拒绝导出；是否补跑分类候选由用户决定。
- 新表 include_status='candidate'、source='r222-t2-r205'；新列注释仅来源 2（fancyhis live）带，r205 列注释留空。
- 文档联动（若 2B 选方案甲）：见 t2_his_identity_plans.json plan_a.doc_sync_list。
