# Lessons: how this app is built, and why

Read this top to bottom once, with the code open beside it. Each lesson matches one layer of the app, from the bottom (data) up (the page).

---

## Lesson 1 — The data flows one way

```
data/*.csv  →  load_seed.py  →  hrinfra.db  →  app/main.py  →  static/index.html
 you edit       builds           throwaway       answers          draws
```

**Why it works this way:** the CSV files are the only thing you edit by hand. The database is rebuilt from them every time, so a broken database is never a disaster: delete it and run `python3 load_seed.py`. This is also why `hrinfra.db` is in `.gitignore` — you commit the recipe (CSVs + schema), not the cake.

**Try it:** change a cost in `data/projects.csv`, run `python3 load_seed.py`, refresh the page.

---

## Lesson 2 — The schema (`schema.sql`)

Four tables, linked by **foreign keys** (a column that points at another table's primary key):

```
sources ◀── projects.source_id
   ▲  ◀── funding.source_id ──▶ projects
   └──── cost_history.source_id ──▶ projects
projects.parent_id ──▶ projects   (a package and its segments)
```

Key ideas:

- **Primary key** = the one column that names a row uniquely (`projects.id = 'hrbt-expansion'`).
- **Foreign key** = "this value must exist over there." `funding.source_id = 4` must match a row in `sources`. That is how "no source, no number" becomes a rule the database enforces, not a promise.
- **SQLite turns foreign-key checks OFF by default.** `load_seed.py` turns them on with `PRAGMA foreign_keys = ON`. Forget that line and bad links slip in silently.
- **`CHECK` constraints** reject bad values at the door: a status of `"under construction"` (instead of `construction`) fails on load.
- **Money is `INTEGER` dollars.** `0.1 + 0.2` in Python is `0.30000000000000004`. Integers add exactly.

---

## Lesson 3 — The loader (`load_seed.py`)

What it does, in order: delete old DB → run `schema.sql` → for each CSV, read rows, convert types, `INSERT` → `commit`.

**Two real bugs happened while building it. Both are worth understanding:**

1. **`ValueError: invalid literal for int(): 'norfolk-floodwall'`**
   The first version had one global list of "number columns" that included `id`. But `id` is a number in `sources` and text in `projects`. Fix: a rule per table (`INT_COLUMNS["sources"]`).
   *Lesson:* the same column name can mean different things in different tables.

2. **`ValueError: invalid literal for int(): 'Norfolk'`**
   The project name `Norfolk Coastal Storm Risk Management (floodwall, pumps, surge barriers)` has commas. Without quotes around it, CSV split it into three cells and every column after it shifted one place right — so the city landed in `total_cost`. Fix: wrap it in `"double quotes"`, and add a guard that stops with a clear message when a row has too many cells.
   *Lesson:* when an error names a value from the wrong column, suspect a shifted row.

**The `?` placeholders:** `INSERT ... VALUES (?, ?, ?)` lets sqlite3 insert the values itself. Values never become part of the SQL text, so they can't be run as SQL.

---

## Lesson 4 — The API (`app/main.py`)

| Endpoint | SQL idea it teaches |
| --- | --- |
| `GET /projects?city=&type=&status=` | `WHERE` built from pieces, `LEFT JOIN`, `GROUP BY`, `COALESCE` |
| `GET /projects/{id}` | `JOIN` to sources, `UNION` to gather every cited source |
| `GET /summary/by-stream` | `GROUP BY` two columns, filtering out children to avoid double counting |

**`LEFT JOIN` vs `JOIN`:** `/projects` uses `LEFT JOIN funding`. A plain `JOIN` keeps only projects that *have* funding rows, so the Norfolk floodwall (no dollar split published) would vanish from the map. `LEFT JOIN` keeps every project and gives `NULL` where there's no match. `COALESCE(SUM(f.amount), 0)` turns that `NULL` into `0`.

**SQL injection, shown:** the test `test_filter_cannot_be_used_for_sql_injection` sends `city = x' OR '1'='1`. If the code pasted it into the SQL string, the `WHERE` would become always-true and return every project. Because it goes in as a `?` parameter, it's just a weird city name that matches nothing.

**`money_gap()`** is the data-honesty rule in code: cost minus sourced funding. Positive → "unidentified". Negative → "over" (usually rounding in the source, e.g., I-64 Southside: $432.0M + $92.7M = $524.7M vs. $524.6M stated).

**Read-only on purpose:** the database is opened with `?mode=ro`. A bug in the API physically can't change your data.

**Gotcha:** `with sqlite3.connect(...) as conn:` does *not* close the connection — it only commits or rolls back. `get_conn()` is a small context manager that closes it in `finally:`.

---

## Lesson 5 — The page (`static/index.html`)

One HTML file, no build step. Four parts, labeled in the `<script>`:

1. **Helpers** — `money()` formats whole dollars; `esc()` escapes text before it goes into HTML (the page's version of SQL placeholders: it stops a project name containing `<script>` from running).
2. **`fundingBar()`** — draws a plain SVG bar. Each funding row becomes a `<rect>` whose width is its share of the cost; the gap becomes a hatched grey `<rect>`. No chart library needed.
3. **Panels** — `showSummary()` and `showProject()` call the API with `fetch()`, then write HTML.
4. **The map** — Leaflet + free OpenStreetMap tiles. Circle **area** grows with cost (radius uses a square root), so a $6B project doesn't look 36× bigger than a $1B one.

**Design rule used: one color, one meaning.** Money kinds (grant, loan, bond, pay-go) get colors. Status uses a white → black progress scale, so a green pin never gets confused with "grant".

**Why Leaflet is saved in `static/vendor/`:** the first version loaded it from a CDN. When the CDN was unreachable, `L is not defined` broke the *whole* page. Now Leaflet ships with the app (works offline on your tailnet), and the page checks `typeof L !== "undefined"` so the panel still works if the map can't load. That's called **graceful degradation**.

---

## Lesson 6 — Tests (`tests/test_data.py`)

Each data-honesty rule from the build plan is one test. They build a *temporary* database, so they never touch your real one. When you add data, run `python3 -m pytest -v`: a failing test names the rule you broke.

Notice what is **not** tested: "funding equals cost". The honest version is "funding is never **more** than cost (plus rounding)". Less is allowed — that's a real gap, and the app shows it.

---

## Lesson 7 — Reading PDFs (`scrape_hrtac.py`)

pdfplumber finds tables by the ruled lines and text positions on the page, and hands back a list of rows of text. Everything after that is cleaning.

- **Find columns by keyword, not position.** `find_columns()` looks for "UPC", "HRTAC", "Total" in the header. If next month's report adds a column, keywords still find the right ones; positions would silently read the wrong numbers.
- **`Decimal`, not `float`, for money from text.** `int(float("8.2") * 1_000_000)` is `8199999` — a dollar lost. `Decimal("8.2") * 1_000_000` is exactly `8200000`. The test `test_why_decimal_not_float` proves it. (The first example tried was `432.1`, which happens to come out right. Float errors only show up on some values, which is what makes them dangerous.)
- **Normalize dates once, at the door.** `10/31/2024` becomes `2024-10-31`, the same format as the database. Otherwise every month would look like a "change".
- **Unknown names are reported, not dropped.** A project HRTAC renames shows up as a warning, so data never quietly disappears.
- **Test fixtures:** tests use a fake PDF built from our own numbers. Tests must be offline and repeatable. The fake proves the parsing logic; only the real PDF proves the layout.

## Lesson 8 — Containers and a reverse proxy (`Dockerfile`, `compose.yaml`, `deploy/Caddyfile`)

- **Layer caching:** `COPY requirements.txt` + `pip install` come before `COPY . .`. Change one Python file and Docker reuses the slow install layer.
- **Non-root user (uid 1000):** a bug in the app can't act as root, and files it writes into `data/` are owned by you on the host.
- **`:Z` on Fedora:** SELinux blocks containers from reading host folders unless they're relabeled. Without it: "permission denied" on your own files.
- **Only Caddy has a published port, and only on the Tailscale IP.** `"80:80"` would listen on every network the box is on, including home Wi-Fi. The app container has no published port at all.
- **Caddy refuses anything but GET/HEAD**, so the read-only app is read-only at two layers.
- **Atomic database rebuild:** `load_seed.py` builds into `hrinfra.db.building`, then renames it over the old file. The running app sees the old database or the new one, never a half-built one.

Tested here: the image builds (289 MB), runs as `app`, passes its health check, Caddy serves the page with the safety headers, POST gets 405, and the app's own port isn't reachable.

## Lesson 9 — Keeping it fresh (`update_costs.py`, `fetch_federal.py`, `monthly.py`)

- **Scripts write CSVs, not the database.** The database is rebuilt from CSVs, so a change written only to it would vanish. And `git diff data/` shows exactly what the robot changed.
- **Idempotent:** running the same scrape twice changes nothing the second time. Safe to re-run after a failure.
- **Blank isn't a change:** if the report doesn't print a date this month, the old date stays.
- **Dependency injection:** `fetch_city(..., post=post_json)` takes the network function as an argument. Tests pass in a fake, so they run without the internet.
- **Context, not funding:** Navy shipbuilding is $70.8B of the FY2026 federal awards in our cities. Federal awards live in their own table and are shown split into infrastructure / defense / other, so they can't swamp or double-count project funding.
- **Classification needs judgment.** "Department of Transportation" sounded like infrastructure, but its Maritime Administration *contracts* turned out to be ship drydock repairs. Looking at the actual rows caught it; a rule written from agency names alone didn't.
- **Exit codes:** `monthly.py` exits 1 if any step failed, so `systemctl --user status` shows the run as failed instead of quietly succeeding.
