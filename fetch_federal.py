"""fetch_federal.py — pull federal grants and contracts for our cities from USAspending.gov.

    python3 fetch_federal.py --fy 2026                # all seven cities
    python3 fetch_federal.py --fy 2026 --city Norfolk # one city

Writes data/federal_awards.csv (replacing that fiscal year's rows), then
`python3 load_seed.py` puts them in the database.

The API is free, public, and needs no key or account:
    https://api.usaspending.gov  (docs: https://api.usaspending.gov/docs/endpoints)

How "where" works: USAspending files each award under its PLACE OF PERFORMANCE,
by state + county FIPS code. Virginia's independent cities count as counties,
each with its own code (Norfolk = 710). So "awards in Norfolk" means "awards
whose work happens in FIPS 51-710", not "awards to Norfolk-based companies".

What "amount" means: the award's TOTAL to date (the API's "Award Amount"), not
just the money spent in that fiscal year. --fy picks awards that had activity
during the year; a 5-year grant that started in 2022 can show up in FY2026.

Note: these are ALL federal awards in each city (Navy contracts, school grants,
...), not only infrastructure. They're context, so they live in their own table
and are never mixed into a project's funding rows.
"""

import argparse
import csv
import json
import sys
import time
import urllib.request
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "data" / "federal_awards.csv"
API = "https://api.usaspending.gov/api/v2/search/spending_by_award/"

# Virginia county FIPS codes for our seven independent cities.
CITY_FIPS = {
    "Chesapeake": "550", "Hampton": "650", "Newport News": "700", "Norfolk": "710",
    "Portsmouth": "740", "Suffolk": "800", "Virginia Beach": "810",
}
# The API won't mix award groups in one request, so we ask once per group.
AWARD_GROUPS = {
    "contracts": ["A", "B", "C", "D"],
    "grants": ["02", "03", "04", "05"],
}
API_FIELDS = ["Award ID", "Recipient Name", "Award Amount", "Awarding Agency",
              "Awarding Sub Agency", "Description", "Start Date", "End Date"]
CSV_FIELDS = ["fiscal_year", "city", "category", "award_id", "recipient", "amount",
              "agency", "sub_agency", "description", "start_date", "end_date", "url", "retrieved_on"]


def fiscal_year_range(fy):
    """Federal fiscal year 2026 runs Oct 1, 2025 to Sep 30, 2026."""
    return {"start_date": f"{fy - 1}-10-01", "end_date": f"{fy}-09-30"}


def build_request(fy, fips, group, page, limit=100):
    return {
        "filters": {
            "award_type_codes": AWARD_GROUPS[group],
            "place_of_performance_locations": [{"country": "USA", "state": "VA", "county": fips}],
            "time_period": [fiscal_year_range(fy)],
        },
        "fields": API_FIELDS,
        "sort": "Award Amount",
        "order": "desc",
        "limit": limit,
        "page": page,
    }


def post_json(url, body):
    """POST a JSON body, return the parsed JSON reply.

    parse_float=Decimal: the API sends amounts like 1234567.89. Reading them as
    Decimal keeps every cent exact until we round once, on purpose.
    """
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "hr-infra-tracker (personal project)"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read(), parse_float=Decimal)


def to_whole_dollars(value):
    """Decimal('1234.50') -> 1235. Rounded once, half up, like a person would."""
    if value is None:
        return 0
    return int(Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def fetch_city(fy, city, max_pages=5, post=post_json, pause=0.5):
    """Yield CSV-ready rows for one city, both award groups, biggest first."""
    today = date.today().isoformat()
    for group in AWARD_GROUPS:
        for page in range(1, max_pages + 1):
            reply = post(API, build_request(fy, CITY_FIPS[city], group, page))
            for r in reply.get("results", []):
                award_key = r.get("generated_internal_id")
                yield {
                    "fiscal_year": fy, "city": city, "category": group,
                    "award_id": r.get("Award ID"),
                    "recipient": r.get("Recipient Name"),
                    "amount": to_whole_dollars(r.get("Award Amount")),
                    "agency": r.get("Awarding Agency"),
                    "sub_agency": r.get("Awarding Sub Agency"),
                    "description": (r.get("Description") or "")[:300],
                    "start_date": r.get("Start Date"), "end_date": r.get("End Date"),
                    "url": f"https://www.usaspending.gov/award/{award_key}" if award_key else "",
                    "retrieved_on": today,
                }
            if not reply.get("page_metadata", {}).get("hasNext"):
                break
            time.sleep(pause)   # be polite to a free public API


def save(rows, fy, cities, out=OUT):
    """Replace the rows for this fiscal year AND these cities; keep everything else.

    (Replacing the whole year would make `--city Norfolk` wipe the other six cities.)
    """
    kept = []
    if out.exists():
        with open(out, newline="", encoding="utf-8") as f:
            kept = [r for r in csv.DictReader(f)
                    if not (r["fiscal_year"] == str(fy) and r["city"] in cities)]
    seen, fresh = set(), []
    for r in rows:
        key = (r["category"], r["award_id"], r["city"])
        if key not in seen:            # the same award can appear on two pages if ranks shift
            seen.add(key)
            fresh.append(r)
    tmp = out.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(kept + fresh)
    tmp.replace(out)
    return len(fresh)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fy", type=int, required=True, help="federal fiscal year, e.g. 2026")
    ap.add_argument("--city", choices=sorted(CITY_FIPS), help="one city (default: all seven)")
    ap.add_argument("--max-pages", type=int, default=5, help="100 awards per page, per city, per group")
    args = ap.parse_args(argv)

    cities = [args.city] if args.city else sorted(CITY_FIPS)
    rows = []
    for city in cities:
        before = len(rows)
        rows.extend(fetch_city(args.fy, city, args.max_pages))
        print(f"{city:15} {len(rows) - before:4} awards")
    n = save(rows, args.fy, cities)
    print(f"Saved {n} FY{args.fy} awards to {OUT.relative_to(ROOT)}. Now run: python3 load_seed.py")


if __name__ == "__main__":
    sys.exit(main())
