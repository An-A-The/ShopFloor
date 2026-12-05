import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import DataTable from '../../components/common/DataTable'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import Modal from '../../components/common/Modal'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../context/AuthContext'
import { productionApi } from '../../api/production'
import type { ProductionLine } from '../../types'

export default function ProductionLines() {
  const navigate = useNavigate()
  const { hasScope } = useAuth()
  const canWrite = hasScope('production:write')
  const { data: lines, loading, error, refetch } = useApi<ProductionLine[]>(
    () => productionApi.listLines(), []
  )
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState({ name: '', plant_id: '', description: '' })
  const [submitting, setSubmitting] = useState(false)

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault()
    setSubmitting(true)
    try {
      await productionApi.createLine({ name: form.name, plant_id: form.plant_id, description: form.description || undefined })
      setCreating(false)
      setForm({ name: '', plant_id: '', description: '' })
      refetch()
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={refetch} />

  const columns = [
    { key: 'name', header: 'Name', render: (l: ProductionLine) => (
      <span style={{ fontWeight: 600, color: 'var(--sf-blue-600)', cursor: 'pointer' }}>{l.name}</span>
    )},
    { key: 'plant_id', header: 'Plant' },
    { key: 'description', header: 'Description', render: (l: ProductionLine) => (
      <span style={{ color: 'var(--sf-text-secondary)' }}>{l.description ?? '—'}</span>
    )},
    { key: 'created_at', header: 'Created', render: (l: ProductionLine) => (
      <span>{new Date(l.created_at).toLocaleDateString()}</span>
    )},
  ]

  return (
    <div>
      <PageHeader
        title="Production Lines"
        breadcrumbs={[{ label: 'Production' }]}
        actions={
          canWrite ? (
            <button className="sf-btn fp-btn-primary" onClick={() => setCreating(true)}>
              + New Line
            </button>
          ) : undefined
        }
      />

      <div className="sf-card" style={{ padding: 0 }}>
        <DataTable
          columns={columns}
          rows={lines ?? []}
          rowKey={l => l.id}
          onRowClick={l => navigate(`/production/lines/${l.id}`)}
          emptyMessage="No production lines yet."
        />
      </div>

      <Modal open={creating} onClose={() => setCreating(false)} title="New Production Line"
        footer={
          <>
            <button className="sf-btn" onClick={() => setCreating(false)}>Cancel</button>
            <button className="sf-btn fp-btn-primary" form="line-form" type="submit" disabled={submitting}>
              {submitting ? 'Creating…' : 'Create'}
            </button>
          </>
        }
      >
        <form id="line-form" onSubmit={handleCreate} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Name *
            <input className="sf-input" required value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Plant ID *
            <input className="sf-input" required value={form.plant_id} onChange={e => setForm(f => ({ ...f, plant_id: e.target.value }))} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Description
            <input className="sf-input" value={form.description} onChange={e => setForm(f => ({ ...f, description: e.target.value }))} />
          </label>
        </form>
      </Modal>
    </div>
  )
}
