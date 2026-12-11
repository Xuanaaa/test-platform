import React, { useEffect, useMemo, useState } from 'react'
import {
  Badge,
  Button,
  Card,
  Drawer,
  Input,
  message,
  Progress,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import {
  CloudUploadOutlined,
  EyeOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { UiExecutionRun } from '../types'

interface Props {
  projectId?: string
  projectKey?: string
  versionId?: string
}

const buildSampleJson = (projectKey: string) =>
  JSON.stringify(
    {
      project_key: projectKey || 'mall-trade',
      repo_key: 'mall-e2e',
      run_key: `json-run-${new Date().toISOString().slice(11, 19).replace(/:/g, '')}`,
      branch: 'release/2.4',
      plan_key: 'nightly-regression',
      trigger_type: 'API',
      env_name: 'staging',
      runner_node: 'external-ci-runner',
      duration_ms: 28400,
      case_records: [
        {
          case_name: '订单结算 - 核对满减后实付金额并提交订单',
          module_name: 'order',
          engine_type: 'PW',
          status: 'PASSED',
          duration_ms: 6400,
          step_snapshots: [
            {
              index: 1,
              title: '进入订单确认页并核对满 300 减 50',
              action: 'test.step: verifyOrderSummary',
              status: 'PASSED',
              duration_ms: 2200,
              time_offset: '00:02.2',
              changed: false,
            },
          ],
        },
      ],
    },
    null,
    2,
  )

export const UiRunsPage: React.FC<Props> = ({ projectId, projectKey, versionId }) => {
  const navigate = useNavigate()
  const [runs, setRuns] = useState<UiExecutionRun[]>([])
  const [loading, setLoading] = useState(false)
  const [keyword, setKeyword] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('ALL')
  const [triggerFilter, setTriggerFilter] = useState<string | undefined>()
  const [ingestOpen, setIngestOpen] = useState(false)
  const [jsonText, setJsonText] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [simulating, setSimulating] = useState(false)

  const loadRuns = async (silent = false) => {
    if (!silent) setLoading(true)
    try {
      const list = await api.listUiRuns(projectId, versionId)
      setRuns(list)
    } finally {
      if (!silent) setLoading(false)
    }
  }

  useEffect(() => {
    loadRuns()
  }, [projectId, versionId])

  // Auto-poll every 2.5s whenever any execution plan is currently RUNNING
  const hasRunningPlan = useMemo(() => runs.some((r) => r.status === 'RUNNING'), [runs])
  useEffect(() => {
    if (!hasRunningPlan) return
    const timer = window.setInterval(() => loadRuns(true), 2500)
    return () => window.clearInterval(timer)
  }, [hasRunningPlan, projectId, versionId])

  const counts = useMemo(() => {
    let running = 0
    let passed = 0
    let failed = 0
    runs.forEach((r) => {
      if (r.status === 'RUNNING') running += 1
      else if (r.status === 'PASSED') passed += 1
      else failed += 1
    })
    return { all: runs.length, running, passed, failed }
  }, [runs])

  const filteredRuns = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    const list = runs.filter((r) => {
      if (statusFilter !== 'ALL' && r.status !== statusFilter) return false
      if (triggerFilter && r.trigger_type !== triggerFilter) return false
      if (!kw) return true
      const rName = String(r.summary_json?.reportName || '').toLowerCase()
      return (
        r.run_key.toLowerCase().includes(kw) ||
        rName.includes(kw) ||
        r.branch.toLowerCase().includes(kw) ||
        r.plan_key.toLowerCase().includes(kw)
      )
    })
    // Pin RUNNING plans to the very top
    return [...list].sort((a, b) => {
      if (a.status === 'RUNNING' && b.status !== 'RUNNING') return -1
      if (b.status === 'RUNNING' && a.status !== 'RUNNING') return 1
      return 0
    })
  }, [runs, keyword, statusFilter, triggerFilter])

  const handleSimulateLive = async () => {
    setSimulating(true)
    try {
      const res = await api.simulateLivePlan(projectKey || 'mall-trade')
      message.success(`已发起实时并行执行计划：${res.plan_name}`)
      setStatusFilter('ALL')
      await loadRuns(true)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '发起模拟执行失败')
    } finally {
      setSimulating(false)
    }
  }

  const handleIngest = async () => {
    let parsed: Record<string, any>
    try {
      parsed = JSON.parse(jsonText)
    } catch {
      message.error('JSON 格式解析失败，请检查语法')
      return
    }
    setSubmitting(true)
    try {
      const created = await api.ingestUiRun(parsed)
      message.success(`上报成功：${created.run_key}，正在打开报告预览`)
      setIngestOpen(false)
      await loadRuns()
      navigate(`/ui-runs/${created.run_key}/report`)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '上报失败')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Card
      title={
        <Space size={10}>
          <span>UI 自动化执行计划</span>
          {counts.running > 0 && (
            <Tag color="processing" style={{ margin: 0 }}>
              <Badge status="processing" /> {counts.running} 个计划执行中
            </Tag>
          )}
        </Space>
      }
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => loadRuns()}>
            刷新
          </Button>
          <Button
            icon={<CloudUploadOutlined />}
            onClick={() => {
              setJsonText(buildSampleJson(projectKey || 'mall-trade'))
              setIngestOpen(true)
            }}
          >
            JSON 上报
          </Button>
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            loading={simulating}
            onClick={handleSimulateLive}
          >
            模拟实时并行执行
          </Button>
        </Space>
      }
    >
      {/* Unified Filter Toolbar */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 10,
          marginBottom: 14,
        }}
      >
        <Space wrap>
          <Segmented
            value={statusFilter}
            onChange={(v) => setStatusFilter(String(v))}
            options={[
              { label: `全部 (${counts.all})`, value: 'ALL' },
              {
                label: (
                  <Space size={4}>
                    {counts.running > 0 && <Badge status="processing" />}
                    <span>执行中 ({counts.running})</span>
                  </Space>
                ),
                value: 'RUNNING',
              },
              { label: `通过 (${counts.passed})`, value: 'PASSED' },
              { label: `失败 (${counts.failed})`, value: 'FAILED' },
            ]}
          />
          <Input.Search
            allowClear
            placeholder="搜索计划名 / Run Key / 分支…"
            style={{ width: 240 }}
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
          <Select
            allowClear
            placeholder="触发方式"
            style={{ width: 120 }}
            value={triggerFilter}
            onChange={setTriggerFilter}
            options={[
              { value: 'CI', label: 'CI 触发' },
              { value: 'MANUAL', label: '手动触发' },
              { value: 'API', label: 'API 上报' },
              { value: 'SCHEDULE', label: '定时任务' },
            ]}
          />
        </Space>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {hasRunningPlan ? '检测到运行中计划，页面每 2.5 秒自动同步进度' : '点击任意执行计划查看用例范围、实时进度与回放报告'}
        </Typography.Text>
      </div>

      <Table<UiExecutionRun>
        rowKey="id"
        size="middle"
        loading={loading}
        dataSource={filteredRuns}
        pagination={{ pageSize: 12, showTotal: (t) => `共 ${t} 条执行计划` }}
        columns={[
          {
            title: '执行计划 / 批次',
            render: (_, r) => {
              const isRunning = r.status === 'RUNNING'
              const runningCases: any[] = r.summary_json?.runningCases || []
              return (
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <a
                      style={{ fontWeight: 600, fontSize: 13.5 }}
                      onClick={() => navigate(`/ui-runs/${r.run_key}/report`)}
                    >
                      {r.summary_json?.reportName || `执行计划 #${r.run_key}`}
                    </a>
                  </div>
                  <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
                    <code>{r.run_key}</code> · {r.branch} · {r.env_name} · {r.trigger_type}
                  </div>
                  {isRunning && runningCases.length > 0 && (
                    <Tooltip
                      title={runningCases
                        .map((c) => `${c.workerId ? `[${c.workerId}] ` : ''}${c.name}`)
                        .join(' | ')}
                    >
                      <div
                        style={{
                          marginTop: 4,
                          fontSize: 11.5,
                          color: '#0958d9',
                          background: '#eff6ff',
                          border: '1px solid #bae0ff',
                          borderRadius: 5,
                          padding: '2px 8px',
                          display: 'inline-block',
                          maxWidth: 420,
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        ⚡ 并行执行 ({runningCases.length})：
                        {runningCases.map((c) => c.name).join('、')}
                      </div>
                    </Tooltip>
                  )}
                </div>
              )
            },
          },
          {
            title: '用例范围',
            width: 190,
            render: (_, r) => {
              const mods = Object.keys(r.summary_json?.byModule || {})
              if (!mods.length) return <Typography.Text type="secondary">-</Typography.Text>
              return (
                <Space size={4} wrap>
                  {mods.slice(0, 3).map((m) => (
                    <Tag key={m} style={{ margin: 0, fontSize: 11 }}>
                      {m}
                    </Tag>
                  ))}
                  {mods.length > 3 && (
                    <Tag style={{ margin: 0, fontSize: 11 }}>+{mods.length - 3}</Tag>
                  )}
                </Space>
              )
            },
          },
          {
            title: '执行进度 / 通过率',
            width: 200,
            render: (_, r) => {
              const isRunning = r.status === 'RUNNING'
              if (isRunning) {
                const done = r.summary_json?.completedCount ?? r.passed_count + r.failed_count
                const pct = r.total_count ? Math.round((done / r.total_count) * 100) : 0
                return (
                  <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                      <span style={{ color: '#1677ff', fontWeight: 600 }}>进度 {pct}%</span>
                      <span style={{ color: '#64748b' }}>
                        {done}/{r.total_count} (通过 {r.passed_count} · 失败 {r.failed_count})
                      </span>
                    </div>
                    <Progress percent={pct} size="small" status="active" showInfo={false} />
                  </div>
                )
              }
              return (
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                    <strong style={{ color: r.failed_count > 0 ? '#cf1322' : '#389e0d' }}>
                      {r.pass_rate}%
                    </strong>
                    <span style={{ color: '#64748b' }}>
                      {r.passed_count}/{r.total_count} 通过
                    </span>
                  </div>
                  <Progress
                    percent={Number(r.pass_rate)}
                    size="small"
                    showInfo={false}
                    strokeColor={r.failed_count > 0 ? '#ff4d4f' : '#52c41a'}
                  />
                </div>
              )
            },
          },
          {
            title: '状态',
            width: 96,
            dataIndex: 'status',
            render: (v) =>
              v === 'RUNNING' ? (
                <Badge status="processing" text="执行中" />
              ) : v === 'PASSED' ? (
                <Badge status="success" text="通过" />
              ) : (
                <Badge status="error" text="失败" />
              ),
          },
          {
            title: '耗时',
            width: 85,
            dataIndex: 'duration_ms',
            render: (v) => (v < 1000 ? `${v}ms` : `${(v / 1000).toFixed(1)}s`),
          },
          {
            title: '开始时间',
            width: 155,
            dataIndex: 'started_at',
            render: (v: string) => v.replace('T', ' ').slice(0, 19),
          },
          {
            title: '操作',
            width: 115,
            fixed: 'right',
            render: (_, r) =>
              r.status === 'RUNNING' ? (
                <Button
                  type="primary"
                  size="small"
                  icon={<PlayCircleOutlined />}
                  onClick={() => navigate(`/ui-runs/${r.run_key}/report`)}
                >
                  实时查看
                </Button>
              ) : (
                <Button
                  type="link"
                  size="small"
                  icon={<EyeOutlined />}
                  onClick={() => navigate(`/ui-runs/${r.run_key}/report`)}
                >
                  查看报告
                </Button>
              ),
          },
        ]}
      />

      {/* JSON Report Ingest Drawer */}
      <Drawer
        open={ingestOpen}
        onClose={() => setIngestOpen(false)}
        size="large"
        title="上报 UI 自动化报告（JSON OpenAPI 联调）"
        extra={
          <Button type="primary" loading={submitting} onClick={handleIngest}>
            提交上报并预览
          </Button>
        }
      >
        <Typography.Paragraph type="secondary" style={{ fontSize: 13 }}>
          调用 <code>POST /api/v1/ingest/ui-runs</code>（离线整包上报）或实时生命周期接口{' '}
          <code>/ingest/ui-runs/start → case-status → finish</code>。未指定 <code>report_name</code>{' '}
          时后端按分支、仓库与覆盖模块自动生成可读计划名。
        </Typography.Paragraph>
        <Input.TextArea
          rows={22}
          value={jsonText}
          onChange={(e) => setJsonText(e.target.value)}
          style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 12 }}
        />
      </Drawer>
    </Card>
  )
}
