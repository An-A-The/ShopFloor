import { useParams } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import KPICard from '../../components/common/KPICard'
import { IconWrench, IconFactory, IconGrid } from '../../components/common/Icons'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import StatusBadge from '../../components/common/StatusBadge'
import DowntimeChart from '../../components/charts/DowntimeChart'
import { useApi, usePolling } from '../../hooks/useApi'
import { productionApi } from '../../api/production'
import { intelligenceApi } from '../../api/intelligence'
import type { Machine, CurrentMachineState, MachineStatusSnapshot, IntelDowntimeRecord } from '../../types'
import styles from './MachineDetail.module.css'

function stateColor(state: string | undefined): 'green' | 'red' | 'yellow' | 'default' {
  if (state === 'RUNNING') return 'green'
  if (state === 'FAULT') return 'red'
  if (state === 'STOPPED') return 'yellow'
  return 'default'
}

export default function MachineDetail() {
  const { machineId } = useParams<{ machineId: string }>()

  const { data: machine, loading, error } = useApi<Machine>(
    () => productionApi.getMachine(machineId!), [machineId]
  )
  const { data: currentState } = usePolling<CurrentMachineState>(
    () => productionApi.getMachineState(machineId!), 5000, [machineId]
  )
  const { data: snapshot } = usePolling<MachineStatusSnapshot>(
    () => intelligenceApi.getMachineStatus(machineId!), 5000, [machineId]
  )
  const { data: downtimeRecords } = useApi<IntelDowntimeRecord[]>(
    () => intelligenceApi.getMachineDowntime(machineId!, {
      from_time: new Date(Date.now() - 86400000).toISOString(),
      to_time: new Date().toISOString(),
    }),
    [machineId]
  )

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} />

  const state = currentState?.current_state ?? snapshot?.current_state

  return (
    <div>
      <PageHeader
        title={machine?.name ?? machineId!}
        breadcrumbs={[
          { label: 'Production', href: '/production' },
          machine?.line_id
            ? { label: 'Line', href: `/production/lines/${machine.line_id}` }
            : { label: 'Line' },
          { label: machine?.name ?? machineId! },
        ]}
      />

      <div className={styles.kpiRow}>
        <KPICard
          label="Current State"
          value={state ?? 'Unknown'}
          icon={<IconWrench />}
          color={stateColor(state)}
        />
        <KPICard
          label="Type"
          value={machine?.machine_type ?? '—'}
          icon={<IconFactory />}
        />
        <KPICard
          label="Plant"
          value={machine?.plant_id ?? '—'}
          icon={<IconGrid />}
        />
      </div>

      {snapshot && (
        <div className="sf-card" style={{ marginBottom: 16 }}>
          <h3 className={styles.sectionTitle}>Live Status</h3>
          <div className={styles.statusRow}>
            <div className={styles.statusItem}>
              <span className={styles.statusLabel}>State</span>
              <StatusBadge value={snapshot.current_state} variant="machine" />
            </div>
            <div className={styles.statusItem}>
              <span className={styles.statusLabel}>Since</span>
              <span className={styles.statusValue}>{new Date(snapshot.state_entered_at ?? snapshot.updated_at).toLocaleTimeString()}</span>
            </div>
            <div className={styles.statusItem}>
              <span className={styles.statusLabel}>Updated</span>
              <span className={styles.statusValue}>{new Date(snapshot.updated_at).toLocaleTimeString()}</span>
            </div>
          </div>
        </div>
      )}

      <div className="sf-card">
        <h3 className={styles.sectionTitle}>Downtime (Last 24h)</h3>
        <DowntimeChart records={downtimeRecords ?? []} height={180} />
      </div>
    </div>
  )
}
