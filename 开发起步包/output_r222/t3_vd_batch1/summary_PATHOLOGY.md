# T3 采集摘要：PATHOLOGY（2026-11-22T14:02:45）

- 成功列 **35**；跳过 20（高基数/PII 作废/预算）；错误 0
- 预算：查询 55/150，源端耗时 3s/180s
- 熔断：未触发；断点续跑：`--resume`（state: t3_PATHOLOGY.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| PITAYA.DBO.Configure_ToorBar.Status | A | full_group_by | 2 |  |
| PITAYA.DBO.DetectionResult.Result | A | full_group_by | 11 |  |
| PITAYA.DBO.EMRPACS.AUDIT_STATUS | A | full_group_by | 2 |  |
| PITAYA.DBO.EMRPACS.CONSCIOUS_STATE | A | full_group_by | 1 |  |
| PITAYA.DBO.EMRPACS.DANGER_FLAG | A | full_group_by | 2 |  |
| PITAYA.DBO.EMRPACS.FLAG | A | full_group_by | 6 |  |
| PITAYA.DBO.Pitaya_DBType.Category | A | full_group_by | 4 |  |
| PITAYA.DBO.Pitaya_DBType_copy.Category | A | full_group_by | 3 |  |
| PITAYA.DBO.ProcessDataFromHis.EXAM_CLASS | A | full_group_by | 1 |  |
| PITAYA.DBO.ProcessDataFromHis.EXAM_MODE | A | full_group_by | 1 |  |
| PITAYA.DBO.ProcessDataFromHis.EXAM_SUB_CLASS | A | full_group_by | 1 |  |
| PITAYA.DBO.ProcessDataFromHis.LAB_RESULT | A | full_group_by | 1 |  |
| PITAYA.DBO.ProcessDataFromHis.PHYS_SIGN | A | full_group_by | 1 |  |
| PITAYA.DBO.ProcessDataFromHis.SIGN | A | full_group_by | 1 |  |
| PITAYA.DBO.ProcessDataFromHis.SUB_DOCTOR_SIGN | A | full_group_by | 1 |  |
| PITAYA.DBO.ProcessDataFromHis.Status | A | full_group_by | 2 |  |
| PITAYA.DBO.Users.Sex | A | full_group_by | 2 |  |
| QPIS.DBO.chargedetail.type | A | full_group_by | 1 |  |
| QPIS.DBO.cmipsmain_bz.flag | A | full_group_by | 2 |  |
| PITAYA.DBO.Pitaya.EXAM_CLASS | B | sample_100k | 1 |  |
| PITAYA.DBO.Pitaya.EXAM_MODE | B | sample_100k | 1 |  |
| PITAYA.DBO.Pitaya.EXAM_SUB_CLASS | B | sample_100k | 1 |  |
| PITAYA.DBO.Pitaya.LAB_RESULT | B | sample_100k | 1 |  |
| PITAYA.DBO.Pitaya.PHYS_SIGN | B | sample_100k | 1 |  |
| PITAYA.DBO.Pitaya.SIGN | B | sample_100k | 1 |  |
| PITAYA.DBO.Pitaya.SUB_DOCTOR_SIGN | B | sample_100k | 1 |  |
| PITAYA.DBO.Pitaya.Status | B | sample_100k | 5 |  |
| PITAYA.DBO.PitayaHistory.EXAM_CLASS | B | sample_100k | 1 |  |
| PITAYA.DBO.PitayaHistory.EXAM_MODE | B | sample_100k | 1 |  |
| PITAYA.DBO.PitayaHistory.EXAM_SUB_CLASS | B | sample_100k | 1 |  |
| PITAYA.DBO.PitayaHistory.LAB_RESULT | B | sample_100k | 2 |  |
| PITAYA.DBO.PitayaHistory.PHYS_SIGN | B | sample_100k | 1 |  |
| PITAYA.DBO.PitayaHistory.SIGN | B | sample_100k | 1 |  |
| PITAYA.DBO.PitayaHistory.SUB_DOCTOR_SIGN | B | sample_100k | 2 |  |
| PITAYA.DBO.PitayaHistory.Status | B | sample_100k | 7 |  |
| PITAYA.DBO.DataExchangeTableMappings.Category | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.DataExchangeTableMappings_copy.Category | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.DxDbConfigs.Category | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.DxDbConfigs_0830.Category | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.DxDbConfigs_copy.Category | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.EMRPACS.EXAM_RESULT | — | — | — | high_cardinality_gt50 |
| PITAYA.DBO.EMRPACS.FEE_TYPE | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.EMRPACS.MARRIAGE_STATUS | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.EMRPACS.REPORT_TYPE | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.Pitaya_CytologyReport.HPV11Result | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.Pitaya_CytologyReport.HPV16Result | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.Pitaya_CytologyReport.HPV18Result | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.Pitaya_CytologyReport.HPV26Result | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.Pitaya_CytologyReport.HPV31Result | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.Pitaya_CytologyReport.HPV33Result | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.Pitaya_CytologyReport.HPV35Result | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.Pitaya_CytologyReport.HPV39Result | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.RolePermissions.Type | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.SystemParameters.Category | — | — | — | pii_suspect_discarded |
| PITAYA.DBO.SystemParameters-old.Category | — | — | — | pii_suspect_discarded |
