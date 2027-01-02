"""release_checks/parts.py: the parts of a dungeon go in one after the other and come out again, the newest first. The
installers are made up (release_parts.py) and say what the real ones say."""
from __future__ import annotations

import contextlib
import hashlib
import inspect
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import release_parts
from release_parts import CREATURES, MAP, noted
import release_records as records

NEEDS = [f"needs {MAP} installed first"]
ALL = ["--revise-scale 0.22 --go", "--revise-exit --go", f"{MAP} --go", f"{CREATURES} --go"]
OUT = [f"{CREATURES} --rollback --go", f"{MAP} --rollback --go", "--revise-exit --rollback --go",
       "--revise-scale 0.22 --rollback --go"]


class PartsTest(unittest.TestCase):
    EVERY, FILES = True, {}

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder, self.said, self.asking = Path(temporary.name), "", False
        self.made, self.refused = records.part("parts"), records.part("approvals").Refused
        self.world, self.live = release_parts.install(self.folder), self.folder / "live"
        for name, text in self.FILES.items():
            self.write(self.folder / "data" / name, text)
        self.named = release_parts.named(self.folder, self.EVERY)
        self.played = {part["file"]: hashlib.sha256(self.world["sql"][Path(part["file"]).stem].encode()).hexdigest()
                       for part in self.named}
        self.known, self.run_, self.more = None, release_parts.run, {}

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def ask(self, what: str) -> str:
        """What it refused with; what the installers were asked is in `asked`, and what it answered in `answer`."""
        self.world["history"], self.answer = [], None
        (file := self.folder / "world.json").write_text(json.dumps(self.world), encoding="utf-8")
        parts = self.made.Parts(self.named, self.played, self.folder / "sql", self.run_)
        args = dict(take_out=[lambda: self.asking], check=[self.known]).get(what, [])
        out, why = io.StringIO(), []
        try:
            with contextlib.redirect_stdout(out):
                self.answer = getattr(parts, what)(*args, **self.more)
        except self.refused as refused:
            why = refused.reasons
        self.world, self.said = json.loads(file.read_text(encoding="utf-8")), out.getvalue()
        return "\n".join(why)

    def went(self) -> list[str]:
        return [asked for asked in self.world["history"] if "--go" in asked]

    def nothing_in(self):
        world = self.world
        self.assertEqual((world["in"], world["scale"], world["exit"], world["pending"], world.get("scale note"),
                          world["exit note"]), ([], None, False, None, None, None))
        self.assertEqual([path for path, of in world["files"].items() if of["owners"] != ["another"]], [])


class OpenTest(unittest.TestCase):
    """What a system says of a file that an installer has open. A release runs on Windows, and GitHub asks on Linux."""
    def setUp(self):
        self.made = records.part("parts")
        self.waits = self.enterContext(mock.patch.object(records.part("approvals").time, "sleep"))

    def windows(self, *numbers):
        said = [PermissionError(13, "no") if number else None for number in numbers]
        for error, number in zip(said, numbers):
            if number:
                error.winerror = number
        with mock.patch.object(self.made, "fcntl", None):
            return self.made.is_open(mock.Mock(unlink=mock.Mock(side_effect=said)))

    def test_windows_deletes_no_file_that_a_program_has_open(self):
        self.assertTrue(self.windows(*[32] * 5))

    def test_a_scanner_that_has_it_for_a_moment_is_no_installer(self):
        self.assertFalse(self.windows(32, 32, 0))
        self.assertEqual(self.waits.call_count, 2)

    def test_any_other_no_of_windows_is_no_answer(self):
        with self.assertRaises(PermissionError):
            self.windows(*[5] * 5)

    def test_elsewhere_its_lock_tells(self):
        with tempfile.TemporaryDirectory() as folder:
            (path := Path(folder) / "held").touch()
            for error, runs in ((BlockingIOError, True), (None, False)):
                with mock.patch.object(self.made, "fcntl", mock.Mock(
                        LOCK_EX=2, LOCK_NB=4, flock=mock.Mock(side_effect=error))) as system:
                    self.assertIs(self.made.is_open(path), runs)
                    self.assertEqual(system.flock.call_args.args[1], 6)  # without waiting, and beside nobody

    def test_where_none_was_ever_started_none_runs(self):
        self.assertFalse(self.made.is_open(Path(__file__).with_name("no-such-file")))

    def test_the_release_s_own_hand_is_off_it_once_the_installer_has_ended(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.made.holding(path := Path(folder) / "held") as file:
                self.assertEqual(file.read(), b"")
                self.assertTrue(self.made.is_open(path))
            self.assertFalse(self.made.is_open(path))


class CheckTest(PartsTest):
    def test_it_looks_at_every_part_and_changes_nothing(self):
        self.assertEqual(self.ask("look"), "")
        self.assertEqual(self.went(), [])
        self.assertEqual(self.answer, {"spells.sql": [], "exit.sql": [], f"{MAP}.sql": [], f"{CREATURES}.sql": NEEDS})

    def test_what_stands_in_a_later_part_s_way_has_to_be_what_the_copy_said_there(self):
        """It may be that an earlier part isn't in yet. On the copy the part went in all the same."""
        self.assertEqual(self.ask("check"), "")
        self.assertIn(f"{CREATURES}.sql: {NEEDS[0]}", self.said)
        self.known = {"spells.sql": [], "exit.sql": [], f"{MAP}.sql": [], f"{CREATURES}.sql": NEEDS}
        self.assertEqual(self.ask("check"), "")
        self.world["problems"] = {CREATURES: ["no loot 7"]}
        self.assertRegex(self.ask("check"), f"{CREATURES}.sql: no loot 7, which the copy didn't say")
        self.world["problems"] = {"exit": ["drift: live is not what it installed"]}
        self.assertRegex(self.ask("check"), "exit.sql: drift: live is not .*, which the copy didn't say")
        self.known["spells.sql"] = self.world["problems"]["exit"]  # another part's words on the copy are no excuse
        self.assertRegex(self.ask("check"), "exit.sql: drift: live is not .*, which the copy didn't say")
        self.world["problems"], self.world["needs"] = {}, {}
        self.assertEqual(self.ask("check"), "")  # fewer are no harm
        self.world["drift"] = "; DRIFT: spells [5] hold a value that is neither the one before nor the new one"
        self.assertRegex(self.ask("check"), "spells.sql: DRIFT: spells .5. hold")

    def test_another_file_than_the_played_one_refuses(self):
        for part in self.named:
            with self.subTest(part=part["file"]):
                self.setUp()
                self.world["sql"][Path(part["file"]).stem] += "one more row\n"
                for what in ("look", "check", "put"):
                    self.assertRegex(self.ask(what), f"{part['file']}: .*not the played")

    def test_a_report_on_other_files_refuses(self):
        whole = self.played
        for played in ({}, None, {name: sha for name, sha in whole.items() if name != "exit.sql"},
                       dict(whole, **{"more.sql": "0" * 64})):
            with self.subTest(played=played):
                self.played = played
                for what in ("look", "put"):
                    self.assertRegex(self.ask(what), "the report names other files")
                    self.assertEqual(self.went(), [])

    def test_a_part_that_is_in_already_refuses(self):
        for change, name in ((dict(scale="0.22"), "spells.sql"), (dict(exit=True), "exit.sql"),
                             ({"in": [MAP], "rows": noted(MAP)}, f"{MAP}.sql"),
                             ({"in": [MAP, CREATURES], "rows": noted(MAP, CREATURES)}, f"{MAP}.sql")):
            with self.subTest(change=change):
                self.setUp()
                self.world.update(change)
                for what in ("look", "check", "put"):
                    self.assertRegex(self.ask(what), f"{name}: it is in already")
                    self.assertEqual(self.went(), [])

    def test_an_open_note_a_conflict_or_a_ledger_that_can_t_be_read_refuses(self):
        for change, why in (({"pending": dict(slug="another", ts="then")}, "another.*isn't settled"),
                            ({"scale note": "waiting"}, "spells.sql.*isn't settled"),
                            ({"scale note": "applied"}, "spells.sql.*isn't settled"),
                            ({"exit note": "waiting"}, "exit.sql.*isn't settled"),
                            ({"conflicts": 2}, "CONFLICT 2"), ({"mute": True}, "ledger can't be read")):
            with self.subTest(change=change):
                self.setUp()
                self.world.update(change)
                for what in ("look", "check", "put"):
                    self.assertRegex(self.ask(what), why)
                    self.assertEqual(self.went(), [])

    def test_an_answer_in_other_words_refuses(self):
        for name, old, new in (("package", 'print(f"CONFLICT', 'print("CONFLICT 3")\nprint(f"CONFLICT'),
                               ("package", "dry run: would", "would"), ("package", "problems: {", "problem: {"),
                               ("package", "server data: none", "data: none"),
                               ("scale", "cells to UPDATE", "cells"), ("scale", 'print("dry run', 'print("wet run'),
                               ("exit", "dry run: would", "would"), ("exit", "no revise applied", "nothing applied")):
            with self.subTest(name=name, new=new):
                self.setUp()
                script = self.folder / f"{name}.py"
                self.assertEqual((text := script.read_text(encoding="utf-8")).count(old), 1, old)
                script.write_text(text.replace(old, new), encoding="utf-8")
                self.assertTrue(self.ask("look"))

    def test_a_list_that_is_damaged_refuses_like_any_other_answer(self):
        """Python's own error for it is none that a release takes anything back for."""
        self.ask("put")
        for what, old in (("left", "problems: none"), ("take_out", "  kept: none")):
            for new in ("[creature 7]", "['a', (]", "[creature]"):
                with self.subTest(what=what, new=new):
                    self.run_ = lambda argv, old=old, new=new, **how: self.says(
                        release_parts.run(argv, **how), old, old.replace("none", new))
                    try:
                        why = self.ask(what)
                    except SyntaxError as error:
                        self.fail(f"it gets through as {error!r}")
                    self.assertRegex(why, "its installer says something else than it used to")

    def says(self, said, old, new):
        return subprocess.CompletedProcess(said.args, said.returncode, said.stdout.replace(old, new), said.stderr)


class PutTest(PartsTest):
    def test_each_installer_is_a_program_of_its_own(self):
        self.run_ = subprocess.run
        self.assertEqual(self.ask("put"), "")
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in()
        self.world["fails"] = "scale"
        self.assertRegex(self.ask("put"), "spells.sql: --revise-scale 0.22 --go: mysql.exe failed: a deadlock")

    def test_every_part_goes_in_after_the_ones_that_it_needs_and_leaves_nothing(self):
        self.assertEqual(self.ask("put"), "")
        self.assertEqual(self.went(), ALL)
        self.assertEqual((self.world["scale"], self.world["exit"], self.world["in"]), ("0.22", True, [MAP, CREATURES]))
        self.assertEqual((self.ask("left"), self.answer), ("", 0))
        self.world["in"], self.world["scale"] = [MAP], None
        self.ask("left")
        self.assertEqual(self.answer, 56)

    def test_a_part_that_changes_while_the_ones_before_go_in_refuses(self):
        script = self.folder / "exit.py"
        script.write_text(script.read_text(encoding="utf-8").replace(
            'world["exit"] = not back', f'world["exit"] = not back\nworld["sql"]["{CREATURES}"] += "late"'),
            encoding="utf-8")
        self.assertRegex(self.ask("put"), f"{CREATURES}.sql: .*not the played")
        self.assertEqual(self.went(), ALL[:3])

    def test_one_that_is_in_and_still_says_what_is_in_its_way_refuses(self):
        script = self.folder / "exit.py"
        script.write_text(script.read_text(encoding="utf-8").replace(
            '; nothing to do")', '; nothing to do")\n    print("--go would refuse: a way is missing")'),
            encoding="utf-8")
        self.assertRegex(self.ask("put"), "exit.sql: it said nothing, but there is 0 left to do; a way is missing")
        self.assertEqual(self.went(), ALL[:2])

    def test_a_go_that_fails_or_does_nothing_refuses(self):
        for n, name in enumerate(("scale", "exit", MAP, CREATURES)):
            with self.subTest(name=name):
                self.setUp()
                self.world["fails"] = name
                self.assertRegex(self.ask("put"), "a deadlock")
                self.assertEqual(self.went(), ALL[:n + 1])
        self.setUp()
        self.world["lazy"] = True
        self.assertRegex(self.ask("put"), f"{MAP}.sql: .*1 left")


class TakeOutTest(PartsTest):
    def test_all_come_out_the_newest_first_and_once_more_is_no_harm(self):
        self.ask("put")
        self.assertEqual(self.ask("take_out"), "")
        self.assertEqual(self.went(), OUT)
        self.nothing_in()
        self.assertEqual(self.ask("take_out"), "")
        self.assertEqual(self.went(), [])

    def test_the_spells_or_the_map_are_never_taken_out_whole(self):
        """Without its own words the same command takes out all that live had before this release."""
        self.ask("put")
        self.ask("take_out")
        self.assertFalse([asked for asked in self.world["history"] if asked.startswith("--rollback")])

    def test_what_was_put_in_before_one_failed_comes_out(self):
        for name in ("scale", "exit", MAP, CREATURES):
            with self.subTest(name=name):
                self.setUp()
                self.world["fails"] = name
                self.ask("put")
                self.assertEqual(self.ask("take_out"), "")
                self.nothing_in()

    def test_a_part_that_was_cut_off_is_settled_first(self):
        for name in ("scale", "exit", MAP, CREATURES):
            for how in ("waiting", "applied"):  # its rows never went in, or they did and nobody noted it
                with self.subTest(name=name, how=how):
                    self.setUp()
                    self.world.update({"cut": name, "cut as": how})
                    self.ask("put")
                    self.assertEqual(self.ask("take_out"), "")
                    self.nothing_in()
                    was = "was done" if how == "applied" or name in (MAP, CREATURES) else "was not done"
                    self.assertRegex(self.said, f"the installer's note on .* is settled: what it had .* {was}\n")

    def test_one_that_was_cut_off_in_its_way_back_goes_on_from_there(self):
        """The same installers settle that note, and by then the rows may be out or still in."""
        for name in ("scale", "exit", CREATURES):
            for how in ("waiting", "applied"):
                with self.subTest(name=name, how=how):
                    self.setUp()
                    self.ask("put")
                    self.world.update({"cut": name, "cut as": how} if name != CREATURES else {"cut back": name})
                    self.assertTrue(self.ask("take_out"))
                    self.assertEqual(self.ask("take_out"), "")
                    self.nothing_in()
                    self.assertNotIn("its rows had gone in", self.said)  # they had gone out, if anything

    def test_no_note_is_settled_while_mysql_may_still_put_its_rows_in(self):
        for name in ("scale", "exit", CREATURES):
            with self.subTest(name=name):
                self.setUp()
                self.world["cut"], self.asking = name, True
                self.ask("put")
                self.assertRegex(self.ask("take_out"), "a mysql.exe still runs.*once it has ended")
                self.assertEqual(self.went(), [])

    def test_another_dungeon_s_note_is_not_settled_here(self):
        self.ask("put")
        self.world["pending"] = dict(slug="another", ts="then")
        self.assertRegex(self.ask("take_out"), "another.*isn't settled")
        self.assertEqual(self.went(), [])

    def test_a_row_that_would_stay_refuses_unless_another_dungeon_has_it_too(self):
        self.ask("put")
        self.world["kept"] = ["creature 7 (changed since install: name)"]
        self.assertRegex(self.ask("take_out"), "creature 7")
        self.assertEqual(self.went(), [])
        self.world["kept"] = ["spell_dbc 5 (shared with ['another'])", "creature 7 (gone already)"]
        self.assertEqual(self.ask("take_out"), "")
        self.assertIn("spell_dbc 5", self.said)

    def test_a_scale_that_somebody_changed_since_refuses(self):
        self.ask("put")
        self.world["drift"] = "; DRIFT: spells [5] hold a value that is neither the one before nor the new one"
        self.assertRegex(self.ask("take_out"), "DRIFT: spells .5.")
        self.assertEqual(self.world["scale"], "0.22")

    def test_a_way_back_that_does_nothing_refuses(self):
        self.ask("put")
        self.world["stuck"] = True
        self.assertRegex(self.ask("take_out"), f"{CREATURES}.sql: .*still in")

    def test_characters_that_a_dead_server_left_online_are_named(self):
        self.ask("put")
        self.world["online"] = True
        self.assertRegex(self.ask("take_out"), "(?s)the owner is online.*a server that died leaves them")


class MapFilesTest(PartsTest):
    """The Stonecore brings its map: two packages, and the first one has files. Another dungeon may have one of them."""
    EVERY, LAST = False, "vmaps/Barrel.m2.vmo"
    FILES = {"maps/7250101.map": "ground", "maps/7250102.map": "more ground", "vmaps/725.vmtree": "a tree",
             LAST: "a barrel"}

    def there(self):
        return sorted(path.relative_to(self.live).as_posix() for path in self.live.rglob("*") if path.is_file())

    def nothing_in(self, *stays):
        super().nothing_in()
        self.assertEqual(self.there(), sorted(stays))

    def another_s(self):
        """The last of the files came with another dungeon."""
        self.write(path := self.live / self.LAST, self.FILES[self.LAST])
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        self.world["files"] = {str(path): dict(sha256=sha, owners=["another"])}
        return str(path)

    def test_the_files_go_in_with_the_rows_and_come_out_with_them(self):
        self.assertEqual(self.ask("put"), "")
        self.assertEqual(self.there(), sorted(self.FILES))
        self.assertEqual((self.ask("left"), self.answer), ("", 0))
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in()

    def test_files_that_are_missing_count_as_left(self):
        self.ask("put")
        for name in list(self.FILES)[1:3]:
            (self.live / name).unlink()
        self.assertEqual((self.ask("left"), self.answer), ("", 2))

    def test_a_copy_that_broke_off_leaves_no_hole_behind(self):
        """Its note is settled by then, and the record names a file that isn't there: that comes before the copying."""
        for name in self.FILES:
            with self.subTest(name=name):
                self.setUp()
                self.world["halfway"] = Path(name).name
                self.assertRegex(self.ask("put"), "No space left")
                self.assertIn(str(self.live / name), self.world["files"])
                self.assertFalse((self.live / name).exists())
                self.assertEqual(self.ask("take_out"), "")
                self.nothing_in(f"{name}.cata-tmp")

    def test_a_way_back_that_broke_off_goes_on_with_the_same_command(self):
        """The rows are gone by then and half of the files, and the record still names them all."""
        self.ask("put")
        self.world["cut back"] = MAP
        self.assertRegex(self.ask("take_out"), "KeyboardInterrupt")
        self.assertEqual((self.world["in"], len(self.there()), len(self.world["files"])), ([], 2, 4))
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in()

    def test_a_file_that_somebody_changed_since_refuses_by_its_name(self):
        self.ask("put")
        self.write(self.live / "maps/7250101.map", "another ground")
        (self.live / "maps/7250102.map").unlink()  # nobody has to keep that one
        why = self.ask("take_out")
        self.assertRegex(why, f"{MAP}.sql: .*7250101.map was changed since and would stay: if nobody needs it as it "
                              "is, delete it, then the same command")
        self.assertNotIn("7250102", why)
        self.assertEqual((self.world["in"], self.went()), ([MAP, CREATURES], []))  # before anything goes out
        (self.live / "maps/7250101.map").unlink()
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in()

    def test_one_that_nobody_has_read_yet_goes_by_itself(self):
        """Before a note is settled, too: that may be done by another install, which would meet it as a CONFLICT."""
        self.assertIn("torn", inspect.signature(self.made.Parts.take_out).parameters, "nobody tells it which those are")
        for name, goes in (("maps/7250101.map", True), ("maps/7250102.map", False)):
            with self.subTest(name=name):
                self.setUp()
                self.ask("put")
                self.write(self.live / name, "half a ground")
                self.world.update(pending=dict(slug=MAP, ts="then"), live=True)
                self.more = dict(torn=lambda path: path == self.live / "maps/7250101.map")
                why = self.ask("take_out")
                self.assertEqual(why == "", goes, why)
                self.assertEqual(f"{name} goes: " in self.said.replace("\\", "/"), goes)
                if goes:
                    self.nothing_in()

    def test_a_note_whose_files_can_t_be_copied_is_settled_all_the_same(self):
        """The installer copies them again, and only then deletes them: on a full disk that fails after the note."""
        self.world["cut"] = MAP
        self.ask("put")
        self.world["halfway"] = "7250102.map"
        self.assertRegex(self.ask("take_out"), "(?s)No space left.*the note may be settled by now.*the same command")
        self.assertEqual((self.world["pending"], self.world["in"]), (None, [MAP]))
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in("maps/7250102.map.cata-tmp")

    def test_one_that_another_dungeon_has_too_stays(self):
        path = self.another_s()
        self.assertEqual(self.ask("put"), "")
        self.assertEqual(self.world["files"][path]["owners"], ["another", MAP])
        self.assertEqual((self.ask("left"), self.answer), ("", 0))
        self.assertEqual(self.ask("take_out"), "")
        self.assertIn("1 files that another dungeon has too", self.said)
        self.nothing_in(self.LAST)
        self.assertEqual(self.world["files"][path]["owners"], ["another"])

    def test_what_became_of_another_dungeon_s_file_is_not_asked_here(self):
        """This way back leaves it, whatever is in it."""
        self.another_s()
        self.ask("put")
        self.write(self.live / self.LAST, "another barrel")
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in(self.LAST)

    def test_one_that_isn_t_noted_as_this_dungeon_s_as_well_counts_as_left(self):
        """Every new file is there, and the install broke off right before that note."""
        self.another_s()
        self.world["halfway"] = Path(self.LAST).name
        self.assertRegex(self.ask("put"), "KeyboardInterrupt")
        self.assertEqual(self.there(), sorted(self.FILES))
        self.assertEqual((self.ask("left"), self.answer), ("", 2))  # that one, and the creatures' rows
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in(self.LAST)

    def test_one_that_was_there_before_and_is_in_no_record_is_no_hindrance(self):
        """On the copy of the proof it is so for each that another dungeon has: the record names it by its place on
        live. No install makes it this dungeon's, so it must not count as left."""
        self.write(self.live / self.LAST, self.FILES[self.LAST])
        self.assertEqual(self.ask("put"), "")
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in(self.LAST)

    def test_another_file_in_its_place_refuses_before_anything_goes_in(self):
        self.write(self.live / self.LAST, "another barrel")
        for what in ("look", "put"):
            self.assertRegex(self.ask(what), "CONFLICT 1")
            self.assertEqual(self.went(), [])


if __name__ == "__main__":
    unittest.main()
