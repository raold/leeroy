"""`ac-release-native.py`: what it prints before a judged dungeon goes live, and patch numbers below an installed
one."""
from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
from unittest import mock

import release_records as records
from release_records import JudgedCase, ROOT, SETS, STIM, sha

release = records.command()


class NumberTest(unittest.TestCase):
    """No patch goes in below one that is installed: the order of the series is the order the judged build had."""

    def check(self, series, missing, live=None):
        def files(numbers):
            return [f"{n:04d}-A-patch.patch" for n in numbers]
        if live is None:
            live = [number for number in series if number not in missing]
        return release.check_numbers("mod-playerbots", files(series), files(missing), files(live))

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


class CommandTest(JudgedCase):
    def test_the_release_s_self_test_runs_every_file_of_these(self):
        """CI calls ac-release.sh alone."""
        tests = ROOT / "scripts" / "tests"
        text = (tests / "ac-release.sh").read_text(encoding="utf-8")
        files = [tests / "test_ac_release.py", tests / "test_ac_release_native.py", *tests.glob("test_release_*.py")]
        self.assertEqual(len(files), 5)
        for path in files:
            self.assertRegex(text, rf'(?m)^(?:exec )?"\$python" "\$scripts/tests/{path.name}"$')

    def test_a_yes_prints_everything_it_rests_on(self):
        """With the hash of each report, so that a person can look at what decided (I6)."""
        self.hold(SETS, "tp-1")
        self.report["voids"] = [dict(plan="tp-1", set="A", seed=17, void="game")]
        self.approvals = ["finding bots-inside the restart test passed all four cases"]
        said = self.goes_on()
        for words in (f"brc.* build {self.build}.*judged by {self.judge}", "overlay dungeon-gate", "mode read"):
            self.assertRegex(said, words)
        for folder in (SETS, STIM):
            self.assertIn(f"{folder} {sha(self.runs / folder / 'report.json')}", said)
        self.assertIn(f"approvals {sha(self.data / 'approvals.txt')}", said)
        self.assertRegex(said, f"used: {self.approvals[0]}\n +for: .*never in the released one")
        self.assertRegex(said, r"used: guard .*\n +for: ")
        self.assertNotIn("REFUSED", said)

    def test_without_strand_s_own_check_nothing_is_released(self):
        self.goes_on()
        self.assertEqual(self.command(self.argv, strand=False), (1, "REFUSED: strand: its check isn't there\n"))

    def test_without_the_approvals_file_every_reason_is_named_all_the_same(self):
        """M8."""
        self.report["paused"] = "x"
        said = self.refused("approvals.txt can't be read", change=lambda: (self.data / "approvals.txt").unlink())
        for words in ("paused", "guard: no signed line"):
            self.assertRegex(said, words)

    def test_it_leaves_no_compiled_files_beside_itself(self):
        """It is started in the live checkout (M10)."""
        here = self.data / "scripts"
        shutil.copytree(ROOT / "scripts" / "release_checks", here / "release_checks",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "scripts" / "ac-release-native.py", here)
        done = subprocess.run([sys.executable, "-I", str(here / "ac-release-native.py"), "report", "--help"],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([path.name for path in here.rglob("__pycache__")], [])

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
                                 ("approvals", "signed", self.runs / SETS / "s1" / "boot-Server.log"),
                                 ("approvals", "signed", self.realm.logs / "worldserver-20261220_120100.out")):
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
