"""The live realm's presence guard for the A/B wrappers: before each boot of the dojo's realm, read how many players the
live realm has. No process from the live install's worldserver.exe means none (PM, 2026-12-22): with no worldserver
there is no world session, character select included. While one runs, the live install's own
`scripts/ac-soap.py "server info"` (read-only) must give the count. 0 goes on; any player stops the A/B; no answer, a
failed process list or a worldserver.exe whose path cannot be read is asked again every GUARD_RETRY_S for up to
GUARD_WAIT_S."""

from __future__ import annotations

import ntpath
from pathlib import Path
import re
import subprocess
import sys
import time

PLAYERS = re.compile(r"Connected players:\s*(\d+)")
ONLINE = "owner online"  # a player is there; any other reason is an answer the live realm did not give
GUARD_RETRY_S = 60
GUARD_WAIT_S = 15 * 60
LIVE_WORLDSERVER = ("build", "bin", "RelWithDebInfo", "worldserver.exe")
# A Get-CimInstance error is non-terminating by default: it would print nothing and then the closing line, an empty
# list read as no worldserver. Stop makes it fail the list instead.
_LIST = ("$ErrorActionPreference = 'Stop'; [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
         "Get-CimInstance Win32_Process -Filter \"Name='worldserver.exe'\" | ForEach-Object { "
         "if ($_.ExecutablePath) { 'path ' + $_.ExecutablePath } else { 'unreadable' } }; 'listed'")
_sleep, _now = time.sleep, time.monotonic


def _key(path):
    """A Windows path as Windows compares it, on any host: separators, dot segments and letter case folded."""
    return ntpath.normcase(ntpath.normpath(str(path)))


def worldserver_paths():
    """The executable path of every running worldserver.exe, None for one whose path cannot be read; None for the
    whole list when it cannot be taken: no PowerShell, an error, a timeout, or output without its closing line."""
    try:
        done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _LIST],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                              check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in (done.stdout or "").splitlines() if line.strip()]
    if done.returncode != 0 or not lines or lines[-1] != "listed":
        return None
    paths = []
    for line in lines[:-1]:
        if line == "unreadable":
            paths.append(None)
        elif line.startswith("path "):
            paths.append(line[len("path "):])
        else:
            return None
    return paths


def live_worldserver_running(layout):
    """True when a process runs from the live install's worldserver.exe (`production.install_root`'s
    build/bin/RelWithDebInfo), False when none does; None when that cannot be told: the process list failed, or a
    worldserver.exe's path cannot be read (it could be the live one)."""
    paths = worldserver_paths()
    if paths is None or None in paths:
        return None
    live = _key(ntpath.join(layout.production["install_root"], *LIVE_WORLDSERVER))
    return any(_key(path) == live for path in paths)


def connected_players(layout):
    """The live realm's connected players, read again at every call. 0 when no process runs from the live install's
    worldserver.exe; while one runs, from its own `scripts/ac-soap.py "server info"` (the layout's
    `production.install_root`). None when SOAP gives no answer or whether the live worldserver runs cannot be told."""
    running = live_worldserver_running(layout)
    if running is None:
        return None
    if not running:
        return 0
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
            return ONLINE
        if _now() - started >= GUARD_WAIT_S:
            break
        log(f"{label}: the live realm gave no player count; asking again in {GUARD_RETRY_S} s")
        _sleep(GUARD_RETRY_S)
    return f"the live realm did not answer for {GUARD_WAIT_S // 60} min"
