import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import Login from '../pages/Login'
import ProtectedRoute from '../components/auth/ProtectedRoute'
import { AuthProvider } from '../context/AuthContext'

// Mock the auth API module
vi.mock('../api/auth', () => ({
  login: vi.fn(),
  logoutToken: vi.fn(),
}))

import { login } from '../api/auth'

const mockLogin = login as ReturnType<typeof vi.fn>

function renderLogin() {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/" element={<div>Dashboard</div>} />
        </Routes>
      </MemoryRouter>
    </AuthProvider>
  )
}

describe('Login', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.clearAllMocks()
  })

  it('renders email and password fields', () => {
    renderLogin()
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument()
  })

  it('displays error on bad credentials', async () => {
    mockLogin.mockRejectedValueOnce(new Error('Invalid email or password'))
    renderLogin()

    fireEvent.change(screen.getByLabelText(/email/i), { target: { value: 'bad@test.com' } })
    fireEvent.change(screen.getByLabelText(/password/i), { target: { value: 'wrongpass' } })
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() => {
      expect(screen.getByText('Invalid email or password')).toBeInTheDocument()
    })
  })

  it('redirects to dashboard on successful login', async () => {
    // A real HS256 JWT with sub, email, role, scopes, exp far in the future
    const fakeToken = [
      btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' })),
      btoa(JSON.stringify({
        sub: 'test-id',
        email: 'admin@test.local',
        role: 'admin',
        scopes: ['production:read'],
        exp: Math.floor(Date.now() / 1000) + 3600,
      })),
      'fake-signature',
    ].join('.')

    mockLogin.mockResolvedValueOnce({
      access_token: fakeToken,
      token_type: 'bearer',
      expires_in: 1800,
      user: { email: 'admin@test.local', role: 'admin' },
    })

    renderLogin()

    fireEvent.change(screen.getByLabelText(/email/i), { target: { value: 'admin@test.local' } })
    fireEvent.change(screen.getByLabelText(/password/i), { target: { value: 'password' } })
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() => {
      expect(screen.getByText('Dashboard')).toBeInTheDocument()
    })
  })
})

describe('ProtectedRoute', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('redirects to /login when no token', () => {
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/login" element={<div>Login Page</div>} />
            <Route element={<ProtectedRoute />}>
              <Route path="/" element={<div>Protected</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    )
    expect(screen.getByText('Login Page')).toBeInTheDocument()
    expect(screen.queryByText('Protected')).not.toBeInTheDocument()
  })

  it('renders children when authenticated', () => {
    const fakeToken = [
      btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' })),
      btoa(JSON.stringify({
        sub: 'test-id',
        email: 'admin@test.local',
        role: 'admin',
        scopes: ['production:read'],
        exp: Math.floor(Date.now() / 1000) + 3600,
      })),
      'fake-signature',
    ].join('.')

    localStorage.setItem('fp_token', fakeToken)

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/login" element={<div>Login Page</div>} />
            <Route element={<ProtectedRoute />}>
              <Route path="/" element={<div>Protected</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    )
    expect(screen.getByText('Protected')).toBeInTheDocument()
    expect(screen.queryByText('Login Page')).not.toBeInTheDocument()
  })
})
