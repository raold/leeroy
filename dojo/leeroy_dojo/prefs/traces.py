"""Recorded traces: a pull's member and boss tracks (tg_track, about 1 Hz).

Positions are yards after loading. Databases are opened read-only (``mode=ro``); nothing here writes to them.
A Clip is a plain-data window of one pull that can be saved as JSON, so a session does not depend on the source copy.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

TRACK_UNIT = 0.1  # tg_track xs/ys are tenths of a yard
HEADING_UNIT = 0.01  # tg_track o is centiradians
MAX_GAP_S = 3  # a hole longer than this hides the member instead of interpolating across it
TELEPORT_YD = 30.0  # a step longer than this in one second is a jump, never interpolated
MIN_URGENT_LEGS = 6  # a clip worth tuning needs moves that answer a boss cast (what H1 and urgent H2 act on)
HUMAN_GUID = 1  # Leeroy.HumanGuid


def connect_ro(path: str | Path) -> sqlite3.Connection:
    return sqlite3.connect("file:" + Path(path).resolve().as_posix() + "?mode=ro", uri=True)


@dataclass
class Track:
    guid: int
    role: str
    cls: int
    t: list[float]  # seconds from the clip start
    x: list[float]
    y: list[float]
    hp: list[int]
    o: list[float] | None = None  # recorded heading in radians, when the pull has pose

    def to_json(self) -> dict:
        return {"guid": self.guid, "role": self.role, "cls": self.cls, "t": self.t, "x": self.x, "y": self.y,
                "hp": self.hp, "o": self.o}

    @classmethod
    def from_json(cls, d: dict) -> "Track":
        return cls(d["guid"], d["role"], d["cls"], d["t"], d["x"], d["y"], d["hp"], d.get("o"))


@dataclass
class Clip:
    pull: str
    context: str
    seconds: float
    members: list[Track]
    boss: Track | None = None
    casts: list[float] = field(default_factory=list)  # boss cast times, seconds from the clip start
    deaths: list[tuple[float, float, float]] = field(default_factory=list)  # (t, x, y)

    def to_json(self) -> dict:
        return {"pull": self.pull, "context": self.context, "seconds": self.seconds,
                "members": [m.to_json() for m in self.members], "boss": self.boss.to_json() if self.boss else None,
                "casts": self.casts, "deaths": [list(d) for d in self.deaths]}

    @classmethod
    def from_json(cls, d: dict) -> "Clip":
        return cls(d["pull"], d["context"], d["seconds"], [Track.from_json(m) for m in d["members"]],
                   Track.from_json(d["boss"]) if d.get("boss") else None, d.get("casts", []),
                   [tuple(x) for x in d.get("deaths", [])])


def list_pulls(db: sqlite3.Connection, kind: str | None = None, min_members: int = 5, min_seconds: int = 30):
    sql = ("SELECT id, context, size, members, outcome, start_ms, end_ms, kind FROM tg_pull "
           "WHERE members >= ? AND (end_ms - start_ms) >= ?")
    args: list = [min_members, min_seconds * 1000]
    if kind:
        sql += " AND kind = ?"
        args.append(kind)
    return db.execute(sql + " ORDER BY start_ms", args).fetchall()


def _load_pull_tracks(db: sqlite3.Connection, pull: str):
    roles = {g: (r, c) for g, c, r in db.execute("SELECT guid, class, role FROM tg_member WHERE pull = ?", (pull,))}
    members: dict[int, dict] = {}
    boss: dict | None = None
    for who, entry, raw in db.execute("SELECT who, entry, data FROM tg_track WHERE pull = ?", (pull,)):
        d = json.loads(raw)
        n = len(d.get("at_s", []))
        if not n or not (len(d.get("xs", [])) == len(d.get("ys", [])) == n):
            continue
        if who == 0:
            if boss is None or n > len(boss["at_s"]):
                boss = d
        elif who in roles:
            members[who] = d
    return roles, members, boss


def _slice(d: dict, t0: float, t1: float) -> tuple[list, list, list, list, list | None]:
    at, xs, ys = d["at_s"], d["xs"], d["ys"]
    hp = d.get("hp") or [100] * len(at)
    o = d.get("o") or []
    has_o = len(o) == len(at)
    keep = [i for i, s in enumerate(at) if t0 - 1 <= s <= t1 + 1]
    return ([at[i] - t0 for i in keep], [xs[i] * TRACK_UNIT for i in keep], [ys[i] * TRACK_UNIT for i in keep],
            [hp[i] for i in keep], [o[i] * HEADING_UNIT for i in keep] if has_o else None)


def load_clip(db: sqlite3.Connection, pull: str, start_s: float, seconds: float,
              drop_guids: frozenset = frozenset()) -> Clip:
    """The window [start_s, start_s + seconds] of a pull, times rebased to the clip start; drop_guids are left out."""
    row = db.execute("SELECT context, start_ms FROM tg_pull WHERE id = ?", (pull,)).fetchone()
    if row is None:
        raise KeyError(f"no pull {pull}")
    roles, members, boss = _load_pull_tracks(db, pull)
    t1 = start_s + seconds
    tracks = []
    for guid, d in sorted(members.items()):
        if guid in drop_guids:
            continue
        t, x, y, hp, o = _slice(d, start_s, t1)
        if len(t) >= 2:
            role, cls = roles[guid]
            tracks.append(Track(guid, role, cls, t, x, y, hp, o))
    boss_track, casts = None, []
    if boss:
        t, x, y, hp, o = _slice(boss, start_s, t1)
        if len(t) >= 2:
            boss_track = Track(0, "boss", 0, t, x, y, hp, o)
        casts = [c["at_s"] - start_s for c in boss.get("casts", []) if start_s <= c["at_s"] <= t1]
    deaths = []
    for at_ms, x, y in db.execute("SELECT at_ms, x, y FROM tg_death WHERE pull = ?", (pull,)):
        s = at_ms / 1000 - start_s
        if 0 <= s <= seconds:
            deaths.append((s, x * TRACK_UNIT, y * TRACK_UNIT))
    return Clip(pull, row[0], seconds, tracks, boss_track, sorted(casts), deaths)


def moving_seconds(t: list[float], x: list[float], y: list[float], thresh: float = 0.7):
    """[(start, end)] of runs of consecutive seconds moving faster than thresh yd/s (no jumps)."""
    runs, cur = [], None
    for i in range(len(t) - 1):
        dt = t[i + 1] - t[i]
        d = math.hypot(x[i + 1] - x[i], y[i + 1] - y[i])
        moving = 0 < dt <= MAX_GAP_S and d / dt > thresh and d <= TELEPORT_YD
        if moving:
            cur = (cur[0] if cur else t[i], t[i + 1])
        elif cur:
            runs.append(cur)
            cur = None
    if cur:
        runs.append(cur)
    return runs


def _compact(mem: dict, roles: dict, t: float, radius: float = 45.0, share: float = 0.85) -> bool:
    """Most members within `radius` yd of the group's median position at second t (a raid fighting together)."""
    pts, rng = [], []
    for g, d in mem.items():
        at = d["at_s"]
        i = min(range(len(at)), key=lambda j: abs(at[j] - t))
        if abs(at[i] - t) <= 2:
            pts.append((d["xs"][i] * TRACK_UNIT, d["ys"][i] * TRACK_UNIT))
            if roles[g][0] in ("ranged", "healer"):
                rng.append(pts[-1])
    if len(pts) < 5:
        return False
    mx = sorted(p[0] for p in pts)[len(pts) // 2]
    my = sorted(p[1] for p in pts)[len(pts) // 2]
    return sum(math.hypot(x - mx, y - my) <= radius for x, y in pts) >= share * len(pts)


def pick_clip(db: sqlite3.Connection, seconds: float = 18, min_members: int = 20, need_pose: bool = True,
              kind: str = "his") -> tuple[str, float]:
    """The (pull, start second) whose window has the most movement starts across members."""
    best, best_score = None, -1
    for pid, _ctx, _size, _members, _out, a, b, _kind in list_pulls(db, kind=kind, min_members=min_members):
        roles, mem, boss = _load_pull_tracks(db, pid)
        if boss is None:
            continue
        mem = {g: d for g, d in mem.items() if g != HUMAN_GUID}
        casts = [c["at_s"] for c in boss.get("casts", [])]
        if need_pose and not any(len(d.get("o") or []) == len(d["at_s"]) for d in mem.values()):
            continue
        dur = (b - a) / 1000
        legs = []  # (start, length, end second, end x, end y)
        at_xy = {g: {int(round(t)): (x * TRACK_UNIT, y * TRACK_UNIT) for t, x, y in zip(d["at_s"], d["xs"], d["ys"])}
                 for g, d in mem.items()}
        jumps = []  # seconds in which a member steps more than 10 yd (teleports, vehicles): not a clip to tune on
        for g, d in mem.items():
            t = d["at_s"]
            x = [v * TRACK_UNIT for v in d["xs"]]
            y = [v * TRACK_UNIT for v in d["ys"]]
            jumps += [t[i + 1] for i in range(len(t) - 1)
                      if t[i + 1] - t[i] == 1 and math.hypot(x[i + 1] - x[i], y[i + 1] - y[i]) > 10.0]
            for s, e in moving_seconds(t, x, y):
                legs.append((s, math.hypot(x[t.index(e)] - x[t.index(s)], y[t.index(e)] - y[t.index(s)])
                             if s in t and e in t else 0.0, g, int(round(e))))
        s0 = 5
        while s0 + seconds <= dur - 2:
            inside = [leg for leg in legs if s0 <= leg[0] < s0 + seconds - 4]
            answers = [leg for leg in inside if leg[1] >= 4.0 and any(0 <= leg[0] - c <= 3.0 for c in casts)]
            urgent = len(answers)
            tight = sum(1 for _s, _ln, g, e in answers if g in at_xy and e in at_xy[g] and any(
                h != g and e in p and math.hypot(p[e][0] - at_xy[g][e][0], p[e][1] - at_xy[g][e][1]) < 2.5
                for h, p in at_xy.items()))  # an answer that ends crowded: what H1 acts on
            n = len(inside) + 3 * urgent + 10 * tight
            alive = len([1 for d in mem.values() if any(s0 <= v <= s0 + seconds for v in d["at_s"])])
            calm = sum(1 for j in jumps if s0 <= j <= s0 + seconds) <= 1
            ok = calm and alive >= min_members and urgent >= MIN_URGENT_LEGS and _compact(mem, roles, s0 + seconds / 2)
            score = n if ok else 0
            if ok and score > best_score:
                best, best_score = (pid, float(s0)), score
            s0 += 2
    if best is None:
        raise LookupError("no pull qualifies")
    return best


def sample_track(tr: Track, t: float):
    """(x, y, alive) at clip time t by linear interpolation; None when the member has no data near t."""
    ts = tr.t
    if t < ts[0] - 1e-9 or t > ts[-1] + 1e-9:
        return None
    lo, hi = 0, len(ts) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ts[mid] <= t:
            lo = mid
        else:
            hi = mid
    a, b = lo, min(lo + 1, len(ts) - 1)
    span = ts[b] - ts[a]
    if span > MAX_GAP_S:
        return None
    f = 0.0 if span <= 0 else (t - ts[a]) / span
    dist = math.hypot(tr.x[b] - tr.x[a], tr.y[b] - tr.y[a])
    if dist > TELEPORT_YD:
        f = 0.0 if f < 1 else 1.0
    alive = tr.hp[a] > 0 and tr.hp[b] > 0
    return (tr.x[a] + (tr.x[b] - tr.x[a]) * f, tr.y[a] + (tr.y[b] - tr.y[a]) * f, alive)
