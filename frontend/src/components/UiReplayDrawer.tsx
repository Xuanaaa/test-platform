import React, { useEffect, useState } from 'react'
import { Alert, Drawer, Empty, Slider, Space, Tag } from 'antd'
import type { UiCaseExecRecord, UiStepSnapshot } from '../types'

interface Props {
  record: UiCaseExecRecord | null
  onClose: () => void
}

export const UiReplayDrawer: React.FC<Props> = ({ record, onClose }) => {
  const [activeIndex, setActiveIndex] = useState(0)

  useEffect(() => {
    if (!record) return
    const failIdx = record.step_snapshots.findIndex((s) => s.status !== 'PASSED')
    setActiveIndex(failIdx >= 0 ? failIdx : 0)
  }, [record?.id])

  const steps: UiStepSnapshot[] = record?.step_snapshots || []
  const currentStep = steps[activeIndex]

  return (
    <Drawer
      open={Boolean(record)}
      onClose={onClose}
      width="75vw"
      title={
        record && (
          <Space wrap>
            <span>{record.case_name}</span>
            <Tag color={record.status === 'PASSED' ? 'green' : 'red'}>{record.status}</Tag>
            <Tag color={record.engine_type === 'YAML' ? 'purple' : 'blue'}>
              {record.engine_type === 'YAML' ? 'Midscene YAML' : 'Playwright'}
            </Tag>
            <Tag>{(record.duration_ms / 1000).toFixed(1)}s</Tag>
          </Space>
        )
      }
    >
      {!record ? (
        <Empty />
      ) : (
        <div>
          {record.status !== 'PASSED' && record.error_message && (
            <Alert
              type="error"
              showIcon
              message={`失败归因：${record.error_category || '执行失败'}`}
              description={record.error_message}
              style={{ marginBottom: 16 }}
            />
          )}

          {/* Top Replay Stage */}
          <div
            style={{
              background: '#0f172a',
              borderRadius: 10,
              padding: 16,
              color: '#e2e8f0',
              marginBottom: 18,
            }}
          >
            <div
              style={{
                height: 240,
                borderRadius: 8,
                background: 'linear-gradient(135deg, #1e293b, #334155)',
                border: '1px solid #475569',
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                padding: 20,
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: 12, color: '#94a3b8', marginBottom: 8 }}>
                Midscene / Playwright 统一回放画布 · 资源路径：<code>{record.replay_rel_path || '-'}</code>
              </div>
              {currentStep ? (
                <>
                  <div style={{ fontSize: 17, fontWeight: 600, color: '#fff', marginBottom: 6 }}>
                    Step {currentStep.index} · {currentStep.title}
                  </div>
                  <div style={{ fontSize: 13, color: '#cbd5e1' }}>
                    {currentStep.action} · 时间节点 {currentStep.time_offset || '00:00.0'}
                  </div>
                  {currentStep.changed && (
                    <Tag color="gold" style={{ marginTop: 10 }}>
                      执行值变化：{currentStep.expected_value} → {currentStep.actual_value}
                    </Tag>
                  )}
                  {currentStep.status !== 'PASSED' && currentStep.error && (
                    <Tag color="red" style={{ marginTop: 10 }}>
                      ✖ {currentStep.error}
                    </Tag>
                  )}
                </>
              ) : (
                <div>暂无步骤快照数据</div>
              )}
            </div>
            {steps.length > 0 && (
              <div style={{ marginTop: 12, padding: '0 8px' }}>
                <Slider
                  min={0}
                  max={Math.max(0, steps.length - 1)}
                  value={activeIndex}
                  onChange={(val) => setActiveIndex(val)}
                  tooltip={{
                    formatter: (val) =>
                      val !== undefined && steps[val]
                        ? `Step ${steps[val].index} (${steps[val].time_offset || ''})`
                        : '',
                  }}
                />
              </div>
            )}
          </div>

          {/* Step List with Yellow (changed) and Red (failed) highlights */}
          <div style={{ fontWeight: 600, marginBottom: 10 }}>
            执行步骤列表（点击切换回放节点 · 黄色=本次值变化 · 红色=执行失败）
          </div>
          {steps.length === 0 ? (
            <Empty description="暂无步骤明细" />
          ) : (
            steps.map((s, idx) => {
              const isFail = s.status !== 'PASSED'
              const isDiff = Boolean(s.changed) && !isFail
              const isActive = idx === activeIndex
              return (
                <div
                  key={s.index}
                  onClick={() => setActiveIndex(idx)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 12,
                    padding: '10px 14px',
                    borderRadius: 8,
                    marginBottom: 8,
                    cursor: 'pointer',
                    background: isFail ? '#fff2f0' : isDiff ? '#fffbe6' : '#fff',
                    border: isActive
                      ? '1.5px solid #1677ff'
                      : isFail
                        ? '1px solid #ffa39e'
                        : isDiff
                          ? '1px solid #ffe58f'
                          : '1px solid #e6eaf0',
                    boxShadow: isActive ? '0 0 0 2px rgba(22,119,255,.15)' : undefined,
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600 }}>
                      {s.index}. {s.title}
                    </div>
                    <div style={{ fontSize: 12, color: '#64748b' }}>
                      {s.action} · {s.time_offset || ''}
                    </div>
                    {isDiff && (
                      <div style={{ fontSize: 12, color: '#ad6800', marginTop: 3 }}>
                        ⚠️ 变更对比：原「{s.expected_value}」→ 本次「{s.actual_value}」
                      </div>
                    )}
                    {isFail && s.error && (
                      <div style={{ fontSize: 12, color: '#cf1322', marginTop: 3 }}>
                        ✖ {s.error}
                      </div>
                    )}
                  </div>
                  <Tag color={isFail ? 'red' : isDiff ? 'gold' : 'green'}>
                    {isFail ? 'FAIL' : isDiff ? '值变化' : 'PASS'} · {(s.duration_ms / 1000).toFixed(1)}s
                  </Tag>
                </div>
              )
            })
          )}
        </div>
      )}
    </Drawer>
  )
}
