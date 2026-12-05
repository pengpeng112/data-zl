# ODS 抽取与服务器连接（专题目录）

> 类别：权威口径与环境（抽取链路与服务器接入）
> 创建：2026-12-04（用户要求；内容由当次 DataX 排查实测沉淀）
> 读者：需要查看/维护「业务系统 → ODS」抽取作业、或需要登录 10.10.9.169 排查的 AI 与运维
> 铁律：**本文不含任何口令**。9.169 的 root 口令与 DataX-Web 页面账号由管理员掌握，禁止写入文档、命令参数、代码、Git 或日志。

## 一、本目录放什么

| 文件 | 内容 |
|---|---|
| README.md（本文） | ODS 抽取链路现状、10.10.9.169 登录方法、只读核查套路 |
| [JHEMR抽取同步问题清单与优化执行计划.md](JHEMR抽取同步问题清单与优化执行计划.md) | JHEMR→ODS 同步的问题清单、改造方案与分阶段执行计划（**待批准，未执行**） |
| [61号完成情况与后续计划_20261204.md](61号完成情况与后续计划_20261204.md) | 阶段汇报：B0/B1/B5 只读部分完成情况、待批准清单与建议授权参数 |
| [b0_生产只读基线_20261204.md](b0_生产只读基线_20261204.md) | B0 证据：作业现值、入口清单、配置哈希、日志统计 |
| [b1_verify/](b1_verify/README.md) | B1 隔离验证包（11/11）+ DataX 模板 + Oracle 发布事务骨架 |
| [b5_诊断与费用只读映射_20261204.md](b5_诊断与费用只读映射_20261204.md) | B5a/B5b 只读映射证据 |

相关入口：数据库连接权威口径见 [216_数据库连接说明](../开发起步包/216_数据库连接说明_AI工具与项目通用.md)；VTE 视角的 ODS 取数说明见 [59、众阳VTE](../取数/exports/59、众阳VTE/ODS库抽取说明.md)；生产运维红线见 `.agents/skills/ops-runbook/SKILL.md`。

## 二、抽取链路现状（2026-12-04 实测）

**调度与执行同机**：`10.10.9.169`（麒麟 Kylin V10），DataX-Web 2.1.2，安装于 `/home/datax-web-2.1.2`：

- datax-admin：端口 9527，即网页地址 `http://10.10.9.169:9527`；
- datax-executor：端口 9999（9504 也在监听）；调度中心两个执行器组（datax执行器 / datax固定执行器）都指向 `10.10.9.169:9999`；datax.py 在 `/home/datax/bin/datax.py`；
- 两进程自 2026-06-26 常驻；磁盘/内存充足（/ 约 46% 使用）；
- 调度元数据库：MySQL `10.10.9.205:3306/datax-web-new`（连接参数在 9.169 的 `modules/datax-admin/conf/bootstrap.properties`，**勿打印内容**）；
- 运行日志：`/home/datax-web-2.1.2/modules/datax-executor/data/applogs/executor/jobhandler/<YYYY-MM-DD>/<job_log.id>.log`，保留 30 天。

**规模**：调度元库约 753 个作业、60+ 项目，覆盖 HIS/YBEMR/YDHL/PACS/LIS/SM/BL/JHEMR/三甲等系统 → ODS 的同步。JHEMR 相关为三个项目共 20 个作业：`JHEMR-ODS-全量`(74，手动)、`JHEMR-ODS-增量`(75，30 分钟/10 分钟/小时级)、`JHEMR-ODS-月更新`(81，每月 1 日)。

**重要坑：`handle_code=200` ≠ 数据正确。** 抽查的作业都未配 errorLimit，脏数据（主键冲突、类型错误）只体现在日志的「读写失败总数」里，作业仍判成功。判断健康要逐次看日志的 `读出记录总数`/`读写失败总数`，不能只看页面状态；实例见执行计划 P2（DG 表 31 天丢 29.3 万条次）与 P5（首页费用七八成写入失败）。

**其他已知失败作业（与 JHEMR 无关，2026-12-04）**：BI大屏 529/530 连不上 `10.10.9.232:3306/fancy-bi-demo`（每 5 分钟全败）；`PACS.PatientInfo`(169) 连不上 `10.10.10.191:3306/gecris`；顺能预约表(516) 连不上 `10.10.10.26:3306/slxdb`（后两者 12-01 起）；检查报告-US(609) 是上轮未跑完被「丢弃后续调度」，非数据错误。

## 三、登录 10.10.9.169（两跳，口令零落盘）

网络事实：Windows 本机不直通 9.169（22/9527 实测不通），必须经跳板机 `10.10.8.83`；8.83→9.169 网络通，但 9.169 只收口令认证（未装免密公钥），且 8.83 上没有 sshpass/expect。

已在 2026-12-04 两轮排查中验证的做法：

1. **本机 → 8.83 免密**：`ssh -i C:\Users\Administrator\.ssh\id_ed25519_ai root@10.10.8.83`。
2. **8.83 → 9.169 用 OpenSSH askpass 传口令**（口令只走 stdin → 环境变量 → askpass，不进 argv、不落盘）：
   - 在 8.83 建临时目录 `/tmp/zc_<任务>_<日期>`（权限 700），放两个脚本：
     - `ap.sh`：内容仅一行 `printf '%s\n' "$ZC_PW"`；
     - `hop.sh`：先 `read -r ZC_PW`（从 stdin 读口令并 export），再以 `SSH_ASKPASS=<ap.sh路径> SSH_ASKPASS_REQUIRE=force ssh -o PubkeyAuthentication=no -o StrictHostKeyChecking=accept-new root@10.10.9.169 "$@"` 执行远程命令；
   - 调用形如：`printf '%s\n' '<口令>' | ssh -i <key> root@10.10.8.83 "/tmp/zc_.../hop.sh '<远程命令>'"`；成段脚本建议 base64 编码后由远端解码执行，避免多层引号问题；
   - 远程命令里的库口令类敏感值继续走各库自己的受控凭据，不由本机制传递。
3. **用完删除**：`rm -rf /tmp/zc_<任务>_*`。脚本本身不含口令，但临时目录仍应每次清理（历史留痕最小化）。

**网页界面**：本机浏览器直开 `http://10.10.9.169:9527` 不通，用 SSH 端口转发：

```bash
ssh -i C:\Users\Administrator\.ssh\id_ed25519_ai -N -L 127.0.0.1:19527:10.10.9.169:9527 root@10.10.8.83
# 然后浏览器访问 http://127.0.0.1:19527 （页面账号口令向管理员获取，本文不记录）
# 用完按 PID 结束该 ssh 进程；禁止按窗口标题通配批量杀进程（会误伤他人隧道，且 Windows 不识别该筛选器）
```

## 四、只读核查套路（不改任何东西）

登录 9.169 后，对调度元库的常用只读查询（口令从 bootstrap.properties 读入 `MYSQL_PWD` 环境变量，不回显）：

```sql
-- JHEMR 三项目作业清单与调度
SELECT id, project_id, job_desc, trigger_status, job_cron, last_handle_code
FROM job_info WHERE project_id IN (74,75,81) ORDER BY project_id, id;
-- 近 7 天失败分布（按作业）
SELECT job_id, COUNT(*) total, SUM(handle_code=200) ok, SUM(handle_code=500) failed
FROM job_log WHERE trigger_time >= DATE_SUB(NOW(), INTERVAL 7 DAY)
GROUP BY job_id HAVING failed > 0 OR SUM(trigger_code=500) > 0;
```

`trigger_code=500` 且 `handle_msg` 为空、`trigger_msg` 尾部是 `block strategy effect：Discard Later` = 上一次还没跑完、本次触发被丢弃，不是数据错误。

**每次运行的数据量只 在日志文件里**（元库只记成败），`job_log.id` 对应 `<trigger_time 日期>/<id>.log`：

```bash
grep -E '读出记录总数|读写失败总数' <日志文件>
grep -c '脏数据' <日志文件>   # 脏数据明细含 ORA-00001 等原因与数据片段，摘录前先脱敏
```

ODS 与 JHEMR 源库侧的对账走 sjzc 受控通道（`ods_8_216` / `jhemr_vastbase_10_10_8_177`），现成对账 SQL 见执行计划附录 A。两侧时钟差实测 <2 秒（2026-12-04），无时钟偏差问题。

## 五、维护约定

- 本目录沉淀「抽取链路 + 服务器接入」类事实；数据库连接口径冲突时以 216 为权威，本文只作 9.169/DataX 的补充。
- 修改 DataX 作业配置、重启 admin/executor、调整 cron/env 属生产变更，须按 `AGENTS.md` 红线逐例批准；批准执行后同步更新执行计划的状态行与本文件。
- 新增文档保持「不含口令、不含患者明细」；引用日志摘录先脱敏。
