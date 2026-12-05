# -*- coding: utf-8 -*-
"""213 F08 非空样本种子（隔离库专用）。

目标：为 42 页视觉验收提供代表性非空数据。只连 APP_TEST_DB_URL 指向的
data_asset_test 隔离库；全部为合成数据——不含患者姓名/身份证/电话/地址，
不含任何真实凭据。每类至少：1 条正常、1 条长中文名/长编码、1 条异常/禁用。
幂等：以固定 code 为键，存在即跳过（不重复插入）。
"""
import os
import sys
import hashlib

import psycopg

LONG_CN = "检验报告结构化质量核查与跨系统语义对齐专项治理样本（长名称压测213验收）"
LONG_CODE = "QA213_LONG_CODE_CHECK_Across_Systems_With_Very_Long_Identifier_20261026"


def conn() -> psycopg.Connection:
    url = os.environ["APP_TEST_DB_URL"].replace("postgresql+psycopg://", "postgresql://")
    if "data_asset_test" not in url:
        raise SystemExit(f"refuse non-test db: {url}")
    return psycopg.connect(url)


def exists(cur, table: str, where: str, params: tuple) -> bool:
    cur.execute(f"select 1 from asset.{table} where {where} limit 1", params)
    return cur.fetchone() is not None


def upsert(cur, table: str, key_where: str, key_params: tuple, cols: dict, logs: list):
    if exists(cur, table, key_where, key_params):
        logs.append(f"skip {table}:{key_params[0]}")
        return
    names = ", ".join(cols)
    ph = ", ".join(["%s"] * len(cols))
    cur.execute(
        f"insert into asset.{table} ({names}) values ({ph})",
        list(cols.values()),
    )
    logs.append(f"seed {table}:{list(cols.values())[0]}")


def block(c, logs, name, fn):
    """每个数据块独立保存点：失败回滚该块并记录，不阻塞其他块。"""
    try:
        with c.transaction():
            fn(c.cursor(), logs)
    except Exception as exc:  # noqa: BLE001
        logs.append(f"BLOCK-FAIL {name}: {exc}")


def main() -> int:
    c = conn()
    logs = []
    try:
        cur = c.cursor()

        def base_assets(cur, logs):
            upsert(cur, "asset_systems", "system_code=%s", ("HIS",), dict(
                system_code="HIS", system_name_cn="HIS 院端业务系统", system_type="HIS",
                status="active"), logs)
            upsert(cur, "asset_systems", "system_code=%s", ("DATA_CENTER",), dict(
                system_code="DATA_CENTER", system_name_cn="数据中心 ODS", system_type="ODS",
                status="active"), logs)
            upsert(cur, "asset_systems", "system_code=%s", ("LEGACY_X",), dict(
                system_code="LEGACY_X", system_name_cn=LONG_CN, system_type="OTHER",
                status="disabled"), logs)
            upsert(cur, "asset_data_sources", "source_code=%s", ("his_source_10_10_10_15",), dict(
                system_code="HIS", source_code="his_source_10_10_10_15",
                source_name_cn="HIS 源库（只读）", db_type="oracle", target_host="10.10.10.15",
                port=1521, service_name="his", enabled=True, write_policy="readonly"), logs)
            upsert(cur, "asset_data_sources", "source_code=%s", ("ods_8_216",), dict(
                system_code="DATA_CENTER", source_code="ods_8_216", source_name_cn="ODS 数据仓库",
                db_type="oracle", target_host="10.10.8.216", port=1521, service_name="orcl",
                enabled=True, write_policy="readonly"), logs)
            upsert(cur, "asset_data_sources", "source_code=%s", ("legacy_disabled_src",), dict(
                system_code="LEGACY_X", source_code="legacy_disabled_src",
                source_name_cn="已停用旧检验接口（" + LONG_CN + "）", db_type="oracle",
                target_host="127.0.0.1", port=1521, service_name="orcl",
                enabled=False, write_policy="readonly"), logs)
            for schema, table, src, sysc, domain in [
                ("HIS", "PAT_VISIT", "his_source_10_10_10_15", "HIS", "病案"),
                ("HIS", "PAT_MASTER_INDEX", "his_source_10_10_10_15", "HIS", "病案"),
                ("HIS", "LAB_RESULT", "his_source_10_10_10_15", "HIS", "检验"),
                ("ODS", "V_EMR_MASTER", "ods_8_216", "DATA_CENTER", "病案"),
                ("ODS", LONG_CODE[:60], "ods_8_216", "DATA_CENTER", "检验"),
            ]:
                upsert(cur, "asset_tables", "schema_name=%s and table_name=%s", (schema, table), dict(
                    schema_name=schema, table_name=table, namespace_name=None,
                    source_code=src, system_code=sysc, column_count=12, domain=domain), logs)
            for schema, table, ordinal, col in [
                ("HIS", "PAT_VISIT", 1, "PATIENT_ID"), ("HIS", "PAT_VISIT", 2, "VISIT_ID"),
                ("HIS", "PAT_VISIT", 3, "DISCHARGE_DISPOSITION"),
                ("HIS", "PAT_MASTER_INDEX", 1, "PATIENT_ID"),
                ("HIS", "LAB_RESULT", 1, "TEST_NO"), ("HIS", "LAB_RESULT", 2, "PATIENT_ID"),
            ]:
                upsert(cur, "asset_columns",
                       "schema_name=%s and table_name=%s and column_name=%s",
                       (schema, table, col), dict(
                           system_code="HIS", source_code="his_source_10_10_10_15",
                           namespace_name=None, schema_name=schema, table_name=table,
                           column_id=ordinal, column_name=col, data_type="VARCHAR2",
                           nullable="N", review_status="test_seed"), logs)
            if not exists(cur, "asset_relations",
                          "from_table=%s and to_table=%s",
                          ("HIS.PAT_VISIT", "HIS.LAB_RESULT")):
                cur.execute(
                    "insert into asset.asset_relations (domain,from_table,from_columns,to_table,"
                    "to_columns,confidence,validation_status,note) values "
                    "('病案','HIS.PAT_VISIT','PATIENT_ID','HIS.LAB_RESULT','PATIENT_ID','B',"
                    "'verified','213验收合成样本')")
                logs.append("seed asset_relations")
            upsert(cur, "asset_lineage_edges", "edge_key=%s", ("e213_1",), dict(
                edge_key="e213_1", from_object_key="HIS.PAT_VISIT", to_object_key="ODS.V_EMR_MASTER",
                from_object_type="table", to_object_type="view", edge_type="etl",
                status="active"), logs)

        def metadata_changes(cur, logs):
            cur.execute("select count(*) from asset.asset_metadata_snapshots")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_metadata_snapshots (label,scope,table_count,"
                    "column_count,relation_count) values ('213验收快照','HIS',3,6,1) returning id")
                snap_id = cur.fetchone()[0]
            else:
                cur.execute("select id from asset.asset_metadata_snapshots limit 1")
                snap_id = cur.fetchone()[0]
            upsert(cur, "asset_metadata_change_events",
                   "system_code=%s and table_name=%s and change_type=%s",
                   ("HIS", "PAT_VISIT", "column_added"), dict(
                       snapshot_id_to=snap_id, system_code="HIS",
                       source_code="his_source_10_10_10_15",
                       table_name="PAT_VISIT", change_type="column_added",
                       after_value='"OUTPATIENT_NUM"'), logs)

        def query_metrics(cur, logs):
            cur.execute("select count(*) from asset.asset_query_definitions")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_query_definitions (query_code,title,purpose,status) values "
                    "('q213_inpatient_cnt','住院人次日统计','reporting','active'),"
                    "('" + LONG_CODE[:80] + "','检验结果跨年覆盖率统计——" + LONG_CN + "','analysis','active'),"
                    "('q213_broken','异常样本：列缺失查询','reporting','retired')")
                cur.execute("select id, query_code from asset.asset_query_definitions")
                qmap = {r[1]: r[0] for r in cur.fetchall()}
                for code, ver, status in [
                        ("q213_inpatient_cnt", 1, "active"),
                        ("q213_inpatient_cnt", 2, "active"),
                        (LONG_CODE[:80], 1, "draft"),
                        ("q213_broken", 1, "retired")]:
                    if code in qmap:
                        cur.execute(
                            "insert into asset.asset_query_versions (query_id,query_code,version,"
                            "sql_text,sql_sha256,status) values (%s,%s,%s,%s,%s,%s)",
                            (qmap[code], code, ver, "select 1 as sample_col",
                             hashlib.sha256((code + str(ver)).encode()).hexdigest(), status))
                cur.execute(
                    "select id from asset.asset_query_versions "
                    "where query_code='q213_inpatient_cnt' and version=2")
                qv = cur.fetchone()
                if qv:
                    cur.execute(
                        "insert into asset.asset_query_runs (query_version_id,query_code,version,"
                        "status,row_count,correlation_id,data_as_of) values "
                        "(%s,'q213_inpatient_cnt',2,'success',128,'corr213a','2026-10-25'),"
                        "(%s,'q213_inpatient_cnt',2,'failed',0,'corr213b','2026-10-24')",
                        (qv[0], qv[0]))
                logs.append("seed asset_query_*")
            cur.execute("select count(*) from asset.asset_metric_definitions")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_metric_definitions (metric_code,title,unit,status) values "
                    "('m213_bed_usage','床位使用率','%','active'),"
                    "('m213_" + LONG_CODE[:60] + "','跨系统检验报告完整率（" + LONG_CN + "）','%','active'),"
                    "('m213_disabled','停用指标样例','%','disabled')")
                cur.execute("select id, metric_code from asset.asset_metric_definitions")
                mmap = {r[1]: r[0] for r in cur.fetchall()}
                for code, ver, status in [
                        ("m213_bed_usage", 1, "active"),
                        ("m213_" + LONG_CODE[:60], 1, "draft"),
                        ("m213_disabled", 1, "retired")]:
                    if code in mmap:
                        cur.execute(
                            "insert into asset.asset_metric_versions (metric_id,metric_code,version,"
                            "status,query_code) values (%s,%s,%s,%s,'q213_inpatient_cnt')",
                            (mmap[code], code, ver, status))
                logs.append("seed asset_metric_*")
            upsert(cur, "asset_data_products", "product_code=%s", ("dp213_report",), dict(
                product_code="dp213_report", title="病案首页质量月报", product_type="report",
                enabled=True), logs)
            upsert(cur, "asset_data_products", "product_code=%s", ("dp213_" + LONG_CODE[:50],), dict(
                product_code="dp213_" + LONG_CODE[:50], title="长名称产品：" + LONG_CN,
                product_type="dataset", enabled=True), logs)
            upsert(cur, "asset_data_products", "product_code=%s", ("dp213_off",), dict(
                product_code="dp213_off", title="已下线产品样例", product_type="report",
                enabled=False), logs)
            upsert(cur, "asset_query_schedules", "query_code=%s", ("q213_inpatient_cnt",), dict(
                query_code="q213_inpatient_cnt", schedule_cron="0 2 * * *", enabled=True), logs)
            upsert(cur, "asset_query_schedules", "query_code=%s", (LONG_CODE[:80],), dict(
                query_code=LONG_CODE[:80], schedule_cron="30 3 * * 1", enabled=False), logs)
            cur.execute("select count(*) from asset.asset_scheduler_jobs")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_scheduler_jobs (job_type,status,source_code,"
                    "schedule_cron,total_processed,error_message) values "
                    "('query_schedule','success','ods_8_216','0 2 * * *',42,null),"
                    "('identity_nightly','failed','his_source_10_10_10_15','0 1 * * *',0,"
                    "'ORA-01017 连接被拒绝（合成异常样本）')")
                logs.append("seed asset_scheduler_jobs")

        def quality(cur, logs):
            cur.execute("select count(*) from asset.asset_quality_controls")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_quality_controls (control_code,title,lifecycle_status,"
                    "version) values "
                    "('qc213_notnull','出院主表必填项核查','active',1),"
                    "('qc213_" + LONG_CODE[:50] + "','编码字典一致性核查（" + LONG_CN + "）','active',1),"
                    "('qc213_off','已停用控制样例','deprecated',1) returning id")
                qc_id = cur.fetchone()[0]
                cur.execute(
                    "insert into asset.asset_quality_observations (control_id,control_version,run_key,"
                    "scope_key,result_status,source_kind) values "
                    "(%s,1,'rk213a','HIS.PAT_VISIT','pass','quality_run'),"
                    "(%s,1,'rk213b','HIS.LAB_RESULT','fail','manual')", (qc_id, qc_id))
                cur.execute(
                    "insert into asset.asset_quality_runs (run_code,control_id,status,result_summary) "
                    "values ('qr213a',%s,'succeeded','{\"rules\":5,\"findings\":0}'),"
                    "('qr213b',%s,'failed','{\"rules\":5,\"findings\":3}')", (qc_id, qc_id))
                logs.append("seed asset_quality_controls/observations/runs")
            cur.execute("select count(*) from asset.asset_quality_issues")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_quality_issues (issue_code,title,severity,status) values "
                    "('qi213_001','出院时间晚于入院时间','high','new'),"
                    "('qi213_002','长标题问题：" + LONG_CN + "','medium','new'),"
                    "('qi213_003','已关闭问题样例（重复上报）','low','resolved')")
                logs.append("seed asset_quality_issues")
            cur.execute("select count(*) from asset.asset_probe_findings")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_probe_runs (run_id,status) values ('pr213a','completed')")
                cur.execute(
                    "insert into asset.asset_probe_findings (probe_type,system_pair,object_desc,"
                    "object_key_digest,metric_name,severity) values "
                    "('cross_source','HIS|ODS','PAT_VISIT 出院方式值域不一致','digest213a','disposition_map','high'),"
                    "('cross_source','HIS|ODS','长描述：" + LONG_CN + "','digest213b','column_null_rate','low'),"
                    "('single','HIS','LAB_RESULT 无主键约束（已忽略）','digest213c','pk_missing','info')")
                logs.append("seed asset_probe_findings")
            upsert(cur, "asset_quality_rules", "rule_code=%s", ("qr213_rule",), dict(
                rule_code="qr213_rule", rule_name="必填项规则", enabled=True), logs)
            cur.execute("select count(*) from asset.asset_ai_quality_jobs")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_ai_quality_jobs (job_key,task_type,prompt_version,"
                    "schema_version,input_digest,request_id,status) values "
                    "('aiq213a','column_semantics','v1','v1','dig213a','req213a','completed'),"
                    "('aiq213b','table_summary','v1','v1','dig213b','req213b','failed')")
                logs.append("seed asset_ai_quality_jobs")

        def datasets(cur, logs):
            cur.execute("select count(*) from asset.asset_ds_datasets")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_ds_datasets (dataset_code,title,purpose_code) values "
                    "('ds213_core','核心病案数据集','research'),"
                    "('ds213_" + LONG_CODE[:60] + "','长名称检验数据集：" + LONG_CN + "','quality'),"
                    "('ds213_old','停用数据集样例','research') returning id")
                ds_id = cur.fetchone()[0]
                cur.execute(
                    "insert into asset.asset_ds_dataset_versions (dataset_id,version,status)"
                    " values (%s,1,'published'),(%s,2,'draft')",
                    (ds_id, ds_id))
                logs.append("seed asset_ds_datasets/versions")
            cur.execute("select count(*) from asset.asset_ds_classifications")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_ds_classifications (object_type,object_ref,"
                    "protection_level,labels,status,classified_by) values "
                    "('dataset_version','ds213_core|1','P3','[]','classified','seed213'),"
                    "('dataset_version','ds213_" + LONG_CODE[:60] + "|1','P2',"
                    "'[\"personal\"]','classified','seed213'),"
                    "('dataset_version','ds213_old|1','P4','[]','pending','seed213')")
                logs.append("seed asset_ds_classifications")
            cur.execute("select count(*) from asset.asset_ds_grants")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_ds_grants (principal,purpose_code,resource_type,"
                    "resource_ref,operations,legal_basis_ref,status) values "
                    "('dept_medical_record_office','quality','dataset_version','ds213_core|1',"
                    "'[\"read\"]','科研伦理审批2026-08号','active'),"
                    "('dept_information_" + LONG_CODE[:40] + "','research','dataset_version',"
                    "'ds213_" + LONG_CODE[:60] + "|1','[\"read\",\"export\"]','" + LONG_CN + "','active'),"
                    "('dept_finance','billing','dataset_version','ds213_old|1','[\"read\"]',"
                    "'过期授权（合成）','revoked')")
                cur.execute(
                    "select id from asset.asset_ds_grants where principal='dept_medical_record_office'")
                grant_id = cur.fetchone()[0]
                cur.execute(
                    "select id from asset.asset_ds_dataset_versions "
                    "where version=1 limit 1")
                dsv = cur.fetchone()
                if dsv:
                    cur.execute(
                        "insert into asset.asset_ds_exports (export_code,grant_id,"
                        "dataset_version_id,field_whitelist,status) values "
                        "('exp213a',%s,%s,'[\"PATIENT_ID_HASH\",\"VISIT_ID\"]','generated')",
                        (grant_id, dsv[0]))
                logs.append("seed asset_ds_grants/exports")

        def dicts_domains(cur, logs):
            upsert(cur, "asset_dict_standard_items", "category_code=%s and standard_code=%s",
                   ("gender", "1"), dict(category_code="gender", standard_code="1",
                                          standard_name_cn="男"), logs)
            upsert(cur, "asset_dict_standard_items", "category_code=%s and standard_code=%s",
                   ("gender", "2"), dict(category_code="gender", standard_code="2",
                                          standard_name_cn="女"), logs)
            upsert(cur, "asset_dict_medical_code_sets", "category_code=%s and code_set_code=%s",
                   ("diagnosis", "ICD10"), dict(
                       category_code="diagnosis", code_set_code="ICD10",
                       code_set_type="diagnosis", code_set_name_cn="ICD-10 疾病编码"), logs)
            upsert(cur, "asset_dict_medical_code_items",
                   "category_code=%s and code_set_code=%s and item_code=%s",
                   ("diagnosis", "ICD10", "A00.000"), dict(
                       category_code="diagnosis", code_set_code="ICD10", item_code="A00.000",
                       item_name_cn="霍乱"), logs)
            upsert(cur, "asset_dict_item_mappings",
                   "category_code=%s and system_code=%s and system_item_code=%s",
                   ("gender", "HIS", "1"), dict(
                       category_code="gender", system_code="HIS", system_item_code="1",
                       standard_code="1", review_status="confirmed"), logs)
            upsert(cur, "asset_column_value_domains",
                   "system_code=%s and table_name=%s and column_name=%s and code=%s",
                   ("HIS", "PAT_VISIT", "DISCHARGE_DISPOSITION", "4"), dict(
                       system_code="HIS", source_code="his_source_10_10_10_15", schema_name="HIS",
                       table_name="PAT_VISIT", column_name="DISCHARGE_DISPOSITION", code="4",
                       meaning="非医嘱离院", status="confirmed"), logs)
            upsert(cur, "asset_column_value_domains",
                   "system_code=%s and table_name=%s and column_name=%s and code=%s",
                   ("HIS", "PAT_VISIT", "DISCHARGE_DISPOSITION", "5"), dict(
                       system_code="HIS", source_code="his_source_10_10_10_15", schema_name="HIS",
                       table_name="PAT_VISIT", column_name="DISCHARGE_DISPOSITION", code="5",
                       meaning="死亡", status="confirmed"), logs)

        def identity(cur, logs):
            cur.execute("select count(*) from asset.asset_identity_persons")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_identity_persons (person_code,person_name_cn,"
                    "employment_status) values "
                    "('p213001','王医生（合成）','active'),"
                    "('p213002','长姓名样例：欧阳测试数据治理专员长姓名压测','active'),"
                    "('p213003','停用人员样例（合成）','disabled')")
                logs.append("seed asset_identity_persons")
            upsert(cur, "asset_identity_departments", "dept_code=%s", ("D21301",), dict(
                dept_code="D21301", dept_name_cn="病案统计科（合成）"), logs)
            upsert(cur, "asset_identity_departments", "dept_code=%s", ("D21302",), dict(
                dept_code="D21302", dept_name_cn="长科室名：" + LONG_CN), logs)
            upsert(cur, "asset_identity_departments", "dept_code=%s", ("D21303",), dict(
                dept_code="D21303", dept_name_cn="已撤并科室样例（合成）"), logs)
            cur.execute("select count(*) from asset.asset_identity_accounts")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_identity_accounts (system_code,account_id,account_status) "
                    "values ('HIS','his_op_213','active'),"
                    "('HIS','his_op_" + LONG_CODE[:40] + "','active'),"
                    "('HIS','his_disabled_213','disabled')")
                logs.append("seed asset_identity_accounts")
            cur.execute("select count(*) from asset.asset_identity_sync_diffs")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_identity_sync_diffs (diff_type,source_system,"
                    "entity_type,entity_code,status) values "
                    "('missing_in_source','HIS','person','p213001','open'),"
                    "('attribute_mismatch','HRP','department','D21302','open'),"
                    "('resolved_sample','HIS','person','p213003','resolved')")
                logs.append("seed asset_identity_sync_diffs")
            cur.execute("select count(*) from asset.asset_identity_sync_batches")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_identity_sync_batches (batch_id,batch_type,status) "
                    "values ('b213a','full','success'),('b213b','incremental','failed')")
                logs.append("seed asset_identity_sync_batches")
            cur.execute(
                "select count(*) from asset.asset_user_roles where user_identifier='p213001'")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_user_roles (user_identifier,role_code,status) values "
                    "('p213001','viewer','active')")
                logs.append("seed asset_user_roles")

        def reviews_recipes(cur, logs):
            cur.execute("select count(*) from asset.asset_relation_reviews")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_relation_reviews (from_table,to_table,from_columns,"
                    "to_columns,confidence,validation_status,review_status,relation_desc_cn) values "
                    "('HIS.PAT_VISIT','HIS.LAB_RESULT','PATIENT_ID','PATIENT_ID','B','verified','pending','病案与检验关联（合成）'),"
                    "('HIS.PAT_VISIT','HIS.PAT_MASTER_INDEX','PATIENT_ID','PATIENT_ID','B','verified','pending','病案主索引关联（合成）'),"
                    "('HIS.LAB_RESULT','ODS.V_EMR_MASTER','TEST_NO','TEST_NO','C','rejected','rejected','低置信关联驳回样例')")
                logs.append("seed asset_relation_reviews")
            cur.execute("select count(*) from asset.asset_relation_recipes")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_relation_recipes (recipe_id,recipe_name,domain,"
                    "business_domain,description,content_hash,status,version) values "
                    "('r213a','病案主从关联配方','病案','病案','PATIENT_ID+VISIT_ID 关联处方与病案','hash213a','active',1),"
                    "('r213b','长名称配方：" + LONG_CN + "','检验','检验','检验与医嘱关联','hash213b','draft',1)")
                logs.append("seed asset_relation_recipes")

        def notify_ops(cur, logs):
            cur.execute("select count(*) from asset.asset_quality_notifications")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_quality_notifications (recipient,notify_type,"
                    "idempotency_key,payload,read_at) values "
                    "('p213001','issue_open','nk213a','{\"title\":\"质量告警：qi213_001\",\"content\":\"出院时间逻辑问题待处理\"}',null),"
                    "('p213001','issue_closed','nk213b','{\"title\":\"问题已关闭：qi213_003\",\"content\":\"重复上报已合并\"}',now())")
                logs.append("seed asset_quality_notifications")
            cur.execute("select count(*) from asset.asset_govern_audit_logs")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_govern_audit_logs (module,entity_type,entity_ref,"
                    "action,operator) values "
                    "('quality','issue','qi213_001','create','seed213'),"
                    "('dataset','version','ds213_core|1','publish','seed213'),"
                    "('relation','review','HIS.PAT_VISIT->HIS.LAB_RESULT','reject','seed213')")
                logs.append("seed asset_govern_audit_logs")
            upsert(cur, "asset_ops_tool_templates", "tool_code=%s", ("ot213",), dict(
                tool_code="ot213", tool_name_cn="表结构核对工具（合成）", system_code="HIS",
                tool_type="readonly_query", input_schema='{"k":"v"}', execution_mode="manual"), logs)
            cur.execute("select count(*) from asset.asset_ops_tool_runs")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    "insert into asset.asset_ops_tool_runs (tool_code,approval_status) values "
                    "('ot213','completed'),('ot213','rejected')")
                logs.append("seed asset_ops_tool_runs")

        for name, fn in [
            ("base_assets", base_assets),
            ("metadata_changes", metadata_changes),
            ("query_metrics", query_metrics),
            ("quality", quality),
            ("datasets", datasets),
            ("dicts_domains", dicts_domains),
            ("identity", identity),
            ("reviews_recipes", reviews_recipes),
            ("notify_ops", notify_ops),
        ]:
            block(c, logs, name, fn)

        c.commit()
        fails = [l for l in logs if l.startswith("BLOCK-FAIL")]
        print("SEED DONE, blocks_failed=%d" % len(fails))
        for line in fails:
            print(line)
        ok = [l for l in logs if l.startswith(("seed", "skip"))]
        print("ops=%d" % len(ok))
        return 1 if fails else 0
    finally:
        c.close()


if __name__ == "__main__":
    sys.exit(main())
