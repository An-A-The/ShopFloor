import { useEffect, useState } from 'react'
import PageHeader from '../components/common/PageHeader'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import { productionApi } from '../api/production'
import type { ProductionLine, Machine, MachineEventHistory } from '../types'
import styles from './EventTimeline.module.css'

const STATE_COLORS: Record<string, string> = {
  RUNNING: 'var(--sf-green)',
  IDLE:    'var(--sf-blue)',
  STOPPED: 'var(--sf-yellow)',
  FAULT:   'var(--sf-red)',
}

export default function EventTimeline() {
  const [lines, setLines] = useState<ProductionLine[]>([])
  const [machines, setMachines] = useState<Machine[]>([])
  const [events, setEvents] = useState<MachineEventHistory[]>([])

  const [selectedLine, setSelectedLine] = useState('')
  const [selectedMachine, setSelectedMachine] = useState('')
  const [page, setPage] = useState(1)
  const PAGE_SIZE = 50

  const [loadingLines, setLoadingLines] = useState(true)
  const [loadingMachines, setLoadingMachines] = useState(false)
  const [loadingEvents, setLoadingEvents] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [hasMore, setHasMore] = useState(false)

  useEffect(() => {
    productionApi.listLines()
      .then(ls => { setLines(ls); if (ls.length) setSelectedLine(ls[0].id) })
      .catch(e => setError(e.message))
      .finally(() => setLoadingLines(false))
  }, [])

  useEffect(() => {
    if (!selectedLine) return
    setLoadingMachines(true)
    setSelectedMachine('')
    setEvents([])
    productionApi.listMachines(selectedLine)
      .then(ms => { setMachines(ms); if (ms.length) setSelectedMachine(ms[0].id) })
      .catch(e => setError(e.message))
      .finally(() => setLoadingMachines(false))
  }, [selectedLine])

  useEffect(() => {
    if (!selectedMachine) return
    setLoadingEvents(true)
    setPage(1)
    productionApi.getMachineEventHistory(selectedMachine, { page: 1, page_size: PAGE_SIZE })
      .then(evs => { setEvents(evs); setHasMore(evs.length === PAGE_SIZE) })
      .catch(e => setError(e.message))
      .finally(() => setLoadingEvents(false))
  }, [selectedMachine])

  const loadMore = () => {
    if (loadingEvents || !selectedMachine) return
    const nextPage = page + 1
    setLoadingEvents(true)
    productionApi.getMachineEventHistory(selectedMachine, { page: nextPage, page_size: PAGE_SIZE })
      .then(evs => {
        setEvents(prev => [...prev, ...evs])
        setPage(nextPage)
        setHasMore(evs.length === PAGE_SIZE)
      })
      .catch(e => setError(e.message))
      .finally(() => setLoadingEvents(false))
  }

  if (loadingLines) return <LoadingSpinner />
  if (error) return <ErrorMessage message={error} onRetry={() => window.location.reload()} />

  const selectedMachineObj = machines.find(m => m.id === selectedMachine)

  return (
    <div>
      <PageHeader
        title="Event Timeline"
        subtitle="Chronological machine state event log"
      />

      <div className={styles.selectors}>
        <div className={styles.selectorGroup}>
          <label htmlFor="et-line">Production Line</label>
          <select id="et-line" className="sf-input" value={selectedLine}
            onChange={e => setSelectedLine(e.target.value)}>
            {lines.map(l => (
              <option key={l.id} value={l.id}>{l.name}</option>
            ))}
          </select>
        </div>
        <div className={styles.selectorGroup}>
          <label htmlFor="et-machine">Machine</label>
          <select id="et-machine" className="sf-input" value={selectedMachine}
            onChange={e => setSelectedMachine(e.target.value)}
            disabled={loadingMachines || machines.length === 0}>
            {loadingMachines && <option>Loading…</option>}
            {machines.map(m => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
        </div>
      </div>

      {selectedMachineObj && (
        <div className={styles.machineInfo}>
          <span className={styles.machineInfoLabel}>Machine:</span>
          <strong>{selectedMachineObj.name}</strong>
          <span className={styles.sep}>·</span>
          <span className={styles.machineInfoLabel}>Type:</span>
          <span>{selectedMachineObj.machine_type}</span>
          {selectedMachineObj.serial_number && (
            <>
              <span className={styles.sep}>·</span>
              <span className={styles.machineInfoLabel}>S/N:</span>
              <span>{selectedMachineObj.serial_number}</span>
            </>
          )}
        </div>
      )}

      <section className="sf-card">
        {loadingEvents && events.length === 0 ? (
          <LoadingSpinner />
        ) : events.length === 0 ? (
          <p className={styles.empty}>No events recorded for this machine.</p>
        ) : (
          <>
            <div className={styles.timeline}>
              {events.map((ev, i) => {
                const color = STATE_COLORS[ev.new_state] || 'var(--sf-text-muted)'
                const isFirst = i === 0

                return (
                  <div key={ev.event_id} className={styles.timelineRow}>
                    <div className={styles.timelineLine}>
                      <div className={styles.dot} style={{ background: color }} />
                      {!isFirst && <div className={styles.connector} />}
                    </div>
                    <div className={styles.timelineContent}>
                      <div className={styles.eventHeader}>
                        <span className={styles.newState} style={{ color }}>
                          {ev.new_state}
                        </span>
                        {ev.previous_state && (
                          <span className={styles.prevState}>
                            from {ev.previous_state}
                          </span>
                        )}
                        <span className={styles.eventTime}>
                          {ev.event_time
                            ? new Date(ev.event_time).toLocaleString()
                            : '—'}
                        </span>
                      </div>
                      {(ev.operator_id || ev.notes) && (
                        <div className={styles.eventMeta}>
                          {ev.operator_id && <span>Op: {ev.operator_id}</span>}
                          {ev.notes && <span className={styles.notes}>{ev.notes}</span>}
                        </div>
                      )}
                      <div className={styles.eventId}>
                        ID: <code>{ev.event_id.slice(0, 16)}…</code>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>

            {hasMore && (
              <div className={styles.loadMoreRow}>
                <button className="sf-btn sf-btn-secondary"
                  disabled={loadingEvents}
                  onClick={loadMore}>
                  {loadingEvents ? 'Loading…' : 'Load More'}
                </button>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  )
}
