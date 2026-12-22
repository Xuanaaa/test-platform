import React, { useEffect, useMemo, useState } from 'react'
import {
  Badge,
  Button,
  Card,
  Drawer,
  Empty,
  Input,
  message,
  Select,
  Space,
  Spin,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import {
  ArrowLeftOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  CopyOutlined,
  DatabaseOutlined,
  ExclamationCircleOutlined,
  EyeOutlined,
  FileSearchOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
  ToolOutlined,
} from '@ant-design/icons'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { UiExecutionPlanCase, UiExecutionPlanDetail, UiExecutionRun } from '../types'

type BucketFilter =
  | 'ALL'
  | 'PASSED'
  | 'DATA_BLOCKED'
  | 'BUSINESS_ISSUE'
  | 'SCRIPT_ISSUE'
  | 'OTHER_FAILED'
  | 'NOT_RUN'
  | 'RUNNING'

const PLAN_STATUS_META: Record<string, { label: string; color: string }> = {
  RUNNING: { label: '执行中', color: 'processing' },
  COMPLETED: { label: '全部通过', color: 'success' },
  BLOCKED: { label: '存在阻塞/失败', color: 'error' },
  IN_PROGRESS: { label: '推进中', color: 'blue' },
  DRAFT: { label: '待执行', color: 'default' },
}

const RUN_SCOPE_META: Record<string, { label: string; color: string }> = {
  FULL: { label: '全量执行', color: 'blue' },
  PARTIAL: { label: '批次执行', color: 'cyan' },
  DEBUG: { label: '局部调试', color: 'purple' },
  RETRY: { label: '失败重跑', color: 'orange' },
}

const SOURCE_TYPE_LABELS: Record<string, string> = {
  MANUAL_CASES: '手工用例转化',
  REQUIREMENT: '需求规格生成',
  CATALOG: '仓库用例目录',
  AGENT_GEN: 'Agent 自动生成',
  AUTO_CREATED: '执行自动聚合',
}

function getCaseBucket(c: UiExecutionPlanCase): BucketFilter {
  const st = (c.latest_status || 'NOT_RUN').toUpperCase()
  if (st === 'PASSED') return 'PASSED'
  if (st === 'RUNNING') return 'RUNNING'
  if (st === 'NOT_RUN' || st === 'SKIPPED') return 'NOT_RUN'
  if (c.block_category === 'DATA_BLOCKED' || st === 'BLOCKED') return 'DATA_BLOCKED'
  if (c.block_category === 'BUSINESS_ISSUE') return 'BUSINESS_ISSUE'
  if (c.block_category === 'SCRIPT_ISSUE') return 'SCRIPT_ISSUE'
  return 'OTHER_FAILED'
}

function formatDuration(ms: number): string {
  if (!ms) return '-'
  if (ms < 1000) return `${ms}ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`
  return `${Math.floor(ms / 60000)}m ${Math.round((ms % 60000) / 1000)}s`
}

export const ExecutionPlanDetailPage: React.FC = () => {
  const { planKey } = useParams()
  const navigate = useNavigate()
  const [plan, setPlan] = useState<UiExecutionPlanDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [bucketFilter, setBucketFilter] = useState<BucketFilter>('ALL')
  const [moduleFilter, setModuleFilter] = useState<string | undefined>()
  const [engineFilter, setEngineFilter] = useState<string | undefined>()
  const [keyword, setKeyword] = useState('')
  const [activeTab, setActiveTab] = useState<'cases' | 'runs'>('cases')
  const [drawerCase, setDrawerCase] = useState<UiExecutionPlanCase | null>(null)
  const [simulating, setSimulating] = useState(false)

  const loadPlan = async (silent = false) => {
    if (!planKey) return
    if (!silent) setLoading(true)
    try {
      const data = await api.getExecutionPlanDetail(planKey)
      setPlan(data)
    } catch (err: any) {
      if (!silent) {
        message.error(err?.response?.data?.detail || '加载执行计划详情失败')
      }
    } finally {
      if (!silent) setLoading(false)
    }
  }

  useEffect(() => {
    loadPlan()
  }, [planKey])

  // Auto-poll while any linked run is RUNNING
  const isRunning = plan?.status === 'RUNNING' || plan?.runs?.some((r) => r.status === 'RUNNING')
  useEffect(() => {
    if (!isRunning || !planKey) return
    const timer = window.setInterval(() => loadPlan(true), 2500)
    return () => window.clearInterval(timer)
  }, [isRunning, planKey])

  const modules = useMemo(() => {
    if (!plan) return []
    return plan.analysis?.by_module || []
  }, [plan])

  const filteredCases = useMemo(() => {
    if (!plan) return []
    const kw = keyword.trim().toLowerCase()
    const list = plan.plan_cases.filter((c) => {
      const bucket = getCaseBucket(c)
      if (bucketFilter !== 'ALL' && bucket !== bucketFilter) return false
      if (moduleFilter && c.module_name !== moduleFilter) return false
      if (engineFilter && c.engine_type !== engineFilter) return false
      if (!kw) return true
      return (
        c.name.toLowerCase().includes(kw) ||
        c.case_code.toLowerCase().includes(kw) ||
        c.suite.toLowerCase().includes(kw) ||
        c.suite_title.toLowerCase().includes(kw) ||
        c.diagnosis_phenomenon.toLowerCase().includes(kw) ||
        c.diagnosis_summary.toLowerCase().includes(kw) ||
        c.source_case_ref.toLowerCase().includes(kw)
      )
    })

    // Sort: BUSINESS_ISSUE -> DATA_BLOCKED -> SCRIPT_ISSUE -> OTHER_FAILED -> RUNNING -> NOT_RUN -> PASSED
    const order: Record<BucketFilter, number> = {
      BUSINESS_ISSUE: 0,
      DATA_BLOCKED: 1,
      SCRIPT_ISSUE: 2,
      OTHER_FAILED: 3,
      RUNNING: 4,
      NOT_RUN: 5,
      PASSED: 6,
      ALL: 7,
    }
    return [...list].sort((a, b) => {
      const oa = order[getCaseBucket(a)]
      const ob = order[getCaseBucket(b)]
      if (oa !== ob) return oa - ob
      return a.seq_no - b.seq_no
    })
  }, [plan, bucketFilter, moduleFilter, engineFilter, keyword])

  const handleCopyAgentSummary = async () => {
    if (!plan) return
    const payload = {
      plan_key: plan.plan_key,
      name: plan.name,
      source_ref: plan.source_ref,
      totals: plan.analysis?.totals,
      by_module: plan.analysis?.by_module,
      blockers: plan.analysis?.blockers,
    }
    try {
      await navigator.clipboard.writeText(JSON.stringify(payload, null, 2))
      message.success('已复制结构化计划分析 JSON（可直接发给 Agent 进行造数修复与漏测补跑）')
    } catch {
      message.warning('浏览器剪贴板受限，请通过 /api/v1/execution-plans/{plan_key}/analysis 获取')
    }
  }

  const handleSimulateDebugRun = async () => {
    if (!plan) return
    setSimulating(true)
    try {
      const res = await api.simulateLivePlan('mall-trade', plan.plan_key)
      message.success(`已在当前计划下追加实时调试执行：${res.run_key}`)
      await loadPlan(true)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '发起模拟执行失败')
    } finally {
      setSimulating(false)
    }
  }

  if (loading && !plan) {
    return (
      <div style={{ display: 'grid', placeItems: 'center', height: '60vh' }}>
        <Spin size="large" />
      </div>
    )
  }

  if (!plan) {
    return (
      <Card>
        <Empty description="未找到该执行计划">
          <Button type="primary" onClick={() => navigate('/ui-runs')}>
            返回执行计划列表
          </Button>
        </Empty>
      </Card>
    )
  }

  const total = Math.max(plan.total_cases, 1)
  const pct = (n: number) => `${Math.max(0, (n / total) * 100).toFixed(2)}%`
  const planMeta = PLAN_STATUS_META[plan.status] || { label: plan.status, color: 'default' }
  const executedPassRate = plan.executed_cases
    ? ((plan.passed_count / plan.executed_cases) * 100).toFixed(1)
    : '0.0'

  const bucketCards: Array<{
    key: BucketFilter
    title: string
    count: number
    sub: string
    color: string
    bg: string
    border: string
    icon: React.ReactNode
  }> = [
    {
      key: 'ALL',
      title: '计划总用例',
      count: plan.total_cases,
      sub: `覆盖 ${plan.completion_rate}% (${plan.executed_cases}/${plan.total_cases})`,
      color: '#1e293b',
      bg: '#f8fafc',
      border: '#cbd5e1',
      icon: <FileSearchOutlined />,
    },
    {
      key: 'PASSED',
      title: '已执行通过',
      count: plan.passed_count,
      sub: `计划达成 ${plan.pass_rate}% · 已跑通过 ${executedPassRate}%`,
      color: '#15803d',
      bg: '#f0fdf4',
      border: '#bbf7d0',
      icon: <CheckCircleOutlined />,
    },
    {
      key: 'DATA_BLOCKED',
      title: '数据 / 环境阻塞',
      count: plan.data_blocked_count,
      sub: '缺数/库存/权限/环境，待造数或调整',
      color: '#c2410c',
      bg: '#fff7ed',
      border: '#fed7aa',
      icon: <DatabaseOutlined />,
    },
    {
      key: 'BUSINESS_ISSUE',
      title: '业务结果问题',
      count: plan.business_issue_count,
      sub: '疑似产品缺陷/接口报错/断言不符',
      color: '#b91c1c',
      bg: '#fef2f2',
      border: '#fecaca',
      icon: <ExclamationCircleOutlined />,
    },
    {
      key: 'SCRIPT_ISSUE',
      title: '脚本 / 定位问题',
      count: plan.script_issue_count,
      sub: '等待时序/元素定位，不影响线上功能',
      color: '#6d28d9',
      bg: '#f5f3ff',
      border: '#ddd6fe',
      icon: <ToolOutlined />,
    },
    {
      key: 'NOT_RUN',
      title: '未执行 / 遗漏',
      count: plan.not_run_count,
      sub: '尚未被任何执行记录覆盖',
      color: '#475569',
      bg: '#f1f5f9',
      border: '#cbd5e1',
      icon: <ClockCircleOutlined />,
    },
  ]

  const renderStatusBadge = (c: UiExecutionPlanCase) => {
    const b = getCaseBucket(c)
    if (b === 'PASSED') {
      return (
        <Space size={4}>
          <Tag color="success" style={{ margin: 0 }}>
            已通过
          </Tag>
          {c.has_warning && (
            <Tooltip title={c.warning_message || '存在静默异常告警'}>
              <Tag color="warning" style={{ margin: 0 }}>
                告警
              </Tag>
            </Tooltip>
          )}
        </Space>
      )
    }
    if (b === 'DATA_BLOCKED') {
      return (
        <Tag color="orange" style={{ margin: 0 }}>
          数据/环境阻塞
        </Tag>
      )
    }
    if (b === 'BUSINESS_ISSUE') {
      return (
        <Tag color="error" style={{ margin: 0 }}>
          业务结果问题
        </Tag>
      )
    }
    if (b === 'SCRIPT_ISSUE') {
      return (
        <Tag color="purple" style={{ margin: 0 }}>
          脚本问题
        </Tag>
      )
    }
    if (b === 'OTHER_FAILED') {
      return (
        <Tag color="red" style={{ margin: 0 }}>
          失败待确认
        </Tag>
      )
    }
    if (b === 'RUNNING') {
      return (
        <Tag color="processing" style={{ margin: 0 }}>
          <Badge status="processing" /> 执行中
        </Tag>
      )
    }
    return (
      <Tag color="default" style={{ margin: 0 }}>
        未执行
      </Tag>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* Header & Plan Context Bar */}
      <Card
        size="small"
        styles={{ body: { padding: '14px 18px' } }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 12,
          }}
        >
          <div style={{ minWidth: 0, flex: 1 }}>
            <Space size={8} wrap align="center">
              <Button
                size="small"
                icon={<ArrowLeftOutlined />}
                onClick={() => navigate('/ui-runs')}
              >
                返回执行计划
              </Button>
              <Typography.Title level={5} style={{ margin: 0 }}>
                {plan.name}
              </Typography.Title>
              <Tag color={planMeta.color} style={{ margin: 0 }}>
                {plan.status === 'RUNNING' && <Badge status="processing" style={{ marginRight: 4 }} />}
                {planMeta.label}
              </Tag>
              <Tag style={{ margin: 0, color: '#475569' }}>
                {SOURCE_TYPE_LABELS[plan.source_type] || plan.source_type}
              </Tag>
            </Space>

            <div
              style={{
                marginTop: 6,
                fontSize: 12.5,
                color: '#64748b',
                display: 'flex',
                flexWrap: 'wrap',
                gap: '4px 14px',
              }}
            >
              <span>
                计划标识：<code>{plan.plan_key}</code>
              </span>
              {plan.source_ref && <span>输入来源：{plan.source_ref}</span>}
              <span>分支：{plan.branch}</span>
              <span>环境：{plan.env_name}</span>
              <span>关联执行：{plan.run_count} 次</span>
              {plan.latest_run_at && (
                <span>最近执行：{plan.latest_run_at.replace('T', ' ').slice(0, 19)}</span>
              )}
            </div>
            {plan.description && (
              <div style={{ marginTop: 4, fontSize: 12.5, color: '#475569' }}>
                {plan.description}
              </div>
            )}
          </div>

          <Space wrap>
            <Button icon={<ReloadOutlined />} onClick={() => loadPlan()}>
              刷新
            </Button>
            <Tooltip title="复制包含通过/阻塞/业务缺陷/遗漏未执行的结构化 JSON，直接提供给 Agent 做数据采集分析">
              <Button icon={<CopyOutlined />} onClick={handleCopyAgentSummary}>
                复制 Agent 分析数据
              </Button>
            </Tooltip>
            <Button
              type="primary"
              ghost
              icon={<ThunderboltOutlined />}
              loading={simulating}
              onClick={handleSimulateDebugRun}
            >
              追加一次模拟调试
            </Button>
          </Space>
        </div>

        {/* Full-plan stacked distribution bar */}
        <div style={{ marginTop: 14 }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              fontSize: 12,
              color: '#475569',
              marginBottom: 6,
            }}
          >
            <span>
              计划整体达成进度（基于每条用例<strong>最后一次执行记录</strong>实时聚合）
            </span>
            <span>
              达成通过 <strong style={{ color: '#15803d' }}>{plan.passed_count}</strong> /{' '}
              <strong>{plan.total_cases}</strong> ({plan.pass_rate}%) · 遗漏未跑{' '}
              <strong style={{ color: '#475569' }}>{plan.not_run_count}</strong> 条
            </span>
          </div>
          <div
            style={{
              height: 10,
              borderRadius: 999,
              background: '#e2e8f0',
              overflow: 'hidden',
              display: 'flex',
              gap: 1,
            }}
          >
            {plan.passed_count > 0 && (
              <Tooltip title={`已通过：${plan.passed_count} 条`}>
                <div style={{ width: pct(plan.passed_count), background: '#22c55e', transition: 'width 0.3s' }} />
              </Tooltip>
            )}
            {plan.business_issue_count > 0 && (
              <Tooltip title={`业务结果问题：${plan.business_issue_count} 条`}>
                <div style={{ width: pct(plan.business_issue_count), background: '#ef4444', transition: 'width 0.3s' }} />
              </Tooltip>
            )}
            {plan.data_blocked_count > 0 && (
              <Tooltip title={`数据/环境阻塞：${plan.data_blocked_count} 条`}>
                <div style={{ width: pct(plan.data_blocked_count), background: '#f97316', transition: 'width 0.3s' }} />
              </Tooltip>
            )}
            {plan.script_issue_count > 0 && (
              <Tooltip title={`脚本/定位问题：${plan.script_issue_count} 条`}>
                <div style={{ width: pct(plan.script_issue_count), background: '#8b5cf6', transition: 'width 0.3s' }} />
              </Tooltip>
            )}
            {plan.other_failed_count > 0 && (
              <Tooltip title={`其他失败：${plan.other_failed_count} 条`}>
                <div style={{ width: pct(plan.other_failed_count), background: '#f43f5e', transition: 'width 0.3s' }} />
              </Tooltip>
            )}
            {plan.running_count > 0 && (
              <Tooltip title={`执行中：${plan.running_count} 条`}>
                <div style={{ width: pct(plan.running_count), background: '#3b82f6', transition: 'width 0.3s' }} />
              </Tooltip>
            )}
          </div>
        </div>

        {/* 6 Interactive Triage Bucket KPI Cards */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(6, minmax(0, 1fr))',
            gap: 10,
            marginTop: 14,
          }}
        >
          {bucketCards.map((card) => {
            const active = bucketFilter === card.key
            return (
              <div
                key={card.key}
                role="button"
                tabIndex={0}
                onClick={() => {
                  setBucketFilter(active && card.key !== 'ALL' ? 'ALL' : card.key)
                  setActiveTab('cases')
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    setBucketFilter(active && card.key !== 'ALL' ? 'ALL' : card.key)
                    setActiveTab('cases')
                  }
                }}
                style={{
                  cursor: 'pointer',
                  padding: '10px 12px',
                  borderRadius: 10,
                  background: active ? card.bg : '#fff',
                  border: `1.5px solid ${active ? card.color : '#e2e8f0'}`,
                  boxShadow: active ? `0 0 0 2px ${card.border}` : 'none',
                  transition: 'all 0.15s ease',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    fontSize: 12,
                    color: '#475569',
                    fontWeight: 500,
                  }}
                >
                  <span>{card.title}</span>
                  <span style={{ color: card.color, fontSize: 14 }}>{card.icon}</span>
                </div>
                <div
                  style={{
                    fontSize: 22,
                    fontWeight: 700,
                    color: card.color,
                    lineHeight: 1.25,
                    marginTop: 4,
                  }}
                >
                  {card.count}
                </div>
                <div
                  style={{
                    fontSize: 11,
                    color: '#64748b',
                    marginTop: 2,
                    whiteSpace: 'nowrap',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                  }}
                  title={card.sub}
                >
                  {card.sub}
                </div>
              </div>
            )
          })}
        </div>

        {/* Module Coverage Strip */}
        {modules.length > 0 && (
          <div
            style={{
              marginTop: 12,
              paddingTop: 10,
              borderTop: '1px solid #f1f5f9',
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              flexWrap: 'wrap',
            }}
          >
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              模块分布：
            </Typography.Text>
            {modules.map((m) => {
              const selected = moduleFilter === m.module
              return (
                <Tag
                  key={m.module}
                  onClick={() => {
                    setModuleFilter(selected ? undefined : m.module)
                    setActiveTab('cases')
                  }}
                  style={{
                    cursor: 'pointer',
                    margin: 0,
                    padding: '3px 9px',
                    borderRadius: 6,
                    border: selected ? '1px solid #1677ff' : '1px solid #e2e8f0',
                    background: selected ? '#eff6ff' : '#f8fafc',
                    color: '#1e293b',
                    fontSize: 12,
                  }}
                >
                  <strong style={{ fontWeight: 600 }}>{m.module}</strong>
                  <span style={{ marginLeft: 6, color: '#15803d' }}>✓{m.passed}</span>
                  {m.business_issue > 0 && (
                    <span style={{ marginLeft: 5, color: '#dc2626' }}>业务{m.business_issue}</span>
                  )}
                  {m.data_blocked > 0 && (
                    <span style={{ marginLeft: 5, color: '#ea580c' }}>阻塞{m.data_blocked}</span>
                  )}
                  {m.script_issue > 0 && (
                    <span style={{ marginLeft: 5, color: '#7c3aed' }}>脚本{m.script_issue}</span>
                  )}
                  {m.not_run > 0 && (
                    <span style={{ marginLeft: 5, color: '#64748b' }}>未跑{m.not_run}</span>
                  )}
                </Tag>
              )
            })}
            {(moduleFilter || bucketFilter !== 'ALL' || engineFilter || keyword) && (
              <Button
                type="link"
                size="small"
                onClick={() => {
                  setBucketFilter('ALL')
                  setModuleFilter(undefined)
                  setEngineFilter(undefined)
                  setKeyword('')
                }}
              >
                重置筛选
              </Button>
            )}
          </div>
        )}
      </Card>

      {/* Main Content Tabs: Full Planned Cases vs Linked Execution Runs */}
      <Card styles={{ body: { padding: '8px 18px 18px' } }}>
        <Tabs
          activeKey={activeTab}
          onChange={(k) => setActiveTab(k as 'cases' | 'runs')}
          items={[
            {
              key: 'cases',
              label: (
                <Space size={6}>
                  <span>计划全量用例（按最后一次执行汇总）</span>
                  <Tag style={{ margin: 0 }}>{plan.total_cases}</Tag>
                </Space>
              ),
              children: (
                <div>
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      flexWrap: 'wrap',
                      gap: 10,
                      marginBottom: 12,
                    }}
                  >
                    <Space wrap>
                      <Input.Search
                        allowClear
                        placeholder="搜索用例名 / 编号 / 套件 / 现象原因…"
                        style={{ width: 280 }}
                        value={keyword}
                        onChange={(e) => setKeyword(e.target.value)}
                      />
                      <Select
                        allowClear
                        placeholder="全部模块"
                        style={{ width: 170 }}
                        value={moduleFilter}
                        onChange={setModuleFilter}
                        options={modules.map((m) => ({
                          value: m.module,
                          label: `${m.module} (${m.total})`,
                        }))}
                      />
                      <Select
                        allowClear
                        placeholder="全部引擎"
                        style={{ width: 120 }}
                        value={engineFilter}
                        onChange={setEngineFilter}
                        options={[
                          { value: 'YAML', label: 'Midscene YAML' },
                          { value: 'PW', label: 'Playwright' },
                        ]}
                      />
                    </Space>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      当前展示 <strong>{filteredCases.length}</strong> / {plan.total_cases} 条用例
                    </Typography.Text>
                  </div>

                  <Table<UiExecutionPlanCase>
                    rowKey="id"
                    size="middle"
                    dataSource={filteredCases}
                    pagination={{
                      pageSize: 20,
                      showSizeChanger: true,
                      pageSizeOptions: ['20', '50', '100', '200'],
                      showTotal: (t) => `共 ${t} 条用例`,
                    }}
                    columns={[
                      {
                        title: '用例名称与来源',
                        width: 310,
                        render: (_, c) => {
                          const shortFile = c.suite ? c.suite.split('/').pop() : ''
                          return (
                            <div>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                {c.case_code && (
                                  <span
                                    style={{
                                      fontSize: 11,
                                      fontWeight: 600,
                                      color: '#475569',
                                      background: '#f1f5f9',
                                      padding: '1px 6px',
                                      borderRadius: 4,
                                      flexShrink: 0,
                                    }}
                                  >
                                    {c.case_code}
                                  </span>
                                )}
                                <span style={{ fontWeight: 600, fontSize: 13, color: '#0f172a' }}>
                                  {c.name}
                                </span>
                              </div>
                              <div
                                style={{
                                  marginTop: 3,
                                  fontSize: 11.5,
                                  color: '#64748b',
                                  display: 'flex',
                                  gap: 8,
                                  flexWrap: 'wrap',
                                }}
                              >
                                {c.suite_title && <span>{c.suite_title}</span>}
                                {shortFile && (
                                  <Tooltip title={c.suite}>
                                    <span style={{ color: '#94a3b8' }}>{shortFile}</span>
                                  </Tooltip>
                                )}
                                <span style={{ color: '#94a3b8' }}>{c.engine_type}</span>
                              </div>
                            </div>
                          )
                        },
                      },
                      {
                        title: '模块',
                        width: 130,
                        dataIndex: 'module_name',
                        render: (v: string) => (
                          <span style={{ fontSize: 12.5, color: '#334155' }}>{v || 'default'}</span>
                        ),
                      },
                      {
                        title: '最新结果与归因',
                        width: 130,
                        render: (_, c) => renderStatusBadge(c),
                      },
                      {
                        title: '问题现象与排查摘要',
                        render: (_, c) => {
                          const bucket = getCaseBucket(c)
                          if (bucket === 'PASSED') {
                            return c.has_warning ? (
                              <span style={{ fontSize: 12.5, color: '#b45309' }}>
                                {c.warning_message}
                              </span>
                            ) : (
                              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                                最近一次执行通过（耗时 {formatDuration(c.latest_duration_ms)}）
                              </Typography.Text>
                            )
                          }
                          if (bucket === 'NOT_RUN') {
                            return (
                              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                                尚未在任何执行记录中运行
                                {c.source_case_ref ? ` · 来源：${c.source_case_ref}` : ''}
                              </Typography.Text>
                            )
                          }
                          const mainText =
                            c.diagnosis_phenomenon || c.diagnosis_summary || c.error_message || '-'
                          return (
                            <div>
                              <div style={{ fontSize: 12.5, color: '#1e293b', lineHeight: 1.5 }}>
                                {mainText}
                              </div>
                              {(c.diagnosis_suggestion || c.trace_id) && (
                                <div style={{ marginTop: 3, fontSize: 11.5, color: '#64748b' }}>
                                  {c.diagnosis_suggestion && (
                                    <span>建议：{c.diagnosis_suggestion}</span>
                                  )}
                                  {c.trace_id && (
                                    <span style={{ marginLeft: 8 }}>
                                      traceID: <code>{c.trace_id}</code>
                                    </span>
                                  )}
                                </div>
                              )}
                            </div>
                          )
                        },
                      },
                      {
                        title: '最后执行记录',
                        width: 165,
                        render: (_, c) =>
                          c.latest_run_key ? (
                            <div style={{ fontSize: 12 }}>
                              <a
                                onClick={() => navigate(`/ui-runs/${c.latest_run_key}/report`)}
                                style={{ fontFamily: 'ui-monospace, monospace' }}
                              >
                                {c.latest_run_key}
                              </a>
                              <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 2 }}>
                                累计 {c.execution_count} 次 (通过 {c.pass_count} / 失败 {c.fail_count})
                              </div>
                            </div>
                          ) : (
                            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                              -
                            </Typography.Text>
                          ),
                      },
                      {
                        title: '操作',
                        width: 105,
                        fixed: 'right',
                        render: (_, c) => {
                          if (!c.latest_run_key) {
                            return (
                              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                                待执行
                              </Typography.Text>
                            )
                          }
                          return (
                            <Button
                              type="link"
                              size="small"
                              icon={<EyeOutlined />}
                              onClick={() => setDrawerCase(c)}
                            >
                              {c.latest_replay_url ? '查看回放' : '查看详情'}
                            </Button>
                          )
                        },
                      },
                    ]}
                  />
                </div>
              ),
            },
            {
              key: 'runs',
              label: (
                <Space size={6}>
                  <span>关联执行记录</span>
                  <Tag style={{ margin: 0 }}>{plan.runs.length}</Tag>
                </Space>
              ),
              children: (
                <Table<UiExecutionRun>
                  rowKey="id"
                  size="middle"
                  dataSource={plan.runs}
                  pagination={{ pageSize: 15, showTotal: (t) => `共 ${t} 次执行记录` }}
                  columns={[
                    {
                      title: '执行记录 / Run Key',
                      render: (_, r) => {
                        const scopeMeta = RUN_SCOPE_META[(r.run_scope || 'FULL').toUpperCase()] || {
                          label: r.run_scope || '全量执行',
                          color: 'default',
                        }
                        return (
                          <div>
                            <Space size={6}>
                              <a
                                style={{ fontWeight: 600 }}
                                onClick={() => navigate(`/ui-runs/${r.run_key}/report`)}
                              >
                                {r.summary_json?.reportName || `执行记录 #${r.run_key}`}
                              </a>
                              <Tag color={scopeMeta.color} style={{ margin: 0, fontSize: 11 }}>
                                {scopeMeta.label}
                              </Tag>
                            </Space>
                            <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
                              <code>{r.run_key}</code> · {r.branch} · {r.env_name} · {r.trigger_type}
                            </div>
                          </div>
                        )
                      },
                    },
                    {
                      title: '本次覆盖 / 通过',
                      width: 190,
                      render: (_, r) => (
                        <div style={{ fontSize: 12.5 }}>
                          <strong style={{ color: r.failed_count > 0 ? '#dc2626' : '#15803d' }}>
                            {r.pass_rate}%
                          </strong>
                          <span style={{ marginLeft: 8, color: '#64748b' }}>
                            通过 {r.passed_count} · 失败 {r.failed_count} / 本次 {r.total_count} 条
                          </span>
                        </div>
                      ),
                    },
                    {
                      title: '状态',
                      width: 96,
                      dataIndex: 'status',
                      render: (v: string) =>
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
                      width: 90,
                      dataIndex: 'duration_ms',
                      render: (v: number) => formatDuration(v),
                    },
                    {
                      title: '开始时间',
                      width: 160,
                      dataIndex: 'started_at',
                      render: (v: string) => v.replace('T', ' ').slice(0, 19),
                    },
                    {
                      title: '操作',
                      width: 120,
                      fixed: 'right',
                      render: (_, r) => (
                        <Button
                          type={r.status === 'RUNNING' ? 'primary' : 'link'}
                          size="small"
                          icon={r.status === 'RUNNING' ? <PlayCircleOutlined /> : <EyeOutlined />}
                          onClick={() => navigate(`/ui-runs/${r.run_key}/report`)}
                        >
                          {r.status === 'RUNNING' ? '实时查看' : '单次报告'}
                        </Button>
                      ),
                    },
                  ]}
                />
              ),
            },
          ]}
        />
      </Card>

      {/* 75% Case Detail & Replay Drawer */}
      <Drawer
        open={Boolean(drawerCase)}
        onClose={() => setDrawerCase(null)}
        width="75%"
        title={
          drawerCase ? (
            <Space size={8} wrap>
              {renderStatusBadge(drawerCase)}
              <span>{drawerCase.name}</span>
              {drawerCase.latest_run_key && (
                <Tag style={{ margin: 0 }}>来源执行：{drawerCase.latest_run_key}</Tag>
              )}
            </Space>
          ) : (
            '用例详情'
          )
        }
        extra={
          drawerCase?.latest_run_key && (
            <Button
              size="small"
              onClick={() => {
                const rk = drawerCase.latest_run_key
                setDrawerCase(null)
                navigate(`/ui-runs/${rk}/report`)
              }}
            >
              打开该次完整报告
            </Button>
          )
        }
        styles={{ body: { padding: drawerCase?.latest_replay_url ? 0 : 20 } }}
      >
        {drawerCase &&
          (drawerCase.latest_replay_url ? (
            <iframe
              src={drawerCase.latest_replay_url}
              title={drawerCase.name}
              style={{ width: '100%', height: '100%', border: 0, display: 'block' }}
            />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <Card size="small" title="最新执行归因摘要">
                <div style={{ display: 'grid', gridTemplateColumns: '90px 1fr', gap: '8px 12px', fontSize: 13 }}>
                  <span style={{ color: '#64748b' }}>最新状态</span>
                  <div>{renderStatusBadge(drawerCase)}</div>
                  {drawerCase.failure_category && (
                    <>
                      <span style={{ color: '#64748b' }}>归因分类</span>
                      <span>{drawerCase.failure_category}</span>
                    </>
                  )}
                  <span style={{ color: '#64748b' }}>页面现象</span>
                  <span style={{ fontWeight: 500 }}>
                    {drawerCase.diagnosis_phenomenon || drawerCase.diagnosis_summary || drawerCase.error_message || '-'}
                  </span>
                  {drawerCase.diagnosis_summary &&
                    drawerCase.diagnosis_summary !== drawerCase.diagnosis_phenomenon && (
                      <>
                        <span style={{ color: '#64748b' }}>问题原因</span>
                        <span>{drawerCase.diagnosis_summary}</span>
                      </>
                    )}
                  {drawerCase.diagnosis_impact && (
                    <>
                      <span style={{ color: '#64748b' }}>业务影响</span>
                      <span>{drawerCase.diagnosis_impact}</span>
                    </>
                  )}
                  {drawerCase.diagnosis_suggestion && (
                    <>
                      <span style={{ color: '#64748b' }}>后续建议</span>
                      <span>{drawerCase.diagnosis_suggestion}</span>
                    </>
                  )}
                  {drawerCase.trace_id && (
                    <>
                      <span style={{ color: '#64748b' }}>Trace ID</span>
                      <code>{drawerCase.trace_id}</code>
                    </>
                  )}
                </div>
              </Card>

              <Card size="small" title="用例元信息">
                <div style={{ display: 'grid', gridTemplateColumns: '90px 1fr', gap: '8px 12px', fontSize: 13 }}>
                  <span style={{ color: '#64748b' }}>用例编号</span>
                  <span>{drawerCase.case_code || '-'}</span>
                  <span style={{ color: '#64748b' }}>输入来源</span>
                  <span>{drawerCase.source_case_ref || '-'}</span>
                  <span style={{ color: '#64748b' }}>所属模块</span>
                  <span>{drawerCase.module_name}</span>
                  <span style={{ color: '#64748b' }}>脚本文件</span>
                  <code>{drawerCase.suite || '-'}</code>
                  <span style={{ color: '#64748b' }}>累计执行</span>
                  <span>
                    {drawerCase.execution_count} 次（通过 {drawerCase.pass_count} · 失败 {drawerCase.fail_count}）
                  </span>
                </div>
              </Card>
            </div>
          ))}
      </Drawer>
    </div>
  )
}
