"""Building the clips and pairs: the main clip, setting-vs-setting pairs, and his-vs-a-bot control pairs."""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

from .knobs import DEFAULTS, Setting
from .render import render_svg, view_of
from .traces import HUMAN_GUID, Clip, Track, connect_ro, list_pulls, load_clip, pick_clip
from .variant import Frames, make_variant

CLIP_SECONDS = 18
VARIANT_SEED = 7


def main_clip(tg_db: Path, seconds: float = CLIP_SECONDS) -> Clip:
    db = connect_ro(tg_db)
    try:
        pull, start = pick_clip(db, seconds=seconds, min_members=10, need_pose=False, kind=None)
        return load_clip(db, pull, start, seconds, drop_guids=frozenset({HUMAN_GUID}))
    finally:
        db.close()


def save_clip(clip: Clip, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clip.to_json()), encoding="utf-8")


def load_saved_clip(path: Path) -> Clip:
    return Clip.from_json(json.loads(path.read_text(encoding="utf-8")))


def render_setting(clip: Clip, setting: Setting, view=None, seed=VARIANT_SEED) -> tuple[str, Frames]:
    frames = make_variant(clip, setting, seed=seed)
    return render_svg(frames, view or clip_view(clip)), frames


def clip_view(clip: Clip):
    """One view for every variant of a clip: the raw recording's, widened by the spacing push."""
    return view_of([make_variant(clip, None)])


@dataclass
class ControlPair:
    pull: str
    his_side: str  # "a" or "b": the answer key, never shown on a page
    svg_a: str
    svg_b: str
    note: str
    view_side: float = 0.0
    key: dict = field(default_factory=dict)  # answer key and descriptive facts: never shown on a page


@dataclass
class ControlSearch:
    pairs: list[ControlPair]
    his_pulls: int  # pulls that hold his track
    clean_pulls: int  # of those, pulls with a clean window for him and for a bot of his role
    too_wide: int  # clean windows skipped because holding both subjects made the view wider than MAX_VIEW_YD
    requested: int


NORMAL_RUN_YDS = 7.5  # a normal run is 7 yd/s; faster is his speed aura or a jump
MAX_STEP_YD = 10.0  # no teleport-like step in one second
MIN_MOVING_S = 5
MAX_VIEW_YD = 80.0  # a view wider than this makes the raid a speck: that window is skipped


def clean_window(track: Track, s0: float, seconds: float, cap: float = NORMAL_RUN_YDS, jump: float = MAX_STEP_YD):
    """Moving seconds of the track in [s0, s0 + seconds] when it is a normal-movement segment: a sample on every
    second, alive, no 1 s step above cap yd/s or jump yd; otherwise None."""
    by_t = {int(round(t)): i for i, t in enumerate(track.t) if abs(t - round(t)) < 1e-6}
    need = range(int(s0), int(s0 + seconds) + 1)
    if any(t not in by_t for t in need):
        return None
    moving = 0
    for t in need:
        i = by_t[t]
        if track.hp[i] <= 0:
            return None
        if t > need[0]:
            j = by_t[t - 1]
            step = math.hypot(track.x[i] - track.x[j], track.y[i] - track.y[j])
            if step > cap or step > jump:
                return None
            moving += step > 0.7
    return moving


def _path_length(t: Track) -> float:
    return sum(math.hypot(t.x[i + 1] - t.x[i], t.y[i + 1] - t.y[i]) for i in range(len(t.x) - 1))


def _start_gap(t: Track, others: list[Track]) -> float | None:
    """Distance at the window start from the subject to the median position of the other members."""
    pts = [(m.x[0], m.y[0]) for m in others if m.t[0] <= 1]
    if not pts:
        return None
    cx = sorted(p[0] for p in pts)[len(pts) // 2]
    cy = sorted(p[1] for p in pts)[len(pts) // 2]
    return math.hypot(t.x[0] - cx, t.y[0] - cy)


def control_pairs(tg_db: Path, n: int = 5, seconds: float = CLIP_SECONDS, seed: int = 11) -> ControlSearch:
    """Pairs of the same pull window in which one ordinary member is his own 1 Hz track in one clip and a bot of his
    role (his class if there is one) in the other: same others, same view, no marker, random side, and the subject
    drawn in his class colour on both sides. Only normal-movement windows count (see clean_window) and both subjects
    must pass the same thresholds. The selection never looks at how much either one moves: the pulls are taken in a
    seeded random order, the window is the earliest one that is eligible for him and for some bot and fits a view of
    at most MAX_VIEW_YD, and the bot is a seeded random pick among the eligible ones. (How much a person moves, and
    where he stands, are what the control measures; the path-length ratio and each start gap go in the answer key.)
    The shared view holds both subjects' whole tracks in every frame. Fewer than n eligible pulls: fewer pairs, and the
    search says how many; nothing is padded."""
    rng = random.Random(seed)
    db = connect_ro(tg_db)
    eligible: list[tuple[str, list[int]]] = []
    his_pulls = 0
    too_wide = 0
    try:
        for pid, _ctx, _size, _mem, _o, a, b, _k in list_pulls(db, kind="his", min_members=10,
                                                               min_seconds=int(seconds) + 10):
            whole = load_clip(db, pid, 0, (b - a) / 1000)
            me = next((m for m in whole.members if m.guid == HUMAN_GUID), None)
            if me is None:
                continue
            his_pulls += 1
            if me.role == "tank":
                continue
            bots = [m for m in whole.members if m.guid != HUMAN_GUID and m.role == me.role]
            starts = []
            for s0 in range(0, int((b - a) / 1000 - seconds) - 1, 2):
                if (clean_window(me, s0, seconds) or 0) >= MIN_MOVING_S and any(
                        (clean_window(m, s0, seconds) or 0) >= MIN_MOVING_S for m in bots):
                    starts.append(s0)
            if starts:
                eligible.append((pid, starts))
        order = list(range(len(eligible)))
        rng.shuffle(order)
        out: list[ControlPair] = []
        for idx in order:
            if len(out) >= n:
                break
            pid, starts = eligible[idx]
            for s0 in starts:  # earliest first
                clip = load_clip(db, pid, s0, seconds)
                me = next(m for m in clip.members if m.guid == HUMAN_GUID)
                cands = [m for m in clip.members if m.guid != HUMAN_GUID and m.role == me.role
                         and (clean_window(m, 0, seconds) or 0) >= MIN_MOVING_S]
                bot = rng.choice([m for m in cands if m.cls == me.cls] or cands)
                others = [m for m in clip.members if m.guid not in (HUMAN_GUID, bot.guid)]
                # both subjects wear his class colour; shape follows the role, which is the same
                plain_me = Track(me.guid, me.role, me.cls, me.t, me.x, me.y, me.hp, None)
                plain_bot = Track(bot.guid, bot.role, me.cls, bot.t, bot.x, bot.y, bot.hp, None)
                f_his = make_variant(Clip(pid, clip.context, seconds, others + [plain_me], clip.boss, clip.casts,
                                          clip.deaths), None)
                f_bot = make_variant(Clip(pid, clip.context, seconds, others + [plain_bot], clip.boss, clip.casts,
                                          clip.deaths), None)
                subjects = [(m.x[k], m.y[k]) for f in (f_his, f_bot) for m in f.members if m.guid in (me.guid, bot.guid)
                            for k in range(len(m.x))]
                view = view_of([f_his, f_bot], include=subjects)
                if view[2] > MAX_VIEW_YD:
                    too_wide += 1
                    continue
                svg_his, svg_bot = render_svg(f_his, view), render_svg(f_bot, view)
                side = rng.choice("ab")
                his_len, bot_len = _path_length(me), _path_length(bot)
                key = {"his_side": side, "pull": pid, "start_s": s0,
                       "path_length_ratio_his_over_bot": round(his_len / bot_len, 3) if bot_len else None,
                       "start_gap_yd": {"his": _round(_start_gap(me, others)), "bot": _round(_start_gap(bot, others))},
                       "same_class": bot.cls == me.cls}
                out.append(ControlPair(pid, side, svg_his if side == "a" else svg_bot,
                                       svg_bot if side == "a" else svg_his, f"{me.role} window at {s0}s", view[2],
                                       key))
                break
    finally:
        db.close()
    return ControlSearch(out, his_pulls, len(eligible), too_wide, n)


def _round(v):
    return None if v is None else round(v, 2)
