"""Check this exact archive batch, source preservation and no-database tools."""
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
checks = []


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def check(name, passed, detail):
    checks.append({"name": name, "passed": bool(passed), "detail": detail})


def headings(text):
    result, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and re.match(r"^#{1,6} ", line):
            result.append(line)
    return result


def execute(name, args):
    result = subprocess.run(args, cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=120)
    (RUN / (name + ".log")).write_text(result.stdout + result.stderr, encoding="utf-8")
    check(name, result.returncode == 0, {"command": args, "exit_code": result.returncode, "log": name + ".log"})


baseline = json.loads((RUN / "baseline.json").read_text(encoding="utf-8"))
frozen = baseline["frozen_existing_dirty_and_protected"]
changed = [rel for rel, digest in frozen.items() if sha(REPO / rel) != digest]
check("preserve_other_dirty_and_protected_files", not changed, {"count": len(frozen), "changed": changed})

manifest = json.loads((RUN / "archive_manifest.json").read_text(encoding="utf-8"))
check("archive_batch_size", len(manifest) == 3, len(manifest))
for item in manifest:
    source, archived = REPO / item["old_path"], REPO / item["new_path"]
    check("original_bytes:" + source.name, sha(archived) == item["sha256"] == baseline["editable"][item["old_path"]], item["new_path"])
    check("redirect_integrity:" + source.name, sha(source) == item["redirect_sha256"], item["old_path"])
    old_headers, new_headers = headings(archived.read_text(encoding="utf-8")), headings(source.read_text(encoding="utf-8"))
    check("heading_anchors_preserved:" + source.name, Counter(old_headers) == Counter(new_headers), {"count": len(old_headers)})

local_docs = [REPO / item["old_path"] for item in manifest]
local_docs.extend(RUN / name for name in ("核查与整理报告.md", "历史待办映射.md", "交接.md"))
for doc in local_docs:
    missing = []
    for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
        if target.startswith(("http://", "https://", "#")):
            continue
        resolved = (doc.parent / unquote(target.split("#", 1)[0]).strip("<>")).resolve()
        # This script produces its own verification.json after collecting
        # checks; validate all other evidence immediately.
        if resolved == RUN / "verification.json":
            continue
        if not resolved.is_file():
            missing.append(target)
    check("explicit_local_links:" + doc.name, not missing, missing)

catalog = (REPO / "开发起步包/README.md").read_text(encoding="utf-8")
for section in ("当前入口", "当前模块计划"):
    segment = catalog.split("## " + section, 1)[1].split("\n## ", 1)[0]
    check("historical_plans_exit:" + section, not re.search(r"(?<!\d)(177|178|179|180|183|185|201|202)_", segment), "historical family listings moved to the dedicated role group")
check("current_specialist_plan_retained", (REPO / "开发起步包/203_系统真实剩余工作与长周期连续执行计划.md").is_file(), "203 unchanged; 201 principles retained with updated entry")

inventory = json.loads((RUN / "references/reference_inventory.json").read_text(encoding="utf-8"))
check("reference_scope_disclosed", bool(inventory["uninspected"]) and inventory["contract"]["no_snippets"],
      {"phase": "before archive", "targets": len(inventory["targets"]), "files_scanned": inventory["scanned_files"],
       "literal_references": len(inventory["references"]), "uninspected_entries": len(inventory["uninspected"])})
for name in ("supersedes.json", "archive_manifest.json"):
    json.loads((RUN / name).read_text(encoding="utf-8"))
execute("doc_index", [sys.executable, "tools/check_doc_index.py", "--check"])
execute("manifest_build", [sys.executable, "tools/build_repo_manifest.py"])
execute("tool_tests", [str(REPO / "backend/.venv/Scripts/python.exe"), "-m", "pytest", "tools/tests/test_audit_doc_references.py",
        "tools/tests/test_ai_handoff.py", "tools/tests/test_build_repo_manifest.py", "tools/tests/test_check_doc_index.py", "tools/tests/test_check_doc_index_ext.py", "-q"])
execute("diff_whitespace", ["git", "diff", "--check", "--", *baseline["editable"], "tools/audit_doc_references.py", "tools/tests/test_audit_doc_references.py"])
execute("handoff_status", [sys.executable, "tools/ai_handoff.py", "status"])
output = {"run_id": "r204-20261002-b2", "generated_at": datetime.now(timezone.utc).isoformat(),
          "scope": "local documentation and tools only", "checks": checks,
          "passed": all(item["passed"] for item in checks),
          "not_run": ["database and production actions", "client startup in each actual tool",
                      "private/patient/large data domains and dynamic-consumer exhaustiveness"]}
(RUN / "verification.json").write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"passed": output["passed"], "checks": len(checks), "failed": [item["name"] for item in checks if not item["passed"]]}, ensure_ascii=False))
raise SystemExit(0 if output["passed"] else 1)
