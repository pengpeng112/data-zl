# -*- coding: utf-8 -*-
"""61 号 B1 隔离验证包：最小批次管道（B1 补强版，2026-12-04）。

按主计划 §4.1 实现：
  固定批次（run_id / 上次成功上限 / 本次冻结上限）→ open 时生成并冻结共享文书键清单与尝试号
  → 索引/正文/受影响文书完整 DG 集合按同一份冻结清单抽到暂存（携带批次号与尝试号）
  → 逐键核对 + 三表源端漂移检测 → 仅"当前尝试已校验(VERIFIED)"可发布
  → 单事务发布三表并同事务推进成功水位；回调失败记 COMMIT_UNKNOWN，按 run_id 回读恢复。

本版新增（对照 61号完成情况与后续计划_20261204.md 的 B1 补强要求）：
  * 键清单在 open 时冻结入台账（key_list_json），stage/verify/publish 全程使用同一份；
  * 发布门：只有 VERIFIED 且 attempt == verified_attempt 的批次可发布（未校验/旧尝试一律拒绝）；
  * 漂移检测覆盖索引修改时间、正文内容、DG 全部子键（版本+内容）；
  * 旧批保护覆盖三表：索引版本旧、DG content_dt 旧、正文内容不一致且索引版本相同 → STALE 拒绝。

隔离实现：合成源（模拟嘉和 Vastbase 行为）+ SQLite 目标（模拟 ODS 三张正式表 + 三张暂存表 + 批次台账）。
生产 Oracle/DataX 侧等价物见 oracle_publish_template.sql（完整 DDL，类型对齐两侧实测列）。
只用标准库；运行入口见 run_drill.py。不含凭据与患者数据。
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

EPOCH = datetime(2026, 1, 1)

ORG = "49557032X"  # 固定机构，与生产口径一致


# ---------------------------------------------------------------- 合成源（模拟 Vastbase）
@dataclass
class SrcDoc:
    fid: str
    create_dt: datetime
    modify_dt: datetime
    delete_flag: int = 0
    topic: str = ""
    text: Optional[str] = None  # None 表示源端无正文行
    dg: dict = field(default_factory=dict)  # dg_code -> {"content": str, "content_dt": datetime}


class SyntheticSource:
    """模拟源库：键发现逻辑与生产 SQL 语义一致（左闭右开窗口）。"""

    def __init__(self):
        self.docs: dict[str, SrcDoc] = {}
        self.fail_fetch_text = False      # 注入：正文源查询超时
        self.dg_dirty: list[dict] = []    # 注入：脏 DG 行（重复键/空键）
        self.orphan_dg: list[dict] = []   # 注入：无索引行的孤儿 DG

    # ---- 造数操作（模拟嘉和端行为） ----
    def create_doc(self, fid, create_dt, text="t", dg=None, topic="", delete_flag=0):
        d = SrcDoc(fid=fid, create_dt=create_dt, modify_dt=create_dt, topic=topic,
                   text=text, dg=dg or {}, delete_flag=delete_flag)
        self.docs[fid] = d
        return d

    def modify_doc(self, fid, modify_dt, **kw):
        d = self.docs[fid]
        d.modify_dt = modify_dt
        for k, v in kw.items():
            setattr(d, k, v)

    def modify_dg_only(self, fid, dg_code, content_dt, content):
        self.docs[fid].dg[dg_code] = {"content": content, "content_dt": content_dt}

    def drop_dg_subkey(self, fid, dg_code):
        self.docs[fid].dg.pop(dg_code, None)

    # ---- §4.1.2 键发现：三个信号窗口合并去重（open 时调用一次并冻结） ----
    def discover_keys(self, low: datetime, high: datetime) -> dict:
        modified, created, dg_only = [], [], []
        for d in self.docs.values():
            hit = False
            if low <= d.modify_dt < high:
                modified.append(d.fid)
                hit = True
            if low <= d.create_dt < high:
                created.append(d.fid)
                hit = True
            if not hit:
                for row in d.dg.values():
                    if low <= row["content_dt"] < high:
                        dg_only.append(d.fid)
                        break
        null_key_rows = 0  # 合成源 fid 恒非空；生产通道对双空时间/空 ID 单独计数并进异常队列
        orphan = sorted({r["fid"] for r in self.orphan_dg})
        return {
            "key_list": sorted(set(modified) | set(created) | set(dg_only)),
            "modified": sorted(set(modified)),
            "created": sorted(set(created)),
            "dg_only": sorted(set(dg_only)),
            "null_key_rows": null_key_rows,
            "dg_orphan_ids": orphan,
        }

    # ---- 三份抽取（调用方传入冻结清单） ----
    def fetch_index(self, ids):
        return [dict(fid=d.fid, topic=d.topic, create_dt=d.create_dt, modify_dt=d.modify_dt,
                     delete_flag=d.delete_flag)
                for d in (self.docs[i] for i in ids)]

    def fetch_text(self, ids):
        if self.fail_fetch_text:
            raise RuntimeError("simulated source timeout on jhmr_file_content_text")
        return [dict(fid=d.fid, mr_content=d.text)
                for d in (self.docs[i] for i in ids) if d.text is not None]

    def fetch_dg(self, ids):
        rows = []
        for i in ids:
            for code, row in self.docs[i].dg.items():
                rows.append(dict(fid=i, dg_code=code, content_dt=row["content_dt"], content=row["content"]))
        rows.extend(dict(r) for r in self.dg_dirty)
        return rows

    def current_snapshot(self, ids):
        """生产等价 SQL：按 ID 回读源端当前版本（§4.1.3 漂移检测，覆盖索引/正文/DG）。"""
        snap = {}
        for i in ids:
            if i not in self.docs:
                continue
            d = self.docs[i]
            snap[i] = {
                "modify": d.modify_dt.isoformat(),
                "text": d.text,
                "dg": {c: (r["content_dt"].isoformat(), r["content"]) for c, r in d.dg.items()},
            }
        return snap


# ---------------------------------------------------------------- 目标库（模拟 ODS）
SCHEMA = """
CREATE TABLE IF NOT EXISTS stg_batch(
  run_id TEXT PRIMARY KEY, attempt INTEGER, win_low TEXT, win_high TEXT, org TEXT,
  status TEXT, verified_attempt INTEGER, key_list_json TEXT, counts_json TEXT, error TEXT,
  created_at TEXT, published_at TEXT);
CREATE TABLE IF NOT EXISTS stg_doc_index(
  batch_id TEXT, fid TEXT, topic TEXT, create_dt TEXT, modify_dt TEXT, delete_flag INTEGER,
  attempt INTEGER, PRIMARY KEY(batch_id, fid));
CREATE TABLE IF NOT EXISTS stg_doc_text(
  batch_id TEXT, fid TEXT, mr_content TEXT, attempt INTEGER, PRIMARY KEY(batch_id, fid));
CREATE TABLE IF NOT EXISTS stg_doc_dg(
  batch_id TEXT, fid TEXT, dg_code TEXT, content_dt TEXT, content TEXT, attempt INTEGER,
  PRIMARY KEY(batch_id, fid, dg_code));
CREATE TABLE IF NOT EXISTS stg_doc_keys(
  batch_id TEXT, fid TEXT, PRIMARY KEY(batch_id, fid));
CREATE TABLE IF NOT EXISTS stg_rejects(
  batch_id TEXT, fid TEXT, reason TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS stg_locks(
  name TEXT PRIMARY KEY, holder TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS ods_jhmr_file_index(
  fid TEXT PRIMARY KEY, topic TEXT, create_dt TEXT, modify_dt TEXT, delete_flag INTEGER);
CREATE TABLE IF NOT EXISTS ods_jhmr_file_content_text(
  fid TEXT PRIMARY KEY, mr_content TEXT);
CREATE TABLE IF NOT EXISTS ods_jhmr_file_content_dg(
  fid TEXT, dg_code TEXT, content_dt TEXT, content TEXT, PRIMARY KEY(fid, dg_code));
"""


def connect(path=":memory:") -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    con.commit()
    return con


def ts(v: str) -> datetime:
    return datetime.fromisoformat(v)


# ---------------------------------------------------------------- 批次台账与水位
BATCH_COLS = ("run_id", "attempt", "win_low", "win_high", "org", "status", "verified_attempt",
              "key_list_json", "counts_json", "error", "created_at", "published_at")


def get_batch(con, run_id) -> dict:
    row = con.execute(
        "SELECT run_id,attempt,win_low,win_high,org,status,verified_attempt,key_list_json,"
        "counts_json,error,created_at,published_at FROM stg_batch WHERE run_id=?", (run_id,)).fetchone()
    if row is None:
        raise KeyError(run_id)
    return dict(zip(BATCH_COLS, row))


def frozen_keys(con, run_id) -> dict:
    return json.loads(get_batch(con, run_id)["key_list_json"])


def watermark(con) -> Optional[datetime]:
    """成功水位 = 已发布批次的最大冻结上限。失败批次不推进（状态机保证）。"""
    row = con.execute("SELECT MAX(win_high) FROM stg_batch WHERE status='PUBLISHED'").fetchone()
    return ts(row[0]) if row and row[0] else None


def open_batch(con, src, *, win_low=None, win_high=None, now=None,
               overlap_min=5, protect_min=2, org=ORG, max_docs=None,
               key_source="discover", keys_batch=None) -> str:
    """键清单只生成一次并冻结。key_source:
    - 'discover': 三个信号窗口合并（增量形态）
    - 'keys_table': 从 stg_doc_keys 读取 keys_batch 已写入的清单（B3 托管形态，控制入口先写清单）
    max_docs 超限 → 状态 OVER_LIMIT（不暂存不发布），缩小窗口/分批后可重试。"""
    now = now or datetime.now()
    wm = watermark(con)
    high = win_high or (now - timedelta(minutes=protect_min))
    low = win_low if win_low is not None else ((wm - timedelta(minutes=overlap_min)) if wm else EPOCH)
    run_id = "run-" + now.strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    if key_source == "keys_table":
        key_list = sorted(r[0] for r in con.execute("SELECT fid FROM stg_doc_keys WHERE batch_id=?", (keys_batch,)))
        keys = {"key_list": key_list, "modified": [], "created": [], "dg_only": [],
                "null_key_rows": 0, "dg_orphan_ids": [], "source": "keys_table:" + (keys_batch or "")}
    else:
        keys = src.discover_keys(low, high)
    n = len(keys["key_list"])
    status = "DISCOVERED"
    if max_docs is not None and n > max_docs:
        status = "OVER_LIMIT"
    counts = {"win_low": low.isoformat(), "win_high": high.isoformat(),
              "key_total": n, "max_docs": max_docs,
              "modified": len(keys["modified"]), "created": len(keys["created"]),
              "dg_only": len(keys["dg_only"]), "null_key_rows": keys["null_key_rows"],
              "dg_orphan_ids": keys["dg_orphan_ids"]}
    con.execute("INSERT INTO stg_batch VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, 0, low.isoformat(), high.isoformat(), org, status, None,
                 json.dumps(keys, ensure_ascii=False), json.dumps(counts, ensure_ascii=False),
                 "over limit: %d keys > max_docs %s" % (n, max_docs) if status == "OVER_LIMIT" else None,
                 now.isoformat(), None))
    con.commit()
    return run_id


# ---------------------------------------------------------------- 暂存（按冻结清单抽取）
def stage_batch(con, src, run_id, *, attempt=None):
    b = get_batch(con, run_id)
    if b["status"] == "PUBLISHED":
        raise ValueError("refuse to restage a published batch")
    if b["status"] == "OVER_LIMIT":
        raise ValueError("batch over key limit (OVER_LIMIT); narrow window/split batch or raise max_docs, then retry")
    keys = frozen_keys(con, run_id)
    key_list = keys["key_list"]
    attempt = attempt or (b["attempt"] + 1)
    try:
        # 独立尝试号：先清同批旧暂存行，防止旧尝试的行混入（§6）；暂存主键含批次号，多批可并存
        for t in ("stg_doc_index", "stg_doc_text", "stg_doc_dg"):
            con.execute(f"DELETE FROM {t} WHERE batch_id=?", (run_id,))
        for r in src.fetch_index(key_list):
            con.execute("INSERT INTO stg_doc_index VALUES(?,?,?,?,?,?,?)",
                        (run_id, r["fid"], r["topic"], r["create_dt"].isoformat(), r["modify_dt"].isoformat(),
                         r["delete_flag"], attempt))
        for r in src.fetch_text(key_list):
            con.execute("INSERT INTO stg_doc_text VALUES(?,?,?,?)",
                        (run_id, r["fid"], r["mr_content"], attempt))
        for r in src.fetch_dg(key_list):
            if not r["fid"] or not r["dg_code"]:
                raise ValueError(f"dirty dg row with null key: {r!r}")
            con.execute("INSERT INTO stg_doc_dg VALUES(?,?,?,?,?,?)",
                        (run_id, r["fid"], r["dg_code"], r["content_dt"].isoformat(), r["content"], attempt))
        n_idx = con.execute("SELECT COUNT(*) FROM stg_doc_index WHERE batch_id=?", (run_id,)).fetchone()[0]
        n_txt = con.execute("SELECT COUNT(*) FROM stg_doc_text WHERE batch_id=?", (run_id,)).fetchone()[0]
        n_dg = con.execute("SELECT COUNT(*) FROM stg_doc_dg WHERE batch_id=?", (run_id,)).fetchone()[0]
        counts = dict(json.loads(b["counts_json"]))
        counts.update({"staged_index": n_idx, "staged_text": n_txt, "staged_dg": n_dg, "attempt": attempt})
        con.execute("UPDATE stg_batch SET attempt=?, status='STAGED', verified_attempt=NULL,"
                    " error=NULL, counts_json=? WHERE run_id=?",
                    (attempt, json.dumps(counts, ensure_ascii=False), run_id))
        con.commit()
    except Exception as e:  # 暂存失败：批次置 FAILED，正式表与水位不动
        con.rollback()
        con.execute("UPDATE stg_batch SET status='FAILED', error=? WHERE run_id=?",
                    (f"stage failed: {e}", run_id))
        con.commit()
        raise
    return attempt


# ---------------------------------------------------------------- 逐键核对 + 三表漂移检测
def verify_batch(con, src, run_id):
    b = get_batch(con, run_id)
    keys = frozen_keys(con, run_id)
    key_set = set(keys["key_list"])
    issues = []
    stg_idx = {r[0] for r in con.execute("SELECT fid FROM stg_doc_index WHERE batch_id=?", (run_id,))}
    if stg_idx != key_set:
        issues.append(f"index keys mismatch: missing={sorted(key_set - stg_idx)} extra={sorted(stg_idx - key_set)}")
    src_text_ids = {r["fid"] for r in src.fetch_text(sorted(key_set))}
    stg_text = {r[0] for r in con.execute("SELECT fid FROM stg_doc_text WHERE batch_id=?", (run_id,))}
    if stg_text != src_text_ids:
        issues.append(f"text keys mismatch: missing={sorted(src_text_ids - stg_text)} extra={sorted(stg_text - src_text_ids)}")
    src_dg: dict[str, set] = {}
    for r in src.fetch_dg(sorted(key_set)):
        if r["fid"] in key_set:
            src_dg.setdefault(r["fid"], set()).add(r["dg_code"])
    stg_dg: dict[str, set] = {}
    for fid, code in con.execute("SELECT fid,dg_code FROM stg_doc_dg WHERE batch_id=?", (run_id,)):
        stg_dg.setdefault(fid, set()).add(code)
    for fid in sorted(key_set):
        if src_dg.get(fid, set()) != stg_dg.get(fid, set()):
            issues.append(f"dg subkey set mismatch for {fid}: src={sorted(src_dg.get(fid, set()))} stg={sorted(stg_dg.get(fid, set()))}")
    n_null = con.execute("SELECT COUNT(*) FROM stg_doc_dg WHERE batch_id=? AND (fid IS NULL OR dg_code IS NULL)",
                         (run_id,)).fetchone()[0]
    if n_null:
        issues.append(f"null dg keys: {n_null}")
    n_orphan = con.execute("SELECT COUNT(*) FROM stg_doc_dg WHERE batch_id=? AND fid NOT IN"
                           " (SELECT fid FROM stg_doc_index WHERE batch_id=?)", (run_id, run_id)).fetchone()[0]
    if n_orphan:
        issues.append(f"dg rows without index key: {n_orphan}")
        for (fid,) in con.execute("SELECT DISTINCT fid FROM stg_doc_dg WHERE batch_id=? AND fid NOT IN"
                                  " (SELECT fid FROM stg_doc_index WHERE batch_id=?)", (run_id, run_id)):
            quarantine(con, run_id, fid, "orphan_dg_no_index")
    # §4.1.3：发布前回读源端当前版本，漂移检测覆盖索引修改时间、正文内容、DG 子键版本与内容
    cur = src.current_snapshot(sorted(key_set))
    for fid in sorted(key_set):
        s_mod = con.execute("SELECT modify_dt FROM stg_doc_index WHERE batch_id=? AND fid=?",
                            (run_id, fid)).fetchone()
        s_txt = con.execute("SELECT mr_content FROM stg_doc_text WHERE batch_id=? AND fid=?",
                            (run_id, fid)).fetchone()
        s_dg = {c: (cdt, content) for c, cdt, content in con.execute(
            "SELECT dg_code,content_dt,content FROM stg_doc_dg WHERE batch_id=? AND fid=?", (run_id, fid))}
        c = cur.get(fid)
        if c is None:
            issues.append(f"source key vanished after extraction: {fid}")
            quarantine(con, run_id, fid, "source_vanished")
            continue
        drifted = False
        if s_mod and s_mod[0] != c["modify"]:
            issues.append(f"source drifted (index version) for {fid}"); drifted = True
        if (s_txt[0] if s_txt else None) != c["text"]:
            issues.append(f"source drifted (text content) for {fid}"); drifted = True
        if s_dg != c["dg"]:
            issues.append(f"source drifted (dg subkeys) for {fid}"); drifted = True
        if drifted:
            quarantine(con, run_id, fid, "source_drift")
    if issues:
        con.execute("UPDATE stg_batch SET status='FAILED', error=? WHERE run_id=?",
                    (json.dumps(issues, ensure_ascii=False), run_id))
        con.commit()
        return False, issues
    # 核对通过：仅当前尝试获得发布资格
    con.execute("UPDATE stg_batch SET status='VERIFIED', verified_attempt=attempt WHERE run_id=?", (run_id,))
    con.commit()
    return True, []


def quarantine(con, run_id, fid, reason):
    """超宽/漂移/孤儿等键的隔离留痕（可重试：下一批重新命中即恢复）。"""
    con.execute("INSERT INTO stg_rejects VALUES(?,?,?,?)",
                (run_id, fid, reason, datetime.now().isoformat(timespec="seconds")))
    con.commit()


def quarantine_wide(con, run_id, fids):
    """超宽键（如 TOPIC_DOCTOR_NAME>24B）批量登记，生产由清单生成 SQL 的 LENGTHB 判定触发。"""
    for fid in fids:
        quarantine(con, run_id, fid, "wide_topic_doctor_gt24B")


def acquire_lock(con, name, holder) -> bool:
    try:
        con.execute("INSERT INTO stg_locks VALUES(?,?,?)",
                    (name, holder, datetime.now().isoformat(timespec="seconds")))
        con.commit()
        return True
    except sqlite3.IntegrityError:
        return False


def release_lock(con, name, holder):
    n = con.execute("DELETE FROM stg_locks WHERE name=? AND holder=?", (name, holder)).rowcount
    con.commit()
    return n > 0


def reconcile_lob(con, src, fids):
    """LOB 逐键内容对账：正式表正文/DG 与源端当前值逐键比对，返回不一致键列表（不回传内容）。"""
    snap = src.current_snapshot(fids)
    bad = []
    for fid in fids:
        o_txt = con.execute("SELECT mr_content FROM ods_jhmr_file_content_text WHERE fid=?", (fid,)).fetchone()
        s_txt = snap.get(fid, {}).get("text")
        if (o_txt[0] if o_txt else None) != s_txt:
            bad.append((fid, "text"))
        o_dg = {c: (cdt, content) for c, cdt, content in con.execute(
            "SELECT dg_code,content_dt,content FROM ods_jhmr_file_content_dg WHERE fid=?", (fid,))}
        s_dg = snap.get(fid, {}).get("dg", {})
        if {c: v for c, v in o_dg.items()} != s_dg:
            bad.append((fid, "dg"))
    return bad


# ---------------------------------------------------------------- 单事务发布（含水位）
def publish_batch(con, run_id, *, text_removal="retain", cb=None, fail=None, lock_name=None):
    b = get_batch(con, run_id)
    if b["status"] == "PUBLISHED":
        return "REJECTED", "batch already published (idempotent guard)"
    if b["status"] != "VERIFIED":
        return "REJECTED", f"batch status={b['status']}, publish requires a verified current attempt"
    if b["attempt"] != b["verified_attempt"]:
        return "REJECTED", f"attempt {b['attempt']} != verified attempt {b['verified_attempt']}"
    if lock_name and not acquire_lock(con, lock_name, run_id):
        return "REJECTED", f"publish lock '{lock_name}' held by another publisher (月更/增量互斥)"
    # 旧批保护覆盖三表：索引版本旧 / DG 子键 content_dt 旧 / 正文不一致且索引版本相同
    keys = frozen_keys(con, run_id)["key_list"]
    stale = []
    for fid, mdt in con.execute("SELECT fid,modify_dt FROM stg_doc_index WHERE batch_id=?", (run_id,)):
        o = con.execute("SELECT modify_dt FROM ods_jhmr_file_index WHERE fid=?", (fid,)).fetchone()
        if o and mdt < o[0]:
            stale.append(f"{fid}:index")
        for code, cdt in con.execute("SELECT dg_code,content_dt FROM stg_doc_dg WHERE batch_id=? AND fid=?",
                                     (run_id, fid)):
            od = con.execute("SELECT content_dt FROM ods_jhmr_file_content_dg WHERE fid=? AND dg_code=?",
                             (fid, code)).fetchone()
            if od and cdt < od[0]:
                stale.append(f"{fid}:dg:{code}")
        s_txt = con.execute("SELECT mr_content FROM stg_doc_text WHERE batch_id=? AND fid=?", (run_id, fid)).fetchone()
        o_txt = con.execute("SELECT mr_content FROM ods_jhmr_file_content_text WHERE fid=?", (fid,)).fetchone()
        if o and o_txt and s_txt and o_txt[0] != s_txt[0] and mdt == o[0]:
            stale.append(f"{fid}:text-ambiguous")
    if stale:
        if lock_name: release_lock(con, lock_name, run_id)
        con.execute("UPDATE stg_batch SET status='STALE', error=? WHERE run_id=?",
                    (f"stale keys: {stale[:10]}", run_id))
        con.commit()
        return "REJECTED", f"stale batch: {len(stale)} table-key(s) already newer in official tables"
    try:
        con.execute("BEGIN")
        for fid, topic, cdt, mdt, dflag in con.execute(
                "SELECT fid,topic,create_dt,modify_dt,delete_flag FROM stg_doc_index WHERE batch_id=?", (run_id,)):
            con.execute("INSERT INTO ods_jhmr_file_index VALUES(?,?,?,?,?)"
                        " ON CONFLICT(fid) DO UPDATE SET topic=excluded.topic, create_dt=excluded.create_dt,"
                        " modify_dt=excluded.modify_dt, delete_flag=excluded.delete_flag",
                        (fid, topic, cdt, mdt, dflag))
        if fail == "publish_crash_mid":
            raise RuntimeError("simulated crash inside publish transaction")
        for fid, mc in con.execute("SELECT fid,mr_content FROM stg_doc_text WHERE batch_id=?", (run_id,)):
            con.execute("INSERT INTO ods_jhmr_file_content_text VALUES(?,?)"
                        " ON CONFLICT(fid) DO UPDATE SET mr_content=excluded.mr_content", (fid, mc))
        if text_removal == "remove":  # 业务规则确认后才启用
            con.execute("DELETE FROM ods_jhmr_file_content_text WHERE fid IN"
                        " (SELECT fid FROM stg_doc_index WHERE batch_id=?) AND fid NOT IN"
                        " (SELECT fid FROM stg_doc_text WHERE batch_id=?)", (run_id, run_id))
        # DG：受影响文书（冻结清单）完整子键集合合并——先收回清单内文书在暂存集合之外的旧子键，再整体 upsert。
        # 注意以清单为基准而非暂存行：文书 DG 被源端删光时暂存无行，仍须收回其全部旧子键（T16）。
        con.execute("DELETE FROM ods_jhmr_file_content_dg WHERE fid IN"
                    " (SELECT fid FROM stg_doc_index WHERE batch_id=?) AND (fid,dg_code) NOT IN"
                    " (SELECT fid,dg_code FROM stg_doc_dg WHERE batch_id=?)", (run_id, run_id))
        for fid, code, cdt, content in con.execute(
                "SELECT fid,dg_code,content_dt,content FROM stg_doc_dg WHERE batch_id=?", (run_id,)):
            con.execute("INSERT INTO ods_jhmr_file_content_dg VALUES(?,?,?,?)"
                        " ON CONFLICT(fid,dg_code) DO UPDATE SET content_dt=excluded.content_dt,"
                        " content=excluded.content", (fid, code, cdt, content))
        # 成功水位与数据同一事务推进
        con.execute("UPDATE stg_batch SET status='PUBLISHED', published_at=? WHERE run_id=?",
                    (datetime.now().isoformat(), run_id))
        con.commit()
    except Exception as e:
        con.rollback()
        if lock_name: release_lock(con, lock_name, run_id)
        con.execute("UPDATE stg_batch SET status='FAILED', error=? WHERE run_id=?",
                    (f"publish rolled back: {e}", run_id))
        con.commit()
        raise
    if lock_name: release_lock(con, lock_name, run_id)
    if cb is not None:
        try:
            cb()
        except Exception as e:  # 提交后回调中断：数据已提交，状态记 COMMIT_UNKNOWN，靠 run_id 回读恢复
            if lock_name: release_lock(con, lock_name, run_id)
            con.execute("UPDATE stg_batch SET status='COMMIT_UNKNOWN', error=? WHERE run_id=?",
                        (f"callback failed after commit: {e}", run_id))
            con.commit()
            return "COMMIT_UNKNOWN", str(e)
    return "PUBLISHED", None


def reset_for_publish_retry(con, run_id):
    """发布事务回滚后（数据未动），恢复同一已校验尝试的发布资格。"""
    b = get_batch(con, run_id)
    if b["status"] == "FAILED" and (b["error"] or "").startswith("publish rolled back"):
        con.execute("UPDATE stg_batch SET status='VERIFIED', verified_attempt=attempt WHERE run_id=?", (run_id,))
        con.commit()
        return True
    return False


def recover_unknown_commit(con, run_id):
    """提交结果不明：先按 run_id 回读；逐键与暂存一致 → 判已提交并补记水位，否则重走校验后幂等重发布。"""
    b = get_batch(con, run_id)
    if b["status"] != "COMMIT_UNKNOWN":
        return "SKIP", f"status={b['status']}"
    keys = frozen_keys(con, run_id)["key_list"]
    mismatch = []
    for fid in keys:
        s = con.execute("SELECT topic,create_dt,modify_dt,delete_flag FROM stg_doc_index WHERE batch_id=? AND fid=?",
                        (run_id, fid)).fetchone()
        o = con.execute("SELECT topic,create_dt,modify_dt,delete_flag FROM ods_jhmr_file_index WHERE fid=?",
                        (fid,)).fetchone()
        if s != o:
            mismatch.append(fid)
        s_txt = con.execute("SELECT mr_content FROM stg_doc_text WHERE batch_id=? AND fid=?", (run_id, fid)).fetchone()
        o_txt = con.execute("SELECT mr_content FROM ods_jhmr_file_content_text WHERE fid=?", (fid,)).fetchone()
        if (s_txt[0] if s_txt else None) != (o_txt[0] if o_txt else None):
            mismatch.append(fid)
        sdg = sorted((r[0], r[1]) for r in con.execute(
            "SELECT dg_code,content FROM stg_doc_dg WHERE batch_id=? AND fid=?", (run_id, fid)))
        odg = sorted((r[0], r[1]) for r in con.execute(
            "SELECT dg_code,content FROM ods_jhmr_file_content_dg WHERE fid=?", (fid,)))
        if sdg != odg:
            mismatch.append(fid)
    if mismatch:
        con.execute("UPDATE stg_batch SET status='STAGED', verified_attempt=NULL, error=NULL WHERE run_id=?", (run_id,))
        con.commit()
        verify_batch(con, _source_of(con, run_id), run_id)
        publish_batch(con, run_id)
        return "REPUBLISHED", f"keys not fully committed: {sorted(set(mismatch))}"
    con.execute("UPDATE stg_batch SET status='PUBLISHED', published_at=? WHERE run_id=?",
                (datetime.now().isoformat(), run_id))
    con.commit()
    return "RECOVERED", None


def _source_of(con, run_id):
    """演练辅助：恢复 con 绑定的合成源（真实部署中该引用由控制入口持有）。"""
    return _SOURCE_REGISTRY.get(run_id)


_SOURCE_REGISTRY: dict[str, SyntheticSource] = {}


def register_source(run_id, src):
    _SOURCE_REGISTRY[run_id] = src


# ---------------------------------------------------------------- 快照与回读（对账/验收用）
def snapshot_official(con) -> dict:
    wm = watermark(con)
    return {
        "index_rows": con.execute("SELECT COUNT(*) FROM ods_jhmr_file_index").fetchone()[0],
        "index_keys": con.execute("SELECT COUNT(DISTINCT fid) FROM ods_jhmr_file_index").fetchone()[0],
        "text_rows": con.execute("SELECT COUNT(*) FROM ods_jhmr_file_content_text").fetchone()[0],
        "dg_rows": con.execute("SELECT COUNT(*) FROM ods_jhmr_file_content_dg").fetchone()[0],
        "dg_keys": con.execute("SELECT COUNT(DISTINCT fid||'|'||dg_code) FROM ods_jhmr_file_content_dg").fetchone()[0],
        "watermark": wm.isoformat() if wm else None,
    }


def dump_official(con) -> dict:
    return {
        "index": sorted(con.execute("SELECT fid,topic,create_dt,modify_dt,delete_flag FROM ods_jhmr_file_index")),
        "text": sorted(con.execute("SELECT fid,mr_content FROM ods_jhmr_file_content_text")),
        "dg": sorted(con.execute("SELECT fid,dg_code,content_dt,content FROM ods_jhmr_file_content_dg")),
    }


def read_doc(con, fid) -> dict:
    idx = con.execute("SELECT fid,topic,modify_dt,delete_flag FROM ods_jhmr_file_index WHERE fid=?", (fid,)).fetchone()
    txt = con.execute("SELECT mr_content FROM ods_jhmr_file_content_text WHERE fid=?", (fid,)).fetchone()
    dg = sorted(con.execute("SELECT dg_code,content FROM ods_jhmr_file_content_dg WHERE fid=?", (fid,)))
    return {"index": idx, "text": txt[0] if txt else None, "dg": dg}


def full_pipeline(con, src, *, now=None, cb=None, fail=None, text_removal="retain",
                  win_low=None, win_high=None, overlap_min=5, protect_min=2):
    """标准一键流程：open→stage→verify→publish（演练与 B2 控制入口同构）。"""
    run_id = open_batch(con, src, now=now, win_low=win_low, win_high=win_high,
                        overlap_min=overlap_min, protect_min=protect_min)
    register_source(run_id, src)
    stage_batch(con, src, run_id)
    ok, issues = verify_batch(con, src, run_id)
    if not ok:
        return run_id, ("VERIFY_FAILED", json.dumps(issues, ensure_ascii=False))
    st, msg = publish_batch(con, run_id, cb=cb, fail=fail, text_removal=text_removal)
    return run_id, (st, msg)
