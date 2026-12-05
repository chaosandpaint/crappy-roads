"""monthly.py — the whole monthly refresh, in one command.

    python3 monthly.py              # process any new reports in data/report_queue.csv
    python3 monthly.py --dry-run    # show what would change, write nothing

Steps for each report in the queue that we haven't processed yet:
    1. download the PDF            (urllib, standard library)
    2. add it to data/sources.csv  (so every new number has a source row)
    3. scrape it                   (scrape_hrtac.py)
    4. compare + record changes    (update_costs.py)
    5. rebuild the database        (load_seed.py)

Why a queue file instead of finding the PDF automatically?
    HRTAC's report links have unpredictable IDs (.../View/14996/-July-2025).
    When a new report is posted, add one line to data/report_queue.csv:
        as_of,url
        2026-12,https://www.hrpdcva.gov/DocumentCenter/View/NNNNN/...
    The systemd timer runs this on the 1st; if the queue has nothing new, it
    logs "Nothing new" and exits. (Automatic discovery is a good next project.)
"""

import argparse
import csv
import logging
import sys
import urllib.request
from datetime import date
from pathlib import Path

import load_seed
import scrape_hrtac
import update_costs

ROOT = Path(__file__).parent
DATA = ROOT / "data"
DOWNLOADS = ROOT / "var" / "reports"

log = logging.getLogger("monthly")


def known_urls():
    _, sources = update_costs.read_csv(DATA / "sources.csv")
    return {s["url"] for s in sources}, max(int(s["id"]) for s in sources)


def download(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "hr-infra-tracker (personal project)"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as f:
        f.write(resp.read())
    if not dest.read_bytes().startswith(b"%PDF"):
        raise ValueError(f"{url} did not return a PDF (got a web page or an error?)")
    return dest


def process(as_of, url, dry_run=False):
    urls, last_id = known_urls()
    if url in urls:
        return 0
    source_id = last_id + 1
    pdf = download(url, DOWNLOADS / f"hrtac-{as_of}.pdf")
    log.info("downloaded %s", pdf.name)

    rows, unmatched = scrape_hrtac.scrape(pdf)
    for name in unmatched:
        log.warning("not in data/hrtac_names.csv, skipped: %s", name)
    if not rows:
        # Zero matches usually means the PDF layout changed. Stop loudly.
        raise RuntimeError(f"Scraped 0 known projects from {pdf.name}: check COLUMN_KEYWORDS")

    scraped = [{k: ("" if v is None else str(v)) for k, v in r.items()} | {"source_id": str(source_id)}
               for r in rows]
    _, projects = update_costs.read_csv(DATA / "projects.csv")
    changes = update_costs.find_changes(scraped, projects, as_of)
    for c in changes:
        log.info("%s: %s %s -> %s", c["project_id"], c["field"], c["old_value"], c["new_value"])

    if dry_run:
        log.info("dry run: %d change(s), nothing written", len(changes))
        return len(changes)

    # Source row first: changes point at it, and the foreign key requires it to exist.
    update_costs.append_csv(DATA / "sources.csv", ["id", "title", "url", "publisher", "retrieved_on"], [{
        "id": source_id, "title": f"HRTAC Monthly Executive Report, {as_of}", "url": url,
        "publisher": "HRTAC", "retrieved_on": date.today().isoformat(),
    }])
    if changes:
        update_costs.apply_changes(changes, data_dir=DATA)
    log.info("%s: %d change(s) recorded (source %d)", as_of, len(changes), source_id)
    return len(changes)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    queue = DATA / "report_queue.csv"
    if not queue.exists():
        log.info("No data/report_queue.csv. Nothing to do.")
        return
    with open(queue, newline="", encoding="utf-8") as f:
        items = list(csv.DictReader(f))

    urls, _ = known_urls()
    new = [i for i in items if i["url"] not in urls]
    if not new:
        log.info("Nothing new in the queue.")
        return

    failed = False
    for item in sorted(new, key=lambda i: i["as_of"]):   # oldest first, so history is in order
        try:
            process(item["as_of"], item["url"], args.dry_run)
        except Exception:
            log.exception("failed on %s", item["as_of"])   # keep going; report at the end
            failed = True

    if not args.dry_run:
        load_seed.build()
        log.info("database rebuilt")
    sys.exit(1 if failed else 0)   # non-zero exit makes systemd mark the run as failed


if __name__ == "__main__":
    main()
