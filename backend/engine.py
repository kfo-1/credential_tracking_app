"""Pure stage / expiry logic. No I/O: everything takes plain data so it is easy to test.

Rules (agreed with the user):
- A credential entry is *valid* on a date if expires_on is None (never expires) or >= that date.
- A stage is complete when the person holds valid entries for at least ``min_count``
  distinct names from the stage's ``any_of`` list.
- A person's stage is the HIGHEST stage they complete (lower stages may be skipped).
  Nobody below the first stage is reported as ``None`` ("No Associate").
- If a credential name appears more than once, only the entry that lasts longest is
  *effective*; a renewal therefore clears the "expiring" flag on the older entry.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# Days-to-expiry thresholds, tightest first. "expired" is handled separately.
EXPIRY_BUCKETS = (15, 30, 45, 60, 90)
EXPIRED_LOOKBACK_DAYS = 90  # how long an expired credential stays on the "expiring" page


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    any_of: tuple[str, ...]
    min_count: int = 1


@dataclass(frozen=True)
class Journey:
    key: str
    name: str
    stages: tuple[Stage, ...]
    description: str = ""
    group: str | None = None       # set for a track of a multi-track journey, e.g. "project-experts"
    group_name: str = ""           # "Project Experts"
    track_label: str = ""          # "Snowflake Migration"

    @property
    def empty_label(self) -> str:
        """Label for people below the first stage, e.g. 'No Associate'."""
        return "No " + self.stages[0].label.split(" ")[0]


@dataclass
class StageResult:
    key: str
    label: str
    complete: bool
    needed: int
    held: list[dict] = field(default_factory=list)       # valid entries counted
    missing: list[str] = field(default_factory=list)     # any_of names not validly held


@dataclass
class PersonResult:
    stage_index: int | None            # None => below the first stage
    stage_key: str | None
    stage_label: str
    next_stage: StageResult | None     # None when already at the final stage
    stages: list[StageResult]
    skipped: list[str]                 # labels of incomplete stages below the current one


def parse_date(value: str | date | None) -> date | None:
    if value is None or value == "":
        return None
    return value if isinstance(value, date) else date.fromisoformat(value)


def is_valid(entry: dict, today: date) -> bool:
    exp = parse_date(entry.get("expires_on"))
    return exp is None or exp >= today


def effective_entries(entries: list[dict]) -> dict[str, dict]:
    """One entry per credential name: the one that lasts longest (None = forever)."""
    best: dict[str, dict] = {}
    for e in entries:
        cur = best.get(e["name"])
        if cur is None or _lasts_longer(e, cur):
            best[e["name"]] = e
    return best


def _lasts_longer(a: dict, b: dict) -> bool:
    ea, eb = parse_date(a.get("expires_on")), parse_date(b.get("expires_on"))
    if ea is None:
        return eb is not None or (a.get("issued_on") or "") > (b.get("issued_on") or "")
    if eb is None:
        return False
    return (ea, a.get("issued_on") or "") > (eb, b.get("issued_on") or "")


def evaluate(journey: Journey, entries: list[dict], today: date) -> PersonResult:
    eff = effective_entries(entries)
    results: list[StageResult] = []
    for st in journey.stages:
        held = [eff[n] for n in st.any_of if n in eff and is_valid(eff[n], today)]
        held_names = {h["name"] for h in held}
        results.append(
            StageResult(
                key=st.key,
                label=st.label,
                complete=len(held) >= st.min_count,
                needed=st.min_count,
                held=held,
                missing=[n for n in st.any_of if n not in held_names],
            )
        )
    idx = max((i for i, r in enumerate(results) if r.complete), default=None)
    nxt_i = 0 if idx is None else idx + 1
    return PersonResult(
        stage_index=idx,
        stage_key=None if idx is None else results[idx].key,
        stage_label=journey.empty_label if idx is None else results[idx].label,
        next_stage=results[nxt_i] if nxt_i < len(results) else None,
        stages=results,
        skipped=[r.label for r in results[: (idx or 0)] if not r.complete],
    )


def expiry_status(expires_on: date | None, today: date) -> str | None:
    """'expired' | 'd15' | 'd30' | 'd45' | 'd60' | 'd90' | None (not expiring soon / never)."""
    if expires_on is None:
        return None
    days = (expires_on - today).days
    if days < 0:
        return "expired" if -days <= EXPIRED_LOOKBACK_DAYS else None
    for b in EXPIRY_BUCKETS:
        if days <= b:
            return f"d{b}"
    return None


def expiring_entries(entries: list[dict], today: date) -> list[dict]:
    """Effective entries that are expired (recently) or expire within 90 days.

    Superseded entries (same name, a later-lasting entry exists) are excluded.
    """
    out = []
    for e in effective_entries(entries).values():
        exp = parse_date(e.get("expires_on"))
        status = expiry_status(exp, today)
        if status:
            out.append({**e, "status": status, "days_left": (exp - today).days})
    return sorted(out, key=lambda e: e["days_left"])


def worst_status(entries: list[dict], names: set[str] | None, today: date) -> str | None:
    """Tightest expiry status among effective entries (optionally limited to ``names``)."""
    order = ["expired", "d15", "d30", "d45", "d60", "d90"]
    found = [
        e["status"]
        for e in expiring_entries(entries, today)
        if names is None or e["name"] in names
    ]
    return min(found, key=order.index) if found else None


def journey_credential_names(journey: Journey) -> set[str]:
    return {n for st in journey.stages for n in st.any_of}


__all__ = [
    "Stage", "Journey", "StageResult", "PersonResult", "evaluate", "expiring_entries",
    "expiry_status", "worst_status", "journey_credential_names", "effective_entries",
    "is_valid", "parse_date",
]
