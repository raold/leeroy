"""Strand of the Ancients' own registered test (sota-dojo-gate.md, D2), played on the judged build itself: the last
probe, the last 7v7 and the last two full runs each passed, and so did every run since the first of those two.

A pass counts only on the judged build's source commit, core and worldserver, a loss on the same source commit whatever
was built from it, or building again would wipe it out. A run that broke off without a loss, or whose runner was killed,
is none once a person signs why. A crash is no plumbing: it has a line of its own, and all four runs that decide began
after it. Runs of other source commits are named and decide nothing (PM, 2026-12-31)."""
from __future__ import annotations

from functools import partial
from pathlib import Path
import re
from typing import NamedTuple

from . import worlds
from .approvals import Files, Found, Need, Needs, Refused
from .judge import COMMIT, HASH, REVISIONS

# The parts of a run beside its matches, in the runner's order, by the flag that asks for each.
PARTS = dict(negative="sa-negative", switch_off="sa-off", led="sa-led", ab_baseline="ab-normal")
# How the runner begins the error of a boot that was refused before any world, and of a world that never came up.
NO_BOOT = ("the live realm stops SotA acceptance before a boot: ", "fg_game: ", "preflight did not pass: ")
NO_START = "worldserver exited during start"
NO_TOTALS = "pmon totals missing"  # the cost that nobody can judge; any other problem with it is a loss
AFTER = "all four runs that decide have to begin after it"
UNREAD = (OSError, ValueError, KeyError, TypeError, AttributeError, Refused)
# Runs in the judge's own code: argv is its dojo/ and the folder of a run whose runner was killed. The last word of a
# case's trace is all that was seen of it.
FINISHED = r'''
import json
from pathlib import Path
from leeroy_dojo.realm import sota
folder = Path(sys.argv[2])
def finished():
    said, matches = dict(finished=[], begun=[], unread=[], unjudged=[], lost=[], series=None, matches=0), []
    specs = {spec["name"]: spec for spec in sota.plan(size=15, matches=10, negative=True, ab_baseline=True, probe=True)}
    traces = {path.stem: path for path in sorted(folder.glob("*.jsonl"))}
    said["unread"] += [name for name in traces if name not in specs]
    for name in (name for name in specs if name in traces):
        try:
            seen = json.loads(traces[name].read_text(encoding="utf-8").splitlines()[-1])
            state = seen["state"]
        except (OSError, ValueError, LookupError, TypeError):
            said["unread"].append(name)
            continue
        if state not in ("done", "cleanup_failed"):
            said["begun"].append(name)
            continue
        spec = specs[name]
        verdict = sota.verdict(seen, token=seen.get("token"), mode=spec["mode"], size=seen.get("size"), bg=spec["bg"],
                               control=bool(spec.get("control")))
        said["finished"].append(name)
        said["lost"] += [f"{name}: {problem}" for problem in verdict["behavior_problems"]]
        said["unjudged"] += [name] * bool(verdict["plumbing_problems"])
        if name.startswith("sa-normal-") and seen.get("size") == 15:
            matches.append(dict(observation=seen))
    if matches:
        said.update(series=sota.series_verdict(matches), matches=len(matches))
    return said
print(json.dumps(ask(finished)))
'''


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
        return self.size == 15 and self.matches >= 3 and all(self.parts) and not self.probe


def _json(files: Files, path: Path) -> dict:
    if (record := files.record(path)) is None:
        raise FileNotFoundError(path.name)
    return record


def _built_from(files: Files, folder: Path) -> tuple[set, list[str]]:
    """Every source commit that the run's report and its source.json name, and which of the two can't be read. That one
    is there from the run's start, so a run that was killed has it."""
    named, unread = set(), []
    for name in ("report.json", "source.json"):
        try:
            named.add(_json(files, folder / name)["source"]["revisions"]["source"])
        except UNREAD:
            unread += [name] * (folder / name).exists()
    return named, unread


def _clean(source: dict) -> None:
    """Raises unless this names a whole build."""
    if set(source["revisions"]) != REVISIONS or not HASH.fullmatch(source["worldserver_sha256"]) or not all(
            COMMIT.fullmatch(commit) for commit in source["revisions"].values()):
        raise ValueError("no clean commits")


def _whole(report: dict, folder: Path) -> None:
    """Raises unless this is a report of the test that agrees with itself."""
    source, cases = report["source"], report["cases"]
    planned = ["probe"] * report["probe"] + [f"sa-normal-{k}" for k in range(1, report["matches"] + 1)]
    planned += [name for flag, name in PARTS.items() if report[flag]]
    typed = {bool: (*PARTS, "probe", "ok", "stopped"), int: ("size", "matches")}
    if any(type(report[name]) is not kind for kind, names in typed.items() for name in names):
        raise ValueError("a field of another type")
    if (report["kind"], report["format"]) != ("dojo-sota-acceptance", 1):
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


def _losses(report: dict) -> tuple[list[str], list[str]]:
    """What the bots lost in it, and what nobody can judge: a match, the cost, or a series that isn't whole."""
    cases = report["cases"]
    lost = [f"{case['name']}: {problem}" for case in cases for problem in case["behavior_problems"]]
    lost += [f"{case['name']}: it failed without saying why" for case in cases
             if not (case["ok"] or case["plumbing_problems"] or case["behavior_problems"])]
    unjudged = [f"nobody can judge {case['name']}" for case in cases if case["plumbing_problems"]]
    if report["size"] == 15 and report["matches"] >= 3 and report["ab_baseline"]:  # as the runner enforces both
        series, cost = report["series"], report["pmon"]
        judged = {case["name"] for case in cases if not case["plumbing_problems"]}
        short, said = _series(series, report["matches"], judged.issuperset(
            f"sa-normal-{k}" for k in range(1, report["matches"] + 1)))
        lost, unjudged = lost + short, unjudged + said
        if not cost["ok"]:
            lost += [f"cost: {problem}" for problem in cost["problems"] if not problem.startswith(NO_TOTALS)]
            if any(problem.startswith(NO_TOTALS) for problem in cost["problems"]):
                unjudged.append("nobody can judge its cost")
    return lost, unjudged


def _run(files: Files, folder: Path) -> Run:
    report = _json(files, folder / "report.json")
    _whole(report, folder)
    if (folder / "source.json").exists() and _json(files, folder / "source.json")["source"] != report["source"]:
        raise ValueError("its source.json names another build")
    lost, broke = _losses(report)
    played, planned = len(report["cases"]), len(report["planned"])
    broke = [f"{name}: {report[name]}" for name in ("error", "shutdown_error") if name in report] + broke
    if not report["stopped"]:
        broke.append("its world did not stop")
    if played < planned and "error" not in report:
        broke.append(f"it ended after {played} of {planned} cases without a word, as Ctrl+C leaves it")
    if not (report["ok"] or lost or broke):
        lost.append("it says that it failed and not why")
    logs = worlds.logs(report)
    return Run(folder, files.sha(folder / "report.json"), report["source"], report["size"], report["matches"],
               report["probe"], tuple(report[part] for part in PARTS), not lost and not broke, lost,
               broke, str(report.get("error", "")), played, worlds.of(files, folder, logs), logs)


def _killed(files: Files, folder: Path, logs: Path, finished) -> Run:
    """A run without a report: what it was built from, and what it had finished."""
    source = _json(files, folder / "source.json")["source"]
    _clean(source)
    traces = [files.sha(path) for path in sorted(folder.glob("*.jsonl"))]
    try:
        said = finished(folder).get("said")
    except Refused:
        said = None
    ends, lost, broke = worlds.of(files, folder, logs), [], ["its runner was killed"]
    if not ends:
        broke.append("no world of it left an output")
    if said is None:
        broke.append("what it finished can't be read")
    else:
        lost = said["lost"]
        if said["series"]:
            matches = max(3, said["matches"])
            short, more = _series(said["series"], matches, said["matches"] == matches)
            lost, broke = lost + short, broke + more
        broke += [f"finished {', '.join(said['finished']) or 'no case'}"]
        broke += [f"nobody can judge {name}" for name in said["unjudged"]]
        broke += [f"{name} had begun" for name in said["begun"]] + [f"{name} can't be read" for name in said["unread"]]
    return Run(folder, "none", source, 0, 0, False, (False,) * len(PARTS), False, lost, broke, "", len(traces), ends,
               logs)


def _before_any_world(files: Files, folder: Path, logs: Path) -> bool:
    """Whether the runner ended before it had written `source.json`, which it does before its first world."""
    try:
        _json(files, folder / "source.json")
        return False
    except (FileNotFoundError, Refused) as error:
        if "a key is there twice" in str(error):
            return False
        return {path.name for path in folder.iterdir()} <= {"source.json", "source.json.tmp"} and not worlds.of(
            files, folder, logs)


def _plumbing(run: Run, proof: Path, _data: bytes) -> str | None:
    """What this evidence lacks to call the end of the run plumbing: it is the output of one of its worlds. A boot that
    was refused had none, unless one of the run's was there before it."""
    if run.ends:
        fits = proof.resolve().parent == run.logs.resolve() and proof.name in {world.file for world in run.ends}
        return None if fits else f"the output of one of its worlds in {run.logs}"
    return None if run.killed or run.error.startswith(NO_BOOT) else "any world, though no boot of it was refused"


def _worlds(files: Files, run: Run) -> tuple[list[str], Needs]:
    """What stands against the run's worlds, and what each one that crashed or never came up needs."""
    name, bad, named = run.folder.name, [], {}
    if not run.killed:
        named = {f"{case['name']}-Server.log": case["logs"].get("Server.log")
                 for case in _json(files, run.folder / "report.json")["cases"]}
    if run.error.startswith(NO_START) and all(world.up for world in run.ends):
        bad.append(f"{name}: the output of its world that never came up isn't there")
    if (up := sum(world.up for world in run.ends)) < run.cases:
        bad.append(f"{name}: {up} outputs of its worlds in {run.logs}, fewer than its {run.cases} cases")
    there = {path.name: files.sha(path) for path in sorted(run.folder.glob("*-Server.log")) if path.name not in named}
    logs, gone = worlds.kept(files, run.folder, named | there)
    against, needs = worlds.ended(run.ends + logs, run.folder)
    return bad + gone + against, {key: need._replace(why=f"{need.why}; {AFTER}") for key, need in needs.items()}


def _sign(run: Run) -> tuple[tuple[str, ...], Need]:
    """The line that says why a run that broke off is none."""
    why = "; ".join(run.broke)
    if run.killed:
        return ("strand", run.folder.name, "none"), Need(why, proves=partial(_plumbing, run), reasoned=True)
    if run.ends and len(run.ends) <= run.cases and not run.error.startswith(NO_BOOT):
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


def _folders(folders: list[Path]) -> tuple[list[Path], list[str]]:
    """Every run in these folders in its order, and those that are in two of them, or one would count twice."""
    found, bad = {}, []
    for parent in dict.fromkeys(folder.resolve() for folder in folders):
        for run in sorted(parent.glob("*-sota-*")):
            if found.setdefault(run.name, run) != run:
                bad.append(f"{run.name} is in two folders, {found[run.name].parent} and {parent}")
    return [found[name] for name in sorted(found)], bad


def check(files: Files, folders: list[Path], source: dict, realm: Path | None, finished) -> Found:
    """Whether Strand's test passed on the judged build, whose `source` is the one that its sets' report names. A run
    whose report can't be read is this build's, unless the records in its folder name another source commit. One without
    a report was in the realm of the build's others beside it, or else in the sets', whose logs are in `realm`, and
    `finished` asks the judge's own code what it had finished."""
    try:
        judged = _build(source)
    except (KeyError, TypeError) as error:
        return Found([f"strand: nobody knows the judged build ({type(error).__name__}: {error})"], {}, [])
    (runs, bad), same, others, needs, after = _folders(folders), [], [], {}, {}
    for folder in sorted(runs, key=lambda run: not (run / "report.json").exists()):  # those with a report first
        named, unread = _built_from(files, folder)
        if named and judged[0] not in named and all(COMMIT.fullmatch(str(commit)) for commit in named):
            others.append(f"{folder.name} is another build's, {', '.join(commit[:8] for commit in sorted(named))}"
                          f"{''.join(f', and its {name} is unreadable' for name in unread)}")
            continue
        try:
            if (folder / "report.json").exists():
                run = _run(files, folder)
            else:
                homes = {run.logs for run in same if run.folder.parent == folder.parent} or {realm}
                if len(homes) != 1 or None in homes:
                    raise ValueError("no report, and nobody knows its realm")
                [logs] = homes
                if _before_any_world(files, folder, logs):
                    others.append(f"{folder.name} ended before its first world")
                    continue
                run = _killed(files, folder, logs, finished)
            against, wants = _worlds(files, run)
        except UNREAD as error:
            bad.append(f"{folder.name} can't be read: {type(error).__name__}: {error}")
            continue
        same.append(run)
        bad += against
        needs |= wants
        if wants:
            after[folder.name] = "a world of it crashed or never came up"
        if run.lost and run.killed:
            after[folder.name] = f"its runner was killed, and it had lost: {'; '.join(run.lost)}"
        elif run.broke and not run.lost:
            key, need = _sign(run)
            needs[key] = need
    same.sort(key=lambda run: run.folder.name)
    wrong, decides = _decide(same, judged)
    bad += [f"{name}: {why}; {AFTER}" for name, why in sorted(after.items())
            if any(run[:15] <= name[:15] for run in decides)]
    rests = [f"strand {run.folder.name} {run.report} {_said(run, decides)}" for run in same]
    reasons = wrong + bad + others * bool(wrong)
    return Found([f"strand: {why}" for why in reasons], needs, rests + [f"strand {other}" for other in others])
