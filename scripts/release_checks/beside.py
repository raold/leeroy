"""What was played beside the sets, each with a line of the PM's: the rounds, without whose yes no set should have
started, and after the sets the three readings and the restart test (PM, 2026-12-31).

A line names a folder and the hash of the report in it, and the report's own fields are asked, never its prose. What
its runner leaves to the PM needs a reason behind the hash."""
from __future__ import annotations

from functools import partial
import json
import re
from typing import Callable

from .approvals import Need, Needs, Told, _once

ROUNDS, LIVE = "dojo-brc-rounds", "dojo-brc-live"
READINGS = dict(corla="corla-human", rest="like-live", clash="clash")  # by the word in the approval line
# How the runner's answers begin. Any other one is the PM's.
WAITS, GOES_ON = "the release waits", "the release goes on, with a note on the beams for the owner"
TO_PM = "two disturbed tries, for the PM"
SHORT_OF_MANA, MANA_HELD = "lost with too little mana", "no pull was lost with too little mana"
CLASH, NO_CLASH = "places to read for a clash", "no line of a clash"
GOOD = dict(corla=(GOES_ON,), rest=(MANA_HELD, SHORT_OF_MANA), clash=(NO_CLASH,))
FOR_PM = "for the PM"  # what the runner writes behind an answer that doesn't hold for everything
BUILT = ("revisions", "worldserver_sha256", "rows_sha256")  # what makes two runs one build's, on the same rows
STOPPED = ("error", "paused", "shutdown_error")
CASES = ("R1", "R2", "R3", "R4")
JUDGED_REST, LIVE_REST = "rest settings: the judged ones", "rest settings: live's own"


def _report(kind: str, source: dict, reads: Callable[[dict], Told], data: bytes) -> Told:
    """What `reads` finds in a report of this kind that was played on the judged build and came to its end."""
    try:
        report = json.loads(data, object_pairs_hook=_once)
        if report["kind"] != kind:
            return Told("", f"a report of the kind {kind}, not {report['kind']}")
        if other := [name for name in BUILT if not source.get(name) or report["source"].get(name) != source[name]]:
            return Told("", f"a report of the judged build: another {', '.join(other)}")
        if stopped := [f"{name}: {report[name]}" for name in STOPPED if report.get(name)]:
            return Told("", f"a report of a run that came to its end ({'; '.join(stopped)})")
        return reads(report)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return Told("", f"a report that can be read ({type(error).__name__}: {error})")


def _rounds(report: dict) -> Told:
    says = f"May the sets start? {report['may_start']}"
    if report["may_start"] != "yes" or report["because"]:
        return Told(says, f"a yes in its first line, which says {report['may_start']}: {'; '.join(report['because'])}")
    return Told(says + (f" ({'; '.join(report['beside'])})" if report["beside"] else ""))


def _reading(what: str, report: dict) -> Told:
    if report["reading"] != READINGS[what]:
        return Told("", f"a report of the reading {READINGS[what]}, not {report['reading']}")
    answer, left, aside, bosses = (report[name] for name in ("answer", "left", "aside", "bosses"))
    if answer is None and left:
        return Told("", f"a reading that is over: the seeds {', '.join(map(str, left))} are left, and it has no answer")
    if what == "corla" and answer == WAITS:
        return Told("", f"an answer that lets the release go on: {answer}")
    says = "; ".join(filter(None, [answer or "no answer", aside]))
    asks = [answer or "it has no answer"] * (answer is None or not answer.startswith(GOOD[what]) or FOR_PM in answer)
    asks += [aside] if aside else []
    asks += [f"{name}: {', '.join(bosses[key])}" for key, name in (("unread", "not readable"), ("never", "never met"))
             if bosses[key]] if bosses else []
    if what == "rest":
        says += f". {JUDGED_REST if (answer or '').startswith(SHORT_OF_MANA) else LIVE_REST}"
    return Told(says, None, "; ".join(asks) or None)


def _restart(source: dict, data: bytes) -> Told:
    text = data.decode("utf-8", "replace")
    named = set(re.findall(r"\b[0-9a-f]{40}(?:[0-9a-f]{24})?\b", text))
    revisions = source.get("revisions") or {}
    if source.get("worldserver_sha256") not in named and not (revisions and set(revisions.values()) <= named):
        return Told("", "the build it ran on: its worldserver's sha256, or each of its commits")
    cases = [[line for line in text.splitlines() if re.search(rf"\b{case}\b", line)] for case in CASES]
    if bad := [case for case, lines in zip(CASES, cases) if not any(re.match(rf"{case} passed\b", x) for x in lines)
               or any(re.search(r"\bfailed\b", x) for x in lines)]:
        return Told("", f"a line that begins with \"{bad[0]} passed\", and none that says it failed")
    return Told("R1 to R4 passed")


def needs(source: dict) -> Needs:
    """The lines that a release of the build with this `source` needs beside its sets."""
    found = {("rounds",): Need("the rounds before the sets", tells=partial(_report, ROUNDS, source, _rounds),
                               file="rounds-report.json"),
             ("restart",): Need("the restart test with bots inside", tells=partial(_restart, source))}
    return found | {("reading", what): Need(f"the reading {name}", file="live-report.json", tells=partial(
        _report, LIVE, source, partial(_reading, what))) for what, name in READINGS.items()}
