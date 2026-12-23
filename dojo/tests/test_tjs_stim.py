"""`realm tjs-stim`: the Temple of the Jade Serpent gate's in-world stimuli (S1-S7) on a stopped dojo realm with
mod-leeroy off, in two boots: the wipe, a quick kill of each boss, the four Lorewalker wipes, S7's two parts and S2's
restart-prep; then S2's restart, S5's figments and S6's entrance. The gates are judged from their lines
(tjs.stimulus_gates), and the Scroll's slow case alone has 600 s (design D4)."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import brc_stim, stim, tjs, tjs_stim, tott_stim
from leeroy_dojo.realm.layout import LayoutError
from test_tjs_judge import clean
from test_tott_stim import RECEIVE_LOOP, WORLD_SESSION, write_core

PREP = 77
LINES = {
    "wipe": clean()["wipe"], "restart-prep": [], "restart": clean()["restart"], "figments": clean()["figments"],
    "entrance": clean()["entrance"],
    **{f"quickkill {b}": [x] for b, x in zip(tjs.BOSSES, clean()["quickkill"])},
    **{f"lorewalker-wipe {c}": [x] for c, x in zip(tjs.CASES, clean()["lorewalker-wipe"])},
    **{f"s7 {p}": [x] for p, x in zip(("a", "b"), clean()["s7"])},
}
FACTS = {"restart-prep": {"instance": PREP}}
ORDER = ([["wipe"]] + [["quickkill", b] for b in tjs.BOSSES] + [["lorewalker-wipe", c] for c in tjs.CASES]
         + [["s7", "a"], ["s7", "b"], ["restart-prep"], ["restart", str(PREP)], ["figments"], ["entrance"]])
SESSIONS = ["before-restart", "restart"]


class FakeNative:
    """`dojo tjs` as the native stimulus answers it: each logs in, then ends done with its lines and facts."""

    def __init__(self, lines=None, fail=(), facts=None):
        self.lines = LINES if lines is None else lines
        self.fail = dict(fail)
        self.facts = FACTS if facts is None else facts
        self.sent = []
        self.trial = None

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo tjs start "):
            key = words[3] if words[3] == "restart" else " ".join([words[3]] + words[5:])
            self.trial = dict(key=key, name=words[3], token=words[4], polls=0)
            return "dojo tjs: started"
        if text == "dojo tjs status":
            t = self.trial
            t["polls"] += 1
            out = dict(kind="dojo-tjs", format=1, stimulus=t["name"], token=t["token"], state="login", failure="",
                       notes=[], lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
            if t["polls"] == 1:
                return "dojo-tjs " + json.dumps(out)
            key = t["key"]
            return "dojo-tjs " + json.dumps(out | dict(
                state="done", failure=self.fail.get(key, ""), cleanup=True, facts=self.facts.get(key, {}),
                lines=[] if key in self.fail else self.lines[key]))
        return ""


class RunTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ("build", "data", "logs", "configs/modules", "source"):
            (root / name).mkdir(parents=True)
        write_core(root / "core")
        (root / "build/dojo-configure.json").write_text(json.dumps(dict(offline_acceptance=True)), encoding="utf-8")
        self.leeroy = root / "configs/modules/mod_leeroy.conf"
        self.leeroy.write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay=None, roots=dict(build=str(root / "build"),
                                      source=str(root / "source"), core=str(root / "core")),
                                      configs=root / "configs", data=root / "data",
                                      logs=root / "logs", server=SimpleNamespace(root_cnf="x"))
        self.running = False
        self.native = FakeNative()
        self.calls = []
        self.live = []
        self.windows = []  # each stimulus's poll budget, in seconds, as the runner asked for it
        real_polls = stim.polls
        patches = dict(
            running=patch.object(tjs_stim.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(tjs_stim.world, "preflight", return_value={"ok": True}),
            identity=patch.object(tjs_stim.mysql, "verify_identity"),
            client=patch.object(tjs_stim.mysql, "Client"),
            prov=patch.object(tjs_stim.raids, "provenance", return_value=dict(revisions={})),
            accounts=patch.object(tjs_stim.offline, "_fixture_accounts"),
            fixture=patch.object(tjs_stim.offline, "prepare_fixture", return_value=(dict(guild=3), "d" * 64)),
            logs=patch.object(tjs_stim.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(tjs_stim.presence, "owner_offline", side_effect=self.presence),
            start=patch.object(tjs_stim.world, "start", side_effect=self.start),
            stop=patch.object(tjs_stim.world, "stop", side_effect=self.stop),
            ra=patch.object(tjs_stim.world, "ra", side_effect=self.ra),
            sleep=patch.object(tjs_stim.time, "sleep"),
            polls=patch.object(stim, "polls", side_effect=lambda s: (self.windows.append(s), real_polls(s))[1]))
        for p in patches.values():
            p.start()
        self.addCleanup(patch.stopall)

    def start(self, layout, log=print):
        self.calls.append(("start",))
        self.running = True

    def stop(self, layout, log=print):
        self.calls.append(("stop", len(self.native.sent)))
        self.running = False

    def presence(self, layout, log=print, label="A/B"):
        self.calls.append(("presence", self.running, label))
        return self.live.pop(0) if self.live else None

    def keep_logs(self, layout, out, started_at):
        self.calls.append(("logs", Path(out).name, self.running))
        return {"Server.log": Path(out).name}

    def ra(self, layout):
        native, calls = self.native, self.calls

        class Ctx:
            def __enter__(self_inner):
                calls.append(("ra",))
                return native

            def __exit__(self_inner, *exc):
                return False
        return Ctx()

    def report(self):
        report = tjs_stim.run(self.layout, log=lambda _: None)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t.split()[3:4] + t.split()[5:] for t in self.native.sent if t.startswith("dojo tjs start ")]

    def verdicts(self, report):
        return {g["name"]: g["verdict"] for g in report["gates"]}

    def test_runs_every_stimulus_in_two_boots_and_judges_each_stimulus_gate(self):
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.starts(), ORDER)
        self.assertEqual([(g["name"], g["verdict"]) for g in report["gates"]],
                         [(name, "pass") for name in tjs.STIM_GATES])
        self.assertEqual(report["kind"], "dojo-tjs-stim")
        self.assertTrue(report["stopped"])

    def test_the_world_restarts_into_the_prepared_instance(self):
        self.report()
        self.assertEqual([c[0] for c in self.calls], ["presence", "start", "ra", "stop", "logs",
                                                      "presence", "start", "ra", "stop", "logs"])
        stop = next(c[1] for c in self.calls if c[0] == "stop")
        sent = [t.split()[3] for t in self.native.sent[:stop] if t.startswith("dojo tjs start ")]
        self.assertEqual(sent[-1], "restart-prep")
        self.assertEqual([c[1] for c in self.calls if c[0] == "logs"], SESSIONS)

    def test_each_token_is_its_own_and_fits_the_native_rule(self):
        self.report()
        tokens = [t.split()[4] for t in self.native.sent if t.startswith("dojo tjs start ")]
        self.assertEqual(len(set(tokens)), len(tokens))
        for token in tokens:
            self.assertRegex(token, r"^tjs-[a-z0-9-]{1,60}$")

    def test_the_scroll_s_slow_case_alone_has_600_s(self):
        self.report()
        self.assertEqual(len(self.windows), len(ORDER))
        slow = ORDER.index(["lorewalker-wipe", "scroll-decay"])
        self.assertEqual(self.windows[slow], 600)
        self.assertEqual({w for i, w in enumerate(self.windows) if i != slow}, {480})
        self.assertEqual(stim.deadline_s(tjs_stim.DUNGEON, "lorewalker-wipe", "scroll-decay"), 600)
        self.assertEqual(stim.deadline_s(tjs_stim.DUNGEON, "lorewalker-wipe", "suns2"), 480)

    def test_brc_s_and_tott_s_tables_keep_one_deadline(self):
        for d in (brc_stim.DUNGEON, tott_stim.DUNGEON):
            self.assertEqual(d.deadlines, ())
            for session in d.sessions:
                for name, arg in session:
                    self.assertEqual(stim.deadline_s(d, name, arg), d.deadline_s)

    def test_refused_with_mod_leeroy_on_before_any_change(self):
        for text in ("Leeroy.Enable = 1\n", ""):
            with self.subTest(text=text):
                self.leeroy.write_text(text, encoding="utf-8")
                with self.assertRaises(LayoutError):
                    tjs_stim.run(self.layout, log=lambda _: None)
                self.assertEqual(self.calls, [])

    def test_refused_before_any_change_when_the_cores_receive_loop_changed(self):
        changed = RECEIVE_LOOP.replace("opHandle->Call(this, *packet);",
                                       "sScriptMgr->OnPacketReceived(this, *packet);\nopHandle->Call(this, *packet);", 1)
        write_core(Path(self.layout.roots["core"]), changed)
        with self.assertRaises(LayoutError) as refused:
            tjs_stim.run(self.layout, log=lambda _: None)
        self.assertIn(WORLD_SESSION, str(refused.exception))
        self.assertEqual(self.native.sent, [])

    def test_a_gate_that_fails_fails_the_run(self):
        late = LINES | {"entrance": [clean()["entrance"][0].replace("bots_ms_max=12000", "bots_ms_max=31000")]}
        self.native = FakeNative(lines=late)
        report = self.report()
        self.assertEqual(self.verdicts(report)["G11"], "fail")
        self.assertFalse(report["ok"])
        self.assertNotIn("error", report)

    def test_a_restart_prep_that_failed_is_never_restarted_into(self):
        self.native = FakeNative(fail={"restart-prep": "count_not_saved"})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("count_not_saved", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual(self.starts()[-1], ["restart-prep"])
        verdicts = self.verdicts(report)
        self.assertEqual((verdicts["G9"], verdicts["G11"], verdicts["C4-S5"]), ("pass", "no data", "no data"))

    def test_a_player_on_the_live_realm_before_the_second_boot_stops_it_with_the_first_judged(self):
        self.live = [None, "owner online"]
        report = self.report()
        self.assertIn("owner online", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual(self.verdicts(report)["G7-S7"], "pass")
        self.assertTrue(report["stopped"])
        self.assertEqual(list(report["native_logs"]), SESSIONS[:1])


class CliTest(unittest.TestCase):
    def test_realm_tjs_stim_runs_the_stimuli_and_exits_on_their_verdict(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            with self.subTest(ok=ok), patch.object(tjs_stim, "run", return_value={"ok": ok, "out": "x"}) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tjs-stim"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(tjs_stim, "run", side_effect=LayoutError("mod-leeroy on")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tjs-stim"]), 1)


if __name__ == "__main__":
    unittest.main()
