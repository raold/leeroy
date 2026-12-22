"""A dungeon-clear-led party crosses Naxxramas' Living Poison hall: crossing, resting and raising in its lanes.

The owner's live run (2026-12-05) lost 9 members and logged 5-12 `living_poison_minute hit_events` a minute with
mod-leeroy's hazard exit live, while single-bot dojo replays had claimed 0. The earlier gates used one bot behind a
teleporting leader; this one runs the production path: an online owner in the group, nine geared bots under him,
`dc on` with the elected tank, mod-leeroy enabled for the synthetic guild, and Smart Rest on as live runs it.

The same fixture judges any candidate build. A build without the fix is expected to fail and its numbers are kept
as a baseline; only the candidate's pass is a result.

`clouds` is the humanizer's urgent case, in the same instance but away from the lanes: the party fights a training
dummy on the clear's way out of the hall while Grobbulus's real poison cloud is set under every member, round after
round. A static ground zone with no landing deadline is where mod-leeroy's hazard exit waits the humanizer's urgent
delay, and the run loads no mechanic table, so the exit is the only thing of mod-leeroy that moves a member out, with
every stock combat strategy on. It passes with no death and every exposure answered (each member left each cloud
while its poison was on); the humanizer A/B (`humanizer-ab --case poison-clouds`) judges the rest.

`follow` is the humanizer's follow case. Its follow delay holds a member of the owner's group that stands while its
formation spot moves off, but only through playerbots' own follow under him and never while a walking hazard is in the
member's snapshot, so neither the crossing (dungeon-clear moves the members, and the slimes walk) nor a spot near the
lanes can show it. Here the members take his addN habits (mod-leeroy's RaidHabits: him as master, stock follow, the
arrow formation) and no clear; once Patchwerk is dead the party is set down in his room, about 100 yards from every
lane, and the owner walks a leg of about 15 yards, stands 8 s, and walks the next, 8 legs out and back. Each leg times
every member at rest when he set out to its first move, from his first step and from its own fall-behind (the last
tick stock follow's own test turned true before it: its formation spot beyond the stop), and keeps apart a leg whose
spot came back inside the stop and stayed (`arrived`: nothing to follow), with what kept the member busy and the casts
it began in its hold (follow_start). It passes with no death and members following every leg (at most 2% of the timed
starts never moved); the humanizer A/B (`humanizer-ab --case poison-follow`) reads the rest.

`lead-cross` is the owner's own lead, the hold the 2026-12-19 report found. The hazard filter held his party at the
hall's ledge while slimes walked: the spot pickers had clamped the bots onto it, and the navmesh cut every straight leg
toward him. Here the members take his addN habits with no clear. He stands across the trench east of the lanes' ends,
and each member stands where the core's own clamp (CheckCollisionAndGetValidCoords) from its start on the hall's floor
toward him stops, against the trench's ledge, with lane 1's slimes within 20 yards. The party is set down only once a
slime walks lane 1 between LEDGE_SLIME_FROM_YARDS and LEDGE_SLIME_TO_YARDS from its head, within the moving leg's 20
yards of the clamps (a fresh instance's lanes start 5 s after it loads, and a lead begun at once met no slime near the
clamps); none in time fails the run (`lead_slime_not_seen`). He stands there LEAD_STAND_MS, then walks to (3050, -3136);
the walk round to him goes through the trench's south end. He is unattackable, so no slime blows up on him. It passes
with:
- no hit and no death;
- no member held for more than 3 s in a row: standing still while stock follow wanted it to move, as the fixture sees
  it, and mod-leeroy's own `living_poison_routes hold_max_ms` when the build logs it;
- every member within 10 yards of him within 15 s of his stop.
The run measured something only if at least LEAD_MIN_LEDGE members stood against the ledge when the lead began (their
straight raycast 4 yards toward their own follow spot came back cut short), he stood LEAD_STAND_MS before he walked, he
reached his stop, and mod-leeroy's own routes lines
show the navmesh refusal: a path the navmesh cut short (`PATHFIND_INCOMPLETE` in `rejected_types`, with
`path_rejected`) and, on a build that logs `yielded`, a walk given back (`yielded` above 0), the fix's own effect. The
gate is a red baseline (`gate(baseline=True)`: a build without the fix, fc56544b, fails on a
hold or on reaching him) and then 3/3 passes on the candidate.
"""
import json
import math
from pathlib import Path
import re
import time
import uuid

from . import mysql, offline, raids, world
from .layout import LayoutError, read_conf
from .mechanics import MechanicConnection
from .ra import RaError

CASES = ("cross", "rest", "rez", "rez-dc", "rez-solo", "clouds", "follow", "lead-cross")
# The clouds case: DojoPoison.cpp's CloudRounds rounds of one cloud under each of the 9 members. The observation must
# show every round placed (8 members alive at least), the cloud's poison seen, no summon refused and at most
# CLOUD_MAX_UNSTARTED clouds whose poison never began. The fight is a covariate (combat and dummy shares), not a gate:
# mod-leeroy's hazard exit runs out of combat too.
CLOUD_ROUNDS = 8
CLOUD_MIN_PLACED = CLOUD_ROUNDS * 8
CLOUD_MAX_UNSTARTED = 2
# A member that stays in a cloud until it goes fails its exposure; a few such can be a channel that holds the member
# where it stands (a hazard exit never interrupts a cast for a zone that stays), so the case fails only above this
# share of its exposures.
CLOUD_STAYED_SHARE = 0.02
# An exposure with no answer (a member that never moved, or never left) counts in the quantiles at the cloud's life
# less its first second: it stood there at least that long.
STAYED_MS = 7000
# The follow case: DojoPoisonGeometry.h's WalkLegs legs, each followed by DojoPoison.cpp's WalkStopMs stop. A start that
# never moved before the next leg counts in the quantiles above every measured start (follow_still_ms), and the case
# fails only above this share of the timed starts (a member a wall or a stuck path holds, as a channel holds one in a
# cloud).
FOLLOW_LEGS = 8
FOLLOW_STILL_SHARE = 0.02
# The lead-cross case (DojoPoison.cpp's LeadTick, DojoPoisonGeometry.h's Lead* rules):
# - at least LEAD_MIN_LEDGE of the 9 members stand against the ledge when he sets out, else the run met no navmesh
#   refusal and measured nothing;
# - no member is held longer than LEAD_HOLD_LIMIT_MS in a row;
# - every member comes within LEAD_NEAR_YARDS of him within LEAD_NEAR_WITHIN_MS of his stop.
LEAD_MIN_LEDGE = 5
# He stands across the trench this long before he walks (DojoPoisonGeometry.h, LeadStandMs).
LEAD_STAND_MS = 10000
# Each member's track of the lead: one sample a second for the whole lead (DojoPoison.cpp, LeadTrackMs), the
# fixture's own view of the member at that tick (where it stands, its spline and where it goes, its motion type,
# FollowBusy's bits and stock follow's test, the nearest living slime in yards and its lane 1-3, 0 on none, and the
# living slimes within the moving leg's 20 yards). For reading what moved or held the party, never for the verdict.
LEAD_TRACK_MS = 110000
LEAD_TRACK_EVERY_MS = 1000
# The party is set down while a slime walks lane 1 this far from its head (DojoPoisonGeometry.h, LedgeSlimeFromYards).
LEDGE_SLIME_FROM_YARDS = 30.0
LEDGE_SLIME_TO_YARDS = 33.0
LEAD_HOLD_LIMIT_MS = 3000
LEAD_NEAR_YARDS = 10.0
LEAD_NEAR_WITHIN_MS = 15000
# The lead route's clear at set-down (2026-12-22, DojoPoisonGeometry.h InLeadBand): the trash within 25 yards of his
# own path or the segment from his stand to his stop, and within 40 of his stop, killed; none alive when the lead began.
LEAD_ROUTE_CLEAR_YARDS = 25.0
LEAD_STOP_CLEAR_YARDS = 40.0
# PathGenerator's PATHFIND_NORMAL alone: a whole navmesh path (no shortcut, partial or straight line without a tile).
LEAD_ROUTE_PATH_NORMAL = 1
# mod-leeroy's per-minute `living_poison_routes` fields that the lead-cross case reads: the longest hold is a maximum
# over the windows, the rejected path types an OR, the rest are sums. `path_rejected`, `rejected_types` and `waits`
# (each answer that held a member where it stood) are logged by every build; the hold, yield and skip counts by newer
# builds only.
ROUTE_SUMS = ("path_rejected", "waits", "held_refused", "held_shut", "held_threat", "yielded", "yielded_shut",
              "ray_skipped")
ROUTE_KEYS = ("routes_windows", "hold_max_ms", "rejected_types") + ROUTE_SUMS
# The core's PathType bit for a path the navmesh cut short (PathGenerator.h's PATHFIND_INCOMPLETE): in `rejected_types`,
# a candidate the filter refused because a wall or a ledge stopped the straight walk before it.
PATHFIND_INCOMPLETE = 0x04
REZ_CASES = ("rez", "rez-dc", "rez-solo")
# The cases that gate group rez's start check. `rez` switches dungeon-clear off once the body lies, so its own rez cannot
# reach the body first; playerbots' own rez still can with the party this near, so a `rez` set passes only if group rez
# started a cast in at least two thirds of its runs (rez_exercised_needed). `rez-solo` holds every run to one. `rez-dc`
# keeps dungeon-clear leading throughout and is outcome-only: the body raised and no slime hit, whoever cast.
START_CASES = ("rez", "rez-solo")


def rez_exercised_needed(runs):
    """The `rez` runs in which group rez must start a cast for the set to pass: two thirds, rounded up."""
    return (2 * runs + 2) // 3


def exercise_problems(case, exercised, runs):
    """The set's problem when too few `rez` runs exercised group rez's start check (the gate and the campaign)."""
    needed = rez_exercised_needed(runs)
    if case != "rez" or exercised >= needed:
        return []
    return [f"group rez cast in {exercised} of {runs} runs, under the {needed} needed: the rez case did not exercise "
            "its start check"]


# rez-solo: the body must be up within this long after it fell. #544's dc-off hall replay raises every body within 12 s
# with its rezzers starting beside it; here the nearest rezzer starts about 66 yards away, and taking the whole of that
# at the 7 yd/s run speed adds 10 s (a cast spot can lie past the body). Two lane waves (a slime every 5 s per head)
# cover a start refused for one passing slime, and 3 s cover group rez's 1 s pass, the walk-in hold and the accept.
RAISE_BOUND_MS = 35000
# The raise must be group rez's own: a paired group rez start on the staged body (DojoPoison.cpp `Victim`) whose cast
# completes (at_ms + cast_ms) at most RAISE_EARLY_MS after the raise and at most RAISE_LATE_MS before it. Early: the
# fixture's clock moves once a world tick (the gate allows up to 1 s between samples, typically about 0.1 s) and a cast
# never ends before its prepared cast time out of combat. Late: the dead bot accepts on its next AI tick once the request
# lands (playerbots' `resurrect request` -> `accept resurrect`); the receipts show 92-112 ms, and 3 s covers a slow or
# held tick. A raise outside every such window came some other way (a corpse run, a self-rez), not from group rez.
# From core #28716 an accept during the corpse-reclaim delay is refused and playerbots #3116 holds it until the delay
# ends, which at the stock Death.CorpseReclaimDelay.PvE = 1 raised every body 29 s after it fell, ~14 s after the cast.
# The windows stay: the dojo runs live's PvE = 0 (scripts/dojo/training-rules.json), so the accept follows the cast.
VICTIM_SLOT = 7
RAISE_EARLY_MS, RAISE_LATE_MS = 500, 3000


def group_raise_lag(starts, raised_ms):
    """Milliseconds from the matching group rez cast's completion to the raise, or None when no cast explains it."""
    lags = [raised_ms - (s["at_ms"] + s["cast_ms"]) for s in starts
            if s.get("target") == VICTIM_SLOT and type(s.get("at_ms")) is int and type(s.get("cast_ms")) is int]
    lags = [lag for lag in lags if -RAISE_EARLY_MS <= lag <= RAISE_LATE_MS]
    return min(lags, key=abs) if lags else None
PARK_FRACTION = 0.90
MIN_RUNS = 3
# Script indices of the encounters the setup sets DONE: the DojoNaxxPass prerequisites plus Gothik (11) and Patchwerk
# (0, killed as setup: a live clear crosses the hall for Grobbulus with him dead). The mask is in DBC order: bits 0-7
# and Patchwerk's bit 9.
SETUP_DONE = (0, 3, 4, 5, 6, 7, 8, 10, 11)
SETUP_MASK = 0x2FF
LATCH_SAMPLES = 20
# The first rest must hold at least this long: in 10 s two waves of every lane pass any point of it (one every 5 s),
# and the stimulus' food-cheat recovery (mana 5% -> full at 5% a second) holds a real rest for about 20 s, so a shorter
# first rest is a flickering latch, not a rest under the slimes.
REST_MIN_MS = 10000
# Every living member must reach the lanes' end no later than this after the leader does (a 20 s food-cheat drink, the
# walk and a margin): DojoPoisonGeometry.h's CrossWindowMs, which the native fixture ends the crossing on.
CROSS_WINDOW_MS = 45000
# A group rez start is the latest `dojo_poison_rez_start` line before group rez's own `group_rez_cast` line with the
# same caster guid, body guid and spell (the start is logged inside the CastSpell call group rez logs right after; the
# log's order is the time order). A cast line with no such start, or a start id that the log and the observation do
# not both carry, is plumbing: never an "other" start.
KEY_VALUE = re.compile(r"(\w+)=(\S+)")
GROUP_REZ_CAST = re.compile(r"\bgroup_rez_cast guid=")


def _fields(line):
    return {key: value for key, value in KEY_VALUE.findall(line)}


def finished_in_window(crossed_ms, leader_ms, window_ms=CROSS_WINDOW_MS):
    """As Dojo::Poison::FinishedInWindow: the member reached the lanes' end, no later than the window after the leader."""
    return type(crossed_ms) is int and crossed_ms >= 0 and type(leader_ms) is int and crossed_ms <= leader_ms + window_ms


def log_counts(text, instance):
    """What mod-leeroy's own log says about the measured instance: only counts and codes are read. Also which native rez
    starts were group rez's own (GROUP_REZ_CAST's pairing above), and the routes of the lead alone (`lead_routes`): the
    lead-cross fixture flushes mod-leeroy's minute counts at each edge of its lead and marks the edge after the flush,
    so the routes lines between one begin and one end mark of the instance count the lead and nothing else (None
    without exactly that pair)."""
    windows, blocked, refused, group_rez, logged, unpaired, spots, routes = [], {}, {}, [], [], 0, [], []
    marks, lead_lines = [], []
    starts = []  # (line index, fields) of the native rez starts not yet claimed
    for index, line in enumerate(text.splitlines()):
        if "living_poison_minute" in line:
            f = _fields(line)
            try:
                if f.get("map") == "533" and int(f["instance"]) == instance:
                    windows.append(dict(window_ms=int(f["window_ms"]), hit_events=int(f["hit_events"]),
                                        bot_samples=int(f["bot_samples"]), hazard_samples=int(f["hazard_samples"])))
            except (KeyError, ValueError):
                continue
        elif "living_poison_routes" in line:
            f = _fields(line)
            if f.get("map") == "533" and f.get("instance", "").isdigit() and int(f["instance"]) == instance:
                routes.append(f)
                if marks == ["begin"]:
                    lead_lines.append(f)
        elif "dojo_poison_lead_mark" in line:
            f = _fields(line)
            if f.get("map") == "533" and f.get("instance", "").isdigit() and int(f["instance"]) == instance:
                marks.append(f.get("at"))
        elif "group_rez_blocked" in line:
            reason = _fields(line).get("reason")
            if reason:
                blocked[reason] = blocked.get(reason, 0) + 1
        elif "group_rez_spot" in line:
            yards = _fields(line).get("yards", "")
            if yards.lstrip("-").isdigit():
                spots.append(int(yards))
        elif "group_rez_cast_refused" in line:
            result = _fields(line).get("result")
            if result:
                refused[result] = refused.get(result, 0) + 1
        elif "dojo_poison_rez_start" in line:
            f = _fields(line)
            if all(f.get(k, "").isdigit() for k in ("id", "caster_guid", "body_guid", "spell")):
                starts.append((index, f))
                logged.append(int(f["id"]))
            else:
                unpaired += 1
        elif GROUP_REZ_CAST.search(line):
            f = _fields(line)
            for j in range(len(starts) - 1, -1, -1):
                start = starts[j][1]
                if (start["caster_guid"], start["body_guid"], start["spell"]) == (f.get("guid"), f.get("body"), f.get("spell")):
                    group_rez.append(int(start["id"]))
                    del starts[j]
                    break
            else:
                unpaired += 1
    def either(values):
        found = 0
        for value in values:
            found |= value
        return found

    def totals(lines):
        def route(key, combine):
            values = [int(f[key]) for f in lines if f.get(key, "").isdigit()]
            return combine(values) if values else None
        return dict(routes_windows=len(lines), hold_max_ms=route("hold_max_ms", max),
                    rejected_types=route("rejected_types", either), **{key: route(key, sum) for key in ROUTE_SUMS})

    return dict(windows=len(windows), hit_events=sum(w["hit_events"] for w in windows), **totals(routes),
                lead_routes=totals(lead_lines) if marks == ["begin", "end"] else None,
                bot_samples=sum(w["bot_samples"] for w in windows),
                hazard_samples=sum(w["hazard_samples"] for w in windows),
                group_rez_blocked=blocked, group_rez_refused=refused, group_rez_start_ids=sorted(group_rez),
                group_rez_spot_yards=spots,
                rez_start_ids=sorted(logged), group_rez_unpaired=unpaired)


def _count(o, key):
    value = o.get(key)
    return value if type(value) is int and value >= 0 else None


CLOUD_COUNTS = ("rounds", "placed", "missing", "hits", "damage", "member_ticks", "combat_ticks", "dummy_ticks",
                "round_ms", "life_ms")
CLOUD_MEMBER_COUNTS = ("slot", "guid", "exposures", "answered", "stayed", "lost", "died", "clear", "unstarted",
                       "started_inside", "entries", "answer_ms", "answer_ms2", "inside_ms", "hits", "moved", "still",
                       "moving_at_start")
CLOUD_MEMBER_LISTS = ("answers", "moves", "estimates")
OUTCOMES = ("answered", "stayed", "lost", "died", "clear", "unstarted")
BEGUN_INSIDE = ("answered", "stayed", "lost", "died")


def clouds_valid(clouds):
    """The clouds block of the native observation, as DojoPoison.cpp's Status writes it, and consistent: each member's
    outcomes add up to its exposures, those begun inside to its started_inside count, its kept answers (exits) to its
    answered count and its kept first movements to its moved count (up to 64), its exposures begun inside and not
    lost to its movement counts, and the exposures to the clouds placed."""
    if not (isinstance(clouds, dict) and all(type(clouds.get(k)) is int and clouds[k] >= 0 for k in CLOUD_COUNTS)
            and type(clouds.get("aura_seen")) is bool and isinstance(clouds.get("members"), list)
            and len(clouds["members"]) == 9):
        return False
    for m in clouds["members"]:
        if not (isinstance(m, dict) and all(type(m.get(k)) is int and m[k] >= 0 for k in CLOUD_MEMBER_COUNTS)
                and all(isinstance(m.get(k), list) and all(type(a) is int and a >= 0 for a in m[k])
                        for k in CLOUD_MEMBER_LISTS)
                and sum(m[k] for k in OUTCOMES) == m["exposures"] and len(m["answers"]) == min(m["answered"], 64)
                and m["started_inside"] == sum(m[k] for k in BEGUN_INSIDE)
                and m["moved"] + m["still"] + m["moving_at_start"] == m["started_inside"] - m["lost"]
                and len(m["moves"]) == min(m["moved"], 64)
                and len(m["estimates"]) <= min(m["answered"], m["moved"] + m["still"])):
            return False
    return (sorted(m["slot"] for m in clouds["members"]) == list(range(9))
            and sum(m["exposures"] for m in clouds["members"]) == clouds["placed"]
            and clouds["combat_ticks"] <= clouds["member_ticks"] and clouds["dummy_ticks"] <= clouds["member_ticks"])


def _quantile(values, q):
    """The q-quantile (nearest rank) of `values`, None when empty."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered), max(1, math.ceil(q * len(ordered)))) - 1]


def clouds_summary(clouds):
    """The clouds block pooled over the members. Exposures are those with a verdict: begun inside and answered, stayed
    or died (a cloud that went early, one its member was already out of, or one whose poison never began has none).
    Answers (exits): count, mean, median and p90 ms; first movements (moves, each still exposure at its cloud's life):
    median and p90; members exposed: those a cloud began with inside it; entries (walks back in) per exposure; the
    fight's shares of member ticks."""
    members = clouds["members"]
    exposures = sum(m["answered"] + m["stayed"] + m["died"] for m in members)
    answered = sum(m["answered"] for m in members)
    answers = [a for m in members for a in m["answers"]]
    moves = [a for m in members for a in m["moves"] + [STAYED_MS] * m["still"]]
    ticks = clouds["member_ticks"]
    return dict(rounds=clouds["rounds"], placed=clouds["placed"], hits=clouds["hits"], damage=clouds["damage"],
                exposures=exposures, answered=answered, stayed=sum(m["stayed"] for m in members),
                lost=sum(m["lost"] for m in members), died=sum(m["died"] for m in members),
                clear=sum(m["clear"] for m in members), unstarted=sum(m["unstarted"] for m in members),
                exposed_members=sum(1 for m in members if m["started_inside"] > 0),
                answer_ms=sum(m["answer_ms"] for m in members) / answered if answered else None,
                answer_median_ms=_quantile(answers, 0.5), answer_p90_ms=_quantile(answers, 0.9),
                move_median_ms=_quantile(moves, 0.5), move_p90_ms=_quantile(moves, 0.9),
                moving_at_start=sum(m["moving_at_start"] for m in members),
                entries_per_exposure=sum(m["entries"] for m in members) / exposures if exposures else None,
                inside_ms_per_exposure=sum(m["inside_ms"] for m in members) / exposures if exposures else None,
                combat_share=clouds["combat_ticks"] / ticks if ticks else None,
                dummy_share=clouds["dummy_ticks"] / ticks if ticks else None)


FOLLOW_COUNTS = ("legs", "planned", "stop_ms", "member_ticks", "combat_ticks")
FOLLOW_MEMBER_COUNTS = ("slot", "guid", "starts", "moved", "still", "moving", "lost")
FOLLOW_ENDS = ("moved", "still", "moving", "lost")
# The fall-behind format (the instrument fix after 1215b): each member also counts its `arrived` legs and keeps a
# record of each closed start (DojoPoison.cpp's FollowRecord): its leg, how it ended, its time from his set-out
# (`setout_ms`: to its first move, or the leg's close), its own fall-behind (`fall_ms`, -1: its spot never passed the
# stop), whether it was carried over from the last leg (`carried`: at rest but already beyond the stop when he set out,
# its gate armed in that leg; its fall-behind is then 0), what kept it busy at its fall-behind (`busy_fall`) and over
# its hold (`busy_hold`: every kind seen from its fall-behind up to, not including, the tick that saw its first move,
# or to the leg's close; `busy_last_ms` the last such tick, -1 none), in DojoPoisonGeometry.h's bits, and the casts it
# began in that hold (the first FOLLOW_CASTS_KEPT, and `cast_count`). A block from before the fix has neither and is
# read from his set-out only.
FOLLOW_RECORD_ENDS = ("moved", "still", "arrived", "moving", "lost")
FOLLOW_TIMED_ENDS = ("moved", "still")
FOLLOW_KEPT = 64
FOLLOW_CASTS_KEPT = 4
BUSY_SEATED, BUSY_DRINKING, BUSY_CASTING, BUSY_CHANNELLING = 1, 2, 4, 8
BUSY_KINDS = dict(seated=BUSY_SEATED, drinking=BUSY_DRINKING, casting=BUSY_CASTING, channelling=BUSY_CHANNELLING)


def _follow_record_valid(r):
    if not (isinstance(r, dict) and type(r.get("leg")) is int and r["leg"] >= 0 and r.get("end") in FOLLOW_RECORD_ENDS
            and type(r.get("setout_ms")) is int and r["setout_ms"] >= 0
            and type(r.get("fall_ms")) is int and -1 <= r["fall_ms"] <= r["setout_ms"]
            and type(r.get("carried")) is bool
            and all(type(r.get(k)) is int and 0 <= r[k] <= 15 for k in ("busy_fall", "busy_hold"))
            and type(r.get("busy_last_ms")) is int
            and type(r.get("cast_count")) is int and isinstance(r.get("casts"), list)):
        return False
    # The hold's last busy tick lies in the hold: from the fall-behind, before the move's own tick (a never-moved
    # start's hold runs to the close); none exactly when nothing was seen there.
    last = r["busy_last_ms"]
    if (r["busy_hold"] == 0) != (last == -1) or (last != -1 and not (
            r["fall_ms"] <= last and (last < r["setout_ms"] if r["end"] == "moved" else last <= r["setout_ms"]))):
        return False
    # Carried over: beyond the stop since his set-out (fall-behind 0) and never back inside (not arrived).
    if r["carried"] and not (r["fall_ms"] == 0 and r["end"] in ("moved", "still", "lost")):
        return False
    casts = r["casts"]
    return (len(casts) == min(r["cast_count"], FOLLOW_CASTS_KEPT)
            and all(isinstance(c, dict) and type(c.get("spell")) is int and c["spell"] > 0
                    and type(c.get("at_ms")) is int and r["fall_ms"] <= c["at_ms"] <= r["setout_ms"] for c in casts))


def _follow_records_valid(m):
    """A member's fall-behind fields: its arrived count, and one valid record per closed start (up to FOLLOW_KEPT)
    whose ends make its counts and whose moved times are its kept first moves."""
    records = m.get("records")
    closed = m["starts"] - m["open"]
    if not (type(m.get("arrived")) is int and m["arrived"] >= 0 and isinstance(records, list)
            and len(records) == min(closed, FOLLOW_KEPT) and all(_follow_record_valid(r) for r in records)):
        return False
    if closed <= FOLLOW_KEPT and any(sum(1 for r in records if r["end"] == e) != m[e] for e in FOLLOW_RECORD_ENDS):
        return False
    moved = [r["setout_ms"] for r in records if r["end"] == "moved"]
    return moved[:len(m["moves"])] == m["moves"][:len(moved)]


def follow_format(follow):
    """`fall_behind` when the members carry the fix's records, `setout` when none does (a build from before it)."""
    return "fall_behind" if all("records" in m for m in follow["members"]) else "setout"


def follow_valid(follow):
    """The follow block of the native observation, as DojoPoison.cpp's Status writes it, and consistent: each member's
    leg starts add up to how they ended (and the one still open), its kept first moves to its moved count (up to 64),
    and every leg set out was walked (a time for each, but the one under way) and closed (its full window: from his
    set-out to the next, all but the one under way). In the fall-behind format every member also carries its arrived
    count and its records (_follow_records_valid); a block mixing the formats is invalid."""
    if not (isinstance(follow, dict) and all(type(follow.get(k)) is int and follow[k] >= 0 for k in FOLLOW_COUNTS)
            and all(isinstance(follow.get(k), list) and all(type(a) is int and a >= 0 for a in follow[k])
                    for k in ("leg_walk_ms", "leg_window_ms"))
            and isinstance(follow.get("members"), list) and len(follow["members"]) == 9):
        return False
    if not follow["legs"] - 1 <= len(follow["leg_walk_ms"]) <= follow["legs"] <= follow["planned"]:
        return False
    if not follow["legs"] - 1 <= len(follow["leg_window_ms"]) <= len(follow["leg_walk_ms"]):
        return False
    if follow["combat_ticks"] > follow["member_ticks"]:
        return False
    if not all(isinstance(m, dict) for m in follow["members"]):
        return False
    fixed = [("records" in m) or ("arrived" in m) for m in follow["members"]]
    if any(fixed) and not all(fixed):
        return False
    for m in follow["members"]:
        ends = FOLLOW_ENDS + (("arrived",) if fixed[0] else ())
        if not (all(type(m.get(k)) is int and m[k] >= 0 for k in FOLLOW_MEMBER_COUNTS)
                and type(m.get("open")) is bool and isinstance(m.get("moves"), list)
                and all(type(a) is int and a >= 0 for a in m["moves"])
                and type(m.get("arrived", 0)) is int
                and sum(m[k] for k in ends) + m["open"] == m["starts"] <= follow["legs"]
                and len(m["moves"]) == min(m["moved"], FOLLOW_KEPT)):
            return False
        if fixed[0] and not _follow_records_valid(m):
            return False
    return sorted(m["slot"] for m in follow["members"]) == list(range(9))


def follow_still_ms(windows, moves, tick_ms):
    """What a start that never moved counts as: the longest full leg window observed (his walk and his stop, from his
    set-out to the next) plus one world tick. A measured start ends inside its own leg's window, so this sorts above
    every one of them."""
    return max(list(windows) + list(moves) + [0]) + max(1, math.ceil(tick_ms or 0))


def follow_start(record, guid):
    """One closed start as the A/B reads it: its record, its member's guid, its time from its own fall-behind
    (`own_ms`: a moved start's first move, a never-moved one's hold to the leg's close, less its fall-behind; None when
    it has no fall-behind, was carried over from the last leg or is not a timed start) and whether it was busy (any bit
    at its fall-behind or over its hold)."""
    own = (record["setout_ms"] - record["fall_ms"]
           if record["end"] in FOLLOW_TIMED_ENDS and record["fall_ms"] >= 0 and not record["carried"] else None)
    return dict(record, guid=guid, own_ms=own, busy=bool(record["busy_fall"] or record["busy_hold"]))


def follow_summary(follow, tick_ms=None):
    """The follow block pooled over the members: the legs walked, the starts by how they ended, and the timed starts
    from his set-out (each first move, each never-moved start at follow_still_ms) with their median and p90; the
    fight's share of member ticks (a covariate: the walk meets nothing to fight). `tick_ms`: the run's mean world tick.
    In the fall-behind format also each start from rest (follow_start; `records`), the arrived legs, the timed starts
    from their own fall-behind (`own`, their median and p90, how many and over how many members; never a carried
    start), the busy ones among them, the casts begun between a fall-behind and the first move, the starts carried over
    from the last leg (`carried`) and the moves with no fall-behind before them (`moved_unanchored`: their spot never
    passed the stop, so no follow start to time). Before the fix those are empty and `arrived` and `carried` are
    None."""
    members = follow["members"]
    moves = [a for m in members for a in m["moves"]]
    still = sum(m["still"] for m in members)
    still_ms = follow_still_ms(follow["leg_window_ms"], moves, tick_ms)
    timed = moves + [still_ms] * still
    ticks = follow["member_ticks"]
    fixed = follow_format(follow) == "fall_behind"
    starts = [follow_start(r, m["guid"]) for m in members for r in m.get("records") or []
              if r["end"] in FOLLOW_TIMED_ENDS + ("arrived",)] if fixed else []
    own = [s for s in starts if s["own_ms"] is not None]
    return dict(legs=follow["legs"], planned=follow["planned"], leg_walk_ms=list(follow["leg_walk_ms"]),
                leg_window_ms=list(follow["leg_window_ms"]), still_ms=still_ms,
                starts=sum(m["starts"] for m in members), moved=sum(m["moved"] for m in members), still=still,
                moving=sum(m["moving"] for m in members), lost=sum(m["lost"] for m in members),
                timed=len(timed), moves=moves, start_median_ms=_quantile(timed, 0.5),
                start_p90_ms=_quantile(timed, 0.9),
                combat_share=follow["combat_ticks"] / ticks if ticks else None,
                format=follow_format(follow), arrived=sum(m["arrived"] for m in members) if fixed else None,
                carried=sum(1 for s in starts if s["carried"]) if fixed else None,
                records=starts, own=[s["own_ms"] for s in own], own_timed=len(own),
                own_median_ms=_quantile([s["own_ms"] for s in own], 0.5),
                own_p90_ms=_quantile([s["own_ms"] for s in own], 0.9),
                members_own_timed=len({s["guid"] for s in own}),
                busy=sum(1 for s in starts if s["busy"] and s["end"] in FOLLOW_TIMED_ENDS),
                casts_in_hold=sum(s["cast_count"] for s in starts if s["end"] in FOLLOW_TIMED_ENDS),
                moved_unanchored=sum(1 for s in starts if s["end"] == "moved" and s["fall_ms"] < 0))


def _tick(o):
    """The run's mean world tick (observe_ms over samples), or None."""
    observe, samples = _count(o, "observe_ms"), _count(o, "samples")
    return observe / samples if observe is not None and samples else None


def follow_outcome(summary):
    """The follow case's own rule: the members followed his legs (at most FOLLOW_STILL_SHARE of the timed starts never
    moved before the next leg)."""
    if summary["timed"] and summary["still"] / summary["timed"] > FOLLOW_STILL_SHARE:
        return [f"members never followed the owner's leg in {summary['still']} of {summary['timed']} starts from rest "
                f"(over {FOLLOW_STILL_SHARE:.0%})"]
    return []


def lead_track_valid(track):
    """A member's track: at most one sample a second over the window, in time order, each whole and consistent (a
    destination exactly while a spline runs)."""
    if not isinstance(track, list) or len(track) > LEAD_TRACK_MS // LEAD_TRACK_EVERY_MS + 1:
        return False
    last = -1
    for sample in track:
        if not isinstance(sample, dict) or type(sample.get("ms")) is not int or not last < sample["ms"] <= (
                LEAD_TRACK_MS + LEAD_TRACK_EVERY_MS):
            return False
        last = sample["ms"]
        at, dest = sample.get("at"), sample.get("dest")
        if not isinstance(at, list) or len(at) != 2 or any(type(v) not in (int, float) for v in at):
            return False
        if type(sample.get("spline")) is not bool or type(sample.get("away")) is not bool:
            return False
        if type(sample.get("busy")) is not int or not 0 <= sample["busy"] <= 15:
            return False
        if type(sample.get("motion")) is not int or sample["motion"] < 0:
            return False
        if sample["spline"] != (dest is not None):
            return False
        if dest is not None and (not isinstance(dest, list) or len(dest) != 2
                                 or any(type(v) not in (int, float) for v in dest)):
            return False
        slime, lane, near = sample.get("slime"), sample.get("lane"), sample.get("slimes_near")
        if slime is not None and (type(slime) not in (int, float) or slime < 0):
            return False
        if type(lane) is not int or not 0 <= lane <= 3 or type(near) is not int or near < 0:
            return False
        # A lane or a slime within 20 yards only with a nearest slime.
        if slime is None and (lane or near):
            return False
    return True


def lead_valid(lead):
    """The native lead block: his set-out, stop and walks, the members against the ledge, and one row per member that
    agrees with them. Its limits must be the verdict's own."""
    if not isinstance(lead, dict) or type(lead.get("set_out")) is not bool:
        return False
    if any(type(lead.get(key)) is not int for key in ("stop_ms", "moves", "walk_ms", "ledge_members", "hold_limit_ms",
                                                         "near_within_ms")):
        return False
    if (lead["hold_limit_ms"] != LEAD_HOLD_LIMIT_MS or lead["near_within_ms"] != LEAD_NEAR_WITHIN_MS
            or type(lead.get("near_yards")) not in (int, float) or lead["near_yards"] != LEAD_NEAR_YARDS):
        return False
    # The wait for the lanes: when it set the party down (-1: never), the slime's yards down lane 1 then, the most
    # living slimes it saw at once, and its window, which must be the verdict's.
    if (type(lead.get("slime_wait_ms")) is not int or lead["slime_wait_ms"] < -1
            or type(lead.get("slime_along")) not in (int, float) or type(lead.get("slimes_seen")) is not int
            or lead["slimes_seen"] < 0 or lead.get("slime_from_yards") != LEDGE_SLIME_FROM_YARDS
            or lead.get("slime_to_yards") != LEDGE_SLIME_TO_YARDS):
        return False
    if lead["set_out"] and (lead["slime_wait_ms"] < 0 or lead["slimes_seen"] < 1
                            or not LEDGE_SLIME_FROM_YARDS <= lead["slime_along"] <= LEDGE_SLIME_TO_YARDS):
        return False
    members = lead.get("members")
    if not isinstance(members, list) or len(members) != 9:
        return False
    for m in members:
        if (not isinstance(m, dict) or type(m.get("slot")) is not int or type(m.get("ledge")) is not bool
                or type(m.get("hold_max_ms")) is not int or m["hold_max_ms"] < 0
                or type(m.get("near_ms")) is not int or m["near_ms"] < -1
                or type(m.get("cut_ms")) is not int or m["cut_ms"] < 0
                or type(m.get("combat_ms")) is not int or m["combat_ms"] < 0
                or type(m.get("combat_from_ms")) is not int or m["combat_from_ms"] < -1
                or (m["combat_ms"] > 0) != (m["combat_from_ms"] >= 0)):
            return False
        at = m.get("hold_at")
        if not isinstance(at, list) or len(at) != 2 or any(type(v) not in (int, float) for v in at):
            return False
        if not lead_track_valid(m.get("track")):
            return False
    if sorted(m["slot"] for m in members) != list(range(9)):
        return False
    # What the members were in combat with in the lead: each creature once, with when a member first was. A creature
    # fought needs a member in combat.
    fought = lead.get("combat")
    if not isinstance(fought, list) or any(
            not isinstance(c, dict) or type(c.get("entry")) is not int or c["entry"] <= 0
            or type(c.get("guid")) is not int or c["guid"] < 0
            or type(c.get("first_ms")) is not int or c["first_ms"] < 0 for c in fought):
        return False
    if fought and not any(m["combat_ms"] for m in members):
        return False
    if not lead_route_valid(lead.get("route"), lead["set_out"]):
        return False
    if lead["ledge_members"] != sum(m["ledge"] for m in members) or lead["stop_ms"] < -1 or lead["moves"] < 0:
        return False
    if not lead["set_out"] and (lead["moves"] or lead["stop_ms"] >= 0 or lead["ledge_members"]):
        return False
    # He walks only after his stand, and stops only after he walked.
    if (lead["moves"] == 0) != (lead["walk_ms"] == -1) or (lead["moves"] and lead["walk_ms"] < LEAD_STAND_MS):
        return False
    if lead["stop_ms"] >= 0 and (lead["moves"] == 0 or lead["stop_ms"] < lead["walk_ms"]):
        return False
    # Near is counted from his stop only, and the navmesh's refusal from the lead's start.
    if not lead["set_out"] and any(m["cut_ms"] or m["combat_ms"] for m in members):
        return False
    return lead["stop_ms"] >= 0 or all(m["near_ms"] == -1 for m in members)


def _route_creatures(items, *keys):
    return isinstance(items, list) and all(
        isinstance(c, dict) and type(c.get("entry")) is int and c["entry"] > 0 and type(c.get("guid")) is int
        and c["guid"] >= 0 and all(type(c.get(k)) is int and 0 <= c[k] <= 255 for k in keys) for c in items)


def lead_route_valid(route, set_out):
    """The lead route's clear: its band (the verdict's own), his path's type and points, the instance's spawn mode, what
    it killed at set-down (entry, spawn id, spawn mask) and what lived in the band when the lead was to begin. A lead
    that began had a whole navmesh path of his to clear round and nothing alive in the band."""
    if (not isinstance(route, dict) or route.get("band_yards") != LEAD_ROUTE_CLEAR_YARDS
            or route.get("stop_yards") != LEAD_STOP_CLEAR_YARDS
            or any(type(route.get(k)) is not int for k in ("path_type", "path_points", "spawn_mode"))
            or route["path_type"] < -1 or route["path_points"] < 0 or route["spawn_mode"] < -1
            or not _route_creatures(route.get("cleared"), "spawn_mask") or not _route_creatures(route.get("live"))):
        return False
    return not set_out or (route["path_type"] == LEAD_ROUTE_PATH_NORMAL and route["path_points"] >= 2
                           and route["spawn_mode"] >= 0 and not route["live"])


def _route_live_detail(o):
    """The entries a `lead_route_live` failure found alive in the band, read defensively: the run failed."""
    route = (o.get("lead") or {}).get("route") if isinstance(o.get("lead"), dict) else None
    live = route.get("live") if isinstance(route, dict) else None
    if not _route_creatures(live) or not live:
        return ""
    return " (" + ", ".join(f"{c['entry']} guid {c['guid']}" for c in live) + ")"


def lead_summary(lead):
    """The lead-cross case's readout: when he walked, his stop and walks, the ledge count, the longest hold and the
    members over the limit, when each member came near him after his stop (never: -1), and how long in the lead the
    navmesh cut short the leg toward a member's follow spot while stock follow wanted it on (`cut_ms`, each member's
    and their sum), the wait for the lanes (when it set the party down, the slime's yards down lane 1 then, the most
    slimes seen at once) and the members a living slime was within 20 yards of in their first sample of the lead, and
    each member's track of the lead."""
    members = sorted(lead["members"], key=lambda m: m["slot"])
    near = [m["near_ms"] for m in members]
    return dict(walk_ms=lead["walk_ms"], stop_ms=lead["stop_ms"], moves=lead["moves"], ledge_members=lead["ledge_members"],
                hold_max_ms=max(m["hold_max_ms"] for m in members),
                held_over_limit=sum(1 for m in members if m["hold_max_ms"] > LEAD_HOLD_LIMIT_MS),
                near_max_ms=max(near) if min(near) >= 0 else None,
                not_near=sum(1 for n in near if n < 0 or n > LEAD_NEAR_WITHIN_MS),
                cut_ms=sum(m["cut_ms"] for m in members), cut_members=sum(1 for m in members if m["cut_ms"]),
                slime_wait_ms=lead["slime_wait_ms"], slime_along=lead["slime_along"], slimes_seen=lead["slimes_seen"],
                slime_reach_members=sum(1 for m in members if m["track"] and m["track"][0]["slimes_near"] > 0),
                combat_ms=sum(m["combat_ms"] for m in members),
                combat_members=sum(1 for m in members if m["combat_ms"]), combat=lead["combat"], route=lead["route"],
                members=[dict(slot=m["slot"], ledge=m["ledge"], hold_max_ms=m["hold_max_ms"], hold_at=m["hold_at"],
                              near_ms=m["near_ms"], cut_ms=m["cut_ms"], combat_ms=m["combat_ms"],
                              combat_from_ms=m["combat_from_ms"], track=m["track"]) for m in members])


def lead_evidence_problems(counts):
    """Why mod-leeroy's own routes lines do not show that the lead met the ledge's hold and the fix acting on it (none:
    they do). Every build must log a path the navmesh cut short (`path_rejected` with PATHFIND_INCOMPLETE in
    `rejected_types`); a build that logs yields must also have given such a walk back (`yielded`), which is the fix's
    own effect. A build from before the yield counters (the red baseline) has only the cut to show."""
    counts = counts or {}
    if not counts.get("routes_windows"):
        return ["mod-leeroy logged no living_poison_routes for the measured instance: the hazard filter planned no leg"]
    problems = []
    if not ((counts.get("path_rejected") or 0) > 0 and (counts.get("rejected_types") or 0) & PATHFIND_INCOMPLETE):
        problems.append("mod-leeroy's routes show no navmesh refusal (no path cut short): the run never met the "
                        "ledge's hold")
    if counts.get("yielded") is not None and not counts["yielded"] > 0:
        problems.append("mod-leeroy's moving leg never gave a walk back (yielded 0): the run never showed the fix "
                        "acting")
    return problems


def lead_red(record):
    """A lead-cross run that met the ledge's hold and failed on it, the red baseline's receipt: it stopped cleanly, has
    no plumbing problem (so the navmesh cut a leg short in the lead, lead_summary's `cut_ms`), no member died,
    mod-leeroy's filter held members itself (`waits`), and a member was held over the limit (by the fixture or by
    mod-leeroy's own log) or did not come near him in time. A hit alone is no red, and a death makes none: a dead
    member never comes near him, and the baseline is about the hold. Stillness the filter never caused is no red
    either: playerbots can keep a member still for its own reasons."""
    measured = record.get("measured") or {}
    lead = measured.get("lead") or {}
    routes = measured.get("routes") or {}
    held, waits = routes.get("hold_max_ms"), routes.get("waits")
    return (record.get("stopped") is True and not record.get("error") and not record.get("plumbing_problems")
            and measured.get("member_deaths") == 0 and type(measured.get("member_deaths")) is int
            and type(waits) is int and waits > 0
            and bool(lead.get("held_over_limit") or lead.get("not_near")
                     or (type(held) is int and held > LEAD_HOLD_LIMIT_MS)))


def verdict(o, counts, *, token, case):
    """Plumbing problems mean the run measured nothing; behaviour problems are the candidate's failures."""
    plumbing, behavior = [], []
    o = o if isinstance(o, dict) else {}
    deaths = o.get("deaths") if isinstance(o.get("deaths"), list) else None
    park_samples, in_park = _count(o, "park_samples"), _count(o, "in_park_samples")
    members = o.get("members") if _members_valid(o.get("members")) else None
    starts = o.get("rez_starts") if _starts_valid(o.get("rez_starts")) else None
    group_ids = set((counts or {}).get("group_rez_start_ids") or [])
    group_starts = [s for s in starts if s["id"] in group_ids] if starts is not None else None

    def result():
        measured = dict(case=case, poison_hit_events=o.get("poison_hit_events"),
                        log_hit_events=(counts or {}).get("hit_events"),
                        member_deaths=len(deaths) if deaths is not None else None,
                        poison_deaths=sum(1 for d in deaths if isinstance(d, dict) and d.get("by_living_poison")) if deaths is not None else None,
                        crossed=o.get("crossed"), max_spread=o.get("max_spread"),
                        park_fraction=(in_park / park_samples) if park_samples and in_park is not None else None,
                        raised=o.get("raised"), rez_attempts=o.get("rez_attempts"),
                        rez_starts=len(starts) if starts is not None else None,
                        group_rez_starts=len(group_starts) if group_starts is not None else None,
                        group_rez_unsafe_starts=sum(1 for s in group_starts if s["caster_unsafe"]) if group_starts is not None else None,
                        # dungeon-clear's `rez party` or playerbots' own rez: any start group rez did not make
                        dc_rez_starts=len(starts) - len(group_starts) if starts is not None else None,
                        group_rez_exercised=bool(group_starts) if group_starts is not None else None,
                        first_rest_ms=o.get("first_rest_ms"), patchwerk_dead=o.get("patchwerk_dead"),
                        group_rez_blocked=(counts or {}).get("group_rez_blocked"),
                        group_rez_refused=(counts or {}).get("group_rez_refused"),
                        members_finished=sum(1 for m in members if not m["dead_at_end"] and finished_in_window(m["crossed_ms"], o.get("cross_ms"))) if members is not None else None,
                        exposure_samples=o.get("exposure_samples"), slime_seen_samples=o.get("slime_seen_samples"),
                        corridor_cleared=o.get("corridor_cleared"), rest_latched=o.get("rest_latched"),
                        raised_ms=o.get("raised_ms"), group_rez_spot_yards=(counts or {}).get("group_rez_spot_yards"),
                        group_rez_walked_yards=[s.get("walked_yards") for s in group_starts] if group_starts is not None else None,
                        group_rez_caster_body_yards=[s.get("caster_body_yards") for s in group_starts] if group_starts is not None else None,
                        solo=o.get("solo") if case == "rez-solo" else None,
                        dc_off=o["solo"].get("dc_off") if case == "rez" and isinstance(o.get("solo"), dict) else None,
                        clouds=clouds_summary(o["clouds"])
                        if case == "clouds" and clouds_valid(o.get("clouds")) else None,
                        follow=follow_summary(o["follow"], _tick(o))
                        if case == "follow" and follow_valid(o.get("follow")) else None,
                        lead=lead_summary(o["lead"]) if case == "lead-cross" and lead_valid(o.get("lead")) else None,
                        routes={key: (counts or {}).get(key) for key in ROUTE_KEYS} if case == "lead-cross" else None,
                        routes_lead=(counts or {}).get("lead_routes") if case == "lead-cross" else None,
                        group_raise_lag_ms=group_raise_lag(group_starts, o["raised_ms"])
                        if case == "rez-solo" and group_starts and type(o.get("raised_ms")) is int else None)
        return dict(ok=not plumbing and not behavior, problems=plumbing + behavior, plumbing_problems=plumbing,
                    behavior_problems=behavior, measured=measured)

    expected = dict(kind="dojo-poison-observation", format=1, token=token, state="done", ready=True, cleanup=True,
                    acted=True)
    for key, value in expected.items():
        if type(o.get(key)) is not type(value) or o[key] != value:
            plumbing.append(f"invalid {key}")
    if o.get("case") != case:
        plumbing.append("invalid case")
    for key in ("samples", "max_gap_ms", "instance", "poison_hit_events", "exposure_samples", "slime_seen_samples",
                "park_samples", "in_park_samples", "raised", "rez_starts_unsafe", "observe_ms", "corridor_cleared",
                "latched_samples", "setup_completed_mask", "rez_attempts", "cross_ms", "first_rest_ms",
                "first_rest_samples"):
        if _count(o, key) is None:
            plumbing.append(f"invalid {key}")
    for key in ("deaths", "bodies"):
        if not isinstance(o.get(key), list) or any(not isinstance(item, dict) for item in o[key]):
            plumbing.append(f"invalid {key}")
    if members is None:
        plumbing.append("invalid members")
    if starts is None:
        plumbing.append("invalid rez_starts")
    states = o.get("setup_boss_states")
    if (not isinstance(states, list) or len(states) != 15 or any(type(v) is not int for v in states)):
        plumbing.append("invalid setup_boss_states")
    for key in ("rest_latched", "patchwerk_dead"):
        if type(o.get(key)) is not bool:
            plumbing.append(f"invalid {key}")
    if not isinstance(o.get("failure"), str):
        plumbing.append("invalid failure")
    if plumbing:
        return result()
    if o["failure"]:
        detail = _route_live_detail(o) if o["failure"] == "lead_route_live" else ""
        plumbing.append(f"native fixture failure: {o['failure']}{detail}")
        return result()
    # The setup killed corridor trash and nothing else: exactly the intended encounters are DONE, so no boss died as
    # "trash" and dc's next boss is Grobbulus.
    if states != [3 if i in SETUP_DONE else 0 for i in range(15)] or o["setup_completed_mask"] != SETUP_MASK:
        plumbing.append("the setup left a different set of encounters done than intended")
    if not o["patchwerk_dead"]:
        plumbing.append("Patchwerk is not dead after setup: the clear's next boss is not Grobbulus")
    if o["corridor_cleared"] < 1:
        plumbing.append("the corridor setup killed no trash")
    if o["samples"] < 20 or o["max_gap_ms"] > 1000:
        plumbing.append("continuous observation missing")
    if case == "clouds":
        # Away from the lanes: no slime is expected. The case's own evidence instead.
        clouds = o.get("clouds")
        if not clouds_valid(clouds):
            plumbing.append("invalid clouds")
        else:
            if clouds["rounds"] != CLOUD_ROUNDS or clouds["placed"] < CLOUD_MIN_PLACED:
                plumbing.append(f"the clouds case placed {clouds['placed']} clouds in {clouds['rounds']} rounds "
                                f"(needs {CLOUD_ROUNDS} rounds and {CLOUD_MIN_PLACED} clouds)")
            if clouds["missing"]:
                plumbing.append(f"{clouds['missing']} cloud summons were refused")
            if not clouds["aura_seen"]:
                plumbing.append("no cloud ever started its poison: the zone never existed")
            unstarted = sum(m["unstarted"] for m in clouds["members"])
            if unstarted > CLOUD_MAX_UNSTARTED:
                plumbing.append(f"{unstarted} clouds never started their poison (at most {CLOUD_MAX_UNSTARTED})")
    elif case == "follow":
        # Away from the lanes, with nothing to fight: the case's own evidence that the walk happened where the follow
        # hold can act.
        follow = o.get("follow")
        if not follow_valid(follow):
            plumbing.append("invalid follow")
        else:
            if (follow["legs"] != FOLLOW_LEGS or len(follow["leg_walk_ms"]) != FOLLOW_LEGS
                    or len(follow["leg_window_ms"]) != FOLLOW_LEGS):
                plumbing.append(f"the owner walked {len(follow['leg_walk_ms'])} of {FOLLOW_LEGS} legs")
            if not any(m["moved"] + m["still"] for m in follow["members"]):
                plumbing.append("no member stood at rest when the owner set out: no follow start was timed")
            if follow["combat_ticks"]:
                plumbing.append("a member fought on the walk: stock follow was not what moved it")
        if o["slime_seen_samples"]:
            plumbing.append("a Living Poison slime came within 70 yards of the walk: its walking zone stands the "
                            "follow hold down")
    else:
        if o["slime_seen_samples"] < 1:
            plumbing.append("no Living Poison slime was ever present near the party")
        if counts is None or not counts.get("windows"):
            plumbing.append("mod-leeroy never logged living_poison_minute for the measured instance")
        elif not counts.get("hazard_samples") or not counts.get("bot_samples"):
            plumbing.append("hazard-aware bots never sampled a Living Poison: the owner's group was not aware")
    if case == "lead-cross":
        # The case's own evidence that it met the hold: members against the ledge, his stand across it, his stop.
        lead = o.get("lead")
        if not lead_valid(lead):
            plumbing.append("invalid lead")
        else:
            if not lead["set_out"]:
                plumbing.append("the owner's lead never began (the party never stood on its clamps)")
            elif lead["stop_ms"] < 0:
                plumbing.append("the owner never reached his stop")
            if lead["ledge_members"] < LEAD_MIN_LEDGE:
                plumbing.append(f"{lead['ledge_members']} of 9 members stood against the ledge when the lead began (needs "
                                f"{LEAD_MIN_LEDGE}): the run met no navmesh refusal")
            if lead["set_out"] and not any(m["cut_ms"] for m in lead["members"]):
                plumbing.append("no member met a navmesh refusal in the lead (stock follow wanting it on while the leg "
                                "toward its follow spot was cut short): the lead never met the hold")
            # The lead route's clear (2026-12-22): every creature it killed a spawn of this instance's difficulty, and
            # some killed (the route crosses the Construct quarter's trash; none means the clear never ran there).
            route = lead["route"]
            for c in route["cleared"]:
                if route["spawn_mode"] >= 0 and not (c["spawn_mask"] >> route["spawn_mode"]) & 1:
                    plumbing.append(f"lead_route_spawn_mask: {c['entry']} guid {c['guid']} (spawn mask {c['spawn_mask']})"
                                    f" is no spawn of the instance's spawn mode {route['spawn_mode']}")
            if lead["set_out"] and not route["cleared"]:
                plumbing.append("the lead route's clear killed no trash")
            # A member in combat in the lead is driven by the fight, not follow, and LeadHeld has no combat term: the
            # run says nothing of follow (2026-12-22, the trash the lead route crossed on 05b95829).
            fought = [m for m in lead["members"] if m["combat_ms"]]
            if fought:
                first = min(m["combat_from_ms"] for m in fought)
                what = ", ".join(f"{c['entry']} guid {c['guid']} at {c['first_ms'] / 1000:.1f} s"
                                 for c in sorted(lead["combat"], key=lambda c: (c["first_ms"], c["guid"])))
                plumbing.append(f"lead_combat: {len(fought)} members fought in the lead, the first from {first / 1000:.1f} s"
                                f" ({what or 'no creature recorded'}): a fight is never a verdict on follow")
        # mod-leeroy's own evidence that the run met the hold. Its routes lines are per minute from the job's start, so
        # they also count the placing before the lead; the fixture's `cut_ms` above is what scopes the refusal to the
        # lead.
        plumbing += lead_evidence_problems(counts)
    if case == "rest" and (not o["rest_latched"] or o["first_rest_samples"] < LATCH_SAMPLES):
        plumbing.append("Smart Rest never latched the party: the rest case was not exercised")
    elif case == "rest" and o["first_rest_ms"] < REST_MIN_MS:
        plumbing.append(f"the first rest held under {REST_MIN_MS // 1000} s: the rest case was not exercised")
    if case in START_CASES:
        solo = o.get("solo") if isinstance(o.get("solo"), dict) else {}
        if solo.get("dc_off") is not True:
            plumbing.append("dungeon-clear was still on once the body lay: its own rez could race group rez")
    if case == "rez-solo":
        reach, nearest = solo.get("stock_rez_reach"), solo.get("rezzer_yards")
        if type(reach) not in (int, float) or type(nearest) not in (int, float) or not nearest > reach:
            plumbing.append("a rezzer stood within playerbots' own rez reach of the body when it fell")
        if starts is not None and group_starts is not None and len(starts) != len(group_starts):
            plumbing.append("a rez cast that was not group rez's started (dungeon-clear's or playerbots' own): group rez was not alone")
        if _count(o, "raised_ms") is None:
            plumbing.append("invalid raised_ms")
    if counts is not None and counts.get("windows"):
        logged = counts.get("rez_start_ids")
        if counts.get("group_rez_unpaired") or not isinstance(logged, list) \
                or sorted(logged) != sorted(s["id"] for s in starts):
            plumbing.append("the rez starts in the log and in the observation do not pair up")
    if plumbing:
        return result()
    if o["poison_hit_events"] or (counts or {}).get("hit_events"):
        behavior.append("a member took Living Poison damage")
    if any(isinstance(d, dict) and d.get("by_living_poison") for d in o["deaths"]):
        behavior.append("a member died to the Living Poison")
    elif o["deaths"]:
        # 0 deaths, whatever killed them (the rez case's staged death comes before observation and is not listed).
        behavior.append("a member died")
    if case == "cross":
        # The final status has no bodies (the members are logged out by then): the finish is judged from the native
        # fixture's per-member snapshot, kept through cleanup.
        if o.get("crossed") is not True:
            behavior.append("the party never walked the lane to its end")
        elif any(m["dead_at_end"] or not finished_in_window(m["crossed_ms"], o["cross_ms"]) for m in members):
            behavior.append(f"a member did not reach the lanes' end alive within {CROSS_WINDOW_MS // 1000} s of the leader")
    if case == "clouds":
        summary = clouds_summary(o["clouds"])
        if summary["exposures"] and summary["stayed"] / summary["exposures"] > CLOUD_STAYED_SHARE:
            behavior.append(f"members stayed in a cloud until it went in {summary['stayed']} of "
                            f"{summary['exposures']} exposures (over {CLOUD_STAYED_SHARE:.0%})")
    if case == "follow":
        behavior += follow_outcome(follow_summary(o["follow"], _tick(o)))
    if case == "lead-cross":
        summary = lead_summary(o["lead"])
        if summary["held_over_limit"]:
            behavior.append(f"{summary['held_over_limit']} members stood still while stock follow wanted them to move "
                            f"for over {LEAD_HOLD_LIMIT_MS // 1000} s in a row (longest {summary['hold_max_ms']} ms)")
        held = (counts or {}).get("hold_max_ms")
        if type(held) is int and held > LEAD_HOLD_LIMIT_MS:
            behavior.append(f"mod-leeroy's hazard filter held a member {held} ms in a row (over "
                            f"{LEAD_HOLD_LIMIT_MS // 1000} s)")
        if summary["not_near"]:
            behavior.append(f"{summary['not_near']} members were not within {LEAD_NEAR_YARDS:g} yards of him within "
                            f"{LEAD_NEAR_WITHIN_MS // 1000} s of his stop")
    if case == "rest":
        if park_samples < 100 or in_park / park_samples < PARK_FRACTION:
            behavior.append("the party did not stay within 12 yards of where it latched its rest while the rest held")
    if case in REZ_CASES:
        # The safety property, not the code path: group rez's casts that STARTED are judged at their caster (a raised
        # player stands up there) against each slime's walk for the real cast time. A refused prepare is the block
        # working; dungeon-clear's and playerbots' own rez casts are counted and judged by the 0-hit bar only.
        if o["raised"] < 1:
            behavior.append("the dead member's body was never raised")
        if case in START_CASES and any(s["caster_unsafe"] for s in group_starts):
            behavior.append("a group rez cast started with its caster in a slime's blast path for its cast time")
    if case == "rez-solo":
        # Only group rez can raise this body: it must start a cast, and the body must be up in time.
        if not group_starts:
            behavior.append("group rez never started a cast: its start check was not exercised")
        if o["raised"] >= 1 and o["raised_ms"] > RAISE_BOUND_MS:
            behavior.append(f"the body was raised {o['raised_ms'] / 1000:.1f} s after it fell, over the {RAISE_BOUND_MS // 1000} s bound")
        if o["raised"] >= 1 and group_raise_lag(group_starts, o["raised_ms"]) is None:
            behavior.append("the body came up, but no group rez cast on it completed just before: the raise was not group rez's")
    return result()


def _members_valid(members):
    return (isinstance(members, list) and len(members) == 9 and all(
        isinstance(m, dict) and type(m.get("slot")) is int and type(m.get("crossed")) is bool
        and type(m.get("crossed_ms")) is int and m["crossed_ms"] >= -1 and type(m.get("dead_at_end")) is bool
        and m["crossed"] == (m["crossed_ms"] >= 0) for m in members)
        and sorted(m["slot"] for m in members) == list(range(9)))


def _starts_valid(starts):
    return isinstance(starts, list) and all(
        isinstance(s, dict) and type(s.get("id")) is int and type(s.get("caster_unsafe")) is bool for s in starts)


def group_rez_note(report):
    """The rez case proves outcome safety for any rezzer; group rez's start check only where group rez started a cast."""
    exercised = report.get("group_rez_exercised_runs")
    if exercised is None:
        return ""
    needed = report.get("group_rez_exercised_needed")
    return ((f"; group rez start check: exercised in {exercised}/{len(report.get('runs') or [])} runs" if exercised
             else "; group rez start check: not exercised") + (f", at least {needed} needed" if needed else ""))


def parse_status(reply):
    rows = [line.removeprefix("dojo-poison ") for line in reply.splitlines() if line.startswith("dojo-poison ")]
    if len(rows) != 1:
        raise world.WorldError("native Living Poison observation missing or ambiguous")
    return json.loads(rows[0])


def run(layout, *, case, profile=False, log=print):
    """One run of the case. `profile` samples playerbots' performance monitor from the start command to the end of
    cleanup (`pmon_total.json` in the run's folder); it changes no verdict."""
    if case not in CASES:
        raise LayoutError("unsupported Living Poison case")
    if world.running(layout):
        raise world.WorldError("Living Poison acceptance requires a stopped dedicated dojo realm")
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    configured = json.loads((Path(layout.roots["build"]) / "dojo-configure.json").read_text(encoding="utf-8"))
    if not configured.get("offline_acceptance") or "dungeonclear" not in layout.roots:
        raise LayoutError("requires an attested OfflineAcceptance build and isolated dungeonclear checkout")
    source = raids.provenance(layout)
    settings = read_conf(layout.configs / "modules/mod_leeroy.conf")
    if settings.get("Leeroy.Enable") != "0" or settings.get("Leeroy.Bridge.Host") != "127.0.0.1" \
            or settings.get("Leeroy.Bridge.Port") != str(layout.ports.get("leeroy")):
        raise LayoutError("provision the disabled isolated guild and separate bridge endpoint first")
    offline._fixture_accounts(layout, log)
    token = "dojo-" + uuid.uuid4().hex
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-poison-{case}-" + token)
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-poison-acceptance", format=1, ok=False, source=source, preflight=preflight, token=token,
                  case=case, out=str(out), stopped=False, scope="one dungeon-clear-led party through the Living Poison hall")
    feed = None
    started_at = None
    # What these files held before: the run puts them back, not a guess at the defaults.
    priors = {name: read_conf(layout.configs / name) for name in ("modules/mod_leeroy.conf", "modules/mod_dungeon_clear.conf")}
    leeroy_keys = ("Leeroy.Enable", "Leeroy.GuildId", "Leeroy.HumanGuid", "Leeroy.Mechanics.Enable", "Leeroy.Hazards.Enable")
    try:
        prepared, report["fixture_checkpoint_sha256"] = offline.prepare_fixture(layout, log)
        report["fixture"] = prepared
        # As the live install runs: mod-leeroy on for the synthetic guild with its owner online and hazards on.
        # Smart Rest (on live) only in the rest case, where one wounded member latches the whole party where it
        # stands; the other cases measure the walk and the rez without a rest in the way.
        offline._set(layout, "modules/mod_leeroy.conf", {"Leeroy.Enable": "1", "Leeroy.GuildId": str(prepared["guild"]),
                                                       "Leeroy.HumanGuid": str(prepared["owner"]),
                                                       "Leeroy.Mechanics.Enable": "1", "Leeroy.Hazards.Enable": "1"})
        offline._set(layout, "modules/mod_dungeon_clear.conf", {"DungeonClear.SmartRest": "1" if case == "rest" else "0"})
        report["run_source"] = raids.provenance(layout)
        # The clouds case loads no mechanic table: mod-leeroy's responder would answer a cloud at once (a landed
        # mechanic never waits), and the case measures the hazard exit's own urgent path. The follow case meets no
        # mechanic at all.
        if case not in ("clouds", "follow"):
            feed = MechanicConnection(layout, guild=prepared["guild"], map_id=533)
            feed.__enter__()
        started_at = time.time()
        world.start(layout, log=log)
        deadline = time.monotonic() + 30
        while feed is not None and not feed.ready and not feed.error and time.monotonic() < deadline:
            time.sleep(0.2)
        if feed is not None and not feed.ready:
            raise world.WorldError(feed.error or "candidate mechanic feed timed out")
        with world.ra(layout) as client:
            profile_start = offline.pmon_begin(client, layout) if profile else None
            reply = client.command(f"dojo poison start {token} {case}")
            if "dojo poison: started" not in reply:
                raise world.WorldError(f"Living Poison fixture admission refused: {reply}")
            deadline = time.monotonic() + 900
            observed = {}
            with (out / "observations.jsonl").open("w", encoding="utf-8") as trace:
                while time.monotonic() < deadline:
                    observed = parse_status(client.command("dojo poison status"))
                    if feed is not None and (not feed.ready or feed.error):
                        client.command("dojo poison abort")
                        raise world.WorldError("candidate mechanic connection lost; the run is invalid")
                    trace.write(json.dumps(observed | {"observed_at": time.time()}, sort_keys=True) + "\n")
                    trace.flush()
                    if observed.get("token") != token:
                        raise world.WorldError("Living Poison run token changed")
                    if observed.get("state") in {"done", "cleanup_failed"}:
                        break
                    time.sleep(0.5)
                else:
                    client.command("dojo poison abort")
                    raise world.WorldError("Living Poison fixture deadline exceeded")
            report["observation"] = observed
            if profile:
                report["performance_file"] = offline.pmon_capture(client, layout, out, profile_start)
    except (world.WorldError, RaError, OSError, ValueError) as error:
        report["error"] = str(error)
    finally:
        if feed is not None:
            feed.__exit__()
        try:
            if world.running(layout):
                world.stop(layout, log=log)
            report["stopped"] = not world.running(layout)
        except (world.WorldError, RaError, OSError) as error:
            report["shutdown_error"] = str(error)
        if report["stopped"]:
            try:
                offline._set(layout, "modules/mod_leeroy.conf",
                             {k: priors["modules/mod_leeroy.conf"].get(k, "0") for k in leeroy_keys})
                offline._set(layout, "modules/mod_dungeon_clear.conf",
                             {"DungeonClear.SmartRest": priors["modules/mod_dungeon_clear.conf"].get("DungeonClear.SmartRest", "0")})
            except (OSError, ValueError) as error:
                report["restore_error"] = str(error)
            report["native_logs"] = offline.retain_runtime_logs(layout, out, started_at)
        counts = None
        observed = report.get("observation")
        server_log = out / "Server.log"
        if observed and server_log.is_file() and type(observed.get("instance")) is int:
            counts = log_counts(server_log.read_text(encoding="utf-8", errors="replace"), observed["instance"])
        report["log_counts"] = counts
        if observed:
            try:
                report.update(verdict(observed, counts, token=token, case=case))
            except Exception as error:  # a malformed observation must never cost the receipt
                report["verdict_error"] = f"{type(error).__name__}: {error}"
            report["cases"] = [dict(name=case, observation=observed, source=report.get("run_source"),
                                    **{k: report[k] for k in ("ok", "problems", "plumbing_problems", "behavior_problems", "measured") if k in report})]
        report["ok"] = (bool(report.get("ok")) and report["stopped"] and "error" not in report
                        and "verdict_error" not in report and "restore_error" not in report)
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def gate(layout, *, case, runs=MIN_RUNS, baseline=False, log=print):
    """A case passes only if every one of its runs passes, and at least MIN_RUNS ran: one crossing can pass by luck.
    With `baseline` (lead-cross only, on a build without the fix) it is the red receipt instead: it passes only if every
    run met the ledge's hold and failed on it (lead_red); one run is enough."""
    if case not in CASES or type(runs) is not int or not 1 <= runs <= 100:
        raise LayoutError("choose a Living Poison case and 1-100 runs")
    if baseline and case != "lead-cross":
        raise LayoutError("a red baseline is for lead-cross only")
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-poisongate-{case}-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-poison-gate", format=1, case=case, requested_runs=runs, ok=False, out=str(out), runs=[],
                  baseline=baseline)
    try:
        for index in range(1, runs + 1):
            log(f"poison {case}: run {index}/{runs}")
            child = run(layout, case=case, log=log)
            report["runs"].append(dict(index=index, out=child["out"], ok=child["ok"], stopped=child["stopped"],
                                       problems=child.get("problems", []), measured=child.get("measured"),
                                       plumbing_problems=child.get("plumbing_problems", []),
                                       behavior_problems=child.get("behavior_problems", []),
                                       error=child.get("error")))
            if not child["stopped"] or child.get("error"):
                break  # infrastructure failure: the realm is not known to be clean
    finally:
        report["sample_only"] = runs < MIN_RUNS and not baseline
        if baseline:
            report["red_runs"] = sum(1 for r in report["runs"] if lead_red(r))
            report["ok"] = len(report["runs"]) == runs and report["red_runs"] == runs
        else:
            report["ok"] = (len(report["runs"]) == runs and runs >= MIN_RUNS and all(r["ok"] for r in report["runs"]))
        report["passed_runs"] = sum(1 for r in report["runs"] if r["ok"])
        if case in START_CASES:
            report["group_rez_exercised_runs"] = sum(1 for r in report["runs"] if (r.get("measured") or {}).get("group_rez_exercised"))
        if case == "rez":
            report["group_rez_exercised_needed"] = rez_exercised_needed(runs)
            report["ok"] = report["ok"] and not exercise_problems(case, report["group_rez_exercised_runs"], runs)
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
