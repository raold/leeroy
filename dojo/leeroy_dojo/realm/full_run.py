"""`realm full-run --dungeon KEY --seed N`: one run of a dungeon from its entrance to its end, for a person to read.
A stub: it plays nothing and answers wrongly, so that each test is seen to fail on its own."""

from __future__ import annotations

import json
from pathlib import Path

FIRST_SEED = 0


def run(layout, table, seed: int, log=print) -> dict:
    out = Path(layout.data) / "runs" / "stub"
    out.mkdir(exist_ok=True)
    report = dict(kind="", ok=None, out=str(out), dungeon="", seed=0, level=0, ilvl=0, source=None, paused="", run={},
                  manual=None, void="", error="", shutdown_error="")
    (out / "state.json").write_text(json.dumps(dict(source="", runs=[{}])), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (out / "report.txt").write_text(text(report), encoding="utf-8")
    return report


def text(report: dict) -> str:
    return "stub\n"
