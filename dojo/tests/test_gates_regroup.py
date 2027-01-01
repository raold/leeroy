"""The rule for a party that regrouped (dungeon-clear 0028; PM 2026-12-24): a kill or a clear after a regroup never
helps a bar and never counts as one of the needed ones, but a line that breaks a bar still fails the set."""

import unittest

import test_brc_judge
import test_dc_record
import test_stonecore_judge
import test_tjs_judge
import test_tott_judge
import test_vortex_pinnacle_judge
from leeroy_dojo.realm import brc, stonecore, tjs, tott, vortex_pinnacle
from leeroy_dojo.realm import gates as g
from test_brc_judge import ended, run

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


# Each judge, a whole run of its dungeon as its own tests write one, and its question whether a boss lost his lines.
JUDGES = (
    (brc, run, lambda p, boss: p.lost(boss, boss in p.done)),
    (tott, test_tott_judge.run, tott._lost),
    (tjs, test_tjs_judge.set_run, tjs._lost),
    (stonecore, test_stonecore_judge.set_run, lambda p, boss: boss in p.lost_kills()),
    (vortex_pinnacle, test_vortex_pinnacle_judge.set_run, lambda p, boss: boss in p.lost_kills()),
)


class LeftOutKillsTest(unittest.TestCase):
    """A kill that a bar doesn't count was seen: its lines are there, so it is no lost one."""

    def each(self, regroups, without=()):
        """Each judge's run with every boss killed, 100 s apart from 300 on, and its question; `without` lacks the
        encounter lines of those bosses by their place."""
        found = []
        for judge, whole_run, lost in JUDGES:
            r = whole_run()
            kills = [{"t": 300 + 100 * i, "entry": judge.ENTRIES[b], "name": b, "via": "mask"}
                     for i, b in enumerate(judge.BOSSES)]
            r.record.update(schema=15, regroups=regroups, bossTimeline=kills)
            gone = [judge.BOSSES[i] for i in without]
            r.lines[:] = [x for x in r.lines if not ("_encounter " in x and any(f"boss={b} " in x for b in gone))]
            found.append((judge, judge._Parsed.of(r), lost))
        return found

    def test_a_late_kill_is_not_read_as_one_whose_lines_are_lost(self):
        for judge, p, lost in self.each([{"t": 350, "entry": 1}]):
            with self.subTest(judge.__name__):
                q, what = g._counted(p, judge.ENTRIES)
                self.assertEqual(what, " ".join(judge.BOSSES[1:]))
                self.assertEqual(list(q.done), [judge.BOSSES[0]])
                self.assertEqual([b for b in judge.BOSSES if lost(q, b)], [])

    def test_a_kill_whose_lines_are_really_lost_stays_unread_beside_a_late_one(self):
        for judge, p, lost in self.each([{"t": 450, "entry": 1}], without=(1,)):
            with self.subTest(judge.__name__):
                self.assertTrue(lost(p, judge.BOSSES[1]))
                self.assertTrue(lost(g._counted(p, judge.ENTRIES)[0], judge.BOSSES[1]))

    def test_blackrocks_count_of_kills_knows_the_late_ones(self):
        """Its record counts two kills and one is left out, so Karsh, whom the run never killed, has lost no line. With
        one more in the count than lines and late kills together he may have."""
        for counted, may_have in ((2, False), (3, True)):
            r = run(**ended("karsh"))
            kills = [{"t": t, "entry": ENTRIES[b], "via": "mask"} for t, b in ((300, "romogg"), (600, "corla"))]
            r.record.update(schema=15, regroups=[{"t": 400, "entry": 39679}], bossTimeline=kills, bossesKilled=counted)
            q, what = g._counted(brc._Parsed.of(r), ENTRIES)
            with self.subTest(counted):
                self.assertEqual((what, list(q.done)), ("corla", ["romogg"]))
                self.assertIs(q.lost("karsh", False), may_have)

    def test_with_the_regroups_unknown_every_kill_stays_unread(self):
        for judge, p, lost in self.each("x"):
            with self.subTest(judge.__name__):
                q, what = g._counted(p, judge.ENTRIES)
                self.assertEqual((what, q.done), ("unknown", {}))
                self.assertTrue(lost(q, judge.BOSSES[0]))

    def test_a_mech_line_read_as_written_keeps_what_was_left_out(self):
        """The Stonecore reads a mech line that its run's events contradict once more as it stands (healed)."""
        p = next(p for judge, p, _ in self.each([{"t": 350, "entry": 1}]) if judge is stonecore)
        p.suspect, p.bad = p.mech, {**p.bad, "mech": "x"}
        q = g._counted(p, stonecore.ENTRIES)[0]
        healed = q.healed()
        self.assertNotIn("mech", healed.bad)
        self.assertEqual((g.late(healed), healed.lost_kills()), (frozenset(stonecore.BOSSES[1:]), {}))
        self.assertIs(healed.cleared(), False)

    def test_a_late_kill_of_maris_is_no_pull_that_never_ended(self):
        """C5 asks of a run without her kill whether she was stuck in her bubble as it closed."""
        p = next(p for judge, p, _ in self.each([{"t": 1, "entry": 1}]) if judge is tjs)
        self.assertEqual(tjs._mari_open(g._counted(p, tjs.ENTRIES)[0]), ("out", ""))

    def test_a_late_kill_leaves_neptulons_bar_as_it_was_read(self):
        """The Throne's bar on him asks for Ozumat's lines by itself."""
        p = next(p for judge, p, _ in self.each([{"t": 350, "entry": 1}]) if judge is tott)
        self.assertNotIn("unread", tott._neptulon([p] * 9 + [g._counted(p, tott.ENTRIES)[0]], 0)[0][1])


# Each judge's whole good sets as its own tests write them, and those tests' call of it.
WHOLE = (
    (brc, lambda a: test_brc_judge.gates(set_82=a), lambda: [run() for _ in range(10)]),
    (tott, lambda a: test_tott_judge.gates(set_82=a), lambda: [test_tott_judge.run() for _ in range(10)]),
    (tjs, lambda a: test_tjs_judge.judged(a), test_tjs_judge.set_a),
    (stonecore, lambda a: test_stonecore_judge.judged(a), test_stonecore_judge.set_a),
    (vortex_pinnacle, lambda a: test_vortex_pinnacle_judge.judged(a), test_vortex_pinnacle_judge.set_a),
)


class EveryJudgeTest(unittest.TestCase):
    """The five judges read their bars through the rule, in their own order, with nothing changed without a regroup."""

    def sets(self, regroups, count):
        """Each judge's set A with these regroups in its first `count` runs, all bosses killed after them."""
        for judge, judged_, set_a in WHOLE:
            runs = set_a()
            for r in runs[:count]:
                r.record.update(schema=15, regroups=regroups)
            yield judge, judged_(runs), judged_(set_a())

    def test_two_clears_after_a_regroup_are_no_clean_ones(self):
        for judge, got, good in self.sets([{"t": 1, "entry": 1}], 2):
            with self.subTest(judge.__name__):
                self.assertEqual((good["G2"].verdict, got["G2"].verdict), ("pass", "fail"))
                self.assertIn(f"not counted, after a regroup: A1 ({' '.join(judge.BOSSES)}), A2 (", got["G2"].detail)

    def test_one_run_whose_kills_are_all_late_moves_no_verdict(self):
        """Nine others are enough for every bar, so none may read the tenth's kills as pulls that never ended."""
        for judge, got, good in self.sets([{"t": 1, "entry": 1}], 1):
            with self.subTest(judge.__name__):
                self.assertEqual({n: gate.verdict for n, gate in got.items()},
                                 {n: gate.verdict for n, gate in good.items()})
                self.assertEqual([n for n, gate in got.items() if "no reading" in gate.detail], [])

    def test_a_record_that_does_not_say_leaves_the_clears_open(self):
        for judge, got, _ in self.sets(None, 2):
            with self.subTest(judge.__name__):
                self.assertEqual(got["G2"].verdict, "no data")

    def test_a_record_without_a_regroup_changes_no_bar(self):
        for judge, got, good in self.sets([], 10):
            with self.subTest(judge.__name__):
                self.assertEqual(got, good)
                self.assertEqual(list(got), list(judge.ORDER))


class AFailStaysOneTest(unittest.TestCase):
    """What a run's regroups take away, or what nobody knows of them, never turns a fail into no data: the bars are
    first read as if the record had none."""

    def test_too_few_clears_fail_beside_a_run_whose_regroups_are_unknown(self):
        """Run 1's are. It may be one of the nine clears, but can't be two, and no clear at all if it took too long."""
        for judge, judged_, set_a in WHOLE:
            for slow, want in (((1,), "no data"), ((0, 1), "fail"), ((1, 2), "fail")):
                runs = set_a()
                runs[0].record.update(schema=15, regroups=None)
                for i in slow:
                    runs[i].record["durationS"] = 9000
                with self.subTest(judge.__name__, slow=slow):
                    got = judged_(runs)["G2"]
                    self.assertEqual(got.verdict, want, got.detail)

    def test_a_median_outside_its_window_fails_beside_a_run_that_ended_before_the_first_boss(self):
        """The run has no line of a boss, so it is left out. A regroup in its record says that it met one all the same,
        or may have: that takes a pass away and no fail."""
        for case in (test_dc_record.BlackrockEarlyTest(), test_dc_record.ThroneEarlyTest()):
            first = case.judge.BOSSES[0]
            for regroups in (None, [{"t": 200, "entry": case.judge.ENTRIES[first]}], [{"t": 200, "entry": 1}]):
                for ms, want in ((None, "no data"), (900000, "fail")):
                    early = case.clean()[0]
                    early = {**early, "record": {**early["record"], "schema": 15, "regroups": regroups}}
                    others = [case.runs.run(**({"kill_ms": {first: ms}} if ms else {})) for _ in range(9)]
                    with self.subTest(case.judge.__name__, regroups=regroups, ms=ms):
                        got = case.gates([case.runs.run(**early), *others])["G4"]
                        self.assertEqual(got.verdict, want, got.detail)


class EndedBeforeABossTest(unittest.TestCase):
    """Rule E leaves out a run that ended before a boss. A party that regrouped at him got to him."""

    def record(self, regroups):
        return {"schema": 15, "result": "wipe", "bossesKilled": 0, "durationS": 300, "deaths": [], "pulls": [],
                "pullsElided": 0, "wipeOnBoss": True, "wipeOpponentEntry": 1, "bossTimeline": [], "regroups": regroups,
                "statusTimeline": [{"t": 1, "state": "moving"}]}

    def test_without_a_regroup_it_is_left_out_as_before(self):
        g.met_no_boss(run(record=self.record([])), {39665}, 0)
        g.got_no_further(run(record=self.record([])), {39665}, 0)

    def test_a_regroup_at_a_boss_behind_says_that_it_got_there(self):
        g.got_no_further(run(record=self.record([{"t": 200, "entry": 1}])), {39665}, 0)
        with self.assertRaisesRegex(g.Malformed, "regrouped"):
            g.got_no_further(run(record=self.record([{"t": 200, "entry": 39665}])), {39665}, 0)


class EndedAfterARegroupTest(unittest.TestCase):
    """A run that ended before a boss is left out of his bars only if its lines and its record both say so
    (gates.both_say). A regroup on the way takes nothing from that, and one at his disc or behind him does."""

    def cases(self):
        for dungeon, judge, boss, way, judged, bars in test_dc_record.EveryBossTest().cases():
            def verdicts(entry, boss=boss, way=way, judged=judged, bars=bars):
                rec = test_dc_record.record(*way, schema=15, regroups=[{"t": 1, "entry": entry}] if entry else [])
                got = judged(boss, record=rec)
                return {bar: got[bar].verdict for bar in bars}, got
            yield dungeon, judge, boss, way[2], verdicts

    def test_late_kills_on_the_way_leave_it_left_out(self):
        for dungeon, judge, boss, alive, verdicts in self.cases():
            killed = [b for b in judge.BOSSES if b not in alive and b != boss]
            for entry in (judge.ENTRIES[b] for b in killed):
                with self.subTest(dungeon=dungeon, boss=boss, at=entry):
                    got, every = verdicts(entry)
                    self.assertEqual(got, dict.fromkeys(got, "pass"))
                    self.assertIn(f"not counted, after a regroup: A4 ({' '.join(killed)})",
                                  " ".join(gate.detail for gate in every.values()))

    def test_a_regroup_at_him_or_behind_him_makes_it_unread(self):
        for dungeon, judge, boss, alive, verdicts in self.cases():
            self.assertEqual(set(verdicts(None)[0].values()), {"pass"})
            for other in alive:
                with self.subTest(dungeon=dungeon, boss=boss, at=other):
                    got, _ = verdicts(judge.ENTRIES[other])
                    self.assertEqual(got, dict.fromkeys(got, "no data"))


if __name__ == "__main__":
    unittest.main()
