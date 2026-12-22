import React, { useEffect, useState } from 'react'
import {
  Button,
  Card,
  Descriptions,
  Drawer,
  Input,
  message,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { EvaluationProcessView } from '../components/EvaluationProcessView'
import { shouldUseLegacyProcessView } from '../components/evaluationView'

interface Props {
  projectId?: string
  projectKey?: string
}

const STAGE_LABEL: Record<string, string> = {
  UI_GEN: '用例生成与采纳',
  UI_ALERT: '执行失败告警',
  DEFECT_RECALL: '过程问题召回',
}

const ADOPTION_META: Record<string, { label: string; color: string }> = {
  FIRST_PASS: { label: '一次直接采纳', color: 'green' },
  SECOND_PASS: { label: '二次修改采纳', color: 'blue' },
  NEEDS_REVISION: { label: '已提修改待重审', color: 'orange' },
  REJECTED: { label: '未采纳/驳回', color: 'red' },
}

const VERDICT_META: Record<string, { label: string; color: string }> = {
  VALID_ISSUE: { label: '真实有效问题', color: 'green' },
  FALSE_ALARM: { label: '误报 / 假告警', color: 'red' },
  PENDING: { label: '待人工确认', color: 'orange' },
}

export const ProcessRecordsPage: React.FC<Props> = ({ projectId }) => {
  const [searchParams, setSearchParams] = useSearchParams()
  const activeView = shouldUseLegacyProcessView(searchParams) ? 'legacy' : 'evaluation'
  const [items, setItems] = useState<any[]>([])
  const [facets, setFacets] = useState<any>({ domains: [], dates: [] })
  const [loading, setLoading] = useState(false)
  const [detailRow, setDetailRow] = useState<any | null>(null)

  const switchView = (val: string | number) => {
    const next = new URLSearchParams()
    next.set('view', String(val))
    setSearchParams(next)
  }

  const filters = {
    stage: searchParams.get('stage') || undefined,
    domain_module: searchParams.get('domain_module') || undefined,
    adoption_stage: searchParams.get('adoption_stage') || undefined,
    accurate: searchParams.get('accurate') || undefined,
    alert_verdict: searchParams.get('alert_verdict') || undefined,
    found_by: searchParams.get('found_by') || undefined,
    occurred_date: searchParams.get('occurred_date') || undefined,
    keyword: searchParams.get('keyword') || undefined,
  }

  const updateFilter = (key: string, val?: string) => {
    const next = new URLSearchParams(searchParams)
    if (val) next.set(key, val)
    else next.delete(key)
    setSearchParams(next)
  }

  const clearAll = () => setSearchParams(new URLSearchParams())

  const load = async () => {
    setLoading(true)
    try {
      const res = await api.listProcessRecords({ project_id: projectId, ...filters })
      setItems(res.items || [])
      setFacets(res.facets || {})
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (activeView !== 'legacy') return
    load()
  }, [projectId, searchParams.toString(), activeView])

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
              { label: '原有记录', value: 'legacy' },
            ]}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12.5 }}>
            支持指标分子/分母下钻、对象证据时间线、人工复核改判及托管评测任务管理
          </Typography.Text>
        </div>
        <EvaluationProcessView projectId={projectId} />
      </div>
    )
  }

  const activeEntries = Object.entries(filters).filter(([, v]) => Boolean(v))

  const quickLabel = async (
    id: string,
    payload: { adoption_stage?: string; alert_verdict?: string },
    msg: string,
  ) => {
    await api.updateProcessRecordLabel(id, payload)
    message.success(msg)
    load()
  }

  return (
    <div>
      <div style={{ marginBottom: 14 }}>
        <Segmented
          value={activeView}
          onChange={switchView}
          options={[
            { label: '自动化效果评测', value: 'evaluation' },
            { label: '原有记录', value: 'legacy' },
          ]}
        />
      </div>
      <Card
        title={`UI 自动化过程明细（共 ${items.length} 条）`}
      extra={
        <Button icon={<ReloadOutlined />} onClick={load}>
          刷新
        </Button>
      }
    >
      {/* Stage Switcher + Filters */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, marginBottom: 12, alignItems: 'center' }}>
        <Segmented
          value={filters.stage || 'ALL'}
          onChange={(v) => updateFilter('stage', v === 'ALL' ? undefined : String(v))}
          options={[
            { label: '全部明细', value: 'ALL' },
            { label: '用例生成与采纳', value: 'UI_GEN' },
            { label: '执行失败告警', value: 'UI_ALERT' },
            { label: '过程问题召回', value: 'DEFECT_RECALL' },
          ]}
        />
        <Input.Search
          allowClear
          placeholder="搜索用例/问题描述…"
          style={{ width: 220 }}
          defaultValue={filters.keyword}
          onSearch={(v) => updateFilter('keyword', v || undefined)}
        />
        <Select
          allowClear
          placeholder="业务域"
          style={{ width: 130 }}
          value={filters.domain_module}
          onChange={(v) => updateFilter('domain_module', v)}
          options={(facets.domains || []).map((d: string) => ({ value: d, label: d }))}
        />
        <Select
          allowClear
          placeholder="采纳状态"
          style={{ width: 140 }}
          value={filters.adoption_stage}
          onChange={(v) => updateFilter('adoption_stage', v)}
          options={[
            { value: 'FIRST_PASS', label: '一次直接采纳' },
            { value: 'SECOND_PASS', label: '二次修改采纳' },
            { value: 'NEEDS_REVISION', label: '待修改重审' },
            { value: 'REJECTED', label: '驳回' },
          ]}
        />
        <Select
          allowClear
          placeholder="告警真伪"
          style={{ width: 135 }}
          value={filters.alert_verdict}
          onChange={(v) => updateFilter('alert_verdict', v)}
          options={[
            { value: 'VALID_ISSUE', label: '真实有效问题' },
            { value: 'FALSE_ALARM', label: '误报/假告警' },
            { value: 'PENDING', label: '待确认' },
          ]}
        />
      </div>

      {/* Active Drill-down Filter Bar */}
      {activeEntries.length > 0 && (
        <div
          style={{
            marginBottom: 14,
            padding: '8px 12px',
            borderRadius: 8,
            background: '#f0f7ff',
            border: '1px solid #bae0ff',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            flexWrap: 'wrap',
          }}
        >
          <span style={{ fontSize: 12, color: '#0958d9', fontWeight: 600 }}>已带入筛选：</span>
          {activeEntries.map(([k, v]) => (
            <Tag key={k} closable color="blue" onClose={() => updateFilter(k, undefined)}>
              {k === 'stage'
                ? `阶段: ${STAGE_LABEL[v!] || v}`
                : k === 'adoption_stage'
                  ? `采纳: ${ADOPTION_META[v!]?.label || v}`
                  : k === 'alert_verdict'
                    ? `告警: ${VERDICT_META[v!]?.label || v}`
                    : `${k}: ${v}`}
            </Tag>
          ))}
          <Button type="link" size="small" onClick={clearAll}>
            清空筛选
          </Button>
        </div>
      )}

      <Table
        rowKey="id"
        size="small"
        loading={loading}
        dataSource={items}
        pagination={{ pageSize: 15, showTotal: (t) => `共 ${t} 条` }}
        columns={[
          {
            title: '类型',
            dataIndex: 'stage',
            width: 125,
            render: (v: string) => (
              <Tag color={v === 'UI_GEN' ? 'blue' : v === 'UI_ALERT' ? 'purple' : 'volcano'}>
                {STAGE_LABEL[v] || v}
              </Tag>
            ),
          },
          { title: '业务域', dataIndex: 'domain_module', width: 100, render: (v) => <strong>{v}</strong> },
          { title: '记录摘要', dataIndex: 'summary', ellipsis: true },
          {
            title: '核心质量标签',
            width: 240,
            render: (_, r) => {
              const d = r.extra_dims || {}
              if (r.stage === 'UI_GEN') {
                const am = ADOPTION_META[d.adoption_stage] || { label: '待 Review', color: 'default' }
                return (
                  <Space size={4} wrap>
                    <Tag color={am.color}>{am.label}</Tag>
                    <Tag color={d.gen_accurate ? 'cyan' : 'red'}>
                      {d.gen_accurate ? '生成准确' : '首次不准确'}
                    </Tag>
                  </Space>
                )
              }
              if (r.stage === 'UI_ALERT') {
                const vm = VERDICT_META[d.alert_verdict] || VERDICT_META.PENDING
                return (
                  <Space size={4} wrap>
                    <Tag color={vm.color}>{vm.label}</Tag>
                    {d.alert_reason && <Tag>{d.alert_reason}</Tag>}
                  </Space>
                )
              }
              return (
                <Space size={4} wrap>
                  <Tag color={d.found_by === 'AUTO' ? 'blue' : 'orange'}>
                    {d.found_by === 'AUTO' ? '自动化发现' : '非自动化发现'}
                  </Tag>
                  {d.found_by !== 'AUTO' && (
                    <Tag color={d.could_auto_catch ? 'red' : 'default'}>
                      {d.could_auto_catch ? '本可自动化拦截' : '不适合自动化'}
                    </Tag>
                  )}
                </Space>
              )
            },
          },
          {
            title: '日期',
            dataIndex: 'occurred_date',
            width: 105,
          },
          {
            title: '快捷标注 / 详情',
            width: 200,
            render: (_, r) => (
              <Space size={8}>
                {r.stage === 'UI_GEN' && (r.extra_dims?.adoption_stage === 'NEEDS_REVISION' || !r.extra_dims?.adoption_stage) && (
                  <a
                    onClick={() =>
                      quickLabel(
                        r.id,
                        {
                          adoption_stage:
                            Number(r.extra_dims?.revision_count || 0) > 0
                              ? 'SECOND_PASS'
                              : 'FIRST_PASS',
                        },
                        '已标记采纳，大盘指标实时更新',
                      )
                    }
                  >
                    通过采纳
                  </a>
                )}
                {r.stage === 'UI_ALERT' && (
                  <>
                    <a
                      style={{ color: '#15803d' }}
                      onClick={() =>
                        quickLabel(r.id, { alert_verdict: 'VALID_ISSUE' }, '已确认为真实有效问题')
                      }
                    >
                      真实问题
                    </a>
                    <a
                      style={{ color: '#cf1322' }}
                      onClick={() =>
                        quickLabel(r.id, { alert_verdict: 'FALSE_ALARM' }, '已标为误报/假告警')
                      }
                    >
                      误报
                    </a>
                  </>
                )}
                <a onClick={() => setDetailRow(r)}>详情</a>
              </Space>
            ),
          },
        ]}
      />

      <Drawer
        open={Boolean(detailRow)}
        onClose={() => setDetailRow(null)}
        size="large"
        title={`过程明细详情 · ${detailRow?.record_uid || ''}`}
      >
        {detailRow && (
          <div>
            <Descriptions bordered size="small" column={2} style={{ marginBottom: 16 }}>
              <Descriptions.Item label="类型">{STAGE_LABEL[detailRow.stage] || detailRow.stage}</Descriptions.Item>
              <Descriptions.Item label="业务域">{detailRow.domain_module}</Descriptions.Item>
              <Descriptions.Item label="来源系统">{detailRow.source_system}</Descriptions.Item>
              <Descriptions.Item label="日期">{detailRow.occurred_date}</Descriptions.Item>
              <Descriptions.Item label="摘要" span={2}>
                {detailRow.summary}
              </Descriptions.Item>
            </Descriptions>
            <Typography.Text strong>结构化字段与原始上报载荷</Typography.Text>
            <pre
              style={{
                marginTop: 8,
                background: '#0f172a',
                color: '#e2e8f0',
                padding: 14,
                borderRadius: 8,
                fontSize: 12,
                overflowX: 'auto',
              }}
            >
              {JSON.stringify(
                {
                  extra_dims: detailRow.extra_dims,
                  extra_metrics: detailRow.extra_metrics,
                  raw_payload: detailRow.raw_payload,
                },
                null,
                2,
              )}
            </pre>
          </div>
        )}
      </Drawer>
    </Card>
    </div>
  )
}
