"""Invented rows, datasets and scores files for the picker's baseline, gate and panel tests."""
import hashlib
import json
import random
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from leeroy_mind.talk import pickclient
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


J1 = {"neg_caught": 0.80, "neg_n": 50, "pos_rate": 0.50, "pos_n": 100}
LATENCY = {"p50_ms": 1.0, "p99_ms": 2.0, "drafts": 3, "runs": 300}
PUBLIC = "ab" * 32       # the public pairs' file, as both candidates name it


def gate_rows(*, pair=0.88, length_matched=0.88, owner_auc=0.88, flags=0, flags_auc=0.80,
              explicit_all=0.25, explicit_picked=0.25, sets=400, early=None, crossing=None, together=False):
    """(rows, their scores by id). after_cut: 200 slot pairs, half of them length-matched (with
    `crossing`, 100 more whose context crosses the cut, that share of them won). `sets` sets of three
    drafts, the first `early` of them (default: all) in holdout_time and the others gate_only; one draft
    explicit in as many sets as give the share (`together`: whole sets explicit instead), the explicit
    one picked in as many as `explicit_picked` says."""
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
    early = sets if early is None else early
    ahead = iter(wins(3 * early, owner_auc))
    for i in range(3 * sets):
        nth, at = divmod(i, 3)
        explicit = i < marked if together else at == 0 and nth < marked
        # the explicit draft is first of its set: picked in the first sets, last in the others
        s_bot = {0: 5.0 if nth < round(sets * explicit_picked) else 1.0, 1: 3.0, 2: 2.0}[at]
        won = next(ahead, (0.0, 1.0))[0] == 1.0
        add(f"draft:b:{i}", side(f"c:4{i}", "sure"), side(f"b:{i}", "a draft", ts=CUT - 10000 + i, explicit=explicit),
            (s_bot + 1, s_bot) if won else (s_bot - 1, s_bot), source="draft",
            split="holdout_time" if nth < early else "gate_only")
    return rows, scores


def write_scores(path: Path, dataset: Path, scores, *, kind="baseline", version="v1", model="model.json",
                 sha256="0" * 64, public=wins(200, 0.87), public_sha=PUBLIC, extra=(), **head):
    """Rows of one source each, counted in the header as a scorer does; `head` overrides."""
    lines = [{"id": k, "s_human": h, "s_bot": b} for k, (h, b) in scores.items()]
    lines += [{"id": f"public:{i}", "source": "public", "split": "holdout_speakers", "s_human": h, "s_bot": b}
              for i, (h, b) in enumerate(public)]
    lines += extra
    count = Counter(r.get("source", "local") for r in lines)
    digest = sha(dataset / "manifest.json")
    return write_lines(path, [{
        "scores": 1, "kind": kind, "version": version, "model": str(model), "sha256": sha256, "dataset": digest,
        "trained_on": digest, "public": public_sha if count["public"] else None,
        "rows": {k: count[k] for k in ("local", "public", "j1", "j2")}, **head}, *lines])


def j1_rows(neg=0.80, pos=0.50, n=50):
    """The scores file's rows of the night judge's controls: his line against a draft (neg: the share
    caught, of n) and against another of his (pos: the share in which the designated one is ahead, of 2n)."""
    return ([{"id": f"j1:n:{i}", "source": "j1", "kind": "negative", "s_human": h, "s_bot": b}
             for i, (h, b) in enumerate(wins(n, neg))]
            + [{"id": f"j1:p:{i}", "source": "j1", "kind": "positive", "s_human": b, "s_bot": h}
               for i, (h, b) in enumerate(wins(2 * n, pos))])


# A picker process as the client sees one: argv is the folder, the version it says, then what it does wrong.
SERVE = '''
import json, os, sys, time
from pathlib import Path
folder, version, *how = sys.argv[1:]
how = how[0] if how else ""
def say(**kw):
    print(json.dumps(kw), flush=True)
with open(Path(folder).parent / "starts", "a") as f:
    f.write("|".join([str(os.getpid()), os.environ["CUDA_VISIBLE_DEVICES"]]) + "\\n")
if how == "no model":
    sys.exit(1)
if how == "noise":
    print("loading...", flush=True)
if how == "loads":
    time.sleep(60)
say(ready=True, version=version, sha256="")
for n, line in enumerate(sys.stdin):
    got = json.loads(line)
    if how == "dies" or how == "dies later" and n == 3:
        sys.exit(1)
    if how == "slow once" and n == 0:
        time.sleep(0.6)
    if how == "hangs":
        time.sleep(60)
    if how.startswith("takes "):
        time.sleep(float(how[6:]))
    scores = [("lol" in d) - ("honestly" in d) + 0.01 * len(got["context"]) for d in got["drafts"]]
    if how == "one short":
        scores = scores[1:]
    if how == "nan":
        scores[0] = float("nan")
    if how == "words":
        scores[0] = "0.5"
    if how == "refuses":
        say(id=got["id"], ok=False, error="bad_request")
    else:
        say(id=got["id"], ok=got["op"] == "score" and got["channel"] in ("whisper", "guild"), scores=scores, ms=1)
'''


def serve_command(folder: Path, version: str, how: str = "") -> list[str]:
    script = folder.parent / "serve.py"
    script.write_text(SERVE, encoding="utf-8")
    return [sys.executable, str(script), str(folder), version, how]


def onnx_model(folder: Path, says: "dict | str | None" = None) -> Path:
    """What an ONNX picker's folder holds, in invented bytes; `says`: its version.json, none without."""
    (folder / "tokenizer").mkdir(parents=True, exist_ok=True)
    (folder / "version.json").unlink(missing_ok=True)
    if says is not None:
        (folder / "version.json").write_text(says if isinstance(says, str) else json.dumps(says), encoding="utf-8")
    (folder / "model.int8.onnx").write_bytes(b"an onnx model")
    (folder / "tokenizer" / "tokenizer.json").write_bytes(b"its tokenizer")
    return folder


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

    def model(self, kind):
        return self.models / ("onnx" if kind == "onnx" else "baseline.json")

    def scores(self, kind, kw, **head):
        """`kw`: `public` and `neg`, the shares won there, and what gate_rows takes; `head`: write_scores'
        own, header fields among them, and `says`, what differs in the ONNX folder's version.json (or its
        whole text)."""
        model, kw, says = self.model(kind), dict(kw), head.pop("says", {})
        digest = sha(self.dataset / "manifest.json")
        if kind == "onnx":
            onnx_model(model, {"version": "onnx-1", "trained_on": digest, "public": head.get("public_sha", PUBLIC),
                               **says} if isinstance(says, dict) else says)
        else:
            pickerbase.save(pickerbase.train(planted_pairs(n=100), seed="s", trained_on=digest), model)
        public, neg = wins(200, kw.pop("public", 0.87)), kw.pop("neg", 0.80)
        head = {"kind": kind, "model": model, "version": f"{kind}-1", "sha256": pickclient.digest(model),
                "public": public, "extra": j1_rows(neg=neg), "latency": LATENCY, **head}
        return write_scores(self.root / f"{kind}.jsonl", self.dataset, gate_rows(**kw)[1], **head)

    def run(self):
        return pickergate.run(self.dataset, self.onnx, self.base, self.gate)

    @property
    def current(self):
        return self.root / "picker-data" / "current.json"


GOOD, BETTER = {"pair": 0.88}, {"pair": 0.96, "length_matched": 0.96, "public": 0.94, "owner_auc": 0.94}
