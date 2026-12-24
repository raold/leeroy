"""The rule for a party that regrouped (dungeon-clear 0028; PM 2026-12-24): a kill or a clear after a regroup never
helps a bar and never counts as one of the needed ones, but a line that breaks a bar still fails the set."""

import unittest

from leeroy_dojo.realm import brc
from leeroy_dojo.realm import gates as g
from test_brc_judge import run

ENTRIES = {"romogg": 39665, "corla": 39679, "karsh": 39698, "beauty": 39700, "obsidius": 39705}
KILLED_AT = {"romogg": 300, "corla": 600, "karsh": 900, "beauty": 1200, "obsidius": 1500}


NONE = object()


def record(regroups=(), at=None, schema=15, field=NONE):
    """A run's record; `field` replaces the regroups field as written, None leaves it out."""
    times = KILLED_AT if at is None else at
    kills = [{"t": t, "entry": ENTRIES[b], "name": b, "via": "mask"} for b, t in times.items()]
    rec = {"schema": schema, "result": "success", "bossesKilled": 5, "durationS": 1800, "deaths": [],
           "bossTimeline": [{"t": 40, "entry": 0, "name": "objective", "via": "anchor"}] + kills,
           "regroups": [{"t": t, "entry": 39665, "name": "Rom'ogg Bonecrusher"} for t in regroups]}
    if field is not NONE:
        rec["regroups"] = field
    return {k: v for k, v in rec.items() if v is not None}


def parsed(regroups=(), at=None, schema=15, rec=None, crashed=False, **lines):
    rec = rec if rec is not None else record(regroups, at, schema)
    return brc._Parsed.of(run(record=rec, crashed=crashed, **lines))


def judged(runs, *bars):
    """The bars over one set, as a dungeon's judge would hand them in."""
    windows = {b: (30000, 90000) for b in ENTRIES}

    def gates_of(a):
        every = {
            "clears": g.clears("clears", a, len(a), len(a) - 1),
            "length": g.gate("length", g.fight_length(a, ("romogg", "karsh"), windows, 20000)),
            "deaths": g.gate("deaths", g.deaths(a, ("karsh",))),
            "needed": g.gate("needed", [g.ratio(a, lambda p: "karsh" in p.done, len(a) - 1, "karsh killed")]),
            "always": g.gate("always", [g.every([p for p in a if "karsh" in p.done],
                                                lambda p: p.mech["karsh_armour"] >= 1, "armour broken")]),
        }
        return {name: every[name] for name in bars or every}
    return g.after_regroups(gates_of, (runs,), ENTRIES)


class RegroupsInTheRecordTest(unittest.TestCase):
    def test_a_record_says_when_and_at_which_boss(self):
        self.assertEqual(g.regroups(run(record=record((700, 200)))), [(200, 39665), (700, 39665)])
        self.assertEqual(g.regroups(run(record=record())), [])

    def test_an_older_record_could_not_regroup(self):
        self.assertEqual(g.regroups(run(record=record(schema=14))), [])
        self.assertEqual(g.regroups(run(record=record(schema=14, field=None))), [])
        self.assertEqual(g.regroups(run()), [])  # no schema at all, as in the tests' records

    def test_from_schema_15_a_missing_field_is_unknown_and_not_none(self):
        for rec in (record(field=None), record(schema=16, field=None)):
            with self.assertRaisesRegex(g.Malformed, "no regroups"):
                g.regroups(run(record=rec))
            with self.assertRaisesRegex(g.Malformed, "no regroups"):
                g.read_record(run(record=rec))

    def test_a_broken_field_is_malformed_whatever_the_schema(self):
        for bad in ({}, 3, "none", [3], [{"t": -1, "entry": 39665}], [{"t": 5}], [{"entry": 39665}],
                    [{"t": "5", "entry": 1}]):
            for schema in (14, 15):
                with self.subTest(bad=bad, schema=schema), self.assertRaisesRegex(g.Malformed, "bad regroups"):
                    g.regroups(run(record=record(schema=schema, field=bad)))

    def test_a_crashed_run_without_a_record_reads_as_today(self):
        self.assertEqual(g.regroups(run(record=None, crashed=True)), [])


class LateKillsTest(unittest.TestCase):
    def late(self, *args, **kw):
        p = parsed(*args, **kw)
        return g.late_kills(p.run, p.done, ENTRIES)

    def test_a_kill_is_late_from_the_regroups_own_second_on(self):
        self.assertEqual(self.late((899,)), {"karsh", "beauty", "obsidius"})
        self.assertEqual(self.late((900,)), {"karsh", "beauty", "obsidius"})
        self.assertEqual(self.late((901,)), {"beauty", "obsidius"})
        self.assertEqual(self.late(()), set())

    def test_the_first_regroup_decides(self):
        self.assertEqual(self.late((1400, 500)), {"corla", "karsh", "beauty", "obsidius"})

    def test_a_kill_the_record_does_not_time_is_late_once_the_run_regrouped(self):
        early = {b: t for b, t in KILLED_AT.items() if b != "romogg"}
        self.assertEqual(self.late((1400,), early), {"romogg", "obsidius"})
        self.assertEqual(self.late((), early), set())


class AfterRegroupsTest(unittest.TestCase):
    def test_a_set_without_a_regroup_reads_exactly_as_before(self):
        runs = [parsed() for _ in range(9)] + [parsed(schema=14)]
        calls = []

        def gates_of(a):
            calls.append(a)
            return {"clears": g.clears("clears", a, 10, 9)}

        got = g.after_regroups(gates_of, (runs,), ENTRIES)
        self.assertEqual(got, {"clears": g.clears("clears", runs, 10, 9)})
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0], runs)

    def test_a_clear_after_a_regroup_is_not_a_clean_clear(self):
        one = judged([parsed((200,))] + [parsed() for _ in range(9)], "clears")["clears"]
        self.assertEqual(one.verdict, "pass")  # nine of ten is what the bar needs
        self.assertIn("9/10 cleared", one.detail)
        two = judged([parsed((200,)), parsed((1700,))] + [parsed() for _ in range(8)], "clears")["clears"]
        self.assertEqual(two.verdict, "fail")
        self.assertIn("8/10 cleared", two.detail)

    def test_a_kill_after_a_regroup_is_not_one_of_the_needed_ones(self):
        late = [parsed((800,)), parsed((800,))]
        self.assertEqual(judged(late + [parsed() for _ in range(8)], "needed")["needed"].verdict, "fail")
        early = [parsed((1000,)), parsed((1000,))]  # Karsh was dead already
        self.assertEqual(judged(early + [parsed() for _ in range(8)], "needed")["needed"].verdict, "pass")

    def test_only_late_kills_are_nothing_to_judge(self):
        gate = judged([parsed((800,)) for _ in range(3)], "always")["always"]
        self.assertEqual(gate.verdict, "no data")

    def test_a_late_kill_that_breaks_a_bar_still_fails_the_set(self):
        broken = parsed((800,), mech={"karsh_armour": 0})
        gate = judged([broken] + [parsed() for _ in range(9)], "always")["always"]
        self.assertEqual(gate.verdict, "fail")

    def test_a_late_kill_cannot_carry_a_median(self):
        slow = [parsed(kill_ms={"karsh": 95000}) for _ in range(5)]
        helpers = [parsed((800,)) for _ in range(6)]  # 70 s, inside the window, but after a regroup
        self.assertEqual(judged(slow + helpers, "length")["length"].verdict, "fail")
        self.assertEqual(judged(slow + [parsed() for _ in range(6)], "length")["length"].verdict, "pass")

    def test_a_late_kill_under_the_floor_fails_the_set(self):
        quick = parsed((800,), kill_ms={"karsh": 19999})
        self.assertEqual(judged([quick] + [parsed() for _ in range(9)], "length")["length"].verdict, "fail")

    def test_an_unknown_run_helps_nothing(self):
        unknown = [parsed(rec=record(field=None)) for _ in range(2)]
        got = judged(unknown + [parsed() for _ in range(8)])
        self.assertEqual(got["clears"].verdict, "no data")
        self.assertEqual(got["needed"].verdict, "fail")

    def test_what_was_left_out_is_printed_beside_the_bar(self):
        runs = [parsed(), parsed((1000,)), parsed((1700,)), parsed(rec=record(field=None))]
        detail = judged(runs, "needed")["needed"].detail
        self.assertIn("not counted, after a regroup: A2 (beauty obsidius), A3 (no kill), A4 (unknown)", detail)

    def test_a_worse_verdict_says_what_it_was_with_the_late_kills(self):
        runs = [parsed((800,)), parsed((800,))] + [parsed() for _ in range(8)]
        self.assertIn("with them: pass", judged(runs, "needed")["needed"].detail)

    def test_the_runs_handed_in_stay_as_they_were(self):
        p = parsed((800,))
        judged([p] + [parsed() for _ in range(9)])
        self.assertEqual(set(p.done), set(ENTRIES))
        self.assertEqual(set(p.kills), set(ENTRIES))
        self.assertIs(p.cleared(), True)

    def test_a_second_set_is_judged_by_its_own_runs(self):
        sets = ([parsed() for _ in range(3)], [parsed((200,)) for _ in range(3)])
        got = g.after_regroups(lambda a, b: {"A": g.clears("A", a, 3, 3), "B": g.clears("B", b, 3, 3)}, sets, ENTRIES)
        self.assertEqual((got["A"].verdict, got["B"].verdict), ("pass", "fail"))
        self.assertIn("B1 (", got["B"].detail)

    def test_a_report_stays_a_report(self):
        got = g.after_regroups(lambda a: {"C6": g.Gate("C6", "report", f"{len(a)} runs")}, ([parsed((200,))],), ENTRIES)
        self.assertEqual(got["C6"].verdict, "report")


class CleanClearTest(unittest.TestCase):
    def test_a_run_with_a_regroup_is_no_clean_clear(self):
        self.assertIs(g.clean_clear(run(record=record((200,))), True), False)
        self.assertIs(g.clean_clear(run(record=record()), True), True)

    def test_it_never_makes_a_clear(self):
        for cleared in (False, None):
            for rec in (record((200,)), record()):
                self.assertIs(g.clean_clear(run(record=rec), cleared), cleared)

    def test_unknown_is_not_a_clear(self):
        self.assertIsNone(g.clean_clear(run(record=record(field=None)), True))


if __name__ == "__main__":
    unittest.main()
