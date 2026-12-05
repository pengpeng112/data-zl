# -*- coding: utf-8 -*-
# 218号资产配套：经8.83平台受控连接器(只读)批量拉取字典级结构（列清单/DDL/状态）。
# 用法: python sanjia218_live_metadata_pull.py <source_code> <sql文件> <输出json>；SQL须单条SELECT，无注释、无%通配(mysql/pg)。
# 原始工作文件在 _scratch/（gitignore），本副本供复现218资产包时使用。
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同 sjzc live 通道的批量拉取器：平台受控连接器 execute_readonly（只读硬校验），
仅去掉技能脚本的 50 行展示截断，用于字典级结构拉取。输出完整 JSON。"""
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")

SSH_KEY = r"C:\Users\Administrator\.ssh\id_ed25519_ai"
SSH_TARGET = "root@10.10.8.83"

REMOTE_CODE = r'''
import sys, json
sys.path.insert(0, "/app")
from app.core.db import SessionLocal
from app.models.asset_system import AssetDataSource
from app.services.db_connectors import DB_CONNECTOR_MAP, transport_kwargs
from app.services.credentials import resolve
from sqlalchemy import select

code = __SOURCE__
sql = __SQL__
max_rows = int(__MAX__)
db = SessionLocal()
src = db.scalar(select(AssetDataSource).where(AssetDataSource.source_code == code))
db.close()
if src is None:
    print(json.dumps({"ok": False, "error": f"source_code not found: {code}"}, ensure_ascii=False)); sys.exit(2)
cls = DB_CONNECTOR_MAP.get((src.db_type or "").lower())
user, password = resolve(src.credential_ref)
c = cls(host=src.target_host or "", port=src.port or 0,
        database=src.service_name or src.database_name or "",
        user=user or "", password=password or "",
        connection_mode=src.connection_mode or "direct",
        **transport_kwargs(src.db_type, src.connection_options))
try:
    rows = c.execute_readonly(sql, params={}, max_rows=max_rows)
finally:
    c.close()
safe = [{k: str(v)[:200000] for k, v in dict(r).items()} for r in rows]
print(json.dumps({"ok": True, "source": code, "row_count": len(rows), "rows": safe}, ensure_ascii=False, default=str))
'''


def pull(source_code: str, sql: str, max_rows: int = 10000, timeout: int = 300) -> dict:
    code = (
        REMOTE_CODE.replace("__SOURCE__", repr(source_code))
        .replace("__SQL__", repr(sql))
        .replace("__MAX__", str(int(max_rows)))
    )
    remote = (
        "docker exec -i -e PYTHONPATH=/app -e APP_IDENTITY_SYNC_DIRECT_CONNECTION=true "
        "data-asset-api python -"
    )
    proc = subprocess.run(
        ["ssh", "-i", SSH_KEY, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", SSH_TARGET, remote],
        input=code.encode("utf-8"), capture_output=True, timeout=timeout,
    )
    out = proc.stdout.decode("utf-8", errors="replace").strip()
    if not out:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace")[-600:])
    return out


if __name__ == "__main__":
    src, sql_file, out_file = sys.argv[1], sys.argv[2], sys.argv[3]
    sql = open(sql_file, encoding="utf-8").read().strip()
    result = pull(src, sql)
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(result)
    import json
    d = json.loads(result)
    print(f"ok={d.get('ok')} source={src} row_count={d.get('row_count')} -> {out_file}")
