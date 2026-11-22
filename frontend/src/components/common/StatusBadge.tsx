import styles from './StatusBadge.module.css'

type BadgeVariant = 'machine' | 'incident' | 'nc' | 'ncseverity' | 'batch' | 'ca' | 'incseverity'

interface StatusBadgeProps {
  value: string
  variant?: BadgeVariant
}

function getClass(value: string, variant: BadgeVariant): string {
  const v = value?.toUpperCase()
  if (variant === 'machine') {
    const map: Record<string, string> = { RUNNING: 'green', IDLE: 'blue', STOPPED: 'yellow', FAULT: 'red' }
    return map[v] ?? 'grey'
  }
  if (variant === 'incident') {
    const map: Record<string, string> = { OPEN: 'red', INVESTIGATING: 'yellow', RESOLVED: 'blue', CLOSED: 'grey' }
    return map[v] ?? 'grey'
  }
  if (variant === 'nc') {
    const map: Record<string, string> = { OPEN: 'red', UNDER_REVIEW: 'yellow', DISPOSITIONED: 'green' }
    return map[v] ?? 'grey'
  }
  if (variant === 'ncseverity' || variant === 'incseverity') {
    const map: Record<string, string> = { CRITICAL: 'red', MAJOR: 'orange', MINOR: 'blue', OBSERVATION: 'grey' }
    return map[v] ?? 'grey'
  }
  if (variant === 'batch') {
    return v === 'OPEN' ? 'green' : 'grey'
  }
  if (variant === 'ca') {
    const map: Record<string, string> = { OPEN: 'yellow', COMPLETED: 'green', CANCELLED: 'grey' }
    return map[v] ?? 'grey'
  }
  return 'grey'
}

function getLabel(value: string): string {
  return value?.replace(/_/g, ' ')
}

export default function StatusBadge({ value, variant = 'machine' }: StatusBadgeProps) {
  const colorClass = getClass(value, variant)
  return (
    <span className={`${styles.badge} ${styles[colorClass]}`}>
      <span className={styles.dot} />
      {getLabel(value)}
    </span>
  )
}
