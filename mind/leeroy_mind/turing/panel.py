"""The nightly Turing panel: stage `turing_panel` (no model, after `threads`), attached with the
`turing` stage while `[turing] enabled`. One unit per source, each computed on a read-only
connection in a worker thread over the night's window and written in its own transaction to
`turing_panel` (store.put_panel): `perception` (perception/report.py) here; `speech` and `play`
come later. A unit that fails writes nothing, counts one failure and runs again on a resumed
night. Logs carry the night, the unit and a count, never text."""
from dataclasses import dataclass
from pathlib import Path

from leeroy_mind.logs import log

from . import store
from .config import load
from .night import _read, his_names

STAGE_PANEL = "turing_panel"
AFTER = "threads"


@dataclass(frozen=True)
class Metric:
    value: float | None  # a rate or a median; None when nothing was measured
    n: int               # the sample it was measured on


def perception(conn, *, human: int, start: float, end: float,
               names: tuple[str, ...] = ()) -> dict[str, Metric]:
    """P1-P10: each category's coverage over its eligible replies, the card's hygiene over its
    sample, and the median prompt size per channel."""
    from leeroy_mind.perception.report import report
    data = report(conn, human=human, start=start, end=end, names=names)
    out = {f"perception.{c}": Metric(r["rate"], r["eligible"])
           for c, r in data["categories"].items()}
    for key in ("location_contradiction", "stale_anchor", "combat_unknown"):
        out[f"perception.{key}"] = Metric(data[key]["rate"], data[key]["of"])
    for channel, t in data["tokens"].items():
        out[f"perception.tokens_{channel}"] = Metric(t["median"], t["n"])
    return out


UNITS = {"perception": perception}


def attach_panel(runner, data_dir) -> bool:
    if not load(Path(data_dir) / "mind.toml").enabled:
        return False
    runner.add_stage(STAGE_PANEL, stage_panel, after=AFTER, model=None)
    return True


async def stage_panel(ctx) -> None:
    start, end = ctx.window[0], min(ctx.window[1], ctx.clock.now())
    human, names = ctx.human, his_names(ctx.ident)
    for unit, compute in list(UNITS.items()):
        if ctx.done(STAGE_PANEL, unit):
            continue
        try:
            metrics = await _read(ctx, lambda conn: compute(conn, human=human, start=start, end=end,
                                                            names=names))
        except Exception:  # its unit's failure only; the message never carries text
            ctx.fail(STAGE_PANEL, unit, ValueError("turing_panel_failed"))
            continue

        def write(s, metrics=metrics):
            store.put_panel(s.conn, ctx.night, metrics, now=ctx.clock.now())
        if ctx.commit(STAGE_PANEL, unit, write):
            log("turing_panel", night=ctx.night, unit=unit, metrics=len(metrics))
