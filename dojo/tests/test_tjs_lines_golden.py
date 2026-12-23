"""The Temple of the Jade Serpent stimuli's lines: modules/mod-dojo/tests/fixtures/tjs_lines.jsonl, which the C++ tests
format byte for byte (TestTjs.cpp), read back through the judge's own parsers, with each case's and part's fields."""

import json
import unittest
from pathlib import Path

from leeroy_dojo.realm import gates, tjs

FIXTURE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "tests" / "fixtures" / "tjs_lines.jsonl"


def load_cases():
    return [json.loads(line) for line in FIXTURE.read_bytes().decode("utf-8").split("\n") if line.strip()]


class TjsLinesGoldenTest(unittest.TestCase):
    def test_every_line_reads_back_as_its_fields(self):
        for case in load_cases():
            with self.subTest(line=case["line"]):
                kind = case["kind"]
                raw, = gates.raw([case["line"]], tjs.STIM_TAG)
                self.assertEqual(raw.pop("name"), kind)
                typed = gates.typed(raw, tjs.stim_schema(kind, raw), kind, tjs.BOSSES)
                self.assertEqual(set(raw), set(typed), "a field the judge does not read")
                want = {k: tuple(v) if isinstance(v, list) else v for k, v in case["fields"].items()}
                self.assertEqual(list(typed), list(want), "the fields' order")
                for name, value in want.items():
                    if isinstance(value, float):
                        self.assertAlmostEqual(typed[name], value, places=2)
                    else:
                        self.assertEqual(typed[name], value, name)

    def test_every_stimulus_case_and_part_has_a_line(self):
        cases = load_cases()
        self.assertEqual({c["kind"] for c in cases}, set(tjs.STIM))
        self.assertEqual({c["fields"]["boss"] for c in cases if c["kind"] == "quickkill"} <= set(tjs.BOSSES), True)
        walls = {c["fields"]["case"] for c in cases if c["kind"] == "lorewalker-wipe"}
        self.assertIn("scroll-decay", walls)
        self.assertTrue(walls - {"scroll-decay"})
        self.assertEqual({c["fields"]["s7_part"] for c in cases if c["kind"] == "s7"}, {"a", "b"})
        self.assertEqual({c["fields"]["scroll_path"] for c in cases if c["kind"] == "lorewalker-wipe"},
                         {"object", "spawn_id", "none"})

    def test_every_line_is_its_kind_s_whole_schema(self):
        for case in load_cases():
            raw, = gates.raw([case["line"]], tjs.STIM_TAG)
            raw.pop("name")
            self.assertEqual(list(raw), list(tjs.stim_schema(case["kind"], raw)), case["line"])


if __name__ == "__main__":
    unittest.main()
