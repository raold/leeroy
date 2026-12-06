"""[turing] in mind.toml, read once at the mind's start. Missing means on; invalid or unknown keys,
or an unreadable file, mean off with the defaults; nothing private reaches a diagnostic. `pairs`
alone fails on its own: an invalid value turns only the judge off (0 pairs, stylometry still on),
logged once."""
import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path

from leeroy_mind.logs import log

WINDOWS_MAX = 60
DAYS_MAX = 90
PAIRS_MAX = 120
_warned: set[tuple[Path, str]] = set()


@dataclass(frozen=True)
class TuringCfg:
    enabled: bool = True
    # the retired window judge's windows a night: still accepted (0-60) and ignored
    windows: int = 8
    days: int = 14     # the stylometric window, in days back from the night's end
    # forced-choice test pairs a night (pairs.TEST_PAIRS; the budget may lower it, never under
    # 20), each with the night's controls; 0: stylometry only, no judge calls
    pairs: int = 40


OFF = TuringCfg(enabled=False)


def _int(value, low, high):
    return type(value) is int and low <= value <= high


def load(path: Path) -> TuringCfg:
    try:
        table = tomllib.loads(Path(path).read_text(encoding="utf-8-sig")).get("turing", {})
    except FileNotFoundError:
        return TuringCfg()
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        return OFF
    if not isinstance(table, dict) or set(table) - {"enabled", "windows", "days", "pairs"}:
        return OFF
    enabled = table.get("enabled", True)
    windows = table.get("windows", TuringCfg.windows)
    days = table.get("days", TuringCfg.days)
    if type(enabled) is not bool or not _int(windows, 0, WINDOWS_MAX) or not _int(days, 1, DAYS_MAX):
        return OFF
    pairs = table.get("pairs", TuringCfg.pairs)
    if not _int(pairs, 0, PAIRS_MAX):
        if (Path(path), "pairs") not in _warned:
            _warned.add((Path(path), "pairs"))
            log("turing_config_invalid", level=logging.WARNING, key="pairs")
        pairs = 0
    return TuringCfg(enabled, windows, days, pairs)
