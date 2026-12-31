"""How the release asks the real machine: with commands that only read, whose passwords stay out of sight. The commands
are made up here; no database, server or program of a real install is asked."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import release_records as records

PASSWORD = 'se"c\\ret'


class MachineCase(unittest.TestCase):
    def setUp(self):
        self.module = records.part("machine")
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-machine-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.settings = self.root / "machine.json"
        self.said = dict(root=str(self.root), client="F:\\made-up\\client", mysql="F:\\made-up\\mysql.exe", owner=1)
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
        if (file := next((arg.split("=", 1)[1] for arg in self.asked[-1] if arg.startswith("--defaults-extra-file=")),
                         None)):
            self.credentials = Path(file).read_text(encoding="utf-8")
            self.credentials_file = Path(file)
        code, out = self.answers.pop(0)
        return subprocess.CompletedProcess(argv, code, out, "ERROR 1045: denied for 'acore'")


class SettingsTest(MachineCase):
    def test_they_name_everything_and_nothing_else(self):
        for wrong in ({**self.said, "owner": "1"}, {**self.said, "more": 1}, {**self.said, "root": ""}, [], *(
                {k: v for k, v in self.said.items() if k != name} for name in self.said)):
            with self.subTest(wrong=wrong):
                self.settings.write_text(json.dumps(wrong), encoding="utf-8")
                with self.assertRaises(records.part("approvals").Refused):
                    self.module.read(self.settings)

    def test_the_machine_knows_its_places(self):
        self.assertEqual((self.machine.root, self.machine.data), (self.root, self.root / "mind-data"))
        self.assertEqual(Path(self.machine.worldserver),
                         self.root / "build" / "bin" / "RelWithDebInfo" / "worldserver.exe")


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


class ProgramsTest(MachineCase):
    def listed(self, *programs, end=True):
        return 0, "".join(f"{pid}\t{name}\t{path}\r\n" for pid, name, path in programs) + "end\r\n" * end

    def test_each_program_with_its_path_or_none(self):
        self.answers = [self.listed((4, "System", ""), (9, "cl.exe", "C:\\VS\\cl.exe"))]
        self.assertEqual(self.machine.programs(), [("System", None), ("cl.exe", "C:\\VS\\cl.exe")])

    def test_a_list_that_was_cut_off_raises(self):
        for answer in (self.listed((4, "System", ""), end=False), (1, ""), (0, "")):
            with self.subTest(answer=answer), self.assertRaises((OSError, ValueError)):
                self.answers = [answer]
                self.machine.programs()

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


class HoldersTest(MachineCase):
    def test_the_mind_itself_names_who_holds_a_lease(self):
        self.answers = [(0, 'a line of a library\n["discord", "server"]\n')]
        self.assertEqual(self.machine.holders(), ["discord", "server"])
        asked, = self.asked
        self.assertEqual(Path(asked[0]), self.root / "mind" / ".venv" / "Scripts" / "python.exe")
        self.assertEqual([Path(arg) for arg in asked[-2:]], [self.root / "mind", self.root / "mind-data"])

    def test_any_other_answer_raises(self):
        for answer in ((1, ""), (0, ""), (0, "null"), (0, '"human"'), (0, "[1]"), (0, "{}")):
            with self.subTest(answer=answer), self.assertRaises((OSError, ValueError)):
                self.answers = [answer]
                self.machine.holders()


if __name__ == "__main__":
    unittest.main()
