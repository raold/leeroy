"""PvP brackets at level 80-90: the patched mod-individual-progression file and mod-leeroy's, run in SQLite.

    python3 scripts/tests/test_pvp_brackets.py <mod-individual-progression with the patches applied> <commits on top>
"""
from __future__ import annotations

from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
BRACKETS = "data/sql/world/base/pvp_brackets.sql"
VALLEY = ROOT / "modules/mod-leeroy/data/sql/db-world/leeroy_level90_brackets.sql"
MAPS = {30: "Alterac Valley", 489: "Warsong Gulch", 529: "Arathi Basin", 559: "Nagrand Arena",
        562: "Blade's Edge Arena",
        566: "Eye of the Storm", 572: "Ruins of Lordaeron", 607: "Strand of the Ancients", 617: "Dalaran Sewers",
        618: "The Ring of Valor", 628: "Isle of Conquest"}
SLAVERY_VALLEY = 801
# Added to the live table by hand on 2026-12-05; in no SQL file.
BY_HAND = ("INSERT INTO pvpdifficulty_dbc (ID, MapID, RangeIndex, MinLevel, MaxLevel, Difficulty) "
           "VALUES (114, 801, 0, 71, 79, 0), (115, 801, 1, 80, 85, 0);")
module: Path
commits = 0


def patched():
    return (module / BRACKETS).read_text(encoding="utf-8")


def upstream():
    return subprocess.run(["git", "-C", str(module), "show", f"HEAD~{commits}:{BRACKETS}"], check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def valley():
    return VALLEY.read_text(encoding="utf-8") if VALLEY.exists() else ""


def table(*files):
    """The rows after the files ran in that order, by ID: (map, range index, lowest level, highest level)."""
    db = sqlite3.connect(":memory:")
    for text in files:
        db.executescript(re.sub(r"\)\s*ENGINE=[^;]*;", ");", text))
    return {row[0]: row[1:] for row in
            db.execute("SELECT ID, MapID, RangeIndex, MinLevel, MaxLevel FROM pvpdifficulty_dbc ORDER BY ID")}


def bracket(rows, map_id, level):
    """GetBattlegroundBracketByLevel (DBCStores.cpp): the first row that fits, else the highest one below the level."""
    best = None
    for row_map, index, low, high in rows.values():
        if row_map != map_id or low > level:
            continue
        if high >= level:
            return index, low, high
        if best is None or best[2] < high:
            best = index, low, high
    return best


class Brackets(unittest.TestCase):
    def live(self):
        """The live table today, then both files at the next start."""
        return table(upstream(), BY_HAND, valley(), patched())

    def test_80_to_90_share_one_bracket_and_may_enter(self):
        rows = self.live()
        for map_id in [*MAPS, SLAVERY_VALLEY]:
            at_80 = bracket(rows, map_id, 80)
            for level in range(80, 91):
                with self.subTest(map=map_id, level=level):
                    found = bracket(rows, map_id, level)
                    self.assertEqual(found, at_80)
                    # BattleGroundHandler.cpp refuses the port above the bracket's highest level.
                    self.assertLessEqual(found[1], level)
                    self.assertGreaterEqual(found[2], level)

    def test_79_stays_apart_from_80(self):
        rows = self.live()
        for map_id in [*MAPS, SLAVERY_VALLEY]:
            with self.subTest(map=map_id):
                self.assertNotEqual(bracket(rows, map_id, 79), bracket(rows, map_id, 80))

    def test_no_level_fits_two_brackets(self):
        # The lookup takes the first that fits, so an overlap would leave the answer to the order of the rows.
        rows = self.live()
        for map_id in [*MAPS, SLAVERY_VALLEY]:
            for level in range(10, 91):
                fits = [i for i, (row_map, _, low, high) in rows.items() if row_map == map_id and low <= level <= high]
                self.assertLessEqual(len(fits), 1, (map_id, level, fits))

    def test_nothing_changes_below_80(self):
        before, after = table(upstream(), BY_HAND), self.live()
        self.assertEqual({i: r for i, r in after.items() if r[2] < 80}, {i: r for i, r in before.items() if r[2] < 80})

    def test_every_row_keeps_its_id_map_and_range_index(self):
        # A row that is gone would let the row of the client's file with that ID through, which is another bracket.
        before, after = table(upstream()), table(patched())
        self.assertEqual({i: r[:2] for i, r in after.items()}, {i: r[:2] for i, r in before.items()})

    def test_rows_of_another_module_survive(self):
        rows = table(upstream(), BY_HAND, patched())
        self.assertEqual(rows.get(114), (SLAVERY_VALLEY, 0, 71, 79))
        self.assertEqual(rows.get(115), (SLAVERY_VALLEY, 1, 80, 85))

    def test_the_order_and_a_second_run_make_no_difference(self):
        self.assertEqual(self.live(), table(upstream(), BY_HAND, patched(), valley()))
        self.assertEqual(self.live(), table(upstream(), BY_HAND, valley(), patched(), patched(), valley()))

    def test_a_new_database_gets_no_slavery_valley(self):
        # Its rows belong to mod-bg-slaveryvalley, not here.
        self.assertEqual({r[0] for r in table(patched(), valley()).values()}, set(MAPS))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    module, commits = Path(sys.argv[1]), int(sys.argv[2])
    unittest.main(argv=sys.argv[:1] + sys.argv[3:])
