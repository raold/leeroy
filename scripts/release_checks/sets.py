"""The sets of a judged dungeon: their report asked against itself, the state beside it, the repository, the judge's own
code and the folders of their data, and every other run of the build's sets and stimuli.

The judge's own code judges the folder again, and says what the machine's guard held, what the stimuli's lines say and
which runs the build had. It is never this checkout's copy (`judge`).

What this can't know: sets of the same build in the data folder of another realm, a run whose folder was gone before the
sets were judged. Whether the server crashed in any other run of the build is asked in stood.py. The rounds and readings
are in beside.py."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import NamedTuple

from . import judge, worlds
from .approvals import Files, Found, Need, Needs, Refused
from .judge import COMMIT, HASH, REVISIONS, commit_of, git

MAIN = "refs/remotes/origin/main"
GOOD_GATES = ("pass", "report")
# Each of these in a report says that something went wrong, whatever `ok` says beside it, and so does any error.
WRONG = ("partial", "stopped_early", "void_cap")
# What a report takes over from the state beside it.
SAME = ("kind", "format", "sql", "overlay", "mode", "rows", "partial", "stopped_early", "world_ended")
# The records of a run that say whose build it was, and those beside them. A later judgment adds a report.<time>.json.
OF_A_BUILD = ("report.json", "state.json", "progress.json")
RECORDS = (*OF_A_BUILD, "guard-void.json", "guard-notes.json", "cleared.json")
# And those of the runs that showed the judge a counter: the report of each kind, and a person's rulings, a list.
OF_SHOWN = ("control-report.json", "rounds-report.json")
RULINGS = "rulings.json"
RESUMED = ("after every `--resume` comes `realm sets --judge <run>`, with a `--shown-by <folder>` for each run that "
           "showed it a counter, from the judge's checkout")
AFTER_BEGUN = "a stimulus run after the sets had begun; it takes them their ground (gate rule F)"
UNREAD = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)
# Runs in the judge's own code: argv is its dojo/, the repository, the sets' folder and the table's key.
ASK = r'''
import copy
from pathlib import Path
from types import SimpleNamespace
from leeroy_dojo.realm import basis, ids, sets
repo, run, key = sys.argv[2:]
run, basis.TREE = Path(run), Path(repo)
def read(folder, name="report"):
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
report, state = read(run), read(run, "state")
source, table, layout = report["source"], sets.TABLES[key], SimpleNamespace(data=run.parent.parent)
def unplayed():
    done = {(played["set"], played["seed"]) for played in state["runs"]}
    return [f"{spec.name} {seed}" for spec in table.specs for seed in spec.seeds() if (spec.name, seed) not in done]
def again():  # from the folders alone: the state keeps a copy of the stimuli's lines, and may count what the guard held
    sets._save = lambda *_: None  # it would keep which stimuli it used
    paths, layers = sets._paths(layout, table)
    if ids.fingerprints(paths + layers) != state["sql"]:
        raise ValueError("the rows' files are not those that the sets were played on")
    fresh = {name: value for name, value in copy.deepcopy(state).items() if name != "judged_with"}
    if held := sets._take_voids(run, fresh):
        raise ValueError(f"the guard held {', '.join(str(one['plan']) for one in held)}, and the state doesn't say so")
    now, named, shown = dict(void_error=None), [], report.get("shown_by", [])
    # The runs that showed the judge that a counter counts. It adds the sets' own stimuli by itself.
    if others := [of["folder"] for of in shown if of["folder"] != report["stimuli_report"]]:
        lines, now["shown_by"] = table.shown_by([run.parent / name for name in others], source)
        named = [lines]
    said = sets.judge(layout, table, run, fresh, ids.load_ids(paths, layers=layers), now, *named)
    if json.loads(json.dumps(said.get("shown_by", []))) != shown:
        raise ValueError("the runs in shown_by don't show what the report says")
    return dict(gates=[[gate["name"], gate["verdict"]] for gate in said["gates"]],
                **{name: said[name] for name in ("crashed", "manual", "boots", "stimuli_report")})
def rows(folder):
    of = read(folder)
    return basis.digest(of["rows"]) == of["source"]["rows_sha256"]
folders = [run, *sorted(run.parent.glob(f"*-{key}-stim-*"))]
answer(voids={folder.name: ask(sets.voids, folder) for folder in folders}, unplayed=ask(unplayed), again=ask(again),
       rows=ask(rows, run), shown=ask(lambda: sets.shown_text(report) if report.get("shown_by") else []),
       stimuli_rows=ask(rows, run.parent / str(report["stimuli_report"])),
       merges=ask(basis.merges, source["revisions"]["source"], source["judge"]),
       attempts=ask(sets.attempts, layout, table, run, source),
       **{name: ask(getattr(sets, name), layout, table, source) for name in ("failing", "uncleared", "rows_unknown")})
'''


class Kept(NamedTuple):
    folder: Path
    records: dict[str, dict]  # by their names; one that isn't here isn't there
    another: bool  # another build's run


class Session(NamedTuple):
    name: str
    start: datetime
    booted: bool | None  # None if nobody knows it
    logs: dict[str, str]  # what it kept of its world, each with its hash
    played: datetime | None  # when the first of its runs began that left a record
    runs: int


def ask(repo: Path, commit: str, run: Path, key: str) -> dict:
    return judge.ask(repo, commit, ASK, repo, run, key)


def _of_another(build: str, records: dict[str, dict], reports: tuple[str, ...] = ()) -> bool:
    """Whether the records that can be read of a run each name another source commit. A run without one may be this
    build's. `reports`: more records that name it."""
    named = {commit_of(records[name]) for name in (*OF_A_BUILD, *reports) if name in records}
    return bool(named) and None not in named and build not in named


def _named(report: dict) -> list[str]:
    """The folders in `shown_by` that a person named. The judge lists the sets' own stimuli there too, and those are
    asked as the run that the passes rest on (PM, 2026-12-31)."""
    return [of["folder"] for of in report.get("shown_by") or [] if of["folder"] != report.get("stimuli_report")]


def _kept(files: Files, run: Path, key: str, build: str, shown: set[Path],
          reports: tuple[str, ...] = ()) -> tuple[dict[str, Kept], list[str], list[str]]:
    """The records in every folder that this check and the judge's own code look into, by the folder's name; why any of
    them refuses; and what a yes says. They are read here and nowhere else, before that code is asked, so nobody after
    this can take a damaged record for a missing one. It is let go only if the others beside it say that the run is
    another build's, and a yes names it."""
    found, bad, rests = {}, [], []
    for folder in sorted({run, *run.parent.glob(f"*-{key}-stim-*"), *run.parent.glob(f"*-{key}-sets-*"), *shown}):
        records, damaged = {}, {}
        names = [*RECORDS, *(*OF_SHOWN, RULINGS) * (folder in shown), *reports]
        for path in (*(folder / name for name in names), *sorted(folder.glob("report.*.json"))):
            try:
                if (record := files.record(path, list if path.name == RULINGS else dict)) is not None:
                    records[path.name] = record
            except Refused as error:
                damaged[path.name] = error.reasons
        found[folder.name] = Kept(folder, records, another := _of_another(build, records, reports))
        if another:
            rests += [f"{folder.name} is another build's, and its {name} can't be read" for name in damaged]
        else:
            bad += [why for reasons in damaged.values() for why in reasons]
    return found, bad, rests


def _also_read(files: Files, data: Path, opened: list[str]) -> list[str]:
    """What stands against the files of these runs that the judge's own code read beside those records: another record,
    which it may take for a missing one. Any other file is hashed for the last look, there or not."""
    bad = []
    for path in map(Path, opened):
        if not path.is_relative_to(data) or path in files.shas or path in files.absent:
            continue
        try:
            files.sha(path)
        except FileNotFoundError:
            continue
        if path.suffix == ".json":
            bad.append(f"judge: its own code also read {path.parent.name}/{path.name}, and nothing here looked at it")
    return bad


def _boot_logs(files: Files, run: Path, state: dict, sessions: list[Session]) -> list[str]:
    """What stands against the boot logs that G1 reads: the state counted the lines of each, and the judge's own code
    takes one that is gone for a boot without an error (PM, 2026-12-31). It leaves out a session that says it never
    booted, so nobody read the errors of one that a run was begun in all the same."""
    bad = [f"{run.name}: its state says that {of.name} never booted, and a run was begun in it: G1 never read that boot"
           for of, kept in zip(sessions, state["sessions"]) if of.booted and not kept.get("booted", True)]
    for name, kept in ((of.name, kept) for of, kept in zip(sessions, state["sessions"]) if of.booted):
        for log, lines in (("Server", kept.get("boot_server_lines")), ("Errors", kept.get("boot_errors_lines"))):
            path = run / name / f"boot-{log}.log"
            try:
                data = files.read(path)
            except OSError as error:
                bad.append(f"{run.name}: its {name}/{path.name} can't be read ({type(error).__name__})")
                continue
            if (there := len(data.decode("utf-8", "replace").splitlines())) != lines or data[-1:] not in (b"", b"\n"):
                bad.append(f"{run.name}: its {name}/{path.name} isn't as it was kept: {there} lines, and the state "
                           f"counted {lines}")
    return bad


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
                   f"over; only `--resume` writes how the run ended, and {RESUMED}")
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
    if (used := (state.get("judged_with") or {}).get("stimuli_report")) != report.get("stimuli_report"):
        bad.append(f"state.json: it was judged with {used}, and the report names {report.get('stimuli_report')}")
    held = {void.get("plan") for void in report.get("voids") or []}
    bad += [f"state.json: {played['plan']} still counts, and the report says that the guard held it"
            for played in state["runs"] if played.get("plan") in held]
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


def _judged_again(report: dict, now: dict) -> list[str]:
    bad = [f"{name}: {report.get(name, 'missing')}, and the folder judged again gives {value}"
           for name, value in now.items() if name != "gates" and report.get(name) != value]
    was, now = [[gate.get("name"), gate.get("verdict")] for gate in report["gates"]], now["gates"]
    if [name for name, _ in was] != [name for name, _ in now]:
        return [*bad, f"gates: {' '.join(str(name) for name, _ in was) or 'none'}, and the folder judged again has "
                      f"{' '.join(name for name, _ in now)}"]
    return bad + [f"gates: {name} {verdict}, and the folder judged again gives {name} {then}"
                  for (name, verdict), (_, then) in zip(was, now) if verdict != then]


def _said(report: dict, run: Path, said: dict, kept: dict[str, Kept]) -> list[str]:
    """What the judge's own code says of the sets, their folder and the build's stimulus runs. What it can't say
    refuses."""
    asked = [*((name, found) for name, found in said["voids"].items() if not kept[name].another),
             *((name, found) for name, found in said.items() if name != "voids")]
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
    if used is None:
        bad.append("stimuli_report: none")
    known = {(of["folder"], void["plan"]) for of in report["attempts"] for void in of.get("voids", [])}
    there = {of["folder"]: of for of in said["attempts"].get("said") or []}
    bad += [f"attempts: the guard held {void['plan']} in {folder}, and the report doesn't say so"
            for folder, of in there.items() if folder != used
            for void in of.get("voids", []) if (folder, void["plan"]) not in known]
    bad += [f"attempts: {of['void_error']}" for of in there.values() if "void_error" in of]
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


def _played(record: dict) -> datetime | None:
    """When a run was being played: at its start, or at the end of a try of dungeon-clear's lab, which names no start.
    What the lab writes of a group that never came or went away names neither."""
    at = record.get("endedAt") if "batchId" in record else record["startedAtMs"]
    return None if at is None else datetime.fromtimestamp(at / 1000)


def _sessions(state: dict) -> list[Session]:
    """The run's sessions. One whose runner was stopped before it wrote down that its world came up had one if a run
    was begun in it, and else nobody knows (PM, 2026-12-31)."""
    begun = {entry.get("session") for entry in [*state["runs"], *state.get("voids", []), *state.get("faults", []),
                                                state.get("inflight") or {}]}
    booted = {session["name"]: session.get("booted") for session in state["sessions"]}
    if any(said not in (True, False, None) for said in booted.values()):
        raise ValueError("booted is no yes or no")
    booted |= dict.fromkeys(begun & booted.keys(), True)
    runs = {session["name"]: [played["record"] for played in state["runs"] if played["session"] == session["name"]]
            for session in state["sessions"]}
    return [Session(str(session["name"]), datetime.fromtimestamp(int(session["started_at"])),
                    booted[session["name"]], dict(session.get("native_logs") or {}),
                    min(filter(None, (_played(record) for record in runs[session["name"]] if record)), default=None),
                    len(runs[session["name"]]))
            for session in state["sessions"]]


def _own(session: Session, found: list[worlds.World], until: str) -> list[worlds.World]:
    """The worlds that a session's runs may have been played in: each that began between its start, which a game may
    hold for hours, and its first run. If none left a record it is the first one, and that began soon; without any run
    nothing rests on it."""
    mine = [world for world in found if f"{session.start:{worlds.STAMP}}" <= world.began < until]
    if session.played:
        return [world for world in mine if world.began <= f"{session.played:{worlds.STAMP}}"]
    return [world for world in mine[:1]
            if not session.runs or world.began <= f"{session.start + worlds.SOON:{worlds.STAMP}}"]


def _logs(files: Files, run: Path, sessions: dict[str, dict], decides: bool,
          rests: bool = True) -> tuple[list[worlds.World], list[str]]:
    """Every Server.log in a run's folder, each as it was kept, and what is missing or changed. A run that decides kept
    one of every session. Another one may have been killed before it did. If nothing rests on a run, one that is gone
    stands against nothing: its world's output is asked as well, and needs a line if it is gone too."""
    named = {f"{name}/Server.log": logs.get("Server.log") for name, logs in sessions.items()
             if decides or logs.get("Server.log") and (rests or (run / name / "Server.log").is_file())}
    there = [f"{path.parent.name}/{path.name}" for path in sorted(run.glob("*/Server.log"))]
    return worlds.kept(files, run, named | {name: files.sha(run / name) for name in there if name not in named})


def _sets_worlds(files: Files, run: Path, realm: Path, sessions: list[Session], decides: bool,
                 shown: bool = False, rests: bool = True) -> tuple[list[worlds.World], list[str], Needs]:
    """The worlds that these sets were played in, what stands against all the worlds of their time, and what those
    need. A pass rests on a run that decides and on one that was shown to the judge."""
    starts = [f"{session.start:{worlds.STAMP}}" for session in sessions]
    found, own, bad, unseen = worlds.of(files, run, realm, starts), [], [], {}
    for session, until in zip(sessions, [*starts[1:], "9"]):
        own += (mine := _own(session, found, until))
        name, why = f"{run.name}/{session.name}", f"{run.name}: {session.name}: no output of its world is there"
        if session.booted is None:
            unseen[name] = Need(f"nobody knows whether {session.name} of {run.name} had a world, since its runner was "
                                "stopped before it wrote that down", reason="what became of it")
        elif session.booted and not mine and (decides or shown):
            bad.append(why)
        elif session.booted and not mine:  # nothing rests on that run, and nobody can bring the output back
            unseen[name] = Need(f"{why}; {worlds.CAUSE}", reason="the cause")
    logs, gone = _logs(files, run, {session.name: session.logs for session in sessions if session.booted}, decides,
                       rests)
    count = sum(log.file.rpartition("/")[0] not in unseen for log in logs)
    if not bad and len(found) < count:
        bad.append(f"{run.name}: {len(found)} outputs of its worlds for {count} sessions")
    against, needs = worlds.ended(found + logs, run)
    return own, bad + gone + against, needs | {("crash", name, "none"): need for name, need in unseen.items()}


def _realm(report: dict | None, realm: Path) -> Path:
    """The logs folder of the realm that a run's own report names. One that names none may be the sets' own."""
    return worlds.logs(report) if (report or {}).get("preflight") else realm


def _deciding(report: dict | None, folder: Path, key: str, said: dict) -> list[str]:
    """What stands against the stimulus run that the passes rest on."""
    if report is None:
        return ["its report.json is missing"]
    bad = _itself(report, folder, ("pass",), kind=f"dojo-{key}-stim", format=1, ok=True, stopped=True)
    if not report.get("gates"):
        bad.append("gates: none")
    if said["stimuli_rows"].get("said") is not True:
        bad.append("rows: not those that its source was hashed from")
    return bad


def _had(folder: Path, records: dict[str, dict]) -> tuple[int, bool, str]:
    """How many worlds a run that keeps no state had, whether it may have had one more, and until when they began: a
    later one is somebody else's. Its report names the logs that it kept. A stimulus runner that was stopped before that
    leaves its progress.json, which names none, and the logs themselves, and it keeps each when its world has ended. So
    it had one more, unless it was stopped between two, where it may wait for hours."""
    report, logs = records.get("report.json"), [*folder.glob("*/Server.log")]
    native = (report or records.get("progress.json") or {}).get("native_logs") or {}
    if strange := [name for name, of in native.items()
                   if not (isinstance(of, dict) or name.endswith(".log") and isinstance(of, str))]:
        raise ValueError(f"nobody knows which logs its report means by {', '.join(strange)}")
    named = sum("Server.log" in of if isinstance(of, dict) else name == "Server.log" for name, of in native.items())
    last = folder / ("progress.json" if report is None else "report.json")
    return (max(named, len(logs)), report is None and "progress.json" in records,
            worlds.stamp(last.stat().st_mtime) if last.is_file() else "9")


def _one_more(folder: Path, there: int, count: int, perhaps: bool) -> Needs:
    """Whether a run had one more world than outputs are there, nobody can tell, so it needs a line even where a lost
    output refuses for good. One that is missing for a log is asked already."""
    if not perhaps or there != count:
        return {}
    return {("crash", folder.name, "none"): Need(
        f"nobody knows whether {folder.name} had one world more than the {there} whose outputs are there, since its "
        "runner was stopped before it wrote a report", reason="what became of it")}


def _stimuli(files: Files, run: Path, kept: dict[str, Kept], key: str, used: str, realm: Path, said: dict,
             later: str = AFTER_BEGUN) -> tuple[list[worlds.World], Found]:
    """Every stimulus run of the build and how its worlds ended, and the worlds of the one that the passes rest on."""
    watched, found = [], Found([], {}, [])
    for folder, records, another in kept.values():
        if another or f"-{key}-stim-" not in folder.name:
            continue
        report, progress = records.get("report.json"), records.get("progress.json")
        decides = folder.name == used
        if folder.name[:15] > run.name[:15]:
            found.bad.append(f"{folder.name}: {later}")
        if decides:
            found.bad.extend(f"{used}: {why}" for why in _deciding(report, folder, key, said))
        which = "" if decides else "older, "
        if said["voids"][folder.name].get("said"):
            which += "held by the guard, "
        if report is not None:
            path = folder / "report.json"
            passed = "passed" if report.get("ok") is True else "did not pass"
            found.rests.append(f"stimuli {folder.name} {files.sha(path)} {which}{passed}")
        else:
            found.rests.append(f"stimuli {folder.name} none {which}without a report")
        if (cleared := records.get("cleared.json")) is not None:
            found.rests.append(f"cleared {folder.name}: {_text(cleared.get('reason'))} ({_text(cleared.get('by'))})")
        try:
            sessions = (report or progress or {}).get("native_logs") or {}
            its = worlds.of(files, folder, _realm(report or progress, realm))
            count, perhaps, until = _had(folder, records)
            mine = [world for world in its if world.began <= until]
            logs, gone = _logs(files, folder, sessions, decides)
        except UNREAD as error:
            found.bad.append(f"{folder.name}: its worlds can't be read ({type(error).__name__}: {error})")
            continue
        # A boot that was refused is a session too, and it kept no log of a world.
        count = len(sessions) if decides else count
        found.needs.update(_one_more(folder, len(mine), count, perhaps))
        if len(mine) < count or decides and not count:
            found.bad.append(f"{folder.name}: {len(mine)} outputs of its worlds for {count} sessions")
        watched += mine if decides else []
        against, needs = worlds.ended(its + logs, folder)
        found.bad.extend(gone + against)
        found.needs.update(needs)
    return watched, found


def _earlier_reports(files: Files, kept: Kept) -> list[str]:
    """The reports that a later judgment put aside, for a yes to name."""
    found = []
    for name, report in kept.records.items():
        if name in RECORDS:
            continue
        try:
            lost = [f"{gate['name']} {gate['verdict']}" for gate in report.get("gates") or []
                    if gate["verdict"] not in GOOD_GATES]
        except (KeyError, TypeError) as error:
            raise Refused([f"{kept.folder.name}/{name}: an entry of it can't be read ({error!r})"]) from error
        what = ", ".join(lost) or ("passed" if report.get("ok") is True else "did not pass")
        found.append(f"earlier report {kept.folder.name}/{name} {files.sha(kept.folder / name)} {what}")
    return found


def worlds_under(files: Files, folder: Path, report: dict | None, state: dict | None,
                 realm: Path) -> tuple[list[str], Needs]:
    """What stands against the worlds of a run that is evidence without being one of the sets, and what those need."""
    if state is None:
        return [f"{folder.name}: no state.json, so nobody knows which worlds it had"], {}
    try:
        _, against, needs = _sets_worlds(files, folder, _realm(report, realm), _sessions(state), decides=False,
                                         shown=True)
    except UNREAD as error:
        return [f"{folder.name}: its worlds can't be read ({type(error).__name__}: {error})"], {}
    return against, needs


def _shown(files: Files, shown: list[Kept], realm: Path, said: dict) -> Found:
    """The runs that showed the judge that a counter counts. They are evidence, so a yes names each of their records and
    what each gave, and how their worlds ended is asked as well (PM, 2026-12-31)."""
    found = Found([], {}, [_text(line) for line in said["shown"].get("said") or []])
    for folder, records, another in shown:
        found.rests.extend(f"shown_by {folder.name}/{name} {files.sha(folder / name)}" for name in records)
        if another:
            continue  # it gives nothing, and the judge says so
        report = next((records[name] for name in OF_SHOWN if name in records), None)
        against, needs = worlds_under(files, folder, report, records.get("state.json"), realm)
        found.bad.extend(against)
        found.needs.update(needs)
    return found


def _other_runs(files: Files, run: Path, kept: dict[str, Kept], key: str, build: str, realm: Path) -> Found:
    """Every other run of these sets on the build's source commit, before and after this one: one that didn't pass needs
    a line that names its failed bars and says why it was no measurement, and none of them may hide a crash."""
    found = Found([], {}, [])
    for its in kept.values():
        folder, report, state = its.folder, its.records.get("report.json"), its.records.get("state.json")
        if its.another or folder.name == run.name or f"-{key}-sets-" not in folder.name:
            continue
        digest = "none" if report is None else files.sha(folder / "report.json")
        why, bars = ["it can't be read: no report and state of one build"], ["unread"]
        try:
            sessions = _sessions(state) if state else []
            lost = [gate["name"] for gate in (report or {}).get("gates") or []
                    if gate["verdict"] not in (*GOOD_GATES, "partial")]
            if {commit_of(report), commit_of(state)} == {build}:
                why, bars = _plain(report, folder) + _unlike(report, state), lost
            else:
                bars += lost  # whoever signs it has to see them
        except UNREAD as error:
            found.bad.append(f"{folder.name}: an entry of its report.json or its state.json can't be read "
                             f"({type(error).__name__}: {error})")
            continue
        if why:
            found.needs["set_run", folder.name, digest, ",".join(bars) or "none"] = Need(
                f"{'; '.join(why)}; signed only if it was no measurement")
        found.rests.append(f"sets {folder.name} {digest} {'did not pass' if why else 'passed too'}")
        found.rests.extend(_earlier_reports(files, its))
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
        shown = {run.parent / name for name in _named(report)}
        kept, damaged, rests = _kept(files, run, dungeon, build, shown)
        found.rests.extend(rests)
        judge, wrong = commits(repo, report, build)
        found.bad.extend(wrong)
        if not shown and any(gate.get("verdict") == "no data" for gate in report.get("gates") or []):
            found.bad.append(f"shown_by: missing; {RESUMED}")
        if damaged:
            raise Refused(damaged)  # nothing that rests on them can be asked
        if (state := kept[run.name].records.get("state.json")) is None or state.get("source") != report.get("source"):
            raise Refused(["state.json: missing or of another build"])
        try:
            sessions, unlike = _sessions(state), _unlike(report, state)
        except UNREAD as error:
            raise Refused([f"state.json: an entry of it can't be read ({type(error).__name__}: {error})"]) from error
        found.bad.extend(unlike)
        if judge is not None:
            _look(files, repo, run, report, kept, sessions, build, dungeon, judge, found)
    except Refused as error:
        found.bad.extend(error.reasons)
    except UNREAD as error:
        found.bad.append(f"report.json: an entry of it can't be read ({type(error).__name__}: {error})")
    return found


def _look(files: Files, repo: Path, run: Path, report: dict, kept: dict[str, Kept], sessions: list[Session], build: str,
          dungeon: str, judge: str, found: Found) -> None:
    """What the judge's own code and the folders of the runs say, into `found`."""
    said = ask(repo, judge, run, dungeon)
    found.bad.extend(_also_read(files, run.parent.parent, said.pop("opened")))
    found.bad.extend(_said(report, run, said, kept))
    found.bad.extend(_boot_logs(files, run, kept[run.name].records["state.json"], sessions))
    used, realm = report["stimuli_report"], worlds.logs(report)
    own, bad, needs = _sets_worlds(files, run, realm, sessions, decides=True)
    if not own:
        bad.append("sessions: none had a world")
    watched, stimuli = _stimuli(files, run, kept, dungeon, used, realm, said)
    named = Found(bad, needs | {("guard",): worlds.watch([*watched, *own])}, [
        f"{dungeon}: build {build}, judged by {judge}, overlay {report['overlay']}, mode {report['mode']}",
        f"sets {run.name} {files.sha(run / 'report.json')} passed",
        *(f"world ended {_text(end['when'])} at {end['at']}: {_text(end['reason'])}"
          for end in report.get("world_ended", [])),
        *(f"held {void.get('set')} {void.get('seed')} {void['plan']}: {_text(void.get('void'))}"
          for void in report["voids"]), *_earlier_reports(files, kept[run.name])])
    shown = _shown(files, [kept[Path(name).name] for name in _named(report)], realm, said)
    for part in (_signable(report, said), named, stimuli, shown, _other_runs(
            files, run, kept, dungeon, build, realm)):
        found.bad.extend(part.bad)
        found.needs.update(part.needs)
        found.rests.extend(part.rests)
