# -*- coding: utf-8 -*-
"""7 月衔接缝键级比对：旧库 vs 新库（APPLY_NUMBER 重叠 + 血袋键形态）。"""
import json
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")

SSH = ["ssh", "-i", r"C:\Users\Administrator\.ssh\id_ed25519_ai", "-o", "BatchMode=yes",
       "-o", "ConnectTimeout=10", "root@10.10.8.83",
       "docker exec -i -e PYTHONPATH=/app data-asset-api python -"]

OLD_SCRIPT = r'''
import json
user, pwd = open("/etc/data-asset/credentials/bloodold_oracle_10_10_10_67.readonly").readline().strip().split(":", 1)
import oracledb
try:
    oracledb.init_oracle_client()
except Exception:
    pass
conn = oracledb.connect(user=user, password=pwd, dsn="10.10.10.67:1521/ORCLBIS")
conn.call_timeout = 180000
cur = conn.cursor()
out = {}
cur.execute("SELECT APPLY_NUMBER FROM BIS.V_EMR_BLOOD_APPLY_REPORT WHERE CREATE_TIME >= '2026-07-01' AND CREATE_TIME < '2026-08-01'")
out["old_july_apply"] = sorted({str(r[0]) for r in cur.fetchall()})
cur.execute("SELECT COUNT(*) FROM BIS.V_EMR_BLOOD_APPLY_REPORT WHERE CREATE_TIME >= '2026-07-01' AND CREATE_TIME < '2026-07-03'")
out["old_0701_0702_cnt"] = int(cur.fetchone()[0])
cur.execute("SELECT BLOOD_BAG_ID FROM ERM.V_EMR_BLOOD_DESTROY_RECORD WHERE DESTROY_DATE >= TO_DATE('2026-07-01','YYYY-MM-DD') AND DESTROY_DATE < TO_DATE('2026-08-01','YYYY-MM-DD')")
out["old_july_bags"] = sorted({str(r[0]) for r in cur.fetchall()})
cur.close(); conn.close()
print(json.dumps(out, ensure_ascii=False))
'''

NEW_SCRIPT = r'''
import json
user, pwd = open("/etc/data-asset/credentials/bloodnew_sqlserver_10_10_8_7.readonly").readline().strip().split(":", 1)
import pymssql
c = pymssql.connect(server="10.10.8.7", port=1433, user=user, password=pwd, database="XH_BIS_4.0", timeout=120, login_timeout=15)
cur = c.cursor()
out = {}
cur.execute("SELECT APPLY_NUMBER FROM EMR_BLOOD_APPLY_REPORT WHERE CREATE_TIME >= '2026-07-01' AND CREATE_TIME < '2026-08-01'")
out["new_july_apply"] = sorted({str(r[0]) for r in cur.fetchall()})
cur.execute("SELECT BLOOD_BAG_ID FROM EMR_BLOOD_DESTROY_RECORD WHERE DESTORY_DATE >= '2026-07-01' AND DESTORY_DATE < '2026-08-01'")
out["new_july_bags"] = sorted({str(r[0]) for r in cur.fetchall()})
c.close()
print(json.dumps(out, ensure_ascii=False))
'''

for name, script in (("old", OLD_SCRIPT), ("new", NEW_SCRIPT)):
    proc = subprocess.run(SSH, input=script.encode("utf-8"), capture_output=True, timeout=300)
    data = json.loads(proc.stdout.decode("utf-8", errors="replace"))
    with open(f"_scratch/july_{name}.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)

old = json.load(open("_scratch/july_old.json", encoding="utf-8"))
new = json.load(open("_scratch/july_new.json", encoding="utf-8"))
o_keys, n_keys = set(old["old_july_apply"]), set(new["new_july_apply"])
o_bags, n_bags = set(old["old_july_bags"]), set(new["new_july_bags"])
result = {
    "apply_july": {"old_keys": len(o_keys), "new_keys": len(n_keys),
                   "overlap": len(o_keys & n_keys), "old_only": len(o_keys - n_keys), "new_only": len(n_keys - o_keys),
                   "old_only_sample": sorted(o_keys - n_keys)[:5], "overlap_sample": sorted(o_keys & n_keys)[:5]},
    "old_0701_0702_cnt": old["old_0701_0702_cnt"],
    "bag_id_form": {"old_sample": sorted(o_bags)[:5], "new_sample": sorted(n_bags)[:5],
                    "old_count": len(o_bags), "new_count": len(n_bags),
                    "overlap": len(o_bags & n_bags)},
}
print(json.dumps(result, ensure_ascii=False, indent=1))
