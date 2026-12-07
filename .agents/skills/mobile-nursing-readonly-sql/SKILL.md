---
name: mobile-nursing-readonly-sql
description: 为山东省第二人民医院移动护理独立源端（平台系统编码 MOBILE_NURSING，Oracle 11g，Owner LUNA_MCS_SDSEY）检索表结构、分析护理业务关系、编写只读 SQL，并在用户明确要求时受控执行限量 SELECT。用户提到移动护理、LUNA、MCS、护理文书、护理评估、体征、护理事件、PICC、伤口、造口、交班报告、INPATIENTS、PATIENT_UID 或移动护理与 HIS/数据中心 YDHL 对接时使用。禁止 DML/DDL、创建视图、锁表、存储过程、全表扫描和输出未脱敏患者信息；凭据仅可来自环境变量或服务器凭据文件。
---

# 移动护理只读查询

> 通用安全红线、审批窗口、值域查找顺序（`system_code=MOBILE_NURSING`）、脱敏及 Oracle 11g 规则统一服从根 `AGENTS.md`。

## 边界与必读依据

- 目标是独立源端 `MOBILE_NURSING`（非 `DATA_CENTER` 内历史 `YDHL` Owner），对象统一写 `LUNA_MCS_SDSEY.TABLE_NAME`。
- 参考资产：1) `references/mobile-nursing-guide.md`；2) 执行时读 `references/connection-guide.md`；3) 字段与关系优先 `MOBILE_NURSING` 平台元数据，缺失回退 `开发起步包/86_移动护理Oracle元数据快照.json`、`86_移动护理Oracle活库探查与表关系分析报告.md` 与 `86_移动护理Oracle关系验证结果.json`（标快照日期；旧 `系统表结构/移动护理数据库文档.md` 仅作中文参考）。
- `partial`/静态依赖关系必须注明限制，大表先按患者键、表单键、病区与时间收窄。

## 门禁与受控执行

```powershell
python .agents/skills/mobile-nursing-readonly-sql/scripts/validate_mobile_nursing_sql.py D:\temp\mobile_nursing.sql

cd F:\python\数据资产\backend
python ..\.agents\skills\mobile-nursing-readonly-sql\scripts\run_mobile_nursing_readonly.py --sql-file D:\temp\mobile_nursing.sql --params-file D:\temp\params.json --max-rows 10000
```

## 停止条件与交付格式

跨移动护理/HIS/ODS 无已验证 DBLINK/对账方案、字段无据或大表无界时只列缺口。交付依次给出：**查询口径 → 表结构与关系证据 → SQL → 绑定参数 → 风险/待确认 → 自检**（含“业务源库写入为 0”；任一项不满足标“候选草稿，不可执行”）。
