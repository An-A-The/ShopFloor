import type { LoginResponse } from '../types'

export function login(email: string, password: string): Promise<LoginResponse> {
  return fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  }).then(async res => {
    if (!res.ok) {
      let msg = `HTTP ${res.status}`
      try {
        const body = await res.json()
        if (typeof body.error?.message === 'string') msg = body.error.message
        else if (typeof body.detail === 'string') msg = body.detail
      } catch { /* ignore */ }
      throw new Error(msg)
    }
    return res.json() as Promise<LoginResponse>
  })
}

export function logoutToken(token: string): Promise<void> {
  return fetch('/api/auth/logout', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
  }).then(() => undefined)
}
