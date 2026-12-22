from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from leeroy_dojo.realm import presence


LIVE = r"F:\live\build\bin\RelWithDebInfo\worldserver.exe"
DOJO = r"F:\live\dojo-runtime\instances\claude-brc\bin\worldserver.exe"
SOAP = [str(Path("F:/live") / "scripts" / "ac-soap.py"), "server info"]


def listing(*paths):
    """The process list's output: one line a running worldserver.exe, then the closing line."""
    return "".join("unreadable\n" if p is None else f"path {p}\n" for p in paths) + "listed\n"


class Runs:
    """subprocess.run for presence: the PowerShell process list and the live install's ac-soap.py, each answered
    apart; every call kept."""

    def __init__(self, listings, soap="", list_error=None, list_code=0, soap_error=None):
        self.listings = list(listings) if isinstance(listings, (list, tuple)) else [listings]
        self.soap, self.list_error, self.list_code, self.soap_error = soap, list_error, list_code, soap_error
        self.lists, self.soaps = [], []

    def __call__(self, command, **_kwargs):
        if Path(command[0]).name.lower() == "powershell.exe":
            self.lists.append(command)
            if self.list_error:
                raise self.list_error
            out = self.listings[min(len(self.lists), len(self.listings)) - 1]
            return SimpleNamespace(stdout=out, returncode=self.list_code)
        self.soaps.append(command)
        if self.soap_error:
            raise self.soap_error
        soap = self.soap[len(self.soaps) - 1] if isinstance(self.soap, list) else self.soap
        return SimpleNamespace(stdout=soap, returncode=0)


class PresenceTest(unittest.TestCase):
    layout = SimpleNamespace(production=dict(install_root="F:/live"))

    def players(self, runs):
        with patch.object(presence.subprocess, "run", side_effect=runs):
            return presence.connected_players(self.layout)

    def test_no_live_worldserver_means_no_player_and_soap_is_not_asked(self):
        """PM 2026-12-22: with no process from the live install's worldserver.exe there is no world session, character
        select included, so the live realm reads 0 players while it is down instead of no answer."""
        for name, processes in (("none", ()), ("a dojo worldserver", (DOJO,)), ("two dojo ones", (DOJO, DOJO))):
            with self.subTest(name):
                runs = Runs(listing(*processes))
                self.assertEqual(self.players(runs), 0)
                self.assertEqual(len(runs.lists), 1)
                self.assertEqual(runs.soaps, [])

    def test_a_running_live_worldserver_still_answers_through_its_own_script(self):
        cases = (("AzerothCore rev. x\nConnected players: 0 (peak: 0).\n", 0), ("Connected players: 2 (peak: 3).", 2),
                 ("soap refused", None), ("", None))
        for stdout, want in cases:
            with self.subTest(stdout=stdout):
                runs = Runs(listing(DOJO, LIVE), soap=stdout)
                self.assertEqual(self.players(runs), want)
                self.assertEqual(len(runs.soaps), 1)
                self.assertEqual(runs.soaps[0][1:], SOAP)
        for error in (OSError("no python"), presence.subprocess.TimeoutExpired("ac-soap.py", 60)):
            with self.subTest(error=type(error).__name__):
                self.assertIsNone(self.players(Runs(listing(LIVE), soap_error=error)))

    def test_the_live_path_matches_in_any_letter_case_and_separator(self):
        for path in (r"f:\LIVE\Build\BIN\relwithdebinfo\WORLDSERVER.EXE", "F:/live/build/bin/RelWithDebInfo/worldserver.exe",
                     r"F:\live\build\bin\.\RelWithDebInfo\worldserver.exe"):
            with self.subTest(path=path):
                runs = Runs(listing(path), soap="Connected players: 4 (peak: 4).")
                self.assertEqual(self.players(runs), 4)
                self.assertEqual(len(runs.soaps), 1)

    def test_a_worldserver_whose_path_cannot_be_read_is_unknown(self):
        for processes in ((None,), (DOJO, None), (None, LIVE)):
            with self.subTest(processes=processes):
                runs = Runs(listing(*processes), soap="Connected players: 0 (peak: 0).")
                self.assertIsNone(self.players(runs))
                self.assertEqual(runs.soaps, [])

    def test_a_failed_process_list_is_unknown_never_zero(self):
        cases = (("no powershell", Runs(listing(), list_error=OSError("no powershell"))),
                 ("timeout", Runs(listing(), list_error=presence.subprocess.TimeoutExpired("powershell.exe", 60))),
                 ("exit 1", Runs(listing(), list_code=1)),
                 ("no closing line", Runs("")),
                 ("cut off", Runs(f"path {DOJO}\n")),
                 ("an unknown line", Runs(f"path {DOJO}\nAccess denied\nlisted\n")))
        for name, runs in cases:
            with self.subTest(name):
                self.assertIsNone(self.players(runs))
                self.assertEqual(runs.soaps, [])

    def test_the_process_list_stops_on_any_error_and_lists_by_executable_name(self):
        """A non-terminating Get-CimInstance error would otherwise print nothing and then the closing line: an empty
        list, read as no worldserver."""
        runs = Runs(listing())
        self.players(runs)
        script = runs.lists[0][-1]
        self.assertIn("$ErrorActionPreference = 'Stop'", script)
        self.assertIn("Name='worldserver.exe'", script)
        self.assertIn("ExecutablePath", script)

    def test_every_call_looks_again(self):
        """A live server that starts between two readings counts at the second."""
        runs = Runs([listing(), listing(LIVE), listing()], soap="Connected players: 1 (peak: 1).")
        with patch.object(presence.subprocess, "run", side_effect=runs):
            got = [presence.connected_players(self.layout) for _ in range(3)]
        self.assertEqual(got, [0, 1, 0])
        self.assertEqual(len(runs.lists), 3)
        self.assertEqual(len(runs.soaps), 1)

    def test_owner_offline_passes_at_once_while_live_is_down(self):
        with patch.object(presence.subprocess, "run", side_effect=Runs(listing(DOJO))), \
                patch.object(presence, "_sleep") as slept:
            self.assertIsNone(presence.owner_offline(self.layout, log=lambda *_: None))
        slept.assert_not_called()

    def test_no_answer_is_asked_again_a_bounded_number_of_times_even_on_a_frozen_clock(self):
        """#593 review r2, N6: the retry loop is capped by count as well as time, so a clock that never moves still
        ends it, with the no-answer reason."""
        layout = SimpleNamespace(production=dict(install_root="F:/live"))
        asked = []

        def unanswered(_layout):
            asked.append(1)
            if len(asked) > 100:
                raise AssertionError("an unbounded retry loop")
            return None

        with patch.object(presence, "connected_players", side_effect=unanswered), \
                patch.object(presence, "_now", return_value=0.0), patch.object(presence, "_sleep"):
            stopped = presence.owner_offline(layout, log=lambda *_: None)
        self.assertLessEqual(len(asked), presence.GUARD_WAIT_S // presence.GUARD_RETRY_S + 2)
        self.assertEqual(stopped, f"the live realm did not answer for {presence.GUARD_WAIT_S // 60} min")
        asked.clear()
        with patch.object(presence, "connected_players", side_effect=[None, None, 0]), \
                patch.object(presence, "_now", return_value=0.0), patch.object(presence, "_sleep"):
            self.assertIsNone(presence.owner_offline(layout, log=lambda *_: None))
