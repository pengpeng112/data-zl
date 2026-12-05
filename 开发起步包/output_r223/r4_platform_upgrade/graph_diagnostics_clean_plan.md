> 类别：待办（223-R4 S4.2 图谱诊断全量明细与处置建议，供 R5 工作台裁决）
# 关系图谱数据诊断与清理建议（2026-12-05 13:12 实测，与 /api/v1/graph/diagnostics 同款口径）

## 总览

| 指标 | 值 | 计划预期 | 判定 |
|---|---|---|---|
| 表 / 正式关系 | 19,347 / 1,413 | — | R1 后基线一致 |
| orphan_references（孤儿端点名） | **67** | 67 | 需治理（成因见下） |
| duplicate_business_keys | **2** | 2 | 需治理 |
| same_endpoint_multi_edges | 21 | 21 | 信息项（合法多边，不算病态） |
| missing_physical_endpoints | **5** | 5 | R1 后已知遗留（=R1 null_rel_after 5） |
| unresolved_endpoints | 5 | — | 同上 5 条（端点无法回填完整物理键） |

层级：formal 1,023 / candidate 333 / unset 28 / sync_mapping 26 / deferred 3。置信度：A 977 / B 396 / C 40。

## 一、67 个孤儿端点（关系引用的表名不在 asset_tables 中）——成因分四类

| 成因 | 数量（约） | 例 | 处置建议 |
|---|---|---|---|
| ① 裸表名（无 schema 前缀） | ~28 | `INPATIENTS`(5)、`MCS_DOC_FORM`(3)、`MCS_EVENT_INFO`、`MCS_PICC_*`、`YDHL.*` 系 | 移动护理关系端点补全为 `LUNA_MCS_SDSEY.<表>`（可脚本批量回填，R5 裁决后执行） |
| ② schema 前缀不一致 | ~24 | `DOCARE.MED_ANESTHESIA_*` 等（平台实际 schema 是 `MEDSURGERY`/`MEDCOMM`） | 映射改写 `DOCARE.` → 实际 owner；或关系端点规范化 |
| ③ 大小写不一致 | ~6 | `jhemr.ba_manbing`(6)、`jhemr.emr_medical_record_info`(3) | 端点统一大写（与平台存储一致） |
| ④ 真缺失/待核实 | 余量 | 见 `graph_diag_raw.json` 全清单 | 逐条核实后补表或驳关系 |

> 说明：诊断口径是端点字符串与 `schema.table` 集合的**精确匹配**（区分大小写），①–③ 属「端点写法不规范」而非「表不存在」，治理收益约 58/67。

## 二、2 组稳定业务键重复（必须治理）

| 业务键 | 关系 id | 样例 |
|---|---|---|
| `2360267796d30d9a9977d94b910bda5c` | 28, 45 | `YDHL.MCS_ASSESS_FORM -> YDHL.INPATIENTS` |
| `e6f90112af3bc80effce45d8f042bbd1` | 426, 439 | `gecris.OrderInfo -> gecris.PatientInfo` |

建议：工作台逐组比对后保留一条、驳回另一条（R5 签批项）。

## 三、5 条缺物理端点（R1 已知遗留，勿在 R4 动）

| id | 关系 | 缺失字段 |
|---|---|---|
| 507 | `HRP.EMR_HOS_PRACTITIONER -> V1.3.EMR_HOS_PRACTITIONER_INFORMATION` | 双侧 system/source |
| 508–511 | `rmcloudlis7.dbo.V_EMR_INSPECTION(_ITEM/_ALLERGY/_IMAGE) -> ODS.V_EMR_INSPECTION_*_TEST` | 目标侧 system/source（测试库视图） |

建议：507 涉 HRP（**严禁触碰**，留人工）；508–511 目标是 ODS 测试视图，建议直接驳回（R5）。

## 四、21 组同端点多边

信息项：同一对表存在多条正式关系（不同键列/不同用途，如 `adverse.adverse_report -> adverse.sys_dict_data` 4 条、`CORE2DB.transfer_api_transhospitaltransact` 3 组）。合法，无需处理；图谱渲染时已按多边展示。

## 附

- 原始明细：`graph_diag_raw.json`（67 孤儿全清单带引用计数、2 重复键、21 多边、5 缺端点逐字段）。
- 脚本：`scripts/r4_s42_graph_diag.py`（容器内只读，先调 `graph.diagnostics(db)` 同款函数再补明细 SQL）。
- 本步骤零写入：未改任何关系/草稿/元数据。
