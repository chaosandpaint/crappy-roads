"""scrape_hrtac.py — pull project funding out of an HRTAC monthly report PDF.

Usage:
    python3 scrape_hrtac.py REPORT.pdf --source-id 2 --out data/scraped/hrtac.csv

What it does:
    1. Opens the PDF with pdfplumber and looks at every table on every page.
    2. Finds the table whose header row has the columns we need (by KEYWORD,
       not by position — so a new column in next month's report doesn't break it).
    3. Converts "$432.0" (millions) into 432000000 whole dollars, exactly.
    4. Matches each HRTAC project name to our project id using data/hrtac_names.csv.
    5. Writes one CSV row per project.

!! The column keywords below were written against a FAKE sample PDF
!! (tests/fixtures/hrtac_sample.pdf). Open the real report, check its header
!! words, and adjust COLUMN_KEYWORDS if they differ. That's the Phase 4
!! "write down which fields you need and where they sit" step.
"""

import argparse
import csv
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).parent
NAME_MAP = ROOT / "data" / "hrtac_names.csv"

# Our field  ->  words that identify its column header (lowercase, any one matches).
COLUMN_KEYWORDS = {
    "hrtac_name": ["project"],
    "upc": ["upc"],
    "hrtac_amount": ["hrtac"],
    "state_federal_amount": ["state/federal", "state", "federal"],
    "total_cost": ["total"],
    "completion": ["completion", "complete"],
}
UNITS = Decimal(1_000_000)  # the report prints amounts in $ millions

OUT_FIELDS = ["project_id", "hrtac_name", "upc", "hrtac_amount",
              "state_federal_amount", "total_cost", "completion"]


def parse_money(text, units=UNITS):
    """'$1,432.5' -> 1432500000.  '-' or '' -> None.  '(2.0)' -> -2000000.

    Decimal, not float: Decimal('8.2') * 1_000_000 is exactly 8200000.
    float('8.2') * 1_000_000 is 8199999.999999999, which int() cuts to 8199999.
    """
    if text is None:
        return None
    t = text.strip().replace("$", "").replace(",", "")
    if t in ("", "-", "—", "–", "N/A", "TBD"):
        return None
    negative = t.startswith("(") and t.endswith(")")   # accountants write -2 as (2)
    t = t.strip("()")
    try:
        value = Decimal(t) * units
    except InvalidOperation:
        raise ValueError(f"Can't read a dollar amount from {text!r}")
    if value != value.to_integral_value():
        raise ValueError(f"{text!r} isn't a whole number of dollars")
    return -int(value) if negative else int(value)


def parse_date(text):
    """Normalize the report's dates to the database's format (ISO 8601).

    '10/31/2024' -> '2024-10-31'   '06/2030' -> '2030-06'   '2021' -> '2021'
    Same format everywhere means a plain string comparison spots real changes.
    ISO dates also sort correctly as text: '2024-10' < '2030-06'.
    """
    if not text or not text.strip():
        return None
    t = text.strip()
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t):
        return f"{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}"
    if m := re.fullmatch(r"(\d{1,2})/(\d{4})", t):
        return f"{m[2]}-{int(m[1]):02d}"
    if re.fullmatch(r"\d{4}", t):
        return t
    return t  # unknown format: keep it as printed rather than guess


def find_columns(header):
    """Map each of our fields to a column index by matching header keywords.

    Checked in the order of COLUMN_KEYWORDS, and a column can only be claimed
    once. Order matters: 'HRTAC Funding' must be claimed before the looser
    'state'/'federal' words get a chance to match something else.
    """
    cleaned = [(h or "").lower().replace("\n", " ") for h in header]
    columns, taken = {}, set()
    for field, words in COLUMN_KEYWORDS.items():
        for i, h in enumerate(cleaned):
            if i not in taken and any(w in h for w in words):
                columns[field] = i
                taken.add(i)
                break
    return columns


def extract_rows(pdf_path):
    """Yield one dict per project row from every matching table in the PDF."""
    needed = {"hrtac_name", "hrtac_amount", "total_cost"}
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            for table in page.extract_tables():
                if not table:
                    continue
                cols = find_columns(table[0])
                if not needed <= cols.keys():
                    continue          # not the funding table; skip it
                for row in table[1:]:
                    name = (row[cols["hrtac_name"]] or "").replace("\n", " ").strip()
                    if not name or name.lower().startswith("total"):
                        continue      # blank lines and the table's grand-total row
                    get = lambda f: row[cols[f]] if f in cols else None
                    yield {
                        "hrtac_name": name,
                        "upc": (get("upc") or "").strip() or None,
                        "hrtac_amount": parse_money(get("hrtac_amount")),
                        "state_federal_amount": parse_money(get("state_federal_amount")),
                        "total_cost": parse_money(get("total_cost")),
                        "completion": parse_date(get("completion")),
                        "page": page_no,
                    }


def load_name_map(path=NAME_MAP):
    with open(path, newline="", encoding="utf-8") as f:
        return {r["hrtac_name"]: r["project_id"] for r in csv.DictReader(f)}


def scrape(pdf_path, name_map=None):
    """Return (matched_rows, unmatched_names)."""
    name_map = load_name_map() if name_map is None else name_map
    matched, unmatched = [], []
    for row in extract_rows(pdf_path):
        pid = name_map.get(row["hrtac_name"])
        if pid is None:
            unmatched.append(row["hrtac_name"])   # new project, or HRTAC renamed it
            continue
        row["project_id"] = pid
        matched.append(row)
    return matched, unmatched


def to_funding_rows(rows, source_id):
    """Turn scraped rows into rows shaped like data/funding.csv."""
    out = []
    for r in rows:
        if r["hrtac_amount"]:
            out.append({"project_id": r["project_id"], "stream": "hrtf", "kind": "unsplit",
                        "amount": r["hrtac_amount"], "source_id": source_id})
        if r["state_federal_amount"]:
            out.append({"project_id": r["project_id"], "stream": "state_federal", "kind": "unsplit",
                        "amount": r["state_federal_amount"], "source_id": source_id})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pdf")
    ap.add_argument("--source-id", type=int, required=True,
                    help="id of this report's row in data/sources.csv (add it first)")
    ap.add_argument("--out", default="data/scraped/hrtac.csv")
    args = ap.parse_args(argv)

    rows, unmatched = scrape(args.pdf)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=OUT_FIELDS + ["source_id"], extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({**r, "source_id": args.source_id})
    print(f"Wrote {len(rows)} projects to {out}")
    if unmatched:
        # Loud on purpose: a silent skip is how data quietly goes missing.
        print("\nNot in data/hrtac_names.csv (add them, or they're ignored):", file=sys.stderr)
        for name in unmatched:
            print(f"  - {name}", file=sys.stderr)


if __name__ == "__main__":
    main()
