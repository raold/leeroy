"""`realm sets`: a dungeon gate's sets (A, B and S5, or A and B) on a stopped dojo realm under the `dungeon-gate`
overlay, one runner for every dungeon's table (BRC, ToT, TJS and the Stonecore here; brc-dojo-gate.md sections 2c
and 3).

Each seed runs as its own one-run plan, `.dc test plan start <key> total=1 concurrent=1 level=L ilvl=I seed=S`:
dungeon-clear seeds a plan's launch `seedBase + launched`, so seed S alone is the registered plan's run S, comp
included, and between runs the runner checks the owner, the world and the hard cap. The runner reads the plan's
`TESTPLAN <plan> launched <run>` and `TESTPLAN END <plan>` lines in DungeonClear.log. A seed is the sample's from its
launch: a run ends when its record reaches dc_testruns.jsonl (it must be the seed's: compSeed, level and gear); one
past HARD_CAP_S from its plan is stopped (`.dc test plan stop <plan>`) and marked manual; a world that dies under a
launched run leaves it crashed (a failed run, not missing data), and the next boot goes on at the next seed. A plan
that ends with no launch (a refusal, a stall, no driver), a world that dies before the launch, or no launch within
LAUNCH_WAIT_S is a setup fault, never a run: the seed runs again, and FAULTS_IN_ROW of them in a row stop the sets.
No plan starts before the last one's END line. A table with forces (TJS: the Lorewalker's story, R7) sends
`.dojo <key> force <variant>` before each plan, and its exact answer is required; after a setup fault in a world still
up, `.dojo <key> force clear` must answer `cleared` (a new world holds no force). Any other answer stops the sets, and
the report keeps its code, never the console's text. state.json keeps each seed's variant and each fault's clear.

Before each boot the live realm must read 0 players (presence.owner_offline), and again after each run: the owner
coming online stops the world and pauses the sets, and `--resume DIR` goes on with what is left. Then, the world still
stopped, the driver account (provision.DRIVER_ACCOUNT) is ensured: a stim's fixture restore puts back an auth schema
without it, and the native driver's own account creation is an async write whose lookup can fail. Each boot is a session
with its own directory: its boot log (Server.log and Errors.log as they stood before its first plan, G1 on every boot;
logs not written since the session began are none, and a session whose world wrote none is not a boot) and its
native logs, kept before the next boot overwrites them, even when the stop fails, and at resume when the runner died
before it kept them. Before the first boot: the table's `--sql-out` files
(`<data>/sql/<slug>.sql`, and its layers' read through G1's tables) give G1's ids, and every entry, guid and spell of
them must be in the dojo world, as must the table's `world_rows` (a layer's rows no G1 number names); after each
boot, the add-class pool must hold POOL_NEED characters of every class on the driver's side (Alliance).

The judge runs once every set is done, from the run's directory alone (`rejudge`): each session's Server.log cut into
spans by the table's tags and paired with its runs' records, the boots, G1's ids, the stimuli of the newest stim report
of the same build that did not abort (none, with the reason, when there is none) and S5's xp lines, from a clear only,
at the cap the run began under (a table without S5 reads its xp in set A's own lines). A table with `s5_runs` (the
Stonecore's) hands S5's runs to its judge whole, G10 reading their clear, with C8's installed item ids: read from the
dojo world (SELECT only) at the first judgment, only from the realm the run was made on, and kept with their provenance
and the ids asked before the judge runs, so judging again reuses that read and says so. A stored read is reused only
whole, consistent with itself and with the table's loot ids now; anything else refuses the judgment by name, and
`--judge --reread-items` reads the run's realm afresh, keeping the read it replaces. Such a run also resumes only on
its own realm. A table's
`refuse` (the Stonecore's, until the 80511 re-stage defines its G1 counts) stops both a run and a
judgment before anything changes. state.json keeps the run's records (written whole or not at all); report.json keeps
ids and counts only. Each run takes its DungeonClear.log span, from its plan's launch line to its END line (R11's hook
pairs), or none, with the code of the line missing.

`--seeds SET=N` (PM 2026-12-22, for a diagnostic such as BRC's round 0) runs only the named sets, each its first N
seeds. Such a run is partial in its state and its report for good: a resume keeps its seeds, a full run never resumes as
one, and every gate reads PARTIAL, never a verdict, so a release gate refuses its report."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from . import brc, gates, ids, mysql, offline, presence, provision, raids, runs, stonecore, tjs, tott, world
from .found_run import SWITCH_ON
from .layout import LayoutError, read_conf
from .ra import RaError
from .stim import LEEROY, missing_rows, sql_path, stimuli_of

HARD_CAP_S = 3600  # brc-dojo-gate 2c: a run past it is stopped and marked manual
POLL_S = 30
START_TRIES = 20  # a plan refused (a plan still draining, the driver not ready) is asked again START_RETRY_S apart
START_RETRY_S = 15
STOP_WAIT_S = 300  # after `.dc test plan stop`, the run's teardown writes its record; and a plan's END after it
STIM_ABORTS = ("error", "verdict_error", "logs_error", "shutdown_error")  # stim.passed's: a report that did not finish
LAUNCH_WAIT_S = 600  # a plan not launched by then is stopped (dungeon-clear's own driver wait is 120 s)
FAULTS_IN_ROW = 2  # plans in a row that never launched a run stop the sets: a systematic fault burns no seeds
LEDGERS = ("DC_TESTRUNS_FILE", "DC_TESTPLANS_FILE")  # dungeon-clear's overrides of where records and plans go
CLASSES = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11)
ALLIANCE = (1, 3, 4, 7, 11)  # playerbots' PrepareAddclassCache
POOL_NEED = 2
POOL_TRIES = 10  # a fresh realm's first boot may still be writing the pool: counted again POOL_RETRY_S apart
POOL_RETRY_S = 30
PARTIAL = "partial run: no gate verdict"  # every gate of a --seeds run
STARTED = re.compile(r"Test plan started: (\S+) ")


@dataclass(frozen=True)
class SetSpec:
    name: str
    level: int
    ilvl: int
    seed: int
    total: int

    def seeds(self) -> tuple[int, ...]:
        return tuple(range(self.seed, self.seed + self.total))

    def command(self, key: str, seed: int) -> str:
        return f".dc test plan start {key} total=1 concurrent=1 level={self.level} ilvl={self.ilvl} seed={seed}"


@dataclass(frozen=True)
class Sets:
    key: str  # the dojo's key (`.dojo <key>`, its stim reports) and the report's names; dungeon-clear's unless `token`
    label: str
    overlay: str  # the rules overlay the layout must name
    specs: tuple  # SetSpec A (set_82), B (set_80) and S5, in order; A and B only for a table without xp_lines or
    # s5_runs
    tags: tuple  # the span's (open, close) boundary tags (runs.spans)
    slugs: tuple  # install_cata.py slugs whose --sql-out files the dojo world loaded
    stim_kind: str  # the stimuli report's kind
    xp_lines: Callable | None  # (S5's cleared runs, cap) -> (lines, why); None: no S5 (G10 reads set A's own lines)
    # or S5's runs to the judge (s5_runs)
    judge: Callable  # (set A, set B, stimuli, boots, ids) -> [Gate]; s5_runs: (A, B, S5, stimuli, boots, ids, items)
    cleared: Callable  # (run) -> True for a clear, False or None otherwise: G10 reads S5's xp from a clear only
    variants: Callable | None = None  # (spec, seed) -> the variant `.dojo <key> force` names before the seed's plan
    layers: tuple = ()  # slugs of positional-DBC --sql-out files the dojo world loaded, read through G1's tables only
    world_rows: tuple = ()  # (table, ((column, value), ...)): rows of the dojo world no G1 number names, one each
    token: str | None = None  # dungeon-clear's row when it is not the key (`.dc test plan start <token>`)
    s5_runs: bool = False  # S5's runs go to the judge as a set of their own (G10 reads their clear); no xp_lines
    item_ids: tuple = ()  # with s5_runs: the loot ids whose installed item_template rows C8 reads
    refuse: Callable | None = None  # () -> why the table can neither run nor be judged yet; None when it can

    def __post_init__(self):
        names = tuple(spec.name for spec in self.specs)
        if self.s5_runs and self.xp_lines is not None:
            raise ValueError(f"{self.key}: S5's runs go to the judge or through xp_lines, never both")
        if names != (("A", "B", "S5") if self.xp_lines is not None or self.s5_runs else ("A", "B")):
            raise ValueError(f"{self.key}: sets {', '.join(names) or 'none'}; a table holds A, B and S5 with xp_lines "
                             "or s5_runs, or A and B without")
        if self.s5_runs and not self.item_ids:
            raise ValueError(f"{self.key}: a table with s5_runs names the item ids C8 reads")


BRC = Sets(key="brc", label="BRC", overlay="dungeon-gate",
           specs=(SetSpec("A", 82, 245, 1, 10), SetSpec("B", 80, 232, 11, 5), SetSpec("S5", 81, 245, 16, 1)),
           tags=("dojo_brc_pool", "dojo_brc_mech"), slugs=("blackrock-caverns", "blackrock-caverns-creatures"),
           stim_kind="dojo-brc-stim", xp_lines=brc.xp_lines, judge=brc.judge, cleared=brc.cleared)


def _tott_judge(set_82, set_80, stimuli, boots, load_ids) -> list:
    """tott.judge at the counts the staged rows' dry run gave (G1)."""
    return tott.judge(set_82, set_80, stimuli, boots, load_ids, tott.LOAD_COUNTS)


TOTT = Sets(key="tott", label="ToT", overlay="dungeon-gate",
            specs=(SetSpec("A", 82, 245, 1, 10), SetSpec("B", 80, 232, 11, 5), SetSpec("S5", 81, 245, 16, 1)),
            tags=("dojo_tott_open", "dojo_tott_mech"),
            slugs=("throne-of-the-tides", "throne-of-the-tides-creatures"),
            stim_kind="dojo-tott-stim", xp_lines=tott.xp_lines, judge=_tott_judge, cleared=tott.cleared)


def _tjs_judge(set_86, set_85, stimuli, boots, load_ids) -> list:
    """tjs.judge at the counts of its four files' staged rows (G1). Ids without the instance script, which only
    jade-serpent-960's UPDATE gives, were read from other rows: G1 is no data, never a pass (#723 r1 I1)."""
    judged = tjs.judge(set_86, set_85, stimuli, boots, load_ids, tjs.LOAD_COUNTS)
    if tjs.INSTANCE_SCRIPT in load_ids.scripts:
        return judged
    return [gates.Gate("G1", "no data", f"{tjs.LABEL} ids lack {tjs.INSTANCE_SCRIPT}") if g.name == "G1" else g
            for g in judged]


def _tjs_variant(spec: SetSpec, seed: int) -> str:
    """R7: set A forces the suns in its first SUNS_RUNS seeds and the trial in the rest; set B alternates from the
    suns."""
    at = seed - spec.seed
    if spec.name == "A":
        return "suns" if at < tjs.SUNS_RUNS else "trial"
    return ("suns", "trial")[at % 2]


TJS = Sets(key="tjs", label="TJS", overlay="dungeon-gate",
           specs=(SetSpec("A", 86, 308, 1, 10), SetSpec("B", 85, 264, 11, 5)),
           tags=("dojo_tjs_open", "dojo_tjs_mech"),
           slugs=("temple-of-the-jade-serpent", "temple-of-the-jade-serpent-creatures"),
           stim_kind="dojo-tjs-stim", xp_lines=None, judge=_tjs_judge, cleared=tjs.cleared,
           variants=_tjs_variant, layers=("jade-serpent-960", "jade-serpent-spells"),
           world_rows=(("map_dbc", (("ID", tjs.MAP),)),
                       ("instance_template", (("map", tjs.MAP), ("script", tjs.INSTANCE_SCRIPT)))))


LOAD_KINDS = frozenset({"entries", "guids", "spells"})  # what G1 compares with the staged rows (gates.load)


def _stonecore_refusal() -> str | None:
    """G1 judges the installed rows at the counts the staged rows' dry run printed, which the 80511 re-stage gives:
    until stonecore.LOAD_COUNTS exists the table neither runs nor judges (PM, #733 follow-up), nor while it lacks a
    count G1 needs, as a whole number above 0, or holds one G1 never reads (#735 r1 M5): G1 would be no data, and a
    whole set run spent for it."""
    counts = getattr(stonecore, "LOAD_COUNTS", None)
    if counts is None:
        return ("stonecore.LOAD_COUNTS is not defined until the 80511 re-stage; the Stonecore sets cannot judge G1 "
                "without it")
    if not (isinstance(counts, dict) and set(counts) == LOAD_KINDS
            and all(type(n) is int and n > 0 for n in counts.values())):
        return (f"stonecore.LOAD_COUNTS must give G1's entries, guids and spells, each a whole number above 0; it "
                f"gives {counts!r}")
    return None


def _stonecore_judge(set_84, set_82, s5, stimuli, boots, load_ids, items) -> list:
    """stonecore.judge at the staged rows' counts (G1), with S5's runs whole (G10 reads their clear) and C8's installed
    item ids; it fails closed without the counts."""
    if why := _stonecore_refusal():
        raise LayoutError(why)
    return stonecore.judge(set_84, set_82, s5, stimuli, boots, load_ids, stonecore.LOAD_COUNTS, items)


STONECORE = Sets(key="sc", label="Stonecore", overlay="dungeon-gate",
                 specs=(SetSpec("A", 84, 245, 1, 10), SetSpec("B", 82, 232, 11, 5), SetSpec("S5", 83, 245, 16, 1)),
                 tags=(stonecore.OPEN_TAG, stonecore.MECH_TAG), slugs=("stonecore", "stonecore-creatures"),
                 stim_kind="dojo-sc-stim", xp_lines=None, judge=_stonecore_judge, cleared=stonecore.cleared,
                 token="stonecore", s5_runs=True,
                 item_ids=tuple(sorted(i for loot in stonecore.LOOT.values() for i in loot)),
                 refuse=_stonecore_refusal)
TABLES = {"brc": BRC, "tott": TOTT, "tjs": TJS, "sc": STONECORE}


def refusal(layout, table: Sets) -> str | None:
    if table.refuse is not None and (why := table.refuse()):
        return why
    if redirected := [name for name in LEDGERS if os.environ.get(name)]:
        return f"{', '.join(redirected)} would send dungeon-clear's records elsewhere; unset it for the sets"
    overlay = getattr(layout, "rules_overlay", None)
    if overlay != table.overlay:
        return f"the {table.label} sets run under the {table.overlay} overlay; the layout names {overlay or 'none'}"
    path = layout.configs / LEEROY
    settings = read_conf(path) if path.is_file() else {}
    if settings.get("Leeroy.Enable", "1").lower() in SWITCH_ON:
        return f"{LEEROY} leaves mod-leeroy on; the {table.label} sets run with Leeroy.Enable = 0"
    missing = [s for s in table.slugs + table.layers if not sql_path(layout, s).is_file()]
    if missing:
        return f"no --sql-out file for {', '.join(missing)} under {Path(layout.data) / 'sql'}"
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


def installed_items(layout, asked) -> frozenset[int]:
    """The asked item ids the dojo world's item_template holds (SELECT only, its own schema): C8's "each id
    installed". An id that is not a whole number above 0 is refused before any query."""
    if any(type(i) is not int or i <= 0 for i in asked):
        raise ValueError("item ids are whole numbers above 0")
    client = mysql.Client(layout, layout.server.root_cnf)
    rows = client.query("SELECT `entry` FROM `item_template` WHERE `entry` IN ("
                        + ", ".join(str(i) for i in sorted(set(asked))) + ")", layout.schemas["world"])
    return frozenset(int(r[0]) for r in rows if r and r[0].isdigit())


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


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []


class PreLaunch(world.WorldError):
    """A plan that ended, or a world that went down, before dungeon-clear launched its run: a setup fault, never a
    run; the seed runs again."""


def _plan_lines(plan: str) -> tuple[re.Pattern, re.Pattern]:
    """The plan's launch line and its END line in DungeonClear.log: a plan id that is another's prefix never matches."""
    return (re.compile(rf"TESTPLAN {re.escape(plan)} launched (\S+)"),
            re.compile(rf"TESTPLAN END {re.escape(plan)} "))


def plan_events(paths, plan: str) -> tuple[str | None, bool]:
    """The run dungeon-clear launched for the plan, and whether the plan has ended, from DungeonClear.log lines."""
    launch, end = _plan_lines(plan)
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


def dc_span(lines: list[str], plan: str) -> tuple[tuple[str, ...] | None, str | None]:
    """The run's DungeonClear.log span, for R11's hook pairs (#735 Codex P2): its plan's first launch line through the
    first END line after it, the lines plan_events matches. None, with the code of the missing line, when either is
    not there: a crashed run's world wrote no END line."""
    launch, end = _plan_lines(plan)
    start = next((i for i, line in enumerate(lines) if launch.search(line)), None)
    if start is None:
        return None, "no launch line"
    stop = next((i for i in range(start + 1, len(lines)) if end.search(lines[i])), None)
    if stop is None:
        return None, "no END line"
    return tuple(lines[start:stop + 1]), None


def _dc_log(layout) -> tuple[Path, ...]:
    return (Path(layout.logs) / "DungeonClear.log",)


def mismatch(record: dict, spec: SetSpec, seed: int) -> str | None:
    """Why a record is not the run the runner asked for, or None."""
    want = dict(compSeed=seed, level=spec.level, gearIlvl=spec.ilvl)
    bad = [f"{k} {record.get(k)}" for k, v in want.items() if record.get(k) != v]
    return (", ".join(bad) + f", asked seed {seed} level {spec.level} ilvl {spec.ilvl}") if bad else None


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
            on_launch=lambda plan, run: None, on_stop=lambda plan: None) -> dict:
    """One seed's plan: its id, its record (None if none came), manual, crashed (launched, no record) and whether the
    world went down. ra() opens an RA session for each command alone, never across the polls: the core serves RA one
    session at a time, and a session held through them queues every other connection behind it. on_start(plan) runs
    once dungeon-clear accepts the plan, on_launch(plan, run) once its run
    launched (the seed is the sample's from then on) and on_stop(plan) before a stop, so the caller keeps each step
    before anything can cut it off. Raises PreLaunch when the plan ends, or the world goes down, before a launch, or
    no launch comes within LAUNCH_WAIT_S. A table with forces names the seed's variant first, in its own session."""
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
    run = None

    def launched_by(record, launch):
        nonlocal run
        if run is None and (launch or record is not None):
            run = launch or record.get("runId") or "?"
            on_launch(plan, run)

    def the_run(record, manual, gone):
        if record is not None and (why := mismatch(record, spec, seed)):
            raise world.WorldError(f"{label}: plan {plan}'s record is not the seed's run: {why}")
        return dict(plan=plan, record=record, manual=manual, crashed=record is None, world_gone=gone)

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
        if time.monotonic() - accepted >= (HARD_CAP_S if run else LAUNCH_WAIT_S):
            break
    log(f"{label}: " + (f"past {HARD_CAP_S} s" if run else f"no launch in {LAUNCH_WAIT_S} s")
        + f", stopping plan {plan}")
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
    return the_run(record, True, not world.running(layout))


def _settle(layout, out: Path, state: dict, table: Sets) -> None:
    """A seed cut off before its result (RA dropped, the runner died) is the sample's once its run launched: its record
    if dungeon-clear wrote one, a crashed run otherwise, and it never runs again. One cut off before its launch is a
    setup fault and runs again. A record that is not the seed's run is a fault, never a run."""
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
            if entry["record"] is not None and (why := mismatch(entry["record"], specs[entry["set"]], entry["seed"])):
                state["runs"].remove(entry)
                state["faults"].append(dict(set=entry["set"], seed=entry["seed"], session=entry["session"],
                                            plan=entry["plan"], why=f"record: {why}"))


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


def _save(out: Path, state: dict) -> None:
    """state.json whole or not at all: a kill mid-write leaves the last one."""
    temp = out / "state.json.tmp"
    temp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(temp, out / "state.json")


def stim_report(layout, table: Sets, source) -> tuple[dict, str]:
    """The stimuli of the newest stim report of the table's kind and this build that did not abort; none, with the
    reason, otherwise."""
    found = sorted((Path(layout.data) / "runs").glob(f"*-{table.key}-stim-*/report.json"),
                   key=lambda p: p.parent.name, reverse=True)
    for path in found:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (isinstance(report, dict) and report.get("kind") == table.stim_kind and report.get("source") == source
                and not any(k in report for k in STIM_ABORTS)):
            return stimuli_of(report.get("stimuli") or []), path.parent.name
    return {}, f"no {table.stim_kind} report of this build that did not abort"


def assemble(out: Path, state: dict, table: Sets) -> tuple[dict, tuple]:
    """Each set's runs in seed order, each with its DungeonClear.log span (dc_span), and every session's boot, from the
    run's directory."""
    by_seed = {}
    for session in state["sessions"]:
        name = session["name"]
        mine = [r for r in state["runs"] if r["session"] == name]
        recorded = [r for r in mine if r["record"] is not None]
        paired = runs.pair(runs.spans(_lines(out / name / "Server.log"), table.tags), [r["record"] for r in recorded])
        dc_log = out / name / "DungeonClear.log"
        dc = _lines(dc_log) if dc_log.is_file() else None

        def span(r, dc=dc):
            return (None, "no DungeonClear.log") if dc is None else dc_span(dc, r["plan"])
        for r, run in zip(recorded, paired):
            run.manual = r["manual"]
            run.dc_lines, run.no_dc_lines = span(r)
            by_seed[(r["set"], r["seed"])] = run
        for r in mine:
            if r["record"] is None:
                dc_lines, no_dc_lines = span(r)
                by_seed[(r["set"], r["seed"])] = gates.Run(record=None, lines=[], manual=r["manual"], crashed=True,
                                                           dc_lines=dc_lines, no_dc_lines=no_dc_lines)
    sets_runs = {spec.name: [by_seed[(spec.name, s)] for s in spec.seeds() if (spec.name, s) in by_seed]
                 for spec in table.specs}
    boots = tuple(gates.Boot(lines=tuple(_lines(out / s["name"] / "boot-Server.log")),
                             errors=tuple(_lines(out / s["name"] / "boot-Errors.log")))
                  for s in state["sessions"] if s.get("booted", True))
    return sets_runs, boots


ITEM_FIELDS = (("realm", str), ("db", str), ("read_at", str), ("asked", int), ("read", int), ("ids", list),
               ("asked_ids", list))


def _item_read_faults(stored) -> list[str]:
    """What keeps a stored item read from being reused whole (#735 r1 I1): each field missing or of another type, ids
    that are not whole numbers or repeat, and each way the record disagrees with itself. Empty when it is sound."""
    if not isinstance(stored, dict):
        return [f"a {type(stored).__name__}, not a record"]
    faults = [f"{key} missing" if key not in stored else f"{key} not {kind.__name__}"
              for key, kind in ITEM_FIELDS if key not in stored or type(stored[key]) is not kind]
    if faults:
        return faults
    for key in ("ids", "asked_ids"):
        if any(type(i) is not int for i in stored[key]):
            faults.append(f"{key} not all whole numbers")
        elif len(set(stored[key])) != len(stored[key]):
            faults.append(f"{key} repeats an id")
    if faults:
        return faults
    if len(stored["ids"]) != stored["read"]:
        faults.append(f"read {stored['read']} but {len(stored['ids'])} ids")
    if not set(stored["ids"]) <= set(stored["asked_ids"]):
        faults.append("an id never asked")
    if stored["asked"] != len(stored["asked_ids"]):
        faults.append(f"asked {stored['asked']} but {len(stored['asked_ids'])} asked ids")
    return faults


def _items(layout, table: Sets, state: dict, report: dict, reread: bool = False) -> frozenset[int]:
    """C8's installed item ids: read from the dojo world at the first judgment, only from the realm the run was made on
    (#735 r1 M1), and kept with their provenance and the ids asked (PM, #733 follow-up), so judging again reuses that
    read, and says so, rather than reading a realm that may have changed. A stored read is reused only whole and
    consistent with itself and with the table's loot ids now (#735 r1 I1); otherwise the judgment is refused by name,
    never read again in its place. Any read failure stops the judgment by name and keeps nothing (#735 r1 M3).
    `reread` (`--judge --reread-items`, #735 r2 N2) reads afresh, under the same realm rule, and only once that read
    succeeds keeps the one it replaces, as it was, under judged_with.items_previous."""
    judged_with = state["judged_with"]
    asked = sorted(set(table.item_ids))
    had = "items" in judged_with
    reused = had and not reread
    if reused:
        stored = judged_with["items"]
        if faults := _item_read_faults(stored):
            raise LayoutError(f"state.json's stored item read is malformed ({', '.join(faults)}); C8 cannot reuse it: "
                              "--judge --reread-items reads it afresh")
        if stored["asked_ids"] != asked:
            raise LayoutError(f"state.json's stored item read asked other loot ids than the table's now "
                              f"({stored['asked_ids']} then, {asked} now); C8 needs a fresh read, never the stored one: "
                              "--judge --reread-items takes one")
    else:
        if state.get("realm") != layout.instance:
            raise LayoutError(f"the run was made on realm {state.get('realm')}; the layout names {layout.instance}: "
                              "C8 reads the installed items only from the run's own realm")
        db = layout.schemas["world"]
        try:
            found = installed_items(layout, tuple(asked))
        except Exception as error:  # a hung server (TimeoutExpired), no mysql.exe or anything else: named, not raised
            why = str(error) if isinstance(error, mysql.MysqlError) else f"{type(error).__name__}: {error}"
            raise LayoutError(f"C8's installed item ids could not be read from {db}: {why}") from None
        if had:
            judged_with["items_previous"] = judged_with["items"]
        stored = judged_with["items"] = dict(realm=layout.instance, db=db,
                                             read_at=time.strftime("%Y-%m-%d %H:%M:%S"), asked=len(asked),
                                             read=len(found), ids=sorted(found), asked_ids=asked)
    report["items"] = dict({k: v for k, v in stored.items() if k not in ("ids", "asked_ids")}, reused=reused)
    if had and reread:
        report["items"]["reread"] = True
    return frozenset(stored["ids"])


def judge(layout, table: Sets, out: Path, state: dict, load_ids, report: dict, reread_items: bool = False) -> dict:
    sets_runs, boots = assemble(out, state, table)
    a, b = (sets_runs[spec.name] for spec in table.specs[:2])
    if "judged_with" not in state:  # the first judgment's stimuli are the run's; judging again reuses them
        stimuli, chosen = stim_report(layout, table, state["source"])
        state["judged_with"] = dict(stimuli_report=chosen, stimuli=stimuli)
    stimuli = dict(state["judged_with"]["stimuli"])
    report["stimuli_report"] = state["judged_with"]["stimuli_report"]
    if table.s5_runs:
        s5 = sets_runs[table.specs[2].name]
        report["xp"] = "S5's runs go to the judge: G10 reads their clear"
        fresh = reread_items or "items" not in state["judged_with"]
        items = _items(layout, table, state, report, reread_items)
        if fresh:  # the read and the stimuli choice kept before the judge runs, which may raise (#735 r1 M4)
            _save(out, state)
        judged = table.judge(a, b, s5, stimuli, boots, load_ids, items)
    else:
        if table.xp_lines is not None:
            s5 = sets_runs[table.specs[2].name]
            clears = [r for r in s5 if table.cleared(r) is True]
            if clears:
                stimuli["xp"], report["xp"] = table.xp_lines(clears, state["cap"])
            else:
                stimuli["xp"], report["xp"] = [], ("S5's run was not a clear" if s5 else "no S5 run")
        else:
            report["xp"] = f"no S5: G10 reads set A's own dojo_{table.key}_xp lines"
        judged = table.judge(a, b, stimuli, boots, load_ids)
    if state.get("partial") is not None:  # the gates name themselves; none of them judges a partial run
        judged = [gates.Gate(g.name, "partial", PARTIAL) for g in judged]
    report["gates"] = [asdict(g) for g in judged]
    every = [r for rs in sets_runs.values() for r in rs]
    report["no_lines"] = runs.reason_counts(every)
    report["crashed"] = sum(1 for r in every if r.crashed)
    report["manual"] = sum(1 for r in every if r.manual)
    report["boots"] = len(boots)
    _counts(state, report)
    report["ok"] = bool(judged) and all(g.verdict in ("pass", "report") for g in judged)
    return report


def _seeds_of(spec: SetSpec, partial: dict | None) -> tuple[int, ...]:
    """A set's seeds in this run: all of them, or a partial run's first N (none of a set it does not name)."""
    return spec.seeds() if partial is None else spec.seeds()[:partial.get(spec.name, 0)]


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


def _counts(state: dict, report: dict) -> None:
    report["faults"] = len(state.get("faults", []))
    report["not_booted"] = sum(1 for s in state["sessions"] if s.get("booted") is False)


def _left(table: Sets, state: dict) -> dict[str, int]:
    done = {(r["set"], r["seed"]) for r in state["runs"]}
    left = {spec.name: sum(1 for s in _seeds_of(spec, state.get("partial")) if (spec.name, s) not in done)
            for spec in table.specs}
    return {k: v for k, v in left.items() if v}


def rejudge(layout, table: Sets, out: Path, log=print, reread_items: bool = False) -> dict:
    """Judge a finished run again from its directory alone; the report is written beside it. `reread_items`
    (`--reread-items`) reads C8's installed items afresh instead of reusing the stored read."""
    if table.refuse is not None and (why := table.refuse()):
        raise LayoutError(why)
    if reread_items and not table.s5_runs:
        raise LayoutError(f"--reread-items re-reads C8's installed items; the {table.label} sets read none")
    out = Path(out)
    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    paths, layers = _paths(layout, table)
    if ids.fingerprints(paths + layers) != state["sql"]:
        raise LayoutError("the --sql-out files changed since the run; G1 would judge other rows")
    report = dict(kind=f"dojo-{table.key}-sets", format=1, ok=False, out=str(out), source=state["source"],
                  sql=state["sql"], left=_left(table, state), paused=None)
    if state.get("partial") is not None:
        report["partial"] = state["partial"]
    if report["left"]:
        raise LayoutError("the run is not finished (" + ", ".join(f"{k} {v}" for k, v in report["left"].items())
                          + " left); --resume it")
    judge(layout, table, out, state, ids.load_ids(paths, layers=layers), report, reread_items)
    _save(out, state)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def run(layout, table: Sets, only=None, resume=None, seeds=None, log=print) -> dict:
    partial = _partial(table, seeds, only)
    if only and (unknown := [name for name in only if name not in {spec.name for spec in table.specs}]):
        raise LayoutError(f"the {table.label} sets hold no set {', '.join(unknown)}")
    if why := refusal(layout, table):
        raise LayoutError(why)
    if world.running(layout):
        raise world.WorldError(f"the {table.label} sets require a stopped dedicated dojo realm")
    paths, layers = _paths(layout, table)
    try:
        load_ids = ids.load_ids(paths, layers=layers)
    except ids.SqlOutError as error:
        raise LayoutError(str(error)) from None
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    source = raids.provenance(layout)
    if gaps := missing_rows(layout, ids.by_source(paths, layers=layers)):
        raise LayoutError(f"the dojo world lacks rows of the {table.label} --sql-out files: "
                          + ", ".join(f"{k} {v}" for k, v in sorted(gaps.items())) + "; sql-load them first")
    if table.world_rows and (absent := missing_world_rows(layout, table.world_rows)):
        raise LayoutError(f"the dojo world lacks rows of the {table.label} layers: " + ", ".join(absent)
                          + "; sql-load them first")
    sql = ids.fingerprints(paths + layers)
    cap = _cap(layout)
    if resume:
        out = Path(resume)
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        if state.get("kind") != f"dojo-{table.key}-sets" or state.get("source") != source:
            raise LayoutError("the run to resume was another dungeon's or another build's; start a new one")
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
        if table.s5_runs and state.get("realm") != layout.instance:  # C8 reads the run's realm (#735 r2 N1)
            raise LayoutError(f"the run was made on realm {state.get('realm')}; the layout names {layout.instance}; "
                              "resume it on its own realm")
        state.setdefault("faults", [])
        state.setdefault("inflight", None)
        _recover_logs(layout, out, state)
        _settle(layout, out, state, table)
        _save(out, state)
    else:
        out = Path(layout.data) / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-{table.key}-sets-"
                                             + uuid.uuid4().hex[:8])
        out.mkdir(parents=True, exist_ok=False)
        state = dict(kind=f"dojo-{table.key}-sets", format=1, source=source, sql=sql, cap=cap, sessions=[], runs=[],
                     faults=[], inflight=None)
        if table.s5_runs:  # the realm C8 may read its installed items from (#735 r1 M1)
            state["realm"] = layout.instance
        if partial is not None:
            state["partial"] = partial
        _save(out, state)
    report = dict(kind=f"dojo-{table.key}-sets", format=1, ok=False, out=str(out), source=source, sql=sql,
                  preflight=preflight, overlay=table.overlay, paused=None)
    if state.get("partial") is not None:
        report["partial"] = state["partial"]
    done = {(r["set"], r["seed"]) for r in state["runs"]}
    todo = [(spec, seed) for spec in table.specs if not only or spec.name in only
            for seed in _seeds_of(spec, state.get("partial")) if (spec.name, seed) not in done]
    session = None
    last_plan = None

    def planned(spec, seed) -> dict:
        return {} if table.variants is None else dict(variant=table.variants(spec, seed))

    def end_session():
        nonlocal session, last_plan
        if session is None:
            return
        try:
            world.stop(layout, log=log)  # a world that went down: retires its pid record and temp files
        finally:  # a stop that fails still keeps the session's logs
            session["native_logs"] = offline.retain_runtime_logs(layout, out / session["name"], session["started_at"])
            _save(out, state)
            session, last_plan = None, None

    def boot():
        nonlocal session
        if stopped := presence.owner_offline(layout, log, label=f"{table.label} sets"):
            return stopped
        provision.ensure_accounts(layout, provision.DRIVER_ACCOUNT, log=log)
        session = dict(name=f"s{len(state['sessions']) + 1}", started_at=time.time())
        (out / session["name"]).mkdir(exist_ok=True)
        state["sessions"].append(session)
        _save(out, state)
        try:
            world.start(layout, log=log)
        finally:  # a world that failed to start still leaves its boot log for G1, if it wrote one since it began
            _keep_boot(layout, out / session["name"], session)
            _save(out, state)
        for attempt in range(POOL_TRIES):
            short = {c: n for c, n in pool_counts(layout).items() if n < POOL_NEED}
            if not short:
                _keep_boot(layout, out / session["name"], session)  # as it stands before the session's first plan
                _save(out, state)
                return None
            if attempt + 1 < POOL_TRIES:
                time.sleep(POOL_RETRY_S)
        raise world.WorldError(f"the add-class pool holds fewer than {POOL_NEED} on the driver's side: "
                               + ", ".join(f"class {c}: {n}" for c, n in sorted(short.items())))

    faults_in_row = 0
    try:
        i = 0
        while i < len(todo):
            spec, seed = todo[i]
            if session is not None and not world.running(layout):
                log(f"{table.label} sets: the world went down between runs")
                end_session()
            if session is None and (stopped := boot()):
                report["paused"] = stopped
                break
            if last_plan is not None:
                _drain(layout, last_plan)
            entry: dict = {}

            def started(plan, spec=spec, seed=seed):
                state["inflight"] = dict(set=spec.name, seed=seed, session=session["name"], plan=plan,
                                         **planned(spec, seed))
                _save(out, state)

            def launched(plan, run, entry=entry):
                entry.update(state["inflight"], run=run, record=None, manual=False, crashed=False, pending=True)
                state["inflight"] = None
                state["runs"].append(entry)
                _save(out, state)

            def stopping(plan, entry=entry):
                if entry:
                    entry["manual"] = True
                    _save(out, state)

            try:
                result = run_one(lambda: world.ra(layout), layout, table, spec, seed, log, on_start=started,
                                 on_launch=launched, on_stop=stopping)
            except PreLaunch as fault:
                cut = state["inflight"] or dict(set=spec.name, seed=seed, session=session["name"], plan=None,
                                                **planned(spec, seed))
                state["faults"].append(dict(cut, why=str(fault)))
                state["inflight"] = None
                _save(out, state)
                faults_in_row += 1
                log(f"{fault}; a setup fault, the seed runs again")
                if faults_in_row >= FAULTS_IN_ROW:
                    raise world.WorldError(f"{faults_in_row} plans in a row never launched a run; the last: {fault}")
                last_plan = cut["plan"]
                if table.variants is not None and world.running(layout):  # the force no instance took is pending
                    label = f"{table.label} set {spec.name} seed {seed}"
                    try:
                        with world.ra(layout) as client:
                            force(client, table, "clear", label)
                    except (RaError, world.WorldError, OSError):  # a dead world refuses RA's connect (OSError)
                        if world.running(layout):
                            raise
                        log(f"{label}: the world went down before the clear")
                    else:
                        state["faults"][-1]["force"] = "cleared"
                        _save(out, state)
                        log(f"{label}: cleared the pending force")
                if not world.running(layout):
                    if table.variants is not None:  # a new world holds no force
                        state["faults"][-1].setdefault("force", "world down")
                        _save(out, state)
                    end_session()
                    continue
                if stopped := presence.owner_offline(layout, log, label=f"{table.label} sets"):
                    report["paused"] = stopped
                    break
                continue
            faults_in_row = 0
            last_plan = result["plan"]
            gone = result.pop("world_gone")
            entry.update(result)
            entry.pop("pending")
            _save(out, state)
            i += 1
            if gone:
                log(f"{table.label} set {spec.name} seed {seed}: the world went down under the run")
                end_session()
                continue
            if stopped := presence.owner_offline(layout, log, label=f"{table.label} sets"):
                report["paused"] = stopped
                break
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError) as error:
        report["error"] = world.ra_error_text(error)
    finally:
        try:
            end_session()
        except Exception as error:  # the report is always written
            report["shutdown_error"] = f"{type(error).__name__}: {world.ra_error_text(error)}"
        try:
            _settle(layout, out, state, table)
            _save(out, state)
        except Exception as error:
            report["settle_error"] = f"{type(error).__name__}: {error}"
        report["stopped"] = not world.running(layout)
        report["left"] = _left(table, state)
        if not report["left"]:
            report["paused"] = None  # nothing left to pause: the sets are done
        report["sessions"] = len(state["sessions"])
        _counts(state, report)
        if not report["left"] and "error" not in report:
            try:
                judge(layout, table, out, state, load_ids, report)
                _save(out, state)
            except Exception as error:  # a malformed observation must never cost the receipt
                report["judge_error"] = f"{type(error).__name__}: {error}"
        # the gates are judged either way; the run is a pass only with its world confirmed down and its attempts settled
        report["ok"] = (report["ok"] and report["stopped"]
                        and not any(k in report for k in ("shutdown_error", "settle_error", "judge_error")))
        (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
