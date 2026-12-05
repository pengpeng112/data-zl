"""Verify this bounded documentation and coordination batch without a database."""
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
checks = []


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(name, passed, detail):
    checks.append({"name": name, "passed": bool(passed), "detail": detail})


def execute(name, args):
    result = subprocess.run(args, cwd=REPO, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=120)
    (RUN / (name + ".log")).write_text(result.stdout + result.stderr, encoding="utf-8")
    check(name, result.returncode == 0, {"command": args, "exit_code": result.returncode,
                                       "log": name + ".log"})
    return result


baseline = json.loads((RUN / "baseline.json").read_text(encoding="utf-8-sig"))
protected = baseline["protected_files"]
changed = [rel for rel, sha in protected.items() if digest(REPO / rel) != sha]
check("protected_files", not changed, {"count": len(protected), "changed": changed})

archive = json.loads((RUN / "archive_manifest.json").read_text(encoding="utf-8-sig"))
check("archive_byte_identity", digest(REPO / archive["new_path"]) == archive["sha256"]
      == baseline["files"][archive["old_path"]], archive["new_path"])

for relative in ("三仓库检查处理提示词-数据资产.md",
                 "开发起步包/204_启动入口与文档分层整理及持续维护执行计划.md"):
    document = REPO / relative
    missing = []
    for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
        if target.startswith(("https://", "http://", "#")):
            continue
        local_target = unquote(target.split("#", 1)[0]).strip("<>")
        if not (document.parent / local_target).is_file():
            missing.append(target)
    check("local_links:" + relative, not missing, missing)

claude = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
check("claude_local_import", "@AGENTS.md" in claude.splitlines(), "local import, no whole-catalog import")
agent_size = (REPO / "AGENTS.md").stat().st_size
check("repository_instruction_size", all(agent_size + (REPO / f"{d}/AGENTS.md").stat().st_size < 32768
      for d in ("backend", "frontend")), {"root_bytes": agent_size, "note": "excludes user global instructions"})

routes = {
    "接手": [".agents/skills/project-task-resume/SKILL.md"],
    "探库计划": ["开发起步包/205_全系统数据库只读再探索与差量分析长任务计划.md"],
    "发布": [".agents/skills/ops-runbook/SKILL.md"],
    "查询": ["取数/START_HERE.md", ".agents/skills/query-governance-intake/SKILL.md"],
    "归档": ["开发起步包/204_启动入口与文档分层整理及持续维护执行计划.md"],
    "代码": ["backend/AGENTS.md", "frontend/AGENTS.md"],
}
index = (REPO / "INDEX.md").read_text(encoding="utf-8")
for label, paths in routes.items():
    check("offline_route:" + label, all((REPO / path).is_file() and path in index for path in paths), paths)

execute("doc_index", [sys.executable, "tools/check_doc_index.py", "--check"])
execute("manifest_build", [sys.executable, "tools/build_repo_manifest.py"])
manifest = json.loads((REPO / "tools/.cache/repo_manifest.json").read_text(encoding="utf-8"))
check("derived_classification", all("artifact_class" in item for item in manifest["items"].values()),
      {"items": len(manifest["items"]), "sections": manifest["sections"], "authority": manifest["contract"]["authority_priority"]})
execute("tool_tests", [str(REPO / "backend/.venv/Scripts/python.exe"), "-m", "pytest",
        "tools/tests/test_ai_handoff.py", "tools/tests/test_build_repo_manifest.py",
        "tools/tests/test_check_doc_index.py", "tools/tests/test_check_doc_index_ext.py", "-q"])
execute("ignore_rules", ["git", "check-ignore", ".agents/collaboration/claims/example.json",
        "tools/.cache/repo_manifest.json"])
execute("handoff_status", [sys.executable, "tools/ai_handoff.py", "status"])
execute("diff_whitespace", ["git", "diff", "--check", "--", *baseline["files"],
        "开发起步包/_archive/README.md", "tools/ai_handoff.py", "tools/tests/test_ai_handoff.py",
        "tools/tests/test_build_repo_manifest.py"])

output = {"run_id": "r204-20261002", "generated_at": datetime.now(timezone.utc).isoformat(),
          "scope": "local documentation and coordination; no database or production actions",
          "checks": checks, "passed": all(item["passed"] for item in checks),
          "not_run": ["各工具实机自动加载/网页客户端访问", "数据库/全栈/生产验收", "全仓逐文件引用及生成器核查"]}
(RUN / "verification.json").write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"passed": output["passed"], "checks": len(checks),
                  "failed": [item["name"] for item in checks if not item["passed"]]}, ensure_ascii=False))
raise SystemExit(0 if output["passed"] else 1)
