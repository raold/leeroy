"""Tests for level90_items.py. They need no MySQL, no DBC and none of the game's own tables."""
import contextlib
import csv
import glob
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import level90_items as items  # noqa: E402

P308 = 404  # the source's budget for a head, chest or leg item at item level 308


class Rules(unittest.TestCase):
    def test_budget_is_the_design_table(self):
        self.assertEqual([371, 396, 423, 438, 520, 557, 600, 600],
                         [round(items.budget(level)) for level in (284, 308, 333, 346, 410, 435, 463, 476)])

    def test_each_role(self):
        for source, inventory, role, weapon, want in (
            ({3: 212, 7: 319, 49: 142, 31: 142}, 1, "agility", False, {3: 183, 7: 184, 38: 220, 31: 139, 32: 139}),
            ({5: 212, 7: 319, 31: 142, 49: 142}, 20, "caster", False, {45: 201, 7: 146, 5: 146, 31: 139, 36: 139}),
            ({4: 118, 7: 177, 49: 79, 36: 79}, 11, "strength", False, {4: 133, 7: 147, 36: 77, 32: 77}),
            ({4: 212, 7: 319, 14: 142, 49: 142}, 5, "tank", False, {4: 214, 7: 303, 14: 139, 12: 139}),
            ({4: 85, 7: 177, 31: 69, 49: 118}, 16, "tank", False, {4: 102, 7: 145, 31: 68, 12: 116}),
            ({3: 200}, 12, "agility", False, {38: 392}),
            ({5: 200}, 12, "caster", False, {45: 229}),
        ):
            with self.subTest(inventory=inventory, role=role):
                self.assertEqual(want, items.convert_stats(source, 308, inventory, role, weapon, P308))

    def test_weapon_stats_fit_the_slot_they_have_here(self):
        mace = {5: 91, 7: 136, 6: 61, 49: 61, 45: 1216}
        wand = {5: 91, 7: 136, 49: 65, 31: 53, 45: 1216}
        bow = {3: 212, 7: 319, 32: 152, 31: 124}
        self.assertEqual({5: 107, 7: 107, 6: 60, 36: 60, 45: 952},
                         items.convert_stats(mace, 308, 21, "caster", True, P308))
        self.assertEqual({45: 63, 7: 46, 5: 46, 31: 38, 36: 47},
                         items.convert_stats(wand, 308, 26, "caster", True, P308))
        want = {3: 57, 7: 58, 38: 69, 32: 47, 31: 38}
        self.assertEqual(want, items.convert_stats(bow, 308, 15, "agility", True, P308))
        self.assertEqual(want, items.convert_stats(bow, 308, 26, "agility", True, P308), "a gun shares the wand's type")

    def test_mastery_with_haste_and_crit_present_adds_to_one(self):
        source = {7: 150, 32: 100, 36: 100, 49: 50}
        caster = items.convert_stats({5: 100, **source}, 284, 1, "caster", False, 371)
        agility = items.convert_stats({3: 100, **source}, 284, 1, "agility", False, 371)
        self.assertEqual((100, 150), (caster[32], caster[36]))
        self.assertEqual((150, 100), (agility[32], agility[36]))

    def test_the_source_is_never_scaled_up(self):
        self.assertEqual(100, items.convert_stats({4: 100, 7: 150, 32: 100}, 200, 1, "tank", False, 150)[32])

    def test_weapons_and_armour_follow_the_curve(self):
        self.assertEqual((406, 610), items.weapon_damage("one-hand", 308, 1800, 337, 506))
        self.assertEqual((290, 539), items.weapon_damage("caster one-hand", 308, 2300, 925, 1719))
        self.assertEqual((669, 1243), items.weapon_damage("ranged", 308, 2900, 1573, 2922))
        self.assertEqual((653, 1213), items.weapon_damage("wand", 308, 1800, 362, 673))
        pieces = ((3, 1), (4, 5), (1, 16), (1, 20))  # mail helm, plate chest, cloak, robe
        self.assertEqual([1367, 3008, 202, 403], [items.armour(*piece, 308) for piece in pieces])
        self.assertEqual((10108, 283), (items.armour(6, 14, 308), items.block(308)))
        self.assertEqual(0, items.armour(0, 11, 308), "a ring has none")

    def test_the_limit_is_what_our_own_items_spend(self):
        self.assertAlmostEqual(1.88 * 371, items.stat_limit(284, 1))
        self.assertAlmostEqual(1.88 * 371 * 0.314, items.stat_limit(284, 15))
        self.assertAlmostEqual(2 / 3 * 30 + 0.5 * 20 + 0.855 * 10 + 5, items.weighted({7: 30, 38: 20, 45: 10, 32: 5}))


def source(sparse=(), item=()):
    """A plain ring in the source's own columns, with changes."""
    a = {"ID": "900001", "Display_lang": "Made-up Ring", "RequiredSkill": "0", "InventoryType": "11",
         "OverallQualityID": "3", "ItemLevel": "308", "RequiredLevel": "78", "Bonding": "1", "Flags_0": "528384",
         "ItemDelay": "0", "MinDamage_0": "0", "MaxDamage_0": "0", "BuyPrice": "213737", "SellPrice": "53434"}
    a.update({f"StatModifier_bonusStat_{n}": "-1" for n in range(10)})
    a.update({f"StatModifier_bonusAmount_{n}": "0" for n in range(10)})
    a.update({f"SocketType_{n}": "0" for n in range(3)})
    a.update({"StatModifier_bonusStat_0": "5", "StatModifier_bonusAmount_0": "118",
              "StatModifier_bonusStat_1": "7", "StatModifier_bonusAmount_1": "177"})
    b = {"ID": "900001", "ClassID": "4", "SubclassID": "0", "ItemRandomSuffixGroupID": "0", "DamageType_0": "0"}
    return {**a, **dict(sparse)}, {**b, **dict(item)}


class Refusals(unittest.TestCase):
    def test_a_plain_item_passes(self):
        items.check_source(*source(), [], None)
        items.check_source(*source(), [{"SpellID": "90886"}], 60490)

    def test_refuses_what_the_rules_do_not_know(self):
        for what, changed, effects, spell in (
            ("socket", source({"SocketType_1": "2"}), [], None),
            ("stat 40", source({"StatModifier_bonusStat_2": "40", "StatModifier_bonusAmount_2": "10"}), [], None),
            ("random", source(item={"ItemRandomSuffixGroupID": "7"}), [], None),
            ("class 15", source(item={"ClassID": "15"}), [], None),
            ("skill", source({"RequiredSkill": "164"}), [], None),
            ("inventory type 28", source({"InventoryType": "28"}), [], None),
            ("spell", source(), [{"SpellID": "90886"}], None),
            ("spell", source(), [], 60490),
        ):
            with self.subTest(what=what), self.assertRaises(ValueError) as refused:
                items.check_source(*changed, effects, spell)
            self.assertIn("900001", str(refused.exception))
            self.assertIn("Made-up Ring", str(refused.exception))
            self.assertIn(what, str(refused.exception))


RING_LOOK = {"entry": "37151", "name": "Band of Frosted Thorns", "class": "4", "subclass": "0", "InventoryType": "11",
             "displayid": "33728", "Material": "5", "sheath": "0", "SoundOverrideSubclass": "-1", "MaxDurability": "0",
             "RangedModRange": "0", "ammo_type": "0"}
MACE_LOOK = {**RING_LOOK, "entry": "37681", "class": "2", "subclass": "4", "InventoryType": "21", "displayid": "50603",
             "Material": "2", "sheath": "3", "MaxDurability": "90"}
MACE = ({"Display_lang": "Made-up Mace", "InventoryType": "13", "Flags_0": "0", "ItemDelay": "2300",
         "MinDamage_0": "925", "MaxDamage_0": "1719", "StatModifier_bonusStat_2": "45",
         "StatModifier_bonusAmount_2": "1216"}, {"ClassID": "2", "SubclassID": "4"})


def batch(*entries):
    return {"name": "Made-up Keep", "map": 1, "bosses": [{"entry": 1, "name": "Somebody", "drops": 1,
                                                          "items": list(entries)}]}


def ring(**changes):
    return {"id": 900001, "name": "Made-up Ring", "role": "caster", "look": 37151, **changes}


def tables(sparse, item, effects=()):
    return {"sparse": {900001: sparse}, "item": {900001: item}, "effects": {900001: list(effects)},
            "points": {308: P308}}


class Rows(unittest.TestCase):
    looks = {37151: RING_LOOK, 37681: MACE_LOOK}

    def convert(self, entry, sparse_and_item, effects=()):
        templates, dbc = items.item_rows(batch(entry), tables(*sparse_and_item, effects), self.looks)
        self.assertEqual([900001], list(templates))
        self.assertEqual([900001], list(dbc))
        return templates[900001], dbc[900001]

    def test_a_ring(self):
        row, dbc = self.convert(ring(), source())
        want = {"entry": 900001, "name": "Made-up Ring", "class": 4, "subclass": 0, "InventoryType": 11, "Quality": 3,
                "ItemLevel": 308, "RequiredLevel": 78, "bonding": 1, "BuyPrice": 213737, "SellPrice": 53434,
                "displayid": 33728, "Material": 5, "AllowableClass": -1, "AllowableRace": -1, "armor": 0, "block": 0,
                "dmg_max1": 0, "DisenchantID": 54, "RequiredDisenchantSkill": 325, "spellid_1": 0, "spelltrigger_1": 0}
        self.assertEqual(want, {column: row[column] for column in want})
        self.assertEqual(524288, row["Flags"], "unique-equipped stays, a later era's flag goes")
        self.assertEqual({5: 81, 7: 81, 45: 112}, items.stats_of(row))
        self.assertEqual({"ID": 900001, "ClassID": 4, "SubclassID": 0, "Sound_Override_Subclassid": -1, "Material": 5,
                          "DisplayInfoID": 33728, "InventoryType": 11, "SheatheType": 0}, dbc)

    def test_a_caster_one_hander_is_a_main_hand(self):
        row, dbc = self.convert(ring(name="Made-up Mace", look=37681), source(*MACE))
        self.assertEqual((21, 21), (row["InventoryType"], dbc["InventoryType"]))
        self.assertEqual((290, 539, 2300), (row["dmg_min1"], row["dmg_max1"], row["delay"]))
        self.assertEqual((50603, 2, 3, 90), tuple(row[c] for c in ("displayid", "Material", "sheath", "MaxDurability")))
        self.assertEqual(952, items.stats_of(row)[45])

    def test_a_mapped_spell_works_when_worn(self):
        row, _ = self.convert(ring(spell=60490), source(), [{"SpellID": "90886"}])
        self.assertEqual((60490, 1), (row["spellid_1"], row["spelltrigger_1"]))

    def test_mistakes_in_the_batch_are_all_listed(self):
        for what, entry, changed in (
            ("is called Made-up Ring", ring(name="Other Ring"), source()),
            ("look 37681 is another kind of item", ring(look=37681), source()),
            ("look 1 is not in looks.tsv", ring(look=1), source()),
            ("role agility", ring(role="agility"), source()),
            ("role healer", ring(role="healer"), source()),
            ("quality 4", ring(), source({"OverallQualityID": "4"})),
            ("socket", ring(), source({"SocketType_0": "2"})),
            ("no rule for a tank's trinket", ring(role="tank"),
             source({"InventoryType": "12", "StatModifier_bonusStat_0": "4"})),
        ):
            with self.subTest(what=what), self.assertRaises(ValueError) as refused:
                items.item_rows(batch(entry), tables(*changed), self.looks)
            self.assertIn("900001", str(refused.exception))
            self.assertIn(what, str(refused.exception))
        with self.assertRaises(ValueError) as refused:
            items.item_rows(batch(ring(role="healer"), ring(id=900002)), tables(*source()), self.looks)
        self.assertIn("900001", str(refused.exception))
        self.assertIn("900002 Made-up Ring: not in the source", str(refused.exception))

    def test_an_id_twice_in_a_batch_is_refused(self):
        with self.assertRaisesRegex(ValueError, "900001 is in the batch twice"):
            items.item_rows(batch(ring(), ring()), tables(*source()), self.looks)

    def test_taken_ids_are_refused(self):
        rows = {900001: {"name": "Made-up Ring"}}
        own, other = ("item_template", 900001, "Made-up Ring"), ("item_template", 5, "X")
        self.assertEqual([], items.clashes(rows, [own, other]))
        self.assertEqual(["900001 Made-up Ring: item_template has it as Sword of Others"],
                         items.clashes(rows, [("item_template", 900001, "Sword of Others")]))
        for place in ("server Item.dbc", "client Item.dbc"):
            self.assertEqual([f"900001 Made-up Ring: {place} has it"], items.clashes(rows, [(place, 900001, "")]))


class Command(unittest.TestCase):
    """The whole run on a made-up source folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.sql = os.path.join(self.folder, "sql")
        patcher = mock.patch.object(items, "SQL_DIR", self.sql)
        patcher.start()
        self.addCleanup(patcher.stop)
        sparse, item = source()
        self.csv("ItemSparse.csv", [sparse])
        self.csv("Item.csv", [item])
        self.csv("ItemEffect.csv", [{"ParentItemID": "5", "SpellID": "6"}])
        self.csv("RandPropPoints.csv", [{"ID": "308", "Epic_0": "404"}])
        self.csv("looks.tsv", [RING_LOOK], "\t")
        self.taken("item_template", 5, "Something")
        self.batch = os.path.join(self.folder, "made_up_keep.json")
        with open(self.batch, "w", encoding="utf-8") as f:
            json.dump(batch(ring()), f)

    def csv(self, name, rows, delimiter=","):
        with open(os.path.join(self.folder, name), "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, rows[0], delimiter=delimiter)
            writer.writeheader()
            writer.writerows(rows)

    def taken(self, place, number, name):
        self.csv("taken.tsv", [{"place": place, "id": number, "name": name}], "\t")

    def run_it(self, *more):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = items.main([self.batch, "--source", self.folder, *more])
        return code, out.getvalue()

    def test_writes_then_checks(self):
        path = os.path.join(self.sql, "leeroy_level90_items_made_up_keep.sql")
        self.assertEqual(1, self.run_it("--check")[0], "nothing there yet")
        self.assertFalse(os.path.exists(path), "--check writes nothing")
        self.assertEqual(0, self.run_it()[0])
        self.assertEqual(0, self.run_it("--check")[0])
        with open(path, "a", encoding="utf-8") as f:
            f.write("-- edited by hand\n")
        self.assertEqual(1, self.run_it("--check")[0])

    def test_a_clash_writes_nothing(self):
        self.taken("client Item.dbc", 900001, "")
        for more in ((), ("--check",)):
            code, out = self.run_it(*more)
            self.assertEqual(1, code)
            self.assertIn("900001 Made-up Ring: client Item.dbc has it", out)
        self.assertFalse(os.path.exists(self.sql))

    def test_a_refusal_writes_nothing(self):
        with open(self.batch, "w", encoding="utf-8") as f:
            json.dump(batch(ring(role="healer")), f)
        code, out = self.run_it()
        self.assertEqual(1, code)
        self.assertIn("role healer", out)
        self.assertFalse(os.path.exists(self.sql))

    def test_its_own_rows_are_no_clash(self):
        self.taken("item_template", 900001, "Made-up Ring")
        self.assertEqual(0, self.run_it()[0])


HERE = os.path.dirname(os.path.abspath(__file__))
KNOWN_STATS = {3, 4, 5, 6, 7, 12, 13, 14, 31, 32, 36, 37, 38, 45}


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class CommittedBatch:
    """The committed SQL of one batch: STEM names the batch file and its SQL."""
    STEM = None
    LEVEL, REQUIRED, CASTER_SPELL_POWER = 308, 78, 952  # item level, required level, a caster weapon's spell power

    @classmethod
    def setUpClass(cls):
        cls.sql = read(os.path.join(items.SQL_DIR, f"leeroy_level90_items_{cls.STEM}.sql"))
        cls.templates, cls.dbc = items.read_sql(cls.sql)
        cls.batch = json.loads(read(os.path.join(HERE, "level90_items", f"{cls.STEM}.json")))
        cls.entries = {i["id"]: i for boss in cls.batch["bosses"] for i in boss["items"]}

    def holds_exactly(self, want):
        self.assertEqual(want, sorted(self.entries))
        self.assertEqual(want, sorted(self.templates))
        self.assertEqual(want, sorted(self.dbc))
        for i, entry in self.entries.items():
            self.assertEqual(entry["name"], self.templates[i]["name"])

    def test_stat_totals_stay_within_our_budget(self):
        for i, row in self.templates.items():
            stats = items.stats_of(row)
            if row["class"] == 2 and (row["InventoryType"] == 21 or
                                      row["InventoryType"] == 17 and self.entries[i]["role"] == "caster"):
                self.assertEqual(self.CASTER_SPELL_POWER, stats.pop(45),
                                 "a caster weapon pays for this with its damage")
            limit = items.stat_limit(row["ItemLevel"], row["InventoryType"])
            self.assertLessEqual(items.weighted(stats), limit, row["name"])
            if row["InventoryType"] != 12:
                self.assertGreater(items.weighted(stats), 0.9 * limit, row["name"])

    def test_no_mastery_and_only_known_stats(self):
        for row in self.templates.values():
            stats = items.stats_of(row)
            self.assertTrue(stats, row["name"])
            self.assertLessEqual(set(stats), KNOWN_STATS, row["name"])

    def test_server_and_client_columns_agree(self):
        for i, row in self.templates.items():
            self.assertEqual({"ID": i, "ClassID": row["class"], "SubclassID": row["subclass"],
                              "Sound_Override_Subclassid": row["SoundOverrideSubclass"], "Material": row["Material"],
                              "DisplayInfoID": row["displayid"], "InventoryType": row["InventoryType"],
                              "SheatheType": row["sheath"]}, self.dbc[i], row["name"])

    def test_every_row_is_a_rare_that_binds_at_the_batch_level(self):
        for row in self.templates.values():
            columns = ("ItemLevel", "RequiredLevel", "Quality", "bonding")
            self.assertEqual((self.LEVEL, self.REQUIRED, 3, 1), tuple(row[c] for c in columns), row["name"])
            self.assertEqual((-1, -1), (row["AllowableClass"], row["AllowableRace"]), row["name"])

    def test_the_sql_can_run_twice(self):
        self.assertEqual((self.templates, self.dbc), items.read_sql(self.sql + self.sql))

    def test_the_file_is_what_the_generator_writes(self):
        self.assertEqual(self.sql, items.write_sql(self.batch, f"{self.STEM}.json", self.templates, self.dbc))

    def test_damage_and_armour_follow_the_curve(self):
        for i, row in self.templates.items():
            slot, caster = row["InventoryType"], self.entries[i]["role"] == "caster"
            if row["class"] == 4:
                self.assertEqual(items.armour(row["subclass"], slot, self.LEVEL), row["armor"], row["name"])
                self.assertEqual(283 if row["subclass"] == 6 else 0, row["block"], row["name"])
                self.assertEqual((0, 0), (row["dmg_min1"], row["dmg_max1"]), row["name"])
                continue
            kind = {13: "one-hand", 21: "caster one-hand", 15: "ranged", 26: "wand" if caster else "ranged",
                    17: "caster two-hand" if caster else "two-hand"}[slot]
            dps = (row["dmg_min1"] + row["dmg_max1"]) / 2 * 1000 / row["delay"]
            self.assertAlmostEqual(items.WEAPON_DPS[kind] * items.budget(self.LEVEL) / 371, dps, delta=0.6,
                                   msg=row["name"])
            self.assertEqual((0, 0), (row["armor"], row["block"]), row["name"])

    def test_it_only_writes_the_two_tables(self):
        statements = [s for s in self.sql.split(";\n") if s.strip()]
        self.assertEqual(2, len(statements))
        self.assertIn("REPLACE INTO `item_dbc`", statements[0])
        self.assertIn("REPLACE INTO `item_template`", statements[1])


class BlackrockCaverns(CommittedBatch, unittest.TestCase):
    STEM = "blackrock_caverns"

    def test_the_sql_holds_exactly_the_batch(self):
        want = sorted([*range(55263, 55280), *range(55776, 55783), *range(55784, 55789)])
        self.assertEqual(29, len(want))
        self.holds_exactly(want)

    def test_the_drop_list(self):
        self.assertEqual([(39665, 1, 5), (39679, 1, 5), (39698, 1, 5), (39700, 1, 5), (39705, 2, 9)],
                         [(b["entry"], b["drops"], len(b["items"])) for b in self.batch["bosses"]])

    def test_both_trinkets_have_their_spell(self):
        spells = {i: (r["spellid_1"], r["spelltrigger_1"]) for i, r in self.templates.items() if r["spellid_1"]}
        self.assertEqual({55266: (65025, 1), 55787: (60490, 1)}, spells)

    def test_ids_are_unique_across_batches(self):
        seen = {}
        for path in glob.glob(os.path.join(items.SQL_DIR, "leeroy_level90_items_*.sql")):
            for i in items.read_sql(read(path))[0]:
                self.assertNotIn(i, seen, f"{os.path.basename(path)} and {seen.get(i)}")
                seen[i] = os.path.basename(path)
        self.assertGreaterEqual(len(seen), 29 + 21)


class ThroneOfTheTides(CommittedBatch, unittest.TestCase):
    """Normal mode. Its three trinkets (55237, 55251, 55256) carry no main stat, which these rules refuse."""
    STEM = "throne_of_the_tides"

    def test_the_sql_holds_exactly_the_batch(self):
        want = [55195, 55198, 55201, 55202, 55203, 55204, 55205, 55206, 55207, 55228, 55229, 55235, 55236, 55249,
                55250, 55252, 55253, 55254, 55255, 55258, 55259]
        self.assertEqual(21, len(want))
        self.holds_exactly(want)

    def test_the_drop_list(self):
        self.assertEqual([(40586, 1, 5), (40765, 1, 5), (40788, 1, 3), (44566, 2, 8)],
                         [(b["entry"], b["drops"], len(b["items"])) for b in self.batch["bosses"]])

    def test_no_trinket_and_no_spell(self):
        self.assertEqual({}, {i: r["spellid_1"] for i, r in self.templates.items() if r["spellid_1"]})
        self.assertFalse([r["name"] for r in self.templates.values() if r["InventoryType"] == 12])

    def test_the_two_handers(self):
        self.assertEqual({55228: 0, 55252: 0}, {i: r["armor"] for i, r in self.templates.items()
                                                if r["InventoryType"] == 17})
        self.assertEqual(952, items.stats_of(self.templates[55228])[45], "the staff's spell power")


class TempleOfTheJadeSerpent(CommittedBatch, unittest.TestCase):
    """Normal mode, Mists of Pandaria: item level 410 at its own required level 85. The 463 heroic copies and Je'lyu
    87544 are left out. Lorewalker Stonestep's list drops from his trial foes (the creature rows hold it)."""
    STEM = "temple_of_the_jade_serpent"
    LEVEL, REQUIRED, CASTER_SPELL_POWER = 410, 85, 1253

    def test_the_sql_holds_exactly_the_batch(self):
        want = list(range(80860, 80875))
        self.assertEqual(15, len(want))
        self.holds_exactly(want)

    def test_the_drop_list(self):
        self.assertEqual([(56448, 1, 3), (56843, 1, 3), (56732, 1, 3), (56439, 2, 6)],
                         [(b["entry"], b["drops"], len(b["items"])) for b in self.batch["bosses"]])

    def test_no_trinket_and_no_spell(self):
        self.assertEqual({}, {i: r["spellid_1"] for i, r in self.templates.items() if r["spellid_1"]})
        self.assertFalse([r["name"] for r in self.templates.values() if r["InventoryType"] == 12])

    def test_the_weapons(self):
        self.assertEqual({80872: 26, 80873: 13, 80874: 17}, {i: r["InventoryType"] for i, r in self.templates.items()
                                                             if r["class"] == 2})
        self.assertEqual(1253, items.stats_of(self.templates[80874])[45], "the staff's spell power")


class Stonecore(CommittedBatch, unittest.TestCase):
    """Normal mode: item level 316 at required level 81. Its trinkets 55795, 55810, 55814 and 55816 carry no main stat,
    which these rules refuse, and 55800 and 55821 are no gear in the source (class 15): the six are left out. Tear of
    Blood procs on heals in the source, so it gets a stock healer's proc."""
    STEM = "stonecore"
    LEVEL, REQUIRED = 316, 81

    def test_the_sql_holds_exactly_the_batch(self):
        want = [55792, 55793, 55794, 55796, 55797, 55798, 55799, 55801, 55802, 55803, 55804, 55811, 55812, 55813,
                55815, 55817, 55818, 55819, 55820]
        self.assertEqual(19, len(want))
        self.holds_exactly(want)

    def test_the_drop_list(self):
        self.assertEqual([(43438, 1, 4), (43214, 1, 4), (42188, 1, 4), (42333, 2, 7)],
                         [(b["entry"], b["drops"], len(b["items"])) for b in self.batch["bosses"]])

    def test_the_trinket_has_its_spell(self):
        spells = {i: (r["spellid_1"], r["spelltrigger_1"]) for i, r in self.templates.items() if r["spellid_1"]}
        self.assertEqual({55819: (64738, 1)}, spells)

    def test_the_weapons(self):
        self.assertEqual({55796: 13, 55801: 13, 55811: 17, 55813: 13, 55815: 17},
                         {i: r["InventoryType"] for i, r in self.templates.items() if r["class"] == 2})



class VortexPinnacle(CommittedBatch, unittest.TestCase):
    """Normal mode: item level 316 at required level 81. The bosses' normal gear is 20 items; its trinket 55845 Heart of
    Thunder carries no main stat, which these rules refuse, so it is left out, and so are the heroic copies
    (56356-56376, item level 346). Thundercall drops rarely from Asaad's normal table, but its heroic copy 56376 is a
    full member of his heroic list, so it is batch loot here."""
    STEM = "vortex_pinnacle"
    LEVEL, REQUIRED, CASTER_SPELL_POWER = 316, 81, 973

    def test_the_sql_holds_exactly_the_batch(self):
        want = [55830, 55831, 55832, 55833, 55834, 55835, 55838, 55839, 55840, 55841, 55842, 55844, 55846, 55847,
                55848, 55849, 55850, 55851, 55853]
        self.assertEqual(19, len(want))
        self.holds_exactly(want)

    def test_the_drop_list(self):
        self.assertEqual([(43878, 1, 5), (43873, 1, 5), (43875, 2, 9)],
                         [(b["entry"], b["drops"], len(b["items"])) for b in self.batch["bosses"]])

    def test_no_trinket_and_no_spell(self):
        self.assertEqual({}, {i: r["spellid_1"] for i, r in self.templates.items() if r["spellid_1"]})
        self.assertFalse([r["name"] for r in self.templates.values() if r["InventoryType"] == 12])

    def test_the_weapons(self):
        self.assertEqual({55834: 21, 55841: 13, 55846: 26, 55853: 26},
                         {i: r["InventoryType"] for i, r in self.templates.items() if r["class"] == 2})
        self.assertEqual(973, items.stats_of(self.templates[55834])[45], "the dagger's spell power")


class StormstoutBrewery(CommittedBatch, unittest.TestCase):
    """Normal mode, Mists of Pandaria: item level 410 at its own required level 85. The 463 heroic copies and the
    heroic-only Inelava 87545 are left out, and so are two quest items that are no gear (71636 Monstrous Egg,
    103651 Slosh of Brew). Yan-Zhu's two drops come from one list (the source's reference 80894)."""
    STEM = "stormstout_brewery"
    LEVEL, REQUIRED, CASTER_SPELL_POWER = 410, 85, 1253

    def test_the_sql_holds_exactly_the_batch(self):
        want = list(range(80892, 80904))
        self.assertEqual(12, len(want))
        self.holds_exactly(want)

    def test_the_drop_list(self):
        self.assertEqual([(56637, 1, 3), (56717, 1, 3), (59479, 2, 6)],
                         [(b["entry"], b["drops"], len(b["items"])) for b in self.batch["bosses"]])

    def test_no_trinket_and_no_spell(self):
        self.assertEqual({}, {i: r["spellid_1"] for i, r in self.templates.items() if r["spellid_1"]})
        self.assertFalse([r["name"] for r in self.templates.values() if r["InventoryType"] == 12])

    def test_the_weapons(self):
        self.assertEqual({80892: 13, 80894: 13, 80895: 26}, {i: r["InventoryType"] for i, r in self.templates.items()
                                                             if r["class"] == 2})


if __name__ == "__main__":
    unittest.main()
