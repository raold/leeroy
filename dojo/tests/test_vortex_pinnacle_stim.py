"""The Vortex Pinnacle stimuli's table for the shared runner (Task 9, task9-stim-design.md and the PM's rulings of
2026-12-24): three boots, S5's two restarts the second and third with what each prep hands over, every stimulus judged
on its own span of its boot's log, and S9 named as not run until the dungeon-clear route exists."""

import argparse
import contextlib
import io
import json
import re
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from leeroy_dojo.realm import cli, found_run, stim, stonecore_stim, vortex_pinnacle, vortex_pinnacle_stim
import test_stonecore_stim  # their harnesses by module: a TestCase imported by name would run here again
import test_tjs_stim
from test_tott_stim import stage_world
from test_vortex_pinnacle_judge import (BOXES, box, clean, followers, gale, own_lines, pull, quickkill, restart, slip,
                                        step, wipe)

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "modules" / "mod-dojo" / "src" / "Runtime"
NATIVE = RUNTIME / vortex_pinnacle_stim.NATIVE
STIM_H = ROOT / "modules" / "mod-dojo" / "src" / "Lib" / "DojoVortexPinnacleStim.h"
CLEANUP_S = 120  # the runner's margin past a native deadline for its cleanup and the far teleport home
BOSSES = vortex_pinnacle.BOSSES
# What each prep leaves behind: the instance its fixture logged out in, and the word the restart needs of it.
PREPS = {"restart-prep ertan": (77, "0,12,1,0,5404003,5404009"), "restart-prep altairus": (78, "1,9,1,0,5404101")}
RESTARTS = {f"restart {instance} {word}": prep.split()[1] for prep, (instance, word) in PREPS.items()}


class TableTest(unittest.TestCase):
    def setUp(self):
        self.d = vortex_pinnacle_stim.DUNGEON

    def test_three_boots_in_the_designed_order(self):
        prepared = ("restart", stim.PREPARED)
        self.assertEqual(self.d.sessions, (
            (*(("quickkill", b) for b in BOSSES), *(("wipe", b) for b in BOSSES), ("restart-prep", "ertan")),
            (prepared, ("restart-prep", "altairus")),
            (prepared, ("box", None), ("gale", None), ("followers", None))))
        self.assertEqual(len(self.d.session_names), 3)
        self.assertEqual(len(set(self.d.session_names)), 3)

    def test_every_stimulus_with_a_line_runs_but_s9_and_that_is_said(self):
        names = {name for session in self.d.sessions for name, _ in session}
        self.assertEqual(vortex_pinnacle_stim.NOT_RUN, ("reentry",))
        self.assertEqual(names - {"restart-prep"}, set(vortex_pinnacle.STIM) - set(vortex_pinnacle_stim.NOT_RUN))
        self.assertIn("S9 is not run", self.d.scope)

    def test_the_native_knows_every_stimulus_and_the_table_runs_every_one_it_knows(self):
        listed = re.search(r"KindName\(Kind kind\);  // (.*)$", STIM_H.read_text(encoding="utf-8"), re.M)
        self.assertEqual({name for session in self.d.sessions for name, _ in session}, set(listed[1].split(", ")))

    def test_each_restart_follows_a_prep_at_its_point_and_gets_its_word(self):
        for before, after in zip(self.d.sessions, self.d.sessions[1:]):
            self.assertEqual(before[-1][0], "restart-prep")
            self.assertEqual(after[0], ("restart", stim.PREPARED))
        self.assertEqual([s[-1][1] for s in self.d.sessions[:-1]], list(vortex_pinnacle.RESTART_LEG))
        self.assertTrue(self.d.carry)

    def test_it_is_judged_by_the_vortex_pinnacles_judge_on_its_stimulus_gates(self):
        self.assertIs(self.d.judge, vortex_pinnacle.stimulus_gates)
        self.assertEqual(self.d.gates, vortex_pinnacle.STIM_GATES)
        self.assertEqual(self.d.key, "vp")  # `dojo vp`, its dojo-vp status rows and vp- tokens

    def test_the_log_tags_are_every_word_the_judge_reads_a_stimulus_by(self):
        """Without one of them the judge would read a stimulus as if the instance had said nothing."""
        j = vortex_pinnacle
        self.assertEqual(set(self.d.log_tags), {j.STIM_TAG, j.STEP_TAG, j.SLIP_TAG, j.CATCH_TAG, j.ENCOUNTER_TAG,
                                                  j.END_TAG})
        said = {line.split()[0] for name, lines in clean().items() if name != "reentry-dc" for line in lines}
        self.assertEqual(said, set(self.d.log_tags))

    def test_it_takes_every_guard(self):
        pins = {(p.path, p.start, p.end, p.sha256) for p in self.d.core_pins}
        for theirs in (stonecore_stim.BOSS_RESET, stonecore_stim.RECEIVE_LOOP, stonecore_stim.NEAR_TELEPORT):
            with self.subTest(pin=theirs.start):
                self.assertIn((theirs.path, theirs.start, theirs.end, theirs.sha256), pins)
        self.assertEqual(len(pins), 3)
        self.assertTrue(all("DojoVortexPinnacleStimulus.cpp" in p.why for p in self.d.core_pins))
        self.assertEqual(self.d.presence_gap_s, 300)
        self.assertTrue(self.d.live_guards)
        self.assertEqual(self.d.overlay, found_run.OVERLAY)
        self.assertEqual(self.d.slugs, ("vortex-pinnacle", "vortex-pinnacle-creatures"))

    def test_its_tokens_fit_the_native_rule(self):
        for session in self.d.sessions:
            for name, arg in session:
                arg = 4294967295 if arg == stim.PREPARED else arg  # the widest instance id
                label = name + (f"-{arg}" if arg is not None else "")
                self.assertRegex(f"{self.d.key}-{label}-{'f' * 12}", r"^vp-[a-z0-9-]{1,60}$")

    def test_the_runners_deadline_outlasts_the_natives_own_by_its_cleanup(self):
        found = re.findall(r"inline constexpr uint32_t TrialMs = (\d+);", STIM_H.read_text(encoding="utf-8"))
        self.assertEqual(len(found), 1)
        self.assertGreaterEqual(self.d.deadline_s - int(found[0]) / 1000, CLEANUP_S)
        self.assertEqual(self.d.deadlines, ())

    def test_the_command_line_runs_it_and_says_what_it_found(self):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        args = parser.parse_args(["realm", "--layout", "x", "vp-stim"])
        gate = dict(name="C4", verdict="no data", detail="no S9")
        for ok, code in ((True, 0), (False, 1)):
            with self.subTest(ok=ok), patch.object(cli, "load", return_value="the layout"), \
                    patch.object(vortex_pinnacle_stim, "run", return_value=dict(ok=ok, out="o", gates=[gate])) as run, \
                    contextlib.redirect_stdout(io.StringIO()) as said:
                self.assertEqual(cli.run(args), code)
                run.assert_called_once_with("the layout")
                self.assertIn("C4: no data (no S9)", said.getvalue())


def kills(*bosses):
    return [line for boss in bosses for line in pull(boss)]


def before(boss):
    """The clears that open the way to a boss."""
    return kills(*BOSSES[:BOSSES.index(boss)])


def reported():
    """Each stimulus's lines in Server.log, the instance's and the observer's own among them, as its plan has them (the
    library's PlanOf)."""
    lines = own_lines()
    return {**{f"quickkill {b}": [*before(b), *kills(b), quickkill(b)] for b in BOSSES},
            **{f"wipe {b}": [*before(b), *pull(b, 1, "wipe"), *pull(b, 2), wipe(b)] for b in BOSSES},
            **{f"restart-prep {b}": [*before(b), *kills(b), step("restart-prep", f"late-{b}")]
               for b in ("ertan", "altairus")},
            **{key: [slip(vortex_pinnacle.RESTART_LEG[point], 9), restart(point)] for key, point in RESTARTS.items()},
            "box": [*before("asaad"), *lines["box"]], "gale": [*before("altairus"), *lines["gale"]],
            "followers": [*kills("ertan"), *lines["followers"]]}


class VpNative:
    """`dojo vp` as the native stimulus answers it. It reports the lines it wrote itself; the instance's and the
    observer's stand only in the log."""

    def __init__(self, lines=None, fail=(), facts=None):
        self.lines = reported() if lines is None else lines
        self.fail = dict(fail)
        self.facts = {k: dict(instance=i, carry=w) for k, (i, w) in PREPS.items()} if facts is None else facts
        self.sent, self.trial = [], None

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo vp start "):
            self.trial = dict(key=" ".join(words[3:4] + words[5:]), name=words[3], token=words[4], polls=0)
            return "dojo vp: started"
        if text != "dojo vp status":
            return ""
        t = self.trial
        t["polls"] += 1
        out = dict(kind="dojo-vp", format=1, stimulus=t["name"], token=t["token"], state="login", failure="", notes=[],
                   lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
        if t["polls"] > 1:
            own = [line for line in self.lines[t["key"]] if line.startswith(("dojo_vp_stim ", "dojo_vp_step "))]
            out |= dict(state="done", failure=self.fail.get(t["key"], ""), cleanup=True, lines=own,
                        facts=self.facts.get(t["key"], {"instance": 70}))
        return "dojo-vp " + json.dumps(out)


class RunTest(unittest.TestCase):
    """The whole runner on the Vortex Pinnacle's own table, through the Temple's and the Stonecore's fakes, with each
    boot's Server.log written as the realm would."""

    _tjs = test_tjs_stim.RunTest
    stop, presence, ra, prepare = _tjs.stop, _tjs.presence, _tjs.ra, _tjs.prepare
    start = test_stonecore_stim.guarded_start
    ORDER = ([["quickkill", b] for b in BOSSES] + [["wipe", b] for b in BOSSES]
             + [["restart-prep", "ertan"], ["restart", "77", PREPS["restart-prep ertan"][1]],
                ["restart-prep", "altairus"], ["restart", "78", PREPS["restart-prep altairus"][1]], ["box"], ["gale"],
                ["followers"]])

    def setUp(self):
        test_tjs_stim.RunTest.setUp(self)  # the receive loop and the near teleport in its core, mod-leeroy off
        test_stonecore_stim.write_core(Path(self.layout.roots["core"]))  # BOSS_RESET beside them
        stage_world(self.layout, ("vortex-pinnacle", "vortex-pinnacle-creatures"),
                    vortex_pinnacle_stim.DUNGEON.hits)
        self.native, self.logged = VpNative(), 0
        self.edit = lambda lines: lines
        for p in (patch.object(stim.fggame, "now", return_value=None),
                  patch.object(stim.fggame, "script_path", return_value=Path("fg_game.py"))):
            p.start()  # stopped by the Temple's setUp's patch.stopall

    def keep_logs(self, layout, out, started_at):
        lines = ["World initialized"]
        for text in self.native.sent[self.logged:]:
            words = text.split()
            if words[:3] == ["dojo", "vp", "start"]:
                key = " ".join(words[3:4] + words[5:])
                lines += [f"dojo_stim_mark token={words[4]} at=start", *self.native.lines[key],
                          f"dojo_stim_mark token={words[4]} at=end", slip(30004, 1)]
        self.logged = len(self.native.sent)
        (Path(out) / "Server.log").write_text("\n".join(self.edit(lines)) + "\n", encoding="utf-8")
        return self._tjs.keep_logs(self, layout, out, started_at)

    def report(self):
        report = vortex_pinnacle_stim.run(self.layout, log=lambda _: None)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t.split()[3:4] + t.split()[5:] for t in self.native.sent if t.startswith("dojo vp start ")]

    def check(self, report, **others):
        """Every stimulus gate passes but `others`; C4 has no data as long as S9 isn't run, so no run passes yet."""
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]},
                         {g: "pass" for g in vortex_pinnacle.STIM_GATES} | {"C4": "no data"} | others, report)
        self.assertFalse(report["ok"])

    def test_runs_every_stimulus_in_three_boots_and_leaves_only_c4_open(self):
        report = self.report()
        self.check(report)
        self.assertEqual(self.starts(), self.ORDER)
        self.assertEqual(report["kind"], "dojo-vp-stim")
        self.assertEqual([c[0] for c in self.calls].count("start"), 3)
        self.assertEqual([c[1] for c in self.calls if c[0] == "logs"], list(vortex_pinnacle_stim.SESSIONS))
        self.assertTrue(report["stopped"])
        self.assertNotIn("logs_error", report)

    def test_the_instances_lines_reach_the_judge_from_the_log(self):
        """Without the slipstreams' and the catches' own lines G11, C2 and C9 could not pass; nor may the lines between
        two stimuli count."""
        self.edit = lambda lines: [line for line in lines if not line.startswith(("vp_catch", "vp_slipstream"))]
        report = self.report()
        verdicts = {g["name"]: g["verdict"] for g in report["gates"]}
        for gate in ("G11", "C2", "C9"):
            self.assertNotEqual(verdicts[gate], "pass", gate)
        self.assertEqual(verdicts["G8"], "pass")

    def test_a_pull_without_its_end_line_leaves_its_gate_without_data(self):
        """The observer writes it, not the stimulus, so only the log can tell."""
        def cut(lines):
            at = next(i for i, line in enumerate(lines) if line.startswith("dojo_vp_end boss=altairus pull=2"))
            return lines[:at] + lines[at + 1:]
        self.edit = lambda lines: cut(lines) if any("boss=altairus pull=2" in line for line in lines) else lines
        self.check(self.report(), G8="no data")

    def test_a_prep_without_its_word_stops_before_the_next_boot(self):
        self.native = VpNative(facts={"restart-prep ertan": dict(instance=77)})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual(self.starts(), self.ORDER[:7])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)

    def test_a_failing_line_fails_its_gate_alone(self):
        for key, line, gate in (("gale", gale(island="a"), "C3"), ("followers", followers(on_b=2), "C9"),
                                ("wipe altairus", wipe("altairus", killed=0), "G8"),
                                ("quickkill asaad", quickkill("asaad", auras_left="87474"), "G9")):
            with self.subTest(gate=gate):
                lines = reported()
                lines[key] = [x for x in lines[key] if not x.startswith("dojo_vp_stim")] + [line]
                self.native, self.logged = VpNative(lines=lines), 0
                self.check(self.report(), **{gate: "fail"})

    def test_a_box_the_member_never_got_into_leaves_c2_without_data(self):
        lines = reported() | {"box": before("asaad") + [x for t, p in BOXES
                                                       for x in box(t, p, in_box=int(t != 6652))]}
        self.native = VpNative(lines=lines)
        self.check(self.report(), C2="no data")


if __name__ == "__main__":
    unittest.main()


# The driver's lines are the judge's only source for most of what they say, and CI never compiles it. So this is every
# statement that writes a line's field, or a value one is read from, each with its condition, by the function it stands
# in; a write that isn't here fails too (test_every_field_of_a_line_is_filled_from_what_it_says).
WRITES = {
    "Start": ("*this = Trial();", "carry = start.carry;",
              "seenIn.store(0, REL); supremacyHits.store(0, REL); aliveBeforeMax.store(0, REL); "
              "summonsSeen.store(0, REL); for (std::atomic<uint64>& from : foughtFrom) from.store(0, REL);"),
    "First": ("if (entered) return false; entered = true; return true;",),
    "Step": ("stepWritten = true;",),
    "Update": ("if (!active) return; elapsed += diff; phaseMs += diff;",
               'if (placing && elapsed - sentMs > ArriveWaitMs) Lost("placement_not_acked"); return; } '
               "placing = false;"),
    "Place": ("placing = true; sentMs = elapsed; return true;",),
    "Watch": ("instance = map->GetInstanceId();", "seenIn.store(instance, REL);"),
    "Login": ("restart.misplaced = L::RelocateOnEnter(L::IslandOfGround(player->GetPositionX(), "
              "player->GetPositionY()), L::StatesOf(*ScriptOf(map))) ? 1 : 0;",),
    "Begin": ("stepWritten = pulled = forcedPull = sent = placed = false;",),
    "Pulled": ("bool const engaged = FoughtFrom() != 0; "
               "if (!engaged && !forced && clock.Ms() >= ForceAfterMs) { forced = true; "
               "(wiped ? forcedReturn : forcedPull) = true;",),
    "Engage": ("if (First()) clock.Begin(elapsed); else clock.Tick(elapsed);",
               'if (clock.GivenUp(EngageWaitMs)) Lost(boss->IsEngaged() ? "boss_fights_unseen" : "boss_no_engage"); '
               "return; } pulled = true;",
               'if (Current().step == S::Step::QuickKill) Phase("kill"); else if (Current().step == S::Step::Wipe && '
               '!wiped) Phase("hold"); else Phase("blow");'),
    "Blow": ('if (!Fighting(boss)) { Lost("boss_left_before_blow"); return; } Unit::Kill(player, boss);',
             "bool const done = script && script->GetBossState(uint32(Current().boss)) == DONE;",
             'if (Current().step == S::Step::Wipe) WipeLine(done); else if (!done) { Lost("boss_not_done"); return; }'),
    "Kill": ("player->SetFullHealth(); Creature* boss = BossOf(map, Current().boss); "
             'if (!Fighting(boss)) { Lost("boss_left_before_blow"); return; }',
             "for (uint32 spell : S::ListedAuras(Current().boss)) if (player->HasAura(spell)) held.push_back(spell);",
             "uint64 const into = FightMs(); if (!S::QuickKillDue(Current().boss, held, into)) { "
             "if (Current().boss == Boss::Asaad) UnderTheField(player, map); "
             "else if (Current().boss == Boss::Ertan) OntoVortex(player, boss); return; }",
             "quick = V::QuickKillStim{}; quick.boss = Current().boss; quick.killMs = uint32(into); "
             "quick.forced = forcedPull; quick.held = held; Unit::Kill(player, boss); killedMs = elapsed;"),
    "Sample": ("if (elapsed - killedMs < AurasAfterMs) return; for (uint32 spell : S::ListedAuras(Current().boss)) "
               "if (player->HasAura(spell)) quick.aurasLeft.push_back(spell); Line(V::FormatQuickKillStim(quick));",),
    "Hold": ('if (state != "hold" || placing) return;',
             "bool const asaad = Current().boss == Boss::Asaad; bool const fell = Down(player); "
             'strikes = supremacyHits.load(ACQ); if (!fell) { if (!Fighting(boss)) { Lost("boss_left_before_wipe"); '
             "return; } intoMs = uint32(FightMs());",
             "inSupremacy = asaad && boss->FindCurrentSpellBySpellId(SupremacyChannel) != nullptr;",
             "if (!S::WipeDue(Current().boss, intoMs, inSupremacy, strikes)) return; } aliveBeforeMax.store(0, REL); "
             "summonsSeen.store(0, REL); watchEntry.store(BossEntry(Current().boss), REL); "
             "if (!fell) Unit::Kill(boss, player);",
             "wipeBy = fell ? V::WipeBy::Boss : V::WipeBy::Blow; wipedMs = elapsed; wiped = true;"),
    "Back": ("uint64 const since = elapsed - wipedMs; Creature* boss = BossOf(map, Current().boss); "
             "std::optional<float> dist; if (boss && boss->IsAlive()) dist = boss->GetExactDist(Spot(Current().boss)); "
             "watch.Sample(Copies(map, BossEntry(Current().boss)), dist, Attackable(boss), since); "
             "if (since < S::BackWatchMs) return; watch.Added(aliveBeforeMax.load(ACQ)); Disarm();",),
    "WipeLine": ("w.boss = Current().boss; w.by = wipeBy; w.intoMs = intoMs; w.inSupremacy = inSupremacy; "
                 "w.supremacyHits = strikes; "
                 "watch.ReadInto(w); w.summonsSeen = summonsSeen.load(ACQ); w.forced = forcedReturn; "
                 "w.killed = killed; Line(V::FormatWipeStim(w));",),
    "Trash": ("Unit::Kill(player, creature);",
              "if (Current().step == S::Step::Late) { lateGuid = *pick; killedMs = elapsed; ++carry.lateDead; "
              'Phase("late_read"); return; }'),
    "LateRead": ("if (elapsed - killedMs < LateReadMs) return; if (DueBack(map, lateGuid)) ++carry.lateDue;",),
    "Leave": ("L::Island const out = Current().boss == Boss::Ertan ? L::Island::Asaad : L::Island::Altairus;",
              "carry.point = Current().boss; for (S::GroupCreature const& creature : GroupOf(map, Current().boss)) "
              "if (creature.alive) ++carry.alive; else carry.dead.push_back(creature.guid);",
              "seenIn.store(0, REL); cleanup = Dojo::EndHumanFixture(start.token); if (!cleanup) "
              'failure = "human_cleanup_failed";'),
    "Read": ("if (First()) clock.Begin(elapsed); else clock.Tick(elapsed);",
             "if (!clock.GivenUp(ReadAfterMs)) return; if (restart.misplaced && restart.relocated)",
             "L::Point const arrival = *L::RelocateOnEnter(L::Island::Asaad, L::BossStates{}); "
             "for (Port const& port : Taken(ports)) if (port.guid == player->GetGUID().GetCounter() && "
             "port.to.GetExactDist(arrival.x, arrival.y, arrival.z) <= SpotYards) restart.relocated = 1;",
             "if (restart.misplaced && restart.relocated) restart.relocatedDist = DistTo(player, arrival); "
             "restart.trashUp = S::TrashUp(carry.dead, GroupOf(map, carry.point));"),
    "Leg": ('if (!sent) { Taken(ports); if (!SendTrigger(player, LegTrigger(carry.point), "leg")) return; sent = true;',
            "bool const ported = std::any_of(seenPorts.begin(), seenPorts.end(), [player](Port const& port) "
            "{ return port.guid == player->GetGUID().GetCounter(); }); if (!ported)",
            "restart.landed = IslandOf(player); L::BossStates const open{ true, true, true }; "
            "restart.dist = DistTo(player, *L::SlipstreamArrival(LegTrigger(carry.point), open));"),
    "RestartLine": ("restart.point = carry.point; restart.trigger = LegTrigger(carry.point); "
                    "restart.trashDead = uint32(carry.dead.size()); restart.trashAlive = carry.alive; "
                    "restart.lateDead = carry.lateDead; restart.lateDue = carry.lateDue; "
                    "Line(V::FormatRestartStim(restart));",),
    "Box": ("bool const client = Current().step == S::Step::Client; Player* who = client ? player : Member(0);",
            "std::optional<L::Island> const under = L::IslandOfCatchTrigger(Current().trigger);",
            "L::BossStates const states = L::StatesOf(*vp);",
            "Taken(ports); Taken(called);",
            "placedMs = Now(); placing = client; sentMs = elapsed;",
            "placed = true; caughtMs.reset(); voidFrom.reset(); row = V::BoxStim{}; row.trigger = at->entry; "
            "row.client = client; row.guid = guid; row.live = L::LandingIsland(*under, states) == *under; return;",
            "if (!caughtMs && !who->IsBeingTeleported() && who->IsInAreaTriggerRadius(at)) { row.inBox = true; "
            'if (client && !sent) { sent = true; if (!Send(player, at->entry, "box")) return; '
            "row.inCall = S::CaughtMs(placedMs, Now(), vp->MsSinceCaught(who->GetGUID())).has_value(); } }",
            "for (Port const& port : Taken(ports)) row.inBox = row.inBox || (!client && port.guid == guid && "
            "InBox(at, port.from));",
            "for (Called const& call : Taken(called)) row.handled = row.handled || (call.guid == guid && "
            "call.trigger == at->entry && call.scripted);",
            "if (!caughtMs) { caughtMs = S::CaughtMs(placedMs, Now(), vp->MsSinceCaught(who->GetGUID())); "
            "if (caughtMs && !client) polledMs = placedMs + *caughtMs; }",
            "if (!caughtMs && !who->IsBeingTeleported() && !voidFrom && OverVoid(map, who)) voidFrom = Now();",
            "uint64 const until = caughtMs ? placedMs + *caughtMs : Now(); "
            "row.voidMs = voidFrom && until > *voidFrom ? uint32(until - *voidFrom) : 0; row.caughtMs = caughtMs;",
            "row.island = IslandOf(who); row.dist = DistTo(who, L::CatchLanding(*under, states)); BoxLine();"),
    "BoxLine": ("placed = false; Line(V::FormatBoxStim(boxRow));",),
    "Spots": ("placedMs = Now(); placed = true; hitMs.reset(); caughtMs.reset(); row = V::GaleStim{}; "
              "row.spot = uint32(spotAt) + 1; row.phase = V::Phase(uint8(phase)); return;",
              "for (Gust const& gust : Taken(gusts)) if (gust.guid == guid && gust.ms >= placedMs && !row.overVoid) "
              "{ row.hit = true; row.phase = gust.phase; hitMs = gust.ms; }",
              "if (hitMs && !caughtMs) caughtMs = S::CaughtMs(*hitMs, Now(), vp->MsSinceCaught(bot->GetGUID()));",
              "if (hitMs && !caughtMs && !bot->IsBeingTeleported() && OverVoid(map, bot)) row.overVoid = true; "
              "row.caughtMs = caughtMs;",
              "if (caughtMs && !bot->IsBeingTeleported()) { row.island = IslandOf(bot); "
              "row.dist = DistTo(bot, L::CatchLanding(L::Island::Altairus, L::StatesOf(*vp))); }"),
    "GaleLine": ("placed = false; Line(V::FormatGaleStim(galeRow));",),
    "Blocked": ('Taken(ports); boxBots.clear(); if (!SendTrigger(player, LegTrigger(Boss::Ertan), "blocked")) return;',
                "for (ObjectGuid guid : party) bots.push_back(guid.GetCounter()); "
                "follow.emplace(player->GetGUID().GetCounter(), bots);"),
    "Followers": ("for (Port const& port : Taken(ports)) follow->Ported(port.guid);",
                  "bool const shut = script && !L::StatesOf(*script).ertanDone;",
                  "std::vector<S::MemberAt> members{ { player->GetGUID().GetCounter(), On(map, player) } };",
                  "members.push_back({ party[i].GetCounter(), On(map, bot) }); "
                  "if (shut && box && bot->IsInAreaTriggerRadius(box)) boxBots.insert(party[i].GetCounter());",
                  "follow->Sample(members, Now());"),
    "Follow": ("sent = true;",),
    "FollowersLine": ("Line(V::FormatFollowersStim(follow->Line(uint32(boxBots.size()))));",),
    "Cleanup": ("seenIn.store(0, REL); follow.reset();",),
    "Release": ('cleanup = Dojo::EndHumanFixture(start.token); if (!cleanup) AlsoFailed("human_cleanup_failed");',),
    "AlsoFailed": ('failure += (failure.empty() ? "" : "; ") + std::string(why);',),
    "Logout": ('case T::PartyLogout::Failed: AlsoFailed("party_cleanup_failed"); cleanup = false; break;',),
    # The file's own functions and its hooks.
    "Disarm": ("watchEntry.store(0, REL);",),
    "OnCreatureAddWorld": ("uint32 const before = Copies(map, entry, creature->GetGUID()); "
                           "summonsSeen.fetch_add(1, std::memory_order_acq_rel);",),
    "ModifySpellDamageTaken": ("supremacyHits.fetch_add(1, std::memory_order_acq_rel);",),
    # The fight's true start, for kill_ms, into_ms and the hits: the core calls this before it looks for a change.
    "OnBeforeSetBossState": ("if (id >= V::BossCount || newState == oldState || !InStimulus(map, seenIn.load(ACQ))) "
                             "return; if (newState == IN_PROGRESS) supremacyHits.store(0, REL); "
                             "foughtFrom[id].store(newState == IN_PROGRESS ? Now() : 0, REL);",),
}
# What the driver reads the world with, and whom its hooks count, word for word.
READERS = {
    "BySpawn": "Creature* found = nullptr; auto const range = map->GetCreatureBySpawnIdStore().equal_range(spawnId); "
               "for (auto it = range.first; it != range.second; ++it) if (it->second && it->second->IsInWorld() && "
               "(!found || it->second->IsAlive())) found = it->second; return found;",
    "Spot": "CreatureData const* row = BossRows()[std::size_t(boss)].front().second; "
            "return Position(row->posX, row->posY, row->posZ, row->orientation);",
    "Attackable": "return c && c->IsAlive() && !c->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE) && !c->IsImmuneToPC() && "
                  "!c->IsInEvadeMode();",
    "GroupOf": "std::vector<S::GroupCreature> group; auto const [first, last] = "
               "sObjectMgr->GetSpawnDataForGroup(L::TrashGroups[std::size_t(boss)]); "
               "for (auto it = first; it != last; ++it) { SpawnData const* data = it->second; "
               "if (data->type != SPAWN_TYPE_CREATURE) continue; map->LoadGrid(data->posX, data->posY); "
               "CreatureData const* row = sObjectMgr->GetCreatureData(data->spawnId); "
               "Creature* creature = BySpawn(map, data->spawnId); group.push_back({ uint32(data->spawnId), "
               "row ? row->id : 0, creature && creature->IsAlive() }); } return group;",
    "DueBack": "if (Creature* creature = BySpawn(map, spawnId); creature && creature->IsAlive()) return true; "
               "time_t const respawn = map->GetCreatureRespawnTime(spawnId); "
               "return !respawn || respawn < GameTime::GetGameTime().count() + time_t(V::RespawnDueS);",
    "Copies": "CopyWorker worker; worker.entry = entry; worker.skip = skip; "
              "TypeContainerVisitor<CopyWorker, MapStoredObjectTypesContainer> visitor(worker); "
              "visitor.Visit(map->GetObjectsStore()); return worker.count;",
    "IslandOf": "return Ours(L::IslandOfGround(player->GetPositionX(), player->GetPositionY()));",
    "On": "if (!player->IsInWorld() || player->GetMap() != map || !player->IsAlive() || player->IsBeingTeleported()) "
          "return std::nullopt; float const z = player->GetPositionZ(); float const ground = "
          "map->GetHeight(player->GetPhaseMask(), player->GetPositionX(), player->GetPositionY(), z, true); "
          "return z - ground < L::GroundedWithin ? IslandOf(player) : std::nullopt;",
    "OverVoid": "float const z = player->GetPositionZ(); float const ground = map->GetHeight(player->GetPhaseMask(), "
                "player->GetPositionX(), player->GetPositionY(), z, true); "
                "return ground <= L::InvalidHeight || z - ground > FloorYards;",
    "InBox": "if (at->radius > 0.0f) return place.GetExactDist(at->x, at->y, at->z) <= at->radius; "
             "return place.IsWithinBox(Position(at->x, at->y, at->z, at->orientation), at->length / 2, "
             "at->width / 2, at->height / 2);",
    "InStimulus": "return instance && map && map->GetId() == L::MapId && map->GetInstanceId() == instance;",
}
# Where a step ends, what it owes and what it forgets, word for word: a wrong one hides a reading or invents an ok.
ENDS = {
    "StepDone": "Step(true); ++index; Begin();",
    "StepOver": "Step(false); ++index; Begin();",
    "Owed": "S::Step const step = Current().step; if (step == S::Step::Wipe) "
            'return pulled || why == "boss_fights_unseen"; if (why == "fixture_died") return false; '
            "if (start.kind == S::Kind::Restart) return instance != 0; "
            "if (start.kind == S::Kind::Followers) return follow.has_value(); return placed;",
    "OwedLine": "switch (start.kind) { case S::Kind::Wipe: WipeLine(false); break; case S::Kind::Restart: "
                "RestartLine(); break; case S::Kind::Followers: FollowersLine(); break; case S::Kind::Box: "
                "BoxLine(); break; case S::Kind::Gale: GaleLine(); break; default: break; }",
    "Watch": 'instance = map->GetInstanceId(); facts["instance"] = instance; Taken(ports); Taken(called); '
             "Taken(gusts); seenIn.store(instance, REL);",
    "Step": "stepWritten = true; Line(V::FormatStep(S::KindName(start.kind), S::StepWord(Current()), ok));",
    "Lost": "if (!stepWritten) Step(false); if (!Owed(why)) { Fail(why); return; } Note(std::string(why)); OwedLine(); "
            'Phase("cleanup");',
    "Blocked": 'if (Down(player)) { Lost("fixture_died"); return; } player->SetFullHealth(); if (First()) { '
               'Taken(ports); boxBots.clear(); if (!SendTrigger(player, LegTrigger(Boss::Ertan), "blocked")) return; '
               "std::vector<uint32> bots; for (ObjectGuid guid : party) bots.push_back(guid.GetCounter()); "
               "follow.emplace(player->GetGUID().GetCounter(), bots); clock.Begin(elapsed); return; } "
               "clock.Tick(elapsed); if (clock.GivenUp(BlockedWatchMs)) StepDone();",
    "Line": 'lines.push_back(line); LOG_INFO("module.dojo", "{}", line);',
}
# Every use of the clock, by function and in order. A phase that forgets to begin it reads at once, on the last one's.
CLOCK = {
    "Settle": ["Begin(elapsed)", "Tick(elapsed)", "!Settled()", "GivenUp(Dojo::StonecoreStim::SettleMs + "
               "AttackableWaitMs)", "Ms()"],
    "Pulled": ["Ms()"],
    "Engage": ["Begin(elapsed)", "Tick(elapsed)", "GivenUp(EngageWaitMs)", "Ms()"],
    "Trash": ["Begin(elapsed)", "Tick(elapsed)", "!Settled()"],
    "Read": ["Begin(elapsed)", "Tick(elapsed)", "!GivenUp(ReadAfterMs)"],
    "Leg": ["Begin(elapsed)", "Tick(elapsed)", "GivenUp(LandWaitMs)"],
    "Blocked": ["Begin(elapsed)", "Tick(elapsed)", "GivenUp(BlockedWatchMs)"],
    "Follow": ["Begin(elapsed)", "Tick(elapsed)", "!GivenUp(GatherWaitMs)", "Begin(elapsed)",
               "!GivenUp(FollowWaitMs)"],
}
ONE_LINERS = (
    "uint32 LegTrigger(Boss point) { return point == Boss::Ertan ? LegToAltairus : LegToAsaad; }",
    "uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }",
    "bool InFight(Creature* c) { return c && c->IsAlive() && !c->IsInEvadeMode(); }",
    "if (guid != skip && c->IsInWorld() && c->IsAlive() && c->GetEntry() == entry) ++count;",
    "float DistTo(Player* player, L::Point const& point) { return player->GetExactDist(point.x, point.y, point.z); }",
    "static bool Down(Player* player) { return !player->IsAlive(); }",
    "uint64 FoughtFrom() const { return foughtFrom[std::size_t(Current().boss)].load(ACQ); }",
    "uint64 FightMs() const { return Now() - FoughtFrom(); }",
    "bool Fighting(Creature* boss) const { return FoughtFrom() && InFight(boss); }",
    "S::PlanStep Current() const { return index < plan.size() ? plan[index] : S::PlanStep{}; }",
    "void Phase(std::string const& next) { state = next; phaseMs = 0; entered = false; forced = false; }",
    'void Fail(std::string_view why) { failure = std::string(why); Phase("cleanup"); }',
)
FILTERS = {
    "OnCreatureAddWorld": ("if (!creature || !entry || creature->GetEntry() != entry || !creature->IsAlive()) return;",
                           "if (!InStimulus(map, seenIn.load(ACQ))) return;",
                           "while (before > most && !aliveBeforeMax.compare_exchange_weak(most, before, "),
    "OnPlayerBeforeTeleport": ("if (!player || mapid != L::MapId || ours.load(ACQ) || "
                               "!InStimulus(player->FindMap(), seenIn.load(ACQ))) return true;",
                               "ports.push_back({ player->GetGUID().GetCounter(), Now(), player->GetPosition(), "
                               "Position(x, y, z, orientation) });"),
    "CanAreaTrigger": ("if (!player || !trigger || !InStimulus(player->FindMap(), seenIn.load(ACQ))) return false;",
                       "bool const scripted = ScriptRegistry<AreaTriggerScript>::GetScriptById( "
                       "sObjectMgr->GetAreaTriggerScriptId(trigger->entry)) != nullptr;",
                       "called.push_back({ player->GetGUID().GetCounter(), trigger->entry, scripted });"),
    "OnSpellCast": ("if (!spell || !caster || !spellInfo || (spellInfo->Id != V::GaleStrong && "
                    "spellInfo->Id != V::GaleWeak)) return;",
                    "if (!InStimulus(map, seenIn.load(ACQ))) return;",
                    "V::Phase const phase = gale && script ? V::Phase(uint8(script->GetData(gale->GetSpawnId()))) "
                    ": V::Phase::Strong;",
                    "for (TargetInfo const& target : *spell->GetUniqueTargetInfo()) if (target.missCondition == "
                    "SPELL_MISS_NONE && target.targetGUID.IsPlayer()) "
                    "gusts.push_back({ target.targetGUID.GetCounter(), Now(), phase });"),
    "ModifySpellDamageTaken": ("if (target && target->IsPlayer() && spellInfo && spellInfo->Id == V::Supremacy && "
                               "InStimulus(target->FindMap(), seenIn.load(ACQ))) supremacyHits.fetch_add(",),
}
LINE_STRUCTS = {"WipeStim": "w", "QuickKillStim": "quick", "RestartStim": "restart", "BoxStim": "row",
                "GaleStim": "row"}
READ_INTO = {"backMs", "backDist", "attackable", "summonAliveBeforeMax", "aliveMax"}  # ReturnWatch::ReadInto's
WRITTEN = re.compile(r"(\+\+|--)?(?<![\w.>\]])(?:(?<=else )|(?<![\w*&>] ))((?:\w+\.)?\w+)"
                     r"(\.(?:push_back|reset|emplace|insert|clear|store|fetch_add|exchange)\(| ?(?:=(?!=)|[-+|&]=))?")


def plain(text):
    """Code without its comments, all white space one blank, the memory orders short."""
    text = re.sub(r"\s+", " ", re.sub(r"//[^\n]*", "", text)).strip()
    return text.replace("std::memory_order_release", "REL").replace("std::memory_order_acquire", "ACQ")


def writes(text):
    """How often each name is written to: assigned, counted, or changed as a list. A declaration isn't a write."""
    return Counter(name for before, name, after in WRITTEN.findall(text) if before or after)


class NativeStimulusTest(unittest.TestCase):
    """`dojo vp` itself (DojoVortexPinnacleStimulus.cpp). CI compiles only mod-dojo's disabled build, so its text is
    held to what the design and the shared runner need of it (task9-stim-design.md, sections 3 to 10)."""

    @classmethod
    def setUpClass(cls):
        cls.text = NATIVE.read_text(encoding="utf-8") if NATIVE.exists() else ""

    def body(self, name, indent=""):
        head = rf"^{indent}(?:static )?[\w:<>* ]+?\b{name}\([^)]*\)(?: const)?(?: override)?\n"
        found = re.findall(rf"{head}{indent}\{{\n(.*?)^{indent}\}}$", self.text, re.M | re.S)
        self.assertEqual(len(found), 1, f"one {name} in {NATIVE.name}")
        return found[0]

    def method(self, name):
        return self.body(name, "    ")

    def one(self, name):
        """A member function's body, or a function's of the file."""
        return self.body(name) if re.search(rf"^\w[\w:<>* ]*\b{name}\(", self.text, re.M) else self.method(name)

    def ordered(self, body, *words):
        at = -1
        for word in words:
            self.assertIn(word, body)
            here = body.find(word, at + 1)
            self.assertGreater(here, at, f"{word!r} comes too early")
            at = here

    def number(self, name):
        found = re.findall(rf"^constexpr (?:uint32|uint64|float) {name} = ([\d.]+)f?;", self.text, re.M)
        self.assertEqual(len(found), 1, name)
        return float(found[0])

    def test_the_loader_runs_it_after_its_observer_and_it_answers_the_runners_words(self):
        loader = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "DojoVortexPinnacleStimulus.h"', loader)
        self.assertRegex(loader, r"AddSC_dojo_vortex_pinnacle\(\);\n\s*AddSC_dojo_vp_stimulus\(\);\n")
        header = RUNTIME / "DojoVortexPinnacleStimulus.h"
        self.assertTrue(header.exists())
        self.assertIn("void AddSC_dojo_vp_stimulus();", header.read_text(encoding="utf-8"))
        self.assertIn("#if DOJO_TRAINING_BUILD\n#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE\n",
                      self.text)
        self.assertEqual(len(re.findall(r"#else\nvoid AddSC_dojo_vp_stimulus\(\) \{ \}\n#endif", self.text)), 2)
        for word in ('{ "vp", commands }', '"dojo vp: "', '"dojo-vp "', '{ "kind", "dojo-vp" }', '"started"',
                     '"cleanup requested"'):
            self.assertIn(word, self.text)

    def test_its_two_marks_stand_on_every_way_out(self):
        """Without the end mark a failing line is void with the rest, and a third mark voids the stimulus."""
        texts = re.findall(r'LOG_INFO\("module\.dojo", "(dojo_stim_mark[^"]*)", start\.token, at\);', self.text)
        self.assertEqual(len(texts), 1)
        self.assertEqual(stim.MARK.search(texts[0].replace("{}", "vp-x", 1).replace("{}", "end", 1)).groups(),
                         ("vp-x", "end"))
        self.assertEqual(self.text.count("dojo_stim_mark"), 1)
        self.assertEqual(self.text.count('Mark("start");'), 1)
        self.assertEqual(self.text.count('Mark("end");'), 1)
        self.ordered(self.method("Start"), "BeginHumanFixture(", "start = *parsed.start;", 'Mark("start");',
                     'return "started";')
        self.ordered(self.method("End"), "active = false;", 'Mark("end");', "Phase(next);")
        self.assertEqual(self.text.count("active = false;"), 1)  # so nothing ends a stimulus but End
        self.assertNotRegex(self.text.replace("Phase(next);", ""), r'Phase\("(?:done|cleanup_failed)"\)')

    def test_every_step_of_the_plan_has_its_phase(self):
        steps = re.search(r"enum class Step : uint8_t\n\{(.*?)\};", STIM_H.read_text(encoding="utf-8"), re.S)[1]
        names = re.findall(r"^    (\w+),?\s*(?://|$)", steps, re.M)
        self.assertEqual(len(names), 14)
        begin = self.method("Begin")
        self.assertEqual(set(re.findall(r"case S::Step::(\w+):", begin)), set(names))
        update = self.method("Update")
        for phase in set(re.findall(r'Phase\([^;]*?"(\w+)"', self.text)):
            with self.subTest(phase=phase):
                self.assertIn(f'state == "{phase}"', update)

    def test_the_instances_interface_is_named_by_its_folder(self):
        """Every dungeon has a Boss.h, and all their folders are on the include path."""
        self.assertIn('#include "VortexPinnacle/Boss.h"', self.text)
        self.assertNotIn('#include "Boss.h"', self.text)

    def test_the_replay_makes_the_loops_in_world_calls_in_its_order(self):
        replay = self.body("Replay")
        self.assertIn("STATUS_LOGGEDIN", replay)
        self.ordered(replay, "IsInWorld()", "sScriptMgr->CanPacketReceive(", "->Call(")
        comment = self.text[:self.text.index("std::string Replay(")].rsplit("\n\n", 1)[-1]
        for word in ("WorldSession.cpp:515-609", "020e207d", "AntiDOS", "RECEIVE_LOOP"):
            self.assertIn(word, comment)

    def test_its_own_placements_keep_their_answer_and_are_nobodys_port(self):
        """S7 counts who ported while Ertan lived and S5 who was relocated: the stimulus's own teleports are neither."""
        body = self.method("NearTo")
        self.assertIn("DisableSpline()", body)
        self.assertIn("TELE_TO_NOT_LEAVE_COMBAT | TELE_TO_NOT_LEAVE_TRANSPORT | TELE_TO_NOT_UNSUMMON_PET", body)
        self.ordered(body, "ours.store(true", "TeleportTo(", "ours.store(false")
        self.assertNotIn("NearTeleportTo(", self.text)
        self.ordered(self.method("OnPlayerBeforeTeleport"), "ours.load(", "ports.push_back(")

    def test_the_way_in_is_the_portals_own_trigger_with_gm_mode_off(self):
        login = self.method("Login")
        self.assertNotIn("GetMapEntranceTrigger", self.text)
        self.assertIn("GetAreaTriggerTeleport(EntranceTrigger)", login)
        self.assertIn("SetGameMaster(false)", login)
        self.assertEqual(self.number("EntranceTrigger"), 6612)

    def test_it_refuses_a_world_that_cannot_hold_it(self):
        refusal = self.body("DataRefusal")
        for word in ("vp_script_unresolved", "vp_spawns_missing", "vp_hulls_missing", "trigger_missing"):
            self.assertIn(word, refusal)
        self.assertIn("DataRefusal()", self.method("Start"))

    def test_a_trigger_goes_out_only_with_the_fixture_in_its_box(self):
        self.ordered(self.method("SendTrigger"), "IsInAreaTriggerRadius(at)", 'Lost("fixture_not_at_trigger");',
                     "Send(player, id, what)")

    def test_each_pull_settles_from_its_load_or_return(self):
        settle = self.method("Settle")
        self.ordered(settle, "if (First())", "Beside(player, boss);", "clock.Begin(elapsed);", "return;",
                     "clock.Tick(elapsed);", "clock.Settled()", 'Phase("engage")')
        self.ordered(self.method("Engage"), "Pulled(player, boss)", "clock.GivenUp(EngageWaitMs)", "pulled = true;")

    def test_whatever_ends_a_stimulus_after_its_setup_writes_its_line(self):
        """Rule B: na for what never happened, and that na fails. Before the setup is over it is the stimulus's own
        fault: the step's timeout and no line. A dead fixture is that too, but at S1-S3, where its death is the wipe. A
        boss who fights without his instance knowing is at fault himself, so there his line is owed; one who doesn't
        fight at all, even when forced, may be the fixture's fault."""
        lost = self.method("Lost")
        self.ordered(lost, "if (!stepWritten)", "Step(false);", "if (!Owed(why))", "Fail(why);", "return;",
                     "OwedLine();", 'Phase("cleanup");')
        owed = self.method("Owed")
        self.ordered(owed, "S::Step::Wipe", "return pulled ", '"fixture_died"', "return false;")
        self.assertIn("follow.has_value()", owed)
        self.assertIn("return placed;", owed)
        lines = self.method("OwedLine")
        for line in ("WipeLine(false);", "RestartLine();", "FollowersLine();", "BoxLine();", "GaleLine();"):
            self.assertIn(line, lines)
        self.assertIn('Lost("vp_deadline");', self.method("Update"))
        # Only what comes before a stimulus's first step may fail without its step's line.
        for name in re.findall(r"^    void (\w+)\(Player\* player, Map\* map\)\n", self.text, re.M):
            with self.subTest(name=name):
                self.assertNotIn("Fail(", self.method(name))

    def test_the_wipe_waits_for_the_librarys_word_and_a_boss_that_was_faster_is_the_wipe_too(self):
        hold = self.method("Hold")
        self.ordered(hold, "player->SetFullHealth();", "S::WipeDue(", "Unit::Kill(boss, player);", "wiped = true;",
                     'Phase("back");')
        self.assertIn("FindCurrentSpellBySpellId(SupremacyChannel)", hold)
        self.assertIn("supremacyHits.load(", hold)
        self.assertNotIn('"fixture_died"', hold)
        # Who made it stands in the wipe's line; a boss who left before leaves it unsaid (by=na).
        self.assertIn("std::optional<V::WipeBy> wipeBy;", self.text)
        self.ordered(hold, 'Lost("boss_left_before_wipe"); return;', "wipeBy = fell ?", "wiped = true;")
        self.assertEqual(self.number("SupremacyChannel"), 86930)
        hook = self.method("ModifySpellDamageTaken")
        self.assertIn("V::Supremacy", hook)
        self.assertNotRegex(hook, r"\bdamage\s*[-+*/]?=(?!=)")

    def test_s3s_fixture_leaves_the_storms_triangle_and_s4s_goes_under_it(self):
        """Three of the thirteen triangles reach within 9 yd of Asaad's place, so standing beside him isn't enough."""
        self.assertIn("OutOfTheField(player, map);", self.method("Hold"))
        self.assertIn("UnderTheField(player, map);", self.method("Kill"))
        for name in ("OutOfTheField", "UnderTheField"):
            self.assertIn("L::NPC_GROUNDING_FIELD_ASAAD", self.method(name))
            self.assertIn("fieldGuid", self.method(name))
        self.assertGreaterEqual(self.number("FieldClearYards"), 15)

    def test_the_return_is_read_from_the_entrance_through_the_whole_watch(self):
        back = self.method("Back")
        self.ordered(back, "if (First())", "Away(player);", "StandUp(player);", "watch.Sample(",
                     "since < S::BackWatchMs", "watch.Added(aliveBeforeMax.load(", 'Phase("settle");')
        self.ordered(self.method("OnCreatureAddWorld"), "watchEntry.load(", "IsAlive()", "Copies(", "aliveBeforeMax")
        self.assertIn("watch.ReadInto(w);", self.method("WipeLine"))
        self.assertIn("w.forced = forcedReturn;", self.method("WipeLine"))

    def test_the_quick_kill_reads_the_list_on_the_blows_tick_and_a_second_later(self):
        self.ordered(self.method("Kill"), "S::ListedAuras(", "S::QuickKillDue(", "Unit::Kill(player, boss);",
                     'Phase("sample");')
        sample = self.method("Sample")  # a dead fixture has no aura left for another reason
        self.ordered(sample, "Down(player)", "AurasAfterMs", "S::ListedAuras(", "V::FormatQuickKillStim(")
        self.assertEqual(self.number("AurasAfterMs"), 1000)

    def test_s5s_dead_are_the_groups_and_its_word_fits_the_runner(self):
        self.ordered(self.method("Trash"), "S::TrashPick(", "Unit::Kill(player, creature);", "StepDone();")
        late = self.method("LateRead")
        self.assertIn("DueBack(map, ", late)
        self.assertEqual(self.number("LateReadMs"), 5000)
        leave = self.method("Leave")
        self.ordered(leave, "S::FormatCarry(carry)", "CarryMax", 'Lost("carry_too_long");', 'facts["carry"] = word;',
                     "Step(true);", "EndHumanFixture(")
        self.assertEqual(self.number("CarryMax"), stim.CARRY_MAX)

    def test_the_restart_reads_where_the_fixture_woke_before_the_instance_moves_it(self):
        login = self.method("Login")
        self.ordered(login, "S::Kind::Restart", "Watch(map);", "L::RelocateOnEnter(L::IslandOfGround(")
        self.assertNotIn('Fail("instance_lost")', self.text)  # that is what S5 looks for: read, and written
        read = self.method("Read")
        self.ordered(read, "Taken(ports)", "clock.GivenUp(ReadAfterMs)", "S::TrashUp(", "StepDone();")
        self.assertEqual(self.number("ReadAfterMs"), 5000)
        self.ordered(self.method("Leg"), 'SendTrigger(player, LegTrigger(', "RestartLine();")

    def test_a_box_row_says_what_the_forged_call_did_before_it_returned(self):
        box = self.method("Box")
        self.ordered(box, "S::PlaceNow(", "NearTo(", "placedMs = Now();", "IsInAreaTriggerRadius(at)",
                     "Send(player, ", "row.inCall = ", "S::CaughtMs(placedMs", "BoxLine();")
        self.assertIn("L::LandingIsland(", box)
        self.ordered(self.method("CanAreaTrigger"), "called.push_back(", "return false;")
        self.assertGreater(self.number("BoxWaitMs"), vortex_pinnacle.BOX_CATCH_MS)

    def test_a_playerbot_that_dies_after_its_placement_leaves_its_line(self):
        """A fall nobody caught is what S8 and S10 look for; only the fixture's own death is no data."""
        for name, bot in ("Box", "who"), ("Spots", "bot"):
            body = self.method(name)
            self.ordered(body, 'if (Down(player)) { Lost("fixture_died"); return; }',
                         f'if (Down({bot})) {{ Lost("member_died"); return; }}', "NearTo(")
        self.assertNotIn("member_died", self.method("Owed"))

    def test_a_clients_placement_that_never_arrives_ends_like_any_other(self):
        """Update waits while the fixture is between two places, so only its own limit can end that."""
        box = self.method("Box")
        self.ordered(box, "NearTo(", "placedMs = Now();", "placing = client;", "sentMs = elapsed;")
        self.ordered(self.method("Update"), "placing && elapsed - sentMs > ArriveWaitMs", '"placement_not_acked"')

    def test_the_instance_is_asked_by_the_whole_guid(self):
        """MsSinceCaught takes an ObjectGuid, and a low one doesn't convert."""
        asked = self.text.count("MsSinceCaught(")
        self.assertGreaterEqual(asked, 3)
        self.assertEqual(len(re.findall(r"MsSinceCaught\(\w+->GetGUID\(\)\)", self.text)), asked)

    def test_a_gales_hit_is_its_casts_target_never_damage(self):
        """85159 and 85085 only knock back (hit-spells.md)."""
        hook = self.method("OnSpellCast")
        self.ordered(hook, "GaleStrong", "GaleWeak", "GetUniqueTargetInfo()", "missCondition == SPELL_MISS_NONE",
                     "gusts.push_back(")
        spots = self.method("Spots")
        self.ordered(spots, "S::GaleSpots(", "GalePhase::Quiet", "NearTo(", "Taken(gusts)", "row.overVoid = true;",
                     "GaleLine();")
        self.assertGreater(self.number("SpotWaitMs"), vortex_pinnacle.GALE_CATCH_MS)

    def test_the_followers_are_watched_from_the_first_trigger_on(self):
        blocked = self.method("Blocked")
        self.ordered(blocked, 'SendTrigger(player, LegTrigger(Boss::Ertan), "blocked")', "follow.emplace(",
                     "BlockedWatchMs")
        follow = self.method("Follow")
        self.ordered(follow, 'SendTrigger(player, LegTrigger(Boss::Ertan), "follow")', "follow->Opened(Now());",
                     "follow->AllOver()", "FollowersLine();")
        self.assertGreater(self.number("FollowWaitMs"), vortex_pinnacle.FOLLOW_MS)
        update = self.method("Update")  # a tick while the fixture is between two places is watched too
        self.ordered(update, "Followers(player, map);", "player->IsBeingTeleported()")
        self.assertIn("AddPlayerbotData(player, false)", self.method("Mgr"))

    def test_its_hooks_change_nothing_and_share_what_they_saw_under_a_lock(self):
        """Map threads and the world thread both reach what the hooks saw."""
        self.assertEqual(set(re.findall(r"\breturn\b([^;]*);", self.method("OnPlayerBeforeTeleport"))), {" true"})
        self.assertEqual(set(re.findall(r"\breturn\b([^;]*);", self.method("CanAreaTrigger"))), {" false"})
        for name, kept in (("OnPlayerBeforeTeleport", "ports"), ("CanAreaTrigger", "called"),
                           ("OnSpellCast", "gusts")):
            with self.subTest(name=name):
                self.ordered(self.method(name), "seenIn.load(", "lock_guard", f"{kept}.push_back(")
        scripts = re.findall(r"^class (\w+) (?:final )?: public \w+Script$", self.text, re.M)
        self.assertEqual(re.findall(r"^    new (\w+)\(\);", self.text, re.M), scripts)
        self.assertEqual(len(scripts), 8)

    def test_cleanup_leaves_nobody_inside_dead_or_bound(self):
        cleanup = self.method("Cleanup")
        for word in ("SetMaster(nullptr)", "Disband()", "ResurrectPlayer(1.0f)", "SpawnCorpseBones()",
                     "CombatStop(true)", "SetFullHealth()", "RemoveAurasDueToSpell(", "seenIn.store(0"):
            self.assertIn(word, cleanup)
        self.assertIn("PlayerUnbindInstance(", self.method("Home"))
        self.ordered(self.method("Logout"), "PlayerUnbindInstance(", "Dojo::LogoutRaidFixture(")

    def test_every_field_of_a_line_is_filled_from_what_it_says(self):
        """Each write stands where the table has it, with its condition, and the driver has no other write to any of
        those names: neither a second one nor one somewhere else."""
        fields = self.text[self.text.index("struct Trial\n{"):self.text.index("    Player* Human()")]
        self.assertNotIn("true", re.sub(r"//.*", "", fields))  # a trial starts with nothing done and nothing seen
        code = self.text.replace(fields, "")
        for name, texts in WRITES.items():
            body = plain(self.one(name))
            for text in texts:
                with self.subTest(function=name, text=text[:60]):
                    self.assertEqual(body.count(text), 1, text)
        listed = sum((writes(text) for texts in (*WRITES.values(), ONE_LINERS) for text in texts), Counter())
        found = writes(plain(code))
        self.assertEqual({name: found[name] for name in listed}, dict(listed))
        lines_h = (STIM_H.parent / "DojoVortexPinnacle.h").read_text(encoding="utf-8")
        for struct, row in LINE_STRUCTS.items():
            fields = re.findall(r"^    [\w:<>]+(?: [\w:<>]+)? (\w+)(?: = [^;]*)?;",
                                re.search(rf"^struct {struct}\n\{{\n(.*?)^\}};", lines_h, re.M | re.S)[1], re.M)
            self.assertGreater(len(fields), 4, struct)
            written = {name.split(".")[1] for name in found if name.startswith(f"{row}.")}
            self.assertEqual(set(fields) - written, READ_INTO if row == "w" else set(), struct)

    def test_the_world_is_read_as_the_judge_expects_it(self):
        for name, text in READERS.items():
            with self.subTest(reader=name):
                self.assertEqual(plain(self.body(name)), text)
        for name, text in ENDS.items():
            with self.subTest(end=name):
                self.assertEqual(plain(self.method(name)), text)
        for text in ONE_LINERS:
            with self.subTest(line=text[:60]):
                self.assertEqual(plain(self.text).count(text), 1, text)
        for name, texts in FILTERS.items():
            for text in texts:
                with self.subTest(hook=name, text=text[:60]):
                    self.assertEqual(plain(self.method(name)).count(text), 1, text)

    def test_every_reading_waits_on_a_clock_begun_for_it(self):
        def uses(text):
            return ["".join(use) for use in re.findall(r"(!?)\bclock\.(\w+\([^()]*\))", plain(text))]
        for name, listed in CLOCK.items():
            with self.subTest(function=name):
                self.assertEqual(uses(self.method(name)), listed)
        self.assertEqual(len(uses(self.text)), sum(map(len, CLOCK.values())))
        self.assertEqual(self.number("ReadAfterMs"), 5000)  # S5: the core's own respawn check comes seconds later
        self.assertEqual(self.number("BlockedWatchMs"), 10000)
        observer = (RUNTIME / "DojoVortexPinnacleObserver.cpp").read_text(encoding="utf-8")
        self.assertEqual(self.number("FloorYards"),
                         float(re.search(r"^constexpr float FloorWithin = ([\d.]+)f;", observer, re.M)[1]))

    def test_what_the_stimulus_does_to_the_world_is_done_once_and_where_it_should_be(self):
        """Its blows, who follows whom, and that nothing outlives it."""
        code = plain(self.text)
        self.assertEqual(code.count("Unit::Kill("), 4)  # each with its place in WRITES
        self.assertEqual(code.count("foughtFrom"), 4)  # itself, its reset, the hook's store and FoughtFrom's load
        self.assertEqual(re.findall(r"(?<!bool )InFight\(", code), ["InFight("])  # Fighting's: the state too, always
        self.assertEqual(re.findall(r"SetGameMaster\(\w*\)", code), ["SetGameMaster(false)"])
        self.assertEqual(re.findall(r"SetMaster\(\w*\)", code), ["SetMaster(player)", "SetMaster(nullptr)"])
        self.assertEqual(code.count("RemoveAllAuras"), 0)
        self.assertEqual(re.findall(r"RemoveAurasDueToSpell\(", code), ["RemoveAurasDueToSpell("])
        self.assertIn("RemoveAurasDueToSpell(", self.method("Cleanup"))
        for name, text in (
                ("Behind", "!bot->TeleportTo(L::MapId, at->GetPositionX(), at->GetPositionY(), at->GetPositionZ(), "
                           "at->GetOrientation())"),
                ("Start", 'if (active || state == "cleanup_failed") return "fixture_busy";'),
                ("Update", 'if (elapsed > S::TrialMs) { Lost("vp_deadline"); return; }'),
                ("Owed", 'if (why == "fixture_died") return false;'),
                ("Cleanup", "if (bot->GetMapId() != 0 && !bot->IsBeingTeleported()) bot->TeleportTo(0,"),
                ("Cleanup", "if (player->GetMapId() != 0 && !player->IsBeingTeleported()) player->TeleportTo(0,")):
            with self.subTest(function=name):
                self.assertEqual(plain(self.method(name)).count(text), 1, text)

    def test_a_forged_trigger_is_answered_on_the_tick_it_is_sent(self):
        """S10's in_call: the human fixture's tick, which acknowledges his teleport, runs before the stimulus's, and
        the world runs its scripts in the order they were added."""
        loader = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        for call in ("AddSC_dojo_human();", "AddSC_dojo_vp_stimulus();"):
            self.assertEqual(len(re.findall(rf"^    {re.escape(call)}$", loader, re.M)), 1)
        self.assertLess(loader.index("    AddSC_dojo_human();"), loader.index("    AddSC_dojo_vp_stimulus();"))
