"""What a build's stimuli and sets must share when a later commit's Python runs them (`realm.basis`)."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import basis
from leeroy_dojo.realm.layout import LayoutError

REAL = basis.TREE
ID = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false")


class CommitsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.tree = Path(temp.name)
        self.git("init", "-q")
        self.build = self.commit("modules/a.cpp", "patches/0001.patch", "scripts/dojo/rules.json", "dojo/judge.py")
        where = patch.object(basis, "TREE", self.tree)
        where.start()
        self.addCleanup(where.stop)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.tree), *ID, *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, *names, text="x"):
        for name in names:
            (self.tree / name).parent.mkdir(parents=True, exist_ok=True)
            (self.tree / name).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")

    def judge(self, build=None):
        """The build's source as a run keeps it, from this checkout's Python."""
        found = dict(revisions=dict(source=build or self.build, core="k"), worldserver_sha256="w")
        with patch.object(basis.raids, "provenance", return_value=dict(found)):
            got = basis.source("layout")
        self.assertEqual({key: got[key] for key in found}, found)  # nothing of the build's own changes
        self.assertEqual(set(got) - set(found), {"judge"})
        return got["judge"]

    def test_the_builds_own_commit_judges_it(self):
        self.assertEqual(self.judge(), self.build)

    def test_a_later_commit_that_changed_only_the_python_is_named_beside_the_builds(self):
        later = self.commit("dojo/judge.py", "scripts/ac-server.sh", "docs/modules/a.md", text="y")
        self.assertEqual(self.judge(), later)

    def test_a_later_commit_that_changed_what_the_build_was_made_from_is_refused(self):
        for name in ("modules/a.cpp", "modules/new/b.h", "patches/0002.patch", "scripts/dojo/rules.json"):
            with self.subTest(name):
                self.git("checkout", "-q", "--detach", self.build)
                self.commit(name, text="y")
                self.commit("dojo/judge.py", text="z")
                with self.assertRaisesRegex(LayoutError, f"1 file .*{name}.*new build"):
                    self.judge()

    def test_a_file_moved_out_of_the_modules_is_a_change(self):
        self.git("mv", "modules/a.cpp", "dojo/a.cpp")
        self.commit()
        with self.assertRaisesRegex(LayoutError, "modules/a.cpp"):
            self.judge()

    def test_a_change_taken_back_is_none(self):
        self.commit("modules/a.cpp", text="y")
        later = self.commit("modules/a.cpp")
        self.assertEqual(self.judge(), later)

    def test_a_commit_that_does_not_follow_the_builds_is_refused(self):
        beside = self.commit("dojo/judge.py", text="beside")
        self.git("checkout", "-q", "--detach", self.build)
        with self.assertRaisesRegex(LayoutError, "does not follow"):
            self.judge(build=beside)
        self.commit("dojo/judge.py", text="another")
        with self.assertRaisesRegex(LayoutError, "does not follow"):
            self.judge(build=beside)

    def test_a_build_commit_this_checkout_does_not_hold_is_refused(self):
        with self.assertRaisesRegex(LayoutError, "does not hold"):
            self.judge(build="1" * 40)

    def test_changes_nobody_committed_are_refused_whatever_the_commit(self):
        for name in ("dojo/judge.py", "dojo/new.py"):
            with self.subTest(name):
                (self.tree / name).write_text("not committed", encoding="utf-8")
                self.assertEqual(basis.running(), f"{self.build}-dirty")
                with self.assertRaisesRegex(LayoutError, "uncommitted"):
                    self.judge()
                self.git("add", "-A")
                self.git("reset", "-q", "HEAD")
                self.git("checkout", "-q", "--", "dojo/judge.py")

    def test_the_real_tree_is_the_checkout_of_this_code(self):
        self.assertTrue((REAL / "dojo/leeroy_dojo/realm/basis.py").is_file())

    def test_a_folder_that_is_no_checkout_is_refused(self):
        with tempfile.TemporaryDirectory() as bare, patch.object(basis, "TREE", Path(bare)):
            with self.assertRaisesRegex(LayoutError, "no git checkout"):
                basis.running()


class RowsTest(unittest.TestCase):
    def read(self, tables, sums):
        asked = []

        def query(_, sql, database=None, timeout=120):
            asked.append((sql, database))
            return [[name] for name in tables] if "information_schema" in sql else sums

        layout = SimpleNamespace(server=SimpleNamespace(root_cnf="x"), schemas=dict(world="dojo_world"))
        with patch.object(basis.mysql, "Client", lambda *_: SimpleNamespace(query=lambda *a, **k: query(None, *a, **k))):
            return basis.rows(layout), asked

    def test_every_base_table_of_the_world_has_its_checksum(self):
        got, asked = self.read(["creature", "spell_dbc"], [["dojo_world.creature", "12"], ["dojo_world.spell_dbc", "0"]])
        self.assertEqual(got, dict(creature="12", spell_dbc="0"))
        self.assertIn("BASE TABLE", asked[0][0])
        self.assertIn("CHECKSUM TABLE `creature`, `spell_dbc`", asked[1][0])
        self.assertEqual({database for _, database in asked}, {"dojo_world"})

    def test_a_reading_that_is_not_whole_is_refused(self):
        for tables, sums in (([], []), (["a", "b"], [["dojo_world.a", "1"]]), (["a"], [["dojo_world.a", "NULL"]]),
                             (["a`b"], [["dojo_world.a`b", "1"]])):
            with self.subTest(tables=tables, sums=sums), self.assertRaisesRegex(LayoutError, "checksum"):
                self.read(tables, sums)

    def test_what_changed_is_named_by_table(self):
        before = dict(creature="1", gone="2", same="3")
        self.assertEqual(basis.moved(before, dict(creature="9", new="4", same="3")), ["creature", "gone", "new"])
        self.assertEqual(basis.moved(before, dict(before)), [])


if __name__ == "__main__":
    unittest.main()
