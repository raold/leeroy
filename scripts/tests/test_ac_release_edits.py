"""The owner's uncommitted edits, set aside for a release and brought back byte for byte or merged, in made-up
repositories."""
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


class Checkout(unittest.TestCase):
    COMMITTED = {"mind/app.py": b"one\ntwo\n", "mind/lf.py": b"lf\n", "mind/gone.py": b"gone\n",
                 "mind/staged.py": b"s\n", "mind/staged-gone.py": b"sg\n", "mind/both.py": b"b\n",
                 "docs.txt": b"kept\n", ".gitignore": b"release/\n", "modules/mod-leeroy/src/a.cpp": b"a\n"}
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

    def state(self):
        """What git sees, the index's own rows, and each file's bytes."""
        rows = self.git("status", "--porcelain", "-z", "--untracked-files=all", "--no-renames").split("\0")[:-1]
        files = {path.relative_to(self.root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in self.root.rglob("*") if path.is_file()
                 and path.relative_to(self.root).parts[0] not in (".git", "release")}
        return set(rows), self.git("ls-files", "-s"), files

    def run_it(self, command, *more, rc=0):
        self.assertIsNotNone(self.script, "there is no such script")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = self.script.main([command, "--root", str(self.root), "--out", str(self.out), *map(str, more)])
        self.assertEqual(code, rc, out.getvalue())
        return out.getvalue()

    def refused(self, words, command, *more):
        self.assertRegex(self.run_it(command, *more, rc=1), f"REFUSED: .*{words}")

    def release(self, name="modules/mod-leeroy/src/a.cpp", data=b"released\n"):
        self.put(self.root / name, data)
        self.git("commit", "-qm", "Released", "--", name)


class EditsTest(Checkout):
    WANT = {" M mind/app.py", " M mind/lf.py", " D mind/gone.py", "M  mind/staged.py", "D  mind/staged-gone.py",
            "MM mind/both.py", "A  mind/new-staged.py", "?? mind/new file \u00fc.py", "?? mind/deep/er/new.bin"}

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


class MergeTest(Checkout):
    """What the owner edited and the release changed too: merged before the release, or refused before it."""
    TALK, FAR, BOOTH = (f"mind/leeroy_mind/{name}.py" for name in ("talk", "far", "booth"))
    LINES = b"".join(b"line %d\n" % number for number in range(12))
    # Stands for pytest: `python -m pytest` in mind/ finds it there first.
    PYTEST = b"""import json, os, pathlib, sys
talk = pathlib.Path("leeroy_mind/talk.py")
here = [path for path in pathlib.Path(".").rglob("*") if path.is_file()]
files = {path.as_posix(): path.read_bytes().decode("latin-1") for path in here}
pathlib.Path(os.environ["SEEN"]).write_text(json.dumps([sys.argv[1:], files, os.environ.get("PYTEST_ADDOPTS")]))
text, failed = talk.read_bytes(), {}
for word, test in ((b"broken", "[broken - so]"), (b"cracked", "[cracked - so]"), (b"worse", "[broken - so]_more"),
                   (b"quoted", "[her private words]")):
    if word in text:
        failed["tests/test_talk.py::test_it" + test] = True
        print(f"FAILED tests/test_talk.py::test_it{test} - AssertionError: assert 'her private words'")
# As the real one keeps them: each failed test by its whole name, and nothing of what it said.
for folder in [arg.partition("=")[2] for arg in sys.argv if arg.startswith("cache_dir=")]:
    kept = pathlib.Path(folder, "v/cache/lastfailed")
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps(failed))
print("INTERNALERROR> her private words" if b"halted" in text else "2 passed in 0.1s")
sys.exit(2 if b"halted" in text or b"stopped" in text else bool(failed))
"""
    COMMITTED = {TALK: LINES, FAR: LINES, BOOTH: LINES, "mind/leeroy_mind/__init__.py": b"", "mind/pytest.py": PYTEST,
                 "mind/tests/test_talk.py": b"from leeroy_mind import talk\n",
                 "mind/tests/test_many.py": b"from leeroy_mind import (\n    booth,\n    talk,\n)\n",
                 "mind/tests/test_far.py": b"from leeroy_mind import far, talker\n",
                 "README.md": LINES, ".gitignore": b"release/\n"}
    MINE, THEIRS = LINES.replace(b"line 1\n", b"mine\n"), LINES.replace(b"line 9\n", b"theirs\n")
    BOTH = MINE.replace(b"line 9\n", b"theirs\n")

    def setUp(self):
        super().setUp()
        self.plan, self.clone = self.root / "release/merge", self.root.with_name(f"{self.root.name}-clone")
        self.seen = self.root / "release/seen.json"
        self.seen.parent.mkdir()
        for it in (patch.dict(os.environ, SEEN=str(self.seen)),
                   patch.object(self.script, "_python", lambda root, top: Path(sys.executable), create=True)):
            it.start()
            self.addCleanup(it.stop)

    def write(self, root, files):
        for name, data in files.items():
            (root / name).unlink() if data is None else self.put(root / name, data)

    @staticmethod
    def remove(folder):
        if folder.exists():
            shutil.rmtree(folder, onexc=lambda does, path, _: (os.chmod(path, 0o700), does(path)))

    def rehearse(self, files):
        """The release in a clone, as its rehearsal leaves it."""
        self.remove(self.clone)
        self.git_at(self.root, "clone", "-q", "--shared", "-c", "user.name=T", "-c", "user.email=t@example.invalid",
                    "-c", "core.autocrlf=false", "-c", "maintenance.auto=false", str(self.root), str(self.clone))
        self.write(self.clone, files)
        self.git_at(self.clone, "add", "-A")
        self.git_at(self.clone, "commit", "-qm", "Rehearsed")

    def real(self, files):
        """The same on live: a commit of another name, with the same content."""
        self.write(self.root, files)
        self.git("add", "-A")
        self.git("commit", "-qm", "Released")

    def check(self, *more, rc=0):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = self.script.main(["check", "--root", str(self.root), "--onto", str(self.clone),
                                     "--out", str(self.plan), *more])
        self.assertEqual(code, rc, out.getvalue())
        return out.getvalue()

    def merged(self, edits, released):
        """Up to the end of a release with these edits on live. What live looked like before it, and after it."""
        self.write(self.root, edits)
        self.rehearse(released)
        before = self.state()
        self.check()
        self.run_it("aside", "--merge", self.plan)
        self.assertEqual(self.state()[0], set())
        self.real(released)
        self.run_it("back")
        return before, self.state()

    def bytes_of(self, *names):
        return {name: (self.root / name).read_bytes() for name in names}

    def test_a_file_that_both_sides_changed_comes_home_merged(self):
        edits = {self.TALK: self.MINE, self.FAR: b"all mine\r\n", "mind/new.py": b"new\n"}
        before, after = self.merged(edits, {self.TALK: self.THEIRS, self.BOOTH: b"released\n"})
        self.assertEqual(self.bytes_of(*edits), {**edits, self.TALK: self.BOTH})
        self.assertEqual((self.root / self.BOOTH).read_bytes(), b"released\n")
        self.assertEqual(after[0], before[0])
        self.assertEqual(self.script.state(self.out), "home")
        self.assertEqual(self.script.changed(self.root, self.out), [])
        self.assertIn("already back", self.run_it("back"))

    def test_the_check_changes_nothing_and_says_what_would_be_merged(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        before, commit = self.state(), self.git_at(self.clone, "rev-parse", "HEAD")
        said = self.check()
        self.assertRegex(said, rf"{self.TALK}: .*owner \+1 -1.*release \+1 -1")
        self.assertRegex(said, r"(?s)WILL: .+WAY BACK: .+2 passed")
        self.assertEqual(self.state(), before)
        self.assertEqual(self.git("stash", "list"), "")
        self.assertEqual(self.git_at(self.clone, "status", "--porcelain"), "")
        self.assertEqual(self.git_at(self.clone, "rev-parse", "HEAD"), commit)

    def test_the_tests_that_name_a_merged_file_see_the_whole_merged_tree(self):
        self.write(self.root, {self.TALK: self.MINE, self.FAR: b"mine too\n", "mind/new.py": b"new\n",
                               self.BOOTH: None})
        self.rehearse({self.TALK: self.THEIRS, "mind/leeroy_mind/brought.py": b"brought\n"})
        self.check()
        asked, files, _ = json.loads(self.seen.read_text(encoding="utf-8"))
        named = ["tests/test_many.py", "tests/test_talk.py"]
        self.assertEqual(sorted(arg for arg in asked if arg.endswith(".py")), named)
        self.assertEqual(files["leeroy_mind/talk.py"].encode("latin-1"), self.BOTH)
        self.assertEqual((files["leeroy_mind/far.py"], files["new.py"], files["leeroy_mind/brought.py"]),
                         ("mine too\n", "new\n", "brought\n"))
        self.assertNotIn("leeroy_mind/booth.py", files)
        kept = json.loads((self.plan / "merge.json").read_text(encoding="utf-8"))["tests"]
        self.assertEqual(kept["mind"], {"files": named, "said": "2 passed in 0.1s", "known": []})

    def test_a_merged_test_is_run_itself(self):
        name = "mind/tests/test_far.py"
        self.write(self.root, {name: self.COMMITTED[name] + b"mine\n"})
        self.rehearse({name: b"theirs\n" + self.COMMITTED[name]})
        self.check()
        asked, _, _ = json.loads(self.seen.read_text(encoding="utf-8"))
        self.assertIn("tests/test_far.py", asked)

    def test_a_merged_file_that_no_test_names_is_named(self):
        self.write(self.root, {"README.md": self.MINE})
        self.rehearse({"README.md": self.THEIRS})
        self.assertIn("no test names README.md", self.check())
        self.assertFalse(self.seen.exists())
        self.assertIn("no test names README.md", self.run_it("aside", "--merge", self.plan))

    def refused_check(self, words, *more):
        before = self.state()
        self.assertRegex(self.check(*more, rc=1), f"REFUSED: .*{words}")
        self.assertFalse((self.plan / "merge.json").exists())
        self.assertEqual(self.state(), before)
        self.assertEqual(self.git("stash", "list"), "")

    def test_what_has_no_sure_answer_refuses_before_the_release(self):
        other = self.LINES.replace(b"line 1\n", b"theirs\n")
        added = self.LINES.replace(b"line 1\n", b"line 1\nthe same\n")
        for words, mine, theirs in (
                ("conflict", self.MINE, other), ("count of lines", added.replace(b"line 5\n", b"5\n"), added),
                ("the release deletes it", self.MINE, None), ("the owner deleted it", None, self.THEIRS),
                ("no text", b"\0" + self.LINES, self.THEIRS),
                ("line ends", self.MINE.replace(b"\n", b"\r\n", 3), self.THEIRS)):
            with self.subTest(words):
                self.write(self.root, {self.TALK: mine})
                self.rehearse({self.TALK: theirs})
                self.refused_check(f"{self.TALK}: .*{words}")
                self.git("checkout", "-q", "--", self.TALK)
        self.write(self.root, {"mind/new.py": b"mine\n"})
        self.rehearse({"mind/new.py": b"theirs\n"})
        self.refused_check("mind/new.py: .*both added it")
        self.write(self.root, {self.TALK: self.MINE, "mind/new.py": None})
        self.git("add", self.TALK)
        self.rehearse({self.TALK: self.THEIRS})
        self.refused_check(f"{self.TALK}: .*index")

    def test_tests_that_fail_on_the_merged_tree_refuse(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.LINES.replace(b"line 9\n", b"broken\n")})
        self.refused_check("tests of mind fail on the merged tree: 2 passed")

    def test_what_a_test_said_stays_out_of_the_release_s_log(self):
        """An assertion on a prompt or a persona holds its text."""
        self.write(self.root, {self.TALK: self.MINE})
        for word in (b"broken", b"quoted", b"halted"):
            with self.subTest(word):
                self.rehearse({self.TALK: self.LINES.replace(b"line 9\n", word + b"\n")})
                said = self.check(rc=1)
                self.assertNotIn("private", said)
                self.assertIn("tests of mind fail", said)
        quoted = "tests/test_talk.py::test_it[her private words]"
        self.assertNotIn("private", self.check("--known", quoted, rc=1))
        self.rehearse({self.TALK: self.LINES.replace(b"line 9\n", b"quoted\n")})
        self.assertNotIn("private", self.check("--known", quoted))
        self.assertNotIn("private", self.run_it("aside", "--merge", self.plan))
        self.run_it("back")
        self.plan, self.out = self.root / "release/another", self.root / "release/more"
        self.rehearse({self.TALK: self.THEIRS,
                       "mind/leeroy_mind/__init__.py": b"raise ValueError('her private words')\n"})
        said = self.check(rc=1)
        self.assertIn("leeroy_mind is not from the merged tree: ValueError", said)
        self.assertNotIn("private", said)

    def test_no_setting_of_this_machine_ends_the_tests_early(self):
        """With a known failure first, the ones behind it would never have run."""
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        with patch.dict(os.environ, PYTEST_ADDOPTS="-x"):
            self.check()
        asked, _, more = json.loads(self.seen.read_text(encoding="utf-8"))
        self.assertIsNone(more)
        self.assertIn("--maxfail=0", asked)

    def test_a_save_during_the_merge_is_an_edit_since(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        merged, newer = self.script._merged, self.MINE + b"one more\n"

        def saves(*texts):
            self.put(self.root / self.TALK, newer)
            return merged(*texts)
        with patch.object(self.script, "_merged", saves):
            self.check()
        self.aside_refused(f"{self.TALK} was edited since the check", "--merge", self.plan)
        self.assertEqual((self.root / self.TALK).read_bytes(), newer)

    def test_a_failure_that_a_person_knows_is_named_and_kept(self):
        """Live's own edits may have taken away what a new test on main is about."""
        broken, cracked = (f"tests/test_talk.py::test_it[{word} - so]" for word in ("broken", "cracked"))
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.LINES.replace(b"line 9\n", b"broken\n")})
        self.refused_check(r"test_it\[...\] fails", "--known", cracked)
        self.assertEqual(self.failed(), [broken])
        self.refused_check(r"test_it\[...\] doesn't fail", "--known", broken, "--known", cracked)
        self.assertIn("fails, and that is known: tests/test_talk.py::test_it[...]", self.check("--known", broken))
        self.assertFalse((self.plan / "failed.json").exists())
        kept = json.loads((self.plan / "merge.json").read_text(encoding="utf-8"))
        self.assertEqual(kept["tests"]["mind"]["known"], [broken])
        self.assertIn("fails, and that is known: tests/test_talk.py::test_it[...]",
                      self.run_it("aside", "--merge", self.plan))

    def failed(self):
        """The exact names, for --known: in the plan's folder, since a test can have a text in its name."""
        return json.loads((self.plan / "failed.json").read_text(encoding="utf-8"))

    def test_one_known_failure_hides_no_other(self):
        self.write(self.root, {self.TALK: self.MINE})
        for name, more in (("test_it[cracked - so]", b"cracked"), ("test_it[broken - so]_more", b"worse")):
            with self.subTest(more):
                self.rehearse({self.TALK: self.LINES.replace(b"line 9\n", b"broken\n%s\n" % more)})
                self.refused_check(r"test_it\[...\] fails", "--known", "tests/test_talk.py::test_it[broken - so]")
                self.assertEqual(self.failed(), [f"tests/test_talk.py::{name}"])

    def test_a_run_that_was_cut_short_is_no_known_failure(self):
        self.write(self.root, {self.TALK: self.MINE})
        for how, words in ((b"halted", "no count, exit 2"), (b"stopped", "2 passed")):
            with self.subTest(how):
                self.rehearse({self.TALK: self.LINES.replace(b"line 9\n", b"broken\n%s\n" % how)})
                self.refused_check(f"tests of mind fail on the merged tree: {words}",
                                   "--known", "tests/test_talk.py::test_it[broken - so]")

    def test_a_temporary_folder_in_the_checkout_refuses_at_once(self):
        """The mind's own tests refuse to write into a checkout, and would say so only after minutes."""
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        (self.root / "release/tmp").mkdir()
        with patch.object(tempfile, "tempdir", str(self.root / "release/tmp")):
            self.refused_check("temporary folder .*is inside the checkout")
        self.assertFalse(self.seen.exists())

    def test_tests_that_would_read_another_checkout_refuse(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        with patch.dict(os.environ, PYTHONSAFEPATH="1"):  # the folder they run in no longer comes first
            self.refused_check("leeroy_mind .*not from the merged tree")
        self.assertFalse(self.seen.exists())

    def test_a_clone_that_isn_t_on_top_of_live_refuses(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        self.release(self.FAR)
        self.refused_check("isn't on top of live")

    def aside_refused(self, words, *more):
        before = self.state()
        self.refused(words, "aside", *more)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.git("stash", "list"), "")

    def test_a_plan_whose_tests_never_ran_refuses_before_anything_is_cleared(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        self.check()
        kept = json.loads((self.plan / "merge.json").read_text(encoding="utf-8"))
        del kept["tests"]["mind"]
        (self.plan / "merge.json").write_text(json.dumps(kept), encoding="utf-8")
        self.aside_refused("no test ran on the merged tree", "--merge", self.plan)
        del kept["tests"]
        (self.plan / "merge.json").write_text(json.dumps(kept), encoding="utf-8")
        self.aside_refused("no plan that can be read", "--merge", self.plan)

    def test_what_changed_since_the_check_refuses_before_anything_is_cleared(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS, self.FAR: self.THEIRS})
        self.check()
        for name, old in ((self.TALK, self.MINE), (self.FAR, self.LINES)):
            with self.subTest(name):
                self.put(self.root / name, b"newer\n")
                self.aside_refused(f"{name} was edited since the check", "--merge", self.plan)
                self.put(self.root / name, old)
        copy = next(self.plan.glob("0*"))
        data = copy.read_bytes()
        copy.write_bytes(b"other\n")
        self.aside_refused(f"{self.TALK} isn't what was merged", "--merge", self.plan)
        copy.write_bytes(data)
        self.git("commit", "-q", "--allow-empty", "-m", "Live moved")
        self.aside_refused("live has moved", "--merge", self.plan)

    def test_an_edit_the_release_doesn_t_touch_may_go_on_after_the_check(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        self.check()
        self.put(self.root / self.FAR, b"newer\n")
        self.run_it("aside", "--merge", self.plan)
        self.real({self.TALK: self.THEIRS})
        self.run_it("back")
        self.assertEqual(self.bytes_of(self.TALK, self.FAR), {self.TALK: self.BOTH, self.FAR: b"newer\n"})

    def test_another_release_than_the_checked_one_gets_nothing(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.rehearse({self.TALK: self.THEIRS})
        self.check()
        self.run_it("aside", "--merge", self.plan)
        self.real({self.TALK: self.THEIRS, self.FAR: b"one more\n"})
        clean = self.state()
        self.refused(f"the release changed {self.TALK}", "back")
        self.assertEqual(self.state(), clean)
        self.assertEqual(self.script.state(self.out), "away")

    def test_a_damaged_result_refuses_before_anything_is_written(self):
        self.write(self.root, {self.TALK: self.MINE, self.FAR: b"mine\n"})
        self.rehearse({self.TALK: self.THEIRS})
        self.check()
        self.run_it("aside", "--merge", self.plan)
        self.real({self.TALK: self.THEIRS})
        next(self.out.glob("*.onto")).write_bytes(b"other\n")
        clean = self.state()
        self.refused(f"the copy of {self.TALK} isn't what was copied", "back")
        self.assertEqual(self.state(), clean)

    def test_a_release_that_never_came_gives_the_first_bytes(self):
        self.write(self.root, {self.TALK: self.MINE, self.FAR: b"mine\n"})
        self.rehearse({self.TALK: self.THEIRS})
        before = self.state()
        self.check()
        self.run_it("aside", "--merge", self.plan)
        self.run_it("back")
        self.assertEqual(self.state(), before)

    def test_line_ends_come_home_as_the_owner_had_them(self):
        self.merged({self.TALK: self.MINE.replace(b"\n", b"\r\n")}, {self.TALK: self.THEIRS})
        self.assertEqual((self.root / self.TALK).read_bytes(), self.BOTH.replace(b"\n", b"\r\n"))

    def test_the_same_text_with_other_line_ends_is_the_release_s_file(self):
        """Git would call the owner's line ends an edit there. Only a rollback brings them back."""
        mine = self.MINE.replace(b"\n", b"\r\n")
        _, after = self.merged({self.TALK: mine, self.FAR: b"mine\n"}, {self.TALK: self.MINE})
        self.assertEqual(after[0], {f" M {self.FAR}"})
        self.assertEqual((self.root / self.TALK).read_bytes(), self.MINE)
        self.assertEqual(self.script.changed(self.root, self.out), [])
        self.assertEqual(self.script.state(self.out), "home")

    def test_an_edit_that_the_release_brings_itself_is_none_any_more(self):
        edits = {self.TALK: self.MINE, "mind/new.py": b"new\n", self.BOOTH: None}
        _, after = self.merged(edits, edits)
        self.assertEqual(after[0], set())
        self.assertEqual(self.bytes_of(self.TALK, "mind/new.py"), {self.TALK: self.MINE, "mind/new.py": b"new\n"})
        self.assertFalse((self.root / self.BOOTH).exists())

    # the way back

    EDITS = {TALK: MINE.replace(b"\n", b"\r\n"), FAR: MINE, BOOTH: b"mine alone\r\nmixed\n", "mind/new.py": b"new\n",
             "mind/alone.bin": bytes(range(256)), "README.md": MINE.replace(b"\n", b"\r\n")}
    RELEASED = {TALK: THEIRS, FAR: THEIRS, "README.md": MINE, "mind/new.py": b"new\n", "mind/brought.py": b"brought\n"}

    def dying(self, after):
        """A kill instead of the write that follows `after` whole ones."""
        replace, left = os.replace, [after]

        def dies(*args):
            if not left[0]:
                raise KeyboardInterrupt
            left[0] -= 1
            return replace(*args)
        return patch.object(self.script.os, "replace", dies)

    def undone(self, kill=None):
        """A whole release with merged edits, and its way back. The state before, and the one at the end."""
        before, _ = self.merged(self.EDITS, self.RELEASED)
        first, old = self.out, self.git("rev-parse", "HEAD~1").strip()
        self.out = self.root / "release/undo"
        self.run_it("aside", "--undo", first)
        self.assertEqual(self.state()[0], set())
        self.git("checkout", "-q", old)
        if kill is not None:
            with self.dying(kill), self.assertRaises(KeyboardInterrupt):
                self.run_it("back")
            self.assertEqual(self.script.state(self.out), "away")
        self.run_it("back")
        return before, self.state()

    def test_a_rollback_gives_back_the_owner_s_first_bytes(self):
        before, after = self.undone()
        self.assertEqual(after, before)
        self.assertEqual(self.bytes_of(*self.EDITS), self.EDITS)
        self.assertEqual(self.script.state(self.out), "home")

    def test_a_kill_anywhere_in_bringing_back_loses_nothing(self):
        """Each of the six files, and the record after them."""
        for kill in range(7):
            with self.subTest(kill=kill):
                before, after = self.undone(kill)
                self.assertEqual(after, before)
                self.assertEqual(self.bytes_of(*self.EDITS), self.EDITS)
            self.remove(self.root)
            self.setUp()
            self.out = self.root / "release/edits"

    def test_a_kill_in_the_middle_of_bringing_merged_edits_home_is_picked_up(self):
        edits = {self.TALK: self.MINE, self.FAR: self.MINE}
        released = dict.fromkeys(edits, self.THEIRS)
        for kill in range(3):
            with self.subTest(kill=kill):
                self.write(self.root, edits)
                self.rehearse(released)
                self.check()
                self.run_it("aside", "--merge", self.plan)
                self.real(released)
                with self.dying(kill), self.assertRaises(KeyboardInterrupt):
                    self.run_it("back")
                self.run_it("back")
                self.assertEqual(self.bytes_of(*edits), dict.fromkeys(edits, self.BOTH))
            self.remove(self.root)
            self.setUp()

    def test_a_rollback_refuses_what_the_first_copies_lack(self):
        self.merged(self.EDITS, {**self.RELEASED, "mind/leeroy_mind/__init__.py": b"# released\n"})
        first, self.out = self.out, self.root / "release/undo"
        for name, words in ((self.TALK, "was edited since it was merged"),
                            ("README.md", "was edited since it was merged"),
                            ("mind/leeroy_mind/__init__.py", "was edited since the release, which changed it too")):
            with self.subTest(name):
                old = (self.root / name).read_bytes()
                self.put(self.root / name, old + b"newer\n")
                before, stashes = self.state(), self.git("stash", "list")
                self.refused(f"{name} {words}", "aside", "--undo", first)
                self.assertEqual((self.state(), self.git("stash", "list")), (before, stashes))
                self.put(self.root / name, old)

    def test_a_rollback_keeps_what_was_edited_since_elsewhere(self):
        self.merged(self.EDITS, self.RELEASED)
        first, self.out = self.out, self.root / "release/undo"
        self.put(self.root / self.BOOTH, b"newer\n")
        self.run_it("aside", "--undo", first)
        self.git("checkout", "-q", "HEAD~1")
        self.run_it("back")
        self.assertEqual(self.bytes_of(*self.EDITS), {**self.EDITS, self.BOOTH: b"newer\n"})

    def test_a_rollback_of_edits_that_were_never_merged_needs_none_of_this(self):
        self.write(self.root, {self.TALK: self.MINE})
        self.run_it("aside")
        self.run_it("back")
        first, self.out = self.out, self.root / "release/undo"
        self.refused("nothing was merged", "aside", "--undo", first)


if __name__ == "__main__":
    unittest.main()
