import { useLocation } from 'react-router-dom'
import styles from './TopBar.module.css'

const TITLES: Record<string, string> = {
  '/': 'Dashboard',
  '/production': 'Production',
  '/quality/batches': 'Quality · Inspection Batches',
  '/quality/nc': 'Quality · Nonconformances',
  '/intelligence/oee': 'Intelligence · OEE',
  '/intelligence/downtime': 'Intelligence · Downtime Analytics',
  '/incidents': 'Incidents',
  '/simulator': 'Machine Simulator',
}

function getTitle(pathname: string): string {
  if (TITLES[pathname]) return TITLES[pathname]
  if (pathname.startsWith('/production/lines/')) return 'Production · Machine List'
  if (pathname.startsWith('/production/machines/')) return 'Production · Machine Detail'
  if (pathname.startsWith('/quality/batches/')) return 'Quality · Batch Detail'
  if (pathname.startsWith('/incidents/')) return 'Incidents · Detail'
  return 'FactoryPulse'
}

export default function TopBar() {
  const location = useLocation()
  return (
    <header className={styles.topbar}>
      <span className={styles.title}>{getTitle(location.pathname)}</span>
      <span className={styles.time}>{new Date().toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })}</span>
    </header>
  )
}
