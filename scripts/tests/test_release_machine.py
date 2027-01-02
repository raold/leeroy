"""How the release asks the real machine: with commands that only read, whose passwords stay out of sight. The commands
are made up here; no database, server or program of a real install is asked."""
from __future__ import annotations

import inspect
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import release_records as records

PASSWORD = 'se"c\\ret'


class MachineCase(unittest.TestCase):
    def setUp(self):
        self.module, self.refused = records.part("machine"), records.part("approvals").Refused
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-machine-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.settings = self.root / "machine.json"
        self.said = dict(root=str(self.root), client=str(self.root / "client"), mysql="F:\\made-up\\mysql.exe",
                         bash="F:\\made-up\\bash.exe", owner=1, open=[], health=["^FAIL  a list nobody fills"],
                         rows=dict(installer="F:\\made-up\\install.py", map="caverns", creatures="caverns-creatures",
                                   map_id=645),
                         patches=[dict(name=name, file=str(self.root / "client" / "Data" / f"patch-{name}.MPQ"),
                                       sha256="a" * 64, command=f"put {name}") for name in "WSY"])
        self.settings.write_text(json.dumps(self.said), encoding="utf-8")
        configs = self.root / "build" / "bin" / "RelWithDebInfo" / "configs"
        configs.mkdir(parents=True)
        (configs / "worldserver.conf").write_text(
            '# CharacterDatabaseInfo = "no;no;no;no;no"\n'
            f'CharacterDatabaseInfo = "127.0.0.1;3307;acore;{PASSWORD};chars"\n'
            'LoginDatabaseInfo     = "127.0.0.1;3307;acore;x;auth"\n', encoding="utf-8")
        self.asked, self.answers = [], []
        self.machine = self.module.read(self.settings, run=self.run_)

    def run_(self, argv, **kw):
        """The next made-up answer: its exit code and what it prints."""
        self.asked.append([str(arg) for arg in argv])
        self.how = kw
        if (file := next((arg.split("=", 1)[1] for arg in self.asked[-1] if arg.startswith("--defaults-extra-file=")),
                         None)):
            self.credentials = Path(file).read_text(encoding="utf-8")
            self.credentials_file = Path(file)
        code, out = self.answers.pop(0)
        return subprocess.CompletedProcess(argv, code, out, "ERROR 1045: denied for 'acore'")


class SettingsTest(MachineCase):
    def parts_of(self, rows):
        """What is read of a release without a build, or why it isn't."""
        self.settings.write_text(json.dumps({**self.said, "rows": rows}), encoding="utf-8")
        try:
            return self.module.read(self.settings, parts=True).rows
        except self.refused as error:
            return error.reasons

    def test_they_name_everything_and_nothing_else(self):
        rows, (one, *others) = self.said["rows"], self.said["patches"]
        staged = str(self.root / "client" / ".." / "staged" / "patch-W.MPQ")
        for wrong in (*({**self.said, "patches": patches} for patches in (
                          [], others, [one, one, *others], [dict(one, name="S"), *others],
                          [dict(one, name="Q"), *others],
                          [dict(one, file=staged), *others], [dict(one, sha256="A" * 64), *others],
                          [dict(one, sha256="a" * 16), *others], [dict(one, command=""), *others])),
                      {**self.said, "owner": "1"}, {**self.said, "more": 1}, {**self.said, "root": ""}, [],
                      {**self.said, "health": ["("]}, {**self.said, "health": [""]}, {**self.said, "health": [1]},
                      {**self.said, "rows": {**rows, "map_id": "645"}}, {**self.said, "rows": {**rows, "map": ""}},
                      {**self.said, "rows": {**rows, "more": 1}}, {**self.said, "rows": {}},
                      {**self.said, "patches": [{}]}, {**self.said, "patches": [{"name": "S"}]}, *(
                {k: v for k, v in self.said.items() if k != name} for name in self.said)):
            with self.subTest(wrong=wrong):
                self.settings.write_text(json.dumps(wrong), encoding="utf-8")
                with self.assertRaises(records.part("approvals").Refused):
                    self.module.read(self.settings)

    def test_a_release_of_rows_names_its_parts_in_their_order_and_the_played_map(self):
        self.assertIn("parts", inspect.signature(self.module.read).parameters, "nothing reads its settings")
        part = dict(kind="package", of="caverns", file="caverns.sql", installer="F:\\made-up\\install.py", data="")
        rows = dict(map_id=645, played="F:\\made-up\\Data", beside=["tools/dungeons.json"], stays=["spells 7 and 8"],
                    parts=[dict(part, kind="scale", of="0.22", file="spells.sql"),
                           dict(part, data="F:\\made-up\\server-data")])
        self.assertEqual(self.parts_of(rows), rows)
        with self.assertRaisesRegex(self.refused, "rows names installer, map, creatures, map_id"):
            self.module.read(self.settings)
        for wrong in (self.said["rows"], *({**rows, **change} for change in (
                dict(parts=[]), dict(parts=[part, part]), dict(parts=[{}]), dict(parts=["caverns"]), dict(played=""),
                dict(map_id="645"), dict(more=1), dict(beside="tools"), dict(beside=[1]), dict(beside=["../x.json"]),
                dict(beside=["F:/x.json"]), dict(stays="spells"), dict(stays=[""]), dict(stays=[7]),
                *(dict(parts=[dict(part, **change)]) for change in (
                    dict(kind="another"), dict(of=""), dict(file="caverns"), dict(file="../caverns.sql"),
                    dict(installer=""), dict(data=None), dict(more=1)))))):
            with self.subTest(wrong=wrong):
                self.settings.write_text(json.dumps({**self.said, "rows": wrong}), encoding="utf-8")
                with self.assertRaisesRegex(self.refused, "rows names map_id, parts, played, beside, stays"):
                    self.module.read(self.settings, parts=True)

    def test_an_empty_list_of_other_files_is_one(self):
        part = dict(kind="package", of="caverns", file="caverns.sql", installer="F:\\made-up\\install.py", data="")
        rows = dict(map_id=645, played="F:\\made-up\\Data", beside=[], stays=[], parts=[part])
        self.assertEqual(self.parts_of(rows), rows)

    def test_the_machine_knows_its_places(self):
        self.assertEqual((self.machine.root, self.machine.data), (self.root, self.root / "mind-data"))
        self.assertEqual(Path(self.machine.worldserver),
                         self.root / "build" / "bin" / "RelWithDebInfo" / "worldserver.exe")
        self.assertEqual((self.machine.bash, self.machine.rows, self.machine.health),
                         (self.said["bash"], self.said["rows"], self.said["health"]))
        self.assertEqual(self.machine.patches, self.said["patches"])
        self.settings.write_text(json.dumps({**self.said, "health": []}), encoding="utf-8")
        self.assertEqual(self.module.read(self.settings).health, [])


class SqlTest(MachineCase):
    def test_it_reads_rows_and_shows_the_password_to_nobody(self):
        self.answers = [(0, "1\tKarsh\r\n2\tNULL\n")]
        self.assertEqual(self.machine.sql("CharacterDatabaseInfo", "SELECT guid, name FROM characters"),
                         [["1", "Karsh"], ["2", "NULL"]])
        asked, = self.asked
        self.assertEqual(asked[0], self.said["mysql"])
        self.assertEqual(asked[-3:], ["chars", "-e", "SELECT guid, name FROM characters"])
        self.assertNotIn(PASSWORD, " ".join(asked))
        self.assertIn('password="se\\"c\\\\ret"', self.credentials)
        self.assertIn('port="3307"', self.credentials)
        self.assertFalse(self.credentials_file.exists())

    def test_no_row_is_an_empty_list(self):
        self.answers = [(0, "")]
        self.assertEqual(self.machine.sql("LoginDatabaseInfo", "SELECT 1 FROM account WHERE 0"), [])

    def test_a_database_that_refuses_raises_without_its_words(self):
        self.answers = [(1, "")]
        with self.assertRaises(OSError) as raised:
            self.machine.sql("LoginDatabaseInfo", "SELECT 1")
        self.assertNotIn("acore", str(raised.exception))
        self.assertFalse(self.credentials_file.exists())

    def test_it_only_reads(self):
        for query in ("UPDATE characters SET online = 0", "SELECT 1; DELETE FROM characters",
                      "SELECT 1 INTO OUTFILE 'x'", "SELECT 1 FOR UPDATE", "SHOW TABLES", ""):
            with self.subTest(query=query), self.assertRaises(ValueError):
                self.machine.sql("CharacterDatabaseInfo", query)
        self.assertEqual(self.asked, [])

    def test_a_config_without_the_line_or_with_two_raises(self):
        with self.assertRaises(ValueError):
            self.machine.sql("PlayerbotsDatabaseInfo", "SELECT 1")
        with (self.root / "build/bin/RelWithDebInfo/configs/worldserver.conf").open("a", encoding="utf-8") as conf:
            conf.write('LoginDatabaseInfo = "a;1;b;c;d"\n')
        with self.assertRaises(ValueError):
            self.machine.sql("LoginDatabaseInfo", "SELECT 1")
        self.assertEqual(self.asked, [])


class TablesTest(MachineCase):
    """Some tables of a database, out into a file and in again."""
    def test_a_dump_may_be_of_these_tables_alone(self):
        self.assertIn("tables", inspect.signature(self.machine.dump).parameters, "it always takes them all")
        self.answers = [(0, ""), (0, "")]
        self.machine.dump("CharacterDatabaseInfo", path := self.root / "some.sql", ["item", "creature"])
        self.machine.dump("CharacterDatabaseInfo", path)
        some, all_ = self.asked
        self.assertEqual(some[-3:], ["chars", "item", "creature"])
        self.assertEqual(some[2:-2], all_[2:])  # else the same rows are another text

    def test_it_goes_back_into_its_database_by_the_same_login(self):
        self.assertTrue(hasattr(self.machine, "load"), "nothing puts it back")
        (path := self.root / "some.sql").write_text("rows\n", encoding="utf-8")
        self.answers = [(0, ""), (1, "")]
        self.machine.load("CharacterDatabaseInfo", path)
        asked, = self.asked
        self.assertEqual((asked[0], asked[-1], Path(self.how["stdin"].name)), (self.said["mysql"], "chars", path))
        self.assertNotIn(PASSWORD, " ".join(asked))
        self.assertIn('port="3307"', self.credentials)
        with self.assertRaisesRegex(OSError, "mysql ended with 1"):
            self.machine.load("CharacterDatabaseInfo", path)


class ProgramsTest(MachineCase):
    def listed(self, *programs, end=True):
        return 0, "".join(f"{pid}\t{name}\t{path}\r\n" for pid, name, path in programs) + "end\r\n" * end

    def test_each_program_with_its_path_or_none(self):
        self.answers = [self.listed((4, "System", ""), (9, "cl.exe", "C:\\VS\\cl.exe"))]
        self.assertEqual(self.machine.programs(), [("System", None), ("cl.exe", "C:\\VS\\cl.exe")])

    def test_the_file_that_a_process_runs(self):
        for pid, path in ((9, "D:\\other\\worldserver.exe"), (4, None), (11, None)):
            with self.subTest(pid=pid):
                self.answers = [self.listed((4, "System", ""), (7, "worldserver.exe", self.machine.worldserver),
                                            (9, "worldserver.exe", "D:\\other\\worldserver.exe"))]
                self.assertEqual(getattr(self.machine, "file_of", lambda _: "nobody can say")(pid), path)

    def test_a_list_that_was_cut_off_raises(self):
        for answer in (self.listed((4, "System", ""), end=False), (1, ""), (0, "")):
            with self.subTest(answer=answer), self.assertRaises((OSError, ValueError)):
                self.answers = [answer]
                self.machine.programs()

    def test_when_a_program_began_tells_it_from_a_later_one_with_its_number(self):
        for said, began in (("1798700000125\r\nend\r\n", 1_798_700_000.125), ("end\r\n", None)):
            with self.subTest(said=said):
                self.answers = [(0, said)]
                self.assertEqual(self.machine.began(4711), began)
                self.assertIn("ProcessId = 4711", str(self.asked[-1:]))
        for answer in ((1, "end\n"), (0, ""), (0, "1798700000125\n"), (0, "soon\nend\n"), (0, "1\n2\nend\n")):
            with self.subTest(answer=answer), self.assertRaises((OSError, ValueError)):
                self.answers = [answer]
                self.machine.began(4711)

    def test_players_are_asked_over_soap_and_only_of_a_world_that_runs(self):
        mine = (7, "worldserver.exe", self.machine.worldserver)
        self.answers = [self.listed(mine), (0, "AzerothCore rev.\nConnected players: 3. Characters in world: 1500.\n")]
        self.assertEqual(self.machine.players(), 3)
        self.assertEqual(self.asked[-1][-1], "server info")
        self.answers = [self.listed((7, "worldserver.exe", "F:\\dojo\\worldserver.exe"))]
        self.assertIsNone(self.machine.players())
        for answer in ((1, ""), (0, "something else")):
            with self.subTest(answer=answer), self.assertRaises((OSError, ValueError)):
                self.answers = [self.listed(mine), answer]
                self.machine.players()

    def test_a_world_whose_path_is_hidden_is_not_taken_for_none(self):
        self.answers = [self.listed((7, "worldserver.exe", ""))]
        with self.assertRaises(ValueError):
            self.machine.players()


    def test_a_dump_is_made_with_the_backup_script_s_own_words_and_the_password_in_no_command(self):
        """Else the same rows would be another text."""
        self.assertTrue(hasattr(self.machine, "dump"), "it makes none")
        self.answers = [(0, "")]
        self.machine.dump("CharacterDatabaseInfo", path := self.root / "now.sql")
        argv = self.asked[-1]
        self.assertEqual(Path(argv[0].replace("\\", "/")).name, "mysqldump.exe")
        self.assertEqual(argv[2:], ["--single-transaction", "--routines", "--triggers", "--events",
                                    "--default-character-set=utf8mb4", "chars"])
        script = (Path(__file__).parents[1] / "ac-backup.sh").read_text(encoding="utf-8")
        for word in argv[2:-1]:
            self.assertIn(word, script)
        self.assertIn('password="se\\"c\\\\ret"', self.credentials)
        self.assertFalse(self.credentials_file.exists())
        self.assertNotIn("se\"c", " ".join(argv))
        self.assertTrue(path.is_file())
        self.answers = [(2, "")]
        with self.assertRaisesRegex(OSError, "mysqldump ended with 2"):
            self.machine.dump("CharacterDatabaseInfo", path)

    def test_a_client_that_asks_mysql_is_seen(self):
        for names, runs in ((("worldserver.exe", "MySQL.exe"), True), (("mysqld.exe",), False)):
            self.answers = [(0, "".join(f"7\t{name}\t\n" for name in names) + "end\n")]
            self.assertEqual(self.machine.mysql_runs(), runs)

    def test_a_command_goes_to_the_world_over_soap(self):
        self.answers = [(0, "Supported test dungeons:\n")]
        self.assertEqual(self.machine.say("dc test list"), "Supported test dungeons:\n")
        self.assertEqual((Path(self.asked[0][-2]).name, self.asked[0][-1]), ("ac-soap.py", "dc test list"))


class ServersTest(MachineCase):
    ALL = ("    authserver.exe     running (pid 11)\n    worldserver.exe    running (pid 12); another one (pid 5) runs "
           "elsewhere\n    mind pid 13 (running)\n")

    def test_the_server_script_names_all_three(self):
        self.answers = [(0, self.ALL)]
        self.assertEqual(self.machine.servers(), dict(auth=11, world=12, mind=13))
        asked, = self.asked
        self.assertEqual((asked[0], Path(asked[1]), asked[2]),
                         (self.said["bash"], self.root / "scripts" / "ac-server.sh", "status"))
        self.assertEqual((self.how.get("env") or {}).get("AC_ROOT"), self.root.as_posix())  # whatever the shell has set
        self.answers = [(0, "    authserver.exe     stopped\r\n    worldserver.exe    stopped (1 of another copy)\r\n"
                            "    mind stopped\r\n")]
        self.assertEqual(self.machine.servers(), dict(auth=None, world=None, mind=None))

    def test_a_program_whose_path_is_hidden_is_not_taken_for_a_stopped_server(self):
        """It may be live's own: one such look would take a living server back."""
        for old, new in (("running (pid 12); another one (pid 5) runs elsewhere",
                          "stopped (1 whose path cannot be read)"),
                         ("running (pid 11)", "stopped (1 running from elsewhere, 1 whose path cannot be read)")):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "path cannot be read"):
                self.assertEqual(self.ALL.count(old), 1)
                self.answers = [(0, self.ALL.replace(old, new))]
                self.machine.servers()

    def test_any_other_word_for_one_of_them_raises(self):
        for old, new in (("running (pid 11)", "unknown: the process list cannot be read"), ("(pid 12)", "(pid 12 14)"),
                         ("(running)", "(starting/stopping)"), ("    mind pid 13 (running)\n", ""),
                         ("    mind pid", "    mind pid 9 (running)\n    mind pid")):
            with self.subTest(new=new), self.assertRaises(ValueError):
                self.assertEqual(self.ALL.count(old), 1)
                self.answers = [(0, self.ALL.replace(old, new))]
                self.machine.servers()
        self.answers = [(1, self.ALL)]
        with self.assertRaises(OSError):
            self.machine.servers()


class DoesTest(MachineCase):
    def test_a_script_runs_in_live_s_folder_and_all_that_it_says_is_shown_and_kept(self):
        (self.root / "scripts").mkdir()
        (self.root / "scripts" / "say.py").write_text(
            "import os, sys\nprint(sys.argv[1], os.environ['AC_ROOT'], os.environ['LEEROY_MIND_DATA'], os.getcwd())\n"
            "print('and an error', file=sys.stderr)\nsys.exit(3)\n", encoding="utf-8")
        self.machine.bash, log = sys.executable, self.root / "said.log"
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code, said = self.machine.script("say.py", "one", log=log)
        self.assertEqual(code, 3)
        first, = [line for line in said.splitlines() if line.startswith("one")]
        self.assertEqual(first, f"one {self.root.as_posix()} {(self.root / 'mind-data').as_posix()} "
                                f"{Path(first.split(' ', 3)[3])}")
        self.assertTrue(Path(first.split(" ", 3)[3]).samefile(self.root))
        self.assertIn("and an error", said)
        self.assertEqual(log.read_text(encoding="utf-8").splitlines(), said.splitlines())
        self.assertEqual(out.getvalue().splitlines(), [f"  | {line}" for line in said.splitlines()])

    def says(self, *lines):
        (self.root / "scripts").mkdir(exist_ok=True)
        (self.root / "scripts" / "say.py").write_text("\n".join(["import os, subprocess, sys, time", *lines, ""]),
                                                      encoding="utf-8")
        self.machine.bash = sys.executable

    def test_a_program_that_a_script_leaves_running_doesn_t_hold_it(self):
        """ac-server.sh starts a server that gets everything the script has open, and that runs for weeks."""
        self.says("subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(8)'], stdout=sys.stdout,",
                  "                 cwd=os.path.dirname(sys.executable))",
                  "print('ok: release complete')")
        began = time.monotonic()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(self.machine.script("say.py"), (0, "ok: release complete"))
        self.assertLess(time.monotonic() - began, 6)
        self.assertEqual(out.getvalue(), "  | ok: release complete\n")

    def test_whoever_asks_hears_a_script_s_number_while_it_runs(self):
        """It goes on when this process ends, and then only its number leads to it."""
        self.says("print(os.getpid(), flush=True)", "time.sleep(1)", "open('whole', 'w').close()")
        heard = []
        with contextlib.redirect_stdout(io.StringIO()):
            _code, said = self.machine.script("say.py", begun=lambda pid: heard.append(
                (str(pid), (self.root / "whole").exists())))
        self.assertEqual(heard, [(said, False)])

    def test_nothing_that_goes_wrong_here_leaves_a_script_that_still_runs(self):
        """It would die at its next word, in its own way back too."""
        self.says("print('one', flush=True)", "time.sleep(1)", "print('two', flush=True)", "open('whole', 'w').close()",
                  "sys.exit(3)")
        for error in (OSError(28, "No space left on device"), ValueError("I/O operation on closed file"),
                      KeyboardInterrupt()):
            with self.subTest(error=error):
                log = self.root / "said.log"
                for shows, notes in ((error, None), (None, error)):
                    (self.root / "whole").unlink(missing_ok=True)
                    with mock.patch("builtins.print", side_effect=shows):
                        try:
                            said = self.machine.script("say.py", log=log, begun=mock.Mock(side_effect=notes))
                        except (OSError, ValueError, KeyboardInterrupt) as raised:
                            said = raised
                    self.assertEqual(said, error if isinstance(error, KeyboardInterrupt) else (3, "one\ntwo"))
                    self.assertTrue((self.root / "whole").exists())
                    self.assertEqual(log.read_text(encoding="utf-8").split(), ["one", "two"])

    def test_a_closed_window_or_ctrl_c_doesn_t_reach_a_script(self):
        self.says("if os.name == 'nt':", "    import ctypes", "    all_ = (ctypes.c_ulong * 99)()",
                  "    count = ctypes.windll.kernel32.GetConsoleProcessList(all_, 99)",
                  "    print(count, os.getppid() in list(all_)[:count])", "else:",
                  "    print(1, os.getsid(0) != os.getpid())")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertRegex(self.machine.script("say.py")[1], r"^[1-9]\d* False$")

    def test_the_mind_starts_again_as_another_process(self):
        up = ServersTest.ALL
        self.answers = [(0, up), (0, ""), (0, ""), (0, up.replace("mind pid 13", "mind pid 14"))]
        self.assertEqual(self.machine.restart_mind(), 14)
        self.assertEqual([asked[2] for asked in self.asked[1:3]], ["stop", "start"])
        self.assertEqual({Path(asked[1]) for asked in self.asked[1:3]}, {self.root / "scripts" / "ac-mind.py"})
        for answers, words in (([(0, up), (1, "")], "stop ended with 1"), ([(0, up), (0, ""), (2, "")], "start ended"),
                               ([(0, up), (0, ""), (0, ""), (0, up)], "didn't start again"),
                               ([(0, up), (0, ""), (0, ""),
                                 (0, up.replace("mind pid 13 (running)", "mind stopped"))], "didn't start again")):
            with self.subTest(words=words):
                self.answers = answers
                with self.assertRaisesRegex(records.part("approvals").Refused, words):
                    self.machine.restart_mind()

    def test_the_guild_console_starts_again_or_somebody_is_told(self):
        """It read its page and its files when it was started, and that was without the owner's edits."""
        whole = [["schtasks", does, "/TN", "leeroy-console"] for does in ("/Query", "/End", "/Run")]
        for answers, asked, said in (([(0, ""), (1, ""), (0, "")], whole, "the guild console runs again"),
                                     ([(0, ""), (0, ""), (1, "")], whole, "start the task leeroy-console by hand"),
                                     ([(1, "")], whole[:1], "there is no task leeroy-console")):
            with self.subTest(said=said):
                self.asked, self.answers = [], answers
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.machine.restart_console()
                self.assertEqual(self.asked, asked)
                self.assertIn(said, out.getvalue())

    def test_the_mind_alone_can_be_stopped(self):
        self.answers = [(0, "")]
        self.machine.stop_mind()
        self.assertEqual((Path(self.asked[0][1]).name, self.asked[0][2]), ("ac-mind.py", "stop"))
        self.answers = [(1, "")]
        self.assertRaisesRegex(records.part("approvals").Refused, "stop ended with 1", self.machine.stop_mind)

    def test_main_s_whole_ci_runs_are_asked_for(self):
        self.answers = [(0, '[{"headSha": "abc"}, {"headSha": "def"}]')]
        self.assertEqual(self.machine.green(), ["abc", "def"])
        asked = " ".join(self.asked[0])
        for words in ("--workflow ci.yml", "--branch main", "--status success"):
            self.assertIn(words, asked)


class HoldersTest(MachineCase):
    def test_the_mind_itself_names_who_holds_a_lease(self):
        self.answers = [(0, 'a line of a library\n["discord", "server"]\n')]
        self.assertEqual(self.machine.holders(), ["discord", "server"])
        asked, = self.asked
        self.assertEqual(Path(asked[0]), self.root / "mind" / ".venv" / "Scripts" / "python.exe")
        self.assertEqual([Path(arg) for arg in asked[-2:]], [self.root / "mind", self.root / "mind-data"])
        self.assertNotIn("train", " ".join(asked))  # a watchdog beside the sets reads command lines
        self.assertIn("mind_link", self.how.get("input") or "")

    def test_the_mind_s_own_rule_says_which_messages_wait_for_an_answer(self):
        self.assertTrue(hasattr(self.machine, "owed"), "only the newest message is asked for")
        self.answers = [(0, 'a line of a library\n{"discord_dm": 2}\n'), (0, "{}")]
        self.assertEqual(self.machine.owed(), dict(discord_dm=2))
        self.assertEqual([Path(arg) for arg in self.asked[0][-3:-1]], [self.root / "mind", self.root / "mind-data"])
        self.assertAlmostEqual(float(self.asked[0][-1]), self.machine.now(), delta=60)
        self.assertIn("count_unanswered", self.how.get("input") or "")
        self.assertEqual(self.machine.owed(), {})
        for answer in ((1, ""), (0, ""), (0, "null"), (0, "[]"), (0, '{"whisper": "1"}'), (0, '{"whisper": 0}')):
            with self.subTest(answer=answer), self.assertRaises((OSError, ValueError)):
                self.answers = [answer]
                self.machine.owed()

    def test_any_other_answer_raises(self):
        for answer in ((1, ""), (0, ""), (0, "null"), (0, '"human"'), (0, "[1]"), (0, "{}")):
            with self.subTest(answer=answer), self.assertRaises((OSError, ValueError)):
                self.answers = [answer]
                self.machine.holders()


if __name__ == "__main__":
    unittest.main()
