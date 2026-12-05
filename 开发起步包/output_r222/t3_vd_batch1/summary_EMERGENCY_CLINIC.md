# T3 采集摘要：EMERGENCY_CLINIC（2026-11-22T14:08:30）

- 成功列 **44**；跳过 9（高基数/PII 作废/预算）；错误 0
- 预算：查询 55/150，源端耗时 2s/180s
- 熔断：未触发；断点续跑：`--resume`（state: t3_EMERGENCY_CLINIC.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| CLINIC.MED_MONITOR_ABNORMAL_DATA_DICT.SCOPE_TYPE | A | full_group_by | 1 | 字典表 |
| CLINIC.MED_VALUE_TYPE_DICT.VALUE_TYPE | A | full_group_by | 5 | 字典表 |
| CLINIC.MED_BLOOD_GAS_DICT.BLG_STATUS | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_CLINIC_BED_DICTIONARY.BED_STATUS | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_CLINIC_CURE_TEMPLET.CURE_LEVEL | A | full_group_by | 5 |  |
| CLINIC.MED_CLINIC_CURE_TRANSFER.CURE_CHANGE_TYPE | A | full_group_by | 3 |  |
| CLINIC.MED_CLINIC_KNOWLEDGE.SYSTEM_LEVEL | A | full_group_by | 4 |  |
| CLINIC.MED_CLINIC_KNOWLEDGE_CATEGORY.MEDICINE_TYPE | A | full_group_by | 2 |  |
| CLINIC.MED_CLINIC_PATIENT_SAY.MDT_TYPE | A | full_group_by | 1 |  |
| CLINIC.MED_CLINIC_TRIAGE_AGAIN.NEW_LEVEL | A | full_group_by | 0 |  |
| CLINIC.MED_CLINIC_TRIAGE_AGAIN.OLD_LEVEL | A | full_group_by | 0 |  |
| CLINIC.MED_CLINIC_TRIAGE_FAST.MEDICINE_TYPE | A | full_group_by | 2 |  |
| CLINIC.MED_CLINIC_TRIAGE_FAST.TRIAGE_LEVEL | A | full_group_by | 2 |  |
| CLINIC.MED_CLINIC_TRIAGE_HELP.LEVEL_BEGIN | A | full_group_by | 17 |  |
| CLINIC.MED_CLINIC_TRIAGE_HELP.LEVEL_CODE | A | full_group_by | 4 |  |
| CLINIC.MED_CLINIC_TRIAGE_HELP.LEVEL_END | A | full_group_by | 17 |  |
| CLINIC.MED_CLINIC_TRIAGE_HELP.VITAL_SIGN_TYPE | A | full_group_by | 6 |  |
| CLINIC.MED_CLINIC_TRIAGE_WRONG.ERR_TYPE | A | full_group_by | 3 |  |
| CLINIC.MED_CLINIC_VULNUS_DEGREE.DEGREE_RESULT | A | full_group_by | 17 |  |
| CLINIC.MED_CLINIC_VULNUS_DEGREE.VULNUS_TYPE | A | full_group_by | 5 |  |
| CLINIC.MED_EMR_EDITOR_SYMBOLS.STATUS | A | full_group_by | 2 |  |
| CLINIC.MED_MONITOR_FUNCTION_CODE.ITEM_TYPE | A | full_group_by | 1 |  |
| CLINIC.MED_MONITOR_FUNCTION_CODE.PARM_CLASS | A | full_group_by | 8 |  |
| CLINIC.MED_MONITOR_FUNCTION_CODE.USE_FLAG | A | full_group_by | 1 |  |
| CLINIC.MED_MONITOR_FUNCTION_CODE.VALUE_TYPE | A | full_group_by | 4 |  |
| CLINIC.MED_MONITOR_FUNCTION_CODE.WARD_TYPE | A | full_group_by | 2 |  |
| CLINIC.MED_VIEW_ADMINISTRATION_DICT.ADMINISTRATION_TYPE | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_VIEW_CLINIC_ITEM_DICT.ITEM_CLASS | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_VIEW_EXAM_CLASS_DICT.EXAM_CLASS_CODE | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_VIEW_EXAM_CLASS_DICT.EXAM_CLASS_ID | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_VIEW_EXAM_ITEM_DICT.EXAM_CLASS_ID | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_VIEW_EXAM_SUBCLASS_DICT.EXAM_CLASS_ID | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_VIEW_LAB_CLASS_DICT.LAB_CLASS_ID | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_VIEW_LAB_ITEM_DICT.LAB_CLASS_ID | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_VIEW_ORDER_CLASS_DICT.ORDER_CLASS_CODE | A | full_group_by | 0 | 字典表 |
| CLINIC.MED_CLINIC_CHECK_MASTER.CHECK_STATUS | B | sample_100k | 3 |  |
| CLINIC.MED_CLINIC_CHECK_MASTER.CLINIC_STATUS | B | sample_100k | 1 |  |
| CLINIC.MED_CLINIC_CHECK_MASTER.CURRENT_LEVEL | B | sample_100k | 5 |  |
| CLINIC.MED_CLINIC_CHECK_MASTER.EMR_STATUS | B | sample_100k | 1 |  |
| CLINIC.MED_CLINIC_CHECK_MASTER.ORDERS_EXEC_STATUS | B | sample_100k | 1 |  |
| CLINIC.MED_CLINIC_CHECK_MASTER.RESET_LEVEL | B | sample_100k | 4 |  |
| CLINIC.MED_CLINIC_CURE_NODE_TIME.NODE_TYPE | B | sample_100k | 2 |  |
| CLINIC.MED_CLINIC_NUESING_LIST.NURSING_TYPE | B | sample_100k | 7 |  |
| CLINIC.MED_CLINIC_PATH_LIST.CURE_RESULT | B | sample_100k | 1 |  |
| CLINIC.MED_CLINIC_KNOWLEDGE.CATEGORY_ID | — | — | — | pii_suspect_discarded |
| CLINIC.MED_CLINIC_KNOWLEDGE_CATEGORY.CATEGORY_ID | — | — | — | pii_suspect_discarded |
| CLINIC.MED_CLINIC_LISTITEM.ITEM_TYPE | — | — | — | high_cardinality_gt50 |
| CLINIC.MED_CLINIC_PATIENT_SAY.CATEGORY_ID | — | — | — | pii_suspect_discarded |
| CLINIC.MED_CLINIC_TRIAGE_FAST.CATEGORY_ID | — | — | — | pii_suspect_discarded |
| CLINIC.MED_EMR_CODETABLE.CATEGORY | — | — | — | pii_suspect_discarded |
| CLINIC.MED_EMR_EDITOR_CODE_TABLE.CATEGORY | — | — | — | pii_suspect_discarded |
| CLINIC.MED_HEAD_ITEM_INFO.ITEM_TYPE | — | — | — | pii_suspect_discarded |
| CLINIC.MED_CLINIC_NUESING_LIST.NURSING_SIGN | — | — | — | pii_suspect_discarded |
