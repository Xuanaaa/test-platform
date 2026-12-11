import React, { useEffect, useState } from 'react'
import { Card, Col, Progress, Row, Space, Spin, Table, Tag, Tooltip, Typography } from 'antd'
import { ArrowRightOutlined } from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'

interface Props {
  projectId?: string
}

const rateColor = (val: number, good = 75, warn = 55) =>
  val >= good ? '#16a34a' : val >= warn ? '#d97706' : '#dc2626'

const rateTagColor = (val: number, good = 75, warn = 55) =>
  val >= good ? 'green' : val >= warn ? 'orange' : 'red'

export const DashboardPage: React.FC<Props> = ({ projectId }) => {
  const [data, setData] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()

  useEffect(() => {
    setLoading(true)
    api
      .getProcessDashboard(projectId)
      .then(setData)
      .finally(() => setLoading(false))
  }, [projectId])

  const drill = (params: Record<string, string | undefined>) => {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v) qs.set(k, v)
    })
    navigate(`/process-records${qs.toString() ? `?${qs.toString()}` : ''}`)
  }

  const gen = data?.generation || {}
  const exec = data?.execution || {}
  const domainStats: any[] = data?.domain_stats || []

  const genTotal = Math.max(1, gen.total_generated || 0)
  const alertTotal = Math.max(1, exec.alert_total || 0)

  return (
    <Spin spinning={loading}>
      <div
        style={{
          marginBottom: 14,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}
      >
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          聚焦 UI 自动化核心质量指标（生成质量 + 执行拦截）·{' '}
          <strong>点击任意指标卡、结构色段或业务域行即可下钻查看过程明细</strong>
        </Typography.Text>
        <a onClick={() => drill({})}>
          查看全部过程明细 <ArrowRightOutlined />
        </a>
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

      {/* SECTION 3: Business Domain 6-Metric Quality Benchmark Table */}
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
