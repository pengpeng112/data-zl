# T3 采集摘要：PACS_SOURCE（2026-11-22T14:11:06）

- 成功列 **76**；跳过 1（高基数/PII 作废/预算）；错误 0
- 预算：查询 77/150，源端耗时 8s/180s
- 熔断：未触发；断点续跑：`--resume`（state: t3_PACS_SOURCE.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| gecris.GUI.category_id | A | full_group_by | 16 |  |
| gecris.MediaInfo.owner_type | A | full_group_by | 1 |  |
| gecris.MemoInfo.Status | A | full_group_by | 2 |  |
| gecris.ModalityInfo.iws_type | A | full_group_by | 1 |  |
| gecris.ModalityProcedureStep.Status | A | full_group_by | 2 |  |
| gecris.PersonInfo.iws_type | A | full_group_by | 2 |  |
| gecris.PriceInfo.Status | A | full_group_by | 2 |  |
| gecris.PrintTemplate.State | A | full_group_by | 1 |  |
| gecris.PrintTemplate.Type | A | full_group_by | 1 |  |
| gecris.ProcedureInfo.Status | A | full_group_by | 1 |  |
| gecris.ProcedureStepInfo.Status | A | full_group_by | 2 |  |
| gecris.TimerTask.status | A | full_group_by | 2 |  |
| gecris.UserManagement.Status | A | full_group_by | 5 |  |
| gecris.UserManagement.iws_type | A | full_group_by | 1 |  |
| gecris.YYPT_ORDER.sex | A | full_group_by | 2 |  |
| gecris.app_config.config_category | A | full_group_by | 2 |  |
| gecris.caip.status | A | full_group_by | 2 |  |
| gecris.configuration_item.configuration_item_category | A | full_group_by | 4 |  |
| gecris.configuration_item.configuration_item_default_level | A | full_group_by | 4 |  |
| gecris.configuration_item.configuration_item_type | A | full_group_by | 8 |  |
| gecris.configuration_item_rule_relation.configuration_type | A | full_group_by | 3 |  |
| gecris.configuration_item_value.configuration_item_value_level | A | full_group_by | 4 |  |
| gecris.configuration_validation_rule.configuration_validation_rule_type | A | full_group_by | 22 |  |
| gecris.dic_category.category_id | A | full_group_by | 15 |  |
| gecris.dic_category.category_status | A | full_group_by | 1 |  |
| gecris.dic_category.category_tag | A | full_group_by | 15 |  |
| gecris.dic_keyword_category.keyword_category_id | A | full_group_by | 10 |  |
| gecris.dic_keyword_item.keyword_category_id | A | full_group_by | 9 |  |
| gecris.dic_misc.dic_misc_code_type | A | full_group_by | 9 |  |
| gecris.enhancement_template_config.category_id | A | full_group_by | 4 |  |
| gecris.enhancement_template_diagnose_result.diagnose_result_id | A | full_group_by | 17 |  |
| gecris.fulltextsearch_fields.type | A | full_group_by | 3 |  |
| gecris.iws_dept_modality_mapping.iws_modality_type | A | full_group_by | 13 |  |
| gecris.iws_dept_modality_mapping.iws_type | A | full_group_by | 7 |  |
| gecris.measurement_mapping.modality_type | A | full_group_by | 2 |  |
| gecris.mywk_examinfo.send_back_status | A | full_group_by | 2 |  |
| gecris.mywk_examinfo.send_back_type | A | full_group_by | 1 |  |
| gecris.pdatacategory.flag | A | full_group_by | 1 |  |
| gecris.register_period_schedule.status | A | full_group_by | 1 |  |
| gecris.register_sch_condition_relation.type | A | full_group_by | 1 |  |
| gecris.reminder_consumer_type.consumer_type_id | A | full_group_by | 12 |  |
| gecris.reminder_level.admin_reminder_type_id | A | full_group_by | 1 |  |
| gecris.reminder_level.admin_type | A | full_group_by | 1 |  |
| gecris.reminder_level.level_id | A | full_group_by | 10 |  |
| gecris.reminder_level.owner_reminder_type_id | A | full_group_by | 1 |  |
| gecris.reminder_level.owner_type | A | full_group_by | 1 |  |
| gecris.reminder_rule.quit_trigger_status | A | full_group_by | 6 |  |
| gecris.reminder_rule.trigger_status | A | full_group_by | 6 |  |
| gecris.reminder_rule.type | A | full_group_by | 1 |  |
| gecris.reporttemplate.state | A | full_group_by | 2 |  |
| gecris.ris_configuration_item.ris_configuration_item_type | A | full_group_by | 7 |  |
| gecris.ris_configuration_item.ris_configuration_item_type_values | A | full_group_by | 21 |  |
| gecris.rpstatus_repaction_rule.permission_type | A | full_group_by | 3 |  |
| gecris.rpstatus_repaction_rule.rp_status | A | full_group_by | 3 |  |
| gecris.structure_report_rule_node.node_type | A | full_group_by | 2 |  |
| gecris.structure_report_template_node.input_type | A | full_group_by | 8 |  |
| gecris.structure_report_template_node.node_type | A | full_group_by | 5 |  |
| gecris.structure_report_tnm_config.item_type | A | full_group_by | 23 |  |
| gecris.structure_report_tnm_config.tnm_type | A | full_group_by | 3 |  |
| gecris.xds_code_category.xds_code_category_id | A | full_group_by | 16 |  |
| gecris.ExamInfo.exam_collection_mode | B | sample_100k | 1 |  |
| gecris.ExamInfo.pause_status | B | sample_100k | 1 |  |
| gecris.ExamInfo.report_type | B | sample_100k | 1 |  |
| gecris.PatientInfo.abo_type | B | sample_100k | 1 |  |
| gecris.PatientInfo.rh_type | B | sample_100k | 1 |  |
| gecris.Report.ICD10Result | B | sample_100k | 1 |  |
| gecris.Report.final_approve_flag | B | sample_100k | 1 |  |
| gecris.Report.handle_result | B | sample_100k | 1 |  |
| gecris.Report.re_approve_flag | B | sample_100k | 1 |  |
| gecris.Report.report_status | B | sample_100k | 1 |  |
| gecris.exam_attach_info.level1_owner_id | B | sample_100k | 28 |  |
| gecris.exam_attach_info.level2_owner_id | B | sample_100k | 16 |  |
| gecris.mywk_distribute_history.distribute_type | B | sample_100k | 3 |  |
| gecris.mywk_distribute_history.exam_status | B | sample_100k | 2 |  |
| gecris.pacsstudy.patient_sex | B | sample_100k | 1 |  |
| gecris.pacsstudy.study_status | B | sample_100k | 1 |  |
| gecris.dic_category.category_description | — | — | — | pii_suspect_discarded |
