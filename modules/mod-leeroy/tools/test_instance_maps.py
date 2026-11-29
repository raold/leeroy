"""Tests for instance_maps.py: synthetic data only; real-file checks skip when the server data is absent."""
import os
import shutil
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import instance_maps as im  # noqa: E402

REAL_DATA = "F:/azerothcore/build/bin/RelWithDebInfo/Data"


def build_tile(verts_wow, polys, version=7, ac_header=20):
    """verts_wow: [(x, y, z)]; polys: [(index list, areaAndType)] or [(index list, areaAndType, neis)].
    Detour stores (y, z, x)."""
    head = b"\x00" * ac_header
    ints = [version, 0, 0, 0, 0, len(polys), len(verts_wow)] + [0] * 7
    det = struct.pack("<4s14i", b"VAND", *ints)
    det += b"\x00" * (100 - len(det))
    vb = b"".join(struct.pack("<3f", y, z, x) for (x, y, z) in verts_wow)
    pb = b""
    for p in polys:
        idx, at = p[0], p[1]
        neis = list(p[2]) if len(p) > 2 else []
        v = list(idx) + [0] * (6 - len(idx))
        pb += struct.pack("<I6H6HHBB", 0, *v, *(neis + [0] * (6 - len(neis))), 1, len(idx), at)
    return head + det + vb + pb


def quad_poly(x0, y0, size, z=0.0):
    return [(x0, y0, z), (x0 + size, y0, z), (x0 + size, y0 + size, z), (x0, y0 + size, z)]


def strip(x0, y0, n, size=20, z=0.0, step_x=0, base=0):
    """n quads in a row along +y (or +x with step_x), each linked to the next: (polys, links), links offset by base."""
    polys = [quad_poly(x0 + i * size * step_x, y0 + i * size * (1 - step_x), size, z) for i in range(n)]
    links = [[base + j for j in (i - 1, i + 1) if 0 <= j < n] for i in range(n)]
    return polys, links


def mesh(*parts):
    """Join strips built with consecutive bases."""
    polys, links = [], []
    for p, ln in parts:
        polys += p
        links += ln
    return polys, links


def put(path, data):
    mode = "w" if isinstance(data, str) else "wb"
    with open(path, mode) as f:
        f.write(data)


def get(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()


def make_dbc(rows, strings=()):
    blob = b"\x00"
    offs = {}
    for s in strings:
        if s and s not in offs:
            offs[s] = len(blob)
            blob += s.encode() + b"\x00"
    fc = len(rows[0])
    out = struct.pack("<4s4I", b"WDBC", len(rows), fc, fc * 4, len(blob))
    for r in rows:
        out += struct.pack("<%dI" % fc, *[offs[v] if isinstance(v, str) else v for v in r])
    return out + blob


class TileTests(unittest.TestCase):
    def test_parses_polys_in_wow_order_and_skips_off_mesh(self):
        verts = [(10, 20, 5), (14, 20, 5), (14, 24, 6), (10, 24, 6), (12, 30, 7)]
        data = build_tile(verts, [([0, 1, 2, 3], 1), ([3, 2, 4], 1), ([0, 4], (1 << 6) | 2)])
        polys = im.parse_tile(data)
        self.assertEqual(len(polys), 2)
        self.assertEqual(polys[0], [(10.0, 20.0, 5.0), (14.0, 20.0, 5.0), (14.0, 24.0, 6.0), (10.0, 24.0, 6.0)])
        self.assertEqual(polys[1][2], (12.0, 30.0, 7.0))

    def test_ac_header_length_is_found_by_magic(self):
        for n in (20, 32, 8):
            polys = im.parse_tile(build_tile(quad_poly(0, 0, 4), [([0, 1, 2, 3], 1)], ac_header=n))
            self.assertEqual(len(polys), 1)

    def test_bad_tiles_raise_codes(self):
        with self.assertRaises(im.TileError) as c:
            im.parse_tile(b"\x00" * 200)
        self.assertEqual(c.exception.code, "no-magic")
        with self.assertRaises(im.TileError) as c:
            im.parse_tile(build_tile(quad_poly(0, 0, 4), [([0, 1, 2, 3], 1)], version=6))
        self.assertEqual(c.exception.code, "version")
        good = build_tile(quad_poly(0, 0, 4), [([0, 1, 2, 3], 1)])
        with self.assertRaises(im.TileError) as c:
            im.parse_tile(good[:-10])
        self.assertEqual(c.exception.code, "short")
        with self.assertRaises(im.TileError) as c:
            im.parse_tile(build_tile(quad_poly(0, 0, 4), [([0, 1, 2, 9], 1)]))
        self.assertEqual(c.exception.code, "vertex-index")

    def test_load_map_skips_broken_tile_and_other_maps(self):
        d = tempfile.mkdtemp()
        try:
            good = build_tile(quad_poly(0, 0, 4), [([0, 1, 2, 3], 1)])
            put(os.path.join(d, "4093031.mmtile"), good)
            put(os.path.join(d, "4093032.mmtile"), b"junk")
            put(os.path.join(d, "4103031.mmtile"), good)
            put(os.path.join(d, "409.mmap"), b"x")
            polys, links, skipped = im.load_map_mesh(d, 409)
            self.assertEqual(len(polys), 1)
            self.assertEqual(links, [[]])
            self.assertEqual(skipped, ["no-magic"])
        finally:
            shutil.rmtree(d)

    def test_reads_neighbours_and_border_edges(self):
        verts = [(0, 0, 1), (10, 0, 1), (10, 10, 1), (0, 10, 1), (10, 20, 1), (0, 20, 1)]
        # Detour poly 0 is off-mesh; poly 1's edge 2 meets poly 2, its edge 0 lies on the tile's min wow Y (side 4)
        data = build_tile(verts, [([0, 4], (1 << 6) | 2), ([0, 1, 2, 3], 1, [0x8000 | 4, 0, 3, 0]),
                                  ([3, 2, 4, 5], 1, [2, 0, 0, 0])])
        polys, links, border = im.read_tile(data)
        self.assertEqual(len(polys), 2)
        self.assertEqual(links, [[1], [0]])
        self.assertEqual(border, [(0, 4, (0.0, 0.0, 1.0), (10.0, 0.0, 1.0))])
        self.assertEqual(im.parse_tile(data), polys)

    def test_border_edges_join_matching_neighbours_only(self):
        links = [[] for _ in range(6)]
        im.join_borders([
            (0, 0, (10, 0, 5), (0, 0, 5)),        # tile max wow Y at y = 0, x 0..10
            (1, 4, (0, 0, 6), (10, 0, 6)),        # the neighbour's min wow Y, 1 yd higher: joined
            (2, 4, (0, 0, 50), (10, 0, 50)),      # same line, 45 yd higher: a different floor
            (3, 4, (20, 0, 5), (30, 0, 5)),       # same line, no overlap
            (4, 2, (0, 0, 0), (0, 10, 0)),        # tile max wow X at x = 0
            (5, 6, (0, 15, 0), (0, 5, 0)),        # the neighbour's min wow X, overlapping y 5..10: joined
        ], links)
        self.assertEqual(links, [[1], [0], [], [], [5], [4]])

    def test_tiles_join_across_their_border(self):
        d = tempfile.mkdtemp()
        try:
            # the first tile's top edge lies on its max wow Y (side 0), the second's bottom edge on its min (side 4)
            put(os.path.join(d, "4093031.mmtile"),
                build_tile(quad_poly(0, -10, 10), [([0, 1, 2, 3], 1, [0, 0, 0x8000, 0])]))
            put(os.path.join(d, "4093032.mmtile"),
                build_tile(quad_poly(0, 0, 10), [([0, 1, 2, 3], 1, [0x8004, 0, 0, 0])]))
            polys, links, _ = im.load_map_mesh(d, 409)
            self.assertEqual(links, [[1], [0]])
        finally:
            shutil.rmtree(d)


class RegionTests(unittest.TestCase):
    def floor(self, x0, y0, n, size=20, z=0.0):
        return [quad_poly(x0 + i * size, y0, size, z) for i in range(n)]

    def test_two_floors_300_yards_apart_are_two_regions_largest_first(self):
        regions = im.split_regions(self.floor(0, 0, 6) + self.floor(0, 300, 3))
        self.assertEqual([len(r) for r in regions], [6, 3])

    def test_corridor_joins_floors(self):
        a = self.floor(0, 0, 3, size=30)
        b = self.floor(0, 130, 3, size=30)
        corridor = [quad_poly(30, 30 + i * 20, 20) for i in range(5)]
        regions = im.split_regions(a + b + corridor)
        self.assertEqual(len(regions), 1)
        self.assertEqual(len(regions[0]), len(a + b + corridor))

    def test_scraps_under_400_sq_yards_are_dropped(self):
        main = self.floor(0, 0, 5, size=30)
        self.assertEqual(len(im.split_regions(main + [quad_poly(500, 500, 15)])), 1)
        self.assertEqual(len(im.split_regions(main + [quad_poly(500, 500, 21)])), 2)

    def test_thresholds_pinned(self):
        self.assertEqual((im.GRID, im.DILATE, im.MIN_AREA, im.MARGIN), (2.0, 20.0, 400.0, 0.08))
        self.assertEqual((im.REACH, im.SEED_XY, im.SEED_BELOW, im.SEED_ABOVE, im.LINK_CLIMB),
                         (150.0, 5.0, 3.0, 10.0, 3.0))

    def test_pick_slack_is_the_addons(self):
        core = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon", "InstanceMapM", "Core.lua")
        self.assertIn("Core.Z_SLACK = %g " % im.PICK_Z_SLACK, get(core, "r"))

    def test_regions_the_addon_cannot_tell_apart_are_one(self):
        # A long hall and, 80 yd off, a long thin wing: separate floors, but the wing's square reaches over the hall
        # and is the smaller, so the addon would show the wing's picture on that part of the hall.
        hall = strip(0, 0, 20, step_x=1)                   # x 0..400, y 0..20
        wing = strip(150, 100, 10, step_x=1, base=20)      # x 150..350, y 100..120
        polys = hall[0] + wing[0]
        self.assertEqual(len(im.split_regions(polys)), 2)
        self.assertEqual([len(r) for r in im.distinct_regions(im.split_regions(polys))], [30])
        # the same wing 100 yd higher: its z range does not fit the hall, so the addon tells them apart
        high = strip(150, 100, 10, z=100.0, step_x=1, base=20)
        regions = im.distinct_regions(im.split_regions(hall[0] + high[0]))
        self.assertEqual([len(r) for r in regions], [20, 10])


class FloorTests(unittest.TestCase):
    def test_plane_above_and_far_terrain_dropped_corridor_between_spawns_kept(self):
        # Two rooms of spawns joined by a 160-yd corridor with none, a plane 200 yd above the first room (the
        # surface over an underground instance) and terrain far off; neither joined to the rooms.
        room_a = strip(0, 0, 3, base=0)                   # y 0..60
        corridor = strip(0, 60, 8, base=3)                # y 60..220
        room_b = strip(0, 220, 3, base=11)                # y 220..280
        above = strip(0, 0, 3, z=200.0, base=14)
        far = strip(1000, 0, 3, base=17)
        polys, links = mesh(room_a, corridor, room_b, above, far)
        links[2].append(3)
        links[3].insert(0, 2)
        links[10].append(11)
        links[11].insert(0, 10)
        seeds = [(10, 10, 0.5), (12, 50, 0), (8, 230, 1.0), (10, 270, 0)]
        kept = im.used_floor(polys, links, seeds)
        self.assertEqual(kept, polys[:14])
        self.assertEqual(len(im.split_regions(kept)), 1)

    def test_floor_beyond_reach_of_every_spawn_is_dropped(self):
        polys, links = strip(0, 0, 20)                     # 400 yd of joined floor, quad centres 20 yd apart
        kept = im.used_floor(polys, links, [(10, 10, 0)])
        self.assertEqual(kept, polys[:8])                  # centres within 150 yd of walking

    def test_no_spawns_keep_nothing(self):
        polys, links = strip(0, 0, 3)
        self.assertEqual(im.used_floor(polys, links, []), [])

    def test_where_a_spawn_lands(self):
        polys = [quad_poly(0, 0, 20, z=0.0), quad_poly(0, 0, 20, z=6.0), quad_poly(100, 0, 20, z=0.0)]
        self.assertEqual(im.seed_polys(polys, [(10, 10, 0.5)]), {0})        # the floor it stands on
        self.assertEqual(im.seed_polys(polys, [(10, 10, 6.2)]), {1})        # the floor above, stacked
        self.assertEqual(im.seed_polys(polys, [(110, 10, 9.0)]), {2})       # hovering 9 yd up
        self.assertEqual(im.seed_polys(polys, [(124, 10, 0.0)]), {2})       # 4 yd beside it
        self.assertEqual(im.seed_polys(polys, [(110, 10, 50.0)]), set())    # flying over it
        self.assertEqual(im.seed_polys(polys, [(110, 10, -4.0)]), set())    # under it
        self.assertEqual(im.seed_polys(polys, [(130, 10, 0.0)]), set())     # 10 yd off


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.polys = [quad_poly(100, 200, 60, z=1.0), quad_poly(160, 200, 60, z=11.0)]
        self.ext = im.region_extent(self.polys)
        self.size = 256
        self.rows = im.render_region(self.polys, self.ext, self.size)

    def pix(self, x, y):
        e = self.ext
        u = (e["maxY"] - y) / (e["maxY"] - e["minY"])
        v = (e["maxX"] - x) / (e["maxX"] - e["minX"])
        return self.rows[int(v * self.size)][int(u * self.size) * 4:int(u * self.size) * 4 + 4]

    def test_extent_is_square_with_margin(self):
        e = self.ext
        self.assertAlmostEqual(e["maxX"] - e["minX"], e["maxY"] - e["minY"], places=6)
        self.assertGreaterEqual(e["maxX"] - e["minX"], 120 / 0.84 - 0.2)
        self.assertEqual((e["minZ"], e["maxZ"]), (1.0, 11.0))

    def test_uv_of_centroid_lands_on_polygon(self):
        for poly in self.polys:
            cx = sum(p[0] for p in poly) / 4
            cy = sum(p[1] for p in poly) / 4
            self.assertEqual(self.pix(cx, cy)[3], 255)

    def test_corner_transparent_center_opaque_and_height_shade(self):
        self.assertEqual(self.rows[0][3], 0)
        self.assertEqual(self.rows[self.size - 1][self.size * 4 - 1], 0)
        low, high = self.pix(130, 230), self.pix(190, 230)
        self.assertGreater(sum(high[:3]), sum(low[:3]))

    def test_edge_pixels_are_darker(self):
        e = self.ext
        v = (e["maxX"] - 130) / (e["maxX"] - e["minX"])
        row = self.rows[int(v * self.size)]
        opaque = [c for c in range(self.size) if row[c * 4 + 3] == 255]
        edge, inner = opaque[0], opaque[len(opaque) // 4]
        self.assertLess(sum(row[edge * 4:edge * 4 + 3]), sum(row[inner * 4:inner * 4 + 3]))

    def test_tga_bytes(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "t.tga")
            im.write_tga(p, self.size, self.rows)
            b = get(p)
            self.assertEqual(len(b), 18 + self.size * self.size * 4)
            self.assertEqual(b[0:3], bytes([0, 0, 2]))
            self.assertEqual(struct.unpack_from("<HH", b, 12), (self.size, self.size))
            self.assertEqual((b[16], b[17]), (32, 0x08))
            # bottom-left origin: file row 0 is the image's bottom row, as BGRA
            bottom = bytes(self.rows[self.size - 1])
            self.assertEqual(b[18:18 + 4 * self.size], b"".join(
                bytes([bottom[i + 2], bottom[i + 1], bottom[i], bottom[i + 3]]) for i in range(0, len(bottom), 4)))
            e = self.ext
            u = (e["maxY"] - 230) / (e["maxY"] - e["minY"])
            v = (e["maxX"] - 130) / (e["maxX"] - e["minX"])
            col, rt = int(u * self.size), int(v * self.size)
            off = 18 + ((self.size - 1 - rt) * self.size + col) * 4
            r, g, bl, a = self.rows[rt][col * 4:col * 4 + 4]
            self.assertEqual(b[off:off + 4], bytes([bl, g, r, a]))
            self.assertEqual(a, 255)
        finally:
            shutil.rmtree(d)

    def test_size_choice(self):
        self.assertEqual(im.pick_size(500, 512), 512)
        self.assertEqual(im.pick_size(700, 512), 1024)
        self.assertEqual(im.pick_size(700, 2048), 2048)


class LuaTests(unittest.TestCase):
    def fixture(self):
        return {409: {"name": "Molten Core", "regions": [
            {"minX": 480.0, "maxX": 1350.0, "minY": -1270.0, "maxY": -400.0, "minZ": -233.0, "maxZ": 40.0}],
            "bosses": [{"name": 'Ragnaros "the" \\ Lord', "x": 1.0, "y": 2.5, "region": 1}]}}

    def test_matches_contract_b(self):
        txt = im.render_lua(self.fixture())
        expect = (
            '-- generated by modules/mod-leeroy/tools/instance_maps.py; do not edit\n'
            'InstanceMapMData = {\n'
            '  [409] = {\n'
            '    name = "Molten Core",\n'
            '    regions = {\n'
            '      { tex = "Interface\\\\AddOns\\\\InstanceMapM\\\\Maps\\\\409-1", minX = 480.0, maxX = 1350.0,\n'
            '        minY = -1270.0, maxY = -400.0, minZ = -233.0, maxZ = 40.0 },\n'
            '    },\n'
            '    bosses = { { name = "Ragnaros \\"the\\" \\\\ Lord", x = 1.0, y = 2.5, region = 1 } },\n'
            '  },\n'
            '}\n')
        self.assertEqual(txt, expect)

    def test_stable_order_and_empty_bosses(self):
        m = self.fixture()
        m[189] = {"name": "Scarlet Monastery", "regions": m[409]["regions"], "bosses": []}
        txt = im.render_lua(m)
        self.assertLess(txt.index("[189]"), txt.index("[409]"))
        self.assertIn("bosses = { },", txt)
        self.assertEqual(txt, im.render_lua(m))

    def test_lua_escape(self):
        self.assertEqual(im.lua_str('a"b\\c\nd'), '"a\\"b\\\\c\\nd"')


class SelectionTests(unittest.TestCase):
    def test_select_maps(self):
        map_rows = [(409, 0, 2, 0, 0, "Molten Core"), (533, 0, 2, 0, 0, "Naxxramas"),
                    (230, 0, 1, 0, 0, "Blackrock Depths"), (0, 0, 0, 0, 0, "Eastern Kingdoms"),
                    (489, 0, 3, 0, 0, "Warsong"), (189, 0, 1, 0, 0, "Scarlet Monastery")]
        mdbc = make_dbc(map_rows, strings=[r[5] for r in map_rows])
        wma = make_dbc([(1, 0, 14, 0, 0), (2, 533, 5, 0, 0)])
        self.assertEqual(im.select_maps(mdbc, wma),
                         {189: "Scarlet Monastery", 230: "Blackrock Depths", 409: "Molten Core"})

    @unittest.skipUnless(os.path.isdir(REAL_DATA + "/dbc"), "no server data")
    def test_real_files(self):
        got = im.select_maps(get(REAL_DATA + "/dbc/Map.dbc"),
                             get(REAL_DATA + "/dbc/WorldMapArea.dbc"))
        for ok in (409, 249, 189):
            self.assertIn(ok, got)
        for no in (533, 603, 631):
            self.assertNotIn(no, got)
        self.assertEqual(got[409], "Molten Core")


class BossTests(unittest.TestCase):
    def test_bosses_first_spawn_and_region_assignment(self):
        out = "409\t12118\tLucifron\t100.5\t200.5\t0\n409\t12118\tLucifron\t5\t5\t0\n409\t11502\tRagnaros\t900\t-300\t1\n"
        seen = []

        def runner(sql):
            seen.append(sql)
            return out
        rows = im.fetch_bosses([409], runner)
        self.assertEqual(len(rows[409]), 2)
        self.assertEqual(rows[409][0]["name"], "Lucifron")
        self.assertEqual(rows[409][0]["x"], 100.5)
        self.assertEqual(len(seen), 1)
        self.assertIn("instance_encounters", seen[0])
        self.assertTrue(seen[0].lstrip().upper().startswith("SELECT"))
        regions = [{"minX": 0, "maxX": 300, "minY": 0, "maxY": 300},
                   {"minX": 800, "maxX": 1000, "minY": -400, "maxY": -200}]
        self.assertEqual(im.assign_region(rows[409][0], regions), 1)
        self.assertEqual(im.assign_region(rows[409][1], regions), 2)
        self.assertEqual(im.assign_region({"x": 600, "y": -250}, regions), 2)

    def test_seeds_are_every_spawn_and_entrance(self):
        seen = []

        def runner(sql):
            seen.append(sql)
            return "409\t1.5\t2\t-3.25\n409\t4\t5\t6\n36\t7\t8\t9\nbad\n"
        self.assertEqual(im.fetch_seeds([409, 36], runner), {409: [(1.5, 2.0, -3.25), (4.0, 5.0, 6.0)],
                                                             36: [(7.0, 8.0, 9.0)]})
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].startswith("SELECT"))
        self.assertIn("FROM creature WHERE map IN (36,409)", seen[0])
        self.assertIn("FROM areatrigger_teleport WHERE target_map IN (36,409)", seen[0])

    def test_overlapping_extents_use_nearest_floor(self):
        big = {"minX": 0, "maxX": 1000, "minY": 0, "maxY": 1000}
        wing = {"minX": 400, "maxX": 600, "minY": 400, "maxY": 600}
        floors = [[(50, 50), (900, 900)], [(450, 450), (550, 550)]]
        self.assertEqual(im.assign_region({"x": 500, "y": 500}, [big, wing], floors), 2)
        self.assertEqual(im.assign_region({"x": 60, "y": 60}, [big, wing], floors), 1)

    def test_conf_parse(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "w.conf")
            fake = "-".join(("not", "a", "real", "value"))  # built at runtime so secret scanners see no literal
            put(p, '# c\nWorldDatabaseInfo     = "127.0.0.1;3306;acore;' + fake + ';acore_world"\n')
            info = im.read_world_db(p)
            self.assertEqual((info["host"], info["port"], info["user"], info["db"]),
                             ("127.0.0.1", "3306", "acore", "acore_world"))
            self.assertEqual(info["password"], fake)
        finally:
            shutil.rmtree(d)


class CliTests(unittest.TestCase):
    def test_end_to_end_synthetic_with_install(self):
        d = tempfile.mkdtemp()
        try:
            data = os.path.join(d, "Data")
            os.makedirs(data + "/dbc")
            os.makedirs(data + "/mmaps")
            put(data + "/dbc/Map.dbc", 
                make_dbc([(409, 0, 2, 0, 0, "Molten Core")], strings=["Molten Core"]))
            put(data + "/dbc/WorldMapArea.dbc", make_dbc([(1, 0, 14, 0, 0)]))
            verts = quad_poly(100, 100, 50) + quad_poly(150, 100, 50)
            put(data + "/mmaps/4093031.mmtile", 
                build_tile(verts, [([0, 1, 2, 3], 1), ([4, 5, 6, 7], 1)]))
            addon = os.path.join(d, "addon")
            os.makedirs(addon)
            for n in ("InstanceMapM.toc", "Core.lua", "InstanceMapM.lua", "Other.lua"):
                put(os.path.join(addon, n), n)
            out = os.path.join(d, "out")
            lines = []
            rc = im.main(["--data", data, "--out", out, "--no-db", "--install", addon], print_fn=lines.append)
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(out + "/Maps/409-1.tga"))
            self.assertTrue(os.path.isfile(out + "/MapData.lua"))
            self.assertTrue(os.path.isfile(out + "/Core.lua"))
            self.assertFalse(os.path.exists(out + "/Other.lua"))
            self.assertEqual(os.path.getsize(out + "/Maps/409-1.tga"), 18 + 512 * 512 * 4)
            self.assertEqual(lines, ["map 409 Molten Core: regions 1 (119 yd), polys 2 of 2 (all floor: --no-db), "
                                     "bosses 0, skipped tiles 0"])
            self.assertIn("[409]", get(out + "/MapData.lua", "r"))
            out2 = os.path.join(d, "out2")
            self.assertEqual(im.main(["--data", data, "--out", out2, "--no-db", "--install", d + "/none"],
                                     print_fn=lambda s: None), 0)
        finally:
            shutil.rmtree(d)

    def synthetic_data(self, d):
        """Molten Core: a room of two joined quads and, 500 yd off, a plane joined to nothing."""
        data = os.path.join(d, "Data")
        os.makedirs(data + "/dbc")
        os.makedirs(data + "/mmaps")
        put(data + "/dbc/Map.dbc", make_dbc([(409, 0, 2, 0, 0, "Molten Core")], strings=["Molten Core"]))
        put(data + "/dbc/WorldMapArea.dbc", make_dbc([(1, 0, 14, 0, 0)]))
        verts = quad_poly(100, 100, 50) + quad_poly(150, 100, 50) + quad_poly(600, 600, 50)
        put(data + "/mmaps/4093031.mmtile", build_tile(verts, [
            ([0, 1, 2, 3], 1, [0, 2, 0, 0]), ([4, 5, 6, 7], 1, [0, 0, 0, 1]), ([8, 9, 10, 11], 1)]))
        return data

    def test_database_keeps_only_floor_walkable_from_spawns(self):
        d = tempfile.mkdtemp()
        try:
            data = self.synthetic_data(d)

            def runner(sql):
                if "areatrigger_teleport" in sql:
                    return "409\t120\t120\t0.5\n409\t130\t110\t0\n"
                return "409\t12118\tLucifron\t180\t120\t1\n"
            out = os.path.join(d, "out")
            lines = []
            self.assertEqual(im.main(["--data", data, "--out", out], print_fn=lines.append, runner=runner), 0)
            self.assertEqual(lines, ["map 409 Molten Core: regions 1 (119 yd), polys 2 of 3 (floor walkable from "
                                     "2 spawns and entrances), bosses 1, skipped tiles 0"])
            lua = get(out + "/MapData.lua", "r")
            self.assertIn('{ name = "Lucifron", x = 180.0, y = 120.0, region = 1 }', lua)
            self.assertIn("minX = 90.5, maxX = 209.6", lua)
            self.assertEqual(sorted(os.listdir(out + "/Maps")), ["409-1.tga"])
        finally:
            shutil.rmtree(d)

    def test_failed_query_draws_all_floor_and_says_so(self):
        d = tempfile.mkdtemp()
        try:
            data = self.synthetic_data(d)

            def runner(sql):
                raise RuntimeError("mysql exit 1")
            lines = []
            self.assertEqual(im.main(["--data", data, "--out", os.path.join(d, "out")], print_fn=lines.append,
                                     runner=runner), 0)
            self.assertIn("polys 3 of 3 (all floor: query failed), bosses 0", lines[0])
            self.assertEqual(lines[-1], "database: query failed (RuntimeError); all floor drawn, labels left out")
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
