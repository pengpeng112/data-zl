> 类别：待办（223-R2 人工决策包 A-v2，**已于 2026-12-05 被 `../r2b_vd_followup/人工决策包_A_v3.md` 取代**，仅作历史留存）
> ⚠️ 本版已过时：占位 2,350 现为 2,169；JHEMR 904 条占位已降至 470；§2.2 所述 9 行错配之外另有 253 行同类错配已回退。请勿按本版签批。

# 223-R2 人工决策包 A-v2（2026-12-05）

> 生成依据：批次 R2（§2）实测产出。所有「已补义」行均为**事实证据**（列注释原文/CDA 字典/小字典表），status 保持 `pending`，**严禁 AI 代点 confirmed**——请在工作台逐条人工确认。
> 值域总量现状：3,328 条（confirmed 62 / pending 3,266 / conflicted 4）；占位含义 2,350 条。

## 一、冲突待裁决（4 条，conflict_status='conflicted'，工作台裁决入口）

| id | 系统 | 表.列 | 码 | 冲突含义（节选） |
|---|---|---|---|---|
| 11 | HIS | DIAGNOSIS.DIAGNOSIS_TYPE | 1 | 门急诊诊断（病案首页，仅住院患者携带） |
| 12 | HIS | DIAGNOSIS.DIAGNOSIS_TYPE | 2 | 入院诊断 |
| 13 | HIS | DIAGNOSIS.DIAGNOSIS_TYPE | 3 | 出院诊断（病种统计默认口径） |
| 21 | HIS | CLINIC_MASTER.REGISTTYPE | 6 | 急诊号——急诊交叉核对口径（与 VISIT_TYPE='急诊' 互为校验） |

## 二、已补义待确认（本批新增 3 + 28，均有事实证据）

### 2.1 L1 列注释枚举（3 条，LIS_SOURCE，2026-12-05 已写入）

| id | 表.列 | 码 | 新含义 | 证据 |
|---|---|---|---|---|
| 3193 | req_item_dict.infection_flag | 1 | 院感项目 | 列注释原文「院感项目 1=院感项目」 |
| 3199 | plan_dict.emer_flag | 0 | 常规 | 列注释「急诊标志 1＝急诊，0＝常规 A＝所有」 |
| 3201 | plan_dict.valid_flag | 1 | 有效 | 列注释「有效 1＝有效，0无效」 |

### 2.2 TRANSFUSION_NEW 采集入库 37 行（28 占位 + 9 已回退）

- 采集自 `XH_BIS_4.0.dbo` 小字典表（Dict_BloodBreedDetails 等，full_group_by 法）；其中 9 行含义来自**血型字典**被错配到手术等级/状态列（跨字典污染），**已于本批复核回退为占位**并删除对应证据（审计 `r2_revert_to_placeholder`，2026-12-05）。
- 请工作台人工复核：`BA_SSXX.SURGERY_LEVEL_CODE`、`Doc_ApplySheet.Status`、`Lis_CrossConfig.Status`、`Lis_List.Status`、`Xk_BloodBag.Status`、`Xk_BloodEntry.Status`、`Yy_MedRecords.Status` 等列的真实枚举含义（源库字典缺失，需业务确认）。

## 三、高价值带字典待确认（48 条，L3 歧义跳过——多字典表名称冲突，禁 AI 择一）

全部在 MOBILE_NURSING（L3 共查 40 张小字典表、19 张构成唯一映射）：

| 列 | 占位行数 | 歧义描述 |
|---|---|---|
| MCS_BATCH_FORM_ITEM.VITALSIGN_TYPE | 36 | 同码在 17 种体征/护理字典中名称冲突（体温/体重/入量/出量/呼吸/大便/尿量/心率/母乳/牛乳/疼痛评分/粪便/脉搏/脐带/血压/身高/黄疸） |
| （其余 TYPE_CODE 等列） | 12 | 同码多字典名称不一致 |

## 四、仍占位列（2,341 条，证据不足留待后续批次/工作台）

| 系统 | 占位行数 | 说明 |
|---|---|---|
| JHEMR_VASTBASE | 904 | 原生业务表（非 V_EMR 视图），无 CDA 确定性映射路径 |
| MOBILE_NURSING | 379 | 48 条歧义见 §三 |
| PACS_SOURCE | 375 | L3 字典表为 HL7 OID 注册表（xds_code_value=OID），与本批枚举码不匹配 |
| DOCARE | 124 | 小字典表多用中文表名/拼音列名，(code,name) 检测未命中 |
| DATA_CENTER | 114 | ESB 中间表，无映射依据 |
| EMERGENCY_CLINIC | 97 | 未在本批 L3 清单（无 <5000 行 dict 表） |
| DRG | 89 | 同上 |
| LIS_SOURCE | 89 | 剩余 89 条注释无显式枚举 |
| MEDICAL_RECORD_MGMT | 69 | 40 次查询候选表均无 (code,name) 结构 |
| PATHOLOGY | 38 | 未在本批 L3 清单 |
| ADVERSE_EVENT_NEW | 29 | 同上 |
| TRANSFUSION_NEW | 37 | 见 §2.2 |
| PAPERLESS_CDMS | 6 | — |

## 五、本批脚本缺陷与修复记录（供复核）

1. `top_n_q` MySQL 分支运算符优先级错误（`.replace` 绑定到元组）→ PACS 64 次查询全失败；已修复重跑（PACS 实测 4 张 dict 表均为 OID 注册表，非枚举字典，合法 0 候选）。
2. TRANSFUSION_NEW 导入的 9 行跨字典污染含义 → 已回退（见 §2.2）。
3. L3「整键覆盖 + 唯一映射」确定性条件较严，命中 0 属设计保守性，非故障。
