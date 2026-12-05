# PKG-DAY4-PRO 阶段回执：实际执行命令与退出码（Git Bash，dev_env 同进程）

| 阶段 | 命令 | 退出码 | 备注 |
|---|---|---|---|
| S0 预检 | `source tools/dev_env.sh`（隧道 15432 + APP_TEST_DB_URL 推导） | 0 | current_database()=data_asset_test 只读探针过 |
| S0 基线 | `python tests/freeze_baseline.py`（包内） | 0 | 70 文件起始 SHA256；13 保护文件前后两次核对均 13/13 一致 |
| S1-S3 后端 | `backend/.venv/Scripts/python.exe -m pytest tests/test_governance_workbench_pro_day4.py -q` | 1→1→1→0 | 修 4 轮：f-string 漏前缀/identity map 需 populate_existing/统计缺 select_from/权限与双编码断言；终 31 passed |
| 回归① | `-m pytest tests/plan193_db tests/test_plan127_relation_review.py tests/test_value_domains_api.py tests/test_value_domain_injection.py tests/plan127 -q` | 0 | 87 passed |
| 回归② | `-m pytest tests/test_adversarial.py tests/security_audit tests/plan193 -q` | 0 | 87 passed |
| ruff | `-m ruff check app/services/governance_workbench_service.py app/api/v1/{datasets,value_domains,relation_reviews}.py tests/test_governance_workbench_pro_day4.py` | 0 | All checks passed |
| S5 typecheck | `pnpm run typecheck` | 0→1→0 | 修 3 轮类型（http 泛型/tag 联合/proposal_hash 字段） |
| S5 vitest | `pnpm exec vitest run tests/governanceWorkbenchDay4.test.ts` / 全量 | 0 | 11/11；全量 392/392（plan186Menus 42→43 预期更新） |
| S5 build | `pnpm run build` | 1→0 | 首建 CSS 111.2/110 FAIL（预算实证）→瘦身→PASS（CSS 106.8） |
| S5 浏览器 | `browser/start_stack.sh`（seed×3+create_local_admin+uvicorn :8000+vite :8848） | 0 | 9 截图+4 回读；零 5xx；进程树已 taskkill（8000/8848 双 down） |
| S6 OpenAPI | `backend/.venv/Scripts/python.exe tools/check_openapi_drift.py [--update-baseline]` | 0 | +6 路径/2 GET/3 schema 全预期→更新→复核零漂移（430/206） |
| S6 门禁 | `tools/check_doc_index.py` / `tools/check_migrations_tracked.py` | 0/0 | 目录 0E0W（info 33）；迁移链 68 环全跟踪 |

浏览器数据库回读（uvicorn 运行中，dev_env 同进程 PYTHONPATH=backend）：
① 提案创建：3×pending_approval(v2,manual,hash)+候选行未动；② 值域：row9 裁决后 conflict=none/pending；batch_confirm 后 id7 单版本/id9 双版本/id8 幂等无新版本；③ review3 approved→linked candidate/not_run（formal 不提升）；④ B 批准后 3 提案 active+confirmed、候选 superseded、B 审计 4 条、CR 3 条 approved。
