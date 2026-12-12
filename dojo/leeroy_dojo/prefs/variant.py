"""Variant maker: apply knob settings to recorded bot paths offline (post-processing, no dojo, no server).

Per member: moves (runs of seconds above 0.7 yd/s) are delayed by an ex-Gaussian draw plus a member offset; a spacing
pass keeps members apart; standing members get Poisson facing nudges. All random draws are common random numbers keyed
by (seed, guid, leg): the same seed under two settings differs only by the knobs, and a knob moves the result smoothly.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .knobs import RAW, Setting, clamp
from .traces import Clip, Track, moving_seconds, sample_track

FPS = 10
MOVE_THRESH = 0.7  # yd/s: faster is moving
URGENT_WINDOW_S = 3.0  # a move starting this soon after a boss cast answers it
URGENT_MIN_YD = 4.0
SLEW_DEG_S = 360.0
FACE_CAP_DEG = 60.0
FACE_LMAX = 0.5
MELEE_FACTOR = 0.4
FOLLOW_ALPHA = 0.3  # per frame low pass on the spacing displacement (about 0.3 s)


@dataclass
class MemberFrames:
    guid: int
    role: str
    cls: int
    x: list[float]
    y: list[float]
    heading: list[float]
    state: list[int]  # 0 absent, 1 alive, 2 dead


@dataclass
class Frames:
    seconds: float
    fps: int
    members: list[MemberFrames]
    boss: tuple[list[float], list[float]] | None
    deaths: list[tuple[float, float, float]]
    casts: list[float]
    setting: Setting
    metrics: dict = field(default_factory=dict)

    @property
    def n(self) -> int:
        return int(round(self.seconds * self.fps)) + 1


def _exg(rng: random.Random, mu: float, sigma: float, tau: float) -> float:
    z = rng.gauss(0.0, 1.0)
    u = -math.log(1.0 - rng.random())
    return mu + sigma * z + tau * u


def _legs(tr: Track, clip: Clip) -> list[dict]:
    legs = []
    for s, e in moving_seconds(tr.t, tr.x, tr.y, MOVE_THRESH):
        a, b = sample_track(tr, s), sample_track(tr, e)
        if not a or not b:
            continue
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        urgent = length >= URGENT_MIN_YD and any(0 <= s - c <= URGENT_WINDOW_S for c in clip.casts)
        legs.append({"s": s, "e": e, "urgent": urgent})
    return legs


def _delays(tr: Track, legs: list[dict], setting: Setting, clip: Clip, seed) -> list[float]:
    off_rng = random.Random(f"{seed}:{tr.guid}:offset")
    offset = off_rng.gauss(0.0, 1.0) * setting["offset_sd"]
    out = []
    for i, leg in enumerate(legs):
        rng = random.Random(f"{seed}:{tr.guid}:{i}")
        if leg["urgent"]:
            mu = setting["urgent_mu"]
            d = _exg(rng, mu, 0.17 * mu, 0.43 * mu) + offset
        else:
            mu = setting["normal_mu"]
            d = _exg(rng, mu, 0.2 * mu, 2.0 * mu) + 1.5 * offset
        gap = (legs[i + 1]["s"] if i + 1 < len(legs) else clip.seconds + 5) - leg["e"] - 0.1
        out.append(max(0.0, min(d, gap)))
    return out


def _warp_position(tr: Track, legs: list[dict], delays: list[float], t: float):
    """The member's position at t with every move delayed: hold, play the move late, hold at its end."""
    k = -1
    for i, leg in enumerate(legs):
        if leg["s"] <= t:
            k = i
        else:
            break
    if k < 0:
        return sample_track(tr, t)
    leg, d = legs[k], delays[k]
    if t < leg["s"] + d:
        return sample_track(tr, leg["s"])
    if t <= leg["e"] + d:
        return sample_track(tr, t - d)
    nxt = legs[k + 1]["s"] if k + 1 < len(legs) else None
    if nxt is not None and t >= nxt:
        return sample_track(tr, t)
    return sample_track(tr, leg["e"])


def relax(xs: list[float], ys: list[float], radius: list[float], fixed: list[bool], iters: int = 12):
    """Push members apart until each pair is at least max(radius) away; fixed members do not move."""
    n = len(xs)
    px, py = list(xs), list(ys)
    for _ in range(iters):
        moved = False
        for i in range(n):
            for j in range(i + 1, n):
                need = max(radius[i], radius[j])
                if need <= 0 or (fixed[i] and fixed[j]):
                    continue
                dx, dy = px[j] - px[i], py[j] - py[i]
                d = math.hypot(dx, dy)
                if d >= need:
                    continue
                if d < 1e-6:
                    ang = (i * 2.399963 + j) % (2 * math.pi)  # deterministic split of exact stacks
                    dx, dy, d = math.cos(ang) * 1e-3, math.sin(ang) * 1e-3, 1e-3
                push = need - d
                ux, uy = dx / d, dy / d
                if fixed[i]:
                    px[j] += ux * push
                    py[j] += uy * push
                elif fixed[j]:
                    px[i] -= ux * push
                    py[i] -= uy * push
                else:
                    px[i] -= ux * push / 2
                    py[i] -= uy * push / 2
                    px[j] += ux * push / 2
                    py[j] += uy * push / 2
                moved = True
        if not moved:
            break
    return px, py


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def _recorded_heading(tr: Track, t: float) -> float | None:
    if not tr.o:
        return None
    ts = tr.t
    if t <= ts[0]:
        return tr.o[0]
    if t >= ts[-1]:
        return tr.o[-1]
    lo = max(i for i in range(len(ts)) if ts[i] <= t)
    hi = min(lo + 1, len(ts) - 1)
    span = ts[hi] - ts[lo]
    f = 0.0 if span <= 0 else (t - ts[lo]) / span
    return tr.o[lo] + _wrap(tr.o[hi] - tr.o[lo]) * f


def _headings(tr: Track, xs, ys, state, boss, setting: Setting, seed, fps: int, seconds: float):
    n = len(xs)
    rng = random.Random(f"{seed}:{tr.guid}:face")
    nudges, t = [], 0.0
    while True:
        t += -math.log(1.0 - rng.random()) / FACE_LMAX
        if t > seconds:
            break
        nudges.append((t, rng.random(), rng.gauss(0.0, 1.0), 1 if rng.random() < 0.5 else -1))
    rate = setting["face_rate"]
    median = setting["face_median"]
    out, offset, ni, prev = [], 0.0, 0, None
    turns, standing_s = 0, 0
    for k in range(n):
        tk = k / fps
        a, b = max(0, k - 2), min(n - 1, k + 2)
        dist = math.hypot(xs[b] - xs[a], ys[b] - ys[a])
        moving = state[k] == 1 and dist / max((b - a) / fps, 1e-9) > MOVE_THRESH
        due = []
        while ni < len(nudges) and nudges[ni][0] <= tk:
            due.append(nudges[ni])
            ni += 1
        if moving:
            target = math.atan2(ys[b] - ys[a], xs[b] - xs[a])
            offset = 0.0
        else:
            rec = _recorded_heading(tr, tk)
            if rec is not None:
                target = rec
            elif boss:
                target = math.atan2(boss[1][k] - ys[k], boss[0][k] - xs[k])
            else:
                target = out[-1] if out else 0.0
            for _t, u, z, sign in due:
                if u < rate / FACE_LMAX and state[k] == 1:
                    size = min(120.0, max(3.0, median * math.exp(0.8 * z)))
                    offset = max(-FACE_CAP_DEG, min(FACE_CAP_DEG, offset + sign * size))
                    turns += 1
            standing_s += 1
        want = _wrap(target + math.radians(offset))
        if prev is None:
            cur = want
        else:
            step = _wrap(want - prev)
            lim = math.radians(SLEW_DEG_S) / fps
            cur = _wrap(prev + max(-lim, min(lim, step)))
        out.append(cur)
        prev = cur
    return out, turns, standing_s / fps


def make_variant(clip: Clip, setting: Setting | None, seed=7, fps: int = FPS) -> Frames:
    """Frames of the clip with the knobs applied; setting None (or RAW) is the recording as it is."""
    s = clamp(setting if setting is not None else RAW)
    seconds = clip.seconds
    n = int(round(seconds * fps)) + 1
    boss = None
    if clip.boss:
        bx, by = [], []
        for k in range(n):
            p = sample_track(clip.boss, k / fps) or ((bx[-1], by[-1], True) if bx else None)
            if p is None:
                bx = None
                break
            bx.append(p[0])
            by.append(p[1])
        boss = (bx, by) if bx else None
    xs, ys, state = [], [], []
    for tr in clip.members:
        legs = _legs(tr, clip)
        delays = _delays(tr, legs, s, clip, seed)
        mx, my, ms = [], [], []
        for k in range(n):
            tk = k / fps
            p = _warp_position(tr, legs, delays, tk)
            raw = sample_track(tr, tk)
            if p is None or raw is None:
                mx.append(mx[-1] if mx else 0.0)
                my.append(my[-1] if my else 0.0)
                ms.append(0)
            else:
                mx.append(p[0])
                my.append(p[1])
                ms.append(1 if raw[2] else 2)
        xs.append(mx)
        ys.append(my)
        state.append(ms)
    # spacing: roles decide the radius; tanks and the dead are fixed; the push is low-passed so nobody teleports
    r = s["space_r"]
    radius = [0.0 if m.role == "tank" else (r * MELEE_FACTOR if m.role == "melee" else r) for m in clip.members]
    nm = len(clip.members)
    dx_s = [0.0] * nm
    dy_s = [0.0] * nm
    nn_ranged = []
    out_x = [[] for _ in range(nm)]
    out_y = [[] for _ in range(nm)]
    for k in range(n):
        alive = [i for i in range(nm) if state[i][k] == 1]
        ax = [xs[i][k] for i in alive]
        ay = [ys[i][k] for i in alive]
        if r > 0 and len(alive) > 1:
            fixed = [clip.members[i].role == "tank" for i in alive]
            px, py = relax(ax, ay, [radius[i] for i in alive], fixed)
            tx = {i: px[j] - ax[j] for j, i in enumerate(alive)}
            ty = {i: py[j] - ay[j] for j, i in enumerate(alive)}
        else:
            tx, ty = {}, {}
        for i in range(nm):
            dx_s[i] += FOLLOW_ALPHA * (tx.get(i, 0.0) - dx_s[i])
            dy_s[i] += FOLLOW_ALPHA * (ty.get(i, 0.0) - dy_s[i])
            out_x[i].append(xs[i][k] + dx_s[i])
            out_y[i].append(ys[i][k] + dy_s[i])
        if k % fps == 0:
            ranged = [i for i in alive if clip.members[i].role in ("ranged", "healer")]
            for i in ranged:
                best = min((math.hypot(out_x[i][k] - out_x[j][k], out_y[i][k] - out_y[j][k])
                            for j in alive if j != i), default=None)
                if best is not None:
                    nn_ranged.append(best)
    members, turns_total, standing_total = [], 0, 0.0
    for i, tr in enumerate(clip.members):
        h, turns, standing = _headings(tr, out_x[i], out_y[i], state[i], boss, s, seed, fps, seconds)
        turns_total += turns
        standing_total += standing
        members.append(MemberFrames(tr.guid, tr.role, tr.cls, out_x[i], out_y[i], h, state[i]))
    nn_ranged.sort()
    metrics = {"nn_ranged_median_yd": round(nn_ranged[len(nn_ranged) // 2], 2) if nn_ranged else None,
               "nudges_per_standing_s": round(turns_total / standing_total, 3) if standing_total else None}
    return Frames(seconds, fps, members, boss, list(clip.deaths), list(clip.casts), s, metrics)
