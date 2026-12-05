# T3 采集摘要：TRANSFUSION_NEW（2026-12-05T04:00:55）

- 成功列 **22**；跳过 2（高基数/PII 作废/预算）；错误 0
- 预算：查询 28/80，源端耗时 0s/60s
- 熔断：未触发；断点续跑：`--resume`（state: t3_TRANSFUSION_NEW.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| XH_BIS_4.0.dbo.Dict_BloodBreedDetails.Status | A | full_group_by | 1 | 字典表 |
| XH_BIS_4.0.dbo.Dict_BloodBreedType.Status | A | full_group_by | 1 | 字典表 |
| XH_BIS_4.0.dbo.Dict_BloodBreed.Status | A | full_group_by | 2 | 字典表 |
| XH_BIS_4.0.dbo.BA_SSXX.SURGERY_LEVEL_CODE | A | full_group_by | 4 |  |
| XH_BIS_4.0.dbo.Bld_Donation.Status | A | full_group_by | 1 |  |
| XH_BIS_4.0.dbo.Dict_DiagInfo.Status | A | full_group_by | 1 | 字典表 |
| XH_BIS_4.0.dbo.Doc_ApplyItems.Status | A | full_group_by | 1 |  |
| XH_BIS_4.0.dbo.Doc_ApplySheet.Sex | A | full_group_by | 2 |  |
| XH_BIS_4.0.dbo.Doc_ApplySheet.Status | A | full_group_by | 6 |  |
| XH_BIS_4.0.dbo.Lis_CrossConfig.Status | A | full_group_by | 4 |  |
| XH_BIS_4.0.dbo.Lis_List.Sex | A | full_group_by | 3 |  |
| XH_BIS_4.0.dbo.Lis_List.Status | A | full_group_by | 3 |  |
| XH_BIS_4.0.dbo.Nur_BloodTakeSheet.Sex | A | full_group_by | 2 |  |
| XH_BIS_4.0.dbo.Nur_BloodTakeSheet.Status | A | full_group_by | 1 |  |
| XH_BIS_4.0.dbo.Nur_BloodTakeSheet.Type | A | full_group_by | 1 |  |
| XH_BIS_4.0.dbo.QC_Record_Main.Status | A | full_group_by | 1 |  |
| XH_BIS_4.0.dbo.Xk_BloodBag.Status | A | full_group_by | 7 |  |
| XH_BIS_4.0.dbo.Xk_BloodEntry.Status | A | full_group_by | 2 |  |
| XH_BIS_4.0.dbo.Yy_ChargeDetails.Status | A | full_group_by | 1 |  |
| XH_BIS_4.0.dbo.Yy_MedRecords.Status | A | full_group_by | 3 |  |
| XH_BIS_4.0.dbo.charge_item.charge_type | A | full_group_by | 1 |  |
| XH_BIS_4.0.dbo.charge_item.state_flag | A | full_group_by | 1 |  |
| XH_BIS_4.0.dbo.Lis_ResultRef.Type | — | — | — | pii_suspect_discarded |
| XH_BIS_4.0.dbo.Yy_MedRecords.Sex | — | — | — | pii_suspect_discarded |
