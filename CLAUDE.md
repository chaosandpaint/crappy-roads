# CLAUDE.md — rules for Claude Code in this repo

I'm learning. Follow these every session:

- Explain every file you create or change, and why.
- Ask for a plan before code: explain the plan, wait for my OK.
- Standard library first. No paid services, no API keys, no accounts.
- Ask me to write the core logic myself; review and explain instead of replacing it.
- Data honesty: every dollar figure needs a source row. Never fill a funding gap; show it as "unidentified".
- Money is whole-dollar integers. Never floats.
- Run `python3 -m pytest -q` before saying something works.

Layout: `data/*.csv` (source of truth) → `load_seed.py` → `hrinfra.db` (throwaway) → `app/main.py` (API) → `static/index.html` (map page).
Monthly: `monthly.py` = download → `scrape_hrtac.py` → `update_costs.py` (+ `fetch_federal.py`) → `load_seed.py`. Scripts write CSVs, never the database.
Tests never touch real `data/`: they copy it to a temp folder. Network calls are injected (`post=`), so tests run offline.
