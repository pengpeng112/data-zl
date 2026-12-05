import { http } from "@/utils/http";

export interface SummaryData {
  tables: number;
  columns: number;
  relations: number;
  domains: number;
}

export interface DashboardNamedCount {
  name: string;
  count: number;
}

export interface DashboardActivity {
  title: string;
  desc: string;
  status: string;
  tone: string;
  href?: string;
}

export interface DashboardSummary {
  generated_at?: string;
  assets: SummaryData;
  systems: number;
  sources_enabled: number;
  sources_total: number;
  persons: number;
  departments: number;
  identity_diffs_open: number;
  quality_rules: number;
  quality_findings_open: number;
  quality_last_run: {
    id: number;
    status?: string | null;
    total_rules?: number | null;
    total_findings?: number | null;
    pass_rate?: number | null;
    triggered_by?: string | null;
    finished_at?: string | null;
  } | null;
  metadata_snapshots: number;
  domain_top: DashboardNamedCount[];
  relation_by_confidence: DashboardNamedCount[];
  schema_top: DashboardNamedCount[];
  quality_run_trend: {
    id: number;
    label: string;
    findings: number;
    pass_rate: number;
  }[];
  activities: DashboardActivity[];
  /** 215 Day5：AI 治理脉搏（复用 summary 一次返回，welcome 不另发请求） */
  ai_governance_pulse?: AiGovernancePulse;
}

/** 215 Day5：AI 治理脉搏（cockpit_stats_service.ai_governance_pulse） */
export interface AiGovernancePulse {
  generated_at?: string;
  sections: AiGovernancePulseSection[];
  available_sections: number;
  total_sections: number;
  degraded: boolean;
}

export interface AiGovernancePulseSection {
  section: string;
  available: boolean;
  error?: string;
  [key: string]: unknown;
}

export interface AiGovernanceProgress {
  classifications?: {
    confirmed: number;
    pending_approval: number;
    rule_matched: number;
    undecided: number;
    unknown: number;
    current_effective_objects: number;
    denominator_note?: string;
  };
  value_domains?: {
    confirmed: number;
    pending: number;
    deprecated: number;
    conflicted: number;
    total: number;
    denominator_note?: string;
  };
  relations?: {
    formal: number;
    candidate: number;
    total: number;
    pending_reviews: number;
    buckets?: { safe: number; caution: number; risk: number };
    denominator_note?: string;
  };
}

/** AI 治理脉搏独立端点（welcome 不调用它——复用 summary；供其他页面按需使用） */
export const getDashboardAiPulse = () => {
  return http.get<ApiResponse<AiGovernancePulse>, object>(
    "/api/v1/dashboard/ai-pulse"
  );
};

export type { ApiResponse, PageData } from "./types";
import type { ApiResponse, PageData } from "./types";

export interface TableBrief {
  id?: number;
  system_code?: string | null;
  source_code?: string | null;
  namespace_name?: string | null;
  schema_name: string;
  table_name: string;
  table_name_cn?: string | null;
  name_cn_source?: string | null;
  name_cn_status?: string | null;
  table_role?: string | null;
  comment: string | null;
  business_desc_cn?: string | null;
  include_status?: string | null;
  review_status?: string | null;
  column_count: number | null;
  domain: string | null;
  source: string | null;
}

export interface TableDetail {
  system_code?: string | null;
  source_code?: string | null;
  schema_name: string;
  table_name: string;
  table_name_cn?: string | null;
  table_role?: string | null;
  comment: string | null;
  business_desc_cn?: string | null;
  include_status?: string | null;
  review_status?: string | null;
  column_count: number | null;
  column_count_actual: number | null;
  domain: string | null;
  source: string | null;
  row_count_stats: string | null;
  grain: string | null;
  pk: string | null;
  confidence: string | null;
  note: string | null;
  relation_count: number | null;
}

export interface ColumnInfo {
  id?: number;
  system_code?: string | null;
  source_code?: string | null;
  namespace_name?: string | null;
  schema_name?: string | null;
  table_name?: string | null;
  column_id: number | null;
  column_name: string | null;
  column_name_cn?: string | null;
  name_cn_source?: string | null;
  name_cn_status?: string | null;
  business_desc_cn?: string | null;
  value_desc_cn?: string | null;
  data_type: string | null;
  length: number | null;
  nullable: string | null;
  comment: string | null;
}

export interface RelationInfo {
  rel_id: number | null;
  domain: string | null;
  from_table: string | null;
  from_columns: string | null;
  to_table: string | null;
  to_columns: string | null;
  join_condition: string | null;
  cardinality: string | null;
  confidence: string | null;
  validation_level: string | null;
  validation_status: string | null;
  validation_metrics: string | null;
  note: string | null;
  validation_note: string | null;
}

export interface RelationListItem extends RelationInfo {
  id: number;
  rel_id: number | null;
}

export interface HopInfo {
  from: string;
  to: string;
  rel_id: number | null;
  join_condition: string | null;
  cardinality: string | null;
  confidence: string | null;
  validation_level: string | null;
  validation_status: string | null;
  validation_metrics: string | null;
  note: string | null;
  validation_note: string | null;
  from_columns: string | null;
  to_columns: string | null;
}

/** 旧 PathResult 已由 RelationPathResult 取代（146 E1）。 */
export type PathResult = RelationPathResult;

export interface ExportContext {
  safety: string;
  tables: any[];
  columns: any[];
  relations: any[];
}

/** 资产总览 */
export const getSummary = () => {
  return http.get<ApiResponse<SummaryData>, object>("/api/v1/summary");
};

/** 登录页公开统计（免认证）：真实资产对象/治理关系数 */
export interface PublicStatsData {
  tables: number;
  columns: number;
  relations: number;
  confirmed_relations: number;
}
export const getPublicStats = () => {
  return http.get<ApiResponse<PublicStatsData>, object>("/api/v1/public/stats");
};

/** 首页指挥中心聚合指标 */
export const getDashboardSummary = () => {
  return http.get<ApiResponse<DashboardSummary>, object>(
    "/api/v1/dashboard/summary"
  );
};

/** 表清单 */
export const getTables = (params: {
  keyword?: string;
  domain?: string;
  system_code?: string;
  source_code?: string;
  schema_name?: string;
  table_name?: string;
  page?: number;
  page_size?: number;
}) => {
  return http.get<ApiResponse<PageData<TableBrief>>, object>("/api/v1/tables", {
    params
  });
};

/** 表详情 */
export const getTableDetail = (schema: string, table: string, sourceCode?: string) => {
  return http.get<ApiResponse<TableDetail>, object>(
    `/api/v1/tables/${schema}/${table}`,
    { params: sourceCode ? { source_code: sourceCode } : undefined }
  );
};

/** 表字段 */
export const getTableColumns = (schema: string, table: string, sourceCode?: string) => {
  return http.get<ApiResponse<ColumnInfo[]>, object>(
    `/api/v1/tables/${schema}/${table}/columns`,
    { params: sourceCode ? { source_code: sourceCode } : undefined }
  );
};

/** 表关系 */
export const getTableRelations = (schema: string, table: string, sourceCode?: string) => {
  return http.get<ApiResponse<RelationInfo[]>, object>(
    `/api/v1/tables/${schema}/${table}/relations`,
    { params: sourceCode ? { source_code: sourceCode } : undefined }
  );
};

/** 表注释维护（153 F4：table-detail 页裸 http 收编） */
export const updateTableAnnotation = (
  tableId: number,
  data: { table_name_cn?: string; business_desc_cn?: string; table_role?: string }
) => {
  return http.request<ApiResponse<unknown>>(
    "patch",
    `/api/v1/tables/${tableId}/annotation`,
    { data }
  );
};

/** 字段注释维护 */
export const updateColumnAnnotation = (
  columnId: number,
  data: { column_name_cn?: string; business_desc_cn?: string; value_desc_cn?: string }
) => {
  return http.request<ApiResponse<unknown>>(
    "patch",
    `/api/v1/columns/${columnId}/annotation`,
    { data }
  );
};

/** 关系路径 */
export interface RelationPathHop {
  from: string;
  to: string;
  rel_id?: number | null;
  join_condition?: string | null;
  cardinality?: string | null;
  confidence?: string | null;
  validation_level?: string | null;
  validation_status?: string | null;
  validation_metrics?: string | null;
  from_columns?: string | null;
  to_columns?: string | null;
  note?: string | null;
}

export interface RelationPathResult {
  from: string;
  to: string;
  path: string[] | null;
  hops: RelationPathHop[];
  hops_used?: number;
}

export const getRelationPath = (
  fromTable: string,
  toTable: string,
  options?: { direction?: "both" | "out" | "in"; max_hops?: number }
) => {
  return http.get<ApiResponse<RelationPathResult>, object>("/api/v1/relations/path", {
    params: { from: fromTable, to: toTable, ...(options || {}) }
  });
};

// ── 关系复核中心（146 D3：视图层不再裸 http.request）──

export interface RelationReviewFilters {
  page?: number;
  page_size?: number;
  system_code?: string;
  confidence?: string;
  review_status?: string;
  keyword?: string;
  relation_class?: string;
}

export const getRelationsList = (params: RelationReviewFilters) =>
  http.request<ApiResponse<PageData<Record<string, unknown>>>>("get", "/api/v1/relations/list", { params });

export const getRelationListCounts = () =>
  http.request<ApiResponse<Record<string, number>>>("get", "/api/v1/relations/list-counts");

export const updateRelation = (id: number, data: Record<string, unknown>) =>
  http.request<ApiResponse<Record<string, unknown>>>("patch", `/api/v1/relations/${id}`, { data });

export const legacyReviewRelation = (id: number, action: "approve" | "reject") =>
  http.request<ApiResponse<Record<string, unknown>>>("patch", `/api/v1/relations/${id}/review`, {
    params: { action }
  });

export const batchReviewRelations = (data: { relation_ids: number[]; action: "approve" | "reject" }) =>
  http.request<ApiResponse<Record<string, unknown>>>("post", "/api/v1/relations/batch-review", { data });

export const getRelationReviews = (params: { review_status?: string; page?: number; page_size?: number }) =>
  http.request<ApiResponse<PageData<Record<string, unknown>>>>("get", "/api/v1/relation-reviews", { params });

export const approveRelationReview = (relId: number) =>
  http.request<ApiResponse<{ action?: string }>>("post", `/api/v1/relation-reviews/${relId}/approve`, { data: {} });

export const rejectRelationReview = (relId: number, body?: { note?: string }) =>
  http.request<ApiResponse<Record<string, unknown>>>(
    "post",
    `/api/v1/relation-reviews/${relId}/reject`,
    { data: body || {} }
  );

export const getRelationFieldMappingsFor = (relId: number) =>
  http.request<ApiResponse<unknown[] | PageData<unknown>>>("get", `/api/v1/relation-reviews/${relId}/field-mappings`);

export const getRelationFieldMappings = (relId: number) =>
  http.request<ApiResponse<unknown[] | PageData<unknown>>>("get", "/api/v1/relations/field-mappings", {
    params: { rel_id: relId }
  });

// ── 资产总览图表 ──
export interface OverviewChartGroup {
  items: Array<{ name: string; count: number; label?: string; table?: string }>;
  unclassified?: number;
  total_tables?: number;
}

export interface OverviewChartsData {
  domains: OverviewChartGroup;
  validation_status: OverviewChartGroup;
  partitions: OverviewChartGroup;
  core_tables: OverviewChartGroup;
}

export const getOverviewCharts = () =>
  http.request<ApiResponse<Partial<OverviewChartsData>>>("get", "/api/v1/overview/charts");

export interface RelationHitRateItem {
  id: number;
  rel_id: number | null;
  from_table: string | null;
  to_table: string | null;
  from_columns: string | null;
  to_columns: string | null;
  join_condition: string | null;
  cardinality: string | null;
  confidence: string | null;
  domain: string | null;
  validation_status: string | null;
  validation_level: string | null;
  relation_layer: string | null;
  from_system_code: string | null;
  to_system_code: string | null;
  note: string | null;
  validation_note: string | null;
  validation_metrics: string | null;
  scene: string | null;
  scene_label: string | null;
  hit_rate: number | null;
  orphan_rate: number | null;
  sample_size: number | null;
  matched: number | null;
  missed: number | null;
  tone: string;
}

export interface RelationHitRateData {
  total: number;
  page: number;
  page_size: number;
  with_rate: number;
  avg_hit_rate: number | null;
  highlights: RelationHitRateItem[];
  items: RelationHitRateItem[];
}

export const getRelationHitRates = (params?: {
  system_code?: string;
  scene?: string;
  keyword?: string;
  hit_rate_min?: number;
  hit_rate_max?: number;
  page?: number;
  page_size?: number;
}) => {
  return http.get<ApiResponse<RelationHitRateData>, object>("/api/v1/relations/hit-rates", { params });
};

/** AI 上下文导出 */
export const exportContext = (data: {
  tables?: string[];
  include_relations?: boolean;
  include_columns?: boolean;
}) => {
  return http.post<ApiResponse<ExportContext>, object>(
    "/api/v1/ai/export-context",
    { data }
  );
};

export interface AiSystemContext {
  system_code?: string;
  system_name_cn?: string | null;
  table_count?: number;
  relation_count?: number;
  tables?: string[];
  relations?: Array<{
    from: string;
    to: string;
    join_condition: string | null;
    confidence: string | null;
    validation_status: string | null;
  }>;
}

/** 146 E1：按系统导出 AI 上下文摘要（吸收原系统上下文入口） */
export const getAiSystemContext = (systemCode: string, maxTables = 30) =>
  http.get<ApiResponse<AiSystemContext>, object>("/api/v1/ai/system-context", {
    params: { system_code: systemCode, max_tables: maxTables }
  });

export interface AssetTreeTable {
  id: number;
  table_name: string;
  table_name_cn?: string | null;
  name_cn_source?: string | null;
  name_cn_status?: string | null;
  column_count?: number | null;
  domain?: string | null;
}

export interface AssetTreeSchema {
  namespace: string;
  source_code?: string | null;
  namespace_name_cn?: string | null;
  name_cn_source?: string | null;
  name_cn_status?: string | null;
  table_count: number;
  tables: AssetTreeTable[];
  tables_loaded?: boolean;
}

export interface AssetTreeNode {
  source_code: string;
  physical_source_code?: string | null;
  source_name_cn: string;
  connection_endpoint?: string | null;
  system_code: string;
  system_name_cn?: string | null;
  /** plan 90: 不再使用人为大类；目录异常时为 catalog_anomaly */
  system_category?: string | null;
  system_category_cn?: string | null;
  /** 连接标识 / 展示 */
  source_system?: string | null;
  source_system_cn?: string | null;
  table_count: number;
  schemas: AssetTreeSchema[];
  tables_embedded?: boolean;
  empty_catalog_hint?: string | null;
}

export const getAssetTree = (params?: {
  system_code?: string;
  system_category?: string;
  /** 默认 false：仅骨架+schema 计数，表走 getAssetTreeTables */
  include_tables?: boolean;
  max_tables_per_schema?: number;
}) => {
  return http.get<ApiResponse<AssetTreeNode[]>, object>("/api/v1/assets/tree", {
    params
  });
};

/** 懒加载某 schema 下的表 */
export const getAssetTreeTables = (params: {
  source_code: string;
  schema_name?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}) => {
  return http.get<
    ApiResponse<{
      source_code: string;
      schema_name: string;
      total: number;
      page: number;
      page_size: number;
      items: AssetTreeTable[];
    }>,
    object
  >("/api/v1/assets/tree/tables", { params });
};

/** 按表名搜索（返回路径） */
export const searchAssetTree = (params: {
  keyword: string;
  system_category?: string;
  limit?: number;
}) => {
  return http.get<
    ApiResponse<{ keyword: string; total: number; items: AssetTreeTable[] }>,
    object
  >("/api/v1/assets/tree/search", { params });
};

// --- 业务系统与数据连接 ---

export interface AssetSystemItem {
  id: number;
  system_code: string;
  system_name_cn: string;
  system_type?: string | null;
  status?: string | null;
  target_host?: string | null;
  description_cn?: string | null;
  connection_count?: number;
  table_count?: number;
  created_at?: string | null;
}

export interface AssetSourceItem {
  id?: number;
  system_code: string;
  source_code: string;
  source_name_cn: string;
  db_type?: string | null;
  db_type_label?: string | null;
  target_host?: string | null;
  host_masked?: string | null;
  port?: number | null;
  service_mode?: string | null;
  service_name?: string | null;
  database_name?: string | null;
  default_schema?: string | null;
  environment?: string | null;
  collect_mode?: string | null;
  write_policy?: string | null;
  enabled?: boolean;
  last_check_status?: string | null;
  last_test_status?: string | null;
  credential_configured?: boolean;
  credential_status?: string | null;
  credential_username_masked?: string | null;
  write_credential_configured?: boolean;
  write_credential_status?: string | null;
  write_username_masked?: string | null;
  supports_medical_dict_push?: boolean;
  is_writeable?: boolean;
  display_order?: number;
}

export interface DbTypeMeta {
  db_type: string;
  label: string;
  default_port: number;
  service_modes: string[];
  requires_database_name: boolean;
  requires_service_or_sid: boolean;
}

export const listSystems = (params?: { include_merged?: boolean }) =>
  http.request<ApiResponse<AssetSystemItem[]>>("get", "/api/v1/systems", { params });

export const getSystemDetail = (systemCode: string) =>
  http.request<ApiResponse<AssetSystemItem & {
    schema_count?: number;
    column_count?: number;
    connections?: AssetSourceItem[];
  }>>("get", `/api/v1/systems/${encodeURIComponent(systemCode)}/detail`);

export const upsertSystem = (data: Record<string, any>) =>
  http.request<ApiResponse<any>>("put", "/api/v1/systems", { data });

export const createSystemWithConnections = (data: Record<string, any>) =>
  http.request<ApiResponse<any>>("post", "/api/v1/systems-with-connections", { data });

export const listSources = (params?: { system_code?: string }) =>
  http.request<ApiResponse<AssetSourceItem[]>>("get", "/api/v1/sources", { params });

export const addSystemConnection = (systemCode: string, data: Record<string, any>) =>
  http.request<ApiResponse<any>>("post", `/api/v1/systems/${systemCode}/connections`, { data });

export const checkSource = (sourceCode: string) =>
  http.request<ApiResponse<any>>("post", `/api/v1/sources/${sourceCode}/check`);

export const updateSourceCredential = (
  sourceCode: string,
  data: {
    username: string;
    password: string;
    purpose?: "readonly" | "write";
    write_policy?: string;
  }
) => http.request<ApiResponse<any>>("put", `/api/v1/sources/${sourceCode}/credential`, { data });

export const clearSourceCredential = (
  sourceCode: string,
  params?: { purpose?: "readonly" | "write" }
) =>
  http.request<ApiResponse<any>>("delete", `/api/v1/sources/${sourceCode}/credential`, {
    params
  });

export const patchSource = (sourceCode: string, data: Record<string, any>) =>
  http.request<ApiResponse<any>>("patch", `/api/v1/sources/${sourceCode}`, { data });

export const disableSource = (sourceCode: string) =>
  http.request<ApiResponse<any>>("delete", `/api/v1/sources/${sourceCode}`);

export const softDisableSystem = (systemCode: string) =>
  http.request<ApiResponse<any>>("delete", `/api/v1/systems/${systemCode}`);

export const listDbTypes = () =>
  http.request<ApiResponse<DbTypeMeta[]>>("get", "/api/v1/db-types");

export const listConnections = (params?: { include_aliases?: boolean }) =>
  http.request<ApiResponse<AssetSourceItem[]>>("get", "/api/v1/connections", { params });

export const testConnectionDraft = (data: Record<string, any>) =>
  http.request<ApiResponse<any>>("post", "/api/v1/connections/test-draft", { data });

export const testSavedConnection = (id: number) =>
  http.request<ApiResponse<any>>("post", `/api/v1/connections/${id}/test`);

export interface GraphNode {
  id: string;
  label: string;
  physical_key?: string | null;
  display_id?: string | null;
  system_code?: string | null;
  source_code?: string | null;
  namespace_name?: string | null;
  schema_name?: string | null;
  table_name?: string | null;
  table_name_cn?: string | null;
  table_role?: string | null;
  domain?: string | null;
  business_domain?: string | null;
  column_count?: number | null;
  source?: string | null;
  category?: string | null;
  row_count_stats?: string | null;
  grain?: string | null;
  pk?: string | null;
  confidence?: string | null;
  include_status?: string | null;
  review_status?: string | null;
  note?: string | null;
  object_type?: string | null;
  technical_name?: string | null;
  metadata_match?: string | null;
  asset_count?: number | null;
  child_count?: number | null;
  path?: string | null;
  is_aggregate?: boolean;
  /** 字段层只读契约：字段节点挂在 parent 表下。 */
  column_name?: string | null;
  column_name_cn?: string | null;
  data_type?: string | null;
  nullable?: boolean | string | null;
  is_primary_key?: boolean | null;
  is_relation_key?: boolean | null;
  in_degree?: number;
  out_degree?: number;
}

export interface GraphFieldMapping {
  from_column?: string | null;
  from_column_name_cn?: string | null;
  to_column?: string | null;
  to_column_name_cn?: string | null;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  display_source?: string | null;
  display_target?: string | null;
  from_system_code?: string | null;
  from_source_code?: string | null;
  from_schema_name?: string | null;
  from_table_name?: string | null;
  from_table_name_cn?: string | null;
  from_table_role?: string | null;
  from_include_status?: string | null;
  to_system_code?: string | null;
  to_source_code?: string | null;
  to_schema_name?: string | null;
  to_table_name?: string | null;
  to_table_name_cn?: string | null;
  to_table_role?: string | null;
  to_include_status?: string | null;
  label?: string | null;
  relation_type?: string | null;
  relation_layer?: string | null;
  db_id?: number | null;
  rel_id?: number | null;
  join_condition?: string | null;
  from_columns?: string | null;
  to_columns?: string | null;
  field_mappings?: GraphFieldMapping[];
  cardinality?: string | null;
  business_domain?: string | null;
  confidence?: string | null;
  validation_level?: string | null;
  validation_status?: string | null;
  validation_metrics?: string | null;
  is_deferred?: boolean | null;
  deferred_reason?: string | null;
  note?: string | null;
  validation_note?: string | null;
  sql_hash?: string | null;
  sql_snippet?: string | null;
}

export interface GraphMeta {
  total_relations: number;
  matched_relations: number;
  returned_relations: number;
  truncated: boolean;
  unresolved_endpoints?: number;
  filters?: Record<string, unknown>;
  data_version?: string | null;
  backend_build_id?: string | null;
  query_ms?: number | null;
  matched_total?: number | null;
  returned_nodes?: number | null;
  estimated_total?: number | null;
  enrichment?: Record<string, number>;
  warnings?: string[];
  center_physical_key?: string | null;
  direction_semantics?: string | null;
  shown_count?: number | null;
  actual_count?: number | null;
  continuation_cursor?: string | null;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
  meta?: GraphMeta | null;
}

export interface GraphViewMode {
  code: string;
  label: string;
  description?: string | null;
  group_by: "system" | "source" | "schema" | "domain";
  layout_mode: "force" | "layered" | "grouped" | "radial" | "hierarchy";
  confidence?: string | null;
  validation_status?: string | null;
  include_candidates: boolean;
  include_dependencies: boolean;
  show_review_layer: boolean;
  requires_table: boolean;
  deprecated?: boolean;
}

export interface GraphOptionItem {
  value: string;
  label: string;
  count?: number;
  disabled?: boolean;
}

export interface GraphOptionsData {
  systems: string[];
  sources: string[];
  schemas: string[];
  domains: string[];
  system_options?: GraphOptionItem[];
  source_options?: GraphOptionItem[];
  schema_options?: GraphOptionItem[];
  domain_options?: GraphOptionItem[];
  validation_statuses: string[];
  confidences: string[];
  relation_types: string[];
  view_modes: GraphViewMode[];
  default_mode?: string | null;
  backend_build_id?: string | null;
}

export interface GraphOverviewResponse {
  level: "system" | "source" | "schema" | "object" | "field";
  next_level?: "system" | "source" | "schema" | "object" | "field" | null;
  selected_path: Record<string, string>;
  data: GraphData;
}

export interface GraphFilterOption {
  value: string;
  label: string;
  count: number;
  disabled?: boolean;
}

export interface GraphFilterOptionsData {
  selected_path: Record<string, string>;
  next_level: "system" | "source" | "schema" | "object";
  items: GraphFilterOption[];
  business_domains: GraphFilterOption[];
  object_types: GraphFilterOption[];
}

export interface GraphTableSearchItem {
  physical_key: string;
  display_name: string;
  technical_name: string;
  system_code?: string | null;
  source_code?: string | null;
  namespace_name?: string | null;
  schema_name?: string | null;
  table_name?: string | null;
  object_type: string;
  business_domain?: string | null;
  column_count?: number | null;
  ambiguous?: boolean;
}

export const getGraph = (params: {
  system_code?: string;
  source_code?: string;
  schema?: string;
  domain?: string;
  validation_status?: string;
  confidence?: string;
  keyword?: string;
  limit?: number;
  include_candidates?: boolean;
  include_dependencies?: boolean;
}) => {
  return http.get<ApiResponse<GraphData>, object>("/api/v1/graph", {
    params
  });
};

export const getGraphNeighbors = (params: {
  table?: string;
  physical_key?: string;
  center_physical_key?: string;
  system_code?: string;
  source_code?: string;
  schema?: string;
  depth?: number;
  direction?: "in" | "out" | "both";
  limit?: number;
  include?: string[];
  cursor?: string;
}) => {
  return http.get<ApiResponse<GraphData>, object>("/api/v1/graph/neighbors", {
    params
  });
};

export const getGraphOverview = (params?: {
  level?: "system" | "source" | "schema" | "object" | "field";
  parent_physical_key?: string;
  system_code?: string;
  source_code?: string;
  schema?: string;
  domain?: string;
  object_type?: "table" | "view";
  limit?: number;
}) => {
  // 169 G2：overview 聚合可能扫全库关系，超时单独放宽（全局 10s 曾致首屏误报）
  return http.get<ApiResponse<GraphOverviewResponse>, object>("/api/v1/graph/overview", {
    params,
    timeout: 30000
  });
};

export const getGraphFilterOptions = (params?: {
  system_code?: string;
  source_code?: string;
  schema?: string;
  next_level?: "system" | "source" | "schema" | "object";
}) => {
  return http.get<ApiResponse<GraphFilterOptionsData>, object>("/api/v1/graph/filter-options", { params });
};

export const searchGraphTables = (params: {
  q: string;
  system_code?: string;
  source_code?: string;
  schema?: string;
  limit?: number;
}) => {
  return http.get<ApiResponse<{ items: GraphTableSearchItem[]; total: number; query: string }>, object>("/api/v1/graph/tables/search", { params });
};

export const getGraphEdgeDetail = (edgeId: string) => {
  return http.get<ApiResponse<GraphEdge>, object>(
    `/api/v1/graph/edges/${encodeURIComponent(edgeId)}`
  );
};

export const getGraphOptions = () => {
  return http.get<ApiResponse<GraphOptionsData>, object>(
    "/api/v1/graph/options"
  );
};

export const getGraphDiagnostics = () => {
  return http.get<ApiResponse<{ table_count: number; relation_count: number; warnings: string[]; healthy: boolean }>, object>("/api/v1/graph/diagnostics");
};

// --- P2 血缘与候选关系 ---

export interface ViewDependencyItem {
  id: number;
  view_name: string;
  referenced_schema: string | null;
  referenced_table: string;
  alias: string | null;
  source_file: string | null;
}

export interface ImpactResult {
  table: string;
  referencing_views: string[];
  dependent_relations: string[];
  total_views: number;
  total_relations: number;
}

export const getViewDependencies = (params: {
  view?: string;
  referenced_table?: string;
  schema?: string;
  page?: number;
  page_size?: number;
}) => {
  return http.get<ApiResponse<PageData<ViewDependencyItem>>, object>(
    "/api/v1/lineage/views",
    { params }
  );
};

// 138 typed 血缘影响分析结果（object_key 6 段：system|source|namespace|schema|object|type）
export interface LineageImpactEdge {
  from: string;
  to: string;
  edge_type: string;
  from_type: string;
  to_type: string;
  hops: number;
}

export interface LineageImpactResult {
  object_key: string;
  direction: string;
  downstream_nodes: string[];
  upstream_nodes: string[];
  downstream_edges: LineageImpactEdge[];
  upstream_edges: LineageImpactEdge[];
  total_edges: number;
}

export const getImpactAnalysis = (table: string) => {
  return http.get<ApiResponse<LineageImpactResult>, object>("/api/v1/lineage/impact", {
    params: { table }
  });
};

export interface QualityRuleItem {
  id: number;
  rule_code: string;
  rule_type: string | null;
  target_type: string | null;
  execution_mode: string | null;
  description: string | null;
  threshold_config: any;
  enabled: boolean | null;
}

export interface QualityFindingItem {
  id: number;
  rule_code: string | null;
  rule_name?: string | null;
  rule_category?: string | null;
  rule_description?: string | null;
  problem?: string | null;
  target_display?: string | null;
  system_name_cn?: string | null;
  source_name_cn?: string | null;
  target_type: string | null;
  target_ref: string | null;
  system_code?: string | null;
  source_code?: string | null;
  namespace_name?: string | null;
  schema_name?: string | null;
  table_name?: string | null;
  table_name_cn?: string | null;
  column_name?: string | null;
  related_schema?: string | null;
  related_table?: string | null;
  related_table_cn?: string | null;
  related_field?: string | null;
  severity: string | null;
  status: string | null;
  metric_value: string | null;
  detail: any;
  found_at: string | null;
  resolved_at: string | null;
  resolved_by: string | null;
  note: string | null;
}

export interface QualityCheckRunItem {
  id: number;
  started_at: string | null;
  finished_at: string | null;
  triggered_by: string | null;
  total_rules: number | null;
  total_findings: number | null;
  total_records?: number | null;
  error_records?: number | null;
  pass_rate?: number | null;
  status: string | null;
}

export interface QualitySummary {
  total_findings: number;
  open_count: number;
  acknowledged_count: number;
  resolved_count: number;
  critical_count: number;
  major_count: number;
  minor_count: number;
  info_count: number;
  top_tables: { table: string; count: number }[];
}

export interface GraphOptionItem {
  value: string;
  label: string;
  count?: number;
  disabled?: boolean;
}

export interface GraphOptionsData {
  systems: string[];
  sources: string[];
  schemas: string[];
  domains: string[];
  system_options?: GraphOptionItem[];
  source_options?: GraphOptionItem[];
  schema_options?: GraphOptionItem[];
  domain_options?: GraphOptionItem[];
  validation_statuses: string[];
  confidences: string[];
  relation_types: string[];
  view_modes: GraphViewMode[];
  default_mode?: string | null;
  backend_build_id?: string | null;
}

export interface GraphOverviewResponse {
  level: "system" | "source" | "schema" | "object" | "field";
  next_level?: "system" | "source" | "schema" | "object" | "field" | null;
  selected_path: Record<string, string>;
  data: GraphData;
}

export interface GraphFilterOption {
  value: string;
  label: string;
  count: number;
  disabled?: boolean;
}

export interface GraphFilterOptionsData {
  selected_path: Record<string, string>;
  next_level: "system" | "source" | "schema" | "object";
  items: GraphFilterOption[];
  business_domains: GraphFilterOption[];
  object_types: GraphFilterOption[];
}

export interface GraphTableSearchItem {
  physical_key: string;
  display_name: string;
  technical_name: string;
  system_code?: string | null;
  source_code?: string | null;
  namespace_name?: string | null;
  schema_name?: string | null;
  table_name?: string | null;
  object_type: string;
  business_domain?: string | null;
  column_count?: number | null;
  ambiguous?: boolean;
}

export interface ViewDependencyItem {
  id: number;
  view_name: string;
  referenced_schema: string | null;
  referenced_table: string;
  alias: string | null;
  source_file: string | null;
}

export interface ImpactResult {
  table: string;
  referencing_views: string[];
  dependent_relations: string[];
  total_views: number;
  total_relations: number;
}

export interface QualityRuleItem {
  id: number;
  rule_code: string;
  rule_type: string | null;
  target_type: string | null;
  execution_mode: string | null;
  description: string | null;
  threshold_config: any;
  enabled: boolean | null;
}

export interface QualityFindingItem {
  id: number;
  rule_code: string | null;
  rule_name?: string | null;
  rule_category?: string | null;
  rule_description?: string | null;
  problem?: string | null;
  target_display?: string | null;
  system_name_cn?: string | null;
  source_name_cn?: string | null;
  target_type: string | null;
  target_ref: string | null;
  system_code?: string | null;
  source_code?: string | null;
  namespace_name?: string | null;
  schema_name?: string | null;
  table_name?: string | null;
  table_name_cn?: string | null;
  column_name?: string | null;
  related_schema?: string | null;
  related_table?: string | null;
  related_table_cn?: string | null;
  related_field?: string | null;
  severity: string | null;
  status: string | null;
  metric_value: string | null;
  detail: any;
  found_at: string | null;
  resolved_at: string | null;
  resolved_by: string | null;
  note: string | null;
}

export interface QualityCheckRunItem {
  id: number;
  started_at: string | null;
  finished_at: string | null;
  triggered_by: string | null;
  total_rules: number | null;
  total_findings: number | null;
  total_records?: number | null;
  error_records?: number | null;
  pass_rate?: number | null;
  status: string | null;
}

export interface QualitySummary {
  total_findings: number;
  open_count: number;
  acknowledged_count: number;
  resolved_count: number;
  critical_count: number;
  major_count: number;
  minor_count: number;
  info_count: number;
  top_tables: { table: string; count: number }[];
}

// 153 F4：quality 页 loadRules 裸 http 收编（分页口径：127 A1 items 信封）。
export const listQualityRules = (params?: {
  page?: number;
  page_size?: number;
  rule_category?: string;
  check_scope?: string;
  constraint_level?: string;
  enabled?: boolean;
  system_code?: string;
  source_code?: string;
  keyword?: string;
}) => {
  return http.get<
    ApiResponse<PageData<QualityRuleItem> | QualityRuleItem[]>,
    object
  >("/api/v1/quality/rules", { params });
};

export const runQualityCheck = (ruleCodes?: string[]) => {
  // E10：数组查询参数走 params + qs repeat 序列化，删除手工拼 URL。
  return http.post<ApiResponse<any>, object>(
    "/api/v1/quality/checks/run",
    null,
    ruleCodes?.length ? { params: { rule_codes: ruleCodes } } : undefined
  );
};

export const getQualityCheckRuns = (params?: {
  page?: number;
  page_size?: number;
}) => {
  return http.get<ApiResponse<PageData<QualityCheckRunItem>>, object>(
    "/api/v1/quality/checks/runs",
    { params }
  );
};

export const getQualityFindings = (params: {
  page?: number;
  page_size?: number;
  severity?: string;
  status?: string;
  rule_code?: string;
  run_id?: number;
  keyword?: string;
  system_code?: string;
}) => {
  return http.get<ApiResponse<PageData<QualityFindingItem>>, object>(
    "/api/v1/quality/findings",
    { params }
  );
};

export const updateQualityFinding = (
  findingId: number,
  data?: { status?: string; resolved_by?: string; note?: string }
) => {
  return http.patch<ApiResponse<QualityFindingItem>, object>(
    `/api/v1/quality/findings/${findingId}`,
    { data }
  );
};

export const getQualitySummary = () => {
  return http.get<ApiResponse<QualitySummary>, object>(
    "/api/v1/quality/summary"
  );
};

// --- 153 F4：quality 页裸 http 收编（此前散落在视图内） ---
export const getQualitySummaryBySystem = () => {
  return http.get<ApiResponse<any[]>, object>("/api/v1/quality/summary/by-system");
};

export const getQualityMetrics = (params?: { system_code?: string }) => {
  return http.get<ApiResponse<any>, object>("/api/v1/quality/metrics", { params });
};

export const autoGenerateQualityRules = (data: {
  system_code?: string | null;
  source_code?: string | null;
  limit?: number;
}) => {
  return http.post<ApiResponse<any>, object>("/api/v1/quality/rules/auto-generate", {
    data
  });
};

export const createQualityRule = (data: Record<string, unknown>) => {
  return http.post<ApiResponse<{ id: number; rule_code: string }>, object>(
    "/api/v1/quality/rules",
    { data }
  );
};

export const updateQualityRule = (ruleId: number, data: Record<string, unknown>) => {
  return http.patch<ApiResponse<{ id: number; rule_code: string }>, object>(
    `/api/v1/quality/rules/${ruleId}`,
    { data }
  );
};

export const toggleQualityRule = (ruleId: number, enabled: boolean) => {
  return http.post<ApiResponse<{ id: number; enabled: boolean }>, object>(
    `/api/v1/quality/rules/${ruleId}/enable`,
    null,
    { params: { enabled } }
  );
};

export const validateQualityRuleSql = (ruleId: number) => {
  return http.post<ApiResponse<Record<string, unknown>>, object>(
    `/api/v1/quality/rules/${ruleId}/validate-sql`
  );
};

export const deleteQualityRule = (ruleId: number) => {
  return http.delete<ApiResponse<{ id: number; deleted: boolean }>, object>(
    `/api/v1/quality/rules/${ruleId}`
  );
};

export const assignQualityFinding = (
  findingId: number,
  data: { assigned_to: string; note?: string }
) => {
  return http.post<ApiResponse<Record<string, unknown>>, object>(
    `/api/v1/quality/findings/${findingId}/assign`,
    { data }
  );
};

export const recheckQualityFinding = (findingId: number, status: string) => {
  return http.post<ApiResponse<Record<string, unknown>>, object>(
    `/api/v1/quality/findings/${findingId}/recheck`,
    null,
    { params: { status } }
  );
};

// --- S5 Dify AI 质控工作台（服务端只读组包；浏览器永不接触 Key） ---
export interface AiQualityStatus {
  enabled: boolean;
  configured: boolean;
  reachable?: boolean | null;
  provider?: string | null;
  workflow_name?: string | null;
  workflow?: string | null;
  prompt_version?: string | null;
  schema_version?: string | null;
  last_success_at?: string | null;
  timeout_seconds?: number | null;
  quota_state?: string | null;
  message?: string | null;
  sample?: string | null;
  success_count?: number;
  hospital_llm?: {
    enabled?: boolean;
    configured?: boolean;
    model?: string | null;
    host?: string | null;
  };
}

export interface AiQualityPreview {
  request_id: string;
  task_type: "finding" | "finding_batch" | "run_summary";
  finding_ids?: number[];
  run_id?: number | null;
  fields?: string[];
  item_count?: number;
  payload_bytes?: number;
  input_digest: string;
  redacted_count?: number;
  dropped_count?: number;
  dropped_fields?: string[];
  warnings?: string[];
  payload_json?: string;
}

export type AiQualityJobStatus = "queued" | "running" | "succeeded" | "failed" | "unknown" | "blocked";

export interface AiQualityJob {
  id: number | string;
  request_id?: string | null;
  task_type: "finding" | "finding_batch" | "run_summary";
  status: AiQualityJobStatus;
  finding_ids?: number[];
  run_id?: number | null;
  input_digest?: string | null;
  prompt_version?: string | null;
  dify_run_id?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  duration_ms?: number | null;
  token_usage?: Record<string, unknown> | null;
  error_class?: string | null;
  error_message?: string | null;
  partial_text?: string | null;
  phase?: string | null;
  result?: AiQualityResultItem | null;
}

export interface AiQualityResult {
  schema_version?: string;
  request_id?: string;
  input_digest?: string;
  summary: string;
  risk_level?: "critical" | "high" | "medium" | "low" | "unknown";
  root_causes?: { title: string; reason?: string; confidence?: number; evidence_finding_ids?: number[] }[];
  recommendations?: { title: string; action_type?: string; priority?: string; reason?: string; confidence?: number; target_refs?: string[] }[];
  false_positive?: { possible?: boolean; reason?: string };
  follow_up_checks?: { description: string; sql_draft?: string | null }[];
  limitations?: string[];
}

export interface AiQualityResultItem {
  id: number;
  job_id: number;
  risk_level: string;
  summary: string;
  structured_result: AiQualityResult;
  output_digest?: string | null;
  review_status: "pending" | "accepted" | "rejected" | "partial";
  attached_by?: string | null;
  attached_at?: string | null;
  accepted_recommendations?: number[] | null;
}

export interface AiPatrolTarget {
  system_code: string;
  source_code: string;
  schema_name: string;
  table_name: string;
  name_cn: string;
  column_count: number;
  issue_label: string;
  finding_ids: number[];
  evidence: { rule_id: string; finding_id: number; metric_value: string; captured_at: string; data_as_of: string; snapshot_version: string };
}

export interface AiPatrolRun {
  patrol_run_id: string;
  started_at?: string | null;
  tables_total: number;
  tables_done: number;
  summary: string;
  jobs: Array<number | string>;
}

const AI_QUALITY_BASE = "/api/v1/quality/ai";
export const getAiQualityStatus = () => http.get<ApiResponse<AiQualityStatus>, object>(`${AI_QUALITY_BASE}/status`);
export const testAiQualityConnection = () => http.post<ApiResponse<AiQualityStatus>, object>(`${AI_QUALITY_BASE}/connection-test`);
export const createGovernanceReport = () => http.post<ApiResponse<AiQualityJob>, object>(`${AI_QUALITY_BASE}/governance-report`);
export const previewAiQuality = (data: { task_type: AiQualityPreview["task_type"]; finding_ids?: number[]; run_id?: number }) =>
  http.post<ApiResponse<AiQualityPreview>, object>(`${AI_QUALITY_BASE}/preview`, { data });
export const createAiQualityJob = (data: { task_type: AiQualityPreview["task_type"]; finding_ids?: number[]; run_id?: number; input_digest: string; request_id: string }) =>
  http.post<ApiResponse<AiQualityJob>, object>(`${AI_QUALITY_BASE}/jobs`, { data });
export const getAiQualityJobs = (params?: { page?: number; page_size?: number; status?: AiQualityJobStatus }) =>
  http.get<ApiResponse<PageData<AiQualityJob>>, object>(`${AI_QUALITY_BASE}/jobs`, { params });
export const getAiQualityJob = (jobId: number | string) => http.get<ApiResponse<AiQualityJob>, object>(`${AI_QUALITY_BASE}/jobs/${encodeURIComponent(String(jobId))}`);
export const reviewAiQualityResult = (resultId: number | string, data: { status: "accepted" | "rejected" | "partial"; note?: string; accepted_recommendations?: number[] }) =>
  http.patch<ApiResponse<AiQualityResultItem>, object>(`${AI_QUALITY_BASE}/results/${encodeURIComponent(String(resultId))}/review`, { data });
export const getAiPatrolTargets = () => http.get<ApiResponse<{ plan: { label: string; status: string; scheduler_enabled: boolean }; targets: AiPatrolTarget[] }>, object>(`${AI_QUALITY_BASE}/patrol/targets`);
export const getAiPatrolRuns = (params?: { page?: number; page_size?: number }) => http.get<ApiResponse<PageData<AiPatrolRun>>, object>(`${AI_QUALITY_BASE}/patrol/runs`, { params });
export const runAiPatrol = (data: { patrol_run_id?: string } = {}) => http.post<ApiResponse<{ patrol_run_id: string; jobs: { table: string; job_id: number | string }[]; errors: { table: string; status: number }[] }>, object>(`${AI_QUALITY_BASE}/patrol/run`, { data });

export type AiSqlDialect = "oracle" | "postgres" | "mysql" | "mssql";
export interface AiSqlContextTableDetail {
  schema_name: string;
  table_name: string;
  table_name_cn?: string;
  pk?: string;
  columns?: string[];
  column_labels?: Record<string, string>;
  column_count?: number;
}
export interface AiSqlContextRelationDetail {
  id?: number;
  from_table: string;
  to_table: string;
  from_columns: string[];
  to_columns: string[];
  join_condition?: string;
  cardinality?: string;
}
export interface AiSqlRiskItem {
  code: string;
  severity: "error" | "warning" | "info";
  title: string;
  detail: string;
  passed?: boolean;
}
/** PKG-POLISH-2：可复用标准资产匹配卡（关系配方 / 认证查询摘要） */
export interface AiSqlRecipeCard {
  kind: "relation_recipe" | "query_asset";
  title: string;
  description?: string | null;
  domain?: string | null;
  link: string;
  /** relation_recipe */
  id?: string;
  version?: number;
  primary_tables?: string[];
  join_count?: number;
  /** query_asset */
  query_code?: string;
  dialect?: string | null;
  certification_status?: string | null;
  sql_available?: string;
  matched_by?: string;
}
export interface AiSqlRelatedRecipes {
  relation_recipes: AiSqlRecipeCard[];
  query_assets: AiSqlRecipeCard[];
  sql_full_read?: boolean;
  note?: string;
}
export interface AiSqlGenerateResult {
  sql: string;
  risk: Record<string, unknown> & { blocked?: boolean };
  risk_items?: AiSqlRiskItem[];
  /** PKG-POLISH-2：生成引擎如实标注（LLM 正常=hospital_llm；降级=本地规则引擎） */
  engine_mode?: "hospital_llm" | "deterministic_rule_fallback";
  degrade_note?: string | null;
  rule_engine?: {
    join_tables?: string[];
    projection_count?: number;
    domain_hints?: string[];
    big_table_bounds?: string[];
  } | null;
  related_recipes?: AiSqlRelatedRecipes;
  dialect: AiSqlDialect;
  dialect_origin?: string;
  executed: false;
  auto_selected_tables?: string[];
  selected_tables?: string[];
  context_digest: { tables: number; relations: number; value_domains: number; payload_bytes: number; truncated: boolean };
  context_details?: {
    tables_detail?: AiSqlContextTableDetail[];
    relations_detail?: AiSqlContextRelationDetail[];
    value_domains_detail?: Record<string, unknown>[];
    auto_selected?: boolean;
    selected_tables?: string[];
  };
}
export interface AiSqlRecommendTable {
  score: number;
  object_key: string;
  schema_name: string;
  table_name: string;
  full_name: string;
  table_name_cn?: string;
  domain?: string;
  source_code?: string | null;
  match_reasons: string[];
  pk?: string;
  bridge_relation_ids?: number[];
}
export interface AiSqlRecommendResult {
  system_code: string;
  source_code?: string | null;
  dialect?: AiSqlDialect | null;
  dialect_origin?: string;
  recommended_tables: AiSqlRecommendTable[];
  note?: string;
}
export interface AiSqlPreviewResult {
  engine_mode: "context_preview";
  executed: false;
  dialect: AiSqlDialect;
  dialect_origin?: string;
  auto_selected_tables: string[];
  selected_tables: string[];
  context_digest: { tables: number; relations: number; value_domains: number; payload_bytes: number; truncated: boolean };
  context_details?: {
    tables_detail?: AiSqlContextTableDetail[];
    relations_detail?: AiSqlContextRelationDetail[];
    value_domains_detail?: Record<string, unknown>[];
    auto_selected?: boolean;
  };
  sql_skeleton?: string | null;
  missing_requirements?: string[];
}
export interface AiSqlHistoryItem {
  id: number;
  request: { question_summary: string; selected_tables: string[]; context_digest: Record<string, number>; system_code?: string; source_code?: string | null; dialect?: string; auto_selected?: boolean };
  response_summary: string;
  called_at?: string | null;
}
export const generateAiSql = (data: { question: string; system_code: string; source_code?: string | null; selected_tables: string[]; allow_rule_fallback?: boolean }) =>
  http.post<ApiResponse<AiSqlGenerateResult>, object>(
    "/api/v1/ai/ai-sql/generate",
    { data },
    { timeout: 120000 }
  );
export const recommendAiSqlTables = (data: { question: string; system_code: string; source_code?: string | null; limit?: number }) =>
  http.post<ApiResponse<AiSqlRecommendResult>, object>("/api/v1/ai/ai-sql/recommend-tables", { data }, { timeout: 60000 });
export const previewAiSqlContext = (data: { question: string; system_code: string; source_code?: string | null; selected_tables: string[] }) =>
  http.post<ApiResponse<AiSqlPreviewResult>, object>("/api/v1/ai/ai-sql/preview-context", { data }, { timeout: 60000 });
export const scanAiSqlRisk = (data: { sql_text: string; dialect?: AiSqlDialect; system_code?: string; source_code?: string | null }) =>
  http.post<ApiResponse<{ sql_length: number; dialect?: string; risk_flags: Record<string, unknown>; risk_items?: AiSqlRiskItem[]; safe_for_review: boolean }>, object>(
    "/api/v1/ai/sql-risk-scan",
    { data },
    { timeout: 30000 }
  );
export const getAiSqlHistory = (params?: { page?: number; page_size?: number }) => http.get<ApiResponse<PageData<AiSqlHistoryItem>>, object>("/api/v1/ai/ai-sql/history", { params });

// ===== PKG-DAY3-PRO：资产问答（查表/寻径/问口径）与只读工具分发 =====
export interface AiAskAssetResult {
  engine_mode: string;
  degrade_note?: string | null;
  executed: false;
  data_access: "metadata_only";
  dialect?: string;
  answer_markdown: string;
  matched_tables: { score: number; full_name: string; table_name_cn?: string; pk?: string; reasons?: string[] }[];
  join_paths: { found: boolean; hops: number; layer?: string; paths: { from_table: string; to_table: string; from_columns: string[]; to_columns: string[]; join_condition?: string; cardinality?: string; relation_id?: number; edge_usable?: boolean }[][]; note?: string }[];
  matched_columns: { table: string; column: string; column_name_cn?: string; score?: number }[];
  value_domains: Record<string, unknown>[];
  recipes: { query_code: string; title: string; version: number; dialect: string; sql_sha256: string }[];
  join_sql_snippet?: string | null;
  suggested_questions: string[];
  /** F2：本院避坑提示（按问题关键词命中，依据可追溯） */
  pitfalls?: { title: string; detail: string; matched_by: string[] }[];
  /** F2：解析后的上下文表全名（SCHEMA.TABLE，问答焦点） */
  context_table?: string | null;
  /** F2：上下文表的直接 formal 关联表（含关联列与关系 id） */
  context_neighbors?: { table: string; join_condition?: string | null; from_columns?: string[]; to_columns?: string[]; relation_id?: number | null }[];
}
export const askAsset = (data: { question: string; system_code: string; source_code?: string | null; context_table?: string; from_table?: string; to_table?: string }) =>
  http.post<ApiResponse<AiAskAssetResult>, object>("/api/v1/ai/ask-asset", { data }, { timeout: 60000 });
export const dispatchAiTool = (data: { tool_name: string; params?: Record<string, unknown> }) =>
  http.post<ApiResponse<{ tool_name: string; executed: boolean; status: string; data_access?: string; result: Record<string, unknown> }>, object>(
    "/api/v1/ai/tools/dispatch", { data }, { timeout: 60000 }
  );


// --- P4A AI 工具与草稿 ---

export interface AiToolDef {
  name: string;
  description: string;
  parameters: Record<string, any>;
}

export interface AiToolsResponse {
  platform: string;
  tools: AiToolDef[];
  policy: string;
}

export interface AiToolCallItem {
  id: number;
  session_key: string;
  tool_name: string;
  request: any;
  response_summary: string | null;
  called_at: string | null;
}

export interface ViewDraftItem {
  id: number;
  session_key: string | null;
  title: string | null;
  sql_text: string | null;
  purpose: string | null;
  status: string | null;
  risk_flags: any;
  created_at: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  feedback: string | null;
}

export const getAiTools = () => {
  return http.get<ApiResponse<AiToolsResponse>, object>("/api/v1/ai/tools");
};

export const getToolCalls = (params?: {
  session_key?: string;
  page?: number;
  page_size?: number;
}) => {
  return http.get<ApiResponse<PageData<AiToolCallItem>>, object>(
    "/api/v1/ai/tool-calls",
    { params }
  );
};

export const getDrafts = (params?: {
  session_key?: string;
  status?: string;
  page?: number;
  page_size?: number;
}) => {
  return http.get<ApiResponse<PageData<ViewDraftItem>>, object>(
    "/api/v1/ai/drafts",
    { params }
  );
};

export const reviewDraft = (
  draftId: number,
  data?: { status: string; reviewed_by?: string; feedback?: string }
) => {
  return http.patch<ApiResponse<any>, object>(`/api/v1/ai/drafts/${draftId}`, {
    data
  });
};

/** F2：把生成的 SQL 存为 AI 草稿（走人工审核通道，本动作不执行 SQL） */
export const proposeSql = (data: { session_key?: string | null; title?: string | null; sql_text: string; purpose?: string | null }) =>
  http.post<ApiResponse<{ draft_id: number; title: string; risk_flags: Record<string, unknown>; value_domains: Record<string, unknown>[]; warning: string }>, object>(
    "/api/v1/ai/propose-sql",
    { data },
    { timeout: 30000 }
  );

/** F2：轻量查询系统/数据源方言（顶栏即时显示，消除"方言待解析"） */
export const getSystemDialect = (params: { system_code: string; source_code?: string | null }) =>
  http.get<ApiResponse<{ system_code: string; source_code?: string | null; dialect: string | null; dialect_origin?: string; sources: { source_code: string; db_type: string }[]; hint?: string | null }>, object>(
    "/api/v1/ai/system-dialect",
    { params }
  );

/* ============================================================
 * 166 D1：值域知识库 API（149 既有端点族消费面；导出为 166 F6 新增）
 * ============================================================ */

/** 值域记录（149 /api/v1/value-domains 列表项） */
export interface ValueDomainItem {
  id: number;
  system_code: string;
  source_code: string;
  schema_name: string;
  table_name: string;
  column_name: string;
  code: string;
  meaning: string;
  note: string | null;
  domain_kind: string;
  scope_condition: string | null;
  status: string;
  conflict_status: string;
  confirmed_by: string | null;
  confirmed_at: string | null;
  current_version_id: number | null;
  version_no: number;
  evidence_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface ValueDomainEvidence {
  id: number;
  source_type: string;
  source_system: string | null;
  observed_meaning: string | null;
  method: string | null;
  sample_count: number | null;
  observed_at: string | null;
  actor: string | null;
  snippet_ref: string | null;
}

export interface ValueDomainDetail extends ValueDomainItem {
  evidences?: ValueDomainEvidence[];
}

export interface ValueDomainVersion {
  id: number;
  version_no: number;
  snapshot: Record<string, unknown>;
  change_reason: string;
  evidence_ref: string | null;
  actor: string | null;
  created_at: string | null;
}

export interface ValueDomainListFilters {
  system_code?: string;
  source_code?: string;
  schema_name?: string;
  table_name?: string;
  column_name?: string;
  code?: string;
  domain_kind?: string;
  status?: string;
  conflicted?: boolean;
  updated_since?: string;
}

/** 值域列表（B5：无 version 筛选，版本走 /versions 子资源；page_size 上限 200） */
export const listValueDomains = (
  params: ValueDomainListFilters & { page?: number; page_size?: number }
) => {
  return http.get<
    ApiResponse<{ total: number; page: number; page_size: number; items: ValueDomainItem[] }>,
    object
  >("/api/v1/value-domains", { params });
};

/** 值域详情（含证据链） */
export const getValueDomainDetail = (domainId: number) => {
  return http.get<ApiResponse<ValueDomainDetail>, object>(
    `/api/v1/value-domains/${domainId}`
  );
};

/** 值域版本时间线（B5：详情子资源） */
export const getValueDomainVersions = (domainId: number) => {
  return http.get<
    ApiResponse<{ domain_id: number; current_version_no: number; items: ValueDomainVersion[] }>,
    object
  >(`/api/v1/value-domains/${domainId}/versions`);
};

/** 人工确认（conflicted 行须先 resolve-conflict，否则 409） */
export const confirmValueDomain = (domainId: number, reason?: string) => {
  return http.patch<ApiResponse<ValueDomainItem>, object>(
    `/api/v1/value-domains/${domainId}/confirm`,
    { data: { reason: reason || null } }
  );
};

/** 废弃（reason 必填） */
export const deprecateValueDomain = (domainId: number, reason: string) => {
  return http.patch<ApiResponse<ValueDomainItem>, object>(
    `/api/v1/value-domains/${domainId}/deprecate`,
    { data: { reason } }
  );
};

/** 冲突裁决（B4：conflicted 行闭环，confirm 前置） */
export const resolveValueDomainConflict = (
  domainId: number,
  body: { meaning: string; reason: string; note?: string }
) => {
  return http.patch<ApiResponse<ValueDomainItem>, object>(
    `/api/v1/value-domains/${domainId}/resolve-conflict`,
    { data: body }
  );
};

/** 166 F6：值域 CSV 导出（按当前筛选；默认排除 conflicted） */
export function exportValueDomains(params: ValueDomainListFilters & { include_conflicted?: boolean }) {
  return http.request<Blob>("get", "/api/v1/value-domains/export", {
    params,
    responseType: "blob",
    timeout: 120000
  });
}

/* ============================================================
 * PKG-DAY4-PRO：值域字段聚类 + 关系风险分桶（治理快审工作台）
 * ============================================================ */

export interface ValueDomainColumnGroup {
  system_code: string;
  source_code: string;
  schema_name: string;
  table_name: string;
  column_name: string;
  total_codes: number;
  status_counts: { pending: number; confirmed: number; deprecated: number };
  conflicted: number;
  last_updated: string | null;
  evidence_count: number;
  evidence_sources: {
    source_type: string;
    evidence_count: number;
    sample_count_cumulative: number;
    last_observed_at: string | null;
  }[];
  sample_note: string;
}

/** 值域字段聚类（主表先聚合分页，再按页键聚合证据——计数不翻倍；
 * conflicted_only=true 仅返回含未裁决冲突的字段（PKG-FIX-1）） */
export const listValueDomainColumnGroups = (params: {
  sort?: "conflicted_first" | "pending_first";
  keyword?: string;
  system_code?: string;
  source_code?: string;
  table_name?: string;
  column_name?: string;
  conflicted_only?: boolean;
  page?: number;
  page_size?: number;
}) =>
  http.get<
    ApiResponse<{ total: number; page: number; page_size: number; items: ValueDomainColumnGroup[] }>,
    object
  >("/api/v1/value-domains/column-groups", { params });

/** 值域批量确认（1—200 去重；任一 conflicted 整批 409；全批单事务） */
export const batchConfirmValueDomains = (ids: number[], reason: string) =>
  http.post<
    ApiResponse<{ confirmed: number[]; no_change: number[]; policy: string; note: string }>,
    object
  >("/api/v1/value-domains/batch-confirm", { data: { ids, reason } });

export type RelationRiskBucket = "safe" | "caution" | "risk";

export interface RelationRiskStats {
  buckets: Record<RelationRiskBucket, number>;
  total: number;
  by_review_status: Record<string, number>;
  priority: string;
  note: string;
}

/** 关系风险分桶统计（与列表 bucket= 过滤共用同一 SQL 谓词） */
export const getRelationRiskBuckets = () =>
  http.get<ApiResponse<RelationRiskStats>, object>(
    "/api/v1/relation-reviews/risk-buckets"
  );

/** 复核草稿列表（含 bucket 分页前过滤与行级 risk_bucket 标注） */
export const getRelationReviewsRisk = (params: {
  review_status?: string;
  keyword?: string;
  bucket?: RelationRiskBucket;
  page?: number;
  page_size?: number;
}) =>
  http.get<
    ApiResponse<{
      total: number;
      page: number;
      page_size: number;
      items: (Record<string, unknown> & { risk_bucket: RelationRiskBucket })[];
    }>,
    object
  >("/api/v1/relation-reviews", { params });

export interface RelationRiskWarning {
  code: string;
  detail: string;
  evidence: string;
}

/** 批准复核草稿（PKG-DAY4-PRO：带风险门禁；显式风险信号须 risk_ack+note） */
export const approveRelationReviewRisk = (
  relId: number,
  body?: { note?: string; risk_ack?: { acknowledged: boolean } }
) =>
  http.post<
    ApiResponse<{
      ok?: boolean;
      action?: string;
      relation_layer?: string;
      risk_bucket?: RelationRiskBucket;
      risk_warnings?: RelationRiskWarning[];
    }>,
    object
  >(`/api/v1/relation-reviews/${relId}/approve`, { data: body || {} });

/** 批量批准/拒绝（逐项结果契约；硬风险/缺 risk_ack 条目失败并带 error_code） */
export const batchReviewRelationRisk = (
  body: {
    review_ids: number[];
    action: "approve" | "reject";
    note?: string;
    risk_ack?: { acknowledged: boolean };
  }
) =>
  http.post<
    ApiResponse<{
      results: {
        review_id: number;
        ok: boolean;
        error?: string;
        error_code?: string;
        risk_warnings?: RelationRiskWarning[];
      }[];
      count: number;
    }>,
    object
  >("/api/v1/relation-reviews/batch", { data: body });
