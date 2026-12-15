"""SQLite storage. Swap this class for a Delta/SQL-warehouse implementation later;
the rest of the app only uses the methods below."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .sources import split_urls

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
  person_id TEXT PRIMARY KEY, name TEXT NOT NULL, transcript_url TEXT,
  team TEXT, role TEXT, active INTEGER NOT NULL DEFAULT 1, notes TEXT,
  credential_count INTEGER, scraped_at TEXT
);
CREATE TABLE IF NOT EXISTS credentials (
  person_id TEXT NOT NULL REFERENCES people(person_id) ON DELETE CASCADE,
  name TEXT NOT NULL, website TEXT, issued_on TEXT, expires_on TEXT, credential_type TEXT,
  source_url TEXT
);
CREATE INDEX IF NOT EXISTS ix_cred_person ON credentials(person_id);
"""


class SqliteStore:
    def __init__(self, path: Path | str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)
        with self._conn() as c:
            c.executescript(SCHEMA)
            if "source_url" not in {r["name"] for r in c.execute("PRAGMA table_info(credentials)")}:
                c.execute("ALTER TABLE credentials ADD COLUMN source_url TEXT")  # older databases

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def _all(self, sql: str, args=()) -> list[dict]:
        c = self._conn()
        try:
            return [dict(r) for r in c.execute(sql, args)]
        finally:
            c.close()

    # -- roster ---------------------------------------------------------
    def sync_roster(self, roster: list[dict]) -> None:
        """Upsert roster rows; people removed from the CSV are marked inactive (history kept)."""
        with self._conn() as c:
            ids = [r["person_id"] for r in roster]
            for r in roster:
                c.execute(
                    """INSERT INTO people(person_id,name,transcript_url,team,role,active,notes)
                       VALUES(?,?,?,?,?,?,?)
                       ON CONFLICT(person_id) DO UPDATE SET name=excluded.name,
                         transcript_url=excluded.transcript_url, team=excluded.team,
                         role=excluded.role, active=excluded.active, notes=excluded.notes""",
                    (r["person_id"], r["name"], r["transcript_url"], r["team"], r["role"],
                     int(r["active"]), r["notes"]),
                )
            for r in roster:  # rows scraped before multi-URL support belong to the first listed URL
                urls = split_urls(r["transcript_url"])
                if urls:
                    c.execute("UPDATE credentials SET source_url=? WHERE person_id=? AND source_url IS NULL",
                              (urls[0], r["person_id"]))
            if ids:
                c.execute(
                    f"UPDATE people SET active=0 WHERE person_id NOT IN ({','.join('?' * len(ids))})", ids
                )

    def people(self, active_only: bool = True) -> list[dict]:
        sql = "SELECT * FROM people" + (" WHERE active=1" if active_only else "") + " ORDER BY name"
        return self._all(sql)

    def person(self, person_id: str) -> dict | None:
        rows = self._all("SELECT * FROM people WHERE person_id=?", (person_id,))
        return rows[0] if rows else None

    # -- credentials ----------------------------------------------------
    def credentials(self, person_id: str | None = None) -> list[dict]:
        if person_id:
            return self._all("SELECT * FROM credentials WHERE person_id=? ORDER BY issued_on DESC", (person_id,))
        return self._all("SELECT * FROM credentials")

    def source_counts(self, person_id: str) -> dict[str, int]:
        """{source_url: credentials stored from it} for one person."""
        rows = self._all("SELECT source_url, COUNT(*) AS n FROM credentials WHERE person_id=? GROUP BY source_url",
                         (person_id,))
        return {r["source_url"]: r["n"] for r in rows}

    def replace_credentials(self, person_id: str, rows: list[dict], source_url: str | None = None) -> None:
        """Replace what one source gave this person (all of it if source_url is None)."""
        with self._conn() as c:
            if source_url is None:
                c.execute("DELETE FROM credentials WHERE person_id=?", (person_id,))
            else:
                c.execute("DELETE FROM credentials WHERE person_id=? AND source_url=?", (person_id, source_url))
            c.executemany(
                "INSERT INTO credentials(person_id,name,website,issued_on,expires_on,credential_type,source_url)"
                " VALUES(?,?,?,?,?,?,?)",
                [(person_id, r["name"], r.get("website"), r.get("issued_on"), r.get("expires_on"),
                  r.get("credential_type"), source_url) for r in rows],
            )
            c.execute(
                "UPDATE people SET credential_count=(SELECT COUNT(*) FROM credentials WHERE person_id=?), scraped_at=?"
                " WHERE person_id=?",
                (person_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), person_id),
            )

    def prune_sources(self, person_id: str, keep_urls: list[str]) -> None:
        """Drop credentials that came from a URL no longer on the roster row."""
        if not keep_urls:
            return
        with self._conn() as c:
            c.execute(f"DELETE FROM credentials WHERE person_id=? AND source_url NOT IN ({','.join('?' * len(keep_urls))})",
                      [person_id, *keep_urls])
            c.execute("UPDATE people SET credential_count=(SELECT COUNT(*) FROM credentials WHERE person_id=?)"
                      " WHERE person_id=?", (person_id, person_id))

    def touch_checked(self, person_id: str) -> None:
        """Count was unchanged, so no refresh was needed; record that we checked."""
        with self._conn() as c:
            c.execute("UPDATE people SET scraped_at=? WHERE person_id=?",
                      (datetime.now(timezone.utc).isoformat(timespec="seconds"), person_id))

    def last_refreshed(self) -> str | None:
        rows = self._all("SELECT MAX(scraped_at) AS t FROM people")
        return rows[0]["t"] if rows else None
