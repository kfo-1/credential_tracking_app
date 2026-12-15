import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

CSV = "person_id,name,transcript_url,team,role,active,notes\n" + "\n".join([
    "ann,Ann,,Data,Eng,true,", "bob,Bob,,Data,Eng,true,", "cy,Cy,,Apps,PM,true,", "dee,Dee,,Apps,,false,"])
YAML = """name: J
stages:
  - {key: associate, label: Associate completed, any_of: [A]}
  - {key: professional, label: Professional completed, any_of: [P]}
"""


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "journeys").mkdir()
    (tmp_path / "roster.csv").write_text(CSV)
    (tmp_path / "journeys" / "j.yaml").write_text(YAML)
    monkeypatch.setenv("CRED_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CRED_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("CRED_TODAY", "2026-12-14")
    monkeypatch.setenv("CRED_FRONTEND_DIST", str(tmp_path / "nodist"))
    import importlib
    from backend import config, main
    importlib.reload(config); importlib.reload(main)
    main.store.sync_roster(config.load_roster())
    main.store.replace_credentials("ann", [{"name": "A", "issued_on": "2025-01-01", "expires_on": None,
                                            "credential_type": "certification"}])
    main.store.replace_credentials("bob", [{"name": "P", "issued_on": "2024-12-20", "expires_on": "2026-12-20",
                                            "credential_type": "certification"}])
    return TestClient(main.app)


def test_overview_counts_add_up_and_skip_inactive(client):
    o = client.get("/api/journeys/j/overview").json()
    assert o["total"] == 3                      # dee is inactive
    counts = {s["label"]: s["count"] for s in o["stages"]}
    assert counts == {"No Associate": 1, "Associate completed": 1, "Professional completed": 1}
    assert o["stages"][1]["reached"] == 2       # ann + bob reached >= associate
    assert o["expiring"] == {"d15": 1}


def test_people_filter_and_next_stage(client):
    none = client.get("/api/journeys/j/people", params={"stage": "none"}).json()
    assert [p["name"] for p in none] == ["Cy"] and none[0]["next_stage"]["key"] == "associate"
    ann = client.get("/api/journeys/j/people", params={"stage": "associate"}).json()[0]
    assert ann["next_stage"]["missing"] == ["P"]
    bob = client.get("/api/journeys/j/people", params={"stage": "professional"}).json()[0]
    assert bob["expiry"] == "d15" and bob["next_stage"] is None


def test_team_filter(client):
    assert client.get("/api/journeys/j/overview", params={"team": "Apps"}).json()["total"] == 1


def test_person_detail_and_expiring_and_catalog(client):
    d = client.get("/api/people/bob", params={"journey": "j"}).json()
    assert d["stage_label"] == "Professional completed" and d["skipped"] == ["Associate completed"]
    e = client.get("/api/expiring").json()
    assert [(x["person"], x["status"]) for x in e] == [("Bob", "d15")]
    cat = client.get("/api/catalog").json()
    assert {c["name"] for c in cat["credentials"]} == {"A", "P"} and cat["unmatched_in_journeys"] == []
    assert client.get("/api/journeys/nope/overview").status_code == 404


def test_summary(client):
    s = client.get("/api/summary").json()
    assert s["people"] == 3 and s["journeys"] == 1 and s["teams"] == 2
    assert s["credentials_valid"] == 2 and s["distinct_credentials"] == 2
    assert s["people_with_certs"] == 2 and s["certifications_valid"] == 2 and s["certifications_total"] == 2
    assert s["expiring"] == {"d15": 1}
    assert s["by_type"] == [{"type": "certification", "count": 2}]
    jc = s["journey_cards"][0]
    assert jc["key"] == "j" and jc["completed"] == 1 and jc["total"] == 3
    assert s["health"]["no_transcript"] == 3
    assert client.get("/api/summary", params={"team": "Apps"}).json()["people"] == 1


def test_role_and_type_filters(client):
    assert client.get("/api/filters").json() == {"teams": ["Apps", "Data"], "roles": ["Eng", "PM"], "types": ["certification"]}
    assert client.get("/api/journeys/j/overview", params={"role": "Eng"}).json()["total"] == 2
    assert client.get("/api/summary", params={"role": "PM"}).json()["people"] == 1
    both = client.get("/api/summary", params={"team": "Data", "role": "PM"}).json()
    assert both["people"] == 0
    # type narrows credential numbers but not people or journey counts
    s = client.get("/api/summary", params={"type": "badge"}).json()
    assert s["people"] == 3 and s["credentials_valid"] == 0 and s["expiring"] == {} and s["recent"] == []
    assert s["journey_cards"][0]["completed"] == 1
    assert client.get("/api/expiring", params={"type": "badge"}).json() == []
    assert len(client.get("/api/expiring", params={"type": "certification"}).json()) == 1
    cat = client.get("/api/catalog", params={"team": "Apps"}).json()
    assert cat["credentials"] == [] and cat["unmatched_in_journeys"] == []   # filter doesn't create false typos


def test_add_person_appends_csv_and_rejects_duplicates(client, tmp_path):
    r = client.post("/api/roster", json={"name": "Eve Adams", "team": "Data", "role": "Eng",
                                         "transcript_url": "https://example.com/t"})
    assert r.status_code == 200 and r.json()["person_id"] == "eve-adams"
    assert "eve-adams" in (tmp_path / "roster.csv").read_text()
    assert "Eve Adams" in [p["name"] for p in client.get("/api/roster").json()]
    assert client.post("/api/roster", json={"name": "Eve Adams"}).status_code == 409
    assert client.post("/api/roster", json={"name": " "}).status_code == 422
    assert client.post("/api/roster", json={"name": "Zed", "transcript_url": "ftp://x"}).status_code == 422


def test_refresh_selected_rows(client, monkeypatch):
    from backend import cred_gathering
    calls = []

    def fake(url, known_count=None):
        calls.append(known_count)
        return [{"name": "A", "issued_on": "2025-01-01", "expires_on": None, "credential_type": "certification"}]
    monkeypatch.setattr(cred_gathering, "scrape_transcript", fake)
    client.post("/api/roster", json={"name": "Eve", "transcript_url": "https://example.com/t"})
    r = client.post("/api/roster/refresh", json={"person_ids": ["eve", "ann"], "force": True}).json()
    by = {x["person_id"]: x for x in r}
    assert by["eve"]["status"] == "refreshed" and by["ann"]["status"] == "skipped"  # ann has no url
    assert calls == [None]                                                          # force => no count shortcut
    assert client.post("/api/roster/refresh", json={"person_ids": []}).status_code == 422


def test_multiple_urls_per_person_and_catalog_source(client, monkeypatch, tmp_path):
    from backend import cred_gathering
    seen = []

    def fake(url, known_count=None):
        seen.append((url, known_count))
        name = "X-" + url.split("//")[1].split("/")[0]
        return [{"name": name, "issued_on": "2025-01-01", "expires_on": None, "credential_type": "badge"}]
    monkeypatch.setattr(cred_gathering, "scrape_transcript", fake)
    a, b = "https://www.credential.net/p/1", "https://credentials.databricks.com/p/2"
    r = client.post("/api/roster", json={"name": "Eve", "transcript_url": f"{a} | {b}"})
    assert r.json()["urls"] == [a, b]
    out = client.post("/api/roster/refresh", json={"person_ids": ["eve"]}).json()[0]
    assert out["status"] == "refreshed" and out["count"] == 2
    row = next(p for p in client.get("/api/roster").json() if p["person_id"] == "eve")
    assert [(u["source"], u["count"]) for u in row["urls"]] == [("credential.net", 1), ("credentials.databricks.com", 1)]
    cat = {c["name"]: c for c in client.get("/api/catalog").json()["credentials"]}
    assert cat["X-www.credential.net"]["sources"] == ["credential.net"]

    seen.clear()  # second run: each URL is checked against its own stored count
    client.post("/api/roster/refresh", json={"person_ids": ["eve"]})
    assert seen == [(a, 1), (b, 1)]

    # dropping a URL removes only what it contributed
    assert client.put("/api/roster/eve/urls", json={"urls": [b]}).json()["urls"] == [b]
    row = next(p for p in client.get("/api/roster").json() if p["person_id"] == "eve")
    assert row["credential_count"] == 1 and [u["url"] for u in row["urls"]] == [b]
    assert client.put("/api/roster/nobody/urls", json={"urls": [b]}).status_code == 404
    assert client.put("/api/roster/eve/urls", json={"urls": ["nope"]}).status_code == 422
    assert "eve" in (tmp_path / "roster.csv").read_text() and "| " not in (tmp_path / "roster.csv").read_text()
