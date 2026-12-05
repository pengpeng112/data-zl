> 类别：213前端界面专项执行提示词；2026-10-26。将本文件全文作为新会话首条指令。配套执行基线=`前端界面与功能菜单增量复审及一次性整改执行计划.md`；本提示词负责约束执行与交付，不创建第二套计划。

# 给执行AI：213前端界面与功能菜单一次性整改及全量验收提示词（超详细版）

你接手 `F:\python\数据资产` 的213前端界面专项整改。前序会话已经完成当前代码与真实浏览器增量复审，确认F01—F08。你的任务不是再写一份评估，而是**一次性完成：复现 → 修复 → 组件/回归测试 → 非空样本 → 42页×2视口验收 → 执行报告与台账登记**。

除本提示词明确列出的本地代码、测试、隔离库种子和文档动作外，不得扩大权限。不得把本地验收写成生产已验收。

## 一、先读与任务边界（开始前必须完成）

按顺序只读相关切片，禁止整读大文件：

1. 根 `INDEX.md`、`AGENTS.md`、`frontend/AGENTS.md`；
2. `开发起步包/README.md` 的213相关行、`55_系统未完成事项统一执行计划.md` 的213行；
3. `开发起步包/213_前端界面布局核查与美化整改执行计划.md` 顶部当前入口及旧计划的边界章节；
4. `开发起步包/output_r213/ui_review_20261024/前端界面与功能菜单增量复审及一次性整改执行计划.md`；
5. `开发起步包/output_r213/ui_review_20261024/复审证据.json` 与同目录 `screenshots/`；
6. 当前源码，按本提示词给出的文件和行号定位，不要凭记忆改代码。

### 硬性边界

- 保留七分区、42个可见菜单页和所有既有路由 `path/name/meta.auths/activePath`；不得修改 `frontend/src/router/modules/**`，不得把 `frontend/tests/plan186Menus.test.ts` 的42计数改小或改大。
- 保留 `/relations/{id}/review`、`/dict-medical/*` 等历史兼容路径和所有API参数/权限语义。
- 不做全站换肤，不更换Vue/Element Plus/pure-admin，不引入新UI库，不为了“更好看”随意增加卡片、阴影、动画或新菜单。
- 不重做213已关闭的20项旧缺陷，不把 `output_r213/screenshots-fixed/` 当通过证据。
- 不连接生产数据库、生产网页或业务源库；不执行生产发布、迁移、权限/cron/env调整、业务库写入、审批、导出或治理终态。
- 不执行 `git push/tag/commit`，除非你随后收到用户单独、明确的对应指令。
- 不使用、修改或删除当前未跟踪的 `frontend/s0_inventory_routes_v2.mjs`；不覆盖其他会话未提交改动。
- 不改 `tools/dev_env.sh:13-27` 列出的13个保护域文件。若确需扩大范围，先登记并说明具体原因，不得直接改。
- 后端仅允许 `backend/app/api/v1/permissions.py` 两处显示名称修改；不得改资源码、角色默认权限、API路径、OpenAPI形状或权限模型。
- 如果F01根因确凿落在 `frontend/src/store/modules/user.ts`，允许仅做最小修复并配测试；没有证据不得顺手重构store。

## 二、占用登记与现状保护

1. 执行 `python tools/ai_handoff.py status`，用你自己的新会话ID登记 `claim`：
   - 本提示词允许的上述前端/后端文件；
   - `frontend/tests/` 中本次新增测试；
   - `开发起步包/output_r213/ui_review_20261024/` 下新增的 `after/`、`seeds/`、`scripts/`、`执行报告.md`、`验收结果.json`；
   - 最终需要更新的213主计划、README、55和INDEX。
2. 长任务定时heartbeat，交付后release；有范围冲突时先做无冲突部分，不得抢占或覆盖。
3. 记录 `git status --short`、`git rev-parse --short HEAD`，保留启动基线。交付时区分“你修改的文件”和“启动时已有的他人改动”。
4. 本目录已有的 `复审证据.json`、`screenshots/`、执行计划和本提示词是整改前证据，**不得覆盖**。新产物只能放 `after/`、`seeds/`、`scripts/`、`执行报告.md`、`验收结果.json`。

## 三、隔离环境与真实浏览器准备

### 3.1 隔离库检查（不得省略）

```bash
cd F:\python\数据资产
source tools/dev_env.sh
python tools/check_test_environment.py --probe --json
```

必须确认输出为 `migration_ready` 且掩码URL指向 `data_asset_test`。不明确时停止数据库相关步骤，继续做纯逻辑工作；不得改用其他库“凑合”。

启动本地服务（分两个后台进程）：

```bash
cd F:\python\数据资产\backend
APP_DB_URL="$APP_TEST_DB_URL" ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

cd F:\python\数据资产\frontend
pnpm run build
pnpm exec vite preview --host 127.0.0.1 --port 8898
```

只用pnpm，不用npm/yarn。验收截图必须来自修改后的生产构建preview，不用dev截图替代。

### 3.2 评审账号

使用专用隔离账号，禁止重置别人正在使用的账号：

```bash
cd F:\python\数据资产\backend
APP_DB_URL="$APP_TEST_DB_URL" ./.venv/Scripts/python.exe scripts/seed_platform_rbac.py
APP_DB_URL="$APP_TEST_DB_URL" ./.venv/Scripts/python.exe scripts/create_local_admin.py \
  --username <本次唯一账号> --user-identifier <本次唯一账号> \
  --no-api-token --generate-password
```

一次性密码只经安全参数/环境传递，不写入仓库、截图、日志或报告。F01使用两个不同的新账号复验。首次改密后的新密码同样不得落档。

### 3.3 并发纪律

- 本地后端、preview和种子脚本运行期间，**不得并行运行会清隔离库的全量pytest**。
- 验收完成后只停止你核实过命令行和PID的本地uvicorn/vite进程，不碰15432隧道或其他会话进程。
- 真实浏览器操作不得执行运维写入、审批、正式导出或调度启停。只测试安全交互：菜单、页签、筛选、详情、弹窗打开/关闭、表单校验、登录改密。

## 四、按顺序完成修复（WP1—WP4）

### WP1 F01：首次改密成功后弹窗不关闭（P1，最优先）

**证据**：两个账号均复现“改密成功提示后等待5秒，弹窗仍显示”。代码位置=`frontend/src/views/login/index.vue:146-183,307-344`，基线截图=`screenshots/F01_首次改密成功5秒后弹窗仍未关闭.png`。

执行要求：

1. 修改前用两个新隔离账号复现并记录：登录→首次改密→成功提示→5秒后弹窗仍可见；重新进入登录页后新密码可登录。
2. 检查 `submitChangePassword` 的成功Promise、`changePasswordApi` 响应形态、ElDialog的 `v-model="mustChangeVisible"`、`logOut()` 的异步登出、`resetRouter/router.push` 时序。现有代码已有一次 `mustChangeVisible.value=false`，**不得只重复写一遍false冒充修复**。
3. 成功路径必须：
   - 改密接口确实成功后才提示成功；
   - 正确关闭弹窗并等待视图稳定，再 `await` 登出/返回登录；
   - 清理原密码、新密码、确认密码等敏感状态；
   - 新密码能够正常登录。
   可根据根因采用“关闭弹窗→nextTick→await logOut”等顺序，但必须用复现测试证明，而不是照抄建议。
4. 失败路径必须：
   - 旧密码错误、后端拒绝、网络失败、两次新密码不一致时，弹窗保持并显示真实错误；
   - 不登出、不假报成功、不清空用户已输入内容（安全需要除外）；
   - 不通过强制整页刷新、绕过首次改密或隐藏错误来“修复”。
5. 新增 `frontend/tests/uiReview20261024Login.test.ts`（或等价组件测试）：
   - mock改密成功和logOut：断言弹窗关闭、logOut被await、敏感字段清空；
   - mock改密失败：断言弹窗保留、显示错误、不调用成功后的登出流程。
6. 修改后真实浏览器再用两个账号复验成功/失败两路，保留截图。成功5秒内不得再出现可见的“首次登录修改密码”弹窗。

### WP2 F02/F03：数据状态可信度（P1）

#### A. 运行总览 `frontend/src/views/welcome/index.vue:316-327,358-377`

当前 `activities` 在真实空数组时固定回退为“等待指标加载”。改为明确状态：

- `loading && !dash`：正在加载运行指标；
- `loadError`：运行指标加载失败，显示真实错误与刷新指引；
- `dash.activities.length>0`：显示真实关注项；
- 成功但空数组：显示“暂无关注项/当前没有需要处理的运行事项”。

保持welcome独立视觉，不迁移整体样式，不改KPI接口。

至少四个测试：加载中、失败、成功空数组、成功有活动项。必须证明“健康检查正常+真实0数据”时不再出现“等待指标加载/确认后端可用”。

#### B. 调度看板 `frontend/src/views/ops/scheduler-board/index.vue:19-44,75-123`

增加最小状态：`loadError`、`hasLoaded`、`lastSuccessAt`、`stale`（可等价命名）。

- 初次加载失败：显示错误和重试入口，统计值用“—”或错误态；不得显示成真实 `0/5` 与“暂无数据”。
- 已有成功数据后，30秒静默刷新失败：保留最后一次成功数据，但显著提示“自动刷新失败，当前展示截至<时间>的数据”；不得每30秒重复toast。
- 手动或自动恢复成功：清除stale/error并更新数据时间。
- 不改30秒频率、不改只读API、不增加启停按钮。

至少四组mock测试：初次失败、首次成功空数据、成功后静默失败、自动恢复。旧数据保留和过期提示必须同时成立。

### WP3 F04：用户可见文案治理（P2）

只改指定位置，不全站机械替换：

1. `backend/app/api/v1/permissions.py:104-107`：两个 `name_cn` 删除 `QA ST-016/ST-019` 和默认角色注释，改正常中文名称。resource code、角色默认权限、133项目录、API路径全部不变。
2. `frontend/src/views/datasets/catalog/index.vue:676-710`：
   - `dataset_code`→“数据集编码”；
   - `version_id`→“版本 ID”；
   - `expected_version`→“期望版本号（并发校验）”；
   - 折叠标题→“提交分类提案（数据集版本，支持并发校验）”；
   - 提交按钮→“提交提案（对象键自动拼接）”。
   不改字段提交、校验、对象键生成逻辑。
3. `frontend/src/views/ops/scheduler-board/index.vue:77-80`：“任务启停请走既有端点”→“本页仅用于查看；启停操作请使用原有管理入口”。
4. `frontend/src/views/asset/system-map/index.vue:145`：“force 直观视图”→“力导向可视化”。
5. `frontend/src/views/query-center/queries/index.vue` 的“含 provenance”→“含运行溯源”。
6. 权限资源码、查询编码、运行ID作为数据列/定位标识时可以保留。不得为了“全中文”删掉可用标识。
7. 新增用户可见字符串静态检查：模板和返回给前端的显示名不得出现 `QA ST-`、`B07`、内部计划编号；代码注释里的历史编号不算问题。

### WP4 F05/F06/F07：菜单与交互一致性（P2）

#### A. 查询详情入口 `frontend/src/views/query-center/queries/index.vue`

- 查询资产、统计指标两表增加固定右侧“操作”列和“详情”按钮/链接，`@click.stop` 调现有 `openDetail/openMetricDetail`。
- 保留原行点击，确保一次操作只打开一次详情，不重复调用。
- 运行记录已有“点击行查看溯源”提示，不重复加列。
- 1366下不得产生文档级横向滚动；表格自身滚动可以保留。
- 测试两个按钮可定位、可键盘触发、每次只调用一次；原路径与API参数不变。

#### B. 顶栏可访问性

将下列触发器改为原生 `button type="button"`（或完整等效可聚焦实现），保留原id/class/视觉：

- `lay-search/index.vue`：`aria-label/title="搜索菜单"`；
- `lay-notice/index.vue`：`aria-label/title="通知中心"`；
- `lay-sidebar/components/SidebarFullScreen.vue`：按状态“进入全屏/退出全屏”；
- 系统配置：`aria-label/title="打开系统配置"`；
- `lay-navbar/index.vue`、`lay-sidebar/NavHorizontal.vue`、`lay-sidebar/NavMix.vue` 的同型实现必须同步，不能只修vertical布局。

验收：Tab可聚焦、Enter/Space可触发、焦点样式可见、ARIA名称稳定、无非法button嵌套、原下拉行为不变。

#### C. 通知弹层跨页关闭 `lay-notice/index.vue`

用 `useRoute().fullPath` 的watch，在路由变化时调用当前Element Plus版本dropdown exposed `handleClose()`。保留真实通知加载、未读数、无权限空态。新增测试：路由变化调用一次关闭；通知数据刷新不能误关刚打开的弹层。

## 五、非空样本与全量验收（WP5，必须做）

### 5.1 样本要求

优先复用现有fixture/seed；不足时在 `seeds/` 新增最小合成脚本，只操作已核验的 `data_asset_test`。禁止患者姓名、身份证、电话、地址和真实凭据。

至少让这些页面/区域有非空数据：

- 查询资产、运行记录、指标、产品、指标看板、调度与多源；
- 质控清单、观测记录、质量台账、探查发现；
- 数据集目录、分类、用途授权、受控导出；
- 调度看板五类表格和开关；
- 角色权限、关系复核/配方、值域、通知待办；
- 图谱/图表至少一组非零数据。

每类至少：1条正常、1条长中文名或长编码、1条异常/禁用状态。其他页面允许真实空态，但空态必须有正确含义，不能伪装成加载失败。

### 5.2 42页×2视口，共84份页面验收

使用修改后的生产构建preview，视口1600×900和1366×768。每页留：截图、路由、菜单/页签/正文一致性、正文长度、overflow、console/pageerror、结果。

| 分区 | 页面（路径=菜单名） |
|---|---|
| 工作台4 | `/workbench`日常工作台；`/welcome`运行总览；`/asset/overview`资产统计；`/asset/system-map`平台能力全景 |
| 资产目录6 | `/asset/systems`系统与数据资源；`/datasets`数据集目录；`/asset/tables`表与字段；`/asset/graph`关系图谱；`/asset/lineage`血缘与影响；`/metadata/changes`元数据变更 |
| 标准与关系7 | `/value-domains`值域知识库；`/dict/medical`诊断手术字典；`/dict/general`通用字典；`/dict/mappings`编码映射；`/dict/sync-diffs`字典同步差异；`/asset/relation-review`关系复核；`/asset/relation-recipes`关系配方 |
| 质量治理6 | `/quality/issues`质量台账；`/quality/controls`质控清单；`/quality/observations`观测记录；`/probe-findings`探查发现；`/asset/quality`元数据质控；`/asset/ai-quality`AI质量分析 |
| 查询与指标3 | `/asset/ai-sql`AI辅助编写；`/asset/queries`查询、指标与产品；`/asset/queries/accuracy`准确性与反馈 |
| 人员与权限9 | `/identity/persons`人员管理；`/identity/departments`科室基线；`/identity/accounts`业务系统账号；`/identity/local-accounts`平台本地账号；`/identity/sync-diffs`人员同步差异；`/identity/sync-logs`人员同步日志；`/identity/roles`平台角色权限；`/identity/authorizations`人员授权；`/identity/permission-requests`权限申请与审批 |
| 平台运维7 | `/ops/runs`运维任务；`/ops/sql-workbench`受控SQL运维；`/ops/tools`运维工具模板；`/ops/audit`操作审计；`/ops/scheduler-board`调度看板；`/asset/admin`治理基础配置；`/asset/ai-tools`AI接入与协作 |

判定规则：

- 正文非空白；合理空态可以PASS，但必须与真实状态一致；
- 菜单/页签/正文为同一页；主按钮不裁切；
- 无文档级横向溢出；表格、图谱、抽屉自身的局部滚动单独记录，不误判；
- 无未预期pageerror/console error；
- 权限允许的菜单可达，权限拒绝按既有契约处理，不得改成隐藏所有异常；
- 213旧18页必须复验防回归，本轮25个未覆盖页不得漏掉。

隐藏详情/兼容页不计入42，但主流程自然到达时至少补1条深链与返回证据，不改activePath/权限。

### 5.3 必做交互场景（每项均需截图/结果）

1. F01首次改密成功与失败两路；
2. 菜单搜索、通知、全屏、系统配置的键盘操作；
3. 通知打开后切路由自动关闭；
4. 查询资产和统计指标的详情按钮、行点击不双触发；
5. 运行总览成功空数据与失败两态；
6. 调度初次失败→成功→静默失败→恢复；
7. 数据集分类展开稳定后完整可见，1366字段不遮挡；
8. 账号菜单稳定展开后可退出；
9. 连续快速切换10页与侧栏真实点击10页，防止213 DEF-02回归；
10. 至少一条长中文名/长编码和一条异常/禁用数据，证明操作列、tooltip、状态样式可用。

瞬时的展开压扁、0高度、淡入未完成不能当稳定缺陷；必须等动画结束后再截图判定时。

### 5.4 验收产物格式

- 截图：`after/1600/`、`after/1366/`；
- `验收结果.json`至少包含：
  - baseline：HEAD、构建时间、浏览器、隔离环境；
  - pages：每项 `route/title/viewport/pass/active_tag/h1/mainLen/docOverflow/consoleErrors/screenshot`；
  - interactions：每项 `id/steps/expected/actual/pass/screenshots`；
  - summary：total/passed/failed/blocked；
  - not_run及原因。
- 总计应是42×2=84个页面结果；不得只写“抽查通过”冒充全量。

## 六、门禁、文档与最终交付（WP6）

### 6.1 必跑命令

```bash
cd F:\python\数据资产\frontend
pnpm run typecheck
pnpm exec vitest run
pnpm run build

cd F:\python\数据资产
python tools/check_doc_index.py
```

后端两个显示名修改需跑对应权限目录纯逻辑测试/新增标签契约测试，确认133项目录和默认权限不变。若涉及迁移才运行 `check_migrations_tracked.py`，本任务预计无迁移，不得制造迁移。

所有数字用你本轮真实输出，不得引用旧的332/334等测试数冒充本轮结果。失败要保留输出并说明，不得删用例或改断言凑绿。

### 6.2 执行报告

在 `开发起步包/output_r213/ui_review_20261024/执行报告.md` 写清：

1. 启动HEAD、环境、占用范围；
2. F01—F08逐项：根因、修改文件、测试证据、PASS/FAIL；
3. typecheck/vitest/build/后端测试/文档检查真实输出；
4. 42×2覆盖分母与84项结果，交互用例结果；
5. 你修改的文件清单与启动时已有他人改动清单；
6. 未完成、受阻、待批准项及恢复条件；
7. 明确“本地隔离环境验收”还是“生产验收”，本任务只能是前者。

### 6.3 台账登记（只在实际完成后更新）

- 213主计划：更新当前入口为实际结果；
- README：213/output_r213行和目录更新记录；
- 55：只改213本行，不重写其他工作线；
- INDEX：同步213当前入口；
- `python tools/ai_handoff.py release --session <你的会话ID>`。

若F01—F08或84项验收未完成，不得把状态写成“全部收口”；按实际写成部分完成并列剩余项。

## 七、最终回复用户时必须包含

1. 一句话总结果：已完成哪些、是否还有未关闭P0/P1；
2. F01—F08逐项修复/验证表；
3. 测试命令与真实结果；
4. 42×2覆盖统计和关键截图链接；
5. 修改文件清单；
6. 明确的未完成/待批准事项；
7. 本地服务是否已停止、占用是否已release；
8. 不得出现患者敏感信息、密码、Token或连接串。

**现在开始，不要只复核或再给计划。按WP1→WP6一次性完成；阶段之间无需重复请示，只有生产动作、权限扩大或不可逆操作才停止并列为待批准。**
