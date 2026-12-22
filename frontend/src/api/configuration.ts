import { CompactEncrypt, base64url, compactDecrypt, importJWK } from 'jose'

export type Visibility = 'visible' | 'masked' | 'masked_and_hidden'
export type Scope = 'global' | 'project'

export interface ConfigPermissions {
  read: boolean
  write_project: boolean
  write_global: boolean
  reveal_project: boolean
  reveal_global: boolean
  manage_access: boolean
}

export interface Variable {
  id: string
  scope: Scope
  revision: number
  var_key: string
  environments: string[]
  visibility: Visibility
  variable_type: 'env_var' | 'file'
  protected: boolean
  expand: boolean
  required: boolean
  description: string
  configured: boolean
  value?: string | null
  updated_at: string
}

export interface GitlabBinding {
  gitlab_id: string
  env_name: string
  protected_only: boolean
}

export interface Grant {
  id: string
  name: string
  purpose: 'sync' | 'runtime'
  protected: boolean
  env_name: string
  expires_at: string
}

async function request(path: string, options: RequestInit = {}) {
  const res = await fetch(path, { ...options, credentials: 'same-origin', redirect: 'error', cache: 'no-store' })
  const json = await res.json().catch(() => null)
  if (!res.ok || !json) {
    throw new Error(typeof json?.detail === 'string' ? json.detail : '配置服务不可用')
  }
  return json
}

export function configClient(projectId: string) {
  async function call<T>(route: string, data: object = {}): Promise<T> {
    if (!window.isSecureContext || !crypto.subtle) throw new Error('请通过 HTTPS 访问配置中心')
    const path = `/api/v1/config/projects/${projectId}/${route}`
    const pub = await importJWK(await request('/api/v1/config/public-key'), 'RSA-OAEP-256')
    const key = crypto.getRandomValues(new Uint8Array(32))
    const bytes = new TextEncoder().encode(JSON.stringify({ path, data, reply_key: base64url.encode(key) }))
    const sealed = await new CompactEncrypt(bytes)
      .setProtectedHeader({ alg: 'RSA-OAEP-256', enc: 'A256GCM' })
      .encrypt(pub)
    const response = await request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sealed }),
    })
    const result = await compactDecrypt(response.sealed, key, {
      keyManagementAlgorithms: ['dir'], contentEncryptionAlgorithms: ['A256GCM'],
    })
    return JSON.parse(new TextDecoder().decode(result.plaintext)) as T
  }

  return {
    list: () => call<{ variables: Variable[]; permissions: ConfigPermissions }>('variables/list'),
    save: (data: object) => call('variables/save', data),
    remove: ({ id, revision }: Variable) => call('variables/delete', { id, revision }),
    reveal: ({ id, revision }: Variable) => call<{ value: string }>('variables/reveal', { id, revision }),
    tokens: () => call<{ tokens: Grant[]; gitlab: GitlabBinding[] }>('tokens/list'),
    bind: (data: GitlabBinding) => call('gitlab/bind', data),
    unbind: (data: GitlabBinding) => call('gitlab/unbind', data),
    issue: (data: object) => call<{ token: string }>('tokens/issue', data),
    revoke: (id: string) => call('tokens/revoke', { id }),
  }
}

export type ConfigClient = ReturnType<typeof configClient>
