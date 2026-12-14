"""The micro-sim CLI without its extras: CPU by default, an explicit data directory, a clear message without numpy."""

import subprocess
import sys
from pathlib import Path

import pytest

from leeroy_dojo.microsim.__main__ import DATA_ENV, _parser, main

PROJECT = Path(__file__).resolve().parents[1]


def test_train_runs_on_the_cpu_unless_cuda_is_asked_for():
    args = _parser().parse_args(["--data", "x", "train"])
    assert args.device == "cpu"
    assert _parser().parse_args(["--data", "x", "train", "--device", "cuda"]).device == "cuda"
    with pytest.raises(SystemExit):
        _parser().parse_args(["--data", "x", "train", "--device", "auto"])


def test_deathwhisper_stays_the_default_arena():
    assert _parser().parse_args(["--data", "x", "gate"]).arena == "deathwhisper"
    assert _parser().parse_args(["--data", "x", "--arena", "halion", "gate"]).arena == "halion"
    with pytest.raises(SystemExit):
        _parser().parse_args(["--data", "x", "--arena", "lich", "gate"])


def test_the_halion_arena_runs_no_optimiser_before_its_gate(tmp_path):
    code = ("import sys\nfrom leeroy_dojo.microsim.__main__ import main\n"
            f"codes = [main(['--data', {str(tmp_path)!r}, '--arena', 'halion', c])"
            " for c in ('calibrate', 'sweep', 'style', 'train')]\n"
            "sys.exit(0 if codes == [2, 2, 2, 2] else 1)\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=PROJECT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stderr.count("fidelity gate") == 4


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows priority class")
def test_be_polite_really_lowers_the_priority_on_windows():
    # The child starts at NORMAL whatever the runner's own class (a child inherits a below-normal parent's, which
    # would hide a call that does nothing), checks that, then calls be_polite and checks BELOW_NORMAL.
    code = ("import ctypes, sys\nfrom ctypes import wintypes\nfrom leeroy_dojo.microsim.proc import be_polite, "
            "BELOW_NORMAL_PRIORITY_CLASS\nk = ctypes.windll.kernel32\n"
            "k.GetCurrentProcess.restype = wintypes.HANDLE\nk.GetPriorityClass.argtypes = [wintypes.HANDLE]\n"
            "k.GetPriorityClass.restype = wintypes.DWORD\n"
            "def now():\n    return k.GetPriorityClass(k.GetCurrentProcess())\n"
            "if now() != 0x20:\n    sys.exit(f'not NORMAL before be_polite: {now():#x}')\n"
            "be_polite(4)\n"
            "sys.exit(0 if now() == BELOW_NORMAL_PRIORITY_CLASS else f'not BELOW_NORMAL after be_polite: {now():#x}')\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=PROJECT, capture_output=True, text=True, timeout=60,
                          creationflags=subprocess.NORMAL_PRIORITY_CLASS)
    assert done.returncode == 0, done.stderr


def test_the_data_directory_is_never_guessed(monkeypatch):
    monkeypatch.delenv(DATA_ENV, raising=False)
    with pytest.raises(SystemExit):
        main(["style"])


def test_numerical_commands_say_what_to_install_without_numpy(tmp_path):
    code = ("import sys\nsys.modules['numpy'] = None\nsys.modules['torch'] = None\n"
            "from leeroy_dojo.microsim.__main__ import main\n"
            f"sys.exit(main(['--data', {str(tmp_path)!r}, 'calibrate']))\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=PROJECT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 2
    assert "needs numpy" in done.stderr and ".[microsim]" in done.stderr
