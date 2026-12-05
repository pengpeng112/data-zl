# -*- coding: utf-8 -*-
"""B2 实际构建器（窗口+三信号模式；B3 清单模式见 control_entry.py/datax_templates v2）。
env：B2_LOW/B2_HIGH/B2_BATCH/RU/RP/WU/WP；输出三份 0600 作业 JSON 到 /tmp/zc_b2_20261204/。"""
import json, os
LOW, HIGH, BATCH = os.environ["B2_LOW"], os.environ["B2_HIGH"], os.environ["B2_BATCH"]
RU, RP, WU, WP = os.environ["RU"], os.environ["RP"], os.environ["WU"], os.environ["WP"]
EXCL_F = " AND NVL(LENGTHB(f.TOPIC_DOCTOR_NAME),0) <= 24"
EXCL_B = " AND NVL(LENGTHB(b.TOPIC_DOCTOR_NAME),0) <= 24"
BID = ", '" + BATCH + "' AS BATCH_ID"
DGSIG = (" OR f.file_unique_id IN (SELECT d2.file_unique_id FROM jhfile.jhmr_file_content_dg d2 "
         "WHERE d2.content_date_time::timestamp >= '" + LOW + "'::timestamp "
         "AND d2.content_date_time::timestamp < '" + HIGH + "'::timestamp)")
for name in ("index", "text", "dg"):
    s = open(f"/tmp/zc_b2_20261204/tpl_stg_{name}.json", encoding="utf-8").read()
    s = s.replace("@WIN_LOW@", LOW).replace("@WIN_HIGH@", HIGH).replace("@ATTEMPT_BATCH@", BATCH)
    obj = json.loads(s)
    c = obj["job"]["content"][0]
    rp, wp = c["reader"]["parameter"], c["writer"]["parameter"]
    rp["username"], rp["password"] = RU, RP
    wp["username"], wp["password"] = WU, WP
    wp["connection"][0]["table"] = ["JHEMR_STG.STG_DOC_" + name.upper()]
    qs = rp["connection"][0]["querySql"][0]
    if name == "index":
        i = qs.index(" from jhemr.jhmr_file_index")
        qs = qs[:i] + BID + qs[i:]
        qs += EXCL_F + DGSIG
    elif name == "text":
        i = qs.index(" from jhfile")
        qs = qs[:i] + BID + qs[i:]
        qs += EXCL_B
    else:
        i = qs.index(" from jhfile")
        qs = qs[:i] + BID + qs[i:]
    rp["connection"][0]["querySql"][0] = qs
    out = f"/tmp/zc_b2_20261204/job_stg_{name}.json"
    open(out, "w", encoding="utf-8").write(json.dumps(obj, ensure_ascii=False))
    os.chmod(out, 0o600)
    print("built:", out, os.path.getsize(out), "bytes")
