"""The foundation stimuli's lines: modules/mod-dojo/tests/fixtures/found_lines.jsonl, which the C++ tests format byte
for byte, read back through the judge's own parsers."""

import json
import unittest
from pathlib import Path

from leeroy_dojo.realm import brc, found

FIXTURE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "tests" / "fixtures" / "found_lines.jsonl"
TAGS = {"regen": ("dojo_found_regen", found.REGEN), "equip": ("dojo_found_equip", found.EQUIP),
        "lift": ("dojo_found_lift", found.LIFT), "regear": ("dojo_found_regear", found.REGEAR),
        "arena": ("dojo_found_arena", found.ARENA), "charter": ("dojo_found_charter", found.CHARTER)}


def cases():
    return [json.loads(line) for line in FIXTURE.read_bytes().decode().splitlines() if line.strip()]


class FoundLinesGoldenTest(unittest.TestCase):
    def test_every_line_reads_back_as_its_typed_fields_in_schema_order(self):
        for case in cases():
            with self.subTest(line=case["line"]):
                tag, schema = TAGS[case["kind"]]
                raw, = brc._raw([case["line"]], tag)
                self.assertEqual(list(raw), list(schema))
                if case.get("malformed"):
                    with self.assertRaises(brc.Malformed):
                        found._rows([case["line"]], tag, schema)
                    continue
                typed, = found._rows([case["line"]], tag, schema)
                self.assertEqual(typed, case["typed"])

    def test_every_line_kind_is_covered(self):
        self.assertEqual({case["kind"] for case in cases()}, set(TAGS))
        self.assertTrue(any(case.get("malformed") for case in cases()))


if __name__ == "__main__":
    unittest.main()
