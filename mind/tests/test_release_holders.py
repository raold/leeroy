"""What a release of the judged dungeon asks the running mind before it stops it (scripts/release_checks/machine.py's
HOLDERS): who holds a lease on the live model. The question goes to the mind's real control endpoint, since one that
takes everything hid that `status` refuses any args."""
import asyncio
import contextlib
import json
from pathlib import Path
import subprocess
import sys

from conftest import run
from leeroy_mind.endpoint import KEY_FILE, ControlCfg, ControlEndpoint
from selfies.fakes import known_offline, mind_app

MIND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MIND.parent / "scripts"))
from release_checks import machine  # noqa: E402

# Only how the link finds the mind is made up, by a command line and the PC's table of ports: a test is no mind.
FOUND = """
import sys
sys.path.insert(0, sys.argv[1])
from leeroy_mind import endpoint
from leeroy_mind.console import mindlink
from leeroy_mind.gputrain import __main__ as cli
cli._mind_pids = lambda data: [1]
mindlink.MindLink.locate = lambda self, pids: endpoint.read_key_file(self.path)
"""


def ask(tmp_path, leases, spoil=lambda path: None, gpu=True):
    """The question as the release puts it, to an endpoint whose mind has these leases."""
    async def asked():
        app = known_offline(mind_app(tmp_path))  # so nothing dials a game server
        for name in leases:
            app.arbiter.hold(name)
        if not gpu:
            app.gpu = None
        ep = ControlEndpoint(app, ControlCfg(), key="k" * 43)
        task = asyncio.create_task(ep.serve())
        try:
            await asyncio.wait_for(ep.listening.wait(), 10)
            spoil(tmp_path / KEY_FILE)
            return await asyncio.to_thread(
                subprocess.run, [sys.executable, "-", str(MIND), str(tmp_path)], input=FOUND + machine.HOLDERS,
                text=True, capture_output=True, encoding="utf-8", timeout=60)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            app.store.close()
    return run(asked())


def test_the_running_mind_names_who_holds_a_lease(tmp_path):
    said = ask(tmp_path, ["server", "discord"])
    assert said.returncode == 0, said.stderr[-2000:]
    assert json.loads(said.stdout.splitlines()[-1]) == ["discord", "server"]


def test_it_says_so_when_nobody_does(tmp_path):
    said = ask(tmp_path, [])
    assert said.returncode == 0, said.stderr[-2000:]
    assert json.loads(said.stdout.splitlines()[-1]) == []


def test_a_mind_that_refuses_the_question_never_reads_as_one_without_holders(tmp_path):
    def other_key(path):
        said = json.loads(path.read_text(encoding="ascii"))
        path.write_text(json.dumps({**said, "key": "x" * 43}), encoding="ascii")
    said = ask(tmp_path, ["server"], spoil=other_key)
    assert said.returncode != 0 and not said.stdout.strip()


def test_nor_does_one_that_knows_nothing_of_leases(tmp_path):
    said = ask(tmp_path, [], gpu=False)
    assert said.returncode != 0 and not said.stdout.strip()
