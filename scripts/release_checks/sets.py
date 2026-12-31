"""The sets of a judged dungeon: their report asked against itself, the repository, the judge's own code and the folders
of their data, and every other run of the build's sets.

What the machine's guard held, what the stimuli's lines say and which seeds and gates whole sets have is asked of the
judge's own commit, taken out of the repository into a folder of its own: never of this checkout's copy, which may be
older or newer."""
from __future__ import annotations

from functools import partial
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time

from . import worlds
from .approvals import Files, Found, Need, Needs, Refused
from .strand import COMMIT, HASH, REVISIONS

MAIN = "refs/remotes/origin/main"
GOOD_GATES = ("pass", "report")
# Each of these in a report says that something went wrong, whatever `ok` says beside it.
WRONG = ("partial", "error", "shutdown_error", "settle_error", "judge_error", "stopped_early", "void_cap")
# Runs in the judge's own code: argv is its dojo/, the repository, the sets' folder and the table's key.
ASK = r'''
import importlib, json, sys
from pathlib import Path
from types import SimpleNamespace
dojo, repo, run, key = sys.argv[1:]
sys.path.insert(0, dojo)
from leeroy_dojo.realm import basis, sets
run, basis.TREE = Path(run), Path(repo)
report, state = (json.loads((run / f"{name}.json").read_text(encoding="utf-8")) for name in ("report", "state"))
source, table, layout = report["source"], sets.TABLES[key], SimpleNamespace(data=run.parent.parent)
def ask(what, *args):
    try:
        return dict(said=what(*args))
    except Exception as error:
        return dict(error=f"{type(error).__name__}: {error}")
def last():
    found = sets.stim_report(layout, table, source)
    return found and found["stimuli_report"]
def unplayed():
    done = {(played["set"], played["seed"]) for played in state["runs"]}
    return [f"{spec.name} {seed}" for spec in table.specs for seed in spec.seeds() if (spec.name, seed) not in done]
folders = [run, *sorted(run.parent.glob(f"*-{key}-stim-*"))]
print(json.dumps(dict(voids={folder.name: ask(sets.voids, folder) for folder in folders}, last=ask(last),
                      unplayed=ask(unplayed),
                      gates=ask(lambda: list(importlib.import_module(f"leeroy_dojo.realm.{key}").ORDER)),
                      merges=ask(basis.merges, source["revisions"]["source"], source["judge"]),
                      attempts=ask(sets.attempts, layout, table, run, source),
                      **{name: ask(getattr(sets, name), layout, table, source)
                         for name in ("failing", "uncleared", "rows_unknown")})))
'''


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _on_main_line(repo: Path, commit: str) -> bool:
    """Whether it was main itself once, not only a commit of a branch that was merged."""
    return commit in _git(repo, "rev-list", "--first-parent", MAIN).stdout.decode("ascii", "replace").split()


def ask(repo: Path, commit: str, run: Path, key: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="leeroy-release-judge-") as temporary:
        packed = _git(repo, "archive", "--format=tar", commit, "dojo/leeroy_dojo")
        if packed.returncode:
            raise Refused([f"judge: {commit[:8]} has no dojo/ to ask"])
        with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as tar:
            tar.extractall(temporary, filter="data")
        done = subprocess.run([sys.executable, "-I", "-B", "-c", ASK, str(Path(temporary) / "dojo"), str(repo),
                               str(run), key], stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
    if done.returncode:
        why = (done.stderr.strip().splitlines() or ["no word"])[-1]
        raise Refused([f"judge: {commit[:8]} could not be asked: {why}"])
    return json.loads(done.stdout)


def _plain(report: dict, run: Path) -> list[str]:
    """What the report says of itself. A field that is missing refuses as a wrong one does."""
    wanted = dict(ok=True, format=1, left={}, paused=None, void_error=None, stopped=True)
    bad = [f"{name}: {report.get(name, 'missing')!r}, not {value!r}" for name, value in wanted.items()
           if name not in report or type(report[name]) is not type(value) or report[name] != value]
    bad += [f"{name}: {report[name]!r}" for name in WRONG if name in report]
    bad += [f"{name}: missing or no list" for name in ("voids", "gates", "merges", "rows_unknown", "attempts")
            if not isinstance(report.get(name), list)]
    bad += [f"{name}: missing or empty" for name, kind in (("rows", dict), ("overlay", str), ("mode", str))
            if not isinstance(report.get(name), kind) or not report[name]]
    if re.split(r"[\\/]", str(report.get("out")))[-1] != run.name:
        bad.append(f"out: it was written for {report.get('out')}")
    gates = report["gates"] if isinstance(report.get("gates"), list) else []
    bad += [f"gates: {gate.get('name')} {gate.get('verdict')}" for gate in gates
            if gate.get("verdict") not in GOOD_GATES]
    if "world_ended" in report:  # the judge writes it only if a world ended
        ends = report["world_ended"] if isinstance(report["world_ended"], list) else []
        bad += ["world_ended: there, and it names none"] * (not ends)
        bad += [f"world_ended: no reason for the one {end.get('when')}" for end in ends
                if not str(end.get("reason") or "").strip()]
    return bad


def _commits(repo: Path, report: dict, build: str) -> tuple[str | None, list[str]]:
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
    if _git(repo, "merge-base", "--is-ancestor", build, judge).returncode:
        return None, [*bad, f"judge: {judge[:8]} does not follow the build"]
    return judge, bad


def _said(report: dict, run: Path, said: dict) -> list[str]:
    """What the judge's own code says of the sets, of their folder and of every stimulus run beside it. What it can't
    say refuses."""
    asked = [*said["voids"].items(), *((name, found) for name, found in said.items() if name != "voids")]
    bad = [f"judge, {name}: {found['error']}" for name, found in asked if "error" in found]
    names = [gate.get("name") for gate in report["gates"]]
    if names != (whole := said["gates"].get("said")):
        bad.append(f"gates: {' '.join(map(str, names)) or 'none'}, and a whole judgment has {' '.join(whole or [])}")
    if left := said["unplayed"].get("said"):
        bad.append(f"state.json: never played {', '.join(left)}")
    used, listed = report.get("stimuli_report"), {void.get("plan") for void in report["voids"]}
    bad += [f"held by the guard and not in the report's voids: {plan}"
            for plan in said["voids"][run.name].get("said") or {} if plan not in listed]
    if said["voids"].get(used, {}).get("said"):
        bad.append(f"stimuli_report: the guard held {used}")
    if used is None or said["last"].get("said") != used:
        bad.append(f"stimuli_report: {used}, but the build's last run is {said['last'].get('said') or 'none'}")
    known = {(of["folder"], void["plan"]) for of in report["attempts"] for void in of.get("voids", [])}
    bad += [f"attempts: the guard held {void['plan']} in {of['folder']}, and the report doesn't say so"
            for of in said["attempts"].get("said") or [] if of["folder"] != used
            for void in of.get("voids", []) if (of["folder"], void["plan"]) not in known]
    bad += [f"failing stimulus line, {gate} in {folder}: {detail}"
            for gate, by in (said["failing"].get("said") or {}).items() for folder, detail in by.items()]
    return bad + [f"lines nobody could read and no person cleared, in {folder}"
                  for folder in said["uncleared"].get("said") or {}]


def _signable(report: dict, said: dict) -> tuple[list[str], Needs]:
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
    return bad, needs | {("rows_unknown", folder): Need(
        "what shows the rows that this stimulus run ran on", proves=lambda path, data: None) for folder in unknown}


def _own_worlds(state: dict, found: list[worlds.World]) -> tuple[list[worlds.World], list[str]]:
    """The world that each session of the sets started itself, and the sessions without an output of one."""
    starts = [_stamp(session) for session in state["sessions"]] + ["9"]
    own, bad = [], []
    for session, start, end in zip(state["sessions"], starts, starts[1:]):
        if (first := next((world for world in found if start <= world.began < end), None)) is not None:
            own.append(first)
        elif session.get("booted") is not False:
            bad.append(f"{session['name']}: no output of its world is there")
    return own, bad


def _stamp(session: dict) -> str:
    return time.strftime(worlds.STAMP, time.localtime(int(session["started_at"])))


def _kept(sessions: dict[str, dict]) -> dict[str, str | None]:
    return {f"{name}/Server.log": logs.get("Server.log") for name, logs in sessions.items()}


def _sets_worlds(files: Files, run: Path, report: dict, state: dict) -> tuple[list[str], Needs]:
    """How the worlds of the sets ended, and what the machine's guard has to say of them: a file of it that isn't there
    proves nothing, also not that it watched."""
    folder = worlds.logs(report)
    found = worlds.of(files, run, folder, [_stamp(session) for session in state["sessions"]])
    own, bad = _own_worlds(state, found)
    logs, gone = worlds.kept(files, run, _kept({session["name"]: session.get("native_logs") or {} for session
                                                in state["sessions"] if session.get("booted") is not False}))
    against, needs = worlds.ended(found + logs, run)
    watch = Need("the guard's `covered` for every world of the sets, from its start to its end",
                 proves=partial(worlds.unwatched, own, folder.parent.name))
    if not own:
        bad.append("sessions: none had a world")
    return bad + gone + against, needs | {("guard",): watch}


def _stimuli_worlds(files: Files, run: Path, key: str, build: str, used: str, realm: Path) -> tuple[list[str], Needs]:
    """How the worlds of every stimulus run of the build ended. The one that decided kept each one's log as well."""
    bad, needs = [], {}
    for folder in sorted(run.parent.glob(f"*-{key}-stim-*")):
        report, progress = (_read(files, folder / f"{name}.json") for name in ("report", "progress"))
        if _of_another(build, report, progress) and folder.name != used:
            continue
        found, gone = worlds.of(files, folder, realm), []
        if folder.name == used and report is not None:
            sessions = report.get("native_logs") or {}
            logs, gone = worlds.kept(files, folder, _kept(sessions))
            if report.get("ok") is not True:
                gone.append(f"stimuli_report: {used} did not pass")
            if not sessions or len(found) < len(sessions):
                gone.append(f"{used}: {len(found)} outputs of its worlds for {len(sessions)} sessions")
            found += logs
        against, wants = worlds.ended(found, folder)
        bad += gone + against
        needs |= wants
    return bad, needs


def _read(files: Files, path: Path) -> dict | None:
    try:
        said = files.json(path)
    except (OSError, ValueError):
        return None
    return said if isinstance(said, dict) else None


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


def _other_runs(files: Files, run: Path, key: str, build: str, realm: Path) -> Found:
    """Every other run of these sets on the build's source commit, before and after this one: one that didn't pass needs
    a line that names its failed bars and says why it was no measurement, and none of them may hide a crash."""
    bad, needs, rests = [], {}, []
    for folder in sorted(run.parent.glob(f"*-{key}-sets-*")):
        report, state = (_read(files, folder / f"{name}.json") for name in ("report", "state"))
        if folder.name == run.name or _of_another(build, report, state):
            continue
        digest = files.sha(folder / "report.json") if (folder / "report.json").exists() else "none"
        try:
            if {_commit_of(report), _commit_of(state)} != {build}:
                raise ValueError("no report and state of one build")
            why, bars = _plain(report, folder), [
                gate["name"] for gate in report.get("gates") or [] if gate["verdict"] not in (*GOOD_GATES, "partial")]
            starts = [_stamp(session) for session in state["sessions"]]
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            why, bars, starts = [f"it can't be read: {error}"], ["unread"], []
        if why:
            needs["set_run", folder.name, digest, ",".join(bars) or "none"] = Need("; ".join(why))
        rests.append(f"sets {folder.name} {digest} {'did not pass' if why else 'passed too'}")
        against, wants = worlds.ended(worlds.of(files, folder, realm, starts), folder)
        bad += against
        needs |= wants
    return Found(bad, needs, rests)


def check(files: Files, repo: Path, run: Path, report: dict, build: str, dungeon: str) -> Found:
    """Whether the sets in `run` are a whole pass of `dungeon` on `build`."""
    found = Found([], {}, [])
    try:
        found.bad.extend(_plain(report, run))
        if report.get("kind") != f"dojo-{dungeon}-sets" or not re.fullmatch(
                rf"\d{{8}}_\d{{6}}-{re.escape(dungeon)}-sets-\w+", run.name):
            raise Refused([f"dungeon: {dungeon} was asked for, and {run.name} is of the kind {report.get('kind')}"])
        judge, wrong = _commits(repo, report, build)
        found.bad.extend(wrong)
        if (state := _read(files, run / "state.json")) is None or state.get("source") != report.get("source"):
            raise Refused(["state.json: missing, unreadable or of another build"])
        if judge is not None:
            _look(files, repo, run, report, state, build, dungeon, judge, found)
    except Refused as error:
        found.bad.extend(error.reasons)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        found.bad.append(f"report.json: an entry of it can't be read ({type(error).__name__}: {error})")
    return found


def _look(files: Files, repo: Path, run: Path, report: dict, state: dict, build: str, dungeon: str, judge: str,
          found: Found) -> None:
    """What the judge's own code and the folders of the runs say, into `found`."""
    said = ask(repo, judge, run, dungeon)
    found.bad.extend(_said(report, run, said))
    used, realm = report["stimuli_report"], worlds.logs(report)
    others = _other_runs(files, run, dungeon, build, realm)
    for bad, needs in (_signable(report, said), _sets_worlds(files, run, report, state),
                       _stimuli_worlds(files, run, dungeon, build, used, realm), others[:2]):
        found.bad.extend(bad)
        found.needs.update(needs)
    found.rests.append(f"{dungeon}: build {build}, judged by {judge}, overlay {report['overlay']}, "
                       f"mode {report['mode']}")
    found.rests.append(f"sets {run.name} {files.sha(run / 'report.json')} passed")
    if (stimuli := run.parent / used / "report.json").is_file():
        found.rests.append(f"stimuli {used} {files.sha(stimuli)} passed")
    found.rests.extend(others.rests)
