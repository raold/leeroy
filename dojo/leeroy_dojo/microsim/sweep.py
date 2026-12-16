"""X2: the baseline optimiser, CMA-ES over the current rule's constants on the common evaluator.

The objective is the environment's own reward without the style term: ticks per member and cast plus W_DPS per
second of DPS lost. Every candidate sees the same targets and clocks (common random numbers), so differences are the
rule's. The engine's perception floor is not a constant of the rule and stays put.
"""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import arena as A
from . import fidelity as F
from . import policy_env as P
from . import rules as R

# name, low, high: the box CMA-ES searches, in the rule's own units
SPACE = [("extra_s", 0.0, 1.0), ("extra_spread_s", 0.0, 1.0), ("lock", 0.0, 1.0), ("margin", 0.0, 6.0),
         ("leak_p", 0.0, 0.5), ("disperse_yd", 0.0, 12.0)]


def decode(x: np.ndarray, base: R.CurrentRule) -> R.CurrentRule:
    v = {name: lo + float(np.clip(xi, 0, 1)) * (hi - lo) for xi, (name, lo, hi) in zip(x, SPACE)}
    lock = v.pop("lock")
    return replace(base, lock_p=(0.0, lock, 0.0, lock), **v)


def encode(rule: R.CurrentRule) -> np.ndarray:
    v = {"extra_s": rule.extra_s, "extra_spread_s": rule.extra_spread_s, "lock": rule.lock_p[1],
         "margin": rule.margin, "leak_p": rule.leak_p, "disperse_yd": rule.disperse_yd}
    return np.array([(v[name] - lo) / (hi - lo) for name, lo, hi in SPACE])


def objective(m: R.Metrics) -> float:
    return m.hits_per_member_cast + P.W_DPS * m.dps_loss_s_per_member_cast


def cma_es(f, x0: np.ndarray, sigma: float, generations: int, population: int, seed: int, log=print):
    """A plain (mu/mu_w, lambda) CMA-ES (Hansen's tutorial) on [0, 1]^d, candidates clipped to the box."""
    rng = np.random.default_rng(seed)
    d = len(x0)
    mu = population // 2
    w = np.log(mu + 0.5) - np.log(np.arange(1, mu + 1))
    w /= w.sum()
    mueff = 1 / np.sum(w ** 2)
    cc = (4 + mueff / d) / (d + 4 + 2 * mueff / d)
    cs = (mueff + 2) / (d + mueff + 5)
    c1 = 2 / ((d + 1.3) ** 2 + mueff)
    cmu = min(1 - c1, 2 * (mueff - 2 + 1 / mueff) / ((d + 2) ** 2 + mueff))
    damps = 1 + 2 * max(0, math.sqrt((mueff - 1) / (d + 1)) - 1) + cs
    chi = math.sqrt(d) * (1 - 1 / (4 * d) + 1 / (21 * d * d))
    m, C, pc, ps = x0.copy(), np.eye(d), np.zeros(d), np.zeros(d)
    best = (math.inf, x0.copy())
    history = []
    for g in range(generations):
        evals, Bm = np.linalg.eigh(C)
        D = np.sqrt(np.maximum(evals, 1e-20))
        z = rng.normal(size=(population, d))
        y = z @ (Bm * D).T
        x = np.clip(m + sigma * y, 0, 1)
        y = (x - m) / sigma
        fx = np.array([f(xi) for xi in x])
        order = np.argsort(fx)
        if fx[order[0]] < best[0]:
            best = (float(fx[order[0]]), x[order[0]].copy())
        history.append({"generation": g, "best": float(fx[order[0]]), "median": float(np.median(fx)),
                        "sigma": float(sigma)})
        log(f"cma gen {g}: best {fx[order[0]]:.4f} median {np.median(fx):.4f} sigma {sigma:.3f}")
        yw = w @ y[order[:mu]]
        m = m + sigma * yw
        cinv = Bm @ np.diag(1 / D) @ Bm.T
        ps = (1 - cs) * ps + math.sqrt(cs * (2 - cs) * mueff) * cinv @ yw
        hsig = np.linalg.norm(ps) / math.sqrt(1 - (1 - cs) ** (2 * (g + 1))) / chi < 1.4 + 2 / (d + 1)
        pc = (1 - cc) * pc + hsig * math.sqrt(cc * (2 - cc) * mueff) * yw
        rank_mu = (y[order[:mu]].T * w) @ y[order[:mu]]
        C = (1 - c1 - cmu) * C + c1 * (np.outer(pc, pc) + (1 - hsig) * cc * (2 - cc) * C) + cmu * rank_mu
        sigma *= math.exp((cs / damps) * (np.linalg.norm(ps) / chi - 1))
        m = np.clip(m, 0, 1)
    return best, history


def run_sweep(data: Path, *, generations: int = 12, population: int = 12, runs: int = 24, seed: int = 0,
              log=print) -> dict:
    layouts = A.layouts_from_pulls(F.load_annotated(data))
    base, _ = R.load_current(data)
    cur = R.evaluate(base, layouts, runs=runs, seed=seed)

    def f(x):
        return objective(R.evaluate(decode(x, base), layouts, runs=runs, seed=seed))

    (fbest, xbest), history = cma_es(f, encode(base), 0.25, generations, population, seed, log=log)
    winner = decode(xbest, base)
    final = R.evaluate(winner, layouts, runs=runs * 2, seed=seed + 1)
    current = R.evaluate(base, layouts, runs=runs * 2, seed=seed + 1)
    return {"best": winner.params(), "best_objective": fbest, "best_metrics": final.as_dict(),
            "current_metrics": current.as_dict(), "current_objective_train": objective(cur), "history": history}


def load_winner(data: Path) -> R.CurrentRule | None:
    import json
    path = Path(data) / "sweep.json"
    if not path.exists():
        return None
    p = dict(json.loads(path.read_text(encoding="utf-8"))["best"])
    for k in ("lock_p", "leak_after"):
        p[k] = tuple(p[k])
    return R.CurrentRule(**p)
