"""PKG-DAY2-PRO S1：多系统 AI SQL 增强服务。

职责边界（合同 D2-S1）：路由层负责参数/权限/调用/信封/审计；本服务提供
系统方言解析、作用域身份解析（多系统/多源同名不串）、只读风险扫描 v2
（兼容旧 flags + 结构化 risk_items）、中文语义上下文与预算裁剪、推荐表
与预览骨架。全部只读平台元数据，不连业务源、不执行 SQL、不调用模型。

兼容契约：
- 旧 ``_scan_sql_risk(sql)`` 语义与字段保留（ai.py 薄转发）；新增可选
  dialect/system_code/source_code 向后兼容。
- sqlglot 解析失败一律 unresolved（fail-closed），不降级正则放行。
"""
from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select

from ..models.asset import AssetColumn, AssetRelation, AssetTable
from ..models.asset_system import AssetDataSource, AssetSystem
from sqlglot import exp

from .sql_ast import (
    BIG_TABLE_POLICY,
    SQLParseError,
    UnsupportedDialectError,
    check_big_table_policy,
    parse_sql,
)

# 方言别名归一（D2-S1 A）：db_type → 规范方言
_DIALECT_ALIASES = {
    "oracle": "oracle",
    "ora": "oracle",
    "postgresql": "postgres",
    "postgres": "postgres",
    "pg": "postgres",
    "vastbase": "postgres",  # Vastbase G100 兼容 PG 语法
    "mysql": "mysql",
    "mariadb": "mysql",
    "sqlserver": "mssql",
    "mssql": "mssql",
    "tsql": "mssql",
}
DEFAULT_DIALECT = "oracle"

# 就诊粒度组合键规则（D2-S1 C）：仅对声明为住院就诊粒度的关系要求成对主键；
# EXAM_NO/TEST_NO 等业务键单列关系不被误杀。判定按关系两侧列本身，而非系统名。
VISIT_COMPOSITE_KEY = {"PATIENT_ID", "VISIT_ID"}

# 中文业务同义词小词表（可审阅、非权威；码值频率不作业务依据）
SYNONYM_TABLE: dict[str, list[str]] = {
    "离院": ["出院", "discharge", "discharge_disposition", "离院方式"],
    "出院": ["离院", "discharge"],
    "急诊": ["emergency", "emerg", "急诊手术", "operation_emer"],
    "手术": ["operation", "surgery", "oper", "operating"],
    "检验": ["lab", "lab_result", "test_no", "检验结果"],
    "危急值": ["critical", "危急", "critical_value"],
    "影像": ["exam", "examination", "影像", "检查"],
    "检查": ["exam", "examination"],
    "门诊": ["outpatient", "outp", "门诊诊断"],
    "住院": ["inpatient", "inpat", "住院费用"],
    "费用": ["fee", "bill", "cost", "费用明细"],
    "诊断": ["diagnosis", "diag", "诊断编码"],
    "医嘱": ["order", "doc_order", "医嘱明细"],
    "护理": ["nursing", "nurse", "护理评估"],
    "患者": ["patient", "病人", "pat_visit", "就诊"],
    "药品": ["drug", "药品", "pharmacy"],
}


# ---------------------------------------------------------------- A. 系统/方言

def normalize_db_type(db_type: str | None) -> str | None:
    if not db_type:
        return None
    return _DIALECT_ALIASES.get(str(db_type).strip().lower())


def resolve_system_dialect(db, system_code: str) -> dict[str, Any]:
    """解析系统 → 方言。无数据源=Oracle 默认（dialect_origin=default）；
    未知 db_type=unsupported（不悄悄当 Oracle）。"""
    system = db.scalar(select(AssetSystem).where(AssetSystem.system_code == system_code))
    if system is None:
        raise LookupError(f"系统不存在或不可见: {system_code}")
    sources = db.scalars(
        select(AssetDataSource).where(AssetDataSource.system_code == system_code)
    ).all()
    resolved: list[dict[str, Any]] = []
    for s in sources:
        normalized = normalize_db_type(s.db_type)
        resolved.append({
            "source_code": s.source_code,
            "db_type_raw": s.db_type,
            "db_type": normalized,
            "supported": normalized is not None,
        })
    if not resolved:
        return {
            "system_code": system_code, "dialect": DEFAULT_DIALECT,
            "dialect_origin": "default", "sources": [],
            "hint": "系统未登记数据源，按 Oracle 默认方言处理",
        }
    dialects = {r["db_type"] for r in resolved}
    if None in dialects:
        bad = [r["source_code"] for r in resolved if r["db_type"] is None]
        raise ValueError(f"数据源 db_type 不受支持（fail-closed）: {bad}")
    if len(dialects) == 1:
        return {
            "system_code": system_code, "dialect": dialects.pop(),
            "dialect_origin": "data_source", "sources": resolved,
        }
    return {
        "system_code": system_code, "dialect": None, "dialect_origin": "ambiguous",
        "sources": resolved,
        "hint": "同系统多源方言不一致，需指定 source_code",
    }


# ---------------------------------------------------------------- B. 作用域索引

def build_scoped_metadata_index(db, system_code: str, source_code: str | None = None) -> dict:
    """(schema, table) → 元数据（限定系统/源），含中文名/域/PK/列中文名。

    不修改全局 build_metadata_index（其调用者众多）；本函数按物理身份
    (system, source, schema, table) 建键并显式暴露歧义，不静默取首行。
    """
    stmt = select(AssetTable).where(
        AssetTable.system_code == system_code,
        AssetTable.schema_name.isnot(None),
        AssetTable.table_name.isnot(None),
    )
    if source_code:
        stmt = stmt.where(AssetTable.source_code == source_code)
    index: dict[tuple[str, str], dict] = {}
    for t in db.scalars(stmt).all():
        key = (t.schema_name.upper(), t.table_name.upper())
        entry = index.get(key)
        if entry is not None:
            entry["ambiguous"] = True
            entry["source_codes"].add(t.source_code or "")
            continue
        index[key] = {
            "columns": set(),
            "column_labels": {},
            "system_code": t.system_code,
            "source_code": t.source_code,
            "table_name_cn": t.table_name_cn or "",
            "domain": t.domain or "",
            "pk": t.pk or "",
            "ambiguous": False,
            "source_codes": {t.source_code or ""},
        }
    col_stmt = select(AssetColumn).where(
        AssetColumn.system_code == system_code,
        AssetColumn.schema_name.isnot(None),
        AssetColumn.table_name.isnot(None),
    )
    if source_code:
        col_stmt = col_stmt.where(AssetColumn.source_code == source_code)
    for c in db.scalars(col_stmt).all():
        entry = index.get((c.schema_name.upper(), c.table_name.upper()))
        if entry is not None and c.column_name:
            col = c.column_name.upper()
            entry["columns"].add(col)
            label = (c.column_name_cn or "").strip()
            if label:
                entry["column_labels"][col] = label
    return index


def resolve_selected_tables(
    scoped_index: dict, selected: list[str],
) -> tuple[list[tuple[str, str]], list[dict]]:
    """裸表名/二段名 → (schema, table)；歧义（多 key 或同 key 多源）返回候选（调用方 422）。"""
    resolved: list[tuple[str, str]] = []
    candidates: list[dict] = []
    for raw in selected:
        name = (raw or "").strip()
        if not name:
            continue
        parts = [p for p in name.split(".") if p.strip()]
        target = parts[-1].upper() if parts else ""
        target_schema = parts[-2].upper() if len(parts) >= 2 else None
        matches = [
            (schema, table) for (schema, table) in scoped_index
            if table == target and (target_schema is None or schema == target_schema)
        ]
        # 同一 (schema, table) 键下多源行同样构成歧义（D2-05：同系统不同源不取首行）
        multi_source = len(matches) == 1 and scoped_index[matches[0]].get("ambiguous")
        if len(matches) == 1 and not multi_source:
            resolved.append(matches[0])
            continue
        candidates.append({
            "input": name,
            "reason": "ambiguous" if (len(matches) > 1 or multi_source) else "not_found",
            "matches": [
                {"schema": s, "table": t,
                 "source_codes": sorted(scoped_index[(s, t)].get("source_codes", set())),
                 "table_name_cn": scoped_index[(s, t)].get("table_name_cn") or ""}
                for s, t in sorted(matches)[:10]
            ],
        })
    # 去重保序
    seen: set[tuple[str, str]] = set()
    unique = []
    for pair in resolved:
        if pair not in seen:
            seen.add(pair)
            unique.append(pair)
    return unique, candidates


# ---------------------------------------------------------------- D. 风险扫描 v2

_WRITE_KEYWORDS = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "TRUNCATE", "CREATE", "GRANT", "REVOKE", "MERGE"]
_DIALECT_ROW_LIMITS = {
    "oracle": "ROWNUM <= N",
    "mssql": "TOP(N) 或 OFFSET/FETCH（FETCH 必须配 ORDER BY）",
    "postgres": "LIMIT 正整数",
    "mysql": "LIMIT 正整数",
}


def _risk_item(code: str, severity: str, title: str, detail: str, passed: bool | None = None) -> dict:
    item = {"code": code, "severity": severity, "title": title, "detail": detail}
    if passed is not None:
        item["passed"] = passed
    return item


def _check_row_limit_pro(tree, dialect: str, sql_upper: str) -> dict[str, Any]:
    """外层明细限量检查（D2-S1 B）；聚合与明细分开，不限量给 warning 不给 error。
    外层判定按 AST 顶层 Select 的 LIMIT/TOP/OFFSET-FETCH/ROWNUM，嵌套子查询
    的 LIMIT 不冒充外层限量。"""
    has_aggregate = any(True for _ in tree.find_all(exp.AggFunc))
    detail = {"passed": True, "detail": "", "aggregation_only": has_aggregate}
    if has_aggregate:
        detail["detail"] = "聚合查询，外层行数限量不作强制"
        return detail
    # 外层 Select（含 UNION 两侧）：AST 限量要素
    top_selects = [tree] if isinstance(tree, exp.Select) else (
        list(tree.find_all(exp.Select)) if isinstance(tree, (exp.Union, exp.With)) else [])
    outer_has_limit = any(
        s.args.get("limit") is not None or s.args.get("fetch") is not None
        for s in top_selects)
    outer_has_offset = any(s.args.get("offset") is not None for s in top_selects)
    if dialect == "oracle":
        if outer_has_limit or re.search(r"\bROWNUM\b", sql_upper):
            return detail
        detail.update({"passed": False,
                       "detail": f"Oracle 明细查询缺少外层限量（{_DIALECT_ROW_LIMITS['oracle']}）"})
        return detail
    if dialect == "mssql":
        if re.search(r"\bTOP\s*\(\s*\d+\s*\)|\bTOP\s+\d+\b", sql_upper) and top_selects:
            return detail
        if outer_has_offset and outer_has_limit:
            # 合同：FETCH 必须配必要 ORDER BY
            if any(s.args.get("order") is not None for s in top_selects):
                return detail
            detail.update({"passed": False, "detail": "OFFSET/FETCH 缺少 ORDER BY"})
            return detail
        detail.update({"passed": False, "detail": f"MSSQL 明细查询缺少外层限量（{_DIALECT_ROW_LIMITS['mssql']}）"})
        return detail
    # postgres / mysql：外层 Select 的 limit（子查询的不算）
    if outer_has_limit:
        return detail
    detail.update({"passed": False, "detail": f"明细查询缺少外层限量（{_DIALECT_ROW_LIMITS.get(dialect, 'LIMIT')}）"})
    return detail


def _find_write_syntax(tree, sql_upper: str) -> list[str]:
    hits: list[str] = []
    for node in tree.find_all(exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.TruncateTable, exp.Grant, exp.Command):
        sql_frag = node.sql().upper()
        if any(k in sql_frag for k in _WRITE_KEYWORDS):
            hits.append(type(node).__name__)
    if re.search(r"\bSELECT\b[\s\S]*\bINTO\b", sql_upper):
        hits.append("SELECT_INTO")
    if re.search(r"\bEXEC\b|\bEXECUTE\b|\bCALL\b", sql_upper):
        hits.append("EXEC_CALL")
    if re.search(r"\bFOR\s+UPDATE\b", sql_upper):
        hits.append("FOR_UPDATE_LOCK")
    if re.search(r"\bOUTFILE\b", sql_upper):
        hits.append("OUTFILE")
    return hits


def _multi_statement(sql: str) -> bool:
    """粗筛多语句：分号出现在非常量尾部位置（字符串常量内分号不误判）。"""
    in_string = False
    for ch in sql.rstrip().rstrip(";"):
        if ch == "'" :
            in_string = not in_string
        elif ch == ";" and not in_string:
            return True
    return False


def scan_sql_risk_pro(
    sql: str,
    dialect: str = DEFAULT_DIALECT,
    *,
    system_code: str | None = None,
    source_code: str | None = None,
) -> dict[str, Any]:
    """只读风险扫描 v2：保留旧 flags 字段 + 新增 risk_items。

    语法无法解析 → unresolved（passed=False），不降级正则“通过”。
    """
    flags: dict[str, Any] = {}
    risk_items: list[dict[str, Any]] = []
    upper = (sql or "").upper()
    # 字符串字面量剥离后做关键字整词检测（合同 D2-20：'UPDATE' 常量不误杀）
    stripped_literals = re.sub(r"'(?:[^']|'')*'", "''", sql or "")
    stripped_upper = stripped_literals.upper()

    # 旧启发式（保持字段与口径；dangerous 改用剥字面量文本）
    for kw in _WRITE_KEYWORDS:
        if re.search(rf"\b{kw}\b", stripped_upper):
            flags["dangerous_keywords"] = flags.get("dangerous_keywords", []) + [kw]
    if "LAB_RESULT" in upper and "TEST_NO" not in upper:
        flags["big_table_warning"] = "LAB_RESULT 约 1 亿行，建议加 TEST_NO 限定"
    if "INP_BILL_DETAIL" in upper:
        flags["big_table_warning"] = "INP_BILL_DETAIL 约 2.15 亿行，需严格限定患者/时间/住院号"
    if "FROM" in upper and "WHERE" not in upper:
        flags["no_filter_warning"] = "SQL 缺少 WHERE 条件，可能触发大表全扫"
    blocked = bool(flags.get("dangerous_keywords"))
    if blocked:
        flags["blocked"] = True

    # 结构化扫描
    try:
        parsed = parse_sql(sql, dialect=dialect)
        tree = parsed["tree"]
    except (SQLParseError, UnsupportedDialectError) as exc:
        flags["unresolved"] = str(exc)[:200]
        flags["blocked"] = True
        risk_items.append(_risk_item(
            "sql_unresolved", "error", "SQL 未完成校验（解析失败）",
            f"语法解析失败或不支持的方言，fail-closed 不放行：{exc}", passed=False))
        return {"risk_flags": flags, "risk_items": risk_items, "blocked": True}

    # 顶层必须是只读查询（SELECT/UNION/只读 CTE）：sqlglot 对未知语句可能宽松
    # 解析为 Command（如 SELEKT），fail-closed 拒绝，不视为“解析通过”。
    from sqlglot import exp as _exp

    if not isinstance(tree, (_exp.Select, _exp.Union, _exp.With, _exp.Subquery)):
        flags["unresolved"] = f"顶层语句类型 {type(tree).__name__} 不是只读查询"
        flags["blocked"] = True
        risk_items.append(_risk_item(
            "non_select_top_level", "error", "顶层非只读查询",
            f"AST 顶层为 {type(tree).__name__}，仅放行 SELECT/只读 CTE", passed=False))
        return {"risk_flags": flags, "risk_items": risk_items, "blocked": True}

    # 多语句
    if _multi_statement(sql):
        flags["multi_statement"] = True
        flags["blocked"] = True
        risk_items.append(_risk_item("multi_statement", "error", "多语句",
                                     "检测到语句分隔分号，单条 SELECT/CTE 之外的内容拒绝", passed=False))

    # 写语法（AST + 关键字双保险；字符串常量内的词不误判——AST 层天然免疫）
    write_hits = _find_write_syntax(tree, upper)
    if write_hits:
        flags["blocked"] = True
        risk_items.append(_risk_item("write_syntax", "error", "写入/执行语法",
                                     f"AST 识别到写/执行结构：{sorted(set(write_hits))}", passed=False))

    # 方言限量
    limit = _check_row_limit_pro(tree, dialect, upper)
    risk_items.append(_risk_item(
        "row_limit", "warning" if not limit["passed"] else "info",
        "外层明细限量", limit["detail"] or "外层限量检查通过", passed=limit["passed"]))
    if limit["aggregation_only"]:
        flags["aggregation_only"] = True

    # 大表结构化限定（144 AST 策略）
    try:
        big = check_big_table_policy(sql, dialect=dialect)
        if not big["ok"]:
            for v in big["violations"]:
                risk_items.append(_risk_item("big_table_unbounded", "error", "大表未限定", v, passed=False))
            flags["blocked"] = True
    except (SQLParseError, UnsupportedDialectError):
        pass  # parse 已在上面处理过 unresolved

    if blocked:
        flags["blocked"] = True
        risk_items.append(_risk_item(
            "dangerous_keywords", "error", "危险关键字",
            f"整词命中：{flags.get('dangerous_keywords', [])}", passed=False))
    return {"risk_flags": flags, "risk_items": risk_items, "blocked": bool(flags.get("blocked"))}


# ---------------------------------------------------------------- E. 中文上下文

def build_ai_sql_context_pro(
    db,
    *,
    system_code: str,
    dialect: str,
    selected_tables: list[tuple[str, str]],
    source_code: str | None = None,
    question: str = "",
    max_tables: int = 20,
    max_relations: int = 40,
    max_payload_bytes: int = 24 * 1024,
) -> dict[str, Any]:
    """多系统中文语义上下文：一跳闭包 + table_name_cn/column_labels + 预算裁剪。"""
    scoped = build_scoped_metadata_index(db, system_code, source_code=source_code)
    wanted = list(dict.fromkeys(selected_tables))
    if not wanted:
        raise ValueError("at least one table must be resolved")

    # 正式一跳闭包（同系统；formal+合格状态；两侧列存在）
    eligible: list[dict[str, Any]] = []
    for r in db.scalars(select(AssetRelation)).all():
        if (r.validation_status or "").lower() not in (
            "validated", "a", "a_rechecked", "formal", "active", "verified",
            "approved", "manual_reviewed", "sample_verified", "user_confirmed",
            "user_confirmed_mapping", "user_confirmed_parallel_sources",
        ):
            continue
        if (r.relation_layer or "formal").lower() != "formal":
            continue
        if (r.from_system_code or system_code) != system_code or (r.to_system_code or system_code) != system_code:
            continue
        def _pair(table_value, schema_name, table_name):
            s = (schema_name or "").upper() or ((table_value or "").split(".")[0].upper() if table_value and "." in table_value else None)
            t = (table_name or "").upper() or ((table_value or "").split(".")[-1].upper() if table_value else "")
            return (s, t) if s and t else None
        left = _pair(r.from_table, r.from_schema_name, r.from_table_name)
        right = _pair(r.to_table, r.to_schema_name, r.to_table_name)
        from_cols = [c.strip().upper() for c in (r.from_columns or "").replace("+", ",").split(",") if c.strip()]
        to_cols = [c.strip().upper() for c in (r.to_columns or "").replace("+", ",").split(",") if c.strip()]
        if not left or not right or not r.join_condition or not from_cols or len(from_cols) != len(to_cols):
            continue
        lm, rm = scoped.get(left), scoped.get(right)
        if not lm or not rm or lm.get("ambiguous") or rm.get("ambiguous"):
            continue
        if source_code and (lm.get("source_code") != source_code or rm.get("source_code") != source_code):
            continue
        if not set(from_cols).issubset(lm["columns"]) or not set(to_cols).issubset(rm["columns"]):
            continue
        # 组合键规则按就诊粒度：仅当关系列包含 PATIENT_ID 或 VISIT_ID 之一且
        # 属住院就诊主键对（PATIENT_ID+VISIT_ID）时要求成对；EXAM_NO/TEST_NO
        # 等业务键单列关系放行（合同 D2-S1 C：不生搬 HIS 主键）。
        for cols in (from_cols, to_cols):
            overlap = VISIT_COMPOSITE_KEY & set(cols)
            if overlap and not VISIT_COMPOSITE_KEY.issubset(set(cols)) and set(cols) - VISIT_COMPOSITE_KEY == set():
                break
        else:
            eligible.append({
                "id": r.id, "left": left, "right": right,
                "from_columns": from_cols, "to_columns": to_cols,
                "join_condition": r.join_condition, "cardinality": r.cardinality,
                "validation_status": r.validation_status,
            })

    closure = list(wanted)
    for rel in eligible:
        if rel["left"] in wanted and rel["right"] not in closure:
            closure.append(rel["right"])
        if rel["right"] in wanted and rel["left"] not in closure:
            closure.append(rel["left"])
    ordered = (sorted(wanted) + sorted(set(closure) - set(wanted)))[:max_tables]
    allowed = set(ordered)

    relations = []
    for rel in eligible:
        if rel["left"] in allowed and rel["right"] in allowed:
            relations.append({
                "id": rel["id"],
                "from_table": f"{rel['left'][0]}.{rel['left'][1]}",
                "to_table": f"{rel['right'][0]}.{rel['right'][1]}",
                "from_columns": rel["from_columns"], "to_columns": rel["to_columns"],
                "join_condition": rel["join_condition"], "cardinality": rel["cardinality"],
                "validation_status": rel["validation_status"],
            })
    relations = relations[:max_relations]

    from .value_domain_service import confirmed_domains_for_injection

    domains_all = confirmed_domains_for_injection(db, system_code=system_code)
    domains = [row for row in domains_all
               if ((row.get("schema_name") or "").upper(), (row.get("table_name") or "").upper()) in allowed]

    tables = []
    for pair in ordered:
        meta = scoped.get(pair)
        if not meta:
            continue
        columns = sorted(meta["columns"])
        labels = {c: meta["column_labels"][c] for c in columns if c in meta["column_labels"]}
        tables.append({
            "schema_name": pair[0], "table_name": pair[1],
            "table_name_cn": meta.get("table_name_cn") or "",
            "domain": meta.get("domain") or "",
            "pk": meta.get("pk") or "",
            "source_code": meta.get("source_code"),
            "columns": columns,
            "column_labels": labels,
        })

    result: dict[str, Any] = {
        "dialect": dialect, "system_code": system_code,
        "source_code": source_code,
        "tables": tables, "relations": relations, "value_domains": domains,
        "limits": {"tables": max_tables, "relations": max_relations, "payload_bytes": max_payload_bytes},
        "truncated": False,
        "dropped_counts": {},
    }

    def payload_size() -> int:
        return len(json.dumps(result, ensure_ascii=False).encode("utf-8"))

    # 裁剪顺序（合同 D2-S1 C）：非关键中文标签 → 低相关值域 → 非关键普通列 → 闭包对象
    # 防死循环：任一轮 payload 未减小则强制进入下一手段（本轮手段已无进展）。
    related_columns = _question_related_columns(question, result)
    stage = 0
    while payload_size() > max_payload_bytes:
        before = payload_size()
        result["truncated"] = True
        # 1) 中文标签
        if stage <= 1 and any(t["column_labels"] for t in result["tables"]):
            dropped = 0
            for t in result["tables"]:
                keep = {c: cn for c, cn in t["column_labels"].items()
                        if c in related_columns or c in _relation_columns(result, t)}
                dropped += len(t["column_labels"]) - len(keep)
                t["column_labels"] = keep
            result["dropped_counts"]["column_labels"] = dropped
            if payload_size() < before:
                continue
            stage = 2  # 标签已无可减（仅剩关键列标签），进入下一手段
        # 2) 低相关值域
        if stage <= 2 and result["value_domains"]:
            result["value_domains"].pop()
            result["dropped_counts"]["value_domains"] = result["dropped_counts"].get("value_domains", 0) + 1
            if payload_size() < before:
                continue
            stage = 3
        # 3) 非关键普通列（保 PK/JOIN/问题相关列）
        required_by_table: dict[str, set[str]] = {}
        for rel in result["relations"]:
            required_by_table.setdefault(rel["from_table"], set()).update(rel["from_columns"])
            required_by_table.setdefault(rel["to_table"], set()).update(rel["to_columns"])
        reducible = None
        for t in sorted(result["tables"], key=lambda row: len(row["columns"]), reverse=True):
            key = f"{t['schema_name']}.{t['table_name']}"
            required = set(required_by_table.get(key, set())) | related_columns
            pk_cols = {c.strip().upper() for c in (t.get("pk") or "").split(",") if c.strip()}
            required |= pk_cols
            minimum = max(20, len(required))
            if len(t["columns"]) > minimum:
                reducible = (t, required, minimum)
                break
        if reducible:
            t, required, minimum = reducible
            optional = [c for c in t["columns"] if c not in required]
            t["columns"] = sorted(required) + optional[: max(0, minimum - len(required))]
            t["column_labels"] = {c: cn for c, cn in t["column_labels"].items() if c in t["columns"]}
            result["dropped_counts"]["columns"] = result["dropped_counts"].get("columns", 0) + 1
            if payload_size() < before:
                continue
        # 4) 闭包对象及其关系（保 wanted 本体）
        closable = [t for t in result["tables"]
                    if (t["schema_name"], t["table_name"]) not in set(wanted)]
        if closable and len(result["tables"]) > 1:
            drop = closable[-1]
            key = f"{drop['schema_name']}.{drop['table_name']}"
            result["tables"].remove(drop)
            result["relations"] = [r for r in result["relations"]
                                   if r["from_table"] != key and r["to_table"] != key]
            result["value_domains"] = [d for d in result["value_domains"]
                                       if (d.get("schema_name") or "").upper() != drop["schema_name"]
                                       or (d.get("table_name") or "").upper() != drop["table_name"]]
            result["dropped_counts"]["closure_tables"] = result["dropped_counts"].get("closure_tables", 0) + 1
            if payload_size() < before:
                continue
        # 所有手段对当前内容均无进展 → 不可满足（合同：明确 422 而非死循环/超限）
        raise ValueError("AI SQL context cannot fit the configured payload budget")

    result["payload_bytes"] = payload_size()
    return result


def _relation_columns(result: dict, table: dict) -> set[str]:
    key = f"{table['schema_name']}.{table['table_name']}"
    cols: set[str] = set()
    for rel in result["relations"]:
        if rel["from_table"] == key:
            cols.update(rel["from_columns"])
        if rel["to_table"] == key:
            cols.update(rel["to_columns"])
    return cols


def _question_related_columns(question: str, result: dict) -> set[str]:
    """问题命中的列（列名/列中文名），用于裁剪保护。"""
    q = (question or "").lower()
    hits: set[str] = set()
    for t in result["tables"]:
        for c in t["columns"]:
            if c.lower() in q or (t["column_labels"].get(c, "") and t["column_labels"][c].lower() in q):
                hits.add(c)
    return hits


# ---------------------------------------------------------------- F. 推荐表

def recommend_tables(
    db,
    *,
    question: str,
    system_code: str,
    source_code: str | None = None,
    limit: int = 8,
    max_payload_candidates: int = 200,
) -> dict[str, Any]:
    """按问题推荐表：中文业务词/英文标识符匹配；score 可追溯；无结果返回空。"""
    scoped = build_scoped_metadata_index(db, system_code, source_code=source_code)
    if not scoped:
        return {"system_code": system_code, "source_code": source_code,
                "recommended_tables": [], "note": "该系统/源无可推荐元数据"}
    q = (question or "").lower()
    if not q:
        return {"system_code": system_code, "source_code": source_code,
                "recommended_tables": []}

    # confirmed 值域（用于解释加分，不作业务权威）
    from .value_domain_service import confirmed_domains_for_injection

    domains_by_table: dict[tuple[str, str], list[dict]] = {}
    for row in confirmed_domains_for_injection(db, system_code=system_code):
        key = ((row.get("schema_name") or "").upper(), (row.get("table_name") or "").upper())
        domains_by_table.setdefault(key, []).append(row)

    # formal 关系（桥接依据）
    relations_by_table: dict[tuple[str, str], list[int]] = {}
    for r in db.scalars(select(AssetRelation)).all():
        if (r.relation_layer or "formal").lower() != "formal" or (
            (r.validation_status or "").lower() not in (
                "validated", "a", "a_rechecked", "formal", "active", "verified",
                "approved", "manual_reviewed", "sample_verified", "user_confirmed",
                "user_confirmed_mapping", "user_confirmed_parallel_sources")
        ):
            continue
        def _pair(table_value, schema_name, table_name):
            s = (schema_name or "").upper() or ((table_value or "").split(".")[0].upper() if table_value and "." in table_value else None)
            t = (table_name or "").upper() or ((table_value or "").split(".")[-1].upper() if table_value else "")
            return (s, t) if s and t else None
        for endpoint in (_pair(r.from_table, r.from_schema_name, r.from_table_name),
                         _pair(r.to_table, r.to_schema_name, r.to_table_name)):
            if endpoint:
                relations_by_table.setdefault(endpoint, []).append(r.id)

    # 问题分词：英文标识符 + 中文业务词（词表 + 原文 2-4 字切分）
    tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", q))
    for cn_word, syns in SYNONYM_TABLE.items():
        if cn_word in q:
            tokens.update(s.lower() for s in syns)

    scored = []
    for (schema, table), meta in scoped.items():
        if meta.get("ambiguous"):
            continue
        score = 0
        reasons: list[str] = []
        table_lower = table.lower()
        full = f"{schema.lower()}.{table_lower}"
        for tok in tokens:
            if tok == table_lower or tok == full:
                score += 6
                reasons.append(f"表名精确命中 {tok}")
            elif tok in table_lower:
                score += 3
                reasons.append(f"表名包含 {tok}")
        cn = (meta.get("table_name_cn") or "").lower()
        for tok in tokens:
            if len(tok) >= 2 and tok in cn:
                score += 4
                reasons.append(f"表中文名命中 {tok}")
        domain = (meta.get("domain") or "").lower()
        if domain and any(tok in domain for tok in tokens if len(tok) >= 2):
            score += 2
            reasons.append(f"业务域命中 {domain}")
        for col in meta["columns"]:
            col_lower = col.lower()
            if col_lower in tokens:
                score += 2
                reasons.append(f"列名命中 {col}")
            label = meta["column_labels"].get(col, "").lower()
            if label and any(tok in label for tok in tokens if len(tok) >= 2):
                score += 1
                reasons.append(f"列中文名命中 {col}({meta['column_labels'][col]})")
        dcount = len(domains_by_table.get((schema, table), []))
        if dcount:
            score += 1
            reasons.append(f"confirmed 值域 {dcount} 条")
        if score > 0:
            scored.append({
                "score": score,
                "object_key": f"{system_code}|{meta.get('source_code') or ''}||{schema}|{table}|table",
                "schema_name": schema, "table_name": table,
                "full_name": f"{schema}.{table}",
                "table_name_cn": meta.get("table_name_cn") or "",
                "domain": meta.get("domain") or "",
                "source_code": meta.get("source_code"),
                "match_reasons": sorted(set(reasons))[:8],
                "pk": meta.get("pk") or "",
                "bridge_relation_ids": relations_by_table.get((schema, table), [])[:5],
            })
    scored.sort(key=lambda x: (-x["score"], x["full_name"]))
    scored = scored[:min(limit, max_payload_candidates)]
    return {
        "system_code": system_code, "source_code": source_code,
        "dialect": resolve_dialect_or_default(db, system_code, source_code),
        "recommended_tables": scored,
    }


def resolve_dialect_or_default(db, system_code: str, source_code: str | None) -> str:
    try:
        info = resolve_system_dialect(db, system_code)
        if info["dialect"]:
            return info["dialect"]
    except (LookupError, ValueError):
        pass
    return DEFAULT_DIALECT


# ---------------------------------------------------------------- G. 预览骨架

def build_sql_skeleton(context: dict, question: str) -> dict[str, Any]:
    """从上下文生成 SELECT 骨架（TODO 标注，不可提交；不假装满足业务问题）。"""
    tables = context.get("tables") or []
    if not tables:
        return {"sql_skeleton": None, "missing_requirements": ["无可用地表"]}
    lines: list[str] = []
    missing: list[str] = []
    main = tables[0]
    lines.append("SELECT t0.* /* TODO: 按需求挑选列 */")
    lines.append(f"FROM {main['schema_name']}.{main['table_name']} t0")
    seen = {f"{main['schema_name']}.{main['table_name']}"}
    rel_map = {(r["from_table"], r["to_table"]): r for r in context.get("relations", [])}
    for idx, t in enumerate(tables[1:], start=1):
        full = f"{t['schema_name']}.{t['table_name']}"
        rel = rel_map.get((f"{main['schema_name']}.{main['table_name']}", full)) \
            or rel_map.get((full, f"{main['schema_name']}.{main['table_name']}"))
        if rel:
            cond = rel["join_condition"].replace(f"{rel['from_table']}", "t0" if rel["from_table"] == f"{main['schema_name']}.{main['table_name']}" else f"t{idx}")
            lines.append(f"LEFT JOIN {full} t{idx} ON {cond} /* TODO: 核对方向与业务条件 */")
            seen.add(full)
        else:
            missing.append(f"{full} 与主表缺少正式关系，未生成 JOIN")
    lines.append("WHERE t0./* TODO: 时间列 */ >= /* 起始 */ AND t0./* TODO: 时间列 */ < /* 结束 */")
    if context.get("dialect") == "oracle":
        lines.append("FETCH-less: ROWNUM <= 200 /* 明细限量 */")
    elif context.get("dialect") == "mssql":
        lines.append("/* TODO: TOP(N) 或 OFFSET/FETCH 限量 */")
    else:
        lines.append("LIMIT 200 /* 明细限量 */")
    if not any(c.lower() in (main.get("pk") or "").lower() for c in ("DATE", "TIME", "DT")):
        missing.append("主表未确认业务时间列，窗口谓词待人工确认")
    skeleton = "\n".join(lines) + "\n/* 骨架仅供预览：含 TODO，不可提交执行 */"
    return {"sql_skeleton": skeleton, "missing_requirements": missing}


# ---------------------------------------------------------------- H. 全天候确定性规则引擎（PKG-POLISH-2）

# 院内大模型不可用时的本地降级引擎：不调用模型、不连业务源、不执行 SQL，
# 仅依据已构建的元数据上下文（真实表/列 + 正式关系 + confirmed 值域）按
# 方言规范拼装一条可通过 sqlglot 解析与 scan_sql_risk_pro 只读门禁的
# SELECT 模板。模板是"可编辑起点"，不冒充大模型输出、不宣称满足业务口径。
RULE_ROW_LIMIT = 100
_RULE_MAX_JOIN_TABLES = 5          # BFS 生成树最多引入的 JOIN 表数
_RULE_MAX_COLS_PER_TABLE = 5       # 每表投影列上限
_RULE_MAX_COLS_TOTAL = 12          # 全句投影列上限
_RULE_MAX_DOMAIN_HINTS = 3         # confirmed 值域过滤注释条数上限
_RULE_STATUS_TIME_HINTS = ("DATE", "TIME", "STATUS", "DISPOSITION", "FLAG")


def _question_keyword_set(question: str) -> set[str]:
    """问题关键词（英文标识符 + 中文业务同义词表），与推荐表同源。"""
    q = (question or "").lower()
    tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", q))
    for cn_word, syns in SYNONYM_TABLE.items():
        if cn_word in q:
            tokens.update(s.lower() for s in syns)
    tokens.discard("")
    return tokens


def _rule_pick_projection(
    table_meta: dict, full_name: str, tokens: set[str], question_lower: str,
) -> list[str]:
    """确定性投影：主键列 → 问题命中业务列 → 状态/时间列 → 兜底补齐。"""
    cols = list(table_meta.get("columns") or [])
    labels = table_meta.get("column_labels") or {}
    pk_cols = [c.strip().upper() for c in (table_meta.get("pk") or "").replace("+", ",").split(",") if c.strip()]
    pk_cols = [c for c in dict.fromkeys(pk_cols) if c in cols]

    def question_hit(col: str) -> bool:
        col_l = col.lower()
        label = labels.get(col, "")
        if col_l in tokens:
            return True
        if label and (label.lower() in question_lower or question_lower in label.lower()):
            return True
        return any(label and tok in label.lower() for tok in tokens if len(tok) >= 2)

    status_time = [c for c in cols if any(h in c for h in _RULE_STATUS_TIME_HINTS)]
    picked = list(pk_cols[:3])
    for col in [c for c in cols if question_hit(c)]:
        if col not in picked:
            picked.append(col)
    for col in status_time:
        if col not in picked:
            picked.append(col)
    for col in sorted(cols):
        if len(picked) >= _RULE_MAX_COLS_PER_TABLE:
            break
        if col not in picked:
            picked.append(col)
    return picked[:_RULE_MAX_COLS_PER_TABLE]


def _rule_domain_hints(
    context: dict, aliases: dict[str, str], projection_by_table: dict[str, list[str]],
    table_by_full: dict[str, dict], question_lower: str,
) -> list[str]:
    """命中问题的 confirmed 值域 → 注释提示（不猜值域，不进 WHERE）。"""
    grouped: dict[tuple[str, str, str], list[dict]] = {}
    for d in context.get("value_domains") or []:
        if (d.get("domain_kind") or "").lower() != "enum":
            continue
        key = ((d.get("schema_name") or "").upper(), (d.get("table_name") or "").upper(),
               (d.get("column_name") or "").upper())
        if key[2]:
            grouped.setdefault(key, []).append(d)
    hints: list[str] = []
    for (schema, table, col), rows in sorted(grouped.items()):
        if len(hints) >= _RULE_MAX_DOMAIN_HINTS:
            break
        full = f"{schema}.{table}"
        alias = aliases.get(full)
        if not alias or col not in projection_by_table.get(full, []):
            continue
        meta = table_by_full.get(full) or {}
        label = (meta.get("column_labels") or {}).get(col, "")
        meanings = [(r.get("code"), r.get("meaning")) for r in rows]
        # 命中问题：列名/列中文名出现在问题中，或任一值含义被问题提及
        hit = (col.lower() in question_lower) or (label and label in question_lower) or any(
            m and m in question_lower for _, m in meanings if m)
        if not hit:
            continue
        codes = [str(r.get("code")) for r in rows if r.get("code") is not None]
        if not codes:
            continue
        code_list = ", ".join(f"'{c}'" for c in codes[:8])
        # 注释内禁用分号：_multi_statement 粗筛不剥注释，分号会被误判为多语句
        meaning_map = "、".join(f"{c}={m}" for c, m in meanings[:4] if m)
        hint = f"-- 可选已确认值域过滤: {alias}.{col} IN ({code_list})"
        if meaning_map:
            hint += f"  -- {meaning_map[:80]}"
        hints.append(hint)
    return hints


def _rule_big_table_bounds(
    table_by_full: dict[str, dict], aliases: dict[str, str],
    join_bounds: dict[str, set[str]], dialect: str,
) -> list[str]:
    """受保护大表补结构化绑定：Oracle 由 ROWNUM 兜底；其余方言对缺失
    绑定列追加显式 TODO 等值谓词（字面量绑定，模板执行不会误扫亿行）。"""
    if dialect == "oracle":
        return []
    predicates: list[str] = []
    for full, alias in sorted(aliases.items()):
        policy_key = full if full in BIG_TABLE_POLICY else (
            full.split(".")[-1] if full.split(".")[-1] in BIG_TABLE_POLICY else None)
        if not policy_key:
            continue
        required_groups = BIG_TABLE_POLICY[policy_key]["required_columns"]
        for group in required_groups:
            cols = group if isinstance(group, list) else [group]
            missing = [c for c in cols if c not in join_bounds.get(full, set())]
            for col in missing:
                predicates.append(f"{alias}.{col} = 'TODO_绑定{col}'")
    return predicates


def build_deterministic_readonly_sql(
    question: str,
    dialect: str,
    context: dict,
    context_details: dict | None = None,
) -> dict[str, Any]:
    """全天候本地规则引擎：按上下文元数据 + 正式关系 BFS 生成树 + 方言限量
    规范拼装一条只读 SELECT 模板。

    返回 ``{"sql", "engine_mode", "join_tables", "projection_count",
    "domain_hints", "big_table_bounds"}``；上下文无表时抛 ValueError
    （调用方 422/503，不降级成假 SQL）。模板不宣称满足业务口径。
    """
    tables = context.get("tables") or []
    if not tables:
        raise ValueError("上下文无可用地表，无法生成规则模板")
    question_lower = (question or "").lower()
    tokens = _question_keyword_set(question)

    table_by_full = {f"{t['schema_name']}.{t['table_name']}": t for t in tables}
    # 关系确定性排序（from/to/列序），BFS 生成树从首表展开
    edges = sorted(
        ((r["from_table"], r["to_table"],
          [str(c).upper() for c in (r.get("from_columns") or [])],
          [str(c).upper() for c in (r.get("to_columns") or [])])
         for r in context.get("relations") or []),
        key=lambda e: (e[0], e[1], tuple(e[2])),
    )
    main = f"{tables[0]['schema_name']}.{tables[0]['table_name']}"
    aliases = {main: "t0"}
    join_lines: list[str] = []
    join_bounds: dict[str, set[str]] = {}   # full_name → 已由 JOIN ON 绑定的列
    queue = [main]
    while queue and len(aliases) < len(table_by_full) and len(aliases) <= _RULE_MAX_JOIN_TABLES:
        current = queue.pop(0)
        for f, t, fcols, tcols in edges:
            if len(aliases) > _RULE_MAX_JOIN_TABLES:
                break
            neighbor, cur_cols, nb_cols = None, [], []
            if f == current and t not in aliases and t in table_by_full:
                neighbor, cur_cols, nb_cols = t, fcols, tcols
            elif t == current and f not in aliases and f in table_by_full:
                neighbor, cur_cols, nb_cols = f, tcols, fcols
            if neighbor is None or len(cur_cols) != len(nb_cols) or not cur_cols:
                continue
            alias = f"t{len(aliases)}"
            aliases[neighbor] = alias
            on = " AND ".join(
                f"{aliases[current]}.{fc} = {alias}.{tc}"
                for fc, tc in zip(cur_cols, nb_cols))
            join_lines.append(f"LEFT JOIN {neighbor} {alias} ON {on}")
            join_bounds.setdefault(current, set()).update(cur_cols)
            join_bounds.setdefault(neighbor, set()).update(nb_cols)
            queue.append(neighbor)

    # 投影（全局列数上限内按表序确定性挑选）
    projection_by_table: dict[str, list[str]] = {}
    total = 0
    for full in sorted(aliases):
        meta = table_by_full[full]
        picked = _rule_pick_projection(meta, full, tokens, question_lower)
        room = _RULE_MAX_COLS_TOTAL - total
        if room <= 0:
            break
        projection_by_table[full] = picked[:room]
        total += len(projection_by_table[full])
    proj_cols = [f"{aliases[full]}.{c}" for full in sorted(projection_by_table)
                 for c in projection_by_table[full]]
    select_body = ", ".join(proj_cols) if proj_cols else f"{aliases[main]}.*"

    domain_hints = _rule_domain_hints(
        context, aliases, projection_by_table, table_by_full, question_lower)
    bound_preds = _rule_big_table_bounds(table_by_full, aliases, join_bounds, dialect)

    lines: list[str] = [
        "-- PKG-POLISH-2 全天候模式：院内大模型不可用，本模板由本地元数据规则引擎按正式关系生成",
        "-- 模板为可编辑起点：业务过滤/时间窗/口径需人工确认，复检通过并经人工审批后方可受控执行",
    ]
    lines.extend(domain_hints)
    if dialect == "mssql":
        lines.append(f"SELECT TOP ({RULE_ROW_LIMIT}) {select_body}")
    else:
        lines.append(f"SELECT {select_body}")
    lines.append(f"FROM {main} {aliases[main]}")
    lines.extend(join_lines)
    if bound_preds:
        lines.append(f"WHERE {' AND '.join(bound_preds)} /* TODO: 大表绑定占位，按业务键替换后复检 */")
    elif dialect == "oracle":
        lines.append(f"WHERE ROWNUM <= {RULE_ROW_LIMIT}")
    if dialect in ("postgres", "mysql"):
        lines.append(f"LIMIT {RULE_ROW_LIMIT}")
    sql = "\n".join(lines) + ";"
    return {
        "sql": sql,
        "engine_mode": "deterministic_rule_fallback",
        "join_tables": sorted(a for a in aliases if a != main),
        "projection_count": len(proj_cols),
        "domain_hints": domain_hints,
        "big_table_bounds": bound_preds,
    }
