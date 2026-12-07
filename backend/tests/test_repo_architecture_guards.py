"""Executable architecture & safety guards replacing static prose rules in AGENTS.md / backend/AGENTS.md."""
from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_APP = REPO_ROOT / "backend" / "app"
MODELS_DIR = BACKEND_APP / "models"

PROTECTED_MVP_TABLES = frozenset(
    {
        "asset_api_keys",
        "asset_table_owners",
        "asset_business_terms",
        "asset_metadata_snapshots",
    }
)

ALLOW_FETCH_FIRST_MODULES = frozenset(
    {
        "backend/app/services/quality_rule_engine.py",
        "backend/app/services/reporting_pipeline/source_factory.py",
        "backend/app/services/ai_asset_copilot.py",
    }
)


def _extract_model_tables(py_path: Path) -> list[tuple[str, str | None, str | None]]:
    """Return (class_name, __tablename__, schema) for ORM classes in py_path."""
    tree = ast.parse(py_path.read_text(encoding="utf-8-sig"), filename=str(py_path))
    found: list[tuple[str, str | None, str | None]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        tablename: str | None = None
        schema: str | None = None
        for stmt in node.body:
            if not isinstance(stmt, ast.Assign):
                continue
            for target in stmt.targets:
                if not isinstance(target, ast.Name):
                    continue
                if target.id == "__tablename__" and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                    tablename = stmt.value.value
                elif target.id == "__table_args__":
                    if isinstance(stmt.value, ast.Dict):
                        for k, v in zip(stmt.value.keys, stmt.value.values):
                            if isinstance(k, ast.Constant) and k.value == "schema" and isinstance(v, ast.Constant) and isinstance(v.value, str):
                                schema = v.value
                    elif isinstance(stmt.value, ast.Tuple):
                        for elt in stmt.value.elts:
                            if isinstance(elt, ast.Dict):
                                for k, v in zip(elt.keys, elt.values):
                                    if isinstance(k, ast.Constant) and k.value == "schema" and isinstance(v, ast.Constant) and isinstance(v.value, str):
                                        schema = v.value
        if tablename is not None:
            found.append((node.name, tablename, schema))
    return found


def test_all_orm_tables_use_asset_schema_and_prefix() -> None:
    """All ORM tables under backend/app/models must live in schema='asset' and start with 'asset_'."""
    model_tables: list[tuple[str, str, str | None]] = []
    for py_path in sorted(MODELS_DIR.glob("*.py")):
        if py_path.name == "__init__.py":
            continue
        for cls_name, tablename, schema in _extract_model_tables(py_path):
            assert tablename is not None
            model_tables.append((f"{py_path.name}:{cls_name}", tablename, schema))

    assert len(model_tables) >= 100, f"Expected >=100 ORM tables, found {len(model_tables)}"
    bad_prefix = [(loc, tbl) for loc, tbl, _ in model_tables if not tbl.startswith("asset_")]
    bad_schema = [(loc, tbl, sch) for loc, tbl, sch in model_tables if sch != "asset"]
    assert not bad_prefix, f"ORM tables without asset_ prefix: {bad_prefix}"
    assert not bad_schema, f"ORM tables without schema='asset': {bad_schema}"


def test_legacy_mvp_tables_preserved() -> None:
    """The 4 foundational MVP tables in governance.py must never be dropped or renamed."""
    governance_tables = {
        tbl for _, tbl, _ in _extract_model_tables(MODELS_DIR / "governance.py") if tbl
    }
    missing = sorted(PROTECTED_MVP_TABLES - governance_tables)
    assert not missing, f"Protected MVP tables missing from models/governance.py: {missing}"


def test_ai_modules_do_not_reference_action_executors() -> None:
    """AI copilot/tool modules must remain read-only and never couple to asset_action_executors."""
    offenders: list[str] = []
    for py_path in sorted(BACKEND_APP.rglob("*.py")):
        name = py_path.name
        if not (name.startswith("ai_") or (name.startswith("ai") and name.endswith(".py"))):
            continue
        text = py_path.read_text(encoding="utf-8-sig")
        if "asset_action_executors" in text or "ops_executor" in text:
            offenders.append(py_path.relative_to(REPO_ROOT).as_posix())
    assert not offenders, f"AI modules reference action executors: {offenders}"


def _non_docstring_strings(tree: ast.Module) -> list[str]:
    """Return all string literals excluding module/class/function docstrings and comments."""
    doc_nodes: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                doc_nodes.add(id(first.value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_nodes
    ]


def test_no_expired_org_code_or_oracle11g_fetch_first_in_runtime_code() -> None:
    """Expired org code YLV21051 must never reappear; Oracle 11g FETCH FIRST SQL literals stay restricted."""
    yl_hits: list[str] = []
    fetch_first_hits: list[str] = []
    for py_path in sorted(BACKEND_APP.rglob("*.py")):
        rel = py_path.relative_to(REPO_ROOT).as_posix()
        text = py_path.read_text(encoding="utf-8-sig")
        if "YLV21051" in text:
            yl_hits.append(rel)
        if rel in ALLOW_FETCH_FIRST_MODULES:
            continue
        tree = ast.parse(text, filename=str(py_path))
        if any("fetch first" in s.lower() for s in _non_docstring_strings(tree)):
            fetch_first_hits.append(rel)
    assert not yl_hits, f"Expired org code YLV21051 found in backend/app: {yl_hits}"
    assert not fetch_first_hits, f"Unexpected FETCH FIRST in backend/app: {fetch_first_hits}"


def test_protected_legacy_api_prefixes_present() -> None:
    """Protected backward-compatible API paths (/relations/{id}/review and /dict-medical/*) remain registered."""
    relations_py = (BACKEND_APP / "api" / "v1" / "relations.py").read_text(encoding="utf-8-sig")
    dict_med_py = (BACKEND_APP / "api" / "v1" / "dict_medical_api.py").read_text(encoding="utf-8-sig")
    assert 'prefix="/api/v1/relations"' in relations_py
    assert '"/{relation_id}/review"' in relations_py
    assert 'prefix="/api/v1/dict-medical"' in dict_med_py
