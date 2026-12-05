"""Adjust this new batch's directory spelling before publishing final references."""
import hashlib
import json
from pathlib import Path

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
KB = REPO / "开发起步包"
old = "plan_history_20261002_b2"
new = "plan_history_20261002-b2"
manifest_file = RUN / "archive_manifest.json"
manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
for item in manifest:
    source = REPO / item["old_path"]
    content = source.read_text(encoding="utf-8").replace(old, new).rstrip() + "\n"
    source.write_text(content, encoding="utf-8")
    item["new_path"] = item["new_path"].replace(old, new)
    item["redirect_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
for source in (KB / "README.md", KB / "_archive/README.md", RUN / "apply_plan_batch.py"):
    source.write_text(source.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print("Three redirect paths and migration records updated; original archive bytes unchanged.")
