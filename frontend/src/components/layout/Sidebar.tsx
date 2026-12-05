import type { ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext'
import {
  IconGrid, IconFactory, IconShield, IconBarChart,
  IconLightning, IconPulse, IconBell, IconTimeline,
  IconHandover, IconPlay,
} from '../common/Icons'
import styles from './Sidebar.module.css'

interface NavItem {
  to: string
  icon: ReactNode
  label: string
  exact?: boolean
  adminOnly?: boolean
}

const NAV: NavItem[] = [
  { to: '/dashboard',          icon: <IconGrid />,        label: 'Dashboard',    exact: true },
  { to: '/production',         icon: <IconFactory />,     label: 'Production' },
  { to: '/quality',            icon: <IconShield />,      label: 'Quality' },
  { to: '/intelligence',       icon: <IconBarChart />,    label: 'Intelligence' },
  { to: '/incidents',          icon: <IconLightning />,   label: 'Incidents' },
  { to: '/live',               icon: <IconPulse />,       label: 'Live' },
  { to: '/alerts',             icon: <IconBell />,        label: 'Alerts',       adminOnly: true },
  { to: '/timeline',           icon: <IconTimeline />,    label: 'Timeline' },
  { to: '/handover',           icon: <IconHandover />,    label: 'Handover' },
  { to: '/simulator',          icon: <IconPlay />,        label: 'Simulator' },
]

export default function Sidebar() {
  const location = useLocation()
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'

  const visibleNav = NAV.filter(item => !item.adminOnly || isAdmin)

  return (
    <aside className={styles.sidebar}>
      <div className={styles.brand}>
        <span className={styles.brandIcon}>SF</span>
        <span className={styles.brandName}>Shop Floor</span>
      </div>

      <nav className={styles.nav}>
        {visibleNav.map(item => {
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
