"""release_checks/running.py: whether the new server lives, and whether it is the one that was judged. The server, its
logs and its databases are made up; the judge's own first gate is the real one, from this checkout."""
from __future__ import annotations

import contextlib
import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest

import release_records as records
from leeroy_dojo.realm import sets

START = 1_798_700_000.0
READY = "2026-12-31 07:00:00 WORLD: World Initialized In 1 Minutes 12 Seconds"
SHA = "A" * 40
LISTED = ("Supported test dungeons:\n  brc  Blackrock Caverns (map 645, level 82)\n"
          "  stonecore  The Stonecore (map 725, level 84)\n  other  Another (map 1, level 80)\n")


class MadeUpServer:
    """A machine with a clock of its own: `script` says at which second something changes."""
    def __init__(self, root: Path):
        self.root, self.binaries = root, root / "bin"
        self.worldserver, self.bash = str(self.binaries / "worldserver.exe"), "bash"
        self.clock, self.script, self.health = START, {}, [r"^FAIL +realm screen: .*blocklist"]
        self.pid, self.mute, self.hidden, self.listed = 12, False, False, LISTED
        self.applied = [["items_a.sql", SHA], ["older.sql", "B" * 40]]
        self.healthy = (1, "ok   mind: runs\nFAIL realm screen: the blocklist is empty\nnote nothing\n")

    def now(self):
        return self.clock

    def wait(self, seconds):
        self.clock += seconds
        for at in sorted(at for at in self.script if START + at <= self.clock):
            for name, value in self.script.pop(at).items():
                setattr(self, name, value)

    def servers(self):
        if self.hidden:
            raise OSError("no list")
        return dict(auth=11, world=self.pid, mind=13)

    def players(self):
        if self.mute or self.pid is None:
            raise OSError("no answer")
        return 0

    def say(self, command):
        assert command == "dc test list"
        return self.listed

    def sql(self, database, query):
        assert (database, query) == ("WorldDatabaseInfo", "SELECT name, hash FROM updates"), query
        return self.applied

    def checked(self):
        return self.healthy


class RunningCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root, self.made = Path(temporary.name), records.part("running")
        self.dead, self.refused = records.part("steps").Dead, records.part("approvals").Refused
        self.machine = MadeUpServer(self.root)
        self.said = ""

    def does(self, act, *args):
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                return act(*args)
        finally:
            self.said = out.getvalue()


class LivesTest(RunningCase):
    def up(self):
        return self.does(self.made.up, self.machine, self.machine.wait)

    def stays(self, pid=12):
        return self.does(self.made.stays, self.machine, pid, START, self.machine.wait)

    def test_it_is_up_as_soon_as_it_answers(self):
        self.machine.mute, self.machine.script = True, {300: dict(mute=False)}
        self.assertEqual(self.up(), 12)
        self.assertLess(self.machine.clock, START + 330)

    def test_a_list_that_cannot_be_read_is_asked_again(self):
        self.machine.hidden, self.machine.script = True, {60: dict(hidden=False)}
        self.assertEqual(self.up(), 12)

    def test_a_server_that_isn_t_there_after_ten_minutes_is_dead_and_one_that_can_t_be_seen_isn_t(self):
        """Only a clear look takes a release back."""
        for change, dead in ((dict(pid=None), True), (dict(mute=True), False), (dict(hidden=True), False)):
            with self.subTest(change=change):
                self.setUp()
                vars(self.machine).update(change)
                with self.assertRaisesRegex(self.refused, "the new server .*10 minutes") as raised:
                    self.up()
                self.assertEqual(isinstance(raised.exception, self.dead), dead)
                self.assertAlmostEqual(self.machine.clock, START + 600, delta=20)

    def test_the_old_server_is_called_the_old_one(self):
        self.does(self.made.up, self.machine, self.machine.wait, "the old server")
        self.assertIn("the old server answers", self.said)

    def test_it_has_to_stay_the_same_process_for_fifteen_minutes(self):
        self.stays()
        self.assertGreaterEqual(self.machine.clock, START + 900)
        self.setUp()
        self.machine.script = {360: dict(pid=None)}
        with self.assertRaisesRegex(self.dead, "after 6 minutes"):
            self.stays()

    def test_another_server_in_its_place_is_the_pm_s(self):
        """Somebody started it, and may be on it already. Taking the release back would stop it."""
        self.machine.script = {360: dict(pid=99)}
        with self.assertRaisesRegex(self.refused, "is gone after 6 minutes, another one runs .pid 99.") as raised:
            self.stays()
        self.assertNotIsInstance(raised.exception, self.dead)

    def test_one_look_that_fails_kills_nobody_but_the_last_one_has_to_see_it(self):
        self.machine.script = {300: dict(hidden=True, mute=True), 360: dict(hidden=False, mute=False)}
        self.stays()
        for change in (dict(hidden=True), dict(mute=True)):
            with self.subTest(change=change):
                self.setUp()
                self.machine.script = {600: change}
                with self.assertRaises(self.refused) as raised:
                    self.stays()
                self.assertNotIsInstance(raised.exception, self.dead)
                self.assertLess(self.machine.clock, START + 1300)  # it doesn't wait for ever


class PlayedTest(RunningCase):
    """The look at a release without a build: the program is the one from before, and its process a new one."""
    def setUp(self):
        super().setUp()
        (bin_ := self.machine.binaries).mkdir()
        (bin_ / "worldserver.exe").write_bytes(b"the same")
        (bin_ / "Server.log").write_text(f"{READY}\n", encoding="utf-8")
        self.exe, self.began, self.other = hashlib.sha256(b"the same").hexdigest(), START + 5, []
        self.machine.began = lambda pid: self.began if pid == 12 else None
        self.assertTrue(hasattr(self.made, "PLAYED"), "there is no look for it")

    def reasons(self):
        played = self.made.Played(since=START, exe=self.exe, keys=["Made.Up"], rows_left=lambda: 0,
                                  maps=lambda: self.other, boot=list, health=self.machine.checked, key="sc",
                                  map_id=725)
        return self.does(self.made.look, self.machine, played, self.made.PLAYED)

    def test_it_passes_every_check_of_its_own(self):
        self.assertEqual(self.reasons(), [])
        for name in ("program", "config", "rows", "maps", "boot", "listed", "health"):
            self.assertRegex(self.said, rf"(?m)^  {name}: ok")
        self.assertNotRegex(self.said, r"(?m)^  (?:code|sql):")

    def test_another_program_or_a_process_from_before_is_named(self):
        self.exe = "0" * 64
        self.assertRegex("\n".join(self.reasons()), "program: worldserver.exe isn't the one that the release before")
        for began in (START - 60, None):
            with self.subTest(began=began):
                self.exe, self.began = hashlib.sha256(b"the same").hexdigest(), began
                self.assertRegex("\n".join(self.reasons()), "program: the server .pid 12. isn't from this release")

    def test_a_map_file_that_isn_t_the_played_one_is_named(self):
        self.other = ["maps/7250101.map isn't the played one"]
        self.assertEqual(self.reasons(), ["maps: maps/7250101.map isn't the played one"])


class JudgedTest(RunningCase):
    """Each check on its own: what it accepts, and what it names."""

    def setUp(self):
        super().setUp()
        (bin_ := self.machine.binaries).mkdir()
        (bin_ / "worldserver.exe").write_bytes(b"new")
        self.log, self.made_at = [READY, "2026-12-31 07:00:01 all is well"], 60
        self.trees, self.left = {"mod-a": "1" * 40, "mod-b": "2" * 40}, 0
        self.found, self.boot, self.dungeon = dict(self.trees), list, ("brc", 645)

    def reasons(self, only: str) -> str:
        (self.machine.binaries / "Server.log").write_text("\n".join([*self.log, ""]), encoding="utf-8")
        os.utime(self.machine.binaries / "worldserver.exe", (START + self.made_at,) * 2)
        key, on_map = self.dungeon
        judged = self.made.Judged(since=START, trees=self.trees, tree_of=self.found.get, keys=["Made.Up", "Made.Too"],
                                  sql={"items_a.sql": SHA}, rows_left=lambda: self.left, health=self.machine.checked,
                                  boot=self.boot, key=key, map_id=on_map)
        found = self.does(self.made.look, self.machine, judged)
        self.assertEqual({why.split(":")[0] for why in found} - {only}, set(), found)
        return "\n".join(found)

    def test_the_judged_server_passes_every_check(self):
        self.assertEqual(self.reasons(""), "")
        for name in ("code", "config", "sql", "rows", "boot", "listed", "health"):
            self.assertRegex(self.said, rf"(?m)^  {name}: ok")

    def test_another_tree_or_an_old_program_is_not_the_judged_code(self):
        self.found["mod-b"] = "3" * 40
        self.assertRegex(self.reasons("code"), "mod-b")
        self.found["mod-b"] = None
        self.assertRegex(self.reasons("code"), "mod-b")
        self.found, self.made_at = dict(self.trees), -5
        self.assertRegex(self.reasons("code"), "older than this release")

    def test_a_key_that_fell_back_to_its_default_is_named(self):
        for line in ('> Config: Missing property Made.Up in config file worldserver.conf, add "Made.Up = 1" to it',
                     "> Config: Bad value defined for name 'Made.Up', going to use '1' instead"):
            with self.subTest(line=line):
                self.setUp()
                self.log += [line, line.replace("Made.Up", "Another.Key")]
                self.assertRegex(why := self.reasons("config"), "Made.Up")
                self.assertNotIn("Another.Key", why)

    def test_a_line_about_a_key_that_was_cut_is_named_beside_a_whole_one(self):
        self.log.append("> Config: Found config value '1' from environment variable 'AC_ANOTHER_KEY'.")
        self.log.append("> Config: Missing property Another.Key in config file worldserver.conf, add it")
        self.assertEqual(self.reasons("config"), "")
        for line in ("> Config: Missing property Made.U", "> Config: Bad value defined for name 'Made.Up", "> Config:"):
            with self.subTest(line=line):
                self.log.append(line)
                self.assertRegex(self.reasons("config"), "can't be read: > Config:")
                self.log.pop()

    def test_a_log_without_the_world_s_own_line_proves_nothing(self):
        """The core writes that line and its complaints about a key through one logger."""
        self.log = ["something else"]
        self.assertRegex(self.reasons("config"), "World Initialized")

    def test_an_item_file_that_was_not_applied_as_it_is_is_named(self):
        for applied in ([], [["items_a.sql", "C" * 40]]):
            with self.subTest(applied=applied):
                self.machine.applied = applied
                self.assertRegex(self.reasons("sql"), "items_a.sql")

    def test_rows_that_differ_are_named(self):
        self.left = 3
        self.assertRegex(self.reasons("rows"), "3 statements")

    def test_a_list_without_the_dungeon_is_named(self):
        for listed in ("", LISTED.replace("map 645", "map 646"), LISTED.replace("  brc ", "  brcx "),
                       LISTED.replace("Supported test dungeons", "Nothing")):
            with self.subTest(listed=listed):
                self.machine.listed = listed
                self.assertRegex(self.reasons("listed"), "brc")

    def test_the_list_s_own_name_of_a_dungeon_is_looked_for(self):
        """dungeon-clear calls the Stonecore otherwise than the dojo, whose key is what a report names."""
        self.dungeon = ("sc", 725)
        self.assertEqual(self.reasons("listed"), "")
        self.machine.listed = LISTED.replace("  stonecore ", "  sc ")
        self.assertRegex(self.reasons("listed"), "doesn't name stonecore on map 725")

    def test_every_dungeon_is_called_as_the_dojo_calls_it_there(self):
        names = getattr(records.part("dungeons"), "LISTED", {})
        self.assertEqual({key: names.get(key, key) for key in records.part("dungeons").DUNGEONS},
                         {key: sets.TABLES[key].token or key for key in records.part("dungeons").DUNGEONS})

    def test_a_health_line_that_live_did_not_have_is_named(self):
        self.machine.healthy = (1, "ok   mind: runs\nFAIL bridge: down\nFAIL realm screen: the blocklist is empty\n")
        self.assertRegex(why := self.reasons("health"), "bridge: down")
        self.assertNotIn("blocklist", why)
        known = "ok   mind: runs\nFAIL realm screen: the blocklist is empty\n"
        for said in ((1, ""), (0, "no line of its own\n"), (1, "ok   mind: runs\n"), (2, "ok   mind: runs\n"),
                     (1, f"FAI\n{known}"), (1, f"{known}bridge: down\n")):
            with self.subTest(said=said):  # cut off, or it ends otherwise than its lines say
                self.machine.healthy = said
                self.assertTrue(self.reasons("health"))

    def test_a_check_that_cannot_run_is_a_finding(self):
        def gone():
            raise OSError("gone")
        self.machine.checked = gone
        self.assertRegex(self.reasons("health"), "can't be read")

    def test_what_the_judge_says_of_the_start_counts(self):
        self.boot = lambda: ["G1 fail: 2 lines"]
        self.assertRegex(self.reasons("boot"), "G1 fail")


if __name__ == "__main__":
    unittest.main()
