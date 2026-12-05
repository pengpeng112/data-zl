"""Move reviewed historical plan listings out of current-entry groups only."""
import hashlib
import json
import re
from pathlib import Path

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
KB = REPO / "开发起步包"
catalog = KB / "README.md"
baseline = json.loads((RUN / "baseline.json").read_text(encoding="utf-8"))
if hashlib.sha256(catalog.read_bytes()).hexdigest() != baseline["editable"]["开发起步包/README.md"]:
    raise SystemExit("Catalog changed since baseline; rebase the specific entries before applying.")
mapping = json.loads((RUN / "supersedes.json").read_text(encoding="utf-8"))["plans"]
historical = {177, 178, 179, 180, 183, 185, 201, 202}
pattern = re.compile(r"(?<!\d)(" + "|".join(str(n) for n in sorted(historical)) + r")_")
lines, section, removed = [], "", 0
for line in catalog.read_text(encoding="utf-8").splitlines():
    if line.startswith("## "):
        section = line[3:]
    if section in {"当前入口", "当前模块计划"} and line.startswith("|") and pattern.search(line):
        removed += 1
        continue
    lines.append(line)
text = "\n".join(lines) + "\n"
rows = ["## 历史阶段计划与替代关系（保留入口）", "",
        "本组只说明文档角色和后继入口，不复制业务任务状态。179/183/202原文归档但原路径与章节锚点保留；其余文档和配套证据保持原位。当前待办始终从55进入。", "",
        "| 文件与配套 | 角色 | 替代与保留依据 |", "|---|---|---|"]
for item in mapping:
    if item["number"] not in historical:
        continue
    names = [Path(item["path"]).name]
    names.extend(p.name for p in sorted(KB.glob(f"{item['number']}_*"))
                 if p.is_file() and ("执行报告" in p.name or p.name.endswith("结果.json")))
    rows.append("| " + " + ".join(f"`{name}`" for name in names) + " | " + item["role"] + " | "
                + item["replacement"] + "；" + item["retained"] + " |")
rows.append("")
text = text.replace("## 代码与部署文档", "\n".join(rows) + "\n## 代码与部署文档", 1)
text = text.replace("| 历史归档 | _archive/ |", "| 历史阶段计划/历史决策原则 | 本组历史入口及原专项 | 不恢复旧提示词，先读后继入口与当前55 |\n| 历史归档 | _archive/ |", 1)
text = text.replace("| `203_系统真实剩余工作与长周期连续执行计划.md` | 持续执行；当前状态见55与output_r203 |",
                    "| `203_系统真实剩余工作与长周期连续执行计划.md` | 专项细则与历史证据；当前编排55→208 |", 1)
text = text.replace("## 目录更新记录\n", "## 目录更新记录\n\n- 2026-10-02 | 204第二批旧计划替代与引用盘点 | 核对177/178/179/180/183/185/201/202/203九份计划角色；历史条目退出当前入口，归入本目录历史阶段计划组；修正177/178/180/185/201顶部时效，179/183/202原文归档并保留原路径及全部原章节锚点。新增只读引用扫描工具，275对象的盘点及覆盖边界、候选、三份归档哈希/回退、遗留线索待核实见output_r204/r204-20261002-b2/；机器资产/JSON/output目录不迁移。\n", 1)
text = text.replace("2026-10-02：一份已完成根级检查提示词", "2026-10-02第二批：179/183/202原文迁入 `_archive/plan_history_20261002_b2/`，原路径与章节锚点保留；哈希与引用、替代/回退见 `output_r204/r204-20261002-b2/archive_manifest.json`。\n\n2026-10-02：一份已完成根级检查提示词", 1)
catalog.write_text(text, encoding="utf-8")
print(json.dumps({"historical_listings_removed_from_current_groups": removed, "historical_plan_families_registered": len(historical)}))
