"""Independent, offline R189 structure review. Never connects to any database."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
RUN = ROOT / "开发起步包/output_r189/r189-20261015-upload-audit"
MD = Path(r"D:\Users\Administrator\Desktop\三甲复审\6、数管中心三甲数据上报\数据接口规范+值域2.3\01、上报规范\电子病历数据集升级版本V1.3.md")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def fingerprint(path):
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    paths = {
        "requirements": RUN / "规范MD逐表要求.json",
        "older_types": RUN / "history_review_20261015/前置机当前结构核验.json",
        "inventory": RUN / "night_l1_结构结果.json",
        "alignment": RUN / "字段对齐70表_明细.json",
    }
    inputs = {key: read_json(path) for key, path in paths.items()}
    req = inputs["requirements"]
    assert hashlib.sha256(MD.read_bytes()).hexdigest() == req["summary"]["md_sha256"], "REQUIREMENT_BASELINE_CHANGED"
    old = inputs["older_types"]
    assert old["host"] == "10.10.8.74" and old["owner"] == "DBOPER"
    assert inputs["inventory"]["host"] == "10.10.8.74"
    full = next(r for r in old["results"] if r["id"] == "TARGET_PRIORITY_COLUMNS")
    assert full["state"] == "READ_OK" and not full["truncated"]
    types = {(r["TABLE_NAME"], r["COLUMN_NAME"]): r for r in full["rows"]}
    type_tables = {t for t, c in types}
    inv = next(r for r in inputs["inventory"]["results"] if r["id"] == "L1_COLUMN_INVENTORY")
    assert inv["state"] == "READ_OK" and not inv["truncated"]
    names = {r["TABLE_NAME"]: set(r["COLUMNS_LIST"].split(",")) for r in inv["rows"]}
    counts = {r["TABLE_NAME"]: r["COLUMN_COUNT"] for r in inv["rows"]}
    align = {r["did"]: r for r in inputs["alignment"]}
    sheet_rows = []
    results = []
    originals = MD.read_text(encoding="utf-8-sig").splitlines()
    for row in req["rows"]:
        if row["row_kind"] != "FIELD_CANDIDATE":
            continue
        tab = row["table"].upper()
        col = row["标识符"].upper()
        did = row["definition_id"]
        typ = row["数据类型"].upper().replace(" ", "").replace("（", "(").replace("）", ")")
        spec_len = row["数据长度"]
        actual = types.get((tab, col))
        flags = []
        if not col or not re.fullmatch(r"[A-Z][A-Z0-9_]*", col) or not typ:
            flags.append("规范原文疑点，人工裁决")
        if col and col not in names.get(tab, set()):
            flags.append("近期列名快照未匹配；不自动接受别名")
        if actual is None:
            flags.append("缺完整类型快照")
        elif typ:
            base = typ.split("(")[0]
            actual_base = actual["DATA_TYPE"].split("(")[0]
            if base == "INTEGER" and actual_base == "NUMBER":
                flags.append("INTEGER映射NUMBER，精度和小数位待核")
            elif base != actual_base:
                flags.append("类型不一致（历史快照）")
            if base in ("VARCHAR2", "CHAR", "NVARCHAR2", "NCHAR") and base == actual_base:
                if str(spec_len).isdigit() and int(spec_len) != actual["DATA_LENGTH"]:
                    flags.append("字节长度与规范数值不同，字符语义待核")
                else:
                    flags.append("字符长度语义待核")
            elif base in ("NUMBER", "TIMESTAMP") and base == actual_base:
                flags.append("精度/小数位待核")
            if row["填报要求"] == "是" and actual["NULLABLE"] == "Y":
                flags.append("规范必填但允许NULL；实际空值未查询")
        if not flags:
            flags.append("已知类型名称一致，其他结构维度待核")
        r = {
            "definition_id": did, "table": tab, "column": col, "line": row["line"],
            "spec_type": typ, "spec_length": spec_len, "required": row["填报要求"],
            "actual": actual, "findings": flags,
        }
        results.append(r)
        sheet_rows.append([
            did, tab, col, row["名称"], row["line"], typ, spec_len, row["填报要求"],
            actual["DATA_TYPE"] if actual else None,
            actual["DATA_LENGTH"] if actual else None,
            actual["NULLABLE"] if actual else None,
            "; ".join(flags), old["captured_utc"] if actual else None,
            "BYTE/CHAR语义、精度、小数位、默认值、约束待补", originals[row["line"] - 1],
        ])

    wb = Workbook()
    ws = wb.active
    ws.title = "核查边界"
    for r in [
        ["项目", "说明"],
        ["原任务", str(RUN)],
        ["本产物角色", "独立只读复核证据；不创建并行计划、不更新原checkpoint；由原任务整合者接收"],
        ["目标", "10.10.8.74:1521/orcl / DBOPER"],
        ["已执行", "仅离线读取规范与既有结构快照；无活库查询、无抽取、无DDL/DML"],
        ["规范", "78处定义 / 77个不同表名；重复、空标识符和缺类型均保留原文疑点"],
        ["类型证据", f"{len(type_tables)}表 / {len(types)}列；{old['captured_utc']}；非当前实时结构"],
        ["列名证据", inputs["inventory"]["captured_utc"]],
        ["NULL边界", "填报必填不等于必须物理NOT NULL；允许NULL仅提示，未查数据空值"],
        ["主外键边界", "索引不等于约束；未补采约束前不宣布主外键通过或缺失"],
        ["源端边界", "本阶段未读取源视图当前输出类型，不定位成因"],
        ["并发边界", "ZCode原目录只读；未改其脚本、日志、运行连接和任务状态"],
    ]:
        ws.append(r)
    ws = wb.create_sheet("逐字段结构对照")
    ws.append(["定义ID", "规范表", "规范字段", "名称", "规范行", "规范类型", "规范长度", "填报要求", "历史目标类型", "历史字节长度", "历史可空性", "结论与缺口", "类型快照UTC", "待补维度", "规范原文"])
    for r in sheet_rows:
        ws.append(r)
    ws = wb.create_sheet("逐表覆盖")
    ws.append(["定义ID", "规范表", "此前匹配物理表", "规范字段候选数", "完整类型证据", "规范声明主键", "主键约束验证", "列名差异", "需注意"])
    for d in req["definitions"]:
        a = align[d["definition_id"]]
        tab = d["normalized_table"]
        ws.append([d["definition_id"], tab, a["phys"], d["field_candidate_count"], "历史快照可部分比对" if tab in type_tables else "待采集", d["primary_key"], "待采集约束", a["st"], "物理表替代映射需单独核实" if a["phys"] != tab else ""])
    ws = wb.create_sheet("日期类型差异")
    ws.append(["表", "字段", "规范类型", "历史类型", "规范行", "快照UTC"])
    mismatches = [r for r in results if "类型不一致（历史快照）" in r["findings"]]
    for r in mismatches:
        ws.append([r["table"], r["column"], r["spec_type"], r["actual"]["DATA_TYPE"], r["line"], old["captured_utc"]])
    ws = wb.create_sheet("声明关系结构待核")
    ws.append(["关系ID", "子表", "子字段", "父表", "父字段", "子字段列名存在", "父字段列名存在", "类型兼容", "约束及孤儿空值"])
    for r in req["declared_relations"]:
        ws.append([r["relation_id"], r["child"], r["child_key"], r["parent"], r["parent_key"], r["child_key"] in names.get(r["child"], set()), r["parent_key"] in names.get(r["parent"], set()), "待补双方完整类型", "未验证；结构检查不证明业务关联正确"])
    for ws in wb:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="305496")
        for column in ws.columns:
            letter = column[0].column_letter
            ws.column_dimensions[letter].width = min(65, max(14, max(len(str(c.value or "")) for c in list(column)[:100]) + 2))
        for cells in ws.iter_rows(min_row=2):
            for cell in cells:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
    wb.save(OUT / "第二步_规范与前置机结构离线复核.xlsx")

    table_names = sorted({d["normalized_table"] for d in req["definitions"]} | {a["phys"] for a in align.values()})
    groups = []
    current, weight = [], 0
    for name in table_names:
        n = counts.get(name, 150)
        if current and weight + n > 500:
            groups.append(current)
            current, weight = [], 0
        current.append(name)
        weight += n
    if current:
        groups.append(current)
    all_names = ",".join("'" + name + "'" for name in table_names)
    objects_sql = "SELECT owner,object_name,object_type,status,last_ddl_time FROM all_objects WHERE owner='DBOPER' AND object_name IN (" + all_names + ") AND object_type IN ('TABLE','VIEW') ORDER BY object_name"
    queries = [{"id": "OBJECTS_BEFORE", "sql": objects_sql}]
    for index, group in enumerate(groups, 1):
        clause = ",".join("'" + name + "'" for name in group)
        queries.append({"id": f"COLUMNS_{index:02}", "expected_rows_from_previous_inventory": sum(counts.get(t, 0) for t in group), "sql": "SELECT owner,table_name,column_id,column_name,data_type,data_length,char_length,char_used,data_precision,data_scale,nullable,default_length FROM all_tab_columns WHERE owner='DBOPER' AND table_name IN (" + clause + ") ORDER BY table_name,column_id"})
    queries.append({"id": "KEY_CONSTRAINTS", "sql": "SELECT c.owner,c.table_name,c.constraint_name,c.constraint_type,c.status,c.validated,c.deferrable,c.deferred,k.column_name,k.position,p.table_name AS parent_table,pk.column_name AS parent_column FROM all_constraints c JOIN all_cons_columns k ON k.owner=c.owner AND k.constraint_name=c.constraint_name AND k.table_name=c.table_name LEFT JOIN all_constraints p ON p.owner=c.r_owner AND p.constraint_name=c.r_constraint_name LEFT JOIN all_cons_columns pk ON pk.owner=p.owner AND pk.constraint_name=p.constraint_name AND pk.table_name=p.table_name AND pk.position=k.position WHERE c.owner='DBOPER' AND c.table_name IN (" + all_names + ") AND c.constraint_type IN ('P','U','R') ORDER BY c.table_name,c.constraint_name,k.position"})
    queries.append({"id": "DATABASE_CHARSET", "sql": "SELECT parameter,value FROM nls_database_parameters WHERE parameter IN ('NLS_CHARACTERSET','NLS_NCHAR_CHARACTERSET') ORDER BY parameter"})
    queries.append({"id": "OBJECTS_AFTER", "sql": objects_sql})
    bundle = {"source_ref": "sanjia_front_oracle_10_10_8_74.readonly", "host": "10.10.8.74", "owner": "DBOPER", "port": 1521, "service": "orcl", "scope": "metadata_only", "channel": "8.83 controlled OracleConnector", "per_query_seconds": 10, "max_rows": 1000, "batch_seconds": 180, "concurrency": 1, "execution_state": "NOT_RUN_CURRENT_WINDOW_APPROVAL_NEEDED", "queries": queries}
    (OUT / "待批准_前置机完整结构查询.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sql_text = "-- Target: 10.10.8.74:1521/orcl / DBOPER, via 8.83 controlled connector.\n-- Metadata SELECT only. No patient values. NOT EXECUTED.\n-- Per-query 10 seconds; max rows 1000; batch 180 seconds; one connection.\n\n"
    sql_text += "\n\n".join("-- " + q["id"] + "\n" + q["sql"] + ";" for q in queries)
    (OUT / "待批准_前置机完整结构核验.sql").write_text(sql_text + "\n", encoding="utf-8")
    summary = {
        "role": "independent_review_evidence_not_parallel_plan", "original_run": str(RUN),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "execution": "OFFLINE_ONLY", "target": "10.10.8.74:1521/orcl / DBOPER",
        "inputs": [fingerprint(MD)] + [fingerprint(p) for p in paths.values()],
        "definitions": 78, "unique_spec_tables": 77,
        "type_snapshot_utc": old["captured_utc"], "type_tables": sorted(type_tables),
        "historical_type_columns": len(types),
        "field_candidates": len(results),
        "historical_type_mismatches": mismatches,
        "historical_lob_columns": [r for r in full["rows"] if r["DATA_TYPE"] in ("BLOB", "CLOB", "NCLOB", "LONG", "LONG RAW")],
        "finding_counts_not_exclusive": dict(Counter(f for r in results for f in r["findings"])),
        "live_query_count_prepared": len(queries),
        "live_state": "NOT_RUN_CURRENT_WINDOW_APPROVAL_NEEDED",
    }
    (OUT / "离线复核证据.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for key in ("field_candidates", "historical_type_columns", "finding_counts_not_exclusive", "live_query_count_prepared"):
        print(key, summary[key])
    # Inputs under ZCode's claim must remain byte-identical across this review.
    for original in summary["inputs"]:
        assert fingerprint(Path(original["path"])) == original, "INPUT_CHANGED_DURING_REVIEW"


if __name__ == "__main__":
    main()
