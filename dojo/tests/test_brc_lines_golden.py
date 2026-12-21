"""The Blackrock Caverns observer's lines: modules/mod-dojo/tests/fixtures/brc_lines.jsonl, which the C++ tests format
byte for byte, read back through the judge's own parsers."""

import json
import unittest
from pathlib import Path

from leeroy_dojo.realm import brc

FIXTURE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "tests" / "fixtures" / "brc_lines.jsonl"
TAGS = {"fight": ("dojo_brc_fight", brc.FIGHT), "mech": ("dojo_brc_mech", brc.MECH),
        "pool": ("dojo_brc_pool", brc.POOL), "flat": ("dojo_brc_flat", brc.FLAT)}


def load_cases():
    return [json.loads(line) for line in FIXTURE.read_bytes().decode("utf-8").split("\n") if line.strip()]


def expected(fields: dict) -> dict:
    return {k: tuple(v) if isinstance(v, list) else v for k, v in fields.items()}


class BrcLinesGoldenTest(unittest.TestCase):
    def test_every_line_reads_back_as_its_fields(self):
        for case in load_cases():
            with self.subTest(line=case["line"]):
                kind = case["kind"]
                if kind in brc.STIM:
                    raw, = brc._raw([case["line"]], "dojo_brc_stim")
                    self.assertEqual(raw.pop("name"), kind)
                    typed = brc._typed(raw, brc.STIM[kind], kind)
                else:
                    tag, schema = TAGS[kind]
                    raw, = brc._raw([case["line"]], tag)
                    typed = brc._typed(raw, schema, tag)
                self.assertEqual(set(raw), set(typed), "a field the judge does not read")
                self.assertEqual(typed, expected(case["fields"]))

    def test_the_mech_line_carries_every_counter_in_order(self):
        for case in (c for c in load_cases() if c["kind"] == "mech"):
            raw, = brc._raw([case["line"]], "dojo_brc_mech")
            self.assertEqual(list(raw), list(brc.MECH_COUNTERS))

    def test_the_fixture_covers_every_line_and_stimulus(self):
        kinds = {c["kind"] for c in load_cases()}
        self.assertEqual(kinds, set(TAGS) | set(brc.STIM))


if __name__ == "__main__":
    unittest.main()
