"""`python -m leeroy_mind turing report|run|texture`: read-only, on mind.db opened mode=ro. No
service, model, migration or write; an older database reads as not set up."""
import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

from leeroy_mind.config import default_data_dir

from . import report as reporting
from . import stylo
from .config import DAYS_MAX


def _days(text: str) -> int:
    value = int(text)
    if not 1 <= value <= DAYS_MAX:
        raise argparse.ArgumentTypeError(f"days must be 1-{DAYS_MAX}")
    return value


def _his_names(conn, root: Path) -> tuple[str, ...]:
    """His names for spotting a line that names him: meta human_name, and [human] from
    mind.toml when it reads. Used for counting only; never printed."""
    names = []
    row = conn.execute("SELECT value FROM meta WHERE key='human_name'").fetchone()
    if row and row[0]:
        names.append(row[0])
    try:
        from leeroy_mind.config import load_config
        cfg = load_config(root / "mind.toml")
        names += [cfg.human.nickname, cfg.human.real_name]
    except Exception:
        pass
    return tuple(dict.fromkeys(n for n in names if n and n.strip()))


def _human(conn) -> int:
    row = conn.execute("SELECT value FROM meta WHERE key='human_guid'").fetchone()
    if row is None or not str(row[0]).isdigit() or int(row[0]) <= 0:
        raise ValueError("no human_guid in mind.db")
    return int(row[0])


def _date(text: str) -> float:
    try:
        return datetime.strptime(text, "%Y-%m-%d").timestamp()
    except ValueError:
        raise argparse.ArgumentTypeError("a date as YYYY-MM-DD") from None


def turing_main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="leeroy_mind turing",
                                     description="How distinguishable the members are from you.")
    parser.add_argument("--data-dir")
    sub = parser.add_subparsers(dest="action", required=True)
    for name, text in (("report", "the stored nights: AUC trend, the judge and the top tells"),
                       ("run", "the stylometric part now (no model, nothing written)")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--days", type=_days, default=14)
        p.add_argument("--json", action="store_true")
        p.add_argument("--data-dir", default=argparse.SUPPRESS)
    p = sub.add_parser("texture", help="the typing texture replayed on stored lines (no model, "
                                       "nothing written)")
    p.add_argument("--days", type=_days, default=DAYS_MAX)
    p.add_argument("--until", type=_date, help="only lines before this local date (YYYY-MM-DD): "
                   "the day the texture went on, since a line typed with it would get it twice")
    p.add_argument("--json", action="store_true")
    p.add_argument("--data-dir", default=argparse.SUPPRESS)
    p = sub.add_parser("perception", help="how often reply prompts carried what he saw (no model, "
                                          "nothing written)")
    p.add_argument("--days", type=_days, default=14)
    p.add_argument("--turn", type=int, help="one captured prompt's categories, as counts")
    p.add_argument("--json", action="store_true")
    p.add_argument("--data-dir", default=argparse.SUPPRESS)
    p = sub.add_parser("panel", help="the nightly panel's metrics, computed now (no model, nothing "
                                     "written)")
    p.add_argument("--days", type=_days, default=14)
    p.add_argument("--json", action="store_true")
    p.add_argument("--data-dir", default=argparse.SUPPRESS)
    p = sub.add_parser("flags", help="his bot-moment flags: counts by source and family, and the "
                                     "game flags that matched no line (no text, nothing written)")
    p.add_argument("--days", type=_days, default=14)
    p.add_argument("--json", action="store_true")
    p.add_argument("--data-dir", default=argparse.SUPPRESS)
    p = sub.add_parser("blind", help="the external blind set (masked lines for fresh judges) and "
                                     "its scorer; kept only under <data dir>/turing/blind/")
    bsub = p.add_subparsers(dest="blind_action", required=True)
    for bname in ("build", "score"):
        bp = bsub.add_parser(bname)
        bp.add_argument("--out", required=True, help="the set's directory, under "
                        "<data dir>/turing/blind/")
        bp.add_argument("--json", action="store_true")
        bp.add_argument("--data-dir", default=argparse.SUPPRESS)
        if bname == "build":
            bp.add_argument("--since", type=_date, help="default: 30 days before the run")
            bp.add_argument("--until", type=_date, help="default: the time of the run")
            bp.add_argument("--seed", default="blind")
            bp.add_argument("--lines", type=int, default=60)
            bp.add_argument("--convos", type=int, default=10)
            bp.add_argument("--replace", action="store_true",
                            help="overwrite a set that already has a key")
            bp.add_argument("--allow-empty-lists", action="store_true",
                            help="build without turing/blind.toml (its word lists empty)")
            bp.add_argument("--skip", help="an earlier set's name: its lines are left out")
    p = sub.add_parser("picker", help="the reply picker (`turing picker <action> -h`)")
    p.add_argument("rest", nargs=argparse.REMAINDER, metavar="action ...", help="export: his lines "
                   "against the members', masked, as training pairs and holdouts; baseline, gate, "
                   "install, status")
    args = parser.parse_args(argv)
    if args.action == "picker":
        from . import picker_cli  # here only: its modules import this one
        return picker_cli.main(args.rest, args.data_dir)
    root = Path(args.data_dir).resolve() if args.data_dir else default_data_dir()
    if args.action == "blind":
        from . import blind
        return blind.run(args, root)
    db = root / "mind.db"
    if not db.is_file():
        print(f"turing: no mind.db in {root}", file=sys.stderr)
        return 2
    try:
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
        try:
            if args.action == "report":
                data = reporting.report(conn, now=time.time(), days=args.days)
                print(json.dumps(data, sort_keys=True) if args.json else reporting.render_report(data))
                return 0
            if args.action == "texture":
                from . import texture
                until = min(args.until or time.time(), time.time())
                data = texture.replay(conn, human=_human(conn), start=until - args.days * 86400,
                                      until=until, his_names=_his_names(conn, root))
                print(json.dumps(data, sort_keys=True) if args.json else texture.render(data))
                return 0
            if args.action == "flags":
                return _flags(conn, args)
            if args.action in ("perception", "panel"):
                return _panel(conn, args, root)
            data = stylo.compute(conn, human=_human(conn), end=time.time(), days=args.days,
                                 his_names=_his_names(conn, root))
            print(json.dumps(data, sort_keys=True) if args.json else reporting.render_run(data))
            return 0
        finally:
            conn.close()
    except (sqlite3.Error, ValueError, OSError) as exc:
        print(f"turing {args.action} failed: {type(exc).__name__}", file=sys.stderr)
        return 1


def _flags(conn, args) -> int:
    from leeroy_mind.signals import flags
    end = time.time()
    start = end - args.days * 86400
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='owner_flag'").fetchone():
        print("turing flags: no owner_flag table yet (run db migrate)", file=sys.stderr)
        return 1
    rows = flags.flags(conn, start=start, end=end + 1)
    counts: dict[str, int] = {}
    for r in rows:
        key = f"{r['source']}/{r['family']}"
        counts[key] = counts.get(key, 0) + 1
    data = {"days": args.days, "total": len(rows), "by": counts, "members": len({r["guid"] for r in rows}),
            "unmatched": flags.unmatched_count(conn, start=start, end=end + 1)}
    if args.json:
        print(json.dumps(data, sort_keys=True))
    else:
        print(f"flags in {args.days} days: {data['total']} on {data['members']} members, "
              f"{data['unmatched']} unmatched")
        for key, n in sorted(counts.items()):
            print(f"  {key}: {n}")
    return 0


def _panel_line(name: str, m) -> str:
    """One panel metric with its row of the measurement map (panel.TARGETS), when it has one: a
    share as a percentage, a ratio as 1:N (no disagreement at all: 0:1), anything else as a
    number."""
    from .panel import TARGETS
    t = TARGETS.get(name)
    kind = t.kind if t else "number"
    if m.value is None:
        value = "-"
    elif kind == "share":
        value = f"{m.value:.1%}"
    elif kind == "ratio":
        value = f"1:{1 / m.value:.3g}" if m.value > 0 else "0:1"
    else:
        value = f"{round(m.value, 2):g}"
    line = f"{name}: {value} (n {m.n})"
    if t is not None:
        line += (f"  {t.id} baseline {t.baseline}, "
                 + (f"target {t.target}" if t.gate else t.target))
    return line


def _panel(conn, args, root: Path) -> int:
    """`perception` and `panel`, computed now from the source tables: neither needs turing_panel,
    so both run on a mind.db that has not migrated yet. Counts and rates only, never text."""
    from leeroy_mind.perception import report as perception
    from leeroy_mind.perception.coverage import zone_maps
    from leeroy_mind.perception.observed import prompt_turns
    human, names, now = _human(conn), _his_names(conn, root), time.time()
    if args.action == "panel":
        from .panel import UNITS
        units = {unit: compute(conn, human=human, start=now - args.days * 86400, end=now,
                               names=names) for unit, compute in UNITS.items()}
        if args.json:
            print(json.dumps({k: {"value": m.value, "n": m.n} for metrics in units.values()
                              for k, m in metrics.items()}, sort_keys=True))
        else:
            for unit, metrics in units.items():
                print(f"{unit}:")
                for k, m in metrics.items():
                    print(f"  {_panel_line(k, m)}")
        return 0
    if args.turn is not None:
        row = conn.execute("SELECT ts FROM bakeoff_turn WHERE id=?", (args.turn,)).fetchone()
        turn = next((t for t in prompt_turns(conn, start=row[0], end=row[0], kinds=None,
                                             human=human)
                     if t.id == args.turn), None) if row else None
        if turn is None:
            print(f"turing perception: no captured game prompt {args.turn}", file=sys.stderr)
            return 1
        data = perception.turn_report(conn, turn, human=human, names=names,
                                      maps=zone_maps(conn))
        print(json.dumps(data, sort_keys=True) if args.json else perception.render_turn(data))
        return 0
    data = perception.report(conn, human=human, start=now - args.days * 86400, end=now, names=names)
    print(json.dumps(data, sort_keys=True) if args.json else perception.render(data))
    return 0
