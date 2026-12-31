"""The stimuli's prepare step refuses a dungeon that counts as a hit a spell that does no damage. The Stonecore's judge
once counted a Seismic Shard's missile, which only triggers the spell that hurts: its bar read no hits and passed. Each
dungeon's table names its hit spells (Dungeon.hits), held here to the judge's or the observer's own. A spell is read as
the dojo world has it: the dungeon's own files over the original game's Spell.dbc, which is made up here."""

import dataclasses
import re
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import (brc_stim, stim, stonecore, stonecore_stim, tjs, tjs_stim, tott_diag, tott_stim,
                               vortex_pinnacle, vortex_pinnacle_stim)
from test_tott_stim import spell_dbc

SRC = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src"
SKULLCRACKER_BLOW = 75428  # what 75543 triggers: the observer finds it in the core's own spell data
EFFECT, AURA = {1: 71, 2: 72, 3: 73}, {1: 95, 2: 96, 3: 97}  # Spell.dbc's fields, by slot (the core's DBCStructure.h)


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
        self.dbc = Path(temporary.name) / "assets" / "dbc" / "Spell.dbc"
        self.dbc.parent.mkdir(parents=True)
        self.layout = SimpleNamespace(data=temporary.name, assets=str(self.dbc.parent.parent))
        self.original({17: {}})
        self.core_rows = set()  # the spells the core itself has in the dojo world's spell_dbc
        loaded = patch.object(stim, "missing_rows", side_effect=self.missing_rows)
        loaded.start()
        self.addCleanup(loaded.stop)

    def original(self, spells):
        self.dbc.write_bytes(spell_dbc(spells))

    def missing_rows(self, _layout, sources):
        """A dojo world with the files' rows loaded, and the core's own."""
        held = self.core_rows | {int(n) for path in self.sql.glob("*.sql")
                                 for n in re.findall(r"INTO `spell_dbc` .*VALUES \((\d+)", path.read_text("utf-8"))}
        lacking = set(sources.get(("spell_dbc", "ID"), ())) - held
        return {"spells": len(lacking)} if lacking else {}

    def read(self, hits, *spells, layer=()):
        """(why the run is refused, the layer of each spell counted as a hit)."""
        (self.sql / "place.sql").write_text(
            "\n".join(("INSERT INTO `creature` (`guid`, `id`) VALUES (9001, 1);", *spells)) + "\n", encoding="utf-8")
        (self.sql / "layer.sql").write_text("\n".join(layer) + "\n", encoding="utf-8")
        table = dataclasses.replace(brc_stim.DUNGEON, label="Synthetic", slugs=("place",), hits=hits,
                                    spell_slugs=("layer",) if layer else ())
        why = stim.content_refusal(self.layout, table)
        return (why, {}) if why else stim.hit_layers(self.layout, table)

    def refusal(self, hits, *spells, layer=()):
        return self.read(hits, *spells, layer=layer)[0]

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

    def test_a_damage_aura_counts_only_under_an_effect_that_applies_it(self):
        """The core's SpellEffectInfo::IsAura: a plain aura, a persistent area's and the six area auras."""
        for effect in (6, 27, 35, 65, 119, 128, 129, 143):
            with self.subTest(effect=effect):
                self.assertIsNone(self.refusal((91001,), spell(91001, Effect_2=effect, EffectAura_2=3)))
        for effect in (64, 3, 28, 77, 164):  # a trigger, a dummy, a summon, a script's, an aura removed
            with self.subTest(effect=effect):
                self.assertRegex(str(self.refusal((91001,), spell(91001, Effect_2=effect, EffectAura_2=3))),
                                 r"91001 does no damage \(place\.sql\)")

    def test_an_aura_left_over_from_the_original_does_no_damage(self):
        """Ours turns a damage aura into a trigger and leaves the aura's column as it was."""
        self.original({91001: {EFFECT[1]: 6, AURA[1]: 3}})
        change = "UPDATE `spell_dbc` SET `Effect_1` = 64 WHERE `ID` = 91001;"
        for spells, layer in (((spell(91001, Effect_1=64),), ()), ((), (spell(91001), change))):
            with self.subTest(spells=spells, layer=layer):
                self.assertRegex(str(self.refusal((91001,), *spells, layer=layer)), r"91001 does no damage")
        self.assertIsNone(self.refusal((91001,), layer=(spell(91001),)))  # unchanged, it still hurts

    def test_a_spell_of_the_original_game_is_read_from_the_world_s_spell_dbc(self):
        """A boss may cast one that no file of ours holds: Karsh's Cleave is one."""
        for slot in (1, 2, 3):
            for number, value in ((EFFECT[slot], {EFFECT[slot]: 31}), (AURA[slot], {EFFECT[slot]: 6, AURA[slot]: 3})):
                with self.subTest(field=number):
                    self.original({17: {}, 91050: value, 91051: {}})
                    self.assertIsNone(self.refusal((91050,)))
        self.original({91050: {EFFECT[1]: 3}, 91051: {EFFECT[1]: 2}})
        self.assertRegex(self.refusal((91050, 91051)), r": 91050 does no damage \(Spell\.dbc\);")

    def test_a_spell_in_neither_is_refused(self):
        self.original({91050: {EFFECT[1]: 2}})
        self.assertRegex(self.refusal((91002, 91050), spell(91001, Effect_1=2)),
                         r": 91002 is neither in its --sql-out files nor in Spell\.dbc;")

    def test_a_spell_our_files_change_counts_with_our_values(self):
        for ours, theirs, why in ((dict(Effect_1=3), {EFFECT[1]: 2}, "91001 does no damage (place.sql)"),
                                  (dict(Effect_1=2), {EFFECT[1]: 3}, None)):
            self.original({91001: theirs})
            got = self.refusal((91001,), spell(91001, **ours))
            self.assertIn(why, got) if why else self.assertIsNone(got)
            change = f"UPDATE `spell_dbc` SET `Effect_1` = {ours['Effect_1']} WHERE `ID` = 91001;"
            got = self.refusal((91001,), layer=(spell(91001, Effect_1=0), change))
            self.assertIn(why.replace("place", "layer"), got) if why else self.assertIsNone(got)

    def test_a_column_our_row_leaves_out_keeps_the_original_s_value(self):
        """So does one that is NULL: the core loads spell_dbc that way since 2026-11-29 (DBCDatabaseLoader)."""
        self.original({91001: {EFFECT[1]: 2}, 91002: {EFFECT[2]: 6}})
        for row in (spell(91001), spell(91001, Effect_2=3), spell(91001, Effect_1="NULL"),
                    spell(91002, EffectAura_2=3)):
            with self.subTest(row=row):
                self.assertIsNone(self.refusal((int(re.search(r"\((9100\d)", row).group(1)),), row))
        nulled = "UPDATE `spell_dbc` SET `Effect_1` = NULL WHERE `ID` = 91001;"
        self.assertIsNone(self.refusal((91001,), layer=(spell(91001, Effect_1=3), nulled)))
        self.assertRegex(self.refusal((91003,), layer=(spell(91003, Effect_1=2), nulled.replace("91001", "91003"))),
                         r"91003 does no damage")

    def test_a_column_the_later_file_s_row_leaves_out_is_the_original_s_not_the_earlier_file_s(self):
        """The later row takes the earlier one's place whole, so only the original lies under it."""
        harmful, harmless = spell(91001, Effect_1=2), spell(91001, Effect_1=3)
        later = spell(91001, Effect_2=3)
        self.original({91001: {EFFECT[1]: 3}})
        self.assertRegex(str(self.refusal((91001,), harmful, layer=(later,))), r"91001 does no damage \(layer\.sql\)")
        self.original({91001: {EFFECT[1]: 2}})
        self.assertIsNone(self.refusal((91001,), harmless, layer=(later,)))

    def test_a_missing_or_unreadable_spell_dbc_is_refused_never_skipped(self):
        """Even where the dungeon's files hold every spell: what they leave out is the original's."""
        whole = spell_dbc({17: {}, 91001: {EFFECT[1]: 2}})
        row = spell(91001, Effect_1=2)
        self.assertIsNone(self.refusal((91001,), row))
        header = lambda *numbers: struct.pack("<4s4I", b"WDBC", *numbers)  # noqa: E731
        for name, data in (("empty", b""), ("another file", b"PK" + whole[2:]), ("cut short", whole[:-700]),
                           ("longer than it says", whole + b"\0"), ("a header alone", whole[:12]),
                           ("other fields", header(2, 173, 936, 1) + whole[20:]),
                           ("records of another size", header(2, 234, 692, 1) + whole[20:])):
            with self.subTest(name=name):
                self.dbc.write_bytes(data)
                self.assertRegex(str(self.refusal((91001,), row)), r"Spell\.dbc: not a whole 3\.3\.5a Spell\.dbc")
        self.dbc.unlink()
        self.assertRegex(str(self.refusal((91001,), row)), r"Spell\.dbc: cannot read it \(FileNotFoundError\)")
        self.dbc.mkdir()  # what can't be opened, on any system
        self.assertRegex(str(self.refusal((91001,), row)), r"Spell\.dbc: cannot read it \(\w+Error\)")
        self.assertIsNone(self.refusal((), row))  # nothing counted, nothing to read

    def test_a_row_of_the_core_s_own_over_the_original_is_refused(self):
        """The core ships some thousand rows in spell_dbc, and the world loads them over Spell.dbc: what this reader
        would say of such a spell is not what the world has."""
        self.original({91050: {EFFECT[1]: 2}, 91051: {EFFECT[1]: 2}})
        self.core_rows = {91050}
        why = self.refusal((91050, 91051))
        self.assertRegex(why, r"spell_dbc holds 1 row for .*91050, 91051.*none of its --sql-out files")
        self.assertIsNone(self.refusal((91051,)))
        self.assertIsNone(self.refusal((91050,), spell(91050, Effect_1=2)))  # ours, then

    def test_an_update_of_a_spell_no_file_gives_a_row_is_refused(self):
        """It changes a row of the core's own or nothing, and the original's values must not stand for either."""
        points = "UPDATE `spell_dbc` SET `EffectBasePoints_1` = 9 WHERE `ID` = 91050;"
        for original in ({91050: {EFFECT[1]: 2}}, {17: {}}):  # the second holds no such spell either
            with self.subTest(original=original):
                self.original(original)
                self.assertRegex(self.refusal((91050,), layer=(spell(91001, Effect_1=2), points)),
                                 r"91050 is updated in layer\.sql without a row of its own")

    def test_a_row_naming_a_column_in_another_case_refuses_the_file(self):
        """MySQL takes it for the same column; read as one of its own, the original's value would stand."""
        self.original({91001: {EFFECT[1]: 2}})
        for column in ("effect_1", "EFFECT_1", "effectaura_2"):
            with self.subTest(column=column):
                self.assertRegex(self.refusal((91001,), spell(91001, **{column: 3})), r"place\.sql: .*another case")
        row = spell(91001, Effect_1=3).replace("`ID`", "`id`")
        self.assertRegex(self.refusal((91001,), row), r"place\.sql: .*another case")

    def test_the_report_names_each_spell_s_layer(self):
        self.original({91001: {EFFECT[1]: 2}, 91050: {EFFECT[1]: 31}})
        points = "UPDATE `spell_dbc` SET `EffectBasePoints_1` = 9 WHERE `ID` = 91004;"
        why, layers = self.read((91050, 91001, 91003, 91004), spell(91001, Effect_1=2), spell(91004, Effect_1=2),
                                layer=(spell(91003, Effect_1=2), points))
        self.assertIsNone(why)
        self.assertEqual(layers, {"91001": "place.sql", "91003": "layer.sql", "91004": "layer.sql",
                                  "91050": "Spell.dbc"})
        self.assertEqual(self.read(()), (None, {}))

    def test_a_spell_of_the_dungeon_s_own_layer_is_read_there(self):
        self.assertIsNone(self.refusal((91001,), layer=(spell(91001, Effect_1=2),)))
        self.assertRegex(self.refusal((91001,), layer=(spell(91001, Effect_1=3),)), r"91001.*no damage")

    def test_the_layer_s_row_is_the_one_the_world_has(self):
        """The layer is loaded after the dungeon's own files, so its row counts for a spell both hold."""
        harmful, harmless = spell(91001, Effect_1=2), spell(91001, Effect_1=3)
        self.assertRegex(self.refusal((91001,), harmful, layer=(harmless,)), r"91001 does no damage \(layer\.sql\)")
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

    def test_the_pinnacle_s_are_the_judge_s_and_the_observer_s(self):
        header = (SRC / "Lib" / "DojoVortexPinnacleRun.h").read_text("utf-8")
        values = dict(re.findall(r"\b(\w+) = (\d+)[,;]", header))
        lib = (SRC / "Lib" / "DojoVortexPinnacleRun.cpp").read_text("utf-8")
        rules = re.search(r"HitRules = \{(.*?)\};", lib, re.S).group(1)
        observed = {int(values[name]) for name in re.findall(r"\{ (\w+), Boss::", rules)}
        self.assertEqual(len(observed), 5)
        self.assertEqual(set(vortex_pinnacle.HIT_SPELLS), observed)
        self.assertEqual(set(vortex_pinnacle_stim.DUNGEON.hits or ()), observed)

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
