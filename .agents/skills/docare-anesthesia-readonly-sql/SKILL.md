---
name: docare-anesthesia-readonly-sql
description: 为山东省第二人民医院 Docare 手术麻醉独立源端（平台系统编码 DOCARE，Oracle 11g，MEDSURGERY/MEDCOMM/MEDICU 多 Owner）检索表结构、分析手术麻醉关系、编写只读 SQL，并在用户明确要求时受控执行限量 SELECT。用户提到 Docare、手麻、手术麻醉、麻醉计划、麻醉总结、麻醉事件、术中监护、手术排班、镇痛、手术护理交接、MED_OPERATION_MASTER、MEDSURGERY、MEDCOMM 或 MEDICU 时使用。禁止 DML/DDL、创建视图、锁表、存储过程、全表扫描和输出未脱敏患者信息；凭据仅可来自环境变量或服务器受控凭据文件。
---

# Docare 手术麻醉只读查询

> 通用安全红线、审批窗口、值域查找顺序（`system_code=DOCARE`）、脱敏及 Oracle 11g 规则统一服从根 `AGENTS.md`。

## 边界与必读依据

- 目标是独立源端 `DOCARE`（非 `DATA_CENTER` 镜像 `SM` 区）；多 Owner（`MEDSURGERY`、`MEDCOMM`、`MEDICU`）须全限定，不用同义词或默认 Schema。
- 参考资产：1) `references/docare-guide.md`；2) 执行时读 `references/connection-guide.md`；3) 字段与关系优先 `DOCARE` 平台元数据，缺失回退 `开发起步包/80_手麻Docare系统Oracle元数据快照.json`、`80_手麻Docare系统活库探查与关系分析报告.md` 与 `80_手麻Docare系统关系验证结果.json`（标快照日期）。
- **核心复合键**：患者 `PATIENT_ID`；就诊 `PATIENT_ID + VISIT_ID`；实际手术 `PATIENT_ID + VISIT_ID + OPER_ID`；排班 `PATIENT_ID + VISIT_ID + SCHEDULE_ID`。监护/事件/检验/自定义大表须先按手术键、患者键或时间收窄；涉及 `SM.MED_OPERATION_MASTER.OPER_STATUS` 等码表先按 `AGENTS.md` 硬约束 6 取值域。

## 门禁与受控执行

```powershell
python .agents/skills/docare-anesthesia-readonly-sql/scripts/validate_docare_sql.py D:\temp\docare.sql

cd F:\python\数据资产\backend
python ..\.agents\skills\docare-anesthesia-readonly-sql\scripts\run_docare_readonly.py --sql-file D:\temp\docare.sql --params-file D:\temp\params.json --max-rows 10000
```

## 停止条件与交付格式

跨 Docare 与 SM/HIS 无已验证同步对象或对账方案、键/字段无据或大表无界时只列缺口。交付依次给出：**查询口径 → 结果粒度 → 对象与字段 → JOIN 关系及证据 → Oracle 11g SQL → 绑定参数 → 大表限制 → 敏感信息处理 → 风险与待确认 → 静态门禁结果**（最后明确“业务源库写入为 0”；任一安全项不满足标“候选草稿，不可执行”）。
