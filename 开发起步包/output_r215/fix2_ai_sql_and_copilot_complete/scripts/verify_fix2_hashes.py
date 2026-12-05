"""FIX2 完工哈希核验：13 保护文件对照 day3 基线 + 本包改动文件终态 SHA256 清单。

用法（仓库根目录）：
    backend/.venv/Scripts/python.exe 开发起步包/output_r215/fix2_ai_sql_and_copilot_complete/scripts/verify_fix2_hashes.py
产出：
    - stdout 摘要（保护文件 13/13 是否一致、改动文件清单条数）
    - SHA256清单_after.json（本包改动/新增文件终态哈希）
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT_DIR = Path(__file__).resolve().parents[1]
PROTECTED_BASELINE = ROOT / "开发起步包/output_r215/day3_ai_copilot_pro/baseline/protected_files_sha256.json"

CHANGED_FILES = [
    # 后端
    "backend/app/services/ai_asset_copilot.py",
    "backend/app/services/ai_tool_dispatcher.py",
    "backend/app/api/v1/ai.py",
    "backend/tests/test_fix2_copilot_and_dispatcher.py",
    # 前端
    "frontend/src/api/asset.ts",
    "frontend/src/views/asset/ai-sql/index.vue",
    "frontend/src/views/asset/ai-sql/components/ReAiCopilotInline.vue",
    "frontend/src/views/asset/ai-sql/components/SqlContextInspector.vue",
    "frontend/src/views/asset/tables/index.vue",
    "frontend/src/views/asset/table-detail/index.vue",
    "frontend/src/views/asset/graph/index.vue",
    "frontend/tests/fix2AiSqlAndCopilot.test.ts",
    # 文档/基线
    "开发起步包/README.md",
    "开发起步包/output_r215/openapi_baseline.json",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    baseline = json.loads(PROTECTED_BASELINE.read_text(encoding="utf-8"))
    same, drift = 0, []
    for rel, expected in baseline.items():
        p = ROOT / rel
        actual = sha256(p) if p.exists() else "<missing>"
        if actual == expected:
            same += 1
        else:
            drift.append({"file": rel, "expected": expected, "actual": actual})
    print(f"[protected] {same}/{len(baseline)} 一致；漂移 {len(drift)} 项")
    for item in drift:
        print(f"  DRIFT {item['file']}")

    after = {}
    for rel in CHANGED_FILES:
        p = ROOT / rel
        after[rel] = sha256(p) if p.exists() else "<missing>"
    out = OUT_DIR / "SHA256清单_after.json"
    out.write_text(
        json.dumps({"protected_files": f"{same}/{len(baseline)}", "changed_files": after}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(f"[changed] {len(after)} 项写入 {out.name}")
    return 0 if not drift else 1


if __name__ == "__main__":
    raise SystemExit(main())
