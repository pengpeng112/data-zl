# JHEMR 12,903 / HIS 5,918 列明细-表级计数漂移 · 平台侧预定位（R1 深化）

> run_id=r205-20260926 ｜ 2026-09-27（第 2 次运行白天段）｜ 通道：SSH→8.83 psql 只读平台库（零源库连接）
> 输入：asset.asset_tables × asset.asset_columns 明细级对账（SQL：_scratch/r205_drift.sql、r205_drift2.sql）
> 结论修正 R1 猜测：**漂移主体与 189/191 扩窗无关**，是 confirmed_empty 表的入库路径差异 + 大小写双登记视图。

## 1. 对账总表（平台现值，2026-09-27 复核）

| 系统 | tables | cc_sum | col_rows | drift | 复核 |
|---|---|---|---|---|---|
| JHEMR_VASTBASE | 1,421 | 24,831 | 11,928 | −12,903 | 与 R1 一致 |
| HIS | 1,241 | 19,942 | 14,024 | −5,918 | 与 R1 一致 |

## 2. JHEMR 12,903 完全分解（两成分，闭合）

1. **808 张 confirmed_empty 表，cc 合计 12,769，列明细 0 行**：
   - 全部 `row_presence_status=confirmed_empty`、`source='JHEMR Vastbase read-only metadata'`、created_at 空；
   - schema 分布：jhemr 518 表（cc 8,667）/ jhnis 256（3,589）/ report 25（424）/ jhcdr 5（60）/ jhfile 3（27）/ fxcx 1（2）；
   - 样本：jhdr_temp(346)、jhwt_temp_042(242)、jhcard_sd_* 系列卡片索引表——多数本身像临时/统计中间表。
2. **大小写双登记视图 ×2 差 134**：`v_hisshouye1` 与 `v_HISshouye1`（schema jhemr）各 cc=134 而列明细各 67 行——
   同一视图两个大小写壳，column_count 侧疑似双份登记（134=67×2？单视图 cc 134/明细 67，两壳共虚高 134）。

## 3. HIS 5,918 完全分解（两成分，闭合）

1. **492 张 confirmed_empty 表，cc 合计 6,062，列明细 0 行**：全部 12 个业务 schema（MEDREC 81/LAB 123/COMM 101/…），
   `row_presence_status=confirmed_empty`、created_at 全空、source 为 'HIS MEDREC' 等旧标签。
2. **HISUSER 反向 −144**：HISUSER 2 张表 cc=0 但列明细 144 行（表级计数缺失，明细反而存在）。

合计 6,062 − 144 = 5,918 ✓（有明细的其余表 cc 与明细严格相等）。

## 4. 机制判读（待 R4 夜窗源端核实）

- **confirmed_empty 表的入库路径**：表级登记（含 column_count）与列明细写入不是同一通道——空表判定成立时列明细被跳过，
  而 column_count 已随结构登记写入。JHEMR（vastbase 导入脚本）与 HIS（旧入库器）呈现同一模式，属平台侧系统性口径，不是单系统事故。
- 平台使用口径（即刻生效）：**JHEMR/HIS 的列明细不可当作全量；涉及 confirmed_empty 表的列级查询须走源端核验**；
  `column_count` 对这类表仍可能有效（R4 抽核后定）。

## 5. R4 夜窗核实清单（W2/W1 收窄后目标）

| # | 对象 | 核实问题 | 方法（夜窗，限额内） |
|---|---|---|---|
| 1 | JHEMR 808 confirmed_empty 表 | 源端是否真空表；源端列数是否=column_count | 采集器全量对象清单 + 抽 10–20 张对列数 |
| 2 | v_hisshouye1 / v_HISshouye1 | 是否同一视图大小写双登记；真实列数 67 还是 134 | 源端 catalog 单点查询 |
| 3 | HIS 492 confirmed_empty 表 | 同 #1 | 同 #1 |
| 4 | HISUSER 2 表 | 源端列数（144?）；表级 cc=0 与 freshness 原因 | W1 顺带 |

## 6. 后续动作

- 本发现并入 R9 差异包素材（confirmed_empty 表列明细补采候选 + 大小写双登记清理候选 + HISUSER 表级计数修复候选），均候选不自动 apply。
- R6 分类时 confirmed_empty 表单独标记（历史/临时类候选），不与核心业务表混分。
