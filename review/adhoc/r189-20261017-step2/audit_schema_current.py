"""Compare the approved current metadata capture with the unchanged V1.3 MD."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUN = ROOT / "开发起步包/output_r189/r189-20261015-upload-audit"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def norm_type(value):
    text = value.upper().replace(" ", "").replace("（", "(").replace("）", ")")
    return text, text.split("(")[0]


def main():
    req = read(RUN / "规范MD逐表要求.json")
    baseline = read(HERE / "离线复核证据.json")
    for item in baseline["inputs"]:
        assert hashlib.sha256(Path(item["path"]).read_bytes()).hexdigest() == item["sha256"], "BASELINE_CHANGED"
    capture = read(HERE / "前置机完整结构实测.json")
    assert capture["host"] == "10.10.8.74" and capture["owner"] == "DBOPER"
    assert capture["object_definitions_unchanged_during_capture"] is True
    assert len(capture["results"]) == 12
    assert all(q["state"] == "READ_OK" and not q["truncated"] for q in capture["results"])
    by_query = {q["id"]: q["rows"] for q in capture["results"]}
    columns = [c for q in capture["results"] if q["id"].startswith("COLUMNS_") for c in q["rows"]]
    actual = {(c["TABLE_NAME"], c["COLUMN_NAME"]): c for c in columns}
    assert len(actual) == len(columns)
    table_columns = defaultdict(set)
    for tab, col in actual:
        table_columns[tab].add(col)
    pks = defaultdict(list)
    for c in by_query["KEY_CONSTRAINTS"]:
        if c["CONSTRAINT_TYPE"] == "P":
            pks[c["TABLE_NAME"]].append(c)
    fields = []
    findings = []
    spec_columns = defaultdict(set)
    anomalies = defaultdict(list)
    for a in req["anomalies"]:
        if a.get("line"):
            anomalies[a["line"]].append(a["kind"])
        for line in a.get("lines", []):
            anomalies[line].append(a["kind"])
    valid_types = {"VARCHAR2", "VARCHAR", "CHAR", "CLOB", "DATE", "TIMESTAMP", "NUMBER", "INTEGER"}
    for row in req["rows"]:
        if row["row_kind"] != "FIELD_CANDIDATE":
            continue
        tab, col = row["table"].upper(), row["标识符"].upper()
        if col:
            spec_columns[tab].add(col)
        spec_type, base = norm_type(row["数据类型"])
        raw_len = str(row["数据长度"]).strip()
        c = actual.get((tab, col))
        flags = []
        if anomalies.get(row["line"]) or base not in valid_types or not re.fullmatch(r"[A-Z][A-Z0-9_]*", col):
            flags.append(("SPEC_REVIEW", "规范原文疑点，保留原文待裁决"))
        if c is None:
            flags.append(("NAME_UNMATCHED", "规范字面字段未匹配，不自动接受别名"))
        elif base in valid_types:
            _, actual_base = norm_type(c["DATA_TYPE"])
            comparable = {"INTEGER": "NUMBER", "VARCHAR": "VARCHAR2"}.get(base, base)
            if comparable != actual_base:
                flags.append(("TYPE_DIFF", "类型不同；兼容性及上报影响待第三步验证"))
            elif base in ("CHAR", "VARCHAR", "VARCHAR2"):
                if raw_len.isdigit():
                    actual_declared = c["CHAR_LENGTH"] if c["CHAR_USED"] == "C" else c["DATA_LENGTH"]
                    if int(raw_len) != actual_declared:
                        flags.append(("LENGTH_DIFF", "声明长度数值不同；规范未标BYTE/CHAR，不推断实际超长或截断"))
                else:
                    flags.append(("LENGTH_UNCLEAR", "规范字符长度无法解析，人工复核"))
            elif base in ("NUMBER", "INTEGER"):
                m = re.fullmatch(r"NUMBER\((\d+)(?:,(\d+))?\)", spec_type)
                expected_p = int(m.group(1)) if m else (int(raw_len) if raw_len.isdigit() else None)
                expected_s = int(m.group(2) or 0) if m else (0 if expected_p is not None or base == "INTEGER" else None)
                if base == "INTEGER":
                    if c["DATA_SCALE"] != 0:
                        flags.append(("INTEGER_SCALE_DIFF", "规范整型，但目标未明确限制为0位小数"))
                elif expected_p is not None and (expected_p, expected_s) != (c["DATA_PRECISION"], c["DATA_SCALE"]):
                    flags.append(("NUMBER_DECL_DIFF", "数值精度/小数位声明不同；较宽类型不等于已发生写入错误"))
            elif base == "TIMESTAMP":
                m = re.fullmatch(r"TIMESTAMP\((\d+)\)", spec_type)
                # The MD sometimes says length=11, which may describe storage.
                # Oracle fractional-seconds precision is 0..9, never 11.
                # Only TIMESTAMP(n) explicitly declares a precision; otherwise
                # Oracle's default is 6. Retain ambiguous MD lengths as review items.
                scale = int(m.group(1)) if m else 6
                if not m and raw_len and raw_len != "6":
                    flags.append(("TIMESTAMP_LENGTH_REVIEW", "规范长度含义待确认；不把长度11当小数秒精度11"))
                if scale != c["DATA_SCALE"]:
                    flags.append(("TIMESTAMP_SCALE_DIFF", "时间戳小数秒精度不同"))
            if row["填报要求"] == "是" and c["NULLABLE"] == "Y":
                flags.append(("REQUIRED_NULLABLE", "规范填报必填、物理允许NULL；不是数据为空的证据"))
        for code, note in flags:
            findings.append({"code": code, "table": tab, "column": col, "definition_id": row["definition_id"], "line": row["line"], "spec_type": spec_type, "spec_length": raw_len, "actual": c, "note": note})
        fields.append([
            row["definition_id"], tab, col, row["名称"], row["line"], spec_type, raw_len,
            row["填报要求"], c["DATA_TYPE"] if c else None, c["DATA_LENGTH"] if c else None,
            c["CHAR_LENGTH"] if c else None, c["CHAR_USED"] if c else None,
            c["DATA_PRECISION"] if c else None, c["DATA_SCALE"] if c else None,
            c["NULLABLE"] if c else None, c["DEFAULT_LENGTH"] if c else None,
            "; ".join(code for code, note in flags) or "本轮已查维度未发现差异",
            "; ".join(note for code, note in flags), capture["captured_utc"],
        ])
    wb = Workbook()
    ws = wb.active
    ws.title = "范围与口径"
    for r in [
        ["项目", "说明"], ["目标", "10.10.8.74:1521/orcl / DBOPER"],
        ["采集时间UTC", capture["captured_utc"]],
        ["范围", "77个规范表名+既有替代映射EMR_ANES_AFTER_RECORD；共78表3337列"],
        ["规范", "78处定义；重复住院费用子表定义不合并，3341个候选含原文疑点"],
        ["采集", "用户批准12条SELECT；1连接串行；无业务表值读取；12条均成功、未截断；前后对象状态/变更时间一致"],
        ["耗时秒", capture["elapsed_seconds"]],
        ["边界", "第二步结构复核，不执行修复，不证明上传完成、实际空值为0或关联数据正确"],
        ["长度", "实际区分BYTE/CHAR；规范未标单位，仅比较声明数值。DATE长度15是规范表示信息，不当作Oracle物理字节长度"],
        ["类型", "INTEGER按NUMBER整型映射、VARCHAR按VARCHAR2兼容映射；CHAR1不擅改。DATE/TIMESTAMP不同仍列差异，不能据此断言传输失败"],
        ["默认值", "只采default_length，没有读取默认值表达式；未验证内容及CHECK约束"],
        ["外键", "无物理外键约束不代表业务关联无效；本轮不读业务值，不检查孤儿、空值和重复"],
        ["协作", "独立审阅证据，沿用原R189任务，不另建计划/检查点，原run只读，待ZCode整合"],
    ]:
        ws.append(r)
    ws = wb.create_sheet("逐字段完整对照")
    ws.append(["定义ID", "规范表", "字段", "名称", "规范行", "规范类型", "规范长度", "填报要求", "目标类型", "字节长度", "字符长度", "长度语义B或C", "精度", "小数位或小数秒", "可空性", "默认表达式长度", "发现代码", "说明", "采集UTC"])
    for r in fields:
        ws.append(r)
    ws = wb.create_sheet("差异与待裁决")
    ws.append(["分类", "规范表", "字段", "规范行", "规范类型", "规范长度", "实际类型", "字节长度", "字符长度", "长度语义", "精度", "小数位", "说明"])
    for f in findings:
        c = f["actual"] or {}
        ws.append([f["code"], f["table"], f["column"], f["line"], f["spec_type"], f["spec_length"], c.get("DATA_TYPE"), c.get("DATA_LENGTH"), c.get("CHAR_LENGTH"), c.get("CHAR_USED"), c.get("DATA_PRECISION"), c.get("DATA_SCALE"), f["note"]])
    ws = wb.create_sheet("逐表列名及主键")
    ws.append(["定义ID", "规范表", "规范候选行数", "目标列数", "规范声明主键", "目标物理主键", "主键状态", "规范字面未匹配", "规范外目标字段", "备注"])
    pk_findings = []
    for d in req["definitions"]:
        tab = d["normalized_table"]
        expected = d["primary_key"].upper()
        pk = sorted(pks.get(tab, []), key=lambda c: c["POSITION"])
        actual_pk = ",".join(c["COLUMN_NAME"] for c in pk)
        status = "一致且启用验证" if actual_pk == expected and all(c["STATUS"] == "ENABLED" and c["VALIDATED"] == "VALIDATED" for c in pk) else "需复核"
        if status == "需复核":
            pk_findings.append({"table": tab, "expected": expected, "actual": actual_pk, "metadata": pk})
        ws.append([d["definition_id"], tab, d["field_candidate_count"], len(table_columns[tab]), expected, actual_pk, status, ",".join(sorted(spec_columns[tab] - table_columns[tab])), ",".join(sorted(table_columns[tab] - spec_columns[tab])), "重复定义保留；原文疑点不直接判缺列"])
    ws = wb.create_sheet("大字段核查")
    ws.append(["表", "字段", "实际类型", "规范类型", "规范行", "结论"])
    lob_findings = []
    for c in columns:
        if c["DATA_TYPE"] not in ("CLOB", "BLOB", "NCLOB", "LONG", "LONG RAW", "RAW", "BFILE", "XMLTYPE"):
            continue
        matched = [f for f in fields if f[1:3] == [c["TABLE_NAME"], c["COLUMN_NAME"]]]
        ok = any(f[5] == c["DATA_TYPE"] for f in matched)
        status = "符合规范大字段类型" if ok else "大字段类型偏离规范，需优先核实"
        ws.append([c["TABLE_NAME"], c["COLUMN_NAME"], c["DATA_TYPE"], ",".join(sorted({f[5] for f in matched})), ",".join(str(f[4]) for f in matched), status])
        lob_findings.append({"table": c["TABLE_NAME"], "column": c["COLUMN_NAME"], "actual_type": c["DATA_TYPE"], "spec_match": ok})
    ws = wb.create_sheet("父子键结构对照")
    ws.append(["关系ID", "子表", "子字段", "子类型", "子长度语义", "子字节长度", "父表", "父字段", "父类型", "父长度语义", "父字节长度", "物理外键", "实际关联结果"])
    relations = []
    for rel in req["declared_relations"]:
        child = actual.get((rel["child"], rel["child_key"]))
        parent = actual.get((rel["parent"], rel["parent_key"]))
        fks = [c for c in by_query["KEY_CONSTRAINTS"] if c["CONSTRAINT_TYPE"] == "R" and c["TABLE_NAME"] == rel["child"] and c["COLUMN_NAME"] == rel["child_key"] and c["PARENT_TABLE"] == rel["parent"] and c["PARENT_COLUMN"] == rel["parent_key"]]
        ws.append([rel["relation_id"], rel["child"], rel["child_key"], child.get("DATA_TYPE") if child else None, child.get("CHAR_USED") if child else None, child.get("DATA_LENGTH") if child else None, rel["parent"], rel["parent_key"], parent.get("DATA_TYPE") if parent else None, parent.get("CHAR_USED") if parent else None, parent.get("DATA_LENGTH") if parent else None, "存在" if fks else "未见该物理外键", "未查业务数据"])
        relations.append({"id": rel["relation_id"], "child": child, "parent": parent, "physical_fk_exists": bool(fks)})
    ws = wb.create_sheet("实测原始字段")
    headers = list(columns[0])
    ws.append(headers)
    for c in columns:
        ws.append([c[k] for k in headers])
    for ws in wb:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="305496")
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(62, max(14, max(len(str(c.value or "")) for c in list(col)[:80]) + 2))
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
    wb.save(HERE / "第二步_规范与前置机结构实测对照.xlsx")
    unique = defaultdict(set)
    for f in findings:
        unique[f["code"]].add((f["table"], f["column"]))
    summary = {
        "target": "10.10.8.74:1521/orcl / DBOPER", "scope": "structure_only_not_upload_completion",
        "original_run": str(RUN), "capture_utc": capture["captured_utc"],
        "capture_elapsed_seconds": capture["elapsed_seconds"],
        "definitions": len(req["definitions"]), "unique_spec_tables": len({d["normalized_table"] for d in req["definitions"]}),
        "captured_tables": len(table_columns), "captured_columns": len(columns),
        "additional_mapping_table": "EMR_ANES_AFTER_RECORD",
        "type_counts": dict(Counter(c["DATA_TYPE"] for c in columns)),
        "finding_candidate_counts": dict(Counter(f["code"] for f in findings)),
        "finding_unique_field_counts": {k:len(v) for k,v in unique.items()},
        "pk_findings": pk_findings, "lob_findings": lob_findings,
        "relations": relations, "findings": findings,
        "input_fingerprints": baseline["inputs"] + [{"path": str(HERE / "前置机完整结构实测.json"), "sha256": hashlib.sha256((HERE / "前置机完整结构实测.json").read_bytes()).hexdigest()}],
    }
    (HERE / "实测结构复核结论.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for k in ("captured_tables", "captured_columns", "finding_unique_field_counts", "pk_findings", "lob_findings"):
        print(k, summary[k])


if __name__ == "__main__":
    main()
