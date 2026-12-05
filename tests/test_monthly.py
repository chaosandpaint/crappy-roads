"""tests/test_monthly.py — the monthly job, end to end, offline.

A file:// URL pointing at the fake PDF stands in for the real download,
so this runs without the internet.
"""

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import load_seed  # noqa: E402
import monthly  # noqa: E402
import update_costs  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "hrtac_sample.pdf"


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "data", tmp_path / "data")
    shutil.copy(ROOT / "schema.sql", tmp_path / "schema.sql")
    for mod, attrs in [(monthly, {"DATA": tmp_path / "data", "DOWNLOADS": tmp_path / "var"}),
                       (load_seed, {"ROOT": tmp_path, "DATA": tmp_path / "data",
                                    "DB_PATH": tmp_path / "hrinfra.db"})]:
        for name, value in attrs.items():
            monkeypatch.setattr(mod, name, value)
    (tmp_path / "data" / "report_queue.csv").write_text(
        f"as_of,url\n2026-12,{FIXTURE.as_uri()}\n", encoding="utf-8")
    return tmp_path


def run(argv=()):
    with pytest.raises(SystemExit) as exit_info:
        monthly.main(list(argv))
    return exit_info.value.code


def test_new_report_gets_a_source_row_and_db_is_rebuilt(workdir):
    assert run() == 0
    _, sources = update_costs.read_csv(workdir / "data" / "sources.csv")
    assert sources[-1]["url"] == FIXTURE.as_uri()
    assert sources[-1]["title"] == "HRTAC Monthly Executive Report, 2026-12"
    assert (workdir / "hrinfra.db").exists()


def test_second_run_does_nothing(workdir):
    run()
    before = (workdir / "data" / "sources.csv").read_text()
    monthly.main([])                       # nothing new: returns without sys.exit
    assert (workdir / "data" / "sources.csv").read_text() == before


def test_dry_run_writes_nothing(workdir):
    before = (workdir / "data" / "sources.csv").read_text()
    assert run(["--dry-run"]) == 0
    assert (workdir / "data" / "sources.csv").read_text() == before


def test_a_web_page_instead_of_a_pdf_fails_loudly(workdir):
    page = workdir / "not-a-pdf.html"
    page.write_text("<html>Page not found</html>")
    (workdir / "data" / "report_queue.csv").write_text(f"as_of,url\n2026-12,{page.as_uri()}\n")
    assert run() == 1                      # systemd will mark this run failed


def test_fiscal_year_rolls_over_in_october():
    from datetime import date
    assert monthly.current_fiscal_year(date(2026, 9, 30)) == 2026
    assert monthly.current_fiscal_year(date(2026, 10, 1)) == 2027
