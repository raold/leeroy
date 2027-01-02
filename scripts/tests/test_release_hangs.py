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
LINE = f"hang {WORLD} 2026-12-20 12:20:00 23832ms"


class HangCase(simple.SimpleCase):
    def events(self, *said, realm="claude-brc", kinds=("db", "world"), signed=True):
        """The guard's own file, with these events, each at its "hh:mm:ss", and the line that names it."""
        path = self.data / "events.jsonl"
        path.write_text("".join(json.dumps(dict(
            t=(DAY + timedelta(hours=int(at[:2]), minutes=int(at[3:5]), seconds=float(at[6:]))).timestamp(), at=at,
            event=what, reason="a game", n=len(kinds), procs=[dict(pid=n, instance=realm, kind=kind, name="a.exe")
                                                              for n, kind in enumerate(kinds)])) + "\n"
            for at, what in said), encoding="utf-8")
        if signed:
            self.approvals = [*(line for line in self.approvals if not line.startswith("holds ")),
                              f"holds {path} {sha(path)}"]
        return path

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
        self.sessions("20261219_150000-brc-control-77777777", source=dict(
            self.source, revisions=dict(self.source["revisions"], source="c" * 40)))
        self.realm.tick(DAY - timedelta(hours=8, minutes=50), 23832)
        self.goes_on()


class HoldTest(HangCase):
    HELD = ("12:10:00", "suspend"), ("12:20:00", "resume")

    def test_one_that_a_hold_covers_is_none(self):
        self.events(*self.HELD)
        self.realm.tick("12:20:00", 600_000)
        self.assertIn("ticks above 5 s that the guard's hold explains: 2026-12-20 12:20:00 600 s\n", self.goes_on())

    def test_five_seconds_of_its_own_are_left_to_it(self):
        self.events(*self.HELD)
        self.realm.tick("12:20:02", 605_000)  # three before the hold and two after it
        self.goes_on()
        self.hangs(("12:20:02", 606_000), "a tick of 606.0 s, 6 s of them its own and the rest held by the guard",
                   line=f"hang {WORLD} 2026-12-20 12:20:02 606000ms")

    def test_a_hold_that_only_overlaps_explains_no_longer_one(self):
        self.events(("12:10:00", "suspend"), ("12:10:30", "resume"))
        self.hangs(("12:20:00", 600_000), "570 s of them its own", line=f"hang {WORLD} 2026-12-20 12:20:00 600000ms")

    def test_it_has_to_have_held_this_world(self):
        long = f"hang {WORLD} 2026-12-20 12:20:00 600000ms"
        for more in (dict(kinds=("db", "runner")), dict(realm="claude-other"), dict(signed=False)):
            with self.subTest(more=more):
                self.approvals = []
                self.events(*self.HELD, **more)
                why = self.hangs(("12:20:00", 600_000), "a tick of 600.0 s;", line=long)
                self.assertEqual("nobody can say here whether it held the world" in why, more == dict(signed=False))

    def test_it_ends_with_the_first_event_that_may_have_ended_it(self):
        for what in ("died", "resume-to-stop", "suspend", "something new"):
            with self.subTest(what=what):
                self.events(("12:10:00", "suspend"), ("12:11:00", what), ("12:20:00", "resume"))
                self.hangs(("12:20:00", 600_000), "540 s of them its own",
                           line=f"hang {WORLD} 2026-12-20 12:20:00 600000ms")
        self.events(("12:10:00", "suspend"))  # and nobody knows when it ended
        self.hangs(("12:20:00", 600_000), "a tick of 600.0 s;", line=f"hang {WORLD} 2026-12-20 12:20:00 600000ms")

    def test_what_the_guard_notes_during_a_hold_ends_none(self):
        self.events(("12:10:00", "suspend"), ("12:10:01", "suspend-late"), ("12:12:00", "adopt"),
                    ("12:13:00", "void-not-written"), ("12:14:00", "nothing-open"), ("12:15:00", "not-resumed"),
                    ("12:16:00", "still-suspended"), ("12:20:00", "resume"))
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
        self.assertIn("The last two nobody can read here: that the hold itself is the cause was shown, with the code "
                      "that is busy then, and the owner has read how long and how often", why)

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
        for begun, tick in (("12:10:00", "12:21:11"), ("12:10:01", "12:20:12")):
            with self.subTest(begun=begun):
                self.events((begun, "suspend"), ("12:20:00", "resume"))
                self.hangs((tick, 10_000), f"{self.SOON}NO; {self.BACK}yes",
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
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"), ("12:21:12", "suspend"), ("12:31:12", "resume"))
        self.realm.tick("12:31:13", 661_000 - 60_000)  # the hold, and a second of its own
        self.realm.tick("12:31:20", 4000)
        self.refuse_beside("yes")
        self.realm.tick("12:32:14", 4000)  # two minutes of its own are over at 12:32:12
        self.refuse_beside("NO")

    def refuse_beside(self, back):
        self.realm.tick("12:20:12", 9713)
        self.refused(rf"12:20:12 9713ms .*{re.escape(self.BACK)}{back}")

    def test_one_whose_world_ended_soon_after_did_not_run_on(self):
        self.events(("12:10:00", "suspend"), ("12:20:00", "resume"))
        for minutes, back in ((21, "NO"), (23, "NO"), (24, "yes")):  # the four minutes are over at 12:24:12
            with self.subTest(minutes=minutes):
                self.realm.world("12:01", ENDED, minutes=minutes)
                self.hangs(("12:20:12", 9713), f"{self.BACK}{back}", line=f"hang {WORLD} 2026-12-20 12:20:12 9713ms")


class LogTest(HangCase):
    """A log that nobody can go by is no word that nothing hung."""
    BLIND = "claude-brc: whether a world of it hung can't be told from its Ticks.log "

    def test_one_that_is_gone_or_not_whole_refuses(self):
        log = self.realm.logs / "Ticks.log"
        whole = log.read_text(encoding="utf-8")
        lines = whole.splitlines(keepends=True)
        for text in (None, whole[:-1], whole[:-20], "".join(lines[:-1]), "".join(lines[1:]),
                     "".join(lines[:5] + lines[7:]), "".join(lines[5:10] + lines[:5] + lines[10:]), "a word\n" + whole,
                     whole + lines[-5][:30]):
            with self.subTest(text=text and text[-30:]):
                log.unlink(missing_ok=True)
                if text is not None:
                    log.write_text(text, encoding="utf-8")
                self.refused(re.escape(self.BLIND))

    def test_windows_line_ends_are_fine(self):
        log = self.realm.logs / "Ticks.log"
        log.write_bytes(log.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.goes_on()

    def test_a_world_without_its_first_line_refuses(self):
        blind = f"{WORLD}: whether it hung can't be told: Ticks.log has no line of it within 2 minutes after it came up"
        first, = (of for of in self.realm.ticks if f"{of[0]:%H:%M}" == "12:03")
        self.realm.ticks.remove(first)
        self.realm.tick("12:05:12", 541)  # it came up at 12:03:11
        self.refused(re.escape(blind))
        self.realm.ticks = {of for of in self.realm.ticks if f"{of[0]:%H:%M}" != "12:05"}
        self.realm.tick("12:05:11", 541)
        self.goes_on()

    def test_the_guard_may_have_held_it_just_then(self):
        first, = (of for of in self.realm.ticks if f"{of[0]:%H:%M}" == "12:03")
        self.realm.ticks.remove(first)
        self.realm.tick("12:13:13", 600_500)
        self.events(("12:03:12", "suspend"), ("12:13:12", "resume"), kinds=("world",))
        self.assertIn("that the guard's hold explains: 2026-12-20 12:13:13 600 s", self.goes_on())

    def test_one_that_never_came_up_has_none(self):
        (self.runs / simple.LATER).mkdir()
        world = self.realm.world("16:01", up=False)
        self.approvals = [f"crash {world.name} {sha(world)} its port was taken"]
        self.goes_on()


if __name__ == "__main__":
    unittest.main()
