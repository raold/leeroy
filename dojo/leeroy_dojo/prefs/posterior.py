"""The preference posterior over knob settings, for reading a finished session. Needs the ``prefs`` extra (torch, botorch).

Uses optuna-dashboard's own preferential GP (Matern 3/2, ARD, EP fit) so the report sees what the sampler saw.
Settings enter as unit-cube coordinates.
"""

from __future__ import annotations

import random

from .knobs import DEFAULTS, KNOBS, Setting, from_unit, to_unit


def _gp(dims: int):
    import gpytorch
    import torch
    from optuna_dashboard.preferential.samplers.gp import _PreferentialGP

    kernel = gpytorch.kernels.MaternKernel(
        nu=1.5, ard_num_dims=dims, lengthscale_prior=gpytorch.priors.GammaPrior(5.0, 10.0),
        lengthscale_constraint=gpytorch.constraints.GreaterThan(0.0, transform=torch.exp,
                                                                 inv_transform=torch.log))
    return _PreferentialGP(kernel=kernel, noise_prior=gpytorch.priors.GammaPrior(5.0, 50.0), dims=dims)


class Posterior:
    """Mean utility over settings, averaged over a few posterior draws. params: setting per trial number."""

    def __init__(self, params: dict[int, Setting], prefs: list[tuple[int, int]], draws: int = 8, seed: int = 0):
        import numpy as np
        import torch

        torch.set_num_threads(2)
        used = sorted({t for p in prefs for t in p})
        if len(used) < 2 or not prefs:
            raise ValueError("need at least one decided comparison")
        index = {t: i for i, t in enumerate(used)}
        self._x = torch.tensor(np.array([to_unit(params[t]) for t in used]), dtype=torch.float64)
        pref = torch.tensor([[index[b], index[w]] for b, w in prefs], dtype=torch.int32)
        gp = _gp(len(KNOBS))
        self._samples = []
        with torch.random.fork_rng():
            torch.manual_seed(seed)
            for _ in range(draws):
                self._samples.append(gp.sample_gp(self._x, pref))
        self._torch = torch

    def mean(self, settings: list[Setting]) -> list[float]:
        torch = self._torch
        q = torch.tensor([to_unit(s) for s in settings], dtype=torch.float64)[:, None, :]
        with torch.no_grad():
            m = sum(s.posterior(q).mean.reshape(len(settings)) for s in self._samples) / len(self._samples)
        return [float(v) for v in m]

    def best(self, n: int = 4000, seed: int = 1) -> tuple[Setting, float, float]:
        """(setting, its mean, the defaults' mean): the best of n quasi-random points, the defaults included."""
        rng = random.Random(seed)
        cand = [DEFAULTS] + [from_unit([rng.random() for _ in KNOBS]) for _ in range(n)]
        vals = self.mean(cand)
        i = max(range(len(cand)), key=vals.__getitem__)
        return cand[i], vals[i], vals[0]


def cv_splits(prefs: list[tuple[int, int]], orig: dict[int, int] | None = None, folds: int = 5, seed: int = 3):
    """[(train, test)] comparison lists. A held-out pair's settings (a repeat counts as its original) appear in no
    training comparison, so nothing is predicted from a copy of itself."""
    orig = orig or {}

    def root(t):
        return orig.get(t, t)

    rng = random.Random(seed)
    idx = list(range(len(prefs)))
    rng.shuffle(idx)
    out = []
    for f in range(folds):
        test = [i for k, i in enumerate(idx) if k % folds == f]
        held = {root(t) for i in test for t in prefs[i]}
        train = [prefs[i] for i in range(len(prefs)) if root(prefs[i][0]) not in held and root(prefs[i][1]) not in held]
        out.append((train, [prefs[i] for i in test]))
    return out


def cv_accuracy(params: dict[int, Setting], prefs: list[tuple[int, int]], orig: dict[int, int] | None = None,
                folds: int = 5, seed: int = 3) -> dict:
    """Held-out pair order from `cv_splits`. 0.5 is chance."""
    right = total = 0
    for f, (train, test) in enumerate(cv_splits(prefs, orig, folds, seed)):
        if len(train) < 3:
            continue
        try:
            post = Posterior(params, train, draws=4, seed=f)
        except ValueError:
            continue
        for b, w in test:
            mb, mw = post.mean([params[b], params[w]])
            total += 1
            right += mb > mw
    return {"held_out": total, "correct": right, "rate": right / total if total else None,
            "note": "held-out trials, and their repeats, are never in the training comparisons"}
