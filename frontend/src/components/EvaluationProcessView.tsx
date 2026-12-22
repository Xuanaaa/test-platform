import React, { useCallback, useEffect, useState } from 'react'
import {
  Button,
  Descriptions,
  Drawer,
  Input,
  Select,
  Space,
  Spin,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd'
import { ArrowLeftOutlined, SyncOutlined } from '@ant-design/icons'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  evaluationApi,
  type FlattenedWorkitem,
  type WorkitemDetailResponse,
  type WorkitemListResponse,
} from '../api/evaluation'
import { BADCASE_CAUSE_LABELS, formatBeijingTime, formatOptionalMs } from './evaluationView'
import './EvaluationProcessView.css'

const DASH_LABEL_MAP: Record<string, string> = {
  perf: '性能',
  cost: '成本',
  usage: '用量',
  gen: '用例生成',
  exec: '自动化执行',
  biz: '业务结果',
}

const TASK_TYPE_COLOR: Record<string, string> = {
  case_gen: 'purple',
  case_exec: 'blue',
  manual_gen: 'green',
}

const STATUS_TAG_COLOR = (status: string) =>
  status === 'failed'
    ? 'red'
    : status === 'waiting' || status === 'warning'
      ? 'orange'
      : 'green'

const WF_COLORS = ['#722ed1', '#1677ff', '#ff4d4f', '#13c2c2', '#faad14']

const fmtTokens = (n: number) => {
  if (!n) return '0'
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`
  return String(n)
}

interface Props {
  projectId?: string
  timeRange?: '24h' | '7d' | '30d' | '90d'
}

export const EvaluationProcessView: React.FC<Props> = ({ projectId, timeRange = '7d' }) => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const fromDash = searchParams.get('from_dash') || ''
  const drillTitle = searchParams.get('drill_title') || ''
  const snapshotId = searchParams.get('snapshot_id') || undefined
  const openWorkitemParam = searchParams.get('open_workitem') || ''

  const [taskType, setTaskType] = useState<string>(searchParams.get('task_type') || 'all')
  const [statusFilter, setStatusFilter] = useState<string>(searchParams.get('status') || 'all')
  const [causeFilter, setCauseFilter] = useState<string>(searchParams.get('cause') || 'all')
  const [agentFilter, setAgentFilter] = useState<string>(searchParams.get('agent') || 'all')
  const [modelFilter, setModelFilter] = useState<string>(searchParams.get('model') || 'all')
  const [stageFilter, setStageFilter] = useState<string>(searchParams.get('stage') || 'all')
  const [productFilter, setProductFilter] = useState<string>(searchParams.get('product_id') || 'all')
  const [keyword, setKeyword] = useState<string>('')

  const [listData, setListData] = useState<WorkitemListResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [syncing, setSyncing] = useState(false)

  // Slide-over Workitem Detail Drawer
  const [activeWorkitemId, setActiveWorkitemId] = useState<string | null>(openWorkitemParam || null)
  const [detail, setDetail] = useState<WorkitemDetailResponse | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [reviewSubmitting, setReviewSubmitting] = useState(false)
  const [overrideCause, setOverrideCause] = useState<string>('DATA')
  const [reviewReason, setReviewReason] = useState<string>('')

  // Sync URL drill params when navigating from dashboard
  useEffect(() => {
    setTaskType(searchParams.get('task_type') || 'all')
    setStatusFilter(searchParams.get('status') || 'all')
    setCauseFilter(searchParams.get('cause') || 'all')
    setAgentFilter(searchParams.get('agent') || 'all')
    setModelFilter(searchParams.get('model') || 'all')
    setStageFilter(searchParams.get('stage') || 'all')
    setProductFilter(searchParams.get('product_id') || 'all')
    if (searchParams.get('open_workitem')) {
      setActiveWorkitemId(searchParams.get('open_workitem'))
    }
  }, [searchParams])

  const loadWorkitems = useCallback(async () => {
    if (!projectId) return
    setLoading(true)
    try {
      const res = await evaluationApi.listWorkitems({
        project_id: projectId,
        snapshot_id: snapshotId,
        window: timeRange,
        task_type: taskType !== 'all' ? taskType : undefined,
        status: statusFilter !== 'all' ? statusFilter : undefined,
        cause: causeFilter !== 'all' ? causeFilter : undefined,
        agent: agentFilter !== 'all' ? agentFilter : undefined,
        model: modelFilter !== 'all' ? modelFilter : undefined,
        stage: stageFilter !== 'all' ? stageFilter : undefined,
        product_id: productFilter !== 'all' ? productFilter : undefined,
        keyword: keyword.trim() || undefined,
      })
      setListData(res)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '加载 AgentOps 工单列表失败')
    } finally {
      setLoading(false)
    }
  }, [
    projectId,
    snapshotId,
    timeRange,
    taskType,
    statusFilter,
    causeFilter,
    agentFilter,
    modelFilter,
    stageFilter,
    productFilter,
    keyword,
  ])

  useEffect(() => {
    loadWorkitems()
  }, [loadWorkitems])

  const loadDetail = useCallback(
    async (wid: string) => {
      if (!projectId) return
      setDetailLoading(true)
      try {
        const res = await evaluationApi.getWorkitemDetail(wid, {
          project_id: projectId,
          snapshot_id: snapshotId,
        })
        setDetail(res)
        if (res.workitem.cause && res.workitem.cause !== 'NONE') {
          setOverrideCause(res.workitem.cause)
        }
      } catch (err: any) {
        message.error(err?.response?.data?.detail || '加载工单详情失败')
      } finally {
        setDetailLoading(false)
      }
    },
    [projectId, snapshotId],
  )

  useEffect(() => {
    if (activeWorkitemId) {
      loadDetail(activeWorkitemId)
    } else {
      setDetail(null)
    }
  }, [activeWorkitemId, loadDetail])

  const clearAllFilters = () => {
    setTaskType('all')
    setStatusFilter('all')
    setCauseFilter('all')
    setAgentFilter('all')
    setModelFilter('all')
    setStageFilter('all')
    setProductFilter('all')
    setKeyword('')
    setSearchParams(new URLSearchParams({ view: 'evaluation' }), { replace: true })
  }

  const handleSyncAgentOps = async () => {
    if (!projectId) return
    setSyncing(true)
    try {
      await evaluationApi.createJob(projectId, { mode: 'scan' })
      message.success('已触发 AutoWonder / AgentOps 只读增量同步并交由评估器计算指标')
      loadWorkitems()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '同步失败')
    } finally {
      setSyncing(false)
    }
  }

  /* Unified Platform Review / Tagging -> Writes to Quality Table & Triggers Automatic Re-evaluation */
  const submitPlatformReview = async (payload: {
    eval_state: string
    cause?: string
    misjudged?: boolean
  }) => {
    if (!projectId || !detail) return
    setReviewSubmitting(true)
    try {
      await evaluationApi.ingestSignals(projectId, {
        eval_mode: 'code',
        auto_evaluate: true,
        signals: [
          {
            signal_type: 'platform_review',
            source: 'platform_ui',
            workitem_id: detail.workitem.workitem_id,
            target_kind: 'workitem',
            target_id: detail.workitem.workitem_id,
            operator: 'qa-reviewer',
            reason: reviewReason.trim() || `平台人工复核：${payload.eval_state}`,
            payload,
          },
        ],
      })
      message.success(`已写入质量表并完成重算：${payload.eval_state}`)
      setReviewReason('')
      // Clear snapshot pin so refreshed list & drawer read the newly published snapshot!
      if (snapshotId) {
        const next = new URLSearchParams(searchParams)
        next.delete('snapshot_id')
        setSearchParams(next, { replace: true })
      }
      await loadWorkitems()
      await loadDetail(detail.workitem.workitem_id)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '提交复核打标失败')
    } finally {
      setReviewSubmitting(false)
    }
  }

  const counts = listData?.counts || { all: 0, case_gen: 0, case_exec: 0, manual_gen: 0 }
  const extraChips: Array<{ key: string; label: string; clear: () => void }> = []
  if (modelFilter !== 'all') {
    extraChips.push({ key: 'model', label: `模型: ${modelFilter}`, clear: () => setModelFilter('all') })
  }
  if (stageFilter !== 'all') {
    extraChips.push({ key: 'stage', label: `环节: ${stageFilter}`, clear: () => setStageFilter('all') })
  }
  if (productFilter !== 'all') {
    extraChips.push({
      key: 'product',
      label: `产品线: ${productFilter}`,
      clear: () => setProductFilter('all'),
    })
  }

  return (
    <div className="proc-wrap">
      {/* Drill-down return banner */}
      {(fromDash || drillTitle) && (
        <div className="proc-drill-banner">
          <Space size={10} wrap>
            <Button
              size="small"
              icon={<ArrowLeftOutlined />}
              onClick={() => navigate(`/dashboard?view=evaluation&dash=${fromDash || 'perf'}`)}
            >
              返回{DASH_LABEL_MAP[fromDash] || '评估'}看板
            </Button>
            <span>
              来自图表下钻：<strong>{drillTitle || '指标明细'}</strong>
            </span>
            <Tag color="blue" style={{ margin: 0 }}>
              匹配 {listData?.total ?? 0} 条工单
            </Tag>
          </Space>
          <Button type="link" size="small" onClick={clearAllFilters}>
            清除下钻条件
          </Button>
        </div>
      )}

      <div className="proc-card">
        {/* Clean AntD Standard Tabs for Flattened AgentOps Workitems */}
        <Tabs
          activeKey={taskType}
          onChange={setTaskType}
          style={{ marginBottom: 12 }}
          items={[
            {
              key: 'all',
              label: (
                <span>
                  全部工单<span className="proc-tab-badge">{counts.all}</span>
                </span>
              ),
            },
            {
              key: 'case_gen',
              label: (
                <span>
                  用例生成任务<span className="proc-tab-badge">{counts.case_gen}</span>
                </span>
              ),
            },
            {
              key: 'case_exec',
              label: (
                <span>
                  用例执行任务<span className="proc-tab-badge">{counts.case_exec}</span>
                </span>
              ),
            },
            {
              key: 'manual_gen',
              label: (
                <span>
                  手工用例生成任务<span className="proc-tab-badge">{counts.manual_gen}</span>
                </span>
              ),
            },
          ]}
        />

        {/* Spacious Single-Row Standard 32px Filter Bar */}
        <div className="proc-filter-row">
          <div className="proc-filter-left">
            <Input.Search
              allowClear
              placeholder="搜索工单号 / 需求标题 / 产品..."
              style={{ width: 250 }}
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
            />
            <Select
              style={{ width: 155 }}
              value={statusFilter}
              onChange={setStatusFilter}
              options={[
                { value: 'all', label: '工单状态：全部' },
                { value: 'delivered', label: '已交付' },
                { value: 'waiting', label: '待补充' },
                { value: 'warning', label: '执行告警' },
                { value: 'failed', label: '异常 / 拦截' },
              ]}
            />
            <Select
              style={{ width: 175 }}
              value={causeFilter}
              onChange={setCauseFilter}
              options={[
                { value: 'all', label: '评估归因：全部' },
                { value: 'DATA', label: 'DATA · 测试数据' },
                { value: 'ENV', label: 'ENV · 环境配置' },
                { value: 'SCRIPT', label: 'SCRIPT · 脚本/自愈' },
                { value: 'KNOWLEDGE', label: 'KNOWLEDGE · 知识缺' },
                { value: 'PRODUCT', label: 'PRODUCT · 产品缺陷' },
              ]}
            />
            <Select
              style={{ width: 180 }}
              value={agentFilter}
              onChange={setAgentFilter}
              options={[
                { value: 'all', label: '执行 Agent：全部' },
                { value: 'ui-exec-agent', label: 'UI 执行与视觉' },
                { value: 'autocase-agent', label: 'AutoCase 生成' },
                { value: 'failure-diag-agent', label: '失败排查' },
                { value: 'manual-case-gen-agent', label: '手工用例生成' },
              ]}
            />
          </div>

          <div className="proc-filter-right">
            <Button type="link" onClick={clearAllFilters}>
              重置筛选
            </Button>
            <Button
              type="primary"
              icon={<SyncOutlined spin={syncing} />}
              loading={syncing}
              onClick={handleSyncAgentOps}
            >
              同步 AgentOps 工单
            </Button>
          </div>
        </div>

        {/* Extra Drill Chips */}
        {extraChips.length > 0 && (
          <Space size={8} wrap style={{ marginBottom: 12 }}>
            <Typography.Text type="secondary" style={{ fontSize: 12.5 }}>
              下钻附加条件：
            </Typography.Text>
            {extraChips.map((c) => (
              <Tag key={c.key} color="blue" closable onClose={c.clear}>
                {c.label}
              </Tag>
            ))}
          </Space>
        )}

        {/* Flattened AgentOps Workitems Table (NO raw Feishu defects!) */}
        <Table<FlattenedWorkitem>
          rowKey="workitem_id"
          loading={loading}
          dataSource={listData?.items || []}
          pagination={{
            pageSize: 15,
            showTotal: (t) => `共 ${t} 条 AgentOps 工单`,
          }}
          onRow={(record) => ({
            style: { cursor: 'pointer' },
            onClick: () => setActiveWorkitemId(record.workitem_id),
          })}
          columns={[
            {
              title: 'AgentOps 工单号',
              dataIndex: 'workitem_id',
              width: 190,
              render: (v, r) => (
                <div>
                  <div className="proc-mono" style={{ color: '#1677ff', fontWeight: 600 }}>
                    {v}
                  </div>
                  <div style={{ fontSize: 12, color: '#64748b' }}>{r.project_name}</div>
                </div>
              ),
            },
            {
              title: '任务类型',
              dataIndex: 'task_type_label',
              width: 135,
              render: (v, r) => (
                <Tag color={TASK_TYPE_COLOR[r.task_type] || 'default'} style={{ margin: 0 }}>
                  {v}
                </Tag>
              ),
            },
            {
              title: '工单标题 / 关联需求',
              dataIndex: 'title',
              ellipsis: true,
              render: (v) => <span style={{ fontWeight: 500 }}>{v}</span>,
            },
            {
              title: '状态',
              dataIndex: 'status_label',
              width: 100,
              render: (v, r) => (
                <Tag color={STATUS_TAG_COLOR(r.status)} style={{ margin: 0 }}>
                  {v}
                </Tag>
              ),
            },
            {
              title: '评估器指标结论',
              dataIndex: 'eval_summary',
              width: 240,
              render: (v) => <span style={{ fontWeight: 500 }}>{v}</span>,
            },
            {
              title: '耗时 / 成本',
              width: 145,
              align: 'right',
              render: (_, r) => (
                <span className="proc-mono">
                  {formatOptionalMs(r.duration_ms)} · ¥{r.cost.toFixed(2)}
                </span>
              ),
            },
            {
              title: '评估状态',
              dataIndex: 'eval_state',
              width: 115,
              render: (v) => (
                <Tag
                  color={v === '待复核' || v === '已标误判待重算' ? 'orange' : 'green'}
                  style={{ margin: 0 }}
                >
                  {v}
                </Tag>
              ),
            },
          ]}
        />

        <div style={{ marginTop: 10, fontSize: 12, color: '#64748b' }}>
          数据源：AutoWonder / AgentOps 只读拉取铺平工单（不拉取飞书缺陷明细） · 点击任意行在右侧抽屉查看评估器详情、对话变更与人工复核
        </div>
      </div>

      {/* Slide-Over AntD Workitem Detail Drawer */}
      <Drawer
        open={Boolean(activeWorkitemId)}
        onClose={() => setActiveWorkitemId(null)}
        width={580}
        title={
          detail ? (
            <div>
              <Space size={6} wrap style={{ marginBottom: 4 }}>
                <Tag color="blue" className="proc-mono" style={{ margin: 0 }}>
                  {detail.workitem.workitem_id}
                </Tag>
                <Tag color={TASK_TYPE_COLOR[detail.workitem.task_type]} style={{ margin: 0 }}>
                  {detail.workitem.task_type_label}
                </Tag>
                <Tag color={STATUS_TAG_COLOR(detail.workitem.status)} style={{ margin: 0 }}>
                  {detail.workitem.status_label}
                </Tag>
              </Space>
              <div style={{ fontSize: 14.5, fontWeight: 600 }}>{detail.workitem.title}</div>
            </div>
          ) : (
            `工单详情 · ${activeWorkitemId || ''}`
          )
        }
      >
        <Spin spinning={detailLoading}>
          {detail && (
            <>
              <div className="proc-drawer-section">
                <Descriptions size="small" column={2} bordered>
                  <Descriptions.Item label="所属产品空间">{detail.workitem.project_name}</Descriptions.Item>
                  <Descriptions.Item label="执行 Agent">{detail.workitem.agent_name}</Descriptions.Item>
                  <Descriptions.Item label="主用模型 / Token">
                    <span className="proc-mono">
                      {detail.workitem.model} · {fmtTokens(detail.workitem.tokens)}
                    </span>
                  </Descriptions.Item>
                  <Descriptions.Item label="派发轮次 / 费用">
                    <span className="proc-mono">
                      {detail.workitem.dispatches} 次派发 · ¥{detail.workitem.cost.toFixed(2)}
                    </span>
                  </Descriptions.Item>
                  <Descriptions.Item label="评估归因" span={2}>
                    <Tag color={detail.workitem.cause === 'NONE' ? 'green' : 'orange'}>
                      {detail.workitem.cause_label}
                    </Tag>
                  </Descriptions.Item>
                </Descriptions>
              </div>

              {/* Evaluator Output Summary */}
              <div className="proc-drawer-section">
                <div className="proc-drawer-title">评估器评估结论（输入给各指标看板）</div>
                <div className="proc-eval-grid">
                  {detail.workitem.eval_cards.map((c) => (
                    <div key={c.k} className="proc-eval-pill">
                      <div className="proc-eval-k">{c.k}</div>
                      <div className="proc-eval-v">{c.v}</div>
                    </div>
                  ))}
                </div>
                {detail.workitem.feishu_created_tags.length > 0 && (
                  <Space size={6} wrap style={{ marginTop: 8 }}>
                    {detail.workitem.feishu_created_tags.map((t) => (
                      <Tag key={t} color="blue" style={{ margin: 0 }}>
                        飞书关联：{t}
                      </Tag>
                    ))}
                  </Space>
                )}
              </div>

              {/* Automated User Dialogue Change Extraction */}
              {detail.dialogue_changes.length > 0 && (
                <div className="proc-drawer-section">
                  <div className="proc-drawer-title">工单对话自动提取（用户修改用例与数据变更）</div>
                  {detail.dialogue_changes.map((dc) => (
                    <div key={dc.id} className="proc-tl-item">
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: '#64748b', marginBottom: 4 }}>
                        <strong>回复人：{dc.operator}</strong>
                        <span className="proc-mono">{formatBeijingTime(dc.occurred_at)}</span>
                      </div>
                      <div style={{ marginBottom: 6 }}>{dc.summary}</div>
                      {dc.modified_cases.length > 0 && (
                        <Space size={6} wrap>
                          {dc.modified_cases.map((mc, idx) => (
                            <Tag key={idx} color="purple" style={{ margin: 0 }}>
                              {mc.case_id}
                              {Array.isArray(mc.data_changes) && mc.data_changes.length > 0
                                ? `：${mc.data_changes.join('; ')}`
                                : ''}
                            </Tag>
                          ))}
                        </Space>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* Execution Stage Waterfall */}
              {detail.spans.length > 0 && (
                <div className="proc-drawer-section">
                  <div className="proc-drawer-title">
                    工单执行环节耗时瀑布（总计 {formatOptionalMs(detail.workitem.duration_ms)}）
                  </div>
                  {detail.spans.map((sp, idx) => {
                    const tot = Math.max(
                      detail.workitem.duration_ms || 1,
                      ...detail.spans.map((x) => x.start_ms + x.duration_ms),
                    )
                    const leftPct = (sp.start_ms / tot) * 100
                    const widthPct = Math.max(4, (sp.duration_ms / tot) * 100)
                    return (
                      <div key={`${sp.stage_key}-${idx}`} className="proc-wf-row">
                        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {sp.stage_label}
                        </span>
                        <div className="proc-wf-track">
                          <div
                            className="proc-wf-bar"
                            style={{
                              left: `${leftPct}%`,
                              width: `${widthPct}%`,
                              background: WF_COLORS[idx % WF_COLORS.length],
                            }}
                          />
                        </div>
                        <span className="proc-mono" style={{ textAlign: 'right' }}>
                          {formatOptionalMs(sp.duration_ms)}
                        </span>
                      </div>
                    )
                  })}
                </div>
              )}

              {/* AgentOps Activity Timeline */}
              <div className="proc-drawer-section">
                <div className="proc-drawer-title">AgentOps 派发与过程活动轨迹</div>
                {detail.activities.map((act, idx) => (
                  <div key={idx} className="proc-tl-item">
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        fontSize: 11.5,
                        color: '#64748b',
                        marginBottom: 3,
                      }}
                    >
                      <strong>{act.source}</strong>
                      <span className="proc-mono">{formatBeijingTime(act.occurred_at)}</span>
                    </div>
                    <div>{act.text}</div>
                  </div>
                ))}
              </div>

              {/* Unified Platform Review & Tagging Box -> POST /api/v1/evaluations/signals/ingest */}
              <div className="proc-review-box">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong style={{ fontSize: 13 }}>
                    人工复核评估结论（写入质量表并自动重算）
                  </strong>
                  <Tag
                    color={
                      detail.workitem.eval_state === '待复核' ||
                      detail.workitem.eval_state === '已标误判待重算'
                        ? 'orange'
                        : 'green'
                    }
                    style={{ margin: 0 }}
                  >
                    {detail.workitem.eval_state}
                  </Tag>
                </div>

                <Input
                  size="small"
                  placeholder="可选：填写复核说明或归因修改原因..."
                  value={reviewReason}
                  onChange={(e) => setReviewReason(e.target.value)}
                />

                <Space wrap size={8}>
                  <Button
                    type="primary"
                    size="small"
                    loading={reviewSubmitting}
                    onClick={() => submitPlatformReview({ eval_state: '已人工确认' })}
                  >
                    确认评估结果准确
                  </Button>
                  <Select
                    size="small"
                    style={{ width: 155 }}
                    value={overrideCause}
                    onChange={setOverrideCause}
                    options={Object.entries(BADCASE_CAUSE_LABELS).map(([k, v]) => ({
                      value: k,
                      label: `${k} · ${v}`,
                    }))}
                  />
                  <Button
                    size="small"
                    loading={reviewSubmitting}
                    onClick={() =>
                      submitPlatformReview({ eval_state: '已修正归因', cause: overrideCause })
                    }
                  >
                    修正主因分类
                  </Button>
                  <Button
                    size="small"
                    danger
                    loading={reviewSubmitting}
                    onClick={() =>
                      submitPlatformReview({ eval_state: '已标误判待重算', misjudged: true })
                    }
                  >
                    标记误判并重算
                  </Button>
                </Space>
              </div>
            </>
          )}
        </Spin>
      </Drawer>
    </div>
  )
}
