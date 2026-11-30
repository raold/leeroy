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

    def add(self, sid, name, effects, rank="", attr=0, ex4=0, ex5=0, duration=1, interrupt=0):
        """effects: [(effect, aura, amount, misc)] with the amount as the game applies it (base + 1)."""
        r = [0] * ac.SPELL_FIELDS
        r[0], r[ac.F_ATTR], r[ac.F_ATTR_EX4], r[ac.F_ATTR_EX5] = sid, attr, ex4, ex5
        r[ac.F_DURATION], r[ac.F_AURA_INTERRUPT] = duration, interrupt
        for i, (effect, aura, amount, misc) in enumerate(effects):
            r[ac.F_EFFECT + i], r[ac.F_AURA + i], r[ac.F_MISC + i] = effect, aura, misc
            r[ac.F_DIE + i], r[ac.F_BASE + i] = 1, amount - 1
        r[ac.F_NAME], r[ac.F_RANK] = self.text(name), self.text(rank)
        self.rows.append(r)
        return self

    def spell_dbc(self, fields=ac.SPELL_FIELDS):
        rows = [r[:fields] + [0] * (fields - len(r)) for r in self.rows]
        return build_dbc(rows, bytes(self.strings), fields)

    @staticmethod
    def duration_dbc():
        # id 1 permanent (-1 ms), id 2 thirty minutes, id 3 twenty seconds
        return build_dbc([[1, -1, 0, -1], [2, 1800000, 0, 1800000], [3, 20000, 0, 20000]], b"\x00", 4)

    def catalog(self, picks=()):
        rows, _fc, string = ac.read_dbc(self.spell_dbc())
        drows, _f, _s = ac.read_dbc(self.duration_dbc())
        return ac.build_catalog(rows, string, ac.durations(drows), picks)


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

    def test_main_installs_and_writes(self):
        self.write(Spells().add(700, "Nether", [(AURA, 79, 500, 127)]).add(701, "Glyph", [(AURA, 4, 0, 1)]))
        src = os.path.join(self.tmp, "src")
        os.makedirs(src)
        for n in ac.ADDON_FILES:
            with open(os.path.join(src, n), "w", encoding="utf-8") as f:
                f.write("{ id = 701, note = \"x\" }\n" if n == "Picks.lua" else "-- " + n + "\n")
        out = os.path.join(self.tmp, "out")
        lines = []
        self.assertEqual(ac.main(["--data", self.data, "--out", out, "--install", src], print_fn=lines.append), 0)
        for n in ac.ADDON_FILES:
            self.assertTrue(os.path.isfile(os.path.join(out, n)), n)
        with open(os.path.join(out, "AuraData.lua"), encoding="utf-8") as f:
            lua = f.read()
        self.assertIn("[700] = {", lua)
        self.assertIn('[701] = { "Glyph"', lua)
        self.assertEqual(lines, ["auras 2 (damage 1, power 0, crit 0, haste 0, stats 0, mana 0, hit 0, survival 0, "
                                 "speed 0, ratings 0); picks 1"])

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
            self.assertEqual(ac.main(["--data", REAL_DATA, "--out", tmp], print_fn=lambda s: out.write(s)), 0)
            with open(os.path.join(tmp, "AuraData.lua"), encoding="utf-8") as f:
                lua = f.read()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertIn('[38688] = { "Nether Infusion", "", "+500% damage (all)", -1, 0 },', lua)
        self.assertIn('[42995] = { "Arcane Intellect", "Rank 7", "+60 intellect", 1800, 0 },', lua)


if __name__ == "__main__":
    unittest.main()
