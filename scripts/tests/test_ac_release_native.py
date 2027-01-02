"""`ac-release-native.py`: what it prints before a judged dungeon goes live, and patch numbers below an installed
one."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from test_ac_release import BASH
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


class SelfTest(unittest.TestCase):
    """CI calls tests/ac-release.sh, which runs these files, in three jobs, and the patches' tests by themselves."""
    TESTS = ROOT / "scripts" / "tests"

    def setUp(self):
        self.files = {path.name for pattern in ("test_ac_release*.py", "test_release_*.py")
                      for path in self.TESTS.glob(pattern)} - {"test_ac_release_patches.py"}

    def ran(self, jobs, *part, fails=""):
        """How the script ended, the files that it ran and all it said, with a stub that only names each file."""
        with tempfile.TemporaryDirectory() as folder:
            stub = Path(folder) / "python"
            stub.write_text('#!/bin/sh\necho "ran ${1##*/}"\ncase "$1" in */' + (fails or "none")
                            + ') echo "why it failed"; exit 1;; esac\n', encoding="utf-8", newline="\n")
            stub.chmod(0o755)
            done = subprocess.run([BASH, (self.TESTS / "ac-release.sh").as_posix(), *part], capture_output=True,
                                  text=True, env={**os.environ, "AC_RELEASE_TEST_PYTHON": stub.as_posix(),
                                                  "AC_RELEASE_TEST_JOBS": str(jobs)})
        return done.returncode, sorted(re.findall(r"(?m)^ran (\S+)$", done.stdout)), done.stdout

    def test_it_runs_every_file_once(self):
        self.assertLessEqual({"test_release_sets.py", "test_ac_release_import.py"}, self.files)
        for jobs in (1, 4):
            with self.subTest(jobs=jobs):
                self.assertEqual(self.ran(jobs)[:2], (0, sorted(self.files)))
        self.assertIn("run: python3 scripts/tests/test_ac_release_patches.py\n",
                      (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))

    def test_each_part_runs_its_own_files(self):
        """The scripts' tests, those of what a release checks, and those of the judged sets, which take the longest."""
        scripts = {name for name in self.files if name.startswith("test_ac_release")}
        sets = {"test_release_sets.py"}
        for part, files in (("scripts", scripts), ("checks", self.files - scripts - sets), ("sets", sets)):
            with self.subTest(part=part):
                self.assertEqual(self.ran(4, part)[:2], (0, sorted(files)))

    def test_a_part_that_it_does_not_know_runs_nothing_and_fails(self):
        """A misspelt part must not leave a job that tests nothing and passes."""
        for part in (("set",), ("",), ("files",), ("scripts checks",), ("scripts", "checks"), ("sets", ""),
                     ("only", "test_release_sets.py"), ("test_release_sets.py",)):
            with self.subTest(part=part):
                self.assertEqual(self.ran(4, *part)[:2], (2, []))

    def test_a_file_that_fails_fails_it_and_stops_no_other(self):
        for jobs in (1, 4):
            for name in ("test_ac_release.py", "test_release_shown.py", "test_ac_release_judged.py"):
                with self.subTest(jobs=jobs, name=name):
                    code, ran, said = self.ran(jobs, fails=name)
                    self.assertNotEqual(code, 0)
                    self.assertEqual(ran, sorted(self.files))
                    self.assertIn("why it failed", said)


class CommandTest(JudgedCase):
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

    def built(self):
        return dict(records.SOURCE, revisions=dict(records.SOURCE["revisions"], source=self.build))

    def test_what_strand_s_test_needs_signed_is_asked_for(self):
        """All of its own tests ask `strand.check`; nothing noticed when the command dropped its needs (I15)."""
        run = self.realm.strand(4, FULL, source=self.built(), error="RA closed the connection", played=2, ok=False)
        self.refused(f"strand: no signed line for {run.name}")
        out = sorted(self.realm.logs.glob("worldserver-20261220_04*.out"))[-1]
        self.approvals = [f"strand {run.name} {sha(run / 'report.json')} {out} {sha(out)}"]
        self.assertIn(f"used: {self.approvals[0]}", self.goes_on())

    def test_a_killed_runner_of_strand_s_test_is_judged_by_the_judge_s_own_code(self):
        def quiet(seen):
            for played in seen["rounds"]:
                played["gate_destroyed_ms"] = [-1] * 6
        for seen, on in ((None, True), ({"sa-normal-1": quiet}, False)):
            with self.subTest(on=on):
                self.setUp()
                run = self.realm.strand(4, FULL, source=self.built(), played=1, killed=True, seen=seen)
                out = sorted(self.realm.logs.glob("worldserver-20261220_04*.out"))[-1]
                self.approvals = [f"strand {run.name} none {out} {sha(out)} the power went out"]
                if on:
                    self.assertRegex(self.goes_on(), "for: .*finished sa-normal-1")
                else:
                    self.refused(f"strand: {run.name}.* lost: sa-normal-1")

    def test_strand_s_runs_beside_the_sets_are_read_whatever_folder_is_named(self):
        """A lost one there wasn't seen (T3). And no run counts twice because it is in both."""
        other = records.Realm(self.data / "elsewhere")
        for hour, run in enumerate((PROBE, SMALL, FULL, FULL)):
            other.strand(hour + 5, run, source=self.built())
        self.answer()
        self.argv[self.argv.index("--strand") + 1] = str(other.runs)
        self.assertEqual(self.command(self.argv)[0], 0)
        lost = self.realm.strand(9, FULL, source=self.built(), spoil={"sa-led": "behavior"})
        code, said = self.command(self.argv)
        self.assertEqual(code, 1)
        self.assertRegex(said, f"strand: {lost.name} did not pass")
        shutil.rmtree(lost)
        for path in sorted(self.runs.glob("*-sota-*"))[1:]:  # a probe is left, and one full run in both folders
            shutil.rmtree(path)
        for path in sorted(other.runs.glob("*-sota-*"))[2:3]:
            shutil.rmtree(path)
        [last] = other.runs.glob("*_080000-sota-*")
        shutil.copytree(last, self.runs / last.name)
        code, said = self.command(self.argv)
        self.assertEqual(code, 1)
        self.assertRegex(said, f"strand: {last.name} is in two folders")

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
