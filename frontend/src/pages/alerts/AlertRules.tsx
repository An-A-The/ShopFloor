import { useEffect, useState } from 'react'
import PageHeader from '../../components/common/PageHeader'
import LoadingSpinner from '../../components/common/LoadingSpinner'
import ErrorMessage from '../../components/common/ErrorMessage'
import Modal from '../../components/common/Modal'
import { useAuth } from '../../context/AuthContext'
import { alertsApi, type AlertRule, type AlertNotification } from '../../api/alerts'
import styles from './AlertRules.module.css'

const TEMPLATES = [
  {
    label: 'Machine Fault',
    event_type: 'machine.state.changed',
    condition_key: 'new_state',
    condition_value: 'FAULT',
  },
  {
    label: 'Unplanned Downtime',
    event_type: 'machine.downtime.started',
    condition_key: null,
    condition_value: null,
  },
  {
    label: 'Quality Failure',
    event_type: 'quality.nonconformance.created',
    condition_key: null,
    condition_value: null,
  },
  {
    label: 'Custom',
    event_type: '',
    condition_key: null,
    condition_value: null,
  },
]

interface FormState {
  name: string
  description: string
  event_type: string
  condition_key: string
  condition_value: string
  webhook_url: string
  is_active: boolean
}

const EMPTY_FORM: FormState = {
  name: '',
  description: '',
  event_type: '',
  condition_key: '',
  condition_value: '',
  webhook_url: '',
  is_active: true,
}

type Tab = 'rules' | 'history'

export default function AlertRules() {
  const { hasScope } = useAuth()
  const canManage = hasScope('alerts:manage')
  const [tab, setTab] = useState<Tab>('rules')
  const [rules, setRules] = useState<AlertRule[]>([])
  const [notifications, setNotifications] = useState<AlertNotification[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    setError(null)
    Promise.all([
      alertsApi.listRules(),
      alertsApi.listNotifications({ page_size: 50 }),
    ])
      .then(([r, n]) => { setRules(r); setNotifications(n) })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  const applyTemplate = (tpl: typeof TEMPLATES[number]) => {
    setForm(prev => ({
      ...prev,
      event_type: tpl.event_type,
      condition_key: tpl.condition_key ?? '',
      condition_value: tpl.condition_value ?? '',
      name: prev.name || tpl.label,
    }))
  }

  const handleCreate = async () => {
    setSaving(true)
    setSaveError(null)
    try {
      await alertsApi.createRule({
        name: form.name,
        description: form.description || null,
        event_type: form.event_type,
        condition_key: form.condition_key || null,
        condition_value: form.condition_value || null,
        webhook_url: form.webhook_url,
        is_active: form.is_active,
      })
      setShowCreate(false)
      setForm(EMPTY_FORM)
      load()
    } catch (e: unknown) {
      setSaveError(e instanceof Error ? e.message : 'Failed to create rule')
    } finally {
      setSaving(false)
    }
  }

  const toggleActive = async (rule: AlertRule) => {
    try {
      const updated = await alertsApi.updateRule(rule.id, { is_active: !rule.is_active })
      setRules(prev => prev.map(r => r.id === rule.id ? updated : r))
    } catch { /* non-blocking */ }
  }

  const deleteRule = async (id: string) => {
    if (!confirm('Delete this alert rule?')) return
    await alertsApi.deleteRule(id)
    setRules(prev => prev.filter(r => r.id !== id))
  }

  if (loading) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={load} />

  return (
    <div>
      <PageHeader
        title="Alert Rules"
        subtitle="Configure event-driven webhook alerts via S5"
        actions={
          canManage ? (
            <button className="sf-btn sf-btn-primary" onClick={() => setShowCreate(true)}>
              + New Rule
            </button>
          ) : undefined
        }
      />

      <div className={styles.tabs}>
        <button className={`${styles.tab} ${tab === 'rules' ? styles.tabActive : ''}`}
          onClick={() => setTab('rules')}>
          Rules ({rules.length})
        </button>
        <button className={`${styles.tab} ${tab === 'history' ? styles.tabActive : ''}`}
          onClick={() => setTab('history')}>
          Notification History ({notifications.length})
        </button>
      </div>

      {tab === 'rules' && (
        <section className="sf-card">
          {rules.length === 0 ? (
            <p className={styles.empty}>No alert rules configured. Create one to get started.</p>
          ) : (
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Event Type</th>
                  <th>Filter</th>
                  <th>Webhook</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {rules.map(rule => (
                  <tr key={rule.id}>
                    <td>
                      <div className={styles.ruleName}>{rule.name}</div>
                      {rule.description && (
                        <div className={styles.ruleDesc}>{rule.description}</div>
                      )}
                    </td>
                    <td><code className={styles.code}>{rule.event_type}</code></td>
                    <td>
                      {rule.condition_key ? (
                        <span className={styles.filter}>
                          {rule.condition_key} = {rule.condition_value}
                        </span>
                      ) : (
                        <span className={styles.noFilter}>any</span>
                      )}
                    </td>
                    <td>
                      <span className={styles.webhook} title={rule.webhook_url}>
                        {rule.webhook_url.length > 40
                          ? rule.webhook_url.slice(0, 40) + '…'
                          : rule.webhook_url}
                      </span>
                    </td>
                    <td>
                      <label className={styles.toggle}>
                        <input
                          type="checkbox"
                          checked={rule.is_active}
                          onChange={() => canManage && toggleActive(rule)}
                          disabled={!canManage}
                        />
                        <span className={styles.toggleLabel}>
                          {rule.is_active ? 'Active' : 'Inactive'}
                        </span>
                      </label>
                    </td>
                    <td>
                      {canManage && (
                        <button className={`sf-btn sf-btn-ghost ${styles.deleteBtn}`}
                          onClick={() => deleteRule(rule.id)}>
                          Delete
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}

      {tab === 'history' && (
        <section className="sf-card">
          {notifications.length === 0 ? (
            <p className={styles.empty}>No notifications delivered yet.</p>
          ) : (
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Event Type</th>
                  <th>Webhook</th>
                  <th>Status</th>
                  <th>Attempts</th>
                </tr>
              </thead>
              <tbody>
                {notifications.map(n => (
                  <tr key={n.id}>
                    <td className={styles.time}>
                      {new Date(n.created_at).toLocaleString()}
                    </td>
                    <td><code className={styles.code}>{n.event_type}</code></td>
                    <td>
                      <span className={styles.webhook} title={n.webhook_url}>
                        {n.webhook_url.length > 40
                          ? n.webhook_url.slice(0, 40) + '…'
                          : n.webhook_url}
                      </span>
                    </td>
                    <td>
                      <span className={n.status === 'DELIVERED' ? styles.delivered : styles.failed}>
                        {n.status}
                      </span>
                    </td>
                    <td>{n.attempts}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}

      <Modal open={showCreate} title="New Alert Rule" onClose={() => { setShowCreate(false); setForm(EMPTY_FORM) }}>
          <div className={styles.createForm}>
            <div className={styles.fieldRow}>
              <label>Template</label>
              <div className={styles.templates}>
                {TEMPLATES.map(tpl => (
                  <button key={tpl.label}
                    className={`sf-btn sf-btn-ghost ${form.event_type === tpl.event_type && tpl.event_type ? styles.tplActive : ''}`}
                    onClick={() => applyTemplate(tpl)}>
                    {tpl.label}
                  </button>
                ))}
              </div>
            </div>

            <div className={styles.fieldRow}>
              <label htmlFor="ar-name">Rule Name *</label>
              <input id="ar-name" className="sf-input" value={form.name}
                onChange={e => setForm(p => ({ ...p, name: e.target.value }))} />
            </div>

            <div className={styles.fieldRow}>
              <label htmlFor="ar-desc">Description</label>
              <input id="ar-desc" className="sf-input" value={form.description}
                onChange={e => setForm(p => ({ ...p, description: e.target.value }))} />
            </div>

            <div className={styles.fieldRow}>
              <label htmlFor="ar-etype">Event Type *</label>
              <input id="ar-etype" className="sf-input" value={form.event_type}
                placeholder="e.g. machine.state.changed"
                onChange={e => setForm(p => ({ ...p, event_type: e.target.value }))} />
            </div>

            <div className={styles.fieldGroup}>
              <div className={styles.fieldRow}>
                <label htmlFor="ar-ckey">Condition Key</label>
                <input id="ar-ckey" className="sf-input" value={form.condition_key}
                  placeholder="e.g. new_state"
                  onChange={e => setForm(p => ({ ...p, condition_key: e.target.value }))} />
              </div>
              <div className={styles.fieldRow}>
                <label htmlFor="ar-cval">Condition Value</label>
                <input id="ar-cval" className="sf-input" value={form.condition_value}
                  placeholder="e.g. FAULT"
                  onChange={e => setForm(p => ({ ...p, condition_value: e.target.value }))} />
              </div>
            </div>

            <div className={styles.fieldRow}>
              <label htmlFor="ar-wh">Webhook URL *</label>
              <input id="ar-wh" className="sf-input" value={form.webhook_url}
                placeholder="https://hooks.example.com/..."
                onChange={e => setForm(p => ({ ...p, webhook_url: e.target.value }))} />
            </div>

            {saveError && <p className={styles.saveError}>{saveError}</p>}

            <div className={styles.formActions}>
              <button className="sf-btn sf-btn-secondary"
                onClick={() => { setShowCreate(false); setForm(EMPTY_FORM) }}>
                Cancel
              </button>
              <button className="sf-btn sf-btn-primary"
                disabled={saving || !form.name || !form.event_type || !form.webhook_url}
                onClick={handleCreate}>
                {saving ? 'Saving…' : 'Create Rule'}
              </button>
            </div>
          </div>
        </Modal>
    </div>
  )
}
