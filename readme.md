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
| `config/roster.csv` | `person_id, name, transcript_url, team, role, active, notes`. Removing a row marks the person inactive; history is kept. |
| `config/journeys/*.yaml` | One file per journey: ordered `stages`, each with `any_of` credential names (exact, as on credential.net) and optional `min_count` (default 1). |

Rules: a person's stage is the **highest** stage they complete (lower stages may be
skipped). Expired credentials don't count; no expiry date means never expires. If a
credential is renewed, only the newest entry is considered, so the old one stops
showing as expiring. Everyone below the first stage is listed as "No Associate".
Journey YAML is re-read on every request, so edits show up without a restart.
A global **filter bar** (Team, Role, Credential type) sits under the nav and is remembered across pages and reloads. Team and Role limit which people every page counts. Credential type narrows credential-level views only (Home totals, Recently earned, Expiring, Catalog, a person's credential list); journey stages always use the exact credentials named in the journey YAML, so type doesn't change them.
The **Catalog** page lists every credential name seen, to copy into journeys, and flags
journey names that match nobody.

## Layout

- `backend/` – FastAPI app (`main.py`), stage/expiry rules (`engine.py`), SQLite (`store.py`), scraper (`cred_gathering.py`), refresh CLI (`cli.py`)
- `frontend/` – React + Vite + TypeScript
- `config/` – roster and journey definitions
- `data/` – local SQLite DBs (git-ignored)
- `tests/` – pytest for the rules and API

The scraper can still be used on its own: `python -m backend.cred_gathering [URL] [-o out.json]`.
