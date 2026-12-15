# Credential Tracker

Tracks Databricks credentials for a roster of people (scraped from public
[credential.net](https://www.credential.net) transcripts) and shows who is at
which stage of a journey, e.g. **Journey of a Databricks Champion**
(Associate → Professional → ITIL → Champion).

Local-first: FastAPI + React, SQLite storage. Built so it can later move to a
Databricks App with Delta tables (storage sits behind `backend/store.py`).

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
cd frontend; npm install; npm run build; cd ..
```

## Run

```powershell
python -m backend refresh            # scrape; skips anyone whose credential count is unchanged
python -m backend refresh --force    # re-scrape everyone
python -m backend refresh --person kristian-foster
uvicorn backend.main:app --port 8000 # app + built frontend at http://localhost:8000
```

Frontend dev with hot reload: `uvicorn backend.main:app --reload` in one terminal,
`cd frontend; npm run dev` in another (http://localhost:5173, `/api` is proxied).

Try it with fake people (does not touch the real database):

```powershell
python -m backend.seed_demo
$env:CRED_CONFIG_DIR="data/demo"; $env:CRED_DB="data/demo/demo.db"; uvicorn backend.main:app --port 8001
```

Tests: `python -m pytest`

## Configuration

| File | Purpose |
|---|---|
| `config/roster.csv` | Who is tracked. See [Roster](#roster) below. |
| `config/journeys/*.yaml` | One file per journey: ordered `stages`, each with `any_of` credential names (exact, as on credential.net) and optional `min_count` (default 1). |

Rules: a person's stage is the **highest** stage they complete (lower stages may be
skipped). Expired credentials don't count; no expiry date means never expires. If a
credential is renewed, only the newest entry is considered, so the old one stops
showing as expiring. Everyone below the first stage is listed as "No Associate".
Journey YAML is re-read on every request, so edits show up without a restart.
A global **filter bar** (Team, Role, Credential type) sits under the nav and is remembered across pages and reloads. Team and Role limit which people every page counts. Credential type narrows credential-level views only (Home totals, Recently earned, Expiring, Catalog, a person's credential list); journey stages always use the exact credentials named in the journey YAML, so type doesn't change them.
The **Catalog** page lists every credential name seen, to copy into journeys, and flags
journey names that match nobody.

## Roster

`config/roster.csv` is the source of truth for who is tracked (a table can replace it later).
One row per person; the header row is required.

| Column | Required | Meaning |
|---|---|---|
| `person_id` | no | Unique id, lowercase with hyphens (e.g. `kristian-foster`). Built from `name` if blank. Used by `--person` and in URLs. Don't change it later: history is keyed on it. |
| `name` | yes | Display name. |
| `transcript_url` | no | Public transcript URL. For several sites, put them all in this one cell separated by a pipe character (example below); whitespace, `;` or `,` also work. Blank means nothing to scrape (shown as "never scraped"). |
| `team`, `role` | no | Feed the global Team and Role filters. |
| `active` | no | `false`, `no`, `0` or `n` hides the person from all counts; anything else (or blank) is active. |
| `notes` | no | Free text. |

Example row with two sources:

```csv
kristian-foster,Kristian Foster,https://www.credential.net/profile/x/transcript | https://credentials.databricks.com/profile/y/transcript,Data Engineering,Lead Data Engineer,true,
```

Removing a row marks the person inactive; their scraped history is kept and returns if they are added back.

**Several URLs per person.** Each URL is scraped separately and its credentials are tagged with
the site (the hostname, e.g. `credential.net`), shown in the Catalog's **Source** column. The
"unchanged count, skip" check is per URL. Removing a URL from the row deletes only the credentials
that came from it. If two sites list the same credential, it still counts once for stages and expiry.
Only the credential.net transcript layout is supported today; other kinds of site need their own scraper.

**Roster page** (nav → *Roster*) edits the CSV from the UI:
- *Add a person*: name plus optional URLs (one per line), team, role, notes. *Add & refresh* also scrapes them right away.
- *Sources* column: one chip per URL with its stored credential count; **×** removes a URL, **+ add URL** appends one.
- *Refresh*: per row, for ticked rows, or all. People are scraped one at a time (about 10–30 s per URL) with a progress indicator.
  Tick **Force** to ignore the count check.
- Editing other columns (name, team, role, active) or deleting someone is done in the CSV directly.

## Layout

- `backend/` – FastAPI app (`main.py`), stage/expiry rules (`engine.py`), SQLite (`store.py`), scraper (`cred_gathering.py`), refresh CLI (`cli.py`)
- `frontend/` – React + Vite + TypeScript
- `config/` – roster and journey definitions
- `data/` – local SQLite DBs (git-ignored)
- `tests/` – pytest for the rules and API

The scraper can still be used on its own: `python -m backend.cred_gathering [URL] [-o out.json]`.
