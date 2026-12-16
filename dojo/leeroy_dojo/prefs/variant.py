"""Variant maker: apply knob settings to recorded bot paths offline (post-processing, no dojo, no server).

Each knob follows the native humanizer (origin/claude/humanizer at db9928de, modules/mod-leeroy/src), within what a
position replay can know. Where the replay must approximate, the approximation is named in the comment.

- H1 personal space: native acts only where the hazard exit, a follow spot moved off a hazard or the mechanic
  responder picks a spot (HumanizerJob.h, LeeroyHumanizer.h:14-17, :125-143): a crowded spot is replaced by an
  uncrowded one or the first one turned 30-90 degrees about the start. There is no idle spacing. The replay knows no
  hazards, so it takes the end spot of an URGENT move (the heuristic below) as the answer spot. Radius per member:
  ranged and healers U(2.5, 4.0) yd, melee U(1.0, 2.0), tanks none (LeeroyHumanizer.cpp:69-82), scaled by
  space_r / 3.25 so that 3.25 is native.
- H2 two delay classes, drawn once per answer (LeeroyHumanizer.h:72-74, .cpp:85-89): urgent mu .35 sigma .06 tau .15
  clamped to [0.15, 1.0] s; normal mu .5 sigma .1 tau 1.0 clamped to [0.15, 4.0] s, on a follow start from rest only
  (FollowHolds, .h:112-123). Member offsets are separate per class (sd .10 and .15), within 2 sd (.h:61-62).
  Approximations: URGENT = a move of at least 4 yd that starts within 3 s after a boss cast (hazards and mechanic
  spots are not recorded); FOLLOW START = any other move of a non-tank that starts after at least 2 s standing.
- H3 standing facing nudges (LeeroyHumanizer.h:145-165, .cpp:207-247): Poisson clock at face_rate over the seconds a
  member may turn; size log-normal (median face_median, log sd 1.15) clamped to [3, 150] degrees, signed at random;
  kept within 45 degrees of the direction it must face; never a tank in combat or a member mid-cast. Native turns with
  one SetFacingTo spline (HumanizerJob.cpp:345-347) and playerbots turns the bot back to its target at its next cast.
  Approximations: every clip is combat, so tanks never turn; a cast is unknown, so ranged and healers (who cast almost
  always) hold a turn for 1.5-2.5 s and then face their target again; melee hold it until they move. The spline's
  duration is not in the module (the core decides): the replay turns at 360 degrees a second.
- The owner (guid 1) is never delayed, spaced or turned.

All random draws are common random numbers keyed by (seed, guid, leg): the same seed under two settings differs only by
the knobs, and a knob moves the result smoothly. No frame moves a member faster than the recording plus SPACE_SPEED_YDS.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .knobs import Setting, clamp
from .traces import HUMAN_GUID, Clip, Track, moving_seconds, sample_track

FPS = 10
MOVE_THRESH = 0.7  # yd/s: faster is moving
URGENT_WINDOW_S = 3.0  # a move starting this soon after a boss cast answers it
URGENT_MIN_YD = 4.0
LAG_CATCHUP = 2.0  # recovering a lag plays the recording at most this much faster than real time, extra
FOLLOW_REST_S = 2.0  # a normal delay needs this long standing before the move
URGENT_CLAMP = (0.15, 1.0)  # LeeroyHumanizer.h:72
NORMAL_CLAMP = (0.15, 4.0)  # LeeroyHumanizer.h:74
URGENT_RATIOS = (0.06 / 0.35, 0.15 / 0.35)  # sigma, tau over mu
NORMAL_RATIOS = (0.10 / 0.50, 1.00 / 0.50)
NORMAL_OFFSET_FACTOR = 1.5  # kNormal.memberSd .15 over kUrgent.memberSd .10
OFFSET_SD_CLIP = 2.0  # member offsets stay within 2 sd
NATIVE_SPACE_R = 3.25  # the middle of U(2.5, 4.0)
RANGED_SPACE = (2.5, 4.0)
MELEE_SPACE = (1.0, 2.0)
SPACE_TURN_DEG = (30.0, 90.0)  # LeeroyHumanizer.h:129
SPACE_SPEED_YDS = 1.5  # the spacing offset never moves a member faster than this on top of the recording
SLEW_DEG_S = 360.0
FACE_CAP_DEG = 45.0  # kFacingCapDeg
FACE_SIGMA = 1.15
FACE_MIN_DEG, FACE_MAX_DEG = 3.0, 150.0
FACE_LMAX = 0.5
CASTER_HOLD_S = (1.5, 2.5)
CASTER_ROLES = ("ranged", "healer")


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


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def _legs(tr: Track, clip: Clip) -> list[dict]:
    legs, prev_end = [], None
    for s, e in moving_seconds(tr.t, tr.x, tr.y, MOVE_THRESH):
        a, b = sample_track(tr, s), sample_track(tr, e)
        if not a or not b:
            continue
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        urgent = length >= URGENT_MIN_YD and any(0 <= s - c <= URGENT_WINDOW_S for c in clip.casts)
        rest = s - (prev_end if prev_end is not None else tr.t[0])
        legs.append({"s": s, "e": e, "urgent": urgent, "follow": not urgent and rest >= FOLLOW_REST_S})
        prev_end = e
    return legs


def _offset(rng: random.Random, sd: float) -> float:
    return max(-OFFSET_SD_CLIP * sd, min(OFFSET_SD_CLIP * sd, rng.gauss(0.0, 1.0) * sd)) if sd > 0 else 0.0


def draw_delay(mu: float, ratios, clamp_s, offset: float, rng: random.Random) -> float:
    """mu + member offset + sigma N(0,1) + Exp(tau), clamped (LeeroyHumanizer.cpp:85-89)."""
    z = rng.gauss(0.0, 1.0)
    u = -math.log(1.0 - rng.random())
    return max(clamp_s[0], min(clamp_s[1], mu + offset + ratios[0] * mu * z + ratios[1] * mu * u))


def _delays(tr: Track, legs: list[dict], setting: Setting, clip: Clip, seed) -> list[float]:
    if tr.guid == HUMAN_GUID:
        return [0.0] * len(legs)
    off_rng = random.Random(f"{seed}:{tr.guid}:offset")
    sd = setting["offset_sd"]
    urgent_off = _offset(off_rng, sd)
    normal_off = _offset(off_rng, sd * NORMAL_OFFSET_FACTOR)
    out = []
    for i, leg in enumerate(legs):
        rng = random.Random(f"{seed}:{tr.guid}:{i}")
        if leg["urgent"]:
            d = draw_delay(setting["urgent_mu"], URGENT_RATIOS, URGENT_CLAMP, urgent_off, rng)
        elif leg["follow"] and tr.role != "tank":
            d = draw_delay(setting["normal_mu"], NORMAL_RATIOS, NORMAL_CLAMP, normal_off, rng)
        else:
            d = 0.0
        if i + 1 < len(legs):
            # The delay is SHORTENED to what the gap before the next move can absorb at a bounded catch-up: the lag
            # runs out over the rest of the gap by playing the recording at most (1 + LAG_CATCHUP) times faster, so
            # d <= gap * K / (K + 1). Recorded idle drift is under 0.7 yd/s, so no frame moves faster than
            # 0.7 * (1 + K) yd/s there; the lag is not carried into the next move.
            cap = (legs[i + 1]["s"] - leg["e"]) * LAG_CATCHUP / (LAG_CATCHUP + 1)
        else:
            cap = clip.seconds + 5 - leg["e"] - 0.1
        out.append(max(0.0, min(d, cap)))
    return out


LAG_RECOVER_S = 3.0  # after the last delayed move the lag runs out over this long


def _warp_position(tr: Track, legs: list[dict], delays: list[float], t: float):
    """The member's position at t with every move delayed: hold, play the move late, then play the rest of the
    recording a little faster until the lag has run out at the next move's start. Sub-threshold drift between moves
    therefore follows the recording (no freeze at the end of a move and jump at the next)."""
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
    if d <= 0:
        return sample_track(tr, t)
    start = leg["e"] + d
    end = legs[k + 1]["s"] if k + 1 < len(legs) else start + LAG_RECOVER_S
    if t >= end:
        return sample_track(tr, t)
    lag = d * (end - t) / (end - start)
    return sample_track(tr, t - lag)


def space_radius(role: str, u: float, space_r: float) -> float:
    """Per-member personal space: native's role range at the member's draw u, scaled so space_r 3.25 is native."""
    if role == "tank" or space_r <= 0:
        return 0.0
    lo, hi = MELEE_SPACE if role == "melee" else RANGED_SPACE
    return (lo + (hi - lo) * u) * space_r / NATIVE_SPACE_R


def crowded(spot, others, r: float) -> bool:
    return r > 0 and any(math.hypot(spot[0] - o[0], spot[1] - o[1]) < r for o in others)


def space_spot(end, start, others, r: float, rng: random.Random):
    """Native SpaceOrder reduced to one candidate: a crowded end spot is turned 30-90 degrees about the start (either
    way, in the drawn order) to the first uncrowded one; none is found: unchanged. Returns (spot, 'kept'|'rotated'|
    'crowded')."""
    if not crowded(end, others, r):
        return end, "kept"
    deg = rng.uniform(*SPACE_TURN_DEG)
    first = 1 if rng.random() < 0.5 else -1
    for sign in (first, -first):
        a = math.radians(deg) * sign
        dx, dy = end[0] - start[0], end[1] - start[1]
        cand = (start[0] + dx * math.cos(a) - dy * math.sin(a), start[1] + dx * math.sin(a) + dy * math.cos(a))
        if not crowded(cand, others, r):
            return cand, "rotated"
    return end, "crowded"


class _Ramp:
    """A member's persistent spacing offset: it changes only across a move, never faster than SPACE_SPEED_YDS."""

    def __init__(self):
        self.cur = (0.0, 0.0)
        self.src = (0.0, 0.0)
        self.dst = (0.0, 0.0)
        self.t0 = 0.0
        self.dur = 0.0

    def start(self, t: float, target, min_dur: float) -> None:
        self.cur = self.at(t)
        self.src, self.dst, self.t0 = self.cur, target, t
        dist = math.hypot(target[0] - self.src[0], target[1] - self.src[1])
        self.dur = max(min_dur, dist / SPACE_SPEED_YDS, 1e-6)

    def at(self, t: float):
        f = max(0.0, min(1.0, (t - self.t0) / self.dur)) if self.dur else 1.0
        return (self.src[0] + (self.dst[0] - self.src[0]) * f, self.src[1] + (self.dst[1] - self.src[1]) * f)


def _headings(tr: Track, xs, ys, state, boss, setting: Setting, seed, fps: int, seconds: float):
    n = len(xs)
    rng = random.Random(f"{seed}:{tr.guid}:face")
    nudges, t = [], 0.0
    while True:
        t += -math.log(1.0 - rng.random()) / FACE_LMAX
        if t > seconds:
            break
        nudges.append((t, rng.random(), rng.gauss(0.0, 1.0), 1 if rng.random() < 0.5 else -1,
                       rng.uniform(*CASTER_HOLD_S)))
    rate, median = setting["face_rate"], setting["face_median"]
    may_turn = tr.role != "tank" and tr.guid != HUMAN_GUID  # every clip is combat: a tank faces the boss for the raid
    caster = tr.role in CASTER_ROLES
    out, offset, expiry, ni, prev = [], 0.0, None, 0, None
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
        if expiry is not None and tk >= expiry:
            offset, expiry = 0.0, None
        if moving:
            target = math.atan2(ys[b] - ys[a], xs[b] - xs[a])
            offset, expiry = 0.0, None
        else:
            rec = None
            if tr.o:
                ts = tr.t
                j = max((i for i in range(len(ts)) if ts[i] <= tk), default=0)
                rec = tr.o[j]
            if rec is not None:
                target = rec
            elif boss:
                target = math.atan2(boss[1][k] - ys[k], boss[0][k] - xs[k])
            else:
                target = out[-1] if out else 0.0
            for nt, u, z, sign, hold in due:
                if may_turn and u < rate / FACE_LMAX and state[k] == 1:
                    size = min(FACE_MAX_DEG, max(FACE_MIN_DEG, median * math.exp(FACE_SIGMA * z)))
                    offset = max(-FACE_CAP_DEG, min(FACE_CAP_DEG, offset + sign * size))
                    expiry = nt + hold if caster else None
                    turns += 1
            standing_s += 1
        want = _wrap(target + math.radians(offset))
        if prev is None:
            cur = want
        else:
            lim = math.radians(SLEW_DEG_S) / fps
            cur = _wrap(prev + max(-lim, min(lim, _wrap(want - prev))))
        out.append(cur)
        prev = cur
    return out, turns, standing_s / fps


def make_variant(clip: Clip, setting: Setting | None, seed=7, fps: int = FPS) -> Frames:
    """Frames of the clip with the knobs applied; setting None is the recording as it is."""
    raw = setting is None
    s = clamp(setting) if not raw else None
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
    nm = len(clip.members)
    legs_of, delays_of = [], []
    xs, ys, state = [], [], []
    for tr in clip.members:
        legs = _legs(tr, clip)
        delays = [0.0] * len(legs) if raw else _delays(tr, legs, s, clip, seed)
        legs_of.append(legs)
        delays_of.append(delays)
        mx, my, ms = [], [], []
        for k in range(n):
            tk = k / fps
            p = _warp_position(tr, legs, delays, tk) if not raw else sample_track(tr, tk)
            rec = sample_track(tr, tk)
            if p is None or rec is None:
                mx.append(mx[-1] if mx else 0.0)
                my.append(my[-1] if my else 0.0)
                ms.append(0)
            else:
                mx.append(p[0])
                my.append(p[1])
                ms.append(1 if rec[2] else 2)
        xs.append(mx)
        ys.append(my)
        state.append(ms)
    out_x = [list(v) for v in xs]
    out_y = [list(v) for v in ys]
    if not raw and s["space_r"] > 0:
        for i, tr in enumerate(clip.members):
            if tr.role == "tank" or tr.guid == HUMAN_GUID:
                continue
            u = random.Random(f"{seed}:{tr.guid}:space").random()
            r = space_radius(tr.role, u, s["space_r"])
            ramp = _Ramp()
            events = []  # (start frame, duration s, target offset)
            for li, leg in enumerate(legs_of[i]):
                d = delays_of[i][li]
                k0 = min(n - 1, int(round((leg["s"] + d) * fps)))
                k1 = min(n - 1, int(round((leg["e"] + d) * fps)))
                target = (0.0, 0.0)
                if leg["urgent"]:
                    others = [(xs[j][k1], ys[j][k1]) for j in range(nm) if j != i and state[j][k1] == 1]
                    end, start = (xs[i][k1], ys[i][k1]), (xs[i][k0], ys[i][k0])
                    spot, _res = space_spot(end, start, others, r, random.Random(f"{seed}:{tr.guid}:{li}:space"))
                    target = (spot[0] - end[0], spot[1] - end[1])
                events.append((k0, max(leg["e"] - leg["s"], 1.0 / fps), target))
            ei = 0
            for k in range(n):
                while ei < len(events) and events[ei][0] <= k:
                    ramp.start(events[ei][0] / fps, events[ei][2], events[ei][1])
                    ei += 1
                ox, oy = ramp.at(k / fps)
                out_x[i][k] += ox
                out_y[i][k] += oy
    members, turns_total, standing_total, nn = [], 0, 0.0, []
    for i, tr in enumerate(clip.members):
        if raw:
            h, turns, standing = _headings(tr, out_x[i], out_y[i], state[i], boss, {"face_rate": 0.0, "face_median": 29.0},
                                           seed, fps, seconds)
        else:
            h, turns, standing = _headings(tr, out_x[i], out_y[i], state[i], boss, s, seed, fps, seconds)
        turns_total += turns
        standing_total += standing
        members.append(MemberFrames(tr.guid, tr.role, tr.cls, out_x[i], out_y[i], h, state[i]))
    for k in range(0, n, fps):
        alive = [i for i in range(nm) if state[i][k] == 1]
        for i in alive:
            if clip.members[i].role in ("ranged", "healer") and len(alive) > 1:
                nn.append(min(math.hypot(out_x[i][k] - out_x[j][k], out_y[i][k] - out_y[j][k])
                              for j in alive if j != i))
    nn.sort()
    metrics = {"nn_ranged_median_yd": round(nn[len(nn) // 2], 2) if nn else None,
               "nudges_per_standing_s": round(turns_total / standing_total, 3) if standing_total else None}
    return Frames(seconds, fps, members, boss, list(clip.deaths), list(clip.casts), s or {}, metrics)
