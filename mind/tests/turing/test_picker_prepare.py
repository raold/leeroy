"""`turing picker prepare` and the gate as a run's last phase, on invented pairs and a fake Ollama that
only lists its models. Then what the mind and picker/ share as data or over a pipe: the plan's commands
against that package's own parser, its scores file against the gate's reader, its server against the client."""
import asyncio
import functools
import hashlib
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from leeroy_mind.config import load_config
from leeroy_mind.gputrain import ledger, plan as gpuplan, runner
from leeroy_mind.lifecycle import venv_python
from leeroy_mind.talk import pickclient
from leeroy_mind.turing import pickerbase, pickergate, pickerrun
from leeroy_mind.turing.pickertext import context_hash
from turing.pickerkit import LATENCY, onnx_model, planted_pairs, sha, write_lines
from turing.test_pickercli import Made, held_out, lines, picker
from turing.test_pickerdata import Db
from turing.test_pickerpanel import CUT, T0, blind_set, rig  # noqa: F401

DAY = 86400.0
PICKER = Path(__file__).resolve().parents[3] / "picker"
LIVE = "live-model:q4"
DIGEST = "ab" * 32
PRESET = {"model": LIVE, "think": False, "options": {"temperature": 0.9, "num_ctx": 4096}}
PINS = {"torch": "2.11.0", "transformers": "5.22.1", "sentencepiece": "0.2.1", "onnx": "1.24.0", "onnxruntime": "1.31.1"}


@pytest.fixture
def ollama():
    """/api/tags, and what else was asked."""
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            raw = json.dumps({"models": [{"name": LIVE, "digest": DIGEST},
                                         {"name": "other", "digest": "cd" * 32}]}).encode()
            self.send_response(200 if self.path == "/api/tags" else 404)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            asked.append(self.path)
            self.send_error(500)

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    server.asked, server.url = asked, f"http://127.0.0.1:{server.server_port}"
    yield server
    server.shutdown()
    server.server_close()


@functools.cache
def card() -> str:
    """The picker's own, which the mind knows nothing of."""
    if not (PICKER / "leeroy_picker").is_dir():
        return "invented"
    return subprocess.run([sys.executable, "-B", "-c", "from leeroy_picker.card import CHATTER_CARD as c; print(c, end='')"],
                          cwd=PICKER, capture_output=True, encoding="utf-8", timeout=60, check=True).stdout


class Ready(Made):
    """A mind, a dataset and a training folder with everything `prepare` asks for. The picker's venv is a
    file: `versions` is what its Python would say is installed."""

    def __init__(self, rig, ollama):  # noqa: F811
        super().__init__(rig)
        self.repo, self.train = rig.root, rig.root / "train"
        (rig.data / "mind.toml").write_text(f'[models]\nlive = "{LIVE}"\n[ollama]\nurl = "{ollama.url}"\n',
                                            encoding="utf-8")
        assert load_config(rig.data / "mind.toml").models.live == LIVE
        self.add_to_dataset({"preset.json": json.dumps(PRESET).encode(), "bench_prompts.jsonl": b"{}\n"})
        self.contexts = self.train / "picker" / "contexts.jsonl"
        self.contexts.parent.mkdir(parents=True)
        self.write_contexts()
        self.base = self.train / "models" / "deberta-v3-base" / "8ccc9b6f.json"
        self.base.parent.mkdir(parents=True)
        self.base.write_text("{}")
        self.python = Path(pickclient.command(rig.root, Path("m"))[0])
        self.python.parent.mkdir(parents=True)
        self.python.write_bytes(b"")
        (self.repo / "picker" / "pyproject.toml").write_text("[project.optional-dependencies]\ntrain = " + json.dumps(
            [f"{name}=={pin}" for name, pin in PINS.items()]), encoding="utf-8")
        self.versions = {**PINS, "torch": "2.11.0+cu128"}
        self.replies = self.train / "picker" / "replies" / DIGEST / "replies.jsonl"

    def answer(self, python, *args, cwd=None):
        """In the place of pickerrun._ask."""
        assert python == self.python
        if args[:2] == ("-I", "-c"):
            return json.dumps({name: self.versions.get(name) for name in args[3:]})
        assert args[:2] == ("-m", "leeroy_picker") and args[2:4] in (("pairs", "check"), ("public", "check"))
        assert cwd == self.repo / "picker"
        if not (PICKER / "leeroy_picker").is_dir():
            return '{"type": "done", "outputs": {}, "metrics": {}}\n'
        return subprocess.run([sys.executable, *map(str, args)], cwd=PICKER, capture_output=True, text=True, timeout=60,
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).stdout

    def write_contexts(self, held_out=300, said="stuck"):
        """600 public contexts, as the picker writes them."""
        write_lines(self.contexts, [
            {"id": f"irc:{i}", "corpus": "irc", "speaker": f"p{i}", "lines": ["anyone there?", f"{said} {i}"],
             "human_reply": f"me too {i}", "split": "holdout_speakers" if i < held_out else "train"} for i in range(600)])

    def add_to_dataset(self, files):
        manifest = json.loads((self.dataset / "manifest.json").read_text(encoding="utf-8"))
        for name, raw in files.items():
            (self.dataset / name).write_bytes(raw)
            manifest["files"][name] = hashlib.sha256(raw).hexdigest()
        (self.dataset / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def cache(self, n=600, nicks=(), **setup):
        self.replies.parent.mkdir(parents=True, exist_ok=True)
        write_lines(self.replies, [{"id": r["id"], "context": context_hash(r["lines"]),
                                    "reply": "[NAME]: yeah" if i in nicks else "yeah"}
                                   for i, r in enumerate(lines(self.contexts)[:n])])
        (self.replies.parent / "setup.json").write_text(json.dumps(
            {"card": card(), "think": False, "options": PRESET["options"], **setup}), encoding="utf-8")

    def prepare(self, run="picker-1", *args):
        return picker(self.rig, "prepare", "--dataset", self.dataset, "--run", run, "--train-root", self.train, *args)

    def plan(self, run="picker-1"):
        return gpuplan.load(self.rig.data / ledger.PLANS / f"{run}.toml")

    def run(self, run="picker-1"):
        return self.folder / "models" / run


@pytest.fixture
def ready(rig, ollama, monkeypatch):  # noqa: F811
    made = Ready(rig, ollama)
    monkeypatch.setattr(pickerrun, "_ask", made.answer, raising=False)
    return made


def names(plan):
    return [p.name for p in plan.phases]


# -- the plan ------------------------------------------------------------------------------------------

def test_prepare_writes_picker_1(ready, ollama, capsys):
    assert ready.prepare() == 0
    plan = ready.plan()
    assert names(plan) == ["bench", "public-replies", "train", "export", "gate"]
    assert [(p.gpu, p.est_min, p.vram_gib) for p in plan.phases] == [
        ("ollama:<live>", 10, 19), ("ollama:<live>", 30, 19), ("free", 25, 6), ("none", 10, 0), ("none", 5, 0)]
    assert (plan.id, plan.track, plan.disk_gib, plan.ram_gib) == ("picker-1", "picker", 15, 16)
    assert plan.phases[2].checkpoint_every_min == 10 and gpuplan.quiet_min(plan) == 65.5
    judged, contexts = ready.run() / "judged.jsonl", ready.run() / "contexts.jsonl"
    assert {Path(i.path): i.sha256 for i in plan.inputs} == {
        p: sha(p) for p in (ready.dataset / "manifest.json", contexts, ready.base, judged)}
    assert sha(contexts) == sha(ready.contexts)
    assert plan.checks[0].startswith("B1") and "1 s more at p50" in plan.checks[0] and "1.5 s more at p90" in plan.checks[0]
    assert [c.removeprefix("P0 ") for c in plan.checks[1:]] == [
        *pickergate.BLOCKING, "flags_auc", "baseline_margin"]
    assert ollama.asked == ["/api/tags"]        # nothing was loaded, nothing was started
    assert ledger.read_active(ready.rig.data) is None and not (ready.rig.data / ledger.RUNS).exists()
    said = capsys.readouterr()
    assert "picker-1" in said.out and gpuplan.digest(ready.rig.data / ledger.PLANS / "picker-1.toml")[:12] in said.out
    assert said.err == ""


def test_prepare_picker_2_reuses_cached_public_replies(ready):
    ready.cache()
    assert ready.prepare("picker-2") == 0
    plan = ready.plan("picker-2")
    assert names(plan) == ["bench", "train", "export", "gate"]
    train, own = plan.phases[1].cmd, ready.run("picker-2") / "replies.jsonl"
    assert sha(own) == sha(ready.replies) and str(ready.replies) not in train
    assert train[train.index("--public-replies") + 1] == str(own) in {i.path for i in plan.inputs}


def test_what_another_run_adds_or_samples_changes_no_input_of_this_one(ready):
    """Another go of picker-1 may bring replies that failed; a run that has begun could not be prepared again."""
    ready.cache(590)
    assert ready.prepare("picker-2") == 0
    ready.cache(600)
    ready.write_contexts(said="lost")
    plan = ready.plan("picker-2")
    assert {i.path: i.sha256 for i in plan.inputs} == {i.path: sha(i.path) for i in plan.inputs}
    shared = [i.path for i in plan.inputs if ready.train in Path(i.path).parents]
    assert shared == [str(ready.base)] and str(ready.contexts) not in sum((p.cmd for p in plan.phases), ())


def test_replies_to_other_lines_are_no_cache(ready):
    """A changed reader may give the same ids other lines: the merge would find no reply to those."""
    ready.cache()
    assert ready.prepare() == 0 and (ready.run() / "replies.jsonl").exists()
    ready.write_contexts(said="lost")
    assert ready.prepare() == 0 and "public-replies" in names(ready.plan())
    assert not (ready.run() / "replies.jsonl").exists()


def test_a_run_whose_gate_cannot_pass_is_not_prepared(ready, capsys):
    """`train` would refuse it, after the bench and the replies."""
    ready.write_contexts(held_out=199)
    assert ready.prepare() == 2
    err = capsys.readouterr().err
    assert "199" in err and "200" in err and len(err.splitlines()) == 1
    assert not ready.run().exists() and not (ready.rig.data / ledger.PLANS).exists()


@pytest.mark.skipif(not (PICKER / "leeroy_picker").is_dir(), reason="no picker/ beside the mind")
@pytest.mark.parametrize("held_out, nicks, says", [
    (300, range(400, 600), None), (300, range(399, 600), "many_left_out_201_of_600"),
    (205, range(6), "few_holdout_pairs_199_of_200")])
def test_cached_replies_that_train_would_refuse_are_said_by_prepare(ready, capsys, held_out, nicks, says):
    """The picker is asked, as the rule of what no pair takes is its own."""
    ready.write_contexts(held_out)
    ready.cache(nicks=nicks)
    assert ready.prepare() == (2 if says else 0)
    err = capsys.readouterr().err
    assert (says in err and not ready.run().exists()) if says else err == ""


def test_a_picker_that_gives_no_answer_prepares_nothing(ready, capsys, monkeypatch):
    ready.cache()
    monkeypatch.setattr(pickerrun, "_ask", lambda python, *args, cwd=None: ready.answer(python, *args, cwd=cwd)
                        if args[0] == "-I" else "Traceback\n")
    assert ready.prepare() == 2 and "answer" in capsys.readouterr().err and not ready.run().exists()


def test_few_replies_are_no_cache(ready):
    ready.cache(540)
    assert ready.prepare() == 0 and "public-replies" in names(ready.plan())


@pytest.mark.skipif(not (PICKER / "leeroy_picker").is_dir(), reason="no picker/ beside the mind")
@pytest.mark.parametrize("n", [600, 420, 0])
@pytest.mark.parametrize("setup", [{"card": "an older card"}, {"think": None}, {"options": {"temperature": 0.2}}])
def test_replies_that_were_asked_for_otherwise_are_said_by_prepare(ready, capsys, n, setup):
    """All there, `train` would learn them as if they were today's. Too few, the picker adds none to them,
    which a run would find out after its bench."""
    ready.cache(n, **setup)
    was = {p.name: p.read_bytes() for p in ready.replies.parent.iterdir()}
    assert ready.prepare() == 2
    err = capsys.readouterr().err
    assert "replies_of_another_preset" in err and str(ready.replies.parent) in err and len(err.splitlines()) == 1
    assert not ready.run().exists() and not (ready.rig.data / ledger.PLANS).exists()
    assert {p.name: p.read_bytes() for p in ready.replies.parent.iterdir()} == was
    ready.replies.parent.rename(ready.train / "away")
    assert ready.prepare() == 0 and "public-replies" in names(ready.plan())


@pytest.mark.skipif(not (PICKER / "leeroy_picker").is_dir(), reason="no picker/ beside the mind")
def test_replies_are_not_reused_when_their_setup_is_gone(ready, capsys):
    """Nobody can say which card they answer."""
    ready.cache()
    (ready.replies.parent / "setup.json").unlink()
    assert ready.prepare() == 2 and "replies_of_another_preset" in capsys.readouterr().err


def test_a_few_replies_that_never_came_are_no_reason_to_ask_again(ready):
    ready.cache(576)
    assert ready.prepare() == 0 and "public-replies" not in names(ready.plan())


def test_the_phases_run_the_picker_in_its_own_venv_and_the_gate_in_the_minds(ready):
    assert ready.prepare() == 0
    *theirs, gate = ready.plan().phases
    assert {p.cmd[:3] for p in theirs} == {(str(ready.python), "-m", "leeroy_picker")}
    assert {p.cwd for p in theirs} == {str(ready.repo / "picker")}
    assert gate.cmd[:3] == (str(venv_python(ready.repo)), "-m", "leeroy_mind") and gate.cwd == str(ready.repo / "mind")


@pytest.mark.skipif(not (PICKER / "leeroy_picker").is_dir(), reason="no picker/ beside the mind")
def test_the_picker_takes_the_commands_of_its_phases(ready, ollama):
    """Asked of its own parser, in a process of its own: a wrong flag would cost an evening on the GPU."""
    assert ready.prepare() == 0
    script = ("import json, sys; sys.path.insert(0, sys.argv[1]); from leeroy_picker.__main__ import parser\n"
              "for argv in json.loads(sys.argv[2]):\n    a = vars(parser().parse_args(argv)); a.pop('run')\n"
              "    print(json.dumps(a, default=str))")
    argvs = [list(p.cmd[3:]) for p in ready.plan().phases[:4]]
    got = subprocess.run([sys.executable, "-c", script, str(PICKER), json.dumps(argvs)], capture_output=True, text=True,
                         env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, timeout=60)
    assert got.returncode == 0, got.stderr
    bench, replies, train, finish = map(json.loads, got.stdout.splitlines())
    run, data = ready.run(), ready.dataset
    assert (bench["prompts"], bench["out"], bench["preset"]) == (
        str(data / "bench_prompts.jsonl"), str(run / "bench.json"), str(data / "preset.json"))
    assert (replies["contexts"], replies["preset"], replies["out"]) == (
        str(run / "contexts.jsonl"), str(data / "preset.json"), str(ready.train / "picker" / "replies"))
    assert replies["digest"] == ready.replies.parent.name       # `train` reads those of these weights
    assert bench["ollama"] == replies["ollama"] == ollama.url   # the one whose weights these are
    assert (train["local"], train["contexts"], train["public_replies"], train["out"], train["models"]) == (
        str(data / "pairs_local.jsonl"), str(run / "contexts.jsonl"), str(ready.replies), str(run),
        str(ready.train / "models"))
    assert (finish["run_dir"], finish["manifest"], finish["judged"]) == (
        str(run), str(data / "manifest.json"), str(run / "judged.jsonl"))


@pytest.mark.skipif(not (PICKER / "leeroy_picker").is_dir(), reason="no picker/ beside the mind")
def test_the_bench_stops_itself_before_the_run_does(ready):
    """A phase the run ends is a failed one, and nothing is trained. The last turn may be two timeouts long."""
    assert ready.prepare() == 0
    got = subprocess.run([sys.executable, "-B", "-c", "from leeroy_picker.bench import MEASURE_MAX_S, TIMEOUT_S\n"
                          "print(MEASURE_MAX_S + 2 * TIMEOUT_S)"], cwd=PICKER, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr
    assert float(got.stdout) + 5 * 60 < 60 * runner.deadline_min(ready.plan().phases[0])


def test_the_judged_lines_go_along_masked_and_as_the_baseline_reads_them(ready):
    his, hers, *_ = ready.rig.talk(T0 - 2 * DAY)
    dm = Db(ready.rig.store, ready.rig.data, ready.train).post(T0 - 2 * DAY, 103, "honestly", channel="dm:103")
    blind_set(ready.rig, "s1", 1.0, [("him", his, "lol, [NAME]"), ("bot", hers, "Honestly."), ("bot", dm, "Honestly?")])
    assert ready.prepare() == 0
    rows = lines(ready.run() / "judged.jsonl")
    j1, j2 = ([r for r in rows if r["source"] == s] for s in ("j1", "j2"))
    assert len(j1) == 150 and {r["kind"] for r in j1} == {"negative", "positive"}
    assert all(set(r) == {"id", "source", "kind", "human", "bot"} and set(r["human"]) == {"context", "channel", "text"}
               and r["id"].startswith("j1:") for r in j1)
    assert [(r["id"], *(set(r) - {"id", "source"})) for r in j2] == [
        ("j2:s1:1", "human"), ("j2:s1:2", "bot"), ("j2:s1:3", "bot")]
    assert j2[0]["human"] == {"context": [], "channel": "whisper", "text": "lol, [NAME]"}
    assert j2[2]["bot"] == {"context": [], "channel": "dm", "text": "honestly"}
    assert "Belra" not in (ready.run() / "judged.jsonl").read_text(encoding="utf-8")
    want = ready.folder / "want.jsonl"
    assert picker(ready.rig, "baseline", "--dataset", ready.dataset, "--out", ready.model, "--score-out", want) == 0
    assert [r["id"] for r in rows] == [r["id"] for r in lines(want)[1:] if r.get("source") in ("j1", "j2")]


def test_too_few_judged_pairs_are_said_before_the_evening(ready, capsys):
    ready.rig.store.conn.execute("DELETE FROM turing_pair WHERE kind = 'negative' AND unit NOT IN "
                                 "(SELECT unit FROM turing_pair WHERE kind = 'negative' LIMIT 10)")
    ready.rig.store.conn.commit()
    assert ready.prepare() == 0
    err = capsys.readouterr().err
    assert "10 negative" in err and "50" in err and "positive" not in err


def test_what_is_missing_is_said_and_nothing_is_written(ready, ollama, capsys):
    def gone(path):
        path.rename(path.with_suffix(".away"))
        return lambda: path.with_suffix(".away").rename(path)

    def two_models():
        other = ready.base.with_name("0" * 8 + ".json")
        other.write_text("{}")
        return other.unlink

    def other_live():
        toml = ready.rig.data / "mind.toml"
        was = toml.read_text(encoding="utf-8")
        toml.write_text(was.replace(LIVE, "another-model"), encoding="utf-8")
        return lambda: toml.write_text(was, encoding="utf-8")

    def active():
        path = ready.rig.data / ledger.ACTIVE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"id": "picker-1", "attempt": 1}), encoding="utf-8")
        return path.unlink
    for spoil, says in ((lambda: gone(ready.python), "venv"), (lambda: gone(ready.contexts), "contexts"),
                        (lambda: gone(ready.base), "base model"), (two_models, "base model"),
                        (lambda: gone(ready.dataset / "preset.json"), "dataset"), (other_live, "another live model"),
                        (active, "under way")):
        back = spoil()
        assert ready.prepare() == 2, says
        said = capsys.readouterr()
        assert says in said.err and len(said.err.splitlines()) == 1 and said.out == ""
        assert not ready.run().exists() and not (ready.rig.data / ledger.PLANS).exists()
        back()
    ollama.shutdown()
    ollama.server_close()
    assert ready.prepare() == 2 and "Ollama" in capsys.readouterr().err
    assert ready.prepare("Picker 1") == 2 and "id" in capsys.readouterr().err


def test_a_venv_that_cannot_train_is_said_before_the_evening(ready, capsys):
    """What is missing there would else show after forty quiet minutes."""
    ready.versions = {**ready.versions, "transformers": "4.57.1", "onnx": None, "torch": "2.11.0"}
    assert ready.prepare() == 2
    err = capsys.readouterr().err
    assert all(x in err for x in ("onnx is missing", "transformers is 4.57.1, not 5.22.1", "torch is 2.11.0, not its cu128"))
    assert "onnxruntime" not in err and "sentencepiece" not in err and len(err.splitlines()) == 1
    assert not ready.run().exists() and not (ready.rig.data / ledger.PLANS).exists()
    ready.versions = {**PINS, "torch": "2.11.0+cu128"}
    assert ready.prepare() == 0


def test_the_pickers_own_python_is_asked(ready, capsys, monkeypatch):
    monkeypatch.undo()
    assert pickerrun._versions(Path(sys.executable), ["pytest", "leeroy-no-such-package"]) == {
        "pytest": pytest.__version__, "leeroy-no-such-package": None}
    with pytest.raises(pickergate.Refused, match="does not run"):
        pickerrun._versions(ready.python, ["pytest"])       # an empty file


@pytest.mark.skipif(not (PICKER / "pyproject.toml").is_file(), reason="no picker/ beside the mind")
def test_the_picker_pins_what_a_run_needs():
    pins = pickerrun._pins(PICKER)
    assert {"torch", "transformers", "sentencepiece", "onnx", "onnxruntime", "tokenizers"} <= set(pins)
    assert all(pin[0].isdigit() for pin in pins.values())


def test_a_run_that_has_begun_is_not_prepared_again(ready, capsys):
    """Its plan goes on where it stopped; another one could not use what is there."""
    assert ready.prepare() == 0 and ready.prepare() == 0
    was = (ready.rig.data / ledger.PLANS / "picker-1.toml").read_bytes()
    (ready.run() / "train.jsonl").write_text("{}\n")
    capsys.readouterr()
    assert ready.prepare() == 2 and "has begun" in capsys.readouterr().err
    assert (ready.rig.data / ledger.PLANS / "picker-1.toml").read_bytes() == was
    assert ready.prepare("picker-2") == 0


def test_prepare_prints_no_text(ready, capsys):
    assert ready.prepare() == 0
    said = "".join(capsys.readouterr())
    plan = (ready.rig.data / ledger.PLANS / "picker-1.toml").read_text(encoding="utf-8")
    assert not [w for w in ("honestly", "lol", "mage", "adore", "Belra") if w in said + plan]


# -- the gate as a phase ---------------------------------------------------------------------------------

def finished(ready, *args, better=True):
    """What the picker's phases leave in the run's folder; its scores say his line is ahead (`better`)."""
    assert ready.prepare("picker-1", *args) == 0
    run = ready.run()
    holdouts = write_lines(run / "holdouts.jsonl", lines(ready.public)[:200])
    model = onnx_model(run / "onnx", {"version": "onnx-1", "trained_on": sha(ready.dataset / "manifest.json"),
                                      "public": sha(holdouts)})
    rows, judged = [], lines(run / "judged.jsonl")
    for i, r in enumerate([{"id": r.id, "source": r.source} for r in held_out()] + lines(holdouts) + judged):
        ahead = i % 2 if r.get("kind") == "positive" else better
        rows.append({k: v for k, v in r.items() if k not in ("human", "bot")}
                    | {"s_human": 1.0 if ahead else 0.0, "s_bot": 0.5})
    write_lines(run / "scores.jsonl", [{
        "scores": 1, "kind": "onnx", "version": "onnx-1", "model": str(model), "sha256": pickclient.digest(model),
        "dataset": sha(ready.dataset / "manifest.json"), "trained_on": sha(ready.dataset / "manifest.json"),
        "public": sha(holdouts), "rows": {"local": 500, "public": 200, "j1": 150, "j2": 0}, "latency": LATENCY}, *rows])
    return run


def gate_phase(ready, capsys):
    capsys.readouterr()
    code = picker(ready.rig, *ready.plan().phases[-1].cmd[5:-2])
    said = capsys.readouterr()
    print(said.err)     # for a test that fails
    return code, [json.loads(line) for line in said.out.splitlines()]


def test_the_gate_phase_trains_the_baseline_and_prints_events_only(ready, capsys):
    run = finished(ready)
    code, events = gate_phase(ready, capsys)
    assert code == 0 and [e["type"] for e in events] == ["loaded", "eval", "done"]
    done = events[-1]
    assert done["outputs"] == {n: sha(run / n) for n in ("baseline.json", "baseline.scores.jsonl", "gate.json")}
    # both are right every time, so the ONNX one misses only its margin over the baseline
    assert (done["metrics"]["decision_onnx"], done["metrics"]["decision_baseline"]) == (0, 1)
    assert (done["metrics"]["onnx_not_passed"], done["metrics"]["baseline_not_passed"]) == (1, 0)
    assert done["metrics"]["onnx_pair_auc"] == 1.0 and done["metrics"]["onnx_baseline_margin"] == 0.0
    assert all(type(v) in (int, float) for e in events for k, v in (*e.items(), *e.get("metrics", {}).items())
               if k not in ("type", "outputs", "metrics"))
    head, *rows = lines(run / "baseline.scores.jsonl")
    assert head["public"] == sha(run / "holdouts.jsonl")
    assert head["rows"] == {"local": 500, "public": 200, "j1": 150, "j2": 0}
    want = ready.folder / "want.jsonl"
    assert picker(ready.rig, "baseline", "--dataset", ready.dataset, "--out", ready.model, "--score",
                  run / "holdouts.jsonl", "--score-out", want) == 0
    assert pickerbase.load(run / "baseline.json") == pickerbase.load(ready.model) and rows == lines(want)[1:]
    assert picker(ready.rig, "install", "--gate", run / "gate.json") == 0
    assert pickclient.installed(ready.repo)["path"] == str((run / "baseline.json").resolve())


def test_a_gate_phase_that_was_stopped_starts_over_and_a_finished_one_ends_as_it_did(ready, capsys):
    """It may have been killed when gate.json was there and its last line was not."""
    run = finished(ready)
    (run / "baseline.json").write_text("half a model")
    code, events = gate_phase(ready, capsys)
    assert code == 0
    was = {p.name: p.read_bytes() for p in run.iterdir() if p.is_file()}
    assert gate_phase(ready, capsys) == (0, events[-1:])
    assert {p.name: p.read_bytes() for p in run.iterdir() if p.is_file()} == was


@pytest.mark.parametrize("name", ["scores.jsonl", "baseline.scores.jsonl", "baseline.json", "gate.json"])
def test_a_gate_of_other_files_than_those_there_is_refused_and_kept(ready, capsys, name):
    run = finished(ready)
    assert gate_phase(ready, capsys)[0] == 0
    if name == "gate.json":
        (run / name).write_text((run / name).read_text(encoding="utf-8").replace('"decision": "baseline"', '"decision": "onnx"'),
                                encoding="utf-8")
    else:
        (run / name).write_bytes((run / name).read_bytes().replace(b"0.5", b"0.25") + b"\n")
    was = (run / "gate.json").read_bytes()
    assert gate_phase(ready, capsys) == (2, [{"type": "error", "code": "gate_refused"}])
    assert (run / "gate.json").read_bytes() == was


@pytest.mark.parametrize("name, before", [("judged.jsonl", []), ("holdouts.jsonl", ["loaded"]),
                                          ("scores.jsonl", ["loaded", "eval"])])
def test_a_gate_phase_without_its_files_ends_with_a_code(ready, capsys, name, before):
    run = finished(ready)
    (run / name).unlink()
    code, events = gate_phase(ready, capsys)
    assert code == 2 and [e["type"] for e in events[:-1]] == before
    assert events[-1] == {"type": "error", "code": "gate_refused"} and not (run / "gate.json").exists()


def test_one_seed_makes_the_whole_run(ready, capsys, monkeypatch):
    seeds, train = [], pickerbase.train
    monkeypatch.setattr(pickerbase, "train", lambda rows, *, seed, **kw: seeds.append(seed) or train(rows, seed=seed, **kw))
    args = ("--seed", "another")
    finished(ready, *args)
    merged = ready.plan().phases[2].cmd
    assert merged[merged.index("--seed") + 1] == "another"
    assert gate_phase(ready, capsys)[0] == 0 and seeds == ["another"]


def test_a_failure_in_the_gate_phase_is_a_code_too(ready, capsys, monkeypatch):
    finished(ready)
    with monkeypatch.context() as broken:
        broken.setattr(pickergate, "run", lambda *a: 1 / 0)
        code, events = gate_phase(ready, capsys)
    assert code == 1 and events[-1] == {"type": "error", "code": "zerodivisionerror"}
    code, events = gate_phase(ready, capsys)        # another go
    assert code == 0 and events[-1]["type"] == "done"


def test_the_gate_by_hand_still_wants_its_files(ready, capsys):
    for args in ([], ["--out", "x"], ["--run", "x", "--out", "y"]):
        with pytest.raises(SystemExit):
            picker(ready.rig, "gate", "--dataset", ready.dataset, *args)
    assert "--baseline-scores" in capsys.readouterr().err


# -- what picker/ and the mind share --------------------------------------------------------------------

FIXTURE = PICKER / "tests" / "fixtures" / "scores_golden.jsonl"


@pytest.mark.skipif(not FIXTURE.exists(), reason="no picker/ beside the mind")
def test_the_gate_reads_the_pickers_scores_file():
    """The picker's own tests hold its score_file to this file."""
    got = pickergate.read_scores(FIXTURE)
    assert got.local == {"slot:c:1": (2.25, 1.25), "draft:b:2": (1.25, 3.25), "flag:3": (1.25, 1.25)}
    assert got.public == {"public:irc:1:2": (2.25, 3.25)} and got.blind == ([3.25], [1.25])
    assert got.controls == {"j1:2026-12-20:n1": ("negative", (1.25, 2.25)),
                            "j1:2026-12-20:p1": ("positive", (2.25, 1.25))}


def test_a_folders_digest_is_the_one_the_picker_computes(tmp_path):
    (tmp_path / "more").mkdir()
    for name, raw in (("model.int8.onnx", b"an onnx model"), ("tokenizer.json", b"its tokenizer"), ("more/a.txt", b"")):
        (tmp_path / name).write_bytes(raw)
    assert pickclient.digest(tmp_path) == "dded8c1517b4b35567aa549cf3b504d4902022b4c08effb4e3e95c57552e3118"


SERVE = '''
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from leeroy_picker import score, serve
class Scorer:
    version, sha256 = "v1", "ab" * 32
    def __init__(self, model, *, threads):
        pass
    def score(self, context, channel, drafts):
        return [len(d) + len(context) / 4 for d in drafts]
score.Scorer = Scorer
serve.main(Path("model"))
'''


@pytest.mark.skipif(not (PICKER / "leeroy_picker").is_dir(), reason="no picker/ beside the mind")
def test_the_client_and_the_pickers_server_understand_each_other(monkeypatch):
    """The real server but for its model, in a process of its own."""
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")

    async def go():
        client = pickclient.PickClient([sys.executable, "-c", SERVE, str(PICKER)], version="v1", timeout_s=10.0)
        try:
            assert await client.ready()
            assert await client.score(["hi"], "whisper", ["one", "caf\u00e9 \u2028", "a"]) == [3.25, 6.25, 1.25]
            assert await client.score([], "no channel", ["one"]) is None        # refused, and still in step
            return await client.score([], "guild", ["four"])
        finally:
            await client.close()
    assert asyncio.run(go()) == [4.0]
