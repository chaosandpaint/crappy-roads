"""tests/test_scrape.py — Phase 4: does the PDF scraper read numbers correctly?

These run against tests/fixtures/hrtac_sample.pdf, a FAKE PDF (see
make_fixture_pdf.py). They prove the parsing logic. They can't prove the
scraper matches the real HRTAC layout — only running it on the real PDF can.
"""

import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import scrape_hrtac  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "hrtac_sample.pdf"


@pytest.mark.parametrize("text, expected", [
    ("$432.0", 432_000_000),
    ("$1,432.5", 1_432_500_000),
    ("92.7", 92_700_000),
    ("8.2", 8_200_000),           # the float trap: int(float) gives 8199999
    ("(2.0)", -2_000_000),        # accountants' negative
    ("-", None),
    ("", None),
    (None, None),
])
def test_parse_money(text, expected):
    assert scrape_hrtac.parse_money(text) == expected


def test_parse_money_rejects_garbage():
    with pytest.raises(ValueError):
        scrape_hrtac.parse_money("see note 4")


def test_why_decimal_not_float():
    """The reason parse_money uses Decimal, shown as a test."""
    assert int(float("8.2") * 1_000_000) == 8_199_999        # wrong by $1
    assert scrape_hrtac.parse_money("8.2") == 8_200_000       # right


@pytest.mark.parametrize("text, expected", [
    ("10/31/2024", "2024-10-31"), ("6/2030", "2030-06"), ("2021", "2021"), ("", None),
])
def test_parse_date(text, expected):
    assert scrape_hrtac.parse_date(text) == expected


def test_finds_columns_by_keyword_not_position():
    """A reordered header with an extra column still maps correctly."""
    header = ["Notes", "Total ($M)", "Project", "HRTAC Funding ($M)", "UPC"]
    cols = scrape_hrtac.find_columns(header)
    assert cols == {"hrtac_name": 2, "upc": 4, "hrtac_amount": 3, "total_cost": 1}


def test_scraper_recreates_hand_typed_rows():
    """Phase 4 'done when': the script recreates your hand-typed road rows."""
    rows, unmatched = scrape_hrtac.scrape(FIXTURE)
    assert unmatched == []
    scraped = {(r["project_id"], r["stream"], r["amount"])
               for r in scrape_hrtac.to_funding_rows(rows, source_id=2)}

    with open(ROOT / "data" / "funding.csv", newline="", encoding="utf-8") as f:
        typed = {(r["project_id"], r["stream"], int(r["amount"]))
                 for r in csv.DictReader(f) if r["source_id"] == "2"}
    assert scraped == typed


def test_each_scraped_project_adds_up():
    """HRTAC + state/federal should equal the printed total (within rounding)."""
    rows, _ = scrape_hrtac.scrape(FIXTURE)
    for r in rows:
        parts = (r["hrtac_amount"] or 0) + (r["state_federal_amount"] or 0)
        assert abs(parts - r["total_cost"]) <= 200_000, r["hrtac_name"]


def test_unknown_project_is_reported_not_dropped():
    rows, unmatched = scrape_hrtac.scrape(FIXTURE, name_map={})
    assert rows == [] and len(unmatched) == 5
