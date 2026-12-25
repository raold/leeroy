"""How a dungeon gate's group rested between fights, as its run's record has it."""

from __future__ import annotations

GATE = dict(restManaPct=65, restHealthPct=0, smartRest=False, pauseGraceS=60)


def measured(record: dict) -> dict:
    return {}


def fault(record: dict, expected: dict) -> str | None:
    return None


def refuse_older(state: dict, expected: dict) -> str | None:
    return None
