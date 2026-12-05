# T3 采集摘要：LIS_SOURCE（2026-11-22T14:18:04）

- 成功列 **90**；跳过 3（高基数/PII 作废/预算）；错误 7
- 预算：查询 107/150，源端耗时 62s/180s
- 熔断：未触发；断点续跑：`--resume`（state: t3_LIS_SOURCE.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| dbo.req_item_dict.comb_flag | A | full_group_by | 1 | 字典表 |
| dbo.req_item_dict.emer_flag | A | full_group_by | 1 | 字典表 |
| dbo.req_item_dict.infection_flag | A | full_group_by | 2 | 字典表 |
| dbo.req_item_dict.noneedreport_flag | A | full_group_by | 1 | 字典表 |
| dbo.req_item_dict.nuclein_flag | A | full_group_by | 1 | 字典表 |
| dbo.req_item_dict.out_flag | A | full_group_by | 1 | 字典表 |
| dbo.req_item_dict.payinback_flag | A | full_group_by | 2 | 字典表 |
| dbo.req_item_dict.sex_flag | A | full_group_by | 1 | 字典表 |
| dbo.fee_item_dict.feecount_class | A | full_group_by | 1 | 字典表 |
| dbo.fee_item_dict.his_class | A | full_group_by | 1 | 字典表 |
| dbo.plan_dict.emer_flag | A | full_group_by | 2 | 字典表 |
| dbo.plan_dict.plan_type | A | full_group_by | 1 | 字典表 |
| dbo.plan_dict.valid_flag | A | full_group_by | 1 | 字典表 |
| dbo.off_skillauth_dict.level | A | full_group_by | 1 | 字典表 |
| dbo.bact_eval.redo_flag | A | full_group_by | 1 |  |
| dbo.bact_medresult.redo_flag | A | full_group_by | 1 |  |
| dbo.bact_medresult.result_flag | A | full_group_by | 12 |  |
| dbo.bact_report.level | A | full_group_by | 4 |  |
| dbo.bact_sample.alter_flag | A | full_group_by | 3 |  |
| dbo.bact_sample.charge_flag | A | full_group_by | 2 |  |
| dbo.bact_sample.emer_flag | A | full_group_by | 2 |  |
| dbo.bact_sample.encrypt_flag | A | full_group_by | 2 |  |
| dbo.bact_sample.germ_flag | A | full_group_by | 3 |  |
| dbo.bact_sample.pat_sex | A | full_group_by | 3 |  |
| dbo.bact_sample.processprint_flag | A | full_group_by | 1 |  |
| dbo.bact_sample.stat_flag | A | full_group_by | 1 |  |
| dbo.bact_sample_history.alter_flag | A | full_group_by | 2 |  |
| dbo.bact_sample_history.charge_flag | A | full_group_by | 2 |  |
| dbo.bact_sample_history.emer_flag | A | full_group_by | 1 |  |
| dbo.bact_sample_history.encrypt_flag | A | full_group_by | 2 |  |
| dbo.bact_sample_history.germ_flag | A | full_group_by | 2 |  |
| dbo.bact_sample_history.pat_sex | A | full_group_by | 3 |  |
| dbo.bact_sample_history.stat_flag | A | full_group_by | 1 |  |
| dbo.bact_smearresult.modify_flag | A | full_group_by | 1 |  |
| dbo.bact_smearresult.result_flag | A | full_group_by | 5 |  |
| dbo.bact_smearresult.result_num | A | full_group_by | 1 |  |
| dbo.req_group_specimen.containpic_type | A | full_group_by | 1 |  |
| dbo.req_group_specimen.tube_flag | A | full_group_by | 1 |  |
| dbo.smp_sample.smp_status | A | full_group_by | 5 |  |
| dbo.CDR_INSPECTION_REPORT.LAB_TYPE_CODE | B | sample_100k | 37 |  |
| dbo.CDR_INSPECTION_REPORT.SEX_CODE | B | sample_100k | 2 |  |
| dbo.CDR_INSPECTION_REPORT_DETALL.RESULT_STATUS_CODE | B | sample_100k | 7 |  |
| dbo.CDR_INSPECTION_REPORT_DETALL.VISIT_TYPE_CODE | B | sample_100k | 3 |  |
| dbo.bact_sample_all.alter_flag | B | sample_100k | 3 |  |
| dbo.bact_sample_all.charge_flag | B | sample_100k | 2 |  |
| dbo.bact_sample_all.emer_flag | B | sample_100k | 2 |  |
| dbo.bact_sample_all.encrypt_flag | B | sample_100k | 2 |  |
| dbo.bact_sample_all.germ_flag | B | sample_100k | 3 |  |
| dbo.bact_sample_all.pat_sex | B | sample_100k | 3 |  |
| dbo.bact_sample_all.stat_flag | B | sample_100k | 1 |  |
| dbo.bact_samplelog.level | B | sample_100k | 6 |  |
| dbo.lab_report.alter_flag | B | sample_100k | 1 |  |
| dbo.lab_report.emer_flag | B | sample_100k | 1 |  |
| dbo.lab_report.encrypt_flag | B | sample_100k | 1 |  |
| dbo.lab_report.germ_flag | B | sample_100k | 2 |  |
| dbo.lab_report.pat_sex | B | sample_100k | 4 |  |
| dbo.lab_report.pregnancy_type | B | sample_100k | 1 |  |
| dbo.lab_report.redo_flag | B | sample_100k | 2 |  |
| dbo.lab_report.stat_flag | B | sample_100k | 1 |  |
| dbo.lab_report_autochk.review_flag | B | sample_100k | 1 |  |
| dbo.lab_reportshow.alter_flag | B | sample_100k | 1 |  |
| dbo.lab_reportshow.emer_flag | B | sample_100k | 1 |  |
| dbo.lab_reportshow.encrypt_flag | B | sample_100k | 1 |  |
| dbo.lab_reportshow.germ_flag | B | sample_100k | 2 |  |
| dbo.lab_reportshow.pat_sex | B | sample_100k | 4 |  |
| dbo.lab_reportshow.pregnancy_type | B | sample_100k | 1 |  |
| dbo.lab_reportshow.redo_flag | B | sample_100k | 2 |  |
| dbo.lab_reportshow.stat_flag | B | sample_100k | 1 |  |
| dbo.req_detail.charge_flag | B | sample_100k | 3 |  |
| dbo.req_detail.emer_flag | B | sample_100k | 4 |  |
| dbo.req_detail.other_flag | B | sample_100k | 2 |  |
| dbo.req_detail.stat_flag | B | sample_100k | 2 |  |
| dbo.req_detail.status | B | sample_100k | 3 |  |
| dbo.req_master.alter_flag | B | sample_100k | 1 |  |
| dbo.req_master.charge_flag | B | sample_100k | 3 |  |
| dbo.req_master.chargeex_flag | B | sample_100k | 1 |  |
| dbo.req_master.contest_flag | B | sample_100k | 1 |  |
| dbo.req_master.flag_cy | B | sample_100k | 3 |  |
| dbo.req_master.flag_fh | B | sample_100k | 2 |  |
| dbo.req_master.flag_sc | B | sample_100k | 3 |  |
| dbo.req_master.inlib_status | B | sample_100k | 1 |  |
| dbo.req_master_pat.emer_flag | B | sample_100k | 2 |  |
| dbo.req_master_pat.pat_sex | B | sample_100k | 4 |  |
| dbo.req_master_pat.pregnancy_type | B | sample_100k | 2 |  |
| dbo.v_EMR_INSPECTION.CHARGE_TYPE_CODE | B | sample_100k | 1 |  |
| dbo.v_EMR_INSPECTION.EXCHANGE_TYPE | B | sample_100k | 1 |  |
| dbo.v_EMR_INSPECTION.OTHER_ID_TYPE | B | sample_100k | 1 |  |
| dbo.v_EMR_INSPECTION.REPORT_ERROR_TYPE | B | sample_100k | 1 |  |
| dbo.v_EMR_INSPECTION_ALLERGY.EXCHANGE_TYPE | B | sample_100k | 1 |  |
| dbo.v_EMR_INSPECTION_ALLERGY.STATUS | B | sample_100k | 1 |  |
| dbo.CDR_INSPECTION_REPORT.SPECIMAN_TYPE_CODE | — | — | — | high_cardinality_gt50 |
| dbo.CDR_INSPECTION_REPORT_DETALL.MAX_RESULT_VALUE | — | — | — | high_cardinality_gt50 |
| dbo.CDR_INSPECTION_REPORT_DETALL.MIN_RESULT_VALUE | — | — | — | high_cardinality_gt50 |
