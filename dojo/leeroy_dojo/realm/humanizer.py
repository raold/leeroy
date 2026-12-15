"""Paired A/B runs of mod-leeroy's humanizer (`Leeroy.Humanizer.*`, #597) on the dojo's own cases, and their judge.

Each pair runs one case twice on one candidate build, one fixture checkpoint and a fresh world each time:
- control: `Leeroy.Humanizer.Enable = 0` with `.Measure = 1`, so the minute's counters still run;
- treatment: `Enable = 1`.
The knobs (`.Space`, `.Delay`, `.Facing`) are written 1 on both sides; the only difference is the master switch. The
members' humanizer streams are seeded from their guids (`Humanizer::MemberSeed`), and the checkpoint restores the same
characters, so both sides draw from the same seeds. Pairs alternate their order (control first, then treatment
first), so drift across the window does not land on one side.

The switch is written into the dojo realm's own runtime `mod_leeroy.conf` while the realm is stopped: every run boots
its own world from the restored checkpoint, so `.reload config` has nothing to flip. Every `humanizer_minute` line
then states the switch the world ran with (`on=`), and the judge checks it.

The judge applies the prototype's kill criteria (PR #597, humanizer-fit.md 3.4) and its success measures. Plumbing
(nothing comparable was measured) is kept apart from behaviour (what the humanizer did).

`poison-clouds` is the urgent case: Grobbulus's poison cloud set under every member of the owner's party, round after
round (poison.py `clouds`). It is a static ground zone with no landing deadline, where the hazard exit waits the urgent
delay. The humanizer's purpose there is a human-paced reaction, so the treatment takes more hits than the superhuman
control by design, and the enable flip is judged on an absolute human band instead of a hits ratio near 1: no death,
the members' median reaction (poison to their first move out of the cloud, as his dodge is timed) within
CLOUDS_MEDIAN_MS and their p90 within CLOUDS_P90_MS, their median exit within CLOUDS_EXIT_TOLERANCE_MS of the
control's, the hits within
CLOUDS_HIT_BUDGET x the control's (the stated cost of reacting like a person), and the world-thread budget. Every
treatment run must have exercised the path (URGENT_MIN_WAITS waited and URGENT_MIN_MEMBERS members a cloud began with
inside it), else the decision is `not_exercised`; a control run that failed its own case makes it `control_failed`,
ahead of the kills that compare against it (hits, exit) but after the absolute ones (a death, the band, the cost).

`poison-follow` is the follow case: the owner walks his party through Patchwerk's room a leg at a time, away from every
hazard (poison.py `follow`), so H2's follow delay acts on stock follow under him. A start is timed from his first step
to the member's first move. Its lines (PM, pre-registered 2026-12-15, before any run) read the starts, the minute lines'
follow delays and their mean draw; the shared hits, deaths and cost lines stand, and stacking, herd and facing are
reported, not judged (his legs are not a fight). The order is the clouds case's: absolute kills, control_failed,
relative kills, not_exercised, then hold or keep (_follow_verdict).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import subprocess
import time
import uuid

from . import conf, mysql, offline, poison, world
from .layout import LayoutError, read_conf
from .ra import RaError

LEEROY_CONF = "modules/mod_leeroy.conf"
KEYS = ("Leeroy.Humanizer.Enable", "Leeroy.Humanizer.Space", "Leeroy.Humanizer.Delay", "Leeroy.Humanizer.Facing",
        "Leeroy.Humanizer.Measure")
SIDES = {"control": dict(zip(KEYS, ("0", "1", "1", "1", "1"))),
         "treatment": dict(zip(KEYS, ("1", "1", "1", "1", "1")))}
# toc-slime-pools is primary (the pools tick, so a slow exit costs hits); Living Poison's control had none in 14 runs.
# Either can have a zero baseline, which the floor below covers.
CASES = ("toc-slime-pools", "poison-cross", "poison-clouds", "poison-follow")
# The cases whose party is the owner's online group, so the humanizer's world pass samples it on both sides.
OWNER_CASES = ("poison-cross", "poison-clouds", "poison-follow")
# poison-clouds: the urgent path counts as exercised only when EVERY treatment run waited this many urgent delays (its
# own minute lines' urgent_delays; one run gives about 72) and had this many members a cloud began with inside it.
URGENT_MIN_WAITS = 30
URGENT_MIN_MEMBERS = 8
# poison-follow (PM, pre-registered 2026-12-15). Exercised only when EVERY treatment run drew FOLLOW_MIN_DELAYS follow
# delays (its own minute lines; 8 legs of 9 members give up to 72) and timed FOLLOW_MIN_STARTS starts from rest over
# FOLLOW_MIN_MEMBERS members. K1: the mean draw (follow_ms / follow_delays, pooled over the treatment) within
# FOLLOW_DRAW_BAND_MS, the normal class's mean 1.5 s (mu 0.5 + tau 1.0), judged over FOLLOW_MIN_DRAWS draws. K2: at most
# FOLLOW_LATE_SHARE of the treatment's timed starts past FOLLOW_CLAMP_MS (the class's clamp) + the control's p90 start +
# one world tick, a hold that did not release; never-moved starts count as past it, and one start alone never kills.
# K3: the never-moved share (poison.FOLLOW_STILL_SHARE) against a control that met it. Keep: the treatment's median
# start less the control's within FOLLOW_SHIFT_BAND_MS (the draw's median, about 1.2 s, give or take 0.4).
FOLLOW_MIN_DELAYS = 30
FOLLOW_MIN_STARTS = 30
FOLLOW_MIN_MEMBERS = 8
FOLLOW_MIN_DRAWS = 100
FOLLOW_DRAW_BAND_MS = (1250, 1750)
FOLLOW_CLAMP_MS = 4000
FOLLOW_LATE_SHARE = 0.01
FOLLOW_SHIFT_BAND_MS = (800, 1600)
# poison-clouds, the enable flip's human band (PM ruling R-A, 2026-12-12). The members' reaction: from a cloud's poison
# to the member's first move out of it (the fixture's MovesOut: a new spline ending outside the reach, or half a yard
# farther from the centre; a chase or a step that stays inside is not one), timed as his own dodge is (cue to first
# key or first displacement: median 1.02 s, n 8, icc-combatlog.md), a median within that plus 0.25 s and a bounded
# tail. The exit (first step out of the reach) includes the walk to the edge, so it is not the band.
CLOUDS_MEDIAN_MS = 1250
CLOUDS_P90_MS = 2000
HIS_DODGE_MEDIAN_MS = 1020
# The exit's safety line, so a delay that holds the exit itself cannot hide behind an early move: the treatment's
# median exit within this of the control's, the tolerance for one human reaction (his dodge plus a quarter second).
CLOUDS_EXIT_TOLERANCE_MS = 1250
# The receipt flags sides whose shares of exposures begun already moving out differ by more than this (the reaction
# is timed over the rest, so a large gap means the two sides' reactions are drawn from different exposures).
MOVING_SHARE_GAP = 0.20
# The fixture samples once a world tick, so the first movement is resolved to a tick. When any run's mean tick
# (observe_ms / samples) is over this, the reaction is read instead as the exit less the walk to the edge at run speed
# (the fixture's `estimates`), labelled an estimate in the receipt.
FIRST_MOVE_RESOLUTION_MS = 100
# The hits budget, the stated cost of reacting like a person. The cloud ticks once a second from a second after its
# aura, so an exposure costs one Poison hit for every whole second inside. The control steps out in about 0.85 s (the
# hazard pass's 0-0.5 s, an AI update, a 2-yard walk): a free member takes the first tick perhaps a third of the time,
# and a casting one waits out its cast in both arms. The urgent delay adds its draw (ex-Gaussian mean 0.50 s, clamped
# to 0.15-1.0 s), so a free member's step moves to about 1.35 s and takes the first tick about nine times in ten, and
# never a second one from the delay alone (its ceiling is 1 s). Per round (4 free members, 5 casting) that is about 7
# hits against 12, 1.7x; a treatment within 2.0x has paid that cost and no more. The floor keeps a near-zero control
# from making one hit a kill.
CLOUDS_HIT_BUDGET = 2.0
# An exposure with no answer (the member never stepped out, or never moved) counts in the quantiles as the cloud's
# life less its first second: it stood there at least that long.
CLOUD_STAYED_MS = poison.STAYED_MS
CLOUD_MEMBERS = 9
MIN_PAIRS = 3
MAX_PAIRS = 20
SLIME_MEMBERS = 10
# Kill: hits per member-minute above max(1.5 x control, control + 0.1), the PR's rule, which is "+50%" whenever the
# control has 0.2 or more and keeps a zero baseline from turning one hit into a kill.
HIT_RISE, HIT_FLOOR = 1.5, 0.1
# Kill: the humanizer's added AI time, treatment minus control, in pmon microseconds per bot AI update.
PMON_KILL_US = 20.0
# Kill: the humanizer's own world-thread time (`world_us`: its 4 Hz pass and the hazard and mechanic jobs' held-cast
# scans, which pmon never times), over the bots' AI updates pmon counted in the same run: the same 20 us per bot
# per update. The minute lines span the whole run and pmon's sample only the job, so the figure errs high.
WORLD_KILL_US = 20.0
# Keep (humanizer-fit.md 3.4): hits within +20% of control, exact-spot share under 2%, herd within 1.5x chance and
# standing facing turns in 10-18% of standing seconds (his own 14.5%).
HIT_KEEP = 1.2
EXACT_KEEP = 0.02
HERD_KEEP = 1.5
FACING_BAND = (0.10, 0.18)
HIS_FACING = 0.145
MINUTE_FIELDS = ("on", "space", "delay", "facing", "members", "samples", "within1", "exact", "moving", "standing",
                 "defined", "starts", "herd_milli", "facing_turns", "nudges", "in_hazard", "urgent_delays",
                 "urgent_skipped", "urgent_ms", "cast_interrupts", "follow_delays", "follow_ms", "spaced", "rotated",
                 "crowded", "world_us", "window_ms", "urgent_absorbed")
SUMMED = MINUTE_FIELDS[5:]
KEY_VALUE = re.compile(r"(\w+)=(\S+)")
OFFLINE_ENDED = {"tearing_down"}


def _int(value):
    return value if type(value) is int and value >= 0 else None


def _ratio(a, b):
    return a / b if b else None


def order(pair):
    """Odd pairs run the control first, even pairs the treatment first."""
    return ("control", "treatment") if pair % 2 else ("treatment", "control")


def minute_summary(text):
    """mod-leeroy's own `humanizer_minute` lines in one run's Server.log: the switches each line reports and its
    counters summed. A line cut short is counted as torn, never read; `humanizer_invalid` warnings are counted."""
    summary = dict(lines=0, torn=0, invalid_switches=0, on=[], knobs=[], members_max=0, totals={k: 0 for k in SUMMED})
    on, knobs = set(), set()
    for raw in text.splitlines():
        if "humanizer_invalid" in raw:
            summary["invalid_switches"] += 1
            continue
        at = raw.find("humanizer_minute ")
        if at < 0:
            continue
        fields = dict(KEY_VALUE.findall(raw[at:]))
        try:
            line = {key: int(fields[key]) for key in MINUTE_FIELDS}
        except (KeyError, ValueError):
            summary["torn"] += 1
            continue
        if any(value < 0 for value in line.values()):
            summary["torn"] += 1
            continue
        summary["lines"] += 1
        on.add(line["on"])
        knobs.add((line["space"], line["delay"], line["facing"]))
        summary["members_max"] = max(summary["members_max"], line["members"])
        for key in SUMMED:
            summary["totals"][key] += line[key]
    summary["on"], summary["knobs"] = sorted(on), [list(k) for k in sorted(knobs)]
    return summary


def _pmon_updates(stats):
    """(microseconds, count) of the "Total" metric's `PlayerbotAI::UpdateAIInternal <map>` rows in a
    `pmon_total.json`; None when the sample is not an enabled monitor's or holds no update."""
    if not isinstance(stats, dict) or stats.get("enabled") is not True or stats.get("timeUnit") != "microseconds":
        return None
    total = count = 0
    for metric in stats.get("metrics") or []:
        if not isinstance(metric, dict) or metric.get("type") != "Total":
            continue
        for row in metric.get("rows") or []:
            if (isinstance(row, dict) and isinstance(row.get("name"), str)
                    and row["name"].startswith("PlayerbotAI::UpdateAIInternal")
                    and _int(row.get("totalTime")) is not None and _int(row.get("count")) is not None):
                total += row["totalTime"]
                count += row["count"]
    return (total, count) if count else None


def pmon_per_update(stats):
    """Microseconds per bot AI update in a `pmon_total.json`: the update rows' time over their count."""
    updates = _pmon_updates(stats)
    return updates[0] / updates[1] if updates else None


def pmon_update_count(stats):
    """How many bot AI updates the sample counted: what the humanizer's world-thread time is spread over."""
    updates = _pmon_updates(stats)
    return updates[1] if updates else None


def slime_measures(rows):
    """One toc-slime-pools run from its trace (`observations.jsonl`, about one row a second): the final slime counters,
    the time with a live pool (one cast within 1.5 s, the fixture's own rule) while the job ran, and the members who
    died (alive -> dead while the job was active, slots 1-10)."""
    plumbing = []
    rows = [r for r in rows if isinstance(r, dict)]
    last = next((r["slime"] for r in reversed(rows) if isinstance(r.get("slime"), dict)), None)
    if last is None:
        return dict(plumbing=["the run kept no slime observation"], hits=None, late_hits=None, member_minutes=None,
                    deaths=None, wipes=None)
    counts = {k: _int(last.get(k)) for k in ("hits", "late_hits", "unknown_hits", "max_gap_ms")}
    if any(v is None for v in counts.values()):
        plumbing.append("invalid slime counters")
    else:
        if counts["unknown_hits"]:
            plumbing.append("a slime hit came from a pool whose cast was never seen")
        if not 0 < counts["max_gap_ms"] <= 200:
            plumbing.append("the slime sampling had a gap over 200 ms or never ran")
    if last.get("mechanics_enabled") is not True:
        plumbing.append("the mechanic responder was off")
    if not any(isinstance(p, dict) and _int(p.get("casts")) for p in last.get("pools") or []):
        plumbing.append("no Slime Pool was ever cast")
    exposure_ms, alive, deaths, wipes = 0.0, {}, 0, 0
    for a, b in zip(rows, rows[1:]):
        native = a.get("native") if isinstance(a.get("native"), dict) else {}
        pools = (a.get("slime") or {}).get("pools") if isinstance(a.get("slime"), dict) else None
        live = any(isinstance(p, dict) and _int(p.get("casts")) and _int(p.get("last_ms")) is not None
                   and p["last_ms"] <= 1500 for p in pools or [])
        if (native.get("stage") == "running" and live and isinstance(a.get("observed_at"), (int, float))
                and isinstance(b.get("observed_at"), (int, float)) and b["observed_at"] > a["observed_at"]):
            exposure_ms += (b["observed_at"] - a["observed_at"]) * 1000
    for r in rows:
        native = r.get("native") if isinstance(r.get("native"), dict) else {}
        if native.get("active") is not True or native.get("stage") in OFFLINE_ENDED:
            continue
        wipes = max(wipes, _int((native.get("event") or {}).get("wipes")) or 0)
        for body in r.get("bodies") or []:
            if isinstance(body, dict) and body.get("slot") in range(1, 11) and type(body.get("alive")) is bool:
                if alive.get(body["slot"], True) and not body["alive"]:
                    deaths += 1
                alive[body["slot"]] = body["alive"]
    if exposure_ms <= 0:
        plumbing.append("no live Slime Pool was observed while the job ran")
    return dict(plumbing=plumbing, hits=counts["hits"], late_hits=counts["late_hits"],
                member_minutes=SLIME_MEMBERS * exposure_ms / 60000 if exposure_ms > 0 else None,
                deaths=deaths, wipes=wipes)


def poison_measures(child):
    """One Living Poison crossing from its own receipt: the hits either count saw (the native fixture's and
    mod-leeroy's `living_poison_minute`), the members' observed minutes, every death during observation, and the
    case's own crossing rules (`outcome`): the party walked the lanes to their end and every living member got there
    within the window after the leader (poison.verdict's cross rules; hits and deaths are judged by the A/B itself)."""
    o = child.get("observation") if isinstance(child.get("observation"), dict) else {}
    counts = child.get("log_counts") if isinstance(child.get("log_counts"), dict) else {}
    plumbing = list(child.get("plumbing_problems") or [])
    for key in ("verdict_error", "restore_error"):
        if child.get(key):
            plumbing.append(f"{key}: {child[key]}")
    native, logged = _int(o.get("poison_hit_events")), _int(counts.get("hit_events"))
    observe = _int(o.get("observe_ms"))
    members = o.get("members") if isinstance(o.get("members"), list) else None
    deaths = o.get("deaths") if isinstance(o.get("deaths"), list) else None
    if native is None or logged is None or not observe or not members or deaths is None:
        plumbing.append("no hit, time or death receipt")
        return dict(plumbing=plumbing, hits=None, member_minutes=None, deaths=None, outcome=[])
    outcome = []
    if o.get("crossed") is not True:
        outcome.append("the party never walked the lane to its end")
    elif any(not isinstance(m, dict) or (m.get("dead_at_end") is not True
             and not poison.finished_in_window(m.get("crossed_ms"), o.get("cross_ms"))) for m in members):
        outcome.append(f"a member did not reach the lanes' end within {poison.CROSS_WINDOW_MS // 1000} s of the leader")
    return dict(plumbing=plumbing, hits=max(native, logged), member_minutes=len(members) * observe / 60000,
                deaths=len(deaths), outcome=outcome)


def clouds_measures(child):
    """One clouds run from its own receipt: the cloud's poison hits over the members' observed minutes, every death,
    its exposures and time inside, the members it put in a cloud, and the case's own rule (`outcome`: every exposure
    answered, poison.py's)."""
    o = child.get("observation") if isinstance(child.get("observation"), dict) else {}
    plumbing = list(child.get("plumbing_problems") or [])
    for key in ("verdict_error", "restore_error"):
        if child.get(key):
            plumbing.append(f"{key}: {child[key]}")
    clouds = o.get("clouds")
    observe = _int(o.get("observe_ms"))
    deaths = o.get("deaths") if isinstance(o.get("deaths"), list) else None
    if not poison.clouds_valid(clouds) or not observe or deaths is None:
        plumbing.append("no cloud, time or death receipt")
        return dict(plumbing=plumbing, hits=None, member_minutes=None, deaths=None, outcome=[], exposures=None,
                    inside_ms=None, exposed_members=None)
    summary = poison.clouds_summary(clouds)
    outcome = []
    if summary["exposures"] and summary["stayed"] / summary["exposures"] > poison.CLOUD_STAYED_SHARE:
        outcome.append(f"members stayed in a cloud until it went in {summary['stayed']} of {summary['exposures']} "
                       f"exposures (over {poison.CLOUD_STAYED_SHARE:.0%})")
    # Per member by guid, each with no answer at CLOUD_STAYED_MS: its time inside, exposures, exits (`answers`),
    # first movements (`moves`, over the exposures it began standing still) and exit-based estimates (`estimates`).
    per_member = {m["guid"]: dict(inside_ms=m["inside_ms"], exposures=m["answered"] + m["stayed"] + m["died"],
                                  answers=list(m["answers"]) + [CLOUD_STAYED_MS] * m["stayed"],
                                  moves=list(m["moves"]) + [CLOUD_STAYED_MS] * m["still"],
                                  estimates=list(m["estimates"])
                                  + [CLOUD_STAYED_MS] * (m["moved"] + m["still"] - len(m["estimates"])))
                  for m in clouds["members"]}
    samples = _int(o.get("samples"))
    return dict(plumbing=plumbing, hits=clouds["hits"], member_minutes=CLOUD_MEMBERS * observe / 60000,
                deaths=len(deaths), outcome=outcome, exposures=summary["exposures"],
                inside_ms=sum(m["inside_ms"] for m in clouds["members"]), exposed_members=summary["exposed_members"],
                answers=[a for m in clouds["members"] for a in m["answers"]], stayed=summary["stayed"],
                moves=[a for m in per_member.values() for a in m["moves"]],
                estimates=[a for m in per_member.values() for a in m["estimates"]],
                moving_at_start=summary["moving_at_start"], tick_ms=observe / samples if samples else None,
                entries=sum(m["entries"] for m in clouds["members"]), answer_ms=summary["answer_ms"],
                combat_share=summary["combat_share"], dummy_share=summary["dummy_share"], cloud_members=per_member)


def follow_measures(child):
    """One follow run from its own receipt: the native fixture's Living Poison hits (none are expected away from the
    lanes) over the members' observed minutes, every death, its first moves, its starts by how they ended, how many
    members had a timed start, its legs and their full windows, its mean world tick, and the case's own rule
    (`outcome`, poison.py's; the A/B reads that share through K3 only)."""
    o = child.get("observation") if isinstance(child.get("observation"), dict) else {}
    plumbing = list(child.get("plumbing_problems") or [])
    for key in ("verdict_error", "restore_error"):
        if child.get(key):
            plumbing.append(f"{key}: {child[key]}")
    follow = o.get("follow")
    observe, hits = _int(o.get("observe_ms")), _int(o.get("poison_hit_events"))
    deaths = o.get("deaths") if isinstance(o.get("deaths"), list) else None
    if not poison.follow_valid(follow) or not observe or hits is None or deaths is None:
        plumbing.append("no follow, time, hit or death receipt")
        return dict(plumbing=plumbing, hits=None, member_minutes=None, deaths=None, outcome=[], follow_moves=None)
    samples = _int(o.get("samples"))
    tick = observe / samples if samples else None
    summary = poison.follow_summary(follow, tick)
    return dict(plumbing=plumbing, hits=hits, member_minutes=CLOUD_MEMBERS * observe / 60000, deaths=len(deaths),
                outcome=poison.follow_outcome(summary), follow_moves=summary["moves"], follow_still=summary["still"],
                follow_moving=summary["moving"], follow_timed=summary["timed"],
                follow_members_timed=sum(1 for m in follow["members"] if m["moved"] + m["still"]),
                follow_legs=summary["legs"], follow_windows=summary["leg_window_ms"], tick_ms=tick)


def _read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None


def summarise(case, side, pair, child):
    """One child run as the judge reads it: its infrastructure, its receipts and its humanizer and pmon evidence."""
    out = Path(child["out"]) if isinstance(child.get("out"), str) else None
    record = dict(pair=pair, side=side, out=child.get("out"), child_ok=child.get("ok") is True,
                  stopped=child.get("stopped") is True, error=child.get("error"),
                  checkpoint=child.get("fixture_checkpoint_sha256"),
                  source={k: (child.get("source") or {}).get(k) for k in ("revisions", "worldserver_sha256")}
                  if isinstance(child.get("source"), dict) else None,
                  plumbing=[], humanizer=None, pmon_us=None, pmon_updates=None, world_us=None)
    if child.get("error"):
        record["plumbing"].append(f"run error: {child['error']}")
    if child.get("shutdown_error"):
        record["plumbing"].append(f"shutdown error: {child['shutdown_error']}")
    if not record["stopped"]:
        record["plumbing"].append("the realm did not stop")
    try:
        if case == "poison-cross":
            measures = poison_measures(child)
        elif case == "poison-clouds":
            measures = clouds_measures(child)
        elif case == "poison-follow":
            measures = follow_measures(child)
        else:
            if child.get("cleanup") is not True:
                record["plumbing"].append("the offline job's cleanup was not proved")
            text = _read(out / "observations.jsonl") if out else None
            rows = [json.loads(line) for line in text.splitlines() if line.strip()] if text else []
            measures = slime_measures(rows)
            record["gate_failure"] = child.get("gate_failure")
            record["reached"] = child.get("reached") is True
            # The case's own gate (an entry, an escape, a pool grown and 3 s all outside). A run stopped for a late
            # or unknown hit is judged by the hits and the plumbing instead.
            measures["outcome"] = [] if record["reached"] or record["gate_failure"] or child.get("error") else [
                "the raid never met the Slime Pool gate (an entry, an escape and 3 s all outside)"]
        record["plumbing"] += measures.pop("plumbing")
        record.update(measures)
        log = _read(out / "Server.log") if out else None
        if log is None:
            record["plumbing"].append("the run kept no Server.log")
        else:
            record["humanizer"] = minute_summary(log)
            record["world_us"] = record["humanizer"]["totals"]["world_us"]
        stats = json.loads(_read(out / child.get("performance_file", "pmon_total.json")) or "null") if out else None
        record["pmon_us"] = pmon_per_update(stats)
        record["pmon_updates"] = pmon_update_count(stats)
    except (OSError, ValueError) as error:
        record["plumbing"].append(f"unreadable run evidence: {error}")
    if record["pmon_us"] is None:
        record["plumbing"].append("no pmon sample of the bots' AI updates")
    return record


def _pooled(runs, key):
    values = [r.get(key) for r in runs]
    return sum(values) if values and all(isinstance(v, (int, float)) for v in values) else None


def _world_per_update(world_us, updates):
    """The humanizer's world-thread microseconds spread over the bots' AI updates; None without both."""
    return world_us / updates if isinstance(world_us, (int, float)) and isinstance(updates, int) and updates else None


def _stacking(runs):
    """The pooled minute counters of one side, as shares (the play panel's definitions)."""
    totals = {k: sum(((r.get("humanizer") or {}).get("totals") or {}).get(k, 0) for r in runs) for k in SUMMED}
    observed = _ratio(totals["herd_milli"] / 1000, totals["starts"])
    chance = _ratio(totals["starts"], totals["defined"])
    return dict(samples=totals["samples"], within1=_ratio(totals["within1"], totals["samples"]),
                exact=_ratio(totals["exact"], totals["samples"]),
                herd_ratio=observed / chance if observed is not None and chance else None,
                facing=_ratio(totals["facing_turns"], totals["standing"]),
                in_hazard=_ratio(totals["in_hazard"], totals["samples"]),
                acted={k: totals[k] for k in ("nudges", "urgent_delays", "urgent_skipped", "urgent_ms",
                                              "cast_interrupts", "follow_delays", "follow_ms", "spaced", "rotated",
                                              "crowded", "urgent_absorbed")})


def verdict(case, runs, *, pairs, error=None):
    """The A/B's verdict. Plumbing: the pairs are incomplete, not comparable or their evidence is missing, so nothing
    is judged. Behaviour: a kill criterion tripped (`kill`), or a success target was missed (`hold`); `keep` only
    when neither."""
    plumbing, kill, misses, notes = [], [], [], []
    runs = [r for r in runs if isinstance(r, dict)]
    sides = {side: [r for r in runs if r.get("side") == side] for side in SIDES}
    measured = dict(case=case, pairs=pairs, runs=len(runs))

    def result(decision):
        behavior = [f"kill: {k}" for k in kill] + [f"miss: {m}" for m in misses]
        return dict(ok=decision == "keep", decision=decision, kill=bool(kill) and not plumbing,
                    problems=plumbing + behavior, plumbing_problems=plumbing, behavior_problems=behavior,
                    kill_reasons=list(kill), misses=list(misses), notes=notes, measured=measured)

    if error:
        plumbing.append(f"A/B error: {error}")
    if pairs < MIN_PAIRS:
        plumbing.append(f"{pairs} pairs is a sample, never a receipt: {MIN_PAIRS} or more are needed")
    complete = sum(1 for p in range(1, pairs + 1) if all(any(r.get("pair") == p for r in sides[s]) for s in SIDES))
    measured["complete_pairs"] = complete
    if complete < pairs:
        plumbing.append(f"only {complete} of {pairs} pairs completed")
    for r in runs:
        plumbing += [f"pair {r.get('pair')} {r.get('side')}: {p}" for p in r.get("plumbing") or []]
    if len({json.dumps(r.get("source"), sort_keys=True) for r in runs}) > 1 or any(not r.get("source") for r in runs):
        plumbing.append("the runs did not all measure the same candidate build")
    if len({r.get("checkpoint") for r in runs}) > 1 or any(not r.get("checkpoint") for r in runs):
        plumbing.append("the runs did not all restore the same fixture checkpoint")
    for side, want in (("control", 0), ("treatment", 1)):
        for r in sides[side]:
            h = r.get("humanizer")
            if not isinstance(h, dict):
                continue
            where = f"pair {r.get('pair')} {side}"
            if h["invalid_switches"]:
                plumbing.append(f"{where}: mod-leeroy read a humanizer switch as invalid")
            if h["torn"]:
                plumbing.append(f"{where}: {h['torn']} humanizer_minute lines were cut short")
            if h["on"] and h["on"] != [want]:
                plumbing.append(f"{where}: a humanizer_minute line says on={1 - want}, not the side's {want}")
            if side == "treatment" and h["knobs"] and h["knobs"] != [[1, 1, 1]]:
                plumbing.append(f"{where}: a knob was off in a treatment line")
            if case in OWNER_CASES and not h["totals"]["samples"]:
                plumbing.append(f"{where}: the humanizer's pass never sampled the party (Measure off, or the party "
                                "was not the owner's)")
            if case == "toc-slime-pools" and side == "treatment" and not h["lines"]:
                plumbing.append(f"{where}: no humanizer_minute: the humanizer never answered a mechanic move")
            if (side == "treatment" and r.get("pmon_us") is not None
                    and _world_per_update(r.get("world_us"), r.get("pmon_updates")) is None):
                plumbing.append(f"{where}: no world-thread time to spread over the bots' AI updates (world_us or "
                                "pmon's update count)")
    if plumbing:
        return result("invalid")

    rate = {}
    for side in SIDES:
        hits, minutes = _pooled(sides[side], "hits"), _pooled(sides[side], "member_minutes")
        rate[side] = hits / minutes if hits is not None and minutes else None
        pmon = [r["pmon_us"] for r in sides[side]]
        per_run = [dict(pair=r["pair"], out=r["out"], child_ok=r["child_ok"], pmon_us=r["pmon_us"],
                        world_us=r.get("world_us"), pmon_updates=r.get("pmon_updates"),
                        world_us_per_update=_world_per_update(r.get("world_us"), r.get("pmon_updates")),
                        **{k: r.get(k) for k in ("hits", "member_minutes", "deaths", "late_hits", "wipes")})
                   for r in sides[side]]
        world, updates = _pooled(sides[side], "world_us"), _pooled(sides[side], "pmon_updates")
        measured[side] = dict(hits=hits, member_minutes=minutes, hits_per_member_minute=rate[side],
                              deaths=_pooled(sides[side], "deaths"), pmon_us_per_update=sum(pmon) / len(pmon),
                              world_us=world, pmon_updates=updates,
                              world_us_per_update=_world_per_update(world, updates),
                              stacking=_stacking(sides[side]), runs=per_run)
    if rate["control"] is None or rate["treatment"] is None:
        plumbing.append("no exposure to compare hits over")
        return result("invalid")
    control, treatment = measured["control"], measured["treatment"]
    line = max(HIT_RISE * rate["control"], rate["control"] + HIT_FLOOR)
    measured["hit_line"] = line
    # poison-clouds' enable flip pays a stated hits cost for reacting like a person (CLOUDS_HIT_BUDGET), its own line.
    if rate["treatment"] > line and case != "poison-clouds":
        kill.append(f"hits rose to {rate['treatment']:.3f} per member-minute against the control's "
                    f"{rate['control']:.3f}, over the line {line:.3f}")
    if treatment["deaths"]:
        kill.append(f"the treatment lost {treatment['deaths']} members")
    if control["deaths"]:
        notes.append(f"the control lost {control['deaths']} members: its own baseline is not clean")
    # The case's own outcome rules: a treatment that fails them is never kept (a follow delay that leaves a member
    # behind must not pass); a control that fails them is a baseline that is not clean.
    for side in SIDES:
        failed = [f"pair {r['pair']} {side}: {o}" for r in sides[side] for o in r.get("outcome") or []]
        measured[side]["outcome_failures"] = failed
        if case == "poison-follow":
            continue  # its own rule (the never-moved share) reaches the decision through K3 only
        if side == "treatment":
            misses += failed
        else:
            notes += [f"{f}: the control failed its own case" for f in failed]
    # A whole bot AI update costs hundreds of microseconds and moves from run to run by more than the line, so the cost
    # kills only when the treatment is dearer in every pair as well; a mean over the line that the pairs disagree on is
    # a miss to look at, never a pass.
    deltas = [next(r["pmon_us"] for r in sides["treatment"] if r["pair"] == p)
              - next(r["pmon_us"] for r in sides["control"] if r["pair"] == p) for p in range(1, pairs + 1)]
    delta = sum(deltas) / len(deltas)
    measured["pmon_delta_us"], measured["pmon_pair_deltas_us"] = delta, deltas
    if delta > PMON_KILL_US and all(d > 0 for d in deltas):
        kill.append(f"the bots' AI updates cost {delta:.1f} us more with the humanizer on, over {PMON_KILL_US:.0f} us, "
                    "and more in every pair")
    elif delta > PMON_KILL_US:
        misses.append(f"cost: {delta:.1f} us more per AI update on average, over {PMON_KILL_US:.0f} us, but the pairs "
                      f"disagree ({', '.join(f'{d:+.1f}' for d in deltas)}): run more pairs")
    # The world-thread cost pmon never sees: the treatment's own `world_us`, spread over its bots' AI updates. A whole
    # run's world time is measured directly (no noisy update to subtract), so the pooled figure judges; a pair over
    # the line with the pool under it is a miss to look at.
    world_pairs = [next(r["world_us_per_update"] for r in treatment["runs"] if r["pair"] == p)
                   for p in range(1, pairs + 1)]
    measured["world_pair_us"] = world_pairs
    world = treatment["world_us_per_update"]
    if world > WORLD_KILL_US:
        kill.append(f"the humanizer's world-thread work cost {world:.1f} us per bot AI update, over "
                    f"{WORLD_KILL_US:.0f} us")
    elif any(v > WORLD_KILL_US for v in world_pairs):
        misses.append(f"world cost: {world:.1f} us per bot AI update pooled, but a pair is over {WORLD_KILL_US:.0f} us "
                      f"({', '.join(f'{v:.1f}' for v in world_pairs)}): run more pairs")
    notes.append("the cost lines: pmon times the bots' AI updates; the humanizer's world-thread pass and held-cast "
                 "scans are its own world_us, spread over the same updates (whole-run minutes over the job's updates, "
                 "so it errs high)")
    acted = treatment["stacking"]["acted"]
    if case == "poison-clouds":
        return _clouds_verdict(sides, measured, rate, kill, misses, notes, result)
    owner = case in ("poison-cross", "poison-follow")
    quiet = [what for what, done in (
        ("H1 never reordered a spot", acted["spaced"] + acted["rotated"] + acted["crowded"]),
        (f"H2's urgent delay never held a bot ({acted['urgent_skipped']} answers a deadline cut, "
         f"{acted['urgent_absorbed']} the latency had spent): this receipt does not "
         "cover its hit cost", acted["urgent_delays"]),
        ("H2's follow delay never held a bot", acted["follow_delays"] if owner else 1),
        ("H3 never turned a member", acted["nudges"] if owner else 1)) if not done]
    notes += [f"in the treatment, {what}" for what in quiet]
    if case == "poison-follow":
        return _follow_verdict(sides, measured, kill, misses, notes, result)

    keep_line = HIT_KEEP * rate["control"]
    success = dict(hits=dict(value=rate["treatment"], target=f"<= {HIT_KEEP} x control ({keep_line:.3f})",
                             met=rate["treatment"] <= keep_line))
    a, b = control["stacking"], treatment["stacking"]
    if a["samples"] and b["samples"]:
        success["within1_falls"] = dict(value=b["within1"], control=a["within1"], target="below control",
                                        met=b["within1"] < a["within1"])
        success["exact_falls"] = dict(value=b["exact"], control=a["exact"], target="below control",
                                      met=b["exact"] < a["exact"])
        success["exact_under_2pct"] = dict(value=b["exact"], target=f"< {EXACT_KEEP}", met=b["exact"] < EXACT_KEEP)
        success["herd_near_chance"] = dict(value=b["herd_ratio"], control=a["herd_ratio"],
                                           target=f"<= {HERD_KEEP} x chance",
                                           met=b["herd_ratio"] is not None and b["herd_ratio"] <= HERD_KEEP)
        rises = b["facing"] is not None and a["facing"] is not None and b["facing"] > a["facing"]
        success["facing_rises"] = dict(value=b["facing"], control=a["facing"], his=HIS_FACING,
                                       target=f"above control and within {FACING_BAND[0]}-{FACING_BAND[1]}",
                                       met=rises and FACING_BAND[0] <= b["facing"] <= FACING_BAND[1])
    else:
        notes.append("stacking, herd and facing were not measured: the humanizer's pass sampled no members on one "
                     "side (an offline raid's members are fenced from it, busy:training_owner, as on live)")
    measured["success"] = success
    misses[:0] = [f"{name}: {item['value']:.4f} against {item['target']}" if isinstance(item["value"], float)
                  else f"{name}: {item['value']} against {item['target']}"
                  for name, item in success.items() if not item["met"]]
    return result("kill" if kill else "hold" if misses else "keep")


def _inside_per_exposure(runs):
    """Mean ms inside a cloud per exposure, pooled over a side's runs; None without exposures."""
    inside, exposures = _pooled(runs, "inside_ms"), _pooled(runs, "exposures")
    return inside / exposures if inside is not None and exposures else None


def _clouds_answers(runs):
    """A side's exits (first steps out), pooled over its runs: every answer, and each stayed exposure at
    CLOUD_STAYED_MS."""
    out = []
    for r in runs:
        out += [a for a in r.get("answers") or [] if type(a) is int]
        out += [CLOUD_STAYED_MS] * (r.get("stayed") or 0)
    return out


def _clouds_list(runs, key):
    """A side's `moves` or `estimates` (each with no answer already at CLOUD_STAYED_MS), pooled over its runs."""
    return [a for r in runs for a in r.get(key) or [] if type(a) is int]


def _reaction_key(sides):
    """Which reading the bands judge: the measured first movement while every run's world tick resolves it, else the
    exit less the walk to the edge."""
    ticks = [r.get("tick_ms") for side in SIDES for r in sides[side]]
    fine = bool(ticks) and all(type(t) in (int, float) and t <= FIRST_MOVE_RESOLUTION_MS for t in ticks)
    return "moves" if fine else "estimates"


def _answer_stats(answers):
    if not answers:
        return dict(n=0, mean_ms=None, median_ms=None, p90_ms=None)
    return dict(n=len(answers), mean_ms=sum(answers) / len(answers), median_ms=poison._quantile(answers, 0.5),
                p90_ms=poison._quantile(answers, 0.9))


def _clouds_gates(sides, measured, notes, members_waited=None):
    """poison-clouds' two gates. `control_failed`: a control run failed its own case (deaths, or members staying in
    clouds over poison.CLOUD_STAYED_SHARE): the baseline is not clean, so nothing is kept against it. `exercised`:
    EVERY treatment run waited URGENT_MIN_WAITS urgent delays and had URGENT_MIN_MEMBERS members a cloud began with
    inside it (and, given `members_waited` per pair, that many members whose own lines show a wait)."""
    failed = [f"pair {r['pair']}: " + "; ".join((r.get("outcome") or []) + (
        [f"{r['deaths']} deaths"] if r.get("deaths") else [])) for r in sides["control"]
        if r.get("outcome") or r.get("deaths")]
    per_run = []
    for r in sides["treatment"]:
        waits = ((r.get("humanizer") or {}).get("totals") or {}).get("urgent_delays", 0)
        exposed = r.get("exposed_members")
        waited = members_waited.get(r["pair"]) if members_waited is not None else None
        per_run.append(dict(pair=r["pair"], waits=waits, exposed_members=exposed, members_waited=waited,
                            exercised=waits >= URGENT_MIN_WAITS and type(exposed) is int
                            and exposed >= URGENT_MIN_MEMBERS
                            and (members_waited is None or (type(waited) is int and waited >= URGENT_MIN_MEMBERS))))
    exercised = bool(per_run) and all(run["exercised"] for run in per_run)
    measured["urgent"] = dict(runs=per_run, exercised=exercised,
                              waited=sum(run["waits"] for run in per_run))
    measured["control_failures"] = failed
    if failed:
        notes.append("control_failed: a control run failed its own case, so nothing is judged against it: "
                     + " | ".join(failed))
    if not exercised:
        short = [run for run in per_run if not run["exercised"]]
        notes.append("not exercised: " + "; ".join(
            f"pair {run['pair']} waited {run['waits']} urgent delays with {run['exposed_members']} members a cloud "
            f"began with inside" + (f" and {run['members_waited']} with a wait of their own"
                                    if run["members_waited"] is not None else "") for run in short)
            + f" (every treatment run needs {URGENT_MIN_WAITS} waits and {URGENT_MIN_MEMBERS} members)")
    return bool(failed), exercised


def _clouds_report(sides, measured):
    """What the receipt shows beside the verdict: each side's reaction (n, mean, median, p90: the measured first
    movement, or the exit-based estimate when a run's world tick is too coarse, `reaction_basis`) against his own
    dodge, both readings apart, its exits (first steps out) and time inside per exposure, entries per exposure, the
    exposures begun already moving (no reaction to time), the treatment's realized urgent delay, and the fight's
    covariates (shares of member ticks in combat and fighting the dummy)."""
    key = _reaction_key(sides)
    measured["reaction_basis"] = ("first move out (measured, one world tick)" if key == "moves" else
                                  "exit less the walk to the edge at run speed (estimate)")
    measured["reaction_key"] = key
    for side in SIDES:
        runs = sides[side]
        exposures = _pooled(runs, "exposures")
        measured[side]["reaction"] = _answer_stats(_clouds_list(runs, key))
        measured[side]["first_move"] = _answer_stats(_clouds_list(runs, "moves"))
        measured[side]["first_move_estimate"] = _answer_stats(_clouds_list(runs, "estimates"))
        moving = _pooled(runs, "moving_at_start") or 0
        timed = len(_clouds_list(runs, "moves"))
        measured[side]["moving_at_start"] = moving
        measured[side]["moving_at_start_share"] = moving / (moving + timed) if moving + timed else None
        measured[side]["tick_ms"] = [r.get("tick_ms") for r in runs]
        measured[side]["exit"] = _answer_stats(_clouds_answers(runs))
        measured[side]["entries_per_exposure"] = (_pooled(runs, "entries") / exposures
                                                  if exposures and _pooled(runs, "entries") is not None else None)
        measured[side]["inside_ms_per_exposure"] = _inside_per_exposure(runs)
        measured[side]["combat_share"] = [r.get("combat_share") for r in runs]
        measured[side]["dummy_share"] = [r.get("dummy_share") for r in runs]
    acted = measured["treatment"]["stacking"]["acted"]
    measured["treatment"]["realized_urgent_ms"] = (acted["urgent_ms"] / acted["urgent_delays"]
                                                   if acted["urgent_delays"] else None)
    measured["his_dodge_median_ms"] = HIS_DODGE_MEDIAN_MS
    shares = [measured[side]["moving_at_start_share"] for side in ("control", "treatment")]
    measured["moving_at_start_imbalance"] = (None not in shares and abs(shares[0] - shares[1]) > MOVING_SHARE_GAP)


def _moving_note(measured):
    """The receipt's flag when the two sides' shares of exposures begun moving out differ by over MOVING_SHARE_GAP."""
    if not measured["moving_at_start_imbalance"]:
        return []
    a, b = (measured[side]["moving_at_start_share"] for side in ("control", "treatment"))
    return [f"moving_at_start imbalance: {b:.0%} of the treatment's exposures began with the member already moving out "
            f"against {a:.0%} of the control's (over {MOVING_SHARE_GAP:.0%} apart): the reactions are timed over "
            "different exposures"]


def _clouds_decision(kill, relative, control_failed, exercised, misses, notes, result):
    """The clouds order: an absolute kill (a treatment death, the cost lines, the human band) first; then a control
    that failed its own case, which voids every line that compares against it; then a relative kill (hits, exit);
    then not_exercised; then hold or keep."""
    if kill:
        kill += relative
        return result("kill")
    if control_failed:
        if relative:
            notes.append("set aside against a failed control: " + "; ".join(relative))
        return result("control_failed")
    if relative:
        kill += relative
        return result("kill")
    if not exercised:
        return result("not_exercised")
    return result("hold" if misses else "keep")


def _clouds_verdict(sides, measured, rate, kill, misses, notes, result):
    """poison-clouds, the enable flip (PM ruling R-A): the human band. Absolute kills: a treatment death and the cost
    lines (shared), a median reaction (poison to first move out) over CLOUDS_MEDIAN_MS or a p90 over CLOUDS_P90_MS.
    Relative kills: hits over CLOUDS_HIT_BUDGET x the control's, a median exit more than CLOUDS_EXIT_TOLERANCE_MS after
    the control's. Then the order of _clouds_decision; a keep needs all of it to hold."""
    _clouds_report(sides, measured)
    control_failed, exercised = _clouds_gates(sides, measured, notes)
    notes += _moving_note(measured)
    relative = []
    budget = max(CLOUDS_HIT_BUDGET * rate["control"], rate["control"] + HIT_FLOOR)
    measured["clouds_hit_budget"] = budget
    if rate["treatment"] > budget:
        relative.append(f"hits rose to {rate['treatment']:.3f} per member-minute against the control's "
                        f"{rate['control']:.3f}, over the human-reaction budget {budget:.3f} ({CLOUDS_HIT_BUDGET}x)")
    exits = (measured["control"]["exit"], measured["treatment"]["exit"])
    if exits[0]["n"] and exits[1]["n"]:
        line = exits[0]["median_ms"] + CLOUDS_EXIT_TOLERANCE_MS
        measured["exit_line_ms"] = line
        if exits[1]["median_ms"] > line:
            relative.append(f"the members' median exit from a cloud took {exits[1]['median_ms']} ms against the "
                            f"control's {exits[0]['median_ms']} ms, over its {line} ms ({CLOUDS_EXIT_TOLERANCE_MS} ms, "
                            "one human reaction)")
    else:
        misses.append("no exit from a cloud was measured on a side")
    reaction, basis = measured["treatment"]["reaction"], measured["reaction_basis"]
    if measured["reaction_key"] != "moves":
        notes.append(f"the reaction is an estimate: a run's world tick was over {FIRST_MOVE_RESOLUTION_MS} ms, too "
                     "coarse for the first move out, so it is read as the exit less the walk to the edge")
    if reaction["n"] < URGENT_MIN_WAITS:
        misses.append(f"only {reaction['n']} reactions were measured in the treatment (members standing still when "
                      f"the poison began; {URGENT_MIN_WAITS} are needed)")
    if reaction["n"]:
        if reaction["median_ms"] > CLOUDS_MEDIAN_MS:
            kill.append(f"the members' median reaction to a cloud ({basis}) took {reaction['median_ms']} ms, over "
                        f"{CLOUDS_MEDIAN_MS} ms (his dodge median {HIS_DODGE_MEDIAN_MS} ms plus 250)")
        if reaction["p90_ms"] > CLOUDS_P90_MS:
            kill.append(f"the members' p90 reaction to a cloud ({basis}) took {reaction['p90_ms']} ms, over "
                        f"{CLOUDS_P90_MS} ms")
    notes.append("stacking, herd and facing are reported, not judged: a fight under clouds is not his walk")
    return _clouds_decision(kill, relative, control_failed, exercised, misses, notes, result)


def _follow_report(sides, measured):
    """poison-follow's readout, per side: the timed starts (his first step to each member's first move; a never-moved
    start counts at the longest leg window on that side plus one world tick, above every measured start), their n,
    mean, median and p90, the never-moved and still-walking-in starts, the minute lines' follow delays and their ms,
    and the mean follow draw (follow_ms / follow_delays: the drawn delay, not the hold it realized); then the realized
    effect, the treatment's median start less the control's (`median_shift_ms`)."""
    report = {}
    for side in SIDES:
        runs = sides[side]
        totals = [((r.get("humanizer") or {}).get("totals") or {}) for r in runs]
        delays = sum(t.get("follow_delays", 0) for t in totals)
        drawn = sum(t.get("follow_ms", 0) for t in totals)
        moves = [a for r in runs for a in r.get("follow_moves") or [] if type(a) is int]
        windows = [a for r in runs for a in r.get("follow_windows") or [] if type(a) is int]
        ticks = [r["tick_ms"] for r in runs if isinstance(r.get("tick_ms"), (int, float))]
        still = _pooled(runs, "follow_still") or 0
        still_ms = poison.follow_still_ms(windows, moves, max(ticks, default=None))
        timed = moves + [still_ms] * still
        report[side] = dict(
            starts=_answer_stats(timed), moved=len(moves), still=still, still_ms=still_ms,
            moving=_pooled(runs, "follow_moving"), still_share=still / len(timed) if timed else None,
            follow_delays=delays, follow_ms=drawn, mean_follow_draw_ms=drawn / delays if delays else None,
            timed=timed,
            runs=[dict(pair=r["pair"], follow_delays=t.get("follow_delays", 0), follow_ms=t.get("follow_ms", 0),
                       timed=r.get("follow_timed"), members_timed=r.get("follow_members_timed"),
                       legs=r.get("follow_legs"), tick_ms=r.get("tick_ms"))
                  for r, t in zip(runs, totals)])
    medians = (report["control"]["starts"]["median_ms"], report["treatment"]["starts"]["median_ms"])
    report["median_shift_ms"] = medians[1] - medians[0] if None not in medians else None
    ticks = [r["tick_ms"] for side in SIDES for r in sides[side] if isinstance(r.get("tick_ms"), (int, float))]
    report["tick_ms"] = max(1, math.ceil(max(ticks, default=0)))
    measured["follow"] = report
    return report


def _follow_verdict(sides, measured, kill, misses, notes, result):
    """poison-follow's pre-registered lines (see FOLLOW_*), in the clouds case's order (_clouds_decision): absolute
    kills (K4's shared deaths, cost and hits lines, already in `kill`; K1 the mean draw), then a control that failed the
    case's never-moved rule (control_failed: the lines that compare against it are set aside), then the relative kills
    (K2 the late starts, K3 the never-moved share, a median shift over the band), then not_exercised, then hold (a
    miss: a shift under the band, too few draws to check K1) or keep."""
    report = _follow_report(sides, measured)
    control, treatment = report["control"], report["treatment"]
    relative = []
    measured["success"] = {}
    notes.append("stacking, herd and facing are reported, not judged: his legs are a walk, and poison-follow's lines "
                 "are the follow starts and draws")
    # not_exercised: every treatment run drew the delays and timed the starts over enough members.
    short = [run for run in treatment["runs"]
             if run["follow_delays"] < FOLLOW_MIN_DELAYS or (run["timed"] or 0) < FOLLOW_MIN_STARTS
             or (run["members_timed"] or 0) < FOLLOW_MIN_MEMBERS]
    exercised = bool(treatment["runs"]) and not short
    report["exercised"] = exercised
    if short:
        notes.append("not exercised: " + "; ".join(
            f"pair {run['pair']} drew {run['follow_delays']} follow delays and timed {run['timed']} starts over "
            f"{run['members_timed']} members" for run in short)
            + f" (every treatment run needs {FOLLOW_MIN_DELAYS} delays and {FOLLOW_MIN_STARTS} timed starts over "
            f"{FOLLOW_MIN_MEMBERS} members)")
    # K1: the mean draw, over enough draws.
    low, high = FOLLOW_DRAW_BAND_MS
    draws, mean = treatment["follow_delays"], treatment["mean_follow_draw_ms"]
    report["k1"] = dict(draws=draws, mean_ms=mean, band_ms=list(FOLLOW_DRAW_BAND_MS), judged=draws >= FOLLOW_MIN_DRAWS)
    if draws < FOLLOW_MIN_DRAWS:
        misses.append(f"too few draws to check the follow draw: {draws} pooled ({FOLLOW_MIN_DRAWS} are needed)")
    elif not low <= mean <= high:
        kill.append(f"the mean follow draw was {mean:.0f} ms over {draws} draws, outside {low}-{high} ms (the normal "
                    "class's mean 1.5 s)")
    # Each side's never-moved share against the case's own 2%.
    limit = poison.FOLLOW_STILL_SHARE
    control_failed = control["still_share"] is not None and control["still_share"] > limit
    if control_failed:
        notes.append(f"control_failed: the control's members never followed in {control['still']} of "
                     f"{len(control['timed'])} starts from rest (over {limit:.0%}), so nothing is judged against it")
    if not control["timed"] or not treatment["timed"]:
        misses.append("no follow start was timed on a side")
    else:
        # K2: starts past the clamp, the control's tail and a tick; never moved counts as past.
        line = FOLLOW_CLAMP_MS + control["starts"]["p90_ms"] + report["tick_ms"]
        late = sum(1 for a in treatment["timed"][:treatment["moved"]] if a > line) + treatment["still"]
        n = len(treatment["timed"])
        report["k2"] = dict(line_ms=line, late=late, timed=n, share=late / n)
        if late > FOLLOW_LATE_SHARE * n and late >= 2:
            relative.append(f"{late} of {n} treatment starts ({late / n:.1%}) came after {line} ms or never: a hold "
                            f"that did not release (over {FOLLOW_LATE_SHARE:.0%}; {FOLLOW_CLAMP_MS} ms clamp + the "
                            f"control's p90 {control['starts']['p90_ms']} ms + one tick)")
        elif late > FOLLOW_LATE_SHARE * n:
            notes.append(f"one start alone came after {line} ms or never ({late / n:.1%} of {n}): never a kill")
        # K3: the never-moved share against a control that met it.
        if treatment["still_share"] > limit and not control_failed:
            relative.append(f"the treatment's members never followed in {treatment['still']} of {n} starts from rest "
                            f"(over {limit:.0%}; the control {control['still_share']:.1%})")
        # Keep: the realized effect.
        shift, (floor, ceiling) = report["median_shift_ms"], FOLLOW_SHIFT_BAND_MS
        measured["success"] = dict(shift=dict(value=shift, target=f"{floor}-{ceiling} ms",
                                              met=floor <= shift <= ceiling))
        if shift > ceiling:
            relative.append(f"followers start later than the designed draw: {shift} ms ({floor}-{ceiling} ms)")
        elif shift < floor:
            misses.append(f"follow delay shifts starts by less than the designed draw: {shift} ms "
                          f"({floor}-{ceiling} ms)")
    for side in SIDES:
        report[side].pop("timed")
    return _clouds_decision(kill, relative, control_failed, exercised, misses, notes, result)


def _child(case, layout, log):
    if case == "poison-cross":
        return poison.run(layout, case="cross", profile=True, log=log)
    if case == "poison-clouds":
        return poison.run(layout, case="clouds", profile=True, log=log)
    if case == "poison-follow":
        return poison.run(layout, case="follow", profile=True, log=log)
    return offline.run(layout, target="toc-slime-pools", profile=True, log=log)


def run(layout, *, case, pairs=MIN_PAIRS, log=print):
    """Run the pairs on a stopped dojo realm, then judge them. A run the realm did not stop from ends the A/B."""
    if case not in CASES or type(pairs) is not int or not 1 <= pairs <= MAX_PAIRS:
        raise LayoutError(f"choose a humanizer A/B case and 1-{MAX_PAIRS} pairs")
    if world.running(layout):
        raise world.WorldError("the humanizer A/B requires a stopped dedicated dojo realm")
    # The children run it too; this one comes before the first write into the realm's configs.
    world.preflight(layout)
    path = layout.configs / LEEROY_CONF
    priors = read_conf(path)
    missing = [key for key in KEYS if key not in priors]
    if missing:
        raise LayoutError(f"the dojo's {LEEROY_CONF} has no {', '.join(missing)}: "
                          "provision a humanizer candidate first")
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-humanizer-ab-{case}-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-humanizer-ab", format=1, case=case, requested_pairs=pairs, ok=False, out=str(out),
                  sides=SIDES, runs=[])
    try:
        for pair, side in [(p, s) for p in range(1, pairs + 1) for s in order(p)]:
            offline._set(layout, LEEROY_CONF, SIDES[side])
            if any(read_conf(path).get(k) != v for k, v in SIDES[side].items()):
                raise LayoutError("the humanizer switches did not take in the dojo's mod_leeroy.conf")
            log(f"humanizer A/B {case}: pair {pair}/{pairs}, {side}")
            child = _child(case, layout, log)
            report["runs"].append(summarise(case, side, pair, child))
            if child.get("stopped") is not True or child.get("error"):
                break  # the realm is not known to be clean
    except (world.WorldError, RaError, mysql.MysqlError, subprocess.SubprocessError, OSError, ValueError, LayoutError,
            conf.ConfError) as error:
        report["error"] = str(error)
    finally:
        try:
            if world.running(layout):
                report["restore_error"] = ("the realm is still running: the humanizer switches were left as the "
                                           "last run's")
            else:
                offline._set(layout, LEEROY_CONF, {key: priors[key] for key in KEYS})
        except (world.WorldError, OSError, ValueError, conf.ConfError) as error:
            report["restore_error"] = str(error)
        failure = "; ".join(report[k] for k in ("error", "restore_error") if k in report) or None
        report.update(verdict(case, report["runs"], pairs=pairs, error=failure))
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def summary_line(report):
    """The CLI's one line: the decision, the hit rates against the line, deaths and the pmon delta."""
    m = report.get("measured") or {}
    c, t = m.get("control") or {}, m.get("treatment") or {}

    def num(value, fmt="{:.3f}"):
        return fmt.format(value) if isinstance(value, (int, float)) else "n/a"
    follow = m.get("follow") or {}
    starts = [((follow.get(side) or {}).get("starts") or {}).get("median_ms") for side in SIDES]
    follow_part = (f"; follow start median control {num(starts[0], '{}')} ms, treatment {num(starts[1], '{}')} ms "
                   f"(shift {num(follow.get('median_shift_ms'), '{}')} ms), "
                   f"{(follow.get('treatment') or {}).get('follow_delays', 'n/a')} follow delays (mean draw "
                   f"{num((follow.get('treatment') or {}).get('mean_follow_draw_ms'), '{:.0f}')} ms)" if follow else "")
    return (f"Humanizer A/B {report.get('case')}: {report.get('decision')}; hits/member-min control "
            f"{num(c.get('hits_per_member_minute'))}, treatment {num(t.get('hits_per_member_minute'))} "
            f"(kill above {num(m.get('hit_line'))}); deaths {c.get('deaths', 'n/a')}/{t.get('deaths', 'n/a')}; "
            f"pmon +{num(m.get('pmon_delta_us'), '{:.2f}')} us/update; world "
            f"{num(t.get('world_us_per_update'), '{:.2f}')} us/update{follow_part} ({report.get('out')})")
