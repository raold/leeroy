"""What the traces of a run of Strand's test that broke off show beside its report, if it left one."""
from __future__ import annotations

import json
import unittest

import release_records as records
import test_release_strand as T
from release_records import ENDED, FULL

HANG = "worldserver pid 4242 still running 180 s after shutdown"
QUIET = "round 1: no outer gate damage within 60 s"


def seen(realm, name="sa-normal-2", hour=4):
    """The last line of this trace."""
    return json.loads((T.folder(realm, hour) / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()[-1])


def third(state="done", rounds=2, lost=True, cut="", hour=4):
    """The trace of a third match beside two whole ones: `rounds` of it are over, and `cut` stands behind its last
    line."""
    def change(realm):
        now = seen(realm, hour=hour)
        now["state"] = state
        if lost:
            now["rounds"][0]["first_outer_damage_ms"] = -1
        if rounds < 2:
            now.update(ended=False, winner="", stopped="", cleanup=False)
            now["rounds"][1]["end_ms"] = -1
        elif state == "cleanup":
            now["cleanup"] = False
        (T.folder(realm, hour) / "sa-normal-3.jsonl").write_text(json.dumps(now) + "\n" + cut, encoding="utf-8")
    return change


class TraceTest(T.StrandCase):
    """One rule for every run that broke off: the last whole line of each trace says what was played."""

    def broken(self, worlds=3, **more):
        """Three kinds of a run that broke off in its third match, each with its line and an output as evidence."""
        base = dict(played=2, worlds=[ENDED] * worlds) | more
        killed = T.KilledTest()
        return ((HANG, (FULL, dict(base, ok=False, error=HANG)), T.plumbing(4)),
                ("Ctrl+C", (FULL, dict(base, ok=False)), T.plumbing(4)),
                ("killed", killed.killed(**base), killed.line(4)))

    def test_a_match_that_only_its_trace_shows_as_lost_can_t_be_signed(self):
        for state, rounds in (("done", 2), ("cleanup_failed", 2), ("cleanup", 2), ("running", 2), ("running", 1)):
            for name, run, line in self.broken():
                with self.subTest(name, state=state, rounds=rounds):
                    self.refused(f"20261220_040000-sota-0+4.*sa-normal-3: {QUIET}", *T.WHOLE, run,
                                 change=third(state, rounds), signed=[line])

    def test_a_match_that_lost_nothing_yet_is_said_to_the_signer(self):
        for state, rounds, words in (("done", 2, "sa-normal-3"), ("cleanup", 2, "sa-normal-3"),
                                     ("running", 1, "sa-normal-3 had begun")):
            for name, run, line in self.broken():
                with self.subTest(name, state=state):
                    self.goes_on(*T.WHOLE, run, change=third(state, rounds, lost=False), signed=[line])
                    self.assertIn(words, "\n".join(self.used.values()))

    def test_a_trace_without_its_world_s_output_refuses(self):
        for name, run, line in self.broken(worlds=2):
            with self.subTest(name):
                self.refused("20261220_040000.*2 outputs of its worlds.*fewer than", *T.WHOLE, run,
                             change=third("running", 1, lost=False), signed=[line])

    def test_an_output_without_a_trace_is_said_to_the_signer(self):
        for name, run, line in self.broken():
            with self.subTest(name):
                self.goes_on(*T.WHOLE, run, signed=[line])
                self.assertIn("a world of it has no trace", "\n".join(self.used.values()))

    def test_behind_a_cut_line_the_last_whole_one_decides(self):
        for name, run, line in self.broken():
            with self.subTest(name):
                self.refused(f"sa-normal-3: {QUIET}", *T.WHOLE, run, change=third("cleanup", cut='{"bg": "sa", "cl'),
                             signed=[line])
                self.goes_on(*T.WHOLE, run, change=third("running", 1, lost=False, cut='{"bg"'), signed=[line])
                self.assertIn("the last line of sa-normal-3 is cut", "\n".join(self.used.values()))

    def test_a_trace_in_which_no_line_can_be_read_refuses(self):
        def spoiled(text):
            return lambda realm: (T.folder(realm, 4) / "sa-normal-3.jsonl").write_text(text, encoding="utf-8")
        for name, run, line in self.broken():
            with self.subTest(name):
                self.refused("20261220_040000.*sa-normal-3.*read", *T.WHOLE, run, change=spoiled('{"state": "do'),
                             signed=[line])
                self.goes_on(*T.WHOLE, run, change=spoiled(""), signed=[line])  # it broke off before its first look

    def test_a_run_that_ended_before_its_first_world_can_be_signed_whatever_ended_it(self):
        """Up to four hours of waiting for a game to end lie before that world, and an import of the fixture."""
        for error in (None, T.OFFLINE, "world port 18085 is already in use",
                      "synthetic characters restore failed (exit 1)",
                      "the dojo MySQL instance is not running; run realm db-start"):
            with self.subTest(error=error):
                run = (FULL, dict(played=0, worlds=[], ok=False) | (dict(error=error) if error else {}))
                self.goes_on(*T.WHOLE, run, signed=[T.plumbing(4, T.note())])
                self.assertIn("no world of it left an output", "\n".join(self.used.values()))
                self.refused("no signed line for 20261220_040000", *T.WHOLE, run)

    def running(self, name, change=lambda now: None, over=1):
        """What makes this case the last one of the run, still running with so many of its rounds over."""
        def of(realm):
            now = records.copy.deepcopy(records._case(*{
                "sa-normal-3": (name, 15, "sa", "normal", None), "sa-led": (name, 15, "sa", "led", None),
                "sa-negative": (name, 15, "sa", "negative", None), "sa-off": (name, 15, "sa", "normal", "off"),
                "ab-normal": (name, 15, "ab", "normal", None), "probe": (name, 7, "sa", "probe", None),
            }[name])["observation"])
            change(now)
            now.update(state="running", ended=False, winner="", stopped="", cleanup=False)
            for played in now["rounds"][over:]:
                played["end_ms"] = -1
            (T.folder(realm, 4) / f"{name}.jsonl").write_text(json.dumps(now) + "\n", encoding="utf-8")
        return of

    def test_what_a_round_that_is_over_broke_counts_in_every_kind_of_match(self):
        """Also while the next one is running (PM, 2026-12-31)."""
        def defends(now):  # the judge asks that he attacks in one round, and it may be the one to come
            for played in now["rounds"]:
                played["led"]["attacking"] = not played["led"]["attacking"]
            now["rounds"][0]["led"].update(ashore_ms=-1, follow_samples=2600, follow_near=2550)

        def carries(now):
            defends(now)
            now["rounds"][0]["led"]["charge_samples"] = 3

        def drives(now):
            now["rounds"][0].update(at_sea_15s=0, spread_90s=0.93, beach_boarded_30s=4)

        def spares(now):
            for played in now["rounds"]:
                played["demolishers_destroyed"] = 0

        def lands_late(now):
            now["rounds"][0]["at_sea_15s"] = 2

        def stands_still(now):
            now["probe"][0].update(reached=False, failure="no path")
        kept = "the defenders destroyed no demolisher over the match"
        for name, change, over, words in (
                ("sa-led", lambda now: None, 1, None), ("sa-led", defends, 1, None),
                ("sa-led", carries, 1, "round 1: the led bot took an objective role"),
                ("sa-led", lands_late, 1, "round 1: 2 attackers still at sea"),
                ("sa-negative", lambda now: None, 1, None), ("sa-negative", drives, 1, "stock control did not show"),
                ("sa-off", drives, 1, "switch-off control did not show"), ("sa-off", drives, 0, None),
                ("sa-normal-3", spares, 1, None), ("sa-normal-3", spares, 2, kept),
                ("ab-normal", lambda now: None, 0, None), ("probe", lambda now: None, 0, None),
                ("probe", stands_still, 0, "beach-1-to-green-waypoint: not reached")):
            for kind, run, line in self.broken():
                with self.subTest(kind, name=name, over=over, words=words):
                    said = dict(change=self.running(name, change, over), signed=[line])
                    if words:
                        self.refused(f"20261220_040000-sota-0+4.*{name}: {words}", *T.WHOLE, run, **said)
                    else:
                        self.goes_on(*T.WHOLE, run, **said)
                        self.assertIn(f"{name} had begun", "\n".join(self.used.values()))

    def test_a_match_that_is_over_is_judged_as_a_whole(self):
        """Though the runner never came to its cleanup, or the cleanup failed."""
        for state in ("done", "cleanup", "cleanup_failed"):
            def short(realm, state=state):
                now = dict(seen(realm), state=state, ended=False, winner="", stopped="cap", cleanup=state == "done")
                now["rounds"] = now["rounds"][:1]
                (T.folder(realm, 4) / "sa-normal-3.jsonl").write_text(json.dumps(now) + "\n", encoding="utf-8")
            for kind, run, line in self.broken():
                with self.subTest(kind, state=state):
                    self.refused("sa-normal-3: both rounds were not played", *T.WHOLE, run, change=short, signed=[line])

    def test_a_match_that_the_runner_couldn_t_judge_is_said_to_the_signer(self):
        """What it asks of a led match before it judges the bots is asked of one that broke off, too."""
        def nobody(now):
            for played in now["rounds"]:
                played["led"]["attacking"] = False

        def left_behind(now):
            for played in now["rounds"]:
                played["led"].update(human_ashore=False, charge_samples=3)

        def over(change):
            def of(realm):
                self.running("sa-led", change, 2)(realm)
                path = T.folder(realm, 4) / "sa-led.jsonl"
                now = json.loads(path.read_text(encoding="utf-8"))
                now.update(state="done", ended=True, winner="alliance", stopped="ended", cleanup=True)
                path.write_text(json.dumps(now) + "\n", encoding="utf-8")
            return of
        for name, change, is_over in (("over, he never attacked", over(nobody), True),
                                      ("over, left behind", over(left_behind), True),
                                      ("running, left behind", self.running("sa-led", left_behind, 1), False)):
            for kind, run, line in self.broken():
                with self.subTest(kind, name=name):
                    self.goes_on(*T.WHOLE, run, change=change, signed=[line])
                    used = "\n".join(self.used.values())
                    self.assertRegex(used, "finished [^;]*sa-led" if is_over else "sa-led had begun")
                    self.assertIn("nobody can judge sa-led", used)

    def test_a_round_that_is_over_and_nobody_can_judge_is_said(self):
        """Also while the match is running. Before its first round is over it has few samples, and that says nothing."""
        def gap(now):
            now["max_gap_ms"] = 1500
        for name, change, over, said in (("gap", gap, 1, True), ("sound", lambda now: None, 1, False),
                                         ("none over", gap, 0, False)):
            for kind, run, line in self.broken():
                with self.subTest(kind, name=name):
                    self.goes_on(*T.WHOLE, run, change=self.running("sa-normal-3", change, over), signed=[line])
                    used = "\n".join(self.used.values())
                    self.assertIn("sa-normal-3 had begun", used)
                    self.assertEqual("nobody can judge sa-normal-3" in used, said)

    def test_the_series_counts_every_round_that_is_over(self):
        """Half of the six: after one of five without the yellow gate no more than two are left."""
        def shut(now):
            for played in now["rounds"]:
                played["gate_destroyed_ms"][records.sota.YELLOW] = -1
        for yellow, on in ((1, False), (2, True)):
            for kind, run, line in self.broken(seen=T.gates(yellow)):
                with self.subTest(kind, yellow=yellow):
                    said = dict(change=self.running("sa-normal-3", shut), signed=[line])
                    if on:
                        self.goes_on(*T.WHOLE, run, **said)
                    else:
                        self.refused("series: the yellow gate fell in 1 of 5 rounds", *T.WHOLE, run, **said)

    def test_a_series_that_was_to_go_on_is_not_judged_as_whole(self):
        """The runner asks for no series of one match, and three of ten don't have to hold a capture yet."""
        one = dict(FULL, matches=1)
        self.goes_on(*T.WHOLE, (one, dict(played=0, worlds=[ENDED], ok=False, error=HANG)), change=third_as_first,
                     signed=[T.plumbing(4)])

        def no_relic(now):
            for played in now["rounds"]:
                played["relic_proof"].update(message=False, criterion=False)
        killed = T.KilledTest()
        run = killed.killed(played=3, worlds=[ENDED] * 4, seen={f"sa-normal-{n}": no_relic for n in (1, 2, 3)})
        self.refused("lost: series: no relic capture", *T.WHOLE, run, signed=[killed.line(4)])

        def fourth(realm):
            (T.folder(realm, 4) / "sa-normal-4.jsonl").write_text("", encoding="utf-8")
        self.goes_on(*T.WHOLE, run, change=fourth, signed=[killed.line(4)])
        self.assertIn("sa-normal-4 had begun", "\n".join(self.used.values()))
        small = killed.killed(run=dict(records.SMALL, matches=3), played=3, worlds=[ENDED] * 3,
                              seen={f"sa-normal-{n}": no_relic for n in (1, 2, 3)})
        self.goes_on(*T.WHOLE, small, signed=[killed.line(4)])  # it asks none of 7v7 either

    def test_a_loss_that_the_report_and_the_traces_show_is_said_once(self):
        def no_relic(now):
            for played in now["rounds"]:
                played["relic_proof"].update(message=False, criterion=False)
        said = self.refused("did not pass: series: no relic capture", *T.WHOLE, (FULL, dict(
            played=4, ok=False, error=HANG, seen={f"sa-normal-{n}": no_relic for n in (1, 2, 3)})))
        self.assertEqual(said.count("no relic capture"), 1, said)

    def test_the_cost_that_nobody_judged_is_said_once(self):
        """Its report lacks the last case, whose trace is whole."""
        def last(realm):
            now = records._case("ab-normal", 15, "ab", "normal", None)["observation"]
            (T.folder(realm, 4) / "ab-normal.jsonl").write_text(json.dumps(now) + "\n", encoding="utf-8")
        self.goes_on(*T.WHOLE, (FULL, dict(played=6, worlds=[ENDED] * 7, ok=False, error=HANG)), change=last,
                     signed=[T.plumbing(4)])
        [why] = self.used.values()
        self.assertIn("finished ab-normal", why)
        self.assertEqual(why.count("nobody can judge its cost"), 1, why)

    def test_a_whole_line_that_can_t_be_read_refuses_wherever_it_stands(self):
        """A killed runner leaves the last one cut, and nothing else."""
        good = json.dumps(dict(records._case("sa-normal-3", 15, "sa", "normal", None)["observation"]))
        for bad in ('{"state": "do', '{"state": "done", "state": "running"}', "null", "[]", ""):
            for text in (f"{bad}\n{good}\n", f"{good}\n{bad}\n"):
                for kind, run, line in self.broken():
                    with self.subTest(kind, bad=bad, last=text.startswith(good)):
                        self.refused("20261220_040000-sota-0+4/sa-normal-3.jsonl: its line [12] can't be read whole",
                                     *T.WHOLE, run, change=written(text), signed=[line])
        self.goes_on(*T.WHOLE, run, change=written(good), signed=[line])  # only its newline is missing

    def test_a_last_line_that_lacks_only_its_newline_is_read(self):
        """What was lost stands in it alone."""
        def change(realm):
            third("running", 1, lost=False)(realm)
            path = T.folder(realm, 4) / "sa-normal-3.jsonl"
            sound = path.read_text(encoding="utf-8")
            third("done")(realm)
            path.write_text(sound + path.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")
        for kind, run, line in self.broken():
            with self.subTest(kind):
                self.refused(f"sa-normal-3: {QUIET}", *T.WHOLE, run, change=change, signed=[line])

    def test_a_trace_that_the_judge_can_t_judge_refuses(self):
        whole = records._case("sa-normal-3", 15, "sa", "normal", None)["observation"]
        for more in (dict(state=None, rounds=None), dict(rounds=None, state="running"),
                     dict(rounds=[1], state="running")):
            for kind, run, line in self.broken():
                with self.subTest(kind, more=more):
                    self.refused("20261220_040000-sota-0+4 can't be read", *T.WHOLE, run,
                                 change=written(json.dumps(dict(whole, **more)) + "\n"), signed=[line])
        for kind, run, line in self.broken():
            self.refused("20261220_040000-sota-0+4 can't be read: .*x.jsonl", *T.WHOLE, run, signed=[line],
                         change=written(json.dumps(whole) + "\n", "x.jsonl"))


def written(text, name="sa-normal-3.jsonl"):
    return lambda realm: (T.folder(realm, 4) / name).write_text(text, encoding="utf-8")


def third_as_first(realm):
    """The only match of a run, over and without a relic capture."""
    now = records.copy.deepcopy(records._case("sa-normal-1", 15, "sa", "normal", None)["observation"])
    (T.folder(realm, 4) / "sa-normal-1.jsonl").write_text(json.dumps(now) + "\n", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
