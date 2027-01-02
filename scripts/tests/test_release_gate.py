"""The gate before the servers stop: the owner is away by every sign there is, and nothing else needs the machine. A
sign that can't be read is none (PM, 2026-12-30)."""
from __future__ import annotations

import contextlib
import inspect
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import release_records as records

NOW = 1_798_700_000.0
LIVE = "F:\\made-up\\bin\\worldserver.exe"
OWNER, ACCOUNT = 1, 77


class MadeUpMachine:
    """What the gate asks of the real one, all of it as on a quiet evening."""
    def __init__(self, root: Path):
        self.root, self.data, self.client = root, root / "mind-data", "F:\\made-up\\client"
        self.owner, self.worldserver = OWNER, LIVE
        self.online, self.characters, self.at_play, self.leases, self.owes = 0, [], 0, [], {}
        self.running = [("explorer.exe", "C:\\Windows\\explorer.exe"), ("worldserver.exe", LIVE), ("System", None)]

    def now(self):
        return NOW

    def sql(self, database, query):
        if (database, query) == ("CharacterDatabaseInfo", f"SELECT account FROM characters WHERE guid = {OWNER}"):
            return [[str(ACCOUNT)]]
        if (database, query) == ("LoginDatabaseInfo", f"SELECT online FROM account WHERE id = {ACCOUNT}"):
            return [] if self.online is None else [[str(self.online)]]
        if (database, query) == ("CharacterDatabaseInfo",
                                 f"SELECT guid FROM characters WHERE account = {ACCOUNT} AND online <> 0"):
            return [[str(guid)] for guid in self.characters]
        raise AssertionError(f"the gate asks {database} something else: {query}")

    def players(self):
        return self.at_play

    def holders(self):
        return self.leases

    def owed(self):
        return self.owes

    def programs(self):
        return self.running


class GateCase(unittest.TestCase):
    def setUp(self):
        self.gate = records.part("gate")
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-gate-")
        self.addCleanup(temporary.cleanup)
        self.machine = MadeUpMachine(Path(temporary.name))
        records.init(self.machine.root)
        self.machine.data.mkdir()
        self.db = self.machine.data / "mind.db"
        self.change("CREATE TABLE guild_raid (raid_id INTEGER, ended INTEGER)",
                    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)",
                    "CREATE TABLE discord_message (channel TEXT, thread TEXT, origin TEXT, ts INTEGER)")
        self.says("human", 60)
        self.says("mind", 59)

    def change(self, *statements):
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            for statement in statements:
                db.execute(*statement) if isinstance(statement, tuple) else db.execute(statement)

    def says(self, origin, minutes, channel="dm", thread=None):
        self.change(("INSERT INTO discord_message VALUES (?, ?, ?, ?)",
                     (channel, thread, origin, int(NOW - 60 * minutes))))

    def look(self, **kw):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            found = self.gate.look(self.machine, **kw)
        for name in self.gate.SIGNS:
            self.assertIn(name, out.getvalue())
        return "\n".join(found)

    def shut(self, words, **kw):
        self.assertRegex(self.look(**kw), words)

    def test_only_some_signs_may_be_asked(self):
        """A way back with the servers down asks who else works on them, and nothing about those who would play."""
        self.assertIn("only", inspect.signature(self.gate.look).parameters)
        self.says("human", 1)
        self.machine.running.append(("cl.exe", None))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            found = self.gate.look(self.machine, True, only=("client", "machine", "locks"))
        self.assertEqual(found, ["machine: cl.exe runs"])
        self.assertNotIn("discord", out.getvalue())

    def test_a_quiet_evening_is_open(self):
        self.assertEqual(self.look(), "")


class OwnerTest(GateCase):
    def test_the_account_counts_as_in_the_game_at_the_character_select(self):
        self.machine.online = 1
        self.shut("owner: the account is logged in")

    def test_every_character_of_the_account_counts(self):
        self.machine.characters = [4711]
        self.shut("owner: 1 of its characters")

    def test_an_account_that_nobody_can_read_is_no_sign(self):
        self.machine.online = None
        self.shut("owner: can't be read")
        self.machine.sql = lambda *_: (_ for _ in ()).throw(OSError("no MySQL"))
        self.shut("owner: can't be read")

    def test_any_player_on_the_realm_refuses_and_servers_that_are_down_hold_none(self):
        self.machine.at_play = 1
        self.shut("players: 1")
        self.machine.at_play = None
        self.assertEqual(self.look(), "")
        self.machine.players = lambda: (_ for _ in ()).throw(ValueError("no answer over SOAP"))
        self.shut("players: can't be read")

    def test_the_game_itself_or_any_program_out_of_its_folder_refuses(self):
        for program in (("Wow.exe", None), ("WOW.EXE", "D:\\elsewhere\\Wow.exe"),
                        ("launcher.exe", "f:\\Made-up\\CLIENT\\launcher.exe")):
            with self.subTest(program=program):
                self.machine.running.append(program)
                self.shut("client: .*(?i:wow|launcher).exe")
                self.machine.running.pop()
        self.machine.running.append(("other.exe", "F:\\made-up\\client-patches\\other.exe"))
        self.assertEqual(self.look(), "")


class GuildTest(GateCase):
    def test_a_lease_of_any_kind_refuses(self):
        for holders in (["human"], ["discord"], ["voice_gpu"], ["offline_raid", "server"]):
            with self.subTest(holders=holders):
                self.machine.leases = holders
                self.shut(f"leases: .*{holders[0]}")

    def test_a_mind_that_doesn_t_answer_refuses_unless_it_is_meant_to_be_down(self):
        self.machine.leases = None
        self.shut("leases: can't be read")
        self.assertEqual(self.look(mind_down=True), "")

    def test_an_open_raid_refuses(self):
        self.change("INSERT INTO guild_raid VALUES (12, NULL)")
        self.shut("raids: .*open guild raid 12")
        self.change("UPDATE guild_raid SET ended = 1", (
            "INSERT INTO meta VALUES ('guild:offline:owned', ?)", (json.dumps(dict(phase="pull", raid_id=13)),)))
        self.shut("raids: .*open offline raid 13")
        self.change(("UPDATE meta SET value = ?", ("no JSON",)))
        self.shut("raids: ")

    def test_raids_that_nobody_could_ask_for_refuse(self):
        """However that ends: a Python that can't start has another exit code than a raid that is open."""
        for code in (1, 2, 3, 9009, -1):
            with self.subTest(code=code), mock.patch.object(self.gate.subprocess, "run", return_value=SimpleNamespace(
                    returncode=code, stdout="", stderr="")):
                self.shut("raids: ac-release-data.py says nothing")

    def test_every_message_that_still_waits_for_its_answer_refuses(self):
        """The mind's own rule says what an answer is and by when; its test is in mind/tests/test_release_owed.py."""
        self.machine.owes = dict(discord_dm=2, whisper=1)
        self.shut("discord: no answer yet to messages of the owner's: discord_dm 2, whisper 1")
        self.assertEqual(self.look(mind_down=True), "")
        self.machine.owed = lambda: (_ for _ in ()).throw(ValueError("the mind says nothing"))
        self.shut("discord: can't be read")
        self.assertEqual(self.look(mind_down=True), "")

    def test_a_message_of_the_last_quarter_of_an_hour_refuses(self):
        self.says("human", 14)
        self.says("mind", 13)
        self.shut("discord: .*14 minutes ago")
        self.shut("discord: .*14 minutes ago", mind_down=True)

    def test_times_in_milliseconds_are_read_as_such(self):
        self.change(("INSERT INTO discord_message VALUES ('dm', NULL, 'human', ?)", (int((NOW - 300) * 1000),)))
        self.shut("discord: .*5 minutes ago")

    def test_no_message_at_all_is_quiet_and_no_database_is_not(self):
        self.change("DELETE FROM discord_message")
        self.assertEqual(self.look(), "")
        self.db.rename(self.db.with_suffix(".gone"))
        self.shut("discord: can't be read")
        self.assertFalse(self.db.exists())


class MachineTest(GateCase):
    def test_a_dojo_world_or_a_compiler_refuses(self):
        for program, what in ((("worldserver.exe", "F:\\made-up\\dojo-runtime\\x\\worldserver.exe"), "world"),
                              (("worldserver.exe", None), "world"), (("cl.exe", "C:\\VS\\cl.exe"), "cl.exe"),
                              (("cmake.exe", None), "cmake.exe")):
            with self.subTest(program=program):
                self.machine.running.append(program)
                self.shut(f"machine: .*{what}")
                self.machine.running.pop()

    def test_the_live_world_is_known_however_its_path_is_written(self):
        self.machine.running[1] = ("worldserver.exe", "f:/Made-up/bin/WorldServer.exe")
        self.assertEqual(self.look(), "")

    def test_a_list_of_programs_without_any_is_none(self):
        self.machine.running = []
        self.shut("client: can't be read")
        self.shut("machine: can't be read")

    def test_a_gpu_run_and_each_lock_refuse(self):
        for path, what in (("mind-data/gputrain/active.json", "a GPU run"), (".git/ac-release.lock", "ac-release"),
                           (".superpowers/live-build.lock", "build")):
            with self.subTest(path=path):
                held = self.machine.root / path
                held.parent.mkdir(parents=True, exist_ok=True)
                held.write_text("{}", encoding="utf-8")
                self.shut(f"locks: .*{what}")
                held.unlink()


class TwiceTest(GateCase):
    def twice(self, *waits):
        """Two looks, with what happens while it waits between them."""
        slept = []

        def wait(seconds):
            slept.append(seconds)
            for change in waits:
                change()
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                self.gate.twice(self.machine, wait=wait)
            except records.part("approvals").Refused as refused:
                return slept, "\n".join(refused.reasons)
        return slept, ""

    def test_it_looks_twice_five_minutes_apart(self):
        self.assertEqual(self.twice(), ([300], ""))

    def test_a_gate_that_is_shut_refuses_at_once(self):
        """The owner names the time, so nothing waits here for a better one (PM, 2026-12-31)."""
        self.machine.online = 1
        slept, said = self.twice()
        self.assertEqual(slept, [])
        self.assertIn("owner: ", said)

    def test_a_gate_that_shuts_in_between_refuses(self):
        slept, said = self.twice(lambda: self.says("human", 0))
        self.assertEqual(slept, [300])
        self.assertIn("discord: ", said)


if __name__ == "__main__":
    unittest.main()
