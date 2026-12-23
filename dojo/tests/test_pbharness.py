"""realm pb-acceptance without a database or a server: the harness's schemas, its test_env and environment, the
verdict, and a whole run against a fake worldserver that writes test_results.json the way the harness does."""

import copy
import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from leeroy_dojo.__main__ import main
from leeroy_dojo.realm import checks, layout, mysql, pbharness, world
from test_realm import Synthetic

PW = "harnesspw-5k2q"


class Base(unittest.TestCase):
    def setUp(self):
        self.s = Synthetic()
        self.lay = self.s.load()
        mysql.write_client_cnf(self.lay.server.dojo_cnf, "dojo", PW, 13306)
        dist = self.lay.build_bin / "configs" / "modules" / "playerbots.conf.dist"
        dist.parent.mkdir(parents=True)
        dist.write_text("[worldserver]\nPlayerbots.AddClassAccountPoolSize = 50\n", encoding="utf-8")
        self.configure({"registered": ["mod_dojo", "mod_playerbots"]})

    def configure(self, receipt: dict) -> None:
        build = Path(self.lay.roots["build"])
        build.mkdir(parents=True, exist_ok=True)
        (build / "dojo-configure.json").write_text(json.dumps(receipt), encoding="utf-8")

    def conf(self, name: str, text: str | None) -> None:
        path = self.lay.configs / "modules" / name
        if text is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def tearDown(self):
        self.s.close()

    def env(self) -> dict[str, str]:
        return pbharness.parse_test_env(pbharness.render_test_env(self.lay, PW, 50))


class SchemaTest(Base):
    def test_the_harness_has_its_own_schemas_beside_the_dojo_ones(self):
        self.assertEqual(self.lay.harness_schemas, {"auth": "dojo_auth_pbtest", "characters": "dojo_characters_pbtest",
                                                    "playerbots": "dojo_playerbots_pbtest"})
        self.assertFalse(set(self.lay.harness_schemas.values()) & set(self.lay.schemas.values()))

    def test_a_harness_name_that_is_a_dojo_or_live_schema_is_refused(self):
        with self.assertRaises(layout.LayoutError):
            self.s.load(database__schemas__characters="dojo_auth_pbtest").harness_schemas
        conf = self.s.live_configs / "modules" / "playerbots.conf"
        conf.write_text('PlayerbotsDatabaseInfo = "127.0.0.1;3306;u;p;dojo_playerbots_pbtest"\n', encoding="utf-8")
        with self.assertRaises(layout.LayoutError):
            self.s.load().harness_schemas

    def test_prepare_touches_only_the_harness_schemas(self):
        sql = pbharness.prepare_sql(self.lay)
        self.assertNotIn("DROP", sql)
        for name in self.lay.schemas.values():
            self.assertNotIn(f"`{name}`", sql)
        for name in self.lay.harness_schemas.values():
            self.assertIn(f"CREATE DATABASE IF NOT EXISTS `{name}`", sql)
            self.assertIn(f"GRANT ALL PRIVILEGES ON `{name.replace('_', chr(92) + '_')}`.* TO 'dojo'@'127.0.0.1';", sql)
        fresh = pbharness.prepare_sql(self.lay, fresh=True)
        self.assertEqual(sorted(line.split("`")[1] for line in fresh.splitlines() if line.startswith("DROP")),
                         sorted(self.lay.harness_schemas.values()))

    def test_db_check_expects_the_harness_grants_once_they_exist(self):
        self.assertEqual(len(checks.expected_grants(self.lay)), 5)
        grants = checks.expected_grants(self.lay, harness=True)
        self.assertEqual(len(grants), 8)
        self.assertIn("GRANT ALL PRIVILEGES ON `dojo\\_auth\\_pbtest`.* TO `dojo`@`127.0.0.1`", grants)
        self.assertEqual(checks.expected_schemas(self.lay, harness=True),
                         set(self.lay.schemas.values()) | set(self.lay.harness_schemas.values()))

    def test_db_check_still_runs_where_harness_names_cannot_exist(self):
        """A 42-48 character dojo schema leaves no room for _pbtest: db-check judges the dojo schemas alone."""
        lay = self.s.load(database__schemas__auth="dojo_auth_" + "x" * 35)
        with self.assertRaises(layout.LayoutError):
            lay.harness_schemas
        self.assertEqual(checks.harness_names(lay), set())
        lay.server.my_ini.parent.mkdir(parents=True, exist_ok=True)
        lay.server.my_ini.write_text(mysql.render_my_ini(lay.server), encoding="utf-8")

        class FakeDb:
            def __init__(self, root):
                self.root = root

            def query(self, sql, database=None, timeout=120):
                if sql.startswith("SHOW DATABASES"):
                    system = ["mysql", "sys"] if self.root else ["information_schema"]
                    return [[s] for s in [*lay.schemas.values(), *system]]
                if sql.startswith("SELECT user, host"):
                    return [["root", "localhost"], ["root", "127.0.0.1"], ["dojo", "127.0.0.1"]]
                if sql.startswith("SHOW GRANTS"):
                    return [[g] for g in checks.expected_grants(lay)]
                if self.root:
                    return []
                raise mysql.MysqlError("mysql exited 1: ERROR 1044: Access denied")
        ident = {"port": "13306", "datadir": "x", "server_uuid": "u", "bind_address": "127.0.0.1", "version": "8.4",
                 "log_bin": "0", "performance_schema": "0", "named_pipe": "0", "shared_memory": "0"}
        clients = iter([FakeDb(True), FakeDb(False)])
        with mock.patch.object(mysql, "Client", side_effect=lambda *a: next(clients)), \
                mock.patch.object(mysql, "verify_identity", return_value=ident):
            report = checks.db_check(lay)
        self.assertTrue(report["ok"], [c for c in report["checks"] if c["status"] == "FAIL"])


class TestEnvTest(Base):
    def test_rendered_test_env_is_upstreams_format_and_passes(self):
        text = pbharness.render_test_env(self.lay, PW, 50)
        for line in text.splitlines():
            self.assertTrue(line.startswith("#") or "=" in line, line)
        env = pbharness.parse_test_env(text)
        self.assertEqual(pbharness.check_test_env(self.lay, env), [])
        self.assertEqual(env["AC_LOGIN_DATABASE_INFO"], f"127.0.0.1;13306;dojo;{PW};dojo_auth_pbtest")
        self.assertEqual(env["AC_UPDATES_ENABLE_DATABASES"], "3")
        self.assertEqual(env["AC_PLAYERBOTS_ADD_CLASS_ACCOUNT_POOL_SIZE"], "50")
        self.assertEqual(pbharness.stock_pool_size(self.lay), 50)

    def test_anything_beyond_the_harness_schemas_is_refused(self):
        login = "AC_LOGIN_DATABASE_INFO"
        cases = [
            ({login: f"127.0.0.1;3306;dojo;{PW};acore_auth"}, ("live port", "live schema name")),
            ({login: f"192.0.2.1;13306;dojo;{PW};dojo_auth_pbtest"}, ("not on loopback",)),
            ({login: f"127.0.0.1;13306;dojo;{PW};dojo_auth"}, ("not the harness schema dojo_auth_pbtest",)),
            ({login: f"127.0.0.1;13307;dojo;{PW};dojo_auth_pbtest"}, ("not the dojo instance's port",)),
            ({login: f"127.0.0.1;13306;root;{PW};dojo_auth_pbtest"}, ("restricted user",)),
            ({login: "127.0.0.1;x"}, ("cannot be read",)),
            ({"AC_CHARACTER_DATABASE_INFO": None}, ("missing",)),
            ({"AC_UPDATES_ENABLE_DATABASES": "7"}, ("world bit",)),
            ({"AC_UPDATES_ENABLE_DATABASES": None}, ("world bit",)),
            ({"AC_WORLD_SERVER_PORT": "8085"}, ("not a reviewed harness setting",)),
            ({"AC_PLAYERBOTS_INTEGRATION_TEST_RUN": "all"}, ("not a reviewed harness setting",)),
            ({"AC_PLAYERBOTS_ADD_CLASS_ACCOUNT_POOL_SIZE": "0"}, ("1-1000",)),
            ({"AC_LEEROY_ENABLE": "1"}, ("not a reviewed harness setting",)),
        ]
        for edits, expected in cases:
            env = self.env()
            for key, value in edits.items():
                if value is None:
                    env.pop(key)
                else:
                    env[key] = value
            with self.subTest(edits=edits):
                problems = " | ".join(pbharness.check_test_env(self.lay, env))
                for text in expected:
                    self.assertIn(text, problems)
                self.assertNotIn(PW, problems)

    def test_a_malformed_line_is_refused_without_echoing_it(self):
        text = pbharness.render_test_env(self.lay, PW, 50)
        for line, expected in ((f"127.0.0.1;13306;dojo;{PW};dojo_auth_pbtest", "a line without '='"),
                               (f"dojo{PW}=1", "not an environment variable name")):
            with self.subTest(expected=expected):
                problems = " | ".join(pbharness.check_test_env(self.lay, pbharness.parse_test_env(text + line + "\n")))
                self.assertIn(expected, problems)
                self.assertNotIn(PW, problems)

    def test_the_child_environment_is_test_env_and_the_run_only(self):
        inherited = {"AC_WORLD_SERVER_PORT": "8085", "AC_LOGIN_DATABASE_INFO": "127.0.0.1;3306;live;pw;acore_auth",
                     "PATH": os.environ.get("PATH", "")}
        with mock.patch.dict(os.environ, inherited, clear=True):
            env = pbharness.harness_env(self.lay, self.env(), ["self_test", "bot_smoke"])
        self.assertNotIn("AC_WORLD_SERVER_PORT", env)
        self.assertEqual(env["AC_LOGIN_DATABASE_INFO"], f"127.0.0.1;13306;dojo;{PW};dojo_auth_pbtest")
        self.assertEqual(env["AC_PLAYERBOTS_INTEGRATION_TEST_RUN"], "self_test,bot_smoke")
        self.assertEqual(env["AC_CONSOLE_ENABLE"], "0")
        self.assertEqual(env["AC_LEEROY_ENABLE"], "0")   # mod-leeroy's defaults would bind the live bridge port
        self.assertEqual({k for k in env if k.startswith("AC_")},
                         pbharness.REVIEWED_KEYS | {"AC_PLAYERBOTS_INTEGRATION_TEST_RUN", "AC_CONSOLE_ENABLE",
                                                    "AC_DISABLE_INTERACTIVE", "AC_LEEROY_ENABLE"})
        bad = self.env() | {"AC_LOGIN_DATABASE_INFO": f"127.0.0.1;3306;dojo;{PW};acore_auth"}
        with self.assertRaises(pbharness.HarnessError) as caught:
            pbharness.harness_env(self.lay, bad, ["self_test"])
        self.assertNotIn(PW, str(caught.exception))

    def test_a_receipt_never_holds_the_password(self):
        described = pbharness.describe_env(self.env())
        self.assertNotIn(PW, json.dumps(described))
        self.assertEqual(described["AC_PLAYERBOTS_DATABASE_INFO"], "127.0.0.1:13306/dojo/dojo_playerbots_pbtest")

    def test_scenarios_parse_like_run_test(self):
        self.assertEqual(pbharness.parse_scenarios(None), ["self_test", "bot_smoke", "ready_check"])
        self.assertEqual(pbharness.parse_scenarios(["self_test,bot_smoke ready_check", "mc*10"]),
                         ["self_test", "bot_smoke", "ready_check", "mc*10"])
        self.assertEqual(pbharness.parse_scenarios(["all"]), ["all"])
        for bad in (["a;b"], ["x*0"], ["../x"], [" , "], ["x*12345"]):
            with self.subTest(bad=bad), self.assertRaises(pbharness.HarnessError):
                pbharness.parse_scenarios(bad)

    def test_the_stock_pool_comes_from_the_build(self):
        (self.lay.build_bin / "configs" / "modules" / "playerbots.conf.dist").write_text("x = 1\n", encoding="utf-8")
        with self.assertRaises(pbharness.HarnessError):
            pbharness.stock_pool_size(self.lay)


class SideModulesTest(Base):
    OFF = "Leeroy.Enable = 0\nLeeroy.HumanGuid = 0\nLeeroy.GuildId = 0\n"

    def test_mod_leeroy_must_be_provably_off(self):
        refused = [
            ({"registered": ["mod_dojo", "mod_leeroy", "mod_playerbots"]}, None, "build registers it, no conf"),
            ({"registered": ["mod_dojo", "mod_playerbots"], "raid_acceptance": True}, None, "raid build, no conf"),
            ({"registered": ["mod_dojo", "mod_playerbots"], "offline_acceptance": True}, None, "offline build, no conf"),
            ({}, None, "an older receipt that lists no modules"),
            ({"registered": ["mod_dojo", "mod_leeroy", "mod_playerbots"]}, self.OFF.replace("Enable = 0", "Enable = 1"),
             "enabled"),
            ({"registered": ["mod_dojo", "mod_leeroy", "mod_playerbots"]}, "Leeroy.HumanGuid = 0\nLeeroy.GuildId = 0\n",
             "Enable left to its default"),
            ({"registered": ["mod_dojo", "mod_playerbots"]}, "Leeroy.Enable = 1\n", "a stray enabling conf"),
        ]
        for receipt, text, why in refused:
            self.configure(receipt)
            self.conf("mod_leeroy.conf", text)
            with self.subTest(why), self.assertRaises(layout.LayoutError):
                pbharness.check_side_modules(self.lay)
        for receipt, text in (({"registered": ["mod_dojo", "mod_playerbots"]}, None),
                              ({"registered": ["mod_dojo", "mod_leeroy", "mod_playerbots"], "raid_acceptance": True},
                               self.OFF)):
            self.configure(receipt)
            self.conf("mod_leeroy.conf", text)
            pbharness.check_side_modules(self.lay)

    def test_an_arena_manifest_is_refused(self):
        self.conf("mod_dojo.conf", 'Dojo.Scenario.Manifest = "F:/dojo/scenarios/x.json"\n')
        with self.assertRaises(layout.LayoutError):
            pbharness.check_side_modules(self.lay)
        self.conf("mod_dojo.conf", 'Dojo.Scenario.Manifest = ""\n')
        pbharness.check_side_modules(self.lay)


def results(*entries):
    return {"results": [dict(name=n, passed=p, failedStep="" if p else "spawn bots", elapsedMs=1, metrics={},
                             notes=[], timeline=[]) for n, p in entries]}


class VerdictTest(unittest.TestCase):
    TOKENS = ["self_test", "bot_smoke", "ready_check"]

    def check(self, exit_code=0, timed_out=False, data="default", problem="", tokens=None):
        if data == "default":
            data = results(("self_test", True), ("bot_smoke", True), ("ready_check", True))
        return pbharness.verdict(exit_code=exit_code, timed_out=timed_out, results=data, results_problem=problem,
                                 tokens=tokens or self.TOKENS)

    def test_every_scenario_passed_and_the_harness_stopped_the_world(self):
        v = self.check()
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["passed"], self.TOKENS)

    def test_benches_and_prefixes_are_covered_by_their_results(self):
        data = results(("bench mc_ragnaros", True), ("mc_lucifron", True), ("mc_magmadar", True))
        self.assertTrue(self.check(data=data, tokens=["mc_ragnaros*3", "mc"])["ok"])
        self.assertTrue(self.check(data=results(("self_test", True)), tokens=["all"])["ok"])

    def test_anything_short_of_that_fails(self):
        cases = {
            "exit code": dict(exit_code=1),
            "fault": dict(exit_code=0xC0000005),
            "no exit": dict(exit_code=None),
            "timeout": dict(timed_out=True, exit_code=1),
            "no results": dict(data=None, problem="the harness wrote no test_results.json"),
            "empty": dict(data={"results": []}),
            "not a list": dict(data={"results": "all passed"}),
            "failed": dict(exit_code=1, data=results(("self_test", True), ("bot_smoke", False), ("ready_check", True))),
            "missing": dict(data=results(("self_test", True), ("bot_smoke", True))),
            "nameless": dict(data={"results": [{"passed": True}]}, tokens=["all"]),
            "truthy": dict(data={"results": [{"name": "self_test", "passed": 1}]}, tokens=["self_test"]),
        }
        for name, kwargs in cases.items():
            with self.subTest(name):
                self.assertFalse(self.check(**kwargs)["ok"])
        self.assertIn("0xc0000005", " ".join(self.check(exit_code=0xC0000005)["problems"]))
        self.assertIn("bot_smoke failed at step 'spawn bots'", " ".join(self.check(**cases["failed"])["problems"]))


class FakeRoot:
    def __init__(self):
        self.sql = []

    def query(self, sql, database=None, timeout=120):
        self.sql.append(sql)
        return []


class FakeProc:
    def __init__(self, code=0, hang=False, immortal=False):
        self.pid = 4242
        self.code, self.hang, self.immortal, self.killed = code, hang, immortal, False

    def wait(self, timeout=None):
        if self.immortal or (self.hang and not self.killed):
            raise subprocess.TimeoutExpired("worldserver", timeout)
        return self.code

    def poll(self):
        return None if self.immortal or (self.hang and not self.killed) else self.code

    def kill(self):
        self.killed = True


class RunTest(Base):
    def setUp(self):
        super().setUp()
        self.lay.bin.mkdir(parents=True)
        (self.lay.bin / "worldserver.exe").write_bytes(b"staged")
        self.lay.configs.mkdir(parents=True)
        (self.lay.configs / "worldserver.conf").write_text("x = 1\n", encoding="utf-8")
        self.root = FakeRoot()
        self.spawned = []
        self.configs_beside_exe = []
        patches = [
            mock.patch.object(world, "running", return_value=False),
            mock.patch.object(world, "preflight_report", return_value=(0, {"ok": True, "checks": []})),
            mock.patch.object(world, "preflight", return_value={"ok": True, "checks": []}),
            mock.patch.object(world.fggame, "watch", return_value=None),
            mock.patch.object(world, "_require_mysql", return_value=None),
            mock.patch.object(world, "_ports_free", return_value=None),
            mock.patch.object(pbharness, "candidate", return_value={"revisions": {"source": "a" * 40}}),
            mock.patch.object(mysql, "Client", return_value=self.root),
            mock.patch.object(mysql, "verify_identity", return_value={}),
            mock.patch.object(mysql, "restrict_to_owner", return_value="owner-only ACL"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def spawn(self, proc, data=None, pid_record=None):
        lay = self.lay

        def fake(args, *, cwd, env, stdout):
            self.spawned.append((args, cwd, env))
            self.configs_beside_exe.append((lay.bin / "configs" / "worldserver.conf").is_file())
            # What the worldserver does: its PID record, its logs, and the harness's results in the working directory.
            lay.run_dir.mkdir(parents=True, exist_ok=True)
            (lay.run_dir / "worldserver.pid").write_text(str(pid_record or proc.pid), encoding="ascii")
            lay.logs.mkdir(parents=True, exist_ok=True)
            (lay.logs / "Server.log").write_text("IntegrationTest: all scenarios finished\n", encoding="utf-8")
            if data is not None:
                (Path(cwd) / "test_results.json").write_text(json.dumps(data), encoding="utf-8")
            stdout.write(b"worldserver output\n")
            return proc
        return fake

    def test_a_passing_run_keeps_its_results_logs_and_exit_code(self):
        stale = self.lay.runtime / "test_results.json"
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text('{"results": []}', encoding="utf-8")
        data = results(("self_test", True), ("bot_smoke", True), ("ready_check", True))
        report = pbharness.run(self.lay, log=lambda *_: None, spawn=self.spawn(FakeProc(0), data))
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["exit_code"], 0)
        out = Path(report["out"])
        self.assertEqual(json.loads((out / "test_results.json").read_text(encoding="utf-8")), data)
        self.assertEqual(report["results_sha256"],
                         hashlib.sha256((out / "test_results.json").read_bytes()).hexdigest())
        self.assertTrue((out / "stale-test_results.json").is_file())
        self.assertTrue(report["stale_results_moved"])
        self.assertFalse(stale.exists())
        self.assertIn("Server.log", report["logs"])
        self.assertFalse((self.lay.run_dir / "worldserver.pid").exists())
        saved = (out / "report.json").read_text(encoding="utf-8")
        self.assertNotIn(PW, saved)
        self.assertEqual(json.loads(saved)["test_env"]["AC_LOGIN_DATABASE_INFO"],
                         "127.0.0.1:13306/dojo/dojo_auth_pbtest")
        args, cwd, env = self.spawned[0]
        self.assertEqual(Path(cwd), self.lay.runtime)
        self.assertEqual(args[1:], ["-c", str(self.lay.configs / "worldserver.conf")])
        # Core #28351 reads module configs beside the exe: the same files as configs/ in the working directory.
        self.assertTrue(self.configs_beside_exe[0])
        self.assertTrue(os.path.samefile(self.lay.bin / "configs" / "worldserver.conf",
                                         self.lay.configs / "worldserver.conf"))
        self.assertTrue(args[0].endswith("worldserver.exe"))
        self.assertEqual(env["AC_PLAYERBOTS_INTEGRATION_TEST_RUN"], "self_test,bot_smoke,ready_check")
        self.assertEqual(env["AC_LEEROY_ENABLE"], "0")
        self.assertFalse(report["kill_on_close"])   # a fake process has no Windows handle
        self.assertEqual(pbharness.check_test_env(self.lay, pbharness.parse_test_env(
            pbharness.test_env_path(self.lay).read_text(encoding="utf-8"))), [])
        self.assertTrue(any("CREATE DATABASE IF NOT EXISTS `dojo_auth_pbtest`" in s for s in self.root.sql))
        self.assertFalse(any("DROP" in s for s in self.root.sql))

    def test_fresh_db_recreates_only_the_harness_schemas(self):
        data = results(("self_test", True))
        report = pbharness.run(self.lay, scenarios=["self_test"], fresh_db=True, log=lambda *_: None,
                               spawn=self.spawn(FakeProc(0), data))
        self.assertTrue(report["ok"], report["problems"])
        drops = [line for s in self.root.sql for line in s.splitlines() if line.startswith("DROP")]
        self.assertEqual(len(drops), 3)
        self.assertTrue(all("_pbtest`" in line for line in drops))

    def test_a_hung_world_is_killed_and_fails(self):
        proc = FakeProc(1, hang=True)
        report = pbharness.run(self.lay, timeout=60, log=lambda *_: None, spawn=self.spawn(proc))
        self.assertTrue(proc.killed)
        self.assertTrue(report["timed_out"])
        self.assertFalse(report["ok"])
        self.assertIn("timeout", " ".join(report["problems"]))
        self.assertIn("the harness wrote no test_results.json", report["problems"])

    def test_a_world_that_outlives_its_kill_still_leaves_a_receipt(self):
        proc = FakeProc(1, immortal=True)
        report = pbharness.run(self.lay, timeout=60, log=lambda *_: None, spawn=self.spawn(proc))
        self.assertTrue(proc.killed)
        self.assertFalse(report["ok"])
        self.assertIn("still running 60 s after it was killed", " ".join(report["problems"]))
        self.assertTrue((Path(report["out"]) / "report.json").is_file())
        self.assertTrue((self.lay.run_dir / "worldserver.pid").is_file())   # kept while the process may live

    def test_a_pid_record_another_world_changed_fails_the_run(self):
        data = results(("self_test", True), ("bot_smoke", True), ("ready_check", True))
        report = pbharness.run(self.lay, log=lambda *_: None, spawn=self.spawn(FakeProc(0), data, pid_record=777))
        self.assertFalse(report["ok"])
        self.assertIn("pid_record_error", report)
        self.assertTrue(any(p.startswith("PID record:") for p in report["problems"]))

    def test_refuses_mod_leeroy_left_on_before_anything_runs(self):
        self.configure({"registered": ["mod_dojo", "mod_leeroy", "mod_playerbots"], "raid_acceptance": True})
        with self.assertRaises(layout.LayoutError):
            pbharness.run(self.lay, log=lambda *_: None, spawn=self.spawn(FakeProc(0)))
        self.assertEqual(self.spawned, [])
        self.assertEqual(self.root.sql, [])

    def test_prepare_only_refuses_mod_leeroy_left_on_too(self):
        """--prepare-only refuses what a run refuses, before any SQL or test_env write."""
        self.configure({"registered": ["mod_dojo", "mod_leeroy", "mod_playerbots"], "raid_acceptance": True})
        with self.assertRaises(layout.LayoutError):
            pbharness.prepare_checked(self.lay, log=lambda *_: None)
        self.assertEqual(self.root.sql, [])
        self.assertFalse(pbharness.test_env_path(self.lay).exists())
        self.conf("mod_leeroy.conf", SideModulesTest.OFF)
        pbharness.prepare_checked(self.lay, log=lambda *_: None)
        self.assertTrue(pbharness.test_env_path(self.lay).is_file())

    def test_a_stale_test_env_alone_is_rewritten_not_fatal(self):
        stale = pbharness.test_env_path(self.lay)
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text("AC_LOGIN_DATABASE_INFO=127.0.0.1;13307;dojo;old;dojo_auth_pbtest\n", encoding="utf-8")
        failing = {"ok": False, "checks": [{"status": "FAIL", "check": "harness test_env", "detail": "old port"}]}
        data = results(("self_test", True), ("bot_smoke", True), ("ready_check", True))
        with mock.patch.object(world, "preflight_report", return_value=(1, failing)):
            report = pbharness.run(self.lay, log=lambda *_: None, spawn=self.spawn(FakeProc(0), data))
        self.assertTrue(report["ok"], report["problems"])
        world.preflight.assert_called_once()   # the strict preflight, after the rewrite
        self.assertEqual(pbharness.check_test_env(self.lay, pbharness.parse_test_env(stale.read_text())), [])
        other = {"ok": False, "checks": [*failing["checks"], {"status": "FAIL", "check": "port world", "detail": "x"}]}
        with mock.patch.object(world, "preflight_report", return_value=(1, other)), \
                self.assertRaises(world.WorldError):
            pbharness.run(self.lay, log=lambda *_: None, spawn=self.spawn(FakeProc(0), data))
        stale.unlink()
        with mock.patch.object(world, "preflight_report", return_value=(1, failing)), \
                self.assertRaises(world.WorldError):
            pbharness.prepare_checked(self.lay, log=lambda *_: None)

    def test_a_failed_scenario_fails_the_run(self):
        data = results(("self_test", True), ("bot_smoke", False), ("ready_check", True))
        report = pbharness.run(self.lay, log=lambda *_: None, spawn=self.spawn(FakeProc(1), data))
        self.assertFalse(report["ok"])
        self.assertEqual(report["failed"], ["bot_smoke"])

    def test_refuses_a_running_dojo_world_before_anything(self):
        with mock.patch.object(world, "running", return_value=True):
            with self.assertRaises(world.WorldError):
                pbharness.run(self.lay, log=lambda *_: None, spawn=self.spawn(FakeProc(0)))
            with self.assertRaises(pbharness.HarnessError):
                pbharness.prepare(self.lay, log=lambda *_: None)
        self.assertEqual(self.spawned, [])
        self.assertEqual(self.root.sql, [])

    def test_bad_requests_are_refused_before_the_preflight(self):
        for kwargs in (dict(scenarios=["a;b"]), dict(timeout=10)):
            with self.subTest(kwargs=kwargs), self.assertRaises(pbharness.HarnessError):
                pbharness.run(self.lay, log=lambda *_: None, spawn=self.spawn(FakeProc(0)), **kwargs)
        world.preflight_report.assert_not_called()


@unittest.skipUnless(os.name == "nt", "Windows job objects")
class KillOnCloseTest(unittest.TestCase):
    def test_closing_the_job_kills_the_world(self):
        """If the tool dies its job handle closes, and Windows ends the process with it."""
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        job = pbharness.KillOnClose()
        try:
            self.assertTrue(job.assign(child))
            self.assertIsNone(child.poll())
            job.close()
            self.assertIsNotNone(child.wait(timeout=15))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=15)

    def test_nothing_to_assign_is_reported_not_raised(self):
        self.assertFalse(pbharness.KillOnClose().assign(FakeProc()))


class CandidateTest(unittest.TestCase):
    def test_only_a_verified_harness_build_of_clean_sources_is_measured(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "modules").mkdir()
            for name in ("worldserver.conf", "modules/playerbots.conf", "layout.json"):
                (root / name).write_text("fixture")
            (root / "worldserver.exe").write_bytes(b"fixture binary")
            revs = dict.fromkeys(("source", "core", "playerbots"), "a" * 40)
            configured = dict(variant="training", integration_tests=True, clean_revisions=revs)
            linked = dict(exit_code=0, problems=[], clean_revisions=revs, integration_tests=True,
                          verified={"modules.lib AddPlayerbotsIntegrationTestScripts": True},
                          artifacts={"worldserver.exe": {"sha256": hashlib.sha256(b"fixture binary").hexdigest()}})
            lay = SimpleNamespace(roots=dict.fromkeys((*revs, "build"), str(root)), bin=root, build_bin=root,
                                  configs=root, path=root / "layout.json")
            dirty = {"value": ""}

            def git(argv, **kwargs):
                return dirty["value"] if "status" in argv else "a" * 40
            breaks = {
                "not built in": lambda c, l: c.update(integration_tests=False),
                "configure revisions": lambda c, l: c.pop("clean_revisions"),
                "link revisions": lambda c, l: l.update(clean_revisions={}),
                "link failed": lambda c, l: l.update(exit_code=1),
                "link unverified": lambda c, l: l.update(verified={}),
                "link without harness": lambda c, l: l.update(integration_tests=False),
                "stale stage": lambda c, l: l.update(artifacts={"worldserver.exe": {"sha256": "0" * 64}}),
            }
            with mock.patch("leeroy_dojo.realm.pbharness.subprocess.check_output", side_effect=git):
                for name, breaker in [(None, None), *breaks.items()]:
                    c, l = copy.deepcopy(configured), copy.deepcopy(linked)
                    if breaker:
                        breaker(c, l)
                    (root / "dojo-configure.json").write_text(json.dumps(c))
                    (root / "dojo-build.json").write_text(json.dumps(l))
                    with self.subTest(name):
                        if breaker:
                            with self.assertRaises(layout.LayoutError):
                                pbharness.candidate(lay)
                        else:
                            self.assertEqual(pbharness.candidate(lay)["revisions"], revs)
                (root / "dojo-configure.json").write_text(json.dumps(configured))
                (root / "dojo-build.json").write_text(json.dumps(linked))
                dirty["value"] = " M src/file.cpp"
                with self.assertRaises(layout.LayoutError):
                    pbharness.candidate(lay)


class CliTest(Base):
    def test_prepare_only_runs_the_preflight_first(self):
        path = self.s.write()
        calls = []
        report = (0, {"ok": True, "checks": []})
        with mock.patch.object(world, "preflight_report", side_effect=lambda lay: calls.append("preflight") or report), \
                mock.patch.object(pbharness, "prepare",
                                  side_effect=lambda lay, fresh, log: calls.append(("prepare", fresh))):
            code = main(["realm", "--layout", str(path), "pb-acceptance", "--prepare-only", "--fresh-db"])
        self.assertEqual(code, 0)
        self.assertEqual(calls, ["preflight", ("prepare", True)])

    def test_a_refused_request_exits_1(self):
        path = self.s.write()
        with mock.patch.object(pbharness, "run", side_effect=pbharness.HarnessError("no scenarios requested")):
            self.assertEqual(main(["realm", "--layout", str(path), "pb-acceptance"]), 1)


if __name__ == "__main__":
    unittest.main()
