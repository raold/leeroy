"""Tests for level90_data.py. They run the real SQL on an in-memory SQLite copy of the seed rows; no MySQL needed."""
import contextlib
import os
import re
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import level90_data as ld  # noqa: E402

KEYS = {
    "player_xp_for_level": ("Level",),
    "player_class_stats": ("Class", "Level"),
    "pet_levelstats": ("creature_entry", "level"),
    "creature_classlevelstats": ("level", "class"),
    "gtregenmpperspt_dbc": ("ID",),
    "gtchancetomeleecrit_dbc": ("ID",),
}
ROWS = {
    "player_xp_for_level": 10,
    "player_class_stats": 100,
    "pet_levelstats": 350,
    "creature_classlevelstats": 40,
    "gtregenmpperspt_dbc": 49,
    "gtchancetomeleecrit_dbc": 50,
}
ATTRIBUTES = ("Strength", "Agility", "Stamina", "Intellect", "Spirit")


def number(value):
    return float(value) if isinstance(value, str) else value


def seed_rows(table):
    t = ld.load_seeds()[table]
    return [dict(zip(t["columns"], (number(v) for v in row))) for row in t["rows"]]


def database():
    """The tables before the change: every seed row, plus XP rows the snapshot does not need."""
    db = sqlite3.connect(":memory:")
    for table, keys in KEYS.items():
        columns = ["Level", "Experience"] if table == "player_xp_for_level" else ld.load_seeds()[table]["columns"]
        db.execute(f"CREATE TABLE `{table}` ({', '.join(f'`{c}`' for c in columns)}, PRIMARY KEY ({', '.join(keys)}))")
        rows = [(78, 1653900), (79, 1670800)] if table == "player_xp_for_level" else [tuple(r.values()) for r in seed_rows(table)]
        db.executemany(f"INSERT INTO `{table}` VALUES ({', '.join('?' * len(columns))})", rows)
    return db


def state(*scripts):
    """Every table, by key, after running the scripts on the old rows."""
    with contextlib.closing(database()) as db:
        for script in scripts:
            db.executescript(script)
        return {t: {tuple(r[k] for k in keys): r for r in rows(db, t)} for t, keys in KEYS.items()}


def rows(db, table):
    cursor = db.execute(f"SELECT * FROM `{table}`")
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, r)) for r in cursor]


def level_of(table, row):
    if table.startswith("gt"):
        return row["ID"] % 100 + 1
    return row["level"] if "level" in row else row["Level"]


class Level90Data(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = state()
        cls.after = state(ld.apply_sql())

    def changed(self, table):
        return {k: r for k, r in self.after[table].items() if self.before[table].get(k) != r}

    def ladder(self, table, first, last, **match):
        """The rows of one class or pet, by level, after the change."""
        found = {level_of(table, r): r for r in self.after[table].values() if all(r[k] == v for k, v in match.items())}
        return [found[level] for level in range(first, last + 1)]

    def assert_rises(self, ladder, column, strictly):
        values = [r[column] for r in ladder]
        for low, high in zip(values, values[1:]):
            (self.assertLess if strictly else self.assertLessEqual)(low, high, f"{column}: {values}")

    def test_row_counts_match_the_design(self):
        self.assertEqual({t: len(self.changed(t)) for t in KEYS}, ROWS)
        self.assertEqual({t: len(r) for t, r in ld.build().items()}, ROWS)

    def test_nothing_at_or_below_80_changes_and_creatures_83(self):
        for table in KEYS:
            lowest = min(level_of(table, r) for r in self.changed(table).values())
            self.assertEqual(lowest, {"player_xp_for_level": 80, "creature_classlevelstats": 84, "gtregenmpperspt_dbc": 84}.get(table, 81), table)
            for key, row in self.before[table].items():
                if level_of(table, row) < lowest:
                    self.assertEqual(self.after[table][key], row)

    def test_xp_curve_is_flat_and_rises(self):
        ladder = self.ladder("player_xp_for_level", 79, 89)
        self.assert_rises(ladder, "Experience", True)
        self.assertEqual([r["Experience"] for r in ladder[1:]],
                         [1687500, 1704400, 1721400, 1738600, 1756000, 1773600, 1791300, 1809200, 1827300, 1845600])

    def test_every_class_rises(self):
        for cls in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11):
            ladder = self.ladder("player_class_stats", 79, 90, Class=cls)
            self.assert_rises(ladder, "BaseHP", True)
            self.assert_rises(ladder, "BaseMana", cls not in (1, 4, 6))
            for column in ATTRIBUTES:
                self.assert_rises(ladder, column, ladder[1][column] > ladder[0][column])
        self.assertEqual(self.after["player_class_stats"][(1, 90)]["BaseHP"], 14543)
        self.assertEqual(self.after["player_class_stats"][(8, 90)]["BaseHP"], 12470)
        self.assertEqual(self.after["player_class_stats"][(1, 90)]["BaseMana"], 0)

    def test_every_pet_rises(self):
        pets = {r["creature_entry"] for r in self.before["pet_levelstats"].values()}
        self.assertEqual(len(pets), 35)
        for pet in pets:
            ladder = self.ladder("pet_levelstats", 79, 90, creature_entry=pet)
            self.assert_rises(ladder, "hp", True)
            for column in ("mana", "armor", "str", "agi", "sta", "inte", "spi", "min_dmg", "max_dmg"):
                self.assert_rises(ladder, column, False)

    def test_a_one_off_jump_at_80_is_not_repeated(self):
        for pet in {r["creature_entry"] for r in self.before["pet_levelstats"].values()}:
            at80, at90 = self.after["pet_levelstats"][(pet, 80)], self.after["pet_levelstats"][(pet, 90)]
            for column in ("hp", "mana", "armor", "str", "agi", "sta", "inte", "spi", "min_dmg", "max_dmg"):
                self.assertLessEqual(at90[column], 2.5 * at80[column], f"pet {pet} {column}")

    def test_every_creature_class_rises(self):
        for cls in (1, 2, 4, 8):
            ladder = self.ladder("creature_classlevelstats", 83, 93, **{"class": cls})
            for column in ("basehp0", "basehp1", "basehp2", "basearmor", "attackpower", "rangedattackpower",
                           "damage_base", "damage_exp1", "damage_exp2"):
                self.assert_rises(ladder, column, True)
            self.assert_rises(ladder, "basemana", cls in (2, 8))
            for row in ladder[1:]:
                self.assertLessEqual(row["basehp0"], row["basehp1"])
                self.assertLess(row["basehp1"], row["basehp2"])
        self.assertEqual([self.after["creature_classlevelstats"][(level, 1)]["basehp2"] for level in (84, 90, 93)], [15061, 23899, 30106])
        self.assertAlmostEqual(self.after["creature_classlevelstats"][(90, 1)]["damage_exp2"], 284.34, places=2)

    def test_creature_armour_keeps_the_mitigation_of_level_83(self):
        def mitigation(row):
            attacker = row["level"] - 3  # Unit::CalcArmorReducedDamage
            part = 0.1 * row["basearmor"] / (8.5 * (attacker + 4.5 * (attacker - 59)) + 40)
            return part / (1 + part)
        for cls in (1, 2, 4, 8):
            ladder = self.ladder("creature_classlevelstats", 83, 93, **{"class": cls})
            for row in ladder[1:]:
                self.assertAlmostEqual(mitigation(row), mitigation(ladder[0]), places=4)

    def test_regen_stays_at_the_level_83_rate(self):
        for cls in (2, 3, 5, 7, 8, 9, 11):
            rates = {self.after["gtregenmpperspt_dbc"][((cls - 1) * 100 + level - 1,)]["Data"] for level in range(83, 91)}
            self.assertEqual(rates, {0.003345})

    def test_crit_falls_at_the_warriors_rate(self):
        crit = {k[0]: r["Data"] for k, r in self.after["gtchancetomeleecrit_dbc"].items()}
        for cls in (3, 5, 7, 9, 11):
            own = [crit[(cls - 1) * 100 + level - 1] for level in range(80, 91)]
            for step, value in enumerate(own):
                self.assertAlmostEqual(value / own[0], crit[79 + step] / crit[79], places=3)
            self.assertEqual(own, sorted(own, reverse=True))

    def test_applying_twice_gives_the_same_state(self):
        self.assertEqual(state(ld.apply_sql(), ld.apply_sql()), self.after)

    def test_rollback_restores_every_old_value(self):
        self.assertEqual(state(ld.apply_sql(), ld.rollback_sql()), self.before)
        self.assertEqual(state(ld.apply_sql(), ld.rollback_sql(), ld.rollback_sql()), self.before)

    def test_the_committed_files_are_the_generators_output(self):
        for path, text in ((ld.SQL_FILE, ld.apply_sql()), (ld.ROLLBACK_FILE, ld.rollback_sql())):
            with open(path, encoding="utf-8", newline="") as f:
                self.assertEqual(f.read().replace("\r\n", "\n"), text, path)

    def test_the_updater_finds_the_data_but_never_the_rollback(self):
        module = os.path.dirname(os.path.dirname(os.path.abspath(ld.__file__)))
        picked_up = os.path.join(module, "data", "sql")
        self.assertRegex(os.path.relpath(ld.SQL_FILE, picked_up).replace(os.sep, "/"), r"^db-world/[^/]+\.sql$")
        self.assertTrue(os.path.relpath(ld.ROLLBACK_FILE, picked_up).startswith(".."))
        self.assertNotEqual(os.path.basename(ld.SQL_FILE), os.path.basename(ld.ROLLBACK_FILE))

    def test_the_sql_touches_only_the_six_tables(self):
        for sql in (ld.apply_sql(), ld.rollback_sql()):
            statements = [s for s in re.sub(r"--[^\n]*", "", sql).split(";") if s.strip()]
            for statement in statements:
                self.assertRegex(statement.strip(), r"^(REPLACE INTO|DELETE FROM) `(" + "|".join(KEYS) + ")`")


if __name__ == "__main__":
    unittest.main()
