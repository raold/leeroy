"""R12 (PM, 2026-12-23): the foreground-game check for a dojo world run. The check itself is the local fg_game.py
(the PM's, kept beside the install, never in this repo); its path comes from LEEROY_DOJO_FG_GAME. Before every world
start a runner holds on `fg_game.py watch CAP_S` until free, and through every run it reads `fg_game.py now`: a busy
reading stops the run, named fg_game. Unknown counts as busy: no path, a missing script, an error, a timeout or an
answer other than the check's own.

Red skeleton: the guard follows."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ENV = "LEEROY_DOJO_FG_GAME"


def script_path(environ=os.environ) -> Path | None:
    raise NotImplementedError("Stonecore Task 9: R12's guard")


def watch(cap_s: int, script: Path | None, run=subprocess.run) -> str | None:
    raise NotImplementedError("Stonecore Task 9: R12's guard")


def now(script: Path | None, run=subprocess.run) -> str | None:
    raise NotImplementedError("Stonecore Task 9: R12's guard")
