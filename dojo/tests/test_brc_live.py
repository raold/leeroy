"""`realm brc-live`: the readings between Blackrock Caverns' sets and its release. Its rules are tested on lines alone,
its session on the diagnosis' fake realm (test_brc_diag) with a lab of its own. No server, database or model runs."""

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_brc_diag as diag
from leeroy_dojo.realm import brc, brc_live, brc_rounds, cli, mysql, sets
from leeroy_dojo.realm.layout import LayoutError
from test_brc_diag import joined, made, party, pull_lines, state_line
from test_realm import running_worlds

BOTS = {"Aa": 1001, "Bb": 1002, "Dd": 1004, "Ee": 1005}  # Cc, 1003, is the character without a bot's AI
LIKE_LIVE = {"worldserver.conf": "MaxPlayerLevel = 90\nMapUpdate.Threads = 4\n",
             "modules/playerbots.conf": 'Playerbots.BotCheats = "food,taxi,raid"\nPlayerbots.AutoGearQualityLimit = 4\n'
                                        "Playerbots.AutoGreaterBlessings = 1\nPlayerbots.LowMana = 15\n",
             "modules/mod_dungeon_clear.conf": "DungeonClear.RestManaPct = 0\nDungeonClear.RestHealthPct = 0\n"
                                               "DungeonClear.SmartRest = 1\n",
             "modules/mod_leeroy.conf": "Leeroy.Enable = 1\nLeeroy.HumanGuid = 5000\nLeeroy.GuildId = 7\n"}
AWARE = [f"hazard_avoid_on guid={guid}" for guid in BOTS.values()]
QUIET = "hazards_minute aware=4 zones=3 spot_members=0 detour_members=1 exit_members=0 escape_members=0 " \
        "interrupt_members=0 wake_members=0 offline=0"
MOVED = QUIET.replace("exit_members=0", "exit_members=1")
# A healer that got up after the wipe at Rom'ogg and died again, outside every boss's pull (set run 20261224_085851).
ON_THE_TRASH = ("dojo_brc_death instance=9 pull=0 boss=none at_ms=-1 player=210 role=h killer=39982 blow=melee "
                "blow_dmg=3741 overkill=853 taken5=39982/melee=3741 heal5=0 alive=0")
# The zealots field of the lab's first real pull (seed 71, 2026-12-31): the two that she has on normal.
ZEALOTS = ("zealots=17379391805648273621/50284/100.00/585.03/982.90/11;"
           "17379391805648273622/50284/100.00/561.96/983.02/11")
# dungeon-clear's answers to a lab command while its test driver isn't there yet (DcTestDriver.cpp). The first three
# pass by themselves; the last one ends the same way and stays for good.
CREATED = "created the test driver character 'Dojodriver' \u2014 it is logging in \u2014 retry in a few seconds"
WRITTEN = ("test driver 'Dojodriver' was just created and is still being written to the database \u2014 retry in a few "
           "seconds")
LOGGING_IN = "test driver 'Dojodriver' is logging in \ufffd retry in a few seconds"
STANDING = ("created the test driver account 'DOJODRIVER' but cannot read it back \u2014 test driver character "
            "'Dojodriver' not found \u2014 create it on a dedicated bot account and set "
            "DungeonClear.TestRun.DriverCharacter \u2014 retry in a few seconds")


def healer(value, alive=True):
    """A state line's members, the healer with this much mana."""
    return party(m2=f"{100 if alive else 0:.2f}/{value if isinstance(value, str) else format(value, '.2f')}/20.00")


def her_pull(i=7, result="kill", mech=None, zealots=ZEALOTS, **end):
    """Corla's pull as a try from her later start logs it: the stage line, her zealots in each state, the counts."""
    lines = [f"{line} {zealots}" if "dojo_brc_state" in line else line
             for line in pull_lines("corla", i, result, **end)]
    return [made(diag.STAGE, instance=i, **{"from": "brc-corla"}), *lines, made(diag.MECH, instance=i, **(mech or {}))]


class TableTest(unittest.TestCase):
    def test_the_seeds_are_the_registered_ones_and_nobody_else_s(self):
        self.assertEqual({name: (r.overlay, r.seeds) for name, r in brc_live.READINGS.items()},
                         {"corla-human": ("dungeon-gate-lab", (61, 62, 63, 64, 65)),
                          "like-live": ("like-live", (66, 67, 68)),
                          "clash": ("like-live", (69, 70))})
        mine = {seed for r in brc_live.READINGS.values() for seed in r.seeds}
        self.assertFalse(mine & {seed for part in brc_rounds.ROUNDS for seed in part.seeds})
        self.assertFalse(mine & {seed for spec in sets.BRC.specs for seed in spec.seeds()})

    def test_each_lab_scenario_is_there_and_none_waits_longer_than_the_runner(self):
        for reading in brc_live.READINGS.values():
            if reading.scenario:
                path = brc_live.LAB / "scenarios" / f"{reading.scenario}.json"
                self.assertLess(json.loads(path.read_text(encoding="utf-8"))["goal"]["timeoutS"], reading.limit_s)


class CorlaTest(unittest.TestCase):
    def read(self, *lines):
        return brc_live.corla(list(lines), list(lines))

    def test_her_first_pull_says_how_the_try_ended(self):
        for result, want in (("kill", "won"), ("wipe", "lost"), ("reset", "lost"), ("lost", "lost"), ("unknown", None)):
            with self.subTest(result=result):
                self.assertEqual(self.read(*her_pull(result=result))["came_to"], want)
        self.assertEqual(self.read(*her_pull(result="wipe"), *pull_lines("corla", 7, "kill", number=2))["came_to"],
                         "lost")

    def test_without_a_readable_first_pull_nobody_can_tell(self):
        lines = pull_lines("corla", 7)
        for name, kept in (("none", []), ("no end line", lines[:-1]),
                           ("garbled", [*lines[:-1], made(lines[-1], ms="x")]),
                           ("another boss", pull_lines("karsh", 7)),
                           ("the second alone", pull_lines("corla", 7, number=2))):
            with self.subTest(name):
                self.assertIsNone(self.read(*kept)["came_to"])

    def test_it_shows_the_length_and_what_became_of_the_zealots(self):
        found = self.read(*her_pull(ms=95000))
        self.assertEqual((found["ms"], found["evolved"], found["unbeamed_s"], found["look"]), (95000, 2, 9, []))

    def test_a_win_that_the_diagnosis_would_ask_a_person_about_is_none_yet_and_a_loss_stays_one(self):
        """Review of #881, I6, and the PM's ruling: only wins wait for a person."""
        def torn(lines):
            return [made(line, ms="x") if n == 6 else line for n, line in enumerate(lines)]
        for name, words, change in (
                ("nobody planned for her beams", "no bot planned",
                 lambda r: her_pull(result=r, mech=dict(beam_plans=0))),
                ("no counts", "beams", lambda r: her_pull(result=r)[:-1]),
                ("no stage line", "stage", lambda r: her_pull(result=r)[1:]),
                ("another start's", "stage", lambda r: [made(diag.STAGE, instance=7), *her_pull(result=r)[1:]]),
                ("a gap", "no state line for 20 s", lambda r: [*her_pull(result=r)[:5], *her_pull(result=r)[8:]]),
                ("a torn state line", "unreadable", lambda r: torn(her_pull(result=r))),
                ("no zealots", "zealot", lambda r: her_pull(result=r, zealots="zealots=none")),
                ("one zealot", "zealot", lambda r: her_pull(result=r, zealots=ZEALOTS.split(";")[0]))):
            with self.subTest(name):
                win, loss = self.read(*change("kill")), self.read(*change("wipe"))
                self.assertEqual((win["came_to"], win["result"]), (None, "kill"))
                self.assertRegex("; ".join(win["look"]), words)
                self.assertEqual((loss["came_to"], loss["look"]), ("lost", []))
        for alive in (0, "na"):
            with self.subTest(alive=alive):
                win = self.read(*her_pull(alive=alive))
                self.assertIsNone(win["came_to"])
                self.assertRegex("; ".join(win["look"]), "alive")

    def test_a_death_on_the_trash_before_or_after_her_leaves_a_win_one(self):
        """Second review of #881, I7."""
        stray = made(ON_THE_TRASH, instance=7)
        for name, lines in (("before", [stray, *her_pull()]), ("after", [*her_pull(), stray])):
            with self.subTest(name):
                found = self.read(*lines)
                self.assertEqual((found["came_to"], found["look"]), ("won", []))

    def test_a_flame_caller_disturbs_a_loss_and_leaves_a_win_one(self):
        """By the diagnosis' own list and function (PM on M2)."""
        def pull(result, *trash):
            lines = her_pull(result=result)
            return self.read(*lines[:3], *trash, *lines[3:])
        for spawn in (5400017, 5400018):
            caller = joined("corla", spawn, 39708, instance=7)
            with self.subTest(spawn=spawn):
                self.assertEqual([pull(r, caller)["came_to"] for r in ("kill", "wipe", "reset")],
                                 ["won", "disturbed", "disturbed"])
                self.assertEqual([m["spawn"] for m in pull("wipe", caller)["named"]], [spawn])
        for name, line, doubt in (("another mob", joined("corla", 5400050, 39978, instance=7), None),
                                  ("a torn line", joined("corla", 5400017, 39708, instance=7)[:-20], "unreadable")):
            with self.subTest(name):
                found = pull("wipe", line)
                self.assertEqual((found["came_to"], found["named"]), ("lost", []))
                self.assertRegex(str(found["doubt"]), str(doubt))

    def test_three_losses_hold_the_release_and_open_ones_leave_it_undecided(self):
        waits, on = brc_live.WAITS, brc_live.GOES_ON
        for text, want in (("lll", waits), ("lllww", waits), ("wwwll", on), ("wwwww", on), ("www", on), ("wwllo", None),
                           ("wwwlo", on), ("ll", None), ("", None), ("ooo", None)):
            with self.subTest(text=text):
                self.assertEqual(brc_live.corla_answer([dict(w="won", l="lost", o=None)[c] for c in text]), want)

    def test_a_disturbed_loss_counts_neither_way_and_two_disturbed_tries_are_the_pm_s(self):
        waits, on, pm = brc_live.WAITS, brc_live.GOES_ON, brc_live.TO_PM
        for text, disturbed, want in (("dllww", 1, on), ("dll", 1, None), ("dlll", 1, waits), ("ddwww", 2, pm),
                                      ("dwwww", 2, pm),
                                      ("wwwww", 2, pm), ("ddlll", 2, waits), ("dd", 2, pm), ("wwwww", 1, on)):
            with self.subTest(text=text, disturbed=disturbed):
                came_to = [dict(w="won", l="lost", d="disturbed")[c] for c in text]
                self.assertEqual(brc_live.corla_answer(came_to, disturbed), want)


class ManaTest(unittest.TestCase):
    def pull(self, result="wipe", engage=80, lowest=40, death=45000, alive=True, until=45000, late=None, number=1,
             boss="romogg"):
        """A pull of 90 s: the healer's mana every 5 s up to `until`, unreadable then, `late` after the first death."""
        lines = [state_line(boss, ms, "tick" if ms else "engage", number=number,
                            m=healer(lowest if ms else engage, alive))
                 for ms in range(0, until + 1, 5000)]
        lines += [state_line(boss, ms, number=number, m=healer("na" if late is None else late))
                  for ms in range(max(until, death) + 5000, 90000, 5000)]
        return [*lines, made(diag.DEATH, instance=77, pull=number, boss=boss, at_ms=death),
                pull_lines(boss, 77, result, number=number)[-1]]

    def read(self, low=15, **pull):
        [found] = brc_live.mana(self.pull(**pull), low)
        return found

    def test_it_reads_the_healer_at_the_engage_and_the_lowest_before_the_first_death(self):
        found = self.read(engage=80, lowest=40, late=3)
        self.assertEqual((found["boss"], found["engage"], found["lowest"], found["short"]), ("romogg", 80, 40, False))

    def test_a_loss_is_one_through_mana_where_it_fell_below_what_the_bots_call_low(self):
        """A start below the judged 65 % is only shown: on 2026-12-24 a healer began at 64.02 %, never fell below
        61.55 % and lost."""
        for engage, lowest, short in ((64.02, 61.55, False), (80, 14.9, True), (80, 15, False), (14, 14, True)):
            with self.subTest(engage=engage, lowest=lowest):
                self.assertEqual(self.read(engage=engage, lowest=lowest)["short"], short)
                self.assertFalse(self.read(result="kill", engage=engage, lowest=lowest)["short"])
        self.assertEqual([self.read(lowest=14, low=low)["short"] for low in (10, 20)], [False, True])

    def test_the_start_is_the_line_that_says_so_however_late_it_came(self):
        """At Rom'ogg it came 153 to 981 ms into the pull (the diagnosis of 2026-12-24)."""
        tail = pull_lines("romogg", 77, "wipe")[-1]
        [found] = brc_live.mana([state_line("romogg", 981, "engage", m=healer(64.02)), tail], 15)
        self.assertEqual((found["engage"], found["lowest"]), (64.02, 64.02))
        [found] = brc_live.mana([state_line("romogg", 0, "tick", m=healer(64.02)), tail], 15)
        self.assertEqual((found["engage"], found["lowest"]), (None, 64.02))

    def test_a_dead_healer_s_mana_is_no_reading_and_no_reading_is_not_enough_mana(self):
        found = self.read(alive=False)
        self.assertEqual((found["engage"], found["lowest"], found["short"]), (None, None, None))

    def test_mana_that_stops_being_readable_is_not_known_and_never_held(self):
        """Review of #881, I5: the last reading has to be within the diagnosis' 15 s of the first death."""
        for until, short in ((45000, False), (30000, False), (25000, None), (20000, None), (0, None)):
            with self.subTest(until=until):
                found = self.read(until=until)
                self.assertEqual(found["short"], short)
                self.assertEqual(bool(found["unread"]), short is None)
        # a wipe has a first death somewhere, also where the mana can be read to the end
        without = [line for line in self.pull(late=50) if "dojo_brc_death" not in line]
        self.assertIsNone(brc_live.mana(without, 15)[0]["short"])
        self.assertIsNone(self.read(result="unknown")["short"])

    def test_a_reading_below_the_threshold_counts_whatever_else_is_lost(self):
        self.assertTrue(self.read(lowest=3, until=5000)["short"])
        torn = self.pull(lowest=3)
        torn[4] = made(torn[4], ms="x")
        self.assertTrue(brc_live.mana(torn, 15)[0]["short"])

    def test_a_reading_that_may_be_from_after_the_first_death_doesn_t_count(self):
        torn = self.pull(lowest=3, death=2000)
        torn[-2] = made(torn[-2], at_ms="x")
        [found] = brc_live.mana(torn, 15)
        self.assertIsNone(found["short"])

    def test_a_torn_line_costs_its_own_pull_alone(self):
        short = self.pull(lowest=3, boss="corla")
        for name, change in (("a state line", lambda line: made(line, ms="x")),
                             ("no pull number", lambda line: line.replace(" pull=1", "")),
                             ("a boss's name cut", lambda line: line.replace("boss=romogg", "boss=rom"))):
            with self.subTest(name):
                torn = self.pull()
                torn[4] = change(torn[4])
                self.assertEqual([(p["boss"], p["short"]) for p in brc_live.mana([*torn, *short], 15)],
                                 [("romogg", None), ("corla", True)])

    def test_a_death_on_the_trash_is_no_line_of_a_boss_s_pull(self):
        """Second review of #881, I7: it hid a loss through mana, and one of those is enough."""
        stray, lost, held = made(ON_THE_TRASH, instance=77), self.pull(lowest=3), self.pull()
        for name, around in (("before", lambda pull: [stray, *pull]), ("after", lambda pull: [*pull, stray])):
            with self.subTest(name):
                [found] = brc_live.mana(around(lost), 15)
                self.assertEqual((found["short"], found["unread"]), (True, None))
                [found] = brc_live.mana(around(held), 15)
                self.assertEqual((found["short"], found["unread"]), (False, None))
        self.assertEqual(brc_live.mana([stray], 15), [])
        for name, odd in (("cut", stray[:stray.index(" role=")]), ("a boss without a pull", made(stray, boss="corla")),
                          ("a pull without a boss", made(stray, pull=1))):
            with self.subTest(name):  # nobody knows whose it was
                [found] = brc_live.mana([odd, *held], 15)
                self.assertIsNone(found["short"])

    def test_a_hole_in_the_mana_before_the_first_death_is_not_known(self):
        """PM, 2026-12-31 (M8), before any data: more than the diagnosis' 15 s without a reading, wherever it is."""
        for gone, held in ((range(2, 4), True), (range(2, 5), False), (range(3), True), (range(4), False)):
            for name, without_ in (("no line", lambda n, line: []),
                                   ("no mana", lambda n, line: [state_line("romogg", 5000 * n, m=healer("na"))])):
                for lowest in (40, 3):
                    with self.subTest(gone=gone, name=name, lowest=lowest):
                        lines = [told for n, line in enumerate(self.pull(lowest=lowest))
                                 for told in (without_(n, line) if n in gone else [line])]
                        [found] = brc_live.mana(lines, 15)
                        self.assertEqual(found["short"], True if lowest == 3 else False if held else None)
                        self.assertEqual(bool(found["unread"]), lowest == 40 and not held)

    def test_a_pull_that_no_line_tells_of_is_named_by_the_gap_in_the_numbers(self):
        """Second review of #881, M10."""
        for numbers, lost in (((2,), [1]), ((1, 3), [2]), ((4,), [1, 2, 3]), ((1, 2), [])):
            with self.subTest(numbers=numbers):
                found = brc_live.mana([line for n in numbers for line in self.pull(number=n)], 15)
                self.assertEqual({p["pull"]: p["short"] for p in found},
                                 {**dict.fromkeys(numbers, False), **dict.fromkeys(lost)})
                self.assertEqual({p["unread"] for p in found if p["pull"] in lost}, {"no line of it is left"} if lost
                                 else set())

    def test_a_pull_that_only_its_state_lines_tell_of_is_named(self):
        found = brc_live.mana(self.pull(lowest=3)[:-1], 15)
        self.assertEqual([(p["boss"], p["pull"], p["result"], p["lowest"], p["short"]) for p in found],
                         [("romogg", 1, None, 3, None)])
        self.assertRegex(found[0]["unread"], "end line")


class ManaAnswerTest(unittest.TestCase):
    """PM, 2026-12-30: one such pull is enough, and one that nobody can read is named and counts neither way."""

    def answer(self, *shorts, left=(), why=None, proven=True):
        pulls = [dict(boss="corla", pull=n, short=short) for n, short in enumerate(shorts, 1)]
        return brc_live._answer(brc_live.READINGS["like-live"], [dict(seed=66, why=why, proven=proven, pulls=pulls)],
                                list(left))

    def test_one_pull_is_enough_and_gives_live_the_judged_rest_settings(self):
        for left, why in (((), None), ((67, 68), None), ((), "stopped at the runner's own limit")):
            said = self.answer(False, True, None, left=left, why=why)
            self.assertIn(brc_live.SHORT_OF_MANA, said)
            self.assertIn("seed 66 corla pull 2", said)
            self.assertIn("live gets the judged rest settings", said)

    def test_a_run_without_a_record_that_proves_its_settings_gives_no_answer(self):
        """Codex on #881 and the PM's ruling, 2026-12-31: a group that rested otherwise says nothing of live."""
        for left in ((), (67, 68)):
            self.assertIsNone(self.answer(False, True, left=left, why="cut off", proven=False))

    def test_only_its_losses_of_mana_are_named_beside_the_answer(self):
        reading = brc_live.READINGS["like-live"]
        pulls = [dict(boss="corla", pull=n, short=short) for n, short in enumerate((False, None, True), 1)]
        self.assertEqual(brc_live._aside(reading, [dict(proven=False, pulls=pulls)]),
                         f"also 1 {brc_live.SHORT_OF_MANA} in runs without proof, for the PM")
        self.assertIsNone(brc_live._aside(reading, [dict(proven=True, pulls=pulls)]))
        self.assertIsNone(brc_live._aside(reading, [dict(proven=False, pulls=pulls[:2])]))

    def test_a_pull_nobody_can_read_is_named_and_counts_neither_way(self):
        self.assertEqual(self.answer(False, False), brc_live.MANA_HELD + " at Corla")
        said = self.answer(False, None)
        self.assertTrue(said.startswith(brc_live.MANA_HELD), said)
        self.assertIn("not known for seed 66 corla pull 2", said)

    def test_there_is_no_answer_while_a_seed_is_left_or_a_run_says_nothing(self):
        self.assertIsNone(self.answer(False, left=(68,)))
        self.assertIsNone(self.answer(False, why="the server went down or hung under it"))

    def test_without_a_pull_that_can_be_read_nothing_held(self):
        """Review of #881, I3."""
        self.assertIsNone(self.answer())
        self.assertIsNone(self.answer(None, None))


class CoverageTest(unittest.TestCase):
    """Review of #881, I3, and the PM's ruling: an answer holds for the bosses that were read alone, and the report's
    first line names them and those that nobody met."""

    def test_the_bosses_are_sorted_by_what_the_runs_read_of_them(self):
        pulls = [dict(boss="romogg", pull=1, short=False), dict(boss="corla", pull=1, short=None)]
        more = [dict(boss="romogg", pull=1, short=None), dict(boss="karsh", pull=1, short=True)]
        runs = [dict(proven=True, pulls=pulls), dict(proven=True, pulls=more),
                dict(proven=False, pulls=[dict(boss="beauty", pull=1, short=False)])]
        self.assertEqual(brc_live.bosses(brc_live.READINGS["like-live"], runs),
                         dict(read=["romogg", "karsh"], unread=["corla", "beauty"], never=["obsidius"]))

    def test_a_clash_pull_counts_where_the_rules_of_all_four_bots_were_on(self):
        reading, on = brc_live.READINGS["clash"], dict(boss="romogg", pull=1, off=[], cut=None)
        found = brc_live.bosses(reading, [dict(proven=True, pulls=[on, dict(on, boss="corla", off=[1002]),
                                                                   dict(on, boss="beauty", cut="x")]),
                                          dict(proven=False, pulls=[dict(on, boss="karsh")])])
        self.assertEqual(found, dict(read=["romogg"], unread=["corla", "karsh", "beauty"], never=["obsidius"]))

    def test_the_clash_answer_names_the_bosses_it_holds_for(self):
        reading, on = brc_live.READINGS["clash"], dict(boss="romogg", pull=1, off=[], cut=None)
        run = dict(seed=69, proven=True, pulls=[on, dict(on, boss="corla")], found=[], why=None)
        self.assertEqual(brc_live._answer(reading, [run, run], []), brc_live.NO_CLASH + " at Rom'ogg and Corla")
        self.assertIsNone(brc_live._answer(reading, [run, dict(run, pulls=[], why="no boss pull that can be read")],
                                           []))
        for lost in (dict(off=[1002]), dict(cut="x")):
            self.assertIsNone(brc_live._answer(reading, [dict(run, pulls=[dict(on, **lost)])], []))

    def test_the_clash_answer_names_the_pulls_that_are_no_reading(self):
        """Second review of #881, M9."""
        reading, on = brc_live.READINGS["clash"], dict(boss="romogg", pull=1, off=[], cut=None)
        for lost in (dict(off=[1002]), dict(cut="x")):
            for found, words in (([], brc_live.NO_CLASH + " at Rom'ogg"), ([dict()], "1 " + brc_live.CLASH)):
                run = dict(seed=69, proven=True, pulls=[on, dict(on, boss="corla", pull=2, **lost)], found=found,
                           why=None)
                with self.subTest(lost=lost, words=words):
                    self.assertEqual(brc_live._answer(reading, [run], []),
                                     words + " (not known for seed 69 corla pull 2, for the PM)")


class NoRecordTest(unittest.TestCase):
    """A try that was cut off has no record to name its instance, and its lines still count."""

    def read(self, name, server, dc=(), **entry):
        with tempfile.TemporaryDirectory() as folder:
            for log, lines in (("Server.log", server), ("DungeonClear.log", dc)):
                (Path(folder) / log).write_bytes("".join(f"{line}\n" for line in lines).encode())
            older = set()
            base = dict(seed=1, plan="p", session="s1", cut=True, person="Cc", hidden=0, names=[])
            return [brc_live._try(brc_live.READINGS[name], Path(folder), dict(low_mana=15), dict(base, **entry), older)
                    for _ in range(2)]

    def test_a_plan_s_is_in_dungeon_clear_s_log(self):
        server = [state_line("romogg", 0, "engage", 9, m=healer(3)), pull_lines("romogg", 9, "reset")[-1],
                  state_line("corla", 0, "engage", 8, m=healer(2)), pull_lines("corla", 8, "reset")[-1]]
        dc = ["TESTRUN tr-1 running: instance 8 (x)", "TESTRUN tr-2 running: instance 9 (x)"]
        found = self.read("like-live", server, dc, run="tr-2")[0]
        self.assertEqual((found["instance"], found["why"]), (9, "cut off"))
        self.assertEqual([(p["boss"], p["short"]) for p in found["pulls"]], [("romogg", True)])

    def test_a_lab_run_s_is_the_one_that_its_own_lines_name(self):
        first, second = self.read("corla-human", her_pull(9, "wipe"))
        self.assertEqual((first["instance"], first["result"], first["came_to"], first["why"]),
                         (9, "wipe", None, "cut off"))
        self.assertIn("older", second["why"])
        for name, lines in (("two of them", [*her_pull(8), *her_pull(9)]), ("none", [])):
            with self.subTest(name):
                self.assertEqual([(t["instance"], t["why"]) for t in self.read("corla-human", lines)],
                                 [(None, "cut off")] * 2)


class ClashTest(unittest.TestCase):
    """Written down before the first run (PM 2026-12-30): which lines prove that mod-leeroy's rules were on, and which
    show that they moved someone or cut a cast while a boss was up."""

    def read(self, inside=(), outside=(), rules=(), proof=AWARE):
        start = [*proof, *outside, state_line("corla", 0, "engage", 7)]
        end = pull_lines("corla", 7)[-1]
        server = "\n".join([*start, *inside, end, *outside]) + "\n"
        bots = "\n".join(rules) + "\n" if rules else ""
        first = len("\n".join(start)) + 1
        marks = [[0, 0, 0], [5, first, 0], [10, len(server), len(bots)]]
        return brc_live.clashes(server.encode(), bots.encode(), marks, 7, set(BOTS.values()))

    def timed(self, *lines, rules=(), until=400):
        """`lines` and the playerbots' `rules` as (second, line), and the logs' sizes at each poll of 5 s."""
        logs, marks = [b"", b""], [[0, 0, 0]]
        for now in range(5, until + 1, 5):
            for n, told in enumerate((lines, rules)):
                logs[n] += "".join(f"{line}\n" for at, line in told if now - 5 < at <= now).encode()
            marks.append([now, len(logs[0]), len(logs[1])])
        return brc_live.clashes(*logs, marks, 7, set(BOTS.values()))

    @staticmethod
    def fought(boss, start, end, i=7, number=1):
        """(second, line) of a boss's pull, its proof long before."""
        return [*((1, line) for line in AWARE), (start, state_line(boss, 0, "engage", i, number)),
                (end, pull_lines(boss, i, number=number)[-1])]

    def test_only_all_four_bots_lines_prove_that_the_rules_were_on(self):
        self.assertEqual(self.read()["unproven"], [])
        self.assertEqual(self.read(proof=AWARE[:3])["unproven"], [1005])
        self.assertEqual(self.read(proof=[*AWARE[:3], "hazard_avoid_on guid=10055"])["unproven"], [1005])

    def test_a_minute_with_somebody_moved_or_cut_off_in_a_boss_s_pull_is_one_to_read(self):
        self.assertEqual(self.read([QUIET])["found"], [])
        for name in ("exit", "escape", "interrupt", "wake"):
            [one] = self.read([QUIET.replace(f"{name}_members=0", f"{name}_members=2")])["found"]
            self.assertEqual((one["boss"], one["pull"], one["line"]), ("corla", 1, "hazards_minute"))

    def test_each_rule_that_gave_way_or_acted_is_one_too(self):
        for line in ("hazard_avoid_off guid=1002 reason=fenced", "hazard_avoid_readded guid=1002",
                     "hazard_exit_yield guid=1002 zones=2", "group_rez_cast guid=1002 target=1004",
                     "level_follow_lifted guid=1002 from=645 to=0"):
            with self.subTest(line=line):
                [one] = self.read([line])["found"]
                self.assertEqual((one["line"], one["guid"]), (line.split()[0], 1002))

    def test_between_the_pulls_it_may_act(self):
        self.assertEqual(self.read(outside=["group_rez_cast guid=1002 target=1004"])["found"], [])

    def test_a_minute_belongs_to_each_pull_that_was_open_in_it(self):
        """Review of #881, I2, and the PM's ruling: mod-leeroy writes the line after the minute that it sums up."""
        for name, start, end, at, found in (
                ("right behind the pull", 100, 200, 203, [("corla", True)]),
                ("59 s behind it", 100, 200, 259, [("corla", True)]),
                ("70 s behind it", 100, 200, 270, []), ("a short pull whole in it", 100, 120, 150, [("corla", True)]),
                ("a pull that had just begun", 100, 200, 130, [("corla", True)]),
                ("a minute whole in the pull", 100, 200, 180, [("corla", False)]),
                ("before the pull", 100, 200, 90, [])):
            with self.subTest(name):
                told = self.timed(*self.fought("corla", start, end), (at, MOVED))["found"]
                self.assertEqual([(one["boss"], one["outside"]) for one in told], found)
        both = self.timed(*self.fought("corla", 100, 200), *self.fought("karsh", 220, 300)[4:], (240, MOVED))["found"]
        self.assertEqual([(one["boss"], one["outside"]) for one in both], [("corla", True), ("karsh", True)])

    def test_the_dungeon_s_own_rules_of_those_seconds_stand_beside_it(self):
        rules = ["brc_beam_way instance=7 bot=1002 post=1", "brc_beam_way instance=8 bot=1",
                 "brc_escape_start instance=7 bot=1"]
        [one] = self.read([MOVED, made(diag.BEAM, instance=7)], rules=rules)["found"]
        self.assertEqual(one["beside"], {"brc_beam_way": 1, "brc_escape_start": 1, "dojo_brc_beam": 1})

    def test_beside_a_minute_stand_the_rules_of_its_whole_minute(self):
        rules = [(at, f"brc_rule_{at} instance=7 bot=1002") for at in (102, 128, 160, 178, 198)]
        pull = self.fought("corla", 95, 300)
        [minute] = self.timed(*pull, (180, MOVED), rules=rules)["found"]
        self.assertEqual(sorted(minute["beside"]), ["brc_rule_128", "brc_rule_160", "brc_rule_178"])
        [act] = self.timed(*pull, (180, "hazard_exit_yield guid=1002 zones=2"), rules=rules)["found"]
        self.assertEqual(sorted(act["beside"]), ["brc_rule_178"])

    def test_a_pull_that_began_with_a_bot_s_rules_off_is_no_reading(self):
        """Review of #881, I4: the last word on each bot before the pull counts, not the first."""
        off, again = "hazard_avoid_off guid=1002 reason=fenced", "hazard_avoid_readded guid=1002 readds=1"
        for name, told, want in (("on", (), []), ("off", ((50, off),), [1002]), ("back", ((50, off), (60, again)), []),
                                 ("on again", ((50, off), (60, AWARE[1])), []),
                                 ("off within the pull", ((150, off),), [])):
            with self.subTest(name):
                found = self.timed(*self.fought("corla", 100, 200), *told)
                self.assertEqual((found["pulls"], found["unproven"]),
                                 ([dict(boss="corla", pull=1, off=want, cut=None)], []))
        late = self.timed(*self.fought("corla", 100, 200)[4:], *((150, line) for line in AWARE))
        self.assertEqual(late["pulls"], [dict(boss="corla", pull=1, off=sorted(BOTS.values()), cut=None)])

    def test_a_cut_line_of_the_observer_s_costs_its_pull_and_closes_none(self):
        """Second review of #881, M9: the rule that acted right behind it was lost, and nobody said so."""
        state, end = state_line("corla", 10000, i=7), pull_lines("corla", 7)[-1]
        for cut in (state[:state.index("orla")], state[:state.index(" boss=")], state[:state.index("=7")],
                    state[:state.index("ate ")], state[:state.index("_state")], "dojo_b", state[:state.index("/")],
                    end[:end.index("orla")]):
            with self.subTest(cut=cut):
                found = self.timed(*self.fought("corla", 100, 200), (110, cut),
                                   (112, "hazard_exit_yield guid=1002 zones=2"))
                self.assertEqual([bool(p["cut"]) for p in found["pulls"]], [True])
                self.assertEqual([one["line"] for one in found["found"]], ["hazard_exit_yield"])

    def test_a_pull_whose_first_or_last_line_is_cut_is_none_either(self):
        lines = self.fought("corla", 100, 200)
        state, end = lines[-2][1], lines[-1][1]
        for name, told in (("its first", [*lines[:4], (100, state[:14]), (105, state), (200, end)]),
                           ("its last", [*lines[:-1], (200, end[:14])]),
                           ("all but its last", [*lines[:4], (200, end)])):
            with self.subTest(name):
                found = self.timed(*told)
                self.assertEqual([(p["boss"], p["pull"], bool(p["cut"])) for p in found["pulls"]], [("corla", 1, True)])

    def test_a_cut_line_of_mod_leeroy_s_costs_the_pulls_of_its_minute_and_each_later_one(self):
        """Second review of #881, M9: what it said of whom is lost, and a minute's line comes after the minute."""
        two = [*self.fought("corla", 100, 200), *self.fought("karsh", 400, 500)[4:]]
        for cut in ("hazard_avoid_off guid=10", "hazard_avoid_off guid=1002", "hazard_avoid_on", "hazard_exit_y",
                    "hazard_avoid_readded guid=1002 rea", MOVED[:MOVED.index(" exit")], MOVED[:MOVED.index(" offline")],
                    "haz", "hazards", "group_re", "group_rez_", "level_fol", QUIET + AWARE[0]):
            for at, want in ((50, [True, True]), (150, [True, True]), (230, [True, True]), (300, [False, True]),
                             (530, [False, True]), (600, [False, False])):
                with self.subTest(cut=cut, at=at):
                    found = self.timed(*two, (at, cut), until=700)
                    self.assertEqual([bool(p["cut"]) for p in found["pulls"]], want)

    def test_a_whole_line_of_mod_leeroy_s_costs_no_pull(self):
        for line in (*AWARE, QUIET, MOVED, "hazard_avoid_off guid=1002 reason=not_cast",
                     "hazard_avoid_readded guid=1002 readds=51",
                     "hazard_exit_yield guid=1002 zones=2", "mod-leeroy: hazard filter installed",
                     "living_poison_minute map=533 instance=3 window_ms=60000 hit_events=0 bot_samples=1 "
                     "hazard_samples=0 all_hit_events=0 offline_members=0", "level_follow_journal_unreadable",
                     "group_rez_blocked reason=hazard dead=1 casters=1",
                     "group_rez_blocked reason=hazard dead=1 casters=1 fence=strings",
                     "the level", "a group"):
            with self.subTest(line=line):
                [pull] = self.timed(*self.fought("corla", 100, 200), (50, line))["pulls"]
                self.assertIsNone(pull["cut"])

    def test_a_pull_that_no_line_tells_of_is_named_too(self):
        """Second review of #881, M10."""
        found = self.timed(*self.fought("corla", 100, 200, number=2))
        self.assertEqual([(p["boss"], p["pull"], p["cut"]) for p in found["pulls"]],
                         [("corla", 2, None), ("corla", 1, "no line of it is left")])

    def test_another_instance_s_pull_is_none_of_the_run_s(self):
        found = self.timed(*self.fought("corla", 100, 200, i=8), (150, "hazard_exit_yield guid=1002 zones=2"),
                           (180, MOVED))
        self.assertEqual((found["pulls"], found["found"]), ([], []))


class Lab:
    """dungeon-clear's lab over RA, beside the fake realm. `plays[seed]`: how Corla's pull ends, or `crash`, `silent`
    (no puppet), `hang` (no record until it is stopped), `same` (the instance of the try before), `refused`, `unstaged`
    (no line of its staging), `hidden` (it hid a mob), `again` (the first party goes away in the run and a second one
    plays it), `resetup` (the first party's setup fails). `replies` are what it answers first, `logs[seed]` more lines
    of her pull, `late` what the server logs two polls after a run's end. As in a real one the counts of her fight come
    once the group has left (`counts`: how many polls later, None for never)."""

    def __init__(self, test):
        self.test, self.plays, self.batches, self.sent, self.env = test, {}, [], [], []
        self.party = self.instance = None
        self.proof = range(100)  # the seeds in whose runs mod-leeroy's rules come on
        self.replies, self.logs, self.mech, self.late = [], {}, {}, ()
        self.counts, self.leaving, self.aware = 1, None, AWARE

    def command(self, text):
        self.sent.append(text)
        if found := re.fullmatch(r"\.dc lab run (\S+) seed=(\d+)", text):
            seed = int(found.group(2))
            if self.replies:
                return self.replies.pop(0)
            if self.plays.get(seed) == "refused":
                return f"scenario {found.group(1)}: no dungeon row for map 645"
            self.batches.append(f"lb-{len(self.batches) + 1}")
            self.party = dict(seed=seed, scenario=found.group(1), polls=0, batch=self.batches[-1])
            self.test.log("DungeonClear.log", f"LAB BATCH {self.batches[-1]} queued 1 runs (1 scenarios)")
            return f"Lab batch {self.batches[-1]}: 1 run(s) of 1 scenario(s) queued; up to 1 parallel parties"
        if text == ".dc lab stop":
            if self.party and self.plays.get(self.party["seed"]) == "hang":
                self.record("stopped")
            self.leave()
            self.party = None
            return "Lab stopped: 0 queued run(s) dropped, 1 party(ies) stopping"
        if text == ".reload config" and self.party and self.party["seed"] in self.proof:
            conf = (self.test.layout.configs / "modules/mod_leeroy.conf").read_text(encoding="utf-8")
            if "Leeroy.HumanGuid = 1003" in conf:
                self.test.log("Server.log", *self.aware)
        return ""

    def record(self, end):
        self.env.append({k: v for k, v in os.environ.items() if k.startswith("DC_LAB")})
        with Path(os.environ["DC_LABRUNS_FILE"]).open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(batchId=self.party["batch"], runId="lr-1", seed=self.party["seed"], end=end,
                                    endedAt=1.7e12,
                                    instance=self.instance, scenario=self.party["scenario"])) + "\n")

    def provisioned(self, stamp):
        return "".join(f"{stamp}TESTRUN tr-1 provisioned {name} (a b c, level 82)\n"
                       for name in ("Aa", "Bb", "Cc", "Dd", "Ee"))

    def leave(self):
        """The group goes, and the observer closes its instance."""
        if self.party and self.instance and self.party["polls"] and not self.party.get("left"):
            self.party["left"] = True
            mech = self.mech.get(self.party["seed"], {})
            self.leaving = [self.counts, made(diag.MECH, instance=self.instance, **mech)]

    def tick(self):
        if self.leaving and self.leaving[0] is not None:
            self.leaving[0] -= 1
            if self.leaving[0] <= 0:
                self.test.log("Server.log", self.leaving[1])
                self.leaving = None
        if not self.party:
            return
        self.party["polls"] += 1
        play = self.plays.get(self.party["seed"], "kill")
        if self.party.get("over"):
            if self.party["polls"] == self.party["over"] + 2:
                self.test.log("Server.log", *self.late)
        elif self.party["polls"] == 1:
            self.instance = self.instance if play == "same" else (self.instance or 6) + 1
            stamp = self.test.clock.strftime("%Y-%m-%d %H:%M:%S ")
            told = self.provisioned(stamp)
            if play in ("again", "resetup"):
                told += f"{stamp}LAB lr-1 start x seed=1 (party tr-1)\n" if play == "again" else ""
                told += f"{stamp}LAB lr-1 re-queued (its party went away)\n" + self.provisioned(stamp)
                self.instance += play == "again"
            told += f"{stamp}LAB lr-1 start x seed=1 (party tr-1)\n"
            told += "" if play == "silent" else f"{stamp}LAB lr-1 puppet Cc attached (AI detached, leads the group)\n"
            if play != "unstaged":
                told += f"{stamp}LAB lr-1 staged x: 6 kept, {int(play == 'hidden')} hidden, 211 total spawns\n"
            self.test.log("DungeonClear.log", told.rstrip("\n"))
        elif self.party["polls"] == 6:
            if play == "crash":
                self.test.running = False
            elif play != "hang":
                lines = her_pull(self.instance, play if play in ("wipe", "reset") else "kill")[:-1]
                lines[3:3] = [made(line, instance=self.instance) if "instance=" in line else line
                              for line in self.logs.get(self.party["seed"], ())]
                self.test.log("Server.log", *lines)
                self.record("objective-killed")
                self.leave()
            self.party["over"] = 6


PREFLIGHT = sets.world.preflight  # the real one: the fake realm stubs it, and here its script alone is stubbed
Base = type("Base", (unittest.TestCase,), {name: member for name, member in vars(diag.SessionTest).items()
                                           if not name.startswith(("test_", "__"))})


class SessionTest(Base):
    def setUp(self):
        super().setUp()
        self.lab, self.source = Lab(self), dict(revisions=dict(source="abc"))
        self.dead = []  # commands sent while the world was down
        self.clock.on_sleep = lambda: (self.lab.tick(), self.realm.tick())
        plans, self.realm.command = self.realm.command, lambda text: (
            self.lab if text.startswith((".dc lab", ".reload",
                                         "guild ")) else SimpleNamespace(command=plans)).command(text)
        (self.root / "configs/modules/mod_dungeon_clear.conf").write_text("DungeonClear.SmartRest = 0\n",
                                                                          encoding="utf-8")
        (self.root / "live/modules").mkdir(parents=True)
        self.layout.production = dict(configs=str(self.root / "live"))
        self.live_owner(4)
        patch.object(brc_live.provision, "fixture_identity",
                     side_effect=lambda _: {"fixture-owner": "5000", "fixture-guild": "7"}).start()
        self.sets_ran()
        patch.object(sets.world, "preflight", PREFLIGHT).start()
        patch.object(sets.world, "preflight_report", return_value=(0, {"ok": True})).start()
        for target, name, stub in ((brc_live, "time", self.clock), (brc_live, "guids", lambda layout, names: {
                name: guid for name, guid in {**BOTS, "Cc": 1003}.items() if name in names})):
            patch.object(target, name, stub).start()
        self.dress(True)

    def dress(self, right):
        stub = lambda *_: (dict(average=238.0, lowest=236.0), None if right else "its group wore 196")
        patch.object(brc_live.gear, "checked", side_effect=stub).start()

    def live_owner(self, guid):
        (self.root / "live/modules/mod_leeroy.conf").write_text(f"Leeroy.HumanGuid = {guid}\nLeeroy.GuildId = 1\n",
                                                                encoding="utf-8")

    def sets_ran(self, *without, source=None, name="20231114_000000-brc-sets-0001", **state):
        """A run of the sets, by default whole and of this build: of its commits, whatever else has changed."""
        runs = [dict(set=spec.name, seed=seed,
                     plan=f"{spec.name}{seed}") for spec in sets.BRC.specs for seed in spec.seeds()]
        folder = self.root / "data/runs" / name
        folder.mkdir(exist_ok=True)
        (folder / "state.json").write_text(json.dumps(dict(dict(
            kind="dojo-brc-sets", sessions=[],
            source=source or dict(self.source, rows_sha256=sets.basis.digest(self.rows)),
            runs=[r for r in runs if (r["set"], r["seed"]) not in without]), **state)), encoding="utf-8")
        return folder

    def mine(self):
        """The readings' own folders."""
        return sorted((self.root / "data/runs").glob("*-brc-live-*"))

    def like(self, overlay):
        self.layout.rules_overlay = overlay
        if overlay == "like-live":
            for name, text in LIKE_LIVE.items():
                (self.root / "configs" / name).write_text(text, encoding="utf-8")

    def play(self, name="corla-human", **kw):
        self.like(brc_live.READINGS[name].overlay)
        report = brc_live.run(self.layout, name, log=lambda _: None, **kw)
        self.assertNotRegex(brc_live.text(report), r"(?i)\b(pass(es|ed)?|fail(s|ed|ure)?)\b")
        return report

    def refused(self, words, name="corla-human", overlay=None, **kw):
        self.like(overlay or brc_live.READINGS[name].overlay)
        starts = self.starts
        with self.assertRaisesRegex((LayoutError, sets.world.WorldError), words):
            brc_live.run(self.layout, name, log=lambda _: None, **kw)
        self.assertEqual(self.starts, starts)

    # The checks before the first boot

    def test_each_reading_has_its_own_overlay(self):
        for name, overlay in (("corla-human", "dungeon-gate"), ("corla-human", "like-live"), ("clash", "dungeon-gate"),
                              ("like-live", "dungeon-gate-lab")):
            self.refused("overlay", name, overlay)

    def test_the_configs_must_say_what_the_overlay_does(self):
        self.like("like-live")
        with patch.dict(LIKE_LIVE, {"modules/mod_leeroy.conf": "Leeroy.Enable = 0\n"}):
            self.refused("mod-leeroy off", "like-live")
        (self.root / "configs/modules/mod_leeroy.conf").write_text("Leeroy.Enable = 1\n", encoding="utf-8")
        self.refused("mod-leeroy on", "corla-human")

    def test_a_running_world_or_a_ledger_sent_elsewhere_refuses(self):
        for name in ("DC_TESTRUNS_FILE", "DC_LAB_DIR", "DC_LABRUNS_FILE"):
            with patch.dict(os.environ, {name: "x"}):
                self.refused(name)
        self.running = True
        for refusal in running_worlds(self.layout):  # PM, 2026-12-31: the readings refuse such a world as the sets do
            with self.subTest(refusal):
                self.refused(refusal)

    def test_a_world_that_lacks_what_blackrock_s_table_asks_for_refuses(self):
        """The rows and the hits are the sets' own check, whichever table a reading plays."""
        with patch.object(sets, "refuse_unloaded", side_effect=LayoutError("the mark of 76189")) as asked:
            for name in brc_live.READINGS:
                self.refused("the mark of 76189", name)
        self.assertEqual({call.args[1].key for call in asked.call_args_list}, {"brc"})

    def test_a_reading_comes_after_a_finished_run_of_the_sets_of_its_own_build(self):
        """PM, 2026-12-31 (M3): A and B, every seed of theirs. S5 is no part of it."""
        shutil.rmtree(self.sets_ran())
        self.refused("sets")
        for name, how in (("a seed of B is left", dict(without=[("B", 27)])),
                          ("another build's", dict(source=dict(revisions=dict(source="old")))),
                          ("another tool's", dict(kind="dojo-brc-stim"))):
            with self.subTest(name):
                self.sets_ran(*how.pop("without", ()), **how)
                self.refused("sets")
        out = self.sets_ran()
        held = dict(rule="r", unreadable=[], void=[dict(hold=1.0, instance="x", reason="game", at="12:00:05", tries=[
            dict(plan="A17", set="A", seed=17, state="open")])])
        (out / "guard-void.json").write_text(json.dumps(held), encoding="utf-8")
        self.refused("sets")
        (out / "guard-void.json").unlink()
        self.sets_ran(("S5", 16))
        self.assertEqual(len(self.play()["tries"]), 5)
        shutil.rmtree(out)
        for name in ("like-live", "clash"):
            self.refused("sets", name)

    def test_the_report_s_head_names_the_sets_and_their_verdict_and_so_does_the_runner_before_the_first_seed(self):
        """PM, 2026-12-31 (M11): the readings may be played after sets that didn't pass, but nobody may miss it."""
        out = self.sets_ran()
        for ok, gates_, want in ((None, None, "not judged"), (True, ("pass", "report"), "passed"),
                                 (False, ("pass", "fail"), "failed"), (False, ("fail", "no data"), "failed"),
                                 (False, ("pass", "pass"), "failed"), (False, ("pass", "no data"), "not judged"),
                                 (False, ("partial", "partial"), "not judged"), (False, (), "not judged"),
                                 (None, ("pass",), "failed"), ("true", ("pass",), "failed"), (True, (), "not judged")):
            with self.subTest(ok=ok, gates=gates_):
                if gates_ is not None:
                    (out / "report.json").write_text(json.dumps(dict(ok=ok, gates=[
                        dict(name=f"C{n}", verdict=verdict) for n, verdict in enumerate(gates_)])), encoding="utf-8")
                self.lab.plays, said, line = {61: "refused"}, [], f"After the sets of this build: {out.name} {want}"
                self.like("dungeon-gate-lab")
                report = brc_live.run(self.layout, "corla-human", log=said.append)
                self.assertEqual(brc_live.text(report).splitlines()[1], line)
                self.assertEqual(said[0], line)
                shutil.rmtree(self.mine()[0])
        (out / "report.json").write_text("{", encoding="utf-8")
        self.sets_ran(name="20231115_000000-brc-sets-0002")
        self.sets_ran(("B", 27), name="20231116_000000-brc-sets-0003")  # not whole
        self.assertEqual(brc_live.text(self.play()).splitlines()[1],
                         f"After the sets of this build: {out.name} not judged; 20231115_000000-brc-sets-0002 not "
                         "judged")

    def test_the_report_s_head_says_where_the_sets_ran_on_other_rows_or_another_binary(self):
        """PM, 2026-12-31: beside the verdict, and it refuses nothing."""
        self.source["worldserver_sha256"] = "a"
        same = dict(self.source, rows_sha256=sets.basis.digest(self.rows))
        for change, said in (({}, ""), (dict(rows_sha256="x"), ", on other rows"), (dict(rows_sha256=None), ", on rows "
                             "nobody knows"), (dict(worldserver_sha256="b"), ", on another binary"),
                             (dict(rows_sha256="x", worldserver_sha256="b"), ", on another binary, on other rows"),
                             (dict(configs="x", layout_sha256="x", judge="x"), "")):
            with self.subTest(change=change):
                out = self.sets_ran(source=dict(same, **change))
                self.lab.plays = {61: "refused"}
                self.assertEqual(brc_live.text(self.play()).splitlines()[1],
                                 f"After the sets of this build: {out.name} not judged{said}")
                shutil.rmtree(self.mine()[0])

    def test_going_on_names_the_sets_as_they_stand_then(self):
        out = self.sets_ran()
        self.stop_in(61)
        with self.assertRaises(KeyboardInterrupt):
            self.play()
        (out / "report.json").write_text(json.dumps(dict(ok=True, gates=[dict(name="C1", verdict="pass")])),
                                         encoding="utf-8")
        self.clock.on_sleep = self.lab.tick
        report = brc_live.run(self.layout, "corla-human", resume=self.mine()[0], reason="x", log=lambda _: None)
        self.assertEqual([s["verdict"] for s in report["sets"]], ["passed"])

    def test_the_config_must_name_the_synthetic_guild_s_human_and_guild(self):
        """Review of #881, M6: a runner killed in a clash run leaves its character there."""
        self.like("like-live")
        for line in ("Leeroy.HumanGuid = 1003", "Leeroy.GuildId = 8"):
            key = line.split(" = ")[0]
            text = re.sub(rf"{key} = \d+", line, LIKE_LIVE["modules/mod_leeroy.conf"])
            with self.subTest(line=line), patch.dict(LIKE_LIVE, {"modules/mod_leeroy.conf": text}):
                for name in ("like-live", "clash"):
                    self.refused("provision again", name)

    def test_live_s_owner_is_never_made_the_dojo_s(self):
        """Review of #881, M6: refused before the guild or the config is touched."""
        self.live_owner(1003)
        report = self.play("clash")
        self.assertRegex(report["error"], "live")
        self.assertNotRegex(report["error"], "1003")
        self.assertEqual([t for t in self.lab.sent if t.startswith(("guild invite", ".reload"))], [])
        self.assertEqual((self.root / "configs/modules/mod_leeroy.conf").read_text(encoding="utf-8"),
                         LIKE_LIVE["modules/mod_leeroy.conf"])

    # Corla with a person

    def test_the_lab_s_command_is_sent_again_only_while_its_driver_logs_in(self):
        """Each fresh world refuses the first one (seed 71, 2026-12-31)."""
        ask = ".dc lab run brc/corla-human seed=61"
        self.lab.replies = [CREATED, WRITTEN, LOGGING_IN]
        report = self.play()
        self.assertEqual((self.lab.sent[:5], len(report["tries"])), ([ask] * 4 + [".dc lab stop"], 5))
        self.assertEqual(report["answer"], brc_live.GOES_ON)

    def test_after_any_other_answer_the_lab_is_not_asked_again(self):
        for replies, asked in (([STANDING], 1), ([CREATED, "no dungeon row"], 2), ([""], 1),
                               ([CREATED + "\nand more"], 1),
                               ([LOGGING_IN] * 50, brc_live.LOGIN_TRIES)):
            with self.subTest(replies=replies[:2]):
                self.lab.replies, self.lab.sent = list(replies), []
                report = self.play()
                self.assertRegex(report["error"], "started nothing")
                self.assertEqual([t for t in self.lab.sent if "lab run" in t],
                                 [".dc lab run brc/corla-human seed=61"] * asked)
                for out in self.mine():
                    shutil.rmtree(out)

    def test_five_fresh_groups_play_in_one_world_and_the_lab_stops_after_each(self):
        report = self.play()
        self.assertEqual((self.starts, [t["seed"] for t in report["tries"]]), (1, [61, 62, 63, 64, 65]))
        self.assertEqual([t for t in self.lab.sent if "lab" in t],
                         [t for seed in range(61, 66) for t in (f".dc lab run brc/corla-human seed={seed}",
                                                                ".dc lab stop")])
        self.assertEqual((report["answer"], report["left"]), (brc_live.GOES_ON, []))
        self.assertIn("Blackrock Caverns seed 61", brc_live.text(report))

    def test_the_lab_s_files_stay_in_the_run_s_folder_and_the_scenarios_out_of_the_module(self):
        out = Path(self.play()["out"])
        for name, value in self.lab.env[0].items():
            self.assertTrue(Path(value) == brc_live.LAB if name == "DC_LAB_DIR" else out in Path(value).parents, name)
        self.assertFalse([name for name in os.environ if name.startswith("DC_LAB")])

    def test_three_losses_hold_the_release(self):
        self.lab.plays.update({61: "wipe", 63: "reset", 65: "wipe"})
        report = self.play()
        self.assertEqual((report["answer"], [t["came_to"] for t in report["tries"]]),
                         (brc_live.WAITS, ["lost", "won", "lost", "won", "lost"]))

    def test_a_try_without_the_person_or_in_an_older_instance_or_in_other_gear_says_nothing(self):
        self.lab.plays.update({61: "silent", 63: "same"})
        tries = {t["seed"]: t for t in self.play()["tries"]}
        self.assertEqual([tries[seed]["came_to"] for seed in (61, 62, 63)], [None, "won", None], tries)
        self.assertRegex(tries[61]["why"], "without a bot's AI")
        self.assertRegex(tries[63]["why"], "instance")
        self.dress(False)
        for out in self.mine():
            shutil.rmtree(out)
        self.assertRegex(self.play()["tries"][0]["why"], "196")

    def test_a_try_whose_staging_hid_somebody_or_was_never_told_says_nothing(self):
        self.lab.plays.update({61: "hidden", 62: "unstaged"})
        tries = self.play()["tries"]
        self.assertEqual([t["came_to"] for t in tries], [None, None, "won", "won", "won"])
        self.assertRegex(tries[0]["why"], "hid 1 creature")
        self.assertRegex(tries[1]["why"], "no line says whether the lab hid")

    def test_a_try_that_a_second_party_played_says_nothing_and_which_way_it_came_to_that(self):
        """Review of #881, I1 and M5: the lab puts a run back in its queue when its party goes away."""
        self.lab.plays.update({61: "again", 62: "resetup"})
        tries = self.play()["tries"]
        self.assertEqual([t["came_to"] for t in tries], [None, None, "won", "won", "won"])
        self.assertRegex(tries[0]["why"], "went away in the run.* second")
        self.assertRegex(tries[1]["why"], "never stood in the dungeon.* second")

    def test_a_win_with_no_bot_on_her_beams_waits_for_a_person(self):
        self.lab.mech = {seed: dict(beam_plans=0) for seed in range(61, 66)}
        report = self.play()
        self.assertEqual((report["answer"], {t["came_to"] for t in report["tries"]}), (None, {None}))
        self.assertRegex(report["tries"][0]["why"], "win.* person.*no bot planned")
        self.assertRegex(brc_live.text(report).splitlines()[0], "No answer, for the PM")
        self.lab.plays = {seed: "wipe" for seed in range(61, 66)}
        for out in self.mine():
            shutil.rmtree(out)
        self.assertEqual(self.play()["answer"], brc_live.WAITS)

    def test_the_runner_waits_for_the_counts_that_come_once_the_group_has_left(self):
        """The observer writes them as the last member leaves the instance, after the lab's record (2026-12-31)."""
        self.lab.counts = 6
        report = self.play()
        self.assertEqual([(t["came_to"], t["evolved"]) for t in report["tries"]], [("won", 2)] * 5)
        for out in self.mine():
            shutil.rmtree(out)
        self.lab.counts = None
        report = self.play()
        self.assertEqual((len(report["tries"]), report["answer"]), (5, None))
        self.assertRegex(report["tries"][0]["why"], "win.* person.*beams")

    def test_two_disturbed_tries_stop_the_call_and_are_the_pm_s(self):
        caller = joined("corla", 5400018, 39708)
        self.lab.plays.update({61: "wipe"})
        self.lab.logs = {61: [caller], 62: [caller]}
        first = self.play()
        self.assertEqual([(t["seed"], t["came_to"]) for t in first["tries"]], [(61, "disturbed"), (62, "won")])
        self.assertEqual((first["answer"], first["left"]), (brc_live.TO_PM, [63, 64, 65]))
        self.assertRegex(first["paused"], "two disturbed tries")
        self.assertIn("39708 (spawn 5400018)", brc_live.text(first))
        report = self.play(resume=first["out"], reason="the PM read both")
        self.assertEqual((len(report["tries"]), report["answer"]), (5, brc_live.TO_PM))

    def test_a_lab_that_does_not_start_stops_the_call(self):
        self.lab.plays[61] = "refused"
        report = self.play()
        self.assertRegex(report["error"], "no dungeon row")
        self.assertEqual((report["tries"], self.running), ([], False))

    def test_a_try_past_the_limit_is_stopped_and_read_as_far_as_it_came(self):
        self.lab.plays[61] = "hang"
        report = self.play()
        self.assertEqual((report["tries"][0]["came_to"], len(report["tries"])), (None, 5))
        self.assertRegex(report["tries"][0]["why"], "limit")

    # A world that goes down, a pause, a resume

    def test_a_crash_ends_the_call_and_going_on_needs_its_reason(self):
        self.lab.plays[62] = "crash"
        first = self.play()
        self.assertRegex(first["error"], "ended by itself")
        self.assertEqual(([t["seed"] for t in first["tries"]], first["left"]), ([61, 62], [63, 64, 65]))
        self.refused("reason", resume=first["out"])
        report = self.play(resume=first["out"], reason="read the dump")
        self.assertEqual(([t["seed"] for t in report["tries"]], self.starts), ([61, 62, 63, 64, 65], 2))
        self.assertIsNone(report["tries"][1]["came_to"])

    def stop_in(self, seed, polls=3):
        """Ctrl+C in that seed's try."""
        def poll():
            self.lab.tick()
            if self.lab.party and (self.lab.party["seed"], self.lab.party["polls"]) == (seed, polls):
                raise KeyboardInterrupt
        self.clock.on_sleep = poll

    def test_a_try_that_was_cut_off_shows_in_the_report_and_no_new_call_plays_its_seed(self):
        """Review of #881, I1: a lost pull and Ctrl+C before its record gave the seed another try, unsaid."""
        self.stop_in(62, 5)
        with self.assertRaises(KeyboardInterrupt):
            self.play()
        [out] = self.mine()
        report = json.loads((out / "live-report.json").read_text(encoding="utf-8"))
        self.assertEqual([(t["seed"], t["came_to"], t["why"]) for t in report["tries"]],
                         [(61, "won", None), (62, None, "cut off")])
        self.assertEqual(report["left"], [63, 64, 65])
        self.clock.on_sleep = self.lab.tick
        self.refused(out.name)
        self.assertEqual([t["seed"] for t in self.play(resume=out, reason="stopped by hand")["tries"]],
                         [61, 62, 63, 64, 65])
        self.assertEqual(sum("seed=62" in t for t in self.lab.sent), 1)

    def test_a_first_try_that_was_cut_off_is_no_unplayed_build(self):
        for polls, again in ((3, 1), (0, 2)):  # with the group in the dungeon, and before it stood
            with self.subTest(polls=polls):
                self.stop_in(61, polls)
                if not polls:
                    self.clock.on_sleep = lambda: (_ for _ in ()).throw(KeyboardInterrupt)
                self.lab.sent = []
                with self.assertRaises(KeyboardInterrupt):
                    self.play()
                [out] = self.mine()
                self.clock.on_sleep = self.lab.tick
                self.refused(out.name)
                self.play(resume=out, reason="stopped by hand")
                self.assertEqual(sum("seed=61" in t for t in self.lab.sent), again)
                shutil.rmtree(out)

    def test_after_a_kill_of_the_runner_its_last_try_is_read_from_the_logs(self):
        """Nobody saw the group come in, and the world played on: the seed is spent, and no second group gets it."""
        kept = {}

        def poll():
            [out] = self.mine()
            state = (out / "state.json").read_bytes()
            for _ in range(8):
                self.lab.tick()
            kept[out] = state
            raise diag.Killed
        self.clock.on_sleep = poll
        with self.assertRaises(diag.Killed):
            self.play()
        [(out, state)] = kept.items()
        (out / "state.json").write_bytes(state)  # a real kill leaves no time to write more, and keeps no logs
        for log in ("Server.log", "DungeonClear.log"):
            (out / "s1" / log).unlink()
        self.clock.on_sleep = self.lab.tick
        report = self.play(resume=out, reason="the runner was killed")
        self.assertEqual([(t["seed"], t["came_to"]) for t in report["tries"]][:2], [(61, None), (62, "won")])
        self.assertEqual(sum("seed=61" in t for t in self.lab.sent), 1)

    def test_a_run_that_its_runner_refused_after_it_played_is_shown_with_the_reason(self):
        self.realm.plays[("brc", 66)] = "wipe"
        with patch.object(self.realm, "tick", self.wiping):  # it rested by the judged settings, not by live's
            report = self.play("like-live")
        self.assertRegex(report["error"], "rest")
        self.assertEqual(([t["seed"] for t in report["tries"]], report["left"]), ([66], [67, 68]))
        self.assertRegex(report["tries"][0]["why"], "cut off.*rest")
        self.refused(Path(report["out"]).name, "like-live")

    def test_a_loss_of_mana_in_a_run_that_rested_otherwise_than_live_is_named_and_is_no_answer(self):
        """Codex on #881 and the PM's ruling, 2026-12-31."""
        self.realm.plays[("brc", 66)] = "wipe"
        name = "modules/playerbots.conf"
        low = {name: LIKE_LIVE[name].replace("LowMana = 15", "LowMana = 90")}
        with patch.object(self.realm, "tick", self.wiping), patch.dict(LIKE_LIVE, low):
            report = self.play("like-live")
        self.assertEqual([p["short"] for p in report["tries"][0]["pulls"]], [True])
        self.assertIsNone(report["answer"])
        text = brc_live.text(report)
        self.assertIn(f". No answer yet; also 1 {brc_live.SHORT_OF_MANA} in runs without proof, for the PM. Read at no "
                      "boss; met but not readable: Rom'ogg;", text.splitlines()[0])
        self.assertIn("no record proves its gear and its rest settings", text)

    def test_a_group_in_the_dungeon_has_spent_its_seed_also_where_the_database_didn_t_answer(self):
        with patch.object(brc_live, "guids", side_effect=mysql.MysqlError("no answer")):
            report = self.play()
        self.assertEqual(([(t["seed"], t["why"]) for t in report["tries"]], report["left"]),
                         ([(61, "cut off: no answer")], [62, 63, 64, 65]))

    def test_ctrl_c_stops_the_world_puts_the_config_back_and_writes_the_report(self):
        def poll():
            self.lab.tick()
            if self.lab.party and self.lab.party["polls"] == 3:
                raise KeyboardInterrupt
        self.clock.on_sleep = poll
        with self.assertRaises(KeyboardInterrupt):
            self.play("clash")
        [out] = self.mine()
        self.assertFalse(self.running)
        self.assertEqual((self.root / "configs/modules/mod_leeroy.conf").read_text(encoding="utf-8"),
                         LIKE_LIVE["modules/mod_leeroy.conf"])
        report = json.loads((out / "live-report.json").read_text(encoding="utf-8"))
        self.assertEqual((report["left"], report["guests"]), ([70], []))
        self.clock.on_sleep = self.lab.tick
        again = self.play("clash", resume=out, reason="stopped by hand")
        self.assertEqual([(t["seed"], t["why"]) for t in again["tries"]], [(69, "cut off"), (70, None)])

    def test_a_try_the_guard_held_runs_again(self):
        def poll():
            self.lab.tick()
            if self.lab.batches == ["lb-1"] and self.lab.party and self.lab.party["polls"] == 2:
                [out] = self.mine()
                held = dict(rule="r", unreadable=[],
                            void=[dict(hold=1.0, instance="x", reason="game", at="12:00:05", tries=[
                    dict(plan="lb-1", set="corla-human", seed=61, state="open")])])
                (out / "guard-void.json").write_text(json.dumps(held), encoding="utf-8")
        self.clock.on_sleep = poll
        report = self.play()
        self.assertEqual([t for t in self.lab.sent if "run" in t][:2], [".dc lab run brc/corla-human seed=61"] * 2)
        self.assertEqual([t["seed"] for t in report["tries"]], [61, 62, 63, 64, 65])

    def test_the_owner_s_return_pauses_after_the_try(self):
        self.owner = [None, "the owner is online"]
        report = self.play()
        self.assertEqual((report["paused"], len(report["tries"])), ("the owner is online", 1))

    def test_no_seed_is_played_twice_on_a_build(self):
        first = self.play()
        self.refused(Path(first["out"]).name)
        self.source = dict(revisions=dict(source="another"))
        self.sets_ran()
        self.assertEqual(len(self.play()["tries"]), 5)

    def test_a_reading_goes_on_only_with_the_build_the_rows_and_the_settings_it_began_with(self):
        self.realm.refuse[("brc", 66)] = 1
        out = self.play("like-live")["out"]
        name = "modules/playerbots.conf"
        for old, new in (("LowMana = 15", "LowMana = 20"), ("BotCheats = \"food", "BotCheats = \"gold,food")):
            with self.subTest(new=new), patch.dict(LIKE_LIVE, {name: LIKE_LIVE[name].replace(old, new)}):
                self.refused("changed since", "like-live", resume=out, reason="x")
        with patch.object(brc_live.ids, "fingerprints", return_value=dict(other="rows")):
            self.refused("changed since", "like-live", resume=out, reason="x")
        with patch.dict(self.rows, creature="9"):
            self.refused("changed since", "like-live", resume=out, reason="x")
        self.source = dict(revisions=dict(source="another"))
        self.sets_ran()
        self.refused("changed since", "like-live", resume=out, reason="x")

    def test_the_report_has_each_table_s_checksum_and_no_world_starts_on_other_rows(self):
        """As with the sets and the diagnosis since #827."""
        report = self.play()
        self.assertEqual((report["rows"], report["source"]["rows_sha256"]), (self.rows, sets.basis.digest(self.rows)))
        shutil.rmtree(self.mine()[0])
        starts = self.starts
        changed = lambda _: self.rows.update(creature="9")  # by a person, after the checks
        report = brc_live.run(self.layout, "corla-human", log=changed)
        self.assertIn("rows of the dojo world changed since the run began: creature", report["error"])
        self.assertEqual((self.starts, report["left"]), (starts, [61, 62, 63, 64, 65]))

    # Like live

    def test_the_like_live_runs_are_played_as_a_set_s_and_name_what_they_took_from_live(self):
        self.realm.plays.update({("brc", seed): "wipe" for seed in (66, 67, 68)})
        rest = dict(restManaPct=0, restHealthPct=0, smartRest=True)
        self.realm.rested = {f"tp-{n}": dict(settings=rest) for n in (1, 2, 3)}
        low = {name: text.replace("LowMana = 15", "LowMana = 90") for name, text in LIKE_LIVE.items()}
        with patch.object(self.realm, "tick", self.wiping), patch.dict(LIKE_LIVE, low):
            report = self.play("like-live")
        self.assertEqual(self.ran(), [("brc", 66), ("brc", 67), ("brc", 68)])
        text = brc_live.text(report)
        self.assertRegex(text.splitlines()[0], "say nothing about mod-leeroy")
        for said in ("MapUpdate.Threads = 4", "Playerbots.BotCheats = food,taxi,raid",
                     "Playerbots.AutoGreaterBlessings = 1",
                     "DungeonClear.SmartRest = 1", "DungeonClear.RestManaPct = 0"):
            self.assertIn(said, text)
        self.assertEqual([p["boss"] for p in report["tries"][0]["pulls"]], ["romogg"])
        self.assertEqual(report["tries"][0]["pulls"][0]["engage"], 50)
        self.assertIn(brc_live.SHORT_OF_MANA, report["answer"])
        self.assertIn("Playerbots.LowMana = 90", text)
        self.assertNotRegex(text, "no record proves|without proof")

    def test_a_config_without_the_bots_threshold_is_refused(self):
        name = "modules/playerbots.conf"
        for line in ("", "Playerbots.LowMana = low\n"):
            with patch.dict(LIKE_LIVE, {name: LIKE_LIVE[name].replace("Playerbots.LowMana = 15\n", line)}):
                self.refused("Playerbots.LowMana", "like-live")

    def test_a_plan_that_never_launched_has_not_spent_its_seed(self):
        self.realm.refuse[("brc", 66)] = 1
        self.realm.rested = {f"tp-{n}": dict(settings=dict(restManaPct=0, restHealthPct=0,
                                                           smartRest=True)) for n in range(1, 6)}
        with patch.object(self.realm, "tick", self.wiping):
            first = self.play("like-live")
            self.assertRegex(first["error"], "no launch")
            self.assertEqual(first["left"], [66, 67, 68])
            report = self.play("like-live", resume=first["out"], reason="the pool was busy")
        self.assertEqual([seed for _, seed in self.ran()], [66, 66, 67, 68])
        self.assertEqual([(t["seed"], t["why"]) for t in report["tries"]], [(66, None), (67, None), (68, None)])

    def test_the_first_line_names_the_bosses_that_were_read_and_those_never_met(self):
        """Review of #881, I3: three runs that never got to a boss held no mana."""
        self.realm.rested = {f"tp-{n}": dict(settings=dict(restManaPct=0, restHealthPct=0,
                                                           smartRest=True)) for n in range(1, 7)}
        self.realm.plays.update({("brc", seed): "wipe" for seed in (66, 67, 68)})
        with patch.object(self.realm, "tick", self.wiping):
            first = brc_live.text(self.play("like-live")).splitlines()[0]
        self.assertIn("Read at Rom'ogg; never met, for the PM: Corla, Karsh, Beauty and Obsidius", first)
        shutil.rmtree(self.mine()[0])
        self.realm.plays.update({("brc", seed): "trash" for seed in (66, 67, 68)})
        report = self.play("like-live")
        self.assertIsNone(report["answer"])
        self.assertEqual({t["why"] for t in report["tries"]}, {"no boss pull that can be read"})
        self.assertRegex(brc_live.text(report).splitlines()[0], "No answer, for the PM.*Read at no boss; never met")

    def wiping(self):
        diag.FakeRealm.tick(self.realm)
        for plan, p in self.realm.plans.items():
            if p["polls"] >= 3 and not p["over"]:
                self.realm.end(plan, result="wipe")

    # The clash runs

    def test_the_person_becomes_mod_leeroy_s_owner_and_the_bots_his_guild_for_the_run_alone(self):
        self.like("like-live")
        conf = self.root / "configs/modules/mod_leeroy.conf"
        report = self.play("clash")
        self.assertEqual(conf.read_text(encoding="utf-8"), LIKE_LIVE["modules/mod_leeroy.conf"])
        invited = [t for t in self.lab.sent if t.startswith("guild invite")]
        self.assertEqual(invited[:4], [f'guild invite {name} "Dojo Acceptance"' for name in BOTS])
        self.assertEqual(sorted(t.split()[2] for t in self.lab.sent if t.startswith("guild uninvite")),
                         sorted([*BOTS] * 2))
        self.assertEqual([t["proven"] for t in report["tries"]], [True, True])
        self.assertEqual(report["answer"], brc_live.NO_CLASH + " at Corla")
        self.assertIn("Read at Corla; never met, for the PM: Rom'ogg, Karsh, Beauty and Obsidius",
                      brc_live.text(report).splitlines()[0])

    def test_the_runner_waits_for_the_line_of_a_run_s_last_minute(self):
        """Review of #881, I2: the lab ends a run with the pull, and that minute's line comes up to 60 s later."""
        self.lab.late = [MOVED]
        report = self.play("clash")
        self.assertEqual([[(f["boss"], f["line"], f["outside"]) for f in t["found"]] for t in report["tries"]],
                         [[("corla", "hazards_minute", True)]] * 2)
        self.assertEqual(report["answer"], f"2 {brc_live.CLASH}")
        self.assertIn("also covers time outside the pull", brc_live.text(report))

    def test_an_older_minute_s_line_does_not_end_that_wait(self):
        """Second review of #881, M7."""
        self.lab.logs = {69: [QUIET], 70: [QUIET]}
        self.lab.late = [MOVED]
        self.assertEqual([[f["line"] for f in t["found"]] for t in self.play("clash")["tries"]],
                         [["hazards_minute"]] * 2)

    def test_a_run_with_a_cut_line_before_its_only_boss_says_nothing_and_shows_why(self):
        """Second review of #881, M9."""
        self.lab.aware = [*AWARE, "hazard_avoid_off guid=10"]
        report = self.play("clash")
        self.assertEqual((report["answer"], [t["why"] for t in report["tries"]]),
                         (None, ["no boss pull that can be read"] * 2))
        self.assertIn("corla pull 1 is no reading: a line of mod-leeroy's is cut: ", brc_live.text(report))
        self.assertIn("Read at no boss; met but not readable: Corla; never met", brc_live.text(report))

    def test_a_run_whose_rules_were_off_again_at_its_only_boss_says_nothing(self):
        self.lab.aware = [*AWARE, "hazard_avoid_off guid=1002 reason=fenced"]
        report = self.play("clash")
        self.assertEqual((report["answer"], [t["why"] for t in report["tries"]]),
                         (None, ["no boss pull that can be read"] * 2))
        self.assertIn("corla pull 1 is no reading: 1 bot(s) without the rules as it began", brc_live.text(report))
        self.assertIn("Read at no boss; met but not readable: Corla; never met", brc_live.text(report))

    def test_the_proof_needs_all_four_bots_and_a_run_without_it_is_stopped_after_a_minute(self):
        """Review of #881, I4 and M4: one bot's line was enough where the database knew one bot alone."""
        for name, known, proof in (("no line", (*BOTS, "Cc"), ()), ("one bot known", ("Aa", "Cc"), range(100))):
            with self.subTest(name), patch.object(brc_live, "guids", lambda layout, names, known=known: {
                    n: g for n, g in {**BOTS, "Cc": 1003}.items() if n in known}):
                self.lab.proof, self.lab.plays = proof, {69: "hang", 70: "hang"}
                report = self.play("clash")
                self.assertEqual((report["answer"], [t["proven"] for t in report["tries"]]),
                                 (brc_live.EMPTY, [False, False]))
                [out] = self.mine()
                state = json.loads((out / "state.json").read_text(encoding="utf-8"))
                self.assertLess(max(run["marks"][-1][0] for run in state["runs"]), 120)
                shutil.rmtree(out)

    def test_without_the_proof_the_reading_is_empty_and_not_no_clash(self):
        self.lab.proof = ()
        report = self.play("clash")
        self.assertEqual([t["proven"] for t in report["tries"]], [False, False])
        self.assertEqual(report["answer"], brc_live.EMPTY)

    def test_a_place_in_a_run_without_proof_is_named_beside_the_answer_and_is_none(self):
        """Codex on #881 and the PM's ruling, 2026-12-31: mod-leeroy's rules may never have been on in it."""
        place, clash = "hazard_exit_yield guid=1001 zones=2", f"1 {brc_live.CLASH}"
        beside = f"; also 1 {brc_live.CLASH} in runs without proof, for the PM."
        for proof, places, paused, answer, words in (
                ((69, 70), (69,), False, clash, f"{clash}. Read"),
                ((69,), (69, 70), False, clash, clash + beside),
                ((70,), (69, 70), False, clash, clash + beside),
                ((69,), (70,), False, brc_live.EMPTY, brc_live.EMPTY + beside),
                ((), (70,), False, brc_live.EMPTY, brc_live.EMPTY + beside),
                ((), (69,), True, None, "No answer yet" + beside),
                ((69,), (69,), True, clash, f"{clash}. Read")):
            with self.subTest(proof=proof, places=places, paused=paused):
                for old in self.mine():
                    shutil.rmtree(old)
                self.lab.proof, self.lab.logs = proof, {seed: [place] for seed in places}
                self.owner = [None, "the owner is online"] if paused else []
                report = self.play("clash")
                self.assertEqual((report["answer"], report["left"]), (answer, [70] if paused else []))
                self.assertEqual([len(t["found"]) for t in report["tries"]],
                                 [int(seed in places) for seed in ((69,) if paused else (69, 70))])
                self.assertIn(f". {words}", brc_live.text(report).splitlines()[0])

    def test_one_run_s_proof_is_none_for_the_next_with_the_same_characters(self):
        self.lab.proof = (69,)
        report = self.play("clash")
        self.assertEqual([t["proven"] for t in report["tries"]], [True, False])
        self.assertEqual(report["answer"], brc_live.EMPTY)

    def test_a_world_that_goes_down_leaves_the_config_as_it_was_and_the_next_one_clears_the_guild(self):
        self.like("like-live")
        self.lab.plays[69] = "crash"
        first = self.play("clash")
        self.assertEqual((self.root / "configs/modules/mod_leeroy.conf").read_text(encoding="utf-8"),
                         LIKE_LIVE["modules/mod_leeroy.conf"])
        self.assertIn("still in the guild; the next world of this reading takes them out", brc_live.text(first))
        self.lab.sent.clear()
        report = self.play("clash", resume=first["out"], reason="read the dump")
        self.assertEqual([t.split()[1:3] for t in self.lab.sent[:4]], [["uninvite", name] for name in BOTS])
        self.assertNotIn("still in the guild", brc_live.text(report))

    def test_after_the_last_seed_no_world_is_promised_that_clears_the_guild(self):
        self.lab.plays[70] = "crash"
        text = brc_live.text(self.play("clash"))
        self.assertIn("Aa, Bb, Dd, Ee are still in the guild, and no seed is left whose world would take them out: "
                      "`guild uninvite` does, in the dojo's next world", text)
        self.assertNotIn("the next world of this reading", text)

    # The dojo's own config while the lab's character is mod-leeroy's owner (Codex on #881; the PM's ruling, 2026-12-31)

    ORIGINAL = LIKE_LIVE["modules/mod_leeroy.conf"].replace("\n", "\r\n").encode() + b"# SENTINEL of the dojo's\r\n"
    LENT = ORIGINAL.replace(b"HumanGuid = 5000", b"HumanGuid = 1003")

    @property
    def conf(self):
        return self.root / "configs/modules/mod_leeroy.conf"

    def clash(self, name="clash", **kw):
        """A call on the config as it lies there. `self.said` is what it logs."""
        self.said = getattr(self, "said", [])
        return brc_live.run(self.layout, name, log=self.said.append, **kw)

    def state(self, out):
        return json.loads((out / "state.json").read_text(encoding="utf-8"))

    def tree(self):
        return {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

    def back_to(self, tree):
        """All files as they were as somebody killed the runner, and the world stopped by hand since."""
        for path in [path for path in self.root.rglob("*") if path.is_file() and path not in tree]:
            path.unlink()
        for path, data in tree.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.running, self.lab.party, self.lab.leaving = False, None, None

    def watched(self, look):
        """A whole clash reading, with a look before and after each file that is put in place, each command to the lab
        and each poll."""
        self.like("like-live")
        self.conf.write_bytes(self.ORIGINAL)
        replace, command, sleep = os.replace, self.lab.command, self.clock.on_sleep

        def looking(act):
            def acted(*args):
                look()
                done = act(*args)
                look()
                return done
            return acted
        self.lab.command, self.clock.on_sleep = looking(command), looking(sleep)
        try:
            with patch.object(os, "replace", looking(replace)):
                return self.clash()
        finally:
            self.lab.command, self.clock.on_sleep = command, sleep

    def killed(self, seed=69):
        """The folder of a reading whose runner was killed in the middle of that seed's run."""
        kept = []

        def look():
            party = self.lab.party or dict(seed=None, polls=0)
            if not kept and self.conf.read_bytes() == self.LENT and (party["seed"], party["polls"]) == (seed, 3):
                kept.append(self.tree())
        self.watched(look)
        self.back_to(kept[0])
        [out] = self.mine()
        return out

    def goes_on(self, out):
        try:
            return self.clash(resume=out, reason="the runner was killed")
        except LayoutError as error:
            self.fail(f"refused: {error}")

    def held_up(self, out, *words, name="clash", **kw):
        """The call is refused, and neither the config nor the state nor a world has moved."""
        before, starts = (self.conf.read_bytes(), (out / "state.json").read_bytes()), self.starts
        with self.assertRaises((LayoutError, sets.world.WorldError)) as caught:
            self.clash(name, **kw)
        for word in words:
            self.assertIn(word, str(caught.exception))
        self.assertEqual((self.conf.read_bytes(), (out / "state.json").read_bytes()), before)
        self.assertEqual(self.starts, starts)

    def test_a_runner_killed_at_any_step_of_it_goes_on_with_the_config_as_it_was(self):
        """The copy written, the state naming it, the config changed, the realm told, the config back, the state
        clear."""
        steps = {}

        def look():
            for out in self.mine():
                state = self.state(out) if (out / "state.json").is_file() else {}
                kept = tuple(sorted((path.name, path.read_bytes()) for path in out.iterdir() if path.is_file()
                                    and not path.name.startswith(("state.json", "live-report"))))
                at = (self.conf.read_bytes(), kept, bool(state.get("lent")), bool(state.get("guests")),
                      bool((state.get("inflight") or {}).get("record")))
                if at not in steps:
                    steps[at] = self.tree()
        self.watched(look)
        self.assertEqual({conf for conf, *_ in steps}, {self.ORIGINAL, self.LENT})
        seen = {(conf, name, over) for conf, _, name, _, over in steps}
        for step in ((self.ORIGINAL, False, False), (self.ORIGINAL, True, False), (self.LENT, True, False),
                                 (self.LENT, True, True), (self.ORIGINAL, True, True), (self.ORIGINAL, False, True)):
            with self.subTest(step=step):
                self.assertIn(step, seen)
        for n, tree in enumerate(steps.values()):
            with self.subTest(step=n):
                self.back_to(tree)
                if not self.mine() or not (self.mine()[0] / "state.json").is_file():
                    continue
                [out] = self.mine()
                guests = self.state(out)["guests"]
                self.lab.sent.clear()
                starts, report = self.starts, self.goes_on(out)
                self.assertEqual([t["seed"] for t in report["tries"]], [69, 70])
                self.assertEqual(self.conf.read_bytes(), self.ORIGINAL)
                self.assertIsNone(self.state(out).get("lent", "not in the state"))
                if self.starts > starts:
                    self.assertEqual([t.split()[2] for t in self.lab.sent[:len(guests)]], guests)
                    guests = []
                self.assertEqual(report["guests"], guests)

    def test_the_original_is_on_the_disk_and_named_before_the_config_changes(self):
        synced, fsync = [], os.fsync
        found = []

        def look():
            if not found and self.conf.read_bytes() == self.LENT:
                [out] = self.mine()
                lent = self.state(out).get("lent") or {}
                found.append((lent.get("copy") and (out / lent["copy"]).read_bytes(), len(synced) > 0))
        with patch.object(os, "fsync", side_effect=lambda fd: (synced.append(fd), fsync(fd))):
            self.watched(look)
        self.assertEqual(found, [(self.ORIGINAL, True)])

    def test_the_config_comes_back_before_the_checks_and_with_no_world_running_alone(self):
        out = self.killed()
        self.running = True
        self.held_up(out, "stopped", resume=out, reason="x")
        self.assertEqual(self.conf.read_bytes(), self.LENT)
        self.running = False
        with patch.object(brc_live, "check", side_effect=LayoutError("the checks")), self.assertRaises(LayoutError):
            self.clash(resume=out, reason="x")
        self.assertEqual(self.conf.read_bytes(), self.ORIGINAL)

    def test_after_a_kill_in_the_last_run_it_comes_back_though_no_world_does(self):
        out, starts = self.killed(70), self.starts
        report = self.goes_on(out)
        self.assertEqual((self.starts, self.conf.read_bytes(), self.state(out)["lent"]), (starts, self.ORIGINAL, None))
        self.assertEqual([t["seed"] for t in report["tries"]], [69, 70])
        self.assertNotIn("not put back", brc_live.text(report))

    def test_a_config_that_somebody_changed_since_is_left_alone(self):
        out = self.killed()
        for now in (self.LENT + b"Leeroy.More = 1\r\n", self.ORIGINAL + b"Leeroy.More = 1\r\n",
                    self.LENT.replace(b"\r\n", b"\n"), b""):
            with self.subTest(now=now):
                self.conf.write_bytes(now)
                self.held_up(out, str(self.conf), str(out / "mod_leeroy.conf.original"), resume=out, reason="x")

    def test_a_config_provisioned_anew_to_what_it_was_lets_the_reading_go_on(self):
        out = self.killed()
        self.conf.write_bytes(self.ORIGINAL)
        self.assertEqual([t["seed"] for t in self.goes_on(out)["tries"]], [69, 70])

    def test_a_copy_that_is_missing_or_not_whole_is_never_put_in_place(self):
        out = self.killed()
        copy = out / "mod_leeroy.conf.original"
        for left in (None, b"", self.ORIGINAL[:-9]):
            with self.subTest(left=left):
                copy.unlink(missing_ok=True)
                if left is not None:
                    copy.write_bytes(left)
                self.held_up(out, str(self.conf), str(copy), "provision", resume=out, reason="x")
        self.conf.write_bytes(self.ORIGINAL)
        self.goes_on(out)

    def test_the_config_stays_lent_while_a_world_runs_whatever_that_one_was_started_with(self):
        out = self.killed()
        self.running = True
        for refusal in running_worlds(self.layout):
            with self.subTest(refusal), self.assertRaisesRegex(sets.world.WorldError, refusal):
                self.clash(resume=out, reason="the runner was killed")
            self.assertEqual(self.conf.read_bytes(), self.LENT)

    def test_every_other_runner_names_the_folder_that_holds_the_original(self):
        out = self.killed()
        for name in ("clash", "like-live"):
            self.held_up(out, f"{out.name} holds the original", f"brc-live clash --resume {out} --reason", name=name)
        with self.assertRaises(sets.world.WorldError) as caught:
            sets.world.preflight(self.layout)
        self.assertIn(out.name, str(caught.exception))
        self.conf.write_bytes(self.ORIGINAL + b"Leeroy.More = 1\r\n")  # provisioned since: nothing to say
        self.assertEqual(sets.world.preflight(self.layout), {"ok": True})
        (out / "state.json").write_text("{", encoding="utf-8")
        self.assertEqual(sets.world.preflight(self.layout), {"ok": True})

    def test_a_config_that_can_not_be_put_back_is_named_in_the_report_and_comes_back_later(self):
        replace = os.replace

        def held(source, target):
            if Path(target) == self.conf and self.conf.read_bytes() == self.LENT:
                raise PermissionError(13, "another program has it")
            return replace(source, target)
        self.like("like-live")
        self.conf.write_bytes(self.ORIGINAL)
        write = Path.write_bytes
        with patch.object(os, "replace", held), patch.object(Path, "write_bytes", lambda path, data: held(
                path, path) if path == self.conf else write(path, data)):
            report = self.clash()
        self.assertIn("another program has it", report["error"])
        self.assertEqual((len(report["tries"]), self.conf.read_bytes()), (1, self.LENT))
        self.assertIn("modules/mod_leeroy.conf was not put back: it may still name the lab's character as mod-leeroy's "
                      "owner, and --resume puts the original back", brc_live.text(report))
        [out] = self.mine()
        report = self.goes_on(out)
        self.assertEqual(([t["seed"] for t in report["tries"]], self.conf.read_bytes()), ([69, 70], self.ORIGINAL))
        self.assertNotIn("not put back", brc_live.text(report))

    def test_a_program_that_reads_the_config_for_a_moment_holds_nothing_up(self):
        replace, refused = os.replace, []

        def busy(source, target):
            if Path(target) == self.conf and len(refused) < 2:
                refused.append(target)
                raise PermissionError(13, "another program has it")
            return replace(source, target)
        self.like("like-live")
        with patch.object(os, "replace", busy):
            report = self.clash()
        self.assertEqual((len(refused), report.get("error"), len(report["tries"])), (2, None, 2))

    def test_a_config_changed_while_a_run_plays_is_left_alone_too(self):
        def look():
            if self.conf.read_bytes() == self.LENT and self.lab.party["polls"] == 3:
                self.conf.write_bytes(self.LENT + b"Leeroy.More = 1\r\n")
        report = self.watched(look)
        self.assertEqual(self.conf.read_bytes(), self.LENT + b"Leeroy.More = 1\r\n")
        self.assertIn(str(self.conf), report["error"])
        self.assertFalse(self.running)

    def test_the_copy_stays_in_its_folder_and_in_no_log_and_no_report(self):
        out = self.killed()
        self.goes_on(out)
        holding = [path.relative_to(self.root).as_posix() for path, data in self.tree().items() if b"SENTINEL" in data]
        self.assertEqual(sorted(holding), ["configs/modules/mod_leeroy.conf",
                                           f"data/runs/{out.name}/mod_leeroy.conf.original"])
        self.assertNotIn("SENTINEL", "\n".join(self.said))

    # Whose folder it is

    def test_neither_the_sets_nor_the_rounds_take_its_folder_for_their_own(self):
        out = Path(self.play()["out"])
        self.layout.rules_overlay = "dungeon-gate"
        self.assertEqual(sets._stim_runs(self.layout, sets.BRC, self.source), [])
        for take in (lambda: sets.run(self.layout, sets.BRC, resume=out, log=lambda _: None),
                     lambda: sets._rejudge(self.layout, sets.BRC, out),
                     lambda: brc_rounds.run(self.layout, resume=out, reason="x", log=lambda _: None)):
            with self.assertRaises(LayoutError):
                take()
        self.assertIsNone(brc_rounds._launched(out))
        self.assertIn(brc_live.NOTICE,
                      brc_live.text(json.loads((out / "live-report.json").read_text(encoding="utf-8"))))
        self.assertEqual(len(brc.BOSSES), 5)


class CommandTest(unittest.TestCase):
    def call(self, *argv, **report):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        with patch.object(cli, "load", return_value="layout"), contextlib.redirect_stdout(io.StringIO()) as printed, \
                patch.object(brc_live, "run", return_value=dict(left=[]) | report) as run, \
                patch.object(brc_live, "write", return_value=dict(left=[]) | report) as write, \
                patch.object(brc_live, "text", return_value="told\n"):
            code = cli.run(parser.parse_args(["realm", "--layout", "L", "brc-live", *argv]))
        return run, write, code, printed.getvalue()

    def test_it_plays_one_reading_and_reads_a_folder_again(self):
        run, write, code, printed = self.call("clash", "--resume", "D", "--reason", "why")
        run.assert_called_once_with("layout", "clash", resume=Path("D"), reason="why")
        self.assertEqual((write.called, code, printed), (False, 0, "told\n"))
        run, write, _, _ = self.call("clash", "--report", "D")
        write.assert_called_once_with(Path("D"))
        self.assertFalse(run.called)

    def test_a_seed_left_or_an_error_is_exit_code_1_and_no_seed_can_be_typed(self):
        self.assertEqual((self.call("clash", left=[70])[2], self.call("clash", error="x")[2]), (1, 1))
        for argv in ((), ("karsh",), ("clash", "--seeds", "69")):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.call(*argv)


if __name__ == "__main__":
    unittest.main()
