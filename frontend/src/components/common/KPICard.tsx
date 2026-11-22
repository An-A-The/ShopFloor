import type { ReactNode } from 'react'
import styles from './KPICard.module.css'

interface KPICardProps {
  label: string
  value: string | number
  unit?: string
  sub?: string
  trend?: 'up' | 'down' | 'neutral'
  color?: 'default' | 'green' | 'yellow' | 'red' | 'blue'
  icon?: ReactNode
  size?: 'sm' | 'md' | 'lg'
  onClick?: () => void
}

export default function KPICard({ label, value, unit, sub, color = 'default', icon, size = 'md', onClick }: KPICardProps) {
  return (
    <div
      className={`${styles.card} ${styles[color]} ${styles[size]} ${onClick ? styles.clickable : ''}`}
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
    >
      {icon && <div className={styles.icon}>{icon}</div>}
      <div className={styles.body}>
        <span className={styles.label}>{label}</span>
        <div className={styles.valueRow}>
          <span className={styles.value}>{value}</span>
          {unit && <span className={styles.unit}>{unit}</span>}
        </div>
        {sub && <span className={styles.sub}>{sub}</span>}
      </div>
    </div>
  )
}
