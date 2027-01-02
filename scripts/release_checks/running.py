"""Whether the new server lives, and whether it is the one that was judged. Everything here only reads.

A server that doesn't come up or dies raises `Dead`, which takes the release back. Everything else is a finding: by
then somebody may have played, so what follows from it is the PM's to say. So is another server in its place."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from typing import Callable, NamedTuple

from . import dungeons
from .approvals import Refused
from .steps import Dead

UP_S, EACH_S = 600, 10
STAYS_S, LOOK_S, MORE_S = 900, 30, 300
READY = re.compile(r"WORLD: World Initialized In \d+ Minutes")
FALLS_BACK = re.compile(r"> Config: (?:Missing property (\S+) in config file|Bad value defined for name '([^']+)')")
HEALTH = re.compile(r"(?:ok  |FAIL|note) \S")  # how each line of the health check begins
UNREADABLE = (OSError, ValueError, LookupError, TypeError, sqlite3.Error, subprocess.SubprocessError)


class Judged(NamedTuple):
    """What the running server has to be."""
    since: float  # when the release step began
    trees: dict[str, str]  # each patched module's tree, as the rehearsal left it
    tree_of: Callable[[str], str | None]  # the one that is installed
    keys: list[str]  # the config keys that this release wrote
    sql: dict[str, str]  # the new item files, each with its hash as the server's updater notes it
    rows_left: Callable[[], int]  # how many statements the rows' installer would still run
    boot: Callable[[], list[str]]  # what the judge says against the server's start
    health: Callable[[], tuple[int, str]]  # ac-health.sh: how it ended and what it said
    key: str
    map_id: int


class Played(NamedTuple):
    """What it has to be after a release without a build."""
    since: float  # when it was started
    exe: str  # the program's hash from before
    keys: list[str]
    rows_left: Callable[[], int]
    maps: Callable[[], list[str]]  # what differs between the map that live has now and the played one
    boot: Callable[[], list[str]]
    health: Callable[[], tuple[int, str]]
    key: str
    map_id: int


def _world(machine) -> int | None:
    """The server's process id if it answers a player's count, too."""
    try:
        return pid if (pid := machine.servers()["world"]) and machine.players() is not None else None
    except UNREADABLE:
        return None


def up(machine, wait=time.sleep, who: str = "the new server") -> int:
    """Dead is only one that a clear look doesn't find."""
    end = machine.now() + UP_S
    while not (pid := _world(machine)):
        if machine.now() >= end:
            try:
                gone = machine.servers()["world"] is None
            except UNREADABLE:
                gone = False
            raise (Dead if gone else Refused)([f"{who} doesn't answer within {UP_S // 60} minutes"
                                               + ("" if gone else ", and it runs or can't be seen")])
        wait(EACH_S)
    print(f"  {who} answers (pid {pid})")
    return pid


def stays(machine, pid: int, since: float, wait=time.sleep) -> None:
    """The same process for 15 minutes. A look that fails says nothing, but the last one has to see it."""
    end = since + STAYS_S
    while True:
        now = machine.now()
        try:
            if (found := machine.servers()["world"]) != pid:
                gone = f"the new server (pid {pid}) is gone after {(now - since) / 60:.0f} minutes"
                if found is None:
                    raise Dead([gone])
                raise Refused([f"{gone}, another one runs (pid {found})"])  # whoever started it may be on it
        except UNREADABLE:
            pass
        if now >= end:
            if _world(machine) == pid:
                print(f"  the same server for {(now - since) / 60:.0f} minutes")
                return
            if now >= end + MORE_S:
                raise Refused([f"the new server (pid {pid}) no longer answers, or can't be seen"])
        wait(LOOK_S)


def _log(machine) -> str:
    return (machine.binaries / "Server.log").read_text(encoding="utf-8", errors="replace")


def _code(machine, judged: Judged) -> list[str]:
    bad = [f"{name} isn't at the rehearsed tree" for name, tree in judged.trees.items() if judged.tree_of(name) != tree]
    if Path(machine.worldserver).stat().st_mtime < judged.since:
        bad.append("worldserver.exe is older than this release")
    return bad


def _program(machine, played: Played) -> list[str]:
    with Path(machine.worldserver).open("rb") as file:
        bad = ["worldserver.exe isn't the one that the release before this one left"] * (
            hashlib.file_digest(file, "sha256").hexdigest() != played.exe)
    began = machine.began(pid) if (pid := machine.servers()["world"]) else None
    return bad + [f"the server (pid {pid}) isn't from this release's start"] * (began is None or began < played.since)


def _maps(_machine, played: Played) -> list[str]:
    return played.maps()


def _config(machine, judged: Judged | Played) -> list[str]:
    """The core writes its first line and what it says of a key through the same logger: without the one, the other's
    absence shows nothing."""
    if not READY.search(log := _log(machine)):
        return ["Server.log has no \"World Initialized\", so it can't show a key that fell back"]
    fell = {name for both in FALLS_BACK.findall(log) for name in both if name}
    cut = [line for line in log.splitlines()
           if "> Config:" in line and not FALLS_BACK.search(line) and "Found config value" not in line]
    return [f"{key} fell back to its default" for key in judged.keys if key in fell] + [
        f"what it says of a key can't be read: {line}" for line in cut]


def _sql(machine, judged: Judged) -> list[str]:
    applied = {name: sha.upper() for name, sha in machine.sql("WorldDatabaseInfo", "SELECT name, hash FROM updates")}
    return [f"{name} was not applied as it is" for name, sha in judged.sql.items() if applied.get(name) != sha.upper()]


def _rows(_machine, judged: Judged | Played) -> list[str]:
    left = judged.rows_left()
    return [f"the installer would run {left} statements more"] if left else []


def _boot(_machine, judged: Judged | Played) -> list[str]:
    return judged.boot()


def _listed(machine, judged: Judged | Played) -> list[str]:
    said, name = machine.say("dc test list"), dungeons.LISTED.get(judged.key, judged.key)
    named = re.search(rf"(?m)^\s+{re.escape(name)}\s.*\(map {judged.map_id}\b", said)
    return [] if named and said.startswith("Supported test dungeons") else [
        f"`dc test list` doesn't name {name} on map {judged.map_id}"]


def _health(machine, judged: Judged | Played) -> list[str]:
    ended, said = judged.health()
    lines = [line for line in said.splitlines() if line.strip()]
    fails = [line for line in lines if line.startswith("FAIL")]
    if not all(map(HEALTH.match, lines)) or not re.search(r"(?m)^ok\b", said) or ended != bool(fails):
        return [f"ac-health.sh ended with {ended} and is no whole look"]
    return [line for line in fails if not any(re.search(known, line) for known in machine.health)]


CHECKS = dict(code=_code, config=_config, sql=_sql, rows=_rows, boot=_boot, listed=_listed, health=_health)
PLAYED = dict(program=_program, config=_config, rows=_rows, maps=_maps, boot=_boot, listed=_listed, health=_health)


def look(machine, judged: Judged | Played, checks: dict = CHECKS) -> list[str]:
    """Every finding against the running server."""
    found = []
    for name, check in checks.items():
        try:
            bad = check(machine, judged)
        except (Refused, *UNREADABLE) as error:
            bad = [f"can't be read ({type(error).__name__}{f': {error}' if isinstance(error, Refused) else ''})"]
        print(f"  {name}: {'; '.join(bad) or 'ok'}")
        found += [f"{name}: {why}" for why in bad]
    return found
