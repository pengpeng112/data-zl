"""222 T1-S1.1 平台只读体检（容器内执行；全程 SET TRANSACTION READ ONLY，只发 SELECT）。

产出（写 /tmp/r222/out/，随后拷回 开发起步包/output_r222/t1_platform_audit/）：
  1. systems_matrix.json / .md   38 系统逐行全景矩阵
  2. tables_without_columns.csv  0 列表明细（include_status / row_presence_status）
  3. column_count_drift.csv      column_count 与实际列数漂移
  4. null_system_relations_map.json  NULL 端点关系映射（deterministic_exact/ambiguous_or_cross）
  5. his_split_inventory.json    asset 库含 system 文本列的 HIS/HIS_SOURCE 行数盘点 + 值域键重合复验
  6. local_vs_server_diff.json   本地资产包与服务器集合差（输入 /tmp/r222/in/tables.csv、columns.csv）
  7. 决策包原始数据：raw_value_domain_conflicts.json / raw_pending_value_domains.csv /
     raw_domain_evidences.csv / raw_relation_reviews.json / raw_formal_relations.json

用法：docker exec data-asset-api python /tmp/r222/t1_platform_audit.py
不打印任何凭据；不写库；输出不含患者明细。
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from app.core.db import engine
from sqlalchemy import text

OUT = Path("/tmp/r222/out")
IN = Path("/tmp/r222/in")
OUT.mkdir(parents=True, exist_ok=True)


def q_ro(sql: str, params: dict | None = None):
    """独立只读连接执行单条 SELECT；PG 单条报错事务中止→每查询独立连接。"""
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        result = conn.execute(text(sql), params or {})
        return result.mappings().all()


def q_ro_rows(sql: str, params: dict | None = None):
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        result = conn.execute(text(sql), params or {})
        return result.fetchall()


def dump_json(name: str, obj) -> None:
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str),
                            encoding="utf-8")
    print(f"[out] {name}")


def dump_csv(name: str, header: list[str], rows) -> None:
    def row_vals(r):
        if hasattr(r, "get") and not isinstance(r, (tuple, list)):
            # q_ro 返回 RowMapping：tuple() 会得到键名而非值，必须按表头取值
            return ["" if r.get(h) is None else r.get(h) for h in header]
        return ["" if v is None else v for v in r]

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow(row_vals(r))
    (OUT / name).write_text(buf.getvalue(), encoding="utf-8-sig")
    print(f"[out] {name} rows={len(rows)}")


report: dict = {"started_at": datetime.now(UTC).isoformat(), "sections": {}}

# ---------------------------------------------------------------- 1. systems_matrix
try:
    systems = q_ro("""
        SELECT system_code, system_name_cn, status, canonical_system_code
        FROM asset.asset_systems ORDER BY system_code""")
    srcs = q_ro("""
        SELECT system_code, count(*) AS n,
               string_agg(DISTINCT db_type, ',') AS db_types,
               string_agg(source_code, ',' ORDER BY source_code) AS source_codes
        FROM asset.asset_data_sources GROUP BY system_code""")
    tab_stats = q_ro("""
        SELECT system_code, count(*) AS tables_total,
               count(*) FILTER (WHERE coalesce(table_name_cn,'') <> '' OR coalesce(comment,'') <> '') AS tables_commented,
               count(*) FILTER (WHERE coalesce(column_count, 0) = 0) AS tables_zero_col,
               coalesce(sum(coalesce(column_count, 0)), 0) AS cols_declared,
               max(updated_at) AS last_collected
        FROM asset.asset_tables GROUP BY system_code""")
    col_actual = q_ro("""
        SELECT coalesce(t.system_code,'') AS system_code, count(c.id) AS n
        FROM asset.asset_tables t
        LEFT JOIN asset.asset_columns c
          ON coalesce(c.system_code,'') = coalesce(t.system_code,'')
         AND coalesce(c.source_code,'') = coalesce(t.source_code,'')
         AND c.schema_name = t.schema_name AND c.table_name = t.table_name
        GROUP BY coalesce(t.system_code,'')""")
    rel_end = q_ro("""
        SELECT s.system_code AS system_code, coalesce(e.n, 0) AS endpoint_rels
        FROM asset.asset_systems s
        LEFT JOIN (
            SELECT sys, count(*) AS n FROM (
                SELECT from_system_code AS sys FROM asset.asset_relations
                UNION ALL
                SELECT to_system_code AS sys FROM asset.asset_relations
            ) u WHERE sys IS NOT NULL GROUP BY sys
        ) e ON e.sys = s.system_code""")
    draft_stats = q_ro("""
        SELECT s.system_code AS system_code, coalesce(d.n, 0) AS drafts
        FROM asset.asset_systems s
        LEFT JOIN (
            SELECT sys, count(*) AS n FROM (
                SELECT from_system_code AS sys FROM asset.asset_relation_reviews
                WHERE review_status = 'draft'
                UNION ALL
                SELECT to_system_code AS sys FROM asset.asset_relation_reviews
                WHERE review_status = 'draft'
            ) u WHERE sys IS NOT NULL GROUP BY sys
        ) d ON d.sys = s.system_code""")
    vd_stats = q_ro("""
        SELECT system_code,
               count(*) FILTER (WHERE status = 'confirmed' AND coalesce(conflict_status,'none') = 'none') AS confirmed,
               count(*) FILTER (WHERE coalesce(conflict_status,'none') <> 'none') AS conflicted,
               count(*) FILTER (WHERE status = 'pending') AS pending
        FROM asset.asset_column_value_domains GROUP BY system_code""")
    totals = q_ro("""
        SELECT count(*) AS tables_total,
               count(*) FILTER (WHERE column_count IS NULL) AS col_null,
               count(*) FILTER (WHERE column_count = 0) AS col_zero,
               count(*) FILTER (WHERE column_count > 0) AS col_positive,
               count(DISTINCT system_code) AS systems_with_tables
        FROM asset.asset_tables""")[0]
    src_by = {r["system_code"]: r for r in srcs}
    tab_by = {r["system_code"]: r for r in tab_stats}
    col_by = {r["system_code"]: r["n"] for r in col_actual}
    rel_by = {r["system_code"]: r["endpoint_rels"] for r in rel_end}
    draft_by = {r["system_code"]: r["drafts"] for r in draft_stats}
    vd_by = {r["system_code"]: dict(r) for r in vd_stats}
    matrix = []
    for s in systems:
        code = s["system_code"]
        t = tab_by.get(code)
        v = vd_by.get(code, {})
        matrix.append({
            "system_code": code,
            "system_name_cn": s["system_name_cn"],
            "status": s["status"],
            "canonical_system_code": s["canonical_system_code"],
            "source_count": int(src_by[code]["n"]) if code in src_by else 0,
            "db_types": src_by[code]["db_types"] if code in src_by else None,
            "source_codes": src_by[code]["source_codes"] if code in src_by else None,
            "tables_total": int(t["tables_total"]) if t else 0,
            "tables_commented": int(t["tables_commented"]) if t else 0,
            "tables_zero_col": int(t["tables_zero_col"]) if t else 0,
            "columns_declared": int(t["cols_declared"]) if t else 0,
            "columns_actual": int(col_by.get(code, 0)),
            "endpoint_relations": int(rel_by.get(code, 0)),
            "relation_drafts": int(draft_by.get(code, 0)),
            "vd_confirmed": int(v.get("confirmed", 0)),
            "vd_conflicted": int(v.get("conflicted", 0)),
            "vd_pending": int(v.get("pending", 0)),
            "last_collected": t["last_collected"] if t else None,
        })
    dump_json("systems_matrix.json", {
        "generated_at": report["started_at"],
        "system_total": len(matrix),
        "active_total": sum(1 for m in matrix if m["status"] == "active"),
        "merged_total": sum(1 for m in matrix if m["status"] != "active"),
        "platform_tables_total": int(totals["tables_total"]),
        "column_count_null": int(totals["col_null"]),
        "column_count_zero": int(totals["col_zero"]),
        "column_count_positive": int(totals["col_positive"]),
        "systems_with_tables": int(totals["systems_with_tables"]),
        "systems": matrix,
    })
    header = ["系统", "system_code", "状态", "canonical", "源数", "库型", "表数",
              "有注释表", "0列表", "列数(实采)", "端点关系", "草稿",
              "值域(confirmed/conflicted/pending)", "最后采集"]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for m in matrix:
        lines.append("| {cn} ({code}) | {code} | {st} | {can} | {sc} | {db} | {tt} | {tc} | {tz} | {ca} | {er} | {dr} | {cf}/{cx}/{cp} | {lc} |".format(
            cn=m["system_name_cn"], code=m["system_code"], st=m["status"],
            can=m["canonical_system_code"] or "—", sc=m["source_count"],
            db=m["db_types"] or "—", tt=m["tables_total"], tc=m["tables_commented"],
            tz=m["tables_zero_col"], ca=m["columns_actual"], er=m["endpoint_relations"],
            dr=m["relation_drafts"], cf=m["vd_confirmed"], cx=m["vd_conflicted"],
            cp=m["vd_pending"], lc=(str(m["last_collected"])[:10] if m["last_collected"] else "—")))
    (OUT / "systems_matrix.md").write_text(
        "# 222 T1 systems_matrix（平台只读体检 " + report["started_at"][:10] + "）\n\n"
        "| " + " | ".join(header) + " |\n|" + "---|" * len(header) + "\n" + "\n".join(lines) + "\n",
        encoding="utf-8")
    report["sections"]["systems_matrix"] = "ok"
except Exception as exc:
    report["sections"]["systems_matrix"] = f"FAIL {type(exc).__name__}: {str(exc)[:200]}"
    print("[FAIL] systems_matrix:", str(exc)[:200])

# ---------------------------------------------------------------- 2. tables_without_columns
try:
    rows = q_ro("""
        SELECT schema_name, table_name, system_code, source_code,
               include_status, row_presence_status, column_count, updated_at
        FROM asset.asset_tables
        WHERE coalesce(column_count, 0) = 0
        ORDER BY schema_name, table_name""")
    dump_csv("tables_without_columns.csv",
             ["schema_name", "table_name", "system_code", "source_code",
              "include_status", "row_presence_status", "column_count", "updated_at"],
             rows)
    report["sections"]["tables_without_columns"] = f"ok rows={len(rows)}"
except Exception as exc:
    report["sections"]["tables_without_columns"] = f"FAIL {type(exc).__name__}: {str(exc)[:200]}"
    print("[FAIL] tables_without_columns:", str(exc)[:200])

# ---------------------------------------------------------------- 3. column_count_drift
try:
    rows = q_ro("""
        SELECT t.schema_name, t.table_name, t.system_code, t.column_count AS declared,
               count(c.id) AS actual
        FROM asset.asset_tables t
        JOIN asset.asset_columns c
          ON coalesce(c.system_code,'') = coalesce(t.system_code,'')
         AND coalesce(c.source_code,'') = coalesce(t.source_code,'')
         AND c.schema_name = t.schema_name AND c.table_name = t.table_name
        GROUP BY t.schema_name, t.table_name, t.system_code, t.column_count
        HAVING count(c.id) <> coalesce(t.column_count, 0)
        ORDER BY t.schema_name, t.table_name""")
    dump_csv("column_count_drift.csv",
             ["schema_name", "table_name", "system_code", "column_count_declared", "columns_actual"],
             rows)
    report["sections"]["column_count_drift"] = f"ok rows={len(rows)}"
except Exception as exc:
    report["sections"]["column_count_drift"] = f"FAIL {type(exc).__name__}: {str(exc)[:200]}"
    print("[FAIL] column_count_drift:", str(exc)[:200])

# ---------------------------------------------------------------- 4. null_system_relations_map
try:
    rels = q_ro("""
        SELECT id, from_table, to_table, from_columns, to_columns, join_condition,
               domain, relation_layer, validation_status, cardinality
        FROM asset.asset_relations
        WHERE from_system_code IS NULL OR to_system_code IS NULL
        ORDER BY id""")
    tabs = q_ro("""
        SELECT system_code, source_code, namespace_name, schema_name, table_name
        FROM asset.asset_tables""")
    by_key: dict[tuple[str, str], list[dict]] = {}
    by_tab: dict[str, list[dict]] = {}
    for t in tabs:
        meta = {"system_code": t["system_code"], "source_code": t["source_code"],
                "namespace_name": t["namespace_name"],
                "schema_name": t["schema_name"], "table_name": t["table_name"]}
        key = ((t["schema_name"] or "").upper(), (t["table_name"] or "").upper())
        by_key.setdefault(key, []).append(meta)
        by_tab.setdefault((t["table_name"] or "").upper(), []).append(meta)

    def endpoint_full(raw: str):
        """带 schema 的端点（可多点如 OA.EZOFFICE.TAB）→ (schema, table)。"""
        parts = [p for p in (raw or "").split(".") if p.strip()]
        if len(parts) >= 2:
            return ".".join(parts[:-1]).upper(), parts[-1].upper()
        return None

    def map_endpoint(raw: str):
        raw_u = (raw or "").upper()
        full = endpoint_full(raw_u)
        if full:
            hits = by_key.get(full, [])
            five = [{"system_code": h["system_code"], "source_code": h["source_code"],
                     "namespace_name": h["namespace_name"], "schema_name": h["schema_name"],
                     "table_name": h["table_name"]} for h in hits]
            if len(hits) == 1:
                return "deterministic_exact", five
            if len(hits) > 1:
                return "ambiguous_or_cross", five
            return "unmapped", []
        bare = by_tab.get(raw_u, [])
        five = [{"system_code": h["system_code"], "source_code": h["source_code"],
                 "namespace_name": h["namespace_name"], "schema_name": h["schema_name"],
                 "table_name": h["table_name"]} for h in bare]
        if len(bare) == 1:
            return "deterministic_exact", five
        if len(bare) > 1:
            return "ambiguous_or_cross", five
        return "unmapped", []

    mapped = []
    for r in rels:
        fcls, fhits = map_endpoint(r["from_table"])
        tcls, thits = map_endpoint(r["to_table"])
        cls = "deterministic_exact" if (fcls == "deterministic_exact" and tcls == "deterministic_exact") \
            else ("unmapped" if "unmapped" in (fcls, tcls) else "ambiguous_or_cross")
        mapped.append({
            "relation_id": r["id"], "from_table": r["from_table"], "to_table": r["to_table"],
            "from_columns": r["from_columns"], "to_columns": r["to_columns"],
            "join_condition": r["join_condition"], "domain": r["domain"],
            "relation_layer": r["relation_layer"], "validation_status": r["validation_status"],
            "from_match": fcls, "to_match": tcls, "match_class": cls,
            "from_candidates": fhits, "to_candidates": thits,
        })
    summary = {
        "total": len(mapped),
        "deterministic_exact": sum(1 for m in mapped if m["match_class"] == "deterministic_exact"),
        "ambiguous_or_cross": sum(1 for m in mapped if m["match_class"] == "ambiguous_or_cross"),
        "unmapped": sum(1 for m in mapped if m["match_class"] == "unmapped"),
    }
    dump_json("null_system_relations_map.json",
              {"generated_at": report["started_at"], "summary": summary, "relations": mapped})
    report["sections"]["null_system_relations_map"] = summary
except Exception as exc:
    report["sections"]["null_system_relations_map"] = f"FAIL {type(exc).__name__}: {str(exc)[:200]}"
    print("[FAIL] null_system_relations_map:", str(exc)[:200])

# ---------------------------------------------------------------- 5. his_split_inventory
try:
    sys_cols = q_ro("""
        SELECT c.table_name, c.column_name
        FROM information_schema.columns c
        WHERE c.table_schema = 'asset'
          AND c.column_name LIKE '%system%'
          AND c.data_type IN ('text', 'character varying', 'character', 'USER-DEFINED')
        ORDER BY c.table_name, c.column_name""")
    ident_ok = lambda s: bool(s) and all(ch.isalnum() or ch == "_" for ch in s)
    counts = []
    for c in sys_cols:
        tab, col = c["table_name"], c["column_name"]
        if not (ident_ok(tab) and ident_ok(col)):
            continue
        r = q_ro(
            f'SELECT count(*) FILTER (WHERE "{col}" = \'HIS\') AS his, '
            f'count(*) FILTER (WHERE "{col}" = \'HIS_SOURCE\') AS his_source, '
            f'count(*) AS total FROM asset."{tab}"')[0]
        if r["his"] or r["his_source"]:
            counts.append({"table": tab, "column": col,
                           "his_rows": int(r["his"]), "his_source_rows": int(r["his_source"]),
                           "total_rows": int(r["total"])})
    his_keys = q_ro("""
        SELECT schema_name, table_name, column_name, code
        FROM asset.asset_column_value_domains WHERE system_code = 'HIS'""")
    hissrc_keys = q_ro("""
        SELECT schema_name, table_name, column_name, code
        FROM asset.asset_column_value_domains WHERE system_code = 'HIS_SOURCE'""")
    kset = lambda rows: {(r["schema_name"], r["table_name"], r["column_name"], r["code"])
                         for r in rows}
    overlap = kset(his_keys) & kset(hissrc_keys)
    inv = {
        "generated_at": report["started_at"],
        "columns_with_his_values": counts,
        "vd_key_overlap": {
            "his_keys": len(kset(his_keys)), "his_source_keys": len(kset(hissrc_keys)),
            "overlap": len(overlap),
            "overlap_samples": sorted(list(overlap))[:10],
        },
    }
    dump_json("his_split_inventory.json", inv)
    report["sections"]["his_split_inventory"] = "ok"
except Exception as exc:
    report["sections"]["his_split_inventory"] = f"FAIL {type(exc).__name__}: {str(exc)[:200]}"
    print("[FAIL] his_split_inventory:", str(exc)[:200])

# ---------------------------------------------------------------- 6. local_vs_server_diff
try:
    if (IN / "tables.csv").exists():
        local_tabs = set()
        with (IN / "tables.csv").open(encoding="utf-8-sig") as f:
            rd = csv.DictReader(f)
            for row in rd:
                local_tabs.add((row["schema"].strip().upper(), row["table"].strip().upper()))
        local_cols = set()
        with (IN / "columns.csv").open(encoding="utf-8-sig") as f:
            rd = csv.DictReader(f)
            for row in rd:
                local_cols.add((row["schema"].strip().upper(), row["table"].strip().upper(),
                                row["column"].strip().upper()))
        srv_tabs = {(r[0].upper(), r[1].upper()) for r in q_ro_rows(
            "SELECT schema_name, table_name FROM asset.asset_tables "
            "WHERE schema_name IS NOT NULL AND table_name IS NOT NULL")}
        srv_cols = {(r[0].upper(), r[1].upper(), r[2].upper()) for r in q_ro_rows(
            "SELECT schema_name, table_name, column_name FROM asset.asset_columns "
            "WHERE schema_name IS NOT NULL AND table_name IS NOT NULL AND column_name IS NOT NULL")}
        only_local_t = sorted(local_tabs - srv_tabs)
        only_srv_t = sorted(srv_tabs - local_tabs)
        only_local_c = sorted(local_cols - srv_cols)
        only_srv_c = sorted(srv_cols - local_cols)
        dump_json("local_vs_server_diff.json", {
            "generated_at": report["started_at"],
            "match_note": "键为 (UPPER(schema), UPPER(table[, column]))；本地包无 system_code，按二键集合差",
            "tables": {"local_total": len(local_tabs), "server_total": len(srv_tabs),
                       "only_local": only_local_t, "only_server": only_srv_t},
            "columns": {"local_total": len(local_cols), "server_total": len(srv_cols),
                        "only_local_count": len(only_local_c), "only_server_count": len(only_srv_c),
                        "only_local_by_table": {
                            f"{s}.{t}": sum(1 for c3 in only_local_c if c3[0] == s and c3[1] == t)
                            for s, t in sorted({(c[0], c[1]) for c in only_local_c})},
                        "only_local_samples": only_local_c[:20]},
        })
        report["sections"]["local_vs_server_diff"] = "ok"
    else:
        report["sections"]["local_vs_server_diff"] = "SKIP no input csv"
except Exception as exc:
    report["sections"]["local_vs_server_diff"] = f"FAIL {type(exc).__name__}: {str(exc)[:200]}"
    print("[FAIL] local_vs_server_diff:", str(exc)[:200])

# ---------------------------------------------------------------- 7a. 值域决策包原始数据
try:
    conflicts = q_ro("""
        SELECT id, system_code, source_code, schema_name, table_name, column_name,
               code, meaning, note, domain_kind, scope_condition, status, conflict_status
        FROM asset.asset_column_value_domains
        WHERE coalesce(conflict_status, 'none') <> 'none' ORDER BY id""")
    conf_ids = [str(c["id"]) for c in conflicts]
    ev_rows = []
    if conf_ids:
        ev_rows = q_ro(f"""
            SELECT id, domain_id, source_type, source_system, observed_meaning, method,
                   sample_count, observed_at, actor, snippet_ref
            FROM asset.asset_column_value_domain_evidences
            WHERE domain_id IN ({",".join(conf_ids)}) ORDER BY domain_id, id""")
    dump_json("raw_value_domain_conflicts.json", {
        "generated_at": report["started_at"],
        "conflicts": [dict(r) for r in conflicts],
        "evidences": [dict(r) for r in ev_rows],
    })
    pending = q_ro("""
        SELECT id, system_code, source_code, schema_name, table_name, column_name,
               code, meaning, note, domain_kind, scope_condition
        FROM asset.asset_column_value_domains
        WHERE status = 'pending' ORDER BY system_code, schema_name, table_name, column_name, code""")
    dump_csv("raw_pending_value_domains.csv",
             ["id", "system_code", "source_code", "schema_name", "table_name", "column_name",
              "code", "meaning", "note", "domain_kind", "scope_condition"],
             pending)
    pend_ids = [str(p["id"]) for p in pending]
    if pend_ids:
        ev_all = q_ro(f"""
            SELECT id, domain_id, source_type, source_system, observed_meaning, method,
                   sample_count, observed_at, actor, snippet_ref
            FROM asset.asset_column_value_domain_evidences
            WHERE domain_id IN ({",".join(pend_ids)}) ORDER BY domain_id, id""")
        dump_csv("raw_domain_evidences.csv",
                 ["id", "domain_id", "source_type", "source_system", "observed_meaning",
                  "method", "sample_count", "observed_at", "actor", "snippet_ref"],
                 ev_all)
    report["sections"]["vd_raw"] = f"ok pending={len(pending)} conflicts={len(conflicts)}"
except Exception as exc:
    report["sections"]["vd_raw"] = f"FAIL {type(exc).__name__}: {str(exc)[:200]}"
    print("[FAIL] vd_raw:", str(exc)[:200])

# ---------------------------------------------------------------- 7b. 关系草稿体检原始数据
try:
    reviews = q_ro("""
        SELECT id, relation_scope, source_relation_id, from_system_code, from_source_code,
               from_table, from_columns, to_system_code, to_source_code, to_table, to_columns,
               join_condition, relation_desc_cn, confidence, validation_status, review_status,
               reviewer, reviewed_at, review_note, source_evidence
        FROM asset.asset_relation_reviews ORDER BY id""")
    dump_json("raw_relation_reviews.json", {
        "generated_at": report["started_at"], "total": len(reviews),
        "reviews": [dict(r) for r in reviews]})
    formals = q_ro("""
        SELECT id, relation_business_key, domain, from_system_code, from_source_code,
               from_schema_name, from_table_name, from_columns,
               to_system_code, to_source_code, to_schema_name, to_table_name, to_columns,
               join_condition, cardinality, relation_layer, validation_status
        FROM asset.asset_relations ORDER BY id""")
    dump_json("raw_formal_relations.json", {
        "generated_at": report["started_at"], "total": len(formals),
        "relations": [dict(r) for r in formals]})
    report["sections"]["relation_raw"] = f"ok reviews={len(reviews)} formals={len(formals)}"
except Exception as exc:
    report["sections"]["relation_raw"] = f"FAIL {type(exc).__name__}: {str(exc)[:200]}"
    print("[FAIL] relation_raw:", str(exc)[:200])

# ---------------------------------------------------------------- done
report["finished_at"] = datetime.now(UTC).isoformat()
report["run_hint"] = f"out_files={sorted(p.name for p in OUT.iterdir())}"
dump_json("_audit_report.json", report)
ok = all(not str(v).startswith("FAIL") for v in report["sections"].values())
print("[DONE] sections:", json.dumps(report["sections"], ensure_ascii=False))
sys.exit(0 if ok else 1)
