import { useEffect, useState, type ReactNode } from 'react'
import { EXPIRY_LABEL } from './api'

export function useData<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setError(null)
    load().then((d) => live && setData(d), (e) => live && setError(String(e)))
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return { data, error, loading: data === null && error === null }
}

export function Async<T>({ state, children }: {
  state: { data: T | null; error: string | null; loading: boolean }
  children: (d: T) => ReactNode
}) {
  if (state.error) return <p className="error">Could not load: {state.error}</p>
  if (state.loading || state.data === null) return <p className="muted">Loading…</p>
  return <>{children(state.data)}</>
}

export function ExpiryChip({ status }: { status: string | null | undefined }) {
  if (!status) return null
  return <span className={`chip ${status}`}>{EXPIRY_LABEL[status]}</span>
}
