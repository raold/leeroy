"""The falls bar's reader (dungeon-clear 0028's and playerbots 0106's gate; PM 2026-12-24 on #795's review): a fall or a
dojo_under counts, a named ledge doesn't, and a run or build the watch didn't prove itself on is no data, never zero."""

import unittest

from leeroy_dojo.realm import falls

START, END = 1798148200000, 1798148677000
PARTY = (123, 178, 201, 202, 203)


def record(instance=3, **changed):
    return dict(instanceId=instance, startedAtMs=START, endedAtMs=END, comp=[{"guid": g} for g in PARTY]) | changed


def watch(player, instance=3, start=START + 3000, end=END - 500, readings=470, gap=1240, blind=2100):
    return (f"dojo_fell_watch instance={instance} map=645 player={player} from_ms={start} to_ms={end} "
            f"readings={readings} gap_ms={gap} blind_ms={blind}")


def fell(tag="dojo_fell", player=123, instance=3, z="-489.10", dead=0, more=""):
    return (f"{tag} instance={instance} map=645 player={player} x=150.40 y=933.70 z={z} from_x=167.40 from_y=934.50 "
            f"from_z=191.00 off_ms=2000 dead={dead} move=follow move_off=flee{more}")


def under(ground="na", z="177.00", **kw):
    return fell("dojo_under", z=z, more=f" ground_z={ground}", **kw)


def whole(instance=3):
    return [watch(p, instance) for p in PARTY]


class ReadTest(unittest.TestCase):
    def no_data(self, lines, *words, rec=None):
        got = falls.read(lines, rec or record())
        self.assertTrue(got.no_data, lines)
        for word in words:
            self.assertIn(word, "; ".join(got.no_data))
        return got

    def test_a_watched_run_without_a_line_has_no_falls(self):
        got = falls.read(whole(), record())
        self.assertEqual((got.counted, got.ledges, got.no_data), ((), (), ()))
        self.assertEqual((got.readings, got.gap_ms, got.blind_ms), (470 * 5, 1240, 2100))

    def test_a_fall_and_an_under_both_count(self):
        got = falls.read([fell(), under(player=178), *whole()], record())
        self.assertEqual([(f.tag, f.player) for f in got.counted], [("dojo_fell", 123), ("dojo_under", 178)])
        self.assertEqual(got.no_data, ())

    def test_real_ground_within_three_yards_names_the_line_and_does_not_count_it(self):
        for ground, counts in (("174.00", False), ("173.99", True), ("177.60", False), ("178.10", True), ("na", True),
                               ("-488.90", True)):
            with self.subTest(ground=ground):
                got = falls.read([under(ground), *whole()], record())
                self.assertEqual((len(got.counted), len(got.ledges)), (1, 0) if counts else (0, 1))

    def test_a_fall_past_thirty_yards_counts_whatever_the_ground(self):
        got = falls.read([under("-489.20", z="-489.10"), fell(), *whole()], record())
        self.assertEqual([f.tag for f in got.counted], ["dojo_fell"])
        self.assertEqual(len(got.ledges), 1)

    def test_another_instance_s_lines_are_another_run_s(self):
        got = falls.read([fell(instance=4), *whole(4), *whole()], record())
        self.assertEqual((got.counted, got.no_data), ((), ()))

    def test_without_the_watch_s_own_line_it_is_no_data(self):
        """No build with it, a debug level, an Update never called, a member never read, a crashed world."""
        self.no_data([], "123", "178", "203", "no dojo_fell_watch line")
        self.no_data(whole()[1:], "player 123: no dojo_fell_watch line")
        self.no_data(whole(4), "no dojo_fell_watch line")

    def test_a_gap_over_the_limit_is_no_data(self):
        self.assertEqual(falls.GAP_MS, 3000)
        self.assertEqual(falls.read([watch(123, gap=3000), *whole()[1:]], record()).no_data, ())
        self.no_data([watch(123, gap=3001), *whole()[1:]], "player 123: 3001 ms between two readings")

    def test_a_watch_that_could_not_tell_is_no_data(self):
        """Swapped axes, no navmesh, a floor never found, everybody carried."""
        self.assertEqual(falls.BLIND_MS, 5000)
        self.assertEqual(falls.read([watch(123, blind=5000), *whole()[1:]], record()).no_data, ())
        self.no_data([watch(123, blind=5001), *whole()[1:]], "player 123: 5001 ms without a floor to judge by")

    def test_the_watch_covers_the_run_from_its_start_to_its_end(self):
        self.assertEqual((falls.START_MS, falls.END_MS), (10000, 3000))
        fine = [watch(123, start=START + 10000, end=END - 3000), *whole()[1:]]
        self.assertEqual(falls.read(fine, record()).no_data, ())
        self.no_data([watch(123, start=START + 10001), *whole()[1:]], "player 123: first read 10001 ms into the run")
        self.no_data([watch(123, end=END - 3001), *whole()[1:]], "player 123: last read 3001 ms before the run's end")

    def test_a_member_who_left_and_came_back_was_not_read_in_between(self):
        two = lambda away: [watch(123, end=START + 60000), watch(123, start=START + 60000 + away), *whole()[1:]]
        self.assertEqual(falls.read(two(3000), record()).no_data, ())
        self.no_data(two(3001), "player 123: 3001 ms between two readings")

    def test_a_malformed_line_is_no_data(self):
        for line in (fell().replace("dead=0", "dead=2"), fell().replace(" off_ms=2000", ""), under("nan"),
                     watch(123).replace("readings=470", "readings=0"), fell() + " z=1.00",
                     "dojo_fell map=645 player=123", "dojo_fell_watch instance=x player=123"):
            with self.subTest(line=line):
                self.no_data([line, *whole()])

    def test_a_record_that_does_not_name_its_run_is_no_data(self):
        for key in ("instanceId", "startedAtMs", "endedAtMs", "comp"):
            with self.subTest(key=key):
                self.no_data(whole(), "record", rec={k: v for k, v in record().items() if k != key})
        self.no_data(whole(), "record", rec=record(comp=[]))
        self.no_data(whole(), "record", rec=record(comp=[{"name": "x"}]))

    def test_a_verdict_carries_ids_and_counts_only(self):
        got = self.no_data([fell().replace("move=follow", "move=follow dead=whisper"), *whole()])
        self.assertNotIn("whisper", "; ".join(got.no_data))


def killat(state, player=123, instance=3, z="-489.10"):
    return f"dojo_killat instance={instance} map=645 player={player} state={state} x=150.40 y=933.70 z={z}"


class ControlTest(unittest.TestCase):
    """Twice per build a bot is killed under Rom'ogg's room: on the ground far below, and 15 yd down where nothing is.
    The watch must say so by both marks, or its silence means nothing."""

    FELL, GROUND = fell(dead=1), under("-489.10", z="-489.10", dead=1)
    HIGH = [killat("strike", player=178, z="176.00"), under("-489.10", player=178, z="176.00", dead=1)]

    def log(self, *fallen, z="-489.10", high=None):
        return [killat("placing", z=z), killat("strike", z=z), *fallen, *(self.HIGH if high is None else high)]

    def test_the_control_proves_a_watch_that_saw_both_members_by_both_marks(self):
        self.assertIsNone(falls.control(self.log(self.GROUND, self.FELL), 3))
        self.assertIsNone(falls.control([*self.HIGH, *self.log(self.FELL, self.GROUND, high=())], 3))
        off = [killat("strike", player=178, z="176.00"), under("na", player=178, z="176.00", dead=1)]
        self.assertIsNone(falls.control(self.log(self.GROUND, self.FELL, high=off), 3))

    def test_a_watch_that_missed_the_fall_is_named(self):
        for name, fallen in {"silent": (), "always on a floor": (), "the dead never told": (fell(dead=0),),
                             "somebody else": (fell(dead=1, player=178),), "elsewhere": (fell(dead=1, z="150.00"),),
                             "another run": (fell(dead=1, instance=4),),
                             "only the second mark": ()}.items():
            with self.subTest(name):
                self.assertEqual(falls.control(self.log(self.GROUND, *fallen), 3),
                                 "no dojo_fell line of the killed member there")

    def test_the_second_mark_names_the_ground_it_lies_on(self):
        for name, fallen in {"silent": (), "alive": (under("-489.10", z="-489.10"),),
                             "no ground": (under("na", z="-489.10", dead=1),),
                             "another ground": (under("-450.00", z="-489.10", dead=1),),
                             "somebody else": (under("-489.10", z="-489.10", dead=1, player=178),)}.items():
            with self.subTest(name):
                self.assertEqual(falls.control(self.log(self.FELL, *fallen), 3),
                                 "no dojo_under line of the killed member with the ground there")

    def test_the_second_mark_counts_where_nothing_is_under_the_member(self):
        """A height that always answers "right under the feet" would turn every dojo_under line into a ledge."""
        struck = killat("strike", player=178, z="176.00")
        self.assertEqual(falls.control(self.log(self.GROUND, self.FELL, high=()), 3),
                         "no member was killed 15 yd under the room")
        for name, line in {"silent": (), "a ledge": (under("176.00", player=178, z="176.00", dead=1),),
                           "alive": (under("-489.10", player=178, z="176.00"),),
                           "elsewhere": (under("-489.10", player=178, z="120.00", dead=1),)}.items():
            with self.subTest(name):
                self.assertEqual(falls.control(self.log(self.GROUND, self.FELL, high=[struck, *line]), 3),
                                 "no counted dojo_under line of the member killed 15 yd under the room")

    def test_all_that_is_missing_is_named(self):
        self.assertEqual(falls.control(self.log(high=()), 3),
                         "no dojo_fell line of the killed member there; no dojo_under line of the killed member with "
                         "the ground there; no member was killed 15 yd under the room")

    def test_the_lines_come_after_the_kill(self):
        self.assertIsNotNone(falls.control([self.GROUND, self.FELL, *self.log()], 3))
        self.assertIsNotNone(falls.control([*self.HIGH[::-1], *self.log(self.GROUND, self.FELL, high=())], 3))

    def test_a_kill_that_never_was_or_was_elsewhere_proves_nothing(self):
        there = "no member was killed at the control's spot"
        self.assertEqual(falls.control([self.GROUND, self.FELL, *self.HIGH], 3), there)
        self.assertEqual(falls.control([killat("placing"), killat("failed"), self.GROUND, self.FELL, *self.HIGH], 3),
                         there)
        self.assertEqual(falls.control(self.log(fell(dead=1, z="191.00"), z="191.00"), 3), there)
        self.assertIsNotNone(falls.control([killat("strike").replace("x=150.40", "x="), self.GROUND, self.FELL,
                                            *self.HIGH], 3))


class BarTest(unittest.TestCase):
    def bar(self, *readings, control=None, size=None):
        gate = falls.bar(readings, len(readings) if size is None else size, control)
        return gate.verdict, gate.detail

    def setUp(self):
        self.clean = falls.read(whole(), record())
        self.fallen = falls.read([fell(), *whole()], record())
        self.unread = falls.read([], record())

    def test_zero_falls_in_watched_runs_of_a_proven_build_pass(self):
        verdict, detail = self.bar(self.clean, self.clean)
        self.assertEqual(verdict, "pass")
        self.assertIn("0 falls in 2 runs", detail)

    def test_a_fall_fails_whatever_else_is_unread(self):
        for readings, control in (((self.clean, self.fallen), None), ((self.fallen, self.unread), None),
                                  ((self.fallen,), "no dojo_fell line of the killed member there")):
            verdict, detail = self.bar(*readings, control=control)
            self.assertEqual(verdict, "fail")
            self.assertIn("run 2: dojo_fell player 123" if readings[0] is self.clean else "run 1: dojo_fell player 123",
                          detail)

    def test_an_unwatched_run_an_unproven_build_and_no_run_are_no_data(self):
        self.assertEqual(self.bar(self.clean, self.unread)[0], "no data")
        self.assertEqual(self.bar(self.clean, control="no member was killed at the control's spot")[0], "no data")
        self.assertEqual(self.bar()[0], "no data")

    def test_the_bar_knows_how_many_runs_it_should_have(self):
        """One clean run in place of twelve passed (#795, N-4)."""
        for size in (12, 0):
            verdict, detail = self.bar(self.clean, size=size)
            self.assertEqual(verdict, "no data")
            self.assertIn(f"1 of {size} runs", detail)
        self.assertEqual(self.bar(self.fallen, size=12)[0], "fail")

    def test_a_ledge_is_named_beside_a_pass(self):
        ledge = falls.read([under("175.20"), *whole()], record())
        verdict, detail = self.bar(ledge)
        self.assertEqual(verdict, "pass")
        self.assertIn("run 1: ledge player 123 at 150.4 933.7 177.0, ground 175.2", detail)


if __name__ == "__main__":
    unittest.main()
