# R3 Cache 首试方案（lis_cache_10_10_10_70，夜窗人工执行，不走采集器）

> 通道：8.83 `/opt/data-asset/cache-jdbc/`（190 号已验证）；凭据 `/etc/data-asset/credentials/lis_cache_10_10_10_70`
> （首行 user:password 契约，probe.sh 自行解析，密码仅进 env LIS_PWD，不落 argv 不回显）。
> 硬边界：只做元数据探查（JDBCProbe / QueryTool cols 模式 / %Dictionary 只读查询）；**禁止调用任意 routine**；
> QueryTool sql 模式仅 SELECT/WITH（工具内置守卫），优先聚合；每条间隔 ≥2s，总量 ≤30 条元数据查询，
> 墙钟 ≤15 分钟；命名空间不存在会误报 Access Denied（版图：LIS3/HIS/ISO/LIB/LAB/LIS-QC/HMIS/ANA）。

## 步骤（夜窗内逐条执行，任何一条熔断即停整轮）

1. `bash /opt/data-asset/cache-jdbc/probe.sh LIS3` —— 产品版本 + 表清单（元数据，190 号同款探针，可比对 206 表基线）。
2. 取一表列元数据（QueryTool cols）：
   `LIS_PWD=$(cut -d: -f2- /etc/data-asset/credentials/lis_cache_10_10_10_70) /opt/jre8u504/bin/java -cp /opt/data-asset/cache-jdbc/CacheDB.jar:/opt/data-asset/cache-jdbc QueryTool "jdbc:Cache://10.10.10.70:1972/LIS3" <user> cols <LIS3.某表>`
   （<user> 取凭据首行；表名从第 1 步清单里挑 1 张主表；≤10 张表做 cols 抽样）
3. 结构清单能力判定：
   - 能稳定取得 表清单+列清单 → capability_matrix cache 升 **PARTIAL_STRUCT**（结构级可读，手工归档，采集器无 CacheEngine，R4 该源以手工脱敏清单入 sources/lis_cache_10_10_10_70/）；
   - 仅连通/仅版本 → **PARTIAL_CONN**（BLOCKED_CAPABILITY 证据补齐）；
   - 探针失败 → **BLOCKED_CAPABILITY**，如实登记，不造高权限直连。
4. 产物落 `/opt/data-asset/evidence/r205-reexploration-20260926/cache_probe/`（服务器）+
   本地 `output_r205/r205-20260926/sources/lis_cache_10_10_10_70/`（脱敏结构清单）。

## 已知陷阱（190 号实证）
- 命名空间不存在 → 报 Access Denied（先核命名空间名再判定权限）。
- CacheDB.jar 是 2010 JDBC3 时代驱动，无 JDBC4 自动注册（probe.sh 已显式 Class.forName）。
