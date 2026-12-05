"""tests/test_federal.py — the USAspending pull, tested offline.

`fetch_city` takes a `post` function as an argument. In real use that's
post_json (the network). Here we hand it a fake that returns canned replies.
Passing the dependency in like this is called "dependency injection": it's
what makes code that talks to the internet testable without the internet.
"""

import csv
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import fetch_federal as ff  # noqa: E402


def fake_reply(results, has_next=False):
    return {"results": results, "page_metadata": {"hasNext": has_next}}


def award(award_id, amount):
    return {"Award ID": award_id, "Recipient Name": "TEST RECIPIENT", "Award Amount": Decimal(amount),
            "Awarding Agency": "Department of Transportation", "Awarding Sub Agency": "Federal Highway Administration",
            "Description": "FAKE TEST AWARD", "Start Date": None, "End Date": "2030-11-30",
            "generated_internal_id": f"ASST_TEST_{award_id}"}


def test_fiscal_year_starts_in_october():
    assert ff.fiscal_year_range(2026) == {"start_date": "2025-10-01", "end_date": "2026-09-30"}


def test_request_filters_by_city_fips():
    body = ff.build_request(2026, ff.CITY_FIPS["Norfolk"], "grants", page=2)
    loc = body["filters"]["place_of_performance_locations"][0]
    assert loc == {"country": "USA", "state": "VA", "county": "710"}
    assert body["filters"]["award_type_codes"] == ["02", "03", "04", "05"]
    assert body["page"] == 2


@pytest.mark.parametrize("value, expected", [
    ("1234.49", 1234), ("1234.50", 1235), ("45004914.0", 45004914), (None, 0),
])
def test_whole_dollars_round_half_up(value, expected):
    assert ff.to_whole_dollars(None if value is None else Decimal(value)) == expected


def test_fetch_city_follows_pages_and_stops():
    calls = []

    def fake_post(url, body):
        calls.append((body["filters"]["award_type_codes"][0], body["page"]))
        if body["page"] == 1:
            return fake_reply([award("A1", "100.40")], has_next=True)
        return fake_reply([award("A2", "50")], has_next=False)

    rows = list(ff.fetch_city(2026, "Norfolk", max_pages=5, post=fake_post, pause=0))
    # two pages for each of the two award groups, then it stops on hasNext=False
    assert calls == [("A", 1), ("A", 2), ("02", 1), ("02", 2)]
    assert rows[0]["amount"] == 100
    assert rows[0]["url"] == "https://www.usaspending.gov/award/ASST_TEST_A1"


def test_save_replaces_only_the_cities_fetched(tmp_path):
    out = tmp_path / "federal_awards.csv"
    base = {"fiscal_year": 2026, "category": "grants", "recipient": "", "agency": "", "sub_agency": "",
            "description": "", "start_date": "", "end_date": "", "url": "", "retrieved_on": "2026-12-05"}
    ff.save([base | {"city": "Norfolk", "award_id": "N-old", "amount": 1},
             base | {"city": "Hampton", "award_id": "H-1", "amount": 2}], 2026, ["Norfolk", "Hampton"], out)
    # Re-fetch Norfolk only: Hampton must survive.
    ff.save([base | {"city": "Norfolk", "award_id": "N-new", "amount": 3}], 2026, ["Norfolk"], out)
    with open(out, newline="") as f:
        ids = sorted(r["award_id"] for r in csv.DictReader(f))
    assert ids == ["H-1", "N-new"]
