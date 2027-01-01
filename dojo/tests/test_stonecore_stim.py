"""The Stonecore stimuli's core pins (Task 9, the PM's rulings of 2026-12-23, Q5): SUMMON_SKIP and BOSS_RESET, each a
digest of its span at core 020e207d that fails closed. Comments and spacing change nothing; a dropped or changed guard,
a missing file or a missing span refuses the run before anything starts."""

import io
import json
import math
import os
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

import instance_lines
from leeroy_dojo.realm import brc_stim, fggame, found_run, sets, stim, stonecore, stonecore_stim, tjs_stim, tott_stim
import test_brc_stim  # its harness by module: a TestCase imported by name would run here again
import test_tjs_stim  # the same
from test_stonecore_judge import azil_wipe as judge_azil_wipe
from test_stonecore_judge import clean as judge_clean
from test_stonecore_judge import restart as judge_restart
from test_stonecore_judge import step as judge_step
from test_stonecore_judge import teleport as judge_teleport
from test_tott_stim import stage_world

CREATURE = "src/server/game/Entities/Creature/Creature.cpp"
STIM_H = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src" / "Lib" / "DojoStonecoreStim.h"
RUNTIME = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src" / "Runtime"
NATIVE = RUNTIME / "DojoStonecoreStimulus.cpp"
RUN_H = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src" / "Lib" / "DojoStonecoreRun.h"
# S6's geometry (r2 N-1), from tools/cata/scripts/dungeons.json (local only, never committed) and the staged rows:
# trigger 30002 on teleporter 51396 (its floor, then its box: centre, length, width, height, orientation), 6196's
# arrival (stonecore.portal.arrival), and Millhouse's spawn 5403001.
TELEPORTER = (853.858, 999.752, 317.399)
TELEPORTER_BOX = (853.858, 999.752, 318.899, 4.0, 4.0, 6.0, 0.0)
ARRIVAL_6196 = (851.052, 986.474, 317.266)
MILLHOUSE_SPAWN = (902.09, 981.547, 316.893)
DUNGEONS = Path(os.environ.get("DOJO_DUNGEONS_JSON")
                or Path(__file__).resolve().parents[2] / "tools" / "cata" / "scripts" / "dungeons.json")
CLEANUP_S = 120  # the runner's margin past a native deadline for its cleanup and the far teleport home, as TJS's
SCRIPTED_CREATURE = "src/server/game/AI/ScriptedAI/ScriptedCreature.cpp"

# Creature::Update's opening at core 020e207d, verbatim.
SUMMON_SKIP = """    if (IsAIEnabled && TriggerJustRespawned && getDeathState() != DeathState::Dead)
    {
        TriggerJustRespawned = false;

        // Skip for temp summons: InitializeAI already reset them, and JustRespawned would clobber state set \
synchronously during SUMMON.
        if (!IsSummon())
        {
            if (_respawnCompatibilityMode && m_vehicleKit)
                m_vehicleKit->Reset();
            AI()->JustRespawned();
        }
    }

    """

# BossAI::_Reset's opening at core 020e207d, verbatim.
BOSS_RESET = """void BossAI::_Reset()
{
    if (!me->IsAlive())
        return;

    if (me->IsEngaged())
        return;

    """


def write_core(root, skip=SUMMON_SKIP, boss_reset=BOSS_RESET):
    creature = Path(root) / CREATURE
    creature.parent.mkdir(parents=True, exist_ok=True)
    creature.write_text("void Creature::Update(uint32 diff)\n{\n" + skip + "switch (m_deathState)\n    {\n    }\n}\n",
                        encoding="utf-8")
    scripted = Path(root) / SCRIPTED_CREATURE
    scripted.parent.mkdir(parents=True, exist_ok=True)
    scripted.write_text(boss_reset + "me->SetCombatPulseDelay(0);\n    me->ResetLootMode();\n}\n", encoding="utf-8")


class CorePinTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.core = Path(self.temp.name)

    def refusal(self, pin, skip=SUMMON_SKIP, boss_reset=BOSS_RESET):
        write_core(self.core, skip=skip, boss_reset=boss_reset)
        return stim.core_pin_refusal(self.core, pin)

    def test_each_pin_matches_the_core_it_was_taken_from(self):
        self.assertIsNone(self.refusal(stonecore_stim.SUMMON_SKIP))
        self.assertIsNone(self.refusal(stonecore_stim.BOSS_RESET))
        self.assertEqual(stonecore_stim.SUMMON_SKIP.path, CREATURE)
        self.assertEqual(stonecore_stim.BOSS_RESET.path, SCRIPTED_CREATURE)

    def test_its_core_pins_are_both_guards_the_receive_loop_and_the_near_teleport(self):
        pins = stonecore_stim.CORE_PINS
        self.assertIn(stonecore_stim.SUMMON_SKIP, pins)
        self.assertIn(stonecore_stim.BOSS_RESET, pins)
        digests = {(p.path, p.start, p.end, p.sha256) for p in pins}
        for theirs in (tott_stim.RECEIVE_LOOP, tjs_stim.NEAR_TELEPORT):
            with self.subTest(pin=theirs.start):
                self.assertIn((theirs.path, theirs.start, theirs.end, theirs.sha256), digests)
        self.assertEqual(len(pins), 4)
        for pin in pins:
            with self.subTest(why=pin.start):
                self.assertTrue(pin.why)
                self.assertEqual(len(pin.sha256), 64)

    def test_comments_and_spacing_change_nothing(self):
        skip = "/* first update */\n" + SUMMON_SKIP.replace("if (!IsSummon())", "if (!IsSummon())  // summons", 1)
        boss = "/* reset */\n" + BOSS_RESET.replace("if (me->IsEngaged())", "if (me->IsEngaged())  // pulled", 1)
        self.assertIsNone(self.refusal(stonecore_stim.SUMMON_SKIP, skip=skip.replace("    ", "\t")))
        self.assertIsNone(self.refusal(stonecore_stim.BOSS_RESET, boss_reset=boss.replace("    ", "\t")))

    def test_the_summon_skip_dropped_or_changed_refuses(self):
        cases = {
            "skip dropped": SUMMON_SKIP.replace("        if (!IsSummon())\n        {\n", "        {\n", 1),
            "skip inverted": SUMMON_SKIP.replace("if (!IsSummon())", "if (IsSummon())", 1),
            "skip narrowed": SUMMON_SKIP.replace("if (!IsSummon())", "if (!IsSummon() || IsPet())", 1),
            "respawn moved out": SUMMON_SKIP.replace("            AI()->JustRespawned();\n        }\n",
                                                     "        }\n        AI()->JustRespawned();\n", 1),
        }
        for name, skip in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(skip, SUMMON_SKIP)
                why = self.refusal(stonecore_stim.SUMMON_SKIP, skip=skip)
                self.assertIsNotNone(why)
                self.assertIn(CREATURE, why)

    def test_either_boss_reset_guard_dropped_or_changed_refuses(self):
        cases = {
            "dead guard dropped": BOSS_RESET.replace("    if (!me->IsAlive())\n        return;\n\n", "", 1),
            "engaged guard dropped": BOSS_RESET.replace("    if (me->IsEngaged())\n        return;\n\n", "", 1),
            "engaged guard narrowed": BOSS_RESET.replace("me->IsEngaged()", "me->IsInCombat()", 1),
        }
        for name, boss in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(boss, BOSS_RESET)
                why = self.refusal(stonecore_stim.BOSS_RESET, boss_reset=boss)
                self.assertIsNotNone(why)
                self.assertIn(SCRIPTED_CREATURE, why)

    def test_a_core_without_the_file_or_its_span_refuses(self):
        for index, pin in enumerate((stonecore_stim.SUMMON_SKIP, stonecore_stim.BOSS_RESET)):
            with self.subTest(pin=pin.start):
                core = self.core / str(index)
                core.mkdir()
                self.assertIn(pin.path, stim.core_pin_refusal(core, pin))
                write_core(core, skip="", boss_reset="")
                self.assertIn(pin.path, stim.core_pin_refusal(core, pin))


class DungeonRecordTest(unittest.TestCase):
    """The Stonecore stimuli's table for the shared runner (task9-stim-design.md section 2, the PM's rulings of
    2026-12-23): three boots, S4's two restarts the second and third, each after a prep at its point; every stimulus
    with a line run; the Stonecore judge on its stimulus gates; every guard taken."""

    def setUp(self):
        self.d = stonecore_stim.DUNGEON

    def test_three_boots_in_the_designed_order(self):
        self.assertEqual(self.d.sessions, (
            (("quickkill", "corborus"), ("quickkill", "slabhide"), ("quickkill", "ozruk"), ("quickkill", "azil"),
             ("wipe", "corborus"), ("wipe", "slabhide"), ("azil-wipe", None), ("softlock", None),
             ("azil-evade", None), ("restart-prep", "corborus")),
            (("restart", stim.PREPARED), ("restart-prep", "slabhide")),
            (("restart", stim.PREPARED), ("teleport", None))))
        self.assertEqual(len(self.d.session_names), 3)
        self.assertEqual(len(set(self.d.session_names)), 3)

    def test_every_stimulus_with_a_line_runs_and_nothing_else_but_the_prep(self):
        names = {name for session in self.d.sessions for name, _ in session}
        self.assertEqual(names - {"restart-prep"}, set(stonecore.STIM))

    def test_each_restart_follows_a_prep_at_its_point(self):
        for before, after in zip(self.d.sessions, self.d.sessions[1:]):
            self.assertEqual(before[-1][0], "restart-prep")
            self.assertEqual(after[0], ("restart", stim.PREPARED))
        self.assertEqual([s[-1][1] for s in self.d.sessions[:2]], list(stonecore.STIM["restart"]["point"]))

    def test_its_arguments_are_the_judge_s_own(self):
        for session in self.d.sessions:
            for name, arg in session:
                with self.subTest(name=name, arg=arg):
                    if name == "quickkill":
                        self.assertIn(arg, stonecore.BOSSES)
                    elif name == "wipe":
                        self.assertIn(arg, stonecore.STIM["wipe"]["boss"])
        kills = [arg for session in self.d.sessions for name, arg in session if name == "quickkill"]
        self.assertEqual(tuple(kills), stonecore.BOSSES)

    def test_it_is_judged_by_the_stonecore_judge_on_its_stimulus_gates(self):
        self.assertIs(self.d.judge, stonecore.stimulus_gates)
        self.assertEqual(self.d.gates, stonecore.STIM_GATES)
        self.assertEqual(self.d.key, "sc")  # `dojo sc`, its dojo-sc status rows and sc- tokens

    def test_it_takes_every_guard(self):
        self.assertEqual(self.d.core_pins, stonecore_stim.CORE_PINS)
        self.assertEqual(self.d.presence_gap_s, 300)
        self.assertTrue(self.d.live_guards)
        self.assertEqual(self.d.overlay, found_run.OVERLAY)
        self.assertEqual(self.d.slugs, ("stonecore", "stonecore-creatures"))

    def test_its_tokens_fit_the_native_rule(self):
        for session in self.d.sessions:
            for name, arg in session:
                arg = 4294967295 if arg == stim.PREPARED else arg  # the widest instance id
                label = name + (f"-{arg}" if arg is not None else "")
                self.assertRegex(f"{self.d.key}-{label}-{'f' * 12}", r"^sc-[a-z0-9-]{1,60}$")

    def test_its_deadlines_outlast_the_base_for_the_long_stimuli(self):
        self.assertEqual(self.d.deadline_s, stonecore_stim.STIMULUS_DEADLINE_S)
        longer = dict(self.d.deadlines)
        self.assertEqual(set(longer), {("softlock", None), ("azil-wipe", None)})
        self.assertTrue(all(s > self.d.deadline_s for s in longer.values()))
        runs = {(name, arg) for session in self.d.sessions for name, arg in session}
        self.assertLessEqual(set(longer), runs)

    def test_each_runner_deadline_outlasts_the_native_s_own_by_its_cleanup(self):
        text = STIM_H.read_text(encoding="utf-8")

        def native_s(name):
            found = re.findall(rf"inline constexpr uint32_t {name} = (\d+);", text)
            self.assertEqual(len(found), 1, name)
            return int(found[0]) / 1000
        longer = dict(self.d.deadlines)
        for runner_s, name in ((self.d.deadline_s, "TrialMs"), (longer[("softlock", None)], "SoftlockMs"),
                               (longer[("azil-wipe", None)], "AzilWipeMs")):
            with self.subTest(native=name):
                self.assertGreaterEqual(runner_s - native_s(name), CLEANUP_S)

    def test_run_is_the_shared_runner_on_this_table(self):
        with patch.object(stonecore_stim, "run_dungeon", return_value="report") as shared:
            self.assertEqual(stonecore_stim.run("layout", log=print), "report")
        shared.assert_called_once_with("layout", stonecore_stim.DUNGEON, print)


def guarded_start(self, layout, log=print, trace_ok=False, ready=None):
    """world.start as the guarded runner calls it (r1 M-4): its fg_game hold, then `ready`, the live realm read again
    right before the boot; a refusal there leaves the realm unbooted."""
    self.assertFalse(trace_ok, "a gate's stimuli never opt in to world.start's trace refusal")
    if ready is not None:
        self.calls.append(("fg hold",))
        ready()
    self.calls.append(("start",))
    self.running = True


class SlowNative(test_brc_stim.FakeNative):
    """`dojo brc` with each stimulus still running at its first three polls, done at its fourth."""

    def status(self):
        out = super().status()
        if self.trial["polls"] < 4 and out["state"] == "done":
            return out | dict(state="pull", failure="", lines=[], facts={}, notes=[], cleanup=False)
        return out


class GuardedRunTest(unittest.TestCase):
    """The shared runner's guards the Stonecore stimuli take (the PM's rulings of 2026-12-23): Q1, two reads of the
    live realm 5 min apart before each boot, and once more after world.start's fg_game hold, right before it (r1
    M-4); Q2, the live realm read again between stimuli; Q4, fg_game's now() at each of the runner's RA polls through
    each stimulus (design §2, r1 M-4). Either stops the run, named, and the stimulus they caught is void: never judged.
    Driven through Blackrock Caverns' runner fakes with the guards turned on."""

    _brc = test_brc_stim.RunTest
    setUp, prepare, presence, keep_logs, server_log, stop, ra, starts, rows = (
        _brc.setUp, _brc.prepare, _brc.presence, _brc.keep_logs, _brc.server_log, _brc.stop, _brc.ra, _brc.starts,
        _brc.rows)
    start = guarded_start
    GUARDED = replace(brc_stim.DUNGEON, presence_gap_s=300, live_guards=True)

    def run_with(self, d, fg=()):
        self.fg = list(fg)  # fg_game's now() answers in order; free once they run out
        with patch.object(stim.fggame, "now", side_effect=self.fg_now) as now, \
                patch.object(stim.fggame, "script_path", return_value=Path("fg_game.py")):
            report = stim.run(self.layout, d, log=lambda _: None)
        self.fg_reads = now.call_count
        return report

    def fg_now(self, script):
        self.assertEqual(script, Path("fg_game.py"))
        self.calls.append(("fg_game",))
        return self.fg.pop(0) if self.fg else None

    def test_each_boot_reads_the_live_realm_twice_the_gap_apart(self):
        report = self.run_with(replace(brc_stim.DUNGEON, presence_gap_s=300))
        self.assertTrue(report["ok"], report)
        self.assertEqual([c[0] for c in self.calls].count("presence"), 4)
        self.assertEqual(self.mocks["sleep"].call_args_list.count(call(300)), 2)
        self.assertEqual([c[0] for c in self.calls[:2]], ["presence", "presence"])
        boots = [i for i, c in enumerate(self.calls) if c[0] == "start"]
        self.assertEqual([self.calls[i - 1][0] for i in boots], ["prepare", "presence"])
        self.assertEqual(self.calls[boots[1] - 2][0], "presence")

    def test_a_player_at_the_second_read_stops_before_the_boot(self):
        self.live = [None, "owner online"]
        with self.assertRaises(stim.world.WorldError) as caught:
            self.run_with(replace(brc_stim.DUNGEON, presence_gap_s=300))
        self.assertIn("owner online", str(caught.exception))
        self.assertEqual([c[0] for c in self.calls], ["presence", "presence"])

    def test_a_player_between_stimuli_stops_the_session_and_voids_the_stimulus_before(self):
        self.live = [None, None, None, "owner online"]  # the boot's two reads, the one after its fg hold, then between
        report = self.run_with(self.GUARDED)
        self.assertEqual(self.starts(), [["wipe"]])
        wipe, = report["stimuli"]
        self.assertIn("owner online", wipe["void"])
        self.assertIn("owner online", report["error"])
        self.assertIn("wipe", report["error"])
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G8"], "no data")
        self.assertFalse(report["ok"])
        self.assertTrue(report["stopped"])

    def test_a_busy_check_between_stimuli_voids_the_stimulus_before(self):
        report = self.run_with(self.GUARDED, fg=[None, "fg_game: busy"])
        self.assertEqual(self.starts(), [["wipe"]])
        self.assertEqual(report["stimuli"][0]["void"], "fg_game: busy")
        self.assertIn("fg_game", report["error"])
        self.assertFalse(report["ok"])

    def test_a_busy_check_mid_stimulus_aborts_it_void(self):
        self.native = test_brc_stim.FakeNative(never_done={"wipe"})
        report = self.run_with(self.GUARDED, fg=[None, "fg_game: busy"])
        self.assertIn("dojo brc abort", self.native.sent)
        self.assertEqual(self.starts(), [["wipe"]])
        self.assertEqual(report["stimuli"][0]["void"], "fg_game: busy")
        self.assertIn("fg_game", report["error"])
        self.assertFalse(report["ok"])
        self.assertTrue(report["stopped"])

    FAILING = "dojo_brc_stim name=wipe obsidius_attackable=0 engaged=0 forced=1"

    def stopped(self, tags, live=(), fg=(), never_done=()):
        """A run whose wipe reports a failing line unless it never ends, and is stopped there: how the sets list it, the
        runs they wait for, and the wipe's token."""
        self.setUp()
        self.native = test_brc_stim.FakeNative(lines=test_brc_stim.LINES | {"wipe": [self.FAILING]},
                                               never_done=never_done)
        self.live = list(live)
        report = self.run_with(replace(self.GUARDED, log_tags=tags), fg=fg)
        [case], source = report["stimuli"], report["source"]
        self.assertEqual(sets.failing(self.layout, sets.BRC, source), {})
        [listed] = sets.attempts(self.layout, sets.BRC, Path("none"), source)
        return listed, sets.uncleared(self.layout, sets.BRC, source), case["token"]

    PLAYER = [None, None, None, "owner online"]  # as above: the owner comes after the wipe

    def lists_and_holds_nothing(self, tags):
        for why, said, how in (("fg_game: busy", self.FAILING, dict(fg=[None, "fg_game: busy"])),
                               ("fg_game: busy", "no line", dict(fg=["fg_game: busy"], never_done={"wipe"})),
                               ("the live realm: owner online", self.FAILING, dict(live=self.PLAYER))):
            with self.subTest(why=why, said=said):
                listed, held, token = self.stopped(tags, **how)
                self.assertEqual(listed.get("guarded_lines"), [f"{token} void: {why}; it reported: {said}"])
                self.assertEqual(({"unread_lines", "clearing"} & set(listed), held), (set(), {}))

    def test_the_vortex_pinnacles_lines_a_guard_voided_are_listed_and_hold_no_set(self):
        """PM, 2026-12-24: the runner's own guard counts as the machine's. The stimulus runs again anyway. Its table has
        log_tags."""
        self.lists_and_holds_nothing(("dojo_brc_stim",))

    def test_the_stonecores_lines_a_guard_voided_are_listed_and_hold_no_set(self):
        """The same for a table without log_tags, where nobody saw them before."""
        self.assertEqual((stonecore_stim.DUNGEON.live_guards, stonecore_stim.DUNGEON.log_tags), (True, ()))
        self.lists_and_holds_nothing(())

    def test_a_guard_that_could_not_tell_holds_the_sets(self):
        """Its own two causes are a game started and the owner there. Without an answer it stops the run too, but then
        nobody knows that the stimulus was disturbed: a person reads what it reported."""
        silent = "the live realm did not answer for 15 min"
        unread = fggame.now(Path(__file__), run=lambda *_, **__: SimpleNamespace(
            returncode=0, stdout="1\n", stderr="12:00:00 busy: process list failed\n"))
        for tags in (("dojo_brc_stim",), ()):
            for why, how in (("fg_game: no reading (exit 1)", dict(fg=[None, "fg_game: no reading (exit 1)"])),
                             (unread, dict(fg=[None, unread])),
                             (f"the live realm: {silent}", dict(live=[None, None, None, silent]))):
                with self.subTest(tags=tags, why=why):
                    listed, held, token = self.stopped(tags, **how)
                    line = f"{token} void: {why}; it reported: {self.FAILING}"
                    self.assertEqual(held, {listed["folder"]: dict(lines=[line], why="no cleared.json")})
                    self.assertNotIn("guarded_lines", listed)

    def test_what_a_stimulus_reported_is_kept_before_the_guard_is_asked_after_it(self):
        """Second look at the unread lines, m6: the guard may wait 15 min for the live realm, and a run killed by then
        left the finished stimulus as one under way, whose failing line nobody saw."""
        left = {}

        def asked(script):
            [folder] = (self.layout.data / "runs").iterdir()
            stimuli = json.loads((folder / "progress.json").read_text(encoding="utf-8"))["stimuli"]
            left[len(stimuli)] = stimuli  # the last time it is asked with so many begun: after the last of them
        self.fg_now = asked
        report = self.run_with(self.GUARDED)
        self.assertEqual(left, {count: report["stimuli"][:count] for count in range(1, 10)})

    def test_the_check_runs_at_each_ra_poll_through_a_stimulus(self):
        """r1 M-4: design §2's guard, at each of the runner's RA polls, never throttled."""
        self.native = SlowNative()
        report = self.run_with(self.GUARDED)
        self.assertTrue(report["ok"], report)
        polls = sum(1 for text in self.native.sent if text == "dojo brc status")
        self.assertEqual(polls, 4 * sum(len(s) for s in self.GUARDED.sessions))
        self.assertEqual(self.fg_reads, polls)  # each poll but a stimulus's last, then one between each two
        self.assertFalse(hasattr(stim, "FG_NOW_S"))

    def test_each_guarded_boot_reads_the_live_realm_again_after_its_fg_hold(self):
        """r1 M-4: world.start may hold up to FG_GAME_CAP_S on fg_game after the two reads 5 min apart; the live realm
        is read once more after that hold, right before the worldserver starts."""
        report = self.run_with(self.GUARDED)
        self.assertTrue(report["ok"], report)
        kinds = [c[0] for c in self.calls]
        boots = [i for i, k in enumerate(kinds) if k == "start"]
        self.assertEqual(len(boots), len(self.GUARDED.sessions))
        for i in boots:
            self.assertEqual(kinds[i - 2:i], ["fg hold", "presence"])

    def test_a_player_after_the_fg_hold_stops_the_boot(self):
        self.live = [None, None, "owner online"]
        report = self.run_with(self.GUARDED)
        self.assertIn("owner online", report["error"])
        self.assertEqual(self.starts(), [])
        self.assertNotIn("start", [c[0] for c in self.calls])
        self.assertFalse(report["ok"])

    def test_without_the_guards_neither_check_runs(self):
        report = self.run_with(brc_stim.DUNGEON)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.fg_reads, 0)
        self.assertEqual([c[0] for c in self.calls].count("presence"), 2)
        self.assertNotIn(call(300), self.mocks["sleep"].call_args_list)
        self.assertEqual((brc_stim.DUNGEON.presence_gap_s, brc_stim.DUNGEON.live_guards), (0, False))

    def test_a_void_stimulus_is_never_judged_and_fails_the_run(self):
        done = dict(cleanup=True, failure="", lines=["a line"])
        cases = [dict(name="wipe", void="fg_game: busy", observation=done), dict(name="puppy", observation=done)]
        self.assertEqual(stim.stimuli_of(cases), {"puppy": ["a line"]})
        d = replace(brc_stim.DUNGEON, sessions=((("wipe", None), ("puppy", None)),), gates=())
        report = dict(stimuli=cases, gates=[], stopped=True)
        self.assertFalse(stim.passed(report, d))
        self.assertTrue(stim.passed(dict(report, stimuli=[dict(cases[0], void=None), cases[1]]), d))


AZIL_EVADE = ("dojo_sc_stim name=azil-evade evades=1 fixture_alive=1 back_ms=30400 back_dist=0.50 attackable=1 "
              "back_full=1")
PREPS = {"restart-prep corborus": 77, "restart-prep slabhide": 78}  # the instance each prep leaves the fixture in


def sc_lines():
    clean = judge_clean()
    return {**{f"quickkill {b}": [x] for b, x in zip(stonecore.BOSSES, clean["quickkill"])},
            "wipe corborus": [clean["wipe"][0]], "wipe slabhide": [clean["wipe"][1]],
            "azil-wipe": clean["azil-wipe"], "softlock": clean["softlock"], "azil-evade": [AZIL_EVADE],
            "restart-prep corborus": [], "restart 77": [clean["restart"][0]],
            "restart-prep slabhide": [], "restart 78": [clean["restart"][1]], "teleport": clean["teleport"]}


class ScNative:
    """`dojo sc` as the native stimulus answers it: each logs in, then ends done with its lines and facts. One that
    failed has no lines, unless it wrote them first."""

    def __init__(self, lines=None, fail=(), wrote=()):
        self.lines = sc_lines() if lines is None else lines
        self.fail = dict(fail)
        self.wrote = wrote
        self.sent = []
        self.entered = []  # (name, argument, instance) of each stimulus since the last boot's logs were kept
        self.trial = None

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo sc start "):
            key, arg = " ".join(words[3:4] + words[5:]), words[5] if words[5:] else None
            instance = PREPS.get(key) or (int(arg) if words[3] == "restart" else len(self.entered) + 1)
            self.trial = dict(key=key, name=words[3], token=words[4], polls=0, instance=instance)
            self.entered.append((words[3], arg, instance))
            return "dojo sc: started"
        if text == "dojo sc status":
            t = self.trial
            t["polls"] += 1
            out = dict(kind="dojo-sc", format=1, stimulus=t["name"], token=t["token"], state="login", failure="",
                       notes=[], lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
            if t["polls"] == 1:
                return "dojo-sc " + json.dumps(out)
            key = t["key"]
            return "dojo-sc " + json.dumps(out | dict(
                state="done", failure=self.fail.get(key, ""), cleanup=True, facts={"instance": t["instance"]},
                lines=[] if key in self.fail and key not in self.wrote else self.lines[key]))
        return ""


class StonecoreRunTest(unittest.TestCase):
    """The whole runner on Stonecore's own table, through Temple of the Jade Serpent's runner fakes with every guard
    the table takes: three boots, each restart into the instance its boot's prep left the fixture in, the judge on the
    six stimulus gates, and S6's two causes as the PM ruled them on 2026-12-23."""

    _tjs = test_tjs_stim.RunTest
    stop, presence, keep_logs, ra, prepare = (_tjs.stop, _tjs.presence, _tjs.keep_logs, _tjs.ra, _tjs.prepare)
    start = guarded_start
    inside = {}  # by instance, lines that its observer wrote between its first and its last
    ORDER = ([["quickkill", b] for b in stonecore.BOSSES]
             + [["wipe", "corborus"], ["wipe", "slabhide"], ["azil-wipe"], ["softlock"], ["azil-evade"],
                ["restart-prep", "corborus"],
                ["restart", "77"], ["restart-prep", "slabhide"], ["restart", "78"], ["teleport"]])

    def setUp(self):
        test_tjs_stim.RunTest.setUp(self)  # the receive loop and the near teleport in its core, mod-leeroy off
        write_core(Path(self.layout.roots["core"]))  # SUMMON_SKIP and BOSS_RESET beside them
        stage_world(self.layout, stonecore_stim.SLUGS, stonecore_stim.DUNGEON.hits)
        self.native = ScNative()
        for p in (patch.object(stim.fggame, "now", return_value=None),
                  patch.object(stim.fggame, "script_path", return_value=Path("fg_game.py"))):
            p.start()  # stopped by the TJS setUp's patch.stopall

    def server_log(self, entered):
        return [line for _, _, i in entered for line in instance_lines.whole("sc", i, inside=self.inside.get(i, ()))]

    def report(self):
        report = stonecore_stim.run(self.layout, log=lambda _: None)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t.split()[3:4] + t.split()[5:] for t in self.native.sent if t.startswith("dojo sc start ")]

    def verdicts(self, report):
        return {g["name"]: g["verdict"] for g in report["gates"]}

    def test_runs_every_stimulus_in_three_boots_and_passes_each_stimulus_gate(self):
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.starts(), self.ORDER)
        self.assertEqual([(g["name"], g["verdict"]) for g in report["gates"]],
                         [(name, "pass") for name in stonecore.STIM_GATES])
        self.assertEqual(report["kind"], "dojo-sc-stim")
        self.assertEqual([c[0] for c in self.calls].count("start"), 3)
        self.assertEqual([c[1] for c in self.calls if c[0] == "logs"], list(stonecore_stim.SESSIONS))
        self.assertTrue(report["stopped"])

    def test_a_prep_that_failed_stops_before_the_next_boot(self):
        self.native = ScNative(fail={"restart-prep corborus": "prep_not_in_box"})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("no instance to restart into", report["error"])
        self.assertEqual(self.starts(), self.ORDER[:10])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)

    def test_a_teleporter_that_never_moved_the_fixture_fails_c7(self):
        lines = sc_lines() | {"teleport": [judge_step("teleport", "fire", "timeout"),
                                           judge_teleport(in_room=0, last_ms=0)]}
        self.native = ScNative(lines=lines)
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual(self.verdicts(report), {g: "fail" if g == "C7" else "pass" for g in stonecore.STIM_GATES})

    def test_a_box_the_fixture_never_reached_is_c7_no_data(self):
        self.native = ScNative(fail={"teleport": "fixture_not_at_trigger"})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual(self.verdicts(report),
                         {g: "no data" if g == "C7" else "pass" for g in stonecore.STIM_GATES})

    def test_a_boss_that_never_came_back_fails_g11(self):
        """The restart ends without a failure of its own, its line past the bar beside the read step's timeout."""
        lines = sc_lines() | {"restart 77": [judge_step("restart", "read", "timeout"), judge_restart(
            "corborus", boss_dist="9999.00", attackable=0, planned_path_yd="na", near_millhouse="na")]}
        self.native = ScNative(lines=lines)
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual(self.starts(), self.ORDER)
        self.assertEqual(self.verdicts(report), {g: "fail" if g == "G11" else "pass" for g in stonecore.STIM_GATES})

    def test_a_fixture_dead_before_azil_s_wipe_is_c5b_no_data_and_says_so(self):
        """The stimulus ends on its own fault, fixture_died, with its line already written."""
        died = judge_azil_wipe(into_p2_ms=12000, followers_at_wipe=0, followers_gone_ms=60000, back_ms=60000,
                               back_dist="0.00", attackable=0, killed=0, fixture_min_hp=0, fixture_died=1, evades="na")
        self.native = ScNative(lines=sc_lines() | {"azil-wipe": [died]}, fail={"azil-wipe": "fixture_died"},
                               wrote=("azil-wipe",))
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual(self.starts(), self.ORDER)
        self.assertEqual(self.verdicts(report),
                         {g: "no data" if g in ("C5b", "C9-S8") else "pass" for g in stonecore.STIM_GATES})
        detail, = (g["detail"] for g in report["gates"] if g["name"] == "C5b")
        self.assertIn("the fixture died before the wipe", detail)

    def test_a_forced_pull_in_the_restart_s_preparation_reaches_g11_s_detail(self):
        lines = sc_lines() | {"restart-prep slabhide": [judge_step("restart-prep", "clear-corborus", forced=1)]}
        self.native = ScNative(lines=lines)
        report = self.report()
        self.assertTrue(report["ok"], report)
        detail, = (g["detail"] for g in report["gates"] if g["name"] == "G11")
        self.assertIn("restart-prep step clear-corborus: forced pull", detail)


class NativeStimulusTest(unittest.TestCase):
    """`dojo sc` itself (DojoStonecoreStimulus.cpp), which CI compiles only in mod-dojo's disabled build: the replay
    makes the receive loop's two in-world calls in its order, the loader runs it, it answers the runner in the
    runner's words, every start settles from its load or return, Azil's start is held from her engage to the
    stimulus's own wipe or kill, and every fault and give-up is the Lib's (ToT r1-r3)."""

    def native(self):
        self.assertTrue(NATIVE.exists(), "DojoStonecoreStimulus.cpp")
        return NATIVE.read_text(encoding="utf-8")

    def method(self, name):
        found = re.search(rf"^    (?:static )?(?:void|bool|std::string|Creature\*) {name}\([^)]*\)( const)?"
                          rf"\n    \{{\n(.*?)^    \}}$", self.native(), re.M | re.S)
        self.assertIsNotNone(found, f"one {name} in DojoStonecoreStimulus.cpp")
        return found.group(2)

    def test_the_replay_makes_the_loop_s_in_world_calls_in_its_order(self):
        text = self.native()
        found = re.search(r"^std::string Replay\(Player\* \w+, WorldPacket& \w+\)\n\{\n(.*?)^\}$", text, re.M | re.S)
        self.assertIsNotNone(found, "one Replay(player, packet) in DojoStonecoreStimulus.cpp")
        body = found.group(1)
        self.assertIn("STATUS_LOGGEDIN", body)
        self.assertIn("IsInWorld()", body)
        self.assertLess(body.index("sScriptMgr->CanPacketReceive("), body.index("->Call("))
        comment = text[:found.start()].rsplit("\n\n", 1)[-1]
        for word in ("WorldSession.cpp:515-609", "020e207d", "AntiDOS", "RECEIVE_LOOP"):
            self.assertIn(word, comment)

    def test_the_near_teleport_is_the_core_s_with_its_answer_kept(self):
        body = self.method("NearTo")
        self.assertIn("DisableSpline()", body)
        self.assertIn("TELE_TO_NOT_LEAVE_COMBAT | TELE_TO_NOT_LEAVE_TRANSPORT | TELE_TO_NOT_UNSUMMON_PET", body)
        self.assertNotIn("NearTeleportTo(", self.native())  # every placement keeps its answer

    def test_the_loader_runs_it_and_it_answers_the_runner_s_words(self):
        loader = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "DojoStonecoreStimulus.h"', loader)
        self.assertRegex(loader, r"AddSC_dojo_stonecore\(\);\n\s*AddSC_dojo_sc_stimulus\(\);\n\}")  # after its observer
        self.assertTrue((RUNTIME / "DojoStonecoreStimulus.h").exists(), "DojoStonecoreStimulus.h")
        text = self.native()
        self.assertEqual(text.count("void AddSC_dojo_sc_stimulus()"), 3)  # the stimulus, and the disabled builds'
        key = stonecore_stim.DUNGEON.key
        for word in (f'{{ "{key}", commands }}', f'"dojo {key}: "', f'"dojo-{key} "', f'{{ "kind", "dojo-{key}" }}',
                     '"started"', '"cleanup requested"'):
            self.assertIn(word, text)

    def test_the_way_in_is_the_portal_s_own_trigger_with_gm_mode_off(self):
        """IsWipe counts every player but game masters, so a GM fixture would wipe the moment it pulled."""
        login = self.method("Login")
        self.assertNotIn("GetMapEntranceTrigger", self.native())
        self.assertIn("GetAreaTriggerTeleport(EntranceTrigger)", login)
        self.assertIn("SetGameMaster(false)", login)
        self.assertRegex(self.native(), r"constexpr uint32 EntranceTrigger = 6196;")

    def test_each_start_settles_from_its_load_or_return_before_its_pull(self):
        """A boss's first Update after its load or return runs its Reset: the pull comes only once 2 s and 3 world ticks
        have passed since the tick the fixture was put beside it, each attempt with its own clock."""
        settle = self.method("Settle")
        first = settle.index("if (First())")
        for word in ("Beside(player, boss);", "clock.Begin(elapsed);"):
            self.assertLess(first, settle.index(word))
            self.assertLess(settle.index(word), settle.index("return;", first))
        self.assertLess(settle.index("return;", first), settle.index("clock.Tick(elapsed);"))
        self.assertLess(settle.index("clock.Tick(elapsed);"), settle.index("clock.Settled()"))
        self.assertLess(settle.index("clock.Settled()"), settle.index('Phase("engage")'))
        engage = self.method("Engage")
        self.assertIn("Pulled(player, boss)", engage)
        self.assertLess(engage.index("Pulled(player, boss)"), engage.index("engagedMs = elapsed;"))

    def test_azil_s_start_is_held_first_from_her_engage_to_the_stimulus_s_wipe_or_kill(self):
        held = self.method("AzilHeld")
        for word in ("S::AzilStartFailure(", "REACT_PASSIVE", "AzilEnergyShield", "AzilFuryShield",
                     "UNIT_STATE_CASTING", 'facts["start_undone_phase"] = state;',
                     'facts["start_undone_ms"] = elapsed - engagedMs;'):
            self.assertIn(word, held)
        self.assertIn("Lost(why);", held)
        self.assertLess(held.index('facts["start_undone_phase"] = state;'), held.index("Lost(why);"))
        for name, act in (("Kill", "Unit::Kill(player, boss);"), ("Blow", "Unit::Kill(player, boss);"),
                          ("Phase2", "furyMs = elapsed;"), ("IntoPhase2", "Unit::Kill(azil, player);")):
            with self.subTest(name=name):
                body = self.method(name)
                self.assertEqual(body.count("AzilHeld(player, map)"), 1)
                self.assertLess(body.index("S::FixtureFailure(player->IsAlive())"), body.index("AzilHeld(player, map)"))
                self.assertLess(body.index("AzilHeld(player, map)"), body.index(act))
        for name in ("WipeBack", "AzilBack", "Cleanup", "Settle"):
            with self.subTest(name=name):
                self.assertNotIn("AzilHeld(", self.method(name))

    def test_every_fault_is_the_lib_s_named_on_its_cause_and_every_give_up_counts_ticks(self):
        for name, fault in (("CorborusIntro", "S::IntroFailure("), ("SlabhideIntro", "S::LandingFailure("),
                            ("Phase2", "S::Phase2Failure(")):
            with self.subTest(name=name):
                body = self.method(name)
                self.assertIn(fault, body)
                self.assertLess(body.index("clock.GivenUp("), body.index(fault))
        for name in ("CorborusIntro", "SlabhideIntro", "Engage", "Phase2", "Read"):
            with self.subTest(name=name):
                body = self.method(name)
                self.assertIn("clock.GivenUp(", body)
                self.assertNotRegex(body, r"phaseMs\s*[<>]=?")  # time alone never gives up
                self.assertIn("Step(false);", body)  # R11: the step that timed out names itself

    def test_s6_s_teleporter_fails_on_its_box_and_a_box_never_reached_is_no_data(self):
        """S6 measures the teleporter itself (the PM's ruling of 2026-12-23): the fixture's box read on the tick 30002
        fires; given up with him not in her room, teleport_not_taken writes his reading (C7's FAIL) and
        fixture_not_at_trigger fails the stimulus (no data)."""
        fire = self.method("Fire")
        self.assertIn("fireInBox = teleporter && player->IsInAreaTriggerRadius(teleporter);", fire)
        self.assertLess(fire.index("fireInBox = "), fire.index("SendTrigger(player, TeleporterTrigger"))
        watch = self.method("Watch")
        self.assertLess(watch.index("clock.GivenUp(LeaderUpMs)"), watch.index("Step(false);"))
        self.assertLess(watch.index("Step(false);"), watch.index("Lost(S::TeleportFailure(fireInBox));"))
        self.assertNotIn("ElevatorFailure", self.native())
        lost = self.method("Lost")
        reading = lost.index('why == "teleport_not_taken"')
        self.assertLess(reading, lost.index("Fail(why);"))  # the other cause falls through to the failure
        self.assertIn("TeleportLine();", lost)  # S6's line, through TeleportLine since r2 N-1

    def test_every_trigger_replay_needs_the_fixture_in_its_box_or_fails_on_placement(self):
        """r1 C-1 and I-1: the core drops a trigger from outside its box before any script runs
        (MiscHandler.cpp:754-759). Each replay reads the box on its tick; out of it the stimulus fails
        fixture_not_at_trigger (no line: no data), never an instance fault, never a C2b reading."""
        send = self.method("SendTrigger")
        self.assertIn("bool const inBox = at && player->IsInAreaTriggerRadius(at);", send)
        self.assertLess(send.index("bool const inBox"), send.index('Fail("fixture_not_at_trigger");'))
        self.assertLess(send.index('Fail("fixture_not_at_trigger");'), send.index("Send(player, packet, what)"))
        box = self.method("Box")
        self.assertLess(box.index('SendTrigger(player, SlabhideTrigger, "box")'), box.index("boxInBox = true;"))
        self.assertLess(box.index("boxInBox = true;"), box.index('Phase("hold");'))
        for name in ("CorborusIntro", "SlabhideIntro"):
            with self.subTest(name=name):
                body = self.method(name)
                self.assertLess(body.index("SendTrigger("), body.index("introInBox = true;"))
        self.assertIn("moment.inBox = introInBox;", self.method("CorborusIntro"))
        lost = self.method("Lost")
        softlock_read = lost[lost.index("bool const softlockRead"):lost.index("bool const teleportRead")]
        self.assertNotIn("fixture_not_at_trigger", softlock_read)
        self.assertEqual(self.native().count("C::FormatSoftlockStim(boxInBox, "), 2)  # Lost's and the clear's

    def test_each_wipe_reads_its_precondition_on_the_wipe_s_tick(self):
        """r1 I-4 and I-5: S2's two walls closed, and S8's summoned followers alive, read on the tick of the wipe."""
        hold = self.method("WipeHold")
        self.assertIn("wallsClosedAtWipe = WallsClosed(map);", hold)
        self.assertLess(hold.index("wallsClosedAtWipe = "), hold.index("Unit::Kill(boss, player);"))
        into = self.method("IntoPhase2")
        self.assertIn("followersAtWipe = Copies(map, L::NPC_DEVOUT_FOLLOWER, true);", into)
        self.assertLess(into.index("followersAtWipe = "), into.index("Unit::Kill(azil, player);"))
        closed = self.method("WallsClosed")
        self.assertIn("Table().walls", closed)
        self.assertIn("GO_STATE_READY", closed)  # shut, never only "not open"
        line = self.method("WipeLine")
        for word in ("w.wallsClosedAtWipe = wallsClosedAtWipe;", "w.followersAtWipe = followersAtWipe;"):
            self.assertIn(word, line)

    def test_s6_s_party_stands_30_yd_of_real_path_toward_millhouse_off_the_trigger(self):
        """r2 N-1 and N-2, superseding r1 I-7's approach: the three stand BehindYards of navmesh path from the fixture
        on the teleporter toward Millhouse's first spot, the way into the dungeon, facing him, outside 30002's box,
        and must come along. Only a real navmesh path counts (PATHFIND_NORMAL, as Read's M5), never PathGenerator's
        straight-line or shortcut fallback; no such spot fails party_behind_unreachable. The line records the spot's
        path length and straight distance."""
        text = self.native()
        self.assertRegex(text, r"constexpr float BehindYards = 30\.0f;")
        self.assertRegex(text, r"constexpr float MillhouseZ = 316\.893f;")
        found = re.search(r"BehindSpot\(Player\* \w+\)\n    \{\n(.*?)^    \}$", text, re.M | re.S)
        self.assertIsNotNone(found, "one BehindSpot(player)")
        spot = found.group(1)
        for word in ("CalculatePath(MillhouseX, MillhouseY, MillhouseZ, false)",
                     "path.GetPathType() != PATHFIND_NORMAL", "GetAreaTrigger(TeleporterTrigger)", "IsWithinBox(",
                     "BehindYards"):
            self.assertIn(word, spot)
        for word in ("GetAreaTriggerTeleport(EntranceTrigger)", "PATHFIND_NOPATH"):
            self.assertNotIn(word, spot)
        behind = self.method("Behind")
        self.assertIn("BehindSpot(player)", behind)
        self.assertIn('Fail("party_behind_unreachable")', behind)
        self.assertNotIn("player->GetPositionX()", behind)
        self.assertIn("player->GetAngle(", behind)  # facing him
        self.assertIn("behindPathYd = at->pathYd;", behind)
        self.assertIn("behindStraightYd = at->straightYd;", behind)
        line = self.method("TeleportLine")
        self.assertRegex(line, r"C::FormatTeleportStim\(arrivals->Members\(\), arrivals->Reached\(\), "
                               r"arrivals->SlowestMs\(\), behindPathYd,\s+behindStraightYd\)")
        self.assertEqual(text.count("TeleportLine();"), 2)  # Lost's and the arrivals'
        self.assertEqual(text.count("C::FormatTeleportStim("), 1)

    def test_s6_s_spot_lies_on_the_way_in_never_back_toward_the_arrival(self):
        """r2 N-1: 6196's arrival is 13.6 yd from 30002, so no spot BehindYards back along that approach exists.
        Millhouse's first spot is far enough that any navmesh path there holds one, a path never being shorter than
        the straight line, and the source's target is his spawn."""
        text = self.native()
        yards = float(re.search(r"constexpr float BehindYards = ([\d.]+)f;", text).group(1))
        target = tuple(float(re.search(rf"constexpr float Millhouse{axis} = ([\d.]+)f;", text).group(1))
                       for axis in "XYZ")
        self.assertLess(math.dist(TELEPORTER, ARRIVAL_6196), yards)
        self.assertAlmostEqual(math.dist(TELEPORTER[:2], ARRIVAL_6196[:2]), 13.6, places=1)
        self.assertGreater(math.dist(TELEPORTER, target), yards)
        self.assertLess(math.dist(target, MILLHOUSE_SPAWN), 1.0)
        half = max(TELEPORTER_BOX[3], TELEPORTER_BOX[4]) / 2
        self.assertGreater(yards, math.hypot(half, half))  # 30 yd of path can leave the box; the native still checks

    @unittest.skipUnless(DUNGEONS.is_file(), "dungeons.json is local only (tools/cata); DOJO_DUNGEONS_JSON names it")
    def test_s6_s_geometry_is_dungeons_json_s(self):
        stonecore_json = json.loads(DUNGEONS.read_text(encoding="utf-8"))["stonecore"]
        trigger, = (t for t in stonecore_json["triggers"] if t["id"] == 30002)
        self.assertEqual(tuple(trigger["pos"]) + tuple(trigger["box"]), TELEPORTER_BOX)
        self.assertAlmostEqual(trigger["pos"][2] - TELEPORTER[2], 1.5, places=3)  # its floor 1.5 yd below the centre
        self.assertEqual(tuple(stonecore_json["portal"]["arrival"][:3]), ARRIVAL_6196)
        self.assertEqual(stonecore_json["portal"]["trigger"], 6196)

    def test_s2_s_wipe_waits_for_both_walls_up_to_c3_s_bar(self):
        """r2 N-3: her walls shut from an AI event 4 s into her pull, on her map's passes. The wipe holds until both
        read shut, bounded at engage + C3's 6 s, so harness timing never reads them open; past the bound, open is a
        real G8 FAIL."""
        self.assertRegex(self.native(), rf"constexpr uint64 WallsClosedMs = {stonecore.WALLS_CLOSED_MS};")
        hold = self.method("WipeHold")
        wait = hold.index("Current().boss == Boss::Slabhide && !WallsClosed(map) && elapsed - engagedMs < "
                          "WallsClosedMs")
        self.assertLess(hold.index("clock.GivenUp(WipeAfterMs)"), wait)
        self.assertLess(wait, hold.index("wallsClosedAtWipe = WallsClosed(map);"))
        self.assertLess(wait, hold.index("Unit::Kill(boss, player);"))

    def test_the_deadband_s_sampling_is_described_as_it_runs(self):
        """r2 N-5: after a stall the carried excess drains as back-to-back samples; never "at least SampleMs apart"."""
        text = RUN_H.read_text(encoding="utf-8")
        self.assertNotIn("at least SampleMs", text)
        self.assertIn("on average every SampleMs", text)

    def test_azil_s_evade_is_named_on_its_cause(self):
        """r1 M-1: her evade despawns her in the same call, so the next tick finds her copy gone or dead with no
        corpse (DeathState::Dead, never a kill's corpse): azil_evaded."""
        held = self.method("AzilHeld")
        self.assertIn("moment.vanished = ", held)
        self.assertIn("DeathState::Dead", held)
        self.assertLess(held.index("moment.vanished = "), held.index("S::AzilStartFailure(moment)"))

    def test_phase2_not_reached_is_named_only_with_earth_fury_never_begun(self):
        """r1 M-2: furyBegan is read on every tick of the wait, never assumed: her fury shield, Earth Fury's visual
        (79002) or her flight."""
        p2 = self.method("Phase2")
        self.assertNotIn("moment.furyBegan = false;", p2)
        self.assertIn("moment.furyBegan = furyBegan;", p2)
        self.assertIn("AzilFuryVisual", p2)
        self.assertLess(p2.index("furyBegan = furyBegan ||"), p2.index("clock.GivenUp(Phase2WaitMs)"))
        self.assertRegex(self.native(), r"AzilFuryVisual = 79002")

    def test_m5_is_the_planned_path(self):
        """r1 M-5: PathGenerator's path from the restart to Corborus, named as planned (no tank walks it in S4)."""
        read = self.method("Read")
        self.assertIn("r.plannedPathYd = path.getPathLength();", read)
        self.assertNotIn("pathYd", read.replace("plannedPathYd", ""))

    def test_the_quick_kill_puts_the_boss_s_auras_on_the_fixture_before_its_blow(self):
        kill = self.method("Kill")
        for word in ("kill.KillDue(elapsed)", "L::PlayerAuras(", "D::KillFailure(moment)"):
            self.assertLess(kill.index(word), kill.index("Unit::Kill(player, boss);"))
        self.assertLess(kill.index("Unit::Kill(player, boss);"), kill.index("kill.Killed(elapsed);"))
        sample = self.method("Sample")
        self.assertLess(sample.index("kill.SampleDue(elapsed)"), sample.index("C::FormatQuickKillStim("))
        self.assertIn("IsPassive()", sample)

    def test_r10_counts_the_copies_alive_at_each_boss_summon_s_add_to_world(self):
        text = self.native()
        found = re.search(r"void OnCreatureAddWorld\(Creature\* \w+\) override\n    \{\n(.*?)^    \}$", text,
                          re.M | re.S)
        self.assertIsNotNone(found, "the summon hook")
        body = found.group(1)
        for word in ("watchEntry.load(", "watchInstance.load(", "IsAlive()", "aliveBeforeMax"):
            self.assertIn(word, body)

    def test_the_restart_reads_its_point_from_the_box_its_prep_left_the_fixture_in(self):
        read = self.method("Read")
        for word in ("CorborusTrigger", "SlabhideTrigger", "IsInAreaTriggerRadius(", "C::FormatRestartStim("):
            self.assertIn(word, read)
        self.assertLess(read.index("clock.Settled()"), read.index("C::FormatRestartStim("))

    def test_a_boss_that_never_came_back_writes_its_restart_line(self):
        """The audit's rule B (PM 2026-12-24): what S4 tests went wrong, so its line is written past G11's bar and the
        stimulus ends without a failure of its own. A fault of the stimulus still ends without a line."""
        read = self.method("Read")
        self.assertNotIn('Fail("boss_not_back")', read)
        self.assertIn('Note("boss_not_back");', read)
        self.assertIn("C::FormatRestartStim(S::NotBack(*point, ", read)
        order = [read.index(word) for word in ("clock.GivenUp(ReadWaitMs)", "Step(false);",
                                               "C::FormatRestartStim(S::NotBack(", 'Phase("cleanup");')]
        self.assertEqual(order, sorted(order))
        self.assertIn('Fail("restart_point_unknown");', read)
        self.assertLess(read.index('Fail("restart_point_unknown");'), order[0])

    def test_s8_reads_the_fixture_s_health_before_each_refill_up_to_its_own_wipe(self):
        """The PM, 2026-12-24: his health is read, never estimated. Each tick's sample comes before the check that finds
        him dead and before the refill, and the stimulus's own blow ends the watch."""
        health = self.method("Health")
        self.assertIn("Current().step == S::Step::AzilWipe", health)
        self.assertIn("fixture.Sample(player->IsAlive() ? player->GetHealth() : 0, player->GetMaxHealth());", health)
        for name in ("Settle", "Engage", "Phase2", "IntoPhase2"):
            with self.subTest(name=name):
                body = self.method(name)
                order = [body.index(word) for word in ("Health(player);", "S::FixtureFailure(player->IsAlive())",
                                                       "player->SetFullHealth();")]
                self.assertEqual(order, sorted(order))
        into = self.method("IntoPhase2")
        self.assertLess(into.index("Unit::Kill(azil, player);"), into.index("fixture.Wiped();"))
        self.assertIn("fixture = S::FixtureWatch();", self.method("Start"))
        line = self.method("WipeLine")
        for word in ("w.fixtureMaxHp = fixture.MaxHp();", "w.fixtureMinHp = fixture.MinHp();",
                     "w.fixtureDied = fixture.Died();"):
            self.assertIn(word, line)

    def test_s8_s_fixture_dead_before_its_wipe_writes_the_line_then_fails(self):
        """His death is the stimulus's own fault: the line says so, and the stimulus still ends fixture_died."""
        died = self.method("Died")
        order = [died.index(word) for word in ("Current().step == S::Step::AzilWipe && !wiped",
                                               "intoP2Ms = furyMs ? uint32(elapsed - *furyMs) : 0;",
                                               "WipeLine(false);", "Fail(why);")]
        self.assertEqual(order, sorted(order))
        for name in ("Settle", "Engage", "Phase2", "IntoPhase2"):
            with self.subTest(name=name):
                self.assertIn("!why.empty()) { Died(why); return; }", self.method(name))

    def test_s8_and_s9_print_the_observer_s_own_evade_count(self):
        """Gate rule H: S8's is expected 0 (a full party death is no evade), S9's 1. S8 keeps the count at the end of
        the watch after its wipe: its line comes after her second pull, and an evade in that one is not the wipe's."""
        watch = self.method("AzilBack")
        self.assertRegex(watch, r"if \(since < S::BackWatchMs\)\n\s+return;\n"
                                r"\s+wipeEvades = C::AzilEvadesSoFar\(instance\);\n\s+if \(!backMs\)")
        self.assertIn("w.evades = wipeEvades;", self.method("WipeLine"))
        self.assertIn("wipeEvades.reset();", self.native())
        self.assertIn("e.evades = C::AzilEvadesSoFar(instance);", self.method("EvadeLine"))
        self.assertIn('#include "DojoStonecoreObserver.h"', self.native())

    def test_s9_s_fixture_leaves_her_fight_alive_by_the_core_s_own_way(self):
        """The PM, 2026-12-24: the move to the entrance must not be what resets her. It keeps his combat; once he has
        arrived she must still be in her fight (AzilHeld, else a named failure and no line), and only then his combat
        ends, which leaves her nobody to fight."""
        self.assertRegex(self.method("Engage"), r"case S::Step::AzilEvade:\n\s+Phase\(\"evade_hold\"\);\n\s+break;")
        for state, name in (("evade_hold", "EvadeHold"), ("leave", "Leave"), ("entrance", "Entrance"),
                            ("evade_back", "EvadeBack")):
            with self.subTest(state=state):
                self.assertIn(f'else if (state == "{state}") {name}(player, map);', self.native())
        hold = self.method("EvadeHold")
        order = [hold.index(word) for word in ("S::FixtureFailure(player->IsAlive())", "AzilHeld(player, map)",
                                               "clock.GivenUp(EvadeAfterMs)", 'Phase("leave");')]
        self.assertEqual(order, sorted(order))
        leave = self.method("Leave")
        self.assertIn('Phase("entrance");', leave)
        order = [leave.index(word) for word in ("S::FixtureFailure(player->IsAlive())", "AzilHeld(player, map)",
                                                "Away(player);", 'Phase("entrance");')]
        self.assertEqual(order, sorted(order))
        self.assertRegex(leave, r"if \(First\(\)\)\n\s+\{\n\s+Away\(player\);\n\s+return;\n\s+\}")
        self.assertNotIn("CombatStop(", leave)
        for name in ("EvadeHold", "Leave", "Entrance", "EvadeBack"):
            with self.subTest(name=name):
                for act in ("EnterEvadeMode(", "DespawnO", "Unit::Kill(", "SetBossState(", "StandUp("):
                    self.assertNotIn(act, self.method(name))

    def test_s9_ends_his_combat_only_after_she_was_updated_with_him_at_the_entrance(self):
        """The review's M-1 (#824): his arrival, the look at her and the end of his combat came in one world tick, so
        no look could show that the move had reset her. Ticks alone don't settle it: the core gives a dungeon's
        creatures one tick in three at most, and waits for its map interval before it begins the three again."""
        entrance = self.method("Entrance")
        order = [entrance.index(word) for word in (
            "S::FixtureFailure(player->IsAlive())", "AzilHeld(player, map)", "clock.Begin(elapsed);",
            "clock.Tick(elapsed);", "clock.GivenUp(EntranceMs)", "player->RemoveAurasDueToSpell(spell);",
            "player->CombatStop(true);", "leftMs = elapsed;", 'Phase("evade_back");')]
        self.assertEqual(order, sorted(order))
        self.assertRegex(entrance, r"if \(!clock\.GivenUp\(EntranceMs\)\)\n\s+return;")
        self.assertEqual(self.native().count("leftMs = elapsed;"), 1)

    def test_s9_leaves_before_azil_put_anything_on_him(self):
        """Her first aura on a player is the curse, 6 s into her fight: before it nothing of hers is on him."""
        waits = dict(re.findall(r"constexpr uint64 (EvadeAfterMs|EntranceMs) = (\d+);", self.native()))
        self.assertEqual(set(waits), {"EvadeAfterMs", "EntranceMs"})
        after = int(waits["EvadeAfterMs"])
        self.assertGreaterEqual(int(waits["EntranceMs"]), 100)  # ten of the core's map intervals
        azil = (Path(__file__).resolve().parents[2] / "modules/mod-leeroy/src/Dungeons/Stonecore/Azil.cpp").read_text(
            encoding="utf-8")
        curse = int(re.search(r"ScheduleEvent\(EVENT_CURSE_OF_BLOOD, (\d+)s, 0, PHASE_ONE\)", azil).group(1))
        self.assertLess(after + int(waits["EntranceMs"]), curse * 1000)
        self.assertGreaterEqual(after, 3000)  # and she is well in her fight

    def test_s9_s_fixture_dead_on_the_way_says_so_and_fails(self):
        """The PM, 2026-12-24: a death on the way out reads "no data", never an evade seen."""
        died = self.method("Died")
        self.assertRegex(died, r"if \(Current\(\)\.step == S::Step::AzilEvade\)\n\s+EvadeLine\(false\);")
        self.assertLess(died.index("EvadeLine(false);"), died.index("Fail(why);"))
        for name in ("EvadeHold", "Leave", "Entrance", "EvadeBack"):
            with self.subTest(name=name):
                body = self.method(name)
                self.assertIn("!why.empty()) { Died(why); return; }", body)
                self.assertLess(body.index("Died(why);"), body.index("player->SetFullHealth();"))
        self.assertIn("e.fixtureAlive = fixtureAlive;", self.method("EvadeLine"))

    def test_a_boss_is_back_only_after_no_living_one_was_seen(self):
        """The review's R19 (#824): otherwise the boss of the wiped pull reads as its own return, at once."""
        self.assertRegex(self.method("Back"), r"if \(!boss \|\| !boss->IsInWorld\(\) \|\| !boss->IsAlive\(\)\)\n\s+\{\n"
                                              r"\s+goneSeen = true;\n\s+return;\n\s+\}\n"
                                              r"\s+if \(!goneSeen\)\n\s+return;\n\s+backMs = since;")
        self.assertEqual(self.native().count("goneSeen = true;"), 1)

    def test_s9_reads_her_back_at_her_spot_in_full_health_and_kills_nobody(self):
        """She stays at home, unhurt. One that never came back writes its line too (the audit's rule B)."""
        self.assertIn("backFull = boss->IsFullHealth();", self.method("Back"))
        back = self.method("EvadeBack")
        # Nothing is written before the whole watch, counted once from his combat's end.
        self.assertRegex(back, r"\n        uint64 const since = elapsed - leftMs;\n        Back\(map, since\);\n"
                               r"        if \(since < S::BackWatchMs\)\n            return;\n        if \(!backMs\)")
        self.assertEqual(back.count("EvadeLine("), 2)  # the two below; Died writes its own
        self.assertRegex(back, r'Note\("azil_never_back"\);\n\s+Step\(false\);\n\s+EvadeLine\(true\);\n'
                               r'\s+Phase\("cleanup"\);')
        self.assertRegex(back, r"\n        EvadeLine\(true\);\n\s+StepDone\(\);\n$")
        line = self.method("EvadeLine")
        for word in ("e.backMs = backMs ? uint32(*backMs) : uint32(S::BackWatchMs);", "e.backDist = backDist;",
                     "e.attackable = backAttackable;", "e.backFull = backFull;"):
            self.assertIn(word, line)
        self.assertEqual(self.native().count("C::FormatAzilEvadeStim("), 1)

    def test_a_forced_pull_goes_on_its_step_s_line(self):
        """The audit's rule G (PM 2026-12-24): each phase clears forced, so the step keeps its own flag, from its first
        phase to its line; a wipe's second pull is in the same step."""
        text = self.native()
        self.assertIn("C::FormatStep(S::KindName(start.kind), S::StepWord(Current()), ok, stepForced)", text)
        pulled = self.method("Pulled")
        self.assertIn("stepForced = true;", pulled)
        begin = self.method("Begin")
        self.assertIn("stepForced = false;", begin)
        self.assertLess(begin.index("stepForced = false;"), begin.index("switch (Current().step)"))
        phase = re.search(r"void Phase\(std::string const& next\) \{[^\n]*\}", text).group(0)
        self.assertIn("forced = false;", phase)
        self.assertNotIn("stepForced", phase)

    def test_a_boss_that_never_came_back_from_its_wipe_gives_its_step_up_before_its_line(self):
        """The review's M1 (#777): without its step's line, a pull that was forced is named nowhere."""
        for name, note in (("WipeBack", "boss_never_back"), ("AzilBack", "azil_never_back")):
            with self.subTest(name=name):
                self.assertRegex(self.method(name), rf'Note\("{note}"\);\n\s+Step\(false\);\n\s+WipeLine\(false\);\n'
                                                    r'\s+Phase\("cleanup"\);')

    def test_a_wipe_lost_after_its_reading_gives_its_step_up_once(self):
        """The review's M1 (#777): Lost writes the step's line with the wipe's, unless its caller already gave it up
        (a boss not attackable or never engaged). One line a step: written marks it, the next step clears it."""
        self.assertRegex(self.method("Lost"), r"if \(!stepWritten\)\n\s+Step\(false\);\n\s+WipeLine\(false\);")
        step = self.method("Step")
        self.assertIn("stepWritten = true;", step)
        self.assertIn("C::FormatStep(", step)
        begin = self.method("Begin")
        self.assertIn("stepWritten = false;", begin)
        self.assertLess(begin.index("stepWritten = false;"), begin.index("switch (Current().step)"))

    def test_azil_s_start_undone_after_s8_s_wipe_keeps_its_reading(self):
        """The review's M2 (#777): what goes wrong once the wipe's watch was read is its own result, so AzilHeld leaves
        by Lost: S8's line with no kill. Before the wipe Lost is the named failure it was."""
        held = self.method("AzilHeld")
        self.assertNotIn("Fail(", held)
        self.assertIn("Lost(why);", held)
        lost = self.method("Lost")
        self.assertIn("wiped && (Current().step == S::Step::Wipe || Current().step == S::Step::AzilWipe)", lost)
        self.assertLess(lost.index("Fail(why);"), lost.index("WipeLine(false);"))

    def test_cleanup_resurrects_and_heals_every_member_and_restores_the_level(self):
        cleanup = self.method("Cleanup")
        member = cleanup[cleanup.index("if (Player* bot = Member(i))"):cleanup.index("bot->TeleportTo(")]
        for word in ("bot->ResurrectPlayer(1.0f);", "bot->SpawnCorpseBones();", "bot->CombatStop(true);",
                     "bot->SetFullHealth();"):
            self.assertIn(word, member)
        self.assertIn("GiveLevel(uint8(FixtureLevel))", cleanup)
        logout = self.method("Logout")
        self.assertLess(logout.index("PlayerUnbindInstance("), logout.index("Dojo::LogoutRaidFixture("))



class CliTest(unittest.TestCase):
    def shown(self, stimuli):
        """What `realm sc-stim` prints below its verdict for a report of these stimuli's lines."""
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        report = {"ok": True, "out": "x", "gates": [{"name": "C7", "verdict": "pass", "detail": "as designed"}],
                  "stimuli": [{"name": name, "observation": {"lines": lines}} for name, lines in stimuli.items()]}
        with patch.object(stonecore_stim, "run", return_value=report), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(entry.main(["realm", "--layout", str(synthetic.write()), "sc-stim"]), 0)
        verdict, *below = [line.strip() for line in out.getvalue().splitlines()]
        self.assertEqual(verdict, "Stonecore stimuli: passed (x)")
        self.assertEqual(below[0], "C7: pass (as designed)")
        return below[1:]

    def test_the_evades_are_printed_as_written_after_the_gates(self):
        """The review's I-1 (#824): S9 shows that C9's count of evades can rise. C9-S9 and C9-S8 read them now, and a
        person still sees them as written, a line no gate could read too, beside what they should be."""
        nine = "(expected evades=1 fixture_alive=1; C9-S9 reads these two)"
        eight = "(expected evades=0; C9-S8 reads it)"
        wipe = judge_azil_wipe().replace(" evades=0", "")
        step = judge_step("azil-evade", "azil-evade", "timeout")
        never = AZIL_EVADE.replace("evades=1", "evades=0")
        for stimuli, s9, s8 in (
                ({"azil-evade": [AZIL_EVADE], "azil-wipe": [wipe + " evades=0"]}, AZIL_EVADE, "evades=0"),
                ({"azil-evade": [step, never], "azil-wipe": [wipe + " evades=1"]}, never, "evades=1"),
                ({"azil-evade": [step], "azil-wipe": [wipe]}, "no line", "no evades"),
                ({"azil-evade": [AZIL_EVADE, never], "azil-wipe": [wipe + " evades=x evades=0"]},
                 f"{AZIL_EVADE}; {never}", "evades=x evades=0"),
                ({}, "no line", "no line")):
            with self.subTest(s9=s9, s8=s8):
                self.assertEqual(self.shown(stimuli), [f"S9: {s9} {nine}", f"S8: {s8} {eight}"])

    def test_the_command_s_help_and_the_report_s_scope_name_s9(self):
        from leeroy_dojo import __main__ as entry
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            entry.main(["realm", "--help"])
        self.assertIn("(S1-S4,S6-S9:G8,G9,G11,C2b,C5b,C7,C9-S9,C9-S8)", "".join(out.getvalue().split()))
        self.assertIn("S1-S4 and S6-S9: G8, G9, G11, C2b, C5b, C7, C9-S9 and C9-S8", stonecore_stim.DUNGEON.scope)

    def test_realm_sc_stim_runs_the_stimuli_and_exits_on_their_verdict(self):
        from leeroy_dojo import __main__ as entry
        from leeroy_dojo.realm.layout import LayoutError
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            with self.subTest(ok=ok), patch.object(stonecore_stim, "run", return_value={"ok": ok, "out": "x"}) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "sc-stim"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(stonecore_stim, "run", side_effect=LayoutError("live realm online")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "sc-stim"]), 1)


if __name__ == "__main__":
    unittest.main()
