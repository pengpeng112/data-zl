> 类别：计划配套（215 长任务包修订；当前为 PLAN_READY，尚未执行 Day2—Day5）

# PKG-DAY2-PRO 至 PKG-DAY5-PRO 连续开发与验收执行计划

版本：v2.0，2026-11-13。仓库：`F:\python\数据资产`。本文件是这四个任务包的唯一修订合同，取代桌面《新文件1.txt》中对应旧稿；不取代 55 的项目未完成入口，也不重开 215 已完成的 E1—E12。

本轮只做现状审阅、计划细化和目录登记。未实施下面的功能，未连数据库、未启动浏览器验收，未发布、提交或推送代码。只读目录检查和环境检查已实际运行，原始回执见同目录 `现状核查依据.json`。

## 一、交给执行 AI 的启动指令

你是本仓库的全栈执行工程师。先读本文件的公共合同，再执行用户点名的包；用户授权执行全套时，顺序为 Day2 → Day3 → Day4 → Day5。每包严格按 S0—S6 推进，不因完成一阶段就询问是否继续，不因任务用时超过估算就提前收尾。

必须先核对当前源码、工作区和原检查点。已有功能满足本合同且证据仍适用的，复用并记录，不重写；只实现缺口。旧行号、旧测试数量和旧报告的 PASS 不能替代当前验收。发生局部阻塞，保存具体证据并继续无依赖工作；不得用假数据冒充实测结果，不得把未运行写成通过。

这是四个有关联的长任务包，不是必须在一个会话中全部挤完的工时承诺。1.5—3.5 小时仅是旧稿估计；完整集成测试、真实浏览器和 Day5 全量回归优先于时间目标。中断时由原包 checkpoint 续跑，不能重新初始化、覆盖旧回执或重跑已产生副作用的步骤。

当前启动方式：将本文件路径交给其他 AI，明确指定 `执行 PKG-DAY2-PRO` 等包名。不要仅发一句“把215继续做完”，以免误恢复历史批次。执行过程中遵守当时有效的 AGENTS、工具权限和本次授权；本计划本身不授权生产操作。

## 二、2026-11-13 现状裁定与原稿修正

| 项目 | 本轮核查到的事实 | 后续行动 |
|---|---|---|
| Day1 导航 | `tools/ai_navigator.py` 已有 build/query/json；`--pack` 尚无；已有导航单测 | 扩展现有工具，不新建平行导航器 |
| Day1 验收 | 2026-11-09 报告记载前端364例、后端影响域143P+1S；未重跑全量后端 | 仅作历史依据，不作为本包通过数 |
| 目录问题 | 实跑 `stats.findings` 为 error=4、warn=5、info=29；ghost 为88/189/191/218；195表现为INDEX断链 | 修复准确的9项，不笼统把5个编号都当ghost |
| AI SQL 后端 | `AiSqlGenerateRequest` 固定 DATA_CENTER、必选1—20表；提示词/返回方言固定Oracle；generate/history已存在 | 保留接口及历史审计，按Day2增量增强 |
| 上下文 | 有正式关系、1跳闭包、confirmed值域、裁剪；tables仅输出英文列名；元数据索引按(schema,table)建键 | 增中文语义，同时解决多系统/多源同名污染，不只放宽正则 |
| SQL解析 | `services/sql_ast.py` 已有 sqlglot 与四方言映射、结构性大表策略 | 复用解析器；不另造纯正则安全引擎 |
| AI SQL前端 | 已有选表、复制、风险JSON、本人历史、查询中心交接；API类型和Pinia交接也固定DATA_CENTER | 同步升级调用链，不能只改页面 |
| 模型请求 | 客户端按`hospital_llm_max_payload_bytes`检查完整user_text；生成路由已扣提示词预算 | 预算继续覆盖提示词、中文UTF-8、重试后缀；不能固定假设24KiB等于24000字节 |
| Day3工具 | tool-execute仅部分分发；AVAILABLE_TOOLS同时列元数据读取、反馈提交、草稿和执行类工具 | 只补齐安全读取白名单，不把所有工具变成只读权限可执行 |
| 可读性 | `filter_ai_readable`缺标记即拒绝，但当前部分上下文构造会主动标True；AssetTable没有现成ai_readable列 | 找出现有授权来源，不能通过给所有对象填True“通过门禁” |
| 分类分页 | classifications先limit(200)再Python过滤，缺陷属实 | SQL过滤、稳定分页、总数同条件；旧list返回兼容 |
| 分类审批 | 现有`set_classification`仅needs审批时pending；新对象可直接active；approve才置confirmed | 新的候选转正批量流程必须强制独立审批，不直接循环路由函数 |
| 值域/关系 | 单条确认、冲突裁决、关系批审已有；字段聚类/风险分桶待补 | 抽共享服务复用现有状态机，不复制另一套治理流程 |
| 驾驶舱 | `/api/v1/dashboard/summary`实际位于`backend/app/api/v1/tables.py` | 改真实入口；不按旧稿去systems目录另建接口 |
| 三服务规模 | 当前quality=1534、jhemr=1729、orchestrator=2437行，合计5700 | 是当前静态行数，不再写“5637行”；执行前重新计数 |
| 测试环境 | 本轮`check_test_environment --json`为pure_logic_ready，未配置APP_TEST_DB_URL | 本轮没有数据库验收结论；执行包时按dev_env核实环境 |
| 工作区 | 大量既有未提交文件；本轮开始handoff无其他登记 | 冻结真实文件基线，不能把所有脏文件算成本包成果 |

需要纠正的旧稿要求：`test_ai_context_join_columns.py`当前未定位到，实际现有的是`test_ai_sql_context.py`；新增按目标查找，不制造同名空测试。“三张表示例链PAT_VISIT→EXAM_MASTER→EXAM_REPORT”只有2跳，3跳测试必须4个节点。实际值域路由是`/value-domains`；关系页实际视图仍在`asset/relation-review`。运行环境核对后记录路径，不因旧稿路径错误重建菜单。

## 三、四包共用执行合同

### 3.1 允许和禁止的动作

允许：任务内可逆本地代码/文档编辑、纯逻辑测试、已核实允许清理的`data_asset_test`集成测试、本地uvicorn/vite preview/Chromium、仅隔离库的合成样本与审批对抗测试、已有工具的只读工程检查。

禁止：医院生产业务源连接、生产平台写入/apply/迁移/seed/发布、生产配置/权限/cron调整、任何真实治理终态确认、Git自动commit/push/tag、对外消息发送。不得运行`git reset --hard`、`git checkout -- .`、`git clean`、`git add -A`。不改工具私有配置，不打印凭据，不把患者明细带入fixture/日志/截图。

`source tools/dev_env.sh`会使用10.10.8.83的既有SSH基础设施建立测试隧道并推导隔离库URL，这是本包允许的基础设施动作；不构成连接该服务器上的生产业务数据库许可。禁止用其他源替代测试库。不要把“禁止10.10.*业务源”误解为禁止已明确允许的测试隧道，也不要反向把隧道许可外推到生产平台。

AI生成、推荐、预览、问答和寻径只能读平台结构资产，不调用业务源连接器，不执行生成SQL。平台审计和本人生成历史是必要的平台写入，测试中可写隔离库；不要把“零源库访问”误写成“函数不允许产生任何审计”。模型推理只用现有白名单客户端，不改目标主机白名单；自动化验收使用本地、显式标识的测试替身，不要求访问院内真实模型。

### 3.2 文件占用与保护

启动先运行`backend/.venv/Scripts/python.exe tools/ai_handoff.py status`。只读审阅无需claim；执行编辑必须使用真实工具支持的完整参数，旧稿只有session的claim命令不完整：

```powershell
.\backend\.venv\Scripts\python.exe tools/ai_handoff.py claim `
  --session pkg-day2-pro --tool <真实工具名> --model <真实模型名> `
  --task "PKG-DAY2-PRO local implementation" `
  --scope backend/app/api/v1/ai.py `
  --scope backend/app/services/ai_sql_enhancer.py `
  --scope backend/app/services/ai_context_builder.py `
  --scope frontend/src/views/asset/ai-sql `
  --scope 开发起步包/output_r215/day2_ai_sql_pro `
  --checkpoint "S0 baseline" --ttl-minutes 180
```

这是示例，不是完整文件范围；须根据各包清单补齐测试/API/store等路径后执行。不要原样执行尖括号占位符。Day3/4/5分别用对应session。先看`--help`确认实际语法，长任务定期heartbeat，扩围先登记，交付或保存中断交接后release。过期他人占用不得直接抢占，不杀其他会话的pytest或隧道。

以下13文件禁止编辑，包含因测试失败“顺手修一下”的情况；以`tools/dev_env.sh`同源清单复核，导航缓存不是唯一来源：

```text
frontend/src/layout/index.vue
frontend/src/layout/components/lay-content/index.vue
frontend/src/layout/components/lay-setting/index.vue
frontend/src/layout/hooks/useDataThemeChange.ts
frontend/src/layout/hooks/useTag.ts
frontend/src/store/modules/app.ts
frontend/src/layout/captureMode.ts
frontend/tests/competitionCaptureMode.test.ts
tools/capture_ai_patrol_gif.py
tools/capture_competition_ai_demos.py
tools/capture_competition_screens.py
tools/capture_four_governance_screens.py
tools/capture_governance_gifs.py
```

冻结这13文件的路径+SHA256及本包相关文件的起始SHA256。已有全局基线不一致时先记录，不覆盖基线掩盖历史差异；本包始末必须一致。不要改`dev_env.sh`来放宽检查。默认不新增菜单、不加重型编辑器、不引入新迁移；实现若确需改变数据库结构，先提交具体差异和必要性，继续其他独立步骤，不自行迁移。

代码包内有独立且不重叠的审查/测试任务时，按仓库协作规则委派可用Luna；明确文件域、禁止生产动作和验收命令。主AI负责整合、复核及最终验收。不可拆或模型不可用时自行完成，不能为委派阻塞。共享README/55/INDEX只有整合者维护。

### 3.3 隔离库与进程生命周期

Windows PowerShell不能直接执行`source`。在Git Bash同一个进程中先进入仓库、`source tools/dev_env.sh`，再运行预检、测试或启动后端，环境变量不会自动传回另一终端。禁止把含密码URL放命令参数、日志或报告。

执行前至少核实：URL目标数据库名精确为`data_asset_test`；现有database_guard通过；使用只读探针核实`current_database()`；确认允许测试清理；查看占用和本地pytest进程。`check_test_environment.py --json`默认主要是环境预检，实际连通探针用其`--probe`；不能只因URL带test字符串就准许TRUNCATE。

所有真实PG测试单进程运行，保留`tests/_run_guard.py` advisory lock。不要同时跑pytest与依赖同一库样本的浏览器，否则autouse TRUNCATE会清掉样本。顺序为：集成测试→演示seed→浏览器→停止本包实例→剩余回归→按该隔离库现行约定恢复样本。如最终测试清库，不能仍声称浏览器演示环境保持可用。

浏览器seed须专属于本包、带唯一前缀、幂等并含测试库硬断言。不得盲跑历史seed：先审阅`seed_platform_rbac.py`及213的seed参数、清理范围、网络副作用，安全时复用函数；更推荐新增本包最小合成seed，不修改历史213证据。审批员A/B只存在隔离库，不改变生产角色。

实例启动必须禁用已有后台调度/自动采集/通知/同步开关，并按当前配置项实际核查；不编造环境变量名。禁止启动会触发生产连接的worker。记录本包PID、端口、构建哈希、前后端基址及清理命令；后台Windows进程隐藏启动。只停止本包进程。

### 3.4 证据、状态与完成门槛

沿用以下四个包目录，各包各一个checkpoint，不改215旧批次的顶层checkpoint：

```text
开发起步包/output_r215/day2_ai_sql_pro/
开发起步包/output_r215/day3_ai_copilot_pro/
开发起步包/output_r215/day4_governance_workbench_pro/
开发起步包/output_r215/day5_cockpit_and_full_closure/
```

每包至少有`checkpoint.json`、`执行报告.md`、`baseline/`、`contracts/`、`tests/`、`browser/`、`screenshots/`、`阶段回执/`、`修改文件SHA256.json`。需要时存脚本于`backend/scripts/`或本包证据目录，禁止根目录临时脚本。若包已有run/checkpoint，先复用，不能再建一份“当前状态总表”。

checkpoint每阶段记录：package_id、合同版本、run_id、stage、status、开始/结束时刻、基线提交及脏文件哈希、完成项、当前等待项、命令/退出码/日志路径、验收样本、阻塞证据与恢复命令、下一步。原子更新；同一事项不能同时DONE和等待。状态使用PENDING/RUNNING/PASS/FAIL/BLOCKED/NOT_RUN/NOT_APPLICABLE，依赖不满足不是SKIP。

报告结论区分LOCAL_VERIFIED、LOCAL_VERIFIED_WITH_EXCEPTIONS、BLOCKED。接口响应、截图、数据回读、测试退出码至少形成两类互证；截图漂亮不等于业务闭环通过。引用历史报告标明日期。每项统计有实际查询/测试回执，不编造测试数、延迟、样本数、覆盖率。

构建预算保持原默认：main JS gzip≤700KiB、graph async≤430KiB、CSS合计≤110KiB。禁止设置更高`BUDGET_*`环境变量或改阈值放行。Day1报告CSS108.6KiB是历史数，仅约1.4KiB余量提示，执行时实际重测。使用pnpm，不运行会全仓改写的lint --fix。

OpenAPI先只读diff，审阅新增/修改路径与schema，旧接口意外变化必须修复；符合本包契约后才能`--update-baseline`。不能先更新基线再声称零漂移。新增端点本就产生预期diff，“零漂移”指零未解释变更和零前端悬空调用。

## 四、PKG-DAY2-PRO：多系统SQL编写、中文语义与推荐工作台

### D2-S0 起步、目录清理与导航任务包

1. 依次切片读INDEX、AGENTS、README对应215/167项、55对应当前行、Day1报告、本合同；核工作区、handoff、保护文件。运行导航`--build`后读00地图和01坑位，不全仓盲读。
2. 执行并保存目录检查JSON。现状基线4E+5W，执行时若改变以实际结果为准，逐项建处置记录。修复88/189/191/218外迁识别，195与191的INDEX断链，216/220/221类别首行。
3. 外迁登记采用有证据的`MIGRATED_EXTERNAL_WHITELIST`：包含编号、原文件/目录、迁出日期、明确目标路径、仓内迁出指引、验证状态。目标根为`E:/三甲复审/6、数管中心三甲数据上报/三甲复审数据接口规范+值域2.3/governance/`，编号资产位于其`编号资产_数据资产迁入/`，output_r189另有对应目录。核对真实文件，不能只看编号存在就认定同号所有配套齐全。
4. 不删除历史登记，不把外迁混入150已删白名单；JSON新增顶层`migrated_external`，保留`stats/findings`等旧输出。E盘不可用时凭仓内有效迁移指引识别“已登记外迁、外部位置待验证”，不可伪装目标已读；无任何迁移证据的新增幽灵仍error。
5. INDEX改指仓内有效迁移说明或明确外部路径，保留历史用途。不把全部历史深层链接机械重写成未经验证的路径。216/220/221仅前置合法类别与必要空行；机械对比原正文字节确认未改。
6. 新增`--pack KEYWORD`及兼容`--json`，保留build/query。任务包含schema_version、生成时间/源码指纹、关键词、路由/权限、API、前后端文件、service/model表、相关测试、必读坑位与来源；JSON机器可读、默认Markdown精简输出，稳定排序、去重、条数/字节上限，未命中明确返回空结果。
7. 导航包不是授权文件：剔除凭据、私有配置、患者材料，不从全仓全文打包。关键词连字符/下划线归一；未知关键词、假仓库`--repo`、过期缓存可测试。至少3项新测试：ai-sql完整映射、value-domains或datasets隔离匹配、空命中/输出预算/稳定性。

完成门槛：目录本包9项清零，`stats.findings.error=0`且这5项warn消失，无新增其他error；导航旧测试和新测试通过；迁移白名单新增测试证明“未登记幽灵仍报错”。其他会话新出现的无关问题单列，不能擅改他人文件，也不能称整个目录已清零。

### D2-S1 后端能力与安全契约

新增核心服务`backend/app/services/ai_sql_enhancer.py`，路由负责参数、权限、调用、信封和审计；避免把所有逻辑继续塞进ai.py。按职责允许小型辅助服务，但不得新造第二套路由体系。

**A. 系统、物理身份和方言。**

- `system_code`默认DATA_CENTER，校验`^[A-Z0-9_]{2,64}$`；`selected_tables`默认空list，最多20，条目有长度/合法表名校验、去重。question仍2—2000并脱敏。允许可选`source_code`，旧调用不必传。
- 从`models/asset_system.py`的AssetSystem/AssetDataSource.db_type解析四方言，统一postgres/postgresql/vastbase、sqlserver/mssql/tsql等别名。Vastbase使用PostgreSQL兼容语法，UI可保留产品说明。
- 无数据源时按原需求兼容Oracle默认，但响应带`dialect_origin=default`及提示；不存在/不可见系统不许伪造默认系统。已登记未知db_type返回可定位“不支持”，不能悄悄当Oracle。
- 同系统多源：选表能唯一解析且源方言一致才继续；跨异构源或SCHEMA.TABLE歧义返回明确候选/422，不能取首行。内部对象键包含system/source/namespace/schema/table，响应保留full_name并补source_code或object_key；旧二段名只在唯一解析时兼容。
- 不能全局修改`build_metadata_index`破坏其他调用者；优先新增作用域索引/安全参数，并对共同调用链回归。同名schema.table不同系统、同系统不同源、PG引号大小写均要覆盖。

**B. 只读扫描与兼容。**

- `_scan_sql_risk(sql_text, dialect="oracle")`保留旧调用方式及dangerous_keywords/big_table_warning/no_filter_warning/blocked等字段，新增`risk_items`。旧无风险返回可能为空dict，增加字段前审阅调用者，避免`if flags`被误当blocked。
- 复用`sql_ast.py`，对单语句SELECT/只读CTE进行结构判断；拦截DML/DDL、写CTE、SELECT INTO、OUTFILE、EXEC/CALL、FOR UPDATE/锁、敏感系统对象探测、多语句、非法/未知语法。不把字符串常量或UPDATED_AT列名误判成UPDATE。风险scanner不承诺能检测所有有副作用的数据库函数，执行安全仍由既有受控通道承担；识别到危险函数时拒绝。
- Oracle11g明细限量用ROWNUM；FETCH FIRST不兼容项passed=false。MSSQL支持TOP(N)或有效OFFSET/FETCH，FETCH须配必要ORDER BY；PG/MySQL支持LIMIT正整数。不能用子查询有LIMIT、LIMIT ALL、TOP100 PERCENT、注释含ROWNUM来认定外层已限量。聚合与明细分开：时间/业务范围充分的聚合不因无ROWNUM被误标为危险写入，但可给性能提示。
- 大表按AST别名/谓词检查有效业务键范围；LAB_RESULT只在SELECT投影写TEST_NO不算受限，`TEST_NO=TEST_NO`不算限定。ROWNUM/TOP/LIMIT只限返回，不证明扫描安全。
- risk_items至少含code/severity/title/detail/passed，若无法确定应有明确unknown状态说明，不能显示绿色通过。error级未通过影响blocked；warning不等同允许执行。语法无法解析为未完成校验，不能降级正则“通过”。
- 所有现有扫描入口（草稿、propose、tool-execute、独立risk-scan）梳理默认行为；新增可选dialect/system/source参数向后兼容，不能只改generate导致编辑后扫描仍默认Oracle。

**C. 中文上下文和预算。**

- 选中表+正式一跳闭包按完整物理身份读取AssetTable/AssetColumn；保留schema_name/table_name/columns，新增table_name_cn/domain/pk/column_labels，必要时紧凑column_types。主键综合已有pk与is_pk，冲突不猜。
- question传给构建器用于相关性；优先保留PK、JOIN列、相关值域列、问题命中列。column_labels只含仍在columns中的字段。无中文注释留空或英文回退，不虚构中文含义。
- 仍只注入正式且状态合格、端点身份可解析、两侧列存在的JOIN和confirmed且无未裁决冲突值域。复合键不拆。当前源码对包含PATIENT_ID的关系全局要求PATIENT_ID+VISIT_ID，可能误杀EXAM_NO关联或合法患者级关联；按明确的住院就诊粒度应用组合键规则，不能对所有系统/关系生搬HIS主键。
- 精确UTF-8序列化计量：配置上限是完整prompt(user_text)预算，不是context单体；预留固定说明、脱敏问题、重试后缀及payload_bytes自身。返回payload_bytes须含最终字段，不能先计量再补字段形成偏差。
- 裁剪顺序：非关键中文标签→低相关值域→非关键普通列→非必需闭包对象及其完整相关关系。PK/有效JOIN字段保持，不能保留断裂JOIN或已裁表值域；记录truncated、dropped_counts/reasons。不可满足的最小关键上下文明确422，不以“绝不报错”迫使超预算或静默丢关键条件。

**D. 推荐、预览与生成响应。**

新增`POST /api/v1/ai/ai-sql/recommend-tables`，权限ai.context.read，输入question/system_code/可选source_code/limit(1—20,默认8)。question脱敏后做中文业务词和英文标识符匹配；字段名/中文表名/域/confirmed值域解释均可加分，同义词有可审阅小词表，不能拿码值频率当业务权威。

先SQL按系统/源筛元数据，用有限候选集或经权限隔离的可失效缓存批量读列/正式关系；禁止全平台每次逐表N+1读取。排序稳定，score是相关性分数，不显示“正确率99%”。每个match_reason能追溯真实表/字段/值域/关系。

EXAM_REPORT桥接EXAM_MASTER只能由当前同源正式有效关系补齐，证据缺失则返回提示，不硬造JOIN。推荐无结果返回空，不随机选表。自动选Top5包含必要桥接表并计入上限，不能Top5后无限追加。

推荐响应保留原稿recommended_tables结构，补充source_code/object_key、方言来源、桥接依据；pk/bridge_relations/pitfall_hints均来自当前证据。坑位按system/source/schema/table/column匹配，不能给所有厂商同名OPERATION都贴HIS事实。

新增`POST /api/v1/ai/ai-sql/preview-context`，与generate共用请求校验、解析/自动选表、上下文预算和context_details构造；只做平台元数据预览，不调用模型。返回`engine_mode="context_preview"`、`executed=false`、`auto_selected_tables`、context_digest/details和可选sql_skeleton。

骨架只能使用已有表列及完整JOIN；缺时间字段、过滤口径或权威值域时列missing_requirements，骨架有TODO并明确不可提交。不能假装满足业务问题，不能当模型生成成功写历史或计数。模型503时保留预览，页面提示可继续查看依据；generate真实失败仍按现有503/502分类，不吞错返回假sql。

generate保留sql/risk/dialect/executed/context_digest；新增auto_selected_tables（实际解析后的选表）、context_details.auto_selected/tables_detail/relations_detail/value_domains_detail/pitfall_warnings。details必须来自本次最终注入上下文，若展示额外目录信息明确“未注入”；防止页面展示的码值与模型收到的不同。关系详情补from_columns/to_columns以显示JOIN三要素。

坑位规则不在生产运行时强依赖gitignored的`tools/.cache/ai_nav`文件。从AGENTS事实生成/维护可部署的小型脱敏规则资产或既有平台陷阱值域，带来源日期和适用源身份；导航摘要仅作为开发核对来源。离院方式4/5等提示不替代其他系统confirmed值域。

保留本人生成历史、问题清洗、一次受控重试与executed=false，审计记录实际system/source/dialect/选表及摘要。不得记录模型think、密钥、原始敏感问题或完整prompt到普通日志。

### D2-S2 前端完整工作流

1. 主页面保持编排，拆`TableRecommendPanel.vue`、`SqlContextInspector.vue`、`SqlRiskChecklist.vue`等；扩展asset.ts类型，方言用联合类型，新增端点请求/响应显式类型，避免新增any。修正`useRouter()`在事件回调内调用的问题，统一setup获取实例。
2. 系统下拉用listSystems，不额外请求需更高管理权限的连接详情来猜方言；从后端可读元数据/preview返回解析结果。多源歧义时给用户可读选择，不暴露凭据/地址。切换系统立即清空选表/推荐/生成结果/预览及当前风险状态，旧请求迟到响应不得覆盖新系统，使用请求序号或取消控制。
3. 六场景芯片保留：离院方式、急诊手术、影像患者关联、检验危急值限定、门诊疾病谱前十、住院费用分类。填入问题而非硬编码SQL；当前系统缺对应资产时提示需切系统/无匹配，不跨库偷偷补表。
4. 空选表允许“智能选表并生成”；有选表显示“按已选表生成”。另有独立推荐按钮及推荐卡多选/全选/移除，推荐理由可展开，20表上限前后端一致。推荐、预览、生成有独立loading/error/empty；无结果可手动选表。
5. Inspector显示表中文名/PK，JOIN图卡、已注入值域表、医院坑位三个Tab；空关系/未确认值域明确空态。风险逐条展示，不再JSON.stringify裸渲染；按钮和状态依据实际blocked，不用对象非空判断。
6. SQL textarea轻量编辑：修改任意字符即标记“已修改，待重新检查”，旧risk失效；复检携当前dialect。复检失败或未完成时不得以旧绿勾送审。复制可保留原文，但危险/未检查SQL的带入查询中心及提草稿禁用或按现有明确拒绝规则处理，不能显示“安全可执行”。
7. “带入查询中心”只预填、不自动提交；升级`queryDraftHandoff.ts`及接收端/相关测试，保留随机URL令牌、TTL、登出清理、一次消费、刷新失效与未保存草稿冲突处理。交接实际system/source/实际选表/编辑SQL，不能再固定DATA_CENTER。
8. “存为AI草稿”复用propose-sql；先核现有session建立、所需权限和请求结构，不直接调用execute；禁用时说明缺失条件。提草稿不是审批通过，页面区分两者。
9. 历史增系统/方言/回填重用。历史只保存脱敏摘要，不能声称恢复原问题全文；标注“脱敏摘要”，旧历史缺系统/方言按原Oracle历史兼容，不猜新源。历史回填先核可见系统，清除旧结果，不自动请求生成。

### D2-S3 真实PG集成与安全用例

新建`backend/tests/test_ai_sql_pro_day2.py`，真实data_asset_test做结构资产写入/查询，不是连Oracle/MSSQL业务库。四方言是元数据解析/SQL静态契约验收，不宣称四种数据库均已实连执行。模型用Mock验证真实prompt，不执行模型SQL。

至少覆盖下面24项独立场景；参数化可增加，但不以重复断言凑数：

| 编号 | 必测结果 |
|---|---|
| D2-01—04 | Oracle、MSSQL、PG/Vastbase、MySQL解析与外层限量；缺源默认带告警 |
| D2-05 | 多系统同名表/同系统不同源歧义不串列、不串值域 |
| D2-06 | 无效system/不支持方言/畸形选表明确拒绝 |
| D2-07—08 | 中文离院含义命中正确表列；pending/conflicted不作权威注入 |
| D2-09—10 | EXAM_REPORT补桥接、缺正式桥接时不伪造 |
| D2-11 | 住院组合键完整；合法患者级/EXAM_NO关系不误杀 |
| D2-12 | candidate与不合格关系不进生成JOIN |
| D2-13 | 空选表自动Top5，前后端响应实际选择可追溯 |
| D2-14 | 完整prompt含中文/PK/关系且每次尝试UTF-8字节不超配置 |
| D2-15 | 300列宽表+长中文预算裁剪，关键列保留，无悬空引用 |
| D2-16 | 极小预算明确422而非超限/500 |
| D2-17 | preview不调用LLM/源连接器，骨架未完成不能送审 |
| D2-18 | 模型断网/截断/无SQL各有真错误，预览仍可用 |
| D2-19 | DML、写CTE、SELECT INTO、EXEC、锁、多语句拒绝 |
| D2-20 | 字符串危险词/UPDATED_AT不误杀，解析失败不放行 |
| D2-21 | 大表投影键/恒真谓词/嵌套LIMIT不冒充有效约束 |
| D2-22 | recommend/preview/generate无权限标准403；本人历史隔离 |
| D2-23 | generate/propose调用链无业务源执行且executed=false |
| D2-24 | 旧请求、旧返回字段和默认Oracle扫描兼容 |

运行现有`test_ai_sql_generate.py`、`test_ai_sql_context.py`、相关value_domain_injection/plan144解析门禁。因拆服务导致源码字符串测试过时，可改为更强的行为测试并说明原因；保留只读/权限/不执行断言，不能要求旧“固定DATA_CENTER”的测试原样通过又同时要求多系统。

### D2-S4 前端与真实浏览器

新增`frontend/tests/aiSqlProDay2.test.ts`至少8个行为测试，覆盖系统切换清理与竞态、空选表推荐、推荐选择、风险展示、编辑失效/复检、模型错误保留预览、历史兼容、交接实际源。优先挂载组件/模拟事件，不以全文包含某字符串替代交互验收。

运行typecheck、全量vitest、build三预算。启动隔离后端与生产构建preview；浏览器双视口1600×900/1366×768，至少6张截图，并为每视口跑完整核心流程：登录→场景芯片→推荐/选表→预览三Tab→生成成功→编辑复检→查询中心预填→返回切系统→模型不可用仍预览。

生成成功使用本地可识别测试模型替身/测试专用依赖注入，记录engine_mode与网络目标；禁止改生产配置放开任意host。替身验证HTTP链路和页面，不冒充院内真实模型验收。403/模型失败作为独立预期负例，日志注明；正常流程console.error/pageerror零、无意外失败请求、documentElement不横向溢出，SQL长行在局部容器滚动。

### D2-S5 回归与工程检查

收集后运行AI/上下文/query/security_audit/permissions相关影响域，`-k`只是起点，保存实际收集nodeid/数量，确认至少含Day2新增、既有AI SQL、plan144安全解析/对象身份、值域注入、查询中心交接相关测试。不要只凭关键词命令就说“数百例全部覆盖”。运行目录检查、迁移追踪、OpenAPI预期diff与前端调用核对、导航重建/pack冒烟、修改域ruff。

### D2-S6 交付与Day3门槛

报告列出3个AI SQL端点（旧generate增强+新增recommend/preview）、扫描接口增量、默认/歧义策略、预算实测、测试/截图、实际更改文件和SHA256、遗留及恢复命令。目录已清、四方言静态扫描/推荐/中文上下文/预览/编辑复检/真实浏览器均通过才LOCAL_VERIFIED。交给Day3的产物是作用域身份解析器、方言解析、可部署坑位资产、推荐和上下文构建器；不重复复制。

## 五、PKG-DAY3-PRO：资产工具读取、最短关联路径与问答助手

依赖：Day2身份/方言/上下文契约已稳定且有回执。Day2受阻时可做Day3算法纯逻辑准备，但不能宣称跨页全链验收通过。

### D3-S0 速查、能力与权限盘点

运行pack ai-sql/graph/value-domains，读Day2合同差异与checkpoint。盘点AVAILABLE_TOOLS及其重复注册项、现有路径/权限/副作用，写`contracts/tool_capability_matrix.json`：工具名、是否本包只读可分发、调用服务、返回上限、对象可读策略、权限、审计事件、拒绝理由。

新建`ai_tool_dispatcher.py`、`ai_asset_copilot.py`；必要时纯图算法单独文件。不要把“消灭unsupported”当作绕过执行权限的理由。

### D3-S1 只读工具与BFS/问答

**工具分发。** 本包补齐search_tables/get_table_schema/get_relations/get_path/search_columns/get_graph/get_graph_neighbors/get_system_context/list_value_domains，并新增search_value_domains/search_recipes；其余读取工具可复用已有安全service接入，但必须列入审计过的显式白名单。未知/未接入工具返回结构化not_supported说明，不返回假成功。

`propose_sql`、`submit_feedback`、`execute_approved_sql`、`execute_data_product`及其他写入/执行能力不在只读dispatcher开放，仍走原独立权限和审批通道；只读权限调用不得executed=true。不能让模型指定任意URL/方法、任意函数名或动态eval。成功的元数据读取可沿旧工具协议executed=true，另注明data_access=metadata_only，与SQL执行含义区分。

各工具保留/核实底层权限与对象范围，不以ai.context.read代替全部查询资产/指标全文权限。所有对象列表先按现有可读策略构造，再filter_ai_readable；无旗标即fail-closed，不能统一补True或新建迁移字段蒙混。当前表资产没有ai_readable物理列，必须写明映射来源、结构可读和数据访问的区别、不可见对象测试方式。无法合法映射对象时返回不可读/证据缺失，不直接读源库。

裸TABLE只在当前system/source可唯一解析时接受；否则返回候选供选。所有table/column/value_domain/recipe及关联端点均完整身份绑定。列表有分页/limit、总响应预算和截断提示；search_recipes只读已允许AI读取的配方，不泄露未经授权SQL全文。元数据查询批量读取，避免N+1。

**最短路径。** get_path最多4跳，最多3条等长最短路径；为节点/边/队列/处理时间设预算，响应truncated。基于正式有效边先BFS，未找到再在用户显式允许candidate的模式下找候选，不默认为业务真值。候选路径与正式路径分组，engine不自动写关系、不自动批准。

图去重、多重边、方向、环、起终同表、歧义端点、不连通必须定义。BFS可按无向可达性找路，但SQL生成必须保留原LEFT/RIGHT/INNER方向、业务条件及组合键配对，不能把无向图直接译为INNER JOIN。JOIN alias重映射复用AST/明确字段映射，不用全局字符串替换。无法安全表达的边只展示证据并说明，不能生成看似可执行的片段。

路径每跳包含物理端点、from_columns/to_columns、join_condition、cardinality、关系id/层/验证状态、组合键/放大风险；没有合法两侧列和条件的边不能用于SQL片段。跨系统/跨源路径可作概念关联展示，但默认不生成单库SQL，不假设DBLINK可用。

**问答。** 新增`POST /api/v1/ai/ask-asset`，权限ai.context.read，请求question/system/source/context_table/from_table/to_table可选参数，匹配不到系统或表时提供澄清候选。返回answer_markdown/engine_mode/matched_tables/join_paths/matched_columns/value_domains/recipes/pitfalls/join_sql_snippet/suggested_questions，并有证据引用id和截断说明。

本地确定性引擎先检索并组织回答，pending/conflicted可在解释卡展示但明确未确认，不当作SQL过滤条件权威；confirmed仍排除未裁决冲突。模型是可选润色，不因配置缺失、网络失败/超时或非法模型输出让本地证据失效。此类LLM故障返回200+local_knowledge_engine及温和降级说明；认证失败/非法参数/数据库故障仍是真403/422/5xx，不能一律吞异常返回200。

模型输入<min(20000字节,当前配置减前缀余量)，只含脱敏证据；模型新增表/码值/关系无法在证据定位时不得呈现为事实，回退本地回答。检索材料和模型输出视为不可信文本，不允许其修改工具权限或触发调用。静态本院规则带适用源，不把FXHIS事实泛化全系统。

审计记录读取工具、检索/问答结果规模、engine_mode、用户和摘要，禁止记录患者信息。建议分别用tool_name=ai_asset_ask/tool_dispatch标记，问答降级也是一次问答，Day5避免把它重复计入SQL生成次数。

### D3-S2 前端专页与跨页抽屉

新增`ReAiCopilotDrawer`及内部组件，SQL页segmented切换“SQL智能编写/查表·寻径·问口径”，复用现有路由，`?mode=copilot`只传模式。表目录、表详情、值域页头actions加受权限控制按钮，不改13保护文件和菜单计数。

双模式包括业务问题芯片、可追溯表列卡、confirmed/pending/conflicted标记、路径链图、复制JOIN与带入SQL。用轻量组件/CSS画链，不为短路径引入G6副本或大型图包。Markdown禁任意HTML、危险链接与脚本，复用现有安全渲染组件。

当前表上下文含完整system/source/schema/table；抽屉关闭/换表取消或忽略过期请求，不把上张表结果带到下张。受限对象不显示“直达详情”漏数据。

Copilot→SQL交接建议复用内存Pinia：只传模式或随机交接id到URL，不放SQL/问题全文；保持TTL/登出清理/目标草稿冲突处理。candidate路径带入时显著警告，Day2生成上下文仍不得自动采用候选JOIN。路径超过选表上限明确提示。所有跳转用真实路由，不手工拼出无system/source的歧义表链接。

### D3-S3 真实PG与算法测试

新增`test_ai_copilot_and_tools_day3.py`至少20项覆盖：安全工具逐个成功和分页、执行工具只读拒绝、审计回读、无权限403、不可读对象过滤、歧义表、同名跨源、1/2/3/4跳、环/起终相同/不连通、3条等长路径上限、正式优先、候选显式标记、组合键和LEFT方向保留、跨源仅概念路径、confirmed与冲突区分、LLM成功/断网/超时/未配置、未知事实模型回答回退、输入注入/Markdown安全。3跳测试构造4节点。

算法可另有纯逻辑测试，但接口/SQLAlchemy/权限/审计至少在真实隔离PG运行。spy断言源库连接器与SQL执行入口零调用，不用前端mock代替后端测试。

### D3-S4 构建与双视口浏览器

新增前端至少8个行为测试。双视口真实流程：SQL页mode=copilot→两表寻径→看逐跳列/条件/候选警告→复制→带入SQL实际选表→目录抽屉→表详情上下文→值域页问口径→模型离线回答。至少6张关键截图、正常流程无意外console/pageerror/横向溢出；另测无权限按钮和403。

### D3-S5 回归与自检

覆盖Day2全相关域、tool-execute、AI上下文、图/关系、表列/值域、配方权限、安全审计及前端交接。保存实际收集清单。审阅OpenAPI新增ask-asset及工具schema变化后更新基线，菜单契约、导航pack、目录与迁移检查通过。

### D3-S6 交付

交付工具能力矩阵、路径语义/预算、只读拒绝清单、engine_mode故障分类、LLM证据约束、接口示例与回执。离线成功不等于真实院内模型在线验证；两者分别报告。Day4仅依赖Day2导航，Day5快启矩阵依赖本包页面实际可用。

## 六、PKG-DAY4-PRO：分类SQL分页与三类治理快审工作台

本包实现供人工使用的审批能力；只在隔离库演练治理终态，绝不实际审批平台生产候选。零新Alembic迁移。大文件新增组件和service，不向catalog/value-domains/relation-review主文件继续堆核心逻辑。

### D4-S0 状态机与真实证据字段盘点

导航pack datasets/value-domains/relation-review，读取datasets.py分类创建/列表/审批、value_domains.py单条确认/resolve-conflict、relation_reviews.py及relation_review_service.py。冻结权限、状态、proposal_hash、active换绑、拒绝审计、确认版本、关系approved≠formal契约。

检查分类候选生成器及当前存量evidence形状。原稿6,424/262,841/约27万是历史数量，本包不能硬编码到接口、UI和测试真值。样本不足时以合成数据验证分类表达式；真实生产存量字段覆盖率未核实须标待验证。

### D4-S1 分类分页、统计和独立批审

**分页。** 旧GET classifications不传新模式保持data:list、默认limit200，上限500；所有object_type/include_pending及新status/label_source/protection_level/match_mode/keyword在SQL WHERE执行，稳定order_by(id desc)后offset/limit。新工作台显式`paged=true`返回data:{items,total,limit,offset}，或采用同等清晰独立兼容接口；在contracts定版一种，不让客户端猜list还是dict。total复用相同WHERE不含limit。

keyword参数化匹配object_ref/物理键可读字段，不拼SQL；物理键JSONB处理按实际PG表达式。status与label_source是两个维度，candidate不等于pending_approval，active也不等于confirmed。

**规则命中。** 定义共享SQL表达式区分rule_matched/undecided/unknown：以已有evidence明确规则/名称/注释命中信号为据；no_rule_hit或suggestion_level=undecided为兜底；字段缺失/畸形且无依据列unknown，不能一概算真命中。只有保护级P4不能证明规则命中。生成器CSV的reasons不保证已经导入数据库evidence，必须核对导入链路，不臆造JSON路径。

**summary。** `GET classifications/summary`权限ds.read，返回当前有效分类对象数、confirmed、pending_approval、rule_matched_candidates、undecided_candidates、unknown_candidates及等级/系统/规则类别分组。按物理对象与版本定义去重口径，superseded/retired不计当前；不同维度可能重叠须写明，不做假加总。表格和summary复用相同筛选/规则表达式，分组空值有稳定unknown桶。

**批提案。** 新增`POST classifications/batch-propose`权限ds.classification.manage，每批1—100且ID去重。请求每项candidate_id、expected_active_version、expected_candidate_version或等价当前快照、人工确认标签/理由。读取当前候选并校验对象/标签/版本，创建独立pending_approval提案+proposal_hash+GovernChangeRequest，不能原地把candidate改confirmed。

新候选转正批量流程一律需独立审批，包括“当前无active/按旧needs判断无需审批”场景。保留旧单条接口原合同，但抽取共享校验/换绑service并在batch路径显式force_review；不能悄改全系统单条策略，也不能循环调用内部commit的路由函数造成半批成功。candidate不能覆盖已有confirmed。

**批审批。** `POST classifications/batch-review`权限ds.classification.review，1—100项包含proposal_id/expected_version/proposal_hash、decision approve|reject、reason。本包默认采用全批预检、单事务全有或全无：混入自审→整批403，任何过期/hash/CAS冲突→整批409并列item错误，无条目部分转正。若产品确需逐项模式，须另行设计显式mode/结果/事务，不能悄然转换。

职责分离按真实principal，不能信body作者；拒绝审计独立事务提交，主体事务rollback后记录仍在。按稳定对象顺序加锁；再次验证提案行及当前active，防两个审批员同时通过/两份pending变双active；审批成功active+confirmed，旧active superseded、撤销传播和变更申请状态同一事务维护，拒绝按既有retired语义。授权/审计异常不可“忽略后成功”。

**前端。** 新建ClassificationSmartWorkbench，展示已确认/待审/规则命中/未决/证据不足，分页/搜索/多选，待我审批由后端排除本人、支持权限。选中后改筛选/翻页/更新版本明确清空或管理选择，展示实际项数、保护级变化和风险；提交按钮只有真实人工点击，失败保留当前筛选与item原因，成功刷新summary与list。

### D4-S2 值域字段聚类与冲突裁决

新增`GET /api/v1/value-domains/column-groups`，权限value_domain.read；完整键(system/source/schema/table/column)分组，支持冲突优先/待审优先、系统/源/表列搜索、稳定分页、total。聚合先主表计数，再批量聚合证据，避免证据join使pending/confirmed数量翻倍；证据类型distinct，采样量不可将多次重叠采样简单相加称“唯一患者/总样本”，返回每来源sample_count与采样时间或明确累计观测口径。

字段详情沿用现有详情/列表接口或新增有限分页详情，不能默认把成千码值全部塞一次响应。只展示脱敏引用，证据文本可含敏感内容须清洗。

新增`POST /value-domains/batch-confirm`，权限value_domain.confirm，1—200去重ID，理由必填，复用确认前冲突检查、版本快照和审计。采用全批预检+单事务；任一conflicted整批409并返回冲突id，UI指导取消该项或先裁决，禁止“部分已确认”而页面只显示失败。已confirmed同义条目按明确幂等no_change；deprecated拒绝；加锁或等价CAS防确认与新冲突并发。

新增ValueDomainColumnCluster与冲突对比抽屉，左字段右枚举/证据，明示confirmed/pending/conflicted。整组确认依然有人工确认、上限和选择项，不默认全库确认。resolve-conflict仍走现有权限接口，采纳含义并解除冲突不等于已经confirmed；后续确认步骤不能省略。没有两来源证据时不造对比列。VALID_SOURCE_TYPES保持现有枚举。

静态`/column-groups`路由必须注册在`/{domain_id}`之前，防字符串被当整数校验；同类所有新增静态路由都做该检查。

### D4-S3 关系风险分桶与防误转正

新增共享风险解析器；`GET /relation-reviews/risk-buckets`以及list_reviews bucket=safe|caution|risk共用谓词，统计与列表一致，分页前过滤。review_note/source_evidence可能结构化或旧字符串，按真实格式解析；未知格式归caution/证据不足，不能因字符串里有“pass”就safe。

safe须有可核实端点、有效完整列映射、正样本验证且无重复风险；caution包括zero_sample、仅静态提取、待验证、证据缺失；risk包括dup_both_sides、列缺失、源歧义，优先级risk>caution>safe。返回risk_warnings及对应证据引用，不把confidence A自动判safe。

前端RelationRiskBucketBar及行警告，三色统计可点击过滤。后台approve与batch_review同样调用风险service，防绕过UI；缺列/身份不明的无效关系硬拒绝。zero_sample/dup_both_sides不允许自动进入formal可用池，保留现有人工批准仅留草稿复核/候选的语义；若允许带风险确认的参考批准，必须require risk_ack+reason并留审计，且formal仍不提升。不能仅弹一次确认框就宣称风险已消失。

原有“链接已存在formal、防重复candidate、跨源证据要求”完整保留。展示approved是治理审批结果，formal是关系层，verified是验证事实，三者不互相伪造。

### D4-S4 真实PG与职责分离对抗

新增`test_governance_workbench_pro_day4.py`至少22个高价值场景，最低矩阵：

1. ≥350条分类记录，前250条干扰项、后100条目标，SQL过滤正确返回后段；总数/分页无重复无漏；include_pending/多筛选及旧list兼容。
2. rule_matched/undecided/unknown的JSON各种形状、缺字段、no_rule_hit、P4反例，列表/summary同口径，历史版本不膨胀。
3. A提案→A自审403且独立拒绝审计留存→B批准active+confirmed；无active候选仍pending。
4. 100上限、重复ID、混合本人项全批拒绝无部分写入、hash失效、active版本漂移、重复提交、两个审批员/并发提案CAS冲突、非法标签、candidate不覆盖confirmed。
5. 值域一列多证据不放大计数、完整源键隔离、batch-confirm正常/冲突整批回滚/版本快照/权限不足/resolve后再confirm/并发冲突。
6. 三桶及优先级、未知证据不safe、zero_sample/dup_both_sides护栏；API绕过前端仍受控；approved不变formal；缺列/歧义硬拒绝。

并发用受控两个独立DB session在同一个pytest进程验证，不启动两份会TRUNCATE的pytest。所需样本都是合成元数据，不需灌生产27万条。350条只能证明分页正确；性能另用可清理的规模化fixture记录SQL查询次数/计划/耗时，不声称已达生产规模性能指标。

### D4-S5 前端、浏览器与回归

前端至少9个行为测试，覆盖三工作台过滤/分页/多选权限/冲突/自审/批次失败。运行typecheck/vitest/build，双视口登录A/B实测：分类提案与独立审批、本人拒绝；值域冲突比较/裁决/确认；关系风险过滤与禁止误转正。至少8张截图，且每个工作台每视口至少有一张非空状态；另外记录关键审批前后数据库回读，不能只拍统计卡。

运行plan193/plan193_db、adversarial、plan127_relation_review、security_audit、plan210现存目标、全部值域与关系审批相关测试；按文件列表避免PowerShell通配路径失效。负例403/409作为预期网络事件另存，正常浏览器场景无意外console/pageerror/溢出。

### D4-S6 交付

报告明确分页兼容模式、规则命中/unknown口径、全批事务策略、职责分离/并发/拒绝审计证据、风险桶逻辑和API契约。确认未运行生产确认/审批/迁移。交给Day5的是共享summary聚合和筛选参数，不复制一套统计SQL；README/55仅更新本包状态。

## 七、PKG-DAY5-PRO：三服务拆分、治理驾驶舱与全量验收

依赖Day2—Day4的最终契约/证据。前包未完成时可先做独立拆分，但驾驶舱不能假造接口统计或把缺少能力显示已启用。全套最终LOCAL_VERIFIED必须前包关键门槛均满足。

### D5-S0 基线与符号引用扫描

运行导航build/pack相关域，冻结三服务源码、import依赖、公开符号和真实行数。只读扫描`backend/app`和`backend/tests`：from/import别名、模块属性访问、monkeypatch.setattr字符串/对象形式、patch.object、动态导入及默认参数捕获。保存`baseline/s0_symbol_and_monkeypatch_refs.json`，列可解析引用和无法静态解析点，不能说一次rg覆盖所有动态调用。

先运行各服务现有影响域测试建立基线，并确认无真实源连接。对外调用路径/函数签名/类对象、测试patch靶点/运行时globals、事务边界、白名单/审批/审计、异常与返回结构全部列为不变契约。

### D5-S1 三服务逐个拆分、逐个回归

顺序：quality_execution_service → jhemr_identity_adapter → identity_sync_orchestrator。每个完成局部回归再动下一个，不同时大搬三文件。

| 服务 | 拆分建议 | 门面目标与验证 |
|---|---|---|
| quality_execution_service | quality_execution_parts：预算/规则运行/观测持久化/调度状态编排 | 原文件目标≤750行；quality/plan207相关行为与安全测试全过 |
| jhemr_identity_adapter | jhemr_identity_parts：受控读取计划/比对纯计算/动作与回读构造 | 原文件目标≤750行；jhemr/plan156/identity相关全过 |
| identity_sync_orchestrator | identity_sync_parts：采集聚合/差异分类/审批执行编排 | 原文件目标≤850行；identity/plan186/plan200及全部消费者全过 |

行数是可读性目标，不能用压行、删注释/校验、动态exec整段加载、把代码塞单一大parts文件来达标。因保护patch靶点必须略超目标时详细列保留符号和原因，判WITH_EXCEPTIONS，不能为凑行数破坏兼容。

保留稳定门面和显式兼容转发。被patch的符号必须在调用时仍从原模块命名空间解析，单纯`from child import helper`重导出不能保证内部child调用受patch影响。优先依赖注入或门面传入明确回调；确需运行时读取门面命名空间时局部实现、解释循环导入控制，不造通用魔术代理。

类不能拆成两个同名不同身份对象，不能改变ORM/session/连接关闭归属或函数默认值绑定时机。纯计算优先搬，源端执行和审批关键编排尽量留门面；拆分不新增能力、不改白名单、不扩大连接权限。适配器集成测试用已有fake连接/合成回执，真实PG验证平台审计/状态；本包不以“真实验证”为由连医院业务源。

每次迁移记录符号映射、前后patch对抗结果和修改文件；增加确有必要的旧模块patch能影响新调用链测试。所有新增parts通过ruff，原门面无新增告警。若触及与本包无关现有失败，保留基线证据，不全仓顺手修。

### D5-S2 驾驶舱后端统计与前端

实际入口`backend/app/api/v1/tables.py::dashboard_summary`，统计逻辑拆service，旧响应字段和权限不变，新增ai_governance_pulse。不要从systems目录新造同路径路由。

先定义统计字典：SQL只计成功ai_sql_generate事件；ask_asset按Day3明确事件；tool_calls说明是否含问答子调用；AI质控根据实际模型/状态表确认，不能假设一定有名为AiQualityJob的模型；质量问题open/resolved按真实状态枚举。分别计指标，不把有重叠计数加为“总效益”。不以历史样本累计次数等同真实人次。

governance_progress复用Day4规则口径：value_domains confirmed/pending/conflicted（conflicted为交叉维度须说明）；relations formal/candidate/pending_reviews（review与asset不重复加总）；classifications confirmed/pending_approval/rule_matched/undecided/unknown；quality_issues状态统计。每个进度条分母明示，0分母显示暂无数据，不显示100%；候选不当已完成。

**降级必须真实。** 子指标失败用null/available=false+简短状态，不能异常全返回0造成“没有待办”；真实空库为0+available=true。PG SQL异常后事务会abort，不能try/except后在同一失效session继续查询；使用适当savepoint/独立只读事务或统一预检，故障隔离需测试。

控制新增SQL数量，优先条件聚合和批量统计，限定statement timeout与响应预算，记录同一隔离实例前后查询次数/p50/p95，不固定宣称毫秒级。未授权角色不获超范围统计；整页原四态保持，不让新增卡失败遮住已有正常KPI。

新增`welcome/components/AiGovernancePulseSection.vue`，复用现有视觉体系，四入口：AI SQL、Copilot、AI质控、图谱；真实调用徽标与权限控制。治理待办直达Day4筛选参数，目标页面实际消费、合法校验并清理过期参数。路由权限不满足不显示可点击入口，不能显示未实现功能虚假累计数。

不改`workbench/index.vue`首屏最多2业务请求契约；welcome复用summary扩展，子组件不额外发4个统计请求。保留`uiReview20261024Welcome.test.ts`关于加载中/失败/空数据/正常四态，新增部分再有自身可用/不可用状态。计数来自后端，不从mock或固定常量写入生产UI。

### D5-S3 专项前后端验收

新增前端至少6项行为测试：原四态、扩展字段缺失兼容、子指标不可用、0分母、权限入口、筛选跳转、无新增首屏请求。后端测试实际统计口径/重叠维度/历史版本去重/空库/单指标失败后的事务可用/低权限/SQL数量。执行全部前端typecheck/vitest/build，并记录最终三预算实值。

### D5-S4 真实浏览器黄金巡检

隔离seed按Day2—4本包合成数据和审批身份准备，不把生产真实数据克隆进演示。双视口路线：登录→welcome正常与可控故障状态→四快启→AI推荐/预览/Copilot寻径→三个治理待办筛选→关系图谱→调度看板。至少10张截图且两视口都覆盖主路线，保存每页正文状态、URL、请求、console/pageerror、溢出检查与构建哈希。

首页统计需与同批隔离库聚合回读一致；权限隐藏与职责分离仍测负例。所有负例单列，不用无条件忽略console.error“实现零错误”。无真实院内LLM/Neo4j时用既有合法降级并真实标注，不能伪造在线成功。

### D5-S5 单进程后端全量与工程收官

核测试库身份、占用与进程，停止本包浏览器/后端对共享样本依赖后，执行完整`backend/.venv/Scripts/python.exe -m pytest tests/ -q`，单进程完整跑完，保存收集数、通过/失败/跳过、耗时、完整日志。不得加-k删减，不新增skip/xfail隐藏失败，不因为预计1小时就改为子集。

如失败由本套引入，修复后局部复验，再对最终候选完整重跑全量。若证据证明是原有或环境失败，分别记PRE_EXISTING_FAILURE/ENVIRONMENT_BLOCKED；证据不充分记UNATTRIBUTED_FAILURE，不能拿Day1通过数覆盖。未达到0 failed时全套只能WITH_EXCEPTIONS或BLOCKED，不能称终极验收全绿。

工程检查：目录0error及本包warn清理、迁移追踪、OpenAPI审阅后更新基线、修改域ruff、导航build/各pack冒烟、前端调用路径零悬空、13保护文件始末哈希一致。性能巡检先读perf_patrol.py的参数，必须显式指向本地隔离实例；其默认若指生产不能直接运行。原测试总数“2000+”“380+”均只作历史参考，实际以本次收集为准。

全量后如约定需恢复测试样本，使用当前已核实恢复脚本/本包seed；不照抄dev_env末尾历史import170命令，不覆盖其他会话状态。恢复是否成功单列，不能混为测试通过。

### D5-S6 总交接与提交建议

在原Day5目录产出执行报告：四包能力实现/证据索引、各阶段真实用时、端点/兼容变化、前后端最终结果及跳过原因、三预算、三服务实际前后行数/符号映射/patch验证、权限与事务对抗、截图/网络/数据回读、已完成与未验证、运行进程与恢复命令。

Day1仅引用2026-11-09历史成果及证据，不重算其通过数。当前没有生产发布授权，报告明确本地隔离验收边界；生产验证另行取得具体批准，不把LOCAL_VERIFIED写PROD_VERIFIED。

可给出本地分域commit建议，但默认不执行。仅列本包明确新增/修改文件，逐路径核基线与他人未提交修改；共享脏文件需人工审阅hunk。禁止建议`git add backend frontend tools`等目录级混合暂存，未跟踪不等于本包新建。建议按工具/AI/治理/驾驶舱重构拆分，敏感目录/证据中的凭据永不提交。

最后同步原包checkpoint完成项与等待项、README目录和55当前批次，INDEX只补路由；释放claim。报告和证据缺失的事项保持待核，不推断完成。

## 八、执行文件域与验收命令补充

### 8.1 建议编辑范围（按实际依赖先claim再扩围）

| 包 | 主要文件/目录 | 只在必要时扩围 |
|---|---|---|
| Day2 | tools/ai_navigator.py、check_doc_index.py及各自tests；216/220/221首行；ai.py、ai_context_builder.py、新ai_sql_enhancer及规则资产；asset.ts、ai-sql页面/components；AI SQL测试 | queryDraftHandoff及查询中心接收端/测试；sql_ast仅确有缺口；共享README/55/INDEX由整合者 |
| Day3 | ai.py接线、新dispatcher/copilot/路径service、相关测试；ReAiCopilotDrawer、SQL页、表目录/详情/值域页actions、API/store | 现有权限/对象身份/配方读取service只做安全必要适配，不改生产权限配置 |
| Day4 | datasets/value_domains/relation_reviews路由、新共享治理service；三个页面子组件/API/测试 | relation_review_service、分类安全/撤销service，仅为复用状态机，不改终态政策 |
| Day5 | 三原服务及各parts/测试；tables.py汇总与统计service；welcome/components和API类型/测试 | 本包脚本/最小合成seed；禁止workbench性能契约及13保护文件 |

四包均可新增本包证据/验证脚本，禁止自动迁移历史文档、删除已有输出。所有新编号正文若确需新增按register_doc取号；本合同及各包回执为215配套，不另起222正文争抢编号。

### 8.2 命令运行规则

以下命令在仓库根或注明目录执行；先读工具help，不把命令输出中的历史建议当新授权。

```powershell
# 只读工程检查；文档基线当前可能非0，先存回执再修复。
.\backend\.venv\Scripts\python.exe tools/check_doc_index.py --check --json
.\backend\.venv\Scripts\python.exe tools/check_test_environment.py --json
.\backend\.venv\Scripts\python.exe tools/ai_navigator.py --build
.\backend\.venv\Scripts\python.exe tools/check_migrations_tracked.py
.\backend\.venv\Scripts\python.exe tools/check_openapi_drift.py
```

```bash
# Git Bash，仓库根；source和依赖环境的后续命令必须同一进程。
source tools/dev_env.sh
backend/.venv/Scripts/python.exe tools/check_test_environment.py --probe --json
# 在身份核验、占用核验、调度关闭后按当前包列明测试路径执行。
cd backend
.venv/Scripts/python.exe -m pytest tests/test_ai_sql_generate.py tests/test_ai_sql_context.py tests/test_ai_sql_pro_day2.py -q
```

```powershell
# frontend工作目录；顺序执行，每条检查退出码，失败不能继续声称全绿。
pnpm run typecheck
pnpm exec vitest run
pnpm run build
```

使用`tools/tests/test_check_doc_index.py`与`test_check_doc_index_ext.py`测试目录规则；导航测试沿用`backend/tests/test_ai_navigator.py`现有纯逻辑白名单。新增纯逻辑目标若受conftest保护，按既有无库测试目录组织，不为跑测试伪造APP_TEST_DB_URL或放宽database_guard。

所有命令回执记cwd、环境类别、开始/结束、exit_code、日志路径。PowerShell中的rg文件通配优先`rg ... -g '*.py' <目录>`，不要用不存在的路径通配导致漏扫后声称零引用。测试输出大时存文件并读取尾部/失败详情，不能只截成功行。

### 8.3 浏览器证据最小清单

每场景记录scenario_id、role、viewport、build_sha、前后端base_url、seed版本、LLM模式、关键步骤/断言、截图路径、pageerror/console、失败请求及预期负例、DOM溢出、对应数据库回读引用。截图不含token、口令、真实患者；URL不含完整SQL/问题。

普通流程的意外错误必须0。对403/409/503等设计性负例单独运行，保存原因与预期，不通过过滤全部console.error来伪造零错误。浏览器成功请求应到真实本地后端与隔离PG；整页API route.fulfill假响应只能作为前端单测，不算真实集成浏览器验收。

## 九、包级最终核对清单

- 已读取真实基线，保护文件始末一致，他人改动保留。
- 已按当前包完成S0—S6，阶段回执/唯一checkpoint/报告一致。
- 业务源连接为零，隔离库身份与允许清理证据齐备，后台调度关闭。
- 生成/预览/问答不执行SQL，工具只读白名单和执行类拒绝有测试。
- 物理身份不串源，正式关系/confirmed值域不被候选混入。
- 分类职责分离/值域冲突/关系防误转正由后端强制，批量事务与拒绝审计有真实回读。
- 前端行为测试、双视口真实浏览器、预算与工程检查有当前候选证据。
- Day5全量后端为最终源码完整单进程运行，结果无伪报。
- OpenAPI先审diff后更新基线；旧请求和返回结构兼容有验证。
- 运行进程/样本恢复与未验证项已交接，未做未经授权的commit/push/发布/生产审批。

任一关键门槛未满足，报告中逐项写明缺失证据和恢复条件。连续推进的含义是把授权范围内可完成的工作做完，不是把真实阻塞改写成PASS。
