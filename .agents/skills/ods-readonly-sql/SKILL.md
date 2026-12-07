---
name: ods-readonly-sql
description: 为山东省第二人民医院数据中心（DATA_CENTER/ODS，Oracle 11g）编写、复核或优化只读取数 SQL。仅当目标物理来源明确为 DATA_CENTER/ODS，或对象为其 V_EMR/CDR/CDA/同步 Owner 时使用；泛指住院、检验、手麻、字段或 JOIN 而未确定来源时，先由 sjzc 或查询治理流程定位系统。默认生成 SELECT/只读 CTE，不创建视图；用户明确要求查询或验证时可走受控只读执行。
---

# ODS 数据中心只读取数 SQL

> 通用安全红线、审批窗口（含 `ods_8_216` 免按白天窗例外）、值域查找顺序（`system_code=DATA_CENTER`）、脱敏及 Oracle 11g（禁用 `FETCH FIRST`、外层 `ROWNUM <= N`）规则统一服从根 `AGENTS.md`，本文件只保留 ODS 源端特有资产与约束。

## 必读依据

1. 本技能 `references/ods-sql-guide.md`（ODS 专用表、关联键、方言与输出）。
2. 需要连接或执行时读 `references/connection-guide.md`。
3. 平台元数据优先（`GET /api/v1/ai/system-context?system_code=DATA_CENTER&max_tables=30`、`POST /api/v1/ai/export-context`、`GET /api/v1/recipes/ai/context`）；缺失或不可达时回退离线同系统资产并标注快照日期（禁读 `_archive/`）：
   - `08_数据中心元数据快照.json`、`数据资产_资产包/{tables,columns,relationships}.csv`
   - `03_view_registry.json`、`数据资产_关系图谱/ods_view_{dependencies,join_edges}.csv`
   - 关系报告：`09`、`10`、`12`、`14`、`15`

## ODS 专项规范与警示

- **关键值域字段**：如 `SM.MED_OPERATION_MASTER.OPER_STATUS`（>=35 完成口径、-80 取消须排除）及镜像 HIS 表的离院/急诊/诊断码，须按 `AGENTS.md` 硬约束 6 先取值域。
- **关系与粒度**：先明确“每行代表什么”；JOIN 优先级：A/A+ 活库验证 → 已采纳 B/C（带限定）→ 已生效配方 → 可解析视图 JOIN；仅同名推测只能列候选。住院用完整 `PATIENT_ID + VISIT_ID`，防一对多放大。
- **双轨库位警示（158 号实证）**：`SYS_EMPLOYEE` 在 ODS 为 `COMM.SYS_EMPLOYEE`，凡科新 HIS 为 masterdb 裸名；`PAT_VISIT` 在 ODS/HIS 与新 HIS HisRead 并存，必须显式 `OWNER.OBJECT_NAME` 并注 `source_code`。
- **常见需求边界**：`HIS.LAB_RESULT` 按 `TEST_NO` 收窄；`HIS.EXAM_REPORT` 经 `EXAM_NO` 连 `EXAM_MASTER`；`CDA.CDA_DICTIONARY` 映射须核唯一性；无 DBLINK 时跨物理源拆独立 `SELECT`。

## 门禁与受控执行

```powershell
# 1. 静态门禁（交付前必跑）
python .agents/skills/ods-readonly-sql/scripts/validate_readonly_sql.py path/to/query.sql

# 2. 受控只读执行（用户明确要求查询/验证时；普通 ≤10000 行，导出 ≤50000 行且仅限内网 direct 与仓库外路径）
cd F:\python\数据资产\backend
python ..\.agents\skills\ods-readonly-sql\scripts\run_ods_readonly.py --sql-file D:\temp\ods_query.sql --params-file D:\temp\ods_params.json --max-rows 10000
```

## 交付结构与停止条件

缺主表/粒度、字段无元数据证据、JOIN 仅靠猜测、跨实例无 DBLINK 或巨表无界时，只停该依赖步骤并列缺失清单，不猜字段。交付含：**取数口径 → 表关系依据 → Oracle 11g SQL → 参数 → 风险与待确认 → 自检**（任一安全项为否标“候选草稿，不可直接使用”）。
