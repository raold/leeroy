"""`ac-release-native.py`: what it prints before a judged dungeon goes live, and patch numbers below an installed
one."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

import release_records as records
from release_records import FULL, JudgedCase, PROBE, ROOT, SETS, SMALL, STIM, git, init, sha

release = records.command()


class NumberTest(unittest.TestCase):
    """No patch goes in below one that is installed: the order of the series is the order the judged build had."""

    def check(self, series, missing, live=None):
        def files(numbers):
            return [f"{n:04d}-A-patch.patch" for n in numbers]
        if live is None:
            live = [number for number in series if number not in missing]
        return records.part("numbers").check_numbers("mod-playerbots", files(series), files(missing), files(live))

    def test_later_numbers_go_in_with_or_without_a_gap(self):
        self.assertEqual(self.check((90, 91, 92, 94, 118), (92, 94, 118)), [])
        self.assertEqual(self.check((1, 2, 3), (1, 2, 3)), [])  # nothing is installed
        self.assertEqual(self.check((1, 2, 3), ()), [])

    def test_a_late_lower_number_refuses_and_names_both_files(self):
        [why] = self.check((90, 91, 92, 106, 118), (106,))
        self.assertIn("0106-A-patch.patch", why)
        self.assertIn("0118-A-patch.patch", why)
        self.assertEqual(len(self.check((1, 2, 3), (1,))), 1)

    def test_a_patch_that_the_build_lacks_refuses(self):
        [why] = self.check((90, 92), (92,), live=(90, 91))
        self.assertIn("0091-A-patch.patch", why)
        self.assertIn("0095-A-patch.patch", " ".join(self.check((90, 91), (95,), live=(90, 91))))

    def test_what_is_live_and_what_is_missing_are_the_whole_series_and_share_nothing(self):
        """A patch in neither list counted as installed (I9)."""
        for series, missing, live, named in (((90, 91, 92), (92,), (90,), "0091.*neither"),
                                             ((90, 91), (91,), (90, 91), "0091.*both"), ((), (), (), "no series")):
            with self.subTest(named=named):
                self.assertRegex(" ".join(self.check(series, missing, live)), named)


class JournalTest(unittest.TestCase):
    """The same rule on a real plan: the journal of ac-release-patches.py, the build's series and the one that live had
    before the import."""
    MODULES = ("mod-playerbots", "mod-dungeon-clear", "mod-individual-progression")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-native-journal-")
        self.addCleanup(temporary.cleanup)
        self.repo, self.path = Path(temporary.name) / "repo", Path(temporary.name) / "modules.json"
        init(self.repo)
        self.live = self.commit(*(f"{module}/000{n}-x.patch" for module in self.MODULES for n in (1, 2)),
                                "mod-ollama-chat/0001-x.patch")
        self.build = self.commit("mod-playerbots/0004-x.patch", "mod-dungeon-clear/0003-x.patch")
        self.missing = {"mod-playerbots": ["0004-x.patch"], "mod-dungeon-clear": ["0003-x.patch"],
                        "mod-individual-progression": [], "mod-ollama-chat": []}

    def commit(self, *patches):
        for name in patches:
            path = self.repo / "patches" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "patches")
        return git(self.repo, "rev-parse", "HEAD")

    def run_it(self, text=None, build=None, live=None):
        """The exit code and what the command said."""
        said = dict(version=1, modules=[dict(name=name, patches=[dict(name=patch) for patch in patches])
                                        for name, patches in self.missing.items()])
        self.path.write_text(json.dumps(said) if text is None else text, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            try:
                code = release.main(["numbers", "--repo", str(self.repo), "--journal", str(self.path),
                                     "--build", build or self.build, "--live", live or self.live])
            except SystemExit:
                self.fail("the command has no such check")
            except Exception as error:  # noqa: BLE001 - a stack trace is no reason
                self.fail(f"the command stopped: {error!r}")
        return code, out.getvalue()

    def refused(self, words, *args, **kw):
        code, said = self.run_it(*args, **kw)
        self.assertEqual(code, 1, said)
        self.assertRegex(said, f"REFUSED: .*{words}")

    def test_later_numbers_go_in_and_are_named(self):
        code, said = self.run_it()
        self.assertEqual(code, 0, said)
        self.assertRegex(said, "mod-playerbots: 1 patch goes in: 0004-x.patch")
        self.assertRegex(said, "mod-individual-progression: nothing goes in")

    def test_a_number_below_an_installed_one_refuses(self):
        self.missing["mod-dungeon-clear"] = ["0001-x.patch", "0003-x.patch"]
        self.refused("0001-x.patch would go in below 0002-x.patch")

    def test_a_patch_that_only_live_has_refuses(self):
        live = self.commit("mod-dungeon-clear/0009-x.patch")
        self.refused("mod-dungeon-clear: live has 0009-x.patch", live=live)

    def test_a_module_that_the_import_doesn_t_bring_gets_nothing(self):
        self.missing["mod-ollama-chat"] = ["0002-x.patch"]
        self.refused("mod-ollama-chat: 0002-x.patch")

    def test_a_module_without_a_plan_or_a_series_refuses(self):
        for module in self.MODULES:
            with self.subTest(module=module):
                kept = self.missing.pop(module)
                self.refused(f"{module}: not in the journal")
                self.missing[module] = kept
        for side in ("build", "live"):
            with self.subTest(side=side):
                self.refused("no series in eeeeeeee", **{side: "e" * 40})

    def test_a_damaged_journal_refuses_in_words(self):
        whole = dict(version=1, modules=[dict(name=name, patches=[]) for name in self.missing])
        for text in ("{", "[]", "null", "{}", json.dumps(dict(whole, version=2)),
                     json.dumps(dict(whole, modules=["x"])),
                     json.dumps(dict(whole, modules=whole["modules"] + [dict(name="mod-playerbots", patches=[])])),
                     json.dumps(dict(whole, modules=[dict(name=name) for name in self.missing])),
                     json.dumps(dict(whole, modules=[dict(name=name, patches=[{}]) for name in self.missing]))):
            with self.subTest(text=text[:90]):
                self.refused("journal", text)


class CommandTest(JudgedCase):
    def test_the_release_s_self_test_runs_every_file_of_these(self):
        """CI calls ac-release.sh, and the patches' tests by themselves."""
        tests = ROOT / "scripts" / "tests"
        text = (tests / "ac-release.sh").read_text(encoding="utf-8")
        alone = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        files = {path.name for pattern in ("test_ac_release*.py", "test_release_*.py") for path in tests.glob(pattern)}
        self.assertLessEqual({"test_release_sets.py", "test_ac_release_import.py"}, files)
        self.assertEqual({name for name in files if not re.search(
            rf'(?m)^(?:exec )?"\$python" "\$scripts/tests/{re.escape(name)}"$', text)}, {"test_ac_release_patches.py"})
        self.assertIn("run: python3 scripts/tests/test_ac_release_patches.py\n", alone)

    def test_a_yes_prints_everything_it_rests_on(self):
        """With the hash of each report, so that a person can look at what decided (I6)."""
        self.hold(SETS, "tp-1")
        self.report["voids"] = [dict(plan="tp-1", set="A", seed=17, void="game")]
        self.approvals = ["finding bots-inside the restart test passed all four cases"]
        said = self.goes_on()
        for words in (f"brc.* build {self.build}.*judged by {self.judge}", "overlay dungeon-gate", "mode read"):
            self.assertRegex(said, words)
        folders = [SETS, STIM, *(path.name for path in self.runs.glob("*-sota-*"))]
        self.assertEqual(len(folders), 6)
        for folder in folders:
            self.assertIn(f"{folder} {sha(self.runs / folder / 'report.json')}", said)
        self.assertIn(f"approvals {sha(self.data / 'approvals.txt')}", said)
        self.assertRegex(said, f"used: {self.approvals[0]}\n +for: .*never in the released one")
        self.assertRegex(said, r"used: guard .*\n +for: ")
        self.assertNotIn("REFUSED", said)

    def test_strand_s_own_test_has_to_have_passed_on_this_build_too(self):
        for hour, words in ((0, "strand: 0 probe"), (1, "strand: 0 7v7"), (3, "strand: 1 full run")):
            with self.subTest(hour=hour):
                self.setUp()
                run = next(self.runs.glob(f"*_{hour:02d}0000-sota-*"))
                records.shutil.rmtree(run)
                self.refused(words)
        self.setUp()
        other = dict(records.SOURCE, revisions=dict(records.SOURCE["revisions"], source=self.before))
        for run in self.runs.glob("*-sota-*"):
            records.shutil.rmtree(run)
        for hour, run in enumerate((PROBE, SMALL, FULL, FULL)):
            self.realm.strand(hour, run, source=other)
        self.assertRegex(self.refused("strand: 0 full run"), f"another build.*{self.before[:8]}")

    def test_without_the_approvals_file_it_refuses(self):
        self.refused("approvals.txt", change=lambda: (self.data / "approvals.txt").unlink())

    def test_every_part_has_to_be_named(self):
        """--dungeon too, or any dungeon's report would open this release (C6)."""
        self.goes_on()
        for name in ("repo", "run", "sha", "strand", "build", "dungeon", "approvals"):
            with self.subTest(name=name):
                at = self.argv.index(f"--{name}")
                code, said = self.command(self.argv[:at] + self.argv[at + 2:])
                self.assertEqual(code, 2)
                self.assertIn(f"--{name}", said)

    def test_it_writes_nothing_beside_the_runs(self):
        self.answer()

        def held():
            return {path: (sha(path), path.stat().st_mtime_ns) for path in self.data.rglob("*") if path.is_file()}
        before = held()
        self.assertEqual(self.command(self.argv)[0], 0)
        self.assertEqual(held(), before)

    def test_a_report_that_changes_while_it_is_read_refuses(self):
        """What was hashed is what decided (S12): here the judge is asked, and then the file is another one. The last
        look at every file comes after the last one was read."""
        for part, name, file in (("sets", "ask", self.runs / SETS / "report.json"),
                                 ("approvals", "signed", self.runs / SETS / "state.json"),
                                 ("approvals", "signed", next(self.realm.logs.glob("*.out")))):
            with self.subTest(after=name, file=file.name):
                self.answer()
                before = file.read_bytes()

                def then(*args, asked=getattr(records.part(part), name), file=file):
                    said = asked(*args)
                    file.write_bytes(file.read_bytes() + b"\n")
                    return said
                with mock.patch.object(records.part(part), name, then):
                    code, said = self.command(self.argv)
                file.write_bytes(before)
                self.assertEqual(code, 1, said)
                self.assertRegex(said, rf"{file.name} changed")


if __name__ == "__main__":
    unittest.main()
