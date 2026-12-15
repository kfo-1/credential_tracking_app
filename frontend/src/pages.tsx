import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api, EXPIRY_LABEL, EXPIRY_ORDER, typeLabel, type Cred, type StageCount } from './api'
import { useFilters } from './filters'
import { Async, ExpiryChip, useData } from './hooks'

const fmt = (iso: string | null) => (iso ? new Date(iso + (iso.length === 10 ? 'T00:00' : '')).toLocaleDateString() : '—')

function useParam(name: string) { return useSearchParams()[0].get(name) ?? undefined }

function SelectFilter({ label, param, options, allLabel }: {
  label: string; param: string; options: { value: string; text: string }[]; allLabel: string
}) {
  const [sp, setSp] = useSearchParams()
  if (!options.length) return null
  return (
    <label className="filter">{label}{' '}
      <select value={sp.get(param) ?? ''} onChange={(e) => {
        const n = new URLSearchParams(sp)
        e.target.value ? n.set(param, e.target.value) : n.delete(param)
        setSp(n)
      }}>
        <option value="">{allLabel}</option>
        {options.map((o) => <option key={o.value} value={o.value}>{o.text}</option>)}
      </select>
    </label>
  )
}
function Bars({ rows }: { rows: { label: string; n: number; to?: string; onClick?: () => void }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.n))
  return (
    <div className="bars">{rows.map((r) => (
      <div className="bar-row" key={r.label}>
        <span className="bar-label">{r.to ? <Link to={r.to} onClick={r.onClick}>{r.label}</Link> : r.label}</span>
        <span className="bar-track"><span className="bar-fill" style={{ width: `${(r.n / max) * 100}%` }} /></span>
        <span className="bar-n">{r.n}</span>
      </div>))}
    </div>
  )
}

function ExpiryChips({ counts, to }: { counts: Record<string, number>; to: string }) {
  return (
    <div className="chips">
      {EXPIRY_ORDER.map((k) => <span key={k} className={`chip ${k}`}>{EXPIRY_LABEL[k]}: {counts[k] ?? 0}</span>)}
      <Link to={to}>View all →</Link>
    </div>
  )
}

// ---------------------------------------------------------------- Home
export function Home() {
  const { f, set } = useFilters()
  const s = useData(() => api.summary(f), [f.team, f.role, f.type])
  return (
    <Async state={s}>{(d) => (<>
      <div className="head"><h1>Credential kick-off</h1></div>
      <p className="muted">Everything at a glance. Last refreshed {fmt(d.health.last_refreshed)}.</p>
      <div className="cards">
        <div className="card"><div className="num">{d.people}</div><div className="lab">People tracked</div><div className="sub">{d.teams} team{d.teams === 1 ? '' : 's'}</div></div>
        <Link className="card" to="/catalog" onClick={() => set('type', 'certification')}><div className="num">{d.certifications_valid}</div><div className="lab">Certifications</div>
          <div className="sub">{d.certifications_total - d.certifications_valid} expired · {d.certifications_total} all-time</div></Link>
        <div className="card"><div className="num">{d.people_with_certs}</div><div className="lab">People with a valid cert</div>
          <div className="sub">{d.people ? Math.round((d.people_with_certs / d.people) * 100) : 0}% of {d.people} tracked</div></div>
        <div className="card"><div className="num">{d.credentials_valid}</div><div className="lab">Valid credentials held</div><div className="sub">{d.distinct_credentials} distinct names</div></div>
        <div className="card"><div className="num">{d.issued_30}</div><div className="lab">Earned, last 30 days</div><div className="sub">{d.issued_90} in the last 90</div></div>
        <div className="card"><div className="num">{EXPIRY_ORDER.reduce((n, k) => n + (d.expiring[k] ?? 0), 0)}</div><div className="lab">Expiring or just expired</div><div className="sub">within 90 days</div></div>
      </div>

      <h2>Journeys</h2>
      <div className="cards wide">{d.journey_cards.map((j) => (
        <Link key={j.key} className="card" to={`/journey/${j.key}`}>
          <div className="lab big">{j.name}</div>
          {j.description && <div className="sub">{j.description}</div>}
          <JourneyMini stages={j.stages} />
          <div className="sub">{j.completed} of {j.total} complete{j.expiring ? ` · ${j.expiring} with expiring credentials` : ''}</div>
        </Link>))}
        {d.group_cards.map((g) => (
          <Link key={g.key} className="card" to={`/group/${g.key}`}>
            <div className="lab big">{g.name}</div>
            <div className="sub">{g.experts} {g.experts === 1 ? 'person is' : 'people are'} an expert in at least one variation</div>
            <table className="inline"><tbody>{g.tracks.map((t) => (
              <tr key={t.key}><td>{t.label}</td><td>{t.completed} expert</td><td>{t.in_progress} in progress</td></tr>))}</tbody></table>
          </Link>))}
      </div>

      <div className="two-col">
        <div><h2>Valid credentials by type</h2>
          <Bars rows={d.by_type.map((t) => ({ label: typeLabel(t.type), n: t.count, to: '/catalog', onClick: () => set('type', t.type) }))} /></div>
        <div><h2>People by team</h2>
          <Bars rows={d.by_team.map((t) => ({ label: t.team, n: t.count }))} /></div>
      </div>

      <h2>Expiring soon</h2>
      <ExpiryChips counts={d.expiring} to={`/expiring`} />

      <h2>Recently earned</h2>
      {d.recent.length === 0 ? <p className="muted">No credentials yet. Run <code>python -m backend refresh</code>.</p> : (
        <table><thead><tr><th>Person</th><th>Credential</th><th>Type</th><th>Issued</th></tr></thead>
          <tbody>{d.recent.map((r, i) => (
            <tr key={i}><td><Link to={`/person/${r.person_id}`}>{r.person}</Link></td><td>{r.credential}</td>
              <td>{typeLabel(r.type)}</td><td>{fmt(r.issued_on)}</td></tr>))}</tbody></table>)}

      {(d.health.no_transcript > 0 || d.health.never_scraped > 0) && (
        <div className="callout warn"><strong>Data health</strong>
          <ul>
            {d.health.no_transcript > 0 && <li>{d.health.no_transcript} {d.health.no_transcript === 1 ? 'person has' : 'people have'} no transcript URL in the roster.</li>}
            {d.health.never_scraped > 0 && <li>{d.health.never_scraped} {d.health.never_scraped === 1 ? 'person has' : 'people have'} not been scraped yet. Run <code>python -m backend refresh</code>.</li>}
          </ul></div>)}
    </>)}</Async>
  )
}

function JourneyMini({ stages }: { stages: StageCount[] }) {
  return (
    <div className="mini">{stages.map((st) => (
      <div key={st.key ?? 'none'} className={`mini-seg${st.key === null ? ' none' : ''}`}>
        <div className="mini-n">{st.count}</div><div className="mini-l">{st.label.replace(' completed', '').replace(' status achieved', '')}</div>
      </div>))}
    </div>
  )
}

// ---------------------------------------------------------------- Journey
export function JourneyOverview() {
  const { journey = '' } = useParams()
  const { f } = useFilters()
  const s = useData(() => api.overview(journey, f), [journey, f.team, f.role])
  const exp = useData(() => api.expiring(journey, undefined, { team: f.team, role: f.role }), [journey, f.team, f.role])
  return (
    <Async state={s}>{(o) => {
      const expCount = EXPIRY_ORDER.reduce((n, k) => n + (o.expiring[k] ?? 0), 0)
      return (<>
        <p><Link to={o.journey.group ? `/group/${o.journey.group}` : `/`}>← {o.journey.group ? o.journey.group_name : 'Kick-off'}</Link></p>
        <div className="head"><h1>{o.journey.name}</h1></div>
        <p className="muted">Each person counts once, in the highest stage they currently hold. Last refreshed {fmt(o.last_refreshed)}.</p>
        <div className="cards">
          <div className="card total"><div className="num">{o.total}</div><div className="lab">Total tracked</div></div>
          {o.stages.map((st) => (
            <Link key={st.key ?? 'none'} className={`card${st.key === null ? ' none' : ''}`} to={`/journey/${journey}/stage/${st.key ?? 'none'}`}>
              <div className="num">{st.count}</div>
              <div className="lab">{st.label}</div>
              {st.key !== null && <div className="sub">{st.reached} reached at least this stage</div>}
            </Link>
          ))}
        </div>
        <h2>Distribution</h2>
        <Bars rows={o.stages.map((st) => ({ label: st.label, n: st.count }))} />
        <h2>Expiring soon <span className="muted">({expCount})</span></h2>
        <ExpiryChips counts={o.expiring} to={`/expiring?journey=${journey}`} />
        <Async state={exp}>{(rows) => rows.length === 0 ? <p className="muted">Nothing expiring in the next 90 days.</p> : (
          <table><thead><tr><th>Person</th><th>Credential</th><th>Expires</th><th></th></tr></thead>
            <tbody>{rows.slice(0, 5).map((r) => (
              <tr key={r.person_id + r.credential}>
                <td><Link to={`/person/${r.person_id}`}>{r.person}</Link></td><td>{r.credential}</td>
                <td>{fmt(r.expires_on)}</td><td><ExpiryChip status={r.status} /></td>
              </tr>))}</tbody></table>
        )}</Async>
      </>)
    }}</Async>
  )
}

export function StageList() {
  const { journey = '', key = 'none' } = useParams()
  const { f } = useFilters()
  const s = useData(() => api.people(journey, key, f), [journey, key, f.team, f.role])
  const ov = useData(() => api.overview(journey, {}), [journey])
  const label = ov.data?.stages.find((x) => (x.key ?? 'none') === key)?.label ?? key
  return (<>
    <p><Link to={`/journey/${journey}`}>← {ov.data?.journey.name ?? 'Journey'}</Link></p>
    <div className="head"><h1>{label}</h1></div>
    <Async state={s}>{(rows) => rows.length === 0 ? <p className="muted">Nobody is in this stage.</p> : (
      <table><thead><tr><th>Name</th><th>Team</th><th>Up for</th><th>Has</th><th></th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.person_id}>
            <td><Link to={`/person/${r.person_id}`}>{r.name}</Link></td><td>{r.team}</td>
            <td>{r.next_stage?.label ?? <span className="muted">Final stage</span>}</td>
            <td>{r.next_stage ? `${r.next_stage.have} of ${r.next_stage.needed}` : ''}</td>
            <td><ExpiryChip status={r.expiry} /></td>
          </tr>))}</tbody></table>
    )}</Async>
  </>)
}

// ---------------------------------------------------------------- Person
function CredList({ items }: { items: Cred[] }) {
  return <ul>{items.map((c) => (
    <li key={c.name}>{c.name} <span className="muted">expires {c.expires_on ? fmt(c.expires_on) : 'never'}</span> <ExpiryChip status={c.expiry} /></li>
  ))}</ul>
}

export function Person() {
  const { id = '' } = useParams()
  const type = useFilters().f.type
  const s = useData(async () => {
    const js = await api.journeys()
    const details = await Promise.all(js.map((j) => api.person(id, j.key)))
    return js.map((j, i) => ({ journey: j, d: details[i] }))
  }, [id])
  return (<>
    <p><Link to="/">← Kick-off</Link></p>
    <Async state={s}>{(all) => {
      const first = all[0]?.d
      if (!first) return <p className="muted">No journeys defined.</p>
      const creds = first.credentials.filter((c) => !type || c.credential_type === type)
      return (<>
        <h1>{first.person.name}</h1>
        <p className="muted">{[first.person.team, first.person.role].filter(Boolean).join(' · ')}
          {first.person.transcript_url && <> · <a href={first.person.transcript_url} target="_blank" rel="noreferrer">Transcript ↗</a></>}
          {first.person.scraped_at && <> · checked {fmt(first.person.scraped_at)}</>}</p>
        {all.filter(({ d }) => d.stage_key !== null || d.stages.some((st) => st.held.length)).map(({ journey, d }) => (
          <section key={journey.key}>
            <h2><Link to={`/journey/${journey.key}`}>{journey.name}</Link></h2>
            <div className="callout">
              <div className="lab">Current stage</div><div className="big">{d.stage_label}</div>
              {d.next_stage ? (<>
                <div className="lab">Up for: {d.next_stage.label}</div>
                <p>Needs {d.next_stage.needed} of the following (has {d.next_stage.held.length}):</p>
                <ul>{d.next_stage.missing.map((m) => <li key={m}>{m}</li>)}</ul>
              </>) : <div className="lab">Final stage reached 🎉</div>}
              {d.skipped.length > 0 && <p className="muted">Note: no current qualifying credential for {d.skipped.join(', ')}.</p>}
            </div>
            {d.stages.map((st) => (
              <div key={st.key} className="stage">
                <strong>{st.complete ? '✓' : '○'} {st.label}</strong> <span className="muted">needs {st.needed}</span>
                {st.held.length ? <CredList items={st.held} /> : null}
              </div>))}
          </section>))}
        {all.some(({ d }) => d.stage_key === null && !d.stages.some((st) => st.held.length)) && (
          <p className="muted">Not started: {all.filter(({ d }) => d.stage_key === null && !d.stages.some((st) => st.held.length))
            .map(({ journey }, i) => <span key={journey.key}>{i > 0 && ', '}<Link to={`/journey/${journey.key}`}>{journey.name}</Link></span>)}</p>)}
        <div className="head"><h2>All credentials <span className="muted">({creds.length}{type ? `, ${typeLabel(type)} only` : ''})</span></h2>
          </div>
        <table><thead><tr><th>Credential</th><th>Type</th><th>Issued</th><th>Expires</th><th></th></tr></thead>
          <tbody>{creds.map((c, i) => (
            <tr key={c.name + i} className={c.valid ? '' : 'dim'}>
              <td>{c.name}{c.effective === false && <span className="muted"> (superseded)</span>}</td>
              <td>{typeLabel(c.credential_type)}</td>
              <td>{fmt(c.issued_on)}</td><td>{c.expires_on ? fmt(c.expires_on) : 'never'}</td>
              <td>{!c.valid && <span className="chip expired">Expired</span>}</td>
            </tr>))}</tbody></table>
      </>)
    }}</Async>
  </>)
}

// ---------------------------------------------------------------- Expiring / Catalog
export function Expiring() {
  const { f } = useFilters()
  const journey = useParam('journey')
  const grp = journey?.startsWith('g:') ? journey.slice(2) : undefined
  const s = useData(() => api.expiring(grp ? undefined : journey, grp, f), [journey, f.team, f.role, f.type])
  const meta = useData(() => api.journeys().then((js) => ({ js })), [])
  return (<>
    <p><Link to="/">← Kick-off</Link></p>
    <div className="head"><h1>Expiring credentials</h1>
      <span className="filters">
        <SelectFilter label="Journey" param="journey" allLabel="All credentials"
          options={[
            ...[...new Set((meta.data?.js ?? []).filter((j) => j.group).map((j) => j.group as string))]
              .map((g) => ({ value: `g:${g}`, text: `${(meta.data?.js ?? []).find((j) => j.group === g)?.group_name} (all)` })),
            ...(meta.data?.js ?? []).map((j) => ({ value: j.key, text: j.name })),
          ]} />
        
        
      </span></div>
    <p className="muted">Shows the newest entry per credential, so a renewal clears the old entry. Expired items stay for 90 days.</p>
    <Async state={s}>{(rows) => { return rows.length === 0 ? <p className="muted">Nothing expiring.</p> : (
      <table><thead><tr><th>Person</th><th>Credential</th><th>Type</th><th>Expires</th><th>Days</th><th></th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.person_id + r.credential}>
            <td><Link to={`/person/${r.person_id}`}>{r.person}</Link></td><td>{r.credential}</td><td>{typeLabel(r.type)}</td>
            <td>{fmt(r.expires_on)}</td><td>{r.days_left}</td><td><ExpiryChip status={r.status} /></td>
          </tr>))}</tbody></table>
    ) }}</Async>
  </>)
}

export function Catalog() {
  const { f } = useFilters()
  const s = useData(() => api.catalog(f), [f.team, f.role, f.type])
  return (<>
    <div className="head"><h1>Credential catalog</h1></div>
    <p className="muted">Every distinct credential name seen on a scraped transcript. Copy names from here into <code>config/journeys/*.yaml</code>.</p>
    <Async state={s}>{(c) => (<>
      {c.unmatched_in_journeys.length > 0 && (
        <div className="callout warn"><strong>Used in a journey but held by nobody (typo?)</strong>
          <ul>{c.unmatched_in_journeys.map((n) => <li key={n}>{n}</li>)}</ul></div>)}
      <table><thead><tr><th>Credential</th><th>Type</th><th>Source</th><th>Holders</th><th>Used in</th></tr></thead>
        <tbody>{c.credentials.map((x) => (
          <tr key={x.name}><td>{x.name}</td><td>{typeLabel(x.type)}</td><td>{x.sources.join(', ')}</td><td>{x.holders}</td><td>{x.used_in.join('; ')}</td></tr>))}</tbody></table>
    </>)}</Async>
  </>)
}

// ---------------------------------------------------------------- Group (multi-track journey)
export function GroupPage() {
  const { group = '' } = useParams()
  const { f } = useFilters()
  const s = useData(() => api.group(group, f), [group, f.team, f.role])
  return (
    <Async state={s}>{(g) => (<>
      <p><Link to={`/`}>← Kick-off</Link></p>
      <div className="head"><h1>{g.group.name}</h1></div>
      <p className="muted">A person can be at a different stage in each variation, and an expert in several. Last refreshed {fmt(g.last_refreshed)}.</p>
      <div className="cards">
        <div className="card total"><div className="num">{g.total}</div><div className="lab">Total tracked</div></div>
        <div className="card"><div className="num">{g.experts}</div><div className="lab">Expert in at least one</div></div>
        <div className="card"><div className="num">{g.multi_experts}</div><div className="lab">Expert in two or more</div></div>
      </div>
      <h2>Variations</h2>
      <p className="muted">People counted once per variation, at their highest stage in it. Click a number to see the names.</p>
      <table className="matrix"><thead><tr><th>Variation</th>
        {g.tracks[0].stages.map((st) => <th key={st.label}>{st.label}</th>)}</tr></thead>
        <tbody>{g.tracks.map((t) => (
          <tr key={t.key}>
            <td><Link to={`/journey/${t.key}`}>{t.label}</Link></td>
            {t.stages.map((st) => (
              <td key={st.label} className={st.count ? '' : 'zero'}>
                {st.count ? <Link to={`/journey/${t.key}/stage/${st.key ?? 'none'}`}>{st.count}</Link> : 0}
              </td>))}
          </tr>))}</tbody></table>
      <h2>Who is where</h2>
      {g.people.length === 0 ? <p className="muted">Nobody has started a variation yet.</p> : (
        <table><thead><tr><th>Name</th><th>Team</th>{g.tracks.map((t) => <th key={t.key}>{t.label}</th>)}</tr></thead>
          <tbody>{g.people.map((p) => (
            <tr key={p.person_id}>
              <td><Link to={`/person/${p.person_id}`}>{p.name}</Link></td><td>{p.team}</td>
              {g.tracks.map((t) => {
                const c = p.cells[t.key]
                return <td key={t.key}>{c.stage_index === null ? <span className="muted">—</span>
                  : <span className={c.complete ? 'pill done' : 'pill'}>{c.stage_label}</span>}<ExpiryChip status={c.expiry} /></td>
              })}
            </tr>))}</tbody></table>)}
    </>)}</Async>
  )
}
