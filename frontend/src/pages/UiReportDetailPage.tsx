import React, { useEffect, useState } from 'react'
import { Badge, Button, Space, Spin, Tag, Typography } from 'antd'
import { ArrowLeftOutlined, ExportOutlined } from '@ant-design/icons'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { UiExecutionRunDetail } from '../types'

export const UiReportDetailPage: React.FC = () => {
  const { runKey } = useParams()
  const navigate = useNavigate()
  const [run, setRun] = useState<UiExecutionRunDetail | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!runKey) return
    let active = true
    const fetchRun = () => {
      api.getUiRunByKey(runKey).then((data) => {
        if (active) setRun(data)
      })
    }
    setLoading(true)
    api
      .getUiRunByKey(runKey)
      .then((data) => {
        if (active) setRun(data)
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    const timer = window.setInterval(() => {
      fetchRun()
    }, 2500)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [runKey])

  const reportSrc = run?.report_url || `/reports/${runKey}/index.html`
  const isRunning = run?.status === 'RUNNING'
  const completedCount = run?.summary_json?.completedCount ?? (run ? run.passed_count + run.failed_count : 0)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 56px)' }}>
      {/* Slim formal plan/report breadcrumb header */}
      <div
        style={{
          height: 48,
          padding: '0 20px',
          background: '#fff',
          borderBottom: '1px solid #e6eaf0',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flex: '0 0 48px',
        }}
      >
        <Space size={10} wrap>
          <Button
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={() =>
              run?.plan_key
                ? navigate(`/execution-plans/${encodeURIComponent(run.plan_key)}`)
                : navigate('/ui-runs')
            }
          >
            {run?.plan_key ? '返回所属执行计划' : '返回执行计划'}
          </Button>
          {run?.plan_key && (
            <>
              <Typography.Text type="secondary">/</Typography.Text>
              <a
                style={{ fontSize: 12.5 }}
                onClick={() => navigate(`/execution-plans/${encodeURIComponent(run.plan_key)}`)}
              >
                {run.plan_key}
              </a>
            </>
          )}
          <Typography.Text type="secondary">/</Typography.Text>
          <Typography.Text strong>
            {run?.summary_json?.reportName || `执行记录 #${runKey}`}
          </Typography.Text>
          <Tag style={{ margin: 0 }}>{runKey}</Tag>
          {run && (
            <>
              {isRunning ? (
                <Tag color="processing" style={{ margin: 0 }}>
                  <Badge status="processing" /> 执行中 · {completedCount}/{run.total_count}
                </Tag>
              ) : (
                <Tag color={run.status === 'PASSED' ? 'green' : 'red'} style={{ margin: 0 }}>
                  {run.status === 'PASSED' ? '通过' : '失败'}
                </Tag>
              )}
              <Tag color="blue" style={{ margin: 0 }}>
                通过率 {run.pass_rate}% ({run.passed_count}/{isRunning ? completedCount : run.total_count})
              </Tag>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                分支 {run.branch} · 环境 {run.env_name}
              </Typography.Text>
            </>
          )}
        </Space>
        <Button
          size="small"
          icon={<ExportOutlined />}
          href={reportSrc}
          target="_blank"
          rel="noreferrer"
        >
          新窗口打开
        </Button>
      </div>

      {/* Seamless embedded official single-page E2E report UI (supports live running + finished) */}
      <div style={{ flex: 1, minHeight: 0, position: 'relative', background: '#f5f7fa' }}>
        {loading && (
          <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', zIndex: 2 }}>
            <Spin size="large" />
          </div>
        )}
        <iframe
          src={reportSrc}
          title={`E2E Plan ${runKey}`}
          style={{
            width: '100%',
            height: '100%',
            border: 0,
            display: 'block',
            background: '#fff',
          }}
          onLoad={() => setLoading(false)}
        />
      </div>
    </div>
  )
}
