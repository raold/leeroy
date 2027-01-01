"""`realm patrolrez`: the scenarios of dungeon-clear 0048's gate on a stopped dojo realm. `dojo patrolrez` sets a case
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
    cut off      an attempt that ended before its runner judged it is read from its session's logs (`_unjudged`): a fail
                 for what they show broken, else no data; where a log is missing or a line unread, for a person
Both counts run over every session of this build, back to the last `--go-on`. The gate is passed once every one of CASES
is and at least one of BY_RAISE by a raise from outside; the report names those that did not run. Three regroups show
nothing of dungeon-clear 0047, which raises from there, and the PM decides (PM, 2026-12-31).
A run in the wrong gear, at other settings or with another run's record is no data that a person looks at first.
A world that ended by itself or hung (`sets.Sessions`), or a run's end nobody knows, stops everything at once. Only the
guard excuses an end, and only while the attempt had no record yet. After any stop for a person, and after a runner that
died, the next start on this build needs `--go-on` with the reason, which its report prints; one given for another build
clears nothing here. After a world's end, or beside a folder without a state.json, a start on any build needs it once.

DungeonClear.TestRun.PauseGraceS is 300 in these worlds alone, since waiting for Rom'ogg's place can take longer than the
60 s after which a paused test run gives up. Each world gets it through its own environment (`world.start`); the realm's
file says 60 at every moment, or the start is refused. Nothing but a run's record says which limit a world works with, so
each new world plays one short run first, the read-back, and no case begins in it before that record says 300. Every
case's own record has to say it too.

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

from . import brc_diag, falls, gates, mysql, patrolrez, presence, rest, sets, world
from .layout import LayoutError
from .ra import RaError

NAME = "patrolrez"
KIND = f"dojo-{NAME}"
TABLE = replace(sets.BRC, label=NAME)
SEED, LEVEL, ILVL = 1, 82, 245
CONTROL = "control"
CASES = (CONTROL, *patrolrez.CASES)
BY_RAISE = ("R1", "R2", "R3")
SPOTS = (falls.CONTROL_SPOT, falls.CONTROL_HIGH)
READ_BACK = "read-back"
SCENARIO_S = 300
SETTINGS = {sets.PAUSE_KEY: SCENARIO_S}  # what a world of the scenarios gets through its environment
SCENARIOS = replace(TABLE, rest=dict(rest.GATE, pauseGraceS=SCENARIO_S))
# _shown says which pause limit the read-back's record names, so run_one measures only the rest of its settings.
PROOF = replace(TABLE, rest={name: want for name, want in rest.GATE.items() if name != "pauseGraceS"})
IN_A_ROW = 2  # attempts at a case without data, for a person
REFUSALS = ("busy", "no such case", "no such instance", "bad_spot", "no_player", "not_a_bot", "not_in_a_dungeon",
            "another_instance", "no_party", "dead")
ERRORS = ("error", "void_error", "shutdown_error")


class ForAPerson(Exception):
    """Nothing runs again before a person has read this."""


class Sessions(sets.Sessions):
    """The sets' sessions, which also know the case that is under way."""
    case = plan = None  # the last one, and its plan once the runner knows it
    attempt = False  # it is not over yet

    def begin(self, case: str) -> None:
        self.case, self.plan, self.attempt = case, None, True

    def start(self) -> None:
        self.live["settings"] = SETTINGS
        sets._save(self.out, self.state)
        world.start(self.layout, log=self.log, settings=SETTINGS)

    def shown(self) -> bool:
        """Whether a run in this very world has shown the pause limit it was given."""
        return self.live is not None and self.live.get("pause_s") == SCENARIO_S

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


def _unjudged(layout, out: Path, run: dict, launched: bool) -> patrolrez.Result:
    """An attempt that ended before its runner had judged it (Ctrl+C, an RA error, no END line, a killed runner), read
    from its session's logs: a contact they show broken is a fail, and nothing in them is a pass. The control and the
    read-back prove nothing without their end."""
    case, cut = run["set"], "cut off before its " + ("result" if launched else "run")
    if "fault" in run:  # no measurement, whatever its logs show
        why, ask = run["fault"]
        return patrolrez.Result(case, "no data", f"{cut}; {why}", ask=ask)
    if not run.get("run") or case in (CONTROL, READ_BACK):
        return patrolrez.Result(case, "no data", cut)
    logs = []
    for name in ("Server.log", "DungeonClear.log"):
        try:
            logs.append(sets._lines(out / run["session"] / name))
        except OSError:
            logs.append([])
        if not logs[-1]:
            return patrolrez.Result(case, "no data", f"{cut}, and nobody knows what it showed: its "
                                    f"{run['session']}/{name} is missing, empty or can't be read", ask=True)
    return patrolrez.judge(case, *logs, sets.find_record(layout, run["plan"]), run=run["run"], cut=cut)


def _attempts(layout, out: Path, state: dict) -> list[dict]:
    """A folder's attempts as they count now: the guard may name one after it was judged."""
    held, found = sets.voids(out), []
    for run in [*state["runs"], *filter(None, [state["inflight"]])]:
        judged = "result" in run
        result = run["result"] if judged else asdict(_unjudged(layout, out, run, run is not state["inflight"]))
        void = held.get(run["plan"])
        if void:
            got = patrolrez.Result(run["set"], result["verdict"], result["detail"],
                                   broke=tuple(map(tuple, result["broke"])))
            result = asdict(patrolrez.held(got, f"the guard held it: {void['void']}", _since(void)))
        found.append(dict(case=run["set"], plan=run["plan"], run=run.get("run"), session=run["session"],
                          verdict=result["verdict"], detail=result["detail"], ask=result["ask"],
                          crashed=result["crashed"], raised=result["raised"], held=bool(void), unread=result["ask"] and not judged))
    return found


def _unread(attempts) -> list[str]:
    """What a person looks at first of the attempts whose runner never got to say so."""
    return [_look(a["case"], a["detail"]) for a in attempts if a["unread"]]


def _look(case: str, detail: str) -> str:
    return f"{case}: a person looks at it first: {detail}"


def _state_of(folder: Path) -> dict:
    """An earlier folder's state. A field that is null, unknown or not there could read as another build, or as if
    nothing had happened, so it stops the start by its name."""
    unknown = "so nobody knows what ran before on this build"
    try:
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LayoutError(f"{folder.name} can't be read ({type(error).__name__}), {unknown}") from error

    def told(ok, field):
        if not ok:
            raise LayoutError(f"{folder.name}: {field} in its state.json is missing or not what this runner writes, "
                              + unknown)

    def text(value, none=False):
        return none and value is None or isinstance(value, str) and bool(value.strip())

    def listed(value):
        return isinstance(value, list) and all(isinstance(v, dict) for v in value)
    # `...` stands for a field that isn't there
    told(isinstance(state, dict) and state.get("kind") == KIND, "kind")
    revisions = state["source"].get("revisions") if isinstance(state.get("source"), dict) else None
    told(isinstance(revisions, dict) and revisions and all(map(text, revisions.values())), "source")
    for field in ("stopped", "go_on"):
        told(text(state.get(field, ...), none=True), field)
    told(listed(state.get("sessions")) and all(text(s.get("name")) and type(s.get("started_at")) in (int, float)
                                               for s in state["sessions"]), "sessions")
    told(listed(state.get("runs")), "runs")
    told(state.get("inflight", ...) is None or listed([state.get("inflight")]), "inflight")
    cut = [("inflight", state["inflight"])] if state["inflight"] is not None else []
    for where, run in [*((f"runs[{n}]", run) for n, run in enumerate(state["runs"])), *cut]:
        told(run.get("set") in (*CASES, READ_BACK), f"{where}.set")
        told(text(run.get("plan")), f"{where}.plan")
        told(run.get("session") in [s["name"] for s in state["sessions"]], f"{where}.session")
        told(where == "inflight" or text(run.get("run", ...), none=True), f"{where}.run")
        fault = run.get("fault", ["none", False])
        told(isinstance(fault, list) and len(fault) == 2 and text(fault[0]) and type(fault[1]) is bool,
             f"{where}.fault")
        if "result" in run:
            result = run["result"]
            told(isinstance(result, dict) and result.get("verdict") in ("pass", "fail", "no data"),
                 f"{where}.result.verdict")
            told(text(result.get("detail")), f"{where}.result.detail")
            for field in ("ask", "crashed", "raised"):
                told(type(result.get(field)) is bool, f"{where}.result.{field}")
            told(isinstance(result.get("broke"), list) and all(
                isinstance(b, list) and len(b) == 2 and type(b[0]) is int and text(b[1]) for b in result["broke"]),
                f"{where}.result.broke")
    told(listed(ends := state.get("world_ended", [])) and all(
        all(text(end.get(field)) for field in ("when", "at", "log", "session")) and text(end.get("plan", ...), none=True)
        and ("reason" not in end or text(end["reason"])) for end in ends), "world_ended")
    return state


def _renamed(folder: Path) -> bool:
    """Whether a folder of another name holds a run of the scenarios: that stands in its state.json, a torn one too."""
    try:
        written = (folder / "state.json").read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return False
    try:
        state = json.loads(written)
    except ValueError:
        return KIND in written
    return isinstance(state, dict) and state.get("kind") == KIND


def _earlier(layout, source) -> tuple[list[dict], str | None]:
    """Every folder of this build, oldest first, and what a new session waits for a person's word on. A world that ended
    by itself or hung, and a folder that doesn't say what ran in it, wait on any build, and any later `--go-on` has read
    them. A stop of this build's own, and an attempt that nobody could read, wait for a `--go-on` of this build."""
    found, ended, own = [], None, None
    for folder in sorted((Path(layout.data) / "runs").glob("*")):
        if not folder.is_dir():
            continue
        if f"-{NAME}-" not in folder.name:
            if _renamed(folder):
                raise LayoutError(f"{folder.name} is one of these runs under another name, so nobody knows its place among "
                                  f"the others: give it its name again, <stamp>-{NAME}-<id>")
            continue
        if not (folder / "state.json").exists():
            holds = ", ".join(sorted(path.name for path in folder.iterdir())) or "nothing"
            ended = f"{folder.name} has no state.json, so nobody knows what ran in it; it holds {holds}"
            continue
        state = _state_of(folder)
        try:
            if state["sessions"] and "native_logs" not in state["sessions"][-1]:  # before the next world writes over them
                sets._recover_logs(layout, folder, state)
                sets._save(folder, state)
            mine, end = sets._same_build(state["source"], source), sets._unexplained(folder, state)
            if state["go_on"]:
                ended, own = None, None if mine else own
            if end is not None:
                ended = f"{folder.name}: {sets._ended_text(end)}"
            if mine:
                attempts, differs = _attempts(layout, folder, state), sets._differs(state["source"], source)
                stopped = state["stopped"] or ""
                if stops := [*filter(None, [stopped]), *(why for why in _unread(attempts) if why not in stopped)]:
                    own = f"{folder.name}: {'; '.join(stops)}"
                found.append(dict(folder=folder.name, stopped=state["stopped"], go_on=state["go_on"],
                                  same=not differs, differs=differs,
                                  ends=[_end_text(end) for end in state.get("world_ended", [])], attempts=attempts))
        except (OSError, ValueError, KeyError, TypeError, sets.VoidsUnread) as error:
            raise LayoutError(f"{folder.name} can't be read ({type(error).__name__}), so nobody knows what ran before "
                              "on this build") from error
    return found, ". ".join(filter(None, (ended, own))) or None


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


def _raised(attempts) -> list[str]:
    """Which of BY_RAISE passed by a raise from outside."""
    return [case for case in BY_RAISE if any(a["case"] == case and a["verdict"] == "pass" and a["raised"]
                                             for a in attempts)]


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


def _shown(record) -> patrolrez.Result:
    """The read-back's verdict: whether its record says that the world gives a paused run SCENARIO_S."""
    if record is None:
        return patrolrez.Result(READ_BACK, "no data", "the run left no record", ask=True)
    if (limit := brc_diag._pause_s(record)) != SCENARIO_S:
        return patrolrez.Result(READ_BACK, "no data", f"the world gives a paused run {limit} s and not {SCENARIO_S}, so "
                                "no case is played in it", ask=True)
    return patrolrez.Result(READ_BACK, "pass", f"the world gives a paused run {limit} s")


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
        record = sets.run_one(lambda: world.ra(layout), layout, PROOF if name == READ_BACK else SCENARIOS,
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
    if fault:  # before the wait for its end, which may be cut off
        entry["fault"] = [fault, ask]
        sets._save(out, state)
    sessions.last_plan = entry["plan"]
    sets._drain(layout, entry["plan"])  # its party has left by then, and the case has written its last line
    return entry, record, fault, ask


def _held(out: Path, plan: str) -> tuple[str, int | None] | None:
    """The guard's own word for an attempt, and since when."""
    void = sets.voids(out).get(plan)
    return void and (f"the guard held it: {void['void']}", _since(void))


def _attempt(layout, out: Path, state: dict, sessions, case: str, log) -> None:
    note: dict = {}
    until = (lambda plan, run: "its record is enough") if case == READ_BACK else _until(layout, case, note)
    entry, record, fault, ask = _run(layout, out, state, sessions, case, until, log)
    gone, ended = not world.running(layout), None
    if gone:
        try:
            sessions.gone("under {}")
        except sets.WorldEnded as error:  # once its result is kept
            ended = error
    ours = _held(out, entry["plan"])
    if fault or case in (CONTROL, READ_BACK):
        got = (patrolrez.Result(case, "no data", fault, ask=ask) if fault else _shown(record) if case == READ_BACK else
               _proven(_log(layout, "Server.log"), record, note.get("waited", False)))
        got = patrolrez.Result(case, "no data", ours[0]) if ours else patrolrez.crashed(got) if gone else got
    else:
        got = patrolrez.judge(case, _log(layout, "Server.log"), _log(layout, "DungeonClear.log"), record,
                              run=entry["run"], world_gone=gone, ours=ours and ours[0], since=ours and ours[1])
    if "refused" in note:
        got = replace(got, detail=f"{note['refused']}; {got.detail}")
    entry["result"] = asdict(got)
    if case == READ_BACK and got.verdict == "pass":
        sessions.live["pause_s"] = SCENARIO_S
    sets._save(out, state)
    log(f"{case}: {got.verdict} ({got.detail})")
    if ended:
        raise ended
    if got.ask:
        raise ForAPerson(_look(case, got.detail))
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
        attempts = _attempts(layout, out, state)
        settled = {case for case, v in _verdicts(earlier + attempts).items() if v["verdict"] != "no data"}
        if (case := next((c for c in cases if c not in settled), None)) is None:
            return None
        for name in (case,) if sessions.shown() else (case, READ_BACK):
            if why := _enough(name, unsaid + attempts):
                raise ForAPerson(why)
        if sessions.live is None:
            sessions.begin(READ_BACK)
            if why := sessions.boot():
                return why
        _attempt(layout, out, state, sessions, case if sessions.shown() else READ_BACK, log)
        if why := presence.owner_offline(layout, log, label=NAME):
            return why


def _end(sessions, report: dict) -> None:
    """Stop the session's world, if there is one. One that is gone by now was not the runner's doing: Ctrl+C never takes
    it along, and an unreadable file of the guard's says nothing of it."""
    try:
        try:
            if sessions.up and not world.running(sessions.layout):
                sessions.note_end(sessions.at_its_end())
        finally:
            sessions.end(sessions.at_its_end)
    except Exception as error:  # the report is always written
        report["shutdown_error"] = f"{type(error).__name__}: {world.ra_error_text(error)}"


def run(layout, only=None, go_on: str | None = None, log=print) -> dict:
    cases = [case for case in CASES if not only or case in only]
    checked = sets.check(layout, TABLE)  # refuses a file with another pause limit than 60, too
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
                  not_run=[], raised=[], self_res_used=0, read_backs=[], paused=None, ok=False)
    sessions, stopped = Sessions(layout, out, state, NAME, log), None
    try:
        report["paused"] = _cases(layout, out, state, sessions, cases, before, unsaid, log)
        if sessions.up and not world.running(layout):  # a pause is no answer to that
            sessions.gone("after {}")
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
        try:
            attempts = _attempts(layout, out, state)
            if unread := _unread(attempts):  # one that was cut off, so nobody has stopped for it yet
                stopped = "; ".join(filter(None, [stopped, *unread]))
                report["error"] = "; ".join(filter(None, [report.get("error"), *unread]))
            report["read_backs"] = [a for a in attempts if a["case"] == READ_BACK]
            report["attempts"] = [a for a in attempts if a["case"] != READ_BACK]
            report["cases"] = _verdicts(before + report["attempts"])
            report["not_run"] = [case for case in CASES if case not in report["cases"]]
            report["raised"] = _raised(before + report["attempts"])
            report["self_res_used"] = _used(layout, [*(folder["folder"] for folder in earlier), out.name])
        except sets.VoidsUnread as error:
            report["void_error"] = str(error)
        state["stopped"] = stopped
        sets._save(out, state)
        report["ok"] = (not any(key in report for key in ERRORS) and bool(report["raised"])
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
    if report["raised"]:
        lines.append(f"  a raise from outside in {', '.join(report['raised'])}")
    elif all(report["cases"].get(case, {}).get("verdict") == "pass" for case in BY_RAISE):
        lines.append(f"  no raise from outside in {', '.join(BY_RAISE[:-1])} and {BY_RAISE[-1]}, so nothing is known of "
                     "dungeon-clear 0047: the PM decides")
    lines.append(f"  {report['self_res_used'] or 'no'} line{'s' * bool(report['self_res_used'])} of a used self-res in "
                 "this build")
    lines += ["  this session:", *rows(report["read_backs"]), *rows(report["attempts"])]
    for folder in report["earlier"]:
        lines += [f"  {folder['folder']}" + (f", stopped: {folder['stopped']}" if folder["stopped"] else "") + ":",
                  *(f"    {end}" for end in folder["ends"]), *rows(folder["attempts"])]
        if not folder["same"]:
            lines.append(f"    other {', '.join(folder['differs'])} than now, so its passes don't count")
    if report["go_on"]:
        lines.append(f"  went on after a stop, because: {report['go_on']}")
    lines += [f"  {key}: {report[key]}" for key in ("paused", *ERRORS) if report.get(key)]
    return "\n".join(lines) + "\n"
