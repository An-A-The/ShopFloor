import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import DataTable from '../../components/common/DataTable'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import StatusBadge from '../../components/common/StatusBadge'
import KPICard from '../../components/common/KPICard'
import { IconLightning, IconSearch, IconWarning, IconGrid } from '../../components/common/Icons'
import { usePolling } from '../../hooks/useApi'
import { incidentsApi } from '../../api/incidents'
import type { Incident } from '../../types'
import styles from './IncidentList.module.css'

const STATUS_FILTERS: Array<{ label: string; value: string }> = [
  { label: 'All', value: '' },
  { label: 'Open', value: 'OPEN' },
  { label: 'Investigating', value: 'INVESTIGATING' },
  { label: 'Resolved', value: 'RESOLVED' },
  { label: 'Closed', value: 'CLOSED' },
]

export default function IncidentList() {
  const navigate = useNavigate()
  const [statusFilter, setStatusFilter] = useState('')

  const { data: incidents, loading, error, refetch } = usePolling<Incident[]>(
    () => incidentsApi.list(statusFilter ? { status: statusFilter } : {}),
    10000,
    [statusFilter]
  )

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={refetch} />

  const all = incidents ?? []
  const openCount = all.filter(i => i.status === 'OPEN').length
  const investigatingCount = all.filter(i => i.status === 'INVESTIGATING').length
  const criticalCount = all.filter(i => i.severity === 'CRITICAL' && i.status !== 'CLOSED').length

  const columns = [
    { key: 'title', header: 'Title', render: (i: Incident) => (
      <span style={{ fontWeight: 600, color: 'var(--sf-blue-600)', cursor: 'pointer' }}>{i.title}</span>
    )},
    { key: 'incident_type', header: 'Type', render: (i: Incident) => (
      <span style={{ fontSize: 12, fontFamily: 'monospace', color: 'var(--sf-text-secondary)' }}>{i.incident_type}</span>
    )},
    { key: 'severity', header: 'Severity', render: (i: Incident) => (
      <StatusBadge value={i.severity} variant="incseverity" />
    )},
    { key: 'status', header: 'Status', render: (i: Incident) => (
      <StatusBadge value={i.status} variant="incident" />
    )},
    { key: 'assigned_to', header: 'Assigned', render: (i: Incident) => (
      <span style={{ color: 'var(--sf-text-secondary)' }}>{i.assigned_to ?? '—'}</span>
    )},
    { key: 'opened_at', header: 'Opened', render: (i: Incident) => (
      <span>{new Date(i.opened_at).toLocaleString()}</span>
    )},
  ]

  return (
    <div>
      <PageHeader
        title="Incidents"
        subtitle="Machine downtime and quality nonconformance incidents"
      />

      <div className={styles.kpiRow}>
        <KPICard label="Open" value={openCount} icon={<IconLightning />} color={openCount > 0 ? 'red' : 'green'} />
        <KPICard label="Investigating" value={investigatingCount} icon={<IconSearch />} color={investigatingCount > 0 ? 'yellow' : 'green'} />
        <KPICard label="Critical" value={criticalCount} icon={<IconWarning />} color={criticalCount > 0 ? 'red' : 'default'} />
        <KPICard label="Total" value={all.length} icon={<IconGrid />} />
      </div>

      <div className={styles.filterRow}>
        {STATUS_FILTERS.map(f => (
          <button
            key={f.value}
            className={`sf-btn ${statusFilter === f.value ? styles.activeFilter : ''}`}
            onClick={() => setStatusFilter(f.value)}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="sf-card" style={{ padding: 0 }}>
        <DataTable
          columns={columns}
          rows={all}
          rowKey={i => i.id}
          onRowClick={i => navigate(`/incidents/${i.id}`)}
          emptyMessage="No incidents found."
        />
      </div>
    </div>
  )
}
