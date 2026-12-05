-- 213 v1.1 §6 种子补齐：配方列值 + readiness 双行样例（隔离库 data_asset_test 专用）
-- 幂等：仅补空值/不存在行

-- 1) 现有 2 条种子补 recipe_name / business_domain / description
UPDATE asset.asset_relation_recipes
SET recipe_name = '住院费用按就诊汇总', business_domain = '住院收费', description = '按就诊粒度汇总住院费用（评审样例）'
WHERE recipe_id = 'seed-rcp-01' AND coalesce(recipe_name, '') = '';

UPDATE asset.asset_relation_recipes
SET recipe_name = '门诊三表链对照', business_domain = '门诊收费', description = '收据-明细-开单三表对账（评审样例）'
WHERE recipe_id = 'seed-rcp-02' AND coalesce(recipe_name, '') = '';

-- 2) readiness 双行：not_executable（知识型）与 ready（可执行）
INSERT INTO asset.asset_relation_recipes
(recipe_id, status, is_active, source_system, primary_tables, joins, recipe_json, content_hash, imported_from,
 recipe_name, business_domain, description, version, ai_readable, sql_dialect)
SELECT 'seed-rcp-03', 'draft', false, 'HIS',
  '["MEDREC.PAT_VISIT","INPBILL.INP_BILL_DETAIL"]'::jsonb,
  '[{"from":"MEDREC.PAT_VISIT","to":"INPBILL.INP_BILL_DETAIL","join_type":"inner","on":"v.PATIENT_ID = d.PATIENT_ID AND v.VISIT_ID = d.VISIT_ID"}]'::jsonb,
  '{"name":"就诊费用守恒核验","readiness":"not_executable","not_ready_reasons":["complex_payload:先聚合再比对，平铺生成器无法保真表达"],"knowledge_payload":{"dedup_strategy":"就诊级先聚合 SUM 再比对，禁止明细直连"}}'::jsonb,
  'seed-r3', 'seed_review',
  '就诊费用守恒核验（知识型）', '住院收费', '知识型样例：SQL 预览应置灰', 1, false, 'oracle'
WHERE NOT EXISTS (SELECT 1 FROM asset.asset_relation_recipes WHERE recipe_id = 'seed-rcp-03');

INSERT INTO asset.asset_relation_recipes
(recipe_id, status, is_active, source_system, primary_tables, joins, recipe_json, content_hash, imported_from,
 recipe_name, business_domain, description, version, ai_readable, sql_dialect)
SELECT 'seed-rcp-04', 'draft', false, 'HIS',
  '["COMM.DEPT_DICT"]'::jsonb,
  '[]'::jsonb,
  '{"name":"科室字典清单","readiness":"ready"}'::jsonb,
  'seed-r4', 'seed_review',
  '科室字典清单（可执行）', '公共字典', '单表 ready 样例：SQL 预览可点', 1, false, 'oracle'
WHERE NOT EXISTS (SELECT 1 FROM asset.asset_relation_recipes WHERE recipe_id = 'seed-rcp-04');
