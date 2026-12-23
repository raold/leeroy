"""The Blackrock Caverns runner's assembly: one world session's Server.log cut into spans, each paired with its
dc_testruns.jsonl record by instanceId."""

import re
import unittest

from leeroy_dojo.realm import brc, brc_runs
from leeroy_dojo.realm.runs import SPLIT

ENGAGE = "brc_encounter boss=romogg event=engage ms=0 alive=5 deaths=0"


def pool(instance, pool_id=900):
    return f"dojo_brc_pool instance={instance} pool={pool_id} spawned=1 limit=1 entries=39978"


def mech(instance):
    return f"dojo_brc_mech instance={instance} chain_up=1"


def span_lines(instance, body=(ENGAGE,)):
    return [pool(instance), pool(instance, 901), *body, mech(instance)]


def record(instance, run_id="r1"):
    return {"runId": run_id, "instanceId": instance, "bossesKilled": 5, "durationS": 1800, "deaths": 0}


def cut(lines):
    return [(s.instance, s.lines, s.broken) for s in brc_runs.spans(lines)]


class SpanTest(unittest.TestCase):
    def test_a_span_runs_from_its_first_pool_line_through_its_mech_line(self):
        log = ["boot line", *span_lines(12, ("a", "b")), "between runs", *span_lines(13)]
        self.assertEqual(cut(log), [(12, span_lines(12, ("a", "b")), None), (13, span_lines(13), None)])

    def test_boundary_lines_are_found_as_the_judge_finds_its_tags(self):
        log = [f"prefix {line}" for line in span_lines(12)]
        self.assertEqual(cut(log), [(12, log, None)])

    def test_two_instances_never_interleave_in_a_span(self):
        cases = {
            "both close": [pool(12), "x", pool(13), "y", mech(12), "z", mech(13)],
            "the second never closes": [pool(12), "x", pool(13), mech(12)],
            "the second closes first": [pool(12), "x", pool(13), "y", mech(13), mech(12)],
        }
        for name, log in cases.items():
            with self.subTest(name):
                got = brc_runs.spans(log)
                self.assertEqual(sorted(s.instance for s in got), [12, 13])
                for s in got:
                    self.assertIsNotNone(s.broken, s.instance)
                    self.assertIn(str(s.instance), s.broken)
                    self.assertIn(str(25 - s.instance), s.broken)  # it names the other instance

    def test_another_instances_mech_line_inside_a_span_breaks_it(self):
        got = cut([pool(12), "x", mech(13), mech(12)])
        self.assertEqual([(i, b is None) for i, _, b in got], [(12, False), (13, False)])
        self.assertEqual(got[1][1], [mech(13)])

    def test_a_span_without_its_mech_line_is_broken(self):
        self.assertEqual(cut([pool(12), "x"]), [(12, [pool(12), "x"], "instance 12: no mech line")])

    def test_a_mech_line_without_its_pool_line_is_broken(self):
        self.assertEqual(cut(["x", mech(12)]), [(12, [mech(12)], "instance 12: mech line without its pool line")])

    def test_a_boundary_line_without_a_usable_instance_breaks_every_open_span(self):
        unusable = ["dojo_brc_pool pool=900 spawned=1 limit=1 entries=39978", "dojo_brc_mech instance=x1 chain_up=1",
                    "dojo_brc_pool instance=12 instance=12 pool=900", "dojo_brc_mech instance=0 chain_up=1",
                    "dojo_brc_mech instance= chain_up=1"]
        for line in unusable:
            with self.subTest(line=line):
                got = cut([pool(12), "x", line, mech(12)])
                self.assertEqual(len(got), 1)
                self.assertIsNotNone(got[0][2])
                self.assertEqual(cut([line, "x"]), [])  # with no span open it opens none

    def test_a_reason_carries_ids_and_counts_only(self):
        secret = "whisper text from a member"
        for log in ([pool(12), secret], [pool(12), secret, pool(13), mech(12), mech(13)], [secret, mech(12)],
                    [pool(12), f"dojo_brc_mech instance={secret}", mech(12)]):
            for s in brc_runs.spans(log):
                with self.subTest(reason=s.broken):
                    self.assertNotIn("whisper", s.broken or "")
                    self.assertRegex(s.broken or "", r"^[a-z0-9 ':]*$")


class PairTest(unittest.TestCase):
    def test_each_record_takes_the_span_of_its_instance_in_record_order(self):
        spans = brc_runs.spans(span_lines(12, ("a",)) + span_lines(13, ("b",)))
        runs = brc_runs.pair(spans, [record(13, "r2"), record(12, "r1")])
        self.assertEqual([(r.record["runId"], r.lines, r.no_lines) for r in runs],
                         [("r2", span_lines(13, ("b",)), None), ("r1", span_lines(12, ("a",)), None)])

    def test_a_record_without_an_instance_has_no_lines(self):
        spans = brc_runs.spans(span_lines(12))
        for value in (None, 0, -1, True, "12", 12.0):
            with self.subTest(value=value):
                rec = record(12)
                if value is None:
                    del rec["instanceId"]
                else:
                    rec["instanceId"] = value
                run, = brc_runs.pair(spans, [rec])
                self.assertEqual((run.record, run.lines, run.no_lines), (rec, [], "record: no instance"))

    def test_a_record_whose_instance_has_no_span_has_no_lines(self):
        run, = brc_runs.pair(brc_runs.spans(span_lines(12)), [record(14)])
        self.assertEqual((run.lines, run.no_lines), ([], "instance 14: no span"))

    def test_a_broken_span_gives_its_reason(self):
        run, = brc_runs.pair(brc_runs.spans([pool(12), "x"]), [record(12)])
        self.assertEqual((run.lines, run.no_lines), ([], "instance 12: no mech line"))

    def test_an_instance_with_two_spans_or_two_records_is_never_paired(self):
        twice = brc_runs.spans(span_lines(12) + span_lines(12))
        run, = brc_runs.pair(twice, [record(12)])
        self.assertEqual((run.lines, run.no_lines), ([], f"instance 12: {SPLIT} (2 spans)"))
        runs = brc_runs.pair(brc_runs.spans(span_lines(12)), [record(12, "r1"), record(12, "r2")])
        self.assertEqual([(r.lines, r.no_lines) for r in runs], [([], "instance 12: 2 records")] * 2)

    def test_a_span_no_record_names_is_left_out(self):
        runs = brc_runs.pair(brc_runs.spans(span_lines(12) + span_lines(13)), [record(13)])
        self.assertEqual([r.record["instanceId"] for r in runs], [13])

    def test_a_paired_run_is_judged_from_its_span(self):
        spans = brc_runs.spans(["boot"] + span_lines(12) + ["after"])
        run, = brc_runs.pair(spans, [record(12)])
        self.assertIsInstance(run, brc.Run)
        self.assertFalse(run.manual or run.crashed)
        self.assertEqual(brc._raw(run.lines, "brc_encounter"), brc._raw([ENGAGE], "brc_encounter"))
        self.assertTrue(re.fullmatch(r"dojo_brc_mech instance=12 .*", run.lines[-1]))


if __name__ == "__main__":
    unittest.main()
