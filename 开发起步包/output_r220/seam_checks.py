# -*- coding: utf-8 -*-
"""切换判定性核查：①新库底表回收时间分布 ②旧库7-03后并轨期 ③血袋号形态与双录抽查。"""
import json
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")

SSH = ["ssh", "-i", r"C:\Users\Administrator\.ssh\id_ed25519_ai", "-o", "BatchMode=yes",
       "-o", "ConnectTimeout=10", "root@10.10.8.83",
       "docker exec -i -e PYTHONPATH=/app data-asset-api python -"]

NEW_SCRIPT = r'''
import json
user, pwd = open("/etc/data-asset/credentials/bloodnew_sqlserver_10_10_8_7.readonly").readline().strip().split(":", 1)
import pymssql
c = pymssql.connect(server="10.10.8.7", port=1433, user=user, password=pwd, database="XH_BIS_4.0", timeout=120, login_timeout=15)
cur = c.cursor()
out = {}
# ① 底表回收时间月度（不经视图，判空洞真伪）
cur.execute("SELECT CONVERT(varchar(7), RecoveryTime, 120), COUNT(*) FROM Xk_BloodBag WHERE RecoveryTime IS NOT NULL GROUP BY CONVERT(varchar(7), RecoveryTime, 120)")
out["bagbase_recovery_monthly"] = {str(r[0]): int(r[1]) for r in cur.fetchall()}
# ③ 新库 7 月血袋号样例 + 患者+日期
cur.execute("SELECT TOP 8 BAGS_NO, VISITING_NUM, NAME, CONVERT(varchar(10), END_TIME, 120) FROM EMR_TRANSFUSION_RECORD WHERE END_TIME >= '2026-07-03' AND END_TIME < '2026-07-08' ORDER BY END_TIME")
out["new_trans_0703_0707"] = [list(r) for r in cur.fetchall()]
c.close()
print(json.dumps(out, ensure_ascii=False))
'''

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
# ② 旧库 7-03 后并轨期行数
cur.execute("SELECT COUNT(*) FROM BIS.V_EMR_BLOOD_APPLY_REPORT WHERE CREATE_TIME >= '2026-07-03'")
out["old_apply_ge0703"] = int(cur.fetchone()[0])
cur.execute("SELECT COUNT(*) FROM BIS.V_EMR_TRANSFUSION_RECORD WHERE END_TIME >= '2026-07-03'")
out["old_trans_ge0703"] = int(cur.fetchone()[0])
# ③ 旧库 7-03~07 血袋号/患者样例
cur.execute("SELECT BAGS_NO, VISITING_NUM, NAME, SUBSTR(END_TIME,1,10) FROM BIS.V_EMR_TRANSFUSION_RECORD WHERE END_TIME >= '2026-07-03' AND END_TIME < '2026-07-08' ORDER BY END_TIME")
rows = cur.fetchall()
out["old_trans_0703_0707_cnt"] = len(rows)
out["old_trans_0703_0707_sample"] = [[str(x) for x in r] for r in rows[:8]]
cur.close(); conn.close()
print(json.dumps(out, ensure_ascii=False))
'''

res = {}
for name, script in (("new", NEW_SCRIPT), ("old", OLD_SCRIPT)):
    proc = subprocess.run(SSH, input=script.encode("utf-8"), capture_output=True, timeout=300)
    res[name] = json.loads(proc.stdout.decode("utf-8", errors="replace"))
print(json.dumps(res, ensure_ascii=False, indent=1))
