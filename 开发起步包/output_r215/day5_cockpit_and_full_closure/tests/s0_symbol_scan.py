# -*- coding: utf-8 -*-
"""D5-S0 只读符号引用扫描（AST，非 rg 单扫）。

扫描 backend/app 与 backend/tests，针对三个待拆分服务模块：
  quality_execution_service / jhemr_identity_adapter / identity_sync_orchestrator
分列：可解析引用（import/别名/属性访问）与无法静态解析点（动态导入、
变量间接 setattr、字符串拼接 target 等）。
输出 baseline/s0_symbol_and_monkeypatch_refs.json。
"""
import ast
import json
import os
import sys
from collections import defaultdict

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
SCAN_ROOTS = [os.path.join(REPO, "backend", "app"), os.path.join(REPO, "backend", "tests")]
TARGETS = {
    "quality_execution_service",
    "jhemr_identity_adapter",
    "identity_sync_orchestrator",
}
OUT = os.path.join(REPO, "开发起步包", "output_r215", "day5_cockpit_and_full_closure",
                   "baseline", "s0_symbol_and_monkeypatch_refs.json")


def rel(p):
    return os.path.relpath(p, REPO).replace("\\", "/")


class Collector(ast.NodeVisitor):
    def __init__(self, path, src):
        self.path = path
        self.src = src.splitlines()
        # module-name -> alias bound in this file (import name or asname)
        self.aliases = set()          # local names bound to target modules
        self.from_symbols = {}        # local name -> (module, orig_name) for ANY from-import
        self.resolvable = []          # dict entries
        self.unresolvable = []        # dict entries
        self.patch_targets = []       # (file, lineno, kind, target_desc)

    def note(self, bucket, kind, node, detail):
        entry = {
            "file": rel(self.path), "line": getattr(node, "lineno", None), "kind": kind,
            "detail": detail,
        }
        line_text = self.src[node.lineno - 1].strip() if getattr(node, "lineno", None) else ""
        entry["src"] = line_text[:300]
        bucket.append(entry)

    # ---- imports ----
    def visit_Import(self, node):
        for a in node.names:
            root = a.name.split(".")[0]
            if root in TARGETS or a.name.split(".")[-1] in TARGETS:
                self.aliases.add(a.asname or a.name.split(".")[-1])
                self.note(self.resolvable, "import_module", node, a.name)
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        mod = node.module or ""
        base = mod.split(".")[-1]
        is_target_module = base in TARGETS
        for a in node.names:
            if is_target_module:
                self.aliases.add(a.asname or base)
                self.note(self.resolvable, "from_import_module", node,
                          f"from {mod} import {a.name}" + (f" as {a.asname}" if a.asname else ""))
            else:
                self.from_symbols[a.asname or a.name] = (mod, a.name)
        self.generic_visit(node)

    # ---- attribute access through module alias ----
    def visit_Attribute(self, node):
        try:
            base = self._dotted_base(node)
            if base and base.split(".")[0] in self.aliases:
                self.note(self.resolvable, "module_attr_access", node, base)
        except Exception:
            pass
        self.generic_visit(node)

    def _dotted_base(self, node):
        parts = []
        cur = node
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
            return ".".join(reversed(parts))
        return None

    # ---- function defs: default args referencing target symbols ----
    def visit_FunctionDef(self, node):
        for d in list(node.args.defaults) + [x for x in node.args.kw_defaults if x]:
            for sub in ast.walk(d):
                if isinstance(sub, ast.Name) and sub.id in self.aliases:
                    self.note(self.resolvable, "default_arg_capture", sub,
                              f"def {node.name}: default uses {sub.id}")
        self.generic_visit(node)

    # ---- calls: monkeypatch/patch/dynamic import ----
    def visit_Call(self, node):
        name = None
        if isinstance(node.func, ast.Name):
            name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            name = node.func.attr
        # dynamic imports
        if name in ("import_module", "__import__", "importlib"):
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    if arg.value.split(".")[-1] in TARGETS:
                        self.note(self.resolvable, "dynamic_import_const", node, arg.value)
                else:
                    self.note(self.unresolvable, "dynamic_import_nonconst", node,
                              ast.dump(arg)[:120])
        # monkeypatch.setattr / patch / patch.object / spy_on
        if name in ("setattr",) and len(node.args) >= 2 and not (
            isinstance(node.args[0], ast.Attribute) or isinstance(node.args[0], ast.Name)
        ):
            self.note(self.unresolvable, "builtin_setattr_nontrivial_target", node,
                      ast.dump(node.args[0])[:120])
        if name in ("setattr", "patch", "patch.object", "spy_on", "delete", "delattr",
                    "setenv", "undo"):
            self._record_patchish(node, name)
        self.generic_visit(node)

    def _record_patchish(self, node, name):
        kind = "patch_like_call"
        target_desc = []
        target_node = None
        for arg in node.args[:2]:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                target_desc.append(f"str:{arg.value}")
            elif isinstance(arg, (ast.Name, ast.Attribute)):
                dotted = self._dotted_base(arg) or getattr(arg, "id", "?")
                target_desc.append(f"obj:{dotted}")
                if isinstance(arg, ast.Attribute):
                    target_node = arg
            else:
                target_desc.append("nonconst:" + ast.dump(arg)[:80])
        hits_target = any(t.split(".")[-1] in TARGETS for t in target_desc if t.startswith("obj:"))
        hits_str = any(t.split(".")[-1] in TARGETS for t in target_desc if t.startswith("str:"))
        nonconst = any(t.startswith("nonconst:") for t in target_desc)
        entry = {
            "file": rel(self.path), "line": node.lineno, "call": name,
            "targets": target_desc,
            "hits_target_module": hits_target or hits_str,
            "src": self.src[node.lineno - 1].strip()[:300],
        }
        self.patch_targets.append(entry)
        if nonconst:
            entry["why"] = "含非常量 target，静态不可完全解析"
            self.note(self.unresolvable, "patch_nonconst_target", node, str(target_desc))
        if hits_target or hits_str:
            self.note(self.resolvable, "patch_target_hits_service", node, str(target_desc))
        # target attribute base check
        if target_node is not None:
            base = self._dotted_base(target_node)
            if base and base.split(".")[0] in self.aliases:
                self.note(self.resolvable, "patch_attr_on_module_alias", node, base)


def scan():
    resolvable, unresolvable, patch_targets = [], [], []
    files_scanned = 0
    per_file_target_refs = defaultdict(list)
    for root_dir in SCAN_ROOTS:
        for dirpath, _dirs, files in os.walk(root_dir):
            if "__pycache__" in dirpath:
                continue
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                p = os.path.join(dirpath, fn)
                try:
                    src = open(p, encoding="utf-8").read()
                    tree = ast.parse(src)
                except Exception as exc:  # 语法/编码问题单列
                    unresolvable.append({"file": rel(p), "kind": "parse_error", "detail": str(exc)})
                    continue
                files_scanned += 1
                col = Collector(p, src)
                col.visit(tree)
                resolvable.extend(col.resolvable)
                unresolvable.extend(col.unresolvable)
                patch_targets.extend(col.patch_targets)
                for r in col.resolvable:
                    per_file_target_refs[r["file"]].append(f'{r["kind"]}@{r["line"]}')
    # 字符串形式的模块名（rg 式补充：模块名字符串出现点，供交叉核对动态引用）
    result = {
        "generated_by": "s0_symbol_scan.py (AST)",
        "targets": sorted(TARGETS),
        "files_scanned": files_scanned,
        "summary": {
            "resolvable_refs": len(resolvable),
            "unresolvable_points": len(unresolvable),
            "patch_like_calls_total": len(patch_targets),
            "patch_calls_hitting_targets": sum(1 for t in patch_targets if t["hits_target_module"]),
        },
        "resolvable": resolvable,
        "unresolvable": unresolvable,
        "patch_targets": patch_targets,
        "per_file_target_refs": dict(sorted(per_file_target_refs.items())),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(json.dumps(result["summary"], ensure_ascii=False))
    print("per-file:", json.dumps({k: len(v) for k, v in result["per_file_target_refs"].items()},
                                  ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(scan())
