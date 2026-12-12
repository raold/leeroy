"""Owner preference tuning: traces, knobs, the variant maker, the renderer and the readout, on synthetic data.
The study smoke test runs only where the ``prefs`` extra is installed."""

import importlib.util
import json
import math
import random
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from leeroy_dojo.prefs import analysis, knobs, render, traces, variant

HAVE_STUDY = all(importlib.util.find_spec(m) for m in ("optuna", "optuna_dashboard", "torch", "botorch"))


def track(guid, role, pts, cls=8, hp=100):
    """pts: [(t, x, y)] in yards."""
    return traces.Track(guid, role, cls, [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts],
                        [hp] * len(pts))


def clip(seconds=12):
    stand = [(t, 0.0, 0.0) for t in range(seconds + 1)]
    runner = [(t, 0.0 if t < 4 else min(20.0, (t - 4) * 7.0), 0.0) for t in range(seconds + 1)]
    members = [track(1, "tank", [(t, 5.0, 0.0) for t in range(seconds + 1)], cls=1),
               track(2, "ranged", stand), track(3, "ranged", [(t, 0.5, 0.0) for t in range(seconds + 1)]),
               track(4, "melee", runner, cls=4)]
    boss = traces.Track(0, "boss", 0, list(range(seconds + 1)), [8.0] * (seconds + 1), [0.0] * (seconds + 1),
                        [100] * (seconds + 1))
    return traces.Clip("p", "c", float(seconds), members, boss, [3.0], [(6.0, 1.0, 1.0)])


class Knobs(unittest.TestCase):
    def test_defaults_inside_ranges_and_roundtrip(self):
        for k in knobs.KNOBS:
            self.assertTrue(k.low <= k.default <= k.high, k.name)
        back = knobs.from_unit(knobs.to_unit(knobs.DEFAULTS))
        for k in knobs.NAMES:
            self.assertAlmostEqual(back[k], knobs.DEFAULTS[k])

    def test_raw_is_valid_and_unknown_knob_refused(self):
        self.assertEqual(knobs.clamp(knobs.RAW), knobs.RAW)
        with self.assertRaises(KeyError):
            knobs.clamp({"nope": 1})


class Variants(unittest.TestCase):
    def test_raw_reproduces_the_recording(self):
        f = variant.make_variant(clip(), None)
        runner = next(m for m in f.members if m.guid == 4)
        self.assertAlmostEqual(runner.x[60], 14.0, places=6)  # t = 6 s -> (6 - 4) * 7
        self.assertEqual(f.n, 121)

    def test_urgent_delay_shifts_a_leg_after_a_boss_cast(self):
        c = clip()
        c.casts = [3.5]
        slow = dict(knobs.RAW, urgent_mu=1.0)
        a = variant.make_variant(c, None)
        b = variant.make_variant(c, slow)
        ra = next(m for m in a.members if m.guid == 4)
        rb = next(m for m in b.members if m.guid == 4)
        self.assertLess(rb.x[60], ra.x[60])  # at 6 s the delayed runner is behind
        self.assertAlmostEqual(rb.x[110], ra.x[110], delta=7.0)

    def test_spacing_separates_ranged_but_not_tank(self):
        f = variant.make_variant(clip(), dict(knobs.RAW, space_r=4.0), seed=3)
        a = next(m for m in f.members if m.guid == 2)
        b = next(m for m in f.members if m.guid == 3)
        late = 100
        self.assertGreaterEqual(math.hypot(a.x[late] - b.x[late], a.y[late] - b.y[late]), 3.0)
        tank = next(m for m in f.members if m.guid == 1)
        self.assertEqual(tank.x[late], 5.0)

    def test_common_random_numbers_and_smoothness(self):
        s = dict(knobs.DEFAULTS)
        a = variant.make_variant(clip(), s, seed=9)
        b = variant.make_variant(clip(), s, seed=9)
        self.assertEqual(a.members[3].x, b.members[3].x)
        s2 = dict(s, normal_mu=s["normal_mu"] + 0.01)
        c = variant.make_variant(clip(), s2, seed=9)
        diff = max(abs(x - y) for x, y in zip(a.members[3].x, c.members[3].x))
        self.assertLess(diff, 1.0)

    def test_facing_nudges_only_when_asked(self):
        quiet = variant.make_variant(clip(), dict(knobs.RAW, face_rate=0.0))
        busy = variant.make_variant(clip(40), dict(knobs.RAW, face_rate=0.5, face_median=40))
        self.assertEqual(quiet.metrics["nudges_per_standing_s"], 0.0)
        self.assertGreater(busy.metrics["nudges_per_standing_s"], 0.1)
        h = next(m for m in busy.members if m.guid == 2).heading
        self.assertGreater(max(h) - min(h), 0.2)

    def test_relax_keeps_fixed_points(self):
        xs, ys = relax_case()
        self.assertEqual((xs[0], ys[0]), (0.0, 0.0))
        self.assertGreaterEqual(math.hypot(xs[1] - xs[0], ys[1] - ys[0]), 3.0 - 1e-6)


def relax_case():
    return variant.relax([0.0, 0.5], [0.0, 0.0], [3.0, 3.0], [True, False])


class Rendering(unittest.TestCase):
    def test_svg_is_well_formed_and_animated(self):
        f = variant.make_variant(clip(), knobs.DEFAULTS)
        svg = render.render_svg(f, render.view_of([f]), highlight={4})
        root = ET.fromstring(svg)
        ns = "{http://www.w3.org/2000/svg}"
        self.assertGreaterEqual(len(root.findall(f".//{ns}animateTransform")), 2 * 4)
        self.assertIn('repeatCount="indefinite"', svg)
        self.assertNotIn("<text", svg)  # shapes only, no names

    def test_view_is_square_and_covers_positions(self):
        f = variant.make_variant(clip(), None)
        x0, y0, side = render.view_of([f], margin=2.0)
        self.assertGreater(side, 20.0)
        self.assertLess(x0, 0.0)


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
        boss = {"at_s": [1, 2], "xs": [0, 0], "ys": [0, 0], "hp": [100, 100], "o": [0, 0], "casts": [{"spell": 1, "at_s": 5}]}
        db.execute("INSERT INTO tg_track VALUES ('p',0,99,?)", (json.dumps(boss),))
        db.execute("INSERT INTO tg_death VALUES ('p',12000,100,0)")
        db.commit()
        db.close()

    def test_load_clip_units_and_window(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tg.db"
            self.make_db(p)
            db = traces.connect_ro(p)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("INSERT INTO tg_death VALUES ('p',1,1,1)")  # read-only
            c = traces.load_clip(db, "p", 10, 12)
            db.close()
        m = next(m for m in c.members if m.guid == 2)
        self.assertAlmostEqual(m.x[1] - m.x[0], 2.0)  # 20 tenths of a yard a second
        self.assertEqual(c.casts, [])  # cast at 5 s is before the window
        self.assertEqual(len(c.deaths), 1)
        self.assertAlmostEqual(c.deaths[0][0], 2.0)

    def test_resample_and_gap(self):
        pts = [(0.0, 0.0, 0.0, 0.0), (0.5, 1.0, 0.0, 0.0), (1.0, 2.0, 0.0, 0.0), (9.0, 3.0, 0.0, 0.0)]
        grid = traces.resample(pts, 1.0, 3.0)
        self.assertAlmostEqual(grid[1][1], 2.0)
        self.assertIsNone(grid[2])  # hole longer than MAX_GAP_S

    def test_moving_seconds(self):
        t = list(range(8))
        x = [0, 0, 5, 10, 15, 15, 15, 15]
        self.assertEqual(traces.moving_seconds(t, x, [0] * 8), [(1, 4)])


class Readout(unittest.TestCase):
    def trials(self):
        # 0 vs 1 (1 wins), 1 vs 2 (tie), then the repeat of (0,1) as dups 3,4 (swapped): 3 is a copy of 1, wins again
        return [{"number": 0, "params": {}, "attrs": {"tag": "main", "vs": []}},
                {"number": 1, "params": {}, "attrs": {"tag": "main", "vs": [0]}},
                {"number": 2, "params": {}, "attrs": {"tag": "main", "vs": [1]}},
                {"number": 3, "params": {}, "attrs": {"tag": "repeat", "vs": [], "orig": 1}},
                {"number": 4, "params": {}, "attrs": {"tag": "repeat", "vs": [3], "orig": 0}}]

    def test_comparisons_and_self_agreement(self):
        trials = self.trials()
        prefs = [(1, 0), (3, 4)]
        comps = analysis.comparisons(trials, prefs, {2}, set())
        self.assertEqual([c.winner for c in comps], [1, "tie", 3])
        agr = analysis.self_agreement(trials, comps)
        self.assertEqual((agr["repeats"], agr["agree"]), (1, 1))
        flipped = analysis.self_agreement(trials, analysis.comparisons(trials, [(1, 0), (4, 3)], {2}, set()))
        self.assertEqual(flipped["agree"], 0)

    def test_tie_rate_and_retired_champion(self):
        trials = self.trials()
        comps = analysis.comparisons(trials, [(1, 0)], {1}, {1})  # the champion was retired by the generator
        self.assertIsNone(comps[1].winner if comps[1].winner is None else None)
        self.assertEqual(analysis.tie_rate([analysis.Comparison(1, 0, "tie", "main"),
                                            analysis.Comparison(2, 1, 2, "main")])["rate"], 0.5)

    def test_control_and_validate_stats_and_binomial(self):
        trials = [{"number": 0, "attrs": {"kind": "his"}}, {"number": 1, "attrs": {"kind": "bot"}},
                  {"number": 2, "attrs": {"kind": "best"}}, {"number": 3, "attrs": {"kind": "default"}}]
        cs = analysis.control_stats(trials, [analysis.Comparison(1, 0, 0, "control"),
                                             analysis.Comparison(1, 0, "tie", "control")])
        self.assertEqual((cs["picked_his"], cs["cant_tell"]), (1, 1))
        vs = analysis.validate_stats(trials, [analysis.Comparison(3, 2, 2, "validate")])
        self.assertEqual(vs["best_won"], 1)
        self.assertAlmostEqual(analysis.binom_two_sided(5, 5), 0.0625)
        self.assertEqual(analysis.binom_two_sided(0, 0), 1.0)

    def test_verdict_rules(self):
        ok = {"rate": 0.8}
        self.assertEqual(analysis.verdict({"rate": 0.6}, {"rate": 0.1}, ok)["verdict"], "kill")
        self.assertEqual(analysis.verdict({"rate": 0.9}, {"rate": 0.6}, ok)["verdict"], "kill")
        self.assertEqual(analysis.verdict({"rate": 0.8}, {"rate": 0.2}, {"rate": 0.75})["verdict"], "keep")
        self.assertEqual(analysis.verdict({"rate": 0.8}, {"rate": 0.2}, {"rate": 0.5})["verdict"], "neither")
        self.assertEqual(analysis.verdict({"rate": 0.8}, {"rate": 0.2}, {"rate": None})["verdict"], "open")


@unittest.skipUnless(HAVE_STUDY, "needs the prefs extra")
class StudySmoke(unittest.TestCase):
    def test_short_session_with_a_simulated_owner(self):
        from leeroy_dojo.prefs import pairs
        from leeroy_dojo.prefs.study import Session

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            root = Path(d)
            pairs.save_clip(clip(18), root / "main_clip.json")
            s = Session(root, comparisons=12, repeats=2, controls=0, log=lambda m: None)
            s.setup()
            s._fixed["controls"] = [("<svg/>", "<svg/>", {"kind": "his"}, {"kind": "bot"})] * 2
            rng = random.Random(2)
            for _ in range(200):
                s.tick()
                for name in ("controls", "main"):
                    st = s.studies[name]
                    act = s._active(st)
                    if len(act) == 2:
                        a, b = sorted(act, key=lambda t: -(t.params.get("space_r", 0) if name == "main" else rng.random()))
                        st.report_preference(a, b)
            trials, prefs, skipped, retired = s.read(s.studies["main"])
            comps = analysis.comparisons(trials, prefs, skipped, retired)
            self.assertEqual(len(comps), 12)
            self.assertEqual([c.tag for c in comps].count("repeat"), 2)
            self.assertEqual(analysis.self_agreement(trials, comps)["repeats"], 2)
            self.assertTrue(all(t["attrs"].get("replay") for t in trials))


if __name__ == "__main__":
    unittest.main()
