"""The restart test with bots inside: its run folder, what its evidence says, and how its worlds ended.

It kills a world on purpose, and a world belongs to the last run's folder before it. So the test has a folder of its own
kind, made before its first world starts, or that world would be one of the sets' or of Strand's (PM, 2026-12-31)."""
from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
import re

from . import worlds
from .approvals import Files, Found, Need, Refused
from .dungeons import BEFORE_ANY_BOSS

CASES = ("R1", "R2", "R3", "R4")
KILLED = "R3"  # the case whose world is killed
STOOD, STARTS = timedelta(minutes=15), 4  # for how long a world stands after each start, and how many starts there are
FILE = "restart.txt"
STEPS = "steps.txt"  # what the test wrote down as it went
KILL = re.compile(r"(?m)^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) .*: the process is killed\b")
WHY = ("the restart test with bots inside, whose lines are above; NOT checked by this script: that no bot was loaded "
       "twice, {way}, and whether a world was held: that time isn't taken off its 15 minutes")
UNREAD = (OSError, ValueError, KeyError, TypeError, AttributeError)


def _build(source: dict, text: str) -> str | None:
    """What the evidence lacks to name the judged build: its binary, or every commit of it. Whether the sets name them
    all is their own check's to say."""
    named = set(re.findall(r"\b[0-9a-f]{40}(?:[0-9a-f]{24})?\b", text))
    revisions = source.get("revisions") or {}
    if source.get("worldserver_sha256") in named or set(revisions.values()) <= named:
        return None
    return "the build it ran on: its worldserver's sha256, or each of its commits"


def _cases(text: str) -> str | None:
    """A second line of a case may say something else than the first, also one that is cut off."""
    for case in CASES:
        lines = [line for line in text.splitlines() if re.search(rf"\b{case}\b", line)]
        if len(lines) != 1 or not re.match(rf"{case} passed\b", lines[0]) or (
                re.search(r"\bfail(?:ed|s|ure)?\b", text, re.I)):
            return f"one line that names {case}, which begins with \"{case} passed\", and none that says it failed"
    return None


def _named(text: str, case: str) -> set[str]:
    """The outputs in the line of this case."""
    return {name[0] for line in text.splitlines() if line.startswith(f"{case} ")
            for name in worlds.OUTPUT.finditer(line)}


def _silent(files: Files, folder: Path, realm: Path, text: str) -> str:
    """For how long the world that was killed on purpose had written nothing by then. If it hung, nothing else shows it,
    so a person gets the number to read (PM, 2027-01-01)."""
    try:
        [at] = KILL.findall(files.read(folder / STEPS).decode("utf-8", "replace"))
        [name] = _named(text, KILLED)
        silent = datetime.strptime(at, "%Y-%m-%d %H:%M:%S").timestamp() - int((realm / name).stat().st_mtime)
    except (OSError, ValueError):
        return (f"NOT known is how long the killed world had been silent by then: that takes the one time of the kill in "
                f"its {STEPS} and the one output in its {KILLED} line")
    return f"killed on purpose at {at}, its output's last line {silent:.0f} s before"


def _worlds(files: Files, folder: Path, realm: Path, text: str) -> str | None:
    """What stands against its worlds: only the one that was killed didn't end in order, and one came up after it. Each
    case names its own, since an output that is gone may have been a crash. A world that nobody names came later. Each
    start of the test, all but the first world's, is watched for 15 minutes."""
    its = worlds.of(files, folder, realm)
    named = {case: _named(text, case) for case in CASES}
    said = named[KILLED]
    killed = [world for world in its if world.file in said]
    if len(killed) != 1 or not killed[0].up or killed[0].ended:
        return (f"in its {KILLED} line the output of the one world that it killed, worldserver-<date>_<time>.out, one "
                f"that began in the time of {folder.name}")
    if dumps := worlds.dumps(folder, realm):
        return f"a time in which no world crashed: {', '.join(dumps)}"
    if killed[0].broke:
        return f"a world that somebody killed: {killed[0].file} says itself why it ended"
    if bad := [world.file for world in its if world is not killed[0] and not (world.up and world.ended)]:
        return f"worlds that came up and ended in order, but for the killed one: {', '.join(bad)}"
    if not any(world.began > killed[0].began for world in its):
        return f"a world that came up after the killed one, {killed[0].file}"
    if gone := [case for case in CASES if not named[case]] + sorted(
            set().union(*named.values()) - {world.file for world in its}):
        return f"in the line of each case the outputs of its worlds, and those in its time: see {', '.join(gone)}"
    stood = [world for world in its[1:] if world.stood >= STOOD]
    if len(stood) < STARTS or killed[0] not in stood:
        return ("after its first world at least four that stood for 15 minutes, the killed one among them: "
                f"{len(stood)} did, from when they were up to the last write of their outputs")
    return None


def _lacks(files: Files, source, realm: Path, newest: Path, before: str, path: Path, data: bytes) -> str | None:
    if path.parent.resolve() != newest.resolve():
        return f"the newest restart test since {before}, {newest.name}"
    text = data.decode("utf-8", "replace")
    try:
        return _build(source, text) or _cases(text) or _worlds(files, newest, realm, text)
    except UNREAD as error:  # a source that is damaged refuses in the sets' own check too
        return f"a report of the sets and worlds that can be read ({type(error).__name__}: {error})"


def is_one(folder: Path, dungeon: str) -> bool:
    return bool(re.fullmatch(rf"\d{{8}}_\d{{6}}-{re.escape(dungeon)}-restart", folder.name))


def first(runs: Path, dungeon: str, last: str) -> str:
    """When the first restart test since `last` began, or "9"."""
    return min((path.name[:15] for path in runs.iterdir() if is_one(path, dungeon) and path.name[:15] > last),
               default="9")


def _why(dungeon: str) -> str:
    return WHY.format(way=BEFORE_ANY_BOSS.get(dungeon, "the way to the first boss"))


def _none(dungeon: str, before: str) -> Found:
    whose = f"{before}'" if before.endswith("s") else f"{before}'s"
    none = (f"a folder <date>_<time>-{dungeon}-restart beside {whose}, made after them and before its first world "
            "started")
    return Found([], {("restart",): Need(_why(dungeon), file=FILE, proves=lambda path, data: none)}, [])


def check(files: Files, run: Path, report: dict, dungeon: str) -> Found:
    """The line of the newest restart test since the last world of the sets in `run` ended, and one for each before it:
    one failure stops the release, so another try stands beside it for the PM to read. One between the stimuli and the
    end of the sets changed the characters that they played on. A folder that only looks like a test's refuses, or a
    second try under another name would go by in silence."""
    try:
        realm, began = worlds.logs(report), [worlds.stamp(session["started_at"])
                                             for session in files.record(run / "state.json")["sessions"]]
        last = max(began + [worlds.stamp(world.last) for world in worlds.of(files, run, realm, began)])
        stimuli = worlds.FOLDER.match(report["stimuli_report"])[0]
    except (Refused, *UNREAD):
        return _none(dungeon, "the sets")  # the sets' own check says so
    return since(files, run.parent, realm, report.get("source"), dungeon, stimuli, last)


def since(files: Files, runs: Path, realm: Path, source, dungeon: str, stimuli: str, last: str,
          before: str = "the sets") -> Found:
    """The same for what ended at `last`, whatever it was: `before` names it, and `stimuli` is when the run began that
    it all rests on."""
    found = _none(dungeon, before)
    like = [path for path in sorted(runs.iterdir()) if path.is_dir() and re.search(
        rf"(?<![a-z0-9]){re.escape(dungeon)}(?![a-z0-9]).*restart", path.name, re.I)]
    there = [path for path in like if is_one(path, dungeon)]
    found.bad.extend(f"{path.name}: it looks like a restart test, and one is a folder <date>_<time>-{dungeon}-restart"
                     for path in like if path not in there and not (
                         worlds.FOLDER.match(path.name) and path.name[:15] < stimuli))
    found.bad.extend(f"{path.name}: a restart test between the stimuli and the end of {before}" for path in there
                     if stimuli < path.name[:15] <= last)
    if tests := [path for path in there if path.name[:15] > last]:
        *older, newest = tests
        if (newest / FILE).is_file():
            text = files.read(newest / FILE).decode("utf-8", "replace")
            found.rests.extend(f"restart test: {line.strip()}" for line in [
                *text.splitlines(), _silent(files, newest, realm, text)] if line.strip())
        found.needs["restart",] = Need(_why(dungeon), file=FILE, proves=partial(
            _lacks, files, source, realm, newest, before))
        found.needs.update({("restart_run", path.name): Need(f"another restart test since {before}",
                                                              reason="what became of it") for path in older})
    return found
