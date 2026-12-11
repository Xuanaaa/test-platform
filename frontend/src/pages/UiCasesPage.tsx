import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Badge,
  Button,
  Drawer,
  Empty,
  Input,
  message,
  Segmented,
  Select,
  Space,
  Spin,
  Switch,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import {
  BranchesOutlined,
  CloudUploadOutlined,
  CodeOutlined,
  DownOutlined,
  ExportOutlined,
  FileTextOutlined,
  FolderOpenOutlined,
  PlayCircleOutlined,
  RightOutlined,
  UserOutlined,
} from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type {
  CatalogCase,
  CatalogContextDoc,
  CatalogCustomNode,
  CatalogStep,
  RepoCatalogBundle,
} from '../types'

interface Props {
  projectId?: string
  projectKey?: string
}

interface ActionLabelMeta {
  label: string
  kind: string
  color: string
  bg: string
  border: string
}

interface SelectedCaseRef {
  repoKey: string
  branch: string
  item: CatalogCase
  nodes: CatalogCustomNode[]
  contexts: CatalogContextDoc[]
}

interface FolderTreeNode {
  name: string
  pathKey: string
  children: FolderTreeNode[]
  cases: CatalogCase[]
  totalCount: number
}

function buildFolderTree(repoKey: string, cases: CatalogCase[]): FolderTreeNode[] {
  const rootMap = new Map<string, FolderTreeNode>()
  const childMaps = new Map<FolderTreeNode, Map<string, FolderTreeNode>>()

  const getOrCreate = (
    parentMap: Map<string, FolderTreeNode>,
    parentPath: string,
    seg: string,
  ): FolderTreeNode => {
    const pathKey = `${parentPath}/${seg}`
    let node = parentMap.get(seg)
    if (!node) {
      node = { name: seg, pathKey, children: [], cases: [], totalCount: 0 }
      parentMap.set(seg, node)
    }
    return node
  }

  for (const c of cases) {
    const rawPath = (c.filePath || '').replace(/\\/g, '/').replace(/^\/+/, '')
    const segments = rawPath.split('/').filter(Boolean)
    let dirs = segments.length > 1 ? segments.slice(0, -1) : []
    if (dirs.length > 0 && (dirs[0] === 'cases' || dirs[0] === 'specs')) {
      dirs = dirs.slice(1)
    }
    if (dirs.length === 0) {
      dirs = [c.module || 'default']
    }

    let currentMap = rootMap
    let currentPath = `folder:${repoKey}`
    let targetNode: FolderTreeNode | null = null

    for (const seg of dirs) {
      const node = getOrCreate(currentMap, currentPath, seg)
      currentPath = node.pathKey
      targetNode = node
      let nextMap = childMaps.get(node)
      if (!nextMap) {
        nextMap = new Map<string, FolderTreeNode>()
        childMaps.set(node, nextMap)
      }
      currentMap = nextMap
    }

    if (targetNode) {
      targetNode.cases.push(c)
    }
  }

  const finalize = (node: FolderTreeNode): FolderTreeNode => {
    const cMap = childMaps.get(node)
    const kids = cMap
      ? Array.from(cMap.values())
          .map(finalize)
          .sort((a, b) => a.name.localeCompare(b.name))
      : []
    node.children = kids
    node.totalCount =
      node.cases.length + kids.reduce((acc, k) => acc + k.totalCount, 0)
    return node
  }

  return Array.from(rootMap.values())
    .map(finalize)
    .sort((a, b) => a.name.localeCompare(b.name))
}

function classifyStep(
  step: CatalogStep,
  nodeMap: Record<string, CatalogCustomNode>,
  actionLabels: Record<string, ActionLabelMeta>,
) {
  const act = (step.action || '').trim()
  if (actionLabels[act]) {
    return actionLabels[act]
  }
  if (act.includes('.') || nodeMap[act]) {
    return {
      kind: 'node',
      label: 'Node',
      color: '#4338ca',
      bg: '#eef2ff',
      border: '#c7d2fe',
    }
  }
  return {
    kind: 'step',
    label: '',
    color: '#1677ff',
    bg: '#f0f7ff',
    border: '#bae0ff',
  }
}

interface ParsedParam {
  k: string
  v: string
  isComplex: boolean
  arrayItems?: string[]
  pretty?: string
}

/** Format JSON objects cleanly while keeping short primitive arrays on a single line */
function formatCompactJson(obj: unknown): string {
  const raw = JSON.stringify(obj, null, 2)
  return raw.replace(
    /\[\n(\s+)([^\[\]\{\}]+?)\n\s+\]/g,
    (_m, _indent, inner) => {
      const compact = inner
        .split('\n')
        .map((s: string) => s.trim())
        .join(' ')
      return compact.length <= 90 ? `[${compact}]` : _m
    },
  )
}

function parseStructuredParams(detail?: string): {
  timeoutSec: number | null
  inlineParams: ParsedParam[]
  allParams: ParsedParam[]
} {
  if (!detail) return { timeoutSec: null, inlineParams: [], allParams: [] }
  const parts: string[] = []
  let depth = 0
  let inStr: string | null = null
  let escaped = false
  let start = 0
  for (let i = 0; i < detail.length; i++) {
    const ch = detail[i]
    if (escaped) {
      escaped = false
      continue
    }
    if (ch === '\\') {
      escaped = true
      continue
    }
    if (inStr) {
      if (ch === inStr) inStr = null
      continue
    }
    if (ch === '"' || ch === "'") {
      inStr = ch
      continue
    }
    if (ch === '{' || ch === '[') depth++
    else if (ch === '}' || ch === ']') depth = Math.max(0, depth - 1)
    else if ((ch === ',' || ch === ' ') && depth === 0) {
      const rest = detail.slice(i + 1).trimStart()
      if (/^[\$a-zA-Z0-9_.-]+\s*=/.test(rest)) {
        const seg = detail.slice(start, i).trim().replace(/,$/, '')
        if (seg) parts.push(seg)
        start = i + 1
      }
    }
  }
  const tail = detail.slice(start).trim().replace(/,$/, '')
  if (tail) parts.push(tail)

  let timeoutSec: number | null = null
  const allParams: ParsedParam[] = []
  const inlineParams: ParsedParam[] = []

  for (const seg of parts) {
    const eqIdx = seg.indexOf('=')
    if (eqIdx <= 0 || eqIdx > 36) continue
    const k = seg.slice(0, eqIdx).trim()
    const v = seg.slice(eqIdx + 1).trim()
    if (!k) continue

    if (k === '$') {
      try {
        const obj = JSON.parse(v)
        if (obj && typeof obj.timeout === 'number') {
          timeoutSec = Math.round(obj.timeout / 1000)
        }
        allParams.push({
          k: '运行选项 ($)',
          v,
          isComplex: true,
          pretty: formatCompactJson(obj),
        })
        continue
      } catch {
        // fall through
      }
    }

    let isComplex = v.length > 44 || v.startsWith('{') || v.startsWith('[')
    let pretty: string | undefined
    let arrayItems: string[] | undefined

    if (v.startsWith('[') && v.endsWith(']')) {
      try {
        const parsed = JSON.parse(v)
        if (Array.isArray(parsed)) {
          arrayItems = parsed.map((el) =>
            typeof el === 'string' || typeof el === 'number' || typeof el === 'boolean'
              ? String(el)
              : JSON.stringify(el),
          )
          // Short 1-2 item arrays can appear inline cleanly
          isComplex = arrayItems.length > 2 || v.length > 48
        }
      } catch {
        // keep raw
      }
    } else if (v.startsWith('{') && v.endsWith('}')) {
      try {
        const parsed = JSON.parse(v)
        pretty = formatCompactJson(parsed)
      } catch {
        // keep raw
      }
    }

    const item: ParsedParam = { k, v, isComplex, arrayItems, pretty }
    allParams.push(item)
    if (!isComplex && inlineParams.length < 4) {
      inlineParams.push(item)
    }
  }

  return { timeoutSec, inlineParams, allParams }
}

/** Compact horizontal chip list for array parameters (never stacks 1 item per vertical line) */
const CompactArrayValue: React.FC<{ items: string[] }> = ({ items }) => {
  const [showAll, setShowAll] = useState(false)
  if (items.length === 0) {
    return <span style={{ color: '#94a3b8' }}>[]（空数组）</span>
  }
  const MAX_VISIBLE = 5
  const visible = showAll ? items : items.slice(0, MAX_VISIBLE)
  const hiddenCount = items.length - visible.length

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
      {items.length > 1 && (
        <span
          style={{
            fontSize: 11,
            color: '#64748b',
            padding: '0 5px',
            borderRadius: 4,
            background: '#eef2f6',
          }}
        >
          {items.length} 项
        </span>
      )}
      {visible.map((val, idx) => (
        <span
          key={idx}
          style={{
            fontSize: 12,
            padding: '1px 8px',
            borderRadius: 5,
            background: '#fff',
            border: '1px solid #dbe2ea',
            color: '#0f172a',
            fontFamily: 'ui-monospace, Menlo, monospace',
            maxWidth: 420,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
          title={val}
        >
          {val}
        </span>
      ))}
      {hiddenCount > 0 && (
        <a style={{ fontSize: 11.5 }} onClick={() => setShowAll(true)}>
          +{hiddenCount} 项 ▾
        </a>
      )}
      {showAll && items.length > MAX_VISIBLE && (
        <a style={{ fontSize: 11.5 }} onClick={() => setShowAll(false)}>
          收起 ▴
        </a>
      )}
    </div>
  )
}

export const UiCasesPage: React.FC<Props> = ({ projectId, projectKey }) => {
  const navigate = useNavigate()
  const [bundles, setBundles] = useState<RepoCatalogBundle[]>([])
  const [actionLabels, setActionLabels] = useState<Record<string, ActionLabelMeta>>({})
  const [loading, setLoading] = useState(false)
  const [keyword, setKeyword] = useState('')
  const [engineFilter, setEngineFilter] = useState<string>('ALL')
  const [ownerFilter, setOwnerFilter] = useState<string | undefined>()
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({})
  const [expandedStepParams, setExpandedStepParams] = useState<Record<string, boolean>>({})
  const [selected, setSelected] = useState<SelectedCaseRef | null>(null)
  const [latestReplay, setLatestReplay] = useState<any | null>(null)
  const [loadingReplay, setLoadingReplay] = useState(false)
  const [activeTab, setActiveTab] = useState('visual')
  const [highlightLine, setHighlightLine] = useState<number | undefined>()
  const [sourceScope, setSourceScope] = useState<'case' | 'full'>('case')
  const [followVideo, setFollowVideo] = useState(true)
  const [playingStepSeq, setPlayingStepSeq] = useState<number | null>(null)
  const [playingEventTitle, setPlayingEventTitle] = useState<string>('')
  const [ingestOpen, setIngestOpen] = useState(false)
  const [ingestJson, setIngestJson] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const codeContainerRef = useRef<HTMLDivElement | null>(null)
  const playerIframeRef = useRef<HTMLIFrameElement | null>(null)

  const load = async () => {
    setLoading(true)
    try {
      const [data, labels] = await Promise.all([
        api.listUiCaseCatalogs(projectId),
        api.getActionLabels().catch(() => ({})),
      ])
      setBundles(data)
      setActionLabels(labels)
      if (!selected) {
        for (const b of data) {
          if (b.catalog?.cases?.length) {
            setSelected({
              repoKey: b.repo.repo_key,
              branch: b.repo.default_branch,
              item: b.catalog.cases[0],
              nodes: b.catalog.nodes || [],
              contexts: b.catalog.contexts || [],
            })
            break
          }
        }
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    setSelected(null)
    setExpandedStepParams({})
    setLatestReplay(null)
    setPlayingStepSeq(null)
    setPlayingEventTitle('')
    load()
  }, [projectId])

  // Fetch latest execution replay for current case
  useEffect(() => {
    if (!selected) {
      setLatestReplay(null)
      return
    }
    let cancelled = false
    setLoadingReplay(true)
    setPlayingStepSeq(null)
    setPlayingEventTitle('')
    api
      .getLatestCaseReplay({
        project_id: projectId,
        repo_key: selected.repoKey,
        case_name: selected.item.name,
        file_path: selected.item.filePath,
      })
      .then((res) => {
        if (!cancelled) setLatestReplay(res)
      })
      .catch(() => {
        if (!cancelled) setLatestReplay({ found: false })
      })
      .finally(() => {
        if (!cancelled) setLoadingReplay(false)
      })
    return () => {
      cancelled = true
    }
  }, [projectId, selected?.repoKey, selected?.item.id])

  const nodeMap = useMemo(() => {
    const map: Record<string, CatalogCustomNode> = {}
    ;(selected?.nodes || []).forEach((n) => {
      map[n.name] = n
    })
    return map
  }, [selected])

  // Listen to step-change events from the embedded SDK midscene-player iframe and sync highlight + scroll
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const msg = event.data
      if (!msg || msg.type !== 'midscene-step-change' || !selected) return
      const steps = selected.item.steps || []
      const sTitle = String(msg.stepTitle || '').trim().toLowerCase()
      const eTitle = String(msg.eventTitle || '').trim().toLowerCase()
      const actType = String(msg.actionType || '').trim().toLowerCase()

      setPlayingEventTitle(msg.stepTitle || msg.eventTitle || '')

      // Match against the complete static catalog steps by title / node title / action / index
      let matchedSeq: number | null = null
      for (let i = 0; i < steps.length; i++) {
        const s = steps[i]
        const nodeTitle = (nodeMap[s.action]?.title || '').toLowerCase()
        const rawTitle = (s.title || '').toLowerCase()
        const rawDetail = (s.detail || '').toLowerCase()
        const rawAct = (s.action || '').toLowerCase()

        if (
          (sTitle &&
            (rawTitle.includes(sTitle) ||
              sTitle.includes(rawTitle) ||
              (nodeTitle && (sTitle.includes(nodeTitle) || nodeTitle.includes(sTitle))) ||
              (rawDetail && sTitle.includes(rawDetail.slice(0, 20))))) ||
          (eTitle && nodeTitle && eTitle.includes(nodeTitle)) ||
          (actType && rawAct === actType && i === msg.stepIndex)
        ) {
          matchedSeq = i + 1
          break
        }
      }

      if (matchedSeq === null && typeof msg.stepIndex === 'number' && msg.stepIndex >= 0 && msg.stepIndex < steps.length) {
        matchedSeq = msg.stepIndex + 1
      }

      if (matchedSeq !== null) {
        setPlayingStepSeq(matchedSeq)
        if (followVideo && activeTab === 'visual') {
          const el = document.getElementById(`catalog-step-${matchedSeq}`)
          if (el) {
            el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
          }
        }
      }
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [selected, nodeMap, followVideo, activeTab])

  // Accurately scroll highlighted line to center of code viewport
  useEffect(() => {
    if (activeTab !== 'source' || !highlightLine) return
    const timer = window.setTimeout(() => {
      const container = codeContainerRef.current
      const target = document.getElementById(`src-line-${highlightLine}`)
      if (container && target) {
        const top = target.offsetTop - container.clientHeight / 2 + target.clientHeight / 2
        container.scrollTo({ top: Math.max(0, top), behavior: 'smooth' })
      }
    }, 60)
    return () => window.clearTimeout(timer)
  }, [activeTab, highlightLine, sourceScope, selected?.item.id])

  const allOwners = useMemo(() => {
    const set = new Set<string>()
    bundles.forEach((b) => b.catalog?.cases?.forEach((c) => c.owner && set.add(c.owner)))
    return Array.from(set)
  }, [bundles])

  const repoTrees = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    return bundles.map((b) => {
      const filtered = (b.catalog?.cases || []).filter((c) => {
        if (engineFilter !== 'ALL' && c.engine !== engineFilter) return false
        if (ownerFilter && c.owner !== ownerFilter) return false
        if (
          kw &&
          !c.name.toLowerCase().includes(kw) &&
          !c.module.toLowerCase().includes(kw) &&
          !(c.feature || '').toLowerCase().includes(kw) &&
          !c.filePath.toLowerCase().includes(kw)
        ) {
          return false
        }
        return true
      })
      return {
        bundle: b,
        totalCases: filtered.length,
        tree: buildFolderTree(b.repo.repo_key, filtered),
      }
    })
  }, [bundles, keyword, engineFilter, ownerFilter])

  const totalVisibleCases = useMemo(
    () => repoTrees.reduce((acc, r) => acc + r.totalCases, 0),
    [repoTrees],
  )

  const groupedPhases = useMemo(() => {
    if (!selected) return []
    const order = ['beforeEach', 'step', 'afterEach']
    const labels: Record<string, string> = {
      beforeEach: '前置准备 (beforeEach)',
      step: '执行步骤',
      afterEach: '后置清理 (afterEach)',
    }
    const buckets: Record<string, Array<{ step: CatalogStep; seq: number }>> = {}
    selected.item.steps.forEach((s, idx) => {
      const p = s.phase || 'step'
      if (!buckets[p]) buckets[p] = []
      buckets[p].push({ step: s, seq: idx + 1 })
    })
    return order
      .filter((p) => buckets[p]?.length)
      .map((p) => ({
        phase: p,
        label: labels[p] || p,
        items: buckets[p],
      }))
  }, [selected])

  const sourceLines = useMemo(() => {
    const raw = selected?.item.sourceCode?.content || ''
    if (!raw) return []
    const all = raw.split('\n').map((text, idx) => ({ ln: idx + 1, text }))
    if (sourceScope === 'full' || !selected?.item.line) return all

    const startLine = Math.max(1, selected.item.line - 1)
    let endLine = all.length
    if (selected.item.sourceCode?.language !== 'yaml') {
      const maxStepLine = Math.max(
        startLine,
        ...selected.item.steps.map((s) => s.line || 0),
      )
      for (let i = maxStepLine; i < all.length; i++) {
        const trimmed = all[i].text.trim()
        if (i > startLine + 2 && /^test(\.only|\.skip)?\s*\(/.test(trimmed)) {
          endLine = i
          break
        }
      }
    }
    return all.slice(startLine - 1, endLine)
  }, [selected, sourceScope])

  const relevantContexts = useMemo(() => {
    if (!selected) return []
    return selected.contexts.filter(
      (ctx) => ctx.module === 'global' || ctx.module === selected.item.module,
    )
  }, [selected])

  const usedCustomNodes = useMemo(() => {
    if (!selected) return []
    const names = new Set(selected.item.steps.map((s) => s.action))
    return selected.nodes.filter((n) => names.has(n.name))
  }, [selected])

  const toggleKey = (k: string) => setCollapsed((p) => ({ ...p, [k]: !p[k] }))

  const jumpToLine = (line?: number) => {
    if (line) {
      setHighlightLine(line)
      const inSlice = sourceLines.some((l) => l.ln === line)
      if (!inSlice) setSourceScope('full')
    }
    setActiveTab('source')
  }

  const seekVideoToStep = (step: CatalogStep, seq: number, cleanTitle: string) => {
    setPlayingStepSeq(seq)
    const win = playerIframeRef.current?.contentWindow
    if (win) {
      win.postMessage(
        {
          type: 'midscene-jump-step',
          stepIndex: seq - 1,
          stepTitle: cleanTitle,
          stepAction: step.action,
        },
        '*',
      )
    }
  }

  const handleIngest = async () => {
    let parsed: any
    try {
      parsed = JSON.parse(ingestJson)
    } catch {
      message.error('JSON 格式不正确')
      return
    }
    setSubmitting(true)
    try {
      const res = await api.ingestUiCatalog(parsed)
      message.success(`已上报仓库 ${res.repo_key}，同步 ${res.synced_cases} 条可视化用例`)
      setIngestOpen(false)
      await load()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '上报失败')
    } finally {
      setSubmitting(false)
    }
  }

  const renderFolderNode = (
    node: FolderTreeNode,
    bundle: RepoCatalogBundle,
    depth: number,
  ): React.ReactNode => {
    const isCollapsed = Boolean(collapsed[node.pathKey])
    return (
      <div key={node.pathKey} style={{ marginTop: 2 }}>
        <div
          onClick={() => toggleKey(node.pathKey)}
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '4px 6px',
            borderRadius: 5,
            cursor: 'pointer',
            color: '#334155',
            fontWeight: 600,
            fontSize: 12,
          }}
        >
          <span
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 5,
              minWidth: 0,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {isCollapsed ? (
              <RightOutlined style={{ fontSize: 9, color: '#94a3b8', flex: '0 0 auto' }} />
            ) : (
              <DownOutlined style={{ fontSize: 9, color: '#94a3b8', flex: '0 0 auto' }} />
            )}
            <FolderOpenOutlined style={{ color: '#64748b', fontSize: 12, flex: '0 0 auto' }} />
            <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{node.name}</span>
          </span>
          <span style={{ fontSize: 11, color: '#94a3b8', flex: '0 0 auto', marginLeft: 6 }}>
            {node.totalCount}
          </span>
        </div>

        {!isCollapsed && (
          <div
            style={{
              marginLeft: 10,
              paddingLeft: 8,
              borderLeft: '1px solid #e2e8f0',
            }}
          >
            {node.children.map((child) => renderFolderNode(child, bundle, depth + 1))}
            {node.cases.map((c) => {
              const isActive =
                selected?.repoKey === bundle.repo.repo_key && selected?.item.id === c.id
              const isYaml = c.engine === 'midscene-yaml'
              return (
                <Tooltip
                  key={c.id}
                  title={`${c.name}（${isYaml ? 'Midscene YAML' : 'Playwright'} · @${c.owner}）`}
                  placement="right"
                >
                  <div
                    onClick={() => {
                      setSelected({
                        repoKey: bundle.repo.repo_key,
                        branch: bundle.repo.default_branch,
                        item: c,
                        nodes: bundle.catalog?.nodes || [],
                        contexts: bundle.catalog?.contexts || [],
                      })
                      setExpandedStepParams({})
                      setHighlightLine(c.line)
                    }}
                    style={{
                      height: 29,
                      padding: '0 7px',
                      borderRadius: 6,
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      gap: 7,
                      background: isActive ? '#e6f4ff' : 'transparent',
                      color: isActive ? '#0958d9' : '#1e293b',
                      fontWeight: isActive ? 600 : 450,
                      fontSize: 12.5,
                    }}
                  >
                    <span
                      style={{
                        width: 6,
                        height: 6,
                        borderRadius: 99,
                        flex: '0 0 6px',
                        background: isYaml ? '#9333ea' : '#2563eb',
                        opacity: isActive ? 1 : 0.72,
                      }}
                    />
                    <span
                      style={{
                        flex: 1,
                        minWidth: 0,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {c.name}
                    </span>
                  </div>
                </Tooltip>
              )
            })}
          </div>
        )}
      </div>
    )
  }

  return (
    <div
      style={{
        display: 'flex',
        height: 'calc(100vh - 56px)',
        background: '#f5f7fa',
        overflow: 'hidden',
      }}
    >
      {/* LEFT PANE: Balanced Width Nested Directory Tree */}
      <aside
        style={{
          width: 'clamp(340px, 27vw, 430px)',
          flex: '0 0 clamp(340px, 27vw, 430px)',
          background: '#fff',
          borderRight: '1px solid #e6eaf0',
          display: 'flex',
          flexDirection: 'column',
          minHeight: 0,
        }}
      >
        <div
          style={{
            padding: '9px 12px',
            borderBottom: '1px solid #eef1f5',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <Space size={6}>
            <strong style={{ fontSize: 13.5 }}>用例目录</strong>
            <span
              style={{
                fontSize: 11,
                padding: '0 6px',
                borderRadius: 99,
                background: '#eff6ff',
                color: '#1677ff',
                fontWeight: 600,
              }}
            >
              {totalVisibleCases}
            </span>
          </Space>
          <Button
            size="small"
            icon={<CloudUploadOutlined />}
            onClick={() => {
              setIngestJson(
                JSON.stringify(
                  {
                    project_key: projectKey || 'mall-trade',
                    repo_key: 'mall-e2e',
                    catalog: {
                      schemaVersion: 1,
                      projectName: '示例仓库',
                      generatedAt: new Date().toISOString(),
                      summary: { totalCases: 0, byEngine: {}, byModule: {}, byOwner: {} },
                      cases: [],
                    },
                  },
                  null,
                  2,
                ),
              )
              setIngestOpen(true)
            }}
          >
            上报
          </Button>
        </div>

        <div
          style={{
            padding: '8px 10px',
            borderBottom: '1px solid #eef1f5',
            background: '#fafbfc',
            display: 'flex',
            flexDirection: 'column',
            gap: 6,
          }}
        >
          <Input.Search
            size="small"
            allowClear
            placeholder="搜索用例、目录、文件…"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Segmented
              size="small"
              value={engineFilter}
              onChange={(v) => setEngineFilter(String(v))}
              options={[
                { label: '全部', value: 'ALL' },
                { label: 'PW', value: 'playwright' },
                { label: 'YAML', value: 'midscene-yaml' },
              ]}
            />
            <Select
              size="small"
              allowClear
              placeholder="责任人"
              style={{ flex: 1, minWidth: 88 }}
              value={ownerFilter}
              onChange={setOwnerFilter}
              options={allOwners.map((o) => ({ label: o, value: o }))}
            />
          </div>
        </div>

        <div style={{ flex: 1, overflowY: 'auto', padding: '6px 8px 16px' }}>
          <Spin spinning={loading}>
            {repoTrees.length === 0 ? (
              <Empty description="暂无自动化仓库" style={{ marginTop: 40 }} />
            ) : (
              repoTrees.map(({ bundle, totalCases, tree }) => {
                const repoCollapsed = Boolean(collapsed[`repo:${bundle.repo.repo_key}`])
                return (
                  <div key={bundle.repo.id} style={{ marginBottom: 8 }}>
                    <div
                      onClick={() => toggleKey(`repo:${bundle.repo.repo_key}`)}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        padding: '5px 8px',
                        borderRadius: 6,
                        background: '#f1f5f9',
                        cursor: 'pointer',
                        fontWeight: 650,
                        fontSize: 12.5,
                      }}
                    >
                      <span
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 5,
                          minWidth: 0,
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {repoCollapsed ? (
                          <RightOutlined style={{ fontSize: 9 }} />
                        ) : (
                          <DownOutlined style={{ fontSize: 9 }} />
                        )}
                        <BranchesOutlined style={{ color: '#1677ff', fontSize: 12 }} />
                        <span>{bundle.repo.repo_key}</span>
                        <span style={{ fontSize: 11, color: '#64748b', fontWeight: 400 }}>
                          {bundle.repo.default_branch}
                        </span>
                      </span>
                      <Space size={5}>
                        <Badge status={bundle.repo.lint_status === 'PASS' ? 'success' : 'error'} />
                        <span style={{ fontSize: 11, color: '#64748b' }}>{totalCases}</span>
                      </Space>
                    </div>

                    {!repoCollapsed && (
                      <div style={{ paddingLeft: 4, marginTop: 3 }}>
                        {tree.length === 0 ? (
                          <div style={{ fontSize: 12, color: '#94a3b8', padding: '6px 10px' }}>
                            无匹配用例
                          </div>
                        ) : (
                          tree.map((node) => renderFolderNode(node, bundle, 0))
                        )}
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </Spin>
        </div>
      </aside>

      {/* RIGHT PANE: Unified Preview (16:9 Replay + Side Info + Complete Synced Script Steps) */}
      <main style={{ flex: 1, minWidth: 0, overflowY: 'auto', padding: '14px 18px 28px' }}>
        {!selected ? (
          <div style={{ paddingTop: 120 }}>
            <Empty description="请在左侧选择一条 UI 自动化用例查看步骤与回放" />
          </div>
        ) : (
          <div style={{ width: '100%' }}>
            {/* Compact Header Card */}
            <div
              style={{
                background: '#fff',
                border: '1px solid #e6eaf0',
                borderRadius: 10,
                padding: '11px 16px',
                marginBottom: 12,
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                  marginBottom: 5,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', minWidth: 0 }}>
                  <Tag
                    color={selected.item.engine === 'midscene-yaml' ? 'purple' : 'blue'}
                    style={{ margin: 0 }}
                  >
                    {selected.item.engine === 'midscene-yaml' ? 'Midscene YAML' : 'Playwright'}
                  </Tag>
                  <strong style={{ fontSize: 15.5, color: '#0f172a' }}>
                    {selected.item.name}
                  </strong>
                  {(selected.item.tags || []).map((t) => (
                    <Tag key={t} style={{ margin: 0, fontSize: 11 }}>
                      #{t}
                    </Tag>
                  ))}
                </div>
                <Button
                  size="small"
                  icon={<CodeOutlined />}
                  onClick={() => jumpToLine(selected.item.line)}
                >
                  原始脚本
                </Button>
              </div>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 16,
                  flexWrap: 'wrap',
                  fontSize: 12,
                  color: '#64748b',
                }}
              >
                <span>
                  <BranchesOutlined /> {selected.repoKey} ({selected.branch})
                </span>
                <span>
                  <FolderOpenOutlined /> 域：{selected.item.module}
                </span>
                {selected.item.feature && <span>特性：{selected.item.feature}</span>}
                <span>
                  <UserOutlined /> {selected.item.owner}
                </span>
                <span style={{ marginLeft: 'auto' }}>
                  <code>
                    {selected.item.filePath}
                    {selected.item.line ? `:${selected.item.line}` : ''}
                  </code>
                </span>
              </div>
            </div>

            {/* Unified Tabs Card */}
            <div
              style={{
                background: '#fff',
                border: '1px solid #e6eaf0',
                borderRadius: 10,
                padding: '2px 16px 16px',
              }}
            >
              <Tabs
                activeKey={activeTab}
                onChange={setActiveTab}
                items={[
                  {
                    key: 'visual',
                    label: (
                      <Space size={6}>
                        <PlayCircleOutlined />
                        <span>用例预览（{selected.item.steps.length} 步）</span>
                        {latestReplay?.found && (
                          <Badge
                            status={latestReplay.status === 'passed' ? 'success' : 'error'}
                          />
                        )}
                      </Space>
                    ),
                    children: (
                      <div>
                        {/* TOP HERO ROW: True 16:9 Video Player (Left) + Execution Info Card (Right) */}
                        {latestReplay?.found && latestReplay.player_url && (
                          <Spin spinning={loadingReplay}>
                            <div
                              style={{
                                display: 'flex',
                                gap: 14,
                                marginBottom: 16,
                                alignItems: 'stretch',
                                flexWrap: 'wrap',
                              }}
                            >
                              {/* 16:9 Proportion-Locked SDK Video Container (no ultra-wide black pillarbox) */}
                              <div
                                style={{
                                  flex: '0 0 min(60%, 620px)',
                                  aspectRatio: '16 / 9',
                                  minWidth: 360,
                                  borderRadius: 9,
                                  overflow: 'hidden',
                                  border: '1px solid #dbe2ea',
                                  background: '#0b1220',
                                }}
                              >
                                <iframe
                                  ref={playerIframeRef}
                                  key={latestReplay.player_url}
                                  src={latestReplay.player_url}
                                  title={`Latest Replay ${selected.item.name}`}
                                  style={{
                                    width: '100%',
                                    height: '100%',
                                    border: 0,
                                    display: 'block',
                                  }}
                                />
                              </div>

                              {/* Right Compact Execution Info Panel */}
                              <div
                                style={{
                                  flex: 1,
                                  minWidth: 260,
                                  borderRadius: 9,
                                  border: '1px solid #e6eaf0',
                                  background: '#fafbfc',
                                  padding: '12px 14px',
                                  display: 'flex',
                                  flexDirection: 'column',
                                  justifyContent: 'space-between',
                                  gap: 10,
                                }}
                              >
                                <div>
                                  <div
                                    style={{
                                      display: 'flex',
                                      alignItems: 'center',
                                      justifyContent: 'space-between',
                                      marginBottom: 10,
                                    }}
                                  >
                                    <Space size={6}>
                                      <Tag
                                        color={latestReplay.status === 'passed' ? 'green' : 'red'}
                                        style={{ margin: 0, fontWeight: 600 }}
                                      >
                                        {latestReplay.status === 'passed' ? '最近执行 · PASS' : '最近执行 · FAIL'}
                                      </Tag>
                                      <span style={{ fontSize: 12, color: '#64748b' }}>
                                        {latestReplay.duration_ms < 1000
                                          ? `${latestReplay.duration_ms}ms`
                                          : `${(latestReplay.duration_ms / 1000).toFixed(2)}s`}
                                      </span>
                                    </Space>
                                    <a
                                      style={{ fontSize: 12 }}
                                      onClick={() =>
                                        latestReplay.report_route &&
                                        navigate(latestReplay.report_route)
                                      }
                                    >
                                      完整报告 <ExportOutlined />
                                    </a>
                                  </div>

                                  <div
                                    style={{
                                      display: 'grid',
                                      gridTemplateColumns: '68px 1fr',
                                      rowGap: 6,
                                      columnGap: 8,
                                      fontSize: 12.5,
                                    }}
                                  >
                                    <span style={{ color: '#64748b' }}>执行批次</span>
                                    <code>{latestReplay.run_key}</code>
                                    <span style={{ color: '#64748b' }}>分支环境</span>
                                    <span>
                                      {latestReplay.branch} · {latestReplay.env_name}
                                    </span>
                                    <span style={{ color: '#64748b' }}>执行时间</span>
                                    <span>
                                      {String(latestReplay.executed_at || '')
                                        .replace('T', ' ')
                                        .slice(0, 19)}
                                    </span>
                                  </div>

                                  {latestReplay.failure_message && (
                                    <div
                                      style={{
                                        marginTop: 10,
                                        padding: '7px 9px',
                                        borderRadius: 6,
                                        background: '#fff2f0',
                                        border: '1px solid #ffccc7',
                                        color: '#cf1322',
                                        fontSize: 12,
                                        maxHeight: 74,
                                        overflowY: 'auto',
                                        lineHeight: 1.45,
                                      }}
                                    >
                                      {latestReplay.failure_message}
                                    </div>
                                  )}
                                </div>

                                <div
                                  style={{
                                    paddingTop: 10,
                                    borderTop: '1px solid #e6eaf0',
                                    display: 'flex',
                                    flexDirection: 'column',
                                    gap: 6,
                                  }}
                                >
                                  <div
                                    style={{
                                      fontSize: 12,
                                      color: '#475569',
                                      overflow: 'hidden',
                                      textOverflow: 'ellipsis',
                                      whiteSpace: 'nowrap',
                                    }}
                                    title={playingEventTitle}
                                  >
                                    当前帧：
                                    <strong>
                                      {playingStepSeq
                                        ? `第 ${playingStepSeq} 步 · ${playingEventTitle}`
                                        : '点击播放或下方步骤联动'}
                                    </strong>
                                  </div>
                                  <div
                                    style={{
                                      display: 'flex',
                                      alignItems: 'center',
                                      justifyContent: 'space-between',
                                      fontSize: 12,
                                      color: '#64748b',
                                    }}
                                  >
                                    <span>步骤随视频滚动高亮</span>
                                    <Switch
                                      size="small"
                                      checked={followVideo}
                                      onChange={setFollowVideo}
                                    />
                                  </div>
                                </div>
                              </div>
                            </div>
                          </Spin>
                        )}

                        {/* BOTTOM SECTION: Complete Original Script Steps for Review (synced with video) */}
                        {groupedPhases.map((group) => (
                          <div key={group.phase} style={{ marginBottom: 14 }}>
                            <div
                              style={{
                                fontSize: 12,
                                fontWeight: 600,
                                color: '#64748b',
                                marginBottom: 6,
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'space-between',
                              }}
                            >
                              <span>{group.label}（原始脚本完整步骤）</span>
                              <span>{group.items.length} 步</span>
                            </div>

                            <div
                              style={{
                                border: '1px solid #e6eaf0',
                                borderRadius: 8,
                                overflow: 'hidden',
                                background: '#fff',
                              }}
                            >
                              {group.items.map(({ step, seq }, idx) => {
                                const style = classifyStep(step, nodeMap, actionLabels)
                                const nodeDef = nodeMap[step.action]
                                const isAi = style.kind.startsWith('ai_')
                                const isNode = style.kind === 'node'
                                const { timeoutSec, inlineParams, allParams } = isNode
                                  ? parseStructuredParams(step.detail)
                                  : { timeoutSec: null, inlineParams: [], allParams: [] }
                                const hasExpectedTarget =
                                  !isNode && step.detail && step.detail.includes('预期目标:')
                                const cleanTitle = isAi
                                  ? step.detail || step.title.replace(/^ai\w+:\s*/i, '')
                                  : nodeDef
                                    ? nodeDef.title
                                    : step.title
                                const showDesc =
                                  nodeDef?.description &&
                                  nodeDef.description.trim() !== cleanTitle.trim() &&
                                  !cleanTitle.includes(nodeDef.description.trim())
                                const stepKey = `${selected.item.id}-${seq}`
                                const paramsExpanded = Boolean(expandedStepParams[stepKey])
                                const hasHiddenParams = allParams.length > inlineParams.length
                                const isPlayingHere = playingStepSeq === seq

                                return (
                                  <div
                                    key={seq}
                                    id={`catalog-step-${seq}`}
                                    style={{
                                      padding: '9px 12px',
                                      background: isPlayingHere ? '#eff6ff' : '#fff',
                                      borderLeft: isPlayingHere
                                        ? '3px solid #1677ff'
                                        : '3px solid transparent',
                                      borderBottom:
                                        idx === group.items.length - 1
                                          ? 'none'
                                          : '1px solid #f1f5f9',
                                      transition: 'background 0.15s ease',
                                    }}
                                  >
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                      <Tooltip title={latestReplay?.found ? '点击将回放跳转到该步骤' : undefined}>
                                        <span
                                          onClick={() =>
                                            latestReplay?.found &&
                                            seekVideoToStep(step, seq, cleanTitle)
                                          }
                                          style={{
                                            width: 20,
                                            height: 20,
                                            borderRadius: 99,
                                            background: isPlayingHere ? '#1677ff' : '#f1f5f9',
                                            color: isPlayingHere ? '#fff' : '#475569',
                                            fontSize: 11,
                                            fontWeight: 600,
                                            display: 'inline-grid',
                                            placeItems: 'center',
                                            flex: '0 0 20px',
                                            cursor: latestReplay?.found ? 'pointer' : 'default',
                                          }}
                                        >
                                          {seq}
                                        </span>
                                      </Tooltip>

                                      {style.label && (
                                        <span
                                          style={{
                                            flex: '0 0 auto',
                                            fontSize: 11,
                                            fontWeight: 600,
                                            padding: '0 6px',
                                            lineHeight: '19px',
                                            borderRadius: 4,
                                            background: style.bg,
                                            color: style.color,
                                            border: `1px solid ${style.border}`,
                                          }}
                                        >
                                          {style.label}
                                        </span>
                                      )}

                                      <span
                                        onClick={() =>
                                          latestReplay?.found &&
                                          seekVideoToStep(step, seq, cleanTitle)
                                        }
                                        style={{
                                          fontSize: 13.5,
                                          fontWeight: 600,
                                          color: isPlayingHere ? '#0958d9' : '#0f172a',
                                          lineHeight: 1.45,
                                          flex: 1,
                                          minWidth: 0,
                                          cursor: latestReplay?.found ? 'pointer' : 'default',
                                        }}
                                      >
                                        {cleanTitle}
                                      </span>

                                      <Space size={8} style={{ flex: '0 0 auto' }}>
                                        {isPlayingHere && (
                                          <Tag color="blue" style={{ margin: 0, fontSize: 11 }}>
                                            ▶ 当前播放
                                          </Tag>
                                        )}
                                        {isNode && (
                                          <Tooltip title={nodeDef?.description || step.action}>
                                            <code
                                              style={{
                                                fontSize: 11.5,
                                                padding: '1px 6px',
                                                borderRadius: 4,
                                                background: '#f8fafc',
                                                border: '1px solid #e2e8f0',
                                                color: '#64748b',
                                              }}
                                            >
                                              {step.action}
                                            </code>
                                          </Tooltip>
                                        )}
                                        {timeoutSec !== null && (
                                          <span style={{ fontSize: 11, color: '#94a3b8' }}>
                                            ⏱ {timeoutSec}s
                                          </span>
                                        )}
                                        {allParams.length > 0 && (
                                          <a
                                            style={{ fontSize: 11.5, color: '#1677ff' }}
                                            onClick={() =>
                                              setExpandedStepParams((p) => ({
                                                ...p,
                                                [stepKey]: !p[stepKey],
                                              }))
                                            }
                                          >
                                            {paramsExpanded
                                              ? '收起参数 ▴'
                                              : hasHiddenParams
                                                ? `全部参数 (${allParams.length}) ▾`
                                                : `参数 (${allParams.length}) ▾`}
                                          </a>
                                        )}
                                        {step.line && (
                                          <Tooltip title="定位到原始脚本对应行">
                                            <a
                                              style={{
                                                fontSize: 12,
                                                color: '#94a3b8',
                                                fontFamily: 'ui-monospace, Menlo, monospace',
                                              }}
                                              onClick={() => jumpToLine(step.line)}
                                            >
                                              L{step.line}
                                            </a>
                                          </Tooltip>
                                        )}
                                      </Space>
                                    </div>

                                    {(inlineParams.length > 0 || hasExpectedTarget || showDesc) && (
                                      <div
                                        style={{
                                          marginLeft: 28,
                                          marginTop: 5,
                                          display: 'flex',
                                          flexDirection: 'column',
                                          gap: 4,
                                        }}
                                      >
                                        {inlineParams.length > 0 && !paramsExpanded && (
                                          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                            {inlineParams.map((p, i) => (
                                              <span
                                                key={i}
                                                style={{
                                                  fontSize: 11.5,
                                                  padding: '1px 7px',
                                                  borderRadius: 4,
                                                  background: '#f8fafc',
                                                  border: '1px solid #e2e8f0',
                                                  color: '#334155',
                                                }}
                                              >
                                                <span style={{ color: '#64748b' }}>{p.k}: </span>
                                                <strong style={{ fontWeight: 550 }}>
                                                  {p.arrayItems ? p.arrayItems.join(' / ') : p.v}
                                                </strong>
                                              </span>
                                            ))}
                                          </div>
                                        )}
                                        {hasExpectedTarget && (
                                          <div>
                                            <span
                                              style={{
                                                fontSize: 11.5,
                                                padding: '1px 7px',
                                                borderRadius: 4,
                                                background: '#fffbe6',
                                                border: '1px solid #ffe58f',
                                                color: '#ad6800',
                                              }}
                                            >
                                              {step.detail}
                                            </span>
                                          </div>
                                        )}
                                        {showDesc && (
                                          <div style={{ fontSize: 12, color: '#64748b' }}>
                                            {nodeDef?.description}
                                          </div>
                                        )}
                                      </div>
                                    )}

                                    {/* Expanded Clean 2-Column Structured Param Table with Compact Array Chips */}
                                    {paramsExpanded && allParams.length > 0 && (
                                      <div
                                        style={{
                                          marginLeft: 28,
                                          marginTop: 8,
                                          border: '1px solid #e2e8f0',
                                          borderRadius: 7,
                                          overflow: 'hidden',
                                          background: '#fafbfc',
                                        }}
                                      >
                                        <table
                                          style={{
                                            width: '100%',
                                            borderCollapse: 'collapse',
                                            fontSize: 12,
                                          }}
                                        >
                                          <tbody>
                                            {allParams.map((p, i) => (
                                              <tr
                                                key={i}
                                                style={{
                                                  borderBottom:
                                                    i === allParams.length - 1
                                                      ? 'none'
                                                      : '1px solid #eef1f5',
                                                }}
                                              >
                                                <td
                                                  style={{
                                                    width: 140,
                                                    padding: '6px 10px',
                                                    color: '#475569',
                                                    fontWeight: 600,
                                                    verticalAlign: 'top',
                                                    background: '#f1f5f9',
                                                    borderRight: '1px solid #e2e8f0',
                                                    fontFamily: 'ui-monospace, Menlo, monospace',
                                                  }}
                                                >
                                                  {p.k}
                                                </td>
                                                <td style={{ padding: '6px 10px', color: '#0f172a' }}>
                                                  {p.arrayItems ? (
                                                    <CompactArrayValue items={p.arrayItems} />
                                                  ) : p.pretty ? (
                                                    <pre
                                                      style={{
                                                        margin: 0,
                                                        fontFamily: 'ui-monospace, Menlo, monospace',
                                                        fontSize: 11.5,
                                                        whiteSpace: 'pre-wrap',
                                                        lineHeight: 1.5,
                                                      }}
                                                    >
                                                      {p.pretty}
                                                    </pre>
                                                  ) : (
                                                    <span style={{ fontFamily: 'ui-monospace, Menlo, monospace' }}>
                                                      {p.v}
                                                    </span>
                                                  )}
                                                </td>
                                              </tr>
                                            ))}
                                          </tbody>
                                        </table>
                                      </div>
                                    )}
                                  </div>
                                )
                              })}
                            </div>
                          </div>
                        ))}
                      </div>
                    ),
                  },
                  {
                    key: 'source',
                    label: (
                      <span>
                        <CodeOutlined /> 原始脚本（
                        {selected.item.sourceCode?.language?.toUpperCase() || 'CODE'}）
                      </span>
                    ),
                    children: selected.item.sourceCode?.content ? (
                      <div>
                        <div
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            marginBottom: 8,
                            fontSize: 12,
                            color: '#64748b',
                          }}
                        >
                          <span>
                            文件：<code>{selected.item.sourceCode.filePath}</code>
                            {highlightLine && (
                              <Tag color="gold" style={{ marginLeft: 8 }}>
                                已定位到第 {highlightLine} 行
                              </Tag>
                            )}
                          </span>
                          <Segmented
                            size="small"
                            value={sourceScope}
                            onChange={(v) => setSourceScope(v as 'case' | 'full')}
                            options={[
                              { label: '当前用例片段', value: 'case' },
                              { label: '完整文件', value: 'full' },
                            ]}
                          />
                        </div>

                        <div
                          ref={codeContainerRef}
                          style={{
                            position: 'relative',
                            background: '#ffffff',
                            color: '#1e293b',
                            border: '1px solid #e6eaf0',
                            borderRadius: 8,
                            overflow: 'auto',
                            maxHeight: 'calc(100vh - 280px)',
                            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, monospace',
                            fontSize: 12.5,
                            lineHeight: 1.65,
                          }}
                        >
                          {sourceLines.map(({ ln, text }) => {
                            const isHl = highlightLine === ln
                            return (
                              <div
                                key={ln}
                                id={`src-line-${ln}`}
                                style={{
                                  display: 'flex',
                                  background: isHl ? '#fef9c3' : 'transparent',
                                  borderLeft: isHl ? '3px solid #f59e0b' : '3px solid transparent',
                                }}
                              >
                                <span
                                  style={{
                                    width: 48,
                                    flex: '0 0 48px',
                                    padding: '0 10px 0 6px',
                                    textAlign: 'right',
                                    color: isHl ? '#b45309' : '#94a3b8',
                                    background: isHl ? '#fef3c7' : '#f8fafc',
                                    borderRight: '1px solid #eef1f5',
                                    userSelect: 'none',
                                    fontWeight: isHl ? 700 : 400,
                                  }}
                                >
                                  {ln}
                                </span>
                                <span style={{ padding: '0 14px', whiteSpace: 'pre' }}>
                                  {text || ' '}
                                </span>
                              </div>
                            )
                          })}
                        </div>
                      </div>
                    ) : (
                      <Empty description="该用例未包含源码内容" />
                    ),
                  },
                  {
                    key: 'context',
                    label: (
                      <span>
                        <FileTextOutlined /> 上下文与节点（
                        {relevantContexts.length + usedCustomNodes.length}）
                      </span>
                    ),
                    children: (
                      <div>
                        {usedCustomNodes.length > 0 && (
                          <div style={{ marginBottom: 16 }}>
                            <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 13 }}>
                              引用的自定义 Node（{usedCustomNodes.length}）
                            </div>
                            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
                              {usedCustomNodes.map((n) => (
                                <div
                                  key={n.name}
                                  style={{
                                    padding: '10px 12px',
                                    borderRadius: 8,
                                    border: '1px solid #e6eaf0',
                                    background: '#fafbfc',
                                  }}
                                >
                                  <Space size={6} style={{ marginBottom: 3 }}>
                                    <Tag color="geekblue" style={{ margin: 0 }}>{n.name}</Tag>
                                    <strong style={{ fontSize: 13 }}>{n.title}</strong>
                                  </Space>
                                  <div style={{ fontSize: 12, color: '#475569' }}>
                                    {n.description}
                                  </div>
                                  <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 4 }}>
                                    <code>{n.filePath}:{n.line}</code>
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 13 }}>
                          生效的 AI 业务上下文（{relevantContexts.length}）
                        </div>
                        {relevantContexts.length === 0 ? (
                          <Empty description="暂无关联上下文文档" />
                        ) : (
                          relevantContexts.map((ctx) => (
                            <div
                              key={ctx.filePath}
                              style={{
                                marginBottom: 12,
                                border: '1px solid #e6eaf0',
                                borderRadius: 8,
                                overflow: 'hidden',
                              }}
                            >
                              <div
                                style={{
                                  padding: '6px 12px',
                                  background: '#f8fafc',
                                  borderBottom: '1px solid #eef1f5',
                                  display: 'flex',
                                  justifyContent: 'space-between',
                                  fontSize: 12,
                                }}
                              >
                                <strong>{ctx.filePath}</strong>
                                <Tag color={ctx.module === 'global' ? 'blue' : 'purple'} style={{ margin: 0 }}>
                                  {ctx.module === 'global' ? '全局' : ctx.module}
                                </Tag>
                              </div>
                              <pre
                                style={{
                                  margin: 0,
                                  padding: 12,
                                  whiteSpace: 'pre-wrap',
                                  fontFamily: 'inherit',
                                  fontSize: 12.5,
                                  lineHeight: 1.6,
                                  background: '#fff',
                                }}
                              >
                                {ctx.content}
                              </pre>
                            </div>
                          ))
                        )}
                      </div>
                    ),
                  },
                ]}
              />
            </div>
          </div>
        )}
      </main>

      {/* Catalog JSON Ingest Drawer */}
      <Drawer
        open={ingestOpen}
        onClose={() => setIngestOpen(false)}
        size="large"
        title="上报自动化用例目录（case-catalog.json）"
        extra={
          <Button type="primary" loading={submitting} onClick={handleIngest}>
            提交上报
          </Button>
        }
      >
        <Typography.Paragraph type="secondary" style={{ fontSize: 13 }}>
          调用接口 <code>POST /api/v1/ingest/ui-catalog</code>，将 <code>npx e2e-catalog</code>{' '}
          静态解析产出的 <code>case-catalog.json</code> 上报到指定仓库。
        </Typography.Paragraph>
        <Input.TextArea
          rows={22}
          value={ingestJson}
          onChange={(e) => setIngestJson(e.target.value)}
          style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 12 }}
        />
      </Drawer>
    </div>
  )
}
