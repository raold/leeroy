"""A run the harness killed a member in (`dojo killat`) never helps a dungeon's judge: no clear, no fight, no death."""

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
        self.runless(self.struck(t.gates, [t.run() for _ in range(10)], [t.run(level=80) for _ in range(5)]),
                     "G1", "G8", "G9", "G10", "C8")

    def test_throne_of_the_tides(self):
        t = test_tott_judge
        self.runless(self.struck(t.gates, [t.run() for _ in range(10)], [t.run(level=80) for _ in range(5)]),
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
        return dict(sessions=[dict(name=name) for name in sessions], runs=list(runs), voids=list(voids), **more)

    def paired(self, table, *args, **kw):
        return [run for _, run in sets._paired(self.out, self.state(table, *args, **kw), table)]

    def struck(self, run, table, where):
        self.assertEqual((run.record, run.lines, run.no_lines, run.manual, run.crashed),
                         (None, [], where + KILLED, False, False))
        self.assertIsNone(table.cleared(run))

    def test_a_struck_run_reaches_no_judge(self):
        for name, table in sets.TABLES.items():
            with self.subTest(name):
                struck, other = self.paired(table, [attempt(7), attempt(8)], [("s1", 7)])
                self.struck(struck, table, "instance 7: ")
                self.assertEqual((other.record["compSeed"], len(other.lines)), (8, 2))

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
                        self.assertEqual((found[1].crashed, found[1].no_lines), (True, None))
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
