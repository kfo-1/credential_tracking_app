"""CLI:  python -m backend refresh [--force] [--person ID]"""
from __future__ import annotations

import argparse

from . import cred_gathering
from .config import DB_PATH, load_roster
from .sources import source_label, split_urls
from .store import SqliteStore


def refresh_people(store: SqliteStore, ids: list[str] | None = None, force: bool = False) -> list[dict]:
    """Refresh the given people (all if ids is None), scraping every URL on their roster row.
    Returns one result per person: {person_id, name, status: refreshed|unchanged|skipped|failed, count, message}.
    A URL whose credential count is unchanged is skipped unless force."""
    store.sync_roster(load_roster())
    out = []
    for p in store.people():
        if ids is not None and p["person_id"] not in ids:
            continue
        urls = split_urls(p["transcript_url"])
        if not urls:
            out.append({"person_id": p["person_id"], "name": p["name"], "count": p["credential_count"],
                        "status": "skipped", "message": "no transcript_url"})
            continue
        store.prune_sources(p["person_id"], urls)
        counts = store.source_counts(p["person_id"])
        notes, states = [], set()
        for url in urls:
            label = source_label(url)
            known = None if force or url not in counts else counts[url]
            try:
                rows = cred_gathering.scrape_transcript(url, known_count=known)
            except Exception as e:  # keep going: one bad transcript shouldn't stop the run
                states.add("failed"); notes.append(f"{label}: {type(e).__name__}: {e}")
                continue
            if rows is None:
                store.touch_checked(p["person_id"])
                states.add("unchanged"); notes.append(f"{label}: unchanged ({known})")
            else:
                store.replace_credentials(p["person_id"], rows, url)
                states.add("refreshed"); notes.append(f"{label}: {len(rows)}")
        status = ("failed" if "failed" in states else "refreshed" if "refreshed" in states else "unchanged")
        total = (store.person(p["person_id"]) or {}).get("credential_count")
        out.append({"person_id": p["person_id"], "name": p["name"], "count": total,
                    "status": status, "message": "; ".join(notes)})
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
