# The micro-sim

Lady Deathwhisper's Death and Decay without a world: a simulation in which the bots' answer is tuned before anything is
built natively. It needs no server.

| `python -m leeroy_dojo.microsim ...` | What it does |
|---|---|
| `extract` | reads the recorded pulls and the combat log, read-only |
| `calibrate`, then `gate` | fits the current rule to them, and says whether the simulation is true enough to use |
| `style` | models the owner's own movement |
| `sweep` | searches the rule's constants |
| `train` | trains a small policy |
| `compare` | every rule on the same layouts, targets and clocks |

**How to read a result.** Nothing counts before `gate` passes: every check within 2x. `INCONCLUSIVE (data)` and
`BLOCKED (data)` (the Halion arena) say what data is missing.

## What it simulates

`leeroy_dojo.microsim` is an offline simulator of one raid mechanic, Lady Deathwhisper's Death and Decay, used to
optimise the bots' answer to it before anything is built natively. It needs no server: numpy (the `microsim`
extra) for the simulator, its fidelity gate and the sweep, and Torch for the trainer only. Nothing else in the
package imports it, and its package, CLI and `extract` need neither (`test_package.py` enforces both).

- **Arena** (`arena.py`). Facts from the core script and Spell.dbc: cast on a random member of the threat list,
  first at 10 s and then every 22-30 s; 8 yd radius plus the target's 1.5 yd reach (9.5 yd); 10 s; a tick on
  landing (`SPELL_ATTR5_EXTRA_INITIAL_PERIOD`) and every second after, 11 in all; who holds the aura is re-read
  every 500 ms of map time, rounded up to a map update. Clocks are drawn at reset, so a step is deterministic and
  resolved exactly between its start and end.
- **Current rule** (`rules.py`). The bots' answer as mod-leeroy's mechanic responder gives it: perceive on the next
  AI update (`ReactDelay` 100 ms plus up to 200 ms, a floor every rule shares), a further delay and a caster's
  cast lock, a straight walk to 11.1 yd from the centre, and the mechanic guard holding them out (with a leak).
  `evaluate(rule)` is the shared evaluator and the hook for a program-search loop: any callable from a view to
  velocities.
- **Fidelity gate** (`fidelity.py`). The rule is calibrated on his combat log (its Death and Decay at the
  millisecond) and his stored `tg_` Deathwhisper pulls; every check is labelled as a calibration target or held
  out (offline raids, per-role time inside, stays, random targets, first tick to exit), and the gate passes only
  when all are within 2x. Pulls whose recorded boss cast list is full (the recorder keeps 64) are left out: their
  later casts are missing while the members' totals cover the whole pull.
- **Optimisers.** `sweep.py`: CMA-ES over the rule's constants (X2). `ppo.py`: one small shared policy, PPO in the
  batched Torch environment (`torch_env.py`; a test holds its float64 step to the numpy reference exactly, and its
  float32 step in aggregate), rewarded for fewer ticks and less DPS lost, with a KL pull toward a behaviour-cloned
  model of his movement (`style.py`, from his tap read on a bot's clock). `compare.py` runs everything on the same
  layouts, targets and clocks, with a discriminator's AUC between his steps and each one's.

## Run it

Data and outputs live outside the repository, in the directory given by `--data` (or `$LEEROY_MICROSIM_DATA`);
here that is `F:/azerothcore/dojo-data/microsim/`. `extract` reads the live databases read-only (a `mode=ro` URI,
and SQLite's backup API for the tap).

```bash
uv venv --python 3.12 F:/azerothcore/dojo-runtime/microsim-venv
py=F:/azerothcore/dojo-runtime/microsim-venv/Scripts/python.exe
uv pip install --python $py -e "dojo[test,microsim]"
uv pip install --python $py torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
export LEEROY_MICROSIM_DATA=F:/azerothcore/dojo-data/microsim
$py -m leeroy_dojo.microsim extract --mind-db F:/azerothcore/mind-data/mind.db \
    --log <combat log> --move-db F:/azerothcore/mind-data/telemetry/move.db
$py -m leeroy_dojo.microsim calibrate && $py -m leeroy_dojo.microsim gate
$py -m leeroy_dojo.microsim style && $py -m leeroy_dojo.microsim sweep
$py -m leeroy_dojo.microsim train --lam 0.1 --seed 0 --iterations 200 --envs 256
$py -m leeroy_dojo.microsim compare
```

Every command runs at below-normal priority with at most `--threads` (4) math threads. `train` writes
`runs/<lam>-<seed>/` (`pid`, `log.jsonl`, `ckpt.pt`, `policy.npz`, `summary.json`), resumes from its checkpoint,
and stops cleanly at the next iteration when `<data>/STOP` or the run's own `STOP` file appears.

## The Halion arena

`--arena halion` is a second arena (`halion_arena.py`, `halion_rules.py`, `halion_gate.py`). Fiery Combustion in the
physical realm, 10/25 and heroic: the 30 s debuff adds a mark every 2 s; when it ends (here: the RS strategy's own
removal at one of its two fixed spots, expiry or death) a blast hits the carrier's allies within 12 yd and a fire of 6 x
(1 + 0.1 x stacks) yd burns for 60 s, ticking every second (heroic adds a stacking 16 s debuff); Meteor Strike and Flame
Breath are obstacles. The current rule is playerbots' RS answer (Nitro Boosts to the spot, the scripted removal there,
no dispel) plus stock `avoid aoe`, which reads the fire at its unscaled 6 yd plus both reaches. Its gate first scouts
the stored pulls (a full boss cast list, the owner's own carries, a raid down through the casts each rule a pull out)
and then needs a combat log: `extract --arena halion --mind-db ... --log <log>` reads every carry and links it to the
fire it summoned, and `gate` replays each one on the real layout, calibrated on carry time with the rest held out.
Through each replay every member's realm follows its logged (or inferred) twilight spans, the RS spot in use follows the
logged meteors' ping-pong (a marker placed mid-carry turns the carrier), and nothing after the end of the log window the
measured counts come from is simulated; a carry whose fire outlives that window is kept, and the listing counts it as
truncated. A count check is judged within 2x once it reaches 10, by an exact Poisson test below that; PASSED needs two
informative held-out checks that do not follow from carry time, else the gate is INCONCLUSIVE (data) and says about how
many more bot carries it needs. Without a log it reports BLOCKED (data) and what would close it. No optimiser runs for
this arena until its gate passes; `compare` evaluates the current rule only, each recorded pull under its own difficulty
(a pull whose difficulty cannot be read is listed and left out). Its data lives in its own directory (here
`F:/azerothcore/dojo-data/microsim-halion/`).

```bash
$py -m leeroy_dojo.microsim --data $DH --arena halion extract --mind-db F:/azerothcore/mind-data/mind.db --log <log>
$py -m leeroy_dojo.microsim --data $DH --arena halion gate
```

## The GPU

`train` runs on the CPU unless given `--device cuda`; it never picks the GPU on its own. The GPU is used
only on the owner's explicit go: his go for this trainer is recorded in the PM log on 2026-12-12 ("go ahead and use
the GPU for the RL training", a 2 GB cap, beside the live Ollama model). With `--device cuda` install the CUDA wheel
instead (`--index-url https://download.pytorch.org/whl/cu126`) and keep `--vram-gb 2`: it caps Torch's caching
allocator (`set_per_process_memory_fraction`), and the CUDA context (about 0.3-0.5 GB) comes on top of it. The run
logs its VRAM peak in `summary.json`. Never touch Ollama to make room.
