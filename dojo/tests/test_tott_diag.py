"""The R8 capture (realm tott-diag ghursha, `dojo tottdiag`): a diagnostic run, no gate, that records what each bot's
engine tries while Ghur'sha holds a member under Enslave, and reads it by the readings registered before the run
(.superpowers ghursha-r8-capture-design.md). The registered ToT stimuli and their judge stay byte-identical: a pin
holds their files."""

import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import found_run, stim, tott_diag, tott_stim, trace
from leeroy_dojo.realm.layout import LayoutError
from test_tott_stim import stage_world
from test_trace import configs

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "modules" / "mod-dojo" / "src" / "Runtime"
NATIVE = RUNTIME / "DojoTottDiag.cpp"
FIXTURE = ROOT / "modules" / "mod-dojo" / "tests" / "fixtures" / "tott_diag_lines.jsonl"

# The gate's registered ToT stimuli, their native and their judge, LF-normalised: the capture adds files beside them
# and changes none. A change that means to touch them re-pins here, in its own reviewed PR.
REGISTERED = {
    "dojo/leeroy_dojo/realm/tott.py": "11bbfdc1d3d718e029e6cc310673b312803de6667cdf561eb97e194c54d7ad7b",
    "dojo/leeroy_dojo/realm/tott_stim.py": "6f1ce6d63cf5d846da3c89fb0ece6453e670a7945220ecb548ae832a52709cea",
    "modules/mod-dojo/src/Runtime/DojoTottStimulus.cpp":
        "0e242bd710fe8e6d822fa64788497a0d528816923996e16c9272ce8e167bad21",
    "modules/mod-dojo/src/Runtime/DojoTottStimulus.h":
        "687a60866fddffff06e8dd86c146ed69c34fa53651695d2bc6d8f680a6a1aa73",
    "modules/mod-dojo/src/Runtime/DojoTottObserver.cpp":
        "1ae860210108c12d124c12e63ab2ca4dfa508ceae8997cc3b175e993f1ef59a6",
    "modules/mod-dojo/src/Runtime/DojoTottObserver.h":
        "b9dbb0d3edacca683b8121014decbe3f80a6babfe15af2295d6930115dbfec7d",
    "modules/mod-dojo/src/Lib/DojoTottStim.cpp": "99547a026ecb562ffb8e86d4db8a6f83ba40642ec8ccb9164e82c49905414e52",
    "modules/mod-dojo/src/Lib/DojoTottStim.h": "689177a8643abb7ba4b0a82bc20d789c28191184318895f4d82531821ef6673c",
    "modules/mod-dojo/src/Lib/DojoTott.cpp": "d3581e683f5cfeb05ddd05cadbfe261449b26c3e7db03a7c045b560a820106de",
    "modules/mod-dojo/src/Lib/DojoTott.h": "cf9a1a2a69ba1c33806305ba5296f42777a88a337077bdfa74f80057d9a8b5e4",
}

TANK, HEALER, MAGE, ROGUE = 4101, 4102, 4103, 4104
ROSTER = [f"dojo_tott_r8_roster bot={TANK} name=Dojotank role=t",
          f"dojo_tott_r8_roster bot={HEALER} name=Dojohealb role=h",
          f"dojo_tott_r8_roster bot={MAGE} name=Dojodpsa role=d",
          f"dojo_tott_r8_roster bot={ROGUE} name=Dojodpsd role=d"]
NAMES = {TANK: "Dojotank", HEALER: "Dojohealb", MAGE: "Dojodpsa", ROGUE: "Dojodpsd"}
ROLES = {TANK: "t", HEALER: "h", MAGE: "d", ROGUE: "d"}


def sample(ms, enslaved=0, hp=0.0, ctarget=0, victim=0, engaged=1, hostile=1, dead=()):
    """One sampler tick: the party line, then each bot's line. A bot holds `ctarget` and `victim` (by default none),
    the enslaved member holds nothing, and every bot but `dead` is alive."""
    out = [f"dojo_tott_r8_party ms={ms} enslaved={enslaved} charmed={int(bool(enslaved))} enslaved_hp={hp:.2f} "
           "ghursha_hp=95.00"]
    for bot in (TANK, HEALER, MAGE, ROGUE):
        alive = int(bot not in dead)
        held = ctarget if bot not in (enslaved, HEALER) and alive else 0
        hit = victim if bot not in (enslaved, HEALER) and alive else 0
        forced = enslaved if bot not in (HEALER, enslaved) else 0
        out.append(f"dojo_tott_r8 ms={ms} bot={bot} role={ROLES[bot]} alive={alive} engine={'c' if alive else 'd'} "
                   f"ctarget={held} victim={hit} forced={forced} engaged={engaged} "
                   f"hostile={hostile if bot != enslaved else 0}")
    return out


def act(bot, action, result="OK"):
    return f"{NAMES[bot]} A:{action} - {result}"


def flicker(bots, times):
    """R8's attack, then the invalid-target drop, `times` over for each bot: H1's mechanism in the engine's words."""
    out = []
    for _ in range(times):
        for bot in bots:
            out += [f"{NAMES[bot]} --- AI Tick ---", f"{NAMES[bot]} T:tott forced target",
                    act(bot, "tott attack forced target"), act(bot, "drop target")]
    return out


def window(enslaved, hps, between, **kw):
    """A window: one sample per hp, `between` lines after the first, then the release sample."""
    lines = []
    for i, hp in enumerate(hps):
        lines += sample(10000 + 200 * i, enslaved, hp, **kw)
        if i == 0:
            lines += between
    return lines + sample(10000 + 200 * len(hps))


class RegisteredPinTest(unittest.TestCase):
    def test_the_registered_tott_stimuli_and_judge_are_byte_identical(self):
        for name, digest in REGISTERED.items():
            with self.subTest(file=name):
                data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest, f"{name} changed")


class SpecTest(unittest.TestCase):
    def test_one_session_no_gate_and_the_trace_allowed(self):
        d = tott_diag.DUNGEON
        self.assertEqual(d.key, "tottdiag")
        self.assertEqual(d.sessions, ((("ghursha", None),),))
        self.assertEqual(d.session_names, ("ghursha",))
        self.assertEqual(d.gates, ())
        self.assertEqual(d.judge({}), [])
        self.assertTrue(d.trace)
        self.assertEqual(d.overlay, found_run.OVERLAY)  # mod-leeroy's overlay stays refused, as for the stimuli
        self.assertEqual(d.slugs, tott_stim.DUNGEON.slugs)
        self.assertFalse(tott_stim.DUNGEON.trace)


class ReadingsTest(unittest.TestCase):
    def reading(self, lines):
        return tott_diag.readings(ROSTER + lines)

    def test_h1_when_every_free_non_healer_flickers_three_times_and_the_member_holds_above_half(self):
        result = self.reading(window(MAGE, [96.0, 90.0, 84.0, 80.0], flicker([TANK, ROGUE], 3)))
        self.assertEqual(result["reading"], "H1")
        w, = result["windows"]
        self.assertEqual((w["enslaved"], w["non_healers"], w["min_hp"]), (MAGE, ["Dojodpsd", "Dojotank"], 80.0))
        self.assertEqual(w["alternations"], {"Dojodpsd": 3, "Dojotank": 3})

    def test_two_flickers_are_not_h1(self):
        result = self.reading(window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 2)))
        self.assertNotEqual(result["reading"], "H1")

    def test_r8_works_when_an_attack_lands_and_the_member_breaks_at_half(self):
        attack = [act(TANK, "tott attack forced target"), act(ROGUE, "tott attack forced target")]
        result = self.reading(window(MAGE, [90.0, 70.0, 49.5], attack, ctarget=MAGE, victim=MAGE))
        self.assertEqual(result["reading"], "R8 works")

    def test_inconclusive_level_when_r8_holds_its_target_and_the_member_stays_above_half(self):
        attack = [act(TANK, "tott attack forced target"), act(ROGUE, "tott attack forced target")]
        result = self.reading(window(MAGE, [99.0, 97.0, 95.0, 93.0], attack, ctarget=MAGE, victim=MAGE))
        self.assertEqual(result["reading"], "inconclusive: level")

    def test_an_attack_without_a_held_target_and_no_break_is_unexplained(self):
        attack = [act(TANK, "tott attack forced target")]
        result = self.reading(window(MAGE, [99.0, 98.0, 97.0], attack))
        self.assertEqual(result["reading"], "unexplained")

    def test_silent_r8_names_h4_h3_or_h2(self):
        tick = [f"{NAMES[TANK]} --- AI Tick ---", act(TANK, "dps assist")]
        self.assertEqual(self.reading(window(MAGE, [99.0, 98.0], tick, engaged=0))["reading"], "H4")
        self.assertEqual(self.reading(window(MAGE, [99.0, 98.0], tick, hostile=0))["reading"], "H3")
        self.assertEqual(self.reading(window(MAGE, [99.0, 98.0], tick))["reading"], "H2")
        fired = tick + [f"{NAMES[TANK]} T:tott forced target", f"{NAMES[ROGUE]} T:tott forced target"]
        self.assertEqual(self.reading(window(MAGE, [99.0, 98.0], fired))["reading"], "unexplained")

    def test_a_window_without_two_free_non_healers_is_inconclusive_party(self):
        result = self.reading(window(MAGE, [96.0, 90.0], flicker([TANK], 3), dead=(ROGUE,)))
        self.assertEqual(result["windows"][0]["reading"], "inconclusive: party")
        self.assertEqual(result["reading"], "inconclusive")

    def test_no_window_is_inconclusive(self):
        result = self.reading(sample(0) + sample(200))
        self.assertEqual((result["reading"], result["windows"]), ("inconclusive", []))

    def test_windows_that_disagree_are_mixed_and_agreeing_ones_carry(self):
        h1 = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        h4 = window(ROGUE, [99.0, 98.0], [act(TANK, "dps assist")], engaged=0)
        self.assertEqual(self.reading(h1 + h4)["reading"], "mixed")
        again = window(ROGUE, [96.0, 90.0, 84.0], flicker([TANK, MAGE], 3))
        self.assertEqual(self.reading(h1 + again)["reading"], "H1")

    def test_a_trace_line_outside_a_window_counts_for_none(self):
        lines = sample(0) + flicker([TANK, ROGUE], 3) + window(MAGE, [96.0, 90.0], [])
        self.assertNotEqual(self.reading(lines)["reading"], "H1")


class LinesGoldenTest(unittest.TestCase):
    """modules/mod-dojo/tests/fixtures/tott_diag_lines.jsonl: the C++ tests format each line byte for byte
    (TestTottDiag.cpp); the readings parse them back into the same fields."""

    def test_every_line_reads_back_as_its_fields(self):
        cases = [json.loads(line) for line in FIXTURE.read_bytes().decode("utf-8").split("\n") if line.strip()]
        self.assertGreaterEqual(len(cases), 7)
        for case in cases:
            with self.subTest(line=case["line"]):
                self.assertEqual(tott_diag.parse(case["kind"], case["line"]), case["fields"])


class FakeNative:
    """`dojo tottdiag` as the native capture answers it: logs in, then ends done with its facts."""

    def __init__(self, failure=""):
        self.failure = failure
        self.sent = []
        self.trial = None

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo tottdiag start "):
            self.trial = dict(name=words[3], token=words[4], polls=0)
            return "dojo tottdiag: started"
        if text == "dojo tottdiag status":
            t = self.trial
            t["polls"] += 1
            out = dict(kind="dojo-tottdiag", format=1, stimulus=t["name"], token=t["token"], state="login",
                       failure="", notes=[], lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
            if t["polls"] == 1:
                return "dojo-tottdiag " + json.dumps(out)
            return "dojo-tottdiag " + json.dumps(out | dict(state="done", failure=self.failure, cleanup=True,
                                                             facts=dict(ending="windows", windows=3)))
        return ""


class RunTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ("build", "data", "logs", "source"):
            (root / name).mkdir(parents=True)
        (root / "build/dojo-configure.json").write_text(json.dumps(dict(offline_acceptance=True)), encoding="utf-8")
        self.root = root
        self.layout = self.make_layout(trace.OVERLAY, traced=True)
        self.running = False
        self.native = FakeNative()
        self.calls = []
        self.trace_lines = ROSTER + window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        patches = dict(
            running=patch.object(stim.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(stim.world, "preflight", return_value={"ok": True}),
            identity=patch.object(stim.mysql, "verify_identity"),
            client=patch.object(stim.mysql, "Client"),
            prov=patch.object(stim.raids, "provenance", return_value=dict(revisions={})),
            accounts=patch.object(stim.offline, "_fixture_accounts"),
            fixture=patch.object(stim.offline, "prepare_fixture", side_effect=self.prepare),
            logs=patch.object(stim.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(stim.presence, "owner_offline", return_value=None),
            start=patch.object(stim.world, "start", side_effect=self.start),
            stop=patch.object(stim.world, "stop", side_effect=self.stop),
            ra=patch.object(stim.world, "ra", side_effect=self.ra),
            sleep=patch.object(stim.time, "sleep"))
        for p in patches.values():
            p.start()
        self.addCleanup(patch.stopall)
        stage_world(self.layout, tott_stim.DUNGEON.slugs)

    def make_layout(self, overlay, traced):
        values = {"worldserver.conf": {"Logger.playerbots": trace.LOGGER_VALUE},
                  "modules/playerbots.conf": {"Playerbots.LogInGroupOnly": "0"}} if traced else {}
        return SimpleNamespace(rules_overlay=overlay, roots=dict(build=str(self.root / "build"),
                               source=str(self.root / "source"), core=str(self.root / "core")),
                               configs=configs(self.root / "configs", values), data=self.root / "data",
                               logs=self.root / "logs", server=SimpleNamespace(root_cnf="x"))

    def prepare(self, layout, log=print):
        self.calls.append(("checkpoint",))
        return dict(guild=3), "d" * 64

    def start(self, layout, log=print):
        self.calls.append(("start",))
        self.running = True

    def stop(self, layout, log=print):
        self.calls.append(("stop",))
        self.running = False

    def keep_logs(self, layout, out, started_at):
        Path(out, "Playerbots.log").write_text("\n".join(self.trace_lines) + "\n", encoding="utf-8")
        return {"Playerbots.log": "x"}

    def ra(self, layout):
        native = self.native

        class Ctx:
            def __enter__(self_inner):
                return native

            def __exit__(self_inner, *exc):
                return False
        return Ctx()

    def test_the_capture_runs_once_and_reads_its_trace(self):
        report = tott_diag.run(self.layout, log=lambda _: None)
        self.assertTrue(report["ok"], report.get("error"))
        self.assertEqual([t.split()[:4] for t in self.native.sent if " start " in t],
                         [["dojo", "tottdiag", "start", "ghursha"]])
        self.assertEqual(self.calls[0], ("checkpoint",))  # the fixture's saved state comes back before the boot
        self.assertEqual(report["readings"]["reading"], "H1")
        on_disk = json.loads((Path(report["out"]) / "readings.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk, report["readings"])

    def test_a_missing_trace_is_inconclusive_not_an_error(self):
        self.trace_lines = []
        report = tott_diag.run(self.layout, log=lambda _: None)
        self.assertEqual(report["readings"]["reading"], "inconclusive")

    def test_it_refuses_a_realm_without_its_overlay_or_its_keys(self):
        for overlay, traced in (("dungeon-gate", True), (trace.OVERLAY, False), (None, False)):
            with self.subTest(overlay=overlay, traced=traced), self.assertRaises(LayoutError):
                tott_diag.run(self.make_layout(overlay, traced), log=lambda _: None)
        self.assertEqual(self.calls, [])


class NativeDiagTest(unittest.TestCase):
    """`dojo tottdiag` (DojoTottDiag.cpp), which CI compiles only in its disabled build."""

    def native(self):
        self.assertTrue(NATIVE.exists(), "DojoTottDiag.cpp")
        return NATIVE.read_text(encoding="utf-8")

    def method(self, name):
        found = re.search(rf"^    (?:void|bool) {name}\([^)]*\)\n    \{{\n(.*?)^    \}}$", self.native(), re.M | re.S)
        self.assertIsNotNone(found, f"one {name} in DojoTottDiag.cpp")
        return found.group(1)

    def test_the_loader_runs_it_and_it_answers_the_runner_s_words(self):
        loader = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "DojoTottDiag.h"', loader)
        self.assertIn("AddSC_dojo_tott_diag();", loader)
        text = self.native()
        self.assertEqual(text.count("void AddSC_dojo_tott_diag()"), 3)  # the capture, and the disabled builds'
        for word in ('{ "tottdiag", commands }', '"dojo tottdiag: "', '"dojo-tottdiag "',
                     '{ "kind", "dojo-tottdiag" }'):
            self.assertIn(word, text)

    def test_the_hold_writes_health_and_never_touches_the_enslaved_member(self):
        """PM's condition: the full-health hold sets health directly, never through a spell, a heal or anything that
        makes threat or a combat event, and leaves the member under 76207 alone."""
        hold = self.method("Hold")
        self.assertIn("S::HoldsWhole(", hold)
        self.assertIn("HasAura(T::Id::Enslave)", hold)
        self.assertIn("IsCharmed()", hold)
        self.assertLess(hold.index("S::HoldsWhole("), hold.index("SetHealth("))
        for word in ("CastSpell", "CastCustomSpell", "HealBySpell", "DealHeal", "ModifyHealth", "AddThreat",
                     "EngageWithTarget", "SetInCombatWith", "AttackStart", "DealDamage", "SetFullHealth", "Energize"):
            self.assertNotIn(word, hold)
        self.assertIn("Hold(map);", self.method("Watch"))

    def test_the_fixture_is_a_gm_only_for_the_fight(self):
        self.assertIn("SetGameMaster(true)", self.method("Party"))
        cleanup = self.method("Cleanup")
        self.assertIn("SetGameMaster(false)", cleanup)
        self.assertLess(cleanup.index("SetGameMaster(false)"), cleanup.index("player->TeleportTo(0,"))
        self.assertIn("IsGameMaster()", self.method("Login"))  # a GM fixture at the start is unclean

    def test_the_sampler_reads_r8_s_own_values_into_the_bots_log(self):
        body = self.method("Sample")
        for word in ("TottForcedTarget(", "TottEngaged(", '"current target"', "S::BotLine(", "S::PartyLine(",
                     'LOG_INFO("playerbots"'):
            self.assertIn(word, body)

    def test_erunak_s_blow_is_s3_s_with_the_tank_as_attacker(self):
        self.assertIn("Unit::DealDamage(tank, erunak, erunak->GetHealth());", self.method("Pull"))


class CliTest(unittest.TestCase):
    def test_realm_tott_diag_runs_the_capture_and_exits_on_its_run(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            report = {"ok": ok, "out": "x", "readings": {"reading": "H1", "windows": []}}
            with self.subTest(ok=ok), patch.object(tott_diag, "run", return_value=report) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tott-diag", "ghursha"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(tott_diag, "run", side_effect=LayoutError("no overlay")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tott-diag", "ghursha"]), 1)


if __name__ == "__main__":
    unittest.main()
