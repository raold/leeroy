"""Assemble the Blackrock Caverns gate's runs: cut one world session's Server.log into spans and pair each with its
dc_testruns.jsonl record.

A span is one map 645 instance's lines, from its first `dojo_brc_pool` line through its `dojo_brc_mech` line, both
naming the instance (`instance=`). The core never reuses an instance id within one world session (MapMgr only counts
up), and Server.log starts afresh at each world start, so within one log a span pairs with the record of the same
instanceId exactly. Give `pair` one session's log and only the records of runs that session held.

`.dc test plan` runs one at a time, so instances never interleave: a span that holds another instance's pool or mech
line, or that opens while another is open, is broken, never merged. So is a span without its mech line, a mech line
without its pool line, and every span open when a boundary line names no usable instance. A record whose span is
missing, broken or not unique gets no lines and the reason (`Run.no_lines`): every gate that reads lines is then no
data for it, while its record, which dungeon-clear writes on its own, still counts. Reasons carry ids and counts only.

A crashed run has no record; the caller adds it (`Run(record=None, lines=[], crashed=True)`)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .brc import COUNT, Malformed, Run, _raw

BOUNDARY = {"dojo_brc_pool": "pool", "dojo_brc_mech": "mech"}


@dataclass
class Span:
    instance: int
    lines: list[str] = field(default_factory=list)
    broken: str | None = None

    def breaks(self, reason: str):
        if self.broken is None:
            self.broken = reason


def _boundary(line: str) -> tuple[str, int | None] | None:
    """('pool' or 'mech', the instance or None when unusable) for a boundary line; None for any other line."""
    for tag, kind in BOUNDARY.items():
        try:
            raw = _raw([line], tag)
        except Malformed:
            return kind, None
        if raw:
            value = raw[0].get("instance", "")
            return kind, int(value) if COUNT.fullmatch(value) and int(value) > 0 else None
    return None


def spans(lines) -> list[Span]:
    out: list[Span] = []
    open_: dict[int, Span] = {}
    for line in lines:
        kind, instance = _boundary(line) or (None, None)
        if kind == "pool" and instance is not None and instance not in open_:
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
                span.breaks(f"instance {span.instance}: a {kind} line without a usable instance")
            continue
        for span in open_.values():
            if span.instance != instance:
                span.breaks(f"instance {span.instance}: instance {instance}'s {kind} line inside its span")
        if kind == "mech" and open_.pop(instance, None) is None:
            out.append(Span(instance, [line], f"instance {instance}: mech line without its pool line"))
    for span in open_.values():
        span.breaks(f"instance {span.instance}: no mech line")
    return out


def _instance(record) -> int | None:
    value = record.get("instanceId") if isinstance(record, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def pair(found: list[Span], records: list) -> list[Run]:
    """One run per record, in record order; a span no record names is left out."""
    by_instance: dict[int, list[Span]] = {}
    for span in found:
        by_instance.setdefault(span.instance, []).append(span)
    named = Counter(i for i in map(_instance, records) if i is not None)
    runs = []
    for record in records:
        instance = _instance(record)
        candidates = by_instance.get(instance, [])
        if instance is None:
            reason = "record: no instance"
        elif named[instance] > 1:
            reason = f"instance {instance}: {named[instance]} records"
        elif not candidates:
            reason = f"instance {instance}: no span"
        elif len(candidates) > 1:
            reason = f"instance {instance}: {len(candidates)} spans"
        else:
            reason = candidates[0].broken
        if reason is None:
            runs.append(Run(record=record, lines=list(candidates[0].lines)))
        else:
            runs.append(Run(record=record, lines=[], no_lines=reason))
    return runs
