"""The stimuli's prepare step refuses a dungeon that counts as a hit a spell that does no damage. The Stonecore's judge
once counted a Seismic Shard's missile, which only triggers the spell that hurts: its bar read no hits and passed. Each
dungeon's table names its hit spells (Dungeon.hits), held here to the judge's or the observer's own."""

import dataclasses
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import brc_stim, stim, stonecore, stonecore_stim, tjs, tjs_stim, tott_diag, tott_stim

SRC = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src"
SKULLCRACKER_BLOW = 75428  # what 75543 triggers: the observer finds it in the core's own spell data


def spell(number, **columns):
    row = {"ID": number, **columns}
    return f"INSERT INTO `spell_dbc` ({', '.join(f'`{c}`' for c in row)}) VALUES ({', '.join(map(str, row.values()))});"


def named_ids(lib: str, text: str) -> set[int]:
    """The Id:: constants `text` names, by their values in the Lib's header."""
    values = dict(re.findall(r"inline constexpr uint32_t (\w+) = (\d+);", (SRC / "Lib" / lib).read_text("utf-8")))
    return {int(values[name]) for name in re.findall(r"\bId::(\w+)", text)}


class StimHitsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.sql = Path(temporary.name) / "sql"
        self.sql.mkdir()
        self.layout = SimpleNamespace(data=temporary.name)
        loaded = patch.object(stim, "missing_rows", return_value={})  # the dojo world holds every row
        loaded.start()
        self.addCleanup(loaded.stop)

    def refusal(self, hits, *spells, layer=()):
        (self.sql / "place.sql").write_text(
            "\n".join(("INSERT INTO `creature` (`guid`, `id`) VALUES (9001, 1);", *spells)) + "\n", encoding="utf-8")
        (self.sql / "layer.sql").write_text("\n".join(layer) + "\n", encoding="utf-8")
        table = dataclasses.replace(brc_stim.DUNGEON, label="Synthetic", slugs=("place",), hits=hits,
                                    spell_slugs=("layer",) if layer else ())
        return stim.content_refusal(self.layout, table)

    def test_a_spell_that_only_triggers_the_one_that_hurts_is_refused(self):
        rows = (spell(91014, Effect_1=42, Effect_2=32, EffectTriggerSpell_2=91021), spell(91021, Effect_1=2))
        self.assertIsNone(self.refusal((91021,), *rows))
        why = self.refusal((91021, 91014), *rows)
        self.assertRegex(why, r"Synthetic.*91014.*no damage")
        self.assertNotIn("91021", why)

    def test_every_effect_and_aura_that_does_damage_counts_in_any_slot(self):
        for slot in (1, 2, 3):
            for effect in (2, 9, 17, 31, 58, 62, 121):
                with self.subTest(slot=slot, effect=effect):
                    self.assertIsNone(self.refusal((91001,), spell(91001, **{f"Effect_{slot}": effect})))
            for aura in (3, 43, 53, 89, 162):
                with self.subTest(slot=slot, aura=aura):
                    self.assertIsNone(self.refusal(
                        (91001,), spell(91001, **{f"Effect_{slot}": 6, f"EffectAura_{slot}": aura})))

    def test_other_effects_and_auras_do_not(self):
        """Environmental damage (7) among them: the core hurts a player with it and names no spell to the observer."""
        for columns in (dict(Effect_1=6, EffectAura_1=23), dict(Effect_1=0, EffectAura_1=3), dict(Effect_1=3),
                        dict(Effect_1=6, EffectAura_1=2), dict(Effect_1=7), dict()):
            with self.subTest(columns=columns):
                self.assertRegex(self.refusal((91001,), spell(91001, **columns)), r"91001.*no damage")

    def test_a_spell_the_files_do_not_hold_is_refused(self):
        self.assertRegex(self.refusal((91002,), spell(91001, Effect_1=2)), r"91002 is not in .*--sql-out files")

    def test_a_spell_of_the_dungeon_s_own_layer_is_read_there(self):
        self.assertIsNone(self.refusal((91001,), layer=(spell(91001, Effect_1=2),)))
        self.assertRegex(self.refusal((91001,), layer=(spell(91001, Effect_1=3),)), r"91001.*no damage")

    def test_the_layer_s_row_is_the_one_the_world_has(self):
        """The layer is loaded after the dungeon's own files, so its row counts for a spell both hold."""
        harmful, harmless = spell(91001, Effect_1=2), spell(91001, Effect_1=3)
        self.assertRegex(self.refusal((91001,), harmful, layer=(harmless,)), r"91001 does no damage")
        self.assertIsNone(self.refusal((91001,), harmless, layer=(harmful,)))

    def test_an_update_changes_the_row(self):
        row = spell(91001, Effect_1=2, EffectBasePoints_1=10)
        points = "UPDATE `spell_dbc` SET `EffectBasePoints_1` = 4179, `EffectDieSides_1` = 440 WHERE `ID` = 91001;"
        heals = "UPDATE `spell_dbc` SET `Effect_1` = 10 WHERE `ID` = 91001;"
        other = "UPDATE `spell_dbc` SET `Effect_1` = 10 WHERE `ID` = 91003;"
        hurts = "UPDATE `spell_dbc` SET `Effect_2` = 6, `EffectAura_2` = 3 WHERE `ID` = 91001;"
        self.assertIsNone(self.refusal((91001,), layer=(row, points, other)))
        self.assertRegex(self.refusal((91001,), layer=(row, heals)), r"91001 does no damage")
        self.assertRegex(self.refusal((91001,), row, heals), r"91001 does no damage")
        self.assertIsNone(self.refusal((91001,), layer=(row, heals, hurts)))

    def test_an_update_of_spells_it_cannot_read_refuses_the_file(self):
        row = spell(91001, Effect_1=2)
        for line in ("UPDATE `spell_dbc` SET `Effect_1` = 10 WHERE `ID` IN (91001);",
                     "UPDATE `spell_dbc` SET `Effect_1` = 10;",
                     "UPDATE spell_dbc SET Effect_1 = 10 WHERE ID = 91001;",
                     "UPDATE `spell_dbc` SET `Effect_1` = `Effect_2` WHERE `ID` = 91001;"):
            with self.subTest(line=line):
                self.assertRegex(self.refusal((91001,), layer=(row, line)), r"layer\.sql line 2: .*spell_dbc")
        self.assertIsNone(self.refusal((91001,), layer=(row, "-- UPDATE `spell_dbc` by hand")))

    def test_an_update_naming_a_column_in_another_case_refuses_the_file(self):
        """MySQL takes `effect_1` for `Effect_1`: read as a column of its own, it left a harmless spell a hit."""
        row = spell(91001, Effect_1=2)
        for column in ("effect_1", "EFFECT_1", "effectaura_1"):
            with self.subTest(column=column):
                line = f"UPDATE `spell_dbc` SET `{column}` = 3 WHERE `ID` = 91001;"
                self.assertRegex(self.refusal((91001,), layer=(row, line)), r"layer\.sql line 2: .*spell_dbc")

    def test_a_row_after_an_update_refuses_the_file(self):
        """The rows are read first and the UPDATEs after them, so a file with another order would be read wrong."""
        row, harmless = spell(91001, Effect_1=2), spell(91001, Effect_1=3)
        hurts = "UPDATE `spell_dbc` SET `Effect_1` = 2 WHERE `ID` = 91001;"
        gone = "DELETE FROM `spell_dbc` WHERE `ID` = 91001;"
        for name, lines, number in (("update first", (hurts, harmless), 2), ("deleted", (row, hurts, gone), 3),
                                    ("written again", (row, hurts, gone, harmless), 3)):
            with self.subTest(name=name):
                self.assertRegex(self.refusal((91001,), layer=lines), rf"layer\.sql line {number}: .*spell_dbc")
        note = "-- `spell_dbc` ends here"
        self.assertIsNone(self.refusal((91001,), layer=(gone, row, hurts, note, "DELETE FROM `spell_group`;")))

    def test_a_table_that_names_none_is_refused_until_it_says_so(self):
        self.assertRegex(self.refusal(None), r"Synthetic.*hits")
        self.assertIsNone(self.refusal(()))

    def test_a_new_table_names_none(self):
        table = stim.Dungeon(key="x", label="X", sessions=(), session_names=(), gates=(), judge=lambda _: [], scope="",
                             overlay="", deadline_s=1)
        self.assertIsNone(table.hits)

    def test_the_stonecore_s_are_the_judge_s(self):
        self.assertEqual(set(stonecore_stim.DUNGEON.hits), set(stonecore.HIT_SPELLS))

    def test_the_temple_s_are_the_observer_s(self):
        """The judge's hit lines leave out Nothingness, which the observer only counts, for the mechanics line."""
        lib = (SRC / "Lib" / "DojoTjsRun.cpp").read_text("utf-8")
        boss = re.search(r"std::optional<Boss> HitBoss\(uint32_t spell\)\s*\{(.*?)\n\}", lib, re.S).group(1)
        runtime = (SRC / "Runtime" / "DojoTjsObserver.cpp").read_text("utf-8")
        watched = re.search(r"bool Watched\(uint32 spell\) \{(.*?)\}", runtime).group(1)
        self.assertIn("HitBoss(spell)", watched)
        spells = named_ids("DojoTjsRun.h", boss + watched) - {0}  # 0 is the Sha's melee, no spell
        self.assertLess(set(tjs.HIT_SPELLS) - {0}, spells)
        self.assertEqual(set(tjs_stim.DUNGEON.hits), spells)

    def test_blackrock_s_are_the_observer_s(self):
        text = (SRC / "Lib" / "DojoBrc.cpp").read_text("utf-8")
        body = re.search(r"bool CountsLaterSpell\(uint32_t spell\)\s*\{(.*?)\n\}", text, re.S).group(1)
        self.assertEqual(set(brc_stim.DUNGEON.hits), named_ids("DojoBrc.h", body) | {SKULLCRACKER_BLOW})

    def test_the_throne_s_are_the_observer_s(self):
        text = (SRC / "Runtime" / "DojoTottObserver.cpp").read_text("utf-8")
        body = re.search(r"void ModifySpellDamageTaken\(.*?\n    \}\n", text, re.S).group(0)
        self.assertEqual(set(tott_stim.DUNGEON.hits),
                         named_ids("DojoTott.h", " ".join(re.findall(r"spellInfo->Id != (Id::\w+)", body))))
        self.assertEqual(tott_diag.DUNGEON.hits, tott_stim.DUNGEON.hits)


if __name__ == "__main__":
    unittest.main()
