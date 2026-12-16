"""#606's Deathwhisper A/B: `offline-acceptance --target icc-deathwhisper` in alternating control/treatment pairs, and
its judge, on the pre-registered lines (x2b-dw-spacing-report.md "Revised dojo gate"; PM log 2026-12-15, the inside=
ruling: keep needs at least 20% fewer Death and Decay hits in both phases).

The arms differ in two mod-leeroy switches only: the control runs `Leeroy.Mechanics.Spacing = 0` and
`Leeroy.Mechanics.StopCasts = 0`, the treatment both 1. run() writes them into the dojo realm's own staged
mod_leeroy.conf while the realm is stopped (each run boots its own world), alternates the order (odd pairs control
first) and restores the conf afterwards. judge() reads receipts that were run another way, in run order, two to a pair.

The phase split. Phase one runs from the run's `mechanic_spacing on` line to its `regroup` line, phase two from there
to `off`; mod-leeroy logs `regroup` on the first pass at which Lady Deathwhisper is at or under 95% health (stock's
regroup line). The dojo's Server.log carries no time stamps, so the readout is split by the same test on its own
data: each Death and Decay cast carries her health at its landing (mod-dojo's hit readout), and a cast at or under
95% is phase two. Its hits are the cast's own ticks on the ten members, wherever they land in time. Two cross-checks
make a disagreement a plumbing line (the run is then invalid and its pair incomplete):
- her health row (`boss_health`, every observation): the regroup line exists exactly when the row falls to 95%, and
  the line's `seconds=` (phase one, from `on`) is within SPLIT_TOLERANCE_S of the row's (her first row in combat to
  her first row at 95%; the rows are a second apart);
- each cast's phase against the row: a phase-one cast after her first row at 95%, or a phase-two cast before her
  last row above it, disagrees.
Deaths are split by the same rows (members' alive-to-dead transitions from her first row in combat to her first row
dead or out of combat); wipes are the run's `native.event.wipes`. Casts, `inside=` and `stopped=` from the
`mechanic_response` lines are reported by line order, as the gate's tables split them.

The lines, pooled over the complete pairs (both runs valid, one of each arm, pairs alternating):
- keep: Death and Decay hits per member per cast at least HIT_CUT_PERCENT lower in the treatment in each phase; no rise
  in deaths (either phase) or wipes; `p2_per_bot_min` at most CHURN_KEEP in every run;
- kill: the treatment's rate above the control's in either phase (a sign disagreement); a rise in deaths or wipes; the
  treatment's median phase-two kill time (`p2_seconds`, runs that killed her) more than KILL_TIME_PERCENT longer than
  the control's; `p2_per_bot_min` above CHURN_KILL in any run;
- hold: `p2_per_bot_min` above CHURN_KEEP up to CHURN_KILL, or `p2_cut` more than half of `p2_moves`; and anything
  that is neither keep nor kill (a cut short of the line, a phase with no cast to compare).
The churn lines skip a run whose phase two lasted under PHASE_TWO_FLOOR_S seconds, with a note. Fewer than MIN_PAIRS
complete pairs is not_exercised, whatever the lines say (they are set aside in a note). Receipts of different builds or
fixture checkpoints are invalid.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import statistics
import time
import uuid

from . import conf, offline, world
from .layout import LayoutError, read_conf
from .ra import RaError

TARGET = "icc-deathwhisper"
LEEROY_CONF = "modules/mod_leeroy.conf"
KEYS = ("Leeroy.Mechanics.Spacing", "Leeroy.Mechanics.StopCasts")
SIDES = {"control": dict.fromkeys(KEYS, "0"), "treatment": dict.fromkeys(KEYS, "1")}
ARMS = {"control": 0, "treatment": 1}
DEATHWHISPER = 36855
DEATH_AND_DECAY = frozenset((71001, 72108, 72109, 72110))
RESPONSE = re.compile(r"\bmechanic_response id=icc\.deathwhisper\.death_and_decay\b")
SPACING = re.compile(r"\bmechanic_spacing (on|regroup|off) ")
KV = re.compile(r"(\w+)=(\S+)")
MEMBERS = 10
REGROUP_PCT = 95
SPLIT_TOLERANCE_S = 5
HIT_CUT_PERCENT = 20
CHURN_KEEP = 10.0
CHURN_KILL = 20.0
KILL_TIME_PERCENT = 15
PHASE_TWO_FLOOR_S = 20
MIN_PAIRS = 4
MAX_PAIRS = 8
PHASES = ("1", "2")
NAMES = {"1": "phase one", "2": "phase two"}


def kv(line):
    return dict(KV.findall(line))


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def order(pair):
    return ("control", "treatment") if pair % 2 else ("treatment", "control")


def spacing_lines(text):
    """The run's spacing lines, and its Death and Decay response lines by the gate's line order: before `on` they are
    nobody's, between `on` and `regroup` phase one, from `regroup` to `off` phase two, after `off` counted apart."""
    out = dict(on=[], regroup=[], off=[], responses={1: [], 2: []}, after_off=0)
    phase = None
    for line in text.splitlines():
        if found := SPACING.search(line):
            kind = found.group(1)
            out[kind].append(kv(line[found.end():]))
            phase = {"on": 1, "regroup": 2, "off": "after"}[kind]
        elif RESPONSE.search(line) and phase is not None:
            if phase == "after":
                out["after_off"] += 1
            else:
                out["responses"][phase].append(kv(line))
    return out


def _her(row, instance):
    for boss in row.get("boss_health") or []:
        if (isinstance(boss, dict) and boss.get("entry") == DEATHWHISPER
                and (instance is None or boss.get("instance") == instance)
                and all(type(boss.get(k)) is int for k in ("health", "max_health")) and boss["max_health"] > 0):
            return boss
    return None


def _low(health, max_health):
    return 100 * health <= REGROUP_PCT * max_health


def health_split(rows, instance=None):
    """Indices into the rows: `on`, her first row alive and in combat; `split`, the first from it at or under 95%;
    `end`, the first after `on` with her dead, out of combat or gone."""
    on = split = end = None
    for i, row in enumerate(rows):
        her = _her(row, instance)
        engaged = her is not None and her.get("alive") is True and her.get("combat") is True
        if on is None:
            if not engaged:
                continue
            on = i
        if not engaged:
            end = i
            break
        if split is None and _low(her["health"], her["max_health"]):
            split = i
    return dict(on=on, split=split, end=end)


def _deaths(rows, split):
    counts = {"1": 0, "2": 0}
    alive = {}
    last = split["end"] if split["end"] is not None else len(rows) - 1
    for i, row in enumerate(rows):
        for body in row.get("bodies") or []:
            slot = body.get("slot") if isinstance(body, dict) else None
            if type(slot) is not int or not 1 <= slot <= MEMBERS:
                continue
            now = body.get("alive") is True
            if alive.get(slot) and not now and split["on"] is not None and split["on"] <= i <= last:
                counts["2" if split["split"] is not None and i >= split["split"] else "1"] += 1
            alive[slot] = now
    return counts


def _clock(row):
    readout = row.get("spell_hits")
    return readout.get("clock_ms") if isinstance(readout, dict) and type(readout.get("clock_ms")) is int else None


def _casts(readout, rows, split, plumbing):
    """Her Death and Decay casts from the readout, each with its phase; the readout's own losses are plumbing."""
    for key, text in (("unattributed_ticks", "{} watched ticks could not be placed on a cast"),
                      ("unjoined_casts", "{} watched casts left an area the readout could not tell apart"),
                      ("landings_dropped", "the readout dropped {} landings")):
        value = readout.get(key)
        if type(value) is not int or value < 0:
            plumbing.append(f"the readout's {key} is not a count")
        elif value:
            plumbing.append(text.format(value))
    after = _clock(rows[split["split"]]) if split["split"] is not None else None
    before = _clock(rows[split["split"] - 1]) if split["split"] else None
    casts = []
    for landing in readout.get("landings") or []:
        if (not isinstance(landing, dict) or landing.get("spell") not in DEATH_AND_DECAY
                or landing.get("caster_entry") != DEATHWHISPER):
            continue
        if any(type(landing.get(k)) is not int or landing[k] < 0 for k in (
                "seq", "at_ms", "caster_health", "caster_max_health", "hits", "landed", "bodies")) \
                or not landing["caster_max_health"]:
            plumbing.append("a Death and Decay landing in the readout is malformed")
            continue
        if landing.get("cast") is not True:
            plumbing.append(f"a Death and Decay landing (cast {landing['seq']}) whose cast was never seen")
            continue
        phase = "2" if _low(landing["caster_health"], landing["caster_max_health"]) else "1"
        late = phase == "1" and after is not None and landing["at_ms"] > after
        early = phase == "2" and (before is None or landing["at_ms"] < before)
        if late or early:
            health = f"{landing['caster_health']}/{landing['caster_max_health']}"
            plumbing.append(f"cast {landing['seq']}: the readout puts it in {NAMES[phase]} (her health {health} at "
                            f"its landing, {landing['at_ms']} ms), her health row in {NAMES['2' if late else '1']}")
        casts.append(dict(landing, phase=phase))
    return casts


def hit_totals(readout):
    """A readout's whole run by watched spell: the ticks and hits on the ten members, and the casts."""
    totals = {}
    for row in readout.get("slots") or []:
        if isinstance(row, dict) and type(row.get("slot")) is int and 1 <= row["slot"] <= MEMBERS:
            total = totals.setdefault(str(row.get("spell")), dict(ticks=0, hits=0, casts=0))
            total["ticks"] += _int(row.get("ticks")) or 0
            total["hits"] += _int(row.get("hits")) or 0
    for row in readout.get("casts") or []:
        if isinstance(row, dict):
            total = totals.setdefault(str(row.get("spell")), dict(ticks=0, hits=0, casts=0))
            total["casts"] += _int(row.get("casts")) or 0
    return totals


def _empty_phase():
    return dict(casts=0, hits=0, landed=0, bodies=0, deaths=0, responses=0, inside=0, stopped=0)


def measure_run(out, *, side=None):
    """One icc-deathwhisper receipt: its arm, its two phases and its churn and kill time; `plumbing` lists what makes
    it invalid. `side` (the arm the wrapper staged) is checked against the `on` line; without it the line names it."""
    out = Path(out)
    record = dict(out=str(out), side=side, arm=None, plumbing=[], notes=[], source=None, checkpoint=None, done=False,
                  wipes=None, phases={p: _empty_phase() for p in PHASES}, churn={}, split={}, readout_totals={})
    plumbing = record["plumbing"]
    try:
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        text = (out / "Server.log").read_text(encoding="utf-8", errors="replace")
        rows = [json.loads(line) for line in
                (out / "observations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError) as error:
        plumbing.append(f"unreadable run evidence: {error}")
        return record
    if report.get("target") != TARGET:
        plumbing.append(f"the receipt is {report.get('target')!r}, not {TARGET}")
    for key in ("error", "shutdown_error"):
        if report.get(key):
            plumbing.append(f"run {key}: {report[key]}")
    if report.get("stopped") is not True:
        plumbing.append("the realm did not stop")
    # The build only: the provenance also fingerprints the staged configs, which the arms differ in by design.
    source = report.get("source")
    record.update(source={k: source.get(k) for k in ("revisions", "worldserver_sha256")}
                  if isinstance(source, dict) else None,
                  checkpoint=report.get("fixture_checkpoint_sha256"), done=report.get("reached") is True)

    lines = spacing_lines(text)
    on, regroup, off = lines["on"], lines["regroup"], lines["off"]
    if len(on) != 1:
        plumbing.append(f"{len(on)} mechanic_spacing on lines, not exactly one")
    arm = _int(on[0].get("spacing")) if on else None
    record["arm"] = arm
    if side is not None and arm != ARMS[side]:
        plumbing.append(f"the on line says spacing={arm}, not the {side}'s {ARMS[side]}")
    side = side or {0: "control", 1: "treatment"}.get(arm)
    record["side"] = side
    if len(regroup) > 1:
        plumbing.append(f"{len(regroup)} mechanic_spacing regroup lines")
    if record["done"] and not off:
        plumbing.append("the run killed her but logged no mechanic_spacing off line")
    elif len(off) > 1:
        plumbing.append(f"{len(off)} mechanic_spacing off lines")
    moves = _int((off or regroup or [{}])[0].get("moves"))
    if side == "control" and moves:
        plumbing.append(f"the control logged moves={moves}")
    elif side == "treatment" and moves == 0:
        plumbing.append("the treatment logged moves=0")
    if regroup:
        record["churn"].update({k: _float(regroup[0].get(k)) for k in ("seconds", "moves", "cut", "per_bot_min")})
    if off:
        record["churn"].update({k: _float(off[0].get(k)) for k in ("p2_seconds", "p2_moves", "p2_cut",
                                                                    "p2_per_bot_min")})
    if lines["after_off"]:
        record["notes"].append(f"{lines['after_off']} Death and Decay response lines came after the off line")

    split = health_split(rows, _int(on[0].get("instance")) if on else None)
    if split["on"] is None:
        plumbing.append("the observation has no Lady Deathwhisper health row in combat (a build before the readout?)")
    elif regroup and split["split"] is None:
        plumbing.append("the run logged a regroup line, but her health row never fell to 95%")
    elif split["split"] is not None and not regroup:
        plumbing.append("her health row fell to 95%, but the run logged no mechanic_spacing regroup line")
    elif regroup:
        stamps = [_float(rows[split[k]].get("observed_at")) for k in ("split", "on")]
        health_s = stamps[0] - stamps[1] if None not in stamps else None
        line_s = _int(regroup[0].get("seconds"))
        record["split"] = dict(line_seconds=line_s, health_seconds=health_s)
        if line_s is None or health_s is None or abs(line_s - health_s) > SPLIT_TOLERANCE_S:
            plumbing.append(f"the regroup line's phase one ({line_s} s) and her health row's ({health_s} s) "
                            f"disagree by more than {SPLIT_TOLERANCE_S} s")

    last = rows[-1] if rows else {}
    wipes = ((last.get("native") or {}).get("event") or {}).get("wipes")
    record["wipes"] = wipes if type(wipes) is int else None
    if record["wipes"] is None:
        plumbing.append("the run kept no wipe count")
    deaths = _deaths(rows, split)
    readout = next((r["spell_hits"] for r in reversed(rows) if isinstance(r.get("spell_hits"), dict)), None)
    if readout is None:
        plumbing.append("the observation has no spell hit readout (a build before the readout)")
        casts = []
    else:
        casts = _casts(readout, rows, split, plumbing)
        record["readout_totals"] = hit_totals(readout)
    for phase in PHASES:
        mine = [c for c in casts if c["phase"] == phase]
        responses = lines["responses"][int(phase)]
        record["phases"][phase] = dict(
            casts=len(mine), hits=sum(c["hits"] for c in mine), landed=sum(c["landed"] for c in mine),
            bodies=sum(c["bodies"] for c in mine), deaths=deaths[phase], responses=len(responses),
            inside=sum(_int(r.get("inside")) or 0 for r in responses),
            stopped=sum(_int(r.get("stopped")) or 0 for r in responses))
    return record


def _rate(phase):
    return phase["hits"] / (phase["casts"] * MEMBERS) if phase["casts"] else None


def _side_totals(runs):
    phases = {}
    for phase in PHASES:
        total = {k: sum(r["phases"][phase][k] for r in runs) for k in _empty_phase()}
        total["hits_per_member_cast"] = _rate(total)
        total["landed_per_cast"] = total["landed"] / total["casts"] if total["casts"] else None
        phases[phase] = total
    kills = [r["churn"]["p2_seconds"] for r in runs if r["done"] and r["churn"].get("p2_seconds") is not None]
    return dict(runs=len(runs), phases=phases, wipes=sum(r["wipes"] or 0 for r in runs),
                p2_median_s=statistics.median(kills) if kills else None, p2_kills=len(kills))


def _hit_lines(measured, kill, misses):
    cut = {}
    for phase in PHASES:
        c, t = measured["control"]["phases"][phase], measured["treatment"]["phases"][phase]
        name = NAMES[phase]
        cut[phase] = None
        if not c["casts"] or not t["casts"]:
            misses.append(f"{name}: a side cast no Death and Decay (control {c['casts']}, treatment {t['casts']}): "
                          "its hits cannot be compared")
            continue
        # The rates hits / (casts x members), compared exactly.
        treated, control = t["hits"] * c["casts"], c["hits"] * t["casts"]
        rates = (f"treatment {_rate(t):.3f}, control {_rate(c):.3f} Death and Decay hits per member per cast "
                 f"({t['hits']}/{t['casts']} casts against {c['hits']}/{c['casts']})")
        if control:
            cut[phase] = 100 * (1 - treated / control)
        if treated > control:
            kill.append(f"sign disagreement in {name}: {rates}")
        elif not control:
            misses.append(f"{name}: the control took no Death and Decay hit, so no cut can be shown ({rates})")
        elif 100 * treated > (100 - HIT_CUT_PERCENT) * control:
            misses.append(f"{name}: the hits fell {cut[phase]:.1f}%, short of {HIT_CUT_PERCENT}% ({rates})")
    measured["cut_percent"] = cut


def _churn_lines(runs, kill, misses, notes):
    judged = 0
    for r in runs:
        where = f"pair {r['pair']} {r['side']}"
        seconds, rate = r["churn"].get("p2_seconds"), r["churn"].get("p2_per_bot_min")
        cut, moves = r["churn"].get("p2_cut"), r["churn"].get("p2_moves")
        if seconds is None or rate is None:
            notes.append(f"{where}: no phase-two churn (no off line): not judged by the churn lines")
            continue
        if seconds < PHASE_TWO_FLOOR_S:
            notes.append(f"{where}: phase two lasted {seconds:g} s, under {PHASE_TWO_FLOOR_S} s: skipped by the churn "
                         "lines")
            continue
        judged += 1
        if rate > CHURN_KILL:
            kill.append(f"{where}: p2_per_bot_min {rate:g}, over {CHURN_KILL:g}")
        elif rate > CHURN_KEEP:
            misses.append(f"{where}: p2_per_bot_min {rate:g}, between {CHURN_KEEP:g} and {CHURN_KILL:g} (hold)")
        if cut is not None and moves is not None and 2 * cut > moves:
            misses.append(f"{where}: p2_cut {cut:g} is more than half of p2_moves {moves:g} (hold)")
    if not judged:
        misses.append(f"no run's phase two lasted {PHASE_TWO_FLOOR_S} s or more: the churn is unread")


def verdict(runs, *, error=None):
    """The A/B's decision over measured runs (each with `pair` and `side`): invalid (the receipts are not one build or
    the A/B failed), not_exercised (fewer than MIN_PAIRS complete pairs), kill, hold or keep."""
    plumbing, pair_problems, kill, misses, notes = [], [], [], [], []
    measured = dict(runs=len(runs))

    def result(decision):
        problems = ([f"plumbing: {p}" for p in plumbing + pair_problems] + [f"kill: {k}" for k in kill]
                    + [f"miss: {m}" for m in misses])
        return dict(ok=decision == "keep", decision=decision, kill=decision == "kill", problems=problems,
                    plumbing_problems=plumbing + pair_problems, kill_reasons=list(kill), misses=list(misses),
                    notes=notes, measured=measured)

    if error:
        plumbing.append(f"A/B error: {error}")
    if len({json.dumps(r["source"], sort_keys=True) for r in runs if r.get("source")}) > 1:
        plumbing.append("the receipts did not all measure the same candidate build")
    if len({r["checkpoint"] for r in runs if r.get("checkpoint")}) > 1:
        plumbing.append("the receipts did not all restore the same fixture checkpoint")
    for r in runs:
        pair_problems += [f"pair {r['pair']} {r.get('side') or 'unknown arm'}: {p}" for p in r["plumbing"]]
        notes += [f"pair {r['pair']} {r.get('side') or 'unknown arm'}: {n}" for n in r["notes"]]
        if r["plumbing"] and r.get("wipes"):
            notes.append(f"pair {r['pair']} {r.get('side')}: invalid, and it wiped {r['wipes']} times: rerun it")
    complete, first = [], None
    for pair in sorted({r["pair"] for r in runs}):
        members = [r for r in runs if r["pair"] == pair]
        sides = [r.get("side") for r in members]
        wrong = []
        if sorted(s or "" for s in sides) != sorted(ARMS):
            wrong.append(f"pair {pair} is not one control and one treatment run "
                         f"({', '.join(s or 'unknown' for s in sides)})")
        elif first is not None and sides[0] == first:
            wrong.append(f"pair {pair} ran the {sides[0]} first, as the pair before it did: pairs alternate their "
                         "order")
        first = sides[0] if sides else first
        pair_problems += wrong
        if not wrong and not any(r["plumbing"] for r in members):
            complete.append(pair)
    measured["complete_pairs"] = len(complete)
    if plumbing:
        return result("invalid")
    judged = [r for r in runs if r["pair"] in complete]
    if not judged:
        return result("not_exercised")
    for side in ARMS:
        measured[side] = _side_totals([r for r in judged if r["side"] == side])
    measured["per_run"] = [dict(pair=r["pair"], side=r["side"], out=r["out"], done=r["done"], wipes=r["wipes"],
                                phases=r["phases"], churn=r["churn"], split=r["split"]) for r in judged]
    _hit_lines(measured, kill, misses)
    control, treatment = measured["control"], measured["treatment"]
    for phase in PHASES:
        c, t = control["phases"][phase]["deaths"], treatment["phases"][phase]["deaths"]
        if t > c:
            kill.append(f"deaths rose in {NAMES[phase]}: treatment {t}, control {c}")
    if treatment["wipes"] > control["wipes"]:
        kill.append(f"wipes rose: treatment {treatment['wipes']}, control {control['wipes']}")
    c, t = control["p2_median_s"], treatment["p2_median_s"]
    if c is None or t is None:
        misses.append("a side has no run that killed her: the phase-two kill time cannot be compared")
    elif 100 * t > (100 + KILL_TIME_PERCENT) * c:
        kill.append(f"the treatment's median phase-two kill time {t:g} s is more than {KILL_TIME_PERCENT}% longer "
                    f"than the control's {c:g} s")
    _churn_lines(judged, kill, misses, notes)
    if len(complete) < MIN_PAIRS:
        if kill or misses:
            notes.append(f"set aside on fewer than {MIN_PAIRS} complete pairs ({len(complete)}): "
                         + "; ".join(kill + misses))
        kill.clear()
        misses.clear()
        return result("not_exercised")
    if kill:
        return result("kill")
    return result("hold" if misses else "keep")


def judge(receipts, *, out=None, error=None):
    """Judge icc-deathwhisper receipts given in run order, two to a pair; each run's arm comes from its `on` line.
    With `out`, the report is also written there (report.json)."""
    runs = [dict(measure_run(path), pair=i // 2 + 1) for i, path in enumerate(receipts)]
    report = dict(kind="dojo-deathwhisper-ab", format=1, receipts=[str(p) for p in receipts], runs=runs,
                  out=str(out) if out else None)
    report.update(verdict(runs, error=error))
    if out:
        Path(out).mkdir(parents=True, exist_ok=False)
        (Path(out) / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def receipts_out(layout):
    """Where a receipts judgement is kept: beside the runs, under its own stamp."""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    return layout.data / "runs" / f"{stamp}-deathwhisper-ab-receipts-{uuid.uuid4().hex[:8]}"


def run(layout, *, pairs=MIN_PAIRS, log=print):
    """Run the pairs on a stopped dojo realm, then judge them. The switches are written only while the realm is
    stopped; a run the realm did not stop from ends the A/B and leaves the conf as that run's."""
    if type(pairs) is not int or not 1 <= pairs <= MAX_PAIRS:
        raise LayoutError(f"choose 1-{MAX_PAIRS} pairs")
    if world.running(layout):
        raise world.WorldError("the Deathwhisper A/B requires a stopped dedicated dojo realm")
    world.preflight(layout)
    path = layout.configs / LEEROY_CONF
    priors = read_conf(path)
    missing = [key for key in KEYS if key not in priors]
    if missing:
        raise LayoutError(f"the dojo's {LEEROY_CONF} has no {', '.join(missing)}: provision #606's candidate first")
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + "-deathwhisper-ab-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-deathwhisper-ab", format=1, requested_pairs=pairs, out=str(out), sides=SIDES, runs=[])
    measured = []
    try:
        for pair, side in [(p, s) for p in range(1, pairs + 1) for s in order(p)]:
            if world.running(layout):
                raise world.WorldError("the realm is running: the switches are written only while it is stopped")
            offline._set(layout, LEEROY_CONF, SIDES[side])
            if any(read_conf(path).get(k) != v for k, v in SIDES[side].items()):
                raise LayoutError(f"the {side}'s switches did not take in the dojo's {LEEROY_CONF}")
            log(f"Deathwhisper A/B: pair {pair}/{pairs}, {side}")
            child = offline.run(layout, target=TARGET, log=log)
            report["runs"].append(dict(pair=pair, side=side, out=child.get("out"), child_ok=child.get("ok")))
            measured.append(dict(measure_run(child.get("out") or "", side=side), pair=pair))
            if child.get("stopped") is not True or child.get("error"):
                break  # the realm is not known to be clean
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, conf.ConfError) as error:
        report["error"] = str(error)
    finally:
        try:
            if world.running(layout):
                report["restore_error"] = "the realm is still running: the switches were left as the last run's"
            else:
                offline._set(layout, LEEROY_CONF, {key: priors[key] for key in KEYS})
        except (world.WorldError, OSError, ValueError, conf.ConfError) as error:
            report["restore_error"] = str(error)
        failure = "; ".join(report[k] for k in ("error", "restore_error") if k in report) or None
        if len(measured) < 2 * pairs and not failure:
            failure = f"only {len(measured)} of {2 * pairs} runs ran"
        report["measured_runs"] = measured
        report.update(verdict(measured, error=failure))
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def summary_line(report):
    m = report.get("measured") or {}

    def rate(side, phase):
        value = (((m.get(side) or {}).get("phases") or {}).get(phase) or {}).get("hits_per_member_cast")
        return f"{value:.3f}" if isinstance(value, (int, float)) else "n/a"

    def cut(phase):
        value = (m.get("cut_percent") or {}).get(phase)
        return f"{value:.1f}%" if isinstance(value, (int, float)) else "n/a"
    phases = "; ".join(f"{NAMES[p]} control {rate('control', p)}, treatment {rate('treatment', p)} (cut {cut(p)})"
                       for p in PHASES)
    deaths = "/".join(str(sum(((m.get(s) or {}).get("phases") or {}).get(p, {}).get("deaths", 0) for p in PHASES))
                      for s in ARMS)
    return (f"Deathwhisper A/B (#606): {report.get('decision')}; Death and Decay hits per member per cast: {phases} "
            f"(keep at {HIT_CUT_PERCENT}% fewer in both); deaths control/treatment {deaths}; "
            f"{m.get('complete_pairs', 0)} complete pairs ({report.get('out') or 'receipts'})")
