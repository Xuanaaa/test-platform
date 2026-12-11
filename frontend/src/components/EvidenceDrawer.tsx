import React, { useEffect, useState } from 'react'
import { Button, Descriptions, Empty, Spin, Tag, Typography } from 'antd'
import { ArrowLeftOutlined, FileTextOutlined, CloseOutlined } from '@ant-design/icons'
import { api } from '../api/client'
import type { KnowledgeDocDetail } from '../types'
import type { SelectedMindNode } from './MindmapCanvas'

interface Props {
  node: SelectedMindNode | null
  onClose: () => void
}

export const EvidenceDrawer: React.FC<Props> = ({ node, onClose }) => {
  const [fullDoc, setFullDoc] = useState<KnowledgeDocDetail | null>(null)
  const [highlightBlockId, setHighlightBlockId] = useState<string | null>(null)
  const [loadingDoc, setLoadingDoc] = useState(false)

  useEffect(() => {
    setFullDoc(null)
    setHighlightBlockId(null)
  }, [node?.id])

  const openFullDocument = async (docId: string, blockId: string | null) => {
    setLoadingDoc(true)
    try {
      const detail = await api.getKnowledgeDoc(docId)
      setFullDoc(detail)
      setHighlightBlockId(blockId)
      setTimeout(() => {
        if (blockId) {
          document
            .getElementById(`kblock-${blockId}`)
            ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
        }
      }, 80)
    } finally {
      setLoadingDoc(false)
    }
  }

  if (!node) {
    return (
      <aside
        style={{
          width: 400,
          flex: '0 0 400px',
          borderLeft: '1px solid #e6eaf0',
          background: '#fff',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: 24,
        }}
      >
        <Empty description="点击左侧脑图中的测试点或用例节点，查看关联的原文证据与步骤详情" />
      </aside>
    )
  }

  return (
    <aside
      style={{
        width: 420,
        flex: '0 0 420px',
        borderLeft: '1px solid #e6eaf0',
        background: '#fff',
        display: 'flex',
        flexDirection: 'column',
        boxShadow: '-6px 0 20px rgba(15,23,42,.05)',
      }}
    >
      <div
        style={{
          padding: '12px 16px',
          borderBottom: '1px solid #e6eaf0',
          background: '#fafbfc',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
        }}
      >
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 11, color: '#64748b' }}>
            {fullDoc ? '完整 Markdown 原文（已自动高亮锚点）' : '原文证据 · 溯源切片'}
          </div>
          <Typography.Text strong ellipsis style={{ maxWidth: 260, display: 'block' }}>
            {fullDoc ? fullDoc.title : node.title}
          </Typography.Text>
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          {fullDoc && (
            <Button
              size="small"
              icon={<ArrowLeftOutlined />}
              onClick={() => setFullDoc(null)}
            >
              返回证据
            </Button>
          )}
          <Button size="small" type="text" icon={<CloseOutlined />} onClick={onClose} />
        </div>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: 16 }}>
        <Spin spinning={loadingDoc}>
          {fullDoc ? (
            <div>
              <div style={{ marginBottom: 12, fontSize: 12, color: '#64748b' }}>
                版本 {fullDoc.doc_version} · 共 {fullDoc.blocks.length} 个切片
              </div>
              {fullDoc.blocks.map((b) => {
                const isHl = highlightBlockId === b.id
                return (
                  <div
                    key={b.id}
                    id={`kblock-${b.id}`}
                    style={{
                      padding: '10px 12px',
                      borderRadius: 8,
                      marginBottom: 10,
                      border: isHl ? '1.5px solid #faad14' : '1px solid #f1f5f9',
                      background: isHl ? '#fffbe6' : '#fff',
                      boxShadow: isHl ? '0 0 0 2px rgba(250,173,20,.16)' : undefined,
                    }}
                  >
                    <div
                      style={{
                        fontSize: 11,
                        color: isHl ? '#ad6800' : '#94a3b8',
                        marginBottom: 4,
                        fontWeight: 600,
                      }}
                    >
                      {b.heading_path} · <code>{b.block_key}</code>
                    </div>
                    <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{b.content}</div>
                  </div>
                )
              })}
            </div>
          ) : (
            <div>
              {/* Node Details */}
              <Descriptions size="small" column={1} bordered style={{ marginBottom: 16 }}>
                <Descriptions.Item label="节点类型">
                  <Tag color={node.kind === 'TEST_POINT' ? 'purple' : 'blue'}>
                    {node.kind === 'TEST_POINT' ? '测试点' : '功能用例'}
                  </Tag>
                  <Tag color={node.priority === 'P0' ? 'red' : 'orange'}>{node.priority}</Tag>
                </Descriptions.Item>
                {node.subtitle && (
                  <Descriptions.Item label="验证要点">{node.subtitle}</Descriptions.Item>
                )}
                {node.precondition && (
                  <Descriptions.Item label="前置条件">{node.precondition}</Descriptions.Item>
                )}
              </Descriptions>

              {node.steps && node.steps.length > 0 && (
                <div style={{ marginBottom: 16 }}>
                  <div style={{ fontWeight: 600, marginBottom: 8 }}>执行步骤</div>
                  {node.steps.map((s, idx) => (
                    <div
                      key={idx}
                      style={{
                        padding: '8px 10px',
                        borderRadius: 8,
                        background: '#f8fafc',
                        border: '1px solid #e6eaf0',
                        marginBottom: 6,
                        fontSize: 12,
                      }}
                    >
                      <div>
                        <strong>{idx + 1}. 步骤：</strong>
                        {s.step}
                      </div>
                      <div style={{ color: '#389e0d', marginTop: 2 }}>
                        <strong>预期：</strong>
                        {s.expected}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* Original Text Evidence List */}
              <div style={{ fontWeight: 600, marginBottom: 10 }}>
                关联原文证据（{node.evidences.length}）
              </div>
              {node.evidences.length === 0 ? (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="该节点暂未绑定原文证据" />
              ) : (
                node.evidences.map((ev) => (
                  <div
                    key={ev.id}
                    style={{
                      padding: 12,
                      borderRadius: 8,
                      border: '1px solid #ffe58f',
                      borderLeft: '4px solid #faad14',
                      background: '#fffbe6',
                      marginBottom: 12,
                    }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        marginBottom: 6,
                      }}
                    >
                      <span style={{ fontSize: 12, fontWeight: 600, color: '#614700' }}>
                        <FileTextOutlined /> {ev.doc_title} ({ev.doc_version})
                      </span>
                      <Button
                        size="small"
                        type="link"
                        style={{ padding: 0 }}
                        onClick={() => openFullDocument(ev.doc_id, ev.block_id)}
                      >
                        查看完整原文 →
                      </Button>
                    </div>
                    <div style={{ fontSize: 11, color: '#8c6d1f', marginBottom: 6 }}>
                      定位路径：{ev.heading_path} {ev.block_key && `(${ev.block_key})`}
                    </div>
                    <div style={{ fontSize: 13, color: '#3f2f00', whiteSpace: 'pre-wrap' }}>
                      “{ev.quote_text}”
                    </div>
                  </div>
                ))
              )}
            </div>
          )}
        </Spin>
      </div>
    </aside>
  )
}
