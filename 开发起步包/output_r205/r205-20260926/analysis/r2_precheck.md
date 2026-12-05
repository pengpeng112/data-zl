# R2 采集脚本预检（日相静态，未运行、未连源库）

> run_id=r205-20260926；生成 2026-09-26T09:01:28+08:00

## 1. 脚本对齐

| 脚本 | 本地 SHA256 前16 | 服务器 | 状态 |
|---|---|---|---|
| backend/scripts/harvest_r188_lowload.py | 8340f579e406d0ac | 8340f579e406d0ac | 一致，188 终版 |
| backend/scripts/build_r188_package_and_import.py | bce7f49f7685b02e | （R9 阶段再核对） | 本地可用 |
| backend/scripts/run_r188_night.py | （队列驱动器） | 在 evidence/scripts | 队列 JSON 外置，可复用 |

## 2. 采集器能力核验（静态代码证据行号）

- 只读会话：Oracle SET TRANSACTION READ ONLY(L172)；MySQL SET SESSION TRANSACTION READ ONLY(L210)；PG default_transaction_read_only=on(L330)；SQLServer LOCK_TIMEOUT(L287)+元数据 only——四引擎齐备。
- 预算熔断：15s 语句帽、2s 节流、每50条休60s、500语句/10min DB/45min 墙钟、circuit(timeout/lock/memory/unknown cancel)。
- 分页：批 50 对象 IN 列表（L469/L626/L823），无高 OFFSET。
- 脱敏+截断：sanitize_definition 256KiB(L50-61)，密码模式脱敏。
- 原子检查点：tmp+rename(L950)；驱动器断点按 night 标签隔离。
- 取消：cancel/timeout 错误码检测(L301/L361)；取消未确认不启下一查询（驱动器约束）。
- 禁止项符合 205 §5：无 SELECT INTO/FOR UPDATE/存储过程/统计刷新/EXPLAIN ANALYZE/PLAN_TABLE。

## 3. 队列复用结论

- run_r188_night.py 队列外置（--queue JSON：sources 顺序+window+max_physical_dbs_per_night+night 标签），每源 configs/<code>.json——205 只需生成新队列与配置，不改采集器代码。
- 旧 run_night.sh/queue_remaining.json 属 188 十源队列，**不直接运行**；夜窗前按 R5 波次另建 queue_r205_*.json。
- 服务器侧 r188 证据目录与凭据文件（45 份，含新源 lis_cache_10_10_10_70，首行 user:password 契约核验通过）在位。

## 4. R2 结论

- **四引擎采集器能力齐备，可直接承载 R4**；vastbase/cache 两引擎标 PARTIAL 待 R3 试点定级。
- 夜窗执行前置条件：用户批准窗口时段 + R3 每引擎单源试点通过。
