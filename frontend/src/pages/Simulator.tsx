import { useState } from 'react'
import PageHeader from '../components/common/PageHeader'
import KPICard from '../components/common/KPICard'
import { IconHandover, IconShield, IconWarning } from '../components/common/Icons'
import { productionApi } from '../api/production'
import { qualityApi } from '../api/quality'
import { useApi } from '../hooks/useApi'
import { useAuth } from '../context/AuthContext'
import type { ProductionLine, Machine, MachineState, InspectionBatch } from '../types'
import styles from './Simulator.module.css'

interface EventLog {
  id: string
  ts: string
  type: string
  payload: string
  status: 'ok' | 'err'
}

const MACHINE_STATES: MachineState[] = ['RUNNING', 'IDLE', 'STOPPED', 'FAULT']

export default function Simulator() {
  const { hasScope } = useAuth()
  const canWriteProd = hasScope('production:write')
  const canWriteQuality = hasScope('quality:write')
  const { data: lines } = useApi<ProductionLine[]>(() => productionApi.listLines(), [])
  const [selectedLine, setSelectedLine] = useState('')
  const { data: machines } = useApi<Machine[]>(
    () => selectedLine ? productionApi.listMachines(selectedLine) : Promise.resolve([]),
    [selectedLine]
  )
  const { data: batches } = useApi<InspectionBatch[]>(() => qualityApi.listBatches({ status: 'OPEN' }), [])

  const [selectedMachine, setSelectedMachine] = useState('')
  const [state, setState] = useState<MachineState>('RUNNING')
  const [downReason, setDownReason] = useState('EQUIPMENT_FAILURE')
  const [downCategory, setDownCategory] = useState('UNPLANNED')
  const [logs, setLogs] = useState<EventLog[]>([])
  const [sending, setSending] = useState(false)

  // Quality fields
  const [batchId, setBatchId] = useState('')
  const [inspectedQty, setInspectedQty] = useState('100')
  const [conformingQty, setConformingQty] = useState('95')
  const [ncSeverity, setNcSeverity] = useState('MINOR')
  const [ncDefect, setNcDefect] = useState('DIMENSIONAL')
  const [ncQty, setNcQty] = useState('5')

  const selectedMachineObj = machines?.find(m => m.id === selectedMachine)

  function addLog(type: string, payload: unknown, ok: boolean) {
    setLogs(prev => [{
      id: crypto.randomUUID(),
      ts: new Date().toLocaleTimeString(),
      type,
      payload: JSON.stringify(payload, null, 2),
      status: ok ? 'ok' : 'err',
    }, ...prev.slice(0, 29)])
  }

  async function sendMachineStateChange() {
    if (!selectedMachineObj) return
    setSending(true)
    const body = {
      event_id: crypto.randomUUID(),
      machine_id: selectedMachineObj.id,
      line_id: selectedMachineObj.line_id,
      plant_id: selectedMachineObj.plant_id,
      new_state: state,
      event_time: new Date().toISOString(),
    }
    try {
      const r = await productionApi.ingestEvent(body)
      addLog('machine.state_changed', r, true)
    } catch (e: unknown) {
      addLog('machine.state_changed', { error: String(e), body }, false)
    } finally {
      setSending(false)
    }
  }

  async function sendDowntimeStarted() {
    if (!selectedMachineObj) return
    setSending(true)
    const body = {
      event_id: crypto.randomUUID(),
      machine_id: selectedMachineObj.id,
      line_id: selectedMachineObj.line_id,
      plant_id: selectedMachineObj.plant_id,
      new_state: 'FAULT' as MachineState,
      event_time: new Date().toISOString(),
      downtime_reason_code: downReason,
      downtime_category: downCategory,
    }
    try {
      const r = await productionApi.ingestEvent(body)
      addLog('machine.downtime_started', r, true)
    } catch (e: unknown) {
      addLog('machine.downtime_started', { error: String(e), body }, false)
    } finally {
      setSending(false)
    }
  }

  async function sendDowntimeEnded() {
    if (!selectedMachineObj) return
    setSending(true)
    const body = {
      event_id: crypto.randomUUID(),
      machine_id: selectedMachineObj.id,
      line_id: selectedMachineObj.line_id,
      plant_id: selectedMachineObj.plant_id,
      new_state: 'RUNNING' as MachineState,
      event_time: new Date().toISOString(),
    }
    try {
      const r = await productionApi.ingestEvent(body)
      addLog('machine.downtime_ended', r, true)
    } catch (e: unknown) {
      addLog('machine.downtime_ended', { error: String(e), body }, false)
    } finally {
      setSending(false)
    }
  }

  async function submitInspectionResult() {
    if (!batchId) return
    setSending(true)
    const inspected = parseInt(inspectedQty)
    const conforming = parseInt(conformingQty)
    try {
      const r = await qualityApi.submitResult(batchId, {
        inspected_quantity: inspected,
        conforming_quantity: conforming,
        nonconforming_quantity: Math.max(0, inspected - conforming),
        operator_id: selectedMachineObj?.id,
      })
      addLog('quality.inspection_result', r, true)
    } catch (e: unknown) {
      addLog('quality.inspection_result', { error: String(e) }, false)
    } finally {
      setSending(false)
    }
  }

  async function raiseNonconformance() {
    if (!batchId) return
    setSending(true)
    // First we need an inspection record ID to raise an NC against.
    // Submit a quick result to get a record ID, then raise NC on it.
    try {
      const record = await qualityApi.submitResult(batchId, {
        inspected_quantity: parseInt(ncQty),
        conforming_quantity: 0,
        nonconforming_quantity: parseInt(ncQty),
      })
      const r = await qualityApi.raiseNc(record.id, {
        defect_category: ncDefect,
        severity: ncSeverity,
        quantity_affected: parseInt(ncQty),
      })
      addLog('quality.nonconformance_raised', r, true)
    } catch (e: unknown) {
      addLog('quality.nonconformance_raised', { error: String(e) }, false)
    } finally {
      setSending(false)
    }
  }

  const successCount = logs.filter(l => l.status === 'ok').length
  const errCount = logs.filter(l => l.status === 'err').length

  return (
    <div>
      <PageHeader
        title="Machine Simulator"
        subtitle="Inject machine events and quality records to test the full data pipeline"
      />

      <div className={styles.kpiRow}>
        <KPICard label="Events Sent" value={logs.length} icon={<IconHandover />} />
        <KPICard label="Successful" value={successCount} icon={<IconShield />} color={logs.length > 0 && successCount === logs.length ? 'green' : 'default'} />
        <KPICard label="Errors" value={errCount} icon={<IconWarning />} color={errCount > 0 ? 'red' : 'default'} />
      </div>

      <div className={styles.grid}>
        <div>
          {/* Target selection */}
          <div className="sf-card" style={{ marginBottom: 16 }}>
            <h3 className={styles.sectionTitle}>Target Machine</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <label style={{ fontSize: 13 }}>
                Production Line
                <select className="sf-input" style={{ display: 'block', marginTop: 4, width: '100%' }}
                  value={selectedLine} onChange={e => { setSelectedLine(e.target.value); setSelectedMachine('') }}>
                  <option value="">— Select line —</option>
                  {(lines ?? []).map(l => <option key={l.id} value={l.id}>{l.name}</option>)}
                </select>
              </label>
              <label style={{ fontSize: 13 }}>
                Machine
                <select className="sf-input" style={{ display: 'block', marginTop: 4, width: '100%' }}
                  value={selectedMachine} onChange={e => setSelectedMachine(e.target.value)} disabled={!selectedLine}>
                  <option value="">— Select machine —</option>
                  {(machines ?? []).map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select>
              </label>
            </div>
          </div>

          {/* Machine event buttons */}
          <div className="sf-card" style={{ marginBottom: 16 }}>
            <h3 className={styles.sectionTitle}>Machine Events</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div>
                <div style={{ fontSize: 12, color: 'var(--sf-text-secondary)', marginBottom: 4 }}>State</div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {MACHINE_STATES.map(s => (
                    <button
                      key={s}
                      className={`sf-btn ${state === s ? styles.activeState : ''}`}
                      onClick={() => setState(s)}
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
              <button className="sf-btn fp-btn-primary" onClick={sendMachineStateChange} disabled={!selectedMachine || sending || !canWriteProd} title={!canWriteProd ? 'Requires operator or admin role' : undefined}>
                Send State Change → {state}
              </button>

              <div style={{ borderTop: '1px solid var(--sf-border)', paddingTop: 12 }}>
                <div style={{ fontSize: 12, color: 'var(--sf-text-secondary)', marginBottom: 4 }}>Downtime Reason</div>
                <input className="sf-input" style={{ marginBottom: 8 }}
                  value={downReason} onChange={e => setDownReason(e.target.value)} />
                <div style={{ fontSize: 12, color: 'var(--sf-text-secondary)', marginBottom: 4 }}>Category</div>
                <select className="sf-input" style={{ marginBottom: 8 }}
                  value={downCategory} onChange={e => setDownCategory(e.target.value)}>
                  <option>UNPLANNED</option>
                  <option>PLANNED</option>
                </select>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button className="sf-btn fp-btn-primary" style={{ flex: 1 }} onClick={sendDowntimeStarted} disabled={!selectedMachine || sending || !canWriteProd} title={!canWriteProd ? 'Requires operator or admin role' : undefined}>
                    Downtime Started
                  </button>
                  <button className="sf-btn" style={{ flex: 1 }} onClick={sendDowntimeEnded} disabled={!selectedMachine || sending || !canWriteProd} title={!canWriteProd ? 'Requires operator or admin role' : undefined}>
                    Downtime Ended
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Quality events */}
          <div className="sf-card">
            <h3 className={styles.sectionTitle}>Quality Events</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <label style={{ fontSize: 13 }}>
                Batch
                <select className="sf-input" style={{ display: 'block', marginTop: 4 }}
                  value={batchId} onChange={e => setBatchId(e.target.value)}>
                  <option value="">— Select open batch —</option>
                  {(batches ?? []).map(b => <option key={b.id} value={b.id}>{b.work_order_id}</option>)}
                </select>
              </label>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <label style={{ fontSize: 12 }}>Total Inspected
                  <input className="sf-input" style={{ display: 'block', marginTop: 2 }} type="number" value={inspectedQty} onChange={e => setInspectedQty(e.target.value)} />
                </label>
                <label style={{ fontSize: 12 }}>Conforming
                  <input className="sf-input" style={{ display: 'block', marginTop: 2 }} type="number" value={conformingQty} onChange={e => setConformingQty(e.target.value)} />
                </label>
              </div>
              <button className="sf-btn fp-btn-primary" onClick={submitInspectionResult} disabled={!batchId || sending || !canWriteQuality} title={!canWriteQuality ? 'Requires operator or admin role' : undefined}>
                Submit Inspection Result
              </button>

              <div style={{ borderTop: '1px solid var(--sf-border)', paddingTop: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                  <label style={{ fontSize: 12 }}>Defect Category
                    <input className="sf-input" style={{ display: 'block', marginTop: 2 }} value={ncDefect} onChange={e => setNcDefect(e.target.value)} />
                  </label>
                  <label style={{ fontSize: 12 }}>Quantity NC
                    <input className="sf-input" style={{ display: 'block', marginTop: 2 }} type="number" value={ncQty} onChange={e => setNcQty(e.target.value)} />
                  </label>
                </div>
                <label style={{ fontSize: 12 }}>
                  Severity
                  <select className="sf-input" style={{ display: 'block', marginTop: 2 }} value={ncSeverity} onChange={e => setNcSeverity(e.target.value)}>
                    {['OBSERVATION', 'MINOR', 'MAJOR', 'CRITICAL'].map(s => <option key={s}>{s}</option>)}
                  </select>
                </label>
                <button className="sf-btn fp-btn-primary" onClick={raiseNonconformance} disabled={!batchId || sending || !canWriteQuality} title={!canWriteQuality ? 'Requires operator or admin role' : undefined}>
                  Raise Nonconformance
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Event log */}
        <div className="sf-card" style={{ padding: 0, display: 'flex', flexDirection: 'column', maxHeight: 700 }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--sf-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontWeight: 600, fontSize: 13 }}>Event Log</span>
            <button className="sf-btn" style={{ fontSize: 12, padding: '3px 10px' }} onClick={() => setLogs([])}>Clear</button>
          </div>
          <div style={{ flex: 1, overflowY: 'auto', padding: 12 }}>
            {logs.length === 0 ? (
              <div style={{ textAlign: 'center', color: 'var(--sf-text-muted)', fontSize: 13, padding: '32px 0' }}>
                No events sent yet.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {logs.map(log => (
                  <div key={log.id} className={`${styles.logEntry} ${log.status === 'ok' ? styles.logOk : styles.logErr}`}>
                    <div className={styles.logHeader}>
                      <span className={styles.logType}>{log.type}</span>
                      <span className={styles.logTs}>{log.ts}</span>
                      <span className={log.status === 'ok' ? styles.logStatusOk : styles.logStatusErr}>
                        {log.status === 'ok' ? '✓' : '✗'}
                      </span>
                    </div>
                    <pre className={styles.logPayload}>{log.payload}</pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
