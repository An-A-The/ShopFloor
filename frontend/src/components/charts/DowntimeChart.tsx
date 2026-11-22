import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from 'recharts'
import type { IntelDowntimeRecord } from '../../types'

interface DowntimeChartProps {
  records: IntelDowntimeRecord[]
  height?: number
}

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds}s`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`
  return `${(seconds / 3600).toFixed(1)}h`
}

export default function DowntimeChart({ records, height = 200 }: DowntimeChartProps) {
  const data = records
    .filter(r => r.started_at && r.ended_at)
    .slice(0, 20)
    .map(r => {
      const start = new Date(r.started_at).getTime()
      const end = new Date(r.ended_at!).getTime()
      const durationSeconds = Math.round((end - start) / 1000)
      return {
        label: r.downtime_reason_code ?? r.downtime_category ?? 'Unknown',
        duration: durationSeconds,
        category: r.downtime_category,
      }
    })
    .sort((a, b) => b.duration - a.duration)
    .slice(0, 10)

  if (data.length === 0) {
    return <div style={{ height, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--fp-text-muted)', fontSize: 13 }}>No downtime records</div>
  }

  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 20, top: 4, bottom: 4 }}>
        <XAxis
          type="number"
          tickFormatter={formatDuration}
          tick={{ fontSize: 11, fill: 'var(--fp-text-muted)' }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          type="category"
          dataKey="label"
          width={120}
          tick={{ fontSize: 11, fill: 'var(--fp-text-secondary)' }}
          axisLine={false}
          tickLine={false}
        />
        <Tooltip
          formatter={(v) => [formatDuration((v as number) ?? 0), 'Duration']}
          contentStyle={{ fontSize: 12, background: 'var(--fp-surface)', border: '1px solid var(--fp-border)', borderRadius: 4 }}
        />
        <Bar dataKey="duration" radius={[0, 3, 3, 0]} isAnimationActive={false}>
          {data.map((entry, i) => (
            <Cell key={i} fill={entry.category === 'UNPLANNED' ? 'var(--fp-red)' : 'var(--fp-yellow)'} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}
