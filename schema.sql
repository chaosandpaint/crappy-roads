-- schema.sql  (SQLite — free, one file, no server)
--
-- This is the schema from the build plan, with two small additions,
-- each marked "ADDED":
--   * projects.source_id  -> the project's total_cost needs a source too
--                            ("no source, no number").
--   * projects.notes      -> a place for facts that are NOT dollar amounts,
--                            like "Army Corps 65% / local 35%".
--
-- Turn on foreign-key checks every time you connect (SQLite leaves them off
-- by default!). load_seed.py does this with:  PRAGMA foreign_keys = ON;

CREATE TABLE sources (
  id           INTEGER PRIMARY KEY,
  title        TEXT NOT NULL,
  url          TEXT NOT NULL,
  publisher    TEXT,
  retrieved_on TEXT NOT NULL            -- 'YYYY-MM-DD'
);

CREATE TABLE projects (
  id          TEXT PRIMARY KEY,         -- slug, e.g. 'hrbt-expansion'
  name        TEXT NOT NULL,
  type        TEXT NOT NULL,            -- road | transit | flood | water | port
  city        TEXT,
  status      TEXT NOT NULL,            -- planned | design | construction | complete
  total_cost  INTEGER,                  -- whole dollars, never floats
  cost_basis  TEXT NOT NULL DEFAULT 'current',  -- ADDED: 'current' or 'yoe' (future-year dollars)
  end_date    TEXT,
  lat REAL, lon REAL,                   -- one map pin (approximate location)
  upc         TEXT,                     -- VDOT code when it exists
  parent_id   TEXT REFERENCES projects(id),  -- packages: stops double counting
  source_id   INTEGER REFERENCES sources(id), -- ADDED: where total_cost came from
  notes       TEXT,                     -- ADDED: non-dollar facts
  CHECK (type IN ('road','transit','flood','water','port')),
  CHECK (status IN ('planned','design','construction','complete')),
  CHECK (cost_basis IN ('current','yoe'))
);

CREATE TABLE funding (
  id          INTEGER PRIMARY KEY,
  project_id  TEXT NOT NULL REFERENCES projects(id),
  stream      TEXT NOT NULL,            -- hrtf | tolls | tifia | wifia | federal_grant | army_corps
                                        -- | state | state_federal | city_bond | utility_rates
  kind        TEXT NOT NULL,            -- grant | loan | bond | paygo | rates | unsplit
                                        -- 'unsplit' = source names the fund but not cash vs. debt
  amount      INTEGER NOT NULL,         -- whole dollars
  source_id   INTEGER NOT NULL REFERENCES sources(id),
  CHECK (kind IN ('grant','loan','bond','paygo','rates','unsplit')),
  CHECK (amount > 0)
);

CREATE TABLE cost_history (
  project_id  TEXT NOT NULL REFERENCES projects(id),
  as_of       TEXT NOT NULL,
  cost        INTEGER NOT NULL,
  source_id   INTEGER NOT NULL REFERENCES sources(id)
);

-- ADDED (Phase 6): one row per detected change, written by update_costs.py.
-- old_value/new_value are TEXT because a change can be a cost or a date.
CREATE TABLE changes (
  changed_on  TEXT NOT NULL,            -- the report month the change was seen in
  project_id  TEXT NOT NULL REFERENCES projects(id),
  field       TEXT NOT NULL,            -- total_cost | end_date
  old_value   TEXT,
  new_value   TEXT NOT NULL,
  source_id   INTEGER NOT NULL REFERENCES sources(id)
);

-- ADDED (Phase 6): federal awards from USAspending.gov, written by fetch_federal.py.
-- Context only: these are NOT linked to project funding rows (no double counting).
-- amount = the award's total to date, rounded to whole dollars.
CREATE TABLE federal_awards (
  fiscal_year  INTEGER NOT NULL,
  city         TEXT NOT NULL,
  category     TEXT NOT NULL,           -- contracts | grants
  award_id     TEXT NOT NULL,
  recipient    TEXT,
  amount       INTEGER NOT NULL,
  agency       TEXT,
  sub_agency   TEXT,
  description  TEXT,
  start_date   TEXT,
  end_date     TEXT,
  url          TEXT,
  retrieved_on TEXT NOT NULL
);
