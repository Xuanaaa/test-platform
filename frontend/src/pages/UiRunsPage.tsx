import React, { useEffect, useMemo, useState } from 'react'
import {
  Badge,
  Button,
  Card,
  Drawer,
  Input,
  message,
  Segmented,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import {
  CloudUploadOutlined,
  EyeOutlined,
  FolderOpenOutlined,
  HistoryOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { UiExecutionPlan } from '../types'

interface Props {
  projectId?: string
  projectKey?: string
  versionId?: string
}

const PLAN_STATUS_META: Record<string, { label: string; badge: 'processing' | 'success' | 'error' | 'warning' | 'default' }> = {
  RUNNING: { label: '执行中', badge: 'processing' },
  COMPLETED: { label: '全部通过', badge: 'success' },
  BLOCKED: { label: '存在阻塞', badge: 'error' },
  IN_PROGRESS: { label: '推进中', badge: 'warning' },
  DRAFT: { label: '待执行', badge: 'default' },
}

const SOURCE_LABELS: Record<string, string> = {
  MANUAL_CASES: '手工用例转化',
  REQUIREMENT: '需求规格',
  CATALOG: '仓库目录',
  AGENT_GEN: 'Agent 生成',
  AUTO_CREATED: '执行自动聚合',
}

const buildSamplePlanJson = (projectKey: string) =>
  JSON.stringify(
    {
      project_key: projectKey || 'mall-trade',
      repo_key: 'mall-e2e',
      plan_key: `plan-demo-${new Date().toISOString().slice(11, 19).replace(/:/g, '')}`,
      name: 'v2.5 订单与支付自动化验收计划（来源：手工用例集）',
      description: '由自动化项目/Agent 根据手工测试用例生成的执行计划，后续可关联多次回归与调试执行。',
      source_type: 'MANUAL_CASES',
      source_ref: 'REQ-2088 · 手工用例集 (3条示例)',
      branch: 'release/2.5',
      env_name: 'staging',
      created_by: 'automation-repo',
      planned_cases: [
        {
          case_code: 'TC-501',
          source_case_ref: '手工用例 TC-501 · 普通商品提交订单',
          name: '普通商品提交订单并生成订单号',
          module_name: '交易主流程',
          suite: 'specs/order/checkout.spec.ts',
          suite_title: '普通订单下单',
          engine_type: 'PW',
          priority: 'P0',
        },
        {
          case_code: 'TC-502',
          source_case_ref: '手工用例 TC-502 · 满减叠加券门槛校验',
          name: '满 300 减 50 后不可叠加满 280 平台券',
          module_name: '满减与优惠券叠加',
          suite: 'cases/promo/coupon-stack.yaml',
          suite_title: '满减与平台券叠加',
          engine_type: 'YAML',
          priority: 'P0',
        },
        {
          case_code: 'TC-503',
          source_case_ref: '手工用例 TC-503 · 拆单部分退款',
          name: '拆单部分退款分摊金额精度校验',
          module_name: '逆向退款与券回滚',
          suite: 'specs/refund/split-refund.spec.ts',
          suite_title: '拆单部分退款',
          engine_type: 'PW',
          priority: 'P1',
        },
      ],
    },
    null,
    2,
  )

const buildSampleRunJson = (projectKey: string, defaultPlanKey?: string) =>
  JSON.stringify(
    {
      project_key: projectKey || 'mall-trade',
      repo_key: 'mall-e2e',
      plan_key: defaultPlanKey || 'plan-v24-promo-checkout',
      run_key: `debug-run-${new Date().toISOString().slice(11, 19).replace(/:/g, '')}`,
      run_scope: 'DEBUG',
      branch: 'release/2.4',
      trigger_type: 'API',
      env_name: 'staging',
      runner_node: 'external-ci-runner',
      duration_ms: 14200,
      case_records: [
        {
          case_name: '叠加红包抵扣最低实付金额边界校验',
          module_name: '满减与优惠券叠加',
          suite: 'specs/promo/redpacket-boundary.spec.ts',
          engine_type: 'PW',
          status: 'PASSED',
          duration_ms: 6200,
        },
        {
          case_name: '超出售后期订单隐藏退款申请入口校验',
          module_name: '逆向退款与券回滚',
          suite: 'cases/refund/overdue-guard.yaml',
          engine_type: 'YAML',
          status: 'BLOCKED',
          duration_ms: 8000,
          block_category: 'DATA_BLOCKED',
          error_category: '测试数据阻塞',
          diagnosis_phenomenon: '在「我的订单」筛选 30 天前历史订单时，测试账号下无超期已完成订单，无法校验退款入口隐藏逻辑。',
          diagnosis_summary: '测试账号缺少超过 30 天售后期的已完成订单数据。',
          diagnosis_suggestion: '造数脚本预置一条完成时间早于 31 天的历史订单。',
        },
      ],
    },
    null,
    2,
  )

export const UiRunsPage: React.FC<Props> = ({ projectId, projectKey }) => {
  const navigate = useNavigate()
  const [plans, setPlans] = useState<UiExecutionPlan[]>([])
  const [loading, setLoading] = useState(false)
  const [keyword, setKeyword] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('ALL')
  const [ingestOpen, setIngestOpen] = useState(false)
  const [ingestMode, setIngestMode] = useState<'plan' | 'run'>('plan')
  const [jsonText, setJsonText] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [simulating, setSimulating] = useState(false)

  const loadPlans = async (silent = false) => {
    if (!silent) setLoading(true)
    try {
      const list = await api.listExecutionPlans({ project_id: projectId })
      setPlans(list)
    } finally {
      if (!silent) setLoading(false)
    }
  }

  useEffect(() => {
    loadPlans()
  }, [projectId])

  // Auto-poll every 2.5s whenever any plan is currently RUNNING
  const hasRunningPlan = useMemo(() => plans.some((p) => p.status === 'RUNNING'), [plans])
  useEffect(() => {
    if (!hasRunningPlan) return
    const timer = window.setInterval(() => loadPlans(true), 2500)
    return () => window.clearInterval(timer)
  }, [hasRunningPlan, projectId])

  const aggregate = useMemo(() => {
    let totalCases = 0
    let passed = 0
    let dataBlocked = 0
    let businessIssue = 0
    let scriptIssue = 0
    let notRun = 0
    let runningPlans = 0
    let inProgressPlans = 0
    let blockedPlans = 0
    let completedPlans = 0
    plans.forEach((p) => {
      totalCases += p.total_cases
      passed += p.passed_count
      dataBlocked += p.data_blocked_count
      businessIssue += p.business_issue_count
      scriptIssue += p.script_issue_count
      notRun += p.not_run_count
      if (p.status === 'RUNNING') runningPlans += 1
      else if (p.status === 'COMPLETED') completedPlans += 1
      else if (p.status === 'BLOCKED') blockedPlans += 1
      else inProgressPlans += 1
    })
    return {
      planCount: plans.length,
      totalCases,
      passed,
      dataBlocked,
      businessIssue,
      scriptIssue,
      notRun,
      runningPlans,
      inProgressPlans,
      blockedPlans,
      completedPlans,
    }
  }, [plans])

  const filteredPlans = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    const list = plans.filter((p) => {
      if (statusFilter !== 'ALL') {
        if (statusFilter === 'IN_PROGRESS' && !['IN_PROGRESS', 'DRAFT'].includes(p.status)) {
          return false
        } else if (statusFilter !== 'IN_PROGRESS' && p.status !== statusFilter) {
          return false
        }
      }
      if (!kw) return true
      return (
        p.name.toLowerCase().includes(kw) ||
        p.plan_key.toLowerCase().includes(kw) ||
        p.source_ref.toLowerCase().includes(kw) ||
        p.branch.toLowerCase().includes(kw)
      )
    })
    return [...list].sort((a, b) => {
      if (a.status === 'RUNNING' && b.status !== 'RUNNING') return -1
      if (b.status === 'RUNNING' && a.status !== 'RUNNING') return 1
      return 0
    })
  }, [plans, keyword, statusFilter])

  const handleOpenIngest = (mode: 'plan' | 'run') => {
    setIngestMode(mode)
    setJsonText(
      mode === 'plan'
        ? buildSamplePlanJson(projectKey || 'mall-trade')
        : buildSampleRunJson(projectKey || 'mall-trade', plans[0]?.plan_key),
    )
    setIngestOpen(true)
  }

  const handleSimulateLive = async () => {
    setSimulating(true)
    try {
      const targetPlanKey = plans[0]?.plan_key
      const res = await api.simulateLivePlan(projectKey || 'mall-trade', targetPlanKey)
      message.success(`已发起实时并行执行记录 ${res.run_key}（归属计划：${res.plan_key || res.plan_name}）`)
      setStatusFilter('ALL')
      await loadPlans(true)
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
      if (ingestMode === 'plan') {
        const created = await api.ingestExecutionPlan(parsed)
        message.success(`执行计划同步成功：${created.name}（${created.total_cases} 条用例）`)
        setIngestOpen(false)
        await loadPlans()
        navigate(`/execution-plans/${encodeURIComponent(created.plan_key)}`)
      } else {
        const created = await api.ingestUiRun(parsed)
        message.success(`执行记录 ${created.run_key} 已上报并自动汇总到计划 ${created.plan_key}`)
        setIngestOpen(false)
        await loadPlans()
        navigate(`/execution-plans/${encodeURIComponent(created.plan_key)}`)
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '上报失败')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* Project-wide Plan Health Strip */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(6, minmax(0, 1fr))',
          gap: 10,
        }}
      >
        {[
          { label: '执行计划数', value: aggregate.planCount, color: '#0f172a', sub: '一计划关联多次执行' },
          { label: '计划总用例', value: aggregate.totalCases, color: '#1d4ed8', sub: '目标覆盖总规模' },
          { label: '已通过（最新）', value: aggregate.passed, color: '#15803d', sub: '按最后一次执行统计' },
          { label: '数据 / 环境阻塞', value: aggregate.dataBlocked, color: '#c2410c', sub: '待补数据/调整账号环境' },
          { label: '业务结果问题', value: aggregate.businessIssue, color: '#dc2626', sub: '疑似产品缺陷/断言不符' },
          { label: '未执行 / 遗漏', value: aggregate.notRun, color: '#475569', sub: '尚未被执行记录覆盖' },
        ].map((item) => (
          <Card key={item.label} size="small" styles={{ body: { padding: '12px 14px' } }}>
            <div style={{ fontSize: 12, color: '#64748b' }}>{item.label}</div>
            <div style={{ fontSize: 22, fontWeight: 700, color: item.color, lineHeight: 1.3, marginTop: 2 }}>
              {item.value}
            </div>
            <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 2 }}>{item.sub}</div>
          </Card>
        ))}
      </div>

      {/* Execution Plans Table Card */}
      <Card
        title={
          <Space size={10}>
            <span>UI 自动化执行计划</span>
            {aggregate.runningPlans > 0 && (
              <Tag color="processing" style={{ margin: 0 }}>
                <Badge status="processing" /> {aggregate.runningPlans} 个计划执行中
              </Tag>
            )}
          </Space>
        }
        extra={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={() => loadPlans()}>
              刷新
            </Button>
            <Button icon={<CloudUploadOutlined />} onClick={() => handleOpenIngest('plan')}>
              创建计划 / 上报执行
            </Button>
            <Button
              type="primary"
              icon={<ThunderboltOutlined />}
              loading={simulating}
              onClick={handleSimulateLive}
            >
              模拟实时并行调试
            </Button>
          </Space>
        }
      >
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
                { label: `全部 (${aggregate.planCount})`, value: 'ALL' },
                {
                  label: (
                    <Space size={4}>
                      {aggregate.runningPlans > 0 && <Badge status="processing" />}
                      <span>执行中 ({aggregate.runningPlans})</span>
                    </Space>
                  ),
                  value: 'RUNNING',
                },
                { label: `推进中 (${aggregate.inProgressPlans})`, value: 'IN_PROGRESS' },
                { label: `存在阻塞 (${aggregate.blockedPlans})`, value: 'BLOCKED' },
                { label: `全部通过 (${aggregate.completedPlans})`, value: 'COMPLETED' },
              ]}
            />
            <Input.Search
              allowClear
              placeholder="搜索计划名 / plan_key / 输入来源 / 分支…"
              style={{ width: 280 }}
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
            />
          </Space>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {hasRunningPlan
              ? '检测到运行中计划，页面每 2.5 秒自动同步最新汇总'
              : '每个执行计划汇总全部目标用例的最后一次执行结果，并保留多次执行记录'}
          </Typography.Text>
        </div>

        <Table<UiExecutionPlan>
          rowKey="id"
          size="middle"
          loading={loading}
          dataSource={filteredPlans}
          pagination={{ pageSize: 12, showTotal: (t) => `共 ${t} 个执行计划` }}
          columns={[
            {
              title: '执行计划与输入来源',
              render: (_, p) => (
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <a
                      style={{ fontWeight: 600, fontSize: 14, color: '#0f172a' }}
                      onClick={() => navigate(`/execution-plans/${encodeURIComponent(p.plan_key)}`)}
                    >
                      {p.name}
                    </a>
                    <Tag style={{ margin: 0, fontSize: 11, color: '#475569' }}>
                      {SOURCE_LABELS[p.source_type] || p.source_type}
                    </Tag>
                  </div>
                  <div style={{ fontSize: 12, color: '#64748b', marginTop: 3 }}>
                    <code>{p.plan_key}</code>
                    {p.source_ref && <span> · 来源：{p.source_ref}</span>}
                    <span> · {p.branch}</span>
                    <span> · {p.env_name}</span>
                  </div>
                </div>
              ),
            },
            {
              title: '计划达成分布（按最后一次执行汇总）',
              width: 360,
              render: (_, p) => {
                const denom = Math.max(p.total_cases, 1)
                const w = (n: number) => `${(n / denom) * 100}%`
                return (
                  <div>
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        fontSize: 12,
                        marginBottom: 4,
                      }}
                    >
                      <span>
                        达成 <strong style={{ color: '#15803d' }}>{p.pass_rate}%</strong> ({p.passed_count}/
                        {p.total_cases})
                      </span>
                      <span style={{ color: '#64748b' }}>
                        已覆盖 {p.executed_cases}/{p.total_cases} ({p.completion_rate}%)
                      </span>
                    </div>
                    <div
                      style={{
                        height: 8,
                        borderRadius: 999,
                        background: '#e2e8f0',
                        overflow: 'hidden',
                        display: 'flex',
                        gap: 1,
                      }}
                    >
                      {p.passed_count > 0 && (
                        <Tooltip title={`通过 ${p.passed_count} 条`}>
                          <div style={{ width: w(p.passed_count), background: '#22c55e' }} />
                        </Tooltip>
                      )}
                      {p.business_issue_count > 0 && (
                        <Tooltip title={`业务结果问题 ${p.business_issue_count} 条`}>
                          <div style={{ width: w(p.business_issue_count), background: '#ef4444' }} />
                        </Tooltip>
                      )}
                      {p.data_blocked_count > 0 && (
                        <Tooltip title={`数据/环境阻塞 ${p.data_blocked_count} 条`}>
                          <div style={{ width: w(p.data_blocked_count), background: '#f97316' }} />
                        </Tooltip>
                      )}
                      {p.script_issue_count > 0 && (
                        <Tooltip title={`脚本问题 ${p.script_issue_count} 条`}>
                          <div style={{ width: w(p.script_issue_count), background: '#8b5cf6' }} />
                        </Tooltip>
                      )}
                      {p.other_failed_count > 0 && (
                        <Tooltip title={`其他失败 ${p.other_failed_count} 条`}>
                          <div style={{ width: w(p.other_failed_count), background: '#f43f5e' }} />
                        </Tooltip>
                      )}
                      {p.running_count > 0 && (
                        <Tooltip title={`执行中 ${p.running_count} 条`}>
                          <div style={{ width: w(p.running_count), background: '#3b82f6' }} />
                        </Tooltip>
                      )}
                    </div>
                    <div
                      style={{
                        marginTop: 5,
                        fontSize: 11.5,
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: '2px 10px',
                        color: '#475569',
                      }}
                    >
                      <span style={{ color: '#15803d' }}>通过 {p.passed_count}</span>
                      {p.data_blocked_count > 0 && (
                        <span style={{ color: '#c2410c', fontWeight: 500 }}>
                          数据阻塞 {p.data_blocked_count}
                        </span>
                      )}
                      {p.business_issue_count > 0 && (
                        <span style={{ color: '#dc2626', fontWeight: 500 }}>
                          业务问题 {p.business_issue_count}
                        </span>
                      )}
                      {p.script_issue_count > 0 && (
                        <span style={{ color: '#6d28d9' }}>脚本 {p.script_issue_count}</span>
                      )}
                      {p.not_run_count > 0 && (
                        <span style={{ color: '#64748b' }}>未执行 {p.not_run_count}</span>
                      )}
                    </div>
                  </div>
                )
              },
            },
            {
              title: '关联执行记录',
              width: 145,
              render: (_, p) => (
                <div style={{ fontSize: 12 }}>
                  <Space size={4}>
                    <HistoryOutlined style={{ color: '#64748b' }} />
                    <strong>{p.run_count} 次执行</strong>
                  </Space>
                  <div style={{ fontSize: 11.5, color: '#94a3b8', marginTop: 2 }}>
                    {p.latest_run_at ? p.latest_run_at.replace('T', ' ').slice(5, 16) : '尚未执行'}
                  </div>
                </div>
              ),
            },
            {
              title: '计划状态',
              width: 100,
              dataIndex: 'status',
              render: (v: string) => {
                const m = PLAN_STATUS_META[v] || { label: v, badge: 'default' as const }
                return <Badge status={m.badge} text={m.label} />
              },
            },
            {
              title: '操作',
              width: 175,
              fixed: 'right',
              render: (_, p) => (
                <Space size={4}>
                  <Button
                    type="primary"
                    size="small"
                    ghost
                    icon={<FolderOpenOutlined />}
                    onClick={() => navigate(`/execution-plans/${encodeURIComponent(p.plan_key)}`)}
                  >
                    计划详情
                  </Button>
                  {p.latest_run_key && (
                    <Tooltip title={`直达最近一次执行报告 (${p.latest_run_key})`}>
                      <Button
                        type="link"
                        size="small"
                        icon={<EyeOutlined />}
                        onClick={() => navigate(`/ui-runs/${p.latest_run_key}/report`)}
                      >
                        最新报告
                      </Button>
                    </Tooltip>
                  )}
                </Space>
              ),
            },
          ]}
        />
      </Card>

      {/* Plan Create & Run Ingest OpenAPI Drawer */}
      <Drawer
        open={ingestOpen}
        onClose={() => setIngestOpen(false)}
        size="large"
        title="自动化项目联调：创建执行计划 / 上报单次执行"
        extra={
          <Button type="primary" loading={submitting} onClick={handleIngest}>
            {ingestMode === 'plan' ? '同步计划并查看' : '上报执行并汇总到计划'}
          </Button>
        }
      >
        <Tabs
          activeKey={ingestMode}
          onChange={(k) => {
            const next = k as 'plan' | 'run'
            setIngestMode(next)
            setJsonText(
              next === 'plan'
                ? buildSamplePlanJson(projectKey || 'mall-trade')
                : buildSampleRunJson(projectKey || 'mall-trade', plans[0]?.plan_key),
            )
          }}
          items={[
            { key: 'plan', label: '1. 创建/更新执行计划 (POST /ingest/execution-plans)' },
            { key: 'run', label: '2. 上报单次执行记录 (POST /ingest/ui-runs)' },
          ]}
        />
        <Typography.Paragraph type="secondary" style={{ fontSize: 12.5, marginBottom: 10 }}>
          {ingestMode === 'plan'
            ? '由自动化项目或 Agent 通过 `e2e-plan create` / OpenAPI 创建执行计划并声明全部预期用例（例如 170 条），幂等更新时自动保留已有用例的最新执行进展。'
            : '单次回归或局部调试通过 `plan_key` 挂载到对应执行计划下，平台自动按每条用例最后一次执行结果刷新计划达成度与阻塞归因分布。'}
        </Typography.Paragraph>
        <Input.TextArea
          rows={22}
          value={jsonText}
          onChange={(e) => setJsonText(e.target.value)}
          style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 12 }}
        />
      </Drawer>
    </div>
  )
}
