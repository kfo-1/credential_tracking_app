# Credential Tracker as a Databricks App: Lakebase (Postgres) plan (alternative)

*Status: plan only. No code, tables or deployments have been created. Date: 2026-12-15. Estimates are rough and untested; see the assumptions under the phase table. Points marked "verify" depend on Lakebase features not confirmed in this workspace.*

## 1. Summary

Move the Credential Tracker to a **Databricks App** whose data lives in a **Lakebase (managed Postgres) project**. The FastAPI + React code stays. The storage class becomes `LakebaseStore` (Postgres), the scraper moves into a Lakeflow Job that writes to the same database, and the roster and journeys move from files into Postgres tables.

**Why Lakebase:** an app that reads and writes small amounts of data wants a transactional database: millisecond reads with no warehouse cold start, real transactions, row locks and unique constraints (which make the "skip if already running" rule trivial), and no read cache.

**What you give up:** the data is not in Unity Catalog by default, so dashboards and Genie cannot read it without an extra sync or registration step (verify what this workspace offers). You asked for Unity Catalog, so the **Delta plan is the recommended one**; this plan describes what changes if you choose Lakebase, now or later.

**Core effort:** about 8-12 working days for one developer, or about **8-16 working hours (1-2 days) with Claude Code** (phases 1-4), plus 3-4 days (2-4 hours with Claude) for the journey editor, plus about 2-3 days (2-3 hours with Claude) if you also want the data visible in Unity Catalog.

## 2. Decisions already made

These came out of a design interview and are treated as settled.

| # | Topic | Decision |
|---|---|---|
| 1 | App stack | Keep FastAPI + React. Package it as a Databricks App. No rewrite to AppKit. |
| 2 | Workspace | `poc` profile (read-only discovery done; nothing created yet). |
| 3 | Catalog and schemas | Postgres schemas `config`, `ingest`, `reporting` inside a new Lakebase project. The UC catalog `credentials` is optional here: it would hold a synced copy for reporting (section 10). |
| 4 | Scale | Plan for 200 people x ~75 credentials = **~15,000 current rows**; history grows by one snapshot per scrape. |
| 5 | Scraping | A Lakeflow Job runs the existing Playwright scraper. Concurrent runs allowed; parameters `person_ids` and `force`. A person already being scraped is **skipped** ("already running"). |
| 6 | Scrape compute | Serverless first; a classic job cluster only if Chromium cannot run on serverless. A test job proves this (and network egress) before any build. |
| 7 | Roster | Moves from `roster.csv` to a table. One-time import of the CSV; credentials are **re-scraped**, not copied from SQLite. |
| 8 | Journeys | Stored in tables and read at runtime. YAML stays in the repo as the first load and as an export. A journey editor page comes later (phase 5 below). |
| 9 | History | Append-only scrape history plus a current-state table. |
| 10 | Access | App reads and writes data as its own service principal. Anyone granted the app can view. An admin group can edit the roster and trigger refreshes. No row-level security. |
| 11 | Environments | `poc` only. The bundle defines `dev` and `prod` targets; only `dev` is deployed. |
| 12 | Frontend build | Built during bundle deploy; `frontend/dist` stays out of git. |
| 13 | Job permission | The app's service principal may run only its own scrape job. |
| 14 | Approval | **Nothing is deployed until approved.** Each phase ends in a go/no-go gate. |

## 3. Where the app is today

- **Backend:** FastAPI (`backend/main.py`), rules in `backend/engine.py` (pure Python, no I/O), config loading in `backend/config.py`, storage behind `backend/store.py` (`SqliteStore`, about 10 methods).
- **Frontend:** React 19 + Vite + TypeScript, served by the same process from `frontend/dist`.
- **Data:** `config/roster.csv` (a person row can list several transcript URLs), `config/journeys/*.yaml`, SQLite at `data/credentials.db` (`people`, `credentials`).
- **Scraper:** `backend/cred_gathering.py`, Playwright + headless Chromium, 10-30 s per URL, skips a URL when its row count is unchanged.
- **Refresh:** CLI `python -m backend refresh` and the Roster page (one request per person, progress shown).
- **Every page view** loads all people and credentials and evaluates the rules in Python. At 15,000 rows that is fine **if reads are cached** (see the cold-start note).

## 4. Target architecture

```
 Browser --> Databricks App (FastAPI + React, runs as app service principal)
               | reads / roster edits (psycopg pool)           | "Refresh"
               v                                               v
      Lakebase project "credential-tracker"           Jobs API run_now(job, params)
      database credentials: schemas config / ingest / reporting     |
               ^                                                    v
               +------------ writes ------------ Lakeflow Job "scrape_credentials"
                                                 (Playwright, serverless, concurrent runs)
                                                        |
                                                        v
                                      credential.net / credentials.databricks.com
      (optional) Lakebase -> Unity Catalog copy for dashboards and Genie
```

## 5. Data model (Postgres, database `credentials`)

Same tables and meanings as the Delta plan, with Postgres types and constraints:

| Schema | Table | Key differences from Delta |
|---|---|---|
| `config` | `people`, `person_sources`, `journeys`, `journey_stages`, `stage_credentials` | Real primary and foreign keys; `ON DELETE CASCADE` from `journeys` to stages; `UNIQUE (person_id, source_url)`. |
| `ingest` | `scrape_runs` | A **partial unique index** on `(person_id, source_url) WHERE status = 'running'` makes the duplicate-run claim atomic: the second insert fails, and the job records `skipped`. Stale claims (older than 30 minutes) are expired first. |
| `ingest` | `credential_snapshots` | Append-only, partitioned by month if it ever grows large (it will not at this size). |
| `reporting` | `credentials_current` | Replaced per person-source in **one transaction** (delete + insert, or `INSERT ... ON CONFLICT DO UPDATE`). |
| `reporting` | `v_people`, `v_expiring` | Ordinary views. |

**Rule kept in Python:** stage and expiry logic stays in `engine.py`, as in the Delta plan.

## 6. Component changes

### 6.1 Storage

- Add `LakebaseStore` behind the existing store interface (`CRED_STORE=lakebase`). SQLite stays for local development and tests.
- Use `psycopg` with a small connection pool. Databricks Apps injects the connection details when a database resource is declared; the app requests short-lived OAuth tokens through the SDK and refreshes them before they expire (verify the exact mechanism in phase 1).
- **No read cache is needed**; queries are fast. Keep a tiny cache only if page loads fan out into many queries.
- The packages `psycopg` and `psycopg_pool` must be added to `requirements.txt`; they are not pre-installed in the Apps runtime.

### 6.2 Roster and journeys

- Same as the Delta plan: `import-roster`, `seed-journeys`, `export-journeys`. Roster edits are immediate and transactional.

### 6.3 Scraper job

- Same job shape (`max_concurrent_runs` above 1; parameters `person_ids`, `force`, `triggered_by`; daily schedule plus on-demand runs).
- The job connects to Postgres as its own role. How a job obtains Lakebase credentials (OAuth token via the SDK, or a native Postgres role with the password in a secret scope) is a **verify** item for phase 1.
- Claims use the partial unique index; the count-unchanged skip compares against `reporting.credentials_current`.

### 6.4 App

- `app.yaml` declares a **database resource** (Lakebase) and the scrape job with `valueFrom`; no connection strings in code.
- Authorisation, build step and Refresh flow as in the Delta plan.

### 6.5 Frontend

- Same changes as the Delta plan (queued status, already-running message, admin-only edits, later the editor).

## 7. Security and permissions

| Principal | Rights |
|---|---|
| App service principal | Postgres role with `SELECT` everywhere, `INSERT/UPDATE/DELETE` on the `config` roster tables (and journey tables once the editor exists); `CAN MANAGE RUN` on the scrape job only. |
| Job identity | Role with write access to `ingest` and `reporting`, read on `config`. |
| Admin group | Edits the roster through the app. |
| Reporting users | Not applicable until the data is synced to Unity Catalog. |

Postgres roles are managed separately from Unity Catalog grants, so there are two permission systems to keep in step.

## 8. Phases and gates

| Phase | Gate (go / no-go) | Tasks | 1 developer | With Claude |
|---|---|---|---|---|
| **1. Prove the platform** | Chromium runs on serverless; the workspace reaches both credential sites; a job and the app can both authenticate to a Lakebase project. | Create a Lakebase project (none exists yet); one-off test job (scrape + write a row); test the app connection and token refresh. | 1-2 days | 1-3 hours |
| **2. Create data objects** | Database, schemas, tables, indexes exist; roster imported; journeys seeded. | DDL scripts; roles and grants; `import-roster`; `seed-journeys`. | 1-2 days | 1-2 hours |
| **3. Port the code** | Tests pass against SQLite and Lakebase; two concurrent runs work; a duplicate request is skipped. | `LakebaseStore` and pooling; `jobs/scrape.py` with claims and transactional replace; Roster page wired to the job; admin check. | 4-5 days | 3-6 hours |
| **4. Deploy to poc (needs approval)** | Approval given; app reachable; full re-scrape matches expectations; any Lakebase idle wake-up delay measured and documented. | Bundle with app, database and job resources; deploy; first full scrape; smoke tests; write the docs in section 11. | 2-3 days | 2-4 hours + approval wait |
| **5. Journey editor** | A non-developer can add a journey without a deploy. | Editor pages and API; validation against the Catalog; export-to-YAML button. | 3-4 days | 2-4 hours |
| **6. Unity Catalog visibility (optional)** | Dashboards or Genie can read credentials in Unity Catalog. | Choose a mechanism (verify what is available: registering the database in UC, or a scheduled copy to Delta); build and test it; grants. | 2-3 days | 2-3 hours |

Core total (phases 1-4): **about 8-12 days for one developer; about 8-16 hours (1-2 days) with Claude**, not counting the approval wait. With the editor: about 11-16 days; about 1.5-2.5 days with Claude. With Unity Catalog visibility: add 2-3 days (2-3 hours with Claude).

### What the estimates assume

- **"1 developer"** is one engineer working without AI assistance, who knows Python and React but is new to Databricks Apps, jobs and Unity Catalog.
- **"With Claude"** is the same person using Claude Code to write and test code, with the person still reviewing every change, running the deploys and making the decisions. It is working time, not calendar time. For scale: the original local app (rules engine, API, React UI, scraper, tests) took under three hours of this kind of work.
- Claude mainly speeds up the **writing**: the store class, the job script, the SQL and bundle files, the tests and the docs. It does **not** shorten waiting on approvals, getting catalog-creation rights, checking network access, or the scrape runs themselves (about 10-30 s per source URL, so a full 200-person scrape takes a while). Phases 1 and 4 are mostly that kind of work, so they shrink the least. The porting work itself is smaller than the original build, but each check against Databricks (deploy, job run, warehouse start) takes minutes, not seconds, and the main risk is surprises, not typing.
- Both columns exclude approval wait time, code review by others, and anything that goes wrong in phase 1 (for example, having to fall back to a classic job cluster adds roughly a day).
- They are my estimates, not measurements. Phase 1 gives the first real data, so re-estimate after it.


## 9. Risks and open items

| Risk | Impact | Mitigation |
|---|---|---|
| Chromium cannot install or run on serverless | Scraper job fails | Phase 1 test; fall back to a classic job cluster. |
| Workspace blocks outbound access to the credential sites | Scraping impossible | Phase 1 test; request an egress allow-list change. |
| Job cannot obtain Lakebase credentials cleanly | Blocks phase 3 | Phase 1 spike: SDK OAuth token first, secret-scope role as fallback. |
| Token expiry on long-lived connections | Intermittent errors | Pool with token refresh and retry. |
| Lakebase compute idles or scales to zero | Slow first query | Measure in phase 4; document; set a minimum if needed. |
| No path into Unity Catalog / Genie | Reporting is blocked | Phase 6, or choose the Delta plan. |
| Two permission systems (Postgres roles and UC) | Access drift | Document roles; keep grants in version-controlled DDL. |
| `psycopg` missing from the runtime | App fails to start | Add to `requirements.txt`; test the deploy early. |
| Credential names differ between sites; the same credential on two sites; site layout changes | As in the Delta plan | Same mitigations. |

## 10. Getting the data into Unity Catalog (phase 6, optional)

Lakebase synced tables copy **Delta into Lakebase**, which is the wrong direction for this need. To get Lakebase data into Unity Catalog you would register the database as a catalog or run a scheduled copy into Delta; confirm which is available on `poc` before committing. If Unity Catalog reporting is a firm requirement, the Delta plan avoids this extra step entirely.

## 11. Documentation that must ship with the app

- **Idle wake-up:** if Lakebase compute scales to zero, the first query after idle may be slower; document the measured delay.
- **Refresh is asynchronous:** clicking Refresh starts a job; results appear when it finishes (about 10-30 s per source URL).
- **Roster edits** go to Postgres, not a file; `roster.csv` is only used for the one-time import.
- **Journeys** are loaded from tables; YAML is the seed and export format.
- Who can edit (the admin group), where the data lives, and how Postgres roles map to people.
- If the Delta plan is used instead, the warehouse cold start and the 60-second read cache must be documented (see that plan).

## Delta vs Lakebase at a glance

| | **Delta in Unity Catalog** | **Lakebase (Postgres)** |
|---|---|---|
| Best at | Governed, shareable, reportable data (dashboards, Genie, audits) | Small, fast reads and writes from an app |
| App access | SQL warehouse (statement API / SQL connector) | Postgres connection (psycopg) |
| Latency | Seconds per query; first query after idle waits for the warehouse | Milliseconds; connection pooling needed |
| Row-level writes | `MERGE`; concurrent writers can conflict and must retry | Real transactions, row locks, unique constraints |
| Visible in UC / Genie | Yes, natively | Not by default; needs a sync or registration step (verify) |
| Extra cost | Warehouse time | Lakebase compute (always-on or scale-to-zero) |
| Fit for this app | Recommended: the data is mostly "write rarely, read and report" | Strong alternative if the app feels slow or edits become frequent |

## 12. Switching between the two

The same store interface and the Python-only rules mean a switch in either direction is about **3-5 days** for one developer, or **4-8 hours with Claude**. The roster and journey tables have the same shape in both, so data moves with a one-time copy; the history table can be copied or simply rebuilt by re-scraping.

## Appendix: proposed bundle layout

```
databricks.yml                 # bundle: targets dev (deployed) and prod (defined, unused)
resources/app.yml              # app, Lakebase database + job resources
resources/jobs.yml             # scrape_credentials (max_concurrent_runs, params)
sql/                           # Postgres DDL: schemas, tables, indexes, views, roles
app.yaml                       # uvicorn command, env
backend/stores/                # sqlite.py, lakebase.py (store interface unchanged)
jobs/scrape.py                 # job entry point (claims, scrape, snapshots, transactional replace)
requirements.txt               # + psycopg, psycopg_pool
```
