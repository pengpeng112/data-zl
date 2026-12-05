> 类别：证据链

# 220 新输血系统（熙恒 XH_BIS_4.0）纳入与表关系沉淀记录

> 类别：证据链（2026-10-28 完成；承接 218 号三甲视图结构资产包的"新输血凭据失效"受阻项与批2 工单 T-B02-2）

## 1. 任务与授权

用户 2026-10-28 提供 SQL Server 凭据（库 XH_BIS_4.0；账号 sa / Xiheng_user），要求"只读看看，探索表结构和数据关系等，加入到数据资产系统中"。全程只读 SELECT（sys.*/information_schema 字典 + 限量 COUNT DISTINCT），无 DDL/DML。

## 2. 环境

| 项 | 值 |
|---|---|
| 实例 | 10.10.8.7:1433，SQL Server 2012 SP3 (11.0.6020) |
| 数据库 | **XH_BIS_4.0（现行，本文对象）**；XH_BIS（旧版 141 表+35 视图，含同名 EMR 视图+HDR_*/JCPT_* 互联互通族）；HyAppFrame（厂商框架 29 表） |
| 平台登记 | 系统 `TRANSFUSION_NEW`（新输血系统(熙恒)）+ 数据源 `bloodnew_sqlserver_10_10_8_7` |
| 凭据件 | `/etc/data-asset/credentials/bloodnew_sqlserver_10_10_8_7.readonly`（0600；**现=sa**，旧件备份 `.bak-20261028`） |
| 数据源修正 | database_name 由三库逗号串修正为 `XH_BIS_4.0`（原值导致连接器无法建连） |

**账号权限事实（重要）**：Xiheng_user 元数据可见性被厂商限权——仅能看到 4 个对象（恰为 4 个 EMR 上报视图）/134 列，且无法访问 XH_BIS 库；sa 可见全量。**建议**：请厂商/DBA 给 Xiheng_user 授 XH_BIS_4.0 的 VIEW DEFINITION+SELECT（即可用最小权限账号替换凭据件中的 sa）。

## 3. 结构采集与入平台

- 采集（sys.* 字典，经平台受控连接器只读）：**92 对象（76 表 + 16 视图）/ 2041 列 / 76 表行数**；声明外键仅 1 个（关系靠数据核验）。
- 中文名：Sys_TableInfo(86)/Sys_TableColumn(1676) 框架自描述表提供中文名（如 Doc_ApplySheet.申请单号/住院号/身份证号）；扩展属性注释极少。
- 入平台（217 号同款容器内脚本，幂等护栏+审计 `onboard-bloodnew-20261028`）：asset_tables 92 + asset_columns 2041 + asset_relations 24（**21 formal + 3 candidate，端点五元组零失配**）；sjzc 双通道回读一致。
- 清理：删 134 列自动采集残留（平台 AI 上下文采集器在 Xiheng_user 测连窗口自动采的 4 视图列，无注释/敏感标记；删除后统一全量导入）。
- 本地资产包三件套全量刷新（.bak.20261028b 备份 217 后上午状态）：tables 18,903 / columns 255,948 / relationships 1,413 行。

## 4. 业务域地图（写 SQL/视图 AI 必读）

| 域 | 表 | 说明 |
|---|---|---|
| 临床申请 | **Doc_ApplySheet(109列/2087行)**、Doc_ApplyItems(3014) | 业务主表：AppId 主键、ApplyNo 申请单号、HospNo/VisitNo 患者键、DeptCode、HigDocCode 审核医师 |
| 血袋 | **Xk_BloodBag(81列/2751)** | BgId；AppId/EntryId/TakeId/ReacId/ReturnId/ScrapId 挂靠各环节单据；RecoveryTime=回收；IsSended=已发血 |
| 入库/盘点/退回/报废 | Xk_BloodEntry(188)、Xk_BloodInventory(Detail)、Xk_BloodReturn(7)、Xk_BloodScrap(9)、Xk_PatrolRecord(8755 巡检) | |
| 护理/术中 | Nur_BloodTakeSheet(1720 取血单)、SM_bis_blood_infusion(1005 手麻术中输血，PAT_ID/VISIT_ID=HIS 键跨系统) | |
| 配血/检验 | Lis_CrossConfig(2511 交叉配血)、Lis_List/Item/Result、**Lis_ResultRef(52645)** | ResultRef.Type='申请单' PIVOT 取输血前八项（视图在用） |
| 字典 | Dict_BloodBreed(19)/Details(133)/Class(7)、Sys_ReactionTypeDict(29) | 值域证据见 output_r220/dict_values |
| 就诊/收费 | Yy_MedRecords(24891)、Yy_ChargeDetails、charge_item、V_Charge_BloodFee/CrossFee | |
| 病案汇总 | BA_CYHZ(20307)、BA_SSxx(31051)、手术操作(3507，中文表名) | |
| **上报落地层** | **LS_apply(26079)/LS_applyItem(38031)/LS_useBlood(32344)** | **列名=三甲规范目标字段的上报落地/同步表，勿当业务源**（业务源=Doc_*/Xk_*） |
| **三甲上报视图** | **EMR_BLOOD_APPLY_REPORT(47列)/_ITEM(15)/EMR_TRANSFUSION_RECORD(61)/EMR_BLOOD_DESTROY_RECORD(11)** | 新库已具备台账输血 4 表同名视图（定义见 output_r220/视图定义_*.sql） |
| 对接 | v_ewell_blood(移动护理血袋)、v_hrp_in/out(HRP)、Sys_*(框架)、Sys_User0701(备份)、tmp_/Test*(临时) | |

## 5. 关系沉淀（24 条：A=视图在用+核验 1.0；B=数据核验≥0.99；C=结构推断）

核心链条（2026-10-28 live COUNT DISTINCT，21 组全验，13 组 100%）：

- **Xk_BloodBag.AppId → Doc_ApplySheet.AppId**（1.0；EMR_TRANSFUSION_RECORD/v_ewell_blood 视图在用）——血袋挂申请单是全库主轴
- Doc_ApplyItems.AppId→Doc_ApplySheet.AppId（0.9962；ITEM 视图在用）
- Doc_ApplySheet.DeptCode→Sys_Department.DepartmentCode（1.0）、HigDocCode→Sys_User.UserName（1.0，按账号非数字 id）、VisitNo→Yy_MedRecords.VisitNo（1.0，v_ewell 在用）、HospNo→Yy_MedRecords.HospNo（1.0）
- Xk_BloodBag：BloodBreedId→Dict_BloodBreed（1.0）、BloodBreedDetailsId→Dict_BloodBreedDetails（1.0）、EntryId→Xk_BloodEntry（0.9947）、TakeId→Nur_BloodTakeSheet（0.9993）、ReacId→Xk_UnusualReaction（1.0）、ReturnId→Xk_BloodReturn（1.0）、ScrapId→Xk_BloodScrap（1.0）
- Lis_CrossConfig.BgId→Xk_BloodBag.BgId（0.9996，双键 BgId+AppId）、Lis_ResultRef.AppId(申请单)→Doc_ApplySheet（0.9962）、Xk_UnusualReaction.AppId→Doc_ApplySheet（1.0）、Xk_PatrolRecord.AppId/BgId→申请单/血袋（1.0/0.9996）、Nur_BloodTakeSheet.AppId→Doc_ApplySheet（1.0）
- LS_* 落地层内部：useBlood.APPLY_NUM→apply（1.0）、applyItem→apply（1.0）
- C 级：Doc_ApplyItems.BloodBreedId→Dict_BloodBreed、Xk_BloodBag.SelfAppId→Doc_ApplySheet（自体血）、SM_bis_blood_infusion.PAT_ID→Yy_MedRecords.HospNo（跨系统待核）

被弃用证据：EMR_TRANSFUSION_RECORD 中 Xk_AssessAfterTransfusion（输血疗效评估）JOIN 已被注释弃用（表不存在于 4.0）。

## 6. 三甲台账相关性（联动 218 号资产包）

- 台账输血 4 表（行 32-35）现行源=旧库 10.10.10.67（BIS×3+ERM，已停更 3-7 月）；**新库 XH_BIS_4.0 已有同名 4 视图**（口径见视图定义：ORG_CODE/DISTRICT_CODE 固定值、血型 CASE 映射、SYSTEM_TIME=ApplySheetSendTime/CreateTime/RecoveryTime/SendTime）。
- **双库比对已完成（2026-10-28，用户裁定切新库后）**：结论与新库视图整改清单、数据衔接缝（回收 4-08..7-02 空洞约1700袋、7月并轨双录、品种代码两处口径冲突、TRANS 缺必填列 TRANSFUSION_VAR）见 [双库比对报告](output_r220/双库比对_输血4表_20261028.md)。
- 218 号资产包"受阻"项中"新输血凭据失效"已解除；血袋回收 ERM（旧库）结构已补采（比对数据源件含 DDL）。

## 7. 证据

`output_r220/`：xh40_metadata（92对象/2041列/关系+核验）、视图定义×5（sql）、dict_values、关系核验、declared_fks、导入/组包/同步脚本；容器 /tmp 导出件已消费。凭据不入 Git/文档。

## 8. 观察项（非行动）

- Sys_Log 46 万行（日志）；TestDb/TestService/tmp_* 为测试残留；Sys_User0701 为 2025-07-01 前用户快照。
- XH_BIS（旧版库）与 HyAppFrame 未纳入本次导入（现行=XH_BIS_4.0）；如需可在数据源上分库注册后按同流程补。
- 平台 AI 上下文采集器会在连接器使用时自动采集可见列（本次 134 列残留来源）——多账号可见性差异会造成半量采集，换账号后宜复核。
