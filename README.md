# Hampton Roads Infrastructure Money Tracker

Every major Hampton Roads infrastructure project on one map, with its cost, its status, and exactly which pots of money pay for it. Every number links to the public document it came from.

**Status:** MVP (Phases 0–3 of the build plan) works. Phases 4–6 are yours to build: see [`exercises/PRACTICE.md`](exercises/PRACTICE.md).

## Run it

```bash
pip install -r requirements.txt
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
| `schema.sql` | The four tables: sources, projects, funding, cost_history | 1 |
| `data/*.csv` | Hand-entered v1 dataset from the build plan's seed list | 1 |
| `load_seed.py` | Builds `hrinfra.db` from the schema and CSVs (stdlib only) | 1 |
| `app/main.py` | Read-only FastAPI API + serves the page | 2 |
| `static/index.html` | Leaflet map, filters, funding bars, source links (one file, no build step) | 3 |
| `static/vendor/leaflet/` | Leaflet 1.9.4 saved locally, so no CDN is needed | 3 |
| `tests/test_data.py` | The data-honesty rules as automated tests | 1–4 |
| `docs/LESSONS.md` | Walk-through of every file and why it's built that way | — |
| `exercises/` | Hands-on practice and what to build next | — |

## Data notes (read before trusting a number)

- **16 projects:** 11 active/complete, 5 planned (2050 long-range plan, in future-year dollars).
- **Map pins are approximate** — placed by hand near each project, not surveyed coordinates.
- **`retrieved_on` is 2026-12-05 for every source**: the date the numbers were copied from the build plan. Open each link, confirm the number, and update the date (exercise 1).
- **Gaps are shown, not filled.** Norfolk floodwall and the Port program show their whole cost as unidentified because the sources give percentages or component costs, not dollar amounts by funder.
- **`unsplit`** means the source names the fund (e.g., HRTF) but not whether it was cash or borrowed.
- SWIFT's $1.3B WIFIA figure is a loan *ceiling* ("up to").

## Schema changes from the build plan

Three columns were added to `projects`, each marked `ADDED` in `schema.sql`: `source_id` (so the total cost has a source too), `notes` (non-dollar facts like cost-share percentages), and `cost_basis` (`current` vs. `yoe` future-year dollars). Two values were added: stream `state_federal` (HRTAC reports combine them) and kind `unsplit`.
