# R1 覆盖矩阵与差量发现（日相静态对照，未连源库）

> run_id=r205-20260926；生成 2026-09-26T09:01:28+08:00；对照基线=r188-20260913 systems_inventory（S10 apply 前）
> 口径：platform_tables/columns 均按 asset_tables 行数与 asset_columns 行数（明细真实口径）；
> cc_sum=asset_tables.column_count 求和（表级计数口径），两者漂移单列。

## 1. 平台侧自 188 冻结（2026-09-13）以来的净变化

| 系统 | Δtables | Δcolumns | 解释 |
|---|---|---|---|
| ADVERSE_EVENT | +623 | +6174 | 188 S10 B类入库 |
| EMERGENCY_CLINIC | +198 | +1707 | 188 S10（219-17 MEDCOMM-4 示例schema） |
| HEARING_TEST | +155 | +2024 | 188 S10 |
| HEMODIALYSIS | +183 | +2047 | 188 S10 |
| INFECTION_SURVEILLANCE | +750 | +53 | 188 S10（PARTIAL：NIS5/NIS6 列未采，仅 53 列） |
| INTERCONNECT_PROV | +1932 | +24872 | 188 S10 |
| MEDICAL_RECORD_MGMT | +1304 | +23154 | 188 S10 |
| OUTPATIENT_APPT | +94 | +1829 | 188 S10 |
| QUEUE | +62 | +750 | 188 S10（canary） |
| RESEARCH_MYSQL | +276 | +5687 | 188 S10 |
| SDDW_PROD | +340 | +5126 | 188 S10（152 活节点） |

其余 A 类系统 tables/columns 明细行数与 188 基线一致（DATA_CENTER/MANDALA_EMR 等 +0）。

## 2. 表级计数与列明细漂移（平台一致性信号）

| 系统 | tables | cc_sum | col_rows | drift |
|---|---|---|---|---|
| ADVERSE_EVENT | 623 | 0 | 6174 | +6174 |
| CORE2DB | 568 | 0 | 8066 | +8066 |
| DOCARE | 646 | 0 | 4627 | +4627 |
| DRG | 161 | 4270 | 4341 | +71 |
| ECG | 65 | 0 | 1119 | +1119 |
| EMERGENCY_CLINIC | 198 | 0 | 1707 | +1707 |
| HEARING_TEST | 155 | 0 | 2024 | +2024 |
| HEMODIALYSIS | 183 | 0 | 2047 | +2047 |
| HIS | 1241 | 19942 | 14024 | -5918 |
| HRP | 67 | 0 | 748 | +748 |
| INFECTION_SURVEILLANCE | 750 | 0 | 53 | +53 |
| INTERCONNECT_PROV | 1932 | 0 | 24872 | +24872 |
| JHEMR_VASTBASE | 1421 | 24831 | 11928 | -12903 |
| LIS_SOURCE | 1254 | 0 | 9031 | +9031 |
| MEDICAL_RECORD_MGMT | 1304 | 0 | 23154 | +23154 |
| MOBILE_NURSING | 567 | 0 | 7619 | +7619 |
| OA | 1685 | 0 | 29956 | +29956 |
| OCCUPATIONAL_DISEASE | 291 | 0 | 3205 | +3205 |
| OUTPATIENT_APPT | 94 | 0 | 1829 | +1829 |
| PACS_SOURCE | 536 | 0 | 4027 | +4027 |
| PAPERLESS_CDMS | 349 | 0 | 3097 | +3097 |
| PATHOLOGY | 294 | 0 | 5166 | +5166 |
| PHYSICAL_EXAM | 578 | 0 | 7584 | +7584 |
| QUEUE | 62 | 0 | 750 | +750 |
| RESEARCH_MYSQL | 276 | 0 | 5687 | +5687 |
| SDDW_PROD | 340 | 0 | 5126 | +5126 |
| ULTRASOUND_ENDOSCOPY | 825 | 0 | 7846 | +7846 |

三种模式：
- **cc_sum=0 且 col_rows>0（22 系统）**：历史入库器不维护 column_count 字段，明细可用，记平台数据质量小项，不阻塞。
- **JHEMR_VASTBASE：col_rows 比 cc_sum 少 12903**：疑似 189/191 扩窗只更新表级计数（或其视图列计入 column_count）而列明细未同步重灌。**R4 夜窗复采优先级升高（W2）**，以源端实际结构核对哪侧为真相；核对前平台 JHEMR 列明细不可当作全量。
- **HIS：col_rows 比 cc_sum 少 5918**：同上待源端核对（W1 波次顺带抽核）。
- DRG +71：小幅漂移，随 R4 复采核对。

## 3. 源端身份与新增

- 新源 **LIS_CACHE（lis_cache_10_10_10_70，Cache 引擎，10.10.10.70:1972/LIS3，jdbc，credential 已配置）**：188 后新增登记，平台 0 表。R3 需 Cache 能力试点（190 受控通道），不可用时 BLOCKED_CAPABILITY。
- credential_ref 缺口从 188 时的 11 个 B 源收窄到 1（sddw_oracle_10_10_10_151，RAC 备节点，本轮不自动补登记）。
- 受阻池维持：气管镜 BLOCKED_NETWORK、输血 XH_BIS/HyAppFrame 待熙恒 DBA、院感列补采待 DBA 确认。

## 4. R4 差量复采优先级（供夜窗排队）

1. **W2-JHEMR**：列明细 vs 表级计数 12,903 缺口核实（高价值）。
2. **W1-HIS**：5,918 缺口抽核 + FXHIS/HISUSER 等 schema 新鲜度。
3. **W6-LIS_CACHE**：Cache 引擎能力试点（新源首次探查）。
4. 其余 B 类按 188 快照 vs 平台现值对照，结构变化（新增/删除对象）在采集后输出 diff.json。
5. A 类以 freshness 抽核为主（last_collect_at 超 90 天的优先：DOCARE/HRP/JHEMR 7 月时点）。
