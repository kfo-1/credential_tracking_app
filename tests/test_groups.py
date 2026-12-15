import importlib

import pytest
from fastapi.testclient import TestClient

CSV = "person_id,name,transcript_url,team,role,active,notes\nann,Ann,,Data,,true,\nbob,Bob,,Apps,,true,\ncy,Cy,,Apps,,true,\n"
YAML = """name: Project Experts
tracks:
  - key: snow
    label: Snowflake
    stages:
      - {key: prep, label: Preparation completed, any_of: [S-Prep]}
      - {key: expert, label: Project Expert, any_of: [S-Expert]}
  - key: rs
    label: Redshift
    stages:
      - {key: prep, label: Preparation completed, any_of: [R-Prep]}
      - {key: expert, label: Project Expert, any_of: [R-Expert]}
"""


def cred(name):
    return {"name": name, "issued_on": "2026-01-01", "expires_on": None, "credential_type": "x"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "journeys").mkdir()
    (tmp_path / "roster.csv").write_text(CSV)
    (tmp_path / "journeys" / "px.yaml").write_text(YAML)
    monkeypatch.setenv("CRED_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CRED_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("CRED_TODAY", "2026-12-14")
    monkeypatch.setenv("CRED_FRONTEND_DIST", str(tmp_path / "nodist"))
    from backend import config, main
    importlib.reload(config); importlib.reload(main)
    main.store.sync_roster(config.load_roster())
    main.store.replace_credentials("ann", [cred("S-Expert"), cred("R-Expert")])   # expert in both
    main.store.replace_credentials("bob", [cred("S-Prep")])                      # in progress in one
    return TestClient(main.app)


def test_tracks_become_grouped_journeys(client):
    js = {j["key"]: j for j in client.get("/api/journeys").json()}
    assert set(js) == {"px--snow", "px--rs"}
    assert js["px--snow"]["name"] == "Project Experts: Snowflake" and js["px--snow"]["group"] == "px"
    o = client.get("/api/journeys/px--snow/overview").json()
    assert o["journey"]["group_name"] == "Project Experts"
    assert [s["label"] for s in o["stages"]][0] == "No Preparation"


def test_group_overview_lists_variations_and_people(client):
    g = client.get("/api/groups/px/overview").json()
    assert g["total"] == 3 and g["experts"] == 1 and g["multi_experts"] == 1
    snow = next(t for t in g["tracks"] if t["label"] == "Snowflake")
    assert [s["count"] for s in snow["stages"]] == [1, 1, 1]       # cy none, bob prep, ann expert
    assert [p["name"] for p in g["people"]] == ["Ann", "Bob"]      # cy has no progress
    assert g["people"][0]["expert_in"] == ["Snowflake", "Redshift"]
    assert g["people"][1]["cells"]["px--snow"]["next"] == "Project Expert"
    assert client.get("/api/groups/nope/overview").status_code == 404


def test_summary_has_group_card_and_expiring_group_filter(client):
    s = client.get("/api/summary").json()
    assert s["journey_cards"] == [] and s["journeys"] == 1
    card = s["group_cards"][0]
    assert card["name"] == "Project Experts" and card["experts"] == 1
    assert [t["completed"] for t in card["tracks"]] == [1, 1]
    assert client.get("/api/expiring", params={"group": "px"}).status_code == 200
