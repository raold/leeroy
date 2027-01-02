"""The falls bar, for the gate of dungeon-clear 0028 and playerbots 0106: nobody falls through a dungeon's floor, read
from the fall watch's lines (modules/mod-dojo/src/Lib/DojoFell.h says what each means).

Registered 2026-12-24, before any build carries the watch (PM's rulings on #795's review):

- a dojo_fell and a dojo_under line each count as a fall. One exception: a dojo_under line whose map data shows ground
  within UNDER_GROUND_YD under the member's feet is a ledge or a lower room, named and not counted;
- the watch proves itself in every run. Each member of the run's party has a dojo_fell_watch line: read from the run's
  start (within START_MS) to its end (within END_MS), never GAP_MS without a reading, a member's time outside the
  instance included, and never BLIND_MS without one that could tell (no floor known yet, or carried);
- it proves itself in every build, by two bots killed under Rom'ogg's room with `dojo killat` (`control`): one on the
  ground far below, who needs both lines, and one 15 yd down where nothing is, whose dojo_under line has to count.

A run or a build without its proof is no data, never zero falls, and so is a gate with fewer runs than it should have. A
fall that was seen fails the bar all the same. A named ledge is judged from one moment, so a person reads every one.

What stays unseen even so: a member who leaves the floor within the last few seconds before a regroup, a raise, the way
out of the instance or the run's end has no two readings under it yet (dojo/docs/scenarios.md has the times).

Give `read` the whole world session's Server.log: a watch line follows its member's leaving, so it stands past the run's
own span. Verdicts carry ids, counts, places and times only."""

from __future__ import annotations

import math
from dataclasses import dataclass

from . import gates

UNDER_GROUND_YD = 3.0
SUNK_YD = 1.0  # feet this far under the ground still stand on it (the watch looks for it from a yard above them)
GAP_MS, BLIND_MS = 3000, 5000
START_MS, END_MS = 10000, 3000  # dungeon-clear's record starts up to 4 s before the party stands in the instance
CONTROL_SPOT = (150.4, 933.7, -489.1)  # where a wrong order led in round 1, 680 yd under the room
CONTROL_HIGH = (150.4, 933.7, 176.0)  # 15 yd under it, with nothing below but that ground
CONTROL_YD = 10.0

FELL, UNDER, WATCH, KILLAT = "dojo_fell", "dojo_under", "dojo_fell_watch", "dojo_killat"
SPOT = {"x": "decimal", "y": "decimal", "z": "decimal"}
FALL = {"instance": "count1", "player": "count1", **SPOT, "off_ms": "count", "dead": "flag"}
WATCHED = {"instance": "count1", "player": "count1", "from_ms": "count1", "to_ms": "count1", "readings": "count1",
           "gap_ms": "count", "blind_ms": "count"}
STATES = ("placing", "strike", "struck", "failed")


@dataclass(frozen=True)
class Fall:
    tag: str
    player: int
    at: tuple[float, float, float]
    dead: bool
    ground: float | None = None  # dojo_under's: the height of the ground the map data shows there

    def on_ground(self) -> bool:
        return self.ground is not None and -SUNK_YD <= self.at[2] - self.ground <= UNDER_GROUND_YD


@dataclass(frozen=True)
class Reading:
    counted: tuple[Fall, ...]
    ledges: tuple[Fall, ...]
    no_data: tuple[str, ...]  # why the watch didn't prove itself in this run
    readings: int = 0
    gap_ms: int = 0
    blind_ms: int = 0


def _decimal(fields: dict[str, str], name: str, tag: str) -> float:
    value = fields.get(name, "")
    if not gates.RATE.fullmatch(value.removeprefix("-")):
        raise gates.Malformed(f"{tag}: bad {name}")
    return float(value)


def _typed(fields: dict[str, str], schema: dict, tag: str) -> dict:
    plain = {name: kind for name, kind in schema.items() if kind != "decimal"}
    out = gates.typed(fields, plain, tag)
    return out | {name: _decimal(fields, name, tag) for name, kind in schema.items() if kind == "decimal"}


def _fall(fields: dict[str, str], tag: str) -> Fall:
    row = _typed(fields, FALL, tag)
    ground = None
    if tag == UNDER and fields.get("ground_z") != "na":
        ground = _decimal(fields, "ground_z", tag)
    return Fall(tag, row["player"], (row["x"], row["y"], row["z"]), bool(row["dead"]), ground)


def _lines(lines, tag: str, instance: int, make) -> tuple[list, list[str]]:
    """(what `make` reads from the instance's lines under a tag, why any of them can't be read). A line that names no
    usable instance may be this run's."""
    out, bad = [], []
    for line in lines:
        try:
            for fields in gates.raw([line], tag):
                if gates.typed(fields, {"instance": "count1"}, tag)["instance"] == instance:
                    out.append(make(fields))
        except gates.Malformed as why:
            bad.append(str(why))
    return out, bad


def _run(record) -> tuple[int, int, int, list[int]]:
    """The record's instance, start and end (unix ms) and its party's guids."""
    if not isinstance(record, dict):
        raise gates.Malformed("record: missing")
    values = [record.get(key) for key in ("instanceId", "startedAtMs", "endedAtMs")]
    comp = record.get("comp")
    party = [m.get("guid") if isinstance(m, dict) else None for m in comp] if isinstance(comp, list) else []
    if not all(gates.whole(v) and v > 0 for v in [*values, *party]) or not party:
        raise gates.Malformed("record: bad instanceId, startedAtMs, endedAtMs or comp")
    return *values, party


def _unproved(player: int, watched: list[dict], started: int, ended: int) -> list[str]:
    """Why the watch didn't cover one member's run; several lines are a member who left the instance and came back."""
    if not watched:
        return [f"player {player}: no {WATCH} line"]
    watched = sorted(watched, key=lambda w: w["from_ms"])
    out = []
    late, early = watched[0]["from_ms"] - started, ended - max(w["to_ms"] for w in watched)
    away = [after["from_ms"] - before["to_ms"] for before, after in zip(watched, watched[1:])]
    gap, blind = max([*away, *(w["gap_ms"] for w in watched)]), max(w["blind_ms"] for w in watched)
    if late > START_MS:
        out.append(f"player {player}: first read {late} ms into the run")
    if early > END_MS:
        out.append(f"player {player}: last read {early} ms before the run's end")
    if gap > GAP_MS:
        out.append(f"player {player}: {gap} ms between two readings")
    if blind > BLIND_MS:
        out.append(f"player {player}: {blind} ms without a floor to judge by")
    return out


def read(lines, record) -> Reading:
    """One run's falls, from its world session's whole Server.log and its dungeon-clear record."""
    try:
        instance, started, ended, party = _run(record)
    except gates.Malformed as why:
        return Reading((), (), (str(why),))
    lines = list(lines)
    found, no_data = [], []
    for tag in (FELL, UNDER):
        some, bad = _lines(lines, tag, instance, lambda fields, tag=tag: _fall(fields, tag))
        found += some
        no_data += bad
    watched, bad = _lines(lines, WATCH, instance, lambda fields: _typed(fields, WATCHED, WATCH))
    no_data += bad
    for player in party:
        no_data += _unproved(player, [w for w in watched if w["player"] == player], started, ended)
    ledge = lambda fall: fall.tag == UNDER and fall.on_ground()
    return Reading(tuple(f for f in found if not ledge(f)), tuple(f for f in found if ledge(f)), tuple(no_data),
                   sum(w["readings"] for w in watched), max((w["gap_ms"] for w in watched), default=0),
                   max((w["blind_ms"] for w in watched), default=0))


def _killed(lines: list, instance: int, spot: tuple[float, float, float]) -> list[Fall] | None:
    """The lines a bot killed at `spot` got there once it was dead; None if nobody was killed there."""
    near = lambda at: math.dist(at, spot) <= CONTROL_YD
    for i, line in enumerate(lines):
        rows, _ = _lines([line], KILLAT, instance,
                         lambda fields: _typed(fields, {"player": "count1", "state": STATES, **SPOT}, KILLAT))
        if not rows or rows[0]["state"] != "strike" or not near((rows[0]["x"], rows[0]["y"], rows[0]["z"])):
            continue
        fallen = [f for tag in (FELL, UNDER)
                  for f in _lines(lines[i + 1:], tag, instance, lambda fields, tag=tag: _fall(fields, tag))[0]]
        return [f for f in fallen if f.player == rows[0]["player"] and f.dead and near(f.at)]
    return None


def control(lines, instance: int) -> str | None:
    """None when the watch proved itself in the control run, by both of its marks: the bot killed on the ground under
    Rom'ogg's room has a dojo_fell line there and a dojo_under line that names that ground, and the one killed 15 yd
    under the room a dojo_under line that counts. Else all that is missing."""
    lines = list(lines)
    deep, high = _killed(lines, instance, CONTROL_SPOT), _killed(lines, instance, CONTROL_HIGH)
    missing = []
    if deep is None:
        missing.append("no member was killed at the control's spot")
    else:
        if not any(f.tag == FELL for f in deep):
            missing.append(f"no {FELL} line of the killed member there")
        if not any(f.tag == UNDER and f.on_ground() for f in deep):
            missing.append(f"no {UNDER} line of the killed member with the ground there")
    if high is None:
        missing.append("no member was killed 15 yd under the room")
    elif not any(f.tag == UNDER and not f.on_ground() for f in high):
        missing.append(f"no counted {UNDER} line of the member killed 15 yd under the room")
    return "; ".join(missing) or None


def _where(fall: Fall) -> str:
    x, y, z = fall.at
    return f"player {fall.player} at {x:.1f} {y:.1f} {z:.1f}"


def bar(readings, size: int, unproven: str | None) -> gates.Gate:
    """The bar over a gate's `size` runs, in order; `unproven` is what `control` said of the build."""
    fallen = [f"run {i}: {f.tag} {_where(f)}{' dead' if f.dead else ''}"
              for i, r in enumerate(readings, 1) for f in r.counted]
    ledges = [f"run {i}: ledge {_where(f)}, ground {f.ground:.1f}" for i, r in enumerate(readings, 1) for f in r.ledges]
    unread = [f"run {i}: {why}" for i, r in enumerate(readings, 1) for why in r.no_data]
    if len(readings) != size:
        unread.append(f"{len(readings)} of {size} runs")
    if unproven:
        unread.append(f"the build's control: {unproven}")
    count = f"{len(fallen)} falls in {len(readings)} runs, {sum(r.readings for r in readings)} readings"
    verdict = "fail" if fallen else "no data" if unread or not readings else "pass"
    return gates.Gate("falls", verdict, "; ".join([count, *fallen, *ledges, *unread]))
