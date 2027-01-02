"""The parts of a dungeon that go live without a build, in their order: the spells' scale and the map's way out where it
has them, then its packages of rows, with the map files if it brings its own. Each part has an installer that puts it
in and takes it out, in one transaction that it reads back; this makes sure that they are the played ones and that
nothing of this release is left, neither to do nor behind a way back.

Two of the three installers have put in something before this release that stays. So each is asked with the words for
its part alone: without them the same command would take out all the spells, or the map."""
from __future__ import annotations

import ast
import contextlib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Callable

from .approvals import again, Refused
from .rows import STAYS
try:
    import fcntl
except ImportError:  # Windows, where a release runs
    fcntl = None

OPEN = "--go would refuse: "
ONLINE = ("a server that died leaves them marked as online until one has started again: start the servers and stop "
          "them, then the same command")


@contextlib.contextmanager
def holding(path: Path):
    """What an installer gets as its input: an empty file, which it has open from its first moment to its last. So one
    that outlives a killed release is seen, and no note of it can be missing."""
    with path.open("ab+") as file:
        if fcntl:
            fcntl.flock(file, fcntl.LOCK_SH)  # the lock is the open file's, so it goes on with the installer
        yield file


def is_open(path: Path) -> bool:
    """Whether a program has this file open, and not only for a moment, as one that looks through every file does.
    Windows deletes none that somebody has open."""
    try:
        again(lambda: _nobody_has(path))
    except BlockingIOError:
        return True
    except PermissionError as error:
        if getattr(error, "winerror", None) != 32:  # not because of another program
            raise
        return True
    return False


def _nobody_has(path: Path) -> None:
    if fcntl is None:
        path.unlink(missing_ok=True)
    elif path.exists():
        with path.open("rb") as file:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Part:
    """One of them. `of` is the installer's word for it, and `file` the one that its rows were played from."""
    words: list[str] = []  # what every command on it needs

    def __init__(self, of: str, file: str, installer: str, run):
        self.of, self.file, self.installer, self._run = of, file, Path(installer), run

    def said(self, *args) -> subprocess.CompletedProcess:
        return self._run([sys.executable, "-I", str(self.installer), *map(str, args)], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)

    def ask(self, *args) -> list[str]:
        asked = self.said(*args)
        if asked.returncode:
            said = " ".join((asked.stderr.strip() or asked.stdout.strip()).splitlines()[-4:])
            raise Refused([f"{self.file}: {' '.join(map(str, args))}: {said or asked.returncode}"])
        return [line for line in asked.stdout.splitlines() if line.strip()]

    def unclear(self, lines: list[str]) -> Refused:
        return Refused([f"{self.file}: its installer says something else than it used to: {' / '.join(lines)[:400]}"])

    def listed(self, said: str, lines: list[str]) -> list[str]:
        """What an answer has as a list of Python's own."""
        try:
            return [] if said == "none" else list(map(str, ast.literal_eval(said)))
        except (ValueError, SyntaxError, TypeError) as error:
            raise self.unclear(lines) from error

    def note(self) -> str | None:
        """Whose note isn't settled: the installer writes one before it asks MySQL, and until somebody has looked
        nobody knows whether its rows went in."""
        raise NotImplementedError

    def settle(self) -> bool:
        """Its own note, once no mysql.exe runs. Whether its rows had gone in."""
        raise NotImplementedError

    def is_in(self) -> bool:
        raise NotImplementedError

    def left(self) -> tuple[int, list[str]]:
        """How much the installer would still do, and what it says is in its way."""
        raise NotImplementedError

    def changed(self) -> list[Path]:
        """Its own files that aren't what it had put there: its way back would leave them."""
        return []

    def stays(self) -> list[str]:
        """What a way back leaves, each of which has a right to stay."""
        return []


class Package(Part):
    def __init__(self, *args):
        super().__init__(*args)
        self.words = [self.of]

    def _ledger(self) -> tuple[str | None, list[dict], dict[str, tuple[str, list[str]]]]:
        """The package of the note, this one's rows, and its files, each with the hash and the owners of its entry. An
        entry is written before its file is there, and stays until a way back is through with all of them."""
        try:
            ledger = json.loads("\n".join(self.ask("--status")))
            note = ledger["pending"]["slug"] if ledger["pending"] else None
            rows = [row for table in ledger["rows"].values() for row in table.values() if self.of in row["owners"]]
            files = {path: (file["sha256"], file["owners"]) for path, file in ledger["files"].items()}
            return note, rows, {path: of for path, of in files.items() if self.of in of[1]}
        except (ValueError, LookupError, TypeError, AttributeError) as error:
            raise Refused([f"{self.file}: the installer's ledger can't be read ({type(error).__name__})"]) from error

    def note(self) -> str | None:
        return self._ledger()[0]

    def settle(self) -> bool:
        live = self.said("--clear-pending")
        if went := bool(live.returncode) and "rows are live" in live.stderr:
            self.ask(self.of, "--go")
        else:
            self.ask("--clear-pending", "--go")
        return went

    def is_in(self) -> bool:
        _, rows, files = self._ledger()
        return bool(rows or files)

    def left(self) -> tuple[int, list[str]]:
        """A file that another dungeon has brought counts until it is noted as this one's as well. One that nobody is
        noted for ('identical') never will be, so it doesn't."""
        lines = self.ask(self.of)
        found = [line for line in lines if re.match("server data:|CONFLICT|problems|dry run", line)]
        said = re.fullmatch(
            r"server data: (?:none staged yet .*|\d+ staged files -> .*: \{'new': (\d+), 'shared': (\d+), "
            r"'ours': \d+, 'identical': \d+, 'CONFLICT': \d+\})\n((?:.*\n)?CONFLICT \d+)\n"
            r"problems: (none|\[.*\])\ndry run: .*, copy \d+ files, then run (\d+) statements in one "
            r"transaction:", "\n".join(found))
        if said is None:
            raise self.unclear(found or lines)
        new, shared, conflicts, problems, statements = said.groups()
        if conflicts != "CONFLICT 0":
            raise Refused([f"{self.file}: {conflicts}"])
        return int(new or 0) + int(shared or 0) + int(statements), self.listed(problems, lines)

    def changed(self) -> list[Path]:
        """Its own count of the files that it keeps holds those that are missing, too, as after a copy that broke off.
        So each file is looked at here."""
        return [Path(path) for path, (sha, owners) in self._ledger()[2].items()
                if owners == [self.of] and Path(path).is_file() and _sha(Path(path)) != sha]

    def stays(self) -> list[str]:
        said = re.search(r"(?m)^  kept: (none|\[.*\])\n  files: delete \d+, keep \d+ ",
                         "\n".join(lines := self.ask(self.of, "--rollback")))
        if said is None:
            raise self.unclear(lines)
        kept = self.listed(said[1], lines)
        if bad := [row for row in kept if not STAYS.search(row)]:
            raise Refused([f"{self.file}: {row}" for row in bad])
        shared = sum(len(owners) > 1 for _, owners in self._ledger()[2].values())
        return [*kept, *[f"{shared} files that another dungeon has too"] * bool(shared)]


class Scale(Part):
    """The size of the spells' numbers. Only the server reads it."""
    SAYS = re.compile(r"revise (to|back from) ([\d.]+).*: \d+ effects of \d+ spells \([^)]*\); (\d+) cells to UPDATE, "
                      r"\d+ already there(?:; (.*))?")

    def __init__(self, *args):
        super().__init__(*args)
        self.words = ["--revise-scale", self.of]

    def note(self) -> str | None:
        lines = self.ask("--clear-pending")
        if lines == ["pending note: 0 ids live (go into the ledger), 0 not live", "revise note: none",
                     "nothing to clear"]:
            return None
        return self.file

    def settle(self) -> bool:
        return not any("dropped" in line for line in self.ask("--clear-pending", "--go"))

    def _planned(self, way: str, *more) -> tuple[int, list[str]]:
        lines = self.ask(*self.words, *more)
        said = self.SAYS.fullmatch(lines[0]) if len(lines) == 2 and lines[1].startswith("dry run: ") else None
        if said is None or said[1] != way or said[2] != self.of:
            raise self.unclear(lines)
        return int(said[3]), [said[4]] if said[4] else []

    def is_in(self) -> bool:
        if self.ask(*self.words, "--rollback") == ["no scale revise is applied: nothing to put back"]:
            return False
        return bool(self._planned("back from", "--rollback"))

    def left(self) -> tuple[int, list[str]]:
        return self._planned("to")

    def stays(self) -> list[str]:
        if bad := self._planned("back from", "--rollback")[1]:
            raise Refused([f"{self.file}: {why}" for why in bad])
        return []


class Exit(Part):
    """Where the map lets people out, and the map's own script. The map is live already."""
    words = ["--revise-exit"]

    def note(self) -> str | None:
        return None if self.ask("--clear-pending") == ["nothing to clear"] else self.file

    def settle(self) -> bool:
        return any(line.endswith("read back: applied") for line in self.ask("--clear-pending", "--go"))

    def _said(self, *more) -> tuple[list[str], list[str]]:
        lines = self.ask(*self.words, *more)
        return ([line for line in lines if not line.startswith(OPEN)],
                [line.removeprefix(OPEN) for line in lines if line.startswith(OPEN)])

    def is_in(self) -> bool:
        lines, _ = self._said("--rollback")
        if lines[1:] == ["no revise applied: nothing to roll back"]:
            return False
        if not lines[1:] or not re.match("revise applied .*; back to ", lines[1]):
            raise self.unclear(lines)
        return True

    def left(self) -> tuple[int, list[str]]:
        lines, bad = self._said()
        if len(lines) == 2 and re.fullmatch("revise applied .*; nothing to do", lines[1]):
            return 0, bad
        updates = [line for line in lines if line.startswith("UPDATE ")]
        if not updates or not any(re.match("dry run: .* run in one transaction:$", line) for line in lines):
            raise self.unclear(lines)
        return len(updates), bad

    def stays(self) -> list[str]:
        if bad := self._said("--rollback")[1]:
            raise Refused([f"{self.file}: {why}" for why in bad])
        return []


KINDS = dict(package=Package, scale=Scale, exit=Exit)


class Parts:
    def __init__(self, named: list[dict], played, folder: Path, run=subprocess.run):
        """`named`: the settings' parts, in the order in which they go in. `played`: the report's `sql`, the name and
        the hash of each file that the realm was loaded from."""
        self.parts = [KINDS[part["kind"]](part["of"], part["file"], part["installer"], run) for part in named]
        self.played, self.folder = played, Path(folder)

    def write(self) -> dict[str, str]:
        """The file of each part, as its installer writes it now, and its hash."""
        self.folder.mkdir(parents=True, exist_ok=True)
        return {part.file: self._written(part) for part in self.parts}

    def _written(self, part: Part) -> str:
        part.ask(*part.words, "--sql-out", file := self.folder / part.file)
        return _sha(file)

    def _same(self, part: Part) -> None:
        if (found := self._written(part)) != self.played[part.file]:
            raise Refused([f"{part.file}: its installer writes the sha256 {found}, so it is not the played one"])

    def look(self) -> dict[str, list[str]]:
        """Every part is the played one and not in yet. What each installer says is in its way."""
        if not isinstance(self.played, dict) or self.played.keys() != {part.file for part in self.parts}:
            raise Refused([f"the report names other files than {', '.join(part.file for part in self.parts)}"])
        self.folder.mkdir(parents=True, exist_ok=True)
        for part in self.parts:
            if note := part.note():
                raise Refused([f"{part.file}: the installer's note on {note} isn't settled: its --clear-pending says "
                               "what it is"])
            if part.is_in():
                raise Refused([f"{part.file}: it is in already"])
        found = {}
        for part in self.parts:
            self._same(part)
            count, found[part.file] = part.left()
            print(f"{part.file}: {count} to do" + "".join(f"\n  {part.file}: {why}" for why in found[part.file]))
        return found

    def check(self, known: dict[str, list[str]] | None = None) -> None:
        """`known`: what the installers said on the copy before anything was in, where every part went in after it. A
        part may say that it needs an earlier one."""
        found = self.look()
        if known is not None and (bad := [f"{file}: {why}, which the copy didn't say" for file, said in found.items()
                                          for why in said if why not in known.get(file, [])]):
            raise Refused(bad)

    def put(self, after: Callable[[], None] = lambda: None) -> None:
        """`after`: what follows each part that went in."""
        self.look()
        for part in self.parts:
            self._same(part)
            part.ask(*part.words, "--go")
            count, bad = part.left()
            if count or bad:
                raise Refused([f"{part.file}: it said nothing, but there is {count} left to do"
                               + "".join(f"; {why}" for why in bad)])
            after()
            print(f"{part.file}: in")

    def left(self) -> int:
        """How much the installers would still do. What is in the way of one counts as well."""
        return sum(count + len(bad) for count, bad in (part.left() for part in self.parts))

    def still_in(self) -> list[str]:
        """By the installers' records."""
        return [part.file for part in self.parts if part.is_in()]

    def take_out(self, mysql_runs: Callable[[], bool], torn: Callable[[Path], bool] = lambda path: False,
                 after: Callable[[], None] = lambda: None) -> None:
        """`torn`: whether nobody can need such a file, which isn't what was put there. `after`: what follows each part
        that came out."""
        for part in self.parts:  # before a note is settled: that may copy the files again, and would meet a CONFLICT
            self._clear(part, torn)
        for part in self.parts:
            self._settle(part, mysql_runs)
        for part in reversed(self.parts):
            if part.is_in():
                print("\n".join([f"{part.file}: goes", *(f"  stays: {row}" for row in part.stays())]))
                try:
                    part.ask(*part.words, "--rollback", "--go")
                except Refused as error:
                    raise Refused([*error.reasons, *[ONLINE] * ("owner is online" in str(error))]) from error
                if part.is_in():
                    raise Refused([f"{part.file}: the way back said nothing, but it is still in"])
                after()
            print(f"{part.file}: out")

    def _clear(self, part: Part, torn: Callable[[Path], bool]) -> None:
        changed = part.changed()
        if bad := [path for path in changed if not torn(path)]:
            raise Refused([f"{part.file}: {path} was changed since and would stay: if nobody needs it as it is, delete "
                           "it, then the same command" for path in bad])
        for path in changed:
            path.unlink()
            print(f"{part.file}: {path} goes: it isn't what was put there, and no server has read it")

    def _settle(self, part: Part, mysql_runs: Callable[[], bool]) -> None:
        if not (note := part.note()):
            return
        if isinstance(part, Package) and note != part.of:
            if note in (other.of for other in self.parts):
                return  # settled when that one's turn comes
            raise Refused([f"{part.file}: the installer's note on {note} isn't settled, and it isn't this release's"])
        if mysql_runs():
            raise Refused([f"the installer's note on {part.file} isn't settled, and a mysql.exe still runs that may be "
                           "putting its rows in: the same command goes on once it has ended"])
        try:
            went = part.settle()
        except Refused as error:  # a package copies its files again after the note, and a full disk ends that
            raise Refused([*error.reasons, "the note may be settled by now: once what it says is out of the way, the "
                           "same command goes on"]) from error
        print(f"the installer's note on {part.file} is settled: what it had asked MySQL for "
              + ("was done" if went else "was not done"))
