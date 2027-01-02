"""Whether a world of the build hung: a tick of more than 5 seconds counts like a crash of the server (PM, 2027-01-01).

One that hung may end in order all the same, so nothing else asks about it (the restart test of 2027-01-01, 14:31). The
core writes each tick above 100 ms into the realm's `Ticks.log`, and nothing of a shorter one, so silence there is no
gap. It writes it as the next one begins: a world's last tick and its shutdown are never in that log, and the page says
so. As a world comes up it writes one as a rule, 119 to 947 ms long in the real ones. A world without that line may have
been quicker, or its log lacks it, so it needs a `no_tick` line with a reason. A place of the log that isn't whole
refuses if a world of the build may have run then, and is named if none did.

A world that was killed in the middle of a hang leaves no line of it here. It didn't end in order, so it needs a `crash`
line with its cause. Only the world that the newest restart test killed needs none: for that one the page says how long
its logs had been silent by then, and a person reads it.

The machine's guard holds a world while the owner plays, and then a tick lasts as long as the hold. That is no hang if
no more than 5 seconds of it are left without the hold, and if the world's own process was held. A signed line names a
copy of the guard's events. A hang needs a line of its own for each tick, with its cause.

Only the simpler rule asks this so far. The sets' own rule doesn't yet."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import re
from typing import NamedTuple

from .approvals import Files, Found, Need, Refused, said
from . import worlds

FILE = "Ticks.log"
EVENTS = "holds"  # the kind of line that names the guard's events
HANG_S, SLOW_S = 5.0, 1.0
FIRST = timedelta(minutes=2)  # by then a world that came up has its first line; the real ones within seconds
# What the PM may sign right behind a hold: how soon, after how long a one, and within which time of its own the world
# is back under SLOW_S, for as long again.
BEHIND_S, LONG_S, BACK_S = 60, 600, 120
STAMP = rb"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) "
# The five lines that the core writes of a tick, each whole only with its end.
FORMS = [re.compile(STAMP + line + rb"\r?\n") for line in (
    rb"Update time diff: (\d+)ms with \d+ players online", rb"Last \d+ diffs summary:", rb"\|- Mean: \d+ms",
    rb"\|- Median: \d+ms", rb"\|- Percentiles \(95, 99, max\): \d+ms, \d+ms, \d+ms")]
# What the guard writes while a hold goes on, and what it writes of one realm as that one's is over.
DURING = ("void-not-written", "nothing-open", "still-suspended", "shutdown-put-off")
OF_ONE = ("resume-to-stop", "shut-down", "stuck")
WHY = ("signed only if it was shown that a setting which live has off causes it, or for one right behind a hold if the "
       "PM's four conditions are met. The last two nobody can read here: it was measured again at a later long hold, "
       "and the code that is busy in those seconds is named, so the hold itself is the cause; and the owner has read "
       "on the page, before the go for this dungeon, how long it was and how often, and that their server is never "
       "held")


Seen = list[tuple[Path, list[worlds.World]]]  # the logs folder of a realm, and worlds of it


class Tick(NamedTuple):
    at: str  # when it was over, as the log says it
    ms: int

    @property
    def end(self) -> datetime:
        return datetime.fromisoformat(self.at)

    @property
    def start(self) -> datetime:
        return self.end - timedelta(milliseconds=self.ms)


class Gap(NamedTuple):
    """A place where the log isn't whole. What it lacks there was written between the lines beside it."""
    line: int
    start: datetime
    end: datetime

    def __str__(self) -> str:
        if self.start == self.end:
            return f"{self.line}, at {self.start}"
        start = "its beginning" if self.start == datetime.min else self.start
        return f"{self.line}, between {start} and {'its end' if self.end == datetime.max else self.end}"


class Hold(NamedTuple):
    start: datetime
    end: datetime

    @property
    def length(self) -> float:
        return (self.end - self.start).total_seconds()


def _line(line: bytes) -> tuple[int, re.Match, datetime] | None:
    """Which of the five it is, and its time; None for one that isn't whole."""
    for n, form in enumerate(FORMS):
        if fits := form.fullmatch(line):
            try:
                return n, fits, datetime.fromisoformat(fits[1].decode())
            except ValueError:
                return None
    return None


def ticks(data: bytes) -> tuple[list[Tick], list[Gap]]:
    """Every tick in the log, and every place where it is cut, holds something else or goes back in time."""
    lines, found, gaps = data.splitlines(keepends=True), [], []
    at, due, torn = datetime.min, 0, None  # the last whole line's time, the form that comes next, the first torn line
    for n, line in enumerate(lines, 1):
        if (its := _line(line)) is None:
            torn = torn or n
            continue
        form, fits, now = its
        if torn or form != due or now < at:
            gaps.append(Gap(torn or n, min(at, now), max(at, now)))
        if form == 0:
            found.append(Tick(fits[1].decode(), int(fits[2])))
        at, due, torn = now, (form + 1) % len(FORMS), None
    if torn or due:
        gaps.append(Gap(torn or len(lines) + 1, at, datetime.max))
    return found, gaps


def last(files: Files, logs: Path, start: datetime, end: datetime) -> Tick | None:
    """The last tick by `end` of the world that started at `start`, or None if it wrote none: whether that may be is
    `check`'s to say. Refuses if the log can't tell."""
    try:
        log, gaps = ticks(files.read(logs / FILE))
        why = next((f"it isn't whole at its line {gap}" for gap in gaps if gap.start <= end and start <= gap.end), "")
    except OSError as error:
        log, why = [], type(error).__name__
    if not why and not any(tick.end <= end for tick in log):
        why = f"it has nothing from before {end}"
    if why:
        raise Refused([f"{logs.parent.name}'s {FILE} can't say when the world of {start} last wrote to it: {why}"])
    return next((tick for tick in reversed(log) if start <= tick.end <= end), None)


def _word(event: dict, realm: str) -> str:
    """What this event says of a hold of the realm's world: it begins, goes on or is over. Or only that the guard never
    wrote when it was over: nobody knows since when the world ran then. A word that isn't known here says no more."""
    what = event["event"]
    its = any(one["instance"] == realm and one["kind"] == "world" for one in event["procs"])
    if what in ("suspend", "suspend-late") and its:
        return "begins"
    if what in DURING or what == "suspend-late" or what in ("adopt", "not-resumed") and its:
        return "goes on"  # `not-resumed` names those that it couldn't wake
    if what == "died":
        return "is over" if its else "goes on"
    if what in OF_ONE:
        return "is over" if event.get("instance", realm) == realm else "goes on"
    return "is over" if what in ("resume", "not-resumed") else "nobody knows"


def holds(data: bytes, realm: str) -> list[Hold]:
    """From when to when the guard held this realm's world, by its own events. Raises for a file that isn't whole. A
    hold is over at the first event that may have ended it; one whose end was never written explains nothing."""
    found, since = [], None
    for line in data.decode("utf-8").splitlines():
        event = json.loads(line)
        at, word = datetime.fromtimestamp(event["t"]), _word(event, realm)
        if word == "is over" and since is not None:
            found.append(Hold(since, at))
        if word != "goes on":
            since = at if word == "begins" else None
    return found


def _held(start: datetime, end: datetime, of: list[Hold]) -> float:
    """How many seconds between these two the world was held."""
    return sum(max(0.0, (min(end, hold.end) - max(start, hold.start)).total_seconds()) for hold in of)


def _own(tick: Tick, of: list[Hold]) -> float:
    """The seconds of it in which the world was free to run."""
    return tick.ms / 1000 - _held(tick.start, tick.end, of)


def _by(start: datetime, seconds: float, of: list[Hold]) -> datetime:
    """When the world had had so many seconds of its own since then: what it was held for isn't its own time."""
    end = start + timedelta(seconds=seconds)
    for hold in of:  # in their order, so each one moves the end for those behind it
        if start < hold.end and hold.start < end:
            end += hold.end - max(hold.start, start)
    return end


def _again(tick: Tick, start: datetime, end: datetime, its: list[Tick], of: list[Hold]) -> str:
    """Every hold that began between these two, counted from the end of this tick, or a person would take the seconds
    for the clock's. One may have begun while the world was still busy."""
    said = (f"after {(hold.start - tick.end).total_seconds():.0f} s, for {hold.length:.0f} s" + (
        ", and not back before that" * any(other.start < hold.start < other.end and _own(other, of) > SLOW_S
                                           for other in its)) for hold in of if start <= hold.start < end)
    return f" of its own time (held again {told})" if (told := "; ".join(said)) else ""


def _after(tick: Tick, its: list[Tick], of: list[Hold], last: datetime) -> str:
    """What a person has to know of one that came right behind a hold, or nothing. The log and the events each name a
    second, so one that seems to begin within the hold's last one began with its end."""
    before = [hold for hold in of if hold.end <= tick.start + timedelta(seconds=1)]
    if not before:
        return ""
    gap = max(0.0, (tick.start - before[-1].end).total_seconds())
    soon = gap <= BEHIND_S and before[-1].length >= LONG_S
    until = _by(tick.end, BACK_S, of)
    stays = _by(until, BACK_S, of)
    back = last >= stays and not any(other.start < stays and until < other.end and _own(other, of) > SLOW_S
                                     for other in its)
    return (f", began {gap:.0f} s after a hold of {before[-1].length:.0f} s: within {BEHIND_S} s of one of "
            f"{LONG_S // 60} minutes or more: {'yes' if soon else 'NO'}; back under {SLOW_S:.0f} s within "
            f"{BACK_S // 60} minutes{_again(tick, tick.end, until, its, of)}, for {BACK_S // 60} more"
            f"{_again(tick, until, stays, its, of)}, and it ran on: {'yes' if back else 'NO'}")


def _events(_path: Path, data: bytes) -> str | None:
    try:
        holds(data, "")
    except (ValueError, KeyError, TypeError) as error:
        return f"the guard's own events, each line whole ({type(error).__name__}: {error})"
    return None


def _named(files: Files, signed: Path, realm: str) -> list[Hold] | None:
    """The holds in the file that the signed line names, or None without one. Whether that line fits `signed` says."""
    for _, path, *_ in (words for words in said(files, signed, EVENTS) if len(words) > 1):
        try:
            return holds(files.read(Path(path)), realm)
        except (OSError, ValueError, KeyError, TypeError):
            return []
    return None


class Ran(NamedTuple):
    """What the log has of one world."""
    world: worlds.World
    start: datetime
    up: datetime
    until: datetime  # when the next world of its realm began
    ticks: list[Tick]
    holds: list[Hold]
    first: float | None  # the seconds of the line that it wrote as it came up, without what it was held for


def _ran(world: worlds.World, began: list[str], log: list[Tick], held: list[Hold]) -> Ran:
    start, _ = world.span
    until = next((datetime.strptime(name, worlds.STAMP) for name in began if name > world.began), datetime.max)
    its = [tick for tick in log if start <= tick.end < until]
    of = [hold for hold in held if start <= hold.start < until]  # one before it held another world
    up = start + timedelta(seconds=world.load)
    first = next((_own(tick, of) for tick in its[:1] if (tick.end - up).total_seconds() - _held(
        up, tick.end, of) <= FIRST.total_seconds()), None)
    return Ran(world, start, up, until, its, of, first)


def _silent(of: Ran, others: list[float], blind: bool) -> Need:
    """What a person has to know of a world that came up and wrote no line then."""
    took = (f"and the first line of the build's {len(others)} other worlds in that log says "
            f"{min(others) * 1000:.0f} to {max(others) * 1000:.0f} ms" if others else
            "and no other world of the build has a first line in that log")
    hold = (f"; if the guard held it just then, a `{EVENTS}` line that names the guard's events shows it") * blind
    return Need(f"{FILE} has no line of it within {FIRST.seconds // 60} minutes after it came up, so nobody can say "
                f"whether it hung; it was up for {of.world.stood.total_seconds():.0f} s. The server writes down only "
                f"what lasts more than 100 ms, {took}{hold}", reason="why it didn't hang")


def check(files: Files, seen: Seen, signed: Path) -> Found:
    """Every long tick of these worlds."""
    found = Found([], {(EVENTS,): Need("the guard's own events, a copy, for the ticks in which it held the world",
                                       required=False, proves=_events)}, [])
    slow, held, torn, every = [], [], [], {(logs, world.file): world for logs, its in seen for world in its}
    without = ""
    for logs in sorted({logs for logs, _ in every}):
        realm = logs.parent.name
        try:
            log, gaps = ticks(files.read(logs / FILE))
        except OSError as error:
            found.bad.append(f"{realm}: whether a world of it hung can't be told from its {FILE} "
                             f"({type(error).__name__}: {error})")
            continue
        if (named := _named(files, signed, realm)) is not None:
            without = ", without what the guard held"
        began = sorted(name[1] for path in logs.glob("worldserver-*.out")
                       if (name := worlds.OUTPUT.fullmatch(path.name)))
        its = [_ran(world, began, log, named or []) for (where, _), world in sorted(every.items()) if where == logs]
        for gap in gaps:
            ran = [of.world.file for of in its if gap.start < of.until and of.start <= gap.end]
            found.bad.extend(f"{file}: whether it hung can't be told: {realm}'s {FILE} isn't whole at its line {gap}"
                             for file in ran)
            torn += [f"{realm}'s {FILE} isn't whole at its line {gap}: no world of this build ran then"] * (not ran)
        for of in its:
            file = of.world.file
            if of.world.up and of.first is None:
                if not any(tick.end < of.up for tick in log):
                    found.bad.append(f"{file}: whether it hung can't be told: {FILE} has nothing from before it came "
                                     "up, so it may be cut")
                found.needs["no_tick", file] = _silent(of, [one.first for one in its if one.first is not None],
                                                       named is None)
            if many := sum(_own(tick, of.holds) > SLOW_S for tick in of.ticks):
                slow.append(f"{many} in {file}")
            for tick in (tick for tick in of.ticks if tick.ms > HANG_S * 1000):
                own = _own(tick, of.holds)
                if own <= HANG_S:
                    held.append(f"{tick.at} {tick.ms / 1000:.0f} s in {file}")
                    continue
                part = f", {own:.0f} s of them its own and the rest held by the guard" * (tick.ms / 1000 - own >= 1)
                blind = "" if named is not None else (
                    f"; no `{EVENTS}` line names the guard's events, so nobody can say here whether it held the world")
                found.needs["hang", file, *tick.at.split(), f"{tick.ms}ms"] = Need(
                    f"a tick of {tick.ms / 1000:.1f} s{part}{_after(tick, of.ticks, of.holds, of.world.span[1])}"
                    f"{blind}; a hang counts like a crash of the server; {WHY}", reason="the cause")
    found.rests.append(f"ticks above {SLOW_S:.0f} s in the {len(every)} worlds of this build{without}: "
                       + (", ".join(slow) or "none"))
    if held:
        found.rests.append(f"ticks above {HANG_S:.0f} s that the guard's hold explains: {', '.join(held)}")
    found.rests.extend([*torn, "NOT in that log: each world's last tick, and how long its shutdown took"])
    return found
