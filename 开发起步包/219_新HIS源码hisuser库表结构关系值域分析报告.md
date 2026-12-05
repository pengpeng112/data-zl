> 类别：证据

# 219 新HIS源码 hisuser 库表结构·业务关系·值域分析报告

> 状态：静态提取+平台回写全部完成；活库核验（HISUSER owner 元数据补采）留待夜间窗口/批准
> 日期：2026-10-28
> 任务来源：用户指示——结合 `E:\嘉和\fancyhis`（省二HIS C# 源码）对 hisuser 库的表结构、业务关系、值域进行分析探索，更新本地与系统的数据资产关系
> 材料基线：`E:\嘉和\fancyhis\省二HIS`（Fancy.His.Admin.sln，.NET7 + FreeSql；7,462 个 .cs，排除 obj/bin）；本轮为**源码级**分析，接替 158 号（编译 DLL 字符串堆逆向）
> 工具（本仓库新增，只读源码）：`tools/fancyhis_src_entity_scan.py`（实体/枚举/注释值域）、`tools/fancyhis_src_sql_scan.py`（裸 SQL/JOIN/IN 表）、`tools/fancyhis_src_linq_scan.py`（FreeSql lambda Join）、`tools/fancyhis_src_build_candidates.py`（候选合并/查重/分级）
> 产物：`开发起步包/数据资产_新HIS逆向资产包/` 新增 7 件（fancyhis_src_* 前缀）

> **⚠️ 2026-10-28 二轮活库核验产生重要勘误——本文 §1/§2 中 owner 归属的早期推断以 §8 为准**：新HIS 已部署产品表实际落 **FXHIS owner**（经 PUBLIC 同义词裸名访问），非 HISUSER；158 号"masterdb 镜像"推断同步勘误。详见 §8。

## 1. 库位定案（dbkey→物理库，AES 解密仅判指向）

源码 `DbHelper.cs` AES（key="his" 空格垫 32、IV=AreyoumySnowman?）解密 `dbconfig.Prod.json`（publish）15+默认共 16 库位；**凭据未入档，仅记指向**（资产 `fancyhis_src_dbkeys.json`）：

| dbkey | 指向 | 说明 |
|---|---|---|
| **admindb(AppDb,默认)** | **hisuser@10.10.10.14:1521 SERVICE=his** | **FreeSqlCloud 默认库=老HIS Oracle RAC 集群**；未显式路由的实体全落此库 |
| HisRead / HISLOG | 同上（同串同库） | his 只读路由 / HIS 日志 |
| JHOpen | 120.221.183.227(公网) user=hisuser | HIS对接嘉和中间库（公网通道） |
| HisV2Open | 192.168.101.230:1521 user=his | HIS对接中间库（OPEN_* 表族在此） |
| ODS | ods@10.10.8.216 | 数据中心（=平台 ods_8_216） |
| SM | system@10.10.10.68 | 手麻（=平台 DOCARE） |
| bloodSystem | BIS@10.10.10.67 | 输血（BLDBANK） |
| Jhemr | v_birth@10.10.8.177:5432/jhemr | 嘉和生育结算（=平台 JHEMR_VASTBASE） |
| HRP / JZST / GW / ListeningReport | 10.10.10.23 / 10.10.10.120 / 10.10.10.86(PHSIL_SLXY) / 10.10.9.187:15432 | HRP耗材 / 急诊视图 / 公卫(传染病报告卡) / 听力报告 |
| ipcpivasdb / ipcicudb / ipceicudb | SqlServer 192.168.100.115 / .46(DYRM_ICU) / .46(DYRM_EICU) | 静配 / ICU / EICU |

**关键结论**：新HIS 与老HIS **同库直写**——admindb 默认连接即 hisuser 身份，158 号 8-27 活库实证 HISUSER.PLATE_EMR_PDF 存在于 .15 集群，而 16 号快照（2026-07-03，ALL_TABLES）HISUSER owner=0 表 ⇒ **新HIS 部署后在 HISUSER schema 新建全部业务表**，.14/.15 为同集群（docs99 三节点 RAC 口径一致）。

## 2. 表结构：727 实体与 HISUSER owner 元数据缺口

- 727 个 `[Table]` 实体（vs 158 编译版 519）：裸表名 666（去重 483）+ 带 schema 61（FXHIS 16 / CP 24 / HISUSER/ORDADM/LAB/COMM/MEDADM/INPADM/DRUG_USER/BLDBANK/HRPSEY656/INSURANCE 等）。
- Owner 解析（16 号快照 2,253 表 + 365 同义词）：同义词 109、唯一表名 120、显式 schema 61；**未命中 436** = ①新HIS 部署后新建的 HISUSER 表（IPC_CLI_*、OPS_CLI_*、SYS_*、DYSRMYY_MIDTAB_* 等）②中间库表（OPEN_*→HisV2Open、TASK_*→ScheduleMaster）③视图（V_CRBREPORT 等，快照仅采 ALL_TABLES）。
- **平台元数据缺口定案**：平台 HIS_SOURCE 仅登记 12 个老 owner+FXHIS(4)+HISUSER(2)，**HISUSER owner 整体缺失**；源码实体含全量列级结构+厂商中文注释（含值域说明），已沉淀为 `fancyhis_src_entity_tables.csv`（列级，含注释/主键/值域提示）。
- 新HIS 自有 schema 补充发现：FXJCPT（如 **EMR_SHOUYE 病案首页表**，含 LYFS/YLFFFS/HYZK/RYLX 等首页值域字段）。
- 实体字段注释值域提示 200+ 列（"0：不启用 1：启用"式厂商一手口径）。

## 3. 业务关系：225 条新候选（C 级，源码静态证据）

- 证据三路合并：FreeSql lambda Join 517 次调用→276 实体边（主证据）+ 裸 SQL 等值 JOIN 164 条 + 实体导航 13 处；按表对去重+组合键合并。
- 结果（`fancyhis_src_relation_candidates.json`）：表对 236；**existing 10 条与平台正式关系完全吻合**（LAB_RESULT→LAB_TEST_MASTER(TEST_NO)、DIAGNOSIS→PAT_VISIT(组合键)、ORDERS→ORDERS_COSTS(4列组合键)等）= 提取正确性实证；新候选 225、子集/重叠 1。
- 高证据量新关系样例（LINQ 调用次数）：ORDERS→ORDERS_SHEET_IMAGE(16)、CLINIC_VS_CHARGE→CURRENT_PRICE_LIST/PRICE_LIST(12/11，3列组合键)、PATS_IN_HOSPITAL→PAT_MASTER_INDEX(10)、ORDERS→DRUG_DISPENSE_PRE(10)、PUB_IPM_BILL→PUB_IPM_BILLDETAIL(8)、DOCT_DRUG_PRESC_MASTER↔DETAIL(7，PRESC_DATE+PRESC_NO 组合键)。
- 分流：**可即入平台 58 条**（两端均平台已登记 owner）；**挂起 103 条**（含 HISUSER 推断表，待元数据补采后入池，154 号先例纪律）；**ODS 侧 12 条**（dbkey=ODS 查询的 HIS./SM./JHEMR. 前缀证据，属 DATA_CENTER 镜像关系，单列 `fancyhis_src_relation_candidates_ods.json`）。

## 4. 值域：413 行候选，LYFS 与 148 口径互证成功

- 来源：①113 个源码枚举（91 个带中文成员说明，如 IPCPatientStatusLogType 的 ADT 事件码 RD=转科/RB=转床/K=接诊/C=结算找回/B=住院登记/O=出院——沿用老HIS ADT_LOG 事件码体系）②实体注释值域（修正链式"1：x，2：y"解析缺陷后 413 行）。
- **FXJCPT.EMR_SHOUYE.LYFS 源码注释值域 1/2/3/4/5/9 与平台 148 已确认口径（4=非医嘱离院、5=死亡）完全一致**——新HIS 源码独立证据互证既有 confirmed 值域。
- 真实分歧浮现（平台富语义 vs 源码简写，已按冲突流程挂人工裁决）：MEDREC.DIAGNOSIS.DIAGNOSIS_TYPE 1/2/3（平台"门急诊诊断（病案首页…）/入院诊断/出院诊断（病种统计默认口径）" vs 源码"门诊/入院/出院"）、OUTPADM.CLINIC_MASTER.REGISTTYPE 6（平台"急诊号——急诊交叉核对口径" vs 源码简写）。
- SQL IN 表字面量（TEMPLATE_CLASS/MR_CLASS/AUTO_FLAG 等 19 处）留档本地 JSON 未提交（仅观测值无含义，防猜测红线）。

## 5. 平台回写执行记录（2026-10-28，operator=zcode-20261028）

| 动作 | 对象 | 结果 | 验证 |
|---|---|---|---|
| 关系草稿 | asset.asset_relation_reviews，scope=fancyhis_src_20261028 | **58 条 draft/C**（仅两端已登记 owner 的新候选） | count=58 ✓ |
| 值域 pending | asset_column_value_domains（复用部署版 value_domain_service find_by_key/幂等/版本链） | **409 条 created pending + 4 条冲突标记**（先 dry-run 后执行，数字一致） | versions actor 计数=409 ✓ |
| 审计 | asset_govern_audit_logs 2 条（relation_review intake:58 / value_domain seed_import） | ✓ | 查询回读 ✓ |

草稿/ pending 均待人工在平台复核（关系 /relations 复核工作台、值域 confirm 仅人工权限）；**未动任何 confirmed/正式资产**。

## 6. 待办与建议

| 项 | 状态 | 下一步 |
|---|---|---|
| HISUSER/FXJCPT owner 元数据补采 | 已备 SQL 包（`HISUSER_owner元数据补采SQL包_20261028.sql`，纯数据字典分页限量） | 夜间窗口或白天批准后经 sjzc live 执行→平台登记→103 条挂起候选转草稿 |
| ODS 侧 12 条候选 | 本地 JSON | 走 sql-relation-intake 以 DATA_CENTER 系统入草稿 |
| 4 条值域冲突 | 平台 conflicted | 用户裁决（resolve-conflict） |
| 58 条关系草稿 | 平台 draft | 用户复核批准/拒绝 |
| 嘉和仓回流 | 未写（红线） | 建议把库位定案/58+103 候选结论按嘉和仓规则登记（docs/35 §12 JHApi 死代码定案可互参） |
| 158 号遗留"未归类 27 表" | 部分解决 | 源码证据已覆盖其多数归属（OPEN_*/TASK_*/HISUSER 新表） |

## 7. 红线遵守

源码全程只读（未运行程序、未反编译运行态）；AES 解密仅判库位指向、密码零落盘零回显；平台侧仅经评审草稿/pending 通道写入（幂等、带审计、可整体按 scope 撤销），未动 confirmed/正式关系；HIS 源库零 live 查询（一轮）；患者明细零导出；跨仓（嘉和）零写入。占用登记 `tools/ai_handoff.py`（session=zcode-20261028-hisuser-src），完成后释放。

## 8. 2026-10-28 二轮：活库核验（用户批准白天只读）与勘误

用户当日批准"限制可以只读分析，不用夜间，不要过于大量消耗资源，正常查询可以"。经 8.83 容器受控连接器（通道②，会话身份 **READY_HIS**）执行字典级限量采集：FXHIS/FXJCPT/HISUSER 三 owner 表+列+注释+主键+视图（592 表/604 视图/约 2.6 万列/455 主键行）+ 436 未命中实体名定向同义词解析 + 实例身份探查，产物 `fancyhis_src_live_metadata_20261028.json`。

**勘误与新定案（推翻/修正一轮推断）**：

1. **新HIS 产品 schema = FXHIS**：SYS_EMPLOYEE/SYS_MESSAGE_PUSH/OPS_CLINIC_INFO/PUB_DICTIONARY/CA_STAMPSIGN_LOG 等 79 表经 **PUBLIC 同义词 → FXHIS owner**（共 133 条 FXHIS 同义词）供应用裸名访问；FXHIS 176 表+126 视图，**活跃写入实证**（OPS_CLINIC_INFO 110 万行、SYS_MESSAGE_PUSH 114 万行、SYS_PAYMENT_LOG 119 万行，LAST_ANALYZED=10-27 昨夜）。一轮"HISUSER 新建 436 表"推断**错误**，HISUSER@his 集群 392 表实为帆软 FINE_*/SMP_*/QRTZ 等工具表（另有 PLATE_EMR_PDF 病案 PDF 表 45 万行活跃）。
2. **158 号勘误**："裸 SYS_EMPLOYEE 应落 masterdb 镜像/同义词"→ 实为 **FXHIS.SYS_EMPLOYEE**（PUBLIC 同义词）。
3. **.14/.15 同库定案成立**（一轮结论保留）：DB_NAME=his、实例 his1@hisdb01；新HIS 生产配置只连 .14，其昨夜写入的表在 .15 会话立即可见 ⇒ 同一 RAC 集群。
4. **未部署模块定案**：158 张实体表（IPC_CLI_*/OPS_CLI_RECIPEDETAIL/BUS_MEDICALORDERCDA/DYSRMYY_MIDTAB_*/HIS_SYBCCX 等）在 his 集群**无表、无同义词** ⇒ 本院未部署（DYSRMYY_MIDTAB_*/OPEN_* 属 HisV2Open 中间库、TASK_* 实际在 his 集群 TASK owner 13 表）。TASK owner（13 表）与 YGYJ（1 表）为新发现 owner。
5. **部署拓扑混合**：新HIS 表多数在 FXHIS，少数在 COMM（INPUT_DRUG_LISTS 静配族 4 表、V_CLINIC_NAME_DICT 等 7 表）与 SYSTEM（DICTIONARYSET）；FXJCPT 24 表+264 视图=病案首页/上报域（EMR_SHOUYE/SECURE_CORE 实证）。

**平台二轮回写（dry-run 先行、事务、审计齐）**：

| 动作 | 结果 | 验证 |
|---|---|---|
| 关系草稿补充 | **+38 条**（FXHIS 修正 owner 后新可入；scope 总数 **96**） | count=96 ✓ |
| ODS 侧草稿 | 12 条对 DATA_CENTER 正式关系查重去 5 条，**+7 条**（scope=fancyhis_src_20261028_ods） | count=7 ✓ |
| 值域修正 | 36 条 pending 的 schema 修正（HISUSER→FXHIS 29、→COMM 7）；176 条未部署表值域 note 标注"源码留档" | UPDATE 逐条=1 ✓ |
| 全量列级核验 | **96 对可入草稿关系 join 列 0 缺失**（活库字典+16 快照双源核验，含 CURRENT_PRICE_LIST 28 列专项实证） | ✓ |
| 审计 | round2 汇总 1 条 | ✓ |

仍挂起（owner 解析为 TASK/未部署/他库）：55 对（候选 JSON 标记 hold_for_metadata）。

**二轮待办**：平台 FXHIS owner 元数据登记（现仅 4 表，采集件已备，走 collect-metadata schema_filter 通道待用户执行）；96+7 草稿与 4 值域冲突人工复核；TASK owner 13 表是否登记平台待定。

## 9. 2026-10-28 三轮：草稿逐条仔细核查与纠错（用户"请你仔细帮我把草稿核查下"）

对平台 103 条草稿（96+7）做了六项核查：**①全库查重**（1413 条正式关系含 769 条 null 系统码遗留行 + 841 条既有草稿池，一轮只对 38 条 HIS_SOURCE 正式关系查重属盲区）；**②内部重复**；**③ODS 7 条对 DATA_CENTER 元数据列级核验**；**④结构检查**（自连接/列数/条件一致性）；**⑤全量证据行级复检**（按候选 JSON 全路径定位，防同名文件误配；逐行判注释/代码——发现 LINQ 扫描器未跳过 `//` 注释的缺陷）；**⑥疑点回源深查**（读取源 SQL 原文定案）。

**发现并处置 17 条问题草稿（已驳回留痕，operator=zcode-20261028-audit）**：
- 重复 8 条：与 r197_intake 既有草稿同键 5 条（843/844/861/865/885）、与正式关系 567 重复 1 条（859）、与 formal 池草稿重复 2 条（894/1021）——一轮查重盲区补上；
- 解析缺陷 4 条：**1022** 两侧列数不等（DEPTCODE 同 join 两列被错误合并→拆分重插 1035/1036）；**1028** 原文为拼接连接 `F.DRUG_SPEC||FIRM_ID=ITEM_SPEC` 键被歪曲（且属 his 集群被误标 ODS→转配方候选）；**1033** RESCUE_EVT 实为 **WITH 子句 CTE 名**非物理表（his/ODS 两库 ALL_OBJECTS 均无）→撤销；**1034** SURGERY./MEDREC. 前缀=his 集群关系（`_freeSql` 默认库）被误标 ODS→按 HIS_SOURCE 重建为 1037；
- **幻影证据 5 条**（858/876/883/893/991）：全部证据位于源码**注释掉的代码行**（LINQ 扫描器缺陷），撤销；
- 修正重插 4 条：1035/1036（1022 拆分）、1037（手术主↔就诊重建）、**1038 手术主↔手术名称三键**（审计补录：SecureCoreService sql10 EXISTS 子查询，快照列实证）。

**终态：活跃草稿 90 条**（HIS 86 + ODS 4），分级 **A 推荐批准 25 / B 逐条过目 65**，复核清单=[fancyhis_src_draft_review_packet_20261028.md](数据资产_新HIS逆向资产包/fancyhis_src_draft_review_packet_20261028.md)（含逐条 id/键/证据量/备注与全部驳回理由）。同表对不同键并列（多为组合键拆分或不同业务入口）均已在 B 级标注。

## 10. 2026-10-28 四轮：值域活库采集核验（用户"hisuser库的值域能否再采集下确认下"）

对 409 条 pending 值域按 156 列分组活库核验（85+2 条限量查询：小中表全表 GROUP BY 49 列、大表 10 万行样本 26 列、**EMR_SHOUYE 等 3 对象实为视图**另采 7 列、字典联查 2、ALL_OBJECTS 复查 1）：

- **活库核验 81/156 列；码命中 114（已全部追加 live_probe 证据含计数）、未观测 110（已逐条 note 标注）**；其余 75 列在未部署表上无法活验。未观测≠证伪：全表 GROUP BY 未观测（如 SYS_USER.STATUS 的 2/3=待改密/待激活状态未启用）与样本段全空（如 SETTLE_TYPE 类列旧行段 NULL=列后加）分别注明；新增观测值 30 个（如 INSUR_CLASS 3/4/5、CONSULTATION_TYPE 1-4、**EMR_SHOUYE.HYZK 混入自由文本"离异"×30 与码 5×3=数据质量观察**）无含义按防猜测红线不入库，留档待确认。
- **冲突裁决证据到手**：活库字典 **COMM.DIAGNOSIS_TYPE_DICT 12 条权威对照**（1=门诊诊断、2=**入院初诊**、3=出院诊断、4=手术并发症、5=并发症、6=院内感染、7=损伤和中毒的外部原因、8=病理诊断、9=死亡根本原因、A/B/C=中医诊断）+ DIAGNOSIS 实测分布（码 1-9 全在用，3 出院诊断 15.4 万占主导）已作为 dict_table 证据追加到 3 条 conflicted 行——与源码"门诊/入院/出院"简写互相印证，与平台"门急诊诊断（病案首页…）"的 1 号口径差异交人工裁决；REGISTTYPE 活库样本段全空（无裁决证据，维持冲突）。
- **三对象"未部署"定性更正为视图**：FXJCPT.EMR_SHOUYE（首页视图，7 列已活库核验：XB=1/2 在用 9 未用、RYLX 四码在用、CYFS 三码在用、LYFS 5/6 码在用、YLFFFS 仅 01/02/07/08 在用）、COMM.INPUT_DRUG_LISTS、COMM.INPUT_DRUG_LISTS_FOR_PRE（静配输入视图）——二轮"无表无同义词=未部署"对这三者修正为"实为视图"。
- 产物：[fancyhis_src_value_domain_live_verification_20261028.json](数据资产_新HIS逆向资产包/fancyhis_src_value_domain_live_verification_20261028.json)（逐列 hit/miss/观测计数/字典对照全量）；平台回写两批（live_verify 审计 2 条，operator=zcode-20261028-verify）。
