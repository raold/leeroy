"""`realm brc-rounds`: the registered rounds on a new Blackrock Caverns build. Not written yet."""

from __future__ import annotations

from dataclasses import dataclass

from . import brc_diag

ALL = "all"
ROUNDS = ()
NAMES = ("romogg-readings", "romogg", "corla", "beauty", "full")


@dataclass(frozen=True)
class Round(brc_diag.Part):
    called: str
    seeds: tuple[int, ...]
    ends: str


read_try = brc_diag.read_try


def answer(part, tries):
    return None


def ended(part, tries):
    return None


def run(layout, only=None, resume=None, reason=None, log=print) -> dict:
    return {}


def reread(out) -> dict:
    return {}


def text(report) -> str:
    return ""
