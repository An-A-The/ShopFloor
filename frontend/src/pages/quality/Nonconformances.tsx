import { useNavigate } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import DataTable from '../../components/common/DataTable'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import StatusBadge from '../../components/common/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { qualityApi } from '../../api/quality'
import type { NonconformanceRecord } from '../../types'

export default function Nonconformances() {
  const navigate = useNavigate()
  const { data: ncs, loading, error, refetch } = useApi<NonconformanceRecord[]>(
    () => qualityApi.listNCs(), []
  )

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={refetch} />

  const columns = [
    { key: 'defect_code', header: 'Defect Code', render: (nc: NonconformanceRecord) => (
      <span style={{ fontWeight: 600, fontFamily: 'monospace' }}>{nc.defect_code}</span>
    )},
    { key: 'defect_category', header: 'Category' },
    { key: 'severity', header: 'Severity', render: (nc: NonconformanceRecord) => (
      <StatusBadge value={nc.severity} variant="ncseverity" />
    )},
    { key: 'status', header: 'Status', render: (nc: NonconformanceRecord) => (
      <StatusBadge value={nc.status} variant="nc" />
    )},
    { key: 'quantity_affected', header: 'Qty', align: 'right' as const },
    { key: 'detected_at', header: 'Detected', render: (nc: NonconformanceRecord) => (
      <span>{new Date(nc.detected_at).toLocaleDateString()}</span>
    )},
  ]

  return (
    <div>
      <PageHeader
        title="Nonconformances"
        breadcrumbs={[{ label: 'Quality' }]}
      />

      <div className="fp-card" style={{ padding: 0 }}>
        <DataTable
          columns={columns}
          rows={ncs ?? []}
          rowKey={nc => nc.id}
          onRowClick={nc => navigate(`/quality/nc/${nc.id}`)}
          emptyMessage="No nonconformances recorded."
        />
      </div>
    </div>
  )
}
