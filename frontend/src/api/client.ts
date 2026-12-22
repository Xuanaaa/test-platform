import axios from 'axios'
import type {
  DashboardOverview,
  DeliveryArtifact,
  KnowledgeDoc,
  KnowledgeDocDetail,
  MetricDefinition,
  MindmapPayload,
  Project,
  RepoCatalogBundle,
  Requirement,
  TelemetryEvent,
  UiAutoRepo,
  UiExecutionPlan,
  UiExecutionPlanDetail,
  UiExecutionRun,
  UiExecutionRunDetail,
  Version,
} from '../types'

export const http = axios.create({
  baseURL: '/api/v1',
  timeout: 15000,
})

export const api = {
  // Metadata
  listProjects: () => http.get<Project[]>('/projects').then((r) => r.data),
  createProject: (data: { project_key: string; name: string; description?: string }) =>
    http.post<Project>('/projects', data).then((r) => r.data),
  listVersions: (projectId?: string) =>
    http.get<Version[]>('/versions', { params: { project_id: projectId } }).then((r) => r.data),
  createVersion: (data: { project_id: string; name: string }) =>
    http.post<Version>('/versions', data).then((r) => r.data),
  listRequirements: (projectId?: string, versionId?: string) =>
    http
      .get<Requirement[]>('/requirements', {
        params: { project_id: projectId, version_id: versionId },
      })
      .then((r) => r.data),
  listKnowledgeDocs: (projectId?: string) =>
    http
      .get<KnowledgeDoc[]>('/knowledge-docs', { params: { project_id: projectId } })
      .then((r) => r.data),
  getKnowledgeDoc: (docId: string) =>
    http.get<KnowledgeDocDetail>(`/knowledge-docs/${docId}`).then((r) => r.data),
  createKnowledgeDoc: (data: {
    project_id: string
    title: string
    doc_version: string
    markdown_content: string
  }) => http.post<KnowledgeDocDetail>('/knowledge-docs', data).then((r) => r.data),
  listUiRepos: (projectId?: string) =>
    http.get<UiAutoRepo[]>('/ui-repos', { params: { project_id: projectId } }).then((r) => r.data),
  createUiRepo: (data: {
    project_id: string
    repo_key: string
    git_url: string
    default_branch?: string
    gitlab_project_id: string
    sdk_version?: string
  }) => http.post<UiAutoRepo>('/ui-repos', data).then((r) => r.data),
  deleteUiRepo: (repoId: string) =>
    http.delete(`/ui-repos/${repoId}`).then((r) => r.data),

  // Unified Process Wide Table & Hardcoded Dashboard
  getProcessDashboard: (projectId?: string, days = 7) =>
    http
      .get<any>('/process-dashboard', { params: { project_id: projectId, days } })
      .then((r) => r.data),
  getCostPerfUsage: (projectId?: string, days = 7) =>
    http
      .get<any>('/dashboard/cost-perf-usage', { params: { project_id: projectId, days } })
      .then((r) => r.data),
  listProcessRecords: (params: Record<string, any>) =>
    http.get<any>('/process-records', { params }).then((r) => r.data),
  ingestProcessRecords: (payload: any) =>
    http.post('/ingest/process-records', payload).then((r) => r.data),
  updateProcessRecordLabel: (
    recordId: string,
    payload: { adoption_stage?: string; alert_verdict?: string; note?: string },
  ) => http.patch(`/process-records/${recordId}/label`, payload).then((r) => r.data),

  // Delivery Artifacts & Mindmap
  listArtifacts: (params: {
    project_id?: string
    version_id?: string
    artifact_type?: string
    review_status?: string
    keyword?: string
  }) => http.get<DeliveryArtifact[]>('/artifacts', { params }).then((r) => r.data),
  updateArtifactReview: (
    artifactId: string,
    data: { review_status: 'PENDING' | 'VIEWED' | 'FLAGGED'; review_note: string },
  ) => http.patch<DeliveryArtifact>(`/artifacts/${artifactId}/review`, data).then((r) => r.data),
  getMindmap: (artifactId: string) =>
    http.get<MindmapPayload>(`/artifacts/${artifactId}/mindmap`).then((r) => r.data),

  // Execution Plans (Plan-level 1st class concept)
  listExecutionPlans: (params?: { project_id?: string; project_key?: string; status?: string }) =>
    http.get<UiExecutionPlan[]>('/execution-plans', { params }).then((r) => r.data),
  getExecutionPlanDetail: (planKey: string) =>
    http.get<UiExecutionPlanDetail>(`/execution-plans/${encodeURIComponent(planKey)}`).then((r) => r.data),
  getExecutionPlanAnalysis: (planKey: string) =>
    http.get(`/execution-plans/${encodeURIComponent(planKey)}/analysis`).then((r) => r.data),
  ingestExecutionPlan: (payload: Record<string, any>) =>
    http.post<UiExecutionPlan>('/ingest/execution-plans', payload).then((r) => r.data),

  // UI Runs (Individual execution records under an Execution Plan)
  listUiRuns: (projectId?: string, versionId?: string, planKey?: string) =>
    http
      .get<UiExecutionRun[]>('/ui-runs', {
        params: { project_id: projectId, version_id: versionId, plan_key: planKey },
      })
      .then((r) => r.data),
  getUiRun: (runId: string) =>
    http.get<UiExecutionRunDetail>(`/ui-runs/${runId}`).then((r) => r.data),
  getUiRunByKey: (runKey: string) =>
    http.get<UiExecutionRunDetail>(`/ui-runs/by-key/${runKey}`).then((r) => r.data),
  ingestUiRun: (payload: Record<string, any>) =>
    http.post<UiExecutionRun>('/ingest/ui-runs', payload).then((r) => r.data),
  simulateLivePlan: (projectKey: string, planKey?: string) =>
    http
      .post<{ run_key: string; plan_key?: string; plan_name: string; status: string; report_route: string }>(
        '/ui-runs/simulate-live',
        null,
        { params: { project_key: projectKey, ...(planKey ? { plan_key: planKey } : {}) } },
      )
      .then((r) => r.data),
  listUiCaseCatalogs: (projectId?: string) =>
    http
      .get<RepoCatalogBundle[]>('/ui-cases/catalog', { params: { project_id: projectId } })
      .then((r) => r.data),
  ingestUiCatalog: (payload: Record<string, any>) =>
    http.post('/ingest/ui-catalog', payload).then((r) => r.data),
  getActionLabels: () =>
    http.get<Record<string, { label: string; kind: string; color: string; bg: string; border: string }>>('/ui-cases/action-labels').then((r) => r.data),
  getLatestCaseReplay: (params: {
    project_id?: string
    repo_key?: string
    case_name: string
    file_path?: string
  }) =>
    http
      .get<{
        found: boolean
        run_key?: string
        report_name?: string
        branch?: string
        env_name?: string
        status?: string
        duration_ms?: number
        executed_at?: string
        failure_message?: string
        player_url?: string
        report_route?: string
      }>('/ui-cases/latest-replay', { params })
      .then((r) => r.data),

  // Dashboard, Metrics & Telemetry
  getDashboardOverview: (projectId?: string, versionId?: string) =>
    http
      .get<DashboardOverview>('/dashboard/overview', {
        params: { project_id: projectId, version_id: versionId },
      })
      .then((r) => r.data),
  listMetricDefinitions: () =>
    http.get<MetricDefinition[]>('/metrics/definitions').then((r) => r.data),
  upsertMetricDefinition: (data: MetricDefinition) =>
    http.post<MetricDefinition>('/metrics/definitions', data).then((r) => r.data),
  recomputeMetrics: (projectId: string) =>
    http.post(`/metrics/recompute/${projectId}`).then((r) => r.data),
  listTelemetryEvents: (params: {
    project_id?: string
    source?: string
    event_name?: string
    limit?: number
  }) => http.get<TelemetryEvent[]>('/telemetry/events', { params }).then((r) => r.data),
  ingestTelemetryEvent: (payload: Record<string, any>) =>
    http.post('/ingest/telemetry/events', payload).then((r) => r.data),
}
