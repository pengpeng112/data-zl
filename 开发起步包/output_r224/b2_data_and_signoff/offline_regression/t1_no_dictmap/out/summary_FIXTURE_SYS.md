# T3 采集摘要：FIXTURE_SYS（2026-12-05T23:49:26）

- 成功列 **3**；跳过 0（高基数/PII 作废/预算）；错误 1
- 预算：查询 4/50，源端耗时 0s/600s；锚定回填列 0（仅 --dict-map 显式锚定）
- 熔断：未触发；断点续跑：`--resume`（state: t3_FIXTURE_SYS.json）

| schema.table.column | tier | method | 值数 | 备注 |
|---|---|---|---|---|
| S.DICT_A.CODE | A | full_group_by | 2 | 字典表 |
| S.DICT_B.CODE | A | full_group_by | 2 | 字典表 |
| S.T1.STATUS | A | full_group_by | 2 |  |
