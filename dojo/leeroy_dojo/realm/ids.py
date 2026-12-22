"""G1's ids (gates.LoadIds) from the rows a dojo world loaded: install_cata.py's `--sql-out` files, which the dojo keeps
as `<data>/sql/<slug>.sql`. Each row is one `INSERT INTO ... VALUES (...);` line, strings quoted as the installer's
sqlval does ('' for a quote, \\\\ for a backslash, \\n and \\r). Entries are creature_template's and
gameobject_template's, guids creature's and gameobject's, spells spell_dbc's, and scripts every non-empty script name
the rows give the core. `by_source` keeps each table's ids apart (a creature and a gameobject may share a guid);
`load_ids` is their union by kind. A row that does not parse refuses the whole file: G1 must never judge other rows
than the loaded ones. Errors name files and line numbers only."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .gates import LoadIds

NUMBERS = {("creature_template", "entry"): "entries", ("gameobject_template", "entry"): "entries",
           ("creature", "guid"): "guids", ("gameobject", "guid"): "guids", ("spell_dbc", "ID"): "spells"}
SCRIPTS = {("creature_template", "ScriptName"), ("instance_template", "script"),
           ("spell_script_names", "ScriptName"), ("areatrigger_scripts", "ScriptName"),
           ("gameobject_template", "ScriptName"), ("item_template", "ScriptName")}
INSERT = re.compile(r"INSERT INTO `(\w+)` \(((?:`\w+`(?:, )?)+)\) VALUES \((.*)\);")
VALUE = re.compile(r"'(?:[^'\\]|\\.|'')*'|NULL|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


class SqlOutError(ValueError):
    pass


def _values(text: str) -> list[str | int | float | None] | None:
    out, at = [], 0
    while True:
        m = VALUE.match(text, at)
        if not m:
            return None
        token = m.group()
        if token == "NULL":
            out.append(None)
        elif token.startswith("'"):
            body = token[1:-1].replace("''", "'")
            out.append(re.sub(r"\\(.)", lambda e: {"n": "\n", "r": "\r"}.get(e.group(1), e.group(1)), body))
        else:
            out.append(float(token) if any(c in token for c in ".eE") else int(token))
        at = m.end()
        if at == len(text):
            return out
        if not text.startswith(", ", at):
            return None
        at += 2


def rows(path: Path):
    """(table, {column: value}) for every row of one --sql-out file."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise SqlOutError(f"{Path(path).name}: cannot read it ({type(error).__name__})") from None
    found = 0
    for number, line in enumerate(text.splitlines(), 1):
        if not line.startswith("INSERT"):
            continue
        m = INSERT.fullmatch(line)
        columns = re.findall(r"`(\w+)`", m.group(2)) if m else []
        values = _values(m.group(3)) if m else None
        if values is None or len(values) != len(columns):
            raise SqlOutError(f"{Path(path).name} line {number}: not one row as install_cata.py --sql-out writes it")
        found += 1
        yield m.group(1), dict(zip(columns, values))
    if not found:
        raise SqlOutError(f"{Path(path).name}: no rows; not an install_cata.py --sql-out file")


def _read(paths) -> tuple[dict[tuple[str, str], frozenset[int]], frozenset[str]]:
    numbers: dict[tuple[str, str], set[int]] = {source: set() for source in NUMBERS}
    scripts: set[str] = set()
    for path in paths:
        for index, (table, row) in enumerate(rows(path), 1):
            for column, value in row.items():
                if (table, column) in NUMBERS:
                    if not isinstance(value, int) or value <= 0:
                        raise SqlOutError(f"{Path(path).name} row {index}: {table}.{column} is not an id")
                    numbers[(table, column)].add(value)
                if (table, column) in SCRIPTS and isinstance(value, str) and value:
                    scripts.add(value)
    return {source: frozenset(ids) for source, ids in numbers.items()}, frozenset(scripts)


def by_source(paths) -> dict[tuple[str, str], frozenset[int]]:
    """Each (table, column) of NUMBERS with its ids, empty where the files have none."""
    return _read(paths)[0]


def load_ids(paths) -> LoadIds:
    sources, scripts = _read(paths)
    kinds = {kind: frozenset().union(*(ids for source, ids in sources.items() if NUMBERS[source] == kind))
             for kind in ("entries", "guids", "spells")}
    return LoadIds(scripts=scripts, **kinds)


def fingerprints(paths) -> dict[str, str]:
    return {Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
