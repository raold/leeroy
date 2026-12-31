"""The judge of `dojo patrolrez`, the scenario of dungeon-clear 0048's gate: a member dies beside Rom'ogg's round, and
the party raises from outside his disc or starts again at the entrance (modules/mod-dojo/src/Lib/DojoPatrol.h).

One case is one run. `judge` takes the module's lines, dungeon-clear's log and the run's record, if it left one:

  R1, R2, R3  within ALIVE_MS of the death all five stand alive outside his disc, by a raise or by a regroup, and the
              first contact with him after the blow comes after that: for SETTLED_MS it has to be the tank's own pull with
              all five alive, later anybody's, with all five alive and nobody more than TOGETHER_YD from the tank
  H           the same, and the shaman's self-res is held for the disc within HELD_MS and never used inside it
  R4          only a regroup can help there, so its six points (`_regrouped`); its pull goes by the later rule

He walks his round and goes for whoever is next: in 21 tries of 2026-12-31 the tank made the first contact 6 times. All
five were alive each time, and nobody on the floor stood more than 29.1 yd from the tank. So a contact in the first
seconds is a walk that a raise left behind, and a later one with the party apart is somebody alone (PM, 2026-12-31,
before any case had run). One that comes while the party rests or loots goes to a person, and so does one without the
line that says what it did: nobody is to settle down in his way, and all five close together would hide just that.
At least one of R1 to R3 has to end by a raise from outside (`Result.raised`, read by patrolrez_run).

Whatever an intact line after the blow shows broken is a fail, and nothing later undoes it: no gap, no line that can't
be read, no later failure, no stop of our own, no missing record: without one the log names the party (`_party`). Of an
attempt the guard held only what broke before the hold counts.
A line that was cut short, holds two or is there twice says nothing, and hides something: with nothing broken the case
is no data that a person looks at, and a whole line beside it still shows what it shows.
A fail is final for the build, so it rests on whole lines that agree. Where a line that can't be read, or that isn't
there, could have said otherwise, a person looks: who first fought him behind a cut line, all five outside in a reading
that lacks somebody, two lines of one reading, two regroups in the log and one in the record.
With nothing broken, these are no data, never a pass and never a fail: a run without a record, an attempt whose runner
never judged it (`cut`), a case that was not set up, more than GAP_MS without a line of any member or of him before the
party's own pull (or for ALIVE_MS, without one), and a Rom'ogg who is dead or, until the party is out of his way, stands
still for longer than his longest stop.
A run that ended before the answer goes by who ended it (ENDS): dungeon-clear giving up is a fail, since that is how a
fault in the way back shows itself; our own stop is no data; an end nobody knows is no data that a person looks at
before the case runs again (`Result.ask`). A world that ended without our own record of stopping it crashed
(`Result.crashed`): never a pass, and nothing runs again before a person has read why.
Verdicts carry ids, counts, places and times only."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime

from . import brc_diag, falls, gates

ROMOGG = 39665
PARTY = 5
DISC_YD = 23.0  # Lib/DojoPatrol.h's DiscYd
ENTRANCE, ENTRANCE_YD = (209.9, 1133.0, 205.6), 30.0
GAP_MS, ALIVE_MS, HELD_MS = 3000, 240000, 5000
# After the regroup's line: everybody at the entrance, the raised tank's first reading, the wait, the next pull.
THERE_MS, RAISED_MS, WAIT_MS, PULL_MS = 10000, 2000, 60000, 300000
HALF_PCT = (45.0, 65.0)
# Who may begin the fight once all five have stood outside. A walk that a raise left behind ends within 10 s, and the
# 29.1 yd of the 21 tries and a second's run make 36.
SETTLED_MS, TOGETHER_YD = 30000, 36.0
JOIN_MS = 3000  # `round-join` comes with the contact line or a second later (those tries)
SECOND_MS = 1000  # dungeon-clear's log names the second alone
LINE_MS = 1000  # from one reading to the next, and up to a tick more (Runtime/DojoPatrolRez.cpp)
STOP_MS = 25000  # his longest stop: `waypoint_data` path 54000080, point 16 (blackrock-caverns-creatures.sql)
# R4 is watched for a regroup as late as a raise may be, its wait and the way to the next pull (Lib/DojoPatrol.cpp).
WATCH_MS = {"R4": ALIVE_MS + WAIT_MS + PULL_MS + 10000}
CASES = {"H": "shaman", "R1": "tank", "R2": "tank", "R3": "tank", "R4": "tank"}  # who dies

MEMBER, BOSS, STEP = "dojo_patrolrez", "dojo_patrolrez_boss", "dojo_patrolrez_step"
HEAD = {"instance": "count1", "case": tuple(CASES), "ms": "count"}
STATES = ("waiting", "gathering", "ready", "striking", "watching", "done", "failed")
# Who fought him: a member that came into a fight, or whom he went for in one that was on, a pet as well.
CONTACT = re.compile(rf"\[DC:(\w+)\] (?:first contact: .*\(entry {ROMOGG}\) at "
                     rf"|late joiner: .*\(entry {ROMOGG}\) engaged (.+?) at \d)")
REGROUP = re.compile(r"\] regroup: the way to .*\(entry (\d+)\) -> the party starts again")
RAISER = re.compile(r"\] post-combat rez: holding the run \u2014 \w+ died \u2014 (\w+) is coming to resurrect them\.$")
# What the party did as he came into the fight (DcRoundFight.h). A cut one says nothing, so a person looks.
JOIN = re.compile(r"\] round-join from=(walk|fight|rest|loot) who=(?:member|pet) how=(?:hit|noticed) dist=[\d.]+ "
                  r"spot_round=[\d.]+ notice=[\d.]+ trash=(?:none|left|unknown)$")
AT_EASE = ("rest", "loot")
SELF_RES = re.compile(r"\[DC:(\w+)\] self_res: (?:(used) |held reason=(\w+) )")
# Those lines from their first word to their last (DcFirstContact.cpp, DcRezGuardActions.cpp, DcRezRecovery.cpp). Every
# one of the 1.8 million in the finished runs' logs up to 2026-12-31 is whole by this; none of them is a regroup yet.
_N = r"-?\d+(?:\.\d+)?"
_AT = rf"\({_N},{_N},{_N}\)"
_WHOM = r"(?:(?!\(entry )[^|])+ \(entry \d+\)"  # a name and its number, once: a whole line may stand before another's end
WHOLE = {kind: re.compile(re.escape(kind) + rest) for kind, rest in {
    "first contact: ": rf"{_WHOM} at {_N}yd, (?:{_N}yd|n/a) from its spawn, refs=\d+ \| party already fighting: "
                       rf"\d+ \| pull phase \d+ camp (?:set|none) stage {_N}",
    "late joiner: ": rf"{_WHOM} engaged [^|]+ at {_N}yd \(LOS [yn]\) \| mob {_AT} {_N}yd from spawn {_AT} \| "
                     rf"nearest member \S+ {_N}yd \| tank \S+ {_AT} \| camp (?:none|{_AT} {_N}yd off) \| party "
                     r"fighting: \d+",
    "self_res: ": rf"(?:used|held reason=\w+) discs=\d+ respawn=\d+ margin=(?:{_N}|none) evading=\d+ inCombat=\d+ "
                  r"engaged=[01] latched=[01]",
    "regroup: the way to ": rf"{_WHOM} -> the party starts again at the [^%]+ entrance, the dead at \d+% health "
                            r"and mana, wait \d+s"}.items()}
# A piece of one in another line: its first letters, or its last word with its number. No other of the 8.8 million real
# lines has them, and no other text in dungeon-clear's source. A shorter piece shows nowhere.
FIRST = re.compile(r"firs|late|self|reg(?!roup: [^t])")
LAST = re.compile(rf"(?:fighting: \d+| stage {_N}| latched=[01]|wait \d+s)$")
STAMP = "%Y-%m-%d %H:%M:%S"
TIME = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d "
HEAD_OF_LINE = re.compile(rf"{TIME}(?:\[[^\[\]]+\] ?|[^\[])")
PROVISIONED = r"TESTRUN {} provisioned (\w+) \((\w+) .*?(\w+), level "
SHAMAN = ("ele", "enh")  # dungeon-clear's names for the class's specs; "resto" is a druid's too (DcTestComp.h)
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
    broke: tuple[tuple[int, str], ...] = ()  # each point it broke, and when on the wall clock (ms)
    raised: bool = False  # a pass by a raise from outside, without a regroup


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


def _cut(line: str) -> str | None:
    """What kind of line this is a piece of, or two of in one; None for a whole one and for any other."""
    head = HEAD_OF_LINE.match(line)
    if head is None:
        return "a line" if line.strip() else None
    said = line[head.end():]
    for kind, whole in WHOLE.items():
        if kind in line:
            return None if line.count("[DC:") == 1 and whole.fullmatch(said) else f"a `{kind.strip(': ')}` line"
    speaks = "[DC:" in head[0]
    begun = speaks and (FIRST.match(said) or any(kind.startswith(said) for kind in WHOLE))
    return "a line" if (begun or LAST.search(line) or line.count("[DC:") > speaks
                        or len(re.findall(TIME, line)) > 1) else None


def _party(dc_lines, run: str) -> list[tuple[str, str, str]]:
    """The five that dungeon-clear's log names for a run, each with its spec and its role."""
    named = re.compile(PROVISIONED.format(re.escape(run)))
    party = [m.groups() for line in dc_lines if (m := named.search(line))]
    if len({name for name, _, _ in party}) != PARTY or [role for _, _, role in party].count("tank") != 1:
        raise Unread("no record, and dungeon-clear's log doesn't name the run's party")
    return party


@dataclass(frozen=True)
class Row:
    alive: bool  # and no spirit: a holy priest's fights on for a while after the death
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


@dataclass(frozen=True)
class Boss:
    alive: bool
    at: tuple[float, float, float]
    victim: int  # 0 for none
    player: bool  # creatures are counted apart, so a pet's number can be a member's


@dataclass(frozen=True)
class Contact:
    ms: int
    who: str | None  # a member's name, "?" for one who is not the tank, None where nobody can say
    since: float  # how early it may have come, where a line that can't be read or isn't there may have been the first


class Story:
    """What the module and dungeon-clear wrote about one case, on one clock: ms since the watch began."""

    def __init__(self, case: str, lines, dc_lines, record, run: str | None = None):
        lines, dc_lines = list(lines), list(dc_lines)
        self.case = case
        self.torn: list[str] = []  # what a line hid: one that can't be read, or that is there twice
        self.shown: list[str] = []  # what the reader sees beside the points
        self.by_raise = False
        self.record = record
        self.names: dict[int, str] = {}  # the members whose number and name are both known: without a record one, if any
        if record is None:
            self._by_log(case, lines, dc_lines, run)
        else:
            self._by_record(case, dc_lines)

        steps = list(self._read(lines, STEP, lambda f: gates.typed(
            f, HEAD | {"unix_ms": "count1", "state": STATES}, STEP) | {"why": f.get("why", "?")}))
        if any(s["case"] != case for s in steps):
            raise NoData("another case's lines")
        self.readings: dict[int, dict[int, Row]] = defaultdict(dict)
        seen = set()
        for ms, player, row in self._read(lines, MEMBER, self._row):
            if (record is not None and player not in self.names) or (ms, player) in seen:
                self.torn.append(f"player {player}: not of the party, or twice in one reading")
                self.readings[ms].pop(player, None)
            else:
                self.readings[ms][player] = row
            seen.add((ms, player))
        self.players = set(self.names) if record is not None else {p for r in self.readings.values() for p in r}
        if self.readings and len(self.players) != PARTY:
            self.torn.append(f"{len(self.players)} players in the readings")
        if not self.readings and (not self.torn or steps and steps[-1]["state"] == "failed"):
            raise NoData(f"not set up: {steps[-1]['state']} {steps[-1]['why']}" if steps else "no step line")
        if not steps:
            raise Unread(self.torn[0] if self.torn else "no step line")
        self.last = steps[-1]
        begun = [s["unix_ms"] for s in steps if s["state"] == "watching"]
        if len(begun) != 1:
            self.torn.insert(0, f"{len(begun)} lines can be read that say when the watch began")
        self.dated = len(set(begun)) == 1  # else nothing says which second of the log is which of the watch
        self.end = max(self.readings, default=0)
        if self.dated:
            self.begun = begun[0]
        else:
            struck = [s["unix_ms"] for s in steps if s["state"] == "striking"]
            if len(struck) != 1 or not self.readings:  # without a reading nobody knows that the blow fell
                raise Unread(self.torn[0])
            [self.begun] = struck
            self.end = max(self.end, self.last["unix_ms"] - self.begun)

        self.boss: dict[int, Boss] = {}
        held = defaultdict(set)
        for ms, boss in self._read(lines, BOSS, self._boss):
            if ms in self.boss:
                self.torn.append("Rom'ogg twice in one reading")
            self.boss.setdefault(ms, boss)
            held[ms].add((boss.victim, boss.player))
        self.held = {ms: said.pop() for ms, said in sorted(held.items()) if len(said) == 1}  # two that agree count
        self.kills = list(self._read(lines, falls.KILLAT, dict))
        self.slots = self._slots()

        start = min(self.readings, default=0)
        first = self.readings.get(start, {}).get(self.dying)
        if start <= GAP_MS and first is not None and first.alive:
            raise NoData(f"the {CASES[case]} wasn't dead when the watch began")
        if first is not None and self.boss:
            there = self.boss[min(self.boss)]
            self.shown.append(f"Rom'ogg {math.dist(there.at, first.at):.1f} yd from the body at the blow")
        self.cuts: list[tuple[int, float, float]] = []  # the lines before it in `log`, and from when to when it may be
        self.log = self._logged(dc_lines)

    def _slots(self) -> list[tuple[int, dict[int, Row]]]:
        """The readings by their time, with an empty one for each that isn't there, up to the end of a whole watch."""
        times, found = sorted(self.readings), []
        over = self.last["unix_ms"] - self.begun if self._over() else 0
        for at, then in zip(times, [*times[1:], over]):
            found.append((at, self.readings[at]))
            found += [(missing, {}) for missing in range(at + LINE_MS, then - LINE_MS + 1, LINE_MS)]
        return found

    def _over(self) -> bool:
        """Whether the module says that the watch's time was up. Then it writes no reading any more."""
        return (self.last["state"], self.last["why"]) == ("done", "none")

    def _by_record(self, case: str, dc_lines) -> None:
        """Who is who, by the run's record."""
        record = self.record
        comp = record.get("comp") if isinstance(record, dict) else None
        members = [m for m in comp if isinstance(m, dict)] if isinstance(comp, list) else []
        self.names = {m.get("guid"): m.get("name") for m in members}
        if len(self.names) != PARTY or not all(gates.whole(g) and g and n for g, n in self.names.items()):
            raise Unread("the record's party isn't five")
        if not gates.whole(record.get("instanceId")) or not record["instanceId"]:
            raise Unread("the record has no instance")
        self.instance = record["instanceId"]
        tanks = [m["guid"] for m in members if m.get("role") == "tank"]
        dying = [m["guid"] for m in members if CASES[case] in (m.get("role"), m.get("class"))]
        if len(dying) != 1 or len(tanks) != 1:
            raise NoData(f"{len(dying)} members could be the {CASES[case]}, {len(tanks)} the tank")
        [self.dying] = dying
        [self.tank_id] = tanks
        self.members, self.tank, self.dier = set(self.names.values()), self.names[tanks[0]], self.names[self.dying]
        if brc_diag.running_instance(dc_lines, str(record.get("runId"))) != self.instance:
            self.torn.append("dungeon-clear's log doesn't name the run's instance")

    def _by_log(self, case: str, lines, dc_lines, run: str) -> None:
        """Who is who without a record. The log has the names, the module's lines the numbers, and only the blow joins the
        two: whom it killed is the case's member."""
        party = _party(dc_lines, run)
        self.members = {name for name, _, _ in party}
        [self.tank] = [name for name, _, role in party if role == "tank"]
        if (instance := brc_diag.running_instance(dc_lines, run)) is None:
            raise Unread("no record, and dungeon-clear's log doesn't name the run's instance")
        self.instance = instance
        shamans = [name for name, spec, _ in party if spec in SHAMAN]
        self.dier = self.tank if CASES[case] == "tank" else shamans[0] if len(shamans) == 1 else None
        struck = [f.get("player", "") for f in self._read(lines, falls.KILLAT, dict) if f.get("state") == "struck"]
        self.dying = int(struck[0]) if len(struck) == 1 and gates.COUNT.fullmatch(struck[0]) else 0
        if self.dying and self.dier:
            self.names = {self.dying: self.dier}
        self.tank_id = self.dying if self.dying and self.dier == self.tank else None

    def _name(self, player: int) -> str | None:
        """A member's name, "?" for one who is not the tank, None where nobody can say that much."""
        return self.names.get(player, "?" if self.tank in self.names.values() or player == self.dying else None)

    def _logged(self, dc_lines) -> list[tuple[int, str]]:
        """dungeon-clear's lines of the watch, whole ones alone. A piece without a time may be of any moment between the
        lines round it."""
        found, before, pieces = [], -math.inf, []
        for line in [*dc_lines, None]:
            ms = math.inf if line is None else self._timed(line)
            if ms is None:
                if kind := _cut(line):
                    pieces.append(kind)
                continue
            if pieces and before <= self.end + SECOND_MS and ms >= -SECOND_MS:
                self.torn.append(f"{pieces[0]} of dungeon-clear's log that can't be read, of unknown time")
                self.cuts.append((len(found), max(before, -SECOND_MS), min(ms, self.end + SECOND_MS)))
            pieces, before = [], ms
            if line is None or not -SECOND_MS <= ms <= self.end + SECOND_MS:
                continue
            if kind := _cut(line):
                self.torn.append(f"{kind} of dungeon-clear's log that can't be read, after {ms / 1000:.0f} s")
                self.cuts.append((len(found), ms, ms))
            else:
                found.append((ms, line))
        return found

    def _read(self, lines, tag: str, what):
        """This instance's lines, each by itself: one that can't be read hides what it said, and undoes nothing that
        another one shows."""
        for line in lines:
            if tag in line:
                try:
                    yield from [what(f) for f in _own([line], tag, self.instance)]
                except gates.Malformed as why:
                    self.torn.append(str(why))

    @staticmethod
    def _row(f: dict[str, str]) -> tuple[int, int, Row]:
        got = gates.typed(f, HEAD | {"player": "count1", "alive": "flag", "spirit": "flag", "fighting": "flag",
                                     "hp": "rate", "mana": "rate|na", "path_yd": "rate"}, MEMBER)
        at = tuple(_decimal(f, axis, MEMBER) for axis in "xyz")
        return got["ms"], got["player"], Row(bool(got["alive"] and not got["spirit"]), bool(got["fighting"]),
                                             got["hp"], got["mana"], at, got["path_yd"])

    @staticmethod
    def _boss(f: dict[str, str]) -> tuple[int, Boss]:
        got = gates.typed(f, HEAD | {"alive": "flag", "victim": "count", "victim_player": "flag"}, BOSS)
        return got["ms"], Boss(bool(got["alive"]), tuple(_decimal(f, axis, BOSS) for axis in "xyz"), got["victim"],
                               bool(got["victim_player"]))

    def _timed(self, line: str) -> int | None:
        """A line's second; None for a piece, whose digits may be another second's."""
        if not re.match(TIME, line):
            return None
        try:
            return round(datetime.strptime(line[:19], STAMP).timestamp() * 1000) - self.begun
        except ValueError:
            return None

    def logged_contact(self, after: float = -math.inf) -> Contact | None:
        """The first line of CONTACT in the log's order. Behind one that can't be read, nobody can say whose it was."""
        for place, (ms, text) in enumerate(self.log):
            if ms > after and (m := CONTACT.search(text)):
                since = [max(start, after) for before, start, stop in self.cuts if before <= place and stop > after]
                return Contact(ms, None if since else m[2] or m[1], min([ms, *since]))
        return None

    def first_contact(self, after: float = -math.inf) -> Contact | None:
        """When somebody first fought him, by either log, and who pulled him: dungeon-clear's says it. His victim is
        only who holds him, and stands in where that log has nothing."""
        logged = self.logged_contact(after)
        ms = next((ms for ms, (victim, _) in self.held.items() if ms > after and victim), None)
        if ms is None:
            return logged
        if logged and logged.ms <= ms + SECOND_MS:
            return replace(logged, ms=min(ms, logged.ms), since=min(ms, logged.since))
        since = [max(start, after) for _, start, stop in self.cuts if stop > after and start <= ms + SECOND_MS]
        if ms - (before := max((at for at in self.held if at < ms), default=0)) >= 2 * LINE_MS:
            since.append(max(before, after))  # he may have held another one in a reading that isn't there
        victim, player = self.held[ms]
        return Contact(ms, None if since else self._name(victim) if player else "no player", min([ms, *since]))

    def nobody_knows(self, what: str) -> Unread:
        return Unread(self.torn[0] if self.torn else f"nobody can say {what}")

    def _seen(self, contact: Contact) -> tuple[list[dict[int, Row]], int]:
        """The newest reading before a contact, or all of them from the time on when it may have come, and how many lay
        dead in each at least."""
        start = max((at for at, _ in self.slots if at <= contact.since), default=-math.inf)
        seen = [r for at, r in self.slots if start <= at <= contact.ms] or [r for _, r in self.slots[:1]] or [{}]
        return seen, min(sum(not row.alive for row in r.values()) for r in seen)

    def pull(self, contact: Contact) -> str | None:
        """Why a contact was not the tank's own pull with all five alive. The newest reading before it says who lay
        dead; where it may have come earlier, all of them from then on must."""
        ms, who = contact.ms, contact.who
        seen, dead = self._seen(contact)
        if who is None and not dead:
            raise self.nobody_knows(f"whether the contact after {ms / 1000:.1f} s was the tank's")
        if who == self.tank and not dead:
            for player in self.players - set(seen[-1]):
                last = max((at for at, r in self.readings.items() if at <= ms and player in r), default=None)
                if last is None or not self.readings[last][player].alive:
                    raise self.nobody_knows(f"whether player {player} was alive at the contact after {ms / 1000:.1f} s")
        whose = "" if who in self.members or who == "?" and self.record is None else "a pet's, "
        why = [f"{whose}not the tank's own pull"] * (who not in (self.tank, None)) + [f"{dead} dead"] * bool(dead)
        return ", ".join(why) or None

    def _from_tank(self, row: Row | None, reading: dict[int, Row]) -> float | None:
        """A member's distance from the tank in a reading; None where it lacks one of the two."""
        tank = reading.get(self.tank_id)
        return math.dist(row.at, tank.at) if row and tank else None

    def apart(self, contact: Contact) -> str | None:
        """Why the party was not all alive and together at a contact, whoever's it was. A reading that shows one too far
        away does so without the others' lines; that nobody was takes them all."""
        seen, dead = self._seen(contact)
        if dead:
            return f"{dead} dead"
        far = [max((yd for row in r.values() if (yd := self._from_tank(row, r)) is not None), default=0.0) for r in seen]
        if min(far) > TOGETHER_YD:
            return f"one {min(far):.1f} yd from the tank"
        if max(far) > TOGETHER_YD or self.tank_id is None or any(len(r) < PARTY for r in seen):
            raise self.nobody_knows(f"how far from the tank everybody was at the contact after {contact.ms / 1000:.1f} s")
        return None

    def later(self, contact: Contact) -> str | None:
        """Why the party may not have a contact that anybody may make: it was not alive and together. Raises where a
        person has to read what it did as he came: it rested or looted, or no line says."""
        if why := self.apart(contact):
            return why
        did = [m[1] for ms, text in self.log if contact.ms - SECOND_MS <= ms <= contact.ms + JOIN_MS
               and (m := JOIN.search(text))]
        if not did:
            raise self.nobody_knows(f"what the party did at the contact after {contact.ms / 1000:.1f} s: no whole "
                                    "round-join line")
        if ease := [how for how in did if how in AT_EASE]:
            raise Unread(f"contact with him after {contact.ms / 1000:.1f} s: from={ease[0]}, so the party was at ease in "
                         f"his way; {'; '.join(self.contacts())}")
        return None

    def unfit(self, contact: Contact) -> str | None:
        """Why the party may not have a contact. Until SETTLED_MS after all five stood outside, by the last raise, it has
        to be the tank's own pull, and then anybody's (`later`). A reading that lacks a line may be the one in which all
        stood outside: where that decides the rule, a fail breaks both."""
        raised = 1 + max((at for at, r in self.slots if at <= contact.ms and not all(row.alive for row in r.values())),
                         default=-1)
        there, perhaps = self.together(Row.outside, raised, contact.ms), self.first(Row.outside, raised, contact.ms)
        if perhaps is None or contact.ms < perhaps + SETTLED_MS:
            return self.pull(contact)
        if there is None or contact.since < there + SETTLED_MS:
            if bool(self.pull(contact)) != bool(self.apart(contact)):
                raise Unread(LACKS)
        return self.later(contact)

    def contacts(self) -> list[str]:
        """Every contact with him in dungeon-clear's log, for the reader: who, when, and how far from the tank."""
        found, raiser, numbers = [], None, {name: player for player, name in self.names.items()}
        for ms, text in self.log:
            if m := RAISER.search(text):
                raiser = m[1]
            if not (m := CONTACT.search(text)):
                continue
            name, player = m[2] or m[1], numbers.get(m[2] or m[1])
            if name not in self.members:
                found.append(f"contact after {ms / 1000:.1f} s: a pet")
                continue
            roles = [role for role, whose in (("the tank", self.tank), ("the raised one", self.dier), ("the raiser", raiser))
                     if name == whose]
            reading = next((r for at, r in reversed(self.slots) if at <= ms), {})
            yards = self._from_tank(reading.get(player), reading)
            found.append(f"contact after {ms / 1000:.1f} s: player {player or '?'}"
                         + (f", {' and '.join(roles)}" if roles else "")
                         + f", {'?' if yards is None else f'{yards:.1f}'} yd from the tank")
        return found

    def whole(self, answer: int, walks: int, start: int = 0) -> None:
        """No data unless every line up to the answer is there, and Rom'ogg lives till then and walks till `walks`:
        later the party is out of his way, and the core moves nobody who is far from every player."""
        if self.torn:
            raise Unread(self.torn[0])
        series = {f"player {p}": [ms for ms, r in self.readings.items() if p in r] for p in self.players}
        for who, times in (series | {"Rom'ogg": list(self.boss)}).items():
            times = [start, *sorted(ms for ms in times if start < ms < answer), min(answer, max(self.end, start))]
            gap = max(b - a for a, b in zip(times, times[1:]))
            if gap > GAP_MS:
                raise NoData(f"{who}: {gap} ms without a line")
        since, place = 0, None
        for ms, boss in sorted(self.boss.items()):
            if ms < answer and not boss.alive:
                raise NoData(f"Rom'ogg was not alive after {ms / 1000:.1f} s")
            if boss.at != place:
                since, place = ms, boss.at
            elif ms <= walks and ms - since > STOP_MS + SECOND_MS:
                raise NoData(f"Rom'ogg stood on one spot for more than {(ms - since) / 1000:.0f} s")

    def together(self, ok, start: int = 0, stop: int | None = None) -> int | None:
        """The first reading in which all five are `ok`."""
        return next((ms for ms in sorted(self.readings) if start <= ms and (stop is None or ms <= stop)
                     and len(self.readings[ms]) == PARTY and all(ok(r) for r in self.readings[ms].values())), None)

    def lacks(self, player: int, start: float, stop: int) -> bool:
        """Whether a line of a member's is missing after `start`, up to `stop`."""
        return any(player not in r for at, r in self.slots if start < at <= stop)

    def first(self, ok, start: int, stop: int) -> int | None:
        """The first reading from `start` to `stop` in which all five may have been `ok`: it shows nobody who wasn't. Where
        the readings end before `stop`, the next one that should have come."""
        last = max(self.readings)
        behind = last + LINE_MS if stop >= last + 2 * LINE_MS else None
        return next((at for at, r in self.slots if start <= at <= stop and all(ok(row) for row in r.values())), behind)

    def unseen(self, ok, stop: int) -> bool:
        """Whether all five may have been `ok` by `stop`: a reading lacks somebody, and shows nobody who wasn't."""
        return any(len(r) < PARTY and all(ok(row) for row in r.values()) for at, r in self.slots if at <= stop)

    def raised(self, start: int = 0) -> tuple[int, Row] | None:
        """When and where the dead one is first seen alive. One reading inside right before one outside is the
        teleport's acknowledgement: it is listed, and the second one counts."""
        alive = [(ms, row) for ms in sorted(self.readings) if ms >= start
                 and (row := self.readings[ms].get(self.dying)) and row.alive]
        if len(alive) > 1 and not alive[0][1].outside() and alive[1][1].outside() and (
                alive[1][0] - alive[0][0] <= GAP_MS):
            self.shown.append(f"one reading {alive[0][1].path_yd:.1f} yd from his path before it")
            alive.pop(0)
        return alive[0] if alive else None

    def early(self, limit: int) -> str:
        """Why there is no answer by the last line: the watch's end, or dungeon-clear's own. Raises for any other."""
        after = f"after {self.end / 1000:.1f} s"
        if self.end >= limit or self._over() and self.end >= limit - GAP_MS:
            return f"the watch ended {after}"
        if self.last["state"] != "done" or self.last["why"] == "none":
            raise NoData(f"the lines stop {after}: {self.last['state']} {self.last['why']}")
        if self.record is None:
            raise NoData(f"the run ended {after}, and no record says who ended it")
        who, result = ended_by(self.record), self.record.get("result")
        if who is None:
            raise Unread(f"the run ended {after}, {result}: nobody knows who ended it")
        if who == OURS:
            raise NoData(f"we ended the run {after}: {result}")
        return f"dungeon-clear gave up {after}: {result}"


# Each part of a case yields what broke, as (ms of the watch, text), in an order that what an intact line shows comes
# before whatever needs all of them. It raises NoData where the lines can't say.

LACKS = "all five may have stood alive outside in a reading that lacks a line"


def _raised(story: Story):
    """R1 to R3, and H's second half."""
    there = story.together(Row.outside, stop=ALIVE_MS)
    if (contact := story.first_contact()) and contact.ms > ALIVE_MS:
        contact = None
    answer = contact.ms if contact else ALIVE_MS
    said = f"contact with him after {answer / 1000:.1f} s"
    if contact and (why := story.unfit(contact)):
        yield answer, f"{said}: {why}"
    story.whole(answer, min(answer, there if there is not None else answer))
    if contact:
        if there is None or answer <= there:
            if story.unseen(Row.outside, answer):
                raise Unread(LACKS)
            yield answer, f"{said}, before all stood alive outside"
            return
    elif there is None:
        dead, why = sum(not r.alive for r in story.readings[story.end].values()), story.early(ALIVE_MS)
        if "gave up" not in why and story.unseen(Row.outside, ALIVE_MS):
            raise Unread(LACKS)
        yield min(story.end, ALIVE_MS), f"not alive outside within {ALIVE_MS // 1000} s: {why}, {dead} dead"
        return
    elif "gave up" in (why := story.early(ALIVE_MS)):
        yield story.end, f"{why}, before its own pull"
    if up := story.raised():
        story.shown.append(f"raised {up[1].path_yd:.1f} yd from his path")
    story.shown.append(f"all alive outside after {there / 1000:.1f} s")
    regroups = any(REGROUP.search(text) for _, text in story.log) or (story.record or {}).get("regroups") != []
    story.by_raise = bool(up and up[1].outside() and not regroups)


def _undated(story: Story):
    """Nothing says when the watch began. The blow was ordered at the drive's `striking` line, and no contact comes between
    the two: it would have ended the case (Lib/DojoPatrol.cpp). So one thing is still sure, whose the first contact after
    that was, for as long as the watch can't have been over and only the tank may begin. By the watch's own clock, which
    began later, the contact came no later than that."""
    if (first := story.logged_contact(0)) and (first.ms <= ALIVE_MS or story.case == "R4") and (
            first.who not in (story.tank, None)):
        perhaps = story.first(Row.outside, 0, first.ms)
        if perhaps is None or first.ms < perhaps + SETTLED_MS:
            yield first.ms, f"contact with him {first.ms / 1000:.1f} s after the blow was ordered: not the tank's own pull"
    raise Unread(story.torn[0])


def _self_res(story: Story) -> list[tuple[int, re.Match]]:
    found = [(ms, m) for ms, text in story.log if (m := SELF_RES.search(text))]
    if found and story.dier is None:
        raise Unread("no record, and the log doesn't say who the shaman is")
    return [(ms, m) for ms, m in found if m[1] == story.dier]


def _used(story: Story):
    """H: never used inside. His first place alive says so in every run; the log's line, where there is one."""
    used = [ms for ms, m in _self_res(story) if m[2]]
    for at in used:
        before = [ms for ms, r in story.readings.items() if ms <= at + SECOND_MS and story.dying in r
                  and not r[story.dying].alive]
        if not before:
            raise Unread(f"the self-res was used after {at / 1000:.1f} s, and no reading says where")
        place = story.readings[max(before)][story.dying].path_yd
        if place < DISC_YD:
            yield at, f"the self-res was used {place:.1f} yd from his path"
    if (up := story.raised()) and not up[1].outside() and not used:
        raise Unread(f"alive {up[1].path_yd:.1f} yd from his path after {up[0] / 1000:.1f} s, and no line says how")


def _held(story: Story):
    """H: held for the disc. Only a shaman who has a self-res can hold it."""
    struck = [f for f in story.kills if f.get("state") == "struck"]
    if len(struck) > 1:
        raise Unread(f"{len(struck)} lines of the blow")
    spells = [f.get("self_res", "") for f in struck if f.get("player") == str(story.dying)]
    if not spells or not gates.COUNT.fullmatch(spells[-1]) or not int(spells[-1]):
        raise NoData("the shaman had no self-res at the blow, or no line says so")
    if any(m[3] == "disc" and ms <= HELD_MS for ms, m in _self_res(story)):
        return
    if story.torn:
        raise Unread(story.torn[0])
    if story.end < HELD_MS:
        raise NoData(f"the lines stop after {story.end / 1000:.1f} s, before he had to hold it")
    yield HELD_MS, f"the self-res was not held for the disc within {HELD_MS // 1000} s"


def _noted(story: Story) -> list[int] | NoData:
    """The record's regroups, each by whose disc closed the way, or why nobody can say."""
    if story.record is None:
        return NoData("no record, so no regroups in it")
    noted = story.record.get("regroups")
    if not isinstance(noted, list):
        return NoData("the record has no regroups")
    entries = [n.get("entry") if isinstance(n, dict) else None for n in noted]
    if not all(gates.whole(entry) and entry for entry in entries):
        return Unread("a regroup in the record that doesn't say whose disc closed the way")
    return entries


def _regrouped(story: Story) -> list:
    """R4's six points, each by itself: what one can't say hides nothing another shows."""
    logged = [ms for ms, text in story.log if (m := REGROUP.search(text)) and int(m[1]) == ROMOGG]
    if not logged:
        return _no_regroup(story)
    line, waited = logged[0], logged[0] + WAIT_MS
    wait = {ms: r for ms, r in story.readings.items() if line + SECOND_MS < ms <= waited}
    noted = _noted(story)

    def point1():
        lines, at = f"{len(logged)} regroup lines for him", sorted(set(logged))
        if line > ALIVE_MS + SECOND_MS:
            yield line, f"point 1: the regroup came after {line / 1000:.1f} s"
        if isinstance(noted, NoData):
            if len(at) > 1:
                yield at[1], f"point 1: {lines}"
            raise noted if len(logged) == len(at) else Unread(f"{lines}, two of them in one second")
        if noted != [ROMOGG]:
            yield line, f"point 1: {len(noted)} regroups in the record, not the one for him"
        elif len(logged) > 1:
            raise Unread(f"{lines}, and one in the record")

    def point2():
        there = next((ms for ms in sorted(story.readings) if ms >= line + THERE_MS), None)
        behind = [p for p, r in story.readings.get(there, {}).items() if not r.at_entrance()]
        if behind:
            yield there, f"point 2: not alive at the entrance {THERE_MS // 1000} s later: {behind}"

    def point3():
        unseen = "a line is missing that would show the raised tank"
        last = line + SECOND_MS + RAISED_MS
        up = next((ms for ms in sorted(story.readings) if ms >= line and story.dying in story.readings[ms]
                   and story.readings[ms][story.dying].alive), None)
        if up is None or up > last:
            if story.end < last:
                return  # point 6 says why it ended
            story.whole(last, line, start=line)
            if story.lacks(story.dying, line, last):
                raise Unread(unseen)
            yield last, f"point 3: the raised tank was not alive {RAISED_MS // 1000} s later"
            return
        row = story.readings[up][story.dying]
        shown = f"health {row.hp:.1f} and mana {'na' if row.mana is None else row.mana}"
        if not all(HALF_PCT[0] <= v <= HALF_PCT[1] for v in (row.hp, row.mana) if v is not None):
            story.whole(up, line, start=line)
            if story.lacks(story.dying, line, up):
                raise Unread(unseen)
            yield up, f"point 3: the raised tank first seen after {(up - line) / 1000:.1f} s with {shown}"
        story.shown.append(f"regroup after {line / 1000:.1f} s, the tank first seen {(up - line) / 1000:.1f} s later with "
                           f"{shown}")

    def point4():
        fought = [ms for ms, r in wait.items() if any(m.fighting for m in r.values())]
        left = [ms for ms, r in wait.items() if ms >= line + THERE_MS and not all(m.at_entrance() for m in r.values())]
        if fought or left:
            yield min(fought + left), (f"point 4: {len(fought)} readings in a fight and {len(left)} away from the "
                                       "entrance in the wait")

    def point5():
        if (contact := story.first_contact()) and contact.ms <= waited:
            yield contact.ms, f"point 5: contact with him after {contact.ms / 1000:.1f} s, before the wait is over"

    def point6():
        contact, limit = story.first_contact(after=waited), waited + PULL_MS
        if contact and contact.ms > limit:
            if contact.since <= limit:
                raise story.nobody_knows("when the party pulled him")
            yield contact.ms, f"point 6: the pull came {(contact.ms - waited) / 1000:.1f} s after the wait's end"
        elif contact and (why := story.later(contact)):
            yield contact.ms, f"point 6: {why}"
        answer = min(contact.ms if contact else story.end, limit)
        story.whole(answer, min(line, answer))
        if contact is None:
            yield min(story.end, limit), (f"point 6: no pull within {PULL_MS // 1000} s of the wait's end: "
                                          f"{story.early(limit)}")
    return [point1(), point2(), point3(), point4(), point5(), point6()]


def _no_regroup(story: Story) -> list:
    """R4 without a regroup: a raise from inside his disc, or nothing, is what the patch is there to end."""
    up = story.raised()

    def met():
        if (contact := story.first_contact()) and (why := story.unfit(contact)):
            yield contact.ms, f"contact with him after {contact.ms / 1000:.1f} s: {why}"

    def inside():
        if up and not up[1].outside():
            if up[0] == max(ms for ms, r in story.readings.items() if story.dying in r):
                raise Unread(f"alive {up[1].path_yd:.1f} yd from his path in the last reading of the tank's, which may "
                             "be the teleport's")
            yield up[0], (f"a raise from inside his disc after {up[0] / 1000:.1f} s, {up[1].path_yd:.1f} yd from "
                          "his path")

    def neither():
        answer = up[0] if up else story.end
        story.whole(answer, answer)
        if isinstance(noted := _noted(story), NoData):
            raise noted
        if up is None:
            why = story.early(WATCH_MS["R4"])
            if story.lacks(story.dying, -math.inf, story.slots[-1][0]):
                raise Unread("the tank may have been raised in a reading that lacks its line")
            yield story.end, f"no regroup and no raise: {why} ({len(noted)} regroups in the record)"
        elif up[1].outside():
            raise NoData(f"a raise from outside after {up[0] / 1000:.1f} s: the place wasn't as closed as calculated")
    return [met(), inside(), neither()]


def _broken(parts) -> tuple[list[tuple[int, str]], NoData | None]:
    """Everything the parts found broken, and the first thing their lines couldn't say; one for a person comes first."""
    broke, missing = [], None
    for part in parts:
        try:
            for point in part:
                broke.append(point)
        except NoData as why:
            if missing is None or (why.ask and not missing.ask):
                missing = why
    return broke, missing


def crashed(got: Result) -> Result:
    """What a run came to whose world ended by itself: never a pass, and a person reads why first."""
    return replace(got, verdict="fail" if got.verdict == "fail" else "no data",
                   detail=f"the world ended by itself; {got.detail}", ask=True, crashed=True)


def held(got: Result, why: str, since: int | None) -> Result:
    """An attempt the guard held from `since` on (ms on the wall clock; None: nobody knows): what had broken by then
    counts, and what came after is only printed."""
    before = [text for ms, text in got.broke if since is not None and ms < since]
    after = [text for ms, text in got.broke if text not in before]
    detail = "; ".join([*before, why, *(f"after it began, not counted: {text}" for text in after)])
    return Result(got.case, "fail" if before else "no data", detail, broke=got.broke)


def judge(case: str, lines, dc_lines, record, *, run: str | None = None, cut: str | None = None,
          world_gone: bool = False, ours: str | None = None, since: int | None = None) -> Result:
    """One case, from its world session's Server.log and DungeonClear.log and its run's record. run: its id in
    dungeon-clear's log, by which that log is read where there is no record. cut: why its runner never judged it, if it
    didn't: then what broke counts, and nothing is a pass. ours: the runner's or the guard's own record that it stopped
    the world or held the attempt, and why; since: when that began. A world that is gone without one ended by itself,
    record or not."""
    try:
        if record is None and run is None:
            raise Unread("the run left no record")
        story = Story(case, lines, dc_lines, record, run)
        if not story.dated:
            parts = [_undated(story)]
        else:
            parts = [_raised(story)] if case != "R4" else _regrouped(story)
            parts = [*([_used(story), _held(story)] if case == "H" else []), *parts]
        broke, missing = _broken(parts)
        if cut and not (missing and missing.ask):
            missing = NoData(cut)
        elif record is None and not (missing and missing.ask):
            missing = Unread("the run left no record")
        if missing and not broke:
            raise missing
        shown = [*(text for _, text in broke), *story.shown, *story.contacts()]
        got = Result(case, "fail" if broke else "pass", "; ".join(shown), ask=bool(missing and missing.ask),
                     broke=tuple((story.begun + ms, text) for ms, text in broke), raised=not broke and story.by_raise)
    except (NoData, gates.Malformed) as why:
        said = f"{cut}; {why}" if cut and str(why) != cut else str(why)
        got = Result(case, "no data", said, getattr(why, "ask", False))
    if ours:
        return held(got, ours, since)
    return crashed(got) if world_gone else got
