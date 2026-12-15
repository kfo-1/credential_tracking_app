import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type RefreshResult, type RosterRow } from './api'
import { Async, useData } from './hooks'

const EMPTY = { name: '', transcript_url: '', team: '', role: '', notes: '' }

export function Roster() {
  const [version, setVersion] = useState(0)
  const roster = useData(() => api.roster(), [version])
  const [form, setForm] = useState(EMPTY)
  const [formError, setFormError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [force, setForce] = useState(false)
  const [queue, setQueue] = useState<string[] | null>(null) // ids in the current refresh run
  const [current, setCurrent] = useState<string | null>(null)
  const [done, setDone] = useState(0)
  const [results, setResults] = useState<Record<string, RefreshResult>>({})
  const [runError, setRunError] = useState<string | null>(null)

  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })

  async function add(refreshAfter: boolean) {
    setFormError(null)
    setSaving(true)
    try {
      const row = await api.addPerson(form)
      setForm(EMPTY)
      setVersion((v) => v + 1)
      if (refreshAfter && row.urls.length) void refresh([row.person_id])
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e))
    } finally {
      setSaving(false)
    }
  }

  async function refresh(ids: string[]) {
    setRunError(null)
    setQueue(ids)
    setDone(0)
    setResults((r) => Object.fromEntries(Object.entries(r).filter(([k]) => !ids.includes(k))))
    try {
      // one request per person so progress and results show up as each finishes
      for (const [i, id] of ids.entries()) {
        setCurrent(id)
        const [res] = await api.refreshPeople([id], force)
        setResults((r) => ({ ...r, [id]: res }))
        setDone(i + 1)
        setVersion((v) => v + 1)
      }
    } catch (e) {
      setRunError(e instanceof Error ? e.message : String(e))
    } finally {
      setQueue(null)
      setCurrent(null)
    }
  }

  const toggle = (id: string) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const busy = queue !== null

  return (
    <>
      <h1>Roster</h1>
      <p className="muted">People are saved to <code>config/roster.csv</code>. Refresh scrapes the transcript;
        unless “Force” is ticked, it skips anyone whose credential count hasn’t changed.</p>

      <section className="card">
        <h2>Add a person</h2>
        <form className="roster-form" onSubmit={(e) => { e.preventDefault(); void add(false) }}>
          <label>Name *<input value={form.name} onChange={set('name')} required /></label>
          <label>Transcript URL(s)<textarea rows={2} value={form.transcript_url} onChange={set('transcript_url')}
            placeholder={'One per line, one per site, e.g.\nhttps://credentials.databricks.com/profile/…/transcript'} /></label>
          <label>Team<input value={form.team} onChange={set('team')} /></label>
          <label>Role<input value={form.role} onChange={set('role')} /></label>
          <label>Notes<input value={form.notes} onChange={set('notes')} /></label>
          <div className="roster-actions">
            <button type="submit" disabled={saving || busy || !form.name.trim()}>Add</button>
            <button type="button" disabled={saving || busy || !form.name.trim() || !form.transcript_url.trim()}
              onClick={() => void add(true)}>Add &amp; refresh</button>
          </div>
        </form>
        {formError && <p className="error">{formError}</p>}
      </section>

      <Async state={roster}>
        {(rows: RosterRow[]) => (
          <section className="card">
            <div className="roster-bar">
              <h2>People ({rows.length})</h2>
              <label className="inline"><input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} /> Force
                (ignore count check)</label>
              <button disabled={busy || picked.size === 0} onClick={() => void refresh([...picked])}>
                Refresh selected ({picked.size})</button>
              <button disabled={busy} onClick={() => void refresh(rows.map((r) => r.person_id))}>Refresh all</button>
              {busy && <span className="progress"><span className="spinner" aria-hidden />Refreshing {Math.min(done + 1, queue.length)} of {queue.length}… (~10–30s each)</span>}
            </div>
            {runError && <p className="error">{runError}</p>}
            <table>
              <thead><tr>
                <th><input type="checkbox" aria-label="Select all" checked={picked.size === rows.length && rows.length > 0}
                  onChange={(e) => setPicked(e.target.checked ? new Set(rows.map((r) => r.person_id)) : new Set())} /></th>
                <th>Name</th><th>Team</th><th>Role</th><th>Sources (credentials)</th><th>Total</th><th>Last refreshed</th><th>Result</th><th></th>
              </tr></thead>
              <tbody>
                {rows.map((r) => {
                  const res = results[r.person_id]
                  return (
                    <tr key={r.person_id}>
                      <td><input type="checkbox" aria-label={`Select ${r.name}`} checked={picked.has(r.person_id)} onChange={() => toggle(r.person_id)} /></td>
                      <td><Link to={`/person/${r.person_id}`}>{r.name}</Link></td>
                      <td>{r.team}</td><td>{r.role}</td>
                      <td><Sources row={r} disabled={busy} onChange={() => setVersion((v) => v + 1)} /></td>
                      <td>{r.credential_count ?? <span className="muted">never scraped</span>}</td>
                      <td>{r.scraped_at ? r.scraped_at.replace('T', ' ').slice(0, 16) : '—'}</td>
                      <td>{current === r.person_id ? <span className="progress"><span className="spinner" aria-hidden />scraping…</span>
                        : queue?.includes(r.person_id) && !res ? <span className="muted">queued</span>
                        : res ? <span className={res.status === 'failed' ? 'error' : 'muted'}>{res.status}: {res.message}</span> : ''}</td>
                      <td><button disabled={busy || r.urls.length === 0} title={r.urls.length ? '' : 'No transcript URL'}
                        onClick={() => void refresh([r.person_id])}>Refresh</button></td>
                    </tr>)
                })}
              </tbody>
            </table>
          </section>)}
      </Async>
    </>
  )
}

/** The URLs on one roster row: one chip per site with its stored count, remove (×) and add. */
function Sources({ row, disabled, onChange }: { row: RosterRow; disabled: boolean; onChange: () => void }) {
  const [adding, setAdding] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const urls = row.urls.map((u) => u.url)

  async function save(next: string[]) {
    setErr(null)
    try {
      await api.setUrls(row.person_id, next)
      setAdding('')
      onChange()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div className="sources">
      {row.urls.map((u) => (
        <span className="chip source" key={u.url} title={u.url}>
          {u.source} ({u.count ?? '–'})
          <button className="x" disabled={disabled} aria-label={`Remove ${u.source}`}
            onClick={() => void save(urls.filter((x) => x !== u.url))}>×</button>
        </span>))}
      <form onSubmit={(e) => { e.preventDefault(); if (adding.trim()) void save([...urls, adding.trim()]) }}>
        <input value={adding} onChange={(e) => setAdding(e.target.value)} placeholder="+ add URL" disabled={disabled} aria-label={`Add URL for ${row.name}`} />
      </form>
      {err && <div className="error">{err}</div>}
    </div>
  )
}
