# PKG-DAY4-PRO 工具：冻结本包编辑范围起始 SHA256（只读快照，不修改业务文件）
import hashlib
import json
from pathlib import Path

repo = Path(__file__).resolve().parents[4]

targets = [
    "backend/app/api/v1/datasets.py",
    "backend/app/api/v1/value_domains.py",
    "backend/app/api/v1/relation_reviews.py",
    "backend/tests/conftest.py",
    "frontend/src/api/asset.ts",
    "frontend/src/api/quality.ts",
    "frontend/src/api/recipes.ts",
    "frontend/src/router/modules/",
    "frontend/src/views/asset/",
]

out = {}
for t in targets:
    p = repo / t
    if p.is_file():
        out[t] = hashlib.sha256(p.read_bytes()).hexdigest()
    elif p.is_dir():
        for f in sorted(p.rglob("*")):
            rel = f.relative_to(repo).as_posix()
            if f.is_file() and "__pycache__" not in rel:
                out[rel] = hashlib.sha256(f.read_bytes()).hexdigest()

dest = repo / "开发起步包/output_r215/day4_governance_workbench_pro/baseline/pre_edit_files_sha256.json"
dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("baseline files:", len(out))
