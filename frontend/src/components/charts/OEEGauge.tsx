import { RadialBarChart, RadialBar, Cell, ResponsiveContainer } from 'recharts'
import type { OEEResult } from '../../types'

interface OEEGaugeProps {
  result: OEEResult
  size?: number
}

function GaugeRing({ value, color, label, pct }: { value: string; color: string; label: string; pct: number }) {
  const data = [{ value: pct }, { value: 100 - pct }]
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
      <div style={{ width: 72, height: 72, position: 'relative' }}>
        <ResponsiveContainer width="100%" height="100%">
          <RadialBarChart
            innerRadius="65%"
            outerRadius="100%"
            data={data}
            startAngle={90}
            endAngle={-270}
          >
            <RadialBar dataKey="value" cornerRadius={4} isAnimationActive={false}>
              <Cell fill={color} />
              <Cell fill="var(--fp-border)" />
            </RadialBar>
          </RadialBarChart>
        </ResponsiveContainer>
        <div style={{
          position: 'absolute', inset: 0,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          fontSize: 11, fontWeight: 700, color: 'var(--fp-text-primary)'
        }}>
          {value}
        </div>
      </div>
      <span style={{ fontSize: 10, color: 'var(--fp-text-secondary)', textTransform: 'uppercase', letterSpacing: '0.4px' }}>
        {label}
      </span>
    </div>
  )
}

function pct(v: number | null | undefined): number {
  return v != null ? Math.round(v * 100) : 0
}
function fmt(v: number | null | undefined): string {
  return v != null ? `${Math.round(v * 100)}%` : 'N/A'
}

export default function OEEGauge({ result }: OEEGaugeProps) {
  const oeePct = pct(result.oee)
  const oeeColor = oeePct >= 85 ? 'var(--fp-green)' : oeePct >= 65 ? 'var(--fp-yellow)' : 'var(--fp-red)'

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16 }}>
      {/* Main OEE ring */}
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
        <div style={{ width: 110, height: 110, position: 'relative' }}>
          <ResponsiveContainer width="100%" height="100%">
            <RadialBarChart
              innerRadius="60%"
              outerRadius="100%"
              data={[{ value: oeePct }, { value: 100 - oeePct }]}
              startAngle={90}
              endAngle={-270}
            >
              <RadialBar dataKey="value" cornerRadius={6} isAnimationActive={false}>
                <Cell fill={oeeColor} />
                <Cell fill="var(--fp-border)" />
              </RadialBar>
            </RadialBarChart>
          </ResponsiveContainer>
          <div style={{
            position: 'absolute', inset: 0,
            display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
          }}>
            <span style={{ fontSize: 20, fontWeight: 800, color: oeeColor }}>{fmt(result.oee)}</span>
            <span style={{ fontSize: 9, color: 'var(--fp-text-muted)', textTransform: 'uppercase', letterSpacing: 1 }}>OEE</span>
          </div>
        </div>
        <span style={{
          fontSize: 10, fontWeight: 600,
          color: result.data_quality === 'FULL' ? 'var(--fp-green)' :
                 result.data_quality === 'PARTIAL' ? 'var(--fp-yellow)' : 'var(--fp-text-muted)',
          textTransform: 'uppercase', letterSpacing: 0.5
        }}>
          {result.data_quality}
        </span>
      </div>

      {/* Component rings */}
      <div style={{ display: 'flex', gap: 16 }}>
        <GaugeRing value={fmt(result.availability)} pct={pct(result.availability)}
          color="var(--fp-blue-600)" label="Avail." />
        <GaugeRing value={fmt(result.performance)} pct={pct(result.performance)}
          color="var(--fp-green)" label="Perf." />
        <GaugeRing value={fmt(result.quality)} pct={pct(result.quality)}
          color="var(--fp-yellow)" label="Qual." />
      </div>
    </div>
  )
}
