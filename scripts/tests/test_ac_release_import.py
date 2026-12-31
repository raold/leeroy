"""The import of a judged build's native tree and its rehearsal, on the made-up installation of test_ac_release.py: the
real ac-release.sh and its helpers, with stand-ins for the build, the servers and the databases."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import test_ac_release

SCRIPTS = Path(__file__).resolve().parents[1]
MODULES = {"mod-playerbots": "PLAYERBOTS", "mod-dungeon-clear": "DUNGEON_CLEAR",
           "mod-individual-progression": "INDIVIDUAL_PROGRESSION"}
FOLDERS = ("modules/mod-leeroy", *(f"patches/{name}" for name in MODULES))


def load(name):
    """A script as a module, or None while there is none: each test then fails by itself."""
    path = SCRIPTS / f"{name}.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def dist(*lines):
    return "\n".join(("# What each key does.", "[worldserver]", *lines)) + "\n"


class Judged(test_ac_release.Installation):
    """Live has each module's first patch. Main went on: a native merge, one that also brings the dojo, which is the
    judged build, and a native one that no set has judged. The second patches and mod-leeroy bring new keys."""

    CONF = {"mod-playerbots": "playerbots", "mod-dungeon-clear": "mod_dungeon_clear",
            "mod-individual-progression": "individualProgression"}
    KEYS = {"mod-playerbots": ["Playerbots.Old = 1", "Playerbots.New = 1", "Playerbots.Later = 1"],
            "mod-dungeon-clear": ["DungeonClear.SmartRest = 0\nDungeonClear.RestManaPct = 0\n"
                                  "DungeonClear.RestHealthPct = 55", 'DungeonClear.Way = "a b"',
                                  "DungeonClear.Later = 1"],
            "mod-individual-progression": ["IndividualProgression.Old = 1"]}
    RULES = json.dumps({"overlays": {"dungeon-gate": {"files": {"modules/mod_dungeon_clear.conf": {
        "DungeonClear.RestManaPct": {"value": "65", "why": "judged so"}}}}}})

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        made = cls("lay_out")  # once, in the template that each test copies
        made.root = cls.template
        made.lay_out()
        for name in ("series_of", "pins", "live", "base", "native", "build", "later", "sequence"):
            setattr(cls, name, getattr(made, name))

    def setUp(self):
        super().setUp()
        self.script, self.out = load("ac-release-import"), self.root.parent / "release"
        self.core = self.root / "azerothcore-wotlk"
        self.repos = {name: self.core / "modules" / name for name in MODULES}
        self.scratch = self.root.parent / "scratch"
        self.scratch.mkdir()
        self.addCleanup(setattr, tempfile, "tempdir", tempfile.tempdir)
        tempfile.tempdir = str(self.scratch)

    def lay_out(self):
        self.install_runner()
        self.core = self.root / "azerothcore-wotlk"
        self.repos, self.series_of = {}, {}
        for name in MODULES:
            repo, head = self.module(name)
            self.git_at(repo, "update-ref", "refs/remotes/origin/master", head)
            self.series_of[name] = self.series(repo, [
                {"payload.txt": f"{word}\n", f"conf/{self.CONF[name]}.conf.dist": dist(*self.KEYS[name][:number])}
                for number, word in enumerate(("one", "two", "three"), 1)])
            self.install(repo, name, 1)
            self.repos[name] = repo
        self.git_at(self.core, "init", "-q", "-b", "Playerbot")
        self.git_at(self.core, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-q",
                    "--allow-empty", "-m", "Core")
        self.pins = {name: self.git_at(repo, "rev-parse", "origin/master") for name, repo in self.repos.items()}
        first = {**self.patches(1), "modules/mod-leeroy/src/kept.cpp": "kept\n",
                 "modules/mod-leeroy/src/gone.cpp": "gone\n", "modules/mod-leeroy/src/changed.cpp": "old\n",
                 "modules/mod-leeroy/conf/mod_leeroy.conf.dist": dist("Leeroy.Old = 1"),
                 "README.md": "live's own\n"}
        for name, text in first.items():
            self.write(self.root / name, text)
        self.git("add", "-A")
        self.git("commit", "-qm", "What live has")
        self.live = self.base = self.git("rev-parse", "HEAD")
        self.publish({**first, "README.md": "main's\n", ".github/workflows/verify.yml": self.verify()},
                     message="What main had")
        self.native = self.publish({**self.patches(2), "modules/mod-leeroy/src/changed.cpp": "new\n",
                                    "modules/mod-leeroy/conf/mod_leeroy.conf.dist": dist("Leeroy.Old = 1",
                                                                                         "Leeroy.BridgeToken = t0p"),
                                    "modules/mod-leeroy/src/gone.cpp": None}, message="Native")
        self.build = self.publish({"modules/mod-leeroy/src/added.cpp": "added\n",
                                   "scripts/dojo/training-rules.json": self.RULES,
                                   "dojo/judge.py": "judge\n"}, message="Native, with the dojo")
        self.later = self.publish({**self.patches(3), "modules/mod-leeroy/src/later.cpp": "later\n"},
                                  message="Not judged")

    def patches(self, number):
        """The three modules' patches with this number."""
        return {path: text for of in self.series_of.values() for path, text in of.items() if f"/{number:04d}-" in path}

    def install(self, repo, name, number):
        mail = self.root.parent / f"{name}-{number}.patch"
        self.write(mail, self.series_of[name][f"patches/{name}/{number:04d}-step.patch"])
        self.git_at(repo, "am", "-q", str(mail))

    def verify(self, **other):
        return "env:\n" + "".join(f"  VERIFY_UPSTREAM_{word}_REF: {other.get(word) or self.pins[name]}\n"
                                  for name, word in MODULES.items())

    def run_it(self, command, *args, rc=0):
        self.assertIsNotNone(self.script, "there is no such script")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = self.script.main([command, "--root", str(self.root), "--out", str(self.out), *args])
        self.assertEqual(code, rc, out.getvalue())
        return out.getvalue()

    def rehearse(self, build=None, rc=0, core=None):
        return self.run_it("rehearse", "--build", build or self.build, "--core",
                           core or self.git_at(self.core, "rev-parse", "HEAD"), rc=rc)

    def rehearsed(self):
        """The notes of a rehearsal, for the tests of what comes after it: it takes seconds, and they are the same."""
        if not getattr(type(self), "kept", None):
            self.rehearse()
            type(self).kept = {path.name: path.read_text(encoding="utf-8") for path in self.out.iterdir()}
        for name, text in self.kept.items():
            self.write(self.out / name, text)

    def refused(self, words, said):
        self.assertRegex(said, f"REFUSED: .*{words}")

    def record(self):
        return json.loads((self.out / "import.json").read_text(encoding="utf-8"))

    def differ(self, one, other, *paths):
        """The files in which two commits differ."""
        return self.git("diff", "--name-only", one, other, "--", *paths).split()


class ImportTest(Judged):
    # The rehearsal

    def test_a_rehearsal_names_what_comes_and_changes_nothing(self):
        heads = {name: self.git_at(repo, "rev-parse", "HEAD") for name, repo in self.repos.items()}
        said = self.rehearse()
        self.original()
        self.assertEqual({name: self.git_at(repo, "rev-parse", "HEAD") for name, repo in self.repos.items()}, heads)
        self.assertEqual(self.actions(), "")
        record = self.record()
        self.assertEqual((record["live"], record["build"], record["merge"]), (self.live, self.build, self.native))
        self.assertEqual(record["patches"], {name: ["0002-step.patch"] for name in MODULES})
        for name in ("0002-step.patch", "modules/mod-leeroy: 1 added, 2 changed, 1 deleted"):
            self.assertIn(name, said)
        self.assertEqual(sorted(path.name for path in self.out.iterdir()), ["import.json", "modules.json"])
        self.assertEqual(list(self.scratch.iterdir()), [])
        self.refused("there already", self.rehearse(rc=1))

    def test_the_owner_s_edits_don_t_get_into_a_rehearsal(self):
        self.rehearse()
        tree = self.record()["tree"]
        self.write(self.root / "mind/app.py", "the owner's\n")
        self.write(self.root / "modules/mod-leeroy/src/kept.cpp", "the owner's\n")
        self.out = self.root.parent / "again"
        self.rehearse()
        self.assertEqual(self.record()["tree"], tree)
        self.assertEqual((self.root / "mind/app.py").read_text(), "the owner's\n")
        self.assertEqual((self.root / "modules/mod-leeroy/src/kept.cpp").read_text(), "the owner's\n")

    def test_the_rehearsal_notes_each_module_s_tree(self):
        self.rehearse()
        want = self.record()["modules"]
        for name, repo in self.repos.items():
            self.assertNotEqual(self.git_at(repo, "rev-parse", "HEAD^{tree}"), want[name])
            self.install(repo, name, 2)
            self.assertEqual(self.git_at(repo, "rev-parse", "HEAD^{tree}"), want[name])

    def test_a_build_that_was_never_main_itself_refuses(self):
        self.git("checkout", "-qb", "side", self.later)
        self.write(self.root / "modules/mod-leeroy/src/side.cpp", "side\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "Of a branch")
        side = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        self.git("reset", "-q", "--hard", self.later)
        self.git("merge", "-q", "--no-ff", "-m", "Merge side", side)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "release/test")
        self.refused("first-parent line", self.rehearse(side, rc=1))
        self.refused("first-parent line", self.rehearse("e" * 40, rc=1))
        self.assertFalse((self.out / "import.json").exists())

    def test_live_on_another_base_than_the_build_s_refuses(self):
        self.refused("core", self.rehearse(core="c" * 40, rc=1))
        for name, word in MODULES.items():
            with self.subTest(name):
                build = self.publish({".github/workflows/verify.yml": self.verify(**{word: "d" * 40})})
                self.refused(f"{name}.*dddddddd", self.rehearse(build, rc=1))
        for pins in ("env:\n", f"{self.verify()}  VERIFY_UPSTREAM_PLAYERBOTS_REF: {'d' * 39}\n",
                     f"{self.verify()}  VERIFY_UPSTREAM_PLAYERBOTS_REF:\n"):
            with self.subTest(pins=pins):  # none, or one that was cut beside a whole one
                self.refused("names no base for mod-playerbots", self.rehearse(
                    self.publish({".github/workflows/verify.yml": pins}), rc=1))

    def test_a_patch_number_below_an_installed_one_refuses(self):
        name = "patches/mod-dungeon-clear/0000-late.patch"
        build = self.publish({name: self.series_of["mod-dungeon-clear"]["patches/mod-dungeon-clear/0002-step.patch"],
                              "patches/mod-dungeon-clear/0002-step.patch": None}, parent=self.build)
        self.refused("0000-late.patch would go in below 0001-step.patch", self.rehearse(build, rc=1))

    def test_a_module_that_isn_t_clean_refuses(self):
        self.write(self.repos["mod-dungeon-clear"] / "payload.txt", "somebody's\n")
        self.refused("mod-dungeon-clear: dirty_repository", self.rehearse(rc=1))

    def test_a_build_without_news_or_a_folder_refuses(self):
        lacks = self.publish({name: None for name in self.git("ls-tree", "-r", "--name-only", self.build, "--",
                                                              "patches/mod-individual-progression").split()},
                             parent=self.build)
        self.refused("no patches/mod-individual-progression", self.rehearse(lacks, rc=1))
        self.rehearsed()
        self.run_it("import")
        self.out = self.root.parent / "again"
        self.refused("nothing to bring", self.rehearse(rc=1))

    def test_without_a_merge_to_name_it_refuses(self):
        """ac-release.sh takes no merge that also brings the dojo, and would pick one that the import doesn't hold."""
        only = self.publish({**self.patches(2), "dojo/judge.py": "x\n"}, parent=f"{self.native}~1")
        self.refused("no merge", self.rehearse(only, rc=1))

    def test_a_merge_with_a_file_that_live_has_already_isn_t_named(self):
        """Its pick would be empty, but ac-release.sh refuses the file itself."""
        self.write(self.root / "scripts/tool.sh", "tool\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "By hand")
        self.live = self.git("rev-parse", "HEAD")
        self.rehearse(self.publish({"scripts/tool.sh": "tool\n", "modules/mod-leeroy/src/more.cpp": "more\n"},
                                   parent=self.build))
        self.assertEqual(self.record()["merge"], self.native)

    # The import

    def test_the_import_is_the_build_s_in_four_folders_alone(self):
        self.rehearsed()
        self.run_it("import")
        self.assertEqual(self.git("rev-parse", "HEAD~1"), self.live)
        self.assertEqual(self.git("symbolic-ref", "--short", "HEAD"), "release/test")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.differ(self.build, "HEAD", *FOLDERS), [])
        self.assertTrue(all(name.startswith(FOLDERS) for name in self.differ(self.live, "HEAD")))
        source = self.root / "modules/mod-leeroy/src"
        self.assertEqual(sorted(path.name for path in source.iterdir()), ["added.cpp", "changed.cpp", "kept.cpp"])
        self.assertEqual((self.root / "README.md").read_text(), "live's own\n")
        self.assertFalse((self.root / "dojo").exists())

    def test_an_import_needs_the_checkout_as_rehearsed(self):
        self.refused("no rehearsal", self.run_it("import", rc=1))
        self.rehearsed()
        for name in ("mind/app.py", "modules/mod-leeroy/src/changed.cpp", "modules/mod-leeroy/src/added.cpp"):
            with self.subTest(name):
                path = self.root / name
                before = path.read_bytes() if path.exists() else None
                self.write(path, "the owner's\n")
                self.refused("isn't clean", self.run_it("import", rc=1))
                self.assertEqual(path.read_text(), "the owner's\n")
                self.assertEqual(self.git("rev-parse", "HEAD"), self.live)
                path.write_bytes(before) if before is not None else path.unlink()
        self.git("commit", "-q", "--allow-empty", "-m", "Somebody's")
        self.refused("moved since", self.run_it("import", rc=1))

    def test_an_import_unlike_its_rehearsal_changes_nothing(self):
        self.rehearsed()
        path = self.out / "import.json"
        path.write_text(json.dumps(dict(self.record(), tree="f" * 40)), encoding="utf-8")
        self.refused("another tree", self.run_it("import", rc=1))
        self.original()

    # Its way back

    def test_taking_it_back_gives_live_s_tree_once(self):
        self.rehearsed()
        self.run_it("import")
        self.run_it("undo")
        self.assertEqual(self.differ(self.live, "HEAD"), [])
        self.assertEqual(self.git("status", "--porcelain"), "")
        back = self.git("rev-parse", "HEAD")
        self.assertIn("nothing to take back", self.run_it("undo"))
        self.assertEqual(self.git("rev-parse", "HEAD"), back)

    def test_without_an_import_there_is_nothing_to_take_back(self):
        self.rehearsed()
        self.assertIn("nothing to take back", self.run_it("undo"))
        self.original()

    def test_somebody_s_work_on_it_isn_t_taken_back(self):
        self.rehearsed()
        self.run_it("import")
        self.write(self.root / "mind/app.py", "the owner's\n")
        head = self.git("rev-parse", "HEAD")
        self.refused("isn't clean", self.run_it("undo", rc=1))
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.git("commit", "-qam", "Somebody's")
        head = self.git("rev-parse", "HEAD")
        self.refused("moved since", self.run_it("undo", rc=1))
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    # Together with the unchanged ac-release.sh

    def test_ac_release_goes_on_after_the_import(self):
        self.rehearsed()
        record = self.record()
        self.run_it("import")
        head = self.git("rev-parse", "HEAD")
        said = self.run_release("--native", record["merge"])
        self.assertIn("already on the live branch; skipping", said)
        self.assertIn("release complete", said)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        for name, repo in self.repos.items():
            self.assertEqual((repo / "payload.txt").read_text(), "two\n")
            self.assertEqual(self.git_at(repo, "rev-parse", "HEAD^{tree}"), record["modules"][name])

    def test_after_a_failed_build_the_old_tree_comes_back(self):
        self.rehearsed()
        self.run_it("import")
        self.run_release("--native", self.record()["merge"], rc=2, FAIL_BUILD="1")
        self.run_it("undo")
        self.assertEqual(self.differ(self.live, "HEAD"), [])
        for repo in self.repos.values():
            self.assertEqual((repo / "payload.txt").read_text(), "one\n")

    def test_each_command_tells_first_what_it_will_do(self):
        self.assertIsNotNone(self.script, "there is no such script")
        self.rehearsed()
        seen, git = [], self.script._git

        def watched(repo, *args, **kw):
            if args[0] in ("merge", "revert"):
                seen.append((args[0], out.getvalue()))
            return git(repo, *args, **kw)
        for command, changes in (("import", "merge"), ("undo", "revert")):
            with self.subTest(command), contextlib.redirect_stdout(io.StringIO()) as out:
                seen.clear()
                self.script._git = watched
                self.assertEqual(self.script.main([command, "--root", str(self.root), "--out", str(self.out)]), 0)
                self.assertEqual([what for what, _ in seen], [changes])
                self.assertRegex(seen[0][1], r"(?s)WILL: .+WAY BACK: .+")


if __name__ == "__main__":
    unittest.main()
