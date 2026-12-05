"""Offline independent adjudication of R189 count evidence; no database access."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUN = ROOT / "开发起步包/output_r189/r189-20261015-upload-audit"
BOOK = Path(r"D:\Users\Administrator\Desktop\三甲复审\6、数管中心三甲数据上报\数据接口规范+值域2.3\01、上报规范\三甲复审数据视图完成情况统计表 (2).xlsx")
USED = {}


def track(path):
    USED[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return path


def read(path):
    return json.loads(track(path).read_text(encoding="utf-8-sig"))


def buckets(filename, query_id):
    data = read(RUN / filename)
    q = next(q for q in data["results"] if q["id"] == query_id)
    assert q["state"] == "READ_OK" and not q.get("truncated", False)
    return {str(row["YR"]): row["CNT"] for row in q["rows"]}, data["captured_utc"]


def main():
    book = load_workbook(track(BOOK), read_only=True, data_only=True)
    registered = {}
    for index, row in enumerate(book.active.iter_rows(min_row=2, values_only=True), 2):
        if row[5] and row[12]:
            registered[str(row[5]).strip().upper()] = {"row": index, "location": str(row[12])}
    book.close()
    wrong_routes, success = [], []
    for path in sorted(RUN.glob("cmp_ods_cnt_[0-9][0-9].json")):
        bundle = read(path)
        rp = path.with_name(path.stem + "_结果.json")
        captured = read(rp) if rp.exists() else {}
        returned = {r["id"]: r for r in captured.get("results", [])}
        for q in bundle["queries"]:
            view = q.get("view", "").strip().upper()
            expected = registered.get(view)
            r = returned.get(q["id"])
            if r and r["state"] == "READ_OK":
                success.append({"bundle": path.name, "query_id": q["id"], "view": view, "count": r["rows"][0]["CNT"], "sql": q["sql"], "captured_utc": captured["captured_utc"]})
            if expected and "8.216" not in expected["location"]:
                wrong_routes.append({"bundle": path.name, "query_id": q["id"], "view": view, "expected_workbook_row": expected["row"], "expected_location": expected["location"], "queried_location": "10.10.8.216/ODS", "state": r["state"] if r else "NOT_EXECUTED"})

    year_book = load_workbook(track(RUN / "S2_逐年覆盖与缺报矩阵.xlsx"), read_only=True, data_only=True)
    ledger = list(year_book["S2逐年覆盖矩阵"].iter_rows(values_only=True))[1:]
    coverage = {"ledger_rows": len(ledger), "year_bucket_rows": sum(str(row[-1]).startswith("年桶") for row in ledger), "count_only_rows": sum(str(row[-1]).startswith("存在性仅计数") for row in ledger)}
    coverage["without_valid_year_bucket_or_count"] = len(ledger) - coverage["year_bucket_rows"] - coverage["count_only_rows"]
    coverage["positive_unassigned_null_date_rows"] = sum(isinstance(row[10], (int, float)) and row[10] > 0 for row in ledger)
    year_book.close()

    comparisons = []
    pairs = [
        ("输血申请", "cmp_bo4_结果.json", "BO_YB_APPLY_V2", "night_s2_small_20_结果.json", "S2_EMR_BLOOD_APPLY_REPORT_YEAR_BUCKETS"),
        ("输血记录", "cmp_bo4_结果.json", "BO_YB_TRANS_V2", "night_s2_small_20_结果.json", "S2_EMR_TRANSFUSION_RECORD_YEAR_BUCKETS"),
        ("血袋回收/销毁", "cmp_bo2_结果.json", "BO_YB_DESTROY_V2", "night_s2_small_21_结果.json", "S2_EMR_BLOOD_DESTROY_RECORD_YEAR_BUCKETS"),
        ("入院辅助检查附表", "cmp_ods_leftover_结果.json", "SRC_YB_V_EMR_ADMISSION_RECORD_EXAM_EXAM_TIME", "night_s2_med_12_结果.json", "S2_EMR_ADMISSION_RECORD_EXAM_YEAR_BUCKETS"),
        ("入院诊断", "cmp_src_yb_1_结果.json", "SRC_YB_V_EMR_ADMISSION_DIAGNOSIS_DIAGNOSIS_DATE", "night_s2_med_12_结果.json", "S2_EMR_ADMISSION_DIAGNOSIS_YEAR_BUCKETS"),
        ("术后访视-活跃链表", "cmp_src_yb_2_结果.json", "SRC_YB_V_EMR_ANES_AFTER_RECORD_AWAKE_DATE", "night_s2_h02_麻醉双表_结果.json", "H02_ANES_AFTER_RECORD_YEAR_BUCKETS"),
        ("术后访视-规范名表", "cmp_src_yb_2_结果.json", "SRC_YB_V_EMR_ANES_AFTER_RECORD_AWAKE_DATE", "night_s2_h02_麻醉双表_结果.json", "H02_AFTER_OPERA_RECORD_YEAR_BUCKETS"),
    ]
    for label, source_file, source_id, target_file, target_id in pairs:
        src, stime = buckets(source_file, source_id)
        tgt, ttime = buckets(target_file, target_id)
        assert not src.get("~NULL") and not tgt.get("~NULL")
        for year in map(str, range(2021, 2026)):
            # These successful complete rollups have no unassigned NULL dates.
            source_count, target_count = src.get(year, 0), tgt.get(year, 0)
            comparisons.append({"label": label, "year": year, "source_count": source_count, "target_count": target_count, "net_source_minus_target": source_count - target_count, "source_evidence": source_file + "#" + source_id, "target_evidence": target_file + "#" + target_id, "source_capture_utc": stime, "target_capture_utc": ttime, "interpretation": "异时点COUNT净差，不等于缺失ID集合"})

    current = read(ROOT / "review/adhoc/r189-20261017-step2/前置机完整结构实测.json")
    pk = [r for q in current["results"] if q["id"] == "KEY_CONSTRAINTS" for r in q["rows"] if r["TABLE_NAME"] == "EMR_OUTPATIENT_DIAG"]
    pipeline = read(HERE / "抽取脚本只读核验.json")
    track(RUN / "双端比对与整改方案_20261017.md")
    track(RUN / "交接说明_20261017.md")
    counts = {r["view"]: r["count"] for r in success}
    def gap(label, year):
        return next(r["net_source_minus_target"] for r in comparisons if r["label"] == label and r["year"] == str(year))
    arithmetic = {
        "other_consent_unwindowed_difference": counts["V_EMR_INFOR_OTHERS"] - 95124,
        "anes_med_unwindowed_difference": counts["V_EMR_ANES_RECORD_MED"] - 879046,
        "exam_2024_net_difference": gap("入院辅助检查附表", 2024),
        "exam_2025_net_difference": gap("入院辅助检查附表", 2025),
        "blood_destroy_2021_24_net_difference": sum(gap("血袋回收/销毁", y) for y in range(2021, 2025)),
        "transfusion_2021_24_net_difference": sum(gap("输血记录", y) for y in range(2021, 2025)),
    }
    assert list(arithmetic.values()) == [67075, 194861, 3811, 220264, 20556, 6697]
    assert coverage["year_bucket_rows"] == 64 and coverage["count_only_rows"] == 6
    assert len(success) == 33
    assert len(wrong_routes) == 23 and Counter(r["state"] for r in wrong_routes) == {"ERROR": 21, "NOT_EXECUTED": 2}
    assert any(p["CONSTRAINT_TYPE"] == "P" and p["STATUS"] == "ENABLED" and p["VALIDATED"] == "VALIDATED" and p["COLUMN_NAME"] == "ID" for p in pk)
    decisions = [
        ("R01", "需修正", "70张取得五年逐年计数", "64张年桶、6张仅总数、7张未完成；8张有空日期未归属"),
        ("R02", "证据不足", "病危五年逐年精确闭合", "目标五年有数；2025与读日志3139相等；未见源五年年桶"),
        ("R03", "证据不足", "总数差<1%约20张没问题", "COUNT接近不能替代同窗去重、字段与关联验收"),
        ("R04", "算术对但性质未证实", "其他知情缺67075、用药缺194861", "是全时期原始COUNT净差，未证明五年缺失ID集合"),
        ("R05", "保留数量线索", "血袋2021-24缺20556", "原始年桶合计净差20556成立"),
        ("R06", "保留数量线索", "输血2021-24缺6697", "逐年净差1246/1271/2005/2175，2025COUNT相同"),
        ("R07", "纠正算术", "附表2024差1811", "216023-212212=3811；2025净差220264"),
        ("R08", "映射待确认", "术后17973行都在另表", "两目标2025数量差17973成立；未做ID集合证明，省采集表待确认"),
        ("R09", "部分正确", "处方差4、费用差1，历史日期全丢", "NULL数量与COUNT净差有证据；NULL记录年度和行集合对应未证"),
        ("R10", "补充执行条件", "按月删插恢复NULL日期", "现行supersede分支按ID删除可命中旧版本；单靠日期窗不足，需明确参数和键"),
        ("R11", "需修正", "入院诊断2021-23源没数据要修视图", "源16/62/4且目标相同；Excel备注医院不填写量少，尚无视图缺陷证据"),
        ("R12", "假设可留，验收标准错误", "门诊诊断去重后应=源5717779", "净差非重复集合；ID主键启用验证，不可按凑行数清理"),
        ("R13", "需收窄表述", "全程严格按Excel归属", "至少23项ODS计划跨错系统，21项执行报错、2项未执行；后续部分已纠偏"),
        ("R14", "历史状态需刷新", "附表源INVALID要修复", "10月17日COUNT及年桶均成功，不能沿用15日状态直接派重编工单"),
        ("R15", "保留未知", "护理/血透等没查完", "保持待验证；年度数量比值不是源覆盖率，护理计划未提供也不证明全院无业务"),
        ("R16", "现场只读证实", "出院抽取运行中", "8.53仍见EMR_DISCHARGE_RECORD进程，本轮未干预"),
    ]
    wb = Workbook()
    ws = wb.active
    ws.title = "逐条复核裁决"
    ws.append(["编号", "裁决", "原结论", "复核意见"])
    for row in decisions:
        ws.append(row)
    for title, data in [("独立重算年度净差", comparisons), ("源系统归属错误计划", wrong_routes), ("ODS成功COUNT口径", success)]:
        ws = wb.create_sheet(title)
        keys = list(data[0])
        ws.append(keys)
        for row in data:
            ws.append([row[k] for k in keys])
    for ws in wb:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="305496")
        for column in ws.columns:
            ws.column_dimensions[column[0].column_letter].width = min(72, max(15, max(len(str(c.value or "")) for c in column[:60]) + 2))
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
    wb.save(HERE / "另一AI核查结论_独立复核.xlsx")
    output = {"scope": "independent_review_no_new_business_database_queries", "original_run": str(RUN), "coverage": coverage, "independent_arithmetic": arithmetic, "wrong_source_route_states": dict(Counter(r["state"] for r in wrong_routes)), "wrong_routes": wrong_routes, "source_count_queries": success, "year_comparisons": comparisons, "decisions": decisions, "current_outpatient_id_pk": pk, "pipeline_observation": pipeline, "input_hashes": USED}
    (HERE / "独立复核证据.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest() == sha for path, sha in USED.items()), "INPUT_CHANGED"
    print(json.dumps({"coverage": coverage, "arithmetic": arithmetic, "source_count_success": len(success), "wrong_route_count": len(wrong_routes), "decisions": len(decisions), "input_files": len(USED)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
