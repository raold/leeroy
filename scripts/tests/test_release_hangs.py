"""Whether a world of the build hung, by the simpler rule: each tick above 5 seconds that the guard's hold doesn't
explain needs a line of its own, and a log that nobody can go by refuses."""
from datetime import timedelta
import json
import re
import shutil
import unittest

import release_records as records
from release_records import DAY, ENDED, SETS, STIM, sha
import test_release_simple as simple

WORLD = "worldserver-20261220_120100.out"  # the one of the sets, up from 12:03:11 on
LINE, LONG = (f"hang {WORLD} 2026-12-20 12:20:00 {ms}ms" for ms in (23832, 600000))
OLDER = "20261219_150000-brc-control-77777777"  # another build's, before all of this one's
# What the guard writes of one realm names that and no program; of what it still can't wake it names nothing.
ALONE = ("resume-to-stop", "shut-down", "stuck", "shutdown-put-off", "void-not-written", "nothing-open")
# A piece of a real log: two ticks that were over in the same second.
REAL = """2027-01-01 00:16:31 Update time diff: 105ms with 0 players online
2027-01-01 00:16:31 Last 500 diffs summary:
2027-01-01 00:16:31 |- Mean: 15ms
2027-01-01 00:16:31 |- Median: 11ms
2027-01-01 00:16:31 |- Percentiles (95, 99, max): 34ms, 66ms, 105ms
2027-01-01 00:16:31 Update time diff: 116ms with 0 players online
2027-01-01 00:16:31 Last 500 diffs summary:
2027-01-01 00:16:31 |- Mean: 16ms
2027-01-01 00:16:31 |- Median: 11ms
2027-01-01 00:16:31 |- Percentiles (95, 99, max): 36ms, 73ms, 116ms
"""


class HangCase(simple.SimpleCase):
    def events(self, *said, realm="claude-brc", kinds=("db", "world"), signed=True):
        """The guard's own file, with these events, each at its "hh:mm:ss", and the line that names it. A third word
        says of which realm an event is, or of which programs, if not of all of ours."""
        path, lines = self.data / "events.jsonl", []
        for at, what, *own in said:
            of = dict(dict(realm=realm, kinds=kinds), **(own[0] if own else {}))
            lines.append(dict(
                t=(DAY + timedelta(hours=int(at[:2]), minutes=int(at[3:5]), seconds=float(at[6:]))).timestamp(), at=at,
                event=what, reason="a game", procs=[] if what in (*ALONE, "still-suspended") else [
                    dict(pid=n, instance=of["realm"], kind=kind, name="a.exe") for n, kind in enumerate(of["kinds"])],
                **(dict(instance=of["realm"]) if what in ALONE else {})))
        path.write_text("".join(f"{json.dumps(line)}\n" for line in lines), encoding="utf-8")
        if signed:
            self.approvals = [*(line for line in self.approvals if not line.startswith("holds ")),
                              f"holds {path} {sha(path)}"]
        return path

    def another(self, folder):
        """A world of another build, 16 minutes long, and its first line in the log."""
        self.sessions(folder, source=dict(self.source, revisions=dict(self.source["revisions"], source="c" * 40)))

    def hangs(self, tick, *words, line=LINE):
        """That this tick needs its line, and what stands beside it."""
        self.realm.ticks = {of for of in self.realm.ticks if of[1] <= 1000}
        self.realm.tick(*tick)
        said = self.refused(f"hang: no signed line for {re.escape(line[5:])} [(]a tick of ")
        why = next(text for text in said.splitlines() if line[5:] in text)
        for word in words:
            self.assertIn(word, why)
        return why


class TickTest(HangCase):
    def test_a_tick_above_five_seconds_needs_its_line(self):
        """The world of 2027-01-01, 14:31, ended in order after it, so nothing else asked about it."""
        self.hangs(("12:20:00", 23832), "a tick of 23.8 s", "a hang counts like a crash of the server; signed only if "
                   "it was shown that a setting which live has off causes it",
                   "no `holds` line names the guard's events", "<the cause, at least 3 words>")
        self.approvals = [f"{LINE} the bots talked in circles, which live has off"]
        self.assertIn(f"ticks above 1 s in the ", said := self.goes_on())
        self.assertIn(LINE, said)

    def test_each_one_needs_its_own(self):
        self.realm.tick("12:20:00", 23832)
        self.realm.tick("12:20:11", 11573)
        self.approvals = [f"{LINE} the bots talked in circles, which live has off"]
        said = self.refused(f"hang: no signed line for {WORLD} 2026-12-20 12:20:11 11573ms")
        self.assertNotIn(f"no signed line for {LINE[5:]}", said)

    def test_so_does_one_in_any_run_of_the_build(self):
        for at, folder, world in (("10:05:00", STIM, "20261220_100100"),
                                  ("18:10:00", "the restart test", "20261220_180100")):
            with self.subTest(folder=folder):
                self.hangs((at, 7452), line=f"hang worldserver-{world}.out 2026-12-20 {at} 7452ms")

    def test_it_takes_more_than_five_seconds(self):
        self.realm.tick("12:20:00", 5000)
        self.assertIn(f"worlds of this build: 1 in {WORLD}\n", said := self.goes_on())
        self.assertNotIn("that the guard's hold explains", said)
        self.hangs(("12:20:00", 5001), "a tick of 5.0 s", line=LINE.replace("23832", "5001"))

    def test_shorter_ones_are_counted_for_each_world(self):
        self.assertRegex(self.goes_on(), r"ticks above 1 s in the \d+ worlds of this build: none\n")
        for at, ms in (("12:20:00", 1001), ("12:20:09", 4000), ("12:21:00", 1000), ("18:10:00", 1200)):
            self.realm.tick(at, ms)
        self.assertRegex(self.goes_on(), rf"worlds of this build: 2 in {WORLD}, 1 in worldserver-20261220_180100.out\n")

    def test_the_day_counts_and_not_only_the_time(self):
        for day in (1, 7):
            self.realm.tick(DAY + timedelta(days=-day, hours=12, minutes=20), 23832)
        self.goes_on()

    def test_one_of_another_build_is_not_asked(self):
        """Whether its world ran before this build's or after them."""
        for folder, at in ((OLDER, timedelta(hours=-8, minutes=-50)),
                           ("20261220_210000-brc-control-77777777", timedelta(hours=21, minutes=10))):
            self.another(folder)
            self.realm.tick(DAY + at, 23832)
            self.goes_on()

    def test_one_across_two_worlds_is_the_one_s_in_whose_time_it_was_over(self):
        for at in ("12:01:05", "12:01:00"):  # the second in which that one began is its own
            with self.subTest(at=at):
                self.approvals = []
                self.hangs((at, 10_000), line=f"hang {WORLD} 2026-12-20 {at} 10000ms")
                self.approvals = [f"hang {WORLD} 2026-12-20 {at} 10000ms the bots talked in circles"]
                self.goes_on()

    def test_each_realm_has_its_own_log(self):
        ours, self.realm = self.realm, records.Realm(self.data / "more", "claude-other")
        run = self.sessions("20261220_170000-tott-tries-x-1234abcd")
        (run / "report.json").write_text(json.dumps(dict(source=self.source, preflight=dict(
            self.preflight, layout=str(self.realm.layout)))), encoding="utf-8")
        self.goes_on()
        self.realm.tick("17:10:00", 23832)
        self.realm = ours
        self.refused("hang: no signed line for worldserver-20261220_170100.out 2026-12-20 17:10:00 23832ms")

    def test_the_page_says_what_is_never_in_the_log(self):
        """The core writes a tick down as the next one begins, so nothing of a world's last one and its shutdown."""
        self.assertIn("NOT in that log: each world's last tick, and how long its shutdown took\n", self.goes_on())


class HoldTest(HangCase):
    HELD = ("12:10:00", "suspend"), ("12:20:00", "resume")

    def test_one_that_a_hold_covers_is_none(self):
        self.events(*self.HELD)
        self.realm.tick("12:20:00", 600_000)
        said = self.goes_on()
        self.assertIn(f"ticks above 5 s that the guard's hold explains: 2026-12-20 12:20:00 600 s in {WORLD}\n", said)
        self.assertRegex(said, r"ticks above 1 s in the \d+ worlds of this build, without what the guard held: "
                               r"none\n")

    def test_five_seconds_of_its_own_are_left_to_it(self):
        self.events(*self.HELD)
        self.realm.tick("12:20:02", 605_000)  # three before the hold and two after it
        self.assertIn(f"worlds of this build, without what the guard held: 1 in {WORLD}\n", self.goes_on())
        self.hangs(("12:20:02", 606_000), "a tick of 606.0 s, 6 s of them its own and the rest held by the guard",
                   line=f"hang {WORLD} 2026-12-20 12:20:02 606000ms")

    def test_a_hold_that_only_overlaps_explains_no_longer_one(self):
        self.events(("12:10:00", "suspend"), ("12:10:30", "resume"))
        self.hangs(("12:20:00", 600_000), "570 s of them its own", line=LONG)

    def test_it_has_to_have_held_this_world(self):
        for more in (dict(kinds=("db", "runner")), dict(realm="claude-other"), dict(signed=False)):
            with self.subTest(more=more):
                self.approvals = []
                self.events(*self.HELD, **more)
                why = self.hangs(("12:20:00", 600_000), "a tick of 600.0 s;", line=LONG)
                self.assertEqual("nobody can say here whether it held the world" in why, more == dict(signed=False))

    def test_it_ends_with_the_first_event_that_may_have_ended_it(self):
        for what in (("died",), ("resume-to-stop",), ("shut-down",), ("stuck",),
                     ("not-resumed", dict(kinds=("db",)))):  # it names those that it couldn't wake, and not ours
            with self.subTest(what=what):
                self.events(("12:10:00", "suspend"), ("12:11:00", *what), ("12:20:00", "resume"))
                self.hangs(("12:20:00", 600_000), "540 s of them its own", line=LONG)
        self.events(("12:10:00", "suspend"))  # and nobody knows when it ended
        self.hangs(("12:20:00", 600_000), "a tick of 600.0 s;", line=LONG)

    def test_one_whose_end_was_never_written_explains_nothing(self):
        """The guard's next word says only that it had ended by then. The world ran since nobody knows when, and it may
        have hung."""
        alone, runner = dict(kinds=("db",)), dict(kinds=("runner",))
        for what, own in ((("suspend",), "60 s of them its own"), (("suspend-late",), "60 s of them its own"),
                          *((what, "a tick of 600.0 s;") for what in (
                              ("suspend", alone), ("adopt", alone), ("adopt-runner", runner), ("resume-runner", runner),
                              ("something new",)))):  # of which nobody knows here what it says
            with self.subTest(what=what):
                self.events(("12:10:00", "suspend"), ("12:11:00", *what), ("12:20:00", "resume"))
                self.hangs(("12:20:00", 600_000), own, line=LONG)
        for more in ((("13:30:00", "suspend"),), (("12:12:00", "adopt", alone), ("12:30:00", "resume"))):
            with self.subTest(more=more):
                self.events(("12:10:00", "suspend"), *more)
                self.hangs(("12:20:00", 23832), "a tick of 23.8 s;")

    def test_it_may_begin_later_than_the_others(self):
        self.events(("12:09:00", "suspend", dict(kinds=("db",))), ("12:10:00", "suspend-late", dict(kinds=("world",))),
                    ("12:20:00", "resume"))
        self.realm.tick("12:20:00", 600_000)
        self.goes_on()

    def test_what_the_guard_notes_during_a_hold_ends_none(self):
        other = dict(realm="claude-other")
        for what in (("suspend-late", dict(kinds=("runner",))), ("adopt",), ("void-not-written",), ("nothing-open",),
                     ("not-resumed",), ("still-suspended",), ("shutdown-put-off",), ("died", dict(kinds=("db",))),
                     ("died", other), ("resume-to-stop", other), ("shut-down", other), ("stuck", other)):
            with self.subTest(what=what):
                self.events(("12:10:00", "suspend"), ("12:12:00", *what), ("12:20:00", "resume"))
                self.realm.tick("12:20:00", 600_000)
                self.goes_on()

    def test_the_line_names_the_events_themselves(self):
        self.realm.tick("12:20:00", 600_000)
        path = self.events(*self.HELD)
        path.write_text(path.read_text(encoding="utf-8") + "{\"t\": 17", encoding="utf-8")
        self.refused("approvals: a line lacks its evidence events.jsonl with that hash")
        self.approvals = [f"holds {path} {sha(path)}"]
        self.refused("approvals: a line lacks the guard's own events, each line whole")


class BehindTest(HangCase):
    """What the PM may sign right behind a hold: two of the conditions are read here (PM, 2027-01-01)."""
    SOON = "within 60 s of one of 10 minutes or more: "
    BACK = "back under 1 s within 2 minutes, for 2 more, and it ran on: "

    def setUp(self):
        super().setUp()
        self.realm.world("12:01", ENDED, minutes=50)

    def test_both_are_told(self):
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"))
        why = self.hangs(("12:20:12", 9713), f"began 2 s after a hold of 600 s: {self.SOON}yes; {self.BACK}yes",
                         line=f"hang {WORLD} 2026-12-20 12:20:12 9713ms")
        self.assertIn("The last two nobody can read here: it was measured again at a later long hold, and the code "
                      "that is busy in those seconds is named, so the hold itself is the cause; and the owner has "
                      "read on the page, before the go for this dungeon, how long it was and how often, and that "
                      "their server is never held", why)

    def test_the_last_hold_before_it_counts(self):
        self.events(("12:05:00", "suspend"), ("12:06:00", "resume"), ("12:10:00", "suspend"), ("12:20:00", "resume"))
        self.hangs(("12:20:12", 9713), f"began 2 s after a hold of 600 s: {self.SOON}yes",
                   line=f"hang {WORLD} 2026-12-20 12:20:12 9713ms")

    def test_one_that_seems_to_begin_in_the_hold_s_last_second_began_with_its_end(self):
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"))
        why = self.hangs(("12:20:09", 9713), f"began 0 s after a hold of 600 s: {self.SOON}yes",
                         line=f"hang {WORLD} 2026-12-20 12:20:09 9713ms")
        self.assertNotIn("of them its own", why)  # they share less than a second

    def test_a_hold_of_the_world_before_it_says_nothing(self):
        self.events(("11:50:30", "suspend"), ("12:00:59", "resume"))
        why = self.hangs(("12:01:30", 9713), "a tick of 9.7 s;", line=f"hang {WORLD} 2026-12-20 12:01:30 9713ms")
        self.assertNotIn("after a hold", why)

    def test_one_that_comes_later_or_after_a_shorter_hold_is_not_soon_enough(self):
        for begun, tick, soon in (("12:10:00", "12:21:10", "yes"), ("12:10:00", "12:21:11", "NO"),
                                  ("12:10:01", "12:20:12", "NO")):
            with self.subTest(begun=begun, tick=tick):
                self.events((begun, "suspend"), ("12:20:00", "resume"))
                self.hangs((tick, 10_000), f"{self.SOON}{soon}; {self.BACK}yes",
                           line=f"hang {WORLD} 2026-12-20 {tick} 10000ms")

    def test_one_that_goes_on_in_others_is_not_back(self):
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"))
        self.realm.tick("12:22:13", 900)
        self.hangs(("12:20:12", 9713), f"{self.BACK}yes", line=f"hang {WORLD} 2026-12-20 12:20:12 9713ms")
        for at, ms, back in (("12:22:13", 1001, "NO"), ("12:22:10", 4000, "yes"), ("12:22:20", 4000, "NO"),
                             ("12:24:15", 4000, "NO"), ("12:24:16", 4000, "yes")):
            with self.subTest(at=at):
                self.realm.ticks = {of for of in self.realm.ticks if of[1] <= 900}
                self.realm.tick(at, ms)
                self.realm.tick("12:20:12", 9713)
                self.refused(rf"12:20:12 9713ms .*{re.escape(self.BACK)}{back}")

    def test_what_it_was_held_for_again_is_not_its_own_time(self):
        """And the page says so, or a person would take the two minutes for the clock's."""
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"), ("12:21:12", "suspend"), ("12:31:12", "resume"))
        self.realm.tick("12:31:13", 661_000 - 60_000)  # the hold, and a second of its own
        self.realm.tick("12:31:20", 4000)
        self.refuse_beside("", "yes")
        self.realm.tick("12:32:14", 4000)  # two minutes of its own are over at 12:32:12
        self.refuse_beside("", "NO")
        self.realm.ticks = {of for of in self.realm.ticks if of[1] <= 1000}
        self.realm.tick("12:31:20", 650_000)  # the guard held it in the middle of this one
        self.refuse_beside(", and not back before that", "yes")

    def refuse_beside(self, before, back):
        self.realm.tick("12:20:12", 9713)
        said = (f"back under 1 s within 2 minutes of its own time (held again after 60 s, for 600 s{before}), for 2 "
                f"more, and it ran on: {back}")
        self.refused(f"12:20:12 9713ms .*{re.escape(said)}")

    def test_nor_is_it_in_the_two_minutes_after_those(self):
        """Or a hold would use them up, and a slow tick right behind it would pass for one that came much later."""
        one, two, other = ("after 121 s, for 600 s", "after 751 s, for 60 s", "after 60 s, for 600 s")
        behind = [("12:22:13", "suspend"), ("12:32:13", "resume")]
        again = [("12:32:43", "suspend"), ("12:33:43", "resume")]
        early = [("12:21:12", "suspend"), ("12:31:12", "resume")]
        border = [("12:22:10", "suspend"), ("12:32:10", "resume")]
        for held, slow, first, second, back in (
                (behind, "12:32:17", "", one, "NO"), (behind, None, "", one, "yes"),
                (behind, "12:34:13", "", one, "NO"), (behind, "12:34:14", "", one, "yes"),  # over at 12:34:12
                (behind + again, "12:35:13", "", f"{one}; {two}", "NO"),
                (behind + again, "12:35:14", "", f"{one}; {two}", "yes"),
                (early + again, "12:35:13", other, "after 751 s, for 60 s", "NO"),
                (early + again, "12:35:14", other, "after 751 s, for 60 s", "yes"),
                (early + [("12:31:42", "suspend"), ("12:31:52", "resume")], None,
                 f"{other}; after 690 s, for 10 s", "", "yes"),
                ([("12:22:12", "suspend"), ("12:32:12", "resume")], "12:34:13", "", "after 120 s, for 600 s", "NO"),
                (border, "12:34:13", "after 118 s, for 600 s", "", "NO"),
                (border, "12:34:14", "after 118 s, for 600 s", "", "yes")):
            with self.subTest(held=held, slow=slow):
                self.events(("12:10:00", "suspend"), ("12:20:00", "resume"), *held)
                self.realm.ticks = {of for of in self.realm.ticks if of[1] <= 1000}
                if slow:
                    self.realm.tick(slow, 2000)
                self.ran_on(first, second, back)

    def test_a_hold_that_ended_in_the_tick_s_last_second_is_none_of_the_time_after_it(self):
        """The log names only the second, so the tick seems to be over half a second before its hold."""
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"), ("12:21:00", "suspend"), ("12:33:12.5", "resume"))
        self.realm.tick("12:48:00", 2000)  # the two minutes would begin here, if the whole hold counted
        self.realm.tick("12:33:12", 780_000)
        self.refused(f"12:33:12 780000ms .*{re.escape(self.BACK)}yes")

    def test_a_world_that_ended_in_those_did_not_run_on(self):
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"), ("12:22:13", "suspend"), ("12:32:13", "resume"))
        for minutes, back in ((24, "NO"), (33, "NO"), (34, "yes")):  # the four minutes are over at 12:34:12
            with self.subTest(minutes=minutes):
                self.realm.world("12:01", ENDED, minutes=minutes)
                self.ran_on("", "after 121 s, for 600 s", back)

    def ran_on(self, first, second, back):
        """What the page says of this tick: how it was held in each of the two stretches, and whether it ran on."""
        self.realm.tick("12:20:12", 9713)
        held = [f" of its own time (held again {of})" if of else "" for of in (first, second)]
        said = f"back under 1 s within 2 minutes{held[0]}, for 2 more{held[1]}, and it ran on: {back};"
        self.refused(f"12:20:12 9713ms .*{re.escape(said)}")

    def test_one_whose_world_ended_soon_after_did_not_run_on(self):
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"))
        for minutes, back in ((21, "NO"), (23, "NO"), (24, "yes")):  # the four minutes are over at 12:24:12
            with self.subTest(minutes=minutes):
                self.realm.world("12:01", ENDED, minutes=minutes)
                self.hangs(("12:20:12", 9713), f"{self.BACK}{back}", line=f"hang {WORLD} 2026-12-20 12:20:12 9713ms")


class LogTest(HangCase):
    """A log that nobody can go by is no word that nothing hung."""
    def setUp(self):
        super().setUp()
        self.ticks_log = self.realm.logs / "Ticks.log"
        self.first, self.second, *_, self.last = sorted(path.name for path in self.realm.logs.glob("worldserver-*.out"))

    def log_lines(self):
        return self.ticks_log.read_text(encoding="utf-8").splitlines(keepends=True)

    def torn(self, world):
        return f"{re.escape(world)}: whether it hung can't be told: claude-brc's Ticks.log isn't whole at its line "

    def test_one_that_is_gone_refuses(self):
        self.ticks_log.unlink()
        self.refused("claude-brc: whether a world of it hung can't be told from its Ticks.log [(]FileNotFoundError")

    def test_one_that_isn_t_whole_refuses_by_the_world_that_ran_then(self):
        lines = self.log_lines()
        whole = "".join(lines)
        for text, world in ((whole[:-1], self.last), (whole[:-20], self.last), ("".join(lines[:-1]), self.last),
                            (whole + lines[-5][:30], self.last), ("".join(lines[1:]), self.first),
                            ("a word\n" + whole, self.first), ("".join(lines[:5] + lines[7:]), self.second),
                            ("".join(lines[5:10] + lines[:5] + lines[10:]), self.first)):
            with self.subTest(text=text[:30] + text[-30:]):
                self.ticks_log.write_text(text, encoding="utf-8")
                self.refused(self.torn(world))

    def test_one_line_that_is_gone_in_a_world_s_time_refuses_by_its_name(self):
        self.realm.tick("12:20:00", 300)
        lines = self.log_lines()
        lines.remove("2026-12-20 12:20:00 |- Mean: 279ms\n")
        self.ticks_log.write_text("".join(lines), encoding="utf-8")
        self.refused(self.torn(WORLD) + r"\d+, at 2026-12-20 12:20:00")

    def older(self):
        """The log with three entries of another build's world before all of this one's."""
        self.another(OLDER)
        for minute in (10, 12):
            self.realm.tick(DAY - timedelta(hours=9) + timedelta(minutes=minute), 300)
        return self.log_lines()

    def test_a_place_from_before_this_build_s_first_world_is_only_named(self):
        """Or one power cut would stand in the way of every later release."""
        day, lines = "2026-12-19", self.older()
        self.assertIn(f"{day} 15:10:00 |- Mean", lines[7])
        between = f"between {day} 15:03:12 and {day} 15:10:00"
        for change, place in (
                (lines[:7] + lines[8:], f"8, at {day} 15:10:00"),
                (lines[:7] + ["\0\0\0\n"] + lines[8:], f"8, at {day} 15:10:00"),
                (lines[:4] + [lines[4][:30] + lines[5]] + lines[6:], f"5, {between}"),  # cut, and went on in that line
                (lines[:5] + lines[7:], f"6, {between}"),
                (lines[5:10] + lines[:5] + lines[10:], f"6, {between}"),
                (lines[1:], f"1, between its beginning and {day} 15:03:12")):
            with self.subTest(place=place):
                self.ticks_log.write_text("".join(change), encoding="utf-8")
                self.assertIn(f"claude-brc's Ticks.log isn't whole at its line {place}: no world of this build ran "
                              "then\n", self.goes_on())

    def test_a_place_from_after_this_build_s_last_world_is_only_named(self):
        """Another build runs in the realm by then."""
        self.another("20261221_060000-brc-control-77777777")
        for minute in (10, 12):
            self.realm.tick(DAY + timedelta(hours=30, minutes=minute), 300)
        lines = self.log_lines()
        lines.remove("2026-12-21 06:10:00 |- Mean: 279ms\n")
        self.ticks_log.write_text("".join(lines), encoding="utf-8")
        self.assertRegex(self.goes_on(), r"(?m)^claude-brc's Ticks.log isn't whole at its line \d+, at 2026-12-21 "
                                         "06:10:00: no world of this build ran then$")

    def test_one_that_may_reach_into_a_world_s_time_refuses(self):
        lines = self.older()
        self.assertIn("2026-12-19 15:12:00 |- Percentiles", lines[14])
        self.ticks_log.write_text("".join(lines[:14] + ["\0\0\0\n"] + lines[15:]), encoding="utf-8")
        first = lines[15][:19]
        self.assertNotEqual(first[:10], "2026-12-19")
        self.refused(self.torn(self.first) + f"15, between 2026-12-19 15:12:00 and {first}")

    def test_a_long_tick_whose_entry_isn_t_whole_is_asked_all_the_same(self):
        self.realm.tick("12:20:00", 23832)
        lines = self.log_lines()
        lines.remove("2026-12-20 12:20:00 |- Mean: 279ms\n")
        self.ticks_log.write_text("".join(lines), encoding="utf-8")
        self.refused(f"hang: no signed line for {LINE[5:]}")

    def test_two_in_the_same_second_are_fine(self):
        self.ticks_log.write_text("".join(self.log_lines()) + REAL, encoding="utf-8")
        self.goes_on()

    def test_windows_line_ends_are_fine(self):
        self.ticks_log.write_bytes(self.ticks_log.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.goes_on()

    def first_line(self, *tick):
        """The world of the sets has this one in place of its own, and another world a short one."""
        self.realm.ticks = {of for of in self.realm.ticks if f"{of[0]:%H:%M}" not in ("12:03", "12:05", "18:03")}
        self.realm.tick("18:03:12", 119)
        if tick:
            self.realm.tick(*tick)

    def test_a_world_without_its_first_line_needs_a_word(self):
        """It may have been too short to be written down: the shortest real one took 119 ms, and above 100 it is."""
        said = (f"no_tick: no signed line for {WORLD} [(]Ticks.log has no line of it within 2 minutes after it came "
                "up, so nobody can say whether it hung; it was up for 2869 s. The server writes down only what lasts "
                r"more than 100 ms, and the first line of the build's \d+ other worlds in that log says 119 to 541 ms")
        for tick in ((), ("12:05:12", 541)):  # it came up at 12:03:11
            with self.subTest(tick=tick):
                self.approvals = []
                self.first_line(*tick)
                self.refused(said + "; if the guard held it just then, a `holds` line that names the guard's events "
                                    "shows it")
                self.events(("11:00:00", "suspend"), ("11:01:00", "resume"))
                self.assertNotIn("if the guard held it just then", self.refused(said))
                self.approvals.append(f"no_tick {WORLD} nobody was in it, and nothing took long")
                self.goes_on()
        self.approvals = []
        self.first_line("12:05:11", 541)
        self.goes_on()

    def test_a_log_that_begins_after_a_world_came_up_refuses(self):
        self.ticks_log.write_text("".join(self.log_lines()[5:]), encoding="utf-8")
        self.refused(f"{re.escape(self.first)}: whether it hung can't be told: Ticks.log has nothing from before it "
                     "came up, so it may be cut")

    def test_the_guard_may_have_held_it_just_then(self):
        first, = (of for of in self.realm.ticks if f"{of[0]:%H:%M}" == "12:03")
        self.realm.ticks.remove(first)
        self.realm.tick("12:13:13", 600_500)
        self.events(("12:03:12", "suspend"), ("12:13:12", "resume"), kinds=("world",))
        self.assertIn(f"that the guard's hold explains: 2026-12-20 12:13:13 600 s in {WORLD}\n", self.goes_on())

    def test_one_that_never_came_up_has_none(self):
        (self.runs / simple.LATER).mkdir()
        world = self.realm.world("16:01", up=False)
        self.approvals = [f"crash {world.name} {sha(world)} its port was taken"]
        self.goes_on()


if __name__ == "__main__":
    unittest.main()
