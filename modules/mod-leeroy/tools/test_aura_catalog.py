"""Tests for aura_catalog.py: synthetic Spell.dbc only; the real-file check skips when the server data is absent."""
import io
import os
import shutil
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aura_catalog as ac  # noqa: E402

REAL_DATA = "F:/azerothcore/build/bin/RelWithDebInfo/Data"


def build_dbc(rows, strings, fields):
    """rows: lists of `fields` ints (negative ones wrap); strings: the string block, starting with b"\\0"."""
    body = b"".join(struct.pack("<%dI" % fields, *[v & 0xFFFFFFFF for v in r]) for r in rows)
    return struct.pack("<4s4I", b"WDBC", len(rows), fields, fields * 4, len(strings)) + body + strings


class Spells:
    """A synthetic Spell.dbc and SpellDuration.dbc."""

    def __init__(self):
        self.rows, self.strings = [], bytearray(b"\x00")

    def text(self, s):
        if not s:
            return 0
        off = len(self.strings)
        self.strings += s.encode("utf-8") + b"\x00"
        return off

    def add(self, sid, name, effects, rank="", attr=0, ex4=0, ex5=0, duration=1, interrupt=0, fields=None):
        """effects: [(effect, aura, amount, misc[, target A[, trigger]])] with the amount as the game applies it
        (base + 1); fields: {Spell.dbc field index: value} for anything else."""
        r = [0] * ac.SPELL_FIELDS
        r[0], r[ac.F_ATTR], r[ac.F_ATTR_EX4], r[ac.F_ATTR_EX5] = sid, attr, ex4, ex5
        r[ac.F_DURATION], r[ac.F_AURA_INTERRUPT] = duration, interrupt
        for i, (effect, aura, amount, misc, *more) in enumerate(effects):
            r[ac.F_EFFECT + i], r[ac.F_AURA + i], r[ac.F_MISC + i] = effect, aura, misc
            r[ac.F_DIE + i], r[ac.F_BASE + i] = 1, amount - 1
            if more:
                r[ac.F_TARGET_A + i] = more[0]
            if len(more) > 1:
                r[ac.F_TRIGGER + i] = more[1]
        for k, v in (fields or {}).items():
            r[k] = v
        r[ac.F_NAME], r[ac.F_RANK] = self.text(name), self.text(rank)
        self.rows.append(r)
        return self

    def spell(self, sid, name, effects, rank="", fields=None, **kw):
        """A player's spell: on the global cooldown, effects on the caster unless they say otherwise."""
        f = {ac.F_START_RECOVERY_CATEGORY: ac.GCD_CATEGORY}
        f.update(fields or {})
        effects = [e if len(e) > 4 else e + (1,) for e in effects]
        return self.add(sid, name, effects, rank=rank, fields=f, **kw)

    def spell_dbc(self, fields=ac.SPELL_FIELDS):
        rows = [r[:fields] + [0] * (fields - len(r)) for r in self.rows]
        return build_dbc(rows, bytes(self.strings), fields)

    @staticmethod
    def duration_dbc():
        # id 1 permanent (-1 ms), id 2 thirty minutes, id 3 twenty seconds, id 4 nothing (0 ms)
        return build_dbc([[1, -1, 0, -1], [2, 1800000, 0, 1800000], [3, 20000, 0, 20000], [4, 0, 0, 0]],
                         b"\x00", 4)

    def catalog(self, picks=(), owners=None, ranks=None, groups=None):
        rows, _fc, string = ac.read_dbc(self.spell_dbc())
        drows, _f, _s = ac.read_dbc(self.duration_dbc())
        return ac.build_catalog(rows, string, ac.durations(drows), picks, owners, ranks, groups)


class Skills:
    """Synthetic SkillLine.dbc, SkillLineAbility.dbc and SkillRaceClassInfo.dbc."""

    MAGE_LINE, PET_LINE, TROLL_LINE, RIDING_LINE = 6, 188, 733, 148

    def __init__(self):
        self.lines = [[self.MAGE_LINE, ac.SKILL_CLASS], [self.PET_LINE, ac.SKILL_CLASS],
                      [self.TROLL_LINE, ac.SKILL_SECONDARY], [self.RIDING_LINE, ac.SKILL_SECONDARY]]
        self.srci = [[1, self.MAGE_LINE, -1, 128, 0x410], [2, self.TROLL_LINE, 128, 1535, 1170],
                     [3, self.RIDING_LINE, 1, 1503, 1170], [4, self.RIDING_LINE, 222, 1535, 1170]]
        self.sla = []

    def learn(self, line, *spell_ids):
        for sid in spell_ids:
            self.sla.append([len(self.sla) + 1, line, sid])
        return self

    def write(self, dbc_dir):
        for name, rows, fields in (("SkillLine.dbc", self.lines, 56), ("SkillLineAbility.dbc", self.sla, 14),
                                   ("SkillRaceClassInfo.dbc", self.srci, 8)):
            rows = [r + [0] * (fields - len(r)) for r in rows]
            with open(os.path.join(dbc_dir, name), "wb") as f:
                f.write(build_dbc(rows, b"\x00", fields))

    def owners(self):
        return ac.spell_owners(self.sla, ac.skill_owners([r + [0] * 54 for r in self.lines], self.srci))


AURA = ac.APPLY_AURA


class DescribeEffect(unittest.TestCase):
    def test_labels(self):
        cases = [
            ((79, 500, 127), ("damage", "+500% damage (all)")),
            ((79, 10, 4), ("damage", "+10% damage (fire)")),
            ((79, 10, 126), ("damage", "+10% damage")),
            ((13, 2000, 126), ("power", "+2000 spell power")),
            ((13, 50, 1), ("power", "+50 physical damage")),
            ((13, 40, 16), ("power", "+40 spell power (frost)")),
            ((29, 60, 3), ("stats", "+60 intellect")),
            ((137, 10, -1), ("stats", "+10% all stats")),
            ((85, 100, 0), ("mana", "+100 mana per 5 s")),
            ((72, -70, 127), ("mana", "-70% mana cost")),
            ((123, -300, 16), ("hit", "-300 enemy resistance (frost)")),
            ((87, -95, 127), ("survival", "-95% damage taken")),
            ((22, 100, 1), ("survival", "+100 armor")),
            ((22, 50, 126), ("survival", "+50 all resistances")),
            ((189, 130, 0x01FFFFFF), ("ratings", "+130 all ratings")),
            ((189, 20, (1 << 7) | (1 << 10)), ("ratings", "+20 hit and crit rating")),
            ((193, 200, 0), ("haste", "+200% haste")),
            ((31, 300, 0), ("speed", "+300% run speed")),
        ]
        for (aura, amount, misc), (cat, text) in cases:
            got = ac.describe_effect(aura, amount, misc)
            self.assertIsNotNone(got, (aura, amount, misc))
            self.assertEqual((got[0], got[1]), (cat, text))
            self.assertEqual(got[2], abs(amount))

    def test_harmful_or_unknown_is_none(self):
        self.assertIsNone(ac.describe_effect(79, -50, 127), "damage down")
        self.assertIsNone(ac.describe_effect(87, 400, 127), "damage taken up (Corporeality)")
        self.assertIsNone(ac.describe_effect(72, 20, 127), "mana cost up")
        self.assertIsNone(ac.describe_effect(61, 30, 0), "scale is not a stat aura")
        self.assertIsNone(ac.describe_effect(29, 10, 9), "unknown stat")
        self.assertIsNone(ac.describe_effect(85, 10, 2), "focus is not a listed power")
        self.assertIsNone(ac.describe_effect(22, 10, 0), "resistance with no school")


class BuildCatalog(unittest.TestCase):
    def test_keeps_clean_helpful_auras_strongest_first(self):
        s = Spells()
        s.add(100, "Small", [(AURA, 79, 10, 127)], duration=2)
        s.add(101, "Big", [(AURA, 79, 500, 127)])
        s.add(102, "Rage", [(AURA, 79, 300, 127), (AURA, 87, -95, 127), (AURA, 31, 100, 0)])
        cat = s.catalog()
        self.assertEqual(cat["order"]["damage"], [101, 102, 100])
        self.assertEqual(cat["order"]["survival"], [102])
        self.assertEqual(cat["order"]["speed"], [102])
        self.assertEqual(cat["spells"][100], ("Small", "", "+10% damage (all)", 1800, 0))
        self.assertEqual(cat["spells"][102][2], "+300% damage (all); -95% damage taken; +100% run speed")
        self.assertEqual(cat["spells"][101][3], -1)

    def test_rejects_mixed_harmful_and_breaking(self):
        s = Spells()
        s.add(200, "Corporeality", [(AURA, 79, 50, 127), (AURA, 87, 400, 127)])
        s.add(201, "Bloodlust", [(AURA, 193, 30, 0), (AURA, 61, 30, 0)])
        s.add(202, "Direct", [(2, 0, 100, 0)])  # school damage effect
        s.add(203, "Drink", [(AURA, 85, 500, 0)], interrupt=0x40000)  # ends on standing up
        s.add(204, "Enemy Aura", [(129, 79, 50, 127)])
        s.add(205, "", [(AURA, 79, 50, 127)])
        cat = s.catalog()
        self.assertEqual(cat["spells"], {})
        self.assertTrue(all(v == [] for v in cat["order"].values()))

    def test_change_map_interrupt_is_kept(self):
        s = Spells().add(210, "Zone Buff", [(AURA, 79, 20, 127)], interrupt=0x80000)
        self.assertIn(210, s.catalog()["spells"])

    def test_dedupes_same_name_and_summary(self):
        s = Spells()
        s.add(300, "Twin", [(AURA, 79, 50, 127)])
        s.add(301, "Twin", [(AURA, 79, 50, 127)])
        s.add(302, "Twin", [(AURA, 79, 60, 127)])
        cat = s.catalog()
        self.assertEqual(sorted(cat["spells"]), [300, 302])
        self.assertEqual(cat["order"]["damage"], [302, 300])

    def test_flags(self):
        s = Spells()
        s.add(400, "Plain", [(AURA, 79, 50, 127)])
        s.add(401, "Passive", [(AURA, 13, 100, 126)], attr=ac.ATTR0_PASSIVE)
        s.add(402, "Arena Ok", [(AURA, 79, 50, 127)], ex4=ac.ATTR4_ALLOW_ENTERING_ARENA)
        s.add(403, "Forced Off", [(AURA, 79, 50, 127)], attr=ac.ATTR0_PASSIVE, ex5=ac.ATTR5_REMOVE_ENTERING_ARENA)
        s.add(404, "Passive Area", [(35, 79, 50, 127)], attr=ac.ATTR0_PASSIVE)
        spells = s.catalog()["spells"]
        self.assertEqual(spells[400][4], 0)
        self.assertEqual(spells[401][4], ac.FLAG_ARENA | ac.FLAG_HIDDEN)
        self.assertEqual(spells[402][4], ac.FLAG_ARENA)
        self.assertEqual(spells[403][4], ac.FLAG_HIDDEN)
        self.assertEqual(spells[404][4], ac.FLAG_ARENA, "an area aura is sent to the client even when passive")

    def test_picks_outside_the_rule_are_described(self):
        s = Spells()
        s.add(500, "Glyph", [(AURA, 4, 0, 1)])
        s.add(501, "Mixed", [(AURA, 79, 30, 127), (AURA, 61, 30, 0)], duration=3)
        cat = s.catalog(picks=[500, 501, 999])
        self.assertEqual(cat["spells"][500], ("Glyph", "", "", -1, 0))
        self.assertEqual(cat["spells"][501], ("Mixed", "", "+30% damage (all)", 20, 0))
        self.assertNotIn(999, cat["spells"])
        self.assertNotIn(501, cat["order"]["damage"], "picks are not added to the categories")


MAGE, TROLL = Skills.MAGE_LINE, Skills.TROLL_LINE
ARMOR, FROST = 1, 16
MAGE_ARMOR_FLAGS = {ac.F_FAMILY: 3, ac.F_FAMILY_FLAGS: 0x02000000}


class Owners(unittest.TestCase):
    def test_class_and_racial_lines(self):
        sk = Skills().learn(MAGE, 10).learn(Skills.PET_LINE, 11).learn(TROLL, 12).learn(Skills.RIDING_LINE, 13)
        self.assertEqual(sk.owners(), {10: "MAGE", 12: ac.RACIAL})

    def test_a_class_line_wins_over_a_racial_one(self):
        sk = Skills().learn(TROLL, 10).learn(MAGE, 10)
        self.assertEqual(sk.owners(), {10: "MAGE"})
        sk = Skills().learn(MAGE, 10).learn(TROLL, 10)
        self.assertEqual(sk.owners(), {10: "MAGE"})


class ClassRule(unittest.TestCase):
    def owners(self, s, line=MAGE):
        return {r[0]: ("MAGE" if line == MAGE else ac.RACIAL) for r in s.rows}

    def test_buffs_shields_and_cooldowns(self):
        s = Spells()
        s.spell(1000, "Ice Armor", [(AURA, 22, 290, ARMOR), (AURA, 42, 1, 0), (AURA, 22, 6, FROST)], rank="Rank 1",
                fields=MAGE_ARMOR_FLAGS, duration=2)
        s.spell(1001, "Fire Ward", [(AURA, 69, 165, 4)], rank="Rank 1", duration=2,
                fields={ac.F_CATEGORY_RECOVERY: 30000})
        s.spell(1002, "Arcane Power", [(AURA, 108, 20, 0), (AURA, 108, 20, 14)], duration=3,
                fields={ac.F_RECOVERY: 120000, ac.F_START_RECOVERY_CATEGORY: 0})
        s.spell(1003, "Presence of Mind", [(AURA, 108, -100, 10)], duration=1,
                fields={ac.F_RECOVERY: 120000, ac.F_START_RECOVERY_CATEGORY: 0, ac.F_PROC_CHARGES: 1})
        cat = s.catalog(owners=self.owners(s))
        self.assertEqual(cat["order"]["class"], [1001, 1000])
        self.assertEqual(cat["order"]["cooldowns"], [1002, 1003])
        self.assertEqual(cat["spells"][1000], ("Ice Armor", "Rank 1", "+290 armor; +6 frost resistance", 1800, 0,
                                               "MAGE"))
        self.assertEqual(cat["spells"][1001][2:], ("absorbs 165 damage (fire)", 1800, ac.FLAG_CONSUMED, "MAGE"))
        self.assertEqual(cat["spells"][1002][2:], ("+20% spell damage and healing; drawback: +20% mana cost", 20,
                                                   ac.FLAG_DRAWBACK, "MAGE"))
        self.assertEqual(cat["spells"][1003][2:], ("instant casts; 1 charge", -1, ac.FLAG_CONSUMED, "MAGE"))
        self.assertTrue(all(1000 not in v for k, v in cat["order"].items() if k not in ac.CLASS_CATEGORIES),
                        "a class aura that is not all stats stays out of the stat categories")

    def test_left_out(self):
        s = Spells()
        good = [(AURA, 22, 100, ARMOR)]
        s.spell(1100, "Passive", good, attr=ac.ATTR0_PASSIVE)
        s.spell(1101, "Hidden Part", good, attr=ac.ATTR0_DO_NOT_DISPLAY)
        s.add(1102, "Proc Aura", [(AURA, 22, 100, ARMOR, 1)])  # no cooldown, no cost, off the GCD
        s.spell(1103, "Talent", [(AURA, 42, 1, 0, 1, 1104)], attr=ac.ATTR0_PASSIVE)
        s.spell(1104, "Triggered", good)
        s.spell(1105, "Evocation", good, fields={ac.F_ATTR_EX: 0x4, ac.F_START_RECOVERY_CATEGORY: ac.GCD_CATEGORY})
        s.spell(1106, "Moving Breaks It", good, interrupt=0x8)
        s.spell(1107, "Enemy Debuff", [(AURA, 22, -100, ARMOR, 6)])
        s.spell(1108, "Cat Form", [(AURA, 36, 0, 1)])
        s.spell(1109, "Renew", [(AURA, 8, 100, 0)])
        s.spell(1110, "Ice Block", [(AURA, 12, 0, 0)])
        s.spell(1111, "Envenom", [(AURA, 22, 100, ARMOR), (2, 0, 100, 0, 6)])
        s.spell(1112, "Mirror Image", [(AURA, 4, 0, 0), (ac.TRIGGER_SPELL, 0, 1, 0, 1, 1113)])
        s.add(1113, "Images", [(ac.TRIGGER_SPELL, 0, 1, 0, 1, 1114)])
        s.add(1114, "Image", [(28, 0, 1, 31216, 1)])
        s.spell(1115, "Instant Aura", good, duration=4)
        s.spell(1116, "Mount", [(AURA, 78, 0, 0), (AURA, 32, 100, 0)])
        cat = s.catalog(owners=self.owners(s))
        self.assertEqual(cat["order"]["class"], [])
        self.assertEqual(cat["order"]["cooldowns"], [])

    def test_dummy_and_trigger_effects_may_come_with_it(self):
        s = Spells()
        s.spell(1200, "Combustion", [(AURA, 108, 50, 15), (ac.TRIGGER_SPELL, 0, 1, 0, 1, 1201)],
                fields={ac.F_RECOVERY: 120000, ac.F_PROC_CHARGES: 3})
        s.add(1201, "Combustion Stacks", [(AURA, 57, 10, 0, 1)])
        cat = s.catalog(owners={1200: "MAGE"})
        self.assertEqual(cat["order"]["cooldowns"], [1200])
        self.assertEqual(cat["spells"][1200][2], "+50% crit damage; 3 charges")

    def test_a_cooldown_on_a_racial_line(self):
        s = Spells().spell(1300, "Berserking", [(AURA, 193, 20, 0)], rank="Racial", duration=3,
                           fields={ac.F_RECOVERY: 180000, ac.F_START_RECOVERY_CATEGORY: 0})
        cat = s.catalog(owners=self.owners(s, TROLL))
        self.assertEqual(cat["order"]["cooldowns"], [1300])
        self.assertEqual(cat["spells"][1300][5], ac.RACIAL)

    def test_short_cooldown_or_long_aura_is_a_buff(self):
        s = Spells()
        s.spell(1400, "Ice Barrier", [(AURA, 69, 438, 127)], duration=3, fields={ac.F_CATEGORY_RECOVERY: 30000})
        s.spell(1401, "Fear Ward", [(AURA, 77, 0, 5)], duration=2, fields={ac.F_RECOVERY: 180000})
        s.spell(1402, "Aspect", [(AURA, 31, 30, 0)], duration=1, fields={ac.F_RECOVERY: 60000})
        cat = s.catalog(owners=self.owners(s))
        self.assertEqual(sorted(cat["order"]["class"]), [1400, 1401, 1402])

    def test_order_by_class_name_then_highest_rank(self):
        s = Spells()
        for sid, rank, amount in ((1500, "Rank 1", 30), (1501, "Rank 3", 90), (1502, "Rank 2", 60)):
            s.spell(sid, "Frost Armor", [(AURA, 22, amount, ARMOR)], rank=rank)
        s.spell(1503, "Amplify Magic", [(AURA, 115, 16, 126)])
        s.spell(1504, "Battle Shout", [(AURA, 99, 15, 0)])
        owners = self.owners(s)
        owners[1504] = "WARRIOR"
        self.assertEqual(s.catalog(owners=owners)["order"]["class"], [1503, 1501, 1502, 1500, 1504])

    def test_summary_words(self):
        cases = [
            ((97, 120, 127), ("absorbs 120 damage for mana", False)),
            ((15, 3, 0), ("3 damage to attackers", False)),
            ((39, 0, 127), ("immune to all damage", False)),
            ((77, 0, 5), ("immune to fear", False)),
            ((74, 0, 4), None),
            ((108, -50, 14), ("-50% mana cost", False)),
            ((108, 20, 14), ("+20% mana cost", True)),
            ((108, 10, 21), None),
            ((107, 100, 7), ("+100% crit chance", False)),
            ((87, 5, 127), ("+5% damage taken", True)),
            ((79, -50, 127), ("-50% damage (all)", True)),
            ((14, 240, 126), ("+240 damage taken", True)),
            ((142, 60, 1), ("+60% armor", False)),
            ((24, 225, 0), ("restores mana", False)),
            ((4, 1, 0), None),
        ]
        for (aura, amount, misc), want in cases:
            self.assertEqual(ac.class_effect_text(aura, amount, misc), want, (aura, amount, misc))


class Exclusivity(unittest.TestCase):
    def row(self, sid, family, f0=0, f1=0, f2=0, dispel=0, ex=0):
        r = [0] * ac.SPELL_FIELDS
        r[0], r[ac.F_FAMILY], r[ac.F_DISPEL], r[ac.F_ATTR_EX] = sid, family, dispel, ex
        r[ac.F_FAMILY_FLAGS:ac.F_FAMILY_FLAGS + 3] = [f0, f1, f2]
        return r

    def test_spell_specific(self):
        cases = [
            (self.row(1, 3, f0=0x40000), "mage_armor"),
            (self.row(2, 3, f0=0x400), "arcane_brilliance"),
            (self.row(3, 3, f0=0x8), None),
            (self.row(4, 5, f1=0x20), "warlock_armor"),
            (self.row(5, 5, f1=0x20, dispel=ac.DISPEL_CURSE), None),
            (self.row(6, 9, f0=0x100000), "aspect"),
            (self.row(7, 9, f0=0x100000, dispel=ac.DISPEL_POISON), None),
            (self.row(8, 10, f0=0x02000000), "seal"),
            (self.row(9, 10, f0=0x2000), "hand"),
            (self.row(10, 10, f2=0x20), "paladin_aura"),
            (self.row(20184, 10, f2=0x20), None),
            (self.row(11, 11, f0=0x400, ex=ac.ATTR1_NO_THREAT), "elemental_shield"),
            (self.row(12, 11, f0=0x400), None),
            (self.row(13, 11, f1=0x20), "elemental_shield"),
            (self.row(48266, 15), "presence"),
            (self.row(14, 15), None),
        ]
        for r, want in cases:
            self.assertEqual(ac.spell_specific(r), want, r[0])

    def armors(self):
        s = Spells()
        s.spell(1600, "Ice Armor", [(AURA, 22, 290, ARMOR)], rank="Rank 1", fields=MAGE_ARMOR_FLAGS)
        s.spell(1601, "Ice Armor", [(AURA, 22, 930, ARMOR)], rank="Rank 2", fields=MAGE_ARMOR_FLAGS)
        s.spell(1602, "Molten Armor", [(AURA, 197, -5, 0)], fields={ac.F_FAMILY: 3, ac.F_FAMILY_FLAGS: 0x40000})
        s.spell(1603, "Mana Shield", [(AURA, 97, 120, 127)])
        s.add(1604, "Ice Armor", [(AURA, 22, 50, ARMOR)])  # an NPC's, not on a class line
        s.add(1605, "Ice Armor", [(AURA, 22, 60, ARMOR)])
        return s, {1600: "MAGE", 1601: "MAGE", 1602: "MAGE", 1603: "MAGE"}

    def test_without_the_database_ranks_go_by_name_for_class_spells(self):
        s, owners = self.armors()
        cat = s.catalog(owners=owners)
        self.assertEqual(cat["ex"], {1600: ["s:mage_armor", "r1600"], 1601: ["s:mage_armor", "r1600"],
                                     1602: ["s:mage_armor"]})
        self.assertEqual(cat["groups"], {"s:mage_armor": "one mage armor at a time"})

    def test_with_the_database(self):
        s, owners = self.armors()
        ranks = {1600: 1600, 1601: 1600, 1604: 1604, 1605: 1604}
        groups = {
            7: {"rule": 1, "desc": "Wards", "members": [1603, -8]},
            8: {"rule": 0, "desc": "", "members": [1604]},
            9: {"rule": 3, "desc": "Same Effect", "members": [1602, 1603]},
            10: {"rule": 2, "desc": "Lonely", "members": [1603]},
        }
        cat = s.catalog(owners=owners, ranks=ranks, groups=groups)
        self.assertEqual(cat["ex"][1601], ["s:mage_armor", "r1600"])
        self.assertEqual(cat["ex"][1605], ["g7", "r1604"], "nested group, and ranks expand to every rank")
        self.assertEqual(cat["ex"][1603], ["g7"], "rule 3 keeps both on; a group of one is dropped")
        self.assertEqual(cat["groups"]["g7"], "the server's Wards group")
        self.assertNotIn("g9", cat["groups"])
        self.assertNotIn("g10", cat["groups"])


class RenderAndMain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data = os.path.join(self.tmp, "Data")
        os.makedirs(os.path.join(self.data, "dbc"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, spells, fields=ac.SPELL_FIELDS):
        with open(os.path.join(self.data, "dbc", "Spell.dbc"), "wb") as f:
            f.write(spells.spell_dbc(fields))
        with open(os.path.join(self.data, "dbc", "SpellDuration.dbc"), "wb") as f:
            f.write(spells.duration_dbc())

    def test_render_escapes_and_lists(self):
        s = Spells().add(600, 'Quote "Q" \\ Back', [(AURA, 79, 50, 127)], rank="Rank 1")
        lua = ac.render_lua(s.catalog())
        self.assertIn('[600] = { "Quote \\"Q\\" \\\\ Back", "Rank 1", "+50% damage (all)", -1, 0 },', lua)
        self.assertIn("    damage = {\n      600,\n    },", lua)
        self.assertTrue(lua.startswith("-- generated by"))
        self.assertTrue(lua.rstrip().endswith("}"))

    def test_render_class_token_and_exclusivity(self):
        s = Spells()
        s.spell(610, "Frost Armor", [(AURA, 22, 30, ARMOR)], rank="Rank 1", fields=MAGE_ARMOR_FLAGS)
        s.spell(611, "Molten Armor", [(AURA, 197, -5, 0)], fields={ac.F_FAMILY: 3, ac.F_FAMILY_FLAGS: 0x40000})
        lua = ac.render_lua(s.catalog(owners={610: "MAGE", 611: "MAGE"}))
        self.assertIn('[610] = { "Frost Armor", "Rank 1", "+30 armor", -1, 0, "MAGE" },', lua)
        self.assertIn("    class = {\n      610, 611,\n    },", lua)
        self.assertIn("    cooldowns = {\n    },", lua)
        self.assertIn('  ex = {\n    [610] = "s:mage_armor",\n    [611] = "s:mage_armor",\n  },', lua)
        self.assertIn('  groups = {\n    ["s:mage_armor"] = "one mage armor at a time",\n  },', lua)

    def write_skills(self, skills):
        skills.write(os.path.join(self.data, "dbc"))

    def test_main_reads_the_database_for_ranks_and_groups(self):
        s = Spells()
        s.spell(620, "Dampen Magic", [(AURA, 14, -10, 126)], rank="Rank 1")
        s.spell(621, "Amplify Magic", [(AURA, 115, 16, 126)], rank="Rank 1")
        self.write(s)
        self.write_skills(Skills().learn(MAGE, 620, 621))
        sqls = []

        def runner(sql):
            sqls.append(sql)
            if "spell_ranks" in sql:
                return "620\t620\n621\t621\n"
            return "1100\t620\t1\tDampen/Amplify Magic\n1100\t621\t1\tDampen/Amplify Magic\n"
        out = os.path.join(self.tmp, "out")
        lines = []
        self.assertEqual(ac.main(["--data", self.data, "--out", out], print_fn=lines.append, runner=runner), 0)
        with open(os.path.join(out, "AuraData.lua"), encoding="utf-8") as f:
            lua = f.read()
        self.assertIn('[620] = "g1100",', lua)
        self.assertIn('["g1100"] = "the server\'s Dampen/Amplify Magic group",', lua)
        self.assertEqual(len(sqls), 2)
        self.assertEqual(lines[1], "exclusive: 2 auras in 1 groups; database: 2 ranks, 1 spell groups")

    def test_main_without_the_database(self):
        s = Spells()
        s.spell(630, "Ice Armor", [(AURA, 22, 290, ARMOR)], rank="Rank 1")
        s.spell(631, "Ice Armor", [(AURA, 22, 930, ARMOR)], rank="Rank 2")
        self.write(s)
        self.write_skills(Skills().learn(MAGE, 630, 631))

        def broken(sql):
            raise RuntimeError("mysql exit 1")
        for args, runner, note in ((["--no-db"], None, "no database (--no-db)"),
                                   ([], broken, "database: query failed (RuntimeError); ranks by name, no spell "
                                                "groups")):
            lines = []
            out = os.path.join(self.tmp, "out")
            self.assertEqual(ac.main(["--data", self.data, "--out", out] + args, print_fn=lines.append,
                                     runner=runner), 0)
            self.assertEqual(lines[1], "exclusive: 2 auras in 1 groups; " + note)
            with open(os.path.join(out, "AuraData.lua"), encoding="utf-8") as f:
                self.assertIn('[631] = "r630",', f.read())

    def test_main_installs_and_writes(self):
        self.write(Spells().add(700, "Nether", [(AURA, 79, 500, 127)]).add(701, "Glyph", [(AURA, 4, 0, 1)]))
        src = os.path.join(self.tmp, "src")
        os.makedirs(src)
        for n in ac.ADDON_FILES:
            with open(os.path.join(src, n), "w", encoding="utf-8") as f:
                f.write("{ id = 701, note = \"x\" }\n" if n == "Picks.lua" else "-- " + n + "\n")
        out = os.path.join(self.tmp, "out")
        lines = []
        self.assertEqual(ac.main(["--data", self.data, "--out", out, "--install", src, "--no-db"],
                                 print_fn=lines.append), 0)
        for n in ac.ADDON_FILES:
            self.assertTrue(os.path.isfile(os.path.join(out, n)), n)
        with open(os.path.join(out, "AuraData.lua"), encoding="utf-8") as f:
            lua = f.read()
        self.assertIn("[700] = {", lua)
        self.assertIn('[701] = { "Glyph"', lua)
        self.assertEqual(lines, ["auras 2 (damage 1, power 0, crit 0, haste 0, stats 0, mana 0, hit 0, survival 0, "
                                 "speed 0, ratings 0, class 0, cooldowns 0); picks 1",
                                 "exclusive: 0 auras in 0 groups; no database (--no-db); no skill DBCs, so no class "
                                 "buffs or cooldowns"])

    def test_main_refuses_the_source_folder(self):
        self.write(Spells().add(800, "Nether", [(AURA, 79, 500, 127)]))
        src = os.path.join(self.tmp, "src")
        os.makedirs(src)
        lines = []
        self.assertEqual(ac.main(["--data", self.data, "--out", src, "--install", src], print_fn=lines.append), 2)
        self.assertFalse(os.path.exists(os.path.join(src, "AuraData.lua")))
        self.assertIn("refused", lines[0])

    def test_main_refuses_another_layout(self):
        self.write(Spells().add(900, "Nether", [(AURA, 79, 500, 127)]), fields=220)
        lines = []
        self.assertEqual(ac.main(["--data", self.data, "--out", os.path.join(self.tmp, "o")],
                                 print_fn=lines.append), 2)
        self.assertIn("220 fields", lines[0])


@unittest.skipUnless(os.path.isfile(os.path.join(REAL_DATA, "dbc", "Spell.dbc")), "no server data here")
class RealSpellDbc(unittest.TestCase):
    def test_known_auras(self):
        tmp = tempfile.mkdtemp()
        try:
            out = io.StringIO()
            self.assertEqual(ac.main(["--data", REAL_DATA, "--out", tmp, "--no-db"],
                                     print_fn=lambda s: out.write(s)), 0)
            with open(os.path.join(tmp, "AuraData.lua"), encoding="utf-8") as f:
                lua = f.read()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertIn('[38688] = { "Nether Infusion", "", "+500% damage (all)", -1, 0 },', lua)
        self.assertIn('[42995] = { "Arcane Intellect", "Rank 7", "+60 intellect", 1800, 0, "MAGE" },', lua)
        self.assertIn('[43008] = { "Ice Armor", "Rank 6", "+930 armor; +40 frost resistance", 1800, 0, "MAGE" },',
                      lua)
        self.assertIn('[43039] = { "Ice Barrier", "Rank 8", "absorbs 3300 damage", 60, 4, "MAGE" },', lua)
        self.assertIn('[12043] = { "Presence of Mind", "", "instant casts; 1 charge", -1, 4, "MAGE" },', lua)
        self.assertIn('[12042] = { "Arcane Power", "", "+20% spell damage and healing; +20% periodic damage; '
                      'drawback: +20% mana cost", 15, 8, "MAGE" },', lua)
        self.assertIn('[43046] = "s:mage_armor r30482",', lua)
        classes = lua.split("    class = {")[1].split("    },")[0]
        cooldowns = lua.split("    cooldowns = {")[1].split("    },")[0]
        for sid in (43008, 43046, 43024, 43010, 43012, 43020, 43039, 48168, 48066, 6346, 47893, 57960, 49281,
                    49284, 53307, 48266, 57623, 61847):
            self.assertIn(" %d," % sid, classes, sid)
        for sid in (12042, 12472, 11129, 12043, 2825, 32182, 10060, 31884, 26297, 20572, 29166, 49016, 12292,
                    1719, 13750, 19574, 16166, 54428, 22812):
            self.assertIn(" %d," % sid, cooldowns, sid)
        self.assertIn(" 34471,", classes, "The Beast Within, Bestial Wrath's own part: no cooldown of its own")
        for sid in (55342, 51713, 12051, 45438):  # Mirror Image, Shadow Dance (a form), Evocation, Ice Block
            self.assertNotIn(" %d," % sid, classes + cooldowns, sid)


if __name__ == "__main__":
    unittest.main()
