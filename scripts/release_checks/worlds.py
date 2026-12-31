"""How the worlds behind a run ended, and whether the machine's guard watched them.

No report says that a world crashed. The core writes "Halting process..." before it unloads the maps, and a world has
crashed after that line (2026-12-24); its last word is the close of its auth database. So every world's output is read,
in the logs folder of the realm that the run's own report names, and the log that the run kept of each."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import NamedTuple

from .approvals import Files, Need, Needs

UP = re.compile(rb"WORLD: World Initialized In \d+ Minutes \d+ Seconds")
HALTING = re.compile(rb"^Halting process\.\.\.\s*$", re.M)
CLOSED = re.compile(rb"^All connections on DatabasePool '\w+_auth' closed\.\s*$", re.M)
STAMP = "%Y%m%d_%H%M%S"
OUTPUT = re.compile(r"worldserver-(\d{8}_\d{6})\.out")
FOLDER = re.compile(r"\d{8}_\d{6}")
TIME = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"
WATCHED = re.compile(rf"watched from ({TIME}) to ({TIME}): (.+)")


class World(NamedTuple):
    file: str  # its output, or the log kept of it with the run's folder
    sha: str
    up: bool  # it came up
    ended: bool  # in order
    began: str = ""  # as the output's name says it
    last: float = 0.0  # when its output was last written


def _read(files: Files, path: Path, name: str, **more) -> World:
    data = files.read(path)
    halting = HALTING.search(data)
    return World(name, files.sha(path), bool(UP.search(data)),
                 bool(halting and CLOSED.search(data, halting.end())), **more)


def logs(report: dict) -> Path:
    """The realm's own, beside the layout that the run's preflight names."""
    folder = Path(report["preflight"]["layout"]).parent / "logs"
    if not folder.is_dir():
        raise ValueError(f"its realm has no logs folder {folder}")
    return folder


def of(files: Files, run: Path, folder: Path, sessions=()) -> list[World]:
    """Every world that began in the run's time, whoever started it: from the run's own folder, or one of its sessions,
    to the next run's folder. Sets that go on after a break run on beside later folders."""
    later = sorted(path.name[:15] for path in run.parent.iterdir() if path.name != run.name and FOLDER.match(path.name))
    spans = [(start, next((name for name in later if name > start), "9")) for start in (run.name[:15], *sessions)]
    return [_read(files, path, path.name, began=name[1], last=path.stat().st_mtime)
            for path in sorted(folder.glob("worldserver-*.out")) if (name := OUTPUT.fullmatch(path.name))
            and any(start <= name[1] < end for start, end in spans)]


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


def ended(found: list[World], run: Path) -> tuple[list[str], Needs]:
    """What stands against these worlds of a run: one that ended while it started, in order or not, which nobody can
    sign, and what each crash needs, its cause signed by the PM."""
    return ([f"{run.name}: {world.file} ended while it started, and nobody can sign that" for world in found
             if not world.up],
            {("crash", world.file, world.sha): Need(f"a world of {run.name} that did not end in order")
             for world in found if world.up and not world.ended})


def unwatched(spans: list[World], instance: str, _path: Path, data: bytes) -> str | None:
    """What this output of the guard's `covered` lacks to show that it watched each of these worlds from its start to
    its end."""
    lines = [line for line in data.decode("utf-8", "replace").split("\n") if line.strip()]
    said = [WATCHED.fullmatch(line.strip()) for line in lines]
    if not all(said):
        return "the word of the guard's `covered` alone, that it watched"
    times = [(datetime.fromisoformat(one[1]), datetime.fromisoformat(one[2])) for one in said
             if instance in one[3].split(", ")]
    for world in spans:
        first, last = datetime.strptime(world.began, STAMP), datetime.fromtimestamp(int(world.last))
        if not any(start <= first and last <= end for start, end in times):
            return f"the guard's watch over {instance}'s {world.file}, {first} to {last}"
    return None
