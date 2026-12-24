"""`realm diag`: the Blackrock Caverns diagnosis. Stubs for its tests; nothing runs yet."""

from __future__ import annotations

import time  # noqa: F401  the tests put their clock here
from dataclasses import dataclass, field

NOTICE = "This is a diagnosis, not a gate: no gate may read it."
ERRORS = ("error", "shutdown_error", "read_error")


@dataclass(frozen=True)
class Part:
    name: str
    key: str
    boss: str
    label: str


PARTS = (Part("romogg", "brc", "romogg", "Rom'ogg"), Part("follow", "brc-karsh", "karsh", "The follower check"),
         Part("corla", "brc-corla", "corla", "Corla"), Part("karsh", "brc-karsh", "karsh", "Karsh"),
         Part("beauty", "brc-beauty", "beauty", "Beauty"), Part("obsidius", "brc-obsidius", "obsidius", "Obsidius"))
NAMES = tuple(part.name for part in PARTS)


@dataclass
class Try:
    seed: int
    pull: str | None = None
    fault1: str | None = None
    fault5: str | None = None
    harness: list[str] = field(default_factory=list)
    look: list[str] = field(default_factory=list)
    entrance_stage: bool = False
    shown: dict = field(default_factory=dict)
    real: bool = False
    open: bool = False


def counts(tries) -> tuple[int, int]:
    return -1, -1


def early_stop(tries) -> str | None:
    return None


def stopped(tries) -> str | None:
    return None


def next_seed(tries) -> int | None:
    return 0


def sets_wait(tries) -> bool | None:
    return None


def members(text: str) -> list[dict]:
    return []


def near_early(readings) -> bool | None:
    return None


def read_try(part: Part, entry: dict, server, dc, errors) -> Try:
    return Try(seed=0)


def read_follow(entry: dict, server, dc, errors, since: str) -> dict:
    return dict(verdict=None, checks={name: dict(ok=None) for name in ("walked", "path", "opened")})


def verdict(t: Try) -> str:
    return ""


def text(report: dict) -> str:
    return ""


def run(layout, only=None, resume=None, follow=None, at_once: int = 1, log=print) -> dict:
    return {}
