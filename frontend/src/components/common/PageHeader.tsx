import type { ReactNode } from 'react'
import styles from './PageHeader.module.css'

interface Breadcrumb { label: string; href?: string }

interface PageHeaderProps {
  title: string
  breadcrumbs?: Breadcrumb[]
  actions?: ReactNode
  subtitle?: string
}

export default function PageHeader({ title, breadcrumbs, actions, subtitle }: PageHeaderProps) {
  return (
    <div className={styles.header}>
      <div className={styles.left}>
        {breadcrumbs && breadcrumbs.length > 0 && (
          <nav className={styles.breadcrumbs} aria-label="breadcrumb">
            {breadcrumbs.map((crumb, i) => (
              <span key={i} className={styles.crumbItem}>
                {i > 0 && <span className={styles.sep}>/</span>}
                {crumb.href
                  ? <a href={crumb.href} className={styles.crumbLink}>{crumb.label}</a>
                  : <span className={styles.crumbCurrent}>{crumb.label}</span>
                }
              </span>
            ))}
          </nav>
        )}
        <h1 className={styles.title}>{title}</h1>
        {subtitle && <p className={styles.subtitle}>{subtitle}</p>}
      </div>
      {actions && <div className={styles.actions}>{actions}</div>}
    </div>
  )
}
