"""Strand of the Ancients' own registered test (sota-dojo-gate.md, D2), played on the judged build itself: the last
probe, the last 7v7 and the last two full runs each passed, and so did every run since the first of those two.

A pass counts only on the judged build's source commit, core and worldserver, a loss on the same source commit whatever
was built from it, or building again would wipe it out. A run that broke off without a loss, or whose runner was killed,
is none once a person signs why: a loss that only its traces show is one, too. A crash is no plumbing: it has a line of
its own, and all four runs that decide began after it. Runs of other source commits are named and decide nothing (PM,
2026-12-31)."""
from __future__ import annotations

from functools import partial
import json
from pathlib import Path
import re
from typing import NamedTuple

from . import worlds
from .approvals import Files, Found, Need, Needs, Refused
from .judge import COMMIT, HASH, REVISIONS, commit_of

# What the two records of a run say it is, and the name of its folder.
KINDS = {"report.json": "dojo-sota-acceptance", "source.json": "dojo-sota-source"}
NAME = re.compile(r"\d{8}_\d{6}-sota-[0-9a-f]{8}")
# The parts of a run beside its matches, in the runner's order, by the flag that asks for each.
PARTS = dict(negative="sa-negative", switch_off="sa-off", led="sa-led", ab_baseline="ab-normal")
MATCH = "sa-normal-"
SERIES = 3  # matches that the runner asks a series of, at least
# How the runner begins the error of a world that never came up, and what its errors say only if there was a world: a
# connection that is lost or silent has Windows' or Python's words, and only RA has one. It stops only what runs.
NO_START = "worldserver exited during start"
HAD_A_WORLD = re.compile(
    r"\bRA\b|(after|during) shutdown|\[WinError 10\d{3}\]|^error: timed out$|^shutdown_error: |"
    r"SotA (fixture preparation|admission|run token|observation|\S+ deadline)")
NO_TOTALS = "pmon totals missing"  # the cost that nobody can judge; any other problem with it is a loss
NO_COST = "nobody can judge its cost"
AFTER = "all four runs that decide have to begin after it"
OFF = ("Strand of the Ancients stays as it is today; its new tactics are in but switched off until their own test has "
       "passed.")
UNREAD = (OSError, ValueError, KeyError, TypeError, AttributeError)
# Runs in the judge's own code: argv is its dojo/, the folder of a run that broke off, and by the name of each of its
# traces the line that decides. A match that isn't over is judged by its rounds that are: what those broke stays broken.
FINISHED = r'''
from pathlib import Path
from leeroy_dojo.realm import sota
folder, lines = Path(sys.argv[2]), json.loads(sys.argv[3])
TO_COME = {"the match did not end with a winner", "both rounds were not played"}
NO_KILL = "the defenders destroyed no demolisher over the match"
led_plumbing = sota._led_plumbing
def led_so_far(o, rounds):  # he attacks in one of the two rounds, and it may be the one to come
    return [problem for problem in led_plumbing(o, rounds)
            if not problem.startswith("the led bot attacked in 0 rounds")]
def finished():
    said, matches = dict(finished=[], begun=[], unjudged=[], lost=[], series=None, matches=0), []
    specs = {spec["name"]: spec for spec in sota.plan(size=15, matches=10, negative=True, ab_baseline=True, probe=True)}
    if strange := [f"{name}.jsonl" for name in lines if name not in specs]:
        raise ValueError(f"no case has the trace {', '.join(strange)}")
    for name, spec in specs.items():
        if not lines.get(name):
            said["begun"] += [name] * (name in lines)
            continue
        seen = json.loads((folder / f"{name}.jsonl").read_bytes().split(b"\n")[lines[name] - 1])
        over = seen["state"] in ("done", "cleanup_failed", "cleanup")
        if seen["state"] == "cleanup":  # the match is over, and every round of it written
            seen.update(state="done", cleanup=True)
        if not over:
            seen.update(state="done", cleanup=True, stopped="probe" if spec["mode"] == "probe" else "ended",
                        ended=False, rounds=[played for played in seen["rounds"] if played["end_ms"] >= 0])
        sota._led_plumbing = led_plumbing if over else led_so_far
        verdict = sota.verdict(seen, token=seen.get("token"), mode=spec["mode"], size=seen.get("size"), bg=spec["bg"],
                               control=bool(spec.get("control")))
        still = set() if over else TO_COME | ({NO_KILL} if len(seen["rounds"]) < 2 else set())
        said["finished" if over else "begun"].append(name)
        said["lost"] += [f"{name}: {problem}" for problem in verdict["behavior_problems"] if problem not in still]
        said["unjudged"] += [name] * bool(verdict["plumbing_problems"] and (over or seen["rounds"]))
        if name.startswith("sa-normal-") and seen.get("size") == 15:
            matches.append(dict(observation=seen))
            said["matches"] += over
    if matches:
        said.update(series=sota.series_verdict(matches))
    return said
print(json.dumps(ask(finished)))
'''


class Kept(NamedTuple):
    folder: Path
    report: dict | None  # None if it isn't there
    source: dict | None
    damaged: dict[str, list[str]]  # why each record that is there can't be read


class Run(NamedTuple):
    folder: Path
    report: str  # its report's sha256
    source: dict
    size: int
    matches: int
    probe: bool
    parts: tuple[bool, ...]
    passed: bool
    lost: list[str]  # what the bots lost
    broke: list[str]  # why it is no whole run
    error: str
    cases: int
    traces: int  # one of each case that had its world, if it broke off
    kept: dict[str, str | None]  # the log that it kept of each case's world, with its hash
    ends: list[worlds.World]  # how its worlds ended
    logs: Path

    @property
    def killed(self) -> bool:
        return self.report == "none"

    @property
    def plays(self) -> bool:
        """More than the probe."""
        return self.matches > 0 or any(self.parts)

    @property
    def full(self) -> bool:
        return self.size == 15 and self.matches >= SERIES and all(self.parts) and not self.probe


def _kept(files: Files, folder: Path) -> Kept | None:
    """The records of a run of this test, or None for a folder that is none. What it is stands in its records and not in
    its name; if none of them says so, it's one if its name or another file of it speaks of Strand (PM, 2026-12-31)."""
    records, damaged = {}, {}
    for name in (*KINDS, "state.json"):  # other runs have the last one
        try:
            if (record := files.record(folder / name)) is not None:
                records[name] = record
        except Refused as error:
            damaged[name] = error.reasons
    kinds = [kind for record in records.values() if isinstance(kind := record.get("kind"), str)]
    if set(kinds).isdisjoint(KINDS.values()) and (kinds or not _speaks(files, folder)):
        return None
    return Kept(folder, records.get("report.json"), records.get("source.json"), damaged)


def _speaks(files: Files, folder: Path) -> bool:
    if re.search("sota|strand", folder.name, re.I):
        return True
    return any(b'"dojo-sota-' in files.read(path) for path in sorted(folder.iterdir())
               if path.suffix in (".json", ".jsonl", ".tmp") and path.is_file())


def _folders(files: Files, folders: list[Path]) -> tuple[list[Kept], list[str]]:
    """Every run of the test in these folders in its order, and what can't be one of them: one that is in two folders,
    or it would count twice, and a file whose name speaks of Strand, which may hold one."""
    found, bad = {}, []
    for parent in dict.fromkeys(folder.resolve() for folder in folders):
        if not parent.is_dir():
            bad.append(f"{parent} is no folder")
            continue
        for path in sorted(parent.iterdir()):
            if not path.is_dir():
                bad += [f"{path.name} is no folder, and it may hold a run"] * bool(
                    re.search("sota|strand", path.name, re.I))
            elif (kept := _kept(files, path)) and (first := found.setdefault(path.name, kept)) is not kept:
                bad.append(f"{path.name} is in two folders, {first.folder.parent} and {parent}")
    return [found[name] for name in sorted(found)], bad


def _clean(source: dict) -> None:
    """Raises unless this names a whole build."""
    if set(source["revisions"]) != REVISIONS or not HASH.fullmatch(source["worldserver_sha256"]) or not all(
            COMMIT.fullmatch(commit) for commit in source["revisions"].values()):
        raise ValueError("no clean commits")


def _whole(report: dict, folder: Path) -> None:
    """Raises unless this is a report of the test that agrees with itself."""
    source, cases = report["source"], report["cases"]
    planned = ["probe"] * report["probe"] + [f"{MATCH}{k}" for k in range(1, report["matches"] + 1)]
    planned += [name for flag, name in PARTS.items() if report[flag]]
    typed = {bool: (*PARTS, "probe", "ok", "stopped"), int: ("size", "matches")}
    if any(type(report[name]) is not kind for kind, names in typed.items() for name in names):
        raise ValueError("a field of another type")
    if (report["kind"], report["format"]) != (KINDS["report.json"], 1):
        raise ValueError("no report of Strand's test")
    _clean(source)
    if re.split(r"[\\/]", report["out"])[-1] != folder.name:
        raise ValueError(f"it was written for {report['out']}")
    if report["planned"] != planned or [case["name"] for case in cases] != planned[:len(cases)]:
        raise ValueError("other cases than planned")
    if any(case["source"] != source for case in cases):
        raise ValueError("a case of another build")
    if any(type(case["ok"]) is not bool or type(case[what]) is not list for case in cases
           for what in ("plumbing_problems", "behavior_problems")):
        raise ValueError("a case without its verdict")


def _series(series: dict, matches: int, whole: bool) -> tuple[list[str], list[str]]:
    """What the series lost, and what a person has to know of one that isn't whole. That one is lost once the rounds
    still to play can't bring a gate's falls to half of them all."""
    if series["ok"]:
        return [], []
    problems = [f"series: {problem}" for problem in series["problems"]]
    if whole:
        return problems, []
    planned, played = 2 * matches, series["rounds"]
    return [f"series: the {gate} fell in {fell} of {played} rounds, and those left can't make it half of {planned}"
            for gate, fell in (("yellow gate", series["yellow"]), ("chamber", series["chamber"]))
            if 2 * (fell + planned - played) < planned], problems


def _judged_whole(report: dict) -> bool:
    """Whether the runner asks for the series and the cost."""
    return report["size"] == 15 and report["matches"] >= SERIES and report["ab_baseline"]


def _losses(report: dict) -> tuple[list[str], list[str]]:
    """What the bots lost in it, and what nobody can judge: a match, the cost, or a series that isn't whole."""
    cases = report["cases"]
    lost = [f"{case['name']}: {problem}" for case in cases for problem in case["behavior_problems"]]
    lost += [f"{case['name']}: it failed without saying why" for case in cases
             if not (case["ok"] or case["plumbing_problems"] or case["behavior_problems"])]
    unjudged = [f"nobody can judge {case['name']}" for case in cases if case["plumbing_problems"]]
    if _judged_whole(report):
        series, cost = report["series"], report["pmon"]
        judged = {case["name"] for case in cases if not case["plumbing_problems"]}
        short, said = _series(series, report["matches"], judged.issuperset(
            f"{MATCH}{k}" for k in range(1, report["matches"] + 1)))
        lost, unjudged = lost + short, unjudged + said
        if not cost["ok"]:
            lost += [f"cost: {problem}" for problem in cost["problems"] if not problem.startswith(NO_TOTALS)]
            if any(problem.startswith(NO_TOTALS) for problem in cost["problems"]):
                unjudged.append(NO_COST)
    return lost, unjudged


def _traces(files: Files, folder: Path, report: dict | None, finished) -> tuple[list[str], list[str], int]:
    """What the traces of a run that broke off show beside the cases of its report: what it lost, what a person has to
    know, and how many there are. The series is that of them all."""
    lines, cut = {}, []
    for path in sorted(folder.glob("*.jsonl")):
        lines[path.stem], torn = files.trace(path)
        cut += [path.stem] * torn
    if not lines:
        return [], [], 0
    if "said" not in (answer := finished(folder, json.dumps(lines))):
        raise ValueError(f"nobody can judge its traces: {answer['error']}")
    said, cases = answer["said"], [case["name"] for case in report["cases"]] if report else []
    more = {what: [name for name in said[what] if name not in cases] for what in ("finished", "unjudged", "begun")}
    lost, broke = [problem for problem in said["lost"] if problem.split(": ")[0] not in cases], []
    if said["series"] and (report is None or _judged_whole(report)):
        begun = sum(name.startswith(MATCH) for name in lines)
        planned = max(report["matches"] if report else SERIES, begun)
        short, broke = _series(said["series"], planned, said["matches"] == planned)
        lost += short
    broke += [f"finished {', '.join(more['finished'])}"] * bool(more["finished"])
    broke += [f"nobody can judge {name}" for name in more["unjudged"]] + [f"{name} had begun" for name in more["begun"]]
    broke += [f"the last line of {name} is cut" for name in cut]
    if PARTS["ab_baseline"] in more["finished"]:
        broke.append(NO_COST)  # its runner judges that at the end
    return lost, broke, len(lines)


def _unseen(ends: list[worlds.World], traces: int) -> list[str]:
    """What nobody can tell of the worlds of a run that broke off."""
    if not ends:
        return ["no world of it left an output"]
    return ["a world of it has no trace"] * (sum(world.up for world in ends) > traces)


def _run(files: Files, kept: Kept, finished) -> Run:
    folder, report = kept.folder, kept.report
    _whole(report, folder)
    if kept.source is not None and kept.source["source"] != report["source"]:
        raise ValueError("its source.json names another build")
    lost, broke = _losses(report)
    played, planned = len(report["cases"]), len(report["planned"])
    broke = [f"{name}: {report[name]}" for name in ("error", "shutdown_error") if name in report] + broke
    if not report["stopped"]:
        broke.append("its world did not stop")
    if played < planned and "error" not in report:
        broke.append(f"it ended after {played} of {planned} cases without a word, as Ctrl+C leaves it")
    logs, traces = worlds.logs(report), 0
    ends = worlds.of(files, folder, logs)
    if played < planned:
        gone, said, traces = _traces(files, folder, report, finished)
        lost = list(dict.fromkeys(lost + gone))
        broke = list(dict.fromkeys(broke + said + _unseen(ends, traces)))
    if not (report["ok"] or lost or broke):
        lost.append("it says that it failed and not why")
    return Run(folder, files.sha(folder / "report.json"), report["source"], report["size"], report["matches"],
               report["probe"], tuple(report[part] for part in PARTS), not lost and not broke, lost, broke,
               str(report.get("error", "")), played, traces,
               {f"{case['name']}-Server.log": case["logs"].get("Server.log") for case in report["cases"]}, ends, logs)


def _killed(files: Files, kept: Kept, logs: Path, finished) -> Run:
    """A run without a report: what it was built from, and what it had finished."""
    if kept.source is None:
        raise ValueError("it has neither a report.json nor a source.json, and it had more than its start")
    if kept.source.get("kind") != KINDS["source.json"]:
        raise ValueError("its source.json doesn't say what it is")
    _clean(source := kept.source["source"])
    lost, broke, traces = _traces(files, kept.folder, None, finished)
    ends = worlds.of(files, kept.folder, logs)
    return Run(kept.folder, "none", source, 0, 0, False, (False,) * len(PARTS), False, lost,
               ["its runner was killed", *_unseen(ends, traces), *broke], "", traces, traces, {}, ends, logs)


def _before_any_world(files: Files, kept: Kept, logs: Path) -> bool:
    """Whether the runner ended before it had written `source.json`, which it does before its first world."""
    return {path.name for path in kept.folder.iterdir()} <= {"source.json.tmp"} and not worlds.of(
        files, kept.folder, logs)


def _plumbing(run: Run, proof: Path, _data: bytes) -> str | None:
    """What this evidence lacks to call the end of the run plumbing: it is the output of one of its worlds. One that
    left none played nothing, or `_worlds` refuses it, and its line says so."""
    if not run.ends or proof.resolve().parent == run.logs.resolve() and proof.name in {
            world.file for world in run.ends}:
        return None
    return f"the output of one of its worlds in {run.logs}"


def _worlds(files: Files, run: Run) -> tuple[list[str], Needs]:
    """What stands against the run's worlds, and what each one that crashed or never came up needs."""
    name, bad = run.folder.name, []
    if run.error.startswith(NO_START) and all(world.up for world in run.ends):
        bad.append(f"{name}: the output of its world that never came up isn't there")
    elif not run.ends and (word := next((why for why in run.broke if HAD_A_WORLD.search(why)
                                         or why == "its world did not stop"), None)):
        bad.append(f"{name}: it had a world ({word}), and no output of it is there")
    if (up := sum(world.up for world in run.ends)) < (cases := max(run.cases, run.traces)):
        bad.append(f"{name}: {up} outputs of its worlds in {run.logs}, fewer than its {cases} cases")
    there = {path.name: files.sha(path) for path in sorted(run.folder.glob("*-Server.log"))
             if path.name not in run.kept}
    logs, gone = worlds.kept(files, run.folder, run.kept | there)
    against, needs = worlds.ended(run.ends + logs, run.folder)
    return bad + gone + against, {key: need._replace(why=f"{need.why}; {AFTER}") for key, need in needs.items()}


def _sign(run: Run) -> tuple[tuple[str, ...], Need]:
    """The line that says why a run that broke off is none."""
    why = "; ".join(run.broke)
    if run.killed:
        return ("strand", run.folder.name, "none"), Need(why, proves=partial(_plumbing, run), reasoned=True)
    if run.ends and len(run.ends) <= run.cases:
        why += "; the case that it broke off in left no output of a world"
    return ("strand", run.folder.name, run.report), Need(why, proves=partial(_plumbing, run))


def _decide(same: list[Run], judged: tuple[str, str, str]) -> tuple[list[str], dict[str, str]]:
    """Why these runs of the judged source commit are no pass, and what each run that decides is."""
    counted = [run for run in same if run.lost or run.passed and _build(run.source) == judged]
    bad, decides, failed = [], {}, {}
    for what, kind, registered, count in (
            ("probe", lambda run: run.probe, lambda run: True, 1),
            ("7v7", lambda run: run.size == 7 and run.plays, lambda run: run.matches >= 1 and all(run.parts[:3]), 1),
            ("full run", lambda run: run.size == 15 and run.plays, lambda run: run.full, 2)):
        ran = [run for run in counted if kind(run)]
        last = [n for n, run in enumerate(ran) if registered(run)][-count:]
        if len(last) < count:
            bad.append(f"{len(last)} {what} of the judged build, not {count}")
            continue
        decides |= {ran[n].folder.name: what for n in last}
        since = ran[last[0]:] if count == 1 else counted[counted.index(ran[last[0]]):]
        failed |= {run.folder.name: run for run in since if not run.passed}
    bad += [f"{name} did not pass: {'; '.join(run.lost)}" for name, run in sorted(failed.items())]
    of = [run for run in counted if run.folder.name in decides]
    bad += [f"{run.folder.name} ran under other settings" for run in of if run.source != of[-1].source]
    return bad, decides


def _build(source: dict) -> tuple[str, str, str]:
    return source["revisions"]["source"], source["revisions"]["core"], source["worldserver_sha256"]


def _said(run: Run, decides: dict[str, str]) -> str:
    """What a yes says of the run."""
    if what := decides.get(run.folder.name):
        return f"{what} of the judged build"
    if run.lost:
        return f"lost: {'; '.join(run.lost)}"
    return f"broke off: {'; '.join(run.broke)}" if run.broke else "passed, and decides nothing"


def _look(files: Files, kept: Kept, same: list[Run], realm: Path | None, finished) -> Run | None:
    """This run of the judged source commit, or None for one that ended before its first world. One without a report was
    in the realm of the others beside it, or else in the sets'."""
    if not NAME.fullmatch(kept.folder.name):
        raise ValueError("it is under another name than its runner gave it, so nobody knows its place among the others")
    if kept.report is not None:
        return _run(files, kept, finished)
    homes = {run.logs for run in same if run.folder.parent == kept.folder.parent} or {realm}
    if len(homes) != 1 or None in homes:
        raise ValueError("no report, and nobody knows its realm")
    [logs] = homes
    return None if _before_any_world(files, kept, logs) else _killed(files, kept, logs, finished)


def check(files: Files, folders: list[Path], source: dict, realm: Path | None, finished, without=False) -> Found:
    """Whether Strand's test passed on the judged build, whose `source` is the one that its sets' report names. A run
    is this build's unless the records that can be read of it name another source commit. `realm` holds the logs of the
    sets' realm, and `finished` asks the judge's own code what a run that broke off had finished. `without`: the PM
    releases before that test has passed, and its tactics stay off. Then a lost run takes a line of its own."""
    try:
        judged = _build(source)
    except (KeyError, TypeError) as error:
        return Found([f"strand: nobody knows the judged build ({type(error).__name__}: {error})"], {}, [])
    (runs, bad), same, others, needs, after = _folders(files, folders), [], [], {}, {}
    for kept in sorted(runs, key=lambda kept: kept.report is None):  # those with a report first
        name = kept.folder.name
        named = {commit_of(record) for record in (kept.report, kept.source) if record is not None}
        if named and None not in named and judged[0] not in named:
            others.append(f"{name} is another build's, {', '.join(commit[:8] for commit in sorted(named))}"
                          + "".join(f", and its {record} can't be read" for record in kept.damaged))
            continue
        if kept.damaged:
            bad += [why for reasons in kept.damaged.values() for why in reasons]
            continue
        try:
            if (run := _look(files, kept, same, realm, finished)) is None:
                others.append(f"{name} ended before its first world")
                continue
            against, wants = _worlds(files, run)
        except Refused as error:
            bad += error.reasons
            continue
        except UNREAD as error:
            bad.append(f"{name} can't be read: {type(error).__name__}: {error}")
            continue
        same.append(run)
        bad += against
        needs |= wants
        if wants:
            after[name] = "a world of it crashed or never came up"
        if run.lost and run.killed:
            after[name] = f"its runner was killed, and it had lost: {'; '.join(run.lost)}"
        elif run.broke and not run.lost:
            key, need = _sign(run)
            needs[key] = need
        if without and run.lost:
            needs["strand", name, run.report] = Need(f"it lost: {'; '.join(run.lost)}",
                                                     reason="why it may go live all the same")
    same.sort(key=lambda run: run.folder.name)
    wrong, decides = _decide(same, judged)
    late = [f"{name}: {why}; {AFTER}" for name, why in sorted(after.items())
            if any(run[:15] <= name[:15] for run in decides)]
    needs["without", "strand"] = Need("a release before Strand of the Ancients' own test, which "
                                      f"{'has not passed' if same else 'was NOT played'} on this build", required=False)
    if without:
        passed = not (wrong or bad or late)
        wrong, late, decides = ["its own test passed on this build, so `without strand` has no place"] * passed, [], {}
    bad += late
    rests = [f"strand {run.folder.name} {run.report} {_said(run, decides)}" for run in same]
    reasons = wrong + bad + others * bool(wrong)
    return Found([f"strand: {why}" for why in reasons], needs,
                 [OFF] * without + rests + [f"strand {other}" for other in others])
