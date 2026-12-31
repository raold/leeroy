"""G5 over runs that lost a pull's end line, by every dungeon's judge (review of #774): a wipe whose line was lost
turned a failing set into a passing one. Such a pull is unknown: it counts for no pass that it could take away, and
never hides a known fail. Each judge's own test runs, with lines taken out. Where a judge wants a run's lines to agree
(gates.ends, gate rule H), such a pull takes the pass away even if it could not decide the bar."""

import dataclasses
import unittest
from types import SimpleNamespace

import test_brc_judge as brc
import test_stonecore_judge as stonecore
import test_tjs_judge as tjs
import test_tott_judge as tott
import test_vortex_pinnacle_judge as vp
from leeroy_dojo.realm import brc as brc_judge
from leeroy_dojo.realm import gates

# The tag of its lines, its first boss, and the last one a run may leave alive, with what such a run's lines say.
LINES = {"brc": ("brc", "romogg", "obsidius", dict(skip=("obsidius",))),
         "tott": ("tott", "nazjar", "ghursha", dict(skip=("ghursha", "ozumat"), mech={"done_mask": 3})),
         "sc": ("sc", "corborus", "azil", dict(skip=("azil",))),
         "tjs": ("tjs", "mari", "sha", dict(skip=("sha",), mech={"done_mask": 7})),
         "vp": ("vp", "ertan", "asaad", dict(skip=("asaad",)))}

AGREE = {"brc", "tott", "sc", "tjs", "vp"}  # the judges with gates.ends


def judge(key, runs):
    if key in ("brc", "tott"):
        return {"brc": brc, "tott": tott}[key].gates(set_82=runs)["G5"]
    return {"sc": stonecore, "tjs": tjs, "vp": vp}[key].judged(a=runs)["G5"]


def set_a(key, over, count):
    """Ten good runs, the first `count` with these arguments."""
    if key in ("brc", "tott"):
        return {"brc": brc, "tott": tott}[key].mixed(over, count)
    m = {"sc": stonecore, "tjs": tjs, "vp": vp}[key]
    return m.set_a(m.every_index(over, range(count)))


class LostEndTest(unittest.TestCase):
    def each(self):
        for key, (tag, first, last, alive) in LINES.items():
            yield SimpleNamespace(key=key, encounter=f"{tag}_encounter", mech=f"dojo_{tag}_mech", first=first,
                                  last=last, alive=alive)

    @staticmethod
    def without(run, *gone, count=None):
        """The run without the first `count` (all) lines that hold every word of one of `gone`."""
        out = []
        for line in run.lines:
            if count != 0 and any(all(word in line.split() for word in words.split()) for words in gone):
                count = None if count is None else count - 1
                continue
            out.append(line)
        assert len(out) < len(run.lines), gone
        return dataclasses.replace(run, lines=out)

    def wiped(self, d, boss, count, lost, *gone, **over):
        """Set A with `count` runs wiped on a boss, `lost` of them without these lines."""
        runs = set_a(d.key, dict(wipes=(boss,), **over), count)
        return [self.without(r, *gone) if i < lost else r for i, r in enumerate(runs)]

    def test_the_third_wipe_s_lost_line_is_no_pass(self):
        """The boss killed after it, and the pull the run's last."""
        for d in self.each():
            with self.subTest(dungeon=d.key):
                for boss, over in ((d.first, {}), (d.last, d.alive)):
                    with self.subTest(boss=boss):
                        self.assertEqual(judge(d.key, self.wiped(d, boss, 3, 0, **over)).verdict, "fail")
                        wipe = f"{d.encounter} boss={boss} event=wipe"
                        for lost in (1, 3):
                            got = judge(d.key, self.wiped(d, boss, 3, lost, wipe, **over))
                            self.assertEqual(got.verdict, "no data", got.detail)

    def test_the_verdict_counts_the_runs_with_such_a_pull(self):
        for d in self.each():
            with self.subTest(dungeon=d.key):
                got = judge(d.key, self.wiped(d, d.last, 3, 2, f"{d.encounter} boss={d.last} event=wipe", **d.alive))
                self.assertIn(f"{d.last} wiped in 1/10 runs (max 2), 2 with a pull whose end is lost", got.detail)

    def test_a_wipe_the_observer_alone_saw_is_unknown_too(self):
        """Both of the script's lines of the pull are gone; the observer's fight line still tells of it."""
        for d in self.each():
            with self.subTest(dungeon=d.key):
                gone = [f"{d.encounter} boss={d.last} event={event}" for event in ("engage", "wipe")]
                got = judge(d.key, self.wiped(d, d.last, 3, 1, *gone, **d.alive))
                self.assertEqual(got.verdict, "no data", got.detail)

    def test_three_known_wipes_fail_whatever_a_lost_line_holds(self):
        """Of the same boss, and of another one."""
        for d in self.each():
            with self.subTest(dungeon=d.key):
                wipe = f"{d.encounter} boss={d.last} event=wipe"
                self.assertEqual(judge(d.key, self.wiped(d, d.last, 4, 1, wipe, **d.alive)).verdict, "fail")
                runs = set_a(d.key, dict(wipes=(d.first, d.last), **d.alive), 3)
                runs[0] = self.without(runs[0], wipe)
                self.assertEqual(judge(d.key, runs).verdict, "fail")

    def undecided(self, key, got, why):
        """A pull without its end that could not decide the bar: a pass, but for the judges that want the lines to
        agree."""
        self.assertEqual(got.verdict, "no data" if key in AGREE else "pass", got.detail)
        if key in AGREE:
            self.assertIn(why, got.detail)

    def test_a_lost_line_that_could_not_decide_costs_the_pass_only_where_the_lines_have_to_agree(self):
        for d in self.each():
            with self.subTest(dungeon=d.key):
                wipe = f"{d.encounter} boss={d.last} event=wipe"
                got = judge(d.key, self.wiped(d, d.last, 2, 1, wipe, **d.alive))
                self.undecided(d.key, got, f"run 1: {d.last} wiped 0 times, 1 by the fight lines")

    def test_a_run_stopped_in_the_middle_of_a_fight_costs_the_pass_only_where_the_lines_have_to_agree(self):
        """Its last pull never ended: the cap stopped it, and no line was lost (PM, 2026-12-25: strictly)."""
        for d in self.each():
            with self.subTest(dungeon=d.key):
                runs = set_a(d.key, dict(manual=True, **d.alive), 1)
                at = next(i for i, line in enumerate(runs[0].lines) if d.mech in line)
                pull = f"{d.encounter} boss={d.last} event=engage ms=0 alive=5 deaths=0"
                runs[0] = dataclasses.replace(runs[0], lines=[*runs[0].lines[:at], pull, *runs[0].lines[at:]])
                self.undecided(d.key, judge(d.key, runs), f"run 1: {d.last} engaged 1 times and ended 0")

    def test_kills_whose_done_line_is_lost_never_mend_the_median(self):
        """Six kills with two deaths each: four of them without their done lines left the good ones the majority."""
        for d in self.each():
            with self.subTest(dungeon=d.key):
                runs = set_a(d.key, dict(boss_deaths={d.first: 2}), 6)
                self.assertEqual(judge(d.key, runs).verdict, "fail")
                done = f"{d.encounter} boss={d.first} event=done"
                lost = [self.without(r, done) if i < 4 else r for i, r in enumerate(runs)]
                got = judge(d.key, lost)
                self.assertEqual(got.verdict, "no data", got.detail)

    def test_blackrock_s_set_with_one_done_line_lost_has_no_data(self):
        """Its G5 reads no mech line, so the run stays read; one unknown kill among ten good ones decides nothing, but
        the lines don't agree."""
        runs = set_a("brc", {}, 0)
        runs[0] = self.without(runs[0], "brc_encounter boss=karsh event=done")
        self.undecided("brc", judge("brc", runs), "run 1: karsh engaged 1 times and ended 0")


class UnendedTest(unittest.TestCase):
    def test_the_bosses_with_a_pull_without_its_end(self):
        def of(*events, fights=(), more=()):
            lines = [f"x_encounter boss={b} event={e} ms=0" for b, e in events]
            return gates.unended([*lines, *(f"dojo_x_fight boss={b} pull=1 result={r}" for b, r in fights), *more],
                                 "x_encounter", "dojo_x_fight")
        self.assertEqual(of(("a", "engage"), ("a", "wipe"), ("a", "engage"), ("a", "done")), set())
        self.assertEqual(of(("a", "engage"), ("a", "engage"), ("a", "done")), {"a"})
        self.assertEqual(of(("a", "engage"), ("b", "engage"), ("b", "done")), {"a"})
        self.assertEqual(of(("a", "engage"), ("a", "beaten"), ("a", "done")), set())
        self.assertEqual(of(("a", "engage"), ("a", "done"), fights=(("a", "wipe"), ("a", "kill"))), {"a"})
        self.assertEqual(of(("a", "engage"), ("a", "wipe"), fights=(("a", "wipe"),)), set())
        self.assertEqual(of(("a", "engage"), ("a", "done"), fights=(("a", "kill"), ("b", "kill"))), {"b"})
        self.assertEqual(of(("a", "engage"), ("a", "done"), more=("x_encounter boss=b boss=b event=engage",
                                                                  "dojo_x_fight result=wipe", "x_encounter")), set())


if __name__ == "__main__":
    unittest.main()
