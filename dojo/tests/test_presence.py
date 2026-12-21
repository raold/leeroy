from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from leeroy_dojo.realm import presence


class PresenceTest(unittest.TestCase):
    def test_the_live_realm_s_server_info_is_read_through_its_own_script(self):
        layout = SimpleNamespace(production=dict(install_root="F:/live"))
        cases = (("AzerothCore rev. x\nConnected players: 0 (peak: 0).\n", 0), ("Connected players: 2 (peak: 3).", 2),
                 ("soap refused", None), ("", None))
        for stdout, want in cases:
            with self.subTest(stdout=stdout), patch.object(presence.subprocess, "run") as ran:
                ran.return_value = SimpleNamespace(stdout=stdout, returncode=0)
                self.assertEqual(presence.connected_players(layout), want)
                command = ran.call_args.args[0]
                self.assertEqual(command[1:], [str(Path("F:/live") / "scripts" / "ac-soap.py"), "server info"])
        for error in (OSError("no python"), presence.subprocess.TimeoutExpired("ac-soap.py", 60)):
            with self.subTest(error=type(error).__name__), patch.object(presence.subprocess, "run", side_effect=error):
                self.assertIsNone(presence.connected_players(layout))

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
