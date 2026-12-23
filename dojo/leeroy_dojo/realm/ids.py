"""G1's ids (gates.LoadIds) from the rows a dojo world loaded: install_cata.py's `--sql-out` files, which the dojo keeps
as `<data>/sql/<slug>.sql`. Each row is one `INSERT INTO ... VALUES (...);` line, strings quoted as the installer's
sqlval does ('' for a quote, \\\\ for a backslash, \\n and \\r). Entries are creature_template's and
gameobject_template's, guids creature's and gameobject's, spells spell_dbc's, and scripts every non-empty script name
the rows give the core. `by_source` keeps each table's ids apart (a creature and a gameobject may share a guid);
`load_ids` is their union by kind. A row that does not parse refuses the whole file: G1 must never judge other rows
than the loaded ones. A spell layer writes its other DBC tables positionally, without a column list: read for some
tables only (`tables`), the others' lines are passed over. A dungeon's layers (`layers`) are read that way through
G1's own tables (ID_TABLES). A script name an UPDATE sets is one of G1's names too (a revised instance script), read as
strictly as a row: only a known script column, never an id, and an UPDATE that touches one in any other shape than
`UPDATE `t` SET `c` = <value>, ... WHERE ...;` refuses the file. Errors name files and line numbers only."""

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
ID_TABLES = frozenset(table for table, _ in NUMBERS) | frozenset(table for table, _ in SCRIPTS)
INSERT = re.compile(r"INSERT INTO `(\w+)` \(((?:`\w+`(?:, )?)+)\) VALUES \((.*)\);")
TABLE = re.compile(r"INSERT INTO `(\w+)`")
VALUE = re.compile(r"'(?:[^'\\]|\\.|'')*'|NULL|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
UPDATED = re.compile(r"UPDATE `(\w+)`")
UPDATE = re.compile(r"UPDATE `(\w+)` SET (.+?) WHERE .+;")
ASSIGN = re.compile(r"`(\w+)` = (" + VALUE.pattern + ")")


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


def rows(path: Path, tables=None):
    """(table, {column: value}) for every row of one --sql-out file, or of its `tables` only."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise SqlOutError(f"{Path(path).name}: cannot read it ({type(error).__name__})") from None
    found = 0
    for number, line in enumerate(text.splitlines(), 1):
        if not line.startswith("INSERT"):
            continue
        if tables is not None and (named := TABLE.match(line)) and named.group(1) not in tables:
            continue
        m = INSERT.fullmatch(line)
        columns = re.findall(r"`(\w+)`", m.group(2)) if m else []
        values = _values(m.group(3)) if m else None
        if values is None or len(values) != len(columns):
            raise SqlOutError(f"{Path(path).name} line {number}: not one row as install_cata.py --sql-out writes it")
        found += 1
        yield m.group(1), dict(zip(columns, values))
    if not found and tables is not None:
        raise SqlOutError(f"{Path(path).name}: no {', '.join(sorted(tables))} rows")
    if not found:
        raise SqlOutError(f"{Path(path).name}: no rows; not an install_cata.py --sql-out file")


def _assignments(text: str) -> list[tuple[str, str]] | None:
    out, at = [], 0
    while True:
        m = ASSIGN.match(text, at)
        if not m:
            return None
        out.append((m.group(1), m.group(2)))
        at = m.end()
        if at == len(text):
            return out
        if not text.startswith(", ", at):
            return None
        at += 2


def updated_scripts(path: Path, tables=None):
    """The script names the file's UPDATEs set in a known script column (of its `tables` only); an UPDATE naming such a
    column in a shape it does not read refuses the file."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise SqlOutError(f"{Path(path).name}: cannot read it ({type(error).__name__})") from None
    for number, line in enumerate(text.splitlines(), 1):
        named = UPDATED.match(line)
        if not named or (tables is not None and named.group(1) not in tables):
            continue
        columns = {column for table, column in SCRIPTS if table == named.group(1)}
        if not columns & set(re.findall(r"`(\w+)`", line[named.end():])):
            continue
        m = UPDATE.fullmatch(line)
        assigned = _assignments(m.group(2)) if m else None
        if assigned is None or any(column in columns and not value.startswith("'") for column, value in assigned):
            raise SqlOutError(f"{Path(path).name} line {number}: not an UPDATE of a script name this reader knows")
        for column, value in assigned:
            if column in columns and (name := _values(value)[0]):
                yield name


def count_rows(path: Path, table: str, where) -> int:
    """How many of the file's `table` rows hold every column value of `where`; a row without one of them is not one."""
    missing = object()
    return sum(all(row.get(column, missing) == value for column, value in where.items())
               for _, row in rows(path, tables={table}))


def _read(paths, tables=None, layers=()) -> tuple[dict[tuple[str, str], frozenset[int]], frozenset[str]]:
    numbers: dict[tuple[str, str], set[int]] = {source: set() for source in NUMBERS}
    scripts: set[str] = set()
    for path, only in [(p, tables) for p in paths] + [(p, ID_TABLES) for p in layers]:
        scripts.update(updated_scripts(path, only))
        for index, (table, row) in enumerate(rows(path, only), 1):
            for column, value in row.items():
                if (table, column) in NUMBERS:
                    if not isinstance(value, int) or value <= 0:
                        raise SqlOutError(f"{Path(path).name} row {index}: {table}.{column} is not an id")
                    numbers[(table, column)].add(value)
                if (table, column) in SCRIPTS and isinstance(value, str) and value:
                    scripts.add(value)
    return {source: frozenset(ids) for source, ids in numbers.items()}, frozenset(scripts)


def by_source(paths, tables=None, layers=()) -> dict[tuple[str, str], frozenset[int]]:
    """Each (table, column) of NUMBERS with its ids, empty where the files have none (or `tables` leaves out)."""
    return _read(paths, tables, layers)[0]


def load_ids(paths, layers=()) -> LoadIds:
    sources, scripts = _read(paths, layers=layers)
    kinds = {kind: frozenset().union(*(ids for source, ids in sources.items() if NUMBERS[source] == kind))
             for kind in ("entries", "guids", "spells")}
    return LoadIds(scripts=scripts, **kinds)


def fingerprints(paths) -> dict[str, str]:
    return {Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
