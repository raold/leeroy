"""The picker's own commands with an invented model, for a machine without torch, onnxruntime or a GPU:
`python standin.py <a command of leeroy_picker>`. The mind's test of the whole chain runs a GPU run's phases
with it (mind/tests/turing/test_picker_chain.py).

Only what computes with a model is replaced. Every file, event and answer is written and read by the code that
does it in a run. The invented model knows items ("item12"): a line that names one of the newest line before it
is an answer. Which side of a pair answers it learns from the rows it is trained on, so that a swapped side or a
context in another order shows in its scores. As the real one's, a score depends a little on how many replies are
asked for together.

`standin.py setup TRAIN_ROOT` writes the public contexts and an invented base model there."""
import hashlib
import json
import random
import re
import shutil
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leeroy_picker import __main__, fetch, onnx_export, public, score, train  # noqa: E402
from leeroy_picker.text import CHANNEL_TAGS  # noqa: E402

BASE = b"an invented base model"
CONTEXTS = 460      # half of them of people held out
FILLER = ("ok", "sure", "café", "again", "nice", "well", "later")


def answers(context, text: str) -> int:
    items = lambda line: set(re.findall(r"\bitem\d+\b", line))
    return len(items(text) & items(context[-1] if context else ""))


class Scorer:
    """In the place of score.Scorer."""

    def __init__(self, model, *, threads=2):
        folder = Path(model).resolve()
        about = json.loads((folder / score.VERSION).read_text(encoding="utf-8"))
        assert about["sha256"] == score.sha256(folder / score.MODEL)
        self.version, self.sha256 = about["version"], score.digest(folder)
        self._learned = json.loads((folder / score.MODEL).read_bytes())

    def score(self, context, channel, drafts):
        assert channel in CHANNEL_TAGS
        return [self._learned * answers(context, d) + 0.001 * len(drafts) for d in drafts]


def learn(torch, cfg, key, base, rows, held, work, emit, device):
    """In the place of train._run: 1 when the human sides are the ones that answer, -1 when the others are."""
    ahead = 0.0
    for r in rows:
        for (context, _, replies), sides in score.compared(r):
            for side, text in zip(sides, replies):
                ahead += r["weight"] * answers(context, text) * (1 if side == "human" else -1)
    (work / score.TOKENIZER).write_text("{}", encoding="utf-8")

    def save(folder):
        Path(folder).mkdir()
        (Path(folder) / train.WEIGHTS).write_text(json.dumps((ahead > 0) - (ahead < 0)), encoding="utf-8")
    return SimpleNamespace(save_pretrained=save)


def setup(root: Path) -> None:
    rng, contexts = random.Random(7), []
    for i in range(CONTEXTS):
        contexts.append(public.Context(
            id=f"irc:{i}", corpus="irc", speaker=f"p{i}", lines=("anyone there, café?", f"stuck on item{i}"),
            human_reply=f"{rng.choice(FILLER)} item{i} {rng.choice(FILLER)}",
            split="holdout_speakers" if i % 2 else "train"))
    path = root / "picker" / "contexts.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(public.contexts_file(contexts))
    folder = fetch._model_folder(root / "models")
    folder.mkdir(parents=True)
    for name in fetch.MODEL_FILES:
        (folder / name).write_bytes(BASE)
    fetch.fetch_model(root / "models")      # finds every file there, so it asks nobody


def only_a_fake_ollama(connect=socket.socket.connect) -> None:
    """Nothing here reaches another machine, or the Ollama that may be running on this one."""
    def guarded(self, address):
        if address[0] != "127.0.0.1" or address[1] == 11434:
            raise SystemExit("a stand-in was sent to a real Ollama")
        return connect(self, address)
    socket.socket.connect = guarded


def replace() -> None:
    fetch.MODEL_FILES = dict.fromkeys(fetch.MODEL_FILES, hashlib.sha256(BASE).hexdigest())
    train._torch = lambda: SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: True), OutOfMemoryError=MemoryError)
    train._run = learn
    onnx_export._to_onnx = lambda model, path, opset: shutil.copyfile(model / train.WEIGHTS, path)
    onnx_export._to_int8 = shutil.copyfile
    onnx_export.Encoder = lambda path, max_len: list
    onnx_export.encoded_scores = lambda model, lines: [0.0] * len(lines)
    onnx_export._run = lambda path, ids: [0.0] * len(ids)
    score.Scorer = Scorer


if __name__ == "__main__":
    only_a_fake_ollama()
    replace()
    if sys.argv[1] == "setup":
        setup(Path(sys.argv[2]))
    else:
        sys.exit(__main__.main())
