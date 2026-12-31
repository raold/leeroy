"""What a release leaves behind if it is stopped inside a step, and that `back` finds its way from there. It runs on the
made-up installation of test_ac_release_judged.py."""
from __future__ import annotations

import json
from pathlib import Path
import unittest
from unittest import mock

from test_ac_release_judged import ReleaseCase
from test_release_rows import CREATURES


class Killed(BaseException):
    """The process ends here."""


class StoppedCase(ReleaseCase):
    def killed(self, command="go"):
        with self.assertRaises(Killed):
            self.run_(command)
        self.another_process()

    def another_process(self, folder: str | None = None):
        """Whatever it knows is in its folder."""
        self.out = self.out.with_name(folder or self.out.name)
        self.release = self.judged.Release(self.machine, self.out, self.release.args, self.machine.wait)


class EditsTest(StoppedCase):
    """The owner's edits: a set of copies that hasn't come home whole is never passed over for a newer one."""
    def stops(self, module, name: str, *, after=False):
        """The process ends as this is called, or right after it has done its work."""
        real = getattr(module, name)

        def stop(*args):
            if after:
                real(*args)
            raise Killed
        return mock.patch.object(module, name, stop)

    def test_a_file_that_is_saved_as_they_come_home_keeps_them_from_being_called_home(self):
        self.patch(self.judged.running, "stays",
                   lambda *_: self.write(self.root / "mind/other.py", "saved during the release\n"))
        self.run_(refuses="edits home: mind/other.py was edited since")
        self.another_process()
        said = self.run_("back", refuses="taking edits home back: mind/other.py was edited since")
        self.assertNotIn("\nback: ", said)
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "new binary")
        self.assertEqual((self.root / "mind/other.py").read_text(), "saved during the release\n")
        (self.root / "mind/other.py").rename(self.root.parent / "other.py")
        self.assertIn("every file of edits-1 is as it was set aside", self.run_("back"))
        self.untouched(restarted=True)

    def test_a_kill_as_they_come_home_loses_none_of_them(self):
        edits, replace = self.judged.edits, self.judged.edits.os.replace

        def first(old, new):
            replace(old, new)
            if Path(new).name == "app.py":
                raise Killed
        for name, stops in (("before", self.stops(edits, "back")), ("after", self.stops(edits, "back", after=True)),
                            ("one of two", mock.patch.object(edits.os, "replace", first))):
            with self.subTest(name=name):
                self.setUp()
                with stops:
                    self.killed()
                self.run_("back")
                self.untouched(restarted=True)
                self.doCleanups()

    def test_a_locked_file_as_they_come_home_loses_none_of_them(self):
        replace, held = self.judged.edits.os.replace, []

        def locked(old, new):
            if Path(new).name == "new.py" and not held:
                held.append(new)
                raise PermissionError(13, "in use by another program", str(new))
            return replace(old, new)
        with mock.patch.object(self.judged.edits.os, "replace", locked):
            self.run_(refuses="edits home: PermissionError")
        self.assertEqual((self.root / "mind/app.py").read_text(), "the owner's\n")
        self.another_process()
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_kill_in_the_way_back_loses_none_of_them(self):
        edits = self.judged.edits
        for name, stops in (("as they are set aside", self.stops(edits.shutil, "copyfile")),
                            ("behind the stash", self.stops(edits, "aside", after=True)),
                            ("as they come home", self.stops(edits, "back"))):
            with self.subTest(name=name):
                self.setUp()
                self.run_()
                with stops:
                    self.killed("back")
                self.run_("back")
                self.untouched(restarted=True)
                self.doCleanups()

    def test_what_was_edited_after_they_had_come_home_comes_back_and_is_named(self):
        self.run_()
        self.write(self.root / "mind/app.py", "the owner's newer\n")
        said = self.run_("back")
        self.assertEqual((self.root / "mind/app.py").read_text(), "the owner's newer\n")
        self.assertRegex(said, "edited since they came home, so not as in edits-1: mind/app.py")
        self.assertNotIn("every file of edits-1 is as", said)

    def test_no_other_release_begins_while_a_folder_holds_them(self):
        """It would set nothing aside, and say at its end that they are there."""
        with self.stops(self.judged.imported, "bring"):
            self.killed()
        first = self.out
        for command in ("check", "go"):
            with self.subTest(command=command):
                self.another_process(f"another-{command}")
                self.run_(command, refuses="report: .*judged-1.*edits-1 holds the owner's edits(.|\n)* back --go "
                                           ".*judged-1")
        self.another_process(first.name)
        self.run_("back")
        self.untouched(restarted=False)
        self.another_process("another")
        self.run_("check")

    def test_edits_that_a_person_brought_home_hold_up_no_other_release(self):
        with self.stops(self.judged.edits, "back"):
            self.killed()
        self.assertEqual(self.judged.edits.main(["back", "--root", str(self.root), "--out",
                                                 str(self.out / "edits-1")]), 0)
        self.another_process("another")
        self.release._held()


class InsideTest(StoppedCase):
    """A step that ends in its middle, by itself or with its process."""
    def test_rows_that_mysql_refused_or_that_were_cut_short_come_out(self):
        for how in ("fails", "cut"):
            with self.subTest(how=how):
                self.setUp()
                self.world[how] = CREATURES
                self.installer.with_name("world.json").write_text(json.dumps(self.world), encoding="utf-8")
                self.run_(refuses=f"rows: {CREATURES} --go: (.|\n)*everything before it was taken back")
                self.untouched(restarted=True)
                self.doCleanups()


if __name__ == "__main__":
    unittest.main()
