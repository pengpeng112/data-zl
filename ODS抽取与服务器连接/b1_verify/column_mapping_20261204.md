# 逐列映射核对表（61 号 B1：源列 → DataX Reader/Writer → ODS 暂存/正式类型）

> 类别：执行证据（2026-12-04 21:05 经 sjzc 只读回读两侧全部列）
> 源：嘉和 Vastbase `jhemr.jhmr_file_index`(67 列)、`jhfile.jhmr_file_content_text`(2)、`jhfile.jhmr_file_content_dg`(10)
> 目标：ODS Oracle 11g `JHEMR` 三表（实测）↔ 暂存 `JHEMR_STG`（oracle_publish_template.sql，与正式逐列同型 + BATCH_ID）
> 结论先行：**67+2+10 列位置一一对应、列名一致、类型可承载；3 处差异已标注（R1/R2/R3），无阻断项。**

## 一、索引表（67 列，Reader=postgresqlreader querySql 直取，Writer=oraclewriter 按位置绑定）

图例：R=直取一致；T=Reader 用 `TO_CHAR(列,'YYYY-MM-DD HH24:MI:SS')` 输出文本、写入 DATE 列（现网隐式转换已验证：12-01 月更 17.4 万行 0 失败 + 增量每轮 0 失败）。

| # | 列名 | 源类型 | Reader | ODS 正式=暂存类型 | 核对 |
|---:|---|---|---|---|---|
| 1 | PATIENT_ID | varchar(24) NN | R | VARCHAR2(24) | 一致 |
| 2 | VISIT_ID | numeric(4) NN | R | NUMBER | 一致 |
| 3 | FILE_NO | numeric(5) NN | R | NUMBER | 一致 |
| 4 | FILE_NAME | varchar(24) | R | VARCHAR2(24) | 一致 |
| 5 | TOPIC | varchar(120) | R | VARCHAR2(120) | 一致 |
| 6 | CREATOR_NAME | varchar(80) | R | VARCHAR2(80) | 一致 |
| 7 | CREATOR_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 8 | CREATE_DATE_TIME | oradate | T | DATE | 一致 |
| 9 | LAST_MODIFY_DATE_TIME | oradate | T | DATE | 一致（变更水位列） |
| 10 | MR_CLASS | varchar(18) | R | VARCHAR2(18) | 一致 |
| 11 | PRINT_FLAG | numeric(3) | R | NUMBER | 一致 |
| 12 | MR_CODE | varchar(75) | R | VARCHAR2(75) | 一致 |
| 13 | FILE_FLAG | varchar(1) | R | VARCHAR2(1) | 一致 |
| 14 | HOUSEMAN | varchar(24) | R | VARCHAR2(24) | 一致 |
| 15 | ON_DUTY_FLAG | numeric(1) | R | NUMBER | 一致 |
| 16 | CAPTION_DATE_TIME | oradate | T | DATE | 一致 |
| 17 | FILE_EDIT_APPLY_PRIORITY | numeric(1) | R | NUMBER | 一致 |
| 18 | FILE_EDIT_APPLY_TIME_LIMIT | oradate | T | DATE | 一致 |
| 19 | DEPT_CODE | varchar(24) | R | VARCHAR2(24) | 一致 |
| 20 | TOPIC_DOCTOR_NAME | varchar(80) | R | **VARCHAR2(24)** | **R1 截断风险**（见下） |
| 21 | TOPIC_DOCTOR_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 22 | TOPIC_TITLE_NAME | varchar(18) | R | VARCHAR2(18) | 一致 |
| 23 | TOPIC_TITLE_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 24 | PHOTOCOPY | numeric(1) | R | NUMBER | 一致 |
| 25 | EDIT_DISABLE | numeric(1) | R | NUMBER | 一致 |
| 26 | SHCZZT_FLAG | varchar(100) | R | VARCHAR2(100) | 一致 |
| 27 | HOSPITAL_NO | varchar(75) NN | R | VARCHAR2(75) | 一致 |
| 28 | FILE_VISIT_TYPE | numeric(2) NN | R | NUMBER | 一致 |
| 29 | FILE_UNIQUE_ID | varchar(72) | R | VARCHAR2(72) | 一致（同步键） |
| 30 | FILE_V5_FLAG | numeric(1) | R | NUMBER | 一致 |
| 31 | FILE_COMMENT | varchar(300) | R | VARCHAR2(300) | 一致 |
| 32 | BABY_NO | numeric(2) NN | R | NUMBER | 一致 |
| 33 | HOUSEMAN_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 34 | PATIENT_CUR_DEPT_CODE | varchar(24) | R | VARCHAR2(24) | 一致 |
| 35 | LAST_MODIFY_USER_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 36 | LAST_MODIFY_USER_NAME | varchar(60) | R | VARCHAR2(60) | 一致 |
| 37 | FIRST_MR_SIGN_DATE_TIME | oradate | T | DATE | 一致 |
| 38 | MODIFIY_TOPIC | numeric(1) | R | NUMBER | 一致 |
| 39 | MODIFIY_TOPIC_DOCTOR | numeric(1) | R | NUMBER | 一致 |
| 40 | MODIFIY_TOPIC_TITLE | numeric(1) | R | NUMBER | 一致 |
| 41 | DEFAULT_DATE_TYPE | numeric(1) | R | NUMBER | 一致 |
| 42 | DEFAULT_TOPIC_VISIBLE | numeric(1) | R | NUMBER | 一致 |
| 43 | TOPIC_UNDERLINE_TYPE | numeric(2) | R | NUMBER | 一致 |
| 44 | PRINT_NEED_FINISH | numeric(1) | R | NUMBER | 一致 |
| 45 | SING_NEED_DIAG | numeric(1) | R | NUMBER | 一致 |
| 46 | CALL_BACK_FLAG | numeric(1) | R | NUMBER | 一致 |
| 47 | MONITOR_CODE | varchar(17) | R | VARCHAR2(17) | 一致 |
| 48 | NEW_PAGE_FLAG | numeric(1) | R | NUMBER | 一致 |
| 49 | NEED_CHANGE_TOPIC_FLAG | numeric(1) | R | NUMBER | 一致 |
| 50 | NEED_PARENT_SIGN_FLAG | numeric(1) | R | NUMBER | 一致 |
| 51 | LAST_MODIFY_GUID | varchar(54) | R | VARCHAR2(54) | 一致 |
| 52 | DELETE_FLAG | numeric(1) | R | NUMBER | 一致（删除标记） |
| 53 | SHARE_FILE | numeric(1) | R | NUMBER | 一致 |
| 54 | IS_LOCKED | numeric(1) | R | NUMBER | 一致 |
| 55 | PHOTOCOPY_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 56 | PHOTOCOPY_DATE | oradate | T | DATE | 一致 |
| 57 | PHOTOCOPY_NAME | varchar(24) | R | VARCHAR2(24) | 一致 |
| 58 | UNLOCK_USER_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 59 | UNLOCK_DATE_TIME | oradate | T | DATE | 一致 |
| 60 | LOCK_USER_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 61 | LOCK_DATE_TIME | oradate | T | DATE | 一致 |
| 62 | EMERGY_DEPT_CODE | varchar(24) | R | VARCHAR2(24) | 一致 |
| 63 | EMERGY_DEPT_NAME | varchar(45) | R | VARCHAR2(45) | 一致 |
| 64 | HIS_VISIT_ID | varchar(15) | R | VARCHAR2(15) | 一致 |
| 65 | LAST_PRINT_DATE_TIME | oradate | T | DATE | 一致 |
| 66 | DIAGNOSIS_CODE | varchar(45) | R | VARCHAR2(45) | 一致 |
| 67 | FILE_HISTORY_DB | **nvarchar2(100)** | **TO_CHAR(FILE_HISTORY_DB)** | VARCHAR2(100) | **R3**（见下） |

## 二、正文表（2 列）

| # | 列名 | 源类型 | Reader | ODS 正式=暂存类型 | 核对 |
|---:|---|---|---|---|---|
| 1 | MR_CONTENT | **bytea** | `jhemr.safe_convert_from(mr_content)` | **CLOB** | 一致（与生产 695/825 同款转换；LOB 只进受控暂存区） |
| 2 | FILE_UNIQUE_ID | varchar(72) | R | VARCHAR2(72) | 一致（同步键） |

## 三、DG 表（10 列）

| # | 列名 | 源类型 | Reader | ODS 正式=暂存类型 | 核对 |
|---:|---|---|---|---|---|
| 1 | FILE_UNIQUE_ID | varchar(72) | R | VARCHAR2(72) NN | 一致（联合键） |
| 2 | DG_CODE | varchar(18) | R | VARCHAR2(18) NN | 一致（联合键） |
| 3 | DG_PLAIN_CONTENT | varchar(6000) | R | **VARCHAR2(4000)** | **R2 截断风险**（见下） |
| 4 | CONTENT_DATE_TIME | oradate | T | DATE | 一致 |
| 5 | PATIENT_ID | varchar(24) | R | VARCHAR2(24) | 一致 |
| 6 | VISIT_ID | numeric | R | NUMBER | 一致 |
| 7 | FILE_VISIT_TYPE | numeric | R | NUMBER | 一致 |
| 8 | HOSPITAL_NO | varchar(75) | R | VARCHAR2(75) | 一致 |
| 9 | PATIENT_CUR_DEPT_CODE | varchar(24) | R | VARCHAR2(24) | 一致 |
| 10 | DG_PLAIN_CONTENT_BLOB | **bytea** | `jhemr.safe_convert_from(...)` | **CLOB** | 一致 |

## 四、标注差异与处置

| 编号 | 差异 | 处置 |
|---|---|---|
| R1 | `TOPIC_DOCTOR_NAME` 源 80B → ODS/暂存 24B | 与正式表同宽（暂存即报，超宽行进异常队列不发布）；历史运行无 ORA-12899，实际数据 ≤24B。B2 验收 V2 专项统计源端该列最大长度，留档 |
| R2 | `DG_PLAIN_CONTENT` 源 6000B → ODS/暂存 4000B | 同上；正式文本以 DG_PLAIN_CONTENT_BLOB(CLOB) 为准，4000B 列只承载短文。B2 验收 V2 统计源端超 4000B 行数 |
| R3 | `FILE_HISTORY_DB` 源 nvarchar2(100) | Reader 已带 TO_CHAR（与生产 675/696/812 一致），文本入 VARCHAR2(100) |
| — | 源 6 列 NOT NULL（patient_id/visit_id/file_no/hospital_no/file_visit_type/baby_no） | ODS 正式全可空 → 键完整性靠暂存核对（verify 非空键检查），不依赖库约束；发布 MERGE 不产生 NULL 键 |
| — | 暂存主键 (BATCH_ID, FILE_UNIQUE_ID[, DG_CODE]) | 多批并存；正式表无 BATCH_ID 列（不改动正式表结构） |
| — | 源 numeric(p) → ODS NUMBER | NUMBER 无精度上限，可承载 |

## 五、核对方式与复核命令

```bash
# ODS 列类型（两页，sjzc 回显上限 50 行）
sjzc_query.py live ods_8_216 --sql "SELECT column_id,column_name,data_type,data_length,char_length,nullable FROM all_tab_columns WHERE owner='JHEMR' AND table_name='JHMR_FILE_INDEX' AND column_id<=40 ORDER BY column_id"
# 源列类型
sjzc_query.py live jhemr_vastbase_10_10_8_177 --sql "SELECT ordinal_position,column_name,data_type,character_maximum_length,numeric_precision,is_nullable FROM information_schema.columns WHERE table_schema='jhemr' AND table_name='jhmr_file_index' AND ordinal_position<=35 ORDER BY 1"
# B2 验收 V2 的 R1/R2 宽度统计（源端）
sjzc_query.py live jhemr_vastbase_10_10_8_177 --sql "SELECT MAX(LENGTH(topic_doctor_name)) FROM jhemr.jhmr_file_index" 等
```

真实 Oracle 11g 的类型承载/LOB 绑定/隐式转换由 B2 验收单 V1–V7 在隔离演练与事务内试发布（ROLLBACK，零残留）中实测。
