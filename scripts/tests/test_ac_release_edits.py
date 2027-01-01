"""The owner's uncommitted edits, set aside for a release and brought back byte for byte, in made-up repositories."""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "ac-release-edits.py"


def load():
    """The script as a module, or None while there is none: each test then fails by itself."""
    if not SCRIPT.is_file():
        return None
    spec = importlib.util.spec_from_file_location("ac_release_edits", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class EditsTest(unittest.TestCase):
    COMMITTED = {"mind/app.py": b"one\ntwo\n", "mind/lf.py": b"lf\n", "mind/gone.py": b"gone\n",
                 "mind/staged.py": b"s\n", "mind/staged-gone.py": b"sg\n", "mind/both.py": b"b\n",
                 "docs.txt": b"kept\n", ".gitignore": b"release/\n", "modules/mod-leeroy/src/a.cpp": b"a\n"}
    WANT = {" M mind/app.py", " M mind/lf.py", " D mind/gone.py", "M  mind/staged.py", "D  mind/staged-gone.py",
            "MM mind/both.py", "A  mind/new-staged.py", "?? mind/new file \u00fc.py", "?? mind/deep/er/new.bin"}

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="ac-edits-")
        cls.template = Path(cls.temp.name) / "template"
        cls.template.mkdir()
        cls.git_at(cls.template, "init", "-q", "-b", "live")
        # As on the owner's machine: git may turn line ends round whenever it writes a file itself.
        for key, value in (("user.name", "T"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false"),
                           ("core.autocrlf", "true"), ("core.safecrlf", "false"), ("maintenance.auto", "false")):
            cls.git_at(cls.template, "config", key, value)
        for name, data in cls.COMMITTED.items():
            cls.put(cls.template / name, data)
        cls.git_at(cls.template, "add", "-A")
        cls.git_at(cls.template, "commit", "-qm", "Live")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @staticmethod
    def put(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    @staticmethod
    def git_at(root, *args):
        return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True).stdout.decode("utf-8")

    def git(self, *args):
        return self.git_at(self.root, *args)

    def setUp(self):
        self.script = load()
        self.root = Path(self.temp.name) / self.id().rsplit(".", 1)[1][:40]
        shutil.copytree(self.template, self.root)
        self.out = self.root / "release/edits"

    def test_a_commit_here_starts_no_maintenance_of_git_s_own(self):
        """On Linux it runs on after the commit, and its lock file can vanish while setUp copies the folder."""
        trace = self.root / "release/trace.txt"
        trace.parent.mkdir()
        with patch.dict(os.environ, GIT_TRACE=str(trace)):
            self.git("commit", "-q", "--allow-empty", "-m", "Traced")
        said = trace.read_text(encoding="utf-8", errors="replace")
        self.assertIn("commit", said)
        self.assertNotIn("maintenance", said)

    def edit(self):
        """One of each kind of edit, with both sorts of line ends."""
        for name, data in {"mind/app.py": b"one\r\nmine\nthree\r\n", "mind/lf.py": b"lf\nonly\n",
                           "mind/staged.py": b"mine\n", "mind/both.py": b"first\n",
                           "mind/new-staged.py": b"\r\nnew\n"}.items():
            self.put(self.root / name, data)
        (self.root / "mind/gone.py").unlink()
        self.git("add", "mind/staged.py", "mind/both.py", "mind/new-staged.py")
        self.git("rm", "-q", "mind/staged-gone.py")
        self.put(self.root / "mind/both.py", b"second\n")
        self.put(self.root / "mind/new file \u00fc.py", b"new\r\n")
        self.put(self.root / "mind/deep/er/new.bin", bytes(range(256)))
        return self.state()

    def state(self):
        """What git sees, the index's own rows, and each file's bytes."""
        rows = self.git("status", "--porcelain", "-z", "--untracked-files=all", "--no-renames").split("\0")[:-1]
        files = {path.relative_to(self.root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in self.root.rglob("*") if path.is_file()
                 and path.relative_to(self.root).parts[0] not in (".git", "release")}
        return set(rows), self.git("ls-files", "-s"), files

    def run_it(self, command, rc=0):
        self.assertIsNotNone(self.script, "there is no such script")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = self.script.main([command, "--root", str(self.root), "--out", str(self.out)])
        self.assertEqual(code, rc, out.getvalue())
        return out.getvalue()

    def refused(self, words, command):
        self.assertRegex(self.run_it(command, rc=1), f"REFUSED: .*{words}")

    def release(self, name="modules/mod-leeroy/src/a.cpp", data=b"released\n"):
        self.put(self.root / name, data)
        self.git("commit", "-qm", "Released", "--", name)

    def test_every_kind_of_edit_goes_and_comes_back_byte_for_byte(self):
        clean = self.state()
        before = self.edit()
        self.assertEqual(before[0], self.WANT)
        said = self.run_it("aside")
        self.assertIn("9 edited files", said)
        self.assertRegex(said, r"(?s)WILL: .+WAY BACK: .+")
        after = self.state()
        self.assertEqual((after[0], after[1], sorted(after[2])), (set(), clean[1], sorted(clean[2])))
        self.release()
        index = self.git("ls-files", "-s", "modules")
        self.assertIn("identical", self.run_it("back"))
        now = self.state()
        self.assertEqual(now[0], before[0])
        self.assertEqual({name: sha for name, sha in now[2].items() if not name.startswith("modules")},
                         {name: sha for name, sha in before[2].items() if not name.startswith("modules")})
        self.assertEqual(self.git("ls-files", "-s", "mind"), "".join(
            f"{row}\n" for row in before[1].splitlines() if "\tmind/" in row or '\t"mind/' in row))
        self.assertEqual(self.git("ls-files", "-s", "modules"), index)

    def test_a_second_copy_stays_in_the_stash(self):
        self.edit()
        self.run_it("aside")
        self.run_it("back")
        self.assertEqual(len(self.git("stash", "list").splitlines()), 1)
        self.assertEqual(self.git("rev-parse", "refs/stash").strip(),
                         json.loads((self.out / "edits.json").read_text(encoding="utf-8"))["stash"])

    def test_bringing_back_twice_changes_nothing(self):
        before = self.edit()
        self.run_it("aside")
        self.run_it("back")
        self.assertIn("already back", self.run_it("back"))
        self.assertEqual(self.state(), before)

    def test_the_copies_say_whether_they_came_home_whole(self):
        """Whoever brings them home, and whatever another folder says."""
        self.assertEqual(self.script.state(self.out), None)
        self.edit()
        self.run_it("aside")
        self.assertEqual(self.script.state(self.out), "away")
        self.put(self.root / "mind/other.py", b"not theirs\n")
        self.refused("mind/other.py was edited since", "back")
        self.assertEqual(self.script.state(self.out), "away")
        (self.root / "mind/other.py").unlink()
        self.run_it("back")
        self.assertEqual(self.script.state(self.out), "home")
        self.assertEqual(self.script.changed(self.root, self.out), [])
        self.put(self.root / "mind/app.py", b"newer\n")
        self.put(self.root / "mind/gone.py", b"there again\n")
        self.assertEqual(self.script.changed(self.root, self.out), ["mind/app.py", "mind/gone.py"])

    def test_nothing_to_set_aside(self):
        before = self.state()
        self.assertIn("0 edited files", self.run_it("aside"))
        self.run_it("back")
        self.assertEqual(self.state(), before)
        self.assertEqual(self.git("stash", "list"), "")

    def test_a_kill_in_the_middle_of_bringing_back_is_picked_up(self):
        before = self.edit()
        self.run_it("aside")
        replace, left = os.replace, [3]

        def dies(*args):
            if not left[0]:
                raise KeyboardInterrupt
            left[0] -= 1
            return replace(*args)
        self.script.os.replace = dies
        try:
            with self.assertRaises(KeyboardInterrupt):
                self.run_it("back")
        finally:
            self.script.os.replace = replace
        self.assertNotEqual(self.state(), before)
        self.run_it("back")
        self.assertEqual(self.state(), before)

    def test_a_kill_right_after_the_copies_loses_nothing(self):
        before = self.edit()
        self.assertIsNotNone(self.script, "there is no such script")
        git = self.script._git

        def dies(repo, *args, **kw):
            if args[0] == "stash":
                raise KeyboardInterrupt
            return git(repo, *args, **kw)
        self.script._git = dies
        try:
            with self.assertRaises(KeyboardInterrupt):
                self.run_it("aside")
        finally:
            self.script._git = git
        self.assertEqual(self.state(), before)
        self.assertIn("already back", self.run_it("back"))

    def test_a_stash_that_leaves_something_is_taken_back_at_once(self):
        before = self.edit()
        self.assertIsNotNone(self.script, "there is no such script")
        git = self.script._git

        def leaves(repo, *args, **kw):
            said = git(repo, *args, **kw)
            if args[0] == "stash":
                self.put(self.root / "mind/new file \u00fc.py", b"new\r\n")
            return said
        self.script._git = leaves
        self.refused("everything is back", "aside")
        self.assertEqual(self.state(), before)

    def test_what_it_couldn_t_bring_back_stays_untouched(self):
        def nested():
            self.put(self.root / "mind/other/x.py", b"x\n")
            self.git_at(self.root / "mind/other", "init", "-q")

        def conflict():
            self.git("checkout", "-qb", "side")
            self.release("mind/app.py", b"side\n")
            self.git("checkout", "-q", "live")
            self.release("mind/app.py", b"live\n")
            subprocess.run(["git", "-C", str(self.root), "merge", "-q", "side"], capture_output=True)
        ours, series = "modules/mod-leeroy/src/a.cpp", "patches/mod-playerbots/x"
        for words, make in ((ours, lambda: self.put(self.root / ours, b"mine\n")),
                            (series, lambda: self.put(self.root / series, b"x\n")),
                            ("mind/other", nested), ("conflict", conflict)):
            with self.subTest(words):
                make()
                before = self.state()
                self.refused(words, "aside")
                self.assertEqual(self.state(), before)
                self.assertFalse(self.out.exists())
                if words != "conflict":
                    self.git("checkout", "-q", ".")
                    shutil.rmtree(self.root / "patches", ignore_errors=True)
                    if words == "mind/other":
                        shutil.move(self.root / words, Path(self.temp.name) / "moved")

    @unittest.skipUnless(os.name == "nt", "only Windows has junctions")
    def test_a_file_behind_a_junction_refuses(self):
        """It would come back as a folder of its own, and what it led to would no longer be what the checkout shows."""
        import _winapi
        self.put(self.root.parent / "elsewhere/source.txt", b"the only copy\n")
        _winapi.CreateJunction(str(self.root.parent / "elsewhere"), str(self.root / "mind/link"))
        before = self.state()
        self.refused("mind/link/source.txt: a link", "aside")
        self.assertEqual(self.state(), before)

    def test_a_file_that_is_saved_as_the_stash_is_made_is_named(self):
        """The copies hold the one from before, so only the stash has it."""
        for name, data in (("mind/app.py", b"one\r\nmine\nmore\n"), ("mind/new file \u00fc.py", b"newer\r\n")):
            with self.subTest(name=name):
                shutil.rmtree(self.root, onexc=lambda does, path, _: (os.chmod(path, 0o700), does(path)))
                self.setUp()
                self.edit()
                git = self.script._git

                def saves(repo, *args, **kw):
                    if args[:2] == ("stash", "push"):
                        self.put(self.root / name, data)
                    return git(repo, *args, **kw)
                self.script._git = saves
                self.refused(f"{name} was saved as git stash cleared the checkout: only stash [0-9a-f]{{9}} has it",
                             "aside")
                self.script._git = git

    def test_edits_during_the_copying_stop_it(self):
        self.edit()
        self.assertIsNotNone(self.script, "there is no such script")
        copy = shutil.copyfile
        for name in ("mind/app.py", "mind/one-more.py"):
            def edits(source, target, name=name):
                copy(source, target)
                self.put(self.root / name, b"in the middle of it\n")
            with self.subTest(name):
                self.out = self.root / "release" / Path(name).stem
                self.script.shutil.copyfile = edits
                try:
                    self.refused("somebody edits", "aside")
                finally:
                    self.script.shutil.copyfile = copy
                self.assertEqual((self.root / name).read_bytes(), b"in the middle of it\n")
                self.assertEqual(self.git("stash", "list"), "")

    def test_its_folder_may_not_be_seen_by_git(self):
        self.edit()
        self.out = self.root / "mind/copies"
        self.refused("git would see", "aside")
        self.assertFalse(self.out.exists())

    def test_a_second_set_aside_into_the_same_folder_refuses(self):
        self.edit()
        self.run_it("aside")
        self.put(self.root / "mind/app.py", b"newer\n")
        self.refused("there already", "aside")

    def test_newer_work_is_never_written_over(self):
        self.edit()
        self.run_it("aside")
        for name, words in (("mind/app.py", "mind/app.py"), ("mind/deep/er/new.bin", "new.bin"),
                            ("docs.txt", "docs.txt"), ("mind/unknown.py", "unknown.py")):
            with self.subTest(name):
                path = self.root / name
                old = path.read_bytes() if path.exists() else None
                self.put(path, b"newer\n")
                before = self.state()
                self.refused(words, "back")
                self.assertEqual(self.state(), before)
                path.write_bytes(old) if old is not None else path.unlink()

    def test_it_says_so_if_the_checkout_didn_t_come_back_as_it_was(self):
        self.edit()
        self.run_it("aside")
        git, replace = self.script._git, os.replace
        self.script._git = lambda repo, *args, **kw: "" if "update-index" in args else git(repo, *args, **kw)
        self.refused("mind/staged-gone.py", "back")
        self.script._git = git

        def damages(source, target):
            replace(source, target)
            self.put(Path(target), b"damaged\n")
        self.git("reset", "-q", "--hard")
        self.git("clean", "-qfd")
        self.script.os.replace = damages
        try:
            self.refused("mind/lf.py differs", "back")
        finally:
            self.script.os.replace = replace

    def test_a_file_that_the_release_changed_too_refuses(self):
        self.edit()
        self.run_it("aside")
        self.release("mind/app.py")
        self.refused("the release changed mind/app.py", "back")

    def test_a_damaged_copy_refuses_before_anything_is_written(self):
        self.edit()
        self.run_it("aside")
        clean = self.state()
        kept = json.loads((self.out / "edits.json").read_text(encoding="utf-8"))["files"]
        copy = next(row["copy"] for row in kept if row["path"] == "mind/lf.py")
        self.put(self.out / copy, b"other\n")
        self.refused("mind/lf.py", "back")
        self.assertEqual(self.state(), clean)
        (self.out / "edits.json").write_text("{}", encoding="utf-8")
        self.refused("can be read", "back")


if __name__ == "__main__":
    unittest.main()
