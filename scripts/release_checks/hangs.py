"""Whether a world of the build hung: a tick of more than 5 seconds counts like a crash of the server (PM, 2027-01-01).

One that hung may end in order all the same, so nothing else asks about it (the restart test of 2027-01-01, 14:31). The
core writes each tick of 100 ms and more into the realm's `Ticks.log` once it is over, and nothing of a shorter one. So
silence there is no gap, but every world writes one of about half a second as it comes up: a world without that line has
a log that nobody can go by.

A world that was killed in the middle of a hang leaves no line of it here. It didn't end in order, so it needs a `crash`
line with its cause. Only the world that the newest restart test killed needs none: for that one the page says how long
its output had been silent by then, and a person reads it.

The machine's guard holds a world while the owner plays, and then a tick lasts as long as the hold. That is no hang if
no more than 5 seconds of it are left without the hold, and if the world's own process was held. A signed line names a
copy of the guard's events. A hang needs a line of its own for each tick, with its cause."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import re
from typing import NamedTuple

from .approvals import Files, Found, Need, said
from . import worlds

FILE = "Ticks.log"
EVENTS = "holds"  # the kind of line that names the guard's events
HANG_S, SLOW_S = 5.0, 1.0
FIRST = timedelta(minutes=2)  # by then a world that came up has its first line; the real ones within seconds
# What the PM may sign right behind a hold: how soon, after how long a one, and within which time of its own the world
# is back under SLOW_S, for as long again.
BEHIND_S, LONG_S, BACK_S = 60, 600, 120
STAMP = rb"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) "
TICK = re.compile(STAMP + rb"Update time diff: (\d+)ms with \d+ players online")
REST = [re.compile(STAMP + line) for line in (
    rb"Last \d+ diffs summary:", rb"\|- Mean: \d+ms", rb"\|- Median: \d+ms",
    rb"\|- Percentiles \(95, 99, max\): \d+ms, \d+ms, \d+ms")]
GOES_ON = {"suspend-late", "adopt", "void-not-written", "nothing-open", "not-resumed", "still-suspended"}
WHY = ("signed only if it was shown that a setting which live has off causes it, or for one right behind a hold if the "
       "PM's four conditions are met. The last two nobody can read here: that the hold itself is the cause was shown, "
       "with the code that is busy then, and the owner has read how long and how often")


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


class Hold(NamedTuple):
    start: datetime
    end: datetime

    @property
    def length(self) -> float:
        return (self.end - self.start).total_seconds()


def ticks(data: bytes) -> list[Tick]:
    """Every tick in the log. Raises for one that is cut or holds anything else: then nobody knows what it lacks."""
    lines, found = data.replace(b"\r\n", b"\n").split(b"\n"), []
    if lines.pop():
        raise ValueError("its last line is cut")
    forms = [TICK, *REST]
    for n, line in enumerate(lines):
        fits = forms[n % len(forms)].fullmatch(line)
        if fits is None:
            raise ValueError(f"line {n + 1} isn't the one that belongs there")
        at = fits[1].decode()
        if n % len(forms) == 0:
            if found and at < found[-1].at:
                raise ValueError(f"line {n + 1} is from before the line above it")
            found.append(Tick(at, int(fits[2])))
    if len(lines) % len(forms):
        raise ValueError("its last entry is cut")
    return found


def holds(data: bytes, realm: str) -> list[Hold]:
    """From when to when the guard held this realm's world, by its own events. Raises for a file that isn't whole. A
    hold is over at the first event that may have ended it; one without an end explains nothing."""
    found, since = [], None
    for line in data.decode("utf-8").splitlines():
        event = json.loads(line)
        at, what = datetime.fromtimestamp(event["t"]), event["event"]
        held = any(one["instance"] == realm and one["kind"] == "world" for one in event["procs"])
        if what in ("suspend", "suspend-late") and held and since is None:
            since = at
        elif what not in GOES_ON and since is not None:
            found.append(Hold(since, at))
            since = None
    return found


def _held(start: datetime, end: datetime, of: list[Hold]) -> float:
    """How many seconds between these two the world was held."""
    return sum(max(0.0, (min(end, hold.end) - max(start, hold.start)).total_seconds()) for hold in of)


def _own(tick: Tick, of: list[Hold]) -> float:
    """The seconds of it in which the world was free to run."""
    return tick.ms / 1000 - _held(tick.start, tick.end, of)


def _after(tick: Tick, its: list[Tick], of: list[Hold], last: datetime) -> str:
    """What a person has to know of one that came right behind a hold, or nothing. The log and the events each name a
    second, so one that seems to begin within the hold's last one began with its end."""
    before = [hold for hold in of if hold.end <= tick.start + timedelta(seconds=1)]
    if not before:
        return ""
    gap = max(0.0, (tick.start - before[-1].end).total_seconds())
    soon = gap <= BEHIND_S and before[-1].length >= LONG_S
    until = tick.end + timedelta(seconds=BACK_S)
    while (more := timedelta(seconds=BACK_S + _held(tick.end, until, of))) > until - tick.end:
        until = tick.end + more  # what it was held for isn't its own time
    stays = until + timedelta(seconds=BACK_S)
    back = last >= stays and not any(other.start < stays and until < other.end and _own(other, of) > SLOW_S
                                     for other in its)
    return (f", began {gap:.0f} s after a hold of {before[-1].length:.0f} s: within {BEHIND_S} s of one of "
            f"{LONG_S // 60} minutes or more: {'yes' if soon else 'NO'}; back under {SLOW_S:.0f} s within "
            f"{BACK_S // 60} minutes, for {BACK_S // 60} more, and it ran on: {'yes' if back else 'NO'}")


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


def check(files: Files, seen: Seen, signed: Path) -> Found:
    """Every long tick of these worlds."""
    found = Found([], {(EVENTS,): Need("the guard's own events, a copy, for the ticks in which it held the world",
                                       required=False, proves=_events)}, [])
    slow, held, every = [], [], {(logs, world.file): world for logs, its in seen for world in its}
    for logs in sorted({logs for logs, _ in every}):
        realm = logs.parent.name
        try:
            log = ticks(files.read(logs / FILE))
        except (OSError, ValueError) as error:
            found.bad.append(f"{realm}: whether a world of it hung can't be told from its {FILE} "
                             f"({type(error).__name__}: {error})")
            continue
        named = _named(files, signed, realm)
        began = sorted(name[1] for path in logs.glob("worldserver-*.out")
                       if (name := worlds.OUTPUT.fullmatch(path.name)))
        for world in (world for (where, _), world in sorted(every.items()) if where == logs):
            start, last = world.span
            until = next((datetime.strptime(name, worlds.STAMP) for name in began if name > world.began), datetime.max)
            its = [tick for tick in log if start <= tick.end < until]
            of = [hold for hold in named or [] if start <= hold.start < until]  # one before it held another world
            up = start + timedelta(seconds=world.load)
            if world.up and not any((tick.end - up).total_seconds() - _held(up, tick.end, of) <= FIRST.total_seconds()
                                    for tick in its[:1]):
                found.bad.append(f"{world.file}: whether it hung can't be told: {FILE} has no line of it within "
                                 f"{FIRST.seconds // 60} minutes after it came up, and every world writes one")
            if many := sum(tick.ms > SLOW_S * 1000 for tick in its):
                slow.append(f"{many} in {world.file}")
            for tick in (tick for tick in its if tick.ms > HANG_S * 1000):
                own = _own(tick, of)
                if own <= HANG_S:
                    held.append(f"{tick.at} {tick.ms / 1000:.0f} s")
                    continue
                part = f", {own:.0f} s of them its own and the rest held by the guard" * (tick.ms / 1000 - own >= 1)
                blind = "" if named is not None else (
                    f"; no `{EVENTS}` line names the guard's events, so nobody can say here whether it held the world")
                found.needs["hang", world.file, *tick.at.split(), f"{tick.ms}ms"] = Need(
                    f"a tick of {tick.ms / 1000:.1f} s{part}{_after(tick, its, of, last)}{blind}; a hang counts like a "
                    f"crash of the server; {WHY}", reason="the cause")
    found.rests.append(f"ticks above {SLOW_S:.0f} s in the {len(every)} worlds of this build: "
                       + (", ".join(slow) or "none"))
    if held:
        found.rests.append(f"ticks above {HANG_S:.0f} s that the guard's hold explains: {', '.join(held)}")
    return found
