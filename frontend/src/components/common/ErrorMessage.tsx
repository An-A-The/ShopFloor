export default function ErrorMessage({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" style={{
      display: 'flex', alignItems: 'center', gap: 10,
      padding: '10px 14px', borderRadius: 'var(--sf-radius)',
      background: 'var(--sf-red-bg)', border: '1px solid var(--sf-red)',
      color: 'var(--sf-red)', fontSize: 13,
    }}>
      <span>⚠</span>
      <span style={{ flex: 1 }}>{message}</span>
      {onRetry && (
        <button onClick={onRetry} className="sf-btn" style={{ fontSize: 12, padding: '3px 10px' }}>
          Retry
        </button>
      )}
    </div>
  )
}
