import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Button,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popover,
  Segmented,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Tooltip,
  Typography,
  message,
} from 'antd'
import { FilterOutlined, PlusOutlined, SyncOutlined } from '@ant-design/icons'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  evaluationApi,
  type EvalDashboardData,
  type FlattenedWorkitem,
  type QualitySignalItemInput,
} from '../api/evaluation'
import { formatMetricValue, formatOptionalMs } from './evaluationView'
import './EvaluationDashboard.css'

type DashKey = 'perf' | 'cost' | 'usage' | 'gen' | 'exec' | 'biz'

const DASH_LABELS: Record<DashKey, string> = {
  perf: '性能',
  cost: '成本',
  usage: '用量',
  gen: '用例生成',
  exec: '自动化执行',
  biz: '业务结果',
}

const CHART_COLORS = ['#1677ff', '#722ed1', '#13c2c2', '#52c41a', '#faad14', '#ff4d4f']

const TASK_TYPE_COLOR: Record<string, string> = {
  case_gen: 'purple',
  case_exec: 'blue',
  manual_gen: 'green',
}

interface Props {
  projectId?: string
  timeRange?: '24h' | '7d' | '30d' | '90d'
}

interface DrillQuery {
  title: string
  filters?: {
    task_type?: string
    agent?: string
    model?: string
    stage?: string
    cause?: string
    status?: string
    product_id?: string
  }
  open_workitem?: string
}

const fmtTok = (n: number) => {
  if (!n) return '0'
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`
  return String(Math.round(n))
}

const fmtCny = (v: number | null | undefined) =>
  v === null || v === undefined ? '—' : `¥${Number(v).toFixed(2)}`

/* Reusable lightweight interactive SVG Stacked Bar Chart */
const StackedBarChart: React.FC<{
  labels: string[]
  stacks: Array<{ name: string; color: string; values: number[]; drillFilters?: DrillQuery['filters'] }>
  yFmt: (v: number) => string
  onDrill: (q: DrillQuery) => void
  titlePrefix: string
  height?: number
}> = ({ labels, stacks, yFmt, onDrill, titlePrefix, height = 180 }) => {
  const W = 520
  const H = height
  const pad = { t: 10, r: 10, b: 22, l: 46 }
  const cw = W - pad.l - pad.r
  const ch = H - pad.t - pad.b
  const totals = labels.map((_, i) => stacks.reduce((acc, s) => acc + (s.values[i] || 0), 0))
  const maxV = Math.max(...totals, 1) * 1.15
  const slot = cw / Math.max(labels.length, 1)
  const barW = Math.min(36, slot * 0.54)

  return (
    <div className="obs-chart-box">
      <svg viewBox={`0 0 ${W} ${H}`} style={{ height }}>
        {[0, 1, 2, 3, 4].map((i) => {
          const y = pad.t + ch - (ch * i) / 4
          return (
            <g key={i}>
              <line x1={pad.l} y1={y} x2={W - pad.r} y2={y} stroke="#e6eaf0" strokeDasharray="2 3" />
              <text
                x={pad.l - 6}
                y={y + 3}
                textAnchor="end"
                fill="#64748b"
                fontSize={10.5}
                fontFamily="ui-monospace, monospace"
              >
                {yFmt((maxV * i) / 4)}
              </text>
            </g>
          )
        })}
        {labels.map((lbl, i) => (
          <text
            key={lbl + i}
            x={pad.l + slot * i + slot / 2}
            y={H - 5}
            textAnchor="middle"
            fill="#64748b"
            fontSize={10.5}
            fontFamily="ui-monospace, monospace"
          >
            {lbl}
          </text>
        ))}
        {labels.map((lbl, i) => {
          let acc = 0
          const x = pad.l + slot * i + (slot - barW) / 2
          return stacks.map((s, si) => {
            const val = s.values[i] || 0
            const bh = (val / maxV) * ch
            const y = pad.t + ch - ((acc + val) / maxV) * ch
            acc += val
            if (val <= 0) return null
            return (
              <Tooltip
                key={`${i}-${si}`}
                title={`${lbl} · ${s.name}：${yFmt(val)}（点击下钻工单）`}
              >
                <rect
                  className="obs-bar-click"
                  x={x}
                  y={y}
                  width={barW}
                  height={Math.max(bh, 1)}
                  rx={si === stacks.length - 1 ? 3 : 0}
                  fill={s.color}
                  onClick={() =>
                    onDrill({
                      title: `${titlePrefix} · ${s.name} (${lbl})`,
                      filters: s.drillFilters,
                    })
                  }
                />
              </Tooltip>
            )
          })
        })}
      </svg>
    </div>
  )
}

/* Reusable Multi-Line Trend SVG */
const MultiLineChart: React.FC<{
  labels: string[]
  series: Array<{ name: string; color: string; values: number[] }>
  yFmt: (v: number) => string
  onDrill: (q: DrillQuery) => void
  titlePrefix: string
  drillFilters?: DrillQuery['filters']
  height?: number
}> = ({ labels, series, yFmt, onDrill, titlePrefix, drillFilters, height = 176 }) => {
  const W = 480
  const H = height
  const pad = { t: 10, r: 12, b: 22, l: 42 }
  const cw = W - pad.l - pad.r
  const ch = H - pad.t - pad.b
  const allVals = series.flatMap((s) => s.values)
  const maxV = Math.max(...allVals, 100) * 1.05
  const stepX = cw / Math.max(labels.length - 1, 1)

  return (
    <div className="obs-chart-box">
      <svg viewBox={`0 0 ${W} ${H}`} style={{ height }}>
        {[0, 1, 2, 3, 4].map((i) => {
          const y = pad.t + ch - (ch * i) / 4
          return (
            <g key={i}>
              <line x1={pad.l} y1={y} x2={W - pad.r} y2={y} stroke="#e6eaf0" strokeDasharray="2 3" />
              <text
                x={pad.l - 6}
                y={y + 3}
                textAnchor="end"
                fill="#64748b"
                fontSize={10.5}
                fontFamily="ui-monospace, monospace"
              >
                {yFmt((maxV * i) / 4)}
              </text>
            </g>
          )
        })}
        {labels.map((lbl, i) => (
          <text
            key={lbl + i}
            x={pad.l + i * stepX}
            y={H - 5}
            textAnchor="middle"
            fill="#64748b"
            fontSize={10.5}
            fontFamily="ui-monospace, monospace"
          >
            {lbl}
          </text>
        ))}
        {series.map((s) => {
          const pts = s.values.map((v, i) => [pad.l + i * stepX, pad.t + ch - (v / maxV) * ch])
          const d = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ')
          return (
            <g key={s.name}>
              <path d={d} fill="none" stroke={s.color} strokeWidth={2.2} strokeLinejoin="round" />
              {pts.map((p, i) => (
                <Tooltip key={i} title={`${labels[i]} · ${s.name}：${yFmt(s.values[i])}（点击下钻）`}>
                  <circle
                    className="obs-bar-click"
                    cx={p[0]}
                    cy={p[1]}
                    r={3.5}
                    fill={s.color}
                    stroke="#ffffff"
                    strokeWidth={1.4}
                    onClick={() =>
                      onDrill({
                        title: `${titlePrefix} · ${s.name} (${labels[i]})`,
                        filters: drillFilters,
                      })
                    }
                  />
                </Tooltip>
              ))}
            </g>
          )
        })}
      </svg>
    </div>
  )
}

/* Reusable Donut Chart */
const DonutChart: React.FC<{
  items: Array<{ label: string; value: number; color: string; drill?: DrillQuery }>
  topText: string
  subText: string
  onDrill: (q: DrillQuery) => void
}> = ({ items, topText, subText, onDrill }) => {
  const total = items.reduce((a, b) => a + b.value, 0) || 1
  const r = 41
  const cx = 56
  const cy = 56
  const circ = 2 * Math.PI * r
  let off = 0

  return (
    <svg width={112} height={112} viewBox="0 0 112 112" style={{ flexShrink: 0 }}>
      <circle cx={cx} cy={cy} r={r} fill="none" stroke="#f1f5f9" strokeWidth={14} />
      {items.map((it) => {
        const len = (it.value / total) * circ
        const dashOff = -off
        off += len
        return (
          <Tooltip key={it.label} title={`${it.label}：${it.value}（点击下钻）`}>
            <circle
              className="obs-bar-click"
              cx={cx}
              cy={cy}
              r={r}
              fill="none"
              stroke={it.color}
              strokeWidth={14}
              strokeDasharray={`${len.toFixed(2)} ${(circ - len).toFixed(2)}`}
              strokeDashoffset={dashOff.toFixed(2)}
              transform={`rotate(-90 ${cx} ${cy})`}
              onClick={() => it.drill && onDrill(it.drill)}
            />
          </Tooltip>
        )
      })}
      <text
        x={cx}
        y={cy - 1}
        textAnchor="middle"
        fontSize={13}
        fontWeight={700}
        fontFamily="ui-monospace, monospace"
        fill="#0f172a"
      >
        {topText}
      </text>
      <text x={cx} y={cy + 13} textAnchor="middle" fontSize={10} fill="#64748b">
        {subText}
      </text>
    </svg>
  )
}

export const EvaluationDashboard: React.FC<Props> = ({ projectId, timeRange = '7d' }) => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialDash = (searchParams.get('dash') as DashKey) || 'perf'
  const [activeDash, setActiveDash] = useState<DashKey>(
    DASH_LABELS[initialDash] ? initialDash : 'perf',
  )
  const [data, setData] = useState<EvalDashboardData | null>(null)
  const [loading, setLoading] = useState(false)
  const [agentFilter, setAgentFilter] = useState<string>('all')
  const [envFilter, setEnvFilter] = useState<string>('all')
  const [filterOpen, setFilterOpen] = useState(false)
  const [perfStageView, setPerfStageView] = useState<'trend' | 'share'>('trend')
  const [showStageSchema, setShowStageSchema] = useState(false)
  const [costGroup, setCostGroup] = useState<'agent' | 'model'>('agent')
  const [usageMetric, setUsageMetric] = useState<'calls' | 'tokens'>('calls')

  // Generic Unified Signal Supplement Modal
  const [supplementOpen, setSupplementOpen] = useState(false)
  const [supplementType, setSupplementType] = useState<
    'feishu_tag_recall' | 'manual_gen_adoption' | 'stage_timing' | 'workitem_dialogue'
  >('feishu_tag_recall')
  const [submittingSupplement, setSubmittingSupplement] = useState(false)
  const [supplementForm] = Form.useForm()

  const loadDashboard = useCallback(async () => {
    if (!projectId) return
    setLoading(true)
    try {
      const res = await evaluationApi.getDashboard({
        project_id: projectId,
        window: timeRange,
        agent: agentFilter !== 'all' ? agentFilter : undefined,
        env: envFilter !== 'all' ? envFilter : undefined,
      })
      setData(res)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载效能观测看板失败')
    } finally {
      setLoading(false)
    }
  }, [projectId, timeRange, agentFilter, envFilter])

  useEffect(() => {
    loadDashboard()
  }, [loadDashboard])

  const switchDash = (k: DashKey) => {
    setActiveDash(k)
    const next = new URLSearchParams(searchParams)
    next.set('dash', k)
    setSearchParams(next, { replace: true })
  }

  /* Universal Chart / KPI / Row Drill-Down -> Flattened AgentOps Workitems */
  const drillTo = (q: DrillQuery) => {
    const qs = new URLSearchParams()
    qs.set('view', 'evaluation')
    qs.set('from_dash', activeDash)
    qs.set('drill_title', q.title)
    if (data?.snapshot_id) qs.set('snapshot_id', data.snapshot_id)
    if (q.open_workitem) qs.set('open_workitem', q.open_workitem)
    const f = q.filters || {}
    if (f.task_type) qs.set('task_type', f.task_type)
    if (f.agent) qs.set('agent', f.agent)
    if (f.model) qs.set('model', f.model)
    if (f.stage) qs.set('stage', f.stage)
    if (f.cause) qs.set('cause', f.cause)
    if (f.status) qs.set('status', f.status)
    if (f.product_id) qs.set('product_id', f.product_id)
    navigate(`/process-records?${qs.toString()}`)
  }

  const obs = data?.observability
  const metricsByCode = useMemo(() => {
    const map: Record<string, any> = {}
    for (const m of data?.metrics || []) map[m.code] = m
    return map
  }, [data])

  const activeFilterCount = (agentFilter !== 'all' ? 1 : 0) + (envFilter !== 'all' ? 1 : 0)

  const handleSubmitSupplement = async () => {
    if (!projectId) return
    try {
      const vals = await supplementForm.validateFields()
      setSubmittingSupplement(true)
      let signal: QualitySignalItemInput
      if (supplementType === 'feishu_tag_recall') {
        signal = {
          signal_type: 'metric_supplement',
          source: 'manual_supplement',
          operator: vals.operator || 'qa-lead',
          payload: {
            metric_type: 'feishu_tag_recall',
            product_id: vals.product_id || 'prod-mall',
            product_name: vals.product_name || '商城交易中心',
            version_name: vals.version_name || 'v2.4.0',
            tag_name: '自动化拦截',
            total_process_defects: vals.total_process_defects,
            auto_intercepted_defects: vals.auto_intercepted_defects,
          },
        }
      } else if (supplementType === 'manual_gen_adoption') {
        signal = {
          signal_type: 'metric_supplement',
          source: 'manual_supplement',
          workitem_id: vals.workitem_id || '',
          operator: vals.operator || 'qa-lead',
          payload: {
            metric_type: 'manual_gen_adoption',
            product_id: vals.product_id || 'prod-mall',
            generated_cases: vals.generated_cases,
            adopted_cases: vals.adopted_cases,
            traced_cases: vals.traced_cases ?? vals.generated_cases,
          },
        }
      } else if (supplementType === 'stage_timing') {
        signal = {
          signal_type: 'stage_timing',
          source: 'manual_supplement',
          workitem_id: vals.workitem_id || 'AW-CUSTOM-001',
          operator: vals.operator || 'qa-lead',
          payload: {
            agent: vals.agent || 'ui-exec-agent',
            stages: [
              {
                stage_key: vals.stage_key,
                stage_label: vals.stage_label,
                start_ms: 0,
                duration_ms: vals.duration_ms,
              },
            ],
          },
        }
      } else {
        signal = {
          signal_type: 'workitem_dialogue',
          source: 'agentops_dialogue',
          workitem_id: vals.workitem_id,
          operator: vals.operator || 'qa-lead',
          payload: {
            summary: vals.summary,
            modified_cases: vals.case_id
              ? [
                  {
                    case_id: vals.case_id,
                    merged: vals.merged === 'yes',
                    data_changes: vals.data_change ? [vals.data_change] : [],
                  },
                ]
              : [],
          },
        }
      }

      await evaluationApi.ingestSignals(projectId, {
        eval_mode: vals.eval_mode || 'code',
        auto_evaluate: true,
        signals: [signal],
      })
      message.success('已写入质量表并完成自动评估，看板数据已刷新')
      setSupplementOpen(false)
      supplementForm.resetFields()
      loadDashboard()
    } catch (err: any) {
      if (err?.errorFields) return
      message.error(err?.response?.data?.detail || '上报失败')
    } finally {
      setSubmittingSupplement(false)
    }
  }

  const handleQuickRecompute = async () => {
    if (!projectId) return
    try {
      await evaluationApi.createJob(projectId, { mode: 'recompute' })
      message.success('已触发评估器重算并发布最新快照')
      loadDashboard()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '重算失败')
    }
  }

  const dates = obs?.date_labels || []
  const agents = obs?.perf.by_agent || []
  const models = obs?.perf.by_model || []
  const stages = obs?.perf.stages || []
  const slowWorkitems = obs?.perf.slow_workitems || []

  const filterPopoverContent = (
    <div style={{ width: 260, display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Typography.Text strong style={{ fontSize: 13 }}>
          更多筛选条件
        </Typography.Text>
        <Button
          type="link"
          size="small"
          onClick={() => {
            setAgentFilter('all')
            setEnvFilter('all')
          }}
        >
          重置
        </Button>
      </div>
      <div>
        <div style={{ fontSize: 12, color: '#64748b', marginBottom: 4 }}>所属 Agent</div>
        <Select
          style={{ width: '100%' }}
          value={agentFilter}
          onChange={setAgentFilter}
          options={[
            { value: 'all', label: '全部 Agent' },
            ...agents.map((a) => ({
              value: a.agent_key,
              label: `${a.agent_name}（${a.role}）`,
            })),
          ]}
        />
      </div>
      <div>
        <div style={{ fontSize: 12, color: '#64748b', marginBottom: 4 }}>执行环境</div>
        <Select
          style={{ width: '100%' }}
          value={envFilter}
          onChange={setEnvFilter}
          options={[
            { value: 'all', label: '全部环境' },
            { value: 'staging', label: 'staging' },
            { value: 'test', label: 'test' },
          ]}
        />
      </div>
      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <Button type="primary" size="small" onClick={() => setFilterOpen(false)}>
          确定
        </Button>
      </div>
    </div>
  )

  return (
    <Spin spinning={loading}>
      <div className="obs-wrap">
        {/* Clean Single-Row Dashboard Bar (NO 拓展看板 button — added in code) */}
        <div className="obs-dash-bar">
          <div className="obs-dash-groups" role="tablist">
            <span className="obs-grp-cap">基础观测</span>
            {(['perf', 'cost', 'usage'] as DashKey[]).map((k) => (
              <button
                key={k}
                className={`obs-tab-btn ${activeDash === k ? 'active' : ''}`}
                onClick={() => switchDash(k)}
              >
                {DASH_LABELS[k]}
              </button>
            ))}
            <span className="obs-grp-divider" />
            <span className="obs-grp-cap">质量效能工具度量</span>
            {(['gen', 'exec'] as DashKey[]).map((k) => (
              <button
                key={k}
                className={`obs-tab-btn ${activeDash === k ? 'active' : ''}`}
                onClick={() => switchDash(k)}
              >
                {DASH_LABELS[k]}
              </button>
            ))}
            <span className="obs-grp-divider" />
            <button
              className={`obs-tab-btn ${activeDash === 'biz' ? 'active' : ''}`}
              onClick={() => switchDash('biz')}
            >
              {DASH_LABELS.biz}
            </button>
          </div>

          <Space size={8}>
            <Popover
              open={filterOpen}
              onOpenChange={setFilterOpen}
              content={filterPopoverContent}
              trigger="click"
              placement="bottomRight"
            >
              <Button size="small" icon={<FilterOutlined />}>
                筛选{activeFilterCount > 0 ? ` (${activeFilterCount})` : ''}
              </Button>
            </Popover>
            <Button
              size="small"
              icon={<PlusOutlined />}
              onClick={() => setSupplementOpen(true)}
            >
              补充上报指标
            </Button>
            <Button size="small" icon={<SyncOutlined />} onClick={handleQuickRecompute}>
              重算快照
            </Button>
          </Space>
        </div>

        {/* Active Filter Chips */}
        {activeFilterCount > 0 && (
          <Space size={8} wrap>
            <Typography.Text type="secondary" style={{ fontSize: 12.5 }}>
              已启用筛选：
            </Typography.Text>
            {agentFilter !== 'all' && (
              <Tag color="blue" closable onClose={() => setAgentFilter('all')}>
                Agent: {agents.find((a) => a.agent_key === agentFilter)?.agent_name || agentFilter}
              </Tag>
            )}
            {envFilter !== 'all' && (
              <Tag color="blue" closable onClose={() => setEnvFilter('all')}>
                环境: {envFilter}
              </Tag>
            )}
            <Button
              type="link"
              size="small"
              onClick={() => {
                setAgentFilter('all')
                setEnvFilter('all')
              }}
            >
              清空
            </Button>
          </Space>
        )}

        {/* ==================== 1. 性能看板 ==================== */}
        {activeDash === 'perf' && (
          <>
            <div className="obs-kpi-grid">
              <div
                className="obs-card obs-kpi-card"
                onClick={() => drillTo({ title: '端到端执行耗时 P95 工单' })}
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">端到端执行 P95</span>
                  <Tag color="green" style={{ margin: 0 }}>
                    实时评估
                  </Tag>
                </div>
                <div className="obs-kpi-val">{formatOptionalMs(obs?.perf.p95_ms)}</div>
                <div className="obs-kpi-foot">
                  <span>
                    P50 {formatOptionalMs(obs?.perf.p50_ms)} · P99 {formatOptionalMs(obs?.perf.p99_ms)}
                  </span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: `首要瓶颈环节 · ${obs?.perf.top_stage?.stage_label || '全部'}`,
                    filters: obs?.perf.top_stage ? { stage: obs.perf.top_stage.stage_key } : undefined,
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">首要瓶颈环节(动态)</span>
                  <Tag color="orange" style={{ margin: 0 }}>
                    {obs?.perf.top_stage ? `占 ${Math.round(obs.perf.top_stage.share * 100)}%` : '待上报'}
                  </Tag>
                </div>
                <div className="obs-kpi-val" style={{ fontSize: 17, paddingTop: 4 }}>
                  {obs?.perf.top_stage?.stage_label || '暂无环节数据'}
                </div>
                <div className="obs-kpi-foot">
                  <span>按上报 stage 动态聚合</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: 'AutoCase 生成 Agent 工单',
                    filters: { agent: 'autocase-agent', task_type: 'case_gen' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">最慢业务 Agent P95</span>
                  <Tag color="blue" style={{ margin: 0 }}>
                    Agent
                  </Tag>
                </div>
                <div className="obs-kpi-val">
                  {formatOptionalMs(
                    Math.max(0, ...agents.filter((a) => a.role !== '评测').map((a) => a.p95_ms)) || null,
                  )}
                </div>
                <div className="obs-kpi-foot">
                  <span>按业务 / 评测 Agent 独立统计</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '异常与拦截工单明细',
                    filters: { status: 'failed' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">超时 / 异常率</span>
                  <Tag color="orange" style={{ margin: 0 }}>
                    关注
                  </Tag>
                </div>
                <div className="obs-kpi-val">{(obs?.perf.timeout_error_rate ?? 0).toFixed(2)}%</div>
                <div className="obs-kpi-foot">
                  <span>异常/拦截工单 {obs?.perf.failed_workitems ?? 0} 个</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>
            </div>

            <div className="obs-grid-2">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">
                      执行环节耗时拆解 <Tag style={{ margin: 0 }}>示例 Case · 接口动态适配</Tag>
                    </div>
                    <div className="obs-card-desc">
                      不写死环节名，按后端上报 stages 自动渲染，点击柱段下钻工单
                    </div>
                  </div>
                  <Space size={6}>
                    <Segmented
                      size="small"
                      value={perfStageView}
                      onChange={(v) => setPerfStageView(v as any)}
                      options={[
                        { label: '堆叠', value: 'trend' },
                        { label: '排行', value: 'share' },
                      ]}
                    />
                    <Button
                      type="link"
                      size="small"
                      onClick={() => setShowStageSchema((v) => !v)}
                    >
                      {showStageSchema ? '收起接口' : '查看接口'}
                    </Button>
                  </Space>
                </div>

                {stages.length === 0 ? (
                  <Empty description="暂无执行环节耗时数据，可通过「补充上报指标」上报自定义 stage" />
                ) : perfStageView === 'trend' ? (
                  <>
                    <div className="obs-legend">
                      {stages.map((s, idx) => (
                        <span key={s.stage_key} className="obs-legend-item">
                          <span
                            className="obs-legend-dot"
                            style={{ background: CHART_COLORS[idx % CHART_COLORS.length] }}
                          />
                          {s.stage_label}
                        </span>
                      ))}
                    </div>
                    <StackedBarChart
                      labels={dates}
                      stacks={stages.map((s, idx) => ({
                        name: s.stage_label,
                        color: CHART_COLORS[idx % CHART_COLORS.length],
                        values: s.daily_sec,
                        drillFilters: { stage: s.stage_key },
                      }))}
                      yFmt={(v) => `${v.toFixed(0)}s`}
                      onDrill={drillTo}
                      titlePrefix="执行环节耗时"
                    />
                  </>
                ) : (
                  <div className="obs-bar-list">
                    {stages.map((s, idx) => {
                      const maxShare = Math.max(...stages.map((x) => x.share), 0.01)
                      return (
                        <div
                          key={s.stage_key}
                          className="obs-drillable"
                          onClick={() =>
                            drillTo({
                              title: `执行环节下钻 · ${s.stage_label}`,
                              filters: { stage: s.stage_key },
                            })
                          }
                        >
                          <div className="obs-bar-top">
                            <span className="obs-bar-name">
                              <span
                                className="obs-legend-dot"
                                style={{ background: CHART_COLORS[idx % CHART_COLORS.length] }}
                              />
                              {s.stage_label}
                            </span>
                            <span className="obs-bar-stat">
                              P95 {formatOptionalMs(s.p95_ms)}
                              <span>占 {Math.round(s.share * 100)}%</span>
                            </span>
                          </div>
                          <div className="obs-bar-track">
                            <div
                              className="obs-bar-fill"
                              style={{
                                width: `${(s.share / maxShare) * 100}%`,
                                background: CHART_COLORS[idx % CHART_COLORS.length],
                              }}
                            />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )}

                {showStageSchema && (
                  <div className="obs-schema-box">
                    {`// 通用执行环节耗时查询 & 上报接口契约（公司按需自定义任意 stage_key）
GET  /api/v1/evaluations/perf/stages?project_id=${projectId || '<id>'}&window=${timeRange}
POST /api/v1/evaluations/signals/ingest
     { signal_type: "stage_timing", payload: { stages: [{ stage_key, stage_label, start_ms, duration_ms }] } }`}
                  </div>
                )}
              </div>

              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">各 Agent 端到端性能对比</div>
                    <div className="obs-card-desc">
                      区分业务 Agent 与评测 Agent，点击任一 Agent 下钻其工单
                    </div>
                  </div>
                </div>
                <div className="obs-legend">
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#13c2c2' }} />
                    P50
                  </span>
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#1677ff' }} />
                    P50–P95
                  </span>
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#ff4d4f', opacity: 0.45 }} />
                    P95–P99
                  </span>
                </div>
                <div className="obs-bar-list">
                  {agents.map((a) => {
                    const maxP99 = Math.max(...agents.map((x) => x.p99_ms || x.p95_ms || 1), 1)
                    return (
                      <div
                        key={a.agent_key}
                        className="obs-drillable"
                        onClick={() =>
                          drillTo({
                            title: `Agent 性能下钻 · ${a.agent_name}`,
                            filters: { agent: a.agent_key },
                          })
                        }
                      >
                        <div className="obs-bar-top">
                          <span className="obs-bar-name">
                            {a.agent_name.replace(' Agent', '')}
                            <Tag color={a.role === '评测' ? 'purple' : 'blue'} style={{ margin: 0 }}>
                              {a.role}
                            </Tag>
                          </span>
                          <span className="obs-bar-stat">
                            P95 {formatOptionalMs(a.p95_ms)}
                            <span>P50 {formatOptionalMs(a.p50_ms)}</span>
                          </span>
                        </div>
                        <div className="obs-bar-track">
                          <div
                            className="obs-bar-seg"
                            style={{ width: `${(a.p50_ms / maxP99) * 100}%`, background: '#13c2c2' }}
                          />
                          <div
                            className="obs-bar-seg"
                            style={{
                              width: `${(Math.max(0, a.p95_ms - a.p50_ms) / maxP99) * 100}%`,
                              background: '#1677ff',
                            }}
                          />
                          <div
                            className="obs-bar-seg"
                            style={{
                              width: `${(Math.max(0, a.p99_ms - a.p95_ms) / maxP99) * 100}%`,
                              background: '#ff4d4f',
                              opacity: 0.45,
                            }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            </div>

            <div className="obs-grid-2">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">主力模型响应延迟对比（Top {models.length}）</div>
                    <div className="obs-card-desc">聚焦实际调用的 2–3 个主力模型响应差异（点击下钻）</div>
                  </div>
                </div>
                <div className="obs-bar-list">
                  {models.map((m, idx) => {
                    const maxM = Math.max(...models.map((x) => x.p95_ms), 1)
                    return (
                      <div
                        key={m.model}
                        className="obs-drillable"
                        onClick={() =>
                          drillTo({
                            title: `模型延迟下钻 · ${m.model}`,
                            filters: { model: m.model },
                          })
                        }
                      >
                        <div className="obs-bar-top">
                          <span className="obs-bar-name obs-mono">{m.model}</span>
                          <span className="obs-bar-stat">
                            P95 {formatOptionalMs(m.p95_ms)}
                            <span>TTFT {formatOptionalMs(m.ttft_ms)}</span>
                          </span>
                        </div>
                        <div className="obs-bar-track">
                          <div
                            className="obs-bar-fill"
                            style={{
                              width: `${(m.p95_ms / maxM) * 100}%`,
                              background: CHART_COLORS[idx % CHART_COLORS.length],
                            }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>

              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">慢执行工单排行（点击直达工单详情与耗时瀑布）</div>
                    <div className="obs-card-desc">直接查看 AgentOps 慢工单的首要卡点与评估结论</div>
                  </div>
                </div>
                <Table<FlattenedWorkitem>
                  size="small"
                  rowKey="workitem_id"
                  pagination={false}
                  dataSource={slowWorkitems}
                  onRow={(r) => ({
                    style: { cursor: 'pointer' },
                    onClick: () =>
                      drillTo({
                        title: `直达工单 · ${r.workitem_id}`,
                        open_workitem: r.workitem_id,
                      }),
                  })}
                  columns={[
                    {
                      title: '工单号',
                      dataIndex: 'workitem_id',
                      render: (v) => (
                        <span className="obs-mono" style={{ color: '#1677ff', fontWeight: 600 }}>
                          {v}
                        </span>
                      ),
                    },
                    {
                      title: '任务类型',
                      dataIndex: 'task_type_label',
                      render: (v, r) => (
                        <Tag color={TASK_TYPE_COLOR[r.task_type] || 'default'} style={{ margin: 0 }}>
                          {v}
                        </Tag>
                      ),
                    },
                    {
                      title: '首要环节',
                      dataIndex: 'stage_label',
                      render: (v) => <span style={{ color: '#d46b08' }}>{v}</span>,
                    },
                    {
                      title: '总耗时',
                      dataIndex: 'duration_ms',
                      align: 'right',
                      render: (v) => <strong className="obs-mono">{formatOptionalMs(v)}</strong>,
                    },
                  ]}
                />
              </div>
            </div>
          </>
        )}

        {/* ==================== 2. 成本看板 ==================== */}
        {activeDash === 'cost' && (
          <>
            <div className="obs-kpi-grid">
              <div
                className="obs-card obs-kpi-card"
                onClick={() => drillTo({ title: '周期总费用对应工单' })}
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">周期总费用</span>
                  <Tag color="green" style={{ margin: 0 }}>
                    去重核算
                  </Tag>
                </div>
                <div className="obs-kpi-val">{fmtCny(obs?.cost.total_cost)}</div>
                <div className="obs-kpi-foot">
                  <span>已确认 / 参考单价汇总</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() => drillTo({ title: '业务 Agent 费用工单' })}
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">业务 Agent 成本</span>
                  <Tag color="blue" style={{ margin: 0 }}>
                    {obs?.cost.business_share_pct ?? 0}%
                  </Tag>
                </div>
                <div className="obs-kpi-val">{fmtCny(obs?.cost.business_cost)}</div>
                <div className="obs-kpi-foot">
                  <span>生成 + 执行 + 排查 + 手工用例</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '评测裁判 Agent 独立分账',
                    filters: { agent: 'evaluator-judge-agent' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">评测 Agent 成本</span>
                  <Tag color="purple" style={{ margin: 0 }}>
                    独立分账
                  </Tag>
                </div>
                <div className="obs-kpi-val">{fmtCny(obs?.cost.evaluator_cost)}</div>
                <div className="obs-kpi-foot">
                  <span>只读评测不混入业务成本</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '用例生成合入工单明细',
                    filters: { task_type: 'case_gen' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">单条合入用例成本</span>
                  <Tag color="green" style={{ margin: 0 }}>
                    防失真
                  </Tag>
                </div>
                <div className="obs-kpi-val">{fmtCny(obs?.cost.unit_merged_cost)}</div>
                <div className="obs-kpi-foot">
                  <span>业务费用 ÷ 实际合入数</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>
            </div>

            <div className="obs-grid-1">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">每日成本堆叠趋势（点击柱段下钻 AgentOps 工单）</div>
                    <div className="obs-card-desc">默认按各 Agent 拆分，可切换查看主力模型费用</div>
                  </div>
                  <Segmented
                    size="small"
                    value={costGroup}
                    onChange={(v) => setCostGroup(v as any)}
                    options={[
                      { label: '按 Agent', value: 'agent' },
                      { label: '按主力模型', value: 'model' },
                    ]}
                  />
                </div>
                <div className="obs-legend">
                  {(costGroup === 'agent' ? agents : models).map((item: any, idx) => (
                    <span key={item.agent_key || item.model} className="obs-legend-item">
                      <span
                        className="obs-legend-dot"
                        style={{ background: CHART_COLORS[idx % CHART_COLORS.length] }}
                      />
                      {item.agent_name ? item.agent_name.replace(' Agent', '') : item.model}
                    </span>
                  ))}
                </div>
                <StackedBarChart
                  labels={dates}
                  stacks={
                    costGroup === 'agent'
                      ? agents.map((a, idx) => ({
                          name: a.agent_name.replace(' Agent', ''),
                          color: CHART_COLORS[idx % CHART_COLORS.length],
                          values: a.daily_cost,
                          drillFilters: { agent: a.agent_key },
                        }))
                      : models.map((m, idx) => ({
                          name: m.model,
                          color: CHART_COLORS[idx % CHART_COLORS.length],
                          values: m.daily_cost,
                          drillFilters: { model: m.model },
                        }))
                  }
                  yFmt={(v) => `¥${v.toFixed(1)}`}
                  onDrill={drillTo}
                  titlePrefix="成本趋势下钻"
                />
              </div>
            </div>

            <div className="obs-grid-2">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">各 Agent 成本占比</div>
                    <div className="obs-card-desc">点击环形或行项直达对应 Agent 工单</div>
                  </div>
                </div>
                <div className="obs-donut-wrap">
                  <DonutChart
                    items={agents.map((a, idx) => ({
                      label: a.agent_name.replace(' Agent', ''),
                      value: a.cost,
                      color: CHART_COLORS[idx % CHART_COLORS.length],
                      drill: { title: `Agent 成本 · ${a.agent_name}`, filters: { agent: a.agent_key } },
                    }))}
                    topText={fmtCny(obs?.cost.total_cost)}
                    subText="总计费用"
                    onDrill={drillTo}
                  />
                  <div className="obs-donut-list">
                    {agents.map((a, idx) => {
                      const pct = obs?.cost.total_cost
                        ? Math.round((a.cost / obs.cost.total_cost) * 100)
                        : 0
                      return (
                        <div
                          key={a.agent_key}
                          className="obs-donut-row obs-drillable"
                          onClick={() =>
                            drillTo({
                              title: `Agent 成本 · ${a.agent_name}`,
                              filters: { agent: a.agent_key },
                            })
                          }
                        >
                          <span className="obs-bar-name">
                            <span
                              className="obs-legend-dot"
                              style={{ background: CHART_COLORS[idx % CHART_COLORS.length] }}
                            />
                            {a.agent_name.replace(' Agent', '')}
                          </span>
                          <span className="obs-bar-stat">
                            {fmtCny(a.cost)}
                            <span>{pct}%</span>
                          </span>
                        </div>
                      )
                    })}
                  </div>
                </div>
              </div>

              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">主力模型费用账本</div>
                    <div className="obs-card-desc">按 (provider + request_id) 去重核算，标明单价口径</div>
                  </div>
                </div>
                <div className="obs-bar-list">
                  {models.map((m, idx) => {
                    const maxMC = Math.max(...models.map((x) => x.cost), 0.01)
                    return (
                      <div
                        key={m.model}
                        className="obs-drillable"
                        onClick={() =>
                          drillTo({
                            title: `模型费用 · ${m.model}`,
                            filters: { model: m.model },
                          })
                        }
                      >
                        <div className="obs-bar-top">
                          <span className="obs-bar-name">
                            <span className="obs-mono">{m.model}</span>
                            <Tag style={{ margin: 0 }}>{m.pricing_status}</Tag>
                          </span>
                          <span className="obs-bar-stat">
                            {fmtCny(m.cost)}
                            <span>{fmtTok(m.input_tokens + m.output_tokens)} tok</span>
                          </span>
                        </div>
                        <div className="obs-bar-track">
                          <div
                            className="obs-bar-fill"
                            style={{
                              width: `${(m.cost / maxMC) * 100}%`,
                              background: CHART_COLORS[idx % CHART_COLORS.length],
                            }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            </div>
          </>
        )}

        {/* ==================== 3. 用量看板 ==================== */}
        {activeDash === 'usage' && (
          <>
            <div className="obs-kpi-grid">
              <div
                className="obs-card obs-kpi-card"
                onClick={() => drillTo({ title: 'AgentOps 全部执行工单' })}
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">Agent 工单执行数</span>
                  <Tag color="blue" style={{ margin: 0 }}>
                    工单
                  </Tag>
                </div>
                <div className="obs-kpi-val">{obs?.usage.total_runs ?? 0}</div>
                <div className="obs-kpi-foot">
                  <span>覆盖生成 / 执行 / 排查 / 手工用例</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() => drillTo({ title: 'LLM 调用关联工单' })}
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">LLM 调用量</span>
                  <Tag color="purple" style={{ margin: 0 }}>
                    {models.length} 模型
                  </Tag>
                </div>
                <div className="obs-kpi-val">{(obs?.usage.total_llm_calls ?? 0).toLocaleString()}</div>
                <div className="obs-kpi-foot">
                  <span>工具调用 {obs?.usage.total_tool_calls ?? 0} 次</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() => drillTo({ title: 'Token 消耗关联工单' })}
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">Token 总消耗</span>
                  <Tag style={{ margin: 0 }}>入 / 出</Tag>
                </div>
                <div className="obs-kpi-val">{fmtTok(obs?.usage.total_tokens ?? 0)}</div>
                <div className="obs-kpi-foot">
                  <span>
                    入 {fmtTok(obs?.usage.input_tokens ?? 0)} · 出 {fmtTok(obs?.usage.output_tokens ?? 0)}
                  </span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() => drillTo({ title: '异常工单明细', filters: { status: 'failed' } })}
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">调用异常率</span>
                  <Tag color="green" style={{ margin: 0 }}>
                    健康
                  </Tag>
                </div>
                <div className="obs-kpi-val">{(obs?.usage.error_rate ?? 0).toFixed(2)}%</div>
                <div className="obs-kpi-foot">
                  <span>网关超时与失败占比</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>
            </div>

            <div className="obs-grid-1">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">各 Agent 每日调用量趋势（点击柱段下钻工单）</div>
                    <div className="obs-card-desc">聚焦各业务与评测 Agent 活跃度</div>
                  </div>
                  <Segmented
                    size="small"
                    value={usageMetric}
                    onChange={(v) => setUsageMetric(v as any)}
                    options={[
                      { label: '调用次数', value: 'calls' },
                      { label: 'Token (M)', value: 'tokens' },
                    ]}
                  />
                </div>
                <div className="obs-legend">
                  {agents.map((a, idx) => (
                    <span key={a.agent_key} className="obs-legend-item">
                      <span
                        className="obs-legend-dot"
                        style={{ background: CHART_COLORS[idx % CHART_COLORS.length] }}
                      />
                      {a.agent_name.replace(' Agent', '')}
                    </span>
                  ))}
                </div>
                <StackedBarChart
                  labels={dates}
                  stacks={agents.map((a, idx) => ({
                    name: a.agent_name.replace(' Agent', ''),
                    color: CHART_COLORS[idx % CHART_COLORS.length],
                    values: usageMetric === 'calls' ? a.daily_calls : a.daily_tokens_m,
                    drillFilters: { agent: a.agent_key },
                  }))}
                  yFmt={(v) => (usageMetric === 'calls' ? String(Math.round(v)) : `${v.toFixed(1)}M`)}
                  onDrill={drillTo}
                  titlePrefix="Agent 用量下钻"
                />
              </div>
            </div>

            <div className="obs-grid-2">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">各 Agent 调用量排行</div>
                    <div className="obs-card-desc">点击行查看对应 Agent 的工单明细</div>
                  </div>
                </div>
                <div className="obs-bar-list">
                  {agents.map((a, idx) => {
                    const maxC = Math.max(...agents.map((x) => x.llm_calls), 1)
                    return (
                      <div
                        key={a.agent_key}
                        className="obs-drillable"
                        onClick={() =>
                          drillTo({
                            title: `Agent 用量 · ${a.agent_name}`,
                            filters: { agent: a.agent_key },
                          })
                        }
                      >
                        <div className="obs-bar-top">
                          <span className="obs-bar-name">
                            {a.agent_name.replace(' Agent', '')}
                            <Tag color={a.role === '评测' ? 'purple' : 'blue'} style={{ margin: 0 }}>
                              {a.role}
                            </Tag>
                          </span>
                          <span className="obs-bar-stat">
                            {a.llm_calls.toLocaleString()} 次
                            <span>{fmtTok(a.input_tokens + a.output_tokens)}</span>
                          </span>
                        </div>
                        <div className="obs-bar-track">
                          <div
                            className="obs-bar-fill"
                            style={{
                              width: `${(a.llm_calls / maxC) * 100}%`,
                              background: CHART_COLORS[idx % CHART_COLORS.length],
                            }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>

              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">主力模型调用与 Token 构成</div>
                    <div className="obs-card-desc">仅统计实际调用模型</div>
                  </div>
                </div>
                <div className="obs-bar-list">
                  {models.map((m, idx) => {
                    const maxMC = Math.max(...models.map((x) => x.calls), 1)
                    return (
                      <div
                        key={m.model}
                        className="obs-drillable"
                        onClick={() =>
                          drillTo({
                            title: `模型用量 · ${m.model}`,
                            filters: { model: m.model },
                          })
                        }
                      >
                        <div className="obs-bar-top">
                          <span className="obs-bar-name obs-mono">{m.model}</span>
                          <span className="obs-bar-stat">
                            {m.calls.toLocaleString()} 次
                            <span>
                              入 {fmtTok(m.input_tokens)} / 出 {fmtTok(m.output_tokens)}
                            </span>
                          </span>
                        </div>
                        <div className="obs-bar-track">
                          <div
                            className="obs-bar-fill"
                            style={{
                              width: `${(m.calls / maxMC) * 100}%`,
                              background: CHART_COLORS[idx % CHART_COLORS.length],
                            }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            </div>
          </>
        )}

        {/* ==================== 4. 用例生成效果（质量效能工具度量） ==================== */}
        {activeDash === 'gen' && (
          <>
            <div className="obs-info-banner">
              <Space size={10} wrap>
                <span>评估器汇总口径（基于 AgentOps 用例生成工单）：</span>
                <span>
                  原始手工用例 <strong>{data?.generation.original ?? 0}</strong>
                </span>
                <span>
                  排除 <strong>{data?.generation.excluded ?? 0}</strong>
                </span>
                <strong style={{ color: '#1677ff' }}>
                  统一分母 N {data?.generation.in_scope ?? 0}
                </strong>
              </Space>
              <Tag color="green" style={{ margin: 0 }}>
                冻结快照 · 自动评估
              </Tag>
            </div>

            <div className="obs-kpi-grid">
              {[
                { code: 'first_pass', label: '首次运行通过率 (R1)', tag: 'R1' },
                { code: 'second_pass', label: '二次运行通过率 (≤R2)', tag: '≤R2' },
                { code: 'conversion', label: '自动化转化率', tag: '转化' },
                { code: 'case_accuracy', label: '用例准确率', tag: '复核' },
              ].map((item) => {
                const m = metricsByCode[item.code]
                return (
                  <div
                    key={item.code}
                    className="obs-card obs-kpi-card"
                    onClick={() =>
                      drillTo({
                        title: `用例生成下钻 · ${item.label}`,
                        filters: { task_type: 'case_gen' },
                      })
                    }
                  >
                    <div className="obs-kpi-top">
                      <span className="obs-kpi-label">{item.label}</span>
                      <Tag color="blue" style={{ margin: 0 }}>
                        {item.tag}
                      </Tag>
                    </div>
                    <div className="obs-kpi-val">
                      {m ? formatMetricValue(m) : '—'}
                    </div>
                    <div className="obs-kpi-foot">
                      <span>{m?.reason || '等待评估数据'}</span>
                      <span className="obs-drill-hint">看工单 →</span>
                    </div>
                  </div>
                )
              })}
            </div>

            <div className="obs-grid-2">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">逐用例轮次转化漏斗（点击下钻工单）</div>
                    <div className="obs-card-desc">严格按工单内逐条用例核算 R1/R2，R3+ 不回填</div>
                  </div>
                </div>
                <div className="obs-funnel">
                  {[
                    { label: '待自动化全集 N', n: data?.generation.in_scope || 0, color: '#64748b' },
                    {
                      label: '首轮有效通过 R1',
                      n: metricsByCode.first_pass?.numerator || 0,
                      color: '#1677ff',
                    },
                    {
                      label: '截至二轮通过 R2',
                      n: metricsByCode.second_pass?.numerator || 0,
                      color: '#13c2c2',
                    },
                    {
                      label: '转化交付(合入+豁免)',
                      n: metricsByCode.conversion?.numerator || 0,
                      color: '#52c41a',
                    },
                    { label: '实际合入 master', n: data?.generation.merged || 0, color: '#722ed1' },
                  ].map((step) => {
                    const base = Math.max(1, data?.generation.in_scope || 1)
                    const pct = Math.min(100, (step.n / base) * 100)
                    return (
                      <div
                        key={step.label}
                        className="obs-funnel-step obs-drillable"
                        onClick={() =>
                          drillTo({
                            title: `转化漏斗下钻 · ${step.label}`,
                            filters: { task_type: 'case_gen' },
                          })
                        }
                      >
                        <span style={{ color: '#475569' }}>{step.label}</span>
                        <div className="obs-funnel-track">
                          <div
                            className="obs-funnel-bar"
                            style={{ width: `${Math.max(step.n > 0 ? 12 : 0, pct)}%`, background: step.color }}
                          >
                            {step.n} 条
                          </div>
                        </div>
                        <span className="obs-mono" style={{ textAlign: 'right', fontWeight: 600 }}>
                          {pct.toFixed(1)}%
                        </span>
                      </div>
                    )
                  })}
                </div>
              </div>

              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">生成指标走势（点击日期下钻）</div>
                    <div className="obs-card-desc">按冻结快照重算，不做跨工单算术平均</div>
                  </div>
                </div>
                <div className="obs-legend">
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#1677ff' }} />
                    首轮通过率
                  </span>
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#13c2c2' }} />
                    二轮通过率
                  </span>
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#52c41a' }} />
                    自动化转化率
                  </span>
                </div>
                <MultiLineChart
                  labels={(data?.trend || []).map((t) => t.date.slice(5))}
                  series={[
                    {
                      name: '首轮通过率',
                      color: '#1677ff',
                      values: (data?.trend || []).map((t) => Number(t.values.first_pass || 0)),
                    },
                    {
                      name: '二轮通过率',
                      color: '#13c2c2',
                      values: (data?.trend || []).map((t) => Number(t.values.second_pass || 0)),
                    },
                    {
                      name: '自动化转化率',
                      color: '#52c41a',
                      values: (data?.trend || []).map((t) => Number(t.values.conversion || 0)),
                    },
                  ]}
                  yFmt={(v) => `${Math.round(v)}%`}
                  onDrill={drillTo}
                  titlePrefix="生成指标趋势"
                  drillFilters={{ task_type: 'case_gen' }}
                />
              </div>
            </div>
          </>
        )}

        {/* ==================== 5. 自动化执行效果（质量效能工具度量） ==================== */}
        {activeDash === 'exec' && (
          <>
            <div className="obs-kpi-grid">
              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '自动化回归执行工单',
                    filters: { task_type: 'case_exec' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">回归执行通过率</span>
                  <Tag color="green" style={{ margin: 0 }}>
                    执行
                  </Tag>
                </div>
                <div className="obs-kpi-val">
                  {obs?.tool_metrics.case_exec.pass_rate !== null &&
                  obs?.tool_metrics.case_exec.pass_rate !== undefined
                    ? `${obs.tool_metrics.case_exec.pass_rate.toFixed(1)}%`
                    : '—'}
                </div>
                <div className="obs-kpi-foot">
                  <span>
                    通过 {obs?.tool_metrics.case_exec.passed_attempts ?? 0} /{' '}
                    {obs?.tool_metrics.case_exec.total_attempts ?? 0} 次尝试
                  </span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '确认产品缺陷告警工单',
                    filters: { task_type: 'case_exec', cause: 'PRODUCT' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">告警准确率</span>
                  <Tag color="blue" style={{ margin: 0 }}>
                    去重告警
                  </Tag>
                </div>
                <div className="obs-kpi-val">
                  {metricsByCode.alert_precision ? formatMetricValue(metricsByCode.alert_precision) : '—'}
                </div>
                <div className="obs-kpi-foot">
                  <span>{metricsByCode.alert_precision?.reason || '暂无告警数据'}</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '静默巡检告警工单',
                    filters: { task_type: 'case_exec', status: 'warning' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">静默巡检拦出</span>
                  <Tag color="orange" style={{ margin: 0 }}>
                    隐患
                  </Tag>
                </div>
                <div className="obs-kpi-val">{obs?.tool_metrics.case_exec.silent_alerts ?? 0} 条</div>
                <div className="obs-kpi-foot">
                  <span>接口隐性异常预警</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '诊断缺失关联工单',
                    filters: { task_type: 'case_exec' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">诊断缺失(次生)</span>
                  <Tag style={{ margin: 0 }}>单列不累加</Tag>
                </div>
                <div className="obs-kpi-val">{data?.badcase.missing_diagnosis ?? 0} 次</div>
                <div className="obs-kpi-foot">
                  <span>正交统计，不虚增失败数</span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>
            </div>

            <div className="obs-grid-2">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">每日执行结果趋势（点击柱段下钻工单）</div>
                    <div className="obs-card-desc">追踪通过、失败与静默告警走势</div>
                  </div>
                </div>
                <div className="obs-legend">
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#52c41a' }} />
                    通过
                  </span>
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#ff4d4f' }} />
                    失败
                  </span>
                  <span className="obs-legend-item">
                    <span className="obs-legend-dot" style={{ background: '#faad14' }} />
                    静默告警
                  </span>
                </div>
                <StackedBarChart
                  labels={dates}
                  stacks={[
                    {
                      name: '通过',
                      color: '#52c41a',
                      values: obs?.tool_metrics.case_exec.daily_passed || [],
                      drillFilters: { task_type: 'case_exec' },
                    },
                    {
                      name: '失败',
                      color: '#ff4d4f',
                      values: obs?.tool_metrics.case_exec.daily_failed || [],
                      drillFilters: { task_type: 'case_exec', status: 'failed' },
                    },
                    {
                      name: '静默告警',
                      color: '#faad14',
                      values: obs?.tool_metrics.case_exec.daily_silent || [],
                      drillFilters: { task_type: 'case_exec', status: 'warning' },
                    },
                  ]}
                  yFmt={(v) => String(Math.round(v))}
                  onDrill={drillTo}
                  titlePrefix="执行结果趋势"
                />
              </div>

              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">Badcase 主因归因排行（点击下钻工单）</div>
                    <div className="obs-card-desc">评估器按单主因去重归类，点选即看对应 AgentOps 工单</div>
                  </div>
                </div>
                <div className="obs-bar-list">
                  {(obs?.tool_metrics.case_exec.badcase_causes || []).map((c, idx) => {
                    const maxB = Math.max(
                      ...(obs?.tool_metrics.case_exec.badcase_causes || []).map((x) => x.count),
                      1,
                    )
                    return (
                      <div
                        key={c.code}
                        className="obs-drillable"
                        onClick={() =>
                          drillTo({
                            title: `Badcase 归因 · ${c.code} (${c.label})`,
                            filters: { cause: c.code },
                          })
                        }
                      >
                        <div className="obs-bar-top">
                          <span className="obs-bar-name">
                            <Tag style={{ margin: 0 }}>{c.code}</Tag>
                            {c.label}
                          </span>
                          <span className="obs-bar-stat">{c.count} 次</span>
                        </div>
                        <div className="obs-bar-track">
                          <div
                            className="obs-bar-fill"
                            style={{
                              width: `${(c.count / maxB) * 100}%`,
                              background: CHART_COLORS[idx % CHART_COLORS.length],
                            }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            </div>
          </>
        )}

        {/* ==================== 6. 业务结果看板 ==================== */}
        {activeDash === 'biz' && (
          <>
            <div className="obs-info-banner">
              <Space size={8} wrap>
                <span style={{ color: '#475569' }}>指标数据源：</span>
                <Tag color="blue" style={{ margin: 0 }}>
                  飞书项目（按标签拉取聚合指标 · 不回拉缺陷明细）
                </Tag>
                <Tag color="green" style={{ margin: 0 }}>
                  QualityHub 平台
                </Tag>
                <Tag color="purple" style={{ margin: 0 }}>
                  AgentOps 过程数据
                </Tag>
              </Space>
            </div>

            <div className="obs-kpi-grid">
              <div
                className="obs-card obs-kpi-card"
                onClick={() => drillTo({ title: '产品覆盖率关联工单' })}
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">产品覆盖率</span>
                  <Tag color="blue" style={{ margin: 0 }}>
                    平台台账
                  </Tag>
                </div>
                <div className="obs-kpi-val">
                  {metricsByCode.product_coverage ? formatMetricValue(metricsByCode.product_coverage) : '—'}
                </div>
                <div className="obs-kpi-foot">
                  <span>
                    {metricsByCode.product_coverage?.numerator ?? 0} /{' '}
                    {metricsByCode.product_coverage?.denominator ?? 0} 应接入产品
                  </span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '核心需求覆盖工单',
                    filters: { task_type: 'case_gen' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">核心需求覆盖率</span>
                  <Tag color="green" style={{ margin: 0 }}>
                    有效测新
                  </Tag>
                </div>
                <div className="obs-kpi-val">
                  {metricsByCode.core_requirement_online
                    ? formatMetricValue(metricsByCode.core_requirement_online)
                    : '—'}
                </div>
                <div className="obs-kpi-foot">
                  <span>
                    {metricsByCode.core_requirement_online?.numerator ?? 0} /{' '}
                    {metricsByCode.core_requirement_online?.denominator ?? 0} 核心需求已验证
                  </span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '自动化拦截缺陷的执行工单',
                    filters: { task_type: 'case_exec', cause: 'PRODUCT' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">过程问题召回率</span>
                  <Tag color="blue" style={{ margin: 0 }}>
                    飞书标签统计
                  </Tag>
                </div>
                <div className="obs-kpi-val">
                  {obs?.biz_outcomes.defect_recall_rate !== null &&
                  obs?.biz_outcomes.defect_recall_rate !== undefined
                    ? `${obs.biz_outcomes.defect_recall_rate.toFixed(1)}%`
                    : '—'}
                </div>
                <div className="obs-kpi-foot">
                  <span>
                    自动化拦截 {obs?.biz_outcomes.feishu_tag_summary.auto_intercepted_defects ?? 0} /
                    版本过程缺陷 {obs?.biz_outcomes.feishu_tag_summary.total_process_defects ?? 0}
                  </span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>

              <div
                className="obs-card obs-kpi-card"
                onClick={() =>
                  drillTo({
                    title: '手工用例生成任务工单',
                    filters: { task_type: 'manual_gen' },
                  })
                }
              >
                <div className="obs-kpi-top">
                  <span className="obs-kpi-label">手工用例生成采纳率</span>
                  <Tag color="purple" style={{ margin: 0 }}>
                    多能力收口
                  </Tag>
                </div>
                <div className="obs-kpi-val">
                  {obs?.biz_outcomes.manual_case_adoption_rate !== null &&
                  obs?.biz_outcomes.manual_case_adoption_rate !== undefined
                    ? `${obs.biz_outcomes.manual_case_adoption_rate.toFixed(1)}%`
                    : '—'}
                </div>
                <div className="obs-kpi-foot">
                  <span>
                    {obs?.biz_outcomes.manual_adopted_total ?? 0} /{' '}
                    {obs?.biz_outcomes.manual_generated_total ?? 0} 条评审采纳
                  </span>
                  <span className="obs-drill-hint">看工单 →</span>
                </div>
              </div>
            </div>

            <div className="obs-grid-2">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">各质量 Agent / 能力业务结果收口</div>
                    <div className="obs-card-desc">统一汇聚各 Agent 的核心需求覆盖与飞书标签缺陷拦截贡献</div>
                  </div>
                </div>
                <Table
                  size="small"
                  rowKey="agent_key"
                  pagination={false}
                  dataSource={obs?.biz_outcomes.by_agent_contribution || []}
                  onRow={(r) => ({
                    style: { cursor: 'pointer' },
                    onClick: () =>
                      drillTo({
                        title: `Agent 业务结果 · ${r.agent_name}`,
                        filters: { agent: r.agent_key },
                      }),
                  })}
                  columns={[
                    { title: '质量 Agent / 能力', dataIndex: 'agent_name', render: (v) => <strong>{v}</strong> },
                    {
                      title: '覆盖核心需求',
                      dataIndex: 'req_covered',
                      align: 'right',
                      render: (v) => <span className="obs-mono">{v > 0 ? `${v} 个` : '—'}</span>,
                    },
                    {
                      title: '自动化拦截缺陷',
                      dataIndex: 'feishu_intercepted',
                      align: 'right',
                      render: (v) => (
                        <strong className="obs-mono" style={{ color: v > 0 ? '#1677ff' : '#94a3b8' }}>
                          {v > 0 ? `${v} 个` : '—'}
                        </strong>
                      ),
                    },
                  ]}
                />
              </div>

              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">版本过程缺陷拦截占比（飞书标签聚合）</div>
                    <div className="obs-card-desc">
                      按「总版本过程缺陷」与「自动化拦截标签」聚合计算，点击查看对应执行工单
                    </div>
                  </div>
                </div>
                <div className="obs-donut-wrap">
                  <DonutChart
                    items={[
                      {
                        label: '自动化拦截缺陷（飞书标签聚合）',
                        value: obs?.biz_outcomes.feishu_tag_summary.auto_intercepted_defects || 0,
                        color: '#1677ff',
                        drill: {
                          title: '自动化拦截产品缺陷工单',
                          filters: { task_type: 'case_exec', cause: 'PRODUCT' },
                        },
                      },
                      {
                        label: '版本其他过程缺陷（飞书总量差值）',
                        value: obs?.biz_outcomes.feishu_tag_summary.other_defects || 0,
                        color: '#cbd5e1',
                        drill: {
                          title: '自动化回归执行工单',
                          filters: { task_type: 'case_exec' },
                        },
                      },
                    ]}
                    topText={
                      obs?.biz_outcomes.defect_recall_rate !== null &&
                      obs?.biz_outcomes.defect_recall_rate !== undefined
                        ? `${obs.biz_outcomes.defect_recall_rate.toFixed(1)}%`
                        : '—'
                    }
                    subText="过程拦截率"
                    onDrill={drillTo}
                  />
                  <div className="obs-donut-list">
                    <div
                      className="obs-donut-row obs-drillable"
                      onClick={() =>
                        drillTo({
                          title: '自动化拦截产品缺陷工单',
                          filters: { task_type: 'case_exec', cause: 'PRODUCT' },
                        })
                      }
                    >
                      <span className="obs-bar-name">
                        <span className="obs-legend-dot" style={{ background: '#1677ff' }} />
                        自动化拦截缺陷（飞书标签聚合）
                      </span>
                      <strong className="obs-mono">
                        {obs?.biz_outcomes.feishu_tag_summary.auto_intercepted_defects ?? 0} 个
                      </strong>
                    </div>
                    <div className="obs-donut-row">
                      <span className="obs-bar-name">
                        <span className="obs-legend-dot" style={{ background: '#cbd5e1' }} />
                        版本其他过程缺陷（飞书总量差值）
                      </span>
                      <span className="obs-mono">
                        {obs?.biz_outcomes.feishu_tag_summary.other_defects ?? 0} 个
                      </span>
                    </div>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      注：缺陷统一在飞书创建与维护，平台仅按标签拉取聚合指标，不回拉缺陷明细。
                    </Typography.Text>
                  </div>
                </div>
              </div>
            </div>

            <div className="obs-grid-1">
              <div className="obs-card">
                <div className="obs-card-hd">
                  <div>
                    <div className="obs-card-title">各产品线覆盖与拦截指标台账（点击行查看对应产品工单）</div>
                    <div className="obs-card-desc">整合平台产品台账、飞书版本标签统计与 AgentOps 工单产出</div>
                  </div>
                </div>
                <Table
                  size="small"
                  rowKey="product_id"
                  pagination={false}
                  dataSource={obs?.biz_outcomes.by_product || []}
                  onRow={(r) => ({
                    style: { cursor: 'pointer' },
                    onClick: () =>
                      drillTo({
                        title: `产品线工单 · ${r.product_name}`,
                        filters: { product_id: r.product_id },
                      }),
                  })}
                  columns={[
                    { title: '产品线', dataIndex: 'product_name', render: (v) => <strong>{v}</strong> },
                    {
                      title: '接入状态',
                      dataIndex: 'connected',
                      render: (v) => (
                        <Tag color={v ? 'green' : 'red'} style={{ margin: 0 }}>
                          {v ? '已接入' : '未接入'}
                        </Tag>
                      ),
                    },
                    { title: '核心需求', dataIndex: 'req_total', align: 'right' },
                    { title: '已覆盖', dataIndex: 'req_online', align: 'right' },
                    {
                      title: '覆盖率',
                      dataIndex: 'req_coverage_pct',
                      align: 'right',
                      render: (v) => <strong className="obs-mono">{v}%</strong>,
                    },
                    {
                      title: '自动化拦截 / 总缺陷',
                      align: 'right',
                      render: (_, r) => (
                        <span className="obs-mono">
                          <strong style={{ color: '#1677ff' }}>{r.auto_intercepted_defects}</strong> /{' '}
                          {r.total_process_defects}
                        </span>
                      ),
                    },
                    {
                      title: '当前卡点',
                      dataIndex: 'gap',
                      render: (v) => <Typography.Text type="secondary">{v}</Typography.Text>,
                    },
                  ]}
                />
              </div>
            </div>
          </>
        )}

        {/* Unified Generic Metric / Signal Supplement Modal */}
        <Modal
          title="统一指标与质量信号补充上报（POST /api/v1/evaluations/signals/ingest）"
          open={supplementOpen}
          onCancel={() => setSupplementOpen(false)}
          onOk={handleSubmitSupplement}
          confirmLoading={submittingSupplement}
          okText="写入质量表并自动评估"
          width={560}
        >
          <div style={{ marginBottom: 14 }}>
            <Segmented
              block
              value={supplementType}
              onChange={(v) => setSupplementType(v as any)}
              options={[
                { label: '飞书标签聚合', value: 'feishu_tag_recall' },
                { label: '手工用例采纳', value: 'manual_gen_adoption' },
                { label: '执行环节耗时', value: 'stage_timing' },
                { label: '工单对话变更', value: 'workitem_dialogue' },
              ]}
            />
          </div>
          <Form form={supplementForm} layout="vertical" initialValues={{ eval_mode: 'code' }}>
            {supplementType === 'feishu_tag_recall' && (
              <>
                <Form.Item name="product_id" label="产品线编码" initialValue="prod-mall">
                  <Input placeholder="例如 prod-mall" />
                </Form.Item>
                <Form.Item name="product_name" label="产品线名称" initialValue="商城交易中心">
                  <Input placeholder="例如 商城交易中心" />
                </Form.Item>
                <Space style={{ width: '100%' }} size={12}>
                  <Form.Item
                    name="total_process_defects"
                    label="版本过程缺陷总数"
                    rules={[{ required: true }]}
                  >
                    <InputNumber min={0} style={{ width: 220 }} />
                  </Form.Item>
                  <Form.Item
                    name="auto_intercepted_defects"
                    label="自动化拦截标签数"
                    rules={[{ required: true }]}
                  >
                    <InputNumber min={0} style={{ width: 220 }} />
                  </Form.Item>
                </Space>
              </>
            )}

            {supplementType === 'manual_gen_adoption' && (
              <>
                <Form.Item name="workitem_id" label="关联 AgentOps 工单号">
                  <Input placeholder="例如 AW-20261222-050" />
                </Form.Item>
                <Space style={{ width: '100%' }} size={12}>
                  <Form.Item name="generated_cases" label="生成手工用例数" rules={[{ required: true }]}>
                    <InputNumber min={1} style={{ width: 220 }} />
                  </Form.Item>
                  <Form.Item name="adopted_cases" label="测试评审采纳数" rules={[{ required: true }]}>
                    <InputNumber min={0} style={{ width: 220 }} />
                  </Form.Item>
                </Space>
              </>
            )}

            {supplementType === 'stage_timing' && (
              <>
                <Form.Item name="workitem_id" label="工单号" initialValue="AW-20261222-041">
                  <Input />
                </Form.Item>
                <Space style={{ width: '100%' }} size={12}>
                  <Form.Item name="stage_key" label="环节标识 (stage_key)" rules={[{ required: true }]}>
                    <Input placeholder="例如 custom_env_init" style={{ width: 220 }} />
                  </Form.Item>
                  <Form.Item name="stage_label" label="环节中文名" rules={[{ required: true }]}>
                    <Input placeholder="例如 集群造数初始化" style={{ width: 220 }} />
                  </Form.Item>
                </Space>
                <Form.Item name="duration_ms" label="耗时 (ms)" rules={[{ required: true }]}>
                  <InputNumber min={1} style={{ width: '100%' }} />
                </Form.Item>
              </>
            )}

            {supplementType === 'workitem_dialogue' && (
              <>
                <Form.Item name="workitem_id" label="AgentOps 工单号" rules={[{ required: true }]}>
                  <Input placeholder="例如 AW-20261222-041" />
                </Form.Item>
                <Form.Item name="summary" label="用户对话回复摘要" rules={[{ required: true }]}>
                  <Input.TextArea rows={2} placeholder="描述用户修改了哪些用例、变更了什么数据" />
                </Form.Item>
                <Space style={{ width: '100%' }} size={12}>
                  <Form.Item name="case_id" label="涉及用例 ID">
                    <Input placeholder="例如 tc-41-11" style={{ width: 170 }} />
                  </Form.Item>
                  <Form.Item name="data_change" label="数据变更内容">
                    <Input placeholder="例如 threshold: 280 -> 300" style={{ width: 210 }} />
                  </Form.Item>
                  <Form.Item name="merged" label="已合入" initialValue="yes">
                    <Select
                      style={{ width: 95 }}
                      options={[
                        { value: 'yes', label: '是' },
                        { value: 'no', label: '否' },
                      ]}
                    />
                  </Form.Item>
                </Space>
              </>
            )}

            <Space style={{ width: '100%' }} size={12}>
              <Form.Item name="operator" label="上报人" initialValue="qa-lead">
                <Input style={{ width: 220 }} />
              </Form.Item>
              <Form.Item name="eval_mode" label="评估触发方式">
                <Select
                  style={{ width: 220 }}
                  options={[
                    { value: 'code', label: '代码评估器立即计算' },
                    { value: 'agent', label: '写入质量表并派发评估 Agent' },
                  ]}
                />
              </Form.Item>
            </Space>
          </Form>
        </Modal>
      </div>
    </Spin>
  )
}
