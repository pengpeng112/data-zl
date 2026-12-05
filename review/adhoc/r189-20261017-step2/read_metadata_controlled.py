"""Prepared metadata-only reader. Requires explicit current-window approval."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
from datetime import datetime, timezone


REMOTE = r'''
import json,sys,time,threading,re
from datetime import datetime,timezone
from app.services.credentials import resolve
from app.services.db_connectors import OracleConnector
b=json.loads(sys.stdin.buffer.read().decode('utf-8'))
assert b['host']=='10.10.8.74' and b['owner']=='DBOPER'
assert b['source_ref']=='sanjia_front_oracle_10_10_8_74.readonly'
assert b['per_query_seconds']==10 and b['batch_seconds']==180 and b['max_rows']==1000
assert len(b['queries'])==12
assert all(q['sql'].startswith('SELECT ') for q in b['queries'])
u,p=resolve('file:///etc/data-asset/credentials/sanjia_front_oracle_10_10_8_74.readonly')
assert u.lower()=='dboper' and p
c=OracleConnector(host='10.10.8.74',port=1521,database='orcl',user=u,password=p,connection_mode='direct',timeout_ms=10000)
start=time.monotonic()
results=[]
cancel_supported=False
try:
 cn=c.connect()
 cancel_supported=callable(getattr(cn,'cancel',None))
 if not cancel_supported: raise RuntimeError('CANCEL_UNAVAILABLE')
 for q in b['queries']:
  remaining=180-(time.monotonic()-start)
  if remaining<=1:
   results.append({'id':q['id'],'state':'NOT_RUN_BATCH_BUDGET'})
   break
  expired=threading.Event()
  def cancel():
   expired.set()
   try:cn.cancel()
   except Exception:pass
  timer=threading.Timer(min(10,remaining),cancel)
  timer.daemon=True
  t=time.monotonic()
  timer.start()
  try:
   rows=c.execute_readonly(q['sql'],params={},max_rows=1000)
   truncated=len(rows)>1000
   state='TIMEOUT' if expired.is_set() else ('TRUNCATED' if truncated else 'READ_OK')
   results.append({'id':q['id'],'state':state,'returned':len(rows[:1000]),'truncated':truncated,'elapsed_seconds':round(time.monotonic()-t,3),'rows':rows[:1000]})
   if expired.is_set() or truncated:break
  except Exception as e:
   results.append({'id':q['id'],'state':'TIMEOUT' if expired.is_set() else 'ERROR','error_type':type(e).__name__,'error_codes':re.findall(r'(?:ORA|DPI|DPY)-[0-9]+',str(e))})
   break
  finally:timer.cancel()
except Exception as e:
 results.append({'id':'CONNECTION','state':'ERROR','error_type':type(e).__name__,'error_codes':re.findall(r'(?:ORA|DPI|DPY)-[0-9]+',str(e))})
finally:c.close()
before=next((r['rows'] for r in results if r['id']=='OBJECTS_BEFORE' and r['state']=='READ_OK'),None)
after=next((r['rows'] for r in results if r['id']=='OBJECTS_AFTER' and r['state']=='READ_OK'),None)
consistent=before==after if before is not None and after is not None else None
print(json.dumps({'host':b['host'],'owner':b['owner'],'source_ref':b['source_ref'],'scope':'metadata_only','captured_utc':datetime.now(timezone.utc).isoformat(),'elapsed_seconds':round(time.monotonic()-start,3),'server_cancel_supported':cancel_supported,'object_definitions_unchanged_during_capture':consistent,'results':results},default=str))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--approval-ref', default='')
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    path = here / '待批准_前置机完整结构查询.json'
    data = path.read_bytes()
    bundle = json.loads(data)
    if not args.execute:
        print(json.dumps({'state': 'PREPARED_NOT_EXECUTED', 'queries': len(bundle['queries']), 'bundle_sha256': hashlib.sha256(data).hexdigest()}))
        return
    if not args.approval_ref.strip():
        parser.error('Explicit current-window user approval reference is required')
    command = 'docker exec -i -e PYTHONPATH=/app data-asset-api python -c ' + shlex.quote(REMOTE)
    try:
        proc = subprocess.run(['ssh', '-F', str(here.parents[2] / '.ssh/config_ai'), '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', 'data-asset-83', command], input=data, capture_output=True, timeout=195)
        if proc.returncode:
            output = {'state': 'TRANSPORT_ERROR', 'exit_code': proc.returncode, 'error_codes': re.findall(r'(?:ORA|DPI|DPY)-[0-9]+', proc.stderr.decode('utf-8', errors='replace'))}
        else:
            output = json.loads(proc.stdout.decode('utf-8').strip())
    except subprocess.TimeoutExpired:
        output = {'state': 'TRANSPORT_TIMEOUT', 'note': 'Remote query timer and batch budget remain enforced; no retries issued'}
    output.update({'bundle_sha256': hashlib.sha256(data).hexdigest(), 'approval_ref': args.approval_ref, 'local_captured_utc': datetime.now(timezone.utc).isoformat()})
    (here / '前置机完整结构实测.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k:v for k,v in output.items() if k!='results'}, ensure_ascii=False))
    for row in output.get('results', []):
        print(json.dumps({k:v for k,v in row.items() if k!='rows'}))


if __name__ == '__main__':
    main()
