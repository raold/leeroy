"""G1's ids from the rows a dojo world loaded: install_cata.py's `--sql-out` files, one statement a line, strings quoted
as its sqlval does ('' for a quote, \\\\ for a backslash, \\n and \\r)."""

import tempfile
import unittest
from pathlib import Path

from leeroy_dojo.realm import ids

MAP_SQL = """-- blackrock-caverns (map 645) for a dojo world database, from install_cata.py --sql-out.
START TRANSACTION;
DELETE FROM `instance_template` WHERE `map` IN (645);
INSERT INTO `instance_template` (`map`, `parent`, `script`, `allowMount`) VALUES (645, 0, 'instance_blackrock_caverns', 0);
INSERT INTO `areatrigger_teleport` (`ID`, `Name`, `target_map`) VALUES (6014, 'Blackrock Caverns, entrance', 645);
COMMIT;
"""

CREATURES_SQL = """START TRANSACTION;
DELETE FROM `creature_template` WHERE `entry` IN (39665, 39679);
INSERT INTO `creature_template` (`entry`, `name`, `subname`, `ScriptName`, `speed_walk`) VALUES (39665, 'Rom''ogg, \\\\the ''Bonecrusher''', NULL, 'boss_romogg', 1.20000005);
INSERT INTO `creature_template` (`entry`, `name`, `subname`, `ScriptName`, `speed_walk`) VALUES (39679, 'Corla', 'Herald, of (Twilight)', '', 1);
INSERT INTO `creature` (`guid`, `id1`, `map`, `position_x`) VALUES (1645001, 39665, 645, -12.5);
INSERT INTO `creature` (`guid`, `id1`, `map`, `position_x`) VALUES (1645002, 39679, 645, 3e-05);
INSERT INTO `spell_dbc` (`ID`, `SpellName_Lang_enUS`) VALUES (76478, 'Wound\\nwith a line');
INSERT INTO `spell_script_names` (`spell_id`, `ScriptName`) VALUES (75272, 'spell_romogg_quake');
INSERT INTO `areatrigger_scripts` (`entry`, `ScriptName`) VALUES (6014, 'at_brc_raz');
INSERT INTO `creature_text` (`CreatureID`, `Text`) VALUES (39665, 'Boss ''ScriptName'' 76999, guid 1645999');
COMMIT;
"""

GAMEOBJECTS_SQL = """INSERT INTO `gameobject_template` (`entry`, `type`, `name`, `ScriptName`) VALUES (204338, 0, 'Door', 'go_tott_door');
INSERT INTO `gameobject` (`guid`, `id`, `map`, `position_x`) VALUES (5401003, 204338, 643, 1.5);
"""

# A spell layer as install_jade_serpent_spells.py --sql-out writes it: spell_dbc with column lists, the other DBC
# tables positional, then the revise's UPDATEs.
SPELLS_SQL = """START TRANSACTION;
DELETE FROM `spell_dbc` WHERE `ID` IN (106105, 106267);
INSERT INTO `spell_dbc` (`ID`, `SpellName_Lang_enUS`) VALUES (106105, 'Hydrolance, side');
DELETE FROM `spellradius_dbc` WHERE `ID` IN (26);
INSERT INTO `spellradius_dbc` VALUES (26, 8, 0, 8);
INSERT INTO `spell_dbc` (`ID`, `SpellName_Lang_enUS`) VALUES (106267, 'Hydrolance ''bottom''');
INSERT INTO `creature_model_info` (`DisplayID`, `BoundingRadius`) VALUES (39000, 1.5);
UPDATE `spell_dbc` SET `EffectBasePoints_1` = 9 WHERE `ID` = 106105;
COMMIT;
"""


GEO_SQL = """-- jade-serpent-960 for a dojo world database, from install_jade_serpent.py --sql-out --revise-exit.
START TRANSACTION;
DELETE FROM `map_dbc` WHERE `ID` = 960;
INSERT INTO `map_dbc` VALUES (960, 'TempleoftheJadeSerpent', 1);
INSERT INTO `wmoareatable_dbc` VALUES (40001, 3009, 0, 96000);
DELETE FROM `instance_template` WHERE `map` = 960;
INSERT INTO `instance_template` (`map`, `parent`, `script`, `allowMount`) VALUES (960, 0, '', 0);
UPDATE `instance_template` SET `parent` = 571, `script` = 'instance_temple_of_the_jade_serpent' WHERE `map` = 960;
UPDATE `map_dbc` SET `ParentMap` = 870 WHERE `ID` = 960;
COMMIT;
"""

class LoadIdsTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.map_sql = self.dir / "blackrock-caverns.sql"
        self.creatures_sql = self.dir / "blackrock-caverns-creatures.sql"
        self.map_sql.write_text(MAP_SQL, encoding="utf-8", newline="\n")
        self.creatures_sql.write_text(CREATURES_SQL, encoding="utf-8", newline="\n")

    def test_the_ids_are_the_loaded_rows_entries_guids_spells_and_script_names(self):
        got = ids.load_ids((self.map_sql, self.creatures_sql))
        self.assertEqual(got.entries, frozenset({39665, 39679}))
        self.assertEqual(got.guids, frozenset({1645001, 1645002}))
        self.assertEqual(got.spells, frozenset({76478}))
        self.assertEqual(got.scripts, frozenset({"instance_blackrock_caverns", "boss_romogg", "spell_romogg_quake",
                                                 "at_brc_raz"}))

    def test_a_layer_gives_its_id_tables_rows_and_the_script_its_update_names(self):
        """#719 D, the layers (PM 2026-12-23): a file of positional DBC rows is read only through G1's id tables, and
        the instance script its UPDATE sets is one of G1's names; the install_cata files stay strict."""
        geo, spells = self.dir / "jade-serpent-960.sql", self.dir / "jade-serpent-spells.sql"
        geo.write_text(GEO_SQL, encoding="utf-8", newline="\n")
        spells.write_text(SPELLS_SQL, encoding="utf-8", newline="\n")
        with self.assertRaises(ids.SqlOutError):
            ids.load_ids((self.map_sql, geo))
        got = ids.load_ids((self.map_sql, self.creatures_sql), layers=(geo, spells))
        self.assertEqual(got.spells, frozenset({76478, 106105, 106267}))
        self.assertEqual(got.entries, frozenset({39665, 39679}))
        self.assertIn("instance_temple_of_the_jade_serpent", got.scripts)
        self.assertEqual(ids.by_source((self.creatures_sql,), layers=(spells,))[("spell_dbc", "ID")],
                         frozenset({76478, 106105, 106267}))
        self.assertTrue({"spell_dbc", "instance_template", "creature", "creature_template"} <= ids.ID_TABLES)

    def test_an_update_gives_a_script_name_and_never_an_id(self):
        """D8: an UPDATE of a known script column names its script; no number of it is an id."""
        sql = self.dir / "late.sql"
        sql.write_text(CREATURES_SQL.replace("COMMIT;", "UPDATE `creature_template` SET `ScriptName` = 'npc_late' "
                                             "WHERE `entry` = 39700;\nUPDATE `creature` SET `guid` = 1645900 WHERE "
                                             "`guid` = 1645002;\nCOMMIT;"), encoding="utf-8", newline="\n")
        got = ids.load_ids((sql,))
        self.assertIn("npc_late", got.scripts)
        self.assertNotIn(39700, got.entries)
        self.assertNotIn(1645900, got.guids)

    def test_an_update_of_a_script_column_in_a_shape_it_does_not_know_is_refused_with_its_line(self):
        """D8, strict: an UPDATE that touches a script column and does not read as one quoted name per known column,
        with a WHERE, raises with its line number; never skipped."""
        for bad in ("UPDATE `instance_template` SET `script` = CONCAT('a', 'b') WHERE `map` = 960;",
                    "UPDATE `instance_template` SET `script` = NULL WHERE `map` = 960;",
                    "UPDATE `instance_template` SET `script` = 'instance_x';",
                    "UPDATE `creature_template` SET `ScriptName` = 7 WHERE `entry` = 1;",
                    "UPDATE `creature_template` SET `ScriptName`='npc_x' WHERE `entry` = 1;"):
            with self.subTest(bad=bad):
                sql = self.dir / "bad.sql"
                sql.write_text(MAP_SQL.replace("COMMIT;", bad + "\nCOMMIT;"), encoding="utf-8", newline="\n")
                with self.assertRaises(ids.SqlOutError) as caught:
                    ids.load_ids((sql,))
                self.assertIn(f"{sql.name} line 6", str(caught.exception))

    def test_any_update_that_touches_a_script_reads_strictly_or_is_refused_with_its_line(self):
        """#723 r1 I1 (PM): detect broadly, read narrowly. A line holding UPDATE in any case that names a script table
        or column, runs on past its line, holds a second statement or names a qualified table reads as the canonical
        shape or refuses the file with its line number; never skipped."""
        shapes = {
            "wrapped": "UPDATE `instance_template`\nSET `script` = 'evil' WHERE `map` = 960;",
            "wrapped, its script on the next line": "UPDATE `map_dbc`\nSET `script` = 'evil' WHERE `ID` = 960;",
            "lowercase": "update `instance_template` set `script` = 'evil' where `map` = 960;",
            "no backticks": "UPDATE instance_template SET script = 'evil' WHERE map = 960;",
            "some backticks": "UPDATE `instance_template` SET script = 'evil' WHERE `map` = 960;",
            "leading spaces": "  UPDATE `instance_template` SET `script` = 'evil' WHERE `map` = 960;",
            "a second statement": "UPDATE `map_dbc` SET `ParentMap` = 870 WHERE `ID` = 960; "
                                  "UPDATE `instance_template` SET `script` = 'evil' WHERE `map` = 960;",
            "two script statements": "UPDATE `instance_template` SET `script` = 'a' WHERE `map` = 960; "
                                     "UPDATE `creature_template` SET `ScriptName` = 'b' WHERE `entry` = 1;",
            "a second non-script statement": "UPDATE `map_dbc` SET `ParentMap` = 870 WHERE `ID` = 960; "
                                             "UPDATE `map_dbc` SET `ParentMap` = 1 WHERE `ID` = 1;",
            "schema-qualified": "UPDATE `world`.`instance_template` SET `script` = 'evil' WHERE `map` = 960;",
            "qualified, no script named": "UPDATE world.map_dbc SET ParentMap = 870 WHERE ID = 960;",
            "a comment first": "/* x */ UPDATE `instance_template` SET `script` = 'evil' WHERE `map` = 960;",
            "aliased": "UPDATE `instance_template` t SET t.script = 'evil' WHERE t.map = 960;",
        }
        for name, bad in shapes.items():
            with self.subTest(shape=name):
                sql = self.dir / "shape.sql"
                sql.write_text(MAP_SQL.replace("COMMIT;", bad + "\nCOMMIT;"), encoding="utf-8", newline="\n")
                with self.assertRaises(ids.SqlOutError) as caught:
                    ids.load_ids((sql,))
                self.assertIn(f"{sql.name} line 6", str(caught.exception))
                with self.assertRaises(ids.SqlOutError):
                    ids.load_ids((self.creatures_sql,), layers=(sql,))

    def test_a_quote_never_hides_an_update(self):
        """#723 r2 M2: a quote inside a backticked identifier opens no string, and a line left with a quote open (a
        literal over two lines) refuses the file with its line number, in a slug file or a layer."""
        for name, bad in (
                ("a quote in an identifier", "DELETE FROM `it's` WHERE `x` = 1; UPDATE `instance_template` SET "
                                             "`script` = 'evil' WHERE `map` = 960;"),
                ("a literal over two lines", "INSERT INTO `creature_text` VALUES (1, 'two\nlines'); UPDATE "
                                             "`instance_template` SET `script` = 'evil' WHERE `map` = 960;"),
                ("a double-quoted literal over two lines", "INSERT INTO `creature_text` VALUES (1, \"two\nlines\");"),
                ("a quote left open", "DELETE FROM `creature_text` WHERE `Text` = 'x;")):
            with self.subTest(shape=name):
                sql = self.dir / "quoted.sql"
                sql.write_text(MAP_SQL.replace("COMMIT;", bad + "\nCOMMIT;"), encoding="utf-8", newline="\n")
                with self.assertRaises(ids.SqlOutError) as caught:
                    ids.load_ids((self.creatures_sql,), layers=(sql,))
                self.assertIn(f"{sql.name} line 6", str(caught.exception))

    def test_the_reader_is_stricter_than_the_installer_needs(self):
        """#723 r2 notes: an UPDATE that does not end at its `;` (a trailing `--` comment) refuses the file, and so does
        a non-canonical UPDATE of a script table that sets no script; comment lines, apostrophes in them included,
        are passed over."""
        for bad in ("UPDATE `spell_dbc` SET `Effect_1` = 3 WHERE `ID` = 1; -- tuned",
                    "UPDATE `creature_template` SET `faction`=14 WHERE `entry` = 1;"):
            with self.subTest(bad=bad):
                sql = self.dir / "strict.sql"
                sql.write_text(MAP_SQL.replace("COMMIT;", bad + "\nCOMMIT;"), encoding="utf-8", newline="\n")
                with self.assertRaises(ids.SqlOutError) as caught:
                    ids.load_ids((sql,))
                self.assertIn(f"{sql.name} line 6", str(caught.exception))
        sql = self.dir / "comments.sql"
        sql.write_text(MAP_SQL.replace("COMMIT;", "-- don't update the script here\n# nor 'there\nCOMMIT;"),
                       encoding="utf-8", newline="\n")
        self.assertEqual(ids.load_ids((sql,)), ids.load_ids((self.map_sql,)))

    def test_an_update_of_other_columns_or_tables_is_passed_over(self):
        """D8 is narrow: a single unqualified UPDATE that names no script table or column (a spell's points, a map's
        parent, in any shape) gives nothing and refuses nothing; nor does the word in a quoted value or a comment
        line."""
        sql = self.dir / "other.sql"
        sql.write_text(MAP_SQL.replace("COMMIT;", "UPDATE `spell_dbc` SET `EffectBasePoints_1` = 9 WHERE `ID` = 1;\n"
                                       "UPDATE `map_dbc` SET `ParentMap` = CONCAT(8, 70) WHERE `ID` = 960;\n"
                                       "update spell_dbc set Effect_1 = 3 where ID = 2;\n"
                                       "DELETE FROM `it's` WHERE `x` = 1;\n"
                                       "-- update the instance_template script by hand\n"
                                       "INSERT INTO `areatrigger_teleport` (`ID`, `Name`, `target_map`) VALUES (6015, "
                                       "'update instance_template set script; done', 645);\n"
                                       "UPDATE `instance_template` SET `parent` = 571 WHERE `map` = 645;\nCOMMIT;"),
                       encoding="utf-8", newline="\n")
        base = self.dir / "base.sql"
        base.write_text(MAP_SQL.replace("COMMIT;", "INSERT INTO `areatrigger_teleport` (`ID`, `Name`, `target_map`) "
                                        "VALUES (6015, 'x', 645);\nCOMMIT;"), encoding="utf-8", newline="\n")
        self.assertEqual(ids.load_ids((sql,)), ids.load_ids((base,)))

    def test_gameobject_entries_and_guids_join_their_kinds(self):
        """Throne of the Tides' rows carry its doors, lift and exit portal: a boot line naming a gameobject's entry or
        spawn guid names the dungeon's rows as much as a creature's does."""
        self.creatures_sql.write_text(CREATURES_SQL.replace("COMMIT;\n", GAMEOBJECTS_SQL + "COMMIT;\n"),
                                      encoding="utf-8", newline="\n")
        got = ids.load_ids((self.map_sql, self.creatures_sql))
        self.assertEqual(got.entries, frozenset({39665, 39679, 204338}))
        self.assertEqual(got.guids, frozenset({1645001, 1645002, 5401003}))
        self.assertIn("go_tott_door", got.scripts)

    def test_each_source_keeps_its_own_ids_where_a_creature_and_a_gameobject_share_a_guid(self):
        self.creatures_sql.write_text(CREATURES_SQL.replace("COMMIT;\n", GAMEOBJECTS_SQL.replace("5401003", "1645001")
                                                            + "COMMIT;\n"), encoding="utf-8", newline="\n")
        got = ids.by_source((self.map_sql, self.creatures_sql))
        self.assertEqual(got[("creature", "guid")], frozenset({1645001, 1645002}))
        self.assertEqual(got[("gameobject", "guid")], frozenset({1645001}))
        self.assertEqual(got[("creature_template", "entry")], frozenset({39665, 39679}))
        self.assertEqual(got[("gameobject_template", "entry")], frozenset({204338}))
        self.assertEqual(got[("spell_dbc", "ID")], frozenset({76478}))
        self.assertEqual(ids.load_ids((self.map_sql, self.creatures_sql)).guids, frozenset({1645001, 1645002}))

    def test_a_source_with_no_rows_is_empty_not_missing(self):
        got = ids.by_source((self.map_sql,))
        self.assertEqual(set(got), set(ids.NUMBERS))
        self.assertTrue(all(v == frozenset() for v in got.values()))

    def test_one_file_gives_only_its_own_rows(self):
        got = ids.load_ids((self.map_sql,))
        self.assertEqual((got.entries, got.guids, got.spells, got.scripts),
                         (frozenset(), frozenset(), frozenset(), frozenset({"instance_blackrock_caverns"})))

    def test_a_row_that_does_not_parse_is_refused(self):
        for bad in ("INSERT INTO `creature` (`guid`, `id1`) VALUES (1645003);",
                    "INSERT INTO `creature` (`guid`, `id1`) VALUES (1645003, 'open);",
                    "INSERT INTO `creature` (`guid`) VALUES ('x');",
                    "INSERT INTO `creature` (`guid`) VALUES (1645003) , (1645004);"):
            with self.subTest(bad=bad):
                self.creatures_sql.write_text(CREATURES_SQL.replace("COMMIT;", bad + "\nCOMMIT;"), encoding="utf-8")
                with self.assertRaises(ids.SqlOutError) as caught:
                    ids.load_ids((self.creatures_sql,))
                self.assertNotIn("1645003", str(caught.exception))
                self.assertIn(self.creatures_sql.name, str(caught.exception))

    def test_a_file_that_is_not_an_sql_out_is_refused(self):
        self.creatures_sql.write_text("", encoding="utf-8")
        with self.assertRaises(ids.SqlOutError):
            ids.load_ids((self.creatures_sql,))
        with self.assertRaises(ids.SqlOutError):
            ids.load_ids((self.dir / "missing.sql",))

    def test_a_spell_layer_gives_its_spell_rows_and_passes_over_the_other_tables(self):
        """#716 review r1 I1: a spell layer's other DBC tables are written positionally, without a column list; read for
        its spells, only spell_dbc's lines are read, each as strictly as any row."""
        layer = self.dir / "jade-serpent-spells.sql"
        layer.write_text(SPELLS_SQL, encoding="utf-8")
        with self.assertRaises(ids.SqlOutError):
            ids.by_source((layer,))
        got = ids.by_source((layer,), tables={"spell_dbc"})
        self.assertEqual({k: v for k, v in got.items() if v}, {("spell_dbc", "ID"): {106105, 106267}})
        self.assertEqual([table for table, _ in ids.rows(layer, tables={"spell_dbc"})], ["spell_dbc", "spell_dbc"])
        layer.write_text(SPELLS_SQL.replace("COMMIT;", "INSERT INTO `spell_dbc` (`ID`, `Attributes`) VALUES (7);\nCOMMIT;"),
                         encoding="utf-8")
        with self.assertRaises(ids.SqlOutError) as caught:
            ids.by_source((layer,), tables={"spell_dbc"})
        self.assertIn(f"{layer.name} line 9", str(caught.exception))
        layer.write_text("INSERT INTO `spellradius_dbc` VALUES (26, 8, 0, 8);\n", encoding="utf-8")
        with self.assertRaises(ids.SqlOutError) as caught:
            ids.by_source((layer,), tables={"spell_dbc"})
        self.assertIn(f"{layer.name}: no spell_dbc rows", str(caught.exception))

    def test_rows_are_counted_by_their_columns(self):
        """#716 review r1 M4: a table's rows whose columns hold every value asked for; a row without one is not counted."""
        self.creatures_sql.write_text(CREATURES_SQL.replace(
            "COMMIT;", "INSERT INTO `creature` (`guid`, `id1`) VALUES (1645003, 39665);\nCOMMIT;"), encoding="utf-8")
        self.assertEqual(ids.count_rows(self.creatures_sql, "creature", {"id1": 39665, "map": 645}), 1)
        self.assertEqual(ids.count_rows(self.creatures_sql, "creature", {"id1": 39665}), 2)
        self.assertEqual(ids.count_rows(self.creatures_sql, "creature", {"map": 645}), 2)
        self.assertEqual(ids.count_rows(self.creatures_sql, "creature", {"map": 960}), 0)
        self.assertEqual(ids.count_rows(self.creatures_sql, "spell_dbc", {"ID": 76478}), 1)
        with self.assertRaises(ids.SqlOutError):
            ids.count_rows(self.creatures_sql, "gameobject", {"id": 1})

    def test_each_file_s_sha256_is_its_bytes(self):
        import hashlib
        got = ids.fingerprints((self.map_sql, self.creatures_sql))
        self.assertEqual(got, {"blackrock-caverns.sql": hashlib.sha256(self.map_sql.read_bytes()).hexdigest(),
                               "blackrock-caverns-creatures.sql":
                                   hashlib.sha256(self.creatures_sql.read_bytes()).hexdigest()})


if __name__ == "__main__":
    unittest.main()
