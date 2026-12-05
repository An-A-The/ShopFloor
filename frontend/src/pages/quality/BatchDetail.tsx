import { useState } from 'react'
import { useParams } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import DataTable from '../../components/common/DataTable'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import Modal from '../../components/common/Modal'
import StatusBadge from '../../components/common/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { qualityApi } from '../../api/quality'
import type { InspectionBatch, InspectionRecord } from '../../types'

export default function BatchDetail() {
  const { batchId } = useParams<{ batchId: string }>()
  const { data: batch, loading, error, refetch } = useApi<InspectionBatch>(
    () => qualityApi.getBatch(batchId!), [batchId]
  )
  const { data: records, refetch: refetchRecords } = useApi<InspectionRecord[]>(
    () => qualityApi.listResults(batchId!), [batchId]
  )

  const [submitting, setSubmitting] = useState(false)
  const [addingResult, setAddingResult] = useState(false)
  const [form, setForm] = useState({ operator_id: '', inspected_quantity: '', conforming_quantity: '' })

  async function handleClose() {
    setSubmitting(true)
    try {
      await qualityApi.closeBatch(batchId!)
      refetch()
    } finally {
      setSubmitting(false)
    }
  }

  async function handleSubmitResult(e: React.FormEvent) {
    e.preventDefault()
    setSubmitting(true)
    const inspected = parseInt(form.inspected_quantity)
    const conforming = parseInt(form.conforming_quantity)
    try {
      await qualityApi.submitResult(batchId!, {
        inspected_quantity: inspected,
        conforming_quantity: conforming,
        nonconforming_quantity: Math.max(0, inspected - conforming),
        operator_id: form.operator_id || undefined,
      })
      setAddingResult(false)
      setForm({ operator_id: '', inspected_quantity: '', conforming_quantity: '' })
      refetchRecords()
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} />

  const resultColumns = [
    { key: 'inspected_quantity', header: 'Inspected', align: 'right' as const },
    { key: 'conforming_quantity', header: 'Conforming', align: 'right' as const },
    { key: 'nonconforming_quantity', header: 'NCs', align: 'right' as const },
    { key: 'operator_id', header: 'Operator', render: (r: InspectionRecord) => <span>{r.operator_id ?? '—'}</span> },
    { key: 'inspection_time', header: 'Time', render: (r: InspectionRecord) => (
      <span>{new Date(r.inspection_time).toLocaleString()}</span>
    )},
  ]

  return (
    <div>
      <PageHeader
        title={`Batch ${batch?.work_order_id ?? batchId}`}
        breadcrumbs={[
          { label: 'Quality', href: '/quality/batches' },
          { label: 'Batches', href: '/quality/batches' },
          { label: batch?.work_order_id ?? batchId! },
        ]}
        actions={
          <>
            {batch?.status === 'OPEN' && (
              <>
                <button className="sf-btn fp-btn-primary" onClick={() => setAddingResult(true)}>
                  + Add Result
                </button>
                <button className="sf-btn" onClick={handleClose} disabled={submitting}>
                  Close Batch
                </button>
              </>
            )}
          </>
        }
      />

      {batch && (
        <div className="sf-card" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', gap: 32, flexWrap: 'wrap' }}>
            {[
              { label: 'Work Order', value: batch.work_order_id },
              { label: 'Status', value: <StatusBadge value={batch.status} variant="batch" /> },
              { label: 'Total Inspected', value: batch.total_inspected ?? 0 },
              { label: 'Total Conforming', value: batch.total_conforming ?? 0 },
              { label: 'Total NCs', value: batch.total_nonconforming ?? 0 },
            ].map(({ label, value }) => (
              <div key={label} style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                <span style={{ fontSize: 11, color: 'var(--sf-text-muted)', textTransform: 'uppercase', letterSpacing: '0.4px' }}>{label}</span>
                <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--sf-text-primary)' }}>{value}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="sf-card" style={{ padding: 0 }}>
        <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--sf-border)', fontWeight: 600, fontSize: 13 }}>
          Inspection Records
        </div>
        <DataTable
          columns={resultColumns}
          rows={records ?? []}
          rowKey={r => r.id}
          emptyMessage="No results recorded yet."
        />
      </div>

      <Modal open={addingResult} onClose={() => setAddingResult(false)} title="Add Inspection Result"
        footer={
          <>
            <button className="sf-btn" onClick={() => setAddingResult(false)}>Cancel</button>
            <button className="sf-btn fp-btn-primary" form="result-form" type="submit" disabled={submitting}>
              {submitting ? 'Submitting…' : 'Submit'}
            </button>
          </>
        }
      >
        <form id="result-form" onSubmit={handleSubmitResult} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Total Inspected *
            <input className="sf-input" type="number" required value={form.inspected_quantity} onChange={e => setForm(f => ({ ...f, inspected_quantity: e.target.value }))} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Conforming *
            <input className="sf-input" type="number" required value={form.conforming_quantity} onChange={e => setForm(f => ({ ...f, conforming_quantity: e.target.value }))} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Operator ID
            <input className="sf-input" value={form.operator_id} onChange={e => setForm(f => ({ ...f, operator_id: e.target.value }))} />
          </label>
        </form>
      </Modal>
    </div>
  )
}
