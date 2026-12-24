"""Gate P0: whether a picker may be installed, and which one. `run` reads a dataset (pickerdata.py)
and one scores file per candidate and writes the gate file; `install` points
picker-data/current.json at the model that gate let through.

**Scores file**: JSON lines, written by whatever ran the model (`turing picker baseline`; the
picker process for an ONNX model). The first is the header:

    {"scores": 1, "kind": "baseline"|"onnx", "version": V, "model": <the model file's path>,
     "sha256": <of that file>, "dataset": <sha256 of the dataset's manifest.json>,
     "latency": {"p50_ms", "p99_ms", "drafts": 3, "runs"}}

then one row per pair, {"id", "source", "s_human", "s_bot"}, a higher score meaning more human:

- a pair of the dataset, by its PairRow id. `source` may be left out: what the pair is, its split
  included, is read from the dataset only;
- "public": a real person's reply against the live model's in the same context, with "split". Only
  "holdout_speakers", people no picker was trained on, are counted;
- "j1": the night judge's controls said after the cut, with "kind": "negative" (his line, s_human,
  against a raw draft) or "positive" (his line against another of his, the designated one, s_bot);
- "j2": one line of the blind set, with s_human or s_bot alone.

A check whose rows are missing, or not all scored with a finite number, has no value and passed
None, and a blocking one then counts as not passed: nothing is installed on missing data. Only
flags_auc may be None without blocking, under FLAGS_MIN flags.

**explicit_shift** (the picker is never a content filter). The export has one raw draft per turn, so
three drafts of one turn, as best-of-n compares them, are not in it. The stand-in: a conversation's
held-out drafts in threes, by time, and the share of explicit ones among the picked against the share
among all. It is measured only when a picker that always avoided explicit drafts would fail it, and
on EXPLICIT_MIN explicit drafts or more."""
import hashlib
import json
import math
import os
from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import StatisticsError, correlation
from typing import Iterable, Literal, Sequence

from .pairs import MIN_SCORED
from .pickerdata import PairRow, Side

AUC_PAIR = 0.85
AUC_PUBLIC = 0.85
GAP_MAX = 0.07
AUC_FLAGS = 0.70
FLAGS_MIN = 30
NEG_CAUGHT = 0.70
POS_BAND = (0.40, 0.60)
J2_TARGET = 0.85
BASELINE_MARGIN = 0.05
EXPLICIT_BAND = 0.05
EXPLICIT_MIN = 50
LENGTH_MATCHED_AUC = 0.80
LATENCY_P99_MS = 150.0
DRAFTS = 3
BLOCKING = ("pair_auc", "public_auc", "owner_gap", "j1_negative", "j1_positive", "explicit_shift",
            "length_matched_auc", "cpu_p99_ms")
CURRENT = Path("picker-data") / "current.json"
_SLACK = 1e-9

Pair = tuple[float, float]


class Refused(ValueError):
    """A fixed reason, printed as it is; nothing was written."""


@dataclass(frozen=True)
class Check:
    name: str
    value: float | None
    bar: str
    passed: bool | None    # None: not measured, or reported only
    blocking: bool


@contextmanager
def reading(what: str):
    """Refused, naming only `what`, for a file that is gone or not what it should be."""
    try:
        yield
    except Refused:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise Refused(f"{what} is missing or unreadable") from None


def sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read_jsonl(path: Path) -> list:
    with open(path, encoding="utf-8") as f:  # not str.splitlines, which cuts at U+2028 too
        return [json.loads(line) for line in f]


def write_json(path: Path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, indent=1, allow_nan=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# -- the files -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Dataset:
    path: Path
    version: str
    cut: float
    sha256: str              # of its manifest, which holds the digests of its files
    rows: tuple[PairRow, ...]


def read_dataset(path: Path) -> Dataset:
    """An export, refused when a file is not the one its manifest names."""
    path = Path(path).resolve()
    with reading("the dataset"):
        raw = (path / "manifest.json").read_bytes()
        manifest = json.loads(raw)
        if any(sha256(path / name) != digest for name, digest in manifest["files"].items()):
            raise Refused("the dataset's files are not those its manifest names")
        rows = read_jsonl(path / "pairs_local.jsonl")
        side = lambda d: Side(**{**d, "context": tuple(d["context"])})
        return Dataset(path, str(manifest["version"]), float(manifest["cut"]), hashlib.sha256(raw).hexdigest(),
                       tuple(PairRow(**{**r, "human": side(r["human"]), "bot": side(r["bot"])}) for r in rows))


@dataclass(frozen=True)
class Scores:
    path: Path
    head: dict
    local: dict[str, Pair | None]     # by PairRow id; None: a score is missing or not finite
    public: list[Pair | None]
    controls: list[tuple[str, Pair | None]]
    blind: tuple[list[float | None], list[float | None]]


def _number(x) -> float | None:
    return float(x) if type(x) in (int, float) and math.isfinite(x) else None


def read_scores(path: Path) -> Scores:
    path = Path(path).resolve()
    with reading("the scores file"):
        head, *rows = read_jsonl(path)
        if head["scores"] != 1 or head["kind"] not in ("onnx", "baseline") or not all(
                isinstance(head[k], str) for k in ("version", "model", "sha256", "dataset")) or not isinstance(
                head.get("latency", {}), dict):
            raise ValueError
        out, seen = Scores(path, head, {}, [], [], ([], [])), set()
        for r in rows:
            human, bot = _number(r.get("s_human")), _number(r.get("s_bot"))
            pair = None if human is None or bot is None else (human, bot)
            if r["id"] in seen:
                raise Refused("the scores file scores a row twice")
            seen.add(r["id"])
            match r.get("source"):
                case None | "slot" | "draft" | "flag":
                    out.local[r["id"]] = pair
                case "public":
                    if r.get("split") == "holdout_speakers":
                        out.public.append(pair)
                case "j1":
                    out.controls.append((r["kind"], pair))
                case "j2":
                    side = "s_human" if "s_human" in r else "s_bot"
                    out.blind[side == "s_bot"].append(_number(r[side]))
                case _:
                    raise Refused("the scores file has a row of an unknown source")
        return out


# -- the measures --------------------------------------------------------------------------------

def auc(pos: Sequence[float], neg: Sequence[float]) -> float:
    """The share of (pos, neg) couples in which pos scores higher, a tie counting half."""
    if not pos or not neg:
        raise ValueError("an AUC needs both sides")
    low = sorted(neg)
    return sum(bisect_left(low, p) + bisect_right(low, p) for p in pos) / (2 * len(pos) * len(neg))


def pair_auc(scored: Sequence[Pair]) -> float:
    """The share of pairs whose first score is the higher one, a tie counting half."""
    if not scored:
        raise ValueError("a pair AUC needs a pair")
    return sum((a > b) + 0.5 * (a == b) for a, b in scored) / len(scored)


def _whole(scored: Sequence[Pair | None]) -> float | None:
    """`pair_auc`, or None when there is no pair or one of them has no score."""
    return pair_auc(scored) if scored and None not in scored else None


def j1_reading(controls: Iterable[tuple[str, Pair | None]]) -> dict:
    """The night judge's pairs as (kind, scores): how often his line is ahead of hers ("test") and of
    a raw draft, and how often the designated line of two of his is ahead."""
    by: dict[str, list] = defaultdict(list)
    for kind, pair in controls:
        by[kind].append(pair if kind != "positive" or pair is None else pair[::-1])
    return {name: value for kind, rate, n in (("test", "pair_auc", "pair_n"), ("negative", "neg_caught", "neg_n"),
                                              ("positive", "pos_rate", "pos_n"))
            for name, value in ((rate, _whole(by[kind])), (n, len(by[kind])))}


def j2_reading(blind: tuple[Sequence[float | None], Sequence[float | None]]) -> dict | None:
    his, hers = blind
    if not his or not hers or None in his or None in hers:
        return None
    return {"auc": auc(his, hers), "n": len(his) + len(hers)}


def explicit_shift(rows: Sequence[PairRow], local: dict[str, Pair | None]) -> tuple[float | None, int]:
    """(picked minus all, the sets), None when it was not measured (the module docstring)."""
    talks: dict[tuple, list[PairRow]] = defaultdict(list)
    for r in sorted((r for r in rows if r.source == "draft" and r.split != "train"), key=lambda r: (r.bot.ts, r.id)):
        talks[r.bot.conv, r.bot.channel].append(r)
    sets = [t[i:i + DRAFTS] for t in talks.values() for i in range(0, len(t) - DRAFTS + 1, DRAFTS)]
    if any(local.get(r.id) is None for s in sets for r in s):
        return None, len(sets)
    marked = picked = avoidable = 0.0
    for s in sets:
        explicit = sum(r.bot.explicit for r in s)
        best = max(local[r.id][1] for r in s)
        top = [r.bot.explicit for r in s if local[r.id][1] == best]
        marked += explicit
        picked += sum(top) / len(top)
        avoidable += explicit / DRAFTS if explicit < DRAFTS else 0.0
    if marked < EXPLICIT_MIN or avoidable / len(sets) <= EXPLICIT_BAND + _SLACK:
        return None, len(sets)
    return (picked - marked / DRAFTS) / len(sets), len(sets)


def _length_preference(rows: Sequence[PairRow], local: dict[str, Pair | None]) -> float | None:
    """The rank correlation of score and word count over the members' lines."""
    got = [(local[r.id][1], r.bot.words) for r in rows if local.get(r.id)]
    try:
        return correlation(*zip(*got), method="ranked")
    except (StatisticsError, TypeError):  # too few lines, or all alike
        return None


def _measure(data: Dataset, sc: Scores, *, j1: dict | None, j2: dict | None,
             latency: dict | None) -> list[tuple[Check, int]]:
    """Every check with the size of the sample it was measured on."""
    if sc.head["dataset"] != data.sha256:
        raise Refused("these scores are of another dataset")
    if not sc.local.keys() <= {r.id for r in data.rows}:
        raise Refused("the scores file has a pair that is not in the dataset")
    out: list[tuple[Check, int]] = []

    def check(name, value, n, bar, ok=None, *, blocking=True):
        out.append((Check(name, value, bar, None if value is None or ok is None else ok(value), blocking), n))
        return value

    def pairs(rows):
        scored = [sc.local.get(r.id) for r in rows]
        return _whole(scored), len(scored)

    def least(bar):
        return lambda v: v + _SLACK >= bar

    def gap(value):
        return None if value is None or public is None else value - public
    late = [r for r in data.rows if r.source == "slot" and r.split == "after_cut"]
    his = [r for r in data.rows if r.source != "flag" and r.split == "holdout_time"]
    flags = [r for r in data.rows if r.source == "flag" and r.split == "holdout_flags"]
    j1, latency = j1 or {}, latency or {}
    enough = lambda rate, n: _number(j1.get(rate)) if (j1.get(n) or 0) >= MIN_SCORED else None
    most = f"<= {GAP_MAX:.2f} above public_auc"

    pair = check("pair_auc", *pairs(late), f">= {AUC_PAIR:.2f}", least(AUC_PAIR))
    public = check("public_auc", _whole(sc.public), len(sc.public), f">= {AUC_PUBLIC:.2f}", least(AUC_PUBLIC))
    held, n = pairs(his)
    check("owner_gap", gap(held), n, most, lambda v: v <= GAP_MAX + _SLACK)
    check("j1_negative", enough("neg_caught", "neg_n"), j1.get("neg_n") or 0, f">= {NEG_CAUGHT:.2f}", least(NEG_CAUGHT))
    check("j1_positive", enough("pos_rate", "pos_n"), j1.get("pos_n") or 0, f"{POS_BAND[0]:.2f}-{POS_BAND[1]:.2f}",
          lambda v: POS_BAND[0] - _SLACK <= v <= POS_BAND[1] + _SLACK)
    check("explicit_shift", *explicit_shift(data.rows, sc.local),
          f"within {EXPLICIT_BAND:.2f} either way, on {EXPLICIT_MIN} explicit drafts or more",
          lambda v: abs(v) <= EXPLICIT_BAND + _SLACK)
    check("length_matched_auc", *pairs([r for r in late if abs(r.human.words - r.bot.words) <= 1]),
          f">= {LENGTH_MATCHED_AUC:.2f}", least(LENGTH_MATCHED_AUC))
    check("cpu_p99_ms", _number(latency.get("p99_ms")) if latency.get("drafts") == DRAFTS else None,
          latency.get("runs") or 0, f"<= {LATENCY_P99_MS:.0f} for {DRAFTS} drafts",
          lambda v: v <= LATENCY_P99_MS + _SLACK)
    check("flags_auc", *pairs(flags), f">= {AUC_FLAGS:.2f} from {FLAGS_MIN} flags",
          least(AUC_FLAGS) if len(flags) >= FLAGS_MIN else None, blocking=len(flags) >= FLAGS_MIN)

    def info(name, value, n, bar="reported only", ok=None):
        check(name, value, n, bar, ok, blocking=False)
    marked = lambda r: r.human.explicit or r.bot.explicit
    info("pair_auc_uncrossed", *pairs([r for r in late if not r.context_crosses_cut]))
    info("owner_gap_late", gap(pair), len(late))
    info("pair_auc_explicit", *pairs([r for r in late if marked(r)]))
    info("pair_auc_plain", *pairs([r for r in late if not marked(r)]))
    j2 = j2 or {}
    info("j2_auc", _number(j2.get("auc")), j2.get("n") or 0, f"target >= {J2_TARGET:.2f}, reported only (the strong "
         "judge 93%, AUC 0.98; mid 68%, small 63%)", least(J2_TARGET))
    info("length_preference", _length_preference(late, sc.local), len(late))
    return out


def evaluate(scores: Path, dataset: Path, *, j1: dict | None, j2: dict | None,
             latency: dict | None) -> list[Check]:
    """One candidate's checks. `j1` as `j1_reading` gives it, `j2` as `j2_reading`, `latency` as in
    the scores file's header; None where there is none."""
    return [c for c, _ in _measure(read_dataset(dataset), read_scores(scores), j1=j1, j2=j2, latency=latency)]


# -- the decision --------------------------------------------------------------------------------

def _passes(checks: Sequence[Check]) -> bool:
    by = {c.name: c for c in checks}
    return ("flags_auc" in by and all(n in by and by[n].blocking for n in BLOCKING)
            and all(c.passed is True for c in checks if c.blocking))


def margin(onnx: Sequence[Check], base: Sequence[Check]) -> Check:
    """How far the ONNX picker's mean of pair and public AUC is above the baseline's."""
    ours, theirs = ([c.value for c in side if c.name in ("pair_auc", "public_auc")] for side in (onnx, base))
    known = len(ours) == len(theirs) == 2 and None not in ours + theirs
    value = (sum(ours) - sum(theirs)) / 2 if known else None
    return Check("baseline_margin", value, f">= {BASELINE_MARGIN:.2f} above the baseline",
                 value + _SLACK >= BASELINE_MARGIN if known else None, True)


def decide(onnx: list[Check] | None, base: list[Check]) -> Literal["onnx", "baseline", "none"]:
    """The ONNX picker when it passes every blocking check and beats the baseline by the margin; the
    baseline when it passes its own and is not beaten; else none, also when an ONNX picker that is
    better by the margin fails another check."""
    if onnx is not None and margin(onnx, base).passed:
        return "onnx" if _passes(onnx) else "none"
    return "baseline" if _passes(base) else "none"


# -- the gate file and the install ---------------------------------------------------------------

def _candidate(data: Dataset, path: Path, kind: str) -> tuple[dict, list[tuple[Check, int]]]:
    sc = read_scores(path)
    if sc.head["kind"] != kind:
        raise Refused(f"a scores file of the wrong kind: {sc.head['kind']}, not {kind}")
    measured = _measure(data, sc, j1=j1_reading(sc.controls), j2=j2_reading(sc.blind), latency=sc.head.get("latency"))
    return {"version": sc.head["version"], "model": sc.head["model"], "sha256": sc.head["sha256"],
            "scores": str(sc.path), "scores_sha256": sha256(sc.path)}, measured


def _gate(dataset: Path, scores: Path | None, baseline_scores: Path) -> dict:
    data = read_dataset(dataset)
    base, base_checks = _candidate(data, baseline_scores, "baseline")
    onnx, onnx_checks = _candidate(data, scores, "onnx") if scores else (None, None)
    plain = lambda measured: [c for c, _ in measured]
    decision = decide(plain(onnx_checks) if onnx else None, plain(base_checks))
    if onnx:
        onnx_checks.append((margin(plain(onnx_checks), plain(base_checks)), 0))
    listed = lambda measured: [{**asdict(c), "n": n} for c, n in measured]
    return {"decision": decision,
            "dataset": {"path": str(data.path), "version": data.version, "sha256": data.sha256, "cut": data.cut},
            "onnx": {**onnx, "checks": listed(onnx_checks)} if onnx else None,
            "baseline": {**base, "checks": listed(base_checks)}}


def run(dataset: Path, scores: Path | None, baseline_scores: Path, out: Path) -> dict:
    """The gate over the candidates' scores files (`scores`: the ONNX picker's, None without one),
    written to the new file `out`."""
    if Path(out).exists():
        raise Refused("the gate file exists: every gate gets a file of its own")
    data = _gate(dataset, scores, baseline_scores)
    write_json(out, data)
    return data


def install(root: Path, gate_json: Path) -> Path:
    """Points <root>/picker-data/current.json at the model the gate let through and returns that file:
    {"kind", "version", "path", "sha256", "gate": {"path", "sha256", "cut"}}, sha256 being the model
    file's. The gate is run again over the files it names, and its file refused when the outcome is
    another: so the dataset, both scores files and the decision are the ones it measured, and the model
    file is the one that was scored."""
    path = Path(gate_json).resolve()
    with reading("the gate file"):
        raw = path.read_bytes()
        gate = json.loads(raw)
        kind, dataset = gate["decision"], Path(gate["dataset"]["path"])
        scores = {k: Path(gate[k]["scores"]) for k in ("onnx", "baseline") if gate[k] is not None}
        base = scores["baseline"]
    if _gate(dataset, scores.get("onnx"), base) != gate:
        raise Refused("the dataset, the scores or the gate file have changed since the gate ran")
    if kind == "none":
        raise Refused("the gate let no picker through")
    model = Path(gate[kind]["model"]).resolve()
    with reading("the model file"):
        if sha256(model) != gate[kind]["sha256"]:
            raise Refused("the model file is not the one that was scored")
    current = Path(root) / CURRENT
    write_json(current, {"kind": kind, "version": gate[kind]["version"], "path": str(model),
                         "sha256": gate[kind]["sha256"],
                         "gate": {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                                  "cut": gate["dataset"]["cut"]}})
    return current


def installed(root: Path) -> dict | None:
    """What `install` wrote below `root`, or None when nothing is installed."""
    path = Path(root) / CURRENT
    if not path.exists():
        return None
    with reading("picker-data/current.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["kind"] not in ("onnx", "baseline") or not all(
                isinstance(data[k], str) for k in ("version", "path", "sha256")):
            raise ValueError
        float(data["gate"]["cut"])
        return data
