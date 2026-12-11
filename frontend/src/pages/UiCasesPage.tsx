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
  FileTextOutlined,
  FolderOpenOutlined,
  PlayCircleOutlined,
  RightOutlined,
  UserOutlined,
} from '@ant-design/icons'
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

interface SelectedCaseRef {
  repoKey: string
  branch: string
  item: CatalogCase
  nodes: CatalogCustomNode[]
  contexts: CatalogContextDoc[]
}

function classifyStep(step: CatalogStep, nodeMap: Record<string, CatalogCustomNode>) {
  const act = (step.action || '').trim()
  if (act === 'aiAct' || act.startsWith('aiTap') || act.startsWith('aiInput')) {
    return { kind: 'aiAct', label: 'AI 操作', color: '#722ed1', bg: '#f9f0ff', border: '#d3adf7' }
  }
  if (act === 'aiAssert' || act.startsWith('aiWait') || act.startsWith('aiQuery')) {
    return { kind: 'aiAssert', label: 'AI 断言', color: '#15803d', bg: '#f0fdf4', border: '#bbf7d0' }
  }
  if (act.includes('.') || nodeMap[act]) {
    return { kind: 'node', label: 'Node', color: '#4338ca', bg: '#eef2ff', border: '#c7d2fe' }
  }
  return { kind: 'step', label: '', color: '#1677ff', bg: '#f0f7ff', border: '#bae0ff' }
}

function parseDetailParams(detail?: string): Array<{ k: string; v: string }> {
  if (!detail) return []
  const parts = detail.split(/,\s*(?=[a-zA-Z0-9_]+=)/)
  const pairs: Array<{ k: string; v: string }> = []
  for (const p of parts) {
    const idx = p.indexOf('=')
    if (idx > 0 && idx < 32 && !p.startsWith('http')) {
      pairs.push({ k: p.slice(0, idx).trim(), v: p.slice(idx + 1).trim() })
    }
  }
  return pairs
}

export const UiCasesPage: React.FC<Props> = ({ projectId, projectKey }) => {
  const [bundles, setBundles] = useState<RepoCatalogBundle[]>([])
  const [loading, setLoading] = useState(false)
  const [keyword, setKeyword] = useState('')
  const [engineFilter, setEngineFilter] = useState<string>('ALL')
  const [ownerFilter, setOwnerFilter] = useState<string | undefined>()
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({})
  const [selected, setSelected] = useState<SelectedCaseRef | null>(null)
  const [activeTab, setActiveTab] = useState('visual')
  const [highlightLine, setHighlightLine] = useState<number | undefined>()
  const [sourceScope, setSourceScope] = useState<'case' | 'full'>('case')
  const [ingestOpen, setIngestOpen] = useState(false)
  const [ingestJson, setIngestJson] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const codeContainerRef = useRef<HTMLDivElement | null>(null)

  const load = async () => {
    setLoading(true)
    try {
      const data = await api.listUiCaseCatalogs(projectId)
      setBundles(data)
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
    load()
  }, [projectId])

  // Accurately scroll the highlighted source line into the center of the code container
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

  const totalVisibleCases = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    let count = 0
    bundles.forEach((b) => {
      ;(b.catalog?.cases || []).forEach((c) => {
        if (engineFilter !== 'ALL' && c.engine !== engineFilter) return
        if (ownerFilter && c.owner !== ownerFilter) return
        if (
          kw &&
          !c.name.toLowerCase().includes(kw) &&
          !c.module.toLowerCase().includes(kw) &&
          !(c.feature || '').toLowerCase().includes(kw) &&
          !c.filePath.toLowerCase().includes(kw)
        ) {
          return
        }
        count += 1
      })
    })
    return count
  }, [bundles, keyword, engineFilter, ownerFilter])

  const nodeMap = useMemo(() => {
    const map: Record<string, CatalogCustomNode> = {}
    ;(selected?.nodes || []).forEach((n) => {
      map[n.name] = n
    })
    return map
  }, [selected])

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

  // Compute source lines: either focused on the current case slice or full file, preserving exact real line numbers
  const sourceLines = useMemo(() => {
    const raw = selected?.item.sourceCode?.content || ''
    if (!raw) return []
    const all = raw.split('\n').map((text, idx) => ({ ln: idx + 1, text }))
    if (sourceScope === 'full' || !selected?.item.line) return all

    const startLine = Math.max(1, selected.item.line - 1)
    let endLine = all.length
    // For TS/Playwright files with multiple tests, stop right before the next sibling test(...)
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
      // Ensure line is visible if outside case slice
      const inSlice = sourceLines.some((l) => l.ln === line)
      if (!inSlice) setSourceScope('full')
    }
    setActiveTab('source')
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

  return (
    <div
      style={{
        display: 'flex',
        height: 'calc(100vh - 56px)',
        background: '#f5f7fa',
        overflow: 'hidden',
      }}
    >
      {/* LEFT PANE: High-Density Compact Directory Tree */}
      <aside
        style={{
          width: 344,
          flex: '0 0 344px',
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

        {/* Compact Filter Bar */}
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
            placeholder="搜索用例、业务域、文件…"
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

        {/* High-Density Tree */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '6px 8px 16px' }}>
          <Spin spinning={loading}>
            {bundles.length === 0 ? (
              <Empty description="暂无自动化仓库" style={{ marginTop: 40 }} />
            ) : (
              bundles.map((b) => {
                const kw = keyword.trim().toLowerCase()
                const cases = (b.catalog?.cases || []).filter((c) => {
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

                const byModule: Record<string, CatalogCase[]> = {}
                cases.forEach((c) => {
                  const mod = c.module || 'default'
                  if (!byModule[mod]) byModule[mod] = []
                  byModule[mod].push(c)
                })
                const repoCollapsed = Boolean(collapsed[`repo:${b.repo.repo_key}`])

                return (
                  <div key={b.repo.id} style={{ marginBottom: 8 }}>
                    {/* Level 1: Repo */}
                    <div
                      onClick={() => toggleKey(`repo:${b.repo.repo_key}`)}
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
                      <Space size={5}>
                        {repoCollapsed ? <RightOutlined style={{ fontSize: 9 }} /> : <DownOutlined style={{ fontSize: 9 }} />}
                        <BranchesOutlined style={{ color: '#1677ff', fontSize: 12 }} />
                        <span>{b.repo.repo_key}</span>
                        <span style={{ fontSize: 11, color: '#64748b', fontWeight: 400 }}>
                          {b.repo.default_branch}
                        </span>
                      </Space>
                      <Space size={5}>
                        <Badge status={b.repo.lint_status === 'PASS' ? 'success' : 'error'} />
                        <span style={{ fontSize: 11, color: '#64748b' }}>{cases.length}</span>
                      </Space>
                    </div>

                    {/* Level 2: Module */}
                    {!repoCollapsed && (
                      <div style={{ paddingLeft: 6, marginTop: 3 }}>
                        {Object.entries(byModule).map(([modName, modCases]) => {
                          const modKey = `mod:${b.repo.repo_key}:${modName}`
                          const modCollapsed = Boolean(collapsed[modKey])
                          return (
                            <div key={modKey} style={{ marginBottom: 3 }}>
                              <div
                                onClick={() => toggleKey(modKey)}
                                style={{
                                  display: 'flex',
                                  alignItems: 'center',
                                  justifyContent: 'space-between',
                                  padding: '3px 6px',
                                  borderRadius: 5,
                                  cursor: 'pointer',
                                  color: '#475569',
                                  fontWeight: 600,
                                  fontSize: 12,
                                }}
                              >
                                <Space size={5}>
                                  {modCollapsed ? (
                                    <RightOutlined style={{ fontSize: 9, color: '#94a3b8' }} />
                                  ) : (
                                    <DownOutlined style={{ fontSize: 9, color: '#94a3b8' }} />
                                  )}
                                  <FolderOpenOutlined style={{ color: '#64748b', fontSize: 12 }} />
                                  <span>{modName}</span>
                                </Space>
                                <span style={{ fontSize: 11, color: '#94a3b8' }}>
                                  {modCases.length}
                                </span>
                              </div>

                              {/* Level 3: Compact Single-Line Case Rows */}
                              {!modCollapsed && (
                                <div
                                  style={{
                                    marginLeft: 10,
                                    paddingLeft: 6,
                                    borderLeft: '1px solid #e2e8f0',
                                    display: 'flex',
                                    flexDirection: 'column',
                                    gap: 1,
                                    marginTop: 2,
                                  }}
                                >
                                  {modCases.map((c) => {
                                    const isActive =
                                      selected?.repoKey === b.repo.repo_key &&
                                      selected?.item.id === c.id
                                    const isYaml = c.engine === 'midscene-yaml'
                                    return (
                                      <Tooltip key={c.id} title={`${c.name}（${c.steps.length}步 · @${c.owner}）`} placement="right">
                                        <div
                                          onClick={() => {
                                            setSelected({
                                              repoKey: b.repo.repo_key,
                                              branch: b.repo.default_branch,
                                              item: c,
                                              nodes: b.catalog?.nodes || [],
                                              contexts: b.catalog?.contexts || [],
                                            })
                                            setHighlightLine(c.line)
                                          }}
                                          style={{
                                            height: 30,
                                            padding: '0 7px',
                                            borderRadius: 6,
                                            cursor: 'pointer',
                                            display: 'flex',
                                            alignItems: 'center',
                                            gap: 6,
                                            background: isActive ? '#e6f4ff' : 'transparent',
                                            color: isActive ? '#0958d9' : '#1e293b',
                                            fontWeight: isActive ? 600 : 450,
                                            fontSize: 12.5,
                                          }}
                                        >
                                          <span
                                            style={{
                                              flex: '0 0 auto',
                                              fontSize: 10,
                                              fontWeight: 700,
                                              padding: '0 4px',
                                              lineHeight: '16px',
                                              borderRadius: 4,
                                              background: isYaml ? '#f3e8ff' : '#eff6ff',
                                              color: isYaml ? '#7e22ce' : '#1d4ed8',
                                            }}
                                          >
                                            {isYaml ? 'YAML' : 'PW'}
                                          </span>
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
                                          <span
                                            style={{
                                              flex: '0 0 auto',
                                              fontSize: 11,
                                              color: isActive ? '#1677ff' : '#94a3b8',
                                            }}
                                          >
                                            {c.steps.length}步
                                          </span>
                                        </div>
                                      </Tooltip>
                                    )
                                  })}
                                </div>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </Spin>
        </div>
      </aside>

      {/* RIGHT PANE: Compact Report-Style Case Visualizer */}
      <main style={{ flex: 1, minWidth: 0, overflowY: 'auto', padding: '14px 20px 28px' }}>
        {!selected ? (
          <div style={{ paddingTop: 120 }}>
            <Empty description="请在左侧选择一条 UI 自动化用例查看步骤与源码" />
          </div>
        ) : (
          <div style={{ maxWidth: 1060, margin: '0 auto' }}>
            {/* Compact Header Card */}
            <div
              style={{
                background: '#fff',
                border: '1px solid #e6eaf0',
                borderRadius: 10,
                padding: '12px 16px',
                marginBottom: 12,
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                  marginBottom: 6,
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

            {/* Main Tabs Card */}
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
                      <span>
                        <PlayCircleOutlined /> 执行步骤（{selected.item.steps.length}）
                      </span>
                    ),
                    children: (
                      <div>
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
                              <span>{group.label}</span>
                              <span>{group.items.length} 步</span>
                            </div>

                            {/* Single bordered compact list — matching execution report density */}
                            <div
                              style={{
                                border: '1px solid #e6eaf0',
                                borderRadius: 8,
                                overflow: 'hidden',
                                background: '#fff',
                              }}
                            >
                              {group.items.map(({ step, seq }, idx) => {
                                const style = classifyStep(step, nodeMap)
                                const nodeDef = nodeMap[step.action]
                                const params = parseDetailParams(step.detail)
                                const hasExpectedTarget =
                                  step.detail && step.detail.includes('预期目标:')
                                const cleanTitle =
                                  style.kind === 'aiAct' || style.kind === 'aiAssert'
                                    ? step.detail || step.title.replace(/^ai\w+:\s*/, '')
                                    : nodeDef
                                      ? nodeDef.title
                                      : step.title

                                return (
                                  <div
                                    key={seq}
                                    style={{
                                      display: 'flex',
                                      alignItems: 'flex-start',
                                      gap: 10,
                                      padding: '8px 12px',
                                      borderBottom:
                                        idx === group.items.length - 1
                                          ? 'none'
                                          : '1px solid #f1f5f9',
                                    }}
                                  >
                                    {/* Compact step index */}
                                    <span
                                      style={{
                                        width: 20,
                                        height: 20,
                                        marginTop: 1,
                                        borderRadius: 99,
                                        background: '#f1f5f9',
                                        color: '#475569',
                                        fontSize: 11,
                                        fontWeight: 600,
                                        display: 'inline-grid',
                                        placeItems: 'center',
                                        flex: '0 0 20px',
                                      }}
                                    >
                                      {seq}
                                    </span>

                                    {/* Compact step body */}
                                    <div style={{ flex: 1, minWidth: 0 }}>
                                      <div
                                        style={{
                                          display: 'flex',
                                          alignItems: 'center',
                                          gap: 6,
                                          flexWrap: 'wrap',
                                          lineHeight: 1.45,
                                        }}
                                      >
                                        {style.label && (
                                          <span
                                            style={{
                                              fontSize: 11,
                                              fontWeight: 600,
                                              padding: '0 6px',
                                              borderRadius: 4,
                                              background: style.bg,
                                              color: style.color,
                                              border: `1px solid ${style.border}`,
                                            }}
                                          >
                                            {style.label}
                                          </span>
                                        )}
                                        {style.kind === 'node' && (
                                          <code
                                            style={{
                                              fontSize: 11.5,
                                              padding: '0 5px',
                                              borderRadius: 4,
                                              background: '#f1f5f9',
                                              color: '#334155',
                                            }}
                                          >
                                            {step.action}
                                          </code>
                                        )}
                                        <span style={{ fontSize: 13.5, fontWeight: 550, color: '#0f172a' }}>
                                          {cleanTitle}
                                        </span>
                                        {params.map((p, i) => (
                                          <span
                                            key={i}
                                            style={{
                                              fontSize: 11.5,
                                              padding: '0 6px',
                                              borderRadius: 4,
                                              background: '#f8fafc',
                                              border: '1px solid #e2e8f0',
                                              color: '#334155',
                                            }}
                                          >
                                            <span style={{ color: '#64748b' }}>{p.k}=</span>
                                            <strong>{p.v}</strong>
                                          </span>
                                        ))}
                                        {hasExpectedTarget && (
                                          <span
                                            style={{
                                              fontSize: 11.5,
                                              padding: '0 6px',
                                              borderRadius: 4,
                                              background: '#fffbe6',
                                              border: '1px solid #ffe58f',
                                              color: '#ad6800',
                                            }}
                                          >
                                            {step.detail}
                                          </span>
                                        )}
                                      </div>

                                      {nodeDef?.description && (
                                        <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
                                          {nodeDef.description}
                                        </div>
                                      )}
                                    </div>

                                    {/* Right-aligned line link */}
                                    {step.line && (
                                      <Tooltip title="定位到原始脚本对应行">
                                        <a
                                          style={{
                                            fontSize: 12,
                                            color: '#94a3b8',
                                            flex: '0 0 auto',
                                            fontFamily: 'ui-monospace, Menlo, monospace',
                                          }}
                                          onClick={() => jumpToLine(step.line)}
                                        >
                                          L{step.line}
                                        </a>
                                      </Tooltip>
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

                        {/* Clean Light-Theme Code Viewer (matching Execution Report style) */}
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
