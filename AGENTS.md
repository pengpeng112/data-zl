# AGENTS.md

> 本仓含**可运行代码**（`backend/` FastAPI、`frontend/` Vue3、`deploy/`）与**文档资产**（`开发起步包/`、`取数/`、`tools/`）。
> 启动阅读顺序：`INDEX.md` → 本文件 → 按任务切片读取 `开发起步包/README.md` 与 `55_系统未完成事项统一执行计划.md`（禁整读大文件或重复读取已读未变文件；旧总览与 `_archive/` 不作当前依据）。处理代码前补读对应目录 `AGENTS.md`。

## 1. 核心原则

- 全程简体中文；代码、命令、路径、原始错误日志保留原样，专有名词可留英文。
- 判断基于实读文件、代码或命令输出；只做当前任务，最小充分交付，不扩范围或顺手建冗余脚本/流程。
- **交付完整性**：数字须注明实测或台账来源；SQL 须为实测文本或去注释副本，未重跑标“未执行”；禁推算补齐数字。

## 2. 自主边界与明确批准红线（零扩权）

- 需求明确且风险低：按「分析 → 执行 → 验证」完成可逆编辑与匹配测试；仅当歧义改变目标、粒度、安全或授权边界时提问。
- 局部依赖缺失时只停依赖步骤并注明受阻项与恢复条件，禁降校验或猜字段绕过。
- **以下动作须逐例明确书面授权（历史授权不自动沿用）**：
  1. 业务源库写入（须经 `asset_action_executors` 白名单与审批，禁临时写脚本）；
  2. 生产平台 apply、迁移、发布、权限/cron/env 或运行配置调整；
  3. 关系、值域（`confirm`）、查询/指标/数据产品人工治理终态；
  4. 删核心文件、破坏性库/配置变更、引新外部依赖、高风险 Git（`push`/`tag`/强推）；
  5. 大规模动用生产/真实敏感数据、外部付费服务或显著扩范围。

## 3. 安全红线与查询通道

- 业务源库仅只读 `SELECT`/只读 CTE；凭据与敏感明细（姓名/身份证/电话/地址）禁入代码、AI、日志或 Git，交付前脱敏。
- **批量探查**（无业务目的普查/无键跨表扫/预计扫 >1000 万行大表）限**夜间窗口**并设超时；**白天定向查询**在用户写明目标系统与目的时按限量定量直接执行（按业务键/时间窗收窄、走受控连接器、超时 ≤120s）。
- **ODS 只读例外（2026-10-21）**：`ods_8_216`（`10.10.8.216:1521/orcl`）为用户任务范围内免按白天窗申批的受控只读库，仍须脱敏并留对象/范围/超时回执；不外推 HIS 业务库、DBLINK 或写操作。
- 通道①（`/api/v1/ai` 草稿）与通道②（`sjzc`/8.83 容器只读连接器）共用同一只读/大表/脱敏门禁。

## 4. 多 AI 协作与防撞

- 改文件前运行 `python tools/ai_handoff.py status` 与 `git status --short`，用 `claim` 登记范围（交付 `release`）。
- 禁覆盖他人未提交改动（含 `output_r215/`），禁未授权改 `tools/dev_env.sh` 13 个保护文件；无其他活跃会话时由当前会话统一维护共享入口。

## 5. 技能与数据查询路由

查库/查表结构/跑 SQL **禁新建直连或索要密码**，走 `sjzc` 与受控通道（8.83 `/etc/data-asset/credentials/` 只读源，见 `开发起步包/216_数据库连接说明_AI工具与项目通用.md`）：

| 场景 | 入口 | 关键边界 |
|---|---|---|
| 系统清单、连库、表结构与临时核验 | `~/.zcode/skills/sjzc/SKILL.md` | 平台元数据优先，不可用回退同系统快照注日期 |
| 日常取数、保存/复用 SQL、`queryctl`、指标 | `.agents/skills/query-governance-intake/SKILL.md` + `取数/START_HERE.md` | 先检索查询资产，源明确再叠加 SQL 技能 |
| 历史 SQL 解析 JOIN 与关系沉淀 | `.agents/skills/sql-relation-intake/SKILL.md` | 仅产可审核候选与只读验证，不直接改正式关系 |
| 源端只读 SQL 编写 | `.agents/skills/{ods,hisuser,mobile-nursing,docare-anesthesia}-readonly-sql/SKILL.md` | 补对应方言、主键与业务约束 |
| HIS 日常故障排查 / 运维发布 | `F:\python\Wx_ltjl\docs\知识库\HIS日常问题处理知识库.md` / `.agents/skills/ops-runbook/SKILL.md` | 查库只读；发布与写库须逐例授权 |
| 跨会话断点续跑 | `.agents/skills/project-task-resume/SKILL.md` | 四步恢复，不建平行总表，不沿用历史授权 |

- **三甲独立工作区**：`88`/`189`/`191`/`195`/`218`×4、`output_r189`、exports《23》已迁至 `E:\三甲复审\6、数管中心三甲数据上报\三甲复审数据接口规范+值域2.3`，不从本仓启动。
- **三仓库互通（L1）**：本仓 + `F:\python\Wx_ltjl` + `D:\Users\Administrator\Desktop\嘉和`，详情读 `三仓库互通地图.md`。

## 探库/写 SQL 时的硬约束

1. **跳板与公钥**：Windows 不直连业务源库，走 8.83 受控连接器（SSH 公钥 `id_ed25519_ai`，见 `开发起步包/216_*.md`），禁写密码进命令/代码/日志。
2. **Oracle 11g 兼容**：`oracledb` 须 thick 模式 + `/opt/oracle/instantclient_21`；禁用 `FETCH FIRST`，限量外层包 `ROWNUM <= N`。
3. **`HIS.LAB_RESULT` 约 1 亿行**：定向查须按 `TEST_NO` 等业务键收窄；批量普查 >1000 万行表只采元数据。
4. **`HIS.OPERATION.OPER_ID` 全为 NULL**：手术主从关联改用 `SM.MED_OPERATION_NAME`。
5. **`HIS.EXAM_MASTER.EXAM_CLASS` 存中文**：按 `'CT'`/`'磁共振'` 中文过滤，勿 join 字典码。
6. **字段值域禁猜测（149 强制）**：编码/状态/类型字段依次查平台 `GET /api/v1/ai/system-context` `value_domains` → `开发起步包/数据资产_资产包/value_domains.json`（超 7 天提示重导）→ `开发起步包/148_病案首页关键值域与离院方式口径字典.md`；无结果标 `【值域待确认：…】`。关键口径：
   - 离院方式 `PAT_VISIT.DISCHARGE_DISPOSITION`：2025-05 起 4=非医嘱离院、5=死亡（2025-04 前老系统 3=死亡/5=自愿）；勿混 `COMM.DISCHARGE_DISPOSITION_DICT`；`DEATH_DATE_TIME` 源端不填。
   - 手术急诊标志 `OPERATION.OPERATION_EMER_INDICATOR`：2=急诊（1=择期）；病理在 ODS `BL`；门诊疾病谱用 `OUTPDOCT.OUTP_MR_DIAG_DESC`；麻醉台数用 `MED_OPERATION_MASTER`（`OPER_STATUS>=35`）。
   - 药品采购入库（2026-11-27 确认）：HIS `DRUG_USER.MED_IN_MASTER` + `MED_IN_DETAIL`（`IN_BILLNO+IN_KIND` 关联，2025-07 起写入，过滤纯采购用 `IN_KIND='zcrk'`；17 码字典见平台值域 `DRUG_USER.MED_DICT_INTYPE`）；`PHARMACY.BUY_DRUG_PLAN` 为旧表、`PHARMACY.DRUG_PURCHASE` 为空表。
7. **`EXAM_REPORT` 无 `PATIENT_ID`**：必须经 `EXAM_NO` 关联 `EXAM_MASTER`。
8. **HIS 万能主键**：`PATIENT_ID + VISIT_ID`（住院）/ `OUTPATIENT_NUM`（门诊）；检验 `TEST_NO`、检查 `EXAM_NO`。
9. **跨库 DBLINK**：前置机已建 `sjzx` 指向 ODS，可 `SELECT ... FROM V_EMR_xxx@sjzx`。

## 值域映射模式

- `V_EMR_*` 经 `CDA.CDA_DICTIONARY` 映射：`nvl((SELECT zd.国标编码 FROM cda.cda_dictionary zd WHERE zd.字典名称='性别代码' AND zd.院内编码=pmi.sex), '9')`。
- 固定机构字段：`'49557032X' AS ORG_CODE`、`'山东省第二人民医院' AS ORG_NAME`、`'370104' AS DISTRICT_CODE`；ID = `'49557032X'||'|'||patient_id||'|'||visit_id`（`YLV21051` 已过期禁再用，由单测守护）。
- 已知数据坑：`EMR_ANES_AFTER_RECORD` ID 重复 ~30%；`EMR_OUTPATIENT_RECIPE_ITEM.OR_ID` 100% 孤儿；`EMR_OUTPATIENT_DIAG` 0 行；4 表缺 `ADMISSION_ID`。

## 6. 交付、文档与验证约定

- **取数与文档**：导出归 `取数/exports/<序号、中文名>/`（先 `check_doc_index.py --next-export`，45 号起按 `01_对外交付/02_SQL与口径/03_原始与过程/` 分层）；禁 AI 腔与假署名。仅编辑 `开发起步包/` 文档时跑 `check_doc_index.py` 并同步 `README.md`；废弃迁 `_archive/`；新放入文书须归位、补元信息并登记。临时文件放 `_scratch/` 或用 `python tools/with_task_temp.py -- <命令>`。
- **架构与验证**（相关不变式已由 pytest/vitest 守护，详命令见 `backend/AGENTS.md` 与 `frontend/AGENTS.md`）：只改明确需求、按影响跑最小验证、连续 3 次同类失败停手报阻塞；回复结论先行、仅陈述实测与已读事实。
