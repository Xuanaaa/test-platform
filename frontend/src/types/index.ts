export interface Project {
  id: string
  project_key: string
  name: string
  description: string
  created_at: string
}

export interface Version {
  id: string
  project_id: string
  name: string
  enabled: boolean
  created_at: string
}

export interface Requirement {
  id: string
  project_id: string
  version_id: string | null
  external_id: string
  title: string
  source_url: string
  status: string
  created_at: string
}

export interface KnowledgeBlock {
  id: string
  doc_id: string
  block_key: string
  heading_path: string
  block_type: string
  content: string
  content_hash: string
  seq_no: number
}

export interface KnowledgeDoc {
  id: string
  project_id: string
  requirement_id: string | null
  title: string
  doc_version: string
  content_hash: string
  source_url: string
  created_at: string
  block_count: number
}

export interface KnowledgeDocDetail extends KnowledgeDoc {
  markdown_content: string
  blocks: KnowledgeBlock[]
}

export interface UiAutoRepo {
  id: string
  project_id: string
  repo_key: string
  git_url: string
  default_branch: string
  gitlab_project_id: string
  sdk_version: string
  lint_status: string
}

export interface DeliveryArtifact {
  id: string
  project_id: string
  version_id: string | null
  requirement_id: string | null
  batch_id: string | null
  ui_run_id: string | null
  artifact_type: string
  render_mode: string
  title: string
  producer_name: string
  storage_key: string
  entry_url: string
  content_text: string
  summary_json: Record<string, any>
  review_status: 'PENDING' | 'VIEWED' | 'FLAGGED'
  review_note: string
  created_at: string
}

export interface EvidenceItem {
  id: string
  doc_id: string
  doc_title: string
  doc_version: string
  block_id: string | null
  block_key: string
  heading_path: string
  quote_text: string
  quote_hash: string
}

export interface MindmapCaseNode {
  id: string
  case_code: string
  name: string
  priority: string
  precondition: string
  steps: Array<{ step?: string; expected?: string }>
  tags: string[]
  evidence_count: number
  evidences: EvidenceItem[]
}

export interface MindmapTestPointNode {
  id: string
  name: string
  category: string
  priority: string
  verification: string
  evidence_count: number
  evidences: EvidenceItem[]
  cases: MindmapCaseNode[]
}

export interface MindmapModuleNode {
  id: string
  name: string
  test_points: MindmapTestPointNode[]
}

export interface MindmapPayload {
  artifact_id: string
  title: string
  requirement_title: string
  producer_name: string
  total_points: number
  total_cases: number
  evidence_coverage_rate: number
  modules: MindmapModuleNode[]
}

export interface UiStepSnapshot {
  index: number
  title: string
  action: string
  status: string
  duration_ms: number
  time_offset?: string
  changed?: boolean
  expected_value?: string
  actual_value?: string
  error?: string
}

export interface UiCaseExecRecord {
  id: string
  run_id: string
  case_name: string
  module_name: string
  engine_type: string
  status: string
  retry_count: number
  duration_ms: number
  error_category: string
  error_message: string
  step_snapshots: UiStepSnapshot[]
  ai_token_usage: Record<string, any>
  replay_rel_path: string
}

export interface UiExecutionRun {
  id: string
  project_id: string
  version_id: string | null
  repo_id: string | null
  plan_id?: string | null
  run_key: string
  pipeline_id: string
  branch: string
  plan_key: string
  run_scope?: string
  trigger_type: string
  env_name: string
  runner_node: string
  status: string
  total_count: number
  passed_count: number
  failed_count: number
  pass_rate: number
  duration_ms: number
  report_url: string
  summary_json: Record<string, any>
  started_at: string
  finished_at: string | null
}

export interface UiExecutionRunDetail extends UiExecutionRun {
  case_records: UiCaseExecRecord[]
}

export type PlanBlockCategory =
  | ''
  | 'DATA_BLOCKED'
  | 'BUSINESS_ISSUE'
  | 'SCRIPT_ISSUE'
  | 'OTHER_FAILED'

export interface UiExecutionPlanCase {
  id: string
  plan_id: string
  case_key: string
  case_code: string
  source_case_ref: string
  name: string
  module_name: string
  suite: string
  suite_title: string
  engine_type: string
  owner_name: string
  priority: string
  tags: string[]
  latest_status: 'NOT_RUN' | 'RUNNING' | 'PASSED' | 'FAILED' | 'BLOCKED' | 'SKIPPED' | string
  block_category: PlanBlockCategory
  impact_level: string
  failure_category: string
  diagnosis_phenomenon: string
  diagnosis_summary: string
  diagnosis_impact: string
  diagnosis_suggestion: string
  error_message: string
  trace_id: string
  has_warning: boolean
  warning_message: string
  latest_run_id: string | null
  latest_run_key: string
  latest_duration_ms: number
  latest_replay_url: string
  latest_data_file: string
  latest_executed_at: string | null
  execution_count: number
  pass_count: number
  fail_count: number
  seq_no: number
}

export interface UiExecutionPlan {
  id: string
  project_id: string
  version_id: string | null
  repo_id: string | null
  plan_key: string
  name: string
  description: string
  source_type: string
  source_ref: string
  branch: string
  env_name: string
  created_by: string
  tags: string[]
  status: 'DRAFT' | 'IN_PROGRESS' | 'RUNNING' | 'BLOCKED' | 'COMPLETED' | string
  total_cases: number
  executed_cases: number
  not_run_count: number
  running_count: number
  passed_count: number
  failed_count: number
  data_blocked_count: number
  business_issue_count: number
  script_issue_count: number
  other_failed_count: number
  warning_count: number
  run_count: number
  completion_rate: number
  pass_rate: number
  latest_run_id: string | null
  latest_run_key: string
  latest_run_at: string | null
  extra_meta: Record<string, any>
  created_at: string
  updated_at: string
}

export interface PlanModuleBreakdown {
  module: string
  total: number
  passed: number
  data_blocked: number
  business_issue: number
  script_issue: number
  other_failed: number
  not_run: number
  running: number
  pass_rate: number
}

export interface ExecutionPlanAnalysis {
  plan_key: string
  name: string
  status: string
  source_type: string
  source_ref: string
  totals: {
    total_cases: number
    executed_cases: number
    not_run_count: number
    running_count: number
    passed_count: number
    failed_count: number
    data_blocked_count: number
    business_issue_count: number
    script_issue_count: number
    other_failed_count: number
    warning_count: number
    run_count: number
    completion_rate: number
    pass_rate: number
    executed_pass_rate: number
  }
  by_module: PlanModuleBreakdown[]
  blockers: {
    data_blocked: Array<Record<string, any>>
    business_issue: Array<Record<string, any>>
    script_issue: Array<Record<string, any>>
    other_failed: Array<Record<string, any>>
    not_run: Array<Record<string, any>>
  }
}

export interface UiExecutionPlanDetail extends UiExecutionPlan {
  plan_cases: UiExecutionPlanCase[]
  runs: UiExecutionRun[]
  analysis: ExecutionPlanAnalysis
}

export interface MetricDefinition {
  metric_code: string
  metric_name: string
  category: string
  agg_formula: string
  unit: string
  supported_dims: string[]
  description: string
  enabled: boolean
}

export interface TelemetryEvent {
  id: string
  event_id: string
  project_id: string
  version_id: string | null
  event_name: string
  source: string
  producer_name: string
  trace_id: string
  dimensions: Record<string, any>
  metrics: Record<string, any>
  occurred_at: string
}

export interface DashboardOverview {
  artifact_total: number
  artifact_pending: number
  evidence_coverage_rate: number
  evidence_covered_nodes: number
  evidence_total_nodes: number
  ui_pass_rate: number
  ui_total_cases: number
  ui_failed_cases: number
  total_tokens: number
  avg_delivery_duration_ms: number
  daily_trend: Array<{ date: string; full_date: string; cases: number; events: number }>
  failure_categories: Array<{ category: string; count: number; percent: number }>
  recent_artifacts: DeliveryArtifact[]
}

export interface CatalogStep {
  phase: 'beforeEach' | 'step' | 'afterEach' | string
  title: string
  action: string
  detail?: string
  line?: number
}

export interface CatalogCase {
  id: string
  engine: 'playwright' | 'midscene-yaml' | string
  name: string
  suite: string
  module: string
  owner: string
  feature?: string
  severity?: string
  tags?: string[]
  filePath: string
  line?: number
  steps: CatalogStep[]
  sourceCode?: {
    filePath: string
    language: string
    content: string
  }
}

export interface CatalogCustomNode {
  name: string
  title: string
  description: string
  filePath: string
  line?: number
}

export interface CatalogContextDoc {
  filePath: string
  module: string
  content: string
}

export interface CaseCatalogPayload {
  schemaVersion: number
  projectName: string
  generatedAt: string
  summary: {
    totalCases: number
    byEngine: Record<string, number>
    byModule: Record<string, number>
    byOwner: Record<string, number>
    customNodesCount?: number
    contextsCount?: number
  }
  cases: CatalogCase[]
  nodes?: CatalogCustomNode[]
  contexts?: CatalogContextDoc[]
}

export interface RepoCatalogBundle {
  repo: {
    id: string
    repo_key: string
    git_url: string
    default_branch: string
    sdk_version: string
    lint_status: string
  }
  catalog: CaseCatalogPayload | null
}
