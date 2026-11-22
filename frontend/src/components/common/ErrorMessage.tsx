export default function ErrorMessage({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" style={{
      display: 'flex', alignItems: 'center', gap: 10,
      padding: '10px 14px', borderRadius: 'var(--fp-radius)',
      background: 'var(--fp-red-bg)', border: '1px solid var(--fp-red)',
      color: 'var(--fp-red)', fontSize: 13,
    }}>
      <span>⚠</span>
      <span style={{ flex: 1 }}>{message}</span>
      {onRetry && (
        <button onClick={onRetry} className="fp-btn" style={{ fontSize: 12, padding: '3px 10px' }}>
          Retry
        </button>
      )}
    </div>
  )
}
