import { useState } from 'react'
import { useParams } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import DataTable from '../../components/common/DataTable'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import StatusBadge from '../../components/common/StatusBadge'
import Modal from '../../components/common/Modal'
import { useApi } from '../../hooks/useApi'
import { useAuth } from '../../context/AuthContext'
import { incidentsApi } from '../../api/incidents'
import type { Incident, CorrectiveAction, AuditHistoryEntry, IncidentStatus } from '../../types'
import styles from './IncidentDetail.module.css'

const VALID_TRANSITIONS: Record<IncidentStatus, IncidentStatus | null> = {
  OPEN: 'INVESTIGATING',
  INVESTIGATING: 'RESOLVED',
  RESOLVED: 'CLOSED',
  CLOSED: null,
}

export default function IncidentDetail() {
  const { incidentId } = useParams<{ incidentId: string }>()
  const { hasScope } = useAuth()
  const canWrite = hasScope('incidents:write')

  const { data: incident, loading, error, refetch } = useApi<Incident>(
    () => incidentsApi.get(incidentId!), [incidentId]
  )
  const { data: cas, refetch: refetchCAs } = useApi<CorrectiveAction[]>(
    () => incidentsApi.listCAs(incidentId!), [incidentId]
  )
  const { data: audit } = useApi<AuditHistoryEntry[]>(
    () => incidentsApi.getAuditHistory(incidentId!), [incidentId]
  )

  const [transitioning, setTransitioning] = useState(false)
  const [assigning, setAssigning] = useState(false)
  const [addingCA, setAddingCA] = useState(false)
  const [assignee, setAssignee] = useState('')
  const [caForm, setCaForm] = useState({ action_type: '', description: '', assigned_to: '', due_date: '' })
  const [submitting, setSubmitting] = useState(false)

  async function handleTransition() {
    if (!incident) return
    const next = VALID_TRANSITIONS[incident.status]
    if (!next) return
    setSubmitting(true)
    try {
      await incidentsApi.transition(incidentId!, next)
      refetch()
    } finally {
      setSubmitting(false)
      setTransitioning(false)
    }
  }

  async function handleAssign(e: React.FormEvent) {
    e.preventDefault()
    setSubmitting(true)
    try {
      await incidentsApi.assign(incidentId!, assignee)
      setAssigning(false)
      refetch()
    } finally {
      setSubmitting(false)
    }
  }

  async function handleCreateCA(e: React.FormEvent) {
    e.preventDefault()
    setSubmitting(true)
    try {
      await incidentsApi.createCA(incidentId!, {
        action_type: caForm.action_type,
        description: caForm.description,
        assigned_to: caForm.assigned_to || undefined,
        due_date: caForm.due_date || undefined,
      })
      setAddingCA(false)
      setCaForm({ action_type: '', description: '', assigned_to: '', due_date: '' })
      refetchCAs()
    } finally {
      setSubmitting(false)
    }
  }

  async function handleCompleteCA(caId: string) {
    await incidentsApi.completeCA(incidentId!, caId)
    refetchCAs()
  }

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} />
  if (!incident) return null

  const nextStatus = VALID_TRANSITIONS[incident.status]

  const caColumns = [
    { key: 'description', header: 'Description' },
    { key: 'action_type', header: 'Type' },
    { key: 'status', header: 'Status', render: (ca: CorrectiveAction) => <StatusBadge value={ca.status} variant="ca" /> },
    { key: 'assigned_to', header: 'Assigned', render: (ca: CorrectiveAction) => <span>{ca.assigned_to ?? '—'}</span> },
    { key: 'due_date', header: 'Due', render: (ca: CorrectiveAction) => <span>{ca.due_date ? new Date(ca.due_date).toLocaleDateString() : '—'}</span> },
    { key: 'actions', header: '', render: (ca: CorrectiveAction) => ca.status === 'OPEN' && canWrite ? (
      <button className="sf-btn" style={{ fontSize: 12, padding: '3px 10px' }}
        onClick={e => { e.stopPropagation(); handleCompleteCA(ca.id) }}>
        Complete
      </button>
    ) : null },
  ]

  const auditColumns = [
    { key: 'action', header: 'Action' },
    { key: 'old_value', header: 'From', render: (a: AuditHistoryEntry) => <span>{a.old_value ?? '—'}</span> },
    { key: 'new_value', header: 'To', render: (a: AuditHistoryEntry) => <span>{a.new_value ?? '—'}</span> },
    { key: 'actor', header: 'Actor', render: (a: AuditHistoryEntry) => <span>{a.actor ?? '—'}</span> },
    { key: 'timestamp', header: 'Time', render: (a: AuditHistoryEntry) => <span>{new Date(a.timestamp).toLocaleString()}</span> },
  ]

  return (
    <div>
      <PageHeader
        title={incident.title}
        breadcrumbs={[
          { label: 'Incidents', href: '/incidents' },
          { label: incident.title },
        ]}
        actions={
          <div style={{ display: 'flex', gap: 8 }}>
            {canWrite && <button className="sf-btn" onClick={() => setAssigning(true)}>Assign</button>}
            {canWrite && nextStatus && (
              <button className="sf-btn fp-btn-primary" onClick={() => setTransitioning(true)}>
                → {nextStatus}
              </button>
            )}
          </div>
        }
      />

      <div className={styles.infoGrid}>
        {[
          { label: 'Status', value: <StatusBadge value={incident.status} variant="incident" /> },
          { label: 'Severity', value: <StatusBadge value={incident.severity} variant="incseverity" /> },
          { label: 'Type', value: incident.incident_type },
          { label: 'Assigned To', value: incident.assigned_to ?? '—' },
          { label: 'Machine', value: incident.machine_id ?? '—' },
          { label: 'Line', value: incident.line_id ?? '—' },
          { label: 'Opened', value: new Date(incident.opened_at).toLocaleString() },
          { label: 'Resolved', value: incident.resolved_at ? new Date(incident.resolved_at).toLocaleString() : '—' },
        ].map(({ label, value }) => (
          <div key={label} className={styles.infoItem}>
            <span className={styles.infoLabel}>{label}</span>
            <span className={styles.infoValue}>{value}</span>
          </div>
        ))}
      </div>

      {incident.description && (
        <div className="sf-card" style={{ marginBottom: 16 }}>
          <h3 style={{ fontSize: 13, fontWeight: 600, color: 'var(--sf-text-secondary)', textTransform: 'uppercase', letterSpacing: 0.4, margin: '0 0 8px' }}>Description</h3>
          <p style={{ fontSize: 13.5, color: 'var(--sf-text-primary)', margin: 0 }}>{incident.description}</p>
        </div>
      )}

      <div className="sf-card" style={{ padding: 0, marginBottom: 16 }}>
        <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--sf-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontWeight: 600, fontSize: 13 }}>Corrective Actions</span>
          {canWrite && (
            <button className="sf-btn fp-btn-primary" style={{ fontSize: 12, padding: '4px 12px' }} onClick={() => setAddingCA(true)}>
              + Add
            </button>
          )}
        </div>
        <DataTable
          columns={caColumns}
          rows={cas ?? []}
          rowKey={ca => ca.id}
          emptyMessage="No corrective actions yet."
        />
      </div>

      <div className="sf-card" style={{ padding: 0 }}>
        <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--sf-border)', fontWeight: 600, fontSize: 13 }}>
          Audit History
        </div>
        <DataTable
          columns={auditColumns}
          rows={audit ?? []}
          rowKey={a => a.id}
          emptyMessage="No audit history."
        />
      </div>

      {/* Transition confirmation */}
      <Modal open={transitioning} onClose={() => setTransitioning(false)} title={`Transition to ${nextStatus}`}
        footer={
          <>
            <button className="sf-btn" onClick={() => setTransitioning(false)}>Cancel</button>
            <button className="sf-btn fp-btn-primary" onClick={handleTransition} disabled={submitting}>
              {submitting ? 'Updating…' : 'Confirm'}
            </button>
          </>
        }
      >
        <p style={{ margin: 0, fontSize: 14 }}>
          Move incident from <strong>{incident.status}</strong> to <strong>{nextStatus}</strong>?
        </p>
      </Modal>

      {/* Assign modal */}
      <Modal open={assigning} onClose={() => setAssigning(false)} title="Assign Incident"
        footer={
          <>
            <button className="sf-btn" onClick={() => setAssigning(false)}>Cancel</button>
            <button className="sf-btn fp-btn-primary" form="assign-form" type="submit" disabled={submitting}>
              {submitting ? 'Assigning…' : 'Assign'}
            </button>
          </>
        }
      >
        <form id="assign-form" onSubmit={handleAssign}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Assignee *
            <input className="sf-input" required value={assignee} onChange={e => setAssignee(e.target.value)} placeholder="Employee ID or name" />
          </label>
        </form>
      </Modal>

      {/* Add CA modal */}
      <Modal open={addingCA} onClose={() => setAddingCA(false)} title="Add Corrective Action"
        footer={
          <>
            <button className="sf-btn" onClick={() => setAddingCA(false)}>Cancel</button>
            <button className="sf-btn fp-btn-primary" form="ca-form" type="submit" disabled={submitting}>
              {submitting ? 'Adding…' : 'Add'}
            </button>
          </>
        }
      >
        <form id="ca-form" onSubmit={handleCreateCA} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Action Type *
            <input className="sf-input" required value={caForm.action_type} onChange={e => setCaForm(f => ({ ...f, action_type: e.target.value }))} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Description *
            <textarea className="sf-input" required value={caForm.description} onChange={e => setCaForm(f => ({ ...f, description: e.target.value }))} rows={3} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Assigned To
            <input className="sf-input" value={caForm.assigned_to} onChange={e => setCaForm(f => ({ ...f, assigned_to: e.target.value }))} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
            Due Date
            <input className="sf-input" type="date" value={caForm.due_date} onChange={e => setCaForm(f => ({ ...f, due_date: e.target.value }))} />
          </label>
        </form>
      </Modal>
    </div>
  )
}
