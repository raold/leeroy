import itertools
import json
from types import SimpleNamespace

import pytest

from leeroy_picker import bench
from leeroy_picker.files import Failed, Refused
from leeroy_picker.ollama import OllamaError

from conftest import check_event


def say(event):
    print(check_event(event))


def write(path, n):
    rows = [{"id": f"b:{i}", "messages": [{"role": "system", "content": "an invented card"},
                                          {"role": "user", "content": f"an invented line ({i})"}],
             "options": {"temperature": 0.9, "num_ctx": 4096}} for i in range(n)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


@pytest.fixture
def prompts(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "PROMPTS_MIN", 8, raising=False)
    return write(tmp_path / "bench_prompts.jsonl", 8)


def line(body) -> str:
    return body["messages"][-1]["content"].partition("line ")[2]


def test_bench_compares_one_and_three_drafts_with_the_tail_cap(fake_ollama, prompts, tmp_path):
    fake_ollama.delay = lambda body: 0.15 if body["options"].get("seed") == 3 else 0.0
    b = bench.run(prompts, ollama=fake_ollama.url, model="live", tail_ms=30, out=tmp_path / "b.json", emit=say)
    assert b["n3"]["p90_ms"] >= 150 > b["n3"]["p90_capped_ms"] >= 30
    assert b["n1"]["p90_ms"] < 100 and b["passed"] is True
    assert json.loads((tmp_path / "b.json").read_text(encoding="utf-8")) == b


def test_bench_sends_the_captured_request_and_one_seed_per_draft(fake_ollama, prompts, tmp_path):
    bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    asked = [r for r in fake_ollama.requests if len(r["messages"]) == 2]
    assert len(asked) == 8 + 3 * 8 and all(r["think"] is False for r in fake_ollama.requests)
    for i in range(8):
        mine = [r["options"] for r in asked if r["messages"][1]["content"] == f"an invented line ({i})"]
        assert sorted(o.pop("seed", 0) for o in mine) == [0, 1, 2, 3]
        assert all(o == {"temperature": 0.9, "num_ctx": 4096} for o in mine)


def test_bench_never_asks_a_prompt_twice_in_a_row(fake_ollama, prompts, tmp_path):
    """Ollama keeps the last prompt of a slot: the same one again would be answered too fast."""
    bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    order = [r["messages"][-1]["content"] for r in fake_ollama.requests]
    turns = [a for a, b in zip(order, order[1:] + [""]) if a != b]
    assert len(turns) == 1 + 2 * 8 and all(a not in turns[max(0, i - 2):i] for i, a in enumerate(turns))


@pytest.mark.parametrize("one, three, capped, passed", [
    ([500] * 10, [1500] * 10, [1500] * 10, True),
    ([500] * 10, [1501] * 10, [1501] * 10, False),
    ([500] * 10, [600] * 8 + [9000] * 2, [600] * 8 + [2000] * 2, True),
    ([500] * 10, [600] * 8 + [9000] * 2, [600] * 8 + [2001] * 2, False),
])
def test_the_bench_bars(one, three, capped, passed):
    assert bench.judge(one, three, capped, n=3)["passed"] is passed


def spoiled(server, prompts, tmp_path, broken, seen):
    """A bench on a model that gives no answer to the requests (line, seed) `broken` names."""
    server.broken = lambda body: broken(line(body), body["options"].get("seed"))
    return bench.run(prompts, ollama=server.url, model="live", out=tmp_path / "b.json", emit=seen.append)


@pytest.mark.parametrize("broken, failed", [
    (lambda line, seed: seed is None and line == "(3)", 1),     # one prompt, alone
    (lambda line, seed: seed == 2 and line == "(3)", 1),        # one draft of three
    (lambda line, seed: line in ("(3)", "(4)") and seed in (1, 2, 3), 6),   # 6 of 32 requests
])
def test_a_bench_with_a_failed_request_goes_on_and_never_passes(fake_ollama, prompts, tmp_path, broken, failed):
    """A run trains on, whatever the bench says. The times are those of the other turns."""
    seen = []
    b = spoiled(fake_ollama, prompts, tmp_path, broken, seen)
    assert b["passed"] is None and b["n1"] and b["n3"]
    assert (b["failed"], b["empty"], b["requests"], b["prompts"]) == (failed, 0, 32, 8)
    assert json.loads((tmp_path / "b.json").read_text(encoding="utf-8")) == b
    last = check_event(seen[-1])
    assert "passed" not in last and last["failed"] == failed and "n3_p90_capped_ms" in last
    assert len(fake_ollama.requests) == 1 + 32


def test_the_whole_turn_of_a_failed_request_is_left_out_of_the_times(fake_ollama, prompts, tmp_path):
    """The three drafts of (7) are asked for in the turn of (3) alone."""
    fake_ollama.delay = lambda body: 0.2 if line(body) == "(7)" and "seed" in body["options"] else 0.0
    b = spoiled(fake_ollama, prompts, tmp_path, lambda line, seed: line == "(3)" and seed is None, [])
    assert b["n3"]["p90_ms"] < 200
    assert spoiled(fake_ollama, prompts, tmp_path, lambda line, seed: False, [])["n3"]["p90_ms"] >= 200


@pytest.mark.parametrize("broken, asked", [
    (lambda line, seed: line, 5 * 4),                           # everything but the warm-up: 20 in a row
    (lambda line, seed: seed == 1, None),                       # a quarter of the requests, never two in a row
])
def test_a_model_that_does_not_answer_ends_the_phase(fake_ollama, tmp_path, monkeypatch, broken, asked):
    """The next phase asks the same model."""
    seen = []
    with pytest.raises(Failed, match="live_model_not_answering"):
        spoiled(fake_ollama, write(tmp_path / "p.jsonl", 100), tmp_path, broken, seen)
    b = json.loads((tmp_path / "b.json").read_text(encoding="utf-8"))
    assert b["passed"] is None and b["n1"] is None and b["n3"] is None
    assert check_event(seen[-1])["failed"] == b["failed"] and b["requests"] == len(fake_ollama.requests) - 1
    assert (b["failed"] == b["requests"] == asked) if asked else (b["failed"], b["requests"]) == (81, 324)


@pytest.fixture
def clock(monkeypatch):
    """The bench's: 0.1 s on each time it is read, seven times a turn, and a minute for each of `timeouts`."""
    ticks, timeouts = itertools.count(), []
    read = lambda: next(ticks) / 10 + 60 * len(timeouts)
    monkeypatch.setattr(bench, "time", SimpleNamespace(perf_counter=read))
    return SimpleNamespace(read=read, timeouts=timeouts)


def test_a_bench_with_some_timeouts_ends_before_the_run_ends_it(fake_ollama, tmp_path, clock):
    """One request of eight takes its whole minute: 50 of them would be longer than the phase may take. The
    times are those of the turns there were."""
    seen = []

    def broken(line, seed):
        if out := seed == 2 and int(line[1:-1]) % 2 == 0:
            clock.timeouts.append(1)
        return out
    b = spoiled(fake_ollama, write(tmp_path / "p.jsonl", 100), tmp_path, broken, seen)
    assert 25 * 60 < clock.read() < 27 * 60 and b["requests"] == len(fake_ollama.requests) - 1 < 400
    assert b["passed"] is None and b["n1"] and b["n3"] and b["failed"] == len(clock.timeouts) > 20
    assert "passed" not in check_event(seen[-1]) and seen[-1]["requests"] == b["requests"]


@pytest.mark.parametrize("limit, requests, passed", [(5.5, 32, True), (4.8, 28, None)])
def test_only_a_bench_of_all_its_prompts_passes(fake_ollama, prompts, tmp_path, monkeypatch, clock, limit, requests, passed):
    monkeypatch.setattr(bench, "MEASURE_MAX_S", limit, raising=False)
    b = bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    assert (b["requests"], b["passed"], b["failed"]) == (requests, passed, 0) and b["n3"]["p50_ms"] > 0


def test_a_failure_in_every_turn_leaves_no_time_and_is_no_error(fake_ollama, prompts, tmp_path):
    """One of six requests: with more drafts a turn, few failures reach every turn."""
    fake_ollama.broken = lambda body: body["options"].get("seed") == 5
    b = bench.run(prompts, ollama=fake_ollama.url, model="live", n=5, out=tmp_path / "b.json", emit=say)
    assert (b["n1"], b["n5"], b["passed"], b["failed"], b["requests"]) == (None, None, None, 8, 48)


@pytest.mark.parametrize("nothing", ["", " \n", "<think>I would say"])
def test_a_model_that_says_nothing_is_no_fast_one(fake_ollama, prompts, tmp_path, nothing):
    fake_ollama.reply = lambda body: nothing
    b = bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    assert b["passed"] is None and b["n1"] is None and (b["empty"], b["requests"], b["failed"]) == (4, 4, 0)


@pytest.mark.parametrize("empty, passed", [(8, True), (9, None)])
def test_a_few_empty_drafts_are_left_out_of_the_times_and_more_measure_nothing(fake_ollama, tmp_path, empty, passed):
    """Two in a hundred drafts, in turns of their own: the time of an empty answer never counts."""
    fake_ollama.reply = lambda body: "" if body["options"].get("seed") == 1 and line(body) in [
        f"({i})" for i in range(empty)] else "yeah"
    fake_ollama.delay = lambda body: 0.2 if line(body) in ("(0)", "(1)") and body["options"].get("seed") == 1 else 0.0
    b = bench.run(write(tmp_path / "p.jsonl", 100), ollama=fake_ollama.url, model="live", out=tmp_path / "b.json",
                  emit=say)
    assert b["passed"] is passed and b["empty"] == empty and b["prompts"] == 100
    if passed:
        assert max(b["n3"].values()) < 200 and b["requests"] == 400


def test_too_few_prompts_or_drafts_are_no_bench(fake_ollama, tmp_path):
    for rows, kw, why in ((0, {}, "few_prompts"), (1, {}, "few_prompts"), (99, {}, "few_prompts"),
                          (100, {"n": 1}, "bench_n"), (100, {"n": 0}, "bench_n")):
        with pytest.raises(Refused, match=why):
            bench.run(write(tmp_path / "p.jsonl", rows), ollama=fake_ollama.url, model="live",
                      out=tmp_path / "b.json", emit=say, **kw)
    assert fake_ollama.requests == []


@pytest.mark.parametrize("raw, kw", [(b"", {}), (b"{\"id\"", {}), (b"\xff\xfe", {}), (None, {}), ("whole", {"n": 0})])
def test_an_earlier_pass_does_not_outlive_a_bench_that_cannot_start(fake_ollama, prompts, tmp_path, raw, kw):
    (tmp_path / "b.json").write_text('{"passed": true}', encoding="utf-8")
    if raw is None:
        prompts.unlink()
    elif raw != "whole":
        prompts.write_bytes(raw)
    with pytest.raises((Refused, ValueError, OSError)):
        bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say, **kw)
    assert not (tmp_path / "b.json").exists()


def test_an_earlier_pass_does_not_outlive_a_model_that_is_gone(fake_ollama, prompts, tmp_path):
    (tmp_path / "b.json").write_text('{"passed": true}', encoding="utf-8")
    fake_ollama.broken = lambda body: True
    with pytest.raises(OllamaError):
        bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    assert not (tmp_path / "b.json").exists()


def test_bench_events_carry_no_text(fake_ollama, prompts, tmp_path, capfd):
    bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    said = "".join(capfd.readouterr())
    assert "n3_p90_capped_ms" in said and "invented" not in said and "Haha" not in said

