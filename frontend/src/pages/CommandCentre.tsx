import { useEffect, useRef, useState } from 'react'
import PageHeader from '../components/common/PageHeader'
import StatusBadge from '../components/common/StatusBadge'
import styles from './CommandCentre.module.css'

interface LiveEvent {
  machine_id: string
  line_id: string
  plant_id: string
  new_state: string
  previous_state: string
  occurred_at: string
  type?: string
}

interface MachineCard {
  machine_id: string
  line_id: string
  state: string
  since: string
}

const MAX_FEED = 60

export default function CommandCentre() {
  const [connected, setConnected] = useState(false)
  const [cards, setCards] = useState<Map<string, MachineCard>>(new Map())
  const [feed, setFeed] = useState<LiveEvent[]>([])
  const esRef = useRef<EventSource | null>(null)
  const feedRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const token = sessionStorage.getItem('fp_token') ?? ''
    const es = new EventSource(`/api/production/machine-events/stream?access_token=${encodeURIComponent(token)}`)
    esRef.current = es

    es.onopen = () => setConnected(true)
    es.onerror = () => setConnected(false)

    es.onmessage = (e) => {
      let data: LiveEvent
      try { data = JSON.parse(e.data) } catch { return }

      if (data.type === 'connected') { setConnected(true); return }
      if (data.type === 'heartbeat') return

      setCards(prev => {
        const next = new Map(prev)
        next.set(data.machine_id, {
          machine_id: data.machine_id,
          line_id: data.line_id,
          state: data.new_state,
          since: data.occurred_at,
        })
        return next
      })

      setFeed(prev => [data, ...prev].slice(0, MAX_FEED))
    }

    return () => { es.close(); setConnected(false) }
  }, [])

  useEffect(() => {
    if (feedRef.current) feedRef.current.scrollTop = 0
  }, [feed.length])

  const machineList = Array.from(cards.values())
  const running = machineList.filter(m => m.state === 'RUNNING').length
  const fault = machineList.filter(m => m.state === 'FAULT').length
  const stopped = machineList.filter(m => m.state === 'STOPPED').length
  const idle = machineList.filter(m => m.state === 'IDLE').length

  return (
    <div>
      <PageHeader
        title="Live Command Centre"
        subtitle="Real-time machine state stream via SSE"
        actions={
          <span className={`${styles.indicator} ${connected ? styles.indicatorOn : styles.indicatorOff}`}>
            {connected ? '● Live' : '○ Disconnected'}
          </span>
        }
      />

      <div className={styles.summary}>
        <div className={`${styles.summaryChip} ${styles.running}`}>{running} Running</div>
        <div className={`${styles.summaryChip} ${styles.idle}`}>{idle} Idle</div>
        <div className={`${styles.summaryChip} ${styles.stopped}`}>{stopped} Stopped</div>
        <div className={`${styles.summaryChip} ${styles.fault}`}>{fault} Fault</div>
        <div className={styles.summaryChip}>{machineList.length} Seen</div>
      </div>

      <div className={styles.layout}>
        <section className="sf-card">
          <h2 className={styles.sectionTitle}>Machine States</h2>
          {machineList.length === 0 ? (
            <p className={styles.empty}>
              {connected
                ? 'Waiting for first event — trigger a state change via the Simulator.'
                : 'Connecting to event stream…'}
            </p>
          ) : (
            <div className={styles.cardGrid}>
              {machineList.map(m => (
                <div key={m.machine_id} className={`${styles.machineCard} ${styles[`state_${m.state}`]}`}>
                  <div className={styles.machineId} title={m.machine_id}>
                    {m.machine_id.slice(0, 8)}…
                  </div>
                  <div className={styles.machineState}>
                    <StatusBadge value={m.state} variant="machine" />
                  </div>
                  <div className={styles.machineMeta}>
                    Line {m.line_id.slice(0, 8)}…
                  </div>
                  <div className={styles.machineSince}>
                    {new Date(m.since).toLocaleTimeString()}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="sf-card">
          <h2 className={styles.sectionTitle}>Event Feed</h2>
          <div className={styles.feed} ref={feedRef}>
            {feed.length === 0 ? (
              <p className={styles.empty}>No events yet.</p>
            ) : (
              feed.map((ev, i) => (
                <div key={i} className={styles.feedRow}>
                  <span className={styles.feedTime}>
                    {new Date(ev.occurred_at).toLocaleTimeString()}
                  </span>
                  <span className={styles.feedMachine} title={ev.machine_id}>
                    {ev.machine_id.slice(0, 8)}…
                  </span>
                  <span className={styles.feedTransition}>
                    <span className={styles[`stateTag_${ev.previous_state}`]}>
                      {ev.previous_state || '—'}
                    </span>
                    {' → '}
                    <span className={styles[`stateTag_${ev.new_state}`]}>
                      {ev.new_state}
                    </span>
                  </span>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
