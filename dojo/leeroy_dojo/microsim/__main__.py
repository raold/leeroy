"""python -m leeroy_dojo.microsim: extract, calibrate, gate, sweep, style, train, compare.

`--arena halion` selects the Fiery Combustion arena: extract, gate and compare (the current rule) only, until its
fidelity gate passes."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

DATA_ENV = "LEEROY_MICROSIM_DATA"  # the data directory when --data is not given (never inside the repository)
ARENAS = ("deathwhisper", "halion")
# The Halion arena runs no optimiser until its fidelity gate passes (`--arena halion gate`).
HALION_GATED = ("calibrate", "sweep", "style", "train")


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, default=float), encoding="utf-8")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m leeroy_dojo.microsim")
    parser.add_argument("--data", type=Path, default=os.environ.get(DATA_ENV),
                        help=f"data and output directory, outside the repository (default: ${DATA_ENV})")
    parser.add_argument("--arena", choices=ARENAS, default=ARENAS[0],
                        help="deathwhisper (Death and Decay, the default) or halion (Fiery Combustion)")
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("extract", help="copy the reference data out of live sources, read-only")
    ex.add_argument("--mind-db", type=Path)
    ex.add_argument("--log", type=Path, help="a 3.3.5a combat log with a Deathwhisper pull (--arena halion: Halion)")
    ex.add_argument("--log-year", type=int, default=2026)
    ex.add_argument("--log-utc-offset", type=float, default=None,
                    help="hours east of UTC of the log's wall clock (default: this system's local zone)")
    ex.add_argument("--move-db", type=Path)
    cal = sub.add_parser("calibrate", help="fit the current rule's constants to the log and his tg pulls")
    cal.add_argument("--runs", type=int, default=96)
    gate = sub.add_parser("gate", help="the fidelity gate with the calibrated rule")
    gate.add_argument("--runs", type=int, default=256)
    sw = sub.add_parser("sweep", help="X2: CMA-ES over the current rule's constants on the common evaluator")
    sw.add_argument("--generations", type=int, default=12)
    sw.add_argument("--population", type=int, default=12)
    sw.add_argument("--runs", type=int, default=24)
    sw.add_argument("--seed", type=int, default=0)
    sub.add_parser("style", help="his steps from the tap, the behaviour-cloned style model and its check")
    tr = sub.add_parser("train", help="A8: PPO with a KL pull toward his style (CPU unless --device cuda)")
    tr.add_argument("--lam", type=float, default=0.1, help="KL weight toward the behaviour-cloned style")
    tr.add_argument("--seed", type=int, default=0)
    tr.add_argument("--iterations", type=int, default=200)
    tr.add_argument("--envs", type=int, default=512)
    tr.add_argument("--device", choices=("cpu", "cuda"), default="cpu",
                    help="cpu (default); cuda only on the owner's explicit go for GPU training")
    tr.add_argument("--vram-gb", type=float, default=2.0,
                    help="cap on Torch's caching allocator with --device cuda (the CUDA context comes on top)")
    tr.add_argument("--threads", type=int, default=4)
    tr.add_argument("--tag", default="")
    tr.add_argument("--ent", type=float, default=None, help="entropy bonus (default 0.003)")
    cmp_ = sub.add_parser("compare", help="every optimiser on the common evaluator, with the discriminator's AUC")
    cmp_.add_argument("--runs", type=int, default=64)
    cmp_.add_argument("--policies", nargs="*", type=Path, default=[], help="trained policy checkpoints")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.data is None:
        parser.error(f"pass --data or set {DATA_ENV}")
    from .proc import be_polite
    be_polite(getattr(args, "threads", 4))
    sys.stdout.reconfigure(line_buffering=True)  # progress lines reach a redirected log as they happen
    try:
        return _run(args, Path(args.data))
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "torch"):
            hint = ('pip install -e ".[microsim]"' if e.name == "numpy" else
                    "pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu")
            print(f"{args.command} needs {e.name}: {hint}", file=sys.stderr)
            return 2
        raise


def _run_halion(args, data: Path) -> int:
    if args.command == "extract":
        from .data import extract
        written = extract(data, mind_db=args.mind_db, log_path=args.log, log_year=args.log_year, move_db=args.move_db,
                          log_utc_offset_h=args.log_utc_offset, arena="halion")
        for k, v in written.items():
            print(f"{k}: {v}")
        return 0
    if args.command == "gate":
        from .halion_gate import gate
        out = gate(data, runs=args.runs)
        _dump(data / "halion_gate.json", out)
        for p in out["pulls"]:
            print(f"pull {p['pull']} ({p['kind']}, {p['size']}-man diff {p['difficulty']}, {p['outcome']}, "
                  f"{p['duration_s']} s): applications {p['applications']} (owner {p['applications_owner']}), "
                  f"debuff ticks {p['debuff_ticks']} (owner {p['debuff_ticks_owner']}), recorded casts "
                  f"{len(p['combustion_casts_recorded'])}, raid standing at {len(p['casts_with_raid_standing'])}; "
                  f"unusable: {', '.join(p['unusable']) or 'no'}")
        for name, c in out["checks"].items():
            extra = (f"ratio {c['ratio']}" if "ratio" in c else f"poisson p {c['poisson_p']}" if "poisson_p" in c
                     else c.get("why", ""))
            print(f"{c['state']:>13} [{c['role']}] {name}: simulated {c['simulated']} measured {c['measured']} "
                  f"{extra}")
        for row in out.get("log_gate", {}).get("per_pull", []):  # each pull's own counts beside the pooled checks
            t = row.get("totals", {})
            print(f"  pull {row['pull']}: {row['carries']} carries, {row.get('linked', 0)} fires linked, "
                  f"{row.get('truncated', 0)} truncated by the log window; hits on "
                  f"others sim {t.get('sim_hits')} obs {t.get('obs_hits')}, fire on carrier sim {t.get('sim_self')} "
                  f"obs {t.get('obs_self')}, ticks sim {t.get('sim_ticks')} obs {t.get('obs_ticks')}")
        if "truncated_carries" in out.get("log_gate", {}):
            lg = out["log_gate"]
            print(f"  truncated by the log window: {lg['truncated_carries']} of {lg['carries']} judged carries "
                  "(kept; both sides counted up to the window's end)")
        if out.get("informative"):
            print("informative:", json.dumps(out["informative"]))
        print(out["status"])
        return 0 if out["passed"] else 1
    if args.command == "compare":
        from .halion_arena import DIFFICULTIES
        from .halion_gate import pull_difficulty
        from .halion_rules import CurrentRule, evaluate, formation_layout, layouts_from_pulls, load_pulls, stand_still
        pulls = load_pulls(data) if (data / "halion_pulls.json").exists() else []
        by_diff, left_out = {}, []
        for pull in pulls:  # each recorded layout under its own pull's rules, read as the gate reads them
            diff = pull_difficulty(pull)
            if diff is None:
                left_out.append({"pull": pull.get("id"), "size": pull.get("size"),
                                 "difficulty": pull.get("difficulty")})
                print(f"pull {pull.get('id')}: difficulty cannot be read (size {pull.get('size')!r}, difficulty "
                      f"{pull.get('difficulty')!r}): left out of the comparison")
                continue
            by_diff.setdefault(diff, []).append(pull)
        sets = [("recorded casts, raid standing", d, layouts_from_pulls(by_diff[d])) for d in DIFFICULTIES
                if d in by_diff]
        sets.append(("RS formation (synthetic)", "25h", [formation_layout(25, p, s) for p in (0, 1) for s in range(4)]))
        table = []
        for label, diff, layouts in sets:
            if not layouts:
                continue
            for name, rule in (("current rule", CurrentRule()), ("stand still", stand_still)):
                m = evaluate(rule, layouts, runs=args.runs, seed=7, difficulty=diff)
                table.append({"layouts": label, "difficulty": diff, "n_layouts": len(layouts), "name": name,
                              **m.as_dict()})
                print(json.dumps(table[-1], default=float))
        _dump(data / "halion_compare.json", {"note": "the current rule only: no optimiser runs before the fidelity "
                                                     "gate passes", "table": table, "left_out": left_out})
        return 0
    if args.command in HALION_GATED:
        print(f"{args.command}: not for the halion arena until its fidelity gate passes (--arena halion gate)",
              file=sys.stderr)
        return 2
    return 2


def _run(args, data: Path) -> int:
    if getattr(args, "arena", ARENAS[0]) == "halion":
        return _run_halion(args, data)
    if args.command == "extract":
        from .data import extract
        written = extract(data, mind_db=args.mind_db, log_path=args.log, log_year=args.log_year, move_db=args.move_db,
                          log_utc_offset_h=args.log_utc_offset)
        for k, v in written.items():
            print(f"{k}: {v}")
        return 0
    if args.command == "calibrate":
        from .fidelity import calibrate
        out = calibrate(data, runs=args.runs)
        _dump(data / "calibration.json", out)
        print(json.dumps({"best": out["best"], "offline_respond_p": out["offline_respond_p"]}, indent=1))
        return 0
    if args.command == "gate":
        from .fidelity import gate
        from .rules import load_current
        rule, _ = load_current(data)
        out = gate(rule, data, runs=args.runs)
        _dump(data / "fidelity.json", out)
        for name, c in out["checks"].items():
            mark = "ok  " if c["within"] else "FAIL"
            print(f"{mark} [{c['role']}] {name}: simulated {c['simulated']} measured {c['measured']} "
                  f"ratio {c['ratio']}")
        print(f"pulls dropped (boss cast list full): {len(out['dropped_pulls'])}; per-pull within 2x "
              f"(cast centres): {out['per_pull_within_2x']:.2f}")
        print("PASSED" if out["passed"] else "FAILED (kill: fidelity)")
        return 0 if out["passed"] else 1
    if args.command == "sweep":
        from .sweep import run_sweep
        out = run_sweep(data, generations=args.generations, population=args.population, runs=args.runs,
                        seed=args.seed)
        _dump(data / "sweep.json", out)
        print(json.dumps({"best": out["best"], "best_metrics": out["best_metrics"],
                          "current_metrics": out["current_metrics"]}, indent=1))
        return 0
    if args.command == "style":
        from .style import build_style
        out = build_style(data)
        print(json.dumps(out["summary"], indent=1))
        return 0
    if args.command == "train":
        from .ppo import train
        kw = {} if args.ent is None else {"ent_coef": args.ent}
        return train(data, lam=args.lam, seed=args.seed, iterations=args.iterations, envs=args.envs,
                     device=args.device, vram_gb=args.vram_gb, threads=args.threads, tag=args.tag, **kw)
    if args.command == "compare":
        from .compare import compare
        out = compare(data, runs=args.runs, policies=args.policies)
        _dump(data / "compare.json", out)
        print(json.dumps(out["table"], indent=1))
        print(json.dumps(out["verdict"], indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
