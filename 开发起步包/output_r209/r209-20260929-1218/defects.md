# 209 独立测试缺陷与观察清单（run r209-20260929-1218）

> 受测候选：HEAD 77eee5d + 工作区WIP（357文件哈希见 SHA256SUMS_wip_gitobj.txt）
> 分级依据 209 §9.3。本清单为独立测试 AI 视角，修复需另行授权。

## DEF-01 [P2] [既有缺陷·HEAD即存在] dict-medical 权限拒绝响应信封与全局契约不一致，致后端全量 pytest 1 项失败

- 现象：`tests/test_dict_medical.py::test_asset_viewer_cannot_read_medical_code_sets` 断言 403 响应 `message=="权限不足"`（全局中间件信封 `{"code","message"}`），实际返回 FastAPI `{"detail":"缺少权限: dict.medical.view"}`（r200 `require_permission` 抛 HTTPException）。
- 关键判定：**拒绝行为本身正确**（403 + 无副作用），失败仅是响应形状断言；属 r200（commit 75c13a9）以来测试漂移，208A 只跑定向套件未暴露。
- 影响：后端全量门禁不全绿（1933P/1F/1S）；前端若统一读取 `message` 字段则此类 403 提示降级。
- 归因：既有缺陷（HEAD 与 WIP 中 dict_medical_api.py / 该测试均未修改）。
- 建议（二选一，需人工拍板）：① 产品统一错误信封（中间件捕获 HTTPException 重塑为 code/message）；② 修订测试断言接受 detail 信封。倾向①（契约一致性）。
- 证据：logs/s2_pytest_full.log.raw（FAILED 段）、logs/s2_pytest_full.log

## DEF-02 [P2·待复现·疑似环境相关] SPA 内导航（菜单点击/hash 变更）不重渲染主视图

- 现象：洁净会话（全新加载登录后）点击侧边菜单"运行总览"，URL→#/welcome、面包屑→"日常工作台/运行总览"，但主面板内容仍为日常工作台；等待 5s+ 不变。整页 reload 后目标页正确渲染。hash 直达同样复现。
- 复现条件：本机 IAB webview + vite dev（:8848）。**208A 同日同 WIP 浏览器证据导航正常**；且 vitest plan186Menus（332/332）与历史浏览器验收均过。
- 判定：疑似 IAB webview 对 Vue Router keep-alive/transition 的渲染问题，非确定性产品缺陷；**发布前须在普通 Chrome/Edge 人工复现一次**——若复现则升 P1（站内导航全断）。
- 证据：browser/sweep_batch*.json 各路由均经 goto+reload 达成；本缺陷过程记录于会话轨迹（洁净复测：workbench→点"运行总览"→hash 变/内容不变）。

## 观察项（不构成缺陷，供处置）

| ID | 观察 | 处置建议 |
|---|---|---|
| OBS-01 | `_scratch/seed_t34_browser.py` 干净重灌后不足以支撑四身份链路：缺 t34admin→platform_admin 绑定（208A 记录明示"+platform_admin"但脚本未含）、缺 t34_verifier→quality.issue.read_all、缺 IdentityDepartment/人员科室关联主数据；208A 晨跑依赖了全量 pytest 清库前的残留状态 | 修订种子脚本补齐三件（本次已按 208A 记录补齐并留档于 logs/s3_reseed.log 之后的三次补种操作） |
| OBS-02 | pytest 全量清库后 `asset_permission_resources` 为空（245 权限行/120 资源行丢失），import170 重灌不恢复；未重跑 `POST /permissions/seed` 前所有账号菜单仅剩工作台 | 将权限种子纳入 import170 或重灌惯例（O12 相关） |
| OBS-03 | 应用冷启动 import 耗时 4—9 分钟且近零 CPU（S2b 迁移并发时测得）；生产容器无此现象 | 环境观察：疑似本机磁盘/杀毒扫描；不影响发布判定 |
| OBS-04 | 图谱页浏览中出现一次 `GET /api/v1/graph/neighbors 409`（业务冲突语义），页面渲染正常 | 记录待查（同名表歧义场景），不阻塞 |
| OBS-05 | 新建质控清单对话框在一次连续快速操作后残留无法关闭的实例（Vue 状态失步）；以 CSS 隐藏解除遮挡后流程正常 | 低频 UI 状态问题，登记备改 |
| OBS-06 | t34other（仅 quality.issue.read/observation.read）登录后质量菜单整体隐藏，仅剩工作台——与权限码矩阵一致性需与菜单合同核对（plan186Menus 已含菜单断言，本轮 332/332 过） | 观察记录 |

## 修复复测要求

DEF-01 修复后须重跑：`tests/test_dict_medical.py` 全文件 + 受影响治理套件；保留原失败证据与本清单引用。DEF-02 人工复现结论（能/不能复现）须写入本文件后续版本。
