"""`realm full-run`: one run of a dungeon from its entrance to its end, for a person to read and no gate. It plays with
the sets' own checks, world and one-run plan (test_sets' fixture), and says what dungeon-clear's record holds."""

import argparse
import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_sets
from leeroy_dojo.realm import brc_control, brc_live, brc_rounds, cli, full_run, patrolrez_run, sets
from leeroy_dojo.realm.layout import LayoutError

# SetsTest's realm, runner and helpers without its tests, which a subclass would run again.
Fixture = type("Fixture", (unittest.TestCase,), {name: value for name, value in vars(test_sets.SetsTest).items()
                                                 if not name.startswith("test_")})
PARTY = [dict(name="Ydiir", **{"class": "druid"}, role="tank"), dict(name="Onges", **{"class": "priest"}, role="heal"),
         dict(name="Uinil", **{"class": "rogue"}, role="dps")]
KILLS = [dict(t=134, entry=0, name="objective", via="anchor"), dict(t=754, entry=43438, name="Corborus", via="mask")]
STEPS = [dict(t=7, state="moving", detail="En route to Corborus."), dict(t=1301, state="moving",
                                                                         detail="En route to Slabhide.")]
# The fields of a real record (schema 14) that the report reads.
LOST = dict(comp=PARTY, bossRoster=["Corborus", "Slabhide"], bossTimeline=KILLS, bossesKilled=3, bossesTotal=6,
            durationS=1330, result="wipe", failReason="party wiped to trash: Rock Borer", disableReason="",
            statusTimeline=STEPS, stallAtEnd="",
            deaths=[dict(t=711, name="Onges", opponent="", opponentEntry=0, onBoss=False),
                    dict(t=1329, name="Uinil", opponent="Rock Borer", opponentEntry=42845, onBoss=False)],
            finalTankPos=dict(map=725, x=1150.26, y=880.5, z=284.96))
WON = dict(LOST, bossTimeline=[*KILLS, dict(t=1300, entry=43214, name="Slabhide", via="mask")], bossesKilled=6,
           result="success", failReason="", deaths=[])


class FullRunTest(Fixture):
    def setUp(self):
        super().setUp()
        self.dc.rested["tp-1"] = dict(LOST)

    def play(self, seed=101):
        report = full_run.run(self.layout, self.table, seed, log=lambda _: None)
        self.assertFalse(self.running, "its world is still up")
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk, json.loads(json.dumps(report)))
        self.assertEqual((Path(report["out"]) / "report.txt").read_text(encoding="utf-8"), full_run.text(report))
        return report

    def test_it_plays_the_seed_at_set_a_s_level_and_gear_and_needs_no_stimuli(self):
        report = self.play(seed=107)
        self.assertEqual(self.starts(), [".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 quality=epic "
                                         "seed=107"])
        self.assertTrue(report["ok"], report)
        self.assertEqual((report["dungeon"], report["seed"], report["level"], report["ilvl"]), ("brc", 107, 82, 245))
        self.assertEqual(report["source"], self.state_of(report)["source"])

    def test_the_sets_and_the_rounds_never_take_its_folder_for_their_own(self):
        report = self.play()
        folder = Path(report["out"])
        self.assertRegex(folder.name, r"^\d{8}_\d{6}-brc-full-[0-9a-f]{8}$")
        self.assertEqual(report["kind"], "dojo-brc-full")
        self.assertEqual(sets.attempts(self.layout, self.table, folder / "none", report["source"]), [])
        self.assertIsNone(brc_rounds._launched(folder))
        self.assertIn("not a gate", full_run.text(report).splitlines()[0])

    def test_its_first_line_says_the_one_place_where_it_counts(self):
        """The owner's shorter rule (2027-01-01) asks for three clears by groups of bots. Nothing else may read one."""
        report = self.play()
        for key in ("tjs", "sc", "tott"):
            with self.subTest(key):
                first = full_run.text({**report, "dungeon": key}).splitlines()[0]
                self.assertIn("one of the three clears of the owner's shorter rule, and nowhere else", first)
                self.assertIn("no set and no gate of a set may read it", first)
                self.assertNotIn("no gate may read it", first)

    def test_a_dungeon_outside_the_shorter_rule_keeps_the_plain_first_line(self):
        """The release check only names Blackrock Caverns' full runs; none of them is a clear."""
        report = self.play()
        self.assertEqual(report["dungeon"], "brc")
        for key in ("brc", "a later one"):
            with self.subTest(key):
                self.assertEqual(full_run.text({**report, "dungeon": key}).splitlines()[0],
                                 "This is one full run for a person to read, not a gate: no gate may read it.")

    def test_no_story_is_forced_and_no_party_refused(self):
        """The Jade Serpent's sets choose the Lorewalker's story and refuse some healers; here the instance chooses, as
        it does on live."""
        self.tjs()
        report = self.play()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.forces_and_starts(), [".dc test plan start tjs total=1 concurrent=1 level=86 ilvl=308 "
                                                    "quality=epic seed=101"])

    def test_a_lost_run_says_which_bosses_fell_who_died_and_where_it_stopped(self):
        report = self.play()
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["run"], dict(
            cleared=False, result="wipe", why="party wiped to trash: Rock Borer", seconds=1330,
            bosses=[dict(name="Corborus", at=754), dict(name="Slabhide", at=None)], steps=[3, 6],
            deaths=[dict(at=711, who="priest heal", fighting=""),
                    dict(at=1329, who="rogue dps", fighting="Rock Borer")], regrouped=[],
            last="En route to Slabhide.", stall="", tank=dict(map=725, x=1150.3, y=880.5, z=285.0)))
        self.assertEqual(full_run.text(report).splitlines()[1:], [
            f"Test full run, seed 101, level 82, item level 245: NOT cleared, 1 of 2 bosses, 22:10 ({report['out']})",
            "     Corborus: 12:34", "     Slabhide: not beaten", "     steps: 3 of 6",
            "     ended: wipe, party wiped to trash: Rock Borer", "     last: En route to Slabhide.",
            "     tank: map 725, 1150.3 880.5 285.0", "     deaths: 2", "       11:51 priest heal",
            "       22:09 rogue dps, while fighting Rock Borer"])

    def test_a_cleared_run_says_so(self):
        self.dc.rested["tp-1"] = dict(WON)
        report = self.play()
        self.assertTrue(report["ok"] and report["run"]["cleared"], report)
        self.assertEqual(full_run.text(report).splitlines()[1:], [
            f"Test full run, seed 101, level 82, item level 245: cleared, 2 of 2 bosses, 22:10 ({report['out']})",
            "     Corborus: 12:34", "     Slabhide: 21:40", "     steps: 6 of 6", "     ended: success",
            "     last: En route to Slabhide.", "     tank: map 725, 1150.3 880.5 285.0", "     deaths: 0"])

    def test_a_run_whose_group_regrouped_is_no_clear_though_every_boss_died(self):
        """It gave up its dead and began again at the entrance, so the group didn't get through (PM, 2027-01-01)."""
        self.dc.rested["tp-1"] = dict(WON, schema=15, regroups=[dict(t=900, entry=43214), dict(t=600, entry=43438)])
        report = self.play()
        self.assertTrue(report["ok"], report)
        self.assertEqual((report["run"]["cleared"], report["run"].get("regrouped")), (False, [600, 900]))
        self.assertIn("item level 245: 2 of 2 bosses dead, but the group regrouped at 10:00, 15:00, so it does NOT "
                      "count as a clear, 22:10", self.head(report))
        self.assertIn("     regrouped: at 10:00, 15:00", full_run.text(report).splitlines())
        for key in full_run.COUNTED:
            self.assertIn("Cleared without a regroup, it counts as one of the three clears",
                          full_run.text({**report, "dungeon": key}).splitlines()[0])

    def test_one_that_hides_whether_its_group_regrouped_is_no_clear_either(self):
        for name, hidden in (("missing", {}), ("null", dict(regroups=None)), ("no list", dict(regroups=3)),
                             ("no time", dict(regroups=[dict(entry=43438)])),
                             ("after its end", dict(regroups=[dict(t=9999, entry=43438)]))):
            with self.subTest(name):
                self.setUp()
                self.dc.rested["tp-1"] = dict(WON, schema=15, **hidden)
                report = self.play()
                self.assertTrue(report["ok"], report)
                self.assertEqual((report["run"]["cleared"], report["run"].get("regrouped")), (False, None))
                self.assertIn("2 of 2 bosses dead, but it is not known whether the group regrouped, so it does NOT "
                              "count as a clear, 22:10", self.head(report))
                self.assertIn("     regrouped: not known", full_run.text(report).splitlines())

    def test_a_record_that_names_no_regroup_or_is_older_than_the_regroup_is_a_clear_as_before(self):
        for name, its in (("older", dict(schema=14)), ("none", dict(schema=15, regroups=[]))):
            with self.subTest(name):
                self.setUp()
                self.dc.rested["tp-1"] = dict(WON, **its)
                report = self.play()
                self.assertEqual((report["run"]["cleared"], report["run"].get("regrouped")), (True, []))
                self.assertIn("item level 245: cleared, 2 of 2 bosses, 22:10", self.head(report))
                self.assertNotIn("     regrouped", full_run.text(report))

    def test_a_lost_run_names_its_regroup_too(self):
        self.dc.rested["tp-1"] = dict(LOST, schema=15, regroups=[dict(t=600, entry=43438)])
        report = self.play()
        self.assertIn("item level 245: NOT cleared, 1 of 2 bosses, 22:10", self.head(report))
        self.assertIn("     regrouped: at 10:00", full_run.text(report).splitlines())

    def test_a_run_that_was_switched_off_or_stood_still_says_why(self):
        self.dc.rested["tp-1"] = dict(LOST, result="disabled", failReason="", disableReason="no path to Slabhide",
                                      stallAtEnd="stood 300 s")
        report = self.play()
        self.assertEqual((report["run"]["why"], report["run"]["stall"]), ("no path to Slabhide", "stood 300 s"))
        self.assertIn("     ended: disabled, no path to Slabhide, stood 300 s", full_run.text(report).splitlines())

    def test_a_kill_the_roster_does_not_know_is_listed_too(self):
        """dungeon-clear writes it with no entry, as it does an objective; only its `via` tells the two apart."""
        unknown = dict(t=800, entry=0, name="encounter #4", via="mask")
        self.dc.rested["tp-1"] = dict(LOST, bossTimeline=[*KILLS, unknown])
        report = self.play()
        self.assertEqual(report["run"]["bosses"], [dict(name="Corborus", at=754), dict(name="Slabhide", at=None),
                                                   dict(name="encounter #4", at=800)])
        self.assertIn("     encounter #4: 13:20", full_run.text(report).splitlines())

    def test_a_tank_that_was_not_found_has_no_spot(self):
        self.dc.rested["tp-1"] = dict(LOST, finalTankPos=dict(map=0, x=0.0, y=0.0, z=0.0))
        report = self.play()
        self.assertIsNone(report["run"]["tank"])
        self.assertIn("     tank: not found", full_run.text(report).splitlines())

    def test_a_seed_of_a_registered_plan_is_refused_before_anything_starts(self):
        for seed in (1, 58, 100):
            with self.subTest(seed=seed), self.assertRaisesRegex(LayoutError, "registered plans; take 101 or higher"):
                full_run.run(self.layout, self.table, seed, log=lambda _: None)
        self.assertEqual((self.calls, list((self.root / "data/runs").iterdir())), ([], []))

    def test_every_registered_seed_in_the_code_is_below_its_first(self):
        registered = {
            "sets": [seed for table in sets.TABLES.values() for spec in table.specs for seed in spec.seeds()],
            "rounds": [seed for plan in brc_rounds.PLANS.values() for part in plan for seed in part.seeds],
            "readings": [seed for reading in brc_live.READINGS.values() for seed in reading.seeds],
            "controls": [seed for control in brc_control.CONTROLS for seed in control.seeds],
            "patrol": [patrolrez_run.SEED]}
        for name, seeds in registered.items():
            with self.subTest(name):
                self.assertTrue(seeds)
                self.assertLess(max(seeds), full_run.FIRST_SEED)

    def test_the_sets_own_checks_refuse_it(self):
        self.running = True
        with self.assertRaisesRegex(sets.world.WorldError, "stopped dedicated dojo realm"):
            full_run.run(self.layout, self.table, 101, log=lambda _: None)
        self.assertEqual(list((self.root / "data/runs").iterdir()), [])
        self.running = False

    def test_the_owner_in_the_game_keeps_it_from_starting(self):
        self.live = ["owner online"]
        report = self.play()
        self.assertEqual((report["ok"], report["paused"], report["run"]), (False, "owner online", None))
        self.assertNotIn(("start",), self.calls)
        self.assertEqual(full_run.text(report).splitlines()[1:], [
            f"Test full run, seed 101, level 82, item level 245: NOT played ({report['out']})",
            "     paused: owner online"])

    def test_a_world_that_dies_under_it_leaves_no_result(self):
        self.dc.crash = {101}
        report = self.play()
        self.assertEqual((report["ok"], report["run"]), (False, None))
        self.assertIn("the world ended by itself", report["error"])
        self.assertIn("s1", report["error"])  # where its last log is
        [entry] = self.state_of(report)["runs"]
        self.assertEqual((entry["seed"], entry["crashed"], "pending" in entry), (101, True, False))

    def test_a_world_that_dies_with_the_record_keeps_the_reading_and_the_error(self):
        self.dc.fall = {101}
        report = self.play()
        self.assertIn("the world ended by itself", report["error"])
        self.assertEqual((report["ok"], report["run"]["result"]), (False, "wipe"))

    def test_a_plan_that_never_launches_is_no_run(self):
        self.dc.refuse = {101: 1}
        report = self.play()
        self.assertEqual((report["ok"], report["run"]), (False, None))
        self.assertIn("ended with no launch", report["error"])
        self.assertEqual(self.state_of(report)["runs"], [])
        self.assertEqual(len(self.starts()), 1)  # it plays one plan and never tries again by itself

    def test_a_group_that_never_stood_ready_played_no_run(self):
        """Its record is whole and names no boss; at a late stage the sets count it as lost, but nobody played."""
        for stage in (test_sets.LOGIN, test_sets.DEAD):
            with self.subTest(stage=stage[0]):
                self.setUp()
                self.dc.rested["tp-1"] = dict(LOST, deaths=[], bossRoster=[], bossTimeline=[], statusTimeline=[],
                                              bossesTotal=0)
                self.dc.setup, self.dc.stages = {101: [[]]}, {101: stage}
                report = self.play()
                self.assertEqual((report["ok"], report["run"]), (False, None))
                self.assertIn(f"its group never stood ready ({stage[0]}: {stage[1]})", report["error"])
                self.assertIn("no result", full_run.text(report).splitlines()[1])

    def test_a_run_past_the_runner_s_own_limit_says_so(self):
        self.dc.hang = {101}
        report = self.play()
        self.assertEqual((report["ok"], report["manual"], report["run"]["result"]), (True, True, "wipe"))
        self.assertIn("     stopped by the runner after 60 minutes", full_run.text(report).splitlines())

    def test_a_run_that_leaves_no_record_says_so(self):
        self.dc.hang, self.dc.slow_stop = {101}, {"tp-1"}
        report = self.play()
        self.assertEqual((report["ok"], report["manual"], report["run"]), (False, True, None))
        self.assertEqual(report["error"], "dungeon-clear wrote no record of the run")

    def test_a_group_in_other_gear_is_read_all_the_same_with_the_fault_beside_it(self):
        self.dc.blue = {101}
        report = self.play()
        self.assertFalse(report["ok"])
        self.assertIn("gearQuality", report["error"])
        self.assertEqual(report["run"]["seconds"], 1330)
        self.assertIn(f"     error: {report['error']}", full_run.text(report).splitlines())
        self.assertIn("no result (error), the record says: NOT cleared, 1 of 2 bosses, 22:10", self.head(report))

    def test_ctrl_c_right_after_the_record_is_no_result_since_nobody_checked_the_group(self):
        self.dc.blue, tick = {101}, self.dc.tick

        def cut():
            tick()
            if self.dc.plans["tp-1"]["done"]:
                raise KeyboardInterrupt
        self.dc.tick = cut
        report = self.cut_off()
        self.assertEqual((report["ok"], report["error"]), (False, "cut off by Ctrl+C"))
        self.assertEqual(report["run"]["seconds"], 1330)
        self.assertIn("no result (error), the record says: NOT cleared,", self.head(report))

    def test_a_run_the_guard_held_is_void(self):
        self.held_at_end(dict(void=[dict(reason="wow", at="x", tries=[dict(plan="tp-1", set="A", seed=101,
                                                                          state="launched")])]))
        report = self.play()
        self.assertEqual((report["ok"], report["void"], report["run"]["result"]), (False, "wow", "wipe"))
        self.assertIn("     void: held by the machine's guard (wow)", full_run.text(report).splitlines())
        self.assertIn("no result (void), the record says: NOT cleared, 1 of 2 bosses, 22:10", self.head(report))

    def test_a_held_run_that_cleared_is_no_cleared_run(self):
        self.dc.rested["tp-1"] = dict(WON)
        self.held_at_end(dict(void=[dict(reason="wow", at="x", tries=[dict(plan="tp-1", set="A", seed=101,
                                                                          state="launched")])]))
        self.assertIn("item level 245: no result (void), the record says: cleared,", self.head(self.play()))

    def test_a_guard_s_file_nobody_can_read_leaves_the_run_open(self):
        self.held_at_end(dict(void="?"))
        report = self.play()
        self.assertFalse(report["ok"])
        self.assertIn("guard-void.json", report["error"])

    def test_a_record_that_is_there_but_not_whole_is_never_a_result(self):
        for name, broken in (("bossTimeline", None), ("deaths", "3"), ("durationS", None), ("finalTankPos", {}),
                             ("comp", [dict(role="heal")]), ("bossTimeline", [dict(t=1)]),
                             ("bossTimeline", [dict(KILLS[1], t=None)]), ("bossTimeline", [dict(KILLS[1], t="754")]),
                             ("deaths", [dict(LOST["deaths"][0], t=None)])):
            with self.subTest(name=name, broken=broken):
                self.setUp()
                self.dc.rested["tp-1"] = {**LOST, name: broken}
                report = self.play()
                self.assertEqual((report["ok"], report["run"]), (False, None))
                self.assertIn("its record can't be read", report["error"])
                [entry] = self.state_of(report)["runs"]
                self.assertEqual(entry["record"][name], broken)  # kept for a person

    def test_records_nobody_can_open_leave_a_report_that_says_so(self):
        find, stopped = sets.find_record, []

        def locked(layout, plan):
            if not self.running:
                stopped.append(plan)
                raise PermissionError("dc_testruns.jsonl is locked")
            return find(layout, plan)
        with patch.object(sets, "find_record", side_effect=locked):
            report = self.play()
        self.assertEqual((report["ok"], report["run"], bool(stopped)), (False, None, True))
        self.assertIn("dc_testruns.jsonl is locked", report["error"])
        self.assertFalse(any("pending" in run for run in self.state_of(report)["runs"]))

    def test_a_stop_that_fails_is_no_clean_run(self):
        def refuse(layout, log=print):
            self.running = False
            raise sets.world.WorldError("no answer")
        self.patches["stop"].stop()
        with patch.object(sets.world, "stop", side_effect=refuse):
            report = self.play()
        self.patches["stop"].start()
        self.assertEqual((report["ok"], report["run"]["result"]), (False, "wipe"))
        self.assertIn("no answer", report["shutdown_error"])
        self.assertIn("no result (shutdown error), the record says: NOT cleared,", self.head(report))

    def test_ctrl_c_stops_the_world_and_writes_the_report(self):
        def cut():
            raise KeyboardInterrupt
        self.dc.tick = cut
        report = self.cut_off()
        self.assertEqual((report["ok"], report["run"], report["error"]),
                         (False, None, "cut off by Ctrl+C; dungeon-clear wrote no record of the run"))
        self.assertFalse(any("pending" in run for run in self.state_of(report)["runs"]))

    def test_ctrl_c_before_the_launch_says_so_too(self):
        def cut():
            raise KeyboardInterrupt
        self.dc.idle, self.dc.tick = {101: 1}, cut
        report = self.cut_off()
        self.assertEqual((report["ok"], report["error"]), (False, "cut off by Ctrl+C; no run launched"))
        [fault] = self.state_of(report)["faults"]
        self.assertEqual((fault["plan"], fault["why"]), ("tp-1", report["error"]))

    def head(self, report):
        return full_run.text(report).splitlines()[1]

    def cut_off(self):
        """The report of a run that Ctrl+C ends."""
        with self.assertRaises(KeyboardInterrupt):
            full_run.run(self.layout, self.table, 101, log=lambda _: None)
        self.assertFalse(self.running)
        [folder] = (self.root / "data/runs").iterdir()
        return json.loads((folder / "report.json").read_text(encoding="utf-8"))

    def held_at_end(self, doc):
        """The guard's file, written while the run is under way."""
        def stop(layout, log=print):
            [folder] = (self.root / "data/runs").iterdir()
            (folder / "guard-void.json").write_text(json.dumps(doc), encoding="utf-8")
            self.running = False
        self.patches["stop"].stop()
        patch.object(sets.world, "stop", side_effect=stop).start()


class CliTest(unittest.TestCase):
    def call(self, *argv, report=None):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()), \
                patch.object(cli, "load", return_value="layout"), \
                patch.object(full_run, "run", return_value=report) as run, \
                patch.object(full_run, "text", return_value="what it says\n"):
            code = cli.run(parser.parse_args(["realm", "--layout", "L", "full-run", *argv]))
        return code, printed.getvalue(), run

    def test_it_plays_a_table_s_dungeon_with_the_seed_and_prints_the_report(self):
        for ok, code in ((True, 0), (False, 1)):
            got, printed, run = self.call("--dungeon", "sc", "--seed", "101", report=dict(ok=ok))
            self.assertEqual((got, printed), (code, "what it says\n"))
            run.assert_called_once_with("layout", sets.STONECORE, 101)

    def test_it_asks_for_both(self):
        for argv in (("--dungeon", "sc"), ("--seed", "101"), ("--dungeon", "nowhere", "--seed", "101")):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                self.call(*argv)


if __name__ == "__main__":
    unittest.main()
