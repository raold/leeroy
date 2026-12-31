"""This machine, as the release asks it: the game's databases, its running programs, the realm and the mind. Everything
here only reads. Where things are stands in a settings file beside the approvals, which is in no repository."""
from __future__ import annotations

import json
import ntpath
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from .approvals import Refused, _once

SETTINGS = dict(root=str, client=str, mysql=str, owner=int)
BINARIES = Path("build", "bin", "RelWithDebInfo")
SOAP = Path(__file__).resolve().parents[1] / "ac-soap.py"
# One "pid, name, path" line for each program, then "end", so that a list that was cut off never reads as a whole one.
PROGRAMS = ("$ErrorActionPreference = 'Stop'; [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
            "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)`t$($_.Name)`t$($_.ExecutablePath)\" }; "
            "'end'")
# Runs in the mind's own environment: argv is its code and its data. Whoever holds a lease holds the live model.
HOLDERS = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from leeroy_mind.gputrain.__main__ import mind_link
print(json.dumps(mind_link(Path(sys.argv[2]))("status", {}, timeout=10)["gpu"]["holders"]))
"""
SQL_TRAPS = re.compile(r";|\binto\b|\bfor\s+update\b", re.IGNORECASE)


class Machine:
    def __init__(self, root: Path, client: str, mysql: str, owner: int, run=subprocess.run):
        self.root, self.client, self.mysql, self.owner = Path(root), client, mysql, owner
        self.data, self.binaries = self.root / "mind-data", self.root / BINARIES
        self.worldserver, self._run = str(self.binaries / "worldserver.exe"), run

    def now(self) -> float:
        return time.time()

    def _ask(self, what: str, *argv) -> str:
        """What a command prints. What it says of an error may name an account, so it is left out."""
        asked = self._run([str(arg) for arg in argv], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL, timeout=120)
        if asked.returncode:
            raise OSError(f"{what} ended with {asked.returncode}")
        return asked.stdout

    def _database(self, name: str) -> list[str]:
        """Host, port, user, password and database of a line in worldserver.conf, the only place that holds them."""
        text = (self.binaries / "configs" / "worldserver.conf").read_text(encoding="utf-8", errors="replace")
        found = re.findall(rf'(?m)^[ \t]*{re.escape(name)}[ \t]*=[ \t]*"([^"\n]*(?:"[^"\n]*)*)"[ \t\r]*$', text)
        if len(found) != 1 or len(parts := found[0].split(";")) != 5:
            raise ValueError(f"worldserver.conf has not one whole {name}")
        return parts

    def sql(self, database: str, query: str) -> list[list[str]]:
        """The rows of one SELECT."""
        if not query.startswith("SELECT ") or SQL_TRAPS.search(query):
            raise ValueError("only a SELECT is asked here")
        host, port, user, password, name = self._database(database)
        with tempfile.TemporaryDirectory(prefix="leeroy-release-") as folder:  # open to this user alone
            lines = [f'{key}="{value.translate({92: chr(92) * 2, 34: chr(92) + chr(34)})}"' for key, value in
                     dict(host=host, port=port, user=user, password=password).items()]
            (secret := Path(folder) / "client.cnf").write_text("\n".join(["[client]", *lines, ""]), encoding="utf-8")
            out = self._ask("mysql", self.mysql, f"--defaults-extra-file={secret}", "-N", "-B", name, "-e", query)
        return [line.rstrip("\r").split("\t") for line in out.split("\n") if line.strip()]

    def programs(self) -> list[tuple[str, str | None]]:
        lines = self._ask("the list of programs", "powershell", "-NoProfile", "-NonInteractive", "-Command",
                          PROGRAMS).splitlines()
        if len(lines) < 2 or lines[-1] != "end":
            raise ValueError("the list of programs was cut off")
        return [(name, path or None) for _pid, name, path in (line.split("\t") for line in lines[:-1])]

    def players(self) -> int | None:
        """How many are on the realm, or None while live's worldserver is down."""
        worlds = [path for name, path in self.programs() if name.lower() == "worldserver.exe"]
        if None in worlds:
            raise ValueError("the path of a worldserver.exe is hidden")
        if ntpath.normcase(self.worldserver) not in map(ntpath.normcase, worlds):
            return None
        said = re.search(r"(?m)^Connected players: (\d+)", self._ask("server info", sys.executable, "-I", SOAP,
                                                                     "server info"))
        if said is None:
            raise ValueError("server info names no players")
        return int(said[1])

    def holders(self) -> list[str]:
        """Who holds a lease on the live model, by the running mind's own word."""
        lines = self._ask("the mind", self.root / "mind" / ".venv" / "Scripts" / "python.exe", "-c", HOLDERS,
                          self.root / "mind", self.data).splitlines()
        found = json.loads(lines[-1] if lines else "")
        if not isinstance(found, list) or not all(isinstance(name, str) for name in found):
            raise ValueError("the mind names no holders")
        return found


def read(path: Path, run=subprocess.run) -> Machine:
    said = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_once)
    if not isinstance(said, dict) or said.keys() != SETTINGS.keys() or not all(
            type(said[name]) is kind and said[name] for name, kind in SETTINGS.items()):
        raise Refused([f"{Path(path).name}: it names {', '.join(SETTINGS)}, each once, and nothing else"])
    return Machine(**said, run=run)
