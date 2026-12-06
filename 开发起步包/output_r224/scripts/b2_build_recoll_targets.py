"""224 B2-S2.3：从 audit 清单解析 4 系统待重采业务列（253 行对应的唯一列），生成重采目标清单。

输出：output_r224/b2_data_and_signoff/b2_recoll_targets.json
      {"<SYS>": [{"schema_name","table_name","column_name"}, ...]}
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
AUDIT = REPO / "开发起步包" / "output_r223" / "r2b_vd_followup" / "audit_r222_dict_backfill_rows.md"
OUT = REPO / "开发起步包" / "output_r224" / "b2_data_and_signoff"


def main() -> int:
    targets: dict[str, list] = defaultdict(list)
    seen: set[tuple] = set()
    for line in AUDIT.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 4 or cells[0] in ("系统", "---") or set(cells[0]) <= {"-", " "}:
            continue
        sysc, biz = cells[0], cells[1]
        if "." not in biz:
            continue
        bsch, btab, bcol = biz.rsplit(".", 2)
        key = (sysc, bsch.upper(), btab.upper(), bcol.upper())
        if key in seen:
            continue
        seen.add(key)
        targets[sysc].append({"schema_name": bsch, "table_name": btab, "column_name": bcol})
    out_path = OUT / "b2_recoll_targets.json"
    out_path.write_text(json.dumps(targets, ensure_ascii=False, indent=1), encoding="utf-8")
    for sysc, cols in targets.items():
        print(f"{sysc}: {len(cols)} 列")
    print(f"合计 {sum(len(v) for v in targets.values())} 列 → {out_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
