#!/usr/bin/env python3
"""Extract SQL strings and equi-JOIN relations from fancyhis C# source.

Scans string literals (verbatim @"" and regular "") for SQL statements,
normalizes C# interpolation to bind params, then parses table aliases and
equi-join conditions to produce relation-candidate evidence for the hisuser
database. Also collects IN-list literals as value-domain evidence.

Read-only against the source tree; writes only the output JSON.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

EXCLUDE_DIRS = {"obj", "bin", ".git", ".vs", "node_modules"}

SQL_HEAD_RE = re.compile(
    r"\b(SELECT\s|INSERT\s+INTO\s|UPDATE\s+\w+\s+SET\s|DELETE\s+FROM\s|"
    r"MERGE\s+INTO\s|WITH\s+\w+\s+AS\s*\()",
    re.IGNORECASE,
)
VERBATIM_STR_RE = re.compile(r'@"((?:[^"]|"")*)"', re.DOTALL)
REGULAR_STR_RE = re.compile(r'"((?:[^"\\\r\n]|\\.)*)"', re.DOTALL)

TABLE_TOKEN_RE = re.compile(
    r"(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+"
    r"((?:[A-Za-z_][A-Za-z0-9_$#]*\.){0,2}[A-Za-z_][A-Za-z0-9_$#]*)",
    re.IGNORECASE,
)
ALIAS_RE = re.compile(
    r"(?:FROM|JOIN)\s+((?:[A-Za-z_][A-Za-z0-9_$#]*\.){0,2}[A-Za-z_][A-Za-z0-9_$#]*)"
    r"\s+(?!INNER|LEFT|RIGHT|FULL|CROSS|JOIN|ON|WHERE|GROUP|ORDER|UNION|SET|"
    r"VALUES|SELECT|AND|OR|AS)([A-Za-z_][A-Za-z0-9_$#]*)",
    re.IGNORECASE,
)
JOIN_EQUI_RE = re.compile(
    r"([A-Za-z_][A-Za-z0-9_$#]*)\.([A-Za-z_][A-Za-z0-9_$#]*)\s*=\s*"
    r"([A-Za-z_][A-Za-z0-9_$#]*)\.([A-Za-z_][A-Za-z0-9_$#]*)"
)
IN_LIST_RE = re.compile(
    r"([A-Za-z_][A-Za-z0-9_$#]*)\s+IN\s*\(([^)]{2,300})\)", re.IGNORECASE
)
SQL_COMMENT_RE = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)


def normalize_interp(sql: str) -> tuple[str, int]:
    """Replace C# interpolation {...} with :p_n bind placeholders."""
    n = 0

    def rep(m):
        nonlocal n
        n += 1
        return f":p{n}"

    norm = re.sub(r"\{[^{}]*\}", rep, sql)
    return norm, n


def clean_sql(sql: str) -> str:
    sql = sql.replace('""', '"')
    sql = re.sub(r"\s+", " ", sql).strip()
    sql = SQL_COMMENT_RE.sub(" ", sql)
    sql = re.sub(r"\s*,\s*", ", ", sql)
    return sql.strip().rstrip(";")


def extract_strings(text: str) -> list[tuple[str, int]]:
    """Return string literal contents with approximate line numbers."""
    out = []
    for m in VERBATIM_STR_RE.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        out.append((m.group(1), line, "verbatim"))
    # regular strings excluding those inside verbatim spans is hard; overlap
    # is acceptable because SQL_HEAD filter will dedupe via hash
    for m in REGULAR_STR_RE.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        frag = m.group(1)
        if len(frag) >= 8 and not frag.startswith("@"):
            out.append((frag, line, "regular"))
    return out


def parse_sql(norm_sql: str) -> dict:
    tables = []
    seen = set()
    alias_map: dict[str, str] = {}
    for m in ALIAS_RE.finditer(norm_sql):
        alias_map[m.group(2).upper()] = m.group(1).upper()
    for m in TABLE_TOKEN_RE.finditer(norm_sql):
        t = m.group(1).upper().rstrip(",")
        if t in ("DUAL",):
            continue
        if t not in seen:
            seen.add(t)
            tables.append(t)
    joins = []
    seen_j = set()
    for m in JOIN_EQUI_RE.finditer(norm_sql):
        a1, c1, a2, c2 = (x.upper() for x in m.groups())
        t1 = alias_map.get(a1, a1 if "." in a1 else None)
        t2 = alias_map.get(a2, a2 if "." in a2 else None)
        if t1 and t2 and t1 != t2:
            key = tuple(sorted([(t1, c1), (t2, c2)]))
            if key not in seen_j:
                seen_j.add(key)
                joins.append(
                    {
                        "left": {"table": t1, "column": c1, "alias": a1},
                        "right": {"table": t2, "column": c2, "alias": a2},
                    }
                )
    in_lists = []
    for m in IN_LIST_RE.finditer(norm_sql):
        vals = m.group(2)
        if re.fullmatch(r"(?:\s*'(?:[^']{0,40})'\s*,?){1,12}", vals):
            items = re.findall(r"'([^']*)'", vals)
            in_lists.append({"column_ref": m.group(1).upper(), "values": items})
    return {"tables": tables, "alias_map": alias_map, "joins": joins, "in_lists": in_lists}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--src-root", default=r"E:\嘉和\fancyhis\省二HIS",
        help="fancyhis source root (read-only)",
    )
    ap.add_argument("--output", required=True)
    ap.add_argument(
        "--min-length", type=int, default=25,
        help="min cleaned SQL length to keep",
    )
    args = ap.parse_args()

    root = Path(args.src_root)
    stmts = []
    seen_hash = set()
    files_scanned = 0
    for path in root.rglob("*.cs"):
        if any(p in EXCLUDE_DIRS for p in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        files_scanned += 1
        for frag, line, kind in extract_strings(text):
            # concatenate adjacent literal parts is skipped; single fragments only
            if kind == "regular":
                frag = frag.encode().decode("unicode_escape", "replace")
            if not SQL_HEAD_RE.search(frag):
                continue
            norm, interp_count = normalize_interp(frag)
            sql = clean_sql(norm)
            if len(sql) < args.min_length:
                continue
            h = hashlib.sha256(sql.encode("utf-8", "replace")).hexdigest()
            if h in seen_hash:
                for s in stmts:
                    if s["sha256"] == h:
                        s["occurrences"] += 1
                        s["files"].append(f"{path}:{line}")
                        break
                continue
            seen_hash.add(h)
            parsed = parse_sql(sql)
            stmts.append(
                {
                    "sha256": h,
                    "file": str(path),
                    "line": line,
                    "files": [f"{path}:{line}"],
                    "occurrences": 1,
                    "interp_params": interp_count,
                    "sql": sql[:4000],
                    "tables": parsed["tables"],
                    "joins": parsed["joins"],
                    "in_lists": parsed["in_lists"],
                }
            )

    out = {
        "scan_meta": {
            "src_root": str(root),
            "files_scanned": files_scanned,
            "distinct_sql": len(stmts),
            "sql_with_join": sum(1 for s in stmts if s["joins"]),
            "sql_with_inlist": sum(1 for s in stmts if s["in_lists"]),
            "note": "interpolation {x} normalized to :p_n; verbatim+regular "
            "literals; single-fragment only (adjacent concat not merged)",
        },
        "statements": stmts,
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"scanned {files_scanned} files; {len(stmts)} distinct SQL; "
        f"{out['scan_meta']['sql_with_join']} with joins; "
        f"{out['scan_meta']['sql_with_inlist']} with IN-lists -> {out_path}"
    )


if __name__ == "__main__":
    main()
