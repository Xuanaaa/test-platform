import React, { useEffect, useState } from 'react'
import { Button, Card, Drawer, Input, message, Modal, Select, Space, Table, Tag } from 'antd'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { DeliveryArtifact } from '../types'

interface Props {
  projectId?: string
  versionId?: string
}

export const ArtifactsPage: React.FC<Props> = ({ projectId, versionId }) => {
  const [items, setItems] = useState<DeliveryArtifact[]>([])
  const [loading, setLoading] = useState(false)
  const [artifactType, setArtifactType] = useState<string | undefined>()
  const [reviewStatus, setReviewStatus] = useState<string | undefined>()
  const [keyword, setKeyword] = useState('')
  const [previewArtifact, setPreviewArtifact] = useState<DeliveryArtifact | null>(null)
  const [flagTarget, setFlagTarget] = useState<DeliveryArtifact | null>(null)
  const [flagNote, setFlagNote] = useState('')
  const navigate = useNavigate()

  const load = () => {
    setLoading(true)
    api
      .listArtifacts({
        project_id: projectId,
        version_id: versionId,
        artifact_type: artifactType,
        review_status: reviewStatus,
        keyword: keyword || undefined,
      })
      .then(setItems)
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [projectId, versionId, artifactType, reviewStatus])

  const markStatus = async (
    rec: DeliveryArtifact,
    status: 'VIEWED' | 'FLAGGED',
    note = '',
  ) => {
    await api.updateArtifactReview(rec.id, { review_status: status, review_note: note })
    message.success(status === 'VIEWED' ? '已标记为已阅' : '已记录疑问备注')
    load()
  }

  return (
    <Card>
      <Space wrap style={{ marginBottom: 16 }}>
        <Input.Search
          placeholder="搜索产物标题"
          allowClear
          style={{ width: 240 }}
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          onSearch={load}
        />
        <Select
          allowClear
          placeholder="产物类型"
          style={{ width: 160 }}
          value={artifactType}
          onChange={setArtifactType}
          options={[
            { value: 'MINDMAP', label: '脑图 MINDMAP' },
            { value: 'UI_REPORT', label: 'UI 报告 UI_REPORT' },
            { value: 'TEST_PLAN', label: '测试方案 TEST_PLAN' },
            { value: 'TEST_DATA', label: '测试数据 TEST_DATA' },
          ]}
        />
        <Select
          allowClear
          placeholder="审阅状态"
          style={{ width: 140 }}
          value={reviewStatus}
          onChange={setReviewStatus}
          options={[
            { value: 'PENDING', label: '待阅' },
            { value: 'VIEWED', label: '已阅' },
            { value: 'FLAGGED', label: '有疑问' },
          ]}
        />
        <Button onClick={load}>刷新</Button>
      </Space>

      <Table<DeliveryArtifact>
        rowKey="id"
        loading={loading}
        dataSource={items}
        columns={[
          { title: '产物标题', dataIndex: 'title', render: (v) => <strong>{v}</strong> },
          {
            title: '产物类型 / 渲染',
            render: (_, r) => (
              <Space>
                <Tag color={r.artifact_type === 'MINDMAP' ? 'purple' : r.artifact_type === 'UI_REPORT' ? 'blue' : 'default'}>
                  {r.artifact_type}
                </Tag>
                <Tag>{r.render_mode}</Tag>
              </Space>
            ),
          },
          { title: '外部上报方', dataIndex: 'producer_name' },
          {
            title: '摘要',
            dataIndex: 'summary_json',
            render: (s) => (
              <span style={{ fontSize: 12, color: '#64748b' }}>
                {Object.entries(s || {})
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(' · ') || '-'}
              </span>
            ),
          },
          {
            title: '审阅状态',
            render: (_, r) => (
              <Space direction="vertical" size={2}>
                <Tag color={r.review_status === 'VIEWED' ? 'green' : r.review_status === 'FLAGGED' ? 'red' : 'orange'}>
                  {r.review_status === 'VIEWED' ? '已阅' : r.review_status === 'FLAGGED' ? '有疑问' : '待阅'}
                </Tag>
                {r.review_note && (
                  <span style={{ fontSize: 11, color: '#64748b' }}>{r.review_note}</span>
                )}
              </Space>
            ),
          },
          {
            title: '操作',
            render: (_, r) => (
              <Space>
                {r.artifact_type === 'MINDMAP' ? (
                  <a onClick={() => navigate(`/mindmap/${r.id}`)}>脑图预览</a>
                ) : r.artifact_type === 'UI_REPORT' ? (
                  <a onClick={() => navigate('/ui-runs')}>UI 报告</a>
                ) : (
                  <a onClick={() => setPreviewArtifact(r)}>预览内容</a>
                )}
                <a onClick={() => markStatus(r, 'VIEWED')}>标为已阅</a>
                <a
                  style={{ color: '#cf1322' }}
                  onClick={() => {
                    setFlagTarget(r)
                    setFlagNote(r.review_note || '')
                  }}
                >
                  标记疑问
                </a>
              </Space>
            ),
          },
        ]}
      />

      <Drawer
        open={Boolean(previewArtifact)}
        onClose={() => setPreviewArtifact(null)}
        width={680}
        title={previewArtifact?.title}
      >
        <pre
          style={{
            whiteSpace: 'pre-wrap',
            fontFamily: 'inherit',
            lineHeight: 1.7,
            background: '#fafbfc',
            padding: 16,
            borderRadius: 8,
            border: '1px solid #e6eaf0',
          }}
        >
          {previewArtifact?.content_text || JSON.stringify(previewArtifact?.summary_json, null, 2)}
        </pre>
      </Drawer>

      <Modal
        open={Boolean(flagTarget)}
        title={`记录审阅疑问 · ${flagTarget?.title ?? ''}`}
        onCancel={() => setFlagTarget(null)}
        onOk={async () => {
          if (!flagTarget) return
          await markStatus(flagTarget, 'FLAGGED', flagNote)
          setFlagTarget(null)
        }}
      >
        <Input.TextArea
          rows={4}
          placeholder="填写交付产物的问题说明或待外部 Agent 补充点"
          value={flagNote}
          onChange={(e) => setFlagNote(e.target.value)}
        />
      </Modal>
    </Card>
  )
}
