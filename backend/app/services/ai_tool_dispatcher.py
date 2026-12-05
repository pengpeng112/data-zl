"""PKG-DAY3-PRO S1：只读工具分发器。

合同（D3-S1 工具分发）：
- 只补齐安全读取白名单：search_tables/get_table_schema/get_relations/get_path/
  search_columns/get_graph/get_graph_neighbors/get_system_context/list_value_domains
  + 新增 search_value_domains/search_recipes。
- propose_sql/submit_feedback/execute_approved_sql/execute_data_product 等写入/
  执行能力不在只读 dispatcher 开放，返回结构化 not_supported（不假成功）。
- 未知/未接入工具同样 not_supported。
- 元数据读取成功沿旧协议 executed=true，另注明 data_access=metadata_only。
- 所有对象列表先按现有可读策略构造，再 filter_ai_readable（无旗标 fail-closed）。
- 全部经底层权限端点语义；ai.context.read 不等于查询资产/指标全文权限——
  每工具声明其底层所需权限并在 dispatch 前由路由层校验。
"""
from __future__ import annotations

from typing import Any, Callable

from sqlalchemy import or_, select

from ..models.asset import AssetColumn, AssetRelation, AssetTable
from .ai_context_builder import filter_ai_readable
from .ai_graph_paths import find_shortest_paths
from .ai_sql_enhancer import build_scoped_metadata_index

# 只读白名单：name → (底层权限码, 处理函数注册表键)
READONLY_TOOLS: dict[str, str] = {
    "search_tables": "ai.context.read",
    "get_table_schema": "ai.context.read",
    "get_relations": "ai.context.read",
    "get_path": "ai.context.read",
    "search_columns": "ai.context.read",
    "get_graph": "ai.context.read",
    "get_graph_neighbors": "ai.context.read",
    "get_system_context": "ai.context.read",
    "list_value_domains": "value_domain.read",
    "search_value_domains": "value_domain.read",
    "search_recipes": "query.view",
}

# 明确拒绝的执行/写入类（返回 not_supported 说明，不走 dispatch）
EXECUTION_TOOLS: dict[str, str] = {
    "propose_sql": "写入类：请走专用端点 POST /api/v1/ai/propose-sql（人工审批流程）",
    "submit_feedback": "写入类：请走专用端点 POST /api/v1/ai/feedback",
    "execute_approved_sql": "执行类：须 ai.sql.execute 权限并经审批，不在只读分发器开放",
    "execute_data_product": "执行类：请走专用端点（参数化执行，含独立权限与审计）",
}

RESPONSE_LIMIT = 200


def tool_capability_matrix() -> list[dict[str, Any]]:
    """机器可读能力矩阵（D3-S0 contracts/tool_capability_matrix.json 数据源）。"""
    rows = []
    for name, perm in READONLY_TOOLS.items():
        rows.append({
            "tool_name": name, "readonly_dispatchable": True, "permission": perm,
            "data_access": "metadata_only", "audit_event": f"ai_tool_dispatch:{name}",
            "rejection_reason": None,
        })
    for name, reason in EXECUTION_TOOLS.items():
        rows.append({
            "tool_name": name, "readonly_dispatchable": False, "permission": None,
            "data_access": None, "audit_event": None, "rejection_reason": reason,
        })
    return rows


class ToolDispatchContext:
    """一次分发的依赖集合（由路由层构造；便于测试注入）。"""

    def __init__(self, db, permissions: set[str]):
        self.db = db
        self.permissions = permissions or set()


# effective_permission_scope 对 platform_admin 角色返回 "platform_admin:*" 角色
# 通配标记（而非逐条权限码，见 core/security.py 215 E5 注释）。dispatch_tool 若用
# 朴素字符串 membership 校验，平台管理员会被误判为无任何只读工具权限（存量 Bug，
# F2-S4 实拍发现）。require_permission 在角色层短路放行，本分发器在作用域层等价放行。
_SCOPE_WILDCARD_MARKERS = {"platform_admin:*"}


def _scope_grants(permissions: set[str], perm: str) -> bool:
    """权限作用域是否授给 perm；角色通配标记视为全量授予。"""
    for item in permissions or ():
        if item == perm or item in _SCOPE_WILDCARD_MARKERS or item == "*":
            return True
    return False


def dispatch_tool(ctx: ToolDispatchContext, tool_name: str, params: dict[str, Any]) -> dict[str, Any]:
    """分发一个只读工具。返回 {executed, status, data_access, result, error?}。

    权限不足抛 PermissionError（路由层转 403）；不支持抛 LookupError（400）。
    """
    if tool_name in EXECUTION_TOOLS:
        raise LookupError(f"not_supported: {EXECUTION_TOOLS[tool_name]}")
    if tool_name not in READONLY_TOOLS:
        raise LookupError(f"not_supported: 工具 {tool_name} 未接入只读分发器，可用: {sorted(READONLY_TOOLS)}")
    perm = READONLY_TOOLS[tool_name]
    if not _scope_grants(ctx.permissions, perm):
        raise PermissionError(f"missing_permission: {perm}")
    handler = _HANDLERS.get(tool_name)
    if handler is None:
        raise LookupError(f"not_supported: {tool_name} 处理器未实现")
    result = handler(ctx, params or {})
    return {"executed": True, "status": "success", "data_access": "metadata_only", "result": result}


# ---------------------------------------------------------------- handlers

def _h_search_tables(ctx: ToolDispatchContext, p: dict) -> dict:
    db, kw = ctx.db, str(p.get("keyword") or "").strip().lower()
    limit = min(int(p.get("limit") or 20), RESPONSE_LIMIT)
    stmt = select(AssetTable).where(AssetTable.schema_name.isnot(None))
    # PKG-FIX-2：include_status='excluded' 的表不进 AI 上下文（fail-closed；NULL 视为候选）
    stmt = stmt.where(or_(AssetTable.include_status.is_(None),
                          AssetTable.include_status != "excluded"))
    if kw:
        stmt = stmt.where(or_(
            AssetTable.table_name.ilike(f"%{kw}%"),
            AssetTable.table_name_cn.ilike(f"%{kw}%"),
        ))
    # PKG-FIX-2：system_code/source_code/domain 过滤（消歧跨系统同名表）
    if p.get("system_code"):
        stmt = stmt.where(AssetTable.system_code == str(p["system_code"]))
    if p.get("source_code"):
        stmt = stmt.where(AssetTable.source_code == str(p["source_code"]))
    if p.get("domain"):
        stmt = stmt.where(AssetTable.domain == str(p["domain"]))
    rows = db.scalars(stmt.limit(limit * 3)).all()
    # fail-closed：无 ai_readable 旗标的结构对象在平台无物理列，映射来源=结构资产
    # 可读策略（asset.include_status/平台目录可见性）；此处按目录可见构造再过滤。
    items = filter_ai_readable([
        {"table": f"{t.schema_name}.{t.table_name}", "table_name_cn": t.table_name_cn or "",
         "system_code": t.system_code, "source_code": t.source_code,
         "ai_readable": True}
        for t in rows
    ])[:limit]
    return {"items": items, "total_after_filter": len(items)}


def _h_get_table_schema(ctx: ToolDispatchContext, p: dict) -> dict:
    db = ctx.db
    full = str(p.get("table") or "")
    parts = [x for x in full.split(".") if x.strip()]
    if not parts:
        raise ValueError("table 必填，格式 SCHEMA.TABLE")
    table = parts[-1].upper()
    schema = parts[-2].upper() if len(parts) >= 2 else None
    # PKG-FIX-2：先按目录主行消歧（system_code/source_code 可选），再取该表列；
    # 命中主行时附带 table_name_cn 与 pk，供 AI 直接引用。
    t_stmt = select(AssetTable).where(AssetTable.table_name == table)
    if schema:
        t_stmt = t_stmt.where(AssetTable.schema_name == schema)
    if p.get("system_code"):
        t_stmt = t_stmt.where(AssetTable.system_code == str(p["system_code"]))
    if p.get("source_code"):
        t_stmt = t_stmt.where(AssetTable.source_code == str(p["source_code"]))
    t_row = db.scalars(t_stmt.limit(1)).first()
    col_stmt = select(AssetColumn).where(AssetColumn.table_name == table)
    if t_row is not None:
        col_stmt = col_stmt.where(
            AssetColumn.schema_name == (t_row.schema_name or schema))
        if t_row.system_code:
            # 同名表跨系统消歧；历史行 system_code 为 NULL 时放行（不因缺旗标误伤）
            col_stmt = col_stmt.where(or_(AssetColumn.system_code == t_row.system_code,
                                          AssetColumn.system_code.is_(None)))
    else:
        if schema:
            col_stmt = col_stmt.where(AssetColumn.schema_name == schema)
        elif p.get("system_code"):
            col_stmt = col_stmt.where(AssetColumn.system_code == str(p["system_code"]))
    cols = []
    for c in db.scalars(col_stmt.limit(500)).all():
        cols.append({"name": c.column_name, "type": c.data_type,
                     "comment": c.column_name_cn or c.comment or ""})
    return {
        "table": full,
        "schema_name": (t_row.schema_name if t_row is not None else schema),
        "table_name_cn": (t_row.table_name_cn if t_row is not None else None) or "",
        "pk": (t_row.pk if t_row is not None else None) or "",
        "system_code": (t_row.system_code if t_row is not None else None) or (str(p["system_code"]) if p.get("system_code") else None),
        "columns": cols,
        "column_count": len(cols),
    }


def _h_get_relations(ctx: ToolDispatchContext, p: dict) -> dict:
    db = ctx.db
    full = str(p.get("table") or "")
    parts = [x for x in full.split(".") if x.strip()]
    table = parts[-1].upper() if parts else ""
    schema = parts[-2].upper() if len(parts) >= 2 else None
    sc = str(p.get("system_code") or "").strip() or None
    stmt = select(AssetRelation).where(
        AssetRelation.relation_layer == "formal")
    if sc:
        # PKG-FIX-2：任一端属于该系统即命中（跨 schema/跨端关系不丢）
        stmt = stmt.where(or_(AssetRelation.from_system_code == sc,
                              AssetRelation.to_system_code == sc))
    rels = []
    for r in db.scalars(stmt.limit(2000)).all():
        f_full = ".".join(x for x in [(r.from_schema_name or "").upper(), (r.from_table_name or r.from_table or "").upper()] if x)
        t_full = ".".join(x for x in [(r.to_schema_name or "").upper(), (r.to_table_name or r.to_table or "").upper()] if x)
        f_bare = f_full.split(".")[-1]
        t_bare = t_full.split(".")[-1]
        if table and (f_full != table and t_full != table
                      and f_bare != table and t_bare != table):
            continue
        if schema:
            # PKG-FIX-2：双侧 schema 匹配。旧实现只查 from_schema_name，to 侧跨
            # schema 命中的关系被静默丢弃；裸表名（schema 为空）无法核验时保留。
            exact = (f"{schema}.{table}" == f_full or f"{schema}.{table}" == t_full)
            if not exact:
                f_ok = f_bare == table and ((r.from_schema_name or "").upper() in ("", schema))
                t_ok = t_bare == table and ((r.to_schema_name or "").upper() in ("", schema))
                if not (f_ok or t_ok):
                    continue
        rels.append({"from_table": f_full, "to_table": t_full,
                     "from_columns": r.from_columns, "to_columns": r.to_columns,
                     "join_condition": r.join_condition, "cardinality": r.cardinality,
                     "validation_status": r.validation_status})
        if len(rels) >= RESPONSE_LIMIT:
            break
    return {"table": full, "relations": rels, "count": len(rels)}


def _h_get_path(ctx: ToolDispatchContext, p: dict) -> dict:
    return find_shortest_paths(
        ctx.db, from_table=str(p.get("from") or p.get("from_table") or ""),
        to_table=str(p.get("to") or p.get("to_table") or ""),
        include_candidate=bool(p.get("include_candidate")),
        system_code=p.get("system_code") or None)


def _h_search_columns(ctx: ToolDispatchContext, p: dict) -> dict:
    db, kw = ctx.db, str(p.get("keyword") or "").strip()
    if not kw:
        raise ValueError("keyword 必填")
    limit = min(int(p.get("limit") or 30), RESPONSE_LIMIT)
    stmt = select(AssetColumn).where(
        or_(AssetColumn.column_name.ilike(f"%{kw}%"),
            AssetColumn.column_name_cn.ilike(f"%{kw}%")))
    # PKG-FIX-2：table_name（支持 SCHEMA.TABLE）/system_code 过滤消歧
    if p.get("table_name"):
        tn_parts = [x for x in str(p["table_name"]).split(".") if x.strip()]
        stmt = stmt.where(AssetColumn.table_name == tn_parts[-1].strip().upper()
                          if tn_parts else AssetColumn.table_name == str(p["table_name"]).upper())
        if len(tn_parts) >= 2:
            stmt = stmt.where(AssetColumn.schema_name == tn_parts[-2].strip().upper())
    if p.get("system_code"):
        stmt = stmt.where(AssetColumn.system_code == str(p["system_code"]))
    rows = db.scalars(stmt.limit(limit * 3)).all()
    items = filter_ai_readable([
        {"table": f"{c.schema_name}.{c.table_name}", "column": c.column_name,
         "column_name_cn": c.column_name_cn or "", "data_type": c.data_type,
         "ai_readable": True}
        for c in rows
    ])[:limit]
    return {"items": items, "total_after_filter": len(items)}


def _h_get_graph(ctx: ToolDispatchContext, p: dict) -> dict:
    adj, nodes = load_edges_public(ctx.db, system_code=p.get("system_code") or None)
    kw = str(p.get("keyword") or "").strip().upper()
    node_list = sorted(n for n in nodes if not kw or kw in n)
    edges = []
    seen: set[tuple] = set()
    for src, outs in sorted(adj.items()):
        if kw and kw not in src:
            continue
        for e in outs:
            key = (e["from_table"], e["to_table"], e.get("relation_id"))
            if key in seen:
                continue
            seen.add(key)
            edges.append({"from": e["from_table"], "to": e["to_table"],
                          "layer": e["layer"], "relation_id": e.get("relation_id")})
            if len(edges) >= RESPONSE_LIMIT:
                break
        if len(edges) >= RESPONSE_LIMIT:
            break
    return {"nodes": node_list[:RESPONSE_LIMIT], "edges": edges,
            "truncated": len(node_list) > RESPONSE_LIMIT or len(edges) >= RESPONSE_LIMIT}


def _h_get_graph_neighbors(ctx: ToolDispatchContext, p: dict) -> dict:
    adj, _n = load_edges_public(ctx.db, system_code=p.get("system_code") or None)
    table = str(p.get("table") or "").upper()
    depth = min(max(int(p.get("depth") or 1), 1), 2)
    if table not in adj:
        return {"table": table, "neighbors": [], "depth": depth}
    frontier = {table}
    seen: set[str] = {table}
    edges: list[dict] = []
    for _ in range(depth):
        nxt_frontier: set[str] = set()
        for node in frontier:
            for e in adj.get(node, []):
                edges.append({"from": e["from_table"], "to": e["to_table"],
                              "join_condition": e.get("join_condition"),
                              "from_columns": e["from_columns"], "to_columns": e["to_columns"],
                              "layer": e["layer"], "relation_id": e.get("relation_id")})
                if e["_neighbor"] not in seen:
                    seen.add(e["_neighbor"])
                    nxt_frontier.add(e["_neighbor"])
        frontier = nxt_frontier
    return {"table": table, "neighbors": sorted(seen - {table}), "edges": edges[:RESPONSE_LIMIT], "depth": depth}


def load_edges_public(db, *, system_code: str | None = None):
    """暴露 load_edges（默认 formal 层）给 graph 工具。"""
    from .ai_graph_paths import load_edges

    return load_edges(db, system_code=system_code, layers=("formal",))


def _h_get_system_context(ctx: ToolDispatchContext, p: dict) -> dict:
    system_code = str(p.get("system_code") or "")
    if not system_code:
        raise ValueError("system_code 必填")
    scoped = build_scoped_metadata_index(ctx.db, system_code)
    tables = []
    for (schema, table), meta in sorted(scoped.items())[:min(int(p.get("max_tables") or 30), RESPONSE_LIMIT)]:
        if meta.get("ambiguous"):
            continue
        tables.append({"schema_name": schema, "table_name": table,
                       "table_name_cn": meta.get("table_name_cn") or "",
                       "columns": sorted(meta["columns"])[:100]})
    return {"system_code": system_code, "tables": tables, "table_count": len(tables)}


def _h_list_value_domains(ctx: ToolDispatchContext, p: dict) -> dict:
    from .value_domain_service import confirmed_domains_for_injection

    system_code = p.get("system_code") or None
    rows = confirmed_domains_for_injection(ctx.db, system_code=system_code)
    for key in ("schema_name", "table_name", "column_name", "domain_kind"):
        v = p.get(key)
        if v:
            v_up = str(v).upper()
            rows = [r for r in rows if str(r.get(key) or "").upper() == v_up]
    limit = min(int(p.get("limit") or 50), RESPONSE_LIMIT)
    return {"value_domains": rows[:limit], "total": len(rows), "truncated": len(rows) > limit}


def _h_search_value_domains(ctx: ToolDispatchContext, p: dict) -> dict:
    """新增：按业务词搜索 confirmed 值域（meaning/code 命中）。"""
    from .value_domain_service import confirmed_domains_for_injection

    kw = str(p.get("keyword") or "").strip().lower()
    if not kw:
        raise ValueError("keyword 必填")
    rows = confirmed_domains_for_injection(ctx.db, system_code=p.get("system_code") or None)
    hits = [r for r in rows
            if kw in str(r.get("meaning") or "").lower()
            or kw in str(r.get("code") or "").lower()
            or kw in str(r.get("column_name") or "").lower()]
    limit = min(int(p.get("limit") or 30), RESPONSE_LIMIT)
    return {"items": hits[:limit], "total": len(hits), "truncated": len(hits) > limit}


def _h_search_recipes(ctx: ToolDispatchContext, p: dict) -> dict:
    """新增：搜索已允许 AI 读取的查询配方（只读元数据，不泄露未授权 SQL 全文）。"""
    from ..models.query_asset import AssetQueryDefinition, AssetQueryVersion

    db, kw = ctx.db, str(p.get("keyword") or "").strip().lower()
    stmt = select(AssetQueryDefinition).where(AssetQueryDefinition.ai_readable.is_(True))
    if kw:
        stmt = stmt.where(or_(AssetQueryDefinition.query_code.ilike(f"%{kw}%"),
                              AssetQueryDefinition.title.ilike(f"%{kw}%")))
    defs = db.scalars(stmt.limit(RESPONSE_LIMIT)).all()
    items = []
    for d in defs:
        ver = db.scalar(select(AssetQueryVersion).where(
            AssetQueryVersion.query_code == d.query_code,
            AssetQueryVersion.is_active.is_(True)))
        if ver is None:
            continue
        items.append({"query_code": d.query_code, "title": d.title,
                      "version": ver.version, "dialect": ver.dialect,
                      "sql_sha256": ver.sql_sha256,
                      "sql_available": "full_read_permission_required"})
    return {"items": items, "count": len(items)}


_HANDLERS: dict[str, Callable[[ToolDispatchContext, dict], dict]] = {
    "search_tables": _h_search_tables,
    "get_table_schema": _h_get_table_schema,
    "get_relations": _h_get_relations,
    "get_path": _h_get_path,
    "search_columns": _h_search_columns,
    "get_graph": _h_get_graph,
    "get_graph_neighbors": _h_get_graph_neighbors,
    "get_system_context": _h_get_system_context,
    "list_value_domains": _h_list_value_domains,
    "search_value_domains": _h_search_value_domains,
    "search_recipes": _h_search_recipes,
}
