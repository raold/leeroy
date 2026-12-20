"""Tests for level90_items.py. They need no MySQL, no DBC and none of the game's own tables."""
import os
import sys
import unittest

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
        self.assertEqual([1367, 3008, 202, 403], [items.armour(*key, 308) for key in ((3, 1), (4, 5), (1, 16), (1, 20))])
        self.assertEqual((10108, 283), (items.armour(6, 14, 308), items.block(308)))
        self.assertEqual(0, items.armour(0, 11, 308), "a ring has none")

    def test_the_limit_is_what_our_own_items_spend(self):
        self.assertAlmostEqual(1.88 * 371, items.stat_limit(284, 1))
        self.assertAlmostEqual(1.88 * 371 * 0.314, items.stat_limit(284, 15))
        self.assertAlmostEqual(2 / 3 * 30 + 0.5 * 20 + 0.855 * 10 + 5, items.weighted({7: 30, 38: 20, 45: 10, 32: 5}))


def source(sparse=(), item=()):
    """A plain ring in the source's own columns, with changes."""
    a = {"ID": "900001", "Display_lang": "Made-up Ring", "RequiredSkill": "0", "InventoryType": "11"}
    a.update({f"StatModifier_bonusStat_{n}": "-1" for n in range(10)})
    a.update({f"StatModifier_bonusAmount_{n}": "0" for n in range(10)})
    a.update({f"SocketType_{n}": "0" for n in range(3)})
    a.update({"StatModifier_bonusStat_0": "5", "StatModifier_bonusAmount_0": "118",
              "StatModifier_bonusStat_1": "7", "StatModifier_bonusAmount_1": "177"})
    b = {"ID": "900001", "ClassID": "4", "SubclassID": "0", "ItemRandomSuffixGroupID": "0"}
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


if __name__ == "__main__":
    unittest.main()
