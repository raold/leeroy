# Owner preference tuning (A7)

He is the only ground truth for "looks like people". He watches pairs of 18 s top-down replays of the same recorded pull
under two humanizer settings and picks the one that looks less human or skips both ("can't tell"). A preferential
Gaussian process (optuna-dashboard's `PreferentialGPSampler`) proposes the next pair. Offline, no dojo, no server, CPU only.

## What is here

- `traces.py` recorded tracks (tg_track about 1 Hz, boss, deaths) and his 10 Hz tap, always opened `mode=ro`.
- `knobs.py` the six knobs and their ranges (H1 `space_r` 0-6 yd, H2 `urgent_mu` 0-1.5 s, `normal_mu` 0-2.5 s,
  `offset_sd` 0-0.5 s, H3 `face_rate` 0-0.5 /s, `face_median` 5-90 deg). Defaults are the humanizer's fitted values.
  The raid brain's reaction windows (retarget 300-900 ms, interrupt 300-800 ms) are left out: a position replay cannot show them.
- `variant.py` applies a setting to the recorded bot paths (delays per move, spacing pass, facing nudges), seeded so two
  settings differ only by the knobs. `render.py` makes a looping SMIL SVG (class colours, square = tank, tick = facing,
  ring = boss melee range, cross = a death, no names). `pairs.py` cuts the clip and builds the control pairs.
- `study.py`, `posterior.py`, `analysis.py`, `cli.py` the session, the readout and the commands.

## Install (once)

```bash
PY=C:/Users/dro/AppData/Roaming/uv/python/cpython-3.12.12-windows-x86_64-none/python.exe
$PY -m venv F:/azerothcore/dojo-runtime/prefs-venv
export CUDA_VISIBLE_DEVICES="" PIP_CACHE_DIR=F:/azerothcore/dojo-runtime/prefs-pip-cache
F:/azerothcore/dojo-runtime/prefs-venv/Scripts/python.exe -m pip install --extra-index-url https://download.pytorch.org/whl/cpu \
  "optuna==5.1.0" "optuna-dashboard[preferential]==0.21.0"
```

## Runbook (about 15 minutes of his time)

Use copies of the data (SQLite backup API, never the live files): `tg.db` from mind-data and `move.db` with his tap, for
example in `F:/azerothcore/dojo-data/prefs/source/`. Run from `dojo/` of the checkout, with `PY` the venv's python.

1. Look first: `PY -m leeroy_dojo.prefs sample --tg-db <tg.db> --tg-db-controls <tg.db matching move.db> --move-db <move.db>`
   writes `dojo-data/prefs/sample/pair.html` and `control.html` (open them over a local file server or directly).
2. Start: `PY -m leeroy_dojo.prefs session --clip-db <tg.db with many pulls> --tg-db <tg.db that matches move.db> --move-db <move.db>`.
   The main clip is cut once from `--clip-db` (bunched bot raid, 18 s, most movement) and saved in the session folder;
   the controls use his pulls that the tap covers. It prints two links on 127.0.0.1: `controls` and `main`. Nothing
   else listens. Everything is saved in `dojo-data/prefs/session/`.
3. He opens `controls` first (5 pairs, about 2 minutes: his own movement against a bot's; the gold ring is the subject,
   everyone else is grey). Then `main` (30 pairs, 5 of them are earlier pairs coming back swapped).
4. On each page: watch both loops, click **Worst** on the one that looks LESS human (the other wins). If he cannot tell,
   click **skip trial** on both cards. Undo works. The next pair appears by itself within a second or two.
5. The console prints `[main] ... complete` when the last pair is on screen. Then (optional, 2 minutes) stop with Ctrl+C and
   run `session --validate`: it adds 4 fresh pairs of the posterior's best setting against the defaults to a `validate` study.
6. Stop with Ctrl+C (the session resumes from the same folder if restarted). Read: `PY -m leeroy_dojo.prefs report`
   prints the best setting, self-agreement on the repeats, can't-tell rate, the his-against-bot control, the held-out
   accuracy of the posterior and a keep/kill line; it also writes `session/report.json`.

Keep: at least 70% self-agreement on the repeats, and the best setting beats the defaults in at least 75% of the
validation pairs. Kill: under 70% self-agreement, or over 50% can't-tell. The cross-validated held-out accuracy of the
posterior is reported as a second view, not as the criterion.

## Notes

- The dashboard shows each pair as "Trial N"; the filename carries no setting. Winner stays on screen as the next
  comparison's incumbent (that is how optuna-dashboard works), so a long run of wins means a good incumbent.
- Moves are classed urgent when a boss cast came within 3 s before and the move is 4 yd or longer; all other moves are normal.
- The CPU cost is a pure-Python render (about 0.1 s per variant) and a small GP fit per new pair. No GPU: set
  `CUDA_VISIBLE_DEVICES=""` (the session does it by default).
