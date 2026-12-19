"""python -m leeroy_mind telemetry move: what the owner movement tap has kept (README.md).

Read-only: it opens move.db read-only and never makes it. Counts, hours and rates only.
Exit 0: printed (no move.db yet included); 1: the file could not be read; 2: it is not a move.db
this code reads (a newer schema, or no owner movement tables)."""
import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from leeroy_mind.config import default_data_dir

from . import movedb


def _days(value: str) -> float:
    try:
        days = float(value)
    except ValueError:
        days = -1.0
    if not 0 < days <= 36500:
        raise argparse.ArgumentTypeError("--since takes a number of days greater than 0")
    return days


def _when(ms: int | None) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if ms else "-"


def _rate(name: str, unit: str, row: dict) -> str:
    if not row["n"]:
        return f"{name}: no steps yet"
    return f"{name}: median {row['median']:.1f} {unit}, p90 {row['p90']:.1f} {unit} ({row['n']} steps)"


def text(out: dict) -> str:
    if not out["db"]:
        return "owner move: no move.db yet (nothing recorded)"
    share = out["packets"] / out["samples"] if out["samples"] else 0.0
    return "\n".join((
        f"owner move: {out['samples']} samples ({share:.0%} from his packets) in {out['batches']} batches, "
        f"{out['hours']:.2f} h covered, {_when(out['first_ms'])} to {_when(out['last_ms'])}",
        f"moving {out['moving_share']:.0%} of the covered time",
        _rate("turn rate over all moving steps (a straight one counts 0)", "deg/s", out["turn_rate_moving_deg_s"]),
        _rate("turn rate over turning steps only (his facing changed)", "deg/s", out["turn_rate_turning_deg_s"]),
        _rate("speed", "yd/s", out["speed_yd_s"]),
        f"dropped {out['dropped']} samples natively, {out['gaps']} batches never arrived",
    ))


def telemetry_main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="leeroy_mind telemetry")
    sub = parser.add_subparsers(dest="action", required=True)
    move = sub.add_parser("move", help="the owner movement tap's move.db: counts, hours covered, the moving "
                                       "share, and median and p90 turn rate and speed")
    move.add_argument("--data-dir")
    move.add_argument("--since", type=_days, metavar="DAYS", help="only the last DAYS days")
    move.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.data_dir).resolve() if args.data_dir else default_data_dir()
    since = int(time.time() * 1000 - args.since * 86_400_000) if args.since else None
    path = movedb.path_for(root)
    try:
        if path.is_file():
            conn = movedb.open_read(path)
            try:
                if (problem := movedb.schema_problem(conn)) is not None:
                    print(f"telemetry move: {problem}", file=sys.stderr)
                    return 2
                out = movedb.stats(conn, since)
            finally:
                conn.close()
        else:
            out = movedb.empty(since)
    except (sqlite3.Error, ValueError, OSError) as exc:
        print(f"telemetry move failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(json.dumps(out) if args.json else text(out))
    return 0
