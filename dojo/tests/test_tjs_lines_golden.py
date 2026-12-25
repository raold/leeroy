"""The Temple of the Jade Serpent's dojo lines: modules/mod-dojo/tests/fixtures/tjs_lines.jsonl, which the C++ tests
format byte for byte (TestTjs.cpp), read back through the judge's own parsers: the observer's run lines (Task 10's
contract, A11: the formatters with part A) and every stimulus's, with each case's and part's fields. The open line
starts a run's span and the mech line ends it; both name the instance, which the sets runner pairs with the dc record
and the judge does not read."""

import json
import unittest
from pathlib import Path

from leeroy_dojo.realm import gates, tjs

FIXTURE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "tests" / "fixtures" / "tjs_lines.jsonl"
TAGS = {"open": (tjs.OPEN_TAG, tjs.OPEN), "fight": ("dojo_tjs_fight", tjs.FIGHT), "hit": ("dojo_tjs_hit", tjs.HIT),
        "xp": ("dojo_tjs_xp", tjs.XP), "mech": ("dojo_tjs_mech", tjs.MECH), "end": (tjs.END_TAG, tjs.END)}


def load_cases():
    return [json.loads(line) for line in FIXTURE.read_bytes().decode("utf-8").split("\n") if line.strip()]


def read(case):
    """The line's raw fields, its typed fields and the schema they were read by; the mech line's instance is popped,
    as the judge never reads it."""
    kind = case["kind"]
    if kind in tjs.STIM:
        raw, = gates.raw([case["line"]], tjs.STIM_TAG)
        if raw.pop("name") != kind:
            raise AssertionError(f"a {kind} case whose line names another stimulus")
        schema = tjs.stim_schema(kind, raw)
        return raw, gates.typed(raw, schema, kind, tjs.BOSSES), schema
    tag, schema = TAGS[kind]
    raw, = gates.raw([case["line"]], tag)
    if kind == "mech" and not gates.COUNT.fullmatch(raw.pop("instance")):
        raise AssertionError("a mech line whose instance is not a count")
    return raw, gates.typed(raw, schema, tag, tjs.BOSSES), schema


class TjsLinesGoldenTest(unittest.TestCase):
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

    def test_every_stimulus_case_and_part_and_every_run_line_has_a_line(self):
        cases = load_cases()
        self.assertEqual({c["kind"] for c in cases}, set(tjs.STIM) | set(TAGS))
        self.assertEqual({c["fields"]["boss"] for c in cases if c["kind"] == "quickkill"} <= set(tjs.BOSSES), True)
        walls = {c["fields"]["case"] for c in cases if c["kind"] == "lorewalker-wipe"}
        self.assertIn("scroll-decay", walls)
        self.assertTrue(walls - {"scroll-decay"})
        self.assertEqual({c["fields"]["s7_part"] for c in cases if c["kind"] == "s7"}, {"a", "b"})
        self.assertEqual({c["fields"]["scroll_path"] for c in cases if c["kind"] == "lorewalker-wipe"},
                         {"object", "spawn_id", "none"})
        self.assertEqual({c["fields"]["variant"] for c in cases if c["kind"] == "fight"}, set(tjs.VARIANTS))
        self.assertIn(0, {c["fields"]["spell"] for c in cases if c["kind"] == "hit"})  # the Sha's melee
        ends = [c["fields"] for c in cases if c["kind"] == "end"]
        self.assertEqual({e["result"] for e in ends}, {"kill", "wipe", "reset", "lost", "unknown"})
        self.assertEqual({e["boss"] for e in ends}, set(tjs.BOSSES))

    def test_every_line_is_its_kind_s_whole_schema(self):
        for case in load_cases():
            raw, _, schema = read(case)
            self.assertEqual(list(raw), list(schema), case["line"][:120])

    def test_the_mech_line_carries_every_field_in_order(self):
        for case in (c for c in load_cases() if c["kind"] == "mech"):
            raw, = gates.raw([case["line"]], "dojo_tjs_mech")
            self.assertEqual(list(raw), ["instance", *tjs.MECH])


if __name__ == "__main__":
    unittest.main()
