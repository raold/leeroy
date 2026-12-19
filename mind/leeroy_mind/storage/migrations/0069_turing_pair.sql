-- The forced-choice Turing judge (turing/pairs.py, turing/README.md "B. The forced-choice judge"):
-- one row per judged pair, a night's unit p1..pN (kind test, negative or positive) or the one-time
-- baseline's b1..bN (kind baseline). his_ref and other_ref are the two marked lines; other is the
-- designated line the score is about. first and second are the side the judge picked as typed by a
-- person with his excerpt shown first, then second ('invalid': no usable answer; both NULL when a
-- line was gone before the judge saw it). score: 1 the designated line picked in both orders, 0 his,
-- 0.5 the orders disagree, NULL when either is invalid. References only, never text; only the night
-- writes it.
CREATE TABLE turing_pair (
  night TEXT NOT NULL, unit TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('test','negative','positive','baseline')),
  conv TEXT NOT NULL, his_ref TEXT NOT NULL,
  other_ref TEXT NOT NULL,             -- 'c:<id>' / 'd:<id>', or 'b:<bakeoff_turn id>' for a raw draft
  first TEXT CHECK (first IN ('his','other','invalid')),
  second TEXT CHECK (second IN ('his','other','invalid')),
  score REAL, ts REAL NOT NULL,
  PRIMARY KEY (night, unit));
