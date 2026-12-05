# -*- coding: utf-8 -*-
"""阶段5-3/4/5：候选分批导入（55×5000）→ 幂等复验一批 → 分布回读。
容器内执行；一次性 platform_admin key（ds.classification.manage 经其获得）；
token 只存内存不落输出。断点续跑：--since-batch N 从第 N 批继续（0起）。"""
import hashlib
import json
import secrets
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from app.core.db import SessionLocal
from app.models.governance import ApiKey
from app.models.governance_base import AssetUserRole, GovernAuditLog
from app.models.dataset import AssetDsClassification
from sqlalchemy import text

BASE = "http://127.0.0.1:8000/api/v1/datasets/classifications/candidates:import"
UID = "ai_r210_s10_import"
BATCH = 5000
SINCE = int(sys.argv[1]) if len(sys.argv) > 1 else 0

out = {"phase": "5_candidates_import", "started": datetime.now(timezone.utc).isoformat(),
       "batches": [], "totals": {}, "idempotency": {}, "readback": {}}

with open("/tmp/s10_proposals.json", encoding="utf-8") as fh:
    props = json.load(fh)["proposals"]
out["proposals_total"] = len(props)

db = SessionLocal()
token = secrets.token_urlsafe(24)
thash = hashlib.sha256(token.encode()).hexdigest()
try:
    key = ApiKey(key_name="s10-candidates-import", token_hash=thash, user_identifier=UID,
                 enabled=True, expires_at=datetime.now(timezone.utc) + timedelta(hours=4))
    db.add(key); db.flush()
    db.add(AssetUserRole(user_identifier=UID, role_code="platform_admin", status="active",
                         valid_from=datetime.now(timezone.utc)))
    db.add(GovernAuditLog(module="datasets", entity_type="api_key", entity_ref=str(key.id),
                          action="create_one_time_import",
                          after_data={"purpose": "210 S10 候选分批导入（用后即删）",
                                      "proposals": len(props)}, operator="ai:r210-s10"))
    db.commit()

    agg = {"imported": 0, "skipped_confirmed": 0, "skipped_same": 0, "rejected": 0}
    n_batches = (len(props) + BATCH - 1) // BATCH
    t0 = time.time()
    for i in range(SINCE, n_batches):
        chunk = props[i * BATCH:(i + 1) * BATCH]
        body = json.dumps({"proposals": chunk}).encode()
        req = urllib.request.Request(BASE, data=body, method="POST", headers={
            "Authorization": "Bearer " + token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            d = json.loads(r.read().decode()).get("data") or {}
        for k in agg:
            agg[k] += d.get(k, 0)
        out["batches"].append({"batch": i, "size": len(chunk), **d,
                               "elapsed_s": round(time.time() - t0, 1)})
        if d.get("imported") != len(chunk) and i == 0 and SINCE == 0:
            pass  # 首批也可能有 intra-batch 去重，不强制全量
        print(f"batch {i}: {d}", flush=True)
    out["totals"] = agg

    # ── 幂等复验：重导第 0 批
    body = json.dumps({"proposals": props[0:BATCH]}).encode()
    req = urllib.request.Request(BASE, data=body, method="POST", headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        out["idempotency"] = json.loads(r.read().decode()).get("data")

    # ── 回读
    with SessionLocal() as rb:
        out["readback"]["active_candidate_rows"] = rb.execute(text(
            "select count(*) from asset.asset_ds_classifications "
            "where status='active' and label_source='candidate'")).scalar_one()
        out["readback"]["by_level"] = dict(rb.execute(text(
            "select protection_level, count(*) from asset.asset_ds_classifications "
            "where status='active' and label_source='candidate' group by 1 order by 1")).all())
        out["readback"]["by_object_type"] = dict(rb.execute(text(
            "select object_type, count(*) from asset.asset_ds_classifications "
            "where status='active' and label_source='candidate' group by 1")).all())
        out["readback"]["by_personal_info"] = dict(rb.execute(text(
            "select labels->>'personal_info' as pi, count(*) from asset.asset_ds_classifications "
            "where status='active' and label_source='candidate' group by 1 order by 1")).all())
finally:
    db.query(ApiKey).filter(ApiKey.token_hash == thash).delete()
    db.query(AssetUserRole).filter(AssetUserRole.user_identifier == UID).delete()
    db.add(GovernAuditLog(module="datasets", entity_type="api_key",
                          entity_ref="s10-candidates-import", action="delete_one_time_import",
                          after_data={"note": "210 S10 候选导入完成即删"}, operator="ai:r210-s10"))
    db.commit()
    db.close()

out["finished"] = datetime.now(timezone.utc).isoformat()
print(json.dumps(out, ensure_ascii=False, indent=1))
