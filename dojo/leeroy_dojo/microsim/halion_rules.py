"""Rules for the Halion arena, the bots' current answer to Fiery Combustion among them, and the shared evaluator.

A rule is any callable `rule(view) -> (velocity, drop)`: velocity (B, N, 2) in yards a second (capped at the run
speed, and at NITRO times it for a body carrying the debuff), and drop (B, N) asking for a carrier's debuff to end
now, as the bots' own scripted removal does today. It may keep state; if it has `reset(view, rng)`, the evaluator
calls it before each batch. The view shows a body the debuff and each fire only once the engine lets it perceive
them (the bots' AI update, the same floor as the Death and Decay arena). `evaluate(rule)` is the A5 hook: the same
metrics for any rule.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from . import arena as A
from . import halion_arena as H
from . import rules as R

EVAL_PRE_S = 5.0
MIN_ALIVE = 0.8  # a recorded cast is a layout only while this share of the raid stands


@dataclass
class View:
    t: float
    dt: float
    pos: np.ndarray          # (B, N, 2) yards from Halion's home
    anchor: np.ndarray       # (B, N, 2)
    role: np.ndarray         # (B, N)
    alive: np.ndarray        # (B, N)
    bot: np.ndarray          # (B, N): the owner is a body, never moved by a rule
    carrying: np.ndarray     # (B, N) holds the debuff and has perceived it
    carry_cast: np.ndarray   # (B, N) which cast it carries (-1 none)
    stacks: np.ndarray       # (B, N) its mark's stacks (0 when not carrying)
    left_s: np.ndarray       # (B, N) seconds until the debuff expires (nan when not carrying)
    patch_c: np.ndarray      # (B, K, 2) each cast's fire
    patch_r: np.ndarray      # (B, K) its real radius
    patch_scale: np.ndarray  # (B, K) the npc's scale
    patch_left: np.ndarray   # (B, K) seconds of life left (0 before the drop and after it is gone)
    patch_seen: np.ndarray   # (B, K, N) the body has perceived that fire
    meteor_fires: np.ndarray  # (B, F, 3) burning meteor fires: x, y, radius (radius 0 where none)
    meteor_marks: np.ndarray  # (B, M, 3) markers placed and not yet landed: x, y, seconds to the impact (inf none)
    breath_dir: np.ndarray   # (B,) the breath's aim (angle from Halion to his victim)
    breath_in: np.ndarray    # (B,) seconds until the next breath lands
    spot: np.ndarray         # (B, 2) the RS strategy's Combustion spot in use (meteor ping-pong)
    tank: np.ndarray         # (B,) Halion's victim
    speed: np.ndarray | None = None  # (B, N) each body's run speed now (Nitro Boosts lingers after a drop)


def make_view(st: H.State, dt: float) -> View:
    ep = st.ep
    b, n = st.pos.shape[:2]
    k = ep.cast_at.shape[1]
    rows = np.repeat(np.arange(b), k)
    perceive_tgt = np.take_along_axis(ep.perceive, ep.target, 1)  # (B, K)
    seen_carry = st.carrying & (st.t >= ep.cast_at + perceive_tgt)
    carrying = np.zeros((b, n), dtype=bool)
    np.logical_or.at(carrying, (rows, ep.target.ravel()), seen_carry.ravel())
    cast_idx = np.full((b, n), -1, dtype=np.int64)
    stacks = np.zeros((b, n), dtype=np.int64)
    left = np.full((b, n), np.nan)
    for j in range(k):  # later casts win a tie (a body carrying two at once is rare)
        sel = seen_carry[:, j]
        tj = ep.target[sel, j]
        cast_idx[sel, tj] = j
        stacks[sel, tj] = st.stacks[sel, j]
        left[sel, tj] = ep.dot_at[sel, j, -1] - st.t
    dropped = ~np.isnan(st.drop_at)
    life = np.where(dropped, st.drop_at + H.FIRE_LIFE - st.t, 0.0)
    live = dropped & (life > 0)
    seen = live[..., None] & (st.t >= np.where(dropped, st.drop_at, np.inf)[..., None] + ep.perceive[:, None, :])
    scale = np.where(dropped, st.patch_r / H.FIRE_RADIUS, 0.0)
    fires, marks = _meteor_view(st)
    nxt = ep.breath_at[np.arange(b), np.minimum(st.breath_k, ep.breath_at.shape[1] - 1)]
    tank_pos = st.pos[np.arange(b), ep.tank]
    spot = np.where(st.parity[:, None] == 0, np.asarray(H.SPOT_A), np.asarray(H.SPOT_B))
    return View(st.t, dt, st.pos, st.anchor, st.role, st.alive, st.bot, carrying, cast_idx, stacks, left, st.patch_c,
                np.where(live, st.patch_r, 0.0), scale, np.where(live, life, 0.0), seen, fires, marks,
                np.arctan2(tank_pos[:, 1], tank_pos[:, 0]), np.where(st.breath_k < ep.breath_at.shape[1],
                                                                    nxt - st.t, np.inf), spot, ep.tank,
                A.RUN_SPEED * np.where(st.nitro_until > st.t, H.NITRO, 1.0))


def _meteor_view(st: H.State) -> tuple[np.ndarray, np.ndarray]:
    ep = st.ep
    b, m = ep.meteor_at.shape
    placed = ~np.isnan(st.meteor_c[..., 0])
    fl = H._flames(np.nan_to_num(st.meteor_c), st.meteor_dir)  # (B, M, F, 2)
    on = H.flame_alive(st.t - ep.meteor_at) & st.meteor_hit[..., None]
    fires = np.concatenate([fl, np.where(on, H.FLAME_R, 0.0)[..., None]], -1).reshape(b, -1, 3)
    pending = placed & ~st.meteor_hit
    marks = np.concatenate([np.nan_to_num(st.meteor_c), np.where(pending, ep.meteor_at - st.t, np.inf)[..., None]], -1)
    return fires, marks


def toward(pos, goal, speed, dt):
    return R.toward(pos, goal, speed, dt)


@dataclass
class CurrentRule:
    """The bots' present answer to Fiery Combustion, with its constants exposed.

    Read from playerbots' Ruby Sanctum strategy (RSActions_HAL.cpp, RSActions.h, RSMultipliers.cpp, RSTriggers.cpp,
    unchanged since 2026-07-04) and stock `avoid aoe` (MovementActions.cpp):
    - the marked bot (trigger "rs halion combustion", ACTION_RAID + 7) gets Nitro Boosts (+150%) and runs
      MOVEMENT_FORCED to one of two fixed spots at the platform's edge (47 yd from Halion: A for an even meteor
      ping-pong count, B for odd); on its first AI update within `spot_reach` (RS_HALION_COMBUSTION_REACH, 4 yd) it
      removes the debuff and the mark itself (RemoveAurasDueToSpell "by expire": the drop). Its other moves are
      zeroed while it carries, fire avoidance included. `hold_p` / `hold_s`: a carrier held before it can run (a
      cast it finishes, Tail Lash's 2 s stun); 0 by default, not identified from data.
    - healers never dispel it: RsHalionCombustionMultiplier zeroes every dispel and cure while a carrier is away from
      the spot, and the carrier ends it itself at the spot.
    - after the drop the carrier walks back (RsHalionCombustionReturning; here to its own spot), still on Nitro
      Boosts for what is left of its 5 s (the action re-adds it whenever it is gone and never removes it).
    - everyone else holds its spot and steps out of a fire it perceives. Stock AvoidUnitWithDamageAura reads the
      fire's trigger spell at its unscaled 6 yd (`CalcRadius()` without a caster ignores the radius mod) and
      compares it with `GetDistance` (both combat reaches subtracted: the bot's 1.5, the npc's 2 x scale), so it
      sees 7.5 + 2 x scale yd while the fire burns 6 x scale: wider than the fire up to 8 stacks, narrower beyond.
      It flees min(radius + 1, FleeDistance) = 7 yd from where it stands (FleePosition), at most every
      `flee_every_s`, and walks back to its spot once that spot is clear.
    """
    react_extra_s: float = 0.0
    react_spread_s: float = 0.0
    spot_reach: float = 4.0
    hold_p: float = 0.0
    hold_s: float = 2.0
    perceived_base: float = 6.0
    bot_reach: float = 1.5
    npc_reach: float = 2.0
    flee_yd: float = 7.0
    flee_every_s: float = 1.0
    avoid: bool = True
    speed: float = A.RUN_SPEED
    _st: dict = field(default_factory=dict, repr=False, compare=False)

    def params(self) -> dict:
        d = asdict(self)
        d.pop("_st", None)
        return d

    def reset(self, view: View, rng: np.random.Generator, ep: H.Episode | None = None) -> None:
        b, n = view.role.shape
        k = 1 if ep is None else ep.cast_at.shape[1]
        delay = self.react_extra_s + rng.uniform(0, self.react_spread_s, (b, k))
        hold = (rng.random((b, k)) < self.hold_p) * rng.uniform(0, self.hold_s, (b, k))
        self._st = {"go_after": delay + hold, "mode": np.zeros((b, n), int), "flee_to": view.pos.copy(),
                    "next_flee": np.full((b, n), -np.inf), "since": np.full((b, n), np.nan),
                    "was": np.full((b, n), -1)}

    def perceived(self, scale: np.ndarray) -> np.ndarray:
        return self.perceived_base + self.bot_reach + self.npc_reach * scale

    def __call__(self, view: View):
        st = self._st
        t, dt = view.t, view.dt
        b, n = view.role.shape
        mode = st["mode"]
        vel = np.zeros_like(view.pos)
        drop = np.zeros((b, n), dtype=bool)
        mine = view.bot & view.alive
        # the carrier: run to the spot (after its delay), end it there
        newly = view.carrying & (st["was"] != view.carry_cast)
        st["since"] = np.where(newly, t, st["since"])
        st["was"] = np.where(view.carrying, view.carry_cast, np.where(mode == 2, st["was"], -1))
        go_after = np.take_along_axis(st["go_after"], np.maximum(view.carry_cast, 0), 1)
        running = mine & view.carrying & (t >= st["since"] + go_after)
        to_spot = view.spot[:, None, :] - view.pos
        at_spot = np.hypot(to_spot[..., 0], to_spot[..., 1]) <= self.spot_reach
        drop = running & at_spot
        run = toward(view.pos, np.broadcast_to(view.spot[:, None, :], view.pos.shape), self.speed * H.NITRO, dt)
        vel = np.where((running & ~at_spot)[..., None], run, vel)
        mode = np.where(view.carrying & mine, 2, mode)
        mode = np.where((mode == 2) & ~view.carrying, 3, mode)  # dropped: walk back
        # everyone else: step out of the fires it perceives, then back to its spot once clear
        if self.avoid:
            rp = self.perceived(view.patch_scale)  # (B, K)
            d = view.pos[:, None, :, :] - view.patch_c[:, :, None, :]  # (B, K, N, 2)
            dist = np.hypot(d[..., 0], d[..., 1])
            live = view.patch_seen & (view.patch_left > 0)[..., None]
            inside = live & (dist <= rp[..., None])
            any_in = inside.any(1) & mine & ~view.carrying
            nearest = np.argmin(np.where(inside, dist, np.inf), axis=1)  # (B, N)
            dvec = np.take_along_axis(d, nearest[:, None, :, None].repeat(2, -1), 1)[:, 0]
            unit = dvec / np.maximum(np.hypot(dvec[..., 0], dvec[..., 1]), 1e-6)[..., None]
            unit = np.where(np.hypot(dvec[..., 0], dvec[..., 1])[..., None] > 1e-6, unit, np.array([1.0, 0.0]))
            flee = any_in & (t >= st["next_flee"])
            st["flee_to"] = np.where(flee[..., None], H.clip_platform(view.pos + unit * self.flee_yd), st["flee_to"])
            st["next_flee"] = np.where(flee, t + self.flee_every_s, st["next_flee"])
            mode = np.where(flee, 1, mode)
            home_d = view.anchor[:, None, :, :] - view.patch_c[:, :, None, :]
            home_blocked = (live & (np.hypot(home_d[..., 0], home_d[..., 1]) <= rp[..., None])).any(1)
            arrived = (mode == 1) & (np.hypot(*(st["flee_to"] - view.pos).transpose(2, 0, 1)) <= 1e-3)
            mode = np.where(arrived & ~home_blocked, 3, np.where(arrived, 4, mode))  # 4: holds where it fled to
            mode = np.where((mode == 4) & ~home_blocked & ~any_in, 3, mode)
            vel = np.where(((mode == 1) & mine)[..., None], toward(view.pos, st["flee_to"], view.speed, dt), vel)
        back = (mode == 3) & mine & ~view.carrying
        home = toward(view.pos, view.anchor, view.speed, dt)
        vel = np.where(back[..., None], home, vel)
        at_home = np.hypot(*(view.anchor - view.pos).transpose(2, 0, 1)) <= 1e-3
        mode = np.where((mode == 3) & at_home, 0, mode)
        st["mode"] = mode
        return vel, drop


def stand_still(view: View):
    """The null rule: nobody moves and nobody ends the debuff (it expires after 30 s, 16 stacks)."""
    return np.zeros_like(view.pos), np.zeros(view.role.shape, dtype=bool)


def run_batch(rule, pos, role, alive, bot, ep: H.Episode, rng: np.random.Generator, *, difficulty: str = "25h",
              dt: float = H.DT, pre_s: float = EVAL_PRE_S, until_drop: bool = False) -> H.State:
    """One batch until every fire has burnt out (or, with `until_drop`, until every cast has been dropped or lost:
    enough for carry time and stacks)."""
    st = H.new_state(pos, role, alive, bot, ep, difficulty, t0=-pre_s)
    view = make_view(st, dt)
    if hasattr(rule, "reset"):
        try:
            rule.reset(view, rng, ep)
        except TypeError:
            rule.reset(view, rng)
    stop = H.stop_time(st)
    while st.t < stop - 1e-9:
        view = make_view(st, dt)
        vel, drop = rule(view)
        H.advance(st, np.asarray(vel, dtype=float), drop, dt)
        if until_drop and st.t > float(ep.cast_at.max()) and not (st.carrying.any()):
            break
    return st


@dataclass
class Metrics:
    casts: int
    member_casts: int
    hits_other_per_cast: float          # the blast's hits plus fire ticks on anyone but that fire's own carrier
    explosion_hits_per_cast: float
    fire_hits_other_per_cast: float
    fire_hits_self_per_cast: float      # a carrier standing in its own fire after the drop
    fire_s_per_member_cast: float       # seconds inside a live Combustion, bots
    deaths_per_cast: float              # the lethal-burst proxy, every cause
    moving_s_per_member_cast: float
    dps_loss_s_per_member_cast: float   # moving seconds plus seconds out of range of one's spot, bots
    carrier_damage_per_cast: float
    stacks_at_drop: float | None
    carry_s: float | None
    drops: dict = field(default_factory=dict)  # share by how: rule, expiry, death
    meteor_hits_per_cast: float = 0.0
    breath_hits_per_cast: float = 0.0

    def as_dict(self) -> dict:
        return asdict(self)


def summarize(st: H.State, start_alive: np.ndarray) -> Metrics:
    landed = st.landed & st.counted
    casts = int(landed.sum())
    c = max(casts, 1)
    bots = start_alive & st.bot
    member_casts = int((bots.sum(1) * landed.sum(1)).sum())
    mc = max(member_casts, 1)
    dropped = landed & ~np.isnan(st.drop_at)
    hows = {name: float(((st.drop_how == i) & dropped).sum() / max(dropped.sum(), 1))
            for i, name in ((1, "rule"), (2, "expiry"), (3, "death"))}
    expl = float((st.expl_hits * landed).sum())
    other = float((st.fire_hits_other * landed).sum())
    return Metrics(
        casts=casts, member_casts=member_casts, hits_other_per_cast=(expl + other) / c,
        explosion_hits_per_cast=expl / c, fire_hits_other_per_cast=other / c,
        fire_hits_self_per_cast=float((st.fire_hits_self * landed).sum()) / c,
        fire_s_per_member_cast=float((st.fire_s * bots).sum() / mc),
        deaths_per_cast=float(st.killed.sum()) / c,
        moving_s_per_member_cast=float((st.moving_s * bots).sum() / mc),
        dps_loss_s_per_member_cast=float(((st.moving_s + st.away_s) * bots).sum() / mc),
        carrier_damage_per_cast=float((st.carrier_damage * landed).sum()) / c,
        stacks_at_drop=float(st.stacks[dropped].mean()) if dropped.any() else None,
        carry_s=float((st.drop_at - st.ep.cast_at)[dropped].mean()) if dropped.any() else None, drops=hows,
        meteor_hits_per_cast=float(st.meteor_hits.sum()) / c, breath_hits_per_cast=float(st.breath_hits.sum()) / c)


def batch_arrays(layouts: list[A.Layout], runs: int):
    pads = [lay.padded() for lay in layouts for _ in range(runs)]
    return (np.stack([p.pos for p in pads]), np.stack([p.role for p in pads]), np.stack([p.alive for p in pads]),
            np.stack([p.bot for p in pads]))


def evaluate(rule, layouts: list[A.Layout], *, runs: int = 32, seed: int = 0, difficulty: str = "25h", casts: int = 3,
             dt: float = H.DT, pre_s: float = EVAL_PRE_S, targets: np.ndarray | None = None,
             trajectories: bool = False, until_drop: bool = False):
    """The common evaluator: every layout `runs` times, `casts` consecutive Combustions on random bots (never his
    victim, never the owner), fresh clocks, meteors and breaths, the same seeds for every rule. `targets` (B, casts)
    forces who carries; `until_drop` stops once every debuff has ended (carry time and stacks only)."""
    rng = np.random.default_rng(seed)
    pos, role, alive, bot = batch_arrays(layouts, runs)
    ep = H.draw_episode(rng, role, alive, bot, casts=casts)
    if targets is not None:
        ep.target = np.asarray(targets, dtype=np.int64).reshape(ep.target.shape)
    st = run_batch(rule, pos, role, alive, bot, ep, np.random.default_rng(rng.integers(1 << 62)),
                   difficulty=difficulty, dt=dt, pre_s=pre_s, until_drop=until_drop)
    m = summarize(st, alive)
    return (m, st) if trajectories else m


# --- layouts -----------------------------------------------------------------------------------------------------

def to_local(lay: A.Layout) -> A.Layout:
    pos = lay.pos - np.asarray(H.HOME)
    return A.Layout(pos, lay.role, lay.alive, lay.kind, lay.size, lay.source, list(lay.guids), lay.bot, lay.pull,
                    lay.cast_s, lay.at_s)


def layouts_from_pulls(pulls: list[dict], min_alive: float = MIN_ALIVE) -> list[A.Layout]:
    """One layout per recorded Fiery Combustion cast of every stored pull while at least `min_alive` of the raid
    stood: positions 0.5 s into the cast's second (the boss track floors it), in yards from Halion's home."""
    out = []
    for pull in pulls:
        for cast_s in pull.get("comb_casts", []):
            lay = A.layout_at(pull, cast_s + 0.5)
            if lay is None or lay.alive.sum() < min_alive * pull["size"]:
                continue
            lay.cast_s, lay.at_s = cast_s, cast_s + 0.5
            out.append(to_local(lay))
    return out


def load_pulls(data_dir: Path) -> list[dict]:
    return json.loads((Path(data_dir) / "halion_pulls.json").read_text(encoding="utf-8"))


ROSTER_25 = (("tank", 3), ("healer", 6), ("melee", 8), ("ranged", 8))
ROSTER_10 = (("tank", 2), ("healer", 3), ("melee", 2), ("ranged", 3))


def formation_layout(size: int = 25, parity: int = 0, seed: int = 0, owner: bool = False) -> A.Layout:
    """The RS strategy's own formation (RsHalionLineAction): his victim at the tank spot, the other tanks beside it,
    melee 5-18 yd and ranged and healers 20-30 yd from Halion on the line to the meteor spot in use, at most 4 yd off
    it. Synthetic: no position from a real pull."""
    rng = np.random.default_rng(seed)
    meteor = np.asarray(H.METEOR_SPOT_A if parity == 0 else H.METEOR_SPOT_B)
    u = meteor / np.hypot(*meteor)
    perp = np.array([-u[1], u[0]])
    pos, role = [], []
    for name, count in (ROSTER_25 if size == 25 else ROSTER_10):
        for i in range(count):
            if name == "tank":
                p = np.asarray(H.TANK_SPOT) + (rng.uniform(-2, 2, 2) if i else 0.0)
            else:
                band = (5.0, 18.0) if name == "melee" else (20.0, 30.0)
                p = u * rng.uniform(*band) + perp * rng.uniform(-4.0, 4.0)
            pos.append(p)
            role.append(A.ROLES.index(name))
    pos = np.asarray(pos, dtype=float)
    bot = np.ones(len(pos), dtype=bool)
    if owner:
        bot[-1] = False
    return A.Layout(pos, np.asarray(role, np.int64), np.ones(len(pos), dtype=bool), kind="synthetic", size=size,
                    source=f"formation:{size}:{parity}:{seed}", guids=[str(i + 2) for i in range(len(pos))], bot=bot)
