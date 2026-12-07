# frontend/AGENTS.md

> 前端模块规则（`pure-admin-thin` + Vue3 + TypeScript）；先遵守根 `AGENTS.md`。

## 包管理与验证命令（必须使用 `pnpm`）

```powershell
pnpm run typecheck          # 须同时通过 tsc --noEmit 与 vue-tsc --noEmit
pnpm exec vitest run        # 工作树/软链环境下如 forks 超时可加 --pool=threads
pnpm run build              # 含 bundle gzip 预算校验（postbuild）
```

## 关键设计约定

- **菜单与路由**：`src/router/modules/*.ts` 须导出 `default`（由 `tests/frontendArchitectureGuards.test.ts` 与 `tests/plan186Menus.test.ts` 守护）；改动菜单、权限码或旧路径兼容时必须重跑 `plan186Menus.test.ts`。
- **接口兼容**：严禁修改既有的 `/api/v1/relations/${id}/review` 与 `/api/v1/dict-medical/*` 客户端调用契约（由单测与 `check_openapi_drift.py` 守护）。
- **目录与环境约束**：禁止 `npm`/`yarn` 混用、禁止安装 Playwright/新测试运行器、禁止在 `frontend/` 根目录遗留 `*.log` 临时文件（由 `frontendArchitectureGuards.test.ts` 守护）。
