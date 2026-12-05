"""app/main.py — a read-only API over hrinfra.db, plus the map page.

Run it (from the project folder):
    python3 load_seed.py                 # build the database first
    uvicorn app.main:app --reload        # then open http://localhost:8000
                                         # and the free API docs at http://localhost:8000/docs

Endpoints
    GET /projects                 list, with optional ?city= &type= &status=
    GET /projects/{id}            one project + funding rows + sources + cost history + gap
    GET /summary/by-stream        region-wide dollars per funding stream
    GET /changes                  "what changed" feed (cost and date changes)
    GET /federal/summary          federal award $ per city (infrastructure/defense/other)
    GET /federal/awards           largest federal awards, ?city= &group=
    GET /sources                  every cited document
"""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
# An environment variable lets tests (and Docker later) point at a different file.
DB_PATH = Path(os.environ.get("HRINFRA_DB", ROOT / "hrinfra.db"))

app = FastAPI(
    title="Hampton Roads Infrastructure Money Tracker",
    description="Every dollar figure links to the public document it came from.",
)


@contextmanager
def get_conn():
    """Open the database read-only, and always close it when the `with` block ends.

    Gotcha: `with sqlite3.connect(...) as conn:` does NOT close the connection — it
    only commits or rolls back. That's why this helper exists.
    `mode=ro` means this API physically cannot change data, even if a bug tried to.
    row_factory = sqlite3.Row lets us read columns by name: row["name"].
    """
    if not DB_PATH.exists():
        raise HTTPException(500, f"{DB_PATH.name} not found. Run: python3 load_seed.py")
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def money_gap(total_cost, funded):
    """Compare a project's stated cost to the funding we can actually source.

    Data-honesty rule: never quietly fill a gap. If the sources don't add up,
    say so: 'unidentified' money (short) or 'over' (usually rounding in the source).
    """
    if total_cost is None:
        return {"funded": funded, "gap": None, "gap_label": "no total cost published"}
    gap = total_cost - funded
    if gap > 0:
        label = "unidentified"
    elif gap < 0:
        label = "over (sources add to more than the stated cost — check rounding)"
    else:
        label = "fully sourced"
    return {"funded": funded, "gap": gap, "gap_label": label}


@app.get("/projects")
def list_projects(
    city: str | None = Query(None, description="Part of a city name, e.g. Norfolk"),
    type: str | None = Query(None, description="road | transit | flood | water | port"),
    status: str | None = Query(None, description="planned | design | construction | complete"),
):
    # Build the WHERE clause from pieces. Values go in `params`, NEVER pasted into
    # the SQL string — the ? placeholders are what block SQL injection.
    where, params = [], []
    if city:
        where.append("p.city LIKE ?")
        params.append(f"%{city}%")
    if type:
        where.append("p.type = ?")
        params.append(type)
    if status:
        where.append("p.status = ?")
        params.append(status)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    # LEFT JOIN keeps projects that have NO funding rows (a plain JOIN would drop
    # them, and they'd vanish from the map). COALESCE turns SUM's NULL into 0.
    sql = f"""
        SELECT p.*, COALESCE(SUM(f.amount), 0) AS funded
        FROM projects p
        LEFT JOIN funding f ON f.project_id = p.id
        {where_sql}
        GROUP BY p.id
        ORDER BY p.total_cost DESC
    """
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d.update(money_gap(d["total_cost"], d.pop("funded")))
        out.append(d)
    return out


@app.get("/projects/{project_id}")
def get_project(project_id: str):
    with get_conn() as conn:
        project = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if project is None:
            raise HTTPException(404, f"No project with id '{project_id}'")

        # JOIN each funding row to the source it came from, so the page can link it.
        funding = conn.execute(
            """
            SELECT f.stream, f.kind, f.amount,
                   s.id AS source_id, s.title AS source_title, s.url AS source_url
            FROM funding f
            JOIN sources s ON s.id = f.source_id
            WHERE f.project_id = ?
            ORDER BY f.amount DESC
            """,
            (project_id,),
        ).fetchall()

        history = conn.execute(
            """
            SELECT h.as_of, h.cost, s.title AS source_title, s.url AS source_url
            FROM cost_history h JOIN sources s ON s.id = h.source_id
            WHERE h.project_id = ? ORDER BY h.as_of
            """,
            (project_id,),
        ).fetchall()

        # Every distinct source cited anywhere on this project (cost + funding + history).
        sources = conn.execute(
            """
            SELECT * FROM sources WHERE id IN (
                SELECT source_id FROM projects WHERE id = :pid
                UNION SELECT source_id FROM funding WHERE project_id = :pid
                UNION SELECT source_id FROM cost_history WHERE project_id = :pid
            ) ORDER BY id
            """,
            {"pid": project_id},
        ).fetchall()

        children = conn.execute(
            "SELECT id, name FROM projects WHERE parent_id = ?", (project_id,)
        ).fetchall()

    d = dict(project)
    d["funding"] = [dict(r) for r in funding]
    d["cost_history"] = [dict(r) for r in history]
    d["sources"] = [dict(r) for r in sources]
    d["children"] = [dict(r) for r in children]
    d.update(money_gap(d["total_cost"], sum(r["amount"] for r in funding)))
    return d


@app.get("/summary/by-stream")
def summary_by_stream():
    """Total dollars per (stream, kind) across the region.

    Double-counting rule: a package (parent) and its segments (children) can't
    both be counted. We only count funding attached to top-level projects
    (parent_id IS NULL).
    """
    sql = """
        SELECT f.stream, f.kind, SUM(f.amount) AS total, COUNT(DISTINCT f.project_id) AS projects
        FROM funding f
        JOIN projects p ON p.id = f.project_id
        WHERE p.parent_id IS NULL
        GROUP BY f.stream, f.kind
        ORDER BY total DESC
    """
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(sql).fetchall()]
        totals = conn.execute(
            """SELECT COALESCE(SUM(total_cost), 0) FROM projects
               WHERE parent_id IS NULL AND status != 'planned'"""
        ).fetchone()[0]
    sourced = sum(r["total"] for r in rows)
    return {
        "streams": rows,
        "sourced_total": sourced,
        # Planned projects have no funding rows and are in future-year (YOE) dollars,
        # so they're left out of this comparison instead of mixed in.
        "cost_of_active_and_complete_projects": totals,
        "unidentified": totals - sourced,
    }


@app.get("/changes")
def list_changes(limit: int = Query(20, ge=1, le=200)):
    """The 'what changed' feed, newest first. Written by update_costs.py."""
    sql = """
        SELECT c.changed_on, c.project_id, p.name AS project_name, c.field,
               c.old_value, c.new_value, s.title AS source_title, s.url AS source_url
        FROM changes c
        JOIN projects p ON p.id = c.project_id
        JOIN sources s ON s.id = c.source_id
        ORDER BY c.changed_on DESC, c.rowid DESC
        LIMIT ?
    """
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(sql, (limit,))]


# Which agencies count as "infrastructure" for the federal panel. Defense is kept
# separate because Navy shipbuilding alone is tens of billions and would bury
# every road and flood project.
FEDERAL_GROUP_SQL = """
    CASE
      -- Maritime Administration CONTRACTS are mostly ship drydock repairs, not
      -- infrastructure. Its GRANTS (e.g. port terminal upgrades) are.
      WHEN sub_agency = 'Maritime Administration' AND category = 'contracts' THEN 'other'
      WHEN agency IN ('Department of Transportation', 'Environmental Protection Agency')
        OR sub_agency = 'Federal Emergency Management Agency' THEN 'infrastructure'
      WHEN agency = 'Department of Defense' THEN 'defense'
      ELSE 'other'
    END
"""


def latest_fiscal_year(conn):
    return conn.execute("SELECT MAX(fiscal_year) FROM federal_awards").fetchone()[0]


@app.get("/federal/summary")
def federal_summary(fy: int | None = None):
    """Federal award dollars per city, split infrastructure / defense / other."""
    with get_conn() as conn:
        fy = fy or latest_fiscal_year(conn)
        if fy is None:
            return {"fiscal_year": None, "cities": []}
        rows = conn.execute(
            f"""
            SELECT city,
                   SUM(CASE WHEN {FEDERAL_GROUP_SQL} = 'infrastructure' THEN amount ELSE 0 END) AS infrastructure,
                   SUM(CASE WHEN {FEDERAL_GROUP_SQL} = 'defense' THEN amount ELSE 0 END) AS defense,
                   SUM(CASE WHEN {FEDERAL_GROUP_SQL} = 'other' THEN amount ELSE 0 END) AS other,
                   COUNT(*) AS awards
            FROM federal_awards WHERE fiscal_year = ?
            GROUP BY city ORDER BY infrastructure DESC
            """,
            (fy,),
        ).fetchall()
        retrieved = conn.execute(
            "SELECT MAX(retrieved_on) FROM federal_awards WHERE fiscal_year = ?", (fy,)
        ).fetchone()[0]
    return {"fiscal_year": fy, "retrieved_on": retrieved, "cities": [dict(r) for r in rows]}


@app.get("/federal/awards")
def federal_awards(
    fy: int | None = None,
    city: str | None = None,
    group: str = Query("infrastructure", description="infrastructure | defense | other | all"),
    limit: int = Query(20, ge=1, le=200),
):
    where, params = [], []
    if city:
        where.append("city = ?")
        params.append(city)
    if group != "all":
        where.append(f"{FEDERAL_GROUP_SQL} = ?")
        params.append(group)
    with get_conn() as conn:
        fy = fy or latest_fiscal_year(conn)
        where.append("fiscal_year = ?")
        params.append(fy)
        sql = f"""SELECT * FROM federal_awards WHERE {' AND '.join(where)}
                  ORDER BY amount DESC LIMIT ?"""
        return [dict(r) for r in conn.execute(sql, params + [limit])]


@app.get("/sources")
def list_sources():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM sources ORDER BY id")]


# --- the web page -------------------------------------------------------------
# Mounted LAST so it can't shadow the API routes above.
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(ROOT / "static" / "index.html")
