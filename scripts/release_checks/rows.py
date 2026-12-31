"""The dungeon's rows in live's world database. Its own installer puts them in and takes them out, each time in one
transaction that it reads back; this makes sure that they are the judged ones, again right before each time.

The map is live already and only gets its script. The way back leaves that set: the old server says at its start that it
has no such script, and nothing else comes of it, while the installer's own way back would take the whole map out."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Callable

from .approvals import Refused

STAYS = re.compile(r"\((?:shared with .*|gone already)\)$")  # rows that live had before, or that nobody has


class Rows:
    def __init__(self, installer: Path, map_slug: str, creatures: str, judged, folder: Path, run=subprocess.run):
        """`judged`: the report's `sql`, the name and hash of each file that the judged world was loaded from."""
        self.installer, self.folder, self._run = Path(installer), Path(folder), run
        self.map, self.creatures, self.judged = map_slug, creatures, judged

    def _ask(self, slug: str, *args) -> str:
        asked = self._run([sys.executable, "-I", str(self.installer), *([slug] if slug else []), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        if asked.returncode:
            said = " ".join((asked.stderr.strip() or asked.stdout.strip()).splitlines()[-4:])
            raise Refused([f"{slug or 'the installer'} {' '.join(map(str, args))}: {said or asked.returncode}"])
        return asked.stdout

    def _creatures_in(self) -> bool:
        """Whether the installer's ledger has them in. A note that isn't settled may stand for rows nobody counted."""
        try:
            ledger = json.loads(self._ask("", "--status"))
            pending = ledger["pending"]
            owners = {owner for rows in ledger["rows"].values() for row in rows.values() for owner in row["owners"]}
        except (ValueError, LookupError, TypeError, AttributeError) as error:
            raise Refused([f"the installer's ledger can't be read ({type(error).__name__})"]) from error
        if pending:
            raise Refused([f"the installer's note on {pending} isn't settled: its own `<slug> --go` does that first"])
        return self.creatures in owners

    def _same(self, slug: str) -> None:
        if not isinstance(self.judged, dict) or self.judged.keys() != {f"{self.map}.sql", f"{self.creatures}.sql"}:
            raise Refused([f"the report names other files than {self.map}.sql and {self.creatures}.sql"])
        self.folder.mkdir(parents=True, exist_ok=True)
        self._ask(slug, "--sql-out", file := self.folder / f"{slug}.sql")
        if (found := hashlib.sha256(file.read_bytes()).hexdigest()) != self.judged[file.name]:
            raise Refused([f"{slug}: its package has the sha256 {found}, so it is not the judged one"])

    def _left(self, slug: str) -> int:
        """How many statements the installer would run, by its dry run."""
        said = self._ask(slug, *(["--revise"] if slug == self.map else []))
        *before, last = re.findall(r"(?m)^(?:CONFLICT|problems|dry run).*$", said) or [""]
        run = re.search(r"^dry run: .*\brun (\d+) statements\b", last)
        if not run or before != ["CONFLICT 0", "problems: none"]:
            raise Refused([f"{slug}: {' '.join([*before, last]).strip() or 'no dry run'}"])
        print(f"{slug}: {run[0].removeprefix('dry run: ').rstrip(':')}")
        return int(run[1])

    def left(self) -> int:
        """How many statements the installer would still run for both."""
        return self._left(self.map) + self._left(self.creatures)

    def check(self) -> None:
        """The judged package, not in yet, with nothing in its way."""
        if self._creatures_in():
            raise Refused([f"{self.creatures}: these creatures are in already"])
        for slug in (self.map, self.creatures):
            self._same(slug)
            self._left(slug)

    def put(self) -> None:
        self.check()
        for slug, more in ((self.map, ["--revise"]), (self.creatures, [])):
            self._same(slug)
            self._ask(slug, *more, "--go")
            if left := self._left(slug):
                raise Refused([f"{slug}: it said nothing, but there is {left} statement{'s' * (left > 1)} left to run"])

    def take_out(self, mysql_runs: Callable[[], bool]) -> None:
        if self._creatures_in():
            said = re.search(r"(?m)^  kept: (none|\[.*\])$", self._ask(self.creatures, "--rollback"))
            if said is None:
                raise Refused([f"{self.creatures}: its way back doesn't say what would stay"])
            kept = [] if said[1] == "none" else ast.literal_eval(said[1])
            if bad := [row for row in kept if not STAYS.search(row)]:
                raise Refused([f"{self.creatures}: these would stay: {'; '.join(bad)}"])
            print("\n".join(f"stays: {row}" for row in kept) or f"{self.creatures}: every row goes")
            self._ask(self.creatures, "--rollback", "--go")
            if self._creatures_in():
                raise Refused([f"{self.creatures}: the way back said nothing, but they are still in"])
        print(f"{self.creatures}: out. {self.map}: the map's script stays set")
