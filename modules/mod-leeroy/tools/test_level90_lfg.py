"""Tests for level90_lfg.py. They run the committed SQL on an in-memory SQLite table; no MySQL and no DBC needed."""
import os
import sqlite3
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import level90_lfg as lfg  # noqa: E402

IDS = sorted([46, 159, *range(202, 222), *range(223, 228), *range(237, 258), 261, 262, 279, 280, 293, 294])
# mod-individual-progression's own rows; nothing here may touch them
OTHERS = [(1000, "Onyxia's Lair (Vanilla)", 60, 83), (1001, "Naxxramas (Vanilla)", 60, 83)]


def text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def database():
    db = sqlite3.connect(":memory:")
    columns = ", ".join(f"`{c}`" for c in lfg.COLUMNS)
    db.execute(f"CREATE TABLE `lfgdungeons_dbc` ({columns}, PRIMARY KEY (`ID`))")
    db.executemany("INSERT INTO `lfgdungeons_dbc` (`ID`, `Name_Lang_enUS`, `MinLevel`, `MaxLevel`)"
                   " VALUES (?, ?, ?, ?)", OTHERS)
    return db


def everything(db):
    return db.execute("SELECT * FROM `lfgdungeons_dbc` ORDER BY `ID`").fetchall()


def dungeon(**changes):
    row = {"ID": 1, "Name_Lang_enUS": "Made-up Keep", "MinLevel": 80, "MaxLevel": 83, "Target_Level": 80,
           "Target_Level_Min": 80, "Target_Level_Max": 83, "MapID": 1, "Difficulty": 1, "Flags": 3, "TypeID": 5,
           "ExpansionLevel": 2, "Group_Id": 5}
    return {**row, **changes}


class CommittedSql(unittest.TestCase):
    def setUp(self):
        self.sql = text(lfg.SQL_FILE)
        self.rows = lfg.read_sql(self.sql)

    def test_exactly_the_54_rows(self):
        self.assertEqual(54, len(IDS))
        self.assertEqual(IDS, sorted(self.rows))

    def test_every_row_ends_at_90(self):
        for i, row in self.rows.items():
            self.assertEqual(90, row["MaxLevel"], i)
            self.assertLessEqual(row["MinLevel"], 80, i)
            self.assertEqual(2, row["ExpansionLevel"], i)
            self.assertIn(row["TypeID"], (1, 2, 5, 6), i)
            self.assertNotEqual(0, row["Group_Id"], i)

    def test_rows_that_matter_most(self):
        random_normal, random_heroic, icecrown25 = self.rows[261], self.rows[262], self.rows[280]
        self.assertEqual((69, 6, 4), tuple(random_normal[c] for c in ("MinLevel", "TypeID", "Group_Id")))
        self.assertEqual((80, 6, 5), tuple(random_heroic[c] for c in ("MinLevel", "TypeID", "Group_Id")))
        self.assertEqual((631, 1, 2), tuple(icecrown25[c] for c in ("MapID", "Difficulty", "TypeID")))
        self.assertEqual("Ahn'kahet: The Old Kingdom", self.rows[218]["Name_Lang_enUS"])

    def test_running_it_twice_changes_nothing(self):
        db = database()
        db.executescript(self.sql)
        once = everything(db)
        db.executescript(self.sql)
        self.assertEqual(once, everything(db))
        self.assertEqual(54 + len(OTHERS), len(once))

    def test_rollback_leaves_other_rows(self):
        db = database()
        before = everything(db)
        db.executescript(self.sql)
        db.executescript(text(lfg.ROLLBACK_FILE))
        self.assertEqual(before, everything(db))

    def test_the_server_never_applies_the_rollback(self):
        self.assertNotIn("sql", os.path.relpath(os.path.dirname(lfg.ROLLBACK_FILE), lfg.DATA).split(os.sep))

    def test_the_files_are_as_the_generator_writes_them(self):
        rows = [self.rows[i] for i in sorted(self.rows)]
        self.assertEqual(self.sql, lfg.write_sql(rows))
        self.assertEqual(text(lfg.ROLLBACK_FILE), lfg.rollback_sql(rows))


class Rule(unittest.TestCase):
    def test_only_the_maximum_changes(self):
        for end in (80, 81, 83):
            row = dungeon(MaxLevel=end)
            self.assertEqual([{**row, "MaxLevel": 90}], lfg.select([row]))
            self.assertEqual(end, row["MaxLevel"])

    def test_what_is_left_out(self):
        for name, changes in {
            "ends at 79": {"MaxLevel": 79},
            "ends at 84": {"MaxLevel": 84},
            "a Classic raid": {"TypeID": 2, "ExpansionLevel": 0},
            "an Outland raid": {"TypeID": 2, "ExpansionLevel": 1},
            "a holiday boss": {"TypeID": 1, "ExpansionLevel": 0, "MaxLevel": 82},
            "a zone": {"TypeID": 4, "MaxLevel": 80, "Group_Id": 0},
        }.items():
            with self.subTest(name):
                self.assertEqual([], lfg.select([dungeon(**changes)]))

    def test_all_four_types_are_taken(self):
        rows = [dungeon(ID=i, TypeID=t) for i, t in enumerate((1, 2, 5, 6))]
        self.assertEqual([0, 1, 2, 3], [r["ID"] for r in lfg.select(rows)])


class Dbc(unittest.TestCase):
    def write(self, fields=49, magic=b"WDBC"):
        strings = b"\0Ahn'kahet\0"
        record = [0] * fields
        for index, value in {0: 218, 1: 1, 18: 71, 19: 80, 20: 75, 21: 73, 22: 75, 23: 619, 24: 0, 25: 3, 26: 1,
                             29: 2, 31: 4}.items():
            record[index] = value
        f = tempfile.NamedTemporaryFile(suffix=".dbc", delete=False)
        self.addCleanup(os.remove, f.name)
        with f:
            f.write(struct.pack("<4s4I", magic, 1, fields, 4 * fields, len(strings)))
            f.write(struct.pack(f"<{fields}i", *record) + strings)
        return f.name

    def test_a_row_is_read_by_column(self):
        want = dungeon(ID=218, Name_Lang_enUS="Ahn'kahet", MinLevel=71, MaxLevel=80, Target_Level=75,
                       Target_Level_Min=73, Target_Level_Max=75, MapID=619, Difficulty=0, Flags=3, TypeID=1,
                       ExpansionLevel=2, Group_Id=4)
        self.assertEqual([want], lfg.read_dbc(self.write()))

    def test_another_layout_is_refused(self):
        with self.assertRaises(ValueError):
            lfg.read_dbc(self.write(fields=48))
        with self.assertRaises(ValueError):
            lfg.read_dbc(self.write(magic=b"WDB2"))


if __name__ == "__main__":
    unittest.main()
