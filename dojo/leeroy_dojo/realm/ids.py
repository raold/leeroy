"""G1's ids (gates.LoadIds) from the rows a dojo world loaded: install_cata.py's `--sql-out` files, which the dojo keeps
as `<data>/sql/<slug>.sql`. Each row is one `INSERT INTO ... VALUES (...);` line, strings quoted as the installer's
sqlval does ('' for a quote, \\\\ for a backslash, \\n and \\r). Entries are creature_template's and
gameobject_template's, guids creature's and gameobject's, spells spell_dbc's, and scripts every non-empty script name
the rows give the core. `by_source` keeps each table's ids apart (a creature and a gameobject may share a guid);
`load_ids` is their union by kind. A row that does not parse refuses the whole file: G1 must never judge other rows
than the loaded ones. A spell layer writes its other DBC tables positionally, without a column list: read for some
tables only (`tables`), the others' lines are passed over. A dungeon's layers (`layers`) are read that way through
G1's own tables (ID_TABLES). A script name an UPDATE sets is one of G1's names too (a revised instance script):
detected broadly, read narrowly (#723 r1 I1, r2 M2). Comment lines (`--`, `#`) aside, a line left with a quote open (a
literal over two lines) refuses the file; a quote inside a backticked identifier opens no string. Any line holding
UPDATE, in any case, outside quoted literals, that names a script table or column, does not end at its `;` (a trailing
`--` comment included), holds a second statement or names a qualified table must read as
`UPDATE `t` SET `c` = <value>, ... WHERE ...;` with each script column's value quoted, or it refuses the file, even
when it sets no script. Only a known script column gives a name, and an UPDATE never gives an id. The reader is
stricter than the installers need, so an annotated or hand-edited UPDATE fails loudly. Errors name files and line
numbers only."""

from __future__ import annotations

import hashlib
import re
import struct
from pathlib import Path

from .gates import LoadIds

NUMBERS = {("creature_template", "entry"): "entries", ("gameobject_template", "entry"): "entries",
           ("creature", "guid"): "guids", ("gameobject", "guid"): "guids", ("spell_dbc", "ID"): "spells"}
SCRIPTS = {("creature_template", "ScriptName"), ("instance_template", "script"),
           ("spell_script_names", "ScriptName"), ("areatrigger_scripts", "ScriptName"),
           ("gameobject_template", "ScriptName"), ("item_template", "ScriptName")}
ID_TABLES = frozenset(table for table, _ in NUMBERS) | frozenset(table for table, _ in SCRIPTS)
# What the core hurts a unit with under the spell's own id, so that an observer sees it. Not environmental damage (7):
# on a player it names no spell.
DAMAGE_EFFECTS = frozenset((2, 9, 17, 31, 58, 62, 121))  # school, health leech, power burn, the four of weapons
DAMAGE_AURAS = frozenset((3, 43, 53, 89, 162))  # periodic, on a proc, leech, periodic by percent, power burn
# The effects that apply their aura, by the core's SpellEffectInfo::IsAura: a plain one, a persistent area's, and the
# area auras of a party, a raid, a pet, friends, enemies and an owner. Under any other the aura's column is a leftover.
AURA_EFFECTS = frozenset((6, 27, 35, 65, 119, 128, 129, 143))
SPELL_COLUMNS = {name.lower(): name for i in (1, 2, 3) for name in ("ID", f"Effect_{i}", f"EffectAura_{i}")}
# The original game's Spell.dbc: a header, 234 fields of 4 bytes a spell, then the strings. The fields read here are its
# SpellEntry's Id, Effect[3] and EffectApplyAuraName[3] (the core's DBCStructure.h).
SPELL_DBC = "Spell.dbc"
DBC_HEADER, DBC_FIELDS = struct.Struct("<4s4I"), 234
DBC_COLUMNS = {f"Effect_{i}": 70 + i for i in (1, 2, 3)} | {f"EffectAura_{i}": 94 + i for i in (1, 2, 3)}
INSERT = re.compile(r"INSERT INTO `(\w+)` \(((?:`\w+`(?:, )?)+)\) VALUES \((.*)\);")
TABLE = re.compile(r"INSERT INTO `(\w+)`")
VALUE = re.compile(r"'(?:[^'\\]|\\.|'')*'|NULL|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
TOKEN = re.compile(r"(`[^`]*`)|'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"")  # an identifier, or a literal
IDENTIFIER = re.compile(r"`[^`]*`")
STATEMENT = re.compile(r"\bUPDATE\b", re.I)
SCRIPT_WORD = re.compile(r"\b(?:" + "|".join(sorted({name for pair in SCRIPTS for name in pair})) + r")\b", re.I)
QUALIFIED = re.compile(r"\bUPDATE\s+`?\w+`?\s*\.", re.I)
UPDATE = re.compile(r"UPDATE `(\w+)` SET (.+?) WHERE [^;]+;")
SPELL_UPDATE = re.compile(r"UPDATE `spell_dbc` SET (.+) WHERE `ID` = (\d+);")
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


def updated_scripts(path: Path):
    """The script names the file's UPDATEs set in a known script column. Comment lines aside, a line with a quote left
    open refuses the file, and so does a line holding UPDATE (outside its literals) that names a script table or
    column, does not end at its `;`, holds a second statement or names a qualified table, and is not one canonical
    UPDATE."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise SqlOutError(f"{Path(path).name}: cannot read it ({type(error).__name__})") from None
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("--", "#")):
            continue
        bare = TOKEN.sub(lambda m: m.group(1) or " 0 ", line).rstrip()  # identifiers kept, each literal blanked
        if any(quote in IDENTIFIER.sub("", bare) for quote in "'\""):
            raise SqlOutError(f"{Path(path).name} line {number}: a quote left open; not one statement a line")
        if not STATEMENT.search(bare):
            continue
        single = bare.endswith(";") and ";" not in bare[:-1]
        if single and not SCRIPT_WORD.search(bare) and not QUALIFIED.search(bare):
            continue
        m = UPDATE.fullmatch(line) if single else None
        columns = {column for table, column in SCRIPTS if m and table == m.group(1)}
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


def _spell_updates(path: Path):
    """(spell, {column: value}) for every UPDATE of spell_dbc in the file. One that does not set plain values on one
    spell refuses the file, and so does one that names a column read here in another case, which MySQL takes for the
    same. They are applied after the file's rows, so any other statement on spell_dbc after one refuses it too."""
    updated = False
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith(("--", "#")) or "spell_dbc" not in line.lower():
            continue
        bare = TOKEN.sub(lambda m: m.group(1) or " 0 ", line)
        if "spell_dbc" not in bare.lower():
            continue
        if not STATEMENT.search(bare):
            if updated:
                raise SqlOutError(f"{Path(path).name} line {number}: a spell_dbc statement after an UPDATE of it")
            continue
        updated = True
        m = SPELL_UPDATE.fullmatch(line)
        assigned = _assignments(m.group(1)) if m else None
        if assigned is None or any(SPELL_COLUMNS.get(column.lower(), column) != column for column, _ in assigned):
            raise SqlOutError(f"{Path(path).name} line {number}: not an UPDATE of one spell_dbc row this reader knows")
        yield int(m.group(2)), {column: _values(value)[0] for column, value in assigned}


def _original_spells(path, spells) -> dict[int, dict[str, int]]:
    """{spell: its effects and auras} in a Spell.dbc, for those of `spells` it holds."""
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise SqlOutError(f"{SPELL_DBC}: cannot read it ({type(error).__name__})") from None
    size, start = 4 * DBC_FIELDS, DBC_HEADER.size
    magic, count, *shape, strings = DBC_HEADER.unpack_from(data) if len(data) >= start else (b"", 0, 0, 0, 0)
    if magic != b"WDBC" or shape != [DBC_FIELDS, size] or len(data) != start + count * size + strings:
        raise SqlOutError(f"{SPELL_DBC}: not a whole 3.3.5a {SPELL_DBC}")
    out = {}
    for at in range(start, start + count * size, size):
        number, = struct.unpack_from("<I", data, at)
        if number in spells:
            out[number] = {c: struct.unpack_from("<I", data, at + 4 * n)[0] for c, n in DBC_COLUMNS.items()}
    return out


def _does_damage(row) -> bool:
    return any(row.get(f"Effect_{i}") in DAMAGE_EFFECTS
               or row.get(f"Effect_{i}") in AURA_EFFECTS and row.get(f"EffectAura_{i}") in DAMAGE_AURAS
               for i in (1, 2, 3))


def hit_spells(paths, layers, spells, original) -> tuple[dict[int, str], dict[int, str]]:
    """The layer each of `spells` was read from, by its file's name, and why each that nobody can be hit by is so. The
    files and then the spell layers, each with its UPDATEs, lie over the world's own Spell.dbc, `original`, as the core
    lays them: a column a row leaves out, or sets to NULL, keeps the original's value. One that only triggers the spell
    that hurts does no damage: nobody is ever hit by it."""
    first = _original_spells(original, spells)
    held, layer, why = dict(first), dict.fromkeys(first, SPELL_DBC), {}
    for path, only in [(Path(p), None) for p in paths] + [(Path(p), {"spell_dbc"}) for p in layers]:
        for table, row in rows(path, only):
            if table != "spell_dbc":
                continue
            if any(SPELL_COLUMNS.get(column.lower(), column) != column for column in row):
                raise SqlOutError(f"{path.name}: a spell_dbc row names a column in another case")
            if (spell := row.get("ID")) in spells:
                held[spell] = first.get(spell, {}) | {c: v for c, v in row.items() if v is not None}
                layer[spell] = path.name
        for spell, changed in _spell_updates(path):
            if spell not in spells:
                continue
            if layer.get(spell, SPELL_DBC) == SPELL_DBC:
                why[spell] = f"is updated in {path.name} without a row of its own"
                continue
            held[spell] |= {c: first.get(spell, {}).get(c) if v is None else v for c, v in changed.items()}
            layer[spell] = path.name
    for spell in sorted(set(spells) - set(why)):
        if spell not in held:
            why[spell] = f"is neither in its --sql-out files nor in {SPELL_DBC}"
        elif not _does_damage(held[spell]):
            why[spell] = f"does no damage ({layer[spell]})"
    return layer, dict(sorted(why.items()))


def _read(paths, tables=None, layers=()) -> tuple[dict[tuple[str, str], frozenset[int]], frozenset[str]]:
    numbers: dict[tuple[str, str], set[int]] = {source: set() for source in NUMBERS}
    scripts: set[str] = set()
    for path, only in [(p, tables) for p in paths] + [(p, ID_TABLES) for p in layers]:
        scripts.update(updated_scripts(path))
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
