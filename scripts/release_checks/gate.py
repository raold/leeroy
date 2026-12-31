"""The gate before the servers stop: the owner is out of the game by every sign there is, and nothing else needs the
machine. Every sign is looked at each time and printed, and one that can't be read refuses (PM, 2026-12-30).

It asks a `machine` (machine.py has the real one) and changes nothing."""
from __future__ import annotations

from contextlib import closing
import ntpath
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from .approvals import Refused

DATA = Path(__file__).resolve().parents[1] / "ac-release-data.py"
QUIET_MIN, APART_S = 15, 300
COMPILERS = ("cl.exe", "cmake.exe")
LOCKS = {"mind-data/gputrain/active.json": "a GPU run", ".git/ac-release.lock": "ac-release.sh",
         ".superpowers/live-build.lock": "a native build"}


def _path(path: str | None) -> str:
    return ntpath.normcase(ntpath.normpath(path)) if path else ""


def _programs(machine) -> list[tuple[str, str]]:
    found = [(name.lower(), _path(path)) for name, path in machine.programs()]
    if not found:
        raise ValueError("no program is listed")
    return found


def _owner(machine, _down: bool) -> list[str]:
    """The character select counts as in the game, so the account itself is asked too."""
    (account,), = machine.sql("CharacterDatabaseInfo", f"SELECT account FROM characters WHERE guid = {machine.owner}")
    (online,), = machine.sql("LoginDatabaseInfo", f"SELECT online FROM account WHERE id = {int(account)}")
    playing = machine.sql("CharacterDatabaseInfo",
                          f"SELECT guid FROM characters WHERE account = {int(account)} AND online <> 0")
    return ["the account is logged in"] * (int(online) != 0) + (
        [f"{len(playing)} of its characters are in the game"] if playing else [])


def _players(machine, _down: bool) -> list[str]:
    count = machine.players()  # None: the servers are down
    return [f"{count} on the realm"] if count else []


def _client(machine, _down: bool) -> list[str]:
    folder = _path(machine.client) + "\\"
    return [f"{name} runs" for name, path in _programs(machine) if name == "wow.exe" or path.startswith(folder)]


def _leases(machine, down: bool) -> list[str]:
    if down:
        return []
    if (holders := machine.holders()) is None:
        raise ValueError("the mind names none")
    return [f"held by {', '.join(holders)}"] if holders else []


def _raids(machine, _down: bool) -> list[str]:
    asked = subprocess.run([sys.executable, "-I", str(DATA), "raids", str(machine.data / "mind.db")],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
    said = [line.removeprefix("FAIL: ") for line in (asked.stdout + asked.stderr).splitlines()]
    return (said or ["ac-release-data.py says nothing"]) if asked.returncode else []


def _discord(machine, down: bool) -> list[str]:
    with closing(sqlite3.connect(f"{(machine.data / 'mind.db').resolve().as_uri()}?mode=ro", uri=True)) as db:
        newest = db.execute("SELECT channel, thread, ts FROM discord_message WHERE origin = 'human' "
                            "ORDER BY ts DESC LIMIT 1").fetchone()
        if newest is None:
            return []
        answered, = db.execute("SELECT COUNT(*) FROM discord_message WHERE channel = ? AND COALESCE(thread, '') = "
                               "COALESCE(?, '') AND origin = 'mind' AND ts > ?", newest).fetchone()
    at = newest[2] / 1000 if newest[2] > 1e11 else newest[2]
    minutes = (machine.now() - at) / 60
    bad = [f"the owner's newest message came {minutes:.0f} minutes ago"] if minutes < QUIET_MIN else []
    return bad + ["the owner's newest message has no answer"] * (not answered and not down)


def _machine(machine, _down: bool) -> list[str]:
    mine = _path(machine.worldserver)
    return [f"{name} runs" + f", another world than live's ({path or 'its path is hidden'})" * ("world" in name)
            for name, path in _programs(machine)
            if name in COMPILERS or name == "worldserver.exe" and path != mine]


def _locks(machine, _down: bool) -> list[str]:
    return [f"{what} ({name})" for name, what in LOCKS.items() if (machine.root / name).exists()]


SIGNS = dict(owner=_owner, players=_players, client=_client, leases=_leases, raids=_raids, discord=_discord,
             machine=_machine, locks=_locks)


def look(machine, mind_down: bool = False) -> list[str]:
    """Every reason why the gate is shut. `mind_down`: this release stopped the mind, so it holds nothing and answers
    nobody."""
    found = []
    for name, sign in SIGNS.items():
        try:
            bad = sign(machine, mind_down)
        except (OSError, ValueError, TypeError, sqlite3.Error, subprocess.SubprocessError) as error:
            bad = [f"can't be read ({type(error).__name__})"]
        print(f"  {name}: {'; '.join(bad) or 'free'}")
        found += [f"{name}: {why}" for why in bad]
    return found


def twice(machine, wait=time.sleep, mind_down: bool = False) -> None:
    """Two open looks, five minutes apart. A shut gate refuses at once: the owner names the time (PM, 2026-12-31)."""
    for n in range(2):
        print(f"The gate, look {n + 1} of 2:")
        if found := look(machine, mind_down):
            raise Refused([f"gate: {why}" for why in found])
        if not n:
            wait(APART_S)
