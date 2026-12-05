# -*- coding: utf-8 -*-
"""r216: 新不良事件系统（ADVERSE_EVENT_NEW / 10.10.8.50 MySQL / 库 adverse）
元数据与关系入库平台（容器内执行，读 /tmp/ae_new_metadata.json）。

授权：用户 2026-10-28 提供连接并要求"探索后写入资产系统和本地关系"。
动作：
  1) 预验证 7 条关系（动态定级）+ 拉取 sys_dict_data 值域（报告用，不入值域表）
  2) asset_tables 121 行（120 表+1 视图）+ asset_columns 1715 行
  3) asset_relations 约 60 条（formal=视图证据/数据核验；candidate=结构推断/低匹配）
     端点五元组/business_key/layer 用平台 populate_endpoint_fields 统一计算
  4) GovernAuditLog 审计 + 回读验证。幂等：已有数据则中止该段（新系统应为空）。"""
import json
import re

import pymysql
from sqlalchemy import select, text

from app.core.db import SessionLocal
from app.models.asset import AssetColumn, AssetRelation, AssetTable
from app.models.governance_base import GovernAuditLog
from app.services.relation_identity import populate_endpoint_fields

SYS = "ADVERSE_EVENT_NEW"
SRC = "adverse_event_new_10_10_8_50"
SCHEMA = "adverse"
OPERATOR = "onboard-ae-new-20261028"

meta = json.load(open("/tmp/ae_new_metadata.json", encoding="utf-8"))

# ---------- 1) live 预验证 + 值域 ----------
user, pwd = open("/etc/data-asset/credentials/adverse_event_new_mysql_10_10_8_50.readonly").readline().strip().split(":", 1)
conn = pymysql.connect(host="10.10.8.50", port=3306, user=user, password=pwd,
                       database="adverse", connect_timeout=10, read_timeout=120,
                       charset="utf8mb4")
cur = conn.cursor()

def rate(sql):
    cur.execute(sql)
    t, m = cur.fetchone()
    return {"distinct_vals": t or 0, "matched": m or 0,
            "rate": round((m or 0) / t, 4) if t else None}

PRE = {
    "flownode.previousstepid->stepnode.stepcode":
        "SELECT COUNT(DISTINCT n.previousstepid), COUNT(DISTINCT CASE WHEN s.stepcode IS NOT NULL THEN n.previousstepid END) FROM adverse_flownode n LEFT JOIN adverse_stepnode s ON n.previousstepid = s.stepcode",
    "sys_role_menu.role_id->sys_role.role_id":
        "SELECT COUNT(DISTINCT rm.role_id), COUNT(DISTINCT CASE WHEN r.role_id IS NOT NULL THEN rm.role_id END) FROM sys_role_menu rm LEFT JOIN sys_role r ON rm.role_id = r.role_id",
    "sys_role_menu.menu_id->sys_menu.menu_id":
        "SELECT COUNT(DISTINCT rm.menu_id), COUNT(DISTINCT CASE WHEN m.menu_id IS NOT NULL THEN rm.menu_id END) FROM sys_role_menu rm LEFT JOIN sys_menu m ON rm.menu_id = m.menu_id",
    "sys_user_post.user_id->sys_user.user_id":
        "SELECT COUNT(DISTINCT up.user_id), COUNT(DISTINCT CASE WHEN u.user_id IS NOT NULL THEN up.user_id END) FROM sys_user_post up LEFT JOIN sys_user u ON up.user_id = u.user_id",
    "sys_user_post.post_id->sys_post.post_id":
        "SELECT COUNT(DISTINCT up.post_id), COUNT(DISTINCT CASE WHEN p.post_id IS NOT NULL THEN up.post_id END) FROM sys_user_post up LEFT JOIN sys_post p ON up.post_id = p.post_id",
    "sys_role_dept.role_id->sys_role.role_id":
        "SELECT COUNT(DISTINCT rd.role_id), COUNT(DISTINCT CASE WHEN r.role_id IS NOT NULL THEN rd.role_id END) FROM sys_role_dept rd LEFT JOIN sys_role r ON rd.role_id = r.role_id",
    "sys_role_dept.dept_id->sys_dept.dept_id":
        "SELECT COUNT(DISTINCT rd.dept_id), COUNT(DISTINCT CASE WHEN d.dept_id IS NOT NULL THEN rd.dept_id END) FROM sys_role_dept rd LEFT JOIN sys_dept d ON rd.dept_id = d.dept_id",
}
pre = {k: rate(v) for k, v in PRE.items()}
cur.execute("SELECT dict_type, dict_value, dict_label FROM sys_dict_data "
            "WHERE dict_type IN ('gradeinfo','post','title','severity') ORDER BY dict_type, dict_sort")
dict_vals = [{"dict_type": r[0], "dict_value": r[1], "dict_label": r[2]} for r in cur.fetchall()]
conn.close()
print("[pre]", json.dumps(pre, ensure_ascii=False))

# ---------- 2) asset_tables + asset_columns ----------
db = SessionLocal()
report = {}
try:
    existing_t = db.scalar(text(
        f"select count(*) from asset.asset_tables where system_code='{SYS}'"))
    existing_c = db.scalar(text(
        f"select count(*) from asset.asset_columns where system_code='{SYS}'"))
    existing_r = db.scalar(text(
        f"select count(*) from asset.asset_relations where domain='{SYS}'"))
    if existing_t or existing_c or existing_r:
        raise SystemExit(f"非空系统（tables={existing_t}, cols={existing_c}, rels={existing_r}），中止防重导")

    cols_by_table = {}
    for c in meta["columns"]:
        cols_by_table.setdefault(c["tname"], []).append(c)

    backup_pat = re.compile(r"(back|copy1|_20\d{6,8}$|_bak|_old$)", re.I)
    n_tables = 0
    for t in meta["tables"]:
        tname = t["tname"]
        is_view = t["ttype"] == "VIEW"
        note = None
        if backup_pat.search(tname):
            note = "备份/复制表（命名含 back/bak/copy1/日期后缀）"
        elif tname.startswith("old_"):
            note = "旧不良事件系统迁移数据表"
        elif tname.startswith("qrtz_"):
            note = "Quartz 调度框架表"
        elif tname.startswith("sys_") or tname.startswith("gen_"):
            note = "RuoYi 框架平台表"
        db.add(AssetTable(
            system_code=SYS, source_code=SRC,
            schema_name=SCHEMA, table_name=tname,
            table_name_cn=(t["tcomment"] or None) if not is_view else "不良事件上报视图(对接)",
            name_cn_source="db_comment" if (t["tcomment"] and not is_view) else None,
            comment=t["tcomment"] or None,
            table_role="view" if is_view else None,
            row_count_stats=str(t["trows"]) if t["trows"] is not None else None,
            column_count=len(cols_by_table.get(tname, [])),
            include_status="keep",
            note=note,
            source="r216-ae-new-20261028 information_schema 只读采集",
        ))
        n_tables += 1

    SENSITIVE_COLS = {"password", "tel", "phonenumber", "address", "email", "bgr_tel", "bgr_email"}
    SENSITIVE_PAIRS = {("adverse_patientinfo", "name"), ("hospital_user", "user_name")}
    len_pat = re.compile(r"\((\d+)")
    n_cols = 0
    for tname, cols in cols_by_table.items():
        for c in cols:
            m_len = len_pat.search(c["ctype"] or "")
            db.add(AssetColumn(
                system_code=SYS, source_code=SRC,
                schema_name=SCHEMA, table_name=tname,
                column_id=c["pos"], column_name=c["cname"],
                column_name_cn=c["ccomment"] or None,
                name_cn_source="db_comment" if c["ccomment"] else None,
                data_type=c["dtype"],
                length=int(m_len.group(1)) if m_len else None,
                nullable=c["nullable"],
                comment=c["ccomment"] or None,
                is_sensitive=(c["cname"].lower() in SENSITIVE_COLS
                              or (tname, c["cname"]) in SENSITIVE_PAIRS),
            ))
            n_cols += 1
    db.flush()
    report["tables"] = n_tables
    report["columns"] = n_cols
    print("[import]", json.dumps(report, ensure_ascii=False))
    db.commit()
except SystemExit as e:
    db.close()
    raise
finally:
    pass

# ---------- 3) asset_relations ----------
def R(from_t, from_c, to_t, to_c, conf, vstat, metrics, note, join=None):
    return dict(from_table=f"{SCHEMA}.{from_t}", from_columns=from_c,
                to_table=f"{SCHEMA}.{to_t}", to_columns=to_c,
                join_condition=join or f"{from_t}.{from_c} = {to_t}.{to_c}",
                confidence=conf, validation_status=vstat,
                validation_metrics=metrics, note=note)

VIEW = "视图 v_emr_adverse_event 生产在用"
RELS = [
    # A 级：视图在用 + 数据核验
    R("adverse_patientinfo", "eventno", "adverse_report", "eventno", "A", "verified",
      "distinct_vals=328, matched=328, rate=1.0", f"{VIEW}；患者信息按事件号挂靠上报主表"),
    R("adverse_report", "eventtype", "adverse_event", "id", "A", "verified",
      "distinct_vals=12, matched=12, rate=1.0", f"{VIEW}；事件类型字典"),
    R("adverse_report", "eventcode", "adverse_event", "code", "B", "verified",
      "distinct_vals=35, matched=35, rate=1.0", "事件编码→事件类型 code"),
    R("adverse_report", "occdept", "sys_dept", "dept_code", "A", "verified",
      "distinct_vals=100, matched=100, rate=1.0", f"{VIEW}；发生科室"),
    R("adverse_report", "reportdept", "sys_dept", "dept_code", "A", "verified",
      "distinct_vals=56, matched=56, rate=1.0", f"{VIEW}；上报科室"),
    R("adverse_report", "grade", "sys_dict_data", "dict_value", "A", "verified",
      "distinct_vals=3, matched=3, rate=1.0", f"{VIEW}；等级字典 gradeinfo",
      join="adverse_report.grade = sys_dict_data.dict_value AND sys_dict_data.dict_type='gradeinfo'"),
    R("adverse_report", "dsr_post", "sys_dict_data", "dict_value", "B", "view_declared",
      "distinct_vals=0（当前无值）", f"{VIEW}；当事人岗位字典 post（列注释在，当前数据为空）",
      join="adverse_report.dsr_post = sys_dict_data.dict_value AND sys_dict_data.dict_type='post'"),
    R("adverse_report", "dsr_title", "sys_dict_data", "dict_value", "A", "verified",
      "distinct_vals=1, matched=1, rate=1.0", f"{VIEW}；职称字典 title",
      join="adverse_report.dsr_title = sys_dict_data.dict_value AND sys_dict_data.dict_type='title'"),
    R("adverse_report", "ev_severity", "sys_dict_data", "dict_value", "A", "verified",
      "distinct_vals=8, matched=8, rate=1.0", f"{VIEW}；严重程度字典 severity",
      join="adverse_report.ev_severity = sys_dict_data.dict_value AND sys_dict_data.dict_type='severity'"),
    # B 级：数据核验
    R("adverse_report", "flowid", "adverse_flow", "id", "B", "verified",
      "distinct_vals=11, matched=11, rate=1.0", "上报绑定审批流程"),
    R("adverse_flownode", "flowid", "adverse_flow", "id", "B", "partial",
      "distinct_vals=22, matched=19, rate=0.8636", "流程节点归属流程（3 个历史值无对应流程）"),
    R("adverse_flownode", "nextstepid", "adverse_stepnode", "stepcode", "B", "verified",
      "distinct_vals=14, matched=14, rate=1.0", "节点下一步指向（stepcode 编码，非数字 id）"),
    R("adverse_history", "stepcode", "adverse_stepnode", "stepcode", "B", "verified",
      "distinct_vals=10, matched=10, rate=1.0", "流转历史记录节点编码"),
    R("adverse_history", "touserid", "sys_user", "user_name", "B", "sample_verified",
      "distinct_vals=29, matched=28, rate=0.9655", "流转历史递交人（user_name 账号，非 user_id）"),
    R("adverse_history", "eventno", "adverse_report", "eventno", "B", "partial",
      "distinct_vals=239, matched=221, rate=0.9247", "流转历史挂靠事件"),
    R("adverse_event_fishbone", "ygtcode", "adverse_fishbone", "code", "B", "verified",
      "distinct_vals=395, matched=395, rate=1.0", "事件类型×鱼骨图映射：鱼骨图编码"),
    R("adverse_event_fishbone", "eventcode", "adverse_event", "code", "B", "partial",
      "distinct_vals=77, matched=76, rate=0.987", "事件类型×鱼骨图映射：事件编码"),
    R("adverse_fishbone", "pcode", "adverse_fishbone", "code", "B", "verified",
      "distinct_vals=11, matched=11, rate=1.0", "鱼骨图自关联（父级编码）"),
    R("adverse_uploadlogs", "eventno", "adverse_report", "eventno", "B", "verified",
      "distinct_vals=47, matched=47, rate=1.0", "上传日志挂靠事件"),
    R("adverse_reportinfo", "eventno", "adverse_report", "eventno", "B", "partial",
      "distinct_vals=311, matched=309, rate=0.9936", "动态表单元素值表挂靠事件（反向 report→reportinfo 0.8607）"),
    R("adverse_reportinfo", "itemcode", "adverse_element", "code", "B", "partial",
      "distinct_vals=259, matched=245, rate=0.9459", "元素值→表单元素编码"),
    R("adverse_event_drug", "eventno", "adverse_report", "eventno", "B", "partial",
      "distinct_vals=75, matched=70, rate=0.9333", "事件涉及药品挂靠事件"),
    R("adverse_meeting", "eventno", "adverse_report", "eventno", "B", "partial",
      "distinct_vals=22, matched=20, rate=0.9091", "事件相关会议挂靠事件"),
    R("adverse_tempdata", "eventno", "adverse_report", "eventno", "B", "partial",
      "distinct_vals=247, matched=221, rate=0.8947", "暂存数据挂靠事件"),
    # RuoYi 框架用户权限
    R("sys_user_role", "user_id", "sys_user", "user_id", "A", "verified",
      "distinct_vals=3533, matched=3533, rate=1.0", "RuoYi 用户-角色"),
    R("sys_user_dept", "username", "sys_user", "user_name", "A", "verified",
      "distinct_vals=4296, matched=4296, rate=1.0", "用户-科室多对多（账号关联；实际用户科室关系走此表而非 sys_user.dept_id）"),
    R("sys_user_dept", "deptcode", "sys_dept", "dept_code", "A", "verified",
      "distinct_vals=601, matched=601, rate=1.0", "用户-科室多对多（科室编码）"),
]

# 动态定级补入：previousstepid + RuoYi 4 组
def dyn(from_t, from_c, to_t, to_c, key, note):
    m = pre.get(key) or {}
    r = m.get("rate")
    if r is None:
        return R(from_t, from_c, to_t, to_c, "C", "structural_only", "distinct_vals=0", note)
    conf = "A" if r >= 0.99 else ("B" if r >= 0.8 else "C")
    vstat = "verified" if r >= 0.99 else ("sample_verified" if r >= 0.8 else "sample_low")
    return R(from_t, from_c, to_t, to_c, conf, vstat,
             f"distinct_vals={m['distinct_vals']}, matched={m['matched']}, rate={r}", note)

RELS += [
    dyn("adverse_flownode", "previousstepid", "adverse_stepnode", "stepcode",
        "flownode.previousstepid->stepnode.stepcode", "节点上一步指向（与 nextstepid 同族）"),
    dyn("sys_role_menu", "role_id", "sys_role", "role_id",
        "sys_role_menu.role_id->sys_role.role_id", "RuoYi 角色-菜单"),
    dyn("sys_role_menu", "menu_id", "sys_menu", "menu_id",
        "sys_role_menu.menu_id->sys_menu.menu_id", "RuoYi 角色-菜单"),
    dyn("sys_user_post", "user_id", "sys_user", "user_id",
        "sys_user_post.user_id->sys_user.user_id", "RuoYi 用户-岗位"),
    dyn("sys_user_post", "post_id", "sys_post", "post_id",
        "sys_user_post.post_id->sys_post.post_id", "RuoYi 用户-岗位"),
    dyn("sys_role_dept", "role_id", "sys_role", "role_id",
        "sys_role_dept.role_id->sys_role.role_id", "RuoYi 角色-科室"),
    dyn("sys_role_dept", "dept_id", "sys_dept", "dept_id",
        "sys_role_dept.dept_id->sys_dept.dept_id", "RuoYi 角色-科室"),
]

# qrtz 声明外键（DDL 证据）
QRTZ = [
    ("qrtz_blob_triggers", "sched_name, trigger_name, trigger_group", "qrtz_triggers", "sched_name, trigger_name, trigger_group"),
    ("qrtz_cron_triggers", "sched_name, trigger_name, trigger_group", "qrtz_triggers", "sched_name, trigger_name, trigger_group"),
    ("qrtz_simple_triggers", "sched_name, trigger_name, trigger_group", "qrtz_triggers", "sched_name, trigger_name, trigger_group"),
    ("qrtz_simprop_triggers", "sched_name, trigger_name, trigger_group", "qrtz_triggers", "sched_name, trigger_name, trigger_group"),
    ("qrtz_triggers", "sched_name, job_name, job_group", "qrtz_job_details", "sched_name, job_name, job_group"),
]
for f_t, f_c, t_t, t_c in QRTZ:
    RELS.append(R(f_t, f_c, t_t, t_c, "A", "declared_fk", "DDL 声明外键",
                  "Quartz 调度框架声明外键"))

# candidate 层：结构推断（多为 0 行空表）+ 低匹配观察
CAND = [
    ("adverse_rca", "eventno", "adverse_report", "eventno", "RCA 分析挂靠事件（表空 0 行，结构推断）"),
    ("adverse_rca_members", "eventno", "adverse_report", "eventno", "RCA 成员挂靠事件（表空）"),
    ("adverse_rca_members", "rcaid", "adverse_rca", "id", "RCA 成员挂靠 RCA（注释实证，表空）"),
    ("adverse_track", "eventno", "adverse_report", "eventno", "追踪整改挂靠事件（表空）"),
    ("adverse_tracklog", "eventno", "adverse_report", "eventno", "追踪日志挂靠事件（表空）"),
    ("adverse_tracklog", "trackid", "adverse_track", "id", "追踪日志挂靠追踪（注释'追踪表id'实证，表空）"),
    ("adverse_history", "tempdataid", "adverse_tempdata", "id", "流转历史挂靠暂存数据（当前 0 非空值）"),
    ("adverse_approvalno", "queryfactoryid", "adverse_factory", "id", "批准文号→厂家（当前 0 非空值）"),
    ("adverse_element", "eventtype", "adverse_event", "id", "表单元素按事件类型（实测 0.3333：含历史杂编码）"),
    ("adverse_event", "flowid", "adverse_flow", "id", "事件类型绑定流程（实测 0.7333：历史值杂）"),
    ("adverse_flowele", "stepcode", "adverse_stepnode", "stepcode", "节点表单元素挂靠节点（实测 0.7778）"),
    ("adverse_cosmetics", "eventno", "adverse_report", "eventno", "化妆品不良事件挂靠事件（实测 0.7647）"),
    ("adverse_sxxx", "eventno", "adverse_report", "eventno", "输血不良反应挂靠事件（实测 0/8：疑独立编号体系）"),
]
for t in ["adverse_blood", "adverse_evaluate", "adverse_fivewhy", "adverse_policy",
          "adverse_survey", "adverse_transcribing", "adverse_transcribing_log", "adverse_ycxx"]:
    CAND.append((t, "eventno", "adverse_report", "eventno", f"{t} 挂靠事件（表空 0 行，结构推断）"))
for f_t, f_c, t_t, t_c, note in CAND:
    conf = "C"
    vstat = "structural_only"
    m = ""
    if "实测" in note:
        vstat = "sample_low" if ("0.33" in note or "0/8" in note or "0.7333" in note or "0.7647" in note or "0.7778" in note) else "sample"
    RELS.append(R(f_t, f_c, t_t, t_c, conf, vstat, m, note))

# 被证伪不入库（记录在报告）：sys_user.dept_id→sys_dept.dept_id(0.0)、history.linkcode→flownode.linkno(0.0)、
# report.postid→sys_user_dept.id(0.14)、flownode.nextstepid→stepnode.id(0.07) 等以数字 id 为目标的误推

max_rel = db.scalar(text("select coalesce(max(rel_id), 0) from asset.asset_relations"))
n_rel = 0
skipped = 0
for i, r in enumerate(RELS):
    rel = AssetRelation(
        rel_id=max_rel + 1 + i, domain=SYS,
        from_table=r["from_table"], from_columns=r["from_columns"],
        to_table=r["to_table"], to_columns=r["to_columns"],
        join_condition=r["join_condition"],
        confidence=r["confidence"], validation_status=r["validation_status"],
        validation_metrics=r["validation_metrics"] or None,
        note=r["note"],
    )
    populate_endpoint_fields(db, rel)
    if db.scalar(select(AssetRelation.id).where(
            AssetRelation.relation_business_key == rel.relation_business_key)):
        skipped += 1
        continue
    db.add(rel)
    n_rel += 1
db.flush()

db.add(GovernAuditLog(
    module="tables", entity_type="asset_tables+asset_columns+asset_relations",
    entity_ref=SYS, action="import_metadata_and_relations", operator=OPERATOR,
    reason="用户提供新不良事件系统 MySQL（10.10.8.50:3306 adverse 库）并授权探索后写入资产系统（对话 2026-10-28）",
    after_data={"system": SYS, "source": SRC, "tables": report["tables"],
                "columns": report["columns"], "relations": n_rel,
                "dict_value_sample": len(dict_vals)}))
db.commit()

# 回读
rb = {
    "tables": db.scalar(text(f"select count(*) from asset.asset_tables where system_code='{SYS}'")),
    "columns": db.scalar(text(f"select count(*) from asset.asset_columns where system_code='{SYS}'")),
    "relations": db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}'")),
    "formal": db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}' and relation_layer='formal'")),
    "candidate": db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}' and relation_layer='candidate'")),
    "unresolved_endpoints": db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}' and (from_system_code is null or to_system_code is null)")),
}
print("[readback]", json.dumps(rb, ensure_ascii=False))
print("[relations]", json.dumps({"inserted": n_rel, "skipped_dup": skipped}, ensure_ascii=False))
with open("/tmp/ae_new_dict_values.json", "w", encoding="utf-8") as f:
    json.dump({"pre_verify": pre, "dict_values": dict_vals}, f, ensure_ascii=False, indent=1)
db.close()
