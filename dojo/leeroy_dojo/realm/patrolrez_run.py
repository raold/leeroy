"""`realm patrolrez`: the scenarios of dungeon-clear 0028's gate on a stopped dojo realm. `dojo patrolrez` sets a case
up and writes what happens, patrolrez.py judges it; this runs them.

Each case is an ordinary `brc` run from the entrance, seed 1, level 82, ilvl 245, one at a time through `realm sets`'
run_one. Once the run stands in its instance the case is started. The runner stops the run when the case is over or
could not be set up. When the party has left the instance the run ends by itself, so that its record says why.

Before them comes the fall watch's control: two damage dealers of one run are killed with `dojo killat`, on the ground
far under Rom'ogg's room and 15 yd under it. `falls.control` says whether the watch saw both. A fail of it leaves the
falls bar without data in the whole build.

What a case comes to, over every folder of this build. A build is its commits, as in the sets (`sets._same_build`):
    fail         final, whatever else changed since: a new provision, a build of the same commits, the judge's commit
    pass         final where nothing else changed; elsewhere it doesn't count, and the case runs again
    no data      it runs again; twice in a row goes to a person
    held         an attempt the machine's guard names (`sets.voids`), whenever it was named: a fail for what had broken
                 before the hold began, else no data that counts for nothing; VOIDS_PER_SEED of them go to a person
Both counts run over every session of this build, back to the last `--go-on`. The gate is passed once every one of CASES
is; the report names those that did not run.
A run in the wrong gear, at other settings or with another run's record is no data that a person looks at first.
A world that ended by itself or hung (`sets.Sessions`), or a run's end nobody knows, stops everything at once. Only the
guard excuses an end, and only while the attempt had no record yet. After any stop for a person, and after a runner that
died, the next start needs `--go-on` with the reason, which its report prints; after a world's end, on any build.

DungeonClear.TestRun.PauseGraceS is 300 for these runs alone, since waiting for Rom'ogg's place can take longer than the
60 s after which a paused test run gives up. It is written into the stopped realm's file and put back whatever happens.
A file that doesn't say 60 refuses the start. Once every case asked for is settled, passed or not, a new world runs one
plan more, and its record must say 60 (`read_back`).

The run's directory is `<data>/runs/<stamp>-patrolrez-<id>`: state.json in the sets' shape, as the guard reads it, each
session's logs, patrolrez-report.json and patrolrez-report.txt. It holds dojo_killat lines, so it is never a set's or a
stimulus's."""

from __future__ import annotations

import json
import re
import time
import uuid
from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from . import brc_diag, falls, gates, mysql, offline, patrolrez, presence, rest, runs, sets, world
from .layout import LayoutError
from .ra import RaError

NAME = "patrolrez"
KIND = f"dojo-{NAME}"
TABLE = replace(sets.BRC, label=NAME)
SEED, LEVEL, ILVL = 1, 82, 245
CONTROL = "control"
CASES = (CONTROL, *patrolrez.CASES)
SPOTS = (falls.CONTROL_SPOT, falls.CONTROL_HIGH)
READ_BACK = "read-back"
CONF, KEY, JUDGED_S = sets.DC_CONF, sets.PAUSE_KEY, runs.PAUSE_GRACE_S
SCENARIO_S = 300
SCENARIOS = replace(TABLE, rest=dict(rest.GATE, pauseGraceS=SCENARIO_S))
# _read_back reports the pause it finds, so run_one measures only the rest of its settings.
AFTER = replace(TABLE, rest={name: want for name, want in rest.GATE.items() if name != "pauseGraceS"})
IN_A_ROW = 2  # attempts at a case without data, for a person
REFUSALS = ("busy", "no such case", "no such instance", "bad_spot", "no_player", "not_a_bot", "not_in_a_dungeon",
            "another_instance", "no_party", "dead")
ERRORS = ("error", "void_error", "shutdown_error", "limit_error")


class ForAPerson(Exception):
    """Nothing runs again before a person has read this."""


class Sessions(sets.Sessions):
    """The sets' sessions, which also know the case that is under way."""
    case = plan = None  # the last one, and its plan once the runner knows it
    attempt = False  # it is not over yet

    def begin(self, case: str) -> None:
        self.case, self.plan, self.attempt = case, None, True

    def where(self, when: str) -> tuple[dict, bool]:
        """Where the run is, `when` a case is under way, and whether one is: its record ends it (PM, 2026-12-30)."""
        under_way = self.attempt and (self.plan is None or not sets.over(self.layout, self.plan))
        return dict(when=(when if under_way else "after {}").format(self.case), set=self.case, seed=SEED,
                    plan=self.plan if under_way else None), under_way

    def gone(self, when: str) -> None:
        self.by_itself(*self.where(when))

    def at_its_end(self) -> dict:
        return self.where("at {}")[0]


def _since(void: dict) -> int | None:
    """When the guard's first hold of an attempt began, in ms on the wall clock; None if its note doesn't say."""
    try:
        return min(round(datetime.strptime(at, "%Y-%m-%d %H:%M:%S").timestamp() * 1000)
                   for at in void["at"].split("; "))
    except ValueError:
        return None


def _attempts(out: Path, state: dict) -> list[dict]:
    """A folder's attempts as they count now: the guard may name one after it was judged."""
    held, found = sets.voids(out), []
    for run in [*state["runs"], *filter(None, [state["inflight"]])]:
        if run["set"] == READ_BACK:
            continue
        cut = "cut off before its " + ("result" if run in state["runs"] else "run")
        result = run.get("result") or asdict(patrolrez.Result(run["set"], "no data", cut))
        void = held.get(run["plan"])
        if void:
            got = patrolrez.Result(run["set"], result["verdict"], result["detail"],
                                   broke=tuple(map(tuple, result.get("broke", ()))))
            result = asdict(patrolrez.held(got, f"the guard held it: {void['void']}", _since(void)))
        found.append(dict(case=run["set"], plan=run["plan"], run=run.get("run"), session=run["session"],
                          verdict=result["verdict"], detail=result["detail"], ask=result["ask"],
                          crashed=result["crashed"], held=bool(void)))
    return found


def _earlier(layout, source) -> tuple[list[dict], str | None]:
    """Every folder of this build, oldest first, and what a new session waits for a person's word on: the last one of
    this build that stopped, or the last one of any whose world ended by itself or hung. One that can't be read may hide
    a failed case."""
    found, waits = [], None
    for folder in sorted((Path(layout.data) / "runs").glob(f"*-{NAME}-*")):
        try:
            state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
            if state["kind"] != KIND:
                continue
            mine, end = sets._same_build(state["source"], source), sets._unexplained(folder, state)
            if state["go_on"]:
                waits = None
            if end is not None:
                waits = f"{folder.name}: {sets._ended_text(end)}"
            elif mine and state["stopped"]:
                waits = f"{folder.name}: {state['stopped']}"
            if mine:
                found.append(dict(folder=folder.name, stopped=state["stopped"], go_on=state["go_on"],
                                  same=state["source"] == source, differs=sets._differs(state["source"], source),
                                  ends=[_end_text(end) for end in state.get("world_ended", [])],
                                  attempts=_attempts(folder, state)))
        except (OSError, ValueError, KeyError, TypeError, sets.VoidsUnread) as error:
            raise LayoutError(f"{folder.name} can't be read ({type(error).__name__}), so nobody knows what ran before "
                              "on this build") from error
    return found, waits


def _end_text(end: dict) -> str:
    return f"{sets.how_ended(end)} {end['when']}, {end['at']}" + (f" ({end['reason']})" if "reason" in end else "")


def _count(folder: dict) -> list[dict]:
    """An earlier folder's attempts that count now: a pass does only where nothing else than the commits changed."""
    return [a for a in folder["attempts"] if folder["same"] or a["verdict"] != "pass"]


def _used(layout, folders) -> int:
    """How often these sessions' logs name a self-res that was used. Without one, "never used inside" is a zero that
    rests on where the shaman was first seen alive."""
    return sum(bool((m := patrolrez.SELF_RES.search(line)) and m[2])
               for folder in folders for log in sorted((Path(layout.data) / "runs" / folder).glob("*/DungeonClear.log"))
               for line in sets._lines(log))


def _verdicts(attempts) -> dict[str, dict]:
    """Each case that ran: fail if any attempt failed, else pass if one passed."""
    found = {}
    for case in CASES:
        seen = [a["verdict"] for a in attempts if a["case"] == case]
        if seen:
            found[case] = dict(verdict=next((v for v in ("fail", "pass") if v in seen), "no data"), attempts=len(seen))
    return found


def _enough(case: str, attempts) -> str | None:
    """Why a case isn't tried again before a person has said so."""
    mine = [a for a in attempts if a["case"] == case]
    if (held := sum(a["held"] for a in mine)) >= sets.VOIDS_PER_SEED:
        return f"{case}: held {held} times"
    mine = [a for a in mine if not a["held"]]
    passed = max((n for n, a in enumerate(mine, 1) if a["verdict"] == "pass"), default=0)  # one that no longer counts
    if len(mine) - passed >= IN_A_ROW:  # an unsettled case has nothing but no data after it
        return f"{case}: no data {len(mine) - passed} times in a row, the last: {mine[-1]['detail']}"
    return None


def _log(layout, name: str) -> list[str]:
    return sets._lines(Path(layout.logs) / name)


def _start(layout, command: str, note: dict) -> str | None:
    """Give a start command; a reason once the run is of no use. One without an answer may have been carried out: the
    next poll sees its first line, or gives it again. Two in a row end the session."""
    try:
        with world.ra(layout) as client:
            reply = (client.command(f"dojo {command}") or "").strip()
    except (RaError, OSError):
        if not world.running(layout):
            return None  # the next poll sees it
        note["unanswered"] = note.get("unanswered", 0) + 1
        if note["unanswered"] > 1:
            raise
        return None
    note.pop("unanswered", None)
    said = reply.removeprefix(f"dojo {command.split()[0]}: ")
    if said == "started":
        return None
    note["refused"] = "it did not start: " + (said if said in REFUSALS else
                                              f"an unexpected answer ({len(reply)} chars)")
    return note["refused"]


def _case_over(layout, case: str, instance: int, run: str, note: dict) -> str | None:
    steps = patrolrez._own(_log(layout, "Server.log"), patrolrez.STEP, instance)
    if not steps:
        return _start(layout, f"patrolrez start {instance} {case}", note)
    state, why = steps[-1].get("state"), steps[-1].get("why")
    if state == "failed":
        return f"{case} could not be set up"
    return f"{case} is over" if (state, why) == ("done", "none") else None


def _control_over(layout, instance: int, run: str, note: dict) -> str | None:
    """One kill after the other, then a poll's time for the watch to say so."""
    lines = _log(layout, "Server.log")
    kills = Counter(f.get("state") for f in gates.raw(lines, falls.KILLAT) if f.get("instance") == str(instance))
    if kills["failed"]:
        return "the control could not be set up"
    if kills["struck"] < kills["placing"]:
        return None
    if kills["struck"] == len(SPOTS):
        if note.get("waited") or falls.control(lines, instance) is None:
            return "the control is over"
        note["waited"] = True
        return None
    dealers = [m.group(1) for line in _log(layout, "DungeonClear.log")
               if (m := re.search(rf"TESTRUN {re.escape(run)} provisioned (\S+) \([^)]* pve dps,", line))]
    if len(dealers) < len(SPOTS):
        note["refused"] = f"the log names {len(dealers)} damage dealers"
        return note["refused"]
    second = kills["struck"]
    spot = " ".join(map(str, SPOTS[second]))
    return _start(layout, f"killat start {instance} {dealers[-1 if second else 0]} {spot}", note)


def _until(layout, case: str, note: dict):
    """What ends a case's run before dungeon-clear does."""
    def until(plan, run) -> str | None:
        if (instance := brc_diag.running_instance(_log(layout, "DungeonClear.log"), run)) is None:
            return None
        if case == CONTROL:
            return _control_over(layout, instance, run, note)
        return _case_over(layout, case, instance, run, note)
    return until


def _proven(lines, record, waited: bool) -> patrolrez.Result:
    """The control's verdict. A kill that the watch had its time to see and didn't is a fail: the falls bar then has no
    data in the whole build."""
    if record is None:
        return patrolrez.Result(CONTROL, "no data", "the run left no record", ask=True)
    missing = falls.control(lines, record.get("instanceId"))
    if missing is None:
        return patrolrez.Result(CONTROL, "pass", "the watch saw both members by both marks")
    return patrolrez.Result(CONTROL, "fail" if waited else "no data", missing)


def _run(layout, out: Path, state: dict, sessions, name: str, until,
         log) -> tuple[dict, dict | None, str | None, bool]:
    """One plan: its entry in the state, its record, why nobody can judge it, and whether a person looks at that first:
    it never became a run, or it did in the wrong gear, at other settings or with another run's record."""
    entry: dict = {}
    sessions.begin(name)

    def started(plan):
        sessions.plan = plan
        state["inflight"] = dict(set=name, seed=SEED, session=sessions.live["name"], plan=plan)
        sets._save(out, state)

    def launched(plan, run):
        entry.update(state["inflight"], run=run, pending=True)
        state["inflight"] = None
        state["runs"].append(entry)
        sets._save(out, state)

    def ending(plan, why):
        entry["ended"] = why
        sets._save(out, state)

    record, fault, ask = None, None, False
    try:
        record = sets.run_one(lambda: world.ra(layout), layout, AFTER if name == READ_BACK else SCENARIOS,
                              sets.SetSpec(name, LEVEL, ILVL, SEED, 1), SEED, log, on_start=started,
                              on_launch=launched, until=until, on_end=ending)["record"]
    except sets.PreLaunch as error:
        fault = str(error)
    except world.WorldError as error:
        if not entry:
            raise
        fault, ask = str(error), True
    except (RaError, OSError):  # a world that goes down under one of the runner's own commands
        if world.running(layout) or not (entry or state["inflight"]):
            raise
        record = sets.find_record(layout, (entry or state["inflight"])["plan"])
    if not entry:
        entry.update(state["inflight"], run=None)
        state["inflight"] = None
        state["runs"].append(entry)
    entry.pop("pending", None)
    sessions.last_plan = entry["plan"]
    sets._drain(layout, entry["plan"])  # its party has left by then, and the case has written its last line
    return entry, record, fault, ask


def _held(out: Path, plan: str) -> tuple[str, int | None] | None:
    """The guard's own word for an attempt, and since when."""
    void = sets.voids(out).get(plan)
    return void and (f"the guard held it: {void['void']}", _since(void))


def _attempt(layout, out: Path, state: dict, sessions, case: str, log) -> None:
    note: dict = {}
    entry, record, fault, ask = _run(layout, out, state, sessions, case, _until(layout, case, note), log)
    gone, ended = not world.running(layout), None
    if gone:
        try:
            sessions.gone("under {}")
        except sets.WorldEnded as error:  # once its result is kept
            ended = error
    ours = _held(out, entry["plan"])
    if fault or case == CONTROL:
        got = (patrolrez.Result(case, "no data", fault, ask=ask) if fault else
               _proven(_log(layout, "Server.log"), record, note.get("waited", False)))
        got = patrolrez.Result(case, "no data", ours[0]) if ours else patrolrez.crashed(got) if gone else got
    else:
        got = patrolrez.judge(case, _log(layout, "Server.log"), _log(layout, "DungeonClear.log"), record,
                              world_gone=gone, ours=ours and ours[0], since=ours and ours[1])
    if "refused" in note:
        got = replace(got, detail=f"{note['refused']}; {got.detail}")
    entry["result"] = asdict(got)
    sets._save(out, state)
    log(f"{case}: {got.verdict} ({got.detail})")
    if ended:
        raise ended
    if got.ask:
        raise ForAPerson(f"{case}: a person looks at it first: {got.detail}")
    if gone:  # held, and its session is closed
        return
    sessions.attempt = False
    with world.ra(layout) as client:  # a case that its run left waiting must not begin in the next one
        client.command("dojo patrolrez stop")


def _cases(layout, out: Path, state: dict, sessions, cases, earlier: list[dict], unsaid: list[dict],
           log) -> str | None:
    """Run what isn't settled; why the live realm paused it, or None once every case is. unsaid: the attempts since a
    person's last word."""
    while True:
        if sessions.live is not None and not world.running(layout):
            sessions.gone("after {}")
        attempts = _attempts(out, state)
        settled = {case for case, v in _verdicts(earlier + attempts).items() if v["verdict"] != "no data"}
        if (case := next((c for c in cases if c not in settled), None)) is None:
            return None
        if why := _enough(case, unsaid + attempts):
            raise ForAPerson(why)
        if sessions.live is None:
            sessions.begin(case)
            if why := sessions.boot():
                return why
        _attempt(layout, out, state, sessions, case, log)
        if why := presence.owner_offline(layout, log, label=NAME):
            return why


def _read_back(layout, out: Path, state: dict, sessions, report: dict, log) -> str | None:
    """The pause limit a new world gives its runs, from a run's record."""
    sessions.begin(READ_BACK)
    if why := sessions.boot():
        return why
    _, record, fault, _ = _run(layout, out, state, sessions, READ_BACK, lambda plan, run: "its record is enough", log)
    if not world.running(layout):
        sessions.gone("under {}")
    if not fault:
        report["read_back"] = ((record or {}).get("watchdog") or {}).get("pauseGraceS")
    if report["read_back"] != JUDGED_S:
        report["error"] = (f"the world after the scenarios was not shown to give its runs {JUDGED_S} s of pause: "
                           + (fault or f"the record says {report['read_back']}")
                           + "; no judged run starts in one like it")
    return None


def _end(sessions, report: dict) -> bool:
    """Whether the session's world was stopped, or there was none. One that is gone by now was not the runner's doing:
    Ctrl+C never takes it along, and an unreadable file of the guard's says nothing of it."""
    try:
        try:
            if sessions.up and not world.running(sessions.layout):
                sessions.note_end(sessions.at_its_end())
        finally:
            sessions.end(sessions.at_its_end)
    except Exception as error:  # the report is always written
        report["shutdown_error"] = f"{type(error).__name__}: {world.ra_error_text(error)}"
    return "shutdown_error" not in report


def _put_back(layout, report: dict) -> None:
    try:
        offline._set(layout, CONF, {KEY: str(JUDGED_S)})
    except Exception as error:
        report["limit_error"] = f"{layout.configs / CONF}: {KEY} may still be {SCENARIO_S} ({type(error).__name__})"


def run(layout, only=None, go_on: str | None = None, log=print) -> dict:
    cases = [case for case in CASES if not only or case in only]
    checked = sets.check(layout, TABLE)  # refuses a file that says another limit than JUDGED_S
    earlier, waits = _earlier(layout, checked.source)
    go_on = (go_on or "").strip() or None
    if waits and not go_on:
        raise LayoutError(f"{waits}. Once a person has read why, --go-on \"<the reason>\" goes on")
    out = Path(layout.data) / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-{NAME}-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True)
    state = dict(kind=KIND, format=1, source=checked.source, rows=checked.rows, overlay=layout.rules_overlay,
                 go_on=go_on, sessions=[], runs=[], faults=[], inflight=None,
                 stopped="its runner died before it was done")
    sets._save(out, state)
    before = [a for folder in earlier for a in _count(folder)]
    said = 0 if go_on is None else len(earlier)  # the first folder after a person's last word
    if go_on is None:
        said = max((i for i, folder in enumerate(earlier) if folder["go_on"]), default=0)
    unsaid = [a for folder in earlier[said:] for a in folder["attempts"]]
    report = dict(out=str(out), source=checked.source, go_on=go_on, attempts=[], earlier=earlier, cases={},
                  not_run=[], self_res_used=0, read_back=None, paused=None, ok=False)
    sessions, stopped = Sessions(layout, out, state, NAME, log), None
    try:
        offline._set(layout, CONF, {KEY: str(SCENARIO_S)})
        report["paused"] = _cases(layout, out, state, sessions, cases, before, unsaid, log)
        if sessions.up and not world.running(layout):  # a pause is no answer to that
            sessions.gone("after {}")
        if _end(sessions, report) and not report["paused"]:
            offline._set(layout, CONF, {KEY: str(JUDGED_S)})
            report["paused"] = _read_back(layout, out, state, sessions, report, log)
    except ForAPerson as why:
        report["error"] = stopped = str(why)
    except sets.VoidsUnread as error:
        report["void_error"] = str(error)
    except sets.WorldEnded as error:
        report.update(error=str(error), paused=None)
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError) as error:
        report["error"] = world.ra_error_text(error)
        if isinstance(error, world.StartExited):  # no run was in it
            sessions.note_end(sessions.where("while it started for {}")[0], reason="it never came up; no reason asked")
        if sessions.up and not world.running(layout):  # it died under one of the runner's commands
            try:
                sessions.gone("at {}")
            except sets.WorldEnded as ended:
                report["error"] = f"{ended} ({report['error']})"
            except sets.VoidsUnread as unread:
                report["void_error"] = str(unread)
    finally:
        _end(sessions, report)
        sets.say_hung(state, report)
        _put_back(layout, report)
        state["stopped"] = stopped
        sets._save(out, state)
        try:
            report["attempts"] = _attempts(out, state)
            report["cases"] = _verdicts(before + report["attempts"])
            report["not_run"] = [case for case in CASES if case not in report["cases"]]
            report["self_res_used"] = _used(layout, [*(folder["folder"] for folder in earlier), out.name])
        except sets.VoidsUnread as error:
            report["void_error"] = str(error)
        report["ok"] = (report["read_back"] == JUDGED_S and not any(key in report for key in ERRORS)
                        and all(report["cases"].get(case, {}).get("verdict") == "pass" for case in CASES))
        (out / "patrolrez-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        (out / "patrolrez-report.txt").write_text(text(report), encoding="utf-8")
    return report


def text(report: dict) -> str:
    def rows(attempts):
        return [f"    {a['case']}  {a['plan']}  {a['verdict']}{' (crashed)' if a['crashed'] else ''}: {a['detail']}"
                for a in attempts]
    lines = [f"Patrol scenarios: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})"]
    lines += [f"  {case}: {v['verdict']} after {v['attempts']} attempts" for case, v in report["cases"].items()]
    lines += [f"  {case}: not run" for case in report["not_run"]]
    lines.append(f"  {report['self_res_used'] or 'no'} line{'s' * bool(report['self_res_used'])} of a used self-res in "
                 "this build")
    lines += ["  this session:", *rows(report["attempts"])]
    for folder in report["earlier"]:
        lines += [f"  {folder['folder']}" + (f", stopped: {folder['stopped']}" if folder["stopped"] else "") + ":",
                  *(f"    {end}" for end in folder["ends"]), *rows(folder["attempts"])]
        if not folder["same"]:
            lines.append(f"    other {', '.join(folder['differs'])} than now, so its passes don't count")
    if report["go_on"]:
        lines.append(f"  went on after a stop, because: {report['go_on']}")
    if report["read_back"] is not None:
        lines.append(f"  the world after them gives a paused run {report['read_back']} s")
    lines += [f"  {key}: {report[key]}" for key in ("paused", *ERRORS) if report.get(key)]
    return "\n".join(lines) + "\n"
