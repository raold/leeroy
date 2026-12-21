"""The live realm's presence guard for the A/B wrappers: before each boot of the dojo's realm, ask the live install's
own `scripts/ac-soap.py "server info"` (read-only) how many players are online. 0 goes on; any player stops the A/B;
no answer is asked again every GUARD_RETRY_S for up to GUARD_WAIT_S."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys
import time

PLAYERS = re.compile(r"Connected players:\s*(\d+)")
GUARD_RETRY_S = 60
GUARD_WAIT_S = 15 * 60
_sleep, _now = time.sleep, time.monotonic


def connected_players(layout):
    """The live realm's connected players, from the live install's own `scripts/ac-soap.py "server info"` (the
    layout's `production.install_root`); None when it gives no answer."""
    script = Path(layout.production["install_root"]) / "scripts" / "ac-soap.py"
    try:
        done = subprocess.run([sys.executable, str(script), "server info"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    found = PLAYERS.search(done.stdout or "")
    return int(found.group(1)) if found else None


def owner_offline(layout, log=print, label="A/B"):
    """None when the live realm reads 0 players; else why the A/B stops. No answer is asked again every
    GUARD_RETRY_S for up to GUARD_WAIT_S, and at most GUARD_WAIT_S // GUARD_RETRY_S + 2 times, so a clock that does
    not move still ends it (#593 review r2, N6)."""
    started = _now()
    for _ in range(GUARD_WAIT_S // GUARD_RETRY_S + 2):
        players = connected_players(layout)
        if players == 0:
            return None
        if players is not None:
            return "owner online"
        if _now() - started >= GUARD_WAIT_S:
            break
        log(f"{label}: the live realm gave no player count; asking again in {GUARD_RETRY_S} s")
        _sleep(GUARD_RETRY_S)
    return f"the live realm did not answer for {GUARD_WAIT_S // 60} min"
