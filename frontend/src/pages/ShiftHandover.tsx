import { useEffect, useState } from 'react'
import PageHeader from '../components/common/PageHeader'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import KPICard from '../components/common/KPICard'
import { IconBarChart, IconDowntime, IconLightning, IconShield } from '../components/common/Icons'
import { productionApi } from '../api/production'
import { intelligenceApi } from '../api/intelligence'
import { incidentsApi } from '../api/incidents'
import { alertsApi } from '../api/alerts'
import type { ProductionLine } from '../types'
import styles from './ShiftHandover.module.css'

const SHIFT_PRESETS = [
  { label: 'Last 8 h',  hours: 8  },
  { label: 'Last 12 h', hours: 12 },
  { label: 'Last 24 h', hours: 24 },
]
const PLANNED_SECONDS = 8 * 3600

interface ShiftData {
  oee: number | null
  availability: number | null
  performance: number | null
  quality: number | null
  totalDowntime: number
  openIncidents: number
  totalIncidents: number
  criticalIncidents: number
  failedAlerts: number
}

function pct(v: number | null): string {
  if (v === null) return '—'
  return (v * 100).toFixed(1) + '%'
}

function dur(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`
  return `${(seconds / 3600).toFixed(1)}h`
}

export default function ShiftHandover() {
  const [lines, setLines] = useState<ProductionLine[]>([])
  const [selectedLine, setSelectedLine] = useState('')
  const [shiftHours, setShiftHours] = useState(8)
  const [data, setData] = useState<ShiftData | null>(null)
  const [loading, setLoading] = useState(false)
  const [linesLoading, setLinesLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    productionApi.listLines()
      .then(ls => { setLines(ls); if (ls.length) setSelectedLine(ls[0].id) })
      .catch(e => setError(e.message))
      .finally(() => setLinesLoading(false))
  }, [])

  const generate = async () => {
    if (!selectedLine) return
    setLoading(true)
    setError(null)
    setData(null)

    const toTime = new Date()
    const fromTime = new Date(toTime.getTime() - shiftHours * 3600 * 1000)

    try {
      const [oeeResult, incidents, notifications] = await Promise.all([
        intelligenceApi.getLineOEE(selectedLine, {
          from_time: fromTime.toISOString(),
          to_time: toTime.toISOString(),
          planned_production_time_seconds: PLANNED_SECONDS,
        }).catch(() => null),
        // Backend max page_size is 100; filter by window client-side.
        incidentsApi.list({ page_size: 100 }).catch(() => []),
        // All statuses — filter to FAILED within window below.
        alertsApi.listNotifications({ page_size: 100 }).catch(() => []),
      ])

      const windowIncidents = incidents.filter(inc => {
        const opened = new Date(inc.opened_at).getTime()
        return opened >= fromTime.getTime() && opened <= toTime.getTime()
      })

      const failedInWindow = notifications.filter(n => {
        return n.status === 'FAILED' && new Date(n.created_at).getTime() >= fromTime.getTime()
      })

      setData({
        oee: oeeResult?.oee ?? null,
        availability: oeeResult?.availability ?? null,
        performance: oeeResult?.performance ?? null,
        quality: oeeResult?.quality ?? null,
        totalDowntime: oeeResult?.total_downtime_seconds ?? 0,
        openIncidents: windowIncidents.filter(i => i.status === 'OPEN' || i.status === 'INVESTIGATING').length,
        totalIncidents: windowIncidents.length,
        criticalIncidents: windowIncidents.filter(i => i.severity === 'CRITICAL').length,
        failedAlerts: failedInWindow.length,
      })
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to generate summary')
    } finally {
      setLoading(false)
    }
  }

  if (linesLoading) return <LoadingSpinner />

  const selectedLineName = lines.find(l => l.id === selectedLine)?.name ?? selectedLine
  const now = new Date()
  const shiftStart = new Date(now.getTime() - shiftHours * 3600 * 1000)

  return (
    <div>
      <PageHeader
        title="Shift Handover"
        subtitle="Aggregate summary for outgoing shift handover"
      />

      <div className={styles.controls}>
        <div className={styles.controlGroup}>
          <label htmlFor="sh-line">Production Line</label>
          <select id="sh-line" className="sf-input" value={selectedLine}
            onChange={e => setSelectedLine(e.target.value)}>
            {lines.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
        </div>

        <div className={styles.controlGroup}>
          <label>Shift Window</label>
          <div className={styles.presets}>
            {SHIFT_PRESETS.map(p => (
              <button key={p.hours}
                className={`sf-btn sf-btn-ghost ${shiftHours === p.hours ? styles.presetActive : ''}`}
                onClick={() => setShiftHours(p.hours)}>
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <button className="sf-btn sf-btn-primary" onClick={generate} disabled={loading || !selectedLine}>
          {loading ? 'Generating…' : 'Generate Report'}
        </button>
      </div>

      {error && <ErrorMessage message={error} onRetry={generate} />}

      {loading && <LoadingSpinner />}

      {data && !loading && (
        <>
          <div className={styles.reportHeader}>
            <div className={styles.reportMeta}>
              <span className={styles.reportTitle}>Shift Summary — {selectedLineName}</span>
              <span className={styles.reportRange}>
                {shiftStart.toLocaleString()} → {now.toLocaleString()}
              </span>
            </div>
            <button className="sf-btn sf-btn-ghost" onClick={() => window.print()}>
              Print
            </button>
          </div>

          <div className={styles.kpiRow}>
            <KPICard
              label="OEE"
              value={pct(data.oee)}
              icon={<IconBarChart />}
              color={data.oee !== null ? (data.oee >= 0.65 ? 'green' : data.oee >= 0.4 ? 'yellow' : 'red') : 'default'}
            />
            <KPICard
              label="Availability"
              value={pct(data.availability)}
              icon={<IconDowntime />}
              color={data.availability !== null ? (data.availability >= 0.8 ? 'green' : 'yellow') : 'default'}
            />
            <KPICard
              label="Performance"
              value={pct(data.performance)}
              icon={<IconLightning />}
              color={data.performance !== null ? (data.performance >= 0.8 ? 'green' : 'yellow') : 'default'}
            />
            <KPICard
              label="Quality"
              value={pct(data.quality)}
              icon={<IconShield />}
              color={data.quality !== null ? (data.quality >= 0.95 ? 'green' : data.quality >= 0.9 ? 'yellow' : 'red') : 'default'}
            />
          </div>

          <div className={styles.sections}>
            <section className="sf-card">
              <h2 className={styles.sectionTitle}>Downtime</h2>
              <div className={styles.statRow}>
                <span className={styles.statLabel}>Total Downtime</span>
                <span className={styles.statValue}>{dur(data.totalDowntime)}</span>
              </div>
              <div className={styles.statRow}>
                <span className={styles.statLabel}>Downtime %</span>
                <span className={styles.statValue}>
                  {((data.totalDowntime / (shiftHours * 3600)) * 100).toFixed(1)}%
                </span>
              </div>
            </section>

            <section className="sf-card">
              <h2 className={styles.sectionTitle}>Incidents</h2>
              <div className={styles.statRow}>
                <span className={styles.statLabel}>Total in window</span>
                <span className={styles.statValue}>{data.totalIncidents}</span>
              </div>
              <div className={styles.statRow}>
                <span className={styles.statLabel}>Open / Investigating</span>
                <span className={`${styles.statValue} ${data.openIncidents > 0 ? styles.red : ''}`}>
                  {data.openIncidents}
                </span>
              </div>
              <div className={styles.statRow}>
                <span className={styles.statLabel}>Critical</span>
                <span className={`${styles.statValue} ${data.criticalIncidents > 0 ? styles.red : ''}`}>
                  {data.criticalIncidents}
                </span>
              </div>
            </section>

            <section className="sf-card">
              <h2 className={styles.sectionTitle}>Alerts</h2>
              <div className={styles.statRow}>
                <span className={styles.statLabel}>Failed Webhook Deliveries</span>
                <span className={`${styles.statValue} ${data.failedAlerts > 0 ? styles.yellow : ''}`}>
                  {data.failedAlerts}
                </span>
              </div>
              <p className={styles.note}>
                Check the Alert Rules page to review failed notifications and adjust webhook URLs.
              </p>
            </section>
          </div>

          <section className={`sf-card ${styles.handoverNotes}`}>
            <h2 className={styles.sectionTitle}>Handover Notes</h2>
            <textarea
              className={`sf-input ${styles.notesArea}`}
              placeholder="Enter notes for the incoming shift — open issues, in-progress repairs, pending work orders…"
              rows={5}
            />
          </section>
        </>
      )}
    </div>
  )
}
