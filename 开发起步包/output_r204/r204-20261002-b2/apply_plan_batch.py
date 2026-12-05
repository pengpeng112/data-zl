"""Apply three explicitly reviewed historical-document moves with stable redirects."""
import csv
import hashlib
import json
import re
import shutil
from pathlib import Path

RUN = Path(__file__).resolve().parent
REPO = RUN.parents[2]
KB = REPO / "开发起步包"
ARCHIVE = KB / "_archive/plan_history_20261002-b2"
BASELINE = json.loads((RUN / "baseline.json").read_text(encoding="utf-8"))
INVENTORY = json.loads((RUN / "references/reference_inventory.json").read_text(encoding="utf-8"))
MANIFEST_PATH = RUN / "archive_manifest.json"
if MANIFEST_PATH.exists():
    raise SystemExit("Batch already applied; do not overwrite the migration record.")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def headings(text):
    result, in_fence = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if not in_fence and re.match(r"^#{1,6} ", line):
            result.append(line)
    return result


def anchor(heading):
    text = re.sub(r"^#+ ", "", heading).strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    return text.replace(" ", "-")


def plan(number):
    return next(p for p in KB.glob(f"{number}_*.md") if "执行报告" not in p.name)


records = [
    {"number": 177, "role": "历史代码批与等待域证据", "replacement": "178→180→203/208；当前55",
     "retained": "G1/G3/G13完成史由180/185支撑；治理/质量/指标和外部事项转203/55；旧未映射项列待核实，不恢复旧授权"},
    {"number": 178, "role": "历史改进代码批", "replacement": "180发布史；203/208当前收口；55",
     "retained": "C6/C7/L1改进已有报告；等待域沿177继承，不因历史代码批完成而清零"},
    {"number": 179, "role": "历史发布预案跳转", "replacement": "180执行版及报告；当前55/203；发布流程ops-runbook",
     "retained": "旧G2/D2/push权限仅作当时记录；不授权当前外部动作"},
    {"number": 180, "role": "历史发布/提交及分段批准证据", "replacement": "185报告§11补后续观察/push；199/203当前夜跑；55",
     "retained": "A/B/C/E完成史保留；D1阶段结果与185后续观察分开，不将旧快照当当前运行状态"},
    {"number": 183, "role": "历史自动化开发任务跳转", "replacement": "185执行报告§2/§4/§10/§11；工具和技能实体；204当前维护",
     "retained": "S1-S5后续交付与接线有证据；S6仅盘点/建议，未证明Codex全局技能迁移，不按已完成开发恢复"},
    {"number": 185, "role": "历史工具交付与观察证据", "replacement": "现行工具/技能；204文档维护；55当前事项",
     "retained": "N1③/S4/push已有后续记录；docare根治三选和Codex S6仅历史线索待核实"},
    {"number": 201, "role": "保留的历史决策原则", "replacement": "55→208编排→203专项及193/195/196/198/210",
     "retained": "H01-H11/BC原则供溯源；具体对象/输入/门禁不因历史原则授权而补齐；§12原始记录不续写"},
    {"number": 202, "role": "历史独立复核和D2报告跳转", "replacement": "203 L1/L2/L3/L5完成史；208/55当前编排；200/195原验收证据",
     "retained": "保留34+2 PARTIAL→v2 36/36演进；189缺证/第二夜等待被后续证据纠偏，人工自然键去重仍未关闭"},
    {"number": 203, "role": "保留的专项细则与历史授权证据", "replacement": "当前编排从55→208；203保留专题细则，不再作为总编排",
     "retained": "L4治理、189/191、角色/196、193 B18、质量/指标、外部和运维技术债继续按55与新证据判断"},
]
archive_numbers = {179, 183, 202}
for record in records:
    source = plan(record["number"])
    relative = source.relative_to(REPO).as_posix()
    record["path"] = relative
    record["source_sha256"] = sha(source)
    if record["number"] in archive_numbers and record["source_sha256"] != BASELINE["editable"][relative]:
        raise SystemExit("Reviewed source changed; stop before moving: " + relative)

# Write navigation evidence before any move; this is not a second business status table.
(RUN / "supersedes.json").write_text(json.dumps({"scope": "nine reviewed plan roles, not business task status",
    "authority": "开发起步包/README.md and 55", "plans": records}, ensure_ascii=False, indent=2), encoding="utf-8")
with (RUN / "supersedes.csv").open("w", encoding="utf-8-sig", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=["number", "path", "role", "replacement", "retained", "source_sha256"])
    writer.writeheader()
    writer.writerows(records)

manifest = []
for record in records:
    if record["number"] not in archive_numbers:
        continue
    source = REPO / record["path"]
    destination = ARCHIVE / source.name
    if not destination.resolve().is_relative_to((KB / "_archive").resolve()) or not source.resolve().is_relative_to(KB.resolve()):
        raise SystemExit("Move path outside reviewed workspace.")
    if destination.exists():
        raise SystemExit("Archive target exists; do not overwrite: " + destination.name)
    text = source.read_text(encoding="utf-8")
    old_headings = headings(text)
    history_link = "_archive/plan_history_20261002-b2/" + source.name
    title = next((line for line in old_headings if line.startswith("# ")), f"# {record['number']} 历史入口")
    stub = f"> 类别：历史归档（原路径跳转）\n\n{title}\n\n"
    stub += "> 2026-10-02整理：原文是历史阶段计划/证据，已归档；本页保留路径及原章节锚点。\n\n"
    stub += f"[历史原文]({history_link}) · [当前未完成入口](55_系统未完成事项统一执行计划.md)\n\n"
    stub += f"替代关系：{record['replacement']}。\n\n保留事项：{record['retained']}。\n\n"
    stub += "历史授权、旧代码指纹、当时的待办与测试数字均按原时点解释；新任务先核55及本次授权。原文相对路径按原开发起步包目录解释。\n\n"
    stub += "原字节哈希及引用、回退见 [本批归档记录](output_r204/r204-20261002-b2/archive_manifest.json)。\n\n"
    used = {}
    preserved = []
    for heading in old_headings:
        slug = anchor(heading)
        index = used.get(slug, 0)
        used[slug] = index + 1
        if index:
            slug += f"-{index}"
        preserved.append(slug)
        if heading.startswith("# "):
            continue
        stub += heading + f"\n\n[查看该节历史原文]({history_link}#{slug})\n\n"
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(destination))
    try:
        if sha(destination) != record["source_sha256"]:
            raise RuntimeError("Archive hash changed")
        source.write_text(stub.rstrip() + "\n", encoding="utf-8")
    except Exception:
        if not source.exists():
            shutil.move(str(destination), str(source))
        raise
    manifest.append({"old_path": record["path"], "new_path": destination.relative_to(REPO).as_posix(),
                     "sha256": record["source_sha256"], "redirect_sha256": sha(source),
                     "owner": f"历史{record['number']}计划家族", "reason": record["role"],
                     "replacement": record["replacement"], "retained": record["retained"],
                     "references": [ref for ref in INVENTORY["references"] if ref["target"] == record["path"]],
                     "preserved_heading_anchors": preserved,
                     "rollback": "比对跳转页哈希且确认无并发编辑后，将归档原文移回原路径；仅撤销本批目录登记，保留其他改动"})
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

# Candidate inventory remains conservative even for a zero literal count.
decisions = {record["path"]: record for record in records}
with (RUN / "relocation_candidates.csv").open("w", encoding="utf-8-sig", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=["path", "family", "kind", "literal_references", "decision", "replacement", "generator_review"])
    writer.writeheader()
    for target in INVENTORY["targets"]:
        selected = decisions.get(target["path"])
        decision = ("ARCHIVE_WITH_STABLE_REDIRECT" if selected and selected["number"] in archive_numbers
                    else "RETAIN_REVIEWED" if selected else "RETAIN_UNREVIEWED")
        writer.writerow({"path": target["path"], "family": target["family"], "kind": target["kind"],
                         "literal_references": target["literal_reference_count"], "decision": decision,
                         "replacement": selected["replacement"] if selected else "README/55",
                         "generator_review": "no literal code/config consumer in inspected scope; dynamic/private consumers unverified" if selected else "not assessed; do not move"})
print(json.dumps({"plan_roles_reviewed": len(records), "archived": len(manifest), "targets_inventoried": len(INVENTORY["targets"])}))
