-- The nightly Turing panel (turing/panel.py, turing/README.md "The panel"): model-free metrics,
-- one row per night, metric and family ('' for a metric with none). value is a rate or a median
-- (NULL when nothing was measured) and n the sample it was measured on (eligible prompts, cards,
-- prompts). Numbers only, never text. Only the night writes it; `turing perception` and
-- `turing panel` compute the same numbers from the source tables without it.
CREATE TABLE turing_panel (
  night TEXT NOT NULL, metric TEXT NOT NULL, family TEXT NOT NULL DEFAULT '',
  value REAL, n INTEGER NOT NULL DEFAULT 0, ts REAL NOT NULL,
  PRIMARY KEY (night, metric, family));
