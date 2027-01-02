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
        self.git("init", "-q", "-b", "main")
        self.build = self.commit("modules/a.cpp", "patches/0001.patch", "scripts/dojo/rules.json", "scripts/other.sh",
                                 "dojo/judge.py", "dojo/old.py")
        self.git("update-ref", "refs/remotes/origin/main", self.build)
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
        with patch.object(basis.raids, "provenance", return_value=dict(found)), \
                patch.object(basis, "rows", return_value=dict(creature="1")):
            got, tables = basis.read("layout")
        self.assertEqual({key: got[key] for key in found},  # nothing of the build's own changes
                         dict(revisions=dict(source=build or self.build, core="k"), worldserver_sha256="w"))
        self.assertEqual((set(got) - set(found), tables), ({"judge", "rows_sha256"}, dict(creature="1")))
        return got["judge"]

    def main(self, *names, **kw):
        """A commit on main after the build's, native changes and all."""
        self.git("checkout", "-q", "main")
        made = self.commit(*names, **kw)
        self.git("update-ref", "refs/remotes/origin/main", made)
        return made

    def judges(self, main, *also, says=None, build=None):
        """The judge's checkout as dojo/docs/gates.md makes it: the build's tree with dojo/ from `main`."""
        self.git("checkout", "-q", "--detach", build or self.build)
        self.git("rm", "-rq", "dojo")
        self.git("checkout", main, "--", "dojo")
        for name in also:
            (self.tree / name).parent.mkdir(parents=True, exist_ok=True)
            (self.tree / name).write_text("also", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", f"Judge: {main}" if says is None else says)

    def refused(self, why, **kw):
        with self.assertRaisesRegex(LayoutError, why):
            self.judge(**kw)

    def test_the_builds_own_commit_judges_it(self):
        self.assertEqual(self.judge(), self.build)

    def test_the_builds_tree_with_a_later_mains_dojo_is_named_by_that_commit(self):
        """Native merges in between don't matter: the checkout has the build's modules and patches."""
        self.main("modules/a.cpp", "patches/0002.patch", "scripts/dojo/rules.json", text="native")
        self.git("rm", "-q", "dojo/old.py")
        later = self.main("dojo/judge.py", "dojo/new.py", text="later")
        self.judges(later)
        self.assertFalse((self.tree / "dojo/old.py").exists())
        self.assertEqual(self.judge(), later)
        self.main("dojo/judge.py", text="newer still")
        self.judges(later)
        self.assertEqual(self.judge(), later)

    def test_a_later_main_as_a_whole_does_not_judge(self):
        self.main("dojo/judge.py", text="later")
        self.refused("neither the build's .* nor its tree with")

    def test_a_tree_that_is_not_the_builds_with_that_dojo_is_refused_by_the_folder(self):
        later = self.main("dojo/judge.py", "modules/a.cpp", text="later")
        for also, folder in (("modules/a.cpp", "modules"), ("patches/0009.patch", "patches"),
                             ("scripts/dojo/rules.json", "scripts"), ("new/file", "new"), ("dojo/judge.py", "dojo"),
                             ("dojo/extra.py", "dojo")):
            with self.subTest(also):
                self.judges(later, also)
                self.refused(f": {folder} differ")

    def test_a_folder_gone_from_the_builds_tree_is_refused(self):
        later = self.main("dojo/judge.py", text="later")
        self.judges(later)
        self.git("rm", "-rq", "patches")
        self.git("commit", "-q", "-m", f"Judge: {later}")
        self.refused(": patches differ")

    def test_a_judge_that_is_not_on_main_is_refused(self):
        self.git("checkout", "-q", "-b", "side", self.build)
        side = self.commit("dojo/judge.py", text="not merged")
        self.judges(side)
        self.refused("is not on origin/main")

    def test_a_commit_only_a_local_main_has_is_refused(self):
        self.git("checkout", "-q", "main")
        self.judges(self.commit("dojo/judge.py", text="not pushed"))
        self.refused("is not on origin/main")

    def test_a_commit_inside_a_merged_pull_request_is_refused(self):
        """Review I3: its merge list would leave out the request it is part of."""
        merge = self.merged(11, "The first", self.READ, self.WRITTEN)
        inside = self.git("rev-parse", f"{merge}^2")
        self.judges(inside)
        self.refused("is not on origin/main's own line")
        self.judges(merge)
        self.assertEqual(self.judge(), merge)

    def test_a_judge_that_does_not_follow_the_build_is_refused(self):
        before, self.build = self.build, self.main("dojo/judge.py", text="the build's")
        self.main("dojo/judge.py", text="after")
        self.judges(before)
        self.refused("does not follow the build's")

    def test_a_judge_or_a_build_this_checkout_does_not_hold_is_refused(self):
        later = self.main("dojo/judge.py", text="later")
        self.judges(later, says=f"Judge: {'1' * 40}")
        self.refused("does not hold 11111111")
        self.judges(later)
        self.refused("does not hold 22222222", build="2" * 40)

    def test_only_a_line_of_its_own_names_the_judge(self):
        later = self.main("dojo/judge.py", text="later")
        for says in (f"Not a Judge: {later}", f"Judge: {later[:12]}", f"Judge: {later} or so"):
            with self.subTest(says[:14]):
                self.judges(later, says=says)
                self.refused("neither the build's .* nor its tree with .* all 40 digits")

    def test_who_judged_is_named_even_if_it_may_not_run_the_build(self):
        later = self.main("dojo/judge.py", text="later")
        self.assertEqual(basis.named(self.build), later)  # `--judge` from main itself: a report's reading, no run
        self.judges(later)
        self.assertEqual(basis.named(self.build), later)
        (self.tree / "dojo/judge.py").write_text("not committed", encoding="utf-8")
        self.assertEqual(basis.named(self.build), self.git("rev-parse", "HEAD") + "-dirty")

    # What main merged between the build and the judge (PM, 2026-12-24)

    READ, WRITTEN = "dojo/leeroy_dojo/realm/a.py", "modules/mod-dojo/a.cpp"

    def merged(self, number, title, *names, squashed=False, says=None):
        """A pull request on main: one commit with the files it changes, merged as GitHub does it."""
        self.git("checkout", "-q", "-B", "side", "main")
        self.commit(*names, text=title)
        self.git("checkout", "-q", "main")
        if squashed:
            self.git("merge", "-q", "--squash", "side")
            self.git("commit", "-q", "-m", f"{title} (#{number})", "-m", "Merge pull request #1 from here")
        else:
            self.git("merge", "-q", "--no-ff", "side", "-m", says or f"Merge pull request #{number} from me/side",
                     "-m", title, "-m", "more of it (#2)")
        head = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", head)
        return head

    def test_the_merges_that_changed_the_binarys_side_are_listed(self):
        """One that changed the binary alone too: a later one may read its new lines (PM, 2026-12-24)."""
        self.merged(1, "before the build", self.READ, self.WRITTEN)
        build = self.git("rev-parse", "main")
        first = self.merged(11, "The first (of two)", self.READ, self.WRITTEN)
        self.merged(12, "Python alone", self.READ, "dojo/README.md")
        native = self.merged(13, "native alone", self.WRITTEN, "dojo/tests/test_a.py", "dojo/leeroy_dojo.md")
        second = self.merged(14, "A patch", self.READ, "patches/dojo/0001.patch", squashed=True)
        third = self.merged(15, "The rules", self.READ, "scripts/dojo/training-rules.json")
        self.merged(16, "Another script", self.READ, "scripts/ac-soap.py")
        self.merged(18, "Texts alone", "dojo/tests/test_a.py", "dojo/leeroy_dojo.md", "patches.md")
        judge = self.git("rev-parse", "main")
        self.merged(17, "after the judge", self.READ, self.WRITTEN)
        want = [dict(number=11, commit=first, title="The first (of two)", sides="both"),
                dict(number=13, commit=native, title="native alone", sides="binary only"),
                dict(number=14, commit=second, title="A patch", sides="both"),
                dict(number=15, commit=third, title="The rules", sides="both")]
        self.assertEqual(basis.merges(build, judge), want)
        self.assertEqual(basis.merges(build, judge + basis.DIRTY), want)
        self.assertEqual(basis.merges(build, build), [])
        self.git("config", "log.diffMerges", "combined")  # a person's setting
        self.assertEqual(basis.merges(build, judge), want)

    def test_a_commit_that_no_pull_request_brought_is_listed_too(self):
        made = self.main(self.READ, self.WRITTEN, text="by hand")
        other = self.merged(0, "By hand", self.READ, self.WRITTEN, says="Merge branch 'side'")
        self.assertEqual(basis.merges(self.build, other), [
            dict(number=None, commit=made, title="c", sides="both"),
            dict(number=None, commit=other, title="Merge branch 'side'", sides="both")])

    def test_a_file_moved_or_deleted_or_named_in_another_script_counts(self):
        self.main(self.READ, "modules/a.cpp", text="long enough to be found again " * 9)
        start = self.git("rev-parse", "main")
        self.git("mv", "modules/a.cpp", "dojo/a.txt")
        moved = self.main(self.READ, text="moved")
        self.git("rm", "-q", "patches/0001.patch")
        deleted = self.main(self.READ, text="deleted")
        accent = self.main(self.READ, "modules/\u00e9.cpp", text="accent")
        self.assertEqual([m["commit"] for m in basis.merges(start, accent)], [moved, deleted, accent])

    def test_no_list_is_not_an_empty_one(self):
        """Nobody can tell what lies between two commits this checkout does not hold, or that do not follow."""
        later = self.main(self.READ, self.WRITTEN, text="later")
        self.judges(later)
        own = self.git("rev-parse", "HEAD")  # what `named` falls back to: it changes dojo/ alone
        merge = self.merged(11, "The first", self.READ, self.WRITTEN)
        for build, judge in (("1" * 40, later), (self.build, "1" * 40), (later, self.build), (self.build, own),
                             (self.build, own + basis.DIRTY), (self.build, self.git("rev-parse", f"{merge}^2"))):
            with self.subTest(build=build, judge=judge):
                self.assertIsNone(basis.merges(build, judge))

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

    def test_a_copy_inside_another_checkout_is_refused(self):
        """Review M1: git ignores it, so it would pass as that checkout's own code."""
        (self.tree / ".git/info/exclude").write_text("/scratch/", encoding="utf-8")
        copy = self.tree / "scratch/x"
        copy.mkdir(parents=True)
        with patch.object(basis, "TREE", copy), self.assertRaisesRegex(LayoutError, "inside another checkout"):
            basis.running()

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
        client = SimpleNamespace(query=lambda *a, **k: query(None, *a, **k))
        with patch.object(basis.mysql, "Client", return_value=client):
            return basis.rows(layout), asked

    def test_every_base_table_of_the_world_has_its_checksum(self):
        got, asked = self.read(["creature", "spell_dbc"],
                               [["dojo_world.creature", "12"], ["dojo_world.spell_dbc", "0"]])
        self.assertEqual(got, dict(creature="12", spell_dbc="0"))
        self.assertIn("BASE TABLE", asked[0][0])
        self.assertIn("CHECKSUM TABLE `creature`, `spell_dbc`", asked[1][0])
        self.assertEqual({database for _, database in asked}, {"dojo_world"})

    def test_a_reading_that_is_not_whole_is_refused(self):
        for tables, sums in (([], []), (["a", "b"], [["dojo_world.a", "1"]]), (["a"], [["dojo_world.a", "NULL"]]),
                             (["a`b"], [["dojo_world.a`b", "1"]])):
            with self.subTest(tables=tables, sums=sums), self.assertRaisesRegex(LayoutError, "checksum"):
                self.read(tables, sums)

    def test_the_tables_the_server_writes_itself_are_left_out_by_name(self):
        got, asked = self.read(["creature", "updates", "updates_include", "version"],
                               [["dojo_world.creature", "1"], ["dojo_world.updates_include", "2"]])
        self.assertEqual(set(got), {"creature", "updates_include"})
        self.assertNotIn("`version`", asked[1][0])
        self.assertEqual(set(basis.SERVER_WRITES), {"updates", "version"})
        self.assertTrue(all(basis.SERVER_WRITES.values()))

    def test_one_hash_stands_for_every_tables(self):
        def hashed(tables):
            with patch.object(basis.raids, "provenance", return_value=dict(revisions=dict(source="b"))), \
                    patch.object(basis, "judge", return_value="c"), patch.object(basis, "rows", return_value=tables):
                return basis.read("layout")[0]["rows_sha256"]
        first = hashed(dict(a="1", b="2"))
        self.assertEqual(hashed(dict(b="2", a="1")), first)
        self.assertEqual(len({first, hashed(dict(a="2", b="1")), hashed(dict(a="1")), hashed(dict(a="1", c="2"))}), 4)

    def test_a_boot_on_other_rows_is_refused_by_the_tables_names(self):
        before = dict(creature="1", gone="2", same="3")
        with patch.object(basis, "rows", return_value=dict(creature="9", new="4", same="3")):
            with self.assertRaisesRegex(LayoutError, "changed since the run began: creature, gone, new$"):
                basis.hold("layout", before)
        with patch.object(basis, "rows", return_value=dict(before)):
            basis.hold("layout", before)


if __name__ == "__main__":
    unittest.main()
