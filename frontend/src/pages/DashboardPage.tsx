import React, { useEffect, useState } from 'react'
import { Card, Col, Progress, Row, Segmented, Space, Spin, Table, Tag, Tooltip, Typography } from 'antd'
import { ArrowRightOutlined } from '@ant-design/icons'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { EvaluationDashboard } from '../components/EvaluationDashboard'

interface Props {
  projectId?: string
}

const rateColor = (val: number, good = 75, warn = 55) =>
  val >= good ? '#16a34a' : val >= warn ? '#d97706' : '#dc2626'

const rateTagColor = (val: number, good = 75, warn = 55) =>
  val >= good ? 'green' : val >= warn ? 'orange' : 'red'

const fmtMs = (ms: number) => {
  if (!ms || ms <= 0) return '0ms'
  if (ms < 1000) return `${Math.round(ms)}ms`
  return `${(ms / 1000).toFixed(ms >= 10000 ? 1 : 2)}s`
}

const fmtTokens = (tok: number) => {
  if (!tok || tok <= 0) return '0'
  if (tok >= 1_000_000) return `${(tok / 1_000_000).toFixed(2)}M`
  if (tok >= 1_000) return `${(tok / 1_000).toFixed(1)}K`
  return String(tok)
}

const CAP_COLORS: Record<string, string> = {
  midscene_vision: '#7c3aed',
  react_diagnosis: '#2563eb',
  silent_audit: '#0891b2',
  ai_translate: '#0d9488',
  case_generation: '#f59e0b',
}

export const DashboardPage: React.FC<Props> = ({ projectId }) => {
  const [searchParams, setSearchParams] = useSearchParams()
  const activeView = searchParams.get('view') === 'legacy' ? 'legacy' : 'evaluation'
  const [data, setData] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [windowDays, setWindowDays] = useState<number>(7)
  const [trendMode, setTrendMode] = useState<'calls' | 'cost' | 'p95'>('calls')
  const navigate = useNavigate()

  useEffect(() => {
    if (activeView !== 'legacy') return
    setLoading(true)
    api
      .getProcessDashboard(projectId, windowDays)
      .then(setData)
      .finally(() => setLoading(false))
  }, [projectId, windowDays, activeView])

  const switchView = (val: string | number) => {
    const next = new URLSearchParams(searchParams)
    if (val === 'legacy') {
      next.set('view', 'legacy')
      next.delete('snapshot_id')
      next.delete('filter_id')
    } else {
      next.set('view', 'evaluation')
    }
    setSearchParams(next)
  }

  const drill = (params: Record<string, string | undefined>) => {
    const qs = new URLSearchParams()
    qs.set('view', 'legacy')
    Object.entries(params).forEach(([k, v]) => {
      if (v) qs.set(k, v)
    })
    navigate(`/process-records${qs.toString() ? `?${qs.toString()}` : ''}`)
  }

  if (activeView === 'evaluation') {
    return (
      <div>
        <div
          style={{
            marginBottom: 14,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: 10,
          }}
        >
          <Segmented
            value={activeView}
            onChange={switchView}
            options={[
              { label: '自动化效果评测', value: 'evaluation' },
              { label: '原有指标', value: 'legacy' },
            ]}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12.5 }}>
            基于线上真实业务事实、逐用例独立轮次与不可变快照计算 · 与原有采纳指标独立展示
          </Typography.Text>
        </div>
        <EvaluationDashboard projectId={projectId} />
      </div>
    )
  }

  const gen = data?.generation || {}
  const exec = data?.execution || {}
  const domainStats: any[] = data?.domain_stats || []
  const ops = data?.operations || {}
  const cost = ops.cost || {}
  const perf = ops.performance || {}
  const usage = ops.usage || {}
  const opsTrend: any[] = ops.daily_ops_trend || []
  const byCapability: any[] = cost.by_capability || []
  const byModel: any[] = cost.by_model || []
  const byEngine: any[] = perf.by_engine || []
  const slowCases: any[] = perf.slow_cases || []
  const byTool: any[] = usage.by_tool || []

  const genTotal = Math.max(1, gen.total_generated || 0)
  const alertTotal = Math.max(1, exec.alert_total || 0)
  const maxTrendVal = Math.max(
    1,
    ...opsTrend.map((d) =>
      trendMode === 'calls'
        ? (d.llm_calls || 0) + (d.case_execs || 0)
        : trendMode === 'cost'
          ? Number(d.cost_cny || 0)
          : Number(d.case_p95_ms || 0),
    ),
  )

  return (
    <Spin spinning={loading}>
      <div
        style={{
          marginBottom: 14,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 10,
        }}
      >
        <Space size={12} wrap>
          <Segmented
            value={activeView}
            onChange={switchView}
            options={[
              { label: '自动化效果评测', value: 'evaluation' },
              { label: '原有指标', value: 'legacy' },
            ]}
          />
          <Typography.Text type="secondary" style={{ fontSize: 13 }}>
            聚焦 UI 自动化质量、成本、性能与调用量观测 ·{' '}
            <strong>点击质量指标卡或业务域行可下钻过程明细</strong>
          </Typography.Text>
        </Space>
        <Space size={12}>
          <Segmented
            size="small"
            value={windowDays}
            onChange={(v) => setWindowDays(Number(v))}
            options={[
              { label: '近 7 天', value: 7 },
              { label: '近 14 天', value: 14 },
              { label: '近 30 天', value: 30 },
            ]}
          />
          <a onClick={() => drill({})}>
            查看全部过程明细 <ArrowRightOutlined />
          </a>
        </Space>
      </div>

      {/* SECTION 1: Phase 03 - Automated Case Generation Quality (4 Core Rates) */}
      <Card
        title={
          <Space>
            <Tag color="blue" style={{ margin: 0 }}>
              阶段 03
            </Tag>
            <span>自动化用例生成质量</span>
          </Space>
        }
        extra={
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            共生成 {gen.total_generated ?? 0} 条脚本 · 综合采纳率{' '}
            <strong style={{ color: '#1677ff' }}>{gen.total_adopt_rate ?? 0}%</strong>
          </Typography.Text>
        }
        style={{ marginBottom: 16 }}
      >
        <Row gutter={[16, 16]} style={{ marginBottom: 18 }}>
          <Col xs={24} sm={12} lg={6}>
            <div
              onClick={() => drill({ stage: 'UI_GEN', adoption_stage: 'FIRST_PASS' })}
              style={{
                padding: '14px 16px',
                borderRadius: 10,
                border: '1px solid #e6eaf0',
                background: '#fafcff',
                cursor: 'pointer',
              }}
            >
              <div style={{ fontSize: 12.5, color: '#64748b', marginBottom: 4 }}>
                一次采纳率（免改直接通过）
              </div>
              <div
                style={{
                  fontSize: 28,
                  fontWeight: 700,
                  color: rateColor(gen.first_adopt_rate ?? 0, 70, 50),
                }}
              >
                {gen.first_adopt_rate ?? 0}%
              </div>
              <Progress
                percent={gen.first_adopt_rate ?? 0}
                showInfo={false}
                size="small"
                strokeColor={rateColor(gen.first_adopt_rate ?? 0, 70, 50)}
              />
              <div style={{ fontSize: 12, color: '#64748b', marginTop: 4 }}>
                {gen.first_adopt_count ?? 0} / {gen.total_generated ?? 0} 条未提修改直接采纳
              </div>
            </div>
          </Col>

          <Col xs={24} sm={12} lg={6}>
            <div
              onClick={() => drill({ stage: 'UI_GEN', adoption_stage: 'SECOND_PASS' })}
              style={{
                padding: '14px 16px',
                borderRadius: 10,
                border: '1px solid #e6eaf0',
                background: '#fafcff',
                cursor: 'pointer',
              }}
            >
              <div style={{ fontSize: 12.5, color: '#64748b', marginBottom: 4 }}>
                二次采纳率（修改后重审通过）
              </div>
              <div style={{ fontSize: 28, fontWeight: 700, color: '#1677ff' }}>
                {gen.second_adopt_rate ?? 0}%
              </div>
              <Progress
                percent={gen.second_adopt_rate ?? 0}
                showInfo={false}
                size="small"
                strokeColor="#1677ff"
              />
              <div style={{ fontSize: 12, color: '#64748b', marginTop: 4 }}>
                {gen.second_adopt_count ?? 0} / {gen.total_generated ?? 0} 条 · 综合采纳{' '}
                <strong>{gen.total_adopt_rate ?? 0}%</strong>
              </div>
            </div>
          </Col>

          <Col xs={24} sm={12} lg={6}>
            <div
              onClick={() => drill({ stage: 'UI_GEN' })}
              style={{
                padding: '14px 16px',
                borderRadius: 10,
                border: '1px solid #e6eaf0',
                background: '#fafcff',
                cursor: 'pointer',
              }}
            >
              <div style={{ fontSize: 12.5, color: '#64748b', marginBottom: 4 }}>
                自动化覆盖率
              </div>
              <div
                style={{
                  fontSize: 28,
                  fontWeight: 700,
                  color: rateColor(gen.coverage_rate ?? 0, 80, 60),
                }}
              >
                {gen.coverage_rate ?? 0}%
              </div>
              <Progress
                percent={gen.coverage_rate ?? 0}
                showInfo={false}
                size="small"
                strokeColor={rateColor(gen.coverage_rate ?? 0, 80, 60)}
              />
              <div style={{ fontSize: 12, color: '#64748b', marginTop: 4 }}>
                已覆盖 {gen.covered_manual_cases ?? 0} / {gen.target_manual_cases ?? 0} 条待自动化手工 Case
              </div>
            </div>
          </Col>

          <Col xs={24} sm={12} lg={6}>
            <div
              onClick={() => drill({ stage: 'UI_GEN', accurate: 'true' })}
              style={{
                padding: '14px 16px',
                borderRadius: 10,
                border: '1px solid #e6eaf0',
                background: '#fafcff',
                cursor: 'pointer',
              }}
            >
              <div style={{ fontSize: 12.5, color: '#64748b', marginBottom: 4 }}>
                生成准确率（静态门禁 + 首次可执行）
              </div>
              <div
                style={{
                  fontSize: 28,
                  fontWeight: 700,
                  color: rateColor(gen.accuracy_rate ?? 0, 85, 65),
                }}
              >
                {gen.accuracy_rate ?? 0}%
              </div>
              <Progress
                percent={gen.accuracy_rate ?? 0}
                showInfo={false}
                size="small"
                strokeColor={rateColor(gen.accuracy_rate ?? 0, 85, 65)}
              />
              <div style={{ fontSize: 12, color: '#64748b', marginTop: 4 }}>
                {gen.accurate_count ?? 0} / {gen.total_generated ?? 0} 条首次即通过 Lint 与核对
              </div>
            </div>
          </Col>
        </Row>

        {/* Adoption Breakdown Stacked Bar */}
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: '#64748b', marginBottom: 6 }}>
            <span>Review 采纳分布（点击任意色段下钻明细）</span>
            <Space size={14}>
              <span>🟢 一次采纳 {gen.first_adopt_count ?? 0}</span>
              <span>🔵 二次采纳 {gen.second_adopt_count ?? 0}</span>
              <span>🟠 待修改 {gen.needs_revision_count ?? 0}</span>
              <span>🔴 驳回 {gen.rejected_count ?? 0}</span>
            </Space>
          </div>
          <div style={{ display: 'flex', height: 14, borderRadius: 99, overflow: 'hidden', background: '#f1f5f9' }}>
            <Tooltip title={`一次直接采纳：${gen.first_adopt_count ?? 0} 条（点击下钻）`}>
              <div
                onClick={() => drill({ stage: 'UI_GEN', adoption_stage: 'FIRST_PASS' })}
                style={{
                  width: `${((gen.first_adopt_count || 0) / genTotal) * 100}%`,
                  background: '#22c55e',
                  cursor: 'pointer',
                }}
              />
            </Tooltip>
            <Tooltip title={`修改后二次采纳：${gen.second_adopt_count ?? 0} 条（点击下钻）`}>
              <div
                onClick={() => drill({ stage: 'UI_GEN', adoption_stage: 'SECOND_PASS' })}
                style={{
                  width: `${((gen.second_adopt_count || 0) / genTotal) * 100}%`,
                  background: '#3b82f6',
                  cursor: 'pointer',
                }}
              />
            </Tooltip>
            <Tooltip title={`提出修改要求待重审：${gen.needs_revision_count ?? 0} 条（点击下钻）`}>
              <div
                onClick={() => drill({ stage: 'UI_GEN', adoption_stage: 'NEEDS_REVISION' })}
                style={{
                  width: `${((gen.needs_revision_count || 0) / genTotal) * 100}%`,
                  background: '#f59e0b',
                  cursor: 'pointer',
                }}
              />
            </Tooltip>
            <Tooltip title={`未采纳/驳回：${gen.rejected_count ?? 0} 条（点击下钻）`}>
              <div
                onClick={() => drill({ stage: 'UI_GEN', adoption_stage: 'REJECTED' })}
                style={{
                  width: `${((gen.rejected_count || 0) / genTotal) * 100}%`,
                  background: '#ef4444',
                  cursor: 'pointer',
                }}
              />
            </Tooltip>
          </div>
        </div>
      </Card>

      {/* SECTION 2: Phase 04 - Automated Execution Quality (Alert Accuracy & Defect Recall) */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} lg={12}>
          <Card
            title={
              <Space>
                <Tag color="purple" style={{ margin: 0 }}>
                  阶段 04
                </Tag>
                <span>告警准确率</span>
              </Space>
            }
            extra={
              <a onClick={() => drill({ stage: 'UI_ALERT' })}>查看全部告警 →</a>
            }
          >
            <Row align="middle" gutter={16}>
              <Col span={10} style={{ textAlign: 'center' }}>
                <Progress
                  type="dashboard"
                  percent={exec.alert_accuracy_rate ?? 0}
                  strokeColor={rateColor(exec.alert_accuracy_rate ?? 0, 80, 60)}
                  format={(p) => <span style={{ fontWeight: 700 }}>{p}%</span>}
                />
                <div style={{ fontSize: 12, color: '#64748b' }}>真实有效告警 / 失败告警总数</div>
              </Col>
              <Col span={14}>
                <div
                  onClick={() => drill({ stage: 'UI_ALERT', alert_verdict: 'VALID_ISSUE' })}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 8,
                    background: '#f0fdf4',
                    border: '1px solid #bbf7d0',
                    marginBottom: 10,
                    cursor: 'pointer',
                    display: 'flex',
                    justifyContent: 'space-between',
                  }}
                >
                  <span>真实有效问题告警</span>
                  <strong style={{ color: '#15803d' }}>{exec.valid_alert_count ?? 0} 条</strong>
                </div>
                <div
                  onClick={() => drill({ stage: 'UI_ALERT', alert_verdict: 'FALSE_ALARM' })}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 8,
                    background: '#fff1f0',
                    border: '1px solid #ffa39e',
                    marginBottom: 10,
                    cursor: 'pointer',
                    display: 'flex',
                    justifyContent: 'space-between',
                  }}
                >
                  <span>误报 / 假告警（脚本脆弱/环境抖动）</span>
                  <strong style={{ color: '#cf1322' }}>{exec.false_alarm_count ?? 0} 条</strong>
                </div>
                <div style={{ fontSize: 12, color: '#64748b' }}>
                  失败告警总数：{exec.alert_total ?? 0} 条 · 待确认 {exec.pending_alert_count ?? 0} 条（误报率{' '}
                  {Math.round(((exec.false_alarm_count || 0) / alertTotal) * 100)}%）
                </div>
              </Col>
            </Row>
          </Card>
        </Col>

        <Col xs={24} lg={12}>
          <Card
            title={
              <Space>
                <Tag color="purple" style={{ margin: 0 }}>
                  阶段 04
                </Tag>
                <span>过程问题召回率</span>
              </Space>
            }
            extra={
              <a onClick={() => drill({ stage: 'DEFECT_RECALL' })}>查看问题明细 →</a>
            }
          >
            <Row align="middle" gutter={16}>
              <Col span={10} style={{ textAlign: 'center' }}>
                <Progress
                  type="dashboard"
                  percent={exec.recall_rate ?? 0}
                  strokeColor={rateColor(exec.recall_rate ?? 0, 65, 45)}
                  format={(p) => <span style={{ fontWeight: 700 }}>{p}%</span>}
                />
                <div style={{ fontSize: 12, color: '#64748b' }}>自动化发现问题 / 全过程总问题</div>
              </Col>
              <Col span={14}>
                <div
                  onClick={() => drill({ stage: 'DEFECT_RECALL', found_by: 'AUTO' })}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 8,
                    background: '#eff6ff',
                    border: '1px solid #bfdbfe',
                    marginBottom: 10,
                    cursor: 'pointer',
                    display: 'flex',
                    justifyContent: 'space-between',
                  }}
                >
                  <span>自动化成功发现问题</span>
                  <strong style={{ color: '#1d4ed8' }}>{exec.auto_found_defects ?? 0} 个</strong>
                </div>
                <div
                  onClick={() => drill({ stage: 'DEFECT_RECALL', found_by: 'MANUAL' })}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 8,
                    background: '#fffbeb',
                    border: '1px solid #fde68a',
                    marginBottom: 10,
                    cursor: 'pointer',
                    display: 'flex',
                    justifyContent: 'space-between',
                  }}
                >
                  <span>非自动化发现（手工 / 线上漏测）</span>
                  <strong style={{ color: '#b45309' }}>{exec.non_auto_found_defects ?? 0} 个</strong>
                </div>
                <div style={{ fontSize: 12, color: '#64748b' }}>
                  漏测中可自动化召回比例：
                  <strong
                    style={{
                      color: (exec.missed_auto_ratio ?? 0) < 60 ? '#16a34a' : '#dc2626',
                      marginLeft: 4,
                    }}
                  >
                    {exec.missed_auto_ratio ?? 0}%
                  </strong>{' '}
                  （{exec.missed_auto_catchable ?? 0}/{exec.non_auto_found_defects ?? 0}，目标 &lt; 60%）
                </div>
              </Col>
            </Row>
          </Card>
        </Col>
      </Row>

      {/* SECTION 3: Cost, Performance & Call Volume Observability */}
      <Card
        title={
          <Space>
            <Tag color="cyan" style={{ margin: 0 }}>
              运行观测
            </Tag>
            <span>成本 · 性能 · 调用量（近 {ops.window_days ?? windowDays} 天）</span>
          </Space>
        }
        extra={
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            数据源：SDK 实时埋点（<code>sdk.llm_call</code> / <code>sdk.case_exec</code> / <code>sdk.tool_call</code>）+ 执行记录去重聚合
          </Typography.Text>
        }
        style={{ marginBottom: 16 }}
      >
        {/* 4 Core Cost / Performance / Volume KPI Cards */}
        <Row gutter={[16, 16]} style={{ marginBottom: 18 }}>
          <Col xs={24} sm={12} lg={6}>
            <div
              style={{
                padding: '14px 16px',
                borderRadius: 10,
                border: '1px solid #e6eaf0',
                background: '#fafcff',
                height: '100%',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12.5, color: '#64748b', marginBottom: 4 }}>
                <span>AI 预估总成本</span>
                <Tag color={(cost.wasted_ratio_pct ?? 0) > 15 ? 'red' : 'default'} style={{ margin: 0, fontSize: 11 }}>
                  浪费占比 {cost.wasted_ratio_pct ?? 0}%
                </Tag>
              </div>
              <div style={{ fontSize: 26, fontWeight: 700, color: '#0f172a' }}>
                ¥{Number(cost.estimated_cost_cny ?? 0).toFixed(4)}
              </div>
              <div style={{ fontSize: 12, color: '#475569', marginTop: 6 }}>
                总 Token：<strong>{fmtTokens(cost.total_tokens ?? 0)}</strong>（入 {fmtTokens(cost.prompt_tokens ?? 0)} / 出 {fmtTokens(cost.completion_tokens ?? 0)}）
              </div>
              <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
                单条用例均摊：<strong>¥{Number(cost.avg_cost_per_case_cny ?? 0).toFixed(4)}</strong>（{fmtTokens(cost.avg_tokens_per_case ?? 0)} tok）
              </div>
            </div>
          </Col>

          <Col xs={24} sm={12} lg={6}>
            <div
              style={{
                padding: '14px 16px',
                borderRadius: 10,
                border: '1px solid #e6eaf0',
                background: '#fafcff',
                height: '100%',
              }}
            >
              <div style={{ fontSize: 12.5, color: '#64748b', marginBottom: 4 }}>
                用例执行性能（P50 / P95）
              </div>
              <div style={{ fontSize: 26, fontWeight: 700, color: '#1677ff' }}>
                {fmtMs(perf.case_p50_ms ?? 0)}{' '}
                <span style={{ fontSize: 15, fontWeight: 600, color: '#64748b' }}>
                  / P95 {fmtMs(perf.case_p95_ms ?? 0)}
                </span>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                {byEngine.map((e) => (
                  <Tag key={e.engine} color={e.engine === 'midscene-yaml' ? 'purple' : 'blue'} style={{ margin: 0, fontSize: 11 }}>
                    {e.label} P95 {fmtMs(e.p95_ms)} ({e.count}条)
                  </Tag>
                ))}
                {byEngine.length === 0 && (
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>暂无引擎耗时数据</Typography.Text>
                )}
              </div>
            </div>
          </Col>

          <Col xs={24} sm={12} lg={6}>
            <div
              style={{
                padding: '14px 16px',
                borderRadius: 10,
                border: '1px solid #e6eaf0',
                background: '#fafcff',
                height: '100%',
              }}
            >
              <div style={{ fontSize: 12.5, color: '#64748b', marginBottom: 4 }}>
                LLM 推理与报告耗时（P50 / P95）
              </div>
              <div style={{ fontSize: 26, fontWeight: 700, color: '#7c3aed' }}>
                {fmtMs(perf.llm_p50_ms ?? 0)}{' '}
                <span style={{ fontSize: 15, fontWeight: 600, color: '#64748b' }}>
                  / P95 {fmtMs(perf.llm_p95_ms ?? 0)}
                </span>
              </div>
              <div style={{ fontSize: 12, color: '#475569', marginTop: 6 }}>
                报告后处理均值：<strong>{fmtMs(perf.report_avg_ms ?? 0)}</strong>
              </div>
              <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
                翻译 {fmtMs(perf.report_translate_avg_ms ?? 0)} · ReAct 排查 {fmtMs(perf.report_diagnose_avg_ms ?? 0)}
              </div>
            </div>
          </Col>

          <Col xs={24} sm={12} lg={6}>
            <div
              style={{
                padding: '14px 16px',
                borderRadius: 10,
                border: '1px solid #e6eaf0',
                background: '#fafcff',
                height: '100%',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12.5, color: '#64748b', marginBottom: 4 }}>
                <span>调用量与网关健康度</span>
                <Tag color={rateTagColor(usage.llm_success_rate ?? 100, 95, 85)} style={{ margin: 0, fontSize: 11 }}>
                  LLM 成功率 {usage.llm_success_rate ?? 100}%
                </Tag>
              </div>
              <div style={{ fontSize: 26, fontWeight: 700, color: '#0f172a' }}>
                {usage.llm_call_total ?? 0}{' '}
                <span style={{ fontSize: 13, fontWeight: 500, color: '#64748b' }}>
                  次 LLM · {usage.total_case_execs ?? 0} 条执行
                </span>
              </div>
              <div style={{ fontSize: 12, color: '#475569', marginTop: 6 }}>
                执行批次 <strong>{usage.total_runs ?? 0}</strong> · 超时/错 <strong>{(usage.llm_calls_timeout ?? 0) + (usage.llm_calls_error ?? 0)}</strong> 次
              </div>
              <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
                ReAct 工具 <strong>{usage.react_tool_calls ?? 0}</strong> 次 · SLS 查栈 <strong>{usage.sls_query_total ?? 0}</strong> 次（命中 {usage.sls_hit_rate ?? 0}%）
              </div>
            </div>
          </Col>
        </Row>

        {/* Capability Cost Breakdown Bar + Trend + Model & Slow Case Tables */}
        <Row gutter={[16, 16]}>
          <Col xs={24} lg={12}>
            <div style={{ marginBottom: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: '#64748b', marginBottom: 6 }}>
                <span style={{ fontWeight: 600, color: '#334155' }}>成本分布（按能力场景）</span>
                <Space size={10} wrap>
                  {byCapability.map((c) => (
                    <span key={c.capability} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                      <span
                        style={{
                          width: 8,
                          height: 8,
                          borderRadius: 2,
                          background: CAP_COLORS[c.capability] || '#64748b',
                          display: 'inline-block',
                        }}
                      />
                      {c.label} {c.cost_pct}%
                    </span>
                  ))}
                </Space>
              </div>
              <div style={{ display: 'flex', height: 12, borderRadius: 99, overflow: 'hidden', background: '#f1f5f9' }}>
                {byCapability.map((c) => (
                  <Tooltip
                    key={c.capability}
                    title={`${c.label}：¥${c.cost_cny}（${c.cost_pct}%）· ${fmtTokens(c.total_tokens)} tok · ${c.calls} 次 · P95 ${fmtMs(c.p95_ms)}`}
                  >
                    <div
                      style={{
                        width: `${Math.max(c.cost_pct, c.cost_cny > 0 ? 2 : 0)}%`,
                        background: CAP_COLORS[c.capability] || '#64748b',
                      }}
                    />
                  </Tooltip>
                ))}
              </div>
            </div>

            <Table
              rowKey="model"
              size="small"
              pagination={false}
              dataSource={byModel}
              locale={{ emptyText: '暂无模型调用数据' }}
              columns={[
                { title: '模型', dataIndex: 'model', ellipsis: true, render: (v: string) => <code style={{ fontSize: 12 }}>{v}</code> },
                { title: '调用量', dataIndex: 'calls', width: 72, align: 'right' as const },
                {
                  title: 'Token (入/出)',
                  width: 145,
                  align: 'right' as const,
                  render: (_: any, r: any) => (
                    <span style={{ fontSize: 12 }}>
                      {fmtTokens(r.prompt_tokens)} / {fmtTokens(r.completion_tokens)}
                    </span>
                  ),
                },
                {
                  title: '预估成本',
                  dataIndex: 'cost_cny',
                  width: 90,
                  align: 'right' as const,
                  render: (v: number) => <strong>¥{Number(v).toFixed(4)}</strong>,
                },
                {
                  title: '占比',
                  dataIndex: 'cost_pct',
                  width: 68,
                  align: 'right' as const,
                  render: (v: number) => <Tag style={{ margin: 0 }}>{v}%</Tag>,
                },
              ]}
            />
          </Col>

          <Col xs={24} lg={12}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <span style={{ fontSize: 12, fontWeight: 600, color: '#334155' }}>每日运行趋势</span>
              <Segmented
                size="small"
                value={trendMode}
                onChange={(v) => setTrendMode(v as any)}
                options={[
                  { label: '调用量', value: 'calls' },
                  { label: '成本 ¥', value: 'cost' },
                  { label: 'P95 耗时', value: 'p95' },
                ]}
              />
            </div>

            {/* Compact Lightweight Trend Bars */}
            <div
              style={{
                display: 'flex',
                alignItems: 'flex-end',
                gap: 6,
                height: 86,
                padding: '10px 8px 4px',
                borderRadius: 8,
                background: '#f8fafc',
                border: '1px solid #eef2f7',
                marginBottom: 12,
              }}
            >
              {opsTrend.slice(-14).map((d) => {
                const rawVal =
                  trendMode === 'calls'
                    ? (d.llm_calls || 0) + (d.case_execs || 0)
                    : trendMode === 'cost'
                      ? Number(d.cost_cny || 0)
                      : Number(d.case_p95_ms || 0)
                const hPct = Math.max(rawVal > 0 ? 12 : 4, Math.round((rawVal / maxTrendVal) * 100))
                const barColor =
                  trendMode === 'calls' ? '#1677ff' : trendMode === 'cost' ? '#7c3aed' : '#0891b2'
                return (
                  <Tooltip
                    key={d.full_date}
                    title={`${d.full_date}｜执行 ${d.case_execs} 条 · LLM ${d.llm_calls} 次 · Token ${fmtTokens(d.total_tokens)} · 成本 ¥${d.cost_cny} · 用例 P95 ${fmtMs(d.case_p95_ms)}`}
                  >
                    <div
                      style={{
                        flex: 1,
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'center',
                        height: '100%',
                        justifyContent: 'flex-end',
                        minWidth: 0,
                      }}
                    >
                      <div
                        style={{
                          width: '72%',
                          maxWidth: 26,
                          height: `${hPct}%`,
                          borderRadius: '4px 4px 2px 2px',
                          background: rawVal > 0 ? barColor : '#e2e8f0',
                          transition: 'height 0.2s',
                        }}
                      />
                      <span style={{ fontSize: 10, color: '#64748b', marginTop: 4, whiteSpace: 'nowrap' }}>
                        {d.date}
                      </span>
                    </div>
                  </Tooltip>
                )
              })}
            </div>

            {/* ReAct Tools + Top Slow Cases */}
            {byTool.length > 0 && (
              <div style={{ marginBottom: 10, display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                <span style={{ fontSize: 12, color: '#64748b' }}>ReAct 工具调用：</span>
                {byTool.map((t) => (
                  <Tag
                    key={t.tool_name}
                    color={t.tool_name === 'http_sls_query' ? 'volcano' : 'geekblue'}
                    style={{ margin: 0, fontSize: 11 }}
                  >
                    {t.label} {t.calls}次 (P95 {fmtMs(t.p95_ms)})
                  </Tag>
                ))}
              </div>
            )}

            <Table
              rowKey={(r, i) => `${r.case_name}-${i}`}
              size="small"
              pagination={false}
              dataSource={slowCases}
              locale={{ emptyText: '暂无慢用例记录' }}
              columns={[
                { title: 'Top 慢用例', dataIndex: 'case_name', ellipsis: true },
                {
                  title: '引擎',
                  dataIndex: 'engine',
                  width: 96,
                  render: (v: string) => (
                    <Tag color={v === 'midscene-yaml' ? 'purple' : 'blue'} style={{ margin: 0, fontSize: 11 }}>
                      {v === 'midscene-yaml' ? 'YAML' : 'PW'}
                    </Tag>
                  ),
                },
                {
                  title: '耗时',
                  dataIndex: 'duration_ms',
                  width: 76,
                  align: 'right' as const,
                  render: (v: number) => (
                    <strong style={{ color: v >= 15000 ? '#dc2626' : '#0f172a' }}>{fmtMs(v)}</strong>
                  ),
                },
              ]}
            />
          </Col>
        </Row>
      </Card>

      {/* SECTION 4: Business Domain 6-Metric Quality Benchmark Table */}
      <Card
        title="按业务域核心指标达标视图（点击任意业务域或指标下钻明细）"
        extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>绿=达标 · 黄=预警 · 红=待优化</Typography.Text>}
      >
        <Table
          rowKey="domain_module"
          size="small"
          pagination={false}
          dataSource={domainStats}
          columns={[
            {
              title: '业务域',
              dataIndex: 'domain_module',
              render: (v: string) => (
                <a style={{ fontWeight: 600 }} onClick={() => drill({ domain_module: v })}>
                  {v}
                </a>
              ),
            },
            {
              title: '一次采纳率',
              render: (_, r) => (
                <Tag
                  color={rateTagColor(r.first_adopt_rate, 70, 50)}
                  style={{ cursor: 'pointer' }}
                  onClick={() => drill({ stage: 'UI_GEN', domain_module: r.domain_module, adoption_stage: 'FIRST_PASS' })}
                >
                  {r.first_adopt_rate}%
                </Tag>
              ),
            },
            {
              title: '二次采纳率',
              render: (_, r) => (
                <Tag
                  color="blue"
                  style={{ cursor: 'pointer' }}
                  onClick={() => drill({ stage: 'UI_GEN', domain_module: r.domain_module, adoption_stage: 'SECOND_PASS' })}
                >
                  {r.second_adopt_rate}%
                </Tag>
              ),
            },
            {
              title: '自动化覆盖率',
              render: (_, r) => (
                <Tag
                  color={rateTagColor(r.coverage_rate, 80, 60)}
                  style={{ cursor: 'pointer' }}
                  onClick={() => drill({ stage: 'UI_GEN', domain_module: r.domain_module })}
                >
                  {r.coverage_rate}%
                </Tag>
              ),
            },
            {
              title: '生成准确率',
              render: (_, r) => (
                <Tag
                  color={rateTagColor(r.accuracy_rate, 85, 65)}
                  style={{ cursor: 'pointer' }}
                  onClick={() => drill({ stage: 'UI_GEN', domain_module: r.domain_module, accurate: 'true' })}
                >
                  {r.accuracy_rate}%
                </Tag>
              ),
            },
            {
              title: '告警准确率',
              render: (_, r) => (
                <Tag
                  color={rateTagColor(r.alert_accuracy_rate, 80, 60)}
                  style={{ cursor: 'pointer' }}
                  onClick={() => drill({ stage: 'UI_ALERT', domain_module: r.domain_module })}
                >
                  {r.alert_accuracy_rate}%
                </Tag>
              ),
            },
            {
              title: '过程问题召回率',
              render: (_, r) => (
                <Tag
                  color={rateTagColor(r.recall_rate, 65, 45)}
                  style={{ cursor: 'pointer' }}
                  onClick={() => drill({ stage: 'DEFECT_RECALL', domain_module: r.domain_module })}
                >
                  {r.recall_rate}%
                </Tag>
              ),
            },
          ]}
        />
      </Card>
    </Spin>
  )
}
