"""tests/test_data.py — the plan's "data-honesty rules", written as code.

Run:  python3 -m pytest -v

Each test is one rule. If you break a rule while editing a CSV, the test that
fails tells you which rule and which row. That's the whole point of tests:
they turn "I hope it's right" into "it's checked every time".
"""

import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import load_seed  # noqa: E402  (import after fixing sys.path)

# Sources round to $0.1M, so two rounded numbers can disagree by a little.
ROUNDING_TOLERANCE = 200_000  # $0.2M


@pytest.fixture(scope="session")
def db(tmp_path_factory):
    """Build a fresh test database from the CSVs (never touches your real hrinfra.db)."""
    path = tmp_path_factory.mktemp("db") / "test.db"
    load_seed.build(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    yield conn
    conn.close()


def test_foreign_keys_all_point_somewhere(db):
    """Rule: every number links to a source. A source_id pointing at nothing is a broken link."""
    broken = db.execute("PRAGMA foreign_key_check").fetchall()
    assert broken == [], f"Rows pointing at missing parents: {[tuple(r) for r in broken]}"


def test_every_project_cost_has_a_source(db):
    """Rule: no source, no number."""
    rows = db.execute(
        "SELECT id FROM projects WHERE total_cost IS NOT NULL AND source_id IS NULL"
    ).fetchall()
    assert [r["id"] for r in rows] == []


def test_funding_never_exceeds_cost(db):
    """Funding can be LESS than cost (that's an honest 'unidentified' gap),
    but more than cost means a typo or double counting."""
    rows = db.execute(
        """SELECT p.id, p.total_cost, SUM(f.amount) AS funded
           FROM projects p JOIN funding f ON f.project_id = p.id
           GROUP BY p.id"""
    ).fetchall()
    for r in rows:
        assert r["funded"] <= r["total_cost"] + ROUNDING_TOLERANCE, (
            f"{r['id']}: funding {r['funded']:,} > cost {r['total_cost']:,}"
        )


def test_planned_projects_use_future_year_dollars(db):
    """Rule: label future-year (YOE) dollars separately from today's dollars."""
    rows = db.execute(
        "SELECT id FROM projects WHERE status = 'planned' AND cost_basis != 'yoe'"
    ).fetchall()
    assert [r["id"] for r in rows] == []


def test_no_money_on_both_parent_and_child(db):
    """Rule: don't count the same money twice. If a package (parent) has funding
    rows, its segments (children) must not ALSO have funding rows."""
    rows = db.execute(
        """SELECT c.id AS child, c.parent_id AS parent
           FROM projects c
           WHERE c.parent_id IS NOT NULL
             AND EXISTS (SELECT 1 FROM funding WHERE project_id = c.id)
             AND EXISTS (SELECT 1 FROM funding WHERE project_id = c.parent_id)"""
    ).fetchall()
    assert [tuple(r) for r in rows] == []


def test_dollars_are_whole_integers(db):
    """Rule: money is stored as whole-dollar integers, never floats."""
    for table, col in [("projects", "total_cost"), ("funding", "amount"), ("cost_history", "cost")]:
        bad = db.execute(
            f"SELECT COUNT(*) FROM {table} WHERE {col} IS NOT NULL AND typeof({col}) != 'integer'"
        ).fetchone()[0]
        assert bad == 0, f"{table}.{col} has {bad} non-integer values"


# --- API tests ------------------------------------------------------------------

@pytest.fixture(scope="session")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    path = tmp_path_factory.mktemp("api") / "api.db"
    load_seed.build(path)
    os.environ["HRINFRA_DB"] = str(path)
    import app.main as main
    main.DB_PATH = path
    return TestClient(main.app)


def test_hrbt_has_four_funding_rows_and_a_source(client):
    """The plan's Phase 2 'done when' check."""
    r = client.get("/projects/hrbt-expansion")
    assert r.status_code == 200
    body = r.json()
    assert len(body["funding"]) == 4
    assert body["sources"] and body["sources"][0]["url"].startswith("https://")


def test_express_lanes_gap_is_shown_not_hidden(client):
    """$1,019.2M cost - $1,018.8M sourced = $0.4M unidentified."""
    body = client.get("/projects/hreln-2026").json()
    assert body["gap"] == 400_000
    assert body["gap_label"] == "unidentified"


def test_unknown_project_is_404(client):
    assert client.get("/projects/not-a-real-project").status_code == 404


def test_filter_cannot_be_used_for_sql_injection(client):
    """A classic injection string should match nothing, not everything."""
    r = client.get("/projects", params={"city": "x' OR '1'='1"})
    assert r.status_code == 200
    assert r.json() == []


def test_federal_infrastructure_excludes_ship_repair_contracts(client):
    """Maritime Administration contracts (drydock repairs) are not infrastructure."""
    awards = client.get("/federal/awards", params={"group": "infrastructure", "limit": 200}).json()
    assert not any(a["sub_agency"] == "Maritime Administration" and a["category"] == "contracts"
                   for a in awards)
