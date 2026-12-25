"""The installed picker as the mind calls it: the baseline in this process, an ONNX one over a pipe to
the picker process (a stand-in here, turing/pickerkit.SERVE)."""
import asyncio
import logging
import os
import time

import pytest

from leeroy_mind.selfies.job import pid_alive
from leeroy_mind.talk import pickclient as pc
from leeroy_mind.turing import pickerbase, pickergate
from turing.pickerkit import BETTER, GOOD, Files, onnx_model, serve_command

DRAFTS = ["honestly yes", "lol", "ok"]


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def client(tmp_path):
    """client(how, **kw): a PickClient on the stand-in."""
    folder = onnx_model(tmp_path / "onnx")

    def go(how="", *, version="v1", said="v1", **kw):
        return pc.PickClient(serve_command(folder, said, how), version=version, **{"timeout_s": 5.0, **kw})
    go.starts = lambda: [x.split("|") for x in (tmp_path / "starts").read_text().splitlines()] \
        if (tmp_path / "starts").exists() else []
    return go


def with_client(c, do):
    async def go():
        try:
            return await do(c)
        finally:
            await c.close()
    return asyncio.run(go())


async def ask(c, drafts=DRAFTS, context=("hi",), channel="whisper"):
    return await c.score(context, channel, drafts)


# -- what is installed ---------------------------------------------------------------------------

def test_nothing_installed_reads_as_none(tmp_path):
    assert pc.installed(tmp_path) is None and pc.make_scorer(tmp_path) is None


@pytest.mark.parametrize("raw", ["{", "[]", '{"kind": "onnx"}'])
def test_a_broken_install_is_no_empty_one(tmp_path, raw):
    (tmp_path / "picker-data").mkdir()
    (tmp_path / "picker-data" / "current.json").write_text(raw)
    for read in (pc.installed, pc.make_scorer):
        with pytest.raises(ValueError, match="current.json"):
            read(tmp_path)


def install(root, decision):
    files = Files(root, onnx=BETTER if decision == "onnx" else None, base=GOOD)
    files.run()
    pickergate.install(root, files.gate)
    return files


def test_an_installed_baseline_scores_in_this_process(tmp_path):
    files = install(tmp_path, "baseline")
    scorer = pc.make_scorer(tmp_path)
    model = pickerbase.load(files.model("baseline"))
    got = with_client(scorer, ask)
    assert isinstance(scorer, pc.BaselineScorer) and scorer.kind == "baseline"
    assert got == [pickerbase.score(model, ("hi",), "whisper", d) for d in DRAFTS] and got[1] > got[0]


def test_an_installed_onnx_picker_is_the_picker_process_on_its_folder(tmp_path):
    files = install(tmp_path, "onnx")
    scorer = pc.make_scorer(tmp_path)
    assert isinstance(scorer, pc.PickClient) and scorer.kind == "onnx" and scorer.version == "onnx-1"
    python, *rest = pc.command(tmp_path, files.model("onnx"))
    assert rest == ["-m", "leeroy_picker", "serve", "--model", str(files.model("onnx"))]
    assert python == str(tmp_path / "picker" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))


@pytest.mark.parametrize("decision, name", [("baseline", ""), ("onnx", "model.int8.onnx"),
                                            ("onnx", "tokenizer/tokenizer.json")])
def test_a_model_changed_since_its_install_is_refused(tmp_path, decision, name):
    files = install(tmp_path, decision)
    pc.make_scorer(tmp_path)
    path = files.model(decision) / name if name else files.model(decision)
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="changed"):
        pc.make_scorer(tmp_path)


def test_a_folders_digest_covers_each_files_name_and_bytes(tmp_path):
    folder = onnx_model(tmp_path / "onnx")
    seen = {pc.digest(folder)}
    (folder / "tokenizer" / "tokenizer.json").rename(folder / "tokenizer.json")
    seen.add(pc.digest(folder))
    (folder / "tokenizer.json").write_bytes(b"another tokenizer")
    seen.add(pc.digest(folder))
    (folder / "more.txt").write_bytes(b"")
    seen.add(pc.digest(folder))
    assert len(seen) == 4 and pc.digest(folder) in seen


# -- the picker process --------------------------------------------------------------------------

def test_the_process_scores_the_drafts_in_order_without_the_gpu(client):
    async def go(c):
        assert await c.ready() and await c.ready()
        return await ask(c), await ask(c, ["ok"], context=(), channel="guild")
    assert with_client(client(), go) == ([pytest.approx(-0.99), pytest.approx(1.01), pytest.approx(0.01)], [0.0])
    assert len(client.starts()) == 1 and client.starts()[0][1] == ""  # CUDA_VISIBLE_DEVICES


def test_a_request_never_waits_for_the_model_to_load(client):
    """The first one starts the process and goes without its scores."""
    async def go(c):
        first = await ask(c)
        assert await c.ready()
        return first, await ask(c)
    first, second = with_client(client(), go)
    assert first is None and len(second) == 3 and len(client.starts()) == 1


@pytest.mark.parametrize("how, version", [("no model", "v1"), ("noise", "v1"), ("", "v2")],
                         ids=["ends", "no ready line", "another version"])
def test_a_process_that_does_not_come_up_gives_no_scores(client, how, version):
    async def go(c):
        return await c.ready(), await ask(c)
    assert with_client(client(how, version=version), go) == (False, None)


def test_a_missing_program_gives_no_scores_and_is_tried_again_after_each_pause(tmp_path, monkeypatch):
    clock, tries = Clock(), []
    real = pc.ProcessTree.spawn

    async def spawn(command, **kw):
        tries.append(clock.now - 1000.0)
        return await real(command, **kw)
    monkeypatch.setattr(pc.ProcessTree, "spawn", spawn)

    async def go(c):
        for _ in range(800):
            assert not await c.ready() and await ask(c) is None
            clock.now += 1.0
    with_client(pc.PickClient([str(tmp_path / "no" / "python")], version="v1", clock=clock), go)
    assert tries == [0.0, 5.0, 35.0, 335.0, 635.0]


def test_a_dead_process_is_started_again_after_its_pause(client):
    clock = Clock()

    async def go(c):
        assert await c.ready()
        got = [await ask(c) for _ in range(5)]
        assert not await c.ready()       # still in the pause
        clock.now += 5.0
        assert await c.ready()
        return got, await ask(c)
    got, after = with_client(client("dies later", clock=clock), go)
    assert [x is None for x in got] == [False] * 3 + [True] * 2 and after and len(client.starts()) == 2


def test_a_scored_request_ends_the_longer_pauses(client):
    clock = Clock()

    async def go(c):
        for _ in range(3):
            assert await c.ready() and await ask(c)
            os.kill(int(client.starts()[-1][0]), 9)
            while await ask(c):
                pass
            clock.now += 5.0
    with_client(client(clock=clock), go)
    assert len(client.starts()) == 3


def test_a_late_answer_is_never_the_next_requests(client):
    async def go(c):
        assert await c.ready()
        first = await ask(c, ["lol", "honestly"])
        await asyncio.sleep(0.6)
        return first, await ask(c, ["ok", "lol"], context=())
    first, second = with_client(client("slow once", timeout_s=0.3), go)
    assert first is None and second == [0.0, 1.0] and len(client.starts()) == 1


@pytest.mark.parametrize("apart", [None, 0.05], ids=["one by one", "overlapping"])
def test_a_process_that_hangs_is_ended(client, caplog, apart):
    """Overlapping: only the first request is ever sent, all the others wait for its answer."""
    async def go(c):
        assert await c.ready()
        asked = []
        for _ in range(12):
            asked.append(asyncio.create_task(ask(c)))
            await (asyncio.sleep(apart) if apart else asked[-1])
        assert await asyncio.gather(*asked) == [None] * 12
        return await c.ready()
    assert with_client(client("hangs", timeout_s=0.1), go) is False
    assert "reason=hung" in caplog.text and not pid_alive(int(client.starts()[0][0]))


def test_waiting_for_a_turn_is_no_fault_of_the_process(client, caplog):
    """Four at once, twice, on a process that takes over half the time of each: the first gets its
    scores, the others go without, and the process stays."""
    async def go(c):
        assert await c.ready()
        got = []
        for _ in range(2):
            got.append(await asyncio.gather(*(ask(c) for _ in range(4))))
            got.append([await ask(c)])
        return [[x is not None for x in some] for some in got]
    assert with_client(client("takes 0.55", timeout_s=1.0), go) == [[True, False, False, False], [True]] * 2
    assert "picker_client_down" not in caplog.text and len(client.starts()) == 1


@pytest.mark.parametrize("how", ["hangs", "dies", ""], ids=["hung", "dies when asked", "gone before"])
def test_no_request_waits_for_a_process_that_is_slow_to_end(client, monkeypatch, how):
    real, seen = pc.ProcessTree.left, []

    def left(tree):  # still there for two seconds after it was told to end
        seen.append(time.monotonic())
        return 1 if seen[-1] - seen[0] < 2.0 else real(tree)
    monkeypatch.setattr(pc.ProcessTree, "left", left)

    async def go(c):
        assert await c.ready()
        if not how:
            os.kill(int(client.starts()[0][0]), 9)
            await c._tree.process.wait()
        took = []
        for _ in range(6):
            began = time.perf_counter()
            assert await ask(c) is None
            took.append(time.perf_counter() - began)
        return max(took)
    assert with_client(client(how, timeout_s=0.2), go) < 1.0   # waiting for its end would take two
    assert seen[-1] - seen[0] >= 2.0  # and close() did wait for it
    assert not pid_alive(int(client.starts()[0][0]))


def test_the_time_of_a_request_is_a_quarter_second():
    assert pc.REQUEST_S == 0.25 and pc.BACKOFF_S == (5.0, 30.0, 300.0)


@pytest.mark.parametrize("how", ["one short", "nan", "words", "refuses"])
def test_an_answer_that_is_no_score_for_each_draft_is_none(client, how):
    async def go(c):
        assert await c.ready()
        return await ask(c)
    assert with_client(client(how), go) is None


def test_requests_at_once_each_get_their_own(client):
    async def go(c):
        assert await c.ready()
        return await asyncio.gather(*(ask(c, ["lol"] * (i % 3) + ["ok"], context=("x",) * i) for i in range(9)))
    assert with_client(client(), go) == [pytest.approx([1 + 0.01 * i] * (i % 3) + [0.01 * i]) for i in range(9)]


def test_closing_ends_the_process_for_good(client):
    async def go():
        c = client()
        assert await c.ready()
        await c.close()
        return await c.ready(), await ask(c)
    assert asyncio.run(go()) == (False, None)
    assert len(client.starts()) == 1 and not pid_alive(int(client.starts()[0][0]))


def test_closing_while_it_starts_leaves_no_process(client):
    async def go():
        c = client()
        assert await ask(c) is None
        async with asyncio.timeout(20):
            while not client.starts():
                await asyncio.sleep(0.01)
        await c.close()
        return pid_alive(int(client.starts()[0][0]))  # at once: a loop that ends would close its pipes too
    assert asyncio.run(go()) is False


def test_a_loop_that_ends_without_a_close_leaves_no_process(client):
    """The start is cancelled while the model loads: nobody else knows that process."""
    async def go():
        c = client("loads")
        assert await ask(c) is None
        async with asyncio.timeout(20):
            while not client.starts():
                await asyncio.sleep(0.01)
    asyncio.run(go())
    assert not pid_alive(int(client.starts()[0][0]))


def test_the_log_holds_no_text(client, caplog):
    async def go(c):
        await c.ready()
        return [await ask(c) for _ in range(5)]
    with caplog.at_level(logging.DEBUG):
        with_client(client("dies later"), go)
        with_client(client("noise"), go)
    said = caplog.text
    assert "picker_client_down" in said and not [w for w in ("honestly", "lol", "loading") if w in said]
