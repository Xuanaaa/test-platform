import React, { useEffect, useState } from 'react'
import {
  Alert,
  Button,
  Card,
  Col,
  Drawer,
  Empty,
  Input,
  InputNumber,
  message,
  Row,
  Select,
  Space,
  Spin,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import {
  ReloadOutlined,
  SettingOutlined,
  SyncOutlined,
  UnorderedListOutlined,
} from '@ant-design/icons'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  evaluationApi,
  type EvalDashboardData,
  type EvalMetric,
  type EvalMetricDefinition,
  type EvalRoleUsage,
  type EvalSnapshotItem,
} from '../api/evaluation'
import {
  BADCASE_CAUSE_LABELS,
  buildDrillUrl,
  formatBeijingTime,
  formatMetricFraction,
  formatMetricValue,
  formatOptionalCost,
  formatOptionalInt,
  formatOptionalMs,
  formatOptionalPct,
  formatOptionalTokens,
  METRIC_STATUS_META,
} from './evaluationView'
import './EvaluationDashboard.css'

interface Props {
  projectId?: string
}

const TARGET_OPTIONS = [
  { value: 'case', label: '源用例清单' },
  { value: 'delivery', label: '最终交付脚本' },
  { value: 'product', label: '产品台账' },
  { value: 'requirement', label: '核心需求清单' },
  { value: 'alert', label: '自动化告警' },
  { value: 'defect', label: '过程缺陷' },
  { value: 'timeline', label: '过程时间线' },
]

export const EvaluationDashboard: React.FC<Props> = ({ projectId }) => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const [data, setData] = useState<EvalDashboardData | null>(null)
  const [snapshots, setSnapshots] = useState<EvalSnapshotItem[]>([])
  const [loading, setLoading] = useState(false)
  const [jobBusy, setJobBusy] = useState(false)

  // Filter state
  const [filters, setFilters] = useState<Record<string, string | undefined>>({
    product_id: undefined,
    module: undefined,
    iteration: undefined,
    requirement_id: undefined,
    workitem_id: undefined,
    batch_id: undefined,
    agent: undefined,
    model: undefined,
    from_date: undefined,
    to_date: undefined,
  })

  // Metric display configuration drawer
  const [cfgOpen, setCfgOpen] = useState(false)
  const [cfgItems, setCfgItems] = useState<EvalMetricDefinition[]>([])
  const [cfgSaving, setCfgSaving] = useState(false)

  const selectedSnapshotId = searchParams.get('snapshot_id') || undefined
  const selectedFilterId = searchParams.get('filter_id') || undefined

  const loadAll = async () => {
    if (!projectId) return
    setLoading(true)
    try {
      const [dash, snaps] = await Promise.all([
        evaluationApi.getDashboard({
          project_id: projectId,
          snapshot_id: selectedSnapshotId,
          filter_id: Object.values(filters).some(Boolean) ? undefined : selectedFilterId,
          ...filters,
        }),
        evaluationApi.listSnapshots(projectId, 1, 20),
      ])
      setData(dash)
      setSnapshots(snaps.items || [])
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载自动化效果评测看板失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
  }, [projectId, selectedSnapshotId, selectedFilterId, JSON.stringify(filters)])

  const selectSnapshot = (snapId?: string) => {
    const next = new URLSearchParams(searchParams)
    next.set('view', 'evaluation')
    if (snapId) next.set('snapshot_id', snapId)
    else next.delete('snapshot_id')
    next.delete('filter_id')
    setSearchParams(next)
  }

  const triggerJob = async (mode: 'scan' | 'recompute') => {
    if (!projectId) return
    setJobBusy(true)
    try {
      const job = await evaluationApi.createJob(projectId, { mode })
      if (job.status === 'failed') {
        message.error(`评测任务失败：${job.error || '请前往任务管理查看'}`)
      } else {
        message.success(
          mode === 'scan'
            ? `已执行项目扫描（状态：${job.status === 'partial' ? '部分完成' : '已完成'}）`
            : '已完成指标快照重算',
        )
        if (job.snapshot_id) {
          selectSnapshot(job.snapshot_id)
        }
      }
      await loadAll()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '发起评测任务失败')
    } finally {
      setJobBusy(false)
    }
  }

  const openDefinitionsDrawer = async () => {
    if (!projectId) return
    try {
      const res = await evaluationApi.getDefinitions(projectId)
      setCfgItems(res.items || [])
      setCfgOpen(true)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载指标配置失败')
    }
  }

  const saveDefinitions = async () => {
    if (!projectId) return
    setCfgSaving(true)
    try {
      const res = await evaluationApi.updateDefinitions(projectId, cfgItems)
      setCfgItems(res.items || [])
      setCfgOpen(false)
      message.success('指标展示配置已保存（后端计算公式保持版本受控）')
      await loadAll()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '保存指标配置失败')
    } finally {
      setCfgSaving(false)
    }
  }

  const resetFilters = () => {
    setFilters({
      product_id: undefined,
      module: undefined,
      iteration: undefined,
      requirement_id: undefined,
      workitem_id: undefined,
      batch_id: undefined,
      agent: undefined,
      model: undefined,
      from_date: undefined,
      to_date: undefined,
    })
  }

  if (!projectId) {
    return <Empty description="请先在顶部选择项目空间" />
  }

  const snapId = data?.snapshot_id
  const filterId = data?.filter_id
  const metrics = (data?.metrics || []).filter((m) => m.enabled).sort((a, b) => a.position - b.position)
  const genMetrics = metrics.filter((m) => m.group === 'generation')
  const execMetrics = metrics.filter((m) => m.group === 'execution')
  const gen = data?.generation
  const exec = data?.execution
  const badcase = data?.badcase
  const usage = data?.usage
  const facets = data?.facets || {}

  const renderMetricCard = (m: EvalMetric) => {
    const st = METRIC_STATUS_META[m.status] || { label: m.status, color: 'default' }
    const valStr = formatMetricValue(m)
    const isMuted = m.value === null
    const canDrill = Boolean(snapId) && m.denominator !== null && m.denominator > 0

    return (
      <Col xs={24} sm={12} lg={8} xl={6} key={m.code}>
        <div className="eval-dash-metric-card">
          <div>
            <div className="eval-dash-metric-head">
              <span className="eval-dash-metric-title">{m.name}</span>
              <Tag color={st.color} style={{ margin: 0 }}>
                {st.label}
              </Tag>
            </div>
            <div className={`eval-dash-metric-value ${isMuted ? 'eval-dash-metric-value--muted' : ''}`}>
              {valStr}
            </div>
            <div style={{ fontSize: 12.5, color: '#334155', marginBottom: 4 }}>
              口径：<strong>{formatMetricFraction(m)}</strong>
              {m.pending > 0 && (
                <Tag color="orange" style={{ marginLeft: 8, fontSize: 11 }}>
                  待判 {m.pending}
                </Tag>
              )}
            </div>
            <div className="eval-dash-metric-reason">{m.reason || '—'}</div>
          </div>

          <div className="eval-dash-drill-links">
            {canDrill ? (
              <>
                <a
                  onClick={() =>
                    navigate(
                      buildDrillUrl({
                        snapshotId: snapId,
                        filterId,
                        code: m.code,
                        bucket: 'numerator',
                      }),
                    )
                  }
                >
                  分子({m.numerator ?? '—'})
                </a>
                <a
                  onClick={() =>
                    navigate(
                      buildDrillUrl({
                        snapshotId: snapId,
                        filterId,
                        code: m.code,
                        bucket: 'denominator',
                      }),
                    )
                  }
                >
                  分母({m.denominator ?? '—'})
                </a>
                <a
                  onClick={() =>
                    navigate(
                      buildDrillUrl({
                        snapshotId: snapId,
                        filterId,
                        code: m.code,
                        bucket: 'complement',
                      }),
                    )
                  }
                >
                  未计入
                </a>
                {m.pending > 0 && (
                  <a
                    style={{ color: '#d97706' }}
                    onClick={() =>
                      navigate(
                        buildDrillUrl({
                          snapshotId: snapId,
                          filterId,
                          code: m.code,
                          bucket: 'pending',
                        }),
                      )
                    }
                  >
                    待判({m.pending})
                  </a>
                )}
              </>
            ) : (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                暂无可下钻样本
              </Typography.Text>
            )}
          </div>
        </div>
      </Col>
    )
  }

  const renderUsageBox = (title: string, tagColor: string, roleUsage?: EvalRoleUsage, showUnitCost = false) => {
    const u = roleUsage || {}
    return (
      <div className="eval-dash-usage-box">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Space>
            <Tag color={tagColor} style={{ margin: 0 }}>
              {title}
            </Tag>
            {(u.running_tasks || 0) > 0 && (
              <Tag color="processing" style={{ margin: 0 }}>
                运行中任务 {u.running_tasks}
              </Tag>
            )}
          </Space>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            按提供方真实请求 ID 去重核算
          </Typography.Text>
        </div>

        <div className="eval-dash-usage-grid">
          <div>
            <div className="eval-dash-usage-cell-label">模型调用 / 工具调用</div>
            <div className="eval-dash-usage-cell-val">
              {formatOptionalInt(u.model_calls)} / {formatOptionalInt(u.tool_calls)}
            </div>
          </div>
          <div>
            <div className="eval-dash-usage-cell-label">Token（输入 / 输出）</div>
            <div className="eval-dash-usage-cell-val">
              {formatOptionalTokens(u.input_tokens)} / {formatOptionalTokens(u.output_tokens)}
            </div>
          </div>
          <div>
            <div className="eval-dash-usage-cell-label">模型总费用</div>
            <div className="eval-dash-usage-cell-val">
              {formatOptionalCost(u.cost, u.unknown_cost || 0)}
            </div>
          </div>
          <div>
            <div className="eval-dash-usage-cell-label">成功率 / 失败率 / 重试</div>
            <div className="eval-dash-usage-cell-val" style={{ fontSize: 13 }}>
              {formatOptionalPct(u.success_rate)} / {formatOptionalPct(u.failure_rate)} / {u.retries ?? 0}次
            </div>
          </div>
          <div>
            <div className="eval-dash-usage-cell-label">模型耗时（均值 / P50 / P95）</div>
            <div className="eval-dash-usage-cell-val" style={{ fontSize: 13 }}>
              {formatOptionalMs(u.avg_ms)} / {formatOptionalMs(u.p50_ms)} / {formatOptionalMs(u.p95_ms)}
            </div>
          </div>
          <div>
            <div className="eval-dash-usage-cell-label">
              {showUnitCost ? '单位交付成本（元/已合入例）' : '任务端到端耗时（均值 / P95）'}
            </div>
            <div className="eval-dash-usage-cell-val" style={{ fontSize: 13 }}>
              {showUnitCost
                ? formatOptionalCost(u.unit_cost)
                : `${formatOptionalMs(u.task_avg_ms)} / ${formatOptionalMs(u.task_p95_ms)}`}
            </div>
          </div>
        </div>

        {showUnitCost && (
          <div style={{ marginTop: 8, fontSize: 12, color: '#64748b' }}>
            任务端到端耗时：均值 {formatOptionalMs(u.task_avg_ms)} · P50 {formatOptionalMs(u.task_p50_ms)} · P95{' '}
            {formatOptionalMs(u.task_p95_ms)}（按任务结束减开始计算，不叠加并行耗时）
          </div>
        )}

        {(u.by_model || []).length > 0 && (
          <Table
            rowKey="model"
            size="small"
            pagination={false}
            style={{ marginTop: 10 }}
            dataSource={u.by_model}
            columns={[
              { title: '模型', dataIndex: 'model', ellipsis: true },
              { title: '调用', dataIndex: 'calls', width: 64, align: 'right' as const },
              {
                title: 'Token (入/出)',
                width: 130,
                align: 'right' as const,
                render: (_: any, r: any) =>
                  `${formatOptionalTokens(r.input_tokens)} / ${formatOptionalTokens(r.output_tokens)}`,
              },
              {
                title: '费用',
                width: 120,
                align: 'right' as const,
                render: (_: any, r: any) => formatOptionalCost(r.cost, r.unknown_cost),
              },
            ]}
          />
        )}
      </div>
    )
  }

  const badcaseCauses = Object.entries(badcase?.causes || {}).sort((a, b) => b[1] - a[1])
  const maxCauseCount = Math.max(1, ...badcaseCauses.map(([, v]) => v))

  return (
    <Spin spinning={loading}>
      <div className="eval-dash-root">
        {/* Top snapshot + connector + actions toolbar */}
        <div className="eval-dash-toolbar">
          <Space wrap size={10}>
            <Select
              size="small"
              style={{ width: 280 }}
              placeholder="选择评测快照版本"
              value={snapId || undefined}
              onChange={(v) => selectSnapshot(v)}
              options={snapshots.map((s) => ({
                value: s.id,
                label: `${formatBeijingTime(s.created_at)} · ${s.rule_version} (${s.id.slice(0, 8)})`,
              }))}
            />
            {data?.rule_version && <Tag color="blue">规则版本 {data.rule_version}</Tag>}
            {data?.latest_snapshot_id && snapId && data.latest_snapshot_id !== snapId && (
              <Button size="small" type="link" onClick={() => selectSnapshot(data.latest_snapshot_id || undefined)}>
                切换到最新快照
              </Button>
            )}
            {data?.connectors &&
              Object.entries(data.connectors).map(([k, info]) => (
                <Tooltip key={k} title={info.note}>
                  <Tag color={info.configured ? 'green' : 'default'} style={{ margin: 0 }}>
                    {info.name}：{info.configured ? '已接入' : '预留入口'}
                  </Tag>
                </Tooltip>
              ))}
          </Space>

          <Space wrap size={8}>
            <Button
              size="small"
              icon={<SyncOutlined />}
              loading={jobBusy}
              onClick={() => triggerJob('scan')}
            >
              扫描评测
            </Button>
            <Button size="small" icon={<ReloadOutlined />} loading={jobBusy} onClick={() => triggerJob('recompute')}>
              重算快照
            </Button>
            <Button size="small" icon={<SettingOutlined />} onClick={openDefinitionsDrawer}>
              指标配置
            </Button>
            <Button
              size="small"
              icon={<UnorderedListOutlined />}
              onClick={() =>
                navigate(buildDrillUrl({ snapshotId: snapId, filterId, panel: 'jobs' }))
              }
            >
              评测任务{data?.pending_jobs ? ` (${data.pending_jobs})` : ''}
            </Button>
          </Space>
        </div>

        {/* Multi-dimension filter bar */}
        <div className="eval-dash-filters">
          {(
            [
              ['product_id', '产品'],
              ['module', '模块'],
              ['iteration', '迭代'],
              ['requirement_id', '需求'],
              ['workitem_id', '工单'],
              ['batch_id', '批次'],
              ['agent', 'Agent'],
              ['model', '模型'],
            ] as const
          ).map(([key, label]) => (
            <Select
              key={key}
              size="small"
              allowClear
              placeholder={label}
              style={{ width: 128 }}
              value={filters[key]}
              onChange={(v) => setFilters((prev) => ({ ...prev, [key]: v || undefined }))}
              options={(facets[key] || []).map((v) => ({ value: v, label: v }))}
            />
          ))}
          <Input
            size="small"
            placeholder="开始日期 YYYY-MM-DD"
            style={{ width: 148 }}
            value={filters.from_date || ''}
            onChange={(e) => setFilters((prev) => ({ ...prev, from_date: e.target.value || undefined }))}
          />
          <Input
            size="small"
            placeholder="结束日期 YYYY-MM-DD"
            style={{ width: 148 }}
            value={filters.to_date || ''}
            onChange={(e) => setFilters((prev) => ({ ...prev, to_date: e.target.value || undefined }))}
          />
          <Button size="small" onClick={resetFilters}>
            清空筛选
          </Button>
        </div>

        {/* Warnings */}
        {(data?.warnings || []).map((w, idx) => (
          <Alert key={idx} type="warning" showIcon message={w} />
        ))}

        {!snapId ? (
          <Card>
            <Empty
              description="当前项目尚未生成自动化效果评测快照。可通过 /api/v1/ingest/evaluations 上报业务事实，或点击右上角“扫描评测”从 AutoWonder 采集。"
            >
              <Button type="primary" loading={jobBusy} onClick={() => triggerJob('scan')}>
                立即发起评测扫描
              </Button>
            </Empty>
          </Card>
        ) : (
          <>
            {/* ZONE 1: Case Generation & Delivery Effectiveness */}
            <Card
              title={
                <Space>
                  <Tag color="blue" style={{ margin: 0 }}>
                    区域一
                  </Tag>
                  <span>自动化生成与交付效果（case2autocase）</span>
                </Space>
              }
              extra={
                <Space size={12}>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    首轮直接通过 <strong>{gen?.direct ?? 0}</strong> · 本轮自愈通过{' '}
                    <strong>{gen?.healed ?? 0}</strong> · 人工豁免 <strong>{gen?.exempt ?? 0}</strong>
                  </Typography.Text>
                  <a
                    onClick={() =>
                      navigate(buildDrillUrl({ snapshotId: snapId, filterId, panel: 'review' }))
                    }
                  >
                    前往待人工复核 →
                  </a>
                </Space>
              }
            >
              <div className="eval-dash-scope-strip">
                <div className="eval-dash-scope-pill">
                  <div className="eval-dash-scope-pill-label">原始手工用例数</div>
                  <div className="eval-dash-scope-pill-val">{gen?.original ?? 0}</div>
                </div>
                <div className="eval-dash-scope-pill">
                  <div className="eval-dash-scope-pill-label">范围外排除数</div>
                  <div className="eval-dash-scope-pill-val">{gen?.excluded ?? 0}</div>
                </div>
                <div className="eval-dash-scope-pill">
                  <div className="eval-dash-scope-pill-label">范围未定数</div>
                  <div className="eval-dash-scope-pill-val">{gen?.unknown ?? 0}</div>
                </div>
                <div className="eval-dash-scope-pill" style={{ background: '#eff6ff', borderColor: '#bfdbfe' }}>
                  <div className="eval-dash-scope-pill-label">待自动化全集 (N)</div>
                  <div className="eval-dash-scope-pill-val" style={{ color: '#1d4ed8' }}>
                    {gen?.in_scope ?? 0}
                  </div>
                </div>
                <div className="eval-dash-scope-pill">
                  <div className="eval-dash-scope-pill-label">实际合入 master 确认</div>
                  <div className="eval-dash-scope-pill-val">{gen?.merged ?? 0}</div>
                </div>
                <div className="eval-dash-scope-pill">
                  <div className="eval-dash-scope-pill-label">人工豁免不可自动化</div>
                  <div className="eval-dash-scope-pill-val">{gen?.exempt ?? 0}</div>
                </div>
              </div>

              <Row gutter={[14, 14]}>{genMetrics.map(renderMetricCard)}</Row>

              <div className="eval-dash-state-strip">
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  当前源用例状态分布（点击下钻清单）：
                </Typography.Text>
                {(['待补信息', '可重跑', '运行中', '已通过', '未通过', '待核验'] as const).map((st) => (
                  <button
                    key={st}
                    type="button"
                    className="eval-dash-state-btn"
                    onClick={() =>
                      navigate(
                        buildDrillUrl({
                          snapshotId: snapId,
                          filterId,
                          kind: 'case',
                          status: st,
                        }),
                      )
                    }
                  >
                    {st} <strong>{gen?.states?.[st] ?? 0}</strong>
                  </button>
                ))}
              </div>
            </Card>

            {/* ZONE 2: Execution Business Effectiveness */}
            <Card
              title={
                <Space>
                  <Tag color="purple" style={{ margin: 0 }}>
                    区域二
                  </Tag>
                  <span>自动化执行业务效果</span>
                </Space>
              }
              extra={
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  告警判定：真 {exec?.alert_verdicts?.TRUE ?? 0} / 误报 {exec?.alert_verdicts?.FALSE ?? 0} / 待确认{' '}
                  {exec?.alert_verdicts?.PENDING ?? 0} · 缺陷来源：自动 {exec?.defect_sources?.AUTO ?? 0} / 人工{' '}
                  {exec?.defect_sources?.MANUAL ?? 0} / 未知 {exec?.defect_sources?.UNKNOWN ?? 0}
                </Typography.Text>
              }
            >
              <Row gutter={[14, 14]} style={{ marginBottom: 16 }}>
                {execMetrics.map(renderMetricCard)}
              </Row>

              <Row gutter={[16, 16]}>
                <Col xs={24} lg={12}>
                  <Typography.Text strong style={{ fontSize: 13 }}>
                    指标按日变化趋势（按业务对象重新去重计算）
                  </Typography.Text>
                  <Table
                    rowKey="date"
                    size="small"
                    pagination={false}
                    style={{ marginTop: 8 }}
                    dataSource={data?.trend || []}
                    locale={{ emptyText: '暂无趋势数据' }}
                    columns={[
                      { title: '日期', dataIndex: 'date', width: 105 },
                      {
                        title: '首轮通过率',
                        align: 'right' as const,
                        render: (_: any, r: any) => formatOptionalPct(r.values?.first_pass),
                      },
                      {
                        title: '二轮通过率',
                        align: 'right' as const,
                        render: (_: any, r: any) => formatOptionalPct(r.values?.second_pass),
                      },
                      {
                        title: '告警准确率',
                        align: 'right' as const,
                        render: (_: any, r: any) => formatOptionalPct(r.values?.alert_precision),
                      },
                      {
                        title: '召回率',
                        align: 'right' as const,
                        render: (_: any, r: any) => formatOptionalPct(r.values?.bug_recall),
                      },
                    ]}
                  />
                </Col>
                <Col xs={24} lg={12}>
                  <Typography.Text strong style={{ fontSize: 13 }}>
                    产品与模块分布
                  </Typography.Text>
                  <Table
                    rowKey={(r) => `${r.dimension}:${r.label}`}
                    size="small"
                    pagination={{ pageSize: 6 }}
                    style={{ marginTop: 8 }}
                    dataSource={data?.distribution || []}
                    locale={{ emptyText: '暂无维度分布数据' }}
                    columns={[
                      {
                        title: '维度',
                        dataIndex: 'dimension',
                        width: 72,
                        render: (v: string) => (
                          <Tag style={{ margin: 0 }}>{v === 'product_id' ? '产品' : '模块'}</Tag>
                        ),
                      },
                      { title: '名称', dataIndex: 'label', ellipsis: true },
                      {
                        title: '首轮通过',
                        align: 'right' as const,
                        render: (_: any, r: any) => formatOptionalPct(r.values?.first_pass),
                      },
                      {
                        title: '转化率',
                        align: 'right' as const,
                        render: (_: any, r: any) => formatOptionalPct(r.values?.conversion),
                      },
                      {
                        title: '告警准确',
                        align: 'right' as const,
                        render: (_: any, r: any) => formatOptionalPct(r.values?.alert_precision),
                      },
                    ]}
                  />
                </Col>
              </Row>
            </Card>

            {/* ZONE 3: Badcase Attribution & Cost/Performance */}
            <Card
              title={
                <Space>
                  <Tag color="cyan" style={{ margin: 0 }}>
                    区域三
                  </Tag>
                  <span>Badcase 归因与成本性能分析</span>
                </Space>
              }
            >
              <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
                <Col xs={24} lg={10}>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginBottom: 12 }}>
                    <div className="eval-dash-scope-pill">
                      <div className="eval-dash-scope-pill-label">影响源用例数</div>
                      <div className="eval-dash-scope-pill-val">{badcase?.affected ?? 0}</div>
                    </div>
                    <div className="eval-dash-scope-pill">
                      <div className="eval-dash-scope-pill-label">独立问题数</div>
                      <div className="eval-dash-scope-pill-val">{badcase?.issues ?? 0}</div>
                    </div>
                    <div className="eval-dash-scope-pill">
                      <div className="eval-dash-scope-pill-label">未解决问题</div>
                      <div className="eval-dash-scope-pill-val">{badcase?.open ?? 0}</div>
                    </div>
                    <div className="eval-dash-scope-pill">
                      <div className="eval-dash-scope-pill-label">实际执行失败次数</div>
                      <div className="eval-dash-scope-pill-val">{badcase?.failures ?? 0}</div>
                    </div>
                    <div className="eval-dash-scope-pill">
                      <div className="eval-dash-scope-pill-label">诊断缺失（次生单列）</div>
                      <div className="eval-dash-scope-pill-val">{badcase?.missing_diagnosis ?? 0}</div>
                    </div>
                    <div className="eval-dash-scope-pill">
                      <div className="eval-dash-scope-pill-label">误通过 / 重复发生</div>
                      <div className="eval-dash-scope-pill-val" style={{ fontSize: 16 }}>
                        {badcase?.false_positive ?? 0} / {badcase?.repeated ?? 0}
                      </div>
                    </div>
                  </div>
                </Col>

                <Col xs={24} lg={14}>
                  <Typography.Text strong style={{ fontSize: 13 }}>
                    Badcase 一级主因分布（按受影响源用例去重，点击下钻）
                  </Typography.Text>
                  <div style={{ marginTop: 8 }}>
                    {badcaseCauses.length === 0 ? (
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        当前筛选范围内暂无 Badcase 记录
                      </Typography.Text>
                    ) : (
                      badcaseCauses.map(([code, cnt]) => (
                        <div
                          key={code}
                          className="eval-dash-cause-row"
                          onClick={() =>
                            navigate(
                              buildDrillUrl({
                                snapshotId: snapId,
                                filterId,
                                kind: 'badcase',
                                cause: code,
                              }),
                            )
                          }
                        >
                          <span style={{ width: 150, fontSize: 12.5, color: '#334155' }}>
                            <Tag style={{ marginRight: 6 }}>{code}</Tag>
                            {BADCASE_CAUSE_LABELS[code] || code}
                          </span>
                          <div className="eval-dash-cause-bar-track">
                            <div
                              className="eval-dash-cause-bar-fill"
                              style={{ width: `${Math.max(4, Math.round((cnt / maxCauseCount) * 100))}%` }}
                            />
                          </div>
                          <span style={{ width: 96, textAlign: 'right', fontSize: 12, color: '#475569' }}>
                            <strong>{cnt}</strong> 例 / {badcase?.cause_issues?.[code] ?? cnt} 题
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                </Col>
              </Row>

              <Row gutter={[16, 16]}>
                <Col xs={24} lg={12}>
                  {renderUsageBox('业务数字人消耗（分账）', 'blue', usage?.business, true)}
                </Col>
                <Col xs={24} lg={12}>
                  {renderUsageBox('评测 Agent 自身消耗（独立分账）', 'purple', usage?.evaluator, false)}
                </Col>
              </Row>
            </Card>
          </>
        )}

        {/* Metric Display Configuration Drawer */}
        <Drawer
          open={cfgOpen}
          onClose={() => setCfgOpen(false)}
          width={680}
          title="评测指标展示配置（规则编码与计算公式由后端统一版本控制）"
          extra={
            <Button type="primary" loading={cfgSaving} onClick={saveDefinitions}>
              保存配置
            </Button>
          }
        >
          <Table
            rowKey="code"
            size="small"
            pagination={false}
            dataSource={cfgItems}
            columns={[
              {
                title: '编码（只读）',
                dataIndex: 'code',
                width: 155,
                render: (v: string) => <code>{v}</code>,
              },
              {
                title: '展示名称',
                dataIndex: 'name',
                render: (v: string, r: EvalMetricDefinition, idx: number) => (
                  <Input
                    size="small"
                    value={v}
                    onChange={(e) => {
                      const next = [...cfgItems]
                      next[idx] = { ...r, name: e.target.value }
                      setCfgItems(next)
                    }}
                  />
                ),
              },
              {
                title: '顺序',
                dataIndex: 'position',
                width: 78,
                render: (v: number, r: EvalMetricDefinition, idx: number) => (
                  <InputNumber
                    size="small"
                    min={1}
                    max={999}
                    style={{ width: 64 }}
                    value={v}
                    onChange={(val) => {
                      const next = [...cfgItems]
                      next[idx] = { ...r, position: Number(val || 1) }
                      setCfgItems(next)
                    }}
                  />
                ),
              },
              {
                title: '下钻目标',
                dataIndex: 'target',
                width: 135,
                render: (v: string, r: EvalMetricDefinition, idx: number) => (
                  <Select
                    size="small"
                    style={{ width: 122 }}
                    value={v}
                    options={TARGET_OPTIONS}
                    onChange={(val) => {
                      const next = [...cfgItems]
                      next[idx] = { ...r, target: val }
                      setCfgItems(next)
                    }}
                  />
                ),
              },
              {
                title: '启用',
                dataIndex: 'enabled',
                width: 66,
                render: (v: boolean, r: EvalMetricDefinition, idx: number) => (
                  <Switch
                    size="small"
                    checked={v}
                    onChange={(checked) => {
                      const next = [...cfgItems]
                      next[idx] = { ...r, enabled: checked }
                      setCfgItems(next)
                    }}
                  />
                ),
              },
            ]}
          />
        </Drawer>
      </div>
    </Spin>
  )
}
