# -*- coding: utf-8 -*-
"""组装 XH_BIS_4.0 元数据+关系核验 JSON（供容器内导入脚本消费）。"""
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")
S = r"F:\python\数据资产\_scratch"


def load(p):
    return json.load(open(p, encoding="utf-8"))["rows"]


objs = load(S + r"\live_xh_objects.json")
cols = load(S + r"\live_xh_columns.json")
rows = {r["tname"]: r["nrows"] for r in load(S + r"\live_xh_rows.json")}
selfdesc = {r["TableName"]: r for r in load(S + r"\live_xh_selfdesc.json")}
colcfg = {}
for r in load(S + r"\live_xh_colcfg.json"):
    colcfg.setdefault(r["TableName"], {})[r["ColumnName"]] = r["ColumnCNName"]
viewdefs = {r["vname"]: r["vdef"] for r in load(S + r"\live_xh_viewdef.json")}
fks = load(S + r"\live_xh_fks.json")
dicts = load(S + r"\live_xh_dicts.json")


def note_for(tname, is_view):
    if tname.startswith("EMR_"):
        return "三甲上报视图（台账输血4表同名视图已在新库；台账现行源=旧库10.10.10.67，是否切换待用户/信息科裁定）"
    if tname == "v_ewell_blood":
        return "移动护理(ewell)血袋对接视图"
    if tname in ("v_hrp_in", "v_hrp_out", "V_blood_HRPdict", "blood_HRPdict"):
        return "HRP 对接"
    if tname.startswith("LS_"):
        return "上报口径落地表（列名=三甲规范目标字段，历史同步/输出层，勿当业务源表）"
    if tname.startswith("SM_bis"):
        return "手麻系统术中输血对接表（PAT_ID/VISIT_ID 为 HIS 键，跨系统）"
    if tname.startswith("Sys_User0701"):
        return "Sys_User 备份表（0701 日期后缀）"
    if tname.startswith("Sys_"):
        return "应用框架表（用户/权限/字典/日志/工作流）"
    if tname.startswith("Dict_"):
        return "血库字典"
    if tname.startswith(("tmp_", "temp_", "Test")):
        return "临时/测试表"
    if tname.startswith(("Xk_", "Bld_")):
        return "血库业务域（血袋/入库/盘点/退回/报废/巡检/互助献血）"
    if tname.startswith("Doc_"):
        return "临床输血申请域（业务主表）"
    if tname.startswith("Nur_"):
        return "护理取血域"
    if tname.startswith("Lis_"):
        return "检验/交叉配血域"
    if tname.startswith("Yy_"):
        return "就诊/收费域"
    if tname.startswith("BA_") or tname in ("手术操作",):
        return "病案汇总域（出院/手术，中文命名表）"
    return None


tables = []
for o in objs:
    tname = o["obj"]
    is_view = o["otype"] == "VIEW"
    sd = selfdesc.get(tname) or {}
    tcomment = o.get("tcomment")
    tcomment = None if (not tcomment or tcomment == "None") else tcomment
    cn = sd.get("CnName")
    cn = None if (not cn or cn == "None") else cn
    tables.append({
        "tname": tname, "ttype": "V" if is_view else "U",
        "tcomment": tcomment, "cn": cn,
        "trows": int(rows.get(tname, 0)) if not is_view else None,
        "note": note_for(tname, is_view),
    })

columns = []
for c in cols:
    cname = c["cname"]
    cn = colcfg.get(c["tname"], {}).get(cname)
    cc = c.get("ccomment")
    cc = None if (not cc or cc == "None") else cc
    mlen = c["mlen"]
    mlen = None if mlen in ("-1", None) else int(mlen)
    columns.append({
        "tname": c["tname"], "pos": int(c["pos"]), "cname": cname,
        "dtype": c["dtype"], "mlen": mlen,
        "nullable": "Y" if c["nullable"] == "True" else "N",
        "ccomment": cc, "cn": cn,
    })

# 关系核验结果（2026-10-28 live COUNT DISTINCT）
V = {
 "Doc_ApplyItems.AppId->Doc_ApplySheet.AppId": (2087, 2095, 0.9962),
 "Xk_BloodBag.AppId->Doc_ApplySheet.AppId": (1264, 1264, 1.0),
 "Xk_BloodBag.BloodBreedId->Dict_BloodBreed.Id": (6, 6, 1.0),
 "Xk_BloodBag.BloodBreedDetailsId->Dict_BloodBreedDetails.Id": (23, 23, 1.0),
 "Xk_BloodBag.EntryId->Xk_BloodEntry.EntryId": (187, 188, 0.9947),
 "Xk_BloodBag.TakeId->Nur_BloodTakeSheet.TakeId": (1418, 1419, 0.9993),
 "Xk_BloodBag.ReacId->Xk_UnusualReaction.ReacId": (3, 3, 1.0),
 "Xk_BloodBag.ReturnId->Xk_BloodReturn.ReturnId": (7, 7, 1.0),
 "Xk_BloodBag.ScrapId->Xk_BloodScrap.ScrapId": (9, 9, 1.0),
 "Doc_ApplySheet.DeptCode->Sys_Department.DepartmentCode": (59, 59, 1.0),
 "Doc_ApplySheet.HigDocCode->Sys_User.UserName": (74, 74, 1.0),
 "Lis_CrossConfig.BgId->Xk_BloodBag.BgId": (2423, 2424, 0.9996),
 "Xk_UnusualReaction.AppId->Doc_ApplySheet.AppId": (3, 3, 1.0),
 "Lis_ResultRef.AppId->Doc_ApplySheet.AppId": (2087, 2095, 0.9962),
 "Xk_PatrolRecord.AppId->Doc_ApplySheet.AppId": (1270, 1270, 1.0),
 "Xk_PatrolRecord.BgId->Xk_BloodBag.BgId": (2414, 2415, 0.9996),
 "Nur_BloodTakeSheet.AppId->Doc_ApplySheet.AppId": (1262, 1262, 1.0),
 "Doc_ApplySheet.VisitNo->Yy_MedRecords.VisitNo": (739, 739, 1.0),
 "Doc_ApplySheet.HospNo->Yy_MedRecords.HospNo": (667, 667, 1.0),
 "LS_useBlood.APPLY_NUM->LS_apply.APPLY_NUMBER": (15538, 15538, 1.0),
 "LS_applyItem.APPLY_NUMBER->LS_apply.APPLY_NUMBER": (26079, 26079, 1.0),
}

# (from_t, from_c, to_t, to_c, conf, vstat, note, join)
RELS = [
 ("Xk_BloodBag", "AppId", "Doc_ApplySheet", "AppId", "A", "verified", "血袋→申请单（EMR_TRANSFUSION_RECORD/v_ewell_blood 视图在用 INNER JOIN）", None),
 ("Doc_ApplyItems", "AppId", "Doc_ApplySheet", "AppId", "B", "verified", "申请明细→申请主表（EMR_BLOOD_APPLY_REPORT_ITEM 视图在用）", None),
 ("Xk_BloodBag", "BloodBreedId", "Dict_BloodBreed", "Id", "A", "verified", "血袋→血品种字典（EMR_TRANSFUSION/DESTROY 视图在用）", None),
 ("Xk_BloodBag", "BloodBreedDetailsId", "Dict_BloodBreedDetails", "Id", "B", "verified", "血袋→血品种细类字典", None),
 ("Doc_ApplySheet", "DeptCode", "Sys_Department", "DepartmentCode", "A", "verified", "申请单→科室（EMR_TRANSFUSION_RECORD 视图在用）", None),
 ("Doc_ApplySheet", "HigDocCode", "Sys_User", "UserName", "A", "verified", "申请单→审核医师（EMR_BLOOD_APPLY_REPORT 视图在用，按 UserName 账号关联）", None),
 ("Doc_ApplySheet", "VisitNo", "Yy_MedRecords", "VisitNo", "A", "verified", "申请单→就诊记录（v_ewell_blood 视图在用；患者上下文）", None),
 ("Doc_ApplySheet", "HospNo", "Yy_MedRecords", "HospNo", "B", "verified", "申请单→就诊记录（住院号备选键）", None),
 ("Lis_CrossConfig", "BgId", "Xk_BloodBag", "BgId", "B", "verified", "交叉配血→血袋（EMR_TRANSFUSION_RECORD 视图在用，BgId+AppId 双键）", "Lis_CrossConfig.BgId = Xk_BloodBag.BgId AND Lis_CrossConfig.AppId = Xk_BloodBag.AppId"),
 ("Xk_UnusualReaction", "AppId", "Doc_ApplySheet", "AppId", "A", "verified", "输血不良反应→申请单（EMR_TRANSFUSION_RECORD 视图在用，IsBelong='是'）", None),
 ("Lis_ResultRef", "AppId", "Doc_ApplySheet", "AppId", "B", "verified", "检验结果引用→申请单（申请单类型行 PIVOT 取输血前八项；视图在用）", "Lis_ResultRef.AppId = Doc_ApplySheet.AppId AND Lis_ResultRef.Type = '申请单'"),
 ("Xk_BloodBag", "EntryId", "Xk_BloodEntry", "EntryId", "B", "verified", "血袋→入库单", None),
 ("Xk_BloodBag", "TakeId", "Nur_BloodTakeSheet", "TakeId", "B", "verified", "血袋→护理取血单", None),
 ("Xk_BloodBag", "ReacId", "Xk_UnusualReaction", "ReacId", "B", "verified", "血袋→不良反应（与 AppId 关系并存）", None),
 ("Xk_BloodBag", "ReturnId", "Xk_BloodReturn", "ReturnId", "B", "verified", "血袋→退血单", None),
 ("Xk_BloodBag", "ScrapId", "Xk_BloodScrap", "ScrapId", "B", "verified", "血袋→报废单", None),
 ("Xk_PatrolRecord", "AppId", "Doc_ApplySheet", "AppId", "B", "verified", "血袋巡检→申请单", None),
 ("Xk_PatrolRecord", "BgId", "Xk_BloodBag", "BgId", "B", "verified", "血袋巡检→血袋", None),
 ("Nur_BloodTakeSheet", "AppId", "Doc_ApplySheet", "AppId", "B", "verified", "护理取血单→申请单", None),
 ("LS_useBlood", "APPLY_NUM", "LS_apply", "APPLY_NUMBER", "B", "verified", "上报落地表内部：用血→申请（勿当业务源）", None),
 ("LS_applyItem", "APPLY_NUMBER", "LS_apply", "APPLY_NUMBER", "B", "verified", "上报落地表内部：明细→申请（勿当业务源）", None),
 ("Doc_ApplyItems", "BloodBreedId", "Dict_BloodBreed", "Id", "C", "structural_only", "申请明细→血品种字典（ITEM 视图 CASE 映射用）", None),
 ("Xk_BloodBag", "SelfAppId", "Doc_ApplySheet", "AppId", "C", "structural_only", "自体血血袋→自身申请单（SelfBloodFlag 自体血场景）", None),
 ("SM_bis_blood_infusion", "PAT_ID", "Yy_MedRecords", "HospNo", "C", "structural_only", "手麻术中输血对接表→就诊（PAT_ID/VISIT_ID 为 HIS 键，跨系统待核）", None),
]

meta = {
    "system_code": "TRANSFUSION_NEW",
    "source_code": "bloodnew_sqlserver_10_10_8_7",
    "schema": "XH_BIS_4.0.dbo",
    "tables": tables,
    "columns": columns,
    "viewdefs": viewdefs,
    "fks": fks,
    "dict_values": dicts,
    "relations": [
        {"from_table": f"XH_BIS_4.0.dbo.{r[0]}", "from_columns": r[1],
         "to_table": f"XH_BIS_4.0.dbo.{r[2]}", "to_columns": r[3],
         "join_condition": r[7] or f"{r[0]}.{r[1]} = {r[2]}.{r[3]}",
         "confidence": r[4], "validation_status": r[5], "note": r[6],
         "metrics_key": f"{r[0]}.{r[1]}->{r[2]}.{r[3]}"}
        for r in RELS
    ],
    "verification": {k: {"distinct_vals": v[1], "matched": v[0], "rate": v[2]} for k, v in V.items()},
}
out = S + r"\xh40_metadata.json"
with open(out, "w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False)
print("tables:", len(tables), "columns:", len(columns), "relations:", len(meta["relations"]))
print("->", out)
