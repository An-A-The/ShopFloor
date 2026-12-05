import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext'
import { logoutToken } from '../../api/auth'
import styles from './TopBar.module.css'

const TITLES: Record<string, string> = {
  '/dashboard': 'Dashboard',
  '/production': 'Production',
  '/quality/batches': 'Quality · Inspection Batches',
  '/quality/nc': 'Quality · Nonconformances',
  '/intelligence/oee': 'Intelligence · OEE',
  '/intelligence/downtime': 'Intelligence · Downtime Analytics',
  '/incidents': 'Incidents',
  '/simulator': 'Machine Simulator',
  '/live': 'Command Centre',
  '/alerts': 'Alert Rules',
  '/timeline': 'Event Timeline',
  '/handover': 'Shift Handover',
}

function getTitle(pathname: string): string {
  if (TITLES[pathname]) return TITLES[pathname]
  if (pathname.startsWith('/production/lines/')) return 'Production · Machine List'
  if (pathname.startsWith('/production/machines/')) return 'Production · Machine Detail'
  if (pathname.startsWith('/quality/batches/')) return 'Quality · Batch Detail'
  if (pathname.startsWith('/incidents/')) return 'Incidents · Detail'
  return 'Shop Floor'
}

export default function TopBar() {
  const location = useLocation()
  const navigate = useNavigate()
  const { user, token, logout } = useAuth()

  function handleLogout() {
    if (token) void logoutToken(token).catch(() => {})
    logout()
    navigate('/login', { replace: true })
  }

  return (
    <header className={styles.topbar}>
      <span className={styles.title}>{getTitle(location.pathname)}</span>
      <div className={styles.right}>
        {user && (
          <>
            <span className={styles.userInfo}>
              <span className={styles.userEmail}>{user.email}</span>
              <span className={styles.userRole}>{user.role}</span>
            </span>
            <button className={styles.logoutBtn} onClick={handleLogout}>Sign out</button>
          </>
        )}
        <span className={styles.time}>{new Date().toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })}</span>
      </div>
    </header>
  )
}
