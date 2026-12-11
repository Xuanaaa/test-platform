import React, { useMemo, useState } from 'react'
import { Button, Input, Space, Tag, Tooltip } from 'antd'
import {
  AimOutlined,
  PaperClipOutlined,
  ZoomInOutlined,
  ZoomOutOutlined,
} from '@ant-design/icons'
import type { EvidenceItem, MindmapCaseNode, MindmapPayload, MindmapTestPointNode } from '../types'

export interface SelectedMindNode {
  id: string
  kind: 'TEST_POINT' | 'FUNCTIONAL_CASE'
  title: string
  priority: string
  subtitle?: string
  precondition?: string
  steps?: Array<{ step?: string; expected?: string }>
  evidences: EvidenceItem[]
}

interface Props {
  data: MindmapPayload
  selectedId?: string
  onSelectNode: (node: SelectedMindNode) => void
}

interface LayoutNode {
  id: string
  parentId: string | null
  x: number
  y: number
  w: number
  h: number
  kind: 'ROOT' | 'MODULE' | 'TEST_POINT' | 'FUNCTIONAL_CASE'
  label: string
  code?: string
  priority?: string
  evidenceCount: number
  payload?: SelectedMindNode
}

const COL_X = { ROOT: 40, MODULE: 300, TEST_POINT: 560, FUNCTIONAL_CASE: 860 }
const NODE_W = { ROOT: 210, MODULE: 210, TEST_POINT: 248, FUNCTIONAL_CASE: 310 }

export const MindmapCanvas: React.FC<Props> = ({ data, selectedId, onSelectNode }) => {
  const [scale, setScale] = useState(1)
  const [keyword, setKeyword] = useState('')
  const [collapsedIds, setCollapsedIds] = useState<Record<string, boolean>>({})

  const toggleCollapse = (id: string, e: React.MouseEvent) => {
    e.stopPropagation()
    setCollapsedIds((prev) => ({ ...prev, [id]: !prev[id] }))
  }

  const { nodes, edges, canvasWidth, canvasHeight } = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    const list: LayoutNode[] = []
    const links: Array<{ from: LayoutNode; to: LayoutNode }> = []
    let cursorY = 48

    const rootNode: LayoutNode = {
      id: 'root',
      parentId: null,
      x: COL_X.ROOT,
      y: 120,
      w: NODE_W.ROOT,
      h: 54,
      kind: 'ROOT',
      label: data.requirement_title || data.title,
      evidenceCount: 0,
    }
    list.push(rootNode)

    const modCenters: number[] = []
    for (const mod of data.modules) {
      const tpNodes: LayoutNode[] = []
      const modCollapsed = Boolean(collapsedIds[mod.id])

      if (!modCollapsed) {
        for (const tp of mod.test_points) {
          const matchedCases = tp.cases.filter(
            (c) =>
              !kw ||
              c.name.toLowerCase().includes(kw) ||
              c.case_code.toLowerCase().includes(kw) ||
              tp.name.toLowerCase().includes(kw) ||
              mod.name.toLowerCase().includes(kw),
          )
          if (
            kw &&
            !tp.name.toLowerCase().includes(kw) &&
            !mod.name.toLowerCase().includes(kw) &&
            matchedCases.length === 0
          ) {
            continue
          }

          const tpCollapsed = Boolean(collapsedIds[tp.id])
          const caseNodes: LayoutNode[] = []
          if (!tpCollapsed && matchedCases.length > 0) {
            for (const c of matchedCases) {
              const cn: LayoutNode = {
                id: c.id,
                parentId: tp.id,
                x: COL_X.FUNCTIONAL_CASE,
                y: cursorY,
                w: NODE_W.FUNCTIONAL_CASE,
                h: 64,
                kind: 'FUNCTIONAL_CASE',
                label: c.name,
                code: c.case_code,
                priority: c.priority,
                evidenceCount: c.evidence_count,
                payload: {
                  id: c.id,
                  kind: 'FUNCTIONAL_CASE',
                  title: `${c.case_code ? `${c.case_code} · ` : ''}${c.name}`,
                  priority: c.priority,
                  precondition: c.precondition,
                  steps: c.steps,
                  evidences: c.evidences,
                },
              }
              caseNodes.push(cn)
              list.push(cn)
              cursorY += 80
            }
          } else {
            cursorY += 80
          }

          const tpY =
            caseNodes.length > 0
              ? (caseNodes[0].y + caseNodes[caseNodes.length - 1].y) / 2
              : cursorY - 80

          const tpn: LayoutNode = {
            id: tp.id,
            parentId: mod.id,
            x: COL_X.TEST_POINT,
            y: tpY,
            w: NODE_W.TEST_POINT,
            h: 60,
            kind: 'TEST_POINT',
            label: tp.name,
            priority: tp.priority,
            evidenceCount: tp.evidence_count,
            payload: {
              id: tp.id,
              kind: 'TEST_POINT',
              title: tp.name,
              priority: tp.priority,
              subtitle: tp.verification,
              evidences: tp.evidences,
            },
          }
          tpNodes.push(tpn)
          list.push(tpn)
          for (const cn of caseNodes) {
            links.push({ from: tpn, to: cn })
          }
        }
      } else {
        cursorY += 76
      }

      if (kw && !modCollapsed && tpNodes.length === 0) {
        continue
      }

      const modY =
        tpNodes.length > 0
          ? (tpNodes[0].y + tpNodes[tpNodes.length - 1].y) / 2
          : cursorY - 76

      const mn: LayoutNode = {
        id: mod.id,
        parentId: 'root',
        x: COL_X.MODULE,
        y: modY,
        w: NODE_W.MODULE,
        h: 48,
        kind: 'MODULE',
        label: mod.name,
        evidenceCount: 0,
      }
      list.push(mn)
      modCenters.push(modY)
      links.push({ from: rootNode, to: mn })
      for (const tpn of tpNodes) {
        links.push({ from: mn, to: tpn })
      }
      cursorY += 20
    }

    if (modCenters.length > 0) {
      rootNode.y = (modCenters[0] + modCenters[modCenters.length - 1]) / 2
    }

    return {
      nodes: list,
      edges: links,
      canvasWidth: 1240,
      canvasHeight: Math.max(460, cursorY + 40),
    }
  }, [data, keyword, collapsedIds])

  const nodeStyle = (n: LayoutNode): React.CSSProperties => {
    const isSel = selectedId === n.id
    if (n.kind === 'ROOT') {
      return {
        background: '#1677ff',
        color: '#fff',
        border: '1.5px solid #1677ff',
        boxShadow: '0 6px 18px rgba(22,119,255,.22)',
      }
    }
    if (n.kind === 'MODULE') {
      return {
        background: '#e6f4ff',
        color: '#0958d9',
        border: '1.5px solid #91caff',
      }
    }
    if (n.kind === 'TEST_POINT') {
      return {
        background: '#f9f0ff',
        color: '#531dab',
        border: isSel ? '2px solid #1677ff' : '1.5px solid #d3adf7',
        boxShadow: isSel ? '0 0 0 3px rgba(22,119,255,.16)' : undefined,
      }
    }
    return {
      background: '#fff',
      color: '#1f2937',
      border: isSel ? '2px solid #1677ff' : '1.5px solid #d9dfe8',
      boxShadow: isSel ? '0 0 0 3px rgba(22,119,255,.16)' : '0 2px 6px rgba(15,23,42,.04)',
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      {/* Clean preview-only toolbar — NO review action buttons */}
      <div
        style={{
          padding: '10px 16px',
          borderBottom: '1px solid #e6eaf0',
          background: '#fafbfc',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
          flexWrap: 'wrap',
        }}
      >
        <Space wrap>
          <strong>{data.title}</strong>
          <Tag color="purple">纯预览模式</Tag>
          <Tag color="blue">测试点 {data.total_points}</Tag>
          <Tag color="cyan">用例 {data.total_cases}</Tag>
          <Tag color="gold">原文证据覆盖率 {data.evidence_coverage_rate}%</Tag>
        </Space>
        <Space>
          <Input.Search
            size="small"
            allowClear
            placeholder="搜索测试点 / 用例"
            style={{ width: 200 }}
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
          <Tooltip title="缩小">
            <Button
              size="small"
              icon={<ZoomOutOutlined />}
              onClick={() => setScale((s) => Math.max(0.6, +(s - 0.1).toFixed(2)))}
            />
          </Tooltip>
          <Button size="small" icon={<AimOutlined />} onClick={() => setScale(1)}>
            {Math.round(scale * 100)}%
          </Button>
          <Tooltip title="放大">
            <Button
              size="small"
              icon={<ZoomInOutlined />}
              onClick={() => setScale((s) => Math.min(1.4, +(s + 0.1).toFixed(2)))}
            />
          </Tooltip>
        </Space>
      </div>

      {/* Dotted Mindmap Canvas */}
      <div
        style={{
          flex: 1,
          overflow: 'auto',
          backgroundColor: '#fbfcfe',
          backgroundImage: 'radial-gradient(#dce3ec 1px, transparent 1px)',
          backgroundSize: '18px 18px',
        }}
      >
        <div
          style={{
            position: 'relative',
            width: canvasWidth,
            height: canvasHeight,
            transform: `scale(${scale})`,
            transformOrigin: '0 0',
            transition: 'transform 0.15s ease',
          }}
        >
          <svg
            width={canvasWidth}
            height={canvasHeight}
            style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}
          >
            {edges.map((e, idx) => {
              const x1 = e.from.x + e.from.w
              const y1 = e.from.y + e.from.h / 2
              const x2 = e.to.x
              const y2 = e.to.y + e.to.h / 2
              const mx = (x1 + x2) / 2
              return (
                <path
                  key={idx}
                  d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
                  fill="none"
                  stroke="#b7c5d8"
                  strokeWidth={1.6}
                />
              )
            })}
          </svg>

          {nodes.map((n) => (
            <div
              key={n.id}
              onClick={() => n.payload && onSelectNode(n.payload)}
              style={{
                position: 'absolute',
                left: n.x,
                top: n.y,
                width: n.w,
                minHeight: n.h,
                padding: '8px 12px',
                borderRadius: 9,
                cursor: n.payload ? 'pointer' : 'default',
                fontSize: n.kind === 'ROOT' ? 14 : 13,
                fontWeight: n.kind === 'FUNCTIONAL_CASE' ? 500 : 600,
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                gap: 4,
                ...nodeStyle(n),
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 6,
                }}
              >
                <span style={{ lineHeight: 1.35 }}>
                  {n.code && (
                    <span style={{ color: '#8c8c8c', fontSize: 11, marginRight: 5 }}>
                      {n.code}
                    </span>
                  )}
                  {n.label}
                </span>
                {(n.kind === 'MODULE' || n.kind === 'TEST_POINT') && (
                  <span
                    onClick={(e) => toggleCollapse(n.id, e)}
                    style={{
                      flex: '0 0 auto',
                      width: 18,
                      height: 18,
                      borderRadius: 99,
                      border: '1px solid rgba(0,0,0,0.18)',
                      display: 'inline-grid',
                      placeItems: 'center',
                      fontSize: 11,
                      cursor: 'pointer',
                      background: 'rgba(255,255,255,0.75)',
                    }}
                    title={collapsedIds[n.id] ? '展开子节点' : '收起子节点'}
                  >
                    {collapsedIds[n.id] ? '+' : '−'}
                  </span>
                )}
              </div>

              {(n.priority || n.evidenceCount > 0) && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                  {n.priority && (
                    <Tag
                      color={n.priority === 'P0' ? 'red' : n.priority === 'P1' ? 'orange' : 'blue'}
                      style={{ margin: 0, fontSize: 11, lineHeight: '16px', padding: '0 5px' }}
                    >
                      {n.priority}
                    </Tag>
                  )}
                  {n.evidenceCount > 0 && (
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 3,
                        fontSize: 11,
                        padding: '0 6px',
                        borderRadius: 99,
                        background: '#fff7e6',
                        color: '#d46b08',
                        border: '1px solid #ffd591',
                      }}
                    >
                      <PaperClipOutlined /> 原文证据 ({n.evidenceCount})
                    </span>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
