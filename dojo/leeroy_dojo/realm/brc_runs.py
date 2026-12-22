"""Assemble the Blackrock Caverns gate's runs: runs.spans and runs.pair under its boundary tags, a span running from
an instance's first `dojo_brc_pool` line through its `dojo_brc_mech` line (runs.py says how spans break and pair)."""

from __future__ import annotations

from . import runs
from .runs import Span, pair  # noqa: F401

TAGS = ("dojo_brc_pool", "dojo_brc_mech")


def spans(lines) -> list[Span]:
    return runs.spans(lines, TAGS)
