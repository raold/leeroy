"""The tuning knobs: the humanizer settings whose look the owner judges, with their ranges and defaults.

Defaults are the fitted or literature values of the humanizer spec (H1-H3, PR #597). Each knob changes what a top-down
replay of recorded bot paths shows. The raid brain's reaction windows (retarget 300-900 ms, interrupt 300-800 ms,
PR #599) are not here: they change which target a bot hits and when it interrupts, which a position replay cannot show.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Knob:
    name: str
    low: float
    high: float
    default: float
    unit: str
    what: str


KNOBS: tuple[Knob, ...] = (
    Knob("space_r", 0.0, 6.0, 3.25, "yd", "H1 personal space scale: 3.25 is native (ranged and healers U(2.5, 4.0) yd, "
                                           "melee U(1, 2), tanks none); applied where a move answers a boss cast"),
    Knob("urgent_mu", 0.05, 1.0, 0.35, "s", "H2 urgent delay mean (answer to a boss cast); native clamps every draw "
                                            "to 0.15-1.0 s, sigma and tau scale with it"),
    Knob("normal_mu", 0.15, 3.0, 0.5, "s", "H2 follow-start delay mean (a move after 2 s standing); native clamps "
                                           "every draw to 0.15-4.0 s"),
    Knob("offset_sd", 0.0, 0.3, 0.10, "s", "H2 member offset sd (urgent; follow 1.5x), within 2 sd: members differ"),
    Knob("face_rate", 0.0, 0.5, 0.14, "/s", "H3 how often a standing member that may turn turns a little"),
    Knob("face_median", 5.0, 90.0, 29.0, "deg", "H3 median size of such a turn (log sd 1.15, 3-150 deg, within "
                                                "45 deg of its target)"),
)
BY_NAME = {k.name: k for k in KNOBS}
NAMES = tuple(k.name for k in KNOBS)

Setting = dict  # knob name -> value

DEFAULTS: Setting = {k.name: k.default for k in KNOBS}
# The low corner of every knob: no spacing, the shortest delays native allows, no facing nudges. The study's first
# pair is the defaults against this (native has no setting below its clamps, so the raw recording is not a knob value).
LOW: Setting = {k.name: k.low for k in KNOBS}


def clamp(setting: Setting) -> Setting:
    """Every knob present, within its range; unknown names are an error."""
    extra = set(setting) - set(BY_NAME)
    if extra:
        raise KeyError(f"unknown knob {sorted(extra)}")
    return {k.name: min(k.high, max(k.low, float(setting.get(k.name, k.default)))) for k in KNOBS}


def to_unit(setting: Setting) -> list[float]:
    return [(setting[k.name] - k.low) / (k.high - k.low) for k in KNOBS]


def from_unit(u: list[float]) -> Setting:
    return {k.name: k.low + min(1.0, max(0.0, v)) * (k.high - k.low) for k, v in zip(KNOBS, u)}


def describe(setting: Setting) -> str:
    return ", ".join(f"{k.name} {setting[k.name]:.2f}{k.unit}" for k in KNOBS)
