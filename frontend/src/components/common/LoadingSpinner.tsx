export default function LoadingSpinner({ size = 'md', label = 'Loading…' }: { size?: 'sm' | 'md' | 'lg'; label?: string }) {
  const px = size === 'sm' ? 18 : size === 'lg' ? 40 : 28
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10, padding: 24 }} role="status" aria-label={label}>
      <svg width={px} height={px} viewBox="0 0 24 24" fill="none" aria-hidden>
        <circle cx="12" cy="12" r="10" stroke="var(--sf-border)" strokeWidth="3" />
        <path d="M12 2a10 10 0 0 1 10 10" stroke="var(--sf-blue-600)" strokeWidth="3" strokeLinecap="round">
          <animateTransform attributeName="transform" type="rotate" from="0 12 12" to="360 12 12" dur="0.75s" repeatCount="indefinite" />
        </path>
      </svg>
      <span style={{ fontSize: 13, color: 'var(--sf-text-muted)' }}>{label}</span>
    </div>
  )
}
