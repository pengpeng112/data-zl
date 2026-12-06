"""224 B2-S2.3：容器内组装 4 系统 B2 重采 candidates（只读平台元数据，零源库访问）。

输入：/tmp/r224/in/b2_recoll_targets.json（135 业务列）
输出：/tmp/r224/in/candidates_<SYS>.json（collect_vd_safe.py 输入格式，全部 is_dict_table=false）
tier 规则与 r222 select_vd_candidates 一致：行数>=500万排除(C)；<20万 A；其余/未知 B。
"""
import json
import re
from pathlib import Path

from sqlalchemy import text

from app.core.db import SessionLocal

IN = Path("/tmp/r224/in")
BLACKLIST = {
    ("MOBILE_NURSING", "LUNA_MCS_SDSEY"): {"MCS_DOC_FORM_RECORDS", "MCS_ASSESS_FORM_RECORD",
                                           "MCS_ORDER_SCHEDULE_PROCESS", "MCS_ORDER_SCHEDULE",
                                           "MCS_PATROL_INFO", "MCS_DOC_FORM_OPERATION_LOG"},
    ("DOCARE", "MEDSURGERY"): {"MED_CUSTOM_DATA"},
    ("PATHOLOGY", "PITAYA.DBO"): {"LOG"},
    ("PATHOLOGY", "QPIS.DBO"): {"LOG"},
    ("PAPERLESS_CDMS", "CDMS"): {"T_MSS_SCANRECORD", "T_MSS_COLLECTLOG"},
}


def parse_rows(v):
    if v is None:
        return None
    m = re.search(r"\d+", str(v).replace(",", ""))
    return int(m.group()) if m else None


def main() -> int:
    targets = json.load(open(IN / "b2_recoll_targets.json", encoding="utf-8"))
    db = SessionLocal()
    report = {}
    for sysc, cols in targets.items():
        out, skipped = [], []
        for c in cols:
            sch_u, tab_u = c["schema_name"].upper(), c["table_name"].upper()
            bl_hit = any(s == sysc and tab_u in tabs for (s, _sc), tabs in BLACKLIST.items())
            if bl_hit:
                skipped.append({**c, "reason": "blacklist"})
                continue
            col = db.execute(text("""
                SELECT data_type FROM asset.asset_columns
                WHERE system_code=:s AND schema_name=:sc AND table_name=:tb AND column_name=:cn"""),
                {"s": sysc, "sc": c["schema_name"], "tb": c["table_name"],
                 "cn": c["column_name"]}).mappings().first()
            tab = db.execute(text("""
                SELECT row_count_stats FROM asset.asset_tables
                WHERE system_code=:s AND schema_name=:sc AND table_name=:tb"""),
                {"s": sysc, "sc": c["schema_name"], "tb": c["table_name"]}).mappings().first()
            rows = parse_rows(tab["row_count_stats"]) if tab else None
            if rows is not None and rows >= 5_000_000:
                skipped.append({**c, "reason": f"tier_c_rows={rows}"})
                continue
            out.append({"schema_name": c["schema_name"], "table_name": c["table_name"],
                        "column_name": c["column_name"],
                        "data_type": (col["data_type"] if col else "") or "",
                        "tier": "A" if (rows is not None and rows < 200_000) else "B",
                        "row_count": rows, "is_dict_table": False})
        (IN / f"candidates_{sysc}.json").write_text(
            json.dumps({"system_code": sysc, "candidates": out}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        report[sysc] = {"candidates": len(out), "skipped": skipped}
    db.close()
    (IN / "b2_assemble_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v["candidates"] for k, v in report.items()}, ensure_ascii=False))
    print("skipped:", json.dumps({k: len(v["skipped"]) for k, v in report.items()},
                                 ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
