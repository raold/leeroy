"""The learning environment as batched tensors (thousands of episodes at once, on the GPU when there is one).

A line-for-line port of policy_env.PolicyEnv and arena.advance; tests hold it to the numpy reference on the same
reset and actions. Torch is optional: only the trainer imports this module.
"""

from __future__ import annotations

import math

import numpy as np
import torch

from . import arena as A
from . import policy_env as P
from . import rules as R


class TorchEnv:
    def __init__(self, pool: P.Pool, device: str | torch.device = "cpu", dtype: torch.dtype = torch.float32,
                 w_dps: float = P.W_DPS):
        self.device = torch.device(device)
        self.dtype = dtype
        self.w_dps = w_dps
        self.pool_pos = torch.as_tensor(pool.pos, dtype=dtype, device=self.device)
        self.pool_role = torch.as_tensor(pool.role, dtype=torch.long, device=self.device)
        self.pool_alive = torch.as_tensor(pool.alive, dtype=torch.bool, device=self.device)
        self.in_range = torch.as_tensor(A.IN_RANGE_YD, dtype=dtype, device=self.device)
        self.n = pool.pos.shape[1]

    def _t(self, x, dtype=None):
        return torch.as_tensor(np.asarray(x), dtype=dtype or self.dtype, device=self.device)

    def load(self, d: dict) -> torch.Tensor:
        """Reset from a numpy draw (policy_env.draw): the path the equivalence test takes."""
        s = {"pos": self._t(d["pos"]), "role": self._t(d["role"], torch.long), "alive": self._t(d["alive"], torch.bool),
             "center": self._t(d["center"]), "target": self._t(d["target"], torch.long),
             "updates": self._t(d["updates"]), "ticks": self._t(d["ticks"]),
             "end": self._t(d["end"]), "landing": self._t(d["landing"]), "perceive": self._t(d["perceive"]),
             "heading": self._t(d["heading"])}
        return self._start(s)

    def reset(self, batch: int, gen: torch.Generator) -> torch.Tensor:
        """Reset on the device with the same distributions as policy_env.draw."""
        dev, dt = self.device, self.dtype

        def rand(*shape):
            return torch.rand(*shape, generator=gen, device=dev, dtype=dt)

        idx = torch.randint(0, len(self.pool_pos), (batch,), generator=gen, device=dev)
        alive = self.pool_alive[idx]
        pick = torch.multinomial(alive.to(dt), 1, generator=gen)[:, 0]
        pos = self.pool_pos[idx]
        center = pos[torch.arange(batch, device=dev), pick]
        # arena.sample_clocks, then shifted
        d = A.DIFFS_S[0] + (A.DIFFS_S[1] - A.DIFFS_S[0]) * rand(batch)
        first = rand(batch) * d + 0.01
        jitter = (rand(batch, A.TICKS - 1) - 0.5) * d[:, None] * 0.5
        later = torch.arange(1, A.TICKS, device=dev, dtype=dt)[None] + jitter
        ticks = torch.cat([first[:, None], later], 1)
        end = torch.clamp(ticks[:, -1], min=A.DURATION) + 0.005
        slots = int(math.ceil(A.DURATION / A.TARGET_MAP_INTERVAL)) + 2
        gaps = A.TARGET_MAP_INTERVAL + rand(batch, slots) * d[:, None]
        updates = torch.cat([torch.zeros(batch, 1, device=dev, dtype=dt), torch.cumsum(gaps, 1)], 1)
        inf = torch.tensor(float("inf"), device=dev, dtype=dt)
        updates = torch.where(updates < end[:, None] - A.MAX_STEP_S, updates, inf)
        updates = torch.sort(torch.cat([updates, end[:, None]], 1), 1).values
        ticks = torch.where(ticks <= end[:, None], ticks, inf)
        shift = rand(batch) * P.STEP_S
        updates, ticks, end = updates + shift[:, None], ticks + shift[:, None], end + shift
        perceive = shift[:, None] + R.PERCEIVE_FLOOR_S + R.PERCEIVE_SPREAD_S * rand(batch, self.n)
        heading = rand(batch, self.n) * (2 * math.pi)
        return self._start({"pos": pos, "role": self.pool_role[idx], "alive": alive, "center": center, "target": pick,
                            "updates": updates, "ticks": ticks, "end": end, "landing": shift, "perceive": perceive,
                            "heading": heading})

    def _start(self, s: dict) -> torch.Tensor:
        self.s = s
        b, n = s["role"].shape
        s["anchor"] = s["pos"].clone()
        s["aura"] = torch.zeros(b, n, dtype=torch.bool, device=self.device)
        s["hits"] = torch.zeros(b, n, dtype=self.dtype, device=self.device)
        s["inside_s"] = torch.zeros_like(s["hits"])
        s["moving_s"] = torch.zeros_like(s["hits"])
        s["away_s"] = torch.zeros_like(s["hits"])
        s["u_idx"] = torch.zeros(b, dtype=torch.long, device=self.device)
        s["k_idx"] = torch.zeros(b, dtype=torch.long, device=self.device)
        s["prev_cls"] = torch.zeros(b, n, dtype=torch.long, device=self.device)
        s["runlen"] = torch.ones(b, n, dtype=torch.long, device=self.device)
        self.t = -P.PRE_S
        self.steps = 0
        return self.observe()

    # --- the arena's step ---------------------------------------------------------------------------------------

    def _advance(self, vel: torch.Tensor, dt: float) -> torch.Tensor:
        s = self.s
        t0, t1 = self.t, self.t + dt
        lands = (s["landing"] >= t0) & (s["landing"] < t1)
        if bool(lands.any()):
            rows = torch.arange(len(lands), device=self.device)
            at = s["pos"][rows, s["target"]] + vel[rows, s["target"]] * (s["landing"] - t0)[:, None]
            s["center"] = torch.where(lands[:, None], at, s["center"])
        nu, nk = s["updates"].shape[1], s["ticks"].shape[1]
        inf = torch.tensor(float("inf"), device=self.device, dtype=self.dtype)
        u = s["updates"].gather(1, s["u_idx"].clamp(max=nu - 1)[:, None])[:, 0]
        u = torch.where(s["u_idx"] < nu, u, inf)
        k = s["ticks"].gather(1, s["k_idx"].clamp(max=nk - 1)[:, None])[:, 0]
        k = torch.where(s["k_idx"] < nk, k, inf)
        has_u = u < t1
        has_k = k < t1
        tick_first = has_k & (~has_u | (k < u))
        old = s["aura"]
        hit_a = tick_first[:, None] & old
        lead = torch.where(has_u, u - t0, torch.zeros_like(u))
        pu = s["pos"] + vel * lead[:, None, None]
        rel = pu - s["center"][:, None, :]
        inside = torch.hypot(rel[..., 0], rel[..., 1]) < A.R_EFF
        live = (u < s["end"])[:, None]
        new = torch.where(has_u[:, None], inside & live & s["alive"], old)
        hit_c = (has_k & ~tick_first)[:, None] & new
        taken = (hit_a | hit_c).to(self.dtype)
        held = torch.where(has_u, u - t0, torch.full_like(u, dt))[:, None]
        s["inside_s"] += old.to(self.dtype) * held + new.to(self.dtype) * (dt - held)
        s["hits"] += taken
        s["pos"] = s["pos"] + vel * dt
        s["aura"] = new
        s["u_idx"] = s["u_idx"] + has_u.long()
        s["k_idx"] = s["k_idx"] + has_k.long()
        self.t = t1
        return taken

    # --- the policy's view ----------------------------------------------------------------------------------------

    def visible(self) -> torch.Tensor:
        s = self.s
        on = (self.t >= s["landing"]) & (self.t < s["end"])
        return on[:, None] & (self.t >= s["perceive"]) & s["alive"]

    def context(self) -> torch.Tensor:
        return self.s["prev_cls"] * 5 + self._bucket(self.s["runlen"])

    @staticmethod
    def _bucket(runlen):
        return (runlen >= 2).long() + (runlen >= 4).long() + (runlen >= 8).long() + (runlen >= 16).long()

    def observe(self) -> torch.Tensor:
        s = self.s
        h = s["heading"]
        c, sn = torch.cos(h), torch.sin(h)

        def rot(v):
            return torch.stack([v[..., 0] * c + v[..., 1] * sn, -v[..., 0] * sn + v[..., 1] * c], -1)

        vis = self.visible()
        visf = vis.to(self.dtype)
        rel = torch.where(vis[..., None], s["center"][:, None, :] - s["pos"], torch.zeros_like(s["pos"]))
        dist = torch.hypot(rel[..., 0], rel[..., 1])
        arel = s["anchor"] - s["pos"]
        eye4, eye3, eye5 = (torch.eye(k, device=self.device, dtype=self.dtype) for k in (4, 3, 5))
        feats = [visf[..., None], rot(rel) / A.R_EFF, (torch.clamp(dist / A.R_EFF, max=3.0) * visf)[..., None],
                 ((dist < A.R_EFF) & vis).to(self.dtype)[..., None],
                 (torch.clamp((self.t - s["landing"][:, None]) / 10.0, 0.0, 1.2) * visf)[..., None],
                 (torch.clamp((s["end"][:, None] - self.t) / 10.0, 0.0, 1.2) * visf)[..., None],
                 (s["aura"] & s["alive"]).to(self.dtype)[..., None],
                 torch.clamp(rot(arel) / 10.0, -3.0, 3.0),
                 torch.clamp(torch.hypot(arel[..., 0], arel[..., 1]) / 10.0, max=3.0)[..., None],
                 eye4[s["role"]], eye3[s["prev_cls"]], eye5[self._bucket(s["runlen"])],
                 self._neighbours(rot)]
        return torch.cat(feats, -1)

    def _neighbours(self, rot) -> torch.Tensor:
        s = self.s
        pos, alive = s["pos"], s["alive"]
        n = pos.shape[1]
        d = pos[:, None, :, :] - pos[:, :, None, :]
        order = torch.arange(n, device=self.device, dtype=self.dtype)[None, None] * 1e-6  # ties broken as numpy does
        dist = torch.hypot(d[..., 0], d[..., 1]) + order
        eye = torch.eye(n, dtype=torch.bool, device=self.device)[None]
        dist = torch.where(eye | ~alive[:, None, :], torch.full_like(dist, float("inf")), dist)
        vals, idx = torch.topk(dist, P.NEIGHBOURS, dim=-1, largest=False, sorted=True)
        rel = torch.gather(d, 2, idx[..., None].expand(*idx.shape, 2))
        ok = torch.isfinite(vals)
        out = []
        for j in range(P.NEIGHBOURS):
            v = torch.clamp(rot(rel[:, :, j, :]) / 10.0, -3.0, 3.0)
            out.append(torch.where(ok[..., j, None], v, torch.zeros_like(v)))
        return torch.cat(out, -1)

    def step(self, actions: torch.Tensor):
        s = self.s
        actions = actions.long()
        moving = (actions > 0) & s["alive"]
        heading = torch.where(moving, s["heading"] + (actions - 1).to(self.dtype) * P.TURN, s["heading"])
        vel = A.RUN_SPEED * torch.stack([torch.cos(heading), torch.sin(heading)], -1) * moving[..., None].to(self.dtype)
        taken = self._advance(vel, P.STEP_S)
        off = s["pos"] - s["anchor"]
        away = torch.hypot(off[..., 0], off[..., 1]) > self.in_range[s["role"]]
        dps = (moving.to(self.dtype) + away.to(self.dtype)) * P.STEP_S
        s["moving_s"] += moving.to(self.dtype) * P.STEP_S
        s["away_s"] += away.to(self.dtype) * P.STEP_S
        reward = torch.where(s["alive"], -taken - self.w_dps * dps, torch.zeros_like(taken))
        cls = torch.where(actions == 0, 0, torch.where(actions == 1, 1, 2))
        same = (cls > 0) == (s["prev_cls"] > 0)
        s["runlen"] = torch.where(same, s["runlen"] + 1, torch.ones_like(s["runlen"]))
        s["prev_cls"] = cls
        s["heading"] = torch.remainder(heading, 2 * math.pi)
        self.steps += 1
        return self.observe(), reward, taken, self.steps >= P.STEPS
