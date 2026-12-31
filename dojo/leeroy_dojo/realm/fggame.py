"""R12 (PM, 2026-12-23): the foreground-game check for a dojo world run. The check itself is the local fg_game.py
(the PM's, kept beside the install, never in this repo); its path comes from LEEROY_DOJO_FG_GAME. Before every world
start a runner holds on `fg_game.py watch CAP_S` until free, and through every run it reads `fg_game.py now`: a busy
reading stops the run, named fg_game. Unknown counts as busy: no path, a missing script, an error, a timeout or an
answer other than the check's own. Its stdout is "0" or "1" alone (the decision goes to its stderr), and watch exits 0
when free and 2 at its cap. It answers "1" as well when it can't read the process list, so only a "1" whose stderr
names a process is a game (BUSY)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ENV = "LEEROY_DOJO_FG_GAME"
BUSY = "fg_game: busy"  # a game runs; any other reason is an answer it did not give
NAMED = re.compile(r" busy: (?:game|library|unknown) \S")  # the check's stderr with a process it found: kind and name
NOW_TIMEOUT_S = 60
WATCH_SLACK_S = 60  # past the check's own cap before a watch is taken for dead


def script_path(environ=os.environ) -> Path | None:
    value = environ.get(ENV, "")
    return Path(value) if value else None


def _call(script: Path | None, args: list[str], timeout: int, run):
    """The check's answer, or None and why it gave none; nothing runs without a script on disk."""
    if script is None:
        return None, f"fg_game: no check configured ({ENV})"
    if not script.is_file():
        return None, "fg_game: the check is missing"
    try:
        done = run([sys.executable, "-I", str(script), *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"fg_game: the check did not answer ({type(e).__name__})"
    return done, ""


def watch(cap_s: int, script: Path | None, run=subprocess.run) -> str | None:
    """None once the check reads free, held up to cap_s; otherwise why not, naming fg_game."""
    done, why = _call(script, ["watch", str(cap_s)], cap_s + WATCH_SLACK_S, run)
    if done is None:
        return why
    if done.returncode == 0:
        return None
    if done.returncode == 2:
        return f"fg_game: busy at the {cap_s} s cap"
    return f"fg_game: the check exited {done.returncode}"


def now(script: Path | None, run=subprocess.run) -> str | None:
    """None only when the check answers free now; otherwise why not, naming fg_game."""
    done, why = _call(script, ["now"], NOW_TIMEOUT_S, run)
    if done is None:
        return why
    reading = (done.stdout or "").strip()
    if done.returncode == 0 and reading == "0":
        return None
    if done.returncode == 0 and reading == "1":
        return BUSY if NAMED.search(done.stderr or "") else "fg_game: no reading (busy, but it names no process)"
    return f"fg_game: no reading (exit {done.returncode})"
