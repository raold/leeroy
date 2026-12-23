"""R12 (task9-prereg.md, PM 2026-12-23): the foreground-game check a dojo runner calls before every world start and
through every run. Free only on the check's own free answer; anything unknown is busy, and every busy reason names
fg_game."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from leeroy_dojo.realm import fggame


class FakeRun:
    def __init__(self, returncode=0, stdout="", raises=None):
        self.returncode, self.stdout, self.raises = returncode, stdout, raises
        self.calls = []

    def __call__(self, argv, **kw):
        self.calls.append((list(argv), kw))
        if self.raises is not None:
            raise self.raises
        return SimpleNamespace(returncode=self.returncode, stdout=self.stdout, stderr="")


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.script = Path(self.temp.name) / "fg_game.py"
        self.script.write_text("", encoding="utf-8")

    def test_the_script_comes_from_its_environment_variable(self):
        self.assertEqual(fggame.script_path({fggame.ENV: str(self.script)}), self.script)
        self.assertIsNone(fggame.script_path({}))
        self.assertIsNone(fggame.script_path({fggame.ENV: ""}))

    def test_watch_holds_on_the_check_isolated_and_goes_on_only_when_free(self):
        run = FakeRun(returncode=0)
        self.assertIsNone(fggame.watch(600, self.script, run=run))
        argv, kw = run.calls[0]
        self.assertEqual(argv, [sys.executable, "-I", str(self.script), "watch", "600"])
        self.assertGreater(kw.get("timeout", 0), 600)

    def test_watch_at_its_cap_is_busy(self):
        why = fggame.watch(600, self.script, run=FakeRun(returncode=2))
        self.assertIsNotNone(why)
        self.assertIn("fg_game", why)

    def test_no_check_configured_or_found_is_busy_never_free(self):
        for script in (None, Path(self.temp.name) / "missing.py"):
            with self.subTest(script=script):
                run = FakeRun(returncode=0)
                self.assertIn("fg_game", fggame.watch(600, script, run=run))
                self.assertIn("fg_game", fggame.now(script, run=run))
                self.assertEqual(run.calls, [])

    def test_a_check_that_fails_to_answer_is_busy(self):
        for raises in (OSError("no python"), subprocess.TimeoutExpired("x", 1)):
            with self.subTest(raises=type(raises).__name__):
                self.assertIn("fg_game", fggame.watch(600, self.script, run=FakeRun(raises=raises)))
                self.assertIn("fg_game", fggame.now(self.script, run=FakeRun(raises=raises)))
        self.assertIn("fg_game", fggame.watch(600, self.script, run=FakeRun(returncode=1)))

    def test_now_is_free_only_on_its_zero(self):
        run = FakeRun(stdout="0\n")
        self.assertIsNone(fggame.now(self.script, run=run))
        self.assertEqual(run.calls[0][0], [sys.executable, "-I", str(self.script), "now"])
        for stdout, code in (("1\n", 0), ("", 0), ("free\n", 0), ("0\n", 1)):
            with self.subTest(stdout=stdout, code=code):
                self.assertIn("fg_game", fggame.now(self.script, run=FakeRun(returncode=code, stdout=stdout)))


if __name__ == "__main__":
    unittest.main()
