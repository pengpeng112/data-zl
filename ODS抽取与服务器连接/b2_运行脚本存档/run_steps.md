# B2 直跑命令序列（实际执行要点）

```bash
# 9.169（经 8.83 两跳，口令零落盘；JAVA 必需）
export JAVA_HOME=/home/jdk1.8.0_171; export PATH=$JAVA_HOME/bin:$PATH
python3 decrypt_datax_creds.py 700 writer          # 写侧凭据（源侧 696 reader 同理）
source creds.env
export B2_BATCH=run-b2-<ts>; export B2_HIGH="$(date '+%Y-%m-%d %H:%M:%S' -d '2 minutes ago')"; export B2_LOW="$(date '+%Y-%m-%d %H:%M:%S' -d '67 minutes ago')"
python3 build2_window_mode.py
for n in index text dg; do
  python /home/datax/bin/datax.py job_stg_$n.json > out_$n.log 2>&1; echo "exit=$?"
  grep -E '读出记录总数|读写失败总数' out_$n.log
done
rm -f creds.env job_stg_*.json
```
注意：datax.py 是 python2 语法（用 `python`，勿用 python3）；脚本目录须 0600 且跑完整体删除。
