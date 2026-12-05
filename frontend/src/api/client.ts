/**
 * Base API client. All service calls route through the NGINX gateway.
 * Gateway routes: /api/production/ /api/quality/ /api/intelligence/ /api/incidents/
 */

const TOKEN_KEY = 'fp_token'

export class ApiError extends Error {
  status: number
  detail: string
  code?: string
  raw?: unknown

  constructor(status: number, detail: string, code?: string, raw?: unknown) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.code = code
    this.raw = raw
  }
}

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const token = sessionStorage.getItem(TOKEN_KEY)
  const authHeader: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {}

  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...authHeader, ...(options?.headers ?? {}) },
    ...options,
  })

  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    let code: string | undefined
    try {
      const body = await res.json()
      if (typeof body.error?.message === 'string') {
        detail = body.error.message
        code = body.error.code
      } else if (typeof body.detail === 'string') {
        detail = body.detail
      } else if (Array.isArray(body.detail)) {
        detail = body.detail.map((e: { msg: string }) => e.msg).join(', ')
      }
    } catch {
      // non-JSON error body
    }

    if (res.status === 401) {
      sessionStorage.removeItem(TOKEN_KEY)
      if (window.location.pathname !== '/login') {
        window.location.replace('/login')
      }
    }

    throw new ApiError(res.status, detail, code)
  }

  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const api = {
  get: <T>(url: string) => request<T>(url),
  post: <T>(url: string, body: unknown) => request<T>(url, { method: 'POST', body: JSON.stringify(body) }),
  put: <T>(url: string, body: unknown) => request<T>(url, { method: 'PUT', body: JSON.stringify(body) }),
  patch: <T>(url: string, body: unknown) => request<T>(url, { method: 'PATCH', body: JSON.stringify(body) }),
  delete: <T>(url: string) => request<T>(url, { method: 'DELETE' }),
}

/** Build a query string from a plain object, omitting null/undefined values. */
export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const entries = Object.entries(params).filter(([, v]) => v !== null && v !== undefined)
  if (entries.length === 0) return ''
  return '?' + entries.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&')
}
