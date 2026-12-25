"""The nightly Turing panel: stage `turing_panel` (no model, after `threads`), attached with the
`turing` stage while `[turing] enabled`. One unit per source, each computed on a read-only
connection in a worker thread over the night's window and written in its own transaction to
`turing_panel` (store.put_panel): `perception` (perception/report.py), `speech`
(speech_panel.py), `play` (play.py) and `picker` (pickerpanel.py) here. A unit that fails writes
nothing, counts one failure and runs again on a resumed night. Logs carry the night, the unit and a
count, never text.

Every entry of UNITS is called the same way, by the night (stage_panel) and by `turing panel`
(cli.py): `compute(conn, *, human: int, start: float, end: float, names: tuple[str, ...],
stop: threading.Event | None) -> dict[str, Metric]`, with `names` his names. `stop` is set when the
stage is cancelled, which a thread does not notice by itself: a unit that takes longer than a few
queries has to look at it (`picker` does). A unit whose own function takes other keywords gets an
adapter here (as `speech` does), so a mismatch fails in the tests, not every night.
TARGETS holds each metric's row of the plan's measurement map, which `turing panel` prints."""
import threading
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
               names: tuple[str, ...] = (), stop: threading.Event | None = None) -> dict[str, Metric]:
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


def speech(conn, *, human: int, start: float, end: float,
           names: tuple[str, ...] = (), stop: threading.Event | None = None) -> dict[str, Metric]:
    """S1-S24 and F1 (speech_panel.py), his close circle taken at the window's end."""
    from leeroy_mind.talk.circle import CIRCLE_N, close_circle

    from .speech_panel import speech_panel
    circle = close_circle(conn, human=human, n=CIRCLE_N, now=end)
    return speech_panel(conn, human=human, start=start, end=end, his_names=names, circle=circle)


def play(conn, *, human: int, start: float, end: float,
         names: tuple[str, ...] = (), stop: threading.Event | None = None) -> dict[str, Metric]:
    """Y1-Y5 and the emote rate (play.py), seeded by the window's end so a night repeats itself."""
    from .play import play_panel
    return play_panel(conn, human=human, start=start, end=end, seed=str(int(end)))


def picker(conn, *, human: int, start: float, end: float,
           names: tuple[str, ...] = (), stop: threading.Event | None = None) -> dict[str, Metric]:
    """The installed reply picker as a judge (pickerpanel.py); nothing while none is installed. It is
    installed beside the data dir, which is where the database is."""
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    if not path:
        return {}
    from .pickerpanel import picker_panel
    return picker_panel(conn, human=human, start=start, end=end, data_dir=Path(path).parent, stop=stop)


UNITS = {"perception": perception, "speech": speech, "play": play, "picker": picker}


@dataclass(frozen=True)
class Target:
    """A metric's row of the measurement map: its id, the baseline and the target as the map gives
    them, how its value reads ("share", "number" or "ratio", disagree per agree) and whether a
    gate may use it (False: reported only, never a target or a gate)."""
    id: str
    baseline: str
    target: str
    kind: str = "share"
    gate: bool = True


TARGETS: dict[str, Target] = {
    # perception (perception/report.py)
    "perception.bg_result": Target("P1", "0%", ">= 90%"),
    "perception.boss_name_block": Target("P2", "0%", ">= 90%"),
    "perception.kill_time": Target("P3", "<= 11%", ">= 80%"),
    "perception.meter_rank": Target("P4", "about 1%", ">= 90%"),
    "perception.his_death": Target("P5", "0%", ">= 90%"),
    "perception.location_contradiction": Target("P6", "10%", "0%"),
    "perception.stale_anchor": Target("P7", "measured at R0", "0%"),
    "perception.combat_unknown": Target("P8", "94.5%", "0%"),
    "perception.achievement": Target("P9", "measured at R0", ">= 90%"),
    "perception.tokens_raid": Target("P10", "1378", "<= 1378 with the block in", "number"),
}
TARGETS.update({
    # speech (speech_panel.py)
    "game.replies_per_paste": Target("S1", "11", "<= 2", "number"),
    "game.machine_rows_answered": Target("S2", "324 in 15 days", "0", "number"),
    "dm.ratio_median": Target("S3", "1.9-2.1", "0.7-1.0", "number"),
    "dm.shorter_share": Target("S4", "< 10%", ">= 35%"),
    "dm.p90_words": Target("S5", "96", "<= 40", "number"),
    "private.absence_openers": Target("S6", "11.5%", "<= 2%"),
    "private.absence_present": Target("S7", "20", "0", "number"),
    "private.openers_per_play_hour": Target("S8", "3.8", "<= 1.2", "number"),
    "private.opener_members_7d": Target("S9", "75 (18 days)", "<= 10", "number"),
    "private.opener_circle_share": Target("S10", "measured at R0", ">= 80%"),
    "private.capital_start": Target("S11", "14-20% (his 2.5-4%)", "<= 6%"),
    "private.end_period": Target("S12", "16-25% (his 1.5-2%)", "<= 4%"),
    "dm.comma": Target("S13", "68% (his 31%)", "<= 40%"),
    "private.apostrophes_per100": Target("S14", "24-49 (his 3.5-5.4)", "<= 10", "number"),
    "private.star_fixes_per100": Target("S15", "0.4-1.0 (his 0)", "<= 0.2", "number"),
    "dm.asides": Target("S16", "8%", "<= 0.5%"),
    "private.names_him": Target("S17", "20% (his 0.6%)", "<= 5%"),
    "private.epithets_7d": Target("S18", "29 in 18 days", "<= 3", "number"),
    "dm.hedged": Target("S19", "11.5% (his 1.3%)", "report only", gate=False),
    "dm.honestly": Target("S20", "5.8% (his 0.3%)", "<= 0.5%"),
    "cast.costume_density": Target("S21", "35-41% (his 24%)", "<= 28%"),
    "guild.disagree_per_agree": Target("S22", "1:36", ">= 1:6", "ratio"),
    "discord.disagree_per_agree": Target("S23", "1:6", ">= 1:3", "ratio"),
    "dm.latency_p50": Target("S24", "34 s", "never more than +10 s", "number"),
    "whisper.latency_p50": Target("S24", "23 s", "never more than +10 s", "number"),
    "flags.per100": Target("F1", "none yet", "trend only", "number", gate=False),
})
TARGETS.update({
    # play (play.py); report only, the next round's "before"
    "play.exact_spot_bots": Target("Y1", "11.9% (his 0%)", "report only", gate=False),
    "play.exact_spot_his": Target("Y1", "0%", "report only", gate=False),
    "play.crowd3_bots": Target("Y2", "17.4% (his 0.3%)", "report only", gate=False),
    "play.crowd3_his": Target("Y2", "0.3%", "report only", gate=False),
    "play.herd_observed": Target("Y3", "20.5%", "report only", gate=False),
    "play.herd_null": Target("Y3", "7.3%", "report only", gate=False),
    "play.herd_ratio": Target("Y3", "2.8", "report only", "number", gate=False),
    "play.heading_bots": Target("Y4", "0.8-2.3 deg (his 17.2)", "report only", "number", gate=False),
    "play.heading_his": Target("Y4", "17.2 deg", "report only", "number", gate=False),
    "play.online_fraction": Target("Y5", "0.96", "report only", gate=False),
    "play.emote_rate_bots_native": Target("Y6", "measured at R0 (game emotes only)", "report only", "number", gate=False),
    "play.emote_rate_his": Target("Y6", "measured at R0", "report only", "number", gate=False),
})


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
        stop = threading.Event()
        try:
            metrics = await _read(ctx, lambda conn: compute(conn, human=human, start=start, end=end,
                                                            names=names, stop=stop), stop=stop)
        except Exception:  # its unit's failure only; the message never carries text
            ctx.fail(STAGE_PANEL, unit, ValueError("turing_panel_failed"))
            continue

        def write(s, metrics=metrics):
            store.put_panel(s.conn, ctx.night, metrics, now=ctx.clock.now())
        if ctx.commit(STAGE_PANEL, unit, write):
            log("turing_panel", night=ctx.night, unit=unit, metrics=len(metrics))
