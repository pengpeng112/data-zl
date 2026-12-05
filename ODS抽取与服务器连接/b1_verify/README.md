# B1 隔离验证包（61 号 JHEMR→ODS 抽取改造，B1 补强版）

> 类别：执行包（隔离实现与演练）
> 日期：2026-12-04（补强版 21:13）；状态：**隔离演练 17/17 通过**；真实 DataX/Oracle 11g 的 V3/V5/V7 等项随 B2 验收单执行（[b2_B2执行参数与验收单](../b2_B2执行参数与验收单_20261204.md)）
> 授权范围：本目录只在本机运行合成数据演练；不访问生产；不含凭据与患者数据

## 一、怎么跑

```bash
F:/python/数据资产/backend/.venv/Scripts/python.exe run_drill.py
```

- 全部通过退出码 0；证据 JSON 写入 `drill_evidence/`（每场景每断言、正式表快照与水位前后读回）。
- 最近一次结果：**17/17 通过**（drill_20261204_211327.json）。

## 二、文件

| 文件 | 内容 |
|---|---|
| `doc_pipeline.py` | 最小批次管道：open 冻结键清单 → 按清单暂存（尝试号）→ 逐键核对+三表漂移检测 → VERIFIED 门 → 单事务发布+水位 |
| `run_drill.py` | T1–T17 场景编排与断言 |
| `datax_templates/stg_index.json / stg_text.json / stg_dg.json` | 参数化 DataX 配置（列清单与生产一致；占位符 `@WIN_LOW@/@WIN_HIGH@/@ATTEMPT_BATCH@` 由控制入口替换；`errorLimit.record=0`） |
| `oracle_publish_template.sql` | **完整 DDL**（暂存 4 表：67+2+10 列逐列对齐两侧实测类型 + BATCH_ID）+ 发布事务骨架（发布门/逐键核对/MERGE 三表/水位同事务；B2 用 ROLLBACK 模式） |
| `column_mapping_20261204.md` | 逐列映射核对表（源列→Reader→Writer→暂存/正式类型），3 处差异标注 R1/R2/R3 |
| `control_entry.py` | B2/B3 批次控制入口：默认 dry-run 打印窗口/渲染件/核对与发布命令；`--discover` 经 sjzc 只读实测源端键数（已验证：65 分钟窗 key_total=59、dg_only=3） |

## 三、本版设计点（对照补强要求）

| 要求 | 实现 | 场景 |
|---|---|---|
| 固定每批键清单与尝试号 | `open_batch` 生成清单并存台账 `key_list_json`；stage/verify/publish 全程用同一份冻结清单；重暂存使尝试号+1 并使旧校验失效 | T13 |
| 只允许已校验的当前尝试发布 | 状态机 `STAGED→(verify ok)→VERIFIED(记录 verified_attempt)→PUBLISH`；状态不符或 attempt≠verified_attempt 一律拒绝 | T12 |
| 漂移保护覆盖索引/正文/DG | verify 阶段按 ID 回读源端当前快照（修改时间+正文内容+DG 子键版本与内容），任一漂移判 FAILED 不发布 | T11 |
| 旧批保护覆盖索引/正文/DG | 发布前逐键比较：索引版本旧 / DG `content_dt` 旧 / 正文不一致且索引版本相同（歧义保守拒绝）→ STALE | T9、T14 |
| 三表同批、一次提交、水位同事务 | 发布单事务：索引 upsert + 正文 upsert + DG 按冻结清单完整子键集合合并（含减到零）+ 水位 UPDATE + COMMIT | T1、T16 |
| 回调失败单独记录、按 run_id 回读 | 提交成功回调失败 → `COMMIT_UNKNOWN`；`recover_unknown_commit` 逐键回读一致则补记水位，否则重校验后幂等重发布 | T8、T17 |
| 逐列核对与完整 DDL | `column_mapping_20261204.md`（67+2+10 列逐列）+ `oracle_publish_template.sql`（完整 DDL） | V1–V2（B2 实测） |

## 四、场景与结果（2026-12-04 21:13 实跑，17/17）

| 场景 | 验证内容 | 结果 |
|---|---|---|
| T1 新建发布 | 新建进窗、三表一次发布、水位推进 | PASS |
| T2 同批重跑 | 重复发布被拒；同窗口重抽两次，正式表逐键相同 | PASS |
| T3 DG 单独更新 | 仅 DG 变 → DG 信号命中，DG 更新、索引/正文不动 | PASS |
| T4 DG 子键减少 | 3→2 子键，目标按文书完整集合合并 | PASS |
| T5 逻辑删除 | delete_flag 同步；正文/DG 默认保留（可切 remove） | PASS |
| T6 跨日修改 | 老文书按修改信号命中，键唯一 | PASS |
| T7 失败路径 | 暂存脏数据/源查询失败/发布事务中断：正式表与水位均不推进，重试恢复 | PASS |
| T8 回调中断 | COMMIT_UNKNOWN → run_id 回读恢复 → 水位补记；二次恢复幂等 | PASS |
| T9 旧批晚到 | 已校验旧版本批 → STALE 拒绝，新值不被覆盖 | PASS |
| T10 孤儿与空键 | 孤儿键隔离；空键脏行暂存即失败 | PASS |
| T11 源漂移检测 | 暂存后源端再改（索引版本+正文内容均检出）→ FAILED 不发布；下一批重抽一致 | PASS |
| T12 未校验拒绝 | 未校验发布拒绝；校验后重新暂存（尝试号变化）发布仍拒绝 | PASS |
| T13 清单冻结 | open 后源端变化（窗内晚到/窗外新增）不入本批；重叠窗口由下批补齐 | PASS |
| T14 旧 DG 批晚到 | 索引未变仅 DG 更新的旧版本批 → DG 版本保护拒绝 | PASS |
| T15 正文/DG 独立变化 | 同批 R1 仅正文变、R2 仅 DG 变，互不影响各自正确 | PASS |
| T16 DG 减到零 | 唯一子键被删光 → 目标该文书 DG 清空，索引/正文正常 | PASS |
| T17 水位保持 | 回调失败→恢复→水位保持；后续失败批不动水位，成功批才推进 | PASS |

## 五、剩余待真实环境验证（全部纳入 B2 验收单，编号对应）

| 项 | 说明 | B2 验收 |
|---|---|---|
| errorLimit.record=0 真实行为 | DataX 进程码/回调/暂存无脏行 | V3 |
| Oracle 11g 实际承载 | 类型/LOB/TO_CHAR→DATE 隐式转换 | V1/V4/V5 |
| 发布事务真实回滚 | MERGE 三表+水位后 ROLLBACK 零残留 | V7 |
| 三 Reader 快照漂移接线 | 隔离版已实现（current_snapshot）；生产控制入口接线 | V6 |
| R1/R2 列宽风险量化 | 源端超宽统计（TOPIC_DOCTOR_NAME / DG_PLAIN_CONTENT>4000B） | V2 |

## 六、回退

- 演练为内存 SQLite，无持久副作用；删除本目录即可完全回退。
- 生产侧（B2 起）的回退见 [B2 验收单 §五](../b2_B2执行参数与验收单_20261204.md) 与 B0 证据 §10（作业配置哈希基线）。
