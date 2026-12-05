> 类别：证据（222-T1 人工决策包）

# 值域决策包 A（生成于 2026-11-22，222-T1 只读体检产物）

> 用法：本包只列事实与出处，**勾选后由用户本人在平台界面逐条操作**（生产无批量确认接口，AI 账号无 confirm 权限码）。AI 不执行 confirm。

## 第一部分：4 条冲突（id 11/12/13/21）——三证据并排

| id | 键 | 现有含义（148 口径） | 源码注释（ai_probe） | 活库字典 COMM.DIAGNOSIS_TYPE_DICT（dict_table） | 推荐方案 | 勾选 |
|---|---|---|---|---|---|---|
| 11 | HIS_SOURCE MEDREC.DIAGNOSIS.DIAGNOSIS_TYPE = 1 | 门急诊诊断（病案首页，仅住院患者携带） | 证据653：门诊 | 证据1867：活库字典COMM.DIAGNOSIS_TYPE_DICT: 1=门诊诊断（n=12611） | 保留 148 业务含义，note 补记活库字典原文（字典表为码表权威但业务口径以病案口径为准） | ☐ |
| 12 | HIS_SOURCE MEDREC.DIAGNOSIS.DIAGNOSIS_TYPE = 2 | 入院诊断 | 证据654：入院 | 证据1868：活库字典COMM.DIAGNOSIS_TYPE_DICT: 2=入院初诊（n=3079） | 保留 148 业务含义，note 补记活库字典原文（字典表为码表权威但业务口径以病案口径为准） | ☐ |
| 13 | HIS_SOURCE MEDREC.DIAGNOSIS.DIAGNOSIS_TYPE = 3 | 出院诊断（病种统计默认口径） | 证据655：出院 | 证据1869：活库字典COMM.DIAGNOSIS_TYPE_DICT: 3=出院诊断（n=81947） | 保留 148 业务含义，note 补记活库字典原文（字典表为码表权威但业务口径以病案口径为准） | ☐ |
| 21 | HIS_SOURCE OUTPADM.CLINIC_MASTER.REGISTTYPE = 6 | 急诊号——急诊交叉核对口径（与 VISIT_TYPE='急诊' 互为校验） | 证据523：急诊号 | 活库样本全空，无活库裁决证据 | 活库样本全空：现有含义为源码注释推断，**无活库裁决证据**，建议维持 pending 或由用户按业务口径确认 | ☐ |

> id 11/12/13（DIAGNOSIS_TYPE 1/2/3）：活库字典与 148 含义方向一致（门诊/入院初诊/出院诊断），差异仅在措辞与计数（n=12611/3079/81947）。id 21（OUTPADM.CLINIC_MASTER.REGISTTYPE=6 '急诊号'）：字典证据 33 的 observed_meaning 为空——活库样本全空，无活库裁决证据，须明示。

## 第二部分：已有中文含义的 pending，可勾选转正（30 列以内）

> 判定口径：meaning 非空、不含「待确认/待人工」、非「实测取值（含义待人工/字典确认）」占位、不等于码值本身。全库满足口径共 185 列 / 558 行，本包按 222 计划点名清单收 20 列 / 115 行；其余见 `raw_pending_value_domains.csv` 自行筛查。

### HIS

| 键 | 码数 | 码值 → 含义（全清单见 JSON） | 备注 | 勾选 |
|---|---|---|---|---|
| `EXAM.EXAM_MASTER.EXAM_CLASS` | 17 | B超=检查类别：B超（中文字面值）；CT=检查类别：CT（中文字面值）；X线=检查类别：X线（中文字面值）；一氧化氮=检查类别：一氧化氮（中文字面值）；乳腺钼靶=检查类别：乳腺钼靶（中文字面值）；儿童肺功能=检查类别：儿童肺功能（中文字面值） …共17码 | 检查类别（AGENTS 硬约束：存中文，勿 join 字典码） | ☐ |
| `COMM.OPERATION_DICT.OPERATION_SCALE` | 5 | 一=一级手术（观察值）；一 =带尾随空格的变体（trap：='一' 精确比较会；三=三级手术（观察值）；二=二级手术（观察值）；四=四级手术（观察值） | 手术级别（中文） | ☐ |

### HIS_SOURCE

| 键 | 码数 | 码值 → 含义（全清单见 JSON） | 备注 | 勾选 |
|---|---|---|---|---|
| `FXJCPT.EMR_SHOUYE.LYFS` | 6 | 1=医嘱离院；2=医嘱转院，拟接收医疗机构名称；3=医嘱转社区卫生服务机构；4=非医嘱离院；5=死亡；9=其他 | 病案首页离院方式（148 同键域，HIS_SOURCE 侧） | ☐ |
| `FXJCPT.EMR_SHOUYE.RYLX` | 4 | 1=门诊入院；2=急诊入院；3=其他医疗机构转入；9=其他 | 入院类型 | ☐ |
| `FXJCPT.EMR_SHOUYE.YLFFFS` | 9 | 01=城镇职工基本医疗保险；02=城乡居民基本医疗保险；03=新型农村合作医疗；04=贫困救助；05=商业医疗保险；06=全公费 …共9码 | 医疗费用支付方式（医保结算） | ☐ |
| `FXJCPT.EMR_SHOUYE.HYZK` | 5 | 1=未婚；2=已婚；3=丧偶；4=离婚；9=其他 | 婚姻状况 | ☐ |
| `FXJCPT.EMR_SHOUYE.XB` | 3 | 1=男；2=女；9=未说明的性别 | 性别 | ☐ |
| `FXJCPT.EMR_SHOUYE.CYFS` | 3 | 1=常规；2=自动；3=转院 | 产次/出院方式待核（病案首页列） | ☐ |
| `FXJCPT.EMR_SHOUYE.RYQK` | 4 | 1=危重；2=急诊；3=一般；9=其他 | 入院情况 | ☐ |
| `ORDADM.ORDERS.ORDER_STATUS` | 8 | 1=新开；2=执行；3=停止；4=作废；5=医生保存；6=医生提交 …共8码 | 医嘱状态 | ☐ |
| `ORDADM.ORDERS.LIMIT_CLASS` | 3 | 1=非限制级；2=限制级；3=特殊级 | 医嘱限用类别 | ☐ |
| `EXAM.EXAM_APPOINTS.SETTLE_TYPE` | 9 | 01=自费；02=市)普通医保；03=市)门诊统筹；04=市)门诊慢性病；05=市)门诊工伤；06=省)普通医保 …共9码 | 结算类型 | ☐ |
| `HISUSER.PLATE_EMR_PDF.PDFFL` | 4 | 0=临时；1=长期；2=会诊；3=特抗药会诊 | PDF 板式分类（临时/长期） | ☐ |
| `ORDADM.CONSULTATION_DOCTOR_RECORD.TYPE` | 4 | 1=医生发起；2=医疗部审核；3=确定会诊医生；4=转诊 | 会诊记录环节类型 | ☐ |
| `OUTPADM.CLINIC_MASTER.REGISTTYPE` | 4 | 1=普通、便民、义诊号、优抚、核酸检测；4=专家号副、专家副；5=知名、专家主；7=留观' | 挂号类型（id21 冲突同列其余码） | ☐ |
| `MEDREC.PAT_VISIT.NURS_STAS` | 2 | 0=否；1=是 | 护理等级 | ☐ |
| `MEDREC.PAT_VISIT.PRG_STAS` | 2 | 0=否；1=是 | 妊娠状态 | ☐ |

### JHEMR_VASTBASE

| 键 | 码数 | 码值 → 含义（全清单见 JSON） | 备注 | 勾选 |
|---|---|---|---|---|
| `jhemr.jhmr_sign_type_dict.sign_type_code` | 17 | 0=手写板签字；0|7=多种设备同时使用；1=患者关系；10=撤消；11=患方意见选择；12=与患者信息设备关联弹窗 …共17码 | 电子签名类型字典 | ☐ |

### LIS_SOURCE

| 键 | 码数 | 码值 → 含义（全清单见 JSON） | 备注 | 勾选 |
|---|---|---|---|---|
| `dbo.CDR_INSPECTION_REPORT.VISIT_TYPE_CODE` | 2 | 01=门诊；02=住院 | 就诊类型（LIS_CACHE 同 schema dbo 需限定 source_code） | ☐ |

### MANDALA_EMR

| 键 | 码数 | 码值 → 含义（全清单见 JSON） | 备注 | 勾选 |
|---|---|---|---|---|
| `EMR.HIS_ZYBASY.RYTJDM` | 4 | 1=门诊；2=急诊；3=转院；9=其他 | 入院途径代码 | ☐ |

> 勾选即代表确认该批码值含义可转 `confirmed`；请在平台值域治理页逐条执行（或按 id 清单在 `值域决策包_A.json` 中 grep）。

## 第三部分：有码无义，需补含义（**不能勾选转正**）

| 键 | pending 行 | 去重码数 | 码值样例 | 最大观测样本 | 文档出处 | 状态 |
|---|---|---|---|---|---|---|
| `MEDSURGERY.MED_OPERATION_MASTER.OPER_STATUS`（DOCARE） | 8 | 8 | -80、0、15、35、40、55、60、61 | 15517 | 148 §SM.MED_OPERATION_MASTER.OPER_STATUS 提供阈值口径（-80=取消/作废须排除；>=35=完成台数统计），逐码含义待补 | 部分可注（阈值口径） |
| `MEDSURGERY.MED_OPERATION_MASTER.EMERGENCY_INDICATOR`（DOCARE） | 2 | 2 | 0、1 | 17172 | 本仓 148/219/221/资产包 未检索到逐码含义出处 | 待补含义 |
| `jhemr.jhmr_file_index.mr_class`（JHEMR_VASTBASE） | 31 | 31 | EMR05.01.01、EMR05.01.02、EMR05.01.04、EMR06.02.04、EMR07.00.01、EMR07.00.02、EMR07.00.03、EMR07.00.04、EMR07.00.05、EMR07.00.06、 | 436339 | 本仓 148/219/221/资产包 未检索到逐码含义出处 | 待补含义 |
| `jhemr.jhmr_file_index.file_flag`（JHEMR_VASTBASE） | 5 | 5 | 0、1、2、3、T | 1020466 | 本仓 148/219/221/资产包 未检索到逐码含义出处 | 待补含义 |
| `OUTPADM.CLINIC_MASTER.CLINIC_TYPE`（HIS_SOURCE） | 24 | 24 | 专家主中、专家主二、专家副中、专家副二、专家副药、专家号主、专家号副、义诊号、优抚、便民、免费号、急诊号 | 24 | 本仓 148/219/221/资产包 未检索到逐码含义出处 | 待补含义 |
| `INPBILL.INP_BILL_DETAIL.CLASS_ON_MR`（HIS_SOURCE） | 23 | 23 | D、G、K、L、O、X、中成、中草、其他、化验、卫材、床位 | 200000 | 本仓 148/219/221/资产包 未检索到逐码含义出处 | 待补含义 |
| `AnyImage.grid.BHosCheckUS.PatSource`（ULTRASOUND_ENDOSCOPY） | 3 | 3 | 住院、体检、门诊 | 50947 | 本仓 148/219/221/资产包 未检索到逐码含义出处 | 待补含义 |
| `AnyImage.grid.BHosCheckUS.Printed`（ULTRASOUND_ENDOSCOPY） | 2 | 2 | F、T | 85354 | 本仓 148/219/221/资产包 未检索到逐码含义出处 | 待补含义 |

> 红线：第三部分含义**不得猜测**；从 148/219/221/`数据资产_新HIS逆向资产包/` 检索到出处才可填写并注明出处。ULTRASOUND_ENDOSCOPY（DBO.BHosCheckUS）、JHEMR mr_class/file_flag、OUTPADM.CLINIC_TYPE、INPBILL.CLASS_ON_MR、DOCARE 两列在上述文档中均无逐码枚举 → 一律待补含义（活源采集 T3/T4 或厂商字典工单解决）。

