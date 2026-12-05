# Practice: do these yourself

Work in order. Try each one before opening `exercises/solutions/`. Commit after each one that works.

## Warm-ups (Phase 1–2 skills)

**1. Verify your sources (data honesty).**
Open each URL in `data/sources.csv`. For each one, find the number the app uses and confirm it. Update `retrieved_on` to the day you checked. If a number is wrong, fix it in the CSV, then run `python3 load_seed.py` and `python3 -m pytest -q`.

**2. The plan's solo challenge — `GROUP BY`.**
In the `sqlite3` shell (`sqlite3 hrinfra.db`), write the SQL for "total dollars by funding stream across all projects."
Then a harder version: total dollars by **kind** (grant, loan, bond, pay-go), only for projects that are not `planned`.

**3. Add a cost-history row.**
The floodwall was "first pitched at $1.4B," but the plan doesn't give a date. Find the date in a source, add the row to `data/cost_history.csv` with a source, reload, and check the page shows three costs.

**4. Break it on purpose.**
Add a funding row to `hrbt-expansion` for `$500,000,000`. Run the tests. Which test fails, and why? Remove the row.

**5. Write a new endpoint.**
Add `GET /summary/by-city` to `app/main.py`. Hint: start from `/summary/by-stream`. What do you do with `"Norfolk/Chesapeake/Newport News"`? (There's no perfect answer — write down the rule you chose and why.)

## Hands-on build (the plan's Phases 4–6 — these are yours)

**Phase 4 — Pull data out of PDFs.** Download the HRTAC monthly report. By hand, list the fields you need and where they sit on the page. Then write `scrape_hrtac.py` with `pdfplumber` (`pip install pdfplumber`). Done when it recreates the `source_id = 2` rows in `data/funding.csv` and the tests pass.

**Phase 5 — Self-host on your Fedora box.** Write the `Dockerfile` yourself. Starting hints only:
- Base image: `python:3.13-slim`
- Copy `requirements.txt` first and `pip install` before copying the code. (Why? Docker caches layers — think about which files change most.)
- Run `python3 load_seed.py` at build time, then `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
Then a `compose.yaml` and a Caddy site block bound to your Tailscale IP. Done when you open it on your phone over Tailscale.

**Phase 6 — Keep it fresh.** A systemd timer that runs the scraper on the 1st of each month, and a step that writes cost changes into `cost_history`.

## Explain it back (out loud or in notes, no peeking)

1. Why does HRBT have both "HRTF pay-go" and "HRTF bond" rows? Who pays for each, and when?
2. The Express Lanes package shows $0.4M unidentified. Why not just add a $0.4M "tolls" row to make it balance?
3. Why does `/projects` use `LEFT JOIN` and not `JOIN`? Which project would disappear?
4. The region summary leaves planned projects out. Give two reasons.
5. What would go wrong if `money()` were used on `0.1 + 0.2` style float dollars?
