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
    """verts_wow: [(x, y, z)]; polys: [(index list, areaAndType)]. Detour stores (y, z, x)."""
    head = b"\x00" * ac_header
    ints = [version, 0, 0, 0, 0, len(polys), len(verts_wow)] + [0] * 7
    det = struct.pack("<4s14i", b"VAND", *ints)
    det += b"\x00" * (100 - len(det))
    vb = b"".join(struct.pack("<3f", y, z, x) for (x, y, z) in verts_wow)
    pb = b""
    for idx, at in polys:
        v = list(idx) + [0] * (6 - len(idx))
        pb += struct.pack("<I6H6HHBB", 0, *v, *([0xFFFF] * 6), 1, len(idx), at)
    return head + det + vb + pb


def quad_poly(x0, y0, size, z=0.0):
    return [(x0, y0, z), (x0 + size, y0, z), (x0 + size, y0 + size, z), (x0, y0 + size, z)]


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
            polys, skipped = im.load_map_polys(d, 409)
            self.assertEqual(len(polys), 1)
            self.assertEqual(skipped, ["no-magic"])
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
            put(p, '# c\nWorldDatabaseInfo     = "127.0.0.1;3306;acore;sekret;acore_world"\n')
            info = im.read_world_db(p)
            self.assertEqual((info["host"], info["port"], info["user"], info["db"]),
                             ("127.0.0.1", "3306", "acore", "acore_world"))
            self.assertEqual(info["password"], "sekret")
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
            self.assertEqual(len(lines), 1)
            self.assertIn("409", lines[0])
            self.assertIn("regions 1", lines[0])
            self.assertIn("polys 2", lines[0])
            self.assertIn("[409]", get(out + "/MapData.lua", "r"))
            out2 = os.path.join(d, "out2")
            self.assertEqual(im.main(["--data", data, "--out", out2, "--no-db", "--install", d + "/none"],
                                     print_fn=lambda s: None), 0)
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
