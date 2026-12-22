import { useState } from 'react'
import { Alert, Button, Checkbox, Drawer, Form, Input, Radio, Select, Space } from 'antd'
import { LockOutlined } from '@ant-design/icons'
import type { ConfigPermissions, Scope, Variable, Visibility } from '../api/configuration'
import { environmentSummary, type Environments } from './variableView'

const displayModes: { value: Visibility; label: string; hint: string }[] = [
  { value: 'visible', label: '直接显示', hint: '打开列表就能看到，适合网址等普通配置。' },
  { value: 'masked', label: '点击后查看', hint: '默认用圆点遮住，有权限的人每次可以查看 15 秒。' },
  { value: 'masked_and_hidden', label: '保存后不可查看', hint: '适合密码和密钥。只能换新值，不能从页面或 .env 读回。' },
]

interface TargetPickerProps {
  environments: Environments
  value?: string[]
  onChange?: (next: string[]) => void
  id?: string
}

function TargetPicker({ environments, value = [], onChange, id }: TargetPickerProps) {
  const isPrimary = (env: string) => environments.primary.some(item => item.value === env)
  const custom = value.filter(env => !isPrimary(env))
  const [showMore, setShowMore] = useState(custom.length > 0)
  return (
    <div id={id}>
      <div className="variable-targets">
        {environments.primary.map(option => (
          <Checkbox key={option.value} checked={value.includes(option.value)}
            title={option.value} onChange={e => onChange?.(e.target.checked
              ? [...value, option.value] : value.filter(env => env !== option.value))}>
            {option.label}
          </Checkbox>
        ))}
        {!showMore && <Button type="link" size="small" onClick={() => setShowMore(true)}>其他环境</Button>}
      </div>
      {showMore && <Select mode="tags" className="variable-custom-targets"
        aria-label="其他环境" placeholder="选择或输入其他环境名" options={environments.other}
        value={custom} onChange={next => onChange?.([...new Set([...value.filter(isPrimary), ...next])])} />}
    </div>
  )
}

interface EditorProps {
  permissions: ConfigPermissions
  row?: Variable
  initialScope: Scope
  env: string
  environments: Environments
  close: () => void
  save: (data: object) => Promise<void>
}

export function VariableEditor({ row, initialScope, env, environments, close, save, permissions }: EditorProps) {
  const [form] = Form.useForm()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const initial = {
    scope: row?.scope ?? initialScope, var_key: row?.var_key, variable_type: row?.variable_type ?? 'env_var',
    visibility: row?.visibility ?? 'masked', protected: row?.protected ?? false, required: row?.required ?? false,
    expand: row?.expand ?? false, description: row?.description ?? '', value: row?.value ?? undefined,
    all: row?.environments.includes('*') ?? false,
    environments: row && !row.environments.includes('*') ? row.environments : [env],
  }
  const visibility: Visibility = Form.useWatch('visibility', form) ?? initial.visibility
  const all = Form.useWatch('all', form) ?? initial.all
  const targets: string[] = Form.useWatch('environments', form) ?? initial.environments
  const scope = Form.useWatch('scope', form) ?? initial.scope
  const required = Form.useWatch('required', form) ?? initial.required
  const type = Form.useWatch('variable_type', form) ?? initial.variable_type
  const direct = visibility === 'visible'
  const mustReplace = row?.visibility === 'masked' && direct
  const placeholder = mustReplace ? '改为直接显示时，请重新输入变量值'
    : row?.configured && row.visibility !== 'visible' ? '留空保留原值，输入新值即可替换'
    : required && !row?.configured ? '可以稍后填写，运行前须补齐' : '请输入变量值'

  return (
    <Drawer open size="min(540px, 100vw)" className="variable-editor" title={
      <div>{row ? '编辑变量' : '新增变量'}
        <div className="variable-hint">
          {scope === 'global' ? '所有项目' : '当前项目'} · {all ? '所有环境共用'
            : targets.length ? environmentSummary(targets, environments) : '请选择环境'}
        </div>
      </div>
    }
      mask={{ closable: false }} onClose={saving ? undefined : close} closable={!saving && { placement: 'end' }}
      footer={<>
        {error && <Alert type="error" showIcon title={error} />}
        <Space>
          <Button type="primary" loading={saving} onClick={form.submit}>保存变量</Button>
          <Button disabled={saving} onClick={close}>取消</Button>
        </Space>
      </>}>
      <Form form={form} layout="vertical" initialValues={initial} disabled={saving}
        scrollToFirstError={{ block: 'center' }}
        onValuesChange={changed => {
          setError('')
          if (changed.visibility === 'visible') {
            // Never move a freshly typed secret into a plaintext field.
            form.setFieldValue('value', row?.value ?? undefined)
          } else if (changed.visibility) {
            form.setFieldValue('expand', false)
          }
        }}
        onFinish={async fields => {
          setSaving(true)
          const { all, ...data } = fields
          if (all) data.environments = ['*']
          if (row) Object.assign(data, { id: row.id, revision: row.revision })
          if (!data.value && (data.visibility !== 'visible' || (!row?.configured && data.required))) delete data.value
          if (data.visibility !== 'visible') data.expand = false
          try { await save(data) }
          catch (err) { setError(err instanceof Error ? err.message : '保存失败，请重试') }
          finally { setSaving(false) }
        }}>
        <section>
          <div className="variable-key-type">
            <Form.Item name="var_key" label="变量名" rules={[
              { required: true, message: '请填写变量名' },
              { pattern: /^[A-Za-z_][A-Za-z0-9_]{0,127}$/, message: '请用字母、数字或下划线，首位不能是数字' },
            ]}>
              <Input disabled={!!row} autoFocus={!row} className="variable-mono" maxLength={128}
                placeholder="例如 API_BASE_URL" autoComplete="off" />
            </Form.Item>
            <Form.Item name="variable_type" label="类型">
              <Select options={[{ value: 'env_var', label: '环境变量' }, { value: 'file', label: '文件' }]} />
            </Form.Item>
          </div>
          <Form.Item name="visibility" label="保存后如何查看变量值？"
            extra={row && <><LockOutlined /> “保存后不可查看”只能在新增变量时设置。</>}>
            <Radio.Group className="variable-display-modes">
              {displayModes.map(mode => {
                const locked = row?.visibility === 'masked_and_hidden'
                if (locked && mode.value !== row.visibility) return null
                return (
                  <Radio key={mode.value} value={mode.value} disabled={locked || (!!row && mode.value === 'masked_and_hidden')}>
                    {mode.label}
                    <span className="variable-hint">{mode.hint}</span>
                  </Radio>
                )
              })}
            </Radio.Group>
          </Form.Item>
          <Form.Item name="value" validateTrigger="onBlur" label={type === 'file' ? '文件内容' : '变量值'}
            extra={<>
              {type === 'file' && <div>运行时写入临时文件，应用拿到文件路径。</div>}
              {!direct && '至少 8 个字符，不能包含空格、换行，也不能与变量名相同。'}
            </>}
            rules={[{ validator: async (_, value?: string) => {
              if (!value) {
                if (mustReplace) throw new Error('请重新输入要直接显示的值')
                const canKeep = row?.configured && (!direct || !required)
                const canFillLater = !row?.configured && required
                if (!canKeep && !canFillLater && !(direct && !required && value === '')) {
                  throw new Error('请填写变量值')
                }
                return
              }
              if (direct) return
              if (Array.from(value).length < 8) throw new Error('请至少输入 8 个字符')
              if (/\s/.test(value)) throw new Error('请去掉空格、换行等空白字符')
              if (value === form.getFieldValue('var_key')) throw new Error('变量值不能与变量名相同')
            } }]}>
            {direct
              ? <Input.TextArea rows={type === 'file' ? 4 : 2} maxLength={10000} autoComplete="off" placeholder={placeholder} />
              : <Input.Password autoComplete="new-password" visibilityToggle={false} maxLength={10000} placeholder={placeholder} />}
          </Form.Item>
          <Form.Item name="description" label="说明（选填）">
            <Input maxLength={300} placeholder="描述用途、负责人或更换周期，请勿填写密码" />
          </Form.Item>
        </section>
        <section>
          <Form.Item name="scope" label="哪些项目可以使用">
            <Radio.Group disabled={!!row} options={[
              { value: 'project', label: '仅当前项目', disabled: !permissions.write_project },
              { value: 'global', label: '所有项目', disabled: !permissions.write_global },
            ]} />
          </Form.Item>
          {scope === 'global' && <Alert type="warning" showIcon title="保存后，使用这条配置的所有项目都会受到影响。" />}
          <Form.Item name="all" label="适用环境" className="variable-target-mode">
            <Radio.Group options={[{ label: '选择环境', value: false }, { label: '所有环境共用', value: true }]} />
          </Form.Item>
          {!all && <Form.Item name="environments" className="variable-target-list"
            rules={[{ validator: async (_, list: string[]) => {
              if (!list?.length) throw new Error('请至少选择一个环境')
              if (list.length > 64 || !list.every(e => /^[A-Za-z0-9_][A-Za-z0-9_./-]{0,63}$/.test(e))) {
                throw new Error('最多选择 64 个环境，环境名限 1 至 64 位字母、数字、下划线、点、斜杠或短横线')
              }
            } }]}>
            <TargetPicker environments={environments} />
          </Form.Item>}
          <div className="variable-hint">
            {all ? '所有环境都会使用这个默认值，单独设置的环境除外。'
              : targets.length > 1 ? '选中的环境共用一个值。以后修改时，这些环境会一起更新。'
              : '可以多选。各环境的值不同时，请分别添加同名变量。'}
          </div>
        </section>
        <section className="variable-rules">
          <h3>使用规则</h3>
          <Form.Item name="protected" valuePropName="checked">
            <Checkbox>仅允许受保护的分支、标签和已授权的容器读取
              <span className="variable-hint">适合生产凭据。开启后不能通过 .env 同步。</span>
            </Checkbox>
          </Form.Item>
          <Form.Item name="required" valuePropName="checked">
            <Checkbox>运行前必须填写
              <span className="variable-hint">可以先保存变量名，缺少值时任务无法启动。</span>
            </Checkbox>
          </Form.Item>
          <Form.Item name="expand" valuePropName="checked">
            <Checkbox disabled={!direct}>允许引用其他变量
              <span className="variable-hint">{direct ? '运行时会把 $HOST 等引用替换为对应的值。' : '仅“直接显示”的变量可以使用此功能。'}</span>
            </Checkbox>
          </Form.Item>
        </section>
      </Form>
    </Drawer>
  )
}
