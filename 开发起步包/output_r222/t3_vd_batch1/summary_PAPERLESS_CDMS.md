# T3 采集摘要：PAPERLESS_CDMS（2026-11-22T14:02:59）

- 成功列 **7**；跳过 0（高基数/PII 作废/预算）；错误 0
- 预算：查询 7/150，源端耗时 1s/180s
- 熔断：未触发；断点续跑：`--resume`（state: t3_PAPERLESS_CDMS.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| CDMS.AC_JobConfig.Status | A | full_group_by | 1 |  |
| CDMS.AbpUserLoginAttempts.Result | A | full_group_by | 2 |  |
| CDMS.T_MCP_CER_LIST.FC_TYPE | A | full_group_by | 1 |  |
| CDMS.T_MCP_EAA_DETAIL.FCERT_TYPE | A | full_group_by | 1 |  |
| CDMS.T_MCP_EAA_DETAIL.FMCERT_TYPE | A | full_group_by | 1 |  |
| CDMS.T_MCP_EAA_DETAIL.FM_TYPE | A | full_group_by | 1 |  |
| CDMS.T_MSS_CONTROLDISCUSSFROM.TYPE | A | full_group_by | 2 |  |
