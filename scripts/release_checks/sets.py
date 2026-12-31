"""The sets of a judged dungeon: their report asked against itself, the state beside it, the repository, the judge's own
code and the folders of their data, and every other run of the build's sets and stimuli.

The judge's own code judges the folder again, and says what the machine's guard held, what the stimuli's lines say and
which runs the build had. It is never this checkout's copy (`judge`).

What this can't know: sets of the same build in the data folder of another realm, and a run whose folder was gone
before the sets were judged."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import NamedTuple

from . import judge, worlds
from .approvals import Files, Found, Need, Needs, Refused, Twice
from .judge import COMMIT, HASH, git
from .strand import REVISIONS

MAIN = "refs/remotes/origin/main"
GOOD_GATES = ("pass", "report")
# Each of these in a report says that something went wrong, whatever `ok` says beside it, and so does any error.
WRONG = ("partial", "stopped_early", "void_cap")
# What a report takes over from the state beside it.
SAME = ("kind", "format", "sql", "overlay", "mode", "rows", "partial", "stopped_early", "world_ended")
# What the judge's own code reads of a run, with a reader that takes the last of two keys.
READ = ("report.json", "progress.json", "state.json", "guard-void.json", "guard-notes.json", "cleared.json")
UNREAD = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)
# Runs in the judge's own code: argv is its dojo/, the repository, the sets' folder and the table's key.
ASK = r'''
import copy, json
from pathlib import Path
from types import SimpleNamespace
from leeroy_dojo.realm import basis, ids, sets
repo, run, key = sys.argv[2:]
run, basis.TREE = Path(run), Path(repo)
def read(folder, name="report"):
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
report, state = read(run), read(run, "state")
source, table, layout = report["source"], sets.TABLES[key], SimpleNamespace(data=run.parent.parent)
def last():
    found = sets.stim_report(layout, table, source)
    return found and found["stimuli_report"]
def unplayed():
    done = {(played["set"], played["seed"]) for played in state["runs"]}
    return [f"{spec.name} {seed}" for spec in table.specs for seed in spec.seeds() if (spec.name, seed) not in done]
def again():
    sets._save = lambda *_: None  # it would keep which stimuli it used
    paths, layers = sets._paths(layout, table)
    if ids.fingerprints(paths + layers) != state["sql"]:
        raise ValueError("the rows' files are not those that the sets were played on")
    named = []
    if shown := report.get("shown_by"):  # the runs that showed the judge that a counter counts
        lines, now = table.shown_by([run.parent / of["folder"] for of in shown], source)
        if json.loads(json.dumps(now)) != shown:
            raise ValueError("the runs in shown_by don't show what the report says")
        named = [lines]
    said = sets.judge(layout, table, run, copy.deepcopy(state), ids.load_ids(paths, layers=layers),
                      dict(void_error=None), *named)
    return [[gate["name"], gate["verdict"]] for gate in said["gates"]]
def rows(folder):
    of = read(folder)
    return basis.digest(of["rows"]) == of["source"]["rows_sha256"]
folders = [run, *sorted(run.parent.glob(f"*-{key}-stim-*"))]
print(json.dumps(dict(voids={folder.name: ask(sets.voids, folder) for folder in folders}, last=ask(last),
                      unplayed=ask(unplayed), again=ask(again), rows=ask(rows, run),
                      shown=ask(lambda: sets.shown_text(report) if report.get("shown_by") else []),
                      stimuli_rows=ask(rows, run.parent / str(report["stimuli_report"])),
                      merges=ask(basis.merges, source["revisions"]["source"], source["judge"]),
                      attempts=ask(sets.attempts, layout, table, run, source),
                      **{name: ask(getattr(sets, name), layout, table, source)
                         for name in ("failing", "uncleared", "rows_unknown")})))
'''


class Session(NamedTuple):
    name: str
    start: datetime
    booted: bool
    logs: dict[str, str]  # what it kept of its world, each with its hash


def ask(repo: Path, commit: str, run: Path, key: str) -> dict:
    return judge.ask(repo, commit, ASK, repo, run, key)


def _on_main_line(repo: Path, commit: str) -> bool:
    """Whether it was main itself once, not only a commit of a branch that was merged."""
    return commit in git(repo, "rev-list", "--first-parent", MAIN).stdout.decode("ascii", "replace").split()


def _text(said) -> str:
    return " ".join(str(said).split())


def _itself(report: dict, run: Path, good: tuple[str, ...], **wanted) -> list[str]:
    """What a run's report says against itself. A field that is missing refuses as a wrong one does."""
    bad = [f"{name}: {report.get(name, 'missing')!r}, not {value!r}" for name, value in wanted.items()
           if name not in report or type(report[name]) is not type(value) or report[name] != value]
    bad += [f"{name}: {report[name]!r}" for name in report
            if name in WRONG or "error" in name and name != "void_error"]
    if not isinstance(preflight := report.get("preflight"), dict) or preflight.get("ok") is not True:
        bad.append(f"preflight: {'it was not ok' if preflight else 'missing'}")
    if re.split(r"[\\/]", str(report.get("out")))[-1] != run.name:
        bad.append(f"out: it was written for {report.get('out')}")
    gates = report["gates"] if isinstance(report.get("gates"), list) else []
    return bad + [f"gates: {gate.get('name')} {gate.get('verdict')}" for gate in gates
                  if gate.get("verdict") not in good]


def _plain(report: dict, run: Path) -> list[str]:
    """What the report of sets says of itself."""
    bad = _itself(report, run, GOOD_GATES, ok=True, format=1, left={}, paused=None, void_error=None, stopped=True)
    bad += [f"{name}: missing or no list" for name in ("voids", "gates", "merges", "rows_unknown", "attempts")
            if not isinstance(report.get(name), list)]
    bad += [f"{name}: missing or empty" for name, kind in (("rows", dict), ("overlay", str), ("mode", str))
            if not isinstance(report.get(name), kind) or not report[name]]
    if not {"stopped", "preflight", "sessions"} & set(report):
        bad.append("stopped, preflight, sessions: missing, as after a `realm sets --judge` that could not take them "
                   "over; only `--resume` writes how the run ended")
    if "world_ended" in report:  # the judge writes it only if a world ended
        ends = report["world_ended"] if isinstance(report["world_ended"], list) else []
        bad += ["world_ended: there, and it names none"] * (not ends)
        bad += [f"world_ended: no reason for the one {end.get('when')}" for end in ends
                if not str(end.get("reason") or "").strip()]
    return bad


def _unlike(report: dict, state: dict) -> list[str]:
    """What the state beside a report says otherwise, or has open."""
    bad = [f"state.json: it doesn't say the same {name} as the report" for name in SAME
           if report.get(name) != state.get(name)]
    if type(report.get("sessions")) is not int or report["sessions"] != len(state["sessions"]):
        bad.append(f"sessions: {report.get('sessions', 'missing')}, and state.json has {len(state['sessions'])}")
    if state.get("inflight") or any("pending" in played for played in state["runs"]):
        bad.append("state.json: a run of it was never settled")
    return bad


def commits(repo: Path, report: dict, build: str) -> tuple[str | None, list[str]]:
    """The judge's commit, or None, and what is wrong with it or with the build."""
    source = report.get("source") if isinstance(report.get("source"), dict) else {}
    revisions, bad = source.get("revisions") or {}, []
    if not source:
        bad.append("source: missing")
    if revisions.get("source") != build:
        bad.append(f"build: the report's source is {revisions.get('source')}, not {build}")
    bad += [f"{name}: {revisions.get(name)} is no clean commit" for name in sorted(REVISIONS)
            if not COMMIT.fullmatch(str(revisions.get(name)))]
    if not HASH.fullmatch(str(source.get("worldserver_sha256"))):
        bad.append("source: no hash of its worldserver")
    if not _on_main_line(repo, build):
        bad.append(f"build: {build[:8]} is not on origin/main's first-parent line")
    judge = source.get("judge")
    if judge is None or judge != report.get("judged_by") or not COMMIT.fullmatch(str(judge)):
        return None, [*bad, f"judge: source names {judge}, judged_by {report.get('judged_by')}"]
    if not _on_main_line(repo, judge):
        return None, [*bad, f"judge: {judge[:8]} is not on origin/main's first-parent line"]
    if git(repo, "merge-base", "--is-ancestor", build, judge).returncode:
        return None, [*bad, f"judge: {judge[:8]} does not follow the build"]
    return judge, bad


def _judged_again(report: dict, now: list) -> list[str]:
    was = [[gate.get("name"), gate.get("verdict")] for gate in report["gates"]]
    if [name for name, _ in was] != [name for name, _ in now]:
        return [f"gates: {' '.join(str(name) for name, _ in was) or 'none'}, and the folder judged again has "
                f"{' '.join(name for name, _ in now)}"]
    return [f"gates: {name} {verdict}, and the folder judged again gives {name} {then}"
            for (name, verdict), (_, then) in zip(was, now) if verdict != then]


def _said(report: dict, run: Path, said: dict) -> list[str]:
    """What the judge's own code says of the sets, of their folder and of every stimulus run beside it. What it can't
    say refuses."""
    asked = [*said["voids"].items(), *((name, found) for name, found in said.items() if name != "voids")]
    bad = [f"judge, {name}: {found['error']}" for name, found in asked if "error" in found]
    if "said" in said["again"]:
        bad += _judged_again(report, said["again"]["said"])
    if said["rows"].get("said") is False:
        bad.append("rows: not those that the source was hashed from")
    if left := said["unplayed"].get("said"):
        bad.append(f"state.json: never played {', '.join(left)}")
    used, listed = report.get("stimuli_report"), {void.get("plan") for void in report["voids"]}
    bad += [f"held by the guard and not in the report's voids: {plan}"
            for plan in said["voids"][run.name].get("said") or {} if plan not in listed]
    if listed and not (run / "guard-void.json").is_file():
        bad.append("voids: the report lists some, and there is no guard-void.json")
    if said["voids"].get(used, {}).get("said"):
        bad.append(f"stimuli_report: the guard held {used}")
    if used is None or said["last"].get("said") != used:
        bad.append(f"stimuli_report: {used}, but the build's last run is {said['last'].get('said') or 'none'}")
    known = {(of["folder"], void["plan"]) for of in report["attempts"] for void in of.get("voids", [])}
    there = {of["folder"]: of for of in said["attempts"].get("said") or []}
    bad += [f"attempts: the guard held {void['plan']} in {folder}, and the report doesn't say so"
            for folder, of in there.items() if folder != used
            for void in of.get("voids", []) if (folder, void["plan"]) not in known]
    bad += [f"attempts: the report lists {of['folder']}, and it isn't there" for of in report["attempts"]
            if "said" in said["attempts"] and of["folder"] not in there]
    bad += [f"failing stimulus line, {gate} in {folder}: {detail}"
            for gate, by in (said["failing"].get("said") or {}).items() for folder, detail in by.items()]
    return bad + [f"lines nobody could read and no person cleared, in {folder}"
                  for folder in said["uncleared"].get("said") or {}]


def _signable(report: dict, said: dict) -> Found:
    """The merges between the build and its judge and the stimulus runs on unknown rows, each for a person to decide:
    what the report lists and what is found when both are worked out again."""
    listed = {merge["commit"]: str(merge["number"] or "none") for merge in report["merges"]}
    if not all(COMMIT.fullmatch(commit) for commit in listed):
        raise ValueError("a merge without its commit")
    again, bad = said["merges"].get("said"), []
    if again is None:
        bad.append("merges: nobody can tell what was merged between the build and its judge")
    found = {merge["commit"]: str(merge["number"] or "none") for merge in again or []}
    bad += [f"merges: {number} {commit} is {'not in the report' if commit in found else 'none of them'}"
            for commit, number in (listed | found).items() if (commit in listed) != (commit in found)]
    needs = {("merges", number, commit): Need("a native change that the build lacks and its judge may expect")
             for commit, number in (listed | found).items()}
    unknown = dict.fromkeys([*report["rows_unknown"], *(said["rows_unknown"].get("said") or [])])
    return Found(bad, needs | {("rows_unknown", folder): Need(
        "what shows the rows that this stimulus run ran on", proves=lambda path, data: None) for folder in unknown}, [])


def _sessions(state: dict) -> list[Session]:
    return [Session(str(session["name"]), datetime.fromtimestamp(int(session["started_at"])),
                    session.get("booted") is not False, dict(session.get("native_logs") or {}))
            for session in state["sessions"]]


def _logs(files: Files, run: Path, sessions: dict[str, dict], decides: bool) -> tuple[list[worlds.World], list[str]]:
    """Every Server.log in a run's folder, each as it was kept, and what is missing or changed. A run that decides kept
    one of every session. Another one may have been killed before it did."""
    named = {f"{name}/Server.log": logs.get("Server.log") for name, logs in sessions.items()
             if decides or logs.get("Server.log")}
    there = [f"{path.parent.name}/{path.name}" for path in sorted(run.glob("*/Server.log"))]
    return worlds.kept(files, run, named | {name: files.sha(run / name) for name in there if name not in named})


def _sets_worlds(files: Files, run: Path, realm: Path, sessions: list[Session],
                 decides: bool) -> tuple[list[worlds.World], list[str], Needs]:
    """The world that each session of these sets started itself, what stands against all their worlds, and what those
    need."""
    starts = [f"{session.start:{worlds.STAMP}}" for session in sessions]
    found, own, bad = worlds.of(files, run, realm, starts), [], []
    for session, until in zip(sessions, [*starts[1:], "9"]):
        if (world := worlds.first(found, session.start, until)) is not None:
            own.append(world)
        elif session.booted:
            bad.append(f"{run.name}: {session.name}: no output of its world is there")
    logs, gone = _logs(files, run, {session.name: session.logs for session in sessions if session.booted}, decides)
    if not bad and len(found) < len(logs):
        bad.append(f"{run.name}: {len(found)} outputs of its worlds for {len(logs)} sessions")
    against, needs = worlds.ended(found + logs, run)
    return own, bad + gone + against, needs


def _realm(report: dict | None, realm: Path) -> Path:
    """The logs folder of the realm that a run's own report names. One that names none may be the sets' own."""
    return worlds.logs(report) if (report or {}).get("preflight") else realm


def _deciding(report: dict | None, folder: Path, key: str, said: dict) -> list[str]:
    """What stands against the stimulus run that the passes rest on."""
    if report is None:
        return ["its report can't be read"]
    bad = _itself(report, folder, ("pass",), kind=f"dojo-{key}-stim", format=1, ok=True, stopped=True)
    if not report.get("gates"):
        bad.append("gates: none")
    if said["stimuli_rows"].get("said") is not True:
        bad.append("rows: not those that its source was hashed from")
    return bad


def _stimuli(files: Files, run: Path, key: str, build: str, used: str, realm: Path,
             said: dict) -> tuple[list[worlds.World], Found]:
    """Every stimulus run of the build and how its worlds ended, and the worlds of the one that the passes rest on."""
    watched, found = [], Found([], {}, [])
    for folder in sorted(run.parent.glob(f"*-{key}-stim-*")):
        report, progress = (_read(files, folder / f"{name}.json") for name in ("report", "progress"))
        decides = folder.name == used
        if _of_another(build, report, progress) and not decides:
            found.rests.extend(_half_read(folder, report=report, progress=progress))
            continue
        if folder.name[:15] > run.name[:15]:
            found.bad.append(f"{folder.name}: a stimulus run after the sets had begun; it takes them their ground "
                             "(gate rule F)")
        if decides:
            found.bad.extend(f"{used}: {why}" for why in _deciding(report, folder, key, said))
        if (path := folder / "report.json").is_file():
            passed = "passed" if report and report.get("ok") is True else "did not pass"
            found.rests.append(f"stimuli {folder.name} {files.sha(path)} {'' if decides else 'older, '}{passed}")
            written = f"{datetime.fromtimestamp(path.stat().st_mtime):{worlds.STAMP}}"
        else:
            found.rests.append(f"stimuli {folder.name} none older, without a report")
            written = "9"
        if (cleared := _read(files, folder / "cleared.json")) is not None:
            found.rests.append(f"cleared {folder.name}: {_text(cleared.get('reason'))} ({_text(cleared.get('by'))})")
        elif (folder / "cleared.json").exists():
            found.bad.append(f"{folder.name}: its cleared.json can't be read")
        try:
            sessions = (report or progress or {}).get("native_logs") or {}
            its = worlds.of(files, folder, _realm(report or progress, realm))
            mine = [world for world in its if world.began <= written]
            logs, gone = _logs(files, folder, sessions, decides)
        except UNREAD as error:
            found.bad.append(f"{folder.name}: its worlds can't be read ({type(error).__name__}: {error})")
            continue
        count = len(sessions) if decides else max(len(sessions), len(logs))
        if len(mine) < count or decides and not count:
            found.bad.append(f"{folder.name}: {len(mine)} outputs of its worlds for {count} sessions")
        watched += mine if decides else []
        against, needs = worlds.ended(its + logs, folder)
        found.bad.extend(gone + against)
        found.needs.update(needs)
    return watched, found


def _read(files: Files, path: Path) -> dict | None:
    try:
        said = files.json(path)
    except (OSError, ValueError):
        return None
    return said if isinstance(said, dict) else None


def _twice(files: Files, run: Path, key: str) -> list[str]:
    """The files with a key that is there twice among those that the judge's own code reads. Each is hashed here, or
    noted as missing, before that code is asked."""
    bad = []
    for folder in sorted({run, *run.parent.glob(f"*-{key}-stim-*"), *run.parent.glob(f"*-{key}-sets-*")}):
        for name in READ:
            try:
                files.json(folder / name)
            except Twice as error:
                bad.append(f"{folder.name}/{name}: {error}")
            except (OSError, ValueError):
                continue  # the judge says what it can't read
    return bad


def _commit_of(record: dict | None) -> str | None:
    """The source commit that a run's record names, if it does."""
    try:
        commit = record["source"]["revisions"]["source"]
    except (KeyError, TypeError):
        return None
    return commit if COMMIT.fullmatch(str(commit)) else None


def _of_another(build: str, *records: dict | None) -> bool:
    """Whether the records that can be read of a run each name another source commit. A run without one may be this
    build's."""
    named = {_commit_of(record) for record in records if record is not None}
    return bool(named) and None not in named and build not in named


def _half_read(folder: Path, **records: dict | None) -> list[str]:
    """What a yes says of another build's run if one of its records can't be read: the other alone says whose it is."""
    return [f"{folder.name} is another build's, and its {name}.json can't be read" for name, record in records.items()
            if record is None and (folder / f"{name}.json").exists()]


def _earlier_reports(files: Files, folder: Path) -> list[str]:
    """The reports that a later judgment put aside, for a yes to name."""
    found = []
    for path in sorted(folder.glob("report.*.json")):
        report = _read(files, path)
        try:
            lost = [f"{gate['name']} {gate['verdict']}" for gate in report.get("gates") or []
                    if gate["verdict"] not in GOOD_GATES]
            what = ", ".join(lost) or ("passed" if report.get("ok") is True else "did not pass")
        except (AttributeError, KeyError, TypeError):
            what = "can't be read"
        found.append(f"earlier report {folder.name}/{path.name} {files.sha(path)} {what}")
    return found


def _other_runs(files: Files, run: Path, key: str, build: str, realm: Path) -> Found:
    """Every other run of these sets on the build's source commit, before and after this one: one that didn't pass needs
    a line that names its failed bars and says why it was no measurement, and none of them may hide a crash."""
    found = Found([], {}, [])
    for folder in sorted(run.parent.glob(f"*-{key}-sets-*")):
        report, state = (_read(files, folder / f"{name}.json") for name in ("report", "state"))
        if folder.name == run.name:
            continue
        if _of_another(build, report, state):
            found.rests.extend(_half_read(folder, report=report, state=state))
            continue
        digest = files.sha(folder / "report.json") if (folder / "report.json").exists() else "none"
        sessions = []
        try:
            if {_commit_of(report), _commit_of(state)} != {build}:
                raise ValueError("no report and state of one build")
            why, bars = _plain(report, folder) + _unlike(report, state), [
                gate["name"] for gate in report.get("gates") or [] if gate["verdict"] not in (*GOOD_GATES, "partial")]
            sessions = _sessions(state)
        except UNREAD as error:
            why, bars = [f"it can't be read: {error}"], ["unread"]
        if why:
            found.needs["set_run", folder.name, digest, ",".join(bars) or "none"] = Need(
                f"{'; '.join(why)}; signed only if it was no measurement")
        found.rests.append(f"sets {folder.name} {digest} {'did not pass' if why else 'passed too'}")
        found.rests.extend(_earlier_reports(files, folder))
        try:
            _, against, needs = _sets_worlds(files, folder, _realm(report, realm), sessions, decides=False)
        except UNREAD as error:
            found.bad.append(f"{folder.name}: its worlds can't be read ({type(error).__name__}: {error})")
            continue
        found.bad.extend(against)
        found.needs.update(needs)
    return found


def check(files: Files, repo: Path, run: Path, report: dict, build: str, dungeon: str) -> Found:
    """Whether the sets in `run` are a whole pass of `dungeon` on `build`."""
    found = Found([], {("guard",): worlds.watch([])}, [])
    try:
        found.bad.extend(_plain(report, run))
        if report.get("kind") != f"dojo-{dungeon}-sets" or not re.fullmatch(
                rf"\d{{8}}_\d{{6}}-{re.escape(dungeon)}-sets-\w+", run.name):
            raise Refused([f"dungeon: {dungeon} was asked for, and {run.name} is of the kind {report.get('kind')}"])
        judge, wrong = commits(repo, report, build)
        found.bad.extend(wrong)
        if (state := _read(files, run / "state.json")) is None or state.get("source") != report.get("source"):
            raise Refused(["state.json: missing, unreadable or of another build"])
        try:
            sessions, unlike = _sessions(state), _unlike(report, state)
        except UNREAD as error:
            raise Refused([f"state.json: an entry of it can't be read ({type(error).__name__}: {error})"]) from error
        found.bad.extend(unlike)
        if judge is not None:
            _look(files, repo, run, report, sessions, build, dungeon, judge, found)
    except Refused as error:
        found.bad.extend(error.reasons)
    except UNREAD as error:
        found.bad.append(f"report.json: an entry of it can't be read ({type(error).__name__}: {error})")
    return found


def _look(files: Files, repo: Path, run: Path, report: dict, sessions: list[Session], build: str, dungeon: str,
          judge: str, found: Found) -> None:
    """What the judge's own code and the folders of the runs say, into `found`."""
    found.bad.extend(_twice(files, run, dungeon))
    said = ask(repo, judge, run, dungeon)
    found.bad.extend(_said(report, run, said))
    used, realm = report["stimuli_report"], worlds.logs(report)
    own, bad, needs = _sets_worlds(files, run, realm, sessions, decides=True)
    if not own:
        bad.append("sessions: none had a world")
    watched, stimuli = _stimuli(files, run, dungeon, build, used, realm, said)
    named = Found(bad, needs | {("guard",): worlds.watch([*watched, *own])}, [
        f"{dungeon}: build {build}, judged by {judge}, overlay {report['overlay']}, mode {report['mode']}",
        f"sets {run.name} {files.sha(run / 'report.json')} passed",
        *map(_text, said["shown"].get("said") or []),
        *(f"world ended {_text(end['when'])} at {end['at']}: {_text(end['reason'])}"
          for end in report.get("world_ended", [])),
        *(f"held {void.get('set')} {void.get('seed')} {void['plan']}: {_text(void.get('void'))}"
          for void in report["voids"]), *_earlier_reports(files, run)])
    for part in (_signable(report, said), named, stimuli, _other_runs(files, run, dungeon, build, realm)):
        found.bad.extend(part.bad)
        found.needs.update(part.needs)
        found.rests.extend(part.rests)
