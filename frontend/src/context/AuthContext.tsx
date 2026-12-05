import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import type { User } from '../types'

const TOKEN_KEY = 'fp_token'

interface AuthContextValue {
  user: User | null
  token: string | null
  isAuthenticated: boolean
  loginWithToken: (token: string) => void
  logout: () => void
  hasScope: (scope: string) => boolean
}

const AuthContext = createContext<AuthContextValue>({
  user: null,
  token: null,
  isAuthenticated: false,
  loginWithToken: () => {},
  logout: () => {},
  hasScope: () => false,
})

function parseToken(token: string): User | null {
  try {
    const b64 = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const payload = JSON.parse(atob(b64))
    if (payload.exp && Date.now() / 1000 > payload.exp) return null
    return {
      id: payload.sub as string,
      email: payload.email as string,
      role: payload.role as User['role'],
      scopes: (payload.scopes ?? []) as string[],
    }
  } catch {
    return null
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => sessionStorage.getItem(TOKEN_KEY))
  const [user, setUser] = useState<User | null>(() => {
    const t = sessionStorage.getItem(TOKEN_KEY)
    return t ? parseToken(t) : null
  })

  useEffect(() => {
    if (token && !user) {
      sessionStorage.removeItem(TOKEN_KEY)
      setToken(null)
    }
  }, [])

  function loginWithToken(newToken: string) {
    const parsed = parseToken(newToken)
    if (!parsed) return
    sessionStorage.setItem(TOKEN_KEY, newToken)
    setToken(newToken)
    setUser(parsed)
  }

  function logout() {
    sessionStorage.removeItem(TOKEN_KEY)
    setToken(null)
    setUser(null)
  }

  return (
    <AuthContext.Provider value={{ user, token, isAuthenticated: !!user, loginWithToken, logout, hasScope: (s) => user?.scopes.includes(s) ?? false }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
