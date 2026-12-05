import { useState } from 'react'
import PageHeader from '../../components/common/PageHeader'
import KPICard from '../../components/common/KPICard'
import { IconGrid, IconLightning, IconTimeline, IconDowntime } from '../../components/common/Icons'
import DataTable from '../../components/common/DataTable'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import DowntimeChart from '../../components/charts/DowntimeChart'
import { useApi } from '../../hooks/useApi'
import { productionApi } from '../../api/production'
import { intelligenceApi } from '../../api/intelligence'
import type { ProductionLine, IntelDowntimeRecord } from '../../types'
import styles from './DowntimeAnalytics.module.css'

export default function DowntimeAnalytics() {
  const [selectedLine, setSelectedLine] = useState('')
  const [selectedMachine, setSelectedMachine] = useState('')
  const [hours, setHours] = useState(24)

  const { data: lines } = useApi<ProductionLine[]>(() => productionApi.listLines(), [])
  const { data: machines } = useApi(
    () => selectedLine ? productionApi.listMachines(selectedLine) : Promise.resolve([]),
    [selectedLine]
  )

  const target = selectedMachine || ((machines as { id: string }[])?.length === 1 ? (machines as { id: string }[])[0].id : '')
  const { data: records, loading, error } = useApi<IntelDowntimeRecord[]>(
    () => target
      ? intelligenceApi.getMachineDowntime(target, {
          from_time: new Date(Date.now() - hours * 3600000).toISOString(),
          to_time: new Date().toISOString(),
        })
      : Promise.resolve([]),
    [target, hours]
  )

  const totalDuration = (records ?? []).reduce((sum, r) => {
    if (!r.started_at || !r.ended_at) return sum
    return sum + (new Date(r.ended_at).getTime() - new Date(r.started_at).getTime()) / 1000
  }, 0)

  const unplanned = (records ?? []).filter(r => r.downtime_category === 'UNPLANNED').length
  const planned = (records ?? []).filter(r => r.downtime_category === 'PLANNED').length

  const tableColumns = [
    { key: 'downtime_reason_code', header: 'Reason', render: (r: IntelDowntimeRecord) => <span>{r.downtime_reason_code ?? '—'}</span> },
    { key: 'downtime_category', header: 'Category' },
    { key: 'started_at', header: 'Start', render: (r: IntelDowntimeRecord) => <span>{new Date(r.started_at).toLocaleString()}</span> },
    { key: 'ended_at', header: 'End', render: (r: IntelDowntimeRecord) => <span>{r.ended_at ? new Date(r.ended_at).toLocaleString() : 'Ongoing'}</span> },
    { key: 'duration', header: 'Duration', align: 'right' as const, render: (r: IntelDowntimeRecord) => {
      if (!r.ended_at) return <span style={{ color: 'var(--sf-red)' }}>Ongoing</span>
      const s = Math.round((new Date(r.ended_at).getTime() - new Date(r.started_at).getTime()) / 1000)
      return <span>{s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m` : `${(s / 3600).toFixed(1)}h`}</span>
    }},
  ]

  return (
    <div>
      <PageHeader
        title="Downtime Analytics"
        breadcrumbs={[{ label: 'Operations Intelligence' }]}
      />

      <div className="sf-card" style={{ marginBottom: 16 }}>
        <div className={styles.controls}>
          <label className={styles.ctrl}>
            <span>Line</span>
            <select className="sf-input" value={selectedLine} onChange={e => { setSelectedLine(e.target.value); setSelectedMachine('') }}>
              <option value="">— All lines —</option>
              {(lines ?? []).map(l => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
          </label>
          {selectedLine && (
            <label className={styles.ctrl}>
              <span>Machine</span>
              <select className="sf-input" value={selectedMachine} onChange={e => setSelectedMachine(e.target.value)}>
                <option value="">— All machines —</option>
                {(machines ?? []).map((m: { id: string; name: string }) => <option key={m.id} value={m.id}>{m.name}</option>)}
              </select>
            </label>
          )}
          <label className={styles.ctrl}>
            <span>Time Range</span>
            <select className="sf-input" value={hours} onChange={e => setHours(Number(e.target.value))}>
              <option value={8}>Last 8 hours</option>
              <option value={24}>Last 24 hours</option>
              <option value={72}>Last 3 days</option>
              <option value={168}>Last 7 days</option>
            </select>
          </label>
        </div>
      </div>

      {!target ? (
        <div className="sf-card" style={{ textAlign: 'center', padding: 48, color: 'var(--sf-text-muted)' }}>
          Select a line and machine to view downtime data
        </div>
      ) : loading ? <LoadingSpinner /> : error ? <ErrorMessage message={error} /> : (
        <>
          <div className={styles.kpiRow}>
            <KPICard label="Total Events" value={(records ?? []).length} icon={<IconGrid />} />
            <KPICard label="Unplanned" value={unplanned} icon={<IconLightning />} color={unplanned > 0 ? 'red' : 'green'} />
            <KPICard label="Planned" value={planned} icon={<IconTimeline />} color="blue" />
            <KPICard label="Total Duration" value={totalDuration < 60 ? `${Math.round(totalDuration)}s` : `${Math.round(totalDuration / 60)}m`} icon={<IconDowntime />} />
          </div>

          <div className="sf-card" style={{ marginBottom: 16 }}>
            <h3 style={{ fontSize: 13, fontWeight: 600, color: 'var(--sf-text-secondary)', textTransform: 'uppercase', letterSpacing: '0.4px', margin: '0 0 12px' }}>
              Duration by Reason
            </h3>
            <DowntimeChart records={records ?? []} height={220} />
          </div>

          <div className="sf-card" style={{ padding: 0 }}>
            <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--sf-border)', fontWeight: 600, fontSize: 13 }}>
              All Records
            </div>
            <DataTable
              columns={tableColumns}
              rows={records ?? []}
              rowKey={r => r.id}
              emptyMessage="No downtime records in this period."
            />
          </div>
        </>
      )}
    </div>
  )
}
