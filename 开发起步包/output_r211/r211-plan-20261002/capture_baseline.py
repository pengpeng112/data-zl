"""Capture drafting baseline; never execute application or database operations."""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
target = RUN / "baseline.json"
if target.exists():
    raise SystemExit("Existing baseline must not be overwritten.")
editable = ["INDEX.md", "开发起步包/README.md", "开发起步包/55_系统未完成事项统一执行计划.md"]
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
before = {}
for relative in editable:
    source = REPO / relative
    before[relative] = sha(source)
    backup = RUN / "backups" / relative
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, backup)
raw = subprocess.check_output(["git", "status", "--porcelain", "-z", "--untracked-files=no"], cwd=REPO)
frozen = {}
for item in raw.split(b"\0"):
    if not item:
        continue
    relative = item.decode("utf-8")[3:]
    path = REPO / relative
    if relative not in editable:
        frozen[relative] = sha(path) if path.is_file() else None
domain = (REPO / "tools/dev_env.sh").read_text(encoding="utf-8").split("OTHER_DOMAIN_FILES=(", 1)[1].split(")", 1)[0]
for relative in re.findall(r'"([^"\n]+)"', domain):
    frozen[relative] = sha(REPO / relative)
target.write_text(json.dumps({"stage": "PLAN_ONLY", "editable": before, "frozen": frozen}, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"backups": len(before), "frozen": len(frozen)}))
