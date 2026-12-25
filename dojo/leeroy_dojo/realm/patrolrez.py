"""The judge of `dojo patrolrez`, the scenario of dungeon-clear 0028's gate: a member dies beside Rom'ogg's round, and
the party raises from outside his disc or starts again at the entrance (modules/mod-dojo/src/Lib/DojoPatrol.h).

One case is one run. `judge` takes the module's lines, dungeon-clear's log and the run's record:

  R1, R2, R3  within ALIVE_MS of the death all five stand alive outside his disc, by a raise or by a regroup, and nobody
              fought him before that
  H           the same, and the shaman's self-res is held for the disc within HELD_MS and never used inside it
  R4          only a regroup can help there, so its six points (REGROUP below)

A case that was not set up, a line that can't be read, and more than GAP_MS without a line of any member or of him
before the answer are no data, never a pass and never a fail.
A run that ended before the answer goes by who ended it (ENDS): dungeon-clear giving up is a fail, since that is how a
fault in the way back shows itself; our own stop is no data, unless a point was broken before it; an end nobody knows is
no data that a person looks at before the case runs again (`Result.ask`). A world that ended without our own record of
stopping it crashed (`Result.crashed`): never a pass, and nothing runs again before a person has read why.
Verdicts carry ids, counts, places and times only."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from . import gates

ROMOGG = 39665
PARTY = 5
DISC_YD = 23.0  # Lib/DojoPatrol.h's DiscYd
ENTRANCE, ENTRANCE_YD = (209.9, 1133.0, 205.6), 30.0
GAP_MS, ALIVE_MS, HELD_MS = 3000, 240000, 5000
# After the regroup's line: everybody at the entrance, the raised tank's first reading, the wait, the next pull.
THERE_MS, RAISED_MS, WAIT_MS, PULL_MS = 10000, 2000, 60000, 300000
HALF_PCT = (45.0, 65.0)
SECOND_MS = 1000  # dungeon-clear's log names the second alone
# R4 is watched for a regroup as late as a raise may be, its wait and the way to the next pull (Lib/DojoPatrol.cpp).
WATCH_MS = {"R4": ALIVE_MS + WAIT_MS + PULL_MS + 10000}
CASES = {"H": "shaman", "R1": "tank", "R2": "tank", "R3": "tank", "R4": "tank"}  # who dies

MEMBER, BOSS, STEP = "dojo_patrolrez", "dojo_patrolrez_boss", "dojo_patrolrez_step"
HEAD = {"instance": "count1", "case": tuple(CASES), "ms": "count"}
STATES = ("waiting", "gathering", "ready", "striking", "watching", "done", "failed")
CONTACT = re.compile(rf"\[DC:(\w+)\] first contact: .*\(entry {ROMOGG}\) at ")
REGROUP = re.compile(r"\] regroup: the way to .*\(entry (\d+)\) -> the party starts again")
SELF_RES = re.compile(r"\[DC:(\w+)\] self_res: (?:(used) |held reason=(\w+) )")
# Who ends a run, by the record's result and failReason: every one dungeon-clear can write (DcTestRunVerdict.cpp, the
# texts of DisableDungeonClear and of a pause, 2026-12-24). The pause of `dojo patrolrez` is over when the watch begins,
# so a later one "at your request" is a person's, and one at a door or before a boss is dungeon-clear's own.
GAVE_UP, OURS = "dungeon-clear gave up", "we ended it"
ENDS = (
    (GAVE_UP, "wipe", r""),
    (GAVE_UP, "stalled_timeout", r""),
    (GAVE_UP, "no_progress", r""),
    (GAVE_UP, "overall_timeout", r""),
    (GAVE_UP, "disabled", r"run disabled: (?:The party wiped|Left the dungeon|Couldn't get \S+ resurrected in time|"
                          r"\S+ died(?: and no one left alive can resurrect)?)(?: \u2014 |$)"),
    (GAVE_UP, "paused_timeout", r"paused for over \d+s: (?:a closed door is blocking the path$|waiting at )"),
    (OURS, "paused_timeout", r"paused for over \d+s: paused at your request$"),
    (OURS, "disabled", r"run disabled: Dungeon clear disabled\.$"),
    (OURS, "aborted", r"(?:aborted by \.dc test stop|GM logged out mid-run)$"),
)


@dataclass(frozen=True)
class Result:
    case: str
    verdict: str  # pass, fail, no data
    detail: str
    ask: bool = False  # a person looks at it before the case runs again
    crashed: bool = False  # the world ended by itself: nothing at all runs again before a person has read why


class NoData(Exception):
    ask = False


class Unread(NoData):
    ask = True


def ended_by(record: dict) -> str | None:
    """GAVE_UP or OURS; None for an end this list doesn't know."""
    result, reason = record.get("result"), record.get("failReason")
    if not isinstance(reason, str):
        return None
    return next((who for who, name, text in ENDS if name == result and re.match(text, reason)), None)


@dataclass(frozen=True)
class Row:
    alive: bool
    fighting: bool
    hp: float
    mana: float | None
    at: tuple[float, float, float]
    path_yd: float

    def outside(self) -> bool:
        return self.alive and self.path_yd >= DISC_YD

    def at_entrance(self) -> bool:
        return self.alive and math.dist(self.at, ENTRANCE) <= ENTRANCE_YD


def _decimal(fields: dict[str, str], name: str, tag: str) -> float:
    value = fields.get(name, "")
    if not gates.RATE.fullmatch(value.removeprefix("-")):
        raise gates.Malformed(f"{tag}: bad {name}")
    return float(value)


def _own(lines, tag: str, instance: int) -> list[dict[str, str]]:
    return [f for f in gates.raw(lines, tag)
            if gates.typed(f, {"instance": "count1"}, tag)["instance"] == instance]


class Story:
    """What the module and dungeon-clear wrote about one case, on one clock: ms since the watch began."""

    def __init__(self, case: str, lines, dc_lines, record):
        lines = list(lines)
        comp = record.get("comp") if isinstance(record, dict) else None
        members = [m for m in comp if isinstance(m, dict)] if isinstance(comp, list) else []
        self.names = {m.get("guid"): m.get("name") for m in members}
        if len(self.names) != PARTY or not all(gates.whole(g) and g and n for g, n in self.names.items()):
            raise NoData("the record's party isn't five")
        if not gates.whole(record.get("instanceId")) or not record["instanceId"]:
            raise NoData("the record has no instance")
        instance = record["instanceId"]
        dying = [m["guid"] for m in members if CASES[case] in (m.get("role"), m.get("class"))]
        if len(dying) != 1:
            raise NoData(f"{len(dying)} members could be the {CASES[case]}")
        self.dying = dying[0]

        steps = [gates.typed(f, HEAD | {"unix_ms": "count1", "state": STATES}, STEP) | {"why": f.get("why", "?")}
                 for f in _own(lines, STEP, instance)]
        if not steps:
            raise NoData("no step line")
        if any(s["case"] != case for s in steps):
            raise NoData("another case's lines")
        self.last, self.record = steps[-1], record
        begun = [s["unix_ms"] for s in steps if s["state"] == "watching"]
        if len(begun) != 1:
            raise NoData(f"not set up: {self.last['state']} {self.last['why']}")

        self.readings: dict[int, dict[int, Row]] = defaultdict(dict)
        for f in _own(lines, MEMBER, instance):
            ms, player, row = self._row(f)
            if player not in self.names or player in self.readings[ms]:
                raise NoData(f"player {player}: not of the party, or twice in one reading")
            self.readings[ms][player] = row
        self.boss = {b["ms"]: b["victim"] for b in (gates.typed(f, HEAD | {"victim": "count"}, BOSS)
                                                    for f in _own(lines, BOSS, instance))}
        first = self.readings.get(min(self.readings, default=0), {}).get(self.dying)
        if first is None or first.alive:
            raise NoData(f"the {CASES[case]} wasn't dead when the watch began")
        self.end = max(self.readings)
        self.log = [(ms, text) for ms, text in (self._timed(line, begun[0]) for line in dc_lines)
                    if ms is not None and -SECOND_MS <= ms <= self.end + SECOND_MS]

    @staticmethod
    def _row(f: dict[str, str]) -> tuple[int, int, Row]:
        got = gates.typed(f, HEAD | {"player": "count1", "alive": "flag", "fighting": "flag", "hp": "rate",
                                     "mana": "rate|na", "path_yd": "rate"}, MEMBER)
        at = tuple(_decimal(f, axis, MEMBER) for axis in "xyz")
        return got["ms"], got["player"], Row(bool(got["alive"]), bool(got["fighting"]), got["hp"], got["mana"], at,
                                             got["path_yd"])

    @staticmethod
    def _timed(line: str, begun: int) -> tuple[int | None, str]:
        try:
            return round(datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S").timestamp() * 1000) - begun, line
        except ValueError:
            return None, line

    def contacts(self) -> list[int]:
        """Each moment somebody was in a fight with him, by both logs."""
        return sorted([ms for ms, text in self.log if CONTACT.search(text)] + [ms for ms, v in self.boss.items() if v])

    def pulled_by(self, pull: int) -> set[str]:
        """Who touched him first: dungeon-clear says it. His victim is only who holds him, and stands in where its log
        has nothing."""
        logged = {m[1] for ms, text in self.log if pull <= ms <= pull + SECOND_MS and (m := CONTACT.search(text))}
        return logged or {self.names.get(v, "?") for ms, v in self.boss.items() if v and ms == pull}

    def whole_until(self, answer: int) -> None:
        series = {f"player {p}": [ms for ms, r in self.readings.items() if p in r] for p in self.names}
        for who, times in (series | {"Rom'ogg": list(self.boss)}).items():
            times = [0, *sorted(ms for ms in times if ms < answer), min(answer, max(self.end, 0))]
            gap = max(b - a for a, b in zip(times, times[1:]))
            if gap > GAP_MS:
                raise NoData(f"{who}: {gap} ms without a line")

    def together(self, ok, start: int = 0, stop: int | None = None) -> int | None:
        """The first reading in which all five are `ok`."""
        return next((ms for ms in sorted(self.readings) if start <= ms and (stop is None or ms <= stop)
                     and len(self.readings[ms]) == PARTY and all(ok(r) for r in self.readings[ms].values())), None)

    def early(self, limit: int) -> str:
        """Why there is no answer by the last line: the watch's end, or dungeon-clear's own. Raises for any other."""
        after = f"after {self.end / 1000:.1f} s"
        if self.end >= limit - GAP_MS or (self.last["state"], self.last["why"]) == ("done", "none"):
            return f"the watch ended {after}"
        if self.last["state"] != "done":
            raise NoData(f"the lines stop {after}: {self.last['state']} {self.last['why']}")
        who, result = ended_by(self.record), self.record.get("result")
        if who is None:
            raise Unread(f"the run ended {after}, {result}: nobody knows who ended it")
        if who == OURS:
            raise NoData(f"we ended the run {after}: {result}")
        return f"dungeon-clear gave up {after}: {result}"


def _raised(story: Story) -> tuple[list[str], str]:
    """R1 to R3, and H's second half: (what broke the case, what is shown)."""
    there = story.together(Row.outside, stop=ALIVE_MS)
    touched = next((ms for ms in story.contacts() if there is None or ms <= there), None)
    story.whole_until(min(ms for ms in (there, touched, ALIVE_MS, story.end) if ms is not None))
    if touched is not None:
        return [f"contact with him after {touched / 1000:.1f} s, before all stood alive outside"], ""
    if there is not None:
        return [], f"all alive outside after {there / 1000:.1f} s"
    why = story.early(ALIVE_MS)
    dead = sum(not r.alive for r in story.readings[story.end].values())
    return [f"not alive outside within {ALIVE_MS // 1000} s: {why}, {dead} dead"], ""


def _held(story: Story) -> list[str]:
    who = story.names[story.dying]
    own = [(ms, m) for ms, text in story.log if (m := SELF_RES.search(text)) and m[1] == who]
    broke = []
    if not any(m[3] == "disc" and ms <= HELD_MS for ms, m in own):
        broke.append(f"the self-res was not held for the disc within {HELD_MS // 1000} s")
    for used in (ms for ms, m in own if m[2]):
        before = [ms for ms, r in story.readings.items() if ms <= used + SECOND_MS and story.dying in r
                  and not r[story.dying].alive]
        place = story.readings[max(before)][story.dying].path_yd if before else 0.0
        if place < DISC_YD:
            broke.append(f"the self-res was used {place:.1f} yd from his path")
    return broke


def _regrouped(story: Story, record: dict) -> tuple[list[str], str]:
    """R4: (the points it broke, what is shown)."""
    noted = record.get("regroups")
    if not isinstance(noted, list) or not all(isinstance(n, dict) for n in noted):
        raise NoData("the record has no regroups")
    logged = [ms for ms, text in story.log if (m := REGROUP.search(text)) and int(m[1]) == ROMOGG]
    if not logged:
        return _no_regroup(story, noted)
    line = logged[0]
    waited = line + WAIT_MS
    contacts = story.contacts()
    pull = next((ms for ms in contacts if ms > waited), None)
    story.whole_until(min(ms for ms in (pull, waited + PULL_MS, story.end) if ms is not None))

    broke = []
    if [n.get("entry") for n in noted] != [ROMOGG] or len(logged) != 1:
        broke.append(f"point 1: {len(logged)} regroup lines for him, {len(noted)} in the record")
    if line > ALIVE_MS + SECOND_MS:
        broke.append(f"point 1: the regroup came after {line / 1000:.1f} s")

    there = next((ms for ms in sorted(story.readings) if ms >= line + THERE_MS), None)
    behind = [p for p, r in story.readings.get(there, {}).items() if not r.at_entrance()]
    if behind:
        broke.append(f"point 2: not alive at the entrance {THERE_MS // 1000} s later: {behind}")

    up = next((ms for ms in sorted(story.readings) if ms >= line and story.dying in story.readings[ms]
               and story.readings[ms][story.dying].alive), None)
    row = story.readings[up][story.dying] if up is not None else None
    shown = "never seen alive" if row is None else (f"first seen after {(up - line) / 1000:.1f} s with health "
                                                    f"{row.hp:.1f} and mana {'na' if row.mana is None else row.mana}")
    half = row is not None and all(HALF_PCT[0] <= v <= HALF_PCT[1] for v in (row.hp, row.mana) if v is not None)
    in_time = (up if up is not None else story.end) <= line + SECOND_MS + RAISED_MS
    if not in_time or (row is not None and not half):
        broke.append(f"point 3: the raised tank {shown}")

    wait = {ms: r for ms, r in story.readings.items() if line + SECOND_MS < ms <= waited}
    fought = [ms for ms, r in wait.items() if any(m.fighting for m in r.values())]
    left = [ms for ms, r in wait.items() if ms >= line + THERE_MS and not all(m.at_entrance() for m in r.values())]
    if fought or left:
        broke.append(f"point 4: {len(fought)} readings in a fight and {len(left)} away from the entrance in the wait")

    early = [ms for ms in contacts if ms <= waited]
    if early:
        broke.append(f"point 5: contact with him after {early[0] / 1000:.1f} s, before the party's own pull")

    if pull is None:
        try:
            broke.append(f"point 6: no pull within {PULL_MS // 1000} s of the wait's end: "
                         f"{story.early(waited + PULL_MS)}")
        except NoData:
            if not broke:  # what broke before our stop stays broken
                raise
    elif pull > waited + PULL_MS:
        broke.append(f"point 6: the pull came {(pull - waited) / 1000:.1f} s after the wait's end")
    else:
        tank = story.names[story.dying] in story.pulled_by(pull)
        before = max(ms for ms in story.readings if ms <= pull)
        alive = sum(r.alive for r in story.readings[before].values())
        if not tank or alive != PARTY:
            broke.append(f"point 6: pulled {'' if tank else 'not '}by the tank, {alive} alive")
    return broke, f"regroup after {line / 1000:.1f} s, the tank {shown}"


def _no_regroup(story: Story, noted: list) -> tuple[list[str], str]:
    up = next((ms for ms in sorted(story.readings) if story.dying in story.readings[ms]
               and story.readings[ms][story.dying].alive), None)
    story.whole_until(up if up is not None else story.end)
    if up is None:
        return [f"no regroup and no raise: {story.early(WATCH_MS['R4'])} ({len(noted)} regroups in the record)"], ""
    place = story.readings[up][story.dying].path_yd
    if place < DISC_YD:
        return [f"a raise from inside his disc after {up / 1000:.1f} s, {place:.1f} yd from his path"], ""
    raise NoData(f"a raise from outside after {up / 1000:.1f} s: the place wasn't as closed as calculated")


def crashed(got: Result) -> Result:
    """What a run came to whose world ended by itself: never a pass, and a person reads why first."""
    return Result(got.case, "fail" if got.verdict == "fail" else "no data", f"the world ended by itself; {got.detail}",
                  ask=True, crashed=True)


def judge(case: str, lines, dc_lines, record, *, world_gone: bool = False, ours: str | None = None,
          since: int | None = None) -> Result:
    """One case, from its world session's Server.log and DungeonClear.log and its run's record. ours: the runner's or
    the guard's own record that it stopped the world or held the attempt, and why; no reading of such a run counts. A
    world that is gone without one ended by itself, record or not."""
    if ours:
        return Result(case, "no data", ours)
    try:
        if record is None:
            raise Unread("the run left no record")
        story = Story(case, lines, dc_lines, record)
        broke, shown = _regrouped(story, record) if case == "R4" else _raised(story)
        if case == "H":
            broke = _held(story) + broke
        got = Result(case, "fail" if broke else "pass", "; ".join([*broke, *([shown] if shown else [])]))
    except (NoData, gates.Malformed) as why:
        got = Result(case, "no data", str(why), getattr(why, "ask", False))
    return crashed(got) if world_gone else got
