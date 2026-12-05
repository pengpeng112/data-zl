# -*- coding: utf-8 -*-
"""61 号 B1 隔离演练：按 §5 B1 与 §7 验收标准逐场景实跑（B1 补强版）。

原有 T1–T11 全部保留；新增 T12–T17 回归：
  T12 未校验就发布必须拒绝；T13 键清单冻结（生成后源端变化不入本批、重叠窗口下批补齐）；
  T14 旧 DG 批晚到被拒；T15 同批正文/DG 独立变化互不影响；T16 DG 子键减到零；
  T17 回调失败恢复后已提交水位保持（后续失败不回退水位）。

运行：
    F:/python/数据资产/backend/.venv/Scripts/python.exe run_drill.py

产出：控制台摘要 + drill_evidence/drill_<时间戳>.json。全部通过退出码 0。不访问生产；不含凭据与患者数据。
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import doc_pipeline as dp  # noqa: E402

BASE = datetime(2026, 12, 4, 10, 0, 0)
EVID_DIR = Path(__file__).resolve().parent / "drill_evidence"

RESULTS = []


def step(sc, action, detail):
    RESULTS[-1]["steps"].append({"action": action, "detail": detail})
    print(f"    [{sc}] {action}: {detail}")


def check(sc, name, cond, detail=""):
    if not cond:
        RESULTS[-1]["ok"] = False
        RESULTS[-1]["failures"].append(f"{name} {detail}")
    print(f"    [{sc}] {'PASS' if cond else 'FAIL'} {name} {detail}")


def scenario(name, purpose):
    RESULTS.append({"scenario": name, "purpose": purpose, "ok": True, "failures": [], "steps": []})
    print(f"\n== {name} :: {purpose}")
    return RESULTS[-1]


def fresh_db():
    return dp.connect(":memory:")


def iso(dt):
    return dt.isoformat()


def publish(con, src, run_id, **kw):
    """stage→verify→publish 标准三步（verify 不通过时 publish 会被状态门拒绝）。"""
    dp.stage_batch(con, src, run_id)
    ok, issues = dp.verify_batch(con, src, run_id)
    if not ok:
        return "VERIFY_FAILED", json.dumps(issues, ensure_ascii=False)
    return dp.publish_batch(con, run_id, **kw)


# ---------------------------------------------------------------- T1 新建批次发布成功
def t1_new_publish():
    scenario("T1 新建发布", "新建文书进窗口，三表一次发布，水位推进")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-A1", d1, text="t-A1", dg={
        "S.01": {"content": "c1", "content_dt": d1}, "S.02": {"content": "c2", "content_dt": d1}})
    src.create_doc("F-A2", d1 + timedelta(minutes=1), text=None, dg={
        "S.30": {"content": "c3", "content_dt": d1 + timedelta(minutes=1)}})
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)
    st, msg = publish(con, src, run)
    check("T1", "publish", st == "PUBLISHED", msg or "")
    snap = dp.snapshot_official(con)
    check("T1", "official counts", (snap["index_keys"], snap["text_rows"], snap["dg_rows"]) == (2, 1, 3), str(snap))
    check("T1", "watermark advanced", snap["watermark"] == dp.get_batch(con, run)["win_high"], snap["watermark"])
    check("T1", "doc A2 absent text stays absent", dp.read_doc(con, "F-A2")["text"] is None)


# ---------------------------------------------------------------- T2 同批重跑两次结果相同
def t2_rerun_twice():
    scenario("T2 同批重跑", "对已发布批次拒绝重复发布；同窗口新尝试重抽发布两次，正式表逐键相同")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-B1", d1, text="v1", dg={"S.01": {"content": "x", "content_dt": d1}})
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)
    st1, _ = publish(con, src, run)
    first = dp.dump_official(con)
    st2, msg2 = dp.publish_batch(con, run)
    check("T2", "republish rejected", st2 == "REJECTED", msg2)
    for i in (2, 3):
        r2 = dp.open_batch(con, src, now=d1 + timedelta(minutes=30, seconds=i),
                           win_low=dp.ts(dp.get_batch(con, run)["win_low"]),
                           win_high=dp.ts(dp.get_batch(con, run)["win_high"]))
        dp.register_source(r2, src)
        st, msg = publish(con, src, r2)
        check("T2", f"rerun attempt{i} published", st == "PUBLISHED", msg or "")
        cur = dp.dump_official(con)
        check("T2", f"official identical after attempt{i}", cur == first, "diff found" if cur != first else "")
    snap = dp.snapshot_official(con)
    check("T2", "keys still unique", snap["index_rows"] == snap["index_keys"] == 1, str(snap))


# ---------------------------------------------------------------- T3 DG 单独更新
def t3_dg_only_update():
    scenario("T3 DG 单独更新", "索引/正文无变化，仅 DG 内容时间刷新 → 经 DG 信号进批，DG 更新其余不变")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-C1", d1, text="t1", dg={"S.01": {"content": "old", "content_dt": d1}})
    dp.full_pipeline(con, src, now=d1 + timedelta(minutes=30))
    before = dp.read_doc(con, "F-C1")
    d2 = d1 + timedelta(hours=2)
    src.modify_dg_only("F-C1", "S.01", d2, "new-content")
    run = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run, src)
    counts = json.loads(dp.get_batch(con, run)["counts_json"])
    check("T3", "dg signal only", counts["key_total"] == 1 and counts["dg_only"] == 1, counts.__str__())
    st, msg = publish(con, src, run)
    check("T3", "publish", st == "PUBLISHED", msg or "")
    after = dp.read_doc(con, "F-C1")
    check("T3", "dg content updated", after["dg"] == [("S.01", "new-content")], str(after["dg"]))
    check("T3", "index/text untouched", after["index"] == before["index"] and after["text"] == before["text"])


# ---------------------------------------------------------------- T4 DG 子键减少
def t4_dg_subkey_shrink():
    scenario("T4 DG 子键减少", "受影响文书 3 条 DG → 源端 2 条；发布后目标同文书完整子键集合合并为 2 条")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-D1", d1, text="t", dg={c: {"content": c, "content_dt": d1} for c in ("S.01", "S.02", "S.03")})
    dp.full_pipeline(con, src, now=d1 + timedelta(minutes=30))
    check("T4", "3 subkeys before", len(dp.read_doc(con, "F-D1")["dg"]) == 3)
    d2 = d1 + timedelta(hours=3)
    src.drop_dg_subkey("F-D1", "S.02")
    src.modify_doc("F-D1", d2, topic="rev")
    run = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run, src)
    st, msg = publish(con, src, run)
    check("T4", "publish", st == "PUBLISHED", msg or "")
    after = dp.read_doc(con, "F-D1")
    check("T4", "subkeys shrunk to 2", [c for c, _ in after["dg"]] == ["S.01", "S.03"], str(after["dg"]))


# ---------------------------------------------------------------- T5 逻辑删除
def t5_logical_delete():
    scenario("T5 逻辑删除", "delete_flag=1 刷新修改时间 → 索引标记同步；正文/DG 按默认策略保留（业务规则待确认）")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-E1", d1, text="keep?", dg={"S.01": {"content": "c", "content_dt": d1}})
    dp.full_pipeline(con, src, now=d1 + timedelta(minutes=30))
    d2 = d1 + timedelta(days=1)
    src.modify_doc("F-E1", d2, delete_flag=1)
    run = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run, src)
    st, msg = publish(con, src, run, text_removal="retain")
    check("T5", "publish", st == "PUBLISHED", msg or "")
    doc = dp.read_doc(con, "F-E1")
    check("T5", "delete_flag synced", doc["index"][3] == 1, str(doc["index"]))
    check("T5", "text retained (policy)", doc["text"] is not None)
    check("T5", "dg retained (policy)", len(doc["dg"]) == 1)


# ---------------------------------------------------------------- T6 跨日修改（老文书）
def t6_old_doc_modified():
    scenario("T6 跨日修改", "创建时间在窗口外的老文书被修改 → 按修改信号命中并发布，键唯一")
    con, src = fresh_db(), dp.SyntheticSource()
    d_old = BASE - timedelta(days=5)
    src.create_doc("F-OLD", d_old, text="v-old", dg={"S.01": {"content": "c-old", "content_dt": d_old}})
    dp.full_pipeline(con, src, now=BASE, win_low=dp.EPOCH, win_high=d_old + timedelta(minutes=30))
    d2 = BASE + timedelta(hours=1)
    src.modify_doc("F-OLD", d2, text="v-new")
    run = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run, src)
    counts = json.loads(dp.get_batch(con, run)["counts_json"])
    check("T6", "old doc hit by modify signal", counts["modified"] == 1, counts.__str__())
    st, msg = publish(con, src, run)
    check("T6", "publish", st == "PUBLISHED", msg or "")
    doc = dp.read_doc(con, "F-OLD")
    check("T6", "new version published", doc["text"] == "v-new" and doc["index"][2] == iso(d2))
    snap = dp.snapshot_official(con)
    check("T6", "no duplicate rows", snap["index_rows"] == snap["index_keys"] == 1, str(snap))


# ---------------------------------------------------------------- T7 失败路径（三式）+ 水位不推进
def _assert_untouched(sc, con, before_snap, label):
    after = dp.snapshot_official(con)
    check(sc, f"official untouched after {label}",
          (after["index_rows"], after["text_rows"], after["dg_rows"]) ==
          (before_snap["index_rows"], before_snap["text_rows"], before_snap["dg_rows"]), str(after))


def t7_failures():
    scenario("T7 失败路径", "暂存脏数据/源查询失败/发布事务中断三种失败：正式表与水位均不推进，重试恢复")
    # T7a 脏数据（重复 DG 键在暂存即拦截）
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-G1", d1, text="t", dg={"S.01": {"content": "c", "content_dt": d1}})
    dp.full_pipeline(con, src, now=d1 + timedelta(minutes=30))
    before = dp.snapshot_official(con)
    wm_before = before["watermark"]
    d2 = d1 + timedelta(hours=2)
    src.modify_doc("F-G1", d2, topic="dirty-batch")
    src.dg_dirty = [{"fid": "F-G1", "dg_code": "S.01", "content_dt": d2, "content": "dup"}] * 2
    run = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run, src)
    try:
        dp.stage_batch(con, src, run)
        check("T7a", "dirty staged must fail", False, "no exception")
    except sqlite3.IntegrityError as e:
        step("T7a", "stage failed as designed", f"IntegrityError: {e}")
    check("T7a", "batch FAILED", dp.get_batch(con, run)["status"] == "FAILED")
    _assert_untouched("T7a", con, before, "dirty stage")
    check("T7a", "watermark not advanced", dp.snapshot_official(con)["watermark"] == wm_before)
    src.dg_dirty = []
    dp.stage_batch(con, src, run, attempt=2)
    ok, issues = dp.verify_batch(con, src, run)
    st, msg = dp.publish_batch(con, run)
    check("T7a", "retry with new attempt succeeds", ok and st == "PUBLISHED", f"{issues}|{msg}")

    # T7b 源查询失败
    con2, src2 = fresh_db(), dp.SyntheticSource()
    src2.create_doc("F-H1", BASE, text="t", dg={"S.01": {"content": "c", "content_dt": BASE}})
    run = dp.open_batch(con2, src2, now=BASE + timedelta(minutes=30))
    dp.register_source(run, src2)
    src2.fail_fetch_text = True
    try:
        dp.stage_batch(con2, src2, run)
        check("T7b", "source error must fail", False, "no exception")
    except RuntimeError as e:
        step("T7b", "stage failed as designed", str(e))
    check("T7b", "batch FAILED, nothing published", dp.get_batch(con2, run)["status"] == "FAILED"
          and dp.snapshot_official(con2)["index_rows"] == 0)
    check("T7b", "watermark still empty", dp.snapshot_official(con2)["watermark"] is None)
    src2.fail_fetch_text = False
    dp.stage_batch(con2, src2, run, attempt=2)
    dp.verify_batch(con2, src2, run)
    st, _ = dp.publish_batch(con2, run)
    check("T7b", "retry succeeds", st == "PUBLISHED")

    # T7c 发布事务中断
    con3, src3 = fresh_db(), dp.SyntheticSource()
    src3.create_doc("F-I1", BASE, text="t1", dg={"S.01": {"content": "c", "content_dt": BASE}})
    src3.create_doc("F-I2", BASE, text="t2", dg={"S.02": {"content": "c2", "content_dt": BASE}})
    run = dp.open_batch(con3, src3, now=BASE + timedelta(minutes=30))
    dp.register_source(run, src3)
    dp.stage_batch(con3, src3, run)
    ok, _ = dp.verify_batch(con3, src3, run)
    try:
        dp.publish_batch(con3, run, fail="publish_crash_mid")
        check("T7c", "crash must raise", False, "no exception")
    except RuntimeError as e:
        step("T7c", "publish crashed inside txn", str(e))
    check("T7c", "rollback: official empty", dp.snapshot_official(con3)["index_rows"] == 0)
    check("T7c", "watermark not advanced", dp.snapshot_official(con3)["watermark"] is None)
    check("T7c", "batch FAILED", dp.get_batch(con3, run)["status"] == "FAILED")
    check("T7c", "reset for retry", dp.reset_for_publish_retry(con3, run))
    st, msg = dp.publish_batch(con3, run)
    check("T7c", "retry publish succeeds", st == "PUBLISHED", msg or "")
    check("T7c", "both docs published", dp.snapshot_official(con3)["index_keys"] == 2)


# ---------------------------------------------------------------- T8 提交后回调中断
def t8_callback_crash():
    scenario("T8 回调中断", "事务已提交但回调失败：数据在、批次 COMMIT_UNKNOWN、水位未记；按 run_id 回读恢复")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-J1", d1, text="v1", dg={"S.01": {"content": "c", "content_dt": d1}})
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)

    def boom():
        raise RuntimeError("callback endpoint down")

    st, msg = publish(con, src, run, cb=boom)
    check("T8", "publish reports COMMIT_UNKNOWN", st == "COMMIT_UNKNOWN", msg or "")
    check("T8", "data committed", dp.read_doc(con, "F-J1")["text"] == "v1")
    check("T8", "watermark not recorded yet", dp.watermark(con) is None, str(dp.watermark(con)))
    check("T8", "batch COMMIT_UNKNOWN", dp.get_batch(con, run)["status"] == "COMMIT_UNKNOWN")
    rec, detail = dp.recover_unknown_commit(con, run)
    check("T8", "recovered by run_id readback", rec == "RECOVERED", detail)
    check("T8", "watermark now advanced", dp.watermark(con) == dp.ts(dp.get_batch(con, run)["win_high"]),
          str(dp.watermark(con)))
    rec2, _ = dp.recover_unknown_commit(con, run)
    check("T8", "second recover is idempotent skip", rec2 == "SKIP")


# ---------------------------------------------------------------- T9 旧批晚到拒绝
def t9_stale_batch_rejected():
    scenario("T9 旧批晚到", "旧版本批（已校验）在新批发布后到 → 三表版本保护拒绝，新值不被覆盖")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-K1", d1, text="v-old", dg={"S.01": {"content": "c-old", "content_dt": d1}})
    old = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(old, src)
    dp.stage_batch(con, src, old)
    ok, issues = dp.verify_batch(con, src, old)  # 先校验，制造"已校验旧批"
    check("T9", "old batch verified before drift", ok, str(issues))
    d2 = d1 + timedelta(hours=2)
    src.modify_doc("F-K1", d2, text="v-new")
    new = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(new, src)
    st, msg = publish(con, src, new)
    check("T9", "new batch published", st == "PUBLISHED", msg or "")
    check("T9", "new value in official", dp.read_doc(con, "F-K1")["text"] == "v-new")
    st2, msg2 = dp.publish_batch(con, old)
    check("T9", "verified old batch rejected as stale", st2 == "REJECTED" and "stale" in (msg2 or ""), msg2 or "")
    check("T9", "value still new", dp.read_doc(con, "F-K1")["text"] == "v-new")
    check("T9", "old batch marked STALE", dp.get_batch(con, old)["status"] == "STALE")


# ---------------------------------------------------------------- T10 孤儿与空键
def t10_orphan_and_null():
    scenario("T10 孤儿与空键", "DG 命中但无索引行的孤儿键隔离在清单外；空键脏行使批次失败")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-L1", d1, text="t", dg={"S.01": {"content": "c", "content_dt": d1}})
    src.orphan_dg = [{"fid": "F-GHOST", "dg_code": "S.99", "content_dt": d1 + timedelta(minutes=5), "content": "x"}]
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)
    counts = json.loads(dp.get_batch(con, run)["counts_json"])
    check("T10", "orphan quarantined from key list", counts["key_total"] == 1 and counts["dg_orphan_ids"] == ["F-GHOST"],
          counts.__str__())
    st, _ = publish(con, src, run)
    check("T10", "publish", st == "PUBLISHED")
    ghost = dp.read_doc(con, "F-GHOST")
    check("T10", "ghost never published", ghost["index"] is None and ghost["dg"] == [])
    src2 = dp.SyntheticSource()
    src2.create_doc("F-M1", d1, text="t", dg={"S.01": {"content": "c", "content_dt": d1}})
    run2 = dp.open_batch(con, src2, now=d1 + timedelta(minutes=30))
    dp.register_source(run2, src2)
    src2.dg_dirty = [{"fid": "", "dg_code": "S.01", "content_dt": d1, "content": "nullkey"}]
    try:
        dp.stage_batch(con, src2, run2)
        check("T10", "null-key row must fail", False, "no exception")
    except ValueError as e:
        step("T10", "null-key rejected at stage", str(e)[:80])
    check("T10", "batch FAILED", dp.get_batch(con, run2)["status"] == "FAILED")


# ---------------------------------------------------------------- T11 源漂移检测
def t11_source_drift():
    scenario("T11 源漂移检测", "暂存后源端又被修改 → 核对检出漂移判失败、不发布；下一批重抽后一致发布（§4.1.3）")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-N1", d1, text="v1", dg={"S.01": {"content": "c", "content_dt": d1}})
    src.create_doc("F-N2", d1, text="w1", dg={"S.02": {"content": "c2", "content_dt": d1}})
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)
    dp.stage_batch(con, src, run)
    d2 = d1 + timedelta(minutes=25)
    src.modify_doc("F-N1", d2, text="v2-drift")
    ok, issues = dp.verify_batch(con, src, run)
    check("T11", "drift detected -> FAILED", (not ok) and dp.get_batch(con, run)["status"] == "FAILED", str(issues)[:120])
    check("T11", "official untouched", dp.snapshot_official(con)["index_rows"] == 0)
    st3, msg3 = dp.publish_batch(con, run)
    check("T11", "drifted batch not publishable", st3 == "REJECTED", msg3 or "")
    run2 = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run2, src)
    st, msg = publish(con, src, run2)
    check("T11", "next batch clean publish", st == "PUBLISHED", msg or "")
    check("T11", "latest version published", dp.read_doc(con, "F-N1")["text"] == "v2-drift")
    check("T11", "N2 unaffected doc correct", dp.read_doc(con, "F-N2")["text"] == "w1")


# ---------------------------------------------------------------- T12 未校验就发布必须拒绝
def t12_publish_requires_verify():
    scenario("T12 未校验拒绝", "只暂存未核对（或校验后重新暂存导致尝试号变化）→ 发布一律拒绝")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-O1", d1, text="v1", dg={"S.01": {"content": "c", "content_dt": d1}})
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)
    dp.stage_batch(con, src, run)
    st1, msg1 = dp.publish_batch(con, run)
    check("T12", "unverified publish rejected", st1 == "REJECTED" and "verified" in (msg1 or ""), msg1 or "")
    check("T12", "nothing published", dp.snapshot_official(con)["index_rows"] == 0)
    ok, _ = dp.verify_batch(con, src, run)
    dp.stage_batch(con, src, run, attempt=2)  # 校验后又重新暂存 → 尝试号变化使校验失效
    st2, msg2 = dp.publish_batch(con, run)
    check("T12", "stale verified attempt rejected", st2 == "REJECTED", msg2 or "")
    ok2, _ = dp.verify_batch(con, src, run)
    st3, msg3 = dp.publish_batch(con, run)
    check("T12", "verified current attempt publishes", ok2 and st3 == "PUBLISHED", msg3 or "")


# ---------------------------------------------------------------- T13 键清单冻结
def t13_frozen_keylist():
    scenario("T13 清单冻结", "open 时刻冻结清单：生成后源端变化不入本批；重叠窗口由下一批补齐")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-P1", d1, text="p1", dg={"S.01": {"content": "c", "content_dt": d1}})
    run1 = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))  # high1 = d1+28
    dp.register_source(run1, src)
    high1 = dp.ts(dp.get_batch(con, run1)["win_high"])
    # 清单生成后的源端变化：一个晚到落在窗口内（< high1），一个落在窗口外（> high1）
    src.create_doc("F-P3", high1 - timedelta(minutes=1), text="p3-late")
    src.create_doc("F-P2", high1 + timedelta(minutes=1), text="p2-new")
    frozen = dp.frozen_keys(con, run1)["key_list"]
    check("T13", "frozen list excludes post-open changes", frozen == ["F-P1"], str(frozen))
    st, msg = publish(con, src, run1)
    check("T13", "batch1 publishes frozen list only", st == "PUBLISHED", msg or "")
    check("T13", "official has only F-P1",
          sorted(r[0] for r in con.execute("SELECT fid FROM ods_jhmr_file_index")) == ["F-P1"])
    run2 = dp.open_batch(con, src, now=d1 + timedelta(minutes=40))  # low2 = 水位-5分钟，覆盖晚到行
    dp.register_source(run2, src)
    frozen2 = dp.frozen_keys(con, run2)["key_list"]
    check("T13", "next batch picks up both", frozen2 == ["F-P2", "F-P3"], str(frozen2))
    st2, msg2 = publish(con, src, run2)
    check("T13", "batch2 publishes", st2 == "PUBLISHED", msg2 or "")
    check("T13", "all three docs present", dp.snapshot_official(con)["index_keys"] == 3)


# ---------------------------------------------------------------- T14 旧 DG 批晚到
def t14_old_dg_batch_late():
    scenario("T14 旧DG批晚到", "文书索引未变、仅 DG 更新：旧 DG 版本批晚到 → DG 版本保护拒绝，不覆盖新值")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-Q1", d1, text="t", dg={"S.01": {"content": "v1", "content_dt": d1}})
    old = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(old, src)
    dp.stage_batch(con, src, old)
    ok, _ = dp.verify_batch(con, src, old)
    check("T14", "old dg batch verified", ok)
    d2 = d1 + timedelta(hours=2)
    src.modify_dg_only("F-Q1", "S.01", d2, "v2")
    new = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(new, src)
    st, msg = publish(con, src, new)
    check("T14", "new dg batch published", st == "PUBLISHED", msg or "")
    check("T14", "official dg = v2", dp.read_doc(con, "F-Q1")["dg"] == [("S.01", "v2")])
    st2, msg2 = dp.publish_batch(con, old)
    check("T14", "late old dg batch rejected", st2 == "REJECTED" and "stale" in (msg2 or ""), msg2 or "")
    check("T14", "official dg still v2", dp.read_doc(con, "F-Q1")["dg"] == [("S.01", "v2")])
    check("T14", "old batch marked STALE", dp.get_batch(con, old)["status"] == "STALE")


# ---------------------------------------------------------------- T15 同批正文/DG 独立变化
def t15_text_and_dg_independent():
    scenario("T15 正文/DG 独立变化", "同批内 R1 仅正文变（索引刷新）、R2 仅 DG 变：互不影响，一次发布各自正确")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-R1", d1, text="r1-old", dg={"S.01": {"content": "keep", "content_dt": d1}})
    src.create_doc("F-R2", d1, text="r2-stable", dg={"S.02": {"content": "r2-old", "content_dt": d1}})
    dp.full_pipeline(con, src, now=d1 + timedelta(minutes=30))
    d2 = d1 + timedelta(hours=2)
    src.modify_doc("F-R1", d2, text="r1-new")                       # 仅正文变
    src.modify_dg_only("F-R2", "S.02", d2, "r2-new")                # 仅 DG 变
    run = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run, src)
    st, msg = publish(con, src, run)
    check("T15", "publish", st == "PUBLISHED", msg or "")
    r1, r2 = dp.read_doc(con, "F-R1"), dp.read_doc(con, "F-R2")
    check("T15", "R1 text updated, dg kept", r1["text"] == "r1-new" and r1["dg"] == [("S.01", "keep")], str(r1))
    check("T15", "R2 dg updated, text kept", r2["dg"] == [("S.02", "r2-new")] and r2["text"] == "r2-stable", str(r2))


# ---------------------------------------------------------------- T16 DG 子键减到零
def t16_dg_shrink_to_zero():
    scenario("T16 DG 减到零", "文书仅 1 条 DG 且被删光（索引同步刷新）→ 发布后该文书 DG 子键集合为空，索引/正文正常")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-S1", d1, text="t", dg={"S.09": {"content": "only", "content_dt": d1}})
    dp.full_pipeline(con, src, now=d1 + timedelta(minutes=30))
    check("T16", "1 subkey before", len(dp.read_doc(con, "F-S1")["dg"]) == 1)
    d2 = d1 + timedelta(hours=3)
    src.drop_dg_subkey("F-S1", "S.09")
    src.modify_doc("F-S1", d2, topic="cleaned")
    run = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run, src)
    st, msg = publish(con, src, run)
    check("T16", "publish", st == "PUBLISHED", msg or "")
    doc = dp.read_doc(con, "F-S1")
    check("T16", "dg subkeys now empty", doc["dg"] == [], str(doc["dg"]))
    check("T16", "index/text still correct", doc["index"][1] == "cleaned" and doc["text"] == "t")
    check("T16", "no orphan dg rows", dp.snapshot_official(con)["dg_rows"] == 0)


# ---------------------------------------------------------------- T17 回调失败后已提交水位保持
def t17_watermark_stable_after_callback_fail():
    scenario("T17 水位保持", "回调失败→恢复→已提交水位保持；随后的失败批次不回退水位，成功批才推进")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-T1", d1, text="v1", dg={"S.01": {"content": "c", "content_dt": d1}})
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)

    def boom():
        raise RuntimeError("callback endpoint down")

    st, _ = publish(con, src, run, cb=boom)
    check("T17", "commit then callback fail", st == "COMMIT_UNKNOWN")
    wm_before_recover = dp.snapshot_official(con)["watermark"]
    rec, _ = dp.recover_unknown_commit(con, run)
    wm_recovered = dp.snapshot_official(con)["watermark"]
    check("T17", "recovered", rec == "RECOVERED")
    check("T17", "watermark restored by recovery", wm_recovered == dp.get_batch(con, run)["win_high"],
          f"{wm_before_recover} -> {wm_recovered}")
    # 随后的失败批次不得回退/移动已提交水位
    d2 = d1 + timedelta(hours=2)
    src.create_doc("F-T2", d2, text="v2", dg={"S.02": {"content": "c2", "content_dt": d2}})
    src.dg_dirty = [{"fid": "F-T2", "dg_code": "S.02", "content_dt": d2, "content": "dup"}] * 2
    bad = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(bad, src)
    try:
        dp.stage_batch(con, src, bad)
    except sqlite3.IntegrityError:
        pass
    check("T17", "watermark unchanged after later failure",
          dp.snapshot_official(con)["watermark"] == wm_recovered, str(dp.snapshot_official(con)))
    src.dg_dirty = []
    st2, msg2 = publish(con, src, bad)
    check("T17", "retry publishes", st2 == "PUBLISHED", msg2 or "")
    check("T17", "watermark advanced only by success",
          dp.watermark(con) == dp.ts(dp.get_batch(con, bad)["win_high"]), str(dp.watermark(con)))



# ---------------------------------------------------------------- T18 月更/增量互斥
def t18_monthly_increment_mutex():
    scenario("T18 月更/增量互斥", "发布锁被月更占用时增量发布被拒；释放后增量正常（互斥不丢批）")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-U1", d1, text="u1", dg={"S.01": {"content": "c", "content_dt": d1}})
    inc = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(inc, src)
    dp.stage_batch(con, src, inc)
    dp.verify_batch(con, src, inc)
    check("T18", "monthly holds lock", dp.acquire_lock(con, "publish", "monthly-large-batch"))
    st, msg = dp.publish_batch(con, inc, lock_name="publish")
    check("T18", "increment rejected while monthly publishing", st == "REJECTED" and "lock" in (msg or ""), msg or "")
    check("T18", "nothing published under contention", dp.snapshot_official(con)["index_rows"] == 0)
    check("T18", "release lock", dp.release_lock(con, "publish", "monthly-large-batch"))
    st2, msg2 = dp.publish_batch(con, inc)
    check("T18", "increment publishes after release", st2 == "PUBLISHED", msg2 or "")


# ---------------------------------------------------------------- T19 键数超限
def t19_over_limit():
    scenario("T19 键数超限", "清单超过 max_docs → OVER_LIMIT 不暂存不发布；放宽上限可重试成功")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    for i in range(10):
        src.create_doc("F-V%02d" % i, d1, text="t%d" % i)
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30), max_docs=5)
    counts = json.loads(dp.get_batch(con, run)["counts_json"])
    check("T19", "over limit recorded", dp.get_batch(con, run)["status"] == "OVER_LIMIT" and counts["key_total"] == 10,
          counts.__str__())
    try:
        dp.stage_batch(con, src, run)
        check("T19", "staging must be refused", False, "no exception")
    except ValueError as e:
        step("T19", "stage refused", str(e)[:60])
    check("T19", "nothing staged/published", dp.snapshot_official(con)["index_rows"] == 0)
    run2 = dp.open_batch(con, src, now=d1 + timedelta(minutes=31), max_docs=20)
    dp.register_source(run2, src)
    st, msg = publish(con, src, run2)
    check("T19", "retry with higher limit succeeds", st == "PUBLISHED", msg or "")
    check("T19", "all 10 docs published", dp.snapshot_official(con)["index_keys"] == 10)


# ---------------------------------------------------------------- T20 拒绝留痕（超宽/漂移可重试）
def t20_reject_records():
    scenario("T20 拒绝留痕", "漂移/超宽键写入 stg_rejects 可重试记录；成功批不抹除历史记录")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-W1", d1, text="v1", dg={"S.01": {"content": "c", "content_dt": d1}})
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)
    dp.stage_batch(con, src, run)
    d2 = d1 + timedelta(minutes=10)
    src.modify_doc("F-W1", d2, text="v2")
    ok, issues = dp.verify_batch(con, src, run)
    check("T20", "drift batch FAILED", (not ok) and dp.get_batch(con, run)["status"] == "FAILED")
    rec = con.execute("SELECT batch_id, fid, reason FROM stg_rejects WHERE fid='F-W1'").fetchall()
    check("T20", "drift quarantine recorded", len(rec) >= 1 and rec[0][2] == "source_drift", str(rec))
    dp.quarantine_wide(con, run, ["F-WIDE-X"])
    rec2 = con.execute("SELECT COUNT(*) FROM stg_rejects WHERE reason='wide_topic_doctor_gt24B'").fetchone()[0]
    check("T20", "wide quarantine recorded", rec2 == 1, str(rec2))
    run2 = dp.open_batch(con, src, now=d2 + timedelta(minutes=30))
    dp.register_source(run2, src)
    st, msg = publish(con, src, run2)
    check("T20", "next batch clean publish", st == "PUBLISHED", msg or "")
    rec3 = con.execute("SELECT COUNT(*) FROM stg_rejects").fetchone()[0]
    check("T20", "records preserved for audit after recovery", rec3 >= 2, str(rec3))


# ---------------------------------------------------------------- T21 LOB 逐键内容对账
def t21_lob_reconcile():
    scenario("T21 LOB 对账", "发布后正文/DG 内容逐键与源一致；人为篡改正式表可被对账检出")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    src.create_doc("F-X1", d1, text="body-a", dg={"S.01": {"content": "dg-content", "content_dt": d1}})
    src.create_doc("F-X2", d1, text="body-b", dg=None)
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30))
    dp.register_source(run, src)
    st, msg = publish(con, src, run)
    check("T21", "publish", st == "PUBLISHED", msg or "")
    bad = dp.reconcile_lob(con, src, ["F-X1", "F-X2"])
    check("T21", "reconcile clean after publish", bad == [], str(bad))
    con.execute("UPDATE ods_jhmr_file_content_text SET mr_content='tampered' WHERE fid='F-X1'")
    con.commit()
    bad2 = dp.reconcile_lob(con, src, ["F-X1", "F-X2"])
    check("T21", "tampering detected", ("F-X1", "text") in bad2, str(bad2))


# ---------------------------------------------------------------- T22 共享清单端到端
def t22_shared_keys_end_to_end():
    scenario("T22 共享清单端到端", "keys_table 模式：控制入口写一次清单，三表按同一份清单抽取且键集合完全一致")
    con, src = fresh_db(), dp.SyntheticSource()
    d1 = BASE
    keys = ["F-Y1", "F-Y2", "F-Y3"]
    for k in keys:
        src.create_doc(k, d1, text="t-%s" % k, dg={"S.01": {"content": "c-" + k, "content_dt": d1}})
        con.execute("INSERT INTO stg_doc_keys VALUES(?,?)", ("k1", k))
    con.commit()
    run = dp.open_batch(con, src, now=d1 + timedelta(minutes=30), key_source="keys_table", keys_batch="k1")
    dp.register_source(run, src)
    frozen = dp.frozen_keys(con, run)["key_list"]
    check("T22", "frozen list from keys table", frozen == sorted(keys), str(frozen))
    st, msg = publish(con, src, run)
    check("T22", "publish", st == "PUBLISHED", msg or "")
    idx = sorted(r[0] for r in con.execute("SELECT fid FROM ods_jhmr_file_index"))
    txt = sorted(r[0] for r in con.execute("SELECT fid FROM ods_jhmr_file_content_text"))
    dgt = sorted(set(r[0] for r in con.execute("SELECT fid FROM ods_jhmr_file_content_dg")))
    check("T22", "three tables share the exact key set", idx == txt == dgt == sorted(keys),
          "idx=%s txt=%s dg=%s" % (idx, txt, dgt))


SCENARIOS = [t1_new_publish, t2_rerun_twice, t3_dg_only_update, t4_dg_subkey_shrink, t5_logical_delete,
             t6_old_doc_modified, t7_failures, t8_callback_crash, t9_stale_batch_rejected, t10_orphan_and_null,
             t11_source_drift, t12_publish_requires_verify, t13_frozen_keylist, t14_old_dg_batch_late,
             t15_text_and_dg_independent, t16_dg_shrink_to_zero, t17_watermark_stable_after_callback_fail,
             t18_monthly_increment_mutex, t19_over_limit, t20_reject_records, t21_lob_reconcile,
             t22_shared_keys_end_to_end]


def main():
    EVID_DIR.mkdir(exist_ok=True)
    t0 = time.time()
    for fn in SCENARIOS:
        try:
            fn()
        except Exception as e:  # 场景自身异常也算失败
            RESULTS[-1]["ok"] = False
            RESULTS[-1]["failures"].append(f"unhandled: {e!r}")
            print(f"    [!] unhandled: {e!r}")
    passed = sum(1 for r in RESULTS if r["ok"])
    print("\n" + "=" * 72)
    for r in RESULTS:
        print(f"  {'PASS' if r['ok'] else 'FAIL'}  {r['scenario']}"
              + ("" if r["ok"] else f"  -> {r['failures']}"))
    print(f"  {passed}/{len(RESULTS)} scenarios passed in {time.time() - t0:.1f}s")
    out = {"drill_time": datetime.now().isoformat(timespec="seconds"),
           "pipeline": "doc_pipeline.py (合成源+SQLite 隔离; 冻结清单/VERIFIED 门/三表漂移与旧批保护)",
           "summary": f"{passed}/{len(RESULTS)}",
           "results": RESULTS}
    path = EVID_DIR / f"drill_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  evidence -> {path}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
