import React, { useEffect, useState } from 'react'
import {
  Button,
  Card,
  Form,
  Input,
  message,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd'
import {
  BranchesOutlined,
  EyeInvisibleOutlined,
  EyeOutlined,
  KeyOutlined,
  PlusOutlined,
} from '@ant-design/icons'
import { api } from '../api/client'
import type { Project, UiAutoRepo } from '../types'

interface Props {
  project?: Project
  onProjectCreated: (newProjectId: string) => void
}

interface EnvVarItem {
  id: string
  project_id: string
  env_name: string
  var_key: string
  var_value: string
  is_secret: boolean
  description: string
  updated_at: string
}

export const SettingsPage: React.FC<Props> = ({ project, onProjectCreated }) => {
  const [repos, setRepos] = useState<UiAutoRepo[]>([])
  const [envVars, setEnvVars] = useState<EnvVarItem[]>([])
  const [envFilter, setEnvFilter] = useState<string | undefined>()
  const [revealed, setRevealed] = useState<Record<string, boolean>>({})
  const [repoModal, setRepoModal] = useState(false)
  const [envModal, setEnvModal] = useState(false)
  const [projModal, setProjModal] = useState(false)
  const [repoForm] = Form.useForm()
  const [envForm] = Form.useForm()
  const [projForm] = Form.useForm()

  const load = async () => {
    if (!project?.id) return
    const [r, e] = await Promise.all([
      api.listUiRepos(project.id),
      api.listProjectEnvVars(project.id, envFilter),
    ])
    setRepos(r)
    setEnvVars(e)
  }

  useEffect(() => {
    load()
  }, [project?.id, envFilter])

  return (
    <div>
      {/* Current project space header */}
      <Card
        size="small"
        style={{ marginBottom: 16 }}
        styles={{ body: { display: 'flex', alignItems: 'center', justifyContent: 'space-between' } }}
      >
        <Space size={12}>
          <Typography.Text strong style={{ fontSize: 15 }}>
            当前项目空间：{project?.name || '-'}
          </Typography.Text>
          {project && <Tag color="blue">{project.project_key}</Tag>}
          {project?.description && (
            <Typography.Text type="secondary" style={{ fontSize: 13 }}>
              {project.description}
            </Typography.Text>
          )}
        </Space>
        <Button icon={<PlusOutlined />} onClick={() => setProjModal(true)}>
          新建项目空间
        </Button>
      </Card>

      <Card>
        <Tabs
          items={[
            {
              key: 'repos',
              label: (
                <span>
                  <BranchesOutlined /> 自动化仓库配置（{repos.length}）
                </span>
              ),
              children: (
                <>
                  <div style={{ marginBottom: 14, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                      配置当前项目空间挂载的 UI 自动化 Git 仓库（用于用例目录同步与执行报告归属）
                    </Typography.Text>
                    <Button
                      type="primary"
                      icon={<PlusOutlined />}
                      disabled={!project}
                      onClick={() => {
                        repoForm.resetFields()
                        setRepoModal(true)
                      }}
                    >
                      绑定自动化仓库
                    </Button>
                  </div>
                  <Table<UiAutoRepo>
                    rowKey="id"
                    size="small"
                    pagination={false}
                    dataSource={repos}
                    columns={[
                      { title: '仓库标识 (repo_key)', dataIndex: 'repo_key', render: (v) => <code>{v}</code> },
                      { title: 'Git 仓库地址', dataIndex: 'git_url', ellipsis: true },
                      { title: '默认分支', dataIndex: 'default_branch', render: (v) => <Tag>{v}</Tag> },
                      { title: 'GitLab Project ID', dataIndex: 'gitlab_project_id', render: (v) => v || '-' },
                      { title: 'SDK 版本', dataIndex: 'sdk_version' },
                      {
                        title: 'Lint 门禁',
                        dataIndex: 'lint_status',
                        render: (v) => <Tag color={v === 'PASS' ? 'green' : 'red'}>{v}</Tag>,
                      },
                      {
                        title: '操作',
                        width: 90,
                        render: (_, r) => (
                          <Popconfirm
                            title={`确认解绑仓库 ${r.repo_key}？`}
                            onConfirm={async () => {
                              await api.deleteUiRepo(r.id)
                              message.success('已移除仓库配置')
                              load()
                            }}
                          >
                            <a style={{ color: '#cf1322' }}>移除</a>
                          </Popconfirm>
                        ),
                      },
                    ]}
                  />
                </>
              ),
            },
            {
              key: 'env',
              label: (
                <span>
                  <KeyOutlined /> 环境变量配置（{envVars.length}）
                </span>
              ),
              children: (
                <>
                  <div style={{ marginBottom: 14, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Space>
                      <Select
                        allowClear
                        placeholder="按环境筛选"
                        style={{ width: 150 }}
                        value={envFilter}
                        onChange={setEnvFilter}
                        options={[
                          { value: 'staging', label: 'staging' },
                          { value: 'pre-prod', label: 'pre-prod' },
                          { value: 'prod', label: 'prod' },
                          { value: 'default', label: 'default' },
                        ]}
                      />
                      <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                        供当前项目 UI 自动化执行与 CI Runner 注入使用，敏感字段支持脱敏展示
                      </Typography.Text>
                    </Space>
                    <Button
                      type="primary"
                      icon={<PlusOutlined />}
                      disabled={!project}
                      onClick={() => {
                        envForm.resetFields()
                        setEnvModal(true)
                      }}
                    >
                      新增环境变量
                    </Button>
                  </div>
                  <Table<EnvVarItem>
                    rowKey="id"
                    size="small"
                    pagination={false}
                    dataSource={envVars}
                    columns={[
                      { title: '环境', dataIndex: 'env_name', width: 110, render: (v) => <Tag color="blue">{v}</Tag> },
                      { title: '变量名 (Key)', dataIndex: 'var_key', render: (v) => <code>{v}</code> },
                      {
                        title: '变量值 (Value)',
                        render: (_, r) => {
                          const hidden = r.is_secret && !revealed[r.id]
                          return (
                            <Space size={6}>
                              <code>{hidden ? '••••••••••••' : r.var_value}</code>
                              {r.is_secret && (
                                <Button
                                  type="text"
                                  size="small"
                                  icon={hidden ? <EyeOutlined /> : <EyeInvisibleOutlined />}
                                  onClick={() =>
                                    setRevealed((p) => ({ ...p, [r.id]: !p[r.id] }))
                                  }
                                />
                              )}
                            </Space>
                          )
                        },
                      },
                      {
                        title: '类型',
                        width: 90,
                        dataIndex: 'is_secret',
                        render: (v) => <Tag color={v ? 'orange' : 'default'}>{v ? '密钥' : '普通'}</Tag>,
                      },
                      { title: '说明', dataIndex: 'description' },
                      {
                        title: '操作',
                        width: 90,
                        render: (_, r) => (
                          <Popconfirm
                            title={`确认删除变量 ${r.var_key}？`}
                            onConfirm={async () => {
                              if (!project) return
                              await api.deleteProjectEnvVar(project.id, r.id)
                              message.success('已删除环境变量')
                              load()
                            }}
                          >
                            <a style={{ color: '#cf1322' }}>删除</a>
                          </Popconfirm>
                        ),
                      },
                    ]}
                  />
                </>
              ),
            },
          ]}
        />
      </Card>

      {/* Bind Repo Modal */}
      <Modal
        open={repoModal}
        title="绑定自动化仓库"
        onCancel={() => setRepoModal(false)}
        onOk={async () => {
          if (!project) return
          const vals = await repoForm.validateFields()
          await api.createUiRepo({ project_id: project.id, ...vals })
          message.success('自动化仓库绑定成功')
          setRepoModal(false)
          load()
        }}
      >
        <Form form={repoForm} layout="vertical" initialValues={{ default_branch: 'main', sdk_version: '1.2.0' }}>
          <Form.Item name="repo_key" label="仓库标识 (repo_key)" rules={[{ required: true }]}>
            <Input placeholder="如 order-e2e" />
          </Form.Item>
          <Form.Item name="git_url" label="Git 仓库地址" rules={[{ required: true }]}>
            <Input placeholder="https://gitlab.company.com/qa-automation/order-e2e.git" />
          </Form.Item>
          <Form.Item name="default_branch" label="默认分支">
            <Input />
          </Form.Item>
          <Form.Item name="gitlab_project_id" label="GitLab Project ID（可选）">
            <Input placeholder="如 1025" />
          </Form.Item>
        </Form>
      </Modal>

      {/* Add Env Var Modal */}
      <Modal
        open={envModal}
        title="新增 / 更新环境变量"
        onCancel={() => setEnvModal(false)}
        onOk={async () => {
          if (!project) return
          const vals = await envForm.validateFields()
          await api.saveProjectEnvVar(project.id, vals)
          message.success('环境变量已保存')
          setEnvModal(false)
          load()
        }}
      >
        <Form form={envForm} layout="vertical" initialValues={{ env_name: 'staging', is_secret: false }}>
          <Form.Item name="env_name" label="所属环境" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'staging', label: 'staging' },
                { value: 'pre-prod', label: 'pre-prod' },
                { value: 'prod', label: 'prod' },
                { value: 'default', label: 'default' },
              ]}
            />
          </Form.Item>
          <Form.Item name="var_key" label="变量名 (Key)" rules={[{ required: true }]}>
            <Input placeholder="如 BASE_URL 或 E2E_TEST_PASSWORD" />
          </Form.Item>
          <Form.Item name="var_value" label="变量值 (Value)" rules={[{ required: true }]}>
            <Input.TextArea rows={2} placeholder="如 https://staging.company.com" />
          </Form.Item>
          <Form.Item name="is_secret" label="敏感密钥（界面脱敏显示）" valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="description" label="用途说明">
            <Input placeholder="如 预发环境被测站点地址" />
          </Form.Item>
        </Form>
      </Modal>

      {/* Create New Project Space Modal */}
      <Modal
        open={projModal}
        title="新建项目空间"
        onCancel={() => setProjModal(false)}
        onOk={async () => {
          const vals = await projForm.validateFields()
          const created = await api.createProject(vals)
          message.success(`项目空间「${created.name}」创建成功`)
          setProjModal(false)
          projForm.resetFields()
          onProjectCreated(created.id)
        }}
      >
        <Form form={projForm} layout="vertical">
          <Form.Item name="project_key" label="项目标识 (project_key)" rules={[{ required: true }]}>
            <Input placeholder="如 crm-growth" />
          </Form.Item>
          <Form.Item name="name" label="项目名称" rules={[{ required: true }]}>
            <Input placeholder="如 CRM 客户增长" />
          </Form.Item>
          <Form.Item name="description" label="项目描述">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
