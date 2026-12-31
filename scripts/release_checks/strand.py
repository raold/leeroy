"""Strand of the Ancients' own registered test (sota-dojo-gate.md, D2), played on the judged build itself: the last
probe, the last 7v7 and the last two full runs each passed, and so did every run since the first of those two.

A pass counts only on the judged build's source commit, core and worldserver, a loss on the same source commit whatever
was built from it, or building again would wipe it out. A run that broke off without a loss is none once a person signs
that it was plumbing, and a crash is no plumbing. Runs of other source commits are named and decide nothing (PM,
2026-12-31)."""
from __future__ import annotations

from functools import partial
from pathlib import Path
import re
from typing import NamedTuple

from . import worlds
from .approvals import Files, Found, Need, Needs

COMMIT = re.compile(r"[0-9a-f]{40}")
HASH = re.compile(r"[0-9a-f]{64}")
REVISIONS = {"source", "core", "playerbots", "dungeonclear"}
# The parts of a run beside its matches, in the runner's order, by the flag that asks for each.
PARTS = dict(negative="sa-negative", switch_off="sa-off", led="sa-led", ab_baseline="ab-normal")
# How the runner begins the error of a boot that was refused before any world, and of a world that never came up.
NO_BOOT = ("the live realm stops SotA acceptance before a boot: ", "fg_game: ", "preflight did not pass: ")
NO_START = "worldserver exited during start"
NO_TOTALS = "pmon totals missing"  # the cost that nobody can judge; any other problem with it is a loss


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
    def plays(self) -> bool:
        """More than the probe."""
        return self.matches > 0 or any(self.parts)

    @property
    def full(self) -> bool:
        return self.size == 15 and self.matches >= 3 and all(self.parts) and not self.probe


def _built_from(files: Files, folder: Path) -> set:
    """Every source commit that the run's report and its source.json name. That one is there from the run's start, so a
    run that was killed has it."""
    named = set()
    for name in ("report.json", "source.json"):
        try:
            named.add(files.json(folder / name)["source"]["revisions"]["source"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return named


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
    if set(source["revisions"]) != REVISIONS or not HASH.fullmatch(source["worldserver_sha256"]) or not all(
            COMMIT.fullmatch(commit) for commit in source["revisions"].values()):
        raise ValueError("no clean commits")
    if re.split(r"[\\/]", report["out"])[-1] != folder.name:
        raise ValueError(f"it was written for {report['out']}")
    if report["planned"] != planned or [case["name"] for case in cases] != planned[:len(cases)]:
        raise ValueError("other cases than planned")
    if any(case["source"] != source for case in cases):
        raise ValueError("a case of another build")
    if any(type(case["ok"]) is not bool or type(case[what]) is not list for case in cases
           for what in ("plumbing_problems", "behavior_problems")):
        raise ValueError("a case without its verdict")


def _losses(report: dict) -> tuple[list[str], list[str]]:
    """What the bots lost in it, and what nobody can judge: a match, or the cost. The series is judged once every match
    of it is."""
    cases = report["cases"]
    lost = [f"{case['name']}: {problem}" for case in cases for problem in case["behavior_problems"]]
    lost += [f"{case['name']}: it failed without saying why" for case in cases
             if not (case["ok"] or case["plumbing_problems"] or case["behavior_problems"])]
    unjudged = [f"nobody can judge {case['name']}" for case in cases if case["plumbing_problems"]]
    if report["size"] == 15 and report["matches"] >= 3 and report["ab_baseline"]:  # as the runner enforces both
        series, cost = report["series"], report["pmon"]
        judged = {case["name"] for case in cases if not case["plumbing_problems"]}
        if not series["ok"] and judged.issuperset(f"sa-normal-{k}" for k in range(1, report["matches"] + 1)):
            lost += [f"series: {problem}" for problem in series["problems"]]
        if not cost["ok"]:
            lost += [f"cost: {problem}" for problem in cost["problems"] if not problem.startswith(NO_TOTALS)]
            if any(problem.startswith(NO_TOTALS) for problem in cost["problems"]):
                unjudged.append("nobody can judge its cost")
    return lost, unjudged


def _run(files: Files, folder: Path) -> Run:
    report = files.json(folder / "report.json")
    _whole(report, folder)
    if (folder / "source.json").exists() and files.json(folder / "source.json")["source"] != report["source"]:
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


def _plumbing(run: Run, proof: Path, _data: bytes) -> str | None:
    """What this evidence lacks to call the end of the run plumbing: it is the output of one of its worlds. A boot that
    was refused had none, unless one of the run's was there before it."""
    if run.ends:
        fits = proof.resolve().parent == run.logs.resolve() and proof.name in {world.file for world in run.ends}
        return None if fits else f"the output of one of its worlds in {run.logs}"
    return None if run.error.startswith(NO_BOOT) else "any world, though no boot of it was refused"


def _worlds(files: Files, run: Run) -> tuple[list[str], Needs]:
    """What stands against the run's worlds. A crash under a run that broke off can't be signed, and one at the end of a
    whole run can, with its cause."""
    name, report = run.folder.name, files.json(run.folder / "report.json")
    bad, needs = worlds.ended(run.ends, run.folder)
    if run.error.startswith(NO_START):
        bad.append(f"{name}: a world ended while it started, and nobody can sign that")
    if run.broke:
        return bad + [f"{name}: a crash is no plumbing, and {file} did not end in order" for _, file, _ in needs], {}
    if len(run.ends) < run.cases:
        bad.append(f"{name}: {len(run.ends)} outputs of its worlds in {run.logs}, fewer than its {run.cases} cases")
    logs, gone = worlds.kept(files, run.folder, {
        f"{case['name']}-Server.log": case["logs"].get("Server.log") for case in report["cases"]})
    more, crashed = worlds.ended(logs, run.folder)
    return bad + gone + more, needs | crashed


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


def check(files: Files, folders: list[Path], source: dict, realm: Path | None, finished) -> Found:
    """Whether Strand's test passed on the judged build, whose `source` is the one that its sets' report names. A run
    whose report can't be read is this build's, unless the records in its folder name another source commit."""
    try:
        judged = _build(source)
    except (KeyError, TypeError) as error:
        return Found([f"strand: nobody knows the judged build ({type(error).__name__}: {error})"], {}, [])
    same, others, bad, needs = [], [], [], {}
    for folder in sorted(folders[0].glob("*-sota-*")):
        named = _built_from(files, folder)
        if named and judged[0] not in named and all(COMMIT.fullmatch(str(commit)) for commit in named):
            others.append(f"{folder.name} is another build's, {', '.join(commit[:8] for commit in sorted(named))}")
            continue
        try:
            run = _run(files, folder)
            against, wants = _worlds(files, run)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            bad.append(f"{folder.name} can't be read: {type(error).__name__}: {error}")
            continue
        same.append(run)
        bad += against
        needs |= wants
        if run.broke and not run.lost:
            needs["strand", folder.name, run.report] = Need("; ".join(run.broke), proves=partial(_plumbing, run))
    wrong, decides = _decide(same, judged)
    rests = [f"strand {run.folder.name} {run.report} " + (
        f"{decides[run.folder.name]} of the judged build" if run.folder.name in decides else
        f"lost: {'; '.join(run.lost)}" if run.lost else "broke off" if run.broke else "passed, and decides nothing")
        for run in same]
    reasons = wrong + bad + others * bool(wrong)
    return Found([f"strand: {why}" for why in reasons], needs, rests + [f"strand {other}" for other in others])
