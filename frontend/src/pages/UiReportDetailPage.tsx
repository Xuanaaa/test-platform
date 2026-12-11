import React, { useEffect, useState } from 'react'
import { Button, Space, Spin, Tag, Typography } from 'antd'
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
    setLoading(true)
    api
      .getUiRunByKey(runKey)
      .then(setRun)
      .finally(() => setLoading(false))
  }, [runKey])

  const reportSrc = run?.report_url || `/reports/${runKey}/index.html`

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 56px)' }}>
      {/* Slim formal report breadcrumb header */}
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
        <Space size={12}>
          <Button
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={() => navigate('/ui-runs')}
          >
            返回执行记录
          </Button>
          <Typography.Text type="secondary">/</Typography.Text>
          <Typography.Text strong>
            {run?.summary_json?.reportName || `执行报告 #${runKey}`}
          </Typography.Text>
          <Tag>{runKey}</Tag>
          {run && (
            <>
              <Tag color={run.status === 'PASSED' ? 'green' : 'red'}>{run.status}</Tag>
              <Tag color="blue">
                通过率 {run.pass_rate}% ({run.passed_count}/{run.total_count})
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

      {/* Seamless embedded official single-page E2E report UI */}
      <div style={{ flex: 1, minHeight: 0, position: 'relative', background: '#f5f7fa' }}>
        {loading && (
          <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', zIndex: 2 }}>
            <Spin size="large" tip="正在加载报告视图…" />
          </div>
        )}
        <iframe
          src={reportSrc}
          title={`E2E Report ${runKey}`}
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
