#!/usr/bin/env python3
"""Extract FreeSql LINQ join relations from fancyhis C# source.

Parses .LeftJoin/.InnerJoin/.RightJoin(lambda) calls and WithMany/WithMany
fluent navigation configs, mapping lambda property equality to entity-table
columns using the entity scan JSON. Output feeds relation-candidate
generation for the hisuser database.

Read-only against the source tree; writes only the output JSON.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

EXCLUDE_DIRS = {"obj", "bin", ".git", ".vs", "node_modules"}

JOIN_CALL_RE = re.compile(
    r"\.(LeftJoin|InnerJoin|RightJoin|FullJoin|LeftJoinIf|InnerJoinIf)"
    r"(?:<(?P<gens>[^<>]*(?:<[^<>]*>[^<>]*)*)>)?\s*\(\("
    r"\s*(?P<p1>[A-Za-z_][A-Za-z0-9_]*)\s*,\s*"
    r"(?P<p2>[A-Za-z_][A-Za-z0-9_]*)\s*\)\s*=>\s*"
    r"(?P<body>[^;]{3,600}?)\)",
    re.DOTALL,
)
# generic From<T1,T2,...> to bind lambda param types when no explicit generic
FROM_GENERICS_RE = re.compile(
    r"\.(?:From|Select)<(?P<gens>[A-Za-z0-9_,<>\s]+)>\(", re.DOTALL
)
WITH_MANY_RE = re.compile(
    r"\.WithMany(?:\s*<[^>]*>)?\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*=>\s*"
    r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s*,\s*([A-Za-z_][A-Za-z0-9_]*)\s*=>\s*([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*))?",
    re.DOTALL,
)
WITH_ONE_RE = re.compile(
    r"\.WithOne(?:\s*<[^>]*>)?\(\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*=>\s*"
    r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*))?",
    re.DOTALL,
)
CONFIG_ENTITY_RE = re.compile(
    r"CodeFirst\.Entity<\s*([A-Za-z0-9_]+)\s*>|Entity<\s*([A-Za-z0-9_]+)\s*>"
)
EQUALITY_RE = re.compile(
    r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\s*==\s*"
    r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)"
)


def build_entity_index(entity_scan_path: Path) -> dict:
    d = json.loads(entity_scan_path.read_text(encoding="utf-8"))
    idx = {}
    for e in d["entities"]:
        cols = {c["cs_prop"]: c["column"] for c in e["columns"]}
        idx[e["class"]] = {
            "table": e["table"],
            "schema": e["schema"],
            "columns": cols,
            "file": e["file"],
        }
    return idx


def resolve_table(idx: dict, class_name: str | None) -> dict | None:
    if not class_name:
        return None
    hit = idx.get(class_name)
    if hit:
        return {
            "entity": class_name,
            "table": hit["table"],
            "schema": hit["schema"],
        }
    return None


def scan_file(path: Path, text: str, idx: dict) -> tuple[list, list]:
    joins = []
    navs = []
    # split file into statement-ish chunks around join calls for generic lookup
    for m in JOIN_CALL_RE.finditer(text):
        kind = m.group(1)
        p1, p2 = m.group("p1"), m.group("p2")
        body = m.group("body")
        gens = m.group("gens")
        # find preceding From<>/Select<> generics to infer types
        lookback = text[max(0, m.start() - 400) : m.start()]
        gen_classes = []
        gm = None
        for gm in FROM_GENERICS_RE.finditer(lookback):
            pass
        if gm:
            gen_classes = [
                g.strip()
                for g in re.split(r",(?![^<>]*>)", gm.group("gens"))
                if re.fullmatch(r"[A-Za-z0-9_]+", g.strip())
            ]
        if gens:
            gen_classes = [
                g.strip()
                for g in re.split(r",(?![^<>]*>)", gens)
                if re.fullmatch(r"[A-Za-z0-9_]+", g.strip())
            ]
        t1 = (
            resolve_table(idx, gen_classes[0]) if len(gen_classes) >= 1 else None
        )
        t2 = (
            resolve_table(idx, gen_classes[1]) if len(gen_classes) >= 2 else None
        )
        pairs = []
        for em in EQUALITY_RE.finditer(body):
            a, pa, b, pb = em.groups()
            pa_col = pb_col = None
            ea = t1["entity"] if (t1 and a == p1) else (t2["entity"] if (t2 and a == p2) else None)
            eb = t2["entity"] if (t2 and b == p2) else (t1["entity"] if (t1 and b == p1) else None)
            if ea:
                pa_col = idx[ea]["columns"].get(pa)
            if eb:
                pb_col = idx[eb]["columns"].get(pb)
            pairs.append(
                {
                    "left": {"param": a, "prop": pa, "column": pa_col, "table": (t1 or {}).get("table") if a == p1 else (t2 or {}).get("table")},
                    "right": {"param": b, "prop": pb, "column": pb_col, "table": (t2 or {}).get("table") if b == p2 else (t1 or {}).get("table")},
                    "left_entity": ea,
                    "right_entity": eb,
                }
            )
        line = text.count("\n", 0, m.start()) + 1
        joins.append(
            {
                "kind": kind,
                "file": str(path),
                "line": line,
                "gen_types": gen_classes[:4],
                "pairs": pairs,
                "body": re.sub(r"\s+", " ", body)[:200],
            }
        )
    # fluent navigation config
    for m in WITH_MANY_RE.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        navs.append(
            {
                "file": str(path),
                "line": line,
                "many_side_prop": m.group(3),
                "one_side_prop": m.group(6) if m.group(6) else None,
                "fk_prop": m.group(3),
            }
        )
    return joins, navs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src-root", default=r"E:\嘉和\fancyhis\省二HIS")
    ap.add_argument("--entity-scan", required=True, help="entity scan JSON")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    idx = build_entity_index(Path(args.entity_scan))
    root = Path(args.src_root)
    all_joins = []
    all_navs = []
    files = 0
    for path in root.rglob("*.cs"):
        if any(p in EXCLUDE_DIRS for p in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        if "Join" not in text and "WithMany" not in text:
            continue
        files += 1
        j, n = scan_file(path, text, idx)
        all_joins.extend(j)
        all_navs.extend(n)

    # aggregate distinct entity-pair join edges
    edges = {}
    for j in all_joins:
        ea_set = {
            p["left_entity"] for p in j["pairs"] if p["left_entity"]
        } | {p["right_entity"] for p in j["pairs"] if p["right_entity"]}
        if len(ea_set) < 2:
            continue
        for p in j["pairs"]:
            if not (p["left_entity"] and p["right_entity"]):
                continue
            key = tuple(sorted([(p["left_entity"], p["left"].get("column")), (p["right_entity"], p["right"].get("column"))]))
            edges.setdefault(key, []).append(
                {"file": j["file"], "line": j["line"], "kind": j["kind"]}
            )

    out = {
        "scan_meta": {
            "src_root": str(root),
            "files_with_join_tokens": files,
            "join_calls": len(all_joins),
            "distinct_entity_edges": len(edges),
            "nav_configs": len(all_navs),
        },
        "join_calls": all_joins,
        "edges": [
            {
                "entities": [k[0][0], k[1][0]],
                "columns": [k[0][1], k[1][1]],
                "evidence_count": len(v),
                "evidence": v[:10],
            }
            for k, v in sorted(
                edges.items(), key=lambda kv: -len(kv[1])
            )
        ],
        "nav_configs": all_navs,
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"join_calls={len(all_joins)} distinct_edges={len(edges)} "
        f"navs={len(all_navs)} -> {out_path}"
    )


if __name__ == "__main__":
    main()
