import { useState, useEffect, useCallback, useRef } from 'react'
import { ApiError } from '../api/client'

interface UseApiState<T> {
  data: T | null
  loading: boolean
  error: string | null
}

/** Simple hook that calls an async loader on mount and when deps change. */
export function useApi<T>(
  loader: () => Promise<T>,
  deps: unknown[] = [],
): UseApiState<T> & { refetch: () => void } {
  const [state, setState] = useState<UseApiState<T>>({ data: null, loading: true, error: null })
  const loaderRef = useRef(loader)
  loaderRef.current = loader

  const refetch = useCallback(() => {
    setState(s => ({ ...s, loading: true, error: null }))
    loaderRef.current()
      .then(data => setState({ data, loading: false, error: null }))
      .catch(err => {
        const msg = err instanceof ApiError ? err.detail : String(err)
        setState(s => ({ ...s, loading: false, error: msg }))
      })
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  useEffect(() => { refetch() }, [refetch])

  return { ...state, refetch }
}

/** Polls a loader every `intervalMs` milliseconds. */
export function usePolling<T>(
  loader: () => Promise<T>,
  intervalMs: number,
  deps: unknown[] = [],
): UseApiState<T> & { refetch: () => void } {
  const result = useApi<T>(loader, deps)
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    intervalRef.current = setInterval(() => { result.refetch() }, intervalMs)
    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current)
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intervalMs, ...deps])

  return result
}
