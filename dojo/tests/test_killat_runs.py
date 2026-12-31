"""A run the harness killed a member in (`dojo killat`) never helps a dungeon's judge: no clear, no fight, no death."""

import re
import tempfile
import unittest
from pathlib import Path

import test_brc_judge
import test_stonecore_judge
import test_tjs_judge
import test_tott_judge
import test_vortex_pinnacle_judge
from leeroy_dojo.realm import sets
from leeroy_dojo.realm.gates import Run

KILLED = "the harness killed a member"
STRUCK = Run(record=None, lines=[], no_lines=f"instance 3: {KILLED}")


class EveryJudgeTest(unittest.TestCase):
    def struck(self, judged, *sets):
        """The gates that still pass once each set's first run was struck, by name. Every other one that passed before is
        no data and says why."""
        before, after = judged(*sets), judged(*[[STRUCK, *runs[1:]] for runs in sets])
        passed = [name for name, gate in before.items() if gate.verdict == "pass"]
        self.assertTrue(passed)
        for name in passed:
            if after[name].verdict != "pass":
                self.assertEqual(after[name].verdict, "no data", name)
                self.assertIn(KILLED, after[name].detail, name)
        return {name: after[name].detail for name in passed if after[name].verdict == "pass"}

    def runless(self, still, *names):
        """What still passes reads the boot logs and the stimuli alone, never a run."""
        self.assertEqual(set(still), set(names))

    def test_blackrock_caverns(self):
        t = test_brc_judge
        still = self.struck(t.gates, [t.run() for _ in range(10)], t.five())
        self.assertIn("9/9 (needs 8), 1 unread", still.pop("C2"))  # rule E: whatever the struck one held, eight of ten
        self.runless(still, "G1", "G8", "G9", "G10", "C8")

    def test_throne_of_the_tides(self):
        t = test_tott_judge
        self.runless(self.struck(t.gates, [t.run() for _ in range(10)], t.five()),
                     "G1", "G8", "G9", "G10", "G11")

    def test_temple_of_the_jade_serpent(self):
        t = test_tjs_judge
        self.runless(self.struck(t.judged, t.set_a(), t.set_b()), "G1", "G8", "G9", "G11")

    def test_the_stonecore(self):
        t = test_stonecore_judge
        self.runless(self.struck(t.judged, t.set_a(), t.set_b(), t.clear_83()),
                     "G1", "G8", "G9", "G11", "C2b", "C5b", "C7")

    def test_the_vortex_pinnacle(self):
        t = test_vortex_pinnacle_judge
        still = self.struck(t.judged, t.set_a(), t.set_b(), t.clear_83())
        counted = {"G2": "9/10", "G3": "4/5", "G7": "9/10", "C3": "9/10"}  # enough runs without the struck one
        for name, count in counted.items():
            self.assertIn(count, still.pop(name), name)
        self.runless(still, "G1", "G8", "G9", "G11", "C4", "C9")


class CountedBarsTest(unittest.TestCase):
    """The "n of 10" bars over all ten runs (PM, 2026-12-24): a struck run is unread and counts as the worst case. It is
    never a good one, and its bar is no data only if it could decide it."""

    # The gate, what its detail calls the row, how many runs it needs, and what a bad run has otherwise.
    BRC = (("C2", "5 stacks of 75846", 8, dict(mech={"karsh_stacks_max": 4})),
           ("G7", "Skullcracker cast, nobody hit", 8, dict(mech={"skull_hits": 1})),
           ("G7", "no zealot evolved", 8, dict(mech={"zealots_evolved": 1})),
           ("G7", "nobody mind-controlled", 9, dict(mech={"mind_controlled": 1})),
           ("G7", "Dark Command interrupted", 8, dict(mech={"dark_command_interrupts": 0})))
    TOTT = (("G7", "nobody hit by a Geyser eruption", 8, dict(mech={"geyser_hits": 1})),
            ("G7", "Shock Blast interrupted", 8, dict(mech={"shock_interrupts": 0})),
            ("G7", "nobody in Dark Fissure 3 s in a row", 8, dict(mech={"fissure_streak_s_max": 3})),
            ("G7", "Absorb Magic healed under 5%", 8, dict(mech={"absorb_heal_pct": "5.00"})),
            ("G7", "Unrelenting Agony interrupted", 8, dict(mech={"agony_interrupts": 0})))
    STONECORE = (("G7", "nobody hit by Thrashing Charge 81828", 8, dict(mech={"corb_charge_hits": 1})),
                 ("G7", "nobody hit by Lava Fissure 80800 and no non-tank by Sand Blast 80807", 8,
                  dict(mech={"slab_fissure_hits": 1})),
                 ("G7", "nobody hit by Shatter 78807 and no non-tank by Ground Slam 78903", 8,
                  dict(mech={"ozr_shatter_hits": 1})),
                 ("G7", "nobody in Gravity Well 3 s in a row", 8, dict(mech={"azil_shard_hits": 1})),
                 ("C4", "no wipe in the pack's pull", 9, dict(mech={"fol_wipe": 1, "fol_deaths": 5})))
    VORTEX = (("G7", "nobody hit by an avoidable Storm's Edge or by a vortex", 8, dict(mech={"ert_vortex_hits": 1})),
              ("G7", "nobody by another member's Chilling Breath", 8, dict(mech={"alt_blast_hits": 1})),
              ("G7", "nobody hit by Supremacy of the Storm 87553", 8, dict(mech={"asa_supremacy_hits": 1})),
              ("C3", "both gales crossed with nobody caught", 8,
               dict(at={"b": test_vortex_pinnacle_judge.caught(102, "b")})))

    def edges(self, bars, judged, run, passing=()):
        """`passing`: the gates in which nothing but such rows is read, so that enough good runs pass them beside the
        struck one. In the others a bar over every run or kill is no data beside it, whatever the row says."""
        for name, row, need, bad in bars:
            for good, struck, want in ((need, 1, "pass" if name in passing else "no data"), (need - 1, 1, "no data"),
                                       (need - 2, 1, "fail"), (need, 0, "pass"), (need - 1, 0, "fail")):
                with self.subTest(name, row=row, good=good, struck=struck):
                    runs = [STRUCK] * struck + [run() for _ in range(good)]
                    gate = judged(runs + [run(**bad) for _ in range(10 - len(runs))])[name]
                    self.assertEqual(gate.verdict, want, gate.detail)
                    self.assertRegex(gate.detail, rf"{re.escape(row)} {good}/(10|{10 - struck}) \(needs {need}\)")
                    if struck:
                        self.assertIn(KILLED, gate.detail)

    def test_blackrock_caverns(self):
        t = test_brc_judge
        self.edges(self.BRC, t.gates, t.run, ("C2",))

    def test_the_rows_of_blackrock_s_g7_alone(self):
        """The bars over every kill beside them leave the gate no data, so the rows are read by themselves."""
        t = test_brc_judge
        for _, row, need, bad in self.BRC[1:]:
            for good, want in ((need, True), (need - 1, None), (need - 2, False)):
                runs = [t.run() for _ in range(good)] + [t.run(**bad) for _ in range(9 - good)]
                parts = t.brc._mechanics([t.brc._Parsed.of(r) for r in runs], 1, t.GOOD_MECH | t.SHOWN)
                self.assertEqual([ok for ok, detail in parts if detail.startswith(row)], [want], (row, good))

    def test_blackrock_s_c4_allows_two_slow_runs_and_the_struck_one_may_be_one(self):
        t = test_brc_judge
        slow = dict(mech={"zealot_unbeamed_s_max": 16})
        for count, struck, want in ((2, 1, "no data"), (3, 1, "fail"), (2, 0, "pass"), (3, 0, "fail")):
            runs = [STRUCK] * struck + [t.run(**slow) for _ in range(count)]
            gate = t.gates(runs + [t.run() for _ in range(10 - len(runs))])["C4"]
            self.assertEqual(gate.verdict, want, gate.detail)
            self.assertIn(f"over 15 s in {count}/{10 - struck} runs (max 2)", gate.detail)

    def test_throne_of_the_tides(self):
        self.edges(self.TOTT, test_tott_judge.gates, test_tott_judge.run)

    def test_the_stonecore(self):
        t = test_stonecore_judge
        self.edges(self.STONECORE, t.judged, t.set_run)

    def test_the_vortex_pinnacle(self):
        t = test_vortex_pinnacle_judge
        self.edges(self.VORTEX, t.judged, t.set_run, ("G7", "C3"))


def attempt(seed, session="s1", record=True, manual=False, **more):
    """A run as the state keeps it; its instance is its seed."""
    return dict(set="A", seed=seed, session=session, plan=f"tp-{seed}", manual=manual, crashed=not record,
                record=dict(instanceId=seed, compSeed=seed) if record else None, **more)


class SetsRunnerTest(unittest.TestCase):
    """The sets' runner never expects the line (#808's review, M-1): every judged set goes through this one place."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)

    def state(self, table, runs, killed=(), voids=(), **more):
        """The run's state and each session's Server.log: a span for every run with a record, and a dojo_killat line for
        each (session, instance) of `killed`."""
        opened, closed = table.tags
        sessions = sorted({r["session"] for r in [*runs, *voids]})
        for name in sessions:
            log = [f"{tag} instance={r['seed']} pool=900" for r in [*runs, *voids]
                   if r["session"] == name and r["record"] for tag in (opened, closed)]
            log += [f"dojo_killat instance={i} map=645 player=12 state=strike x=150.40 y=933.70 z=-489.10"
                    for at, i in killed if at == name]
            (self.out / name).mkdir(exist_ok=True)
            (self.out / name / "Server.log").write_text("\n".join(log) + "\n", encoding="utf-8")
            plans = [f"TESTPLAN {line}" for r in [*runs, *voids] if r["session"] == name
                     for line in (f"{r['plan']} launched tr-{r['seed']} x (1/1)", f"END {r['plan']} result=ok")]
            (self.out / name / "DungeonClear.log").write_text("\n".join(plans) + "\n", encoding="utf-8")
            (self.out / name / "Playerbots.log").write_text("bot line\n", encoding="utf-8", newline="\n")
        for r in [*runs, *voids]:
            r["bots"] = [0, 9]
        return dict(sessions=[dict(name=name) for name in sessions], runs=list(runs), voids=list(voids), **more)

    def paired(self, table, *args, **kw):
        return [run for _, run in sets._paired(self.out, self.state(table, *args, **kw), table)]

    def struck(self, run, table, where):
        self.assertEqual((run.record, run.lines, run.no_lines, run.manual, run.crashed),
                         (None, [], where + KILLED, False, False))
        self.assertEqual((run.dc_lines, run.no_dc_lines, run.bot_lines), (None, where + KILLED, None))
        self.assertIsNone(table.cleared(run))

    def test_a_struck_run_reaches_no_judge(self):
        for name, table in sets.TABLES.items():
            with self.subTest(name):
                struck, other = self.paired(table, [attempt(7), attempt(8)], [("s1", 7)])
                self.struck(struck, table, "instance 7: ")
                self.assertEqual((other.record["compSeed"], len(other.lines), len(other.dc_lines), other.bot_lines),
                                 (8, 2, 2, ("bot line",)))

    def test_a_struck_run_that_ran_out_of_time_is_no_lost_run(self):
        """Codex on #808: a run past the hard cap is manual, and every judge calls that a run that did not clear."""
        for name, table in sets.TABLES.items():
            with self.subTest(name):
                struck, other = self.paired(table, [attempt(7, manual=True), attempt(8, manual=True)], [("s1", 7)])
                self.struck(struck, table, "instance 7: ")
                self.assertEqual((other.manual, table.cleared(other)), (True, False))

    def test_a_crashed_run_in_a_world_with_a_kill_nobody_else_had(self):
        """It has no record, so nothing names its instance: a kill in an instance no record names may be in it."""
        for name, table in sets.TABLES.items():
            with self.subTest(name):
                for kill, killed in {"its own instance": [("s1", 9)], "torn": [("s1", "x")]}.items():
                    with self.subTest(kill):
                        _, struck = self.paired(table, [attempt(7), attempt(8, record=False)], killed)
                        self.struck(struck, table, "record: none, ")

    def test_a_crashed_run_without_one_stays_crashed(self):
        for name, table in sets.TABLES.items():
            with self.subTest(name):
                for killed in ([], [("s1", 7)], [("s2", 9)]):  # none, another run's, another world's
                    with self.subTest(killed=killed):
                        found = self.paired(table, [attempt(7), attempt(8, record=False), attempt(6, "s2")], killed)
                        self.assertEqual((found[1].crashed, found[1].no_lines, len(found[1].dc_lines)), (True, None, 2))
                        self.assertIs(table.cleared(found[1]), False)

    def test_struck_runs_never_stop_a_proof_early(self):
        for name, table in sets.TABLES.items():
            with self.subTest(name):
                seeds = table.specs[0].seeds()[:4]
                for lost in (dict(manual=True), dict(record=False)):
                    runs = [attempt(seed, f"s{at}", **lost) for at, seed in enumerate(seeds)]
                    with self.subTest(lost=lost):
                        state = self.state(table, runs, mode="proof")
                        sets._stop_early(table, self.out, state)
                        self.assertIn("A", state["stopped_early"])
                        killed = [(f"s{at}", seed) for at, seed in enumerate(seeds)]
                        state = self.state(table, runs, killed, mode="proof")
                        sets._stop_early(table, self.out, state)
                        self.assertNotIn("stopped_early", state)

    def test_a_void_run_stays_void_and_its_result_is_unread(self):
        for name, table in sets.TABLES.items():
            with self.subTest(name):
                struck, held, kept = table.specs[0].seeds()[:3]
                voids = [attempt(struck, void="wow", manual=True), attempt(held, void="wow", manual=True)]
                state = self.state(table, [attempt(kept)], [("s1", struck)], voids)
                self.assertEqual(sets._void_results(table, self.out, state),
                                 {f"tp-{struck}": "unread", f"tp-{held}": "manual"})
                [run] = sets.assemble(self.out, state, table)[0]["A"]
                self.assertEqual((run.record["compSeed"], run.no_lines), (kept, None))


if __name__ == "__main__":
    unittest.main()
