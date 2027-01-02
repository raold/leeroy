"""Two dumps of one database, compared table by table: what a release put in, and whether its way back took all of it
out again. It reads the files that mysqldump writes, since MySQL's own checksum of a table says another thing of the
same rows once they were loaded from a dump."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

from .approvals import Refused

# Each row stands in a line that begins with INSERT, and a line break in a text is written as \\n there.
PART = re.compile(rb"^-- (?:Table structure for table|(?:Temporary|Final) view structure for view) `([^`]+)`\s*$"
                  rb"|^-- Dumping (events|routines) for database ")
COUNTER = re.compile(rb" AUTO_INCREMENT=\d+")  # the next free number, which no way back turns back


def read(path: Path) -> dict[str, str]:
    """A hash of each table's columns and rows, by the table's name."""
    found, name, last, of = {}, None, b"", None
    with Path(path).open("rb") as file:
        for line in file:
            last = line if line.strip() else last
            if line.startswith(b"--"):
                if not (begins := PART.match(line)):
                    continue
                if of:
                    found[name] = of.hexdigest()
                name = (begins[1] or b"the " + begins[2]).decode("utf-8")
                if name in found:
                    raise Refused([f"{path}: {name} stands in it twice"])
                of = hashlib.sha256()
            elif of:
                line = line.rstrip(b"\r\n") + b"\n"
                of.update(COUNTER.sub(b"", line) if line.startswith(b") ENGINE=") else line)
    if of:
        found[name] = of.hexdigest()
    if not last.startswith(b"-- Dump completed") or not any(not name.startswith("the ") for name in found):
        raise Refused([f"{path} is no whole dump of a database"])
    return found


def differ(before: dict[str, str], after: dict[str, str]) -> dict[str, str]:
    """How each table that isn't the same changed."""
    return {name: "new" if name not in before else "gone" if name not in after else "changed"
            for name in sorted(before.keys() | after.keys()) if before.get(name) != after.get(name)}
