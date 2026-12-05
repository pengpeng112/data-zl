# 取数工作区作战手册（`取数/` 与 `exports/` 唯一入口）

> 开始任何取数、写业务 SQL、复用指标前，先读本页与根 `AGENTS.md`（安全红线/只读通道/9 条硬约束）。平台（`126` 闭环）是唯一权威库，本目录用于任务交付与口径沉淀。

## 跨项目查找和引用 SQL

其他项目可直接从 `F:\python\数据资产\取数\START_HERE.md` 进入。提供**业务主题、来源系统、所需粒度或时间口径**，有 `query_code` 就直接提供。只找 SQL 可以停在查阅阶段，执行另按 [AGENTS.md](../AGENTS.md) 的只读授权边界办理。

1. **优先查平台**。在平台「查询、指标与产品」的「查询资产」页签（`/asset/queries`）按关键词或编码找现行版本，核对来源、每行代表什么、时间字段、参数、纳入和排除条件。代码调用可使用下列接口并沿用平台身份认证。读目录需 `query.view`，读完整 SQL 还需 `ai.sql.full_read`。

   | 用途 | 现有接口 |
   |---|---|
   | 按业务主题或查询编号找目录 | `GET /api/v1/queries?keyword=<关键词>&system_code=<系统编码>&page_size=20` |
   | 查现行版本和口径 | `GET /api/v1/queries/<query_code>` |
   | 查指定版本和 SQL | `GET /api/v1/queries/<query_code>/versions/<version>?include_sql=true` |

2. **查本机历史线索**。平台未覆盖或离线时，按关键词查 [本机历史索引](exports/_INDEX.md)，再进入命中任务的 `02_SQL与口径/`，早期单层任务则查根目录的 SQL 和说明。历史 SQL 先核对时点、来源和口径，补验前注明「历史参考」。遇到历史建视图、写库或依据缺失的脚本，按当前规则重写和核实。索引与导出目录是本机材料，其他机器可走平台查询目录。

   ```powershell
   $dataAssetRepo = 'F:\python\数据资产'
   rg -n -i -F -- '手术量' (Join-Path $dataAssetRepo '取数/exports/_INDEX.md')
   ```

3. **引用固定版本**。可复用查询在调用方登记 `query_code@version`、来源、参数和粒度，并记录入口。历史线索登记本仓相对路径、适用范围和核验状态。跨项目分享只传必要的 SQL 与口径，交付数据、患者标识和凭据留在原有授权范围。

可将下面这句话直接交给其他项目里的 AI：

> 到 `F:\python\数据资产\取数\START_HERE.md` 按跨项目入口查找「业务主题」。核对来源系统、粒度和时间字段，返回可复用的查询版本或历史 SQL 路径、参数及核验状态，先查阅即可。

### 交接给 Superset 建报表

沿用上面的查询入口。给报表侧交接 `query_code@version`（或历史 SQL 路径及核验状态）、来源系统与库、业务粒度、时间字段和边界、参数、列定义、小窗对账摘要。工具确需执行平台查询时，仍按本仓只读授权，可使用有 `query:run` 权限的 `POST /api/v1/queries/run` 并指定版本和参数。查询默认使用 `result_storage=none`，交接只带获准共享的内容。

后续建报表从 `F:\python\superset\AGENTS.md` 开始，具体见 Superset 仓内 `docs/跨工作区取数与建报表-20261202.md`。本机之外使用各自授权的仓库路径。查询能在本平台运行时，仍需核对 Superset 侧的连接、字段和口径。

---

## 一、两条通道分流（先选路，不绕弯）

| 需求类型 | 走哪条路 | 说明 |
|---|---|---|
| **专题取数 / 临时或一次性提取**（绝大多数需求） | `取数/exports/<序号、中文任务名>/` | 按下面「查准四步法 + 两档结构」直接提取、核对并交付 |
| **长期固化指标 / 按月定期自动重跑** | `tools/queryctl.py` + 平台 `/api/v1/queries/*` | 走 126 查询版本入库与参数化运行（`_query_working/` → `_query_outbox/`） |

---

## 二、查准四步法（写 SQL 与出表前必走）

1. **先查历史口径索引（防重踩坑）**：扫一遍 `取数/exports/_INDEX.md`（约 1 分钟），看同一科室或同类主题之前怎么取、踩过哪些坑（如 `V_EMR_ICH_DIAGNOSIS.DISEASE` 名称错挂需按 ICD 编码等）。
2. **再查资产与值域（禁止猜表猜码）**：
   - **顺位① 平台实时接口**：先用全局 `~/.zcode/skills/sjzc/SKILL.md` 定位系统/表结构，并优先查平台 `GET /api/v1/ai/system-context?system_code=...` 或 `POST /api/v1/ai/context/resolve` 取正式关系与 `value_domains`；
   - **顺位② 本地离线兜底**：仅当平台不可达或未覆盖时，读 `开发起步包/数据资产_资产包/`；**读取前必核 `manifest.json` 与 `value_domains.json` 的 `generated_at`（超过 `max_age_days=7` 天须提醒用户刷新）**，注明快照日期。
3. **定粒度、主键与值域（宁可先核清，绝不带错 JOIN）**：
   - 先明确“**结果每行代表什么**”（患者 / 住院人次 / 医嘱行 / 手术台次）；
   - 核对完整组合键：住院 `PATIENT_ID + VISIT_ID`，检验 `TEST_NO`（`HIS.LAB_RESULT` 约 1 亿行禁无键扫），检查 `EXAM_REPORT` 须经 `EXAM_NO` 关联 `EXAM_MASTER`（`EXAM_CLASS` 按中文过滤）；
   - 字典表关联先去重（`ROW_NUMBER()` 或子查询），防止一对多把费用/人次翻倍；编码字段未取到值域前严禁按字段注释或惯例猜码（如离院方式 2025-04/05 新旧分段口径）。
4. **先小窗核数，再全量出表（防全库偏差）**：
   - 先拿单日/单月或 `ROWNUM <= 20` 在源库试跑，**核对总量级、主键重复数、空值率与抽样合理性**；无误后再按左闭右开时间窗（`>= :start AND < :end`）全量提取，并在 SQL 文件头与业务说明里写清实测日期、条数与口径。

---

## 三、受控只读执行速查（Windows 不直连业务源库）

统一经 `8.83` 容器 `/etc/data-asset/credentials/` 只读连接器执行（禁打印凭据、**禁 `<<'PY'` heredoc 中文**）：

```bash
ssh data-asset-83
docker exec -i data-asset-api python - < 本地脚本.py
```

- **高频源标识**：`ods_8_216`（数据中心 ODS，任务范围内可直核查）、`his_source_10_10_10_15`（HIS 源库）、`docare`（手麻 DOCARE）、`jhemr`（嘉和电子病历）、`mobile_nursing`（移动护理）——全量 37+ 源细节见 `开发起步包/216_数据库连接说明_AI工具与项目通用.md`。
- **临时探查脚本放 `_scratch/`**。命令需要临时目录时用 `python tools/with_task_temp.py -- <命令>`。交付选择保留的过程证据归入对应任务的 `03_原始与过程/`。

---

## 四、`取数/exports/` 目录结构与命名规范（45 号起强制校验）

1. **取号防撞号**：新建任务目录前必先运行：
   ```powershell
   .\backend\.venv\Scripts\python.exe tools/check_doc_index.py --next-export
   ```
   按输出新建 `取数/exports/<下一个序号>、<中文任务名>/`（1–44 历史目录保持原位，只纳入 `_INDEX.md` 索引）。
2. **轻重两档结构（45 号起由 `check_doc_index.py` 检查）**：
   - **A 档·简单任务（总文件 ≤ 5 个，无 `.py` 脚本）**：根目录只放 3 样东西——终版结果表（`.xlsx`/`.csv`）、定版 SQL（`.sql`，必带 `_templates/SQL模板_标准文件头.sql` 六要素）、业务说明（`说明.md`，套 `_templates/task_readme_template.md`）。
   - **B 档·复杂/多轮任务（文件 > 5 个，或含 `.py`、原始需求、过程 JSON）**：**强制分 3 个子目录**，严禁把中间 JSON/脚本/备份和交付表混在一起：
     - `01_对外交付/` — 只放**可直接发给业务科室**的终版 Excel 与 `说明.md`（同事口吻，无 AI 腔与内部编号）；
     - `02_SQL与口径/` — 定版 `.sql`（带标准文件头）与 `内部核对备注.md`（放 `query_code`/对账数字/边界解释）；
     - `03_原始与过程/` — 对方发来的原始模板/需求表、`.py` 提取脚本、中间 JSON、旧版备份（**严禁发给业务**）。
3. **收尾三必做**：
   - ① 清理本任务已退出应用产生的临时锁和可重建草稿。核对已有路径的引用后再归位旧材料；
   - ② 业务说明按根 `AGENTS.md` §5 同事交接口吻撰写，导出表只保留模板列（除非用户明确要求加 SQL/口径列），患者身份明细按要求脱敏；
   - ③ 在 `取数/exports/_INDEX.md` 末尾补一行记录，并运行 `.\backend\.venv\Scripts\python.exe tools/check_doc_index.py`（须无新增 error/warn）。

---

## 五、通用红线与轨道 B（`queryctl`）速查

- **只读与脱敏**：业务源库仅单条 `SELECT`/只读 CTE，禁 DML/DDL/锁/过程/无界扫亿级大表；凭据与患者敏感明细（姓名/身份证/电话/地址）禁入代码、日志、Git 或外网 AI。
- **版本规则**：参数（月份/科室）变化只产生 `run`，SQL 或口径变化须建新 `version`；平台自动门禁只决定查询版本状态，不取代人工治理确认或业务库写入审批。
- **轨道 B 命令与 API（长期指标复用）**：
  - `python tools/queryctl.py init --query-code QRY_DEMO --title "示例"` → `validate` → `submit`
  - 平台端点：`POST /api/v1/queries/ingest`、`POST /api/v1/queries/run`、`GET /api/v1/queries/ai/context`、`POST /api/v1/metrics/ingest`
  - `_legacy/` 为历史高危 SQL 隔离区，`48项目核心制度/` 保持原位，不擅自移动。
