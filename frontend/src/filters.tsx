import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, typeLabel, type FilterOptions, type Filters } from './api'
import { useData } from './hooks'

type Ctx = { f: Filters; set: (k: keyof Filters, v: string) => void; clear: () => void }
const FiltersCtx = createContext<Ctx>({ f: {}, set: () => {}, clear: () => {} })
export const useFilters = () => useContext(FiltersCtx)

const KEY = 'cred_filters'

/** Global Team / Role / Type filters, remembered across pages and reloads. */
export function FiltersProvider({ children }: { children: ReactNode }) {
  const [f, setF] = useState<Filters>(() => {
    try { return JSON.parse(localStorage.getItem(KEY) ?? '{}') } catch { return {} }
  })
  useEffect(() => { localStorage.setItem(KEY, JSON.stringify(f)) }, [f])
  const value = useMemo<Ctx>(() => ({
    f,
    set: (k, v) => setF((cur) => ({ ...cur, [k]: v || undefined })),
    clear: () => setF({}),
  }), [f])
  return <FiltersCtx.Provider value={value}>{children}</FiltersCtx.Provider>
}

function Pick({ label, value, options, onChange, title }: {
  label: string; value?: string; options: { value: string; text: string }[]; onChange: (v: string) => void; title?: string
}) {
  // keep a stale saved value selectable so the bar never silently hides an active filter
  const opts = value && !options.some((o) => o.value === value) ? [...options, { value, text: value }] : options
  return (
    <label className="filter" title={title}>{label}{' '}
      <select value={value ?? ''} onChange={(e) => onChange(e.target.value)}>
        <option value="">All</option>
        {opts.map((o) => <option key={o.value} value={o.value}>{o.text}</option>)}
      </select>
    </label>
  )
}

export function FilterBar() {
  const { f, set, clear } = useFilters()
  const opts = useData<FilterOptions>(() => api.filters(), [])
  const o = opts.data ?? { teams: [], roles: [], types: [] }
  const active = !!(f.team || f.role || f.type)
  return (
    <div className={`filterbar${active ? ' on' : ''}`}>
      <span className="fb-title">Filters</span>
      <Pick label="Team" value={f.team} options={o.teams.map((t) => ({ value: t, text: t }))} onChange={(v) => set('team', v)}
        title="Limits every page to people on this team" />
      <Pick label="Role" value={f.role} options={o.roles.map((r) => ({ value: r, text: r }))} onChange={(v) => set('role', v)}
        title="Limits every page to people in this role" />
      <Pick label="Credential type" value={f.type} options={o.types.map((t) => ({ value: t, text: typeLabel(t) }))} onChange={(v) => set('type', v)}
        title="Narrows credential lists and totals (Expiring, Catalog, Recently earned…). Journey stages always use the exact credentials in the journey, so they are not affected." />
      {active && <button className="linklike" onClick={clear}>Clear</button>}
    </div>
  )
}
