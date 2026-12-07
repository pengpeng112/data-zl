# backend/AGENTS.md

> 后端模块规则；先遵守根 `AGENTS.md` 的核心原则与安全红线。

## 常用验证命令

```powershell
# 纯逻辑测试与架构/文档守护（无需数据库）
.\.venv\Scripts\python.exe -m pytest tests/test_ai_navigator.py tests/test_repo_architecture_guards.py tests/test_check_agent_docs.py -q
.\.venv\Scripts\python.exe -m ruff check app tests
python ..\tools\check_migrations_tracked.py
python ..\tools\check_openapi_drift.py

# 全量 pytest（会 TRUNCATE 测试库！须确认 APP_TEST_DB_URL=data_asset_test 且无并发测试进程）
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

## 关键设计约定

- **ORM 与 Schema**：所有模型表须在 `schema="asset"` 且表名以 `asset_` 开头，4 张 MVP 基础表须保留（由 `tests/test_repo_architecture_guards.py` 自动守护）。
- **Alembic 迁移**：必须手写迁移脚本，禁止 `alembic revision --autogenerate`；迁移提交后运行 `check_migrations_tracked.py`。
- **AI 与只读安全**：AI 工具仅调只读端点并留审计，禁耦合 `asset_action_executors`；`backend/app/api/v1/relations.py`（`/{relation_id}/review`）与 `/api/v1/dict-medical` 兼容路径禁改动；代码、日志、配置禁含真实患者敏感信息与明文凭据。
- **脚本与临时文件**：复用脚本入 `backend/scripts/`，临时文件入仓库根 `_scratch/` 或用 `tools/with_task_temp.py`。
