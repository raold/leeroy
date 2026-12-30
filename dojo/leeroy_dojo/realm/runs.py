"""Assemble a dungeon gate's runs: cut one world session's Server.log into spans and pair each with its
dc_testruns.jsonl record. A dungeon names two boundary tags, (open, close): Blackrock Caverns ("dojo_brc_pool",
"dojo_brc_mech"), Throne of the Tides ("dojo_tott_open", "dojo_tott_mech"). Each tag's last word names its boundary in
the reasons.

A span is one instance's lines, from its first open line through its close line, both naming the instance
(`instance=`). The core never reuses an instance id within one world session (MapMgr only counts up), and Server.log
starts afresh at each world start, so within one log a span pairs with the record of the same instanceId exactly. Give
`pair` one session's log and only the records of runs that session held.

`.dc test plan` runs one at a time, so instances never interleave: a span that holds another instance's open or close
line, or that opens while another is open, is broken, never merged. So is a span without its close line, a close line
without its open line, and every span open when a boundary line names no usable instance. A record whose span is
missing, broken or not unique (a party back in a closed instance opens a second span under its id) gets no lines and
the reason (`Run.no_lines`): every gate that reads lines is then no data for it, while its record, which dungeon-clear
writes on its own, still counts. Spans that are each whole under one instance are a party that left the map and came
back (a full-party release, a recall): named a split, and never paired by their first span alone. Reasons carry ids
and counts only; `reason_counts` counts them without their ids.

A run that `dojo killat` touched (a dojo_killat line naming its instance anywhere in the log, a failed one too: it moved
the member) is the harness's doing, not the bots'. It gets neither its lines nor its record, so nothing in it can count,
unless the caller says that it expects such a line. One that isn't whole up to a known state may be torn or glued to
another line, and its instance cut short, so it may be any run's.

Neither has a run whose record names another pause limit than PAUSE_GRACE_S: the patrol scenarios run under a longer
one, and a world that kept it isn't the gate's. A record that names none is an older build's.

A crashed run has no record; the caller adds it (`unrecorded`)."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .gates import COUNT, Malformed, Run
from .gates import raw as _raw
from .rest import GATE

SPLIT = "split: the party left the map and came back"
KILLAT = "dojo_killat"
KILLAT_STATES = ("placing", "strike", "struck", "failed")
KILLED = "the harness killed a member"
ANY = 0  # no instance has this id
PAUSE_GRACE_S = GATE["pauseGraceS"]  # the seconds after which a paused test run gives up: dungeon-clear's own default


@dataclass
class Span:
    instance: int
    lines: list[str] = field(default_factory=list)
    broken: str | None = None
    killed: bool = False  # by the harness: a dojo_killat line names the instance, inside the span or not

    def breaks(self, reason: str):
        if self.broken is None:
            self.broken = reason


def _word(tag: str) -> str:
    return tag.rsplit("_", 1)[-1]


def _usable(fields: dict[str, str]) -> int | None:
    value = fields.get("instance", "")
    return int(value) if COUNT.fullmatch(value) and int(value) > 0 else None


def _boundary(line: str, tags: tuple[str, str]) -> tuple[str, int | None] | None:
    """('open' or 'close', the instance or None when unusable) for a boundary line; None for any other line."""
    for tag, kind in zip(tags, ("open", "close")):
        try:
            raw = _raw([line], tag)
        except Malformed:
            return kind, None
        if raw:
            return kind, _usable(raw[0])
    return None


def _killed(lines) -> set[int]:
    """The instances the log's dojo_killat lines name, ANY for a line that isn't whole or holds more than one: every
    line with the word in it counts."""
    out: set[int] = set()
    for line in lines:
        if KILLAT not in line:
            continue
        try:
            fields = next(iter(_raw([line], KILLAT)), {}) if line.count(KILLAT) == 1 else {}
        except Malformed:
            fields = {}
        out.add(_usable(fields) or ANY if fields.get("state") in KILLAT_STATES else ANY)
    return out


def spans(lines, tags: tuple[str, str]) -> list[Span]:
    """The spans of one session's log under the dungeon's (open, close) tags. An instance that only a dojo_killat line
    names, ANY included, has one without lines, so that `pair` knows of it."""
    lines = list(lines)
    words = {"open": _word(tags[0]), "close": _word(tags[1])}
    out: list[Span] = []
    open_: dict[int, Span] = {}
    for line in lines:
        kind, instance = _boundary(line, tags) or (None, None)
        if kind == "open" and instance is not None and instance not in open_:
            span = Span(instance)
            for other in open_.values():
                span.breaks(f"instance {instance}: opened inside instance {other.instance}'s span")
            out.append(span)
            open_[instance] = span
        for span in open_.values():
            span.lines.append(line)
        if kind is None:
            continue
        if instance is None:
            for span in open_.values():
                span.breaks(f"instance {span.instance}: a {words[kind]} line without a usable instance")
            continue
        for span in open_.values():
            if span.instance != instance:
                span.breaks(f"instance {span.instance}: instance {instance}'s {words[kind]} line inside its span")
        if kind == "close" and open_.pop(instance, None) is None:
            out.append(Span(instance, [line],
                            f"instance {instance}: {words['close']} line without its {words['open']} line"))
    for span in open_.values():
        span.breaks(f"instance {span.instance}: no {words['close']} line")
    killed = _killed(lines)
    for span in out:
        span.killed = span.instance in killed
    out += [Span(instance, broken=f"instance {instance}: no span", killed=True)
            for instance in sorted(killed - {span.instance for span in out})]
    return out


def _instance(record) -> int | None:
    value = record.get("instanceId") if isinstance(record, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _other_limit(record) -> str | None:
    """The pause limit a record names, if it isn't the gates'."""
    watchdog = record.get("watchdog") if isinstance(record, dict) else None
    if not isinstance(watchdog, dict) or "pauseGraceS" not in watchdog:
        return None
    limit = watchdog["pauseGraceS"]
    return None if type(limit) is int and limit == PAUSE_GRACE_S else f"{limit}"


def pair(found: list[Span], records: list, killat_expected: bool = False) -> list[Run]:
    """One run per record, in record order; a span no record names is left out. `killat_expected`: the caller runs a
    scenario that kills a member itself, and reads its runs as they are."""
    by_instance: dict[int, list[Span]] = {}
    for span in found:
        by_instance.setdefault(span.instance, []).append(span)
    killed = set() if killat_expected else {span.instance for span in found if span.killed}
    named = Counter(i for i in map(_instance, records) if i is not None)
    runs = []
    for record in records:
        instance = _instance(record)
        candidates = by_instance.get(instance, [])
        if killed and (instance is None or instance in killed or ANY in killed):
            where = "record: no instance, " if instance is None else f"instance {instance}: "
            runs.append(Run(record=None, lines=[], no_lines=where + KILLED))
            continue
        if not killat_expected and (limit := _other_limit(record)) is not None:
            where = "record: no instance, " if instance is None else f"instance {instance}: "
            runs.append(Run(record=None, lines=[], no_lines=f"{where}a pause limit of {limit} s, not {PAUSE_GRACE_S}"))
            continue
        if instance is None:
            reason = "record: no instance"
        elif named[instance] > 1:
            reason = f"instance {instance}: {named[instance]} records"
        elif not candidates:
            reason = f"instance {instance}: no span"
        elif len(candidates) > 1:
            split = all(span.broken is None for span in candidates)
            reason = f"instance {instance}: " + (f"{SPLIT} ({len(candidates)} spans)" if split
                                                 else f"{len(candidates)} spans")
        else:
            reason = candidates[0].broken
        if reason is None:
            runs.append(Run(record=record, lines=list(candidates[0].lines)))
        else:
            runs.append(Run(record=record, lines=[], no_lines=reason))
    return runs


def unrecorded(found: list[Span], records: list) -> Run:
    """A run that left no record, beside `records`, the session's others: crashed. Nothing names its instance, so a
    harness kill in an instance no record names may be in it, and then it is as struck as any other."""
    named = {_instance(record) for record in records}
    if any(span.killed and span.instance not in named for span in found):
        return Run(record=None, lines=[], no_lines=f"record: none, {KILLED}")
    return Run(record=None, lines=[], crashed=True)


def reason_counts(runs: list[Run]) -> dict[str, int]:
    """How many runs got no lines for each reason, the reasons' instance ids left out."""
    return dict(Counter(re.sub(r"^instance \d+: ", "", r.no_lines) for r in runs if r.no_lines))
