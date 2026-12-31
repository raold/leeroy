"""This machine, as the release asks it: the game's databases, its running programs, the realm and the mind. Everything
here only reads, but for `script`, which runs one of live's own. Where things are stands in a settings file beside the
approvals, which is in no repository."""
from __future__ import annotations

import json
import ntpath
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from .approvals import Refused, _once

SETTINGS = dict(root=str, client=str, mysql=str, bash=str, owner=int, open=list, rows=dict, health=list, patches=list)
ROWS = dict(installer=str, map=str, creatures=str, map_id=int)
PATCH = dict(name=str, file=str, sha256=str, command=str)
CLIENT = ["S", "W", "Y"]  # the client's own patches that a dungeon of ours lies in
REPO = "raold/leeroy"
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
# ac-server.sh's own words for each of the three, and behind a server's what else runs under its name.
SERVERS = dict(auth=r"authserver\.exe +(?:stopped|running \(pid (\d+)\))(?:[; ].*)?",
               world=r"worldserver\.exe +(?:stopped|running \(pid (\d+)\))(?:[; ].*)?",
               mind=r"mind (?:stopped|pid (\d+) \(running\))")
SQL_TRAPS = re.compile(r";|\binto\b|\bfor\s+update\b", re.IGNORECASE)


class Machine:
    """`open`, `rows`, `health` and `patches`: the tools that open the dungeon's items, its rows' installer, the health
    lines that live has anyway, and the client's own patches: what each has to be, and the command that puts it in."""
    def __init__(self, root: Path, client: str, mysql: str, bash: str, owner: int, open: list, rows: dict, health: list,
                 patches: list, run=subprocess.run):
        self.root, self.client, self.mysql, self.bash, self.owner = Path(root), client, mysql, bash, owner
        self.open, self.rows, self.health, self.patches = open, rows, health, patches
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
        said = re.search(r"(?m)^Connected players: (\d+)", self.say("server info"))
        if said is None:
            raise ValueError("server info names no players")
        return int(said[1])

    def say(self, command: str) -> str:
        """The world's answer to a console command."""
        return self._ask(command, sys.executable, "-I", SOAP, command)

    def servers(self) -> dict[str, int | None]:
        """The process ids of live's own two servers and its mind, or None for one that is stopped."""
        said = self._ask("ac-server.sh", self.bash, self.root / "scripts" / "ac-server.sh", "status")
        found = {}
        for name, words in SERVERS.items():
            if len(pids := re.findall(rf"(?m)^ *{words}\r?$", said)) != 1:
                raise ValueError(f"ac-server.sh says nothing clear of {name}")
            found[name] = int(pids[0]) if pids[0] else None
        return found

    def script(self, name: str, *args, log: Path | None = None) -> tuple[int, str]:
        """One of live's own scripts, however long it takes: how it ended and all that it said, each line of it shown
        as it comes and kept in `log`."""
        said = []
        with subprocess.Popen([self.bash, str(self.root / "scripts" / name), *map(str, args)], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=self.root,
                              env=self._env()) as running:
            for raw in running.stdout:
                said.append(line := raw.decode("utf-8", "replace").rstrip("\r\n"))
                print(f"  | {line}", flush=True)
                if log:
                    with log.open("a", encoding="utf-8") as file:
                        file.write(f"{line}\n")
        return running.returncode, "\n".join(said)

    def _env(self, **more) -> dict[str, str]:
        return dict(os.environ, AC_ROOT=self.root.as_posix(), LEEROY_MIND_DATA=self.data.as_posix(), **more)

    def restart_mind(self) -> int:
        """The mind once more, on the code that lies there now. Its process id."""
        old = self.servers()["mind"]
        for does in ("stop", "start"):
            done = self._run([str(self.root / "mind/.venv/Scripts/python.exe"), str(self.root / "scripts/ac-mind.py"),
                              does, "--root", str(self.root), "--data-dir", str(self.data)], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                             env=self._env(PYTHONPATH=str(self.root / "mind")))
            if done.returncode:
                raise Refused([f"the mind: {does} ended with {done.returncode}"])
        if not (new := self.servers()["mind"]) or new == old:
            raise Refused(["the mind didn't start again"])
        return new

    def green(self) -> list[str]:
        """The commits of main whose whole `ci` run ended well, the newest first."""
        said = json.loads(self._ask("gh", "gh", "run", "list", "-R", REPO, "--workflow", "ci.yml", "--branch", "main",
                                    "--status", "success", "--limit", "50", "--json", "headSha"))
        return [run["headSha"] for run in said]

    def holders(self) -> list[str]:
        """Who holds a lease on the live model, by the running mind's own word."""
        lines = self._ask("the mind", self.root / "mind" / ".venv" / "Scripts" / "python.exe", "-c", HOLDERS,
                          self.root / "mind", self.data).splitlines()
        found = json.loads(lines[-1] if lines else "")
        if not isinstance(found, list) or not all(isinstance(name, str) for name in found):
            raise ValueError("the mind names no holders")
        return found


def _formed(said, form: dict[str, type]) -> bool:
    return isinstance(said, dict) and said.keys() == form.keys() and all(
        type(said[name]) is kind and (said[name] or kind is list) for name, kind in form.items())


def _pattern(said) -> bool:
    try:
        return bool(said) and re.compile(said).search("") is None  # one that fits an empty line would excuse any
    except (re.error, TypeError):
        return False


def _patches(said: list, client: str) -> bool:
    """Whether they are the client's own three. A staged copy would say nothing of what the client has."""
    return (all(_formed(patch, PATCH) and re.fullmatch("[0-9a-f]{64}", patch["sha256"])
                and Path(patch["file"]).resolve().is_relative_to(Path(client).resolve()) for patch in said)
            and sorted(patch["name"] for patch in said) == CLIENT)


def read(path: Path, run=subprocess.run) -> Machine:
    said = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_once)
    if (not _formed(said, SETTINGS) or not _formed(said["rows"], ROWS) or not all(map(_pattern, said["health"]))
            or not _patches(said["patches"], said["client"])):
        raise Refused([f"{Path(path).name}: it names {', '.join(SETTINGS)}, each once, and nothing else; rows names "
                       f"{', '.join(ROWS)}; health holds patterns; patches holds {', '.join(CLIENT)}, "
                       f"each with {', '.join(PATCH)}, and its file is the one in the client"])
    return Machine(**said, run=run)
