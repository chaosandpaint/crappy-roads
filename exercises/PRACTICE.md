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

## Hands-on (Phases 4–6 are built; these extend them)

**6. Run the scraper on the real report.** Download the HRTAC monthly report and run `python3 scrape_hrtac.py report.pdf --source-id 99 --out /tmp/check.csv`. If it finds 0 projects, compare the real header words to `COLUMN_KEYWORDS` and fix them. This is the one part of the app that has never seen real data.

**7. Find the HRTAC report link automatically.** Right now you paste each month's URL into `data/report_queue.csv`. Read the HRTAC reports page's HTML and write a function that finds the newest report link.

**8. Link federal awards to projects.** The $126.4M FHWA grant for "I-64 ... I-464 interchange" is part of the Express Lanes 2026 package. Design a `project_awards` table that links them. Be careful: is that grant the same money as the $76.0M IIJA grant already in `funding.csv`, or different money? (Answer it from the sources, not by guessing.)

**9. Deploy it** following `docs/DEPLOY.md`, and open it on your phone.

## Explain it back (out loud or in notes, no peeking)

1. Why does HRBT have both "HRTF pay-go" and "HRTF bond" rows? Who pays for each, and when?
2. The Express Lanes package shows $0.4M unidentified. Why not just add a $0.4M "tolls" row to make it balance?
3. Why does `/projects` use `LEFT JOIN` and not `JOIN`? Which project would disappear?
4. The region summary leaves planned projects out. Give two reasons.
5. What would go wrong if `money()` were used on `0.1 + 0.2` style float dollars?
