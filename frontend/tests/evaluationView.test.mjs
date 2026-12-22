import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildBackDashboardUrl,
  buildDrillUrl,
  formatMetricFraction,
  formatMetricValue,
  formatOptionalCost,
  formatOptionalInt,
  formatOptionalMs,
  formatOptionalTokens,
  getExpectedRevision,
  shouldUseLegacyProcessView,
} from '../src/components/evaluationView.ts'

test('non-numeric metric states never display 0%', () => {
  assert.equal(formatMetricValue({ status: 'not_entered', value: null, unit: '%' }), '未进入二轮')
  assert.equal(formatMetricValue({ status: 'na', value: null, unit: '%' }), '无适用样本')
  assert.equal(formatMetricValue({ status: 'unverified', value: null, unit: '%' }), '待核验')
  assert.equal(formatMetricValue({ status: 'confirmed', value: 0, unit: '%' }), '0.00%')
  assert.equal(formatMetricValue({ status: 'provisional', value: 68.18, unit: '%' }), '68.18%')
  assert.equal(
    formatMetricFraction({ status: 'not_entered', numerator: null, denominator: 110 }),
    '分母 110 · 尚未进入二轮',
  )
})

test('unknown cost, tokens, and latency are never coerced to zero', () => {
  assert.equal(formatOptionalCost(null, 2), '未知（2 次缺计费依据）')
  assert.equal(formatOptionalCost(undefined, 0), '未知')
  assert.equal(formatOptionalCost(1.25, 1), '¥1.2500（另有 1 次未知）')
  assert.equal(formatOptionalTokens(null), '未知')
  assert.equal(formatOptionalInt(undefined), '未知')
  assert.equal(formatOptionalMs(null), '未知')
  assert.equal(formatOptionalMs(1850), '1.85s')
})

test('drill-down and back-to-dashboard URLs preserve snapshot_id and filter_id', () => {
  const drill = buildDrillUrl({
    snapshotId: 'snap123',
    filterId: 'flt456',
    code: 'second_pass',
    bucket: 'numerator',
  })
  assert.equal(
    drill,
    '/process-records?view=evaluation&snapshot_id=snap123&filter_id=flt456&code=second_pass&bucket=numerator',
  )
  assert.equal(
    buildBackDashboardUrl('snap123', 'flt456'),
    '/dashboard?view=evaluation&snapshot_id=snap123&filter_id=flt456',
  )
})

test('process view defaults to evaluation except legacy URL parameters', () => {
  assert.equal(shouldUseLegacyProcessView(new URLSearchParams('')), false)
  assert.equal(shouldUseLegacyProcessView(new URLSearchParams('view=evaluation&stage=UI_GEN')), false)
  assert.equal(shouldUseLegacyProcessView(new URLSearchParams('stage=UI_GEN&adoption_stage=FIRST_PASS')), true)
  assert.equal(shouldUseLegacyProcessView(new URLSearchParams('view=legacy')), true)
})

test('expected revision lookup tracks per target version and field', () => {
  const map = { 'attempt:att-1:v1:false_positive': 2, 'badcase:bc-1:v2:cause': 1 }
  assert.equal(getExpectedRevision(map, 'attempt', 'att-1', 1, 'false_positive'), 2)
  assert.equal(getExpectedRevision(map, 'attempt', 'att-1', 2, 'false_positive'), 0)
  assert.equal(getExpectedRevision(map, 'badcase', 'bc-1', 2, 'cause'), 1)
})
