"""The live configs' new keys for a judged dungeon's release, on made-up configs and the made-up build of the import."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

from test_ac_release_import import Judged, load

ITEMS = "Playerbots.UnobtainableItems = "
TOOL = '''import pathlib, sys
path = pathlib.Path(sys.argv[1])
raw = path.read_bytes()
path.with_name(path.name + ".bak").write_bytes(raw)
path.write_bytes(raw.replace(b"= 1,2,3", b"= 3").replace(*[word.encode() for word in sys.argv[2:4]]))
'''


class ConfigTest(Judged):
    def setUp(self):
        super().setUp()
        self.config = load("ac-release-config")
        self.modules = self.bin / "configs/modules"
        self.bots, self.clear = self.modules / "playerbots.conf", self.modules / "mod_dungeon_clear.conf"
        self.leeroy = self.modules / "mod_leeroy.conf"
        self.put(self.bots, "[worldserver]\r\n# note \u00fc\r\nPlayerbots.Old = 7\r\n"
                            f"{ITEMS}1,2,3\r\n#Playerbots.New = 0")
        self.put(self.clear, "[worldserver]\nDungeonClear.SmartRest = 1\nDungeonClear.RestManaPct = 0\n")
        self.put(self.leeroy, "[worldserver]\nLeeroy.Old = 1\nLeeroy.DatabaseInfo = \"SECRET_SENTINEL\"\n")
        self.put(self.modules / "individualProgression.conf", "IndividualProgression.Old = 1\n")
        self.write(self.root.parent / "tool.py", TOOL)
        self.settings = self.root.parent / "settings.json"
        self.tool()
        self.before = self.bytes()

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("latin-1"))

    def tool(self, *words):
        self.settings.write_text(json.dumps({"open": [{
            "file": "modules/playerbots.conf", "keys": ["Playerbots.UnobtainableItems"],
            "command": [sys.executable, "-I", str(self.root.parent / "tool.py"), "{file}", *(words or ("x", "x"))]}]}))

    def bytes(self):
        return {path.name: path.read_bytes() for path in self.modules.iterdir()}

    def run_config(self, command, *args, rc=0):
        self.assertIsNotNone(self.config, "there is no such script")
        self.rehearsed()
        args += ("--settings", str(self.settings)) if command == "plan" else ()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                code = self.config.main([command, "--root", str(self.root), "--out", str(self.out), *args])
            except SystemExit as error:  # a word that it doesn't know
                code = error.code
        self.assertEqual(code, rc, out.getvalue())
        self.assertNotIn("SECRET_SENTINEL", out.getvalue())
        self.assertNotIn("t0p", out.getvalue())
        return out.getvalue()

    def refused(self, words, *args):
        self.assertRegex(self.run_config(*args, rc=1), f"REFUSED: .*{words}")

    def test_a_plan_shows_file_old_and_new_value_of_each_key_and_changes_nothing(self):
        said = self.run_config("plan")
        for line in ("modules/playerbots.conf: Playerbots.New: absent -> 1",
                     "modules/playerbots.conf: Playerbots.UnobtainableItems: 1,2,3 -> 3",
                     'modules/mod_dungeon_clear.conf: DungeonClear.Way: absent -> "a b"',
                     "modules/mod_leeroy.conf: Leeroy.BridgeToken: absent -> (not shown)"):
            self.assertIn(line, said.splitlines())
        for word in ("Later", "Old", "RestManaPct", "SmartRest"):
            self.assertNotIn(word, said)
        self.assertEqual(self.bytes(), self.before)

    def test_writing_adds_the_keys_and_leaves_every_other_byte(self):
        self.run_config("plan")
        self.assertRegex(self.run_config("write"), r"(?s)WILL: .+WAY BACK: .+")
        bots = self.before["playerbots.conf"].replace(b"1,2,3", b"3") + b"\r\nPlayerbots.New = 1\r\n"
        self.assertEqual(self.bytes(), {
            "playerbots.conf": bots,
            "mod_dungeon_clear.conf": self.before["mod_dungeon_clear.conf"] + b'DungeonClear.Way = "a b"\n',
            "mod_leeroy.conf": self.before["mod_leeroy.conf"] + b"Leeroy.BridgeToken = t0p\n",
            "individualProgression.conf": self.before["individualProgression.conf"]})
        self.assertIn("already written", self.run_config("write"))

    def test_the_way_back_puts_the_files_themselves_back(self):
        self.run_config("plan")
        self.run_config("write")
        self.run_config("undo")
        self.assertEqual(self.bytes(), self.before)
        self.assertIn("nothing to take back", self.run_config("undo"))

    def test_a_key_that_is_there_with_its_value_stays_and_with_another_refuses(self):
        self.put(self.bots, f"Playerbots.New=1\n{ITEMS}1,2,3\n")
        self.put(self.clear, "DungeonClear.Way = a b\n")
        self.assertNotIn("Playerbots.New", self.run_config("plan"))
        for text, words in (("Playerbots.New = 0\n", "Playerbots.New is there with another value"),
                            ("Playerbots.New = 1\nPlayerbots.New = 1\n", "Playerbots.New stands there 2 times")):
            with self.subTest(words):
                self.out = self.root.parent / words[-7:]
                self.put(self.bots, f"{text}{ITEMS}1,2,3\n")
                self.refused(words, "plan")

    def test_a_secret_s_other_value_isn_t_shown_either(self):
        self.put(self.leeroy, "Leeroy.BridgeToken = SECRET_SENTINEL\n")
        self.refused("Leeroy.BridgeToken is there with another value", "plan")

    def test_the_judged_rest_settings_come_only_when_they_are_asked_for(self):
        said = self.run_config("plan", "--judged-rest")
        self.assertIn("modules/mod_dungeon_clear.conf: DungeonClear.SmartRest: 1 -> 0", said)
        self.assertIn("modules/mod_dungeon_clear.conf: DungeonClear.RestManaPct: 0 -> 65", said)
        self.run_config("write")
        self.assertEqual(self.clear.read_text(), "[worldserver]\nDungeonClear.SmartRest = 0\nDungeonClear.RestManaPct "
                                                 '= 65\nDungeonClear.Way = "a b"\nDungeonClear.RestHealthPct = 55\n')

    def opened(self, refuses=""):
        """The plan of a release without a build, which needs no rehearsal of the import."""
        self.assertTrue(hasattr(self.config, "plan_open"), "nothing plans a release without a build")
        self.out.mkdir(exist_ok=True)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            if refuses:
                with self.assertRaisesRegex(self.config.Refused, refuses):
                    self.config.plan_open(self.root, self.out, self.settings)
            else:
                self.config.plan_open(self.root, self.out, self.settings)
        return out.getvalue()

    def test_without_a_build_only_the_tools_keys_are_planned(self):
        said = self.opened()
        self.assertEqual([line for line in said.splitlines() if " -> " in line],
                         ["modules/playerbots.conf: Playerbots.UnobtainableItems: 1,2,3 -> 3"])
        self.assertEqual(self.bytes(), self.before)
        self.assertEqual(json.loads((self.out / "config.json").read_text())["keys"], ["Playerbots.UnobtainableItems"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.config.write(self.root, self.out)
            self.assertEqual(self.bytes(), {**self.before, "playerbots.conf":
                                            self.before["playerbots.conf"].replace(b"1,2,3", b"3")})
            self.config.undo(self.root, self.out)
        self.assertEqual(self.bytes(), self.before)
        self.opened(refuses="is there already")

    def test_without_a_build_a_tool_that_changes_nothing_refuses_too(self):
        self.write(self.root.parent / "tool.py", "")
        self.opened(refuses="changed nothing")

    def test_live_s_rest_settings_are_compared_with_the_judged_ones(self):
        """A release without a build writes none, so they have to be there already."""
        self.assertTrue(hasattr(self.config, "other_rest"), "nothing compares them")
        for name, repo in self.repos.items():
            self.install(repo, name, 2)  # live runs the build
        self.assertEqual(self.config.other_rest(self.root, self.build),
                         ["DungeonClear.SmartRest is 1, not 0", "DungeonClear.RestManaPct is 0, not 65"])
        self.put(self.clear, "DungeonClear.SmartRest = 0\nDungeonClear.RestManaPct = \"65\"\n")
        self.assertEqual(self.config.other_rest(self.root, self.build), [])  # an absent one is the default
        self.put(self.clear, "DungeonClear.SmartRest = 0\nDungeonClear.RestManaPct = 65\n"
                             "DungeonClear.RestHealthPct = 7\n")
        self.assertEqual(self.config.other_rest(self.root, self.build), ["DungeonClear.RestHealthPct is 7, not 55"])
        self.put(self.clear, "DungeonClear.SmartRest = 1\nDungeonClear.SmartRest = 0\n"
                             "DungeonClear.RestManaPct = 65\n")  # the core takes the first one
        self.assertEqual(self.config.other_rest(self.root, self.build), ["DungeonClear.SmartRest stands there 2 times"])

    def test_a_tool_that_changes_another_line_refuses(self):
        self.tool("Playerbots.Old = 7", "Playerbots.Old = 8")
        self.refused("more than Playerbots.UnobtainableItems", "plan")
        self.tool("# note", "# other")
        self.out = self.root.parent / "again"
        self.refused("more than Playerbots.UnobtainableItems", "plan")
        self.assertEqual(self.bytes(), self.before)

    def test_a_tool_that_fails_or_changes_nothing_refuses(self):
        self.write(self.root.parent / "tool.py", "import sys\nsys.exit('REFUSED: no such dungeon')\n")
        self.refused("no such dungeon", "plan")
        self.write(self.root.parent / "tool.py", "")
        self.out = self.root.parent / "again"
        self.refused("changed nothing", "plan")

    def test_a_config_edited_after_the_plan_refuses_and_after_the_writing_too(self):
        self.refused("no plan", "write")
        self.run_config("plan")
        self.put(self.clear, "newer\n")
        before = self.bytes()
        self.refused("mod_dungeon_clear.conf was edited since", "write")
        self.assertEqual(self.bytes(), before)
        self.put(self.clear, self.before["mod_dungeon_clear.conf"].decode())
        self.run_config("write")
        self.put(self.clear, "newer\n")
        before = self.bytes()
        self.refused("mod_dungeon_clear.conf was edited since", "undo")
        self.assertEqual(self.bytes(), before)

    def test_what_was_never_written_needs_no_way_back(self):
        """Else an edit between the plan and the writing would keep the servers down for good."""
        self.run_config("plan")
        self.put(self.clear, "newer\n")
        self.refused(r"edited since: it has to be as planned or as before, \d.new or \d.old in .*config", "write")
        before = self.bytes()
        self.assertIn("nothing to take back", self.run_config("undo"))
        self.assertEqual(self.bytes(), before)
        self.put(self.clear, self.before["mod_dungeon_clear.conf"].decode())
        self.run_config("write")
        self.put(self.clear, "newer\n")
        self.refused("edited since", "undo")  # now it was written
        self.refused("edited since", "write")
        self.refused("edited since", "undo")  # and it still was, whatever the second one met

    def test_one_that_broke_off_while_it_wrote_has_been_written(self):
        """The next try may refuse for an edit, and that one wrote nothing."""
        self.run_config("plan")
        replace, done = os.replace, []

        def breaks(*args):
            if done:
                raise OSError("the disk is full")
            done.append(replace(*args))
        with mock.patch.object(self.config.os, "replace", breaks):
            self.refused("the disk is full", "write")
        new = self.bytes()
        self.assertEqual(sum(new[name] != of for name, of in self.before.items()), 1)
        self.put(self.leeroy, "newer\n")
        self.refused("mod_leeroy.conf was edited since", "write")
        self.put(self.leeroy, new["mod_leeroy.conf"].decode())
        self.run_config("undo")
        self.assertEqual(self.bytes(), self.before)

    def test_a_folder_that_says_nothing_of_it_may_have_been_written(self):
        """Those of older releases are so, Blackrock's among them."""
        before = self.bytes()
        self.run_config("plan")
        self.run_config("write")
        (self.out / "config" / "state").unlink()
        self.run_config("undo")
        self.assertEqual(self.bytes(), before)

    def test_whether_one_was_edited_is_asked_without_writing(self):
        self.assertTrue(hasattr(self.config, "ready"), "nobody asks it before the servers stop")
        self.run_config("plan")
        for does in ("nothing", "write"):
            if does != "nothing":
                self.run_config(does)
            before = self.bytes()
            with contextlib.redirect_stdout(io.StringIO()):
                self.config.ready(self.root, self.out)
            self.assertEqual(self.bytes(), before)
        self.put(self.clear, "newer\n")
        with self.assertRaisesRegex(self.config.Refused, "mod_dungeon_clear.conf was edited since"):
            self.config.ready(self.root, self.out)

    def test_a_way_back_asks_nothing_of_configs_that_were_never_written(self):
        self.run_config("plan")
        self.put(self.clear, "newer\n")
        self.refused("edited since", "write")
        self.config.ready(self.root, self.out, back=True)
        with self.assertRaisesRegex(self.config.Refused, "mod_dungeon_clear.conf was edited since"):
            self.config.ready(self.root, self.out)

    def test_a_missing_config_or_a_damaged_copy_refuses(self):
        self.run_config("plan")
        copy = next(path for path in (self.out / "config").iterdir() if b"\nLeeroy.BridgeToken" in path.read_bytes())
        copy.write_bytes(b"other\n")
        self.refused("mod_leeroy.conf", "write")
        self.assertEqual(self.bytes(), self.before)
        self.clear.unlink()
        self.out = self.root.parent / "again"
        self.refused("mod_dungeon_clear.conf", "plan")

    def test_patches_that_don_t_lead_to_the_rehearsed_tree_refuse(self):
        self.rehearsed()
        journal = json.loads(self.kept["modules.json"])
        journal["modules"][0]["patches"] = []
        self.kept = {**self.kept, "modules.json": json.dumps(journal)}
        self.refused("another tree than its rehearsal", "plan")

    def test_a_build_without_strand_s_tactics_has_nothing_to_switch_off(self):
        self.refused("the build has no Playerbots.SotaTactics to switch off", "plan", "--strand-off")


class StrandTest(ConfigTest):
    """A build that brings Strand's tactics, which its own default switches on. Until their own test has passed they go
    live switched off."""
    KEYS = {**Judged.KEYS, "mod-playerbots": ["Playerbots.Old = 1", "Playerbots.New = 1\nPlayerbots.SotaTactics = 1",
                                              "Playerbots.Later = 1"]}
    kept = None  # another build than the other tests', so another rehearsal

    def test_the_tactics_go_live_on_or_off_and_the_way_back_knows_both(self):
        for words, value in (((), "1"), (("--strand-off",), "0")):
            with self.subTest(value=value):
                self.out = self.root.parent / f"release-{value}"
                said = self.run_config("plan", *words)
                self.assertIn(f"modules/playerbots.conf: Playerbots.SotaTactics: absent -> {value}", said.splitlines())
                self.run_config("write")
                self.assertIn(f"\nPlayerbots.SotaTactics = {value}\r\n".encode(), self.bytes()["playerbots.conf"])
                self.run_config("undo")
                self.assertEqual(self.bytes(), self.before)

    def test_switched_off_it_has_to_be_off_already_or_absent(self):
        for there, refuses in (("0", False), ("1", True)):
            with self.subTest(there=there):
                self.out = self.root.parent / f"release-{there}"
                self.put(self.bots, f"Playerbots.SotaTactics = {there}\n{ITEMS}1,2,3\n")
                if refuses:
                    self.refused("Playerbots.SotaTactics is there with another value than the one to write, 0", "plan",
                                 "--strand-off")
                else:
                    self.assertNotIn("SotaTactics", self.run_config("plan", "--strand-off"))

    def test_switched_off_by_hand_before_the_build_came_they_go_on_as_well(self):
        self.put(self.bots, f"Playerbots.SotaTactics = 0\n{ITEMS}1,2,3\n")
        self.assertIn("modules/playerbots.conf: Playerbots.SotaTactics: 0 -> 1", self.run_config("plan").splitlines())


class StrandLaterTest(ConfigTest):
    """A later build: live's own code has the tactics and their default already, and the release before this one may
    have left them switched off. Now it rests on their own test, which has passed (Codex and the PM, 2026-12-31)."""
    KEYS = {**Judged.KEYS, "mod-playerbots": ["Playerbots.Old = 1\nPlayerbots.SotaTactics = 1", "Playerbots.New = 1",
                                              "Playerbots.Later = 1"]}
    kept = None
    KEY = "modules/playerbots.conf: Playerbots.SotaTactics"

    def there(self, *lines):
        self.out = self.root.parent / f"release-{len(list(self.root.parent.iterdir()))}"
        self.put(self.bots, "".join(f"{line}\r\n" for line in ("Playerbots.Old = 7", *lines, f"{ITEMS}1,2,3", "#end")))
        self.before = self.bytes()

    def test_switched_off_by_the_release_before_they_go_on_and_the_way_back_knows_it(self):
        for was, *words in (("0",), ("false", "--judged-rest"), ('"No"',)):
            with self.subTest(was=was):
                self.there(f"Playerbots.SotaTactics = {was}")
                said = self.run_config("plan", *words).splitlines()
                self.assertIn(f"{self.KEY}: {was} -> 1", said)
                self.assertIn(f"{self.KEY} was {was}, its test has passed: it takes the build's default again, 1", said)
                self.assertEqual(self.bytes(), self.before)
                self.run_config("write")
                self.assertEqual(self.bytes()["playerbots.conf"], self.before["playerbots.conf"].replace(
                    f"Tactics = {was}".encode(), b"Tactics = 1").replace(b"1,2,3", b"3") + b"Playerbots.New = 1\r\n")
                self.run_config("undo")
                self.assertEqual(self.bytes(), self.before)

    def test_switched_on_already_they_stay_so_without_a_word(self):
        self.there("Playerbots.SotaTactics = 1")
        self.assertNotIn("SotaTactics", self.run_config("plan"))
        self.run_config("write")
        self.assertIn(b"\r\nPlayerbots.SotaTactics = 1\r\n", self.bytes()["playerbots.conf"])

    def test_a_missing_key_is_written_with_the_default(self):
        self.there()
        said = self.run_config("plan")
        self.assertIn(f"{self.KEY}: absent -> 1", said.splitlines())
        self.assertNotIn("its test has passed", said)
        self.run_config("write")
        self.assertIn(b"\r\nPlayerbots.SotaTactics = 1\r\n", self.bytes()["playerbots.conf"])

    def test_a_key_that_is_there_twice_or_says_nothing_known_refuses(self):
        """The game takes every word that it doesn't know for a no, and a person has to see what was meant."""
        for lines, words in ((("0", "0"), "stands there 2 times"), (("1", "1"), "stands there 2 times"),
                             (("2",), "is there with another value than the one to write, 1"),
                             (("",), "is there with another value than the one to write, 1"),
                             (("0 # until its test",), "is there with another value than the one to write, 1")):
            with self.subTest(lines=lines):
                self.there(*(f"Playerbots.SotaTactics = {value}" for value in lines))
                self.refused(f"Playerbots.SotaTactics {words}", "plan")
                self.assertEqual(self.bytes(), self.before)

    def test_without_the_passed_test_all_stays_as_it_was(self):
        self.there("Playerbots.SotaTactics = 0")
        self.assertNotIn("SotaTactics", self.run_config("plan", "--strand-off"))
        self.there("Playerbots.SotaTactics = 1")
        self.refused("Playerbots.SotaTactics is there with another value than the one to write, 0", "plan",
                     "--strand-off")


# The other config's tests are not these ones'.
for _name in [name for name in dir(ConfigTest) if name.startswith("test_")]:
    setattr(StrandTest, _name, None)
    setattr(StrandLaterTest, _name, None)


if __name__ == "__main__":
    unittest.main()
