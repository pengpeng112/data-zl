# 前端 API 漂移分类处置表（PKG-DAY1 T4，2026-11-09）

> 依据：`tools/check_openapi_drift.py` 修正后输出 + 全前端引用扫描（`frontend/src` + `frontend/tests` 全量，`node_modules` 除外）。
> 分类口径：**兼容保留**（在用/契约锚定，不动）、**死代码清理**（零引用删除）、**路径对齐**（拼写/形态需修正）。

## 一、结论总览

| 类别 | 数量 | 处置 |
|---|---|---|
| 检查器误报（工具缺陷，非前端漂移） | 106 → 0 | 修复 `check_openapi_drift.py` 三类归一缺陷（见下） |
| 基线漂移（后端 vs 基线快照） | 1 项 | `GET /health` description = 215 E9 有意扩展（alembic/workers 说明，已提交），按 `--update-baseline` 刷新（420 路径/201 schema），刷新后与基线一致 |
| 真实前端路径漂移（归一后仍缺失） | **0** | 无需路径对齐；未发现任何"前端调用后端不存在路径" |
| 死代码清理（零引用导出） | 22 函数 + 2 接口，-149 行 | 已删除（清单见三） |
| 契约保留恢复 | 1 函数 | `commentQualityIssue`（见四） |

## 二、检查器误报消化（工具修复，`tools/check_openapi_drift.py`）

| 误报类别 | 数量 | 根因 | 修复 |
|---|---|---|---|
| 参数名形态差异 | 104 | 前端 `${x}` 归一为 `{param}`，后端 `{key_id}` 原样精确比对 | 新增 `normalize_path()`：两侧统一 `${x}`/`{name}` → `{param}` 后比对 |
| 折叠替换双斜杠 | 1 | `/x/${id}/${action}` 折叠替换串为 `/{param}`，产出 `/x//{param}` 永不匹配 | 折叠替换改为 `{param}` |
| 模板 BASE 常量 | 1 | `/api/v1/quality/ai`（`asset.ts` 的 `AI_QUALITY_BASE`）自身非端点，实际以 `${BASE}/status` 拼接；后端存在完整子路径族 | 后端存在 `BASE + "/..."` 子路径即判命中 |

修复后运行：前端引用而后端不存在的路径 **0 个**；后端存在而前端未引用 257 个（信息项，属正常——后端为前端超集）。

## 三、死代码清理清单（全 frontend/src + frontend/tests 零引用，已删除 -149 行）

| 文件 | 删除导出 | 原行 | 关联路径（后端存在与否） |
|---|---|---|---|
| asset.ts | `getRelationAuthorityRule` + 接口 `RelationAuthorityRule` | 388/414 | GET /api/v1/relations/authority-rule（后端在，无视图消费） |
| asset.ts | `upsertSource` | 610 | PUT /api/v1/sources（后端在，无视图消费） |
| asset.ts | `retryAiQualityJob` | 1486 | POST /api/v1/quality/ai/jobs/{id}/retry（后端在，无视图消费） |
| asset.ts | `attachAiQualityResult` | 1489 | POST /api/v1/quality/ai/results/{id}/attach（后端在，无视图消费） |
| asset.ts | `getAiSessions` + 接口 `AiSessionItem` | 1525/1591 | GET /api/v1/ai/sessions（后端在，无视图消费） |
| dict.ts | `upsertMedicalMapping` | 164 | PUT /api/v1/dict-medical/mappings（后端在，无视图消费） |
| dict.ts | `getDictVersions` | 195 | GET /api/v1/dict-medical/versions（后端在，无视图消费） |
| identity.ts | `getProfileChangeRequests` | 96 | GET /api/v1/identity/persons/{code}/profile-change-requests（后端在，无视图消费） |
| identity.ts | `createIdentityChangeRequest` | 208 | POST /api/v1/identity/change-requests（后端在，无视图消费） |
| metadata.ts | `getChangeImpact` | 24 | GET /api/v1/metadata-changes/{id}/impact（后端在，无视图消费） |
| metadata.ts | `getMetadataSnapshots` / `getMetadataSnapshotDetail` | 95/104 | GET /api/v1/metadata-snapshots(+/{id})（后端在，无视图消费） |
| ops.ts | `submitSqlTemplate` / `approveSqlTemplate` / `rejectSqlTemplate` | 92/96/100 | POST /api/v1/ops/sql/templates/{code}/submit|approve|reject（后端在，无视图消费） |
| ops.ts | `listSqlRuns` / `getSqlRun` | 125/129 | GET /api/v1/ops/sql/runs(+/{id})（后端在，无视图消费） |
| quality.ts | `getQualityIssueSummary` | 213 | GET /api/v1/quality-issues/summary（后端在，无视图消费） |
| quality.ts | `getQualityControl` | 330 | GET /api/v1/quality-controls/{id}（后端在，无视图消费） |
| quality.ts | `createQualityVendor` / `patchQualityVendor` | 642/653 | POST/PATCH /api/v1/quality-vendors（后端在，无视图消费） |
| recipes.ts | `getRecipe` | 97 | GET /api/v1/recipes/{id}（后端在，无视图消费） |

删除原则：仅删**全仓零引用**导出（含视图、组件、store、router、utils、tests、api 模块互引）；所有被删函数对应的后端端点均存在（死的是前端封装，不是后端漂移）。

## 四、兼容保留（本轮识别后不动）

- **`commentQualityIssue`（quality.ts）**：视图当前未接线，但 `tests/plan174QualityLedger.test.ts` 以**源文本契约**锚定 `${id}/comment` 端点全集（174 S7 命令端点契约：assign/transition/request-verification/verify/accept-risk/mark-false-positive/comment）。首轮删除后 vitest 失败，已恢复并加注释说明契约归属——归"兼容保留"，非死代码。
- 其余 16 个 api 模块的全部既有封装：后端路径存在、视图在用或契约锚定，一律不动。
- 既有路径 `/relations/{id}/review`、`/dict-medical/*` 等按 AGENTS 约定保持不变。

## 五、路径对齐

归一化修复后**无任何真实路径漂移**（0 条），本轮无需对齐操作。后续漂移复查直接用：

```
backend/.venv/Scripts/python.exe tools/check_openapi_drift.py
```

## 六、回归验证

- `pnpm run typecheck`：tsc + vue-tsc 双过（0 错误）。
- `pnpm exec vitest run`：**364/364 通过**（含 plan174 契约测试恢复后全绿）。
- `tools/check_openapi_drift.py`：与基线一致；前端漂移 0。
