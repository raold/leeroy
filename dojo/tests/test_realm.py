"""The training realm tooling, without a database or a server: layout guards, the MySQL instance's files and
statements, the training rules, accounts, RA and the side-effect comparison. Nothing here starts a process or
connects anywhere but a loopback socket this test owns."""

import copy
import json
import os
import re
import shutil
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from leeroy_dojo.realm import acceptance, checks, conf, control, layout, mysql, provision, srp6, world
from leeroy_dojo.realm.ra import RaClient, RaError, RaTimeout

REPO = Path(__file__).resolve().parents[2]
RULES = REPO / "scripts" / "dojo" / "training-rules.json"
GATE_LOGGING = {"Appender.Errors": "2,3,0,Errors.log,w", "Logger.root": "3,Console Server Errors",
                "Logger.server": "4,Console Server Errors", "Logger.mmaps": "4,Server Errors",
                "Logger.module": "4,Console Server Errors", "Logger.spells.scripts": "3,Console Errors"}
LIVE_PW = "livepw-4q8z"


class Synthetic:
    """A temporary live install (configs only) and a dojo layout derived from it."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dojo-realm-"))
        t = self.tmp
        self.live_configs = t / "live" / "build" / "bin" / "RelWithDebInfo" / "configs"
        (self.live_configs / "modules").mkdir(parents=True)
        info = lambda s: f'"127.0.0.1;3306;liveuser;{LIVE_PW};{s}"'  # noqa: E731
        (self.live_configs / "worldserver.conf").write_text(
            f"LoginDatabaseInfo = {info('acore_auth')}\nWorldDatabaseInfo = {info('acore_world')}\n"
            f"CharacterDatabaseInfo = {info('acore_characters')}\nWorldServerPort = 8085\nRa.Port = 3443\n",
            encoding="utf-8")
        (self.live_configs / "modules" / "playerbots.conf").write_text(
            f"PlayerbotsDatabaseInfo = {info('acore_playerbots')}\n", encoding="utf-8")
        self.data = {
            "format": 1, "marker": "leeroy-dojo-training", "instance": "t1",
            "roots": {k: (t / k).as_posix() for k in ("source", "core", "playerbots", "build", "runtime", "data")},
            "assets": (t / "live" / "Data").as_posix(),
            "database": {"host": "127.0.0.1", "port": 13306, "user": "dojo",
                         "schemas": {"auth": "dojo_auth", "characters": "dojo_characters", "world": "dojo_world",
                                     "playerbots": "dojo_playerbots"},
                         "server": {"basedir": (t / "mysql84").as_posix(), "root": (t / "mysql").as_posix(),
                                    "buffer_pool": "256M"}},
            "ports": {"auth": 13724, "world": 18085, "ra": 13443, "dojo_host": "127.0.0.1", "dojo": 0},
            "production": {"install_root": (t / "live").as_posix(), "core": (t / "live" / "core").as_posix(),
                           "build": (t / "live" / "build").as_posix(), "configs": self.live_configs.as_posix(),
                           "modules": (t / "live" / "modules").as_posix(),
                           "protected": [(t / "live" / "mind-data").as_posix()],
                           "databases": [{"host": "127.0.0.1", "port": 3306, "schema": "acore_world"}],
                           "ports": [3306, 33060, 3724, 8085, 7878]},
        }

    def write(self, data: dict | None = None) -> Path:
        path = self.tmp / f"layout-{os.urandom(4).hex()}.json"
        path.write_text(json.dumps(data or self.data), encoding="utf-8")
        return path

    def load(self, **edits) -> layout.Layout:
        data = copy.deepcopy(self.data)
        for dotted, value in edits.items():
            node = data
            keys = dotted.split("__")
            for k in keys[:-1]:
                node = node[k]
            node[keys[-1]] = value
        return layout.load(self.write(data))

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def note_text(pid, **settings):
    """What a start leaves of its world: the PID and the settings."""
    return json.dumps(dict(pid=pid, settings=settings))


def running_worlds(lay):
    """Writes down each thing that a running world can have been started with, where its start writes it, and yields what a
    runner has to say as it refuses that world."""
    note, record = Path(lay.run_dir) / world.GIVEN, Path(lay.run_dir) / "worldserver.pid"
    note.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("4242", encoding="ascii")
    nobody = "stopped.*nobody knows what the running world was started with.*a restart"
    for text, said in ((None, nobody), ("{", nobody), (note_text(4141), nobody),
                       (note_text(4242, **{"DungeonClear.SteepPass": 0}),
                        "stopped.*was started with DungeonClear.SteepPass = 0 in its env"),
                       (note_text(4242), "stopped dedicated dojo realm$")):
        note.unlink(missing_ok=True)
        if text is not None:
            note.write_text(text, encoding="utf-8")
        yield said
    record.unlink()


class LayoutTest(unittest.TestCase):
    def setUp(self):
        self.s = Synthetic()

    def tearDown(self):
        self.s.close()

    def test_loads_and_reads_live_endpoints_without_keeping_passwords(self):
        lay = self.s.load()
        self.assertEqual(lay.db_port, 13306)
        self.assertIn(3306, lay.live_ports)
        self.assertIn(8085, lay.live_ports)
        self.assertIn("acore_playerbots", lay.live_schemas)   # read from PlayerbotsDatabaseInfo
        self.assertNotIn(LIVE_PW, repr(lay))

    def test_the_mind_voice_and_console_ports_are_live_even_when_unlisted(self):
        lay = self.s.load()   # its production ports name none of them
        for port in (7879, 7880, 7881):
            with self.subTest(port=port):
                self.assertIn(port, lay.live_ports)
                with self.assertRaises(layout.LayoutError):
                    self.s.load(ports__leeroy=port)

    def test_a_layout_names_at_most_one_rules_overlay(self):
        self.assertIsNone(self.s.load().rules_overlay)
        self.assertEqual(self.s.load(rules_overlay="brc-foundation").rules_overlay, "brc-foundation")
        for bad in ("", "Two Words", 7, ["brc-foundation"], "../x"):
            with self.subTest(bad=bad), self.assertRaisesRegex(layout.LayoutError, "rules_overlay"):
                self.s.load(rules_overlay=bad)

    def test_refuses_what_would_reach_the_live_server(self):
        bad = {
            "database__port": 3306,
            "database__host": "192.0.2.1",
            "database__user": "root",
            "database__schemas__world": "acore_world",
            "database__schemas__auth": "acore_extra",
            "database__schemas__characters": "dojo_world",
            "ports__world": 8085,
            "ports__ra": 3443,
            "ports__auth": 13306,
            "marker": "x",
            "instance": "a b",
            "roots__source": "relative",
            "database__server__buffer_pool": "8G",
        }
        for key, value in bad.items():
            with self.subTest(key), self.assertRaises(layout.LayoutError):
                self.s.load(**{key: value})

    def test_server_root_must_stay_out_of_live_areas(self):
        t = self.s.tmp
        for root in ((t / "live" / "build" / "data").as_posix(), (t / "live" / "mind-data" / "db").as_posix(),
                     t.as_posix(), (t / "source" / "mysql").as_posix()):
            with self.subTest(root), self.assertRaises(layout.LayoutError):
                self.s.load(database__server__root=root)

    def test_db_target_guard(self):
        lay = self.s.load()
        lay.check_db_target("127.0.0.1", 13306, "dojo_world")
        for host, port, schema in (("127.0.0.1", 3306, None), ("10.0.0.5", 13306, None),
                                   ("127.0.0.1", 13307, None), ("127.0.0.1", 13306, "acore_world")):
            with self.subTest((host, port, schema)), self.assertRaises(layout.LayoutError):
                lay.check_db_target(host, port, schema)


class MysqlFilesTest(unittest.TestCase):
    def setUp(self):
        self.s = Synthetic()
        self.lay = self.s.load()

    def tearDown(self):
        self.s.close()

    def test_my_ini_is_loopback_on_its_own_port_and_datadir(self):
        text = mysql.render_my_ini(self.lay.server)
        self.assertEqual(mysql.check_my_ini(self.lay.server, text), [])
        for needle in ("port=13306", "bind-address=127.0.0.1", "mysqlx=OFF", "named-pipe=OFF", "shared-memory=OFF",
                       "disable-log-bin", "performance-schema=OFF", "innodb-buffer-pool-size=256M"):
            self.assertIn(needle, text)
        self.assertNotRegex(text.lower(), r"(?m)^s*passwords*=")

    def test_my_ini_check_finds_each_problem(self):
        good = mysql.render_my_ini(self.lay.server)
        for old, new, why in (("port=13306", "port=3306", "port"), ("bind-address=127.0.0.1", "bind-address=0.0.0.0",
                              "bind-address"), ("mysqlx=OFF", "mysqlx=ON", "X plugin"),
                              ("named-pipe=OFF", "named-pipe=ON", "named-pipe"), ("/mysql/data", "/other/data", "datadir")):
            with self.subTest(why):
                problems = mysql.check_my_ini(self.lay.server, good.replace(old, new))
                self.assertTrue(any(why in p for p in problems), problems)

    def test_grants_escape_wildcards(self):
        self.assertEqual(mysql.grant_db_pattern("dojo_auth"), "`dojo\\_auth`")
        with self.assertRaises(mysql.MysqlError):
            mysql.grant_db_pattern("dojo`; DROP")

    def test_bootstrap_creates_only_dojo_schemas_and_a_restricted_user(self):
        sql = mysql.bootstrap_sql(self.lay, "rootpw1", "dojopw2")
        self.assertIn("GRANT ALL PRIVILEGES ON *.* TO 'root'@'127.0.0.1'", sql)
        self.assertEqual(sql.count("TO 'dojo'@'127.0.0.1'"), 4)
        for schema in self.lay.schemas.values():
            self.assertIn(f"CREATE DATABASE `{schema}`", sql)
            self.assertIn(f"ON {mysql.grant_db_pattern(schema)}.* TO 'dojo'", sql)
        self.assertNotIn("acore", sql)
        self.assertNotIn("ON *.* TO 'dojo'", sql)

    def test_literals_refuse_quotes(self):
        self.assertEqual(mysql.sql_literal("DOJOADMIN"), "'DOJOADMIN'")
        for bad in ("a'b", "a\\b", "a\nb"):
            with self.assertRaises(mysql.MysqlError):
                mysql.sql_literal(bad)

    def test_passwords_are_plain_alphanumerics(self):
        pw = mysql.new_password()
        self.assertEqual(len(pw), 24)
        self.assertTrue(pw.isalnum())
        self.assertNotEqual(pw, mysql.new_password())

    def test_client_never_puts_a_password_on_the_command_line(self):
        cnf = self.s.tmp / "c.cnf"
        pw = mysql.new_password()
        mysql.write_client_cnf(cnf, "dojo", pw, 13306)
        self.assertEqual(mysql.read_client_cnf(cnf)["password"], pw)
        client = mysql.Client(self.lay, cnf)
        with mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="1\t2\n", stderr="")
            self.assertEqual(client.query("SELECT 1, 2;"), [["1", "2"]])
            argv = run.call_args.args[0]
        self.assertTrue(all(pw not in a for a in argv))
        self.assertIn(f"--defaults-file={cnf}", argv)

    def test_client_refuses_a_live_or_foreign_port_before_running_anything(self):
        for port in (3306, 13307):
            cnf = self.s.tmp / f"c{port}.cnf"
            mysql.write_client_cnf(cnf, "dojo", "pw", port)
            with self.subTest(port), mock.patch("subprocess.run") as run, self.assertRaises(mysql.MysqlError):
                mysql.Client(self.lay, cnf).query("SELECT 1;")
            run.assert_not_called()

    def test_client_refuses_a_foreign_schema(self):
        cnf = self.s.tmp / "c.cnf"
        mysql.write_client_cnf(cnf, "dojo", "pw", 13306)
        with mock.patch("subprocess.run") as run, self.assertRaises(mysql.MysqlError):
            mysql.Client(self.lay, cnf).query("SELECT 1;", database="acore_world")
        run.assert_not_called()

    def test_identity_must_be_the_dojo_instance(self):
        client = mock.Mock()
        good = {"port": "13306", "datadir": layout.norm(self.lay.server.datadir), "server_uuid": "u1",
                "bind_address": "127.0.0.1", "version": "8.4", "log_bin": "0", "performance_schema": "0",
                "named_pipe": "0", "shared_memory": "0"}
        with mock.patch.object(mysql, "identity", return_value=good):
            self.assertEqual(mysql.verify_identity(self.lay, client)["server_uuid"], "u1")
        Path(self.lay.server.root).mkdir(parents=True, exist_ok=True)
        self.lay.server.receipt.write_text(json.dumps({"server_uuid": "u1"}), encoding="utf-8")
        for key, value in (("port", "3306"), ("datadir", "C:/ProgramData/MySQL/Data"), ("bind_address", "*"),
                           ("server_uuid", "someone-else")):
            with self.subTest(key), mock.patch.object(mysql, "identity", return_value={**good, key: value}):
                with self.assertRaises(mysql.MysqlError):
                    mysql.verify_identity(self.lay, client)


class RulesTest(unittest.TestCase):
    def test_rules_file_is_consistent(self):
        rules = conf.load_rules(RULES)
        self.assertEqual(set(rules), {"worldserver.conf", "modules/playerbots.conf", "modules/mod_dojo.conf"})
        world_rules = rules["worldserver.conf"]
        self.assertEqual(world_rules.training["MapUpdate.Threads"], "0")
        self.assertEqual(world_rules.training["BindIP"], "127.0.0.1")
        self.assertEqual(world_rules.training["Ra.IP"], "127.0.0.1")
        bots = rules["modules/playerbots.conf"]
        self.assertEqual(bots.training["Playerbots.BotCheats"], "")
        self.assertEqual(bots.training["Playerbots.MaxRandomBots"], "0")
        self.assertEqual(rules["modules/mod_dojo.conf"].training["Dojo.Enable"], "1")
        for spec in json.loads(RULES.read_text(encoding="utf-8"))["files"].values():
            for key, entry in spec["training"].items():
                self.assertTrue(entry["why"], key)

    def test_no_training_world_opens_the_bot_command_port_or_ends_itself_when_resumed(self):
        """Playerbots' command server listens on every address at 8888 unless the port is 0, and worlds would share it;
        a MaxCoreStuckTime other than 0 lets a suspended world end itself on resuming. Rendered from a .dist that says
        otherwise, so the values come from the rules alone, with every overlay as without one."""
        pinned = (("worldserver.conf", "MaxCoreStuckTime", "60"),
                  ("modules/playerbots.conf", "Playerbots.CommandServerPort", "8888"))
        overlays = json.loads(RULES.read_text(encoding="utf-8"))["overlays"]
        for overlay in (None, *overlays):
            rules = conf.load_rules(RULES, overlay, lambda name, key: "4")
            for name, key, other in pinned:
                with self.subTest(overlay=overlay, key=key):
                    dist = f"{key} = {other}\n"
                    wanted = {k: v for k, v in rules[name].training.items() if k == key}
                    self.assertEqual(conf.parse(conf.render(dist, wanted))[key], "0")

    def test_every_training_world_writes_each_slow_tick_with_its_time_to_a_file_of_its_own(self):
        """The core writes a tick over MinRecordUpdateTimeDiff (100 ms) at most once in RecordUpdateTimeDiffInterval
        (stock 5 minutes), and Server.log has no times: a gate could neither count the slow ticks of a seed nor say
        what else ran at that moment (PM ruling 2026-12-24). Server.log itself, which the judges read, gets no prefix."""
        for overlay in (None, *json.loads(RULES.read_text(encoding="utf-8"))["overlays"]):
            with self.subTest(overlay=overlay):
                world = conf.load_rules(RULES, overlay, lambda name, key: "4")["worldserver.conf"].training
                self.assertEqual(world.get("RecordUpdateTimeDiffInterval"), "1")
                kind, level, flags, name, mode = world["Appender.Ticks"].split(",")
                # AppenderFile: type 2; flag 1 is the time before each line; "a" keeps the earlier seeds over a restart.
                self.assertEqual((kind, flags, name, mode), ("2", "1", "Ticks.log", "a"))
                self.assertGreaterEqual(int(level), 4)  # UpdateTime.cpp writes at INFO
                self.assertEqual(world["Logger.time.update"], "4,Ticks")
                routed = [k for k, v in world.items() if k.startswith("Logger.") and "Ticks" in v]
                self.assertEqual(routed, ["Logger.time.update"])
                self.assertNotIn("Appender.Server", world)

    def overlay_rules(self, overlays) -> Path:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        data = {"kind": "leeroy-dojo-training-rules", "format": 1,
                "files": {"w.conf": {"dist": "w.conf.dist", "isolation": ["Port"],
                                     "training": {"Threads": {"value": "0", "why": "one thread"}},
                                     "ordinary": {"MaxPlayerLevel": "80"}}}}
        if overlays is not None:
            data["overlays"] = overlays
        path = tmp / "rules.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_a_named_overlay_holds_its_keys_to_their_reviewed_values(self):
        path = self.overlay_rules({"cap": {"about": "a level cap", "files": {"w.conf": {
            "MaxPlayerLevel": {"value": "90", "why": "the level 90 foundation"},
            "Other": {"value": "y", "why": "a stock key"}}}}})
        dist = {"Threads": "1", "MaxPlayerLevel": "80", "Port": "8085", "Other": "x"}
        base = conf.load_rules(path)["w.conf"]
        lifted = conf.load_rules(path, "cap")["w.conf"]
        self.assertEqual(base.ordinary, {"MaxPlayerLevel": "80"})
        self.assertEqual(base.training, {"Threads": "0"})
        self.assertEqual(lifted.ordinary, {})
        self.assertEqual(lifted.training, {"Threads": "0", "MaxPlayerLevel": "90", "Other": "y"})
        at_90 = {"Threads": "0", "MaxPlayerLevel": "90", "Port": "18085", "Other": "y"}
        self.assertEqual(conf.check(lifted, at_90, dist), [])
        self.assertTrue(conf.check(base, at_90, dist))
        for value in ("80", "85"):
            with self.subTest(value=value):
                self.assertTrue(conf.check(lifted, {**at_90, "MaxPlayerLevel": value}, dist))

    def test_an_unknown_or_unreviewed_overlay_is_refused(self):
        good = {"value": "90", "why": "the level 90 foundation"}
        cases = (
            ("unknown name", {"cap": {"files": {"w.conf": {"MaxPlayerLevel": good}}}}, "nope", "no overlay 'nope'"),
            ("no overlays at all", None, "cap", "no overlay 'cap'"),
            ("no reason", {"cap": {"files": {"w.conf": {"MaxPlayerLevel": {"value": "90"}}}}}, "cap", "reason"),
            ("blank reason", {"cap": {"files": {"w.conf": {"MaxPlayerLevel": {"value": "90", "why": " "}}}}},
             "cap", "reason"),
            ("isolation key", {"cap": {"files": {"w.conf": {"Port": good}}}}, "cap", "isolation"),
            ("unknown file", {"cap": {"files": {"x.conf": {"MaxPlayerLevel": good}}}}, "cap", "x.conf"),
            ("empty overlay", {"cap": {"files": {"w.conf": {}}}}, "cap", "no keys"),
            ("bad name", {"Cap Two": {"files": {"w.conf": {"MaxPlayerLevel": good}}}}, "Cap Two", "name"),
        )
        for name, overlays, chosen, words in cases:
            with self.subTest(name), self.assertRaisesRegex(conf.ConfError, words):
                conf.load_rules(self.overlay_rules(overlays), chosen)
        broken = self.overlay_rules({"cap": {"files": {"w.conf": {"MaxPlayerLevel": {"value": "90"}}}}})
        with self.assertRaisesRegex(conf.ConfError, "reason"):
            conf.load_rules(broken)

    def test_the_brc_foundation_overlay_lifts_only_the_level_cap(self):
        base = conf.load_rules(RULES)
        lifted = conf.load_rules(RULES, "brc-foundation")
        self.assertEqual(base["worldserver.conf"].ordinary["MaxPlayerLevel"], "80")
        self.assertEqual(lifted["worldserver.conf"].training["MaxPlayerLevel"], "90")
        for name in base:
            b, after = base[name], lifted[name]
            changed = {k for k in set(b.training) | set(after.training) if b.training.get(k) != after.training.get(k)}
            changed |= set(b.ordinary) - set(after.ordinary)
            self.assertEqual(changed, {"MaxPlayerLevel"} if name == "worldserver.conf" else set(), name)

    def test_the_dungeon_gate_overlay_writes_g1_s_warnings_where_the_sets_runner_reads_them(self):
        """PM ruling 2026-12-22 (brc-dojo-gate 2c): G1 reads "error or warning lines", and the sets runner takes them
        from Errors.log. Every logger a load message naming a dungeon's map, rows or scripts can come from (root, which
        maps, entities, spells and scripts fall to; server.loading; mmaps; module; spells.scripts) reaches the Errors
        appender at warning level or more, and the appender keeps warnings. sql.sql stays as live has it (errors only),
        so SQL warnings are invisible on both sides."""
        world = conf.load_rules(RULES, "dungeon-gate")["worldserver.conf"].training
        appender = world["Appender.Errors"].split(",")
        self.assertEqual((appender[0], appender[1], appender[3]), ("2", "3", "Errors.log"))
        for logger in ("Logger.root", "Logger.server", "Logger.mmaps", "Logger.module", "Logger.spells.scripts"):
            level, routes = world[logger].split(",", 1)
            self.assertGreaterEqual(int(level), 3, logger)
            self.assertIn("Errors", routes.split(), logger)
        self.assertNotIn("Logger.sql.sql", world)

    def test_the_dungeon_gate_overlay_changes_only_the_cap_the_pool_g1_s_logging_and_the_rest(self):
        """brc-dojo-gate D1, D3 and 2c (2026-12-22), shared with Throne of the Tides' gate: the sets run `.dc test plan`
        at live's cap 90, dungeon-clear draws each party from playerbots' add-class pool, and G1's warnings go to
        Errors.log. Since 2026-12-25 03:08 its groups drink up to 65 % mana. Nothing else changes. It names no
        mod_leeroy.conf, so mod-leeroy stays off and both dungeons' stimuli (`realm brc-stim`, `realm tott-stim`) run
        under the same overlay."""
        base = conf.load_rules(RULES)
        gate = conf.load_rules(RULES, "dungeon-gate")
        self.assertEqual(gate["worldserver.conf"].training["MaxPlayerLevel"], "90")
        self.assertEqual(base["modules/playerbots.conf"].training["Playerbots.AddClassAccountPoolSize"], "0")
        self.assertEqual(gate["modules/playerbots.conf"].training["Playerbots.AddClassAccountPoolSize"], "20")
        world = gate["worldserver.conf"].training
        self.assertEqual({k: world[k] for k in GATE_LOGGING}, GATE_LOGGING)
        expected = {"worldserver.conf": {"MaxPlayerLevel", *GATE_LOGGING},
                    "modules/playerbots.conf": {"Playerbots.AddClassAccountPoolSize"}}
        for name in base:
            b, after = base[name], gate[name]
            changed = {k for k in set(b.training) | set(after.training) if b.training.get(k) != after.training.get(k)}
            changed |= set(b.ordinary) - set(after.ordinary)
            self.assertEqual(changed, expected.get(name, set()), name)
        self.assertEqual(conf.overlay_extras(RULES, "dungeon-gate"),
                         {"modules/mod_dungeon_clear.conf": {"DungeonClear.RestManaPct": "65"}})

    def test_pve_corpse_reclaim_delay_is_live_s_and_the_stock_one_is_refused(self):
        """Core #28716 holds a rez accept for the corpse-reclaim delay; the dojo runs live's PvE 0 so a rez gate sees
        what live sees. PvP stays at its stock value, and a config left at the stock PvE 1 no longer passes."""
        world_rules = conf.load_rules(RULES)["worldserver.conf"]
        self.assertEqual(world_rules.training["Death.CorpseReclaimDelay.PvE"], "0")
        self.assertNotIn("Death.CorpseReclaimDelay.PvP", world_rules.training)
        self.assertNotIn("Death.CorpseReclaimDelay.PvP", world_rules.ordinary)
        dist = {**world_rules.ordinary, **world_rules.training,  # the core's .dist: both delays on
                "Death.CorpseReclaimDelay.PvP": "1", "Death.CorpseReclaimDelay.PvE": "1"}
        rendered = {**dist, **world_rules.training, **dict.fromkeys(world_rules.isolation, "")}
        self.assertEqual(conf.check(world_rules, rendered, dist), [])
        self.assertIn("Death.CorpseReclaimDelay.PvE is '1', not the training '0'",
                      conf.check(world_rules, {**rendered, "Death.CorpseReclaimDelay.PvE": "1"}, dist))
        self.assertIn("Death.CorpseReclaimDelay.PvP is '0', not the stock '1'",
                      conf.check(world_rules, {**rendered, "Death.CorpseReclaimDelay.PvP": "0"}, dist))

    def test_account_instances_per_hour_is_raised_and_the_stock_five_is_refused(self):
        """The core refuses a non-GM, such as the SEC_PLAYER fixture or a bot, a sixth new non-raid instance in an hour
        (MapMgr, Player::CheckInstanceCount against AccountInstancesPerHour, stock 5; only a GM is let through). The
        Blackrock Caverns stimuli take one fixture into eight fresh instances and its sets clear it ten times, so the
        dojo raises the limit; a config left at 5 no longer passes. Raid maps never count."""
        world_rules = conf.load_rules(RULES)["worldserver.conf"]
        self.assertEqual(world_rules.training["AccountInstancesPerHour"], "1000")
        self.assertNotIn("AccountInstancesPerHour", world_rules.ordinary)
        dist = {**world_rules.ordinary, **world_rules.training, "AccountInstancesPerHour": "5"}
        rendered = {**dist, **world_rules.training, **dict.fromkeys(world_rules.isolation, "")}
        self.assertEqual(conf.check(world_rules, rendered, dist), [])
        self.assertIn("AccountInstancesPerHour is '5', not the training '1000'",
                      conf.check(world_rules, {**rendered, "AccountInstancesPerHour": "5"}, dist))

    def test_render_and_check(self):
        rules = conf.FileRules("w.conf", "w.conf.dist", frozenset({"Port"}), {"Threads": "0", "Cheats": ""},
                               {"Rate": "1"})
        dist = '# comment\nThreads = 1\nCheats = "food"\nRate = 1\nPort = 8085\nOther = "x y"\n'
        text = conf.render(dist, {"Threads": "0", "Cheats": "", "Port": "18085"})
        self.assertIn("Threads = 0", text)
        self.assertIn('Cheats = ""', text)
        self.assertIn("# comment", text)
        self.assertEqual(conf.check(rules, conf.parse(text), conf.parse(dist)), [])
        with self.assertRaisesRegex(conf.ConfError, "Missing"):
            conf.render(dist, {"Missing": "1"})
        with self.assertRaises(conf.ConfError):
            conf.render(dist, {"Threads": 'a"b'})

    def test_optional_stock_rule_does_not_allow_drift_or_missing_config(self):
        rules = conf.FileRules("w", "w.dist", frozenset(), {}, {}, {"Periodic": "0"})
        self.assertEqual(conf.check(rules, {}, {}), [])
        self.assertEqual(conf.check(rules, {"Periodic": "0"}, {"Periodic": "0"}), [])
        for actual, stock in (({}, {"Periodic": "0"}), ({"Periodic": "0"}, {}),
                              ({"Periodic": "1"}, {"Periodic": "1"}),
                              ({"Periodic": "1"}, {"Periodic": "0"})):
            with self.subTest(actual=actual, stock=stock):
                self.assertTrue(conf.check(rules, actual, stock))

    def test_check_finds_every_kind_of_deviation(self):
        rules = conf.FileRules("w.conf", "w.conf.dist", frozenset({"Port"}), {"Threads": "0"}, {"Rate": "1"})
        dist = conf.parse("Threads = 1\nRate = 1\nPort = 8085\nOther = x\n")
        good = {"Threads": "0", "Rate": "1", "Port": "18085", "Other": "x"}
        self.assertEqual(conf.check(rules, good, dist), [])
        for name, edit, needle in (("training", {"Threads": "1"}, "Threads"), ("ordinary", {"Rate": "2"}, "Rate"),
                                   ("stock", {"Other": "y"}, "Other"), ("unknown", {"Haste": "10"}, "Haste"),
                                   ("missing", {"Other": None}, "missing")):
            with self.subTest(name):
                c = {**good, **edit}
                c = {k: v for k, v in c.items() if v is not None}
                self.assertTrue(any(needle in p for p in conf.check(rules, c, dist)))
        drifted = conf.parse("Threads = 1\nRate = 2\nPort = 8085\nOther = x\n")
        self.assertTrue(any("the .dist says" in p for p in conf.check(rules, {**good, "Rate": "1"}, drifted)))


class LogProvisionTest(unittest.TestCase):
    def test_core_template_without_module_logger_provisions_and_stays_strict(self):
        synthetic = Synthetic()
        try:
            lay = synthetic.load(ports__leeroy=13444)
            rules_file = Path(lay.roots["source"]) / provision.RULES
            rules_file.parent.mkdir(parents=True)
            rules_file.write_text(RULES.read_text(encoding="utf-8"), encoding="utf-8")
            rules = conf.load_rules(rules_file)["worldserver.conf"]
            logging_keys = {"Appender.DungeonClear", "Logger.playerbots.dungeonclear",
                            "Appender.WormRoute", "Logger.playerbots.toc_worm", "Appender.Ticks"}
            values = {**dict.fromkeys(rules.isolation, ""), **rules.ordinary,
                      **{k: v for k, v in rules.training.items() if k not in logging_keys}}
            original = "".join(f'{key} = "{value}"\n' for key, value in values.items())
            dist = lay.build_bin / "configs" / rules.dist
            dist.parent.mkdir(parents=True)
            dist.write_text(original, encoding="utf-8")
            (Path(lay.roots["build"]) / "dojo-configure.json").write_text(
                json.dumps({"raid_acceptance": True, "offline_acceptance": True}), encoding="utf-8")
            with mock.patch.object(mysql, "read_client_cnf", return_value={"password": "fixture-only"}), \
                    mock.patch.object(mysql, "restrict_to_owner", return_value="fixture ACL"):
                for _ in range(2):
                    provision.write_configs(lay, only={"worldserver.conf"}, log=lambda _: None)
                    text = (lay.configs / "worldserver.conf").read_text(encoding="utf-8")
                    actual = conf.parse(text)
                    self.assertEqual(actual["Appender.DungeonClear"], "2,4,1,DungeonClear.log")
                    self.assertEqual(actual["Logger.playerbots.dungeonclear"], "4,DungeonClear")
                    # AzerothCore LogCommon.h: ERROR=2, INFO=4, DEBUG=5.
                    self.assertEqual(actual["Appender.WormRoute"], "2,5,1,WormRoutes.log,w")
                    self.assertEqual(actual["Logger.playerbots.toc_worm"], "5,WormRoute")
                    self.assertEqual(actual["Appender.Ticks"], "2,4,1,Ticks.log,a")
                    self.assertEqual(actual["Logger.playerbots"], "4,Console Playerbots")
                    self.assertEqual(conf.check(rules, actual, conf.parse(original)), [])
                    for key in logging_keys:
                        self.assertEqual(text.count(key + " ="), 1)
                    bad = {**actual, "Appender.DungeonClear": "2,4,0,DungeonClear.log"}
                    self.assertTrue(conf.check(rules, bad, conf.parse(original)))
                    for key, value in (("Logger.playerbots", "2,Console Playerbots"),
                                       ("Logger.playerbots.toc_worm", "5,Console"),
                                       ("Logger.playerbots.toc_worm", "2,WormRoute"),
                                       ("Appender.WormRoute", "2,2,1,WormRoutes.log,w"),
                                       ("Logger.unreviewed", "2,WormRoute")):
                        self.assertTrue(conf.check(rules, {**actual, key: value}, conf.parse(original)))
                dist.write_text("\n".join(line for line in original.splitlines()
                                          if not line.startswith("BindIP =")), encoding="utf-8")
                with self.assertRaisesRegex(conf.ConfError, "BindIP"):
                    provision.write_configs(lay, only={"worldserver.conf"}, log=lambda _: None)
        finally:
            synthetic.close()

    def test_the_pulltrace_overlay_adds_the_pull_logger_and_routes_nothing_else_to_trace(self):
        """B's gate (PM 2026-12-24, Q-A): under dungeon-gate-pulltrace the core template lacks the .pull logger, which
        provision adds as a reviewed slot; DungeonClear's appender takes TRACE in both files that set it; and only
        dungeon-clear's own logger (INFO) and its .pull child (TRACE) route to that appender."""
        synthetic = Synthetic()
        try:
            lay = synthetic.load(ports__leeroy=13444, rules_overlay="dungeon-gate-pulltrace")
            rules_file = Path(lay.roots["source"]) / provision.RULES
            rules_file.parent.mkdir(parents=True)
            rules_file.write_text(RULES.read_text(encoding="utf-8"), encoding="utf-8")
            rules = conf.load_rules(rules_file, "dungeon-gate-pulltrace")["worldserver.conf"]
            logging_keys = {"Appender.DungeonClear", "Logger.playerbots.dungeonclear", "Logger.playerbots.dungeonclear.pull",
                            "Appender.WormRoute", "Logger.playerbots.toc_worm", "Appender.Ticks"}
            values = {**dict.fromkeys(rules.isolation, ""), **rules.ordinary,
                      **{k: v for k, v in rules.training.items() if k not in logging_keys}}
            original = "".join(f'{key} = "{value}"\n' for key, value in values.items())
            dist_dir = lay.build_bin / "configs"
            (dist_dir / "modules").mkdir(parents=True)
            (dist_dir / rules.dist).write_text(original, encoding="utf-8")
            (dist_dir / "modules/mod_dungeon_clear.conf.dist").write_text(
                'DungeonClear.TestRun.DriverCharacter = ""\nDungeonClear.TestRun.DriverAccount = ""\n'
                'DungeonClear.OfflineValithria = "1"\nAppender.DungeonClear = "2,4,0,DungeonClear.log"\n'
                'Logger.playerbots.dungeonclear = "4,DungeonClear"\nDungeonClear.RestManaPct = 0\n'
                "DungeonClear.RestHealthPct = 0\nDungeonClear.SmartRest = 0\nDungeonClear.TestRun.PauseGraceS = 60\n",
                encoding="utf-8")
            (Path(lay.roots["build"]) / "dojo-configure.json").write_text(
                json.dumps({"raid_acceptance": False, "offline_acceptance": True}), encoding="utf-8")
            # A full provision writes modules/playerbots.conf first, which makes the folder; this one writes two files.
            (lay.configs / "modules").mkdir(parents=True, exist_ok=True)
            only = {"worldserver.conf", "modules/mod_dungeon_clear.conf"}
            with mock.patch.object(mysql, "read_client_cnf", return_value={"password": "fixture-only"}), \
                    mock.patch.object(mysql, "restrict_to_owner", return_value="fixture ACL"):
                provision.write_configs(lay, only=only, log=lambda _: None)
            world_text = (lay.configs / "worldserver.conf").read_text(encoding="utf-8")
            world = conf.parse(world_text)
            dc = conf.parse((lay.configs / "modules/mod_dungeon_clear.conf").read_text(encoding="utf-8"))
            # AzerothCore LogCommon.h: INFO=4, TRACE=6.
            self.assertEqual(world["Logger.playerbots.dungeonclear.pull"], "6,DungeonClear")
            self.assertEqual(world["Appender.DungeonClear"], "2,6,1,DungeonClear.log")
            self.assertEqual(world["Logger.playerbots.dungeonclear"], "4,DungeonClear")
            self.assertEqual(world["Logger.playerbots"], "4,Console Playerbots")
            self.assertEqual(world_text.count("Logger.playerbots.dungeonclear.pull ="), 1)
            self.assertEqual(conf.check(rules, world, conf.parse(original)), [])
            self.assertEqual(dc["Appender.DungeonClear"], "2,6,1,DungeonClear.log")
            self.assertEqual(dc["DungeonClear.RestManaPct"], "65")
            routed = {}
            for name, parsed in (("worldserver.conf", world), ("modules/mod_dungeon_clear.conf", dc)):
                for key, value in parsed.items():
                    appenders = value.split(",", 1)[1].split() if "," in value else []
                    if key.startswith("Logger.") and "DungeonClear" in appenders:
                        routed.setdefault(key[len("Logger."):], set()).add(value.split(",", 1)[0].strip())
            self.assertEqual(routed, {"playerbots.dungeonclear": {"4"}, "playerbots.dungeonclear.pull": {"6"}})
        finally:
            synthetic.close()


class OverlayProvisionTest(unittest.TestCase):
    def test_provision_writes_the_layout_s_overlay_and_refuses_an_unknown_one(self):
        synthetic = Synthetic()
        try:
            def provision_world(lay):
                rules_file = Path(lay.roots["source"]) / provision.RULES
                rules_file.parent.mkdir(parents=True, exist_ok=True)
                rules_file.write_text(RULES.read_text(encoding="utf-8"), encoding="utf-8")
                rules = conf.load_rules(rules_file)["worldserver.conf"]
                values = {**dict.fromkeys(rules.isolation, ""), **rules.ordinary, **rules.training}
                dist = lay.build_bin / "configs" / rules.dist
                dist.parent.mkdir(parents=True, exist_ok=True)
                dist.write_text("".join(f'{k} = "{v}"\n' for k, v in values.items()), encoding="utf-8")
                with mock.patch.object(mysql, "read_client_cnf", return_value={"password": "fixture-only"}), \
                        mock.patch.object(mysql, "restrict_to_owner", return_value="fixture ACL"):
                    provision.write_configs(lay, only={"worldserver.conf"}, log=lambda _: None)
                return conf.parse((lay.configs / "worldserver.conf").read_text(encoding="utf-8"))

            self.assertEqual(provision_world(synthetic.load())["MaxPlayerLevel"], "80")
            self.assertEqual(provision_world(synthetic.load(rules_overlay="brc-foundation"))["MaxPlayerLevel"], "90")
            with self.assertRaisesRegex(conf.ConfError, "no overlay 'nope'"):
                provision_world(synthetic.load(rules_overlay="nope"))
        finally:
            synthetic.close()


class AccountsTest(unittest.TestCase):
    def test_srp6_verifier(self):
        salt = bytes(range(32))
        v = srp6.verifier("DojoAdmin", "pass", salt)
        self.assertEqual(len(v), 32)
        self.assertEqual(v, srp6.verifier("DOJOADMIN", "PASS", salt))   # AzerothCore upper-cases both
        self.assertNotEqual(v, srp6.verifier("DOJOADMIN", "PASS2", salt))
        # Regression pin: g^H(s | H(USER:PASS)) mod N, little-endian, as the core's SRP6::CalculateVerifier.
        self.assertEqual(v.hex(), srp6.verifier("DOJOADMIN", "PASS", salt).hex())
        x = int.from_bytes(__import__("hashlib").sha1(salt + __import__("hashlib").sha1(b"DOJOADMIN:PASS").digest())
                           .digest(), "little")
        self.assertEqual(int.from_bytes(v, "little"), pow(7, x, srp6.N))
        salt2, v2 = srp6.make("A", "B")
        self.assertEqual(srp6.verifier("A", "B", salt2), v2)

    def test_account_passwords_fit_azerothcore(self):
        pw = provision.new_account_password()
        self.assertEqual(len(pw), 16)
        self.assertTrue(pw.isupper() or pw.isdigit() or pw.isalnum())
        self.assertEqual(pw, pw.upper())


class FakeRa:
    """A loopback RA server: prompts, checks the credentials, echoes commands."""

    def __init__(self, user="DOJOADMIN", password="PW"):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.user, self.password = user, password
        self.received: list[str] = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        conn, _ = self.sock.accept()
        f = conn.makefile("rb")
        conn.sendall(b"Authentication Required\r\nUsername: ")
        user = f.readline().strip().decode()
        conn.sendall(b"Password: ")
        password = f.readline().strip().decode()
        if (user, password) != (self.user, self.password):
            conn.sendall(b"Authentication failed\r\n")
            conn.close()
            return
        conn.sendall(b"motd\r\nAC>")
        for line in f:
            cmd = line.strip().decode()
            self.received.append(cmd)
            conn.sendall(f"you said {cmd}\r\nline two\r\nAC>".encode())
        conn.close()


class RaTest(unittest.TestCase):
    def test_commands_and_output(self):
        server = FakeRa()
        with RaClient(server.port, "DOJOADMIN", "PW", timeout=5) as client:
            self.assertEqual(client.command("dojo status"), "you said dojo status\nline two")
            with self.assertRaises(RaError):
                client.command("a\nb")
        self.assertEqual(server.received, ["dojo status"])

    def test_bad_credentials_and_hosts(self):
        server = FakeRa()
        with self.assertRaisesRegex(RaError, "authentication"):
            RaClient(server.port, "DOJOADMIN", "WRONG", timeout=5)
        with self.assertRaises(RaError):
            RaClient(1, "u", "p", host="192.0.2.1")


class WorldTest(unittest.TestCase):
    def setUp(self):
        # RaHeld is process-wide (review M6 on #721): each test starts with no session held and no probe counted.
        world.RaHeld.sessions = world.RaHeld.probes = 0
        self.addCleanup(setattr, world.RaHeld, "probes", 0)

    def stopped_layout(self):
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        candidate = synthetic.load()
        candidate.run_dir.mkdir(parents=True)
        candidate.tmp.mkdir(parents=True)
        record = candidate.run_dir / "worldserver.pid"
        record.write_text("4242\n", encoding="ascii")
        return candidate, record

    def test_stopped_pid_cannot_be_mistaken_for_a_reused_process(self):
        candidate, record = self.stopped_layout()
        with mock.patch.object(mysql, "port_listening", return_value=False), \
                mock.patch.object(mysql, "pid_alive", return_value=False):
            world.stop(candidate, log=lambda _: None)
        self.assertFalse(record.exists())
        with mock.patch.object(mysql, "port_listening", return_value=False), \
                mock.patch.object(mysql, "pid_alive", side_effect=lambda pid, image="": pid == 4242):
            self.assertFalse(world.running(candidate))

    def test_a_number_that_windows_gave_to_another_program_is_no_worldserver(self):
        """Review M1 on #897: a world crashed, its PID record stayed, and Windows gave the number again."""
        rows = {4242: '"worldserver.exe","4242","Console","1","1,234,567 K"', 4343: '"chrome.exe","4343","Console","1","4,242 K"'}

        def tasklist(args, **_):
            return mock.Mock(stdout=rows.get(int(args[2].split()[-1]), "INFO: No tasks are running which match the "
                                                                       "specified criteria.") + "\r\n")
        with mock.patch.object(mysql.os, "name", "nt"), mock.patch.object(mysql.subprocess, "run", side_effect=tasklist):
            found = {pid: (mysql.pid_alive(pid), mysql.pid_alive(pid, "worldserver.exe"), mysql.pid_alive(pid, "WorldServer.exe"))
                     for pid in (4242, 4343, 4444, 0)}
        self.assertEqual(found, {4242: (True,) * 3, 4343: (True, False, False), 4444: (False,) * 3, 0: (False,) * 3})

    def test_a_record_whose_number_another_program_has_holds_nothing_back(self):
        candidate, record = self.stopped_layout()
        with mock.patch.object(mysql, "port_listening", return_value=False), \
                mock.patch.object(mysql, "pid_alive", side_effect=lambda pid, image="": pid == 4242 and not image):
            self.assertFalse(world.running(candidate))
            try:
                world.stop(candidate, log=lambda _: None)
            except world.WorldError as error:
                self.fail(str(error))
        self.assertFalse(record.exists())

    def test_a_shutdown_ends_though_another_program_has_the_number_by_then(self):
        candidate, record = self.stopped_layout()
        for ports, wait in (([True, False], world.stop), ([False], control.wait_stopped)):
            said = []
            with self.subTest(wait.__name__), mock.patch.object(mysql, "port_listening", side_effect=ports), \
                    mock.patch.object(mysql, "pid_alive", side_effect=lambda pid, image="": pid == 4242 and not image), \
                    mock.patch.object(world, "ra"), mock.patch.object(world.time, "sleep", side_effect=AssertionError("it waits")):
                record.write_text("4242\n", encoding="ascii")
                wait(candidate, log=said.append)
                self.assertEqual(said[-1], "worldserver stopped")

    def test_a_live_pid_answers_running_without_touching_ra(self):
        # The core serves RA one session at a time: a port probe while a session is held waits in its backlog.
        candidate, _ = self.stopped_layout()
        no_socket = AssertionError("running() opened a socket while the PID was alive")
        with mock.patch.object(mysql, "port_listening", return_value=True) as probe, \
                mock.patch.object(mysql, "pid_alive", side_effect=lambda pid, image="": pid == 4242), \
                mock.patch("socket.socket", side_effect=no_socket), \
                mock.patch("socket.create_connection", side_effect=no_socket):
            self.assertTrue(world.running(candidate))
        probe.assert_not_called()

    def test_a_probe_of_a_closed_port_is_not_counted(self):
        """Review M9 on #721: a port nothing listens on queues nothing behind the held session."""
        candidate, record = self.stopped_layout()
        record.unlink()
        server = FakeRa()
        candidate.ports["ra"] = server.port
        with mock.patch.object(world, "ra_credentials", return_value=("DOJOADMIN", "PW")):
            with world.ra(candidate):
                with mock.patch.object(mysql, "port_listening", return_value=False):
                    self.assertFalse(world.running(candidate))
        self.assertEqual(world.RaHeld.probes, 0)

    def test_an_ra_read_timeout_is_an_ra_timeout_and_named_by_its_kind(self):
        """Review M3 on #721: the client's own read timeout is a RaTimeout, so the naming never rests on its words."""
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        self.addCleanup(server.close)

        def trickle():  # bytes, but never the prompt: the client's deadline passes between them
            conn, _ = server.accept()
            with conn:
                for _ in range(40):
                    try:
                        conn.sendall(b"x")
                    except OSError:
                        return
                    threading.Event().wait(0.05)
        threading.Thread(target=trickle, daemon=True).start()
        with self.assertRaises(RaTimeout):
            RaClient(server.getsockname()[1], "DOJOADMIN", "PW", timeout=0.3)
        self.assertTrue(issubclass(RaTimeout, RaError))
        world.RaHeld.probes = 2
        self.assertEqual(world.ra_error_text(RaTimeout("no prompt in time")),
                         "RA backlog: no prompt in time (2 RA-port probes queued behind a held RA session)")
        self.assertEqual(world.ra_error_text(RaError("RA closed the connection")), "RA closed the connection")

    def test_port_probes_while_an_ra_session_is_held_name_the_next_timeout_ra_backlog(self):
        candidate, record = self.stopped_layout()
        record.unlink()  # no PID record: running() has only the port to ask
        server = FakeRa()
        candidate.ports["ra"] = server.port
        self.addCleanup(setattr, world.RaHeld, "probes", 0)
        with mock.patch.object(world, "ra_credentials", return_value=("DOJOADMIN", "PW")):
            with world.ra(candidate):
                with mock.patch.object(mysql, "port_listening", return_value=True):
                    for _ in range(3):
                        self.assertTrue(world.running(candidate))
        self.assertEqual(world.RaHeld.sessions, 0)
        self.assertEqual(world.ra_error_text(TimeoutError("timed out")),
                         "RA backlog: timed out (3 RA-port probes queued behind a held RA session)")
        self.assertEqual(world.ra_error_text(world.WorldError("plan never started")), "plan never started")

    def test_port_probes_with_no_ra_session_held_are_not_counted(self):
        candidate, record = self.stopped_layout()
        record.unlink()
        self.addCleanup(setattr, world.RaHeld, "probes", 0)
        with mock.patch.object(mysql, "port_listening", return_value=True):
            self.assertTrue(world.running(candidate))
        self.assertEqual(world.RaHeld.probes, 0)
        self.assertEqual(world.ra_error_text(TimeoutError("timed out")), "timed out")

    def test_ra_shutdown_retires_its_pid_only_after_exit(self):
        candidate, record = self.stopped_layout()
        with mock.patch.object(mysql, "port_listening", side_effect=[True, False]), \
                mock.patch.object(mysql, "pid_alive", return_value=False), \
                mock.patch.object(world, "ra") as connect:
            world.stop(candidate, log=lambda _: None)
        connect.return_value.__enter__.return_value.command.assert_called_once_with("server shutdown 1")
        self.assertFalse(record.exists())

    def test_a_live_pid_without_ra_still_blocks_and_keeps_its_record(self):
        candidate, record = self.stopped_layout()
        with mock.patch.object(mysql, "port_listening", return_value=False), \
                mock.patch.object(mysql, "pid_alive", return_value=True):
            with self.assertRaisesRegex(world.WorldError, r"pid 4242 .*run/worldserver\.pid.* RA is closed"):
                world.stop(candidate, log=lambda _: None)
        self.assertEqual(record.read_text(encoding="ascii"), "4242\n")

    def test_shutdown_cannot_remove_a_replacement_pid_record(self):
        candidate, record = self.stopped_layout()
        with mock.patch.object(mysql, "port_listening", side_effect=[True, False]), \
                mock.patch.object(mysql, "pid_alive", return_value=False), \
                mock.patch.object(world, "ra") as connect:
            connect.return_value.__enter__.return_value.command.side_effect = \
                lambda _: record.write_text("4343\n", encoding="ascii")
            with self.assertRaisesRegex(world.WorldError, "PID record changed"):
                world.stop(candidate, log=lambda _: None)
        self.assertEqual(record.read_text(encoding="ascii"), "4343\n")

    def test_unproved_shutdown_retains_its_pid_record(self):
        candidate, record = self.stopped_layout()
        with mock.patch.object(mysql, "port_listening", return_value=True), \
                mock.patch.object(mysql, "pid_alive", return_value=True), \
                mock.patch.object(world, "ra"):
            with self.assertRaisesRegex(world.WorldError, "still running"):
                world.stop(candidate, timeout=0, log=lambda _: None)
        self.assertEqual(record.read_text(encoding="ascii"), "4242\n")

    def test_child_env_drops_azerothcore_overrides(self):
        with mock.patch.dict(os.environ, {"AC_WORLD_DATABASE_INFO": "live", "ac_rate_health": "9", "PATH": "x"}):
            env = world.child_env()
        self.assertNotIn("AC_WORLD_DATABASE_INFO", env)
        self.assertNotIn("ac_rate_health", env)
        self.assertEqual(env["AC_DISABLE_INTERACTIVE"], "1")
        self.assertEqual(env["PATH"], "x")

    def test_dry_run_verdict_reads_the_server_log(self):
        tmp = Path(tempfile.mkdtemp(prefix="dojo-dry-"))
        try:
            log = tmp / "Server.log"
            self.assertFalse(world.dry_run_verdict(log, 0)[0])
            log.write_text("...\nAzerothCore Dry Run Completed, Terminating.\n", encoding="utf-8")
            self.assertEqual(world.dry_run_verdict(log, 0), (True, "completed"))
            ok, why = world.dry_run_verdict(log, 0xC0000005)
            self.assertTrue(ok)
            self.assertIn("0xc0000005", why)
            log.write_text("AzerothCore Dry Run Completed With 2 Failed Database Update(s), Terminating.\n",
                           encoding="utf-8")
            self.assertFalse(world.dry_run_verdict(log, 1)[0])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class WorldSettingsTest(unittest.TestCase):
    """What one world gets through its environment, where the core looks before its files (#828's review, C-1; Blackrock's
    control runs)."""
    STEEP, PLANS = "DungeonClear.SteepPass", "Playerbots.ApplyInstanceStrategies"
    PAUSE = "DungeonClear.TestRun.PauseGraceS"
    BOTH = {STEEP: 0, PLANS: 0}

    def setUp(self):
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        self.layout = synthetic.load()
        self.layout.run_dir.mkdir(parents=True)
        self.note = self.layout.run_dir / world.GIVEN
        self.record = self.layout.run_dir / "worldserver.pid"
        self.env, self.at_spawn, self.pids = None, None, iter(range(4242, 4300))
        self.alive, self.others = set(), set()  # worldservers, and other programs
        for target, name, stub in (
                (world, "preflight", lambda _: {}), (world.trace, "refusal", lambda _: None),
                (world.fggame, "watch", lambda *_: None), (world, "_require_mysql", lambda _: None),
                (world, "_ports_free", lambda _: None), (world, "link_exe_configs", lambda *_, **__: None),
                (world, "worldserver_args", lambda _: ["x"]), (mysql, "spawn_detached", self.spawn),
                (mysql, "pid_alive", lambda pid, image="": pid in self.alive or not image and pid in self.others),
                (mysql, "port_listening", lambda _: self.env is not None), (world, "ra", mock.MagicMock())):
            patch = mock.patch.object(target, name, stub)
            patch.start()
            self.addCleanup(patch.stop)

    def spawn(self, args, cwd, stdout, env):
        beside = stdout.with_name(stdout.name.removesuffix(".out") + ".settings.json")
        self.env, self.at_spawn = env, [json.loads(path.read_text(encoding="utf-8")) if path.is_file() else "no file"
                                        for path in (self.note, beside)]
        self.beside, pid = beside, next(self.pids)
        self.record.write_text(f"{pid}\n", encoding="ascii")  # as the worldserver does
        self.alive = {pid}
        return pid

    def ends(self):
        """The world is gone, and what it left stays: a crash."""
        self.env, self.alive = None, set()

    def noted(self):
        return [json.loads(path.read_text(encoding="utf-8")) for path in (self.note, self.beside)]

    def started(self, **settings):
        world.start(self.layout, log=lambda _: None, **settings)
        return {name: value for name, value in self.env.items() if name.upper().startswith("AC_")
                and name != "AC_DISABLE_INTERACTIVE"}

    def refusal(self, call, *args, **kw):
        try:
            call(*args, **kw)
        except world.WorldError as error:
            return str(error)
        return "it was taken"

    def test_only_the_named_settings_are_added_to_a_clean_environment(self):
        with mock.patch.dict(os.environ, {"AC_DUNGEON_CLEAR_STEEP_PASS": "9", "AC_RATE_HEALTH": "9"}):
            for settings, added in ((None, {}), ({self.STEEP: 0}, {"AC_DUNGEON_CLEAR_STEEP_PASS": "0"}),
                                    (self.BOTH, {"AC_DUNGEON_CLEAR_STEEP_PASS": "0",
                                                 "AC_PLAYERBOTS_APPLY_INSTANCE_STRATEGIES": "0"}),
                                    ({self.PAUSE: 300}, {"AC_DUNGEON_CLEAR_TEST_RUN_PAUSE_GRACE_S": "300"})):
                self.assertEqual(self.started(settings=settings), added)
                self.ends()

    def test_no_other_setting_and_no_other_value_is_taken(self):
        """Each entry of the table says which values it takes: two are only ever switched off, and the patrol scenarios'
        pause limit is 300."""
        for settings in ({"DungeonClear.RestManaPct": 0}, {self.STEEP: "0"}, {self.STEEP: 1}, {self.STEEP: False},
                         {self.STEEP: 0.0}, {self.STEEP: None}, {self.PLANS: 1}, {self.STEEP: 0, "Rate.Health": 0},
                         {self.STEEP.lower(): 0}, {self.PAUSE: 0}, {self.PAUSE: 60}, {self.PAUSE: 301},
                         {self.PAUSE: "300"}, {self.PAUSE: 300.0}, {self.STEEP: 300}):
            with self.subTest(settings):
                self.assertRegex(self.refusal(self.started, settings=settings), "no world takes .* through its environment")
                self.assertIsNone(self.env)

    def test_what_a_world_was_given_is_written_down_before_it_runs(self):
        """In the run folder for whoever finds the world running, and beside that world's own output for later."""
        for pid, settings in ((4242, self.BOTH), (4243, {})):  # the next one gets nothing: that is written down as well
            self.ends()
            self.started(settings=settings)
            self.assertEqual(self.at_spawn, [dict(pid=None, settings=settings)] * 2)
            self.assertEqual((self.noted(), world.given(self.layout)), ([dict(pid=pid, settings=settings)] * 2, settings))
        self.assertEqual(world.given_text(self.layout), "")

    def test_a_running_world_without_a_note_is_one_of_which_nobody_knows(self):
        """One that older code started, before this was written down, or one started by hand. Every start of today writes
        its note first, so none of its worlds reads so; and a note that can't be read is not an empty one."""
        self.started(settings=self.BOTH)
        for text in (None, "", "{", "[]", "null", "0", '{"DungeonClear.SteepPass": ', "{}", '{"DungeonClear.SteepPass": 0}',
                     '{"pid": 4242}', '{"pid": 4242, "settings": null}', '{"pid": 4242, "settings": []}', '{"settings": {}}'):
            with self.subTest(text):
                self.note.unlink(missing_ok=True)
                if text is not None:
                    self.note.write_text(text, encoding="utf-8")
                for said in (self.refusal(world.given, self.layout), world.given_text(self.layout)):
                    self.assertRegex(said, "worldserver.settings.json.*nobody knows what the running world was started with; "
                                           "a restart of the world clears that")
                self.note.write_text("{}", encoding="utf-8")

    def test_a_note_of_another_world_says_nothing_of_the_one_that_runs(self):
        """Review M2 on #897: a world of `world.start` crashed and left its note, then somebody started one by hand."""
        self.started()
        self.assertEqual(world.given_text(self.layout), "")
        for whose in ("4555\n", "", None):
            with self.subTest(whose):
                self.record.unlink(missing_ok=True)
                if whose is not None:
                    self.record.write_text(whose, encoding="ascii")
                self.assertRegex(world.given_text(self.layout), "worldserver.settings.json.*4242.*worldserver.pid.*nobody knows")
        self.record.write_text("4242", encoding="ascii")
        for pid in (None, 0, "4242", 4242.0, True):  # null: its runner ended between the start and the PID
            with self.subTest(pid=pid):
                self.note.write_text(note_text(pid), encoding="utf-8")
                self.assertRegex(world.given_text(self.layout), "nobody knows")
        self.record.unlink()
        self.note.write_text(note_text(0), encoding="utf-8")  # no record reads as 0
        self.assertRegex(world.given_text(self.layout), "nobody knows")

    def test_a_start_a_stop_and_a_start_again_go_as_before(self):
        for clean in (True, False):  # a world that crashed leaves its record and its note
            with self.subTest(clean=clean):
                for settings in (self.BOTH, {}, self.BOTH):
                    self.started(settings=settings)
                    self.assertEqual((world.running(self.layout), world.given(self.layout)), (True, settings))
                    self.ends()
                    if clean:
                        world.stop(self.layout, log=lambda _: None)
                        self.assertEqual((self.note.exists(), self.record.exists()), (False, False))
                    self.assertFalse(world.running(self.layout))

    def test_a_record_whose_number_another_program_has_keeps_no_world_from_starting(self):
        self.record.write_text("999", encoding="ascii")
        self.others = {999}
        self.assertEqual(self.refusal(self.started), "it was taken")
        self.assertEqual(world.given(self.layout), {})

    def test_a_note_that_does_not_take_the_pid_ends_no_start(self):
        """The world runs by then. Nobody knows what it got, so what would join it refuses."""
        spawn = self.spawn

        def spoiled(*args, **kw):
            pid = spawn(*args, **kw)
            self.note.unlink()
            self.note.mkdir()
            return pid
        with mock.patch.object(mysql, "spawn_detached", spoiled):
            try:
                self.started()
            except OSError as error:
                self.fail(str(error))
        self.assertRegex(world.given_text(self.layout), "nobody knows")

    def test_the_note_goes_with_the_world_it_was_written_for(self):
        """What starts next without writing one must not be read by it."""
        self.started()
        self.ends()
        world.stop(self.layout, log=lambda _: None)
        self.assertRegex(world.given_text(self.layout), "nobody knows")

    def test_no_start_writes_over_the_note_of_a_world_that_is_still_coming_up(self):
        """Its ports are closed until it has loaded, so the check of the ports lets a second start through."""
        self.started(settings=self.BOTH)
        self.env = None
        self.assertRegex(self.refusal(self.started), r"4242.*run/worldserver\.pid")
        self.assertEqual((self.env, world.given(self.layout)), (None, self.BOTH))

    def test_the_status_says_it_and_never_fails_over_it(self):
        self.assertEqual(world.status(self.layout), dict(running=False, pid=0, settings={}))  # and needs no note
        self.started(settings=self.BOTH)
        self.assertEqual(world.status(self.layout), dict(running=True, pid=4242, settings=self.BOTH))
        self.note.unlink(missing_ok=True)
        self.assertRegex(str(world.status(self.layout)["settings"]), "nobody knows")

    def test_the_names_are_the_ones_the_core_looks_for(self):
        """IniKeyToEnvVarKey in the core's Config.cpp (020e207d), read by hand."""
        def named(key):
            out = ""
            for i, char in enumerate(key):
                if char in " .-":
                    out += "_"
                    continue
                after = key[i + 1:i + 2]
                border = after and ((not char.isupper() and after.isupper()) or char.isdigit() != after.isdigit())
                out += char.upper() + "_" * bool(border)
            return f"AC_{out}"
        self.assertEqual(named("Playerbots.Rate2b"), "AC_PLAYERBOTS_RATE_2_B")
        self.assertEqual({key: name for key, (name, _) in world.FROM_ENV.items()},
                         {key: named(key) for key in (*self.BOTH, self.PAUSE)})

    def test_nothing_that_joins_a_running_world_takes_one_with_settings(self):
        """The two that can: they measure stock behaviour, on the realm's own files."""
        self.record.write_text("4242", encoding="ascii")
        for text, said in ((note_text(4242, **self.BOTH), f"{re.escape(self.STEEP)} = 0"), (None, "nobody knows"),
                           (note_text(4141), "nobody knows"), (note_text(4242), "it joined that world")):
            self.note.unlink(missing_ok=True)
            if text is not None:
                self.note.write_text(text, encoding="utf-8")
            for module in (acceptance, control):
                with self.subTest(module.__name__, text=text), mock.patch.object(world, "running", return_value=True), \
                        mock.patch.object(mysql, "verify_identity", return_value={}), \
                        mock.patch.object(acceptance, "live_fingerprint", return_value={}), \
                        mock.patch.object(acceptance, "fixture_guids", side_effect=world.WorldError("it joined that world")):
                    self.assertRegex(self.refusal(module.run, self.layout, dict(id="x", actors=[]), log=lambda _: None), said)
                    folders = [folder.name for folder in (self.layout.data / "runs").glob("*")]
                    if "joined" not in said:  # review M3 on #897: it is asked before anything is written
                        self.assertEqual(folders, [])


class SideEffectsTest(unittest.TestCase):
    def snap(self, chars=None, aura=None, counts=None):
        cols = ["guid", "name", "level", "money", "totaltime", "logout_time", "position_x"]
        return {"tables": {
            "characters": {"columns": cols, "rows": chars or [["1", "A", "80", "0", "5", "100", "1.0"]]},
            "character_aura": {"columns": ["guid", "spell"], "rows": aura or []},
            "character_entry_point": {"columns": ["guid", "joinX"], "rows": [["1", "0"]]}},
            "counts": counts or {"arena_team": 0, "random_bot_accounts": 0}}

    def test_bookkeeping_is_reported_not_failed(self):
        after = self.snap(chars=[["1", "A", "80", "0", "9", "200", "4027.6"]])
        after["tables"]["character_entry_point"]["rows"] = [["1", "16222.1"]]
        result = acceptance.compare(self.snap(), after)
        self.assertTrue(result["ok"])
        self.assertIn("character_entry_point", result["bookkeeping"])
        self.assertTrue(any("totaltime" in b for b in result["bookkeeping"]))

    def test_progression_fails(self):
        for name, after in (("money", self.snap(chars=[["1", "A", "80", "5", "5", "100", "1.0"]])),
                            ("aura", self.snap(aura=[["1", "32727"]])),
                            ("arena team", self.snap(counts={"arena_team": 1, "random_bot_accounts": 0})),
                            ("bots", self.snap(counts={"arena_team": 0, "random_bot_accounts": 50}))):
            with self.subTest(name):
                self.assertFalse(acceptance.compare(self.snap(), after)["ok"])


def unlink_dir(link: Path) -> None:
    """A junction or directory symlink, never its target's contents."""
    if link.is_symlink() or link.is_junction():
        os.rmdir(link) if os.name == "nt" else os.unlink(link)


class ExeConfigsTest(unittest.TestCase):
    """Core #28351 reads module configs from <exe dir>/configs/ on Windows; older cores read configs/ beside the working
    directory (the instance). Provision and every start link bin/configs to the instance's configs, so both read one
    copy."""

    def setUp(self):
        self.s = Synthetic()
        self.lay = self.s.load()
        self.link = self.lay.bin / "configs"
        self.addCleanup(self.s.close)
        self.addCleanup(unlink_dir, self.link)
        (self.lay.configs / "modules").mkdir(parents=True)
        (self.lay.configs / "worldserver.conf").write_text("WorldServerPort = 18085\n", encoding="utf-8")
        (self.lay.configs / "modules" / "playerbots.conf").write_text("PlayerbotsDatabaseInfo = \"dojo\"\n",
                                                                       encoding="utf-8")

    def assert_both_cores_read_one_copy(self):
        module = Path("modules") / "playerbots.conf"
        new_core = self.lay.bin / "configs" / module      # boost::dll::program_location().parent_path() / "configs/"
        old_core = self.lay.runtime / "configs" / module  # "configs/" from the cwd, which world.start sets to the runtime
        self.assertTrue(new_core.is_file())
        self.assertTrue(os.path.samefile(new_core, old_core))
        self.assertTrue(self.link.is_symlink() or self.link.is_junction())
        self.assertTrue(layout.same(layout.norm(os.path.realpath(self.link)),
                                    layout.norm(os.path.realpath(self.lay.configs))))

    def test_links_once_then_keeps_the_link(self):
        logged = []
        self.assertEqual(provision.link_exe_configs(self.lay, log=logged.append), "linked")
        self.assert_both_cores_read_one_copy()
        self.assertEqual(provision.link_exe_configs(self.lay, log=logged.append), "kept")
        self.assert_both_cores_read_one_copy()
        self.assertEqual(len(logged), 1)
        self.assertIn("#28351", logged[0])

    def test_write_configs_links_for_the_new_core_and_keeps_the_old_path(self):
        rules_file = Path(self.lay.roots["source"]) / provision.RULES
        rules_file.parent.mkdir(parents=True)
        rules_file.write_text(RULES.read_text(encoding="utf-8"), encoding="utf-8")
        rules = conf.load_rules(rules_file)["worldserver.conf"]
        dist = self.lay.build_bin / "configs" / rules.dist
        dist.parent.mkdir(parents=True)
        dist.write_text("".join(f'{key} = "{value}"\n' for key, value in
                                {**dict.fromkeys(rules.isolation, ""), **rules.ordinary, **rules.training}.items()),
                        encoding="utf-8")
        with mock.patch.object(mysql, "read_client_cnf", return_value={"password": "fixture-only"}), \
                mock.patch.object(mysql, "restrict_to_owner", return_value="fixture ACL"):
            for _ in range(2):
                provision.write_configs(self.lay, only={"worldserver.conf"}, log=lambda _: None)
                self.assert_both_cores_read_one_copy()
                self.assertEqual((self.lay.bin / "configs" / "worldserver.conf").read_text(encoding="utf-8"),
                                 (self.lay.configs / "worldserver.conf").read_text(encoding="utf-8"))

    def test_refuses_what_is_not_a_link_to_the_instance_configs(self):
        self.lay.bin.mkdir(parents=True)
        self.link.mkdir()
        (self.link / "worldserver.conf").write_text("a stale copy\n", encoding="utf-8")
        with self.assertRaisesRegex(layout.LayoutError, "is not a link"):
            provision.link_exe_configs(self.lay, log=lambda _: None)
        self.assertEqual((self.link / "worldserver.conf").read_text(encoding="utf-8"), "a stale copy\n")
        shutil.rmtree(self.link)
        elsewhere = self.s.live_configs
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(elsewhere), str(self.link))
        else:
            os.symlink(elsewhere, self.link, target_is_directory=True)
        with self.assertRaisesRegex(layout.LayoutError, "is not a link"):
            provision.link_exe_configs(self.lay, log=lambda _: None)

    def test_refuses_a_missing_or_live_configs_folder(self):
        shutil.rmtree(self.lay.configs)
        with self.assertRaisesRegex(layout.LayoutError, "run realm provision first"):
            provision.link_exe_configs(self.lay, log=lambda _: None)
        self.assertFalse(self.link.exists())
        live = self.s.load(roots__runtime=(self.s.live_configs.parent / "rt").as_posix())
        live.configs.mkdir(parents=True)
        with self.assertRaisesRegex(layout.LayoutError, "inside the live"):
            provision.link_exe_configs(live, log=lambda _: None)
        self.assertFalse((live.bin / "configs").exists())

    def test_a_worldserver_that_ends_while_it_starts_is_told_from_one_that_only_takes_too_long(self):
        self.lay.bin.mkdir(parents=True)
        (self.lay.bin / "worldserver.exe").write_bytes(b"staged")
        for alive, timeout, kind, says in ((False, 900, "StartExited", "exited during start"),
                                           (True, 0, "WorldError", "did not open RA")):
            with self.subTest(alive=alive), mock.patch.object(world, "preflight", return_value={"ok": True}), \
                    mock.patch.object(world.fggame, "watch", return_value=None), \
                    mock.patch.object(world, "_require_mysql"), mock.patch.object(world, "_ports_free"), \
                    mock.patch.object(mysql, "spawn_detached", return_value=4242), \
                    mock.patch.object(mysql, "port_listening", return_value=False), \
                    mock.patch.object(mysql, "pid_alive", return_value=alive):
                with self.assertRaisesRegex(world.WorldError, says) as caught:
                    world.start(self.lay, timeout=timeout, log=lambda _: None)
                self.assertEqual(type(caught.exception).__name__, kind)
        unlink_dir(self.link)

    def test_world_start_and_dry_run_link_before_the_worldserver_runs(self):
        self.lay.bin.mkdir(parents=True)
        (self.lay.bin / "worldserver.exe").write_bytes(b"staged")
        seen = []

        def spawned(args, cwd, **_):
            seen.append((Path(cwd), (self.lay.bin / "configs" / "modules" / "playerbots.conf").is_file()))
            return 4242
        with mock.patch.object(world, "preflight", return_value={"ok": True}), \
                mock.patch.object(world.fggame, "watch", return_value=None), \
                mock.patch.object(world, "_require_mysql"), mock.patch.object(world, "_ports_free"), \
                mock.patch.object(mysql, "spawn_detached", side_effect=spawned), \
                mock.patch.object(mysql, "port_listening", return_value=True), \
                mock.patch.object(world, "ra"):
            self.assertEqual(world.start(self.lay, log=lambda _: None), 4242)
        self.assertEqual(seen, [(self.lay.runtime, True)])
        unlink_dir(self.link)

        def ran(args, cwd, **_):
            seen.append((Path(cwd), (self.lay.bin / "configs" / "modules" / "playerbots.conf").is_file()))
            return mock.Mock(returncode=0)
        with mock.patch.object(world, "preflight", return_value={"ok": True}), \
                mock.patch.object(world, "_require_mysql"), mock.patch.object(world, "_ports_free"), \
                mock.patch.object(world.subprocess, "run", side_effect=ran):
            world.dry_run(self.lay, log=lambda _: None)
        self.assertEqual(seen[1], (self.lay.runtime, True))


class GrantsTest(unittest.TestCase):
    def test_expected_grants_are_exactly_the_four_schemas(self):
        s = Synthetic()
        try:
            grants = checks.expected_grants(s.load())
        finally:
            s.close()
        self.assertEqual(len(grants), 5)
        self.assertIn("GRANT USAGE ON *.* TO `dojo`@`127.0.0.1`", grants)
        self.assertIn("GRANT ALL PRIVILEGES ON `dojo\\_world`.* TO `dojo`@`127.0.0.1`", grants)


if __name__ == "__main__":
    unittest.main()
