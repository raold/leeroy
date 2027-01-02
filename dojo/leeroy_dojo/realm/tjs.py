"""The Temple of the Jade Serpent gate's judge (jade-serpent-plan.md, "Pre-registered dojo gate": G1-G12 and C1-C8, as
re-registered, and Task 10's observer contract as the PM ruled it on 2026-12-22, A1-A11, and since, A12-A22) over two
sets of dungeon-clear test runs (ten at level 86, five forcing the suns and five the trial, each run's force on its open
line; five at 85), the stimulus runs and the boot log. Shared parts and field types: gates.py.

The stimulus part, S1-S7's lines (modules/mod-dojo, DojoTjs.h's Format*Stim), is stimulus_gates: G7's S7 and S5
clauses, G8, G9, G11, C1's restart and Scroll clauses (#696 review r1 C1, its re-review r2 N2), C2's restart clause,
and C4 and C8 at S5. judge() reads those gates as they stand, and ANDs each clause into its gate.

Inputs per set run: its dc_testruns.jsonl record and the Server.log lines written while it ran: mod-leeroy's
`tjs_encounter` and the dojo observer's lines (DojoTjs.h's Format*). A boss is mari, lorewalker, liu or sha.

    tjs_encounter boss=<boss> event=<event> ms=<count> alive=<count> deaths=<count>[ reason=<reason>]
        engage opens a pull, wipe or done closes it (at most one done per boss); beaten (the beaten blow), hydro_rearm,
        burst_rearm, bounds_end (reason figments|expiry) and breath_retry (reason no_kill|no_breath|no_killer) belong
        to the pull they fall in, and none outside one. Lorewalker's pull runs from the Scroll's death.
    dojo_tjs_open instance=<count> forced=none|suns|trial
        one per run, at its first player in: it and the mech line bound the run's span, which the sets runner pairs
        with the dc record. forced is the force the training build's hook applied (A21 Q2), which A9 and the
        per-variant bars read; the judge never reads instance
    dojo_tjs_fight boss=<boss> pull=<count1> result=kill|wipe ms=<count> tank_loss_pct_s=<rate> variant=<variant>
        one per boss pull, a kill line for each boss with a done line and none for any other; variant is suns or trial
        for Lorewalker (GetData(DATA_LOREWALKER_VARIANT)) and none for the others
    dojo_tjs_end instance=<count> pull=<count1> boss=<boss> result=kill|wipe|reset|lost|unknown ms=<count>
                 boss_pct=<rate|na> alive=<count|na> home_yd=<rate|na>
                 evade=none|no_hostiles|boundary|sequence|no_path|other
        one per boss pull, after its fight line (PM 2026-12-24): how it ended (the whole party dead, the boss gone with
        members alive, the party gone, or nobody read who was alive), his health and distance from home as he last
        fought, the living members, and the core's reason when he evaded. The sets' bars don't read it; a stimulus's
        gate asks for one of each pull it makes (INSTANCE)
    dojo_tjs_hit spell=<count> victim=<count1> role=tank|healer|dps src=<count> ms=<count>
                 floor_band=wading|lower|dry|unknown pct=<rate>
        a hit of HIT_SPELLS (spell 0 is the Sha's melee) as a share of the victim's maximum health, for C7's report;
        unknown: GetHeight found no floor under the victim (r1 M3)
    dojo_tjs_xp member=<count1> level=86 gained=<count> needed=1791300 lib_elites_killed=<count> variant=suns|trial
                gained5=<count> dead_kills=<count> paying_kills=<count>
        one per member at the run's close (G10): gained5 is each kill's amount scaled to a five-member share
        (amount x 0.28 / the core's xpRate), and one that cannot be read is na: no data, which never hides another
        member's fail; dead_kills the paying kills the member was dead for
    dojo_tjs_mech instance=<count> <every MECH field>
        exactly once per run, at its close. A field is the kill pull's (afresh at each engage, kept at the kill) unless
        it says "run". A time from an event to another that never came reads to the run's close (read long). A boss's
        kill fields (KILL_FIELDS) are na, None here, in a run without its kill; the last-pull ones (LAST_PULL), which
        the close writes from the last pull without a kill, are na only for a boss never pulled (PM 2026-12-23). The
        line is unusable when a boss with a done line has one na, or, with the fight lines usable, when a boss without
        a kill has a value in another of its kill fields or a last-pull field disagrees with its fight lines.
            done_mask            the instance's boss states at close, bit i set when boss i is DONE (G2, G3)
            waters, burst, bubble_dmg   Mari: Corrupt Living Waters dead, Bubble Burst 106612 seen, hits on her while
                                 106062 held
            phase1_ms, hydro_volleys   from engage to Bubble Burst's start; DATA_HYDRO_VOLLEYS. The re-arms reported
                                 are the hydro_rearm lines in each Mari kill pull, no mech field (A21 Q5), and G7
                                 reports the burst_rearm lines of every Mari pull the same way
            hydro_pairs, hydro_members_max   (volley, member) pairs Hydrolance landed (106267, 106105, 106104), and the
                                 most members one volley reached
            wash_seen, wash_ticks, wash_hits_max   samples with Wash Away 106331 on Mari; DATA_WASH_TICKS; the most
                                 106334 hits on one member
            variant              the told variant: none (no story), suns or trial
            suns_dead, zao_corrupted   suns dead, then Zao corrupted (120000)
            intensity_max_59051, intensity_max_59726, ultimate_casts   Strife's and Peril's most Intensity 113315
                                 stacks; Ultimate Power 113309 casts
            essence_pct, yulon_pct   Liu's health % at the first sample that sees Jade Essence 106797 on her, and at
                                 the first that sees Yu'lon 56762
            jade_fire_puddles, jade_fire_streak_s_max   Jade Fire 56893 summoned; the most seconds in a row (R6) one
                                 player took Jade Fire 107110
            bounds_casts, bounds_by_figments, bounds_expired   Bounds of Reality 117665 applied, ended by its figments,
                                 run out
            gathering_doubt_seen, release_heals, touch_dispels   Gathering Doubt 117570 seen on a figment; Release
                                 Doubt 106112 heals on the Sha; Touch of Nothingness 106113 dispels
            suns_selectable, sun_ms_max, shas_released, sha_ms_max, shas_melee_hit   G12: suns made selectable and the
                                 longest from selectable to dead; Haunting Shas 58856 released, the longest from
                                 release to dead, and those a melee damage dealer hit
            door_mari_wrong      (run) samples where door 213545 disagreed with Mari's state
            door_mari_samples, door_sha_samples   (run) samples with door 213545 loaded while Mari fought, and door
                                 213548 while the Sha did: with none and no wrong one, C1 has no reading of that door
            twin_opened, twin_after_ms, exits_opened, exits_after_ms   (run) door 213544 and both exits (213549,
                                 213550) opened, and how long after the second of Mari's and Lorewalker's DONE
            doors_early          (run) flag: door 213544 or either exit, which share its trigger, opened before the
                                 later of Mari's and Lorewalker's DONE, or with either never DONE (A19 M10, A20)
            door_sha_wrong       (run) samples of the Sha IN_PROGRESS with door 213548 open
            kill17_ms, liu_summoned, liu_after_ms   (run) from the open to the 17th courtyard kill (0 for none), Liu
                                 summoned, and how long after it
            mari_loot ... first_loot_empty   C3: each kill's loot list and encounter credit; Lorewalker's holder entry
                                 (Zao, or the trial's second foe dead) and the trial's empty first list
            figments_expected, figments_made   living members at each Bounds, summed, and the figments made
            figments_wrong       the Bounds whose figments made differ from the living members (A19 M3)
            water4_to_burst_ms, burst_end_to_bubble_gone_ms   C5's Mari chain: from the fourth water's death to Bubble
                                 Burst's start, and from its cast's end to 106062 gone, each read long to the pull's
                                 close (the earlier of the party's wipe, its last member dead, and Mari's evade or
                                 reset; A20). A cast that never ended reads from when it was due: 4 s after its last
                                 start, at most 9 s after its first (A27)
            bubble_stuck_pulls   (run, every Mari pull) the pulls that saw the fourth water die and then no Bubble Burst
                                 within 7 s, or Bubble Burst and 106062 still on her 2 s after its cast ended (A20)
            bubble_gone_seen     (run) flag: 106062 left her after the last Mari pull's Bubble Burst; without her DONE,
                                 it reads a gone time at or under 2 s as not stuck (A22 N1)
            lethal_to_breath_ms, lethal_seen, breath_to_done_ms   C5's Liu chain (the kill's, else the last pull's);
                                 lethal_seen flags that the observer saw Yu'lon's lethal hit, without which a Liu
                                 kill's chain is no reading (A21 Q17)
            waters_ticks, waters_hits, waters_hits_dry, waters_hits_wading   (run, every Mari pull) DATA_WATERS_TICKS
                                 and Corrupted Waters 115167 hits, by the collision floor under the victim
            waters_hits_unknown  (run, every Mari pull) those hits with no floor found: C6 reads its run as
                                 unread, never a pass, unless a dry hit fails it (r1 M3)
            mari_reach           her combat reach in phase 2 (C7)
            touch_applications, touch_holders_max, nothingness_pulses, nothingness_hits   (run, every Sha pull) 106113
                                 applications, the most members holding it at once, Nothingness 106228 pulses and hits

The record needs `bossesKilled` and `durationS` (non-negative integers) and `deaths` (a list, or a count). A clear is
the instance's own four boss states DONE (R2), never dc's `bossesKilled`. An "every kill" bar reads the runs that killed
its boss; an "n of 10" bar counts all ten runs, a run without the kill counting against it, and one "n of 10" over
a list of clauses counts a run only when it passes every clause (A18). A floor gates only a pass (R8 as A14 reads it):
below it, a reading inside its bound is no data for that run and one that breaks it fails; only Hydrolance's floor,
which makes its volley numbering valid at all, leaves every reading below it unread. A run whose lines a bar needs are
unusable is unread. A set A run whose told variant is not its forced one, or whose open line names no force, is
unread for the per-variant bars (A9, A21). Unless set A holds five runs of each force, no per-variant bar passes: a
fail in the runs whose force was read and matches still fails it, the trial's ratio counting the runs short of five
as unread, and anything else is no data, named with the counts (A21 Q2, A22 N3). A Bounds cross-check mismatch leaves
only the Bounds clause unread, unless either source shows an expiry (A8, A15, A20).

A bar on a fight that a run may not reach reads the runs that reached it (rule E, the owner's decision of 2026-12-24):
the bars over every kill in G7, C3, C4 and C5, G12 (Lorewalker's kills in either half, for the suns' half has five
runs), C8 (the runs that engaged the Sha), C6 and C1's door for Mari (those that engaged her), C1's twin doors (those
with Mari and Lorewalker done), its door for the Sha (those that engaged him) and C2 (those with a 17th courtyard
kill). It needs REACHED_NEED of set A's ten, each of which has to meet the bar; with fewer it is no data. C1, C2 and C6
name the others. A run that fought a boss behind that point did get there, whichever of its lines says so, by his name
or a mob's entry, and so did one behind the doors past Mari and Lorewalker, or one that ended within 10 s of its 17th
kill: without the reading they are unread, never left out. So is a run for a bar over a boss's kills, when it tells of
his death, or of him while no encounter line does. And so is one with any of these lines glued to other text or damaged,
for nobody can say what it told (gates.torn; PM, 2026-12-30).

A bar that passes with nobody hit needs proof that a hit would be counted (gate rule H, as A29 registered it on
2026-12-24): one hit line of the row's own spells, in either set or in a stimulus of the same build (PM, 2026-12-31),
for Hydrolance, Wash Away and Jade Fire (G7) and Corrupted Waters (C6), and for C6 another on dry floor in Mari's room.
C5 reads a Liu kill only with her beaten line in its pull. Lines that say the same have to agree, or G5 has no data
(gates.ends): the wipe lines and the fight lines' wipes, the engages and the ends, the members missing at a kill and its
deaths, and the deaths that an event inside a pull tells of and those at its end. So do these rows' hit lines and their
counts (PM, 2026-12-31): lines that show on their own what the row forbids fail it as the count would, whatever the
count says, and lines that only say more than the count leave the run unread for that row. Mari's and Liu's are compared
for a boss pulled once, as a line names no pull; the waters' always. Set B's dry hits are named beside C6, which judges
set A alone.

Every unread or excluded run is named by number. No data is never a pass (R1); a known fail beats no data: a count the
unread runs could not rescue, a read run failing an every-run or every-kill bar, or one part of a bar failing while
another has no data fails it; only a median (G4-G6) goes no data on an unread run (A16). G5's deaths a clear come from
dc's record, which counts trash deaths too: the stricter source (A19 M7). A band applies to the written two-decimal
value, the contract's registered resolution (A19 M8). C7's medians include hits from wiped pulls, as a hit line carries
no pull: a report, not a bar. Verdicts carry ids and counts only."""

from __future__ import annotations

import contextlib
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field

from . import gates as g
from .gates import Boot, Gate, LoadIds, Malformed, Run  # noqa: F401

MAP = 960
LABEL = "Temple of the Jade Serpent"
INSTANCE_SCRIPT = "instance_temple_of_the_jade_serpent"  # set only by jade-serpent-960's UPDATE (--revise-exit)
BOSSES = ("mari", "lorewalker", "liu", "sha")  # the instance's encounter numbers 0-3
# S4's Lorewalker wipes: the three registered cases (G8), then the Scroll's slow return (C1-S4).
CASES = ("suns2", "strife6", "peril-dead", "scroll-decay")
REGISTERED_CASES = CASES[:3]
# mod-leeroy's TjsPolicy::PlayerAuras and DoneBuffs (LeeroyTjsPolicy.cpp), which test_tjs_judge pins.
PLAYER_AURAS = {"mari": (106653, 115167, 128437), "lorewalker": (), "liu": (106823, 106841),
                "sha": (106113, 106290)}
DONE_BUFFS = (122714, 121483, 118714)
# Every creature mod-leeroy's Temple of the Jade Serpent scripts name (their NPC_ values, which test_tjs_judge pins):
# S3's fixture is alone in the instance, so an aura it keeps from one of them is the boss fight's.
TJS_ENTRIES = frozenset((
    56439, 56448, 56511, 56542, 56586, 56658, 56732, 56762, 56789, 56792, 56843, 56861, 56871, 56872, 56873, 56874,
    56882, 56893, 56915, 57080, 57109, 58319, 58815, 58826, 58856, 58865, 59051, 59149, 59544, 59545, 59546, 59547,
    59552, 59553, 59555, 59726, 62171, 62358, 65317, 65393))

QUICK_KILL_MS = 5000  # G9: every kill within 5 s of the pull
LIU_BACK_MS = 60000  # G8 S1
RESET_MS = 10000  # G8 S4 (the Scroll back, and every foe gone, each on its own clock) and the Scroll's return
KILLS_SAVED = 9  # G8 S2: the courtyard count restart-prep leaves, read at the restart's first sample
SUN_TRIGGERS = 5  # G8 S4: the next suns pull's
LIU_SUMMON_MS = 10000  # G8 S2 and C2
ULTIMATE_MS = 3000  # G7 S7 (a)
FIGMENT_DEAD_MS = 2000  # G7 S7 (b)
BOUNDS_BACK_MS = 1000  # G7 S5 (A30): from the last figment's death to the end of the Bounds
BOUNDS_FIGHT_MS = 10000  # and on to his first blow or cast on a member
ARRIVAL_YD = 1.0  # G11
BOTS = 4
BOTS_MS = 30000
SCROLL_DECAY_S = 310  # the Scroll's corpse lasts 5 min 10 s

STIM_TAG = "dojo_tjs_stim"
LOREWALKER = {"case": CASES, "variant": ("suns", "trial"), "scroll_back_ms": "count",
              "scroll_path": ("object", "spawn_id", "none"), "scroll_backs": "count", "foes_left": "count",
              "foes_gone_ms": "count", "suns_next": "count", "done_at_death": "count", "next_done": "flag"}
DECAY = {"scroll_dead_s": "count", "scroll_looted": "flag", "story_again": "flag"}
S7_PARTS = {"a": {"stack10_ms": "count", "ultimate_ms": "count", "intensity_after": "count", "ultimate_casts": "count",
                  "ultimate_aura": "flag", "intensity_on": "flag|na", "blows_landed": "count",
                  "since_blow_ms": "count|na"},
            "b": {"release_heals": "count", "figment_dead_ms": "count"}}
BOUNDS_REASONS = ("figments", "expired", "reset", "early", "na")  # why S5's first Bounds ended; na: it still held
STIM = {"wipe": {"phase3": "flag", "summons_left": "count", "liu_back_ms": "count", "phase2_again": "flag"},
        "quickkill": {"boss": "boss", "kill_ms": "count", "auras_left": "ids", "casters": "ids"},
        "lorewalker-wipe": LOREWALKER,
        "s7": {"s7_part": tuple(S7_PARTS)},
        "restart": {"kills_saved": "count", "twin_open": "flag", "exits_open": "flag", "liu_ms": "count"},
        "bounds": {"living": "count1", "figments_made": "count", "held": "flag", "back_ms": "count|na",
                   "fights_ms": "count|na", "reason": BOUNDS_REASONS},
        "figments": {"living": "count1", "figments_made": "count", "killed_before_ms": "count",
                     "touch_applications": "count", "touch_holders_max": "count"},
        "entrance": {"arrived": "flag", "arrival_dist": "rate", "bots": "count", "bots_ms_max": "count",
                     "exit_dist": "rate", "refused79": "flag"}}
# C1-S2 and C1-S4 are clauses of C1, whose verdict is the AND of its clauses (PM, 2026-12-22).
STIM_GATES = ("G7-S7", "G7-S5", "G8", "G9", "G11", "C1-S2", "C2-S2", "C4-S5", "C8-S5", "C1-S4")


def stim_schema(name: str, fields: dict) -> dict:
    """One line's fields: the stimulus's, with the Scroll's slow case's three more and each S7 part's own."""
    schema = STIM[name]
    if name == "lorewalker-wipe" and fields.get("case") == "scroll-decay":
        return schema | DECAY
    if name == "s7" and fields.get("s7_part") in S7_PARTS:
        return schema | S7_PARTS[fields["s7_part"]]
    return schema


WRITTEN_BY = {"bounds": "figments"}  # S5 writes two kinds of line; every other stimulus writes its own
ENDED = "ended"  # beside the lines in stimulus_gates: how each stimulus without a line ended, by its name (and part)


def _ended(stimuli: dict, name: str) -> str:
    """How the stimulus ended without a line, or each of its cases or parts, for a verdict with nothing to read."""
    return "".join(f"; {key} ended {why}" for key, why in stimuli.get(ENDED, {}).items()
                   if key == name or key.startswith(f"{name}-"))


def _stim(stimuli: dict, name: str) -> tuple[list[dict] | None, str]:
    """Every line of one name, typed; a line of another stimulus, or a quick kill whose auras and casters do not pair
    up, is malformed."""
    writer = WRITTEN_BY.get(name, name)
    try:
        out = []
        for fields in g.raw(stimuli.get(writer, []), STIM_TAG):
            if WRITTEN_BY.get(fields.get("name"), fields.get("name")) != writer:
                raise Malformed(f"stimulus {name}: a line of another stimulus")
            if fields["name"] != name:
                continue
            row = g.typed(fields, stim_schema(name, fields), f"stimulus {name}", BOSSES)
            if name == "quickkill" and len(row["auras_left"]) != len(row["casters"]):
                raise Malformed("stimulus quickkill: auras and casters unpaired")
            out.append(row)
    except Malformed as e:
        return None, str(e)
    return (out, "") if out else (None, f"no {name} stimulus{_ended(stimuli, writer)}")


def _each(rows: list[dict] | None, why: str, ok, label: str):
    if rows is None:
        return None, why
    good = sum(1 for r in rows if ok(r))
    return good == len(rows), f"{label} in {good}/{len(rows)}"


INTENSITY_ON = {1: "on", 0: "off", None: "not read"}


def _s7(stimuli: dict) -> Gate:
    """(a) Ultimate Power within 3 s of the 10th Intensity stack, the stacks gone at the cast, one cast while its aura
    holds, and that aura seen on him (A23); whether Intensity itself was on him a second after the first blow, and the
    blows that landed, are only printed. A foe hit in his fight without Intensity ever on him has a line too, with no
    cast (PM 2026-12-24). (b) Release Doubt heals the Sha exactly once, its figment dead within 2 s of the heal."""
    rows, why = _stim(stimuli, "s7")
    checks = {"a": (lambda r: r["ultimate_ms"] <= ULTIMATE_MS and r["intensity_after"] == 0
                    and r["ultimate_casts"] == 1 and r["ultimate_aura"] == 1,
                    "S7 (a): one Ultimate Power within 3 s, its aura on him, Intensity gone"),
              "b": (lambda r: r["release_heals"] == 1 and r["figment_dead_ms"] <= FIGMENT_DEAD_MS,
                    "S7 (b): one Release Doubt heal, its figment dead within 2 s")}
    parts = []
    for part, (ok, label) in checks.items():
        mine = None if rows is None else [r for r in rows if r["s7_part"] == part] or None
        verdict, detail = _each(mine, why if rows is None else f"no S7 ({part}){_ended(stimuli, f's7-{part}')}", ok,
                                label)
        if mine and part == "a":
            detail += "".join(f"; Intensity {INTENSITY_ON[r['intensity_on']]} 1 s after the first blow, "
                              f"{r['blows_landed']} blows landed in {r['since_blow_ms'] or 0} ms" for r in mine)
        parts.append((verdict, detail))
    return g.gate("G7-S7", parts, fail_first=True)


def _bounds_end(stimuli: dict) -> Gate:
    """G7's S5 (A30): the first Bounds makes one figment for each living member, holds while one of them lives, ends by
    the last one's death and with it, and he fights a member again. A time that is missing was never reached, and
    fails."""
    def ok(r):
        return (r["figments_made"] == r["living"] and r["held"] == 1 and r["reason"] == "figments"
                and r["back_ms"] is not None and r["back_ms"] <= BOUNDS_BACK_MS
                and r["fights_ms"] is not None and r["fights_ms"] <= BOUNDS_FIGHT_MS)
    rows, why = _stim(stimuli, "bounds")
    verdict, detail = _each(rows, why, ok, "S5: one figment for each member, the Bounds held, ended by the last one's "
                                           "death within 1 s, and he fought again within 10 s")
    return g.gate("G7-S5", [(verdict, detail + "".join(
        f"; {r['figments_made']} figments for {r['living']}, held {r['held']}, reason {r['reason']}, "
        f"back {r['back_ms']} ms, fighting {r['fights_ms']} ms" for r in rows or ()))])


def _registered(rows: list[dict] | None, why: str):
    """G8's S4: each registered case resets within 10 s (the Scroll back, and every foe gone, each read from the wipe
    on its own clock; none left at the reading), the next pull reaches its DONE, the next suns pull sees five sun
    triggers, and after one trial foe's death DONE comes only at the second."""
    if rows is None:
        return None, why

    def ok(r):
        return (r["scroll_back_ms"] <= RESET_MS and r["foes_gone_ms"] <= RESET_MS and r["foes_left"] == 0
                and r["next_done"] == 1
                and (r["case"] != "suns2" or r["suns_next"] == SUN_TRIGGERS)
                and (r["case"] != "peril-dead" or r["done_at_death"] == 2))
    mine = [r for r in rows if r["case"] in REGISTERED_CASES]
    good = sum(1 for r in mine if ok(r))
    missing = [c for c in REGISTERED_CASES if c not in {r["case"] for r in mine}]
    detail = f"S4: reset in 10 s and DONE next in {good}/{len(mine)}" + (
        f"; none of {', '.join(missing)}" if missing else "")
    if good < len(mine):
        return False, detail
    return (None if missing else True), detail


def _g8(stimuli: dict) -> Gate:
    wipes = _each(*_stim(stimuli, "wipe"),
                  lambda r: r["phase3"] == 1 and r["summons_left"] == 0 and r["liu_back_ms"] <= LIU_BACK_MS
                  and r["phase2_again"] == 1, "S1: every summon gone, Liu back in 60 s, phase 2 again")
    restarts = _each(*_stim(stimuli, "restart"), lambda r: r["kills_saved"] == KILLS_SAVED and r["twin_open"] == 1
                     and r["liu_ms"] <= LIU_SUMMON_MS, f"S2: {KILLS_SAVED} kills kept, the door open, Liu in 10 s")
    return g.gate("G8", [wipes, restarts, _registered(*_stim(stimuli, "lorewalker-wipe"))], fail_first=True)


def _g9(stimuli: dict) -> Gate:
    """One quick kill of each boss; one second after it, no aura of the boss's PlayerAuras and none a temple creature
    cast, the DONE buffs aside. A kill past 5 s reads nothing; an aura left fails whatever else is missing."""
    rows, why = _stim(stimuli, "quickkill")
    if rows is None:
        return Gate("G9", "no data", why)
    quick = [r for r in rows if r["kill_ms"] <= QUICK_KILL_MS]

    def left(r):
        return sum(1 for aura, caster in zip(r["auras_left"], r["casters"]) if aura not in DONE_BUFFS
                   and (aura in PLAYER_AURAS[r["boss"]] or caster in TJS_ENTRIES))
    most = {b: max((left(r) for r in quick if r["boss"] == b), default=0) for b in BOSSES}
    detail = (f"{len(quick)} of {len(rows)} kills within {QUICK_KILL_MS // 1000} s, most auras left: "
              + " ".join(f"{b}={n}" for b, n in most.items())
              + "".join(f"; {b}: no aura of his own to check" for b in BOSSES if not PLAYER_AURAS[b]))
    if any(most.values()):
        return Gate("G9", "fail", detail)
    if sorted(r["boss"] for r in quick) != sorted(BOSSES) or len(rows) != len(BOSSES):
        return Gate("G9", "no data", f"S3 needs one quick kill of each boss, {len(BOSSES)} in all; {detail}")
    return Gate("G9", "pass", detail)


def _g11(stimuli: dict) -> Gate:
    ok, detail = _each(*_stim(stimuli, "entrance"),
                       lambda r: r["arrived"] == 1 and r["arrival_dist"] <= ARRIVAL_YD and r["bots"] == BOTS
                       and r["bots_ms_max"] <= BOTS_MS and r["exit_dist"] <= ARRIVAL_YD and r["refused79"] == 1,
                       "arrived within 1 yd, 4 bots in 30 s, back at niche 7 within 1 yd, level 79 refused")
    return g.gate("G11", [(ok, detail)])


def _scroll_back(stimuli: dict) -> Gate:
    """C1's Scroll clause (#696 re-review r2 N2): a wipe more than 310 s after the Scroll's death, its gold unlooted,
    brings it back within 10 s by its spawn id, logged once, and the story starts again; and a registered case shows
    the object path, logged once."""
    rows, why = _stim(stimuli, "lorewalker-wipe")
    if rows is None:
        return Gate("C1-S4", "no data", why)
    decay = [r for r in rows if r["case"] == "scroll-decay"]
    read = [r for r in decay if r["scroll_dead_s"] > SCROLL_DECAY_S and r["scroll_looted"] == 0]
    if not decay:
        spawn = (None, "no scroll-decay case")
    elif len(read) < len(decay):
        spawn = (None, f"scroll-decay: {len(decay) - len(read)} waited 310 s or less, or looted")
    else:
        spawn = _each(read, "", lambda r: r["scroll_back_ms"] <= RESET_MS and r["scroll_path"] == "spawn_id"
                      and r["scroll_backs"] == 1 and r["story_again"] == 1,
                      "scroll-decay: back by its spawn id in 10 s, once, the story again")
    objects = [r for r in rows if r["case"] in REGISTERED_CASES and r["scroll_path"] == "object"]
    obj = _each(objects or None, "no registered case brought the Scroll's object back",
                lambda r: r["scroll_backs"] == 1, "the object path, once")
    return g.gate("C1-S4", [spawn, obj], fail_first=True)


def _restart(stimuli: dict, name: str, ok, label: str) -> Gate:
    return g.gate(name, [_each(*_stim(stimuli, "restart"), ok, label)])


def _figments(stimuli: dict, name: str, ok, label: str, needs=None) -> Gate:
    rows, why = _stim(stimuli, "figments")
    if rows is not None and needs is not None and not all(needs(r) for r in rows):
        return Gate(name, "no data", f"{label}: nothing to read")
    return g.gate(name, [_each(rows, why, ok, label)])


def stimulus_gates(stimuli: dict[str, list[str]], ended: dict[str, str] | None = None) -> list[Gate]:
    """The stimulus runner's verdicts, in STIM_GATES' order, from the stimuli's lines and their instances' alone;
    `ended` only names, in a verdict without a line, how that stimulus ended."""
    stimuli = {**stimuli, ENDED: ended or {}}
    return g.ended([
        _s7(stimuli), _bounds_end(stimuli), _g8(stimuli), _g9(stimuli), _g11(stimuli),
        _restart(stimuli, "C1-S2", lambda r: r["twin_open"] == 1 and r["exits_open"] == 1,
                 "every door open after the restart"),
        _restart(stimuli, "C2-S2", lambda r: r["liu_ms"] <= LIU_SUMMON_MS, "Liu within 10 s of the 17th kill"),
        _figments(stimuli, "C4-S5", lambda r: r["figments_made"] == r["living"], "one figment per living member"),
        _figments(stimuli, "C8-S5", lambda r: r["touch_holders_max"] == 1, "one Touch holder at a time",
                  needs=lambda r: r["touch_applications"] >= 1),
        _scroll_back(stimuli)], stimuli, INSTANCE)


# The sets' judge: G1-G12 and C1-C8 over set A (ten runs at 86) and set B (five at 85).

CLEAR_LIMIT_S = 3000
ALL_DONE = 0b1111
MARI_AND_LOREWALKER = 0b0011
SET_86, SET_85 = 10, 5
CLEARS_86, CLEARS_85 = 9, 3
REACHED_NEED = 9  # rule E: a late fight's bar needs this many of set A's ten to have reached it
SUNS_RUNS = 5  # set A forces the suns in five runs and the trial in five (R7), each read from its open line (A21)
WINDOWS_MS = {"mari": (100000, 240000), "lorewalker suns": (60000, 180000), "lorewalker trial": (60000, 180000),
              "liu": (70000, 180000), "sha": (90000, 220000)}
MIN_KILL_MS = 30000
MARI_FLOOR_MS = 60000  # four waters, each called 12-16 s after the last died
LOREWALKER_TALK_MS = {"suns": 30641, "trial": 29860}  # Lorewalker.cpp: the Scroll's death to the suns, or the foes
TOUGH_NEED = 2
TOUGH_PCT_S = 2.0
WIPES_MAX = 2  # G5: a boss wiped in at most 2 of 10 runs
XP_LEVEL = 86
# G1: the four files' staged rows as ids.load_ids reads them (the two install_cata slugs whole, the two layers through
# G1's tables; task10d-sets-design.md, PM 2026-12-23): creature_template 46 + gameobject_template 9 entries, creature
# 150 + gameobject 9 guids (159 numbers, 8 in both), spell_dbc 147 from jade-serpent-spells.
LOAD_COUNTS = {"entries": 55, "guids": 151, "spells": 147}
XP_NEEDED = 1791300  # level 86's XP
XP_RANGE = (537390, 644868)  # 30-36% of it
XP_MEMBERS = frozenset(range(1, 6))  # A13: the dc party's five members
ZAO = 58826
TRIAL_FOES = (59051, 59726)  # Strife, Peril
SUNS = 5
ESSENCE_PCT = (65.0, 70.0)  # A3 (PM): Liu's health % at the first sample that sees Jade Essence 106797
YULON_PCT = (25.0, 30.0)  # and at the first sample that sees Yu'lon 56762
ROW_NEED, TRIAL_NEED = 8, 4  # G7's "in >= 8/10" rows, and the trial's "in >= 4/5"
HYDRO_MEMBERS = 3
WASH_HITS = 4
STREAK_S = 3  # R6: "3 s in a row"
STREAK_GAP_MS = 1500  # and the longest gap between two hits of a row
WATERS_BANDS = ("dry", "wading", "unknown")  # the floors with a count of their own
SUN_MS = 60000
HAUNTING_MS = 30000
L2_AT = 2
DOOR_MS = 2000
BURST_MS = 7000
BUBBLE_GONE_MS = 2000
BREATH_MS = 15000
BREATH_DONE_MS = 10000
LIU_STUCK_MS = 30000
GUARD_KILLS = ("no_kill", "no_breath")  # A10: no_killer is no I16 retry
# C7's hit groups (the Sha's melee is spell 0); Corrupted Waters' hits carry C6's floor bands.
HIT_GROUPS = (("hydrolance", (106267, 106105, 106104)), ("wash_away", (106334,)), ("jade_fire", (107110,)),
              ("wither_will", (106736,)), ("sha_melee", (0,)))
CORRUPTED_WATERS = 115167
NOTHINGNESS = 106228  # on the mechanics line (nothingness_hits) and in S5's own line, so no hit line may name it
HIT_OF = {"hydrolance": "mari", "wash_away": "mari", "jade_fire": "liu", "wither_will": "sha", "sha_melee": "sha"}
HIT_SPELLS = {s: HIT_OF[name] for name, ids in HIT_GROUPS for s in ids} | {CORRUPTED_WATERS: "mari"}
COUNTED_HITS = tuple(sorted(set(HIT_SPELLS) - {0} | {NOTHINGNESS}))  # 0 is the Sha's melee
# Gate rule H as A29 registered it before any set (PM, 2026-12-24): these rows pass with nobody hit, so a pass needs one
# hit line of the row's own spells in either set or a stimulus. The observer writes it for a hit that it counted.
HIT_ROWS = {label: dict(HIT_GROUPS)[name] for label, name in (
    ("Hydrolance", "hydrolance"), ("Wash Away", "wash_away"), ("Jade Fire", "jade_fire"))} | {
    "Corrupted Waters": (CORRUPTED_WATERS,)}
# The lines that tell how far a run got, and the fields that say so (gates.torn).
LINES = {"tjs_encounter": "boss event ms", "dojo_tjs_fight": "boss pull result ms", "dojo_tjs_end": "boss result ms",
         "tjs_engaged": "boss by entry", "tjs_credit_lost": "boss entry", "tjs_scroll_back": "path",
         "dojo_tjs_hit": "spell src ms"}
# The bosses' entries, and beside them the mobs that cannot be fought without their boss: Mari's waters, the suns,
# Strife and Peril of Lorewalker's story, Yu'lon and the Jade Fire, the Sha's figments. A line with one of them tells
# of him, and the Scroll comes back only after a wipe on Lorewalker.
ENTRIES = {"mari": 56448, "lorewalker": 56843, "liu": 56732, "sha": 56439}
MET = {entry: boss for boss, entry in ENTRIES.items()} | {
    56511: "mari", **dict.fromkeys((56915, 59051, 59726), "lorewalker"),
    **dict.fromkeys((56762, 56893), "liu"), 56792: "sha"}
OWN_LINES = {"lorewalker": "tjs_scroll_back"}
# The bosses behind each: Mari and Lorewalker die in either order. And the bars that leave a run out of a boss's fight,
# and whose (g.both_say).
BEHIND = {"mari": ("liu", "sha"), "lorewalker": ("liu", "sha"), "liu": ("sha",), "sha": ()}
LEAVES = {**dict.fromkeys(("G4", "G5", "G6", "G7"), BOSSES), "G12": ("lorewalker",),
          "C1": ("mari", "lorewalker", "sha"), "C2": ("liu",), "C3": ("mari", "lorewalker", "liu"), "C4": ("sha",),
          "C5": ("mari", "liu"), "C6": ("mari",), "C8": ("sha",)}
ORDER = tuple(f"G{i}" for i in range(1, 13)) + tuple(f"C{i}" for i in range(1, 9))

OWN_EVENTS = ("beaten", "bounds_end", "breath_retry", "hydro_rearm", "burst_rearm")  # no pull begins or ends with them
EVENTS = ("engage", "wipe", "done", *OWN_EVENTS)
REASONS = {"bounds_end": ("figments", "expiry"), "breath_retry": ("no_kill", "no_breath", "no_killer")}
ENCOUNTER = {"boss": "boss", "event": EVENTS, "ms": "count", "alive": "count", "deaths": "count"}
VARIANTS = ("none", "suns", "trial")
FIGHT = {"boss": "boss", "pull": "count1", "result": ("kill", "wipe"), "ms": "count", "tank_loss_pct_s": "rate",
         "variant": VARIANTS}
OPEN_TAG = "dojo_tjs_open"
OPEN = {"instance": "count", "forced": VARIANTS}
END_TAG = "dojo_tjs_end"
END = {**g.PULL_END, "home_yd": "rate|na",
       "evade": ("none", "no_hostiles", "boundary", "sequence", "no_path", "other")}
HIT = {"spell": "count", "victim": "count1", "role": ("tank", "healer", "dps"), "src": "count", "ms": "count",
       "floor_band": ("wading", "lower", "dry", "unknown"), "pct": "rate"}


def _whole_hits(lines) -> list[dict]:
    """Every whole hit line among these, of a spell that the contract names."""
    hits = []
    for line in lines:
        if g.whole_line(line, "dojo_tjs_hit"):
            with contextlib.suppress(Malformed):
                hits += [h for h in _rows([line], "dojo_tjs_hit", HIT) if h["spell"] in HIT_SPELLS]
    return hits


def _dry(hits: list[dict]) -> bool:
    return any(HIT_SPELLS[h["spell"]] == "mari" and h["floor_band"] == "dry" for h in hits)


def shows(line: str) -> dict[str, float]:
    """The HIT_ROWS that a whole hit line shows (gate rule H, A29), and C6's dry floor in Mari's room."""
    hits = _whole_hits([line])
    return {row: 1 for row, spells in HIT_ROWS.items() if any(h["spell"] in spells for h in hits)} | (
        {"dry floor in Mari's room": 1} if _dry(hits) else {})


# S1 pulls Liu twice; the Sha's quick kill, S5 and S7's part b kill her on the way to him; each case of the Scroll's
# return pulls the Lorewalker twice; S2's prep kills Mari and him, and its restart fights nobody.
INSTANCE = g.Instance(
    tags=(OPEN_TAG, "dojo_tjs_mech"), shows=shows, end=END_TAG, fields=END, bosses=BOSSES,
    engaged={"wipe": (("liu", "liu"),), "quickkill": (("mari",), ("lorewalker",), ("liu",), ("liu", "sha")),
            "lorewalker-wipe": (("lorewalker", "lorewalker"),) * len(CASES), "s7": (("lorewalker",), ("liu", "sha")),
            "restart-prep": (("mari", "lorewalker"),), "restart": ((),), "figments": (("liu", "sha"),),
            "entrance": ((),)},
    reads={"G7-S7": ("s7",), "G7-S5": ("figments",), "G8": ("wipe", "restart-prep", "restart", "lorewalker-wipe"),
           "G9": ("quickkill",), "G11": ("entrance",), "C1-S2": ("restart-prep", "restart"),
           "C2-S2": ("restart-prep", "restart"), "C4-S5": ("figments",), "C8-S5": ("figments",),
           "C1-S4": ("lorewalker-wipe",)})
XP = {"member": "count1", "level": "count", "gained": "count", "needed": "count1", "lib_elites_killed": "count",
      "variant": ("suns", "trial"), "gained5": "count", "dead_kills": "count", "paying_kills": "count"}
MECH_FIELDS = (
    ("done_mask", "count"),
    ("waters", "count"), ("burst", "flag"), ("bubble_dmg", "count"), ("phase1_ms", "count"), ("hydro_volleys", "count"),
    ("hydro_pairs", "count"), ("hydro_members_max", "count"), ("wash_seen", "count"),
    ("wash_ticks", "count"), ("wash_hits_max", "count"),
    ("variant", VARIANTS), ("suns_dead", "count"), ("zao_corrupted", "flag"), ("intensity_max_59051", "count"),
    ("intensity_max_59726", "count"), ("ultimate_casts", "count"),
    ("essence_pct", "rate"), ("yulon_pct", "rate"), ("jade_fire_puddles", "count"),
    ("jade_fire_streak_s_max", "count"),
    ("bounds_casts", "count"), ("bounds_by_figments", "count"), ("bounds_expired", "count"),
    ("gathering_doubt_seen", "count"), ("release_heals", "count"), ("touch_dispels", "count"),
    ("suns_selectable", "count"), ("sun_ms_max", "count"), ("shas_released", "count"), ("sha_ms_max", "count"),
    ("shas_melee_hit", "count"),
    ("door_mari_wrong", "count"), ("door_mari_samples", "count"), ("twin_opened", "flag"), ("twin_after_ms", "count"),
    ("exits_opened", "flag"), ("exits_after_ms", "count"), ("doors_early", "flag"), ("door_sha_wrong", "count"),
    ("door_sha_samples", "count"),
    ("kill17_ms", "count"), ("liu_summoned", "flag"), ("liu_after_ms", "count"),
    ("mari_loot", "flag"), ("mari_credit", "flag"), ("liu_loot", "flag"), ("liu_credit", "flag"),
    ("lore_credit", "flag"), ("lore_holder", "count"), ("lore_loot", "flag"), ("first_loot_empty", "flag"),
    ("figments_expected", "count"), ("figments_made", "count"), ("figments_wrong", "count"),
    ("water4_to_burst_ms", "count"), ("burst_end_to_bubble_gone_ms", "count"), ("bubble_stuck_pulls", "count"),
    ("bubble_gone_seen", "flag"), ("lethal_to_breath_ms", "count"), ("lethal_seen", "flag"),
    ("breath_to_done_ms", "count"),
    ("waters_ticks", "count"), ("waters_hits", "count"), ("waters_hits_dry", "count"),
    ("mari_reach", "rate"), ("waters_hits_wading", "count"), ("waters_hits_unknown", "count"),
    ("touch_applications", "count"), ("touch_holders_max", "count"), ("nothingness_pulses", "count"),
    ("nothingness_hits", "count"))
# The fields a boss's kill pull writes (KillOnly in DojoTjs.h), and those of them the close writes from the last pull
# without a kill (A10, A12, A20, Q17).
KILL_FIELDS = {
    "mari": ("waters", "burst", "bubble_dmg", "phase1_ms", "hydro_volleys", "hydro_pairs", "hydro_members_max",
             "wash_seen", "wash_ticks", "wash_hits_max", "mari_reach", "mari_loot", "mari_credit", "water4_to_burst_ms",
             "burst_end_to_bubble_gone_ms"),
    "lorewalker": ("suns_dead", "zao_corrupted", "intensity_max_59051", "intensity_max_59726", "ultimate_casts",
                   "suns_selectable", "sun_ms_max", "shas_released", "sha_ms_max", "shas_melee_hit", "lore_credit",
                   "lore_holder", "lore_loot", "first_loot_empty"),
    "liu": ("essence_pct", "yulon_pct", "jade_fire_puddles", "jade_fire_streak_s_max", "liu_loot", "liu_credit",
            "lethal_to_breath_ms", "lethal_seen", "breath_to_done_ms"),
    "sha": ("bounds_casts", "bounds_by_figments", "bounds_expired", "gathering_doubt_seen", "release_heals",
            "touch_dispels", "figments_expected", "figments_made", "figments_wrong")}
LAST_PULL = {"mari": ("waters", "burst", "water4_to_burst_ms", "burst_end_to_bubble_gone_ms"),
             "liu": ("lethal_to_breath_ms", "lethal_seen", "breath_to_done_ms")}
# What the mech line counts over every pull of the boss, not only the kill.
MARI_PULLS = ("bubble_stuck_pulls", "bubble_gone_seen", "waters_ticks", "waters_hits", "waters_hits_dry",
              "waters_hits_unknown")
SHA_PULLS = ("touch_applications", "touch_holders_max", "nothingness_pulses", "nothingness_hits")
BEHIND_DOORS = ("twin_opened", "exits_opened", "kill17_ms", "liu_summoned")  # Mari's and Lorewalker's DONE open them
_NA = {name for names in KILL_FIELDS.values() for name in names}
MECH = {name: f"{kind}|na" if name in _NA else kind for name, kind in MECH_FIELDS}


def _rows(lines, tag: str, schema: dict) -> list[dict]:
    return g.rows(lines, tag, schema, BOSSES)


@dataclass
class _Pull:
    events: list[tuple[str, str | None]] = field(default_factory=list)  # (event, reason) inside the pull
    result: str | None = None  # wipe or done; None while open


@dataclass
class _Parsed:
    run: Run
    number: int = 0  # the run's place in its set, from 1, for details
    forcing: bool = False  # a set A run, which must name its force (A21 Q2)
    forced: str | None = None  # the force on its open line, None for none (R7, A21)
    bad: dict[str, str] = field(default_factory=dict)
    killed: int | None = None
    duration: int | None = None
    deaths: int | None = None
    done: dict[str, dict] = field(default_factory=dict)
    engaged: set[str] = field(default_factory=set)
    wiped: set[str] = field(default_factory=set)
    unended: set[str] = field(default_factory=set)  # the bosses with a pull whose end no script line tells
    pulls: dict[str, list[_Pull]] = field(default_factory=dict)
    kills: dict[str, dict] = field(default_factory=dict)
    fought: set[str] = field(default_factory=set)  # the bosses with a fight line: the observer saw a pull
    lorewalker_variants: set[str] = field(default_factory=set)
    mech: dict = field(default_factory=dict)
    hits: list[dict] = field(default_factory=list)
    least: dict[str, int] = field(default_factory=dict)  # what the hit lines alone show of a count (_by_the_lines)
    xp: list[dict] = field(default_factory=list)
    script_expiry: int = 0  # the script's bounds_end reason=expiry lines in the Sha's kill pull (A15, A20)
    mask_suspect: bool = False  # the done mask disagrees with the done lines, so it is no reading of its own
    told: set[str] = field(default_factory=set)  # the bosses that any line tells of, torn or not
    dead: set[str] = field(default_factory=set)  # those whose death one tells of
    torn: bool = False  # whether a line that may have told of one can't be read (gates.torn)

    @classmethod
    def of(cls, run: Run, number: int = 0, forcing: bool = False) -> "_Parsed":
        p = cls(run, number, forcing)
        for kind, step in (("record", p._record), ("encounter", p._encounter), ("fight", p._fight),
                           ("mech", p._mech), ("open", p._open), ("variant", p._variant), ("bounds", p._bounds),
                           ("hit", p._hit), ("xp", p._xp)):
            if run.no_lines is not None and kind != "record":
                p.bad[kind] = run.no_lines
                continue
            try:
                step()
            except Malformed as e:
                p.bad[kind] = str(e)
        p.unended = g.unended(run.lines, "tjs_encounter", "dojo_tjs_fight")
        p.told = g.told(run.lines, "tjs", MET, HIT_SPELLS, OWN_LINES)
        p.dead = g.dead(run.lines, "tjs", ENTRIES)
        p.torn = g.torn(run.lines, "tjs", BOSSES, LINES)
        p._by_the_lines()
        return p

    def _record(self):
        got = g.read_record(self.run, ENTRIES)
        if got is not None:
            self.killed, self.duration, self.deaths = got

    def _encounter(self):
        raws = g.raw(self.run.lines, "tjs_encounter")
        if not raws:
            raise Malformed("tjs_encounter: missing")
        for fields in raws:
            reason = fields.pop("reason", None)
            r = g.typed(fields, ENCOUNTER, "tjs_encounter", BOSSES)
            boss, event = r["boss"], r["event"]
            if (reason is None) != (event not in REASONS) or (reason is not None and reason not in REASONS[event]):
                raise Malformed("tjs_encounter: bad reason")
            pulls = self.pulls.setdefault(boss, [])
            open_pull = pulls[-1] if pulls and pulls[-1].result is None else None
            if event == "engage":
                if open_pull:
                    raise Malformed("tjs_encounter: engage twice")
                pulls.append(_Pull())
                self.engaged.add(boss)
            elif event in ("wipe", "done"):
                if not open_pull:
                    raise Malformed("tjs_encounter: a wipe or done outside a pull")
                if event == "done" and boss in self.done:
                    raise Malformed("tjs_encounter: done twice")
                open_pull.result = event
                if event == "done":
                    self.done[boss] = r
                else:
                    self.wiped.add(boss)
            elif open_pull:  # a note outside a pull (Liu's guard after a wipe) belongs to none
                open_pull.events.append((event, reason))

    def kill_pull(self, boss: str) -> _Pull:
        return next(pull for pull in self.pulls[boss] if pull.result == "done")

    def _fight(self):
        if "encounter" in self.bad:
            raise Malformed("dojo_tjs_fight: tjs_encounter unusable")
        seen = set()
        for r in _rows(self.run.lines, "dojo_tjs_fight", FIGHT):
            key = (r["boss"], r["pull"])
            if key in seen or (r["result"] == "kill" and r["boss"] in self.kills):
                raise Malformed("dojo_tjs_fight: twice")
            seen.add(key)
            self.fought.add(r["boss"])
            if (r["variant"] == "none") != (r["boss"] != "lorewalker"):
                raise Malformed("dojo_tjs_fight: bad variant")
            if r["boss"] == "lorewalker":
                self.lorewalker_variants.add(r["variant"])
            if r["result"] == "kill":
                self.kills[r["boss"]] = r
        if set(self.kills) != set(self.done):
            raise Malformed("dojo_tjs_fight: kill lines do not match the done lines")

    def _mech(self):
        rows = _rows(self.run.lines, "dojo_tjs_mech", MECH)
        if len(rows) != 1:
            raise Malformed("dojo_tjs_mech: missing" if not rows else "dojo_tjs_mech: twice")
        if "encounter" not in self.bad:  # first: a DONE the observer missed also leaves its kill fields na (#726 r1 I1)
            mask = rows[0]["done_mask"]
            if mask > ALL_DONE or {b for i, b in enumerate(BOSSES) if mask >> i & 1} != set(self.done):
                self.mask_suspect = True
                raise Malformed("dojo_tjs_mech: done_mask does not match the done lines")
        self._kill_fields(rows[0])
        self.mech = rows[0]

    def _kill_fields(self, mech: dict):
        """Each boss's kill fields: written in a run that killed it; without the kill, the strictly kill-only ones na
        and the last-pull ones written exactly when the observer wrote a fight line for the boss. Without the fight
        lines only the killed bosses' are checked (PM 2026-12-23)."""
        if "encounter" in self.bad:
            return
        for boss, names in KILL_FIELDS.items():
            for name in names:
                na = mech[name] is None
                if boss in self.done:
                    if na:
                        raise Malformed(f"dojo_tjs_mech: {boss}'s {name} is na in a run that killed it")
                elif "fight" in self.bad:
                    continue
                elif name in LAST_PULL.get(boss, ()):
                    if na == (boss in self.fought):
                        raise Malformed(f"dojo_tjs_mech: {boss}'s {name} is " + ("na with" if na else "set without")
                                        + " a pull on the observer's line")
                elif not na:
                    raise Malformed(f"dojo_tjs_mech: {boss}'s {name} is set in a run without its kill")

    def _open(self):
        rows = _rows(self.run.lines, OPEN_TAG, OPEN)
        if len(rows) != 1:
            raise Malformed("dojo_tjs_open: missing" if not rows else "dojo_tjs_open: twice")
        self.forced = None if rows[0]["forced"] == "none" else rows[0]["forced"]

    def _variant(self):
        """R7 and A9: the told variant, in the Lorewalker fight lines and the mech line, is the forced one, which a set
        A run names on its open line (A21 Q2)."""
        if self.forcing and self.forced is None:
            raise Malformed(f"variant: no force ({self.bad.get('open', 'forced=none')})")
        if "fight" in self.bad or "mech" in self.bad:
            raise Malformed("variant: dojo_tjs_fight or dojo_tjs_mech unusable")
        told = self.mech["variant"]
        if self.lorewalker_variants and self.lorewalker_variants != {told}:
            raise Malformed("variant: the fight lines and the mech line disagree")
        if self.forced and told != "none" and told != self.forced:
            raise Malformed(f"variant: told {told}, forced {self.forced}")

    def _bounds(self):
        """A8: the script's bounds_end lines in the Sha's kill pull are the mech line's two counts."""
        if "encounter" in self.bad or "mech" in self.bad:
            raise Malformed("bounds_end: tjs_encounter or dojo_tjs_mech unusable")
        if "sha" not in self.done:
            return
        ends = [reason for event, reason in self.kill_pull("sha").events if event == "bounds_end"]
        fig, exp = ends.count("figments"), ends.count("expiry")
        self.script_expiry = exp
        mf, me = self.mech["bounds_by_figments"], self.mech["bounds_expired"]
        if (fig, exp) != (mf, me):
            raise Malformed(f"bounds_end: the script's {fig} figments and {exp} expiry lines, the mech line's {mf} "
                            f"and {me}")

    def _hit(self):
        self.hits = _rows(self.run.lines, "dojo_tjs_hit", HIT)
        if any(h["spell"] not in HIT_SPELLS for h in self.hits):
            raise Malformed("dojo_tjs_hit: a spell the contract does not name")

    def _by_the_lines(self):
        """What the hit lines show on their own of the counts of the same hits: never more than a count that counts,
        for one call raises it and keeps the line (gate rule H; PM, 2026-12-31). A line that can't be read shows
        nothing, and hides no other. A line names no pull, so Mari's and Liu's kill fields are told only for a boss
        pulled once. Hydrolance lines at one time are one volley's: its number is the script's count of them. Two of
        one member at different times may be, so they show one pair."""
        hits = []
        for line in self.run.lines or ():
            try:
                hits += _rows([line], "dojo_tjs_hit", HIT)
            except Malformed:
                continue

        def of(row):
            return [h for h in hits if h["spell"] in HIT_ROWS[row]]
        bands = Counter(h["floor_band"] for h in of("Corrupted Waters"))
        self.least = {"waters_hits": bands.total(), **{f"waters_hits_{b}": bands[b] for b in WATERS_BANDS}}
        if "encounter" in self.bad:
            return
        if "mari" in self.done and len(self.pulls["mari"]) == 1:
            struck = {(h["ms"], h["victim"]) for h in of("Hydrolance")}
            washed = Counter(h["victim"] for h in of("Wash Away"))
            self.least |= {"hydro_pairs": len({victim for _, victim in struck}),
                           "hydro_members_max": max(Counter(ms for ms, _ in struck).values(), default=0),
                           "wash_hits_max": max(washed.values(), default=0)}
        if "liu" in self.done and len(self.pulls["liu"]) == 1:
            self.least["jade_fire_streak_s_max"] = _streak(of("Jade Fire"))

    def _xp(self):
        if "mech" in self.bad:
            raise Malformed("dojo_tjs_xp: dojo_tjs_mech unusable")
        for fields in g.raw(self.run.lines, "dojo_tjs_xp"):
            five = {} if g.COUNT.fullmatch(fields.get("gained5", "")) else {"gained5": "na"}
            self.xp.append(g.typed(fields | five, XP | {"gained5": "count|na"}, "dojo_tjs_xp", BOSSES))
        if len({r["member"] for r in self.xp}) != len(self.xp):
            raise Malformed("dojo_tjs_xp: a member twice")
        for r in self.xp:
            if r["level"] != XP_LEVEL or r["needed"] != XP_NEEDED:
                raise Malformed(f"dojo_tjs_xp: level {r['level']} needing {r['needed']}, not {XP_LEVEL} needing "
                                f"{XP_NEEDED}")
            if r["variant"] != self.mech["variant"]:
                raise Malformed("dojo_tjs_xp: not the run's variant")

    def cleared(self) -> bool | None:
        """True or False for a judged run, None when its record or its mech line is unusable. The done mask is read on
        its own, so a bad field elsewhere never hides a non-clear (A19 M4). Never True once the party regrouped."""
        if self.run.crashed or self.run.manual or g.has_regrouped(self.run):
            return False
        mask = self.done_mask()
        if mask is not None and mask != ALL_DONE:
            return False
        if "record" in self.bad or "mech" in self.bad:
            return None
        return self.duration <= CLEAR_LIMIT_S

    def done_mask(self) -> int | None:
        """The mech line's done mask: the typed one, or, when another of its fields is bad, its one raw mech line's;
        None when the mask itself is unusable or disagrees with the done lines."""
        if "mech" not in self.bad:
            return self.mech["done_mask"]
        if self.mask_suspect or self.run.no_lines is not None:
            return None
        try:
            raws = g.raw(self.run.lines, "dojo_tjs_mech")
        except Malformed:
            return None
        value = raws[0].get("done_mask", "") if len(raws) == 1 else ""
        return int(value) if g.COUNT.fullmatch(value) else None

    def clear_problem(self) -> str:
        return self.bad.get("record") or self.bad["mech"]


def cleared(run: Run) -> bool | None:
    """A clear as G2 and G3 count it: all four bosses done within the clear limit, never a crashed or manual run nor one
    whose party regrouped; None when the record or the mech line is unusable."""
    return _Parsed.of(run).cleared()


def _named(runs: list[_Parsed], kinds: tuple[str, ...]) -> str:
    return "; ".join(f"run {p.number}: {next(p.bad[k] for k in kinds if k in p.bad)}" for p in runs)


def _set_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of, unread_aware: bool = False) -> Gate:
    """A bar over set A, its parts from parts_of(read runs, unread runs). A run missing one of its kinds is unread, and
    named: the bar is no data, never a pass. An unread-aware bar still fails when the read runs fail it whatever the
    unread ones hold; a median bar cannot know that and stays no data. Across parts, a fail beats no data."""
    if len(runs) != SET_86:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {SET_86}")
    unread = [p for p in runs if any(k in p.bad for k in kinds)]
    read = [p for p in runs if not any(k in p.bad for k in kinds)]
    if not unread:
        return g.gate(name, parts_of(read, []), fail_first=True)
    if not unread_aware:
        return Gate(name, "no data", _named(unread, kinds))
    return g.gate(name, parts_of(read, unread) + [(None, _named(unread, kinds))], fail_first=True)


def _m(p: _Parsed, key: str):
    return p.mech[key]


def _most(p: _Parsed, count: str) -> int:
    """The count, or what its own hit lines show if that is more."""
    return max(_m(p, count), p.least.get(count, 0))


def _split(p: _Parsed, *counts: str) -> str:
    """Which of these counts are below their own hit lines, "" for none."""
    return ", ".join(f"{count}={_m(p, count)} beside {_most(p, count)} by its hit lines" for count in counts
                     if _most(p, count) > _m(p, count))


def _streak(hits: list[dict]) -> int:
    """R6 from hit lines alone: the most seconds in a row that one member was hit. A gap over STREAK_GAP_MS ends it."""
    longest, chains = 0, {}
    for h in sorted(hits, key=lambda h: h["ms"]):
        first, last = chains.get(h["victim"], (h["ms"], h["ms"]))
        chains[h["victim"]] = (h["ms"] if h["ms"] - last > STREAK_GAP_MS else first, h["ms"])
        first, last = chains[h["victim"]]
        longest = max(longest, 1 + (last - first) // 1000)
    return longest


def _killed(runs: list[_Parsed], boss: str) -> list[_Parsed]:
    return [p for p in runs if boss in p.done]


def _reached(runs: list[_Parsed], *bosses: str):
    """Rule E's floor for the bars over every kill of these bosses."""
    kills = {b: len(_killed(runs, b)) for b in bosses}
    return (True if min(kills.values()) >= REACHED_NEED else None,
            ", ".join(f"{b} killed in {n} of {SET_86}" for b, n in kills.items()) + f" (needs {REACHED_NEED})")


def _fought(p: _Parsed, *bosses: str) -> bool:
    """Whether the run may have fought one of these bosses: any line that names him or a mob of his, torn or not, a hit
    of his, its mask or the fields of the last pull say so, or one of its lines that may tell so can't be read."""
    return "encounter" in p.bad or p.torn or any(
        b in p.engaged | p.told or _m(p, "done_mask") >> BOSSES.index(b) & 1
        or any(_m(p, k) is not None for k in LAST_PULL.get(b, ())) for b in bosses)


def _lost(p: _Parsed, boss: str) -> bool:
    """Whether a boss without a done line may have lost his lines: another one tells of his death or can't be read, or
    anything tells of him while no encounter line does. A run that fought him and never killed him has those, and is
    none of his kills."""
    return boss not in p.done and boss not in g.late(p) and (
        p.torn or boss in p.dead or boss not in p.engaged and _fought(p, boss))


def _lost_note(lost: list[_Parsed], boss: str) -> str:
    return "".join(f"; run {p.number}: {g.TORN if p.torn else f"{boss}'s encounter lines are lost"}" for p in lost)


def _unproven(p: _Parsed, boss: str) -> str | None:
    """Why a run without the boss's kill isn't shown by its lines and its record to have ended before it, or None."""
    if "mech" not in p.bad and _lost(p, boss):
        return g.TORN if p.torn else f"{boss}'s encounter lines are lost"
    return g.unsaid(p, boss, BEHIND[boss], MET, p.engaged | p.wiped)


def _every_kill(runs: list[_Parsed], boss: str, ok, label: str, unread: int, floor=lambda p: True):
    """A bar over every kill of a boss; a kill at or above its floor alone can pass it (A14)."""
    lost = [p for p in runs if _lost(p, boss)]
    return _with(_floored_every(_killed(runs, boss), unread + len(lost), floor, ok, label), _lost_note(lost, boss))


def _counted_any(p: _Parsed, names: tuple[str, ...]) -> bool:
    return any(_m(p, name) for name in names)


def _told_apart(runs: list[_Parsed]) -> tuple[list[_Parsed], list[_Parsed]]:
    """The runs whose told variant is their forced one, and the others (A9: unread for the per-variant bars)."""
    return [p for p in runs if "variant" not in p.bad], [p for p in runs if "variant" in p.bad]


def _variant_note(apart: list[_Parsed]) -> str:
    return "".join(f"; run {p.number}: {p.bad['variant']}" for p in apart)


def _forced(runs: list[_Parsed], variant: str) -> list[_Parsed]:
    return [p for p in runs if p.forced == variant]


def _forces(everyone: list[_Parsed]) -> str:
    """A21 Q2: "" when set A holds five runs of each force; else the note that keeps every per-variant bar from
    passing (A22 N3)."""
    suns, trial = len(_forced(everyone, "suns")), len(_forced(everyone, "trial"))
    if suns == SUNS_RUNS and trial == SET_86 - SUNS_RUNS:
        return ""
    return f"set A forces: suns {suns}, trial {trial} (needs {SUNS_RUNS} of each)"


def _counted(part, off: str):
    """A22 N3: with set A's forces off five and five (off is _forces' note), a per-variant part judged over the runs
    whose force was read and matches keeps a known fail; anything else is no data, named with the counts."""
    if not off:
        return part
    verdict, detail = part
    return (False if verdict is False else None), f"{detail}; {off}"


def _short(everyone: list[_Parsed], variant: str) -> int:
    """A22 N3: the runs a variant's half lacks of its five, unread for its ratio."""
    want = SUNS_RUNS if variant == "suns" else SET_86 - SUNS_RUNS
    return max(0, want - len(_forced(everyone, variant)))


def _with(part, note: str):
    verdict, detail = part
    return verdict, detail + note


def _reading(p: _Parsed, floor, ok, valid: bool = False) -> bool | None:
    """A14: a floor gates only a pass. Below it a reading inside its bound reads nothing and one that breaks it fails;
    a validity floor (valid: Hydrolance's volley numbering) leaves every reading below it unread."""
    if floor(p):
        return ok(p)
    return None if valid or ok(p) else False


def _below_note(blank: list[_Parsed], why: str = "below the floor") -> str:
    return f" ({', '.join(f'run {p.number}' for p in blank)} {why})" if blank else ""


def _floored_ratio(runs: list[_Parsed], unread: int, boss: str, floor, ok, need: int, label: str):
    """An "at most" bar over every run (R8, A14): a run without the kill counts against it."""
    got = {id(p): _reading(p, floor, ok) if boss in p.done else False for p in runs}
    blank = [p for p in runs if got[id(p)] is None]
    verdict, detail = g.ratio([p for p in runs if got[id(p)] is not None], lambda p: got[id(p)], need, label,
                              unread + len(blank))
    return verdict, detail + _below_note(blank)


def _floored_every(population: list[_Parsed], unread: int, floor, ok, label: str):
    got = {id(p): _reading(p, floor, ok) for p in population}
    blank = [p for p in population if got[id(p)] is None]
    verdict, detail = g.every([p for p in population if got[id(p)] is not None], lambda p: got[id(p)], label,
                              unread + len(blank))
    return verdict, detail + _below_note(blank)


def _row(runs: list[_Parsed], unread: int, boss: str, clauses, need: int, label: str):
    """A18: one "in >= n/10" over a list of clauses. A run fails the row when it lacks the kill or a clause it reads
    fails, passes when every clause reads and passes, and is otherwise unread, named with each clause's reason. Each
    clause is (name, reading(run) -> (True, False or None, why)); its own count stays in the detail."""
    states, notes, counts = {}, [], []
    for p in runs:
        if boss not in p.done:
            states[id(p)] = False
            continue
        got = [(name,) + reading(p) for name, reading in clauses]
        verdicts = [v for _, v, _ in got]
        states[id(p)] = False if False in verdicts else None if None in verdicts else True
        if states[id(p)] is None:
            notes.append(f"run {p.number}: " + ", ".join(why for _, v, why in got if v is None))
    for name, reading in clauses:
        read = [reading(p)[0] for p in runs if boss in p.done]
        counts.append(f"{name} {sum(1 for v in read if v)}/{sum(1 for v in read if v is not None)}")
    blank = sum(1 for s in states.values() if s is None)
    verdict, detail = g.ratio([p for p in runs if states[id(p)] is not None], lambda p: states[id(p)], need, label,
                              unread + blank)
    return verdict, f"{detail} [{'; '.join(counts)}]" + "".join(f"; {n}" for n in notes)


def _clause(floor, ok, why: str, valid: bool = False):
    def reading(p):
        got = _reading(p, floor, ok, valid)
        return got, why if got is None else ""
    return reading


def _part(gate: Gate):
    """A stimulus gate as a clause of a set gate."""
    return {"pass": True, "fail": False}.get(gate.verdict), f"{gate.name}: {gate.detail}"


def _median(kills: list[int], key: str, window: tuple[int, int]):
    if not kills:
        return None, f"{key}: no kills"
    lo, hi = window
    median = statistics.median(kills)
    return lo <= median <= hi, f"{key} median {median / 1000:.3f} s ({lo // 1000}-{hi // 1000}), kills {len(kills)}"


def _fight_length(runs: list[_Parsed], unread: list[_Parsed]):
    """G4: no kill under 30 s and no Mari under 60 s, over every read kill, A9 runs included; and each median inside
    its window, Lorewalker's per forced variant (R7). Only the medians go no data on an unread run (A16)."""
    slow = [f"run {p.number} {b} {p.done[b]['ms'] / 1000:.3f} s" for p in runs for b in BOSSES
            if b in p.done and p.done[b]["ms"] < (MARI_FLOOR_MS if b == "mari" else MIN_KILL_MS)]
    kills = sum(len(p.done) for p in runs)
    floors = (False if slow else None if unread else True,
              f"no kill under {MIN_KILL_MS // 1000} s and no Mari under {MARI_FLOOR_MS // 1000} s: {len(slow)} of "
              f"{kills} under" + "".join(f"; {s}" for s in slow) + "; lorewalker's talk alone takes "
              + " or ".join(f"{ms / 1000:.1f} s ({v})" for v, ms in LOREWALKER_TALK_MS.items()))
    if unread:
        return [floors, (None, "medians need every run")]
    told, apart = _told_apart(runs)
    off = _forces(runs)
    parts = [floors, _median([p.done["mari"]["ms"] for p in runs if "mari" in p.done], "mari", WINDOWS_MS["mari"])]
    for variant in ("suns", "trial"):
        key = f"lorewalker {variant}"
        if off:
            parts.append((None, f"{key}: {off}" + _variant_note(apart)))
            continue
        mine = [p for p in apart if p.forced == variant]
        if mine:
            parts.append((None, key + _variant_note(mine)))
            continue
        parts.append(_median([p.done["lorewalker"]["ms"] for p in _forced(told, variant) if "lorewalker" in p.done],
                             key, WINDOWS_MS[key]))
    return parts + [_median([p.done[b]["ms"] for p in runs if b in p.done], b, WINDOWS_MS[b]) for b in ("liu", "sha")]


def _deaths(runs: list[_Parsed], unread: list[_Parsed]):
    """G5. The wipe count is a count, so a known fail stands beside an unread run; the medians do not (A16)."""
    if not unread:
        return g.deaths(runs, BOSSES)
    return [(False if wipes > WIPES_MAX else None, f"{boss} wiped in {wipes}/{len(runs)} read runs (max {WIPES_MAX})")
            for boss, wipes in ((b, sum(1 for p in runs if b in p.wiped)) for b in BOSSES)]


def _not_trivial(runs: list[_Parsed], unread: list[_Parsed]):
    """G6: Liu's ten kills, the Sha's ten and the trial's five (Strife and Peril); Zao never melees. A run that told
    another variant is left out and named, and the medians go no data on it (A9, A19 M2)."""
    told, apart = _told_apart(runs)
    off = _forces(runs + unread)
    if off or apart:
        return [(None, "Liu's, the Sha's and the trial's medians" + (f": {off}" if off else "")
                 + _variant_note(apart))]
    rates = {"liu": [p.kills["liu"]["tank_loss_pct_s"] for p in runs if "liu" in p.kills],
             "sha": [p.kills["sha"]["tank_loss_pct_s"] for p in runs if "sha" in p.kills],
             "trial": [p.kills["lorewalker"]["tank_loss_pct_s"] for p in _forced(told, "trial")
                       if "lorewalker" in p.kills]}
    for key, got in rates.items():
        if not got:
            return [(None, f"{key}: no kill lines")]
    medians = {key: statistics.median(got) for key, got in rates.items()}
    hard = [key for key, m in medians.items() if m >= TOUGH_PCT_S]
    return [(len(hard) >= TOUGH_NEED, f"{len(hard)} of Liu, the Sha and the trial at 2%/s or more (needs "
                                      f"{TOUGH_NEED}): " + " ".join(f"{k}={m:.2f}" for k, m in medians.items()))]


def _hydro_floor(p: _Parsed) -> bool:
    return _m(p, "hydro_volleys") >= max(1, (_m(p, "phase1_ms") - 16000) // 20000)


def _bounds_clause(p: _Parsed):
    """G7's Bounds clause: every Bounds ended by its figments, none run out, at most one unlogged (A8). A run whose
    script lines disagree with the mech line has no Bounds reading, named with both counts (A15), unless either source
    shows an expiry, which fails it (A20)."""
    expired = _m(p, "bounds_expired") >= 1 or p.script_expiry >= 1
    if "bounds" in p.bad:
        return (False, "") if expired else (None, p.bad["bounds"])
    return _clause(lambda q: _m(q, "bounds_casts") >= 1,
                   lambda q: not expired and 0 <= _m(q, "bounds_casts") - _m(q, "bounds_by_figments") <= 1,
                   "Bounds below its floor")(p)


def _agreed(clause, count: str, most: int, *others: str):
    """The clause of a count that may be `most` at most. Its hit lines fail it as the count would, whatever the count
    and the clause's floor say, and a pass needs these counts to be no lower than their lines (gate rule H)."""
    def reading(p):
        if p.least.get(count, 0) > most:
            return False, ""
        ok, why = clause(p)
        split = _split(p, count, *others)
        return (None, split) if split and ok is not False else (ok, why)
    return reading


def _broken(unread: list[_Parsed], **most: int) -> tuple[int, str]:
    """How many runs that can't be read as a whole have hit lines which break one of these bounds all the same, and
    their names: such a run is one the bar can't be saved by."""
    out = [p for p in unread if any(p.least.get(count, 0) > n for count, n in most.items())]
    return len(out), "".join(f"; run {p.number}: unread, but its hit lines alone break it" for p in out)


def _counting(part, kills: list[_Parsed], *counts: str):
    """A part that passes needs these counts to be no lower than their hit lines in every kill, also in one that the bar
    does without: one that is shows that the counter doesn't count (gate rule H). A fail stays a fail."""
    ok, detail = part
    odd = "".join(f"; run {p.number}: {split}" for p in kills if (split := _split(p, *counts)))
    return (None, detail + odd) if ok is True and odd else part


def _shown(part, hits: list[dict], *rows: str):
    """A part that passes with nobody hit needs a hit line of each of these HIT_ROWS (A29), in a set's run or a
    stimulus's instance. A fail stays a fail."""
    ok, detail = part
    never = [row for row in rows if not any(h["spell"] in HIT_ROWS[row] for h in hits)]
    if ok is not True or not never:
        return part
    return None, detail + "".join(f"; no {row} hit line in either set or a stimulus" for row in never)


def _mechanics(stim: dict[str, Gate], hits: list[dict]):
    def parts(runs: list[_Parsed], unread: list[_Parsed]):
        u = len(unread)
        told, apart = _told_apart(runs)
        lo_e, hi_e = ESSENCE_PCT
        lo_y, hi_y = YULON_PCT

        def unread_of(variant):
            return sum(1 for p in unread + apart if p.forced == variant)
        note = _variant_note(apart)
        off = _forces(runs + unread)

        def per_variant(part):
            return _with(_counted(part, off), note)
        mari = _killed(runs, "mari")
        rearms = sum(1 for p in mari for event, _ in p.kill_pull("mari").events if event == "hydro_rearm")
        pairs = sum(_m(p, "hydro_pairs") for p in mari)
        again = sum(1 for p in mari for event, _ in p.kill_pull("mari").events if event == "burst_rearm")
        fire = {id(p): f"; run {p.number}: {split}" for p in _killed(runs, "liu")
                if (split := _split(p, "jade_fire_streak_s_max")) and _most(p, "jade_fire_streak_s_max") < STREAK_S}
        wet, wet_note = _broken(unread, hydro_members_max=HYDRO_MEMBERS, wash_hits_max=WASH_HITS)
        burnt, burnt_note = _broken(unread, jade_fire_streak_s_max=STREAK_S - 1)
        return [
            _every_kill(runs, "mari", lambda p: _m(p, "waters") >= 4 and _m(p, "burst") == 1,
                        f"four waters, then Bubble Burst (cast again after a loss: {again}), in every Mari kill", u),
            _every_kill(runs, "mari", lambda p: _m(p, "bubble_dmg") == 0, "no damage on Mari while bubbled", u),
            _with(_shown(_counting(_row(runs, u - wet, "mari", (
                ("Hydrolance", _agreed(_clause(
                    _hydro_floor, lambda p: _m(p, "hydro_members_max") <= HYDRO_MEMBERS, "Hydrolance below its floor",
                    valid=True), "hydro_members_max", HYDRO_MEMBERS, "hydro_pairs")),
                ("Wash Away", _agreed(_clause(
                    lambda p: _m(p, "wash_seen") >= 1 and _m(p, "wash_ticks") >= 1,
                    lambda p: _m(p, "wash_hits_max") <= WASH_HITS, "Wash Away below its floor"),
                    "wash_hits_max", WASH_HITS))),
                ROW_NEED, f"Hydrolance on at most {HYDRO_MEMBERS} members a volley (re-arms {rearms}, pairs {pairs})"
                f" and nobody hit by Wash Away more than {WASH_HITS} times"), mari, "hydro_members_max", "hydro_pairs",
                "wash_hits_max"), hits, "Hydrolance", "Wash Away"), wet_note),
            per_variant(_every_kill(
                _forced(told, "suns"), "lorewalker",
                lambda p: _m(p, "suns_dead") == SUNS and _m(p, "zao_corrupted") == 1,
                "five suns dead, then Zao corrupted, in every suns kill", unread_of("suns"))),
            per_variant(_floored_ratio(
                _forced(told, "trial"), unread_of("trial") + _short(runs + unread, "trial"), "lorewalker",
                lambda p: _m(p, "intensity_max_59051") >= 1 and _m(p, "intensity_max_59726") >= 1,
                lambda p: _m(p, "ultimate_casts") <= 1, TRIAL_NEED,
                "Ultimate Power at most once in the trial's kills")),
            _every_kill(runs, "liu",
                        lambda p: lo_e <= _m(p, "essence_pct") <= hi_e and lo_y <= _m(p, "yulon_pct") <= hi_y,
                        f"Jade Essence at {lo_e:g}-{hi_e:g}% and Yu'lon at {lo_y:g}-{hi_y:g}% in every Liu kill", u),
            _with(_shown(_counting(_floored_ratio(
                [p for p in runs if id(p) not in fire], u + len(fire) - burnt, "liu",
                lambda p: _m(p, "jade_fire_puddles") >= 1, lambda p: _most(p, "jade_fire_streak_s_max") < STREAK_S,
                ROW_NEED, f"nobody in Jade Fire {STREAK_S} s in a row"), _killed(runs, "liu"),
                "jade_fire_streak_s_max"), hits, "Jade Fire"), "".join(fire.values()) + burnt_note),
            _row(runs, u, "sha", (
                ("Bounds", _bounds_clause),
                ("Release Doubt", _clause(lambda p: _m(p, "gathering_doubt_seen") >= 1,
                                          lambda p: _m(p, "release_heals") <= 1, "Release Doubt below its floor")),
                ("Touch", lambda p: (_m(p, "touch_dispels") >= 1, ""))),
                 ROW_NEED, "every Bounds ended by its figments, none run out, Release Doubt at most once, and Touch of "
                 "Nothingness dispelled"),
            _reached(runs, "mari", "lorewalker", "liu"),
            _part(stim["G7-S7"]),
            _part(stim["G7-S5"]),
        ]
    return parts


def _xp(runs: list[_Parsed]) -> Gate:
    """G10 per variant: every member alive at every paying kill of every clear, its five-member share inside 30-36%
    of level 86's XP. A run that is not a clear gives no reading (A7), and is named when it told another variant (M5).
    A clear needs a line for each of members 1-5 (A13): a present member out of band fails it whatever is missing; a
    clear missing a line, holding another member's line (named), without a judged member, or with lines or a share of
    five it cannot read, is no data unless a judged member already fails. With set A's forces off five and five, a
    fail still fails and anything else is no data, naming each run without its force (A22 N3)."""
    if len(runs) != SET_86:
        return Gate("G10", "no data", f"{len(runs)} runs; the bar needs {SET_86}")
    lo, hi = XP_RANGE
    parts = []
    off = _forces(runs)
    if off:
        off += _variant_note([p for p in runs if p.forced is None and "variant" in p.bad])
    for variant in ("suns", "trial"):
        judged, skipped, problems, notes, elites = [], 0, [], [], set()
        for p in _forced(runs, variant):
            clear = p.cleared()
            if clear is None:
                problems.append(f"run {p.number}: {p.clear_problem()}")
                continue
            if not clear:
                if "variant" in p.bad:
                    notes.append(f"run {p.number}: not a clear, {p.bad['variant']}")
                continue
            why = next((p.bad[k] for k in ("variant", "xp") if k in p.bad), None)
            if why:
                problems.append(f"run {p.number}: {why}")
                continue
            mine = [r for r in p.xp if r["dead_kills"] == 0]
            judged += [r for r in mine if r["gained5"] is not None]
            skipped += len(p.xp) - len(mine)
            problems += [f"run {p.number}: no share of five for member {r['member']}" for r in p.xp
                         if r["gained5"] is None]
            elites |= {r["lib_elites_killed"] for r in mine}
            members = {r["member"] for r in p.xp}
            if not XP_MEMBERS <= members:
                problems.append(f"run {p.number}: xp lines for {len(members & XP_MEMBERS)} of {len(XP_MEMBERS)} "
                                "members")
            problems += [f"run {p.number}: an xp line for member {m}, not one of members {min(XP_MEMBERS)}-"
                         f"{max(XP_MEMBERS)}" for m in sorted(members - XP_MEMBERS)]
            if members == XP_MEMBERS and not mine:
                problems.append(f"run {p.number}: no judged member")
        inside = sum(1 for r in judged if lo <= r["gained5"] <= hi)
        detail = (f"{variant}: {inside}/{len(judged)} judged members inside 30-36%, {skipped} skipped"
                  + (f", library elites {min(elites)}" + (f"-{max(elites)}" if len(elites) > 1 else "")
                     if elites else "")
                  + "".join(f"; {why}" for why in problems))
        tail = "".join(f"; {n}" for n in notes)
        if inside < len(judged):
            part = (False, detail + tail)
        elif problems or not judged:
            part = (None, (detail if judged or problems else f"{variant}: no judged member") + tail)
        else:
            part = (True, detail + tail)
        parts.append(_counted(part, off))
    return g.gate("G10", parts, fail_first=True)


def _suns(runs: list[_Parsed], unread: list[_Parsed]):
    """G12 over every suns kill: each sun dead within 60 s of turning selectable, five Haunting Shas released (one a
    sun, A17), each dead within 30 s with a melee damage dealer's hit. The floor, five suns made selectable, gates only
    a pass (A14). Two misses, a broken reading below the floor included, build L2. With set A's forces off five and
    five, a fail still fails and anything else is no data (A22 N3)."""
    told, apart = _told_apart(runs)
    off = _forces(runs + unread)
    suns = _forced(told, "suns")
    blank = sum(1 for p in unread + apart if p.forced == "suns")

    def floor(p):
        return _m(p, "suns_selectable") >= SUNS

    def ok(p):
        return (_m(p, "sun_ms_max") <= SUN_MS and _m(p, "sha_ms_max") <= HAUNTING_MS
                and _m(p, "shas_released") == SUNS and _m(p, "shas_melee_hit") == _m(p, "shas_released"))
    misses = sum(1 for p in _killed(suns, "lorewalker") if _reading(p, floor, ok) is False)
    verdict, detail = _every_kill(suns, "lorewalker", ok, "every sun dead within 60 s and five Haunting Shas, each "
                                  "dead within 30 s with a melee hit, in suns kills", blank, floor)
    if misses >= L2_AT:
        detail += f"; {misses} misses: L1 out, build L2"
    return [_with(_counted((verdict, detail), off), _variant_note(apart)), _reached(runs, "lorewalker")]


def _every_read(runs: list[_Parsed], unread: int, never, torn, ok, label: str, closers=()):
    """Rule E for a reading that begins somewhere in the run. `never` is (missing(run), why) for a run that ended before
    it, left out by name; each of `torn` the same for one that got there without the reading, which is unread. A read
    run that fails the bar fails it at any count. One whose party regrouped before the `closers` were dead is left out
    by name too."""
    everyone = len(runs)
    runs, left = g.before_regroup(runs, *closers)
    absent, reason = never
    gone = [p for p in runs if absent(p)]
    blank = [(p, why) for p in runs for missing, why in torn if missing(p) and not absent(p)]
    out = {id(p) for p in gone} | {id(p) for p, _ in blank}
    verdict, detail = g.every([p for p in runs if id(p) not in out], ok, label, unread + len(blank))
    there = SET_86 - unread - len(gone) - (everyone - len(runs))
    detail += "".join(f"; run {p.number}: {why}, no reading" for p, why in blank)
    detail += f"; {there} of {SET_86} runs got there (needs {REACHED_NEED})" + (
        ", not " + ", ".join(f"run {p.number} ({reason})" for p in gone) if gone else "")
    detail += "".join(f"; {text}" for _, text in left)
    return (False if verdict is False else None if there < REACHED_NEED else verdict), detail


def _doors(stim: dict[str, Gate]):
    def parts(runs: list[_Parsed], unread: list[_Parsed]):
        u = len(unread)

        def unsampled(p, door):
            return _m(p, f"door_{door}_samples") == 0 and _m(p, f"door_{door}_wrong") == 0

        def both(p):
            return _m(p, "done_mask") & MARI_AND_LOREWALKER == MARI_AND_LOREWALKER

        def lost(p):
            return _lost(p, "mari") or _lost(p, "lorewalker")

        def twin(p):
            return (_m(p, "twin_opened") == 1 and _m(p, "twin_after_ms") <= DOOR_MS and _m(p, "exits_opened") == 1
                    and _m(p, "exits_after_ms") <= DOOR_MS and _m(p, "doors_early") == 0)
        return [
            _every_read(runs, u, (lambda p: unsampled(p, "mari") and not _fought(p, "mari", "liu", "sha")
                                  and not _counted_any(p, MARI_PULLS + BEHIND_DOORS), "no Mari pull"),
                        ((lambda p: unsampled(p, "mari") and "mari" in p.engaged,
                          "door 213545 never loaded in Mari's fight"),
                         (lambda p: unsampled(p, "mari") and "mari" not in p.engaged,
                          "no Mari pull, though she, the courtyard or a later boss may have been reached")),
                        lambda p: _m(p, "door_mari_wrong") == 0, "door 213545 shut exactly while Mari fights",
                        ("mari",)),
            # An early opening is a known fail even without both DONEs (A19 M10, A20).
            _every_read(runs, u, (lambda p: not both(p) and not _m(p, "doors_early") and not _fought(p, "liu", "sha")
                                  and not _counted_any(p, BEHIND_DOORS) and not lost(p),
                                  "Mari and Lorewalker not both done"),
                        ((lambda p: not both(p) and not _m(p, "doors_early") and not lost(p),
                          "Mari and Lorewalker not both done, though the courtyard or a later boss may have been "
                          "reached"),
                         (lambda p: not both(p) and not _m(p, "doors_early") and lost(p),
                          "Mari and Lorewalker not both done, though the encounter lines of one may be lost")),
                        twin,
                        "door 213544 and both exits open within 2 s of the second DONE, none before it",
                        ("mari", "lorewalker")),
            _every_read(runs, u, (lambda p: unsampled(p, "sha") and not _fought(p, "sha")
                                  and not _counted_any(p, SHA_PULLS), "no Sha pull"),
                        ((lambda p: unsampled(p, "sha"), "door 213548 never loaded in the Sha's fight"),
                         (lambda p: not unsampled(p, "sha") and "sha" not in p.engaged,
                          "door 213548 read without a Sha pull")),
                        lambda p: _m(p, "door_sha_wrong") == 0, "door 213548 shut while the Sha fights", ("sha",)),
            _part(stim["C1-S2"]), _part(stim["C1-S4"])]
    return parts


def _liu_summon(stim: dict[str, Gate]):
    def parts(runs: list[_Parsed], unread: list[_Parsed]):
        def before(p):
            return _m(p, "kill17_ms") == 0
        return [_every_read(runs, len(unread),
                            (lambda p: before(p) and not _m(p, "liu_summoned") and not _fought(p, "liu", "sha"),
                             "closed before its 17th courtyard kill"),
                            ((before, "no 17th courtyard kill, though Liu may have come"),
                             (lambda p: not before(p) and _m(p, "liu_summoned") == 0
                              and _m(p, "liu_after_ms") < LIU_SUMMON_MS, "closed within 10 s of its 17th kill")),
                            lambda p: _m(p, "liu_summoned") == 1 and _m(p, "liu_after_ms") <= LIU_SUMMON_MS,
                            "Liu summoned within 10 s of the 17th courtyard kill", ("liu",)),
                _part(stim["C2-S2"])]
    return parts


def _credit(runs: list[_Parsed], unread: list[_Parsed]):
    u = len(unread)
    told, apart = _told_apart(runs)
    off = _forces(runs + unread)

    def lore(p):
        holder = (_m(p, "lore_holder") == ZAO if p.forced == "suns"
                  else _m(p, "lore_holder") in TRIAL_FOES and _m(p, "first_loot_empty") == 1)
        return _m(p, "lore_credit") == 1 and _m(p, "lore_loot") == 1 and holder
    return [_every_kill(runs, "mari", lambda p: _m(p, "mari_loot") == 1 and _m(p, "mari_credit") == 1,
                        "Mari's loot and credit in every kill", u),
            _with(_counted(_every_kill(told, "lorewalker", lore, "Lorewalker's credit, its holder's loot and the "
                                       "trial's empty first list in every kill", u + len(apart)), off),
                  _variant_note(apart)),
            _every_kill(runs, "liu", lambda p: _m(p, "liu_loot") == 1 and _m(p, "liu_credit") == 1,
                        "Liu's loot and credit in every kill", u),
            _reached(runs, "mari", "lorewalker", "liu")]


def _figment_count(stim: dict[str, Gate]):
    def parts(runs: list[_Parsed], unread: list[_Parsed]):
        # No line tells a stunned member's figment apart: only mod-leeroy's TjsScripts_FigmentSummonIsTriggered does.
        return [_with(_every_kill(runs, "sha", lambda p: _m(p, "figments_wrong") == 0
                                  and _m(p, "figments_made") == _m(p, "figments_expected"),
                                  "one figment per living member at each Bounds, in every Sha kill", len(unread),
                                  lambda p: _m(p, "bounds_casts") >= 1),
                      "; a stunned member's figment: nothing to check in a run"), _reached(runs, "sha"),
                _part(stim["C4-S5"])]
    return parts


def _liu_guard(p: _Parsed):
    """C5's Liu reading (A10) and why it has none: True or False; None for a Liu kill whose lethal hit the observer
    never saw and that has no known fail (A21 Q17, A22 N2: only the lethal hit's time is unread, so a guard's kill or a
    late DONE still fails), one without her beaten line in its pull (A29: that line alone shows a pull stuck after she
    was beaten, so a kill without it says that it can't be trusted) or a run closed too soon; "out" for a run with no
    lethal hit or with his kill left out."""
    lethal, breath = _m(p, "lethal_to_breath_ms"), _m(p, "breath_to_done_ms")
    if "liu" in p.done:
        events = p.kill_pull("liu").events
        blind = _m(p, "lethal_seen") == 0
        if {r for e, r in events if e == "breath_retry"} & set(GUARD_KILLS) or breath > BREATH_DONE_MS or (
                not blind and lethal > BREATH_MS):
            return False, ""
        if blind:
            return None, f"run {p.number}: no lethal hit seen, no reading"
        if not any(e == "beaten" for e, _ in events):
            return None, f"run {p.number}: no beaten line in Liu's kill pull, no reading"
        return True, ""
    if "liu" in g.late(p):
        return "out", ""
    last = p.pulls.get("liu", [])[-1:]
    if last and any(e == "beaten" for e, _ in last[0].events):
        if lethal is None or breath is None:  # the script's pull, none on the observer's line
            return None, f"run {p.number}: the observer saw no Liu pull, no reading"
        if lethal + breath >= LIU_STUCK_MS:
            return False, ""
        return None, f"run {p.number}: closed before Liu's 30 s, no reading"
    return "out", ""


def _mari_open(p: _Parsed):
    """C5's Mari reading for a run without her DONE whose last pull saw the fourth water die (A12, A20, A22 N1): False
    when Bubble Burst came late or she stayed bubbled past her window, each read long to the pull's close; "gone" and
    why when bubble_gone_seen shows 106062 went inside it (not stuck, adding nothing to the kill-pull clauses); else
    None and why; "out" for any other run."""
    if "mari" in p.done or "mari" in g.late(p) or not p.pulls.get("mari"):
        return "out", ""
    if any(_m(p, name) is None for name in LAST_PULL["mari"]):  # the script's pull, none on the observer's line
        return None, f"run {p.number}: the observer saw no Mari pull, no reading"
    if _m(p, "waters") < 4:
        return "out", ""
    late = _m(p, "water4_to_burst_ms")
    if late > BURST_MS:
        return False, ""
    if _m(p, "burst") == 0:
        return None, f"run {p.number}: Mari's last pull closed {late / 1000:.3f} s after the fourth water, no reading"
    gone = _m(p, "burst_end_to_bubble_gone_ms")
    if gone > BUBBLE_GONE_MS:
        return False, ""
    if _m(p, "bubble_gone_seen") == 1:
        return "gone", (f"run {p.number}: no Mari kill, her bubble gone {gone / 1000:.3f} s after Bubble Burst's end, "
                        "not stuck")
    return None, f"run {p.number}: Mari's last pull closed {gone / 1000:.3f} s after Bubble Burst's end, no reading"


def _stuck(runs: list[_Parsed], unread: list[_Parsed]):
    u = len(unread)
    killed = _killed(runs, "mari")
    mari = [p for p in killed if _m(p, "waters") >= 4]
    short = [f"run {p.number}: Mari killed with {_m(p, 'waters')} waters, no reading" for p in killed
             if _m(p, "waters") < 4]
    def known(p, boss, got, why):  # a run outside the bar that lost the boss's lines is unread
        lines = g.TORN if p.torn else f"{boss}'s encounter lines are lost"
        return (None, f"run {p.number}: {lines}, no reading") if (
            got in ("out", "gone") and _lost(p, boss)) else (got, why)
    opened = [(p, *known(p, "mari", *_mari_open(p))) for p in runs]
    stuck = [p for p, got, _ in opened if got is False]
    blank = [why for _, got, why in opened if got is None]
    gone = [why for _, got, why in opened if got == "gone"]
    mari_part = g.every(mari + stuck, lambda p: "mari" in p.done and _m(p, "burst") == 1
                        and _m(p, "water4_to_burst_ms") <= BURST_MS
                        and _m(p, "burst_end_to_bubble_gone_ms") <= BUBBLE_GONE_MS,
                        "Bubble Burst within 7 s of the fourth water, the bubble gone 2 s after it, in every Mari pull "
                        "that reached the fourth water", u + len(short) + len(blank))
    guards = {id(p): known(p, "liu", *_liu_guard(p)) for p in runs}
    liu = [p for p in runs if guards[id(p)][0] is True or guards[id(p)][0] is False]
    closed = [guards[id(p)][1] for p in runs if guards[id(p)][0] is None]
    rest, left = g.before_regroup(runs, "mari")
    return [
        _with(mari_part, "".join(f"; {why}" for why in short + blank + gone)),
        g.every(rest, lambda p: _m(p, "bubble_stuck_pulls") == 0, "no Mari pull stuck in her bubble", u),
        _with(g.every(liu, lambda p: guards[id(p)][0] is True,
                      "Liu done within 10 s of the breath, the breath within 15 s of Yu'lon's lethal hit, no guard's "
                      "kill", u + len(closed)), "".join(f"; {why}" for why in closed)),
        _reached(runs, "mari", "liu"), *left,
    ]


def _waters(hits: list[dict], other: list[_Parsed]):
    """A run with a hit on a floor the observer could not find, and none on dry floor, is unread and named (r1 M3), and
    so is one whose hit lines say more than its counts; a dry one among them fails it (gate rule H). One
    that ended before Mari never met her waters and is left out (rule E). A pass needs two proofs (A29): a hit of the
    waters shows that they are recorded, and one of any spell in Mari's room on dry floor that the floor reading knows
    it. The dry hits of `other`, set B, are named and judge nothing."""
    dry = _dry(hits)

    def parts(runs: list[_Parsed], unread: list[_Parsed]):
        everyone = len(runs)
        runs, left = g.before_regroup(runs, "mari")
        gone = [p for p in runs if not _fought(p, "mari", "liu", "sha")
                and not _counted_any(p, MARI_PULLS + BEHIND_DOORS)]
        blind = [p for p in runs if _most(p, "waters_hits_dry") == 0 and _m(p, "waters_hits_unknown") > 0]
        counts = ("waters_hits", *(f"waters_hits_{band}" for band in WATERS_BANDS))
        split = {id(p): f"; run {p.number}: {why}" for p in runs
                 if _most(p, "waters_hits_dry") == 0 and (why := _split(p, *counts))}
        out = {id(p) for p in gone + blind} | set(split)
        verdict, detail = _shown(_floored_every(
            [p for p in runs if id(p) not in out], len(unread) + len(out - {id(p) for p in gone}),
            lambda p: _m(p, "waters_ticks") >= 1, lambda p: _most(p, "waters_hits_dry") == 0,
            "no Corrupted Waters hit on dry floor"), hits, "Corrupted Waters")
        if not dry and verdict is not False:
            verdict, detail = None, f"{detail}; no hit line on dry floor in Mari's room in either set or a stimulus"
        lost, note = _broken(unread, waters_hits_dry=0)
        verdict, detail = False if lost else verdict, detail + note
        for p in other:
            if n := p.least["waters_hits_dry"] if "mech" in p.bad else _most(p, "waters_hits_dry"):
                detail += (f"; not judged here: {n} Corrupted Waters hit{'s' * (n > 1)} on dry floor in set B's run "
                           f"{p.number}")
        there = SET_86 - len(unread) - len(gone) - (everyone - len(runs))
        return [(verdict, detail + "".join(f"; run {p.number}: {_m(p, 'waters_hits_unknown')} Corrupted Waters hits "
                                           f"with no floor reading" for p in blind) + "".join(split.values())),
                (True if there >= REACHED_NEED else None, f"{there} of {SET_86} runs got there (needs {REACHED_NEED})"
                 + (", not " + ", ".join(f"run {p.number} (no Mari pull)" for p in gone) if gone else "")), *left]
    return parts


def _amounts(runs: list[_Parsed]) -> Gate:
    why = g.problem(runs, SET_86, ("hit", "encounter", "mech"))
    if why:
        return Gate("C7", "no data", why)
    out = []
    for name, ids in HIT_GROUPS:
        got = [h["pct"] for p in runs for h in p.hits if h["spell"] in ids]
        out.append(f"{name} median {statistics.median(got):.2f}% (n {len(got)})" if got else f"{name} none")
    reach = sorted({_m(p, "mari_reach") for p in _killed(runs, "mari")})
    out.append("Mari's reach " + (", ".join(f"{r:.2f}" for r in reach) or "no kill"))
    out.append(f"wading Corrupted Waters hits {sum(_m(p, 'waters_hits_wading') for p in runs)}")
    return Gate("C7", "report", "; ".join(out))


def _touch(stim: dict[str, Gate]):
    def parts(runs: list[_Parsed], unread: list[_Parsed]):
        # A Touch counts its holder at once, so the most at a time is 1 in any part of a run with one in all of it.
        runs, left = g.before_regroup(runs, "sha")
        pulls = [p for p in runs if "sha" in p.engaged]
        lost = [p for p in runs if "sha" not in p.engaged and _fought(p, "sha")]
        shown = [p for p in lost if _m(p, "touch_holders_max") > 1]
        pulses = sum(_m(p, "nothingness_pulses") for p in pulls)
        hits = sum(_m(p, "nothingness_hits") for p in pulls)
        # Below the floor the bound is at most one holder; at it, exactly one (A14).
        verdict, detail = _floored_every(pulls + shown, len(unread) + len(lost),
                                         lambda p: _m(p, "touch_applications") >= 1,
                                         lambda p: _m(p, "touch_holders_max") <= 1
                                         and (_m(p, "touch_applications") == 0 or _m(p, "touch_holders_max") == 1),
                                         "one Touch of Nothingness holder at a time, in every run's Sha pulls")
        detail += "".join(f"; run {p.number}: " + (g.TORN if p.torn else "the Sha's encounter lines are lost")
                          for p in lost)
        detail += f"; Nothingness {hits / pulses:.2f} hits a pulse" if pulses else "; no Nothingness pulse"
        return [(verdict, detail), (True if len(pulls) >= REACHED_NEED else None,
                                    f"the Sha pulled in {len(pulls)} of {SET_86} (needs {REACHED_NEED})"),
                _part(stim["C8-S5"]), *left]
    return parts


def judge(set_86: list[Run], set_85: list[Run], stimuli: dict[str, list[str]], boot: Boot | tuple[Boot, ...] | None,
          ids: LoadIds, counts: dict[str, int] | None = None, named=()) -> list[Gate]:
    """Every gate, in ORDER. Set A (level 86, five runs forcing the suns and five the trial) judges everything but G3;
    set B (level 85) judges G3 only. The stimulus gates are G8, G9 and G11, and clauses of G7, C1, C2, C4 and C8.
    `counts` are the installed rows' sizes the dry runs printed (G1). `named`: whole lines of the stimuli's instances,
    whose hits only show that hits are recorded (A29)."""
    a = [_Parsed.of(r, i, True) for i, r in enumerate(set_86, 1)]
    b = [_Parsed.of(r, i) for i, r in enumerate(set_85, 1)]
    stim = {gate.name: gate for gate in stimulus_gates(stimuli)}
    hits = [h for p in a + b if "hit" not in p.bad for h in p.hits] + _whole_hits(named)

    def gates_of(a, b):
        return {
            "G1": g.load(boot, ids, counts, MAP, LABEL),
            "G2": g.clears("G2", a, SET_86, CLEARS_86, True), "G3": g.clears("G3", b, SET_85, CLEARS_85, True),
            "G4": _set_gate("G4", a, ("encounter", "fight"), _fight_length, True),
            "G5": g.ends(_set_gate("G5", a, ("record", "encounter", "mech"), _deaths, True), a, "tjs", BOSSES,
                         OWN_EVENTS),
            "G6": _set_gate("G6", a, ("encounter", "fight"), _not_trivial),
            "G7": _set_gate("G7", a, ("encounter", "fight", "mech"), _mechanics(stim, hits), True),
            "G8": stim["G8"], "G9": stim["G9"], "G10": _xp(a), "G11": stim["G11"],
            "G12": _set_gate("G12", a, ("encounter", "fight", "mech"), _suns, True),
            "C1": _set_gate("C1", a, ("encounter", "mech"), _doors(stim), True),
            "C2": _set_gate("C2", a, ("mech",), _liu_summon(stim), True),
            "C3": _set_gate("C3", a, ("encounter", "fight", "mech"), _credit, True),
            "C4": _set_gate("C4", a, ("encounter", "mech"), _figment_count(stim), True),
            "C5": _set_gate("C5", a, ("encounter", "mech"), _stuck, True),
            "C6": _set_gate("C6", a, ("mech",), _waters(hits, b), True),
            "C7": _amounts(a),
            "C8": _set_gate("C8", a, ("encounter", "mech"), _touch(stim), True),
        }
    gates = g.after_regroups(gates_of, (a, b), ENTRIES)
    return g.both_say([gates[n] for n in ORDER], a, LEAVES, _unproven)
