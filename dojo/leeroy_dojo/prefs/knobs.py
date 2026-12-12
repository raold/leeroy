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
    Knob("space_r", 0.0, 6.0, 3.25, "yd", "H1 personal space: ranged and healers keep this far from each other "
                                           "(melee 0.4x, tanks exempt)"),
    Knob("urgent_mu", 0.0, 1.5, 0.35, "s", "H2 reaction delay mean when a boss cast is answered by moving "
                                            "(sigma 0.17x, tau 0.43x of it)"),
    Knob("normal_mu", 0.0, 2.5, 0.5, "s", "H2 reaction delay mean for every other move (sigma 0.2x, tau 2x of it)"),
    Knob("offset_sd", 0.0, 0.5, 0.10, "s", "H2 member offset: each member is a little faster or slower than the "
                                           "others (normal moves 1.5x)"),
    Knob("face_rate", 0.0, 0.5, 0.14, "/s", "H3 how often a standing member turns a little"),
    Knob("face_median", 5.0, 90.0, 29.0, "deg", "H3 median size of such a turn (capped at +-60 deg in total)"),
)
BY_NAME = {k.name: k for k in KNOBS}
NAMES = tuple(k.name for k in KNOBS)

Setting = dict  # knob name -> value

DEFAULTS: Setting = {k.name: k.default for k in KNOBS}
# The recorded bots as they are: no spacing rule, no added delay, no facing nudge.
RAW: Setting = {"space_r": 0.0, "urgent_mu": 0.0, "normal_mu": 0.0, "offset_sd": 0.0, "face_rate": 0.0,
                "face_median": 29.0}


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
