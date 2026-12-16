"""His movement style: his raid steps from the tap, a behaviour-cloned model of them, and a discriminator.

His tap (`move.db`) runs at 10 Hz while he moves, and his run speed need not be a bot's, so his steps are read on a bot's clock: while he moves, time is counted as the yards he covered at a bot's 7 yd/s; while he
stands, as real time. Leg lengths, turns per yard and pauses keep their real values; only his running is slowed to a
bot's speed. Every 0.25 s of that clock is one step in the policy's own alphabet (stand, or a move turned 0..315
degrees from his last heading), so the same steps train the style model and feed the discriminator.

The style model is a table: P(next step | last step's class, how long he has kept moving or standing). The
discriminator is a logistic regression on 4 s windows of steps; its AUC between his windows and a policy's is the
human-likeness score (0.5: indistinguishable; target 0.7 or less).
"""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path

import numpy as np

from . import arena as A
from . import policy_env as P

RAID_MAPS = (249, 533, 603, 615, 616, 624, 631, 649, 724)
COMBAT, EXCLUDE = 8192, 4096 | 65536 | 32768 | 512 | 256  # mounted, taxi, dead, flying, swimming
STAND_FRAC = 0.5  # a step shorter than half a bot's step is standing
WINDOW = 16
MAX_GAP_S = 2.0
TELEPORT_YD_S = 45.0


def his_runs(move_db: Path) -> list[np.ndarray]:
    """His combat runs on raid maps as positions every STEP_S of the bot clock; each array (T, 2), plus his facing at
    the start of each run in `facing`."""
    db = sqlite3.connect(Path(move_db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = db.execute(f"SELECT t, map, x, y, o, f FROM sample WHERE map IN ({','.join(map(str, RAID_MAPS))})"
                          " ORDER BY t").fetchall()
    finally:
        db.close()
    runs, cur, last = [], [], None
    for t, mp, x, y, o, f in rows:
        ok = (f & COMBAT) and not (f & EXCLUDE)
        if last is not None:
            gap = (t - last[0]) / 1000.0
            jump = math.hypot(x / 100 - last[2], y / 100 - last[3]) / max(gap, 1e-3)
            if not ok or mp != last[1] or gap > MAX_GAP_S or jump > TELEPORT_YD_S:
                if len(cur) > 1:
                    runs.append(cur)
                cur = []
        if ok:
            cur.append((t / 1000.0, x / 100.0, y / 100.0, o / 1000.0))
            last = (t, mp, x / 100.0, y / 100.0)
        else:
            last = None
    if len(cur) > 1:
        runs.append(cur)
    out = []
    for run in runs:
        arr = np.asarray(run)
        clock = [0.0]
        for (t0, x0, y0, _), (t1, x1, y1, _) in zip(run, run[1:]):
            d = math.hypot(x1 - x0, y1 - y0)
            clock.append(clock[-1] + (d / A.RUN_SPEED if d > 0.15 else t1 - t0))
        clock = np.asarray(clock)
        if clock[-1] < 2 * WINDOW * P.STEP_S:
            continue
        grid = np.arange(0.0, clock[-1], P.STEP_S)
        xy = np.stack([np.interp(grid, clock, arr[:, 1]), np.interp(grid, clock, arr[:, 2])], 1)
        out.append((xy, float(arr[0, 3])))
    return out


def classify(xy: np.ndarray, heading0: float) -> np.ndarray:
    """Positions every STEP_S -> step classes 0..8 (stand, or a move turned k*45 degrees from the last heading)."""
    d = np.diff(xy, axis=0)
    dist = np.hypot(d[:, 0], d[:, 1])
    out = np.zeros(len(d), dtype=np.int64)
    h = heading0
    for i in range(len(d)):
        if dist[i] < STAND_FRAC * A.RUN_SPEED * P.STEP_S:
            continue
        theta = math.atan2(d[i, 1], d[i, 0])
        turn = (theta - h + math.pi) % (2 * math.pi) - math.pi
        out[i] = 1 + int(round(turn / P.TURN)) % 8
        h = theta
    return out


def classify_batch(track: np.ndarray, alive: np.ndarray, heading0: np.ndarray | None = None) -> list[np.ndarray]:
    """A run's snapshots (T, B, N, 2) -> one step sequence per living body."""
    t, b, n, _ = track.shape
    h0 = np.zeros((b, n)) if heading0 is None else heading0
    return [classify(track[:, i, j, :], h0[i, j]) for i in range(b) for j in range(n) if alive[i, j]]


def contexts(seq: np.ndarray) -> np.ndarray:
    """Each step's context (the class and run length before it), as the environment computes it."""
    prev_cls, runlen = 0, 1
    out = np.zeros(len(seq), dtype=np.int64)
    for i, a in enumerate(seq):
        out[i] = prev_cls * 5 + int(P.bucket(np.asarray(runlen)))
        cls = 0 if a == 0 else (1 if a == 1 else 2)
        runlen = runlen + 1 if (cls > 0) == (prev_cls > 0) else 1
        prev_cls = cls
    return out


def fit_bc(seqs: list[np.ndarray], alpha: float = 0.5) -> np.ndarray:
    """log P(action | context), (N_CTX, N_ACT), with add-alpha smoothing."""
    counts = np.full((P.N_CTX, P.N_ACT), alpha)
    for s in seqs:
        np.add.at(counts, (contexts(s), s), 1.0)
    return np.log(counts / counts.sum(1, keepdims=True))


def window_features(seq: np.ndarray, window: int = WINDOW) -> np.ndarray:
    """Non-overlapping windows of a step sequence -> (W, 12) features."""
    feats = []
    for i in range(0, len(seq) - window + 1, window):
        w = seq[i:i + window]
        mv = w > 0
        turn = np.where(mv, (w - 1) % 8, -1)
        starts = int(np.sum(mv[1:] & ~mv[:-1]))
        stops = int(np.sum(~mv[1:] & mv[:-1]))
        runs, longest_move, longest_stand, cur, kind = [], 0, 0, 0, None
        for m in mv:
            if m == kind:
                cur += 1
            else:
                if kind:
                    runs.append(cur)
                cur, kind = 1, m
            if m:
                longest_move = max(longest_move, cur)
            else:
                longest_stand = max(longest_stand, cur)
        if kind:
            runs.append(cur)
        feats.append([np.mean(~mv), np.mean(turn == 0), np.mean((turn == 1) | (turn == 7)),
                      np.mean((turn == 2) | (turn == 6)), np.mean((turn == 3) | (turn == 5)), np.mean(turn == 4),
                      starts / window, stops / window, (np.mean(runs) if runs else 0) / window,
                      longest_stand / window, longest_move / window, float(mv.any())])
    return np.asarray(feats, dtype=float).reshape(-1, 12)


def _logreg(x: np.ndarray, y: np.ndarray, l2: float = 1e-2, iters: int = 400) -> np.ndarray:
    """L2 logistic regression by Newton steps; x already standardised with a bias column."""
    w = np.zeros(x.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(x @ w)))
        g = x.T @ (p - y) / len(y) + l2 * w
        h = (x * (p * (1 - p))[:, None]).T @ x / len(y) + l2 * np.eye(len(w))
        step = np.linalg.solve(h, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def auc_score(pos_scores: np.ndarray, neg_scores: np.ndarray) -> float:
    """P(score of a positive > score of a negative), ties counted half (Mann-Whitney)."""
    allv = np.concatenate([pos_scores, neg_scores])
    order = allv.argsort(kind="stable")
    ranks = np.empty(len(allv))
    sorted_v = allv[order]
    i = 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and sorted_v[j + 1] == sorted_v[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    rp = ranks[:len(pos_scores)].sum()
    n1, n0 = len(pos_scores), len(neg_scores)
    return float((rp - n1 * (n1 + 1) / 2) / (n1 * n0))


def discriminator_auc(his: np.ndarray, other: np.ndarray, seed: int = 0, folds: int = 5) -> float:
    """Cross-validated AUC of a logistic regression telling his windows (label 1) from another's (label 0); the two
    sets are subsampled to the same size."""
    rng = np.random.default_rng(seed)
    n = min(len(his), len(other))
    if n < 2 * folds:
        return float("nan")
    a = his[rng.choice(len(his), n, replace=False)]
    b = other[rng.choice(len(other), n, replace=False)]
    x = np.concatenate([a, b])
    y = np.concatenate([np.ones(n), np.zeros(n)])
    fold = rng.permutation(len(y)) % folds
    scores = np.zeros(len(y))
    for k in range(folds):
        tr, te = fold != k, fold == k
        mu, sd = x[tr].mean(0), x[tr].std(0) + 1e-6
        xt = np.c_[(x[tr] - mu) / sd, np.ones(tr.sum())]
        w = _logreg(xt, y[tr])
        scores[te] = np.c_[(x[te] - mu) / sd, np.ones(te.sum())] @ w
    return auc_score(scores[y == 1], scores[y == 0])


def build_style(data_dir: Path) -> dict:
    """His steps -> the style model (bc.npy) and his windows (his_windows.npy), with a summary."""
    data_dir = Path(data_dir)
    runs = his_runs(data_dir / "move.db")
    seqs = [classify(xy, h0) for xy, h0 in runs]
    bc = fit_bc(seqs)
    windows = np.concatenate([window_features(s) for s in seqs]) if seqs else np.zeros((0, 12))
    np.save(data_dir / "bc.npy", bc)
    np.save(data_dir / "his_windows.npy", windows)
    allsteps = np.concatenate(seqs) if seqs else np.zeros(0, dtype=np.int64)
    summary = {"runs": len(seqs), "steps": int(len(allsteps)), "minutes_bot_clock": len(allsteps) * P.STEP_S / 60,
               "windows": int(len(windows)), "stand_share": float(np.mean(allsteps == 0)) if len(allsteps) else None,
               "action_share": [round(float(np.mean(allsteps == a)), 4) for a in range(P.N_ACT)],
               "bc_entropy_bits": round(float(-(np.exp(bc) * bc).sum(1).mean() / math.log(2)), 3)}
    (data_dir / "style.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return {"summary": summary, "bc": bc, "windows": windows}


def load_style(data_dir: Path) -> tuple[np.ndarray, np.ndarray]:
    data_dir = Path(data_dir)
    return np.load(data_dir / "bc.npy"), np.load(data_dir / "his_windows.npy")
