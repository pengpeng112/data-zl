"""PKG-DAY3-PRO S1 + PKG-FIX-2：资产问答助手（本地确定性引擎 + 可选模型润色）。

合同（D3-S1 问答）：
- 本地引擎先检索并组织回答；confirmed/pending/conflicted 分卡标记，pending/
  conflicted 可展示但明确未确认，不作为 SQL 过滤权威；confirmed 仍排除未裁决冲突。
- 模型是可选润色：配置缺失/网络失败/超时/非法输出 → 200 + local_knowledge_engine
  + 温和降级说明，本地证据不失效；认证/参数/DB 故障仍 403/422/5xx。
- 模型输入 < min(20000 字节, 配置减前缀余量)，只含脱敏证据；模型新增表/码值/关系
  无法在证据定位时不得呈现为事实，回退本地回答。
- 返回 answer_markdown/engine_mode/matched_tables/join_paths/matched_columns/
  value_domains/recipes/pitfalls/join_sql_snippet/suggested_questions + evidence 引用。

PKG-FIX-2 修复（本文件）：
- 双表寻径错配：未显式传 from/to 时不再盲目取总分最高前两张表；问题含
  「和/与/关联/连接/JOIN」分隔两概念时，分别取各侧概念最高分表对寻径；未分隔时
  对 matched_tables[:4] 两两探测 formal 路径，取首个命中对。
- JOIN 骨架合法性：_build_join_skeleton 按路径节点分配 t1/t2/t3... 别名，ON 条件
  由结构化 from_columns/to_columns 生成（原实现别名不进 ON 子句，Oracle/PG 均会
  报列无效）；原 join_condition 含常量过滤时行尾注释提示人工核对；sqlglot 只读
  解析做语法自检，失败时明确标注而非静默输出。
- 医院避坑知识库：读取 tools/.cache/ai_nav/01_HOSPITAL_PITFALLS_DIGEST.json
  （缺失时用内置精简规则），按问题关键词 + 命中表名匹配，返回可追溯的 pitfalls。
- context_table：问答围绕指定表展开——上下文表置顶、检索其 formal 邻居、主键、
  值域与到其他命中表的路径。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .ai_graph_paths import find_shortest_paths, load_edges
from .ai_sql_enhancer import SYNONYM_TABLE, build_scoped_metadata_index, resolve_dialect_or_default
from .value_domain_service import confirmed_domains_for_injection

MAX_EVIDENCE_BYTES = 20000


# ---------------------------------------------------------------- 检索

def _extract_terms(question: str) -> set[str]:
    q = (question or "").lower()
    terms = set(re.findall(r"[a-z_][a-z0-9_]{2,}", q))
    for cn_word, syns in SYNONYM_TABLE.items():
        if cn_word in q:
            terms.add(cn_word)
            terms.update(s.lower() for s in syns)
    # 中文 2-3 字片段（问题本身出现的中文词）
    for seg in re.findall(r"[\u4e00-\u9fa5]{2,3}", q):
        terms.add(seg)
    return {t for t in terms if t}


# ---------------------------------------------------------------- 避坑知识库

_PITFALL_DIGEST_REL = "tools/.cache/ai_nav/01_HOSPITAL_PITFALLS_DIGEST.json"
_PITFALL_KB_CACHE: list[dict[str, Any]] | None = None

# 按 digest 条目 no 约定的触发关键词（问题或命中表含任一即匹配，matched_by 可追溯）
_PITFALL_KEYWORDS: dict[int, list[str]] = {
    1: ["连接", "直连", "账号", "密码", "登录", "客户端", "nav"],
    2: ["oracle", "旧版", "thick", "instantclient", "rownum", "fetch first", "版本"],
    3: ["lab_result", "检验结果", "亿行", "全表扫描", "test_no"],
    4: ["oper_id", "手术名称", "med_operation_name", "operation"],
    5: ["exam_class", "检查类别", "磁共振", "ct"],
    6: ["值域", "离院方式", "discharge_disposition", "急诊", "operation_emergency_indicator",
        "病理", "门诊疾病谱", "麻醉"],
    7: ["exam_report", "检查报告"],
    8: ["主键", "关联", "join", "patient_id", "visit_id", "outpatient_num", "test_no", "exam_no"],
    9: ["dblink", "sjzx", "前置机", "v_emr"],
}

# digest 文件缺失时的内置精简版（与 01_HOSPITAL_PITFALLS_DIGEST.json 同源口径）
_BUILTIN_PITFALLS: list[dict[str, Any]] = [
    {"no": 1, "title": "本机不直连业务源库",
     "detail": "查询一律经平台登记的 8.83 受控连接器或既有批准跳板；凭据不进仓库。"},
    {"no": 3, "title": "HIS.LAB_RESULT 约 1 亿行",
     "detail": "必须用 TEST_NO 等业务键限定，禁止全表扫描；返回行数上限不能替代扫描范围控制。"},
    {"no": 6, "title": "字段值域禁止猜测",
     "detail": "离院方式 PAT_VISIT.DISCHARGE_DISPOSITION：4=非医嘱离院、5=死亡；手术急诊标志 "
               "OPERATION.OPERATION_EMER_INDICATOR：2=急诊；病理数据在 ODS BL schema。"},
    {"no": 7, "title": "EXAM_REPORT 无 PATIENT_ID",
     "detail": "检查报告必须经 EXAM_NO 关联 EXAM_MASTER 才能取到患者维度。"},
    {"no": 8, "title": "HIS 万能主键",
     "detail": "住院 PATIENT_ID+VISIT_ID；门诊 OUTPATIENT_NUM；检验 TEST_NO；检查 EXAM_NO。"},
]


def _pitfall_keywords(no: int, title: str, detail: str) -> list[str]:
    kws = _PITFALL_KEYWORDS.get(no)
    if kws:
        return kws
    # digest 新增条目（无约定关键词）时按标题/正文自动派生，保证可匹配
    derived = re.findall(r"[a-z_][a-z0-9_]{2,}|[\u4e00-\u9fa5]{2,3}",
                          f"{title} {detail}".lower())
    seen: set[str] = set()
    return [w for w in derived if not (w in seen or seen.add(w))][:8]


def _load_pitfall_kb() -> list[dict[str, Any]]:
    """加载医院避坑知识库（digest JSON 优先，缺失时内置精简版）。

    只读本地文件与内置规则，不触任何数据库；结果进程内缓存。
    """
    global _PITFALL_KB_CACHE
    if _PITFALL_KB_CACHE is not None:
        return _PITFALL_KB_CACHE
    entries: list[dict[str, Any]] = []
    for base in (Path.cwd(), Path(__file__).resolve().parents[3]):
        try:
            raw = json.loads((base / _PITFALL_DIGEST_REL).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for item in raw.get("pitfalls") or []:
            no = int(item.get("no") or 0)
            title = str(item.get("title") or "").strip()
            detail = str(item.get("detail") or "").strip()
            if title:
                entries.append({"no": no, "title": title, "detail": detail,
                                "keywords": _pitfall_keywords(no, title, detail)})
        break
    if not entries:
        entries = [{"no": int(b["no"]), "title": b["title"], "detail": b["detail"],
                    "keywords": _pitfall_keywords(int(b["no"]), b["title"], b["detail"])}
                   for b in _BUILTIN_PITFALLS]
    entries.sort(key=lambda e: e["no"])
    _PITFALL_KB_CACHE = entries
    return entries


def _match_pitfalls(question: str, terms: set[str],
                   matched_tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按问题关键词 + 命中表名匹配避坑条目；matched_by 说明命中依据。"""
    hay_q = f"{question or ''} {' '.join(sorted(terms))}".lower()
    hay_t = " ".join(t["full_name"] for t in matched_tables).lower()
    hits: list[dict[str, Any]] = []
    for entry in _load_pitfall_kb():
        matched_by: list[str] = []
        for kw in entry["keywords"]:
            if kw in hay_q:
                matched_by.append(f"问题含「{kw}」")
            elif kw in hay_t:
                matched_by.append(f"命中表含「{kw}」")
        if matched_by:
            detail = entry["detail"]
            if len(detail) > 400:
                detail = detail[:400] + "…"
            hits.append({"title": entry["title"], "detail": detail,
                         "matched_by": sorted(set(matched_by))[:3]})
    return hits[:6]


# ---------------------------------------------------------------- 表打分与双概念定位

def _norm_full(name: str | None) -> str | None:
    """SCHEMA.TABLE 归一（大写二段名；缺 schema 用裸表名）。"""
    parts = [p for p in str(name or "").split(".") if p.strip()]
    if not parts:
        return None
    if len(parts) >= 2:
        return f"{parts[-2].strip().upper()}.{parts[-1].strip().upper()}"
    return parts[-1].strip().upper()


def _score_table_entry(full: str, table: str, meta: dict[str, Any],
                       terms: set[str]) -> dict[str, Any] | None:
    """单表打分（原 retrieve_evidence 内联逻辑抽出，供双概念两侧复用）。"""
    score = 0
    reasons: list[str] = []
    for t in terms:
        if t == table.lower():
            score += 6
            reasons.append(f"表名命中 {t}")
        elif t in table.lower():
            score += 3
            reasons.append(f"表名包含 {t}")
        if (meta.get("table_name_cn") or "") and t in meta["table_name_cn"].lower():
            score += 4
            reasons.append(f"表中文名命中「{meta['table_name_cn']}」")
    col_hit = 0
    for col in meta["columns"]:
        col_lower = col.lower()
        label = meta["column_labels"].get(col, "")
        for t in terms:
            if t == col_lower or (label and t in label.lower()):
                col_hit += 1
                break
    if score > 0 or col_hit:
        score = score + min(col_hit, 3)
        if col_hit:
            reasons.append(f"命中该表字段 {col_hit} 个（含中文名）")
        return {"score": score, "full_name": full,
                "table_name_cn": meta.get("table_name_cn") or "",
                "pk": meta.get("pk") or "",
                "reasons": sorted(set(reasons))[:6]}
    return None


_CONCEPT_SPLIT_RE = re.compile(
    r"[和与跟]|关联到|连接到|连到|怎么关联|如何关联|怎么join|关联|连接|join", re.IGNORECASE)


def _split_two_concepts(question: str) -> tuple[str, str] | None:
    """问题含「和/与/关联/连接/JOIN」分隔两概念 → (左, 右)；无法分隔返回 None。"""
    parts = [p.strip(" ，,。?？!！;；:：") for p in _CONCEPT_SPLIT_RE.split(question or "")]
    parts = [p for p in parts if len(p) >= 2]
    if len(parts) >= 2:
        return parts[0], parts[1]
    return None


def _best_table_for_side(scoped: dict[tuple[str, str], dict[str, Any]],
                         side_text: str) -> dict[str, Any] | None:
    """按单侧概念文本取最高分表（确定性：同分按全名排序取小）。"""
    terms = _extract_terms(side_text)
    if not terms:
        return None
    best: dict[str, Any] | None = None
    for (schema, table), meta in scoped.items():
        if meta.get("ambiguous"):
            continue
        entry = _score_table_entry(f"{schema}.{table}", table, meta, terms)
        if not entry:
            continue
        if (best is None or entry["score"] > best["score"]
                or (entry["score"] == best["score"] and entry["full_name"] < best["full_name"])):
            best = entry
    return best if best and best["score"] > 0 else None


def _probe_pair_paths(db, matched_tables: list[dict[str, Any]],
                      system_code: str) -> tuple[dict[str, Any] | None, list[tuple[str, str]]]:
    """matched_tables[:4] 按分数序两两探测 formal 最短路径，取首个命中对。"""
    tried: list[tuple[str, str]] = []
    cand = matched_tables[:4]
    for i in range(len(cand)):
        for j in range(i + 1, len(cand)):
            r = find_shortest_paths(db, from_table=cand[i]["full_name"],
                                   to_table=cand[j]["full_name"],
                                   include_candidate=False, system_code=system_code)
            tried.append((cand[i]["full_name"], cand[j]["full_name"]))
            if r["found"]:
                return r, tried
    return None, tried


def retrieve_evidence(db, *, question: str, system_code: str,
                      source_code: str | None = None,
                      from_table: str | None = None,
                      to_table: str | None = None,
                      context_table: str | None = None) -> dict[str, Any]:
    """确定性检索：表/列/关系/路径/confirmed 值域/配方/避坑提示。全部只读元数据。"""
    from ..models.query_asset import AssetQueryDefinition, AssetQueryVersion

    scoped = build_scoped_metadata_index(db, system_code, source_code=source_code)
    terms = _extract_terms(question)

    ctx_norm = _norm_full(context_table)
    ctx_entry: dict[str, Any] | None = None
    ctx_full: str | None = None
    if ctx_norm:
        # 在 scoped 内解析上下文表（优先精确二段名；裸表名取首个非歧义命中）
        for (schema, table), meta in scoped.items():
            if f"{schema}.{table}" == ctx_norm or table == ctx_norm:
                if not meta.get("ambiguous"):
                    ctx_full = f"{schema}.{table}"
                    ctx_entry = {"score": 0, "full_name": ctx_full,
                                 "table_name_cn": meta.get("table_name_cn") or "",
                                 "pk": meta.get("pk") or "",
                                 "reasons": ["上下文表（当前问答焦点）"]}
                    break

    matched_tables: list[dict[str, Any]] = []
    matched_columns: list[dict[str, Any]] = []
    for (schema, table), meta in scoped.items():
        if meta.get("ambiguous"):
            continue
        full = f"{schema}.{table}"
        entry = _score_table_entry(full, table, meta, terms)
        if entry:
            matched_tables.append(entry)
        for col in meta["columns"]:
            col_score = 0
            label = meta["column_labels"].get(col, "")
            for t in terms:
                if t == col.lower():
                    col_score += 4
                elif t in col.lower():
                    col_score += 2
                elif label and t in label.lower():
                    col_score += 2
            if col_score > 0:
                matched_columns.append({"table": full, "column": col,
                                        "column_name_cn": label, "score": col_score})
    matched_tables.sort(key=lambda x: (-x["score"], x["full_name"]))
    if ctx_entry:
        # PKG-FIX-2：上下文表置顶（哪怕问题本身没提它），问答围绕它展开
        matched_tables = ([ctx_entry]
                          + [t for t in matched_tables if t["full_name"] != ctx_full])
    matched_tables = matched_tables[:8]
    matched_columns.sort(key=lambda x: -x["score"])
    matched_columns = matched_columns[:20]

    # 路径：显式 from/to > 上下文表 > 双概念分隔 > 前 4 张两两探测
    join_paths: list[dict[str, Any]] = []
    path_note = ""
    if from_table and to_table:
        join_paths.append(find_shortest_paths(db, from_table=from_table, to_table=to_table,
                                              include_candidate=False, system_code=system_code))
    elif ctx_full:
        partner = next((t for t in matched_tables if t["full_name"] != ctx_full), None)
        if partner:
            r = find_shortest_paths(db, from_table=ctx_full, to_table=partner["full_name"],
                                    include_candidate=False, system_code=system_code)
            if r["found"]:
                join_paths.append(r)
            else:
                path_note = (f"上下文表 {ctx_full} 与命中表 {partner['full_name']} 之间无 "
                             "formal 路径；可用 from/to 显式寻径或 include_candidate 找候选")
        else:
            path_note = (f"围绕上下文表 {ctx_full} 检索；未命中其他表，"
                         "可补充问题关键词或用 from/to 显式寻径")
    else:
        sides = _split_two_concepts(question)
        side_a = side_b = None
        if sides:
            side_a = _best_table_for_side(scoped, sides[0])
            side_b = _best_table_for_side(scoped, sides[1])
        if side_a and side_b and side_a["full_name"] != side_b["full_name"]:
            r = find_shortest_paths(db, from_table=side_a["full_name"],
                                   to_table=side_b["full_name"],
                                   include_candidate=False, system_code=system_code)
            path_note = f"已按问题两侧概念定位表：{side_a['full_name']} ↔ {side_b['full_name']}"
            if r["found"]:
                join_paths.append(r)
            else:
                path_note += "；两表间无 formal 路径，可用 from/to 显式寻径或 include_candidate 找候选"
        else:
            r, tried = _probe_pair_paths(db, matched_tables, system_code)
            if r:
                join_paths.append(r)
            else:
                names = "、".join(f"{a}↔{b}" for a, b in tried) or "（命中表不足两张）"
                path_note = (f"已对命中前 {min(len(matched_tables), 4)} 张表两两探测 formal 路径"
                             f"（{names}），均未找到；可用 from/to 显式寻径或 include_candidate 找候选")

    # 上下文表的 formal 直接邻居（证据展示，供前端「上下文表」段渲染）
    context_neighbors: list[dict[str, Any]] = []
    if ctx_full and not (from_table and to_table):
        adj, _nodes = load_edges(db, system_code=system_code, layers=("formal",))
        seen_n: set[str] = set()
        for e in adj.get(ctx_full, []):
            nb = e.get("_neighbor") or ""
            if not nb or nb in seen_n:
                continue
            seen_n.add(nb)
            context_neighbors.append({
                "table": nb,
                "join_condition": e.get("join_condition"),
                "from_columns": e.get("from_columns"),
                "to_columns": e.get("to_columns"),
                "relation_id": e.get("relation_id"),
            })
            if len(context_neighbors) >= 8:
                break

    # confirmed 值域（限命中表，含上下文表）
    domains = confirmed_domains_for_injection(db, system_code=system_code)
    hit_tables = {t["full_name"].upper() for t in matched_tables}
    vd_hit = [d for d in domains
              if f"{(d.get('schema_name') or '').upper()}.{(d.get('table_name') or '').upper()}" in hit_tables]

    # 配方（ai_readable 的 active 查询）
    recipes = []
    for d in db.scalars(select(AssetQueryDefinition).where(
            AssetQueryDefinition.ai_readable.is_(True)).limit(50)).all():
        title = (d.title or "").lower()
        if terms & {w for w in re.split(r"[\s/（）()]+", title) if len(w) >= 2} or any(
                t in title for t in terms if len(t) >= 2):
            ver = db.scalar(select(AssetQueryVersion).where(
                AssetQueryVersion.query_code == d.query_code,
                AssetQueryVersion.is_active.is_(True)))
            if ver:
                recipes.append({"query_code": d.query_code, "title": d.title,
                                "version": ver.version, "dialect": ver.dialect,
                                "sql_sha256": ver.sql_sha256})

    dialect = resolve_dialect_or_default(db, system_code, source_code)
    return {
        "terms": sorted(terms),
        "matched_tables": matched_tables,
        "matched_columns": matched_columns,
        "join_paths": join_paths,
        "path_note": path_note,
        "value_domains": vd_hit[:30],
        "recipes": recipes[:5],
        "dialect": dialect,
        "pitfalls": _match_pitfalls(question, terms, matched_tables),
        "context_table": ctx_full,
        "context_entry": ctx_entry,
        "context_neighbors": context_neighbors,
    }


# ---------------------------------------------------------------- 回答组织

def _extra_condition_note(cond: str | None, fc: list[str], tc: list[str]) -> str:
    """join_condition 中超出结构化列对的常量/过滤条件（提示人工核对）。"""
    if not cond:
        return ""
    pair_cols = {c.upper() for c in fc} | {c.upper() for c in tc}
    extras: list[str] = []
    for tok in [t.strip() for t in re.split(r"\bAND\b", cond, flags=re.IGNORECASE) if t.strip()]:
        ids = {p.split(".")[-1].upper()
               for p in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", tok)}
        if ids and ids <= pair_cols:
            continue  # 纯列对等值条件，已由结构化列生成
        extras.append(tok)
    return " ; ".join(extras[:3])


def _hop_join_on(hop: dict[str, Any], alias_l: str, alias_r: str) -> tuple[str, str | None]:
    """一跳 → (ON 条件, 额外常量过滤注释)。别名始终出现在列引用前。"""
    fc = [str(c).upper() for c in (hop.get("from_columns") or [])]
    tc = [str(c).upper() for c in (hop.get("to_columns") or [])]
    if not fc or not tc or len(fc) != len(tc):
        return "-- 关系列不全，需人工补齐 ON 条件", None
    on = " AND ".join(f"{alias_l}.{c} = {alias_r}.{t}" for c, t in zip(fc, tc))
    return on, _extra_condition_note(hop.get("join_condition"), fc, tc)


def _build_join_skeleton(hops: list[dict[str, Any]]) -> str:
    """按路径节点分配 t1/t2/t3... 别名的 JOIN 骨架（合法 SQL，只读元数据生成）。"""
    aliases: dict[str, str] = {}

    def _alias(table: str) -> str:
        if table not in aliases:
            aliases[table] = f"t{len(aliases) + 1}"
        return aliases[table]

    lines = [f"FROM {hops[0]['from_table']} {_alias(hops[0]['from_table'])}"]
    for h in hops:
        a = _alias(h["from_table"])
        b = _alias(h["to_table"])
        on, extra = _hop_join_on(h, a, b)
        line = f"LEFT JOIN {h['to_table']} {b} ON {on}"
        if extra:
            line += f"  -- 原关系含常量过滤「{extra}」，人工核对后再纳入"
        lines.append(line)
    return "\n".join(lines)


def _skeleton_syntax_check(sql: str, dialect: str | None) -> bool:
    """sqlglot 只读解析自检（纯语法，不执行）；任何失败仅降级标注。"""
    try:
        import sqlglot

        gdialect = {"postgres": "postgres", "mysql": "mysql", "mssql": "tsql"}.get(
            (dialect or "oracle").lower(), "oracle")
        sqlglot.parse_one(f"SELECT *\n{sql}", read=gdialect)
        return True
    except Exception:
        return False


def _format_path_section(path_result: dict[str, Any],
                         dialect: str | None = None) -> tuple[str, str | None]:
    """路径 → markdown 段 + 可复制 JOIN 片段（仅全部边 usable；别名合法可解析）。"""
    if not path_result.get("found"):
        return "", None
    lines: list[str] = []
    snippet: str | None = None
    for pi, hops in enumerate(path_result.get("paths", [])[:3], 1):
        lines.append(f"**路径 {pi}**（{len(hops)} 跳，层={path_result.get('layer')}）")
        usable = True
        for h in hops:
            if not h.get("edge_usable"):
                usable = False
            flag = "" if h.get("edge_usable") else "（⚠ 列不全，仅证据展示）"
            lines.append(f"- `{h['from_table']}` ↔ `{h['to_table']}`  {h['from_columns']} ↔ {h['to_columns']}"
                         f" · {h.get('cardinality') or '?'} · 关系#{h.get('relation_id')} {flag}")
        if usable and snippet is None:
            sql = _build_join_skeleton(hops)
            if _skeleton_syntax_check(sql, dialect):
                snippet = sql + "\n-- 只读元数据生成的骨架，执行前须人工审核；不自动执行"
            else:
                snippet = sql + "\n-- ⚠ sqlglot 语法自检未通过，须人工修正后再用；只读元数据生成，不自动执行"
        lines.append("")
    return "\n".join(lines), snippet


def build_local_answer(evidence: dict[str, Any], question: str,
                       context_table: str | None = None) -> dict[str, Any]:
    """本地确定性回答（无模型）。evidence 键缺失时按空处理（兼容直接构造的证据）。"""
    sections: list[str] = []
    tables = evidence.get("matched_tables") or []
    q = question or ""
    if tables:
        lines = ["### 命中的表（相关性排序，score 可追溯）"]
        for t in tables:
            lines.append(f"- `{t['full_name']}`" + (f"（{t['table_name_cn']}）" if t["table_name_cn"] else "")
                         + f" — {t['score']} 分：{'；'.join(t['reasons'][:3])}")
        sections.append("\n".join(lines))
    else:
        sections.append("### 未命中表\n该系统未找到与问题相关的表。可换个说法、补充系统编码，或手动选择表。")

    ctx_entry = evidence.get("context_entry")
    if ctx_entry:
        lines = ["### 上下文表（当前问答焦点）",
                 f"- `{ctx_entry['full_name']}`"
                 + (f"（{ctx_entry['table_name_cn']}）" if ctx_entry.get("table_name_cn") else "")
                 + (f" · 主键：`{ctx_entry['pk']}`" if ctx_entry.get("pk") else "")]
        neighbors = evidence.get("context_neighbors") or []
        if neighbors:
            lines.append("- 直接关联表（formal 层）："
                         + "、".join(f"`{n['table']}`" for n in neighbors[:8]))
        sections.append("\n".join(lines))

    path_md, join_snippet = None, None
    if evidence.get("join_paths"):
        path_md, join_snippet = _format_path_section(evidence["join_paths"][0],
                                                     evidence.get("dialect"))
        if path_md:
            sections.append(f"### 关联路径\n{path_md}")
    if evidence.get("path_note"):
        sections.append(f"### 寻径说明\n- {evidence['path_note']}")

    if evidence.get("matched_columns"):
        lines = ["### 命中的字段（前 10）"]
        for c in evidence["matched_columns"][:10]:
            lines.append(f"- `{c['table']}.{c['column']}`"
                          + (f"（{c['column_name_cn']}）" if c["column_name_cn"] else ""))
        sections.append("\n".join(lines))

    if evidence.get("value_domains"):
        lines = ["### confirmed 值域（可直接作为过滤依据；pending/冲突值未收录，不作为权威）"]
        for d in evidence["value_domains"][:12]:
            lines.append(f"- `{d.get('schema_name')}.{d.get('table_name')}.{d.get('column_name')}`"
                         f" = `{d.get('code')}`（{d.get('meaning')}）")
        sections.append("\n".join(lines))

    pitfalls = evidence.get("pitfalls") or []
    if pitfalls:
        lines = ["### ⚠️ 本院数据口径与避坑提示（按问题关键词命中，依据可追溯）"]
        for pf in pitfalls:
            detail = (pf.get("detail") or "").strip()
            if len(detail) > 160:
                detail = detail[:160] + "…"
            basis = "；".join(pf.get("matched_by") or [])
            lines.append(f"- **{pf['title']}**：{detail}"
                         + (f"（依据：{basis}）" if basis else ""))
        sections.append("\n".join(lines))

    if evidence.get("recipes"):
        lines = ["### 相关查询配方（已允许 AI 读取；SQL 全文需 full_read 权限）"]
        for rcp in evidence["recipes"]:
            lines.append(f"- `{rcp['query_code']}` {rcp['title']}（v{rcp['version']}, {rcp['dialect']}）")
        sections.append("\n".join(lines))

    answer = f"### 问答（本地知识引擎）\n问题：{q}\n\n" + "\n\n".join(sections)
    answer += "\n\n> 安全口径：本回答只含平台结构资产与 confirmed 值域，不含患者数据；生成 SQL 不会自动执行。"

    # 建议追问
    suggestions = []
    if tables:
        suggestions.append(f"{tables[0]['full_name']} 有哪些字段？")
        if len(tables) >= 2:
            suggestions.append(f"{tables[0]['full_name']} 和 {tables[1]['full_name']} 怎么关联？")
    if evidence.get("value_domains"):
        d0 = evidence["value_domains"][0]
        suggestions.append(f"{d0.get('column_name')} 的取值含义？")
    suggestions.append("把命中表带入 SQL 编写")

    return {
        "answer_markdown": answer,
        "matched_tables": evidence.get("matched_tables") or [],
        "join_paths": evidence.get("join_paths") or [],
        "matched_columns": (evidence.get("matched_columns") or [])[:20],
        "value_domains": evidence.get("value_domains") or [],
        "recipes": evidence.get("recipes") or [],
        "pitfalls": pitfalls,
        "join_sql_snippet": join_snippet,
        "suggested_questions": suggestions[:4],
    }


def _model_polish(evidence: dict[str, Any], local: dict[str, Any], question: str) -> dict[str, Any] | None:
    """可选模型润色；任何失败返回 None（调用方回退本地答案）。

    防幻觉约束：只给脱敏证据；输出里新增的表/码值/关系若无法在证据定位 → 回退。
    """
    from ..core.config import settings
    from .hospital_llm_client import HospitalLlmClient, HospitalLlmError

    prefix = "你是医院数据资产问答助手。只允许复述与整理下列证据，不得新增任何表/字段/码值/关系。\n问题："
    evidence_json = json.dumps({
        "matched_tables": local["matched_tables"],
        "join_paths": [{"hops": p.get("paths", [])} for p in local["join_paths"]],
        "value_domains": local["value_domains"][:20],
        "matched_columns": local["matched_columns"][:15],
    }, ensure_ascii=False, default=str)
    budget = min(MAX_EVIDENCE_BYTES, settings.hospital_llm_max_payload_bytes - len(prefix.encode("utf-8")) - 256)
    if budget < 512:
        return None
    if len(evidence_json.encode("utf-8")) > budget:
        evidence_json = evidence_json[:budget]
    prompt = prefix + question + "\n证据：\n" + evidence_json
    try:
        client = HospitalLlmClient()
        reply = client.complete(prompt, max_tokens=1200)
    except (HospitalLlmError, Exception):
        return None
    text = (getattr(reply, "text", "") or "").strip()
    if not text:
        return None
    # 幻觉闸：模型文本中出现的表名/码值必须能在证据定位
    known = {t["full_name"].lower() for t in local["matched_tables"]}
    known |= {f"{d.get('schema_name','')}.{d.get('table_name','')}".lower() for d in local["value_domains"]}
    known |= {d.get("code", "").lower() for d in local["value_domains"] if d.get("code")}
    for candidate in re.findall(r"[A-Za-z_][A-Za-z0-9_.]{4,}", text):
        low = candidate.lower()
        if any(low in k or k in low for k in known if k):
            continue
        # 未知标识：要求它至少是证据列名
        col_names = {c["column"].lower() for c in local["matched_columns"]}
        if low not in col_names and not any(low in c or c in low for c in col_names if len(c) >= 4):
            return None  # 无法定位 → 回退本地
    return {"engine_mode": "local_plus_model", "polished_markdown": text}
