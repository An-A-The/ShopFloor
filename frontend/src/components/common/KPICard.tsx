import type { ReactNode } from 'react'
import styles from './KPICard.module.css'

interface KPICardProps {
  label: string
  value: string | number
  unit?: string
  sub?: string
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
      <div className={styles.top}>
        <span className={styles.value}>
          {value}{unit && <span className={styles.unit}> {unit}</span>}
        </span>
        {icon && <span className={styles.icon}>{icon}</span>}
      </div>
      <span className={styles.label}>{label}</span>
      {sub && <span className={styles.sub}>{sub}</span>}
    </div>
  )
}
