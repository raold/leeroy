"""`turing picker <action>`: the reply picker's data, baseline and gate. `export` writes the masked
training pairs and holdouts (pickerdata.py), `baseline` trains on them and scores what was held out,
the public pairs and the judges' own (pickerbase.py, pickerpanel.py), `prepare` writes the plan of the GPU
run that trains the ONNX picker (pickerrun.py), `gate` decides and `install` points the nightly panel
at the picker it let through (pickergate.py), `status` shows it. mind.db is opened mode=ro. They print
counts, rates and ids, never a line."""
import argparse
import itertools
import json
import math
import os
import sqlite3
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from leeroy_mind.config import default_data_dir, load_config
from leeroy_mind.eval import bank
from leeroy_mind.gputrain import plan as gpuplan
from leeroy_mind.talk import pickclient

from . import blind, pickerbase, pickerdata, pickergate, pickerrun
from .cli import _date, _human
from .pickerpanel import Reader, Said
from .pickertext import Masker

SHARE_WARN = 0.10    # one member's share of `train`, after the cap
REMOVED_WARN = 0.25  # the part of `train` the cap removed
_FAILED = (sqlite3.Error, ValueError, OSError, LookupError, TypeError, AttributeError)


def main(argv, data_dir: str | None = None) -> int:
    parser = argparse.ArgumentParser(prog="leeroy_mind turing picker", description="The reply picker.")
    sub = parser.add_subparsers(dest="action", required=True)

    def command(name, text):
        p = sub.add_parser(name, help=text)
        p.add_argument("--data-dir", default=data_dir)
        return p
    p = command("export", "his lines against the members', masked: training pairs, holdouts")
    p.add_argument("--out", required=True, type=Path,
                   help="a new folder, as <repo>/picker-data/datasets/<YYYYMMDD>")
    p.add_argument("--cut", required=True, type=_date, help="the training cut, a local date (YYYY-MM-DD): "
                   "nothing said from that day on is trained on")
    p.add_argument("--bank-version", required=True, help="the talk bank whose test split is left out")
    p.add_argument("--seed", default="picker")
    p = command("baseline", "train the standard-library baseline on a dataset and score what was held out")
    p.add_argument("--dataset", required=True, type=Path, help="an export's folder")
    p.add_argument("--out", required=True, type=Path, help="the model, a new file")
    p.add_argument("--score", type=Path, help="the public pairs to score too (holdouts.jsonl, PairRow-shaped "
                   "rows with source public); without them the gate lets nothing through")
    p.add_argument("--score-out", type=Path, help="the scores, a new file (default: <out>.scores.jsonl)")
    p.add_argument("--seed", default="picker")
    p = command("prepare", "write the plan of the GPU run that trains the ONNX picker; it starts nothing")
    p.add_argument("--dataset", required=True, type=Path, help="an export's folder")
    p.add_argument("--run", required=True, help="the run's id, as picker-1")
    p.add_argument("--train-root", type=Path, default=pickerrun.TRAIN_ROOT,
                   help="where picker/ keeps the public contexts, their replies and the base model")
    p.add_argument("--seed", default="picker")
    p = gate = command("gate", "gate P0 over the candidates' scores: which picker may be installed")
    p.add_argument("--dataset", required=True, type=Path)
    p.add_argument("--scores", type=Path, help="the ONNX picker's scores; none: the baseline alone")
    p.add_argument("--baseline-scores", type=Path)
    p.add_argument("--out", type=Path, help="the gate file, a new one")
    p.add_argument("--run", type=Path, metavar="DIR", help="instead of those three, as the last phase of the GPU "
                   "run whose folder this is: trains and scores the baseline first and prints the run's events")
    p.add_argument("--seed", default="picker", help="with --run: the baseline's, as the run's plan has it")
    p = command("install", "put the picker a gate let through in picker-data/current.json, beside the data dir")
    p.add_argument("--gate", required=True, type=Path)
    command("status", "the installed picker")
    args = parser.parse_args(argv)
    if args.action == "gate":
        by_hand = args.baseline_scores and args.out
        if not by_hand if args.run is None else (args.scores or args.baseline_scores or args.out):
            gate.error("--baseline-scores and --out are required, or --run alone")
        if args.run:
            return _gate_phase(args)
    try:
        if args.action == "gate":
            return _gate(args)
        root = Path(args.data_dir).resolve() if args.data_dir else default_data_dir()
        db = root / "mind.db"
        if not db.is_file():
            print(f"turing: no mind.db in {root}", file=sys.stderr)
            return 2
        if args.action in ("install", "status"):
            return _install(args, root) if args.action == "install" else _status(root)
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
        try:
            conn.execute("BEGIN")  # one snapshot for every read: the mind may be writing
            return {"export": _export, "baseline": _baseline, "prepare": _prepare}[args.action](conn, args, root)
        finally:
            conn.close()
    except (pickerdata.Refused, bank.Refused, pickergate.Refused) as exc:
        print(f"turing picker {args.action}: {exc}", file=sys.stderr)
        return 2
    except _FAILED as exc:
        print(f"turing picker {args.action} failed: {type(exc).__name__}", file=sys.stderr)
        return 1


def _export(conn, args, root: Path) -> int:
    data = pickerdata.export(conn, human=_human(conn), cut=args.cut,
                             bank=root / "eval" / "bank" / args.bank_version, out=args.out,
                             seed=args.seed, masker=Masker(conn, human=_human(conn), data_dir=root))
    _report(data)
    left = data["unmasked"]
    if any(n for by in left.values() for n in by.values()):
        print("warning: some masked texts or contexts still hold a listed name, guild or place; whole is the "
              "number that matters, glued is only a hint (a longer word that begins or ends like one): "
              + "; ".join(f"{k} {by['whole']} whole, {by['glued']} glued" for k, by in left.items()),
              file=sys.stderr)
    local = blind.load_local(root)
    if not local.places:
        print("warning: turing/blind.toml lists no places: only the US members' home states are masked; "
              "no town is", file=sys.stderr)
    if not local.owner_life:
        print("warning: turing/blind.toml lists no owner_life: a blind set for outside judges would keep lines "
              "about the owner's private life; this export keeps them with or without the list", file=sys.stderr)
    return 0


def _new_file(path: Path, root: Path) -> Path:
    if path.exists():
        raise pickergate.Refused(f"{path.name} exists: every model and its scores get files of their own")
    return pickerdata.check_out(path, root)


def _run_folder(path: Path, root: Path) -> Path:
    """A GPU run's folder, where a private file may be written; a run fills it phase by phase, so it need not
    be empty."""
    return pickerdata.check_out(path / "new", root).parent


@contextmanager
def _in_place(*paths: Path):
    """A temporary file beside each new one, put in its place when the block ends well."""
    new = [p.with_name(p.name + ".new") for p in paths]
    for p in paths:
        p.parent.mkdir(parents=True, exist_ok=True)
    try:
        yield new
        for tmp, p in zip(new, paths):
            os.replace(tmp, p)
    finally:
        for tmp in new:
            tmp.unlink(missing_ok=True)


def _public(path: Path) -> tuple[list[tuple[dict, Said, Said]], str]:
    """The public rows of `path`, by their id and split (its local ones are read from the dataset), and
    its sha256."""
    side = lambda d: Said(tuple(map(str, d["context"])), str(d["channel"]), str(d["text"]))
    with pickergate.reading("the public pairs' file"):
        return [({"id": r["id"], "source": "public", "split": r["split"]}, side(r["human"]), side(r["bot"]))
                for r in pickergate.read_jsonl(path) if r["source"] == "public"], pickclient.digest(path)


def _latency(score, drafts: list[Said]) -> dict | None:
    """What it takes to score three drafts, LATENCY_RUNS times over."""
    took, again = [], itertools.cycle(drafts)
    for _ in range(pickergate.LATENCY_RUNS if drafts else 0):
        some = list(itertools.islice(again, pickergate.DRAFTS))
        began = time.perf_counter()
        for d in some:
            score(d)
        took.append((time.perf_counter() - began) * 1000)
    took.sort()
    at = lambda share: round(took[math.ceil(share * len(took)) - 1], 4)
    return {"p50_ms": at(0.50), "p99_ms": at(0.99), "drafts": pickergate.DRAFTS, "runs": len(took)} if took else None


def _train_pairs(data: pickergate.Dataset) -> list[pickerdata.PairRow]:
    train = [r for r in data.rows if r.split == "train"]
    if not train:
        raise pickergate.Refused("the dataset has no train pairs")
    return train


def _score_baseline(data: pickergate.Dataset, public_file: Path | None, judged: pickerrun.Judged, *, out: Path,
                    scores: Path, seed: str) -> dict:
    """Trains the baseline on `data` into `out` and scores everything held out into `scores`, whose header it
    returns."""
    train = _train_pairs(data)
    held = [({"id": r.id}, *(Said(s.context, s.channel, s.text) for s in (r.human, r.bot)))
            for r in data.rows if r.split != "train"]
    public, public_sha = _public(public_file) if public_file else ([], None)
    model = pickerbase.train(train, seed=seed, trained_on=data.sha256)
    score = lambda s: pickerbase.score(model, s.context, s.channel, s.text)
    latency = _latency(score, [bot for _, _, bot in held])
    rows = [{**head, "s_human": score(his), "s_bot": score(other)}
            for head, his, other in held + public + judged.pairs]
    rows += [{"id": ident, "source": "j2", "s_human" if his else "s_bot": score(line)}
             for ident, his, line in judged.blind]
    with _in_place(out, scores) as (new_model, new_scores):
        pickerbase.save(model, new_model)
        head = {"scores": 1, "kind": "baseline", "version": model.version, "model": str(out),
                "sha256": pickclient.digest(new_model), "dataset": data.sha256, "trained_on": model.trained_on,
                "public": public_sha, "rows": {"local": len(held), "public": len(public), "j1": len(judged.pairs),
                                               "j2": len(judged.blind)},
                **({"latency": latency} if latency else {})}
        with open(new_scores, "w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(r) + "\n" for r in (head, *rows))
    return head


def _judged(conn, data: pickergate.Dataset, root: Path) -> pickerrun.Judged:
    return pickerrun.read_judged(Reader(conn, human=_human(conn), cut=data.cut, data_dir=root))


def _baseline(conn, args, root: Path) -> int:
    out = _new_file(args.out, root)
    scores = _new_file(args.score_out or args.out.with_suffix(".scores.jsonl"), root)
    if os.path.normcase(out) == os.path.normcase(scores):
        raise pickergate.Refused("--out and --score-out are one file")
    data = pickergate.read_dataset(args.dataset)
    trained, judged = len(_train_pairs(data)), _judged(conn, data, root)
    head = _score_baseline(data, args.score, judged, out=out, scores=scores, seed=args.seed)
    rows, latency = head["rows"], head.get("latency")
    print(f"picker baseline {head['version']}: trained on {trained} pairs of dataset {data.version}\n"
          f"  scored: {rows['local']} held-out pairs, {rows['public']} public, judged since the cut "
          + ", ".join(f"{judged.kinds[k]} {k}" for k in ("test", "negative", "positive"))
          + f", {rows['j2']} blind lines\n"
          + (f"  {judged.skipped} malformed blind set{'s' * (judged.skipped > 1)} skipped\n" if judged.skipped else "")
          + (f"  {latency['drafts']} drafts: p50 {latency['p50_ms']} ms, p99 {latency['p99_ms']} ms\n"
             if latency else "") + f"  model {out}\n  scores {scores}")
    return 0


def _prepare(conn, args, root: Path) -> int:
    data, cfg = pickergate.read_dataset(args.dataset), load_config(root / "mind.toml")
    _train_pairs(data)
    out = _run_folder(root.parent / "picker-data" / "models" / args.run, root)
    made = pickerrun.prepare(data, args.run, data_dir=root, out=out, live=cfg.models.live, ollama=cfg.ollama.url,
                             judged=_judged(conn, data, root), train_root=args.train_root.resolve(), seed=args.seed)
    kinds = made.judged.kinds
    few = [f"{kinds[k]} {k} of {least}" for k, least in (("negative", pickergate.J1_NEG_MIN),
                                                         ("positive", pickergate.J1_POS_MIN)) if kinds[k] < least]
    if few:
        print("warning: the night judge has too few pairs from after the cut, and the gate lets nothing through "
              "without them: " + ", ".join(few), file=sys.stderr)
    print(f"wrote {args.run} (digest {gpuplan.digest(made.path)[:12]}): "
          + ", ".join(f"{p.name} {p.est_min:g} min" for p in made.plan.phases)
          + f"\n  the guild is quiet for about {gpuplan.quiet_min(made.plan):g} min; nothing was started\n"
          f"  preview it with `python -m leeroy_mind.gputrain show {args.run}`\n  plan {made.path}\n  files {out}")
    return 0


def _gate(args) -> int:
    data = pickergate.run(args.dataset, args.scores, args.baseline_scores, args.out)
    for kind in ("onnx", "baseline"):
        if data[kind] is None:
            continue
        print(f"{kind} {data[kind]['version']}:")
        for c in data[kind]["checks"]:
            word = ("info" if not c["blocking"] else
                    {True: "pass", False: "FAIL", None: "no data"}[c["passed"]])
            value = "-" if c["value"] is None else f"{c['value']:.4f}"
            print(f"  {word} {c['name']} {value} (n {c['n']})  {c['bar']}")
    print(f"decision: {data['decision']}")
    return 0


def _gate_phase(args) -> int:
    """`gate --run DIR`: as a phase it prints one JSON event a line and nothing else (gputrain/procs.py)."""
    def emit(kind: str, **event) -> None:
        print(json.dumps({"type": kind, **event}), flush=True)
    try:
        root = Path(args.data_dir).resolve() if args.data_dir else default_data_dir()
        run = _run_folder(args.run, root)
        base, base_scores, out = (run / name for name in ("baseline.json", "baseline.scores.jsonl", "gate.json"))
        if out.exists():        # an earlier go was killed before its last line, or is done
            gate = pickergate.again(args.dataset, run / "scores.jsonl", base_scores, out)
        else:
            data, judged = pickergate.read_dataset(args.dataset), pickerrun.load_judged(run / "judged.jsonl")
            emit("loaded", pairs=len(_train_pairs(data)))
            # a baseline an earlier start left has no gate, so nothing names it: it is made again
            head = _score_baseline(data, run / "holdouts.jsonl", judged, out=base, scores=base_scores,
                                   seed=args.seed)
            emit("eval", **{f"baseline_{k}_rows": n for k, n in head["rows"].items()})
            gate = pickergate.run(args.dataset, run / "scores.jsonl", base_scores, out)
    except (pickerdata.Refused, pickergate.Refused) as exc:
        print(f"turing picker gate: {exc}", file=sys.stderr)
        emit("error", code="gate_refused")
        return 2
    except Exception as exc:    # its message may quote a line, and a phase ends with an event
        emit("error", code=type(exc).__name__.lower()[:40])
        return 1
    emit("done", outputs={p.name: pickclient.digest(p) for p in (base, base_scores, out)}, metrics={
        **{f"decision_{kind}": int(gate["decision"] == kind) for kind in ("onnx", "baseline")},
        **{f"{kind}_{c['name']}": c["value"] for kind in ("onnx", "baseline") for c in gate[kind]["checks"]
           if c["value"] is not None},
        **{f"{kind}_not_passed": sum(c["blocking"] and c["passed"] is not True for c in gate[kind]["checks"])
           for kind in ("onnx", "baseline")}})
    return 0


def _install(args, root: Path) -> int:
    path = pickergate.install(root.parent, args.gate)
    data = pickclient.installed(root.parent)
    print(f"picker installed: {data['kind']} {data['version']} in {path}")
    return 0


def _status(root: Path) -> int:
    try:
        data = pickclient.installed(root.parent)
    except ValueError as exc:
        print(f"turing picker status: {exc}", file=sys.stderr)
        return 1
    if data is None:
        print("picker: none installed")
        return 0
    path = Path(data["path"])
    whole = path.exists() and pickclient.digest(path) == data["sha256"]
    print(f"picker: {data['kind']} {data['version']}, trained on lines before "
          f"{datetime.fromtimestamp(data['gate']['cut']):%Y-%m-%d}\n  gate {data['gate']['path']}\n"
          f"  model {path}: {'ok' if whole else 'missing, or not the one installed'}")
    return 0 if whole else 1


def _report(data: dict) -> None:
    total = sum(n for by in data["counts"].values() for n in by.values())
    print(f"picker export {data['version']}: {total} pairs from {data['members']} members and "
          f"{data['his_lines']} of his lines, {data['flags']} flags stored")
    for source, by in data["counts"].items():
        print(f"  {source}: " + ", ".join(f"{k} {n}" for k, n in sorted(by.items())))
    held = data["holdout_time"]
    print(f"  holdout_time: {held['pairs']} pairs, {held['members']} members, "
          f"{held['conversations']} conversations")
    print("  excluded: " + ", ".join(f"{k} {n}" for k, n in data["excluded"].items()))
    cap = data["member_cap"]
    share = cap["largest_share"]["train"]
    if share > SHARE_WARN:
        print(f"warning: one of {cap['members']} members holds {share:.1%} of train", file=sys.stderr)
    if cap["removed"] > REMOVED_WARN * cap["pairs"]:
        print(f"warning: the member cap (at most {cap['limit']} pairs each) removed {cap['removed']} of "
              f"{cap['pairs']} train pairs ({cap['removed'] / cap['pairs']:.1%})", file=sys.stderr)
