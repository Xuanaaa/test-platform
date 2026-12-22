import type { EvalMetric, MetricStatus } from '../api/evaluation'

export const METRIC_STATUS_META: Record<MetricStatus, { label: string; color: string }> = {
  confirmed: { label: '已确认', color: 'green' },
  provisional: { label: '暂估', color: 'orange' },
  unverified: { label: '待核验', color: 'gold' },
  not_entered: { label: '未进入二轮', color: 'default' },
  na: { label: '无适用样本', color: 'default' },
}

export const BADCASE_CAUSE_LABELS: Record<string, string> = {
  CASE: '上游手工用例问题',
  KNOWLEDGE: '业务知识问题',
  DATA: '测试数据问题',
  ENV: '环境与配置问题',
  MATCH: '历史脚本匹配问题',
  SCRIPT: '脚本生成问题',
  SDK: '执行框架问题',
  HEAL: '自愈问题',
  DIAGNOSIS: '归因及告警问题',
  PRODUCT: '产品问题',
  UNKNOWN: '证据不足或待核验',
}

export const FACT_KIND_LABELS: Record<string, string> = {
  case: '源用例',
  delivery: '交付脚本',
  product: '产品',
  requirement: '核心需求',
  alert: '自动化告警',
  defect: '过程缺陷',
  badcase: 'Badcase 归因',
  workitem: '业务工单',
  dispatch: '任务派发',
  scope: '范围快照',
  problem: '待补问题',
  release: '用例放行',
  attempt: '执行尝试',
  call: '模型/工具调用',
  ledger: '外部台账',
}

export const JOB_STATUS_META: Record<string, { label: string; color: string }> = {
  queued: { label: '排队中', color: 'default' },
  running: { label: '执行中', color: 'processing' },
  succeeded: { label: '已完成', color: 'green' },
  partial: { label: '部分完成', color: 'orange' },
  failed: { label: '失败', color: 'red' },
  canceled: { label: '已取消', color: 'default' },
}

export function formatMetricValue(metric: Pick<EvalMetric, 'status' | 'value' | 'unit'>): string {
  if (metric.status === 'not_entered') return '未进入二轮'
  if (metric.status === 'na') return '无适用样本'
  if (metric.status === 'unverified') return '待核验'
  if (metric.value === null || metric.value === undefined || Number.isNaN(metric.value)) {
    return '待核验'
  }
  const unit = metric.unit || '%'
  return `${Number(metric.value).toFixed(2)}${unit}`
}

export function formatMetricFraction(
  metric: Pick<EvalMetric, 'status' | 'numerator' | 'denominator'>,
): string {
  if (metric.status === 'not_entered') {
    return metric.denominator !== null ? `分母 ${metric.denominator} · 尚未进入二轮` : '尚未进入二轮'
  }
  if (metric.status === 'na') return '适用样本 0'
  if (metric.numerator === null || metric.denominator === null) {
    return metric.denominator !== null ? `待核验 / ${metric.denominator}` : '样本待核验'
  }
  return `${metric.numerator} / ${metric.denominator}`
}

export function formatOptionalInt(val: number | null | undefined, suffix = ''): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '未知'
  return `${Math.round(val).toLocaleString()}${suffix}`
}

export function formatOptionalTokens(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '未知'
  if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(2)}M`
  if (val >= 1_000) return `${(val / 1_000).toFixed(1)}K`
  return String(Math.round(val))
}

export function formatOptionalCost(
  cost: number | null | undefined,
  unknownCount = 0,
): string {
  if (cost === null || cost === undefined || Number.isNaN(cost)) {
    return unknownCount > 0 ? `未知（${unknownCount} 次缺计费依据）` : '未知'
  }
  const base = `¥${Number(cost).toFixed(4)}`
  return unknownCount > 0 ? `${base}（另有 ${unknownCount} 次未知）` : base
}

export function formatOptionalMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return '未知'
  if (ms < 1000) return `${Math.round(ms)}ms`
  return `${(ms / 1000).toFixed(ms >= 10000 ? 1 : 2)}s`
}

export function formatOptionalPct(pct: number | null | undefined): string {
  if (pct === null || pct === undefined || Number.isNaN(pct)) return '未知'
  return `${Number(pct).toFixed(2)}%`
}

export function formatBeijingTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export function buildDrillUrl(params: {
  snapshotId?: string | null
  filterId?: string | null
  code?: string
  bucket?: 'numerator' | 'denominator' | 'complement' | 'pending'
  kind?: string
  status?: string
  cause?: string
  panel?: 'objects' | 'review' | 'jobs'
}): string {
  const qs = new URLSearchParams()
  qs.set('view', 'evaluation')
  if (params.snapshotId) qs.set('snapshot_id', params.snapshotId)
  if (params.filterId) qs.set('filter_id', params.filterId)
  if (params.code) qs.set('code', params.code)
  if (params.bucket) qs.set('bucket', params.bucket)
  if (params.kind) qs.set('kind', params.kind)
  if (params.status) qs.set('status', params.status)
  if (params.cause) qs.set('cause', params.cause)
  if (params.panel) qs.set('panel', params.panel)
  return `/process-records?${qs.toString()}`
}

export function buildBackDashboardUrl(
  snapshotId?: string | null,
  filterId?: string | null,
): string {
  const qs = new URLSearchParams()
  qs.set('view', 'evaluation')
  if (snapshotId) qs.set('snapshot_id', snapshotId)
  if (filterId) qs.set('filter_id', filterId)
  return `/dashboard?${qs.toString()}`
}

const LEGACY_PROCESS_KEYS = [
  'stage',
  'adoption_stage',
  'alert_verdict',
  'found_by',
  'accurate',
  'domain_module',
]

export function shouldUseLegacyProcessView(searchParams: URLSearchParams): boolean {
  const view = searchParams.get('view')
  if (view === 'evaluation') return false
  if (view === 'legacy') return true
  return LEGACY_PROCESS_KEYS.some((k) => Boolean(searchParams.get(k)))
}

export function getExpectedRevision(
  revisionsMap: Record<string, number> | undefined,
  kind: string,
  objectId: string,
  version: number,
  field: string,
): number {
  if (!revisionsMap) return 0
  const key = `${kind}:${objectId}:v${version}:${field}`
  return Number(revisionsMap[key] ?? 0)
}
