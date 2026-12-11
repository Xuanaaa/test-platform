import React, { useEffect, useState } from 'react'
import { Empty, Select, Spin } from 'antd'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { EvidenceDrawer } from '../components/EvidenceDrawer'
import { MindmapCanvas, type SelectedMindNode } from '../components/MindmapCanvas'
import type { DeliveryArtifact, MindmapPayload } from '../types'

interface Props {
  projectId?: string
  versionId?: string
}

export const MindmapPage: React.FC<Props> = ({ projectId, versionId }) => {
  const { artifactId } = useParams()
  const navigate = useNavigate()
  const [mindArtifacts, setMindArtifacts] = useState<DeliveryArtifact[]>([])
  const [activeId, setActiveId] = useState<string | undefined>(artifactId)
  const [mindData, setMindData] = useState<MindmapPayload | null>(null)
  const [selectedNode, setSelectedNode] = useState<SelectedMindNode | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api
      .listArtifacts({ project_id: projectId, version_id: versionId, artifact_type: 'MINDMAP' })
      .then((list) => {
        setMindArtifacts(list)
        if (artifactId) {
          setActiveId(artifactId)
        } else if (list.length > 0) {
          setActiveId(list[0].id)
        } else {
          setActiveId(undefined)
          setMindData(null)
        }
      })
  }, [projectId, versionId, artifactId])

  useEffect(() => {
    if (!activeId) return
    setLoading(true)
    setSelectedNode(null)
    api
      .getMindmap(activeId)
      .then((res) => {
        setMindData(res)
        // Auto-select the first test point so the evidence panel demonstrates traceability immediately
        const firstTp = res.modules[0]?.test_points[0]
        if (firstTp) {
          setSelectedNode({
            id: firstTp.id,
            kind: 'TEST_POINT',
            title: firstTp.name,
            priority: firstTp.priority,
            subtitle: firstTp.verification,
            evidences: firstTp.evidences,
          })
        }
      })
      .finally(() => setLoading(false))
  }, [activeId])

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12, height: 'calc(100vh - 112px)' }}>
      {mindArtifacts.length > 1 && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span>切换脑图产物：</span>
          <Select
            style={{ width: 340 }}
            value={activeId}
            onChange={(id) => {
              setActiveId(id)
              navigate(`/mindmap/${id}`)
            }}
            options={mindArtifacts.map((a) => ({ value: a.id, label: a.title }))}
          />
        </div>
      )}

      <div
        style={{
          flex: 1,
          minHeight: 0,
          display: 'flex',
          background: '#fff',
          border: '1px solid #e6eaf0',
          borderRadius: 10,
          overflow: 'hidden',
        }}
      >
        <div style={{ flex: 1, minWidth: 0, height: '100%' }}>
          <Spin spinning={loading} wrapperClassName="full-spin">
            {mindData ? (
              <MindmapCanvas
                data={mindData}
                selectedId={selectedNode?.id}
                onSelectNode={setSelectedNode}
              />
            ) : (
              <div style={{ padding: 64 }}>
                <Empty description="当前项目暂无脑图交付产物，请由外部 Agent 通过 /api/v1/ingest/mindmap-bundle 上报" />
              </div>
            )}
          </Spin>
        </div>

        <EvidenceDrawer node={selectedNode} onClose={() => setSelectedNode(null)} />
      </div>
    </div>
  )
}
