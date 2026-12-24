"""The picker at work, on the CPU: a score for each draft of a reply, higher for more human.

`Encoder` turns a context and the replies to it into the model's ids, for the trainer and for the server alike.
It reads the tokenizer.json the trainer wrote, so serving needs `tokenizers` only. `Scorer` runs the
exported model, and `score_file` writes what gate P0 reads (the mind's turing/pickergate.py)."""
import hashlib
import itertools
import json
import math
import time
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .files import Refused, jsonl, read_jsonl, sha256, write_new
from .text import MASK

MODEL, TOKENIZER, VERSION = "model.int8.onnx", "tokenizer.json", "version.json"
MAX_LEN = 192
CONTEXT_MIN = 16    # tokens of the newest line that stay, however long the reply is
LATENCY_RUNS = 300
DRAFTS = 3
WORKERS = 6         # lines scored at once when nothing is timed
WARM_UP = (("anyone around tonight",), "guild", "yeah just got on")     # invented
_SPECIAL = 3        # [CLS] ... [SEP] ... [SEP]

Line = tuple[Sequence[str], str, str]   # context, channel tag, reply
Asked = tuple[Sequence[str], str, Sequence[str]]    # context, channel tag, the replies that are compared
Spans = Callable[[str], Sequence[tuple[int, int]]]      # where each token of a text begins and ends in it


def first_text(context: Sequence[str], channel: str) -> str:
    return f"[{channel}] " + " | ".join(context)


def digest(folder: Path) -> str:
    """The mind's pickclient.digest of a folder: the sha256 of the listing of its files."""
    files = sorted((p.relative_to(folder).as_posix(), p) for p in Path(folder).rglob("*") if p.is_file())
    return hashlib.sha256("".join(f"{sha256(p)}  {name}\n" for name, p in files).encode()).hexdigest()


def _shorter(text: str, spans: Spans, over: Callable[[str], int], *, front: bool) -> str:
    """`text` without the tokens it has `over`, at its front or at its end, and without the rest of a mask that
    would be cut in two. What is left is counted again: a piece of a word may be more tokens than it was."""
    at, drop = spans(text), over(text)
    if drop <= 0:
        return text
    while drop < len(at):
        edge = at[drop][0] if front else at[-drop - 1][1]
        for mask in MASK.finditer(text):
            if mask.start() < edge < mask.end():
                edge = mask.end() if front else mask.start()
        left = text[edge:].lstrip() if front else text[:edge].rstrip()
        more = over(left)
        if more <= 0:
            return left
        drop += more
    return ""


def fit(context: Sequence[str], channel: str, replies: Sequence[str], spans: Spans,
        max_len: int = MAX_LEN) -> tuple[str, list[str]]:
    """(first_text, replies), each reply with that text in `max_len` tokens. The text is one for all, so that
    replies are compared on the same lines: the longest says how much of it there is room for. The newest line
    is the one that is answered, so whole lines go first, the oldest before the others; a newest line that is too
    long alone is cut at its front. Only a reply that would leave less than CONTEXT_MIN tokens of that line is
    cut, at its end."""
    def count(text: str) -> int:
        return len(spans(text))
    lines, room = list(context), max_len - _SPECIAL
    least = min(count(first_text(lines[-1:], channel)), count(first_text((), channel)) + CONTEXT_MIN)
    replies = [_shorter(r, spans, lambda text: count(text) + least - room, front=False) for r in replies]
    room -= max(map(count, replies), default=0)
    while len(lines) > 1 and count(first_text(lines, channel)) > room:
        del lines[0]
    if len(lines) == 1:
        lines = [_shorter(lines[0], spans, lambda text: count(first_text([text], channel)) - room, front=True)]
    return first_text(lines, channel), replies


def compared(row: dict) -> list[tuple[Asked, list[str]]]:
    """What is asked for a pair, each time with the sides its replies are: once for both when they answer the
    same lines, as drafts do."""
    sides = [side for side in ("human", "bot") if side in row]
    at = [(row[side]["context"], row[side]["channel"]) for side in sides]
    if len(sides) == 2 and at[0] == at[1]:
        return [((*at[0], [row[side]["text"] for side in sides]), sides)]
    return [((*where, [row[side]["text"]]), [side]) for where, side in zip(at, sides)]


class Encoder:
    """The ids of (first_text, reply), as a tokenizer of transformers gives them for a pair, after `fit` when
    those of one of the replies are too many."""

    def __init__(self, path: Path, max_len: int = MAX_LEN):
        from tokenizers import Tokenizer
        self._tokenizer, self._max_len = Tokenizer.from_file(str(path)), max_len
        self._tokenizer.no_truncation()

    def _spans(self, text: str) -> list[tuple[int, int]]:
        return self._tokenizer.encode(text, add_special_tokens=False).offsets

    def fit(self, context: Sequence[str], channel: str, replies: Sequence[str]) -> tuple[str, list[str]]:
        return fit(context, channel, replies, self._spans, self._max_len)

    def encode(self, asked: Sequence[Asked]) -> tuple[list[list[list[int]]], int]:
        """The ids of every reply of each, and how many replies are read with less than was given."""
        whole = [[(first_text(context, channel), r) for r in replies] for context, channel, replies in asked]
        ids, out, cut = iter(self._tokenizer.encode_batch(list(itertools.chain(*whole)))), [], 0
        for one, pairs in zip(asked, whole):
            got = [e.ids for e in itertools.islice(ids, len(pairs))]
            if any(len(i) > self._max_len for i in got):
                first, replies = self.fit(*one)
                cut += sum((first, r) != pair for r, pair in zip(replies, pairs))
                got = [e.ids for e in self._tokenizer.encode_batch([(first, r) for r in replies])]
            out.append(got)
        return out, cut

    def __call__(self, lines: Sequence[Line]) -> list[list[int]]:
        """The ids of each line, read on its own."""
        return [ids for [ids] in self.encode([(context, channel, [reply]) for context, channel, reply in lines])[0]]


class Scorer:
    """An exported model's folder, loaded. `sha256` is the folder's digest, as the mind's gate and
    current.json have it."""

    def __init__(self, model: Path, *, threads: int = 2):
        self.folder = Path(model).resolve()
        about = json.loads((self.folder / VERSION).read_text(encoding="utf-8"))
        if about.get("sha256") != sha256(self.folder / MODEL):
            raise Refused("model_changed")
        import numpy
        import onnxruntime
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        options.log_severity_level = 3
        # a waiting thread would else keep its core busy between two requests, beside the game
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self._session = onnxruntime.InferenceSession(str(self.folder / MODEL), options, providers=["CPUExecutionProvider"])
        self._encoder, self._np = Encoder(self.folder / TOKENIZER, about["max_len"]), numpy
        self.version, self.sha256 = about["version"], digest(self.folder)

    def score(self, context: Sequence[str], channel: str, drafts: Sequence[str]) -> list[float]:
        """Read after the same lines, but each in a batch of its own: the int8 model takes the range of its
        numbers from the whole batch, so one draft's score would depend on the others and on the padding."""
        [every], out = self._encoder.encode([(context, channel, drafts)])[0], []
        for ids in every:
            row = self._np.array([ids], dtype=self._np.int64)
            [got] = self._session.run(None, {"input_ids": row, "attention_mask": self._np.ones_like(row)})
            out.append(float(got[0]))
        return out


def percentile(took: Sequence[float], share: float) -> float:
    return sorted(took)[math.ceil(share * len(took)) - 1]


def latency(score: Callable[[Sequence[str], str, Sequence[str]], object], lines: Sequence[dict]) -> dict | None:
    """What it takes to score three drafts, LATENCY_RUNS times over the contexts of `lines`."""
    if not lines:
        return None
    took, texts = [], itertools.cycle(s["text"] for s in lines)
    score(*WARM_UP[:2], [WARM_UP[2]] * DRAFTS)
    for side in itertools.islice(itertools.cycle(lines), LATENCY_RUNS):
        drafts = list(itertools.islice(texts, DRAFTS))
        began = time.perf_counter()
        score(side["context"], side["channel"], drafts)
        took.append((time.perf_counter() - began) * 1000)
    return {"p50_ms": round(percentile(took, 0.50), 4), "p99_ms": round(percentile(took, 0.99), 4), "drafts": DRAFTS,
            "runs": len(took)}


def _source(row: dict) -> str:
    return row["source"] if row["source"] in ("public", "j1", "j2") else "local"


def score_file(model: Path, rows: Path, out: Path, *, threads: int = 2, judged: Path | None = None,
               manifest: Path | None = None, emit: Callable[[dict], object] = lambda event: None) -> Path:
    """The scores of `rows`, the holdouts.jsonl written with the model's training set, and of `judged`, the
    judges' own lines the mind wrote for it, in the new file `out`, in the format of the mind's
    pickergate.py. `manifest` is that of the dataset (default: beside `rows`). Scores of the same model and
    the same lines that are there already are kept."""
    model, manifest = Path(model).resolve(), Path(manifest or Path(rows).with_name("manifest.json"))
    about = json.loads((model / VERSION).read_text(encoding="utf-8"))
    dataset, public = sha256(manifest), sha256(rows)
    if about["trained_on"] != dataset:
        raise Refused("trained_on_another_dataset")
    if about["public"] != public:
        raise Refused("holdouts_of_another_model")
    held = read_jsonl(rows)
    if any(r["split"] == "train" for r in held):
        raise Refused("not_holdouts")
    lines = held + (read_jsonl(judged) if judged else [])
    count = Counter(map(_source, lines))
    scorer = Scorer(model, threads=threads)
    head = {"scores": 1, "kind": "onnx", "version": scorer.version, "model": str(model), "sha256": scorer.sha256,
            "dataset": dataset, "trained_on": about["trained_on"], "public": public,
            "rows": {k: count[k] for k in ("local", "public", "j1", "j2")}}
    if Path(out).exists():
        was, *scored = read_jsonl(out)
        if {k: v for k, v in was.items() if k != "latency"} != head or [r["id"] for r in scored] != [r["id"] for r in lines]:
            raise Refused("output_exists", Path(out).name)
        return Path(out)
    asked = [(i, one, sides) for i, r in enumerate(lines) for one, sides in compared(r)]
    scored = [{"id": r["id"], "source": r["source"], **{k: r[k] for k in ("split", "kind") if k in r}} for r in lines]
    with ThreadPoolExecutor(WORKERS) as pool:
        for n, ((i, _, sides), got) in enumerate(zip(asked, pool.map(lambda a: scorer.score(*a[1]), asked)), 1):
            scored[i].update({f"s_{side}": s for side, s in zip(sides, got, strict=True)})
            if n % 500 == 0 or n == len(asked):
                emit({"type": "step", "step": n, "of": len(asked)})
    took = latency(scorer.score, [r["bot"] for r in held if _source(r) == "local"] or [r["bot"] for r in held])
    if took:
        head["latency"] = took
        emit({"type": "eval", "p50_ms": took["p50_ms"], "p99_ms": took["p99_ms"]})
    emit({"type": "eval", **{f"scored_{k}": n for k, n in head["rows"].items()}})
    write_new({Path(out): jsonl([head, *scored])})
    return Path(out)
