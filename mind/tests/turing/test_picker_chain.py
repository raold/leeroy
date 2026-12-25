"""The reply picker from the talk to the installed model, through the mind and picker/ in turn, each reading what
the other wrote: the export, the live model's replies, the training rows, the scores, the gate and the install.
Every phase is started as the run's plan has it. A field, an order or a version that only one side changes ends
a phase, or takes the pairs apart, and the gate then lets no ONNX picker through.

Invented talk, in which his lines and the public people's name what the line before them did ("item12") and hers
do not; no text says by itself whose it is, so the baseline learns nothing. picker/ runs as a process of its own,
with a stand-in for what needs torch or onnxruntime (picker/tests/standin.py), and Ollama is a server on loopback."""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from leeroy_mind.gputrain import ledger, plan as gpuplan
from leeroy_mind.gputrain.procs import parse_event
from leeroy_mind.llm.presets import LIVE as LIVE_PRESET
from leeroy_mind.talk import pickclient
from leeroy_mind.turing import pickergate, pickerpanel, pickerrun
from turing.test_pickercli import lines, picker
from turing.test_pickerdata import OPTIONS, Db, write_bank
from turing.test_pickerpanel import blind_set, rig  # noqa: F401

PICKER = Path(__file__).resolve().parents[3] / "picker"
STANDIN = PICKER / "tests" / "standin.py"
LIVE, DIGEST = "live-model:q4", "ab" * 32
CUT = "2026-10-20"
AT = datetime.fromisoformat(CUT).timestamp()
FILLER = ("ok", "sure", "café", "again", "nice", "well", "Belra", "later")
TURN_S = 40.0

pytestmark = pytest.mark.skipif(not STANDIN.is_file(), reason="no picker/ beside the mind")


def item(rng, *but) -> str:
    return rng.choice([x for x in map("item{}".format, range(100)) if x not in but])


def line(rng, about) -> str:
    return f"{rng.choice(FILLER)} {about} {rng.choice(FILLER)}"


@pytest.fixture
def ollama():
    """Answers as Ollama does, and takes only the fields that has. It never names what it was told of."""
    asked, rng = [], random.Random(3)

    class Handler(BaseHTTPRequestHandler):
        def answer(self, status, body):
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self.answer(200 if self.path == "/api/tags" else 404, {"models": [{"name": LIVE, "digest": DIGEST}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if (self.path != "/api/chat" or set(body) != {"model", "messages", "stream", "options", "think"}
                    or body["model"] != LIVE or body["stream"] is not False):
                return self.answer(400, {})
            asked.append(body)
            said = re.findall(r"\bitem\d+\b", body["messages"][-1]["content"])
            self.answer(200, {"message": {"role": "assistant", "content": line(rng, item(rng, *said))}})

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    server.asked, server.url = asked, f"http://127.0.0.1:{server.server_port}"
    yield server
    server.shutdown()
    server.server_close()


def standin(*args, **kw):
    return subprocess.run([sys.executable, "-B", str(STANDIN), *map(str, args)], cwd=PICKER, capture_output=True,
                          encoding="utf-8", timeout=120, **kw)


def ask(python, *args, cwd=None):
    """In the place of pickerrun._ask: picker/'s own answers, but for what its venv has installed."""
    if args[0] == "-I":
        return json.dumps({**pickerrun._pins(PICKER), "torch": f"{pickerrun._pins(PICKER)['torch']}+cu128"})
    assert args[:2] == ("-m", "leeroy_picker")
    return standin(*args[2:]).stdout


def talk(db, rng, member, ts, turns, *, kind="open", zork=False):
    """He whispers, then she answers him with something else and he takes that up, `turns` times; with each
    line of hers the draft it came from. (his lines, hers, the drafts)"""
    now = item(rng)
    his, hers, drafts = [db.say(ts, 1, line(rng, now), member=member)], [], []
    for i in range(turns):
        new = item(rng, now)
        hers.append(db.say(ts + TURN_S * (i + 0.5), member, line(rng, new)))
        draft = line(rng, item(rng, now, new))
        drafts.append(db.draft(hers[-1], f"zork {draft}" if zork and i % 3 == 0 else draft, kind=kind))
        his.append(db.say(ts + TURN_S * (i + 1), 1, line(rng, new), member=member))
        now = new
    return his, hers, drafts


@pytest.fixture
def world(rig, ollama, tmp_path):  # noqa: F811
    """A mind with enough talk before and after CUT for every check of the gate, what the night judge and a blind
    set say of it, and the folders `prepare` reads. The turns in which she answers him are the last ones."""
    data, rng = rig.data, random.Random(5)
    (data / "mind.toml").write_text(f'[models]\nlive = "{LIVE}"\n[ollama]\nurl = "{ollama.url}"\n', encoding="utf-8")
    (data / "turing" / "blind.toml").write_text(
        'guild_names = ["Nightfall"]\nplaces = ["Ashford"]\nexplicit = ["zork"]\n', encoding="utf-8")
    write_bank(data, [{"turn": 9001, "conversation": "private:105"}])
    db = Db(rig.store, data, tmp_path)
    for i in range(5):      # the newest of the five is held out
        *_, hers, _ = talk(db, rng, 201 + i, AT - (20 - i) * 86400, 55 if i == 4 else 30)
        db.flag(hers[3])
    his, hers, drafts = talk(db, rng, 301, AT + 3600, 210, zork=True)
    more = talk(db, rng, 302, AT + 86400, 110, kind="reply_human", zork=True)
    db.flag(hers[3])
    for i in range(100):
        if i < 50:
            rig.pair("negative", his[i + 1], drafts[i + 60])
        rig.pair("positive", his[i], more[0][i])    # the first two open their talks: no line before either
    rig.pair("test", his[1], hers[0])
    blind_set(rig, "s1", 1.0, [("him", his[1], "sure item1"), ("bot", hers[0], "ok item2")])
    python = pickclient.python(rig.root)
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")
    shutil.copyfile(PICKER / "pyproject.toml", rig.root / "picker" / "pyproject.toml")
    made = standin("setup", tmp_path / "train")
    assert made.returncode == 0, made.stderr
    return rig


def test_from_the_talk_to_the_installed_picker(world, ollama, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(pickerrun, "_ask", ask)
    folder, train = world.root / "picker-data", tmp_path / "train"
    dataset, run = folder / "datasets" / "d1", folder / "models" / "picker-1"

    def mind(*args):
        code, said = picker(world, *args), capsys.readouterr()
        assert code == 0, said.out + said.err
        return said.out

    def phase(p):
        """Its last event, after everything it printed was taken as a run takes it."""
        if p.cmd[2] == "leeroy_mind":
            assert p.cmd[3:5] == ("turing", "picker") and p.cmd[-2:] == ("--data-dir", str(world.data))
            out = mind(*p.cmd[5:-2])
        else:
            got = standin(*p.cmd[3:], env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            assert got.returncode == 0, (p.name, got.stdout[-300:], got.stderr[-2000:])
            out = got.stdout
        *_, last = [parse_event(x) for x in out.encode().splitlines()]
        assert last["type"] == "done", p.name
        return last

    def plan(run):
        mind("prepare", "--dataset", dataset, "--run", run, "--train-root", train)
        return gpuplan.load(world.data / ledger.PLANS / f"{run}.toml").phases

    # the export, its bench prompts and its preset
    mind("export", "--out", dataset, "--cut", CUT, "--bank-version", "v1")
    phases = plan("picker-1")
    assert [p.name for p in phases] == ["bench", "public-replies", "train", "export", "gate"]
    bench, replies, *rest = phases
    assert phase(bench)["metrics"]["passed"] == 1
    wanted = json.loads(json.dumps({"think": LIVE_PRESET.think, "options": dict(LIVE_PRESET.options)}))
    assert all(r["options"] == {**OPTIONS, **{k: v for k, v in r["options"].items() if k == "seed"}} and
               r["think"] == wanted["think"] for r in ollama.asked)
    asked, ollama.asked[:] = len(ollama.asked), []
    assert asked == 1 + 4 * 110

    # the replies, which another run's `prepare` finds
    phase(replies)
    assert len(ollama.asked) == 460 and all({k: r[k] for k in wanted} == wanted for r in ollama.asked)
    assert [p.name for p in plan("picker-2")] == ["bench", "train", "export", "gate"]

    # the training rows, the scores, the gate
    trained, scored, gated = map(phase, rest)
    for done in (trained, scored, gated):
        files = {p.name: p for p in run.rglob("*") if p.is_file()} | {"manifest.json": dataset / "manifest.json"}
        assert done["outputs"].items() >= {
            n: pickclient.digest(files[n]) for n in done["outputs"] if n != "version.json"}.items()
    rows = {name: lines(run / f"{name}.jsonl") for name in ("train", "holdouts", "judged")}
    assert {r["source"] for r in rows["train"]} == {"slot", "draft", "flag", "public"}
    metrics, counts = gated["metrics"], lines(run / "baseline.scores.jsonl")[0]["rows"]
    assert {f"scored_{k}": n for k, n in counts.items()}.items() <= scored["metrics"].items()
    assert counts["public"] == 230 and counts["j1"] == 151 and counts["j2"] == 2
    assert counts["local"] == len(rows["holdouts"]) - 230
    assert {k: metrics[f"onnx_{k}"] for k in ("pair_auc", "public_auc", "j1_negative", "length_matched_auc")} == \
        dict.fromkeys(("pair_auc", "public_auc", "j1_negative", "length_matched_auc"), 1.0)
    assert (metrics["onnx_j1_positive"], metrics["onnx_explicit_shift"]) == (0.5, 0)
    # a tie in 110 pairs: a talk's first draft is beside his opening line, which answers nothing either
    assert metrics["onnx_owner_gap"] == pytest.approx(-0.5 / 110)
    assert (metrics["decision_onnx"], metrics["onnx_not_passed"]) == (1, 0)

    # the install, and the picker the mind then asks: it gives the judged pairs the scores the gate read
    mind("install", "--gate", run / "gate.json")
    current = pickclient.installed(world.root)
    about = json.loads((run / "trained" / "version.json").read_text(encoding="utf-8"))
    assert (current["kind"], current["version"], current["path"]) == ("onnx", about["version"], str(run / "onnx"))
    monkeypatch.setattr(pickclient, "command", lambda root, model: [
        sys.executable, "-B", str(STANDIN), "serve", "--model", str(model)])
    reader = pickerpanel.Reader(world.store.conn, human=1, cut=AT, data_dir=world.data)
    judged = pickerrun.read_judged(reader)
    assert pickerrun.load_judged(run / "judged.jsonl") == judged and len(judged.pairs) == 151
    pairs = {head["id"]: pickerpanel.compared(his, other) for head, his, other in judged.pairs}
    got = pickerpanel.scores(pickclient.make_scorer(world.root, timeout_s=20.0),
                             [some for asked in pairs.values() for some in asked], lambda: None)
    assert got is not None and sum(len(asked) == 1 for asked in pairs.values()) == 1
    assert {ident: tuple(s for some in asked for s in got[some]) for ident, asked in pairs.items()} == {
        ident: pair for ident, (_, pair) in pickergate.read_scores(run / "scores.jsonl").controls.items()}
