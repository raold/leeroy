"""How the switches our patches add to mod-individual-progression are read: a value that can't be read means off.

    python3 scripts/tests/test_rank_switch.py <mod-individual-progression with the patches applied> [<g++>]

The module's own SwitchOption is compiled into the test program that playerbots patch 0117 has for its one.
"""
from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SERIES = ROOT / "patches/mod-individual-progression"
PROGRAM = ROOT / "patches/mod-playerbots/tests/ConfigSwitch.cpp"
SIGNATURE = "static bool SwitchOption(std::string const& key, bool def)"
module: Path
compiler = "g++"


def source():
    return (module / "src/IndividualProgression.cpp").read_text(encoding="utf-8")


class RankSwitch(unittest.TestCase):
    def test_an_unreadable_value_means_off(self):
        text = source()
        self.assertIn(SIGNATURE, text)
        begin = text.index(SIGNATURE)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "SwitchOption.inc").write_text(text[begin:text.index("\n}", begin) + 2] + "\n",
                                                           encoding="utf-8")
            program = Path(folder) / "config_switch"
            subprocess.run([compiler, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-I", folder, str(PROGRAM), "-o",
                            str(program)], check=True)
            ran = subprocess.run([str(program)], capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stderr)

    def test_the_rank_titles_are_on_by_default(self):
        self.assertIn('VanillaPvpRanksEnable = SwitchOption("IndividualProgression.VanillaPvpRanks.Enable", true);',
                      source())
        conf = (module / "conf/individualProgression.conf.dist").read_text(encoding="utf-8")
        self.assertIn("\nIndividualProgression.VanillaPvpRanks.Enable = 1\n", conf)

    def test_every_switch_of_ours_goes_through_it(self):
        # The last patch that touches a switch's line decides.
        readers = {}
        for path in sorted(SERIES.glob("*.patch")):
            for reader, key in re.findall(r'^\+.*\b(GetOption<bool>|SwitchOption)\s*\(\s*(?:\+\s*)?"([\w.]+)"',
                                          path.read_text(encoding="utf-8"), re.M):
                readers[key] = reader
        self.assertIn("IndividualProgression.VanillaPvpRanks.Enable", readers)
        self.assertEqual([key for key, reader in readers.items() if reader != "SwitchOption"], [])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    module, compiler = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else compiler
    unittest.main(argv=sys.argv[:1])
