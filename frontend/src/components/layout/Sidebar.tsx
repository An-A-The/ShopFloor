import { NavLink, useLocation } from 'react-router-dom'
import styles from './Sidebar.module.css'

interface NavItem {
  to: string
  icon: string
  label: string
  exact?: boolean
}

const NAV: NavItem[] = [
  { to: '/', icon: '⬛', label: 'Dashboard', exact: true },
  { to: '/production', icon: '🏭', label: 'Production' },
  { to: '/quality', icon: '🔬', label: 'Quality' },
  { to: '/intelligence', icon: '📊', label: 'Intelligence' },
  { to: '/incidents', icon: '🚨', label: 'Incidents' },
  { to: '/simulator', icon: '⚡', label: 'Simulator' },
]

export default function Sidebar() {
  const location = useLocation()

  return (
    <aside className={styles.sidebar}>
      {/* Product name */}
      <div className={styles.brand}>
        <span className={styles.brandIcon}>FP</span>
        <span className={styles.brandName}>FactoryPulse</span>
      </div>

      <div className={styles.divider} />

      <nav className={styles.nav}>
        {NAV.map(item => {
          const isActive = item.exact
            ? location.pathname === item.to
            : location.pathname.startsWith(item.to)

          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={`${styles.navItem} ${isActive ? styles.navActive : ''}`}
            >
              <span className={styles.navIcon}>{item.icon}</span>
              <span className={styles.navLabel}>{item.label}</span>
              {isActive && <span className={styles.activeIndicator} />}
            </NavLink>
          )
        })}
      </nav>

      <div className={styles.footer}>
        <span className={styles.footerText}>v1.0.0</span>
      </div>
    </aside>
  )
}
