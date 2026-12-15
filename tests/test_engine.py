from datetime import date

from backend.engine import (Journey, Stage, evaluate, expiring_entries,
                            expiry_status, worst_status)

TODAY = date(2026, 12, 14)

J = Journey("champion", "Champion", (
    Stage("associate", "Associate completed", ("A1", "A2")),
    Stage("professional", "Professional completed", ("P1", "P2", "P3"), min_count=2),
    Stage("itil", "ITIL completed", ("I1",)),
    Stage("champion", "Champion status achieved", ("C1",)),
))


def c(name, issued="2025-01-01", exp=None):
    return {"name": name, "issued_on": issued, "expires_on": exp}


def test_nobody_is_no_associate():
    r = evaluate(J, [], TODAY)
    assert r.stage_key is None and r.stage_label == "No Associate"
    assert r.next_stage.key == "associate" and r.next_stage.missing == ["A1", "A2"]


def test_any_of_one_is_enough_and_next_stage_is_up_for():
    r = evaluate(J, [c("A2")], TODAY)
    assert r.stage_key == "associate"
    assert r.next_stage.key == "professional"
    assert r.next_stage.needed == 2 and r.next_stage.held == []


def test_min_count_requires_distinct_names():
    one = evaluate(J, [c("A1"), c("P1")], TODAY)
    assert one.stage_key == "associate"          # needs 2 professional creds
    two = evaluate(J, [c("A1"), c("P1"), c("P3")], TODAY)
    assert two.stage_key == "professional"
    dup = evaluate(J, [c("P1"), c("P1", "2025-06-01")], TODAY)
    assert dup.stage_key is None                  # same name twice != two creds


def test_highest_stage_wins_and_skips_are_noted():
    r = evaluate(J, [c("A1"), c("C1")], TODAY)
    assert r.stage_key == "champion" and r.next_stage is None
    assert r.skipped == ["Professional completed", "ITIL completed"]


def test_expired_does_not_count_but_null_never_expires():
    r = evaluate(J, [c("A1", exp="2026-12-13"), c("A2", exp=None)], TODAY)
    assert r.stage_key == "associate"
    r = evaluate(J, [c("A1", exp="2026-12-13")], TODAY)
    assert r.stage_key is None
    assert evaluate(J, [c("A1", exp="2026-12-14")], TODAY).stage_key == "associate"  # last day


def test_expiring_drops_to_lower_stage_after_expiry():
    entries = [c("A1"), c("P1", exp="2026-12-20"), c("P2")]
    assert evaluate(J, entries, TODAY).stage_key == "professional"
    assert evaluate(J, entries, date(2026, 12, 21)).stage_key == "associate"


def test_expiry_buckets():
    assert expiry_status(date(2026, 12, 20), TODAY) == "d15"
    assert expiry_status(date(2027, 1, 13), TODAY) == "d30"
    assert expiry_status(date(2027, 1, 28), TODAY) == "d45"
    assert expiry_status(date(2027, 2, 12), TODAY) == "d60"
    assert expiry_status(date(2027, 3, 14), TODAY) == "d90"
    assert expiry_status(date(2027, 3, 15), TODAY) is None
    assert expiry_status(None, TODAY) is None
    assert expiry_status(date(2026, 12, 1), TODAY) == "expired"
    assert expiry_status(date(2026, 6, 1), TODAY) is None   # long expired: dropped


def test_renewal_clears_expiring_flag_on_old_entry():
    old = c("P1", "2024-12-20", "2026-12-20")
    assert [e["name"] for e in expiring_entries([old], TODAY)] == ["P1"]
    renewed = c("P1", "2026-12-10", "2028-12-10")
    assert expiring_entries([old, renewed], TODAY) == []
    never = c("P1", "2026-12-10", None)
    assert expiring_entries([old, never], TODAY) == []


def test_worst_status_limited_to_names():
    entries = [c("P1", exp="2026-12-20"), c("X", exp="2027-03-01")]
    assert worst_status(entries, {"P1"}, TODAY) == "d15"
    assert worst_status(entries, {"A1"}, TODAY) is None
    assert worst_status(entries, None, TODAY) == "d15"
