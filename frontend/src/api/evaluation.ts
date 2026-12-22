import { http } from './client'

export type MetricStatus = 'confirmed' | 'provisional' | 'unverified' | 'not_entered' | 'na'

export interface EvalMetric {
  code: string
  name: string
  unit: string
  group: 'generation' | 'execution'
  position: number
  dimensions: string[]
  target: string
  enabled: boolean
  numerator: number | null
  denominator: number | null
  pending: number
  value: number | null
  status: MetricStatus
  reason: string
}

export interface EvalMetricDefinition {
  code: string
  name: string
  unit: string
  group: 'generation' | 'execution'
  position: number
  dimensions: string[]
  target: string
  enabled: boolean
}

export interface EvalRoleUsage {
  model_calls?: number | null
  tool_calls?: number | null
  input_tokens?: number | null
  output_tokens?: number | null
  cost?: number | null
  unit_cost?: number | null
  unknown_cost?: number
  unknown_tokens?: number
  retries?: number
  success_rate?: number | null
  failure_rate?: number | null
  avg_ms?: number | null
  p50_ms?: number | null
  p95_ms?: number | null
  tool_avg_ms?: number | null
  tool_p50_ms?: number | null
  tool_p95_ms?: number | null
  task_avg_ms?: number | null
  task_p50_ms?: number | null
  task_p95_ms?: number | null
  running_tasks?: number
  by_model?: Array<{
    model: string
    calls: number
    input_tokens: number
    output_tokens: number
    cost: number | null
    unknown_cost: number
  }>
}

export interface EvalConnectorInfo {
  name: string
  configured: boolean
  transport: string
  readonly: boolean
  note: string
}

export interface EvalDashboardData {
  snapshot_id: string | null
  filter_id: string | null
  created_at: string | null
  cutoff_at?: string | null
  rule_version: string
  filters: Record<string, string>
  facets: Record<string, string[]>
  metrics: EvalMetric[]
  generation: {
    original: number
    excluded: number
    unknown: number
    in_scope: number
    merged: number
    exempt: number
    overlap?: number
    states: Record<string, number>
    direct: number
    healed: number
    final_deliveries?: number
    reviewed_deliveries?: number
  }
  execution: {
    alert_verdicts: Record<string, number>
    defect_sources: Record<string, number>
    closed_defects_excluded?: number
  }
  badcase: {
    causes: Record<string, number>
    cause_issues?: Record<string, number>
    issues: number
    affected: number
    open: number
    repeated: number
    false_positive: number
    missing_diagnosis: number
    failures: number
  }
  usage: {
    business: EvalRoleUsage
    evaluator: EvalRoleUsage
  }
  trend: Array<{ date: string; values: Record<string, number | null> }>
  distribution: Array<{
    dimension: 'product_id' | 'module'
    label: string
    values: Record<string, number | null>
  }>
  warnings: string[]
  pending_jobs: number
  latest_snapshot_id?: string | null
  connectors?: Record<string, EvalConnectorInfo>
}

export interface EvalListItem {
  kind: string
  object_id: string
  version: number
  label: string
  status: string
  reason: string
  passed: boolean | null
  pending: boolean
  group: string
  workitem_id: string
  batch_id: string
  product_id: string
  module: string
  agent: string
  occurred_at: string | null
}

export interface EvalListResponse {
  snapshot_id: string | null
  filter_id: string | null
  created_at: string | null
  rule_version: string
  items: EvalListItem[]
  total: number
  page: number
  page_size: number
  metric?: EvalMetric | null
  latest_snapshot_id: string | null
}

export interface EvalFact {
  kind: string
  object_id: string
  version: number
  occurred_at: string
  source: string
  title: string
  workspace_id: string
  workitem_id: string
  batch_id: string
  dispatch_id: string
  product_id: string
  module: string
  iteration: string
  requirement_id: string
  agent: string
  agent_version: string
  trace_id: string
  stage: string
  action: string
  status: string
  duration_ms: number | null
  evidence: string[]
  data: Record<string, any>
}

export interface EvalAnnotation {
  id: string
  kind: string
  object_id: string
  version: number
  field: string
  revision: number
  previous: any
  value: any
  operator: string
  operator_source?: string
  reason: string
  evidence: string[]
  created_at: string | null
}

export interface EvalObjectDetail {
  snapshot_id: string
  filter_id: string
  target: EvalFact
  timeline: EvalFact[]
  related: EvalFact[]
  annotations: EvalAnnotation[]
  current_revisions?: Record<string, number>
  case_summary: {
    object_id: string
    label: string
    scope: string
    state: string
    round: number
    rounds: Array<{
      round: number
      release_id: string
      input_version: string
      started_at: string
      valid_pass: boolean
      healed: boolean
      state: string
      conclusion: string
      reason: string
      attempt_count: number
      problem_count: number
      unvalidated_problem_count: number
    }>
    first_pass?: boolean
    second_pass?: boolean | null
    merged?: boolean
    exempt?: boolean
    converted?: boolean
    excluded_reason?: string
  } | null
  latest_snapshot_id: string | null
}

export interface EvalJob {
  id: string
  parent_id: string | null
  mode: 'scan' | 'collect' | 'recompute'
  project_id: string
  workspace_id?: string
  workitem_id: string
  scene?: string
  trigger: string
  status: 'queued' | 'running' | 'succeeded' | 'partial' | 'failed' | 'canceled'
  progress: number
  input_version: string
  rule_version: string
  created_at: string | null
  started_at: string | null
  finished_at: string | null
  error: string
  retries: number
  snapshot_id: string | null
  output: Record<string, any>
}

export interface EvalSnapshotItem {
  id: string
  created_at: string | null
  cutoff_at?: string | null
  rule_version: string
  input_version?: string
  job_id: string | null
  filter_id: string
}

export const evaluationApi = {
  getDashboard: (params: Record<string, string | undefined>) =>
    http.get<EvalDashboardData>('/evaluations/dashboard', { params }).then((r) => r.data),

  getDefinitions: (projectId: string) =>
    http
      .get<{ items: EvalMetricDefinition[] }>('/evaluations/definitions', {
        params: { project_id: projectId },
      })
      .then((r) => r.data),

  updateDefinitions: (projectId: string, items: EvalMetricDefinition[]) =>
    http
      .put<{ items: EvalMetricDefinition[] }>(
        '/evaluations/definitions',
        { items },
        { params: { project_id: projectId } },
      )
      .then((r) => r.data),

  getMetricMembers: (code: string, params: Record<string, any>) =>
    http
      .get<EvalListResponse>(`/evaluations/metrics/${encodeURIComponent(code)}/members`, {
        params,
      })
      .then((r) => r.data),

  listObjects: (params: Record<string, any>) =>
    http.get<EvalListResponse>('/evaluations/objects', { params }).then((r) => r.data),

  getObjectDetail: (
    kind: string,
    objectId: string,
    params: { project_id: string; snapshot_id?: string; filter_id?: string },
  ) =>
    http
      .get<EvalObjectDetail>(
        `/evaluations/objects/${encodeURIComponent(kind)}/${encodeURIComponent(objectId)}`,
        { params },
      )
      .then((r) => r.data),

  submitAnnotation: (
    projectId: string,
    payload: {
      kind: string
      object_id: string
      version: number
      field: string
      value: any
      operator: string
      reason: string
      evidence?: string[]
      expected_revision: number
    },
  ) =>
    http
      .post<{ annotation: EvalAnnotation; job_id: string; job?: EvalJob }>(
        '/evaluations/annotations',
        payload,
        { params: { project_id: projectId } },
      )
      .then((r) => r.data),

  listAnnotations: (params: Record<string, any>) =>
    http
      .get<{ items: EvalAnnotation[]; total: number }>('/evaluations/annotations', { params })
      .then((r) => r.data),

  createJob: (
    projectId: string,
    payload: { mode: 'scan' | 'collect' | 'recompute'; workitem_id?: string; workspace_id?: string },
  ) =>
    http
      .post<EvalJob>('/evaluations/jobs', payload, { params: { project_id: projectId } })
      .then((r) => r.data),

  listJobs: (projectId: string, page = 1, pageSize = 20) =>
    http
      .get<{ items: EvalJob[]; total: number }>('/evaluations/jobs', {
        params: { project_id: projectId, page, page_size: pageSize },
      })
      .then((r) => r.data),

  getJob: (projectId: string, jobId: string) =>
    http
      .get<EvalJob>(`/evaluations/jobs/${encodeURIComponent(jobId)}`, {
        params: { project_id: projectId },
      })
      .then((r) => r.data),

  cancelJob: (projectId: string, jobId: string) =>
    http
      .post<EvalJob>(`/evaluations/jobs/${encodeURIComponent(jobId)}/cancel`, null, {
        params: { project_id: projectId },
      })
      .then((r) => r.data),

  listSnapshots: (projectId: string, page = 1, pageSize = 20) =>
    http
      .get<{ items: EvalSnapshotItem[]; total: number }>('/evaluations/snapshots', {
        params: { project_id: projectId, page, page_size: pageSize },
      })
      .then((r) => r.data),
}
