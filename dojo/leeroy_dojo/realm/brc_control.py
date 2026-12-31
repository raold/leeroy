"""`realm brc-control`: Blackrock Caverns' control runs (PM, 2026-12-31). A bar that wants a 0 counts for nothing until that
very counter has been above 0 once in the build (gate rule H), and good runs leave three of them at 0. So one world is
started with two settings off (SETTINGS, through `world.start`'s fixed table), and three tries in it make them rise on
purpose:

  zealots   brc-corla, seeds 91-93: nobody stands in a beam, so a zealot evolves (`zealots_evolved`)
  stall     brc-karsh, seeds 94-96: the landing stays shut, so dungeon-clear stalls above it (`stall_samples`)
  skull     brc, stopped after Rom'ogg's first pull, seeds 97-99: nobody runs from the Skullcracker (`skull_hits`)

A control run is no win, no loss and no seed of a round or a set, and no bar reads it. A try shows its counter only if its
own whole mech line has it above 0 and the logs prove that the settings were off: the line has a 0 for the plans at the
beams and at Karsh, the world's logs hold this run and no word of the steep pass, and in Rom'ogg's try no bot was told of
a plan of his either. Whatever is missing, cut, doubled or unknown shows nothing. Such a try is repeated with the next
seed, three at most, and then the PM decides. One that the machine's guard held runs again with its own seed.

Its folder is `<data>/runs/<stamp>-brc-control-<id>`, a kind of its own. `shown_by` reads one, or a folder of the rounds,
for `realm sets --judge <run> --shown-by <folder>`: it hands the judge whole lines of the same build, which can only turn
"never above 0 in this build" into shown, and names every run that gave nothing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import brc_diag, sets
from .brc_diag import Part, Try
from .layout import LayoutError

KIND = "dojo-brc-control"
NOTICE = ("Control runs: two settings were off on purpose. No win, no loss, no seed of a round or a set, and no bar reads "
          "them; the judge takes a counter from here only where `--shown-by` names this folder.")
SETTINGS = {"Playerbots.ApplyInstanceStrategies": 0, "DungeonClear.SteepPass": 0}
PLANS = ("beam_plans", "karsh_plans")  # what the mech line counts of the strategies that the first one takes away
BOTS = ("chain_bots", "run_bots", "stuck_bots")  # and his own line, of the plans at Rom'ogg
STEEP = "steep"  # any word of the landing, cut short or not: with the setting off there is none
COUNTERS = ("skull_hits", "zealots_evolved", "zealot_unbeamed_s_max", "mind_controlled", "stall_samples",
            "flicker_max_10s")  # behind the bars that want a 0 or little, as `shown_by` prints them


@dataclass(frozen=True)
class Control(Part):
    counter: str
    seeds: tuple[int, ...]


CONTROLS = (Control("zealots", "brc-corla", "corla", "Corla", "zealots_evolved", (91, 92, 93)),
            Control("stall", "brc-karsh", "karsh", "Karsh", "stall_samples", (94, 95, 96)),
            Control("skull", "brc", "romogg", "Rom'ogg", "skull_hits", (97, 98, 99)))
NAMES = tuple(part.name for part in CONTROLS)


# Reading a try


def read_try(part: Control, entry: dict, server, dc, errors) -> Try:
    t, _, mine = brc_diag._open_run(part, entry, server, dc)
    t.shown["control"] = dict(counter=part.counter, value=0, why=[])
    return t


def _why_not(t: Try) -> list[str]:
    """Why nothing is taken from a control run. No ruling makes one count, and one that says anything ends it."""
    return t.shown["control"]["why"] + ["a person ruled on it"] * (t.ruling is not None)


def _shows(t: Try) -> bool:
    return not _why_not(t) and t.shown["control"]["value"] > 0


# The report


def _control(part: Control, tries: list[Try], unread: str | None) -> dict:
    showed = next((t for t in tries if _shows(t)), None) if not unread else None
    spent = not set(part.seeds) - {t.seed for t in tries}
    return dict(control=part.name, label=part.label, start=part.key, counter=part.counter, seeds=list(part.seeds),
                shown=showed and dict(seed=showed.seed, value=showed.shown["control"]["value"]),
                to_the_pm=spent and showed is None,
                tries=[dict(seed=t.seed, plan=t.shown["plan"], session=t.shown["session"], instance=t.shown["instance"],
                            value=t.shown["control"]["value"], why=_why_not(t) + [unread] * bool(unread),
                            result=t.shown["dc"]["result"], reason=t.shown["dc"]["reason"], faults=brc_diag._faults(t),
                            look=t.look) for t in tries])


def _said(settings: dict) -> str:
    return ", ".join(f"{name} = {value}" for name, value in settings.items())


def text(report: dict) -> str:
    return "\n"


# The session


class Sessions(brc_diag.Sessions):
    """The diagnosis' sessions, whose world is started with SETTINGS; the session's record says so before it is."""

    """Red: no settings yet."""


class Controls(brc_diag.Diagnosis):
    kind, label, noun, no_part = KIND, "BRC control runs", "folder of control runs", "there is no control run"
    folder, file = "brc-control", "control-report"
    parts, one_world, sessions = CONTROLS, True, Sessions

    def begin(self, checked: sets.Checked) -> dict:
        return dict(given=dict(SETTINGS), resumed=[], played_before=[])

    def admit(self, layout, out: Path, state: dict, parts, reason: str | None, resumed: bool) -> None:
        return

    def read_try(self, part: Part, entry: dict, server, dc, errors) -> Try:
        return read_try(part, entry, server, dc, errors)

    def jobs(self, parts, found: brc_diag.Found, again: bool) -> list[tuple[Part, int]]:
        return [(part, part.seeds[0]) for part in parts if not found.tries[part.name]]

    def notice(self) -> dict:
        return dict(notice=NOTICE)

    def findings(self, out: Path, state: dict, found: brc_diag.Found, ended: list[str], left: list[str]) -> dict:
        return dict(given=state["given"], resumed=state["resumed"], played_before=state["played_before"],
                    controls=[_control(part, found.tries[part.name], found.unread) for part in CONTROLS])

    def unread(self, why: str | None = None) -> dict:
        return dict(given=dict(SETTINGS), resumed=[], played_before=[], controls=[])

    def text(self, report: dict) -> str:
        return text(report)


GAME = Controls()


def run(layout, only=None, resume=None, reason=None, log=print) -> dict:
    return brc_diag.run(layout, only=only, resume=resume, reason=reason, log=log, game=GAME)


def reread(out) -> dict:
    """The report again from the folder alone. Nothing starts."""
    return brc_diag.reread(out, GAME)


def not_shown(report: dict, only=None) -> list[str]:
    return []


# The judge's way in


def shown_by(folders, source) -> tuple[list[str], list[dict]]:
    return [], [dict(folder=Path(folder).name, kind="", counters={}, nothing=[], differs=[], worldserver_sha256=None, logs={})
                for folder in folders]
