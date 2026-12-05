# Hampton Roads Infrastructure Money Tracker

Every major Hampton Roads infrastructure project on one map, with its cost, its status, and exactly which pots of money pay for it. Every number links to the public document it came from.

**Status:** all seven phases of the build plan are built and tested (45 tests). One step needs you: point the scraper at the real HRTAC PDF (see "Not verified yet" below). Deploy guide: [`docs/DEPLOY.md`](docs/DEPLOY.md).

## Run it

```bash
pip install -r requirements-dev.txt
python3 load_seed.py
uvicorn app.main:app --reload
```

Then open http://localhost:8000 (the map) and http://localhost:8000/docs (free interactive API docs).

Run the tests:

```bash
python3 -m pytest -v
```

## How it fits together

```
data/*.csv  ──load_seed.py──▶  hrinfra.db  ──app/main.py──▶  JSON API  ──fetch()──▶  static/index.html
(you edit)                     (rebuilt,                      /projects               map + funding bars
                                never edited)                 /summary/by-stream
```

| File | What it does | Phase |
| --- | --- | --- |
| `schema.sql` | Six tables: sources, projects, funding, cost_history, changes, federal_awards | 1, 6 |
| `data/*.csv` | Hand-entered v1 dataset from the build plan's seed list | 1 |
| `load_seed.py` | Builds `hrinfra.db` from the schema and CSVs (stdlib only) | 1 |
| `app/main.py` | Read-only FastAPI API + serves the page | 2 |
| `static/index.html` | Leaflet map, filters, funding bars, source links (one file, no build step) | 3 |
| `static/vendor/leaflet/` | Leaflet 1.9.4 saved locally, so no CDN is needed | 3 |
| `scrape_hrtac.py` | Reads the HRTAC report PDF's funding table with pdfplumber | 4 |
| `data/hrtac_names.csv` | Maps HRTAC's project names to our project ids | 4 |
| `Dockerfile`, `compose.yaml`, `deploy/Caddyfile` | App + Caddy, reachable only on your Tailscale IP | 5 |
| `update_costs.py` | Compares a scrape to our data; records cost and date changes | 6 |
| `fetch_federal.py` | Federal grants and contracts per city from USAspending.gov | 6 |
| `monthly.py` | The whole monthly refresh in one command | 6 |
| `deploy/systemd/` | Timer that runs `monthly.py` on the 1st of each month | 6 |
| `tests/` | 45 tests: data-honesty rules, scraper, change tracking, federal pull, monthly job | 1–6 |
| `docs/LESSONS.md`, `docs/DEPLOY.md` | How every part works and why; how to deploy it | — |
| `exercises/` | Hands-on practice | — |

API: `/projects`, `/projects/{id}`, `/summary/by-stream`, `/changes`, `/federal/summary`, `/federal/awards`, `/sources` — try them at `/docs`.

## Data notes (read before trusting a number)

- **16 projects:** 11 active/complete, 5 planned (2050 long-range plan, in future-year dollars).
- **Map pins are approximate** — placed by hand near each project, not surveyed coordinates.
- **`retrieved_on` is 2026-12-05 for every source**: the date the numbers were copied from the build plan. Open each link, confirm the number, and update the date (exercise 1).
- **Gaps are shown, not filled.** Norfolk floodwall and the Port program show their whole cost as unidentified because the sources give percentages or component costs, not dollar amounts by funder.
- **`unsplit`** means the source names the fund (e.g., HRTF) but not whether it was cash or borrowed.
- SWIFT's $1.3B WIFIA figure is a loan *ceiling* ("up to").

## Not verified yet

- **The scraper has only read a fake PDF.** This sandbox couldn't download the real HRTAC report. `tests/fixtures/hrtac_sample.pdf` is a stand-in built from our own numbers. Before trusting the monthly job, run `python3 monthly.py --dry-run` against the real report and adjust `COLUMN_KEYWORDS` in `scrape_hrtac.py` if its headers differ.
- **The federal pull was run live** (FY2026: 1,123 awards). Only the largest 100 contracts + 100 grants per city are kept, and "amount" is each award's total to date, not that year's spending.

## Schema changes from the build plan

Three columns were added to `projects`, each marked `ADDED` in `schema.sql`: `source_id` (so the total cost has a source too), `notes` (non-dollar facts like cost-share percentages), and `cost_basis` (`current` vs. `yoe` future-year dollars). Two values were added: stream `state_federal` (HRTAC reports combine them) and kind `unsplit`. Two tables were added in Phase 6: `changes` (the "what changed" feed) and `federal_awards` (kept separate from project funding so nothing is counted twice).
