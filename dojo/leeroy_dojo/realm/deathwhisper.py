"""#606's Deathwhisper A/B: `offline-acceptance --target icc-deathwhisper` in alternating control/treatment pairs, and
its judge, on the pre-registered lines (x2b-dw-spacing-report.md "Revised dojo gate"; PM log 2026-12-15, the inside=
ruling: keep needs at least 20% fewer Death and Decay hits in both phases).

The arms differ in two mod-leeroy switches only: the control runs `Leeroy.Mechanics.Spacing = 0` and
`Leeroy.Mechanics.StopCasts = 0`, the treatment both 1. run() writes them into the dojo realm's own staged
mod_leeroy.conf while the realm is stopped (each run boots its own world), alternates the order (odd pairs control
first) and restores the conf afterwards. judge() reads receipts that were run another way, in run order, two to a pair.

Pulls. A run may hold more than one pull of Lady Deathwhisper: a wipe, then a re-pull, possibly in a new instance after
the job's restart. mod-leeroy logs one `mechanic_spacing on` per pull (`boss=` her; another boss's lines are not
hers), then `regroup`, then `off`. Her health rows (`boss_health`, every observation, every creature any member on the
map sees, with its instance) show each pull from her first row alive and in combat to the row where the pull's own
instance shows her dead (a kill) or out of combat (she reset), or where she is absent from it and another instance
shows her engaged (that row opens the next pull); a row without her is skipped, and her row in another instance
otherwise (a straggler there) is ignored. A pull's window runs to the row after its last engaged row, so a gap after it
(the restart, the re-clear) is not hers. A wipe is the job's own count (`native.event.wipes`) rising in the window or
within WIPE_GRACE_S of her last engaged row, and it counts in the phase she was in.

The phase split. Within a pull, phase one runs from `on` to `regroup`, phase two from there to `off`; mod-leeroy logs
`regroup` on the first pass at which she is at or under 95% health (stock's regroup line). The dojo's Server.log carries
no time stamps, so the readout is split by the same test on its own data: each Death and Decay cast carries her health
at its landing (mod-dojo's hit readout), and a cast at or under 95% is phase two; a re-pull's full-health casts are its
own phase one. Its hits are the cast's own ticks on the ten members, wherever they land in time. Each cross-check makes
a disagreement a plumbing line (the run is then invalid and its pair incomplete):
- the pulls: as many `on` lines as pulls in her health row, each pull's line in its own instance;
- her health row per pull: the regroup line exists exactly when the row falls to 95%, and the line's `seconds=` (phase
  one, from `on`) is within SPLIT_TOLERANCE_S of the row's (the rows are a second apart); her row missing in more than
  MISSING_PERCENT of a phase's rows;
- each cast against its pull's row: a phase-one cast after her first row at 95%, or a phase-two cast before her last
  row above it, disagrees, and a cast outside every pull is placed nowhere.
Deaths are split by the same rows (members' alive-to-dead transitions inside each pull's window). Casts, `inside=` and
`stopped=` from the `mechanic_response` lines are reported by line order, as the gate's tables split them. Hits,
deaths, wipes and churn pool across a run's pulls; the phase-two kill time is the killing pull's `p2_seconds`.

The lines, pooled over the complete pairs (both runs valid, one of each arm, pairs alternating):
- keep: Death and Decay hits per member per cast at least HIT_CUT_PERCENT lower in the treatment in each phase; no rise
  in deaths or wipes in either phase; `p2_per_bot_min` at most CHURN_KEEP in every treatment run;
- kill: the treatment's rate above the control's in either phase (a sign disagreement); a rise in deaths or wipes in
  either phase; more wipes elsewhere than her pulls in the treatment, pooled (#606's stop-casts acts on every ground
  mechanic on the route, Marrowgar's included); the treatment's median phase-two kill time (`p2_seconds`, runs that
  killed her) more than KILL_TIME_PERCENT longer than the control's; `p2_per_bot_min` above CHURN_KILL in any
  treatment run;
- hold: `p2_per_bot_min` above CHURN_KEEP up to CHURN_KILL, or `p2_cut` more than half of `p2_moves`; and anything
  that is neither keep nor kill (a cut short of the line, a phase with no cast to compare, no churn read).
The churn lines name treatment runs (the control does not space) and skip a run whose phase two lasted under
PHASE_TWO_FLOOR_S seconds in all, with a note. Deaths outside her pulls are reported, not judged. Fewer than MIN_PAIRS
complete pairs is not_exercised, whatever the lines say (they are set aside in a note). One build is the same
revisions, worldserver and staged config fingerprints, mod_leeroy.conf apart: the wrapper fingerprints it with the two
switches masked (masked_fingerprint); receipts made another way carry only its whole fingerprint, compared within each
arm. Receipts of different builds or fixture checkpoints are invalid; a receipt naming neither is plumbing, and a
receipt given twice (its folder or run token) counts once. A treatment run whose churn cannot be read, its phase two
20 s or more, holds.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
import uuid

from . import conf, mysql, offline, raids, world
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
MISSING_PERCENT = 10
WIPE_GRACE_S = 60
HIT_CUT_PERCENT = 20
CHURN_KEEP = 10.0
CHURN_KILL = 20.0
KILL_TIME_PERCENT = 15
PHASE_TWO_FLOOR_S = 20
MIN_PAIRS = 4
MAX_PAIRS = 8
PHASES = ("1", "2")
# The live realm's presence guard before each boot: the live install's own `scripts/ac-soap.py "server info"`.
PLAYERS = re.compile(r"Connected players:\s*(\d+)")
GUARD_RETRY_S = 60
GUARD_WAIT_S = 15 * 60
_sleep, _now = time.sleep, time.monotonic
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


def spacing_pulls(text):
    """The run's spacing lines by pull: each of her `mechanic_spacing on` lines (`boss=` Lady Deathwhisper) opens one,
    with its `regroup` and `off` lines and its Death and Decay response lines by the gate's line order (before
    `regroup` phase one, then phase two; after `off` counted apart). Another boss's `on` line and the lines after it,
    up to her next one, are not hers. Returns the pulls and how many regroup/off lines came before any `on`."""
    pulls, orphans, current, phase = [], 0, None, None
    other = object()
    for line in text.splitlines():
        if found := SPACING.search(line):
            kind, values = found.group(1), kv(line[found.end():])
            if kind == "on" and _int(values.get("boss")) != DEATHWHISPER:
                current = other
            elif kind == "on":
                current = dict(on=values, regroup=[], off=[], responses={1: [], 2: []}, after_off=0)
                pulls.append(current)
                phase = 1
            elif current is None:
                orphans += 1
            elif current is not other:
                current[kind].append(values)
                phase = 2 if kind == "regroup" else "after"
        elif RESPONSE.search(line) and current is not None and current is not other:
            if phase == "after":
                current["after_off"] += 1
            else:
                current["responses"][phase].append(kv(line))
    return pulls, orphans


def _hers(row, instances):
    """Her rows in an observation, one per creature any member sees, from the instances the run's `on` lines name."""
    return [boss for boss in row.get("boss_health") or []
            if isinstance(boss, dict) and boss.get("entry") == DEATHWHISPER
            and (not instances or boss.get("instance") in instances)
            and all(type(boss.get(k)) is int for k in ("health", "max_health", "instance")) and boss["max_health"] > 0]


def _low(health, max_health):
    return 100 * health <= REGROUP_PCT * max_health


def _engaged(her):
    return her is not None and her.get("alive") is True and her.get("combat") is True


def health_pulls(rows, instances=None):
    """Her pulls in the rows (indices): `on`, her first row alive and in combat; `split`, the first from it at or under
    95%; `last`, its last row with her engaged; `end`, the pull's own instance showing her dead or out of combat
    (`outcome` killed or reset); `closed`, the row where, with her absent from the pull's instance, another instance
    shows her engaged (that row opens the next pull). A row of hers in another instance otherwise (a straggler there)
    does not touch the pull. A row without her is skipped; a gap she comes back from is counted (`missing`, `samples`
    per phase), a gap that runs into the pull's end or the run's (a wipe's restart) is not.
    `instances`: the instances the run's `on` lines name (any, without them)."""
    pulls, current = [], None
    for i, row in enumerate(rows):
        hers = _hers(row, instances)
        engaged = next((her for her in hers if _engaged(her)), None)
        if current is not None:
            phase = "2" if current["split"] is not None else "1"
            her = next((her for her in hers if her["instance"] == current["instance"]), None)
            if her is None and (engaged is None or engaged["instance"] == current["instance"]):
                current["gap"] += 1
                continue
            if her is None:
                current["closed"] = i
                current = None
            elif _engaged(her):
                current["missing"][phase] += current["gap"]
                current["samples"][phase] += current["gap"]
                current["gap"] = 0
                if current["split"] is None and _low(her["health"], her["max_health"]):
                    current["split"] = i
                current["samples"]["2" if current["split"] is not None else "1"] += 1
                current["last"] = i
                continue
            else:
                current.update(end=i, outcome="killed" if her.get("alive") is False else "reset")
                current = None
                continue
        if engaged is not None:
            current = dict(on=i, split=i if _low(engaged["health"], engaged["max_health"]) else None, end=None,
                           closed=None, last=i, outcome=None, instance=engaged["instance"],
                           missing={"1": 0, "2": 0}, samples={"1": 0, "2": 0}, gap=0)
            current["samples"]["2" if current["split"] is not None else "1"] += 1
            pulls.append(current)
    for pull in pulls:
        # Its window runs to the row after its last engaged one: her end row when it came at once, else the first row
        # of the gap. A closing row is the next pull's, never this one's.
        stop = min(pull["last"] + 1, len(rows) - 1)
        pull["stop"] = pull["last"] if pull["closed"] == stop else stop
    return pulls


def _deaths(rows, pulls):
    """Members' alive-to-dead transitions in each pull's window, by phase; the rest are elsewhere."""
    counts = {"1": 0, "2": 0, "elsewhere": 0}
    alive = {}
    for i, row in enumerate(rows):
        pull = next((p for p in pulls if p["on"] <= i <= p["stop"]), None)
        for body in row.get("bodies") or []:
            slot = body.get("slot") if isinstance(body, dict) else None
            if type(slot) is not int or not 1 <= slot <= MEMBERS:
                continue
            now = body.get("alive") is True
            if alive.get(slot) and not now:
                if pull is None:
                    counts["elsewhere"] += 1
                else:
                    counts["2" if pull["split"] is not None and i >= pull["split"] else "1"] += 1
            alive[slot] = now
    return counts


def _wipe_count(row):
    value = ((row.get("native") or {}).get("event") or {}).get("wipes")
    return value if type(value) is int else None


def _wipes(rows, pulls):
    """Each pull's wipes: the job's count rising from its `on` row through its window and up to WIPE_GRACE_S after its
    last engaged row (and before the next pull), in the phase she was last seen in."""
    counts = {"1": 0, "2": 0}
    for k, pull in enumerate(pulls):
        limit = (_float(rows[pull["last"]].get("observed_at")) or 0) + WIPE_GRACE_S
        before = pulls[k + 1]["on"] if k + 1 < len(pulls) else len(rows)
        seen = [_wipe_count(rows[i]) for i in range(pull["on"], before)
                if i <= pull["stop"] or (_float(rows[i].get("observed_at")) or 0) <= limit]
        seen = [s for s in seen if s is not None]
        pull["wipes"] = max(seen) - seen[0] if seen else 0
        counts["2" if pull["split"] is not None else "1"] += pull["wipes"]
    return counts


def _clock(row):
    readout = row.get("spell_hits")
    return readout.get("clock_ms") if isinstance(readout, dict) and type(readout.get("clock_ms")) is int else None


def _casts(readout, rows, pulls, plumbing):
    """Her Death and Decay casts from the readout, each placed in its pull and phase; the readout's own losses are
    plumbing."""
    for key, text in (("unattributed_ticks", "{} watched ticks could not be placed on a cast"),
                      ("unjoined_casts", "{} watched casts left an area the readout could not tell apart"),
                      ("landings_dropped", "the readout dropped {} landings")):
        value = readout.get(key)
        if type(value) is not int or value < 0:
            plumbing.append(f"the readout's {key} is not a count")
        elif value:
            plumbing.append(text.format(value))
    windows = []
    for pull in pulls:
        start = _clock(rows[pull["on"] - 1]) if pull["on"] else None
        stop = _clock(rows[pull["stop"]])
        split = pull["split"]
        windows.append((pull, start, stop, _clock(rows[split]) if split is not None else None,
                        _clock(rows[split - 1]) if split else None))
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
        at = landing["at_ms"]
        window = next((w for w in windows if (w[1] is None or at >= w[1]) and (w[2] is None or at <= w[2])), None)
        if window is None:
            plumbing.append(f"cast {landing['seq']} ({at} ms) landed outside every pull in her health row")
            continue
        _, _, _, after, before = window
        phase = "2" if _low(landing["caster_health"], landing["caster_max_health"]) else "1"
        late = phase == "1" and after is not None and at > after
        early = phase == "2" and (before is None or at < before)
        if late or early:
            health = f"{landing['caster_health']}/{landing['caster_max_health']}"
            plumbing.append(f"cast {landing['seq']}: the readout puts it in {NAMES[phase]} (her health {health} at "
                            f"its landing, {at} ms), her health row in {NAMES['2' if late else '1']}")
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
    return dict(casts=0, hits=0, landed=0, bodies=0, deaths=0, wipes=0, responses=0, inside=0, stopped=0)


def _churn(lines, kill_pull):
    """Phase-two churn pooled over the pulls' `off` lines: one pull's own figures, else the steps over the bots'
    minutes (`p2_bots` x `p2_seconds`); and the killing pull's `p2_seconds`."""
    offs = [p["off"][0] for p in lines if p["off"]]
    churn = dict(p2_seconds=None, p2_moves=None, p2_cut=None, p2_per_bot_min=None, kill_p2_seconds=None)
    if kill_pull is not None and kill_pull["off"]:
        churn["kill_p2_seconds"] = _float(kill_pull["off"][0].get("p2_seconds"))
    values = [{k: _float(o.get(k)) for k in ("p2_seconds", "p2_moves", "p2_cut", "p2_bots", "p2_per_bot_min")}
              for o in offs]
    if not values or any(v is None for value in values for v in value.values()):
        return churn
    churn.update({k: sum(v[k] for v in values) for k in ("p2_seconds", "p2_moves", "p2_cut")})
    if len(values) == 1:
        churn["p2_per_bot_min"] = values[0]["p2_per_bot_min"]
    else:
        minutes = sum(v["p2_bots"] * v["p2_seconds"] / 60 for v in values)
        churn["p2_per_bot_min"] = churn["p2_moves"] / minutes if minutes else 0.0
    return churn


def masked_fingerprint(path):
    """mod_leeroy.conf's sha256 with the two A/B switches' values blanked: the arms' staged confs differ only there."""
    text = Path(path).read_text(encoding="utf-8")
    for key in KEYS:
        text = re.sub(rf"(?m)^(\s*{re.escape(key)}\s*=).*$", r"\1", text)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def measure_run(out, *, side=None, staged=None):
    """One icc-deathwhisper receipt: its arm, its pulls, its two phases, its churn and kill time; `plumbing` lists what
    makes it invalid. `side` (the arm the wrapper staged) is checked against the `on` lines; without it they name it.
    `staged`, from the wrapper: the staged mod_leeroy.conf's `sha256` (the receipt must name it) and `masked`
    fingerprint (masked_fingerprint)."""
    record = dict(out=str(out) if out else None, side=side, arm=None, plumbing=[], notes=[], source=None,
                  checkpoint=None, token=None, leeroy_conf=None, leeroy_masked=None, done=False, wipes_elsewhere=0,
                  deaths_elsewhere=0, phases={p: _empty_phase() for p in PHASES}, churn={}, pulls=[],
                  readout_totals={}, phase_two_s=0.0)
    plumbing = record["plumbing"]
    if not out:
        plumbing.append("the run left no receipt folder")
        return record
    out = Path(out)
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
    # The build and every staged config but mod_leeroy.conf, which holds the A/B switches: compared apart (verdict).
    source = report.get("source") if isinstance(report.get("source"), dict) else None
    configs = (source or {}).get("configs") if isinstance((source or {}).get("configs"), dict) else {}
    record.update(source=dict({k: source.get(k) for k in ("revisions", "worldserver_sha256")},
                              configs={k: v for k, v in sorted(configs.items()) if k != LEEROY_CONF})
                  if source else None,
                  leeroy_conf=configs.get(LEEROY_CONF), token=report.get("token"),
                  checkpoint=report.get("fixture_checkpoint_sha256"), done=report.get("reached") is True)
    if staged:
        record["leeroy_masked"] = staged.get("masked")
        if record["leeroy_conf"] != staged.get("sha256"):
            plumbing.append("the receipt's mod_leeroy.conf is not the one the wrapper staged")
    if not record["source"] or not record["source"].get("revisions"):
        plumbing.append("the receipt names no build (source revisions)")
    if not record["checkpoint"]:
        plumbing.append("the receipt names no fixture checkpoint")

    lines, orphans = spacing_pulls(text)
    if orphans:
        plumbing.append(f"{orphans} mechanic_spacing regroup/off lines came before any on line")
    arms = {_int(p["on"].get("spacing")) for p in lines}
    arm = arms.pop() if len(arms) == 1 else None
    if len(arms):
        plumbing.append("the on lines disagree on spacing=")
    record["arm"] = arm
    if side is not None and lines and arm != ARMS[side]:
        plumbing.append(f"the on line says spacing={arm}, not the {side}'s {ARMS[side]}")
    side = side or {0: "control", 1: "treatment"}.get(arm)
    record["side"] = side
    for p in lines:
        stop_casts = p["on"].get("stopcasts")
        if stop_casts is not None and _int(stop_casts) != arm:
            plumbing.append(f"the on line says stopcasts={stop_casts}, not its spacing={arm}")
    stopped = sum(_int(r.get("stopped")) or 0 for p in lines for phase in (1, 2) for r in p["responses"][phase])
    if side == "control" and stopped:
        plumbing.append(f"the control stopped {stopped} cast{'s' if stopped != 1 else ''} (StopCasts is on)")
    moves = [_int((p["off"] or p["regroup"] or [{}])[0].get("moves")) for p in lines]
    if side == "control" and any(moves):
        plumbing.append(f"the control logged moves={sum(m or 0 for m in moves)}")
    elif side == "treatment" and lines and not any(moves):
        plumbing.append("the treatment logged moves=0")
    notes_after = sum(p["after_off"] for p in lines)
    if notes_after:
        record["notes"].append(f"{notes_after} Death and Decay response lines came after an off line")

    instances = {_int(p["on"].get("instance")) for p in lines} - {None}
    pulls = health_pulls(rows, instances)
    wipes = _wipes(rows, pulls)
    for pull in pulls:
        if pull["split"] is not None:
            seconds = [_float(rows[pull[k]].get("observed_at")) for k in ("stop", "split")]
            record["phase_two_s"] += seconds[0] - seconds[1] if None not in seconds else 0.0
    if not pulls:
        plumbing.append("the observation has no Lady Deathwhisper health row in combat (a build before the readout?)")
    if len(lines) != len(pulls):
        plumbing.append(f"{len(lines)} mechanic_spacing on lines, {len(pulls)} pulls in her health row")
    for k, (pull, line) in enumerate(zip(pulls, lines), start=1):
        where = f"pull {k}"
        regroup = line["regroup"]
        outcome = "wipe" if pull["wipes"] else pull["outcome"] or ("restarted" if pull["closed"] else None)
        summary = dict(instance=pull["instance"], outcome=outcome, wipes=pull["wipes"], line_seconds=None,
                       health_seconds=None, missing=pull["missing"], samples=pull["samples"])
        record["pulls"].append(summary)
        if _int(line["on"].get("instance")) != pull["instance"]:
            plumbing.append(f"{where}: its on line names instance {line['on'].get('instance')}, her health row "
                            f"{pull['instance']}")
        if len(regroup) > 1:
            plumbing.append(f"{where}: {len(regroup)} mechanic_spacing regroup lines")
        if (pull["end"] is not None or pull["closed"] is not None) and not line["off"]:
            plumbing.append(f"{where} ended but logged no mechanic_spacing off line")
        elif len(line["off"]) > 1:
            plumbing.append(f"{where}: {len(line['off'])} mechanic_spacing off lines")
        if regroup and pull["split"] is None:
            plumbing.append(f"{where} logged a regroup line, but her health row never fell to 95%")
        elif pull["split"] is not None and not regroup:
            plumbing.append(f"{where}: her health row fell to 95%, but the pull logged no mechanic_spacing regroup "
                            "line")
        elif regroup:
            stamps = [_float(rows[pull[key]].get("observed_at")) for key in ("split", "on")]
            health_s = stamps[0] - stamps[1] if None not in stamps else None
            line_s = _int(regroup[0].get("seconds"))
            summary.update(line_seconds=line_s, health_seconds=health_s)
            if line_s is None or health_s is None or abs(line_s - health_s) > SPLIT_TOLERANCE_S:
                plumbing.append(f"{where}: the regroup line's phase one ({line_s} s) and her health row's ({health_s} "
                                f"s) disagree by more than {SPLIT_TOLERANCE_S} s")
        for phase in PHASES:
            missing, samples = pull["missing"][phase], pull["samples"][phase]
            if 100 * missing > MISSING_PERCENT * samples:
                plumbing.append(f"{where}: her health row was missing in {missing} of {samples} {NAMES[phase]} rows "
                                f"(over {MISSING_PERCENT}%)")
    killing = next((i for i, p in enumerate(pulls) if p["outcome"] == "killed"), None)
    record["churn"] = _churn(lines, lines[killing] if killing is not None and killing < len(lines) else None)
    if record["done"] and killing is None:
        plumbing.append("the run killed her but her health row never showed her dead")

    total = _wipe_count(rows[-1]) if rows else None
    if total is None:
        plumbing.append("the run kept no wipe count")
    else:
        record["wipes_elsewhere"] = max(0, total - sum(wipes.values()))
    deaths = _deaths(rows, pulls)
    record["deaths_elsewhere"] = deaths["elsewhere"]
    if record["deaths_elsewhere"]:
        record["notes"].append(f"{record['deaths_elsewhere']} deaths elsewhere than her pulls (reported, not judged)")
    readout = next((r["spell_hits"] for r in reversed(rows) if isinstance(r.get("spell_hits"), dict)), None)
    if readout is None:
        plumbing.append("the observation has no spell hit readout (a build before the readout)")
        casts = []
    else:
        casts = _casts(readout, rows, pulls, plumbing)
        record["readout_totals"] = hit_totals(readout)
    for phase in PHASES:
        mine = [c for c in casts if c["phase"] == phase]
        responses = [r for p in lines for r in p["responses"][int(phase)]]
        record["phases"][phase] = dict(
            casts=len(mine), hits=sum(c["hits"] for c in mine), landed=sum(c["landed"] for c in mine),
            bodies=sum(c["bodies"] for c in mine), deaths=deaths[phase], wipes=wipes[phase],
            responses=len(responses), inside=sum(_int(r.get("inside")) or 0 for r in responses),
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
    kills = [r["churn"]["kill_p2_seconds"] for r in runs
             if r["done"] and r["churn"].get("kill_p2_seconds") is not None]
    return dict(runs=len(runs), phases=phases, wipes_elsewhere=sum(r["wipes_elsewhere"] for r in runs),
                deaths_elsewhere=sum(r["deaths_elsewhere"] for r in runs),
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
    """The gate's churn lines, on the treatment runs (the control does not space)."""
    judged = 0
    for r in runs:
        if r["side"] != "treatment":
            continue
        where = f"pair {r['pair']} {r['side']}"
        seconds, rate = r["churn"].get("p2_seconds"), r["churn"].get("p2_per_bot_min")
        cut, moves = r["churn"].get("p2_cut"), r["churn"].get("p2_moves")
        if seconds is None or rate is None:
            # Unread churn is no evidence of the per-run line; only a phase two under the floor is exempt.
            lasted = r.get("phase_two_s") or 0
            if lasted >= PHASE_TWO_FLOOR_S:
                misses.append(f"{where}: no phase-two churn read from its off lines, though her phase two lasted "
                              f"{lasted:g} s (hold)")
            else:
                notes.append(f"{where}: no phase-two churn and a phase two under {PHASE_TWO_FLOOR_S} s: skipped by "
                             "the churn lines")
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
        misses.append(f"no treatment run's phase two lasted {PHASE_TWO_FLOOR_S} s or more: the churn is unread")


def verdict(runs, *, error=None, stopped=None):
    """The A/B's decision over measured runs (each with `pair` and `side`): invalid (the receipts are not one build or
    the A/B failed), not_exercised (fewer than MIN_PAIRS complete pairs, or the wrapper `stopped` early, its reason in
    a note), kill, hold or keep."""
    plumbing, pair_problems, kill, misses, notes = [], [], [], [], []
    measured = dict(runs=len(runs))
    if stopped:
        notes.append(f"stopped: {stopped}")

    def result(decision):
        problems = ([f"plumbing: {p}" for p in plumbing + pair_problems] + [f"kill: {k}" for k in kill]
                    + [f"miss: {m}" for m in misses])
        return dict(ok=decision == "keep", decision=decision, kill=decision == "kill", problems=problems,
                    plumbing_problems=plumbing + pair_problems, kill_reasons=list(kill), misses=list(misses),
                    notes=notes, measured=measured)

    if error:
        plumbing.append(f"A/B error: {error}")
    if len({json.dumps(r["source"], sort_keys=True) for r in runs if r.get("source")}) > 1:
        plumbing.append("the receipts did not all measure the same candidate build (revisions, worldserver, or a "
                        "staged config other than mod_leeroy.conf)")
    # mod_leeroy.conf holds the A/B switches: the wrapper's fingerprints mask them; receipts made another way carry
    # only the whole file's, so those are compared within each arm.
    if runs and all(r.get("leeroy_masked") for r in runs):
        if len({r["leeroy_masked"] for r in runs}) > 1:
            plumbing.append("mod_leeroy.conf differs beyond the A/B switches between runs")
    elif any(r.get("leeroy_conf") for r in runs):
        notes.append("mod_leeroy.conf compared within each arm only: the receipts carry no fingerprint with the A/B "
                     "switches masked")
        for side in ARMS:
            if len({r["leeroy_conf"] for r in runs if r.get("side") == side and r.get("leeroy_conf")}) > 1:
                plumbing.append(f"the {side} runs' mod_leeroy.conf differ")
    if len({r["checkpoint"] for r in runs if r.get("checkpoint")}) > 1:
        plumbing.append("the receipts did not all restore the same fixture checkpoint")
    for r in runs:
        pair_problems += [f"pair {r['pair']} {r.get('side') or 'unknown arm'}: {p}" for p in r["plumbing"]]
        notes += [f"pair {r['pair']} {r.get('side') or 'unknown arm'}: {n}" for n in r["notes"]]
    complete, first = [], None
    for pair in sorted({r["pair"] for r in runs}):
        members = [r for r in runs if r["pair"] == pair]
        sides = [r.get("side") for r in members]
        wrong = []
        if sorted(s or "" for s in sides) != sorted(ARMS):
            wrong.append(f"pair {pair} is not one control and one treatment run "
                         f"({', '.join(s or 'unknown' for s in sides)})")
        else:
            if first is not None and sides[0] == first:
                wrong.append(f"pair {pair} ran the {sides[0]} first, as the pair before it did: pairs alternate "
                             "their order")
            # Only a well-formed pair sets the order the next one alternates from.
            first = sides[0]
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
    measured["per_run"] = [dict(pair=r["pair"], side=r["side"], out=r["out"], done=r["done"], phases=r["phases"],
                                churn=r["churn"], pulls=r["pulls"], wipes_elsewhere=r["wipes_elsewhere"],
                                deaths_elsewhere=r["deaths_elsewhere"]) for r in judged]
    _hit_lines(measured, kill, misses)
    control, treatment = measured["control"], measured["treatment"]
    for what in ("deaths", "wipes"):
        for phase in PHASES:
            c, t = control["phases"][phase][what], treatment["phases"][phase][what]
            if t > c:
                kill.append(f"{what} rose in {NAMES[phase]}: treatment {t}, control {c}")
    # StopCasts acts on every ground mechanic on the route, so a wipe it causes at Marrowgar must reach a line too.
    c, t = control["wipes_elsewhere"], treatment["wipes_elsewhere"]
    if t > c:
        kill.append(f"wipes elsewhere than her pulls rose: treatment {t}, control {c}")
    c, t = control["p2_median_s"], treatment["p2_median_s"]
    if c is None or t is None:
        misses.append("a side has no run that killed her: the phase-two kill time cannot be compared")
    elif 100 * t > (100 + KILL_TIME_PERCENT) * c:
        kill.append(f"the treatment's median phase-two kill time {t:g} s is more than {KILL_TIME_PERCENT}% longer "
                    f"than the control's {c:g} s")
    _churn_lines(judged, kill, misses, notes)
    if len(complete) < MIN_PAIRS or stopped:
        if kill or misses:
            why = f"the A/B stopped early ({stopped})" if stopped else f"fewer than {MIN_PAIRS} complete pairs"
            notes.append(f"set aside on {why} ({len(complete)} complete): " + "; ".join(kill + misses))
        kill.clear()
        misses.clear()
        return result("not_exercised")
    if kill:
        return result("kill")
    return result("hold" if misses else "keep")


def judge(receipts, *, out=None, error=None):
    """Judge icc-deathwhisper receipts given in run order, two to a pair; each run's arm comes from its `on` lines.
    With `out`, the report is also written there (report.json)."""
    runs = [dict(measure_run(path), pair=i // 2 + 1) for i, path in enumerate(receipts)]
    # A receipt counts once: the same folder (resolved) or run token again is plumbing, before any pair is counted.
    seen = {}
    for number, (path, record) in enumerate(zip(receipts, runs), start=1):
        keys = [("folder", str(Path(path).resolve()))] + ([("run token", record["token"])] if record["token"] else [])
        first = next(((key[0], seen[key]) for key in keys if key in seen), None)
        if first:
            record["plumbing"].append(f"the same run as receipt {first[1]} (its {first[0]}): a receipt counts once")
        else:
            seen.update({key: number for key in keys})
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


def connected_players(layout):
    """The live realm's connected players, from the live install's own `scripts/ac-soap.py "server info"` (the
    layout's `production.install_root`); None when it gives no answer."""
    script = Path(layout.production["install_root"]) / "scripts" / "ac-soap.py"
    try:
        done = subprocess.run([sys.executable, str(script), "server info"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    found = PLAYERS.search(done.stdout or "")
    return int(found.group(1)) if found else None


def owner_offline(layout, log=print):
    """None when the live realm reads 0 players; else why the A/B stops. No answer is asked again every
    GUARD_RETRY_S for up to GUARD_WAIT_S."""
    started = _now()
    while True:
        players = connected_players(layout)
        if players == 0:
            return None
        if players is not None:
            return "owner online"
        if _now() - started >= GUARD_WAIT_S:
            return f"the live realm did not answer for {GUARD_WAIT_S // 60} min"
        log(f"Deathwhisper A/B: the live realm gave no player count; asking again in {GUARD_RETRY_S} s")
        _sleep(GUARD_RETRY_S)


def run(layout, *, pairs=MIN_PAIRS, log=print):
    """Run the pairs on a stopped dojo realm, then judge them. The switches are written only while the realm is
    stopped; a run the realm did not stop from ends the A/B and leaves the conf as that run's. Before each boot the
    live realm must read 0 players (owner_offline); else the A/B stops there, restores the conf and is
    not_exercised."""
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
            if stopped := owner_offline(layout, log):
                report["stopped"] = stopped
                log(f"Deathwhisper A/B: stopped before pair {pair} {side}: {stopped}")
                break
            offline._set(layout, LEEROY_CONF, SIDES[side])
            if any(read_conf(path).get(k) != v for k, v in SIDES[side].items()):
                raise LayoutError(f"the {side}'s switches did not take in the dojo's {LEEROY_CONF}")
            staged = dict(sha256=raids.fingerprint(path), masked=masked_fingerprint(path))
            log(f"Deathwhisper A/B: pair {pair}/{pairs}, {side}")
            child = offline.run(layout, target=TARGET, log=log)
            report["runs"].append(dict(pair=pair, side=side, out=child.get("out"), child_ok=child.get("ok")))
            measured.append(dict(measure_run(child.get("out"), side=side, staged=staged), pair=pair))
            if child.get("stopped") is not True or child.get("error"):
                break  # the realm is not known to be clean
    except (world.WorldError, RaError, mysql.MysqlError, subprocess.SubprocessError, OSError, ValueError, LayoutError,
            conf.ConfError) as error:
        report["error"] = f"{type(error).__name__}: {error}"
    finally:
        try:
            if world.running(layout):
                report["restore_error"] = "the realm is still running: the switches were left as the last run's"
            else:
                offline._set(layout, LEEROY_CONF, {key: priors[key] for key in KEYS})
        except (world.WorldError, OSError, ValueError, conf.ConfError) as error:
            report["restore_error"] = str(error)
        failure = "; ".join(report[k] for k in ("error", "restore_error") if k in report) or None
        if len(measured) < 2 * pairs and not failure and not report.get("stopped"):
            failure = f"only {len(measured)} of {2 * pairs} runs ran"
        report["measured_runs"] = measured
        report.update(verdict(measured, error=failure, stopped=report.get("stopped")))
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

    def total(side, what):
        return sum(((m.get(side) or {}).get("phases") or {}).get(p, {}).get(what, 0) for p in PHASES)
    phases = "; ".join(f"{NAMES[p]} control {rate('control', p)}, treatment {rate('treatment', p)} (cut {cut(p)})"
                       for p in PHASES)
    deaths = "/".join(str(total(s, "deaths")) for s in ARMS)
    wipes = "/".join(str(total(s, "wipes")) for s in ARMS)
    return (f"Deathwhisper A/B (#606): {report.get('decision')}; Death and Decay hits per member per cast: {phases} "
            f"(keep at {HIT_CUT_PERCENT}% fewer in both); deaths control/treatment {deaths}; wipes {wipes}; "
            f"{m.get('complete_pairs', 0)} complete pairs ({report.get('out') or 'receipts'})")
