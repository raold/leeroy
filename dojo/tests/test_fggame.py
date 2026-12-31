"""R12 (task9-prereg.md, PM 2026-12-23): the foreground-game check a dojo runner calls before every world start and
through every run. Free only on the check's own free answer; anything unknown is busy, and every busy reason names
fg_game."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from leeroy_dojo.realm import fggame, mysql, world


class FakeRun:
    def __init__(self, returncode=0, stdout="", raises=None, stderr=""):
        self.returncode, self.stdout, self.raises, self.stderr = returncode, stdout, raises, stderr
        self.calls = []

    def __call__(self, argv, **kw):
        self.calls.append((list(argv), kw))
        if self.raises is not None:
            raise self.raises
        return SimpleNamespace(returncode=self.returncode, stdout=self.stdout, stderr=self.stderr)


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

    def test_only_a_process_the_check_names_is_a_game(self):
        """Second look at the unread lines, I2 and m8: the check answers "1" too when it can't read the process list,
        and only its stderr tells the two apart. The sets let a stimulus go that a game stopped, so anything else, a
        change in the check's wording too, stops the run as an answer it did not give."""
        game = "12:00:00 busy: game 007FirstLight 8.1 GB\n"
        for said in (game, "12:00:00 busy: library foo 2.4 GB; unknown bar 4.5 GB\n",
                     "12:00:00 busy: unknown foo 4.5 GB (path hidden)\n"):
            with self.subTest(said=said):
                self.assertEqual(fggame.now(self.script, run=FakeRun(stdout="1\n", stderr=said)), fggame.BUSY)
        silent = [dict(stdout="1\n", stderr=said) for said in (
            "12:00:00 busy: process list failed\n", "12:00:00 busy: process list failed (unknown error)\n",
            "12:00:00 busy: \n", "12:00:00 free\n", "", None)]
        silent += [dict(returncode=1, stdout="1\n", stderr=game), dict(returncode=1, stdout="0\n", stderr=game),
                   dict(stdout="", stderr=game), dict(stdout="busy\n", stderr=game), dict(raises=OSError("no python")),
                   dict(raises=subprocess.TimeoutExpired("x", 1))]
        for how in silent:
            with self.subTest(how=how):
                why = fggame.now(self.script, run=FakeRun(**how))
                self.assertRegex(why or "", "^fg_game: ")
                self.assertNotEqual(why, fggame.BUSY)
        for script in (None, Path(self.temp.name) / "missing.py"):
            self.assertNotIn(fggame.now(script, run=FakeRun(stdout="1\n", stderr=game)), (None, fggame.BUSY))


class WorldStartHoldTest(unittest.TestCase):
    """The PM's ruling (2026-12-23, Q4): every world boot holds on the check in world.start, after preflight and
    before anything else runs, through a reader the tests stub; a busy or unknown hold refuses the boot, naming
    fg_game."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        # The trace refusal runs before the hold and fails closed: the realm's configs exist, untraced.
        (root / "configs/modules").mkdir(parents=True)
        (root / "configs/worldserver.conf").write_text("", encoding="utf-8")
        (root / "configs/modules/playerbots.conf").write_text("Playerbots.Enabled = 1\n", encoding="utf-8")
        self.lay = SimpleNamespace(logs=root, runtime=root, run_dir=root / "run", ports={"ra": 1},
                                   configs=root / "configs")
        self.order = []
        patches = [
            mock.patch.object(world, "preflight", side_effect=lambda _: self.order.append("preflight")),
            mock.patch.object(world, "_require_mysql", side_effect=lambda _: self.order.append("mysql")),
            mock.patch.object(world, "_ports_free", side_effect=lambda _: self.order.append("ports")),
            mock.patch.object(world, "link_exe_configs"),
            mock.patch.object(world, "worldserver_args", return_value=["worldserver.exe"]),
            mock.patch.object(mysql, "spawn_detached", side_effect=self.spawned),
            mock.patch.object(mysql, "port_listening", return_value=True),
            mock.patch.object(world, "ra"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def spawned(self, *_, **__):
        self.order.append("spawn")
        return 4242

    def hold(self, why):
        def watch(cap_s):
            self.order.append(("hold", cap_s))
            return why
        return watch

    def test_every_boot_holds_after_preflight_and_before_anything_runs(self):
        self.assertEqual(world.start(self.lay, log=lambda _: None, fg_watch=self.hold(None)), 4242)
        self.assertEqual(self.order, ["preflight", ("hold", world.FG_GAME_CAP_S), "mysql", "ports", "spawn"])
        self.assertGreaterEqual(world.FG_GAME_CAP_S, 3600)

    def test_a_busy_or_unknown_hold_refuses_the_boot_naming_fg_game(self):
        for why in ("fg_game: busy at the 14400 s cap", "fg_game: no check configured (LEEROY_DOJO_FG_GAME)"):
            with self.subTest(why=why):
                self.order.clear()
                with self.assertRaises(world.FgGameBusy) as caught:
                    world.start(self.lay, log=lambda _: None, fg_watch=self.hold(why))
                self.assertIsInstance(caught.exception, world.WorldError)
                self.assertIn("fg_game", str(caught.exception))
                self.assertEqual(self.order, ["preflight", ("hold", world.FG_GAME_CAP_S)])

    def test_a_ready_check_runs_after_the_hold_and_before_anything_starts(self):
        """r1 M-4: the caller's last check (the live realm read again) runs after the hold, right before the boot; its
        error refuses the boot before anything runs."""
        ready = lambda: self.order.append("ready")  # noqa: E731
        self.assertEqual(world.start(self.lay, log=lambda _: None, fg_watch=self.hold(None), ready=ready), 4242)
        self.assertEqual(self.order, ["preflight", ("hold", world.FG_GAME_CAP_S), "ready", "mysql", "ports", "spawn"])

        def refuse():
            self.order.append("ready")
            raise world.WorldError("the live realm stops the Stonecore stimuli before a boot: owner online")
        self.order.clear()
        with self.assertRaises(world.WorldError):
            world.start(self.lay, log=lambda _: None, fg_watch=self.hold(None), ready=refuse)
        self.assertEqual(self.order, ["preflight", ("hold", world.FG_GAME_CAP_S), "ready"])

    def test_the_default_hold_is_the_check_s_watch_on_its_configured_script(self):
        script = Path(self.temp.name) / "fg_game.py"
        with mock.patch.object(world.fggame, "watch", return_value=None) as watch, \
                mock.patch.object(world.fggame, "script_path", return_value=script):
            self.assertEqual(world.start(self.lay, log=lambda _: None), 4242)
        watch.assert_called_once_with(world.FG_GAME_CAP_S, script)

    def test_no_check_configured_refuses_every_boot(self):
        env = {k: v for k, v in os.environ.items() if k != fggame.ENV}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(world.FgGameBusy) as caught:
                world.start(self.lay, log=lambda _: None)
        self.assertIn("fg_game", str(caught.exception))
        self.assertNotIn("spawn", self.order)


if __name__ == "__main__":
    unittest.main()
