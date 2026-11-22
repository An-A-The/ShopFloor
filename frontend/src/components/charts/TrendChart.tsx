import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend } from 'recharts'

export interface TrendSeries {
  key: string
  label: string
  color: string
}

interface TrendChartProps {
  data: Record<string, unknown>[]
  series: TrendSeries[]
  xKey: string
  xFormatter?: (v: string) => string
  yFormatter?: (v: number) => string
  height?: number
}

export default function TrendChart({ data, series, xKey, xFormatter, yFormatter, height = 200 }: TrendChartProps) {
  if (data.length === 0) {
    return <div style={{ height, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--fp-text-muted)', fontSize: 13 }}>No trend data</div>
  }
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ left: 0, right: 8, top: 4, bottom: 4 }}>
        <CartesianGrid stroke="var(--fp-border-light)" strokeDasharray="3 3" />
        <XAxis
          dataKey={xKey}
          tickFormatter={xFormatter}
          tick={{ fontSize: 11, fill: 'var(--fp-text-muted)' }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          tickFormatter={yFormatter}
          tick={{ fontSize: 11, fill: 'var(--fp-text-muted)' }}
          axisLine={false}
          tickLine={false}
          width={40}
        />
        <Tooltip
          formatter={(v, name) => [yFormatter ? yFormatter(v as number) : v, name]}
          contentStyle={{ fontSize: 12, background: 'var(--fp-surface)', border: '1px solid var(--fp-border)', borderRadius: 4 }}
        />
        {series.length > 1 && <Legend iconSize={10} wrapperStyle={{ fontSize: 11 }} />}
        {series.map(s => (
          <Line
            key={s.key}
            dataKey={s.key}
            name={s.label}
            stroke={s.color}
            strokeWidth={2}
            dot={false}
            isAnimationActive={false}
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  )
}
