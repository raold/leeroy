#!/usr/bin/env python3
"""Draw every instance the 3.3.5 client has no map for, top-down from the server's navmesh.

Writes <out>/Maps/<mapId>-<region>.tga and <out>/MapData.lua (format pinned in the instance-map plan,
Contract B) for the InstanceMapM addon. Standard library only. Nothing is written outside --out and
nothing derived from game data belongs in the repository.

Only floor the instance uses is drawn: the navmesh polygons connected to a creature spawn or an entrance
(areatrigger_teleport target) within REACH yards of walking. Without the database (--no-db) every polygon is.
"""
import argparse
import heapq
import math
import os
import re
import shutil
import struct
import subprocess
import sys

DEFAULT_ROOT = "F:/azerothcore/build/bin/RelWithDebInfo"
MYSQL_EXE = r"C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe"

GRID = 2.0          # yards per footprint cell when splitting wings
DILATE = 20.0       # yards each footprint grows so a corridor or doorway joins its rooms
MIN_AREA = 400.0    # square yards of floor under which a component is an unreachable scrap
MARGIN = 0.08       # share of the image kept empty on each side
BIG_SPAN = 600.0    # yards; a wider region gets a 1024 image
REACH = 150.0       # yards of walking from the nearest spawn or entrance that a kept polygon may be
SEED_XY = 5.0       # a spawn stands on a polygon at most this far away horizontally,
SEED_BELOW = 3.0    # at most this far below its floor
SEED_ABOVE = 10.0   # or this far above it (creatures hover, teleport targets sit high)
LINK_CLIMB = 3.0    # yards of height two polygons' shared tile-border edges may differ by
PICK_Z_SLACK = 5.0  # the addon's Core.Z_SLACK: yards his z may miss a region's z range by and still be in it
DETOUR_VERSION = 7
HEADER_SIZE = 100   # dtMeshHeader
EXT_LINK = 0x8000   # dtPoly.neis flag: the edge is on the tile border; low byte = side (0, 2, 4, 6)
ADDON_FILES = ("InstanceMapM.toc", "Core.lua", "InstanceMapM.lua")


class TileError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------- DBC

def read_dbc(data):
    """Generic WDBC: (rows of uint32 fields, string reader)."""
    if data[:4] != b"WDBC":
        raise ValueError("not a WDBC file")
    rc, fc, rs, _ss = struct.unpack_from("<4I", data, 4)
    rows = [struct.unpack_from("<%dI" % fc, data, 20 + i * rs) for i in range(rc)]
    sblock = 20 + rc * rs

    def string(off):
        end = data.index(b"\x00", sblock + off)
        return data[sblock + off:end].decode("utf-8", "replace")
    return rows, string


def select_maps(map_dbc, wma_dbc):
    """{mapId: name} for party/raid maps no WorldMapArea row covers (Map.dbc field 2 = type, 5 = enUS name;
    WorldMapArea field 1 = mapId)."""
    wrows, _ = read_dbc(wma_dbc)
    mapped = {r[1] for r in wrows}
    rows, string = read_dbc(map_dbc)
    return {r[0]: string(r[5]) for r in rows if r[2] in (1, 2) and r[0] not in mapped}


# ---------------------------------------------------------------- navmesh

def read_tile(data):
    """One .mmtile: (polys as lists of (x, y, z) in WoW coordinates, off-mesh polys skipped; per poly the
    indices of its neighbours in this tile; its tile-border edges as (poly index, side, vertex a, vertex b))."""
    base = data.find(b"VAND")
    if base < 0:
        raise TileError("no-magic")
    if len(data) < base + HEADER_SIZE:
        raise TileError("short")
    ints = struct.unpack_from("<14i", data, base + 4)
    version, poly_count, vert_count = ints[0], ints[5], ints[6]
    if version != DETOUR_VERSION:
        raise TileError("version")
    verts_at = base + HEADER_SIZE
    polys_at = verts_at + vert_count * 12
    if poly_count < 0 or vert_count < 0 or len(data) < polys_at + poly_count * 32:
        raise TileError("short")
    verts = struct.unpack_from("<%df" % (vert_count * 3), data, verts_at)
    polys, neis, index = [], [], {}
    for i in range(poly_count):
        rec = struct.unpack_from("<I6H6HHBB", data, polys_at + i * 32)
        idx, nvert, area_type = rec[1:7], rec[14], rec[15]
        if area_type >> 6 or nvert < 3 or nvert > 6:
            continue
        if any(v >= vert_count for v in idx[:nvert]):
            raise TileError("vertex-index")
        index[i] = len(polys)
        # Detour order is (wow Y, wow Z, wow X)
        polys.append([(verts[v * 3 + 2], verts[v * 3], verts[v * 3 + 1]) for v in idx[:nvert]])
        neis.append(rec[7:7 + nvert])
    links, border = [], []
    for k, ns in enumerate(neis):
        mine = []
        for j, n in enumerate(ns):
            if n & EXT_LINK:
                if (n & 0xFF) in (0, 2, 4, 6):
                    border.append((k, n & 0xFF, polys[k][j], polys[k][(j + 1) % len(ns)]))
            elif n and n - 1 in index:
                mine.append(index[n - 1])
        links.append(mine)
    return polys, links, border


def parse_tile(data):
    """Polygons of one .mmtile as lists of (x, y, z) in WoW coordinates; off-mesh polys skipped."""
    return read_tile(data)[0]


def join_borders(border, links):
    """Link polygons of neighbouring tiles whose border edges lie on the same line, overlap along it and meet
    within LINK_CLIMB in height. Sides 0/4 are the tile's max/min wow Y, 2/6 its max/min wow X."""
    lines = {}
    for k, side, a, b in border:
        on_y = side in (0, 4)
        at = (a[1] + b[1]) / 2.0 if on_y else (a[0] + b[0]) / 2.0
        s0, s1 = (a[0], b[0]) if on_y else (a[1], b[1])
        h0, h1 = a[2], b[2]
        if s0 > s1:
            s0, s1, h0, h1 = s1, s0, h1, h0
        lines.setdefault((on_y, round(at, 1)), ([], []))[side in (4, 6)].append((s0, s1, h0, h1, k))

    def height(e, s):
        return e[2] if e[1] == e[0] else e[2] + (s - e[0]) * (e[3] - e[2]) / (e[1] - e[0])
    for at_max, at_min in lines.values():
        at_min.sort()
        for e in at_max:
            for f in at_min:
                if f[0] >= e[1]:
                    break
                lo, hi = max(e[0], f[0]), min(e[1], f[1])
                mid = (lo + hi) / 2.0
                if hi - lo > 0.05 and abs(height(e, mid) - height(f, mid)) <= LINK_CLIMB:
                    links[e[4]].append(f[4])
                    links[f[4]].append(e[4])


def load_map_mesh(mmaps_dir, map_id):
    """(polys, links: per poly its neighbours' indices across the whole map, codes of skipped tiles)."""
    pat = re.compile(r"^(\d{3})(\d{2})(\d{2})\.mmtile$")
    polys, links, border, skipped = [], [], [], []
    for name in sorted(os.listdir(mmaps_dir)):
        m = pat.match(name)
        if not m or int(m.group(1)) != map_id:
            continue
        try:
            with open(os.path.join(mmaps_dir, name), "rb") as f:
                tp, tl, tb = read_tile(f.read())
        except TileError as e:
            skipped.append(e.code)
            continue
        except (OSError, struct.error):
            skipped.append("read")
            continue
        off = len(polys)
        polys.extend(tp)
        links.extend([[off + n for n in ns] for ns in tl])
        border.extend((off + k, side, a, b) for k, side, a, b in tb)
    join_borders(border, links)
    return polys, links, skipped


def _centre(poly):
    n = len(poly)
    return sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n, sum(p[2] for p in poly) / n


def _edge_dist(px, py, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    ll = dx * dx + dy * dy
    t = 0.0 if ll == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / ll))
    return math.hypot(px - a[0] - t * dx, py - a[1] - t * dy)


def seed_polys(polys, seeds):
    """Indices of the polygons the seeds (x, y, z) stand on: within SEED_XY horizontally and SEED_BELOW/SEED_ABOVE
    of the polygon's height range; the closest one per seed. Seeds over no floor land nowhere."""
    cell = 32.0
    grid = {}
    for i, poly in enumerate(polys):
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        for gx in range(math.floor((min(xs) - SEED_XY) / cell), math.floor((max(xs) + SEED_XY) / cell) + 1):
            for gy in range(math.floor((min(ys) - SEED_XY) / cell), math.floor((max(ys) + SEED_XY) / cell) + 1):
                grid.setdefault((gx, gy), []).append(i)
    out = set()
    for x, y, z in seeds:
        best, best_score = None, None
        for i in grid.get((math.floor(x / cell), math.floor(y / cell)), ()):
            poly = polys[i]
            zs = [p[2] for p in poly]
            if not min(zs) - SEED_BELOW <= z <= max(zs) + SEED_ABOVE:
                continue
            d = 0.0 if _inside(poly, x, y) else min(
                _edge_dist(x, y, poly[j], poly[(j + 1) % len(poly)]) for j in range(len(poly)))
            if d > SEED_XY:
                continue
            score = (d, abs(z - sum(zs) / len(zs)))
            if best_score is None or score < best_score:
                best, best_score = i, score
        if best is not None:
            out.add(best)
    return out


def used_floor(polys, links, seeds):
    """The polygons walkable from a seed polygon (spawns, entrances) within REACH yards, in their original order.
    Surface terrain, filler planes and roofs not joined to the floor the instance uses are left out."""
    centres = [_centre(p) for p in polys]
    dist = {i: 0.0 for i in seed_polys(polys, seeds)}
    heap = [(0.0, i) for i in dist]
    while heap:
        d, i = heapq.heappop(heap)
        if d > dist[i]:
            continue
        for j in links[i]:
            nd = d + math.dist(centres[i], centres[j])
            if nd <= REACH and nd < dist.get(j, math.inf):
                dist[j] = nd
                heapq.heappush(heap, (nd, j))
    return [polys[i] for i in sorted(dist)]


# ---------------------------------------------------------------- regions

def poly_area(poly):
    a = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i][0], poly[i][1]
        x2, y2 = poly[(i + 1) % len(poly)][0], poly[(i + 1) % len(poly)][1]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def _inside(poly, px, py):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi, xj, yj = poly[i][0], poly[i][1], poly[j][0], poly[j][1]
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def split_regions(polys):
    """Wings of the mesh: footprints on a GRID raster, dilated by DILATE, 8-connected; scraps under
    MIN_AREA of floor dropped; largest first."""
    if not polys:
        return []
    ox = min(p[0] for poly in polys for p in poly) - DILATE - GRID
    oy = min(p[1] for poly in polys for p in poly) - DILATE - GRID
    mx = max(p[0] for poly in polys for p in poly) + DILATE + GRID
    my = max(p[1] for poly in polys for p in poly) + DILATE + GRID
    w = int((mx - ox) / GRID) + 1
    h = int((my - oy) / GRID) + 1
    grid = [bytearray(w) for _ in range(h)]

    def cell(x, y):
        return int((x - ox) / GRID), int((y - oy) / GRID)

    for poly in polys:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        c0, r0 = cell(min(xs), min(ys))
        c1, r1 = cell(max(xs), max(ys))
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if _inside(poly, ox + (c + 0.5) * GRID, oy + (r + 0.5) * GRID):
                    grid[r][c] = 1
        for p in poly:
            c, r = cell(p[0], p[1])
            grid[r][c] = 1
        c, r = cell(sum(xs) / len(xs), sum(ys) / len(ys))
        grid[r][c] = 1

    k = int(round(DILATE / GRID))

    def dilate_rows(g, width):
        out = []
        for row in g:
            pre = [0]
            for v in row:
                pre.append(pre[-1] + v)
            out.append(bytearray(1 if pre[min(width, i + k + 1)] - pre[max(0, i - k)] else 0
                                 for i in range(width)))
        return out

    horiz = dilate_rows(grid, w)
    cols = [bytearray(horiz[r][c] for r in range(h)) for c in range(w)]
    cols = dilate_rows(cols, h)
    dil = [bytearray(cols[c][r] for c in range(w)) for r in range(h)]

    label = [[0] * w for _ in range(h)]
    n = 0
    for r in range(h):
        for c in range(w):
            if dil[r][c] and not label[r][c]:
                n += 1
                label[r][c] = n
                stack = [(r, c)]
                while stack:
                    cr, cc = stack.pop()
                    for dr in (-1, 0, 1):
                        for dc in (-1, 0, 1):
                            nr, nc = cr + dr, cc + dc
                            if 0 <= nr < h and 0 <= nc < w and dil[nr][nc] and not label[nr][nc]:
                                label[nr][nc] = n
                                stack.append((nr, nc))
    groups = {}
    for poly in polys:
        c, r = cell(sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
        groups.setdefault(label[r][c], []).append(poly)
    kept = [g for g in groups.values() if sum(poly_area(p) for p in g) >= MIN_AREA]
    kept.sort(key=lambda g: -sum(poly_area(p) for p in g))
    return kept


# ---------------------------------------------------------------- images

def region_extent(polys):
    """Square world extent (MARGIN of empty space each side) plus the z range, rounded to 0.1."""
    xs = [p[0] for poly in polys for p in poly]
    ys = [p[1] for poly in polys for p in poly]
    zs = [p[2] for poly in polys for p in poly]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    side = math.ceil(span / (1.0 - 2.0 * MARGIN) * 10.0) / 10.0
    cx, cy = (max(xs) + min(xs)) / 2.0, (max(ys) + min(ys)) / 2.0
    min_x = round(cx - side / 2.0, 1)
    min_y = round(cy - side / 2.0, 1)
    return {"minX": min_x, "maxX": round(min_x + side, 1), "minY": min_y, "maxY": round(min_y + side, 1),
            "minZ": round(min(zs), 1), "maxZ": round(max(zs), 1), "span": span}


def distinct_regions(regions):
    """Regions the addon can tell apart. It picks, among the extents holding him whose z range fits (PICK_Z_SLACK),
    the smallest; so a smaller region whose square holds another's floor at a fitting height would show its picture
    there. Two such regions are drawn as one."""
    while True:
        exts = [region_extent(rp) for rp in regions]
        clash = None
        for i, rp in enumerate(regions):
            side = exts[i]["maxX"] - exts[i]["minX"]
            for j, e in enumerate(exts):
                other = e["maxX"] - e["minX"]
                if j == i or other > side or (other == side and j > i):
                    continue
                if any(e["minX"] <= x <= e["maxX"] and e["minY"] <= y <= e["maxY"]
                       and e["minZ"] - PICK_Z_SLACK <= z <= e["maxZ"] + PICK_Z_SLACK
                       for x, y, z in map(_centre, rp)):
                    clash = (i, j)
                    break
            if clash:
                break
        if not clash:
            return regions
        joined = regions[clash[0]] + regions[clash[1]]
        regions = [rp for k, rp in enumerate(regions) if k not in clash] + [joined]
        regions.sort(key=lambda g: -sum(poly_area(p) for p in g))


def pick_size(span, requested):
    return max(requested, 1024) if span > BIG_SPAN else requested


def _shade(z, lo, hi):
    t = 0.5 if hi - lo < 1e-6 else (z - lo) / (hi - lo)
    t = min(1.0, max(0.0, t))
    return (int(40 + 195 * t), int(55 + 145 * t), int(100 - 10 * t))


def render_region(polys, ext, size):
    """Top-down RGBA rows (top row first, each bytearray of size*4): north (+X) up, east (-Y) right."""
    side = ext["maxX"] - ext["minX"]
    k = size / side
    alpha = [bytearray(size) for _ in range(size)]
    rgb = [bytearray(size * 3) for _ in range(size)]
    lo, hi = ext["minZ"], ext["maxZ"]
    for poly in sorted(polys, key=lambda q: sum(p[2] for p in q) / len(q)):
        col = _shade(sum(p[2] for p in poly) / len(poly), lo, hi)
        pts = [((ext["maxY"] - p[1]) * k, (ext["maxX"] - p[0]) * k) for p in poly]
        top = max(0, int(math.floor(min(p[1] for p in pts))))
        bot = min(size - 1, int(math.ceil(max(p[1] for p in pts))))
        for r in range(top, bot + 1):
            yc = r + 0.5
            xl, xr = None, None
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if y1 == y2:
                    continue
                if min(y1, y2) <= yc <= max(y1, y2):
                    x = x1 + (yc - y1) * (x2 - x1) / (y2 - y1)
                    xl = x if xl is None else min(xl, x)
                    xr = x if xr is None else max(xr, x)
            if xl is None:
                continue
            for c in range(max(0, int(math.ceil(xl - 0.5))), min(size - 1, int(math.floor(xr - 0.5))) + 1):
                alpha[r][c] = 255
                rgb[r][c * 3:c * 3 + 3] = bytes(col)
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        ci, ri = int(cx), int(cy)
        if 0 <= ci < size and 0 <= ri < size and not alpha[ri][ci]:
            alpha[ri][ci] = 255
            rgb[ri][ci * 3:ci * 3 + 3] = bytes(col)

    rows = []
    for r in range(size):
        row = bytearray(size * 4)
        for c in range(size):
            if not alpha[r][c]:
                continue
            red, grn, blu = rgb[r][c * 3], rgb[r][c * 3 + 1], rgb[r][c * 3 + 2]
            edge = (r == 0 or c == 0 or r == size - 1 or c == size - 1 or not alpha[r - 1][c]
                    or not alpha[r + 1][c] or not alpha[r][c - 1] or not alpha[r][c + 1])
            if edge:
                red, grn, blu = red * 11 // 20, grn * 11 // 20, blu * 11 // 20
            row[c * 4:c * 4 + 4] = bytes((red, grn, blu, 255))
        rows.append(row)
    return rows


def write_tga(path, size, rows):
    """Uncompressed 32-bit TGA, bottom-left origin (descriptor 0x08), BGRA."""
    head = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, size, size, 32, 0x08)
    with open(path, "wb") as f:
        f.write(head)
        for r in range(size - 1, -1, -1):
            src = rows[r]
            out = bytearray(len(src))
            out[0::4], out[1::4], out[2::4], out[3::4] = src[2::4], src[1::4], src[0::4], src[3::4]
            f.write(out)


# ---------------------------------------------------------------- bosses

def read_world_db(conf_path):
    """Parse WorldDatabaseInfo from worldserver.conf. The password is only ever handed to mysql."""
    with open(conf_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r'\s*WorldDatabaseInfo\s*=\s*"([^"]*)"', line)
            if m:
                parts = m.group(1).split(";")
                if len(parts) >= 5:
                    return {"host": parts[0], "port": parts[1], "user": parts[2],
                            "password": parts[3], "db": parts[4]}
    raise ValueError("WorldDatabaseInfo not found")


def mysql_runner(conf_path, exe=None):
    info = read_world_db(conf_path)
    exe = exe or (MYSQL_EXE if os.path.isfile(MYSQL_EXE) else "mysql")

    def run(sql):
        env = dict(os.environ, MYSQL_PWD=info["password"])
        p = subprocess.run([exe, "-h", info["host"], "-P", info["port"], "-u", info["user"], "-N", "-B",
                            "-D", info["db"], "-e", sql], env=env, capture_output=True, text=True,
                           encoding="utf-8", timeout=120)
        if p.returncode != 0:
            raise RuntimeError("mysql exit %d" % p.returncode)
        return p.stdout
    return run


def fetch_bosses(map_ids, runner):
    """{mapId: [boss dicts]} one per creature entry (its first spawn): encounter credits and rank 3."""
    ids = ",".join(str(int(i)) for i in sorted(map_ids))
    sql = ("SELECT c.map, c.id, ct.name, c.position_x, c.position_y, c.guid "
           "FROM creature c JOIN creature_template ct ON ct.entry = c.id "
           "WHERE c.map IN (" + ids + ") AND (ct.`rank` = 3 OR c.id IN "
           "(SELECT creditEntry FROM instance_encounters WHERE creditType = 0)) "
           "ORDER BY c.map, c.id, c.guid")
    out = {}
    seen = set()
    for line in runner(sql).splitlines():
        f = line.split("\t")
        if len(f) < 5:
            continue
        key = (int(f[0]), int(f[1]))
        if key in seen:
            continue
        seen.add(key)
        out.setdefault(int(f[0]), []).append({"entry": int(f[1]), "name": f[2],
                                              "x": float(f[3]), "y": float(f[4])})
    return out


def fetch_seeds(map_ids, runner):
    """{mapId: [(x, y, z)]}: every creature spawn on the maps plus the entrances (areatrigger_teleport targets)."""
    ids = ",".join(str(int(i)) for i in sorted(map_ids))
    sql = ("SELECT map, position_x, position_y, position_z FROM creature WHERE map IN (" + ids + ") "
           "UNION ALL SELECT target_map, target_position_x, target_position_y, target_position_z "
           "FROM areatrigger_teleport WHERE target_map IN (" + ids + ")")
    out = {}
    for line in runner(sql).splitlines():
        f = line.split("\t")
        if len(f) < 4:
            continue
        out.setdefault(int(f[0]), []).append((float(f[1]), float(f[2]), float(f[3])))
    return out


def assign_region(boss, regions, floors=None):
    """1-based region for a boss. With floors (per region, polygon centres as (x, y)) the region whose floor
    is nearest wins, since wing extents overlap; otherwise the nearest extent."""
    best, best_d = 1, None
    for i, e in enumerate(regions, 1):
        if floors is not None:
            d = min((math.hypot(boss["x"] - x, boss["y"] - y) for x, y in floors[i - 1]), default=math.inf)
        else:
            dx = max(e["minX"] - boss["x"], 0.0, boss["x"] - e["maxX"])
            dy = max(e["minY"] - boss["y"], 0.0, boss["y"] - e["maxY"])
            d = math.hypot(dx, dy)
        if best_d is None or d < best_d:
            best, best_d = i, d
    return best


# ---------------------------------------------------------------- Lua

def lua_str(s):
    out = ['"']
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 32:
            out.append("\\%03d" % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def render_lua(maps):
    lines = ["-- generated by modules/mod-leeroy/tools/instance_maps.py; do not edit", "InstanceMapMData = {"]
    for mid in sorted(maps):
        m = maps[mid]
        lines.append("  [%d] = {" % mid)
        lines.append("    name = %s," % lua_str(m["name"]))
        lines.append("    regions = {")
        for i, e in enumerate(m["regions"], 1):
            tex = "Interface\\AddOns\\InstanceMapM\\Maps\\%d-%d" % (mid, i)
            lines.append("      { tex = %s, minX = %.1f, maxX = %.1f," % (lua_str(tex), e["minX"], e["maxX"]))
            lines.append("        minY = %.1f, maxY = %.1f, minZ = %.1f, maxZ = %.1f }," %
                         (e["minY"], e["maxY"], e["minZ"], e["maxZ"]))
        lines.append("    },")
        if m["bosses"]:
            bs = ", ".join("{ name = %s, x = %.1f, y = %.1f, region = %d }" %
                           (lua_str(b["name"]), b["x"], b["y"], b["region"]) for b in m["bosses"])
            lines.append("    bosses = { %s }," % bs)
        else:
            lines.append("    bosses = { },")
        lines.append("  },")
    lines.append("}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- main

def main(argv=None, print_fn=print, runner=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=DEFAULT_ROOT + "/Data", help="server Data directory")
    ap.add_argument("--out", required=True, help="output directory (the addon folder)")
    ap.add_argument("--maps", help="comma-separated map ids (default: every map without a client map); "
                                   "MapData.lua then lists only these")
    ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--no-db", action="store_true", help="no database: no boss labels, and all floor drawn")
    ap.add_argument("--conf", default=DEFAULT_ROOT + "/configs/worldserver.conf")
    ap.add_argument("--install", help="addon source directory whose files are copied into --out")
    args = ap.parse_args(argv)

    with open(os.path.join(args.data, "dbc", "Map.dbc"), "rb") as f:
        map_dbc = f.read()
    with open(os.path.join(args.data, "dbc", "WorldMapArea.dbc"), "rb") as f:
        wma_dbc = f.read()
    avail = select_maps(map_dbc, wma_dbc)
    if args.maps:
        want = [int(x) for x in args.maps.split(",") if x.strip()]
        names = {i: avail.get(i, "Map %d" % i) for i in want}
    else:
        names = avail

    out = os.path.abspath(args.out)
    os.makedirs(os.path.join(out, "Maps"), exist_ok=True)
    if args.install and os.path.isdir(args.install):
        for n in ADDON_FILES:
            src = os.path.join(args.install, n)
            if os.path.isfile(src):
                shutil.copyfile(src, os.path.join(out, n))

    seeds, bosses, note = None, {}, None
    if not args.no_db and names:
        try:
            run = runner or mysql_runner(args.conf)
            seeds = fetch_seeds(list(names), run)
            bosses = fetch_bosses(list(names), run)
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
            seeds, bosses = None, {}
            note = "database: query failed (%s); all floor drawn, labels left out" % type(e).__name__

    mmaps = os.path.join(args.data, "mmaps")
    maps = {}
    for mid in sorted(names):
        polys, links, skipped = load_map_mesh(mmaps, mid)
        if seeds is None:
            kept, floor = polys, "all floor: --no-db" if args.no_db else "all floor: query failed"
        else:
            kept = used_floor(polys, links, seeds.get(mid, []))
            floor = "floor walkable from %d spawns and entrances" % len(seeds.get(mid, []))
        regions = distinct_regions(split_regions(kept))
        entry = {"name": names[mid], "regions": [], "bosses": []}
        for i, rp in enumerate(regions, 1):
            ext = region_extent(rp)
            size = pick_size(ext.pop("span"), args.size)
            write_tga(os.path.join(out, "Maps", "%d-%d.tga" % (mid, i)), size,
                      render_region(rp, ext, size))
            entry["regions"].append(ext)
        if entry["regions"]:
            floors = [[_centre(q)[:2] for q in rp] for rp in regions]
            for b in bosses.get(mid, []):
                entry["bosses"].append({"name": b["name"], "x": b["x"], "y": b["y"],
                                        "region": assign_region(b, entry["regions"], floors)})
            maps[mid] = entry
        sides = ", ".join("%.0f" % (e["maxX"] - e["minX"]) for e in entry["regions"])
        print_fn("map %d %s: regions %d%s, polys %d of %d (%s), bosses %d, skipped tiles %s" % (
            mid, names[mid], len(regions), " (%s yd)" % sides if sides else "", len(kept), len(polys), floor,
            len(entry["bosses"]), ",".join(skipped) or "0"))
    if note:
        print_fn(note)
    with open(os.path.join(out, "MapData.lua"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_lua(maps))
    return 0


if __name__ == "__main__":
    sys.exit(main())
