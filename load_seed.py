"""load_seed.py — build hrinfra.db from schema.sql and the CSV files in data/.

Uses ONLY Python's standard library (sqlite3 + csv), so there is nothing to install.

Run it:
    python3 load_seed.py            # makes a fresh hrinfra.db next to this file

Why rebuild from scratch every time?
    The CSV files are the "source of truth" you edit by hand. The database is a
    throwaway copy built from them. If the database ever gets messed up, delete it
    and run this again. (This is also why hrinfra.db is in .gitignore.)
"""

import csv
import os
import sqlite3
from pathlib import Path

# Path(__file__).parent = the folder this script lives in, wherever you run it from.
ROOT = Path(__file__).parent
# HRINFRA_DB lets Docker keep the database in a volume (see compose.yaml).
DB_PATH = Path(os.environ.get("HRINFRA_DB", ROOT / "hrinfra.db"))
DATA = ROOT / "data"

# Load order matters because of foreign keys:
# a funding row points at a project and a source, so those must exist first.
TABLES = ["sources", "projects", "funding", "cost_history", "changes", "federal_awards"]
# These files appear only after a script has run; a fresh checkout may not have them.
OPTIONAL = {"changes", "federal_awards"}

# Columns that must be whole numbers (dollars, ids) or decimals (map coordinates).
# Careful: "id" is a NUMBER in sources but TEXT (a slug) in projects, so the rule
# has to be per table, not one global list. (This exact bug happened while building!)
INT_COLUMNS = {
    "sources": {"id"},
    "projects": {"total_cost", "source_id"},
    "funding": {"amount", "source_id"},
    "cost_history": {"cost", "source_id"},
    "changes": {"source_id"},
    "federal_awards": {"fiscal_year", "amount"},
}
FLOAT_COLUMNS = {"lat", "lon"}


def clean(table, column, value):
    """Turn one CSV text value into the right Python type.

    CSV files only hold text. An empty cell should become NULL (None in Python),
    not the empty string "", so SQL checks like `parent_id IS NULL` work.
    """
    if value == "":
        return None
    if column in INT_COLUMNS[table]:
        return int(value)          # int("1019200000") — exact, no float rounding
    if column in FLOAT_COLUMNS:
        return float(value)
    return value


def load_table(conn, table):
    """Insert every row of data/<table>.csv into <table>."""
    path = DATA / f"{table}.csv"
    if table in OPTIONAL and not path.exists():
        return 0
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)          # each row becomes {"column": "value", ...}
        columns = reader.fieldnames
        # Build "INSERT INTO funding (project_id, stream, ...) VALUES (?, ?, ...)".
        # The ? marks are placeholders: sqlite3 fills them in safely, so a weird
        # value can never be run as SQL (that's what blocks SQL injection).
        placeholders = ", ".join("?" for _ in columns)
        sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
        rows = []
        for line_no, row in enumerate(reader, start=2):   # line 1 is the header
            # DictReader puts extra cells under the key None. That almost always
            # means a value with a comma in it wasn't wrapped in "double quotes".
            if None in row or None in row.values():
                raise ValueError(
                    f"{path.name} line {line_no}: wrong number of cells. "
                    'Does a value contain a comma? Wrap it in "double quotes".'
                )
            rows.append([clean(table, c, row[c]) for c in columns])
    conn.executemany(sql, rows)
    return len(rows)


def build(db_path=None):
    """Build a fresh database from the CSVs. Returns row counts.

    Builds into a temporary file, then swaps it in with one rename. Why: the web
    app may be reading the database at this moment. Deleting and rebuilding in
    place would give it a missing or half-built file for a second. A rename is
    atomic — readers see the old file or the new one, never something between.
    """
    db_path = Path(db_path or DB_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_name(db_path.name + ".building")
    if tmp.exists():
        tmp.unlink()                         # leftover from a crashed run

    conn = sqlite3.connect(tmp)
    try:
        conn.execute("PRAGMA foreign_keys = ON")   # SQLite skips FK checks unless asked
        conn.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        counts = {t: load_table(conn, t) for t in TABLES}
        conn.commit()                        # nothing is saved until commit
    except Exception:
        conn.close()
        tmp.unlink()                         # a failed build never replaces a good database
        raise
    conn.close()
    tmp.replace(db_path)                     # the atomic swap
    return counts


if __name__ == "__main__":
    for table, n in build().items():
        print(f"{table:13} {n:3} rows")
    print(f"Built {DB_PATH}")
