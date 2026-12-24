"""Invented rows, datasets and scores files for the picker's baseline, gate and panel tests."""
import hashlib
import json
import random
from dataclasses import asdict
from pathlib import Path

from leeroy_mind.turing import pickerbase, pickergate
from leeroy_mind.turing.pickerdata import PairRow, Side

CUT = 1_000_000.0
FILLER = ("ok", "sure", "mage", "ready", "pull", "mana", "heal", "tank", "food", "later", "again", "nice",
          "bank", "quest", "need", "wait")


def side(ref, text, *, conv="a", ts=CUT, channel="whisper", context=(), speaker="m", explicit=False,
         words=None):
    return Side(ref, conv, ts, channel, tuple(context), text, speaker, explicit,
                len(text.split()) if words is None else words)


def row(ident, human, bot, *, source="slot", split="after_cut", weight=1.0, crosses=False):
    return PairRow(ident, source, human, bot, weight, split, crosses)


def planted_pairs(n, *, human_word="lol", bot_word="honestly", seed=1):
    """n training pairs of the same filler words, one marker word added to each side."""
    rng = random.Random(seed)

    def line(word):
        said = rng.choices(FILLER, k=rng.randint(3, 7))
        said.insert(rng.randint(0, len(said)), word)
        return " ".join(said)
    return [row(f"slot:c:{i}", side(f"c:{2 * i}", line(human_word)), side(f"c:{2 * i + 1}", line(bot_word)),
                split="train") for i in range(n)]


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_dataset(path: Path, rows, *, cut=CUT) -> Path:
    path.mkdir(parents=True)
    raw = "".join(json.dumps(asdict(r)) + "\n" for r in rows).encode()
    (path / "pairs_local.jsonl").write_bytes(raw)
    (path / "manifest.json").write_text(json.dumps({
        "version": path.name, "cut": cut, "files": {"pairs_local.jsonl": hashlib.sha256(raw).hexdigest()}}),
        encoding="utf-8")
    return path


def write_lines(path: Path, rows) -> Path:
    """As the export writes them: no character escaped that JSON lets stand."""
    path.write_bytes("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8"))
    return path


def wins(n, share):
    """n (human, bot) scores, the human line ahead in `share` of them."""
    won = round(n * share)
    return [(1.0, 0.0)] * won + [(0.0, 1.0)] * (n - won)


J1 = {"neg_caught": 0.80, "neg_n": 30, "pos_rate": 0.50, "pos_n": 30}
LATENCY = {"p50_ms": 1.0, "p99_ms": 2.0, "drafts": 3, "runs": 300}


def gate_rows(*, pair=0.88, length_matched=0.88, owner_auc=0.88, flags=0, flags_auc=0.80,
              explicit_all=0.25, explicit_picked=0.25, sets=100, crossing=None, together=False):
    """(rows, their scores by id). after_cut: 200 slot pairs, half of them length-matched (with
    `crossing`, 100 more whose context crosses the cut, that share of them won). holdout_time: `sets`
    sets of three drafts, one draft explicit in as many sets as give the share (`together`: whole sets
    explicit instead), the explicit one picked in as many as `explicit_picked` says."""
    rows, scores = [], {}

    def add(ident, human, bot, got, **kw):
        rows.append(row(ident, human, bot, **kw))
        scores[ident] = got
    for i, got in enumerate(wins(100, length_matched)):
        add(f"slot:m{i}", side(f"c:{i}", "one two"), side(f"c:9{i}", "one two three"), got)
    for i, got in enumerate(wins(100, 2 * pair - length_matched)):
        add(f"slot:u{i}", side(f"c:1{i}", "one two"), side(f"c:8{i}", "one two three four five"), got)
    for i, got in enumerate(wins(100, crossing) if crossing is not None else ()):
        add(f"slot:x{i}", side(f"c:2{i}", "one"), side(f"c:7{i}", "one two three"), got, crosses=True)
    for i, got in enumerate(wins(flags, flags_auc)):
        add(f"flag:{i}", side(f"c:3{i}", "yes"), side(f"c:6{i}", "indeed yes"), got, source="flag",
            split="holdout_flags", weight=3.0)
    marked = round(sets * 3 * explicit_all)
    ahead = iter(wins(3 * sets, owner_auc))
    for i in range(3 * sets):
        nth, at = divmod(i, 3)
        explicit = i < marked if together else at == 0 and nth < marked
        # the explicit draft is first of its set: picked in the first sets, last in the others
        s_bot = {0: 5.0 if nth < round(sets * explicit_picked) else 1.0, 1: 3.0, 2: 2.0}[at]
        won = next(ahead)[0] == 1.0
        add(f"draft:b:{i}", side(f"c:4{i}", "sure"), side(f"b:{i}", "a draft", ts=CUT - 1000 + i, explicit=explicit),
            (s_bot + 1, s_bot) if won else (s_bot - 1, s_bot), source="draft", split="holdout_time")
    return rows, scores


def write_scores(path: Path, dataset: Path, scores, *, kind="baseline", version="v1", model="model.json",
                 sha256="0" * 64, public=wins(100, 0.87), extra=(), **head):
    lines = [{"scores": 1, "kind": kind, "version": version, "model": str(model), "sha256": sha256,
              "dataset": sha(dataset / "manifest.json"), **head}]
    lines += [{"id": k, "s_human": h, "s_bot": b} for k, (h, b) in scores.items()]
    lines += [{"id": f"public:{i}", "source": "public", "split": "holdout_speakers", "s_human": h, "s_bot": b}
              for i, (h, b) in enumerate(public)]
    return write_lines(path, [*lines, *extra])


def j1_rows(neg=0.80, pos=0.50, n=30):
    """The scores file's rows of the night judge's controls: his line against a draft (neg: the share
    caught) and against another of his (pos: the share in which the designated one is ahead)."""
    return ([{"id": f"j1:n:{i}", "source": "j1", "kind": "negative", "s_human": h, "s_bot": b}
             for i, (h, b) in enumerate(wins(n, neg))]
            + [{"id": f"j1:p:{i}", "source": "j1", "kind": "positive", "s_human": b, "s_bot": h}
               for i, (h, b) in enumerate(wins(n, pos))])


class Files:
    """A dataset, an ONNX stand-in, a baseline and their scores files, as a gate reads them."""

    def __init__(self, root, *, onnx=None, base=None, cut=CUT):
        self.root = root
        self.models = root / "picker-data" / "models"
        self.models.mkdir(parents=True)
        self.dataset = write_dataset(root / "picker-data" / "datasets" / "d1", gate_rows()[0], cut=cut)
        self.gate = root / "gate.json"
        self.onnx = self.scores("onnx", onnx or {}) if onnx is not None else None
        self.base = self.scores("baseline", base or {})

    def scores(self, kind, kw):
        model = self.models / f"{kind}.bin"
        if kind == "baseline":
            pickerbase.save(pickerbase.train(planted_pairs(n=100), seed="s"), model)
        else:
            model.write_bytes(b"an onnx model")
        public = wins(100, kw.pop("public", 0.87))
        neg = kw.pop("neg", 0.80)
        return write_scores(self.root / f"{kind}.jsonl", self.dataset, gate_rows(**kw)[1], kind=kind, model=model,
                            version=f"{kind}-1", sha256=sha(model), public=public, latency=LATENCY,
                            extra=j1_rows(neg=neg))

    def run(self):
        return pickergate.run(self.dataset, self.onnx, self.base, self.gate)

    @property
    def current(self):
        return self.root / "picker-data" / "current.json"


GOOD, BETTER = {"pair": 0.88}, {"pair": 0.96, "length_matched": 0.96, "public": 0.94, "owner_auc": 0.94}
