"""The learning environment in numpy: the reference the batched Torch environment must match step for step.

Every member of a cast's layout is an agent of one shared policy. An episode starts 5 s before the effect lands
(time to spread out, or to fidget) and runs 16 s in 0.25 s decisions. Each decision is one of nine moves: stand, or
run for 0.25 s on a heading turned 0, 45, ..., 315 degrees from the agent's last heading. That alphabet is also how
his own steps are read from the tap, so the behaviour-cloned style model scores the policy's actions directly.

The observation is the agent's own: the effect once it may perceive it (the same engine floor as every rule), its
spot, its role, its last action and how long it has kept moving or standing, and its three nearest members.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import arena as A
from . import rules as R

STEP_S = 0.25
PRE_S = 5.0
STEPS = 64
N_ACT = 9
TURN = np.pi / 4
N_CTX = 15  # last action's class (stand, straight, turned) x run-length bucket (1, 2-3, 4-7, 8-15, 16+)
NEIGHBOURS = 3
OBS_DIM = 23 + 2 * NEIGHBOURS
AURA_FEATURE = 7  # the observation's "I hold the aura" column
W_DPS = 0.1  # reward weight of one second of DPS lost (moving, or out of range of one's spot) against one tick


def bucket(runlen: np.ndarray) -> np.ndarray:
    return (runlen >= 2).astype(np.int64) + (runlen >= 4) + (runlen >= 8) + (runlen >= 16)


def context(prev_cls: np.ndarray, runlen: np.ndarray) -> np.ndarray:
    return prev_cls * 5 + bucket(runlen)


def action_class(actions: np.ndarray) -> np.ndarray:
    """0 stand, 1 straight on, 2 turned."""
    return np.where(actions == 0, 0, np.where(actions == 1, 1, 2))


def _onehot(idx: np.ndarray, n: int) -> np.ndarray:
    return np.eye(n)[idx]


def observe(t: float, pos, anchor, role, alive, rel_center, vis, landing, end, aura, heading, prev_cls, runlen):
    """(B, N, OBS_DIM). rel_center: centre minus position (anything where not vis)."""
    c, s = np.cos(heading), np.sin(heading)

    def rot(v):
        return np.stack([v[..., 0] * c + v[..., 1] * s, -v[..., 0] * s + v[..., 1] * c], -1)

    visf = vis.astype(float)
    rel = np.where(vis[..., None], rel_center, 0.0)
    dist = np.hypot(rel[..., 0], rel[..., 1])
    arel = anchor - pos
    feats = [visf[..., None],
             rot(rel) / A.R_EFF,
             (np.minimum(dist / A.R_EFF, 3.0) * visf)[..., None],
             ((dist < A.R_EFF) & vis).astype(float)[..., None],
             (np.clip((t - landing[:, None]) / 10.0, 0.0, 1.2) * visf)[..., None],
             (np.clip((end[:, None] - t) / 10.0, 0.0, 1.2) * visf)[..., None],
             (aura & vis).astype(float)[..., None],  # its own debuff, behind the same perception floor
             np.clip(rot(arel) / 10.0, -3.0, 3.0),
             np.minimum(np.hypot(arel[..., 0], arel[..., 1]) / 10.0, 3.0)[..., None],
             _onehot(role, 4), _onehot(prev_cls, 3), _onehot(bucket(runlen), 5),
             _neighbours(pos, alive, rot)]
    return np.concatenate(feats, -1)


def _neighbours(pos, alive, rot):
    b, n = pos.shape[:2]
    d = pos[:, None, :, :] - pos[:, :, None, :]  # (B, i, j, 2): j relative to i
    dist = np.hypot(d[..., 0], d[..., 1]) + np.arange(n)[None, None, :] * 1e-6
    dist = np.where(np.eye(n, dtype=bool)[None] | ~alive[:, None, :], np.inf, dist)
    idx = np.argsort(dist, axis=-1, kind="stable")[..., :NEIGHBOURS]
    rel = np.take_along_axis(d, idx[..., None].repeat(2, -1), 2)  # (B, N, K, 2)
    ok = np.isfinite(np.take_along_axis(dist, idx, -1))
    out = []
    for k in range(NEIGHBOURS):
        v = np.clip(rot(rel[:, :, k, :]) / 10.0, -3.0, 3.0)
        out.append(np.where(ok[..., k, None], v, 0.0))
    return np.concatenate(out, -1)


@dataclass
class Pool:
    """Layouts as arrays, padded to MAX_AGENTS."""
    pos: np.ndarray    # (L, N, 2)
    role: np.ndarray   # (L, N)
    alive: np.ndarray  # (L, N)

    @classmethod
    def of(cls, layouts: list[A.Layout]) -> "Pool":
        pads = [lay.padded() for lay in layouts]
        return cls(np.stack([p.pos for p in pads]), np.stack([p.role for p in pads]),
                   np.stack([p.alive for p in pads]))


def draw(rng: np.random.Generator, pool: Pool, batch: int) -> dict:
    """Every random choice of a batch of episodes, made at reset: the rest is deterministic."""
    idx = rng.integers(0, len(pool.pos), batch)
    alive = pool.alive[idx]
    pick = np.array([rng.choice(np.flatnonzero(a)) for a in alive])
    center = pool.pos[idx, pick]  # a placeholder: it lands where the target stands at the landing
    clocks = A.sample_clocks(rng, batch).shifted(rng.uniform(0.0, STEP_S, batch))
    n = pool.pos.shape[1]
    perceive = clocks.landing[:, None] + R.perceive_times(rng, (batch, n))
    heading = rng.uniform(0.0, 2 * np.pi, (batch, n))
    return {"pos": pool.pos[idx], "role": pool.role[idx], "alive": alive, "center": center, "target": pick,
            "updates": clocks.updates, "ticks": clocks.ticks, "end": clocks.end, "landing": clocks.landing,
            "perceive": perceive, "heading": heading}


class PolicyEnv:
    """Batched numpy episodes on the arena's reference step."""

    def __init__(self, w_dps: float = W_DPS):
        self.w_dps = w_dps

    def reset(self, d: dict) -> np.ndarray:
        clocks = A.Clocks(d["updates"].copy(), d["ticks"].copy(), d["end"].copy(), d["landing"].copy())
        self.state = A.state_from_arrays(d["pos"], d["role"], d["alive"], d["center"], clocks, t0=-PRE_S,
                                         targets=d["target"])
        self.perceive = d["perceive"].copy()
        self.heading = d["heading"].astype(float).copy()
        b, n = self.heading.shape
        self.prev_cls = np.zeros((b, n), dtype=np.int64)
        self.runlen = np.ones((b, n), dtype=np.int64)
        self.steps = 0
        return self.observe()

    def visible(self) -> np.ndarray:
        st = self.state
        on = (st.t >= st.clocks.landing) & (st.t < st.clocks.end)
        return on[:, None] & (st.t >= self.perceive) & st.alive

    def observe(self) -> np.ndarray:
        st = self.state
        return observe(st.t, st.pos, st.anchor, st.role, st.alive, st.center[:, None, :] - st.pos, self.visible(),
                       st.clocks.landing, st.clocks.end, st.aura, self.heading, self.prev_cls, self.runlen)

    def context(self) -> np.ndarray:
        return context(self.prev_cls, self.runlen)

    def step(self, actions: np.ndarray):
        """actions (B, N) in 0..8 -> obs, env reward (B, N), ticks taken (B, N), done."""
        st = self.state
        actions = np.asarray(actions, dtype=np.int64)
        moving = (actions > 0) & st.alive
        heading = np.where(moving, self.heading + (actions - 1) * TURN, self.heading)
        vel = A.RUN_SPEED * np.stack([np.cos(heading), np.sin(heading)], -1) * moving[..., None]
        taken = A.advance(st, vel, STEP_S, record=False)
        off = st.pos - st.anchor
        away = np.hypot(off[..., 0], off[..., 1]) > A.IN_RANGE_YD[st.role]
        dps = (moving.astype(float) + away) * STEP_S
        reward = np.where(st.alive, -taken - self.w_dps * dps, 0.0)
        cls = action_class(actions)
        same = (cls > 0) == (self.prev_cls > 0)
        self.runlen = np.where(same, self.runlen + 1, 1)
        self.prev_cls = cls
        self.heading = np.mod(heading, 2 * np.pi)
        self.steps += 1
        return self.observe(), reward, taken, self.steps >= STEPS


class MLPPolicy:
    """The trained policy's forward pass in numpy (tanh MLP), for the common evaluator and for distillation."""

    def __init__(self, weights: dict):
        self.layers = []
        i = 0
        while f"pi.{i}.weight" in weights:
            self.layers.append((np.asarray(weights[f"pi.{i}.weight"]), np.asarray(weights[f"pi.{i}.bias"])))
            i += 2

    def logits(self, obs: np.ndarray) -> np.ndarray:
        x = obs
        for k, (w, b) in enumerate(self.layers):
            x = x @ w.T + b
            if k < len(self.layers) - 1:
                x = np.tanh(x)
        return x


class PolicyController:
    """Runs a policy inside rules.run_batch: decides every STEP_S from the run's start, holds its move between."""

    def __init__(self, policy: MLPPolicy, seed: int = 0, greedy: bool = False):
        self.policy = policy
        self.seed = seed
        self.greedy = greedy

    def reset(self, view: R.View, rng: np.random.Generator) -> None:
        b, n = view.role.shape
        self.rng = np.random.default_rng(self.seed)
        self.heading = self.rng.uniform(0.0, 2 * np.pi, (b, n))
        self.prev_cls = np.zeros((b, n), dtype=np.int64)
        self.runlen = np.ones((b, n), dtype=np.int64)
        self.vel = np.zeros((b, n, 2))
        self.t_next = view.t
        self.actions = []

    def __call__(self, view: R.View) -> np.ndarray:
        if view.t >= self.t_next - 1e-9:
            self.t_next += STEP_S
            obs = observe(view.t, view.pos, view.anchor, view.role, view.alive, -np.nan_to_num(view.to_center),
                          view.visible, view.landing, view.end, view.aura, self.heading, self.prev_cls, self.runlen)
            logits = self.policy.logits(obs)
            if self.greedy:
                act = np.argmax(logits, -1)
            else:
                p = np.exp(logits - logits.max(-1, keepdims=True))
                p /= p.sum(-1, keepdims=True)
                u = self.rng.random(p.shape[:-1] + (1,))
                act = np.minimum((np.cumsum(p, -1) < u).sum(-1), N_ACT - 1)
            act = np.where(view.alive, act, 0)
            moving = act > 0
            self.heading = np.mod(np.where(moving, self.heading + (act - 1) * TURN, self.heading), 2 * np.pi)
            self.vel = A.RUN_SPEED * np.stack([np.cos(self.heading), np.sin(self.heading)], -1) * moving[..., None]
            cls = action_class(act)
            self.runlen = np.where((cls > 0) == (self.prev_cls > 0), self.runlen + 1, 1)
            self.prev_cls = cls
            self.actions.append(act)
        return self.vel
