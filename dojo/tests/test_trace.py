"""The playerbots engine trace (realm/trace.py): Logger.playerbots at debug or Playerbots.LogInGroupOnly off logs every
action every bot tries each tick. Only the R8 capture (realm tott-diag) runs with them, under its own reviewed rules
overlay, tott-r8-trace. world.start refuses that overlay or either key for every runner, after preflight, unless its
caller opts in, and only the capture's runner does; the stimuli's shared runner, the sets and the foundation's
stimuli also refuse it early, before they touch the world."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from leeroy_dojo.realm import conf, found_run, offline, raids, sets, sota, stim, trace, world
from leeroy_dojo.realm.layout import LayoutError

RULES = Path(__file__).resolve().parents[2] / "scripts" / "dojo" / "training-rules.json"
REGISTERED = {"worldserver.conf": ("Logger.playerbots", "4,Console Playerbots"),
              "modules/playerbots.conf": ("Playerbots.LogInGroupOnly", "1")}


def configs(root, values=None):
    """A realm's configs as provisioned: the registered values, then `values` ({file: {key: value}}) over them."""
    files = {name: {key: value} for name, (key, value) in REGISTERED.items()}
    files["modules/mod_leeroy.conf"] = {"Leeroy.Enable": "0"}
    for name, extra in (values or {}).items():
        files.setdefault(name, {}).update(extra)
    for name, keys in files.items():
        path = Path(root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f'{key} = "{value}"\n' for key, value in keys.items()), encoding="utf-8")
    return Path(root)


class RefusalTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def layout(self, values=None, overlay="dungeon-gate"):
        return SimpleNamespace(configs=configs(self.temp.name, values), rules_overlay=overlay)

    def test_the_registered_logging_is_no_refusal(self):
        self.assertIsNone(trace.refusal(self.layout()))
        self.assertIsNone(trace.refusal(self.layout({"worldserver.conf": {"Logger.playerbots": "3,Console"}})))

    def test_logger_playerbots_at_debug_or_finer_is_refused(self):
        for value in ("5,Playerbots", "5,Console Playerbots", "6,Playerbots"):
            with self.subTest(value=value):
                why = trace.refusal(self.layout({"worldserver.conf": {"Logger.playerbots": value}}))
                self.assertIn("Logger.playerbots", why)

    def test_a_level_the_check_cannot_read_is_refused(self):
        for value in ("x,Playerbots", "", ",Playerbots"):
            with self.subTest(value=value):
                why = trace.refusal(self.layout({"worldserver.conf": {"Logger.playerbots": value}}))
                self.assertIn("Logger.playerbots", why)

    def test_a_child_logger_at_debug_is_not_the_engine_trace(self):
        values = {"worldserver.conf": {"Logger.playerbots.toc_worm": "5,WormRoute"}}
        self.assertIsNone(trace.refusal(self.layout(values)))

    def test_every_bot_logging_is_refused(self):
        why = trace.refusal(self.layout({"modules/playerbots.conf": {"Playerbots.LogInGroupOnly": "0"}}))
        self.assertIn("Playerbots.LogInGroupOnly", why)

    def test_a_missing_config_is_refused(self):
        """M1: the check fails closed: a file it cannot read is no proof the trace is off."""
        for name in (trace.WORLD, trace.BOTS):
            with self.subTest(name=name):
                layout = self.layout()
                (Path(layout.configs) / name).unlink()
                self.assertIn(name, trace.refusal(layout))

    def test_log_in_group_only_is_off_only_when_absent_or_one_of_the_core_s_true_spellings(self):
        """M1: AzerothCore reads 1, y, on, yes and true (any case) as true (StringConvert.h); 0, n, off, no, false and
        anything it cannot parse are refused."""
        for value in ("0", "false", "FALSE", "off", "no", "n", "2", "", "maybe"):
            with self.subTest(value=value):
                why = trace.refusal(self.layout({"modules/playerbots.conf": {"Playerbots.LogInGroupOnly": value}}))
                self.assertIn("Playerbots.LogInGroupOnly", why)
        for value in ("1", "true", "TRUE", "yes", "on", "y"):
            with self.subTest(value=value):
                layout = self.layout({"modules/playerbots.conf": {"Playerbots.LogInGroupOnly": value}})
                self.assertIsNone(trace.refusal(layout))
        layout = self.layout()
        (Path(layout.configs) / trace.BOTS).write_text("Playerbots.Enabled = 1\n", encoding="utf-8")
        self.assertIsNone(trace.refusal(layout))  # absent: the compiled default, true

    def test_the_trace_overlay_itself_is_refused(self):
        why = trace.refusal(self.layout(overlay=trace.OVERLAY))
        self.assertIn(trace.OVERLAY, why)

    def test_on_reads_both_keys_as_the_overlay_sets_them(self):
        self.assertFalse(trace.on(self.layout()))
        self.assertFalse(trace.on(self.layout({"worldserver.conf": {"Logger.playerbots": "5,Playerbots"}})))
        both = {"worldserver.conf": {"Logger.playerbots": "5,Playerbots"},
                "modules/playerbots.conf": {"Playerbots.LogInGroupOnly": "0"}}
        self.assertTrue(trace.on(self.layout(both, overlay=trace.OVERLAY)))


class OverlayTest(unittest.TestCase):
    """tott-r8-trace is dungeon-gate's realm and the two trace keys, nothing else, so the capture runs where the
    sets ran."""

    def overlays(self):
        return json.loads(RULES.read_text(encoding="utf-8"))["overlays"]

    def test_the_trace_overlay_is_dungeon_gate_and_the_two_keys(self):
        overlays = self.overlays()
        traced, gate = overlays[trace.OVERLAY]["files"], overlays["dungeon-gate"]["files"]
        self.assertEqual(sorted(traced), sorted(gate))
        added = {name: sorted(set(traced[name]) - set(gate[name])) for name in traced}
        self.assertEqual(added, {"worldserver.conf": ["Logger.playerbots"],
                                 "modules/playerbots.conf": ["Playerbots.LogInGroupOnly"],
                                 "modules/mod_dungeon_clear.conf": []})
        for name, keys in gate.items():
            for key, entry in keys.items():
                self.assertEqual(traced[name][key], entry, f"{name} {key}")
        self.assertEqual(traced["worldserver.conf"]["Logger.playerbots"]["value"], trace.LOGGER_VALUE)
        self.assertEqual(traced["modules/playerbots.conf"]["Playerbots.LogInGroupOnly"]["value"], "0")
        for name, key in (("worldserver.conf", "Logger.playerbots"),
                          ("modules/playerbots.conf", "Playerbots.LogInGroupOnly")):
            self.assertTrue(traced[name][key]["why"].strip())
        self.assertIn("tott-diag", overlays[trace.OVERLAY]["about"])

    def test_the_rules_load_with_it_chosen(self):
        rules = conf.load_rules(RULES, trace.OVERLAY)
        self.assertEqual(rules["worldserver.conf"].training["Logger.playerbots"], trace.LOGGER_VALUE)

    def test_the_overlay_s_logger_value_is_debug_to_the_file_only(self):
        self.assertEqual(trace.LOGGER_VALUE, "5,Playerbots")
        self.assertEqual(trace.level(trace.LOGGER_VALUE), trace.DEBUG)


class PullTraceOverlayTest(unittest.TestCase):
    """dungeon-gate-pulltrace (B's gate, PM 2026-12-24, Q-A) is dungeon-gate's realm and two logging keys, nothing else:
    dungeon-clear's pull trace (TRACE, level 6) reaches DungeonClear.log, and the engine trace stays off."""

    def overlays(self):
        return json.loads(RULES.read_text(encoding="utf-8"))["overlays"]

    def test_the_pulltrace_overlay_is_dungeon_gate_and_the_two_logging_keys(self):
        overlays = self.overlays()
        pulled, gate = overlays[sets.PULLTRACE]["files"], overlays["dungeon-gate"]["files"]
        self.assertEqual(sorted(pulled), sorted(gate))
        added = {name: sorted(set(pulled[name]) - set(gate[name])) for name in pulled}
        self.assertEqual(added, {"worldserver.conf": ["Appender.DungeonClear", "Logger.playerbots.dungeonclear.pull"],
                                 "modules/playerbots.conf": [], "modules/mod_dungeon_clear.conf": []})
        for name, keys in gate.items():
            for key, entry in keys.items():
                self.assertEqual(pulled[name][key], entry, f"{name} {key}")
        world = pulled["worldserver.conf"]
        # AzerothCore LogCommon.h: INFO=4, TRACE=6; Appender::write drops a message above the appender's level.
        self.assertEqual(world["Appender.DungeonClear"]["value"], "2,6,1,DungeonClear.log")
        self.assertEqual(world["Logger.playerbots.dungeonclear.pull"]["value"], "6,DungeonClear")
        for key in ("Appender.DungeonClear", "Logger.playerbots.dungeonclear.pull"):
            self.assertTrue(world[key]["why"].strip())
        self.assertNotIn("Logger.playerbots", world)
        self.assertNotIn("Logger.playerbots.dungeonclear", world)

    def test_the_rules_load_with_it_chosen(self):
        rules = conf.load_rules(RULES, sets.PULLTRACE)["worldserver.conf"].training
        self.assertEqual(rules["Logger.playerbots.dungeonclear.pull"], "6,DungeonClear")
        self.assertEqual(rules["Appender.DungeonClear"], "2,6,1,DungeonClear.log")
        self.assertEqual(rules["Logger.playerbots.dungeonclear"], "4,DungeonClear")
        self.assertEqual(rules["Logger.playerbots"], "4,Console Playerbots")

    def test_trace_refusal_ignores_the_pull_logger(self):
        with tempfile.TemporaryDirectory() as root:
            pulled = {"worldserver.conf": {"Appender.DungeonClear": "2,6,1,DungeonClear.log",
                                           "Logger.playerbots.dungeonclear": "4,DungeonClear",
                                           "Logger.playerbots.dungeonclear.pull": "6,DungeonClear"}}
            layout = SimpleNamespace(configs=configs(root, pulled), rules_overlay=sets.PULLTRACE)
            self.assertIsNone(trace.refusal(layout))
            self.assertFalse(trace.on(layout))


class GateRunnersRefuseTest(unittest.TestCase):
    """Each gate runner refuses the trace before it looks at the world: world.running is never asked."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        p = patch("leeroy_dojo.realm.world.running", side_effect=AssertionError("the world was asked"))
        p.start()
        self.addCleanup(p.stop)

    def layout(self, values, overlay):
        (self.root / "data" / "sql").mkdir(parents=True, exist_ok=True)
        return SimpleNamespace(configs=configs(self.root / "configs", values), rules_overlay=overlay,
                               data=self.root / "data", roots=dict(core=str(self.root / "core")))

    def traced(self):
        return {"worldserver.conf": {"Logger.playerbots": "5,Playerbots"}}

    def test_the_stimuli_s_shared_runner_refuses_it(self):
        d = stim.Dungeon(key="x", label="X", sessions=(), session_names=(), gates=(), judge=lambda _: [], scope="",
                         overlay="brc-foundation-stim", deadline_s=1)
        for values, overlay in ((self.traced(), "dungeon-gate"), ({}, trace.OVERLAY),
                                ({"modules/playerbots.conf": {"Playerbots.LogInGroupOnly": "0"}}, "dungeon-gate")):
            with self.subTest(values=values, overlay=overlay), self.assertRaises(LayoutError) as caught:
                stim.run(self.layout(values, overlay), d, log=lambda _: None)
            self.assertRegex(str(caught.exception), "Logger.playerbots|LogInGroupOnly|tott-r8-trace")

    def test_the_sets_refuse_it(self):
        for name in sets.TOTT.slugs:
            (self.root / "data" / "sql").mkdir(parents=True, exist_ok=True)
            (self.root / "data" / "sql" / f"{name}.sql").write_text("", encoding="utf-8")
        with patch.dict(os.environ, {name: "" for name in sets.LEDGERS}):
            self.assertIsNone(sets.refusal(self.layout({}, "dungeon-gate"), sets.TOTT))
            self.assertIn("Logger.playerbots", sets.refusal(self.layout(self.traced(), "dungeon-gate"), sets.TOTT))

    def test_the_foundation_s_stimuli_refuse_it(self):
        with self.assertRaises(LayoutError) as caught:
            found_run.run(self.layout(self.traced(), found_run.OVERLAY), log=lambda _: None)
        self.assertIn("Logger.playerbots", str(caught.exception))


TRACED = ({"worldserver.conf": {"Logger.playerbots": "5,Playerbots"}}, "dungeon-gate")


class Booted(Exception):
    pass


class WorldStartRefusesTest(unittest.TestCase):
    """I2: world.start itself refuses the trace, after preflight, for every runner; only the capture's runner passes
    the opt-in (stim.run, with its dungeon's trace)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.spawn = MagicMock(side_effect=Booted)
        stubs = dict(preflight=MagicMock(return_value={}), _require_mysql=MagicMock(), _ports_free=MagicMock(),
                     link_exe_configs=MagicMock(), worldserver_args=MagicMock(return_value=[]),
                     child_env=MagicMock(return_value={}), running=MagicMock(return_value=False), stop=MagicMock())
        for name, stub in stubs.items():
            p = patch.object(world, name, stub)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(world.mysql, "spawn_detached", self.spawn)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(world.fggame, "watch", return_value=None)  # #733's hold reads free; looked up at each call
        p.start()
        self.addCleanup(p.stop)

    def layout(self, values=None, overlay="dungeon-gate"):
        for name in ("logs", "data"):
            (self.root / name).mkdir(exist_ok=True)
        root = self.root / "configs"
        configs(root, values)
        (root / "modules" / "mod_leeroy.conf").write_text(
            'Leeroy.Enable = "0"\nLeeroy.HumanGuid = "0"\nLeeroy.GuildId = "0"\n', encoding="utf-8")
        (root / "modules" / "mod_dojo.conf").write_text("", encoding="utf-8")
        return SimpleNamespace(configs=root, rules_overlay=overlay, logs=self.root / "logs", data=self.root / "data",
                               runtime=self.root, run_dir=self.root / "run", ports=dict(ra=1),
                               roots=dict(core=str(self.root / "core")),
                               server=SimpleNamespace(root_cnf="x"))

    def refused(self, call):
        """The runner never boots the traced realm, whether it raises the refusal or reports it."""
        try:
            result = call()
        except (LayoutError, world.WorldError) as error:
            text = str(error)
        else:
            text = json.dumps(result, default=str)
        self.assertIn("Logger.playerbots", text)
        self.spawn.assert_not_called()

    def test_a_traced_realm_never_boots_without_the_opt_in(self):
        for values, overlay in (TRACED, ({}, trace.OVERLAY),
                                ({"modules/playerbots.conf": {"Playerbots.LogInGroupOnly": "0"}}, "dungeon-gate")):
            with self.subTest(values=values, overlay=overlay), self.assertRaises(LayoutError) as caught:
                world.start(self.layout(values, overlay), log=lambda _: None)
            self.assertRegex(str(caught.exception), "Logger.playerbots|LogInGroupOnly|tott-r8-trace")
        self.spawn.assert_not_called()

    def test_preflight_runs_before_the_refusal(self):
        """Review r2's N5: the refusal sits after preflight, as ruled."""
        order, real = [], trace.refusal
        world.preflight.side_effect = lambda *a, **k: order.append("preflight") or {}
        with patch.object(trace, "refusal", side_effect=lambda layout: order.append("refusal") or real(layout)), \
                self.assertRaises(LayoutError):
            world.start(self.layout(*TRACED), log=lambda _: None)
        self.assertEqual(order, ["preflight", "refusal"])

    def test_a_refused_traced_realm_never_reads_fg_game(self):
        """The merge of #728 with #733: the trace refusal comes before the fg_game hold, so a traced realm is refused
        even while fg_game reads busy, and the reader is never called."""
        reader = MagicMock(return_value="fg_game: busy at the 14400 s cap")
        with self.assertRaises(LayoutError) as caught:
            world.start(self.layout(*TRACED), log=lambda _: None, fg_watch=reader)
        self.assertIn("Logger.playerbots", str(caught.exception))
        reader.assert_not_called()
        self.spawn.assert_not_called()

    def test_the_opt_in_and_an_untraced_realm_boot(self):
        with self.assertRaises(Booted):
            world.start(self.layout(*TRACED), log=lambda _: None, trace_ok=True)
        with self.assertRaises(Booted):
            world.start(self.layout(), log=lambda _: None)

    def test_only_the_capture_s_runner_opts_in(self):
        realm = Path(world.__file__).parent
        users = sorted(p.name for p in realm.glob("*.py") if "trace_ok" in p.read_text(encoding="utf-8"))
        self.assertEqual(users, ["offline.py", "stim.py", "world.py"])
        runner = (realm / "stim.py").read_text(encoding="utf-8")
        self.assertIn("world.start(layout, log=log, trace_ok=d.trace)", runner)
        self.assertIn("offline.prepare_fixture(layout, log, trace_ok=d.trace)", runner)  # review r2's N3
        fixture = (realm / "offline.py").read_text(encoding="utf-8")
        self.assertEqual(fixture.count("trace_ok"), 3)  # the signature, and the one boot that passes it on
        self.assertIn("def prepare_fixture(layout, log=print, *, trace_ok=False):", fixture)
        self.assertIn("world.start(layout, log=log, trace_ok=trace_ok)", fixture)

    def test_the_raid_acceptance_never_boots_a_traced_realm(self):
        with patch.object(raids.mysql, "verify_identity"), patch.object(raids.mysql, "Client"), \
                patch.object(raids, "provenance", return_value=dict(revisions={})):
            self.refused(lambda: raids.run(self.layout(*TRACED), scenarios=raids.SCENARIOS[:1], log=lambda _: None))

    def test_the_offline_fixture_never_boots_a_traced_realm(self):
        checkpoint = MagicMock()
        checkpoint.return_value.restore.return_value = None
        with patch.object(offline, "FixtureCheckpoint", checkpoint):
            self.refused(lambda: offline.prepare_fixture(self.layout(*TRACED), log=lambda _: None))

    def test_the_offline_fixture_passes_the_capture_s_opt_in_through(self):
        checkpoint = MagicMock()
        checkpoint.return_value.restore.return_value = None
        with patch.object(offline, "FixtureCheckpoint", checkpoint), self.assertRaises(Booted):
            offline.prepare_fixture(self.layout(*TRACED), log=lambda _: None, trace_ok=True)

    def test_the_sota_fixture_never_boots_a_traced_realm(self):
        checkpoint = MagicMock()
        checkpoint.return_value.restore.return_value = None
        with patch.object(sota, "FixtureCheckpoint", checkpoint):
            self.refused(lambda: sota.prepare_fixture(self.layout(*TRACED), log=lambda _: None))


if __name__ == "__main__":
    unittest.main()
