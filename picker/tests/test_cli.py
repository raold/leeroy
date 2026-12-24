"""The commands, run in this process: they pass their arguments on and print events, never a text."""
import json

import pytest

from leeroy_picker import __main__ as cli
from leeroy_picker import corpora, public
from leeroy_picker.corpora import Corpus

from test_pairs import CONTEXTS, ROWS, Inputs
from test_public import FIXTURE_CORPORA, PRESET, contexts


def run(capfd, *argv) -> tuple[int, list[dict]]:
    code = cli.main([str(a) for a in argv])
    out, err = capfd.readouterr()
    assert err == ""
    return code, [json.loads(line) for line in out.splitlines()]


def test_sample_reads_the_enabled_corpora_and_writes_a_new_file(tmp_path, capfd, monkeypatch):
    on, off = (Corpus(name=t.corpus, enabled=t.corpus != "twitchchat", contexts=400) for t in FIXTURE_CORPORA)
    monkeypatch.setattr(corpora, "load_registry", lambda: [on, off])
    monkeypatch.setattr(public, "read_talk", lambda corpus, root: {t.corpus: t for t in FIXTURE_CORPORA}[corpus.name])
    out = tmp_path / "contexts.jsonl"
    code, events = run(capfd, "public", "sample", "--out", out, "--seed", "s", "--corpora", tmp_path)
    assert code == 0 and events[0]["contexts"] == 400 and events[0]["twitch"] == 0
    assert public.read_contexts(out) == public.sample(FIXTURE_CORPORA[:1], n=400, seed="s")
    was = out.read_bytes()
    code, events = run(capfd, "public", "sample", "--out", out, "--seed", "t", "--corpora", tmp_path)
    assert code == 2 and events[-1]["code"] == "refused" and out.read_bytes() == was


def test_generate_and_bench_take_model_think_and_options_from_the_preset(tmp_path, capfd, fake_ollama):
    (tmp_path / "preset.json").write_text(json.dumps(PRESET), encoding="utf-8")
    (tmp_path / "contexts.jsonl").write_bytes(public.contexts_file(contexts(3)))
    prompt = {"id": "b:1", "messages": [{"role": "user", "content": "an invented line"}], "options": {"num_ctx": 4096}}
    (tmp_path / "bench_prompts.jsonl").write_text(json.dumps(prompt) + "\n", encoding="utf-8")
    code, events = run(capfd, "public", "generate", "--contexts", tmp_path / "contexts.jsonl", "--preset",
                       tmp_path / "preset.json", "--out", tmp_path / "replies", "--ollama", fake_ollama.url)
    assert code == 0 and events[-1] == {"event": "replies_done", "written": 3, "failed": 0}
    assert fake_ollama.requests[0]["options"] == PRESET["options"] and fake_ollama.requests[0]["think"] is False
    code, events = run(capfd, "bench", "--prompts", tmp_path / "bench_prompts.jsonl", "--preset",
                       tmp_path / "preset.json", "--out", tmp_path / "bench.json", "--ollama", fake_ollama.url)
    assert code == 0 and events[-1]["event"] == "bench_done" and (tmp_path / "bench.json").is_file()


def test_pairs_merge(tmp_path, capfd):
    inputs = Inputs(tmp_path)
    inputs.write(ROWS, CONTEXTS)
    code, events = run(capfd, "pairs", "merge", "--local", inputs.local, "--public-replies", inputs.replies,
                       "--contexts", inputs.contexts, "--seed", "s", "--out", tmp_path / "out")
    assert code == 0 and events[0]["event"] == "merged"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["holdouts.jsonl", "train.jsonl"]


def test_fetch_refuses_a_disabled_or_unknown_corpus(capfd):
    for name in ("conda", "dailydialog"):
        code, events = run(capfd, "fetch", "--corpus", name)
        assert code == 2 and events[-1]["code"] == "refused"


@pytest.mark.parametrize("raw", [b"{\"id\": \"a private line\"}\n", b"a private line\n", b"\xff\xfe"])
def test_a_broken_file_is_an_error_event_without_its_text(tmp_path, capfd, raw):
    for name in ("contexts.jsonl", "preset.json"):
        (tmp_path / name).write_bytes(raw)
    code, events = run(capfd, "public", "generate", "--contexts", tmp_path / "contexts.jsonl", "--preset",
                       tmp_path / "preset.json", "--out", tmp_path / "replies")
    assert code == 1 and events[-1]["event"] == "error" and "private" not in json.dumps(events)
