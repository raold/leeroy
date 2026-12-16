"""Rules that move bodies in the arena, the bots' current response among them, and the shared evaluator.

A rule is any callable `rule(view) -> velocity`, with velocity a (B, N, 2) array in yards a second (capped at the
run speed). It may keep state; if it has `reset(view, rng)`, the evaluator calls it before each batch. The view
shows a member the effect only once the engine lets it perceive it (`visible`): the bots' AI acts on its own update,
`ReactDelay` 100 ms plus `guid % 201` ms (PlayerbotAI::GetReactDelay), so no rule can answer sooner. This is the
hook for an LLM program-search loop (A5): `evaluate(rule)` returns the same metrics for any rule.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

from . import arena as A

PERCEIVE_FLOOR_S = 0.10
PERCEIVE_SPREAD_S = 0.20
DT = 0.05
PRE_S = 0.0
EVAL_PRE_S = 5.0  # the common evaluator starts 5 s before the landing: time to spread out, or to fidget
TAIL_S = 0.6  # run past the end so returning bodies are counted


@dataclass
class View:
    t: float
    dt: float
    pos: np.ndarray        # (B, N, 2)
    anchor: np.ndarray     # (B, N, 2)
    role: np.ndarray       # (B, N)
    alive: np.ndarray      # (B, N)
    visible: np.ndarray    # (B, N) the member perceives the effect (and it is still there)
    to_center: np.ndarray  # (B, N, 2) member minus centre; nan where not visible
    aura: np.ndarray       # (B, N) holds the aura now
    perceive_at: np.ndarray  # (B, N) when this member first perceives it
    end: np.ndarray        # (B,) when the effect ends (a bot sees the remaining duration)
    landing: np.ndarray    # (B,) when it landed (a bot sees the elapsed duration once it perceives it)


def make_view(state: A.State, perceive_at: np.ndarray, dt: float) -> View:
    on = (state.t >= state.clocks.landing) & (state.t < state.clocks.end)
    visible = on[:, None] & (state.t >= perceive_at) & state.alive
    rel = state.pos - state.center[:, None, :]
    return View(state.t, dt, state.pos, state.anchor, state.role, state.alive, visible,
                np.where(visible[..., None], rel, np.nan), state.aura, perceive_at, state.clocks.end,
                state.clocks.landing)


def toward(pos: np.ndarray, goal: np.ndarray, speed: float, dt: float) -> np.ndarray:
    """Velocity that walks to goal at speed and stops on it."""
    d = goal - pos
    n = np.hypot(d[..., 0], d[..., 1])
    step = np.minimum(speed, n / dt)
    return np.where(n[..., None] > 1e-6, d / np.maximum(n, 1e-9)[..., None] * step[..., None], 0.0)


@dataclass
class CurrentRule:
    """The bots' present answer to Death and Decay, with its constants exposed.

    Read from mod-leeroy (MechanicJob/LeeroyMechanicPolicy, HazardJob) and playerbots' avoid aoe:
    - on the cast the responder binds its members; each acts on its next AI update (the evaluator's perception), plus
      `extra_s` more (the trigger's place in the bot's queue, a hazard snapshot from the world tick), and a caster
      that is mid-cast may finish first (`lock_p` per role, up to `lock_s`);
    - a member inside walks straight out along the radius to the effect's reach plus `margin` (MechanicSpots'
      DirectExit: reach + kMechanicMarginYards + 0.1 = 3.1 yd beyond the 8 yd radius, so 11.1 yd from the centre);
    - then the mechanic guard refuses ordinary moves back into the area until it ends; with `leak_p` a member walks
      back to its spot anyway (a stock or follow move the guard does not see) after `leak_after` seconds, and is
      moved out again once noticed;
    - `respond_p` is the chance the raid's responder is on for a cast at all (an offline raid's bodies held by a
      camp or fence skip whole casts), `member_p` each bound member's;
    - `disperse_yd`: playerbots' combat formation "disperse" (CombatFormationMoveAction), off live (-1): when on, an
      idle caster steps away from a member nearer than this, within its range of its spot. Not calibrated (off in
      every recorded pull); a constant the sweep may turn on.
    """
    extra_s: float = 0.25
    extra_spread_s: float = 0.25
    lock_p: tuple[float, float, float, float] = (0.0, 0.4, 0.0, 0.4)  # tank, healer, melee, ranged
    lock_s: float = 1.2
    margin: float = 1.6
    respond_p: float = 1.0
    member_p: float = 1.0
    leak_p: float = 0.0
    leak_after: tuple[float, float] = (3.0, 6.0)
    disperse_yd: float = 0.0
    speed: float = A.RUN_SPEED
    _st: dict = field(default_factory=dict, repr=False, compare=False)

    def params(self) -> dict:
        d = asdict(self)
        d.pop("_st", None)
        return d

    def reset(self, view: View, rng: np.random.Generator) -> None:
        b, n = view.role.shape
        lock = (rng.random((b, n)) < np.asarray(self.lock_p)[view.role]) * rng.uniform(0, self.lock_s, (b, n))
        delay = self.extra_s + rng.uniform(0, self.extra_spread_s, (b, n)) + lock
        responds = (rng.random(b) < self.respond_p)[:, None] & (rng.random((b, n)) < self.member_p)
        leak = np.where(rng.random((b, n)) < self.leak_p,
                        view.landing[:, None] + rng.uniform(*self.leak_after, (b, n)), np.inf)
        self._st = {"detect_at": view.perceive_at + delay, "responds": responds, "mode": np.zeros((b, n), int),
                    "exit": np.zeros((b, n, 2)), "leak_at": leak, "again_at": np.full((b, n), np.inf),
                    "redelay": self.extra_s + rng.uniform(0, self.extra_spread_s, (b, n)),
                    "dir": rng.normal(size=(b, n, 2)), "home": view.anchor.copy()}

    def __call__(self, view: View) -> np.ndarray:
        st = self._st
        t, mode = view.t, st["mode"]
        rel = view.to_center
        dist = np.hypot(rel[..., 0], rel[..., 1])
        inside_now = view.visible & (dist < A.R_EFF)
        # notice: on the first detection, or again after a member walked back in
        noticing = view.visible & st["responds"] & (
            ((mode == 0) & (t >= st["detect_at"])) | ((mode == 4) & inside_now & (t >= st["again_at"])))
        unit = np.where(dist[..., None] > 1e-3, rel / np.maximum(dist, 1e-9)[..., None], st["dir"])
        unit = unit / np.maximum(np.hypot(unit[..., 0], unit[..., 1]), 1e-9)[..., None]
        center = view.pos - np.nan_to_num(rel)
        exit_pt = center + unit * (A.R_EFF + self.margin)
        go_out = noticing & inside_now
        st["exit"] = np.where(go_out[..., None], exit_pt, st["exit"])
        mode = np.where(go_out, 1, np.where(noticing & ~inside_now, 2, mode))
        # a member walking back in is noticed again after its usual delay
        walking_back = (mode == 4) & inside_now & ~np.isfinite(st["again_at"])
        st["again_at"] = np.where(walking_back, t + st["redelay"], st["again_at"])
        # leak: walk back to the spot while the effect is still there
        leaking = (mode == 2) & (t >= st["leak_at"]) & view.visible
        mode = np.where(leaking, 4, mode)
        st["leak_at"] = np.where(leaking, np.inf, st["leak_at"])
        st["again_at"] = np.where(leaking, np.inf, st["again_at"])
        ended = ~view.visible & (t >= view.perceive_at) & (mode > 0)
        mode = np.where(ended, 3, mode)

        vel = np.zeros_like(view.pos)
        out = toward(view.pos, st["exit"], self.speed, view.dt)
        arrived = (mode == 1) & (np.hypot(*(st["exit"] - view.pos).transpose(2, 0, 1)) <= 1e-3)
        mode = np.where(arrived, 2, mode)
        vel = np.where((mode == 1)[..., None], out, vel)
        anchor_rel = st["home"] - center
        anchor_inside = view.visible & (np.hypot(anchor_rel[..., 0], anchor_rel[..., 1]) < A.R_EFF)
        home = toward(view.pos, st["home"], self.speed, view.dt)
        vel = np.where(((mode == 2) & ~anchor_inside)[..., None], home, vel)
        vel = np.where(((mode == 3) | (mode == 4))[..., None], home, vel)
        if self.disperse_yd > 0:
            vel = self._disperse(view, mode, vel)
        st["mode"] = mode
        return vel

    def _disperse(self, view: View, mode: np.ndarray, vel: np.ndarray) -> np.ndarray:
        st = self._st
        d = view.pos[:, :, None, :] - view.pos[:, None, :, :]
        dist = np.hypot(d[..., 0], d[..., 1])
        n = dist.shape[-1]
        dist = np.where(np.eye(n, dtype=bool)[None] | ~view.alive[:, None, :], np.inf, dist)
        j = np.argmin(dist, axis=-1)
        near = np.take_along_axis(dist, j[..., None], -1)[..., 0]
        away = np.take_along_axis(d, j[..., None, None].repeat(2, -1), 2)[:, :, 0, :]
        norm = np.maximum(np.hypot(away[..., 0], away[..., 1]), 1e-6)
        off = view.pos - view.anchor
        room = np.hypot(off[..., 0], off[..., 1]) < A.IN_RANGE_YD[view.role] - 1.0
        caster = (view.role == 1) | (view.role == 3)
        idle = (mode == 0) | ((mode == 3) & (np.hypot(*(st["home"] - view.pos).transpose(2, 0, 1)) < 1e-3))
        go = caster & idle & view.alive & room & (near < self.disperse_yd)
        step = np.minimum(self.speed, (self.disperse_yd - np.minimum(near, self.disperse_yd)) / view.dt + 1e-9)
        push = np.where(norm[..., None] > 1e-5, away / norm[..., None], st["dir"]) * step[..., None]
        vel = np.where(go[..., None], push, vel)
        st["home"] = np.where(go[..., None], view.pos + push * view.dt, st["home"])
        return vel


def stand_still(view: View) -> np.ndarray:
    """The null rule: nobody moves."""
    return np.zeros_like(view.pos)


def perceive_times(rng: np.random.Generator, shape: tuple[int, int]) -> np.ndarray:
    return PERCEIVE_FLOOR_S + rng.uniform(0, PERCEIVE_SPREAD_S, shape)


def run_batch(rule, layouts: list[A.Layout], centers: np.ndarray | None, clocks: A.Clocks, rng: np.random.Generator,
              dt: float = DT, pre_s: float = PRE_S, record: bool = True,
              snapshot_every: float | None = None, targets: np.ndarray | None = None) -> A.State:
    """Run one batch (one layout per row) from pre_s before the landing until the effect is gone. With
    snapshot_every, `state.track` holds every body's position at that spacing (T, B, N, 2), for the style check."""
    state = A.new_state(layouts, centers, clocks, t0=-pre_s, targets=targets)
    every = None if snapshot_every is None else int(round(snapshot_every / dt))
    snaps = []
    perceive = perceive_times(rng, state.role.shape) + clocks.landing[:, None]
    view = make_view(state, perceive, dt)
    if hasattr(rule, "reset"):
        rule.reset(view, rng)
    stop = float(np.max(clocks.end)) + TAIL_S
    step = 0
    while state.t < stop - 1e-9:
        if every and step % every == 0:
            snaps.append(state.pos.copy())
        view = make_view(state, perceive, dt)
        vel = np.asarray(rule(view), dtype=float)
        A.advance(state, vel, dt, record=record)
        step += 1
    A.close_stays(state)
    state.track = np.stack(snaps) if snaps else None  # type: ignore[attr-defined]
    return state


@dataclass
class Metrics:
    casts: int
    members: int
    hits_per_cast: float           # ticks taken by the raid, per cast
    hits_per_member_cast: float
    hit_members_per_cast: float    # members taking at least one tick
    inside_s_per_member_cast: float
    stay_median_s: float | None    # aura applied -> removed, over stays
    stay_p10_s: float | None
    stay_p90_s: float | None
    hit_to_exit_median_s: float | None
    dps_loss_s_per_member_cast: float  # moving seconds plus seconds out of range of one's spot
    moving_s_per_member_cast: float
    by_role_stay_median_s: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def _q(values, p):
    return float(np.quantile(values, p)) if len(values) else None


def summarize(states: list[A.State]) -> Metrics:
    hits = sum(float((s.hits * s.alive).sum()) for s in states)
    members = sum(int(s.alive.sum()) for s in states)
    casts = sum(len(s.pos) for s in states)
    hit_members = sum(int(((s.hits > 0) & s.alive).sum()) for s in states)
    inside = sum(float((s.inside_s * s.alive).sum()) for s in states)
    moving = sum(float((s.moving_s * s.alive).sum()) for s in states)
    away = sum(float((s.away_s * s.alive).sum()) for s in states)
    stays = [x for s in states for x in s.stays]
    roles = [r for s in states for r in s.stay_roles]
    h2e = [x for s in states for x in s.hit_to_exit]
    by_role = {}
    for i, name in enumerate(A.ROLES):
        v = [x for x, r in zip(stays, roles) if r == i]
        if v:
            by_role[name] = round(float(np.median(v)), 3)
    m = max(members, 1)
    return Metrics(casts, members, hits / max(casts, 1), hits / m, hit_members / max(casts, 1), inside / m,
                   _q(stays, .5), _q(stays, .1), _q(stays, .9), _q(h2e, .5), (moving + away) / m, moving / m,
                   by_role)


def evaluate(rule, layouts: list[A.Layout], *, runs: int = 64, seed: int = 0, dt: float = DT,
             clock_diffs: tuple[float, float] = A.DIFFS_S, pre_s: float = EVAL_PRE_S, trajectories: bool = False):
    """The common evaluator: every layout `runs` times, a random target each time (the core's choice) and fresh
    clocks, the same seeds for every rule. Returns hits, time inside and the DPS-loss proxy."""
    rng = np.random.default_rng(seed)
    batch = [lay.padded() for lay in layouts for _ in range(runs)]
    targets = A.random_targets(rng, batch)
    clocks = A.sample_clocks(rng, len(batch), clock_diffs).shifted(rng.uniform(0, A.MAX_STEP_S, len(batch)))
    st = run_batch(rule, batch, None, clocks, np.random.default_rng(rng.integers(1 << 62)), dt=dt, pre_s=pre_s,
                   snapshot_every=A.MAX_STEP_S if trajectories else None, targets=targets)
    m = summarize([st])
    return (m, st) if trajectories else m


def load_current(data_dir) -> tuple[CurrentRule, float]:
    """The calibrated current rule and the offline raids' per-cast response rate (fixed at 1.0), else defaults."""
    import json
    from pathlib import Path
    path = Path(data_dir) / "calibration.json"
    if not path.exists():
        return CurrentRule(), 1.0
    cal = json.loads(path.read_text(encoding="utf-8"))
    p = dict(cal["rule"])
    for k in ("lock_p", "leak_after"):
        p[k] = tuple(p[k])
    return CurrentRule(**p), float(cal["offline_respond_p"])
