"""`realm sets`: a dungeon gate's sets (A, B and S5, or A and B) on a stopped dojo realm under the `dungeon-gate`
overlay, one runner for every dungeon's table (BRC, ToT, TJS and the Stonecore here; brc-dojo-gate.md sections 2c
and 3).

Each seed runs as its own one-run plan, `.dc test plan start <key> total=1 concurrent=1 level=L ilvl=I quality=epic
seed=S`: dungeon-clear seeds a plan's launch `seedBase + launched`, so seed S alone is the registered plan's run S, comp
included, and between runs the runner checks the owner, the world and the hard cap. The runner reads the plan's
`TESTPLAN <plan> launched <run>` and `TESTPLAN END <plan>` lines in DungeonClear.log. A seed is the sample's from its
launch: a run ends when its record reaches dc_testruns.jsonl (it must be the seed's: compSeed, level, gear and the
table's party rule); one past HARD_CAP_S from its plan is stopped (`.dc test plan stop <plan>`) and marked manual; a
world that dies under a launched run leaves it crashed (a failed run, not missing data), and the next boot goes on at
the next seed. A plan that ends with no launch (a refusal, a stall, no driver), a world that dies before the launch, no
launch within LAUNCH_WAIT_S, or a launched run whose setup failed before anybody of its party could be in the instance
(SETUP_FAULTS) is a setup fault, never a run: the seed runs again, and FAULTS_IN_ROW of them in a row stop the sets. A
setup that failed later, or at a stage the table does not name, is a lost run. No plan starts before the last one's END
line. A table with forces (TJS: the Lorewalker's story, R7) sends `.dojo <key> force <variant>` before each plan, and
its exact answer is required; after a setup fault or a failed setup in a world still up, `.dojo <key> force clear` must
answer `cleared` (a new world holds no force). Any other answer stops the sets, and the report keeps its code, never the
console's text. state.json keeps each seed's variant and each clear.

The stimuli (PM, 2026-12-24): their passes come from one report, the newest of the build or the one the run has already.
A newest one that ended with an error, left no report or was held is not sound: no set starts, and none stands in for
it, until a later sound one. A failing line counts from every stimulus run of the build, finished or not, older or
newer: it fails its gate and no set starts, until there is a build of other commits (`failing`). One of a held run
doesn't. For the passes a build is the whole source, layout and configs included; for a failing line its commits alone.
A dungeon with log_tags can leave a stimulus nobody could judge: void by its log, or its log never read. What it
reported may hold a failing line, so no set starts either until a person has read it and cleared the run by its name
(`uncleared`). One the runner's own guard stopped, for a game or for the owner, is only listed.

The machine's guard holds the world while a game runs, and first names each attempt it holds in the run's
guard-void.json (`voids`). Such an attempt is void whatever its result: a run moves from the state's `runs` to its
`voids`, a fault stays one but not for the row, and the seed runs again; VOIDS_PER_SEED voids of one seed stop the sets.
The file is read before each plan (so before proof decides), at a fault, when the sets settle and before `--judge`
judges. One that leaves open what was held starts nothing more, and every gate is no data; so does an older guard's
guard-notes.json that names a void with no such file beside it. A void stimulus run is never replaced by an older one:
no set starts, and a judgment has no stimuli, until they have run again.

Before each boot the live realm must read 0 players (presence.owner_offline), and again after each run: the owner
coming online stops the world and pauses the sets, and `--resume DIR` goes on with what is left. Then, the world still
stopped, the driver account (provision.DRIVER_ACCOUNT) is ensured: a stim's fixture restore puts back an auth schema
without it, and the native driver's own account creation is an async write whose lookup can fail. Each boot is a session
with its own directory: its boot log (Server.log and Errors.log as they stood before its first plan, G1 on every boot;
logs not written since the session began are none, and a session whose world wrote none is not a boot) and its
native logs, kept before the next boot overwrites them, even when the stop fails, and at resume when the runner died
before it kept them. Before the first boot: the table's `--sql-out` files
(`<data>/sql/<slug>.sql`, and its layers' read through G1's tables) give G1's ids, and every entry, guid and spell of
them must be in the dojo world, as must the table's `world_rows` (rows no G1 number names, or tells from older
ones); after each boot, the add-class pool must hold POOL_NEED characters of every class on the driver's side
(Alliance).

The judge runs once every set is done, from the run's directory alone (`rejudge`): each session's Server.log cut into
spans by the table's tags and paired with its runs' records, the boots, G1's ids, the stimuli of the newest stim report
of the same build, if that run is sound (the first one a judgment finds is kept; none is not) and S5's xp lines, from a
clear only, at the cap the run began under (a table without S5 reads its xp in set A's own lines). A table with
`s5_runs` gives its judge S5's runs whole, and the ids of its loot last: each had its row in the dojo world's
item_template before the first boot, or nothing started. Every run has its part of DungeonClear.log (`dc_spans`), or the
reason why not. A table whose counts for G1 are bound to the files they were taken from (`counted`) neither runs nor is
judged on other files (PM, 2026-12-31). state.json keeps the
run's records (written whole or not at all); report.json keeps ids and counts, each fault and failed setup with its
cause (`failed_setups`: the stage and the reason in dungeon-clear's words), and every other attempt of the build
(`attempts`), so that a stimulus or a set repeated until it passed is seen. No report is overwritten: the one before it
stays beside it under its own time.

`--seeds SET=N` (PM 2026-12-22, for a diagnostic such as BRC's round 0) runs only the named sets, each its first N
seeds. Such a run is partial in its state and its report for good: a resume keeps its seeds, a full run never resumes as
one, and every gate reads PARTIAL, never a verdict, so a release gate refuses its report.

`--mode proof` (PM 2026-12-24; `read`, the default, runs everything) starts no run once a set's clear bar is out of
reach: once the runs read as lost leave fewer than the clears it needs (the table's `clears`, its judge's constants). An
unread run is no clear, but never counts as lost. The stopped set and every later one start nothing more, on a resume
too; its clear gate (G2 or G3) fails, a gate over runs that did not happen is no data, and the others keep the judge's
verdict. A run keeps the mode it began in; one that was not stopped reports the same in both."""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import time
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import (basis, brc, gates, gear, ids, mysql, offline, presence, provision, rest, runs, stonecore, tjs, tott,
               trace, world)
from .found_run import SWITCH_ON
from .layout import LayoutError, read_conf
from .ra import RaError
from .stim import (CLEARED_FILE, LEEROY, STAMP, VOID_FILE, entered, label_of, missing_rows, read_hits, sql_path,
                   stimuli_of, undated, unjudged)

HARD_CAP_S = 3600  # brc-dojo-gate 2c: a run past it is stopped and marked manual
POLL_S = 30
START_TRIES = 20  # a plan refused (a plan still draining, the driver not ready) is asked again START_RETRY_S apart
START_RETRY_S = 15
STOP_WAIT_S = 300  # after `.dc test plan stop`, the run's teardown writes its record; and a plan's END after it
ROWS_UNKNOWN = "rows unknown"  # of a run from before its `source` had a hash over them
OTHER_ROWS = {"rows", ROWS_UNKNOWN}
OTHER_CONFIG = {"binary", "configs", "layout"}  # of what a run of this build differs in: its passes are none here
ANOTHER_RUN = "the run to resume was another dungeon's, another build's or another commit's; start a new one"
STIM_ABORTS = ("error", "verdict_error", "logs_error", "shutdown_error")  # stim.passed's: a report that did not finish
LAUNCH_WAIT_S = 600  # a plan not launched by then is stopped (dungeon-clear's own driver wait is 120 s)
GUARD_WAIT_S = 10  # the guard may name an attempt a moment after its world is gone
FAULTS_IN_ROW = 2  # plans in a row that never set up a run stop the sets: a systematic fault burns no seeds
SETUP_FAILED = "setup_failed"  # dungeon-clear's result for a run that ended before its party stood ready (FailSetup)
# Its stages (DcTestRunJob::StageName), and whether a setup that fails there is a setup fault (PM 2026-12-24): only
# while nobody of the party can be in the instance. In `teleporting` the tank stands there alone before the others are
# sent, and in `starting` they all do, so a death may be why. From then on, and at any other stage or none, it is a lost
# run: doubt never hides a loss.
SETUP_FAULTS = dict(spawning_bots=True, provisioning=True, grouping=True,
                    teleporting=False, starting=False, monitoring=False, lab=False, tearing_down=False)
OLD_SEEDS = dict(A=[*range(1, 11)], B=[*range(11, 16)], S5=[16])  # every table's, before state.json named its seeds
SAVE_TRIES = 5  # Windows refuses to replace a file while another process reads it: tried again SAVE_RETRY_S apart
SAVE_RETRY_S = 1
VOID_NOT_NOTED = "plan started, not in state.json"  # its word for a plan it read in the world's log alone
DC_CONF, PAUSE_KEY = "modules/mod_dungeon_clear.conf", "DungeonClear.TestRun.PauseGraceS"
VOIDS_PER_SEED = 3  # void attempts of one seed stop the sets, for the PM
VOID_LOSSES = ("lost", "crashed", "manual")  # a void attempt's result in the report: these, clear, fault or unread
NOTES_FILE = "guard-notes.json"  # what brc_void.py makes, after a run, of an older guard's log
LEDGERS = ("DC_TESTRUNS_FILE", "DC_TESTPLANS_FILE")  # dungeon-clear's overrides of where records and plans go
CLASSES = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11)
ALLIANCE = (1, 3, 4, 7, 11)  # playerbots' PrepareAddclassCache
POOL_NEED = 2
POOL_TRIES = 10  # a fresh realm's first boot may still be writing the pool: counted again POOL_RETRY_S apart
POOL_RETRY_S = 30
RUN_END = ("stopped", "preflight", "sessions")  # what a report says of a run's end that its state.json does not
RUN_ERRORS = ("error", "shutdown_error", "settle_error")  # a run that has one is never ok
PARTIAL = "partial run: no gate verdict"  # every gate of a --seeds run
MODES = ("read", "proof")  # everything runs, or nothing once a set's clear bar is out of reach
STOPPED = "stopped early"  # a gate over runs that proof kept from starting
CLEAR_GATES = {"A": "G2", "B": "G3"}
STARTED = re.compile(r"Test plan started: (\S+) ")
PLAN_LINE = re.compile(r"TESTPLAN (?:(\S+) launched \S+|END (\S+) )")  # the two lines that bound a run (plan_events)
ITEMS = "item_template"


@dataclass(frozen=True)
class SetSpec:
    name: str
    level: int
    ilvl: int
    seed: int  # the set's first
    total: int
    listed: tuple[int, ...] = ()  # the set's seeds in order, when they do not run on from the first
    worn: int | None = None  # the average item level its groups are expected to wear, when not the cap (ilvl) itself

    def __post_init__(self):
        if self.listed and (self.listed[0], len(self.listed)) != (self.seed, self.total):
            raise ValueError(f"set {self.name}: its list holds {len(self.listed)} seeds from {self.listed[0]}, not "
                             f"{self.total} from {self.seed}")

    def seeds(self) -> tuple[int, ...]:
        return self.listed or tuple(range(self.seed, self.seed + self.total))

    def command(self, key: str, seed: int) -> str:
        return f".dc test plan start {key} total=1 concurrent=1 level={self.level} ilvl={self.ilvl} " \
               f"quality={gear.QUALITY} seed={seed}"


@dataclass(frozen=True)
class Sets:
    key: str  # the dojo's name for the dungeon and the report's names; dungeon-clear's too, unless `token` is set
    label: str
    overlay: str  # the rules overlay the layout must name
    specs: tuple  # SetSpec A (set_82), B (set_80) and S5, in order; A and B only without xp_lines and s5_runs
    tags: tuple  # the span's (open, close) boundary tags (runs.spans)
    slugs: tuple  # install_cata.py slugs whose --sql-out files the dojo world loaded
    stim_kind: str  # the stimuli report's kind
    xp_lines: Callable | None  # (S5's cleared runs, cap) -> (lines, why); None: s5_runs, or no S5 (G10 reads set A)
    judge: Callable  # (set A, set B, stimuli, boots, ids) -> [Gate]; with s5_runs S5 comes after B, and items last
    cleared: Callable  # (run) -> True for a clear, False or None otherwise: G10 reads S5's xp from a clear only
    stim_gates: Callable  # (stimuli) -> [Gate] from their lines alone: a fail counts until there is a new build
    hits: tuple  # each spell the judge or observer counts as a hit, () where none: one that can hit nobody in the dojo
    #              world is refused before the first boot, for its bar would read none and pass (stim.read_hits)
    variants: Callable | None = None  # (spec, seed) -> the variant `.dojo <key> force` names before the seed's plan
    layers: tuple = ()  # slugs of positional-DBC --sql-out files the dojo world loaded, read through G1's tables only
    world_rows: tuple = ()  # (table, ((column, value), ...)): rows of the dojo world no G1 number tells, one each
    party: Callable | None = None  # (spec, seed, the record's comp) -> why it breaks the set's party rule, or None
    clears: tuple = ()  # the clears set A and set B need, its judge's constants; proof has nothing to stop by without
    runless: tuple = ()  # the gates over no set's runs, only the boot logs and the stimuli (_reads)
    limit: str = ""  # what the sets say nothing about, as their ruling words it: every judgment's report states it
    rest: dict = field(default_factory=lambda: dict(rest.GATE), hash=False)  # the rest settings its runs must have had
    token: str | None = None  # dungeon-clear's name for the dungeon in `.dc test plan start`, when it is not the key
    s5_runs: bool = False  # S5's runs go to the judge whole
    item_ids: tuple = ()  # with s5_runs: the ids of its loot, whose rows item_template must have
    counted: dict | None = field(default=None, hash=False)  # the sha256 of each --sql-out file G1's counts came from
    shown_by: Callable | None = None  # (folders, source) -> (lines, what each folder shows): other runs of the build that
    #                                   show a counter to its judge (gate rule H); None: its judge takes none
    instance: gates.Instance | None = None  # the lines of a stimulus's instance that show one: its judge takes those

    def __post_init__(self):
        names = tuple(spec.name for spec in self.specs)
        if names != (("A", "B", "S5") if self.xp_lines is not None or self.s5_runs else ("A", "B")):
            raise ValueError(f"{self.key}: sets {', '.join(names) or 'none'}; a table holds A, B and S5 with xp_lines "
                             "or s5_runs, or A and B without")
        if self.s5_runs and self.xp_lines is not None:
            raise ValueError(f"{self.key}: S5's runs go to the judge whole or through xp_lines, never both")
        if self.s5_runs != bool(self.item_ids):
            raise ValueError(f"{self.key}: a judge gets the ids of its loot's items with s5_runs, and only then")
        seeds = [seed for spec in self.specs for seed in spec.seeds()]
        if twice := sorted({seed for seed in seeds if seeds.count(seed) > 1}):
            raise ValueError(f"{self.key}: seeds {', '.join(map(str, twice))} named twice in one table")


def _brc_shown(folders, source) -> tuple[list[str], list[dict]]:
    from . import brc_control
    return brc_control.shown_by(folders, source)


def own_on_each(spell) -> tuple:
    """The world's row by which each caster of `spell` puts its own on a target (SPELL_ATTR0_CU_SINGLE_AURA_STACK). It
    tells a dungeon's rows of 2026-12-31 from the older ones, which have the same ids."""
    return "spell_custom_attr", (("spell_id", spell), ("attributes", 0x00400000))


# Round 3's parties (PM 2026-12-24): rounds 1 and 2 ran 1 to 15, and their fixes were built from those deaths.
BRC = Sets(key="brc", label="BRC", overlay="dungeon-gate",
           specs=(SetSpec("A", 82, 245, 17, 10), SetSpec("B", 80, 232, 27, 5), SetSpec("S5", 81, 245, 16, 1)),
           tags=("dojo_brc_pool", "dojo_brc_mech"), slugs=("blackrock-caverns", "blackrock-caverns-creatures"),
           stim_kind="dojo-brc-stim", xp_lines=brc.xp_lines, judge=brc.judge, cleared=brc.cleared,
           stim_gates=brc.stimulus_gates, instance=brc.INSTANCE, hits=brc.COUNTED_HITS,
           clears=(brc.CLEARS_82, brc.CLEARS_80), runless=("G1", "G8", "G9", "C8"), shown_by=_brc_shown,
           world_rows=(own_on_each(76189),))  # Obsidius's Crepuscular Veil


def _tott_judge(set_82, set_80, stimuli, boots, load_ids, named=()) -> list:
    """tott.judge at the counts the staged rows' dry run gave (G1)."""
    return tott.judge(set_82, set_80, stimuli, boots, load_ids, tott.LOAD_COUNTS, named)


# Set A's fresh parties (PM 2026-12-24): 1 to 3 ran before, and fixes were built from those runs. B and S5 never ran.
TOTT = Sets(key="tott", label="ToT", overlay="dungeon-gate",
            specs=(SetSpec("A", 82, 245, 17, 10), SetSpec("B", 80, 232, 11, 5), SetSpec("S5", 81, 245, 16, 1)),
            tags=("dojo_tott_open", "dojo_tott_mech"),
            slugs=("throne-of-the-tides", "throne-of-the-tides-creatures"),
            stim_kind="dojo-tott-stim", xp_lines=tott.xp_lines, judge=_tott_judge, cleared=tott.cleared,
            stim_gates=tott.stimulus_gates, instance=tott.INSTANCE,
            hits=(75700, 76085),  # as in tott_stim: that file and tott.py stay as registered (test_tott_diag)
            clears=(tott.CLEARS_82, tott.CLEARS_80), runless=("G1", "G8", "G9", "G11"),
            world_rows=(own_on_each(83561),))  # Ozumat's Blight


def _tjs_judge(set_86, set_85, stimuli, boots, load_ids, named=()) -> list:
    """tjs.judge at the counts of its four files' staged rows (G1). Ids without the instance script, which only
    jade-serpent-960's UPDATE gives, were read from other rows: G1 is no data, never a pass (#723 r1 I1)."""
    judged = tjs.judge(set_86, set_85, stimuli, boots, load_ids, tjs.LOAD_COUNTS, named)
    if tjs.INSTANCE_SCRIPT in load_ids.scripts:
        return judged
    return [gates.Gate("G1", "no data", f"{tjs.LABEL} ids lack {tjs.INSTANCE_SCRIPT}") if g.name == "G1" else g
            for g in judged]


def _tjs_variant(spec: SetSpec, seed: int) -> str:
    """R7: set A forces the suns in its first SUNS_RUNS seeds and the trial in the rest; set B alternates from the
    suns. A seed's place in the set's list decides, not its number (A24)."""
    at = spec.seeds().index(seed)
    if spec.name == "A":
        return "suns" if at < tjs.SUNS_RUNS else "trial"
    return ("suns", "trial")[at % 2]


TJS_HEALERS = ("priest", "paladin")  # the healers that take Magic off a friend in 3.3.5 (the Sha's Touch)
MELEE_CLASSES = ("warrior", "paladin", "rogue", "deathknight")  # as damage dealers, whatever their spec
MELEE_SPECS = (("shaman", "enh pve"), ("druid", "cat pve"))  # dungeon-clear's names (DcTestComp.h, kDpsPool)


def _tjs_party(spec: SetSpec, seed: int, comp) -> str | None:
    """A24, set A alone: the healer is a priest or a paladin, and a suns run also has a melee damage dealer. A record
    that does not show it breaks the rule."""
    if spec.name != "A":
        return None
    members = [m for m in comp if isinstance(m, dict)] if isinstance(comp, list) else []
    healers = [m.get("class") for m in members if m.get("role") == "heal"]
    if len(healers) != 1 or healers[0] not in TJS_HEALERS:
        return f"party's healer {', '.join(map(str, healers)) or 'none'}, set A asks for a priest or a paladin"
    if _tjs_variant(spec, seed) == "suns" and not any(
            m.get("class") in MELEE_CLASSES or (m.get("class"), m.get("spec")) in MELEE_SPECS
            for m in members if m.get("role") == "dps"):
        return "party has no melee damage dealer, set A asks for one in a suns run"
    return None


TJS = Sets(key="tjs", label="TJS", overlay="dungeon-gate",
           specs=(SetSpec("A", 86, 308, 1, 10, (1, 2, 3, 19, 22, 24, 7, 8, 25, 10),  # A24: five suns, five trial
                          worn=277),  # few pieces at 308 exist, and epics end at 284
                  SetSpec("B", 85, 264, 11, 5)),
           tags=("dojo_tjs_open", "dojo_tjs_mech"),
           slugs=("temple-of-the-jade-serpent", "temple-of-the-jade-serpent-creatures"),
           stim_kind="dojo-tjs-stim", xp_lines=None, judge=_tjs_judge, cleared=tjs.cleared,
           stim_gates=tjs.stimulus_gates, instance=tjs.INSTANCE, hits=tjs.COUNTED_HITS,
           variants=_tjs_variant, layers=("jade-serpent-960", "jade-serpent-spells"),
           world_rows=(("map_dbc", (("ID", tjs.MAP),)),
                       ("instance_template", (("map", tjs.MAP), ("script", tjs.INSTANCE_SCRIPT))),
                       own_on_each(107223)),  # the suns' Sunfire Rays
           party=_tjs_party, clears=(tjs.CLEARS_86, tjs.CLEARS_85), runless=("G1", "G8", "G9", "G11"),
           limit="set A says nothing about parties with a druid or shaman healer; set B's seed 11 has a druid, and "
                 "only its clear is judged (A24)")


def _stonecore_judge(set_84, set_82, clear_83, stimuli, boots, load_ids, items, named=()) -> list:
    """stonecore.judge at G1's pinned counts."""
    return stonecore.judge(set_84, set_82, clear_83, stimuli, boots, load_ids, stonecore.LOAD_COUNTS, items,
                           named)


# Its seeds were registered on 2026-12-22 and none had been played by 2026-12-31. Once a run has begun they are spent:
# say so here then (PM, 2026-12-31). C9-S9 and C9-S8 of STIM_GATES are parts of C9 and no gates of the judge's: in
# runless they do nothing.
STONECORE = Sets(key="sc", label="Stonecore", overlay="dungeon-gate",
                 specs=(SetSpec("A", 84, 245, 1, 10), SetSpec("B", 82, 232, 11, 5), SetSpec("S5", 83, 245, 16, 1)),
                 tags=(stonecore.OPEN_TAG, stonecore.MECH_TAG), slugs=("stonecore", "stonecore-creatures"),
                 stim_kind="dojo-sc-stim", xp_lines=None, judge=_stonecore_judge, cleared=stonecore.cleared,
                 stim_gates=stonecore.stimulus_gates, instance=stonecore.INSTANCE, hits=stonecore.COUNTED_HITS,
                 clears=(stonecore.CLEARS_84, stonecore.CLEARS_82),
                 runless=("G1", *stonecore.STIM_GATES), token="stonecore", s5_runs=True,
                 item_ids=tuple(item for loot in stonecore.LOOT.values() for item in loot),
                 counted=stonecore.LOAD_FILES,
                 world_rows=(("map_dbc", (("ID", 725),)),
                             ("instance_template", (("map", 725), ("script", "instance_stonecore"))),
                             own_on_each(78859),
                             ("gameobjectdisplayinfo_dbc", (("ID", 10265),))))  # Corborus's door
TABLES = {"brc": BRC, "tott": TOTT, "tjs": TJS, "sc": STONECORE}
# B's gate (PM 2026-12-24, Q-A): dungeon-gate and two logging keys, the pull trace; a dungeon-gate table runs under
# it too. Every other overlay, the R8 capture's included, stays refused.
PULLTRACE = "dungeon-gate-pulltrace"


def accepted_overlays(table: Sets) -> tuple:
    """The overlays a table's sets run under: its own, and the pull trace's for a dungeon-gate table."""
    return (table.overlay, PULLTRACE) if table.overlay == "dungeon-gate" else (table.overlay,)


def refusal(layout, table: Sets) -> str | None:
    if redirected := [name for name in LEDGERS if os.environ.get(name)]:
        return f"{', '.join(redirected)} would send dungeon-clear's records elsewhere; unset it for the sets"
    overlay = getattr(layout, "rules_overlay", None)
    if overlay not in accepted_overlays(table):
        return (f"the {table.label} sets run under the {' or '.join(accepted_overlays(table))} overlay; "
                f"the layout names {overlay or 'none'}")
    if why := trace.refusal(layout):
        return why
    path = layout.configs / LEEROY
    settings = read_conf(path) if path.is_file() else {}
    if settings.get("Leeroy.Enable", "1").lower() in SWITCH_ON:
        return f"{LEEROY} leaves mod-leeroy on; the {table.label} sets run with Leeroy.Enable = 0"
    missing = [s for s in table.slugs + table.layers if not sql_path(layout, s).is_file()]
    if missing:
        return f"no --sql-out file for {', '.join(missing)} under {Path(layout.data) / 'sql'}"
    return _uncounted(layout, table)


def _uncounted(layout, table: Sets) -> str | None:
    """Why G1's counts are not those of the --sql-out files here (PM, 2026-12-31), None if they are or the table binds
    none."""
    if table.counted is None:
        return None
    if not table.counted:
        return (f"nobody has counted the {table.label}'s --sql-out files yet: G1 needs their counts and hashes in its "
                "judge first")
    if other := basis.moved(table.counted, ids.fingerprints(itertools.chain(*_paths(layout, table)))):
        return f"G1's counts for the {table.label} were taken from other files than here: {other}"
    return None


def pool_counts(layout) -> dict[int, int]:
    """The add-class pool's characters on the Alliance side, by class (SELECT only, on the dojo's own schemas)."""
    client = mysql.Client(layout, layout.server.root_cnf)
    accounts = [r[0] for r in client.query("SELECT account_id FROM playerbots_account_type WHERE account_type = 2",
                                           layout.schemas["playerbots"]) if r and r[0].isdigit()]
    counts = {c: 0 for c in CLASSES}
    if accounts:
        races = ",".join(map(str, ALLIANCE))
        for cls, n in client.query(f"SELECT class, COUNT(*) FROM characters WHERE account IN ({','.join(accounts)}) "
                                   f"AND race IN ({races}) GROUP BY class", layout.schemas["characters"]):
            if int(cls) in counts:
                counts[int(cls)] = int(n)
    return counts


def _literal(value) -> str:
    if type(value) is int:
        return str(value)
    if isinstance(value, str) and re.fullmatch(r"\w+", value):
        return f"'{value}'"
    raise ValueError(f"a world_rows value must be a plain name or number, not this {type(value).__name__}")


def missing_world_rows(layout, checks) -> list[str]:
    """Each check (table, ((column, value), ...)) that does not select exactly one row of the dojo world (SELECT only,
    its own schema), named by its table and values."""
    asked = [(table, where, " AND ".join(f"`{c}` = {_literal(v)}" for c, v in where)) for table, where in checks]
    client = mysql.Client(layout, layout.server.root_cnf)
    out = []
    for table, where, condition in asked:
        rows = client.query(f"SELECT COUNT(*) FROM `{table}` WHERE {condition}", layout.schemas["world"])
        if int(rows[0][0]) != 1:
            out.append(f"{table} " + " ".join(f"{c}={v}" for c, v in where))
    return out


def missing_items(layout, asked) -> list[int]:
    """The asked item ids without a row in the dojo world's item_template (SELECT only, its own schema)."""
    if any(type(item) is not int or item <= 0 for item in asked):
        raise ValueError("an item id is a whole number above 0")
    wanted = ", ".join(map(str, sorted(asked)))
    rows = mysql.Client(layout, layout.server.root_cnf).query(
        f"SELECT `entry` FROM `{ITEMS}` WHERE `entry` IN ({wanted})", layout.schemas["world"])
    return sorted(set(asked) - {int(entry) for entry, in rows})


def _all_there(table: Sets, absent: list[int]) -> list[int]:
    """The ids of the table's loot, or a refusal if any has no row: the core skips the loot of such an item, so no kill
    would show that it is missing."""
    if absent:
        raise LayoutError(f"the dojo world's {ITEMS} lacks items of the {table.label}'s loot: "
                          + ", ".join(map(str, absent)))
    return sorted(table.item_ids)


def find_record(layout, plan: str) -> dict | None:
    path = Path(layout.runtime) / "dc_testruns.jsonl"
    found = None
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and record.get("planId") == plan:
                found = record
    return found


def over(layout, plan: str) -> bool:
    """Whether the attempt a plan names is over: its record is there (PM, 2026-12-30). So is one whose records can't be
    read as its world ends, so that the end is written down and a person explains it, whatever the guard held."""
    try:
        return find_record(layout, plan) is not None
    except OSError:
        return True


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []


class PreLaunch(world.WorldError):
    """A plan that ended, or a world that went down, before dungeon-clear launched its run, or a launched run whose
    record is a setup_fault: a setup fault, never a run; the seed runs again."""

    def __init__(self, why: str, record: dict | None = None):
        super().__init__(why)
        self.failure = setup_failure(record)


class VoidsUnread(world.WorldError):
    """A guard-void.json that leaves open which attempts were held: any of the run's results may be void."""


class WorldEnded(world.WorldError):
    """The world ended by itself: no stop of the runner's, and no hold of the guard's."""


class StimHeld(world.WorldError):
    """The build's last stimulus run is void, or nobody can tell which was the last: no older one stands in, so there
    are none until the stimuli have run again."""


class StimAhead(StimHeld):
    """The last stimulus run doesn't count, or isn't known, and one is named or dated ahead of the clock, which was set
    back since. A new run would not come after it."""


class StimUndated(StimHeld):
    """The last stimulus run by its name has no date in it, and doesn't count or isn't known to be the last. A new run
    would come before it for good."""


def voids(run_dir: Path) -> dict[str, dict]:
    """The attempts the machine's guard held (world_guard.py's mark_void), each void whatever its result
    (brc-dojo-gate.md, "Void runs"): by plan id, never by seed, its set, seed, the guard's last word for its state, and
    each hold's reason (`void`) and time (`at`). A stimulus run is one attempt, its plan the folder's name. {} without a
    guard-void.json. A file that cannot be read or is not of the guard's format, an attempt the guard could not name, or
    an older guard's notes of a void with no such file, is VoidsUnread."""
    path = Path(run_dir) / VOID_FILE

    def unread(why):
        return VoidsUnread(f"{path.parent.name}/{VOID_FILE}: {why}")
    try:
        doc = json.loads(_patiently(path.read_bytes))
    except FileNotFoundError:
        if _notes_open(path.parent / NOTES_FILE):
            raise unread(f"none, and {NOTES_FILE} names a void, or leaves one open") from None
        return {}
    except (OSError, ValueError) as error:
        raise unread(f"unreadable ({type(error).__name__})") from None
    holds = doc.get("void") if isinstance(doc, dict) else None
    if not isinstance(holds, list) or not all(isinstance(h, dict) and isinstance(h.get("tries"), list) for h in holds):
        raise unread("not a list of holds, each with its tries")
    if doc.get("unreadable") or "lost" in doc:
        raise unread("the guard could not tell every attempt it held")
    found: dict[str, dict] = {}
    for hold in holds:
        said = dict(void=str(hold.get("reason") or "no reason given"), at=str(hold.get("at") or "no time given"))
        for tried in hold["tries"]:
            plan, name, seed = (tried.get(k) if isinstance(tried, dict) else None for k in ("plan", "set", "seed"))
            if not plan or not isinstance(plan, str) or type(name) not in (str, type(None)) or (
                    type(seed) not in (int, type(None))):
                raise unread("a try does not name its attempt")
            if (known := found.get(plan)) is None:
                found[plan] = dict(plan=plan, set=name, seed=seed, state=tried.get("state"), **said)
            else:  # held more than once
                known.update({key: f"{known[key]}; {text}" for key, text in said.items()}, state=tried.get("state"))
    return found


def _notes_open(path: Path) -> bool:
    """Whether the notes that brc_void.py makes of an older guard's log name a void, or a suspend nobody could place, or
    cannot be read. None, or notes of nothing, leave nothing open."""
    try:
        notes = json.loads(_patiently(path.read_bytes))
        return notes["void"] not in ([], False) or bool(notes.get("unreadable"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return True


def _take_voids(out: Path, state: dict) -> list[dict]:
    """Take what the guard held out of the run's results, and return what is new since the last time. A run leaves the
    state's `runs` for its `voids`, so nothing reads its result and its seed is still to run; a fault, whose seed runs
    again anyway, stays one, and so does a plan held before the runner noted it. Each keeps its holds' reasons and times
    and the guard's word for its state. A stop that proof decided on such a run is dropped, to be decided again. Any
    other void that is no attempt of this run is VoidsUnread; one whose result is not read yet waits."""
    held = voids(out)
    taken, faults = state.get("voids", []), state.get("faults", [])
    known = {entry.get("plan"): entry for entry in [*state["runs"], *taken, *faults]}
    not_noted = []
    for plan, void in held.items():
        if plan not in known and void["state"] == VOID_NOT_NOTED:
            not_noted.append(dict(set=void["set"], seed=void["seed"], session=None, plan=plan,
                                  why="held before the runner noted its plan"))
        elif plan not in known or void["seed"] != known[plan]["seed"] or void["set"] not in (known[plan]["set"], None):
            raise VoidsUnread(f"{Path(out).name}/{VOID_FILE}: plan {plan}, set {void['set']} seed {void['seed']}, is "
                              "no attempt of the run's state.json")
    runs_held = [r for r in state["runs"] if r.get("plan") in held and "pending" not in r]
    new = runs_held + [fault for fault in faults if fault.get("plan") in held and "void" not in fault] + not_noted
    for entry in [*taken, *(fault for fault in faults if "void" in fault), *new]:  # one taken may be held again
        if (void := held.get(entry["plan"])) is not None:
            entry.update({key: void[key] for key in ("void", "at", "state")})
    if not_noted:
        state["faults"] = faults + not_noted
    if runs_held:
        state["runs"] = [r for r in state["runs"] if "void" not in r]
        state["voids"] = taken + runs_held
        state.pop("stopped_early", None)
    return new


HUNG = "the server stopped answering"


def how_ended(end: dict) -> str:
    """What became of a session's world that the runner did not stop: it ended by itself, or it ran on though the
    runner told it to stop (`hung`; PM, 2026-12-30). Either holds the run until a person says why."""
    return HUNG if end.get("hung") else "the world ended by itself"


def _ended_text(end: dict) -> str:
    return f"{how_ended(end)} {end['when']}; its last log: {end['log']}"


def say_hung(state: dict, report: dict) -> None:
    """A run whose server hung is in no mere pause: a plain resume would be refused."""
    if (end := _no_reason_yet(state)) is not None and end.get("hung"):
        said = _ended_text(end)
        report.update(error=f"{said} ({report['error']})" if report.get("error") else said, paused=None)


def _guard_held(state: dict, end: dict, void: dict) -> None:
    """The guard held the attempt the world ended under: that is the end's reason, and no person has to write one (PM,
    2026-12-25). Nor does the count of faults go on over a resume: these sets did not stop."""
    end["reason"] = f"held by the guard ({void['void']})"
    state.pop("faults_in_row", None)


def _no_reason_yet(state: dict) -> dict | None:
    """The end of a world, by itself or in a hang, that nothing explains yet; there is never more than one."""
    return next((end for end in state.get("world_ended", []) if "reason" not in end), None)


def _unexplained(out: Path, state: dict) -> dict | None:
    """That end, unless the guard's file names its attempt by now."""
    end = _no_reason_yet(state)
    if end is not None and (void := voids(out).get(end["plan"])):
        _guard_held(state, end, void)
        return None
    return end


def _explain(out: Path, state: dict, reason: str | None) -> None:
    """A run whose world ended by itself or hung goes on only by hand, with why it did in a person's words (PM,
    2026-12-24 and 2026-12-30)."""
    end, reason = _unexplained(out, state), (reason or "").strip()
    if end is None and reason:
        raise LayoutError("--reason says why a world ended by itself or hung, and no world of this run ended by itself "
                          "or hung without one")
    if end is not None and not reason:
        raise LayoutError(f"{_ended_text(end)}. Find out why; --resume goes on only with --reason \"...\"")
    if end is not None:
        end["reason"] = reason


def _voided(state: dict) -> list[dict]:
    """Every void attempt of the run, the runs and then the faults."""
    return [*state.get("voids", []), *(fault for fault in state.get("faults", []) if "void" in fault)]


def _void_list(table: Sets, out: Path, state: dict) -> list[dict]:
    """The void attempts as the run's own report lists them, for whoever asks whether one was held until it passed: when
    it was held, the guard's word for its state, and what its result was."""
    results = _void_results(table, out, state) if state.get("voids") else {}
    return [dict({key: v.get(key) for key in ("plan", "set", "seed", "void", "at", "state")},
                 result=results.get(v["plan"], "unread") if "record" in v else "fault") for v in _voided(state)]


def _void_results(table: Sets, out: Path, state: dict) -> dict[str, str]:
    """What each void run's result was, by plan: a crashed or a manual run, or the table's own reading of it. One the
    table cannot read is unread; if the logs cannot be read, or the reading raises, they all are: no gate reads this,
    and it must not cost the report."""
    def result(run):
        if run.crashed or run.manual:
            return "crashed" if run.crashed else "manual"
        clear = False if setup_failure(run.record) else table.cleared(run)
        return "unread" if clear is None else "clear" if clear else "lost"
    try:
        return {entry["plan"]: result(run) for entry, run in _paired(out, state, table) if "void" in entry}
    except Exception:
        return {}


def _capped(state: dict) -> dict[tuple, str]:
    """The seeds with VOIDS_PER_SEED void attempts or more and still no run, each with what the runner says of it."""
    done = {(r["set"], r["seed"]) for r in state["runs"]}
    count = Counter((v["set"], v["seed"]) for v in _voided(state))
    return {at: f"set {at[0]} seed {at[1]}: {n} void attempts" for at, n in count.items()
            if n >= VOIDS_PER_SEED and at not in done}


def _void_stop(state: dict, new: list[dict]) -> str | None:
    """Why the sets stop for the voids just taken: one is its seed's VOIDS_PER_SEED-th or a later one. A resume is the
    PM's word for one more try."""
    capped = _capped(state)
    why = [capped[at] for at in dict.fromkeys((v["set"], v["seed"]) for v in new) if at in capped]
    return f"{'; '.join(why)} in {VOID_FILE}, the last: {new[-1]['void']}; --resume tries once more" if why else None


def plan_events(paths, plan: str) -> tuple[str | None, bool]:
    """The run dungeon-clear launched for the plan, and whether the plan has ended, from DungeonClear.log lines."""
    launch = re.compile(rf"TESTPLAN {re.escape(plan)} launched (\S+)")
    end = re.compile(rf"TESTPLAN END {re.escape(plan)} ")
    launched, ended = None, False
    for path in paths:
        if not Path(path).is_file():
            continue
        with Path(path).open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if plan not in line:
                    continue
                if found := launch.search(line):
                    launched = launched or found.group(1)
                elif end.search(line):
                    ended = True
    return launched, ended


def dc_spans(path: Path, plans) -> dict[str, tuple[tuple[str, ...] | None, str | None]]:
    """Each plan's part of a DungeonClear.log, from its launch line through its END line, or None and what is missing. A
    world that died under a run wrote no END line."""
    if not path.is_file():
        return dict.fromkeys(plans, (None, "no DungeonClear.log"))
    lines, began, found = _lines(path), {}, dict.fromkeys(plans, (None, "no launch line"))
    for at, line in enumerate(lines):
        launched, ended = said.groups() if (said := PLAN_LINE.search(line)) else (None, None)
        if launched in found and launched not in began:
            began[launched], found[launched] = at, (None, "no END line")
        elif ended in began and found[ended][0] is None:
            found[ended] = tuple(lines[began[ended]:at + 1]), None
    return found


def _dc_log(layout) -> tuple[Path, ...]:
    return (Path(layout.logs) / "DungeonClear.log",)


def mismatch(record: dict, table: Sets, spec: SetSpec, seed: int) -> str | None:
    """Why a record is not the run the runner asked for, or None."""
    want = dict(compSeed=seed, level=spec.level, gearIlvl=spec.ilvl, gearQuality=gear.QUALITY_ID)
    bad = [f"{k} {record.get(k)}" for k, v in want.items() if record.get(k) != v]
    if bad:
        return (", ".join(bad) + f", asked seed {seed} level {spec.level} ilvl {spec.ilvl} "
                f"quality {gear.QUALITY_ID}")
    # A failed setup's party is only as far as it got; refused for it, a lost run would run again.
    if table.party is None or setup_failure(record):
        return None
    why = table.party(spec, seed, record.get("comp"))
    return why and f"{why}, result {record.get('result')}"


def setup_failure(record: dict | None) -> dict:
    """What the state and the report keep of a launched run whose setup failed: dungeon-clear's stage and reason. Empty
    for any other run."""
    if record is None or record.get("result") != SETUP_FAILED:
        return {}
    return dict(setupStage=record.get("setupStage"), failReason=record.get("failReason"))


def setup_fault(record: dict) -> str | None:
    """What makes a launched run a setup fault (PM 2026-12-24), or None: dungeon-clear logs the launch before its bots
    log in. Its one result and SETUP_FAULTS' stages alone, since a run lost in the instance must never run again."""
    failure = setup_failure(record)
    if not failure or not SETUP_FAULTS.get(str(failure["setupStage"])):
        return None
    return f"the run's setup failed, result {SETUP_FAILED}, stage {failure['setupStage']}"


def dressed(layout, spec: SetSpec, record: dict) -> tuple[dict | None, str | None]:
    """What the run's group really wore, and why that makes the run a harness fault, or None (`gear`). A failed setup's
    group is only as far as it got, so nobody reads it."""
    if setup_failure(record):
        return None, None
    return gear.checked(layout, record, spec.ilvl, spec.worn or spec.ilvl)


def rested(table: Sets, record: dict) -> str | None:
    """Why the run's rest settings make it a harness fault, or None (`rest`). A failed setup never began, so its record
    holds none."""
    return None if setup_failure(record) else rest.fault(record, table.rest)


def _answer(reply: str, key: str) -> str:
    """A force's answer as the report keeps it: the observer's code or word, never the console's own text."""
    if found := re.fullmatch(rf"dojo {key} force: refused (\w+)", reply):
        return f"refused {found.group(1)}"
    if found := re.fullmatch(rf"dojo {key} force: (\w+)", reply):
        return f"answered {found.group(1)}"
    return f"an unexpected answer ({len(reply)} chars)"


def force(client, table: Sets, word: str, label: str) -> None:
    """`.dojo <key> force <word>`: the observer's exact answer, else the sets stop."""
    want = f"dojo {table.key} force: " + ("cleared" if word == "clear" else word)
    reply = (client.command(f".dojo {table.key} force {word}") or "").strip()
    if reply != want:
        raise world.WorldError(f"{label}: .dojo {table.key} force {word} got {_answer(reply, table.key)}, "
                               f"not {want!r}")


def _paths(layout, table: Sets) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    """The table's --sql-out files: its slugs', read whole, and its layers'."""
    return tuple(sql_path(layout, s) for s in table.slugs), tuple(sql_path(layout, s) for s in table.layers)


def run_one(ra, layout, table: Sets, spec: SetSpec, seed: int, log, on_start=lambda plan: None,
            on_launch=lambda plan, run: None, on_stop=lambda plan: None, until=lambda plan, run: None,
            on_end=lambda plan, why: None) -> dict:
    """One seed's plan: its id, its record (None if none came), manual, crashed (launched, no record) and whether the
    world went down: only that is the world's crash, since a stopped run may leave no record either. A run that until()
    ended has its reason too, as `ended`. ra() opens an RA session for each command alone, never across the polls: the
    core serves RA one session at a time, and a session held through them queues every other connection behind it.
    on_start(plan) runs once dungeon-clear accepts the plan, on_launch(plan, run) once its run launched (the seed is
    the sample's from then on) and on_stop(plan) before a stop, so the caller keeps each step before anything can cut
    it off. until(plan, run) is asked at each poll of a launched run: a reason it gives ends the run there, its plan
    stopped and not manual, after on_end(plan, reason) instead of on_stop. An error it raises goes up with the plan
    still running, for the caller to end its world. Raises PreLaunch when the plan ends, or the world goes down, before
    a launch, no launch comes within LAUNCH_WAIT_S, or the launched run is a setup_fault. A table with forces names the
    seed's variant first, in its own session."""
    def command(text):
        with ra() as client:
            return client.command(text)

    label = f"{table.label} set {spec.name} seed {seed}"
    if table.variants is not None:
        with ra() as client:
            force(client, table, table.variants(spec, seed), label)
    plan = None
    for _ in range(START_TRIES):
        found = STARTED.match((command(spec.command(table.token or table.key, seed)) or "").strip())
        if found:
            plan = found.group(1)
            break
        time.sleep(START_RETRY_S)
    if plan is None:
        raise world.WorldError(f"{table.label} set {spec.name} seed {seed}: no plan started in {START_TRIES} tries")
    log(f"{table.label} set {spec.name} seed {seed}: plan {plan}")
    on_start(plan)
    accepted = time.monotonic()
    run = ended_by = None

    def launched_by(record, launch):
        nonlocal run
        if run is None and (launch or record is not None):
            run = launch or record.get("runId") or "?"
            on_launch(plan, run)

    def the_run(record, manual, gone):
        if record is not None and (why := mismatch(record, table, spec, seed)):
            raise world.WorldError(f"{label}: plan {plan}'s record is not the seed's run: {why}")
        if record is not None and (why := setup_fault(record)):
            raise PreLaunch(f"{label}: plan {plan}: {why}", record)
        worn, why = (None, None) if record is None else dressed(layout, spec, record)
        if why := "; ".join(filter(None, (why, record and rested(table, record)))):  # _settle says what it makes of it
            raise world.WorldError(f"{label}: plan {plan}: {why}")
        return dict(plan=plan, record=record, gear=worn, manual=manual, crashed=record is None, world_gone=gone,
                    **(dict(ended=ended_by) if ended_by else {}))

    for _ in range(int(HARD_CAP_S / POLL_S) + 2):
        time.sleep(POLL_S)
        gone = not world.running(layout)
        record = find_record(layout, plan)
        launch, ended = plan_events(_dc_log(layout), plan)
        if record is None and (gone or ended):
            record = find_record(layout, plan)  # dc writes the record before END: read it again past END or the world
        launched_by(record, launch)
        if record is not None or (run is not None and (gone or ended)):
            return the_run(record, False, gone)
        if run is None and gone:
            raise PreLaunch(f"{label}: the world went down before plan {plan} launched a run")
        if run is None and ended:
            raise PreLaunch(f"{label}: plan {plan} ended with no launch")
        if run is not None and (ended_by := until(plan, run)):
            break
        if time.monotonic() - accepted >= (HARD_CAP_S if run else LAUNCH_WAIT_S):
            break
    log(f"{label}: " + (ended_by or (f"past {HARD_CAP_S} s" if run else f"no launch in {LAUNCH_WAIT_S} s"))
        + f", stopping plan {plan}")
    if ended_by:
        on_end(plan, ended_by)
    else:
        on_stop(plan)
    command(f".dc test plan stop {plan}")
    record = None
    for _ in range(int(STOP_WAIT_S / POLL_S) + 2):
        record = find_record(layout, plan)
        launch, ended = plan_events(_dc_log(layout), plan)
        if record is not None or ended or not world.running(layout):
            break
        time.sleep(POLL_S)
    if record is None:
        record = find_record(layout, plan)  # as above: a record and END that landed between the two reads
    launched_by(record, launch)
    if run is None:
        raise PreLaunch(f"{label}: plan {plan} never launched a run in {LAUNCH_WAIT_S} s")
    return the_run(record, not ended_by, not world.running(layout))


def never_closed(state: dict, name: str) -> bool:
    """Whether a session's runner never stopped its world: it ended by itself, its runner died, or it hung. What its
    characters wore may never have been saved then."""
    return not any(session["name"] == name and session.get("closed") for session in state["sessions"])


def _settle(layout, out: Path, state: dict, table: Sets) -> None:
    """A seed cut off before its result (RA dropped, the runner died) is the sample's once its run launched: its record
    if dungeon-clear wrote one, a crashed run otherwise, and it never runs again. One cut off before its launch, or
    whose record is a setup_fault, is a setup fault and runs again. A record that is not the seed's run is a fault,
    never a run. If nobody can read what the group wore and the session's runner never closed its world, its characters
    were never saved: a crash, whatever the run's result (PM, 2026-12-30), or a lost run would get a second chance. Only
    a record that names another rest setting than registered still makes it a harness fault: that proof was saved."""
    specs = {spec.name: spec for spec in table.specs}
    if (cut := state.get("inflight")) is not None:
        logs = _dc_log(layout) + (out / cut["session"] / "DungeonClear.log",)
        launch, _ = plan_events(logs, cut["plan"])
        record = find_record(layout, cut["plan"])
        if launch or record is not None:
            state["runs"].append(dict(cut, run=launch or record.get("runId"), record=None, manual=False,
                                      crashed=False, pending=True))
        else:
            state["faults"].append(dict(cut, why="cut off before its launch"))
        state["inflight"] = None
    for entry in list(state["runs"]):
        if entry.pop("pending", False):
            entry["record"] = find_record(layout, entry["plan"])
            if entry["record"] is None:  # once more before it is called crashed: a crashed seed never runs again
                entry["record"] = find_record(layout, entry["plan"])
            entry["crashed"] = entry["record"] is None
            if not (entry["record"] and setup_fault(entry["record"])):
                state.pop("faults_in_row", None)  # it launched and was set up, whatever it counts as below
            if entry["record"] is None:
                continue
            spec = specs[entry["set"]]
            why = mismatch(entry["record"], table, spec, entry["seed"]) or setup_fault(entry["record"])
            ruled_out = {}
            if not why:
                entry["gear"], gear_fault = dressed(layout, spec, entry["record"])
                if (gear_fault and entry["gear"] is None and never_closed(state, entry["session"])
                        and not rest.names_another(entry["record"], table.rest)):
                    entry.update(crashed=True, unsaved=gear_fault)
                    continue
                wrong = {"gear": gear_fault, "settings": rested(table, entry["record"])}
                why = "; ".join(filter(None, wrong.values()))
                ruled_out = dict(gear=entry["gear"], settings=rest.measured(entry["record"]),
                                 counted=f"{' and '.join(k for k, v in wrong.items() if v)} fault",
                                 result=entry["record"].get("result"))
            if why:
                state["runs"].remove(entry)
                state["faults"].append(dict(set=entry["set"], seed=entry["seed"], session=entry["session"],
                                            plan=entry["plan"], why=f"record: {why}", **ruled_out,
                                            **setup_failure(entry["record"])))


def _recover_logs(layout, out: Path, state: dict) -> None:
    """The last session's logs when the runner died before it kept them: its boot log if it has none (a kill in the
    world's start), and its native logs, only from logs its own world wrote (since it began, and its boot log still
    heading Server.log), before the next boot overwrites them."""
    if not state["sessions"] or "native_logs" in state["sessions"][-1]:
        return
    session = state["sessions"][-1]
    folder = out / session["name"]
    folder.mkdir(exist_ok=True)
    if not (folder / "boot-Server.log").is_file():
        _keep_boot(layout, folder, session)
        session["boot_kept_at_resume"] = True
    head = _lines(folder / "boot-Server.log")
    if head and _lines(Path(layout.logs) / "Server.log")[:len(head)] != head:
        session["native_logs"] = {}
        session["native_logs_lost"] = "Server.log is another world's"
        return
    session["native_logs"] = offline.retain_runtime_logs(layout, folder, session["started_at"])


def _keep_boot(layout, folder: Path, session: dict) -> None:
    """The session's boot log as it stands: Server.log and Errors.log if its world wrote them since it began, else
    none; a session whose world wrote neither is not a boot."""
    fresh_any = False
    for name in ("Server.log", "Errors.log"):
        path = Path(layout.logs) / name
        fresh = path.is_file() and path.stat().st_mtime >= session["started_at"]
        fresh_any = fresh_any or fresh
        lines = _lines(path) if fresh else []
        (folder / f"boot-{name}").write_text("".join(f"{x}\n" for x in lines), encoding="utf-8")
        session[f"boot_{name.split('.')[0].lower()}_lines"] = len(lines)
    session["booted"] = fresh_any


def _drain(layout, plan: str) -> None:
    """The last plan's END line, before the next plan starts: a run still tearing down never overlaps it."""
    for _ in range(int(STOP_WAIT_S / POLL_S) + 2):
        if plan_events(_dc_log(layout), plan)[1] or not world.running(layout):
            return
        time.sleep(POLL_S)
    raise world.WorldError(f"plan {plan} has not ended {STOP_WAIT_S} s after its run; no plan starts beside it")


def _cap(layout) -> int:
    return int(read_conf(layout.configs / "worldserver.conf").get("MaxPlayerLevel", "80"))


def _patiently(act: Callable):
    """act(), tried again while Windows refuses it because another process has the file; the last refusal raises."""
    for tries_left in reversed(range(SAVE_TRIES)):
        try:
            return act()
        except PermissionError:
            if not tries_left:
                raise
            time.sleep(SAVE_RETRY_S)


def _save(out: Path, state: dict) -> None:
    """state.json whole or not at all: a kill mid-write leaves the last one. A replace that stays refused raises: a
    runner's state is never lost silently."""
    temp = out / "state.json.tmp"
    temp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    _patiently(lambda: os.replace(temp, out / "state.json"))


def _write_report(out: Path, report: dict) -> None:
    """report.json; the one before it stays beside it as report.<its time>.json, which nothing reads as a report. It
    gets that name while it still has its own, and the new one, written beside it, takes its place in one step: a kill
    at any step leaves a whole report.json. A run's first is written straight: it has none to lose, and no refusal
    costs it."""
    path, text = out / "report.json", json.dumps(report, indent=2)
    if not path.exists():
        path.write_text(text, encoding="utf-8")
        return
    name, n = f"report.{datetime.fromtimestamp(path.stat().st_mtime):%Y%m%d_%H%M%S}", 1
    kept, temp = out / f"{name}.json", out / "report.json.tmp"
    while kept.exists():
        n += 1
        kept = out / f"{name}-{n}.json"
    temp.write_text(text, encoding="utf-8")
    os.link(path, kept)
    _patiently(lambda: os.replace(temp, path))


def _no_stim(table: Sets) -> str:
    return f"no {table.stim_kind} report of this build that did not abort"


def _same_build(one, other) -> bool:
    """Whether two runs' `source` is one build for a failing line (PM, 2026-12-24): the same commits, which
    raids.provenance takes from clean checkouts only. An overlay, a layout, a config or another binary is no new build,
    or provisioning, or building again without a change, would clear the line."""
    return one == other or (isinstance(one, dict) and isinstance(other, dict)
                            and bool(one.get("revisions")) and one["revisions"] == other.get("revisions"))


def _differs(its, source) -> list[str]:
    """What a run of this build ran on that is not `source`'s: the commit of its Python (`judge`), the worldserver built
    again (`binary`), the world's rows, its configs, its layout (with its overlay). One from before 2026-12-25 names no
    judge and no rows: its Python was the build's own, and its rows nobody knows, also where `source` has none."""
    if not isinstance(its, dict) or not isinstance(source, dict):
        return []

    def judge(run):
        return run.get("judge") or run["revisions"].get("source")
    rows = its.get("rows_sha256")
    return [name for name, other in (("judge", judge(its) != judge(source)),
                                     ("binary", its.get("worldserver_sha256") != source.get("worldserver_sha256")),
                                     (("rows", rows != source.get("rows_sha256")) if rows else (ROWS_UNKNOWN, True)),
                                     ("configs", its.get("configs") != source.get("configs")),
                                     ("layout", its.get("layout_sha256") != source.get("layout_sha256"))) if other]


def _failing_gates(table: Sets, cases) -> dict[str, str]:
    """Each gate a run's stimuli fail, and how; C8-S5 is C8's half in S5. They are judged together, and then line by
    line for the gates that did not fail so: one line that can't be read makes its whole stimulus no data, the failing
    one beside it too. A line judged by itself can only fail by its own fields, since what is missing then is no data.
    What can't be judged at all costs its line, never the judgment (as in stim.run)."""
    def fails(of) -> list[gates.Gate]:
        try:
            return [gate for gate in table.stim_gates(stimuli_of(of)) if gate.verdict == "fail"]
        except Exception:
            return []

    def lines():
        for case in cases if isinstance(cases, list) else ():
            try:
                read = stimuli_of([case])
            except Exception:
                continue
            for name, said in read.items():
                yield from ([dict(name=name, observation=dict(lines=[line]))] for line in said)

    together = fails(cases or [])
    found, names = {}, {gate.name for gate in together}
    alone = [gate for line in lines() for gate in fails(line) if gate.name not in names]
    for gate in [*together, *alone]:
        found.setdefault(gate.name.partition("-")[0], {})[gate.detail] = None
    return {gate: "; ".join(details) for gate, details in found.items()}


def _own_gates(report: dict, finished: bool) -> tuple[dict[str, str], list[str]]:
    """Each gate a run's own judge failed when it ran: it counts beside today's reading of the lines, so no later judge
    clears it (PM, 2026-12-24). And what of its gates can't be read: any of it may be a fail, so it is an unread line
    (_unjudged_lines), and it hides none beside it (PM, 2026-12-31). A finished report always has the field; a run
    killed before it has none, and one whose judge raised gave none."""
    said, failed, unread = report.get("gates"), {}, []
    if said is None:
        return failed, ["its own judge's gates are missing"] if finished and "verdict_error" not in report else unread
    for gate in said if isinstance(said, list) else [said]:
        name, verdict = (gate.get("name"), gate.get("verdict")) if isinstance(gate, dict) else (None, None)
        if not isinstance(name, str) or verdict not in gates.VERDICTS:
            unread.append(f"a gate of its own judge that can't be read: {str(gate)[:80]}")
        elif verdict == "fail":
            failed[name.partition("-")[0]] = f"its own judge: {gate.get('detail') or 'no detail'}"
    return failed, unread


def _stim_runs(layout, table: Sets, source) -> list[dict]:
    """Every stimulus run of the table's kind and this build, newest first by its folder's name, and those that may be:
    nothing in them names their build (`known` is False). `differs` has what else than the commits is not `source`'s
    (_differs), `judge` and `rows` the commit of its Python and its tables' checksums. `unsound` says why a run's passes
    don't count: the guard held it or may have (`void`), it ended on an error, it left no report, or its lines can't be
    judged. `failing` has each gate with a failing line in it, or that its own judge failed; a run killed before its
    report still has what it kept as it went (stim.save_progress). `unread_lines` and `guarded_lines` are those no judge
    reads (_unjudged_lines, _own_gates), and `clearing` what a person said of the unread ones, None without any or if
    the machine's guard held the run. What a run kept as it went counts as unread lines too if it is there but can't be
    read."""
    def named(report):
        if not report["kind"] or not report["source"]:
            raise KeyError("no build")  # unreadable, as if cut short
        return report

    found = []
    for folder in sorted((Path(layout.data) / "runs").glob(f"*-{table.key}-stim-*"), key=lambda p: p.name,
                         reverse=True):
        report = _said(folder, "report.json", named)
        unread = report.get("unread")
        unsound = [unread] if unread else []
        if unread:
            report = _said(folder, "progress.json", named)
        if "unread" not in report and (report["kind"] != table.stim_kind
                                       or not _same_build(report["source"], source)):
            continue
        void, held = True, {}
        try:
            if held := voids(folder):
                unsound.insert(0, f"void ({next(iter(held.values()))['void']})")
            void = bool(held)
        except VoidsUnread as error:
            unsound.insert(0, str(error))
        unsound += [f"ended with {key}" for key in STIM_ABORTS if key in report]
        stimuli = {}
        try:
            stimuli = stimuli_of(report.get("stimuli") or [], report.get("instances"))
            table.stim_gates(stimuli)
        except Exception as error:  # as in stim.run: a malformed observation costs its run, never the judgment
            unsound.append(f"its lines can't be judged ({type(error).__name__})")
        failed_there, unread_gates = _own_gates(report, not unread)
        unread_lines, guarded_lines = _unjudged_lines(report)
        unread_lines += unread_gates
        if "unread" in report and (folder / "progress.json").exists():
            unread_lines = ["its progress.json can't be read, so nobody knows its build or what its stimuli reported"]
        its = report.get("source")
        found.append(dict(folder=folder.name, unread=unread, unsound=", ".join(unsound), void=void, stimuli=stimuli,
                          report=report, known=its is not None, differs=_differs(its, source), rows=report.get("rows"),
                          judge=its.get("judge") or its["revisions"].get("source") if isinstance(its, dict) else None,
                          failing=failed_there | _failing_gates(table, report.get("stimuli")),
                          unread_lines=unread_lines, guarded_lines=guarded_lines,
                          clearing=_clearing(folder) if unread_lines and not held else None))
    return found


def _unjudged_lines(report: dict) -> tuple[list[str], list[str]]:
    """What each stimulus nobody could judge reported (stim.unjudged): one that is void, or of a table with log_tags
    whose log was never read. One that reported nothing is among them, for its log may hold a line nobody saw; one
    refused at its start never began. So is an entry that is no record at all, and a file without its stimuli, which
    stim.run always writes (PM, 2026-12-31). Those that a game or the owner disturbed come apart, second: the runner's
    own guard stopped them (stim.guard_voids), so they hold nothing, like a run the machine's guard held."""
    cases, unread, guarded = report.get("stimuli"), [], []
    if cases is None and "unread" not in report:
        unread.append("its stimuli are missing")
    for case in cases if isinstance(cases, list) else [cases] * (cases is not None):
        if not isinstance(case, dict):
            unread.append(f"a stimulus that can't be read: {str(case)[:80]}")
            continue
        if case.get("refused") or not (case.get("void") or case.get("log_lines", ()) is None):
            continue
        said = guarded if case.get("void") and case.get("by_guard") is True else unread
        try:
            said.append(unjudged(case))
        except (KeyError, TypeError, AttributeError) as error:
            said.append(f"one that can't be read ({type(error).__name__})")
    return unread, guarded


def _clearing(folder: Path) -> dict:
    """A person's clearing of a stimulus run's unread lines, from its cleared.json: the reason in words and who gave it,
    or as `unread` why there is none that counts. It names its run, so a copy in another folder clears nothing. It may
    begin with a byte order mark, as Windows PowerShell 5.1 writes one."""
    def take(said):
        if said.get("run") != folder.name:
            return dict(unread=f"{CLEARED_FILE} names another run")
        for key in ("reason", "by"):
            if not isinstance(said.get(key), str) or not said[key].strip():
                return dict(unread=f"{CLEARED_FILE} has no {key}")
        return dict(reason=said["reason"], by=said["by"])

    return _said(folder, CLEARED_FILE, take, "utf-8-sig")


def uncleared(layout, table: Sets, source) -> dict[str, dict]:
    """The stimulus runs of this build whose unread lines no person has cleared, oldest first (PM, 2026-12-24): the
    lines and why no clearing counts. None of them fails a gate, but any may be a failing one, so no set starts over it
    and no report passes. A run the guard held isn't among them; one it may have held is."""
    return {run["folder"]: dict(lines=run["unread_lines"], why=run["clearing"]["unread"])
            for run in reversed(_stim_runs(layout, table, source)) if run["clearing"] and "unread" in run["clearing"]}


def failing(layout, table: Sets, source) -> dict[str, dict[str, str]]:
    """Each gate a stimulus run of this build has a failing line for, or failed when it ran, by run, oldest first (PM,
    2026-12-24): finished or not, older or newer than the one the judge reads, under any configuration and binary, on
    these rows or others, from this commit's Python or another's (_same_build). Nothing clears it but a build of new
    commits, or repeating the stimuli would until they pass. A run the guard held, or may have, is not counted."""
    found = {}
    for run in reversed(_stim_runs(layout, table, source)):
        for gate, detail in run["failing"].items() if not run["void"] else ():
            found.setdefault(gate, {})[run["folder"]] = detail
    return found


def _rows_text(run: dict, rows) -> str:
    """The tables a stimulus run had other rows of, as far as both list them."""
    names = basis.moved(run["rows"], rows) if run["rows"] and rows else ""
    return f"rows of {names}" if names else "rows"


def _no_pass(run: dict, rows) -> str:
    """Why a stimulus run's passes are none for a run on `rows`, or an empty text."""
    said = dict(judge=f"ran from commit {str(run['judge'])[:8]}", rows=f"on other {_rows_text(run, rows)}",
                **{ROWS_UNKNOWN: "its rows are not known"})
    return ", ".join([run["unsound"]] * bool(run["unsound"]) + [said[name] for name in run["differs"] if name in said])


def _that_decide(layout, table: Sets, source) -> list[dict]:
    """The stimulus runs whose passes could count here, newest first: one under another configuration or binary is
    passed over, unless its rows were others too, or nobody knows them (PM, 2026-12-31)."""
    return [run for run in _stim_runs(layout, table, source)
            if OTHER_ROWS.intersection(run["differs"]) or not OTHER_CONFIG.intersection(run["differs"])]


def rows_unknown(layout, table: Sets, source) -> list[str]:
    """The stimulus runs of this build, or that may be, whose rows nobody knows, oldest first. Their passes don't count
    and their failing lines do; before the sets a person writes for each what shows its rows (PM, 2026-12-24)."""
    return [run["folder"] for run in reversed(_stim_runs(layout, table, source))
            if not run["known"] or ROWS_UNKNOWN in run["differs"]]


def stim_report(layout, table: Sets, source, rows=None) -> dict | None:
    """The build's last stimulus run and its lines, for the passes, or None without one. It decides (PM, 2026-12-24):
    unsound (_stim_runs), from another commit's Python or on other rows than `rows`, or on rows nobody knows, it is
    StimHeld, which names every such run since the last whose passes count, and no older one stands in for it
    (_that_decide). The last is by its folder's name; one before it whose files are newer makes that StimHeld as well,
    since the clock was set in between. It is StimAhead when no new run could be the last yet."""
    stim_runs = _that_decide(layout, table, source)
    if not stim_runs:
        return None
    newest, (latest, _) = stim_runs[0], _last_written(layout, stim_runs)
    if held := list(itertools.takewhile(lambda run: _no_pass(run, rows), stim_runs)):
        why = f"the last stimulus run {'is not sound' if newest['unsound'] else 'gives no pass here'}: "
        why += "; ".join(f"{run['folder']}: {_no_pass(run, rows)}" for run in held)
    elif latest != newest["folder"]:
        why = f"the last stimulus run is not known: {latest} was written after {newest['folder']}"
    else:
        return dict(stimuli_report=newest["folder"], stimuli=newest["stimuli"])
    raise _stim_held(layout, why, stim_runs)


def _last_written(layout, stim_runs: list[dict]) -> tuple[str, float]:
    """The run whose files are the latest, and their time: the newest itself unless one before it is later."""
    written = {run["folder"]: _written(Path(layout.data) / "runs" / run["folder"]) for run in stim_runs}
    latest = max(written, key=written.get)
    return latest, written[latest]


def _stim_held(layout, why: str, stim_runs: list[dict]) -> StimHeld:
    """The refusal over these runs, newest first: StimUndated if the last name sorts after the clock and has no date,
    and StimAhead while the one named last, or the one written last, is ahead of the clock, since every new run would
    come before it."""
    newest, (latest, written) = stim_runs[0]["folder"], _last_written(layout, stim_runs)
    now, dated = time.strftime(STAMP), f"{datetime.fromtimestamp(written):{STAMP}}"
    if newest[:len(now)] > now and (no_date := undated(newest)):
        return StimUndated(f"{why}; {no_date}")
    ahead = [f"{folder} is {how} ahead of this PC's clock ({now})"
             for folder, at, how in ((newest, newest[:len(now)], "named"), (latest, dated, f"dated {dated},"))
             if at > now]
    if not ahead:
        return StimHeld(why)
    return StimAhead(f"{why}; {' and '.join(ahead)}, so no new stimulus run can be the last until the clock has passed "
                     "that time")


def _written(folder: Path) -> float:
    """When a stimulus run ended, by its report, or in one that left none by what it kept as it went or the guard's
    file; 0 with none of them."""
    return next((path.stat().st_mtime for path in (folder / "report.json", folder / "progress.json", folder / VOID_FILE)
                 if path.exists()), 0)


def _stimuli(layout, table: Sets, state: dict) -> dict | None:
    """The stim report the run is judged with: the one an earlier judgment kept, unless it is void or its rows aren't
    known to be the run's (PM, 2026-12-31), else the newest. None is never kept, though a runner before 2026-12-24 kept
    its reason."""
    kept = state.get("judged_with")
    if kept and kept["stimuli_report"] != _no_stim(table) and (
            not voids(Path(layout.data) / "runs" / kept["stimuli_report"])) and not any(
            OTHER_ROWS.intersection(run["differs"]) for run in _stim_runs(layout, table, state["source"])
            if run["folder"] == kept["stimuli_report"]):
        return kept
    return stim_report(layout, table, state["source"], state.get("rows"))


def _wait_for_stimuli(layout, table: Sets, state: dict, out: Path | None = None) -> str | None:
    """Why no set may start, asked before every boot: a stimulus of this build failed, nobody has cleared one that could
    not be judged, or the stimuli give no passes here, or no sets that could be released (_no_stimuli). `out` is the
    run's folder, once it has one."""
    why = []
    if failed := failing(layout, table, state["source"]):
        said = "; ".join(f"{folder}: {gate} ({detail})" for gate, by in failed.items() for folder, detail in by.items())
        why.append(f"a stimulus of this build failed: {said}; only a new build of other commits clears that, and no "
                   f"{table.label} set starts before it")
    if held := uncleared(layout, table, state["source"]):
        said = "; ".join(f"{folder} ({run['why']}): {'; '.join(run['lines'])}" for folder, run in held.items())
        why.append(f"stimuli of this build that nobody could judge: {said}; no {table.label} set starts until a person "
                   f"has read them and cleared each run by its name, in its {CLEARED_FILE}")
    if not failed and (none := _no_stimuli(layout, table, state, out)):
        why.append(none)
    return "; ".join(why) or None


def _no_stimuli(layout, table: Sets, state: dict, out: Path | None) -> str | None:
    """Why the run's stimuli give it no passes: they are not sound, or not the last ones on these rows and from this
    Python; one that has its report keeps it over a later run that is only unsound. A later commit's Python (basis.py)
    also needs a stimulus run of its own, and the rows that every one of the build had: only the Python may have
    changed. Until these sets have begun, the stimuli's own instances have to be there whole too (_lacks), and their
    report has to say `ok`, as the release check asks (_not_ok). One that asks for the stimuli again says what that
    costs (_their_cost)."""
    def cost():
        return _their_cost(layout, table, state, out)

    source, rows = state["source"], state.get("rows")
    later = source["judge"] != source["revisions"]["source"]
    for run in reversed(_stim_runs(layout, table, source)) if later else ():
        if "rows" in run["differs"]:
            return (f"{_rows_text(run, rows)} changed since {run['folder']}: the Python of a later commit, "
                    f"{source['judge'][:8]}, judges a build only as it was; that takes a new build")
    try:
        found = _stimuli(layout, table, state)
        if (last := _that_decide(layout, table, source)) and last[0]["differs"]:  # beside a report that is kept
            raise _stim_held(layout, "the last stimulus run gives no pass here: "
                                     f"{last[0]['folder']}: {_no_pass(last[0], rows)}", last)
    except StimUndated as error:
        return f"{error}; no {table.label} set starts before that"
    except StimAhead as error:
        return f"{error}: check the clock; no {table.label} set starts before that"
    except (StimHeld, VoidsUnread) as error:
        return f"{error}; the {table.label} sets start once the stimuli have run again{cost()}"
    if later and found is None:
        return (f"the stimuli have not run from commit {source['judge'][:8]}; all of them run again before its sets"
                f"{cost()}")
    if not found or state.get("runs") or state.get("voids"):  # none, or these sets have begun (gate rule F)
        return None
    report, why = last[0]["report"], []
    if lacks := _lacks(table, found):
        old = "" if "instances" in report else (" is from before the runner read what the stimuli's own instances wrote "
                                                "(its report has no `instances`), so it")
        why.append(f"{old} lacks lines that the judge needs: {lacks}")
    if not_ok := _not_ok(report):
        why.append(f" did not pass: {not_ok}")
    if not why:
        return None
    return (f"the last stimulus run {found['stimuli_report']}{' and'.join(why)}; all stimuli run again before the "
            f"{table.label} sets start{cost()}")


def _lacks(table: Sets, found: dict) -> str:
    """Each gate that a stimulus report leaves without data for a line of its stimuli's own instances alone, and what is
    missing by stimulus: the judge's own reading (gates.ended), so a gate that failed is none of them, nor a count that
    the stimuli leave at 0."""
    said = {}
    for gate in table.stim_gates(found["stimuli"]):
        said.setdefault(gate.name.partition("-")[0], {}).update(dict.fromkeys(gate.lacks))
    return ", ".join(f"{name} ({'; '.join(lacks)})" for name, lacks in said.items() if lacks)


def _not_ok(report: dict) -> str:
    """Why a finished stimulus report does not say `ok` (stim.passed), or an empty text."""
    def reasons():
        for gate in report["gates"]:
            if gate["verdict"] != "pass":
                yield f"{gate['name']} {gate['verdict']} ({gate.get('detail') or 'no detail'})"
        for case in report["stimuli"]:
            seen = case.get("observation") or {}
            why = [f"void, {case['void']}"] if case.get("void") else [
                *filter(None, [seen.get("failure")]), *["its cleanup did not pass"] * (seen.get("cleanup") is not True)]
            if why:
                yield f"{label_of(case)}: {', '.join(why)}"
        if report.get("stopped") is False:
            yield "its world was not seen down"

    if report.get("ok") is True:
        return ""
    try:
        return "; ".join(reasons()) or f"its report says ok: {report.get('ok')}"
    except (KeyError, TypeError, AttributeError) as error:
        return f"its report can't be read ({type(error).__name__})"


def _their_cost(layout, table: Sets, state: dict, out: Path | None) -> str:
    """What running the stimuli again costs, for a refusal that asks for it: the release check goes by the folders'
    times and takes no sets that a stimulus run of their source commit came after (gate rule F). So this names the other
    sets with a counted run, but no --seeds run, which releases nothing, and none that a stimulus run came after
    already. A run that has its own folder (`out`) is told that it can't be released after them either."""
    def counted(its):
        return dict(its=its["source"]["revisions"]["source"] == state["source"]["revisions"]["source"]
                    and its.get("partial") is None and bool(its["runs"]))

    last = max((run["folder"][:15] for run in _stim_runs(layout, table, state["source"])), default="")
    names = [folder.name for folder in sorted((Path(layout.data) / "runs").glob(f"*-{table.key}-sets-*"))
             if (out is None or folder.name != out.name) and folder.name[:15] >= last
             and _said(folder, "state.json", counted).get("its")]
    said = ""
    if names:
        said = ("; a stimulus run takes counted sets of the same commit their ground, and the release check refuses "
                f"them then: {', '.join(names)} (gate rule F)")
    if out and state.get("partial") is None:
        said += ("; the release check takes no sets that were started before their stimuli, so new sets have to be "
                 "started after them (gate rule F)")
    return said


def _said(folder: Path, file: str, take, encoding="utf-8") -> dict | None:
    """What `take` finds in a folder's JSON file, or why it cannot be read: a list for the reader costs no verdict."""
    try:
        return take(json.loads((folder / file).read_text(encoding=encoding)))
    except FileNotFoundError:
        return dict(unread=f"no {file}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return dict(unread=f"{file} unreadable")


def _verdicts(report: dict) -> dict:
    return dict(gates={g["name"]: g["verdict"] for g in report.get("gates") or []})


def attempts(layout, table: Sets, out: Path, source) -> list[dict]:
    """Every stimulus folder of this build and every set folder of it but this run's, oldest first, so that a repeat is
    seen whatever the judge used (review of 2026-12-24): a stimulus report's gates, failure codes and aborts, a set's
    runs, faults, stop and gates, each world of it that ended by itself, and what of either the guard held (`voids`, no
    run of the count). A stimulus folder's `failing` are its failing lines by gate; with `voids` or `void_error` beside
    it they don't count (failing()). `differs` names what else than the commits was not this run's (_differs): the
    passes are none here then, the failing lines count. Its `unread_lines` are what the stimuli nobody could judge
    reported, with the `clearing` they have or lack (uncleared()), and its `guarded_lines` those of one the runner's own
    guard stopped, which count for nothing. A folder that cannot be read is named as such, since its build is
    unknown."""
    def stimuli(report):
        failures = [case["name"] + ("" if case.get("arg") is None else f"-{case['arg']}") + f": {code}"
                    for case in report.get("stimuli") or []
                    if (code := (case.get("observation") or {}).get("failure"))]
        return dict(_verdicts(report), failures=failures, aborted=[key for key in STIM_ABORTS if key in report])

    def sets(state, void):
        if state["kind"] != f"dojo-{table.key}-sets" or not _same_build(state["source"], source):
            return None
        count = {spec.name: 0 for spec in table.specs}
        for r in state["runs"]:
            count[r["set"]] += r.get("plan") not in void
        for end in state.get("world_ended") or []:
            _end_said(end)
        differs = _differs(state["source"], source)
        return dict(runs=count, faults=len(state.get("faults") or []), **({"differs": differs} if differs else {}),
                    **{key: state[key] for key in ("partial", "stopped_early", "world_ended") if state.get(key)})

    def held(folder):
        try:
            void = [{key: v[key] for key in ("plan", "set", "seed", "void")} for v in voids(folder).values()]
        except VoidsUnread as error:
            return dict(void_error=str(error))
        return dict(voids=void) if void else {}

    found = {}
    folders = Path(layout.data) / "runs"
    for run in _stim_runs(layout, table, source):
        folder = folders / run["folder"]
        said = dict(unread=run["unread"]) if run["unread"] else _said(folder, "report.json", stimuli)
        lines = {key: run[key] for key in ("failing", "unread_lines", "guarded_lines", "clearing", "differs")
                 if run[key]}
        found[folder.name] = dict(said, **held(folder), **lines)
    for folder in folders.glob(f"*-{table.key}-sets-*"):
        if folder.name != Path(out).resolve().name:
            guard = held(folder)
            void = {v["plan"] for v in guard.get("voids", [])}
            said = _said(folder, "state.json", lambda state, void=void: sets(state, void))
            if said is not None:
                found[folder.name] = dict(said, **guard)
                if "unread" not in said:
                    found[folder.name].update(_said(folder, "report.json", _verdicts))
    return [dict(folder=name, **said) for name, said in sorted(found.items())]


def _end_said(end: dict) -> dict:
    """What a report's head says of an end of another run's world; a TypeError or a KeyError for one nobody can read."""
    said = {key: end[key] for key in ("when", "at", *(["reason"] if "reason" in end else []))}
    if not all(isinstance(value, str) for value in said.values()):
        raise TypeError("world_ended")
    return dict(said, hung=True) if end.get("hung") else said


def _earlier_ends(tried: list[dict]) -> dict:
    """Every world of the other runs in `attempts` that ended by itself or hung, for the head of a report, if any did.
    New sets need no reason for it, since a person starts them (PM, 2026-12-30)."""
    ends = [dict(folder=a["folder"], **_end_said(end)) for a in tried for end in a.get("world_ended", [])]
    return dict(earlier_ends=ends) if ends else {}


def _paired(out: Path, state: dict, table: Sets, live: dict[str, Path] | None = None) -> list[tuple[dict, gates.Run]]:
    """Each run of the state, the void ones too, with its record and its own lines. A void run's record takes its span
    of the log, so that no other run is given it; so does the record of a run that crashed all the same (`unsaved`), and
    the judges get that run as any crashed one, without either. A run the harness killed a member in is neither manual
    nor crashed: the judges call both a run that did not clear. Nor do they get its part of DungeonClear.log."""
    found = []
    for session in state["sessions"]:
        name = session["name"]
        mine = [r for r in [*state["runs"], *state.get("voids", [])] if r["session"] == name]
        recorded = [r for r in mine if r["record"] is not None]
        log = (live or {}).get(name, out / name / "Server.log")
        spans, records = runs.spans(_lines(log), table.tags), [r["record"] for r in recorded]
        taken = [(r, gates.Run(record=None, lines=[], crashed=True) if r.get("unsaved") and run.record else run)
                 for r, run in zip(recorded, runs.pair(spans, records))]
        taken += [(r, runs.unrecorded(spans, records)) for r in mine if r["record"] is None]
        parts = dc_spans(log.with_name("DungeonClear.log"), [r["plan"] for r in mine])
        for r, run in taken:
            struck = run.record is None and not run.crashed
            run.dc_lines, run.no_dc_lines = (None, run.no_lines) if struck else parts[r["plan"]]
            run.manual = r["manual"] and (run.record is not None or run.crashed)
        found += taken
    return found


def assemble(out: Path, state: dict, table: Sets, live: dict[str, Path] | None = None) -> tuple[dict, tuple]:
    """Each set's runs in seed order, and every session's boot, from the run's directory; `live` names the Server.log of
    a session whose world still runs. A void run is none of them."""
    by_seed = {(r["set"], r["seed"]): run for r, run in _paired(out, state, table, live) if "void" not in r}
    sets_runs = {spec.name: [by_seed[(spec.name, s)] for s in spec.seeds() if (spec.name, s) in by_seed]
                 for spec in table.specs}
    boots = tuple(gates.Boot(lines=tuple(_lines(out / s["name"] / "boot-Server.log")),
                             errors=tuple(_lines(out / s["name"] / "boot-Errors.log")))
                  for s in state["sessions"] if s.get("booted", True))
    return sets_runs, boots


def _held(table: Sets, state: dict) -> list[str]:
    """The sets that start no more runs: the first one proof stopped, and every later one."""
    names = [spec.name for spec in table.specs]
    return names[min((names.index(name) for name in state.get("stopped_early", ())), default=len(names)):]


def _stop_early(table: Sets, out: Path, state: dict, live: dict[str, Path] | None = None) -> None:
    """proof: keep in the state each set whose lost runs leave its clear bar out of reach while it, or a later set, has
    runs left to start. Only a run read as no clear (False), or whose setup failed, is lost, never an unread one
    (None)."""
    if state.get("mode") != "proof":
        return
    sets_runs, _ = assemble(out, state, table, live)
    for at, (spec, needed) in enumerate(zip(table.specs, table.clears)):
        read = [False if setup_failure(run.record) else table.cleared(run) for run in sets_runs[spec.name]]
        lost = sum(1 for clear in read if clear is False)
        left = _left(table, state)
        if spec.total - lost < needed and any(later.name in left for later in table.specs[at:]):
            state.setdefault("stopped_early", {})[spec.name] = dict(clears=sum(1 for clear in read if clear is True),
                                                                    runs=len(read), needed=needed)


def _stop_text(stop: dict) -> str:
    return f"stopped: {stop['clears']} clears in {stop['runs']} runs, {stop['needed']} needed"


def _reads(table: Sets, gate: str) -> str | None:
    """The set whose runs a gate reads, None for one of the boot logs and the stimuli alone. A gate no rule places reads
    set A: a stop never leaves it a verdict over runs that did not happen."""
    if gate in table.runless:
        return None
    if gate == CLEAR_GATES["B"]:
        return "B"
    return "S5" if gate == "G10" and (table.s5_runs or table.xp_lines is not None) else "A"


def _stopped_gate(table: Sets, state: dict, sets_runs: dict, gate: gates.Gate) -> gates.Gate:
    """A gate of a run that proof stopped: a stopped set's clear gate fails, a gate over a set whose runs did not all
    happen is no data, and any other is the judge's."""
    name = _reads(table, gate.name)
    if name is None:
        return gate
    if name in state["stopped_early"] and gate.name == CLEAR_GATES[name]:
        return gates.Gate(gate.name, "fail", _stop_text(state["stopped_early"][name]))
    total = next(spec.total for spec in table.specs if spec.name == name)
    return gate if len(sets_runs[name]) == total else gates.Gate(gate.name, "no data", STOPPED)


def _with_failing(judged: list, failed: dict[str, dict[str, str]], used: str) -> list:
    """The gates, each failed that a stimulus run of this build has a failing line for (failing()), and named with its
    run: but for the line of the one the judge used, `used`, that failed its gate already."""
    def fail(gate, by, *said):
        return gates.Gate(gate, "fail", "; ".join([*said, *(f"failing stimulus line in {folder}: {detail}"
                                                            for folder, detail in by.items())]))

    out = []
    for gate in judged:
        by = {folder: detail for folder, detail in failed.get(gate.name, {}).items()
              if gate.verdict != "fail" or folder != used}
        out.append(fail(gate.name, by, gate.detail) if by else gate)
    named = {gate.name for gate in judged}
    return out + [fail(gate, by) for gate, by in failed.items() if gate not in named]


def _stimuli_show(layout, table: Sets, name: str, source) -> tuple[list[str], dict | None]:
    """What the stimulus run that the sets are judged with shows of the build's counters (gate rule H; PM, 2026-12-31):
    the whole lines of its stimuli's instances for the judge, and for the report the run with its hashes, and each
    counter's value with the stimulus and the line. They come from the very same source alone, and never from a void
    stimulus. None where no line shows any."""
    def take(report):
        logs = report.get("native_logs") or {}
        said = dict(folder=name, kind=report["kind"], counters={}, nothing=[], differs=[],
                    worldserver_sha256=report["source"].get("worldserver_sha256"),
                    logs={session: hashes.get("Server.log") for session, hashes in logs.items()})
        lines = []
        for case in report["stimuli"]:
            if case.get("void") or case.get("refused"):
                continue
            for line in (report.get("instances") or {}).get(case.get("token"), {}).get("shows", ()):
                if not isinstance(line, str) or not (shown := table.instance.shows(line)):
                    continue
                lines.append(line)
                by = f"stimulus {label_of(case)}, {line.split()[0]} instance={entered(case)}"
                said["counters"] |= {counter: dict(value=value, by=by, line=line) for counter, value in shown.items()
                                     if value > said["counters"].get(counter, dict(value=0))["value"]}
        if lines and report["source"] != source:
            lines = []
            said.update(counters={}, nothing=["another source than the run's"])
        return dict(lines=lines, said=said if said["counters"] or said["nothing"] else None)

    found = _said(Path(layout.data) / "runs" / name, "report.json", take)
    return found.get("lines", []), found.get("said")


def _items(layout, table: Sets, state: dict) -> frozenset[int]:
    """The ids of the loot that were in the dojo world's item_template when the run began. If the table's list has grown
    since, they are asked for again, but only while the rows are still those of the run (PM, 2026-12-31)."""
    if new := sorted(set(table.item_ids) - set(state.get("items", ()))):
        absent = missing_items(layout, table.item_ids)
        now = basis.rows(layout).get(ITEMS)
        if now is None or now != (state.get("rows") or {}).get(ITEMS):
            raise LayoutError(f"{ITEMS} has changed since the run began, and nobody asked it then for the "
                              f"{table.label}'s {', '.join(map(str, new))}")
        state["items"] = _all_there(table, absent)
    return frozenset(state["items"])


def judge(layout, table: Sets, out: Path, state: dict, load_ids, report: dict, named=()) -> dict:
    """`named`: whole lines of other runs of this build, which show a counter to the judge (gate rule H)."""
    whole = [_items(layout, table, state)] if table.s5_runs else []  # may refuse, so before anything is saved
    if table.limit:
        report["limit"] = table.limit
    report["attempts"] = attempts(layout, table, out, state["source"])
    report["rows_unknown"] = rows_unknown(layout, table, state["source"])
    report.update(_earlier_ends(report["attempts"]))
    sets_runs, boots = assemble(out, state, table)
    a, b = (sets_runs[spec.name] for spec in table.specs[:2])
    # The first report a judgment finds is the run's for good, saved before the judge can raise, unless it is void.
    found, none = None, _no_stim(table)
    try:
        if (found := _stimuli(layout, table, state)) is None:
            state.pop("judged_with", None)
        elif found != state.get("judged_with"):
            state["judged_with"] = found
            _save(out, state)
    except StimHeld as error:
        none = str(error)
        state.pop("judged_with", None)
    except VoidsUnread as error:  # it may be void or not: one kept before stays the run's
        none = str(error)
    used = found or dict(stimuli_report=f"none found: {none}", stimuli={})
    stimuli = dict(used["stimuli"])
    report["stimuli_report"] = used["stimuli_report"]
    s5 = sets_runs[table.specs[2].name] if len(table.specs) > 2 else []
    if table.s5_runs:
        report["xp"] = "S5's runs go to the judge, whose G10 reads them"
    elif table.xp_lines is not None:
        clears = [r for r in s5 if table.cleared(r) is True]
        if clears:
            stimuli["xp"], report["xp"] = table.xp_lines(clears, state["cap"])
        else:
            stimuli["xp"], report["xp"] = [], ("S5's run was not a clear" if s5 else "no S5 run")
    else:
        report["xp"] = f"no S5: G10 reads set A's own dojo_{table.key}_xp lines"
    if found and table.instance:
        shows, said = _stimuli_show(layout, table, found["stimuli_report"], state["source"])
        named = [*named, *shows]
        if said:
            report["shown_by"] = [*report.get("shown_by", ()), said]
    judged = table.judge(a, b, *([s5] if table.s5_runs else []), stimuli, boots, load_ids, *whole,
                         **(dict(named=named) if named else {}))
    if why := report.get("void_error"):  # any run may be void: neither a pass nor a loss
        judged = [gates.Gate(g.name, "no data", why) for g in judged]
    elif state.get("stopped_early"):
        judged = [_stopped_gate(table, state, sets_runs, g) for g in judged]
    if not report.get("void_error"):
        judged = _with_failing(judged, failing(layout, table, state["source"]), used["stimuli_report"])
    if state.get("partial") is not None:  # the gates name themselves; none of them judges a partial run
        judged = [gates.Gate(g.name, "partial", PARTIAL) for g in judged]
    report["gates"] = [asdict(g) for g in judged]
    every = [r for rs in sets_runs.values() for r in rs]
    report["no_lines"] = runs.reason_counts(every)
    report["crashed"] = sum(1 for r in every if r.crashed)
    report["manual"] = sum(1 for r in every if r.manual)
    report["boots"] = len(boots)
    _counts(table, out, state, report)
    report["ok"] = (bool(judged) and all(g.verdict in ("pass", "report") for g in judged)
                    and not state.get("stopped_early") and not uncleared(layout, table, state["source"]))
    return report


def _seeds_of(spec: SetSpec, partial: dict | None) -> tuple[int, ...]:
    """A set's seeds in this run: all of them, or a partial run's first N (none of a set it does not name)."""
    return spec.seeds() if partial is None else spec.seeds()[:partial.get(spec.name, 0)]


def _set_seeds(table: Sets) -> dict[str, list[int]]:
    """Each set's seeds in order, as state.json keeps them."""
    return {spec.name: list(spec.seeds()) for spec in table.specs}


def _refuse_other_seeds(table: Sets, state: dict) -> None:
    """A run goes on, and is judged, only on the seeds it began with. A state from before the seed lists names none: it
    began on OLD_SEEDS, whatever its table holds now."""
    began = state.get("set_seeds", OLD_SEEDS)
    for name, seeds in _set_seeds(table).items():
        if began.get(name) != seeds:
            raise LayoutError(f"the run began with set {name}'s seeds {', '.join(map(str, began.get(name) or ()))}; "
                              f"the {table.label} table holds {', '.join(map(str, seeds))}: start a new one")


def _partial(table: Sets, seeds: dict | None, only) -> dict[str, int] | None:
    """--seeds as the run keeps it, in the table's order; refused when it names no set, a set the table lacks, or a count
    outside 1 to the set's own, or comes with --only (it names its own sets)."""
    if seeds is None:
        return None
    if only:
        raise LayoutError("--seeds names its own sets; it does not go with --only")
    totals = {spec.name: spec.total for spec in table.specs}
    bad = [f"{k}={n}" for k, n in seeds.items() if k not in totals or type(n) is not int or not 1 <= n <= totals[k]]
    if not seeds or bad:
        raise LayoutError("--seeds takes SET=N, N from 1 to the set's own count ("
                          + ", ".join(f"{k} {n}" for k, n in totals.items()) + "): " + (", ".join(bad) or "none given"))
    return {spec.name: seeds[spec.name] for spec in table.specs if spec.name in seeds}


def _mode_of(state: dict) -> str:
    """The mode the run began in. A state from before the modes ran everything, and names no seeds either; one that
    names its seeds and no mode was changed by hand."""
    if "mode" not in state and "set_seeds" in state:
        raise LayoutError("the run's state.json names its seeds and no mode, so it was changed; start a new one")
    return state.get("mode", "read")


def _refuse_mode(table: Sets, mode: str | None, partial: dict | None) -> None:
    if mode is not None and mode not in MODES:
        raise LayoutError(f"the sets' mode is {' or '.join(MODES)}, not {mode}")
    if mode == "proof" and partial is not None:
        raise LayoutError("a --seeds run gives no verdict; it does not go with proof mode")
    if mode == "proof" and not table.clears:
        raise LayoutError(f"the {table.label} table names no clear bars for proof mode")


def _failed_setups(state: dict) -> list[dict]:
    """Each fault with its reason, so that nobody has to dig for a rerun's cause, then each lost run whose setup failed,
    or whose world was gone before what its group wore was saved; the stage and the reason are dungeon-clear's. A run its
    group's gear or rest ruled out names its result, and so does one never saved. One the guard held counts as neither:
    it is void, with the hold's reason."""
    keep = ("set", "seed", "why", "setupStage", "failReason", "result", "void")
    ended = {end["session"] for end in state.get("world_ended", []) if not end.get("hung")}
    return [dict({k: fault[k] for k in keep if k in fault},
                 counted="void" if "void" in fault else
                 fault.get("counted") or ("gear fault" if "gear" in fault else "setup fault"))
            for fault in state.get("faults", [])] + [
        dict(set=r["set"], seed=r["seed"], counted="lost run", **failure)
        for r in state["runs"] if (failure := setup_failure(r["record"]))] + [
        dict(set=r["set"], seed=r["seed"], counted="lost run", result=r["record"].get("result"),
             why=("its world ended before its characters were saved: " if r["session"] in ended else
                  "its runner never closed its world, and ") + r["unsaved"])
        for r in state["runs"] if r.get("unsaved")] + [
        dict(set=r["set"], seed=r["seed"], counted="void", void=r["void"], **failure)
        for r in state.get("voids", []) if (failure := setup_failure(r["record"]))]


def _counts(table: Sets, out: Path, state: dict, report: dict) -> None:
    if state.get("stopped_early"):
        report["stopped_early"] = state["stopped_early"]
    if state.get("world_ended"):
        report["world_ended"] = state["world_ended"]
    report["faults"] = len(state.get("faults", []))
    report["failed_setups"] = _failed_setups(state)
    report["gear"] = [dict(set=r["set"], seed=r["seed"], **{k: v for k, v in r["gear"].items() if k != "members"})
                      for r in state["runs"] if r.get("gear")]
    # What every run with a record of its own rested by. A crashed run and a setup lost in the instance hold no reading;
    # those count as lost all the same.
    report["settings"] = state.get("settings", "not measured")
    report["voids"] = _void_list(table, out, state)
    if capped := _capped(state):
        report["void_cap"] = "; ".join(capped.values())
    report["not_booted"] = sum(1 for s in state["sessions"] if s.get("booted") is False)


def _left(table: Sets, state: dict) -> dict[str, int]:
    """The runs each set still has to start: none of a set that a stop holds back."""
    done, held = {(r["set"], r["seed"]) for r in state["runs"]}, _held(table, state)
    left = {spec.name: sum(1 for s in _seeds_of(spec, state.get("partial")) if (spec.name, s) not in done)
            for spec in table.specs if spec.name not in held}
    return {k: v for k, v in left.items() if v}


def _out_of_date(layout, table: Sets, out: Path) -> str:
    """What a refused judgment says of the report.json it leaves: that it is out of date, if the guard's file has a void
    it does not list, or leaves that open and the report does not say so, if the stimulus run it names is void, if a
    stimulus run of its build has a failing line it does not count (it lacks it, or took the run for a void one), or if
    one has unread lines that nobody has cleared and it does not say so."""
    said = _said(out, "report.json", lambda r: dict(
        plans=[v["plan"] for v in r.get("voids", [])], error=r.get("void_error"),
        stimuli=str(r.get("stimuli_report")), source=r.get("source"),
        failing={(a["folder"], gate) for a in r.get("attempts") or [] if not (a.get("voids") or a.get("void_error"))
                 for gate in a.get("failing") or ()},
        uncleared={a["folder"] for a in r.get("attempts") or [] if "unread" in (a.get("clearing") or {})}))
    if "unread" in said:
        return ""
    why = []
    try:
        if new := [f"{plan} (set {void['set']} seed {void['seed']}: {void['void']})"
                   for plan, void in voids(out).items() if plan not in said["plans"]]:
            why.append(f"void and not in it: {', '.join(new)}")
    except VoidsUnread as error:
        if not said["error"]:
            why.append(str(error))
    stimuli = Path(layout.data) / "runs" / said["stimuli"]
    try:
        if os.path.isdir(stimuli) and (held := voids(stimuli)):
            why.append(f"its stimulus run, {stimuli.name}, is void ({next(iter(held.values()))['void']})")
    except VoidsUnread as error:
        why.append(str(error))
    if new := [f"{folder}: {gate} ({detail})" for gate, by in failing(layout, table, said["source"]).items()
               for folder, detail in by.items() if (folder, gate) not in said["failing"]]:
        why.append(f"failing stimulus lines it does not count: {', '.join(new)}")
    if new := [folder for folder in uncleared(layout, table, said["source"]) if folder not in said["uncleared"]]:
        why.append(f"nobody could judge some stimuli of its build, or has cleared their runs: {', '.join(new)}, so no "
                   "report from before them is ok")
    return f". The report.json on disk is out of date; {'; '.join(why)}" if why else ""


def rejudge(layout, table: Sets, out: Path, log=print, shown_by=()) -> dict:
    """Judge a finished run again from its directory alone; the report is written beside it, and the one before it is
    kept. How the run ended and its errors come from that one, or the run is not ok (`taken_over`: _run_end). A refusal
    leaves the old report as it was, and says so when it is out of date. `shown_by`: folders of other runs of its build
    whose lines show a counter to the judge; the report says what each gave."""
    out = Path(out).absolute()  # the report names its folder, also when it is judged as "."
    try:
        return _rejudge(layout, table, out, shown_by)
    except LayoutError as error:
        raise LayoutError(f"{error}{_out_of_date(layout, table, out)}") from None


def shown_text(report: dict) -> list[str]:
    """What the folders of --shown-by and the stimuli gave, and each run of a folder that gave nothing."""
    out = []
    for said in report.get("shown_by", []):
        hashes = [f"{name} {(value or 'unknown')[:12]}" for name, value in
                  (("worldserver", said["worldserver_sha256"]), *((f"{s}/Server.log", h) for s, h in said["logs"].items()))]
        out.append(f"shown by {said['folder']} ({', '.join(hashes)}"
                   + (f"; its own: {', '.join(said['differs'])}" if said["differs"] else "") + "): "
                   + (", ".join(f"{name} {c['value']} ({c['by']})" for name, c in said["counters"].items())
                      or "no counter above 0"))
        out += [f"nothing from {said['folder']}, {why}" for why in said["nothing"]]
    return out


def _run_end(out: Path, state: dict) -> tuple[dict, dict]:
    """What only the runner saw of a run, from the report before a judgment: how it ended (RUN_END) and its errors; and
    the judgment's word on where they come from. Nothing, and why, without this run's own report of its last session: a
    runner killed before it wrote one leaves an earlier session's. The judge's own error is only named, for this
    judgment takes its place, and a resume could not clear it under the commit that repaired the judge."""
    try:
        text = (out / "report.json").read_bytes()
        before = json.loads(text)
        end = {key: before[key] for key in RUN_END}
        own = (Path(before["out"]).name, before["source"]) == (out.name, state["source"])
    except FileNotFoundError:
        return {}, dict(unread="no report.json")
    except KeyError as error:
        return {}, dict(unread=f"report.json names no {error.args[0]}")
    except (OSError, ValueError, TypeError):
        return {}, dict(unread="report.json unreadable")
    if not own:
        return {}, dict(unread="report.json is another run's")
    if end["sessions"] != len(state["sessions"]):
        return {}, dict(unread="report.json is from before the run's last session")
    taken = end | {key: before[key] for key in RUN_ERRORS if key in before}
    said = dict(sha256=hashlib.sha256(text).hexdigest(), fields=[*taken])
    return taken, said | {key: before[key] for key in ("judge_error",) if key in before}


def _rejudge(layout, table: Sets, out: Path, shown_by=()) -> dict:
    if shown_by and table.shown_by is None:
        raise LayoutError(f"the {table.label} judge takes no --shown-by yet")
    kept = (out / "state.json").read_text(encoding="utf-8")
    state = json.loads(kept)
    if state.get("kind") != f"dojo-{table.key}-sets":
        raise LayoutError(f"{out.name} holds no {table.label} sets; nothing to judge")
    _refuse_other_seeds(table, state)
    paths, layers = _paths(layout, table)
    if ids.fingerprints(paths + layers) != state["sql"]:
        raise LayoutError("the --sql-out files changed since the run; G1 would judge other rows")
    if why := _uncounted(layout, table):
        raise LayoutError(why)
    void_error = None
    try:
        if _take_voids(out, state):
            _stop_early(table, out, state)
    except VoidsUnread as error:
        void_error = str(error)
    if end := _unexplained(out, state):
        raise LayoutError(f"{_ended_text(end)}. Find out why; then --resume it with --reason \"...\"")
    build = state["source"]["revisions"]["source"]
    judged_by = basis.named(build)
    report = dict(kind=f"dojo-{table.key}-sets", format=1, ok=False, out=str(out), source=state["source"],
                  sql=state["sql"], overlay=state.get("overlay", table.overlay), mode=_mode_of(state),
                  left=_left(table, state), paused=None, void_error=void_error, judged_by=judged_by,
                  merges=basis.merges(build, judged_by), rows=state.get("rows"))
    if state.get("partial") is not None:
        report["partial"] = state["partial"]
    if report["left"]:
        void = len(_voided(state))
        raise LayoutError("the run is not finished (" + ", ".join(f"{k} {v}" for k, v in report["left"].items())
                          + " left" + (f", {void} void in {VOID_FILE}" if void else "") + "); --resume it")
    if "native_logs" not in state["sessions"][-1] or any("pending" in r for r in state["runs"]):
        raise LayoutError("the run's last session has not kept its logs, or a run's record is not read yet: its runner "
                          "still holds the run, or died; wait for it, or --resume it")
    named = ()
    if shown_by:
        named, report["shown_by"] = table.shown_by(shown_by, state["source"])
    taken, report["taken_over"] = _run_end(out, state)
    judge(layout, table, out, state, ids.load_ids(paths, layers=layers), report, named)
    report.update(taken)
    report["ok"] = report["ok"] and report.get("stopped") is True and not any(key in report for key in RUN_ERRORS)
    if state != json.loads(kept):  # the guard takes every run of this start of the world with an open attempt
        _save(out, state)
    _write_report(out, report)
    return report


@dataclass(frozen=True)
class Checked:
    """What the checks before the first boot read: a run keeps its source, sql and cap."""
    load_ids: gates.LoadIds
    preflight: dict
    source: object
    sql: dict
    cap: int
    rows: dict  # each table's checksum (basis.read)


def _refuse_other_limit(layout) -> None:
    """No judged run starts on another pause limit than dungeon-clear's own, which every provision writes. The patrol
    scenarios get their longer one through their world's environment, never through this file."""
    path = layout.configs / DC_CONF
    value = read_conf(path).get(PAUSE_KEY) if path.is_file() else None
    named = re.findall(rf"(?m)^\s*{re.escape(PAUSE_KEY)}\s*=",
                       path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else []
    if len(named) > 1:  # the core takes the first, and read_conf the last
        raise LayoutError(f"{path}: {PAUSE_KEY} is there {len(named)} times; leave one, {runs.PAUSE_GRACE_S}")
    if value != str(runs.PAUSE_GRACE_S):
        raise LayoutError(f"{path}: {PAUSE_KEY} is {value}, and no judged run starts with another than "
                          f"{runs.PAUSE_GRACE_S}; 'realm provision' puts it back")


def refuse_unloaded(layout, table: Sets, paths, layers) -> None:
    """Refuse a dojo world that lacks a row of the table's --sql-out files, any id of theirs or one of the rows that no
    id tells (`world_rows`), or in which a spell counted as a hit can hit nobody."""
    if gaps := missing_rows(layout, ids.by_source(paths, layers=layers)):
        raise LayoutError(f"the dojo world lacks rows of the {table.label} --sql-out files: "
                          + ", ".join(f"{k} {v}" for k, v in sorted(gaps.items())) + "; sql-load them first")
    if table.world_rows and (absent := missing_world_rows(layout, table.world_rows)):
        raise LayoutError(f"the dojo world lacks rows of the {table.label} --sql-out files: " + ", ".join(absent)
                          + "; sql-load them first")
    if why := read_hits(layout, table.label, table.hits, paths, layers)[0]:
        raise LayoutError(why)


def check(layout, table: Sets) -> Checked:
    """Every check before the first boot, on a stopped realm; the first one that fails refuses the run."""
    if why := refusal(layout, table):
        raise LayoutError(why)
    if world.running(layout):
        raise world.WorldError(f"the {table.label} sets require a stopped dedicated dojo realm{world.given_text(layout)}")
    _refuse_other_limit(layout)
    paths, layers = _paths(layout, table)
    try:
        load_ids = ids.load_ids(paths, layers=layers)
    except ids.SqlOutError as error:
        raise LayoutError(str(error)) from None
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    source, rows = basis.read(layout)
    refuse_unloaded(layout, table, paths, layers)
    if table.item_ids:
        _all_there(table, missing_items(layout, table.item_ids))
    return Checked(load_ids, preflight, source, ids.fingerprints(paths + layers), _cap(layout), rows)


class Sessions:
    """A run's sessions, one world at a time: each boot's checks and boot log, and its native logs at its end."""

    def __init__(self, layout, out: Path, state: dict, label: str, log):
        self.layout, self.out, self.state, self.label, self.log = layout, out, state, label, log
        self.live: dict | None = None  # the session whose world is up
        self.up = False  # its world did start: one that never came up has an error of its own
        self.last_plan: str | None = None  # its last plan, to drain before the next one starts

    def end(self, where) -> None:
        """Stop the session's world, if there is one. A world that was up and runs on after a stop that failed hung: its
        end is noted at `where()`, as `note_end` takes it. Ctrl+C in the stop says nothing of the world."""
        if self.live is None:
            return
        try:
            up = world.running(self.layout)
            try:
                world.stop(self.layout, log=self.log)  # a world that went down: retires its pid record and temp files
            except Exception:
                if self.up and world.running(self.layout):
                    self.note_end(where(), hung=True)
                raise
            self.live["closed"] = up  # it stopped as it was asked to, so whoever had logged out by then is saved
            _save(self.out, self.state)  # a runner killed in the copying below must not make it one never closed
        finally:  # a stop that fails still keeps the session's logs
            self.live["native_logs"] = offline.retain_runtime_logs(self.layout, self.out / self.live["name"],
                                                                   self.live["started_at"])
            _save(self.out, self.state)
            self.live, self.last_plan, self.up = None, None, False

    def note_end(self, at: dict, **known) -> dict:
        """Keep the end of the session's world, once, with the time the runner saw it. `at` is where the run was: `when`
        in words, `set`, `seed`, and `plan`, which is None once that attempt is over, so no hold of it excuses the
        end."""
        name, ends = self.live["name"], self.state.setdefault("world_ended", [])
        if not ends or ends[-1]["session"] != name:
            ends.append(dict(at, session=name, at=time.strftime("%Y-%m-%d %H:%M:%S"),
                             log=str(self.out / name / "Server.log"), **known))
        _save(self.out, self.state)
        return ends[-1]

    def by_itself(self, at: dict, attempt: bool) -> None:
        """The world is gone, and the runner did not stop it. If the guard names the attempt it was under, maybe a
        moment after, the run goes on in a new world; with no plan known, an attempt whose name the run never had. Else
        it stops here (PM, 2026-12-24), as it does once the attempt is over (`attempt` False): the guard ends the runner
        before it shuts a world down (PM, 2026-12-25). The end is kept before the guard's file is read: a file nobody
        can read, or a runner killed in the wait, leaves it to be explained."""
        end, state = self.note_end(at), self.state
        if "reason" not in end:
            time.sleep(GUARD_WAIT_S)
            held = voids(self.out)
            if attempt and at["plan"] is None:
                known = {entry.get("plan") for entry in [*state["runs"], *state.get("voids", []), *state["faults"]]}
                void = next((void for name, void in held.items() if name not in known), None)
            else:
                void = held.get(end["plan"])
            if void is None:
                raise WorldEnded(_ended_text(end))
            _guard_held(state, end, void)
            _save(self.out, state)
        self.end(lambda: at)

    def start(self) -> None:
        world.start(self.layout, log=self.log)

    def boot(self) -> str | None:
        """Why the live realm keeps the world from starting, or None once it is up with its bot pool."""
        basis.hold(self.layout, self.state["rows"])
        if stopped := presence.owner_offline(self.layout, self.log, label=self.label):
            return stopped
        provision.ensure_accounts(self.layout, provision.DRIVER_ACCOUNT, log=self.log)
        self.live = session = dict(name=f"s{len(self.state['sessions']) + 1}", started_at=time.time())
        (self.out / session["name"]).mkdir(exist_ok=True)
        self.state["sessions"].append(session)
        _save(self.out, self.state)
        try:
            self.start()
            self.up = True
        finally:  # a world that failed to start still leaves its boot log for G1, if it wrote one since it began
            _keep_boot(self.layout, self.out / session["name"], session)
            _save(self.out, self.state)
        for attempt in range(POOL_TRIES):
            short = {c: n for c, n in pool_counts(self.layout).items() if n < POOL_NEED}
            if not short:
                _keep_boot(self.layout, self.out / session["name"], session)  # as it stands before its first plan
                _save(self.out, self.state)
                return None
            if attempt + 1 < POOL_TRIES:
                time.sleep(POOL_RETRY_S)
        raise world.WorldError(f"the add-class pool holds fewer than {POOL_NEED} on the driver's side: "
                               + ", ".join(f"class {c}: {n}" for c, n in sorted(short.items())))


def run(layout, table: Sets, only=None, resume=None, seeds=None, mode=None, reason=None, log=print) -> dict:
    partial = _partial(table, seeds, only)
    _refuse_mode(table, mode, partial)
    if only and (unknown := [name for name in only if name not in {spec.name for spec in table.specs}]):
        raise LayoutError(f"the {table.label} sets hold no set {', '.join(unknown)}")
    checked = check(layout, table)
    source, sql, cap = checked.source, checked.sql, checked.cap
    if resume:
        out = Path(resume).absolute()
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        if state.get("kind") != f"dojo-{table.key}-sets" or not _same_build(state.get("source"), source):
            raise LayoutError(ANOTHER_RUN)
        _refuse_other_seeds(table, state)
        if why := gear.refuse_older(state) or rest.refuse_older(state, table.rest):
            raise LayoutError(f"the run can't be resumed: {why}")
        if seeds is not None and partial != state.get("partial"):
            raise LayoutError(f"the run began with --seeds {state.get('partial') or 'none (every seed)'}; resume it "
                              "without --seeds or with the same")
        if only and state.get("partial") is not None:
            raise LayoutError("the run is partial (--seeds); it resumes without --only")
        if state.get("sql") != sql:
            raise LayoutError("the --sql-out files changed since the run began; start a new one")
        if state.get("cap") != cap:
            raise LayoutError(f"the realm's MaxPlayerLevel is {cap}, the run began at {state.get('cap')}; "
                              "start a new one")
        # A state from before #752 names no overlay: its table's pin was then the only one the sets accepted.
        began = state.get("overlay", table.overlay)
        if began != layout.rules_overlay:
            raise LayoutError(f"the run began under the {began} overlay and the layout names {layout.rules_overlay}; "
                              f"provision {began} to resume it, or start a new one")
        mode_began = _mode_of(state)
        if mode is not None and mode != mode_began:
            raise LayoutError(f"the run began in {mode_began} mode; resume it without --mode or with the same")
        state["overlay"] = began
        state["mode"] = mode_began
        state["set_seeds"] = _set_seeds(table)
        state.setdefault("faults", [])
        state.setdefault("inflight", None)
        _recover_logs(layout, out, state)
        _save(out, state)
        _explain(out, state, reason)  # a refusal names a log that is there
        _save(out, state)
        # Not before the world's end is explained, or the run is left behind with nobody asked.
        if names := basis.moved(state.get("rows", checked.rows), checked.rows):
            raise LayoutError(f"rows of {names} changed since the run began; start a new one")
        if state["source"] != source:
            raise LayoutError(ANOTHER_RUN)
        _settle(layout, out, state, table)
        _save(out, state)
    else:
        _explain(None, {}, reason)
        if why := _wait_for_stimuli(layout, table, dict(source=source, rows=checked.rows)):
            raise LayoutError(why)
        out = Path(layout.data) / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-{table.key}-sets-"
                                             + uuid.uuid4().hex[:8])
        out.mkdir(parents=True, exist_ok=False)
        state = dict(kind=f"dojo-{table.key}-sets", format=1, source=source, sql=sql, cap=cap, rows=checked.rows,
                     overlay=layout.rules_overlay, mode=mode or "read", set_seeds=_set_seeds(table),
                     quality=gear.QUALITY, settings=dict(table.rest), sessions=[], runs=[], faults=[], inflight=None)
        if table.item_ids:
            state["items"] = sorted(table.item_ids)  # each was there (check)
        if partial is not None:
            state["partial"] = partial
        _save(out, state)
    report = dict(kind=f"dojo-{table.key}-sets", format=1, ok=False, out=str(out), source=source, sql=sql,
                  preflight=checked.preflight, overlay=state["overlay"], mode=state["mode"], paused=None,
                  void_error=None, judged_by=source["judge"],
                  merges=basis.merges(source["revisions"]["source"], source["judge"]), rows=state["rows"])
    if state.get("partial") is not None:
        report["partial"] = state["partial"]
    for said in basis.to_read(report["merges"]):
        log(f"{table.label} sets: {said}")
    for folder in rows_unknown(layout, table, source):
        log(f"{table.label} sets: nobody knows the rows of {folder}; before the sets a person writes what shows them")
    report.update(_earlier_ends(attempts(layout, table, out, source)))
    for end in report.get("earlier_ends", []):
        log(f"{table.label} sets: in {end['folder']} {how_ended(end)} {end['when']}, {end['at']}: "
            + end.get("reason", "no reason yet"))
    sessions = Sessions(layout, out, state, f"{table.label} sets", log)

    def next_seed():
        """The first seed with no run, in the table's order: a fault's or a void's again, else the next."""
        done = {(r["set"], r["seed"]) for r in state["runs"]}
        return next(((spec, seed) for spec in table.specs if not only or spec.name in only
                     for seed in _seeds_of(spec, state.get("partial")) if (spec.name, seed) not in done), None)

    def take_voids():
        """What the guard held, before anything is decided on the runs."""
        new = _take_voids(out, state)
        if not new:
            return
        _save(out, state)
        for void in new:
            log(f"{table.label} set {void['set']} seed {void['seed']}: plan {void['plan']} is void ({void['void']})")
        if why := _void_stop(state, new):
            raise world.WorldError(why)

    def where(when: str) -> tuple[dict, bool]:
        """Where the run is, `when` it is under way, and whether it is: its record ends an attempt, also one that comes
        in the same poll as the end of the world (PM, 2026-12-30)."""
        under_way = attempt and (plan is None or not over(layout, plan))
        return dict(when=(when if under_way else "after {}").format(f"set {spec.name} seed {seed}"), set=spec.name,
                    seed=seed, plan=plan if under_way else None), under_way

    def keep_count() -> None:
        if 0 < faults_in_row < FAULTS_IN_ROW:  # a reason is no word on them: a resume counts on
            state["faults_in_row"] = faults_in_row

    def at_its_end() -> dict:
        """Where the run is as its world is found gone or hung, for `note_end`."""
        keep_count()
        return where("at {}")[0]

    def by_itself(when: str) -> None:
        keep_count()
        sessions.by_itself(*where(when))

    def planned(spec, seed) -> dict:
        return {} if table.variants is None else dict(variant=table.variants(spec, seed))

    def clear_force(spec, seed, kept):
        """After a failed setup in a world still up: the force no instance took is pending."""
        if table.variants is None or not world.running(layout):
            return
        label = f"{table.label} set {spec.name} seed {seed}"
        try:
            with world.ra(layout) as client:
                force(client, table, "clear", label)
        except (RaError, world.WorldError, OSError):  # a dead world refuses RA's connect (OSError)
            if world.running(layout):
                raise
            log(f"{label}: the world went down before the clear")
        else:
            kept["force"] = "cleared"
            _save(out, state)
            log(f"{label}: cleared the pending force")

    faults_in_row = state.get("faults_in_row", 0)
    spec = seed = plan = None  # the last attempt; its plan once the runner knows it
    attempt = False  # it is not over yet
    try:
        while True:
            take_voids()
            if sessions.live is not None and not world.running(layout):
                log(f"{table.label} sets: the world went down between runs")
                by_itself("after {}")
            if (at := next_seed()) is None:
                break
            if sessions.last_plan is not None:
                _drain(layout, sessions.last_plan)
            _stop_early(table, out, state,
                        {sessions.live["name"]: Path(layout.logs) / "Server.log"} if sessions.live else None)
            if at[0].name in _held(table, state):
                _save(out, state)
                log(f"{table.label} sets: " + ", ".join(f"set {name} {_stop_text(stop)}" for name, stop
                                                        in state["stopped_early"].items()) + "; no more runs start")
                break
            (spec, seed), plan, attempt = at, None, True
            # A resume has kept the last session's logs by now, before the new stimulus run overwrites them.
            if sessions.live is None and (stopped := _wait_for_stimuli(layout, table, state, out)
                                           or sessions.boot()):
                report["paused"] = stopped
                break
            entry: dict = {}

            def started(its_plan, spec=spec, seed=seed):
                nonlocal plan
                plan = its_plan
                state["inflight"] = dict(set=spec.name, seed=seed, session=sessions.live["name"], plan=plan,
                                         **planned(spec, seed))
                _save(out, state)

            def launched(plan, run, entry=entry):
                entry.update(state["inflight"], run=run, record=None, manual=False, crashed=False, pending=True)
                state["inflight"] = None
                state["runs"].append(entry)
                state.pop("faults_in_row", None)
                _save(out, state)

            def stopping(plan, entry=entry):
                if entry:
                    entry["manual"] = True
                    _save(out, state)

            try:
                result = run_one(lambda: world.ra(layout), layout, table, spec, seed, log, on_start=started,
                                 on_launch=launched, on_stop=stopping)
            except PreLaunch as fault:
                cut = state["inflight"] or dict(set=spec.name, seed=seed, session=sessions.live["name"], plan=None,
                                                **planned(spec, seed))
                if entry:  # launched, and its record is a setup fault: no run of the sample
                    state["runs"].remove(entry)
                    cut.update(plan=entry["plan"], run=entry["run"])
                state["faults"].append(kept := dict(cut, why=str(fault), **fault.failure))
                state["inflight"] = None
                _save(out, state)
                take_voids()
                if "void" not in kept:  # what a hold cut off says nothing about the next plan
                    faults_in_row += 1
                log(f"{fault}; a setup fault, the seed runs again")
                if faults_in_row >= FAULTS_IN_ROW:
                    if state.pop("faults_in_row", None):  # a person's to lift, and the count begins again
                        _save(out, state)
                    raise world.WorldError(f"{faults_in_row} plans in a row never launched a run, or never set it up; "
                                           f"the last: {fault}")
                sessions.last_plan = cut["plan"]
                clear_force(spec, seed, kept)
                if not world.running(layout):
                    if table.variants is not None:  # a new world holds no force
                        kept.setdefault("force", "world down")
                        _save(out, state)
                    by_itself("before {} launched")
                    continue
                attempt = False
                if stopped := presence.owner_offline(layout, log, label=f"{table.label} sets"):
                    report["paused"] = stopped
                    break
                continue
            faults_in_row = 0
            sessions.last_plan = result["plan"]
            gone = result.pop("world_gone")
            entry.update(result)
            entry.pop("pending")
            _save(out, state)
            if gone:
                log(f"{table.label} set {spec.name} seed {seed}: the world went down under the run")
                by_itself("under {}")
                continue
            attempt = False
            if setup_failure(entry["record"]):  # lost, and its record can't show whether an instance took the force
                clear_force(spec, seed, entry)
            if stopped := presence.owner_offline(layout, log, label=f"{table.label} sets"):
                report["paused"] = stopped
                break
        if sessions.up and not world.running(layout):  # a pause is no answer to that
            by_itself("after {}")
    except VoidsUnread as error:  # nothing more starts, and no gate gives a verdict
        report["void_error"] = str(error)
    except WorldEnded as error:
        report.update(error=str(error), paused=None)  # a plain resume would be refused
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError) as error:
        report["error"] = world.ra_error_text(error)
        if isinstance(error, world.StartExited):  # no run was in it
            sessions.note_end(where("while it started for {}")[0], reason="it never came up; no reason asked")
        if sessions.up and not world.running(layout):  # it died under one of the runner's commands
            try:
                by_itself("at {}")
            except WorldEnded as ended:
                report["error"] = f"{ended} ({report['error']})"
            except VoidsUnread as unread:
                report["void_error"] = str(unread)
    finally:
        try:
            try:
                # A guard's file nobody can read says nothing of a dead world, Ctrl+C never takes one along (it is in a
                # process group of its own), and an error may be named nowhere above.
                if sessions.up and not world.running(layout):
                    sessions.note_end(at_its_end())
            finally:
                sessions.end(at_its_end)
        except Exception as error:  # the report is always written
            report["shutdown_error"] = f"{type(error).__name__}: {world.ra_error_text(error)}"
        say_hung(state, report)
        try:
            _settle(layout, out, state, table)
            try:
                if why := _void_stop(state, _take_voids(out, state)):  # no pause: a plain resume would try once more
                    report.update(error="; ".join(filter(None, (report.get("error"), why))), paused=None)
                _stop_early(table, out, state)
            except VoidsUnread as error:
                report["void_error"] = str(error)
            _save(out, state)
        except Exception as error:
            report["settle_error"] = f"{type(error).__name__}: {error}"
        report["stopped"] = not world.running(layout)
        report["left"] = _left(table, state)
        if not report["left"]:
            report["paused"] = None  # nothing left to pause: the sets are done
        report["sessions"] = len(state["sessions"])
        _counts(table, out, state, report)
        if not report["left"] and "error" not in report and _no_reason_yet(state) is None:
            try:
                judge(layout, table, out, state, checked.load_ids, report)
                _save(out, state)
            except Exception as error:  # a malformed observation must never cost the receipt
                report["judge_error"] = f"{type(error).__name__}: {error}"
        # the gates are judged either way; the run is a pass only with its world confirmed down and its attempts settled
        report["ok"] = (report["ok"] and report["stopped"]
                        and not any(k in report for k in ("shutdown_error", "settle_error", "judge_error")))
        _write_report(out, report)
    return report
