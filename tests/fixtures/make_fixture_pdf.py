"""make_fixture_pdf.py — build a SMALL FAKE PDF for testing scrape_hrtac.py.

THIS IS NOT THE REAL HRTAC REPORT. It is a stand-in with the same kind of
table (name, UPC, HRTAC $, state/federal $, total, completion), using the
numbers already in data/funding.csv. UPC values are made up ("TEST-...").

Why a fake? Tests must run offline, fast, and give the same answer every time.
A real report changes monthly and needs the network. So:
  * tests use this fixture  -> proves the PARSING logic works
  * you run the scraper on the real PDF -> proves it matches the real layout

Regenerate (needs `pip install reportlab`, a dev-only tool):
    python3 tests/fixtures/make_fixture_pdf.py
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

OUT = Path(__file__).parent / "hrtac_sample.pdf"

HEADER = ["Project", "UPC", "HRTAC Funding ($M)", "State/Federal ($M)", "Total ($M)", "Completion"]
ROWS = [
    ["I-64 Southside Widening & High Rise Bridge Phase I", "TEST-0001", "$432.0", "$92.7", "$524.6", "10/31/2024"],
    ["I-264/I-64 Interchange Phase III-A", "TEST-0002", "$524.5", "-", "$524.5", "06/2030"],
    ["I-64 Peninsula Widening, Segments I-III", "TEST-0003", "$294.1", "$221.2", "$515.2", "2021"],
    ["Express Lanes Segment 4C", "TEST-0004", "$405.2", "$2.7", "$407.9", "11/2026"],
    ["I-64/Denbigh Blvd Interchange Phase 2", "TEST-0005", "$188.1", "-", "$188.1", "07/2034"],
]


def main():
    doc = SimpleDocTemplate(str(OUT), pagesize=landscape(letter))
    styles = getSampleStyleSheet()
    table = Table([HEADER] + ROWS)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),   # ruled lines help pdfplumber find cells
        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
    ]))
    doc.build([
        Paragraph("FAKE TEST FIXTURE — not a real HRTAC report", styles["Title"]),
        Paragraph("Project Status and Funding (sample layout)", styles["Heading2"]),
        table,
    ])
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
