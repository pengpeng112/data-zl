# T3 采集摘要：MEDICAL_RECORD_MGMT（2026-11-22T14:13:15）

- 成功列 **98**；跳过 2（高基数/PII 作废/预算）；错误 0
- 预算：查询 100/150，源端耗时 5s/180s
- 熔断：未触发；断点续跑：`--resume`（state: t3_MEDICAL_RECORD_MGMT.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| YCYL.SURNAMEDICTIONARY_.FLAG_ | A | full_group_by | 0 | 字典表 |
| YCYL.SURNAMEDICTIONARY_.LEVEL_ | A | full_group_by | 0 | 字典表 |
| YCYL.T_AD_DICT.TYPE | A | full_group_by | 0 | 字典表 |
| YCYL.ARCH_DICT.TYPE | A | full_group_by | 0 | 字典表 |
| MEDICALRECORD.MR_BASIC_FILES_QUALITY_CONTROL.REWORK_TYPE | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BASIC_FILES_QUALITY_CONTROL.TYPE_ | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BASIC_FILES_QUALITY_CONTROL.USER_TYPE | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BORROW.AUDIT_STATUS | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BORROW.BORROW_TYPE | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BORROW.LEGAL_STATUS | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BORROW.MR_LEVEL | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BORROW.PAST_STATUS | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BORROW.STATUS | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_BORROW_ADOPT.PAST_STATUS | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_QUALITY_CONTROL_USER.USER_TYPE | A | full_group_by | 2 |  |
| MEDICALRECORD.MR_QUALITY_REPAIR_RECORD.NOTICE_TYPE | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_QUALITY_REPAIR_RECORD.OUT_TYPE | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_QUALITY_REWORK.DELETE_STATUS | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_QUALITY_REWORK.GRADE_ | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_QUALITY_REWORK.REPAIR_STATUS | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_QUALITY_REWORK.REPAIR_TYPE | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_QUALITY_REWORK.TYPE_ | A | full_group_by | 0 |  |
| MEDICALRECORD.MR_STDMRQUALITYCTRL.FLAG_ | A | full_group_by | 1 |  |
| MEDICALRECORD.MR_STDMRQUALITYCTRL.LEVEL_ | A | full_group_by | 3 |  |
| MEDICALRECORD.MR_STDMRQUALITYCTRL.TOP_LEVEL_ID | A | full_group_by | 8 |  |
| YCYL.CARDIDS_.SEX_ | A | full_group_by | 3 |  |
| YCYL.CARDIDS_.STATUS_ | A | full_group_by | 1 |  |
| YCYL.DICTIONARY.TYPE_ | A | full_group_by | 0 | 字典表 |
| YCYL.DICTIONARY_.FLAG_ | A | full_group_by | 0 | 字典表 |
| YCYL.DICTIONARY_.TYPE_ | A | full_group_by | 0 | 字典表 |
| YCYL.DICT_SCHOOL.SCH_TYPE | A | full_group_by | 0 | 字典表 |
| YCYL.DICT_SPECIALITY.TYPE | A | full_group_by | 0 | 字典表 |
| YCYL.GOODSTWO_.FLAG_ | A | full_group_by | 0 |  |
| YCYL.GOODSTWO_.LEVEL_ | A | full_group_by | 0 |  |
| YCYL.MEETINGAPPLY_.STATUS_ | A | full_group_by | 0 |  |
| YCYL.MEETINGDIAGNOSE_.FLAG_ | A | full_group_by | 0 |  |
| YCYL.MR_IN_BAISC_CM.CN_TYPE | A | full_group_by | 1 |  |
| YCYL.MR_IN_BAISC_CM.MEDICAL_CLASS | A | full_group_by | 1 |  |
| YCYL.MR_IN_CLINICAL_PATHWAY_0801.MEDICAL_CLASS | A | full_group_by | 1 |  |
| YCYL.MR_IN_DIAGNOSS_MEDREC.DIAG_TYPE | A | full_group_by | 1 |  |
| YCYL.MR_IN_LEAVE.MEDICAL_CLASS | A | full_group_by | 0 |  |
| YCYL.MR_IN_LEAVE.STATUS | A | full_group_by | 0 |  |
| YCYL.MR_IN_QC_POINTS.MEDICAL_CLASS | A | full_group_by | 1 |  |
| YCYL.MR_IN_RECORD.MEDICAL_CLASS | A | full_group_by | 0 |  |
| YCYL.MR_IN_TUMOUR.MEDICAL_CLASS | A | full_group_by | 1 |  |
| YCYL.SMSINFO_.TYPE_ | A | full_group_by | 0 |  |
| YCYL.STDDISEASE_.CLEAR_CLASSIFICATION_FLAG | A | full_group_by | 3 |  |
| YCYL.STDDISEASE_.DEATH_CAUSE_FLAG | A | full_group_by | 3 |  |
| YCYL.STDDISEASE_.FLAG | A | full_group_by | 3 |  |
| YCYL.STDDISEASE_.FLAG_ | A | full_group_by | 2 |  |
| YCYL.STDDISEASE_.FLAG_2 | A | full_group_by | 4 |  |
| YCYL.STDDISEASE_.HI_FLAG | A | full_group_by | 2 |  |
| YCYL.STDDISEASE_.LEVEL_ | A | full_group_by | 2 |  |
| YCYL.STDDISEASE_.LOW_RISK_FLAG | A | full_group_by | 3 |  |
| YCYL.STDMRQUALITYCTRLRE_.FLAG_ | A | full_group_by | 1 |  |
| YCYL.STDMRQUALITYCTRLRE_.LEVEL_ | A | full_group_by | 1 |  |
| YCYL.STDMRQUALITYCTRL_.FLAG_ | A | full_group_by | 2 |  |
| YCYL.STDMRQUALITYCTRL_.LEVEL_ | A | full_group_by | 2 |  |
| YCYL.STDMRQUALITY_.FLAG_ | A | full_group_by | 2 |  |
| YCYL.STDMRQUALITY_.LEVEL_ | A | full_group_by | 2 |  |
| YCYL.MR_IN_BAISC.IN_STATUS | B | sample_100k | 5 |  |
| YCYL.MR_IN_BAISC.LOCK_SIGN | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC.MR_SIGN | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC.SEX | B | sample_100k | 4 |  |
| YCYL.MR_IN_BAISC_BEIFEN.IN_STATUS | B | sample_100k | 5 |  |
| YCYL.MR_IN_BAISC_BEIFEN.LOCK_SIGN | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC_BEIFEN.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC_BEIFEN.MR_SIGN | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC_BEIFEN.SEX | B | sample_100k | 4 |  |
| YCYL.MR_IN_BAISC_SSS.IN_STATUS | B | sample_100k | 5 |  |
| YCYL.MR_IN_BAISC_SSS.LOCK_SIGN | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC_SSS.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC_SSS.MR_SIGN | B | sample_100k | 1 |  |
| YCYL.MR_IN_BAISC_SSS.SEX | B | sample_100k | 4 |  |
| YCYL.MR_IN_CLINICAL_PATHWAY.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_CLINICAL_PATHWAY_0411.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_COST.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_LAB_RESULT.INSPECT_FLAG | B | sample_100k | 0 |  |
| YCYL.MR_IN_LAB_RESULT.INSPECT_RESULT | B | sample_100k | 0 |  |
| YCYL.MR_IN_LAB_RESULT.INSPECT_TYPE | B | sample_100k | 0 |  |
| YCYL.MR_IN_LAB_SPECIMEN.CHECK_FLAG | B | sample_100k | 0 |  |
| YCYL.MR_IN_LAB_SPECIMEN.REPORT_FLAG | B | sample_100k | 0 |  |
| YCYL.MR_IN_LAB_SPECIMEN.SEX | B | sample_100k | 0 |  |
| YCYL.MR_IN_NURSE.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_OPERATION.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_OPERATION.OPS_LEVEL | B | sample_100k | 6 |  |
| YCYL.MR_IN_OPERATION.OPS_SIGN | B | sample_100k | 6 |  |
| YCYL.MR_IN_PROGRESSNOTE.MEDICAL_CLASS | B | sample_100k | 0 |  |
| YCYL.MR_IN_QC.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_RESPIRATOR.CONNECTION_MODE | B | sample_100k | 1 |  |
| YCYL.MR_IN_RESPIRATOR.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_IN_TRACE_LOOK.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_TRANSFUSION.MEDICAL_CLASS | B | sample_100k | 1 |  |
| YCYL.MR_TRANSFUSION.STOPED_FLAG | B | sample_100k | 1 |  |
| YCYL.PATIENTINFO1_.SEX_ | B | sample_100k | 0 |  |
| YCYL.STDREGION_.GRADE_ | B | sample_100k | 5 |  |
| YCYL.T_BA_BASE.SEX | B | sample_100k | 0 |  |
| YCYL.MR_IN_DIAGNOSS_MEDREC.STATUS | — | — | — | pii_suspect_discarded |
| YCYL.NEW_ZD_20.MEDICAL_CLASS | — | — | — | high_cardinality_gt50 |
