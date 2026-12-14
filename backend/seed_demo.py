"""Writes a fake roster + database to data/demo/ for trying the UI.

    python -m backend.seed_demo
    $env:CRED_CONFIG_DIR="data/demo"; $env:CRED_DB="data/demo/demo.db"; uvicorn backend.main:app
"""
import csv
import shutil
from datetime import date, timedelta

from .config import CONFIG_DIR, ROOT, load_journeys
from .store import SqliteStore

OUT = ROOT / "data" / "demo"
TEAMS = ["Data Eng", "Apps", "Platform"]
# (name, highest stage index or None, days until the top credential expires or None)
PEOPLE = [("Avery Cole", None, None), ("Blake Diaz", None, None), ("Casey Ellis", 0, None),
          ("Drew Flynn", 0, 40), ("Emery Gray", 1, 12), ("Finley Hart", 1, None),
          ("Gray Ito", 2, 75), ("Harper Jones", 3, None), ("Indy Kim", 1, -20), ("Jules Lee", 0, 28)]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "journeys").mkdir(exist_ok=True)
    for f in (CONFIG_DIR / "journeys").glob("*.y*ml"):
        shutil.copy(f, OUT / "journeys" / f.name)
    j = next(iter(load_journeys(OUT / "journeys").values()))
    db = OUT / "demo.db"
    db.unlink(missing_ok=True)
    store, today = SqliteStore(db), date.today()
    roster = []
    for i, (name, top, left) in enumerate(PEOPLE):
        pid = name.lower().replace(" ", "-")
        roster.append({"person_id": pid, "name": name, "transcript_url": "", "team": TEAMS[i % 3],
                       "role": "Consultant", "active": "true", "notes": "demo"})
    with open(OUT / "roster.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(roster[0]))
        w.writeheader(); w.writerows(roster)
    from .config import load_roster
    store.sync_roster(load_roster(OUT / "roster.csv"))
    for r, (name, top, left) in zip(roster, PEOPLE):
        rows = []
        for si in range(0 if top is None else top + 1):
            exp = None
            if si == top and left is not None:
                exp = (today + timedelta(days=left)).isoformat()
            rows.append({"name": j.stages[si].any_of[0], "website": "www.databricks.com",
                         "issued_on": (today - timedelta(days=400 - si * 60)).isoformat(),
                         "expires_on": exp, "credential_type": "demo"})
        store.replace_credentials(r["person_id"], rows)
    print(f"Demo data in {OUT}")


main()
