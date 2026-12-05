"""Verify drafting artifacts and frozen workspace without testing the product."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
PKG = REPO / "开发起步包"
NAMES = ["211_系统需求任务偏离核查与架构完善改进执行计划.md",
         "212_整改后前后端全栈与判断准确性详细测试执行计划.md"]
checks = []
def check(name, ok, detail=None):
    checks.append({"check": name, "passed": bool(ok), "detail": detail})
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def run_tool(*args):
    result = subprocess.run(args, cwd=REPO, capture_output=True, text=True, encoding="utf-8")
    return result.returncode, result.stdout

baseline = json.loads((RUN / "baseline.json").read_text(encoding="utf-8"))
changed = []
for relative, before in baseline["frozen"].items():
    path = REPO / relative
    after = sha(path) if path.is_file() else None
    if before != after:
        changed.append(relative)
check("frozen_existing_dirty_and_protected", not changed, {"count": len(baseline["frozen"]), "changed": changed})
readme = (PKG / "README.md").read_text(encoding="utf-8")
router = (REPO / "INDEX.md").read_text(encoding="utf-8")
pending = (PKG / "55_系统未完成事项统一执行计划.md").read_text(encoding="utf-8")
texts = []
for name in NAMES:
    path = PKG / name
    text = path.read_text(encoding="utf-8")
    texts.append(text)
    check(f"{name}:category", text.startswith("> 类别：当前模块计划\n"))
    check(f"{name}:registered", name in readme and name in router)
    check(f"{name}:prompt", "可直接复制给" in text and "```text\n你是" in text)
    check(f"{name}:not_claimed_executed", "计划已编制" in text and "尚未" in text)
    check(f"{name}:fences_balanced", len(re.findall(r"^```", text, re.M)) % 2 == 0)
    missing = []
    body = re.sub(r"```[^\n]*\n.*?^```\s*$", "", text, flags=re.M | re.S)
    for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", body):
        if target.startswith(("https://", "http://", "#")):
            continue
        relative = target.split("#", 1)[0]
        if not (path.parent / relative).is_file():
            missing.append(target)
    check(f"{name}:explicit_local_links", not missing, missing)
check("55_plan_only_and_current_router", "211 核查整改 / 212独立测试" in pending and "尚未按新合同执行" in pending)
check("211_latest_requirement_scope_rule", all(term in texts[0] for term in ["最新明确要求", "mtime", "WAITING_INPUT", "supersedes", "candidate_manifest", "原始用户消息"]))
check("212_oracle_not_implementation", all(term in texts[1] for term in ["不调用被测函数", "TP/FP/TN/FN", "FNR", "未知不能自动放行", "分母0", "普通Chrome/Edge"]))
for prefix, count in [("F", 18), ("B", 20), ("D", 14), ("A", 16), ("O", 12)]:
    actual = {int(n) for n in re.findall(rf"^\| {prefix}(\d{{2}}) ", texts[1], re.M)}
    check(f"212_{prefix}_case_groups", actual == set(range(1, count + 1)), {"actual": len(actual), "expected": count})
check("eight_required_journeys", all(f"J{n:02}" in texts[1] for n in range(1, 9)))
check("environment_safety_and_no_unconditional_integration", all(all(term in text for term in ["APP_TEST_DB_URL", "TRUNCATE", "隔离", "生产", "WAITING_INPUT"]) for text in texts))
python = str(REPO / "backend/.venv/Scripts/python.exe")
rc, stdout = run_tool(python, "tools/check_doc_index.py", "--check", "--json")
report = json.loads(stdout)
check("doc_index", rc == 0 and report["stats"]["findings"]["error"] == 0 and report["stats"]["findings"]["warn"] == 0, report["stats"])
rc, stdout = run_tool("git", "diff", "--check", "--", *baseline["editable"])
check("task_scope_git_diff_whitespace", rc == 0, stdout.strip())
all_rc, all_stdout = run_tool("git", "diff", "--check")
result = {"stage": "PLAN_ONLY", "product_tests_executed": False, "checks": checks,
          "passed": sum(x["passed"] for x in checks), "total": len(checks),
          "unrelated_workspace_whitespace": {"exit_code": all_rc, "detail": all_stdout.strip(), "action": "Reported only; frozen other-agent file unchanged."},
          "documents": [{"file": name, "bytes": (PKG / name).stat().st_size, "sha256": sha(PKG / name)} for name in NAMES]}
(RUN / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"passed": result["passed"], "total": result["total"], "failed": [x for x in checks if not x["passed"]]}, ensure_ascii=False, indent=2))
raise SystemExit(0 if all(x["passed"] for x in checks) else 1)
