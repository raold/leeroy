"""Building the clips and pairs: the main clip, setting-vs-setting pairs, and his-vs-a-bot control pairs."""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

from .knobs import DEFAULTS, Setting
from .render import render_svg, view_of
from .traces import (HUMAN_GUID, Clip, Track, connect_ro, list_pulls, load_clip, load_tap, moving_seconds, pick_clip,
                     resample)
from .variant import Frames, make_variant

CLIP_SECONDS = 18
VARIANT_SEED = 7


def main_clip(tg_db: Path, seconds: float = CLIP_SECONDS) -> Clip:
    db = connect_ro(tg_db)
    try:
        pull, start = pick_clip(db, seconds=seconds, min_members=10, need_pose=False, kind=None)
        return load_clip(db, pull, start, seconds)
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
    return view_of([make_variant(clip, None)], margin=10.0)


@dataclass
class ControlPair:
    pull: str
    his_side: str  # "a" or "b"
    svg_a: str
    svg_b: str
    note: str


def _movement(t, x, y) -> float:
    return sum(e - s for s, e in moving_seconds(t, x, y))


def _subject_from_tap(tap_points, seconds: float, guid: int, role: str, cls: int) -> Track | None:
    grid = [p for p in resample(tap_points, 1.0, seconds) if p is not None]
    if len(grid) < seconds * 0.8:
        return None
    return Track(guid, role, cls, [p[0] for p in grid], [p[1] for p in grid], [p[2] for p in grid], [100] * len(grid))


def control_pairs(tg_db: Path, move_db: Path, n: int = 5, seconds: float = CLIP_SECONDS, seed: int = 11):
    """n pairs of the same pull window: the subject is his own movement (the 10 Hz tap sampled onto the same 1 s grid
    as every recorded track) in one clip and a bot of his role in the other. Same view, same others, no facing for
    the subject (his recorded heading would give him away)."""
    rng = random.Random(seed)
    db = connect_ro(tg_db)
    mv = connect_ro(move_db)
    out: list[ControlPair] = []
    try:
        pulls = [p for p in list_pulls(db, kind="his", min_members=10, min_seconds=int(seconds) + 10)]
        scored = []
        for pid, ctx, _size, _mem, _o, a, b, _k in pulls:
            clip = load_clip(db, pid, 0, (b - a) / 1000)
            me = next((m for m in clip.members if m.guid == HUMAN_GUID), None)
            if not me or me.role == "tank":
                continue
            for s0 in range(2, int((b - a) / 1000 - seconds) - 1, 4):
                tap = load_tap(mv, a + int(s0 * 1000), a + int((s0 + seconds) * 1000))
                if len(tap) < seconds * 3:
                    continue
                mine = _subject_from_tap(tap, seconds, me.guid, me.role, me.cls)
                if not mine:
                    continue
                scored.append((_movement(mine.t, mine.x, mine.y), pid, s0, a, b))
        scored.sort(reverse=True)
        used = set()
        for _score, pid, s0, a, b in scored:
            if pid in used:
                continue
            clip = load_clip(db, pid, s0, seconds)
            me = next(m for m in clip.members if m.guid == HUMAN_GUID)
            tap = load_tap(mv, a + int(s0 * 1000), a + int((s0 + seconds) * 1000))
            mine = _subject_from_tap(tap, seconds, me.guid, me.role, me.cls)
            bots = [m for m in clip.members if m.guid != HUMAN_GUID and m.role == me.role and m.t[0] <= 1
                    and m.t[-1] >= seconds - 1 and all(h > 0 for h in m.hp)]
            if not mine or not bots:
                continue
            bot = max(bots, key=lambda m: _movement(m.t, m.x, m.y))
            if _movement(bot.t, bot.x, bot.y) < 3:
                continue
            others = [m for m in clip.members if m.guid not in (HUMAN_GUID, bot.guid)]
            bot_s = Track(bot.guid, bot.role, bot.cls, bot.t, bot.x, bot.y, bot.hp, None)
            clip_his = Clip(pid, clip.context, seconds, others + [mine], clip.boss, clip.casts, clip.deaths)
            clip_bot = Clip(pid, clip.context, seconds, others + [bot_s], clip.boss, clip.casts, clip.deaths)
            f_his, f_bot = make_variant(clip_his, None), make_variant(clip_bot, None)
            view = view_of([f_his, f_bot], margin=10.0)
            svg_his = render_svg(f_his, view, highlight={me.guid})
            svg_bot = render_svg(f_bot, view, highlight={bot.guid})
            side = rng.choice("ab")
            out.append(ControlPair(pid, side, svg_his if side == "a" else svg_bot,
                                   svg_bot if side == "a" else svg_his, f"{me.role} window at {s0}s"))
            used.add(pid)
            if len(out) >= n:
                break
    finally:
        db.close()
        mv.close()
    return out
