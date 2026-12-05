import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import DataTable from '../../components/common/DataTable'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import Modal from '../../components/common/Modal'
import StatusBadge from '../../components/common/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../context/AuthContext'
import { qualityApi } from '../../api/quality'
import type { InspectionBatch } from '../../types'

export default function InspectionBatches() {
  const navigate = useNavigate()
  const { hasScope } = useAuth()
  const canWrite = hasScope('quality:write')
  const { data: batches, loading, error, refetch } = useApi<InspectionBatch[]>(
    () => qualityApi.listBatches(), []
  )
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState({ work_order_id: '', machine_id: '', line_id: '', plant_id: '' })
  const [submitting, setSubmitting] = useState(false)

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault()
    setSubmitting(true)
    try {
      await qualityApi.createBatch(form)
      setCreating(false)
      setForm({ work_order_id: '', machine_id: '', line_id: '', plant_id: '' })
      refetch()
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={refetch} />

  const columns = [
    { key: 'work_order_id', header: 'Work Order', render: (b: InspectionBatch) => (
      <span style={{ fontWeight: 600, color: 'var(--sf-blue-600)', cursor: 'pointer' }}>{b.work_order_id}</span>
    )},
    { key: 'status', header: 'Status', render: (b: InspectionBatch) => (
      <StatusBadge value={b.status} variant="batch" />
    )},
    { key: 'total_inspected', header: 'Inspected', align: 'right' as const },
    { key: 'total_nonconforming', header: 'NCs', align: 'right' as const },
    { key: 'created_at', header: 'Created', render: (b: InspectionBatch) => (
      <span>{new Date(b.created_at).toLocaleDateString()}</span>
    )},
  ]

  return (
    <div>
      <PageHeader
        title="Inspection Batches"
        breadcrumbs={[{ label: 'Quality' }]}
        actions={
          canWrite ? (
            <button className="sf-btn fp-btn-primary" onClick={() => setCreating(true)}>
              + New Batch
            </button>
          ) : undefined
        }
      />

      <div className="sf-card" style={{ padding: 0 }}>
        <DataTable
          columns={columns}
          rows={batches ?? []}
          rowKey={b => b.id}
          onRowClick={b => navigate(`/quality/batches/${b.id}`)}
          emptyMessage="No inspection batches yet."
        />
      </div>

      <Modal open={creating} onClose={() => setCreating(false)} title="New Inspection Batch"
        footer={
          <>
            <button className="sf-btn" onClick={() => setCreating(false)}>Cancel</button>
            <button className="sf-btn fp-btn-primary" form="batch-form" type="submit" disabled={submitting}>
              {submitting ? 'Creating…' : 'Create'}
            </button>
          </>
        }
      >
        <form id="batch-form" onSubmit={handleCreate} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {(['work_order_id', 'machine_id', 'line_id', 'plant_id'] as const).map(field => (
            <label key={field} style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
              {field.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())} *
              <input
                className="sf-input"
                required
                value={form[field]}
                onChange={e => setForm(f => ({ ...f, [field]: e.target.value }))}
              />
            </label>
          ))}
        </form>
      </Modal>
    </div>
  )
}
