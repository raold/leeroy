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
