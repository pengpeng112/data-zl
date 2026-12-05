# r205-20260926 运行日志

> 每次（定时）运行追加：起点状态、完成、问题与处置、下次入口。仅脱敏模板指纹、耗时、状态。

## 2026-09-27T06:24+08:00 第2次运行（首次定时续跑）｜起点state=DAY1_R0R1R2_DONE_R3_PENDING_WINDOW｜计划=白天段：夜窗队列与配置准备+平台只读预定位，不连业务源库

- 时段判定：06:24 落在白天（夜窗默认 22:00–01:30），用户本次未授权白天 live → 本次仅平台只读 / 离线准备（续跑提示词 §1）。
- scope 核对：SSH→8.83 `/usr/local/pgsql/bin/psql data_asset -At` 重拉 asset_data_sources 40 行（R0 同 SQL），身份字段 23 列与冻结 r205_sources_raw.txt 逐行一致（排除易变列 last_collect_at/last_check_status），仅那两列可能有变化 → **scope_hash 096ad6ee… 有效，按断点续跑，不新开快照**。

### 本次完成（白天段，零源库连接、零生产动作、零 Git 操作）
1. **scope 复核**：平台 40 源身份字段与冻结清单一致 → scope_hash 有效，续跑（见 checkpoint.day2_scope_recheck）。
2. **夜窗执行前置复核**：采集器本地=8.83 两侧 SHA256 `8340f579e406d0ac` 一致；45 份凭据在位；cache-jdbc 通道（probe.sh/JDBCProbe/QueryTool，内置 SELECT/WITH 守卫）在位。
3. **夜窗准备包 night1_prep/（37+2 件，已同步 8.83:/opt/data-asset/evidence/r205-reexploration-20260926/，未运行）**：
   - R3 五引擎 manual pilot 配置（oracle=emergency_clinic、mysql=queue、sqlserver=oa、pg=dialysis、vastbase 首试=jhemr，188 pilot 预算模板，`--limit-schemas` 单 owner ≤10 对象）；
   - R4 正式主队列 queue_r205_main.json（31 源，R5 波次序：W2 JHEMR→W1 HIS→A 类新鲜度→W5 B 类差量；每夜墙钟 12,600s 兜底=22:00–01:30；物理库上限放开=用户 2026-09-26 授权；源级安全预算不变）+ 逐源 config ×31（vastbase 经 PGEngine，engine=postgresql+engine_note；受阻池 6 项排除及原因入队文件 excluded_with_reason）；
   - cache 首试方案 cache_probe_plan.md（JDBC 元数据探查，禁调 routine，失败如实 BLOCKED_CAPABILITY）。
4. **cc 漂移平台侧预定位（analysis/cc_drift_precheck.md）**：JHEMR 12,903 = 808 张 confirmed_empty 表（cc 12,769、列明细 0）+ v_hisshouye1/v_HISshouye1 大小写双登记视图差 134；HIS 5,918 = 492 张 confirmed_empty 表（6,062）− HISUSER 2 表反向 144。**修正 R1"扩窗写入路径"猜测**——主体是 confirmed_empty 表入库路径差异（表级计数与列明细非同一通道），R4 核实目标已收窄为 4 项清单。
5. 收尾：checkpoint 原子更新（DAY2_PREP_DONE_R3_PENDING_WINDOW）、SHA256SUMS 追加 41 件、README 目录行与更新记录同步。

### 问题与处置
- psql 不在 postgres 用户默认 PATH（exit 127）→ 用全路径 `/usr/local/pgsql/bin/psql`（runbook §2 已有此坑记录）。
- 生成脚本 f-string 花括号被解析（NameError）→ 改占位符 replace；已修复重跑。
- 无 BLOCKER；未触发 §6 停止条件。

### 下次运行入口
- 若落在夜窗（22:00–01:30）：按 night1_prep/README.md 顺序执行——R3 五 pilot（manual，命令已写明）→ cache probe → 通过后启动 driver 主队列；每源完成即写 sources/<code>/ 分源产物 + checkpoint。
- 若白天：R6/R7 离线分析（此时应有 R4 新采集数据）、或维持 prep 状态等待。
- 等待用户：夜窗时段正式批准仍登记于 approval_gaps #1（若用户定时安排即视为已安排时段，执行 AI 现场再核对）。

## 2026-09-27T07:2x—07:35+08:00 同日续段：用户授权白天 live，R3 全引擎试点 + R4 启动

- **授权**：用户明确"授权你当前执行，不用等夜间"（07:2x）→ approval_gaps #1 时段缺口落实为本日白天执行；源级预算不放宽。
- **执行模式修正**：容器无 /opt/data-asset/evidence 挂载（仅 /opt/oracle ro + credentials rw）→ 按 188 实际模式改为 docker cp 脚本与 configs 进容器 /tmp/r205 运行，产物 docker cp 回宿主机 evidence。
- **R3 结果（6/6 有结论）**：oracle PASS（CLINIC 11.2.0.4，14语句/5.5s/0错）；mysql PASS（8.0.33 done，10语句/0.3s）；sqlserver PASS-附条件（OA=2008R2 仅接受 TDS 7.0，默认与7.1-7.4均20002；TDSVER=7.0 环境变量方案验证可行且零配置改动；正式 OA 采集 done：1690表/30306列/141FK，对比平台 1685/29956 为 diff 项）；postgresql PASS（14.8，14语句/0.2s）；vastbase 首试 PASS-附补丁（根因=vastbase 将未加引号列名折叠大写致 KeyError relkind；PGEngine 行键小写化最小补丁，新 SHA d9f75232044f0872 三侧一致，188 基线原样保留；重跑后身份/47schema/993对象/列批次 0 错误）；cache 首试 BLOCKED_NETWORK（8.83→10.10.10.70:1972 TCP 超时，190 号 09-15 产物证明当时可达；单次验证不硬试，恢复条件=网络科恢复通道后按 cache_probe_plan.md 重走）。
- **R4 启动**：bloodnew 收窄为仅 XH_BIS_4.0（188 xh40 结论，USE 无权限会中断整源）；OA 移出主队列单独 TDSVER=7.0 执行完毕；主队列 30 源 detached 启动（07:32，墙钟帽 12,600s），首源 jhemr 采集中。
- 累计源侧预算：74 语句 / 9.5s DB / ~12min 墙钟（+协议层：OA TDS 登录探针8次、cache TCP 探测2次）。

## 2026-09-27T11:07+08:00 R4 pass1 完成 + 8/8 blocked 修复 + 断点续采启动

- **pass1（07:32—11:07，墙钟帽收尾，零熔断零取消）**：23 源处理——done 13（jhemr/ods/docare/mobile_nursing/paperless/lis/pacs/emergency_clinic/mandala/mr_mgmt/interconnect/sddw_152 + 手工 oa）；stopped_budget 3（his_source=112/140 owner 中断且结构行未落盘【采集器缺陷】、hisbase=owner 全完成停在后段【结构已保】、hrp=max_db_seconds 336s 目录扫描重）；blocked 8（6 sqlserver 20002 TDS 族 + core2db SSL WRONG_VERSION_NUMBER + drg 裸别名语法）。
- **采集器演进（188 fix-round 先例，三侧 SHA 同步，188 基线 8340f579 原样不动）**：v3 d9f75232（vastbase 大写折叠→行键小写 + 各 stage 渐进落盘）；v4 08e19f52（+stages_done 断点跳过，同配置重跑即续采）；v5 294d0f9b（+mysql_ssl_disabled 配置开关 + PG identity 显式 AS）。
- **8/8 blocked 全部修复为 done**：6×TDSVER=7.0（cardionet 9语句/ecg 9/pathology 9/ultrasound 9/occupational 9/physical_exam 23——OA 之外整批旧版 SQL Server 均需 TDS 7.0，lis 例外为新版默认 TDS 可用）；core2db +mysql_ssl_disabled=true（37语句/10.4s，与历史取数结论一致）；drg +显式 AS（255语句/1.7s）。
- **范围差异发现（R4）**：ULTRASOUND_ENDOSCOPY 平台 825 表 vs 源端 MedcareUS 库实为 49 表/472 列（该实例 15 个在线库，登记库范围远小于平台计数，疑似历史登记做了实例级扫描）——登记差异不扩采，留 R6 核对；pathology 平台 294 vs 源 pitaya 181 同类待核；cardioNet 库实为 2 表/188 列（接口库）。
- **断点续采（v5）**：his_source（剩 28 owner）→ hisbase（后段 comments/views/capacity）→ hrp（剩余 owner，注意 db 秒帽）后台串行运行中；完成后 driver pass2 处理余下 7 源（hearing/dialysis/outpatient/queue/adverse/research/bloodnew）。
- 分源产物批量生成已跑通（objects/columns/constraints/indexes.csv + diff_platform.json + source_summary.md，24 源；his/hrp 待续采完成后重生成）。

## 2026-09-27T12:05—12:50+08:00 断点续采结果 + 发现续采覆盖缺陷 + 恢复重采 + 收尾

- **续采结果**：his_source 首轮续采 done（414条/2.0s，补齐 28 尾部 owner）；hisbase 续采 done（146条）；hrp 二轮仍停 max_db_seconds（606.6s，本轮 0 owner 完成）。
- **hrp 诊断（交接关键）**：慢点=ALL_CONSTRAINTS 目录联查每条 ~13.4s（源端无统计信息），单 owner 批量扫描即可耗尽 600s/轮 DB 帽 → 15/19 owner 结构上无法在现行预算内完成。4/19 owner 已采。处置选项：①接受 PARTIAL_BUDGET_SLOW_CATALOG（4/19，登记证据）；②HRP DBA 收集目录统计后再续采；③不提高预算帽（红线）。本轮按①登记。
- **续采覆盖缺陷（本会话引入后即修复流程）**：resume 进程的 out 为全新对象——跳过的 owner 不重建数据；续采快照直接覆盖旧快照。后果：hisbase pass1 完整快照（425表）被 11:57 续采覆盖为空；his_source 仅剩 28 尾部 owner（112 主体 owner 的结构在 pass1 旧采集器下本就未落盘）。处置：12:4x 启动确定性恢复链（宿主机 nohup /tmp/r205_recover.sh，两源清空 ckpt 后重采循环 ≤3 轮/源，v5 渐进落盘保数据），状态见 logs/recover.out。**采集器改进候选（R9）**：resume 时先载入既有快照 data 作为列表初值（rehydrate），避免同类覆盖。
- **累计源侧预算（全日志汇总 12:40）**：4,972 语句 / 1,583 DB 秒（≈26.4min）/ 墙钟≈5h（pilot+fix+pass1 3.5h+续采）；恢复链与 pass2 追加部分由下次运行汇总入 checkpoint。
- **分源产物**：24 源已生成（sources/<code>/ 6件套）；his_source/hisbase 待恢复链完成后重生成（当前文件为中间态）；hrp 保持 0（4/19 owner 数据在 ckpt stages 记录，结构行未落盘）。
- **本轮 R4 范围差异发现**（并入 R6/R9 素材）：ULTRASOUND 平台825表 vs MedcareUS 实49表（实例15库，疑历史登记实例级扫描）；pathology 平台294 vs 源181；cardioNet 实为2表接口库。

## 2026-09-27T16:58—20:35+08:00 恢复链修复 + pass2 完成 + 全量收尾

- **采集器 v8（SHA 前16=`7e47b6f3bb4ac8be`）**：v6/v7 暴露的覆盖式缺陷修复——stage 末最终赋值改合并式（`_final()` 合并 out 已有数据），渐进 flush 累积式（非覆盖），resume-rehydrate 回灌旧快照。his_source 从空快照恢复为 4,775 表/51,373 列（140 owner 全采）；hisbase 恢复为 425 表/4,296 列。
- **已知残留**：渐进累积在同次运行内按 owner 重复累积（his_source 原始 3.1M 列含 77×重复，dedupe 后 51,373 列）——R9 改进候选：stage 内按 owner 分桶去重后再 flush。
- **pass2 完成**：7 源（hearing/dialysis/outpatient/queue/adverse/research/bloodnew）全部处理；outpatient Connection refused（与 188 一致，该 MySQL 可能已停）。
- **最终状态**：29/31 源结构完整（含 his/hisbase 恢复）；hrp 受限（4/19 owner）；outpatient blocked_network；lis_cache 通道断；气管镜/输血/院感列/SDDW151 维持外部依赖。
- **累计预算**：13,774 语句 / 1,865.5 DB 秒 / 墙钟≈13h（含全部恢复链与 pass2）。
- **分源产物**：29 源六件套全部就绪（sources/<code>/objects.csv/columns.csv/constraints.csv/indexes.csv/diff_platform.json/source_summary.md）。
- 下一步：R6/R7 离线分析 → R9 预演 → R10 验收。
