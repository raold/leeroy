"""The playerbots engine trace: Logger.playerbots at debug logs every action each bot tries every tick, and
Playerbots.LogInGroupOnly = 0 logs it for every bot, grouped with a client or not. Only the R8 capture (realm tott-diag)
runs with them, under its own reviewed rules overlay; every gate runner refuses that overlay or either key, before it
touches the world, so a capture's configuration can never reach a gate's measurements."""

from pathlib import Path

from .layout import read_conf

OVERLAY = "tott-r8-trace"
WORLD = "worldserver.conf"
BOTS = "modules/playerbots.conf"
LOGGER = "Logger.playerbots"
IN_GROUP = "Playerbots.LogInGroupOnly"
DEBUG = 5  # LOG_LEVEL_DEBUG: the engine's LogAction writes at debug
LOGGER_VALUE = "5,Playerbots"  # the capture's: debug, to Playerbots.log only (not the worldserver's own output)


def level(value: str) -> int | None:
    """A logger's level, its first field; None when it is not a number."""
    head = value.split(",", 1)[0].strip()
    return int(head) if head.isdigit() else None


def _values(layout) -> tuple[dict[str, str], dict[str, str]]:
    configs = Path(layout.configs)
    return read_conf(configs / WORLD), read_conf(configs / BOTS)


def refusal(layout) -> str | None:
    """Why a gate run may not start on this realm: the trace overlay, or either trace key in its configs."""
    if getattr(layout, "rules_overlay", None) == OVERLAY:
        return f"the layout names {OVERLAY}, the R8 capture's overlay; provision the gate's overlay first"
    world, bots = _values(layout)
    if LOGGER in world:
        found = level(world[LOGGER])
        if found is None:
            return f"{WORLD} has {LOGGER} at a level this check cannot read ({world[LOGGER]!r})"
        if found >= DEBUG:
            return f"{WORLD} has {LOGGER} at {found}: the engine trace is on; only the R8 capture runs with it"
    if bots.get(IN_GROUP, "1").strip() == "0":
        return f"{BOTS} has {IN_GROUP} = 0: every bot logs; only the R8 capture runs with it"
    return None


def on(layout) -> bool:
    """The capture's realm: its overlay named and both keys as the overlay sets them."""
    world, bots = _values(layout)
    return (getattr(layout, "rules_overlay", None) == OVERLAY and world.get(LOGGER) == LOGGER_VALUE
            and bots.get(IN_GROUP, "1").strip() == "0")
