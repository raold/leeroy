"""`turing picker <action>`: the reply picker's data, baseline and gate. `export` writes the masked
training pairs and holdouts (pickerdata.py), `baseline` trains on them and scores what was held out,
the public pairs and the judges' own (pickerbase.py, pickerpanel.py), `gate` decides and `install`
points the nightly panel at the picker it let through (pickergate.py), `status` shows it. mind.db is
opened mode=ro. They print counts, rates and ids, never a line."""
import argparse
import json
import math
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from leeroy_mind.config import default_data_dir
from leeroy_mind.eval import bank

from . import blind, pickerbase, pickerdata, pickergate
from .cli import _date, _human
from .pickerpanel import Reader, Said
from .pickertext import Masker

SHARE_WARN = 0.10    # one member's share of `train`, after the cap
REMOVED_WARN = 0.25  # the part of `train` the cap removed
LATENCY_RUNS = 300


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
    p = command("gate", "gate P0 over the candidates' scores: which picker may be installed")
    p.add_argument("--dataset", required=True, type=Path)
    p.add_argument("--scores", type=Path, help="the ONNX picker's scores; none: the baseline alone")
    p.add_argument("--baseline-scores", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path, help="the gate file, a new one")
    p = command("install", "put the picker a gate let through in picker-data/current.json, beside the data dir")
    p.add_argument("--gate", required=True, type=Path)
    command("status", "the installed picker")
    args = parser.parse_args(argv)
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
            return (_export if args.action == "export" else _baseline)(conn, args, root)
        finally:
            conn.close()
    except (pickerdata.Refused, bank.Refused, pickergate.Refused) as exc:
        print(f"turing picker {args.action}: {exc}", file=sys.stderr)
        return 2
    except (sqlite3.Error, ValueError, OSError) as exc:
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
              "number that matters, glued is only a hint (a longer word that begins like one): "
              + "; ".join(f"{k} {by['whole']} whole, {by['glued']} glued" for k, by in left.items()),
              file=sys.stderr)
    if not blind.load_local(root).places:
        print("warning: turing/blind.toml lists no places: only the US members' home states are masked; "
              "no town is", file=sys.stderr)
    return 0


def _new_file(path: Path, root: Path) -> Path:
    if path.exists():
        raise pickergate.Refused(f"{path.name} exists: every model and its scores get files of their own")
    return pickerdata.check_out(path, root)


def _public(path: Path) -> list[tuple[dict, Said, Said]]:
    """The public rows of `path`, by their id and split; its local ones are read from the dataset."""
    side = lambda d: Said(tuple(map(str, d["context"])), str(d["channel"]), str(d["text"]))
    with pickergate.reading("the public pairs' file"):
        return [({"id": r["id"], "source": "public", "split": r["split"]}, side(r["human"]), side(r["bot"]))
                for r in pickergate.read_jsonl(path) if r["source"] == "public"]


def _latency(score, drafts: list[Said]) -> dict | None:
    """What it takes to score three drafts, over up to LATENCY_RUNS sets of them."""
    took = []
    n = pickergate.DRAFTS
    for i in range(0, min(len(drafts) // n, LATENCY_RUNS) * n, n):
        began = time.perf_counter()
        for d in drafts[i:i + n]:
            score(d)
        took.append((time.perf_counter() - began) * 1000)
    took.sort()
    at = lambda share: round(took[math.ceil(share * len(took)) - 1], 4)
    return {"p50_ms": at(0.50), "p99_ms": at(0.99), "drafts": n, "runs": len(took)} if took else None


def _baseline(conn, args, root: Path) -> int:
    out = _new_file(args.out, root)
    scores = _new_file(args.score_out or args.out.with_suffix(".scores.jsonl"), root)
    data = pickergate.read_dataset(args.dataset)
    train = [r for r in data.rows if r.split == "train"]
    if not train:
        raise pickergate.Refused("the dataset has no train pairs")
    held = [({"id": r.id}, *(Said(s.context, s.channel, s.text) for s in (r.human, r.bot)))
            for r in data.rows if r.split != "train"]
    public = _public(args.score) if args.score else []
    reader = Reader(conn, human=_human(conn), cut=data.cut, data_dir=root)
    judged = [({"id": f"j1:{c.id}", "source": "j1", "kind": c.kind}, c.his, c.other) for c in reader.controls()]
    found = reader.blind_set()
    model = pickerbase.train(train, seed=args.seed)
    score = lambda s: pickerbase.score(model, s.context, s.channel, s.text)
    latency = _latency(score, [bot for _, _, bot in held])
    rows = [{**head, "s_human": score(his), "s_bot": score(other)} for head, his, other in held + public + judged]
    rows += [{"id": f"j2:{ident}", "source": "j2", "s_human" if his else "s_bot": score(line)}
             for ident, his, line in (found[1] if found else ())]
    out.parent.mkdir(parents=True, exist_ok=True)
    pickerbase.save(model, out)
    head = {"scores": 1, "kind": "baseline", "version": model.version, "model": str(out),
            "sha256": pickergate.sha256(out), "dataset": data.sha256, **({"latency": latency} if latency else {})}
    with open(scores, "x", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(r) + "\n" for r in (head, *rows))
    kinds = Counter(c["kind"] for c, _, _ in judged)
    print(f"picker baseline {model.version}: trained on {len(train)} pairs of dataset {data.version}\n"
          f"  scored: {len(held)} held-out pairs, {len(public)} public, judged since the cut "
          + ", ".join(f"{kinds[k]} {k}" for k in ("test", "negative", "positive"))
          + f", {len(found[1]) if found else 0} blind lines\n"
          + (f"  {latency['drafts']} drafts: p50 {latency['p50_ms']} ms, p99 {latency['p99_ms']} ms\n"
             if latency else "") + f"  model {out}\n  scores {scores}")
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


def _install(args, root: Path) -> int:
    path = pickergate.install(root.parent, args.gate)
    data = pickergate.installed(root.parent)
    print(f"picker installed: {data['kind']} {data['version']} in {path}")
    return 0


def _status(root: Path) -> int:
    try:
        data = pickergate.installed(root.parent)
    except pickergate.Refused as exc:
        print(f"turing picker status: {exc}", file=sys.stderr)
        return 1
    if data is None:
        print("picker: none installed")
        return 0
    path = Path(data["path"])
    whole = path.is_file() and pickergate.sha256(path) == data["sha256"]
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
