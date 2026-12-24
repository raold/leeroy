"""`turing picker <action>`: the reply picker's data. `export` writes the masked training pairs and
holdouts (pickerdata.py) from mind.db, opened mode=ro. It prints counts and ids, never a line."""
import argparse
import sqlite3
import sys
from pathlib import Path

from leeroy_mind.config import default_data_dir
from leeroy_mind.eval import bank

from . import blind, pickerdata
from .cli import _date, _human
from .pickertext import Masker

SHARE_WARN = 0.10    # one member's share of `train`, after the cap
REMOVED_WARN = 0.25  # the part of `train` the cap removed


def main(argv, data_dir: str | None = None) -> int:
    parser = argparse.ArgumentParser(prog="leeroy_mind turing picker", description="The reply picker's data.")
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("export", help="his lines against the members', masked: training pairs, holdouts")
    p.add_argument("--data-dir", default=data_dir)
    p.add_argument("--out", required=True, type=Path,
                   help="a new folder, as <repo>/picker-data/datasets/<YYYYMMDD>")
    p.add_argument("--cut", required=True, type=_date, help="the training cut, a local date (YYYY-MM-DD): "
                   "nothing said from that day on is trained on")
    p.add_argument("--bank-version", required=True, help="the talk bank whose test split is left out")
    p.add_argument("--seed", default="picker")
    args = parser.parse_args(argv)
    root = Path(args.data_dir).resolve() if args.data_dir else default_data_dir()
    db = root / "mind.db"
    if not db.is_file():
        print(f"turing: no mind.db in {root}", file=sys.stderr)
        return 2
    try:
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
        try:
            conn.execute("BEGIN")  # one snapshot for every read: the mind may be writing
            data = pickerdata.export(conn, human=_human(conn), cut=args.cut,
                                     bank=root / "eval" / "bank" / args.bank_version, out=args.out,
                                     seed=args.seed, masker=Masker(conn, human=_human(conn), data_dir=root))
        finally:
            conn.close()
    except (pickerdata.Refused, bank.Refused) as exc:
        print(f"turing picker export: {exc}", file=sys.stderr)
        return 2
    except (sqlite3.Error, ValueError, OSError) as exc:
        print(f"turing picker export failed: {type(exc).__name__}", file=sys.stderr)
        return 1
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
