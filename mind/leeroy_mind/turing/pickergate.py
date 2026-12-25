"""Gate P0: whether a picker may be installed, and which one. `run` reads a dataset (pickerdata.py)
and one scores file per candidate and writes the gate file; `install` points
picker-data/current.json at the model that gate let through.

**Scores file**: JSON lines, written by whatever ran the model (`turing picker baseline`; the
picker process for an ONNX model). The first is the header:

    {"scores": 1, "kind": "baseline"|"onnx", "version": V,
     "model": <the baseline's file, or the folder of the ONNX model and its tokenizer>,
     "sha256": <pickclient.digest of that>,
     "dataset": <sha256 of the manifest.json of the dataset scored here>,
     "trained_on": <the same of the dataset it was trained on, copied from the model>,
     "public": <sha256 of the public pairs' file scored here, null without one>,
     "rows": {"local": N, "public": N, "j1": N, "j2": N},
     "latency": {"p50_ms", "p99_ms", "drafts": 3, "runs"}}

then one row per pair, {"id", "source", "s_human", "s_bot"}, a higher score meaning more human:

- a pair of the dataset ("local" in the count), by its PairRow id. `source` may be left out: what
  the pair is, its split included, is read from the dataset only;
- "public": a real person's reply against the live model's in the same context, with "split". Only
  "holdout_speakers", people no picker was trained on, are counted;
- "j1": the night judge's controls said after the cut, with "kind": "negative" (his line, s_human,
  against a raw draft) or "positive" (his line against another of his, the designated one, s_bot);
- "j2": one line of the blind set, with s_human or s_bot alone.

**version.json**, in the folder of an ONNX model, is written when it is trained, before anything is
scored, and must say what the header says:

    {"version": V,
     "trained_on": <sha256 of the manifest.json of the dataset its local pairs came from>,
     "public": <sha256 of the public pairs' file (the held-out speakers) written with the public pairs it
                was trained on, so that both are of one split of the speakers>}

It may hold more. The baseline's file holds its own `trained_on`; it learns from no public pair.

Refused, not measured: scores of another dataset, a model trained on another one (it may have seen
this one's holdouts), rows that are not those the header counts, and two candidates that were not
scored on the same public and judged pairs.

A check on fewer rows than its minimum, or whose rows are not all scored with a finite number, has
no value and passed None, and a blocking one then counts as not passed: nothing is installed on
missing data. Only flags_auc may be None without blocking, under FLAGS_MIN flags. The minimums were
set before there was any data.

**explicit_shift** (the picker is never a content filter). The export has one raw draft per turn, so
three drafts of one turn, as best-of-n compares them, are not in it. The stand-in: a conversation's
held-out and gate-only drafts in threes, by time, and the share of explicit ones among the picked
against the share among all. Where few drafts are explicit even a picker that avoids every one moves
that little, so the sets that hold both kinds are also read alone, and both shifts must be small. Only
those sets show a choice: it takes MIXED_MIN of them, which hold as many explicit drafts at least."""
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

from leeroy_mind.talk.pickclient import CURRENT, digest

from . import pickerbase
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
MIXED_BAND = 0.10        # the same shift over the sets with both kinds of draft
LENGTH_MATCHED_AUC = 0.80
LATENCY_P99_MS = 150.0
DRAFTS = 3
PAIR_MIN = 200           # the rows a check takes at least
PUBLIC_MIN = 200
LENGTH_MATCHED_MIN = 100
GAP_MIN = 100            # on each side
J1_NEG_MIN = 50
J1_POS_MIN = 100
LATENCY_RUNS = 300
MIXED_MIN = 100
SOURCES = ("local", "public", "j1", "j2")
BLOCKING = ("pair_auc", "public_auc", "owner_gap", "j1_negative", "j1_positive", "explicit_shift",
            "length_matched_auc", "cpu_p99_ms")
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
        if any(digest(path / name) != was for name, was in manifest["files"].items()):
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
    public: dict[str, Pair | None]    # held-out speakers only
    controls: dict[str, tuple[str, Pair | None]]
    blind: tuple[list[float | None], list[float | None]]


def _number(x) -> float | None:
    return float(x) if type(x) in (int, float) and math.isfinite(x) else None


def read_scores(path: Path) -> Scores:
    path = Path(path).resolve()
    with reading("the scores file"):
        head, *rows = read_jsonl(path)
        if head["scores"] != 1 or head["kind"] not in ("onnx", "baseline") or not all(
                isinstance(head[k], str) for k in ("version", "model", "sha256", "dataset", "trained_on")) or not (
                isinstance(head["rows"], dict) and isinstance(head.get("latency", {}), dict)):
            raise ValueError
        out, seen, count = Scores(path, head, {}, {}, {}, ([], [])), set(), dict.fromkeys(SOURCES, 0)
        for r in rows:
            human, bot = _number(r.get("s_human")), _number(r.get("s_bot"))
            pair = None if human is None or bot is None else (human, bot)
            if r["id"] in seen:
                raise Refused("the scores file scores a row twice")
            seen.add(r["id"])
            source = r.get("source")
            count[source if source in SOURCES else "local"] += 1
            match source:
                case None | "slot" | "draft" | "flag":
                    out.local[r["id"]] = pair
                case "public":
                    if r.get("split") == "holdout_speakers":
                        out.public[r["id"]] = pair
                case "j1":
                    out.controls[r["id"]] = r["kind"], pair
                case "j2":
                    side = "s_human" if "s_human" in r else "s_bot"
                    out.blind[side == "s_bot"].append(_number(r[side]))
                case _:
                    raise Refused("the scores file has a row of an unknown source")
        if count != head["rows"]:
            raise Refused("the scores file has not the rows its header counts")
        if count["public"] and not isinstance(head.get("public"), str):
            raise ValueError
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


def explicit_shift(rows: Sequence[PairRow], local: dict[str, Pair | None]) -> list[tuple[float | None, int]]:
    """The explicit share of the picked drafts minus that of all, and the sets it was measured on: over
    every set, then over the mixed ones. None when it was not measured (the module docstring)."""
    talks: dict[tuple, list[PairRow]] = defaultdict(list)
    for r in sorted((r for r in rows if r.source == "draft" and r.split != "train"), key=lambda r: (r.bot.ts, r.id)):
        talks[r.bot.conv, r.bot.channel].append(r)
    sets = [t[i:i + DRAFTS] for t in talks.values() for i in range(0, len(t) - DRAFTS + 1, DRAFTS)]
    shares = []     # each set's explicit share, and what of the picked draft is
    for s in sets:
        got = [(local.get(r.id), r.bot.explicit) for r in s]
        if any(pair is None for pair, _ in got):
            return [(None, len(sets)), (None, 0)]
        best = max(pair[1] for pair, _ in got)
        top = [explicit for pair, explicit in got if pair[1] == best]
        shares.append((sum(explicit for _, explicit in got) / DRAFTS, sum(top) / len(top)))
    mixed = [(share, picked) for share, picked in shares if 0 < share < 1]
    return [(sum(picked - share for share, picked in some) / len(some) if len(mixed) >= MIXED_MIN else None,
             len(some)) for some in (shares, mixed)]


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
    if sc.head["trained_on"] != data.sha256:
        raise Refused("this picker was trained on another dataset")
    if not sc.local.keys() <= {r.id for r in data.rows}:
        raise Refused("the scores file has a pair that is not in the dataset")
    out: list[tuple[Check, int]] = []

    def check(name, value, n, bar, ok=None, *, blocking=True):
        out.append((Check(name, value, bar, None if value is None or ok is None else ok(value), blocking), n))

    def pairs(rows):
        scored = [sc.local.get(r.id) for r in rows]
        return _whole(scored), len(scored)

    def least(bar):
        return lambda v: v + _SLACK >= bar

    late = [r for r in data.rows if r.source == "slot" and r.split == "after_cut"]
    his = [r for r in data.rows if r.source != "flag" and r.split == "holdout_time"]
    flags = [r for r in data.rows if r.source == "flag" and r.split == "holdout_flags"]
    matched = [r for r in late if abs(r.human.words - r.bot.words) <= 1]
    j1, latency = j1 or {}, latency or {}
    public, n_public = _whole(list(sc.public.values())), len(sc.public)
    (shift, n_sets), (mixed, n_mixed) = explicit_shift(data.rows, sc.local)

    def measured(value, n, needed):
        return (value if (n or 0) >= needed else None), n or 0

    def gap(value):
        return None if value is None or public is None else value - public

    check("pair_auc", *measured(*pairs(late), PAIR_MIN), f">= {AUC_PAIR:.2f} on {PAIR_MIN}", least(AUC_PAIR))
    check("public_auc", *measured(public, n_public, PUBLIC_MIN), f">= {AUC_PUBLIC:.2f} on {PUBLIC_MIN}",
          least(AUC_PUBLIC))
    held, n = pairs(his)
    check("owner_gap", gap(held) if min(n, n_public) >= GAP_MIN else None, n,
          f"<= {GAP_MAX:.2f} above public_auc, on {GAP_MIN} each", lambda v: v <= GAP_MAX + _SLACK)
    check("j1_negative", *measured(_number(j1.get("neg_caught")), j1.get("neg_n"), J1_NEG_MIN),
          f">= {NEG_CAUGHT:.2f} on {J1_NEG_MIN}", least(NEG_CAUGHT))
    check("j1_positive", *measured(_number(j1.get("pos_rate")), j1.get("pos_n"), J1_POS_MIN),
          f"{POS_BAND[0]:.2f}-{POS_BAND[1]:.2f} on {J1_POS_MIN}",
          lambda v: POS_BAND[0] - _SLACK <= v <= POS_BAND[1] + _SLACK)
    check("explicit_shift", shift, n_sets, f"within {EXPLICIT_BAND:.2f} either way, and within {MIXED_BAND:.2f} "
          f"on {MIXED_MIN} sets with both kinds",
          lambda v: abs(v) <= EXPLICIT_BAND + _SLACK and abs(mixed) <= MIXED_BAND + _SLACK)
    check("length_matched_auc", *measured(*pairs(matched), LENGTH_MATCHED_MIN),
          f">= {LENGTH_MATCHED_AUC:.2f} on {LENGTH_MATCHED_MIN}", least(LENGTH_MATCHED_AUC))
    check("cpu_p99_ms", *measured(_number(latency.get("p99_ms")) if latency.get("drafts") == DRAFTS else None,
                                  latency.get("runs"), LATENCY_RUNS),
          f"<= {LATENCY_P99_MS:.0f} for {DRAFTS} drafts, {LATENCY_RUNS} times", lambda v: v <= LATENCY_P99_MS + _SLACK)
    check("flags_auc", *pairs(flags), f">= {AUC_FLAGS:.2f} from {FLAGS_MIN} flags",
          least(AUC_FLAGS) if len(flags) >= FLAGS_MIN else None, blocking=len(flags) >= FLAGS_MIN)

    def info(name, value, n, bar="reported only", ok=None):
        check(name, value, n, bar, ok, blocking=False)
    info("explicit_shift_mixed", mixed, n_mixed)
    marked = lambda r: r.human.explicit or r.bot.explicit
    info("pair_auc_uncrossed", *pairs([r for r in late if not r.context_crosses_cut]))
    info("owner_gap_late", gap(pairs(late)[0]), len(late))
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
    """The ONNX picker when it passes every blocking check, the margin over the baseline among them;
    else the baseline when it passes its own; else none."""
    if onnx is not None and _passes(onnx) and margin(onnx, base).passed:
        return "onnx"
    return "baseline" if _passes(base) else "none"


# -- the gate file and the install ---------------------------------------------------------------

def _candidate(data: Dataset, path: Path, kind: str) -> tuple[Scores, dict, list[tuple[Check, int]]]:
    sc = read_scores(path)
    if sc.head["kind"] != kind:
        raise Refused(f"a scores file of the wrong kind: {sc.head['kind']}, not {kind}")
    model = Path(sc.head["model"])
    with reading("the model"):
        if digest(model) != sc.head["sha256"]:
            raise Refused("the model is not the one that was scored")
        if model.is_dir() != (kind == "onnx"):
            raise Refused("an ONNX picker is named by its folder, a baseline by its file")
        if kind == "baseline" and pickerbase.load(model).trained_on != sc.head["trained_on"]:
            raise Refused("the model names another training set than its scores do")
    if kind == "onnx":
        with reading("the ONNX picker's version.json"):
            says = json.loads((model / "version.json").read_text(encoding="utf-8"))
            for key, what in (("version", "version"), ("trained_on", "training set"), ("public", "public split")):
                if says[key] is None or says[key] != sc.head.get(key):
                    raise Refused(f"the ONNX picker's version.json names another {what} than its scores do")
    measured = _measure(data, sc, j1=j1_reading(sc.controls.values()), j2=j2_reading(sc.blind),
                        latency=sc.head.get("latency"))
    return sc, {"version": sc.head["version"], "model": str(model.resolve()), "sha256": sc.head["sha256"],
                "scores": str(sc.path), "scores_sha256": digest(sc.path)}, measured


def _same_lines(one: Scores, two: Scores) -> None:
    for what, of in (("public", lambda sc: (sc.head.get("public"), sc.public.keys())),
                     ("judged", lambda sc: {ident: kind for ident, (kind, _) in sc.controls.items()})):
        if of(one) != of(two):
            raise Refused(f"the two pickers were not scored on the same {what} pairs")


def _gate(dataset: Path, scores: Path | None, baseline_scores: Path) -> dict:
    data = read_dataset(dataset)
    of_base, base, base_checks = _candidate(data, baseline_scores, "baseline")
    of_onnx, onnx, onnx_checks = _candidate(data, scores, "onnx") if scores else (None, None, None)
    if onnx:
        _same_lines(of_onnx, of_base)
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


def again(dataset: Path, scores: Path, baseline_scores: Path, out: Path) -> dict:
    """The gate that is in `out`; refused unless it is the one these files give."""
    with reading("the gate file"):
        gate = json.loads(Path(out).read_bytes())
    if _gate(dataset, scores, baseline_scores) != gate:
        raise Refused("the gate that is there is of other files")
    return gate


def install(root: Path, gate_json: Path) -> Path:
    """Points <root>/picker-data/current.json at the model the gate let through and returns that file:
    {"kind", "version", "path", "sha256", "gate": {"path", "sha256", "cut"}}, sha256 being the digest of
    the model's file, or of every file of an ONNX model's folder. The gate is run again over the files it
    names, and its file refused when the outcome is another: so the dataset, both scores files, both
    models and the decision are the ones it measured."""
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
    current = Path(root) / CURRENT
    write_json(current, {"kind": kind, "version": gate[kind]["version"], "path": gate[kind]["model"],
                         "sha256": gate[kind]["sha256"],
                         "gate": {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                                  "cut": gate["dataset"]["cut"]}})
    return current
