import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import KPICard from '../components/common/KPICard'
import PageHeader from '../components/common/PageHeader'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import StatusBadge from '../components/common/StatusBadge'
import { IconFactory, IconLightning, IconSearch, IconWarning } from '../components/common/Icons'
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
    Promise.all([productionApi.listLines(), incidentsApi.list({ page_size: 5 })])
      .then(([l, i]) => { setLines(l); setIncidents(i) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={() => window.location.reload()} />

  const openCount        = incidents.filter(i => i.status === 'OPEN').length
  const investigatingCount = incidents.filter(i => i.status === 'INVESTIGATING').length
  const criticalCount    = incidents.filter(i => i.severity === 'CRITICAL').length
  const namedLines       = lines.filter(l => !l.name.startsWith('E2E-'))

  return (
    <div>
      <PageHeader title="Plant Overview" subtitle="Real-time manufacturing operations summary" />

      <div className={styles.kpiRow}>
        <KPICard label="Production Lines"  value={namedLines.length} icon={<IconFactory />}
          onClick={() => navigate('/production')} />
        <KPICard label="Open Incidents"    value={openCount}         icon={<IconLightning />}
          color={openCount > 0 ? 'red' : 'default'}
          onClick={() => navigate('/incidents')} />
        <KPICard label="Investigating"     value={investigatingCount} icon={<IconSearch />}
          color={investigatingCount > 0 ? 'yellow' : 'default'}
          onClick={() => navigate('/incidents')} />
        <KPICard label="Critical"          value={criticalCount}     icon={<IconWarning />}
          color={criticalCount > 0 ? 'red' : 'default'}
          onClick={() => navigate('/incidents')} />
      </div>

      <div className={styles.grid}>
        {/* Production lines panel */}
        <div className={styles.panel}>
          <div className={styles.panelHead}>
            <span className={styles.panelTitle}>Production Lines</span>
          </div>
          <div className={styles.panelBody}>
            {namedLines.length === 0
              ? <p style={{ padding: '12px 18px', color: 'var(--sf-text-muted)', fontSize: 13 }}>No production lines.</p>
              : namedLines.map(line => (
                <div key={line.id} className={styles.lineItem}
                  onClick={() => navigate(`/production/lines/${line.id}`)}>
                  <span className={styles.lineName}>{line.name}</span>
                  {line.description && <span className={styles.lineDesc}>{line.description}</span>}
                </div>
              ))
            }
          </div>
          <div className={styles.panelFoot}>
            <button className={styles.footLink} onClick={() => navigate('/production')}>
              View all lines →
            </button>
          </div>
        </div>

        {/* Recent incidents panel */}
        <div className={styles.panel}>
          <div className={styles.panelHead}>
            <span className={styles.panelTitle}>Recent Incidents</span>
          </div>
          <div className={styles.panelBody}>
            {incidents.length === 0
              ? <p style={{ padding: '12px 18px', color: 'var(--sf-text-muted)', fontSize: 13 }}>No incidents.</p>
              : incidents.map(inc => (
                <div key={inc.id} className={styles.incidentItem}
                  onClick={() => navigate(`/incidents/${inc.id}`)}>
                  <div className={styles.incidentBadges}>
                    <StatusBadge value={inc.status}   variant="incident" />
                    <StatusBadge value={inc.severity} variant="incseverity" />
                  </div>
                  <span className={styles.incidentTitle}>{inc.title}</span>
                  <span className={styles.incidentMeta}>{new Date(inc.opened_at).toLocaleString()}</span>
                </div>
              ))
            }
          </div>
          <div className={styles.panelFoot}>
            <button className={styles.footLink} onClick={() => navigate('/incidents')}>
              View all incidents →
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
