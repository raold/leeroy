"""The Blackrock Caverns gate's judge: the pre-registered bars (G1-G10, C1-C9) over two sets of dungeon-clear test
runs (ten at level 82, five at 80), the stimulus runs and the boot log.

Inputs per run: its dc_testruns.jsonl record and the Server.log lines written while it ran. Those carry mod-leeroy's
`brc_encounter` and the dojo observer's lines. Every field is `key=value`; the types are:

    count   a non-negative decimal integer          flag    0 or 1
    int     a decimal integer, maybe negative       rate    a non-negative decimal number (digits, optional fraction)
    boss    romogg, corla, karsh, beauty, obsidius   ids     comma-separated counts, maybe empty

    brc_encounter boss=<boss> event=engage|wipe|done ms=<count> alive=<count> deaths=<count>
        one engage per pull, one wipe per lost pull, at most one done per boss
    dojo_brc_fight boss=<boss> pull=<count, >= 1> result=kill|wipe ms=<count> tank_loss_pct_s=<rate>
        one per boss pull; exactly one kill line for each boss with a done line, none for any other
    dojo_brc_mech instance=<count> <every MECH_COUNTERS field>
        exactly once per run; FLAGS are flags, the rest counts (the *_s_max fields in whole seconds). PLAN_COUNTERS come
        from the bots' plans, which name no instance: with a second one open they read na, which is no data, never 0.
        beam_left and beam_return_s_max are for whoever left a beam at 70 stacks from a post: C4 reads those.
        beam_left_other and beam_return_other_s_max are for the others: printed, never judged. post_turns counts the
        turns at a post that reached 50 stacks and were left alive: printed, and a run without one hasn't shown a clean
        fight, so C4's 15 s part counts it among the slow runs it may allow.
        raz_near_samples: the seconds dungeon-clear's leader stood within 15 yd of a living Raz and had its stall reason
        read; stall_samples: the seconds of the whole run in which that reading found a stall. Both since 2026-12-25:
        a line without them is whole, and C1 has no data
    dojo_brc_pool instance=<count> pool=<count> spawned=<count> limit=<count, >= 1> entries=<ids, one per spawned>
        at least one per run, one per pool, at instance creation; every run reports the same pools
        instance (pool and mech lines only) names the map 645 instance. A run's span is its first pool line through its
        mech line, both naming one instance; the runner pairs it with the dc record of that instanceId. The judge does
        not read the field.
    dojo_brc_flat spell=<count> amount=<int>
        each flat amount seen applied
    dojo_brc_stim name=wipe|restart obsidius_attackable=<flag> engaged=<flag> forced=<count>
        forced: the pulls nobody was attacked in by walking up; printed, never judged
    dojo_brc_stim name=quickkill boss=<boss> auras_left=<count>
    dojo_brc_stim name=puppy beauty_out=<flag> pulls=<count>
    dojo_brc_stim name=xp member=<count|na> level=81 gained=<count> gained5=<count|na> needed=<count, >= 1>
                  dead_kills=<count> paying_kills=<count|na>
        gained5: its share of each kill as if five members were alive, for the core pays the living more while one is
        dead; na once a kill's rate was unread
        dead_kills: the kills that paid the party and gave this member nothing: it was dead, or not in the instance.
        G10 judges gained5 of the members with none; what each member was paid is printed, never judged
        member: its number, from 1 in order of entry, and G10 needs a line for each of 1-5; paying_kills: the run's
        kills that paid the party
        a line from before 2026-12-24 has no member, gained5 or paying_kills. Missing or unreadable, each reads as na
        and takes a pass away, never a fail. So does a line that cannot be read at all, for the other members' lines
        every stimulus line names its own stimulus

Round 0's Rom'ogg lines (`dojo_brc_chain`, `dojo_brc_romogg`, `dojo_brc_skull`, `dojo_brc_skull_hit`,
`dojo_brc_skull_landed`, registered 2026-12-22 before their run) are diagnostics for choosing a tuning change: no gate
reads their numbers, only that a hit is told of (rule H, below), and a span carries them like any other line. So are
round 3's (`dojo_brc_stage`, `dojo_brc_state`, `dojo_brc_trash`, `dojo_brc_end`, `dojo_brc_follow`, `dojo_brc_beam`,
registered 2026-12-24 before theirs); C4 prints the late returns of the last. None of their numbers is judged, but that
they were written tells how far a run got (rule E, below), and a stimulus's gate asks for the end lines of its pulls
(INSTANCE).

The record needs `bossesKilled` and `durationS` (non-negative integers) and `deaths` (a list, or a non-negative
integer); its `stallAtEnd` is dungeon-clear's stall reason as the run ended, empty without one. The mobs that it names
(gates.met) are read as a trace of how far the run got. A crashed run without a record is evidence of a failed run, not
missing data, but it has no line either: every gate that reads lines counts it as unread. A run the runner could not
assemble (`Run.no_lines`, see brc_runs) has no lines to read: every gate that reads lines is no data with that reason,
while its record still counts.

A bar on a fight that a run may not reach reads the runs that reached it (rule E, the owner's decision of 2026-12-24):
G7's bars over every kill, C1 (with five kills), C3 (those that engaged Obsidius), C4 (those with a post holder's leave
at 70 stacks) and C9. It needs READ_82 of set A's runs and each of them has to meet the bar; with fewer it is no data. A
breach fails it at any count, beside an unread run too. A run whose lines can't be read is unread, never one that didn't
get there, and leaves such a bar no data. So is one whose lines don't show the boss while its record counts more kills
than they tell or names his, one that fought a boss behind him by its lines or its record, one where any other line or
count tells of a boss, by his name or a mob's entry, though his encounter lines are lost, or the record names Obsidius,
one with a beam line of a post holder's leave at 70 stacks that its count lacks, one whose plan counters read na
(tests/test_judge_traces.py holds what tells of a boss), and one with any of these lines glued to other text or
damaged, for nobody can say what it told (gates.torn; PM, 2026-12-30). C1 reads each run with five kills in its record
and in its lines, and one with five in only one of them is unread; a clear in time is still what counts toward its nine
(PM, 2026-12-31). An "n of 10" bar is no data only if the unread runs could decide it. C5's bar reads every run, and
counts for something only when READ_82 of them fought both Corla and Karsh with plans heard from both.

A run that ended before Rom'ogg has no encounter line. Every bar on a fight leaves it out, Rom'ogg's own too (the
owner's decision of 2026-12-30), and G5 reads it as a run that fought nobody, if both sources say so and every line of
it can be read (PM, 2026-12-25 and 12-30): dungeon-clear's record, whole and no success, names no boss and counts no
kill, and the log has the 18 pool lines that open a run and a whole mech line with every count of a fight at 0, and
beside them only the trash's flat amounts and deaths outside of any pull (gates.leave_out_early). At most one of set A's
ten is read so, beside nine whose lines show Rom'ogg and the end of each of his pulls; else it is unread.

The count behind a bar that wants a 0 has to be shown to count (rule H, PM, 2026-12-24), or its pass is no data; a fail
stays one. In the build, in any line of either set, or in any whole one of a stimulus or of a run that a person named
(`named`: the control runs of brc_control.py, or the rounds), above 0 once: skull_hits, zealots_evolved and
mind_controlled (G7), zealot_unbeamed_s_max (G7's zealots and C4's 15 s), stall_samples (C1). In the run itself, or it
is unread for that part: RAZ_NEAR_S of raz_near_samples (C1), a return longer than 0 s beside a leave (C4), and no line
that tells of a Skullcracker's hit beside skull_hits=0 (G7). Where dungeon-clear's own record says that a run ended in a
stall, that run needs stall_samples above 0, or C1 has no data: the reading missed one. Lines that say the same have to
agree, or G5 has no data (gates.ends): the wipe lines and the fight lines' wipes, the engages and the ends, the members
missing at a kill and its deaths, and a pull in which the whole group died with an end of it.

flicker_max_10s is the one named exception (PM, 2026-12-31): no setting makes a plan change between Go and Stuck. In its
place C5 needs plans heard from both bosses in READ_82 runs, and one whole dojo_brc_romogg line of the build with run_bots
and stuck_bots above 0: they take the same way in, so Go and Stuck are told apart on it. The count over ten seconds is
shown by the native unit tests alone, and C5 says so as long as it was never above 0 in the build.

Fail closed: a set of the wrong size, a run missing or duplicating a line it must carry, a malformed field or an
empty population makes its gates "no data", never a pass. Every stimulus line is judged. Verdicts carry ids and counts
only, never a log line's text or a raw value."""

from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass, field

from . import gates as g
from .gates import (COUNT, FIELD, IDS, INT, NUMBER, RATE, WORLD_READY, Boot, Gate, LoadIds,  # noqa: F401
                    Malformed, Run, map_line)

BOSSES = ("romogg", "corla", "karsh", "beauty", "obsidius")
WINDOWS_MS = {"romogg": (40000, 100000), "corla": (40000, 100000), "karsh": (45000, 120000),
              "beauty": (40000, 100000), "obsidius": (40000, 100000)}
MIN_KILL_MS = 30000
CLEAR_LIMIT_S = 2700
SET_82, SET_80 = 10, 5
CLEARS_82, CLEARS_80 = 9, 3
READ_82 = 9
XP_LEVEL = 81
LOAD_COUNTS = {"entries": 33, "guids": 211, "spells": 103}
POOL_COUNT = 18  # the pools of the installed rows
NOTHING_TO_CHECK = ("karsh",)  # his fight leaves no aura on a player (mod-leeroy's PlayerAuras)
FLAT_SPELLS = (76478, 76512, 77568, 76561)
FLAGS = ("chain_up", "chain_first", "raz_area2")
MECH_COUNTERS = ("chain_up", "chain_first", "skull_casts", "skull_hits", "zealots_evolved", "mind_controlled",
                 "karsh_armour", "karsh_stacks_max", "obsidius_69", "obsidius_34", "dark_command_interrupts",
                 "raz_area2", "raz_stall_near", "wardens_dead_at_engage", "beam_left", "beam_return_s_max",
                 "zealot_unbeamed_s_max", "flicker_max_10s", "beam_on_player", "tank_released", "post_turns",
                 "beam_left_other", "beam_return_other_s_max", "beam_plans", "karsh_plans", "raz_near_samples",
                 "stall_samples")
MECH_LATER = ("raz_near_samples", "stall_samples")  # since 2026-12-25, each read on its own: a line can lack them
# What it counts from a boss's pull on, for the bosses behind another one: a run where one isn't 0 got to him.
COUNTED = {"corla": ("zealots_evolved", "mind_controlled", "dark_command_interrupts", "beam_left", "beam_return_s_max",
                     "zealot_unbeamed_s_max", "beam_on_player", "post_turns", "beam_left_other",
                     "beam_return_other_s_max", "beam_plans"),
           "karsh": ("karsh_armour", "karsh_stacks_max", "karsh_plans", "tank_released"),
           "obsidius": ("obsidius_69", "obsidius_34", "raz_area2", "wardens_dead_at_engage")}
PLAN_COUNTERS = ("flicker_max_10s", "tank_released", "beam_plans", "karsh_plans")
# What a run that ended before Rom'ogg may have written beside its pools and its mech line: the flat amounts of the
# trash before him and a death outside of any pull. And the counts that begin before him.
EARLY_LINES = re.compile(r"(?:^|\s)(?:dojo_brc_(?:pool (?:instance=\d+ )?pool=|mech (?:instance=\d+ )?chain_up=).*|"
                         r"dojo_brc_flat spell=(?:76478|76512|77568) amount=-?\d+|dojo_brc_death instance=\d+ pull=0 "
                         r"boss=none at_ms=-?\d+ player=\d+ role=[tdh] killer=(\w+) "
                         r"blow=(?:none|melee|(?:spell|dot):\d+) blow_dmg=\d+ overkill=\d+ taken5=\S+ heal5=\d+ "
                         r"alive=\d)\s*$")
WHOLE_WAY = ("raz_stall_near", "raz_near_samples", "stall_samples")
SHARED = "a second instance was open, so its plan counters cannot tell how far it got"
# The lines of one boss's pulls that don't name him: Gravity Strike (76561) is Corla's, and so are the Dark Commands in
# the mech line, which have a number, 0 too, only once she is killed. A log from before 2026-12-25 lacks them. The roar
# line is written in Beauty's pull alone. A stage line names the boss that a start behind the entrance leads to.
OWN_LINES = {boss: rf"dojo_brc_(?:{boss}|stage .*\bfrom=brc-{boss})" for boss in BOSSES} | {
    "corla": r"dojo_brc_(?:beam|unbeamed|stage .*\bfrom=brc-corla|flat .*\bspell=76561|"
             r"mech .*\bdark_command_casts=(?!na(?:\s|$))\S*)",
    "beauty": r"dojo_brc_(?:beauty|roar|stage .*\bfrom=brc-beauty)"}
# The lines that tell how far a run got, and the fields that say so (gates.torn).
LINES = {"brc_encounter": "boss event ms", "dojo_brc_fight": "boss pull result ms", "dojo_brc_end": "boss result ms",
         "dojo_brc_state": "boss trash m", "dojo_brc_death": "boss killer taken5 heal5",
         "dojo_brc_trash": "boss event entry spawn", "dojo_brc_beam": "post stacks left_ms",
         "dojo_brc_flat": "spell amount", "dojo_brc_stage": "from", "dojo_brc_romogg": "result ms",
         "dojo_brc_unbeamed": "pull", "dojo_brc_karsh": "pull", "dojo_brc_beauty": "pull", "dojo_brc_obsidius": "pull",
         "dojo_brc_roar": "instance pull ms tank heal",
         **dict.fromkeys(("dojo_brc_chain", "dojo_brc_window", "dojo_brc_spill", "dojo_brc_skull",
                          "dojo_brc_skull_hit", "dojo_brc_skull_landed"), "pull")}  # Rom'ogg's
# The bosses' entries, and beside them the mobs that cannot be fought without their boss: Corla's kneeling zealots and
# Karsh's Bound Flames. Beauty's puppies can, evolved zealots patrol the caverns, and a pulled shadow may not wake
# Obsidius (NO_PROOF in tests/test_judge_traces.py): none of them proves its boss.
ENTRIES = {"romogg": 39665, "corla": 39679, "karsh": 39698, "beauty": 39700, "obsidius": 39705}
MET = {entry: boss for boss, entry in ENTRIES.items()} | {
    50284: "corla", 50417: "karsh"}
# What a run that ended before Rom'ogg never met: those, and the mobs behind him that prove no boss.
BEHIND_ROMOGG = frozenset({*MET, 39987, 40008, 40011, 40013, 40015, 40817})
# The bars that leave a run out of a boss's fight, and whose (g.both_say).
LEAVES = {**dict.fromkeys(("G4", "G5", "G6"), BOSSES), "G7": ("romogg", "corla", "karsh", "obsidius"),
          "C3": ("obsidius",), "C4": ("corla",), "C5": ("corla", "karsh"), "C9": ("corla",)}
ORDER = ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10",
         "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9")

ENCOUNTER = {"boss": "boss", "event": ("engage", "wipe", "done"), "ms": "count", "alive": "count", "deaths": "count"}
FIGHT = {"boss": "boss", "pull": "count1", "result": ("kill", "wipe"), "ms": "count", "tank_loss_pct_s": "rate"}
MECH = {name: "flag" if name in FLAGS else "count|na" if name in PLAN_COUNTERS else "count" for name in MECH_COUNTERS}
POOL = {"pool": "count", "spawned": "count", "limit": "count", "entries": "ids"}
FLAT = {"spell": "count", "amount": "int"}
BEAM = {"instance": "count", "pull": "count1", "member": "count", "post": "flag", "stacks": "count", "left_ms": "count",
        "back_ms": "int", "ended": ("back", "over"), "died": "flag", "feared": "flag"}
BEAM_LEAVE_STACKS, BEAM_AURA_MS, BEAM_BACK_MS = 70, 15000, 20000
ROMOGG = {"instance": "count", "pull": "count1", "result": ("kill", "wipe"), "ms": "count", "clock": ("cfh", "tick"),
          **dict.fromkeys(("helpers", "helpers_fighting", "chains", "chains_killed", "skull_begun", "skull_landed",
                           "skull_hits"), "count"),
          **dict.fromkeys(("chain_bots", "run_bots", "stuck_bots"), "count|na"), "danger_yd": "count"}
COUNTERS = ("skull_hits", "zealots_evolved", "zealot_unbeamed_s_max", "mind_controlled", "stall_samples",
            "flicker_max_10s")  # behind the bars that want a 0 or little
NOT_COUNTED = ("flicker_max_10s was never above 0 in this build: its count over ten seconds is shown only by the native "
               "unit tests (BrcFlicker...), in no world")
ACCEPTED = "accepted as an exception (PM, 2026-12-31)"  # and that is said where it passes all the same
UNBEAMED_S, SLOW_RUNS = 15, 2
RAZ_NEAR_S = 3  # C1: the one recorded kill of Rom'ogg with a reading beside Raz had 4 s of it
# The spells its observer counts as hits: Magma Blast, Berserker Charge, Little Big Flame Breath, Heat Wave, Karsh's
# Cleave, which is the original game's, and the Skullcracker's blow, which 75543 triggers.
COUNTED_HITS = (76070, 76030, 76665, 75851, 15284, 75428)
# Any line that tells of a player hit by the Skullcracker's blow (75428), glued to other text or not.
SKULL_HIT = re.compile(r"brc_(?:skull_hit(?:\s|$)|skull_landed .*\b(?:hits|killed)=[1-9]|"
                       r"romogg .*\bskull_hits=[1-9]|death .*\bspell:75428\b)")
STIM = {"wipe": {"obsidius_attackable": "flag", "engaged": "flag", "forced": "count"},
        "restart": {"obsidius_attackable": "flag", "engaged": "flag", "forced": "count"},
        "quickkill": {"boss": "boss", "auras_left": "count"},
        "puppy": {"beauty_out": "flag", "pulls": "count"},
        "xp": {"member": "count|na", "level": "count", "gained": "count", "gained5": "count|na", "needed": "count1",
               "dead_kills": "count", "paying_kills": "count|na"}}
XP_LATER = ("member", "gained5", "paying_kills")  # the xp line's fields since 2026-12-24
XP_MEMBERS = frozenset(range(1, 6))

MAP_LINE = map_line(645)


_raw = g.raw
whole_line = g.whole_line
_whole = g.whole


def _typed(raw: dict[str, str], schema: dict, tag: str) -> dict:
    return g.typed(raw, schema, tag, BOSSES)


def _rows(lines, tag: str, schema: dict) -> list[dict]:
    return g.rows(lines, tag, schema, BOSSES)


def _mech(lines) -> dict:
    """The one mech line among these."""
    rows = _rows(lines, "dojo_brc_mech", {k: kind for k, kind in MECH.items() if k not in MECH_LATER})
    if len(rows) != 1:
        raise Malformed("dojo_brc_mech: missing" if not rows else "dojo_brc_mech: twice")
    return rows[0] | g.apart(_raw(lines, "dojo_brc_mech")[0], {k: MECH[k] for k in MECH_LATER})


def romogg_lines(lines) -> list[dict]:
    """Every whole dojo_brc_romogg line among these, read. One that is cut, glued to other text or damaged is none."""
    found = []
    for line in lines:
        if whole_line(line, "dojo_brc_romogg"):
            with contextlib.suppress(Malformed):
                found += _rows([line], "dojo_brc_romogg", ROMOGG)
    return found


def told_apart(lines) -> dict[str, int] | None:
    """What shows that Go and Stuck are told apart on their way in: a line with bots told to run and bots told that they
    are stuck. `na`, a second instance's, tells nothing."""
    return next(({name: row[name] for name in ("run_bots", "stuck_bots")} for row in romogg_lines(lines)
                 if row["run_bots"] and row["stuck_bots"]), None)


@dataclass
class _Parsed:
    run: Run
    early: bool = False  # it ended before the first boss, so no encounter line is missing (gates.leave_out_early)
    no_encounter: bool = False
    bad: dict[str, str] = field(default_factory=dict)
    killed: int | None = None
    duration: int | None = None
    deaths: int | None = None
    done: dict[str, dict] = field(default_factory=dict)
    engaged: set[str] = field(default_factory=set)
    wiped: set[str] = field(default_factory=set)
    unended: set[str] = field(default_factory=set)  # the bosses with a pull whose end no script line tells
    kills: dict[str, dict] = field(default_factory=dict)
    mech: dict = field(default_factory=dict)
    pools: dict[int, dict] = field(default_factory=dict)
    flats: list[dict] = field(default_factory=list)
    named: set[str] = field(default_factory=set)  # the bosses that a line names or that have one of their own
    told: set[str] = field(default_factory=set)  # those and the ones a mob's entry in any line tells of
    dead: set[str] = field(default_factory=set)  # those whose death one tells of
    torn: bool = False  # whether a line that may have told of one can't be read (gates.torn)

    @classmethod
    def of(cls, run: Run, early: bool = False) -> "_Parsed":
        p = cls(run, early)
        for kind, step in (("record", p._record), ("encounter", p._encounter), ("fight", p._fight),
                           ("mech", p._mech), ("pool", p._pool), ("flat", p._flat)):
            if run.no_lines is not None and kind != "record":
                p.bad[kind] = run.no_lines
                continue
            try:
                step()
            except Malformed as e:
                p.bad[kind] = str(e)
        p.unended = g.unended(run.lines, "brc_encounter", "dojo_brc_fight")
        p.named = g.told(run.lines, "brc", {}, own=OWN_LINES)
        p.told = p.named | g.told(run.lines, "brc", MET)
        p.dead = g.dead(run.lines, "brc", ENTRIES)
        p.torn = g.torn(run.lines, "brc", BOSSES, LINES)
        return p

    def _record(self):
        got = g.read_record(self.run, ENTRIES)
        if got is not None:
            self.killed, self.duration, self.deaths = got

    def _encounter(self):
        rows = _rows(self.run.lines, "brc_encounter", ENCOUNTER)
        if not rows and not self.early:
            self.no_encounter = True
            raise Malformed("brc_encounter: missing")
        for r in rows:
            boss, event = r["boss"], r["event"]
            if event == "done":
                if boss in self.done:
                    raise Malformed("brc_encounter: done twice")
                self.done[boss] = r
            (self.engaged if event == "engage" else self.wiped if event == "wipe" else set()).add(boss)

    def _fight(self):
        if "encounter" in self.bad:
            raise Malformed("dojo_brc_fight: brc_encounter unusable")
        seen = set()
        for r in _rows(self.run.lines, "dojo_brc_fight", FIGHT):
            key = (r["boss"], r["pull"])
            if key in seen or (r["result"] == "kill" and r["boss"] in self.kills):
                raise Malformed("dojo_brc_fight: twice")
            seen.add(key)
            if r["result"] == "kill":
                self.kills[r["boss"]] = r
        if set(self.kills) != set(self.done):
            raise Malformed("dojo_brc_fight: kill lines do not match the done lines")

    def _mech(self):
        self.mech = _mech(self.run.lines)

    def _pool(self):
        rows = _rows(self.run.lines, "dojo_brc_pool", POOL)
        if not rows:
            raise Malformed("dojo_brc_pool: missing")
        for r in rows:
            if r["pool"] in self.pools:
                raise Malformed("dojo_brc_pool: twice")
            if r["limit"] == 0 or len(r["entries"]) != r["spawned"]:
                raise Malformed("dojo_brc_pool: entries do not match spawned, or no limit")
            self.pools[r["pool"]] = r

    def _flat(self):
        self.flats = _rows(self.run.lines, "dojo_brc_flat", FLAT)

    def cleared(self) -> bool | None:
        """True or False for a judged run, None when its record is unusable. Never True once the party regrouped."""
        if self.run.crashed or self.run.manual or g.has_regrouped(self.run):
            return False
        if "record" in self.bad:
            return None
        return self.killed == 5 and self.duration <= CLEAR_LIMIT_S

    def before_romogg(self):
        """Malformed, with the reason, unless dungeon-clear's record and the log both say that the run ended before the
        first boss: the pools' lines, which open a run, and the mech line whole, every count of a fight 0, and no line
        but those of the way to him."""
        g.met_no_boss(self.run, BEHIND_ROMOGG, 0, ENTRIES)
        if "pool" in self.bad or len(self.pools) != POOL_COUNT:
            raise Malformed(f"not its {POOL_COUNT} pool lines")
        if "mech" in self.bad:
            raise Malformed("no usable mech line")
        if told := [k for k, v in self.mech.items() if v is None or v and k not in WHOLE_WAY]:
            raise Malformed(f"its {told[0]} reads {self.mech[told[0]]}")
        if told := [boss for boss in BOSSES if self.traced(boss)]:
            raise Malformed(f"a line of its log tells of {told[0]}")
        g.no_more(self, "brc", EARLY_LINES, BEHIND_ROMOGG)

    def lost(self, boss: str, seen: bool) -> bool:
        """Whether a boss not seen in the lines may only have lost them: the record counts more kills than they do,
        names his or can't be read, nor can a line that may tell of him, another one still tells of his death, or of him
        while no encounter line does, the run fought a boss behind him, or its plan counters read na: no mask says here
        that he was never killed."""
        late = g.late(self)
        return not seen and boss not in late and (
            self.torn or self.killed is None or self.killed > len(self.done) + len(late) or self.plans_shared()
            or any(MET.get(entry) == boss for entry in g.killed(self.run.record))
            or boss in self.dead or (self.traced(boss) and boss not in self.engaged | self.wiped)
            or any(self.traced(b) or self.recorded(b) for b in BOSSES[BOSSES.index(boss) + 1:]))

    def recorded(self, boss: str) -> bool:
        """Whether dungeon-clear's record names the boss or a mob of his (MET): as an opponent, a pull or a kill."""
        return any(MET.get(entry) == boss for entry in g.met(self.run.record))

    def traced(self, boss: str, by_entry: bool = True) -> bool:
        """Whether anything tells of a pull of the boss: a line that names him or a mob of his (MET), torn or not and
        in whatever pull, one of his own, or one of his counts."""
        return boss in (self.told if by_entry else self.named) or any(self.mech.get(k) for k in COUNTED.get(boss, ()))

    def plans_shared(self) -> bool:
        """Whether a plan counter reads na, for a second instance was open. It could not be read, so the run is never
        left out as one that did not get somewhere (PM, 2026-12-25)."""
        return any(self.mech.get(k, 0) is None for k in PLAN_COUNTERS)

    def hit_uncounted(self) -> bool:
        """Whether a line tells of a Skullcracker's hit though the count says that there was none."""
        return not self.mech["skull_hits"] and any(SKULL_HIT.search(x) for x in self.run.lines)

    def left_a_post(self) -> bool:
        """Whether a beam line, torn or glued to other text or not, may tell of a post holder's leave at 70 stacks."""
        return any(re.search(r"brc_beam(?:\s|$)", x) and not re.search(r"\bpost=0\s|\bstacks=[0-6]?\d\s", x)
                   for x in self.run.lines)

    def clear_problem(self) -> str:
        return self.bad["record"]


_problem, _every, _gate = g.problem, g.every, g.gate


def _set_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of, fail_first: bool = False) -> Gate:
    return g.set_gate(name, runs, SET_82, kinds, parts_of, fail_first)


def _unproven(p: _Parsed, boss: str) -> str | None:
    """Why a run without the boss's kill isn't shown by its lines and its record to have ended before it, or None."""
    if p.lost(boss, False):
        return g.TORN if p.torn else f"{boss}'s lines may be lost"
    return g.unsaid(p, boss, BOSSES[BOSSES.index(boss) + 1:], MET, p.engaged | p.wiped)


def _late_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of) -> Gate:
    """A set bar under rule E: parts_of(read runs, unread count). A run missing one of its kinds is unread and named;
    each part says what that leaves of it. A known fail beats no data."""
    if len(runs) != SET_82:
        return Gate(name, "no data", _problem(runs, SET_82, kinds))
    read = [p for p in runs if not any(k in p.bad for k in kinds)]
    why = _problem(runs, SET_82, kinds)
    return _gate(name, parts_of(read, len(runs) - len(read)) + ([(True, why)] if why else []), fail_first=True)


def _reached(count: int, label: str, missing=()):
    """Rule E's floor: a clean reading needs READ_82 of set A's runs. `missing` holds the other runs' numbers."""
    return (True if count >= READ_82 else None, label.format(f"{count}/{SET_82} runs (needs {READ_82})")
            + (f", not run {' '.join(map(str, missing))}" if missing else ""))


def _every_kill(runs: list[_Parsed], unread: int, boss: str, ok, label: str, among=lambda p: True) -> list:
    """A bar over every kill of a boss, or over those `among` them that tested it."""
    kills = [p for p in runs if boss in p.done]
    unread += sum(1 for p in runs if p.lost(boss, boss in p.done))
    return [_reached(len(kills), f"{boss} killed in {{}}"), _every([p for p in kills if among(p)], ok, label, unread)]


def _counted(runs: list[_Parsed], unread: int, ok, need: int, label: str):
    """`need` of the ten runs: an unread one isn't clean, and leaves the bar no data only if it could decide it."""
    good = sum(1 for p in runs if ok(p))
    detail = f"{label} {good}/{len(runs)} (needs {need})" + (f", {unread} unread" if unread else "")
    return True if good >= need else False if good + unread < need else None, detail


def _load(boot, ids: LoadIds) -> Gate:
    return g.load(boot, ids, LOAD_COUNTS, 645, "Blackrock Caverns")


def _clears(name: str, runs: list[_Parsed], size: int, need: int) -> Gate:
    return g.clears(name, runs, size, need)


def _fight_length(runs: list[_Parsed]):
    return g.fight_length(runs, BOSSES, WINDOWS_MS, MIN_KILL_MS)


def _deaths(runs: list[_Parsed]):
    return g.deaths(runs, BOSSES)


def _not_trivial(runs: list[_Parsed]):
    return g.not_trivial(runs, BOSSES, 3)


def _mechanics(runs: list[_Parsed], unread: int, most: dict | None = None):
    """G7. `most`: what the build's lines show of each count (gate rule H)."""
    m = lambda p, k: p.mech[k]  # noqa: E731
    most = most or {}
    clean = lambda p: "romogg" in p.done and m(p, "skull_casts") >= 1 and m(p, "skull_hits") == 0  # noqa: E731
    skull, detail = _counted(runs, unread + (torn := sum(1 for p in runs if clean(p) and p.hit_uncounted())),
                             lambda p: clean(p) and not p.hit_uncounted(), 8, "Skullcracker cast, nobody hit")
    if torn:
        detail += f", {torn} with a hit that skull_hits lacks"
    return [
        *_every_kill(runs, unread, "romogg", lambda p: m(p, "chain_first") == 1,
                     "chains killed first in Rom'ogg kills with a chain up", lambda p: m(p, "chain_up") == 1),
        g.shown((skull, detail), most, "skull_hits"),
        g.shown(_counted(runs, unread, lambda p: "corla" in p.done and m(p, "zealots_evolved") == 0, 8,
                         "no zealot evolved"), most, "zealots_evolved", "zealot_unbeamed_s_max"),
        g.shown(_counted(runs, unread, lambda p: "corla" in p.done and m(p, "mind_controlled") == 0, 9,
                         "nobody mind-controlled"), most, "mind_controlled"),
        *_every_kill(runs, unread, "karsh", lambda p: m(p, "karsh_armour") >= 1, "Karsh's armour broken"),
        *_every_kill(runs, unread, "obsidius", lambda p: m(p, "obsidius_69") >= 1 and m(p, "obsidius_34") >= 1,
                     "both Obsidius transformations"),
        _counted(runs, unread, lambda p: "corla" in p.done and m(p, "dark_command_interrupts") >= 1, 8,
                 "Dark Command interrupted"),
    ]


def _stim(stimuli: dict, name: str) -> tuple[list[dict] | None, str]:
    """Every line given for one stimulus, typed; a line naming another stimulus (or none), or an xp line at any level
    but XP_LEVEL, is malformed."""
    return g.stim(stimuli, name, "dojo_brc_stim", STIM, XP_LEVEL, BOSSES)


def _wipe_restart(stimuli: dict) -> Gate:
    parts = []
    for name in ("wipe", "restart"):
        rows, why = _stim(stimuli, name)
        if rows is None:
            parts.append((None, why))
            continue
        good = sum(1 for s in rows if s["obsidius_attackable"] == 1 and s["engaged"] == 1)
        parts.append((good == len(rows), f"{name}: attackable and engaged in {good}/{len(rows)}, pulls forced "
                                         f"{sum(s['forced'] for s in rows)}"))
    return g.gate("G8", parts, fail_first=True)


def _quick_kill(stimuli: dict) -> Gate:
    """An aura left by any quick kill fails the bar, whatever boss has none."""
    rows, why = _stim(stimuli, "quickkill")
    if rows is None:
        return Gate("G9", "no data", why)
    missing = [b for b in BOSSES if b not in {s["boss"] for s in rows}]
    left = {b: max(s["auras_left"] for s in rows if s["boss"] == b) for b in BOSSES if b not in missing}
    return Gate("G9", "fail" if any(left.values()) else "no data" if missing else "pass",
                (f"no quick kill of {', '.join(missing)}; " if missing else "")
                + f"{len(rows)} quick kills, most auras left: " + " ".join(f"{b}={n}" for b, n in left.items())
                + "".join(f"; {b}: nothing to check" for b in NOTHING_TO_CHECK))


def _xp_line(line: str) -> str:
    """An xp line with na for each later field that is missing or unreadable, so that neither hides another member's
    fail. The names are found as the parser finds them, or one would be written twice."""
    names = {name for name, _ in FIELD.findall(line)}
    line = FIELD.sub(lambda m: m[0] if m[1] not in XP_LATER or COUNT.fullmatch(m[2]) else f"{m[1]}=na", line)
    return line + "".join(f" {name}=na" for name in XP_LATER if name not in names)


def _xp(stimuli: dict) -> Gate:
    """G10: the share as if five were alive inside 30-36%, for every member there and alive at every paid kill (the
    owner's decision of 2026-12-24). What each was paid is printed, and so are those left out. The lines name five
    different members; a missing one's, and a field or a line that cannot be read, is no data, unless a judged one
    already fails, and with nobody to judge the bar is no data."""
    rows, torn = [], []
    for line in stimuli.get("xp", ()):
        got, why = _stim({"xp": [_xp_line(line)]}, "xp")
        if got:
            rows += got
        elif "dojo_brc_stim" in line:
            torn.append(why)
    if not rows:
        return g.xp(None, torn[0] if torn else "no xp stimulus", "G10")

    def share(s):
        return f"{100 * s['gained'] / s['needed']:.3f}%"
    alive = [s for s in rows if not s["dead_kills"]]
    read = [{**s, "gained": s["gained5"]} for s in alive if s["gained5"] is not None]
    five = g.xp(read or None, "no share of five to judge" if alive else "nobody was alive at every paid kill", "G10")
    problems = [*torn]
    for name, key in (("share of five", "gained5"), ("paying kills", "paying_kills")):
        unread = sum(1 for s in rows if s[key] is None)
        if unread:
            problems.append(f"no {name} in {unread}/{len(rows)} lines")
    members = {s["member"] for s in rows}
    if len(rows) != len(XP_MEMBERS) or members != XP_MEMBERS:
        problems.append(f"xp lines for {len(XP_MEMBERS & members)} of {len(XP_MEMBERS)} members ({len(rows)} lines)")
    dead = ", ".join(f"{share(s)} missed {s['dead_kills']}"
                     + (f" of {s['paying_kills']}" if s["paying_kills"] is not None else "")
                     for s in rows if s["dead_kills"])
    return Gate("G10", "no data" if problems and five.verdict == "pass" else five.verdict, "; ".join(
        [five.detail, *([f"paid {' '.join(map(share, alive))}"] if alive else []), *problems,
         *([f"left out, dead or absent at a paid kill: {dead}"] if dead else [])]))


def _puppy(stimuli: dict) -> Gate:
    rows, why = _stim(stimuli, "puppy")
    if rows is None:
        return Gate("C8", "no data", why)
    good = sum(1 for s in rows if s["beauty_out"] == 1 and s["pulls"] == 2)
    return Gate("C8", "pass" if good == len(rows) else "fail", f"Beauty out after both pulls in {good}/{len(rows)}")


def shows(line: str) -> dict[str, float]:
    """What a whole line shows to be above 0 (gate rule H): these counts of the mech line, and Go and Stuck told apart
    in Rom'ogg's."""
    if whole_line(line, "dojo_brc_mech"):
        with contextlib.suppress(Malformed):
            row, = _rows([line], "dojo_brc_mech", MECH)
            return {name: row[name] for name in COUNTERS if row[name]}
    return told_apart([line]) or {}


# S3 pulls each boss once, S2 Obsidius after the restart; its prep and S4 fight no boss to an end. S1 pulls Obsidius
# twice, but one end is asked for, the second pull's, in which the fixture leaves: the first can't be seen for sure, as
# the fixture dies as soon as he has engaged (11 to 39 ms in the six recorded runs) and the observer reads once a second.
INSTANCE = g.Instance(
    tags=("dojo_brc_pool", "dojo_brc_mech"), shows=shows, end="dojo_brc_end", fields={**g.PULL_END, "raz": "count"},
    bosses=BOSSES,
    engaged={"wipe": (("obsidius",),), "quickkill": tuple((boss,) for boss in BOSSES), "puppy": ((),),
            "restart-prep": ((),), "restart": (("obsidius",),)},
    left={"wipe": "obsidius"},
    reads={"G8": ("wipe", "restart-prep", "restart"), "G9": ("quickkill",), "C8": ("puppy",)})


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    """G8, G9, G10 and C8 from the stimuli's lines and their instances' alone, as judge() has them: the stimulus
    runner's verdicts."""
    return g.ended([_wipe_restart(stimuli), _quick_kill(stimuli), _xp(stimuli), _puppy(stimuli)], stimuli, INSTANCE)


def xp_lines(runs: list[Run], cap: int) -> tuple[list[str], str]:
    """S5's xp lines for judge()'s stimuli["xp"], from the runs' spans (the observer writes one for each player who
    entered at XP_LEVEL, before the mech line), and why there are none. Below cap XP_LEVEL + 1 a clear at XP_LEVEL gains
    nothing to judge: no lines, so G10 is no data, never a fail. A line the contract refuses is kept, so the judge
    refuses it in turn."""
    return g.xp_lines(runs, cap, "dojo_brc_stim", XP_LEVEL)


def cleared(run: Run) -> bool | None:
    """A clear as G2 and G3 count it: all five bosses within the clear limit, never a crashed or manual run nor one
    whose party regrouped; None when the record is unusable."""
    return _Parsed.of(run).cleared()


def _late_returns(runs: list[_Parsed]) -> str:
    """How many returns to a beam from 70 stacks took over 20 s, and how many of those were feared or dead on the way:
    printed beside C4, never judged. A return her fight's end cut short lasted from the aura's end to that."""
    late, reported, unread = [], 0, []
    for number, p in enumerate(runs, 1):
        try:
            leaves = [x for x in _rows(p.run.lines, "dojo_brc_beam", BEAM) if x["stacks"] >= BEAM_LEAVE_STACKS]
            fights = {x["pull"]: x["ms"] for x in _rows(p.run.lines, "dojo_brc_fight", FIGHT) if x["boss"] == "corla"}
            took = [x["back_ms"] if x["ended"] == "back" else fights[x["pull"]] - x["left_ms"] - BEAM_AURA_MS
                    for x in leaves]
        except (Malformed, KeyError):
            unread.append(str(number))
            continue
        reported += len(leaves)
        late += [x for x, ms in zip(leaves, took) if ms > BEAM_BACK_MS]
    if unread:
        return f"returns over 20 s: unreadable in run {' '.join(unread)}"
    causes = f" ({sum(x['feared'] for x in late)} feared, {sum(x['died'] for x in late)} died)" if late else ""
    return f"returns over 20 s: {len(late)} of {reported} reported{causes}"


def _checklist(runs: list[_Parsed], most: dict, both: list[_Parsed], told: dict | None) -> dict[str, Gate]:
    """C1 to C7 and C9. `most`: what the build's lines show of each count (gate rule H); `both`: both sets' runs; `told`:
    what shows Go and Stuck told apart (told_apart)."""
    m = lambda p, k: p.mech[k]  # noqa: E731
    number = {id(p): i for i, p in enumerate(runs, 1)}
    gates = {}

    def raz(rs, unread):
        # Read with five kills in its record and in its lines, in time or not; with five in only one of them it is
        # unread (PM, 2026-12-31). Only a clear counts toward the nine, and none after a regroup.
        five = {id(p): (p.killed == len(BOSSES), len(p.done) + len(g.late(p)) == len(BOSSES)) for p in rs}
        whole = [p for p in rs if p.cleared() or all(five[id(p)])]
        near = [p for p in whole if m(p, "raz_stall_near") or (m(p, "raz_near_samples") or 0) >= RAZ_NEAR_S]
        away = len(whole) - len(near)
        ok, detail = _every(near, lambda p: m(p, "raz_stall_near") == 0, "no stall beside Raz", unread + away)
        if away:
            detail += f", {away} under {RAZ_NEAR_S} s beside him"
        odd = [f"run {number[id(p)]}" for p in rs if "encounter" in p.bad or len(set(five[id(p)])) > 1]
        return [_reached(sum(1 for p in rs if p.cleared()), "cleared in {}"),
                *([(None, f"the lines and the record of {', '.join(odd)} don't agree on five kills")] if odd else []),
                _every(whole, lambda p: m(p, "raz_area2") == 1, "Raz in area 2 before Obsidius", unread),
                g.stalls((ok, detail), most, both)]
    gates["C1"] = _late_gate("C1", runs, ("record", "mech"), raz)

    def released(rs):
        known = [m(p, "tank_released") for p in rs if m(p, "tank_released") is not None]
        if len(known) < len(rs):
            return (True, f"tank released for no free spot: no data in {len(rs) - len(known)}/{len(rs)} runs, "
                          f"{sum(known)} times in the others")
        return True, f"tank released for no free spot {sum(known)} times"
    gates["C2"] = _late_gate("C2", runs, ("encounter", "mech"), lambda rs, unread: [
        _counted(rs, unread, lambda p: "karsh" in p.done and m(p, "karsh_stacks_max") >= 5, 8, "5 stacks of 75846"),
        released(rs)])

    def wardens(rs, unread):
        rs, left = g.before_regroup(rs, "obsidius")
        read, torn, shown, missing = [], [], [], []
        for p in rs:
            dead, traced = m(p, "wardens_dead_at_engage"), p.traced("obsidius")
            if "obsidius" in p.engaged:
                read.append(dead)
            elif traced or p.recorded("obsidius") or p.lost("obsidius", False):
                # There without an engage line: only a breach counts, and only where the log tells of him. A pull that
                # dungeon-clear's record names may never have been made.
                torn.append(f"run {number[id(p)]}: " + (
                    "Obsidius's engage line is lost" if traced else SHARED if p.plans_shared() else
                    "dungeon-clear's record names Obsidius, its lines don't" if p.recorded("obsidius") else
                    g.TORN if p.torn else
                    "no usable record tells whether it reached Obsidius" if "record" in p.bad else
                    "Obsidius's engage line is lost") + f" (wardens dead at his engage: {dead})")
                # The count is 0 without an engage too, and a mob's entry alone doesn't tell of one.
                shown += [dead] if dead < 7 and p.traced("obsidius", by_entry=False) else []
            else:
                missing.append(number[id(p)])
        return [_reached(len(read), "Obsidius reached in {}", missing),
                _every(read + shown, lambda dead: dead >= 7, "seven wardens dead before Obsidius",
                       unread + len(torn) - len(shown)),
                *((None, why) for why in torn), *left]
    gates["C3"] = _late_gate("C3", runs, ("encounter", "mech"), wardens)

    def beams(rs, unread):
        everyone = rs
        rs, out = g.before_regroup(rs, "corla")

        def longest(field):
            return max((m(p, field) for p in rs), default=0)
        left = [p for p in rs if m(p, "beam_left")]
        torn = [(number[id(p)], "a beam line tells of a leave that its count lacks" if p.left_a_post() else
                 SHARED if p.plans_shared() else g.TORN)
                for p in rs if not m(p, "beam_left") and (p.left_a_post() or p.plans_shared() or p.torn)]
        slow = sum(1 for p in rs if m(p, "zealot_unbeamed_s_max") > UNBEAMED_S)
        idle = len(everyone) - len(rs) + sum(1 for p in rs if m(p, "zealot_unbeamed_s_max") <= UNBEAMED_S
                                             and not m(p, "post_turns"))
        instant = sum(1 for p in left if not m(p, "beam_return_s_max"))  # it rounds up: 0 means that nobody read it
        back, detail = _every([p for p in rs if m(p, "beam_return_s_max")],
                              lambda p: m(p, "beam_return_s_max") <= BEAM_BACK_MS // 1000, "back in a beam within 20 s",
                              unread + instant)
        if instant:
            detail += f", {instant} with a leave and a return of 0 s"
        return [_reached(len(left), "a post holder left at 70 stacks in {}",
                         [number[id(p)] for p in rs if not m(p, "beam_left")]),
                *((None, f"run {n}: {why}") for n, why in torn),
                (back, detail),
                g.shown((False if slow > SLOW_RUNS else None if slow + idle + unread > SLOW_RUNS else True,
                         f"a zealot unbeamed over {UNBEAMED_S} s in {slow}/{len(everyone)} runs (max {SLOW_RUNS}), "
                         f"{idle} more without a post turn"), most, "zealot_unbeamed_s_max"),
                (True, f"left at 70 from a post {sum(m(p, 'beam_left') for p in rs)}, longest "
                       f"{longest('beam_return_s_max')} s; others {sum(m(p, 'beam_left_other') for p in rs)}, longest "
                       f"{longest('beam_return_other_s_max')} s"),
                (True, "post turns a run " + " ".join(str(m(p, "post_turns")) for p in everyone)),
                (True, _late_returns(everyone)), *out]
    gates["C4"] = _late_gate("C4", runs, ("mech",), beams)

    def flicker(rs):
        loud = sum(1 for p in rs if (m(p, "flicker_max_10s") or 0) > 3)
        if loud:
            return [(False, f"over 3 Go/Stuck changes in 10 s in {loud}/{len(rs)} runs")]
        if unread := _problem(rs, SET_82, ("encounter",)):  # only now: a flicker seen fails whatever else is missing
            return [(None, unread)]
        for i, p in enumerate(rs, 1):
            if any(m(p, k) is None for k in ("flicker_max_10s", "beam_plans", "karsh_plans")):
                return [(None, f"run {i}: a second instance was open, so its plans are nobody's")]
        rest, left = g.before_regroup(rs, "corla", "karsh")
        heard = [p for p in rest if {"corla", "karsh"} <= p.engaged and m(p, "beam_plans") and m(p, "karsh_plans")]
        return [(True if len(heard) >= READ_82 else None,
                 f"{len(heard)}/{len(rs)} runs fought Corla and Karsh with plans heard from both (needs {READ_82})"),
                (True, f"at most 3 Go/Stuck changes in 10 s {len(rs)}/{len(rs)}"),
                *([] if told else [(None, "no whole dojo_brc_romogg line of this build has run_bots and stuck_bots above "
                                          "0")]), *left]
    gates["C5"] = _set_gate("C5", runs, ("mech",), flicker)
    if not most.get("flicker_max_10s"):
        gates["C5"].detail += f"; {NOT_COUNTED}" + (f"; {ACCEPTED}" if gates["C5"].verdict == "pass" else "")

    problem = _problem(runs, SET_82, ("flat",))
    if problem:
        gates["C6"] = Gate("C6", "no data", problem)
    else:
        seen: dict[int, set[int]] = {s: set() for s in FLAT_SPELLS}
        for p in runs:
            for f in p.flats:
                if f["spell"] in seen:
                    seen[f["spell"]].add(f["amount"])
        gates["C6"] = Gate("C6", "report", " ".join(
            f"{s}=" + (",".join(str(a) for a in sorted(v)) if v else "none") for s, v in seen.items()))

    def pools(rs):
        if len({frozenset(p.pools) for p in rs}) != 1:
            return [(None, "runs report different pools")]
        short = sum(1 for p in rs if any(x["spawned"] != x["limit"] for x in p.pools.values()))
        if not short and len(rs[0].pools) != POOL_COUNT:
            return [(None, f"{len(rs[0].pools)} pools in every run, not the installed rows' {POOL_COUNT}")]
        rolls: dict[int, list] = {}
        for p in rs:
            for pool, x in p.pools.items():
                rolls.setdefault(pool, []).append(x["entries"])
        repeats = sum(len(v) - len(set(v)) for v in rolls.values())
        return [(short == 0, f"{len(rs) - short}/{len(rs)} runs spawn every pool's limit; {len(rolls)} pools, "
                             f"repeats across runs {repeats}")]
    gates["C7"] = _set_gate("C7", runs, ("pool",), pools)
    gates["C9"] = _late_gate("C9", runs, ("encounter", "mech"), lambda rs, unread: _every_kill(
        rs, unread, "corla", lambda p: m(p, "beam_on_player") >= 1, "the beam on a player in it"))
    return gates


def judge(set_82: list[Run], set_80: list[Run], stimuli: dict[str, list[str]], boot: Boot | tuple[Boot, ...] | None,
          ids: LoadIds, named=()) -> list[Gate]:
    """Every gate, in ORDER. Set A (level 82) judges everything but G3; set B (level 80) judges G3 only. `boot` is the
    boot log from the world's start to the first run and its error and warning lines (None when there is no boot
    log), or the sets' every boot as a tuple (gates.load); a log that never reached World Initialized is no data.
    `named`: whole lines of other runs of this build and of its stimuli's instances, which only show that a counter
    counts."""
    a = [_Parsed.of(r) for r in set_82]
    a = g.leave_out_early(a, BOSSES[0], _Parsed.before_romogg, lambda p, early: _Parsed.of(p.run, early))
    b = [_Parsed.of(r) for r in set_80]
    most = g.seen(a + b, stimuli, shows, named)
    told = told_apart(line for lines in (*(p.run.lines for p in a + b), *stimuli.values(), named) for line in lines)

    def gates_of(a, b):
        return {
            "G1": _load(boot, ids), "G2": _clears("G2", a, SET_82, CLEARS_82),
            "G3": _clears("G3", b, SET_80, CLEARS_80),
            "G4": _set_gate("G4", a, ("encounter",), _fight_length),
            "G5": g.ends(_set_gate("G5", a, ("record", "encounter"), _deaths, True), a, "brc", BOSSES),
            "G6": _set_gate("G6", a, ("encounter", "fight"), _not_trivial),
            "G7": _late_gate("G7", a, ("encounter", "mech"), lambda rs, unread: _mechanics(rs, unread, most)),
            **{gate.name: gate for gate in stimulus_gates(stimuli)}, **_checklist(a, most, a + b, told),
        }
    gates = g.after_regroups(gates_of, (a, b), ENTRIES)
    return g.both_say([gates[n] for n in ORDER], a, LEAVES, _unproven)


summary = g.summary
