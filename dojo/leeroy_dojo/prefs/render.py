"""Top-down animated SVG of a Frames object (SMIL, no dependencies, loops). Class colours, no names.

Square: tank, circle: everyone else; a short tick shows facing; grey: dead; boss ring is melee range (5 yd);
a cross appears where a member died. The view is shared by both clips of a pair so the eye compares like with like.
"""

from __future__ import annotations

import math

from .variant import Frames

CLASS_COLOUR = {1: "#C69B6D", 2: "#F48CBA", 3: "#AAD372", 4: "#FFF468", 5: "#FFFFFF", 6: "#C41E3A", 7: "#0070DD",
                8: "#3FC7EB", 9: "#8788EE", 11: "#FF7C0A"}
SIZE = 640
BAR = 6
BG = "#14171d"


def view_of(frames_list: list[Frames], margin: float = 12.0, lo_pct: float = 0.05, min_side: float = 30.0,
            include: list[tuple[float, float]] | None = None):
    """(xmin, ymin, side) in yards: square, around the 5th to 95th percentile of every alive member's position over
    the clip and of the boss's path (so one outlier or one boss jump does not stretch it), widened to hold every
    point of `include` (a control's two subjects, in every frame), plus a margin."""
    xs, ys, bxs, bys = [], [], [], []
    for f in frames_list:
        for m in f.members:
            for k in range(0, len(m.state), 2):
                if m.state[k]:
                    xs.append(m.x[k])
                    ys.append(m.y[k])
        if f.boss:
            bxs += f.boss[0]
            bys += f.boss[1]

    def trim(v):
        v = sorted(v)
        lo = int(len(v) * lo_pct)
        return v[lo], v[len(v) - 1 - lo]

    x0, x1 = trim(xs)
    y0, y1 = trim(ys)
    if bxs:
        (a0, a1), (c0, c1) = trim(bxs), trim(bys)
        x0, x1, y0, y1 = min(x0, a0), max(x1, a1), min(y0, c0), max(y1, c1)
    for px, py in include or ():
        x0, x1, y0, y1 = min(x0, px), max(x1, px), min(y0, py), max(y1, py)
    side = max(x1 - x0, y1 - y0, min_side - 2 * margin) + 2 * margin
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return cx - side / 2, cy - side / 2, side


def _num(v: float) -> str:
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def _unwrap(a: list[float]) -> list[float]:
    out, prev = [], None
    for v in a:
        if prev is not None:
            while v - prev > 180:
                v -= 360
            while v - prev < -180:
                v += 360
        out.append(v)
        prev = v
    return out


def render_svg(frames: Frames, view, highlight: set[int] | None = None) -> str:
    x0, y0, side = view
    k = SIZE / side

    def px(x):
        return (x - x0) * k

    def py(y):
        return SIZE - (y - y0) * k

    n = frames.n
    dur = frames.seconds
    anim = f'dur="{_num(dur)}s" repeatCount="indefinite" calcMode="linear"'
    disc = f'dur="{_num(dur)}s" repeatCount="indefinite" calcMode="discrete"'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE + BAR}" width="{SIZE}" '
           f'height="{SIZE + BAR}">',
           f'<rect width="{SIZE}" height="{SIZE + BAR}" fill="{BG}"/>']
    # a faint 10 yd grid
    step = 10 * k
    gx = (math.ceil(x0 / 10) * 10 - x0) * k
    gy = (math.ceil(y0 / 10) * 10 - y0) * k
    for i in range(int(side / 10) + 1):
        out.append(f'<path d="M{_num(gx + i * step)} 0V{SIZE}M0 {_num(SIZE - gy - i * step)}H{SIZE}" '
                   f'stroke="#222833" stroke-width="1"/>')
    if frames.boss:
        pos = ";".join(f"{_num(px(bx))},{_num(py(by))}" for bx, by in zip(*frames.boss))
        out.append(f'<g><animateTransform attributeName="transform" type="translate" values="{pos}" {anim}/>'
                   f'<circle r="{_num(5 * k)}" fill="none" stroke="#7a3b3b" stroke-width="1.5"/>'
                   f'<circle r="7" fill="#b04a4a"/></g>')
    for t, x, y in frames.deaths:
        c = _num(4 * 1)
        shown = ";".join("1" if k2 / frames.fps >= t else "0" for k2 in range(n))
        out.append(f'<g transform="translate({_num(px(x))},{_num(py(y))})" opacity="0">'
                   f'<animate attributeName="opacity" values="{shown}" {disc}/>'
                   f'<path d="M-{c} -{c}L{c} {c}M{c} -{c}L-{c} {c}" stroke="#e8e8e8" stroke-width="2"/></g>')
    for m in frames.members:
        pos = ";".join(f"{_num(px(a))},{_num(py(b))}" for a, b in zip(m.x, m.y))
        ang = _unwrap([-math.degrees(h) for h in m.heading])
        rot = ";".join(_num(a) for a in ang)
        colour = CLASS_COLOUR.get(m.cls, "#bbbbbb")
        dim = highlight is not None and m.guid not in highlight
        base = 0.35 if dim else 1.0
        shown = ";".join("0" if s == 0 else (f"{base * 0.35:.2f}" if s == 2 else f"{base:.2f}") for s in m.state)
        body = (f'<rect x="-5" y="-5" width="10" height="10" fill="{colour}"/>' if m.role == "tank"
                else f'<circle r="5.5" fill="{colour}"/>')
        tick = "" if dim else f'<path d="M0 0H11" stroke="{colour}" stroke-width="2"/>'
        ring = ('<circle r="11" fill="none" stroke="#ffd34d" stroke-width="2"/>'
                if highlight and m.guid in highlight else "")
        out.append(f'<g opacity="{base:.2f}"><animate attributeName="opacity" values="{shown}" {disc}/>'
                   f'<animateTransform attributeName="transform" type="translate" values="{pos}" {anim}/>'
                   f'<g><animateTransform attributeName="transform" type="rotate" values="{rot}" {anim}/>'
                   f'{body}{tick}</g>{ring}</g>')
    out.append(f'<rect x="0" y="{SIZE}" height="{BAR}" fill="#5b6b86" width="0">'
               f'<animate attributeName="width" values="0;{SIZE}" {anim}/></rect>')
    out.append("</svg>")
    return "".join(out)
