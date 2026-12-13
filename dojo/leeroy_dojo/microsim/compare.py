"""Every optimiser on the common evaluator, and the human-likeness check, with the keep/kill verdict.

Rows: the bots' current rule (calibrated), the sweep winner (X2), standing still (a floor on movement), and every
trained policy (A8, one per lambda and seed). Each is run on the same layouts, targets and clocks; its bodies'
paths are read as steps exactly as his tap is, and a discriminator tells 4 s windows of them from his.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import arena as A
from . import fidelity as F
from . import policy_env as P
from . import rules as R
from . import style as S
from .sweep import load_winner, objective

MAX_BODIES = 6000


def body_steps(state: A.State, seed: int = 0) -> list[np.ndarray]:
    """Step sequences of up to MAX_BODIES living bots of a run, each read from its first move's heading."""
    track = state.track
    alive = state.alive
    rows, cols = np.nonzero(alive)
    rng = np.random.default_rng(seed)
    if len(rows) > MAX_BODIES:
        keep = rng.choice(len(rows), MAX_BODIES, replace=False)
        rows, cols = rows[keep], cols[keep]
    out = []
    for i, j in zip(rows, cols):
        xy = track[:, i, j, :]
        d = np.diff(xy, axis=0)
        moved = np.flatnonzero(np.hypot(d[:, 0], d[:, 1]) >= S.STAND_FRAC * A.RUN_SPEED * P.STEP_S)
        h0 = math.atan2(d[moved[0], 1], d[moved[0], 0]) if len(moved) else 0.0
        out.append(S.classify(xy, h0))
    return out


def policy_from(path: Path, seed: int = 0) -> P.PolicyController:
    w = dict(np.load(path))
    return P.PolicyController(P.MLPPolicy(w), seed=seed)


def evaluate_row(name: str, rule, layouts, his_windows, runs: int, seed: int) -> dict:
    m, st = R.evaluate(rule, layouts, runs=runs, seed=seed, trajectories=True)
    seqs = body_steps(st, seed)
    windows = np.concatenate([S.window_features(s) for s in seqs]) if seqs else np.zeros((0, 12))
    steps = np.concatenate(seqs) if seqs else np.zeros(0, dtype=np.int64)
    auc = S.discriminator_auc(his_windows, windows, seed=seed)
    # the same check on windows with any movement in them: standing is easy to match and dominates both sides
    auc_moving = S.discriminator_auc(his_windows[his_windows[:, 11] > 0], windows[windows[:, 11] > 0], seed=seed)
    return {"name": name, "objective": round(objective(m), 4), "hits_per_member_cast": round(m.hits_per_member_cast, 4),
            "hits_per_cast": round(m.hits_per_cast, 3), "hit_members_per_cast": round(m.hit_members_per_cast, 3),
            "inside_s_per_member_cast": round(m.inside_s_per_member_cast, 3),
            "stay_median_s": None if m.stay_median_s is None else round(m.stay_median_s, 3),
            "dps_loss_s_per_member_cast": round(m.dps_loss_s_per_member_cast, 3),
            "moving_s_per_member_cast": round(m.moving_s_per_member_cast, 3),
            "stand_share": round(float(np.mean(steps == 0)), 4) if len(steps) else None,
            "auc": None if math.isnan(auc) else round(auc, 4),
            "auc_moving_windows": None if math.isnan(auc_moving) else round(auc_moving, 4),
            "moving_window_share": round(float(np.mean(windows[:, 11] > 0)), 4) if len(windows) else None}


def compare(data: Path, *, runs: int = 64, policies: list[Path] | None = None, seed: int = 7, log=print) -> dict:
    data = Path(data)
    layouts = A.layouts_from_pulls(F.load_annotated(data))
    _, his_windows = S.load_style(data)
    current, _ = R.load_current(data)
    entries = [("current rule", current)]
    winner = load_winner(data)
    if winner is not None:
        entries.append(("sweep winner (X2)", winner))
    entries.append(("stand still", R.stand_still))
    if not policies:
        policies = sorted((data / "runs").glob("*/policy.npz"))
    for path in policies:
        entries.append((f"policy {Path(path).parent.name}", policy_from(path, seed)))
    table = []
    for name, rule in entries:
        row = evaluate_row(name, rule, layouts, his_windows, runs, seed)
        log(json.dumps(row))
        table.append(row)
    half = len(his_windows) // 2
    rng = np.random.default_rng(seed)
    perm = rng.permutation(len(his_windows))
    his_vs_his = S.discriminator_auc(his_windows[perm[:half]], his_windows[perm[half:]], seed=seed)
    verdict = keep_or_kill(data, table)
    return {"runs_per_layout": runs, "layouts": len(layouts), "his_windows": int(len(his_windows)),
            "his_vs_his_auc": round(his_vs_his, 4), "table": table, "verdict": verdict}


def keep_or_kill(data: Path, table: list[dict]) -> dict:
    fid_path = Path(data) / "fidelity.json"
    fidelity_ok = json.loads(fid_path.read_text(encoding="utf-8"))["passed"] if fid_path.exists() else None
    by = {r["name"]: r for r in table}
    cur = by.get("current rule")
    sweep = by.get("sweep winner (X2)")
    rl = [r for r in table if r["name"].startswith("policy ")]
    out = {"fidelity_passed": fidelity_ok, "policies": len(rl)}
    if not rl or cur is None:
        out["verdict"] = "incomplete"
        return out
    best = min(rl, key=lambda r: r["hits_per_member_cast"])
    aucs = [r["auc"] for r in rl if r["auc"] is not None]
    out.update({
        "best_policy": best["name"], "best_policy_hits": best["hits_per_member_cast"],
        "current_hits": cur["hits_per_member_cast"],
        "sweep_hits": None if sweep is None else sweep["hits_per_member_cast"],
        "best_vs_current": round(best["hits_per_member_cast"] / cur["hits_per_member_cast"], 4),
        "min_auc": min(aucs) if aucs else None, "max_auc": max(aucs) if aucs else None,
        "policies_beating_sweep_on_hits": [
            r["name"] for r in rl if sweep is None or r["hits_per_member_cast"] < sweep["hits_per_member_cast"]],
        "policies_auc_le_0_7": [r["name"] for r in rl if r["auc"] is not None and r["auc"] <= 0.7],
        # The brief's AUC is over every 4 s window, mostly standing on both sides: a body that never moves scores
        # about 0.72, so the baseline and the moving-window AUC are reported beside it.
        "stand_still_auc": by["stand still"]["auc"] if "stand still" in by else None,
        "current_auc": cur["auc"],
        "moving_window_auc": {r["name"]: r.get("auc_moving_windows") for r in rl},
        "policies_moving_auc_le_0_7": [r["name"] for r in rl
                                       if r.get("auc_moving_windows") is not None and r["auc_moving_windows"] <= 0.7]})
    # KEEP needs one policy that meets every condition at once: no more hits than the sweep, at least 30% fewer than
    # the current rule, and AUC <= 0.7 (with the fidelity gate passed).
    def keeps(r):
        return ((sweep is None or r["hits_per_member_cast"] <= sweep["hits_per_member_cast"])
                and r["hits_per_member_cast"] <= 0.7 * cur["hits_per_member_cast"]
                and r["auc"] is not None and r["auc"] <= 0.7)

    out["policies_meeting_every_keep_condition"] = [r["name"] for r in rl if keeps(r)]
    keep = fidelity_ok is True and bool(out["policies_meeting_every_keep_condition"])
    kill = (fidelity_ok is False or (aucs and min(aucs) > 0.9) or not out["policies_beating_sweep_on_hits"])
    out["verdict"] = "KEEP" if keep else ("KILL" if kill else "neither (inconclusive)")
    return out
