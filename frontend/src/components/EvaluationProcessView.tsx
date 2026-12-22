import React, { useEffect, useState } from 'react'
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Input,
  message,
  Progress,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd'
import { ArrowLeftOutlined, ReloadOutlined, SyncOutlined } from '@ant-design/icons'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  evaluationApi,
  type EvalFact,
  type EvalJob,
  type EvalListItem,
  type EvalListResponse,
  type EvalObjectDetail,
  type EvalSnapshotItem,
} from '../api/evaluation'
import {
  BADCASE_CAUSE_LABELS,
  buildBackDashboardUrl,
  FACT_KIND_LABELS,
  formatBeijingTime,
  formatMetricFraction,
  formatMetricValue,
  getExpectedRevision,
  JOB_STATUS_META,
  METRIC_STATUS_META,
} from './evaluationView'
import './EvaluationProcessView.css'

interface Props {
  projectId?: string
}

const CAUSE_OPTIONS = Object.entries(BADCASE_CAUSE_LABELS).map(([k, v]) => ({
  value: k,
  label: `${k} · ${v}`,
}))

export const EvaluationProcessView: React.FC<Props> = ({ projectId }) => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const panel = (searchParams.get('panel') as 'objects' | 'review' | 'jobs') || 'objects'
  const snapshotId = searchParams.get('snapshot_id') || undefined
  const filterId = searchParams.get('filter_id') || undefined
  const metricCode = searchParams.get('code') || undefined
  const bucket = (searchParams.get('bucket') as 'numerator' | 'denominator' | 'complement' | 'pending') || 'denominator'
  const kindFilter = searchParams.get('kind') || undefined
  const statusFilter = searchParams.get('status') || undefined
  const causeFilter = searchParams.get('cause') || undefined
  const keywordFilter = searchParams.get('keyword') || undefined

  const [listData, setListData] = useState<EvalListResponse | null>(null)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)

  // Jobs & snapshots panel state
  const [jobs, setJobs] = useState<EvalJob[]>([])
  const [snapshots, setSnapshots] = useState<EvalSnapshotItem[]>([])
  const [jobsLoading, setJobsLoading] = useState(false)
  const [collectWorkitem, setCollectWorkitem] = useState('')
  const [jobActionBusy, setJobActionBusy] = useState(false)

  // Detail drawer + annotation form state
  const [detail, setDetail] = useState<EvalObjectDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [annOperator, setAnnOperator] = useState('qa-reviewer')
  const [annReason, setAnnReason] = useState('')
  const [annSubmitting, setAnnSubmitting] = useState(false)
  const [newSnapReady, setNewSnapReady] = useState<string | null>(null)
  const [selectedCause, setSelectedCause] = useState<string>('SCRIPT')

  const updateParam = (updates: Record<string, string | undefined>) => {
    const next = new URLSearchParams(searchParams)
    next.set('view', 'evaluation')
    Object.entries(updates).forEach(([k, v]) => {
      if (v) next.set(k, v)
      else next.delete(k)
    })
    setPage(1)
    setSearchParams(next)
  }

  const loadList = async () => {
    if (!projectId || panel === 'jobs') return
    setLoading(true)
    try {
      if (panel === 'objects' && metricCode) {
        const res = await evaluationApi.getMetricMembers(metricCode, {
          project_id: projectId,
          snapshot_id: snapshotId,
          filter_id: filterId,
          bucket,
          page,
          page_size: 20,
          keyword: keywordFilter,
        })
        setListData(res)
      } else {
        const res = await evaluationApi.listObjects({
          project_id: projectId,
          snapshot_id: snapshotId,
          filter_id: filterId,
          kind: kindFilter,
          status: statusFilter,
          cause: causeFilter,
          keyword: keywordFilter,
          review: panel === 'review' ? 'pending' : undefined,
          page,
          page_size: 20,
        })
        setListData(res)
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载评测明细失败')
    } finally {
      setLoading(false)
    }
  }

  const loadJobs = async () => {
    if (!projectId || panel !== 'jobs') return
    setJobsLoading(true)
    try {
      const [jRes, sRes] = await Promise.all([
        evaluationApi.listJobs(projectId, 1, 30),
        evaluationApi.listSnapshots(projectId, 1, 20),
      ])
      setJobs(jRes.items || [])
      setSnapshots(sRes.items || [])
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载评测任务失败')
    } finally {
      setJobsLoading(false)
    }
  }

  useEffect(() => {
    loadList()
  }, [projectId, panel, snapshotId, filterId, metricCode, bucket, kindFilter, statusFilter, causeFilter, keywordFilter, page])

  useEffect(() => {
    loadJobs()
  }, [projectId, panel])

  const openDetail = async (row: { kind: string; object_id: string }) => {
    if (!projectId) return
    setDetailLoading(true)
    setNewSnapReady(null)
    try {
      const res = await evaluationApi.getObjectDetail(row.kind, row.object_id, {
        project_id: projectId,
        snapshot_id: listData?.snapshot_id || snapshotId,
        filter_id: listData?.filter_id || filterId,
      })
      setDetail(res)
      if (res.target.kind === 'badcase' && res.target.data?.cause) {
        setSelectedCause(String(res.target.data.cause))
      }
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载评测对象详情失败')
    } finally {
      setDetailLoading(false)
    }
  }

  const submitReview = async (
    targetObj: Pick<EvalFact, 'kind' | 'object_id' | 'version'>,
    field: string,
    value: any,
    successText: string,
  ) => {
    if (!projectId || !detail) return
    if (!annOperator.trim()) {
      message.warning('请填写审核人名称')
      return
    }
    setAnnSubmitting(true)
    try {
      const expectedRev = getExpectedRevision(
        detail.current_revisions,
        targetObj.kind,
        targetObj.object_id,
        targetObj.version,
        field,
      )
      const res = await evaluationApi.submitAnnotation(projectId, {
        kind: targetObj.kind,
        object_id: targetObj.object_id,
        version: targetObj.version,
        field,
        value,
        operator: annOperator.trim(),
        reason: annReason.trim(),
        expected_revision: expectedRev,
      })

      // Poll job if still running/queued
      let job = res.job || (await evaluationApi.getJob(projectId, res.job_id))
      for (let i = 0; i < 6 && (job.status === 'queued' || job.status === 'running'); i++) {
        await new Promise((r) => setTimeout(r, 300))
        job = await evaluationApi.getJob(projectId, res.job_id)
      }

      message.success(`${successText}（旧快照保持不变，已生成新评测快照）`)
      setAnnReason('')
      if (job.snapshot_id) {
        setNewSnapReady(job.snapshot_id)
      }
      // Refresh detail on current snapshot (keeps immutable view, updates live revisions)
      await openDetail({ kind: detail.target.kind, object_id: detail.target.object_id })
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '提交人工标注失败')
    } finally {
      setAnnSubmitting(false)
    }
  }

  const triggerManualJob = async (mode: 'scan' | 'collect' | 'recompute') => {
    if (!projectId) return
    if (mode === 'collect' && !collectWorkitem.trim()) {
      message.warning('请输入要采集的工单 ID')
      return
    }
    setJobActionBusy(true)
    try {
      const job = await evaluationApi.createJob(projectId, {
        mode,
        workitem_id: mode === 'collect' ? collectWorkitem.trim() : undefined,
      })
      if (job.status === 'failed') {
        message.error(`任务执行失败：${job.error}`)
      } else {
        message.success('评测任务已执行完成')
      }
      await loadJobs()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '发起评测任务失败')
    } finally {
      setJobActionBusy(false)
    }
  }

  const handleCancelJob = async (jobId: string) => {
    if (!projectId) return
    await evaluationApi.cancelJob(projectId, jobId)
    message.success('已取消该评测任务（不影响原业务任务）')
    loadJobs()
  }

  if (!projectId) {
    return <Empty description="请先在顶部选择项目空间" />
  }

  const activeSnap = listData?.snapshot_id || snapshotId
  const activeFilter = listData?.filter_id || filterId
  const metricInfo = listData?.metric

  return (
    <div className="eval-process-root">
      <div className="eval-process-header">
        <Space wrap size={10}>
          <Segmented
            value={panel}
            onChange={(v) =>
              updateParam({
                panel: String(v),
                code: v === 'objects' ? metricCode : undefined,
                bucket: v === 'objects' && metricCode ? bucket : undefined,
              })
            }
            options={[
              { label: '业务评测明细', value: 'objects' },
              { label: '待人工复核', value: 'review' },
              { label: '评测任务管理', value: 'jobs' },
            ]}
          />
          {activeSnap && (
            <Tag color="blue">
              快照 {activeSnap.slice(0, 8)} · 规则 {listData?.rule_version || 'v0.2.0'}
            </Tag>
          )}
        </Space>

        <Space>
          <Button
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={() => navigate(buildBackDashboardUrl(activeSnap, activeFilter))}
          >
            返回效果看板
          </Button>
          <Button
            size="small"
            icon={<ReloadOutlined />}
            onClick={() => (panel === 'jobs' ? loadJobs() : loadList())}
          >
            刷新
          </Button>
        </Space>
      </div>

      {/* Snapshot staleness alert */}
      {panel !== 'jobs' &&
        listData?.latest_snapshot_id &&
        activeSnap &&
        listData.latest_snapshot_id !== activeSnap && (
          <Alert
            type="info"
            showIcon
            message="当前正在查看历史固定快照（卡片与下钻口径严格一致），已有更新快照发布。"
            action={
              <Button
                size="small"
                type="primary"
                onClick={() =>
                  updateParam({ snapshot_id: listData.latest_snapshot_id || undefined, filter_id: undefined })
                }
              >
                切换到最新快照
              </Button>
            }
          />
        )}

      {panel === 'jobs' ? (
        <Space direction="vertical" size={14} style={{ width: '100%' }}>
          <Card size="small" title="发起托管评测任务（只读采集与计算，绝不触发业务重跑）">
            <Space wrap>
              <Button
                type="primary"
                icon={<SyncOutlined />}
                loading={jobActionBusy}
                onClick={() => triggerManualJob('scan')}
              >
                项目增量扫描
              </Button>
              <Button loading={jobActionBusy} onClick={() => triggerManualJob('recompute')}>
                仅重算指标快照
              </Button>
              <Input
                placeholder="输入 AutoWonder 工单 ID"
                style={{ width: 220 }}
                value={collectWorkitem}
                onChange={(e) => setCollectWorkitem(e.target.value)}
              />
              <Button loading={jobActionBusy} onClick={() => triggerManualJob('collect')}>
                单工单采集评测
              </Button>
            </Space>
          </Card>

          <Card size="small" title={`评测任务列表（${jobs.length}）`}>
            <Table
              rowKey="id"
              size="small"
              loading={jobsLoading}
              dataSource={jobs}
              pagination={{ pageSize: 10 }}
              columns={[
                { title: '任务 ID', dataIndex: 'id', width: 110, render: (v: string) => <code>{v.slice(0, 10)}</code> },
                {
                  title: '模式 / 触发',
                  width: 150,
                  render: (_: any, r: EvalJob) => (
                    <Space size={4}>
                      <Tag color="blue">{r.mode}</Tag>
                      <Tag>{r.trigger}</Tag>
                    </Space>
                  ),
                },
                { title: '工单', dataIndex: 'workitem_id', width: 130, render: (v: string) => v || '全项目' },
                {
                  title: '状态',
                  dataIndex: 'status',
                  width: 100,
                  render: (v: string) => {
                    const m = JOB_STATUS_META[v] || { label: v, color: 'default' }
                    return <Tag color={m.color}>{m.label}</Tag>
                  },
                },
                {
                  title: '进度',
                  dataIndex: 'progress',
                  width: 110,
                  render: (v: number) => <Progress percent={v} size="small" />,
                },
                { title: '重试', dataIndex: 'retries', width: 60 },
                {
                  title: '创建时间',
                  dataIndex: 'created_at',
                  width: 165,
                  render: (v: string) => formatBeijingTime(v),
                },
                {
                  title: '结果 / 错误',
                  ellipsis: true,
                  render: (_: any, r: EvalJob) =>
                    r.error ? (
                      <Typography.Text type="danger">{r.error}</Typography.Text>
                    ) : r.snapshot_id ? (
                      <a onClick={() => navigate(buildBackDashboardUrl(r.snapshot_id, 'all'))}>
                        查看快照 {r.snapshot_id.slice(0, 8)}
                      </a>
                    ) : (
                      '—'
                    ),
                },
                {
                  title: '操作',
                  width: 80,
                  render: (_: any, r: EvalJob) =>
                    r.status === 'queued' || r.status === 'running' ? (
                      <a style={{ color: '#cf1322' }} onClick={() => handleCancelJob(r.id)}>
                        取消
                      </a>
                    ) : (
                      '—'
                    ),
                },
              ]}
            />
          </Card>

          <Card size="small" title={`已发布评测快照历史（${snapshots.length}）`}>
            <Table
              rowKey="id"
              size="small"
              loading={jobsLoading}
              dataSource={snapshots}
              pagination={{ pageSize: 8 }}
              columns={[
                { title: '快照 ID', dataIndex: 'id', render: (v: string) => <code>{v}</code> },
                { title: '规则版本', dataIndex: 'rule_version', width: 100 },
                { title: '输入版本', dataIndex: 'input_version', width: 160 },
                {
                  title: '发布时间（北京时间）',
                  dataIndex: 'created_at',
                  width: 180,
                  render: (v: string) => formatBeijingTime(v),
                },
                {
                  title: '操作',
                  width: 130,
                  render: (_: any, r: EvalSnapshotItem) => (
                    <a onClick={() => navigate(buildBackDashboardUrl(r.id, r.filter_id))}>
                      回看此快照看板
                    </a>
                  ),
                },
              ]}
            />
          </Card>
        </Space>
      ) : (
        <Card size="small">
          {/* Metric drill-down banner */}
          {panel === 'objects' && metricCode && (
            <div className="eval-process-drill-banner" style={{ marginBottom: 12 }}>
              <Space wrap size={10}>
                <strong>指标下钻：{metricInfo?.name || metricCode}</strong>
                {metricInfo && (
                  <>
                    <Tag color={METRIC_STATUS_META[metricInfo.status]?.color}>
                      {formatMetricValue(metricInfo)}（{formatMetricFraction(metricInfo)}）
                    </Tag>
                  </>
                )}
                <Segmented
                  size="small"
                  value={bucket}
                  onChange={(v) => updateParam({ bucket: String(v) })}
                  options={[
                    { label: `分母全集 (${metricInfo?.denominator ?? '—'})`, value: 'denominator' },
                    { label: `计入分子 (${metricInfo?.numerator ?? '—'})`, value: 'numerator' },
                    { label: '未计入分子', value: 'complement' },
                    { label: `待判 (${metricInfo?.pending ?? 0})`, value: 'pending' },
                  ]}
                />
              </Space>
              <Button size="small" onClick={() => updateParam({ code: undefined, bucket: undefined })}>
                退出指标下钻
              </Button>
            </div>
          )}

          {/* Filters */}
          <div className="eval-process-filters" style={{ marginBottom: 12 }}>
            {!metricCode && (
              <>
                <Select
                  size="small"
                  allowClear
                  placeholder="对象类型"
                  style={{ width: 130 }}
                  value={kindFilter}
                  onChange={(v) => updateParam({ kind: v })}
                  options={['case', 'delivery', 'product', 'requirement', 'alert', 'defect', 'badcase', 'workitem'].map(
                    (k) => ({ value: k, label: FACT_KIND_LABELS[k] || k }),
                  )}
                />
                <Select
                  size="small"
                  allowClear
                  placeholder="Badcase 主因"
                  style={{ width: 175 }}
                  value={causeFilter}
                  onChange={(v) => updateParam({ cause: v })}
                  options={CAUSE_OPTIONS}
                />
                {statusFilter && (
                  <Tag closable color="blue" onClose={() => updateParam({ status: undefined })}>
                    状态：{statusFilter}
                  </Tag>
                )}
              </>
            )}
            <Input.Search
              size="small"
              allowClear
              placeholder="搜索对象 ID、名称或原因…"
              style={{ width: 240 }}
              defaultValue={keywordFilter}
              onSearch={(v) => updateParam({ keyword: v || undefined })}
            />
          </div>

          <Table
            rowKey={(r: EvalListItem) => `${r.kind}:${r.object_id}:v${r.version}`}
            size="small"
            loading={loading}
            dataSource={listData?.items || []}
            pagination={{
              current: page,
              pageSize: 20,
              total: listData?.total || 0,
              onChange: (p) => setPage(p),
              showTotal: (t) => `共 ${t} 条`,
            }}
            columns={[
              {
                title: '类型',
                dataIndex: 'kind',
                width: 100,
                render: (v: string) => <Tag>{FACT_KIND_LABELS[v] || v}</Tag>,
              },
              {
                title: '对象名称 / ID',
                ellipsis: true,
                render: (_: any, r: EvalListItem) => (
                  <div>
                    <a onClick={() => openDetail(r)}>
                      <strong>{r.label}</strong>
                    </a>
                    <div style={{ fontSize: 11, color: '#64748b' }}>
                      <code>{r.object_id}</code> · v{r.version}
                    </div>
                  </div>
                ),
              },
              {
                title: '分组 / 状态',
                width: 195,
                render: (_: any, r: EvalListItem) => (
                  <Space size={4} wrap>
                    <Tag color={r.passed === true ? 'green' : r.pending ? 'orange' : r.passed === false ? 'red' : 'default'}>
                      {r.status || '—'}
                    </Tag>
                    {r.group && <Tag style={{ margin: 0 }}>{r.group}</Tag>}
                  </Space>
                ),
              },
              { title: '判定依据 / 说明', dataIndex: 'reason', ellipsis: true },
              {
                title: '归属（工单 / 模块）',
                width: 165,
                render: (_: any, r: EvalListItem) => (
                  <span style={{ fontSize: 12, color: '#475569' }}>
                    {r.workitem_id || '—'} / {r.module || '—'}
                  </span>
                ),
              },
              {
                title: '操作',
                width: 90,
                render: (_: any, r: EvalListItem) => (
                  <a onClick={() => openDetail(r)}>明细与复核</a>
                ),
              },
            ]}
          />
        </Card>
      )}

      {/* Object Timeline & Human Annotation Drawer */}
      <Drawer
        open={Boolean(detail)}
        onClose={() => setDetail(null)}
        width={760}
        loading={detailLoading}
        title={
          detail
            ? `${FACT_KIND_LABELS[detail.target.kind] || detail.target.kind} · ${detail.target.title || detail.target.object_id}`
            : '评测对象详情'
        }
      >
        {detail && (
          <div>
            {newSnapReady && (
              <Alert
                type="success"
                showIcon
                style={{ marginBottom: 12 }}
                message="人工复核结论已写入不可变审核记录，新快照已重算完成。"
                action={
                  <Button
                    size="small"
                    type="primary"
                    onClick={() => {
                      setDetail(null)
                      updateParam({ snapshot_id: newSnapReady, filter_id: undefined })
                    }}
                  >
                    切换到新快照
                  </Button>
                }
              />
            )}

            <Descriptions bordered size="small" column={2} style={{ marginBottom: 14 }}>
              <Descriptions.Item label="稳定 ID">
                <code>{detail.target.object_id}</code> (v{detail.target.version})
              </Descriptions.Item>
              <Descriptions.Item label="来源系统">{detail.target.source}</Descriptions.Item>
              <Descriptions.Item label="工单 / 批次">
                {detail.target.workitem_id || '—'} / {detail.target.batch_id || '—'}
              </Descriptions.Item>
              <Descriptions.Item label="产品 / 模块">
                {detail.target.product_id || '—'} / {detail.target.module || '—'}
              </Descriptions.Item>
              <Descriptions.Item label="发生时间">
                {formatBeijingTime(detail.target.occurred_at)}
              </Descriptions.Item>
              <Descriptions.Item label="证据引用">
                {(detail.target.evidence || []).length === 0 ? (
                  '暂无外部链接'
                ) : (
                  <Space wrap size={6}>
                    {detail.target.evidence.map((ev, i) =>
                      ev.startsWith('http') || ev.startsWith('/') ? (
                        <a key={i} href={ev} target="_blank" rel="noreferrer">
                          证据 #{i + 1}
                        </a>
                      ) : (
                        <Tag key={i}>{ev}</Tag>
                      ),
                    )}
                  </Space>
                )}
              </Descriptions.Item>
            </Descriptions>

            {/* Per-case independent round summary */}
            {detail.case_summary && (
              <>
                <div className="eval-process-section-title">
                  逐用例轮次结论（当前第 {detail.case_summary.round} 轮 · 状态：{detail.case_summary.state}）
                </div>
                <div className="eval-process-round-grid">
                  {(detail.case_summary.rounds || []).map((r) => (
                    <div key={r.round} className="eval-process-round-card">
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                        <strong>第 {r.round} 轮 (R{r.round})</strong>
                        <Tag color={r.valid_pass ? 'green' : r.state === '待补信息' ? 'orange' : 'red'}>
                          {r.conclusion}
                        </Tag>
                      </div>
                      <div style={{ fontSize: 12, color: '#475569' }}>{r.reason}</div>
                      <div style={{ fontSize: 11, color: '#64748b', marginTop: 4 }}>
                        输入版本：{r.input_version} · 尝试 {r.attempt_count} 次 · 依赖问题 {r.problem_count} 项
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}

            {/* Human Annotation Box */}
            <div className="eval-process-review-box">
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>
                人工复核与改判（人工结论优先于 Agent 自动推断，不会篡改原始执行报告）
              </div>
              <Space wrap style={{ marginBottom: 8, width: '100%' }}>
                <Input
                  size="small"
                  addonBefore="审核人"
                  style={{ width: 200 }}
                  value={annOperator}
                  onChange={(e) => setAnnOperator(e.target.value)}
                />
                <Input
                  size="small"
                  placeholder="填写复核原因与依据…"
                  style={{ width: 340 }}
                  value={annReason}
                  onChange={(e) => setAnnReason(e.target.value)}
                />
              </Space>

              <Space wrap size={8}>
                {detail.target.kind === 'case' && (
                  <>
                    <Button
                      size="small"
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'exempt', true, '已批准不可自动化豁免')}
                    >
                      批准不可自动化豁免
                    </Button>
                    <Button
                      size="small"
                      danger
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'false_positive', true, '已标记该用例为误通过')}
                    >
                      标记用例误通过
                    </Button>
                  </>
                )}

                {detail.target.kind === 'delivery' && (
                  <>
                    <Button
                      size="small"
                      type="primary"
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'correct', true, '已确认交付脚本业务正确')}
                    >
                      确认业务正确
                    </Button>
                    <Button
                      size="small"
                      danger
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'correct', false, '已标记交付脚本存在业务错误')}
                    >
                      标记存在业务错误
                    </Button>
                  </>
                )}

                {detail.target.kind === 'alert' && (
                  <>
                    <Button
                      size="small"
                      type="primary"
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'verdict', 'TRUE', '已判定为真实缺陷告警')}
                    >
                      判定真实缺陷
                    </Button>
                    <Button
                      size="small"
                      danger
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'verdict', 'FALSE', '已判定为误报')}
                    >
                      判定为误报
                    </Button>
                    <Button
                      size="small"
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'verdict', 'PENDING', '已退回待确认')}
                    >
                      标为待确认
                    </Button>
                  </>
                )}

                {detail.target.kind === 'defect' && (
                  <>
                    <Button
                      size="small"
                      type="primary"
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'recallable', true, '已评估为可被自动化发现')}
                    >
                      可被自动化发现
                    </Button>
                    <Button
                      size="small"
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'recallable', false, '已评估为不适合自动化发现')}
                    >
                      不适合自动化
                    </Button>
                  </>
                )}

                {detail.target.kind === 'badcase' && (
                  <>
                    <Select
                      size="small"
                      style={{ width: 220 }}
                      value={selectedCause}
                      onChange={setSelectedCause}
                      options={CAUSE_OPTIONS}
                    />
                    <Button
                      size="small"
                      type="primary"
                      loading={annSubmitting}
                      onClick={() => submitReview(detail.target, 'cause', selectedCause, '已修改 Badcase 主因归因')}
                    >
                      确认/修改主因
                    </Button>
                  </>
                )}
              </Space>
            </div>

            {/* Process timeline with per-attempt false-positive & badcase quick actions */}
            <div className="eval-process-section-title">
              过程证据时间线（共 {detail.timeline.length} 项）
            </div>
            {detail.timeline.map((item) => (
              <div key={`${item.kind}:${item.object_id}:v${item.version}`} className="eval-process-timeline-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                  <Space size={6}>
                    <Tag color="blue" style={{ margin: 0 }}>
                      {FACT_KIND_LABELS[item.kind] || item.kind}
                    </Tag>
                    <strong>{item.title || item.object_id}</strong>
                    <code style={{ fontSize: 11, color: '#64748b' }}>v{item.version}</code>
                  </Space>
                  <span style={{ fontSize: 11.5, color: '#64748b' }}>
                    {formatBeijingTime(item.occurred_at)}
                  </span>
                </div>

                <div style={{ fontSize: 12, color: '#334155', lineHeight: 1.6 }}>
                  {item.kind === 'case' && (
                    <div>
                      范围：<strong>{item.data?.scope || 'IN_SCOPE'}</strong>
                      {item.data?.expected ? ` · 预期：${item.data.expected}` : ''}
                      {item.data?.script_ref ? ` · 脚本：${item.data.script_ref}` : ''}
                      {item.data?.reused ? ' · 复用历史脚本' : ''}
                    </div>
                  )}
                  {item.kind === 'problem' && (
                    <div>
                      第 {item.data?.round || 1} 轮依赖 · 校验状态：
                      <strong>{item.data?.validated ? '已校验通过' : '待补充/未通过'}</strong>
                      {item.data?.answer_ref ? ` · 答复引用：${item.data.answer_ref}` : ''}
                    </div>
                  )}
                  {item.kind === 'release' && (
                    <div>
                      放行 ID：<code>{item.data?.release_id || item.object_id}</code> · 确认状态：
                      <strong>{item.data?.confirmed ? '已放行下一轮' : '未确认'}</strong> · 输入版本：
                      {item.data?.input_version || '—'}
                    </div>
                  )}
                  {item.kind === 'attempt' && (
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
                      <span>
                        测试 <code>{item.data?.test_id || '—'}</code> · 结果{' '}
                        <Tag color={item.data?.result === 'PASSED' ? 'green' : 'red'}>{item.data?.result}</Tag>
                        {item.data?.healed && <Tag color="purple">含 AI 自愈</Tag>}
                        {item.data?.weakened && <Tag color="red">断言弱化</Tag>}
                        {item.data?.report_url && (
                          <a href={item.data.report_url} target="_blank" rel="noreferrer" style={{ marginLeft: 6 }}>
                            查看执行报告
                          </a>
                        )}
                      </span>
                      {item.data?.result === 'PASSED' && (
                        <Button
                          size="small"
                          danger
                          loading={annSubmitting}
                          onClick={() => submitReview(item, 'false_positive', true, '已标记该执行尝试为误通过')}
                        >
                          标记误通过
                        </Button>
                      )}
                    </div>
                  )}
                  {item.kind === 'badcase' && (
                    <div>
                      主因：<Tag color="volcano">{item.data?.cause}</Tag>
                      {BADCASE_CAUSE_LABELS[item.data?.cause] || ''}
                      {item.data?.symptom ? ` · 现象：${item.data.symptom}` : ''}
                      {item.data?.suggestion ? ` · 建议：${item.data.suggestion}` : ''}
                    </div>
                  )}
                  {item.kind === 'delivery' && (
                    <div>
                      分支：<code>{item.data?.branch || '—'}</code> · 合入：
                      {item.data?.merged ? '已合入' : '未合入'} · 交付确认：
                      {item.data?.delivery_confirmed ? '已确认' : '未确认'}
                      {item.data?.mr_url && (
                        <a href={item.data.mr_url} target="_blank" rel="noreferrer" style={{ marginLeft: 8 }}>
                          查看 MR
                        </a>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ))}

            {/* Immutable Annotation History */}
            <div className="eval-process-section-title">
              人工审核历史（不可覆盖，共 {detail.annotations.length} 条）
            </div>
            {detail.annotations.length === 0 ? (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                暂无人工复核记录
              </Typography.Text>
            ) : (
              <Table
                rowKey="id"
                size="small"
                pagination={false}
                dataSource={detail.annotations}
                columns={[
                  {
                    title: '对象 / 字段',
                    render: (_: any, r) => (
                      <span>
                        {FACT_KIND_LABELS[r.kind] || r.kind} · <code>{r.field}</code> (rev.{r.revision})
                      </span>
                    ),
                  },
                  {
                    title: '变更',
                    render: (_: any, r) => (
                      <span>
                        {String(r.previous ?? '无')} → <strong>{String(r.value)}</strong>
                      </span>
                    ),
                  },
                  {
                    title: '审核人',
                    render: (_: any, r) => (
                      <span>
                        {r.operator}{' '}
                        {r.operator_source === 'SELF_REPORTED' && (
                          <Tag style={{ fontSize: 10 }}>自报</Tag>
                        )}
                      </span>
                    ),
                  },
                  { title: '原因', dataIndex: 'reason', ellipsis: true },
                  {
                    title: '时间',
                    dataIndex: 'created_at',
                    width: 155,
                    render: (v: string) => formatBeijingTime(v),
                  },
                ]}
              />
            )}
          </div>
        )}
      </Drawer>
    </div>
  )
}
