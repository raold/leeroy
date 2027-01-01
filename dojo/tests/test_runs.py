"""The dungeon gates' run assembly over any dungeon's boundary tags (runs.spans, runs.pair): Blackrock Caverns' spans
open at `dojo_brc_pool` and Throne of the Tides' at `dojo_tott_open`, and both close at their `_mech` line."""

import unittest

from leeroy_dojo.realm import brc, brc_runs, gates, runs, sets, stonecore, tjs, tott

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


KILLED = "instance {}: the harness killed a member"


def killat(instance, state="strike"):
    return f"dojo_killat instance={instance} map=643 player=12 state={state} x=150.40 y=933.70 z=-489.10"


class PauseLimitTest(unittest.TestCase):
    """`realm patrolrez` runs under a longer pause limit than dungeon-clear's 60 s; no judged run may."""

    def paired(self, limit, **kw):
        records = [record(7) | dict(watchdog=dict(stallS=120, pauseGraceS=limit)), record(8, "r8")]
        return runs.pair(runs.spans(tott_span(7) + tott_span(8), TOTT), records, **kw)

    def test_a_run_under_another_pause_limit_has_nothing_to_judge(self):
        for limit in (300, 59, 0, None, True, "60", 60.5):
            with self.subTest(limit=limit):
                run, other = self.paired(limit)
                self.assertEqual((run.record, run.lines, run.no_lines, run.crashed, run.manual),
                                 (None, [], f"instance 7: a pause limit of {limit} s, not 60", False, False))
                self.assertEqual((other.record, other.lines), (record(8, "r8"), tott_span(8)))
                for table in sets.TABLES.values():
                    self.assertIsNone(table.cleared(run))

    def test_the_registered_limit_and_an_older_build_s_record_read_as_before(self):
        self.assertEqual(self.paired(60)[0].lines, tott_span(7))
        for watchdog in ({}, {"watchdog": {}}, {"watchdog": None}):
            [run] = runs.pair(runs.spans(tott_span(7), TOTT), [record(7) | watchdog])
            self.assertEqual((run.record, run.lines), (record(7) | watchdog, tott_span(7)))

    def test_a_scenario_reads_its_own_runs_as_they_are(self):
        self.assertEqual(self.paired(300, killat_expected=True)[0].lines, tott_span(7))


class HarnessKillTest(unittest.TestCase):
    """`dojo killat` (PM 2026-12-24, #795 I-3): a death the harness made is never a bot's. A run it touched has neither
    lines nor a record to judge, unless the caller says it expects one."""

    def paired(self, log, records=(7, 8), **kw):
        return runs.pair(runs.spans(log, TOTT), [record(i, f"r{i}") for i in records], **kw)

    def assert_struck(self, run, instance):
        self.assertEqual((run.record, run.lines, run.no_lines, run.crashed),
                         (None, [], KILLED.format(instance), False))

    def assert_whole(self, run, instance):
        self.assertEqual((run.record, run.lines, run.no_lines),
                         (record(instance, f"r{instance}"), tott_span(instance), None))

    def test_a_harness_line_takes_the_run_s_lines_and_record_and_no_other_run_s(self):
        for state in ("placing", "strike", "failed"):
            with self.subTest(state=state):
                struck, other = self.paired(tott_span(7, (killat(7, state),)) + tott_span(8))
                self.assert_struck(struck, 7)
                self.assert_whole(other, 8)

    def test_a_harness_line_outside_the_span_counts_too(self):
        for log in ([killat(7), *tott_span(7), *tott_span(8)], [*tott_span(7), killat(7), *tott_span(8)],
                    [*tott_span(7), *tott_span(8, (killat(7),))]):
            with self.subTest(log=log):
                struck, other = self.paired(log)
                self.assert_struck(struck, 7)
                self.assertIsNone(other.no_lines)

    def test_a_split_a_broken_and_a_missing_span_hide_no_harness_line(self):
        for name, log in {"split": [*tott_span(7), *tott_span(7), killat(7)],
                          "broken": ["dojo_tott_open instance=7", killat(7)], "missing": [killat(7)]}.items():
            with self.subTest(name):
                self.assert_struck(self.paired(log, (7,))[0], 7)

    def test_a_harness_line_without_a_usable_instance_may_be_any_run_s(self):
        for line in ("dojo_killat map=643 player=12 state=strike", "dojo_killat instance=x player=12",
                     "dojo_killat instance=0 player=12", "dojo_killat instance=7 instance=8 player=12"):
            with self.subTest(line=line):
                for run, instance in zip(self.paired([*tott_span(7), line, *tott_span(8)]), (7, 8)):
                    self.assert_struck(run, instance)

    def test_a_torn_or_glued_harness_line_may_be_any_run_s(self):
        """Cut inside its number, instance 78 reads as 7 (#808's review, M-2). Only a line that is whole up to a known
        state is taken at its word."""
        whole = killat(78)
        cut = whole.index("instance=78") + len("instance=7")
        for name, line in {"cut inside the number": whole[:cut], "cut after the number": whole[:cut + 1],
                           "cut inside the state": whole[:whole.index("strike") + 3],
                           "an unknown state": killat(78, "sleeping"), "glued to a line's end": "pool=900" + whole,
                           "a line glued to it": whole.replace("dojo_killat ", "dojo_killatdojo_brc_pool "),
                           "two of them": whole + " " + killat(7), "nothing but the word": "x_dojo_killat",
                           "a second one torn at once": whole + " dojo_killat", "glued so": whole + "dojo_killat",
                           "torn after its map": whole + " dojo_killat map=643"}.items():
            with self.subTest(name):
                for run, instance in zip(self.paired([*tott_span(7), line, *tott_span(8)]), (7, 8)):
                    self.assert_struck(run, instance)
        struck, other = self.paired([*tott_span(7), "2026-12-24 20:00:00 " + killat(7), *tott_span(8)])
        self.assert_struck(struck, 7)
        self.assert_whole(other, 8)

    def test_a_record_that_names_no_instance_may_be_the_struck_one(self):
        nameless, = runs.pair(runs.spans([*tott_span(7), killat(7)], TOTT), [{"runId": "r1"}])
        self.assertEqual((nameless.record, nameless.no_lines), (None, "record: no instance, the harness killed a member"))
        nameless, = runs.pair(runs.spans(tott_span(7), TOTT), [{"runId": "r1"}])
        self.assertEqual((nameless.record, nameless.no_lines), ({"runId": "r1"}, "record: no instance"))

    def test_a_caller_that_expects_a_harness_kill_reads_the_run_as_it_is(self):
        log = tott_span(7, (killat(7),))
        run, = self.paired(log, (7,), killat_expected=True)
        self.assertEqual((run.record, run.lines, run.no_lines), (record(7, "r7"), log, None))

    def test_the_shared_record_reader_gives_the_reason_not_a_missing_record(self):
        run, = self.paired(tott_span(7, (killat(7),)), (7,))
        with self.assertRaisesRegex(gates.Malformed, KILLED.format(7)):
            gates.read_record(run)
        self.assertIsNone(gates.read_record(gates.Run(record=None, lines=[], crashed=True)))
        with self.assertRaisesRegex(gates.Malformed, "record: missing"):
            gates.read_record(gates.Run(record=None, lines=[]))

    def test_the_reason_is_counted_without_its_instance(self):
        found = self.paired([*tott_span(7, (killat(7),)), *tott_span(8, (killat(8),))])
        self.assertEqual(runs.reason_counts(found), {"the harness killed a member": 2})


if __name__ == "__main__":
    unittest.main()
