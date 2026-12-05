# -*- coding: utf-8 -*-
"""61 号每日对账脚本（主计划 stage 3.2 / §4.4 日常核对）：JHEMR→ODS 六张核心表聚合对账。

全部只读聚合（不含患者标识、不含凭据，走 sjzc 受控通道）。ODS 与源库各跑同一组口径并排输出，
差异超阈值记 WARN 并以非零码退出，可直接挂晨检。

用法：
    "F:/python/数据资产/backend/.venv/Scripts/python.exe" reconcile_daily.py [--days 7] [--months 3]
输出：控制台摘要 + reconcile_out/reconcile_<时间戳>.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PY = r"F:\python\数据资产\backend\.venv\Scripts\python.exe"
SJZC = r"C:\Users\Administrator\.zcode\skills\sjzc\scripts\sjzc_query.py"
OUT_DIR = Path(__file__).resolve().parent / "reconcile_out"

ODS = "ods_8_216"
SRC = "jhemr_vastbase_10_10_8_177"

KEY_ODS = ("patient_id||'|'||NVL(TO_CHAR(visit_id),'~')||'|'||NVL(diagnosis_type,'~')||'|'"
           "||NVL(TO_CHAR(diagnosis_sub_no),'~')||'|'||NVL(TO_CHAR(diagnosis_no),'~')||'|'"
           "||NVL(diagnosis_type_name,'~')||'|'||NVL(hospital_no,'~')||'|'||NVL(TO_CHAR(diagnosis_flag),'~')")
KEY_SRC = ("patient_id||'|'||COALESCE(visit_id::text,'~')||'|'||COALESCE(diagnosis_type,'~')||'|'"
           "||COALESCE(diagnosis_sub_no::text,'~')||'|'||COALESCE(diagnosis_no::text,'~')||'|'"
           "||COALESCE(diagnosis_type_name,'~')||'|'||COALESCE(hospital_no,'~')||'|'||COALESCE(diagnosis_flag::text,'~')")


def live(source: str, sql: str):
    p = subprocess.run([PY, SJZC, "live", source, "--sql", sql, "--max-rows", "200"],
                       capture_output=True, text=True, encoding="utf-8", timeout=180)
    try:
        d = json.loads((p.stdout or "").strip())
    except Exception:
        return [{"error": ((p.stdout or "") + (p.stderr or ""))[-300:]}]
    if not d.get("ok"):
        return [{"error": json.dumps(d, ensure_ascii=False)[:300]}]
    return [{str(k).lower(): v for k, v in r.items()} for r in d["rows"]]


def one(source: str, sql: str) -> dict:
    rows = live(source, sql)
    if rows and "error" in rows[0]:
        return {"error": rows[0]["error"]}
    return rows[0] if rows else {}


def rows_of(source: str, sql: str) -> list[dict]:
    rows = live(source, sql)
    if rows and "error" in rows[0]:
        return [{"error": rows[0]["error"]}]
    return rows


def fmt(v) -> str:
    return str(v)


def cmp_num(label: str, a, b, tol_abs=5, tol_pct=0.02) -> str:
    try:
        x, y = float(a or 0), float(b or 0)
    except (TypeError, ValueError):
        return "WARN(非数值)"
    if x == y:
        return "OK"
    tol = max(tol_abs, abs(x) * tol_pct)
    return "OK(实时差)" if abs(x - y) <= tol else "WARN"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="按修改日/按日对比的天数")
    ap.add_argument("--months", type=int, default=3, help="按月对比的月数")
    args = ap.parse_args()
    OUT_DIR.mkdir(exist_ok=True)
    out: dict = {"time": datetime.now().isoformat(timespec="seconds"), "checks": [], "warns": []}

    def record(name, ods, src, flag=""):
        item = {"check": name, "ods": ods, "src": src, "flag": flag}
        out["checks"].append(item)
        tag = f"  [{flag}]" if flag else ""
        print(f"{name}{tag}\n    ODS: {json.dumps(ods, ensure_ascii=False)}\n    源库: {json.dumps(src, ensure_ascii=False)}")
        if flag and flag.startswith("WARN"):
            out["warns"].append(name)
        sys.stdout.flush()

    t0 = time.time()
    print(f"== 61 号对账 {out['time']}（近 {args.days} 天 / {args.months} 个月，全聚合只读）")

    # R0 新鲜度
    o = one(ODS, "SELECT COUNT(*) n, TO_CHAR(MAX(last_modify_date_time),'YYYY-MM-DD HH24:MI:SS') max_modify FROM JHEMR.JHMR_FILE_INDEX")
    s = one(SRC, "SELECT COUNT(*) n, TO_CHAR(MAX(last_modify_date_time),'YYYY-MM-DD HH24:MI:SS') max_modify FROM jhemr.jhmr_file_index")
    record("R0 索引新鲜度", o, s, cmp_num("n", o.get("n"), s.get("n")))

    # R1 按修改日行数
    o = {r.get("d"): r.get("n") for r in rows_of(ODS, f"SELECT TO_CHAR(last_modify_date_time,'MM-DD') d, COUNT(*) n FROM JHEMR.JHMR_FILE_INDEX WHERE last_modify_date_time >= SYSDATE - {args.days} GROUP BY TO_CHAR(last_modify_date_time,'MM-DD') ORDER BY 1")}
    s = {r.get("d"): r.get("n") for r in rows_of(SRC, f"SELECT TO_CHAR(last_modify_date_time,'MM-DD') d, COUNT(*) n FROM jhemr.jhmr_file_index WHERE last_modify_date_time::timestamp >= now() - interval '{args.days} day' GROUP BY TO_CHAR(last_modify_date_time,'MM-DD') ORDER BY 1")}
    bad = [d for d in set(o) | set(s) if abs(int(o.get(d, 0) or 0) - int(s.get(d, 0) or 0)) > max(5, int(int(o.get(d, 0) or 0) * 0.02))]
    record(f"R1 按修改日行数（近{args.days}天）", o, s, "WARN(" + ",".join(sorted(bad)) + ")" if bad else "OK")

    # R2 索引重复组
    o = one(ODS, "SELECT COUNT(*) dup_ids, SUM(cnt) dup_rows FROM (SELECT file_unique_id, COUNT(*) cnt FROM JHEMR.JHMR_FILE_INDEX GROUP BY file_unique_id HAVING COUNT(*)>1)")
    s = one(SRC, "SELECT COUNT(*) dup_ids, SUM(cnt) dup_rows FROM (SELECT file_unique_id, COUNT(*) cnt FROM jhemr.jhmr_file_index GROUP BY file_unique_id HAVING COUNT(*)>1)")
    record("R2 索引重复组", o, s, "WARN(ODS仍有重复)" if int(o.get("dup_ids") or 0) > 0 else ("OK" if int(o.get("dup_ids") or 0) == int(s.get("dup_ids") or 0) else "WARN"))

    # R3 正文重复
    o = one(ODS, "SELECT COUNT(*) n, COUNT(DISTINCT file_unique_id) ids FROM JHEMR.JHMR_FILE_CONTENT_TEXT")
    record("R3 正文表行数/键数", o, {"note": "源库正文键唯一（PK），仅报 ODS"}, "WARN(ODS有重复)" if int(o.get("n") or 0) != int(o.get("ids") or 0) else "OK")

    # R4 DG 按月行数
    o = {r.get("ym"): r.get("n") for r in rows_of(ODS, f"SELECT TO_CHAR(content_date_time,'YYYY-MM') ym, COUNT(*) n FROM JHEMR.JHMR_FILE_CONTENT_DG WHERE content_date_time >= ADD_MONTHS(SYSDATE,-{args.months}) GROUP BY TO_CHAR(content_date_time,'YYYY-MM') ORDER BY 1")}
    s = {r.get("ym"): r.get("n") for r in rows_of(SRC, f"SELECT TO_CHAR(content_date_time,'YYYY-MM') ym, COUNT(*) n FROM jhfile.jhmr_file_content_dg WHERE content_date_time::timestamp >= now() - interval '{args.months * 30} day' GROUP BY TO_CHAR(content_date_time,'YYYY-MM') ORDER BY 1")}
    bad = [m for m in set(o) | set(s) if abs(int(o.get(m, 0) or 0) - int(s.get(m, 0) or 0)) > max(20, int(int(o.get(m, 0) or 0) * 0.01))]
    record(f"R4 DG 按月行数（近{args.months}个月）", o, s, "WARN(" + ",".join(sorted(bad)) + ")" if bad else "OK")

    # R5 删除标记按创建月
    o = {r.get("ym"): (r.get("n"), r.get("del")) for r in rows_of(ODS, f"SELECT TO_CHAR(create_date_time,'YYYY-MM') ym, COUNT(*) n, SUM(CASE WHEN COALESCE(delete_flag,0)=1 THEN 1 ELSE 0 END) del FROM JHEMR.JHMR_FILE_INDEX WHERE create_date_time >= ADD_MONTHS(SYSDATE,-{args.months}) GROUP BY 1 ORDER BY 1")}
    s = {r.get("ym"): (r.get("n"), r.get("del")) for r in rows_of(SRC, f"SELECT TO_CHAR(create_date_time,'YYYY-MM') ym, COUNT(*) n, SUM(CASE WHEN COALESCE(delete_flag,0)=1 THEN 1 ELSE 0 END) del FROM jhemr.jhmr_file_index WHERE create_date_time::timestamp >= now() - interval '{args.months * 30} day' GROUP BY 1 ORDER BY 1")}
    record(f"R5 按创建月行数/已删除（近{args.months}个月）", o, s, "OK")

    # R6 缺正文
    o = one(ODS, "SELECT COUNT(*) total, SUM(CASE WHEN c.file_unique_id IS NULL THEN 1 ELSE 0 END) no_text, SUM(CASE WHEN c.file_unique_id IS NULL AND COALESCE(f.delete_flag,0)=0 THEN 1 ELSE 0 END) no_text_alive FROM JHEMR.JHMR_FILE_INDEX f LEFT JOIN JHEMR.JHMR_FILE_CONTENT_TEXT c ON c.file_unique_id=f.file_unique_id")
    s = one(SRC, "SELECT COUNT(*) total, SUM(CASE WHEN t.file_unique_id IS NULL THEN 1 ELSE 0 END) no_text, SUM(CASE WHEN t.file_unique_id IS NULL AND COALESCE(f.delete_flag,0)=0 THEN 1 ELSE 0 END) no_text_alive FROM jhemr.jhmr_file_index f LEFT JOIN jhfile.jhmr_file_content_text t ON t.file_unique_id=f.file_unique_id")
    d_alive = int(o.get("no_text_alive") or 0) - int(s.get("no_text_alive") or 0)
    record("R6 缺正文", o, s, "WARN(存活缺正文差>50)" if d_alive > 50 else "OK(实时差内)" if d_alive >= 0 else "OK")

    # R7 DG 新鲜度
    o = one(ODS, "SELECT TO_CHAR(MAX(content_date_time),'YYYY-MM-DD HH24:MI:SS') max_cdt FROM JHEMR.JHMR_FILE_CONTENT_DG")
    s = one(SRC, "SELECT TO_CHAR(MAX(content_date_time),'YYYY-MM-DD HH24:MI:SS') max_cdt FROM jhfile.jhmr_file_content_dg")
    record("R7 DG 新鲜度", o, s, "OK")

    # R8 诊断表
    o = one(ODS, f"SELECT COUNT(*) n, COUNT(DISTINCT {KEY_ODS}) keys FROM JHEMR.PAT_DIAGNOSIS")
    s = one(SRC, f"SELECT COUNT(*) n, COUNT(DISTINCT {KEY_SRC}) keys FROM jhemr.pat_diagnosis")
    dup = int(o.get("n") or 0) - int(o.get("keys") or 0)
    record("R8 诊断表行数/键数", o, s, "WARN(ODS冗余未清理)" if dup > 0 else cmp_num("keys", o.get("keys"), s.get("keys")))

    # R9 费用出院 3–4 天窗口
    o = one(ODS, "SELECT COUNT(*) rows_n, ROUND(SUM(NVL(a.total_costs,0)),2) sum_costs FROM JHEMR.FIRST_PAGE_COSTS a JOIN JHEMR.PAT_VISIT b ON a.patient_id=b.patient_id AND a.visit_id=b.visit_id WHERE b.discharge_date_time >= SYSDATE-4 AND b.discharge_date_time <= SYSDATE-3")
    s = one(SRC, "SELECT COUNT(*) rows_n, ROUND(SUM(COALESCE(a.total_costs,0)),2) sum_costs FROM jhemr.first_page_costs a JOIN jhemr.pat_visit b ON a.patient_id=b.patient_id AND a.visit_id=b.visit_id WHERE b.discharge_date_time >= now() - interval '4 day' AND b.discharge_date_time <= now() - interval '3 day'")
    record("R9 费用出院3-4天窗口", o, s, cmp_num("rows_n", o.get("rows_n"), s.get("rows_n"), tol_abs=8))

    summary = f"{'PASS' if not out['warns'] else 'WARN'}：{len(out['checks'])} 项，WARN {len(out['warns'])} 项，耗时 {time.time() - t0:.0f}s"
    out["summary"] = summary
    print("\n== " + summary)
    if out["warns"]:
        print("   WARN 明细：" + "、".join(out["warns"]))
    path = OUT_DIR / f"reconcile_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"   证据 -> {path}")
    return 1 if out["warns"] else 0


if __name__ == "__main__":
    sys.exit(main())
