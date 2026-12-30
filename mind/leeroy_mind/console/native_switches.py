"""Read only named boolean settings from the installed module files.

Configured values are never reported as running state: reloads, alternate config
paths, environment overrides and a different installed build cannot be proven by
reading a file. No native commands, environment reads or process access here.
"""
from pathlib import Path

from .native_switch_keys import LEEROY, LEEROY_GUARDS, PLAYERBOTS, PLAYERBOTS_OURS


FILES = (("mod_leeroy.conf", LEEROY), ("playerbots.conf", PLAYERBOTS))
NOTE = ("Native rows show configured values in the installed module files. Running state is unknown; "
        "a file edit does not prove a reload or restart applied it. Confirm supported reloads and "
        "a fresh native greeting, or apply the setting at the next approved native restart. "
        "Missing keys use the installed build's defaults or other overrides, which are not inferred here.")


def values(text, keys):
    """Mirror the core's first-assignment and quote removal; never return raw values."""
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "[")) or "=" not in line:
            continue
        key, raw = line.split("=", 1)
        key = key.strip()
        if key not in keys or key in result:
            continue
        token = raw.strip().replace('"', '').lower()
        result[key] = ("on" if token in {"1", "true", "yes", "y", "on"} else
                       "off" if token in {"0", "false", "no", "n", "off"} else "invalid")
    return result


def invalid_reads(key):
    """What the server makes of an invalid value: on for a guard of mod-leeroy's, off for its other switches and those
    of our playerbots patches, and the compiled default for stock playerbots' own."""
    if key in LEEROY_GUARDS:
        return "on"
    return "off" if key in LEEROY or key in PLAYERBOTS_OURS else "default"


def server_state(key, configured, default):
    """What the server makes of a configured value: on, off, or unknown when the file could not be read. `default` is
    the key's compiled one."""
    state = invalid_reads(key) if configured == "invalid" else configured
    if state in ("unset", "default"):
        return "on" if default else "off"
    return state


def _row(key, configured):
    row = dict(key=key, configured=configured, effective="unknown")
    if configured == "invalid":
        row["invalid_reads"] = invalid_reads(key)
    return row


def view(root: Path, *, read, check):
    directory = root / "build" / "bin" / "RelWithDebInfo" / "configs" / "modules"
    sources = []
    for filename, keys in FILES:
        check()
        path = directory / filename
        states, status = {}, "ok"
        try:
            for parent in (path, *path.parents):
                if parent.is_symlink() or (hasattr(parent, "is_junction") and parent.is_junction()):
                    raise OSError("linked source")
                if parent == root:
                    break
            states = values(read(path, 512 * 1024).decode("utf-8-sig"), keys)
        except FileNotFoundError:
            status = "missing"
        except (OSError, UnicodeError):
            status = "error"
        # Budget exceptions belong to the existing Ops deadline/size handler.
        sources.append(dict(source=f"build/bin/RelWithDebInfo/configs/modules/{filename}", status=status,
            rows=[_row(key, states.get(key, "unset" if status == "ok" else "unknown")) for key in sorted(keys)]))
    return dict(note=NOTE, sources=sources)
