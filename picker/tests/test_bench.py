import json

import pytest

from leeroy_picker import bench
from leeroy_picker.files import Refused

from conftest import check_event


def say(event):
    print(check_event(event))


@pytest.fixture
def prompts(tmp_path):
    path = tmp_path / "bench_prompts.jsonl"
    rows = [{"id": f"b:{i}", "messages": [{"role": "system", "content": "an invented card"},
                                          {"role": "user", "content": f"an invented line ({i})"}],
             "options": {"temperature": 0.9, "num_ctx": 4096}} for i in range(8)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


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


def test_a_failed_draft_counts_as_the_slowest(fake_ollama, prompts, tmp_path):
    fake_ollama.broken = lambda body: body["options"].get("seed") == 2
    b = bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    assert b["failed"] == 8 and b["n3"]["p50_ms"] == bench.TIMEOUT_S * 1000 and b["passed"] is False


def test_bench_events_carry_no_text(fake_ollama, prompts, tmp_path, capfd):
    bench.run(prompts, ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
    said = "".join(capfd.readouterr())
    assert "n3_p90_capped_ms" in said and "invented" not in said and "Haha" not in said


def test_bench_refuses_a_file_without_prompts(fake_ollama, tmp_path):
    (tmp_path / "none.jsonl").write_bytes(b"")
    with pytest.raises(Refused):
        bench.run(tmp_path / "none.jsonl", ollama=fake_ollama.url, model="live", out=tmp_path / "b.json", emit=say)
