# -*- coding: utf-8 -*-
"""61 号 B3 批次控制入口 v2（清单驱动 + DataX-Web 托管触发模板）。

流程（对应 doc_pipeline 生产形态与 b3 操作单）：
  ① 键清单生成（源端三信号合并 + LENGTHB 超宽排除 + 双空键计数）→ 冻结一次
  ② 清单写入 ODS JHEMR_STG.STG_DOC_KEYS（控制事务；--discover 只读预览计数）
  ③ 渲染三份托管作业配置（模板 v2：@KEY_LIST@ / @ATTEMPT_BATCH@；空清单渲染 NULL 防呆）
  ④ 键数超限（max_docs）→ 本批 OVER_LIMIT 停止，输出分批建议
  ⑤ 暂存核对 / LOB 对账 / 试发布或正式发布命令（发布锁=月更/增量互斥）
  ⑥ 异常队列导出（stg_rejects + 超宽排除）

安全：默认 --dry-run 只打印，不写任何库、不触发任何作业；凭据一律调度中心托管，
本脚本不读取、不传递、不落盘任何凭据；--discover 仅源端只读计数（sjzc 受控通道）。
DataX-Web 托管触发 API 形态为待联调项（B2 走执行器直跑；操作单含页面手动执行的备选）。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = r"F:\python\数据资产\backend\.venv\Scripts\python.exe"
SJZC = r"C:\Users\Administrator\.zcode\skills\sjzc\scripts\sjzc_query.py"
SRC = "jhemr_vastbase_10_10_8_177"

DISCOVER_SQL = (
    "SELECT COUNT(*) key_total,"
    " SUM(CASE WHEN NVL(LENGTHB(f.topic_doctor_name),0) > 24 THEN 1 ELSE 0 END) wide_excluded,"
    " SUM(CASE WHEN f.file_unique_id IS NULL OR f.last_modify_date_time IS NULL AND f.create_date_time IS NULL THEN 1 ELSE 0 END) null_key_rows "
    "FROM jhemr.jhmr_file_index f WHERE (f.last_modify_date_time::timestamp >= '{low}'::timestamp "
    "AND f.last_modify_date_time::timestamp < '{high}'::timestamp) OR (f.create_date_time::timestamp >= '{low}'::timestamp "
    "AND f.create_date_time::timestamp < '{high}'::timestamp) OR f.file_unique_id IN "
    "(SELECT d.file_unique_id FROM jhfile.jhmr_file_content_dg d WHERE d.content_date_time::timestamp >= '{low}'::timestamp "
    "AND d.content_date_time::timestamp < '{high}'::timestamp)")
SAMPLE_SQL = (
    "SELECT f.file_unique_id FROM jhemr.jhmr_file_index f WHERE ((f.last_modify_date_time::timestamp >= '{low}'::timestamp "
    "AND f.last_modify_date_time::timestamp < '{high}'::timestamp) OR (f.create_date_time::timestamp >= '{low}'::timestamp "
    "AND f.create_date_time::timestamp < '{high}'::timestamp) OR f.file_unique_id IN "
    "(SELECT d.file_unique_id FROM jhfile.jhmr_file_content_dg d WHERE d.content_date_time::timestamp >= '{low}'::timestamp "
    "AND d.content_date_time::timestamp < '{high}'::timestamp)) AND NVL(LENGTHB(f.topic_doctor_name),0) <= 24 "
    "ORDER BY f.file_unique_id")
KEYS_INSERT_SQL = (
    "INSERT INTO JHEMR_STG.STG_DOC_KEYS (BATCH_ID, FILE_UNIQUE_ID) SELECT '{batch}', f.file_unique_id "
    "FROM jhemr.jhmr_file_index f WHERE ((f.last_modify_date_time::timestamp >= '{low}'::timestamp "
    "AND f.last_modify_date_time::timestamp < '{high}'::timestamp) OR (f.create_date_time::timestamp >= '{low}'::timestamp "
    "AND f.create_date_time::timestamp < '{high}'::timestamp) OR f.file_unique_id IN "
    "(SELECT d.file_unique_id FROM jhfile.jhmr_file_content_dg d WHERE d.content_date_time::timestamp >= '{low}'::timestamp "
    "AND d.content_date_time::timestamp < '{high}'::timestamp)) AND NVL(LENGTHB(f.topic_doctor_name),0) <= 24")
# 说明：该 INSERT 读写跨库，不能在任一单库执行——生产由控制入口在源端取键（sjzc 分页 ≤max_docs）后
# 经 ODS 受控写通道逐批 INSERT；--keys-sql 仅打印语句供操作者按授权执行，本脚本不代跑。


def sjzc_discover(low, high):
    p = subprocess.run([PY, SJZC, "live", SRC, "--sql", DISCOVER_SQL.format(low=low, high=high),
                        "--max-rows", "50"], capture_output=True, text=True, encoding="utf-8", timeout=180)
    try:
        d = json.loads((p.stdout or "").strip())
        return {k.lower(): v for k, v in d["rows"][0].items()} if d.get("ok") and d.get("rows") else {"error": json.dumps(d, ensure_ascii=False)[:200]}
    except Exception:
        return {"error": ((p.stdout or "") + (p.stderr or ""))[-200:]}


def sjzc_sample(low, high, cap):
    p = subprocess.run([PY, SJZC, "live", SRC, "--sql", SAMPLE_SQL.format(low=low, high=high),
                        "--max-rows", str(min(cap, 50))], capture_output=True, text=True, encoding="utf-8", timeout=180)
    try:
        d = json.loads((p.stdout or "").strip())
        return [r.get("FILE_UNIQUE_ID") or r.get("file_unique_id") for r in d.get("rows", [])]
    except Exception:
        return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", default=True)
    ap.add_argument("--discover", action="store_true", help="实跑源端键数统计与清单预览（只读）")
    ap.add_argument("--minutes", type=int, default=35, help="增量窗口长度（分钟；重叠另加）")
    ap.add_argument("--overlap-min", type=int, default=10)
    ap.add_argument("--protect-min", type=int, default=3)
    ap.add_argument("--max-docs", type=int, default=500)
    ap.add_argument("--window-low")
    ap.add_argument("--window-high")
    ap.add_argument("--monthly", action="store_true", help="月度模式（窗口/锚点由操作单给定，互斥锁=monthly）")
    args = ap.parse_args()

    now = datetime.now()
    high = args.window_high or (now - timedelta(minutes=args.protect_min)).strftime("%Y-%m-%d %H:%M:%S")
    low = args.window_low or (now - timedelta(minutes=args.protect_min + args.minutes)).strftime("%Y-%m-%d %H:%M:%S")
    mode = "monthly" if args.monthly else "increment"
    batch = ("mon-" if args.monthly else "inc-") + now.strftime("%Y%m%d%H%M")
    lock = "publish"
    print("== B3 批次控制入口 v2（dry-run，不写库不触发） ==")
    print("  batch=%s mode=%s 窗口=[%s, %s) 重叠=%dmin 保护延时=%dmin max_docs=%d"
          % (batch, mode, low, high, args.overlap_min, args.protect_min, args.max_docs))
    print("  成功水位: SELECT MAX(WIN_HIGH) FROM JHEMR_STG.STG_DOC_BATCH WHERE STATUS='PUBLISHED'")

    if args.discover:
        print("\n-- ① 源端键数统计（sjzc 只读）--")
        print("  " + json.dumps(sjzc_discover(low, high), ensure_ascii=False))
        sample = sjzc_sample(low, high, args.max_docs)
        print("  清单预览(%d/%d): %s" % (len(sample), args.max_docs, sample[:8]))
        if len(sample) >= args.max_docs:
            print("  [OVER_LIMIT 预警] 键数达上限：本批停止，按 %d 分批（缩小窗口）后重试" % args.max_docs)

    print("\n-- ② 清单写入（控制事务，操作者按授权执行）--")
    print("  " + KEYS_INSERT_SQL.format(batch=batch, low=low, high=high)[:300] + " …")
    print("  写入后校验: SELECT COUNT(*) FROM JHEMR_STG.STG_DOC_KEYS WHERE BATCH_ID='%s';" % batch)

    print("\n-- ③ 渲染三份托管作业配置（@KEY_LIST@=@ATTEMPT_BATCH@ 替换）--")
    keylist = ", ".join("'%s'" % s for s in sjzc_sample(low, high, 3)) or "NULL"
    for name in ("index", "text", "dg"):
        s = (HERE / "datax_templates" / ("stg_%s.json" % name)).read_text(encoding="utf-8")
        s = s.replace("@KEY_LIST@", keylist).replace("@ATTEMPT_BATCH@", batch)
        out = HERE / ("rendered_%s_%s.json" % (name, batch))
        out.write_text(s, encoding="utf-8")
        cfg = json.loads(s)
        rp = cfg["job"]["content"][0]["reader"]["parameter"]
        q = rp["connection"][0]["querySql"][0]
        print("  [stg_%s] errorLimit=%s preSql=%s" % (name, cfg["job"]["setting"].get("errorLimit"),
                                                      cfg["job"]["content"][0]["writer"]["parameter"]["preSql"]))
        print("    querySql(head): %s…" % q[:160])
    print("  （凭据由调度中心托管；DataX-Web 托管触发 API 待联调，备选=页面逐个『执行一次』）")

    print("\n-- ④ 暂存核对（发布前置）--")
    for sql in (
        "SELECT 'index',COUNT(*),COUNT(DISTINCT FILE_UNIQUE_ID) FROM JHEMR_STG.STG_DOC_INDEX WHERE BATCH_ID='{b}' UNION ALL "
        "SELECT 'text',COUNT(*),COUNT(DISTINCT FILE_UNIQUE_ID) FROM JHEMR_STG.STG_DOC_TEXT WHERE BATCH_ID='{b}' UNION ALL "
        "SELECT 'dg',COUNT(*),COUNT(DISTINCT FILE_UNIQUE_ID||'|'||DG_CODE) FROM JHEMR_STG.STG_DOC_DG WHERE BATCH_ID='{b}'".format(b=batch),
        "SELECT COUNT(*) FROM JHEMR_STG.STG_DOC_DG WHERE BATCH_ID='{b}' AND FILE_UNIQUE_ID NOT IN (SELECT FILE_UNIQUE_ID FROM JHEMR_STG.STG_DOC_INDEX WHERE BATCH_ID='{b}')".format(b=batch),
        "SELECT COUNT(*) FROM JHEMR_STG.STG_DOC_KEYS WHERE BATCH_ID='{b}'".format(b=batch),
    ):
        print("    " + sql[:200])
    print("    LOB 对账: 20 键长度+规范化散列两侧比对（编码口径按操作单 §6）")

    print("\n-- ⑤ 发布（发布锁互斥；B3 首轮=正式 COMMIT）--")
    print("    锁: INSERT INTO JHEMR_STG.STG_LOCKS VALUES('publish','%s',SYSDATE)（占用即拒）" % batch)
    print("    试发布: 发布块 COMMIT→ROLLBACK（验收模式）")
    print("    正式: MERGE 三表 + UPDATE 台账 PUBLISHED + COMMIT；漂移/孤儿键已在核对拦截")

    print("\n-- ⑥ 异常队列导出 --")
    print("    SELECT * FROM JHEMR_STG.STG_REJECTS ORDER BY TS DESC;（漂移/超宽/孤儿，下一批自动重试）")
    print("    超宽键源端清单: SELECT file_unique_id FROM jhemr.jhmr_file_index WHERE NVL(LENGTHB(topic_doctor_name),0)>24;")
    return 0


if __name__ == "__main__":
    sys.exit(main())
