# -*- coding: utf-8 -*-
# 218号资产配套：组装三甲台账77项视图结构资产包（输入=_scratch/下的live拉取件+平台列导出+159/189本地资产）。
# 运行前先按 开发起步包/218_三甲上报视图结构资产包_20261028.md 的证据清单备齐输入；输出覆盖218三件套。
# -*- coding: utf-8 -*-
"""组装 218_三甲上报视图结构资产包（主 JSON + DDL JSON + 覆盖矩阵 CSV）。"""
import csv
import json
import sys
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8")
BASE = r"F:\python\数据资产"
S = BASE + r"\_scratch"
OUT = BASE + r"\开发起步包"
R189 = OUT + r"\output_r189\r189-20261015-upload-audit"
GEN = r"\daily_t1_20261015\python_datax_execution_20261019\2026补齐与T加1接续_20261022"

GEN_AT = "2026-10-28"
LIVE_ODS_DATE = "2026-10-28（活源，经平台受控连接器只读拉取）"
PLATFORM_DATE = "2026-10-28（平台元数据库 asset.asset_columns 只读查询）"


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


# ---------- 1) 台账基座（77项冻结清单：台账xlsx sha + 规范 sha + 行映射） ----------
frozen = load(R189 + r"\all_views_review_20261019\本轮77项冻结清单.json")
b01 = load(R189 + GEN + r"\B01_77项任务运行配置_v1.3候选.json")
b01_by_table = {it["canonical_table"]: it for it in b01["items"]}

# 台账 Excel 人工字段（行号 → 完成情况/进度/备注/数据来源；来自本次会话读取的 xlsx）
LEDGER_XLSX = {
    2: ("完成", "完成抽取", "", "数据中心 10.10.8.216:1521/orcl"),
    3: ("完成", "待抽取", "", None),
    4: ("完成", "完成抽取", "入院诊断医院不填写数据量很少", None),
    6: ("完成", "完成抽取", "", None),
    7: ("完成", "完成抽取", "部分药品编码为空已经屏蔽无法上传", None),
    10: ("完成", "完成抽取", "", None),
    11: ("完成", "完成抽取", "药品与收费项目对照崔忠丽", None),
    17: ("完成", "完成抽取", "", None),
    18: ("完成", "", "23年10月份新上线的瑞美，23年之前取的数据中心中的检验报告", "数据中心 10.10.8.216:1521/orcl、瑞美 10.10.10.73"),
    22: ("完成", "", "pacs2021年7月份使用，超声2022年下半年启用，之前均无数据", "HIS系统 10.10.10.15/his"),
    23: ("完成", "完成", "", "体检系统"),
    31: ("完成", "", "", "输血系统"),
    35: ("完成", "完成抽取", "规范2.8.4物理表名=EMR_BLOOD_DESTROY_RECORD（回收/销毁同表）；2025全年已抽5,786行", None),
    36: ("完成", "完成抽取", "", "数据中心 10.10.8.216:1521/orcl"),
    43: ("完成", "完成抽取", "只有21条数据无其他数据", None),
    44: ("完成", "完成抽取", "", None),
    51: ("完成", "完成", "", None),
    52: ("带抽取", "", "", "移动护理"),
    59: ("带抽取", "", "", None),
    60: ("带抽取", "", "", None),
    61: ("待抽取", "需要具体到患者由HIS提供", "", "数据中心 10.10.8.216:1521/orcl"),
    62: ("未使用无法提供", "未使用无法提供", "", None),
    73: ("", "", "", "数据中心 移动护理"),
    74: ("完成", "待核查", "需要值域对照", "病理系统"),
    75: ("完成", "待核查", "需要值域对照", None),
    76: ("完成", "", "", "院感"),
    77: ("完成", "", "", "HRP 10.10.10.23:1521/hrpdb"),
    78: ("完成", "", "无住院次和患者ID，需要再前置机进行更新", "不良事件系统"),
}

# ---------- 2) 活源结构 ----------
ods_cols = load(S + r"\live_ods_columns.json")["rows"]
ods_status = {r["OBJ"]: r["STATUS"] for r in load(S + r"\live_ods_status.json")["rows"]}
ods_ddl_pieces = load(S + r"\live_ods_ddl.json")["rows"]
ddl_by_view = defaultdict(list)
for r in ods_ddl_pieces:
    ddl_by_view[r["OBJ"]].append((int(r["PIECE"]), r["DDL_PIECE"]))

infection_rows = load(S + r"\live_infection.json")["rows"]
hrp_rows = load(S + r"\live_hrp.json")["rows"]

# 平台列（925 行）
plat_cols = defaultdict(list)
with open(S + r"\platform_columns.txt", encoding="utf-8") as f:
    for line in f:
        parts = line.rstrip("\n").split("|")
        if len(parts) != 8:
            continue
        sysc, schema, tab, cid, cname, dtype, clen, nul = parts
        plat_cols[(sysc, schema, tab.upper())].append(
            {"pos": int(cid), "name": cname, "type": dtype, "len": clen, "nullable": nul}
        )

# 冻结件（t1 投影引用）
FREEZE_FILES = [
    ("批1_病理感染HRP不良", R189 + GEN + r"\扩表冻结件_批1_病理感染HRP不良_v5_20261024.json"),
    ("批2_体检影像", R189 + GEN + r"\扩表冻结件_批2_体检影像_v2_20261025.json"),
    ("批4_护理8表", R189 + GEN + r"\扩表冻结件_批4_护理8表_v1_20261025.json"),
    ("批5_ODS首波", R189 + GEN + r"\扩表冻结件_批5_ODS首波_v3_20261025.json"),
    ("批6_ODS二波", R189 + GEN + r"\扩表冻结件_批6_ODS二波_v1_20261026.json"),
    ("批7_ODS二波", R189 + GEN + r"\扩表冻结件_批7_ODS二波_v5_20261026.json"),
    ("批8_ODS二波", R189 + GEN + r"\扩表冻结件_批8_ODS二波_v1_20261027.json"),
    ("首组四表", R189 + GEN + r"\A01_首组运行配置冻结_v2候选_20261022.json"),
]
freeze_proj = {}  # canonical_table -> 投影信息
freeze_meta = []
for label, path in FREEZE_FILES:
    try:
        d = load(path)
    except FileNotFoundError:
        continue
    tabs = d.get("tables") or {}
    if not isinstance(tabs, dict):
        continue
    freeze_meta.append({"label": label, "file": path.replace(BASE + "\\", ""), "frozen_at": d.get("frozen_at"), "config_fingerprint": d.get("config_fingerprint")})
    for t, v in tabs.items():
        proj = v.get("projection") or []
        if proj:
            freeze_proj[t] = {
                "freeze_label": label,
                "frozen_at": d.get("frozen_at"),
                "source_object": (v.get("source") or {}).get("object"),
                "object_sha256": (v.get("source") or {}).get("object_sha256"),
                "anchor": (v.get("anchor") or {}).get("column"),
                "projection_count": len(proj),
                "file": path.replace(BASE + "\\", ""),
            }

# ---------- 3) 视图对象表 ----------
views = {}

def add_view(key, source_db, system_code, schema, obj, columns, structure_source, platform_covered, status=None, note=None, dialect="oracle"):
    views[key] = {
        "source_db": source_db,
        "platform_system_code": system_code,
        "schema": schema,
        "object": obj,
        "dialect": dialect,
        "object_status": status,
        "column_count": len(columns),
        "columns": columns,
        "structure_source": structure_source,
        "platform_metadata_covered": platform_covered,
        "note": note,
    }

# ODS 52 对象（活源）
ods_by_view = defaultdict(list)
for r in ods_cols:
    ods_by_view[r["OBJ"]].append(
        {"pos": int(r["POS"]), "name": r["COLUMN_NAME"], "type": r["DATA_TYPE"], "len": r["LEN"], "nullable": r["NULLABLE"]}
    )
for obj, cols in sorted(ods_by_view.items()):
    note = None
    if obj.endswith("_TEST"):
        note = "检验族ODS侧历史_TEST视图（2023-10起瑞美为新源）；今日实测状态见 object_status"
    add_view(f"ODS/{obj}", "ODS 10.10.8.216:1521/orcl", "DATA_CENTER", "ODS", obj,
             sorted(cols, key=lambda c: c["pos"]), LIVE_ODS_DATE, False, status=ods_status.get(obj), note=note)

# 平台 19 视图
for (sysc, schema, tab), cols in sorted(plat_cols.items()):
    srcdb = {
        "LIS_SOURCE": "瑞美LIS 10.10.10.73:1433 RMCLOUDILIS7",
        "PHYSICAL_EXAM": "体检 10.10.9.96:1433 jzcis（mssql）",
        "PATHOLOGY": "病理 10.10.9.41:1433 pitaya（mssql）",
        "MOBILE_NURSING": "移动护理 10.10.10.125:1521 LUNA_MCS_SDSEY",
        "HIS": "HISUSER 10.10.10.15:1521",
    }[sysc]
    dialect = "sqlserver" if sysc in ("LIS_SOURCE", "PHYSICAL_EXAM", "PATHOLOGY") else "oracle"
    note = None
    if sysc == "PHYSICAL_EXAM":
        note = "体检库对象名为小写 v_ 前缀（CI 排序规则坑，批2预核实证）；PHYSICAL_REPORT 的 START/END_DTIME 源为 'yyyyMMdd HHmmss' 字符串需 CASE+CONVERT"
    if sysc == "HIS" and tab == "V_EMR_EXAM_IMAGE_REP":
        note = "131列宽表；目标仅 ORDER_NAME 可空缺列（批2冻结置 NULL AS ORDER_NAME）"
    add_view(f"{sysc}/{tab}", srcdb, sysc, schema, tab,
             sorted(cols, key=lambda c: c["pos"]), PLATFORM_DATE, True, dialect=dialect, note=note)

# 院感（活源今日）
inf_cols = [{"pos": int(r["POS"]), "name": r["COLUMN_NAME"], "type": r["DATA_TYPE"], "len": r["LEN"], "nullable": r["NULLABLE"]} for r in infection_rows]
add_view("INFECTION_NIS5/EMR_INFECTION_INFORMATION_REGISTER", "院感NIS5 10.10.9.45:1521/orcl", "INFECTION_SURVEILLANCE",
         "C##FXPT", "EMR_INFECTION_INFORMATION_REGISTER", inf_cols, LIVE_ODS_DATE, False,
         note="台账唯一非视图命名的院感登记对象（表/视图以源为准）；平台 asset_tables 有行、列未采")

# HRP（活源今日）
hrp_cols = [{"pos": int(r["POS"]), "name": r["COLUMN_NAME"], "type": r["DATA_TYPE"], "len": r["LEN"], "nullable": r["NULLABLE"]} for r in hrp_rows]
add_view("HRP/EMR_HOS_PRACTITIONER", "HRP 10.10.10.23:1521 HRPSEY656", "HRP",
         "HRPSEY656", "EMR_HOS_PRACTITIONER", hrp_cols, LIVE_ODS_DATE, False,
         note="批1 B端工单：视图未暴露 MODIFIEDTIME（锚点=底表 CREATIONTIME CHAR(19)），只捕新增漏变更，待源端补列")

# 不良（批1 v5 冻结投影；今日 I_S.columns 权限不可见）
adv = freeze_proj.get("EMR_ADVERSE_EVENT") or {}
add_view("ADVERSE_EVENT/v_emr_adverse_event_final", "不良事件 10.10.10.50:3306 mas（mysql）", "ADVERSE_EVENT",
         "mas", "v_emr_adverse_event_final", [], f"批1冻结件投影 {adv.get('frozen_at','')}（今日活源 information_schema.columns 对视图列不可见=账号权限特性，SELECT 可用）", False,
         note="台账备注：无住院次和患者ID，需在前置机更新；I_S 查询注意 pymysql % 占位符坑与旧版无 MAX_EXECUTION_TIME")

# 血透（受阻）
add_view("HEMODIALYSIS/v_EMR_BLOOD_DIALY_*", "血透 10.10.8.87:5432/dialysis（备用库，pg）", "HEMODIALYSIS",
         "public", "v_EMR_BLOOD_DIALY_RECORD/DETAIL/ORDER", [], "BLOCKED：真实临床库=10.10.8.87 备库，平台未注册该连接器（凭据文件 dialysis_standby_postgresql_10_10_8_87.readonly 已在容器）；10.10.10.88 为应用库（今日实测 dialysis/dialysis0108/dialysis0111 三库均无 V_EMR 对象）", False,
         note="B01 v1.3 明确 host=10.10.8.87 SOURCE_READY_EXTRACT_PENDING；平台 asset_tables 的 public/EMR_BLOOD_DIALY_* 三行来自早期采集，列空", dialect="postgresql")

# 旧输血（159 快照 BIS 3 视图 + ERM 血袋回收受阻）
_bloodold = load(BASE + r"\开发起步包\数据资产_七系统源端资产包\snapshots\bloodold_snapshot.json")
_bo_by_view = defaultdict(list)
for c in _bloodold.get("columns", []):
    t = (c.get("table_name") or c.get("table") or "").upper()
    if t in ("V_EMR_BLOOD_APPLY_REPORT", "V_EMR_BLOOD_APPLY_REPORT_ITEM", "V_EMR_TRANSFUSION_RECORD"):
        _bo_by_view[t].append(
            {"pos": int(c.get("column_id") or c.get("position") or 0), "name": c.get("column_name"),
             "type": c.get("data_type"), "len": c.get("data_length"), "nullable": c.get("nullable")}
        )
_bo_src = f"159七系统源端资产包 bloodold_snapshot（采集 {_bloodold.get('collected_at','')[:10]}，owner=BIS）"
for t, cols in _bo_by_view.items():
    add_view(f"BLOOD_OLD/{t}", "旧输血 10.10.10.67:1521/ORCLBIS BIS", None, "BIS", t,
             sorted(cols, key=lambda x: x["pos"]), _bo_src, False,
             note="旧库数据停更于3-7月（批2工单T-B02-2）；列结构为 2026-08-27 快照，非当日活源")
add_view("BLOOD_OLD/V_EMR_BLOOD_DESTROY_RECORD", "旧输血 10.10.10.67:1521/ORCLBIS ERM", None,
         "ERM", "V_EMR_BLOOD_DESTROY_RECORD", [],
         "BLOCKED：159 快照只覆盖 BIS owner，ERM 库未采；10.10.10.67 未注册平台数据源（凭据文件 bloodold_oracle_10_10_10_67.readonly 已在容器）；血袋回收 2025 已抽 5,786 行经 8.53 管道（ERM）", False,
         note="台账备注：规范2.8.4物理表名=EMR_BLOOD_DESTROY_RECORD（回收/销毁同表）")

# ---------- 4) 逐项坑位 ----------
PITFALLS = {
    "EMR_ADMISSION_RECORD": ["103列宽表；同键双行仅 SIGNATURE_DATE 异（医师重签名不去重）会防御性隔离（批5 T-B05-3）"],
    "EMR_ADMISSION_RECORD_EXAM": ["去父=派生 B01 输入置空 R01（批8 T-B08-1 留证）；父表 T-B05-3 未收口前影响子表"],
    "EMR_DISCHARGE_RECORD_DIAGNOSIS": ["ODS 侧同名视图今日实测 INVALID（批6 T-B06-1 判源视图缺失）；前置机 HOS_ODS 有同名 62 列对象（205采集）；写视图前先与信息科确认重建口径"],
    "EMR_DOC_ORDER_DRUG": ["DRUG_FREQUENCY_CODE 隐式别名（无 as）正则盲区（批8核因）；部分药品编码为空已屏蔽"],
    "EMR_OUTPATIENT_RECIPE_ITEM": ["OR_ID 100% 孤儿（已知严重数据问题）；原 CREATED_AT/CANCEL_TIME 100% 空，2026-10-20 用户已改 DATETIME 口径（presc_date）"],
    "EMR_OUT_FEE_INFO_CHILD": ["费用视图 2026-10-20 修改过（08 快照 DDL 过期首例）；VISIT_DATE 隐式别名盲区同族"],
    "EMR_OUT_FEE_INFO_MAIN": ["VISIT_DATE 隐式别名（b.visit_date 无 as）+双层视图=08快照DDL过期（批8核因，活源 DDL 以本包 218 DDL 件为准）"],
    "EMR_IN_FEE_INFO_CHILD": ["窗行 6 万+ 会触发 keyset 跨页（批8实证）；曾 2025 窗 0 行=视图时间窗未含 2025（信息科扩窗后恢复）"],
    "EMR_INSPECTION": ["2023-10 起新源=瑞美 10.10.10.73 RMCLOUDILIS7.dbo；ODS 的 _TEST 视图为历史源（IMAGE/ALLERGY_TEST 今日实测 INVALID，INSPECTION/ITEM_TEST 现 VALID）；瑞美凭据 2026-10-16 实测失效待换号"],
    "EMR_EXAM_IMAGE_REP": ["HISUSER 源；pacs 2021-07 启用、超声 2022 下半年启用，之前无数据；ORDER_NAME 源无（冻结置 NULL）"],
    "EMR_PHYSICAL_REPORT": ["体检库对象=小写 v_EMR_PHYSICAL_REPORT（mssql CI 排序规则会把大写 V_ 误判存在）；START/END_DTIME='yyyyMMdd HHmmss' 字符串需 CASE LIKE+CONVERT 表达式防脏值炸窗（批2）"],
    "EMR_ICH": ["201列宽表；死亡三字段 2025-05-01 分段；离院方式 4=非医嘱离院 5=死亡（勿用 COMM.DISCHARGE_DISPOSITION_DICT）"],
    "EMR_MEDICAL_RECORD_INFO": ["MED_NOTE 源侧 CLOB 暂存能力缺口（批5 T-B05-2，477/80357 行超4000字节无配置级无损路径）"],
    "EMR_HOS_DND_RECORD": ["1 行缺必填 ATTENDING_PHYSICIAN_NAME 整窗隔离先例（批7 T-B07-4）；视图重 FETCH_TIMEOUT 风险（批7 T-B07-3 同族）"],
    "EMR_OPERA_RECORD": ["capture FETCH_TIMEOUT（批6 T-B06-2）：COUNT 48 行快但 62 列全投影 3 试 10 分钟超时，源端优化后补跑"],
    "EMR_ADMISSION_DEAD_RECORD_TF": ["52列视图重：零行窗直查 24-29s、capture FETCH_TIMEOUT（批7 T-B07-3）；SIGSEGV=oracledb thick 超时中断竞态"],
    "EMR_HOS_SAVE_RECORD": ["ODS 视图今日实测 INVALID（台账标完成；写视图前先查源）"],
    "EMR_INFOR_SPEC_EXAM_TREAT": ["ODS 视图今日实测 INVALID（台账标完成；写视图前先查源）"],
    "EMR_NURSING_ASSESSMENT": ["双源：ODS v_emr_nursing_assessment 今日实测 INVALID + 移动护理 v_EMR_NURSING_ASSESSMENT（平台20列，COUNT 超时工单 T-B04-1）；移动护理源为准"],
    "EMR_OPERATION_NURSING": ["ODS 侧视图 VALID（移动护理库无此表，台账数据库列写 ODS 正确）"],
    "EMR_CONSUMABLES": ["缺 DEPT_NAME 隔离先例（批8 T-B08-4，源数据质量）"],
    "EMR_OUTPATIENT_DIAG": ["同键多行 DOCTOR_ID_NUM/DOCTOR_NAME 差异 26 组 53 行（批8 T-B08-5，源视图不去重）；台账数据库列虽留空但对象在 ODS"],
    "EMR_PATHOLOGY_REPORT": ["台账标注需要值域对照；对象名无 V_ 前缀（dbo.EMR_PATHOLOGY_REPORT）"],
    "EMR_MOLECULAR_PATHOLOGY_REPORT": ["台账标注需要值域对照；对象名无 V_ 前缀"],
    "EMR_HOS_PRACTITIONER_INFORMATION": ["HRP 视图未暴露 MODIFIEDTIME：锚点=底表 CREATIONTIME CHAR(19)，只捕新增漏变更（批1 B端工单待源端改视图）"],
    "EMR_ADVERSE_EVENT": ["无住院次与患者ID（台账备注，需前置机更新）；information_schema.columns 对视图不可见（账号权限，今日实测）"],
    "EMR_BLOOD_DIALY_RECORD": ["真实源=10.10.8.87 备库（未注册连接器）；2025 年 12,059 行迁移脏数据已于 2026-10-15 授权清理并闪回留证"],
    "EMR_BLOOD_APPLY_REPORT": ["旧输血库 10.10.10.67 未注册平台连接器；数据停更 3-7 月；新库凭据失效（批2 T-B02-2）"],
    "EMR_REFERRAL_HOS_RECORD": ["SURGERY_START_DATE 源为 NLS DD-MON-YY 中文月形态（批7 活源实测，写视图需三分支幂等 TO_DATE 模板）"],
    "EMR_HOS_PREOP_DISCUSS": ["TO_CHAR/TO_DATE 类列表达式须两遍幂等（批7 嵌套投影约束：第二遍对 DATE 隐式 NLS 串不匹配→ELSE NULL，OPN 六列整窗隔离实证）"],
    "EMR_RECIPE_ITEM": ["VISIT_DATE 真缺口（可空→NULL 投影）+OR_ID 盲区恒等投影（批7）"],
    "EMR_IN_FEE_INFO_MAIN": ["DISCHARGE_DATE_TIME 隐式别名盲区（批6核因：08快照DDL过期+活源 pv.discharge_date_time 无 as）"],
    "EMR_CRITICALLY_ILL_NURS": ["移动护理源；目标 SYSTEM_TIME 列型混存风险见批6 T-B06-3（新写者 NLS 有损串）"],
    "EMR_IN_OUT_AMOUNT": ["2376万行最大护理表（批4）；当日窗单片可捕完"],
}

GLOBAL_PITFALLS = [
    "SYSTEM_TIME 是视图里 sysdate 生成的查询时刻值，绝不能当抽取窗口列（费用主表曾因此无法抽取）。",
    "值域映射统一经 CDA.CDA_DICTIONARY（院内码→国标码）nvl 子查询模式；固定机构字段 ORG_CODE='49557032X'、ORG_NAME='山东省第二人民医院'、DISTRICT_CODE='370104'；ID='49557032X'||'|'||patient_id||'|'||visit_id。",
    "写/改 V_EMR 视图时的列表达式必须两遍幂等（渲染 SQL 嵌套两遍投影，TO_DATE/TO_CHAR 类 CASE 第二遍对 DATE 隐式 NLS 串会失配→ELSE NULL；批7 OPN 六列整窗隔离实证）。三分支模板=str正则→TO_DATE/NLS串正则→CAST AS DATE 透传→ELSE NULL。",
    "时间窗口一律用业务时间列开月窗；目标表缺业务时间列时加列属 DDL 须用户逐例授权。",
    "检验族（INSPECTION×4）2023-10 起源=瑞美 LIS（10.10.10.73 RMCLOUDILIS7.dbo，凭据 2026-10-16 实测失效待换号）；ODS 侧 _TEST 视图仅历史。",
    "ODS 只读白天例外（2026-10-21 用户确认）；HIS 等业务源库白天 live 须单独批准；大表（LAB_RESULT 等）先业务键+时间窗收窄。",
    "禁止为绕过写入错误擅自替值（'-'、NULL、SYSDATE、0）；必须修视图、修结构或报用户裁定。",
    "患者敏感字段（姓名/身份证/电话/地址）进 AI/日志/报告前脱敏。",
    "元数据优先级：本包 218 活源结构（2026-10-28）> 平台 asset_columns > 08 快照（2026-07-02，已知多视图过期）> 手头旧文档。",
]

# ---------- 5) 组装 ledger ----------
SOURCE_DB_OF_GROUP = {
    "ods": ("ODS 10.10.8.216:1521/orcl", "DATA_CENTER", "ods_8_216"),
    "lis": ("瑞美LIS 10.10.10.73:1433 RMCLOUDILIS7", "LIS_SOURCE", "lis_sqlserver_10_10_10_73"),
    "his": ("HISUSER 10.10.10.15:1521/his", "HIS", "his_source_10_10_10_15"),
    "physical": ("体检 10.10.9.96:1433 jzcis", "PHYSICAL_EXAM", "physical_exam_sqlserver_10_10_10_96"),
    "blood": ("旧输血 10.10.10.67:1521/ORCLBIS", None, None),
    "nursing": ("移动护理 10.10.10.125:1521 LUNA_MCS_SDSEY", "MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125"),
    "dialysis": ("血透 10.10.8.87:5432/dialysis（备库）", "HEMODIALYSIS", None),
    "pathology": ("病理 10.10.9.41:1433 pitaya", "PATHOLOGY", "pathology_sqlserver_10_10_9_41"),
    "infection": ("院感 10.10.9.45:1521/orcl", "INFECTION_SURVEILLANCE", "infection_10_10_9_45"),
    "hrp": ("HRP 10.10.10.23:1521 HRPSEY656", "HRP", "hrp_10_10_10_23"),
    "adverse": ("不良事件 10.10.10.50:3306 mas", "ADVERSE_EVENT", "adverse_event_10_10_10_50"),
}

# 冻结清单 item → 源组（objects 前缀）
def group_of(item):
    objid = (item.get("objects") or [""])[0]
    return objid.split("__")[0] if "__" in objid else "ods"

import re as _re

def view_key_for(item):
    """把台账项映射到 views 键。"""
    wv = (item.get("workbook_view") or "").strip()
    g = group_of(item)
    if g == "lis":
        # 台账写法：瑞美：rmcloudilis7.dbo.v_x 数据中心：V_x_TEST（含换行）
        names = [n.strip().upper().split(".")[-1] for n in _re.split(r"[\n：:]", wv) if "V_EMR" in n.upper()]
        keys = [f"LIS_SOURCE/{n}" for n in names if not n.endswith("_TEST")]
        keys += [f"ODS/{n}" for n in names if n.endswith("_TEST")]
        return keys
    if g == "ods":
        cand = wv.split("：")[-1].strip().upper()
        return [f"ODS/{cand}"] if cand.startswith("V_") or cand.startswith("EMR_") else []
    if g == "his":
        return [f"HIS/{wv.upper()}"]
    if g == "physical":
        return [f"PHYSICAL_EXAM/{wv.upper()}"]
    if g == "pathology":
        return [f"PATHOLOGY/{wv.upper()}"]
    if g == "nursing":
        return [f"MOBILE_NURSING/{wv.upper()}"]
    if g == "infection":
        return ["INFECTION_NIS5/EMR_INFECTION_INFORMATION_REGISTER"]
    if g == "hrp":
        return ["HRP/EMR_HOS_PRACTITIONER"]
    if g == "adverse":
        return ["ADVERSE_EVENT/v_emr_adverse_event_final"]
    if g == "dialysis":
        return ["HEMODIALYSIS/v_EMR_BLOOD_DIALY_*"]
    if g == "blood":
        return {
            "EMR_BLOOD_APPLY_REPORT": ["BLOOD_OLD/V_EMR_BLOOD_APPLY_REPORT"],
            "EMR_BLOOD_APPLY_REPORT_ITEM": ["BLOOD_OLD/V_EMR_BLOOD_APPLY_REPORT_ITEM"],
            "EMR_TRANSFUSION_RECORD": ["BLOOD_OLD/V_EMR_TRANSFUSION_RECORD"],
            "EMR_BLOOD_DESTROY_RECORD": ["BLOOD_OLD/V_EMR_BLOOD_DESTROY_RECORD"],
        }.get(item.get("table"), [])
    return []

ledger = []
for it in frozen["items"]:
    row = it["workbook_row"]
    st = LEDGER_XLSX.get(row, ("", "", "", None))
    g = group_of(it)
    dbinfo = SOURCE_DB_OF_GROUP.get(g, ("?", None, None))
    keys = view_key_for(it)
    b01it = b01_by_table.get(it["table"]) or {}
    cand = (b01it.get("source_candidates") or [{}])[0]
    entry = {
        "ledger_row": row,
        "name": it.get("name"),
        "target_table": it.get("table"),
        "spec_definition_ids": it.get("spec_definition_ids"),
        "ledger_view": it.get("workbook_view"),
        "ledger_database": it.get("workbook_database"),
        "ledger_status": st[0] or None,
        "ledger_progress": st[1] or None,
        "ledger_note": st[2] or None,
        "source_group": g,
        "source_db": dbinfo[0],
        "platform_system_code": dbinfo[1],
        "connector_source_code": dbinfo[2],
        "binding": {
            "host": cand.get("host"),
            "port": cand.get("port"),
            "owner_hint": cand.get("owner_hint"),
            "object_name_candidates": cand.get("object_name_candidates"),
            "from": "B01_77项任务运行配置_v1.3候选.json",
        },
        "structure_refs": keys,
        "t1_freeze": freeze_proj.get(it["table"]),
        "pitfalls": PITFALLS.get(it["table"], []),
    }
    # 特例：量表评估双源 / 检验族双源 / 手术护理
    if it["table"] == "EMR_NURSING_ASSESSMENT":
        entry["structure_refs"] = ["ODS/V_EMR_NURSING_ASSESSMENT", "MOBILE_NURSING/V_EMR_NURSING_ASSESSMENT"]
        entry["pitfalls"] = PITFALLS["EMR_NURSING_ASSESSMENT"]
    if it["table"] == "EMR_OPERATION_NURSING":
        entry["structure_refs"] = ["ODS/V_EMR_OPERATION_NURSING"]
    ledger.append(entry)

# ---------- 6) 输出 ----------
main = {
    "meta": {
        "asset": "218_三甲上报视图结构资产包",
        "generated_at": GEN_AT + "（ZCode 会话）",
        "purpose": "三甲复审上报 77 项台账视图的物理对象、现行结构（列清单+DDL）、源绑定、规范映射与已知坑位，供后续 AI 写/改 V_EMR 视图时精确取用，替代对过期快照与口头记忆的依赖。",
        "usage": "按 ledger[].structure_refs 查 views{}；ODS 视图 DDL 见同号 218_三甲视图DDL_ODS_20261028.json（活源 2026-10-28）；列结构以 structure_source 标注的时点为准；平台 asset_columns 未覆盖的对象在本包 views 中即为权威本地回退。",
        "authorities": {
            "台账xlsx": {"path": frozen["workbook"], "sha256": frozen["workbook_sha256"]},
            "规范V1.3": {"path": frozen["spec"], "sha256": frozen["spec_sha256"]},
            "77项冻结清单": R189.replace(BASE + "\\", "") + r"\all_views_review_20261019\本轮77项冻结清单.json",
            "B01绑定": R189.replace(BASE + "\\", "") + GEN + r"\B01_77项任务运行配置_v1.3候选.json",
            "08快照(已知过期)": "开发起步包/08_数据中心元数据快照.json（2026-07-02；费用/RECIPE_ITEM/AFTER_OPERA 等视图此后被修改，勿单独作准）",
            "平台元数据": "8.83 asset.asset_columns（" + PLATFORM_DATE + "）",
            "冻结节引用": freeze_meta,
        },
        "coverage_summary": {},
        "blocked": [
            "血透 3 视图：真实源 10.10.8.87 备库未注册平台连接器（凭据文件已在容器），注册后即可补采列结构",
            "血袋回收 V_EMR_BLOOD_DESTROY_RECORD（ERM 库）：159 快照只覆盖 BIS owner，ERM 未采；10.10.10.67 未注册平台数据源，或经 8.53 管道侧取",
            "不良 v_emr_adverse_event_final 列清单：账号在 information_schema.columns 不可见（权限特性），现以批1冻结投影为准，可请 DBA 授权后重采",
        ],
        "platform_completion_pending": {
            "summary": "平台 asset_columns 缺：ODS schema 全部 V_EMR 视图（现仅19表/827列）、血透/院感/HRP/不良列明细。正规通道=平台『采集元数据』功能（POST /api/v1/sources/{source_code}/collect-metadata，需 metadata.snapshot.collect 权限登录）。建议参数：DATA_CENTER 用 schema_filter=['ODS']；HEMODIALYSIS 待 10.10.8.87 源注册后采集；INFECTION_SURVEILLANCE schema_filter=['C##FXPT']；HRP schema_filter=['HRPSEY656']；ADVERSE_EVENT schema_filter=['mas']（或先修列权限）。AI 无平台管理凭据，须用户在平台 UI 执行或提供令牌后另行批准执行。",
        },
    },
    "views": views,
    "ledger": ledger,
    "global_pitfalls": GLOBAL_PITFALLS,
}

# 覆盖统计
cov = {
    "台账条目": len(ledger),
    "物理对象视图键": len(views),
    "有列结构（活源）": sum(1 for v in views.values() if v["structure_source"].startswith(("2026-10-28",))),
    "有列结构（平台）": sum(1 for v in views.values() if v["structure_source"].startswith("2026-10-28（平台")),
    "受阻无列结构": sum(1 for v in views.values() if v["structure_source"].startswith("BLOCKED")),
    "ODS对象含DDL": len(ddl_by_view),
}
main["meta"]["coverage_summary"] = cov

with open(OUT + r"\218_三甲上报视图结构_20261028.json", "w", encoding="utf-8") as f:
    json.dump(main, f, ensure_ascii=False, indent=1)

# DDL 件
ddl_asset = {
    "meta": {
        "asset": "218_三甲视图DDL_ODS_20261028.json",
        "generated_at": GEN_AT,
        "source": "ODS 10.10.8.216:1521/orcl，DBMS_METADATA.GET_DDL 经平台受控连接器只读拉取（owner=ODS，object_type=VIEW），当日现行定义",
        "usage": "写/改 V_EMR 视图前的现行定义基准；与 08 快照（2026-07-02）差异=期间信息科改动",
    },
    "views": {obj: {"ddl": "".join(p[1] for p in sorted(pieces)), "status": ods_status.get(obj)} for obj, pieces in sorted(ddl_by_view.items())},
}
with open(OUT + r"\218_三甲视图DDL_ODS_20261028.json", "w", encoding="utf-8") as f:
    json.dump(ddl_asset, f, ensure_ascii=False, indent=1)

# 覆盖矩阵 CSV
with open(OUT + r"\218_三甲视图覆盖矩阵_20261028.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["台账行", "名称", "目标表", "源组/库", "物理对象", "列数", "结构来源", "对象状态", "平台列元数据", "坑位数", "规范D编号"])
    for e in ledger:
        for k in e["structure_refs"]:
            v = views.get(k)
            if v:
                w.writerow([e["ledger_row"], e["name"], e["target_table"], e["source_group"], k, v["column_count"],
                            v["structure_source"][:60], v.get("object_status") or "-",
                            "有" if v["platform_metadata_covered"] else "缺", len(e["pitfalls"]),
                            ";".join(e["spec_definition_ids"] or [])])
            else:
                w.writerow([e["ledger_row"], e["name"], e["target_table"], e["source_group"], k, "?", "未匹配", "-", "-", len(e["pitfalls"]), ";".join(e["spec_definition_ids"] or [])])

print("coverage:", json.dumps(cov, ensure_ascii=False))
print("ledger:", len(ledger), "views:", len(views))
unmatched = [(e["ledger_row"], e["target_table"], e["structure_refs"]) for e in ledger if not any(k in views for k in e["structure_refs"])]
print("unmatched:", unmatched)
