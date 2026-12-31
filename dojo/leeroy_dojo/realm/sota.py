"""Strand of the Ancients bot tactics on a real battleground (plan Task 13): the native observer's receipts
(DojoSota.cpp), the stock-AI control, the Arathi Basin cost baseline and the coordinate path probe. Only the 2 x 15
dedicated synthetic fixtures on the isolated realm take part."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import time
import uuid

from . import conf, mysql, offline, presence, raids, world
from .layout import LayoutError, read_conf
from .layout import load as load_layout
from .offline_fixture import FixtureCheckpoint
from .ra import RaError

SIDES = ("alliance", "horde")
GATES = ("green", "yellow", "blue", "red", "purple", "chamber")  # the observer's gate_order (the core's)
BANNERS = ("east", "west", "central")                           # banner_captured_ms
GREEN, YELLOW, BLUE, CHAMBER = 0, 1, 2, 5
EAST, WEST = 0, 1
# The fixtures' classes by slot, as DojoSota.cpp's table: Sotala..Sotalo, then Sotaha..Sotaho (a druid in slot 1).
CLASSES = {"alliance": (1, 2, 4, 8, 3, 7, 6, 9, 5, 2, 1, 4, 8, 3, 6),
           "horde": (1, 11, 4, 8, 3, 7, 6, 9, 5, 2, 1, 4, 8, 3, 6)}
NAMES = {"alliance": "Sotal", "horde": "Sotah"}
SLOTS = 15
MODES = ("normal", "negative", "probe", "led")
# R16: the 7v7 smoke keeps nobody at sea, no stacking at the docks, a beach demolisher, outer damage within 90 s, both
# rounds and a clean end; the gate, graveyard, relic and defence receipts (defenders at the spawn too) are 15v15 only.
THRESHOLDS = {15: dict(beach=3, damage_ms=60000, full=True), 7: dict(beach=1, damage_ms=90000, full=False)}
SPREAD = 0.8            # spec 5.3: >= 80% of the attackers 100 yd from the docks by 90 s
GRAVEYARD_MS = 90000    # the side banner behind the first fallen outer gate, within 90 s of the fall
NOMINAL_GAP_MS = 400    # samples every 200 ms of the battleground map's updates, plus one map update: coverage
MAX_GAP_MS = 1000       # the longest single gap a case survives (one slow map update), as poison.py and offline_icc.py
AB_LIVE_MS = 120000     # an AB baseline shorter than this is no cost baseline
PATHFIND_NORMAL = 1
RELIC_FLOOR_ROUTES = ("standoff-chamber-to-relic-floor", "defender-spawn-to-relic-floor")
RELIC_REACH = 4.0       # attackers reach within ~4 yd of the relic floor (carried from Tasks 9 and 12)
# The region model's walls (Sota::WallChecks): each names the set of standing gates that separate its ends in the
# region model (TestRegions derives them); the first gate its path meets must be one of them. Never planner routes.
WALL_CHECKS = {"east-gy-to-post-green": ("blue", "red"), "defender-spawn-to-cannon-3": ("yellow",),
               "defender-spawn-to-cannon-4": ("yellow",), "defender-spawn-to-post-yellow": ("yellow",),
               "defender-spawn-to-post-chamber": ("yellow",)}
PMON_MARGIN = 1.25      # R17
COUNTERS = ("landed_jump", "landed_teleport", "boarded_demolisher", "boarded_cannon", "left_vehicle",
            "opening_casts", "relic_uses", "hunt_targets")
CLEANUP_CODES = {"fixture_cleanup_failed", "battleground_not_closed", "human_cleanup_failed"}  # cleanup's own
DEADLINE_S = {"probe": 600, "sa": 35 * 60 + 300, "ab": 14 * 60 + 300}   # the native caps plus login and cleanup
PREPARE_S = 720         # the one-time fixture preparation
POLL_S = 0.5            # a case's status poll
POLL_MARGIN = 20        # review B R1: every poll loop also stops after its time / interval polls plus this many
TRACE_EVERY = 10        # review B R2: the case trace keeps every tenth poll, each change of state and the last
PLAYERBOTS_CONF = "modules/playerbots.conf"
SWITCH = "Playerbots.SotaTactics"
SWITCH_ON = "1"         # the .dist's stock value; the switch-off control writes "0" and nothing else
# #593 review r2, Codex P1: the reviewed exception in training-rules.json the switch-off control boots under. The
# preflight refuses any non-stock key the rules do not cover, so the control boots from a copy of the layout that opts
# into it; the layout itself is never edited.
CONTROL_OVERLAY = "sota-switch-off"
# Review B M1, registered 2026-12-21 before any receipt run: nobody at sea at 15 s is no proof of boat work while R9
# teleports the stragglers. In every round the tactics play, at most a fifth of the attackers may reach the shore by
# that teleport (teleported_ashore, which the observer takes from Player::TeleportTo itself): 3 of 15, 1 of 7.
TELEPORT_SHARE = (1, 5)
# The led case (review B M2, spec point 4), registered 2026-12-21 before any receipt run: Dojomaster, the scripted
# human, leads the first Alliance fixture from the other boat. The led bot is ashore within the window every attacker
# has; from FOLLOW_GRACE_MS after it is ashore (attacking) or after the round starts (defending), at least 80% of its
# samples, and at least 300 (60 s) a round, are within FOLLOW_RANGE of him; it is never seated, never carries a charge
# and never casts an objective spell. The range and the grace are the observer's (DojoSota.cpp), checked here.
LED_ASHORE_MS = 15000
FOLLOW_RANGE = 20.0
FOLLOW_GRACE_MS = 20000
FOLLOW_SHARE = 0.8
FOLLOW_MIN_SAMPLES = 300
LED_FLAGS = ("attacking", "teleported", "human_ashore")
# #593 review r2, N4: the boat each was on at the warmup's last sample; in the Alliance attack they must differ.
LED_BOATS = ("bot_boat", "human_boat")
BOATS = ("east", "west")
LED_COUNTS = dict(ashore_ms=-1, seated_samples=0, charge_samples=0, objective_casts=0, follow_samples=0, follow_near=0,
                  master_lost_samples=0)
ROUND_COUNTS = dict(start_ms=0, end_ms=-1, relic_ms=-1, at_sea_15s=-1, defenders_at_spawn=-1,
                    first_outer_damage_ms=-1, beach_boarded_30s=0, workshop_boarded=0, cannons_manned_max=0,
                    defenders_posted_max=0, demolishers_destroyed=0, attackers_count=0, defenders_count=0,
                    teleported_ashore=0)
DAMAGE = ("52339", "60206", "52408", "other")
CASTS = ("52338", "60206", "49872", "21651")
SKIPPED = "enforced only for --size 15 with at least 3 matches and the AB baseline (ruling F6)"


def _count(value, low=0):
    return type(value) is int and value >= low


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def max_polls(seconds, every):
    """Review B R1: a poll loop's count bound, beside its clock."""
    return int(seconds / every) + POLL_MARGIN


def _fixtures_ok(fixtures, size, led=False):
    """The match's fixtures; the led case leaves the last Alliance slot to Dojomaster."""
    count = 2 * size - led
    if not isinstance(fixtures, list) or len(fixtures) != count:
        return False
    seats, guids = set(), set()
    for f in fixtures:
        if (not isinstance(f, dict) or f.get("side") not in SIDES or not _count(f.get("slot")) or f["slot"] >= size
                or not _count(f.get("guid"), 1) or type(f.get("cls")) is not int
                or f["cls"] != CLASSES[f["side"]][f["slot"]]
                or (led and f["side"] == "alliance" and f["slot"] == size - 1)):
            return False
        seats.add((f["side"], f["slot"]))
        guids.add(f["guid"])
    return len(seats) == len(guids) == count


def _round_problems(r, number, bg, fixtures):
    if not isinstance(r, dict):
        return [f"invalid round {number}"]
    bad = [key for key, low in ROUND_COUNTS.items() if not _count(r.get(key), low)]
    bad += [key for key in ("beach_boarded_30s", "workshop_boarded") if key not in bad and r[key] > 4]
    if type(r.get("round")) is not int or r["round"] != number:
        bad.append("round")
    if r.get("attackers") not in (SIDES if bg == "sa" else ("",)):
        bad.append("attackers")
    if not _number(r.get("spread_90s")) or not (r["spread_90s"] == -1 or 0 <= r["spread_90s"] <= 1):
        bad.append("spread_90s")
    for key, size in (("gate_destroyed_ms", len(GATES)), ("banner_captured_ms", len(BANNERS))):
        rows = r.get(key)
        if not isinstance(rows, list) or len(rows) != size or not all(_count(v, -1) for v in rows):
            bad.append(key)
    for key, names in (("damage_by_spell", DAMAGE), ("casts", CASTS)):
        rows = r.get(key)
        if not isinstance(rows, dict) or set(rows) != set(names) or not all(_count(v) for v in rows.values()):
            bad.append(key)
    proof = r.get("relic_proof")
    if (not isinstance(proof, dict) or not _count(proof.get("opens"))
            or any(type(proof.get(k)) is not bool for k in ("message", "criterion", "end_of_round"))):
        bad.append("relic_proof")
    regions = r.get("regions")
    if not isinstance(regions, dict) or any(
            not isinstance(regions.get(k), list) or len(regions[k]) != fixtures or not all(_count(v) for v in regions[k])
            for k in ("unknown_ms", "mismatch_ms")):
        bad.append("regions")
    return [f"invalid round {number} {key}" for key in bad]


def _full_round(r, n):
    """The 15v15 receipts of one attacking round: a fallen outer gate and the graveyard behind it (West for Green,
    East for Blue), the workshop, and the defence while a gate is under attack (R18)."""
    problems = []
    fallen = [(r["gate_destroyed_ms"][g], g) for g in (GREEN, BLUE) if r["gate_destroyed_ms"][g] >= 0]
    if not fallen:
        problems.append(f"{n}: no outer gate destroyed")
    else:
        fell, gate = min(fallen)
        banner = WEST if gate == GREEN else EAST
        taken = r["banner_captured_ms"][banner]
        # Taken before its gate fell (from another lane) is good play too: only "not by fall + 90 s" fails.
        if taken < 0 or taken > fell + GRAVEYARD_MS:
            problems.append(f"{n}: the {BANNERS[banner]} graveyard behind the fallen {GATES[gate]} gate was not taken "
                            f"within {GRAVEYARD_MS // 1000} s")
    if r["workshop_boarded"] < 1:
        problems.append(f"{n}: no workshop demolisher driven")
    if r["cannons_manned_max"] < 2:
        problems.append(f"{n}: {r['cannons_manned_max']} cannons manned at an attacked gate, fewer than 2")
    if r["defenders_posted_max"] < 1:
        problems.append(f"{n}: no defender posted at an attacked gate")
    return problems


def _led_plumbing(o, rounds):
    """The led case as set up: Dojomaster joined, the observer's range and grace, every round's receipts, exactly one
    Alliance attack and him ashore in it, a master that held, and enough follow samples to judge each round."""
    info = o.get("led")
    if (not isinstance(info, dict) or type(info.get("slot")) is not int or info["slot"] != 0
            or info.get("human_joined") is not True or not _count(info.get("master_moves"))
            or not _number(info.get("follow_range")) or info["follow_range"] != FOLLOW_RANGE
            or type(info.get("follow_grace_ms")) is not int or info["follow_grace_ms"] != FOLLOW_GRACE_MS):
        return ["invalid led"]
    problems, receipts = [], []
    for r in rounds:
        n, led = f"round {r['round']}", r.get("led")
        if (not isinstance(led, dict) or any(type(led.get(key)) is not bool for key in LED_FLAGS)
                or not all(_count(led.get(key), low) for key, low in LED_COUNTS.items())
                or any(key not in led or (led[key] is not None and led[key] not in BOATS) for key in LED_BOATS)
                or led["follow_near"] > led["follow_samples"]):
            problems.append(f"{n}: invalid led receipts")
        else:
            receipts.append((n, led))
    if problems:
        return problems
    attacking = sum(1 for _, led in receipts if led["attacking"])
    if attacking != 1:
        problems.append(f"the led bot attacked in {attacking} rounds, not 1")
    for n, led in receipts:
        if led["attacking"] and not led["human_ashore"]:
            problems.append(f"{n}: Dojomaster was not put ashore")
        if led["attacking"] and (led["bot_boat"] is None or led["human_boat"] is None):
            problems.append(f"{n}: the warmup did not see the led bot and Dojomaster each on a boat")
        elif led["attacking"] and led["bot_boat"] == led["human_boat"]:
            problems.append(f"{n}: Dojomaster and the led bot were both on the {led['bot_boat']} boat "
                            "at the warmup's end")
        if led["master_lost_samples"]:
            problems.append(f"{n}: the led bot lost its master in {led['master_lost_samples']} samples")
        landed = not led["attacking"] or led["ashore_ms"] >= 0
        if landed and led["follow_samples"] < FOLLOW_MIN_SAMPLES:
            problems.append(f"{n}: the led bot's follow was sampled {led['follow_samples']} times, fewer than "
                            f"{FOLLOW_MIN_SAMPLES}")
    return problems


def _led_behavior(rounds):
    """Spec point 4 (PM ruling R-d, amended by I-1): the led bot lands with everyone, then follows him, and plays no
    objective."""
    problems = []
    share = round(FOLLOW_SHARE * 100)
    for r in rounds:
        n, led = f"round {r['round']}", r["led"]
        if led["attacking"] and not 0 <= led["ashore_ms"] <= LED_ASHORE_MS:
            problems.append(f"{n}: the led bot was not ashore within {LED_ASHORE_MS // 1000} s")
        samples, near = led["follow_samples"], led["follow_near"]
        if samples >= FOLLOW_MIN_SAMPLES and near * 100 < samples * share:
            problems.append(f"{n}: the led bot was within {FOLLOW_RANGE:.0f} yd of him in {near / samples:.0%} of its "
                            f"samples, under {share}%")
        roles = [what for what, key in (("seated", "seated_samples"), ("carried a charge", "charge_samples"),
                                        ("cast an objective spell", "objective_casts")) if led[key]]
        if roles:
            problems.append(f"{n}: the led bot took an objective role ({', '.join(roles)})")
    return problems


def _end(o, behavior):
    if not o["ended"] or not o["winner"]:
        behavior.append("the match did not end with a winner")
    elif o["end"]["in_vehicle"] > 0 or o["end"]["on_transport"] > 0:
        behavior.append(f"{o['end']['in_vehicle']} fixtures still in a vehicle and {o['end']['on_transport']} aboard "
                        "after the end grace")


def verdict(o, *, token, mode, size, bg="sa", control=False):
    """One case: plumbing (the observation is not the contract or not judgeable) or behavior (the bots did not play).
    `control` is the switch-off control (review B M3): a normal-mode match with Playerbots.SotaTactics = 0, judged as
    the no-strand control is."""
    plumbing, behavior = [], []
    extra = {}
    led = mode == "led"

    def result():
        return dict(ok=not plumbing and not behavior, problems=plumbing + behavior,
                    plumbing_problems=plumbing, behavior_problems=behavior, **extra)

    if mode not in MODES or size not in THRESHOLDS or bg not in ("sa", "ab") or (
            bg == "ab" and (mode != "normal" or size != 15)) or (led and bg != "sa") or (
            control and (mode != "normal" or bg != "sa")):
        plumbing.append("unsupported case")
        return result()
    if not isinstance(o, dict):
        plumbing.append("invalid observation")
        return result()
    expected = dict(kind="dojo-sota-observation", format=1, token=token, mode=mode, bg=bg, size=size, planner=True)
    for key, value in expected.items():
        if type(o.get(key)) is not type(value) or o[key] != value:
            plumbing.append(f"invalid {key}")
    if o.get("state") not in ("done", "cleanup_failed"):
        plumbing.append("invalid state")
    failure = o.get("failure")
    if not isinstance(failure, str):
        plumbing.append("invalid failure")
        failure = ""
    codes = [code for code in failure.split("; ") if code and code not in CLEANUP_CODES]
    if codes:
        plumbing.append("native trial failed: " + "; ".join(codes))
    elif o.get("stopped") not in (("probe",) if mode == "probe" else ("ended", "cap")):
        plumbing.append("invalid stopped")
    for key in ("samples", "max_gap_ms", "elapsed_ms", "instance"):
        if not _count(o.get(key)):
            plumbing.append(f"invalid {key}")
    for key in ("ended", "cleanup"):
        if type(o.get(key)) is not bool:
            plumbing.append(f"invalid {key}")
    if o.get("winner") not in ("alliance", "horde", "draw", ""):
        plumbing.append("invalid winner")
    end = o.get("end")
    if not isinstance(end, dict) or not all(_count(end.get(k), -1) for k in ("in_vehicle", "on_transport")):
        plumbing.append("invalid end")
    if not _fixtures_ok(o.get("fixtures"), size, led):
        plumbing.append("invalid fixtures")
    rounds = o.get("rounds")
    if not isinstance(rounds, list):
        plumbing.append("invalid rounds")
    else:
        for number, r in enumerate(rounds, 1):
            plumbing += _round_problems(r, number, bg, 2 * size - led)
    if not isinstance(o.get("probe"), list):
        plumbing.append("invalid probe")
    if not isinstance(o.get("walls"), list):
        plumbing.append("invalid walls")
    if plumbing:
        return result()

    if not o["cleanup"] or o["state"] != "done":
        behavior.append("fixture cleanup unproved")
    if mode == "probe":
        if not o["samples"]:
            plumbing.append("no observation samples")
        probe = probe_verdict(o)
        plumbing += probe["plumbing_problems"]
        behavior += probe["behavior_problems"]
        extra["probe"] = {key: probe[key] for key in ("routes", "walls", "route_problems", "wall_problems")}
        return result()
    live_ms = sum(r["end_ms"] for r in rounds if r["end_ms"] > 0)
    if o["samples"] < 20 or o["max_gap_ms"] > MAX_GAP_MS or o["samples"] * NOMINAL_GAP_MS < live_ms:
        plumbing.append("continuous fixture observation missing")
    if o["ended"] and (end["in_vehicle"] < 0 or end["on_transport"] < 0):
        plumbing.append("the end was not sampled")
    if bg == "ab":
        # A cost baseline: 2 minutes of live match and a cleanup; the 14 min cap may stop it before a side wins.
        if live_ms < AB_LIVE_MS:
            plumbing.append(f"the AB baseline was live {live_ms // 1000} s, under {AB_LIVE_MS // 1000} s")
        if o["ended"]:
            _end(o, behavior)
        return result()
    if not rounds:
        plumbing.append("no live round observed")
        return result()
    need = THRESHOLDS[size]
    sampled = ("at_sea_15s", "spread_90s") + (("defenders_at_spawn",) if mode == "normal" and need["full"] else ())
    for r in rounds if mode in ("normal", "led") else rounds[:1]:
        missing = [key for key in sampled if r[key] < 0]
        if missing:
            plumbing.append(f"round {r['round']}: {', '.join(missing)} not sampled")
    if led:
        plumbing += _led_plumbing(o, rounds)
    if plumbing:
        return result()

    if mode == "negative" or control:
        # R15: the stock idle strands the attackers, and nobody drives a beach demolisher. The no-strand control strips
        # strand; the switch-off control boots with SotaTactics = 0, the state before this PR (M3).
        r = rounds[0]
        if not ((r["at_sea_15s"] > 0 or r["spread_90s"] < SPREAD) and r["beach_boarded_30s"] == 0):
            behavior.append(f"{'stock' if mode == 'negative' else 'switch-off'} control did not show the bug")
        return result()
    low, high = TELEPORT_SHARE
    for r in rounds:
        n = f"round {r['round']}"
        if r["at_sea_15s"] > 0:
            behavior.append(f"{n}: {r['at_sea_15s']} attackers still at sea 15 s after the start")
        if r["teleported_ashore"] * high > r["attackers_count"] * low:
            behavior.append(f"{n}: {r['teleported_ashore']} of {r['attackers_count']} attackers teleported ashore, "
                            "over a fifth")
        if led:
            continue  # the led case's own bars follow; he holds the beach, and his side is one bot short
        if r["spread_90s"] < SPREAD:
            behavior.append(f"{n}: {r['spread_90s']:.0%} of the attackers away from the docks at 90 s, under 80%")
        if need["full"] and r["defenders_at_spawn"] > 0:
            behavior.append(f"{n}: {r['defenders_at_spawn']} non-healer defenders at the spawn at the start")
        if r["beach_boarded_30s"] < need["beach"]:
            behavior.append(f"{n}: {r['beach_boarded_30s']} beach demolishers driven by 30 s, fewer than {need['beach']}")
        if not 0 <= r["first_outer_damage_ms"] <= need["damage_ms"]:
            behavior.append(f"{n}: no outer gate damage within {need['damage_ms'] // 1000} s")
        if need["full"]:
            behavior += _full_round(r, n)
    if led:
        behavior += _led_behavior(rounds)
    elif need["full"] and not sum(r["demolishers_destroyed"] for r in rounds):
        behavior.append("the defenders destroyed no demolisher over the match")
    if len(rounds) < 2:
        behavior.append("both rounds were not played")
    elif rounds[1]["attackers"] == rounds[0]["attackers"]:
        behavior.append("round 2 did not swap the sides")
    _end(o, behavior)
    return result()


def _receipt(route, seen):
    """A probe receipt as the native writes it (RouteReceipt), its name not seen before in its list."""
    return (isinstance(route, dict) and isinstance(route.get("name"), str) and route["name"]
            and route["name"] not in seen and type(route.get("type")) is int
            and type(route.get("reached")) is bool and type(route.get("crosses")) is int
            and isinstance(route.get("failure"), str)
            and all(_number(route.get(key)) for key in ("length", "max_slope_deg", "end_2d", "end_dz")))


def _gate(index):
    return GATES[index] if 0 <= index < len(GATES) else str(index)


def _path(name, route, problems):
    if not route["reached"]:
        problems.append(f"{name}: not reached ({route['failure'] or 'no cause given'})")
    if route["type"] != PATHFIND_NORMAL:
        problems.append(f"{name}: path type {route['type']}, not a normal path")


def probe_verdict(o):
    """Two lists, judged apart. The planner routes (`probe`): every one a normal navmesh path that reaches its target
    through open gates (R3, Task 12's receipt), and attackers able to reach the relic floor. The wall checks (`walls`,
    WALL_CHECKS): every one a normal path to its target whose first standing gate is one of the set it names; a path
    that gets through without meeting a gate (the wall leaks) or meets one outside the set fails. A wall check among
    the routes, or a route among the wall checks, is plumbing."""
    plumbing, route_problems, wall_problems = [], [], []
    routes = o.get("probe") if isinstance(o, dict) else None
    if not isinstance(routes, list) or not routes:
        plumbing.append("no probe routes")
        routes = []
    seen = {}
    for k, route in enumerate(routes):
        if not _receipt(route, seen):
            plumbing.append(f"invalid probe route {k}")
            continue
        name = route["name"]
        seen[name] = route
        if "wall_gates" in route or name in WALL_CHECKS:
            plumbing.append(f"{name}: a wall check among the planner routes")
            continue
        _path(name, route, route_problems)
        if route["crosses"] != -1:
            route_problems.append(f"{name}: crosses the standing {_gate(route['crosses'])} gate")
    for name in RELIC_FLOOR_ROUTES:
        route = seen.get(name)
        if route is None:
            plumbing.append(f"{name}: missing")
        elif (distance := math.hypot(route["end_2d"], route["end_dz"])) > RELIC_REACH:
            route_problems.append(f"{name}: ends {distance:.1f} yd from the relic floor, beyond {RELIC_REACH:.0f} yd")
    walls = o.get("walls") if isinstance(o, dict) else None
    if not isinstance(walls, list):
        plumbing.append("invalid wall checks")
        walls = []
    checked = {}
    for k, check in enumerate(walls):
        gates = check.get("wall_gates") if isinstance(check, dict) else None
        if (not _receipt(check, checked) or not isinstance(gates, list) or not gates
                or not all(type(g) is int for g in gates)):
            plumbing.append(f"invalid wall check {k}")
            continue
        name = check["name"]
        checked[name] = check
        if name not in WALL_CHECKS:
            plumbing.append(f"{name}: a planner route among the wall checks")
            continue
        wall = WALL_CHECKS[name]
        expected = sorted(GATES.index(gate) for gate in wall)
        if sorted(gates) != expected:
            plumbing.append(f"{name}: names the gates {', '.join(map(_gate, sorted(gates)))}, not {', '.join(wall)}")
            continue
        _path(name, check, wall_problems)
        if check["crosses"] == -1:
            wall_problems.append(f"{name}: the wall leaks: the path gets through without meeting any of "
                                 f"{', '.join(wall)}")
        elif check["crosses"] not in expected:
            wall_problems.append(f"{name}: meets the standing {_gate(check['crosses'])} gate, not one of "
                                 f"{', '.join(wall)}")
    for name in WALL_CHECKS:
        if name not in checked:
            plumbing.append(f"{name}: wall check missing")
    behavior = route_problems + wall_problems
    return dict(ok=not plumbing and not behavior, problems=plumbing + behavior, plumbing_problems=plumbing,
                behavior_problems=behavior, routes=len(seen), walls=len(checked), route_problems=route_problems,
                wall_problems=wall_problems)


def relic_uses(minutes, number):
    """relic_uses counted for round `number`: its own minute lines, and the next round's warmup lines, which carry
    what the capture left in the counter (a capture ends the round; the next line comes up to a minute later)."""
    return sum(m["relic_uses"] for m in minutes
               if m["round"] == number or (m["round"] == number + 1 and m["phase"] == "warmup"))


def series_verdict(matches):
    """The receipts over a series of positive 15v15 matches (spec 5.3): at least 6 rounds, the yellow gate and the
    chamber destroyed in at least half of them, and a relic capture. A capture is proved by the attackers' system
    message 10063/10064 or criterion 65246, with no End of Round cast (52459, the timeout's) in that round;
    relic_uses in the minute lines corroborate it (carried relic proof)."""
    problems, notes, proofs, rounds = [], [], [], []
    for k, match in enumerate(matches, 1):
        o = match.get("observation") if isinstance(match, dict) else None
        if not isinstance(o, dict) or not isinstance(o.get("rounds"), list) or not isinstance(o.get("fixtures"), list):
            problems.append(f"match {k}: no observation")
            continue
        minutes = match.get("minutes") if isinstance(match.get("minutes"), list) else []
        for number, r in enumerate(o["rounds"], 1):
            if _round_problems(r, number, "sa", len(o["fixtures"])):
                problems.append(f"match {k} round {number}: invalid round")
                continue
            rounds.append(r)
            proof = r["relic_proof"]
            primary = proof["message"] or proof["criterion"]
            proved = primary and r["relic_ms"] >= 0 and not proof["end_of_round"]
            uses = relic_uses(minutes, number)
            proofs.append(dict(match=k, round=number, relic_ms=r["relic_ms"], message=proof["message"],
                               criterion=proof["criterion"], end_of_round=proof["end_of_round"], opens=proof["opens"],
                               relic_uses=uses, proved=proved))
            if proved and uses < 1:
                notes.append(f"match {k} round {number}: a capture with no relic_uses in its minute lines")
            if primary and proof["end_of_round"]:
                notes.append(f"match {k} round {number}: a capture message and the timeout's End of Round both seen")
            if not proved and (uses or proof["opens"]):
                notes.append(f"match {k} round {number}: the relic was opened ({proof['opens']} casts, {uses} "
                             "relic_uses) with no capture")
    n = len(rounds)
    yellow = sum(1 for r in rounds if r["gate_destroyed_ms"][YELLOW] >= 0)
    chamber = sum(1 for r in rounds if r["gate_destroyed_ms"][CHAMBER] >= 0)
    captures = sum(1 for p in proofs if p["proved"])
    if n < 6:
        problems.append(f"{n} rounds in the series, fewer than 6")
    if 2 * yellow < n:
        problems.append(f"the yellow gate fell in {yellow} of {n} rounds, under half")
    if 2 * chamber < n:
        problems.append(f"the chamber fell in {chamber} of {n} rounds, under half")
    if not captures:
        problems.append("no relic capture proved in the series")
    return dict(ok=not problems, problems=problems, notes=notes, rounds=n, yellow=yellow, chamber=chamber,
                relic_captures=captures, relic=proofs)


PMON_TOTAL = re.compile(r"(\d+(?:\.\d+)?)s \|.*-\s+Total\s+: Total\s*$")


def pmon_total(log_text):
    """Seconds in the last `playerbots pmon` PrintStats "Total: Total" line: the bots' whole UpdateAIInternal time."""
    total = None
    for line in log_text.splitlines():
        match = PMON_TOTAL.search(line)
        if match:
            total = float(match.group(1))
    return total


def pmon_top(stats, n=5):
    """The n most expensive names in a pmon_total.json (every metric but the totals and factory work), each name's
    stacks summed: `stack` keeps a row per caller stack, and a value split over many stacks is still one cost."""
    totals = {}
    for metric in stats.get("metrics", []) if isinstance(stats, dict) else []:
        if not isinstance(metric, dict) or metric.get("type") in ("Total", "RndBot"):
            continue
        for row in metric.get("rows") or []:
            if isinstance(row, dict) and isinstance(row.get("name"), str) and _count(row.get("totalTime")):
                key = (metric.get("type"), row["name"].split(" [", 1)[0])
                totals[key] = totals.get(key, 0) + row["totalTime"]
    ranked = sorted(totals.items(), key=lambda item: (-item[1], item[0][1]))
    return [name for (_, name), _ in ranked[:n]]


def bot_seconds(o):
    """Fixtures x the trial's elapsed seconds (ruling F7, review fix 1): the window pmon covers, from the reset just
    before `dojo sota start` to the `stack` after the cleanup, the same kind of window for SotA and the AB baseline."""
    try:
        return len(o["fixtures"]) * o["elapsed_ms"] / 1000.0 if _count(o["elapsed_ms"]) else 0.0
    except (KeyError, TypeError):
        return 0.0


def pmon_rate(total, o):
    seconds = bot_seconds(o)
    return total / seconds if _number(total) and seconds > 0 else None


def pmon_verdict(sa_total, ab_total, top_names):
    """R17: SotA's pmon cost (per bot-second of the case) within 1.25 x the same fixtures' AB match, and no sota*
    work among pmon's most expensive names."""
    problems, ratio = [], None
    if not (_number(sa_total) and _number(ab_total)) or sa_total < 0 or ab_total <= 0:
        problems.append("pmon totals missing for SotA or the AB baseline")
    else:
        ratio = sa_total / ab_total
        if ratio > PMON_MARGIN:
            problems.append(f"SotA costs {ratio:.2f} x the AB baseline per bot-second, above {PMON_MARGIN} x")
    top = [name for name in top_names or [] if isinstance(name, str)]
    ours = [name for name in top if name.startswith("sota")]
    if ours:
        problems.append("SotA work in pmon's top 5: " + ", ".join(ours))
    return dict(ok=not problems, problems=problems, sa=sa_total, ab=ab_total, ratio=ratio, margin=PMON_MARGIN, top=top)


def _minute(fields):
    line = {key: int(fields[key]) for key in ("instance", "round", "live_s", *COUNTERS, "driven", "crewed")}
    line["phase"], line["attackers"] = fields["phase"], fields["attackers"]
    if line["phase"] not in ("warmup", "live", "ended") or line["attackers"] not in (*SIDES, "none"):
        raise ValueError("unknown phase or side")
    gates = dict(part.partition(":")[::2] for part in fields["gates"].split(","))
    banners = dict(part.partition(":")[::2] for part in fields["banners"].split(","))
    destroyed = [] if fields["destroyed"] == "none" else fields["destroyed"].split("+")
    if (list(gates) != list(GATES) or list(banners) != list(BANNERS) or not set(destroyed) <= set(GATES)
            or not set(banners.values()) <= {*SIDES, "none"}):
        raise ValueError("unknown gate or banner")
    line.update(gates={name: int(value) for name, value in gates.items()}, destroyed=destroyed, banners=banners)
    return line


def minute_lines(log_text, instance):
    """The native `sota_minute` lines (R13, SotaPlan.cpp FormatMinute) for one battleground instance, parsed. The
    counters restart with each line; a line cut short or from another instance is skipped."""
    lines = []
    for raw in log_text.splitlines():
        at = raw.find("sota_minute ")
        if at < 0:
            continue
        fields = {}
        for token in raw[at + len("sota_minute "):].split():
            key, sep, value = token.partition("=")
            if sep:
                fields[key] = value
        try:
            line = _minute(fields)
        except (KeyError, ValueError):
            continue
        if line["instance"] == instance:
            lines.append(line)
    return lines


def region_summary(o):
    """The carried region receipt (Tasks 6-7), diagnostic only: how long tracked regions were Unknown, and how long
    a known one differed from RegionOf where the bot stood, per round."""
    fixtures = len(o["fixtures"])
    summary = []
    for r in o["rounds"]:
        unknown, mismatch = r["regions"]["unknown_ms"], r["regions"]["mismatch_ms"]
        live = max(r["end_ms"], 0)
        summary.append(dict(round=r["round"], unknown_ms=sum(unknown), unknown_ms_max=max(unknown, default=0),
                            unknown_share=sum(unknown) / (fixtures * live) if fixtures and live else 0.0,
                            mismatch_ms=sum(mismatch), mismatch_ms_max=max(mismatch, default=0)))
    return summary


def fixture_names():
    return {NAMES[side] + "abcdefghijklmno"[slot]: CLASSES[side][slot] for side in SIDES for slot in range(SLOTS)}


def validate_fixture(fixture):
    """The SotA checkpoint's receipt: the 30 synthetic fixtures, level 80, of their slot's class, on one account."""
    if not isinstance(fixture, dict) or fixture.get("kind") != "dojo-sota-fixture" or fixture.get("format") != 1:
        raise world.WorldError("the SotA checkpoint has no receipt for its 30 fixtures; archive it and prepare again")
    expected = fixture_names()
    rows, account = fixture.get("characters"), fixture.get("account")
    if not _count(account, 1) or not isinstance(rows, list) or len(rows) != len(expected):
        raise world.WorldError("the SotA checkpoint needs exactly 30 synthetic fixtures")
    names, guids = set(), set()
    for row in rows:
        if (not isinstance(row, dict) or row.get("name") not in expected or row["name"] in names
                or not _count(row.get("guid"), 1) or row["guid"] in guids
                or type(row.get("cls")) is not int or row["cls"] != expected[row["name"]]
                or type(row.get("level")) is not int or row["level"] != 80
                or type(row.get("account")) is not int or row["account"] != account):
            raise world.WorldError("the SotA checkpoint has an invalid synthetic fixture")
        names.add(row["name"])
        guids.add(row["guid"])


def roster(layout):
    """The prepared fixtures as the stopped realm's databases hold them."""
    client = mysql.Client(layout, layout.server.root_cnf)
    account = client.query("SELECT id FROM account WHERE username = 'RNDBOTDOJO';", database=layout.schemas["auth"])
    listed = ", ".join(mysql.sql_literal(name) for name in fixture_names())
    rows = client.query(f"SELECT guid, name, class, level, account FROM characters WHERE name IN ({listed}) "
                        "ORDER BY guid;", database=layout.schemas["characters"])
    return dict(kind="dojo-sota-fixture", format=1, account=int(account[0][0]) if len(account) == 1 else 0,
                characters=[dict(guid=int(guid), name=name, cls=int(cls), level=int(level), account=int(owner))
                            for guid, name, cls, level, owner in rows])


def parse_status(reply):
    rows = [line.removeprefix("dojo-sota ") for line in reply.splitlines() if line.startswith("dojo-sota ")]
    if len(rows) != 1:
        raise world.WorldError("native SotA observation missing or ambiguous")
    value = json.loads(rows[0])
    if not isinstance(value, dict) or value.get("kind") != "dojo-sota-observation" or value.get("format") != 1:
        raise world.WorldError("unsupported SotA observation")
    return value


def prepare_fixture(layout, log=print):
    """Restore the proven SotA checkpoint, or prepare the 30 fixtures once through `dojo sota prepare` and save it."""
    checkpoint = FixtureCheckpoint(layout, name="sota-fixture", validate=validate_fixture)
    prepared = checkpoint.restore()
    if prepared is None:
        world.start(layout, log=log)
        with world.ra(layout) as client:
            reply = client.command("dojo sota prepare")
            if "dojo sota: started" not in reply:
                raise world.WorldError(f"SotA fixture preparation refused: {reply}")
            deadline, ready = time.monotonic() + PREPARE_S, False
            for _ in range(max_polls(PREPARE_S, 1)):
                if time.monotonic() >= deadline:
                    break
                status = parse_status(client.command("dojo sota status"))
                if status.get("state") == "failed":
                    raise world.WorldError(f"SotA fixture preparation failed: {status.get('failure')}")
                if status.get("state") == "prepared":
                    ready = True
                    break
                time.sleep(1)
            if not ready:
                client.command("dojo sota abort")
                raise world.WorldError("SotA fixture preparation timed out")
        world.stop(layout, log=log)
        prepared = roster(layout)
        checkpoint.save(prepared)
    return prepared, checkpoint.digest(checkpoint.receipt)


def plan(*, size, matches, negative, ab_baseline, probe, switch_off=True, led=True):
    """The cases, in order: [probe], the positive matches, [the no-strand control], [the switch-off control], [the led
    case], [the AB baseline]."""
    if size not in THRESHOLDS:
        raise LayoutError("SotA acceptance runs 7v7 or 15v15")
    if type(matches) is not int or not 0 <= matches <= 10:
        raise LayoutError("--matches must be 0-10")
    if ab_baseline and size != 15:
        raise LayoutError("the AB baseline is 15v15 (AB needs 8 a side); pass --no-ab-baseline with --size 7")
    cases = [dict(name="probe", bg="sa", mode="probe")] if probe else []
    cases += [dict(name=f"sa-normal-{k}", bg="sa", mode="normal") for k in range(1, matches + 1)]
    if negative:
        cases.append(dict(name="sa-negative", bg="sa", mode="negative"))
    if switch_off:
        cases.append(dict(name="sa-off", bg="sa", mode="normal", control="off"))
    if led:
        cases.append(dict(name="sa-led", bg="sa", mode="led"))
    if ab_baseline:
        cases.append(dict(name="ab-normal", bg="ab", mode="normal"))
    if not cases:
        raise LayoutError("nothing to run: choose --probe, at least one match, a control, the led case or the AB "
                          "baseline")
    return cases


def judge(report):
    """`ok`: every planned case passed, the series and the cost passed where they apply, and the realm stopped. The
    series and the cost are enforced only for a full 15v15 run (ruling F6); a probe-only run is its probe."""
    cases = report["cases"]
    enforced = report["size"] == 15 and report["matches"] >= 3 and report["ab_baseline"]
    if enforced:
        positives = [c for c in cases if c.get("bg") == "sa" and c.get("mode") == "normal" and not c.get("control")]
        report["series"] = series_verdict(positives)
        baseline = next((c for c in cases if c.get("bg") == "ab"), {})
        rates = [(c.get("pmon") or {}).get("rate") for c in positives]
        worst = max(rates) if rates and all(_number(rate) for rate in rates) else None
        top = sorted({name for c in positives for name in (c.get("pmon") or {}).get("top") or []})
        report["pmon"] = pmon_verdict(worst, (baseline.get("pmon") or {}).get("rate"), top)
    else:
        report["series"] = dict(skipped=True, reason=SKIPPED)
        report["pmon"] = dict(skipped=True, reason=SKIPPED)
    report["ok"] = (len(cases) == len(report["planned"]) and all(c.get("ok") is True for c in cases)
                    and (not enforced or (report["series"]["ok"] and report["pmon"]["ok"]))
                    and report["stopped"] is True)


def pvpstats(layout, o):
    """Battleground.StoreStatistics' per-player SotA counters (attr_1 demolishers destroyed, attr_2 gates destroyed),
    a second receipt beside the observer's, by side. The core writes them only at a real end."""
    if o.get("bg") != "sa" or o.get("ended") is not True:
        return None
    sides = {f["guid"]: f["side"] for f in o["fixtures"]}
    totals = dict(players=0, demolishers_destroyed=dict.fromkeys(SIDES, 0), gates_destroyed=dict.fromkeys(SIDES, 0))
    try:
        rows = mysql.Client(layout, layout.server.root_cnf).query(
            "SELECT character_guid, attr_1, attr_2 FROM pvpstats_players "
            "WHERE battleground_id = (SELECT MAX(id) FROM pvpstats_battlegrounds);",
            database=layout.schemas["characters"])
        for guid, demolishers, gates in rows:
            side = sides.get(int(guid))
            if side:
                totals["players"] += 1
                totals["demolishers_destroyed"][side] += int(demolishers)
                totals["gates_destroyed"][side] += int(gates)
    except (mysql.MysqlError, OSError, ValueError) as error:
        return dict(error=str(error))
    return totals


def _pmon(text, stats_path, o, started_at):
    stats = None
    if stats_path is not None:
        try:
            stats = json.loads(stats_path.read_text(encoding="utf-8"))
        except ValueError:
            stats = None
    fresh = (isinstance(stats, dict) and stats.get("enabled") is True and _count(stats.get("generatedAt"))
             and stats["generatedAt"] >= int(started_at))
    total = pmon_total(text) if fresh else None
    return dict(total_s=total, bot_seconds=bot_seconds(o), rate=pmon_rate(total, o),
                top=pmon_top(stats) if fresh else [], sample="ok" if fresh else "missing or stale")


def native_bool(value, default=False):
    """A .conf value as ConfigMgr::GetOption<bool> reads it (StringTo<bool>): 1, y, yes, on, true are on and 0, n, no,
    off, false are off, the words in any case; a missing or unparsable value is the compiled default."""
    if value is None:
        return default
    if value == "1" or value.lower() in {"y", "yes", "on", "true"}:
        return True
    if value == "0" or value.lower() in {"n", "no", "off", "false"}:
        return False
    return default


def switch_on(layout, log):
    """#593 review r2 N2, r3: Playerbots.SotaTactics reads its stock 1 before the run's preflight and before each case
    boots anything. A hard kill skips the switch-off control's `finally` and leaves the 0 it wrote: exactly that 0 is
    put back. A missing key (a broken render) or any other value stops the run as it is, naming the switch."""
    values = read_conf(layout.configs / PLAYERBOTS_CONF)
    if SWITCH not in values:
        raise LayoutError(f"{PLAYERBOTS_CONF} has no {SWITCH}: run `realm provision --configs-only` to render the "
                          "dojo's configs again")
    value = values[SWITCH]
    if value == "0":
        offline._set(layout, PLAYERBOTS_CONF, {SWITCH: SWITCH_ON})
        log(f"sota: {SWITCH} was 0, as an interrupted switch-off control leaves it; restored to {SWITCH_ON}")
        value = read_conf(layout.configs / PLAYERBOTS_CONF).get(SWITCH)
    if value != SWITCH_ON:
        raise LayoutError(f"{SWITCH} is {value!r}, not the stock {SWITCH_ON!r}: run `realm provision --configs-only` "
                          "to put the dojo's rendered configs back")


def control_layout(layout, path):
    """Codex P1: the switch-off control's layout, a copy of the case's that opts into CONTROL_OVERLAY, written to `path`
    beside the case's records. A layout with its own overlay cannot host it."""
    if layout.rules_overlay is not None:
        raise LayoutError(f"the switch-off control boots under the {CONTROL_OVERLAY!r} rules_overlay, but this layout "
                          f"already names {layout.rules_overlay!r}; run it with --no-switch-control")
    data = json.loads(Path(layout.path).read_text(encoding="utf-8"))
    data["rules_overlay"] = CONTROL_OVERLAY
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return load_layout(path)


def owner_offline(layout, log):
    """Review B I1: each boot of the dojo's realm waits for a live realm with nobody on it, as brc_stim's does."""
    if stopped := presence.owner_offline(layout, log, label="SotA acceptance"):
        raise world.WorldError(f"the live realm stops SotA acceptance before a boot: {stopped}")


def _observe(client, token, name, seconds, trace_path):
    """`dojo sota status` every POLL_S until the trial is done: at most `seconds`, and at most max_polls polls (R1).
    The trace keeps the first poll, every TRACE_EVERY-th, each change of state and the last (R2)."""
    observed, last = None, None
    deadline = time.monotonic() + seconds
    with trace_path.open("w", encoding="utf-8") as trace:
        for poll in range(max_polls(seconds, POLL_S)):
            if time.monotonic() >= deadline:
                break
            observed = parse_status(client.command("dojo sota status"))
            state = observed.get("state")
            done = state in {"done", "cleanup_failed"}
            if done or poll % TRACE_EVERY == 0 or state != last:
                trace.write(json.dumps(observed | {"observed_at": time.time()}, sort_keys=True) + "\n")
                trace.flush()
            if observed.get("token") != token:
                raise world.WorldError("SotA run token changed")
            if done:
                return observed
            last = state
            time.sleep(POLL_S)
    client.command("dojo sota abort")
    raise world.WorldError(f"SotA {name} deadline exceeded")


def _case(layout, spec, size, out, log):
    """One case on a freshly restored checkpoint and a fresh world, with pmon on from the start command to the end.
    Both boots (the checkpoint's, which may prepare, and the case's) wait for the owner to be offline, and the switch
    reads its stock 1 before either (N2). The switch-off control boots with Playerbots.SotaTactics = 0 under its
    reviewed overlay (Codex P1) and puts the stock 1 back whatever happens."""
    switch_on(layout, log)
    name, bg, mode = spec["name"], spec["bg"], spec["mode"]
    control = spec.get("control") == "off"
    booted = control_layout(layout, out / f"{name}-layout.json") if control else layout
    owner_offline(layout, log)
    _, digest = prepare_fixture(layout, log)
    candidate = raids.provenance(layout)
    case_size = 15 if bg == "ab" else size
    token = uuid.uuid4().hex
    playerbots = layout.configs / PLAYERBOTS_CONF
    try:
        if control:
            offline._set(layout, PLAYERBOTS_CONF, {SWITCH: "0"})
            if read_conf(playerbots).get(SWITCH) != "0":
                raise LayoutError("the switch-off control could not set Playerbots.SotaTactics = 0")
        owner_offline(layout, log)
        started_at = time.time()
        world.start(booted, log=log)
        # `pmon toggle` flips the monitor: read its state first (ruling F7) and only ever switch it on.
        # Its compiled default is off (PlayerbotAIConfig.cpp).
        pmon_on = native_bool(read_conf(playerbots).get("Playerbots.PerfMonEnabled"))
        with world.ra(layout) as client:
            if not pmon_on:
                client.command("playerbots pmon toggle")
            client.command("playerbots pmon reset")
            reply = client.command(f"dojo sota start {token} {case_size} {mode} {bg}")
            if "dojo sota: started" not in reply:
                raise world.WorldError(f"SotA admission refused: {reply}")
            log(f"sota {name}: observing")
            observed = _observe(client, token, name, DEADLINE_S["probe" if mode == "probe" else bg],
                                out / f"{name}.jsonl")
            client.command("playerbots pmon stack")
        world.stop(booted, log=log)
    finally:
        if control:
            offline._set(layout, PLAYERBOTS_CONF, {SWITCH: SWITCH_ON})
    logs = {}
    for filename in ("Server.log", "Playerbots.log", "pmon_total.json"):
        path = layout.logs / filename
        if path.is_file() and path.stat().st_mtime >= started_at:
            shutil.copyfile(path, out / f"{name}-{filename}")
            logs[filename] = raids.fingerprint(out / f"{name}-{filename}")
    text = (out / f"{name}-Playerbots.log").read_text(encoding="utf-8", errors="replace") if "Playerbots.log" in logs else ""
    case = dict(spec, size=case_size, token=token, fixture_checkpoint_sha256=digest, source=candidate, logs=logs,
                observation=observed, **verdict(observed, token=token, mode=mode, size=case_size, bg=bg,
                                                control=control))
    if mode != "probe":
        stats = out / f"{name}-pmon_total.json" if "pmon_total.json" in logs else None
        case["pmon"] = _pmon(text, stats, observed, started_at)
    if not case["plumbing_problems"] and bg == "sa" and mode != "probe":
        case["minutes"] = minute_lines(text, observed["instance"])
        case["landings"] = {kind: sum(m[f"landed_{kind}"] for m in case["minutes"]) for kind in ("jump", "teleport")}
        case["regions"] = region_summary(observed)
        case["pvpstats"] = pvpstats(layout, observed)
    return case


def _save_source(out, source):
    """source.json, whole or not at all: which build a run was that is killed before its report. A run that can't write
    it plays nothing."""
    written = out / "source.json.tmp"
    with written.open("w", encoding="utf-8") as kept:
        kept.write(json.dumps(dict(kind="dojo-sota-source", source=source), indent=2) + "\n")
        kept.flush()
        os.fsync(kept.fileno())  # on the disk first, so that a power loss leaves no half of it
    os.replace(written, out / "source.json")


def run(layout, *, size=15, matches=3, negative=True, ab_baseline=True, probe=False, switch_off=True, led=True,
        log=print):
    cases = plan(size=size, matches=matches, negative=negative, ab_baseline=ab_baseline, probe=probe,
                 switch_off=switch_off, led=led)
    if world.running(layout):
        raise world.WorldError(f"SotA acceptance requires a stopped dedicated dojo realm{world.given_text(layout)}")
    # #593 review r3, D1: the preflight's rules check refuses the 0 a killed switch-off control leaves, so it is put
    # back first.
    switch_on(layout, log)
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    configured = json.loads((Path(layout.roots["build"]) / "dojo-configure.json").read_text(encoding="utf-8"))
    if not configured.get("offline_acceptance"):
        raise LayoutError("SotA acceptance requires the synthetic-fixture OfflineAcceptance build")
    source = raids.provenance(layout)
    if read_conf(layout.configs / "modules/mod_leeroy.conf").get("Leeroy.Enable") != "0":
        raise LayoutError("provision the disabled synthetic guild first")
    # Review m2 (Task 12): a live leave puts the battleground in the free-slot queue; only an empty queue keeps it shut.
    bots = read_conf(layout.configs / "modules/playerbots.conf")
    if bots.get("Playerbots.RandomBotJoinBG") != "0" or bots.get("Playerbots.RandomBotAutoJoinBG", "0") != "0":
        raise LayoutError("random bots must not queue for battlegrounds in the dojo")
    offline._fixture_accounts(layout, log)
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + "-sota-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    _save_source(out, source)
    report = dict(kind="dojo-sota-acceptance", format=1, ok=False, source=source, preflight=preflight, size=size,
                  matches=matches, negative=negative, ab_baseline=ab_baseline, probe=probe, switch_off=switch_off,
                  led=led,
                  planned=[case["name"] for case in cases], cases=[], stopped=False, out=str(out))
    try:
        for spec in cases:
            case = _case(layout, spec, size, out, log)
            report["cases"].append(case)
            log(f"sota {case['name']}: {'passed' if case['ok'] else 'FAILED'}")
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError, conf.ConfError) as error:
        report["error"] = str(error)
    finally:
        try:
            if world.running(layout):
                world.stop(layout, log=log)
            report["stopped"] = not world.running(layout)
        except (world.WorldError, RaError, OSError) as error:
            report["shutdown_error"] = str(error)
        judge(report)
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
