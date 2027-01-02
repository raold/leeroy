"""What a release leaves behind if it is stopped inside a step, and that `back` finds its way from there. It runs on the
made-up installation of test_ac_release_judged.py."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import test_ac_release_judged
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

    def saves_after_the_rows(self):
        """Somebody saves a file in the live checkout after the stop, so ac-release.sh refuses the checkout."""
        rows = self.release.rows

        def saves():
            rows()
            self.write(self.root / "mind/other.py", "saved during the release\n")
        self.release.rows = saves

    def test_a_file_saved_after_the_stop_doesn_t_keep_the_old_servers_down(self):
        """Everything of theirs is back by then. The mind waits for the owner's edits."""
        self.saves_after_the_rows()
        self.run_(refuses="taking import back: the checkout isn't clean: mind/other.py")
        self.assertRegex(self.said, "the old servers run again.*the mind stays down until the owner's edits are home")
        now = self.machine.servers()
        self.assertEqual({name for name, pid in now.items() if pid}, {"auth", "world"})
        self.assertEqual(self.looks, [{}])  # at the stop, with the mind up
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "old binary")
        (self.root / "mind/other.py").unlink()
        self.another_process()
        self.run_("back")
        self.assertEqual(self.looks[1:], [dict(mind_down=True)])  # it can't be asked who holds a lease
        self.untouched(restarted=True)

    def test_the_old_servers_don_t_start_on_an_import_that_brings_sql(self):
        """Their updater reads it from the checkout, and puts it into the world at the start."""
        self.release._new_sql = lambda record: {"items_a.sql": "A" * 40}
        self.saves_after_the_rows()
        self.run_(refuses="taking import back: the checkout isn't clean: mind/other.py")
        self.assertRegex(self.said, "the old servers stay down: the import .*items_a.sql")
        self.assertFalse(any(self.machine.servers().values()))
        (self.root / "mind/other.py").unlink()
        self.another_process()
        self.run_("back")
        self.untouched(restarted=True)

    def test_servers_that_never_stopped_are_left_alone(self):
        def fails():
            self.write(self.root / "mind/other.py", "saved during the release\n")
            raise self.refused_(["its dry run names nothing"])
        self.release.dry_run = fails
        self.run_(refuses="taking import back: the checkout isn't clean: mind/other.py")
        self.assertEqual(self.machine.actions(), ["backup pre-brc"])
        self.assertTrue(all(self.machine.servers().values()))

    def ac_release(self, does):
        """`does` stands for ac-release.sh itself, but not for its dry run."""
        script = self.machine.script
        self.machine.script = lambda name, *args, log=None, **more: does(script, name, *args, log=log) if (
            name == "ac-release.sh" and "--dry-run" not in args) else script(name, *args, log=log, **more)
        return script

    def outlived(self, *what):
        """The process ends while live's script `what` runs, and that one goes on."""
        script = self.machine.script

        def runs(name, *args, begun=None, **more):
            if (name, *args)[:len(what)] != what or "--dry-run" in args:
                return script(name, *args, begun=begun, **more)
            self.machine.scripts[4711] = self.machine.now()
            if begun:
                begun(4711)
            raise Killed
        self.machine.script = runs
        self.killed()
        self.machine.script = script

    def test_a_stop_that_goes_on_behind_a_killed_run_is_waited_for(self):
        """The servers still run as `back` looks: it would end well, and then they would go down."""
        self.outlived("ac-server.sh", "stop")
        self.run_("back", refuses=r"ac-server.sh stop \(pid 4711\), .* still runs: .*once it has ended\. Wait for it\. "
                                  r"Ending that program alone doesn't end the script\.$")
        self.assertEqual((self.machine.actions(), self.looks[1:]), (["backup pre-brc"], []))
        with contextlib.redirect_stdout(io.StringIO()):
            self.machine.script("ac-server.sh", "stop")
        self.machine.scripts = {}
        self.assertIn("the old server answers", self.run_("back"))
        self.untouched(restarted=True)

    def test_a_later_program_with_a_script_s_number_isn_t_that_script(self):
        self.outlived("ac-server.sh", "stop")
        self.machine.scripts = {4711: self.machine.now() + 1}
        self.run_("back")
        self.untouched(restarted=False)

    def test_a_kill_as_the_dumps_get_their_name_leaves_them_none_that_stays(self):
        again = self.judged.again
        for how in ("before", "after"):
            with self.subTest(how=how):
                self.setUp()

                def stops(does):
                    if how == "after":
                        again(does)
                    raise Killed
                with mock.patch.object(self.judged, "again", stops):
                    self.killed()
                self.assertNotIn("keeps its name", self.run_("back"))
                self.assertEqual(self.sets(), [test_ac_release_judged.SET])
                self.untouched(restarted=False)
                self.doCleanups()

    def test_a_release_that_goes_on_behind_a_killed_run_is_waited_for(self):
        self.outlived("ac-release.sh")
        self.run_("back", refuses=r"ac-release.sh --native \w+ \(pid 4711\), .* still runs: ")
        self.assertFalse(any(self.machine.servers().values()))

    def test_whether_a_script_still_runs_has_to_be_known(self):
        self.outlived("ac-server.sh", "stop")
        self.machine.began = mock.Mock(side_effect=OSError("the program ended with 1"))
        self.run_("back", refuses=r"whether ac-server.sh stop \(pid 4711\) still runs can't be read")
        self.assertEqual(self.machine.actions(), ["backup pre-brc"])

    def test_a_script_that_the_notes_can_t_name_runs_all_the_same(self):
        self.run_()
        with mock.patch.object(self.release.notes, "keep", side_effect=OSError(28, "No space left on device")):
            self.assertIn("the notes can't say which script runs (OSError)", self.run_("back"))
        self.untouched(restarted=True)

    def test_a_script_that_has_ended_is_asked_about_no_more(self):
        self.run_()
        self.machine.began = mock.Mock(side_effect=AssertionError("asked"))
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_kill_before_ac_release_changed_anything_is_taken_back(self):
        """Its line "Plan:" comes before its first change."""
        def reads(_script, *_args, log):
            log.write_text("ok: live branch release/test\nok: clean working tree\nok: no native build lock\n")
            raise Killed

        def notes(name, what):
            if name == "since":
                raise Killed
            keep(name, what)
        for how in ("before a note", "as it reads"):
            with self.subTest(how=how):
                self.setUp()
                script, keep = self.ac_release(reads), self.release.notes.keep
                if how == "before a note":
                    self.release.notes.keep = notes
                self.killed()
                self.assertFalse(any(self.machine.servers().values()))
                self.machine.script = script
                self.assertIn("the old modules and binaries are in place already", self.run_("back"))
                self.untouched(restarted=True)
                self.doCleanups()

    def test_a_kill_as_ac_release_saves_the_binaries_is_taken_back(self):
        """The folder's list comes last, and only then anything is patched or built."""
        def saves(script, *args, log):
            self.machine.env = dict(FAIL_BUILD="1")
            script(*args, log=log)
            log.write_text(log.read_text(encoding="utf-8").split("FAIL: release failed")[0], encoding="utf-8")
            [saved] = (self.machine.data / "snapshots").glob("pre-release-*-binaries")
            (saved / "manifest.json").unlink()
            raise Killed
        script = self.ac_release(saves)
        self.killed()
        self.machine.script, self.machine.env = script, {}
        self.assertIn("the binaries weren't saved whole, so nothing was built", self.run_("back"))
        self.untouched(restarted=True)

    def test_the_locks_of_a_killed_ac_release_are_named_with_what_to_do(self):
        self.run_()
        for name in (".git/ac-release.lock", ".superpowers/live-build.lock"):
            (self.root / name).mkdir(parents=True)
        self.run_("back", refuses="ac-release.sh still runs, or was killed(.|\n)*ps -ef(.|\n)*rmdir "
                                  ".*ac-release.lock.*live-build.lock")
        self.shut = ["locks: ac-release.sh (.git/ac-release.lock)"]  # the new server runs, so the gate answers first
        self.run_("back", refuses="^gate: locks: ac-release.sh .*\n(.|\n)*ps -ef(.|\n)*rmdir "
                                  ".*ac-release.lock.*live-build.lock")
        for name in (".git/ac-release.lock", ".superpowers/live-build.lock"):
            (self.root / name).rmdir()
        self.shut = []
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_way_back_doesn_t_need_the_databases_for_its_words(self):
        """A server also dies because MySQL went away."""
        sql = self.machine.sql

        def dies(*_):
            self.machine.sql = mock.Mock(side_effect=OSError("mysql ended with 1"))
            raise self.judged.Dead(["the new server is gone"])
        self.patch(self.judged.running, "stays", dies)
        self.run_(refuses="server: the new server is gone(.|\n)*everything before it was taken back")
        self.assertRegex(self.said, "aren't restored(.|\n)*Whether the owner has been in the game .* can't be read")
        self.machine.sql = sql
        self.untouched(restarted=True)

    def test_a_file_that_is_held_for_a_moment_is_tried_again(self):
        self.run_()
        [helper] = (self.machine.data / "snapshots").glob("pre-release-*-recovery/ac-release-data.py")
        helper.rename(helper.with_name("real.py"))
        self.write(helper, "import pathlib, runpy, sys\ntries = pathlib.Path(__file__).with_name('tries')\n"
                           "with tries.open('a') as file: file.write('x')\n"
                           "if len(tries.read_text()) < 3: sys.exit('FAIL: release data operation failed')\n"
                           "runpy.run_path(str(pathlib.Path(__file__).with_name('real.py')), run_name='__main__')\n")
        self.run_("back")
        self.untouched(restarted=True)


class EndTest(StoppedCase):
    """What stands on the screen at a bad end, whoever reads it then."""
    def main(self, *args, **more):
        try:
            return test_ac_release_judged.MainTest.main(self, *args, **more)
        except KeyboardInterrupt:
            self.fail("the last on the screen is what Python says of Ctrl+C")

    def test_a_bad_end_says_what_runs_and_the_whole_way_back(self):
        script = self.machine.script
        self.machine.script = lambda name, *args, **more: script(name, *args, **more) if (
            name != "ac-release.sh" or "--dry-run" in args) else (2, "FAIL: attempting rollback\nFAIL: it can't")
        said = self.main("go", go=["--go"])
        self.assertEqual(self.ended, 1)
        self.assertIn("runs now: auth DOWN, world DOWN, mind DOWN\n", said)
        self.assertNotIn("the new server runs", said)
        last = said.splitlines()[-1]
        self.assertRegex(last, "^To take it back: .*ac-release-judged.py back --go --settings .* --out ")
        self.machine.script = script
        words = shlex.split(last.removeprefix("To take it back: "))
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(self.judged.main(words[2:], self.machine.wait), 0, said.getvalue())
        self.untouched(restarted=True)
        self.assertNotIn("To take it back", said.getvalue())

    def test_ctrl_c_says_it_too_and_takes_nothing_back_by_itself(self):
        def breaks_off(*_):
            raise KeyboardInterrupt
        self.patch(self.judged.imported, "bring", breaks_off)
        servers = self.machine.servers
        said = self.main("go", go=["--go"])
        self.assertEqual(self.ended, 1)
        self.assertRegex(said, "(?s)REFUSED: broken off .*import: begun, so perhaps half done.*runs now: auth .pid 100"
                               "., world .pid 200., mind .pid 300.\nTo take it back: ")
        self.machine.servers = mock.Mock(side_effect=ValueError("no list"))
        self.assertRegex(self.main("back", go=["--go"]), "(?s)what runs now can't be read.*\nTo take it back: ")
        self.machine.servers = servers
        self.main("back", go=["--go"])
        self.untouched(restarted=False)


class MadeUpTest(unittest.TestCase):
    def test_the_made_up_installation_can_be_driven_in_processes_of_its_own(self):
        """Somebody who wants to end a release anywhere needs one that stays."""
        with tempfile.TemporaryDirectory(prefix="", ignore_cleanup_errors=True) as folder:
            for command, code, words in (
                    ("new", 0, "made_up_release.py go "), ("same", 0, "everything is as it was before the release"),
                    ("go", 0, "  look: done"), ("same", 1, "something isn't as it was before the release"),
                    ("back", 0, "taken back"), ("same", 0, "everything is as it was before the release"),
                    ("new", 1, "isn't empty")):
                with self.subTest(command=command):
                    ran = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("made_up_release.py")),
                                          command, folder], capture_output=True, text=True, encoding="utf-8")
                    self.assertEqual(ran.returncode, code, ran.stdout + ran.stderr)
                    self.assertIn(words, ran.stdout)


if __name__ == "__main__":
    unittest.main()
