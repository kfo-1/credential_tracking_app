"""CLI:  python -m backend refresh [--force] [--person ID]"""
from __future__ import annotations

import argparse

from . import cred_gathering
from .config import DB_PATH, load_roster
from .store import SqliteStore


def refresh_people(store: SqliteStore, ids: list[str] | None = None, force: bool = False) -> list[dict]:
    """Refresh the given people (all if ids is None). Returns one result dict per person:
    {person_id, name, status: refreshed|unchanged|skipped|failed, count, message}."""
    store.sync_roster(load_roster())
    out = []
    for p in store.people():
        if ids is not None and p["person_id"] not in ids:
            continue
        res = {"person_id": p["person_id"], "name": p["name"], "count": p["credential_count"]}
        if not p["transcript_url"]:
            out.append({**res, "status": "skipped", "message": "no transcript_url"})
            continue
        known = None if force or p["credential_count"] is None else p["credential_count"]
        try:
            rows = cred_gathering.scrape_transcript(p["transcript_url"], known_count=known)
        except Exception as e:  # keep going: one bad transcript shouldn't stop the run
            out.append({**res, "status": "failed", "message": f"{type(e).__name__}: {e}"})
            continue
        if rows is None:
            store.touch_checked(p["person_id"])
            out.append({**res, "status": "unchanged", "message": f"{known} credentials, no refresh needed"})
        else:
            store.replace_credentials(p["person_id"], rows)
            out.append({**res, "status": "refreshed", "count": len(rows), "message": f"{len(rows)} credentials"})
    return out


def refresh(store: SqliteStore, force: bool = False, only: str | None = None) -> None:
    for r in refresh_people(store, [only] if only else None, force):
        print(f"- {r['name']}: {r['status']} ({r['message']})")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m backend")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh", help="scrape transcripts whose credential count changed")
    r.add_argument("--force", action="store_true", help="re-scrape everyone regardless of count")
    r.add_argument("--person", help="only this person_id")
    args = ap.parse_args()
    if args.cmd == "refresh":
        refresh(SqliteStore(DB_PATH), force=args.force, only=args.person)


if __name__ == "__main__":
    main()
