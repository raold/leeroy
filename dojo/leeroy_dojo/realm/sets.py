"""`realm sets`: a dungeon gate's sets (A, B and S5) on a stopped dojo realm under the `dungeon-gate` overlay, one
runner for every dungeon's table (BRC and ToT here; brc-dojo-gate.md sections 2c and 3).

Each seed runs as its own one-run plan, `.dc test plan start <key> total=1 concurrent=1 level=L ilvl=I seed=S`:
dungeon-clear seeds a plan's launch `seedBase + launched`, so seed S alone is the registered plan's run S, comp
included, and between runs the runner checks the owner, the world and the hard cap. A run ends when its record reaches
dc_testruns.jsonl; one past HARD_CAP_S is stopped (`.dc test plan stop <plan>`) and marked manual; a world that dies
under a run leaves it crashed (a failed run, not missing data), and the next boot goes on at the next seed.

Before each boot the live realm must read 0 players (presence.owner_offline), and again after each run: the owner
coming online stops the world and pauses the sets, and `--resume DIR` goes on with what is left. Each boot is a session
with its own directory: its boot log (Server.log and Errors.log as they stood before its first plan, G1 on every boot)
and its native logs, kept before the next boot overwrites them. Before the first boot: the table's `--sql-out` files
(`<data>/sql/<slug>.sql`) give G1's ids, and every entry, guid and spell of them must be in the dojo world; after each
boot, the add-class pool must hold POOL_NEED characters of every class on the driver's side (Alliance).

The judge runs once every set is done, from the run's directory alone (`rejudge`): each session's Server.log cut into
spans by the table's tags and paired with its runs' records, the boots, G1's ids, the stimuli of the newest stim report
of the same build (none, with the reason, when there is none) and S5's xp lines at the provisioned cap. state.json keeps
the run's records; report.json keeps ids and counts only."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from . import brc, gates, ids, mysql, offline, presence, raids, runs, tott, world
from .found_run import SWITCH_ON
from .layout import LayoutError, read_conf
from .ra import RaError
from .stim import LEEROY, stimuli_of

HARD_CAP_S = 3600  # brc-dojo-gate 2c: a run past it is stopped and marked manual
POLL_S = 30
START_TRIES = 20  # a plan refused (a plan still draining, the driver not ready) is asked again START_RETRY_S apart
START_RETRY_S = 15
STOP_WAIT_S = 300  # after `.dc test plan stop`, the run's teardown writes its record
CLASSES = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11)
ALLIANCE = (1, 3, 4, 7, 11)  # playerbots' PrepareAddclassCache
POOL_NEED = 2
POOL_TRIES = 10  # a fresh realm's first boot may still be writing the pool: counted again POOL_RETRY_S apart
POOL_RETRY_S = 30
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
    key: str  # dungeon-clear's token and the report's names
    label: str
    overlay: str  # the rules overlay the layout must name
    specs: tuple  # SetSpec A (set_82), B (set_80) and S5 (xp), in order
    tags: tuple  # the span's (open, close) boundary tags (runs.spans)
    slugs: tuple  # install_cata.py slugs whose --sql-out files the dojo world loaded
    stim_kind: str  # the stimuli report's kind
    xp_lines: Callable  # (S5's runs, cap) -> (lines, why)
    judge: Callable  # (set A, set B, stimuli, boots, ids) -> [Gate]


BRC = Sets(key="brc", label="BRC", overlay="dungeon-gate",
           specs=(SetSpec("A", 82, 245, 1, 10), SetSpec("B", 80, 232, 11, 5), SetSpec("S5", 81, 245, 16, 1)),
           tags=("dojo_brc_pool", "dojo_brc_mech"), slugs=("blackrock-caverns", "blackrock-caverns-creatures"),
           stim_kind="dojo-brc-stim", xp_lines=brc.xp_lines, judge=brc.judge)


def _tott_judge(set_82, set_80, stimuli, boots, load_ids) -> list:
    """tott.judge at the counts the staged rows' dry run gave (G1)."""
    return tott.judge(set_82, set_80, stimuli, boots, load_ids, tott.LOAD_COUNTS)


TOTT = Sets(key="tott", label="ToT", overlay="dungeon-gate",
            specs=(SetSpec("A", 82, 245, 1, 10), SetSpec("B", 80, 232, 11, 5), SetSpec("S5", 81, 245, 16, 1)),
            tags=("dojo_tott_open", "dojo_tott_mech"),
            slugs=("throne-of-the-tides", "throne-of-the-tides-creatures"),
            stim_kind="dojo-tott-stim", xp_lines=tott.xp_lines, judge=_tott_judge)
TABLES = {"brc": BRC, "tott": TOTT}


def sql_path(layout, slug: str) -> Path:
    return Path(layout.data) / "sql" / f"{slug}.sql"


def refusal(layout, table: Sets) -> str | None:
    overlay = getattr(layout, "rules_overlay", None)
    if overlay != table.overlay:
        return f"the {table.label} sets run under the {table.overlay} overlay; the layout names {overlay or 'none'}"
    path = layout.configs / LEEROY
    settings = read_conf(path) if path.is_file() else {}
    if settings.get("Leeroy.Enable", "1").lower() in SWITCH_ON:
        return f"{LEEROY} leaves mod-leeroy on; the {table.label} sets run with Leeroy.Enable = 0"
    missing = [s for s in table.slugs if not sql_path(layout, s).is_file()]
    if missing:
        return f"no --sql-out file for {', '.join(missing)} under {Path(layout.data) / 'sql'}"
    return None


def missing_rows(layout, sources) -> dict[str, int]:
    """How many of G1's entries, guids and spells (ids.by_source: each table's own) the dojo world lacks, by kind
    (SELECT only, on the dojo's own schema). Each source is counted in its own table: a creature's row never stands
    in for a gameobject's of the same guid."""
    client = mysql.Client(layout, layout.server.root_cnf)
    out: dict[str, int] = {}
    for (table, column), ids_ in sorted(sources.items()):
        wanted = sorted(ids_)
        found = 0
        for i in range(0, len(wanted), 500):
            chunk = ",".join(str(int(n)) for n in wanted[i:i + 500])
            rows = client.query(f"SELECT COUNT(*) FROM `{table}` WHERE `{column}` IN ({chunk})",
                                layout.schemas["world"])
            found += int(rows[0][0])
        if found != len(wanted):
            kind = ids.NUMBERS[(table, column)]
            out[kind] = out.get(kind, 0) + len(wanted) - found
    return out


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


def run_one(client, layout, table: Sets, spec: SetSpec, seed: int, log, on_start=lambda plan: None,
            on_stop=lambda plan: None) -> dict:
    """One seed's plan: its id, its record (None if none came), manual and whether the world went down under it.
    on_start(plan) runs once the plan is accepted and on_stop(plan) before the hard cap's stop, so the caller can
    keep the attempt before anything that can cut it off."""
    plan = None
    for _ in range(START_TRIES):
        found = STARTED.match((client.command(spec.command(table.key, seed)) or "").strip())
        if found:
            plan = found.group(1)
            break
        time.sleep(START_RETRY_S)
    if plan is None:
        raise world.WorldError(f"{table.label} set {spec.name} seed {seed}: no plan started in {START_TRIES} tries")
    log(f"{table.label} set {spec.name} seed {seed}: plan {plan}")
    on_start(plan)
    started = time.monotonic()
    for _ in range(int(HARD_CAP_S / POLL_S) + 2):
        time.sleep(POLL_S)
        if not world.running(layout):
            record = find_record(layout, plan)
            return dict(plan=plan, record=record, manual=False, crashed=record is None, world_gone=True)
        record = find_record(layout, plan)
        if record is not None:
            return dict(plan=plan, record=record, manual=False, crashed=False, world_gone=False)
        if time.monotonic() - started >= HARD_CAP_S:
            break
    log(f"{table.label} set {spec.name} seed {seed}: past {HARD_CAP_S} s, stopping plan {plan}")
    on_stop(plan)
    client.command(f".dc test plan stop {plan}")
    record = None
    for _ in range(int(STOP_WAIT_S / POLL_S) + 2):
        record = find_record(layout, plan)
        if record is not None or not world.running(layout):
            break
        time.sleep(POLL_S)
    return dict(plan=plan, record=record, manual=True, crashed=record is None, world_gone=not world.running(layout))


def _settle(layout, state: dict) -> None:
    """An attempt cut off before its result (RA dropped, the runner died) keeps its place in the sample: its record if
    dungeon-clear wrote one, a failed run otherwise. It is never run again."""
    for entry in state["runs"]:
        if entry.pop("pending", False):
            entry["record"] = find_record(layout, entry["plan"])
            entry["crashed"] = entry["record"] is None


def _cap(layout) -> int:
    return int(read_conf(layout.configs / "worldserver.conf").get("MaxPlayerLevel", "80"))


def _save(out: Path, state: dict) -> None:
    (out / "state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")


def stim_report(layout, table: Sets, source) -> tuple[dict, str]:
    """The stimuli of the newest stim report of the table's kind and this build; none, with the reason, otherwise."""
    found = sorted((Path(layout.data) / "runs").glob(f"*-{table.key}-stim-*/report.json"),
                   key=lambda p: p.parent.name, reverse=True)
    for path in found:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(report, dict) and report.get("kind") == table.stim_kind and report.get("source") == source:
            return stimuli_of(report.get("stimuli") or []), path.parent.name
    return {}, f"no {table.stim_kind} report of this build"


def assemble(out: Path, state: dict, table: Sets) -> tuple[dict, tuple]:
    """Each set's runs in seed order, and every session's boot, from the run's directory."""
    by_seed = {}
    for session in state["sessions"]:
        name = session["name"]
        mine = [r for r in state["runs"] if r["session"] == name]
        recorded = [r for r in mine if r["record"] is not None]
        paired = runs.pair(runs.spans(_lines(out / name / "Server.log"), table.tags), [r["record"] for r in recorded])
        for r, run in zip(recorded, paired):
            run.manual = r["manual"]
            by_seed[(r["set"], r["seed"])] = run
        for r in mine:
            if r["record"] is None:
                by_seed[(r["set"], r["seed"])] = gates.Run(record=None, lines=[], manual=r["manual"], crashed=True)
    sets_runs = {spec.name: [by_seed[(spec.name, s)] for s in spec.seeds() if (spec.name, s) in by_seed]
                 for spec in table.specs}
    boots = tuple(gates.Boot(lines=tuple(_lines(out / s["name"] / "boot-Server.log")),
                             errors=tuple(_lines(out / s["name"] / "boot-Errors.log"))) for s in state["sessions"])
    return sets_runs, boots


def judge(layout, table: Sets, out: Path, state: dict, load_ids, report: dict) -> dict:
    sets_runs, boots = assemble(out, state, table)
    a, b, s5 = (sets_runs[spec.name] for spec in table.specs)
    if "judged_with" not in state:  # the first judgment's stimuli are the run's; judging again reuses them
        stimuli, chosen = stim_report(layout, table, state["source"])
        state["judged_with"] = dict(stimuli_report=chosen, stimuli=stimuli)
    stimuli = dict(state["judged_with"]["stimuli"])
    report["stimuli_report"] = state["judged_with"]["stimuli_report"]
    stimuli["xp"], report["xp"] = table.xp_lines(s5, state["cap"])
    judged = table.judge(a, b, stimuli, boots, load_ids)
    report["gates"] = [asdict(g) for g in judged]
    every = [r for rs in sets_runs.values() for r in rs]
    report["no_lines"] = runs.reason_counts(every)
    report["crashed"] = sum(1 for r in every if r.crashed)
    report["manual"] = sum(1 for r in every if r.manual)
    report["boots"] = len(boots)
    report["ok"] = bool(judged) and all(g.verdict in ("pass", "report") for g in judged)
    return report


def _left(table: Sets, state: dict) -> dict[str, int]:
    done = {(r["set"], r["seed"]) for r in state["runs"]}
    left = {spec.name: sum(1 for s in spec.seeds() if (spec.name, s) not in done) for spec in table.specs}
    return {k: v for k, v in left.items() if v}


def rejudge(layout, table: Sets, out: Path, log=print) -> dict:
    """Judge a finished run again from its directory alone; the report is written beside it."""
    out = Path(out)
    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    paths = tuple(sql_path(layout, s) for s in table.slugs)
    if ids.fingerprints(paths) != state["sql"]:
        raise LayoutError("the --sql-out files changed since the run; G1 would judge other rows")
    report = dict(kind=f"dojo-{table.key}-sets", format=1, ok=False, out=str(out), source=state["source"],
                  sql=state["sql"], left=_left(table, state), paused=None)
    if not report["left"]:
        judge(layout, table, out, state, ids.load_ids(paths), report)
        _save(out, state)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def run(layout, table: Sets, only=None, resume=None, log=print) -> dict:
    if why := refusal(layout, table):
        raise LayoutError(why)
    if world.running(layout):
        raise world.WorldError(f"the {table.label} sets require a stopped dedicated dojo realm")
    paths = tuple(sql_path(layout, s) for s in table.slugs)
    try:
        load_ids = ids.load_ids(paths)
    except ids.SqlOutError as error:
        raise LayoutError(str(error)) from None
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    source = raids.provenance(layout)
    if gaps := missing_rows(layout, ids.by_source(paths)):
        raise LayoutError(f"the dojo world lacks rows of the {table.label} --sql-out files: "
                          + ", ".join(f"{k} {v}" for k, v in sorted(gaps.items())) + "; sql-load them first")
    sql = ids.fingerprints(paths)
    cap = _cap(layout)
    if resume:
        out = Path(resume)
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        if state.get("kind") != f"dojo-{table.key}-sets" or state.get("source") != source:
            raise LayoutError("the run to resume was another dungeon's or another build's; start a new one")
        if state.get("sql") != sql:
            raise LayoutError("the --sql-out files changed since the run began; start a new one")
        if state.get("cap") != cap:
            raise LayoutError(f"the realm's MaxPlayerLevel is {cap}, the run began at {state.get('cap')}; "
                              "start a new one")
        _settle(layout, state)
        _save(out, state)
    else:
        out = Path(layout.data) / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-{table.key}-sets-"
                                             + uuid.uuid4().hex[:8])
        out.mkdir(parents=True, exist_ok=False)
        state = dict(kind=f"dojo-{table.key}-sets", format=1, source=source, sql=sql, cap=cap, sessions=[], runs=[])
        _save(out, state)
    report = dict(kind=f"dojo-{table.key}-sets", format=1, ok=False, out=str(out), source=source, sql=sql,
                  preflight=preflight, overlay=table.overlay, paused=None)
    done = {(r["set"], r["seed"]) for r in state["runs"]}
    todo = [(spec, seed) for spec in table.specs if not only or spec.name in only
            for seed in spec.seeds() if (spec.name, seed) not in done]
    session = None

    def end_session():
        nonlocal session
        if session is None:
            return
        world.stop(layout, log=log)  # a world that went down: retires its pid record and temp files
        session["native_logs"] = offline.retain_runtime_logs(layout, out / session["name"], session["started_at"])
        _save(out, state)
        session = None

    def boot():
        nonlocal session
        if stopped := presence.owner_offline(layout, log, label=f"{table.label} sets"):
            return stopped
        session = dict(name=f"s{len(state['sessions']) + 1}", started_at=time.time())
        (out / session["name"]).mkdir(exist_ok=True)
        state["sessions"].append(session)
        _save(out, state)
        try:
            world.start(layout, log=log)
        finally:  # a world that failed to start still leaves its boot log for G1, if it wrote one since it began
            for name in ("Server.log", "Errors.log"):
                path = Path(layout.logs) / name
                fresh = path.is_file() and path.stat().st_mtime >= session["started_at"]
                lines = _lines(path) if fresh else []
                (out / session["name"] / f"boot-{name}").write_text("".join(f"{x}\n" for x in lines),
                                                                    encoding="utf-8")
                session[f"boot_{name.split('.')[0].lower()}_lines"] = len(lines)
            _save(out, state)
        for attempt in range(POOL_TRIES):
            short = {c: n for c, n in pool_counts(layout).items() if n < POOL_NEED}
            if not short:
                return None
            if attempt + 1 < POOL_TRIES:
                time.sleep(POOL_RETRY_S)
        raise world.WorldError(f"the add-class pool holds fewer than {POOL_NEED} on the driver's side: "
                               + ", ".join(f"class {c}: {n}" for c, n in sorted(short.items())))

    try:
        for spec, seed in todo:
            if session is None and (stopped := boot()):
                report["paused"] = stopped
                break
            entry: dict = {}

            def started(plan, spec=spec, seed=seed, entry=entry):
                entry.update(set=spec.name, seed=seed, session=session["name"], plan=plan, record=None,
                             manual=False, crashed=False, pending=True)
                state["runs"].append(entry)
                _save(out, state)

            def stopping(plan, entry=entry):
                entry["manual"] = True
                _save(out, state)

            with world.ra(layout) as client:
                result = run_one(client, layout, table, spec, seed, log, on_start=started, on_stop=stopping)
            gone = result.pop("world_gone")
            entry.update(result)
            entry.pop("pending")
            _save(out, state)
            if gone:
                log(f"{table.label} set {spec.name} seed {seed}: the world went down under the run")
                end_session()
                continue
            if stopped := presence.owner_offline(layout, log, label=f"{table.label} sets"):
                report["paused"] = stopped
                break
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError) as error:
        report["error"] = str(error)
    finally:
        try:
            end_session()
        except Exception as error:  # the report is always written
            report["shutdown_error"] = f"{type(error).__name__}: {error}"
        try:
            _settle(layout, state)
            _save(out, state)
        except Exception as error:
            report["settle_error"] = f"{type(error).__name__}: {error}"
        report["stopped"] = not world.running(layout)
        report["left"] = _left(table, state)
        report["sessions"] = len(state["sessions"])
        if not report["left"] and "error" not in report:
            try:
                judge(layout, table, out, state, load_ids, report)
                _save(out, state)
            except Exception as error:  # a malformed observation must never cost the receipt
                report["judge_error"] = f"{type(error).__name__}: {error}"
        (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
