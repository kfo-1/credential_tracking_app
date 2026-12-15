"""Loads config/roster.csv and config/journeys/*.yaml."""
from __future__ import annotations

import csv
import os
import re
from pathlib import Path

import yaml

from .engine import Journey, Stage
from .sources import join_urls

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.getenv("CRED_CONFIG_DIR", ROOT / "config"))
DB_PATH = Path(os.getenv("CRED_DB", ROOT / "data" / "credentials.db"))
ROSTER_COLUMNS = ["person_id", "name", "transcript_url", "team", "role", "active", "notes"]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def load_roster(path: Path | None = None) -> list[dict]:
    path = path or CONFIG_DIR / "roster.csv"
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = []
        for r in csv.DictReader(f):
            r = {k: (r.get(k) or "").strip() for k in ROSTER_COLUMNS}
            if not r["name"] and not r["person_id"]:
                continue
            r["person_id"] = r["person_id"] or slugify(r["name"])
            r["active"] = r["active"].lower() not in ("false", "no", "0", "n")
            rows.append(r)
    return rows


def add_roster_row(row: dict, path: Path | None = None) -> dict:
    """Append one person to the roster CSV. Raises ValueError on a missing name or duplicate id."""
    path = path or CONFIG_DIR / "roster.csv"
    row = {k: str(row.get(k) or "").strip() for k in ROSTER_COLUMNS}
    if not row["name"]:
        raise ValueError("name is required")
    row["person_id"] = slugify(row["person_id"] or row["name"])
    if not row["person_id"]:
        raise ValueError("could not derive a person_id from the name")
    if row["person_id"] in {r["person_id"] for r in load_roster(path)}:
        raise ValueError(f"person_id '{row['person_id']}' is already in the roster")
    row["active"] = "false" if row["active"].lower() in ("false", "no", "0", "n") else "true"
    needs_nl = path.exists() and path.stat().st_size > 0 and not path.read_bytes().endswith(b"\n")
    with open(path, "a", newline="", encoding="utf-8") as f:
        if needs_nl:
            f.write("\r\n")
        csv.DictWriter(f, fieldnames=ROSTER_COLUMNS).writerow(row)
    return row


def set_roster_urls(person_id: str, urls: list[str], path: Path | None = None) -> None:
    """Rewrite one person's transcript_url cell (several URLs are stored ' | ' separated)."""
    path = path or CONFIG_DIR / "roster.csv"
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    hit = False
    for r in rows:
        if (r.get("person_id") or slugify(r.get("name") or "")) == person_id:
            r["person_id"] = person_id
            r["transcript_url"] = join_urls(urls)
            hit = True
    if not hit:
        raise KeyError(person_id)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ROSTER_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _stages(raw: list[dict]) -> tuple[Stage, ...]:
    return tuple(
        Stage(key=s["key"], label=s["label"], any_of=tuple(s["any_of"]), min_count=int(s.get("min_count", 1)))
        for s in raw
    )


def load_journeys(directory: Path | None = None) -> dict[str, Journey]:
    """One Journey per YAML file, or one per entry under `tracks:` (a group of variations,
    e.g. Project Experts: Snowflake / Redshift / ...). Track journeys carry group info."""
    directory = directory or CONFIG_DIR / "journeys"
    journeys: dict[str, Journey] = {}
    for f in sorted(directory.glob("*.y*ml")):
        doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        key = doc.get("key") or f.stem
        if "tracks" in doc:
            for t in doc["tracks"]:
                k = f"{key}--{t['key']}"
                journeys[k] = Journey(k, f"{doc['name']}: {t['label']}", _stages(t["stages"]),
                                      t.get("description", doc.get("description", "")),
                                      group=key, group_name=doc["name"], track_label=t["label"])
        else:
            journeys[key] = Journey(key, doc["name"], _stages(doc["stages"]), doc.get("description", ""))
    return journeys
