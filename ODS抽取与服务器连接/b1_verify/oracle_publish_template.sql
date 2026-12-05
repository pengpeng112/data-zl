-- =====================================================================
-- 61 号 B1→B2：ODS 暂存区完整 DDL 与发布事务骨架（文本模板，未执行）
-- 目标库：ODS 10.10.8.216:1521/orcl（Oracle 11g），拟建 schema：JHEMR_STG
-- 类型依据：2026-12-04 21:0x 经 sjzc 只读回读两侧全部列（见 column_mapping_20261204.md）；
--           STG 列型与 ODS 正式表逐列一致（BATCH_ID 除外），发布 MERGE 无类型再转换。
-- 执行前提：B2 批准（§8 授权）；执行后跑 column_mapping 验收 V1。
-- =====================================================================

-- ---------- 批次台账（成功水位 = PUBLISHED 批次 MAX(WIN_HIGH)，与数据同事务推进） ----------
CREATE TABLE JHEMR_STG.STG_DOC_BATCH (
  RUN_ID           VARCHAR2(64)   NOT NULL,
  ATTEMPT          NUMBER(10)     DEFAULT 0 NOT NULL,
  WIN_LOW          DATE           NOT NULL,
  WIN_HIGH         DATE           NOT NULL,
  ORG_CODE         VARCHAR2(32)   NOT NULL,
  STATUS           VARCHAR2(20)   NOT NULL,  -- DISCOVERED/STAGED/VERIFIED/PUBLISHED/FAILED/STALE/COMMIT_UNKNOWN
  VERIFIED_ATTEMPT NUMBER(10),               -- 仅当前尝试校验通过才可发布（与 doc_pipeline.VERIFIED 门一致）
  KEY_LIST_JSON    CLOB,                     -- open 时刻冻结的文书键清单（§4.1.2）
  COUNTS_JSON      CLOB,
  ERROR_MSG        VARCHAR2(2000),
  CREATED_AT       DATE           NOT NULL,
  PUBLISHED_AT     DATE,
  CONSTRAINT PK_STG_DOC_BATCH PRIMARY KEY (RUN_ID)
);

-- ---------- 索引暂存：67 列与 ODS JHMR_FILE_INDEX 同型同序 + BATCH_ID ----------
CREATE TABLE JHEMR_STG.STG_DOC_INDEX (
  BATCH_ID                   VARCHAR2(64) NOT NULL,
  PATIENT_ID                 VARCHAR2(24),
  VISIT_ID                   NUMBER,
  FILE_NO                    NUMBER,
  FILE_NAME                  VARCHAR2(24),
  TOPIC                      VARCHAR2(120),
  CREATOR_NAME               VARCHAR2(80),
  CREATOR_ID                 VARCHAR2(24),
  CREATE_DATE_TIME           DATE,
  LAST_MODIFY_DATE_TIME      DATE,
  MR_CLASS                   VARCHAR2(18),
  PRINT_FLAG                 NUMBER,
  MR_CODE                    VARCHAR2(75),
  FILE_FLAG                  VARCHAR2(1),
  HOUSEMAN                   VARCHAR2(24),
  ON_DUTY_FLAG               NUMBER,
  CAPTION_DATE_TIME          DATE,
  FILE_EDIT_APPLY_PRIORITY   NUMBER,
  FILE_EDIT_APPLY_TIME_LIMIT DATE,
  DEPT_CODE                  VARCHAR2(24),
  TOPIC_DOCTOR_NAME          VARCHAR2(24),  -- 与正式表同宽 24B；源列 80B，超宽行暂存即报（见映射表 R1）
  TOPIC_DOCTOR_ID            VARCHAR2(24),
  TOPIC_TITLE_NAME           VARCHAR2(18),
  TOPIC_TITLE_ID             VARCHAR2(24),
  PHOTOCOPY                  NUMBER,
  EDIT_DISABLE               NUMBER,
  SHCZZT_FLAG                VARCHAR2(100),
  HOSPITAL_NO                VARCHAR2(75),
  FILE_VISIT_TYPE            NUMBER,
  FILE_UNIQUE_ID             VARCHAR2(72),
  FILE_V5_FLAG               NUMBER,
  FILE_COMMENT               VARCHAR2(300),
  BABY_NO                    NUMBER,
  HOUSEMAN_ID                VARCHAR2(24),
  PATIENT_CUR_DEPT_CODE      VARCHAR2(24),
  LAST_MODIFY_USER_ID        VARCHAR2(24),
  LAST_MODIFY_USER_NAME      VARCHAR2(60),
  FIRST_MR_SIGN_DATE_TIME    DATE,
  MODIFIY_TOPIC              NUMBER,
  MODIFIY_TOPIC_DOCTOR       NUMBER,
  MODIFIY_TOPIC_TITLE        NUMBER,
  DEFAULT_DATE_TYPE          NUMBER,
  DEFAULT_TOPIC_VISIBLE      NUMBER,
  TOPIC_UNDERLINE_TYPE       NUMBER,
  PRINT_NEED_FINISH          NUMBER,
  SING_NEED_DIAG             NUMBER,
  CALL_BACK_FLAG             NUMBER,
  MONITOR_CODE               VARCHAR2(17),
  NEW_PAGE_FLAG              NUMBER,
  NEED_CHANGE_TOPIC_FLAG     NUMBER,
  NEED_PARENT_SIGN_FLAG      NUMBER,
  LAST_MODIFY_GUID           VARCHAR2(54),
  DELETE_FLAG                NUMBER,
  SHARE_FILE                 NUMBER,
  IS_LOCKED                  NUMBER,
  PHOTOCOPY_ID               VARCHAR2(24),
  PHOTOCOPY_DATE             DATE,
  PHOTOCOPY_NAME             VARCHAR2(24),
  UNLOCK_USER_ID             VARCHAR2(24),
  UNLOCK_DATE_TIME           DATE,
  LOCK_USER_ID               VARCHAR2(24),
  LOCK_DATE_TIME             DATE,
  EMERGY_DEPT_CODE           VARCHAR2(24),
  EMERGY_DEPT_NAME           VARCHAR2(45),
  HIS_VISIT_ID               VARCHAR2(15),
  LAST_PRINT_DATE_TIME       DATE,
  DIAGNOSIS_CODE             VARCHAR2(45),
  FILE_HISTORY_DB            VARCHAR2(100), -- 源 nvarchar2(100)，Reader TO_CHAR 后文本（映射表 R3）
  CONSTRAINT PK_STG_DOC_INDEX PRIMARY KEY (BATCH_ID, FILE_UNIQUE_ID)
);
CREATE INDEX IX_STG_DOC_INDEX_BATCH ON JHEMR_STG.STG_DOC_INDEX (BATCH_ID);

-- ---------- 正文暂存：MR_CONTENT 为 LOB，仅受控暂存区持有（§4.1.3） ----------
CREATE TABLE JHEMR_STG.STG_DOC_TEXT (
  BATCH_ID       VARCHAR2(64) NOT NULL,
  FILE_UNIQUE_ID VARCHAR2(72) NOT NULL,
  MR_CONTENT     CLOB,                    -- 源 bytea，Reader 经 jhemr.safe_convert_from 转文本
  CONSTRAINT PK_STG_DOC_TEXT PRIMARY KEY (BATCH_ID, FILE_UNIQUE_ID)
);
CREATE INDEX IX_STG_DOC_TEXT_BATCH ON JHEMR_STG.STG_DOC_TEXT (BATCH_ID);

-- ---------- DG 暂存：10 列 + BATCH_ID，主键 (BATCH_ID, FILE_UNIQUE_ID, DG_CODE) ----------
CREATE TABLE JHEMR_STG.STG_DOC_DG (
  BATCH_ID              VARCHAR2(64) NOT NULL,
  FILE_UNIQUE_ID        VARCHAR2(72) NOT NULL,
  DG_CODE               VARCHAR2(18) NOT NULL,
  DG_PLAIN_CONTENT      VARCHAR2(4000),  -- 与正式表同宽 4000B；源列 6000B，超宽行暂存即报（映射表 R2）
  CONTENT_DATE_TIME     DATE,
  PATIENT_ID            VARCHAR2(24),
  VISIT_ID              NUMBER,
  FILE_VISIT_TYPE       NUMBER,
  HOSPITAL_NO           VARCHAR2(75),
  PATIENT_CUR_DEPT_CODE VARCHAR2(24),
  DG_PLAIN_CONTENT_BLOB CLOB,            -- 源 bytea，Reader 经 jhemr.safe_convert_from 转文本
  CONSTRAINT PK_STG_DOC_DG PRIMARY KEY (BATCH_ID, FILE_UNIQUE_ID, DG_CODE)
);
CREATE INDEX IX_STG_DOC_DG_BATCH ON JHEMR_STG.STG_DOC_DG (BATCH_ID);

-- =====================================================================
-- 发布事务骨架（对应 doc_pipeline.publish_batch；三表 + 水位同一事务，失败整体回滚）
-- B2 阶段仅允许"事务内试发布后 ROLLBACK"（验收 V7）；正式 COMMIT 从 B3 开始。
-- =====================================================================
-- DECLARE
--   v_run_id VARCHAR2(64) := :run_id;
--   v_att    NUMBER       := :attempt;
--   v_bad    NUMBER;
-- BEGIN
--   -- 0) 发布门：批次必须 VERIFIED 且 attempt = VERIFIED_ATTEMPT（doc_pipeline 同语义）
--   SELECT COUNT(*) INTO v_bad FROM JHEMR_STG.STG_DOC_BATCH
--    WHERE RUN_ID = v_run_id AND STATUS = 'VERIFIED' AND ATTEMPT = v_att AND VERIFIED_ATTEMPT = v_att;
--   IF v_bad = 0 THEN RAISE_APPLICATION_ERROR(-20001, 'publish gate: not a verified current attempt'); END IF;
--
--   -- 1) 逐键核对（键集合一致、非空键、行数；漂移检测=按 ID 回读源端当前版本比对，见控制入口）
--   --    （控制入口完成并已把 STATUS 置 VERIFIED；此处复核暂存自洽）
--   SELECT COUNT(*) INTO v_bad FROM JHEMR_STG.STG_DOC_INDEX
--    WHERE BATCH_ID = v_run_id AND FILE_UNIQUE_ID IS NULL;
--   IF v_bad > 0 THEN RAISE_APPLICATION_ERROR(-20002, 'null key in staging'); END IF;
--
--   -- 2) 索引按键 MERGE（67 列，示例省略中段列，部署包展开为全列）
--   MERGE INTO JHEMR.JHMR_FILE_INDEX t
--   USING (SELECT * FROM JHEMR_STG.STG_DOC_INDEX WHERE BATCH_ID = v_run_id) s
--   ON (t.FILE_UNIQUE_ID = s.FILE_UNIQUE_ID)
--   WHEN MATCHED THEN UPDATE SET t.PATIENT_ID = s.PATIENT_ID, t.VISIT_ID = s.VISIT_ID,
--        t.LAST_MODIFY_DATE_TIME = s.LAST_MODIFY_DATE_TIME, t.DELETE_FLAG = s.DELETE_FLAG /* …全部 67 列 */
--   WHEN NOT MATCHED THEN INSERT (/* BATCH_ID 外 67 列 */) VALUES (/* 67 值 */);
--
--   -- 3) 正文按键 MERGE（CLOB）
--   MERGE INTO JHEMR.JHMR_FILE_CONTENT_TEXT t
--   USING (SELECT * FROM JHEMR_STG.STG_DOC_TEXT WHERE BATCH_ID = v_run_id) s
--   ON (t.FILE_UNIQUE_ID = s.FILE_UNIQUE_ID)
--   WHEN MATCHED THEN UPDATE SET t.MR_CONTENT = s.MR_CONTENT
--   WHEN NOT MATCHED THEN INSERT (FILE_UNIQUE_ID, MR_CONTENT) VALUES (s.FILE_UNIQUE_ID, s.MR_CONTENT);
--   -- 源端无正文的键按已批准业务规则处理（默认保留；remove 模式另附 DELETE 语句）
--
--   -- 4) DG：受影响文书（冻结清单）完整子键集合合并——先收回集合外旧子键（含减到零的文书），再 MERGE
--   DELETE FROM JHEMR.JHMR_FILE_CONTENT_DG d
--    WHERE d.FILE_UNIQUE_ID IN (SELECT FILE_UNIQUE_ID FROM JHEMR_STG.STG_DOC_INDEX WHERE BATCH_ID = v_run_id)
--      AND NOT EXISTS (SELECT 1 FROM JHEMR_STG.STG_DOC_DG s
--                       WHERE s.BATCH_ID = v_run_id AND s.FILE_UNIQUE_ID = d.FILE_UNIQUE_ID
--                         AND s.DG_CODE = d.DG_CODE);
--   MERGE INTO JHEMR.JHMR_FILE_CONTENT_DG t
--   USING (SELECT * FROM JHEMR_STG.STG_DOC_DG WHERE BATCH_ID = v_run_id) s
--   ON (t.FILE_UNIQUE_ID = s.FILE_UNIQUE_ID AND t.DG_CODE = s.DG_CODE)
--   WHEN MATCHED THEN UPDATE SET t.DG_PLAIN_CONTENT = s.DG_PLAIN_CONTENT,
--        t.CONTENT_DATE_TIME = s.CONTENT_DATE_TIME, t.DG_PLAIN_CONTENT_BLOB = s.DG_PLAIN_CONTENT_BLOB
--   WHEN NOT MATCHED THEN INSERT (/* 10 列 */) VALUES (/* 10 值 */);
--
--   -- 5) 水位与数据同一事务推进
--   UPDATE JHEMR_STG.STG_DOC_BATCH SET STATUS = 'PUBLISHED', PUBLISHED_AT = SYSDATE
--    WHERE RUN_ID = v_run_id;
--   COMMIT;            -- B2 演练模式：此处改为 ROLLBACK（验收 V7），正式提交从 B3 开始
-- EXCEPTION
--   WHEN OTHERS THEN
--     ROLLBACK;        -- 三表与水位一并回滚；控制入口置 FAILED 并按同批键清单重试（新尝试号）
--     RAISE;
-- END;
-- 说明：Oracle 11g 的 DELETE..NOT EXISTS + MERGE 与上述写法兼容（无 12c 特性）；
--       事务内试发布（ROLLBACK）可真实验证列映射、CLOB 绑定、约束与回滚，且零残留。
