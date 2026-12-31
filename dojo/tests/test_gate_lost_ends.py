"""G5 over runs that lost a pull's end line, by every dungeon's judge (review of #774): a wipe whose line was lost
turned a failing set into a passing one. Such a pull is unknown: it counts for no pass that it could take away, and
never hides a known fail. Each judge's own test runs, with lines taken out. Where a judge wants a run's lines to agree
(gates.ends, gate rule H), such a pull takes the pass away even if it could not decide the bar. So it does everywhere if
the boss wasn't killed later: the run ended on him, and no bar leaves it out (PM, 2026-12-31)."""

import dataclasses
import itertools
import re
import unittest
from types import SimpleNamespace
from unittest import mock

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
        """A pull without its end, of a boss that the run never killed. It could not decide the bar."""
        self.assertEqual(got.verdict, "no data", got.detail)
        self.assertIn(why if key in AGREE else f"no line tells the end of {LINES[key][2]}'s pull", got.detail)

    def test_a_lost_line_that_could_not_decide_costs_the_pass(self):
        for d in self.each():
            with self.subTest(dungeon=d.key):
                wipe = f"{d.encounter} boss={d.last} event=wipe"
                got = judge(d.key, self.wiped(d, d.last, 2, 1, wipe, **d.alive))
                self.undecided(d.key, got, f"run 1: {d.last} wiped 0 times, 1 by the fight lines")

    def test_a_run_stopped_in_the_middle_of_a_fight_costs_the_pass(self):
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


class DamagedPairTest(unittest.TestCase):
    """Codex on #857: a death line without its pull, beside another one whose fight line was lost, stopped the judge.
    Whatever two lines of a run lack, its G5 has no data."""
    READS = {"encounter": ("boss", "event", "alive", "deaths"), "fight": ("boss", "pull", "result"),
             "death": ("boss", "pull", "alive")}  # what gates.ends reads of each

    def spoilt(self, line):
        """The line with one field that is read lost, emptied or an x, for each of them."""
        for key in self.READS[line.split()[0].rsplit("_", 1)[1]]:
            for value in ("", f" {key}=", f" {key}=x"):
                yield re.sub(rf" {key}=\S*", value, line, count=1)

    def log(self, key):
        """A run's lines with a wipe on its last boss and the kill after it, and which of them name him."""
        tag, _, last, _ = LINES[key]
        lines = set_a(key, dict(wipes=(last,)), 1)[0].lines
        if key == "brc":  # its observer alone says at a member's death how many are left
            lines = [*(f"dojo_brc_death instance=7 pull={pull} boss={last} at_ms=9 player=1 role=d killer=39698 "
                       f"blow=melee blow_dmg=9 overkill=1 taken5=none heal5=0 alive=0" for pull in (1, 2)), *lines]
        kinds = (f"{tag}_encounter", f"dojo_{tag}_fight", f"dojo_{tag}_death")
        return lines, [i for i, x in enumerate(lines) if x.split()[0] in kinds and f"boss={last}" in x.split()]

    def agreed(self, key):
        """gates.ends as the dungeon's judge calls it, for the lines of one run."""
        with mock.patch.object(gates, "ends", wraps=gates.ends) as seen:
            self.assertEqual(judge(key, set_a(key, {}, 0)).verdict, "pass")
        bar, _, *rest = seen.call_args.args

        def read(lines):
            try:
                return gates.ends(bar, [SimpleNamespace(run=gates.Run(record=None, lines=lines))], *rest).verdict
            except Exception as e:  # noqa: BLE001 - it's what this looks for
                return repr(e)
        return read

    def test_no_two_damaged_lines_stop_the_check_or_pass_it(self):
        for key in sorted(AGREE):
            lines, his = self.log(key)
            read = self.agreed(key)
            self.assertEqual(read(lines), "pass")
            got = {}
            for i, j in itertools.combinations_with_replacement(his, 2):
                for one, two in itertools.product(self.spoilt(lines[i]), self.spoilt(lines[j]) if j != i else ("",)):
                    log = [one if n == i else two if n == j else x for n, x in enumerate(lines)]
                    got.setdefault(read(log), []).append((one, two))
            with self.subTest(dungeon=key):
                self.assertEqual({what: pairs[0] for what, pairs in got.items() if what != "no data"}, {})
                self.assertGreater(len(got["no data"]), 1500)

    def test_an_event_of_the_script_s_own_is_no_end_and_an_unknown_one_is_damage(self):
        """The Jade Serpent's script writes more than a pull's begin and end (PM, 2026-12-31): its judge names them, and
        they count for nothing. In every other dungeon, and by any other name, such a line can't be read."""
        for key in sorted(AGREE):
            lines, his = self.log(key)
            read = self.agreed(key)
            at = next(i for i in his if " event=engage " in lines[i])
            own = tjs.tjs.EVENTS[3:] if key == "tjs" else ()
            for event in (*tjs.tjs.EVENTS[3:], "enraged"):
                line = re.sub(r" alive=\d+", " alive=1", lines[at].replace("event=engage", f"event={event}"))
                with self.subTest(dungeon=key, event=event):
                    self.assertEqual(read([*lines[:at + 1], line, *lines[at + 1:]]),
                                     "pass" if event in own else "no data")

    def test_an_event_of_the_script_s_own_tells_of_no_more_deaths_than_its_pull_s_end(self):
        """They only grow in a pull, so more of them at its middle than at its end can't both be true (PM, 2026-12-31).
        Behind the end is no pull, as for the breath's retry."""
        lines, his = self.log("tjs")
        read = self.agreed("tjs")
        engage, end = (max(i for i in his if f" event={event} " in lines[i]) for event in ("engage", "done"))
        for event in tjs.tjs.OWN_EVENTS:
            for told, at_end, inside, on in ((0, 0, True, True), (1, 1, True, True), (1, 0, True, False),
                                             (3, 2, True, False), (1, 0, False, True)):
                with self.subTest(event=event, told=told, at_end=at_end, inside=inside):
                    own = re.sub(r" deaths=\d+", f" deaths={told}",
                                 lines[engage].replace("event=engage", f"event={event}"))
                    last = re.sub(r" deaths=\d+", f" deaths={at_end}", lines[end])
                    at = engage + 1 if inside else end + 1
                    log = [*lines[:end], last, *lines[end + 1:]]
                    self.assertEqual(read([*log[:at], own, *log[at:]]), "pass" if on else "no data")

    def test_nor_than_its_wipe_s_end(self):
        lines, his = self.log("tjs")
        engage, wipe = (next(i for i in his if f" event={event} " in lines[i]) for event in ("engage", "wipe"))
        [at_end] = re.findall(r" deaths=(\d+)", lines[wipe])
        for event in tjs.tjs.OWN_EVENTS:
            for more, on in ((-1, True), (0, True), (1, False)):
                with self.subTest(event=event, more=more):
                    own = re.sub(r" deaths=\d+", f" deaths={int(at_end) + more}",
                                 lines[engage].replace("event=engage", f"event={event}"))
                    self.assertEqual(self.agreed("tjs")([*lines[:engage + 1], own, *lines[engage + 1:]]),
                                     "pass" if on else "no data")

    def test_an_event_between_two_pulls_tells_nothing_of_the_next(self):
        lines, his = self.log("tjs")
        first, second = (i for i in his if " event=engage " in lines[i])
        self.assertTrue(first < next(i for i in his if " event=wipe " in lines[i]) < second)
        for event in tjs.tjs.OWN_EVENTS:
            own = re.sub(r" deaths=\d+", " deaths=5", lines[second].replace("event=engage", f"event={event}"))
            with self.subTest(event=event):
                self.assertEqual(self.agreed("tjs")([*lines[:second], own, *lines[second:]]), "pass")

    def test_the_judge_goes_on_and_g5_has_no_data(self):
        """The same pairs in one of set A's ten, for the fields that name a line's pull and boss."""
        for key in sorted(AGREE):
            lines, his = self.log(key)
            for i, j in itertools.combinations(his, 2):
                both = [re.sub(r" (?:boss|pull)=\S*", "", lines[n], count=1) for n in (i, j)]
                last = [re.sub(r"^(.*) (?:boss|pull)=\S*", r"\1", lines[n]) for n in (i, j)]
                for one, two in (both, last):
                    with self.subTest(dungeon=key, lines=(one, two)):
                        runs = set_a(key, {}, 0)
                        log = [one if n == i else two if n == j else x for n, x in enumerate(lines)]
                        runs[0] = dataclasses.replace(runs[0], lines=log)
                        try:
                            got = judge(key, runs)
                        except Exception as e:  # noqa: BLE001 - it's what this looks for
                            self.fail(f"the judge stopped: {e!r}")
                        self.assertEqual(got.verdict, "no data", got.detail)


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
