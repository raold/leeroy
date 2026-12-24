"""The commands, run in this process: they pass their arguments on and print events, never a text."""
import hashlib
import json
import re
import shlex
from pathlib import Path

import pytest

from leeroy_picker import __main__ as cli
from leeroy_picker import bench, corpora, fetch, onnx_export, public, score, serve
from leeroy_picker import train as trainer
from leeroy_picker.corpora import Corpus
from leeroy_picker.files import Failed, Refused

from conftest import DIGEST, check_event
from test_pairs import CONTEXTS, ROWS, Inputs
from test_public import FIXTURE_CORPORA, PRESET, contexts


def run(capfd, *argv) -> tuple[int, list[dict]]:
    code = cli.main([str(a) for a in argv])
    out, err = capfd.readouterr()
    assert err == ""
    return code, [check_event(json.loads(line)) for line in out.splitlines()]


def sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_sample_reads_the_enabled_corpora_and_writes_a_new_file(tmp_path, capfd, monkeypatch):
    on, off = (Corpus(name=t.corpus, enabled=t.corpus != "twitchchat", contexts=400, share_max=0.2)
               for t in FIXTURE_CORPORA)
    monkeypatch.setattr(corpora, "load_registry", lambda: [on, off])
    monkeypatch.setattr(public, "read_talk", lambda corpus, root: {t.corpus: t for t in FIXTURE_CORPORA}[corpus.name])
    out = tmp_path / "contexts.jsonl"
    code, events = run(capfd, "public", "sample", "--out", out, "--seed", "s", "--corpora", tmp_path)
    done = events[-1]
    assert code == 0 and done["type"] == "done" and done["outputs"] == {"contexts.jsonl": sha256(out)}
    assert done["metrics"]["contexts"] == 400 and done["metrics"]["twitch"] == 0
    assert done["metrics"]["few_holdout_pairs"] == 40 and done["metrics"]["left_out_human_nick"] == 0
    assert public.read_contexts(out) == public.sample(FIXTURE_CORPORA[:1], n=400, seed="s")
    was = out.read_bytes()
    code, events = run(capfd, "public", "sample", "--out", out, "--seed", "t", "--corpora", tmp_path)
    assert code == 2 and events == [events[0], events[1], {"type": "error", "code": "output_exists"}]
    assert out.read_bytes() == was


def bench_prompts(folder, monkeypatch, options):
    monkeypatch.setattr(bench, "PROMPTS_MIN", 2, raising=False)
    rows = [{"id": f"b:{i}", "messages": [{"role": "user", "content": f"an invented line {i}"}], "options": options}
            for i in range(2)]
    (folder / "bench_prompts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_generate_and_bench_take_model_think_and_options_from_the_preset(tmp_path, capfd, fake_ollama, monkeypatch):
    (tmp_path / "preset.json").write_text(json.dumps(PRESET), encoding="utf-8")
    (tmp_path / "contexts.jsonl").write_bytes(public.contexts_file(contexts(3)))
    bench_prompts(tmp_path, monkeypatch, {"num_ctx": 4096})
    code, events = run(capfd, "public", "generate", "--contexts", tmp_path / "contexts.jsonl", "--preset",
                       tmp_path / "preset.json", "--out", tmp_path / "replies", "--ollama", fake_ollama.url)
    assert code == 0 and events[-1] == {
        "type": "done", "metrics": {"written": 3, "failed": 0, "left_out_model_nick": 0, "left_out_model_think": 0,
                                    "left_out_model_empty": 0},
        "outputs": {"model": DIGEST, "replies.jsonl": sha256(tmp_path / "replies" / DIGEST / "replies.jsonl")}}
    assert fake_ollama.requests[0]["options"] == PRESET["options"] and fake_ollama.requests[0]["think"] is False
    code, events = run(capfd, "bench", "--prompts", tmp_path / "bench_prompts.jsonl", "--preset",
                       tmp_path / "preset.json", "--out", tmp_path / "bench.json", "--ollama", fake_ollama.url)
    assert code == 0 and events[-1]["outputs"] == {"bench.json": sha256(tmp_path / "bench.json")}
    assert events[-1]["metrics"]["passed"] == 1 and events[-1]["metrics"]["failed"] == 0
    assert all(r["think"] is False for r in fake_ollama.requests)


def test_pairs_merge(tmp_path, capfd):
    inputs = Inputs(tmp_path)
    inputs.write(ROWS, CONTEXTS)
    code, events = run(capfd, "pairs", "merge", "--local", inputs.local, "--public-replies", inputs.replies,
                       "--contexts", inputs.contexts, "--seed", "s", "--out", tmp_path / "out")
    # what a trained model's version.json takes: `public` and `trained_on`
    assert code == 0 and events[-1]["outputs"] == {
        "train.jsonl": sha256(tmp_path / "out" / "train.jsonl"),
        "holdouts.jsonl": sha256(tmp_path / "out" / "holdouts.jsonl"),
        "manifest.json": sha256(inputs.folder / "manifest.json")}
    assert events[-1]["metrics"]["train_public"] == 56
    assert events[-1]["metrics"]["left_out_human_nick"] == events[-1]["metrics"]["left_out_model_nick"] == 0
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["holdouts.jsonl", "train.jsonl"]


def test_a_bench_that_measured_nothing_is_an_error_and_one_that_missed_the_bar_is_none(
        tmp_path, capfd, fake_ollama, monkeypatch):
    fake_ollama.broken = lambda body: body["options"].get("seed") == 2
    (tmp_path / "preset.json").write_text(json.dumps(PRESET), encoding="utf-8")
    bench_prompts(tmp_path, monkeypatch, {})
    command = ("bench", "--prompts", tmp_path / "bench_prompts.jsonl", "--out", tmp_path / "bench.json",
               "--ollama", fake_ollama.url)
    code, events = run(capfd, *command)
    assert code == 1 and events[-2:] == [{"type": "eval", "prompts": 2, "failed": 1, "empty": 0},
                                         {"type": "error", "code": "bench_not_measured"}]
    assert json.loads((tmp_path / "bench.json").read_text(encoding="utf-8"))["passed"] is None
    fake_ollama.broken = lambda body: False
    monkeypatch.setattr(bench, "BENCH_P50_DELTA_MS", -10**6)
    code, events = run(capfd, *command)
    assert code == 0 and events[-1]["type"] == "done" and events[-1]["metrics"]["passed"] == 0


@pytest.mark.parametrize("preset", [None, "{", "[]", '{"model": "live"}'])
def test_an_earlier_pass_does_not_outlive_a_bench_without_its_preset(tmp_path, capfd, monkeypatch, preset):
    bench_prompts(tmp_path, monkeypatch, {})
    (tmp_path / "bench.json").write_text('{"passed": true}', encoding="utf-8")
    if preset is not None:
        (tmp_path / "preset.json").write_text(preset, encoding="utf-8")
    code, events = run(capfd, "bench", "--prompts", tmp_path / "bench_prompts.jsonl", "--out", tmp_path / "bench.json")
    assert code and events[-1]["type"] == "error" and not (tmp_path / "bench.json").exists()


def written(path, raw=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path


def test_train_merges_and_trains_on_the_pinned_model(tmp_path, capfd, monkeypatch):
    """Twice over: a run that was stopped is started again from its first phase."""
    inputs, calls = Inputs(tmp_path), []
    inputs.write(ROWS, CONTEXTS)
    monkeypatch.setattr(fetch, "checked_model", lambda root: calls.append(root) or root / "checked")

    def fake(cfg, *, base, train, holdouts, out, emit, manifest):
        calls.append((cfg, base, train, holdouts, out, manifest))
        print("a library says hello")
        emit({"type": "eval", "auc_after_cut": 0.9})
        for name in ("model.safetensors", "version.json"):
            written(out / name)
        return out
    monkeypatch.setattr(trainer, "train", fake)
    command = ("train", "--local", inputs.local, "--public-replies", inputs.replies, "--contexts", inputs.contexts,
               "--seed", "s", "--models", tmp_path / "models", "--out", tmp_path / "run")
    for _ in range(2):
        code = cli.main([str(a) for a in command])
        out, err = capfd.readouterr()
        events = [check_event(json.loads(line)) for line in out.splitlines()]
        assert code == 0 and err == "a library says hello\n"        # on stdout it would end the run
        assert events[-1]["metrics"]["auc_after_cut"] == 0.9 and events[-1]["metrics"]["train_public"] == 56
        assert events[-1]["outputs"] == {name: sha256(tmp_path / "run" / at) for name, at in (
            ("train.jsonl",) * 2, ("holdouts.jsonl",) * 2, ("model.safetensors", "trained/model.safetensors"),
            ("version.json", "trained/version.json"))}
    here = tmp_path / "run"
    assert calls[0] == tmp_path / "models" and calls[1] == calls[3] == (
        trainer.Config(), tmp_path / "models" / "checked", here / "train.jsonl", here / "holdouts.jsonl", here / "trained",
        inputs.folder / "manifest.json")


def test_a_training_without_its_model_merges_nothing(tmp_path, capfd):
    inputs = Inputs(tmp_path)
    inputs.write(ROWS, CONTEXTS)
    code, events = run(capfd, "train", "--local", inputs.local, "--public-replies", inputs.replies, "--contexts",
                       inputs.contexts, "--models", tmp_path / "models", "--out", tmp_path / "run")
    assert code == 2 and events == [{"type": "error", "code": "model_not_fetched"}] and not (tmp_path / "run").exists()


def test_finish_exports_and_scores(tmp_path, capfd, monkeypatch):
    calls = []

    def export(trained, out, *, emit):
        calls.append((trained, out))
        written(out / "model.int8.onnx"), written(out / "version.json", b"v")
        return out

    def score_file(model, rows, out, *, threads, judged, manifest, emit):
        calls.append((model, rows, threads, judged, manifest))
        return written(out)
    monkeypatch.setattr(onnx_export, "export", export)
    monkeypatch.setattr(score, "score_file", score_file)
    here = tmp_path / "run"
    command = ("finish", "--run", here, "--manifest", tmp_path / "manifest.json")
    code, events = run(capfd, *command, "--judged", here / "judged.jsonl")
    assert code == 0 and events[-1]["outputs"] == {
        "model.int8.onnx": sha256(here / "onnx" / "model.int8.onnx"), "version.json": sha256(here / "onnx" / "version.json"),
        "scores.jsonl": sha256(here / "scores.jsonl")}
    assert calls == [(here / "trained", here / "onnx"),
                     (here / "onnx", here / "holdouts.jsonl", 2, here / "judged.jsonl", tmp_path / "manifest.json")]
    assert run(capfd, *command)[0] == 0 and calls[-1][3] is None


def test_serve_prints_its_answers_and_no_event(tmp_path, capfd, monkeypatch):
    seen = []
    monkeypatch.setattr(serve, "main", lambda model, threads: seen.append((model, threads)))
    assert cli.main(["serve", "--model", str(tmp_path)]) == 0 and seen == [(tmp_path, 2)]
    assert capfd.readouterr() == ("", "")

    def broken(model, threads):
        raise Refused("model_changed")
    monkeypatch.setattr(serve, "main", broken)
    assert run(capfd, "serve", "--model", tmp_path, "--threads", "4") == (2, [{"type": "error", "code": "model_changed"}])


def test_a_training_that_failed_says_how(tmp_path, capfd, monkeypatch):
    inputs = Inputs(tmp_path)
    inputs.write(ROWS, CONTEXTS)
    monkeypatch.setattr(fetch, "checked_model", lambda root: root)

    def full(cfg, **kw):
        raise Failed("oom")
    monkeypatch.setattr(trainer, "train", full)
    code, events = run(capfd, "train", "--local", inputs.local, "--public-replies", inputs.replies, "--contexts",
                       inputs.contexts, "--out", tmp_path / "run")
    assert code == 1 and events[-1] == {"type": "error", "code": "oom"}


def test_the_readmes_commands_are_commands_and_write_outside_a_checkout():
    readme = Path(__file__).parents[1].joinpath("README.md").read_text(encoding="utf-8").replace("\\\n", " ")
    commands = re.findall(r"^\$P -m leeroy_picker (.*)$", readme, re.M)
    assert len(commands) == 8
    for command in commands:
        args = cli.parser().parse_args(shlex.split(command, comments=True))
        assert getattr(args, "out", None) is None or args.out.as_posix().startswith("F:/leeroy-train/")


def test_fetch_takes_the_enabled_corpora(tmp_path, capfd, monkeypatch):
    monkeypatch.setattr(corpora, "load_registry", lambda: [Corpus(name="on", enabled=True), Corpus(name="off")])
    monkeypatch.setattr(fetch, "fetch", lambda corpus, root: ["a", "b"])
    code, events = run(capfd, "fetch", "--corpora", tmp_path)
    assert code == 0 and events[-1] == {"type": "done", "outputs": {}, "metrics": {"on_files": 2}}


def test_fetch_refuses_a_disabled_or_unknown_corpus(capfd):
    for name, why in (("conda", "corpus_off"), ("dailydialog", "no_such_corpus")):
        code, events = run(capfd, "fetch", "--corpus", name)
        assert code == 2 and events == [{"type": "error", "code": why}]


@pytest.mark.parametrize("raw", [b"{\"a private line\": 1, \"lines\": []}\n", b"a private line\n", b"\xff\xfe"])
def test_a_broken_file_is_an_error_event_without_its_text(tmp_path, capfd, raw):
    for name in ("contexts.jsonl", "preset.json"):
        (tmp_path / name).write_bytes(raw)
    code, events = run(capfd, "public", "generate", "--contexts", tmp_path / "contexts.jsonl", "--preset",
                       tmp_path / "preset.json", "--out", tmp_path / "replies")
    assert code == 1 and events[-1]["type"] == "error" and "private" not in json.dumps(events)


def test_a_model_that_gives_no_answer_is_an_error_with_its_kind(tmp_path, capfd, fake_ollama):
    fake_ollama.broken = lambda body: True
    (tmp_path / "preset.json").write_text(json.dumps(PRESET), encoding="utf-8")
    (tmp_path / "contexts.jsonl").write_bytes(public.contexts_file(contexts(30)))
    code, events = run(capfd, "public", "generate", "--contexts", tmp_path / "contexts.jsonl", "--preset",
                       tmp_path / "preset.json", "--out", tmp_path / "replies", "--ollama", fake_ollama.url)
    assert code == 1 and events[-1] == {"type": "error", "code": "http_500"}
