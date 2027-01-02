"""What the simple rule knows of each dungeon by itself: the folders that full runs of it are played in, the other ones
of a build, and what a yes says of it alone. Its bosses, its bars and its sets are the judge's own code to say
(simple.ASK)."""
from __future__ import annotations

import re
from typing import NamedTuple

from .worlds import FOLDER

FIRST = "brc"  # Blackrock Caverns, for which the rule was made: it has rounds and readings, and the others have none
OTHERS = ("sc", "tjs", "tott")
LISTED = {"sc": "stonecore"}  # dungeon-clear's name for one in `dc test list`, where it isn't the dojo's
# A restart test that broke off or was only tried out gets another name from its runner. It is always named, and never
# the test that a release needs. Such a test kills its worlds, so none of its runs counts.
TRIED = f"(?:{'|'.join((FIRST, *OTHERS))})-(?:broken-off|trial)"
BEFORE_ANY_BOSS = {FIRST: "the way to Rom'ogg"}  # what the restart test leaves open


class Dungeon(NamedTuple):
    counted: tuple[str, ...]  # the kinds of folders whose full runs count
    named: tuple[str, ...]  # and of those whose full runs are only named
    kind: re.Pattern  # of every folder that is known: `full` has one of those kinds, `other` is named and not read


def _pattern(*alternatives: str) -> re.Pattern:
    return re.compile(rf"{FOLDER.pattern}-(?:{'|'.join(alternatives)})")


def _first() -> Dungeon:
    counted, named = ("sets", "rounds"), ("live", "full")
    # No other kind has a full run: each try of it is stopped on its way, or it is played somewhere else.
    return Dungeon(counted, named, _pattern(
        rf"(?P<other>{TRIED}|(?:{'|'.join(OTHERS)})-restart|(?:tjs|sc)-stim-.+"
        rf"|{FIRST}-karsh-(?:armour|first|ramp)-.+)",
        rf"{FIRST}-(?:(?P<full>{'|'.join(counted + named)})|stim|diag|control)-.+", rf"{FIRST}-restart", "sota-.+",
        "tott-.+", "tottdiag-stim-.+", "(?:tjs|sc)-full-.+", "beside-.+"))


def _later(key: str) -> Dungeon:
    """`realm full-run` plays one full run in a folder of its own, and for these it counts (PM, 2027-01-01)."""
    counted, beside = ("sets", "full"), "|".join(other for other in OTHERS if other != key)
    return Dungeon(counted, (), _pattern(
        rf"{key}-(?:(?P<full>{'|'.join(counted)})|stim)-.+", rf"{key}-restart",
        rf"(?P<other>{FIRST}-(?:sets|rounds|live|full|stim|diag|control|karsh-(?:armour|first|ramp))-.+"
        rf"|(?:{beside})-(?:full|stim)-.+|(?:{FIRST}|{beside})-restart|{TRIED}"
        "|tott-(?:reading|tries)-.+|tottdiag-stim-.+|sota-.+|beside-.+" + "|tott-sets-.+" * (key != "tott") + ")"))


DUNGEONS = {FIRST: _first()} | {key: _later(key) for key in OTHERS}
