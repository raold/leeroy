# Owner preference tuning

Which setting of the humanizer looks most like people? Only the owner can say: he is the only ground truth for "looks
like people". He watches pairs of 18 s top-down replays of the same recorded pull under two humanizer settings and picks
the one that looks less human, or says he can't tell. A preferential Gaussian process (optuna-dashboard's
`PreferentialGPSampler`) proposes the next pair.

Offline, no dojo, no server, CPU only. The replays show bots only: the owner's own track never appears in the main clip.

| `PY -m leeroy_dojo.prefs ...` | What it does |
|---|---|
| `sample --tg-db <tg.db>` | draws one pair and one control pair, to look at before he does |
| `session --tg-db <tg.db>` | starts or resumes the session, on 127.0.0.1 |
| `session --tg-db <tg.db> --validate` | adds the best setting against the defaults, after the main run |
| `report --tg-db <tg.db>` | prints the verdict and writes `session/report.json` |

`PY` is the venv's python ([install](#install-once)); run from `dojo/`.

## How to read the verdict

| Verdict | When |
|---|---|
| `keep` | at least 70% self-agreement on the repeats, and the best setting wins at least 8 of the 10 validation pairs (a coin flip does that 5.5% of the time; ties do not count as wins) |
| `kill` | under 70% self-agreement, or over 50% can't-tell |
| `defaults_confirmed` | the best setting is the defaults; its own outcome, with at least 70% self-agreement |
| `open` | the repeats or the validation pairs aren't all answered yet |
| `neither` | he agrees with himself, but the best setting won fewer than 8 |

The cross-validated accuracy of the posterior is a second view. The his-against-bot control is descriptive only: with 5
pairs the smallest two-sided p is 0.0625.

## Runbook (about 15 minutes of his time)

Use a copy of `tg.db` made with the SQLite backup API (never the live file), for example
`F:/azerothcore/dojo-data/prefs/source/tg.db`.

Comparison budget (about 20 s each, 39 in all): controls 5 + main 24 (5 of them earlier pairs coming back) + validation
10 = 39. Fewer controls if the data has fewer clean windows (the console says how many).

1. Look first: `PY -m leeroy_dojo.prefs sample --tg-db <tg.db>` writes `dojo-data/prefs/sample/pair.html`,
   `control.html` and the control's answer key `control_key.json`.
2. Start: `PY -m leeroy_dojo.prefs session --tg-db <tg.db>`. It cuts the main clip once and saves it in the session
   folder, prints how many control pairs the data supports, and prints two links on 127.0.0.1: `controls` and `main`.
   Everything is saved in `dojo-data/prefs/session/`; restarting resumes it.
3. He opens `controls` first (about 2 minutes): the same pull window twice; in one clip a member moves like a person
   (his own recorded path, at normal run speed), in the other like a bot. Nothing marks which. He picks the clip that
   looks less like bots.
4. Then `main` (24 pairs). On each page: click **Worst** on the clip that looks LESS human; the other wins. If he cannot
   tell, click **skip trial** on EITHER card, once: the session records the can't-tell, takes the other card off the
   page and brings the next pair within about a second. Do not click both. Do not use Undo (the session cannot follow
   it): `report` counts comparisons left open.
5. The console prints `[main] ... complete` when the last pair is on screen. Stop with Ctrl+C, then
   `PY -m leeroy_dojo.prefs session --tg-db <tg.db> --validate`: it freezes the posterior's best setting and shows 10
   fresh pairs of it against the defaults (a `validate` link). If the best setting is the defaults, it prints
   "defaults confirmed" and builds no pairs.
6. Stop with Ctrl+C. Read: `PY -m leeroy_dojo.prefs report --tg-db <tg.db>` prints the best setting, self-agreement,
   can't-tell rate, the his-against-bot control, validation and a verdict line; it also writes `session/report.json`.

## While a session runs

- The dashboard shows each pair as "Trial N"; the filename carries no setting. The winner stays on screen as the next
  comparison's incumbent (how optuna-dashboard works). Repeats come back as fresh trials with the same settings, in
  random order (they are not deliberately swapped).
- Stay on the preference page. Do not open the trial table, the plots, the preference history or Analytics during the
  session: repeats and the defaults are the same trial settings under new numbers (the GP needs equal inputs to treat
  them as equal), so those views would show which pairs are repeats.
- The dashboard's trial list shows only an opaque artifact id and unit-scale parameters k0-k5; kind, tag, pairings,
  study state and settings are in `session/labels.json` (do not show it to him).
- The control uses only normal-movement windows (each 1 s step at most 7.5 yd, none above 10, every second present,
  alive) for him and for the bot, from his 1 Hz tracks; his speed aura, map jumps and presence give nothing away.
- CPU only: a pure-Python render (about 0.1 s per variant) and a small GP fit per new pair.

## Install (once)

```bash
# PY: any Python 3.12 interpreter
$PY -m venv F:/azerothcore/dojo-runtime/prefs-venv
export CUDA_VISIBLE_DEVICES="" PIP_CACHE_DIR=F:/azerothcore/dojo-runtime/prefs-pip-cache
F:/azerothcore/dojo-runtime/prefs-venv/Scripts/python.exe -m pip install --extra-index-url https://download.pytorch.org/whl/cpu \
  "optuna==5.1.0" "optuna-dashboard[preferential]==0.21.0"
```

The `--extra-index-url` matters: without it pip installs the CUDA build of torch. The GP is tiny and stays on CPU.

## What is in the code

- `traces.py` recorded tracks (tg_track about 1 Hz, boss, deaths), always opened `mode=ro`.
- `knobs.py` six knobs, each following the native humanizer (in `modules/mod-leeroy/src`, `LeeroyHumanizer.*`,
  `HumanizerJob.*`; file:line citations are in `variant.py`):
  - `space_r` 0-6 yd (3.25 is native: ranged and healers U(2.5, 4.0) yd, melee U(1, 2), tanks none). Native acts only on
    a hazard-exit, follow-off-hazard or mechanic answer spot, never on idle bots. The replay has no hazards, so it
    treats the end spot of an URGENT move as the answer spot (below). A crowded spot is turned 30-90 degrees about the
    start. The spot change is a persistent offset ramped over the move, never faster than 1.5 yd/s extra.
  - `urgent_mu` 0.05-1.0 s and `normal_mu` 0.15-3.0 s: ex-Gaussian delays, every draw clamped to native's 0.15-1.0 s and
    0.15-4.0 s; `offset_sd` 0-0.3 s: per-member offset, separate per class, within 2 sd.
  - `face_rate` 0-0.5 /s and `face_median` 5-90 deg: standing turns, log sd 1.15, 3-150 deg, within 45 deg of the
    target; never a tank in combat or the owner.
- Approximations, all in the replay only:
  - URGENT = a move of at least 4 yd that starts within 3 s after a boss cast. Hazard and mechanic spots are not
    recorded.
  - A normal (follow) delay applies to a non-tank move that starts after at least 2 s standing.
  - Cast state is not recorded, so a ranged or healer turn is undone after 1.5-2.5 s (playerbots turns it back at its
    next cast); a melee turn stays until it moves. The turn itself runs at 360 deg/s (the core decides native's).
  - The raid brain's reaction windows (retarget, interrupt) are not shown by a position replay and are not tunable here.
- `variant.py` applies a setting to the recorded bot paths with common random numbers. `render.py` makes a looping SMIL
  SVG (class colours, square = tank, tick = facing, ring = boss melee range, cross = a death, no names; the view is the
  5th-95th percentile box of positions plus the boss). `pairs.py` cuts the clip and builds the control pairs.
- `study.py`, `posterior.py`, `analysis.py`, `cli.py` the session, the readout and the commands.
