import type { Scope, Variable } from '../api/configuration'

const presets = [
  { label: 'DEV', value: 'dev' },
  { label: 'Test', value: 'test' },
  { label: 'Stage', value: 'staging' },
  { label: 'Prod', value: 'prod' },
]

export function environmentOptions(rows: Variable[]) {
  const names = new Set(rows.flatMap(row => row.environments))
  names.delete('*')
  const existing = [...names].sort()
  // Use the project's exact spelling for display and writes. Never merge two CI targets.
  const primary = presets.map(({ label, value }) => {
    const actual = names.has(value) ? value : existing.find(name =>
      name.toLowerCase() === value || name.toLowerCase() === label.toLowerCase()) ?? value
    names.delete(actual)
    return { label, value: actual }
  })
  const other = existing.filter(value => names.has(value)).map(value => ({
    label: primary.some(option => option.label === value) ? `${value}（自定义）` : value,
    value,
  }))
  const options = [...primary, ...other]
  const labelFor = (env: string) => options.find(option => option.value === env)?.label ?? env
  const defaultEnv = primary.find(option => option.label === 'Test')!.value
  return { primary, other, options, labelFor, defaultEnv }
}

export type Environments = ReturnType<typeof environmentOptions>

export function environmentSummary(targets: string[], environments: Environments) {
  if (targets.includes('*')) return '所有环境共用'
  const order = environments.primary.map(option => option.value)
  const labels = [...order.filter(env => targets.includes(env)), ...targets.filter(env => !order.includes(env))]
    .map(environments.labelFor)
  if (labels.length > 3) return `${labels.slice(0, 2).join('、')} 等 ${labels.length} 个环境共用`
  return labels.length === 1 ? `仅 ${labels[0]}` : `${labels.join('、')} 共用`
}

export interface VariableMatch {
  active: Variable
  overridden: Variable[]
}

// Mirror services.variables.effective for a job allowed to use protected variables.
function priority(row: Variable) {
  return (row.scope === 'project' ? 2 : 0) + (row.environments.includes('*') ? 0 : 1)
}

export function variablesForEnvironment(rows: Variable[], env: string): VariableMatch[] {
  const grouped = new Map<string, Variable[]>()
  for (const row of rows) {
    if (!row.environments.includes(env) && !row.environments.includes('*')) continue
    const group = grouped.get(row.var_key) ?? []
    group.push(row)
    grouped.set(row.var_key, group)
  }
  return [...grouped.values()].map(group => {
    const [active, ...overridden] = group.sort((a, b) => priority(b) - priority(a))
    return { active, overridden }
  })
}

export function filterVariables(matches: VariableMatch[], scope: Scope | 'all', keyword: string) {
  const query = keyword.trim().toLowerCase()
  return matches.filter(({ active }) => (scope === 'all' || active.scope === scope)
    && (active.var_key + ' ' + active.description).toLowerCase().includes(query))
}
