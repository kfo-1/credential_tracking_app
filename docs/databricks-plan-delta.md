# Credential Tracker as a Databricks App: Delta / Unity Catalog plan (recommended)

*Status: plan only. No code, tables or deployments have been created. Date: 2026-12-15. Estimates are rough and untested; see the assumptions under the phase table.*

## 1. Summary

Move the Credential Tracker from a local SQLite app to a **Databricks App** whose data lives in **Delta tables in a new Unity Catalog catalog, `credentials`**. The FastAPI + React code stays. Three things change: the storage class (`SqliteStore` becomes `DeltaStore`), the scraper (it moves from a CLI into a Lakeflow Job that the app triggers), and the roster and journeys (they move from files into tables).

**Why Delta:** the data is written rarely (a scrape, a roster edit) and read and reported often. Delta puts it in Unity Catalog, where dashboards, Genie and other teams can use it with governance and lineage. At about 15,000 rows, the seconds-per-query cost of a SQL warehouse is fine behind a short cache.

**Core effort:** about 8-13 working days for one developer, or about **7-15 working hours (1-2 days) with Claude Code** (phases 1-4), plus 3-4 days (2-4 hours with Claude) for the journey editor (phase 5). Switching to Lakebase later is about 3-5 days (4-8 hours with Claude); see section 11.

## 2. Decisions already made

These came out of a design interview and are treated as settled.

| # | Topic | Decision |
|---|---|---|
| 1 | App stack | Keep FastAPI + React. Package it as a Databricks App. No rewrite to AppKit. |
| 2 | Workspace | `poc` profile (read-only discovery done; nothing created yet). |
| 3 | Catalog | New Unity Catalog catalog `credentials` (UC names are lowercase). Schemas `config`, `ingest`, `reporting`. |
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
               |  reads (cached 60s)         |  roster edits        |  "Refresh"
               v                             v                      v
      SQL warehouse (Serverless Starter) -> credentials.reporting / config     Jobs API run_now(job, params)
                                                   ^                              |
                                                   | MERGE current state          v
                                     credentials.ingest  <-- Lakeflow Job "scrape_credentials"
                                     (runs + snapshots)      (Playwright, serverless, concurrent runs)
                                                                      |
                                                                      v
                                                   credential.net / credentials.databricks.com
```

- The **app** never scrapes. It reads, edits the roster, and starts the job.
- The **job** scrapes, appends history, and updates the current-state table.
- **Unity Catalog** is the single source of truth; any dashboard or Genie space can read `credentials.reporting`.

## 5. Data model (catalog `credentials`)

### Schema `config` (what the app edits or is seeded with)

| Table | Columns | Notes |
|---|---|---|
| `people` | `person_id` (PK), `name`, `team`, `role`, `active`, `notes`, `created_at`, `updated_at` | Replaces `roster.csv`. Removing a person sets `active = false`; history is kept. |
| `person_sources` | `person_id`, `source_url`, `source` (host), `added_at` | One row per transcript URL. Replaces the pipe-separated cell. |
| `journeys` | `journey_key`, `name`, `description`, `group_key`, `group_name`, `track_label`, `sort_order`, `active` | Replaces the top of each YAML file. A "track" is a journey with a group. |
| `journey_stages` | `journey_key`, `stage_key`, `label`, `min_count`, `sort_order` | Ordered stages. |
| `stage_credentials` | `journey_key`, `stage_key`, `credential_name` | The `any_of` list. Names must match scraped names exactly. |

### Schema `ingest` (written only by the job)

| Table | Columns | Notes |
|---|---|---|
| `scrape_runs` | `run_id`, `job_run_id`, `person_id`, `source_url`, `status` (`running`, `succeeded`, `unchanged`, `failed`, `skipped`), `started_at`, `finished_at`, `credential_count`, `message` | One row per person-source per run. Doubles as the **claim** that prevents duplicate scrapes and as the progress feed for the Roster page. |
| `credential_snapshots` | `run_id`, `person_id`, `source_url`, `scraped_at`, `name`, `issued_on`, `expires_on`, `credential_type` | **Append-only history.** Never updated. Enables "who was where last month" later. |

### Schema `reporting` (what the app and dashboards read)

| Object | Notes |
|---|---|
| `credentials_current` | `person_id`, `source_url`, `name`, `issued_on`, `expires_on`, `credential_type`, `last_seen_at`. Rebuilt per person-source by `MERGE` after each successful scrape. Roughly 15,000 rows. |
| `v_people` | `people` joined to credential counts and last scrape time. |
| `v_expiring` | Credentials expiring within 90 days or expired in the last 90, for dashboards. (The app keeps computing buckets in Python; the view is for reporting.) |

**Rule kept in Python:** stage, expiry and "effective entry" logic stays in `engine.py`, not in SQL. This keeps the app identical across Delta and Lakebase and keeps the later switch cheap.

## 6. Component changes

### 6.1 Storage (`backend/store.py`)

- Keep the store interface; add `DeltaStore` next to `SqliteStore`, chosen by an environment variable (`CRED_STORE=delta|sqlite`). SQLite stays for local development and tests.
- Talk to the warehouse with parameterised statements (SQL connector or the statement execution API). No string-built SQL.
- Add a read cache (about 60 s TTL) around "all people with credentials"; clear it when a job run finishes or the roster changes.

### 6.2 Roster and journeys (`backend/config.py`)

- `load_roster()` and `load_journeys()` read `config.*` tables through the store instead of files.
- One-time commands: `import-roster` (CSV into `config.people` and `person_sources`) and `seed-journeys` (YAML into the three journey tables). A matching `export-journeys` writes YAML back for review and version control.
- The Roster page (add person, add or remove URLs) writes to the tables.

### 6.3 Scraper as a job (`jobs/scrape.py`, bundle resource)

- Job `scrape_credentials`: `max_concurrent_runs` greater than 1 (start at 5), parameters `person_ids` (comma list; blank means everyone), `force` (bool), `triggered_by`.
- Per person and source URL: **claim** (insert a `running` row only if none is `running` and fresh), scrape (existing `cred_gathering` code, including the count-unchanged skip against `credentials_current`), append to `credential_snapshots`, `MERGE` into `credentials_current`, close the run row.
- **Duplicate requests:** if a claim already exists, record `skipped` with "already running". Claims older than 30 minutes are treated as stale so a crashed run cannot block a person forever.
- **Schedule:** daily run for everyone, plus on-demand runs started by the app.
- The job runs as a service principal (name to be chosen) with `MODIFY` on `ingest` and `reporting`.

### 6.4 App (`backend/main.py`, `app.yaml`)

- `app.yaml` runs uvicorn bound to `DATABRICKS_APP_PORT`; resources declared with `valueFrom`: the SQL warehouse and the scrape job. No ids or tokens in code.
- Refresh button calls `jobs.run_now(job_id, job_parameters=...)` and then polls `ingest.scrape_runs` for progress; the existing per-row progress UI maps onto run rows.
- Authorisation: read the signed-in user from the forwarded headers; require membership of the admin group (name to be chosen, e.g. `credential-tracker-admins`) for roster edits and refresh. The exact scope needed to read group membership is to be verified in phase 3.
- Build: the bundle runs `npm ci && npm run build` for the frontend before deploy.

### 6.5 Frontend

- Almost unchanged. Changes: Refresh becomes "started, N queued"; a status column from `scrape_runs`; an "already running" result; disabled edit controls for non-admins.
- Phase 5 adds a **Journeys editor** (create or edit journeys, stages and credential names, with validation against the Catalog so typos are flagged).

## 7. Security and permissions

| Principal | Grants |
|---|---|
| App service principal | `USE CATALOG`, `USE SCHEMA`, `SELECT` on `config` and `reporting`; `MODIFY` on `config.people` and `config.person_sources` (and the journey tables once the editor exists); `CAN USE` the warehouse; `CAN MANAGE RUN` on the scrape job only. |
| Job service principal | `SELECT` on `config`; `MODIFY` on `ingest` and `reporting`; `CAN USE` compute. |
| Admin group | Can edit the roster in the app; no direct table rights needed. |
| Other workspace users | `SELECT` on `reporting` if you want dashboards; no access to `ingest`. |

The data is names, team, role, and public transcript credentials. There is no row-level security.

## 8. Phases and gates

| Phase | Gate (go / no-go) | Tasks | 1 developer | With Claude |
|---|---|---|---|---|
| **1. Prove the platform** | Chromium runs on serverless; the workspace reaches both credential sites. If not: fall back to a classic job cluster. | One-off test job that opens a transcript and returns a row count. Check metastore rights to create the catalog (and managed location if required). | 1-2 days | 1-3 hours |
| **2. Create data objects** | Catalog, schemas and tables exist; roster imported; journeys seeded. | Bundle SQL / DDL for all tables; `import-roster`; `seed-journeys`; grants. | 1-2 days | 1-2 hours |
| **3. Port the code** | Tests pass against SQLite and Delta; job runs two people concurrently; duplicate request is skipped. | `DeltaStore`; read cache; `jobs/scrape.py` with claims and MERGE; Roster page wired to the job; admin check. | 4-6 days | 3-6 hours |
| **4. Deploy to poc (needs approval)** | Approval given; app reachable; a full re-scrape of all people matches expectations; cold start measured and documented. | Bundle (`databricks.yml`, app and job resources, `dev` target); deploy; first full scrape; smoke tests; write the docs in section 10. | 2-3 days | 2-4 hours + approval wait |
| **5. Journey editor** | A non-developer can add a journey without a deploy. | Editor pages and API; validation against the Catalog; export-to-YAML button. | 3-4 days | 2-4 hours |

Core total (phases 1-4): **about 8-13 days for one developer; about 7-15 hours (1-2 days) with Claude**, not counting the approval wait. With the editor: about 11-17 days; about 1.5-2.5 days with Claude.

### What the estimates assume

- **"1 developer"** is one engineer working without AI assistance, who knows Python and React but is new to Databricks Apps, jobs and Unity Catalog.
- **"With Claude"** is the same person using Claude Code to write and test code, with the person still reviewing every change, running the deploys and making the decisions. It is working time, not calendar time. For scale: the original local app (rules engine, API, React UI, scraper, tests) took under three hours of this kind of work.
- Claude mainly speeds up the **writing**: the store class, the job script, the SQL and bundle files, the tests and the docs. It does **not** shorten waiting on approvals, getting catalog-creation rights, checking network access, or the scrape runs themselves (about 10-30 s per source URL, so a full 200-person scrape takes a while). Phases 1 and 4 are mostly that kind of work, so they shrink the least. The porting work itself is smaller than the original build, but each check against Databricks (deploy, job run, warehouse start) takes minutes, not seconds, and the main risk is surprises, not typing.
- Both columns exclude approval wait time, code review by others, and anything that goes wrong in phase 1 (for example, having to fall back to a classic job cluster adds roughly a day).
- They are my estimates, not measurements. Phase 1 gives the first real data, so re-estimate after it.


## 9. Risks and open items

| Risk | Impact | Mitigation |
|---|---|---|
| Chromium cannot install or run on serverless | Scraper job fails | Phase 1 test; fall back to a classic job cluster with an init script. |
| Workspace blocks outbound access to the credential sites | Scraping impossible | Phase 1 test; request an egress allow-list change. |
| Cannot create catalog `credentials` (metastore rights, or a managed location is required) | Blocks phase 2 | Check in phase 1; ask a metastore admin; the catalog name stays the same. |
| Concurrent `MERGE` conflicts on Delta | Failed runs | Per-person claims; retry on conflict; verify row-level concurrency settings in phase 3. |
| Warehouse cold start slows the first page | Poor first impression | 60 s cache; documented; optionally keep warm. |
| Credential names differ between sites | Stages miss people | The Catalog's "Source" column and typo check already exist; keep journey names exact. |
| The same credential listed on two sites | Double counts in "valid credentials held" | Known limitation today; de-duplicate by name in the reporting view. |
| Site layouts change | Scraper breaks | Keep tests that parse saved HTML; the job records `failed` with the message. |
| A different (non credential.net) site | Needs its own scraper | Out of scope here; add a scraper per site behind the same row format. |

## 10. Documentation that must ship with the app

The readme / runbook must state, in plain words:

- **Cold start:** the first page load after the warehouse has been idle can take several seconds longer while the SQL warehouse starts. Reads are cached in the app for about 60 seconds (cleared when a refresh finishes), so later loads are fast. Keeping the warehouse warm removes the delay but costs more.
- **Refresh is asynchronous:** clicking Refresh starts a job; results appear when it finishes (about 10-30 s per source URL).
- **Roster edits** go to a table, not to a file. `roster.csv` is only used for the one-time import.
- **Journeys** are loaded from tables; YAML is the seed and export format.
- Who can edit (the admin group), and where the data lives.

## 11. If you later switch to Lakebase

Rough effort **3-5 days for one developer (about 4-8 hours with Claude)**, provided two rules are kept from day one: all data access stays behind the store interface, and the stage / expiry rules stay in Python.

| Piece | 1 developer | With Claude |
|---|---|---|
| `LakebaseStore` (Postgres, same ~10 methods) | 1-2 days | 1-2 hours |
| Postgres schema and a one-time copy or sync from Delta | 0.5-1 day | about 1 hour |
| App wiring (Lakebase resource, token handling) and project | 0.5-1 day | 1-2 hours |
| Tests and cut-over | 1 day | 1-2 hours |
| **Total** | **3-5 days** | **4-8 hours** |

A cheaper partial option is to keep Delta as the source of truth and add Lakebase only to serve reads (about 2-3 days; 2-4 hours with Claude). See the companion plan, `databricks-plan-lakebase`, for the full Lakebase design.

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

## Appendix: proposed bundle layout

```
databricks.yml                 # bundle: targets dev (deployed) and prod (defined, unused)
resources/app.yml              # app, warehouse + job resources
resources/jobs.yml             # scrape_credentials (max_concurrent_runs, params)
resources/schemas.yml          # catalog credentials + schemas config / ingest / reporting
sql/                           # DDL for tables and views
app.yaml                       # uvicorn command, env
backend/stores/                # sqlite.py, delta.py (store interface unchanged)
jobs/scrape.py                 # job entry point (claims, scrape, snapshots, MERGE)
```
