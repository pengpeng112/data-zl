# -*- coding: utf-8 -*-
"""旧输血库(10.10.10.67/ORCLBIS) 4 上报视图只读比对采集：状态/列/聚合/按月/DDL。
容器内执行，凭据从 /etc/data-asset/credentials/bloodold_oracle_10_10_10_67.readonly 读取。"""
import json
import sys

sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None

import oracledb

user, pwd = open("/etc/data-asset/credentials/bloodold_oracle_10_10_10_67.readonly").readline().strip().split(":", 1)
try:
    oracledb.init_oracle_client()
except Exception:
    pass
conn = oracledb.connect(user=user, password=pwd, dsn="10.10.10.67:1521/ORCLBIS")
conn.call_timeout = 180000
cur = conn.cursor()

VIEWS = [
    ("BIS", "V_EMR_BLOOD_APPLY_REPORT"),
    ("BIS", "V_EMR_BLOOD_APPLY_REPORT_ITEM"),
    ("BIS", "V_EMR_TRANSFUSION_RECORD"),
    ("ERM", "V_EMR_BLOOD_DESTROY_RECORD"),
]
out = {"dsn": "10.10.10.67:1521/ORCLBIS"}

# 1) 对象状态
cur.execute(
    "SELECT owner, object_name, object_type, status FROM all_objects "
    "WHERE owner IN ('BIS','ERM') AND object_name IN "
    "('V_EMR_BLOOD_APPLY_REPORT','V_EMR_BLOOD_APPLY_REPORT_ITEM','V_EMR_TRANSFUSION_RECORD','V_EMR_BLOOD_DESTROY_RECORD')"
)
out["objects"] = [list(r) for r in cur.fetchall()]

# 2) 列清单（含 ERM）
cur.execute(
    "SELECT owner, table_name, column_id, column_name, data_type, data_length, nullable FROM all_tab_columns "
    "WHERE (owner='BIS' AND table_name IN ('V_EMR_BLOOD_APPLY_REPORT','V_EMR_BLOOD_APPLY_REPORT_ITEM','V_EMR_TRANSFUSION_RECORD')) "
    "OR (owner='ERM' AND table_name='V_EMR_BLOOD_DESTROY_RECORD') ORDER BY owner, table_name, column_id"
)
out["columns"] = [list(r) for r in cur.fetchall()]

# 3) 聚合（存在才跑）
def have(owner, tname):
    return any(o[0] == owner and o[1] == tname for o in out["objects"])

agg = {}
def q(key, sql):
    try:
        cur.execute(sql)
        agg[key] = [str(v) if v is not None else None for v in cur.fetchone()]
    except Exception as e:
        agg[key] = f"ERR {str(e)[:120]}"

if have("BIS", "V_EMR_BLOOD_APPLY_REPORT"):
    q("APPLY", "SELECT COUNT(*), MIN(CREATE_TIME), MAX(CREATE_TIME), MIN(VERIFY_TIME), MAX(VERIFY_TIME) FROM BIS.V_EMR_BLOOD_APPLY_REPORT")
if have("BIS", "V_EMR_BLOOD_APPLY_REPORT_ITEM"):
    q("ITEM", "SELECT COUNT(*), MIN(SYSTEM_TIME), MAX(SYSTEM_TIME) FROM BIS.V_EMR_BLOOD_APPLY_REPORT_ITEM")
if have("BIS", "V_EMR_TRANSFUSION_RECORD"):
    q("TRANS", "SELECT COUNT(*), MIN(START_TIME), MAX(START_TIME), MIN(END_TIME), MAX(END_TIME) FROM BIS.V_EMR_TRANSFUSION_RECORD")
if have("ERM", "V_EMR_BLOOD_DESTROY_RECORD"):
    # DESTORY_DATE 类型待列清单判定：DATE 用 TO_CHAR，VARCHAR 用 SUBSTR
    dd_type = next((c[4] for c in out["columns"] if c[0] == "ERM" and c[3] == "DESTORY_DATE"), None)
    if dd_type and dd_type.upper().startswith("DATE"):
        q("DESTROY", "SELECT COUNT(*), TO_CHAR(MIN(DESTORY_DATE),'YYYY-MM-DD HH24:MI:SS'), TO_CHAR(MAX(DESTORY_DATE),'YYYY-MM-DD HH24:MI:SS') FROM ERM.V_EMR_BLOOD_DESTROY_RECORD")
    elif dd_type:
        q("DESTROY", "SELECT COUNT(*), MIN(DESTORY_DATE), MAX(DESTORY_DATE) FROM ERM.V_EMR_BLOOD_DESTROY_RECORD")
out["aggregates"] = agg

# 4) 按月计数（全史分组，字符串月）
monthly = {}
def qm(key, sql):
    try:
        cur.execute(sql)
        monthly[key] = {str(r[0]): int(r[1]) for r in cur.fetchall()}
    except Exception as e:
        monthly[key] = f"ERR {str(e)[:120]}"

if have("BIS", "V_EMR_BLOOD_APPLY_REPORT"):
    qm("APPLY", "SELECT SUBSTR(CREATE_TIME,1,7), COUNT(*) FROM BIS.V_EMR_BLOOD_APPLY_REPORT GROUP BY SUBSTR(CREATE_TIME,1,7)")
if have("BIS", "V_EMR_BLOOD_APPLY_REPORT_ITEM"):
    qm("ITEM", "SELECT SUBSTR(SYSTEM_TIME,1,7), COUNT(*) FROM BIS.V_EMR_BLOOD_APPLY_REPORT_ITEM GROUP BY SUBSTR(SYSTEM_TIME,1,7)")
if have("BIS", "V_EMR_TRANSFUSION_RECORD"):
    qm("TRANS", "SELECT SUBSTR(END_TIME,1,7), COUNT(*) FROM BIS.V_EMR_TRANSFUSION_RECORD GROUP BY SUBSTR(END_TIME,1,7)")
if have("ERM", "V_EMR_BLOOD_DESTROY_RECORD"):
    dd_type = next((c[4] for c in out["columns"] if c[0] == "ERM" and c[3] == "DESTORY_DATE"), None)
    if dd_type and dd_type.upper().startswith("DATE"):
        qm("DESTROY", "SELECT TO_CHAR(DESTORY_DATE,'YYYY-MM'), COUNT(*) FROM ERM.V_EMR_BLOOD_DESTROY_RECORD GROUP BY TO_CHAR(DESTORY_DATE,'YYYY-MM')")
    elif dd_type:
        qm("DESTROY", "SELECT SUBSTR(DESTORY_DATE,1,7), COUNT(*) FROM ERM.V_EMR_BLOOD_DESTROY_RECORD GROUP BY SUBSTR(DESTORY_DATE,1,7)")
out["monthly"] = monthly

# 5) DDL（SUBSTR 分片）
ddls = {}
for owner, tname in VIEWS:
    if not have(owner, tname):
        continue
    try:
        cur.execute(
            "SELECT piece, DBMS_LOB.SUBSTR(c, 2000, (p.piece-1)*2000+1) FROM "
            "(SELECT DBMS_METADATA.GET_DDL('VIEW', :tn, :ow) c FROM dual) d, "
            "(SELECT LEVEL piece FROM dual CONNECT BY LEVEL <= 16) p "
            "WHERE DBMS_LOB.GETLENGTH(d.c) > (p.piece-1)*2000 ORDER BY p.piece",
            tn=tname, ow=owner,
        )
        ddls[f"{owner}.{tname}"] = "".join(r[1] for r in cur.fetchall())
    except Exception as e:
        ddls[f"{owner}.{tname}"] = f"ERR {str(e)[:120]}"
out["ddls"] = ddls

cur.close()
conn.close()
print(json.dumps(out, ensure_ascii=False, default=str))
