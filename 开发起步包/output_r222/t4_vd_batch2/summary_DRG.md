# T3 采集摘要：DRG（2026-11-22T14:09:12）

- 成功列 **20**；跳过 1（高基数/PII 作废/预算）；错误 0
- 预算：查询 22/150，源端耗时 11s/180s
- 熔断：未触发；断点续跑：`--resume`（state: t3_DRG.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| bus_system.basic_adrg_rule.type | B | sample_100k | 6 |  |
| bus_system.diseases_related_group.pay_type | B | sample_100k | 2 |  |
| dw.balance_statistics_month_di.insued_type | B | sample_100k | 2 |  |
| dw.case_base_df.icu_type_id | B | sample_100k | 1 |  |
| dw.case_base_df.insued_type | B | sample_100k | 3 |  |
| dw.case_base_df.main_anesthesia_type_id | B | sample_100k | 16 |  |
| dw.case_base_df.main_incision_type_id | B | sample_100k | 14 |  |
| dw.case_base_df.main_operation_level_code | B | sample_100k | 2 |  |
| dw.case_base_df.out_pat_type_id | B | sample_100k | 1 |  |
| dw.case_base_df.sex_code | B | sample_100k | 3 |  |
| dw.case_base_group_df.case_status_id | B | sample_100k | 1 |  |
| dw.case_base_group_df.group_status | B | sample_100k | 1 |  |
| dw.case_base_group_df.high_low_type | B | sample_100k | 4 |  |
| dw.case_base_group_df.icu_type_id | B | sample_100k | 1 |  |
| dw.case_base_group_df.insued_type | B | sample_100k | 3 |  |
| dw.case_base_group_df.main_anesthesia_type_id | B | sample_100k | 17 |  |
| dw.case_base_group_df.main_incision_type_id | B | sample_100k | 14 |  |
| dw.case_base_group_df.main_operation_level_code | B | sample_100k | 1 |  |
| dwd.case_group_result_di.group_status | B | sample_100k | 2 |  |
| ods.operation_dict.category_code | B | sample_100k | 4 | 字典表 |
| dw.case_base_df.org_level | — | — | — | pii_suspect_discarded |
