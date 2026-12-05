#!/usr/bin/env python3
"""Scan fancyhis (新HIS) C# source tree for FreeSql entity definitions.

Extracts [Table]/[Column]/[Navigate] attributes, XML doc comments (field
semantics and value-domain hints), enum definitions, and repository db-key
routing. Output is a JSON asset for table-structure / relation / value-domain
analysis of the hisuser database.

Read-only against the source tree; writes only the output JSON.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

CS_EXT = "*.cs"
EXCLUDE_DIRS = {"obj", "bin", ".git", ".vs", "node_modules"}

CLASS_RE = re.compile(
    r"^\s*(?:public|internal|partial|abstract|sealed|\s)+"
    r"(?:class|enum)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)
TABLE_ATTR_RE = re.compile(r"\[Table\(([^)]*)\)", re.DOTALL)
TABLE_NAME_RE = re.compile(r'(?:Name\s*=\s*)?"((?:[^"\\]|\\.)*)"')
COLUMN_ATTR_RE = re.compile(r"\[Column\(([^)]*)\)", re.DOTALL)
NAVIGATE_ATTR_RE = re.compile(r"\[Navigate\(([^)]*)\)", re.DOTALL)
PROP_RE = re.compile(
    r"^\s*public\s+(?:virtual\s+)?([A-Za-z_][A-Za-z0-9_<>\?\[\],\s]*)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*\{\s*get;"
)
ENUM_MEMBER_RE = re.compile(
    r"^\s*(?:\[Description\(\"([^\"]*)\"\)\])?\s*"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\d+)\s*,",
    re.MULTILINE,
)
NS_RE = re.compile(r"namespace\s+([A-Za-z_][A-Za-z0-9_.]*)")
COMMENT_VALUE_DOMAIN_RE = re.compile(
    r"(\d+)\s*[：:]\s*([^/；;\n]{1,60}?)(?=\s*\d+\s*[：:]|\s*$|[/；;\n])"
)
REPO_CLASS_RE = re.compile(
    r"class\s+([A-Za-z0-9_]+)\s*:\s*([A-Za-z0-9_<>,\s]+)"
)
REPO_BASEKEY_RE = re.compile(r"base\s*\(\s*DbKeys\.([A-Za-z0-9_]+)")
USE_CLOUD_RE = re.compile(r"UseCloud\(\s*DbKeys\.([A-Za-z0-9_]+)")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def strip_comments_noise(line: str) -> str:
    return line.strip().lstrip("/").strip()


def parse_attr_args(argtext: str) -> dict:
    """Split attribute argument text into key=positionals."""
    args: dict = {}
    # match Name = "..." style pairs
    for m in re.finditer(
        r'([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"((?:[^"\\]|\\.)*)"', argtext
    ):
        args[m.group(1)] = m.group(2)
    for m in re.finditer(
        r'([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(true|false|\d+|null)', argtext
    ):
        args[m.group(1)] = m.group(2)
    # positional string first arg (e.g. [Table("X")])
    m = re.match(r'^\s*"((?:[^"\\]|\\.)*)"', argtext.strip())
    if m and "Name" not in args:
        args["Name"] = m.group(1)
    return args


def scan_entity_file(path: Path, text: str) -> list[dict]:
    """Parse entity classes with [Table] attribute from one file."""
    entities = []
    ns = NS_RE.search(text)
    namespace = ns.group(1) if ns else ""
    # locate class blocks: attribute cluster right before class keyword
    for m in re.finditer(
        r"((?:\s*\[[^\[\]]*\]\s*)+)((?:public|internal|partial|abstract|sealed|\s)*"
        r"(?:class|enum)\s+([A-Za-z_][A-Za-z0-9_]*)[^{]*\{)",
        text,
    ):
        attrs_block = m.group(1)
        tattr = TABLE_ATTR_RE.search(attrs_block)
        if not tattr:
            continue
        table_args = parse_attr_args(tattr.group(1))
        table_name = table_args.get("Name", "")
        class_name = m.group(3)
        # brace-balanced body scan starting at class '{'
        body_start = m.group(0).rfind("{") + m.start()
        depth = 0
        i = body_start
        body_end = len(text)
        while i < len(text):
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    body_end = i
                    break
            i += 1
        body = text[body_start : body_end + 1]

        columns = []
        navigations = []
        comment_buf: list[str] = []
        attr_buf = ""
        j = 0
        while j < len(body):
            line_end = body.find("\n", j)
            if line_end == -1:
                line_end = len(body)
            line = body[j:line_end]
            stripped = line.strip()
            if stripped.startswith("///"):
                comment_buf.append(strip_comments_noise(stripped))
            elif stripped.startswith("["):
                attr_buf += stripped
            elif PROP_RE.match(line):
                pm = PROP_RE.match(line)
                col = None
                if attr_buf:
                    ca = COLUMN_ATTR_RE.search(attr_buf)
                    if ca:
                        cargs = parse_attr_args(ca.group(1))
                        col = {
                            "cs_type": pm.group(1).strip(),
                            "cs_prop": pm.group(2),
                            "column": cargs.get("Name", pm.group(2).upper()),
                            "is_primary": cargs.get("IsPrimary") == "true",
                            "is_identity": cargs.get("IsIdentity") == "true",
                        }
                    na = NAVIGATE_ATTR_RE.search(attr_buf)
                    if na:
                        navigations.append(
                            {
                                "cs_prop": pm.group(2),
                                "cs_type": pm.group(1).strip(),
                                "attr": re.sub(r"\s+", " ", na.group(1))[:300],
                            }
                        )
                if col is not None:
                    comment = " ".join(comment_buf).strip()
                    col["comment"] = comment
                    domains = COMMENT_VALUE_DOMAIN_RE.findall(comment)
                    if domains:
                        col["comment_value_domain"] = [
                            {"value": v, "meaning": mm.strip()} for v, mm in domains
                        ]
                    columns.append(col)
                comment_buf = []
                attr_buf = ""
            elif (
                stripped
                and not stripped.startswith("//")
                and not attr_buf.rstrip().endswith("]")
                and "(" not in attr_buf
            ):
                # 非属性普通代码行重置注释/属性缓冲
                comment_buf = []
                attr_buf = ""
            j = line_end + 1

        full_name = table_name
        schema = ""
        if "." in full_name:
            schema, _, base = full_name.partition(".")
            schema = schema.strip().strip('"').upper()
            base = base.strip().strip('"').upper()
        else:
            base = full_name.strip().strip('"').upper()
        entities.append(
            {
                "class": class_name,
                "namespace": namespace,
                "file": str(path),
                "table": base,
                "schema": schema,
                "table_attr_raw": table_name,
                "columns": columns,
                "navigations": navigations,
                "source_sha256": sha256_text(text),
            }
        )
    return entities


def scan_enum_file(path: Path, text: str) -> list[dict]:
    out = []
    ns = NS_RE.search(text)
    namespace = ns.group(1) if ns else ""
    for m in re.finditer(
        r"(?:public|internal)\s+enum\s+([A-Za-z_][A-Za-z0-9_]*)[^{]*\{", text
    ):
        name = m.group(1)
        start = m.end() - 1
        depth = 0
        i = start
        end = len(text)
        while i < len(text):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
            i += 1
        body = text[start:end]
        members = []
        # member with optional [Description] and /// comment
        for em in re.finditer(
            r'(?:\[Description\("([^"]*)"\)\]\s*)?'
            r"(?:///\s*([^\n]*)\s*)?"
            r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\d+)\s*,",
            body,
            re.MULTILINE,
        ):
            members.append(
                {
                    "name": em.group(3),
                    "value": int(em.group(4)),
                    "description": em.group(1) or "",
                }
            )
        if members:
            out.append(
                {
                    "enum": name,
                    "namespace": namespace,
                    "file": str(path),
                    "members": members,
                }
            )
    return out


def scan_repo_routing(root: Path) -> dict:
    """Map entity class -> db key via repository base constructor."""
    routing: dict[str, list[dict]] = {}
    for path in root.rglob(CS_EXT):
        if any(p in EXCLUDE_DIRS for p in path.parts):
            continue
        if "Repositories" not in path.parts and "Repository" not in path.name:
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        key = REPO_BASEKEY_RE.search(text)
        for cm in REPO_CLASS_RE.finditer(text):
            base = cm.group(2)
            for ent in re.findall(r"(?:Base<|^|\s,)\s*([A-Za-z0-9_]+Entity)", base):
                routing.setdefault(ent, []).append(
                    {
                        "repo": cm.group(1),
                        "db_key": key.group(1) if key else None,
                        "file": str(path),
                    }
                )
    return routing


def scan_use_cloud(root: Path) -> list[dict]:
    uses = []
    for path in root.rglob(CS_EXT):
        if any(p in EXCLUDE_DIRS for p in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for m in USE_CLOUD_RE.finditer(text):
            uses.append(
                {"db_key": m.group(1), "file": str(path)}
            )
    return uses


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--src-root",
        default=r"E:\嘉和\fancyhis\省二HIS",
        help="fancyhis source root (read-only)",
    )
    ap.add_argument("--output", required=True, help="output JSON path")
    args = ap.parse_args()

    root = Path(args.src_root)
    entities: list[dict] = []
    enums: list[dict] = []
    files_scanned = 0
    for path in root.rglob(CS_EXT):
        if any(p in EXCLUDE_DIRS for p in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        files_scanned += 1
        entities.extend(scan_entity_file(path, text))
        enums.extend(scan_enum_file(path, text))

    routing = scan_repo_routing(root)
    for ent in entities:
        hits = routing.get(ent["class"], [])
        ent["repos"] = hits
        # AppDb(admindb)=hisuser 默认；其余键显式
        keys = {h["db_key"] for h in hits if h["db_key"]}
        ent["db_keys"] = sorted(keys)

    out = {
        "scan_meta": {
            "src_root": str(root),
            "files_scanned": files_scanned,
            "entity_count": len(entities),
            "enum_count": len(enums),
            "note": "AppDb(admindb)=hisuser@10.10.10.14:1521/his default; "
            "db_keys from repository base(DbKeys.X); empty=未发现显式仓储路由",
        },
        "entities": entities,
        "enums": enums,
        "use_cloud_refs": scan_use_cloud(root),
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        f"scanned {files_scanned} cs files; "
        f"{len(entities)} entities, {len(enums)} enums -> {out_path}"
    )


if __name__ == "__main__":
    main()
