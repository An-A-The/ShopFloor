import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import DataTable from '../../components/common/DataTable'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import Modal from '../../components/common/Modal'
import { useApi } from '../../hooks/useApi'
import { productionApi } from '../../api/production'
import type { Machine } from '../../types'

export default function MachineList() {
  const { lineId } = useParams<{ lineId: string }>()
  const navigate = useNavigate()
  const { data: machines, loading, error, refetch } = useApi<Machine[]>(
    () => productionApi.listMachines(lineId!), [lineId]
  )
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState({ name: '', machine_type: '', plant_id: '' })
  const [submitting, setSubmitting] = useState(false)

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault()
    setSubmitting(true)
    try {
      await productionApi.createMachine({ line_id: lineId!, plant_id: form.plant_id, name: form.name, machine_type: form.machine_type })
      setCreating(false)
      setForm({ name: '', machine_type: '', plant_id: '' })
      refetch()
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={refetch} />

  const columns = [
    { key: 'name', header: 'Machine', render: (m: Machine) => (
      <span style={{ fontWeight: 600, color: 'var(--sf-blue-600)', cursor: 'pointer' }}>{m.name}</span>
    )},
    { key: 'machine_type', header: 'Type', render: (m: Machine) => (
      <span>{m.machine_type ?? '—'}</span>
    )},
    { key: 'plant_id', header: 'Plant' },
    { key: 'created_at', header: 'Created', render: (m: Machine) => (
      <span>{new Date(m.created_at).toLocaleDateString()}</span>
    )},
  ]

  return (
    <div>
      <PageHeader
        title="Machines"
        breadcrumbs={[
          { label: 'Production', href: '/production' },
          { label: `Line ${lineId?.slice(0, 8)}…` },
        ]}
        actions={
          <button className="sf-btn fp-btn-primary" onClick={() => setCreating(true)}>
            + Add Machine
          </button>
        }
      />

      <div className="sf-card" style={{ padding: 0 }}>
        <DataTable
          columns={columns}
          rows={machines ?? []}
          rowKey={m => m.id}
          onRowClick={m => navigate(`/production/machines/${m.id}`)}
          emptyMessage="No machines on this line."
        />
      </div>

      <Modal open={creating} onClose={() => setCreating(false)} title="Add Machine"
        footer={
          <>
            <button className="sf-btn" onClick={() => setCreating(false)}>Cancel</button>
            <button className="sf-btn fp-btn-primary" form="machine-form" type="submit" disabled={submitting}>
              {submitting ? 'Adding…' : 'Add'}
            </button>
          </>
        }
      >
        <form id="machine-form" onSubmit={handleCreate} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Name *
            <input className="sf-input" required value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Type
            <input className="sf-input" value={form.machine_type} onChange={e => setForm(f => ({ ...f, machine_type: e.target.value }))} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Plant ID *
            <input className="sf-input" required value={form.plant_id} onChange={e => setForm(f => ({ ...f, plant_id: e.target.value }))} />
          </label>
        </form>
      </Modal>
    </div>
  )
}
