"""The dungeon gates' run assembly over any dungeon's boundary tags (runs.spans, runs.pair): Blackrock Caverns' spans
open at `dojo_brc_pool` and Throne of the Tides' at `dojo_tott_open`, and both close at their `_mech` line."""

import unittest

from leeroy_dojo.realm import brc, brc_runs, gates, runs, stonecore, tjs, tott

BRC = ("dojo_brc_pool", "dojo_brc_mech")
TOTT = ("dojo_tott_open", "dojo_tott_mech")


def tott_span(instance, body=("tott_encounter boss=nazjar event=engage ms=0 alive=5 deaths=0",)):
    return [f"dojo_tott_open instance={instance}", *body, f"dojo_tott_mech instance={instance} geyser=0"]


def record(instance, run_id="r1"):
    return {"runId": run_id, "instanceId": instance}


class TagsTest(unittest.TestCase):
    def test_a_tott_span_runs_from_its_open_line_through_its_mech_line(self):
        log = ["boot", *tott_span(7, ("a",)), "between", *tott_span(8)]
        self.assertEqual([(s.instance, s.lines, s.broken) for s in runs.spans(log, TOTT)],
                         [(7, tott_span(7, ("a",)), None), (8, tott_span(8), None)])

    def test_reasons_name_each_boundary_by_its_tag_s_last_word(self):
        found = runs.spans(["dojo_tott_mech instance=9 geyser=0"], TOTT)
        self.assertEqual([s.broken for s in found], ["instance 9: mech line without its open line"])
        found = runs.spans(["dojo_tott_open instance=9"], TOTT)
        self.assertEqual([s.broken for s in found], ["instance 9: no mech line"])

    def test_another_dungeon_s_lines_are_ordinary_lines(self):
        log = tott_span(7, ("dojo_brc_pool instance=3 pool=900", "dojo_brc_mech instance=3"))
        self.assertEqual([(s.instance, s.broken) for s in runs.spans(log, TOTT)], [(7, None)])

    def test_brc_runs_is_the_same_assembly_under_brc_s_tags(self):
        log = ["dojo_brc_pool instance=12 pool=900", "x", "dojo_brc_mech instance=12",
               "dojo_brc_pool instance=13 pool=900", "dojo_brc_pool instance=14 pool=900", "dojo_brc_mech instance=14",
               "dojo_brc_mech instance=15", "dojo_brc_pool instance=x"]
        cut = lambda found: [(s.instance, s.lines, s.broken) for s in found]
        self.assertEqual(cut(brc_runs.spans(log)), cut(runs.spans(log, BRC)))
        records = [record(12), record(13, "r2"), record(15, "r3")]
        self.assertEqual(brc_runs.pair(brc_runs.spans(log), records), runs.pair(runs.spans(log, BRC), records))


SPLIT = "split: the party left the map and came back"


def sc_span(instance, body=("sc_encounter boss=corborus event=engage ms=0 alive=5 deaths=0",)):
    return [f"dojo_sc_open instance={instance}", *body, f"dojo_sc_mech instance={instance} done_mask=15"]


class StonecorePairTest(unittest.TestCase):
    """PM 2026-12-23 (#733): the Stonecore's open line names its instance only (no seed), and a span joins the dc
    record that names the same instance, never its neighbour by order. Spans and records that do not match one to one
    leave the affected runs with no lines and a named reason (fail closed)."""

    SC = (stonecore.OPEN_TAG, stonecore.MECH_TAG)

    def paired(self, log, instances):
        return [(r.record["instanceId"], r.lines, r.no_lines)
                for r in runs.pair(runs.spans(log, self.SC), [record(i, f"r{n}") for n, i in enumerate(instances)])]

    def test_each_record_takes_its_own_instance_s_span_whatever_the_order(self):
        log = sc_span(21, ("a",)) + sc_span(22, ("b",)) + sc_span(23, ("c",))
        self.assertEqual(self.paired(log, [23, 21]), [(23, sc_span(23, ("c",)), None), (21, sc_span(21, ("a",)), None)])

    def test_a_record_without_its_span_gets_no_lines_never_a_neighbour_s(self):
        log = sc_span(21, ("a",)) + sc_span(24, ("d",))
        self.assertEqual(self.paired(log, [21, 22, 23]), [(21, sc_span(21, ("a",)), None),
                                                          (22, [], "instance 22: no span"),
                                                          (23, [], "instance 23: no span")])

    def test_an_instance_seen_twice_or_named_by_two_records_is_never_paired(self):
        self.assertEqual(self.paired(sc_span(21) + sc_span(21), [21]), [(21, [], f"instance 21: {SPLIT} (2 spans)")])
        self.assertEqual(self.paired(sc_span(21), [21, 21]), [(21, [], "instance 21: 2 records")] * 2)
        inside = ["dojo_sc_open instance=21", *sc_span(22), "dojo_sc_mech instance=21 done_mask=15"]
        self.assertEqual(self.paired(inside, [21, 22]),
                         [(21, [], "instance 21: instance 22's open line inside its span"),
                          (22, [], "instance 22: opened inside instance 21's span")])


class ReentryTest(unittest.TestCase):
    """A party back in a closed instance opens a second span under its id: pair keeps the record and gives it no
    lines (fail-closed), and the report counts each reason with its ids left out. A clean close and reopen (a
    full-party release, a recall) is named a split (#719 r2 note; PM 2026-12-23, Q-D1: every table, naming only)."""

    def test_a_party_that_left_the_map_and_came_back_is_named_a_split_with_no_lines(self):
        log = tott_span(7) + ["between"] + tott_span(7)
        [run] = runs.pair(runs.spans(log, TOTT), [record(7)])
        self.assertEqual((run.lines, run.no_lines), ([], f"instance 7: {SPLIT} (2 spans)"))
        log = tott_span(7) + tott_span(7) + tott_span(7)
        [run] = runs.pair(runs.spans(log, TOTT), [record(7)])
        self.assertEqual((run.lines, run.no_lines), ([], f"instance 7: {SPLIT} (3 spans)"))

    def test_a_second_span_that_is_broken_keeps_the_span_count(self):
        log = tott_span(7) + ["dojo_tott_mech instance=7 geyser=0"]
        [run] = runs.pair(runs.spans(log, TOTT), [record(7)])
        self.assertEqual((run.lines, run.no_lines), ([], "instance 7: 2 spans"))
        log = tott_span(7) + ["dojo_tott_open instance=7"]
        [run] = runs.pair(runs.spans(log, TOTT), [record(7)])
        self.assertEqual((run.lines, run.no_lines), ([], "instance 7: 2 spans"))

    def test_naming_a_split_changes_no_gate_s_verdict(self):
        """Q-D1 (PM 2026-12-23): naming only. Every dungeon's gates read a run's lines as there or not; the reason is
        detail, so a split and the old span count give each table the same verdicts."""
        record = {"runId": "r1", "instanceId": 7, "compSeed": 1, "level": 82, "gearIlvl": 245, "bossesKilled": 5,
                  "durationS": 600, "deaths": []}
        boot = gates.Boot(lines=("WORLD: World Initialized In 0 Minutes 41 Seconds",), errors=())
        ids = gates.LoadIds(entries=frozenset({1}), guids=frozenset({2}), spells=frozenset({3}),
                            scripts=frozenset({"x"}))
        judges = {"brc": lambda a: brc.judge(a, a[:5], {}, (boot,), ids),
                  "tott": lambda a: tott.judge(a, a[:5], {}, (boot,), ids, tott.LOAD_COUNTS),
                  "tjs": lambda a: tjs.judge(a, a[:5], {}, (boot,), ids, tjs.LOAD_COUNTS)}
        for key, judge in judges.items():
            with self.subTest(table=key):
                verdicts = [[(g.name, g.verdict) for g in judge([gates.Run(record=dict(record), lines=[],
                                                                           no_lines=reason)] * 10)]
                            for reason in ("instance 7: 2 spans", f"instance 7: {SPLIT} (2 spans)")]
                self.assertEqual(verdicts[0], verdicts[1])

    def test_reasons_are_counted_without_their_ids(self):
        found = runs.spans(tott_span(7) + tott_span(7) + tott_span(8), TOTT)
        paired = runs.pair(found, [record(7), record(8, "r2"), record(9, "r3"), {"runId": "r4"}])
        self.assertEqual(runs.reason_counts(paired), {f"{SPLIT} (2 spans)": 1, "no span": 1, "record: no instance": 1})


if __name__ == "__main__":
    unittest.main()
