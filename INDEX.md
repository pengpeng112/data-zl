# 仓库总入口（INDEX）

> 启动顺序：本文件定位模块/文档 → `AGENTS.md`（规则红线）→ `开发起步包/README.md` 与 `开发起步包/55_系统未完成事项统一执行计划.md`（按需切片读取）。

## 物理目录分工

| 目录 | 定位 | 权威入口 / 说明 |
|---|---|---|
| `backend/` | FastAPI + SQLAlchemy 2 + Alembic 后端 | `backend/AGENTS.md`、`backend/README.md` |
| `frontend/` | Vue3 + TS + pure-admin-thin 前端 | `frontend/AGENTS.md`、`frontend/README.md` |
| `deploy/` | 离线部署与生产容器运维 | `deploy/offline/README.md` |
| `tools/` | 校验与辅助脚本（链接/索引/迁移/漂移/导航/交接） | `check_doc_index.py`、`check_agent_docs.py`、`ai_handoff.py` |
| `开发起步包/` | 系统台账、口径字典、阶段报告（`README.md` 为唯一目录） | 仅读相关编号切片，`_archive/` 仅历史溯源 |
| `取数/` | 日常 SQL 与查询资产（按任务号分层导出） | `取数/START_HERE.md` |
| `ODS抽取与服务器连接/` | DataX-Web → ODS 抽取链路与只读运维 | 目录内说明文档 |
| `三仓库互通地图.md` | 本仓 + `Wx_ltjl` + `嘉和` L2 跨仓协同 | 跨仓库任务按需读取 |

## 任务快速路由

| 我想做什么 | 先读 / 执行什么 |
|---|---|
| 改后端 API / 模型 / Alembic 迁移 | `backend/AGENTS.md` → `python tools/check_migrations_tracked.py` |
| 改前端页面 / 菜单 / 路由 | `frontend/AGENTS.md` → 必用 `pnpm` |
| 查数据、写 SQL、查表关系或值域 | `AGENTS.md` §5（`sjzc` / `query-governance-intake` / `sql-relation-intake`） |
| 查历史文档或定位当前未完成批次 | `开发起步包/README.md`（目录）→ `开发起步包/55_系统未完成事项统一执行计划.md` |
| 生产升级、夜跑核验或受控写修复 | `.agents/skills/ops-runbook/SKILL.md`（仍须逐例授权） |
| 跨会话接手 / 续跑中断任务 | `.agents/skills/project-task-resume/SKILL.md` |

## 仓库自检快捷命令

```powershell
python tools/ai_handoff.py status
python tools/check_doc_index.py
python tools/check_agent_docs.py
python tools/check_migrations_tracked.py
python tools/check_openapi_drift.py
```
