export default function EmptyState({ title = 'No data', description }: { title?: string; description?: string }) {
  return (
    <div style={{ textAlign: 'center', padding: '48px 24px', color: 'var(--fp-text-muted)' }}>
      <div style={{ fontSize: 36, marginBottom: 8 }}>📋</div>
      <div style={{ fontWeight: 600, fontSize: 15, color: 'var(--fp-text-secondary)', marginBottom: 4 }}>{title}</div>
      {description && <div style={{ fontSize: 13 }}>{description}</div>}
    </div>
  )
}
