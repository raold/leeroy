"""The Vortex Pinnacle stimuli's table for the shared runner (Task 9, task9-stim-design.md and the PM's rulings of
2026-12-24): three boots, S5's two restarts the second and third with what each prep hands over, every stimulus judged
on its own span of its boot's log, and S9 named as not run until the dungeon-clear route exists."""

import argparse
import contextlib
import io
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from leeroy_dojo.realm import cli, found_run, stim, stonecore_stim, vortex_pinnacle, vortex_pinnacle_stim
import test_stonecore_stim  # their harnesses by module: a TestCase imported by name would run here again
import test_tjs_stim
from test_tott_stim import stage_world
from test_vortex_pinnacle_judge import BOXES, box, clean, followers, gale, quickkill, restart, slip, step, wipe

ROOT = Path(__file__).resolve().parents[2]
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
        self.assertEqual(set(self.d.log_tags), {j.STIM_TAG, j.STEP_TAG, j.SLIP_TAG, j.CATCH_TAG})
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


def reported():
    """Each stimulus's lines in Server.log, the instance's own among them."""
    lines = clean()
    return {**{f"quickkill {b}": [quickkill(b)] for b in BOSSES}, **{f"wipe {b}": [wipe(b)] for b in BOSSES},
            "restart-prep ertan": [step("restart-prep", "late-ertan")],
            "restart-prep altairus": [step("restart-prep", "late-altairus")],
            **{key: [slip(vortex_pinnacle.RESTART_LEG[point], 9), restart(point)] for key, point in RESTARTS.items()},
            "box": lines["box"], "gale": lines["gale"], "followers": lines["followers"]}


class VpNative:
    """`dojo vp` as the native stimulus answers it. It reports the lines it wrote itself; the instance's stand only in
    the log."""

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
            own = [line for line in self.lines[t["key"]] if line.startswith("dojo_vp_")]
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
        stage_world(self.layout, ("vortex-pinnacle", "vortex-pinnacle-creatures"))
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
        lines = reported() | {"box": [x for t, p in BOXES for x in box(t, p, in_box=int(t != 6652))]}
        self.native = VpNative(lines=lines)
        self.check(self.report(), C2="no data")


if __name__ == "__main__":
    unittest.main()
