import { NavLink, Route, Routes, useMatch, useNavigate } from 'react-router-dom'
import { api } from './api'
import { FilterBar } from './filters'
import { useData } from './hooks'
import { Roster } from './Roster'
import { Catalog, Expiring, GroupPage, Home, JourneyOverview, Person, StageList } from './pages'

export default function App() {
  const js = useData(() => api.journeys(), [])
  const navigate = useNavigate()
  const jm = useMatch('/journey/:journey/*')?.params.journey
  const gm = useMatch('/group/:group')?.params.group
  const current = gm ? `g:${gm}` : jm ?? ''
  const groups = [...new Set((js.data ?? []).filter((j) => j.group).map((j) => j.group as string))]
  const solo = (js.data ?? []).filter((j) => !j.group)
  return (
    <>
      <nav>
        <strong>Credential Tracker</strong>
        <NavLink to="/" end>Kick-off</NavLink>
        <select className={`journey-select${current ? ' active' : ''}`} aria-label="Journey" value={current}
          onChange={(e) => {
            const v = e.target.value
            if (v) navigate(v.startsWith('g:') ? `/group/${v.slice(2)}` : `/journey/${v}`)
          }}>
          <option value="">Journeys…</option>
          {solo.map((j) => <option key={j.key} value={j.key}>{j.name}</option>)}
          {groups.map((g) => {
            const tracks = (js.data ?? []).filter((j) => j.group === g)
            return (
              <optgroup key={g} label={tracks[0].group_name}>
                <option value={`g:${g}`}>All {tracks[0].group_name}</option>
                {tracks.map((j) => <option key={j.key} value={j.key}>{j.track_label}</option>)}
              </optgroup>)
          })}
        </select>
        <NavLink to="/expiring">Expiring</NavLink>
        <NavLink to="/catalog">Catalog</NavLink>
        <NavLink to="/roster">Roster</NavLink>
      </nav>
      <FilterBar />
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/group/:group" element={<GroupPage />} />
          <Route path="/journey/:journey" element={<JourneyOverview />} />
          <Route path="/journey/:journey/stage/:key" element={<StageList />} />
          <Route path="/person/:id" element={<Person />} />
          <Route path="/expiring" element={<Expiring />} />
          <Route path="/catalog" element={<Catalog />} />
          <Route path="/roster" element={<Roster />} />
        </Routes>
      </main>
    </>
  )
}
