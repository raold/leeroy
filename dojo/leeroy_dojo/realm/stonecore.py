"""The Stonecore gate's judge: the registered bars (stonecore-plan.md "Dojo gate: REGISTERED", with the PM's fills of
2026-12-23), read as task9-prereg.md pins them: R1-R12, the line contract, the reading table, the PM's rulings of
2026-12-23 (P1-P9) and his #733 rulings. Set A is ten dungeon-clear runs at 84 (G2, G4-G7, C1-C6, C8-C10 and the watch
lines), set B five at 82 (G3, C8), S5's clear at 83 (G10), and S1-S4 and S6-S9 the stimuli (G8, G9, G11, C2b, C5b, C7
and C9's S9 and S8). Shared parts and field types: gates.py.

Inputs per set run: its dc_testruns.jsonl record, the Server.log lines written while it ran (mod-leeroy's
`sc_encounter` and the dojo observer's lines), and its DungeonClear.log span (gates.Run.dc_lines, R11's hook pairs).
A boss is corborus, slabhide, ozruk or azil, the instance's encounter numbers 0-3.

    sc_encounter boss=<boss> event=engage|wipe|done ms=<count> alive=<count> deaths=<count>
        engage opens a pull, wipe or done closes it, at most one done per boss (G4's lengths: an event, exact)
    dojo_sc_open instance=<count>
        one per run, at its first player in: it and the mech line bound the run's span
    dojo_sc_fight boss=<boss> pull=<count1> result=kill|wipe ms=<count> tank_loss_pct_s=<rate>
        one per boss pull; a kill line for each boss with a done line and none for any other (G6)
    dojo_sc_intro intro=corborus|slabhide step=sent|moved|attackable ms=<count> progress=<count>
        sent when the instance sees the trigger (it may repeat while dc re-sends it), moved when DATA_EVENT_PROGRESS
        changes (once), attackable when the boss first loses its flags (once); C1, C2 (R10)
    dojo_sc_gone entry=<count> guid=<count> ms=<int>
        a member of GONE_EXPECTED removed from the world, ms from Corborus's intro moved (below 0: before it); the first
        line per guid counts. C1 reads these (PM, #733: a despawn is an event, R10)
    dojo_sc_door entry=<count> guid=<count> pull=<count> state=open|closed ms=<count|na>
        a state change of a wall of WALLS_EXPECTED: pull is Slabhide's pull it came in (0 before her first engage,
        from the boss-state hook), ms since that pull's engage, na exactly at pull 0. C3 reads the kill pull's lines
        against her done line's ms (PM, #733: a door's change is an event, R10)
    dojo_sc_hit spell=<count> victim=<count1> role=tank|healer|dps src=<count> ms=<count> pct=<rate> dist=<rate>
        a hit of HIT_SPELLS as a share of the victim's maximum health, dist from the well (C6's report)
    dojo_sc_loot boss=<boss> items=<ids> credit=<count>
        one per boss kill, its corpse's loot (C8)
    dojo_sc_gold entry=<count> summon=0|1 copper=<count> items=<ids>
        one per elite trash kill, its gold and its corpse's loot ids (C8, #733 ruling 3); a summon's is marked, out of
        C8's gold population (elites placed in creature rows, the PM's ruling of 2026-12-23) but read for dropped ids
    dojo_sc_xp member=<count1> level=83 gained=<count> gained5=<count> dead_kills=<count> paying_kills=<count>
        S5's clear only (G10). A gained5 that cannot be read is na: no data, which never hides another member's fail
    dojo_sc_reentry boss=<boss> victim=<count1> role=<role> hazard=<hazard> out_ms=<count> move=<action>
        M4: a member back inside a keep-out within 2 s of leaving it, read from 200 ms samples (P2); move is the
        playerbots action that last moved it, or unknown (the watch report)
    dojo_sc_m1 entry=<count> ms=<count>
        M1: party damage to the knocked-back last group within 10 s of Corborus's intro (the watch report)
    dojo_sc_mech instance=<count> <every MECH field>
        exactly once per run, at its close. A kill field (KILL_FIELDS) is the kill pull's, na in a run without the
        kill (R9, each with a written bit in the observer); the run fields are the run's.

Stimuli, `dojo_sc_stim name=<stimulus> ...` (STIM) and R11's `dojo_sc_step name=<stimulus> step=<word>
result=ok|timeout forced=0|1`: a timed-out step leaves its stimulus's gate no data unless another part of it fails, and
a forced pull (nobody answered it by proximity) is named in its gate's detail and moves no verdict.

Fail closed: a set of the wrong size, a missing or malformed line or an empty population makes a gate "no data", never a
pass, and a known fail beats no data (R1). A mech line whose fields disagree with its run's event lines (intro, gone
and door) leaves the run unread, unless reading the line as written fails a bar: the disagreement only ever makes a
verdict stricter (PM, #733). Verdicts carry ids and counts only, never a log line's text or a bot's name.

Gate rule H (PM, 2026-12-24): a bar that passes on a 0 (G7's hits and well streak, C4's deaths, C9's evades) needs that
very count above 0 once in the build, in a mech line of any run or stimulus; for G7 a hit line of the very spell is as
good, which the observer writes where it raises the count. S9 shows C9's (#824; PM, 2026-12-31): Azil evades there, so
C9 is no data without it, whatever another run counted. A hit line that its kill's count lacks leaves the run unread
for that row, and so do deaths at the followers in dungeon-clear's record that fol_deaths lacks for C4. G5's pass needs
each run's own lines to agree (gates.ends). C5 needs azil_followers_max, the most of Azil's followers alive at one
sample of the kill pull: a build without it has no data there, for nothing says that the reading 5 s after her done
would have seen one."""

from __future__ import annotations

import contextlib
import copy
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field, replace

from . import gates as g
from .gates import Boot, Gate, LoadIds, Malformed, Run

MAP = 725
LABEL = "the Stonecore"
BOSSES = ("corborus", "slabhide", "ozruk", "azil")  # the instance's encounter numbers 0-3 (Stonecore.h, DATA_*)
ENCOUNTER_TAG = "sc_encounter"  # mod-leeroy's line (LeeroyStonecorePolicy.cpp EncounterLine, #713; PM, #733)

# The bars that leave a run out of a boss's fight, and whose (g.both_say). C2 has a proof of its own.
LEAVES = {**dict.fromkeys(("G4", "G5", "G6", "G7", "C8"), BOSSES), "C3": ("slabhide",),
          "C5": ("corborus", "slabhide", "azil"), "C9": ("azil",), "C10": ("azil",)}
ORDER = tuple(f"G{i}" for i in range(1, 12)) + ("C1", "C2", "C2b", "C3", "C4", "C5", "C5b", "C6", "C7", "C8", "C9",
                                                "C10", "W")
STIM_GATES = ("G8", "G9", "G11", "C2b", "C5b", "C7", "C9-S9", "C9-S8")

SET_84, CLEARS_84 = 10, 9
SET_82, CLEARS_82 = 5, 3
CLEAR_LIMIT_S = 3000
ALL_DONE = 0b1111
WINDOWS_MS = {"corborus": (90000, 220000), "slabhide": (120000, 300000), "ozruk": (120000, 280000),
              "azil": (95000, 250000)}
MIN_KILL_MS = 30000
WIPES_MAX = 2
TOUGH_NEED, TOUGH_PCT_S = 2, 2.0
ROW_NEED = 8  # G7's "in >= 8/10"
FOLLOWER_NEED = 9  # C4's "no wipe in >= 9/10"
FOLLOWER_DEATHS = 1  # C4's median
STREAK_S = 3  # G7 Azil: Gravity Well "3 s in a row" (R6)
LATE_NEED = 9  # the gate audit's rule E (PM, 2026-12-24): a bar over every kill needs the kill in 9 of set A's 10
WALLS_CLOSED_MS, WALLS_OPEN_MS = 6000, 2000  # C3
XP_LEVEL = 83
XP_NEEDED = 1738600  # level 83's XP
XP_RANGE = (521580, 625896)  # 30-36% of it
XP_MEMBERS = frozenset(range(1, 6))
LEVEL_A = 84  # set A's level, on every XP line of its runs

QUICK_KILL_MS = 5000  # G9
BACK_MS = 40000  # G8 S1/S2 and C5b: summoned again, or back, within 40 s
SPOT_YD = 5.0  # G8, G11 and C5b: at the respawn spot (P6)
S2_WALLS_MS = 2000  # G8 S2: the rock walls open within 2 s of the wipe
FOLLOWERS_GONE_MS = 10000  # C5b
INTO_P2_MS = 20000  # S8: the wipe at least 20 s into her phase 2 (P9)
TELEPORT_MEMBERS, TELEPORT_MS = 4, 30000  # C7 (S6)
REENTRY_MS, SAMPLE_MS = 2000, 200  # M4: back inside within 2 s, read from 200 ms samples (P2)
WELL_BAND_YD = 5  # C6's report: Gravity Well hits by 5-yd band of distance

# C8 (P7): Task 3's batch on main (modules/mod-leeroy/tools/level90_items/stonecore.json, #712), pinned by the tests and
# reconciled with finding 14's 25 in task9-prereg.md section 8 (PM, #733).
LOOT = {"corborus": (55792, 55793, 55794, 55796), "slabhide": (55797, 55798, 55799, 55801),
        "ozruk": (55802, 55803, 55804, 55811), "azil": (55812, 55813, 55815, 55817, 55818, 55819, 55820)}
DROPS = {"corborus": 1, "slabhide": 1, "ozruk": 1, "azil": 2}
DROPPED = (52325, 52506, 55822, 58256, 58268, 68197, 68198, 63043)
GOLD_RANGE = (1673, 11712)  # C8: ToT's trash gold, which is BRC's (the PM's correction of 2026-12-23, before data)

# G1's sizes of the rows staged on 2027-01-02 (43357 without its aura: no rocks fall in the tunnel), and the sha256 of
# each --sql-out file they were counted from, by its name. On other files the sets neither start nor judge, so rows
# staged anew change both in one commit.
LOAD_COUNTS = {"entries": 31, "guids": 292, "spells": 107}
LOAD_FILES = {"stonecore.sql": "5d653a32543b3591731b7463fe7f56797372d61500e5976ab01c504134d4f3c3",
              "stonecore-creatures.sql": "f812f9cdbe13e2ee9c0a4696f4c21bec9f55299cbfaa54acf4ac9a0b8c41dff6"}

# G9: StonecorePolicy::PlayerAuras(boss), and every creature the Stonecore's scripts name, Millhouse and the Gravity
# Well among them (a caster of one of these is a Stonecore creature).
PLAYER_AURAS = {"corborus": (82415, 80028), "slabhide": (), "ozruk": (78859,), "azil": (79345, 79351, 79354, 79332)}
STONECORE_ENTRIES = frozenset((43438, 43214, 42188, 42333, 22515, 43391, 43743, 43242, 43357, 43159, 42189, 42428,
                               42355, 42499))
HOOKS = {76: "corborus", 77: "slabhide"}  # dc 0017's intro hooks (R11)
# C1: Millhouse's spawn and every member of formations 5403002 and 5403075, guid -> entry, from the staged creature and
# creature_formations rows; each gone within 10 s of Corborus's intro moved (PM, #733).
GONE_EXPECTED = {5403001: 43391, 5403002: 43537, 5403003: 42696, 5403005: 42696, 5403006: 43430, 5403075: 43430,
                 5403076: 43430, 5403077: 42696, 5403078: 42696, 5403079: 43537, 5403080: 43537, 5403081: 42696,
                 5403082: 43537, 5403083: 42696}
GONE_MS = 10000
# Slabhide's two rock walls, by guid, from the staged gameobject rows (C3's door lines)
WALLS_EXPECTED = {5403003: 204381, 5403004: 204381}
HOOK_LINE = re.compile(r"\bStonecore \S+ hook (\d+) (fired|done):")
HOOK_WORD = re.compile(r"\bStonecore \S+ hook\b")  # one that isn't a whole HOOK_LINE is damaged

ROLES = ("tank", "healer", "dps")
HAZARDS = ("charge", "fissure", "shade", "well", "shard", "slam")
MOVE = re.compile(r"[a-z][a-z0-9_]*")
STEP = re.compile(r"[a-z0-9][a-z0-9_-]*")
WELL_DAMAGE = 79249
# G7's damage spells, Gravity Well's and Force Grip's damage (79358). A Seismic Shard's is 79021: its missile 79014 does
# none (the gate audit's stonecore-1).
HIT_SPELLS = {81828: "corborus", 80800: "slabhide", 80807: "slabhide", 78807: "ozruk", 78903: "ozruk", 79021: "azil",
              WELL_DAMAGE: "azil", 79358: "azil"}
COUNTED_HITS = tuple(sorted(HIT_SPELLS))
# The lines that tell how far a run got, and the fields that say so (gates.torn).
LINES = {"sc_encounter": "boss event ms", "dojo_sc_fight": "boss pull result ms", "dojo_sc_loot": "boss credit",
         "dojo_sc_reentry": "boss victim", "dojo_sc_door": "entry pull state", "dojo_sc_gone": "entry guid",
         "dojo_sc_gold": "entry summon", "dojo_sc_m1": "entry ms", "dojo_sc_hit": "spell src ms",
         "dojo_sc_intro": "intro step ms"}
# The bosses' entries: a line with one of them tells of him. No other mob stands here: the hits of the summons that only
# his fight has tell of him by their spell, and some of Azil's followers fight before her pull (NO_PROOF in
# tests/test_judge_traces.py). Slabhide's walls have her pull in their line.
ENTRIES = {"corborus": 43438, "slabhide": 43214, "ozruk": 42188, "azil": 42333}
MET = {entry: boss for boss, entry in ENTRIES.items()}
OWN_LINES = {"slabhide": r"dojo_sc_door .*\bpull=[1-9]\d*"}
# Gate rule H: the count that a hit line of each spell shows. The counts of NON_TANKS leave the tank's own hits out.
HIT_COUNTS = {81828: "corb_charge_hits", 80800: "slab_fissure_hits", 80807: "slab_sandblast_nontank_hits",
              78807: "ozr_shatter_hits", 78903: "ozr_slam_nontank_hits", 79021: "azil_shard_hits",
              WELL_DAMAGE: "azil_well_streak_s_max"}
NON_TANKS = frozenset((80807, 78903))
COUNTERS = (*HIT_COUNTS.values(), "fol_deaths", "azil_evades")  # behind bars that pass on a 0
DEVOUT_FOLLOWER = 42428  # the pack's before Azil, and her own summons
# C2 under rule E: what dungeon-clear's record and a line name only in a run that got to Slabhide (she, Ozruk, Azil,
# their summons and stalkers, the followers), and the record's bossesKilled before her intro, which counts objectives
# too: Millhouse's three groups, Corborus's intro and Corborus.
FROM_SLABHIDE = frozenset((43214, 43159, 43242, 43357, 42188, 42189, 42333, 42355, 42499, DEVOUT_FOLLOWER))
BEFORE_SLABHIDE = 5
# What a run that ended before her intro may have written.
EARLY_LINES = re.compile(
    r"(?:^|\s)(?:dojo_sc_open instance=\d+|dojo_sc_mech instance=\d+ .*\bazil_followers_max=na(?: .*)?|"
    r"sc_encounter boss=corborus event=\w+ ms=\d+ alive=\d+ deaths=\d+|"
    r"dojo_sc_fight boss=corborus pull=\d+ result=\w+ ms=\d+ tank_loss_pct_s=[\d.]+|"
    r"dojo_sc_loot boss=corborus items=[\d,]* credit=\d+|"
    rf"dojo_sc_reentry boss=corborus victim=\d+ role=(?:{'|'.join(ROLES)}) hazard=(?:{'|'.join(HAZARDS)}) "
    r"out_ms=\d+ move=\w+|"
    r"dojo_sc_intro intro=corborus step=\w+ ms=\d+ progress=\d+|"
    rf"dojo_sc_hit spell=81828 victim=\d+ role=(?:{'|'.join(ROLES)}) src=\d+ ms=\d+ pct=[\d.]+ dist=[\d.]+|"
    r"dojo_sc_xp member=\d+ level=\d+ gained=\d+ gained5=\d+ dead_kills=\d+ paying_kills=\d+|"
    r"dojo_sc_door entry=\d+ guid=\d+ pull=0 state=open ms=na|dojo_sc_(?:gone|gold|m1) entry=(\d+) "
    r"(?:guid=\d+ ms=-?\d+|summon=[01] copper=\d+ items=[\d,]*|ms=\d+))\s*$")
EARLY_COUNTS = ("done_mask", "millhouse_gone_10s", "last_group_party_kills")

# The span's boundaries: sets.py pairs each span with its dc record by instance, which the judge never reads
OPEN_TAG, OPEN = "dojo_sc_open", {"instance": "count"}
ENCOUNTER = {"boss": "boss", "event": ("engage", "wipe", "done"), "ms": "count", "alive": "count", "deaths": "count"}
FIGHT_TAG, FIGHT = "dojo_sc_fight", {"boss": "boss", "pull": "count1", "result": ("kill", "wipe"), "ms": "count",
                                     "tank_loss_pct_s": "rate"}
INTRO_TAG, INTRO = "dojo_sc_intro", {"intro": ("corborus", "slabhide"), "step": ("sent", "moved", "attackable"),
                                     "ms": "count", "progress": "count"}
HIT_TAG, HIT = "dojo_sc_hit", {"spell": "count", "victim": "count1", "role": ROLES, "src": "count", "ms": "count",
                               "pct": "rate", "dist": "rate"}
GONE_TAG, GONE = "dojo_sc_gone", {"entry": "count", "guid": "count", "ms": "int"}
DOOR_TAG, DOOR = "dojo_sc_door", {"entry": "count", "guid": "count", "pull": "count", "state": ("open", "closed"),
                                  "ms": "count|na"}
LOOT_TAG, LOOT_LINE = "dojo_sc_loot", {"boss": "boss", "items": "ids", "credit": "count"}
GOLD_TAG, GOLD = "dojo_sc_gold", {"entry": "count", "summon": "flag", "copper": "count", "items": "ids"}
XP_TAG, XP = "dojo_sc_xp", {"member": "count1", "level": "count", "gained": "count", "gained5": "count",
                            "dead_kills": "count", "paying_kills": "count"}
# Read each on its own: one that cannot be read takes a pass away, and hides nothing that its line fails.
XP_APART = ("member", "gained5", "paying_kills")
REENTRY_TAG, REENTRY = "dojo_sc_reentry", {"boss": "boss", "victim": "count1", "role": ROLES, "hazard": HAZARDS,
                                           "out_ms": "count"}
M1_TAG, M1 = "dojo_sc_m1", {"entry": "count", "ms": "count"}
MECH_TAG = "dojo_sc_mech"

RUN_FIELDS = (("done_mask", "count"), ("intro_order_ok", "flag|na"), ("millhouse_gone_10s", "flag|na"),
              ("last_group_party_kills", "count"), ("fol_engaged", "count"), ("fol_deaths", "count|na"),
              ("fol_wipe", "flag|na"), ("azil_pre_engage_hits", "count"), ("azil_evades", "count"))
KILL_FIELDS = {
    "corborus": ("corb_submerges", "corb_charges", "corb_charge_hits", "corb_borers", "summons_alive_5s_corborus",
                 "reentries_corborus"),
    "slabhide": ("slab_air", "slab_fissures", "slab_fissure_hits", "slab_sandblasts", "slab_sandblast_nontank_hits",
                 "slab_stalactites", "walls_closed_ms", "walls_open_after_ms", "summons_alive_5s_slabhide",
                 "reentries_slabhide"),
    "ozruk": ("ozr_shatters", "ozr_shatter_hits", "ozr_slams", "ozr_slam_nontank_hits", "reentries_ozruk",
              "deadband_s"),
    "azil": ("azil_grips", "azil_grip_interrupts", "azil_shards", "azil_shard_hits", "azil_wells",
             "azil_well_streak_s_max", "azil_land_ms", "azil_p3_melee_hits", "summons_alive_5s_azil",
             "reentries_azil")}
# A kill pull's count that builds before #824 don't write, read on its own: the most Devout Followers (42428) of
# Azil's own alive at one sample. Without it C5 has no reading of her kill (PM, 2026-12-25).
KILL_LATER = {"azil": ("azil_followers_max",)}
MECH_LATER = {name: "count|na" for names in KILL_LATER.values() for name in names}
# C5's floors (the gate audit's stonecore-4): what each boss summons, seen in the kill pull.
SUMMONS_SEEN = {"corborus": "corb_borers", "slabhide": "slab_stalactites", "azil": "azil_followers_max"}
RATE_FIELDS = frozenset({"deadband_s"})
MECH = {name: kind for name, kind in RUN_FIELDS} | {
    name: ("rate|na" if name in RATE_FIELDS else "count|na") for names in KILL_FIELDS.values() for name in names}

STIM_TAG, STEP_TAG = "dojo_sc_stim", "dojo_sc_step"
STIM = {
    "wipe": {"boss": ("corborus", "slabhide"), "back_ms": "count", "back_dist": "rate", "killed": "flag",
             "summon_alive_before_max": "count", "alive_max": "count", "walls_open_ms": "count|na",
             "walls_closed_at_wipe": "flag|na"},
    "quickkill": {"boss": "boss", "kill_ms": "count", "auras_left": "ids", "casters": "ids"},
    "restart": {"point": ("corborus", "slabhide"), "boss_dist": "rate", "attackable": "flag", "door_open": "flag",
                "planned_path_yd": "rate|na", "near_millhouse": "flag|na"},
    "softlock": {"in_box": "flag", "slab_moved_before": "flag", "progress_max": "count", "cleared": "flag",
                 "order_ok": "flag"},
    "azil-wipe": {"into_p2_ms": "count", "followers_at_wipe": "count", "followers_gone_ms": "count", "back_ms": "count",
                  "back_dist": "rate", "attackable": "flag", "killed": "flag", "fixture_max_hp": "count",
                  "fixture_min_hp": "count", "fixture_died": "flag"},
    # S9: its evades show that azil_evades, C9's count, can rise (gate rule H).
    "azil-evade": {"evades": "count|na", "fixture_alive": "flag", "back_ms": "count", "back_dist": "rate",
                   "attackable": "flag", "back_full": "flag"},
    "teleport": {"members": "count", "in_room": "count", "last_ms": "count", "path_yd": "rate", "straight_yd": "rate"},
}


# -- the stimuli -------------------------------------------------------------------------------------------------------

def _steps(stimuli: dict, name: str) -> tuple[list[str], list[str]]:
    """R11: the stimulus's steps that timed out, and the ones with a forced pull (the audit's rule G), by step; a step
    line of another stimulus or out of contract is malformed."""
    late, forced = [], []
    for fields in g.raw(stimuli.get(name, []), STEP_TAG):
        if fields.get("name") != name:
            raise Malformed(f"stimulus {name}: a step line of another stimulus")
        step, result, pull = fields.get("step", ""), fields.get("result"), fields.get("forced")
        if not STEP.fullmatch(step) or result not in ("ok", "timeout") or pull not in ("0", "1"):
            raise Malformed(f"stimulus {name}: a bad step line")
        if result == "timeout":
            late.append(step)
        if pull == "1":
            forced.append(step)
    return late, forced


def _stim(stimuli: dict, name: str) -> tuple[list[dict] | None, str]:
    """Every line given for one stimulus, typed; a line of another stimulus, a quick kill whose auras and casters do
    not pair up, or a wipe whose walls (either reading) are read at the wrong boss, is malformed."""
    try:
        out = []
        for fields in g.raw(stimuli.get(name, []), STIM_TAG):
            if fields.get("name") != name:
                raise Malformed(f"stimulus {name}: a line of another stimulus")
            row = g.typed(fields, STIM[name], f"stimulus {name}", BOSSES)
            if name == "quickkill" and len(row["auras_left"]) != len(row["casters"]):
                raise Malformed("stimulus quickkill: auras and casters unpaired")
            if name == "wipe" and any((row[k] is None) != (row["boss"] == "corborus")
                                      for k in ("walls_open_ms", "walls_closed_at_wipe")):
                raise Malformed("stimulus wipe: the walls are read at Slabhide's wipe only")
            out.append(row)
    except Malformed as e:
        return None, str(e)
    return (out, "") if out else (None, f"no {name} stimulus")


def _each(rows: list[dict] | None, why: str, ok, label: str):
    if rows is None:
        return None, why
    good = sum(1 for r in rows if ok(r))
    return good == len(rows), f"{label} in {good}/{len(rows)}"


def _stepped(gate: Gate, stimuli: dict, names: tuple[str, ...], before: tuple[str, ...] = ()) -> Gate:
    """R11: a timed-out step names itself, and leaves a gate that would pass no data; a fail stays a fail. A forced pull
    names itself and moves nothing (the audit's rule G, PM 2026-12-24), one of a stimulus that only prepares this gate's
    (`before`, whose steps are not this gate's reading) included."""
    late, forced = [], []
    for name in names + before:
        try:
            timeouts, pulls = _steps(stimuli, name)
        except Malformed as e:
            (late if name in names else forced).append(str(e))
            continue
        if name in names:
            late += [f"{name} step {step}: timeout" for step in timeouts]
        forced += [f"{name} step {step}: forced pull" for step in pulls]
    verdict = "no data" if late and gate.verdict != "fail" else gate.verdict
    return Gate(gate.name, verdict, "; ".join([gate.detail, *late, *forced]))


def _back(r: dict) -> bool:
    return r["back_ms"] <= BACK_MS and r["back_dist"] <= SPOT_YD and r["killed"] == 1


def _g8(stimuli: dict) -> Gate:
    """S1 and S2: back within 40 s at the spot, then a kill; never two copies (each summon's alive_before, R10, and
    every sample's count); S2's walls closed at the wipe (r1 I-4, R7's floor) and open within 2 s."""
    rows, why = _stim(stimuli, "wipe")
    parts = []
    for boss, label in (("corborus", "S1"), ("slabhide", "S2")):
        mine = None if rows is None else [r for r in rows if r["boss"] == boss] or None
        parts.append(_each(mine, why if rows is None else f"no {label} wipe",
                           lambda r: _back(r) and r["summon_alive_before_max"] == 0 and r["alive_max"] <= 1
                           and (r["boss"] == "corborus"
                                or (r["walls_closed_at_wipe"] == 1 and r["walls_open_ms"] <= S2_WALLS_MS)),
                           f"{label}: back in 40 s within {SPOT_YD:g} yd, a kill, never two copies"
                           + (", the walls closed at the wipe and open in 2 s" if boss == "slabhide" else "")))
    return g.gate("G8", parts, fail_first=True)


def _g9(stimuli: dict) -> Gate:
    """One quick kill of each boss; one second after it, no aura of the boss's PlayerAuras and none a Stonecore
    creature cast. A kill past 5 s reads nothing; an aura left fails whatever else is missing. A boss with no
    PlayerAuras has no such part, and the verdict says so (the audit's rule C, PM 2026-12-24)."""
    rows, why = _stim(stimuli, "quickkill")
    if rows is None:
        return Gate("G9", "no data", why)
    quick = [r for r in rows if r["kill_ms"] <= QUICK_KILL_MS]

    def left(r):
        return sum(1 for aura, caster in zip(r["auras_left"], r["casters"])
                   if aura in PLAYER_AURAS[r["boss"]] or caster in STONECORE_ENTRIES)
    most = {b: max((left(r) for r in quick if r["boss"] == b), default=0) for b in BOSSES}
    detail = (f"{len(quick)} of {len(rows)} kills within {QUICK_KILL_MS // 1000} s, most auras left: "
              + " ".join(f"{b}={n}" for b, n in most.items())
              + "".join(f"; {b}: nothing to check but the auras' casters" for b in BOSSES if not PLAYER_AURAS[b]))
    if any(most.values()):
        return Gate("G9", "fail", detail)
    if sorted(r["boss"] for r in quick) != sorted(BOSSES) or len(rows) != len(BOSSES):
        return Gate("G9", "no data", f"S3 needs one quick kill of each boss, {len(BOSSES)} in all; {detail}")
    return Gate("G9", "pass", detail)


def _g11(stimuli: dict) -> Gate:
    """S4: after each restart the boss at its spot and attackable; after the first, rock door 207343 open."""
    rows, why = _stim(stimuli, "restart")
    parts = []
    for point, label in (("corborus", "the first restart"), ("slabhide", "the second restart")):
        mine = None if rows is None else [r for r in rows if r["point"] == point] or None
        parts.append(_each(mine, why if rows is None else f"no {label}",
                           lambda r: r["boss_dist"] <= SPOT_YD and r["attackable"] == 1
                           and (r["point"] != "corborus" or r["door_open"] == 1),
                           f"{label}: the boss within {SPOT_YD:g} yd and attackable"
                           + (", door 207343 open" if point == "corborus" else "")))
    return g.gate("G11", parts, fail_first=True)


def _c2b(stimuli: dict) -> Gate:
    """S7, read only with the fixture proved in 6070's box on the replay's tick (r1 C-1): a trigger from outside it is
    dropped before any script runs, and a hold the instance never saw reads as a guard that held."""
    rows, why = _stim(stimuli, "softlock")
    if rows is not None:
        rows = [r for r in rows if r["in_box"] == 1] or None
        why = "no S7 with the fixture in 6070's box"
    ok, detail = _each(rows, why,
                       lambda r: r["slab_moved_before"] == 0 and r["progress_max"] < 2 and r["cleared"] == 1
                       and r["order_ok"] == 1,
                       "S7: no Slabhide intro first, the event index below 2, then a clear with C2 holding")
    return g.gate("C2b", [(ok, detail)])


def _p2_wipe(r: dict) -> bool:
    """The registered S8: the fixture alive until a wipe 20 s or more into her phase 2."""
    return r["into_p2_ms"] >= INTO_P2_MS and not r["fixture_died"]


def _c5b(stimuli: dict) -> Gate:
    """S8: within 10 s no follower she summoned alive; Azil back at her spot within 40 s, attackable, then a kill. A
    wipe before 20 s into her phase 2 is not the registered stimulus: it reads nothing. The followers clause reads only
    wipes with one of her summoned followers alive on their tick (r1 I-5: its bar is her waves cleared); Azil's clauses
    read every wipe, and a known fail beats no data (r2, the PM). A line whose fixture died before the wipe reads
    nothing: that is the stimulus's own fault, never Azil's (PM, 2026-12-24). Each line's fixture health is printed."""
    rows, why = _stim(stimuli, "azil-wipe")
    followers, followers_why = rows, why
    health = "".join(f"; the fixture's lowest health {r['fixture_min_hp']} of {r['fixture_max_hp']}"
                     + (", the fixture died before the wipe" if r["fixture_died"] else "") for r in rows or ())
    if rows is not None:
        rows = [r for r in rows if _p2_wipe(r)] or None
        why = f"no S8 wipe {INTO_P2_MS // 1000} s or more into her phase 2"
        followers = [r for r in rows or () if r["followers_at_wipe"] >= 1] or None
        followers_why = f"{why} with a follower of hers alive"
    azil = _each(rows, why, lambda r: _back(r) and r["attackable"] == 1,
                 "S8: Azil back in 40 s at her spot, attackable, a kill")
    gone = _each(followers, followers_why, lambda r: r["followers_gone_ms"] <= FOLLOWERS_GONE_MS,
                 "her followers gone in 10 s")
    gate = g.gate("C5b", [azil, gone], fail_first=True)
    return replace(gate, detail=gate.detail + health)


def _c9_s9(stimuli: dict) -> Gate:
    """S9, the proof that C9's count can rise: what it lacks is no data, never a fail, for it says nothing of Azil."""
    rows, why = _stim(stimuli, "azil-evade")
    ok, detail = _each(rows, why, lambda r: r["fixture_alive"] == 1 and (r["evades"] or 0) >= 1,
                       "S9: an evade counted as the fixture leaves her fight alive")
    parts = [(ok or None, detail)]
    if not all(g.whole_line(line, STIM_TAG) for line in stimuli.get("azil-evade", []) if STIM_TAG in line):
        parts.append((None, "a line of S9 is not whole"))
    return g.gate("C9-S9", parts)


def _c9_s8(stimuli: dict) -> Gate:
    """S8 for C9: a full party death is no evade. Its line got the count later than C5b's fields, so it is read apart
    and C5b reads a line without it as before. An evade fails; none is a reading only in the registered wipe."""
    rows, why = _stim(stimuli, "azil-wipe")
    if rows is None:
        return Gate("C9-S8", "no data", why)
    said = [g.apart(fields, {"evades": "count|na"})["evades"] for fields in g.raw(stimuli["azil-wipe"], STIM_TAG)]
    read = [n for n, r in zip(said, rows) if n or (n == 0 and _p2_wipe(r))]
    return g.gate("C9-S8", [g.every(read, lambda n: n == 0, "S8: no evade counted by the end of the watch after the "
                                    "wipe", len(rows) - len(read))])


def _c7(stimuli: dict) -> Gate:
    rows, why = _stim(stimuli, "teleport")
    if rows is not None:
        rows = [r for r in rows if r["members"] == TELEPORT_MEMBERS] or None
        why = f"no S6 with a party of {TELEPORT_MEMBERS}"
    ok, detail = _each(rows, why, lambda r: r["in_room"] == r["members"] and r["last_ms"] <= TELEPORT_MS,
                       f"S6: every member in Slabhide's room within {TELEPORT_MS // 1000} s")
    return g.gate("C7", [(ok, detail)])


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    """The stimulus runner's verdicts, in STIM_GATES' order, from the stimuli's lines alone."""
    return [_stepped(_g8(stimuli), stimuli, ("wipe",)), _stepped(_g9(stimuli), stimuli, ("quickkill",)),
            _stepped(_g11(stimuli), stimuli, ("restart",), before=("restart-prep",)),
            _stepped(_c2b(stimuli), stimuli, ("softlock",)),
            _stepped(_c5b(stimuli), stimuli, ("azil-wipe",)), _stepped(_c7(stimuli), stimuli, ("teleport",)),
            _stepped(_c9_s9(stimuli), stimuli, ("azil-evade",)), _stepped(_c9_s8(stimuli), stimuli, ("azil-wipe",))]


# -- the sets ----------------------------------------------------------------------------------------------------------

def _rows(lines, tag: str, schema: dict) -> list[dict]:
    return g.rows(lines, tag, schema, BOSSES)


def _mech(lines) -> dict:
    """The one mech line among these."""
    rows = _rows(lines, MECH_TAG, MECH)
    if len(rows) != 1:
        raise Malformed("dojo_sc_mech: missing" if not rows else "dojo_sc_mech: twice")
    return rows[0] | g.apart(g.raw(lines, MECH_TAG)[0], MECH_LATER)


def _hook_lines(run: Run) -> tuple[list[tuple[str, str]], bool]:
    """The hooks in dungeon-clear's lines, each with what it did, in order, and whether one more can't be read. A line
    may stand behind another one."""
    lines = run.dc_lines or ()
    found = [hook for line in lines for hook in HOOK_LINE.findall(line)]
    return found, len(found) != sum(len(HOOK_WORD.findall(line)) for line in lines)


def stalls(run: Run) -> list[int] | None:
    """R11: the intro hooks dc fired and never reported done by the run's close (their last line a fired one); None
    when the runner collected no DungeonClear.log span."""
    if run.dc_lines is None:
        return None
    last = {int(number): what for number, what in _hook_lines(run)[0]}
    return sorted(h for h, what in last.items() if h in HOOKS and what == "fired")


@dataclass
class _Parsed:
    run: Run
    number: int = 0  # the run's place in its set, from 1, for details
    bad: dict[str, str] = field(default_factory=dict)
    killed: int | None = None
    duration: int | None = None
    deaths: int | None = None
    done: dict[str, dict] = field(default_factory=dict)
    engaged: set[str] = field(default_factory=set)
    wiped: set[str] = field(default_factory=set)
    died: Counter = field(default_factory=Counter)  # each boss's deaths over all his pulls
    unended: set[str] = field(default_factory=set)  # the bosses with a pull whose end no script line tells
    kills: dict[str, dict] = field(default_factory=dict)
    intro: dict[str, dict[str, int]] = field(default_factory=dict)  # intro -> step -> its first ms
    gone: dict[int, int] = field(default_factory=dict)  # guid -> its first gone line's ms
    mech: dict = field(default_factory=dict)
    hits: list[dict] = field(default_factory=list)
    loot: dict[str, dict] = field(default_factory=dict)
    gold: list[dict] = field(default_factory=list)
    dropped: set[int] = field(default_factory=set)  # dropped ids seen raw in any loot or gold line: a known fail
    xp: list[dict] = field(default_factory=list)
    xp_torn: list[str] = field(default_factory=list)  # why each xp line that could not be read could not
    reentries: list[dict] = field(default_factory=list)
    m1: list[dict] = field(default_factory=list)
    mask_suspect: bool = False
    doors: dict[int, list[dict]] = field(default_factory=dict)  # each wall's door lines, in log order
    suspect: dict | None = None  # the mech line, set aside only for disagreeing with the event lines (_stricter)
    told: set[str] = field(default_factory=set)  # the bosses that any line tells of, torn or not
    dead: set[str] = field(default_factory=set)  # those whose death one tells of
    torn: bool = False  # whether a line that may have told of one can't be read (gates.torn)

    @classmethod
    def of(cls, run: Run, number: int = 0) -> "_Parsed":
        p = cls(run, number)
        for kind, step in (("record", p._record), ("encounter", p._encounter), ("fight", p._fight),
                           ("intro", p._intro), ("gone", p._gone), ("door", p._door), ("mech", p._mech),
                           ("hit", p._hit),
                           ("loot", p._loot), ("xp", p._xp), ("reentry", p._reentry), ("m1", p._m1)):
            if run.no_lines is not None and kind != "record":
                p.bad[kind] = run.no_lines
                continue
            try:
                step()
            except Malformed as e:
                p.bad[kind] = str(e)
        p.unended = g.unended(run.lines, ENCOUNTER_TAG, FIGHT_TAG)
        p.told = g.told(run.lines, "sc", MET, HIT_SPELLS, OWN_LINES)
        p.dead = g.dead(run.lines, "sc", ENTRIES)
        p.torn = g.torn(run.lines, "sc", BOSSES, LINES)
        return p

    def _record(self):
        got = g.read_record(self.run, ENTRIES)
        if got is not None:
            self.killed, self.duration, self.deaths = got

    def _encounter(self):
        rows = _rows(self.run.lines, ENCOUNTER_TAG, ENCOUNTER)
        if not rows:
            raise Malformed("sc_encounter: missing")
        open_pulls: set[str] = set()
        for r in rows:
            boss, event = r["boss"], r["event"]
            if event == "engage":
                if boss in open_pulls:
                    raise Malformed("sc_encounter: engage twice")
                open_pulls.add(boss)
                self.engaged.add(boss)
                continue
            if boss not in open_pulls:
                raise Malformed("sc_encounter: a wipe or done outside a pull")
            open_pulls.discard(boss)
            self.died[boss] += r["deaths"]
            if event == "done":
                if boss in self.done:
                    raise Malformed("sc_encounter: done twice")
                self.done[boss] = r
            else:
                self.wiped.add(boss)

    def _fight(self):
        if "encounter" in self.bad:
            raise Malformed("dojo_sc_fight: sc_encounter unusable")
        seen = set()
        for r in _rows(self.run.lines, FIGHT_TAG, FIGHT):
            key = (r["boss"], r["pull"])
            if key in seen or (r["result"] == "kill" and r["boss"] in self.kills):
                raise Malformed("dojo_sc_fight: twice")
            seen.add(key)
            if r["result"] == "kill":
                self.kills[r["boss"]] = r
        if set(self.kills) != set(self.done):
            raise Malformed("dojo_sc_fight: kill lines do not match the done lines")

    def _intro(self):
        for r in _rows(self.run.lines, INTRO_TAG, INTRO):
            steps = self.intro.setdefault(r["intro"], {})
            if r["step"] in steps:
                if r["step"] != "sent":
                    raise Malformed(f"dojo_sc_intro: {r['intro']} {r['step']} twice")
                continue
            steps[r["step"]] = r["ms"]

    def _gone(self):
        for r in _rows(self.run.lines, GONE_TAG, GONE):
            if GONE_EXPECTED.get(r["guid"]) != r["entry"]:
                raise Malformed("dojo_sc_gone: a guid or entry outside Millhouse and the two formations")
            self.gone.setdefault(r["guid"], r["ms"])

    def all_gone(self) -> bool:
        """C1: every member of GONE_EXPECTED gone within 10 s of Corborus's intro moved; no line is not gone."""
        return all(guid in self.gone and self.gone[guid] <= GONE_MS for guid in GONE_EXPECTED)

    def _door(self):
        for r in _rows(self.run.lines, DOOR_TAG, DOOR):
            if WALLS_EXPECTED.get(r["guid"]) != r["entry"]:
                raise Malformed("dojo_sc_door: a guid or entry outside Slabhide's two rock walls")
            if (r["pull"] == 0) != (r["ms"] is None):
                raise Malformed("dojo_sc_door: ms is na exactly before Slabhide's first engage")
            self.doors.setdefault(r["guid"], []).append(r)

    def walls(self) -> tuple[bool, bool]:
        """C3 in a run that killed Slabhide: (every wall closed within 6 s of the kill pull's engage, every wall open
        within 2 s of her done), each from its first such line in the kill pull; no line is not closed, not open."""
        pull, done = self.kills["slabhide"]["pull"], self.done["slabhide"]["ms"]
        closed = opened = True
        for guid in WALLS_EXPECTED:
            rows = [r for r in self.doors.get(guid, []) if r["pull"] == pull]
            shut = next((r["ms"] for r in rows if r["state"] == "closed"), None)
            out = next((r["ms"] for r in rows if r["state"] == "open" and r["ms"] >= done), None)
            closed &= shut is not None and shut <= WALLS_CLOSED_MS
            opened &= out is not None and out - done <= WALLS_OPEN_MS
        return closed, opened

    def moved(self, which: str) -> int | None:
        return self.intro.get(which, {}).get("moved")

    def order_ok(self) -> bool | None:
        """C2 from the intro lines (R10): Corborus's intro moved before Slabhide's. Without Slabhide's there is no order
        to read (PM, 2026-12-25)."""
        c, s = self.moved("corborus"), self.moved("slabhide")
        return None if s is None else c is not None and c < s

    def before_slabhide(self):
        """Malformed, with the reason, unless dungeon-clear's record and the log both say that the run ended before
        Slabhide's intro: the opening line, Corborus's own intro and a whole mech line that agrees with the other lines
        and has every later count at 0 or na, the five members' XP lines, and no line but those of the way to her.
        Nor may dungeon-clear's lines tell of hook 77, be missing for a reason or hold a hook that can't be read; a
        runner that collects none gives no reason."""
        if self.run.no_dc_lines:
            raise Malformed(f"no part of DungeonClear.log: {self.run.no_dc_lines}")
        hooks, damaged = _hook_lines(self.run)
        if what := next((what for number, what in hooks if number == "77"), None):
            raise Malformed(f"dungeon-clear's hook 77 {what}")
        if damaged:
            raise Malformed("a hook line of dungeon-clear's that can't be read")
        g.got_no_further(self.run, FROM_SLABHIDE, BEFORE_SLABHIDE, ENTRIES)
        if len(_rows(self.run.lines, OPEN_TAG, OPEN)) != 1:
            raise Malformed("not one opening line")
        if self.moved("corborus") is None:
            raise Malformed("no line that Corborus's intro moved")
        if why := next((self.bad[k] for k in ("encounter", "mech") if k in self.bad), None):
            raise Malformed(why)
        if self._sound_mask() is None:
            raise Malformed("no done mask to believe")
        if told := [k for k, v in self.mech.items() if v and k not in EARLY_COUNTS + KILL_FIELDS["corborus"]]:
            raise Malformed(f"its {told[0]} reads {self.mech[told[0]]}")
        self.paid()
        g.no_more(self, "sc", EARLY_LINES, FROM_SLABHIDE)

    def paid(self) -> int:
        """How many kills paid XP in this run of set A, by the lines that the observer writes at the end of every run:
        one for each member, at the set's level, all with the same count. Else Malformed."""
        xp = _rows(self.run.lines or (), XP_TAG, XP)
        if sorted(r["member"] for r in xp) != sorted(XP_MEMBERS) or len({r["paying_kills"] for r in xp}) != 1:
            raise Malformed("not one XP line for each of the five, with the same paying kills in all")
        if any(r["level"] != LEVEL_A for r in xp):
            raise Malformed(f"an XP line at another level than {LEVEL_A}")
        return xp[0]["paying_kills"]

    def fewer_paid(self, clears: list) -> None:
        """Malformed, with the reason, unless fewer kills paid in this run than in every clear of the set (PM,
        2026-12-31): one that ended before Slabhide left most of them alive."""
        if not clears:
            raise Malformed("no clear in the set to compare its paying kills with")
        mine = self.paid()
        for p in clears:
            try:
                theirs = p.paid()
            except Malformed as e:
                raise Malformed(f"run {p.number}'s XP lines can't be compared: {e}") from None
            if mine >= theirs:
                raise Malformed(f"{mine} paying kills, run {p.number} has {theirs}")

    def _mech(self):
        mech = _mech(self.run.lines)
        if "encounter" not in self.bad:
            mask = mech["done_mask"]
            if mask > ALL_DONE or {b for i, b in enumerate(BOSSES) if mask >> i & 1} != set(self.done):
                self.mask_suspect = True
                raise Malformed("dojo_sc_mech: done_mask does not match the done lines")
            for boss, names in KILL_FIELDS.items():
                for name in names:
                    na = mech[name] is None
                    if boss in self.done and na:
                        raise Malformed(f"dojo_sc_mech: {boss}'s {name} is na in a run that killed it")
                    if boss not in self.done and not na:
                        raise Malformed(f"dojo_sc_mech: {boss}'s {name} is set in a run without its kill")
        if (mech["fol_engaged"] == 0) != (mech["fol_deaths"] is None) or \
                (mech["fol_deaths"] is None) != (mech["fol_wipe"] is None):
            raise Malformed("dojo_sc_mech: fol_deaths and fol_wipe are na exactly when no follower was engaged")
        disagree = ""
        if "intro" not in self.bad:
            order = self.order_ok() if self.moved("slabhide") is not None else None
            if mech["intro_order_ok"] != (None if order is None else int(order)):
                disagree = "dojo_sc_mech: intro_order_ok does not match the intro lines"
            elif (mech["millhouse_gone_10s"] is None) != (self.moved("corborus") is None):
                disagree = "dojo_sc_mech: millhouse_gone_10s is na exactly when Corborus's intro never moved"
            elif mech["millhouse_gone_10s"] is not None and "gone" not in self.bad and \
                    mech["millhouse_gone_10s"] != int(self.all_gone()):
                disagree = "dojo_sc_mech: millhouse_gone_10s does not match the gone lines"
        if not disagree and "slabhide" in self.done and not any(k in self.bad for k in ("encounter", "fight", "door")):
            closed, opened = self.walls()
            if (mech["walls_closed_ms"] <= WALLS_CLOSED_MS) != closed:
                disagree = "dojo_sc_mech: walls_closed_ms does not match the door lines"
            elif (mech["walls_open_after_ms"] <= WALLS_OPEN_MS) != opened:
                disagree = "dojo_sc_mech: walls_open_after_ms does not match the door lines"
        if not disagree and "encounter" not in self.bad:
            disagree = next((f"dojo_sc_mech: {boss}'s {name} is set in a run without its kill"
                             for boss, names in KILL_LATER.items() for name in names
                             if boss not in self.done and mech[name] is not None), "")
        if disagree:
            self.suspect = mech
            raise Malformed(disagree)
        self.mech = mech

    def healed(self) -> "_Parsed":
        """This run with its suspect mech line read as written. What a regroup left out of it stays so (g.late)."""
        p = copy.copy(self)
        p.bad, p.mech, p.suspect = {k: v for k, v in self.bad.items() if k != "mech"}, self.suspect, None
        return p

    def _hit(self):
        self.hits = _rows(self.run.lines, HIT_TAG, HIT)
        if any(h["spell"] not in HIT_SPELLS for h in self.hits):
            raise Malformed("dojo_sc_hit: a spell the contract does not name")

    def uncounted(self, count: str) -> int | None:
        """The spell of a hit line that this count of a kill pull, at 0, lacks (gate rule H). A hit line names no pull,
        so only a run that pulled the boss once is read."""
        boss = next(b for b, names in KILL_FIELDS.items() if count in names)
        if "hit" in self.bad or boss in self.wiped or self.mech[count]:
            return None
        return next((h["spell"] for h in self.hits if HIT_COUNTS.get(h["spell"]) == count
                     and not (h["spell"] in NON_TANKS and h["role"] == "tank")), None)

    def follower_deaths(self) -> int:
        """The deaths at a Devout Follower in dungeon-clear's record, less the ones of Azil's pulls: her summons are
        Devout Followers too, and a death while nobody is on her is filed under one of them. A record without its list
        of them is malformed, and so is one with a death that doesn't say at whom."""
        deaths = self.run.record.get("deaths") if isinstance(self.run.record, dict) else []
        if not isinstance(deaths, list) or \
                not all(isinstance(d, dict) and g.whole(d.get("opponentEntry")) for d in deaths):
            raise Malformed("record: bad deaths")
        return sum(1 for d in deaths if d["opponentEntry"] == DEVOUT_FOLLOWER and not d.get("onBoss")) - \
            self.died["azil"]

    def _loot(self):
        for tag in (LOOT_TAG, GOLD_TAG):
            for line in self.run.lines:
                try:
                    fields = g.raw([line], tag)
                except Malformed:
                    continue
                for f in fields:
                    self.dropped |= {int(x) for x in f.get("items", "").split(",") if x.isdigit()} & set(DROPPED)
        if "encounter" in self.bad:
            raise Malformed("dojo_sc_loot: sc_encounter unusable")
        for r in _rows(self.run.lines, LOOT_TAG, LOOT_LINE):
            if r["boss"] in self.loot:
                raise Malformed("dojo_sc_loot: twice")
            self.loot[r["boss"]] = r
        if set(self.loot) != set(self.done):
            raise Malformed("dojo_sc_loot: loot lines do not match the done lines")
        self.gold = _rows(self.run.lines, GOLD_TAG, GOLD)

    def _xp(self):
        """Each line on its own: one that cannot be read, or stands at another level, takes a pass away and never hides
        another member's fail (_xp)."""
        for line in self.run.lines:
            try:
                for fields in g.raw([line], XP_TAG):
                    torn = {k: "na" for k in XP_APART if not g.COUNT.fullmatch(fields.get(k, ""))}
                    row = g.typed(fields | torn, XP | dict.fromkeys(XP_APART, "count|na"), XP_TAG, BOSSES)
                    if row["level"] != XP_LEVEL:
                        raise Malformed(f"dojo_sc_xp: a line at another level than {XP_LEVEL}")
                    self.xp.append(row)
            except Malformed as e:
                self.xp_torn.append(str(e))

    def _reentry(self):
        for fields in g.raw(self.run.lines, REENTRY_TAG):
            move = fields.pop("move", None)
            if move is None or not MOVE.fullmatch(move):
                raise Malformed("dojo_sc_reentry: bad move")
            self.reentries.append(g.typed(fields, REENTRY, REENTRY_TAG, BOSSES) | {"move": move})

    def _m1(self):
        self.m1 = _rows(self.run.lines, M1_TAG, M1)

    def cleared(self) -> bool | None:
        """True or False for a judged run, None when its record or its mech line is unusable. The done mask is read on
        its own, so a bad field elsewhere never hides a non-clear. Never True once the party regrouped."""
        if self.run.crashed or self.run.manual or g.has_regrouped(self.run):
            return False
        mask = self.done_mask()
        if mask is not None and mask != ALL_DONE:
            return False
        if "record" in self.bad or "mech" in self.bad:
            return None
        return self.duration <= CLEAR_LIMIT_S

    def done_mask(self) -> int | None:
        if "mech" not in self.bad:
            return self.mech["done_mask"]
        return None if self.mask_suspect else self._raw_mask()

    def _raw_mask(self) -> int | None:
        if self.run.no_lines is not None:
            return None
        try:
            raws = g.raw(self.run.lines, MECH_TAG)
        except Malformed:
            return None
        value = raws[0].get("done_mask", "") if len(raws) == 1 else ""
        return int(value) if g.COUNT.fullmatch(value) else None

    def _sound_mask(self) -> int | None:
        """The done mask as rule E may believe it, which leaves a run out by it (review r1 of #820, M8): from a whole
        mech line, of the four bosses alone, and naming each one with a done line or with a kill field written."""
        lines = self.run.lines if self.run.no_lines is None else []
        try:
            mech = _mech(lines)
        except Malformed:
            return None
        written = g.raw(lines, MECH_TAG)[0]
        if any(mech[name] is None and written.get(name, "na") != "na" for name in MECH_LATER):
            return None  # cut or damaged in a later field, so no whole line
        mask = mech["done_mask"]
        told = {b for b, names in KILL_FIELDS.items()
                if b in self.done or any(mech[n] is not None for n in (*names, *KILL_LATER.get(b, ())))}
        return mask if mask <= ALL_DONE and all(mask >> BOSSES.index(b) & 1 for b in told) else None

    def lost_kills(self) -> dict[str, str]:
        """The bosses whose kill the done mask names and no done line does, and why each is unread: the run did get
        there, his lines are lost (rule E). Without a mask to believe that is every boss without a done line. So it is
        beside a mask that lacks his kill, when another line tells of his death, or of him while no encounter line
        does, or can't be read: a run that fought him and never killed him has those."""
        mask = self._sound_mask()
        if "encounter" in self.bad:
            return {}
        why = ("no done mask tells whether {} was killed" if mask is None else
               "the mask names {}'s kill, its lines are lost")
        return {b: why.format(b) if mask is None or mask >> i & 1 else
                g.TORN if self.torn else f"{b}'s encounter lines are lost"
                for i, b in enumerate(BOSSES) if b not in {*self.done, *g.late(self)} and (
                    mask is None or mask >> i & 1 or self.torn or b in self.dead or b in self.told - self.engaged)}

    def clear_problem(self) -> str:
        return self.bad.get("record") or self.bad["mech"]


def cleared(run: Run) -> bool | None:
    """A clear as G2 and G3 count it: all four bosses done in the instance's boss states within the clear limit, never
    a crashed or manual run nor one whose party regrouped; None when the record or the mech line is unusable."""
    return _Parsed.of(run).cleared()


def _named(runs: list[_Parsed], kinds: tuple[str, ...]) -> str:
    return "; ".join(f"run {p.number}: {next(p.bad[k] for k in kinds if k in p.bad)}" for p in runs)


def _set_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of, unread_aware: bool = False) -> Gate:
    """A bar over set A, its parts from parts_of(read runs, unread runs). A run missing one of its kinds is unread, and
    named: the bar is no data, never a pass. An unread-aware bar still fails when the read runs fail it whatever the
    unread ones hold; a median bar cannot know that and stays no data. Across parts, a fail beats no data."""
    if len(runs) != SET_84:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {SET_84}")
    unread = [p for p in runs if any(k in p.bad for k in kinds)]
    read = [p for p in runs if not any(k in p.bad for k in kinds)]
    if not unread:
        return g.gate(name, parts_of(read, []), fail_first=True)
    if not unread_aware:
        return Gate(name, "no data", _named(unread, kinds))
    return g.gate(name, parts_of(read, unread) + [(None, _named(unread, kinds))], fail_first=True)


def _stricter(build, runs: list[_Parsed]) -> Gate:
    """PM 2026-12-23 (#733): a mech line set aside only for disagreeing with its run's event lines leaves the run
    unread, unless reading the line as written fails the bar. The disagreement only ever makes a verdict stricter: it
    never turns a fail into no data, and never makes a pass."""
    gate = build(runs)
    suspects = [p for p in runs if p.suspect is not None]
    if not suspects or gate.verdict == "fail":
        return gate
    other = build([p.healed() if p.suspect is not None else p for p in runs])
    if other.verdict != "fail":
        return gate
    return Gate(gate.name, "fail", other.detail + "".join(f"; run {p.number}: {p.bad['mech']}" for p in suspects))


def shows(line: str) -> dict[str, float]:
    """What a whole mech or hit line shows to be above 0 (gate rule H). The tank's own Sand Blast or Ground Slam shows
    nothing by itself."""
    with contextlib.suppress(Malformed):
        if g.whole_line(line, MECH_TAG):
            row, = _rows([line], MECH_TAG, {**MECH, **MECH_LATER})
            return {name: row[name] for name in COUNTERS if row[name]}
        if g.whole_line(line, HIT_TAG):
            hit, = _rows([line], HIT_TAG, HIT)
            if hit["spell"] in HIT_COUNTS and not (hit["spell"] in NON_TANKS and hit["role"] == "tank"):
                return {HIT_COUNTS[hit["spell"]]: 1}
    return {}


INSTANCE = g.Instance(tags=(OPEN_TAG, MECH_TAG), shows=shows)  # its observer writes no line at the end of a pull


def _seen(runs: list[_Parsed], stimuli: dict, named=()) -> dict[str, float]:
    """The most that this build's lines show of each count (gate rule H): a mech line's own, and 1 for a hit line of the
    very spell or for S9's evade; and what each of `named` shows, lines of the stimuli's instances. A stimulus's line
    has to be whole. The tank's own Sand Blast or Ground Slam shows its non-tank count once a line of another role shows
    that roles are told apart."""
    most = g.seen(runs, stimuli, shows, named)
    hits = [h for p in runs if "hit" not in p.bad for h in p.hits]
    for line in (x for lines in stimuli.values() for x in lines if g.whole_line(x, HIT_TAG)):
        with contextlib.suppress(Malformed):
            hits += _rows([line], HIT_TAG, HIT)
    roles = any(h["role"] != "tank" for h in hits)
    for h in hits:
        if h["spell"] in HIT_COUNTS and (roles or h["spell"] not in NON_TANKS):
            most[HIT_COUNTS[h["spell"]]] = max(most.get(HIT_COUNTS[h["spell"]], 0), 1)
    if _c9_s9(stimuli).verdict == "pass":
        most["azil_evades"] = max(most.get("azil_evades", 0), 1)
    return most


def _m(p: _Parsed, key: str):
    return p.mech[key]


def _killed(runs: list[_Parsed], boss: str) -> list[_Parsed]:
    return [p for p in runs if boss in p.done]


def _reached(runs: list[_Parsed], boss: str):
    """The gate audit's rule E (PM, 2026-12-24): a bar over every kill leaves out a run that never got there, so it
    needs the kill in LATE_NEED of set A's runs. Below that a clean reading is no data; a kill that breaks the bar still
    fails (R7)."""
    kills = len(_killed(runs, boss))
    return (True if kills >= LATE_NEED else None,
            f"{boss}'s kill in {kills}/{SET_84} of set A (needs {LATE_NEED})")


def _lost(runs: list[_Parsed], boss: str) -> list:
    """A part for each run whose lines of the boss are lost: unread for a bar over his kills."""
    return [(None, f"run {p.number}: {p.lost_kills()[boss]}") for p in runs if boss in p.lost_kills()]


def _unproven(p: _Parsed, boss: str) -> str | None:
    """Why a run without the boss's kill isn't shown by its lines and its record to have ended before it, or None."""
    return p.lost_kills().get(boss) or g.unsaid(p, boss, BOSSES[BOSSES.index(boss) + 1:], MET, p.engaged | p.wiped)


def _every_kill(runs: list[_Parsed], boss: str, ok, label: str, unread: int) -> list:
    lost = _lost(runs, boss)
    return [_reached(runs, boss), g.every(_killed(runs, boss), ok, label, unread + len(lost)), *lost]


def _median(kills: list[int], key: str, window: tuple[int, int]):
    if not kills:
        return None, f"{key}: no kills"
    lo, hi = window
    median = statistics.median(kills)
    return lo <= median <= hi, f"{key} median {median / 1000:.3f} s ({lo // 1000}-{hi // 1000}), kills {len(kills)}"


def _fight_length(runs: list[_Parsed], unread: list[_Parsed]):
    """G4: no kill under 30 s over every kill a done line gives, a run missing only its fight line included (the
    floor needs no fight line: Codex P2, #733); each median inside its window. Only the medians go no data on an
    unread run."""
    timed = runs + [p for p in unread if "encounter" not in p.bad]
    slow = [f"run {p.number} {b} {p.done[b]['ms'] / 1000:.3f} s" for p in timed for b in BOSSES
            if b in p.done and p.done[b]["ms"] < MIN_KILL_MS]
    kills = sum(len(p.done) for p in timed)
    floors = (False if slow else None if unread else True,
              f"no kill under {MIN_KILL_MS // 1000} s: {len(slow)} of {kills} under" + "".join(f"; {s}" for s in slow))
    if unread:
        return [floors, (None, "medians need every run")]
    return [floors] + [_median([p.done[b]["ms"] for p in runs if b in p.done], b, WINDOWS_MS[b]) for b in BOSSES]


def _deaths(runs: list[_Parsed], unread: list[_Parsed]):
    """G5. The wipe count is a count, so a known fail stands beside an unread run; the medians do not."""
    if not unread:
        return g.deaths(runs, BOSSES)
    return [(False if wipes > WIPES_MAX else None, f"{boss} wiped in {wipes}/{len(runs)} read runs (max {WIPES_MAX})")
            for boss, wipes in ((b, sum(1 for p in runs if b in p.wiped)) for b in BOSSES)]


def _not_trivial(runs: list[_Parsed], unread: list[_Parsed]):
    return g.not_trivial(runs, BOSSES, TOUGH_NEED)


def _reading(p: _Parsed, floor, ok, valid: bool = False) -> bool | None:
    """R7: a floor gates only a pass. Below it a reading inside its bound reads nothing and one that breaks it fails;
    an "at least once" clause (valid) reads nothing at all below its floor."""
    if floor(p):
        return ok(p)
    return None if valid or ok(p) else False


def _row(runs: list[_Parsed], unread: int, boss: str, clauses, need: int, label: str):
    """TJS A18: one "in >= n/10" over a list of clauses. A run fails the row when it lacks the kill or a clause it
    reads fails, passes when every clause reads and passes, and is otherwise unread, named with each clause's
    reason."""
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


def _clause(floor, ok, why: str, valid: bool = False, count: str = ""):
    """`count`: the count that the clause passes on at 0, which has to hold each hit line of the kill (gate rule H)."""
    def reading(p):
        got = _reading(p, floor, ok, valid)
        lacks = p.uncounted(count) if got and count else None
        if lacks:
            return None, f"a hit by {lacks} that {count} lacks"
        return got, why if got is None else ""
    return reading


def _mechanics(runs: list[_Parsed], unread: list[_Parsed], most: dict):
    """G7. `most`: what the build's lines show of each count (gate rule H)."""
    u = len(unread)
    return [
        *_every_kill(runs, "corborus", lambda p: _m(p, "corb_submerges") >= 1, "a submerge in every Corborus kill", u),
        g.shown(_row(runs, u, "corborus", (
            ("Thrashing Charge", _clause(lambda p: _m(p, "corb_charges") >= 1,
                                         lambda p: _m(p, "corb_charge_hits") == 0, "Thrashing Charge below its floor",
                                         count="corb_charge_hits")),
        ), ROW_NEED, "nobody hit by Thrashing Charge 81828"), most, "corb_charge_hits"),
        *_every_kill(runs, "slabhide", lambda p: _m(p, "slab_air") >= 1, "an air phase in every Slabhide kill", u),
        g.shown(_row(runs, u, "slabhide", (
            ("Lava Fissure", _clause(lambda p: _m(p, "slab_fissures") >= 1, lambda p: _m(p, "slab_fissure_hits") == 0,
                                     "Lava Fissure below its floor", count="slab_fissure_hits")),
            ("Sand Blast", _clause(lambda p: _m(p, "slab_sandblasts") >= 1,
                                   lambda p: _m(p, "slab_sandblast_nontank_hits") == 0, "Sand Blast below its floor",
                                   count="slab_sandblast_nontank_hits")),
        ), ROW_NEED, "nobody hit by Lava Fissure 80800 and no non-tank by Sand Blast 80807"), most,
            "slab_fissure_hits", "slab_sandblast_nontank_hits"),
        g.shown(_row(runs, u, "ozruk", (
            ("Shatter", _clause(lambda p: _m(p, "ozr_shatters") >= 1, lambda p: _m(p, "ozr_shatter_hits") == 0,
                                "Shatter below its floor", count="ozr_shatter_hits")),
            ("Ground Slam", _clause(lambda p: _m(p, "ozr_slams") >= 1, lambda p: _m(p, "ozr_slam_nontank_hits") == 0,
                                    "Ground Slam below its floor", count="ozr_slam_nontank_hits")),
        ), ROW_NEED, "nobody hit by Shatter 78807 and no non-tank by Ground Slam 78903"), most,
            "ozr_shatter_hits", "ozr_slam_nontank_hits"),
        g.shown(_row(runs, u, "azil", (
            ("Force Grip", _clause(lambda p: _m(p, "azil_grips") >= 1, lambda p: _m(p, "azil_grip_interrupts") >= 1,
                                   "Force Grip never cast", valid=True)),
            ("Seismic Shard", _clause(lambda p: _m(p, "azil_shards") >= 1, lambda p: _m(p, "azil_shard_hits") == 0,
                                      "Seismic Shard below its floor", count="azil_shard_hits")),
            ("Gravity Well", _clause(lambda p: _m(p, "azil_wells") >= 1,
                                     lambda p: _m(p, "azil_well_streak_s_max") < STREAK_S,
                                     "Gravity Well below its floor", count="azil_well_streak_s_max")),
        ), ROW_NEED, "Force Grip 79351 interrupted, nobody hit by a Seismic Shard, nobody in Gravity Well "
                     f"{STREAK_S} s in a row"), most, "azil_shard_hits", "azil_well_streak_s_max"),
    ]


def _stall_note(runs: list[_Parsed], hook: int) -> str:
    return "".join(f"; run {p.number}: stall=hook{hook}" for p in runs if hook in (stalls(p.run) or ()))


def _every_run(name: str, runs: list[_Parsed], reading, label: str, closer: str, note: str = "",
               out: _Parsed | None = None) -> Gate:
    """An every-run bar from a per-run reading (True, False, or None with its reason): a read run that fails it fails
    the bar whatever the unread ones hold, and an unread run is named. `out` is the one that rule E leaves out. So is
    one whose party regrouped before the `closer` was dead, and LATE_NEED others have to be there."""
    if len(runs) != SET_84:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {SET_84}")
    rest, left = g.before_regroup([p for p in runs if p is not out], closer, need=LATE_NEED)
    got = [(p,) + reading(p) for p in rest]
    unread = [f"run {p.number}: {why}" for p, ok, why in got if ok is None]
    good = sum(1 for _, ok, _ in got if ok)
    bad = sum(1 for _, ok, _ in got if ok is False)
    detail = f"{label} {good}/{len(got)}" + "".join(f"; {u}" for u in unread) + note + "".join(
        f"; {text}" for _, text in left)
    short = any(ok is None for ok, _ in left)
    return Gate(name, "fail" if bad else "no data" if unread or short else "pass", detail)


def _millhouse(runs: list[_Parsed]) -> Gate:
    """C1: Corborus's intro moves the event in every run (no moved fails, P5); Millhouse and every member of both
    formations gone within 10 s by their gone lines, a missing line not gone (PM, #733); no party kill of the last
    group. A known fail of either clause beats the other's missing reading."""
    def reading(p):
        if "intro" in p.bad:
            return None, p.bad["intro"]
        if p.moved("corborus") is None:
            return False, ""
        parts = [(None, p.bad["gone"]) if "gone" in p.bad else (p.all_gone(), ""),
                 (None, p.bad["mech"]) if "mech" in p.bad else (_m(p, "last_group_party_kills") == 0, "")]
        if any(ok is False for ok, _ in parts):
            return False, ""
        missing = [why for ok, why in parts if ok is None]
        return (None, missing[0]) if missing else (True, "")
    return _every_run("C1", runs, reading, "Corborus's intro moved, Millhouse and formations 5403002 and 5403075 gone "
                      f"within {GONE_MS // 1000} s, no party kill of the last group in", "corborus",
                      _stall_note(runs, 76))


def _intro_order(runs: list[_Parsed]) -> Gate:
    """C2. Slabhide is the second boss, so rule E leaves out a run that ended before her intro (PM, 2026-12-25), at most
    one of set A's ten: both its log and dungeon-clear's record have to say so (before_slabhide), and fewer kills paid
    in it than in every clear of the set (fewer_paid). Any other run without that intro is unread."""
    why, early = {}, []
    for p in runs:
        if "intro" in p.bad or p.order_ok() is not None:
            continue
        try:
            p.before_slabhide()
            p.fewer_paid([other for other in runs if other.cleared()])
            early.append(p)
        except Malformed as e:
            why[id(p)] = str(e)

    def reading(p):
        if "intro" in p.bad:
            return None, p.bad["intro"]
        ok = p.order_ok()
        return ok, "" if ok is not None else "Slabhide's intro never moved (" + why.get(
            id(p), f"{len(early)} runs ended before it, at most 1 is left out") + ")"
    out = early[0] if len(early) == 1 else None
    note = f", not run {out.number}, which ended before it" if out else ""
    return _every_run("C2", runs, reading, "Corborus's intro before Slabhide's in", "slabhide",
                      note + _stall_note(runs, 77), out)


def _walls(runs: list[_Parsed], unread: list[_Parsed]):
    """C3 from the walls' door lines (PM, #733), never the mech fields, which are only their cross-check. A run whose
    mask names her kill without its lines, or that has neither, is unread."""
    return _every_kill(runs, "slabhide", lambda p: all(p.walls()),
                       f"both walls 204381 closed within {WALLS_CLOSED_MS // 1000} s of engage and open within "
                       f"{WALLS_OPEN_MS // 1000} s of done, every Slabhide kill", len(unread))


def _followers(runs: list[_Parsed], most: dict) -> Gate:
    """C4: median deaths in the follower pack's pull at most 1, no wipe in it in >= 9/10. A run with no follower
    engaged is no data for C4, never a pass (P3); the wipe count still fails beside it. Gate rule H: fol_deaths, whose
    fifth at once is the wipe, above 0 once in the build, and holding what dungeon-clear recorded."""
    if len(runs) != SET_84:
        return Gate("C4", "no data", f"{len(runs)} runs; the bar needs {SET_84}")
    rest, left = g.before_regroup(runs)
    read = [p for p in rest if "mech" not in p.bad and _m(p, "fol_engaged") > 0]
    unread = [f"run {p.number}: {p.bad['mech']}" if "mech" in p.bad else f"run {p.number}: no follower engaged"
              for p in rest if p not in read]
    out = {id(p) for p in runs} - {id(p) for p in rest}  # of the ten, and none of the nine without a wipe
    deaths = [_m(p, "fol_deaths") for p in read]
    median = (None, "median deaths in the pack's pull: needs every run") if unread or not read else (
        statistics.median(deaths) <= FOLLOWER_DEATHS,
        f"median deaths in the pack's pull {statistics.median(deaths):g} (max {FOLLOWER_DEATHS})")
    wipes = g.ratio(read + [p for p in runs if id(p) in out], lambda p: id(p) not in out and _m(p, "fol_wipe") == 0,
                    FOLLOWER_NEED, "no wipe in the pack's pull", len(unread))
    for p in read:
        try:
            if p.follower_deaths() > _m(p, "fol_deaths"):
                unread.append(f"run {p.number}: fol_deaths lacks deaths at the followers in dungeon-clear's record")
        except Malformed as why:
            unread.append(f"run {p.number}: {why}")
    parts = [g.shown(part, most, "fol_deaths") for part in (median, wipes)]
    return g.gate("C4", parts + ([(None, "; ".join(unread))] if unread else []) + left, fail_first=True)


def _summons(runs: list[_Parsed], unread: list[_Parsed]):
    """C5, with R7's floor on every clause (the gate audit's stonecore-4): a kill pull that saw none of the boss's
    summons, or whose line doesn't say, has none to leave, so its 0 reads nothing and the run is named; one left still
    fails."""
    parts = []
    for boss, seen in SUMMONS_SEEN.items():
        def clear(p, key=f"summons_alive_5s_{boss}"):
            return _m(p, key) == 0
        got = [(p, _reading(p, lambda p: _m(p, seen), clear)) for p in _killed(runs, boss)]
        blank, lost = [p for p, ok in got if ok is None], _lost(runs, boss)
        parts.append(_reached(runs, boss))
        parts.append(g.every([p for p, ok in got if ok is not None], clear,
                             f"none of {boss}'s summons alive 5 s after the done",
                             len(unread) + len(blank) + len(lost)))
        parts += lost
        for why, value in (("not read", None), ("0", 0)):
            if of := ", ".join(f"run {p.number}" for p in blank if _m(p, seen) == value):
                parts.append((None, f"{seen} {why} in {boss}'s kill pull: {of}"))
    return parts


def _flat(runs: list[_Parsed]) -> Gate:
    """C6: Gravity Well hits on players, % of maximum health by 5-yd band of distance, reported."""
    hits = [h for p in runs if "hit" not in p.bad for h in p.hits if h["spell"] == WELL_DAMAGE]
    bands: dict[int, list[float]] = {}
    for h in hits:
        bands.setdefault(int(h["dist"] // WELL_BAND_YD) * WELL_BAND_YD, []).append(h["pct"])
    detail = f"Gravity Well hits on players {len(hits)}" + "".join(
        f"; {lo}-{lo + WELL_BAND_YD} yd median {statistics.median(pcts):.2f}% ({len(pcts)})"
        for lo, pcts in sorted(bands.items()))
    unread = [p for p in runs if "hit" in p.bad]
    return Gate("C6", "report", detail + (f"; {_named(unread, ('hit',))}" if unread else ""))


def _loot(a: list[_Parsed], b: list[_Parsed], items: frozenset[int] | None) -> Gate:
    """C8 over every kill of sets A and B: each boss's drop count from its own list, every id installed, no dropped id
    ever (boss or elite trash corpse, summons' included), elite gold in its band over the elites placed in creature
    rows, the summons set aside and counted (r1 I-6). Set A needs each boss's kill in LATE_NEED runs (_reached), and
    each of its runs with a kill a gold line of its own, for Millhouse's elites stand before Corborus (PM, 2026-12-25);
    set B has no such floor (PM, 2026-12-24). A run whose mask names a kill without its lines, or that has neither, is
    unread for it. A known fail beats an unread run and a missing item table."""
    if len(a) != SET_84 or len(b) != SET_82:
        return Gate("C8", "no data", f"{len(a)} and {len(b)} runs; the bar needs {SET_84} and {SET_82}")
    runs = [(f"A{p.number}", p) for p in a] + [(f"B{p.number}", p) for p in b]
    lo, hi = GOLD_RANGE
    kills = good = golds = gold_ok = summons = 0
    dropped: set[int] = set()
    missing: set[int] = set()
    unread = []
    for label, p in runs:
        dropped |= p.dropped
        if "loot" in p.bad:
            unread.append(f"run {label}: {p.bad['loot']}")
            continue
        unread += [f"run {label}: {why}" for why in p.lost_kills().values()]
        for boss, r in p.loot.items():
            kills += 1
            got = r["items"]
            good += len(got) == DROPS[boss] and all(i in LOOT[boss] for i in got)
            if items is not None:
                missing |= {i for i in got if i not in items}
        placed = [r for r in p.gold if not r["summon"]]
        if label[0] == "A" and p.done and not placed:
            unread.append(f"run {label}: boss kills and no elite gold")
        summons += len(p.gold) - len(placed)
        golds += len(placed)
        gold_ok += sum(1 for r in placed if lo <= r["copper"] <= hi)
    detail = (f"{good}/{kills} kills with their drops from their lists, {gold_ok}/{golds} elite golds within "
              f"{lo}-{hi} copper, summon kills set aside {summons}, dropped ids seen {len(dropped)}, not installed "
              f"{len(missing)}")
    if items is None:
        detail += "; no installed item table"
    if not unread and not kills:
        detail += "; no kills"  # an empty population is no data, never a pass (Codex P2, #733)
    if not unread and not golds:
        detail += "; no elite gold"
    detail += "".join(f"; {u}" for u in unread)
    reached = [_reached(a, boss) for boss in BOSSES]
    detail += "".join(f"; {why}" for _, why in reached)
    if dropped or missing or good < kills or gold_ok < golds:
        return Gate("C8", "fail", detail)
    if unread or items is None or not kills or not golds or any(ok is None for ok, _ in reached):
        return Gate("C8", "no data", detail)
    return Gate("C8", "pass", detail)


def _part(gate: Gate):
    """A stimulus gate as a clause of a set gate."""
    return {"pass": True, "fail": False}.get(gate.verdict), f"{gate.name}: {gate.detail}"


def _evades(runs: list[_Parsed], unread: list[_Parsed], most: dict, stim: dict[str, Gate]):
    """C9: azil_evades is the run's (the gate audit's stonecore-3: her pull has ended by the evade's hook), so an evade
    fails in a run that never killed her too; a clean run without her kill is left out like any other late bar's. S9's
    and S8's own readings are clauses of it."""
    evaded = [p for p in runs if "azil" not in p.done and _m(p, "azil_evades") > 0]
    lost = _lost(runs, "azil")
    return [_reached(runs, "azil"), *lost, g.shown(
        g.every(_killed(runs, "azil") + evaded, lambda p: _m(p, "azil_evades") == 0,
                "no Azil evade in every run that killed her or saw one", len(unread) + len(lost)), most, "azil_evades"),
        _part(stim["C9-S9"]), _part(stim["C9-S8"])]


def _phase_3(runs: list[_Parsed], unread: list[_Parsed]):
    return _every_kill(runs, "azil", lambda p: _m(p, "azil_p3_melee_hits") >= 1,
                       "a melee hit on Azil after her landing, every kill", len(unread))


def _xp(runs: list[_Parsed]) -> Gate:
    """G10, S5's clear at 83: each judged member's five-member share 30-36% of level 83's XP; a member dead at a paying
    kill is reported, not judged. A run that is not a clear, a clear missing a member's line, or one with no judged
    member is no data unless a judged member already fails, and so is a share of five that cannot be read."""
    if len(runs) != 1:
        return Gate("G10", "no data", f"{len(runs)} S5 runs; the bar needs 1")
    p = runs[0]
    clear = p.cleared()
    if clear is None:
        return Gate("G10", "no data", f"S5: {p.clear_problem()}")
    if not clear:
        return Gate("G10", "no data", "S5's run is not a clear")
    lo, hi = XP_RANGE
    alive = [r for r in p.xp if r["dead_kills"] == 0]
    judged = [r for r in alive if r["gained5"] is not None]
    members = {r["member"] for r in p.xp}
    inside = sum(1 for r in judged if lo <= r["gained5"] <= hi)
    problems = [*p.xp_torn]
    for name, key in (("share of five", "gained5"), ("paying kills", "paying_kills")):
        unread = sum(1 for r in p.xp if r[key] is None)
        problems += [f"no {name} in {unread} of {len(p.xp)} lines"] if unread else []
    if members != XP_MEMBERS or len(p.xp) != len(members):
        problems.append(f"xp lines for {len(members & XP_MEMBERS)} of {len(XP_MEMBERS)} members ({len(p.xp)} lines)")
    if not judged:
        problems.append("no judged member")
    detail = (f"S5: {inside}/{len(judged)} judged members inside 30-36%, {len(p.xp) - len(alive)} skipped"
              + "".join(f"; {why}" for why in problems))
    if inside < len(judged):
        return Gate("G10", "fail", detail)
    return Gate("G10", "no data" if problems else "pass", detail)


def _watch(runs: list[_Parsed], stimuli: dict) -> Gate:
    """The watch lines (task9-prereg.md section 4, P1): reported, never pass or fail, and never moving another gate
    (PM, #733)."""
    read = [p for p in runs if "mech" not in p.bad and "reentry" not in p.bad]
    notes = []
    per_boss = Counter()
    for p in read:
        lines = Counter(r["boss"] for r in p.reentries)
        for boss in BOSSES:
            got = p.mech.get(f"reentries_{boss}")
            if got is None:
                continue
            per_boss[boss] += got
            if got > lines[boss]:
                notes.append(f"run {p.number}: reentries_{boss} {got} beyond its {lines[boss]} lines")
    moves = Counter(r["move"] for p in read for r in p.reentries)
    total = sum(per_boss.values())
    m4 = (f"M4 re-entries within {REENTRY_MS // 1000} s ({SAMPLE_MS} ms samples, so a shorter stay out is unseen): "
          + ("none seen at 200 ms" if not total else " ".join(f"{b} {n}" for b, n in per_boss.items() if n)
             + "; moves " + " ".join(f"{m} {n}" for m, n in moves.most_common())))
    bands = [p.mech["deadband_s"] for p in read if p.mech.get("deadband_s") is not None]
    n3 = (f"N3 dead band in front of Ozruk: max {max(bands):.1f} s, median {statistics.median(bands):.1f} s"
          if bands else "N3 dead band: no Ozruk kill read")
    m1 = f"M1 pulls on the knocked-back group: m1 {sum(len(p.m1) for p in runs if 'm1' not in p.bad)}"
    hooks = []
    for p in runs:
        got = stalls(p.run)
        if got is None:
            hooks.append(f"run {p.number}: no dc lines" + (f" ({p.run.no_dc_lines})" if p.run.no_dc_lines else ""))
        hooks += [f"run {p.number}: stall=hook{h}" for h in got or ()]
        hooks += [f"run {p.number}: a hook line that can't be read"] * _hook_lines(p.run)[1]
    hook = "hooks 76 and 77: " + ("every fired hook done" if not hooks else "; ".join(hooks))
    restarts, _ = _stim(stimuli, "restart")
    first = next((r for r in restarts or () if r["point"] == "corborus"), None)
    m5 = ("M5 first restart: " + (f"planned path {first['planned_path_yd']:.1f} yd, near Millhouse's first spot "
                                   f"{first['near_millhouse']}" if first and first["planned_path_yd"] is not None
                                   else "not read"))
    splash = f"azil before engage {sum(p.mech['azil_pre_engage_hits'] for p in runs if 'mech' not in p.bad)}"
    unread = [p for p in runs if "mech" in p.bad or "reentry" in p.bad]
    parts = [m4, n3, m1, hook, m5, splash] + notes
    if unread:
        parts.append(_named(unread, ("mech", "reentry")))
    return Gate("W", "report", "; ".join(parts))


def judge(set_84: list[Run], set_82: list[Run], clear_83: list[Run], stimuli: dict[str, list[str]],
          boot: Boot | tuple[Boot, ...] | None, ids: LoadIds, counts: dict[str, int] | None = None,
          items: frozenset[int] | None = None, named=()) -> list[Gate]:
    """Every gate, in ORDER. `counts` are the installed rows' sizes the dry runs printed (G1); `items` the loot ids
    the dojo realm's item_template holds (C8), None when not read. `named`: whole lines of the stimuli's instances,
    which only show that a counter counts."""
    a = [_Parsed.of(r, i) for i, r in enumerate(set_84, 1)]
    b = [_Parsed.of(r, i) for i, r in enumerate(set_82, 1)]
    c = [_Parsed.of(r, i) for i, r in enumerate(clear_83, 1)]
    stim = {gate.name: gate for gate in stimulus_gates(stimuli)}
    most = _seen(a + b + c, stimuli, named)

    def gates_of(a, b, c):
        return {
            "G1": g.load(boot, ids, counts, MAP, LABEL),
            "G2": _stricter(lambda r: g.clears("G2", r, SET_84, CLEARS_84, True), a),
            "G3": _stricter(lambda r: g.clears("G3", r, SET_82, CLEARS_82, True), b),
            "G4": _set_gate("G4", a, ("encounter", "fight"), _fight_length, True),
            "G5": g.ends(_stricter(lambda r: _set_gate("G5", r, ("record", "encounter", "mech"), _deaths, True), a), a,
                         "sc", BOSSES),
            "G6": _set_gate("G6", a, ("encounter", "fight"), _not_trivial),
            "G7": _stricter(lambda r: _set_gate("G7", r, ("encounter", "fight", "mech"),
                                                lambda read, unread: _mechanics(read, unread, most), True), a),
            "G8": stim["G8"], "G9": stim["G9"], "G10": _stricter(_xp, c), "G11": stim["G11"],
            "C1": _stricter(_millhouse, a), "C2": _intro_order(a), "C2b": stim["C2b"],
            "C3": _set_gate("C3", a, ("encounter", "fight", "door"), _walls, True),
            "C4": _stricter(lambda r: _followers(r, most), a),
            "C5": _stricter(lambda r: _set_gate("C5", r, ("encounter", "mech"), _summons, True), a),
            "C5b": stim["C5b"], "C6": _flat(a), "C7": stim["C7"], "C8": _loot(a, b, items),
            "C9": _stricter(lambda r: _set_gate("C9", r, ("encounter", "mech"),
                                                lambda read, unread: _evades(read, unread, most, stim), True), a),
            "C10": _stricter(lambda r: _set_gate("C10", r, ("encounter", "mech"), _phase_3, True), a),
            "W": _watch(a, stimuli),
        }
    gates = g.after_regroups(gates_of, (a, b, c), ENTRIES)
    return g.both_say([gates[n] for n in ORDER], a, LEAVES, _unproven)
