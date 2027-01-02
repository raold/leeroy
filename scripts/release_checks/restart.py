"""The restart test with bots inside: its run folder, what its evidence says, and how its worlds ended.

It kills a world on purpose, and a world belongs to the last run's folder before it. So the test has a folder of its own
kind, made before its first world starts, or that world would be one of the sets' or of Strand's (PM, 2026-12-31)."""
from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
import re

from . import hangs, worlds
from .approvals import Files, Found, Need, Refused
from .dungeons import BEFORE_ANY_BOSS

CASES = ("R1", "R2", "R3", "R4")
KILLED = "R3"  # the case whose world is killed
STOOD, STARTS = timedelta(minutes=15), 4  # for how long a world stands after each start, and how many starts there are
FILE = "restart.txt"
STEPS = "steps.txt"  # what the test wrote down as it went
# its lines, each world's with its name in front
UP = re.compile(rf"{worlds.TIME} (\S+): up, (\S+)")
KILL = re.compile(rf"({worlds.TIME}) (\S+) .*: the process is killed\b")
STOP = re.compile(rf"({worlds.TIME}) (\S+) .*: (server shutdown \d+)")
CALLED_OFF = re.compile(rf"{worlds.TIME} (\S+) \S+ s: called off: ")
GONE = re.compile(rf"({worlds.TIME}) not running")
CLEAR_LOG = "DungeonClear.log"  # what dungeon-clear writes as its groups play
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


def _stops(lines: list[str]) -> tuple[list[tuple[re.Match, str]], list[re.Match]]:
    """Each order to stop with the time when its world was gone, and the orders after which nobody knows that. One that
    was called off is none: the next pull does that, and the test stops the world after the next boss (PM, 2027-01-01).
    The test watches on while a world stops, so a slow tick or a hold may stand in between."""
    done, lost, order = [], [], None
    for line in lines:
        stop = STOP.fullmatch(line)
        if order and (gone := GONE.fullmatch(line)):
            done.append((order, gone[1]))
            order = None
        elif order and (off := CALLED_OFF.match(line)) and off[1] == order[2]:
            order = None
        elif stop or KILL.match(line) or UP.fullmatch(line):
            lost += [order] if order else []
            order = stop
    return done, lost + ([order] if order else [])


def _steps(files: Files, folder: Path, text: str) -> tuple[str, str, datetime]:
    """How long each world took from the order to stop until its process was gone, and the output of the one that was
    killed, and when, by the test's own record. The core writes down neither the last tick of a world nor its shutdown,
    so a hang there shows only here (PM, 2027-01-01). Refuses for a record that lacks a piece of it."""
    try:
        said = files.read(folder / STEPS).decode("utf-8", "replace")
    except OSError as error:
        raise Refused([f"{folder.name}/{STEPS}: it can't be read whole ({type(error).__name__})"]) from error
    lines, named = said.splitlines(), {case: _named(text, case) for case in CASES}
    stops, lost = _stops(lines)
    kills = [kill for line in lines if (kill := KILL.match(line))]
    came = {up[1]: up[2] for line in lines if (up := UP.fullmatch(line))}
    lacks = [f"when {stop[2]} was gone after `{stop[3]}`" for stop in lost]
    if len(kills) != 1:
        lacks.append(f"one kill, not {len(kills)}")
    lacks += [f"a kill of the world that its {KILLED} line names, not of {kill[2]}" for kill in kills
              if came.get(kill[2]) not in named[KILLED]]
    lacks += [f"the start of {name}" for name in sorted(set().union(*named.values()) - {*came.values()})]
    ended = {its[2] for its in [*(stop for stop, _ in stops), *lost, *kills]}
    lacks += [f"the end of {world}" for world in came if world not in ended]
    if said and not said.endswith("\n"):
        lacks.append("the end of its last line")
    if lacks:
        raise Refused([f"{folder.name}/{STEPS}: it can't be read whole, it lacks {'; '.join(lacks)}"])
    took = (f"{stop[2]} {(datetime.fromisoformat(gone) - datetime.fromisoformat(stop[1])).total_seconds():.0f} s "
            f"after `{stop[3]}`" for stop, gone in stops)
    return (f"from the order to stop until the process was gone, by its {STEPS}: {', '.join(took)}",
            came[kills[0][2]], datetime.fromisoformat(kills[0][1]))


def _signs(files: Files, realm: Path, name: str, at: datetime) -> list[tuple[datetime, str]]:
    """When the world of this output last wrote something before it was killed, and where. dungeon-clear's log isn't one
    of the files that have to stay the same: the next world writes on in it."""
    found = [(datetime.fromtimestamp(int((realm / name).stat().st_mtime)), "its output")]
    if tick := hangs.last(files, realm, datetime.strptime(worlds.OUTPUT.fullmatch(name)[1], worlds.STAMP), at):
        found.append((tick.end, hangs.FILE))
    try:
        with open(realm / CLEAR_LOG, encoding="utf-8", errors="replace") as log:
            last = max((line[:19] for line in log if re.match(worlds.TIME, line) and line[:19] <= str(at)), default="")
        found += [(datetime.fromisoformat(last), CLEAR_LOG)] if last else []
    except FileNotFoundError:
        pass
    return found


def _silent(files: Files, realm: Path, name: str, at: datetime) -> str:
    """For how long the world that was killed on purpose had written nothing by then. If it hung, nothing else shows it,
    so a person gets the number to read (PM, 2027-01-01). Nothing if its output is gone: then the test lacks that."""
    if not (realm / name).is_file():
        return ""
    last, where = max(_signs(files, realm, name, at), key=lambda sign: sign[0])
    silent = max(0, (at - last).total_seconds())  # the test notes the kill just before it kills
    return f"killed on purpose at {at}, {silent:.0f} s after its last sign of life, in {where}"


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
    if dumps := worlds.dumps(files, folder, realm):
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
            told = text.splitlines()
            try:
                stops, *killed = _steps(files, newest, text)
                told += [stops, _silent(files, realm, *killed)]
            except Refused as error:
                found.bad.extend(error.reasons)
            found.rests.extend(f"restart test: {line.strip()}" for line in told if line.strip())
        found.needs["restart",] = Need(_why(dungeon), file=FILE, proves=partial(
            _lacks, files, source, realm, newest, before))
        found.needs.update({("restart_run", path.name): Need(f"another restart test since {before}",
                                                              reason="what became of it") for path in older})
    return found


def read(files: Files, folder: Path, of: Path) -> Found:
    """What the release will say of this finished test, by the same code. `of` is a run of the same build whose report
    names it and the realm. A hang in one of its worlds isn't asked for here, since that takes the signed lines."""
    if not (name := re.fullmatch(r"\d{8}_\d{6}-([a-z0-9]+)-restart", folder.name)):
        raise Refused([f"{folder.name}: a restart test's folder is <date>_<time>-<dungeon>-restart"])
    try:
        report = files.record(of / "report.json")
        realm = worlds.logs(report)
    except UNREAD as error:
        raise Refused([f"{of.name}: no report that names its realm ({type(error).__name__}: {error})"]) from error
    found = since(files, folder.parent, realm, report.get("source"), name[1], of.name[:15], of.name[:15], of.name)
    if lacks := found.needs.pop(("restart",)).proves(folder / FILE, files.read(folder / FILE)):
        found.bad.append(f"{folder.name}/{FILE}: it lacks {lacks}")
    return found
