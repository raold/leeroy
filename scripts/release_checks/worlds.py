"""How the worlds behind a run ended, and whether the machine's guard watched them.

No report says that a world crashed. The core writes "Halting process..." before it unloads the maps, and a world has
crashed after that line (2026-12-24); its last word is the close of its auth database. So every world's output is read,
in the logs folder of the realm that the run's own report names, and the log that the run kept of each."""
from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
import re
from typing import NamedTuple

from .approvals import Files, Need, Needs

UP = re.compile(rb"WORLD: World Initialized In (\d+) Minutes (\d+) Seconds")
BROKE = re.compile(rb"^>> (?:ABORTED|ASSERTION FAILED|FATAL ERROR)", re.M)  # the core's own word for why it ends
HALTING = re.compile(rb"^Halting process\.\.\.\s*$", re.M)
CLOSED = re.compile(rb"^All connections on DatabasePool '\w+_auth' closed\.\s*$", re.M)
STAMP = "%Y%m%d_%H%M%S"
OUTPUT = re.compile(r"worldserver-(\d{8}_\d{6})\.out")
FOLDER = re.compile(r"\d{8}_\d{6}")
TIME = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"
WATCHED = re.compile(rf"watched from ({TIME}) to ({TIME}): (.+)")
SOON = timedelta(minutes=10)  # a world begins by then if its start isn't held; in the real runs in 2 to 135 seconds
CAUSE = ("signed only with a cause that was found and that lies outside the code that goes live: the PC restarted or "
         "the world was killed on purpose, and not because it hung, of which no log has a word; never for a crash of "
         "the server")


class World(NamedTuple):
    file: str  # its output, or the log kept of it with the run's folder
    sha: str
    up: bool  # it came up
    ended: bool  # in order
    began: str = ""  # as the output's name says it
    last: float = 0.0  # when its output was last written
    realm: str = ""  # whose
    load: int = 0  # the seconds until it was up
    broke: bool = False  # by itself
    newest: bool = False  # no other world has started in its realm since

    @property
    def span(self) -> tuple[datetime, datetime]:
        return datetime.strptime(self.began, STAMP), datetime.fromtimestamp(int(self.last))

    @property
    def stood(self) -> timedelta:
        """For how long it was up, by the last write of its output."""
        start, end = self.span
        return end - start - timedelta(seconds=self.load)

    def __str__(self) -> str:
        return f"{self.realm}'s {self.file}, {self.span[0]} to {self.span[1]}"


def _read(files: Files, path: Path, name: str, **more) -> World:
    data = files.read(path)
    halting, up = HALTING.search(data), UP.search(data)
    return World(name, files.sha(path), bool(up), bool(halting and CLOSED.search(data, halting.end())),
                 load=60 * int(up[1]) + int(up[2]) if up else 0, broke=bool(BROKE.search(data)), **more)


def stamp(started_at: float) -> str:
    """When a session started, as the folders and the outputs are named."""
    return datetime.fromtimestamp(int(started_at)).strftime(STAMP)


def logs(report: dict) -> Path:
    """The realm's own, beside the layout that the run's preflight names."""
    folder = Path(report["preflight"]["layout"]).parent / "logs"
    if not folder.is_dir():
        raise ValueError(f"its realm has no logs folder {folder}")
    return folder


def times(run: Path, sessions=()) -> list[tuple[str, str]]:
    """The run's time: from its own folder, or one of its sessions, to the next run's folder. Sets that go on after a
    break run on beside later folders."""
    later = sorted(path.name[:15] for path in run.parent.iterdir() if path.name != run.name and FOLDER.match(path.name))
    return [(start, next((name for name in later if name > start), "9")) for start in (run.name[:15], *sessions)]


def later(folder: Path, began: str) -> bool:
    """Whether another world has started in this realm since."""
    return any(name[1] > began for path in folder.glob("worldserver-*.out") if (name := OUTPUT.fullmatch(path.name)))


def outputs(folder: Path) -> dict[Path, str]:
    """The output of every world of this realm, in their order, each with when it began."""
    found = {path: OUTPUT.fullmatch(path.name) for path in sorted(folder.glob("worldserver-*.out"))}
    if strange := [path.name for path, name in found.items() if name is None]:
        raise ValueError(f"nobody knows when the world of {', '.join(strange)} began")
    return {path: name[1] for path, name in found.items()}


def among(files: Files, folder: Path, spans: list[tuple[str, str]]) -> list[World]:
    """Every world of this realm that began in these times, whoever started it."""
    every = outputs(folder)
    newest = max(every.values(), default="")
    return [_read(files, path, path.name, began=began, last=path.stat().st_mtime, realm=folder.parent.name,
                  newest=began == newest)
            for path, began in every.items() if any(start <= began < end for start, end in spans)]


def of(files: Files, run: Path, folder: Path, sessions=()) -> list[World]:
    """Every world that began in the run's time, whoever started it."""
    return among(files, folder, times(run, sessions))


def kept(files: Files, run: Path, named: dict[str, str | None]) -> tuple[list[World], list[str]]:
    """The logs that a run kept of its worlds, by their names in its folder, and those that aren't what it kept."""
    found, bad = [], []
    for name, digest in named.items():
        path = run / name
        if digest is None or not path.is_file():
            bad.append(f"{run.name}: its {name} is missing")
        elif files.sha(path) != digest:
            bad.append(f"{run.name}: its {name} is another one than it kept")
        else:
            found.append(_read(files, path, f"{run.name}/{name}"))
    return found, bad


def how(world: World) -> str:
    """How a world ended that didn't end in order, as far as anybody can know: the last one of a realm may just run."""
    if world.newest:
        how = "is still up, or was cut off" if world.up else "never came up, or has not yet"
        return f"{how}: no world has started since"
    return "did not end in order" if world.up else "never came up"


def ended(found: list[World], run: Path) -> tuple[list[str], Needs]:
    """What stands against these worlds of a run: an output that can't be its world's, and what each one that crashed
    or never came up needs, in order or not. That one played nothing, so it hides no result."""
    return ([f"{run.name}: {world.file} was last written before it began" for world in found
             if world.began and world.span[1] < world.span[0]],
            {("crash", world.file, world.sha): Need(
                f"a world of {run.name} that {how(world)}; {CAUSE}",
                reason="the cause") for world in found if not (world.up and world.ended)})


def crashes(folder: Path) -> Path:
    """Where this realm's server leaves its crash dumps: beside itself, in a folder that it makes at its first crash. So
    none there says that it never crashed, if the server itself is there."""
    server = folder.parent / "bin" / "worldserver.exe"
    if not server.is_file():
        raise ValueError(f"no worldserver.exe in {server.parent}, and it leaves its crash dumps beside itself")
    return server.parent / "Crashes"


def fell(folder: Path, spans: list[tuple[str, str]]) -> dict[Path, str]:
    """What this realm's server left of its crashes in these times, each with its own."""
    found = {path: stamp(path.stat().st_mtime) for path in sorted(crashes(folder).glob("*.dmp"))}
    return {path: at for path, at in found.items() if any(start <= at < end for start, end in spans)}


def dumps(run: Path, folder: Path, sessions=(), apart=()) -> list[str]:
    """What it left of them in the run's time, but for these paths. Of some the output has no word."""
    return [path.name for path in fell(folder, times(run, sessions)) if path not in apart]


def no_dumps(folders) -> str:
    """Where none was found, for a yes to name: the realms of these logs folders."""
    return ", ".join(str(where) + ", which isn't there: the server makes it at its first crash" * (not where.is_dir())
                     for where in sorted({crashes(folder) for folder in folders}))


def crashed(found: list[World], run: Path, folder: Path, sessions=(), apart=()) -> list[str]:
    """What shows that the server itself crashed under the run."""
    shown = [f"{world.file} says itself why it ended" for world in found if world.broke] + dumps(
        run, folder, sessions, apart)
    return [f"{run.name}: the server crashed, and no signed line lifts that: {', '.join(shown)}"] if shown else []


def watch(found: list[World]) -> Need:
    """The guard's word that it watched each of these worlds, which every release needs. Without one, its file is asked
    for all the same: then something else stands against the release."""
    spans = "; ".join(map(str, found)) or "every world of the sets and of their stimuli"
    return Need(f"the guard's `covered`, from its start to its end, for {spans}", proves=partial(_unwatched, found))


def _unwatched(found: list[World], _path: Path, data: bytes) -> str | None:
    """What this output of the guard's `covered` lacks to show that."""
    lines = [line for line in data.decode("utf-8", "replace").split("\n") if line.strip()]
    said = [WATCHED.fullmatch(line.strip()) for line in lines]
    if not all(said):
        return "the word of the guard's `covered` alone, that it watched"
    try:
        times = [(datetime.fromisoformat(one[1]), datetime.fromisoformat(one[2]), one[3].split(", ")) for one in said]
    except ValueError as error:
        return f"a date that can be in the guard's `covered` ({error})"
    alone = [str(world) for world in found if not any(
        start <= world.span[0] and world.span[1] <= end and world.realm in names for start, end, names in times)]
    return f"the guard's watch over {'; '.join(alone)}" if alone else None
