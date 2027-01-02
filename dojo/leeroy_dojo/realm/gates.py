"""The dungeon gates' shared judge: the `key=value` line contract, the runs and the boot log, and the bars every dungeon
words the same way (load, clears, fight length, deaths, not trivial, stimuli, XP). Each dungeon's module (brc, tott)
holds its own contracts, bars and verdict order and judges through these.

Field types:

    count   a non-negative decimal integer          flag    0 or 1
    count1  a count of at least 1                    int     a decimal integer, maybe negative
    rate    a non-negative decimal number (digits, optional fraction)
    ids     comma-separated counts, maybe empty      boss    one of the dungeon's boss names
    <kind>|na   that kind, or na, read as None: a field nothing wrote (TJS's kill fields in a run without the kill)

Fail closed: a set of the wrong size, a missing or malformed line or an empty population makes a gate "no data", never a
pass. A count that a bar wants at 0 has to be shown to count (gate rule H, 2026-12-24): shown, stalls and ends take a
pass away where it isn't, and never a fail; so does ended where the observer missed a boss pull of a stimulus. Verdicts
carry ids and counts only, never a log line's text or a raw value."""

from __future__ import annotations

import collections
import contextlib
import copy
import math
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Callable, ClassVar

FIELD = re.compile(r"(\w+)=(\S*)")
COUNT, INT = re.compile(r"\d+"), re.compile(r"-?\d+")
RATE, IDS = re.compile(r"\d+(?:\.\d+)?"), re.compile(r"(?:\d+(?:,\d+)*)?")
NUMBER = re.compile(r"\b\d+\b")
PARTY = 5  # a set run's members
WORLD_READY = re.compile(r"WORLD: World Initialized In \d+ Minutes \d+ Seconds")
REGROUP_SCHEMA = 15  # the first dungeon-clear record that says whether the party regrouped (its patch 0048)
# How far a regroup may lie behind the run's end: its second is of the world's clock and the run's length of the PC's.
# Two of 171 kept records have an event 3 and 5 s after their end.
CLOCKS_APART_S = 60
# The kinds of lines that hold numbers of a whole run, whichever of them a dungeon has.
WHOLE_RUN = ("mech", "intro", "legs")
# The fields of the dungeons' own lines that hold a creature's entry, and where it stands in them. Every other field
# holds a name, a guid, a spell, a time or a count: tests/test_judge_traces.py has each one sorted.
MOB_FIELDS = {**dict.fromkeys(("entry", "killer", "src"), r"^(\d+)"), "casters": r"(?:^|,)(\d+)",
              "taken5": r"(?:^|,)(\d+)(?=/|$)", "trash": r"(?:^|,)(\d+)(?=:|$)", "zealots": r"(?:^|;)\d+/(\d+)(?=/|$)",
              "m": r"(?:^|;)\d+/\w+(?:/[^/;]*){4}/[01]/(\d+)(?=;|$)"}  # dojo_brc_state's members, the mob each is on


def map_line(map_id: int) -> re.Pattern:
    """A log line naming the map: "map 645", "map id: 645", "MapId 645"."""
    return re.compile(rf"\bmap(?:\W|_){{0,3}}(?:id(?:\W|_){{0,3}})?{map_id}\b", re.IGNORECASE)


class Malformed(ValueError):
    """A line or record that does not meet the contract. Its message names only contract fields."""


@dataclass
class Run:
    record: dict | None
    lines: list[str]
    manual: bool = False
    crashed: bool = False
    no_lines: str | None = None  # why the runner could not assemble its lines, ids and counts only
    dc_lines: tuple[str, ...] | None = None  # the run's DungeonClear.log span, for its hook lines (stonecore R11);
    #                                          None when the runner did not collect it
    bot_lines: tuple[str, ...] | None = None  # its Playerbots.log span, for vortex_pinnacle's watch report; likewise
    no_dc_lines: str | None = None  # why it has no dc_lines, for the watch report (sets.dc_spans)


@dataclass(frozen=True)
class LoadIds:
    entries: frozenset[int]
    guids: frozenset[int]
    spells: frozenset[int]
    scripts: frozenset[str]


@dataclass(frozen=True)
class Boot:
    lines: tuple[str, ...]   # the boot log from the world's start to the first run
    errors: tuple[str, ...]  # its error and warning lines


VERDICTS = ("pass", "fail", "no data", "report")


@dataclass
class Gate:
    name: str
    verdict: str  # one of VERDICTS; partial: every gate of a --seeds run (sets.py), never judged
    detail: str
    lacks: ClassVar[tuple[str, ...]] = ()  # what its stimuli's instances lack, where that took its pass away (ended)


def raw(lines, tag: str) -> list[dict[str, str]]:
    """The key=value fields after `tag`, one dict per line that carries it; a key twice on a line is malformed."""
    marker = re.compile(rf"(?:^|\s){re.escape(tag)}(?:\s|$)")
    out = []
    for line in lines:
        m = marker.search(line)
        if not m:
            continue
        pairs = FIELD.findall(line[m.end():])
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise Malformed(f"{tag}: a field twice")
        out.append(fields)
    return out


def typed(fields: dict[str, str], schema: dict, tag: str, bosses: tuple[str, ...] = ()) -> dict:
    out = {}
    for name, kind in schema.items():
        if name not in fields:
            raise Malformed(f"{tag}: no {name}")
        v = fields[name]
        if isinstance(kind, str) and kind.endswith("|na"):
            if v == "na":
                out[name] = None
                continue
            kind = kind[:-3]
        if kind in ("count", "count1") and COUNT.fullmatch(v) and (kind == "count" or int(v) >= 1):
            out[name] = int(v)
        elif kind == "int" and INT.fullmatch(v):
            out[name] = int(v)
        elif kind == "flag" and v in ("0", "1"):
            out[name] = int(v)
        elif kind == "rate" and RATE.fullmatch(v):
            out[name] = float(v)
        elif kind == "ids" and IDS.fullmatch(v):
            out[name] = tuple(int(x) for x in v.split(",")) if v else ()
        elif kind == "boss" and v in bosses:
            out[name] = v
        elif isinstance(kind, tuple) and v in kind:
            out[name] = v
        else:
            raise Malformed(f"{tag}: bad {name}")
    return out


def rows(lines, tag: str, schema: dict, bosses: tuple[str, ...] = ()) -> list[dict]:
    return [typed(fields, schema, tag, bosses) for fields in raw(lines, tag)]


def whole_line(line: str, tag: str) -> bool:
    """Whether a line is this one alone: its tag, then fields, with no other text before, between or after them."""
    return bool(re.fullmatch(rf"{re.escape(tag)}(?: \w+=\S+)+ *", line))


def apart(fields: dict[str, str], schema: dict) -> dict:
    """These fields, each read on its own: None for one that is missing or cannot be read."""
    out = {}
    for name in schema:
        try:
            out |= typed(fields, {name: schema[name]}, name)
        except Malformed:
            out[name] = None
    return out


def whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def read_record(run: Run, entries: dict[str, int] | None = None) -> tuple[int, int, int] | None:
    """The dc record's bossesKilled, durationS and deaths (a list, or a count); None for a crashed run without one,
    which is evidence of a failed run, not missing data. `entries`: the dungeon's bosses (regroups)."""
    rec = run.record
    if rec is None and run.crashed:
        return None
    if rec is None and run.no_lines is not None:  # the runner took it (runs.pair) and says why
        raise Malformed(run.no_lines)
    if not isinstance(rec, dict):
        raise Malformed("record: missing")
    killed, duration, died = rec.get("bossesKilled"), rec.get("durationS"), rec.get("deaths")
    if not whole(killed) or not whole(duration):
        raise Malformed("record: bad bossesKilled or durationS")
    if isinstance(died, list):
        died = len(died)
    if not whole(died):
        raise Malformed("record: bad deaths")
    regroups(run, entries)
    return killed, duration, died


def regroups(run: Run, entries: dict[str, int] | None = None) -> list[tuple[int, int]]:
    """When the party gave up raising its dead in place and started again at the entrance, and at which boss's disc, as
    (second of the run, creature entry) in order. From REGROUP_SCHEMA on a record without the field is unknown, so
    malformed, never "none"; an older build could not regroup, and neither could one from before there was a schema. A
    regroup after the run's end is malformed, and so is one at a creature that is none of `entries`, the dungeon's
    bosses, where they are given. A crashed run without a record has none to show."""
    rec = run.record
    if not isinstance(rec, dict):
        return []
    if "regroups" not in rec:
        if "schema" in rec and not whole(rec["schema"]):
            raise Malformed("record: bad schema")
        if rec.get("schema", 0) >= REGROUP_SCHEMA:
            raise Malformed("record: no regroups")
        return []
    rows = rec["regroups"]
    if not isinstance(rows, list) or not all(isinstance(r, dict) and whole(r.get("t")) and whole(r.get("entry"))
                                             for r in rows):
        raise Malformed("record: bad regroups")
    found = sorted((r["t"], r["entry"]) for r in rows)
    if found and (not whole(end := rec.get("durationS")) or found[-1][0] > end + CLOCKS_APART_S):
        raise Malformed("record: a regroup after the run's end")
    if entries is not None and (odd := [entry for _, entry in found if entry not in entries.values()]):
        raise Malformed(f"record: a regroup at {odd[0]}, no boss of the dungeon")
    return found


def has_regrouped(run: Run) -> bool:
    """Whether the run's record names a regroup. One that can't be read says nothing here: read_record tells of it."""
    try:
        return bool(regroups(run))
    except Malformed:
        return False


def late_kills(run: Run, done, entries: dict[str, int]) -> set[str]:
    """The bosses of `done` killed in the second of the run's first regroup or after it, by the record's own clock
    (`entries`: each boss's creature entry there). One whose kill the record doesn't time counts as late, in any of his
    rows, and so does everyone with a row that doesn't say whose kill it is."""
    found = regroups(run, entries)
    if not found:
        return set()
    rows = run.record.get("bossTimeline")
    if not isinstance(rows, list) or not all(isinstance(r, dict) and whole(r.get("entry")) for r in rows):
        return set(done)
    at: dict[int, float] = {}
    for row in rows:
        t = row["t"] if whole(row.get("t")) else math.inf
        at[row["entry"]] = max(t, at.get(row["entry"], 0))
    return {boss for boss in done if at.get(entries[boss], math.inf) >= found[0][0]}


def after_regroups(gates_of, sets: tuple[list, ...], entries: dict[str, int]) -> dict[str, Gate]:
    """The bars over the judge's parsed runs, `gates_of(*sets)`, read twice when any run regrouped: as if none had, and
    without what came after a regroup. The worse verdict stands. So a late kill or clear never helps a bar and is never
    one of the needed ones, and a late line that breaks a bar still fails the set (PM 2026-12-24). A number of the whole
    run doesn't tell what of it came after: see before_regroup. A run with an unknown record has no kill and no such
    number to read, and no fail of the first reading becomes no data. What was left out is printed beside every bar it
    changes."""
    counted, left_out = [], []
    for letter, runs in zip("ABCDEFGH", sets):
        read = [_counted(p, entries, f"{letter}{i}") for i, p in enumerate(runs, 1)]
        counted.append([p for p, _ in read])
        left_out += [f"{letter}{i} ({what})" for i, (_, what) in enumerate(read, 1) if what]
    if not left_out:
        return gates_of(*sets)
    full = gates_of(*[[_as_if_none(p) for p in runs] for runs in sets])
    clean, note = gates_of(*counted), "not counted, after a regroup: " + ", ".join(left_out)
    return {name: _worse(gate, clean[name], note) for name, gate in full.items()}


def _as_if_none(p):
    """A parsed run with its record read as if it had no regroup in it, known or not."""
    if not isinstance(p.run.record, dict):
        return p
    q = copy.copy(p)
    q.run = replace(p.run, record={**p.run.record, "regroups": []})
    q.bad = {kind: why for kind, why in p.bad.items() if kind != "record"}
    try:
        q._record()
    except Malformed as why:
        q.bad["record"] = str(why)
    return q


def _counted(p, entries: dict[str, int], place: str = ""):
    """A parsed run as the bars may count it, and what that leaves out; the run itself and "" without a regroup.
    `place`: its set and number, for before_regroup."""
    p = getattr(p, "met_one", p)
    try:
        if not (found := regroups(p.run, entries)):
            return p, ""
        late, why = late_kills(p.run, p.done, entries), ""
    except Malformed as e:
        late, why = set(p.done), str(e)
    q = copy.copy(p)
    q.done = {boss: row for boss, row in p.done.items() if boss not in late}
    q.kills = {boss: row for boss, row in p.kills.items() if boss not in late}
    if why:  # its record is malformed, so cleared() says None or False by itself, and no kill is known as late
        q.bad = {**dict.fromkeys(WHOLE_RUN, why), **p.bad}
        for name in ("walk", "suspect"):  # the Vortex Pinnacle's legs; the Stonecore's line to read all the same
            if hasattr(q, name):
                setattr(q, name, None)
        return q, "unknown"
    q.late, q.regrouped_at = frozenset(late), f"{place} at {found[0][0]} s".strip()
    return q, f"at {found[0][0]} s: " + (" ".join(b for b in entries if b in late) or "no kill")


def late(p) -> frozenset[str]:
    """The bosses whose kills `_counted` left out of a parsed run: seen, so none of them has lost its lines."""
    return getattr(p, "late", frozenset())


def before_regroup(runs: list, *closers: str, need: int = 0) -> tuple[list, list]:
    """The runs whose number of the whole run a bar may read, and a part that names the others, none without any (PM,
    2027-01-01). Nobody can tell what of such a number came after the party's regroup, so the run is none of the good
    ones and shows nothing, and the bar does without it as it does without a lost run, for which `need` others have to
    be there where the bar has no floor of its own. That the run breaks nothing is for after_regroups' first reading to
    say, and holds for a number that can only grow: what broke nothing in the whole run broke nothing before the
    regroup. Another one leaves the run unread. `closers`: the bosses whose deaths end what the number counts. With all
    of them dead before the regroup, each at a time that the record says, the run is read as any other."""
    out = {id(p): p.regrouped_at for p in runs if hasattr(p, "regrouped_at")
           and not (closers and set(closers) <= set(p.done))}
    rest = [p for p in runs if id(p) not in out]
    if not out:
        return runs, []
    short = f", {len(rest)} others (needs {need})" if len(rest) < need else ""
    return rest, [(None if short else True, f"not read here, the party regrouped: {', '.join(out.values())}{short}")]


def _worse(full: Gate, clean: Gate, note: str) -> Gate:
    if full == clean:
        return full
    rank = {"fail": 0, "no data": 1, "pass": 2}
    if full.verdict not in rank or clean.verdict not in rank:
        return Gate(full.name, full.verdict, f"{full.detail}; {note}")
    if rank[full.verdict] < rank[clean.verdict]:
        return Gate(full.name, full.verdict, f"{full.detail}; a line after a regroup counts against the bar; {note}; "
                                             f"without them: {clean.verdict}")
    more = f"; with them: {full.verdict}" if full.verdict != clean.verdict else ""
    return Gate(clean.name, clean.verdict, f"{clean.detail}; {note}{more}")


# The words for what a run does in dungeon-clear's statusTimeline: every `stateStr` of BuildStatusPayload in its
# src/Ai/Dungeon/DungeonClear/Util/DcStatusPublisher.cpp, at the pin 92b250f; no patch of our series adds one. Of a long
# timeline it keeps the first 50 rows and the last 150, with a row "..." between them: a fight there isn't seen.
STATES = ("off", "paused", "pulling", "fighting_boss", "fighting_trash", "door_blocked", "resting", "looting",
          "stalled", "clearing_room", "event", "recovering", "pursuing", "pathing", "moving", "idle")


def failed(record: dict) -> bool:
    """Whether the record says that its run ended without success: an empty or missing result says nothing."""
    result = record.get("result")
    return isinstance(result, str) and result not in ("", "success")


def _mobs(record, strict: bool = False) -> list:
    """The entries that dungeon-clear's record names: the wipe's opponent, each death's, each pull's and each kill's.
    One that cannot be read is left out, or with `strict` it is malformed, and so is a record that doesn't hold every
    pull: dungeon-clear keeps the first 500 and counts the others in `pullsElided`."""
    record = record if isinstance(record, dict) else {}
    found = [record.get("wipeOpponentEntry")]
    for name, key in (("deaths", "opponentEntry"), ("pulls", "entry"), ("bossTimeline", "entry")):
        rows = record.get(name)
        if strict and not isinstance(rows, list):
            raise Malformed(f"its record's {name} cannot be read")
        found += [row.get(key) if isinstance(row, dict) else None for row in (rows if isinstance(rows, list) else ())]
    if strict and not all(whole(entry) for entry in found):
        raise Malformed("its record's mobs cannot be read")
    if strict and record.get("pullsElided") != 0:
        raise Malformed("its record doesn't hold every pull")
    return [entry for entry in found if whole(entry) and entry]


def met(record) -> frozenset[int]:
    """The mobs that dungeon-clear's record names, as far as it can be read: a trace of how far its run got."""
    return frozenset(_mobs(record))


def killed(record) -> frozenset[int]:
    """The mobs whose kill dungeon-clear's record names, as far as it can be read."""
    return met({"bossTimeline": record.get("bossTimeline")} if isinstance(record, dict) else None)


def named(record) -> frozenset[int]:
    """The mobs that the record names, or Malformed if one of its lists can't be read or if it tells of somebody without
    saying whom (review of #884, I3): a kill without an entry that is no objective's, a wipe or a death on a boss
    without his, or more kills and objectives than it lists. dungeon-clear counts no more than its rows, and says of
    every wipe and death whether it was on a boss."""
    names = frozenset(_mobs(record, True))
    ends = [(record["wipeOpponentEntry"], record.get("wipeOnBoss")),
            *((row["opponentEntry"], row.get("onBoss")) for row in record["deaths"])]
    if any(not entry and on_boss is not False for entry, on_boss in ends):
        raise Malformed("its record tells of a wipe or a death on a boss, and not on whom")
    if any(not row["entry"] and row.get("via") != "anchor" for row in record["bossTimeline"]):
        raise Malformed("its record tells of a kill, and not whose")
    if not whole(count := record.get("bossesKilled")) or count > len(record["bossTimeline"]):
        raise Malformed("its record counts more kills than it lists")
    return names


def unsaid(p, boss: str, behind: tuple[str, ...], met: dict[int, str], pulled) -> str | None:
    """Why a run without the boss's kill isn't said to have ended before it by its lines and by dungeon-clear's record,
    or None (PM, 2026-12-30). Its mech line, which says whom it killed, can't be read, a pull of his has no end in its
    lines, or one tells of a boss behind him; or the record can't be read or is no failure, names his kill or that of
    one behind him, names one of them or a regroup at his disc while no line shows a pull of his (`pulled`), or lists
    more kills than the lines show, whoever they were. Its bossesKilled says nothing of him, for it may count
    objectives."""
    if "mech" in p.bad:
        return p.bad["mech"]
    if boss in p.unended:
        return f"no line tells the end of {boss}'s pull"
    if on := next((b for b in behind if b in p.done or b in pulled or b in p.told), None):
        return f"{boss} has no kill, but the run got to {on}"
    record = p.run.record
    if "record" in p.bad or not isinstance(record, dict):
        return p.bad.get("record", "record: missing")
    try:
        names = named(record) | {entry for _, entry in regroups(p.run)}
    except Malformed as why:
        return str(why)
    if not failed(record):
        return "its record is a success or has no result"
    kills = killed(record)
    for one in (boss, *behind):
        mobs = {entry for entry, name in met.items() if name == one}
        if mobs & kills or mobs & names and one not in pulled:
            return f"dungeon-clear's record names {one}"
    shown = len(p.done) + len(late(p))
    if (listed := sum(1 for row in record["bossTimeline"] if row["entry"])) > shown:
        return f"dungeon-clear's record lists {listed} kills, the lines show {shown}"
    return None


def both_say(bars: list[Gate], runs: list, leaves: dict[str, tuple[str, ...]], why) -> list[Gate]:
    """Set A's bars, each pass of one on a boss's fight taken back that leaves a run out which its lines and
    dungeon-clear's record don't both show to have ended before his kill (rule E; PM, 2026-12-30, for every boss).
    `leaves` has the bosses of each such bar, and why(p, boss) what is missing in a run without his kill, or None."""
    out = []
    for bar in bars:
        gone = [(i, next(filter(None, (why(p, b) for b in leaves.get(bar.name, ()) if b not in p.done)), None))
                for i, p in enumerate(runs, 1)] if bar.verdict == "pass" else []
        lost = [f"run {i} may not be left out: {reason}" for i, reason in gone if reason]
        out.append(Gate(bar.name, "no data", "; ".join([bar.detail, *lost])) if lost else bar)
    return out


def got_no_further(run: Run, mobs, most: int, entries: dict[str, int] | None = None) -> None:
    """Rule E, for a run that its lines say ended before a boss (PM, 2026-12-25): dungeon-clear's own record has to say
    so too, or this is malformed. The record is whole and no success, counts at most the `most` kills and objectives
    that stand before him, and names none of `mobs`. `entries`: the dungeon's bosses, for its regroups."""
    record = run.record
    if run.manual or run.crashed or not isinstance(record, dict):
        raise Malformed("no sound record")
    if not failed(record):
        raise Malformed("its record is a success or has no result")
    read_record(run, entries)
    if record["bossesKilled"] > most:
        raise Malformed(f"its record counts {record['bossesKilled']} kills and objectives")
    if seen := sorted(named(record).intersection(mobs)):
        raise Malformed(f"its record names {seen[0]}")
    if seen := [entry for _, entry in regroups(run) if entry in mobs]:
        raise Malformed(f"its party regrouped at {seen[0]}")


def met_no_boss(run: Run, mobs, most: int, entries: dict[str, int] | None = None) -> None:
    """The same for a run without an encounter line, which ended before the first boss: its record tells of no kill of a
    boss either, and of no second of a fight with one, in a timeline whose every row says what the run did."""
    got_no_further(run, mobs, most, entries)
    record = run.record
    status = record.get("statusTimeline")
    if not isinstance(status, list) or not status or \
            not all(isinstance(row, dict) and row.get("state") in STATES for row in status):
        raise Malformed("its record's statusTimeline cannot be read")
    if any(row["entry"] or row.get("via") != "anchor" for row in record["bossTimeline"]) or \
            any(row["state"] == "fighting_boss" for row in status):
        raise Malformed("its record tells of a boss")


def no_more(p, dungeon: str, early: re.Pattern, mobs) -> None:
    """Malformed if any of the dungeon's own lines in the parsed run, glued to other text or not, is not one that a run
    writes on its way to a boss, alone in its log line, whole and with every field (`early`, whose group is the mob that
    the line names), if it names one of `mobs`, or if one of them can't be read (PM, 2026-12-30)."""
    if p.torn:
        raise Malformed(TORN)
    tag = re.compile(rf"(?:dojo_|(?<![a-zA-Z])){dungeon}_|{_start(dungeon)}\w")
    for line in p.run.lines:
        if tag.search(line):
            own = early.fullmatch(line) if len(tag.findall(line)) == 1 else None
            if not own or (own[1] or "").isdigit() and int(own[1]) in mobs:
                raise Malformed("a line of its log tells of more")


def leave_out_early(runs: list, first: str, early, parse) -> list:
    """Set A's parsed runs, with one that ended before the first boss read as a run that fought nothing. Every bar on a
    fight leaves it out, his own too: rule E for late bosses, the owner's decision of 2026-12-30 for the first one, on
    the same conditions (PM, 2026-12-25). Those over the whole run read it as it is, and in G2 it is a non-clear.
    early(p) raises Malformed for a run that doesn't prove it. At most one is read so, for nine of the ten have to have
    reached him, as their lines show with the end of each pull: else each stays unread for want of one. One whose record
    names a regroup, or doesn't say, may have met a boss: after_regroups reads it both ways."""
    alone = []
    for i, p in enumerate(runs):
        if not p.no_encounter:
            continue
        try:
            if "record" in (read := _as_if_none(p)).bad:
                raise Malformed("its record cannot be read")
            early(read)
            alone.append(i)
        except Malformed as e:
            p.bad["encounter"] += f" ({e})"
    why = too_few(runs, first, alone, lambda p: first in p.engaged | p.wiped | set(p.done))
    if not why:
        return [_both_ways(p, parse(p, True)) if i in alone else p for i, p in enumerate(runs)]
    for i in alone:
        runs[i].bad["encounter"] += f" ({why})"
    return runs


def _both_ways(unread, left_out):
    """The run as one that fought nothing, and with a regroup beside it (`met_one`) as the unread one that it is then:
    a party regroups only at a boss's disc."""
    try:
        why = "its party regrouped" if regroups(unread.run) else ""
    except Malformed as e:
        why = str(e)
    if why:
        unread.bad["encounter"] += f" ({why})"
        left_out.met_one = unread
    return left_out


def too_few(runs: list, first: str, alone: list[int], shows) -> str:
    """Why the runs `alone`, which ended before the first boss, may not be left out: at most one is, and each of the
    others' lines have to show him (`shows`) and the end of each pull. "" if nothing is missing."""
    if len(alone) > 1:
        return f"{len(alone)} runs ended before the first boss, at most 1 is left out"
    blank = [i for i, p in enumerate(runs) if i not in alone and not (shows(p) and first not in p.unended)]
    return f"the lines of run {blank[0] + 1} don't show {first} and the end of each pull" if alone and blank else ""


def problem(runs: list, size: int, kinds: tuple[str, ...]) -> str | None:
    if len(runs) != size:
        return f"{len(runs)} runs; the bar needs {size}"
    for i, p in enumerate(runs, 1):
        for kind in kinds:
            if kind in p.bad:
                return f"run {i}: {p.bad[kind]}"
    return None


def ratio(runs: list, ok, need: int, label: str, unread: int = 0):
    """`need` of the runs, and `unread` more without a reading: a fail they could not rescue is known, anything else
    with one unread is no data."""
    good = sum(1 for p in runs if ok(p))
    detail = f"{label} {good}/{len(runs)} (needs {need})"
    if not unread:
        return good >= need, detail
    return (False if good + unread < need else None), f"{detail}, {unread} unread"


def every(population: list, ok, label: str, unread: int = 0):
    """Every run of the population, and `unread` more without a reading: one that fails is a known fail."""
    bad = sum(1 for p in population if not ok(p))
    more = f", {unread} unread" if unread else ""
    if not population:
        return None, f"{label}: no runs to judge{more}"
    detail = f"{label} {len(population) - bad}/{len(population)}{more}"
    return (bad == 0 if bad or not unread else None), detail


def gate(name: str, parts: list, fail_first: bool = False) -> Gate:
    """With fail_first, a part that fails makes the bar fail whatever another part could not read."""
    detail = "; ".join(d for _, d in parts)
    if fail_first and any(ok is False for ok, _ in parts):
        return Gate(name, "fail", detail)
    if any(ok is None for ok, _ in parts):
        return Gate(name, "no data", detail)
    return Gate(name, "pass" if all(ok for ok, _ in parts) else "fail", detail)


def seen(runs: list, stimuli: dict, shows, named=()) -> dict[str, float]:
    """The most that each count of the mech line read in this build: in the sets' runs, and in what `shows` takes from
    each whole line of the stimuli and of `named`, the lines of a stimulus's instance or of a run that a person named
    (`realm sets --shown-by`)."""
    most: dict[str, float] = {}
    for row in (*(p.mech for p in runs if "mech" not in p.bad),
                *(shows(line) for lines in (*stimuli.values(), named) for line in lines)):
        for name, value in row.items():
            most[name] = max(most.get(name, 0), value or 0)
    return most


def shown(part, most: dict[str, float], *counts: str):
    """Gate rule H: a part that passes on a count at 0 needs that very count above 0 once in the build."""
    ok, detail = part
    never = [name for name in counts if not most.get(name)]
    if ok is not True or not never:
        return part
    return None, f"{detail}; " + ", ".join(f"{name} never above 0 in this build" for name in never)


def stalls(part, most: dict[str, float], runs: list):
    """Gate rule H for "dungeon-clear never stalled at this place": stall_samples shows that the reading finds a stall
    anywhere, and has to hold every stall in which dungeon-clear's own record says that a run ended. Each record has to
    say whether it did: `stallAtEnd` is empty without one, never missing."""
    ok, detail = part
    records = [p.run.record for p in runs if isinstance(p.run.record, dict)]
    mute = sum(1 for record in records if not isinstance(record.get("stallAtEnd"), str))
    if ok is True and mute:
        return None, f"{detail}; {mute} run{'s' * (mute > 1)} without word of whether it ended in a stall"
    lacks = sum(1 for p in runs if isinstance(p.run.record, dict) and p.run.record.get("stallAtEnd")
                and "mech" not in p.bad and not p.mech.get("stall_samples"))
    if ok is True and lacks:
        return None, f"{detail}; {lacks} run{'s' * (lacks > 1)} ended in a stall that stall_samples lacks"
    return shown(part, most, "stall_samples")


def _loose_ends(lines: list[str], prefix: str, bosses: tuple[str, ...], others: tuple[str, ...] = ()) -> list[str]:
    """What the run's lines don't agree on. Each field that is counted here is read first: Malformed without one."""
    script = rows(lines, f"{prefix}_encounter", {"boss": "boss", "event": ("engage", "wipe", "done", *others),
                                                 "alive": "count", "deaths": "count"}, bosses)
    fights = rows(lines, f"dojo_{prefix}_fight", {"boss": "boss", "pull": "count1", "result": ("kill", "wipe")}, bosses)
    # Blackrock's observer alone says at a member's death at whom it was and how many are left.
    deaths = rows(lines, "dojo_brc_death", {"boss": (*bosses, "none"), "pull": "count", "alive": "count"}) \
        if prefix == "brc" else []
    alive: dict[str, int] = {}
    told = Counter()  # the most deaths that an event since the boss's last engage tells of
    engaged, ended, wiped, lost = Counter(), Counter(), Counter(), Counter()
    out = []
    for r in script:
        boss, event = r["boss"], r["event"]
        if event == "engage":
            engaged[boss] += 1
            alive[boss] = r["alive"]
            told[boss] = 0
        elif event in others:
            told[boss] = max(told[boss], r["deaths"])
        else:
            ended[boss] += 1
            wiped[boss] += event == "wipe"
            there = alive.pop(boss, PARTY)
            if told[boss] > r["deaths"]:
                out.append(f"{boss}'s pull ended with {r['deaths']} deaths, and an event inside it tells of "
                           f"{told[boss]}")
            if event == "done" and r["alive"] + r["deaths"] < there:
                out.append(f"{boss} killed with {r['alive']} of {there} alive and {r['deaths']} deaths")
    for r in fights:
        lost[r["boss"]] += r["result"] == "wipe"
    pulls = {(r["boss"], r["pull"]) for r in fights}
    for boss in sorted({*engaged, *ended, *lost}):
        if wiped[boss] != lost[boss]:
            out.append(f"{boss} wiped {wiped[boss]} times, {lost[boss]} by the fight lines")
        if engaged[boss] != ended[boss]:
            out.append(f"{boss} engaged {engaged[boss]} times and ended {ended[boss]}")
    dead = {(r["boss"], r["pull"]) for r in deaths if r["alive"] == 0 and r["boss"] != "none"}
    out += [f"the whole group died at {boss} in pull {pull}, which has no end" for boss, pull in sorted(dead - pulls)]
    return out


def ends(bar: Gate, runs: list, prefix: str, bosses: tuple[str, ...], others: tuple[str, ...] = ()) -> Gate:
    """The bar on wipes and deaths (G5) passes on lines that nobody wrote, so its pass needs each run's lines to agree
    (gate rule H), per boss: the script's wipe lines with the observer's fight lines, the engages with the ends, the
    members missing at a kill with its deaths, and a group that died to the last member with an end of that pull.
    `others`: the events of the script's own beside engage, wipe and done. No pull begins or ends with them, but none in
    a pull may tell of more deaths than its end does."""
    if bar.verdict != "pass":
        return bar
    loose = []
    for number, p in enumerate(runs, 1):
        try:
            loose += [f"run {number}: {why}" for why in _loose_ends(p.run.lines, prefix, bosses, others)]
        except Malformed as e:
            loose.append(f"run {number}: {e}")
    return Gate(bar.name, "no data", "; ".join([bar.detail, *loose])) if loose else bar


def set_gate(name: str, runs: list, size: int, kinds: tuple[str, ...], parts_of, fail_first: bool = False) -> Gate:
    why = problem(runs, size, kinds)
    if why:
        return Gate(name, "no data", why)
    return gate(name, parts_of(runs), fail_first)


def load(boot: Boot | tuple[Boot, ...] | None, ids: LoadIds, counts: dict[str, int] | None, map_id: int,
         label: str) -> Gate:
    """G1: no error or warning line of the boot log names the map, an entry, guid or spell of the dungeon's installed
    rows, or one of its script names. `counts` are the sizes the dry run printed; ids of other sizes were read from the
    wrong rows, and no counts at all is no data. `boot` may be every boot of the sets (brc-dojo-gate 2c, G1 on every
    boot): an id named in any initialised boot fails, and otherwise any boot that never reached World Initialized is
    no data, so it never hides behind one that did."""
    sizes = {"entries": len(ids.entries), "guids": len(ids.guids), "spells": len(ids.spells)}
    if not counts or sizes != counts or not ids.scripts:
        return Gate("G1", "no data", f"{label} ids " + " ".join(f"{k}={v}/{(counts or {}).get(k, '?')}"
                                                              for k, v in sizes.items())
                    + f" scripts={len(ids.scripts)}")
    if boot is None or boot == ():
        return Gate("G1", "no data", "no boot log")
    if isinstance(boot, Boot):
        return _load_one(boot, ids, map_id, label)
    judged = [_load_one(b, ids, map_id, label) for b in boot]
    for verdict in ("fail", "no data"):
        bad = [i for i, gate in enumerate(judged, 1) if gate.verdict == verdict]
        if bad:
            return Gate("G1", verdict, "; ".join(f"boot {i} of {len(judged)}: {judged[i - 1].detail}" for i in bad))
    errors = sum(len(b.errors) for b in boot)
    return Gate("G1", "pass", f"{len(judged)} boots, {errors} error and warning lines, none names a {label} id")


def _load_one(boot: Boot, ids: LoadIds, map_id: int, label: str) -> Gate:
    if not any(WORLD_READY.search(line) for line in boot.lines):
        return Gate("G1", "no data", f"the boot log ({len(boot.lines)} lines) never reached World Initialized")
    on_map = map_line(map_id)
    numbered = ids.entries | ids.guids | ids.spells
    named: set[str] = set()
    hits = 0
    for line in boot.errors:
        line_ids = {str(n) for n in {int(x) for x in NUMBER.findall(line)} & numbered}
        if on_map.search(line):
            line_ids.add(f"map {map_id}")
        line_ids |= {f"script {i}" for i, s in enumerate(sorted(ids.scripts)) if s in line}
        if line_ids:
            hits += 1
            named |= line_ids
    if hits:
        return Gate("G1", "fail", f"{hits} boot lines name {label} ids: {', '.join(sorted(named))}")
    return Gate("G1", "pass", f"{len(boot.errors)} error and warning lines, none names a {label} id")


def clears(name: str, runs: list, size: int, need: int, fail_first: bool = False) -> Gate:
    """`need` of `size` runs cleared, each run's cleared() deciding; one it cannot judge is no data, with its reason.
    With fail_first, too few clears for the unjudged runs to rescue is a fail."""
    if len(runs) != size:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {size}")
    states = [p.cleared() for p in runs]
    if None in states:
        i = states.index(None)
        why = f"run {i + 1}: {runs[i].clear_problem()}"
        if fail_first and states.count(True) + states.count(None) < need:
            return Gate(name, "fail", f"{states.count(True)}/{size} cleared (needs {need}), "
                                      f"{states.count(None)} unread; {why}")
        return Gate(name, "no data", why)
    cleared = sum(states)
    crashed = sum(1 for p in runs if p.run.crashed)
    manual = sum(1 for p in runs if p.run.manual)
    return Gate(name, "pass" if cleared >= need else "fail",
                f"{cleared}/{size} cleared (needs {need}); crashed {crashed}, manual {manual}")


def fight_length(runs: list, bosses: tuple[str, ...], windows_ms: dict[str, tuple[int, int]], min_kill_ms: int,
                 floors_ms: dict[str, int] | None = None):
    """Each boss's median kill (its done line's ms) inside its window, and no kill under the minimum or the boss's own
    floor."""
    parts = []
    for boss in bosses:
        kills = [p.done[boss]["ms"] for p in runs if boss in p.done]
        if not kills:
            parts.append((None, f"{boss}: no kills"))
            continue
        lo, hi = windows_ms[boss]
        floor = max(min_kill_ms, (floors_ms or {}).get(boss, 0))
        median, fastest = statistics.median(kills), min(kills)
        parts.append((lo <= median <= hi and fastest >= floor,
                      f"{boss} median {median / 1000:.3f} s ({lo // 1000}-{hi // 1000}), fastest "
                      f"{fastest / 1000:.3f} s, kills {len(kills)}"))
    return parts


def unended(lines, encounter: str, fight: str) -> set[str]:
    """The bosses with a pull whose end the script's encounter lines do not tell: an engage that neither a wipe nor a
    done follows, or a wipe or kill of which only the observer's fight lines tell. A run stopped inside a fight has one
    too. A line that cannot be read tells nothing here; its own kind's parser judges it."""
    def told(tag, name):
        for line in lines:
            try:
                yield from ((r["boss"], r[name]) for r in raw([line], tag) if "boss" in r and name in r)
            except Malformed:
                continue

    lost, inside, ends = set(), set(), collections.Counter()
    for boss, event in told(encounter, "event"):
        if event == "engage":
            lost |= {boss} & inside
            inside.add(boss)
        elif event in ("wipe", "done"):
            inside.discard(boss)
            ends[boss, event] += 1
    seen = collections.Counter((boss, {"kill": "done"}.get(result, result)) for boss, result in told(fight, "result"))
    return lost | inside | {boss for boss, event in seen - ends}


def _start(dungeon: str) -> str:
    """How a dungeon's own line begins, with its `dojo_` or without. Blackrock's is read with other text glued to its
    front too, as a torn log has it; `sc_` and `vp_` also end other words."""
    return "brc_" if dungeon == "brc" else rf"(?<![a-zA-Z0-9-]){dungeon}_"


def told(lines, dungeon: str, met: dict[int, str], spells=None, own=None) -> set[str]:
    """What a dungeon's own lines tell of, torn or not: a boss by his name, a boss or a step by the entry of a mob
    (`met`), whoever's pull the line is of, by the spell of a hit (`spells`) or by a line of his alone (`own`). An entry
    counts as long as it can still be read."""
    tag, found = re.compile(rf"{_start(dungeon)}\w+"), set()
    own = {what: re.compile(rf"(?:{line})(?:\s|$)") for what, line in (own or {}).items()}
    for line in lines:
        if not (at := tag.search(line)):
            continue
        for key, value in FIELD.findall(line, at.end()):
            if key == "boss":
                found.add(value)
            elif key in MOB_FIELDS:
                found |= {met[int(n)] for n in re.findall(MOB_FIELDS[key], value) if int(n) in met}
            elif key == "spell" and spells and at[0].endswith("_hit") and COUNT.fullmatch(value):
                found |= {spells[int(value)]} if int(value) in spells else set()
        found |= {what for what, line_of in own.items() if line_of.search(line)}
    return found


def dead(lines, dungeon: str, entries: dict[str, int], own=None, at_kill=None) -> set[str]:
    """The bosses whose death a dungeon's own lines tell of, torn or not: a pull's result (`own`: his lines that have
    one and don't name him), a line that stands at his kill alone (`at_kill`), his loot or credit, a mob of his back
    after it, or his body by its entry."""
    found = set()
    for boss, entry in entries.items():
        alone = f"{at_kill[boss]}(?:\\s|$)|" if boss in (at_kill or {}) else ""
        line = re.compile(rf"{_start(dungeon)}(?:{alone}\w+ .*\bboss={boss} .*\bresult=kill(?:\s|$)|"
                          rf"(?:{(own or {}).get(boss, boss)}) .*\bresult=kill(?:\s|$)|"
                          rf"(?:loot|back|credit_lost) .*\bboss={boss}(?:\s|$)|"
                          rf"(?:gold|trash .*\bevent=died) .*\bentry={entry}(?!\d))")
        if any(line.search(x) for x in lines):
            found.add(boss)
    return found


# What a field can hold that says how far a run got: a list has a digit in it, unless it is empty (`none`), and each of
# dojo_brc_state's members ends in what it is on, so that a cut one shows. A boss's name stands beside them, and every
# other field that a line always has holds something.
_MEMBER = r"\d+/[thd](?:/[^/;]+){5}/(?:none|boss|chain|trash|\d{5,})"
CAN_HOLD = {**dict.fromkeys(("dead", "entry", "post", "pull", "spell", "src", "stacks", "to"), COUNT.pattern),
            **dict.fromkeys(("taken5", "trash"), r"none|\w.*\d.*"), "killer": r"none|env|player|\d+",
            **dict.fromkeys(("tank", "heal"), "0|1|na"),
            "m": f"none|{_MEMBER}(?:;{_MEMBER})*",
            "event": "join|died|left|engage|wipe|done|beaten|bounds_end|breath_retry|hydro_rearm|burst_rearm",
            "result": "kill|wipe|reset|lost|unknown", "step": "sent|moved|attackable"}
TORN = "a line of its log can't be read"


def torn(lines, dungeon: str, bosses: tuple[str, ...], holds: dict[str, str]) -> bool:
    """Whether a run has a line that may have told how far it got and can't be read. `holds` has the names of the lines
    that tell so, each with the fields that say it and the one right behind them, without which the line was cut there.
    Such a line has other text glued to its front, inside its name or right behind it, lacks its head, its name behind
    it or one of these fields, or has something in one that never stands there, as a boss that the dungeon doesn't know.
    A boss whose name no line of ours stands before had one. Nobody can say what it told, so no bar may leave its run
    out (PM, 2026-12-30)."""
    can = {**CAN_HOLD, "boss": "|".join((*bosses, "none")), "from": rf"\d+|{dungeon}-(?:{'|'.join(bosses)})"}
    own = re.compile(rf"(?:dojo_)?(?:{'|'.join({name.removeprefix('dojo_') for name in holds})})(?!\w)")
    cut = re.compile(rf"(?:dojo_|{_start(dungeon)})\w*$|{_start(dungeon)}\s|"  # inside its name, or without it
                     rf"{_start(dungeon)}[a-z0-9_]*[^a-z0-9_\s]")  # or where other text follows
    him = re.compile(rf"\bboss=(?:{'|'.join(bosses)})\b")
    ours = re.compile(rf"{_start(dungeon)}\w+ .*\bboss=")
    for line in lines:
        head = re.match(r"(\w*)\s?\b\w+=", line)  # what is left of its name, if only the field that it begins with
        if cut.search(line) or him.search(line) and not ours.search(line):
            return True
        if head and head[1] not in holds and any(name.endswith(head[1]) for name in holds):
            return True
        for at in own.finditer(line):
            if at[0] not in holds or at.start() and not line[at.start() - 1].isspace():
                return True
            fields = FIELD.findall(line, at.end())
            for name in holds[at[0]].split():
                got = [value for key, value in fields if key == name]
                if not got or not all(re.fullmatch(can.get(name, r"\S+"), value) for value in got):
                    return True
    return False


def deaths(runs: list, bosses: tuple[str, ...]):
    """G5. A run with an unended pull of a boss may hold one more wipe or kill of them than its lines tell: neither
    bar passes that such a run could still fail. What the lines do tell can always fail one."""
    cleared = [p.deaths for p in runs if p.cleared()]
    parts = [(statistics.median(cleared) <= 2, f"median deaths a clear {statistics.median(cleared):g} (max 2)")
             if cleared else (None, "deaths a clear: no cleared run")]
    for boss in bosses:
        kill_deaths = [p.done[boss]["deaths"] for p in runs if boss in p.done]
        lost = [p for p in runs if boss in p.unended]
        if kill_deaths:
            ok, hidden = statistics.median(kill_deaths) <= 1, sum(1 for p in lost if boss not in p.done)
            if ok and statistics.median(kill_deaths + [math.inf] * hidden) > 1:
                ok = None
            parts.append((ok, f"{boss} kill-pull deaths median {statistics.median(kill_deaths):g} (max 1)"
                              + _lost_ends(hidden)))
        else:
            parts.append((None, f"{boss}: no kills"))
        wipes, hidden = sum(1 for p in runs if boss in p.wiped), sum(1 for p in lost if boss not in p.wiped)
        parts.append((False if wipes > 2 else None if wipes + hidden > 2 else True,
                      f"{boss} wiped in {wipes}/{len(runs)} runs (max 2)" + _lost_ends(hidden)))
    return parts


def _lost_ends(count: int) -> str:
    return f", {count} with a pull whose end is lost" if count else ""


def not_trivial(runs: list, bosses: tuple[str, ...], need: int):
    """At least `need` of the bosses with the tank's median loss at 2% of its maximum health a second or more."""
    medians = {}
    for boss in bosses:
        rates = [p.kills[boss]["tank_loss_pct_s"] for p in runs if boss in p.kills]
        if not rates:
            return [(None, f"{boss}: no kill lines")]
        medians[boss] = statistics.median(rates)
    hard = [b for b, m in medians.items() if m >= 2.0]
    return [(len(hard) >= need, f"{len(hard)} bosses at 2%/s or more (needs {need}): "
                                + " ".join(f"{b}={m:.2f}" for b, m in medians.items()))]


def stim(stimuli: dict, name: str, tag: str, schemas: dict, xp_level: int,
         bosses: tuple[str, ...] = ()) -> tuple[list[dict] | None, str]:
    """Every line given for one stimulus, typed; a line naming another stimulus (or none), or an xp line at any level
    but xp_level, is malformed."""
    try:
        out = []
        for fields in raw(stimuli.get(name, []), tag):
            if fields.get("name") != name:
                raise Malformed(f"stimulus {name}: a line of another stimulus")
            out.append(typed(fields, schemas[name], f"stimulus {name}", bosses))
            if name == "xp" and out[-1]["level"] != xp_level:
                raise Malformed(f"stimulus xp: level {out[-1]['level']}, not {xp_level}")
    except Malformed as e:
        return None, str(e)
    return (out, "") if out else (None, f"no {name} stimulus")


PULL_END = {"instance": "count1", "pull": "count1", "boss": "boss",
            "result": ("kill", "wipe", "reset", "lost", "unknown"), "ms": "count", "boss_pct": "rate|na",
            "alive": "count|na"}


@dataclass(frozen=True, eq=False)
class Instance:
    """What a judge reads of a stimulus's own instance in Server.log beside the line that its native reports. The
    stimulus runner takes it from the log of the stimulus's boot (stim.read_instances)."""
    tags: tuple[str, str]  # its first line's and its last's (runs.spans)
    shows: Callable  # (line) -> {count: value}: what a whole line shows to be above 0 (gate rule H)
    end: str = ""  # the line that ends each boss pull
    fields: dict = field(default_factory=dict)  # that line's
    bosses: tuple[str, ...] = ()
    engaged: dict = field(default_factory=dict)  # by name, for each stimulus of it the boss of every pull asked for
    left: dict = field(default_factory=dict)  # by name, the boss whose pull there ends as the fixture leaves (_left)
    reads: dict = field(default_factory=dict)  # by gate, the stimuli it is judged from


def ended(bars: list[Gate], stimuli: dict, own: Instance) -> list[Gate]:
    """A stimulus's reading counts once the observer saw every boss pull that it made (PM, 2026-12-31): a gate passes
    with the first line of each instance of its stimuli, which says that the log was read, and an end line of each pull
    there, a boss killed on the way included. Without them the gate has no data. It never fails for it, and how a pull
    ended is not judged: one of under a second may end as lost (A31). Only where an earlier pull of the boss may go
    unseen does an end have to say whose it is (_left). What took a pass away stands in the gate's `lacks` too: no set
    starts over it (sets.py)."""
    out = []
    for bar in bars:
        lacks = [f"{name}: {why}" for name in own.reads.get(bar.name, ()) if bar.verdict == "pass"
                 for why in (*_no_ends(stimuli.get(name) or [], own, own.engaged[name]),
                             *_left(stimuli.get(name) or [], own, own.left.get(name)))]
        if lacks:
            bar = Gate(bar.name, "no data", "; ".join([bar.detail, *lacks]))
            bar.lacks = tuple(lacks)
        out.append(bar)
    return out


def _ends(lines: list[str], own: Instance) -> tuple[list[int], list[dict]]:
    """The instances that these lines open, and the whole end lines of theirs."""
    def read(tag, schema):
        for line in lines:
            with contextlib.suppress(Malformed):
                yield from ((line, row) for row in rows([line], tag, schema, own.bosses))

    opened = [row["instance"] for _, row in read(own.tags[0], {"instance": "count1"})]
    return opened, [row for line, row in read(own.end, own.fields)
                    if whole_line(line, own.end) and row["instance"] in opened]


def _left(lines: list[str], own: Instance, boss: str | None) -> list[str]:
    """What is wrong with the ends of a stimulus that pulls this boss more than once, an earlier pull too short to be
    seen for sure. The observer numbers the pulls that it saw, so the last one is the pull that was played out, and that
    one alone ends as lost: the party left in it. An earlier one's end may be missing, but only if the numbers don't say
    that it was seen, and every end line that is there has to be whole."""
    if not boss:
        return []
    ends = _ends(lines, own)[1]
    his = sorted((row["pull"], row["result"]) for row in ends if row["boss"] == boss)
    if len(ends) < sum(own.end in line for line in lines):
        return ["an end line is not whole"]
    if [pull for pull, _ in his] != [*range(1, len(his) + 1)]:
        return [f"an end line of {boss}'s pulls is missing or there twice"]
    return [f"{boss}'s pull that the fixture left in has no end line"] if his and his[-1][1] != "lost" else []


def _no_ends(lines: list[str], own: Instance, cases: tuple) -> list[str]:
    """What these stimuli's instances lack, each stimulus matched with one of its own: the ones with the most pulls
    first, and each with the instance that lacks the least of it."""
    opened, ends = _ends(lines, own)
    pulls = {instance: {(row["boss"], row["pull"]) for row in ends if row["instance"] == instance}
             for instance in opened}

    def lacks(instance, made):
        return Counter(made) - Counter(boss for boss, _ in pulls[instance])

    out = []
    for made in sorted(cases, key=len, reverse=True):
        if not pulls:
            out.append("its instance's log was not read")
            continue
        its = min(pulls, key=lambda instance: (lacks(instance, made).total(), len(pulls[instance])))
        for boss, n in lacks(its, made).items():
            of = made.count(boss)
            out.append(f"{boss}'s pull has no end line" if of == 1 else
                       f"{n} of {boss}'s {of} pulls {'has' if n == 1 else 'have'} no end line")
        del pulls[its]
    return out


def xp(rows_or_none, why: str, gate_name: str) -> Gate:
    """The clear at the XP level gave 30-36% of that level's XP, in every xp line."""
    if rows_or_none is None:
        return Gate(gate_name, "no data", why)
    inside = [30 * s["needed"] <= 100 * s["gained"] <= 36 * s["needed"] for s in rows_or_none]
    shares = " ".join(f"{100 * s['gained'] / s['needed']:.3f}%" for s in rows_or_none)
    return Gate(gate_name, "pass" if all(inside) else "fail",
                f"{sum(inside)}/{len(rows_or_none)} inside 30-36%: {shares}")


def xp_lines(runs: list[Run], cap: int, tag: str, xp_level: int) -> tuple[list[str], str]:
    """The xp stimulus lines for a judge's stimuli["xp"], from the runs' spans (the observer writes one for each player
    who entered at xp_level, before the mech line), and why there are none. Below cap xp_level + 1 a clear at xp_level
    gains nothing to judge: no lines, so the XP gate is no data, never a fail. A line the contract refuses is kept, so
    the judge refuses it in turn."""
    if cap <= xp_level:
        return [], f"cap {cap}: S5 needs a cap of {xp_level + 1} or more"
    out = []
    for run in runs:
        for line in run.lines:
            try:
                fields = raw([line], tag)
            except Malformed:
                out.append(line)
                continue
            if fields and fields[0].get("name") == "xp":
                out.append(line)
    return out, ""


def summary(gates: list[Gate]) -> str:
    return "\n".join(f"{g.name} {g.verdict}: {g.detail}" for g in gates)


def judge(dungeon: str, *args) -> list[Gate]:
    """The dungeon's own judge (brc, tott, tjs, stonecore, vortex-pinnacle) over its arguments; an unknown dungeon is a
    KeyError."""
    from . import brc, stonecore, tjs, tott, vortex_pinnacle
    judges = {"brc": brc.judge, "tott": tott.judge, "tjs": tjs.judge, "stonecore": stonecore.judge,
              "vortex-pinnacle": vortex_pinnacle.judge}
    return judges[dungeon](*args)
