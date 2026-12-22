import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert, AutoComplete, Button, Checkbox, Col, Drawer, Dropdown, Form, Input, InputNumber, Modal,
  Popconfirm, Radio, Row, Select, Space, Spin, Table, Tag, Tooltip, Typography, message,
} from 'antd'
import {
  CodeOutlined, CopyOutlined, DownOutlined, EyeInvisibleOutlined, EyeOutlined,
  KeyOutlined, LockOutlined, PlusOutlined, ReloadOutlined, SearchOutlined, UpOutlined,
} from '@ant-design/icons'
import { configClient } from '../api/configuration'
import type { ConfigClient, ConfigPermissions, GitlabBinding, Grant, Scope, Variable } from '../api/configuration'
import type { Project } from '../types'
import { VariableEditor } from './VariableEditor'
import { environmentOptions, environmentSummary, filterVariables, variablesForEnvironment } from './variableView'
import type { Environments, VariableMatch } from './variableView'
import './VariablePanel.css'

const envPattern = /^[A-Za-z0-9_][A-Za-z0-9_./-]{0,63}$/
const errorText = (err: unknown) => err instanceof Error ? err.message : '操作失败，请重试'

function ConnectionGuide({ project, env, onOpen }: { project: Project; env: string; onOpen: () => void }) {
  const [open, setOpen] = useState(false)
  const setup = [
    `export TP_URL=${window.location.origin}`,
    `export TP_PROJECT_ID=${project.id}`,
    `export TP_ENV=${env}`,
  ].join('\n')
  const sync = 'export TP_TOKEN_FILE=/run/secrets/testhub-sync\ntp sync --dry-run'
  const start = 'export TP_TOKEN_FILE=/run/secrets/testhub-runtime\ntp run -- python -m app'
  const code = (text: string) => (
    <Typography.Paragraph copyable={{ text }} style={{ whiteSpace: 'pre-wrap', fontFamily: 'monospace',
      fontSize: 13, background: '#f5f7fa', borderRadius: 6, padding: 12 }}>{text}</Typography.Paragraph>
  )
  return (
    <>
      <Button type="text" icon={<CodeOutlined />} onClick={() => { onOpen(); setOpen(true) }}>接入与同步</Button>
      <Modal title={`接入与同步 · ${project.name}`} open={open} footer={null} onCancel={() => setOpen(false)} width={600}>
        <Typography.Paragraph>
          安装接入 Skill 中的 tp 命令行工具，在目标仓库中设置项目和环境。示例使用 {env}，请核对平台地址和目标环境。
        </Typography.Paragraph>
        {code(setup)}
        <Typography.Title level={5}>双向同步 .env</Typography.Title>
        <Typography.Paragraph>
          从“访问令牌”签发同步令牌，替换下方的令牌文件路径。核对预览的键名后，运行 tp sync 完成同步。不能下载设为“保存后不可查看”或仅限受保护分支使用的值。
        </Typography.Paragraph>
        {code(sync)}
        <Typography.Title level={5}>启动容器进程</Typography.Title>
        <Typography.Paragraph>
          使用单独的运行令牌，替换应用启动命令。每次启动都会拉取最新配置。
          GitLab CI 可直接使用授权作业的 ID token 作为 TP_TOKEN，此时请移除 TP_TOKEN_FILE。
        </Typography.Paragraph>
        {code(start)}
      </Modal>
    </>
  )
}

function VariableRules({ row }: { row: Variable }) {
  if (row.variable_type === 'env_var' && !row.protected && !row.required && !row.expand) {
    return <span className="variable-muted">—</span>
  }
  return (
    <div className="variable-tags">
      {row.variable_type === 'file' && <Tag>文件</Tag>}
      {row.protected && <Tooltip title="仅受保护的分支、标签和已授权的容器可以读取">
        <Tag icon={<LockOutlined />}>限制读取</Tag>
      </Tooltip>}
      {row.required && <Tag>运行前必填</Tag>}
      {row.expand && <Tag>引用其他变量</Tag>}
    </div>
  )
}

export function VariablePanel({ project }: { project: Project }) {
  const client = useMemo(() => configClient(project.id), [project.id])
  const [rows, setRows] = useState<Variable[]>([])
  const [permissions, setPermissions] = useState<ConfigPermissions>()
  const [error, setError] = useState('')
  const latestRequest = useRef(0)
  const [scope, setScope] = useState<Scope | 'all'>('all')
  const [selectedEnv, setSelectedEnv] = useState<string>()
  const [keyword, setKeyword] = useState('')
  const [expandedId, setExpandedId] = useState<string>()
  const [editing, setEditing] = useState<Variable | 'new'>()
  const [showTokens, setShowTokens] = useState(false)
  const [revealed, setRevealed] = useState<{ id: string; value: string }>()
  const revealRequest = useRef(0)
  const environments = useMemo(() => environmentOptions(rows), [rows])
  const env = environments.options.find(option => option.value === selectedEnv)?.value ?? environments.defaultEnv
  const envLabel = environments.labelFor(env)
  const primary = useMemo(() => environments.primary.map(option => ({
    ...option, matches: variablesForEnvironment(rows, option.value),
  })), [environments, rows])
  const customEnv = environments.other.find(option => option.value === env)
  const matches = primary.find(option => option.value === env)?.matches ?? variablesForEnvironment(rows, env)
  const filtered = filterVariables(matches, scope, keyword)
  const hideValue = useCallback(() => {
    ++revealRequest.current
    setRevealed(undefined)
  }, [])
  const resetView = useCallback(() => {
    hideValue()
    setExpandedId(undefined)
  }, [hideValue])
  const switchEnvironment = (value: string) => {
    resetView()
    setSelectedEnv(value)
  }
  const refresh = useCallback(async () => {
    const requestId = ++latestRequest.current
    resetView()
    setError('')
    try {
      const result = await client.list()
      if (requestId !== latestRequest.current) return
      setRows(result.variables)
      setPermissions(result.permissions)
    } catch (err) {
      if (requestId !== latestRequest.current) return
      setRows([])
      setPermissions(undefined)
      setError(errorText(err))
    }
  }, [client, resetView])
  useEffect(() => {
    void refresh()
    return () => { latestRequest.current++; revealRequest.current++ }
  }, [refresh])
  useEffect(() => {
    if (!revealed) return
    const timer = window.setTimeout(hideValue, 15000)
    return () => window.clearTimeout(timer)
  }, [revealed, hideValue])

  if (error) return (
    <Alert type="error" showIcon title={error}
      action={<Button size="small" onClick={refresh}>重试</Button>} />
  )
  if (!permissions) return <div style={{ padding: 48, textAlign: 'center' }}><Spin /></div>
  const canEdit = (s: Scope) => s === 'global' ? permissions.write_global : permissions.write_project
  const canReveal = (s: Scope) => s === 'global' ? permissions.reveal_global : permissions.reveal_project
  const allowCreate = scope === 'all' ? canEdit('global') || canEdit('project') : canEdit(scope)
  const initialScope: Scope = scope === 'global' || !canEdit('project') ? 'global' : 'project'
  const edit = (variable: Variable | 'new') => {
    hideValue()
    setEditing(variable)
  }
  const renderValue = (row: Variable) => {
    if (!row.configured) return <Tag color="warning">待填写</Tag>
    if (row.visibility === 'visible') return (
      <Typography.Text className="variable-mono variable-value" ellipsis={{ tooltip: row.value }}>
        {row.value || '（空字符串）'}
      </Typography.Text>
    )
    const showing = revealed?.id === row.id
    const action = showing ? '立即隐藏' : '查看 15 秒'
    return (
      <div className="variable-secret">
        {showing
          ? <span className="variable-mono">{revealed.value}</span>
          : <span className="variable-dots" aria-label="值已隐藏">••••••••</span>}
        {row.visibility === 'masked' && canReveal(row.scope) ? (
          <Tooltip title={action}>
            <Button size="small" type="text" aria-label={action}
              icon={showing ? <EyeInvisibleOutlined /> : <EyeOutlined />}
              onClick={async () => {
                hideValue()
                if (showing) return
                const requestId = revealRequest.current
                try {
                  const { value } = await client.reveal(row)
                  if (requestId === revealRequest.current) setRevealed({ id: row.id, value })
                } catch (err) {
                  if (requestId === revealRequest.current) message.error(errorText(err))
                }
              }} />
          </Tooltip>
        ) : <span className="variable-muted"><LockOutlined /> {row.visibility === 'masked_and_hidden' ? '不可查看' : '无查看权限'}</span>}
      </div>
    )
  }
  const renderActions = (row: Variable) => !canEdit(row.scope)
    ? <span className="variable-muted">只读</span> : (
    <Space size={4}>
      <Button type="link" size="small" onClick={() => edit(row)}>编辑</Button>
      <Popconfirm title={'删除 ' + row.var_key + '？'}
        description={<div className="variable-delete-hint">
          {row.scope === 'global' ? '影响所有使用此配置的项目' : '影响当前项目'}，{environmentSummary(row.environments, environments)}。
          删除后可能改用其他同名配置。
        </div>}
        okText="删除" okButtonProps={{ danger: true }} onConfirm={async () => {
          try { await client.remove(row); await refresh() } catch (err) { message.error(errorText(err)) }
        }}>
        <Button type="link" size="small" danger>删除</Button>
      </Popconfirm>
    </Space>
  )
  const renderScope = (row: Variable) => (
    <div>
      {row.scope === 'global' ? '所有项目' : '当前项目'}
      <div className="variable-muted">{environmentSummary(row.environments, environments)}</div>
    </div>
  )
  const filtering = !!keyword.trim() || scope !== 'all'
  const otherWithData = primary.find(option => option.matches.length > 0)
  return (
    <div className="variable-panel">
      <div className="variable-toolbar">
        <div className="variable-environments" role="group" aria-label="查看环境">
          {primary.map(option => (
            <button key={option.value} type="button" title={option.value} aria-label={option.label}
              aria-pressed={env === option.value} onClick={() => switchEnvironment(option.value)}>
              {option.label}<span>{option.matches.length}</span>
            </button>
          ))}
          {environments.other.length > 0 && (
            <Dropdown trigger={['click']} menu={{
              selectable: true, selectedKeys: [env],
              items: environments.other.map(option => ({ key: option.value, label: option.label })),
              onClick: ({ key }) => switchEnvironment(key),
            }}>
              <button type="button" aria-pressed={!!customEnv} className="variable-other">
                {customEnv?.label ?? '其他环境'} <DownOutlined />
              </button>
            </Dropdown>
          )}
        </div>
        <Space wrap size={8}>
          <ConnectionGuide project={project} env={env} onOpen={hideValue} />
          {permissions.manage_access && (
            <Button icon={<KeyOutlined />} onClick={() => { hideValue(); setShowTokens(true) }}>访问令牌</Button>
          )}
          {allowCreate && (
            <Button type="primary" icon={<PlusOutlined />} onClick={() => edit('new')}>新增变量</Button>
          )}
        </Space>
      </div>
      <div className="variable-list">
        <div className="variable-toolbar variable-list-tools">
          <h3>{envLabel} 环境<span className="variable-muted">{filtered.length} 个变量</span></h3>
          <Space wrap size={8}>
            <Input allowClear prefix={<SearchOutlined />} placeholder="搜索变量名或说明" className="variable-search"
              value={keyword} onChange={e => { resetView(); setKeyword(e.target.value) }} />
            <Select<Scope | 'all'> aria-label="按来源筛选" className="variable-source" value={scope}
              onChange={value => { resetView(); setScope(value) }} options={[
                { label: '全部来源', value: 'all' }, { label: '当前项目', value: 'project' }, { label: '所有项目共享', value: 'global' },
              ]} />
            <Tooltip title="刷新"><Button icon={<ReloadOutlined />} aria-label="刷新" onClick={refresh} /></Tooltip>
          </Space>
        </div>
        <Table<VariableMatch> key={env} size="middle" rowKey={match => match.active.id} dataSource={filtered}
          tableLayout="fixed" scroll={filtered.length ? { x: 805 } : undefined}
          showHeader={filtered.length > 0} pagination={{ pageSize: 12, hideOnSinglePage: true }}
          onChange={resetView}
          locale={{ emptyText: (
            <div className="variable-empty">
              <span className="variable-empty-icon">{filtering ? <SearchOutlined /> : <CodeOutlined />}</span>
              <strong>{filtering ? '没有匹配的变量' : envLabel + ' 环境还没有变量'}</strong>
              {filtering ? (
                <Button type="link" onClick={() => { resetView(); setScope('all'); setKeyword('') }}>清除筛选</Button>
              ) : (
                <>
                  <div>这里会显示为 {envLabel} 设置的变量，以及多个环境共用的变量。</div>
                  {otherWithData && <Button type="link" onClick={() => switchEnvironment(otherWithData.value)}>
                    查看 {otherWithData.label} 的 {otherWithData.matches.length} 个变量
                  </Button>}
                </>
              )}
            </div>
          ) }}
          expandable={{
            showExpandColumn: false, expandedRowKeys: expandedId ? [expandedId] : [],
            rowExpandable: match => match.overridden.length > 0,
            expandedRowRender: ({ overridden }) => (
              <div className="variable-overrides">
                <div className="variable-muted">下列配置优先级较低。项目配置优先于平台共享配置，同一项目内指定环境的值优先。</div>
                {overridden.map(row => (
                  <div key={row.id} className="variable-override">
                    {renderScope(row)}
                    {renderValue(row)}
                    <VariableRules row={row} />
                    {renderActions(row)}
                  </div>
                ))}
              </div>
            ),
          }}
          columns={[
            { title: '变量名', width: '26%', render: (_, { active, overridden }) => (
              <div className="variable-name">
                <Typography.Text className="variable-mono" strong copyable>{active.var_key}</Typography.Text>
                {active.description && <div className="variable-muted">{active.description}</div>}
                {overridden.length > 0 && (
                  <Button className="variable-more" type="link" size="small" aria-expanded={expandedId === active.id}
                    onClick={() => { hideValue(); setExpandedId(expandedId === active.id ? undefined : active.id) }}>
                    {expandedId === active.id ? <UpOutlined /> : <DownOutlined />}其他同名配置（{overridden.length}）
                  </Button>
                )}
              </div>
            ) },
            { title: '变量值', width: '26%', render: (_, { active }) => renderValue(active) },
            { title: '适用范围', width: '19%', render: (_, { active }) => renderScope(active) },
            { title: '使用规则', render: (_, { active }) => <VariableRules row={active} /> },
            { title: '操作', width: 120, fixed: 'end', render: (_, { active }) => renderActions(active) },
          ]} />
      </div>
      {editing && <VariableEditor row={editing === 'new' ? undefined : editing}
        initialScope={initialScope} env={env} environments={environments} permissions={permissions}
        close={() => setEditing(undefined)} save={async data => {
          await client.save(data)
          setEditing(undefined)
          message.success('变量已保存')
          await refresh()
        }} />}
      {showTokens && permissions.manage_access && <TokenDrawer client={client} project={project}
        env={env} environments={environments} close={() => setShowTokens(false)} />}
    </div>
  )
}

interface TokenDrawerProps {
  client: ConfigClient
  project: Project
  env: string
  environments: Environments
  close: () => void
}

function TokenDrawer({ client, project, env, environments, close }: TokenDrawerProps) {
  const options = environments.options.map(({ label, value }) => ({
    value, label: value === label ? value : label + '（' + value + '）',
  }))
  const [form] = Form.useForm()
  const purpose = Form.useWatch('purpose', form)
  const [rows, setRows] = useState<Grant[]>([])
  const [bindings, setBindings] = useState<GitlabBinding[]>([])
  const [gitlabForm] = Form.useForm()
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const refresh = async () => {
    try {
      const result = await client.tokens()
      setRows(result.tokens)
      setBindings(result.gitlab)
    } catch (err) { message.error(errorText(err)) }
  }
  useEffect(() => { void refresh() }, [])
  return (
    <Drawer open size="min(620px, 100vw)" title={`访问令牌 · ${project.name}`} onClose={close}>
      <Typography.Paragraph copyable={{ text: project.id }}>项目 ID　{project.id}</Typography.Paragraph>
      <Typography.Title level={5}>GitLab CI 作业授权</Typography.Title>
      <Typography.Paragraph type="secondary">
        使用 GitLab ID token 校验项目、环境和分支。请先在服务端配置 GitLab 签发地址。
      </Typography.Paragraph>
      <Form name="gitlab" form={gitlabForm} layout="vertical" initialValues={{ protected_only: true, env_name: env }}
        onFinish={async fields => {
          try {
            await client.bind(fields)
            gitlabForm.resetFields()
            await refresh()
          } catch (err) { message.error(errorText(err)) }
        }}>
        <Row gutter={12}>
          <Col span={12}>
            <Form.Item name="gitlab_id" label="GitLab 项目 ID" rules={[{ required: true, pattern: /^[1-9][0-9]{0,31}$/ }]}>
              <Input placeholder="GitLab 数字 ID" />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="env_name" label="环境" rules={[{ required: true, pattern: envPattern }]}>
              <AutoComplete options={options} placeholder="与 CI 环境名一致" />
            </Form.Item>
          </Col>
        </Row>
        <Row justify="space-between">
          <Form.Item name="protected_only" valuePropName="checked"><Checkbox>仅允许受保护分支或标签</Checkbox></Form.Item>
          <Button htmlType="submit">授权作业</Button>
        </Row>
      </Form>
      {bindings.map(b => (
        <Row key={b.gitlab_id + '/' + b.env_name} justify="space-between" align="middle">
          <Col>#{b.gitlab_id} · {b.env_name}　<Tag>{b.protected_only ? '仅受保护的分支和标签' : '所有分支和标签'}</Tag></Col>
          <Popconfirm title="撤销后该作业将不能取值，确认撤销？" onConfirm={async () => {
            try { await client.unbind(b); await refresh() } catch (err) { message.error(errorText(err)) }
          }}>
            <Button danger type="link" size="small">撤销</Button>
          </Popconfirm>
        </Row>
      ))}
      <Typography.Title level={5} style={{ marginTop: 24 }}>签发项目令牌</Typography.Title>
      {token ? (
        <Space orientation="vertical" style={{ width: '100%' }}>
          <Alert showIcon type="warning" title="令牌仅在本次签发时显示，请保存到密钥管理服务。" />
          <Space.Compact block>
            <Input.Password readOnly autoComplete="off" value={token} />
            <Button icon={<CopyOutlined />} onClick={async () => {
              try { await navigator.clipboard.writeText(token); message.success('令牌已复制') }
              catch { message.error('复制失败，请手动保存') }
            }}>复制</Button>
          </Space.Compact>
          <Button onClick={() => setToken('')}>已保存，关闭显示</Button>
        </Space>
      ) : (
        <Form name="grant" layout="vertical" form={form} initialValues={{ purpose: 'sync', env_name: env, days: 30, protected: false }}
          onFinish={async fields => {
            setBusy(true)
            try {
              const result = await client.issue({ ...fields, protected: fields.purpose === 'runtime' && !!fields.protected })
              setToken(result.token)
              form.resetFields()
              await refresh()
            } catch (err) { message.error(errorText(err)) } finally { setBusy(false) }
          }}>
          <Form.Item label="用途" name="purpose" extra={purpose === 'runtime'
            ? '可以读取该环境的变量，包括页面上不可查看的值。仅发给可信容器。'
            : '仅同步本项目的 .env。不能下载限制读取或保存后不可查看的值。'}>
            <Radio.Group options={[{ label: '.env 同步', value: 'sync' }, { label: '容器运行', value: 'runtime' }]} />
          </Form.Item>
          <Row gutter={12}>
            <Col span={10}>
              <Form.Item label="名称" name="name" rules={[{ required: true, whitespace: true }]}>
                <Input placeholder="设备或部署服务名称" maxLength={80} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item label="环境" name="env_name" rules={[{ required: true }, {
                validator: (_, v) => envPattern.test(v) || (purpose === 'sync' && v === '*')
                  ? Promise.resolve() : Promise.reject(new Error('请指定环境')),
              }]}>
                <AutoComplete placeholder="选择或输入环境名" options={purpose === 'sync'
                  ? [...options, { label: '所有环境共用（*）', value: '*' }] : options} />
              </Form.Item>
            </Col>
            <Col span={6}>
              <Form.Item label="有效天数" name="days" rules={[{ required: true }]}>
                <InputNumber min={1} max={365} precision={0} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>
          {purpose === 'runtime' && <Form.Item name="protected" valuePropName="checked">
            <Checkbox>允许此部署读取受保护变量</Checkbox>
          </Form.Item>}
          <Button type="primary" htmlType="submit" loading={busy}>签发令牌</Button>
        </Form>
      )}
      <Typography.Title level={5} style={{ marginTop: 24 }}>已签发的令牌</Typography.Title>
      <Table<Grant> rowKey="id" dataSource={rows} size="small" pagination={{ hideOnSinglePage: true }}
        columns={[
          { title: '名称', dataIndex: 'name', ellipsis: true },
          { title: '用途 / 环境', render: (_, r) => (
            <>{r.purpose === 'runtime' ? '运行' : '同步'} · {r.env_name} {r.protected && <Tag>可读取受保护的变量</Tag>}</>
          ) },
          { title: '到期时间', render: (_, r) => new Date(r.expires_at).toLocaleDateString() },
          { title: '', width: 62, render: (_, r) => (
            <Popconfirm title="撤销后立即失效，确认撤销？" onConfirm={async () => {
              try { await client.revoke(r.id); setToken(''); await refresh() } catch (err) { message.error(errorText(err)) }
            }}>
              <Button danger type="link" size="small">撤销</Button>
            </Popconfirm>
          ) },
        ]} />
    </Drawer>
  )
}
