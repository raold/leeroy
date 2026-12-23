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

A crashed run has no record; the caller adds it (`Run(record=None, lines=[], crashed=True)`)."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .gates import COUNT, Malformed, Run
from .gates import raw as _raw

SPLIT = "split: the party left the map and came back"


@dataclass
class Span:
    instance: int
    lines: list[str] = field(default_factory=list)
    broken: str | None = None

    def breaks(self, reason: str):
        if self.broken is None:
            self.broken = reason


def _word(tag: str) -> str:
    return tag.rsplit("_", 1)[-1]


def _boundary(line: str, tags: tuple[str, str]) -> tuple[str, int | None] | None:
    """('open' or 'close', the instance or None when unusable) for a boundary line; None for any other line."""
    for tag, kind in zip(tags, ("open", "close")):
        try:
            raw = _raw([line], tag)
        except Malformed:
            return kind, None
        if raw:
            value = raw[0].get("instance", "")
            return kind, int(value) if COUNT.fullmatch(value) and int(value) > 0 else None
    return None


def spans(lines, tags: tuple[str, str]) -> list[Span]:
    """The spans of one session's log under the dungeon's (open, close) tags."""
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


def reason_counts(runs: list[Run]) -> dict[str, int]:
    """How many runs got no lines for each reason, the reasons' instance ids left out."""
    return dict(Counter(re.sub(r"^instance \d+: ", "", r.no_lines) for r in runs if r.no_lines))
