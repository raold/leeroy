"""The picker's baseline, standard library only: a reply's character 2-4-grams and word 1-2-grams,
hashed, under a pairwise logistic loss, so the human line of a pair learns to score above the bot
line. An ONNX picker has to beat it (pickergate.py), and it ships when none does.

The grams of a reply have length 1 together, so a long reply does not score further from zero just
for its length. The channel tag cancels out inside a pair; the context is taken because every
scorer is called the same way, and is not used. A model is a JSON file of hashed weights: it holds
no words, but it is made from private lines and stays in picker-data/ like them."""
import hashlib
import json
import math
import os
import random
from array import array
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, Sequence

if TYPE_CHECKING:
    from .pickerdata import PairRow

BUCKETS = 1 << 18
FORMAT = "picker-baseline-1"


@dataclass(frozen=True)
class Baseline:
    weights: dict[int, float]
    version: str
    trained_on: str = ""


@lru_cache(maxsize=1 << 16)
def _bucket(gram: str) -> int:
    return int.from_bytes(hashlib.blake2b(gram.encode(), digest_size=8).digest(), "big") % BUCKETS


def features(context: Sequence[str], channel: str, reply: str) -> dict[int, float]:
    grams: Counter = Counter()
    if reply:
        text, words = f" {reply} ", reply.split()
        grams.update("c" + text[i:i + n] for n in (2, 3, 4) for i in range(len(text) - n + 1))
        grams.update("w" + w for w in words)
        grams.update(f"w{a} {b}" for a, b in zip(words, words[1:]))
    norm = math.sqrt(sum(c * c for c in grams.values()))
    out = {_bucket("t" + channel): 1.0}
    for gram, count in grams.items():
        k = _bucket(gram)
        out[k] = out.get(k, 0.0) + count / norm
    return out


def train(pairs: "Iterable[PairRow]", *, epochs: int = 5, lr: float = 0.1, l2: float = 1e-6,
          seed: str, trained_on: str = "") -> Baseline:
    """`trained_on`: the sha256 of the manifest of the dataset the pairs come from, kept in the model.
    ValueError at a pair of any split but `train`: a holdout, or a draft only the gate may read."""
    rows = []
    for p in pairs:
        if p.split != "train":
            raise ValueError(f"a pair of the split {p.split} among the training pairs")
        diff = features(p.human.context, p.human.channel, p.human.text)
        for k, v in features(p.bot.context, p.bot.channel, p.bot.text).items():
            diff[k] = diff.get(k, 0.0) - v
        keys = array("l", (k for k, v in diff.items() if v))
        rows.append((keys, array("d", (diff[k] for k in keys)), p.weight))
    rng, order = random.Random(seed), list(range(len(rows)))
    w: dict[int, float] = {}
    for _ in range(epochs):
        rng.shuffle(order)
        for at in order:
            keys, values, weight = rows[at]
            margin = sum(w.get(k, 0.0) * v for k, v in zip(keys, values))
            step = lr * weight / (1.0 + math.exp(min(margin, 700.0)))
            for k, v in zip(keys, values):
                w[k] = w.get(k, 0.0) * (1.0 - lr * l2) + step * v
    w = {k: w[k] for k in sorted(w)}
    return Baseline(w, "base-" + hashlib.blake2b(json.dumps(w).encode(), digest_size=6).hexdigest(), trained_on)


def score(model: Baseline, context: Sequence[str], channel: str, reply: str) -> float:
    return sum(model.weights.get(k, 0.0) * v for k, v in features(context, channel, reply).items())


def save(model: Baseline, path: Path) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"format": FORMAT, "version": model.version, "buckets": BUCKETS,
                               "trained_on": model.trained_on, "weights": model.weights}, allow_nan=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def load(path: Path) -> Baseline:
    """ValueError for anything `save` did not write."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("format") != FORMAT or data.get("buckets") != BUCKETS
            or not all(isinstance(data.get(k), str) for k in ("version", "trained_on"))
            or not isinstance(data.get("weights"), dict)):
        raise ValueError("not a picker baseline")
    weights = {int(k): v for k, v in data["weights"].items()}
    if not all(0 <= k < BUCKETS and type(v) is float and math.isfinite(v) for k, v in weights.items()):
        raise ValueError("a picker baseline with a bad weight")
    return Baseline(weights, data["version"], data["trained_on"])
