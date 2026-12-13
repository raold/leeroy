"""Lady Deathwhisper's Death and Decay as a fast, batched numpy simulation: the reference implementation.

Facts, read on 2026-12-12 from this server's core and its client data:
- `boss_lady_deathwhisper.cpp`: EVENT_SPELL_DEATH_AND_DECAY first at 10 s, then `Repeat(22s, 30s)`, cast on
  `SelectTarget(SelectTargetMethod::Random)` (the threat list: anyone, tanks and pets included).
- Spell.dbc, ids 71001 / 72108 / 72109 / 72110 (10 / 25 / 10H / 25H): instant; effect 27 (persistent area aura),
  aura 3 (periodic damage) every 1000 ms; duration 10000 ms; SpellRadius row 14 = 8 yd; AttributesEx5 0x200,
  SPELL_ATTR5_EXTRA_INITIAL_PERIOD, so it ticks once on its first update after it lands and then every second:
  11 ticks in all (a combat log of this server shows exactly that).
- `DynObjAura::FillTargetMap` tests `IsWithinDistInMap(u, radius, true, false, true)`: the target's own combat reach
  (1.5 yd for players) counts, so a body within 9.5 yd of the centre is inside.
- `Aura::UpdateOwner` re-reads who has the aura every UPDATE_TARGET_MAP_INTERVAL (500 ms) of map time, rounded up to
  the next map update. Damage ticks only bodies that hold the aura at the tick, so a body that has already walked
  out still takes a tick until the next target-map update removes it.

Time 0 is the moment the effect lands. Every per-cast clock (map update spacing, tick jitter) is drawn once at reset,
so a step is deterministic given the state and the velocities: the batched Torch environment must match it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SPELLS = {"10": 71001, "25": 72108, "10h": 72109, "25h": 72110}
RADIUS = 8.0
TARGET_REACH = 1.5
R_EFF = RADIUS + TARGET_REACH
DURATION = 10.0
AMPLITUDE = 1.0
TICKS = 11  # the initial tick plus ten more
TARGET_MAP_INTERVAL = 0.5
FIRST_CAST_S = 10.0
REPEAT_S = (22.0, 30.0)
RUN_SPEED = 7.0  # yd/s, a player's base run speed
ROLES = ("tank", "healer", "melee", "ranged")
MAX_AGENTS = 25
MAX_STEP_S = 0.25  # at most one target-map update and one tick fall in a step this short
# DPS-loss proxy: a member farther than this from its spot is out of its job's range (melee and tanks lose their
# target; a caster can stand anywhere near its spot), and every second spent moving counts too.
IN_RANGE_YD = np.array([3.0, 20.0, 3.0, 20.0])
DIFFS_S = (0.10, 0.30)  # map update spacing on this server under a raid's load (a raid log fits 0.2-0.3)
OWNER_GUID = "1"  # Leeroy.HumanGuid


@dataclass
class Layout:
    """One cast's bodies: positions where the effect landed, roles, and who was alive."""
    pos: np.ndarray            # (N, 2) yards
    role: np.ndarray           # (N,) index into ROLES
    alive: np.ndarray          # (N,) bool
    kind: str = "his"          # his raid or an offline raid
    size: int = 25
    source: str = ""           # pull id and cast second, for reports
    guids: list = field(default_factory=list)
    bot: np.ndarray | None = None  # (N,) bool: a bot (the owner is a body and a target, never a bot to score)
    pull: str = ""             # pull id and start
    cast_s: float = 0.0        # the cast's second in the pull (floored, as the boss track stores it)
    at_s: float = 0.0          # the moment the positions were read (the exact cast time when a log gives it)

    def padded(self, n: int = MAX_AGENTS) -> "Layout":
        k = len(self.role)
        pos = np.zeros((n, 2))
        pos[:k] = self.pos
        pos[k:] = self.pos[0] + 1000.0  # padding stands far away, dead
        role = np.zeros(n, dtype=np.int64)
        role[:k] = self.role
        alive = np.zeros(n, dtype=bool)
        alive[:k] = self.alive
        bot = np.zeros(n, dtype=bool)
        bot[:k] = True if self.bot is None else self.bot
        return Layout(pos, role, alive, self.kind, self.size, self.source, list(self.guids), bot, self.pull,
                      self.cast_s, self.at_s)


@dataclass
class Clocks:
    """Per-run clocks, (B, ...) arrays in seconds from the landing. Unused slots hold +inf."""
    updates: np.ndarray  # target-map updates: 0 (the landing), then every 500 ms rounded up to a map update; end last
    ticks: np.ndarray    # (B, TICKS) damage ticks
    end: np.ndarray      # (B,) the effect is gone
    landing: np.ndarray | None = None  # (B,) when it lands (0 unless shifted); every other time already includes it

    def __post_init__(self):
        if self.landing is None:
            self.landing = np.zeros(len(self.end))

    def shifted(self, by: np.ndarray) -> "Clocks":
        """The same clocks with the landing moved `by` seconds later per run."""
        by = np.asarray(by, dtype=float)
        return Clocks(self.updates + by[:, None], self.ticks + by[:, None], self.end + by, self.landing + by)


def sample_clocks(rng: np.random.Generator, batch: int, diffs: tuple[float, float] = DIFFS_S) -> Clocks:
    d = rng.uniform(diffs[0], diffs[1], batch)
    first_tick = rng.uniform(0.0, 1.0, batch) * d + 0.01
    later = np.arange(1, TICKS)[None, :] + (rng.uniform(0.0, 1.0, (batch, TICKS - 1)) - 0.5) * d[:, None] * 0.5
    ticks = np.concatenate([first_tick[:, None], later], axis=1)
    end = np.maximum(DURATION, ticks[:, -1]) + 0.005
    slots = int(np.ceil(DURATION / TARGET_MAP_INTERVAL)) + 2
    gaps = TARGET_MAP_INTERVAL + rng.uniform(0.0, 1.0, (batch, slots)) * d[:, None]
    updates = np.concatenate([np.zeros((batch, 1)), np.cumsum(gaps, axis=1)], axis=1)
    return _close(updates, ticks, end)


def fixed_clocks(updates: list[float], ticks: list[float], end: float, batch: int) -> Clocks:
    """Clocks read off a log, the same for every run of the batch."""
    u = np.tile(np.asarray(updates, dtype=float), (batch, 1))
    t = np.tile(np.asarray(ticks, dtype=float), (batch, 1))
    return _close(u, t, np.full(batch, float(end)))


def _close(updates: np.ndarray, ticks: np.ndarray, end: np.ndarray) -> Clocks:
    # An update closer than a step to the end merges into the end's own removal: one update per step at most.
    updates = np.where(updates < end[:, None] - MAX_STEP_S, updates, np.inf)
    updates = np.sort(np.concatenate([updates, end[:, None]], axis=1), axis=1)
    ticks = np.where(ticks <= end[:, None], ticks, np.inf)
    return Clocks(updates, ticks, end)


@dataclass
class State:
    """Everything that changes during a run; (B, N) unless noted."""
    t: float
    pos: np.ndarray          # (B, N, 2)
    anchor: np.ndarray       # (B, N, 2) each member's own spot
    role: np.ndarray         # (B, N)
    alive: np.ndarray        # (B, N) bool
    center: np.ndarray       # (B, 2) where the effect lands (set at the landing when it follows a target)
    clocks: Clocks
    u_idx: np.ndarray        # (B,) next target-map update
    k_idx: np.ndarray        # (B,) next tick
    aura: np.ndarray         # (B, N) bool: holds the aura (takes the next tick)
    applied_at: np.ndarray   # (B, N) when the current stay began (nan outside)
    first_hit_at: np.ndarray  # (B, N) the stay's first tick (nan before)
    hits: np.ndarray         # (B, N) ticks taken
    inside_s: np.ndarray     # (B, N) seconds holding the aura
    moving_s: np.ndarray     # (B, N)
    away_s: np.ndarray       # (B, N) seconds out of range of its spot
    entries: np.ndarray | None = None  # (B, N) times the aura was applied (stays begun), as tg_member debuff counts
    target: np.ndarray | None = None  # (B,) the member it is cast on, -1 for a fixed centre
    stays: list = field(default_factory=list)       # durations of finished stays (aura applied -> removed)
    stay_roles: list = field(default_factory=list)  # their roles
    hit_to_exit: list = field(default_factory=list)  # first tick of a stay -> its removal
    stay_bodies: list = field(default_factory=list)  # each stay's body, as a flat index b * N + n
    hit_to_exit_bodies: list = field(default_factory=list)


def new_state(layouts: list[Layout], centers: np.ndarray | None, clocks: Clocks, t0: float = 0.0,
              targets: np.ndarray | None = None) -> State:
    return state_from_arrays(np.stack([lay.pos for lay in layouts]), np.stack([lay.role for lay in layouts]),
                             np.stack([lay.alive for lay in layouts]), centers, clocks, t0, targets)


def state_from_arrays(pos: np.ndarray, role: np.ndarray, alive: np.ndarray, centers: np.ndarray | None,
                      clocks: Clocks, t0: float = 0.0, targets: np.ndarray | None = None) -> State:
    """A run's start. The effect lands either on fixed `centers`, or (targets >= 0) wherever that member stands at
    the landing, as the core's instant cast on its random target does."""
    pos = np.asarray(pos, dtype=float)
    b, n = pos.shape[:2]
    targets = np.full(b, -1, dtype=np.int64) if targets is None else np.asarray(targets, dtype=np.int64)
    if centers is None:
        centers = pos[np.arange(b), np.maximum(targets, 0)]
    nan = np.full((b, n), np.nan)
    zeros = np.zeros((b, n))
    return State(t=t0, pos=pos.copy(), anchor=pos.copy(), role=np.asarray(role, dtype=np.int64),
                 alive=np.asarray(alive, dtype=bool), center=np.asarray(centers, dtype=float),
                 clocks=clocks, u_idx=np.zeros(b, dtype=np.int64), k_idx=np.zeros(b, dtype=np.int64),
                 aura=np.zeros((b, n), dtype=bool), applied_at=nan.copy(), first_hit_at=nan.copy(),
                 hits=zeros.copy(), inside_s=zeros.copy(), moving_s=zeros.copy(), away_s=zeros.copy(),
                 entries=zeros.copy(), target=targets)


def inside(pos: np.ndarray, center: np.ndarray) -> np.ndarray:
    """(B, N) bodies within the effect's reach of its centre."""
    d = pos - center[:, None, :]
    return np.hypot(d[..., 0], d[..., 1]) < R_EFF


def advance(state: State, vel: np.ndarray, dt: float, record: bool = True) -> np.ndarray:
    """Move every body at its velocity (B, N, 2) for dt seconds and resolve the effect's clocks exactly in between.

    Returns the ticks taken in this step, (B, N). At most one target-map update and one tick fall in a step of
    MAX_STEP_S or less; they are taken in time order.
    """
    if dt > MAX_STEP_S + 1e-9:
        raise ValueError(f"step {dt} s is longer than {MAX_STEP_S} s")
    speed = np.hypot(vel[..., 0], vel[..., 1])
    over = speed > RUN_SPEED * 1.0001
    if over.any():
        vel = np.where(over[..., None], vel * (RUN_SPEED / np.maximum(speed, 1e-9))[..., None], vel)
        speed = np.minimum(speed, RUN_SPEED)
    vel = np.where(state.alive[..., None], vel, 0.0)
    b = np.arange(len(state.pos))
    t0, t1 = state.t, state.t + dt
    clocks = state.clocks
    # the effect lands under its target, where the target is at that moment
    lands = (state.target >= 0) & (clocks.landing >= t0) & (clocks.landing < t1)
    if lands.any():
        tgt = np.maximum(state.target, 0)
        at = state.pos[b, tgt] + vel[b, tgt] * (clocks.landing - t0)[:, None]
        state.center = np.where(lands[:, None], at, state.center)
    u = clocks.updates[b, np.minimum(state.u_idx, clocks.updates.shape[1] - 1)]
    u = np.where(state.u_idx < clocks.updates.shape[1], u, np.inf)
    k = clocks.ticks[b, np.minimum(state.k_idx, clocks.ticks.shape[1] - 1)]
    k = np.where(state.k_idx < clocks.ticks.shape[1], k, np.inf)
    has_u = u < t1
    has_k = k < t1
    tick_first = has_k & (~has_u | (k < u))

    old = state.aura
    kk = np.broadcast_to(k[:, None], old.shape)
    # a tick before the update hits the old holders
    hit_a = tick_first[:, None] & old
    state.first_hit_at = np.where(hit_a & np.isnan(state.first_hit_at), kk, state.first_hit_at)
    # the update re-reads who is inside, at the update's own time
    pu = state.pos + vel * np.where(has_u, u - t0, 0.0)[:, None, None]
    live = (u < clocks.end)[:, None]
    new = np.where(has_u[:, None], inside(pu, state.center) & live & state.alive, old)
    if has_u.any():
        uu = np.broadcast_to(u[:, None], old.shape)
        applied = new & ~old
        removed = old & ~new
        if record and removed.any():
            state.stays.extend((uu - state.applied_at)[removed].tolist())
            state.stay_roles.extend(state.role[removed].tolist())
            state.stay_bodies.extend(np.flatnonzero(removed).tolist())
            hit = removed & ~np.isnan(state.first_hit_at)
            state.hit_to_exit.extend((uu - state.first_hit_at)[hit].tolist())
            state.hit_to_exit_bodies.extend(np.flatnonzero(hit).tolist())
        state.applied_at = np.where(applied, uu, np.where(removed, np.nan, state.applied_at))
        state.entries = state.entries + applied
        state.first_hit_at = np.where(removed | applied, np.nan, state.first_hit_at)
    # a tick after the update hits the new holders
    hit_c = (has_k & ~tick_first)[:, None] & new
    state.first_hit_at = np.where(hit_c & np.isnan(state.first_hit_at), kk, state.first_hit_at)
    taken = (hit_a | hit_c).astype(float)

    held_before = np.where(has_u, u - t0, dt)[:, None]
    state.inside_s += old * held_before + new * (dt - held_before)
    state.hits += taken
    state.pos = state.pos + vel * dt
    state.moving_s += (speed > 0.05) * dt * state.alive
    off = state.pos - state.anchor
    rng_yd = IN_RANGE_YD[state.role]
    state.away_s += (np.hypot(off[..., 0], off[..., 1]) > rng_yd) * dt * state.alive
    state.aura = new
    state.u_idx = state.u_idx + has_u
    state.k_idx = state.k_idx + has_k
    state.t = t1
    return taken


def close_stays(state: State) -> None:
    """Count the stays still open when a run stops (normally none: the effect's end removes everyone)."""
    open_ = state.aura
    if open_.any():
        state.stays.extend((state.t - state.applied_at)[open_].tolist())
        state.stay_roles.extend(state.role[open_].tolist())
        state.stay_bodies.extend(np.flatnonzero(open_).tolist())


# --- layouts from real pulls -------------------------------------------------------------------------------------

def _at(track: list, s: float):
    """Position on a 1 Hz track at second s (linear between samples), and the hp there; None if not covered."""
    lo = hi = None
    for row in track:
        if row[0] <= s:
            lo = row
        if row[0] >= s:
            hi = row
            break
    if lo is None or hi is None:
        return None
    if hi[0] == lo[0]:
        return lo[1], lo[2], lo[3]
    f = (s - lo[0]) / (hi[0] - lo[0])
    return lo[1] + f * (hi[1] - lo[1]), lo[2] + f * (hi[2] - lo[2]), lo[3] if f < 0.5 else hi[3]


def layout_at(pull: dict, second: float) -> Layout | None:
    """Every tracked member of a pull where it stood at `second` after the pull's start."""
    pos, role, alive, guids = [], [], [], []
    for guid, info in sorted(pull["members"].items(), key=lambda kv: int(kv[0])):
        track = pull["tracks"].get(guid)
        at = _at(track, second) if track else None
        if at is None:
            continue
        pos.append(at[:2])
        role.append(ROLES.index(info["role"]))
        alive.append(at[2] is None or at[2] > 0)
        guids.append(guid)
    if not pos:
        return None
    return Layout(np.asarray(pos, float), np.asarray(role, np.int64), np.asarray(alive, bool), kind=pull["kind"],
                  size=pull["size"], source=f"{pull['id']}@{pull['start_ms']}+{second:g}", guids=guids,
                  bot=np.asarray([g != OWNER_GUID for g in guids]), pull=f"{pull['id']}@{pull['start_ms']}")


def layouts_from_pulls(pulls: list[dict], frac: float = 0.5) -> list[Layout]:
    """One layout per Death and Decay cast of every stored pull: members' positions `frac` into the cast's second
    (the boss track floors cast times to the second; a pull's `dnd_exact` gives the exact second where a combat log
    has it), roles, and who was alive."""
    out = []
    for pull in pulls:
        exact = pull.get("dnd_exact", {})
        for cast_s in pull["dnd_casts"]:
            at_s = exact.get(str(cast_s), cast_s + frac)
            lay = layout_at(pull, at_s)
            if lay is not None:
                lay.cast_s, lay.at_s = cast_s, at_s
                out.append(lay)
    return out


def load_pulls(data_dir: Path) -> list[dict]:
    return json.loads((Path(data_dir) / "pulls.json").read_text(encoding="utf-8"))


def random_targets(rng: np.random.Generator, layouts: list[Layout]) -> np.ndarray:
    """The core's random target: any living member (SelectTarget(SelectTargetMethod::Random) on the threat list)."""
    return np.array([rng.choice(np.flatnonzero(lay.alive)) for lay in layouts], dtype=np.int64)


def random_centers(rng: np.random.Generator, layouts: list[Layout]) -> np.ndarray:
    """The core's random target: any living member, the effect centred on it."""
    out = np.zeros((len(layouts), 2))
    for i, lay in enumerate(layouts):
        idx = np.flatnonzero(lay.alive)
        out[i] = lay.pos[rng.choice(idx)]
    return out
