import { useState } from 'react'
import PageHeader from '../../components/common/PageHeader'
import KPICard from '../../components/common/KPICard'
import { IconBarChart, IconDowntime, IconPulse, IconShield } from '../../components/common/Icons'
import OEEGauge from '../../components/charts/OEEGauge'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import { useApi } from '../../hooks/useApi'
import { productionApi } from '../../api/production'
import { intelligenceApi } from '../../api/intelligence'
import type { ProductionLine, OEEResult } from '../../types'
import styles from './OEEDashboard.module.css'

const DEFAULT_PPT = 28800
const DEFAULT_BREAK = 1800
const DEFAULT_ICT = 30

export default function OEEDashboard() {
  const [selectedLine, setSelectedLine] = useState<string>('')
  const [ppt, setPpt] = useState(DEFAULT_PPT)
  const [breakTime, setBreakTime] = useState(DEFAULT_BREAK)
  const [ict, setIct] = useState(DEFAULT_ICT)

  const { data: lines } = useApi<ProductionLine[]>(() => productionApi.listLines(), [])

  const { data: oee, loading, error } = useApi<OEEResult>(
    () => selectedLine
      ? intelligenceApi.getLineOEE(selectedLine, {
          from_time: new Date(Date.now() - 86400000).toISOString(),
          to_time: new Date().toISOString(),
          planned_production_time_seconds: ppt,
          break_time_seconds: breakTime,
          ideal_cycle_time_seconds: ict,
        })
      : Promise.resolve(null as unknown as OEEResult),
    [selectedLine, ppt, breakTime, ict]
  )

  return (
    <div>
      <PageHeader
        title="OEE Dashboard"
        breadcrumbs={[{ label: 'Operations Intelligence' }]}
        subtitle="Overall Equipment Effectiveness — Availability × Performance × Quality"
      />

      <div className="sf-card" style={{ marginBottom: 16 }}>
        <div className={styles.controls}>
          <label className={styles.ctrl}>
            <span>Production Line</span>
            <select className="sf-input" value={selectedLine} onChange={e => setSelectedLine(e.target.value)}>
              <option value="">— Select a line —</option>
              {(lines ?? []).map(l => (
                <option key={l.id} value={l.id}>{l.name}</option>
              ))}
            </select>
          </label>
          <label className={styles.ctrl}>
            <span>Planned Time (s)</span>
            <input className="sf-input" type="number" value={ppt} onChange={e => setPpt(Number(e.target.value))} />
          </label>
          <label className={styles.ctrl}>
            <span>Break Time (s)</span>
            <input className="sf-input" type="number" value={breakTime} onChange={e => setBreakTime(Number(e.target.value))} />
          </label>
          <label className={styles.ctrl}>
            <span>Ideal Cycle Time (s)</span>
            <input className="sf-input" type="number" value={ict} onChange={e => setIct(Number(e.target.value))} />
          </label>
        </div>
      </div>

      {!selectedLine && (
        <div className="sf-card" style={{ textAlign: 'center', padding: 48, color: 'var(--sf-text-muted)' }}>
          Select a production line above to view OEE
        </div>
      )}

      {selectedLine && loading && <LoadingSpinner />}
      {selectedLine && error && <ErrorMessage message={error} />}

      {oee && (
        <>
          <div className={styles.kpiRow}>
            <KPICard
              label="OEE"
              value={oee.oee != null ? `${Math.round(oee.oee * 100)}%` : 'N/A'}
              icon={<IconBarChart />}
              color={oee.oee != null ? (oee.oee >= 0.85 ? 'green' : oee.oee >= 0.65 ? 'yellow' : 'red') : 'default'}
            />
            <KPICard label="Availability" value={oee.availability != null ? `${Math.round(oee.availability * 100)}%` : 'N/A'} icon={<IconDowntime />} color="blue" />
            <KPICard label="Performance" value={oee.performance != null ? `${Math.round(oee.performance * 100)}%` : 'N/A'} icon={<IconPulse />} color="green" />
            <KPICard label="Quality" value={oee.quality != null ? `${Math.round(oee.quality * 100)}%` : 'N/A'} icon={<IconShield />} color="yellow" />
          </div>

          <div className="sf-card" style={{ display: 'flex', justifyContent: 'center', padding: 32 }}>
            <OEEGauge result={oee} />
          </div>

          <div className="sf-card" style={{ marginTop: 16 }}>
            <div style={{ display: 'flex', gap: 32, flexWrap: 'wrap' }}>
              {[
                { label: 'Total Downtime', value: `${oee.total_downtime_seconds}s` },
                { label: 'Total Pieces', value: oee.total_pieces ?? 0 },
                { label: 'Good Pieces', value: oee.good_pieces ?? 0 },
                { label: 'Data Quality', value: oee.data_quality },
              ].map(({ label, value }) => (
                <div key={label} style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                  <span style={{ fontSize: 11, color: 'var(--sf-text-muted)', textTransform: 'uppercase', letterSpacing: '0.4px' }}>{label}</span>
                  <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--sf-text-primary)' }}>{value}</span>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
