#!/usr/bin/env python3
"""Writes the Dungeon Finder and Raid Browser rows that keep Northrend open up to level 90.

    python modules/mod-leeroy/tools/level90_lfg.py <LFGDungeons.dbc>            write both SQL files
    python modules/mod-leeroy/tools/level90_lfg.py <LFGDungeons.dbc> --check    exit 1 if a file is not what this writes

It reads the server's own LFGDungeons.dbc and never opens a database. A row in lfgdungeons_dbc replaces the numbers of
the DBC row with the same ID, so each one carries every number the core reads. The server applies every .sql under
data/sql/ by itself, so the rollback lives outside it and is run by hand.
"""
import argparse
import os
import sqlite3
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")
SQL_FILE = os.path.join(DATA, "sql", "db-world", "leeroy_level90_lfg.sql")
ROLLBACK_FILE = os.path.join(DATA, "rollback", "leeroy_level90_lfg_rollback.sql")

TOP_LEVEL = 90
WRATH = 2
DUNGEON, RAID, HEROIC, RANDOM = 1, 2, 5, 6  # TypeID; 4 is an outdoor zone
DBC_FIELDS = 49
# what the core reads (LFGDungeonEntryfmt), and where it sits in the DBC
COLUMNS = {"ID": 0, "Name_Lang_enUS": 1, "MinLevel": 18, "MaxLevel": 19, "Target_Level": 20, "Target_Level_Min": 21,
           "Target_Level_Max": 22, "MapID": 23, "Difficulty": 24, "Flags": 25, "TypeID": 26, "ExpansionLevel": 29,
           "Group_Id": 31}


def read_dbc(path):
    with open(path, "rb") as f:
        data = f.read()
    magic, count, fields, size, _ = struct.unpack_from("<4s4I", data)
    if (magic, fields, size) != (b"WDBC", DBC_FIELDS, 4 * DBC_FIELDS):
        raise ValueError(f"{path} is not a 3.3.5a LFGDungeons.dbc")
    strings = data[20 + count * size:]

    def name(offset):
        return strings[offset:strings.index(b"\0", offset)].decode("utf-8")

    rows = []
    for n in range(count):
        record = struct.unpack_from(f"<{fields}i", data, 20 + n * size)
        row = {column: record[index] for column, index in COLUMNS.items()}
        rows.append({**row, "Name_Lang_enUS": name(row["Name_Lang_enUS"])})
    return rows


def select(rows):
    """Northrend's dungeons, heroics, raids and random entries that end at 80-83, ending at 90 instead."""
    return [{**r, "MaxLevel": TOP_LEVEL} for r in rows if r["ExpansionLevel"] == WRATH
            and r["TypeID"] in (DUNGEON, RAID, HEROIC, RANDOM) and 80 <= r["MaxLevel"] <= 83]


def _value(value):
    return "'" + value.replace("'", "''") + "'" if isinstance(value, str) else str(value)


def write_sql(rows):
    columns = ", ".join(f"`{c}`" for c in COLUMNS)
    lines = [f"({', '.join(_value(r[c]) for c in COLUMNS)})" for r in rows]
    return ("-- Northrend in the Dungeon Finder and Raid Browser up to level 90."
            " Written by modules/mod-leeroy/tools/level90_lfg.py:\n"
            "-- change that, not this file. The client needs the same maximum levels in its own LFGDungeons.dbc.\n"
            "-- Undo: data/rollback/leeroy_level90_lfg_rollback.sql\n\n"
            f"REPLACE INTO `lfgdungeons_dbc` ({columns}) VALUES\n" + ",\n".join(lines) + ";\n")


def rollback_sql(rows):
    return ("-- Undoes leeroy_level90_lfg.sql: without these rows the server goes back to its LFGDungeons.dbc.\n"
            "-- Written by modules/mod-leeroy/tools/level90_lfg.py. Run it by hand with the worldserver stopped,\n"
            "-- after removing leeroy_level90_lfg.sql from data/sql/db-world/, or a later start may apply it again.\n\n"
            f"DELETE FROM `lfgdungeons_dbc` WHERE `ID` IN ({', '.join(str(r['ID']) for r in rows)});\n")


def read_sql(text):
    """{ID: row} of write_sql's output."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE `lfgdungeons_dbc` (%s, PRIMARY KEY (`ID`))" % ", ".join(f"`{c}`" for c in COLUMNS))
    db.executescript(text)
    rows = {r["ID"]: dict(r) for r in db.execute("SELECT * FROM `lfgdungeons_dbc`")}
    db.close()
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dbc", help="the server's LFGDungeons.dbc")
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 if a file is out of date")
    args = parser.parse_args(argv)
    rows = sorted(select(read_dbc(args.dbc)), key=lambda r: r["ID"])
    stale = 0
    for path, text in ((SQL_FILE, write_sql(rows)), (ROLLBACK_FILE, rollback_sql(rows))):
        if args.check:
            current = None
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    current = f.read()
            stale += current != text
            print(("ok    " if current == text else "STALE ") + path)
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"wrote {path} ({len(rows)} rows)")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
