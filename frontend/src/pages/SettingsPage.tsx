import React, { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Button,
  Card,
  Form,
  Input,
  message,
  Modal,
  Popconfirm,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd'
import {
  BranchesOutlined,
  KeyOutlined,
  PlusOutlined,
} from '@ant-design/icons'
import { api } from '../api/client'
import type { Project, UiAutoRepo } from '../types'

const VariablePanel = React.lazy(() =>
  import('../components/VariablePanel').then(({ VariablePanel }) => ({ default: VariablePanel })),
)

interface Props {
  project?: Project
  onProjectCreated: (newProjectId: string) => void
}

export const SettingsPage: React.FC<Props> = ({ project, onProjectCreated }) => {
  const [params, setParams] = useSearchParams()
  const [repos, setRepos] = useState<UiAutoRepo[]>([])
  const [repoModal, setRepoModal] = useState(false)
  const [projModal, setProjModal] = useState(false)
  const [repoForm] = Form.useForm()
  const [projForm] = Form.useForm()

  const load = async () => {
    if (!project?.id) return
    setRepos(await api.listUiRepos(project.id))
  }

  useEffect(() => {
    load()
  }, [project?.id])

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
          {project && (
            <Typography.Text type="secondary" copyable={{ text: project.id }} title={project.id}>
              ID {project.id.slice(0, 8)}…
            </Typography.Text>
          )}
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
          destroyOnHidden
          activeKey={params.get('tab') === 'env' ? 'env' : 'repos'}
          onChange={tab => {
            const next = new URLSearchParams(params)
            if (tab === 'env') next.set('tab', 'env')
            else next.delete('tab')
            setParams(next, { replace: true })
          }}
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
                  <KeyOutlined /> 环境变量
                </span>
              ),
              children: project ? (
                <React.Suspense fallback="加载配置中心…">
                  <VariablePanel key={project.id} project={project} />
                </React.Suspense>
              ) : '请先创建项目空间',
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
