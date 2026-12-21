import { useEffect, useMemo, useState } from 'react'
import {
  Alert, Button, Checkbox, Col, Drawer, Form, Input, InputNumber, Modal, Popconfirm,
  Radio, Row, Segmented, Select, Space, Table, Tag, Tooltip, Typography, message,
} from 'antd'
import {
  CodeOutlined, CopyOutlined, EyeInvisibleOutlined, EyeOutlined, KeyOutlined, LockOutlined,
  PlusOutlined, ReloadOutlined, SearchOutlined,
} from '@ant-design/icons'
import { configClient } from '../api/configuration'
import type { ConfigClient, GitlabBinding, Grant, Scope, Variable, Visibility } from '../api/configuration'
import type { Project } from '../types'

const labels: Record<Visibility, string> = {
  visible: '可见', masked: '掩码', masked_and_hidden: '掩码并隐藏',
}
const envPattern = /^[A-Za-z0-9_][A-Za-z0-9_./-]{0,63}$/
const commonEnvs = ['dev', 'test', 'staging', 'pre-prod', 'prod']
const errorText = (err: unknown) => err instanceof Error ? err.message : '操作失败，请重试'

function ConnectionGuide({ project, env = 'staging' }: { project: Project; env?: string }) {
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
      <Button type="link" icon={<CodeOutlined />} onClick={() => setOpen(true)}>接入与同步</Button>
      <Modal title={`接入与同步 · ${project.name}`} open={open} footer={null} onCancel={() => setOpen(false)} width={600}>
        <Typography.Paragraph>
          安装接入 Skill 中的 tp 命令行工具，在目标仓库中设置项目和环境。示例使用 {env}，请核对平台地址和目标环境。
        </Typography.Paragraph>
        {code(setup)}
        <Typography.Title level={5}>双向同步 .env</Typography.Title>
        <Typography.Paragraph>
          从“访问令牌”签发同步令牌，替换下方的令牌文件路径。核对预览的键名后，运行 tp sync 完成同步。隐藏值和受保护值无法拉取。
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

export function VariablePanel({ project }: { project: Project }) {
  const [session, setSession] = useState<{ client: ConfigClient; rows: Variable[] }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (session) {
    return <Variables project={project} client={session.client} initial={session.rows} lock={() => setSession(undefined)} />
  }
  return (
    <div style={{ maxWidth: 520, margin: '48px auto 64px' }}>
      <Typography.Title level={4}><LockOutlined /> 变量管理</Typography.Title>
      <Typography.Paragraph type="secondary">
        管理全平台和「{project.name}」的环境变量。管理令牌仅在当前标签页使用，离开后自动锁定。
      </Typography.Paragraph>
      <Form layout="vertical" onFinish={async ({ token }) => {
        setBusy(true)
        try {
          const client = configClient(project.id, token.trim())
          const { variables } = await client.list()
          setSession({ client, rows: variables })
        } catch (err) {
          setError(errorText(err))
        } finally {
          setBusy(false)
        }
      }}>
        <Space.Compact block>
          <Form.Item name="token" noStyle rules={[{ required: true, whitespace: true }]}>
            <Input.Password placeholder="输入管理令牌" autoComplete="off" visibilityToggle={false} />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>解锁</Button>
        </Space.Compact>
      </Form>
      {error && <Alert type="error" showIcon title={error} style={{ marginTop: 12 }} />}
      <div style={{ marginTop: 12, textAlign: 'center' }}><ConnectionGuide project={project} /></div>
    </div>
  )
}

interface PanelProps {
  project: Project
  client: ConfigClient
  initial: Variable[]
  lock: () => void
}

function Variables({ project, client, initial, lock }: PanelProps) {
  const [rows, setRows] = useState(initial)
  const [scope, setScope] = useState<Scope | 'all'>('all')
  const [env, setEnv] = useState<string>()
  const [keyword, setKeyword] = useState('')
  const [editing, setEditing] = useState<Variable | 'new'>()
  const [showTokens, setShowTokens] = useState(false)
  const [revealed, setRevealed] = useState<{ id: string; value: string }>()
  const envOptions = useMemo(() => Array.from(new Set([...commonEnvs, ...rows.flatMap(r => r.environments)]))
    .filter(v => v !== '*').map(value => ({ value })), [rows])
  const filtered = rows.filter(r => (scope === 'all' || r.scope === scope)
    && (!env || r.environments.includes('*') || r.environments.includes(env))
    && (r.var_key + ' ' + r.description).toLowerCase().includes(keyword.trim().toLowerCase()))
  const refresh = async () => {
    setRevealed(undefined)
    try { setRows((await client.list()).variables) }
    catch (err) { message.error(errorText(err)) }
  }
  useEffect(() => {
    if (!revealed) return
    const timer = window.setTimeout(() => setRevealed(undefined), 15000)
    return () => window.clearTimeout(timer)
  }, [revealed])

  return (
    <>
      <Row justify="space-between" align="middle" gutter={[12, 12]} style={{ marginBottom: 14 }}>
        <Col>
          <Space wrap>
            <Segmented<Scope | 'all'> value={scope} onChange={setScope} options={[
              { label: '全部', value: 'all' }, { label: '全平台', value: 'global' }, { label: '单项目', value: 'project' },
            ]} />
            <Select allowClear showSearch placeholder="全部环境" style={{ width: 145 }} options={envOptions}
              value={env} onChange={setEnv} />
            <Input allowClear prefix={<SearchOutlined />} placeholder="搜索变量名或说明" style={{ width: 184 }}
              value={keyword} onChange={e => setKeyword(e.target.value)} />
          </Space>
        </Col>
        <Col>
          <Space wrap>
            <Button icon={<ReloadOutlined />} aria-label="刷新" onClick={refresh} />
            <Button icon={<LockOutlined />} onClick={lock}>锁定</Button>
            <Button icon={<KeyOutlined />} onClick={() => setShowTokens(true)}>访问令牌</Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing('new')}>新增变量</Button>
          </Space>
        </Col>
      </Row>
      <Typography.Paragraph type="secondary">
        共 {filtered.length} 条 · 项目配置优先于全平台配置，同层级中指定环境优先。
        <ConnectionGuide project={project} env={env} />
      </Typography.Paragraph>
      <Table<Variable> size="middle" rowKey="id" dataSource={filtered} scroll={{ x: 920 }}
        locale={{ emptyText: '暂无匹配的变量' }} pagination={{ pageSize: 12, hideOnSinglePage: true }}
        columns={[
          { title: '变量名 / 说明', width: 230, render: (_, r) => (
            <div style={{ overflowWrap: 'anywhere' }}>
              <Typography.Text code copyable>{r.var_key}</Typography.Text>
              {r.description && <div><Typography.Text type="secondary">{r.description}</Typography.Text></div>}
            </div>
          ) },
          { title: '层级 / 环境', width: 180, render: (_, r) => (
            <Space orientation="vertical" size={4}>
              <Typography.Text>{r.scope === 'global' ? '全平台' : '单项目'}</Typography.Text>
              <Space size={[0, 3]} wrap>{r.environments.map(e =>
                <Tag key={e} color={e === '*' ? 'default' : 'blue'}>{e === '*' ? '全部环境' : e}</Tag>)}</Space>
            </Space>
          ) },
          { title: '变量值', width: 210, render: (_, r) => {
            if (!r.configured) return <Tag color="error">待填写</Tag>
            const showing = revealed?.id === r.id
            const value = r.visibility === 'visible' ? r.value : showing ? revealed.value : '••••••••'
            return (
              <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                <Typography.Text style={{ maxWidth: 142 }} ellipsis={{ tooltip: value }}>{value || '（空字符串）'}</Typography.Text>
                {r.visibility === 'masked' && (
                  <Tooltip title={showing ? '隐藏' : '查看 15 秒'}>
                    <Button size="small" type="text" aria-label={showing ? '隐藏' : '查看 15 秒'}
                      icon={showing ? <EyeInvisibleOutlined /> : <EyeOutlined />}
                      onClick={async () => {
                        if (showing) return setRevealed(undefined)
                        try { setRevealed({ id: r.id, value: (await client.reveal(r)).value }) }
                        catch (err) { message.error(errorText(err)) }
                      }} />
                  </Tooltip>
                )}
              </div>
            )
          } },
          { title: '可见性 / 属性', render: (_, r) => (
            <Space size={[0, 4]} wrap>
              <Tag color={r.visibility === 'visible' ? 'default' : 'gold'}>{labels[r.visibility]}</Tag>
              {r.variable_type === 'file' && <Tag>文件</Tag>}
              {r.protected && <Tag color="purple">受保护</Tag>}
              {r.expand && <Tag>展开引用</Tag>}
              {r.required && <Tag color="blue">必填</Tag>}
            </Space>
          ) },
          { title: '操作', width: 120, fixed: 'end', render: (_, r) => (
            <Space>
              <Button type="link" size="small" onClick={() => { setRevealed(undefined); setEditing(r) }}>编辑</Button>
              <Popconfirm title={`删除 ${r.var_key}？`}
                description={r.scope === 'global' ? '将影响所有继承该配置的项目。' : '删除后可能重新继承全平台配置。'}
                onConfirm={async () => {
                  try { await client.remove(r); await refresh() } catch (err) { message.error(errorText(err)) }
                }}>
                <Button type="link" size="small" danger>删除</Button>
              </Popconfirm>
            </Space>
          ) },
        ]} />
      {editing && <VariableEditor row={editing === 'new' ? undefined : editing}
        initialScope={scope === 'global' ? 'global' : 'project'} env={env} options={envOptions}
        close={() => setEditing(undefined)} save={async data => {
          await client.save(data)
          setEditing(undefined)
          message.success('变量已保存')
          await refresh()
        }} />}
      {showTokens && <TokenDrawer client={client} project={project} close={() => setShowTokens(false)} />}
    </>
  )
}

interface EditorProps {
  row?: Variable
  initialScope: Scope
  env?: string
  options: { value: string }[]
  close: () => void
  save: (data: object) => Promise<void>
}

function VariableEditor({ row, initialScope, env, options, close, save }: EditorProps) {
  const [form] = Form.useForm()
  const visibility = Form.useWatch('visibility', form) as Visibility
  const all = Form.useWatch('all', form)
  const scope = Form.useWatch('scope', form)
  const required = Form.useWatch('required', form)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const initial = {
    scope: row?.scope ?? initialScope, var_key: row?.var_key, variable_type: row?.variable_type ?? 'env_var',
    visibility: row?.visibility ?? 'masked', protected: row?.protected ?? false, required: row?.required ?? false,
    expand: row?.expand ?? false, description: row?.description ?? '', value: row?.value ?? undefined,
    all: row ? row.environments.includes('*') : !env,
    environments: row ? row.environments.filter(e => e !== '*') : env ? [env] : [],
  }
  return (
    <Modal open width={610} title={row ? '编辑变量' : '新增变量'} onCancel={close}
      onOk={form.submit} confirmLoading={saving} okText="保存" mask={{ closable: false }}>
      <Form form={form} layout="vertical" initialValues={initial} onFinish={async fields => {
        setSaving(true)
        const { all, ...data } = fields
        if (all) data.environments = ['*']
        if (row) Object.assign(data, { id: row.id, revision: row.revision })
        if (!data.value && (data.visibility !== 'visible' || !row?.configured && data.required)) delete data.value
        if (data.visibility !== 'visible') data.expand = false
        try { await save(data) } catch (err) { setError(errorText(err)) } finally { setSaving(false) }
      }}>
        <Row gutter={16}>
          <Col span={12}>
            <Form.Item name="scope" label="生效层级">
              <Radio.Group disabled={!!row} optionType="button" options={[
                { value: 'project', label: '单项目' }, { value: 'global', label: '全平台' },
              ]} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="variable_type" label="类型">
              <Select options={[{ value: 'env_var', label: '变量 · Variable' }, { value: 'file', label: '文件 · File' }]} />
            </Form.Item>
          </Col>
        </Row>
        {scope === 'global' && <Alert type="warning" showIcon title="保存后将影响所有继承该配置的项目" style={{ marginBottom: 12 }} />}
        <Form.Item name="all" label="环境范围" style={{ marginBottom: all ? 20 : 8 }}>
          <Radio.Group options={[{ label: '全部环境共用', value: true }, { label: '指定环境', value: false }]} />
        </Form.Item>
        {!all && <Form.Item name="environments" extra="可输入自定义环境。选择多个环境共用此值，分别维护时请按环境各建一条。"
          rules={[{ validator: (_, list: string[]) => list?.length && list.every(e => envPattern.test(e))
            ? Promise.resolve() : Promise.reject(new Error('请填写有效的环境名')) }]}>
          <Select mode="tags" tokenSeparators={[',']} options={options} placeholder="选择或输入环境名" />
        </Form.Item>}
        <Form.Item name="var_key" label="变量名" rules={[
          { required: true }, { pattern: /^[A-Za-z_][A-Za-z0-9_]{0,127}$/, message: '仅允许字母、数字、下划线，且不能以数字开头' },
        ]}>
          <Input disabled={!!row} placeholder="例如 API_BASE_URL" autoComplete="off" />
        </Form.Item>
        <Form.Item name="visibility" label="可见性" extra={visibility === 'masked_and_hidden'
          ? '保存后无法在页面或 .env 拉取中查看，只能在授权运行时使用。' : undefined}>
          <Radio.Group options={(Object.keys(labels) as Visibility[]).map(value => ({
            label: labels[value], value,
            disabled: !!row && (row.visibility === 'masked_and_hidden') !== (value === 'masked_and_hidden'),
          }))} />
        </Form.Item>
        <Form.Item name="value" label="变量值" extra={visibility !== 'visible' ? '掩码值至少 8 个字符，不含空白。' : undefined}>
          {visibility === 'visible'
            ? <Input.TextArea rows={3} maxLength={10000} autoComplete="off" placeholder={required ? '可留空，稍后补充必填值' : '请输入变量值'} />
            : <Input.Password autoComplete="new-password" visibilityToggle={false} maxLength={10000}
              placeholder={row?.configured ? '留空保留当前值' : required ? '可留空，稍后补充必填值' : '请输入变量值'} />}
        </Form.Item>
        <Space wrap>
          <Form.Item name="protected" valuePropName="checked"><Checkbox>受保护</Checkbox></Form.Item>
          <Form.Item name="expand" valuePropName="checked"><Checkbox disabled={visibility !== 'visible'}>展开变量引用</Checkbox></Form.Item>
          <Form.Item name="required" valuePropName="checked"><Checkbox>运行时必填</Checkbox></Form.Item>
        </Space>
        <Form.Item name="description" label="说明">
          <Input maxLength={300} placeholder="用途、负责人或轮换周期，请勿填写敏感信息" />
        </Form.Item>
        {error && <Alert type="error" showIcon title={error} />}
      </Form>
    </Modal>
  )
}

function TokenDrawer({ client, project, close }: { client: ConfigClient; project: Project; close: () => void }) {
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
    <Drawer open size={620} title={`访问令牌 · ${project.name}`} onClose={close}>
      <Typography.Paragraph copyable={{ text: project.id }}>项目 ID　{project.id}</Typography.Paragraph>
      <Typography.Title level={5}>GitLab CI 作业授权</Typography.Title>
      <Typography.Paragraph type="secondary">
        使用 GitLab ID token 校验项目、环境和分支。请先在服务端配置 GitLab 签发地址。
      </Typography.Paragraph>
      <Form form={gitlabForm} layout="vertical" initialValues={{ protected_only: true }}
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
              <Input placeholder="与 CI 环境名一致" />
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
          <Col>#{b.gitlab_id} · {b.env_name}　<Tag>{b.protected_only ? '仅受保护引用' : '全部引用'}</Tag></Col>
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
        <Form layout="vertical" form={form} initialValues={{ purpose: 'sync', days: 30, protected: false }}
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
            ? '仅读取指定环境的合并结果，包含隐藏值。仅发给可信容器，GitLab CI 推荐使用 ID token。'
            : '允许同步项目 .env，无法拉取受保护值或隐藏值。输入 * 可维护全部环境共用项。'}>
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
                <Input placeholder="staging" />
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
            <>{r.purpose === 'runtime' ? '运行' : '同步'} · {r.env_name} {r.protected && <Tag color="purple">受保护</Tag>}</>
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
