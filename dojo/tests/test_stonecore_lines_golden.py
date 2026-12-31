"""The Stonecore's dojo lines: modules/mod-dojo/tests/fixtures/sc_lines.jsonl, which the C++ tests format byte for byte
(TestStonecore.cpp), read back through the judge's own parsers (realm/stonecore.py): every run line of the contract and
every stimulus's, with R11's step line. The open line starts a run's span and the mech line ends it; both name the
instance, which the sets runner pairs with the dc record and the judge does not read."""

import json
import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import gates, stonecore

FIXTURE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "tests" / "fixtures" / "sc_lines.jsonl"
RUN_H = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src" / "Lib" / "DojoStonecoreRun.h"
# Counts that show a bar's own count could have counted (gate rule H). The judge reads them apart from its schemas, so
# a line without them stays good for the rest: C5 needs azil_followers_max and C9-S8 the evades. No bar reads the wells.
EXPOSURE = {"mech": {"azil_followers_max": "count|na", "azil_wells_max": "count|na"},
            "azil-wipe": {"evades": "count|na"}}
TAGS = {"open": (stonecore.OPEN_TAG, stonecore.OPEN), "fight": (stonecore.FIGHT_TAG, stonecore.FIGHT),
        "intro": (stonecore.INTRO_TAG, stonecore.INTRO), "gone": (stonecore.GONE_TAG, stonecore.GONE),
        "door": (stonecore.DOOR_TAG, stonecore.DOOR),
        "hit": (stonecore.HIT_TAG, stonecore.HIT), "loot": (stonecore.LOOT_TAG, stonecore.LOOT_LINE),
        "gold": (stonecore.GOLD_TAG, stonecore.GOLD), "xp": (stonecore.XP_TAG, stonecore.XP),
        "reentry": (stonecore.REENTRY_TAG, stonecore.REENTRY), "m1": (stonecore.M1_TAG, stonecore.M1),
        "mech": (stonecore.MECH_TAG, {**stonecore.MECH, **EXPOSURE["mech"]})}


def load_cases():
    return [json.loads(line) for line in FIXTURE.read_bytes().decode("utf-8").split("\n") if line.strip()]


def read(case):
    """The line's raw fields, its typed fields and the schema they were read by. The mech line's instance is popped, as
    the judge never reads it; the re-entry's move is read by its own word rule; a step line is read as R11 reads it."""
    kind = case["kind"]
    if kind == "step":
        raw, = gates.raw([case["line"]], stonecore.STEP_TAG)
        if not stonecore.STEP.fullmatch(raw["step"]) or raw["result"] not in ("ok", "timeout") or \
                raw["name"] not in stonecore.STIM or raw["forced"] not in ("0", "1"):
            raise AssertionError("a bad step line")
        return raw, {**raw, "forced": int(raw["forced"])}, {"name": 0, "step": 0, "result": 0, "forced": 0}
    if kind in stonecore.STIM:
        raw, = gates.raw([case["line"]], stonecore.STIM_TAG)
        if raw.pop("name") != kind:
            raise AssertionError(f"a {kind} case whose line names another stimulus")
        schema = {**stonecore.STIM[kind], **EXPOSURE.get(kind, {})}
        return raw, gates.typed(raw, schema, kind, stonecore.BOSSES), schema
    tag, schema = TAGS[kind]
    raw, = gates.raw([case["line"]], tag)
    if kind == "mech" and not gates.COUNT.fullmatch(raw.pop("instance")):
        raise AssertionError("a mech line whose instance is not a count")
    typed = gates.typed(raw, schema, tag, stonecore.BOSSES)
    if kind == "reentry":
        if not stonecore.MOVE.fullmatch(raw["move"]):
            raise AssertionError("a re-entry whose move is not a word")
        typed["move"] = raw["move"]
        schema = {**schema, "move": "move"}
    return raw, typed, schema


class StonecoreLinesGoldenTest(unittest.TestCase):
    def test_every_line_reads_back_as_its_fields(self):
        for case in load_cases():
            with self.subTest(line=case["line"][:120]):
                raw, typed, _ = read(case)
                self.assertEqual(set(raw), set(typed), "a field the judge does not read")
                want = {k: tuple(v) if isinstance(v, list) else v for k, v in case["fields"].items()}
                if case["kind"] == "mech":
                    want.pop("instance")
                self.assertEqual(list(typed), list(want), "the fields' order")
                for name, value in want.items():
                    if isinstance(value, float):
                        self.assertAlmostEqual(typed[name], value, places=2)
                    else:
                        self.assertEqual(typed[name], value, name)

    def test_every_run_line_stimulus_and_step_has_a_line(self):
        cases = load_cases()
        self.assertEqual({c["kind"] for c in cases}, set(stonecore.STIM) | set(TAGS) | {"step"})
        self.assertEqual({c["fields"]["boss"] for c in cases if c["kind"] == "wipe"}, {"corborus", "slabhide"})
        self.assertEqual({c["fields"]["point"] for c in cases if c["kind"] == "restart"}, {"corborus", "slabhide"})
        self.assertEqual({c["fields"]["result"] for c in cases if c["kind"] == "step"}, {"ok", "timeout"})
        self.assertEqual({c["fields"]["forced"] for c in cases if c["kind"] == "step"}, {0, 1})
        self.assertEqual({c["fields"]["attackable"] for c in cases if c["kind"] == "restart"}, {0, 1})
        self.assertEqual({c["fields"]["fixture_died"] for c in cases if c["kind"] == "azil-wipe"}, {0, 1})
        self.assertEqual({(c["fields"]["evades"], c["fields"]["fixture_alive"]) for c in cases
                          if c["kind"] == "azil-evade"}, {(1, 1), (0, 1), (None, 0)})
        self.assertIn(-1, {(c["fields"]["ms"] > 0) - (c["fields"]["ms"] < 0) for c in cases if c["kind"] == "gone"})
        mechs = [c["fields"] for c in cases if c["kind"] == "mech"]
        self.assertTrue(any(all(v is not None for v in m.values()) for m in mechs), "a mech line with every field")
        self.assertTrue(any(m["fol_deaths"] is None and m["intro_order_ok"] is None and m["azil_land_ms"] is None
                            for m in mechs), "a mech line with its na fields")
        self.assertTrue(any(m["azil_evades"] == 1 and m["azil_land_ms"] is None for m in mechs),
                        "an Azil evade in a run without her kill")

    def test_every_line_is_its_kind_s_whole_schema(self):
        for case in load_cases():
            raw, _, schema = read(case)
            self.assertEqual(list(raw), list(schema), case["line"][:120])

    def test_the_mech_line_carries_every_field_in_order(self):
        for case in (c for c in load_cases() if c["kind"] == "mech"):
            raw, = gates.raw([case["line"]], stonecore.MECH_TAG)
            self.assertEqual(list(raw), ["instance", *TAGS["mech"][1]])

    def test_the_new_counts_change_no_verdict(self):
        """Additive: the judge reads a line with them as it reads one without, so an older run's lines stay good."""
        for case in (c for c in load_cases() if c["kind"] in EXPOSURE):
            tag, schema = ((stonecore.MECH_TAG, stonecore.MECH) if case["kind"] == "mech" else
                           (stonecore.STIM_TAG, stonecore.STIM[case["kind"]]))
            old = case["line"]
            for name in EXPOSURE[case["kind"]]:
                self.assertNotIn(name, schema)
                old = re.sub(rf" {name}=\S+", "", old)
            self.assertNotEqual(old, case["line"])
            rows = [gates.typed(gates.raw([line], tag)[0], schema, tag, stonecore.BOSSES)
                    for line in (old, case["line"])]
            self.assertEqual(rows[0], rows[1])


class RunIdsTest(unittest.TestCase):
    """The observer's run writes C1's gone lines for the judge's 14 and C3's door lines for its two walls: the C++
    lists (DojoStonecoreRun.h) are the judge's own."""

    def test_the_gone_members_and_the_walls_are_the_judge_s(self):
        text = RUN_H.read_bytes().decode("utf-8")
        members = re.search(r"GoneMembers = \{ \{(.*?)\} \};", text, re.S).group(1)
        self.assertEqual({int(g): int(e) for g, e in re.findall(r"\{ (\d+), (\d+) \}", members)},
                         stonecore.GONE_EXPECTED)
        walls = re.search(r"WallGuids = \{ ([\d, ]+) \};", text).group(1)
        entry = re.search(r"WallEntry = (\d+);", text).group(1)
        self.assertEqual({int(g): int(entry) for g in walls.split(",")}, stonecore.WALLS_EXPECTED)


if __name__ == "__main__":
    unittest.main()
