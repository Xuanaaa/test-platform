import React, { useEffect, useState } from 'react'
import { Button, Card, Form, Input, message, Modal, Select, Space, Switch, Table, Tabs, Tag } from 'antd'
import { api } from '../api/client'
import type { MetricDefinition, TelemetryEvent } from '../types'

interface Props {
  projectId?: string
  projectKey?: string
}

export const TelemetryPage: React.FC<Props> = ({ projectId, projectKey }) => {
  const [defs, setDefs] = useState<MetricDefinition[]>([])
  const [events, setEvents] = useState<TelemetryEvent[]>([])
  const [modalOpen, setModalOpen] = useState(false)
  const [sending, setSending] = useState(false)
  const [form] = Form.useForm()

  const loadAll = async () => {
    const [d, e] = await Promise.all([
      api.listMetricDefinitions(),
      api.listTelemetryEvents({ project_id: projectId, limit: 100 }),
    ])
    setDefs(d)
    setEvents(e)
  }

  useEffect(() => {
    loadAll()
  }, [projectId])

  const sendMockEvent = async () => {
    setSending(true)
    try {
      const res = await api.ingestTelemetryEvent({
        event_id: `evt_demo_${Date.now()}`,
        project_key: projectKey || 'mall-trade',
        version_name: 'v2.4.0',
        event_name: 'agent.artifact_delivered',
        source: 'AGENT',
        producer_name: 'external-agent-platform',
        trace_id: `trace_${Date.now()}`,
        dimensions: { module: '促销中心', model: 'gemini-2.5-pro' },
        metrics: { cases: 6, tokens: 9600, duration_ms: 12400 },
      })
      message.success(`上报成功：新增 ${res.inserted} 条，重复跳过 ${res.skipped_duplicate} 条`)
      await loadAll()
    } finally {
      setSending(false)
    }
  }

  const sampleCurl = `curl -X POST http://localhost:8000/api/v1/ingest/telemetry/events \\
  -H "Content-Type: application/json" \\
  -d '{
    "event_id": "evt_20261209_001",
    "project_key": "${projectKey || 'mall-trade'}",
    "version_name": "v2.4.0",
    "event_name": "agent.mindmap_delivered",
    "source": "AGENT",
    "producer_name": "external-case-agent",
    "dimensions": { "module": "促销中心", "model": "gemini-2.5-pro" },
    "metrics": { "cases": 12, "tokens": 18400, "duration_ms": 15200 }
  }'`

  return (
    <Card>
      <Tabs
        items={[
          {
            key: 'defs',
            label: `指标口径定义（${defs.length}）`,
            children: (
              <>
                <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between' }}>
                  <Space>
                    <Button
                      type="primary"
                      onClick={() => {
                        form.resetFields()
                        setModalOpen(true)
                      }}
                    >
                      + 新增指标口径
                    </Button>
                    {projectId && (
                      <Button
                        onClick={async () => {
                          await api.recomputeMetrics(projectId)
                          message.success('已重算当前项目今日指标聚合快照')
                        }}
                      >
                        立即重算聚合
                      </Button>
                    )}
                  </Space>
                </div>
                <Table<MetricDefinition>
                  rowKey="metric_code"
                  size="small"
                  pagination={false}
                  dataSource={defs}
                  columns={[
                    { title: '指标编码', dataIndex: 'metric_code', render: (v) => <code>{v}</code> },
                    { title: '指标名称', dataIndex: 'metric_name', render: (v) => <strong>{v}</strong> },
                    { title: '分类', dataIndex: 'category', render: (v) => <Tag color="blue">{v}</Tag> },
                    { title: '口径公式', dataIndex: 'agg_formula', render: (v) => <code>{v}</code> },
                    { title: '单位', dataIndex: 'unit' },
                    {
                      title: '支持维度',
                      dataIndex: 'supported_dims',
                      render: (dims: string[]) =>
                        (dims || []).map((d) => <Tag key={d}>{d}</Tag>),
                    },
                    {
                      title: '状态',
                      dataIndex: 'enabled',
                      render: (v) => <Tag color={v ? 'green' : 'default'}>{v ? '启用' : '停用'}</Tag>,
                    },
                  ]}
                />
              </>
            ),
          },
          {
            key: 'events',
            label: `过程埋点实时流（${events.length}）`,
            children: (
              <Table<TelemetryEvent>
                rowKey="id"
                size="small"
                dataSource={events}
                columns={[
                  {
                    title: '时间',
                    dataIndex: 'occurred_at',
                    render: (v: string) => v.replace('T', ' ').slice(0, 19),
                  },
                  { title: '事件名', dataIndex: 'event_name', render: (v) => <code>{v}</code> },
                  {
                    title: '来源',
                    dataIndex: 'source',
                    render: (v) => (
                      <Tag color={v === 'AGENT' ? 'purple' : v === 'CI' ? 'blue' : 'green'}>
                        {v}
                      </Tag>
                    ),
                  },
                  { title: '上报方', dataIndex: 'producer_name' },
                  {
                    title: '维度 Dimensions',
                    dataIndex: 'dimensions',
                    render: (v) => <code style={{ fontSize: 11 }}>{JSON.stringify(v)}</code>,
                  },
                  {
                    title: '指标 Metrics',
                    dataIndex: 'metrics',
                    render: (v) => <code style={{ fontSize: 11 }}>{JSON.stringify(v)}</code>,
                  },
                ]}
              />
            ),
          },
          {
            key: 'ingest',
            label: '外部 Agent / SDK 上报接口调试',
            children: (
              <div>
                <Space style={{ marginBottom: 12 }}>
                  <Button type="primary" loading={sending} onClick={sendMockEvent}>
                    发送一条模拟埋点上报
                  </Button>
                  <Button href="/api/v1/openapi.json" target="_blank">
                    查看 Swagger / OpenAPI
                  </Button>
                </Space>
                <pre
                  style={{
                    background: '#0f172a',
                    color: '#e2e8f0',
                    padding: 16,
                    borderRadius: 8,
                    fontSize: 12,
                    overflowX: 'auto',
                  }}
                >
                  {sampleCurl}
                </pre>
              </div>
            ),
          },
        ]}
      />

      <Modal
        open={modalOpen}
        title="新增 / 更新指标口径"
        onCancel={() => setModalOpen(false)}
        onOk={async () => {
          const vals = await form.validateFields()
          await api.upsertMetricDefinition({
            ...vals,
            supported_dims: (vals.supported_dims_str || '')
              .split(',')
              .map((s: string) => s.trim())
              .filter(Boolean),
          })
          message.success('指标口径已保存')
          setModalOpen(false)
          loadAll()
        }}
      >
        <Form form={form} layout="vertical" initialValues={{ category: 'AI_EFFICIENCY', enabled: true }}>
          <Form.Item name="metric_code" label="指标编码" rules={[{ required: true }]}>
            <Input placeholder="如 case_adopt_rate" />
          </Form.Item>
          <Form.Item name="metric_name" label="指标名称" rules={[{ required: true }]}>
            <Input placeholder="如 AI 用例采纳率" />
          </Form.Item>
          <Form.Item name="category" label="分类">
            <Select
              options={[
                { value: 'AI_EFFICIENCY', label: 'AI 效能' },
                { value: 'QUALITY', label: '产物质量' },
                { value: 'AUTOMATION', label: '自动化质量' },
                { value: 'COST', label: '成本耗时' },
              ]}
            />
          </Form.Item>
          <Form.Item name="agg_formula" label="计算口径 / 公式" rules={[{ required: true }]}>
            <Input placeholder="如 count(adopted) / count(total) * 100" />
          </Form.Item>
          <Form.Item name="unit" label="单位" initialValue="%">
            <Input />
          </Form.Item>
          <Form.Item name="supported_dims_str" label="支持维度（逗号分隔）" initialValue="project,version">
            <Input />
          </Form.Item>
          <Form.Item name="description" label="口径说明">
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item name="enabled" label="启用" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
