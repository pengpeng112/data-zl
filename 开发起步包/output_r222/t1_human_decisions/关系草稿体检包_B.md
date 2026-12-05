> 类别：证据（222-T1 人工决策包）

# 关系草稿体检包 B（生成于 2026-11-22，222-T1 只读体检产物）

> 903 条 draft 统一归一化后分桶：**C_DUP_FORMAL 1 / C_DUP_DRAFT 5 / C_MISSING_META 68 / C_COLUMN_MISMATCH 6 / A_RECOMMEND_APPROVE 12 / B_MANUAL_REVIEW 811 / NORMALIZE_FAILED 0**。逐条明细见 `关系草稿分桶_B.csv`；批准/拒绝由用户在平台界面操作。

## 分桶口径

1. 归一化：`UPPER(schema).UPPER(table)` + 列名拆 `+/,` 后大写排序；正式关系端点缺 schema（旧数据）用 S1.1 唯一映射补全，补不全标 `NORMALIZE_FAILED` 单列。
2. `C_DUP_FORMAL`：归一化键与正式关系完全一致（平台已有，无需再批）。
3. `C_DUP_DRAFT`：草稿之间同键，保留证据（source_evidence 长度+join_condition+描述）最多的一条，其余入桶。
4. `C_MISSING_META`：端点表不在 `asset_tables`（含裸表名歧义回退失败）或端点列不在该表列集合。
5. `C_COLUMN_MISMATCH`：两侧列数不等或列空。
6. `A_RECOMMEND_APPROVE`：`fancyhis_src_draft_review_packet_20261028.md` §A 级 25 条中尚未被前桶吃掉的；`B_MANUAL_REVIEW`：其余（confidence 基本为 C）。

## A 级可优先批准（勾选清单）

| review_id | from → to | 键列 | 证据 |
|---|---|---|---|
| 851 | COMM.CLINIC_ITEM_MAPPING → LAB.LAB_TEST_ITEMS | HIS_ITEM_CODE ↔ ITEM_CODE | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 854 | COMM.CLINIC_VS_CHARGE → COMM.PRICE_LIST | CHARGE_ITEM_CLASS,CHARGE_ITEM_CODE,CHARGE_ITEM_SPEC ↔ ITEM_CLASS,ITEM_CODE,ITEM_SPEC | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 860 | COMM.DOCTOR_LEVEL_VS_PRICE → COMM.PRICE_LIST | PRICE_CODE ↔ ITEM_CODE | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 871 | EXAM.EXAM_APPOINTS → EXAM.EXAM_ITEMS | EXAM_NO ↔ EXAM_NO | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 877 | INPBILL.INP_SETTLE_MASTER → INPBILL.INP_SETTLE_MASTER_YB | PATIENT_ID,VISIT_ID ↔ PATIENT_ID,VISIT_ID | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 888 | ORDADM.ORDERS → PHARMACY.DOCT_DRUG_PRESC_MASTER | CURRENT_PRESC_NO,PATIENT_ID ↔ PATIENT_ID,PRESC_NO | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 889 | ORDADM.ORDERS → PHARMACY.DRUG_DISPENSE_PRE | ORDER_NO,ORDER_SUB_NO,PATIENT_ID,VISIT_ID ↔ ORDER_NO,ORDER_SUB_NO,PATIENT_ID,VISIT_ID | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 892 | OUTPADM.CLINIC_MASTER → OUTPADM.CLINIC_RETURNED_ACCT | VISIT_DATE,VISIT_NO ↔ VISIT_DATE,VISIT_NO | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 896 | PHARMACY.DOCT_DRUG_PRESC_DETAIL → PHARMACY.DOCT_DRUG_PRESC_MASTER | PRESC_DATE,PRESC_NO ↔ PRESC_DATE,PRESC_NO | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 899 | PHARMACY.DRUG_PRESC_DETAIL_TEMP → PHARMACY.DRUG_PRESC_MASTER_TEMP | PRESC_DATE,PRESC_NO ↔ PRESC_DATE,PRESC_NO | {"run": "fancyhis_src_20261028", "source": "fancyhis C# 源码静态 |
| 1030 | HIS.OPERATION_MASTER → HIS.PAT_VISIT | PATIENT_ID,VISIT_ID ↔ PATIENT_ID,VISIT_ID | {"run": "fancyhis_src_20261028_ods", "source": "新HIS dbkey=O |
| 1032 | HIS.OPERATION_MASTER → JHEMR.JHMR_FILE_INDEX | PATIENT_ID,VISIT_ID ↔ PATIENT_ID,VISIT_ID | {"run": "fancyhis_src_20261028_ods", "source": "新HIS dbkey=O |

## 已批准但禁止转正 formal（214 E-A5 登记）

| review_id | from → to | 原因 |
|---|---|---|
| 711 | HIS.OUTP_MR_DIAG_DESC → HIS.OUTP_TREAT_REC | 两端键重复 |
| 721 | HIS.OUTP_MR → HIS.OUTP_MR_DIAG_DESC | 两端键重复 |
| 729 | OUTPADM.CLINIC_INDEX → COMM.CLINIC_TYPE_SETTING | 两端键重复 |
| 766 | COMM.OFFICIAL_DRUG_CATALOG → COMM.OFFICIAL_DRUG_CATALOG_CLASS | 零样本 |
| 817 | PHARMACY.DRUG_PROVIDE_APPLICATION → PHARMACY.DRUG_STOCK | 两端键重复 |

> `NORMALIZE_FAILED` 与 `C_MISSING_META` 明细直接在 CSV 里按 bucket 列筛选；这些不进人工批准队列，先修元数据（T2 差量回灌后再体检一轮）。

