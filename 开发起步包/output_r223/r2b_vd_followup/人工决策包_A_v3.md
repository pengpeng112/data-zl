> 类别：待办（223 人工决策包 A-v3，取代 `r2_vd_enrichment/人工决策包_A_v2.md`；供工作台签批与业务科确认）
# 223 人工决策包 A-v3（2026-12-05 12:10 平台库实测）

> 写入平台补义的行**全部保持 `status='pending'`**，AI 未点任何 confirmed。请对照本包在工作台批量确认。
> 值域总量 3,328 条（confirmed 62 / pending 3,266 / conflicted 4）；占位含义 **2,169** 条（R2 结束时为 2,350）。

## 一、冲突待裁决（4 条，`conflict_status='conflicted'`，与 v2 相同）

| id | 系统 | 表.列 | 码 | 冲突含义（节选） |
|---|---|---|---|---|
| 11 | HIS | DIAGNOSIS.DIAGNOSIS_TYPE | 1 | 门急诊诊断 |
| 12 | HIS | DIAGNOSIS.DIAGNOSIS_TYPE | 2 | 入院诊断 |
| 13 | HIS | DIAGNOSIS.DIAGNOSIS_TYPE | 3 | 出院诊断 |
| 21 | HIS | CLINIC_MASTER.REGISTTYPE | 6 | 急诊号 |

## 二、已补义、待工作台确认（437 行，均有事实证据）

| 来源 | 行数 | 证据 | 例 |
|---|---|---|---|
| R2 · LIS 列注释枚举 | 3 | 列注释原文 | `req_item_dict.infection_flag` 1→院感项目 |
| R2b · JHEMR 字典表锚定 | 235 | JHEMR 字典表码→名列（经登记表或同名列/同干名列锚定，且该列码集被字典**整列覆盖**、映射唯一） | `mr_class` EMR09.00.01→入院记录、EMR12.00→出院记录；`file_flag` 1→经治审签、2→主治审签、3→主任审签、T→草稿；`diagnosis_type` 3→出院诊断、1→门诊诊断、2→入院初诊；`grading_class_code` A→病案首页、B→入院记录、C→病程记录 |
| R2b · JHEMR 同表码→名 | 52 | 该表自身即小字典（码列与名列同词干） | `jhdr_basic_dict.dict_class` RC012→手术操作部位；`emr_first_page_validate_type.validate_type_code` 0→固定验证、7→正则匹配验证 |
| R2b · JHEMR 自描述码值 | 147 | 码值本身是 ≥2 个汉字的中文字面值，含义=码值 | 已婚、城镇职工基本医疗保险、手术、出院诊断 |

逐行清单：`r2b_vd_followup/in/jhemr_final_applied.csv`（434 行 JHEMR）。**自描述 147 行是计划三层之外的规则，如不认可可按证据 `method='自描述码值补义(L0)'` 整体回退。**

## 三、已回退为占位、需重采或业务确认（253 行，原 r222 导入）

r222 的采集脚本按「码值在任意字典命中」配含义，以下 4 个系统的 253 行含义全部错配，已于本日回退：移动护理 82 / LIS 77 / 手麻 61 / 急诊 33。
逐行原含义见 `audit_r222_dict_backfill_rows.md`，原值存平台审计 3820 `before_data`。
**建议**：修复采集脚本回填逻辑后夜间重采，不必让业务科逐条确认。

## 四、需业务科确认（JHEMR 内无对应字典的数字码）

JHEMR 仍占位 470 行 / 136 列，完整清单 `in/unresolved_final.csv`。下面是值得优先确认的几组（同列里既有数字码又有中文字面值的，数字码大概率与之对应，但**未经确认不写入**）：

| 主题 | 列（占位行数） | 实测码值 |
|---|---|---|
| 切口/伤口等级 | `operation.wound_grade`(7)、`operation.wound_grade_id`(7)、`v_hisshoushu.wound_grade`(10)、`v_hisshoushu1.wound_grade`(7)、`r_operation_doct.wound_grade`(5)、`dbz_ssxx.cutlevelcode`(7)、`dbz_ssxx.cutlevelname`(7) | I、II、III、Ⅰ 与 0–4 混用 |
| 手术级别 | `operation.operating_grade`(5)、`r_operation_doct.operating_grade`(8)、`dbz_ssxx.operationlevelname`(5) | 1级–4级 与 1–4 混用 |
| 手术/操作类型 | `operation.operation_type`(4)、`r_operation_doct.operation_type`(4)、`operation.classify_id`(4)、`dbz_ssxx.operationclassname`(4) | 0–4 |
| 血型 | `v_hisshouye1.blood_type`(9)、`v_HISshouye1.blood_type`(9)、`v_hisshouye.blood_type`(6) | 1–6 与 A/B/O/AB 型并存 |
| 婚姻状况 | `pat_master_index` / `pat_visit` / `r_pat_visit` 的 `marital_status`（各 4） | 3、4、5、9 |
| 病历文书分类 | `jhmr_file_ca_app_index.mr_class`(29)、`jhmr_templet_transfer_log.old_mr_class`(8)、`.new_mr_class`(6)、`jhmr_templet_class.hm_templet_class`(19) | EMR07.00.06 等不在 `jhmr_templet_class` 字典内的码 |
| 病案质控 | `emr_pat_diagnosis_type.pat_diagnosis_type_code`(15)、`jhinpat_mr_grading_items.grading_class_code`(13)、`emr_first_page_qc_index.user_type`(5) | 1–15；A–I；-2、-1、0、1、2 |
| 工作流状态 | `jhsys_workflow_step.out_status_id`(7)、`.in_status_id`(4)、`.out_status_values`(4)、`jhmr_card_menu_config.mr_status`(4) | 1–8 |
| 用户类型 | `jhauth_user_type.user_type_name`(6) | 护士、医生、麻醉护士、手术护士、体外循环师、学生（字面值；列名含 user 被敏感规则跳过，需人工确认非人员信息后可直接确认） |

## 五、需业务科确认（TRANSFUSION，12 列 37 行）

| 列 | 实测码值 |
|---|---|
| `BA_SSXX.SURGERY_LEVEL_CODE` | 1、2、3、4 |
| `Doc_ApplySheet.Status` | 4、3、1、-1、2、41 |
| `Xk_BloodBag.Status` | 7、1、4、6、13、11、3 |
| `Yy_MedRecords.Status` | 9、1、2 |
| `Lis_CrossConfig.Status` | 2、1、0、-1 |
| `Lis_List.Status` | 3、0、1 |
| `Xk_BloodEntry.Status` | 1 |
| `Dict_BloodBreedType.Status` / `Dict_BloodBreed.Status` | 1 / 0、1 |
| `Doc_ApplySheet.Sex`、`Lis_List.Sex`、`Nur_BloodTakeSheet.Sex` | 男、女 |

源库没有这些状态码的字典表，需输血科/厂商给口径。

## 六、仍占位分布（按系统，合计 2,169）

JHEMR 470 · 移动护理 461 · PACS 375 · 手麻 185 · LIS 166 · 急诊 130 · DATA_CENTER 114 · DRG 89 · 病案 69 · 病理 38 · TRANSFUSION 37 · 不良事件 29 · 无纸化 6。

## 七、给后续 AI 的提醒

1. `output_r222/scripts/collect_vd_safe.py` 的字典回填（第 371–380 行）有错配缺陷，**修复前不要用它做导入**。
2. JHEMR 源端有「数据元→值域」登记链（`jhbd_de_index.de_cv_code` → `jhbd_cv_items.cv_value/cv_value_text`，以及 `jhbd_fpaq_field_setting.fpaq_dict_name`），是上表数字码的下一步确定性路径。
3. 对已被其他表「整列覆盖」验证过的同名字典（如 `mr_class` ↔ `jhmr_templet_class`），可按行回填其余表里能对上的码，本批未做。
