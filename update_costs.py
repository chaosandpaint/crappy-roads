"""update_costs.py — compare a new scrape to our data and record what changed.

Usage:
    python3 update_costs.py data/scraped/hrtac.csv --as-of 2026-12          # write changes
    python3 update_costs.py data/scraped/hrtac.csv --as-of 2026-12 --dry-run # just show them

For each scraped project it compares two fields with data/projects.csv:
    total_cost  -> if different: update projects.csv, add a cost_history row,
                   and log it in data/changes.csv
    end_date    -> if different: update projects.csv and log it

Why write to the CSVs and not the database?
    The CSVs are the source of truth (Lesson 1). The database is rebuilt from
    them, so a change written only to hrinfra.db would vanish on the next
    `python3 load_seed.py`. Writing CSVs also means `git diff` shows exactly
    what the scraper changed — a free audit trail.

Running it twice with the same scrape changes nothing the second time
(this is called being "idempotent"), because projects.csv already holds
the new values after the first run.
"""

import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
CHANGE_FIELDS = ["changed_on", "project_id", "field", "old_value", "new_value", "source_id"]


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def write_csv(path, fieldnames, rows):
    # Write to a temp file, then rename over the original: if the script crashes
    # halfway, you keep the old file instead of a half-written one.
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def append_csv(path, fieldnames, rows):
    new_file = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if new_file:
            w.writeheader()
        w.writerows(rows)


def find_changes(scraped, projects, as_of):
    """Pure function: no files touched, so it's easy to test.

    Returns a list of change dicts. Blank scraped values are skipped:
    'the report didn't print a date' is not the same as 'the date was removed'.
    """
    by_id = {p["id"]: p for p in projects}
    changes = []
    for s in scraped:
        p = by_id.get(s["project_id"])
        if p is None:
            continue
        for ours, theirs in [("total_cost", "total_cost"), ("end_date", "completion")]:
            new, old = (s.get(theirs) or "").strip(), (p.get(ours) or "").strip()
            if new and new != old:
                changes.append({"changed_on": as_of, "project_id": p["id"], "field": ours,
                                "old_value": old, "new_value": new, "source_id": s["source_id"]})
    return changes


def apply_changes(changes, data_dir=DATA):
    """Write the changes into projects.csv, cost_history.csv and changes.csv."""
    fields, projects = read_csv(data_dir / "projects.csv")
    by_id = {p["id"]: p for p in projects}
    history = []
    for c in changes:
        p = by_id[c["project_id"]]
        p[c["field"]] = c["new_value"]
        if c["field"] == "total_cost":
            p["source_id"] = c["source_id"]          # the cost now comes from the new report
            history.append({"project_id": c["project_id"], "as_of": c["changed_on"],
                            "cost": c["new_value"], "source_id": c["source_id"]})
    write_csv(data_dir / "projects.csv", fields, projects)
    if history:
        append_csv(data_dir / "cost_history.csv", ["project_id", "as_of", "cost", "source_id"], history)
    append_csv(data_dir / "changes.csv", CHANGE_FIELDS, changes)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scraped_csv")
    ap.add_argument("--as-of", required=True, help="the report's month, YYYY-MM")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", args.as_of):
        sys.exit("--as-of must look like 2026-12 or 2026-12-01")

    _, scraped = read_csv(args.scraped_csv)
    _, projects = read_csv(DATA / "projects.csv")
    changes = find_changes(scraped, projects, args.as_of)

    if not changes:
        print("No changes.")
        return
    for c in changes:
        print(f"{c['project_id']}: {c['field']} {c['old_value'] or '(blank)'} -> {c['new_value']}")
    if args.dry_run:
        print(f"\n{len(changes)} change(s) found. Dry run: nothing written.")
        return
    apply_changes(changes)
    print(f"\nWrote {len(changes)} change(s). Now run: python3 load_seed.py")


if __name__ == "__main__":
    main()
