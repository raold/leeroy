"""release_checks/parts.py: the parts of a dungeon go in one after the other and come out again, the newest first. The
installers are made up (release_parts.py) and say what the real ones say."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import release_parts
from release_parts import CREATURES, MAP
import release_records as records

NEEDS = [f"needs {MAP} installed first"]
ALL = ["--revise-scale 0.22 --go", "--revise-exit --go", f"{MAP} --go", f"{CREATURES} --go"]
OUT = [f"{CREATURES} --rollback --go", f"{MAP} --rollback --go", "--revise-exit --rollback --go",
       "--revise-scale 0.22 --rollback --go"]


class PartsTest(unittest.TestCase):
    EVERY, FILES = True, 0

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder, self.said, self.asking = Path(temporary.name), "", False
        self.made, self.refused = records.part("parts"), records.part("approvals").Refused
        self.world = release_parts.install(self.folder, self.FILES)
        self.named = release_parts.named(self.folder, self.EVERY)
        self.played = {part["file"]: hashlib.sha256(self.world["sql"][Path(part["file"]).stem].encode()).hexdigest()
                       for part in self.named}
        self.known, self.run_ = None, release_parts.run

    def ask(self, what: str) -> str:
        """What it refused with; what the installers were asked is in `asked`, and what it answered in `answer`."""
        self.world["history"], self.answer = [], None
        (file := self.folder / "world.json").write_text(json.dumps(self.world), encoding="utf-8")
        parts = self.made.Parts(self.named, self.played, self.folder / "sql", self.run_)
        args = dict(take_out=[lambda: self.asking], check=[self.known]).get(what, [])
        out, why = io.StringIO(), []
        try:
            with contextlib.redirect_stdout(out):
                self.answer = getattr(parts, what)(*args)
        except self.refused as refused:
            why = refused.reasons
        self.world, self.said = json.loads(file.read_text(encoding="utf-8")), out.getvalue()
        return "\n".join(why)

    def went(self) -> list[str]:
        return [asked for asked in self.world["history"] if "--go" in asked]

    def nothing_in(self):
        world = self.world
        self.assertEqual((world["in"], world["copied"], world["scale"], world["exit"], world["pending"],
                          world["scale note"], world["exit note"]), ([], {}, None, False, None, None, None))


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
                             ({"in": [MAP]}, f"{MAP}.sql"), ({"in": [MAP, CREATURES]}, f"{MAP}.sql")):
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
                    self.assertRegex(self.said, "the installer's note on .* is settled")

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
    """The Stonecore brings its map: two packages, and the first one has files."""
    EVERY, FILES = False, 67

    def test_the_files_go_in_with_the_rows_and_come_out_with_them(self):
        self.assertEqual(self.ask("put"), "")
        self.assertEqual(self.world["copied"][MAP], 67)
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in()

    def test_files_that_are_missing_count_as_left(self):
        self.ask("put")
        self.world["copied"][MAP] = 60
        self.ask("left")
        self.assertEqual(self.answer, 7)

    def test_a_copy_that_broke_off_leaves_no_hole_behind(self):
        """Its note is settled by then, so the ledger alone says that it is in."""
        self.world["halfway"] = MAP
        self.assertRegex(self.ask("put"), "did not verify")
        self.assertEqual((self.world["copied"], self.world["pending"]), ({MAP: 66}, None))
        self.assertEqual(self.ask("take_out"), "")
        self.nothing_in()

    def test_a_file_that_would_stay_refuses_unless_another_dungeon_has_it_too(self):
        self.ask("put")
        self.world["shared"] = ["another"]
        self.assertEqual(self.ask("take_out"), "")
        self.setUp()
        self.ask("put")
        self.world["changed"] = 2
        self.assertRegex(self.ask("take_out"), f"{MAP}.sql: 2 of its files were changed since and would stay")
        self.assertEqual(self.world["in"], [MAP])  # the creatures are out already, and the same command goes on


if __name__ == "__main__":
    unittest.main()
