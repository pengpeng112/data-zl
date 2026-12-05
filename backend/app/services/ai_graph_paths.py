"""PKG-DAY3-PRO S1：最短关联路径（多条等长/正式优先/候选显式）。

合同（D3-S1 最短路径）：
- get_path 最多 4 跳、最多 3 条等长最短路径；节点/边/队列预算 + truncated。
- 基于正式有效边先 BFS；未找到且用户显式允许 candidate 时才找候选（不默认为业务真值）。
- 每跳包含物理端点、from_columns/to_columns、join_condition、cardinality、关系 id/层/验证状态。
- 无合法两侧列和条件的边不产出 SQL 片段（edge_usable=False 只展示证据）。
- 跨系统/跨源路径仅概念展示，默认不生成单库 SQL。
"""
from __future__ import annotations

from collections import deque
from typing import Any

from sqlalchemy import select

from ..models.asset import AssetRelation

MAX_HOPS = 4
MAX_PATHS = 3
MAX_QUEUE_NODES = 5000
MAX_EDGES_SCAN = 20000

FORMAL_STATUSES = {
    "validated", "a", "a_rechecked", "formal", "active", "verified",
    "approved", "manual_reviewed", "sample_verified", "user_confirmed",
    "user_confirmed_mapping", "user_confirmed_parallel_sources",
}


def _norm_table(value: str | None, schema_name: str | None = None, table_name: str | None = None) -> str:
    """物理端点统一二段名（SCHEMA.TABLE）；缺 schema 用裸表名。"""
    if table_name:
        s = (schema_name or "").upper()
        t = table_name.upper()
        return f"{s}.{t}" if s else t
    parts = [p for p in str(value or "").split(".") if p.strip()]
    if len(parts) >= 2:
        return f"{parts[-2].upper()}.{parts[-1].upper()}"
    return (parts[-1].upper() if parts else "")


def _split_cols(value: str | None) -> list[str]:
    return [c.strip().upper() for c in (value or "").replace("+", ",").split(",") if c.strip()]


def _edge_usable(meta: dict[str, Any], edge_tables: dict[str, set[str]] | None) -> bool:
    """边可用于 SQL 片段：两侧列齐、条数相等、join_condition 非空。
    edge_tables 提供时校验两侧列在表列清单内。"""
    fc = _split_cols(meta.get("from_columns"))
    tc = _split_cols(meta.get("to_columns"))
    if not fc or not tc or len(fc) != len(tc) or not meta.get("join_condition"):
        return False
    if edge_tables is not None:
        fcols = edge_tables.get(_norm_table(meta.get("_from_full")), set())
        tcols = edge_tables.get(_norm_table(meta.get("_to_full")), set())
        if fcols and not set(fc).issubset(fcols):
            return False
        if tcols and not set(tc).issubset(tcols):
            return False
    return True


def load_edges(
    db, *, system_code: str | None = None, layers: tuple[str, ...] = ("formal",)
) -> tuple[dict[str, list[dict]], dict[str, dict]]:
    """邻接表（无向）：节点 → 出边列表；默认仅 formal 层。"""
    adj: dict[str, list[dict]] = {}
    nodes: dict[str, dict] = {}
    scanned = 0
    for r in db.scalars(select(AssetRelation)).all():
        scanned += 1
        if scanned > MAX_EDGES_SCAN:
            break
        layer = (r.relation_layer or "formal").lower()
        status = (r.validation_status or "").lower()
        if layer not in layers:
            continue
        if layer == "formal" and status and status not in FORMAL_STATUSES:
            continue
        f_full = _norm_table(r.from_table, r.from_schema_name, r.from_table_name)
        t_full = _norm_table(r.to_table, r.to_schema_name, r.to_table_name)
        if not f_full or not t_full:
            continue
        if system_code:
            fs = (r.from_system_code or system_code)
            ts = (r.to_system_code or system_code)
            if fs != system_code or ts != system_code:
                continue
        meta = {
            "relation_id": r.id,
            "rel_id": r.rel_id,
            "layer": layer,
            "validation_status": r.validation_status,
            "cardinality": r.cardinality,
            "join_condition": r.join_condition,
            "from_columns": _split_cols(r.from_columns),
            "to_columns": _split_cols(r.to_columns),
            "from_table": f_full,
            "to_table": t_full,
            "confidence": r.confidence,
            "system_code": r.from_system_code or r.to_system_code,
        }
        adj.setdefault(f_full, []).append({**meta, "_neighbor": t_full})
        adj.setdefault(t_full, []).append({**meta, "_neighbor": f_full})
        nodes.setdefault(f_full, {"table": f_full})
        nodes.setdefault(t_full, {"table": t_full})
    return adj, nodes


def _hop_from_edge(edge: dict[str, Any], from_table: str) -> dict[str, Any]:
    """按行走方向物化一跳（无向边双向取用）。"""
    forward = edge["from_table"] == from_table
    fc = edge["from_columns"] if forward else edge["to_columns"]
    tc = edge["to_columns"] if forward else edge["from_columns"]
    cond = edge.get("join_condition") or ""
    if not forward:
        # 条件翻转：a.col = b.col → b.col = a.col（简单等价交换，不改语义）
        cond = _swap_condition(cond, edge["from_table"], edge["to_table"])
    return {
        "from_table": from_table,
        "to_table": edge["_neighbor"],
        "from_columns": fc,
        "to_columns": tc,
        "join_condition": cond,
        "cardinality": edge.get("cardinality"),
        "relation_id": edge.get("relation_id"),
        "rel_id": edge.get("rel_id"),
        "layer": edge.get("layer"),
        "validation_status": edge.get("validation_status"),
        "edge_usable": bool(fc) and bool(tc) and len(fc) == len(tc) and bool(edge.get("join_condition")),
    }


def _swap_condition(cond: str, a: str, b: str) -> str:
    """把 join_condition 里的 a→b 侧对调（按子句段交换包含表名的比较段）。"""
    out_parts = []
    for part in cond.split(" AND "):
        if a in part and b in part:
            segs = part.split("=", 1)
            if len(segs) == 2:
                out_parts.append("=".join([segs[1].strip(), segs[0].strip()]))
                continue
        out_parts.append(part.strip())
    return " AND ".join(out_parts)


def find_shortest_paths(
    db,
    *,
    from_table: str,
    to_table: str,
    max_hops: int = MAX_HOPS,
    include_candidate: bool = False,
    system_code: str | None = None,
) -> dict[str, Any]:
    """BFS 全部等长最短路径（≤3 条）。最短优先、同长正式优先：
    先在 formal+candidate 全图找最短跳数；若 formal-only 图同跳数可达，则只返回
    正式路径；否则返回 mixed 路径并显著标注候选不作为业务真值。
    include_candidate=False 时只查 formal。"""
    if max_hops > MAX_HOPS:
        max_hops = MAX_HOPS
    start = _norm_table(from_table)
    goal = _norm_table(to_table)
    if not start or not goal:
        raise ValueError("from/to 表不能为空")
    if start == goal:
        return {"found": True, "paths": [], "hops": 0, "note": "起终同表，无需路径", "truncated": False}

    formal_adj, _nodes = load_edges(db, system_code=system_code, layers=("formal",))
    formal_result = _bfs_multi(formal_adj, start, goal, max_hops)
    if include_candidate:
        # 全局最短优先：candidate 直连可能比 formal 绕行更短。
        # mixed 找全局最短跳数；formal-only 图在同跳数可达时才优先返回正式路径。
        all_adj, _n3 = load_edges(db, system_code=system_code, layers=("formal", "candidate"))
        mixed_result = _bfs_multi(all_adj, start, goal, max_hops)
        if not mixed_result["found"]:
            return {"found": False, "paths": [], "hops": 0,
                    "truncated": mixed_result.get("truncated", False) or formal_result.get("truncated", False),
                    "note": "未找到关联路径（含候选）"}
        formal_same = (_bfs_multi(formal_adj, start, goal, min(mixed_result["hops"], max_hops))
                       if not formal_result["found"] or formal_result["hops"] != mixed_result["hops"]
                       else formal_result)
        if formal_same.get("found") and formal_same.get("hops") == mixed_result["hops"]:
            return {**formal_same, "layer": "formal"}
        return {**mixed_result, "layer": "mixed",
                "note": "路径含 candidate 边，不作为业务真值；SQL 生效需正式关系"}
    if formal_result["found"]:
        return {**formal_result, "layer": "formal"}
    return {"found": False, "paths": [], "hops": 0, "truncated": formal_result.get("truncated", False),
            "note": "未找到正式关联路径；可用 include_candidate 显式找候选"}


def _bfs_multi(
    adj: dict[str, list[dict]], start: str, goal: str, max_hops: int, *, layer: str = "formal"
) -> dict[str, Any]:
    """分层 BFS：找到目标层后在该层内收集全部等长路径（≤MAX_PATHS）。"""
    visited_depth: dict[str, int] = {start: 0}
    q: deque[tuple[str, dict[str, Any] | None]] = deque([(start, None)])
    meet_depth: int | None = None
    queue_budget = MAX_QUEUE_NODES
    truncated = False

    # 第一层循环：BFS 找最短跳数
    while q:
        cur, _ = q.popleft()
        d = visited_depth[cur]
        if meet_depth is not None and d >= meet_depth:
            continue
        if d >= max_hops:
            continue
        for edge in adj.get(cur, []):
            nxt = edge["_neighbor"]
            if queue_budget <= 0:
                truncated = True
                break
            queue_budget -= 1
            if nxt == goal:
                meet_depth = d + 1
            if nxt not in visited_depth:
                visited_depth[nxt] = d + 1
                q.append((nxt, edge))
        if truncated:
            break
    if meet_depth is None:
        return {"found": False, "paths": [], "hops": 0, "truncated": truncated}

    # 第二层：DFS 回溯收集等长路径（边不重复、节点可重复但不走回头）
    paths: list[list[dict]] = []
    path_budget = 2000

    def dfs(cur: str, depth: int, hops: list[dict], used_edges: set[int]) -> None:
        nonlocal path_budget
        if len(paths) >= MAX_PATHS or path_budget <= 0:
            return
        if depth == meet_depth:
            if cur == goal:
                paths.append([dict(h) for h in hops])
            return
        for edge in adj.get(cur, []):
            path_budget -= 1
            if path_budget <= 0 or len(paths) >= MAX_PATHS:
                return
            eid = edge.get("relation_id") or id(edge)
            if eid in used_edges:
                continue
            nxt = edge["_neighbor"]
            nd = visited_depth.get(nxt)
            if nd is not None and nd == depth + 1:
                dfs(nxt, depth + 1, hops + [_hop_from_edge(edge, cur)], used_edges | {eid})

    dfs(start, 0, [], set())
    # 逐路径物化方向
    return {
        "found": True,
        "hops": meet_depth,
        "paths": paths,
        "path_count": len(paths),
        "truncated": truncated or path_budget <= 0,
    }
