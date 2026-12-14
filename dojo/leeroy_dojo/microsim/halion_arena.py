"""Halion's Fiery Combustion (the physical realm, phases 1 and 3) as a batched numpy simulation: the second arena.

Facts, read on 2026-12-13 from this server's core (`boss_halion.cpp`, `spell_generic.cpp`, `SpellInfoCorrections.cpp`,
`Spell.cpp`, `Unit.cpp`), its client Spell.dbc / SpellRadius.dbc / SpellDuration.dbc and the world database
(`spell_dbc`, `spell_script_names`, `creature_template`, `creature_model_info`, `spell_cone`):
- EVENT_FIERY_COMBUSTION first 15-18 s after the pull, then every 25 s, held while Halion casts (Flame Breath's 2 s);
  `SelectTarget(Random, 0, 100 yd, playerOnly, withTank = false, not in the twilight realm)`: any player but his
  current victim.
- Fiery Combustion 74562 (every difficulty): magic, 30 s, 4000 fire every 2 s, no extra initial tick. On apply and on
  every tick its script casts Mark of Combustion 74567 (a curse, stacks to 99) on the target: the mark holds
  1 + ticks so far. The 2 s timer also ticks at 0 left, so a debuff left to expire ends on 16 stacks.
- However it ends (a dispel of either, expiry, a scripted removal, death, the twilight realm), the mark is removed
  "by expire" and 74610 summons a Combustion (40001) on the carrier for 60 s with the mark's stacks: the npc gets
  70507 (`MOD_SCALE` +10% a stack: scale 1 + 0.1 x stacks, `Unit::RecalculateObjectScale`) and 74629 (every 1 s,
  first after 1 s, triggers 74630 / 75882 / 75883 / 75884 by difficulty, an area of 6 yd that
  `spell_gen_mod_radius_by_caster_scale` multiplies by the scale: 6 x (1 + 0.1 x stacks) yd).
- The blast 74607 at the same moment: (1500 + 1250 x stacks) x 1.25 heroic x 1.5 25-man fire to the carrier's allies
  within 12 yd, never the carrier itself (`SPELL_ATTR1_EXCLUDE_CASTER`), with a knockback (35 yd/s horizontal,
  10 vertical) whose effect on a bot (no client) is not established here: off by default (`KNOCKBACK_YD`).
- Who an area spell hits (`WorldObjectSpellAreaTargetCheck`, this core): its exact distance within the radius; a
  target's combat reach is added only when a player-controlled caster hits a unit that is not, so neither the fire
  (an npc on players) nor the blast (a player on players) adds one.
- Heroic fire also leaves a 16 s debuff on each body it ticks (75883: 2000, 75884: 3000 fire every 2 s a stack).
- Meteor Strike: every 40 s (first 20-25 s) on a random player; it lands 6.5 s after its marker (74648-75879: 12 yd)
  and leaves a 3 yd fire under the marker and four lines of 3 yd flames (74680-74683 at 8 yd, each spreading 8 yd
  further every 0.5 s while 16 or fewer flames stand; 25 s each). Flame Breath: every 10-12 s, a 2 s cast at his
  victim, a 60 degree cone (`spell_cone`) 60 yd long.
- The platform: Halion stands rooted at his home (3156.0, 533.81) while a tank holds him (playerbots RS); he evades
  anyone 52 yd or more from it (`CanAIAttack`), and tracked members never stood farther.

Positions are yards relative to Halion's home. Time 0 is the episode's first Fiery Combustion. Every random clock is
drawn at reset; damage uses each spell's mean roll. A step is deterministic given the state, the velocities and the
rule's drop requests, and every tick reads positions at its own moment inside the step. Meteors and breaths are
obstacles: their hits are counted, but their damage stays out of the deaths proxy, because the raid's own answer to
them (the RS meteor rally, the cone dodge) is not modelled here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import arena as A

HOME = (3156.0, 533.811)
PLATFORM_R = 52.0
TANK_SPOT = (3141.0532 - HOME[0], 532.5485 - HOME[1])  # playerbots RS_HALION_TANK_POSITION
SPOT_A = (3186.9033 - HOME[0], 497.85657 - HOME[1])  # RS_HALION_COMBUSTION_SPOT_A (meteor ping-pong even)
SPOT_B = (3164.8992 - HOME[0], 580.4305 - HOME[1])   # RS_HALION_COMBUSTION_SPOT_B (odd)
METEOR_SPOT_A = (3167.8013 - HOME[0], 510.99084 - HOME[1])  # RS_HALION_METEOR_SPOT_A, the raid's rally (even)
METEOR_SPOT_B = (3160.1658 - HOME[0], 553.1889 - HOME[1])

SPELLS = {"combustion": 74562, "mark": 74567, "explosion": 74607, "summon": 74610, "periodic": 74629,
          "fire": {"10": 74630, "25": 75882, "10h": 75883, "25h": 75884}, "npc": 40001, "scale_aura": 70507,
          "consumption": 74792}
DIFFICULTIES = ("10", "25", "10h", "25h")
FIRST_S = (15.0, 18.0)
REPEAT_S = 25.0
DURATION = 30.0
DOT_EVERY = 2.0
DOT_TICKS = 15
DOT_DAMAGE = 4000.0
SCALE_PER_STACK = 0.10
FIRE_RADIUS = 6.0
FIRE_LIFE = 60.0
FIRE_EVERY = 1.0
FIRE_DAMAGE = {"10": (2625, 3376), "25": (3500, 4501), "10h": (7000, 9001), "25h": (8750, 11251)}
FIRE_DOT = {"10": 0.0, "25": 0.0, "10h": 2000.0, "25h": 3000.0}  # per stack every 2 s
FIRE_DOT_S = 16.0
EXPLOSION_R = 12.0
KNOCKBACK_YD = 0.0
# 54861 Nitro Boosts (Spell.dbc): aura 31 (MOD_INCREASE_SPEED) +150%, duration index 28 = 5000 ms. The RS action
# AddAura()s it whenever a carrier lacks it and never removes it: on while carrying, and on for the rest of its 5 s
# after the drop.
NITRO = 2.5
NITRO_S = 5.0
METEOR_EVERY = 40.0
METEOR_MARK_S = 6.5  # the marker's countdown before the impact
METEOR_R = 12.0
METEOR_DAMAGE = {"10": (18750, 21251), "25": (75000, 85001), "10h": (37500, 42501), "25h": (75000, 85001)}
FLAME_R = 3.0
FLAME_STEP = 8.0
FLAME_SPREAD_S = 0.5
FLAMES_PER_LINE = 4  # 4 lines of 4: the spread stops past 16 flames
FLAME_LIFE = 25.0
CENTER_FIRE_LIFE = 30.0
FLAME_DAMAGE = (4713, 5288)
BREATH_EVERY = (10.0, 12.0)
BREATH_CAST = 2.0
BREATH_HALF_ANGLE = math.radians(30.0)
BREATH_R = 60.0
BREATH_DAMAGE = {"10": (17500, 22501), "25": (26250, 33751), "10h": (26250, 33751), "25h": (39375, 50626)}
# A marker within 10 yd of the tank spot or of the tank's meteor escape spot does not move the RS ping-pong
# (RSScripts HandleMeteorMark); any other marker flips it.
TANK_METEOR_YD = 10.0
TANK_METEOR_SPOT = (3170.5989 - HOME[0], 530.64606 - HOME[1])  # RS_HALION_TANK_METEOR_SPOT


def meteor_flips(points: np.ndarray) -> np.ndarray:
    """(...,) whether markers at `points` (..., 2) move the RS ping-pong."""
    pts = np.asarray(points, dtype=float)
    near = [np.hypot(pts[..., 0] - s[0], pts[..., 1] - s[1]) <= TANK_METEOR_YD for s in (TANK_SPOT, TANK_METEOR_SPOT)]
    return ~(near[0] | near[1])
# Not read from the server: hit points a body can lose inside LETHAL_WINDOW_S before healing catches up, a proxy for
# deaths that is the same for every rule (25-man heroic gear, item level about 245-264).
HP_TANK = 55000.0
HP_OTHER = 35000.0
LETHAL_WINDOW_S = 5.0
DT = 0.1
MAX_DT = 0.5  # a step holds at most one tick of each debuff, fire, meteor and breath


def mean(roll: tuple[float, float]) -> float:
    return 0.5 * (roll[0] + roll[1])


def fire_radius(stacks):
    """The Combustion's real radius for a mark of `stacks`."""
    return FIRE_RADIUS * (1.0 + SCALE_PER_STACK * np.asarray(stacks, dtype=float))


def explosion_damage(stacks, difficulty: str):
    heroic = difficulty.endswith("h")
    raid = difficulty.startswith("25")
    return (1500.0 + 1250.0 * np.asarray(stacks, dtype=float)) * (1.25 if heroic else 1.0) * (1.5 if raid else 1.0)


def clip_platform(pos: np.ndarray) -> np.ndarray:
    r = np.hypot(pos[..., 0], pos[..., 1])
    over = r > PLATFORM_R
    if not over.any():
        return pos
    return np.where(over[..., None], pos * (PLATFORM_R / np.maximum(r, 1e-9))[..., None], pos)


@dataclass
class Episode:
    """Every random draw of a batch, made at reset: the casts, their targets and every clock."""
    cast_at: np.ndarray      # (B, K)
    target: np.ndarray       # (B, K) member index
    dot_at: np.ndarray       # (B, K, DOT_TICKS) debuff ticks; the last one is also its expiry
    fire_jit: np.ndarray     # (B, K) phase of the fire's 1 s ticks after its summon
    meteor_at: np.ndarray    # (B, M) impact times
    meteor_pick: np.ndarray  # (B, M) member under each marker (placed METEOR_MARK_S before the impact)
    breath_at: np.ndarray    # (B, Q) breath landings (cast end)
    tank: np.ndarray         # (B,) Halion's victim: never a Combustion target, the breath's aim
    perceive: np.ndarray     # (B, N) each body's perception delay after an event (the engine's AI update)
    parity0: np.ndarray      # (B,) the meteor ping-pong's parity at the start


def draw_episode(rng: np.random.Generator, role: np.ndarray, alive: np.ndarray, bot: np.ndarray, casts: int = 3,
                 diffs: tuple[float, float] = A.DIFFS_S, perceive_floor: float = 0.10,
                 perceive_spread: float = 0.20, tank: np.ndarray | None = None, meteors: bool = True) -> Episode:
    """`casts` consecutive Combustions on random bots (never the boss's victim, never the owner: his carry is his
    own), with the meteors and breaths around them. The owner is a body and a target of meteors. Without `meteors`
    none falls (a replay keeps the ping-pong parity it is given)."""
    b, n = role.shape
    d = rng.uniform(diffs[0], diffs[1], b)
    held = (rng.random((b, casts)) < BREATH_CAST / np.mean(BREATH_EVERY)) * rng.uniform(0, BREATH_CAST, (b, casts))
    steps = np.where(np.arange(casts)[None] == 0, 0.0, REPEAT_S + held)
    cast_at = np.cumsum(steps, axis=1)
    if tank is None:
        tank = np.argmax((role == 0) & alive, axis=1)
    eligible = alive & bot
    eligible[np.arange(b), tank] = False
    target = np.zeros((b, casts), dtype=np.int64)
    for i in range(b):
        idx = np.flatnonzero(eligible[i])
        target[i] = rng.choice(idx, casts) if len(idx) else 0
    dot = cast_at[..., None] + DOT_EVERY * np.arange(1, DOT_TICKS + 1)[None, None] + \
        rng.uniform(0, 1, (b, casts, DOT_TICKS)) * d[:, None, None]
    fire_jit = rng.uniform(0, 1, (b, casts)) * d[:, None]
    span = float(cast_at[:, -1].max()) + DURATION + FIRE_LIFE
    m = int(math.ceil((span + 2 * METEOR_EVERY) / METEOR_EVERY))
    meteor_at = rng.uniform(-METEOR_EVERY, 0.0, b)[:, None] + METEOR_EVERY * np.arange(m)[None]
    if not meteors:
        meteor_at = np.full_like(meteor_at, np.inf)
    meteor_pick = np.zeros((b, m), dtype=np.int64)
    for i in range(b):
        idx = np.flatnonzero(alive[i])
        meteor_pick[i] = rng.choice(idx, m)
    q = int(math.ceil(span / BREATH_EVERY[0])) + 2
    breath_at = rng.uniform(-BREATH_EVERY[0], 0.0, b)[:, None] + np.cumsum(rng.uniform(*BREATH_EVERY, (b, q)), axis=1)
    perceive = perceive_floor + rng.uniform(0, perceive_spread, (b, n))
    parity0 = rng.integers(0, 2, b)
    return Episode(cast_at, target, dot, fire_jit, meteor_at, meteor_pick, breath_at, np.asarray(tank), perceive,
                   parity0)


@dataclass
class State:
    t: float
    difficulty: str
    ep: Episode
    pos: np.ndarray           # (B, N, 2)
    anchor: np.ndarray        # (B, N, 2) each body's own spot at the start
    role: np.ndarray          # (B, N)
    alive: np.ndarray         # (B, N): present and not lost in the run
    bot: np.ndarray           # (B, N)
    landed: np.ndarray        # (B, K) the cast landed on a living target
    carrying: np.ndarray      # (B, K)
    stacks: np.ndarray        # (B, K) the mark's stacks
    dot_k: np.ndarray         # (B, K) debuff ticks so far
    drop_at: np.ndarray       # (B, K) nan until dropped
    drop_how: np.ndarray      # (B, K) 0 not yet, 1 the rule's drop, 2 expiry, 3 death
    patch_c: np.ndarray       # (B, K, 2) the fire each cast left
    patch_r: np.ndarray       # (B, K) its real radius (0 before the drop)
    patch_k: np.ndarray       # (B, K) its ticks so far
    meteor_c: np.ndarray      # (B, M, 2) each meteor's impact point, nan until its marker is placed
    meteor_dir: np.ndarray    # (B, M) the flames' first line's angle (Halion -> marker)
    meteor_k: np.ndarray      # (B, M) flame ticks so far
    meteor_hit: np.ndarray    # (B, M) the impact is resolved
    breath_k: np.ndarray      # (B,) breaths resolved
    parity: np.ndarray        # (B,) the RS meteor ping-pong (which fixed spots are in use)
    fdot_stacks: np.ndarray   # (B, N) the heroic fire's debuff
    fdot_until: np.ndarray    # (B, N)
    taken: np.ndarray         # (B, N) damage taken
    window: np.ndarray | None  # (W, B, N) damage per step over the lethal window
    killed: np.ndarray        # (B, N)
    expl_hits: np.ndarray     # (B, K) bodies a cast's blast hit (never its carrier)
    fire_hits_other: np.ndarray  # (B, K) ticks of a cast's fire on anyone but its own carrier
    fire_hits_self: np.ndarray   # (B, K) ticks of a cast's fire on its own carrier
    carrier_damage: np.ndarray   # (B, K) its carrier's damage: the debuff, any fire while carrying, its own fire after
    fire_s: np.ndarray        # (B, N) seconds inside a live Combustion
    moving_s: np.ndarray      # (B, N)
    away_s: np.ndarray        # (B, N)
    meteor_hits: np.ndarray   # (B, N)
    breath_hits: np.ndarray   # (B, N)
    twilight: np.ndarray | None = None  # (B, N) in the twilight realm: outside the blast, and the fire unless heroic
    free: np.ndarray | None = None      # (B, N) moved by a replay (its own speed), not by a rule
    counted: np.ndarray | None = None   # (B, K) a cast the metrics count (a replay's earlier fires are not)
    lethal: bool = True                 # the deaths proxy (off when a replay takes deaths from the tracks)
    nitro_until: np.ndarray | None = None  # (B, N) Nitro Boosts runs out
    # (B, N) a replay's bodies whose realm is unknown now (an unbounded inferred twilight span): a hit the realm
    # decides (the blast; the fire outside heroic) is left out of the counts for them, whatever `twilight` says (the
    # log can hold no such hit on them either)
    unknown: np.ndarray | None = None
    unknown_hits: np.ndarray | None = None  # (B, K) such hits left out of the counts, as if those bodies stood physical
    w_idx: int = 0


def new_state(pos, role, alive, bot, ep: Episode, difficulty: str = "25h", t0: float = -5.0) -> State:
    if difficulty not in DIFFICULTIES:
        raise ValueError(f"difficulty {difficulty!r}: one of {DIFFICULTIES}")
    pos = clip_platform(np.asarray(pos, dtype=float))
    b, n = pos.shape[:2]
    k = ep.cast_at.shape[1]
    m = ep.meteor_at.shape[1]
    z = np.zeros((b, n))
    zk = np.zeros((b, k))
    return State(t=t0, difficulty=difficulty, ep=ep, pos=pos.copy(), anchor=pos.copy(),
                 role=np.asarray(role, dtype=np.int64), alive=np.asarray(alive, dtype=bool).copy(),
                 bot=np.asarray(bot, dtype=bool), landed=zk.astype(bool), carrying=zk.astype(bool),
                 stacks=zk.astype(np.int64), dot_k=zk.astype(np.int64), drop_at=np.full((b, k), np.nan),
                 drop_how=zk.astype(np.int64), patch_c=np.zeros((b, k, 2)), patch_r=zk.copy(),
                 patch_k=zk.astype(np.int64), meteor_c=np.full((b, m, 2), np.nan), meteor_dir=np.zeros((b, m)),
                 meteor_k=np.zeros((b, m), dtype=np.int64), meteor_hit=np.zeros((b, m), dtype=bool),
                 breath_k=np.zeros(b, dtype=np.int64), parity=ep.parity0.copy(), fdot_stacks=z.copy(),
                 fdot_until=np.full((b, n), -np.inf), taken=z.copy(), window=None, killed=z.astype(bool),
                 expl_hits=zk.copy(), fire_hits_other=zk.copy(), fire_hits_self=zk.copy(), carrier_damage=zk.copy(),
                 fire_s=z.copy(), moving_s=z.copy(), away_s=z.copy(), meteor_hits=z.copy(), breath_hits=z.copy(),
                 twilight=z.astype(bool), free=z.astype(bool), counted=np.ones((b, k), dtype=bool),
                 nitro_until=np.full((b, n), -np.inf), unknown_hits=zk.copy())


def seed_fires(state: State, mask: np.ndarray, center: np.ndarray, stacks: np.ndarray, drop_at: np.ndarray) -> None:
    """Fires already burning when a replay starts: for every (b, k) in mask, a cast dropped at `drop_at` (seconds,
    before the state's time) at `center` with a mark of `stacks`. They burn and hit as usual, but are not counted."""
    st = state
    st.landed |= mask
    st.carrying &= ~mask
    st.counted &= ~mask
    st.stacks = np.where(mask, stacks, st.stacks)
    st.dot_k = np.where(mask, DOT_TICKS, st.dot_k)
    st.drop_at = np.where(mask, drop_at, st.drop_at)
    st.drop_how = np.where(mask, 1, st.drop_how)
    st.patch_c = np.where(mask[..., None], center, st.patch_c)
    st.patch_r = np.where(mask, fire_radius(stacks), st.patch_r)
    done = np.floor(st.t - np.where(mask, drop_at, 0.0) - st.ep.fire_jit)
    st.patch_k = np.where(mask, np.maximum(done, 0).astype(np.int64), st.patch_k)
    st.ep.cast_at = np.where(mask, np.minimum(st.ep.cast_at, drop_at - 1.0), st.ep.cast_at)


def carrier_mask(state: State) -> np.ndarray:
    """(B, N) bodies carrying a debuff now."""
    b, k = state.carrying.shape
    out = np.zeros(state.pos.shape[:2], dtype=bool)
    rows = np.repeat(np.arange(b), k)
    np.logical_or.at(out, (rows, state.ep.target.ravel()), state.carrying.ravel())
    return out


def stop_time(state: State) -> float:
    """Past the last cast's latest possible fire (a column with no cast, at +inf, is ignored)."""
    casts = state.ep.cast_at[np.isfinite(state.ep.cast_at)]
    return (float(casts.max()) if casts.size else state.t) + DURATION + 1.0 + FIRE_LIFE + FIRE_EVERY


def _within(points: np.ndarray, centers: np.ndarray, radius) -> np.ndarray:
    """points (B, N, 2), centers (B, C, 2), radius (B, C) or scalar -> (B, C, N) inside (exact distance)."""
    d = points[:, None, :, :] - centers[:, :, None, :]
    r = np.asarray(radius, dtype=float)
    r = r[..., None] if r.ndim else r
    return np.hypot(d[..., 0], d[..., 1]) <= r


def _drop(state: State, mask: np.ndarray, at: np.ndarray, pts: np.ndarray, how: int, dmg: np.ndarray) -> None:
    """End the debuff of every (b, k) in mask at time `at`, with every body at `pts` (B, N, 2) then: the blast on
    the carrier's allies within 12 yd and the fire under the carrier, both sized by the mark."""
    if not mask.any():
        return
    st = state
    where = np.take_along_axis(pts, st.ep.target[..., None].repeat(2, -1), 1)  # (B, K, 2)
    st.carrying = st.carrying & ~mask
    st.drop_at = np.where(mask, at, st.drop_at)
    st.drop_how = np.where(mask, how, st.drop_how)
    st.patch_c = np.where(mask[..., None], where, st.patch_c)
    st.patch_r = np.where(mask, fire_radius(st.stacks), st.patch_r)
    near = _within(pts, where, EXPLOSION_R) & st.alive[:, None, :] & mask[..., None]
    b, k = mask.shape
    near[np.arange(b)[:, None], np.arange(k)[None], st.ep.target] = False  # never the carrier
    hit = near & ~st.twilight[:, None, :]  # the carrier's own realm: the physical one
    if st.unknown is None:
        st.expl_hits += hit.sum(-1)
    else:
        st.expl_hits += (hit & ~st.unknown[:, None, :]).sum(-1)
        st.unknown_hits += (near & st.unknown[:, None, :]).sum(-1)
    dmg += (hit * explosion_damage(st.stacks, st.difficulty)[..., None]).sum(1)
    if KNOCKBACK_YD > 0:
        d = st.pos[:, None] - where[:, :, None]
        u = d / np.maximum(np.hypot(d[..., 0], d[..., 1]), 1e-6)[..., None]
        st.pos = clip_platform(st.pos + (hit[..., None] * u * KNOCKBACK_YD).sum(1))


def advance(state: State, vel: np.ndarray, drop: np.ndarray | None, dt: float) -> None:
    """Move every body at its velocity (B, N, 2) for dt seconds; `drop` (B, N) asks for each carrier's debuff to end
    now (the bots' scripted removal). Resolves casts, debuff ticks and expiry, blasts, fire ticks, meteors and
    breaths at their own moments inside the step."""
    if dt > MAX_DT + 1e-9:
        raise ValueError(f"step {dt} s is longer than {MAX_DT} s")
    st, ep = state, state.ep
    b, n = st.pos.shape[:2]
    k = ep.cast_at.shape[1]
    rows = np.arange(b)[:, None]
    t0, t1 = st.t, st.t + dt
    if st.window is None:
        st.window = np.zeros((max(1, int(round(LETHAL_WINDOW_S / dt))), b, n))
    dmg = np.zeros((b, n))
    # Nitro Boosts: added on a carrier's AI update (once it perceives the debuff) whenever it is not on
    perceived = st.carrying & (t0 >= ep.cast_at + np.take_along_axis(ep.perceive, ep.target, 1))
    acting = np.zeros((b, n), dtype=bool)
    np.logical_or.at(acting, (np.repeat(np.arange(b), k), ep.target.ravel()), perceived.ravel())
    st.nitro_until = np.where(acting & (st.nitro_until <= t0), t0 + NITRO_S, st.nitro_until)
    cap = np.where(st.free, np.inf, A.RUN_SPEED * np.where(st.nitro_until > t0, NITRO, 1.0))
    speed = np.hypot(vel[..., 0], vel[..., 1])
    over = speed > cap * 1.0001
    if over.any():
        factor = np.where(over, np.minimum(cap, 1e9) / np.maximum(speed, 1e-9), 1.0)
        vel = vel * factor[..., None]
        speed = np.minimum(speed, cap)
    vel = np.where(st.alive[..., None], vel, 0.0)

    def at(tau):  # (B, N, 2) positions at times tau (B,) inside the step
        return st.pos + vel * np.clip(tau - t0, 0.0, dt)[:, None, None]

    # 1. the rule's drops, on the AI tick that asks (the step's start)
    if drop is not None:
        req = st.carrying & np.take_along_axis(np.asarray(drop, dtype=bool), ep.target, 1)
        _drop(st, req, np.full((b, k), t0), st.pos, 1, dmg)
    # 2. casts landing (a cast whose target already died is lost: its slot stays empty)
    lands = ~st.landed & (ep.cast_at > t0 - 1e-12) & (ep.cast_at <= t1) & \
        np.take_along_axis(st.alive, ep.target, 1)
    st.landed |= lands
    st.carrying |= lands
    st.stacks = np.where(lands, 1, st.stacks)
    st.dot_k = np.where(lands, 0, st.dot_k)
    # 3. the debuff's ticks (each adds a mark), the last one ends it
    nxt = np.take_along_axis(ep.dot_at, np.minimum(st.dot_k, DOT_TICKS - 1)[..., None], 2)[..., 0]
    tick = st.carrying & (st.dot_k < DOT_TICKS) & (nxt <= t1)
    if tick.any():
        st.stacks = st.stacks + tick
        st.dot_k = st.dot_k + tick
        np.add.at(dmg, (np.repeat(np.arange(b), k), ep.target.ravel()), (tick * DOT_DAMAGE).ravel())
        st.carrier_damage += tick * DOT_DAMAGE
        ends = tick & (st.dot_k >= DOT_TICKS)
        for j in np.flatnonzero(ends.any(0)):
            only = np.zeros_like(ends)
            only[:, j] = ends[:, j]
            _drop(st, only, nxt, at(np.where(ends[:, j], nxt[:, j], t0)), 2, dmg)
    # 4. the fire: one tick a second from a second after its summon, while it lives
    dropped = ~np.isnan(st.drop_at)
    due = np.where(dropped, st.drop_at + ep.fire_jit + FIRE_EVERY * (st.patch_k + 1), np.inf)
    fire = dropped & (due <= t1) & (due <= st.drop_at + FIRE_LIFE)
    if fire.any():
        tau = np.where(fire, due, t0)
        inside = np.zeros((b, k, n), dtype=bool)
        for j in range(k):
            if fire[:, j].any():
                inside[:, j] = _within(at(tau[:, j]), st.patch_c[:, j:j + 1], st.patch_r[:, j:j + 1])[:, 0]
        # the npc's phase (boss_halion.cpp HandleSummon): heroic, both realms; normal, the physical realm only
        heroic = st.difficulty.endswith("h")
        near = inside & fire[..., None] & st.alive[:, None, :]
        inside = near if heroic else near & ~st.twilight[:, None, :]
        counts = inside
        if st.unknown is not None and not heroic:
            counts = inside & ~st.unknown[:, None, :]
            st.unknown_hits += (near & st.unknown[:, None, :]).sum(-1)
        own = counts[rows, np.arange(k)[None], ep.target]  # (B, K)
        st.fire_hits_self += own
        st.fire_hits_other += counts.sum(-1) - own
        per = mean(FIRE_DAMAGE[st.difficulty])
        dmg += inside.sum(1) * per
        # the carrier's damage: its own fire any time, another fire while it still carries
        on_tgt = inside[:, :, None, :].repeat(k, 2)  # (B, K_src, K_cast, N)
        hit_cast = np.take_along_axis(on_tgt, ep.target[:, None, :, None].repeat(k, 1), 3)[..., 0]  # (B, src, cast)
        self_or_carrying = np.eye(k, dtype=bool)[None] | st.carrying[:, None, :]
        st.carrier_damage += (hit_cast & self_or_carrying).sum(1) * per
        hits = inside.sum(1)
        if FIRE_DOT[st.difficulty] > 0:
            st.fdot_stacks = np.where(st.fdot_until > t0, st.fdot_stacks, 0) + hits
            st.fdot_until = np.where(hits > 0, np.max(np.where(inside, tau[..., None], -np.inf), 1) + FIRE_DOT_S,
                                     st.fdot_until)
        st.patch_k = st.patch_k + fire
    # 5. meteors: the marker is placed on its body, the impact follows, then the flames
    _meteors(st, at, t0, t1)
    # 6. Flame Breath at his victim
    _breath(st, at, t0, t1)
    # 7. the heroic fire's debuff, 3000 (2000) every 2 s a stack
    if FIRE_DOT[st.difficulty] > 0:
        live = np.clip(st.fdot_until - t0, 0.0, dt)
        dmg += st.fdot_stacks * FIRE_DOT[st.difficulty] / 2.0 * live * st.alive
    # 8. move, then account
    st.pos = clip_platform(st.pos + vel * dt)
    st.moving_s += (speed > 0.05) * dt * st.alive
    off = st.pos - st.anchor
    st.away_s += (np.hypot(off[..., 0], off[..., 1]) > A.IN_RANGE_YD[st.role]) * dt * st.alive
    live_patch = dropped & (t1 < st.drop_at + FIRE_LIFE)
    if live_patch.any():
        ins = _within(st.pos, st.patch_c, st.patch_r) & live_patch[..., None]
        st.fire_s += ins.any(1) * dt * st.alive
    dmg *= st.alive
    st.taken += dmg
    st.window[st.w_idx % len(st.window)] = dmg
    st.w_idx += 1
    hp = np.where(st.role == 0, HP_TANK, HP_OTHER)
    lost = st.alive & (st.window.sum(0) >= hp) & st.lethal
    if lost.any():
        st.killed |= lost
        st.alive &= ~lost
        gone = st.carrying & np.take_along_axis(lost, ep.target, 1)
        if gone.any():  # a carrier's death ends the debuff too: its blast lands in this step's window
            late = np.zeros((b, n))
            _drop(st, gone, np.full((b, k), t1), st.pos, 3, late)
            late *= st.alive
            st.taken += late
            st.window[(st.w_idx - 1) % len(st.window)] += late
    st.t = t1


def _flames(center: np.ndarray, angle: np.ndarray) -> np.ndarray:
    """(..., 1 + 4 x FLAMES_PER_LINE, 2): the fire under the marker, then four straight lines of flames."""
    lines = angle[..., None] + np.arange(4) * (np.pi / 2)
    dist = FLAME_STEP * np.arange(1, FLAMES_PER_LINE + 1)
    off = np.stack([np.cos(lines)[..., None] * dist, np.sin(lines)[..., None] * dist], -1)  # (..., 4, F, 2)
    pts = center[..., None, None, :] + off
    return np.concatenate([center[..., None, :], pts.reshape(*pts.shape[:-3], -1, 2)], -2)


def flame_alive(since: float | np.ndarray) -> np.ndarray:
    """(..., 1 + 4F) which of a meteor's fires burn `since` seconds after its impact."""
    since = np.asarray(since, dtype=float)[..., None]
    j = np.concatenate([[0.0], np.tile(np.arange(FLAMES_PER_LINE, dtype=float), 4)])
    born = j * FLAME_SPREAD_S
    life = np.concatenate([[CENTER_FIRE_LIFE], np.full(4 * FLAMES_PER_LINE, FLAME_LIFE)])
    return (since >= born) & (since < born + life)


def _meteors(st: State, at, t0: float, t1: float) -> None:
    ep = st.ep
    b, m = ep.meteor_at.shape
    place = ep.meteor_at - METEOR_MARK_S
    new = np.isnan(st.meteor_c[..., 0]) & (place > t0 - 1e-12) & (place <= t1)
    if new.any():
        for j in np.flatnonzero(new.any(0)):
            sel = new[:, j]
            p = at(place[:, j])[np.arange(b), ep.meteor_pick[:, j]]
            st.meteor_c[:, j] = np.where(sel[:, None], p, st.meteor_c[:, j])
            st.meteor_dir[:, j] = np.where(sel, np.arctan2(p[:, 1], p[:, 0]), st.meteor_dir[:, j])
            st.parity = np.where(sel & meteor_flips(p), 1 - st.parity, st.parity)
    impact = ~st.meteor_hit & ~np.isnan(st.meteor_c[..., 0]) & (ep.meteor_at <= t1)
    if impact.any():
        for j in np.flatnonzero(impact.any(0)):
            sel = impact[:, j]
            pts = at(ep.meteor_at[:, j])
            hit = _within(pts, st.meteor_c[:, j:j + 1], METEOR_R)[:, 0] & st.alive & sel[:, None]
            st.meteor_hits += hit
        st.meteor_hit |= impact
    due = ep.meteor_at + FIRE_EVERY * (st.meteor_k + 1)
    tick = st.meteor_hit & (due <= t1) & (due < ep.meteor_at + CENTER_FIRE_LIFE + 0.5)
    if tick.any():
        for j in np.flatnonzero(tick.any(0)):
            sel = tick[:, j]
            fl = _flames(st.meteor_c[:, j], st.meteor_dir[:, j])  # (B, F, 2)
            on = flame_alive(due[:, j] - ep.meteor_at[:, j]) & sel[:, None]
            inside = _within(at(due[:, j]), fl, FLAME_R) & on[..., None] & st.alive[:, None, :]
            st.meteor_hits += inside.sum(1)
        st.meteor_k = st.meteor_k + tick


def _breath(st: State, at, t0: float, t1: float) -> None:
    ep = st.ep
    b = len(st.pos)
    q = ep.breath_at.shape[1]
    nxt = ep.breath_at[np.arange(b), np.minimum(st.breath_k, q - 1)]
    fire = (st.breath_k < q) & (nxt <= t1)
    if not fire.any():
        return
    pts = at(np.where(fire, nxt, t0))
    aim = pts[np.arange(b), ep.tank]
    ang = np.arctan2(aim[:, 1], aim[:, 0])
    d = np.hypot(pts[..., 0], pts[..., 1])
    off = np.abs((np.arctan2(pts[..., 1], pts[..., 0]) - ang[:, None] + np.pi) % (2 * np.pi) - np.pi)
    hit = (d <= BREATH_R) & (off <= BREATH_HALF_ANGLE) & st.alive & fire[:, None]
    st.breath_hits += hit
    st.breath_k = st.breath_k + fire
