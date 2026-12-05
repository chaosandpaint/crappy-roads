"""tests/test_update.py — Phase 6: does a new scrape become a recorded change?

Phase 6 'done when': a cost change appears in the app without you typing it.
This test does the whole trip on a COPY of data/ in a temp folder:
    fake PDF -> scrape -> bump one cost -> update_costs -> load_seed -> /changes
"""

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import load_seed  # noqa: E402
import scrape_hrtac  # noqa: E402
import update_costs  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "hrtac_sample.pdf"


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """A throwaway copy of the project data, so tests never edit the real CSVs."""
    shutil.copytree(ROOT / "data", tmp_path / "data")
    shutil.copy(ROOT / "schema.sql", tmp_path / "schema.sql")
    monkeypatch.setattr(load_seed, "ROOT", tmp_path)
    monkeypatch.setattr(load_seed, "DATA", tmp_path / "data")
    return tmp_path


def scraped_rows(source_id="2"):
    rows, _ = scrape_hrtac.scrape(FIXTURE)
    # Shape them like the scraper's CSV output: every value is text.
    return [{k: ("" if v is None else str(v)) for k, v in r.items()} | {"source_id": source_id}
            for r in rows]


def test_same_numbers_means_no_changes():
    """The fake PDF matches our data, so nothing should be flagged."""
    _, projects = update_costs.read_csv(ROOT / "data" / "projects.csv")
    assert update_costs.find_changes(scraped_rows(), projects, "2026-12") == []


def test_blank_value_is_not_a_change():
    _, projects = update_costs.read_csv(ROOT / "data" / "projects.csv")
    rows = scraped_rows()
    rows[0]["completion"] = ""
    assert update_costs.find_changes(rows, projects, "2026-12") == []


def test_cost_change_flows_all_the_way_to_the_api(workdir, monkeypatch):
    data = workdir / "data"
    _, projects = update_costs.read_csv(data / "projects.csv")
    rows = scraped_rows()
    denbigh = next(r for r in rows if r["project_id"] == "denbigh-ph2")
    denbigh["total_cost"] = "201500000"        # pretend next month's report says $201.5M

    changes = update_costs.find_changes(rows, projects, "2026-12")
    assert [(c["project_id"], c["old_value"], c["new_value"]) for c in changes] == [
        ("denbigh-ph2", "188100000", "201500000")]

    update_costs.apply_changes(changes, data_dir=data)

    # Idempotent: the same scrape again finds nothing new.
    _, projects = update_costs.read_csv(data / "projects.csv")
    assert update_costs.find_changes(rows, projects, "2026-12") == []

    # Rebuild the DB from the edited CSVs and ask the API.
    db = workdir / "hrinfra.db"
    load_seed.build(db)
    from fastapi.testclient import TestClient
    import app.main as main
    monkeypatch.setattr(main, "DB_PATH", db)
    client = TestClient(main.app)

    feed = client.get("/changes").json()
    assert feed[0]["project_id"] == "denbigh-ph2" and feed[0]["new_value"] == "201500000"
    project = client.get("/projects/denbigh-ph2").json()
    assert project["total_cost"] == 201_500_000
    assert project["cost_history"][-1]["cost"] == 201_500_000
    # Funding rows still say $188.1M, so the $13.4M difference shows as a gap.
    assert project["gap"] == 13_400_000 and project["gap_label"] == "unidentified"
