export type StageCount = { key: string | null; label: string; count: number; reached: number }
export type Overview = {
  journey: { key: string; name: string; group: string | null; group_name: string }
  total: number
  stages: StageCount[]
  expiring: Record<string, number>
  last_refreshed: string | null
  teams: string[]
}
export type NextStage = { key: string; label: string; needed: number; have: number; missing: string[] }
export type PersonRow = {
  person_id: string; name: string; team: string; role: string
  stage_key: string | null; stage_label: string; stage_index: number | null
  next_stage: NextStage | null; expiry: string | null
}
export type Cred = {
  name: string; issued_on: string | null; expires_on: string | null; credential_type: string
  expiry?: string | null; effective?: boolean; valid?: boolean
}
export type StageDetail = {
  key: string; label: string; complete: boolean; needed: number; held: Cred[]; missing: string[]
}
export type PersonDetail = {
  person: { person_id: string; name: string; team: string; role: string; transcript_url: string; notes: string; scraped_at: string | null }
  stage_key: string | null; stage_label: string
  next_stage: StageDetail | null; stages: StageDetail[]; skipped: string[]; credentials: Cred[]
}
export type ExpiringRow = {
  person_id: string; person: string; team: string; credential: string; type: string
  expires_on: string; days_left: number; status: string
}
export type Catalog = {
  credentials: { name: string; type: string; holders: number; sources: string[]; used_in: string[] }[]
  unmatched_in_journeys: string[]
}
export type Journey = {
  key: string; name: string; description: string; group: string | null; group_name: string; track_label: string
  stages: { key: string; label: string }[]
}
export type GroupOverview = {
  group: { key: string; name: string }; total: number; experts: number; multi_experts: number
  tracks: { key: string; label: string; stages: StageCount[] }[]
  people: { person_id: string; name: string; team: string; expert_in: string[]
    cells: Record<string, { stage_label: string; stage_index: number | null; complete: boolean; expiry: string | null; next: string | null }> }[]
  teams: string[]; last_refreshed: string | null
}

export type Summary = {
  people: number; teams: number; journeys: number
  people_with_certs: number; certifications_valid: number; certifications_total: number
  credentials_valid: number; distinct_credentials: number; issued_30: number; issued_90: number
  expiring: Record<string, number>
  by_type: { type: string; count: number }[]
  by_team: { team: string; count: number }[]
  group_cards: { key: string; name: string; total: number; experts: number; expiring: number
    tracks: { key: string; label: string; completed: number; in_progress: number }[] }[]
  journey_cards: { key: string; name: string; description: string; total: number; stages: StageCount[]; completed: number; expiring: number }[]
  recent: { person_id: string; person: string; credential: string; type: string; issued_on: string }[]
  health: { last_refreshed: string | null; no_transcript: number; never_scraped: number }
  team_names: string[]
}

export type Filters = { team?: string; role?: string; type?: string }
export type FilterOptions = { teams: string[]; roles: string[]; types: string[] }

async function get<T>(path: string, params: Record<string, string | undefined> = {}): Promise<T> {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][])
  const res = await fetch(`/api${path}${q.size ? `?${q}` : ''}`)
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json()
}

export type RosterRow = {
  person_id: string; name: string; team: string; role: string; notes: string
  urls: { url: string; source: string; count: number | null }[]
  credential_count: number | null; scraped_at: string | null
}
export type NewPerson = { name: string; transcript_url: string; team: string; role: string; notes: string }
export type RefreshResult = { person_id: string; name: string; status: string; count: number | null; message: string }

async function send<T>(path: string, body: unknown, method = 'POST'): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!res.ok) {
    const d = await res.json().catch(() => null)
    throw new Error(typeof d?.detail === 'string' ? d.detail : `${res.status} ${res.statusText}`)
  }
  return res.json()
}

const put = <T,>(path: string, body: unknown) => send<T>(path, body, 'PUT')

export const api = {
  roster: () => get<RosterRow[]>('/roster'),
  addPerson: (p: NewPerson) => send<{ person_id: string; urls: string[] }>('/roster', p),
  setUrls: (id: string, urls: string[]) => put<{ urls: string[] }>(`/roster/${id}/urls`, { urls }),
  refreshPeople: (person_ids: string[], force: boolean) => send<RefreshResult[]>('/roster/refresh', { person_ids, force }),
  journeys: () => get<Journey[]>('/journeys'),
  filters: () => get<FilterOptions>('/filters'),
  summary: (f: Filters) => get<Summary>('/summary', { ...f }),
  overview: (j: string, f: Filters) => get<Overview>(`/journeys/${j}/overview`, { team: f.team, role: f.role }),
  people: (j: string, stage: string | undefined, f: Filters) =>
    get<PersonRow[]>(`/journeys/${j}/people`, { stage, team: f.team, role: f.role }),
  person: (id: string, journey: string) => get<PersonDetail>(`/people/${id}`, { journey }),
  group: (g: string, f: Filters) => get<GroupOverview>(`/groups/${g}/overview`, { team: f.team, role: f.role }),
  expiring: (journey: string | undefined, group: string | undefined, f: Filters) =>
    get<ExpiringRow[]>('/expiring', { journey, group, ...f }),
  catalog: (f: Filters) => get<Catalog>('/catalog', { ...f }),
}

export const EXPIRY_LABEL: Record<string, string> = {
  expired: 'Expired', d15: '≤ 15 days', d30: '≤ 30 days', d45: '≤ 45 days', d60: '≤ 60 days', d90: '≤ 90 days',
}
export const EXPIRY_ORDER = ['expired', 'd15', 'd30', 'd45', 'd60', 'd90']

const TYPE_LABEL: Record<string, string> = {
  certification: 'Certifications', badge: 'Badges', accreditation: 'Accreditations', specialization: 'Specializations',
  partner_training: 'Partner trainings', project_phase: 'Project phases', project_expert: 'Project experts',
  event: 'Events', other: 'Other',
}
export const typeLabel = (t: string) => TYPE_LABEL[t] ?? t
