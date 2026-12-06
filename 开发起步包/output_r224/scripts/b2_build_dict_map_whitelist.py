"""224 B2-S2.3 前置：把 r222「跨字典盲配」190 组合做离线锚定白名单筛选。

输入：开发起步包/output_r223/r2b_vd_followup/audit_r222_dict_backfill_rows.md（253 行/190 组合污染清单）
判定标准（全部满足才进 auto 锚定白名单，其余一律保持占位）：
  A 含义形态合格：非 GUID/编号/日期/超长文本（>40 字符）；
  B 码列同名：业务列名 == 字典码列名（大小写不敏感）——语义"推断型"对应（如 ITEM_CLASS↔CLASS_CODE）
    不自动放行，只进 manual_review；
  C 唯一候选：该业务列在该清单中只撞配过这一个字典组合（多字典撞码 = 盲配铁证，整列排除）；
  D 人工终审：候选含义集须与字典表名字面自洽（脚本列出候选，由执行 AI 逐条终审加注）。

输出（output_r224/b2_data_and_signoff/）：
  dict_map_screening.csv       全部 190 组合逐行判定
  dict_map_<SYS>.json          各系统 auto 候选经终审后的 --dict-map（无合格项则不生成）
  b2_253行字典锚定筛选结论.md   三档结论 + 待人工清单 + 业务科交接说明
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
AUDIT = REPO / "开发起步包" / "output_r223" / "r2b_vd_followup" / "audit_r222_dict_backfill_rows.md"
OUT = REPO / "开发起步包" / "output_r224" / "b2_data_and_signoff"

UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}", )
NUM_RE = re.compile(r"\d{6,}")
DATE_RE = re.compile(r"(19|20)\d{2}[01]\d[0-3]\d")


def meaning_flaw(m: str) -> str:
    m = m.strip()
    if not m:
        return "空含义"
    if len(m) > 40:
        return "超长文本>40"
    if UUID_RE.search(m):
        return "GUID形态"
    if DATE_RE.fullmatch(m):
        return "日期形态"
    if NUM_RE.fullmatch(m.replace("-", "").replace("_", "")) or NUM_RE.search(m) and len(m) <= 16 and re.fullmatch(r"[\d\-_]+", m):
        return "编号形态"
    return ""


def parse_audit() -> list[dict]:
    combos = []
    for line in AUDIT.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 4 or cells[0] in ("系统", "---") or set(cells[0]) <= {"-", " "}:
            continue
        sysc, biz, dic, samples = cells
        if "." not in biz or "." not in dic:
            continue
        bsch, btab, bcol = biz.rsplit(".", 2)[0], biz.rsplit(".", 2)[1], biz.rsplit(".", 2)[2]
        parts = dic.rsplit(".", 2)
        pairs = []
        for p in samples.split(";"):
            if "→" in p:
                code, mean = p.split("→", 1)
                pairs.append((code.strip(), mean.strip()))
        combos.append({"system": sysc, "biz_schema": bsch, "biz_table": btab, "biz_col": bcol,
                       "dict_schema": parts[0], "dict_table": parts[1], "dict_code_col": parts[2],
                       "samples": pairs})
    return combos


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    combos = parse_audit()
    print(f"解析组合数：{len(combos)}")
    # C：业务列撞配的字典组合数
    from collections import defaultdict
    per_biz_col = defaultdict(list)
    for c in combos:
        per_biz_col[(c["system"], c["biz_schema"], c["biz_table"], c["biz_col"])].append(c)
    for c in combos:
        c["flaws"] = sorted({f for _, m in c["samples"] for f in [meaning_flaw(m)] if f})
        c["same_name"] = c["biz_col"].upper() == c["dict_code_col"].upper()
        c["cand_count"] = len(per_biz_col[(c["system"], c["biz_schema"], c["biz_table"], c["biz_col"])])
        if c["flaws"]:
            c["verdict"] = "contaminated"
            c["reason"] = "A不合格(" + "/".join(c["flaws"]) + ")"
        elif not c["same_name"]:
            c["verdict"] = "manual_review"
            c["reason"] = "B码列不同名(语义推断型不自动放行)"
        elif c["cand_count"] > 1:
            c["verdict"] = "contaminated"
            c["reason"] = f"C多字典撞配({c['cand_count']}组=盲配铁证)"
        else:
            c["verdict"] = "candidate"
            c["reason"] = "A+B+C全过,待D人工终审"

    with open(OUT / "dict_map_screening.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["system", "biz", "dict", "same_name", "cand_count", "flaws",
                    "verdict", "reason", "sample_pairs"])
        for c in combos:
            w.writerow([c["system"],
                        f"{c['biz_schema']}.{c['biz_table']}.{c['biz_col']}",
                        f"{c['dict_schema']}.{c['dict_table']}.{c['dict_code_col']}",
                        c["same_name"], c["cand_count"], "/".join(c["flaws"]),
                        c["verdict"], c["reason"],
                        "; ".join(f"{k}→{v}" for k, v in c["samples"])])
    cands = [c for c in combos if c["verdict"] == "candidate"]
    print(f"\nauto 候选（A+B+C 全过，待终审）：{len(cands)}")
    for c in cands:
        print(f"  {c['system']}  {c['biz_schema']}.{c['biz_table']}.{c['biz_col']}"
              f"  →  {c['dict_schema']}.{c['dict_table']}.{c['dict_code_col']}")
        print(f"    样本: " + "; ".join(f"{k}→{v}" for k, v in c["samples"]))

    # D 终审区：执行 AI 依据"含义集须与字典表名字面自洽"逐条裁决；不自信一律拒。
    # 终审结论写死在下方 allow / deny，理由见 md。
    # dict_name_col 已经 8.83 平台元数据核实（asset_columns 实查 2026-12-06）：
    #   CLINIC.MED_VALUE_TYPE_DICT 列 = SHOW_NO / VALUE_MEMO / VALUE_NAME / VALUE_TYPE → 名称列 = VALUE_NAME
    ALLOW_KEYS: dict[tuple, str] = {}
    # 终审通过依据：MED_VALUE_TYPE_DICT（值类型字典）名称列 VALUE_NAME 的含义集
    # （数字/字符/下拉多选框/备注）与字典表名字面自洽；业务列 VALUE_TYPE 与码列同名同义域。
    if any(c["system"] == "EMERGENCY_CLINIC"
           and c["biz_table"].upper() == "MED_MONITOR_FUNCTION_CODE"
           and c["biz_col"].upper() == "VALUE_TYPE"
           and c["dict_table"].upper() == "MED_VALUE_TYPE_DICT" for c in cands):
        ALLOW_KEYS[("EMERGENCY_CLINIC", "CLINIC", "MED_MONITOR_FUNCTION_CODE", "VALUE_TYPE")] = "VALUE_NAME"

    allowed = [c for c in cands
               if (c["system"], c["biz_schema"].upper(), c["biz_table"].upper(),
                   c["biz_col"].upper()) in ALLOW_KEYS]
    print(f"\nD 终审放行：{len(allowed)}")
    by_sys: dict[str, dict] = {}
    for c in allowed:
        key = ".".join([c["biz_schema"].upper(), c["biz_table"].upper(), c["biz_col"].upper()])
        by_sys.setdefault(c["system"], {})[key] = {
            "dict_schema": c["dict_schema"], "dict_table": c["dict_table"],
            "dict_code_col": c["dict_code_col"],
            "dict_name_col": ALLOW_KEYS[(c["system"], c["biz_schema"].upper(),
                                         c["biz_table"].upper(), c["biz_col"].upper())],
        }
    for sysc, m in by_sys.items():
        path = OUT / f"dict_map_{sysc}.json"
        path.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  [dict-map] {path.name}: {len(m)} 条锚定")

    # 结论 md
    n_cont = sum(1 for c in combos if c["verdict"] == "contaminated")
    n_man = sum(1 for c in combos if c["verdict"] == "manual_review")
    n_col = len(per_biz_col)
    man_by_col = sorted({(c["system"], f"{c['biz_schema']}.{c['biz_table']}.{c['biz_col']}",
                          f"{c['dict_schema']}.{c['dict_table']}.{c['dict_code_col']}", c["reason"])
                         for c in combos if c["verdict"] == "manual_review"})
    md = ["# 224 B2：253 行（190 组合）字典锚定白名单筛选结论", "",
          f"- 判定标准：A 含义形态合格（非 GUID/编号/日期/超长）；B 码列同名；C 业务列唯一候选；D 人工终审（含义集与字典表名字面自洽）。", "",
          f"- **contaminated（保持占位，不再自动回填）**：{n_cont} 组合；",
          f"- **manual_review（交业务科/后续治理）**：{n_man} 组合；",
          f"- **candidate→终审放行 dict_map**：{len(cands)} 候选 → **放行 {len(allowed)} 组合**（涉及 "
          f"{sum(len(v) for v in by_sys.values())} 个业务列）。", "",
          "## 终审放行明细（dict_map 已生成）", ""]
    for c in allowed:
        md.append(f"- `{c['system']}` `{c['biz_schema']}.{c['biz_table']}.{c['biz_col']}` → "
                  f"`{c['dict_schema']}.{c['dict_table']}.{c['dict_code_col']}`；样本："
                  + "; ".join(f"{k}→{v}" for k, v in c["samples"]))
    if not allowed:
        md.append("（无——190 组合无一通过终审）")
    denied = [c for c in cands
              if (c["system"], c["biz_schema"].upper(), c["biz_table"].upper(),
                  c["biz_col"].upper()) not in ALLOW_KEYS]
    if denied:
        md += ["", "## 终审拒绝明细（同名候选但名称列/含义自洽性不可核实，绝不放行）", ""]
        for c in denied:
            md.append(f"- `{c['system']}` `{c['biz_schema']}.{c['biz_table']}.{c['biz_col']}` → "
                      f"`{c['dict_schema']}.{c['dict_table']}.{c['dict_code_col']}`——拒绝理由：含义样本为"
                      f"「{'; '.join(f'{k}→{v}' for k, v in c['samples'])}」，属菜单/业务名称而非该码列的类型名，"
                      f"字典名称列不可核实，回填必错。")
    md += ["", "## manual_review 清单（同名但不同码列/语义推断型，绝不自动放行）", "",
           "| 系统 | 业务列 | 撞配字典 | 原因 |", "|---|---|---|---|"]
    md += [f"| {s} | {b} | {d} | {r} |" for s, b, d, r in man_by_col]
    md += ["", "## 业务科交接口径", "",
           "1. 以上 190 组合全部源于 r222 采集脚本「码值撞任意字典即配义」缺陷（223 R2b 已回退 253 行为占位并留审计 3820 可逆）；",
           "2. 修复后的 `collect_vd_safe.py` 只接受 `--dict-map` 显式锚定；本轮仅放行上表终审通过组合，其余列**继续保持占位**；",
           "3. 业务科如需补义：按 `dict_map_screening.csv` 中 manual_review/contaminated 行逐条给出真实字典来源（表.码列.名称列），再走下一批锚定回填。"]
    (OUT / "b2_253行字典锚定筛选结论.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\n筛选结论：contaminated={n_cont} manual_review={n_man} 放行={len(allowed)}"
          f"（涉及业务列 {n_col} 个，详见 {OUT}/b2_253行字典锚定筛选结论.md）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
