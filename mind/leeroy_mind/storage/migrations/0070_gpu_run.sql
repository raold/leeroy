-- One row per GPU run attempt (gputrain/README.md). Numbers, digests and codes only.
CREATE TABLE gpu_run (
  run TEXT NOT NULL, attempt INTEGER NOT NULL CHECK (attempt >= 1),
  track TEXT NOT NULL, digest TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('done','login_abort','foreign_abort','owner_abort','stopped_by_owner','failed','interrupted')),
  code TEXT NOT NULL DEFAULT '',
  started REAL NOT NULL, ended REAL NOT NULL, quiet_s REAL NOT NULL, vram_peak_mb INTEGER,
  receipt TEXT NOT NULL,
  PRIMARY KEY (run, attempt));
