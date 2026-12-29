export type SQLDialect = "postgres" | "mysql" | "sqlite" | "snowflake" | "bigquery";

export type IssueSeverity = "info" | "low" | "medium" | "high" | "critical";

export interface OptimizationOptions {
  analyze_indexes: boolean;
  use_ai: boolean;
}

export interface OptimizeRequest {
  query: string;
  dialect?: SQLDialect;
  schema?: string | null;
  options?: OptimizationOptions;
}

export interface DetectedIssue {
  type: string;
  severity: IssueSeverity;
  message: string;
  explanation: string;
  location?: string | null;
  recommendation: string;
}

export interface JoinInfo {
  type: string;
  table: string;
  on_clause?: string | null;
}

export interface SQLStructure {
  query_type: string;
  tables: string[];
  columns: string[];
  joins: JoinInfo[];
  has_where: boolean;
  has_group_by: boolean;
  has_order_by: boolean;
  has_having: boolean;
  has_limit: boolean;
  has_distinct: boolean;
  subquery_count: number;
}

export interface AnalysisResult {
  score?: number | null;
  issues: DetectedIssue[];
  structure?: SQLStructure | null;
  formatted_query?: string | null;
}

export interface IndexRecommendation {
  table: string;
  columns: string[];
  reason: string;
  type: string;
  suggested_index: string;
  existing_index: boolean;
  confidence: string;
  caveats: string[];
}

export interface OptimizationItem {
  rule_id: string;
  type: string;
  description: string;
  reason: string;
  original_fragment?: string | null;
  optimized_fragment?: string | null;
  safety: string;
  confidence: string;
  applied: boolean;
}

export interface PerformanceComparison {
  before?: Record<string, any> | null;
  after?: Record<string, any> | null;
}

export interface OptimizationCandidate {
  candidate_id: string;
  rule_id: string;
  candidate_type: string;
  sql: string;
  changed: boolean;
  optimizations: OptimizationItem[];
  explanation: string;
  risk_level: string;
  validation_status: string;
  validation_reason?: string | null;
  evaluation_mode?: string | null;
  cost_estimate?: number | null;
  cost_reduction_percent?: number | null;
  selection_reason?: string | null;
  is_winner: boolean;
}

export interface PlanCostComparison {
  baseline_cost?: number | null;
  optimized_cost?: number | null;
  cost_reduction_percent?: number | null;
  method?: string;
  evaluation_mode?: string | null;
  selection_reason?: string | null;
}

export interface OptimizeResponse {
  status: string;
  message: string;
  original_query: string;
  dialect: SQLDialect;
  mode?: string;
  formatted_sql?: string | null;
  canonical_sql?: string | null;
  rewritten_sql?: string | null;
  optimized_query?: string | null;
  analysis?: AnalysisResult | null;
  optimizations: OptimizationItem[];
  index_recommendations: IndexRecommendation[];
  execution_plan?: Record<string, any> | null;
  performance?: PerformanceComparison | null;
  ai_explanation?: string | null;
  warnings: string[];
  confidence?: string | null;
  candidates?: OptimizationCandidate[];
  selected_candidate_id?: string | null;
  plan_comparison?: PlanCostComparison | null;
  query_analysis?: Record<string, any> | null;
}

export interface PlanNode {
  node_type: string;
  relation_name?: string | null;
  alias?: string | null;
  startup_cost: number;
  total_cost: number;
  plan_rows: number;
  actual_rows?: number | null;
  actual_time_ms?: number | null;
  actual_loops?: number | null;
  shared_hit_blocks?: number | null;
  shared_read_blocks?: number | null;
  sort_method?: string | null;
  sort_space_type?: string | null;
  sort_space_used_kb?: number | null;
  children: PlanNode[];
}

export interface PlanBottleneck {
  severity: string;
  node_type: string;
  relation?: string | null;
  description: string;
  recommendation: string;
  metric?: string | null;
}

export interface PlanAnalysisRequest {
  plan: string | Record<string, any> | Array<Record<string, any>>;
  dialect?: SQLDialect;
}

export interface PlanAnalysisResponse {
  status: string;
  total_cost: number;
  planning_time_ms?: number | null;
  execution_time_ms?: number | null;
  node_count: number;
  root_node?: PlanNode | null;
  bottlenecks: PlanBottleneck[];
  recommendations: string[];
  summary: string;
}

export interface UserResponse {
  id: number;
  email: string;
  is_active: boolean;
  created_at: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  email: string;
  password: string;
}

export type UserLoginRequest = LoginRequest;
export type UserRegisterRequest = RegisterRequest;

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserResponse;
}

export interface HistoryItemSummary {
  id: number;
  query_text: string;
  dialect: string;
  status: string;
  issues_count: number;
  optimizations_count: number;
  index_recs_count: number;
  confidence?: string | null;
  created_at: string;
}

export interface HistoryDetailResponse {
  id: number;
  query_text: string;
  dialect: string;
  schema_text?: string | null;
  optimized_text?: string | null;
  status: string;
  analysis?: AnalysisResult | null;
  optimizations: OptimizationItem[];
  index_recommendations: IndexRecommendation[];
  plan_analysis?: Record<string, any> | null;
  ai_explanation?: string | null;
  confidence?: string | null;
  created_at: string;
}

export interface HistoryListResponse {
  items: HistoryItemSummary[];
  total: number;
  page: number;
  limit: number;
  total_pages: number;
}

export interface HealthResponse {
  status: string;
  environment: string;
  version: string;
  database?: string | null;
  timestamp: string;
}

export interface ApiError {
  message: string;
  status?: number;
  details?: any;
}

export interface PlanMetrics {
  total_cost: number;
  startup_cost: number;
  plan_rows: number;
  actual_rows?: number | null;
  planning_time_ms?: number | null;
  execution_time_ms?: number | null;
  seq_scans: number;
  index_scans: number;
  bitmap_scans: number;
  join_nodes: number;
  sort_nodes: number;
}

export interface ImprovementMetrics {
  cost_reduction_percent: number;
  seq_scan_reduction: number;
  index_scan_gain: number;
  estimated: boolean;
  summary: string;
}

export interface BenchmarkRequest {
  original_query: string;
  optimized_query?: string | null;
  dialect?: SQLDialect;
  schema_text?: string | null;
  mode?: string;
  original_plan?: any;
  optimized_plan?: any;
}

export interface BenchmarkResponse {
  status: string;
  original_metrics: PlanMetrics;
  optimized_metrics: PlanMetrics;
  improvement: ImprovementMetrics;
}

