#!/usr/bin/env python3
"""The made-up installation of these tests in a folder that stays, so that a release of it and its way back can be ended
anywhere, each in a process of its own:

    python scripts/tests/made_up_release.py new <an empty folder>
    python scripts/tests/made_up_release.py go <that folder>       (or check, back, after)
    python scripts/tests/made_up_release.py same <that folder>     is everything as it was before the release?

The scripts, git, the import, the edits and the configs are the real ones. The servers, the databases, the build, the
rows' installer, the gate and the judge are made up, and the long waits pass at once. Nothing outside the folder is
asked or changed. On Windows AC_RELEASE_TEST_BASH names Git's bash, as for the tests."""
from __future__ import annotations

from pathlib import Path
import pickle
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # what it keeps holds objects of release_checks/
from test_ac_release_judged import ReleaseCase  # noqa: E402

KEPT = "made-up.pickle"


class Made(ReleaseCase):
    def runTest(self):
        """It is driven from here, and tests nothing."""


def new(folder: Path) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        print(f"{folder} isn't empty")
        return 1
    tempfile.tempdir = str(folder)
    Made.setUpClass()
    Made.temp._finalizer.detach()  # it stays when this process ends
    made = Made()
    made.setUp()
    kept = {name: getattr(made, name) for name in ("series_of", "pins", "base", "native", "build", "later", "sequence")}
    for name, value in vars(made).items():
        try:
            pickle.dumps(value)
        except Exception:  # noqa: BLE001 - a module or a stand-in, which each process makes for itself
            continue
        kept[name] = value
    (folder / KEPT).write_bytes(pickle.dumps(kept))
    for command in ("go", "back", "same"):
        print(f"python {Path(__file__).as_posix()} {command} {folder.as_posix()}")
    return 0


def drive(command: str, folder: Path) -> int:
    made = Made()
    vars(made).update(pickle.loads((folder / KEPT).read_bytes()))
    tempfile.tempdir = str(made.scratch)
    made.stand_in()
    if command == "same":
        try:
            made.untouched(restarted="server stop" in made.machine.actions())
        except AssertionError as error:
            print(f"something isn't as it was before the release: {error}")
            return 1
        print("everything is as it was before the release")
        return 0
    made.patch(made.judged.machines, "read", lambda _: made.machine)
    return made.judged.main([*made.argv(command), *["--go"] * (command in ("go", "back"))], made.machine.wait)


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    if len(sys.argv) != 3 or sys.argv[1] not in ("new", "go", "check", "back", "after", "same"):
        raise SystemExit(__doc__)
    does, where = sys.argv[1], Path(sys.argv[2]).resolve()
    raise SystemExit(new(where) if does == "new" else drive(does, where))
