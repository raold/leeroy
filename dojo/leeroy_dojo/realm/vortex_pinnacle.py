"""The Vortex Pinnacle gate's judge: the bars registered on 2026-12-24 (vortex-pinnacle-plan.md "Dojo gate", addendum
entries 1-13), read as task9-prereg.md pins them (rules R1-R14, rulings P1-P11). Set A is ten dungeon-clear runs at 84
(G2, G4-G7, C3), set B five at 82 (G3); C1, C2, C5-C8 and C10 read both. S6's clear at 83 is G10, and S1-S5 and
S7-S10 are the stimuli (G8, G9, G11, C2, C3, C4, C9). Shared parts and field types: gates.py.

Inputs per set run: its dc_testruns.jsonl record, the Server.log lines written while it ran (mod-leeroy's `vp_` lines
and the dojo observer's), its DungeonClear.log span (gates.Run.dc_lines) and its Playerbots.log span (bot_lines,
reported only). A boss is ertan, altairus or asaad, the instance's encounter numbers 0-2; an island is a, b or c, which
the instance's own lines number 0-2. A member is its low GUID in every position line (R13).

    vp_encounter boss=<boss> event=engage|wipe|done ms=<count> alive=<count> deaths=<count>
    vp_slipstream trigger=<count> guid=<count> verdict=blocked|live
        before the teleport; it may repeat while a member stands in the box
    vp_catch island=0|1|2 via=box|hang guid=<count>
        after the teleport: the island the member lands on, not the one it fell from
    vp_catch_noisland, vp_relocate, vp_save refused: counted in the watch report
    dojo_vp_open instance=<count>
        one per run, at its first player in: it and the mech line bound the run's span
    dojo_vp_island guid=<count> island=a|b|c live=0|1 ms=<count>
        a member's grounded island at its first sample in the instance and at each change; live is the leg's state then,
        always 1 on a, which has no leg
    dojo_vp_port guid=<count> from=a|b|c|na box=a|b|c|na spot=arrival|a|l1|l2|other ms=<count>
        a teleport inside map 657: the last grounded island, the catch box holding the member then, where it goes
    dojo_vp_land guid=<count> spot=<spot> dist=<rate|na> ms=<count>
        the first sample after that teleport; na when none came within 5 s
    dojo_vp_back boss=<boss> guid=<count> ms=<count>
        a creature of a dead boss's group added to the world after that done
    dojo_vp_currents pull=<count1> result=kill|wipe carrying=<count> changed=<count>
        one per Altairus pull, 10 s after its end: the Air Currents holding 88244, and those with another GUID. A wipe
        that ends the run may have none
    dojo_vp_fight, dojo_vp_hit, dojo_vp_loot, dojo_vp_gold, dojo_vp_xp: the Stonecore's fields, a hit without dist
    dojo_vp_mech instance=<count> <every MECH field>
        exactly once per run, at its close. A kill field (KILL_FIELDS) is the kill pull's, na exactly in a run without
        that kill (R9), so a clear must stay open 5 s past Asaad's death: dungeon-clear's end hold has to cover map 657.
        alt_breath_casts and alt_breath_done: 88308 started, and finished (his death cuts one short).
        ert_edge_held: members' 86299 while Ertan holds 86310; ert_edge_avoidable: while he does not.
        asa_stars: 52019 summoned. trash_due_<boss>: of the group's dead at the done, those due back within a day, or
        with no saved respawn, 5 s after it. trash_dead_end, trash_due_end: the same two over every dead boss's group at
        the run's close. Both due counts also take in a creature dead at its boss's done that stands again or is missing
        by then
    dojo_vp_end boss=<boss> pull=<count1> result=kill|wipe|reset|lost|unknown ms=<count> hp_pct=<rate|na>
                alive=<count|na>
        one per pull, at its end. In a set's run it is for a reader; in a stimulus it is half of a pull (below)

dungeon-clear's line for a member TeleportParty moved, in DungeonClear.log:
`VortexPinnacle <dash> hook <n> fallback: trigger=<count> guid=<count> reason=<word>`.

Stimuli: `dojo_vp_stim name=<stimulus> ...` (STIM) and `dojo_vp_step name=<stimulus> step=<word> result=ok|timeout`; a
timed-out step leaves its stimulus's gates no data unless another part of them fails (R11). A stimulus whose setup
finished always writes its line, na for what never happened, and that na fails. A pull without its end line is unknown,
and leaves the gates no data as a timed-out step does: in a stimulus's lines each engage is paired with the next
dojo_vp_end of its boss, before he is pulled again. An end line that says unknown, one without a pull before it, or no
pull at all does the same, and so does one whose own number is neither 1, a new instance's first, nor one more than its
boss's last: a pull was lost whole. A field that is printed and never judged (STIM_APART) is read on its own: one that
can't be read takes a pass away, and hides nothing that its line fails. Four stimuli need words:
wipe        by: who killed the fixture, the stimulus's own blow or a boss who was quicker; na when he left before
            anybody died. It is printed and never judged
restart     relocated_dist is the farthest a misplaced member stood from the relocation's arrival, 5 s after the entry;
            na when one never came there or none was misplaced. late_dead: creatures of the dead boss's group that the
            stimulus killed after the done, before the restart; late_due: of those, the ones due back, read 5 s after
            the death. trash_dead and trash_alive are counted after that
followers   first_ports and first_moves count the fixture too, members and on_b the bots alone. A repeated S7 brings its
            own lines only: two attempts in one log read as a leg live before it turned somebody away
box         the instance's vp_catch lines of a placement come before its line; in_call says whether the forged
            trigger's call had caught the member when it returned, na for a poll; void_ms stops at the catch

The judge reads a run's lines in order and works out which legs are open from the done lines it has passed; it never
asks the instance's own rule whether a leg was live (R14). In an "n of 10" bar a run without a reading counts as not
clean: the bar passes when it is met anyway, and is no data when reading that run could decide it. Fail closed: a set of
the wrong size, a missing or malformed line, a population too small or a zero that nothing could have broken makes a
gate "no data", never a pass, and a known fail beats no data (R1). A run is left out of a bar as one that never killed a
boss only by a done mask that nothing contradicts, and only if dungeon-clear's record says so as well (PM, 2026-12-30);
G5's pass needs each run's own lines to agree (gates.ends).
Verdicts carry ids and counts only, never a log line's text or a bot's name.

G1 also fails on another dungeon's boot error that holds one of SPAWN_GROUPS' numbers, a spawn id for example: read the
line it counts."""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass, field, replace

from . import gates as g
from .gates import Boot, Gate, LoadIds, Malformed, Run

MAP = 657
LABEL = "the Vortex Pinnacle"
BOSSES = ("ertan", "altairus", "asaad")  # the instance's encounter numbers 0-2 (VortexPinnacle.h, DATA_*)
ISLANDS = ("a", "b", "c")

# The bars that leave a run out of a boss's fight, and whose (g.both_say).
LEAVES = {**dict.fromkeys(("G4", "G5", "G6", "G7", "C5", "C6", "C7"), BOSSES), "C8": ("altairus",)}
ORDER = tuple(f"G{i}" for i in range(1, 12)) + tuple(f"C{i}" for i in range(1, 11)) + ("W",)
STIM_GATES = ("G8", "G9", "G11", "C2", "C3", "C4", "C9")

SET_84, CLEARS_84 = 10, 9
SET_82, CLEARS_82 = 5, 3
CLEAR_LIMIT_S = 3000
ALL_DONE = 0b111
WINDOWS_MS = {"ertan": (95000, 230000), "altairus": (100000, 250000), "asaad": (125000, 300000)}
MIN_KILL_MS = 30000
WIPES_MAX = 2
TOUGH_NEED = 2
ROW_NEED = 8  # G7's and C3's "in >= 8/10"
CROSSED_NEED = 9  # C10: set A's runs with a crossing on each leg (P5)
FALLBACK_RUNS = 1  # C10: runs of the fifteen that may have a named fallback (P5)
REACHED_NEED = 9  # C1, C5-C8: set A's runs that must have got as far as the bar reads (entry 10, E)
PARTY_SIZE = 5
XP_LEVEL = 83
XP_NEEDED = 1738600  # level 83's XP
XP_RANGE = (521580, 625896)  # 30-36% of it
XP_MEMBERS = frozenset(range(1, PARTY_SIZE + 1))

BACK_MS = 40000  # G8
SPOT_YD = 5.0  # G8's home, and every landing
SUPREMACY_MS = 20000  # S3: the wipe at least 20 s into the pull
QUICK_KILL_MS = 60000  # G9 (P2)
VOID_MS = 5000  # C2
BOX_CATCH_MS = 5000  # C2's S10
GALE_CATCH_MS, GALE_SPOTS = 10000, 5  # C3's S8 (P4)
FOLLOW_MEMBERS, FOLLOW_MS, FOLLOW_TRIGGER = 4, 30000, 30004  # C9 (S7)

# The legs: the boss whose death opens each island and each slipstream, each slipstream's island, and each island's spot
OPENED_BY = {"a": None, "b": "ertan", "c": "altairus"}
SLIPSTREAMS = {30004: ("ertan", "b"), 30007: ("ertan", "b"), 30005: ("altairus", "c"), 30008: ("altairus", "c"),
               30006: ("asaad", "a")}
SLIP_SPOT = {30004: "l1", 30007: "l1", 30005: "l2", 30008: "l2", 30006: "arrival"}
CATCH_SPOT = {"a": "a", "b": "l1", "c": "l2"}
BOX_ISLAND = {6477: "a", 6652: "b", 6663: "c"}  # S10's three catch boxes
RESTART_LEG = {"ertan": 30004, "altairus": 30005}  # S5
REENTRY_TRIGGER = 30008  # S9
SPAWN_GROUPS = frozenset((65701, 65702, 65703))  # G1: the bosses' trash groups (dungeons.json, spawn_groups)

# C6: Task 3's batch on main (modules/mod-leeroy/tools/level90_items/vortex_pinnacle.json), pinned by the tests
LOOT = {"ertan": (55830, 55831, 55832, 55833, 55834), "altairus": (55835, 55838, 55839, 55840, 55841),
        "asaad": (55842, 55844, 55846, 55847, 55848, 55849, 55850, 55851, 55853)}
DROPS = {"ertan": 1, "altairus": 1, "asaad": 2}
DROPPED = (52078, 52506, 63040, 65660, 71635, 71715)
GOLD_RANGE = (1673, 11712)
# C6's band holds the placed elites that pay; the others (Lurking Tempest 45704, Howling Gale 45572) pay nothing
PAYERS = (45477, 45912, 45915, 45917, 45919, 45922, 45924, 45926, 45928, 45930, 45935)
STAR_DUE_MS = 12000  # C5: Asaad's first Skyfall Star comes 10 s into his pull

# G9: each boss's list, an entry of two being either one (P1, P2)
PLAYER_AURAS = {"ertan": ((86292,),), "altairus": ((88282, 88286), (88350,)), "asaad": ((87474,),)}
# The spells dojo_vp_hit writes, by the id that deals the damage: Storm's Edge (86299, which G7 counts, is the member's
# own cast before it), the Cyclone Shield, Lightning Blast, Chilling Breath, the Supremacy
HIT_SPELLS = {86309: "ertan", 86292: "ertan", 88357: "altairus", 88308: "altairus", 87553: "asaad"}
# The lines that tell how far a run got, and the fields that say so (gates.torn).
LINES = {"vp_encounter": "boss event ms", "dojo_vp_fight": "boss pull result ms", "dojo_vp_end": "boss pull result ms",
         "dojo_vp_loot": "boss credit", "dojo_vp_back": "boss guid", "dojo_vp_currents": "pull result carrying",
         "dojo_vp_gold": "entry summon", "dojo_vp_hit": "spell src ms"}
# The bosses' entries: a line with one of them tells of him. No other mob stands here: the hits of the summons that only
# his fight has tell of him by their spell (NO_PROOF in tests/test_judge_traces.py). The Air Currents' line is of
# Altairus's pulls.
ENTRIES = {"ertan": 43878, "altairus": 43873, "asaad": 43875}
MET = {entry: boss for boss, entry in ENTRIES.items()}
OWN_LINES = {"altairus": "dojo_vp_currents"}

ROLES = ("tank", "healer", "dps")
STEP = re.compile(r"[a-z0-9][a-z0-9_-]*")
FALLBACK = re.compile(r"\bVortexPinnacle \S+ hook \d+ fallback:(.*)")
FALLBACK_FIELDS = re.compile(r"\s+trigger=(\d+) guid=(\d+) reason=[a-z][a-z0-9_-]*\s*")

# The span's boundaries: runs.py pairs each span with its dc record by instance, which the judge never reads
OPEN_TAG, OPEN = "dojo_vp_open", {"instance": "count"}
ENCOUNTER_TAG = "vp_encounter"
ENCOUNTER = {"boss": "boss", "event": ("engage", "wipe", "done"), "ms": "count", "alive": "count", "deaths": "count"}
FIGHT_TAG, FIGHT = "dojo_vp_fight", {"boss": "boss", "pull": "count1", "result": ("kill", "wipe"), "ms": "count",
                                     "tank_loss_pct_s": "rate"}
END_TAG, END = "dojo_vp_end", {"boss": "boss", "pull": "count1", "result": ("kill", "wipe", "reset", "lost", "unknown"),
                               "ms": "count", "hp_pct": "rate|na", "alive": "count|na"}
SLIP_TAG, SLIP = "vp_slipstream", {"trigger": "count", "guid": "count", "verdict": ("blocked", "live")}
CATCH_TAG, CATCH = "vp_catch", {"island": ("0", "1", "2"), "via": ("box", "hang"), "guid": "count"}
ISLAND_TAG, ISLAND = "dojo_vp_island", {"guid": "count", "island": ISLANDS, "live": "flag", "ms": "count"}
SPOTS = ("arrival", "a", "l1", "l2", "other")
PORT_TAG, PORT = "dojo_vp_port", {"guid": "count", "from": ISLANDS + ("na",), "box": ISLANDS + ("na",), "spot": SPOTS,
                                  "ms": "count"}
LAND_TAG, LAND = "dojo_vp_land", {"guid": "count", "spot": SPOTS, "dist": "rate|na", "ms": "count"}
BACK_TAG, BACK = "dojo_vp_back", {"boss": "boss", "guid": "count", "ms": "count"}
CURRENTS_TAG, CURRENTS = "dojo_vp_currents", {"pull": "count1", "result": ("kill", "wipe"), "carrying": "count",
                                              "changed": "count"}
HIT_TAG, HIT = "dojo_vp_hit", {"spell": "count", "victim": "count1", "role": ROLES, "src": "count", "ms": "count",
                               "pct": "rate"}
LOOT_TAG, LOOT_LINE = "dojo_vp_loot", {"boss": "boss", "items": "ids", "credit": "count"}
GOLD_TAG, GOLD = "dojo_vp_gold", {"entry": "count", "summon": "flag", "copper": "count", "items": "ids"}
XP_TAG, XP = "dojo_vp_xp", {"member": "count1", "level": "count", "gained": "count", "gained5": "count",
                            "dead_kills": "count", "paying_kills": "count"}
# Read each on its own: one that cannot be read takes a pass away, and hides nothing that its line fails.
XP_APART = ("member", "gained5", "paying_kills")
MECH_TAG = "dojo_vp_mech"

RUN_FIELDS = (("done_mask", "count"), ("gale_casts", "count"), ("gale_hits", "count"), ("gale_quiets", "count"),
              ("void_ms_max", "count"), ("trash_dead_end", "count"), ("trash_due_end", "count"))
KILL_FIELDS = {
    "ertan": ("ert_visuals", "ert_auras", "ert_checks", "ert_edge_avoidable", "ert_edge_held", "ert_vortex_hits",
              "summoned_ertan", "summons_alive_5s_ertan", "trash_dead_ertan", "trash_due_ertan"),
    "altairus": ("alt_safe_10s", "alt_breaths", "alt_breath_casts", "alt_breath_done", "alt_winds", "alt_blast_hits",
                 "alt_breath_others", "summoned_altairus", "summons_alive_5s_altairus", "trash_dead_altairus",
                 "trash_due_altairus"),
    "asaad": ("asa_fields", "asa_supremacies", "asa_supremacy_hits", "asa_stars", "summoned_asaad",
              "summons_alive_5s_asaad", "trash_dead_asaad", "trash_due_asaad")}
MECH = {name: kind for name, kind in RUN_FIELDS} | {
    name: ("flag|na" if name == "alt_safe_10s" else "count|na") for names in KILL_FIELDS.values() for name in names}
# Row F, the floors under each boss's G7 row (R7), the casts that do the damage among them, and C5's own
FLOORS = {"ertan": {"ert_visuals": 1, "ert_auras": 1, "ert_checks": 1, "ert_edge_held": 1, "summoned_ertan": 8},
          "altairus": {"alt_safe_10s": 1, "alt_breaths": 1, "alt_breath_casts": 1, "alt_winds": 1,
                       "summoned_altairus": 1},
          "asaad": {"asa_fields": 1, "asa_supremacies": 1, "summoned_asaad": 1}}
SET_FLOORS = {"altairus": ("alt_breath_done",)}  # met once over the set: a kill's only breath may be cut short
# The hit of a finished one shows that the hit hook writes at all: owed by every kill with one, and by the set once. An
# immune target or a miss leaves a sound kill without it, and unread.
BREATH = 88308
SUMMON_FLOORS = {"ertan": {"summoned_ertan": 8}, "altairus": {"summoned_altairus": 1},
                 "asaad": {"summoned_asaad": 1, "asa_stars": 1}}
CLAUSES = {"ertan": ("ert_edge_avoidable", "ert_vortex_hits"), "altairus": ("alt_blast_hits", "alt_breath_others"),
           "asaad": ("asa_supremacy_hits",)}
ROW_LABEL = {"ertan": "nobody hit by an avoidable Storm's Edge or by a vortex",
             "altairus": "nobody hit by Lightning Blast 88357, nobody by another member's Chilling Breath",
             "asaad": "nobody hit by Supremacy of the Storm 87553"}

STIM_TAG, STEP_TAG = "dojo_vp_stim", "dojo_vp_step"
STIM = {
    "wipe": {"boss": "boss", "by": ("blow", "boss", "na"), "into_ms": "count", "in_supremacy": "flag|na",
             "supremacy_hits": "count|na", "back_ms": "count|na", "back_dist": "rate|na", "attackable": "flag",
             "forced": "flag", "killed": "flag", "summon_alive_before_max": "count", "alive_max": "count"},
    "quickkill": {"boss": "boss", "kill_ms": "count", "forced": "flag", "held": "ids", "auras_left": "ids"},
    "restart": {"point": tuple(RESTART_LEG), "trigger": "count", "landed": ISLANDS + ("na",), "dist": "rate|na",
                "misplaced": "count", "relocated": "count", "relocated_dist": "rate|na", "trash_dead": "count",
                "trash_alive": "count", "trash_up": "count", "late_dead": "count", "late_due": "count"},
    "followers": {"members": "count", "box_bots": "count", "first_ports": "count", "first_moves": "count",
                  "on_b": "count", "last_ms": "count|na"},
    "gale": {"spot": "count1", "phase": ("quiet", "weak", "strong"), "hit": "flag", "over_void": "flag",
             "caught_ms": "count|na", "island": ISLANDS + ("na",), "dist": "rate|na"},
    "reentry": {"members": "count", "on_c": "count", "killed": "flag", "manual": "flag"},
    "box": {"trigger": "count", "path": ("client", "poll"), "guid": "count", "in_box": "flag", "handled": "flag",
            "live": "flag", "in_call": "flag|na", "caught_ms": "count|na", "void_ms": "count",
            "island": ISLANDS + ("na",), "dist": "rate|na"},
}
STIM_APART = {"wipe": ("by", "forced"), "quickkill": ("forced",), "gale": ("phase",)}  # printed, never judged


def _slips(lines) -> list[dict]:
    out = g.rows(lines, SLIP_TAG, SLIP)
    if any(r["trigger"] not in SLIPSTREAMS for r in out):
        raise Malformed("a slipstream line for a trigger that is none of the five")
    return out


def _fallbacks(dc_lines) -> list[tuple[int, int]]:
    """(guid, trigger) of every fallback line; one out of contract is malformed."""
    out = []
    for line in dc_lines:
        m = FALLBACK.search(line)
        if not m:
            continue
        fields = FALLBACK_FIELDS.fullmatch(m.group(1))
        if not fields or int(fields.group(1)) not in SLIPSTREAMS:
            raise Malformed("a bad fallback line in the dungeon-clear log")
        out.append((int(fields.group(2)), int(fields.group(1))))
    return out


def _landed(r: dict, island: str) -> bool:
    return r["island"] == island and _within(r["dist"], SPOT_YD)


# -- the stimuli -------------------------------------------------------------------------------------------------------

def _steps(lines, name: str) -> list[tuple[str, str]]:
    """The stimulus's (step, result) lines in order; one of another stimulus or out of contract is malformed."""
    out = []
    for fields in g.raw(lines, STEP_TAG):
        if fields.get("name") != name:
            raise Malformed(f"stimulus {name}: a step line of another stimulus")
        step, result = fields.get("step", ""), fields.get("result", "")
        if not STEP.fullmatch(step) or result not in ("ok", "timeout"):
            raise Malformed(f"stimulus {name}: a bad step line")
        out.append((step, result))
    return out


def _stim(stimuli: dict, name: str) -> tuple[list[dict] | None, str]:
    """Every line given for one stimulus, typed; a line the contract refuses makes the whole stimulus no data, but for
    its printed fields: one that can't be read is None, and _printed's to tell."""
    def typed(fields):
        row = {}
        for k, kind in STIM[name].items():
            try:
                row |= g.typed(fields, {k: kind}, f"stimulus {name}", BOSSES)
            except Malformed:
                if k not in STIM_APART.get(name, ()):
                    raise
                row[k] = None
        return row
    try:
        out = []
        for fields in g.raw(stimuli.get(name, []), STIM_TAG):
            if fields.get("name") != name:
                raise Malformed(f"stimulus {name}: a line of another stimulus")
            row = typed(fields)
            if name == "wipe" and any((row[k] is None) != (row["boss"] != "asaad")
                                      for k in ("in_supremacy", "supremacy_hits")):
                raise Malformed("stimulus wipe: the Supremacy is read at Asaad's wipe only")
            if name == "restart" and row["trigger"] != RESTART_LEG[row["point"]]:
                raise Malformed("stimulus restart: not the leg's trigger")
            if name == "box" and row["trigger"] not in BOX_ISLAND:
                raise Malformed("stimulus box: a box that is none of the three")
            if name == "box" and (row["in_call"] is None) != (row["path"] == "poll"):
                raise Malformed("stimulus box: only a forged trigger has a call to catch in")
            out.append(row)
        if name == "gale" and (len({r["spot"] for r in out}) != len(out) or any(r["spot"] > GALE_SPOTS for r in out)):
            raise Malformed(f"stimulus gale: a spot twice, or past the {GALE_SPOTS} allowed")
    except Malformed as e:
        return None, str(e)
    return (out, "") if out else (None, f"no {name} stimulus")


def _each(rows: list[dict] | None, why: str, ok, label: str):
    if not rows:
        return None, why
    good = sum(1 for r in rows if ok(r))
    return good == len(rows), f"{label} in {good}/{len(rows)}"


def _floored(part, met: bool, why: str):
    """R7: below its floor a clean reading reads nothing; one that breaks its bar fails."""
    ok, detail = part
    return (None, f"{detail}; {why}") if ok and not met else part


def _within(value, most) -> bool:
    """A reading that never came, na, is over its bar."""
    return value is not None and value <= most


def _forced(rows: list[dict] | None) -> str:
    """Printed, never judged: the bosses the fixture had to pull itself."""
    names = [r["boss"] for r in rows or () if r["forced"]]
    return f"; forced pulls: {', '.join(names)}" if names else ""


def _wiped_by(rows: list[dict] | None) -> str:
    """Printed, never judged: whose blow each wipe was."""
    return "; wiped by: " + ", ".join(f"{r['boss']} {r['by'] or 'unread'}" for r in rows) if rows else ""


def _blocked(lines) -> set[int]:
    """The slipstreams that turned a member away in a stimulus."""
    return {s["trigger"] for s in _slips(lines) if s["verdict"] == "blocked"}


def _noted(gate: Gate, notes: list[str]) -> Gate:
    """What a stimulus's log leaves unread names itself, and leaves a gate that would pass no data; a fail stays one."""
    if not notes:
        return gate
    return Gate(gate.name, "fail" if gate.verdict == "fail" else "no data", f"{gate.detail}; " + "; ".join(notes))


def _printed(gate: Gate, stimuli: dict, name: str) -> Gate:
    """The printed fields that can't be read."""
    rows = _stim(stimuli, name)[0] or ()
    return _noted(gate, [f"{name}: {k} can't be read" for k in STIM_APART.get(name, ())
                         if any(r[k] is None for r in rows)])


def _stepped(gate: Gate, stimuli: dict, name: str) -> Gate:
    """R11: the steps that timed out."""
    try:
        return _noted(gate, [f"{name} step {step}: timeout" for step, result in _steps(stimuli.get(name, []), name)
                             if result == "timeout"])
    except Malformed as e:
        return _noted(gate, [str(e)])


def _pulls(lines) -> tuple[int, list[str]]:
    """How many pulls a stimulus's lines show, and which of them no end line tells of. Paired in their order, never
    counted: a pull's end line is the next of its boss, before he is pulled again. A boss's pulls are numbered over all
    the lines, which may be several spans'."""
    number, last, inside, notes = Counter(), Counter(), set(), []

    def open_end(boss):
        notes.append(f"{boss}'s pull {number[boss]} has no end line")
    for line in lines:
        for r in g.rows([line], ENCOUNTER_TAG, ENCOUNTER, BOSSES):
            if r["event"] == "engage":
                if r["boss"] in inside:
                    open_end(r["boss"])
                number[r["boss"]] += 1
                inside.add(r["boss"])
        for r in g.rows([line], END_TAG, END, BOSSES):
            if r["boss"] not in inside:
                notes.append(f"an end line of {r['boss']}'s without a pull")
            elif r["result"] == "unknown":
                notes.append(f"the end line of {r['boss']}'s pull {number[r['boss']]} says unknown")
            if r["pull"] not in (1, last[r["boss"]] + 1):
                before = f"pull {last[r['boss']]}" if last[r["boss"]] else "none"
                notes.append(f"{r['boss']}'s pull {r['pull']} comes after {before}")
            last[r["boss"]] = r["pull"]
            inside.discard(r["boss"])
    for boss in BOSSES:
        if boss in inside:
            open_end(boss)
    return number.total(), notes


def _ended(gate: Gate, stimuli: dict, *names: str) -> Gate:
    """A pull without its end line is unknown, never a pass; so is a gate none of whose stimuli shows a pull."""
    seen, notes = 0, []
    for name in names:
        try:
            pulls, unknown = _pulls(stimuli.get(name, []))
        except Malformed as e:
            notes.append(f"{name}: {e}")
        else:
            seen += pulls
            notes += [f"{name}: {note}" for note in unknown]
    return _noted(gate, notes if seen or notes else [f"{names[0]}: no pull in its lines"])


def _g8(stimuli: dict) -> Gate:
    """S1-S3: home within 40 s, attackable, then a kill; one copy, never two (each summon's alive_before and every
    sample's count) and never none. S3 reads only a wipe 20 s in, inside a Supremacy of the Storm; its floor is one that
    hit somebody. A boss who never came home or didn't die is at fault himself, so there S3 reads any wipe."""
    rows, why = _stim(stimuli, "wipe")
    parts = []
    for number, boss in enumerate(BOSSES, 1):
        mine = [r for r in rows or () if r["boss"] == boss]
        missing = why or f"no S{number} wipe"
        if boss == "asaad" and mine:
            mine = [r for r in mine if r["back_ms"] is None or not r["killed"]
                    or r["in_supremacy"] == 1 and r["into_ms"] >= SUPREMACY_MS]
            missing = f"no S{number} wipe {SUPREMACY_MS // 1000} s in, inside a Supremacy of the Storm"
        part = _each(mine, missing,
                     lambda r: _within(r["back_ms"], BACK_MS) and _within(r["back_dist"], SPOT_YD)
                     and r["attackable"] == 1 and r["killed"] == 1 and r["summon_alive_before_max"] == 0
                     and r["alive_max"] == 1,
                     f"S{number}: home in {BACK_MS // 1000} s within {SPOT_YD:g} yd, attackable, a kill, always one "
                     "copy")
        parts.append(_floored(part, boss != "asaad" or any(r["supremacy_hits"] for r in mine),
                              "the Supremacy of the Storm hit nobody"))
    got = g.gate("G8", parts, fail_first=True)
    return Gate(got.name, got.verdict, got.detail + _wiped_by(rows) + _forced(rows))


def _g9(stimuli: dict) -> Gate:
    """S4: one kill of each boss on a tick the fixture holds every entry of the boss's list, within 60 s; one second
    later none of the list is left. An aura left fails whatever else is missing."""
    rows, why = _stim(stimuli, "quickkill")
    if rows is None:
        return Gate("G9", "no data", why)

    def left(r):
        return sum(1 for entry in PLAYER_AURAS[r["boss"]] for aura in entry if aura in r["auras_left"])

    def reads(r):
        return r["kill_ms"] <= QUICK_KILL_MS and all(any(aura in r["held"] for aura in entry)
                                                     for entry in PLAYER_AURAS[r["boss"]])
    good = [r for r in rows if reads(r)]
    detail = (f"{len(good)} of {len(rows)} kills within {QUICK_KILL_MS // 1000} s with the whole list held: "
              + ", ".join(f"{r['boss']} {r['kill_ms'] / 1000:.1f} s, {left(r)} left" for r in rows) + _forced(rows))
    if any(left(r) for r in rows):
        return Gate("G9", "fail", detail)
    if sorted(r["boss"] for r in good) != sorted(BOSSES) or len(rows) != len(BOSSES):
        return Gate("G9", "no data", f"S4 needs one such kill of each boss, {len(BOSSES)} in all; {detail}")
    return Gate("G9", "pass", detail)


def _g11(stimuli: dict) -> Gate:
    """S5: after each restart the leg's trigger reads live and lands the fixture on its island; every misplaced member
    is relocated and stands at the arrival; none of the dead boss's trash stands again. The floors: some of that trash
    had died and some had not (only the living could stand again), and after Ertan's restart a member stood on C, whose
    leg is shut."""
    rows, why = _stim(stimuli, "restart")
    try:
        slips, slips_why = _slips(stimuli.get("restart", [])), ""
    except Malformed as e:
        slips, slips_why = [], str(e)
    floors = (("trash_dead", tuple(RESTART_LEG)), ("trash_alive", tuple(RESTART_LEG)), ("misplaced", ("ertan",)))
    parts = []
    for point, trigger in RESTART_LEG.items():
        mine = [r for r in rows or () if r["point"] == point]
        island = SLIPSTREAMS[trigger][1]
        said = [s["verdict"] for s in slips if s["trigger"] == trigger]
        parts.append((None, slips_why or f"no slipstream line for {trigger}") if not said else
                     ("live" in said, f"{trigger} live {said.count('live')} of {len(said)}"))
        short = [name for name, points in floors if point in points and any(r[name] < 1 for r in mine)]
        parts.append(_floored(
            _each(mine, why or f"no restart after {point}",
                  lambda r, i=island: _landed({"island": r["landed"], "dist": r["dist"]}, i)
                  and r["relocated"] == r["misplaced"] and r["trash_up"] == 0
                  and (not r["misplaced"] or _within(r["relocated_dist"], SPOT_YD)),
                  f"after {point}: landed on {island} within {SPOT_YD:g} yd, every misplaced member at the arrival, no "
                  "trash back"),
            not short, f"{', '.join(short)} below its floor"))
    return g.gate("G11", parts, fail_first=True)


def _placements(lines) -> list[list[dict]]:
    """The instance's catches of each box line's placement: its vp_catch lines since the box line before."""
    out, since = [], []
    for line in lines:
        since += g.rows([line], CATCH_TAG, CATCH)
        if g.raw([line], STIM_TAG):
            out.append(since)
            since = []
    return out


def _s10(stimuli: dict) -> Gate:
    """C2's S10: each of the six placements caught to its box's island within 5 s, by its own path: one via=box line for
    its member and no other, and a client's inside the forged trigger's own call. The hang rule and the poll reach the
    same spot in time, so only those tell a broken box or script. A placement counts only with the member in the box
    on a live leg, a poll's only when no script handled a trigger; a client's trigger its script did not handle fails.
    The void bar holds here too, and this is its floor: one placement the observer's own reading saw over the void."""
    rows, why = _stim(stimuli, "box")
    try:
        said = _placements(stimuli.get("box", []))
    except Malformed as e:
        rows, why, said = None, str(e), []

    def own_path(r, catches, island):
        mine = [(c["island"], c["via"]) for c in catches if c["guid"] == r["guid"]]
        return mine == [(str(ISLANDS.index(island)), "box")] and r["in_call"] != 0
    parts = []
    for trigger, island in BOX_ISLAND.items():
        for path in ("client", "poll"):
            mine = [(r, catches) for r, catches in zip(rows or (), said) if (r["trigger"], r["path"]) == (trigger, path)
                    and r["live"] == 1 and r["in_box"] == 1 and (path == "client" or not r["handled"])]
            parts.append(_each(mine, why or f"S10: no {path} placement in {trigger} to read",
                               lambda pair, i=island: pair[0]["handled"] == int(pair[0]["path"] == "client")
                               and own_path(*pair, i) and _within(pair[0]["caught_ms"], BOX_CATCH_MS)
                               and _landed(pair[0], i),
                               f"S10 {trigger} {path}: caught to {island} by its own path"))
    over = [r["void_ms"] for r in rows or () if r["void_ms"] > 0]
    longest = max(over, default=0)
    parts.append((False if longest > VOID_MS else True if over else None,
                  f"{len(over)} placements seen over the void (needs 1), the longest {longest / 1000:.1f} s"))
    return g.gate("C2", parts, fail_first=True)


def _s8(stimuli: dict) -> Gate:
    """C3's S8: a bot a gale hit and that is over the void is caught to L1 within 10 s (P4). A hit in the quiet phase
    counts too, and is printed: quieting should have stopped it."""
    rows, why = _stim(stimuli, "gale")
    hits = [r for r in rows or () if r["hit"] == 1]
    ok, detail = _each([r for r in hits if r["over_void"] == 1], why or "S8: no bot hit by a gale and over the void",
                       lambda r: _within(r["caught_ms"], GALE_CATCH_MS) and _landed(r, "b"),
                       f"S8: caught to L1 within {GALE_CATCH_MS // 1000} s")
    quiet = sum(1 for r in hits if r["phase"] == "quiet")
    if rows:
        detail += f"; {len(rows)} spots tried, {quiet} hits in the quiet phase"
    return g.gate("C3", [(ok, detail)])


def _c4(stimuli: dict) -> Gate:
    """S9: after the wipe every member's own 30008 reads live, all stand on C, no fallback, then Asaad dies with no
    manual command."""
    rows, why = _stim(stimuli, "reentry")
    if rows:
        rows = [r for r in rows if r["members"] == PARTY_SIZE]
        why = f"no S9 with a party of {PARTY_SIZE}"
    parts = [_each(rows, why, lambda r: r["on_c"] == r["members"] and r["killed"] == 1 and r["manual"] == 0,
                   "S9: every member on C, a kill, no manual command")]
    lines = stimuli.get("reentry", [])
    try:
        wiped = next((i for i, line in enumerate(lines) if ("wipe", "ok") in _steps([line], "reentry")), None)
        if wiped is None or not rows:
            parts.append((None, "S9: no wipe step" if wiped is None else "S9: nobody's slipstreams to count"))
        else:
            through = {s["guid"] for s in _slips(lines[wiped + 1:])
                       if s["trigger"] == REENTRY_TRIGGER and s["verdict"] == "live"}
            parts.append((len(through) >= PARTY_SIZE,
                          f"{len(through)} members through {REENTRY_TRIGGER} live after the wipe (needs {PARTY_SIZE})"))
    except Malformed as e:
        parts.append((None, str(e)))
    dc = stimuli.get("reentry-dc")
    try:
        moved = _fallbacks(dc or ())
        parts.append((not moved, f"{len(moved)} fallbacks") if dc else (None, "S9: no dungeon-clear lines"))
    except Malformed as e:
        parts.append((None, str(e)))
    return g.gate("C4", parts, fail_first=True)


def _c9(stimuli: dict) -> Gate:
    """S7: nobody ports or changes island on the first try; after Ertan's death all four bots on B within 30 s. The
    floors: one bot that stood in the box (P6), and the slipstream turning someone away, so that a try was made. Live
    before it did, the leg was open while Ertan lived: a fail."""
    rows, why = _stim(stimuli, "followers")
    if rows:
        rows = [r for r in rows if r["members"] == FOLLOW_MEMBERS]
        why = f"no S7 with {FOLLOW_MEMBERS} bots"
    try:
        said = [s["verdict"] for s in _slips(stimuli.get("followers", [])) if s["trigger"] == FOLLOW_TRIGGER]
        tried, tried_why = "blocked" in said, f"{FOLLOW_TRIGGER} blocked nobody"
    except Malformed as e:
        said, tried, tried_why = [], False, str(e)
    early = tried and "live" in said[:len(said) - said[::-1].index("blocked")]
    ok, detail = _floored(
        _each(rows, why, lambda r: r["first_ports"] == 0 and r["first_moves"] == 0 and r["on_b"] == r["members"]
              and _within(r["last_ms"], FOLLOW_MS),
              f"S7: nobody moved on the first try, then every bot on B within {FOLLOW_MS // 1000} s"),
        all(r["box_bots"] >= 1 for r in rows or ()), "nobody stood in the box")
    ok, detail = _floored((ok, detail), tried, tried_why)
    parts = [(ok, detail + "".join(f"; {r['box_bots']} bots in the box" for r in rows or ()))]
    if early:
        parts.append((False, f"{FOLLOW_TRIGGER} live before it turned somebody away"))
    return g.gate("C9", parts, fail_first=True)


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    """The stimulus runner's verdicts, in STIM_GATES' order, from the stimuli's lines alone; C2 and C3 are their S10 and
    S8 halves."""
    gates = [(_stepped(_printed(judged(stimuli), stimuli, name), stimuli, name), name) for judged, name in (
        (_g8, "wipe"), (_g9, "quickkill"), (_g11, "restart"), (_s10, "box"), (_s8, "gale"), (_c4, "reentry"),
        (_c9, "followers"))]
    # S5's bosses are pulled in its prep, before the worldserver restarts
    return [_ended(gate, stimuli, *(("restart-prep", name) if name == "restart" else (name,))) for gate, name in gates]


# -- the sets ----------------------------------------------------------------------------------------------------------

@dataclass
class _Walk:
    """What one ordered pass over a run's lines saw (R14). Each reason leaves its reading unread; a fail already seen
    stands beside it."""
    bad: list[str] = field(default_factory=list)  # malformed position lines: every reading below is unread
    seen: dict[str, set[int]] = field(default_factory=lambda: {i: set() for i in ISLANDS})  # island -> its members
    early: list[str] = field(default_factory=list)  # C1: islands stood on before their boss's done
    disagree: list[str] = field(default_factory=list)  # C1: a leg the line calls shut after its boss's done
    caught: Counter = field(default_factory=Counter)  # (island landed on, way)
    off: int = 0  # C2: catches off their island's spot
    unpaired: list[str] = field(default_factory=list)  # C2: catches without their port or landing
    engaged: bool = False  # Altairus was pulled
    gale_catches: int = 0  # C3: catches from or to B before that
    crossed: dict[str, set[int]] = field(default_factory=lambda: {i: set() for i in ISLANDS})  # C10: who crossed to it
    unexplained: list[tuple[int, str]] = field(default_factory=list)  # C10: (guid, island) with no live slipstream
    early_live: list[int] = field(default_factory=list)  # C10: triggers live before their boss's done
    turned: bool = False  # C10: a slipstream blocked somebody before its boss's done


def _walk(lines) -> _Walk:
    w = _Walk()
    done: set[str] = set()
    last: dict[int, str] = {}  # each member's last island
    pending: dict[int, int] = {}  # each member's live slipstream not yet followed by its teleport
    ports: dict[int, dict] = {}  # each member's latest teleport

    def opened(island: str) -> bool:
        return OPENED_BY[island] is None or OPENED_BY[island] in done

    def drop(guid: int):
        """A teleport replaced or never landed: a catch waiting for its landing stays without one."""
        if ports.get(guid, {}).get("caught") and not ports[guid]["landed"]:
            w.unpaired.append("a catch without its landing")

    def encounter(r):
        if r["event"] == "done":
            done.add(r["boss"])
        elif r["event"] == "engage" and r["boss"] == "altairus":
            w.engaged = True

    def slip(r):
        if r["trigger"] not in SLIPSTREAMS:
            raise Malformed("a slipstream line for a trigger that is none of the five")
        if r["verdict"] == "live":
            pending[r["guid"]] = r["trigger"]
        if SLIPSTREAMS[r["trigger"]][0] not in done:
            if r["verdict"] == "live":
                w.early_live.append(r["trigger"])
            else:
                w.turned = True

    def port(r):
        drop(r["guid"])
        trigger = pending.pop(r["guid"], None)
        through = trigger is not None and SLIP_SPOT[trigger] == r["spot"]
        ports[r["guid"]] = r | {"to": SLIPSTREAMS[trigger][1] if through else None, "caught": False, "landed": False}

    def catch(r):
        to, p = ISLANDS[int(r["island"])], ports.get(r["guid"])
        w.caught[to, r["via"]] += 1
        if p is None or p["caught"] or p["landed"] or (r["via"] == "box" and p["box"] == "na"):
            w.unpaired.append("a catch without its port")
            w.gale_catches += to == "b" and not w.engaged
            return
        p |= {"caught": True, "to": None}
        w.gale_catches += "b" in (p["from"], to) and not w.engaged
        fell = p["box"] if r["via"] == "box" else "a" if p["from"] == "na" else p["from"]
        want = fell if opened(fell) else "a"
        p["off"] = to != want or p["spot"] != CATCH_SPOT[want]
        w.off += p["off"]

    def land(r):
        p = ports.get(r["guid"])
        if p is None or p["landed"] or p["spot"] != r["spot"]:
            raise Malformed("a landing without its port")
        pending.pop(r["guid"], None)
        p["landed"] = True
        if p["caught"] and not p["off"]:
            w.off += r["dist"] is None or r["dist"] > SPOT_YD

    def island(r):
        guid, to = r["guid"], r["island"]
        w.seen[to].add(guid)
        if not opened(to):
            w.early.append(to)
        elif not r["live"]:
            w.disagree.append(f"a line calls {to} shut after its boss's done")
        if ISLANDS.index(to) > ISLANDS.index(last.get(guid, "a")):
            w.crossed[to].add(guid)
            if ports.get(guid, {}).get("to") != to:
                w.unexplained.append((guid, to))
            ports.get(guid, {})["to"] = None  # one teleport explains one crossing
        last[guid] = to

    readers = ((ENCOUNTER_TAG, ENCOUNTER, encounter), (SLIP_TAG, SLIP, slip), (PORT_TAG, PORT, port),
               (CATCH_TAG, CATCH, catch), (LAND_TAG, LAND, land), (ISLAND_TAG, ISLAND, island))
    for line in lines:
        for tag, schema, read in readers:
            if tag not in line:
                continue
            try:
                for r in g.rows([line], tag, schema, BOSSES):
                    read(r)
            except Malformed as e:
                w.bad.append(str(e))
    for guid in ports:
        drop(guid)
    return w


@dataclass
class _Parsed:
    run: Run
    label: str = ""  # the run's place in its set, for details
    bad: dict[str, str] = field(default_factory=dict)
    killed: int | None = None
    duration: int | None = None
    deaths: int | None = None
    done: dict[str, dict] = field(default_factory=dict)
    wiped: Counter = field(default_factory=Counter)  # boss -> its wiped pulls
    unended: set[str] = field(default_factory=set)  # the bosses with a pull whose end no script line tells
    pulled: Counter = field(default_factory=Counter)  # boss -> its pulls
    kills: dict[str, dict] = field(default_factory=dict)
    pulls: dict[tuple[str, int], str] = field(default_factory=dict)  # (boss, pull) -> kill or wipe
    mech: dict = field(default_factory=dict)
    mask_suspect: bool = False
    walk: _Walk | None = None
    back: list[dict] = field(default_factory=list)
    currents: list[dict] = field(default_factory=list)
    fallbacks: list[tuple[int, int]] = field(default_factory=list)
    loot: dict[str, dict] = field(default_factory=dict)
    gold: list[dict] = field(default_factory=list)
    dropped: set[int] = field(default_factory=set)  # dropped ids seen raw in any loot or gold line: a known fail
    xp: list[dict] = field(default_factory=list)
    xp_torn: list[str] = field(default_factory=list)  # why each xp line that could not be read could not
    hits: list[dict] = field(default_factory=list)
    told: set[str] = field(default_factory=set)  # the bosses that any line tells of, torn or not
    dead: set[str] = field(default_factory=set)  # those whose death one tells of
    torn: bool = False  # whether a line that may have told of one can't be read (gates.torn)

    @classmethod
    def of(cls, run: Run, label: str = "") -> "_Parsed":
        p = cls(run, label)
        for kind, step in (("record", p._record), ("encounter", p._encounter), ("fight", p._fight), ("mech", p._mech),
                           ("legs", p._legs), ("back", p._back), ("currents", p._currents), ("dc", p._dc),
                           ("loot", p._loot), ("xp", p._xp), ("hit", p._hit)):
            if run.no_lines is not None and kind != "record":
                p.bad[kind] = run.no_lines
                continue
            try:
                step()
            except Malformed as e:
                p.bad[kind] = str(e)
        p.unended = g.unended(run.lines, ENCOUNTER_TAG, FIGHT_TAG)
        p.told = g.told(run.lines, "vp", MET, HIT_SPELLS, OWN_LINES)
        p.dead = g.dead(run.lines, "vp", ENTRIES, {"altairus": "currents"})
        p.torn = g.torn(run.lines, "vp", BOSSES, LINES)
        return p

    def _rows(self, tag: str, schema: dict) -> list[dict]:
        return g.rows(self.run.lines, tag, schema, BOSSES)

    def _record(self):
        got = g.read_record(self.run, ENTRIES)
        if got is not None:
            self.killed, self.duration, self.deaths = got

    def _encounter(self):
        """No line at all is a run without a pull when its open line and its mech line's empty mask say so and the
        observer saw no fight; anything else is a lost log."""
        rows = self._rows(ENCOUNTER_TAG, ENCOUNTER)
        if not rows:
            if len(self._rows(OPEN_TAG, OPEN)) != 1 or self.raw_mask() != 0 or g.raw(self.run.lines, FIGHT_TAG):
                raise Malformed("vp_encounter: missing")
            return
        open_pulls: set[str] = set()
        for r in rows:
            boss, event = r["boss"], r["event"]
            if event == "engage":
                if boss in open_pulls or boss in self.done:
                    raise Malformed("vp_encounter: an engage inside a pull or after the done")
                open_pulls.add(boss)
                self.pulled[boss] += 1
                continue
            if boss not in open_pulls:
                raise Malformed("vp_encounter: a wipe or done outside a pull")
            open_pulls.discard(boss)
            if event == "done":
                self.done[boss] = r
            else:
                self.wiped[boss] += 1

    def _fight(self):
        if "encounter" in self.bad:
            raise Malformed("dojo_vp_fight: vp_encounter unusable")
        for r in self._rows(FIGHT_TAG, FIGHT):
            key = (r["boss"], r["pull"])
            if key in self.pulls or (r["result"] == "kill" and r["boss"] in self.kills):
                raise Malformed("dojo_vp_fight: twice")
            self.pulls[key] = r["result"]
            if r["result"] == "kill":
                self.kills[r["boss"]] = r
        if set(self.kills) != set(self.done):
            raise Malformed("dojo_vp_fight: kill lines do not match the done lines")

    def _mech(self):
        rows = self._rows(MECH_TAG, MECH)
        if len(rows) != 1:
            raise Malformed("dojo_vp_mech: missing" if not rows else "dojo_vp_mech: twice")
        mech = rows[0]
        if "encounter" not in self.bad:
            mask = mech["done_mask"]
            if mask > ALL_DONE or {b for i, b in enumerate(BOSSES) if mask >> i & 1} != set(self.done):
                self.mask_suspect = True
                raise Malformed("dojo_vp_mech: done_mask does not match the done lines")
            for boss, names in KILL_FIELDS.items():
                for name in names:
                    if (mech[name] is None) == (boss in self.done):
                        raise Malformed(f"dojo_vp_mech: {name} is na exactly in a run without {boss}'s kill")
        self.mech = mech

    def _legs(self):
        """The ordered pass. Without usable encounter lines, or when the mask names a kill they lack, nothing says when
        a leg opened."""
        if "encounter" in self.bad:
            raise Malformed(f"legs: {self.bad['encounter']}")
        mask = self.raw_mask()
        if mask is not None and any(mask >> i & 1 and b not in self.done for i, b in enumerate(BOSSES)):
            raise Malformed("legs: the mask names a kill without its done line")
        self.walk = _walk(self.run.lines)

    def _back(self):
        if "encounter" in self.bad:
            raise Malformed(f"trash: {self.bad['encounter']}")
        self.back = self._rows(BACK_TAG, BACK)
        if any(r["boss"] not in self.done for r in self.back):
            raise Malformed("trash: a creature back for a boss still standing")

    def _currents(self):
        self.currents = self._rows(CURRENTS_TAG, CURRENTS)
        if "fight" in self.bad:
            raise Malformed(f"currents: {self.bad['fight']}")
        if len({r["pull"] for r in self.currents}) != len(self.currents) or any(
                self.pulls.get(("altairus", r["pull"])) != r["result"] for r in self.currents):
            raise Malformed("currents: a line for no pull of Altairus, or twice for one")
        if "altairus" in self.done and not any(r["result"] == "kill" for r in self.currents):
            raise Malformed("currents: no line for Altairus's kill pull")
        if set(range(1, self.pulled["altairus"])) - {r["pull"] for r in self.currents}:
            raise Malformed("currents: no line for a wiped pull of Altairus that another pull followed")

    def _dc(self):
        if self.run.dc_lines is None:
            raise Malformed("no dungeon-clear lines")
        self.fallbacks = _fallbacks(self.run.dc_lines)

    def _loot(self):
        for tag in (LOOT_TAG, GOLD_TAG):
            for line in self.run.lines:
                if tag not in line:
                    continue
                try:
                    fields = g.raw([line], tag)
                except Malformed:
                    continue
                for f in fields:
                    self.dropped |= {int(x) for x in f.get("items", "").split(",") if x.isdigit()} & set(DROPPED)
        if "encounter" in self.bad:
            raise Malformed("dojo_vp_loot: vp_encounter unusable")
        for r in self._rows(LOOT_TAG, LOOT_LINE):
            if r["boss"] in self.loot:
                raise Malformed("dojo_vp_loot: twice")
            self.loot[r["boss"]] = r
        if set(self.loot) != set(self.done):
            raise Malformed("dojo_vp_loot: loot lines do not match the done lines")
        self.gold = self._rows(GOLD_TAG, GOLD)

    def _xp(self):
        """Each line on its own: one that cannot be read, or stands at another level, takes a pass away and never hides
        another member's fail (_xp)."""
        for line in self.run.lines:
            try:
                for fields in g.raw([line], XP_TAG):
                    torn = {k: "na" for k in XP_APART if not g.COUNT.fullmatch(fields.get(k, ""))}
                    row = g.typed(fields | torn, XP | dict.fromkeys(XP_APART, "count|na"), XP_TAG, BOSSES)
                    if row["level"] != XP_LEVEL:
                        raise Malformed(f"dojo_vp_xp: a line at another level than {XP_LEVEL}")
                    self.xp.append(row)
            except Malformed as e:
                self.xp_torn.append(str(e))

    def _hit(self):
        self.hits = self._rows(HIT_TAG, HIT)
        if any(h["spell"] not in HIT_SPELLS for h in self.hits):
            raise Malformed("hits: a spell the contract does not name")

    def raw_mask(self) -> int | None:
        """The done mask read on its own, so a bad field elsewhere never hides a run that did not clear."""
        try:
            rows = g.raw(self.run.lines, MECH_TAG)
        except Malformed:
            return None
        value = rows[0].get("done_mask", "") if len(rows) == 1 else ""
        return int(value) if g.COUNT.fullmatch(value) else None

    def _sound_mask(self) -> int | None:
        """The done mask as rule E may believe it, which leaves a run out by it (review r1 of #820, M8): from a whole
        mech line, of the three bosses alone, and naming each one with a done line or with a kill field written."""
        try:
            rows = self._rows(MECH_TAG, MECH)
        except Malformed:
            return None
        if len(rows) != 1:
            return None
        mask = rows[0]["done_mask"]
        told = {b for b, names in KILL_FIELDS.items()
                if b in self.done or any(rows[0][name] is not None for name in names)}
        return mask if mask <= ALL_DONE and all(mask >> BOSSES.index(b) & 1 for b in told) else None

    def lost_kills(self) -> dict[str, str]:
        """The bosses whose kill the done mask names and no done line does, and why each is unread: the run did get
        there, his lines are lost (rule E). Without a mask to believe that is every boss without a done line. So it is
        beside a mask that lacks his kill, when another line tells of his death, or of him while no encounter line
        does, or can't be read: a run that fought him and never killed him has those. And so it is when the run got to
        a boss behind him, or when dungeon-clear's record doesn't say as well that it ended before his kill."""
        mask = self._sound_mask()
        if "encounter" in self.bad:
            return {}
        why = ("no done mask tells whether {} was killed" if mask is None else
               "the mask names {}'s kill, its lines are lost")
        lost = {}
        for i, b in enumerate(BOSSES):
            if b in self.done or b in g.late(self):
                continue
            behind = next((x for x in BOSSES[i + 1:] if x in self.told or self.pulled[x]), None)
            if mask is None or mask >> i & 1:
                lost[b] = why.format(b)
            elif self.torn:
                lost[b] = g.TORN
            elif b in self.dead or b in self.told and not self.pulled[b]:
                lost[b] = f"{b}'s encounter lines are lost"
            elif behind:
                lost[b] = f"{b} has no kill, but the run got to {behind}"
            elif reason := g.unsaid(self, b, BOSSES[i + 1:], MET, +self.pulled):
                lost[b] = reason
        return lost

    def cleared(self) -> bool | None:
        """True or False for a judged run, None when its record or its mech line is unusable. Never True once the party
        regrouped."""
        if self.run.crashed or self.run.manual or g.has_regrouped(self.run):
            return False
        mask = None if self.mask_suspect or self.run.no_lines is not None else self.raw_mask()
        if mask is not None and mask != ALL_DONE:
            return False
        if "record" in self.bad or "mech" in self.bad:
            return None
        return self.duration <= CLEAR_LIMIT_S

    def clear_problem(self) -> str:
        return self.bad.get("record") or self.bad["mech"]


def cleared(run: Run) -> bool | None:
    """A clear as G2 and G3 count it: all three bosses done in the instance's boss states within the clear limit, never
    a crashed or manual run nor one whose party regrouped; None when the record or the mech line is unusable."""
    return _Parsed.of(run).cleared()


def _named(runs: list[_Parsed], kinds: tuple[str, ...]) -> str:
    return "; ".join(f"run {p.label}: {next(p.bad[k] for k in kinds if k in p.bad)}" for p in runs)


def _sizes(a: list[_Parsed], b: list[_Parsed] | None) -> str:
    """Why the sets are not the registered ones, or nothing."""
    if b is None:
        return "" if len(a) == SET_84 else f"{len(a)} runs; the bar needs {SET_84}"
    if (len(a), len(b)) == (SET_84, SET_82):
        return ""
    return f"{len(a)} and {len(b)} runs; the bar needs {SET_84} and {SET_82}"


def _counted(good: int, unread: int, need: int) -> bool | None:
    """An "n of 10" bar (addendum 12): a run without a reading counts as not clean, and leaves the bar no data only when
    reading it could decide."""
    return True if good >= need else False if good + unread < need else None


def _clears(name: str, runs: list[_Parsed], size: int, need: int) -> Gate:
    """G2 and G3, by the shared bar, whose one unread run is no data even beside enough clears."""
    got = g.clears(name, runs, size, need, True)
    states = [p.cleared() for p in runs]
    if got.verdict == "no data" and len(runs) == size and _counted(states.count(True), states.count(None), need):
        return Gate(name, "pass", f"{states.count(True)}/{size} cleared (needs {need}), {states.count(None)} unread; "
                                  f"{got.detail}")
    return got


def _set_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of, unread_aware: bool = True) -> Gate:
    """A bar over set A, its parts from parts_of(read runs, unread runs). A run missing one of its kinds is unread, and
    named: the bar is no data, never a pass, but fails when the read runs fail it whatever the unread ones hold. A
    median bar cannot know that and stays no data."""
    if _sizes(runs, None):
        return Gate(name, "no data", _sizes(runs, None))
    unread = [p for p in runs if any(k in p.bad for k in kinds)]
    read = [p for p in runs if not any(k in p.bad for k in kinds)]
    if not unread:
        return g.gate(name, parts_of(read, []), fail_first=True)
    if not unread_aware:
        return Gate(name, "no data", _named(unread, kinds))
    return g.gate(name, parts_of(read, unread) + [(None, _named(unread, kinds))], fail_first=True)


def _fight_length(runs: list[_Parsed], unread: list[_Parsed]):
    """G4: no kill under 30 s over every kill a done line gives, a run missing only its fight line included; each median
    inside its window, which needs every run."""
    timed = runs + [p for p in unread if "encounter" not in p.bad]
    fast = [f"run {p.label} {b} {p.done[b]['ms'] / 1000:.3f} s" for p in timed for b in BOSSES
            if b in p.done and p.done[b]["ms"] < MIN_KILL_MS]
    kills = sum(len(p.done) for p in timed)
    floor = (False if fast else None if unread else True,
             f"no kill under {MIN_KILL_MS // 1000} s: {len(fast)} of {kills} under" + "".join(f"; {s}" for s in fast))
    if unread:
        return [floor, (None, "medians need every run")]
    return [floor] + g.fight_length(runs, BOSSES, WINDOWS_MS, 0)


def _deaths(runs: list[_Parsed], unread: list[_Parsed]):
    """G5. The wipe count is a count, so a known fail stands beside an unread run; the medians do not."""
    if not unread:
        return g.deaths(runs, BOSSES)
    return [(False if wipes > WIPES_MAX else None, f"{boss} wiped in {wipes}/{len(runs)} read runs (max {WIPES_MAX})")
            for boss, wipes in ((b, sum(1 for p in runs if b in p.wiped)) for b in BOSSES)]


def _below(p: _Parsed, floors: dict[str, int]) -> list[str]:
    """The floors the run's kill pull does not meet (R7)."""
    return [name for name, least in floors.items() if p.mech[name] < least]


def _breathed(lines) -> bool:
    """Whether a Chilling Breath's hit was recorded in Altairus's kill pull, between its engage and its done; one of a
    pull that wiped says nothing of the kill, and one that can't be read is none."""
    seen = False
    for line in lines:
        for r in g.rows([line], ENCOUNTER_TAG, ENCOUNTER, BOSSES):
            if r["boss"] == "altairus" and r["event"] == "done":
                return seen
            if r["boss"] == "altairus":
                seen = False
        try:
            seen = seen or any(h["spell"] == BREATH for h in g.rows([line], HIT_TAG, HIT, BOSSES))
        except Malformed:
            continue
    return False


def _unread_kill(p: _Parsed, boss: str) -> str:
    """Why a kill with every clause clean shows nothing, or nothing: below its floors (R7), or with a finished breath
    that the hit hook didn't write, for each clause wants a low number and a dead hook would give it."""
    short = _below(p, FLOORS[boss])
    if short:
        return f"{', '.join(short)} below its floor"
    if boss == "altairus" and p.mech["alt_breath_done"] and not _breathed(p.run.lines):
        return f"{p.mech['alt_breath_done']} finished breaths, no {BREATH} hit in the kill's pull"
    return ""


def _row(runs: list[_Parsed], unread: int, boss: str):
    """G7 for one boss, one count over its clauses (P3): a run fails without the kill or with any clause broken, passes
    with every clause clean and its kill read (_unread_kill), and is otherwise unread and named. A set floor met in no
    kill leaves the row no data, and so does a set without one finished breath's hit: where nearly every breath was
    kicked, a dead hook would leave only the kills unread that the row can spare."""
    good, blank, notes = 0, 0, []
    for p in runs:
        if boss not in p.done or any(p.mech[c] for c in CLAUSES[boss]):
            continue
        why = _unread_kill(p, boss)
        if why:
            blank += 1
            notes.append(f"; run {p.label}: {why}")
        else:
            good += 1
    killed = [p for p in runs if boss in p.done]
    total, unread = len(runs) + unread, unread + blank
    broken = " ".join(f"{c} {sum(1 for p in killed if p.mech[c])}" for c in CLAUSES[boss])
    detail = (f"{ROW_LABEL[boss]} {good}/{total} (needs {ROW_NEED}) [runs with {broken}], {len(killed) - blank} of "
              f"{len(killed)} kills read" + (f", {unread} unread" if unread else "") + "".join(notes))
    never = [name for name in SET_FLOORS.get(boss, ()) if not any(p.mech[name] for p in killed)]
    part = _floored((_counted(good, unread, ROW_NEED), detail), not never, f"{', '.join(never)} in no kill of the set")
    if boss != "altairus" or never:
        return part
    return _floored(part, any(p.mech["alt_breath_done"] and _breathed(p.run.lines) for p in killed),
                    f"no finished breath's {BREATH} hit in any kill of the set")


def _mechanics(runs: list[_Parsed]) -> Gate:
    if _sizes(runs, None):
        return Gate("G7", "no data", _sizes(runs, None))
    kinds = ("encounter", "mech")
    unread = [p for p in runs if any(k in p.bad for k in kinds)]
    read = [p for p in runs if not any(k in p.bad for k in kinds)]
    parts = [_row(read, len(unread), boss) for boss in BOSSES]
    if unread:
        parts.append((True, _named(unread, kinds)))
    return g.gate("G7", parts, fail_first=True)


NOTHING = "nothing"  # a run outside a bar's population: no kill to read


def _every(runs: list[_Parsed], reading, label: str):
    """An every-run part from a per-run reading (True, False, None with its reason, or NOTHING): a run that fails it
    fails the part whatever the unread ones hold. Whether enough runs were judged is _reached's part."""
    got = [(p,) + reading(p) for p in runs]
    judged = [(p, ok, why) for p, ok, why in got if ok != NOTHING]
    bad = [f"run {p.label}: {why}" for p, ok, why in judged if ok is False]
    unread = [f"run {p.label}: {why}" for p, ok, why in judged if ok is None]
    detail = f"{label} in {sum(1 for _, ok, _ in judged if ok)}/{len(judged)}" + "".join(f"; {n}" for n in bad + unread)
    return (False if bad else None if unread else True), detail


def _reached(a: list[_Parsed], there, label: str):
    """A run that never got as far as a bar reads is left out of it, so at least nine of set A's must have."""
    n = sum(1 for p in a if there(p))
    return True if n >= REACHED_NEED else None, f"{label} in {n}/{SET_84} of set A (needs {REACHED_NEED})"


def _killed(a: list[_Parsed], bosses: tuple[str, ...] = BOSSES):
    return [_reached(a, lambda p, b=boss: b in p.done, f"{boss}'s kill") for boss in bosses]


def _over_both(name: str, a: list[_Parsed], b: list[_Parsed], parts_of, reached) -> Gate:
    """A bar over every run of sets A and B (P11), and how many of set A's runs got there."""
    if _sizes(a, b):
        return Gate(name, "no data", _sizes(a, b))
    return g.gate(name, parts_of(a + b) + reached(a), fail_first=True)


def _over_whole(name: str, a: list[_Parsed], b: list[_Parsed], parts_of, reached) -> Gate:
    """The same over what the runs did in all of it, so without one whose party regrouped (gates.before_regroup). Nine
    others of set A have to be there, whatever `reached` asks of them."""
    if _sizes(a, b):
        return Gate(name, "no data", _sizes(a, b))
    (a, left), (b, more) = g.before_regroup(a, need=REACHED_NEED), g.before_regroup(b)
    return g.gate(name, parts_of(a + b) + reached(a) + left + more, fail_first=True)


def _three(fails: list[str], missing: list[str]):
    """A known fail beats a missing reading (R1)."""
    if fails:
        return False, ", ".join(fails)
    return (None, missing[0]) if missing else (True, "")


def _members(runs: list[_Parsed], of, before: str) -> str:
    """Printed, never judged: how many of the five, least and most, in the runs where anyone was on the island."""
    parts = []
    for island in ("b", "c"):
        n = [len(of(p.walk)[island]) for p in runs if p.walk and of(p.walk)[island]]
        parts.append(f"{before} {island} " + ("none" if not n else f"{n[0]}" if len(set(n)) == 1
                                              else f"{min(n)}-{max(n)}"))
    return ", ".join(parts)


def _legs(runs: list[_Parsed]):
    """C1: nobody on an island before its boss's done. The floor: every member seen on A, and in a clear B and C stood
    on, so empty hulls, which write no line, read nothing."""
    def reading(p):
        w = p.walk
        if w is None:
            return None, p.bad["legs"]
        missing = w.bad + w.disagree
        everyone = set().union(*w.seen.values())
        if len(w.seen["a"]) < PARTY_SIZE or w.seen["a"] != everyone:
            missing.append(f"{len(w.seen['a'])} members seen on a, {len(everyone)} in all")
        if len(p.done) == len(BOSSES):
            missing += [f"a clear with nobody seen on {i}" for i in ("b", "c") if not w.seen[i]]
        return _three([f"{n} on {i} before its boss's done" for i, n in sorted(Counter(w.early).items())], missing)
    ok, detail = _every(runs, reading, "nobody on b before Ertan's done or on c before Altairus's")
    return [(ok, f"{detail}; members {_members(runs, lambda w: w.seen, 'on')}")]


def _stood(a: list[_Parsed]):
    """C1's exposure: only a run that stands on an island can show anyone early on it."""
    return [_reached(a, lambda p, i=island: p.walk and p.walk.seen[i], f"{island} stood on") for island in ("b", "c")]


def _catches(runs: list[_Parsed], stimuli: dict):
    """C2 over the sets: every catch on the spot of the island its member fell from, or A's while that leg is shut;
    nobody past 5 s with no floor under them (P7). Sets in which nobody fell show that on S10's placements alone, and
    nothing without them."""
    def reading(p):
        fails, missing = [], []
        if p.walk is None:
            missing.append(p.bad["legs"])
        else:
            missing += p.walk.bad + p.walk.unpaired
            if p.walk.off:
                fails.append(f"{p.walk.off} catches off their spot")
        if "mech" in p.bad:
            missing.append(p.bad["mech"])
        elif p.mech["void_ms_max"] > VOID_MS:
            fails.append(f"{p.mech['void_ms_max']} ms over the void")
        return _three(fails, missing)
    n = sum(sum(p.walk.caught.values()) for p in runs if p.walk)
    placed = sum(1 for r in _stim(stimuli, "box")[0] or () if r["in_box"] == 1 and r["live"] == 1)
    said = f"all {n} catches on their spots" if n else f"no catch in the sets, S10 has {placed}"
    ok, detail = _every(runs, reading, f"{said}; nobody past {VOID_MS // 1000} s over the void")
    return [(None if ok and not n and not placed else ok, detail)]


def _gales(runs: list[_Parsed]) -> Gate:
    """C3 over set A: a run crosses clean when nobody is caught from or to B before Altairus's first engage, which is
    past both gales; a run that never pulled him did not cross. The floors gate only a pass."""
    if _sizes(runs, None):
        return Gate("C3", "no data", _sizes(runs, None))

    def reading(p):
        w = p.walk
        if w is None:
            return None, p.bad["legs"]
        fails = [f"{w.gale_catches} catches"] if w.gale_catches else []
        if not w.engaged and not w.bad:
            fails.append("never reached Altairus")
        missing = w.bad + w.unpaired
        if "mech" in p.bad:
            missing.append(p.bad["mech"])
        else:
            missing += [f"{k} below its floor" for k in ("gale_casts", "gale_quiets") if p.mech[k] < 1]
        return _three(fails, missing)
    rest, left = g.before_regroup(runs, "altairus")
    got = [(p,) + reading(p) for p in rest]
    good, unread = (sum(1 for _, ok, _ in got if ok is want) for want in (True, None))
    detail = (f"both gales crossed with nobody caught {good}/{len(runs)} (needs {ROW_NEED})"
              + "".join(f"; run {p.label}: {why}" for p, ok, why in got if not ok))
    return g.gate("C3", [(_counted(good, unread, ROW_NEED), detail), *left])


def _kill_part(runs: list[_Parsed], boss: str, kinds: tuple[str, ...], fails_of, short_of, label: str,
               reads=lambda p: True):
    """A part over every kill of one boss: fails_of(p) known from the lines alone, short_of(p) the floors it misses. A
    kill that reads(p) leaves out can still fail. A kill whose lines are lost is unread (rule E)."""
    def reading(p):
        if "encounter" in p.bad:
            return None, p.bad["encounter"]
        if boss in p.lost_kills():
            return _three(fails_of(p), [p.lost_kills()[boss]])
        if boss not in p.done or not (reads(p) or fails_of(p)):
            return NOTHING, ""
        missing = [p.bad[k] for k in ("mech",) + kinds if k in p.bad]
        if "mech" not in p.bad:
            missing += [f"{name} below its floor" for name in short_of(p)]
        return _three(fails_of(p), missing)
    return _every(runs, reading, label)


def _star_due(p: _Parsed) -> bool:
    """Asaad lived until his first Skyfall Star was due; the 39 Storm Targets come at engage and hide a missing one."""
    return "asaad" in p.done and p.done["asaad"]["ms"] >= STAR_DUE_MS


def _summons(runs: list[_Parsed]):
    """C5: 5 s after each boss's done none of its summons is alive, over the floors that say they came. Asaad's kill is
    read from his first star on."""
    def fails(boss):
        key = f"summons_alive_5s_{boss}"
        return lambda p: [f"{p.mech[key]} alive"] if p.mech.get(key) else []
    return [_kill_part(runs, boss, (), fails(boss), lambda p, b=boss: _below(p, SUMMON_FLOORS[b]),
                       f"none of {boss}'s summons alive 5 s after the done",
                       lambda p, b=boss: b != "asaad" or _star_due(p)) for boss in BOSSES]


def _summons_read(a: list[_Parsed]):
    return _killed(a, BOSSES[:2]) + [_reached(a, _star_due, "asaad's kill, his first star due,")]


def _late(p: _Parsed) -> int | None:
    """How many of the dead bosses' groups died after their boss; None when nothing sound says so, below 0 when the mech
    line contradicts itself."""
    if "encounter" in p.bad or "mech" in p.bad:
        return None
    return p.mech["trash_dead_end"] - sum(p.mech[f"trash_dead_{b}"] for b in p.done)


def _trash(runs: list[_Parsed], stimuli: dict):
    """C7: nothing of a dead boss's group comes back, where some of it had died, and none of its dead is due back, 5 s
    after the done or at the run's end, by when some may have died after their boss: their respawn takes 2 hours, longer
    than a run. The floor is one such late death, in the runs or the ones S5 makes, read the same way."""
    def fails(boss):
        return lambda p: ([f"{n} back" for n in [sum(1 for r in p.back if r["boss"] == boss)] if n]
                          + [f"{n} due back" for n in [p.mech.get(f"trash_due_{boss}")] if n])

    def at_the_end(p):
        if "encounter" in p.bad or (p.done and "mech" in p.bad):
            return None, p.bad.get("encounter") or p.bad["mech"]
        if not p.done:
            return NOTHING, ""
        if p.mech["trash_due_end"]:
            return False, f"{p.mech['trash_due_end']} due back"
        return (None, "fewer dead at the end than at the dones") if _late(p) < 0 else (True, "")

    rows, why = _stim(stimuli, "restart")
    due, made = (sum(r[name] for r in rows or ()) for name in ("late_due", "late_dead"))
    rest, left = g.before_regroup(runs)  # the end comes after every regroup
    late = made + sum(max(0, _late(p) or 0) for p in rest)
    seen = f"{late} died after their boss, {made} of them in S5" + (f" ({why})" if why else "")
    return [_kill_part(runs, boss, ("back",), fails(boss),
                       lambda p, k=f"trash_dead_{boss}": [k] if p.mech[k] < 1 else [],
                       f"none of {boss}'s trash back after the done") for boss in BOSSES] + [
        _every(rest, at_the_end, "none of it due back at the run's end"),
        (False, f"{seen}, {due} due back") if due else (True if late else None, seen), *left]


def _air(runs: list[_Parsed]):
    """C8: 10 s after every Altairus pull none of the four Air Currents holds 88244 and all are the ones he had at
    engage. A wiped pull's line that breaks either fails too, and only the wipe that ends a run may lack its line; the
    floor is a wind in the kill pull."""
    def fails(p):
        return [f"pull {r['pull']} {k} {r[k]}" for r in p.currents for k in ("carrying", "changed") if r[k]]

    def reading(p):
        if fails(p):
            return False, ", ".join(fails(p))
        if "encounter" in p.bad or "currents" in p.bad:
            return None, p.bad.get("encounter") or p.bad["currents"]
        if "altairus" in p.lost_kills():
            return None, p.lost_kills()["altairus"]
        if "altairus" not in p.done:
            return NOTHING, ""
        if "mech" in p.bad:
            return None, p.bad["mech"]
        return (True, "") if p.mech["alt_winds"] >= 1 else (None, "alt_winds below its floor")
    lost = sum(p.wiped["altairus"] - sum(1 for r in p.currents if r["result"] == "wipe") for p in runs
               if "currents" not in p.bad)
    ok, detail = _every(runs, reading, "the four Air Currents calm and the same")
    return [(ok, f"{detail}; {lost} wiped pulls without their line")]


def _crossings(a: list[_Parsed], b: list[_Parsed], stimuli: dict) -> Gate:
    """C10 (P5): every crossing is the member's own live slipstream or, in at most one of the fifteen runs, a named
    fallback; no slipstream live before its boss's done, where one turned somebody away (in S7 or in a run); at least
    nine of set A's runs cross each leg."""
    if _sizes(a, b):
        return Gate("C10", "no data", _sizes(a, b))
    (a, left), (b, more) = g.before_regroup(a), g.before_regroup(b)
    named = [p for p in a + b if p.fallbacks]
    try:
        turned = bool(_blocked(stimuli.get("followers", [])))
    except Malformed:
        turned = False  # C9 names it
    turned = turned or any(p.walk and p.walk.turned for p in a + b)

    def reading(p):
        w = p.walk
        if w is None:
            return None, p.bad["legs"]
        fails = [f"{t} live before its boss's done" for t in sorted(set(w.early_live))]
        missing = list(w.bad)
        if "dc" in p.bad:
            missing.append(p.bad["dc"])
        else:
            spare = Counter((guid, SLIPSTREAMS[trigger][1]) for guid, trigger in p.fallbacks)
            left = 0
            for crossing in w.unexplained:
                if spare[crossing]:
                    spare[crossing] -= 1
                else:
                    left += 1
            fails += [f"{left} crossings unexplained"] if left else []
        return _three(fails, missing)
    both = sum(1 for p in a if p.walk and p.walk.crossed["b"] and p.walk.crossed["c"])
    parts = [_every(a + b, reading, "every crossing explained"),
             (len(named) <= FALLBACK_RUNS, f"{len(named)} runs with a fallback (max {FALLBACK_RUNS})"
              + "".join(f"; run {p.label}: {len(p.fallbacks)}" for p in named)),
             (True if both >= CROSSED_NEED else None,
              f"a crossing on each leg in {both}/{SET_84} of set A (needs {CROSSED_NEED}), members across "
              + _members(a + b, lambda w: w.crossed, "to")),
             (True if turned else None, f"a slipstream turned somebody away: {'yes' if turned else 'never seen'}"),
             *left, *more]
    return g.gate("C10", parts, fail_first=True)


def _loot(a: list[_Parsed], b: list[_Parsed], items: frozenset[int] | None) -> Gate:
    """C6 over every kill of sets A and B: each boss's drop count from its own list, every id installed, no dropped id
    ever (boss or elite trash corpse, summons' included), elite gold in its band over the placed elites that pay, the
    summons and the other elites set aside and counted. Set A needs gold lines of its own: set B's don't stand in for
    them. A run whose mask names a kill that has no line, or that has neither, is unread for it. A known fail beats an
    unread run and a missing item table."""
    if _sizes(a, b):
        return Gate("C6", "no data", _sizes(a, b))
    lo, hi = GOLD_RANGE
    kills = good = golds = gold_ok = summons = others = 0
    own = False
    dropped: set[int] = set()
    missing: set[int] = set()
    unread = []
    for i, p in enumerate(a + b):
        dropped |= p.dropped
        if "loot" in p.bad:
            unread.append(f"run {p.label}: {p.bad['loot']}")
            continue
        for boss, r in p.loot.items():
            kills += 1
            good += len(r["items"]) == DROPS[boss] and all(i in LOOT[boss] for i in r["items"])
            missing |= {i for i in r["items"] if items is not None and i not in items}
        unread += [f"run {p.label}: {why}" for why in p.lost_kills().values()]
        placed = [r for r in p.gold if not r["summon"] and r["entry"] in PAYERS]
        summons += sum(r["summon"] for r in p.gold)
        others += sum(1 for r in p.gold if not r["summon"] and r["entry"] not in PAYERS)
        golds += len(placed)
        own |= bool(placed) and i < len(a)
        gold_ok += sum(1 for r in placed if lo <= r["copper"] <= hi)
    detail = (f"{good}/{kills} kills with their drops from their lists, {gold_ok}/{golds} elite golds within "
              f"{lo}-{hi} copper, summon kills set aside {summons}, elites that pay nothing set aside {others}, "
              f"dropped ids seen {len(dropped)}, not installed {len(missing)}")
    if items is None:
        detail += "; no installed item table"
    few = [why for ok, why in _killed(a) if not ok]
    if not unread:
        detail += "" if own else "; no elite gold in set A"
    detail += "".join(f"; {why}" for why in few)
    detail += "".join(f"; {u}" for u in unread)
    if dropped or missing or good < kills or gold_ok < golds:
        return Gate("C6", "fail", detail)
    if unread or items is None or few or not own:
        return Gate("C6", "no data", detail)
    return Gate("C6", "pass", detail)


def _xp(runs: list[_Parsed]) -> Gate:
    """G10, S6's clear at 83: each judged member's five-member share 30-36% of level 83's XP; a member dead at a paying
    kill is reported, not judged. A run that is not a clear, a clear missing a member's line, or one with no judged
    member is no data unless a judged member already fails, and so is a share of five that cannot be read."""
    if len(runs) != 1:
        return Gate("G10", "no data", f"{len(runs)} S6 runs; the bar needs 1")
    p = runs[0]
    clear = p.cleared()
    if clear is None:
        return Gate("G10", "no data", f"S6: {p.clear_problem()}")
    if not clear:
        return Gate("G10", "no data", "S6's run is not a clear")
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
    detail = (f"S6: {inside}/{len(judged)} judged members inside 30-36%, {len(p.xp) - len(alive)} skipped"
              + "".join(f"; {why}" for why in problems))
    if inside < len(judged):
        return Gate("G10", "fail", detail)
    return Gate("G10", "no data" if problems else "pass", detail)


def _tally(counts: Counter) -> str:
    return " ".join(f"{key} {n}" for key, n in sorted(counts.items())) or "none"


def _watch(runs: list[_Parsed]) -> Gate:
    """The watch lines, reported and never judged: catches by island and way, the instance's oddities, hits by spell and
    role, and the bots' two log lines (P8)."""
    notes = []
    catches = sum((p.walk.caught for p in runs if p.walk), Counter())
    odd = Counter()
    hits: dict[int, Counter] = {}
    radius, steps = Counter(), Counter()
    for p in runs:
        for line in p.run.lines:
            for tag, label in (("vp_catch_noisland", "off every island"), ("vp_relocate", "relocated"),
                               ("vp_save", "saves refused")):
                odd[label] += re.search(rf"(?:^|\s){tag}\s", line) is not None
        if "hit" in p.bad:
            notes.append(f"run {p.label}: {p.bad['hit']}")
        else:
            for h in p.hits:
                hits.setdefault(h["spell"], Counter())[h["role"]] += 1
        if p.run.bot_lines is None:
            notes.append(f"run {p.label}: no bot lines")
        for line in p.run.bot_lines or ():
            for counter, pattern in ((radius, r"\bvp_radius_fallback spell=(\d+)\b"),
                                     (steps, r"\bvp_hazard_step reason=least_bad .*\bhazard=(\d+)\b")):
                m = re.search(pattern, line)
                if m:
                    counter[m.group(1)] += 1
    parts = ["catches: " + _tally(Counter({f"{i} {via}": n for (i, via), n in catches.items()})),
             "the instance: " + " ".join(f"{label} {odd[label]}"
                                         for label in ("off every island", "relocated", "saves refused")),
             "hits: " + (", ".join(f"{spell} {_tally(roles)}" for spell, roles in sorted(hits.items())) or "none"),
             "radius fallbacks " + _tally(radius), "least bad steps " + _tally(steps)]
    return Gate("W", "report", "; ".join(parts + notes))


def _both(sets: Gate, stimulus: Gate) -> Gate:
    """C2 and C3 need their sets' half and their stimulus's half; a fail of either beats the other's no data."""
    verdicts = (sets.verdict, stimulus.verdict)
    verdict = "fail" if "fail" in verdicts else "no data" if "no data" in verdicts else "pass"
    return Gate(sets.name, verdict, f"{sets.detail}; {stimulus.detail}")


def judge(set_84: list[Run], set_82: list[Run], clear_83: list[Run], stimuli: dict[str, list[str]],
          boot: Boot | tuple[Boot, ...] | None, ids: LoadIds, counts: dict[str, int] | None = None,
          items: frozenset[int] | None = None) -> list[Gate]:
    """Every gate, in ORDER. `counts` are the installed rows' sizes the dry runs printed (G1); `items` the loot ids
    the dojo realm's item_template holds (C6), None when not read."""
    a = [_Parsed.of(r, f"A{i}") for i, r in enumerate(set_84, 1)]
    b = [_Parsed.of(r, f"B{i}") for i, r in enumerate(set_82, 1)]
    c = [_Parsed.of(r, f"S6-{i}") for i, r in enumerate(clear_83, 1)]
    stim = {gate.name: gate for gate in stimulus_gates(stimuli)}
    named = replace(ids, guids=ids.guids | SPAWN_GROUPS)  # the spawn groups are the judge's own, beside the rows' ids
    sizes = counts and counts | {"guids": counts.get("guids", 0) + len(SPAWN_GROUPS)}

    def gates_of(a, b, c):
        return {
            "G1": g.load(boot, named, sizes, MAP, LABEL),
            "G2": _clears("G2", a, SET_84, CLEARS_84), "G3": _clears("G3", b, SET_82, CLEARS_82),
            "G4": _set_gate("G4", a, ("encounter", "fight"), _fight_length),
            "G5": g.ends(_set_gate("G5", a, ("record", "encounter", "mech"), _deaths), a, "vp", BOSSES),
            "G6": _set_gate("G6", a, ("encounter", "fight"), lambda r, _: g.not_trivial(r, BOSSES, TOUGH_NEED), False),
            "G7": _mechanics(a),
            "G8": stim["G8"], "G9": stim["G9"], "G10": _xp(c), "G11": stim["G11"],
            "C1": _over_whole("C1", a, b, _legs, _stood),
            "C2": _both(_over_whole("C2", a, b, lambda runs: _catches(runs, stimuli), lambda _: []), stim["C2"]),
            "C3": _both(_gales(a), stim["C3"]), "C4": stim["C4"], "C5": _over_both("C5", a, b, _summons, _summons_read),
            "C6": _loot(a, b, items), "C7": _over_both("C7", a, b, lambda runs: _trash(runs, stimuli), _killed),
            "C8": _over_both("C8", a, b, _air, lambda runs: _killed(runs, ("altairus",))),
            "C9": stim["C9"], "C10": _crossings(a, b, stimuli), "W": _watch(a + b),
        }
    gates = g.after_regroups(gates_of, (a, b, c), ENTRIES)
    first = BOSSES[0]
    alone = [i for i, p in enumerate(a) if "encounter" not in p.bad and first not in p.done and not p.pulled[first]]
    few = g.too_few(a, first, alone, lambda p: first in p.done or p.pulled[first] > 0)
    return g.both_say([gates[n] for n in ORDER], a, LEAVES,
                      lambda p, b: b == first and few or p.lost_kills().get(b))
