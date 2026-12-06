> 类别：待办（223-R5 真实外部工单 · CORE2DB 只读授权；可直接转发 DBA）
> **2026-12-06 更新（224 B3-S3.4）**：① 删除原"整库授权等价"表述——只接受下方 **31 张表逐表最小 SELECT**；② 增补 **SDDW_PROD 凭据核实结论**（见"224 增补"节）；③ 平台侧前置条件已解除（`collect_vd_safe.py` 锚定缺陷已于 224 B2 修复，离线回归 16/16 PASS）。

# CORE2DB 值域采集只读授权工单（2026-12-05）

## 需要谁做

CORE2DB（互联网医院/门诊接口库）MySQL 的 DBA 或库管理员。平台侧无法自行解决，需在数据库端授权。

## 现象（平台实测）

| 项 | 值 |
|---|---|
| 目标库 | MySQL `10.10.8.135:3306`，库/模式 `core2db` |
| 使用账号 | `asset_core2_ro`，来源主机 `10.10.8.83`（数据资产平台容器出口） |
| 平台连通性测试 | `connected`（能登录） |
| 表级读取 | 候选 **31 张表的 SELECT 全部被拒**：MySQL `1142 SELECT command denied`（2026-12-05 R2 实测 45 列/31 表） |
| 结论 | 账号可连库但没有任何一张业务表的 SELECT 权限 |

## 请执行（最小权限：仅下列 31 张表、仅 SELECT）

```sql
GRANT SELECT ON core2db.auth_api_userprofile TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_chinafirstoutrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_chinarepeatedoutrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_consultationrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_emergencyfirstoutrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_emergencyrepeatedoutrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_firstoutlockrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_firstoutrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_firstoutrecord_2025 TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_firstoutrecord_copy1 TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_groupdata TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_observerecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_outpatientsurgeryrecordone TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_repeatedoutlockrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_repeatedoutrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_repeatedoutrecord_copy1 TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.clinic_api_visualrecord TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.data_api_creditlog TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.data_api_hospitalpatient TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.data_api_medicalresourceslist TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.data_api_patient TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.data_api_patientsubject TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.data_api_practitionersubjectpermission TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.data_api_transsubject TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.django_apscheduler_djangojobexecution TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.medical_api_medicallockcontrol TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.medical_api_medicalrecords TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.medical_api_medicalrecords_2025 TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.medical_api_outpatientreportstatistics TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.medical_api_outpatientreportstatistics_copy1 TO 'asset_core2_ro'@'10.10.8.83';
GRANT SELECT ON core2db.medical_tem_filesystem TO 'asset_core2_ro'@'10.10.8.83';
```

**2026-12-06 修订（224 B3-S3.4）**：仅接受上方 31 张表的逐表 `GRANT SELECT`；**不再提供"整库 `core2db.*`"等价选项**（最小权限原则，权限面以本清单为上限）。如个别表在 DBA 侧不存在或更名，请回填实际表名清单，平台侧据实收敛授权列表。

## 224 增补：SDDW_PROD 凭据核实结论（2026-12-06 平台实测）

| 数据源条目 | 目标 | `credential_ref` 实查 | 结论 |
|---|---|---|---|
| SDDW_PROD（10.10.10.151:1521/orcl） | Oracle | **NULL（未指向任何凭据文件）** | 平台配置缺指向，采集器凭据解析为空 |
| SDDW_PROD（10.10.10.152:1521/orcl） | Oracle | `file:///etc/data-asset/credentials/sddw_oracle_10_10_10_152.readonly`（文件在库） | 已具备受控凭据 |

- 判定：**不是源端缺账号**——152 节点只读账号凭据文件已存在且受控挂载；**是 151 条目的平台配置未指向凭据**（151/152 疑似 SDDW 双节点，应同账号同口令，未经源端确认前不得代推）。
- 责任人：平台管理员（配置层）确认 151 是否复用 152 凭据——若复用，将 151 条目 `credential_ref` 指向同一 `sddw_oracle_10_10_10_152.readonly`（或复制为 151 专属文件）；若 151 为独立实例，则按同流程向 DBA 申请 151 侧只读账号并落 `/etc/data-asset/credentials/`。
- 影响范围：仅 `SDDW_PROD` 系统的值域采集/表结构同步；不触碰其余系统。
- 完成判据：`asset_data_sources` 中 151 条目 `credential_ref` 非空且对应凭据文件存在；平台受控连接器对 151 只读连通性测试 `connected`；全程不打印凭据内容。

## 为什么要读这些表

只取下列「状态/类型」列的取值分布，用于平台值域登记；不导出业务明细。

| 表 | 规模档 | 行数（平台台账） | 只读的列 |
|---|---|---|---|
| `core2db.auth_api_userprofile` | A | 845 | `level`, `login_type` |
| `core2db.clinic_api_chinafirstoutrecord` | A | 7,654 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_chinarepeatedoutrecord` | A | 15,099 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_consultationrecord` | A | 2,182 | `consultation_type` |
| `core2db.clinic_api_emergencyfirstoutrecord` | A | 53,350 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_emergencyrepeatedoutrecord` | A | 1,771 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_firstoutlockrecord` | A | 7,408 | `sync_status` |
| `core2db.clinic_api_firstoutrecord` | B | 1,090,890 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_firstoutrecord_2025` | B | 323,725 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_firstoutrecord_copy1` | B | 659,862 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_groupdata` | A | 115 | `type` |
| `core2db.clinic_api_observerecord` | A | 3,216 | `government_sync_status` |
| `core2db.clinic_api_outpatientsurgeryrecordone` | A | 2,081 | `iud_place_type`, `iud_removed_type` |
| `core2db.clinic_api_repeatedoutlockrecord` | A | 29,780 | `sync_status` |
| `core2db.clinic_api_repeatedoutrecord` | B | 458,087 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_repeatedoutrecord_copy1` | B | 241,501 | `government_sync_status`, `sync_status` |
| `core2db.clinic_api_visualrecord` | A | 192 | `government_sync_status` |
| `core2db.data_api_creditlog` | A | 8,828 | `credit_type` |
| `core2db.data_api_hospitalpatient` | B | 1,323,439 | `cure_status`, `trans_status` |
| `core2db.data_api_medicalresourceslist` | B | 1,323,337 | `status` |
| `core2db.data_api_patient` | B | 613,250 | `id_type` |
| `core2db.data_api_patientsubject` | B | 955,309 | `patient_type` |
| `core2db.data_api_practitionersubjectpermission` | A | 3,570 | `type` |
| `core2db.data_api_transsubject` | A | 379 | `type` |
| `core2db.django_apscheduler_djangojobexecution` | B | 676,656 | `status` |
| `core2db.medical_api_medicallockcontrol` | A | 48 | `medical_class` |
| `core2db.medical_api_medicalrecords` | B | 1,554,504 | `discharge_status`, `signature_type` |
| `core2db.medical_api_medicalrecords_2025` | B | 640,000 | `discharge_status`, `signature_type` |
| `core2db.medical_api_outpatientreportstatistics` | B | 614,980 | `noon_category` |
| `core2db.medical_api_outpatientreportstatistics_copy1` | B | 611,440 | `noon_category` |
| `core2db.medical_tem_filesystem` | A | 1,020 | `file_type` |

A 档（<20 万行）全表分组、B 档只取前 10 万行采样；每列一条 `SELECT 列, COUNT(*) … GROUP BY`，共约 45 条。`data_api_patient`、`data_api_hospitalpatient` 等表含患者信息，采集器只读上表列出的码列，并带身份证/手机号/姓名值拦截。

## 授权后平台侧动作（无需 DBA 参与）

1. 夜间窗口用 `collect_vd_safe.py --source CORE2DB` 采集 → dry-run 预览 → `import_vd_safe.py` 入库 pending。
2. **前置条件已解除（2026-12-06）**：原「字典对照回填」错配缺陷已在 224 B2 根治——`collect_vd_safe.py` 改为 `--dict-map` 显式锚定（无锚定一律不写含义）、失败查询计入预算、先落盘再标 done；`import_vd_safe.py` 新增无锚定拒绝硬防线与 `--backfill-placeholder` 占位补义；离线回归 16/16 PASS（`output_r224/scripts/b2_offline_regression.py`）。
