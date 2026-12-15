"""FastAPI app. Run locally:  uvicorn backend.main:app --reload --port 8000

On Databricks Apps this same module is served with uvicorn on DATABRICKS_APP_PORT."""
from __future__ import annotations

import os
import threading
from collections import Counter
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import engine
from .config import DB_PATH, ROOT, add_roster_row, load_journeys, load_roster, set_roster_urls
from .sources import join_urls, source_label, split_urls
from .store import SqliteStore

app = FastAPI(title="Credential Tracker")
store = SqliteStore(DB_PATH)


def today() -> date:
    return date.fromisoformat(os.environ["CRED_TODAY"]) if "CRED_TODAY" in os.environ else date.today()


def _journeys():
    return load_journeys()  # re-read each request so YAML edits show up without a restart


def _journey(key: str) -> engine.Journey:
    j = _journeys().get(key)
    if not j:
        raise HTTPException(404, f"unknown journey {key!r}")
    return j


def _people_with_creds() -> list[dict]:
    store.sync_roster(load_roster())
    creds: dict[str, list[dict]] = {}
    for c in store.credentials():
        creds.setdefault(c["person_id"], []).append(c)
    return [{**p, "credentials": creds.get(p["person_id"], [])} for p in store.people()]


def _filtered(team: str | None, role: str | None) -> list[dict]:
    """People matching the global Team / Role filters (blank = all)."""
    return [p for p in _people_with_creds()
            if (not team or p["team"] == team) and (not role or p["role"] == role)]


@app.get("/api/filters")
def filters():
    """Options for the global filter bar."""
    ps = _people_with_creds()
    return {"teams": sorted({p["team"] for p in ps if p["team"]}),
            "roles": sorted({p["role"] for p in ps if p["role"]}),
            "types": sorted({c["credential_type"] for p in ps for c in p["credentials"] if c["credential_type"]})}


def _row(p: dict, j: engine.Journey, t: date) -> dict:
    r = engine.evaluate(j, p["credentials"], t)
    names = engine.journey_credential_names(j)
    return {
        "person_id": p["person_id"], "name": p["name"], "team": p["team"], "role": p["role"],
        "stage_key": r.stage_key, "stage_label": r.stage_label, "stage_index": r.stage_index,
        "next_stage": r.next_stage and {"key": r.next_stage.key, "label": r.next_stage.label,
                                        "needed": r.next_stage.needed, "have": len(r.next_stage.held),
                                        "missing": r.next_stage.missing},
        "expiry": engine.worst_status(p["credentials"], names, t),
    }


@app.get("/api/journeys")
def journeys():
    return [{"key": k, "name": j.name, "description": j.description, "group": j.group,
             "group_name": j.group_name, "track_label": j.track_label,
             "stages": [{"key": s.key, "label": s.label} for s in j.stages]}
            for k, j in _journeys().items()]


def _stage_counts(j: engine.Journey, rows: list[dict]) -> list[dict]:
    by_idx = Counter(r["stage_index"] for r in rows)
    stages = [{"key": None, "label": j.empty_label, "count": by_idx[None], "reached": len(rows)}]
    for i, s in enumerate(j.stages):
        stages.append({"key": s.key, "label": s.label, "count": by_idx[i],
                       "reached": sum(c for k, c in by_idx.items() if k is not None and k >= i)})
    return stages


@app.get("/api/journeys/{key}/overview")
def overview(key: str, team: str | None = None, role: str | None = None):
    j, t = _journey(key), today()
    all_people = _people_with_creds()
    rows = [_row(p, j, t) for p in _filtered(team, role)]
    exp = Counter(r["expiry"] for r in rows if r["expiry"])
    return {"journey": {"key": j.key, "name": j.name, "group": j.group, "group_name": j.group_name},
            "total": len(rows), "stages": _stage_counts(j, rows),
            "expiring": dict(exp), "last_refreshed": store.last_refreshed(),
            "teams": sorted({p["team"] for p in all_people if p["team"]}), "n_stages": len(j.stages)}


def _group_journeys(group: str) -> list[engine.Journey]:
    js = [j for j in _journeys().values() if j.group == group]
    if not js:
        raise HTTPException(404, f"unknown group {group!r}")
    return js


@app.get("/api/groups/{group}/overview")
def group_overview(group: str, team: str | None = None, role: str | None = None):
    """Variations (tracks) x stages matrix plus who is where in each variation."""
    tracks, t = _group_journeys(group), today()
    all_people = _people_with_creds()
    people = _filtered(team, role)
    per_person = {p["person_id"]: {j.key: _row(p, j, t) for j in tracks} for p in people}
    track_out = [{"key": j.key, "label": j.track_label,
                  "stages": _stage_counts(j, [per_person[p["person_id"]][j.key] for p in people])} for j in tracks]
    final = {j.key: len(j.stages) - 1 for j in tracks}
    table = []
    for p in people:
        cells = {k: {"stage_label": r["stage_label"], "stage_index": r["stage_index"],
                     "complete": r["stage_index"] == final[k], "expiry": r["expiry"],
                     "next": r["next_stage"] and r["next_stage"]["label"]} for k, r in per_person[p["person_id"]].items()}
        if any(c["stage_index"] is not None for c in cells.values()):
            table.append({"person_id": p["person_id"], "name": p["name"], "team": p["team"], "cells": cells,
                          "expert_in": [j.track_label for j in tracks if cells[j.key]["complete"]]})
    n_experts = [len(r["expert_in"]) for r in table]
    return {"group": {"key": group, "name": tracks[0].group_name}, "total": len(people), "tracks": track_out,
            "people": sorted(table, key=lambda r: (-len(r["expert_in"]), r["name"])),
            "experts": sum(1 for n in n_experts if n >= 1), "multi_experts": sum(1 for n in n_experts if n >= 2),
            "teams": sorted({p["team"] for p in all_people if p["team"]}),
            "last_refreshed": store.last_refreshed()}


@app.get("/api/summary")
def summary(team: str | None = None, role: str | None = None, type: str | None = None):
    """Cross-cutting numbers for the Home page. `type` narrows credential-level numbers only."""
    t = today()
    people = _filtered(team, role)
    def of_type(c: dict) -> bool:
        return not type or c["credential_type"] == type
    held_all = []    # (person, effective entry) that are currently valid, any type
    exp = Counter()
    issued = []
    for p in people:
        eff = engine.effective_entries(p["credentials"])
        held_all += [(p, e) for e in eff.values() if engine.is_valid(e, t)]
        exp.update(e["status"] for e in engine.expiring_entries(p["credentials"], t) if of_type(e))
        issued += [(p, c) for c in p["credentials"] if c["issued_on"] and of_type(c)]
    held = [(p, e) for p, e in held_all if of_type(e)]
    def since(days):
        return sum(1 for _, c in issued if (t - date.fromisoformat(c["issued_on"])).days <= days)
    journeys_out = []
    groups: dict[str, dict] = {}
    for k, j in _journeys().items():
        if j.group:
            rows = [_row(p, j, t) for p in people]
            stages = _stage_counts(j, rows)
            g = groups.setdefault(j.group, {"key": j.group, "name": j.group_name, "total": len(rows),
                                            "tracks": [], "expert_ids": set(), "expiring": 0})
            g["tracks"].append({"key": k, "label": j.track_label, "completed": stages[-1]["count"],
                                "in_progress": sum(s["count"] for s in stages[1:-1])})
            g["expert_ids"].update(r["person_id"] for r in rows if r["stage_index"] == len(j.stages) - 1)
            g["expiring"] += sum(1 for r in rows if r["expiry"])
            continue
        rows = [_row(p, j, t) for p in people]
        stages = _stage_counts(j, rows)
        journeys_out.append({"key": k, "name": j.name, "description": j.description, "total": len(rows),
                             "stages": stages, "completed": stages[-1]["count"],
                             "expiring": sum(1 for r in rows if r["expiry"])})
    recent = sorted(issued, key=lambda pc: pc[1]["issued_on"], reverse=True)[:8]
    teams = Counter(p["team"] or "(no team)" for p in people)
    return {
        "people": len(people), "teams": len(teams), "journeys": len(journeys_out) + len(groups),
        "people_with_certs": len({p["person_id"] for p, e in held_all if e["credential_type"] == "certification"}),
        "certifications_valid": sum(1 for _, e in held_all if e["credential_type"] == "certification"),
        "certifications_total": sum(1 for p in people for e in engine.effective_entries(p["credentials"]).values()
                                    if e["credential_type"] == "certification"),
        "credentials_valid": len(held), "distinct_credentials": len({c["name"] for p in people for c in p["credentials"] if of_type(c)}),
        "issued_30": since(30), "issued_90": since(90),
        "expiring": dict(exp),
        "by_type": [{"type": k, "count": v} for k, v in Counter(e["credential_type"] for _, e in held).most_common()],
        "by_team": [{"team": k, "count": v} for k, v in teams.most_common()],
        "journey_cards": journeys_out,
        "group_cards": [{**{k: v for k, v in g.items() if k != "expert_ids"}, "experts": len(g["expert_ids"])}
                        for g in groups.values()],
        "recent": [{"person_id": p["person_id"], "person": p["name"], "credential": c["name"],
                    "type": c["credential_type"], "issued_on": c["issued_on"]} for p, c in recent],
        "health": {"last_refreshed": store.last_refreshed(),
                   "no_transcript": sum(1 for p in people if not p["transcript_url"]),
                   "never_scraped": sum(1 for p in people if p["transcript_url"] and not p["scraped_at"])},
    }


@app.get("/api/journeys/{key}/people")
def people(key: str, stage: str | None = None, team: str | None = None, role: str | None = None):
    """stage: a stage key, or 'none' for the 'No <first stage>' bucket; omit for everyone."""
    j, t = _journey(key), today()
    rows = [_row(p, j, t) for p in _filtered(team, role)]
    if stage == "none":
        rows = [r for r in rows if r["stage_key"] is None]
    elif stage:
        rows = [r for r in rows if r["stage_key"] == stage]
    return sorted(rows, key=lambda r: r["name"])


@app.get("/api/people/{person_id}")
def person(person_id: str, journey: str):
    j, t = _journey(journey), today()
    p = next((p for p in _people_with_creds() if p["person_id"] == person_id), None)
    if not p:
        raise HTTPException(404, "unknown person")
    r = engine.evaluate(j, p["credentials"], t)
    exp = {e["name"]: e for e in engine.expiring_entries(p["credentials"], t)}
    eff = engine.effective_entries(p["credentials"])
    def stage_dict(s: engine.StageResult):
        return {"key": s.key, "label": s.label, "complete": s.complete, "needed": s.needed,
                "held": [{**h, "expiry": exp.get(h["name"], {}).get("status")} for h in s.held],
                "missing": s.missing}
    return {
        "person": {k: p[k] for k in ("person_id", "name", "team", "role", "transcript_url", "notes", "scraped_at")},
        "stage_key": r.stage_key, "stage_label": r.stage_label,
        "next_stage": r.next_stage and stage_dict(r.next_stage),
        "stages": [stage_dict(s) for s in r.stages], "skipped": r.skipped,
        "credentials": sorted(
            [{**c, "effective": eff[c["name"]] is c or eff[c["name"]] == c,
              "valid": engine.is_valid(c, t)} for c in p["credentials"]],
            key=lambda c: c["issued_on"] or "", reverse=True),
    }


@app.get("/api/expiring")
def expiring(journey: str | None = None, group: str | None = None, team: str | None = None,
             role: str | None = None, type: str | None = None):
    t = today()
    names = None
    if journey:
        names = engine.journey_credential_names(_journey(journey))
    elif group:
        names = set().union(*(engine.journey_credential_names(j) for j in _group_journeys(group)))
    out = []
    for p in _filtered(team, role):
        for e in engine.expiring_entries(p["credentials"], t):
            if (names is None or e["name"] in names) and (not type or e["credential_type"] == type):
                out.append({"person_id": p["person_id"], "person": p["name"], "team": p["team"],
                            "credential": e["name"], "type": e["credential_type"], "expires_on": e["expires_on"],
                            "days_left": e["days_left"], "status": e["status"]})
    return sorted(out, key=lambda e: e["days_left"])


@app.get("/api/catalog")
def catalog(team: str | None = None, role: str | None = None, type: str | None = None):
    """Distinct credential names held by the filtered people, plus journey names that match
    nobody at all (typo check always uses everyone, whatever the filters)."""
    everyone = _people_with_creds()
    people = _filtered(team, role)
    holders: dict[str, set] = {}
    types: dict[str, str] = {}
    sources: dict[str, set] = {}
    for p in people:
        for c in p["credentials"]:
            holders.setdefault(c["name"], set()).add(p["person_id"])
            sources.setdefault(c["name"], set()).add(source_label(c.get("source_url")))
            types[c["name"]] = c["credential_type"]
    used: dict[str, list[str]] = {}
    for j in _journeys().values():
        for s in j.stages:
            for n in s.any_of:
                used.setdefault(n, []).append(f"{j.name} / {s.label}")
    items = [{"name": n, "type": types[n], "holders": len(h), "sources": sorted(sources[n]), "used_in": used.get(n, [])}
             for n, h in holders.items() if not type or types[n] == type]
    known = {c["name"] for p in everyone for c in p["credentials"]}
    return {"credentials": sorted(items, key=lambda i: (-i["holders"], i["name"])),
            "unmatched_in_journeys": sorted(n for n in used if n not in known)}


class NewPerson(BaseModel):
    name: str
    transcript_url: str = ""
    team: str = ""
    role: str = ""
    person_id: str = ""
    notes: str = ""


class RefreshRequest(BaseModel):
    person_ids: list[str]
    force: bool = False


def _check_urls(urls: list[str]) -> None:
    for u in urls:
        if not u.lower().startswith(("http://", "https://")):
            raise HTTPException(422, f"'{u}' must start with http:// or https://")


@app.get("/api/roster")
def roster():
    """Roster rows (CSV is the source of truth) joined with scrape status; one entry per URL."""
    store.sync_roster(load_roster())
    out = []
    for p in store.people():
        counts = store.source_counts(p["person_id"])
        out.append({**{k: p[k] for k in ("person_id", "name", "team", "role", "notes", "credential_count", "scraped_at")},
                    "urls": [{"url": u, "source": source_label(u), "count": counts.get(u)}
                             for u in split_urls(p["transcript_url"])]})
    return out


@app.post("/api/roster")
def add_person(body: NewPerson):
    urls = split_urls(body.transcript_url)
    _check_urls(urls)
    try:
        row = add_roster_row({**body.model_dump(), "transcript_url": join_urls(urls), "active": "true"})
    except ValueError as e:
        raise HTTPException(409 if "already" in str(e) else 422, str(e))
    store.sync_roster(load_roster())
    return {**row, "urls": urls}


class UrlList(BaseModel):
    urls: list[str]


@app.put("/api/roster/{person_id}/urls")
def set_urls(person_id: str, body: UrlList):
    """Replace the list of transcript URLs on a person's roster row (add / remove a source)."""
    urls = split_urls(" ".join(body.urls))
    _check_urls(urls)
    try:
        set_roster_urls(person_id, urls)
    except KeyError:
        raise HTTPException(404, "unknown person")
    store.sync_roster(load_roster())
    store.prune_sources(person_id, urls)
    return {"person_id": person_id, "urls": urls}


_refresh_lock = threading.Lock()


@app.post("/api/roster/refresh")
def refresh_roster(body: RefreshRequest):
    """Scrape the selected people now (sequentially; can take ~10-30s each)."""
    from .cli import refresh_people  # lazy: pulls in Playwright

    if not body.person_ids:
        raise HTTPException(422, "no people selected")
    if not _refresh_lock.acquire(blocking=False):
        raise HTTPException(409, "a refresh is already running")
    try:
        return refresh_people(store, body.person_ids, body.force)
    finally:
        _refresh_lock.release()


@app.get("/api/health")
def health():
    return {"ok": True}


_dist = Path(os.getenv("CRED_FRONTEND_DIST", ROOT / "frontend" / "dist"))
if _dist.is_dir():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):  # client-side routes fall back to index.html
        f = _dist / path
        return FileResponse(f if path and f.is_file() else _dist / "index.html")
