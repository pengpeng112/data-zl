> 类别：待办（223-R5 真实外部工单 · CORE2DB 只读授权；可直接转发 DBA）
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

如 DBA 更倾向整库只读，可等价为 `GRANT SELECT ON core2db.* TO 'asset_core2_ro'@'10.10.8.83';`（权限面更大，由 DBA 定）。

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
2. **前置条件**：`collect_vd_safe.py` 的「字典对照回填」存在错配缺陷（见 `执行记录_R2b.md` §4.1），须先改为列名锚定再使用，否则会把错误含义带进库。
