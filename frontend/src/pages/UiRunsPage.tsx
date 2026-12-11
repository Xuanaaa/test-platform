import React, { useEffect, useMemo, useState } from 'react'
import {
  Badge,
  Button,
  Card,
  Col,
  Drawer,
  Input,
  message,
  Progress,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from 'antd'
import {
  CloudUploadOutlined,
  EyeOutlined,
  ReloadOutlined,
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
      version_name: 'v2.4.0',
      repo_key: 'mall-e2e',
      run_key: `json-run-${new Date().toISOString().slice(11, 19).replace(/:/g, '')}`,
      report_name: '商城核心链路 JSON 上报回归报告',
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
            {
              index: 2,
              title: '点击提交订单按钮',
              action: "click locator('#submit-order-btn')",
              status: 'PASSED',
              duration_ms: 4200,
              time_offset: '00:06.4',
              changed: true,
              expected_value: '确认提交订单',
              actual_value: '立即提交订单',
            },
          ],
        },
        {
          case_name: '商城工单审核 - 异常待审核数量断言失败',
          module_name: 'mall',
          engine_type: 'YAML',
          status: 'FAILED',
          duration_ms: 14200,
          error_category: '业务断言失败',
          error_message: 'Expected: 待审核工单数 0, Received: 1（TK-2026-08 仍处于待审核状态）',
          step_snapshots: [
            {
              index: 1,
              title: '筛选待审核工单列表',
              action: 'aiAct: 筛选状态为待审核的工单',
              status: 'PASSED',
              duration_ms: 5400,
              time_offset: '00:05.4',
              changed: false,
            },
            {
              index: 2,
              title: '断言剩余待审核工单数为 0',
              action: 'aiAssert: 待审核工单数量等于 0',
              status: 'FAILED',
              duration_ms: 8800,
              time_offset: '00:14.2',
              changed: false,
              error: '实际页面显示剩余 1 条待审核工单（TK-2026-08）',
            },
          ],
        },
        {
          case_name: '商品检索与加购 - 搜索企业版商品加入购物车',
          module_name: 'inventory',
          engine_type: 'PW',
          status: 'PASSED',
          duration_ms: 7800,
          step_snapshots: [
            {
              index: 1,
              title: '搜索关键字并加入购物车',
              action: 'test.step: searchAndAddToCart',
              status: 'PASSED',
              duration_ms: 7800,
              time_offset: '00:07.8',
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
  const [statusFilter, setStatusFilter] = useState<string | undefined>()
  const [ingestOpen, setIngestOpen] = useState(false)
  const [jsonText, setJsonText] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const loadRuns = async () => {
    setLoading(true)
    try {
      const list = await api.listUiRuns(projectId, versionId)
      setRuns(list)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadRuns()
  }, [projectId, versionId])

  const filteredRuns = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    return runs.filter((r) => {
      if (statusFilter && r.status !== statusFilter) return false
      if (!kw) return true
      const rName = String(r.summary_json?.reportName || '').toLowerCase()
      return (
        r.run_key.toLowerCase().includes(kw) ||
        rName.includes(kw) ||
        r.branch.toLowerCase().includes(kw) ||
        r.plan_key.toLowerCase().includes(kw)
      )
    })
  }, [runs, keyword, statusFilter])

  const stats = useMemo(() => {
    const totalRuns = runs.length
    const totalCases = runs.reduce((acc, r) => acc + r.total_count, 0)
    const passedCases = runs.reduce((acc, r) => acc + r.passed_count, 0)
    const failedRuns = runs.filter((r) => r.status !== 'PASSED').length
    const avgPassRate = totalCases ? +((passedCases / totalCases) * 100).toFixed(1) : 0
    return { totalRuns, totalCases, avgPassRate, failedRuns }
  }, [runs])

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
    <div>
      {/* Clean summary metrics strip */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="执行批次总数" value={stats.totalRuns} suffix="次" />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="累计平均通过率"
              value={stats.avgPassRate}
              suffix="%"
              valueStyle={{ color: stats.avgPassRate >= 85 ? '#389e0d' : '#d48806' }}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="累计执行用例" value={stats.totalCases} suffix="条" />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="存在失败批次"
              value={stats.failedRuns}
              suffix="次"
              valueStyle={{ color: stats.failedRuns > 0 ? '#cf1322' : '#389e0d' }}
            />
          </Card>
        </Col>
      </Row>

      {/* Formal execution records table */}
      <Card
        title="UI 自动化执行记录"
        extra={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={loadRuns}>
              刷新
            </Button>
            <Button
              type="primary"
              icon={<CloudUploadOutlined />}
              onClick={() => {
                setJsonText(buildSampleJson(projectKey || 'mall-trade'))
                setIngestOpen(true)
              }}
            >
              JSON 上报调试
            </Button>
          </Space>
        }
      >
        <Space wrap style={{ marginBottom: 16 }}>
          <Input.Search
            allowClear
            placeholder="搜索 Run Key / 报告名称 / 分支"
            style={{ width: 280 }}
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
          <Select
            allowClear
            placeholder="执行状态"
            style={{ width: 140 }}
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { value: 'PASSED', label: '全部通过' },
              { value: 'FAILED', label: '存在失败' },
            ]}
          />
        </Space>

        <Table<UiExecutionRun>
          rowKey="id"
          loading={loading}
          dataSource={filteredRuns}
          pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条执行记录` }}
          columns={[
            {
              title: '报告名称 / 执行批次',
              render: (_, r) => (
                <div>
                  <a
                    style={{ fontWeight: 600, fontSize: 14 }}
                    onClick={() => navigate(`/ui-runs/${r.run_key}/report`)}
                  >
                    {r.summary_json?.reportName || `UI 自动化报告 #${r.run_key}`}
                  </a>
                  <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
                    <code>{r.run_key}</code> · 计划 {r.plan_key}
                  </div>
                </div>
              ),
            },
            {
              title: '分支 / 环境',
              render: (_, r) => (
                <Space direction="vertical" size={2}>
                  <Tag style={{ margin: 0 }}>{r.branch}</Tag>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {r.env_name} · {r.trigger_type}
                  </Typography.Text>
                </Space>
              ),
            },
            {
              title: '双引擎分布',
              render: (_, r) => {
                const eng = r.summary_json?.byEngine || {}
                const keys = Object.keys(eng)
                if (!keys.length) return <Typography.Text type="secondary">-</Typography.Text>
                return (
                  <Space size={4} wrap>
                    {keys.map((k) => (
                      <Tag key={k} color={k.includes('yaml') ? 'purple' : 'blue'}>
                        {k.includes('yaml') ? 'YAML' : 'PW'} {eng[k].passed}/{eng[k].total}
                      </Tag>
                    ))}
                  </Space>
                )
              },
            },
            {
              title: '通过率',
              width: 170,
              render: (_, r) => (
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                    <strong>{r.pass_rate}%</strong>
                    <span style={{ color: '#64748b' }}>
                      {r.passed_count}/{r.total_count}
                    </span>
                  </div>
                  <Progress
                    percent={Number(r.pass_rate)}
                    size="small"
                    showInfo={false}
                    strokeColor={r.failed_count > 0 ? '#ff4d4f' : '#52c41a'}
                  />
                </div>
              ),
            },
            {
              title: '状态',
              width: 100,
              dataIndex: 'status',
              render: (v) => (
                <Badge
                  status={v === 'PASSED' ? 'success' : 'error'}
                  text={v === 'PASSED' ? '通过' : '失败'}
                />
              ),
            },
            {
              title: '耗时',
              width: 90,
              dataIndex: 'duration_ms',
              render: (v) => `${(v / 1000).toFixed(1)}s`,
            },
            {
              title: '执行时间',
              width: 165,
              dataIndex: 'started_at',
              render: (v: string) => v.replace('T', ' ').slice(0, 19),
            },
            {
              title: '操作',
              width: 110,
              fixed: 'right',
              render: (_, r) => (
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
      </Card>

      {/* JSON Report Ingest Drawer */}
      <Drawer
        open={ingestOpen}
        onClose={() => setIngestOpen(false)}
        width={680}
        title="上报 UI 自动化报告（JSON OpenAPI 联调）"
        extra={
          <Button type="primary" loading={submitting} onClick={handleIngest}>
            提交上报并预览报告
          </Button>
        }
      >
        <Typography.Paragraph type="secondary" style={{ fontSize: 13 }}>
          调用接口 <code>POST /api/v1/ingest/ui-runs</code>。上报后后端自动入库 MySQL 并生成标准{' '}
          <code>widgets/summary.json</code>、<code>replay-index.json</code> 与{' '}
          <code>replay-data/*.json</code>，提交后立即跳转到嵌入式报告页预览。
        </Typography.Paragraph>
        <Input.TextArea
          rows={24}
          value={jsonText}
          onChange={(e) => setJsonText(e.target.value)}
          style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 12 }}
        />
      </Drawer>
    </div>
  )
}
