"""Capture task-local hashes without exposing source content or credentials."""
import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
baseline = RUN / "baseline.json"
if baseline.exists():
    raise SystemExit("Existing baseline retained; choose a new run rather than overwrite.")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


editable = ["INDEX.md", "开发起步包/README.md", "开发起步包/55_系统未完成事项统一执行计划.md",
            "开发起步包/204_启动入口与文档分层整理及持续维护执行计划.md", "开发起步包/_archive/README.md"]
for number in (177, 178, 179, 180, 183, 185, 201, 202):
    candidates = [p for p in (REPO / "开发起步包").glob(f"{number}_*.md")
                  if "执行报告" not in p.name]
    editable.extend(p.relative_to(REPO).as_posix() for p in candidates)
hashes = {}
for relative in editable:
    source = REPO / relative
    hashes[relative] = sha(source)
    dest = RUN / "backups" / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)

raw = subprocess.check_output(["git", "status", "--porcelain", "-z", "--untracked-files=no"], cwd=REPO)
dirty = [item.decode("utf-8")[3:] for item in raw.split(b"\0") if item]
frozen = {}
for relative in dirty:
    path = REPO / relative
    if relative.replace("\\", "/") not in hashes:
        frozen[relative] = sha(path) if path.is_file() else None
domain = (REPO / "tools/dev_env.sh").read_text(encoding="utf-8")
block = domain.split("OTHER_DOMAIN_FILES=(", 1)[1].split(")", 1)[0]
for relative in re.findall(r'"([^"\n]+)"', block):
    frozen[relative] = sha(REPO / relative)

result = {"run_id": "r204-20261002-b2", "at": datetime.now(timezone.utc).isoformat(),
          "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(),
          "editable": hashes, "frozen_existing_dirty_and_protected": frozen,
          "note": "Hashes capture local files, not just committed HEAD; no business execution."}
baseline.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"backed_up": len(hashes), "frozen": len(frozen)}))
