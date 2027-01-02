"""This machine, as the release asks it: the game's databases, its running programs, the realm and the mind. Everything
here only reads, but for `script`, which runs one of live's own, and the restarts of the mind and the guild console.
Where things are stands in a settings file beside the approvals, which is in no repository."""
from __future__ import annotations

import contextlib
import json
import ntpath
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from .approvals import again, Refused, _once

SETTINGS = dict(root=str, client=str, mysql=str, bash=str, owner=int, open=list, rows=dict, health=list, patches=list)
ROWS = dict(installer=str, map=str, creatures=str, map_id=int)
# A release without a build has no judged map and creatures alone, but parts in their order (parts.py), and the data
# folder of the realm that they were played in. A part's `data` holds the map files that it brings, if it does.
PARTS = dict(map_id=int, parts=list, played=str, beside=list, stays=list)
PART = dict(kind=str, of=str, file=str, installer=str, data=str)
KINDS = ("scale", "exit", "package")
DUMPS = ("--single-transaction", "--routines", "--triggers", "--events", "--default-character-set=utf8mb4")
PATCH = dict(name=str, file=str, sha256=str, command=str)
CLIENT = ["S", "W", "Y"]  # the client's own patches that a dungeon of ours lies in
REPO = "raold/leeroy"
BINARIES = Path("build", "bin", "RelWithDebInfo")
CONSOLE = "leeroy-console"  # the scheduled task that runs the guild console
SOAP = Path(__file__).resolve().parents[1] / "ac-soap.py"
# One "pid, name, path" line for each program, then "end", so that a list that was cut off never reads as a whole one.
PROGRAMS = ("$ErrorActionPreference = 'Stop'; [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
            "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)`t$($_.Name)`t$($_.ExecutablePath)\" }; "
            "'end'")
# When the program with one number began, in milliseconds since 1970, then "end".
BEGAN = ("$ErrorActionPreference = 'Stop'; Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}' | "
         "ForEach-Object {{ ([DateTimeOffset]$_.CreationDate).ToUnixTimeMilliseconds() }}; 'end'")
# Runs in the mind's own environment: argv is its code and its data. Whoever holds a lease holds the live model. It goes
# in by stdin, since a watchdog beside a judged set may read command lines.
HOLDERS = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from leeroy_mind.gputrain.__main__ import mind_link
print(json.dumps(mind_link(Path(sys.argv[2]))("status", None, timeout=10)["gpu"]["holders"]))
"""
# What the mind still owes the owner, by medium: every message of the last day that was due by the rule of its own
# health check and has no answer yet. An answer that came late is one, so all that came since is looked at, from a time
# when nothing of it can be too early. A line in a game channel ends with the logout, and one in a Discord channel after
# a while: the mind has given those up itself.
OWED = """
import json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from leeroy_mind import health
from leeroy_mind.life import config, presence
from leeroy_mind.talk import owed
db = sqlite3.connect((Path(sys.argv[2]) / "mind.db").resolve().as_uri() + "?mode=ro", uri=True)
now, day, soon = float(sys.argv[3]), health.OWNER_WINDOW_S, health.OWNER_ANSWER_S
human = db.execute("SELECT value FROM meta WHERE key = 'human_guid'").fetchone()
found, much = {}, config.stored(db)
if human:
    due = health._own_time_due(db, int(human[0]), now, much) if much else lambda channel, message, at: at
    game = presence.game_cap_s(much) + health.OWNER_LATE_MARGIN_S if much else soon
    for media, since in (("whisper", "discord_dm", "group_dm"), day), (("discord_channel",), owed.CHANNEL_MAX_S):
        said = owed.count_unanswered(
            db, int(human[0]), now - since, now + day, window=day + soon, game_window=day + game, whisper_dm=bool(much),
            dm_due=lambda *post: float("inf") if due(*post) > now else 0.0)
        found.update({medium: said.unanswered[medium] for medium in media if said.unanswered.get(medium)})
print(json.dumps(found))
"""
# ac-server.sh's own words for each of the three, and behind a server's what else runs under its name.
SERVERS = dict(auth=r"authserver\.exe +(?:stopped|running \(pid (\d+)\))(?:[; ].*)?",
               world=r"worldserver\.exe +(?:stopped|running \(pid (\d+)\))(?:[; ].*)?",
               mind=r"mind (?:stopped|pid (\d+) \(running\))")
HIDDEN = "whose path cannot be read"  # its word for a program that may be live's or not
LOOK_S = 0.2  # how often a script's file is looked at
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

    def _ask(self, what: str, *argv, **more) -> str:
        """What a command prints. What it says of an error may name an account, so it is left out."""
        if "input" not in more:
            more["stdin"] = subprocess.DEVNULL
        asked = self._run([str(arg) for arg in argv], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120, **more)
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

    @contextlib.contextmanager
    def _login(self, database: str):
        """The word that names a file with the login, and the database's own name."""
        host, port, user, password, name = self._database(database)
        with tempfile.TemporaryDirectory(prefix="leeroy-release-") as folder:  # open to this user alone
            lines = [f'{key}="{value.translate({92: chr(92) * 2, 34: chr(92) + chr(34)})}"' for key, value in
                     dict(host=host, port=port, user=user, password=password).items()]
            (secret := Path(folder) / "client.cnf").write_text("\n".join(["[client]", *lines, ""]), encoding="utf-8")
            yield f"--defaults-extra-file={secret}", name

    def sql(self, database: str, query: str) -> list[list[str]]:
        """The rows of one SELECT."""
        if not query.startswith("SELECT ") or SQL_TRAPS.search(query):
            raise ValueError("only a SELECT is asked here")
        with self._login(database) as (login, name):
            out = self._ask("mysql", self.mysql, login, "-N", "-B", name, "-e", query)
        return [line.rstrip("\r").split("\t") for line in out.split("\n") if line.strip()]

    def dump(self, database: str, path: Path, tables: list[str] | tuple = ()) -> None:
        """With ac-backup.sh's own words, so that the same rows are the same text as in its dumps. All tables, or
        these."""
        with self._login(database) as (login, name), path.open("wb") as file:
            done = self._run([re.sub(r"mysql(\.exe)?$", r"mysqldump\1", self.mysql), login, *DUMPS, name,
                              *tables], stdout=file, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        if done.returncode:
            raise OSError(f"mysqldump ended with {done.returncode}")

    def load(self, database: str, path: Path) -> None:
        """A dump back into its database. Each table that it has is dropped first."""
        with self._login(database) as (login, name), path.open("rb") as file:
            done = self._run([self.mysql, login, "--default-character-set=utf8mb4", name], stdin=file,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if done.returncode:
            raise OSError(f"mysql ended with {done.returncode}")

    def _processes(self) -> list[tuple[int, str, str | None]]:
        lines = self._ask("the list of programs", "powershell", "-NoProfile", "-NonInteractive", "-Command",
                          PROGRAMS).splitlines()
        if len(lines) < 2 or lines[-1] != "end":
            raise ValueError("the list of programs was cut off")
        return [(int(pid), name, path or None) for pid, name, path in (line.split("\t") for line in lines[:-1])]

    def programs(self) -> list[tuple[str, str | None]]:
        return [(name, path) for _pid, name, path in self._processes()]

    def file_of(self, pid: int | None) -> str | None:
        """The program file that this process runs. None if it is hidden or gone."""
        return next((path for its, _name, path in self._processes() if its == pid), None)

    def began(self, pid: int) -> float | None:
        """When the program with this number began, or None if there is none. Windows soon gives a number to another."""
        *said, end = self._ask("the question for a program", "powershell", "-NoProfile", "-NonInteractive", "-Command",
                               BEGAN.format(pid=int(pid))).splitlines() or [""]
        if end != "end" or len(said) > 1:
            raise ValueError("nothing clear is said of the program")
        return int(said[0]) / 1000 if said else None

    def mysql_runs(self) -> bool:
        """Whether a client is asking MySQL something, whoever started it."""
        return any(name.lower() == "mysql.exe" for name, _path in self.programs())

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
        said = self._ask("ac-server.sh", self.bash, self.root / "scripts" / "ac-server.sh", "status", env=self._env())
        if HIDDEN in said:  # it says "stopped" of such a one, and it may be live's own
            raise ValueError(f"ac-server.sh names a server {HIDDEN}")
        found = {}
        for name, words in SERVERS.items():
            if len(pids := re.findall(rf"(?m)^ *{words}\r?$", said)) != 1:
                raise ValueError(f"ac-server.sh says nothing clear of {name}")
            found[name] = int(pids[0]) if pids[0] else None
        return found

    def script(self, name: str, *args, log: Path | None = None, begun=None, **more) -> tuple[int, str]:
        """One of live's own scripts, however long it takes: how it ended and all that it said. `begun` hears the number
        of its process as soon as it runs, and `more` is for its environment.

        It writes into a file, `log` if it is to stay, and the file is shown as it grows. A pipe would stay open for as
        long as a server runs that the script started, and a script whose pipe breaks dies at its next word, in its own
        way back too. So nothing here comes back before the script has ended, and with a console of its own neither
        Ctrl+C nor a closed window reaches it."""
        with tempfile.TemporaryDirectory(prefix="leeroy-release-", ignore_cleanup_errors=True) as folder:
            path = log or Path(folder) / "said.log"
            with path.open("wb") as file:
                running = subprocess.Popen(
                    [self.bash, str(self.root / "scripts" / name), *map(str, args)], stdin=subprocess.DEVNULL,
                    stdout=file, stderr=subprocess.STDOUT, cwd=self.root, env=self._env(**more), start_new_session=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            broken_off = _follow(running, path, begun)
            said = again(path.read_bytes).decode("utf-8", "replace")
        if broken_off:
            raise broken_off
        return running.returncode, "\n".join(line.rstrip("\r") for line in said.removesuffix("\n").split("\n"))

    def _env(self, **more) -> dict[str, str]:
        return dict(os.environ, AC_ROOT=self.root.as_posix(), LEEROY_MIND_DATA=self.data.as_posix(), **more)

    def _mind(self, does: str) -> None:
        done = self._run([str(self.root / "mind/.venv/Scripts/python.exe"), str(self.root / "scripts/ac-mind.py"),
                          does, "--root", str(self.root), "--data-dir", str(self.data)], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                         env=self._env(PYTHONPATH=str(self.root / "mind")))
        if done.returncode:
            raise Refused([f"the mind: {does} ended with {done.returncode}"])

    def stop_mind(self) -> None:
        self._mind("stop")

    def restart_mind(self) -> int:
        """The mind once more, on the code that lies there now. Its process id."""
        old = self.servers()["mind"]
        self._mind("stop")
        self._mind("start")
        if not (new := self.servers()["mind"]) or new == old:
            raise Refused(["the mind didn't start again"])
        return new

    def restart_console(self) -> None:
        """The guild console reads its page and its files once, at its start, and that was without the owner's edits. No
        release ends for it, so what goes wrong here is only told."""
        def task(does):
            return self._run(["schtasks", does, "/TN", CONSOLE], capture_output=True, stdin=subprocess.DEVNULL,
                             timeout=120).returncode == 0
        try:
            if not task("/Query"):
                return print(f"  there is no task {CONSOLE}, so no guild console was started again")
            task("/End")  # it fails if the console doesn't run
            runs = task("/Run")
        except (OSError, subprocess.SubprocessError):
            runs = False
        print("  the guild console runs again, on the files that lie there now" if runs else
              f"  the guild console shows the files from before: start the task {CONSOLE} by hand")

    def green(self) -> list[str]:
        """The commits of main whose whole `ci` run ended well, the newest first."""
        said = json.loads(self._ask("gh", "gh", "run", "list", "-R", REPO, "--workflow", "ci.yml", "--branch", "main",
                                    "--status", "success", "--limit", "50", "--json", "headSha"))
        return [run["headSha"] for run in said]

    def _of_the_mind(self, asks: str, *more):
        """What the installed mind's own code says to this."""
        lines = self._ask("the mind", self.root / "mind" / ".venv" / "Scripts" / "python.exe", "-",
                          self.root / "mind", self.data, *more, input=asks).splitlines()
        return json.loads(lines[-1] if lines else "")

    def holders(self) -> list[str]:
        """Who holds a lease on the live model, by the running mind's own word."""
        found = self._of_the_mind(HOLDERS)
        if not isinstance(found, list) or not all(isinstance(name, str) for name in found):
            raise ValueError("the mind names no holders")
        return found

    def owed(self) -> dict[str, int]:
        """How many messages of the owner's still wait for an answer, by medium."""
        found = self._of_the_mind(OWED, self.now())
        if not isinstance(found, dict) or not all(type(count) is int and count > 0 for count in found.values()):
            raise ValueError("the mind counts no messages")
        return found


def _follow(running: subprocess.Popen, path: Path, begun=None) -> KeyboardInterrupt | None:
    """Shows each line that the file gets, until the process has ended. Showing is for the eye alone: what goes wrong
    with it changes nothing, and who breaks it off gets their way behind the end."""
    shown, ended, broken_off = 0, False, None
    while not ended:
        try:
            if begun:
                tell, begun = begun, None
                tell(running.pid)
            with contextlib.suppress(subprocess.TimeoutExpired):
                running.wait(LOOK_S)
                ended = True
            with path.open("rb") as file:
                file.seek(shown)
                more = file.read()
            whole = more if ended else more[:more.rfind(b"\n") + 1]
            for line in whole.decode("utf-8", "replace").splitlines():
                print(f"  | {line}", flush=True)
            shown += len(whole)
        except KeyboardInterrupt as error:
            broken_off = error
        except (OSError, ValueError):
            pass
    return broken_off


def _formed(said, form: dict[str, type]) -> bool:
    return isinstance(said, dict) and said.keys() == form.keys() and all(
        type(said[name]) is kind and (said[name] or kind is list) for name, kind in form.items())


def _pattern(said) -> bool:
    try:
        return bool(said) and re.compile(said).search("") is None  # one that fits an empty line would excuse any
    except (re.error, TypeError):
        return False


def _parts(said: dict) -> bool:
    """`beside`: what the installers read outside their own folders, below the root. `stays`: what went in before the
    release and a way back leaves, in words."""
    if not _formed(said, PARTS) or not all(isinstance(part, dict) for part in said["parts"]):
        return False
    if not all(isinstance(name, str) and name for name in (*said["beside"], *said["stays"])) or not all(
            re.fullmatch(r"[\w-][\w.-]*(?:/[\w-][\w.-]*)*", name) for name in said["beside"]):
        return False
    return (bool(files := [part.get("file") for part in said["parts"]]) and len(set(files)) == len(files)
            and all(_formed(dict(part, data="none") if part.get("data") == "" else part, PART)
                    and part["kind"] in KINDS and re.fullmatch(r"[\w-]+\.sql", part["file"])
                    for part in said["parts"]))


def _patches(said: list, client: str) -> bool:
    """Whether they are the client's own three. A staged copy would say nothing of what the client has."""
    return (all(_formed(patch, PATCH) and re.fullmatch("[0-9a-f]{64}", patch["sha256"])
                and Path(patch["file"]).resolve().is_relative_to(Path(client).resolve()) for patch in said)
            and sorted(patch["name"] for patch in said) == CLIENT)


def read(path: Path, run=subprocess.run, parts: bool = False) -> Machine:
    """`parts`: for a release without a build, whose `rows` is another one."""
    said = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_once)
    if (not _formed(said, SETTINGS) or not (_parts(said["rows"]) if parts else _formed(said["rows"], ROWS))
            or not all(map(_pattern, said["health"])) or not _patches(said["patches"], said["client"])):
        raise Refused([f"{Path(path).name}: it names {', '.join(SETTINGS)}, each once, and nothing else; rows names "
                       f"{', '.join(PARTS if parts else ROWS)}; health holds patterns; patches holds "
                       f"{', '.join(CLIENT)}, each with {', '.join(PATCH)}, and its file is the one in the client"])
    return Machine(**said, run=run)
