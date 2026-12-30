"""The Blackrock Caverns observer's lines: modules/mod-dojo/tests/fixtures/brc_lines.jsonl, which the C++ tests format
byte for byte, read back through the judge's own parsers. The pool and mech lines also name their instance, which the
runner pairs with the dc record and the judge does not read."""

import json
import unittest
from pathlib import Path

from leeroy_dojo.realm import brc

FIXTURE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "tests" / "fixtures" / "brc_lines.jsonl"
# Counts that show a bar's own count could have counted (gate rule H). The judge has no floor on them yet.
EXPOSURE = {"raz_near_samples": "count", "stall_samples": "count", "dark_command_casts": "count|na"}
TAGS = {"fight": ("dojo_brc_fight", brc.FIGHT), "mech": ("dojo_brc_mech", {**brc.MECH, **EXPOSURE}),
        "pool": ("dojo_brc_pool", brc.POOL), "flat": ("dojo_brc_flat", brc.FLAT),
        "beam": ("dojo_brc_beam", brc.BEAM)}
BOUNDARY = ("pool", "mech")  # the lines that open and close a run's span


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
                fields = expected(case["fields"])
                if kind in BOUNDARY:
                    instance = raw.pop("instance")
                    self.assertTrue(brc.COUNT.fullmatch(instance))
                    self.assertEqual(int(instance), fields.pop("instance"))
                self.assertEqual(set(raw), set(typed), "a field the judge does not read")
                self.assertEqual(typed, fields)

    def test_the_mech_line_carries_every_counter_in_order(self):
        for case in (c for c in load_cases() if c["kind"] == "mech"):
            raw, = brc._raw([case["line"]], "dojo_brc_mech")
            self.assertEqual(list(raw), ["instance", *TAGS["mech"][1]])

    def test_only_the_plan_counters_may_read_na(self):
        """PM, 2026-12-24: a run beside a second instance has no plan counter to give; every other field the judge reads
        stays a count."""
        unread = [{k for k in brc.MECH if c["fields"][k] is None} for c in load_cases() if c["kind"] == "mech"]
        shared = [names for names in unread if names]
        self.assertEqual(len(shared), 1)
        plans = shared[0]
        self.assertEqual(plans, {k for k, kind in brc.MECH.items() if kind == "count|na"})
        self.assertEqual(plans, {"flicker_max_10s", "tank_released", "beam_plans", "karsh_plans"})

    def test_dark_command_casts_read_na_without_a_kill_of_corla(self):
        """0 would say that she never began one."""
        got = [c["fields"]["dark_command_casts"] for c in load_cases() if c["kind"] == "mech"]
        self.assertEqual(got, [11, 0, None])

    def test_the_fixture_covers_every_line_and_stimulus(self):
        kinds = {c["kind"] for c in load_cases()}
        self.assertEqual(kinds, set(TAGS) | set(brc.STIM))


if __name__ == "__main__":
    unittest.main()
