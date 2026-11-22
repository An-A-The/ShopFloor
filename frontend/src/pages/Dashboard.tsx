import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import KPICard from '../components/common/KPICard'
import PageHeader from '../components/common/PageHeader'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import StatusBadge from '../components/common/StatusBadge'
import { productionApi } from '../api/production'
import { incidentsApi } from '../api/incidents'
import type { ProductionLine, Incident } from '../types'
import styles from './Dashboard.module.css'

export default function Dashboard() {
  const navigate = useNavigate()
  const [lines, setLines] = useState<ProductionLine[]>([])
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    Promise.all([
      productionApi.listLines(),
      incidentsApi.list({ page_size: 5 }),
    ])
      .then(([l, i]) => {
        setLines(l)
        setIncidents(i)
      })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={() => window.location.reload()} />

  const openCount = incidents.filter(i => i.status === 'OPEN').length
  const investigatingCount = incidents.filter(i => i.status === 'INVESTIGATING').length
  const criticalCount = incidents.filter(i => i.severity === 'CRITICAL').length

  return (
    <div>
      <PageHeader title="Plant Overview" subtitle="Real-time manufacturing operations summary" />

      <div className={styles.kpiRow}>
        <KPICard label="Production Lines" value={lines.length} icon="🏭"
          onClick={() => navigate('/production')} />
        <KPICard label="Open Incidents" value={openCount} icon="🚨"
          color={openCount > 0 ? 'red' : 'green'}
          onClick={() => navigate('/incidents')} />
        <KPICard label="Investigating" value={investigatingCount} icon="🔍"
          color={investigatingCount > 0 ? 'yellow' : 'green'}
          onClick={() => navigate('/incidents')} />
        <KPICard label="Critical" value={criticalCount} icon="⚠️"
          color={criticalCount > 0 ? 'red' : 'default'}
          onClick={() => navigate('/incidents')} />
      </div>

      <div className={styles.grid}>
        <section className="fp-card">
          <h2 className={styles.sectionTitle}>Production Lines</h2>
          {lines.length === 0 ? (
            <p style={{ color: 'var(--fp-text-muted)', fontSize: 13 }}>No production lines configured.</p>
          ) : (
            <ul className={styles.lineList}>
              {lines.map(line => (
                <li
                  key={line.id}
                  className={styles.lineItem}
                  onClick={() => navigate(`/production/lines/${line.id}`)}
                >
                  <span className={styles.lineName}>{line.name}</span>
                  <span className={styles.lineMeta}>{line.plant_id}</span>
                </li>
              ))}
            </ul>
          )}
          <button className="fp-btn fp-btn-primary" style={{ marginTop: 12 }}
            onClick={() => navigate('/production')}>
            View All Lines
          </button>
        </section>

        <section className="fp-card">
          <h2 className={styles.sectionTitle}>Active Incidents</h2>
          {incidents.length === 0 ? (
            <p style={{ color: 'var(--fp-text-muted)', fontSize: 13 }}>No active incidents.</p>
          ) : (
            <ul className={styles.incidentList}>
              {incidents.map(inc => (
                <li
                  key={inc.id}
                  className={styles.incidentItem}
                  onClick={() => navigate(`/incidents/${inc.id}`)}
                >
                  <div className={styles.incidentTop}>
                    <StatusBadge value={inc.status} variant="incident" />
                    <StatusBadge value={inc.severity} variant="incseverity" />
                  </div>
                  <span className={styles.incidentTitle}>{inc.title}</span>
                  <span className={styles.incidentMeta}>{new Date(inc.opened_at).toLocaleString()}</span>
                </li>
              ))}
            </ul>
          )}
          <button className="fp-btn fp-btn-primary" style={{ marginTop: 12 }}
            onClick={() => navigate('/incidents')}>
            View All Incidents
          </button>
        </section>
      </div>

      <div className={styles.quickLinks}>
        <h2 className={styles.sectionTitle}>Quick Access</h2>
        <div className={styles.linkGrid}>
          {[
            { label: 'OEE Analytics', desc: 'Monitor equipment effectiveness', path: '/intelligence/oee', icon: '📊' },
            { label: 'Downtime Analysis', desc: 'Review downtime records', path: '/intelligence/downtime', icon: '⏱️' },
            { label: 'Quality Batches', desc: 'Inspection batch management', path: '/quality/batches', icon: '🔬' },
            { label: 'Nonconformances', desc: 'Quality NC management', path: '/quality/nc', icon: '🚫' },
            { label: 'Machine Simulator', desc: 'Inject test machine events', path: '/simulator', icon: '⚙️' },
          ].map(link => (
            <div
              key={link.path}
              className={styles.linkCard}
              onClick={() => navigate(link.path)}
            >
              <span className={styles.linkIcon}>{link.icon}</span>
              <span className={styles.linkLabel}>{link.label}</span>
              <span className={styles.linkDesc}>{link.desc}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
