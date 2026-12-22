"""`realm tott-stim`: the Throne of the Tides gate's in-world stimuli (S1-S4, S6) on a stopped dojo realm with
mod-leeroy off, in three boots: the wipe, a quick kill of each boss, the elevator and the defense system's restart-prep;
then S2's restart and the sentries' prep; then S4's look at door 4. G8, G9, G11 and C3's S4 half are judged from their
lines."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import tott, tott_stim
from leeroy_dojo.realm.layout import LayoutError

DEFENSE, SENTRIES = 41, 42
LINES = {
    "wipe": ["dojo_tott_stim name=wipe gossip_back_ms=20000 phase2=1"],
    "elevator": ["dojo_tott_stim name=elevator members=4 reached=4 slowest_ms=6000"],
    "restart-prep": [],
    "restart": ["dojo_tott_stim name=restart ulthok_summoned=1 engaged=1"],
    "sentries-prep": [],
    "sentries": ["dojo_tott_stim name=sentries door4_open=1 corruptions=0"],
    **{f"quickkill {b}": [f"dojo_tott_stim name=quickkill boss={b} kill_ms=4000 auras_left=0"] for b in tott.BOSSES},
}
FACTS = {"restart-prep": {"instance": DEFENSE}, "sentries-prep": {"instance": SENTRIES}}
ORDER = ([["wipe"]] + [["quickkill", b] for b in tott.BOSSES] + [["elevator"], ["restart-prep"]] +
         [["restart", str(DEFENSE)], ["sentries-prep"], ["sentries", str(SENTRIES)]])
SESSIONS = ["before-restarts", "defense-restart", "sentries-restart"]


class FakeNative:
    """`dojo tott` as the native stimulus answers it: each logs in, then ends done with its lines and facts."""

    def __init__(self, lines=None, refuse=(), fail=(), facts=None):
        self.lines = LINES if lines is None else lines
        self.refuse, self.fail = dict(refuse), dict(fail)
        self.facts = FACTS if facts is None else facts
        self.sent = []
        self.trial = None

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo tott start "):
            key = words[3] if words[3] in ("restart", "sentries") else " ".join([words[3]] + words[5:])
            if key in self.refuse:
                return f"dojo tott: {self.refuse[key]}"
            self.trial = dict(key=key, name=words[3], token=words[4], polls=0)
            return "dojo tott: started"
        if text == "dojo tott status":
            t = self.trial
            t["polls"] += 1
            out = dict(kind="dojo-tott", format=1, stimulus=t["name"], token=t["token"], state="login", failure="",
                       notes=[], lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
            if t["polls"] == 1:
                return "dojo-tott " + json.dumps(out)
            key = t["key"]
            return "dojo-tott " + json.dumps(out | dict(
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
        (root / "build/dojo-configure.json").write_text(json.dumps(dict(offline_acceptance=True)), encoding="utf-8")
        self.leeroy = root / "configs/modules/mod_leeroy.conf"
        self.leeroy.write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay=None, roots=dict(build=str(root / "build"),
                                      source=str(root / "source")), configs=root / "configs", data=root / "data",
                                      logs=root / "logs", server=SimpleNamespace(root_cnf="x"))
        self.running = False
        self.native = FakeNative()
        self.calls = []
        self.live = []  # the live realm's answers to each presence check, in order; None (empty) once they run out
        patches = dict(
            running=patch.object(tott_stim.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(tott_stim.world, "preflight", return_value={"ok": True}),
            identity=patch.object(tott_stim.mysql, "verify_identity"),
            client=patch.object(tott_stim.mysql, "Client"),
            prov=patch.object(tott_stim.raids, "provenance", return_value=dict(revisions={})),
            accounts=patch.object(tott_stim.offline, "_fixture_accounts"),
            fixture=patch.object(tott_stim.offline, "prepare_fixture", return_value=(dict(guild=3), "d" * 64)),
            logs=patch.object(tott_stim.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(tott_stim.presence, "owner_offline", side_effect=self.presence),
            start=patch.object(tott_stim.world, "start", side_effect=self.start),
            stop=patch.object(tott_stim.world, "stop", side_effect=self.stop),
            ra=patch.object(tott_stim.world, "ra", side_effect=self.ra),
            sleep=patch.object(tott_stim.time, "sleep"))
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
        report = tott_stim.run(self.layout, log=lambda _: None)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t.split()[3:4] + t.split()[5:] for t in self.native.sent if t.startswith("dojo tott start ")]

    def verdicts(self, report):
        return {g["name"]: g["verdict"] for g in report["gates"]}

    def test_runs_every_stimulus_in_three_boots_and_judges_g8_g9_g11_and_c3_s4(self):
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.starts(), ORDER)
        self.assertEqual([(g["name"], g["verdict"]) for g in report["gates"]],
                         [("G8", "pass"), ("G9", "pass"), ("G11", "pass"), ("C3-S4", "pass")])
        self.assertEqual(report["kind"], "dojo-tott-stim")
        self.assertIn("G10", report["scope"])
        self.assertTrue(report["stopped"])

    def test_the_world_restarts_into_each_prepared_instance(self):
        self.report()
        self.assertEqual([c[0] for c in self.calls], ["presence", "start", "ra", "stop", "logs",
                                                      "presence", "start", "ra", "stop", "logs",
                                                      "presence", "start", "ra", "stop", "logs"])
        stops = [c[1] for c in self.calls if c[0] == "stop"]
        sent = [t.split()[3] for t in self.native.sent[:stops[0]] if t.startswith("dojo tott start ")]
        self.assertEqual(sent[-1], "restart-prep")
        sent = [t.split()[3] for t in self.native.sent[stops[0]:stops[1]] if t.startswith("dojo tott start ")]
        self.assertEqual(sent, ["restart", "sentries-prep"])
        self.assertEqual(self.native.sent[stops[1]:][0].split()[3], "sentries")

    def test_each_boot_waits_for_an_empty_live_realm_and_keeps_its_own_logs(self):
        report = self.report()
        self.assertEqual([c[1:] for c in self.calls if c[0] == "presence"], [(False, "ToT stimuli")] * 3)
        self.assertEqual([c[1:] for c in self.calls if c[0] == "logs"], [(s, False) for s in SESSIONS])
        self.assertEqual(report["native_logs"], {s: {"Server.log": s} for s in SESSIONS})

    def test_each_token_is_its_own_and_fits_the_native_rule(self):
        self.report()
        tokens = [t.split()[4] for t in self.native.sent if t.startswith("dojo tott start ")]
        self.assertEqual(len(set(tokens)), len(tokens))
        for token in tokens:
            self.assertRegex(token, r"^tott-[a-z0-9-]{1,59}$")

    def test_refused_with_mod_leeroy_on_or_under_the_foundation_overlay_before_any_change(self):
        for overlay, text in ((None, "Leeroy.Enable = 1\n"), (None, ""),
                              ("brc-foundation-stim", "Leeroy.Enable = 0\n")):
            with self.subTest(overlay=overlay, text=text):
                self.leeroy.write_text(text, encoding="utf-8")
                self.layout.rules_overlay = overlay
                with self.assertRaises(LayoutError):
                    tott_stim.run(self.layout, log=lambda _: None)
                self.assertEqual(self.calls, [])

    def test_a_gate_that_fails_fails_the_run(self):
        late = LINES | {"elevator": ["dojo_tott_stim name=elevator members=4 reached=4 slowest_ms=31000"]}
        self.native = FakeNative(lines=late)
        report = self.report()
        self.assertEqual(self.verdicts(report), {"G8": "pass", "G9": "pass", "G11": "fail", "C3-S4": "pass"})
        self.assertFalse(report["ok"])
        self.assertNotIn("error", report)

    def test_a_sentries_prep_that_failed_is_never_restarted_into(self):
        self.native = FakeNative(fail={"sentries-prep": "sentries_alive"})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("sentries_alive", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        self.assertEqual(self.starts()[-1], ["sentries-prep"])
        self.assertEqual(self.verdicts(report), {"G8": "pass", "G9": "pass", "G11": "pass", "C3-S4": "no data"})

    def test_a_player_on_the_live_realm_before_the_last_boot_stops_it_with_the_rest_judged(self):
        self.live = [None, None, "owner online"]
        report = self.report()
        self.assertIn("owner online", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        self.assertEqual(self.verdicts(report)["G8"], "pass")
        self.assertEqual(self.verdicts(report)["C3-S4"], "no data")
        self.assertTrue(report["stopped"])
        self.assertEqual(list(report["native_logs"]), SESSIONS[:2])


class CliTest(unittest.TestCase):
    def test_realm_tott_stim_runs_the_stimuli_and_exits_on_their_verdict(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            with self.subTest(ok=ok), patch.object(tott_stim, "run", return_value={"ok": ok, "out": "x"}) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tott-stim"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(tott_stim, "run", side_effect=LayoutError("mod-leeroy on")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tott-stim"]), 1)


if __name__ == "__main__":
    unittest.main()
