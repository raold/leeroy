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

    def test_each_file_s_sha256_is_its_bytes(self):
        import hashlib
        got = ids.fingerprints((self.map_sql, self.creatures_sql))
        self.assertEqual(got, {"blackrock-caverns.sql": hashlib.sha256(self.map_sql.read_bytes()).hexdigest(),
                               "blackrock-caverns-creatures.sql":
                                   hashlib.sha256(self.creatures_sql.read_bytes()).hexdigest()})


if __name__ == "__main__":
    unittest.main()
