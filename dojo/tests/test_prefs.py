"""Owner preference tuning: traces, knobs, the variant maker, the renderer and the readout, on synthetic data.
The study smoke tests run only where the ``prefs`` extra is installed."""

import importlib.util
import json
import math
import os
import random
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from leeroy_dojo.prefs import analysis, knobs, pairs, render, traces, variant

HAVE_STUDY = all(importlib.util.find_spec(m) for m in ("optuna", "optuna_dashboard", "torch", "botorch"))
EXTREME = {"space_r": 6.0, "urgent_mu": 1.0, "normal_mu": 3.0, "offset_sd": 0.3, "face_rate": 0.5, "face_median": 90.0}


def track(guid, role, pts, cls=8, hp=100):
    """pts: [(t, x, y)] in yards."""
    return traces.Track(guid, role, cls, [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts],
                        [hp] * len(pts))


def stand(x, y, seconds):
    return [(t, x, y) for t in range(seconds + 1)]


def run(x0, x1, start, seconds, speed=7.0):
    return [(t, min(x1, x0 + max(0.0, t - start) * speed), 0.0) for t in range(seconds + 1)]


def clip(seconds=12, casts=(3.0,), run_start=4):
    members = [track(1000, "tank", stand(5.0, 0.0, seconds), cls=1),
               track(2, "ranged", stand(0.0, 0.0, seconds)), track(3, "ranged", stand(0.5, 0.0, seconds)),
               track(4, "melee", run(0.0, 20.0, run_start, seconds), cls=4)]
    boss = traces.Track(0, "boss", 0, list(range(seconds + 1)), [8.0] * (seconds + 1), [0.0] * (seconds + 1),
                        [100] * (seconds + 1))
    return traces.Clip("p", "c", float(seconds), members, boss, list(casts), [(6.0, 1.0, 1.0)])


def blocked_clip(casts=(3.0,)):
    """A ranged member runs to (20, 0) after a cast; another ranged member stands right there."""
    members = [track(1000, "tank", stand(5.0, 0.0, 14), cls=1),
               track(2, "ranged", run(0.0, 20.0, 4, 14)), track(3, "ranged", stand(20.3, 0.0, 14))]
    boss = traces.Track(0, "boss", 0, list(range(15)), [8.0] * 15, [0.0] * 15, [100] * 15)
    return traces.Clip("p", "c", 14.0, members, boss, list(casts), [])


def at(frames, guid):
    return next(m for m in frames.members if m.guid == guid)


def max_speed(m, fps=variant.FPS):
    return max(math.hypot(m.x[k + 1] - m.x[k], m.y[k + 1] - m.y[k]) * fps for k in range(len(m.x) - 1))


class Knobs(unittest.TestCase):
    def test_defaults_inside_ranges_and_roundtrip(self):
        for k in knobs.KNOBS:
            self.assertTrue(k.low <= k.default <= k.high, k.name)
        back = knobs.from_unit(knobs.to_unit(knobs.DEFAULTS))
        for k in knobs.NAMES:
            self.assertAlmostEqual(back[k], knobs.DEFAULTS[k])

    def test_ranges_do_not_pass_native_clamps_and_low_corner_is_valid(self):
        self.assertLessEqual(knobs.BY_NAME["urgent_mu"].high, variant.URGENT_CLAMP[1])
        self.assertLessEqual(knobs.BY_NAME["normal_mu"].high, variant.NORMAL_CLAMP[1])
        self.assertEqual(knobs.clamp(knobs.LOW), knobs.LOW)
        with self.assertRaises(KeyError):
            knobs.clamp({"nope": 1})


class Variants(unittest.TestCase):
    def test_none_is_the_recording(self):
        f = variant.make_variant(clip(), None)
        self.assertAlmostEqual(at(f, 4).x[60], 14.0, places=6)  # t = 6 s -> (6 - 4) * 7
        self.assertEqual(f.n, 121)

    def test_urgent_delay_is_clamped_to_native_and_follows_a_cast(self):
        for seed in range(15):
            f = variant.make_variant(clip(), dict(knobs.DEFAULTS, urgent_mu=0.05, offset_sd=0.0), seed=seed)
            self.assertEqual(at(f, 4).x[41], 0.0)  # the 0.15 s floor: no step at 4.1 s although the recording has one
            slow = variant.make_variant(clip(), dict(knobs.DEFAULTS, urgent_mu=1.0, offset_sd=0.3), seed=seed)
            self.assertGreaterEqual(at(slow, 4).x[75], 17.0 - 1e-6)  # never later than the 1.0 s ceiling (t = 7.5)

    def test_normal_delay_only_after_standing_and_not_for_urgent_or_tanks(self):
        no_cast = clip(casts=())
        d = variant.make_variant(no_cast, dict(knobs.DEFAULTS, normal_mu=3.0, urgent_mu=0.05), seed=1)
        self.assertEqual(at(d, 4).x[41], 0.0)  # a follow start after 4 s standing waits at least 0.15 s
        quick = clip(casts=(), run_start=1)  # starts after only 1 s standing: no follow, no delay
        q = variant.make_variant(quick, dict(knobs.DEFAULTS, normal_mu=3.0), seed=1)
        self.assertAlmostEqual(at(q, 4).x[20], 7.0, places=6)
        tank_run = clip(casts=())
        tank_run.members[0] = track(1000, "tank", run(5.0, 25.0, 4, 12), cls=1)
        t = variant.make_variant(tank_run, dict(knobs.DEFAULTS, normal_mu=3.0), seed=1)
        self.assertAlmostEqual(at(t, 1000).x[60], 5.0 + 14.0, places=6)

    def test_common_random_numbers_and_smoothness(self):
        s = dict(knobs.DEFAULTS)
        a = variant.make_variant(clip(), s, seed=9)
        b = variant.make_variant(clip(), s, seed=9)
        self.assertEqual(at(a, 4).x, at(b, 4).x)
        c = variant.make_variant(clip(), dict(s, urgent_mu=s["urgent_mu"] + 0.01), seed=9)
        self.assertLess(max(abs(x - y) for x, y in zip(at(a, 4).x, at(c, 4).x)), 1.0)

    def test_drift_between_moves_follows_the_recording(self):
        pts = [(tt, min(21.0, 7.0 * tt), 0.0) for tt in range(4)]  # run to 21 yd
        pts += [(4 + i, 21.0 + 0.5 * (i + 1), 0.0) for i in range(10)]  # drift at 0.5 yd/s for 10 s
        pts += [(14 + i, 26.0 + 7.0 * (i + 1), 0.0) for i in range(5)]  # run again
        c = traces.Clip("p", "c", 18.0, [track(2, "ranged", pts)], None, [], [])
        self.assertLessEqual(max_speed(variant.make_variant(c, None).members[0]), 7.01)
        for s in (knobs.LOW, knobs.DEFAULTS, EXTREME):
            for seed in (1, 2, 3):
                m = variant.make_variant(c, s, seed=seed).members[0]
                self.assertLessEqual(max_speed(m), 8.0, (s, seed))  # no freeze at the end of a move and jump later

    def test_lag_recovery_never_exceeds_run_speed_in_the_codex_case_and_a_sweep(self):
        # stand 2 s, run 7 yd/s 3 s, drift 0.5 yd/s 4 s, run again
        pts = [(0, 0.0, 0.0), (1, 0.0, 0.0), (2, 0.0, 0.0), (3, 7.0, 0.0), (4, 14.0, 0.0), (5, 21.0, 0.0)]
        pts += [(5 + i, 21.0 + 0.5 * i, 0.0) for i in range(1, 5)]
        pts += [(9 + i, 23.0 + 7.0 * i, 0.0) for i in range(1, 6)]
        c = traces.Clip("p", "c", 14.0, [track(2, "ranged", pts)], None, [], [])
        self.assertLessEqual(max_speed(variant.make_variant(c, None).members[0]), 7.01)
        exact = dict(knobs.DEFAULTS, normal_mu=3.0, space_r=0.0)
        self.assertLessEqual(max_speed(variant.make_variant(c, exact, seed=0).members[0]), 8.0)
        for mu in (0.15, 0.5, 1.0, 2.0, 3.0):
            for off in (0.0, 0.3):
                for seed in range(30):
                    m = variant.make_variant(c, dict(exact, normal_mu=mu, offset_sd=off), seed=seed).members[0]
                    self.assertLessEqual(max_speed(m), 8.0, (mu, off, seed))

    def test_h1_acts_only_on_an_urgent_answer_spot(self):
        base = variant.make_variant(blocked_clip(), dict(knobs.DEFAULTS, space_r=0.0), seed=4)
        spaced = variant.make_variant(blocked_clip(), dict(knobs.DEFAULTS, space_r=3.25), seed=4)
        end_b = (at(base, 2).x[-1], at(base, 2).y[-1])
        end_s = (at(spaced, 2).x[-1], at(spaced, 2).y[-1])
        blocker = (20.3, 0.0)
        self.assertLess(math.hypot(end_b[0] - blocker[0], end_b[1] - blocker[1]), 1.0)
        self.assertGreaterEqual(math.hypot(end_s[0] - blocker[0], end_s[1] - blocker[1]), 2.5 - 1e-6)
        self.assertEqual(at(spaced, 3).x[-1], 20.3)  # the member that stood there was not pushed
        no_cast = variant.make_variant(blocked_clip(casts=()), dict(knobs.DEFAULTS, space_r=6.0), seed=4)
        self.assertAlmostEqual(at(no_cast, 2).x[-1], at(base, 2).x[-1], places=6)  # no answer spot, no spacing
        idle = variant.make_variant(clip(casts=()), dict(knobs.DEFAULTS, space_r=6.0), seed=4)
        self.assertEqual((at(idle, 2).x[100], at(idle, 3).x[100]), (0.0, 0.5))  # no idle spacing at all

    def test_space_spot_native_reorder_rules(self):
        rng = random.Random(1)
        spot, res = variant.space_spot((10.0, 0.0), (0.0, 0.0), [(10.5, 0.0)], 3.0, rng)
        self.assertEqual(res, "rotated")
        a = math.atan2(spot[1], spot[0])
        self.assertTrue(math.radians(30) - 1e-6 <= abs(a) <= math.radians(90) + 1e-6)
        self.assertEqual(variant.space_spot((10.0, 0.0), (0.0, 0.0), [(30.0, 0.0)], 3.0, rng)[1], "kept")
        self.assertEqual(variant.space_radius("tank", 0.5, 3.25), 0.0)
        self.assertAlmostEqual(variant.space_radius("ranged", 0.0, 3.25), 2.5)
        self.assertAlmostEqual(variant.space_radius("melee", 1.0, 3.25), 2.0)

    def test_no_frame_moves_a_member_faster_than_the_recording_allows(self):
        members = [track(2, "tank", stand(-5.0, 0.0, 14), cls=1)]
        for i in range(12):  # a bunch that all answers one cast by running to the same spot
            members.append(track(10 + i, "ranged", run(0.0 + 0.1 * i, 20.0 + 0.15 * i, 4, 14)))
        boss = traces.Track(0, "boss", 0, list(range(15)), [8.0] * 15, [0.0] * 15, [100] * 15)
        c = traces.Clip("p", "c", 14.0, members, boss, [3.0], [])
        self.assertLessEqual(max(max_speed(m) for m in variant.make_variant(c, None).members), 7.01)
        for name, s in (("defaults", knobs.DEFAULTS), ("extreme", EXTREME)):
            for seed in (1, 2, 3):
                f = variant.make_variant(c, s, seed=seed)
                self.assertEqual([m.guid for m in f.members if max_speed(m) > 10.0], [], name)
        # the real kind of clip too: many members, boss casts, standing and walking
        rc = clip(seconds=18)
        self.assertEqual([m.guid for m in variant.make_variant(rc, EXTREME).members if max_speed(m) > 10.0], [])

    def test_owner_is_never_delayed_spaced_or_turned(self):
        c = blocked_clip()
        c.members.append(track(traces.HUMAN_GUID, "ranged", run(0.0, 20.0, 4, 14)))
        raw = variant.make_variant(c, None)
        f = variant.make_variant(c, EXTREME, seed=3)
        self.assertEqual(at(f, 1).x, at(raw, 1).x)
        self.assertEqual(at(f, 1).heading, at(raw, 1).heading)

    def test_facing_h3_rules(self):
        c = clip(40)
        c.members.append(track(5, "melee", stand(1.0, 1.0, 40), cls=4))
        c.members.append(track(6, "healer", stand(-1.0, 1.0, 40), cls=5))
        none = variant.make_variant(c, dict(knobs.DEFAULTS, face_rate=0.0))
        busy = variant.make_variant(c, dict(knobs.DEFAULTS, face_rate=0.5, face_median=40.0), seed=2)
        self.assertEqual(none.metrics["nudges_per_standing_s"], 0.0)
        self.assertGreater(busy.metrics["nudges_per_standing_s"], 0.1)
        self.assertEqual(set(at(busy, 1000).heading), set(at(none, 1000).heading))  # a tank in combat never turns
        for guid in (5, 6):  # never more than 45 degrees off the direction it must face
            base = at(none, guid).heading
            dev = max(abs(variant._wrap(a - b)) for a, b in zip(at(busy, guid).heading, base))
            self.assertLessEqual(math.degrees(dev), variant.FACE_CAP_DEG + 1e-6)

        def off_share(guid):
            base = at(none, guid).heading
            return sum(abs(variant._wrap(a - b)) > 0.05 for a, b in zip(at(busy, guid).heading, base)) / len(base)

        self.assertLess(off_share(6), off_share(5))  # a healer's turn is undone by its next cast, a melee's is not

    def test_draw_delay_is_clamped(self):
        rng = random.Random(0)
        draws = [variant.draw_delay(0.35, variant.URGENT_RATIOS, variant.URGENT_CLAMP, 0.2, rng) for _ in range(500)]
        self.assertTrue(all(0.15 <= d <= 1.0 for d in draws))
        draws = [variant.draw_delay(3.0, variant.NORMAL_RATIOS, variant.NORMAL_CLAMP, 0.0, rng) for _ in range(500)]
        self.assertTrue(all(0.15 <= d <= 4.0 for d in draws))


class Rendering(unittest.TestCase):
    def test_svg_is_well_formed_and_animated(self):
        f = variant.make_variant(clip(), knobs.DEFAULTS)
        svg = render.render_svg(f, render.view_of([f]), highlight={4})
        root = ET.fromstring(svg)
        ns = "{http://www.w3.org/2000/svg}"
        self.assertGreaterEqual(len(root.findall(f".//{ns}animateTransform")), 2 * 4)
        self.assertIn('repeatCount="indefinite"', svg)
        self.assertNotIn("<text", svg)

    def test_view_is_robust_to_one_outlier_and_holds_the_boss(self):
        members = [track(i, "ranged", stand(float(i % 5), float(i // 5), 12)) for i in range(20)]
        members.append(track(99, "ranged", stand(500.0, 500.0, 12)))
        c = traces.Clip("p", "c", 12.0, members, traces.Track(0, "boss", 0, list(range(13)), [30.0] * 13,
                                                              [2.0] * 13, [100] * 13), [], [])
        f = variant.make_variant(c, None)
        x0, y0, side = render.view_of([f])
        self.assertLess(side, 80.0)  # the 500 yd outlier does not stretch it
        self.assertLessEqual(x0, 0.0)
        self.assertGreaterEqual(x0 + side, 30.0)  # the boss at 30 yd is inside


class Traces(unittest.TestCase):
    def make_db(self, path):
        db = sqlite3.connect(path)
        db.executescript("""
CREATE TABLE tg_pull (id TEXT, context TEXT, size INT, members INT, outcome TEXT, start_ms INT, end_ms INT, kind TEXT);
CREATE TABLE tg_member (pull TEXT, guid INT, class INT, role TEXT);
CREATE TABLE tg_track (pull TEXT, who INT, entry INT, data TEXT);
CREATE TABLE tg_death (pull TEXT, at_ms INT, x INT, y INT);""")
        db.execute("INSERT INTO tg_pull VALUES ('p','c',10,2,'killed',0,60000,'his')")
        for g in (1, 2):
            db.execute("INSERT INTO tg_member VALUES ('p',?,8,'ranged')", (g,))
            d = {"at_s": list(range(1, 31)), "xs": [i * 10 * g for i in range(30)], "ys": [0] * 30, "hp": [100] * 30}
            db.execute("INSERT INTO tg_track VALUES ('p',?,0,?)", (g, json.dumps(d)))
        boss = {"at_s": [1, 2], "xs": [0, 0], "ys": [0, 0], "hp": [100, 100], "o": [0, 0],
                "casts": [{"spell": 1, "at_s": 5}]}
        db.execute("INSERT INTO tg_track VALUES ('p',0,99,?)", (json.dumps(boss),))
        db.execute("INSERT INTO tg_death VALUES ('p',12000,100,0)")
        db.commit()
        db.close()

    def test_load_clip_units_window_read_only_and_dropped_guids(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tg.db"
            self.make_db(p)
            db = traces.connect_ro(p)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("INSERT INTO tg_death VALUES ('p',1,1,1)")
            c = traces.load_clip(db, "p", 10, 12)
            owner_free = traces.load_clip(db, "p", 10, 12, drop_guids=frozenset({traces.HUMAN_GUID}))
            db.close()
        m = next(m for m in c.members if m.guid == 2)
        self.assertAlmostEqual(m.x[1] - m.x[0], 2.0)
        self.assertEqual(c.casts, [])
        self.assertAlmostEqual(c.deaths[0][0], 2.0)
        self.assertEqual([m.guid for m in owner_free.members], [2])

    def test_a_pull_without_eligible_windows_raises(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tg.db"
            db = sqlite3.connect(p)
            db.executescript("""
CREATE TABLE tg_pull (id TEXT, context TEXT, size INT, members INT, outcome TEXT, start_ms INT, end_ms INT, kind TEXT);
CREATE TABLE tg_member (pull TEXT, guid INT, class INT, role TEXT);
CREATE TABLE tg_track (pull TEXT, who INT, entry INT, data TEXT);
CREATE TABLE tg_death (pull TEXT, at_ms INT, x INT, y INT);""")
            db.execute("INSERT INTO tg_pull VALUES ('p','c',10,12,'killed',0,60000,'other')")
            for g in range(2, 14):  # twelve stationary members, a boss that never casts
                db.execute("INSERT INTO tg_member VALUES ('p',?,8,'ranged')", (g,))
                d_ = {"at_s": list(range(1, 41)), "xs": [100 * g] * 40, "ys": [0] * 40, "hp": [100] * 40}
                db.execute("INSERT INTO tg_track VALUES ('p',?,0,?)", (g, json.dumps(d_)))
            boss = {"at_s": list(range(1, 41)), "xs": [0] * 40, "ys": [0] * 40, "hp": [100] * 40, "casts": []}
            db.execute("INSERT INTO tg_track VALUES ('p',0,99,?)", (json.dumps(boss),))
            db.commit()
            db.close()
            with self.assertRaises(LookupError):
                pairs.main_clip(p)

    def test_moving_seconds(self):
        self.assertEqual(traces.moving_seconds(list(range(8)), [0, 0, 5, 10, 15, 15, 15, 15], [0] * 8), [(1, 4)])


def visible_dots(svg):
    """Per frame, how many member dots are drawn and inside the 640 px frame, read from the SVG's animations."""
    ns = "{http://www.w3.org/2000/svg}"
    root = ET.fromstring(svg)
    cols = []
    for g in root.iter(f"{ns}g"):
        op = next((a for a in g.findall(f"{ns}animate") if a.get("attributeName") == "opacity"), None)
        tr = next((a for a in g.findall(f"{ns}animateTransform") if a.get("type") == "translate"), None)
        if op is None or tr is None:
            continue
        shown = [float(v) > 0 for v in op.get("values").split(";")]
        pos = [tuple(map(float, v.split(","))) for v in tr.get("values").split(";")]
        cols.append([sh and 0 <= x <= render.SIZE and 0 <= y <= render.SIZE for sh, (x, y) in zip(shown, pos)])
    return [sum(c[k] for c in cols) for k in range(len(cols[0]))]


def member_colours(svg):
    """The fill of every drawn member shape, as a sorted list (dots and tanks' squares)."""
    ns = "{http://www.w3.org/2000/svg}"
    root = ET.fromstring(svg)
    out = []
    for g in root.iter(f"{ns}g"):
        if not any(a.get("attributeName") == "opacity" for a in g.findall(f"{ns}animate")):
            continue
        body = next((e for e in g.iter() if e.tag in (f"{ns}circle", f"{ns}rect") and e.get("fill") not in (None, "none")), None)
        out.append(body.get("fill"))
    return sorted(out)


def synthetic_control_db(path, his_speed, continuous=False, burst_from=None, bot_classes=(8, 9, 5)):
    """One 'his' pull of 60 s: him and three bots of his role (one his class), plus filler members."""
    db = sqlite3.connect(path)
    db.executescript("""
CREATE TABLE tg_pull (id TEXT, context TEXT, size INT, members INT, outcome TEXT, start_ms INT, end_ms INT, kind TEXT);
CREATE TABLE tg_member (pull TEXT, guid INT, class INT, role TEXT);
CREATE TABLE tg_track (pull TEXT, who INT, entry INT, data TEXT);
CREATE TABLE tg_death (pull TEXT, at_ms INT, x INT, y INT);""")
    db.execute("INSERT INTO tg_pull VALUES ('p','c',10,12,'killed',0,60000,'his')")
    burst_from_for = burst_from

    def put(guid, cls, role, speed, jump=False):
        db.execute("INSERT INTO tg_member VALUES ('p',?,?,?)", (guid, cls, role))
        xs, x = [], 0.0
        for t in range(1, 41):
            x += speed * 10 * (1 if continuous or (guid == 1 and burst_from_for and t >= burst_from_for) or (t // 4) % 2 == 0 else 0)  # tenths of a yard: runs 4 s, stands 4 s
            xs.append(int(x) + (5000 if jump and t == 20 else 0))
        d = {"at_s": list(range(1, 41)), "xs": xs, "ys": [0] * 40, "hp": [100] * 40}
        db.execute("INSERT INTO tg_track VALUES ('p',?,0,?)", (guid, json.dumps(d)))

    put(1, 8, "ranged", his_speed)  # him
    for g, cls in zip((2, 3, 4), bot_classes):
        put(g, cls, "ranged", 3.0)
    for g in range(5, 13):
        put(g, 1, "melee", 0.0)
    db.execute("INSERT INTO tg_track VALUES ('p',0,99,?)", (json.dumps({"at_s": [1, 2], "xs": [0, 0], "ys": [0, 0],
                                                                         "hp": [100, 100]}),))
    db.commit()
    db.close()


class Controls(unittest.TestCase):
    def test_clean_window_refuses_aura_speed_jumps_and_gaps(self):
        ok = track(1, "ranged", [(t, 6.0 * t, 0.0) for t in range(25)])
        self.assertGreaterEqual(pairs.clean_window(ok, 0, 18), 15)
        fast = track(1, "ranged", [(t, 21.0 * t, 0.0) for t in range(25)])  # his speed aura
        self.assertIsNone(pairs.clean_window(fast, 0, 18))
        hop = track(1, "ranged", [(t, 6.0 * t + (300.0 if t >= 9 else 0.0), 0.0) for t in range(25)])  # a map jump
        self.assertIsNone(pairs.clean_window(hop, 0, 18))
        gap = track(1, "ranged", [(t, 6.0 * t, 0.0) for t in range(25) if t != 5])
        self.assertIsNone(pairs.clean_window(gap, 0, 18))
        dead = traces.Track(1, "ranged", 8, list(range(25)), [0.0] * 25, [0.0] * 25, [100] * 10 + [0] * 15)
        self.assertIsNone(pairs.clean_window(dead, 0, 18))

    def test_pair_has_no_marker_and_a_key_and_same_others(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tg.db"
            synthetic_control_db(p, 3.0)
            found = pairs.control_pairs(p, n=3, seconds=18)
        self.assertEqual((found.his_pulls, found.clean_pulls, len(found.pairs)), (1, 1, 1))
        pair = found.pairs[0]
        self.assertIn(pair.his_side, ("a", "b"))
        for svg in (pair.svg_a, pair.svg_b):
            ET.fromstring(svg)
            self.assertNotIn("ffd34d", svg)  # no gold ring
            self.assertNotIn("<text", svg)
        self.assertEqual(pair.svg_a.count("<g opacity"), pair.svg_b.count("<g opacity"))
        a, b = visible_dots(pair.svg_a), visible_dots(pair.svg_b)
        self.assertEqual(member_colours(pair.svg_a), member_colours(pair.svg_b))  # same colour multiset: no tell
        self.assertEqual(a, b)  # the same dots on screen in every frame: no presence tell
        self.assertEqual(min(a), max(a))
        self.assertLessEqual(pair.view_side, pairs.MAX_VIEW_YD)
        self.assertNotIn("his", pair.note.lower().replace("this", ""))  # the note is for the key, not the page

    def test_no_same_class_bot_falls_back_and_both_sides_wear_his_colour(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tg.db"
            synthetic_control_db(p, 3.0, bot_classes=(9, 5, 4))  # he is class 8; none of the bots is
            found = pairs.control_pairs(p, n=1, seconds=18)
        self.assertEqual(len(found.pairs), 1)
        pair = found.pairs[0]
        self.assertFalse(pair.key["same_class"])
        self.assertEqual(member_colours(pair.svg_a), member_colours(pair.svg_b))
        self.assertEqual(visible_dots(pair.svg_a), visible_dots(pair.svg_b))

    def test_selection_does_not_look_at_movement(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tg.db"
            synthetic_control_db(p, 3.0, burst_from=24)  # he moves far more after 24 s than in any early window
            found = pairs.control_pairs(p, n=1, seconds=18)
        self.assertEqual(len(found.pairs), 1)
        self.assertEqual(found.pairs[0].key["start_s"], 2)  # the earliest eligible window, not his busiest
        self.assertEqual(set(found.pairs[0].key), {"his_side", "pull", "start_s", "path_length_ratio_his_over_bot",
                                                   "start_gap_yd", "same_class"})

    def test_a_subject_who_would_make_the_view_too_wide_is_skipped_not_cropped(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tg.db"
            synthetic_control_db(p, 7.0, continuous=True)  # 126 yd in 18 s: no view holds him and the raid
            found = pairs.control_pairs(p, n=5, seconds=18)
        self.assertEqual(len(found.pairs), 0)
        self.assertGreater(found.too_wide, 0)

    def test_view_holds_every_included_point(self):
        f = variant.make_variant(clip(), None)
        x0, y0, side = render.view_of([f], include=[(-90.0, 40.0), (70.0, -60.0)])
        self.assertLessEqual(x0, -90.0 - 1)
        self.assertGreaterEqual(x0 + side, 70.0 + 1)
        self.assertLessEqual(y0, -60.0 - 1)
        self.assertGreaterEqual(y0 + side, 40.0 + 1)

    def test_one_boss_jump_does_not_stretch_the_view(self):
        c = clip(20)
        c.boss = traces.Track(0, "boss", 0, list(range(21)), [8.0] * 20 + [400.0], [0.0] * 21, [100] * 21)
        self.assertLess(render.view_of([variant.make_variant(c, None)])[2], 80.0)

    def test_shipped_sample_has_no_presence_tell(self):
        base = Path(os.environ.get("PREFS_SAMPLE_DIR", "F:/azerothcore/dojo-data/prefs/sample"))
        if not (base / "control_a.svg").exists() or not (base / "control_b.svg").exists():
            self.skipTest("no sample rendered here (set PREFS_SAMPLE_DIR)")
        a = visible_dots((base / "control_a.svg").read_text(encoding="utf-8"))
        b = visible_dots((base / "control_b.svg").read_text(encoding="utf-8"))
        self.assertEqual(a, b)
        ca = member_colours((base / "control_a.svg").read_text(encoding="utf-8"))
        cb = member_colours((base / "control_b.svg").read_text(encoding="utf-8"))
        self.assertEqual(ca, cb)

    def test_aura_speed_him_gives_fewer_pairs_honestly(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tg.db"
            synthetic_control_db(p, 21.0)
            found = pairs.control_pairs(p, n=5, seconds=18)
        self.assertEqual((found.his_pulls, found.clean_pulls, len(found.pairs), found.requested), (1, 0, 0, 5))


class Schedule(unittest.TestCase):
    def test_repeat_schedule_is_exact_for_every_seed(self):
        from leeroy_dojo.prefs.study import MIN_REPEAT_GAP, repeat_schedule

        for seed in range(300):
            for target, repeats in ((24, 5), (30, 5), (12, 2), (19, 5)):
                got = repeat_schedule(target, repeats, seed)
                self.assertEqual(len(got), repeats, (seed, target))
                self.assertTrue(all(MIN_REPEAT_GAP + 2 <= g < target for g in got))
                self.assertTrue(all(b - a >= 3 for a, b in zip(got, got[1:])))
        self.assertEqual(len(repeat_schedule(24, 5, 16)), 5)  # the seed that gave four with the greedy rule
        with self.assertRaises(ValueError):
            repeat_schedule(10, 5, 1)


class Readout(unittest.TestCase):
    def trials(self):
        # 0 vs 1 (1 wins), 1 vs 2 (tie), then the repeat of (0,1) as dups 3,4: 3 is a copy of 1 and wins again
        return [{"number": 0, "params": {}, "attrs": {"tag": "main", "vs": []}},
                {"number": 1, "params": {}, "attrs": {"tag": "main", "vs": [0]}},
                {"number": 2, "params": {}, "attrs": {"tag": "main", "vs": [1]}},
                {"number": 3, "params": {}, "attrs": {"tag": "repeat", "vs": [], "orig": 1}},
                {"number": 4, "params": {}, "attrs": {"tag": "repeat", "vs": [3], "orig": 0}}]

    def test_comparisons_and_self_agreement(self):
        trials = self.trials()
        comps = analysis.comparisons(trials, [(1, 0), (3, 4)], {(2, 1)})
        self.assertEqual([c.winner for c in comps], [1, "tie", 3])
        agr = analysis.self_agreement(trials, comps)
        self.assertEqual((agr["repeats"], agr["agree"]), (1, 1))
        flipped = analysis.self_agreement(trials, analysis.comparisons(trials, [(1, 0), (4, 3)], {(2, 1)}))
        self.assertEqual(flipped["agree"], 0)

    def test_a_skip_without_a_recorded_tie_stays_open_and_ties_count(self):
        trials = self.trials()
        self.assertIsNone(analysis.comparisons(trials, [(1, 0)])[1].winner)
        self.assertEqual(analysis.tie_rate([analysis.Comparison(1, 0, "tie", "main"),
                                            analysis.Comparison(2, 1, 2, "main")])["rate"], 0.5)

    def test_control_and_validate_stats_and_binomial(self):
        trials = [{"number": 0, "attrs": {"kind": "his"}}, {"number": 1, "attrs": {"kind": "bot"}},
                  {"number": 2, "attrs": {"kind": "best"}}, {"number": 3, "attrs": {"kind": "default"}}]
        cs = analysis.control_stats(trials, [analysis.Comparison(1, 0, 0, "control"),
                                             analysis.Comparison(1, 0, "tie", "control")])
        self.assertEqual((cs["picked_his"], cs["cant_tell"]), (1, 1))
        vs = analysis.validate_stats(trials, [analysis.Comparison(3, 2, 2, "validate")])
        self.assertEqual((vs["best_won"], vs["planned"]), (1, 10))
        self.assertAlmostEqual(analysis.binom_two_sided(5, 5), 0.0625)
        five = analysis.control_stats(trials, [analysis.Comparison(1, 0, 0, "control")] * 5)
        self.assertTrue(five["descriptive"])
        self.assertAlmostEqual(five["smallest_possible_p"], 0.0625)
        eight = analysis.validate_stats(trials, [analysis.Comparison(3, 2, 2, "validate")] * 8)
        self.assertAlmostEqual(eight["coin_flip_p"], 56 / 1024)  # 8 of 10 by chance: 5.5%

    def test_verdict_rules(self):
        ok = {"rate": 0.8, "repeats": 5}
        v10 = lambda won: {"pairs": 10, "planned": 10, "best_won": won, "rate": won / 10}  # noqa: E731
        self.assertEqual(analysis.verdict({"rate": 0.6, "repeats": 5}, {"rate": 0.1}, v10(9))["verdict"], "kill")
        self.assertEqual(analysis.verdict({"rate": 0.9, "repeats": 5}, {"rate": 0.6}, v10(9))["verdict"], "kill")
        self.assertEqual(analysis.verdict(ok, {"rate": 0.2}, v10(8))["verdict"], "keep")
        self.assertEqual(analysis.verdict(ok, {"rate": 0.2}, v10(7))["verdict"], "neither")
        partial = {"pairs": 4, "planned": 10, "best_won": 4, "rate": 1.0}
        self.assertEqual(analysis.verdict(ok, {"rate": 0.2}, partial)["verdict"], "open")
        few = analysis.verdict({"rate": 0.5, "repeats": 3}, {"rate": 0.9}, v10(9))  # 3 of 5 repeats: no kill yet
        self.assertEqual(few["verdict"], "open")
        self.assertIn("3 of 5", few["why"])
        self.assertEqual(analysis.verdict(ok, {"rate": 0.2}, analysis.validate_stats([], []),
                                          outcome="defaults_confirmed")["verdict"], "defaults_confirmed")


def drive(s, rng, names, skip_one=0.0, steps=250, util=None):
    """A simulated owner: answer every pair on screen, sometimes by skipping one card (can't tell)."""
    for _ in range(steps):
        s.tick()
        for name in names:
            st = s.studies[name]
            act = s._active(st)
            if len(act) == 2:
                if rng.random() < skip_one:
                    s._report_skip(st._study._study_id, act[rng.randrange(2)]._trial_id, st._study._storage)
                else:
                    a, b = sorted(act, key=lambda t: -(util(t) if util else rng.random()))
                    st.report_preference(a, b)


@unittest.skipUnless(HAVE_STUDY, "needs the prefs extra")
class StudySmoke(unittest.TestCase):
    def session(self, root, **kw):
        from leeroy_dojo.prefs.study import Session

        s = Session(root, log=lambda m: None, **kw)
        s.setup()
        s._fixed["controls"] = [("<svg/>", "<svg/>", {"kind": "his"}, {"kind": "bot"})] * 2
        return s

    def test_session_with_skips_repeats_and_a_validation_block(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            root = Path(d)
            pairs.save_clip(clip(18), root / "main_clip.json")
            s = self.session(root, comparisons=12, repeats=2, controls=0)
            rng = random.Random(2)
            drive(s, rng, ("controls", "main"), skip_one=0.2, util=lambda t: t.params.get("k0", 0))
            trials, prefs, ties = s.read(s.studies["main"])
            comps = analysis.comparisons(trials, prefs, ties)
            self.assertEqual(len(comps), 12)
            self.assertEqual([c.tag for c in comps].count("repeat"), 2)
            self.assertTrue(all(c.winner is not None for c in comps))  # none left open by a skip race
            self.assertGreater(len(ties), 0)
            # one skip is one tie: each challenger is in at most one tie, and a tied pair never also has a preference
            self.assertEqual(len({c for c, _o in ties}), len(ties))
            self.assertTrue(all((c, o) not in set(prefs) and (o, c) not in set(prefs) for c, o in ties))
            self.assertTrue(all(t.user_attrs.get("replay") for t in s.studies["main"].get_trials()))
            self.assert_blind(s, root)
            ct, cp, cties = s.read(s.studies["controls"])
            self.assertEqual(len([c for c in analysis.comparisons(ct, cp, cties) if c.tag == "control"]), 2)
            outcome = s.prepare_validation()
            self.assertIn(outcome, ("validating", "defaults_confirmed"))
            if outcome == "validating":
                self.assertEqual(len(s._fixed["validate"]), analysis.VALIDATE_PAIRS)
                frozen = dict(s._st(s.studies["main"], "validated_setting"))
                drive(s, rng, ("validate",), steps=120)
                vt, vp, vties = s.read(s.studies["validate"])
                v = analysis.validate_stats(vt, analysis.comparisons(vt, vp, vties))
                self.assertEqual(v["pairs"], analysis.VALIDATE_PAIRS)
                again = self.session(root, comparisons=12, repeats=2, controls=0)
                again.prepare_validation()
                self.assertEqual(again._st(again.studies["main"], "validated_setting"), frozen)  # frozen once

    def assert_blind(self, s, root):
        """Nothing the dashboard shows (trial parameters and attributes, study attributes, system attributes) says
        kind, tag, pairing, a setting or a knob name."""
        banned = ("kind", "tag", "his", "bot", "best", "default", "repeat", "vs", "orig", "space_r", "urgent_mu",
                  "normal_mu", "offset_sd", "face_rate", "face_median", "ties", "retired", "validated", "pending",
                  "made", "open_first")
        shown = []
        for name, study in s.studies.items():
            self.assertEqual(study.user_attrs, {}, name)  # study-level state lives in the sidecar
            for key in study._study._storage.get_study_system_attrs(study._study._study_id):
                self.assertTrue(key.startswith(("preference:", "study:", "optuna")), key)
                shown.append(key)
            shown.append(json.dumps(study._study._storage.get_study_system_attrs(study._study._study_id)))
            for tr in study.get_trials():
                self.assertEqual(set(tr.user_attrs), {"replay"}, name)
                self.assertTrue(all(k.startswith("k") and k[1:].isdigit() for k in tr.params), name)
                self.assertTrue(all(0.0 <= v <= 1.0 for v in tr.params.values()))
                shown.append(json.dumps([tr.params, tr.user_attrs, tr.system_attrs]))
        labels = json.loads((root / "labels.json").read_text(encoding="utf-8"))
        self.assertTrue(any(v.get("kind") for v in labels.values()))  # the key is in the sidecar
        self.assertTrue(any("repeat_at" in v for v in labels.values()))  # and so is the study-level state
        text = " ".join(shown)
        for word in banned:
            self.assertNotIn(f'"{word}"', text)
            self.assertNotIn(f'{word}:', text.replace("preference:", ""))

    def test_cv_never_trains_on_the_held_out_settings(self):
        from leeroy_dojo.prefs.posterior import cv_accuracy, cv_splits

        # trials 8 and 9 are repeats of 0 and 1: the same settings under new numbers
        prefs = [(0, 1), (2, 3), (4, 5), (6, 7), (1, 2), (3, 4), (5, 6), (8, 9), (0, 7), (2, 5)]
        orig = {8: 0, 9: 1}

        def root(t):
            return orig.get(t, t)

        for folds in (2, 3, 5):
            for train, test in cv_splits(prefs, orig, folds=folds):
                held = {root(t) for pair in test for t in pair}
                for pair in train:
                    self.assertFalse({root(t) for t in pair} & held, (pair, test))  # no shared setting
                # the old rule (train on every comparison outside the held-out ones) would fail the line above
                old_train = [p for p in prefs if p not in test]
                self.assertTrue(any({root(t) for t in p} & held for p in old_train) or not test)
        rng = random.Random(4)
        params = {i: knobs.from_unit([rng.random() for _ in knobs.KNOBS]) for i in range(8)}
        params[8], params[9] = dict(params[0]), dict(params[1])
        out = cv_accuracy(params, prefs, orig, folds=3)
        self.assertIn("note", out)
        self.assertLessEqual(out["held_out"], len(prefs))

    def test_defaults_confirmed_builds_no_pairs(self):
        from leeroy_dojo.prefs import posterior

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            root = Path(d)
            pairs.save_clip(clip(18), root / "main_clip.json")
            s = self.session(root, comparisons=12, repeats=2, controls=0)
            drive(s, random.Random(3), ("main",), steps=120, util=lambda t: 0.0)
            original = posterior.Posterior.best
            posterior.Posterior.best = lambda self, n=4000, seed=1: (dict(knobs.DEFAULTS), 1.0, 1.0)
            try:
                self.assertEqual(s.prepare_validation(), "defaults_confirmed")
            finally:
                posterior.Posterior.best = original
            self.assertNotIn("validate", s.studies)
            self.assertEqual(s._st(s.studies["main"], "validation_outcome"), "defaults_confirmed")


if __name__ == "__main__":
    unittest.main()
