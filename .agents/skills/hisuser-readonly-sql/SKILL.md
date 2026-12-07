---
name: hisuser-readonly-sql
description: 为山东省第二人民医院 HIS 源端业务库（平台系统编码 HIS（原 HIS_SOURCE，2026-11-22 T2-2B 方案甲并入），历史称 hisuser 库，Oracle 11g 多 Owner）检索表结构、分析与 ODS 的对接关系、编写只读 SQL，并在用户明确要求时通过仓库受控连接器执行限量 SELECT。用户提到 hisuser、HIS 源库、MEDREC、ORDADM、LAB、EXAM、INPBILL、OUTPBILL、OUTPADM、INPADM、DRUG_USER、PHARMACY、COMM、MEDADM、HIS 取数、HIS 表结构或 HIS 与 ODS 对接时应使用本技能。禁止执行 DML/DDL、创建视图、锁表、全表扫描或输出未脱敏患者信息；凭据只能来自环境变量或服务器凭据文件，不能写入提示词、代码、日志或 Git。
---

# HISUSER/HIS 只读查询（平台编码 HIS，原 HIS_SOURCE）

> 通用安全红线、审批窗口、值域查找顺序（`system_code=HIS`）、脱敏及 Oracle 11g 规则统一服从根 `AGENTS.md`，本文件只保留 HIS 源端特有资产、Schema 与连接门禁。

## 必读依据与资产优先级

1. `references/his-source-guide.md`；需要连接/执行时读 `references/connection-guide.md`。
2. 平台元数据优先（`system_code=HIS`，勿用 `DATA_CENTER` 代替）；缺失或不可用时回退离线资产并标注快照日期（禁读 `_archive/`）：
   - `开发起步包/数据资产_HIS源端资产包/his_source_{tables,columns,relationships}.csv`、`his_source_catalog.json`、`16_hisuser业务库元数据快照.json`
   - 复杂关系报告：`16`、`19`、`21`、`22`、`23`、`25`

## HIS 源端专有规范与实证对象

- **多 Owner 显式限定**：`hisuser` 为历史账号而非业务主 Schema，SQL 须用 `OWNER.TABLE_NAME`（如 `MEDREC`、`ORDADM`、`LAB`、`EXAM`、`INPBILL`、`OUTPBILL`、`OUTPADM`、`INPADM`、`DRUG_USER`、`PHARMACY`、`COMM`、`MEDADM`），禁用裸名或 `PUBLIC` synonym。
- **关键复合键**：住院 `PATIENT_ID + VISIT_ID`；医嘱 `PATIENT_ID + VISIT_ID + ORDER_NO + ORDER_SUB_NO`；检验 `TEST_NO(+ ITEM_NO)`；检查 `EXAM_NO`；门诊检验/检查当前仅患者+日期候选路径，须标限制。
- **值域核查重点**：`PAT_VISIT.DISCHARGE_DISPOSITION`、`OPERATION.OPERATION_EMER_INDICATOR`、`DIAGNOSIS.DIAGNOSIS_TYPE`、`CLINIC_MASTER.VISIT_TYPE/REGISTTYPE`、`INP_BILL_DETAIL.ITEM_NAME`（按 `AGENTS.md` 硬约束 6 先取值域）。
- **已验证特殊对象（158 号）**：
  - `FXHIS.V_EMR_{PATIENT_INFO,ADMISSION_INFO,DISCHARGE_INFO,ACTIVITY_INFO,VITAL_SIGNS_RECORD}` 与 `FXHIS.V_CRBREPORT` 一律用正名，勿用 `_copy1`。
  - 无纸化病案 PDF 优先 `HISUSER.PLATE_EMR_PDF`。
  - `SYS_EMPLOYEE` 在 ODS 为 `COMM.SYS_EMPLOYEE`，hisuser 源库无此表，新 HIS 为 masterdb 裸名，跨库对账须显式 owner。
- **注释约定**：交付与 Excel 核查版用 `--` 说明主要 JOIN/WHERE 口径，受控执行器禁注释时机械生成去注释一致副本并保留核查版。

## 门禁与受控执行

```powershell
# 1. 静态门禁
python .agents/skills/hisuser-readonly-sql/scripts/validate_his_sql.py path/to/query.sql

# 2. 受控只读执行（复用 db_connectors 门禁，SET TRANSACTION READ ONLY；普通 ≤10000，导出仅 direct ≤50000）
# Windows 跳板可用 ssh -F "F:\python\数据资产\.ssh\config_ai" data-asset-83（禁读私钥或降 HostKey 校验）
cd F:\python\数据资产\backend
python ..\.agents\skills\hisuser-readonly-sql\scripts\run_his_readonly.py --sql-file D:\temp\his_query.sql --params-file D:\temp\his_params.json --max-rows 10000
```

## 停止条件与输出

缺少对象/关系证据、大表无界或需写操作时停止该步并列缺口。交付含：**查询口径 → 表结构与系统对接 → 关系依据 → SQL → 参数 → 执行结果 → 风险与待确认 → 自检**（“业务源库写入：0”；关键自检为否标“候选草稿，不可执行”）。
