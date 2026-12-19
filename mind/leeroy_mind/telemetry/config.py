"""[telemetry] in mind.toml, read once at the mind's start (telemetry/service.py attach).

[telemetry] owner_move (default true): the owner movement tap. On a hello that lists native's
owner_move feature the mind arms it for its connection and keeps every owner_move batch in
mind-data/telemetry/move.db. false: nothing is armed, so native sends nothing. An unreadable file,
a table that is not one, an unknown key or a value that is not a boolean is off, logged once per
file and key; never the value."""
import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)
_warned: set[tuple[str, str]] = set()


@dataclass(frozen=True, slots=True)
class TelemetryCfg:
    owner_move: bool = True


def _warn(path: Path, key: str) -> None:
    if (str(path), key) not in _warned:
        _warned.add((str(path), key))
        log.warning("telemetry_config_invalid key=%s", key)


def load_telemetry_config(path: Path) -> TelemetryCfg:
    path = Path(path)
    try:
        tables = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    except FileNotFoundError:
        return TelemetryCfg()
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        _warn(path, "file")
        return TelemetryCfg(owner_move=False)
    table = tables.get("telemetry", {})
    if not isinstance(table, dict):
        key = "telemetry"
    elif set(table) - {"owner_move"}:
        key = "unknown"
    elif type(table.get("owner_move", True)) is not bool:
        key = "owner_move"
    else:
        return TelemetryCfg(**table)
    _warn(path, key)
    return TelemetryCfg(owner_move=False)
