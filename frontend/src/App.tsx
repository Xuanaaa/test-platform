import React, { useEffect, useState } from 'react'
import { ConfigProvider, Layout, Menu, Segmented, Select, Space, Typography } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import {
  BarChartOutlined,
  PlaySquareOutlined,
  ProfileOutlined,
  SettingOutlined,
  TableOutlined,
} from '@ant-design/icons'
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api } from './api/client'
import { DashboardPage } from './pages/DashboardPage'
import { ExecutionPlanDetailPage } from './pages/ExecutionPlanDetailPage'
import { ProcessRecordsPage } from './pages/ProcessRecordsPage'
import { SettingsPage } from './pages/SettingsPage'
import { UiCasesPage } from './pages/UiCasesPage'
import { UiReportDetailPage } from './pages/UiReportDetailPage'
import { UiRunsPage } from './pages/UiRunsPage'
import type { Project } from './types'

const { Header, Sider, Content } = Layout

const PAGE_TITLES: Record<string, string> = {
  '/ui-cases': 'UI 自动化 · 仓库用例目录与可视化',
  '/ui-runs': 'UI 自动化 · 执行计划与报告',
  '/dashboard': '效能观测 · 评估看板',
  '/process-records': '效能观测 · 过程明细',
  '/settings': '项目配置 · 自动化仓库与环境变量',
}

export type TimeWindow = '24h' | '7d' | '30d' | '90d'

const AppShell: React.FC = () => {
  const navigate = useNavigate()
  const location = useLocation()
  const [projects, setProjects] = useState<Project[]>([])
  const [projectId, setProjectId] = useState<string | undefined>()
  const [timeRange, setTimeRange] = useState<TimeWindow>('7d')

  const loadProjects = async (selectId?: string) => {
    const list = await api.listProjects()
    setProjects(list)
    if (selectId) {
      setProjectId(selectId)
    } else if (!projectId && list.length > 0) {
      setProjectId(list[0].id)
    }
  }

  useEffect(() => {
    loadProjects()
  }, [])

  const activeProject = projects.find((p) => p.id === projectId)
  const isFullBleed =
    /^\/ui-runs\/[^/]+\/report/.test(location.pathname) ||
    location.pathname.startsWith('/ui-cases')
  const selectedKey = location.pathname.startsWith('/ui-cases')
    ? '/ui-cases'
    : location.pathname.startsWith('/ui-runs') || location.pathname.startsWith('/execution-plans')
      ? '/ui-runs'
      : location.pathname

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        width={216}
        theme="light"
        style={{ borderRight: '1px solid #e6eaf0', position: 'sticky', top: 0, height: '100vh' }}
      >
        <div
          style={{
            height: 56,
            padding: '0 18px',
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            borderBottom: '1px solid #e6eaf0',
            fontWeight: 700,
            fontSize: 15,
            letterSpacing: '-0.2px',
          }}
        >
          <span
            style={{
              width: 26,
              height: 26,
              borderRadius: 7,
              background: 'linear-gradient(135deg, #1677ff, #4096ff)',
              color: '#fff',
              display: 'inline-grid',
              placeItems: 'center',
              fontSize: 13,
            }}
          >
            Q
          </span>
          QualityHub
        </div>

        <Menu
          mode="inline"
          selectedKeys={[selectedKey]}
          onClick={({ key }) => navigate(key)}
          style={{ borderRight: 0, paddingTop: 8 }}
          items={[
            {
              type: 'group',
              label: 'UI 自动化',
              children: [
                { key: '/ui-cases', icon: <ProfileOutlined />, label: '用例目录' },
                { key: '/ui-runs', icon: <PlaySquareOutlined />, label: '执行计划' },
              ],
            },
            {
              type: 'group',
              label: '效能观测',
              children: [
                { key: '/dashboard', icon: <BarChartOutlined />, label: '评估看板' },
                { key: '/process-records', icon: <TableOutlined />, label: '过程明细' },
              ],
            },
            {
              type: 'group',
              label: '配置',
              children: [
                { key: '/settings', icon: <SettingOutlined />, label: '项目配置' },
              ],
            },
          ]}
        />
      </Sider>

      <Layout>
        <Header
          style={{
            height: 56,
            lineHeight: '56px',
            background: '#fff',
            borderBottom: '1px solid #e6eaf0',
            padding: '0 24px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <Typography.Text strong style={{ fontSize: 15 }}>
            {PAGE_TITLES[selectedKey] || 'QualityHub 效能观测平台'}
          </Typography.Text>

          <Space size={10} align="center">
            {(selectedKey === '/dashboard' || selectedKey === '/process-records') && (
              <Segmented
                size="middle"
                value={timeRange}
                onChange={(v) => setTimeRange(v as TimeWindow)}
                options={[
                  { label: '24h', value: '24h' },
                  { label: '7天', value: '7d' },
                  { label: '30天', value: '30d' },
                  { label: '90天', value: '90d' },
                ]}
              />
            )}
            <Select
              size="middle"
              style={{ width: 200 }}
              placeholder="切换项目空间"
              value={projectId}
              onChange={setProjectId}
              options={projects.map((p) => ({ value: p.id, label: p.name }))}
            />
          </Space>
        </Header>

        <Content
          style={{
            padding: isFullBleed ? 0 : 20,
            background: '#f5f7fa',
            minHeight: 'calc(100vh - 56px)',
          }}
        >
          <Routes>
            <Route path="/" element={<Navigate to="/ui-cases" replace />} />
            <Route
              path="/ui-cases"
              element={
                <UiCasesPage
                  projectId={projectId}
                  projectKey={activeProject?.project_key}
                />
              }
            />
            <Route
              path="/ui-runs"
              element={
                <UiRunsPage
                  projectId={projectId}
                  projectKey={activeProject?.project_key}
                />
              }
            />
            <Route
              path="/execution-plans"
              element={
                <UiRunsPage
                  projectId={projectId}
                  projectKey={activeProject?.project_key}
                />
              }
            />
            <Route path="/execution-plans/:planKey" element={<ExecutionPlanDetailPage />} />
            <Route path="/ui-runs/:runKey/report" element={<UiReportDetailPage />} />
            <Route
              path="/dashboard"
              element={<DashboardPage projectId={projectId} timeRange={timeRange} />}
            />
            <Route
              path="/process-records"
              element={
                <ProcessRecordsPage
                  projectId={projectId}
                  projectKey={activeProject?.project_key}
                  timeRange={timeRange}
                />
              }
            />
            <Route
              path="/settings"
              element={
                <SettingsPage
                  project={activeProject}
                  onProjectCreated={(newId) => loadProjects(newId)}
                />
              }
            />
            <Route path="*" element={<Navigate to="/ui-cases" replace />} />
          </Routes>
        </Content>
      </Layout>
    </Layout>
  )
}

export const App: React.FC = () => (
  <ConfigProvider locale={zhCN} theme={{ token: { colorPrimary: '#1677ff', borderRadius: 8 } }}>
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  </ConfigProvider>
)

export default App
