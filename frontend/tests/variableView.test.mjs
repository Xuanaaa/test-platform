import test from 'node:test'
import assert from 'node:assert/strict'
import { environmentOptions, environmentSummary, filterVariables, variablesForEnvironment } from '../src/components/variableView.ts'

const row = (id, environments, scope = 'project', var_key = 'BASE_URL') =>
  ({ id, scope, var_key, environments, description: id })

test('new projects start on Test with exactly four standard choices', () => {
  const envs = environmentOptions([])
  assert.equal(envs.defaultEnv, 'test')
  assert.deepEqual(envs.primary.map(e => e.label), ['DEV', 'Test', 'Stage', 'Prod'])
  assert.deepEqual(envs.primary.map(e => e.value), ['dev', 'test', 'staging', 'prod'])
  assert.deepEqual(envs.other, [])
})

test('legacy, differently cased and similarly named environments never share values implicitly', () => {
  const rows = ['test', 'Test', 'staging', 'stage', 'pre-prod', 'default'].map(name => row(name, [name]))
  const envs = environmentOptions(rows)
  assert.equal(envs.defaultEnv, 'test')
  assert.deepEqual(envs.other.map(o => o.value), ['Test', 'default', 'pre-prod', 'stage'])
  assert.notEqual(envs.labelFor('test'), envs.labelFor('Test'))
  for (const { value } of envs.options) {
    const matches = variablesForEnvironment(rows, value)
    if (value === 'dev' || value === 'prod') assert.deepEqual(matches, [])
    else {
      assert.equal(matches.length, 1)
      assert.equal(matches[0].active.id, value)
      assert.deepEqual(matches[0].overridden, [])
    }
  }
  const imported = environmentOptions([row('legacy', ['DEV', 'Test', 'stage', 'Prod'])])
  assert.deepEqual(imported.primary.map(o => o.value), ['DEV', 'Test', 'stage', 'Prod'])
  assert.equal(imported.defaultEnv, 'Test')
})

test('each environment shows one URL, shared settings in selected environments and defaults everywhere', () => {
  const rows = [
    row('testing', ['test']), row('preview', ['staging']),
    row('shared', ['test', 'staging'], 'project', 'REGION'),
    row('everywhere', ['*'], 'global', 'TZ'),
  ]
  const ids = env => variablesForEnvironment(rows, env).map(match => match.active.id)
  assert.deepEqual(ids('test'), ['testing', 'shared', 'everywhere'])
  assert.deepEqual(ids('staging'), ['preview', 'shared', 'everywhere'])
  assert.deepEqual(ids('prod'), ['everywhere'])
  assert.deepEqual(ids('dev'), ['everywhere'])
  assert.equal(environmentSummary(['staging', 'test'], environmentOptions(rows)), 'Test、Stage 共用')
})

test('priority matches runtime even when the API returns rows in a different order', () => {
  const rows = [row('company', ['*'], 'global'), row('global test', ['test'], 'global'),
    row('project default', ['*']), row('override', ['test'])]
  for (const source of [rows, [...rows].reverse()]) {
    const matches = variablesForEnvironment(source, 'test')
    assert.equal(matches.length, 1)
    assert.equal(matches[0].active.id, 'override')
    assert.deepEqual(matches[0].overridden.map(r => r.id), ['project default', 'global test', 'company'])
  }
  assert.equal(variablesForEnvironment(rows.slice(0, 3), 'test')[0].active.id, 'project default')
  assert.equal(variablesForEnvironment(rows.slice(0, 2), 'test')[0].active.id, 'global test')
  assert.equal(variablesForEnvironment(rows.slice(0, 2), 'dev')[0].active.id, 'company')
})

test('search and source filters cannot promote a fallback or match a different environment', () => {
  const matches = variablesForEnvironment([
    row('default', ['*'], 'global'), row('testing', ['test']), row('production', ['prod']),
  ], 'test')
  assert.equal(filterVariables(matches, 'project', '  BASE_url ').length, 1)
  assert.equal(filterVariables(matches, 'all', 'Testing').length, 1)
  assert.deepEqual(filterVariables(matches, 'global', ''), [])
  assert.deepEqual(filterVariables(matches, 'all', 'default'), [])
  assert.deepEqual(filterVariables(matches, 'all', 'production'), [])
})
