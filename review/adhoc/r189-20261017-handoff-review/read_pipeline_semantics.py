"""Read existing extraction script syntax and allowlisted process identities only.

No database connection, no script execution, no raw command-line export.
"""

import json
from pathlib import Path
import shlex
import subprocess


REMOTE = r'''
import ast,hashlib,json,re
from pathlib import Path
from datetime import datetime,timezone
p=Path('/home/datax/job/sanjia/mn_py_rerun2.py')
src=p.read_text(encoding='utf-8')
tree=ast.parse(src)
parents={child:node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
deletes=[]
for node in ast.walk(tree):
    if not isinstance(node,ast.Call):continue
    text=ast.get_source_segment(src,node) or ''
    if not re.search(r'\bDELETE\s+FROM\b',text,re.I):continue
    # Only source code for DELETE calls, never runtime parameter values.
    if len(text)>2500:continue
    chain=[]
    current=node
    function=None
    while current in parents:
        current=parents[current]
        if isinstance(current,ast.If):chain.append(ast.unparse(current.test))
        if isinstance(current,(ast.FunctionDef,ast.AsyncFunctionDef)):
            function=current.name
            break
    deletes.append({'line':node.lineno,'function':function,'conditions':chain,'call_source':text})
processes=[]
allowed={'mn_py_rerun2.py','chain_q.sh','chain_r.sh','t2t6_reconcile.py','t8_rerun.py'}
for proc in Path('/proc').iterdir():
    if not proc.name.isdigit():continue
    try:
        args=(proc/'cmdline').read_bytes().split(b'\0')
        args=[a.decode('utf-8',errors='replace') for a in args if a]
        script=next((Path(a).name for a in args[:4] if Path(a).name in allowed),None)
        if not script:continue
        tables=[a for a in args if re.fullmatch(r'EMR_[A-Z0-9_]+',a)]
        processes.append({'pid':int(proc.name),'script':script,'tables':tables})
    except (OSError,PermissionError):pass
print(json.dumps({'scope':'filesystem_readonly_no_database','captured_utc':datetime.now(timezone.utc).isoformat(),'executor':'10.10.8.53:40022','script_path':str(p),'script_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'delete_calls':deletes,'running_allowlisted_processes':processes}))
'''


def main():
    proc = subprocess.run(
        ['ssh', '-i', r'C:\Users\Administrator\.ssh\id_ed25519_ai', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-p', '40022', 'root@10.10.8.53', 'python3 -c ' + shlex.quote(REMOTE)],
        capture_output=True, timeout=25,
    )
    if proc.returncode:
        result = {'state': 'FILESYSTEM_READ_ERROR', 'exit_code': proc.returncode}
    else:
        result = json.loads(proc.stdout.decode('utf-8'))
    path = Path(__file__).resolve().parent / '抽取脚本只读核验.json'
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
