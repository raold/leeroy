import json

import pytest

from leeroy_picker import bench
from leeroy_picker.files import Refused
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


@pytest.mark.parametrize("broken, failed, asked", [
    (lambda line, seed: seed is None and line == "(3)", 1, 3 * 4 + 1),  # one prompt, alone
    (lambda line, seed: seed == 2 and line == "(3)", 1, 7 * 4 + 4),     # one draft of three
    (lambda line, seed: line, 1, 1),                                    # everything but the warm-up
])
def test_a_bench_with_a_failed_request_has_measured_nothing_and_stops_there(
        fake_ollama, prompts, tmp_path, broken, failed, asked):
    fake_ollama.broken = lambda body: broken(line(body), body["options"].get("seed"))
    seen = []
    b = bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=seen.append)
    assert b == {"n1": None, "n3": None, "passed": None, "prompts": 8, "failed": failed, "empty": 0, "tail_ms": 1500}
    assert json.loads((tmp_path / "b.json").read_text(encoding="utf-8")) == b
    assert check_event(seen[-1]) == {"type": "eval", "prompts": 8, "failed": failed, "empty": 0}
    assert len(fake_ollama.requests) == 1 + asked       # the guild is quiet meanwhile


@pytest.mark.parametrize("nothing", ["", " \n", "<think>I would say"])
def test_a_model_that_says_nothing_is_no_fast_one(fake_ollama, prompts, tmp_path, nothing):
    fake_ollama.reply = lambda body: nothing
    b = bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    assert b["passed"] is None and b["n1"] is None and b["empty"] == 1 and b["failed"] == 0


@pytest.mark.parametrize("empty, passed", [(2, True), (3, None)])
def test_a_few_empty_answers_are_left_out_of_the_times_and_more_measure_nothing(fake_ollama, tmp_path, empty, passed):
    """Two turns of a hundred: the time of an empty answer never counts."""
    fake_ollama.reply = lambda body: "" if body["options"].get("seed") == 1 and line(body) in [
        f"({i})" for i in range(empty)] else "yeah"
    fake_ollama.delay = lambda body: 0.2 if line(body) in ("(0)", "(1)") and body["options"].get("seed") == 1 else 0.0
    b = bench.run(write(tmp_path / "p.jsonl", 100), ollama=fake_ollama.url, model="live", out=tmp_path / "b.json",
                  emit=say)
    assert b["passed"] is passed and b["empty"] == empty and b["prompts"] == 100
    if passed:
        assert max(b["n3"].values()) < 200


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

