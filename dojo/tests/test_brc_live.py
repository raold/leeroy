"""`realm brc-live`: the readings between Blackrock Caverns' sets and its release. Its rules are tested on lines alone, its
session on the diagnosis' fake realm (test_brc_diag) with a lab of its own. No server, database or model runs."""

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_brc_diag as diag
from leeroy_dojo.realm import brc, brc_live, brc_rounds, cli, sets
from leeroy_dojo.realm.layout import LayoutError
from test_brc_diag import made, party, pull_lines, state_line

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


def mana(engage, lowest, alive=True):
    """The healer's member fields with this much mana."""
    return {t: party(m2=f"{100 if alive else 0:.2f}/{value:.2f}/20.00") for t, value in ((0, engage), (5000, lowest))}


class TableTest(unittest.TestCase):
    def test_the_seeds_are_the_registered_ones_and_nobody_else_s(self):
        self.assertEqual({name: (r.overlay, r.seeds) for name, r in brc_live.READINGS.items()},
                         {"corla-human": ("dungeon-gate-lab", (61, 62, 63, 64, 65)), "like-live": ("like-live", (66, 67, 68)),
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
        return brc_live.corla(list(lines))

    def test_her_first_pull_says_how_the_try_ended(self):
        for result, want in (("kill", "won"), ("wipe", "lost"), ("reset", "lost"), ("lost", "lost"), ("unknown", None)):
            with self.subTest(result=result):
                self.assertEqual(self.read(*pull_lines("corla", 7, result))["came_to"], want)
        self.assertEqual(self.read(*pull_lines("corla", 7, "wipe"), *pull_lines("corla", 7, "kill", number=2))["came_to"], "lost")

    def test_without_a_readable_first_pull_nobody_can_tell(self):
        lines = pull_lines("corla", 7)
        for name, kept in (("none", []), ("no end line", lines[:-1]), ("garbled", [*lines[:-1], made(lines[-1], ms="x")]),
                           ("another boss", pull_lines("karsh", 7)), ("the second alone", pull_lines("corla", 7, number=2))):
            with self.subTest(name):
                self.assertIsNone(self.read(*kept)["came_to"])

    def test_it_shows_the_length_and_what_became_of_the_zealots(self):
        found = self.read(*pull_lines("corla", 7, ms=95000), made(diag.MECH, instance=7))
        self.assertEqual((found["ms"], found["evolved"], found["unbeamed_s"]), (95000, 2, 9))

    def test_three_losses_hold_the_release_and_open_ones_leave_it_undecided(self):
        waits, on = brc_live.WAITS, brc_live.GOES_ON
        for text, want in (("lll", waits), ("lllww", waits), ("wwwll", on), ("wwwww", on), ("www", on), ("wwllo", None),
                           ("wwwlo", on), ("ll", None), ("", None), ("ooo", None)):
            with self.subTest(text=text):
                self.assertEqual(brc_live.corla_answer([dict(w="won", l="lost", o=None)[c] for c in text]), want)


class ManaTest(unittest.TestCase):
    def read(self, result="wipe", engage=80, lowest=40, death=45000, alive=True, late=None, low=15):
        m = mana(engage, lowest, alive)
        lines = [state_line("romogg", 0, "engage", m=m[0]), state_line("romogg", 5000, m=m[5000])]
        if late is not None:
            lines.append(state_line("romogg", 60000, m=mana(late, late)[0]))
        tail = pull_lines("romogg", 77, result)[-3:]
        lines += [made(diag.DEATH, instance=77, boss="romogg", at_ms=death), tail[-1]]
        [found] = brc_live.mana(lines, low)
        return found

    def test_it_reads_the_healer_at_the_engage_and_the_lowest_before_the_first_death(self):
        found = self.read(engage=80, lowest=40, late=3)
        self.assertEqual((found["boss"], found["engage"], found["lowest"], found["short"]), ("romogg", 80, 40, False))

    def test_a_loss_is_one_through_mana_where_it_fell_below_what_the_bots_call_low(self):
        """A start below the judged 65 % is only shown: on 2026-12-24 a healer began at 64.02 %, never fell below 61.55 % and
        lost."""
        for engage, lowest, short in ((64.02, 61.55, False), (80, 14.9, True), (80, 15, False), (14, 14, True)):
            with self.subTest(engage=engage, lowest=lowest):
                self.assertEqual(self.read(engage=engage, lowest=lowest)["short"], short)
                self.assertFalse(self.read("kill", engage, lowest)["short"])
        self.assertEqual([self.read(lowest=14, low=low)["short"] for low in (10, 20)], [False, True])

    def test_the_start_is_the_line_that_says_so_however_late_it_came(self):
        """At Rom'ogg it came 153 to 981 ms into the pull (the diagnosis of 2026-12-24)."""
        tail = pull_lines("romogg", 77, "wipe")[-1]
        [found] = brc_live.mana([state_line("romogg", 981, "engage", m=mana(64.02, 0)[0]), tail], 15)
        self.assertEqual((found["engage"], found["lowest"]), (64.02, 64.02))
        [found] = brc_live.mana([state_line("romogg", 0, "tick", m=mana(64.02, 0)[0]), tail], 15)
        self.assertEqual((found["engage"], found["lowest"]), (None, 64.02))

    def test_a_dead_healer_s_mana_is_no_reading_and_no_reading_is_not_enough_mana(self):
        found = self.read(alive=False)
        self.assertEqual((found["engage"], found["lowest"], found["short"]), (None, None, None))


class ManaAnswerTest(unittest.TestCase):
    """PM, 2026-12-30: one such pull is enough, and one that nobody can read is named and counts neither way."""

    def answer(self, *shorts, left=(), why=None):
        pulls = [dict(boss="corla", pull=n, short=short) for n, short in enumerate(shorts, 1)]
        return brc_live._answer(brc_live.READINGS["like-live"], [dict(seed=66, why=why, pulls=pulls)], list(left))

    def test_one_pull_is_enough_and_gives_live_the_judged_rest_settings(self):
        for left in ((), (67, 68)):
            said = self.answer(False, True, None, left=left)
            self.assertIn(brc_live.SHORT_OF_MANA, said)
            self.assertIn("seed 66 corla pull 2", said)
            self.assertIn("live gets the judged rest settings", said)

    def test_a_pull_nobody_can_read_is_named_and_counts_neither_way(self):
        self.assertEqual(self.answer(False, False), brc_live.MANA_HELD)
        said = self.answer(False, None)
        self.assertTrue(said.startswith(brc_live.MANA_HELD), said)
        self.assertIn("not known for seed 66 corla pull 2", said)

    def test_there_is_no_answer_while_a_seed_is_left_or_a_run_says_nothing(self):
        self.assertIsNone(self.answer(False, left=(68,)))
        self.assertIsNone(self.answer(False, why="the server went down or hung under it"))


class ClashTest(unittest.TestCase):
    """Written down before the first run (PM 2026-12-30): which lines prove that mod-leeroy's rules were on, and which show
    that they moved someone or cut a cast while a boss was up."""

    def read(self, inside=(), outside=(), rules=(), proof=AWARE):
        start = [*proof, *outside, state_line("corla", 0, "engage", 7)]
        end = pull_lines("corla", 7)[-1]
        server = "\n".join([*start, *inside, end, *outside]) + "\n"
        bots = "\n".join(rules) + "\n" if rules else ""
        first = len("\n".join(start)) + 1
        marks = [[0, 0, 0], [5, first, 0], [10, len(server), len(bots)]]
        return brc_live.clashes(server.encode(), bots.encode(), marks, 7, set(BOTS.values()))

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
        self.assertEqual(self.read(outside=[MOVED, "group_rez_cast guid=1002 target=1004"])["found"], [])

    def test_the_dungeon_s_own_rules_of_those_seconds_stand_beside_it(self):
        rules = ["brc_beam_way instance=7 bot=1002 post=1", "brc_beam_way instance=8 bot=1", "brc_escape_start instance=7 bot=1"]
        [one] = self.read([MOVED, made(diag.BEAM, instance=7)], rules=rules)["found"]
        self.assertEqual(one["beside"], {"brc_beam_way": 1, "brc_escape_start": 1, "dojo_brc_beam": 1})


class Lab:
    """dungeon-clear's lab over RA, beside the fake realm. `plays[seed]`: how Corla's pull ends, or `crash`, `silent` (no
    puppet), `hang` (no record until it is stopped), `same` (the instance of the try before), `refused`."""

    def __init__(self, test):
        self.test, self.plays, self.batches, self.sent, self.env = test, {}, [], [], []
        self.party = self.instance = None
        self.proof = range(100)  # the seeds in whose runs mod-leeroy's rules come on

    def command(self, text):
        self.sent.append(text)
        if found := re.fullmatch(r"\.dc lab run (\S+) seed=(\d+)", text):
            seed = int(found.group(2))
            if self.plays.get(seed) == "refused":
                return f"scenario {found.group(1)}: no dungeon row for map 645"
            self.batches.append(f"lb-{len(self.batches) + 1}")
            self.party = dict(seed=seed, scenario=found.group(1), polls=0, batch=self.batches[-1])
            return f"Lab batch {self.batches[-1]}: 1 run(s) of 1 scenario(s) queued; up to 1 parallel parties"
        if text == ".dc lab stop":
            if self.party and self.plays.get(self.party["seed"]) == "hang":
                self.record("stopped")
            self.party = None
            return "Lab stopped: 0 queued run(s) dropped, 1 party(ies) stopping"
        if text == ".reload config" and self.party and self.party["seed"] in self.proof:
            conf = (self.test.layout.configs / "modules/mod_leeroy.conf").read_text(encoding="utf-8")
            if "Leeroy.HumanGuid = 1003" in conf:
                self.test.log("Server.log", *AWARE)
        return ""

    def record(self, end):
        self.env.append({k: v for k, v in os.environ.items() if k.startswith("DC_LAB")})
        with Path(os.environ["DC_LABRUNS_FILE"]).open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(batchId=self.party["batch"], runId="lr-1", seed=self.party["seed"], end=end, endedAt=1.7e12,
                                    instance=self.instance, scenario=self.party["scenario"])) + "\n")

    def tick(self):
        if not self.party or self.party.get("over"):
            return
        self.party["polls"] += 1
        play = self.plays.get(self.party["seed"], "kill")
        if self.party["polls"] == 1:
            self.instance = self.instance if play == "same" else (self.instance or 6) + 1
            stamp = self.test.clock.strftime("%Y-%m-%d %H:%M:%S ")
            names = "".join(f"{stamp}TESTRUN tr-1 provisioned {name} (a b c, level 82)\n" for name in ("Aa", "Bb", "Cc", "Dd", "Ee"))
            self.test.log("DungeonClear.log", names + ("" if play == "silent" else
                          f"{stamp}LAB lr-1 puppet Cc attached (AI detached, leads the group)\n")
                          + f"{stamp}LAB lr-1 staged x: 6 kept, 0 hidden, 211 total spawns")
        elif self.party["polls"] == 6:
            if play == "crash":
                self.test.running = False
            elif play != "hang":
                result = play if play in ("wipe", "reset") else "kill"
                self.test.log("Server.log", *pull_lines("corla", self.instance, result), made(diag.MECH, instance=self.instance))
                self.record("objective-killed")
            self.party["over"] = True


Base = type("Base", (unittest.TestCase,), {name: member for name, member in vars(diag.SessionTest).items()
                                           if not name.startswith(("test_", "__"))})


class SessionTest(Base):
    def setUp(self):
        super().setUp()
        self.lab = Lab(self)
        self.dead = []  # commands sent while the world was down
        self.clock.on_sleep = lambda: (self.lab.tick(), self.realm.tick())
        plans, self.realm.command = self.realm.command, lambda text: (
            self.lab if text.startswith((".dc lab", ".reload", "guild ")) else SimpleNamespace(command=plans)).command(text)
        (self.root / "configs/modules/mod_dungeon_clear.conf").write_text("DungeonClear.SmartRest = 0\n", encoding="utf-8")
        for target, name, stub in ((brc_live, "time", self.clock), (brc_live, "guids", lambda layout, names: {
                name: guid for name, guid in {**BOTS, "Cc": 1003}.items() if name in names})):
            patch.object(target, name, stub).start()
        self.dress(True)

    def dress(self, right):
        stub = lambda *_: (dict(average=238.0, lowest=236.0), None if right else "its group wore 196")
        patch.object(brc_live.gear, "checked", side_effect=stub).start()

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
        with patch.dict(os.environ, {"DC_TESTRUNS_FILE": "x"}):
            self.refused("DC_TESTRUNS_FILE")
        self.running = True
        self.refused("stopped")

    # Corla with a person

    def test_five_fresh_groups_play_in_one_world_and_the_lab_stops_after_each(self):
        report = self.play()
        self.assertEqual((self.starts, [t["seed"] for t in report["tries"]]), (1, [61, 62, 63, 64, 65]))
        self.assertEqual([t for t in self.lab.sent if "lab" in t],
                         [t for seed in range(61, 66) for t in (f".dc lab run brc/corla-human seed={seed}", ".dc lab stop")])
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
        shutil.rmtree(self.root / "data/runs")
        (self.root / "data/runs").mkdir()
        self.assertRegex(self.play()["tries"][0]["why"], "196")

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

    def test_ctrl_c_stops_the_world_puts_the_config_back_and_writes_the_report(self):
        def poll():
            self.lab.tick()
            if self.lab.party and self.lab.party["polls"] == 3:
                raise KeyboardInterrupt
        self.clock.on_sleep = poll
        with self.assertRaises(KeyboardInterrupt):
            self.play("clash")
        [out] = (self.root / "data/runs").iterdir()
        self.assertFalse(self.running)
        self.assertEqual((self.root / "configs/modules/mod_leeroy.conf").read_text(encoding="utf-8"),
                         LIKE_LIVE["modules/mod_leeroy.conf"])
        report = json.loads((out / "live-report.json").read_text(encoding="utf-8"))
        self.assertEqual((report["left"], report["guests"]), ([69, 70], []))
        self.clock.on_sleep = self.lab.tick
        again = self.play("clash", resume=out, reason="stopped by hand")
        self.assertEqual([(t["seed"], t["came_to"], t["why"]) for t in again["tries"]], [(69, None, "cut off"), (70, None, None)])

    def test_a_try_the_guard_held_runs_again(self):
        def poll():
            self.lab.tick()
            if self.lab.batches == ["lb-1"] and self.lab.party and self.lab.party["polls"] == 2:
                [out] = (self.root / "data/runs").iterdir()
                held = dict(rule="r", unreadable=[], void=[dict(hold=1.0, instance="x", reason="game", at="12:00:05", tries=[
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
        self.source = dict(source="another")
        self.assertEqual(len(self.play()["tries"]), 5)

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
        for said in ("MapUpdate.Threads = 4", "Playerbots.BotCheats = food,taxi,raid", "Playerbots.AutoGreaterBlessings = 1",
                     "DungeonClear.SmartRest = 1", "DungeonClear.RestManaPct = 0"):
            self.assertIn(said, text)
        self.assertEqual([p["boss"] for p in report["tries"][0]["pulls"]], ["romogg"])
        self.assertEqual(report["tries"][0]["pulls"][0]["engage"], 50)
        self.assertIn(brc_live.SHORT_OF_MANA, report["answer"])
        self.assertIn("Playerbots.LowMana = 90", text)

    def test_a_config_without_the_bots_threshold_is_refused(self):
        for name in ("modules/playerbots.conf",):
            for line in ("", "Playerbots.LowMana = low\n"):
                with patch.dict(LIKE_LIVE, {name: LIKE_LIVE[name].replace("Playerbots.LowMana = 15\n", line)}):
                    self.refused("Playerbots.LowMana", "like-live")

    def test_a_plan_that_never_launched_has_not_spent_its_seed(self):
        self.realm.refuse[("brc", 66)] = 1
        self.realm.rested = {f"tp-{n}": dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=True)) for n in range(1, 6)}
        with patch.object(self.realm, "tick", self.wiping):
            first = self.play("like-live")
            self.assertRegex(first["error"], "no launch")
            self.assertEqual(first["left"], [66, 67, 68])
            report = self.play("like-live", resume=first["out"], reason="the pool was busy")
        self.assertEqual([seed for _, seed in self.ran()], [66, 66, 67, 68])
        self.assertEqual([(t["seed"], t["why"]) for t in report["tries"]], [(66, None), (67, None), (68, None)])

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
        self.assertEqual(sorted(t.split()[2] for t in self.lab.sent if t.startswith("guild uninvite")), sorted([*BOTS] * 2))
        self.assertEqual([t["proven"] for t in report["tries"]], [True, True])
        self.assertEqual(report["answer"], brc_live.NO_CLASH)

    def test_without_the_proof_the_reading_is_empty_and_not_no_clash(self):
        self.lab.proof = ()
        report = self.play("clash")
        self.assertEqual([t["proven"] for t in report["tries"]], [False, False])
        self.assertEqual(report["answer"], brc_live.EMPTY)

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
        self.assertIn("still in the guild", brc_live.text(first))
        self.lab.sent.clear()
        report = self.play("clash", resume=first["out"], reason="read the dump")
        self.assertEqual([t.split()[1:3] for t in self.lab.sent[:4]], [["uninvite", name] for name in BOTS])
        self.assertNotIn("still in the guild", brc_live.text(report))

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
        self.assertIn(brc_live.NOTICE, brc_live.text(json.loads((out / "live-report.json").read_text(encoding="utf-8"))))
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
