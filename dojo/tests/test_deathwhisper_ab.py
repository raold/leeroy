"""#606's Deathwhisper A/B: the hit readout's parsers, the phase split and its cross-checks, and every judge line at its
edge, on synthetic offline-acceptance receipts (nothing here is from a real run)."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from leeroy_dojo.__main__ import main
from leeroy_dojo.realm import deathwhisper as dw, offline, raids
from leeroy_dojo.realm.layout import LayoutError

DW = 36855
PRE, P1, P2 = 3, 30, 40


def segment(spacing, *, instance=1, p1_responses=2, p2_responses=1, regroup=True, off=True, ons=1,
            regroup_seconds=P1, moves=None, p2_moves=None, p2_cut=0, p2_seconds=P2, per_bot_min=None,
            p2_per_bot_min=None, stopcasts=None, stopped=None):
    """One pull's lines: `on`, its phase-one responses, `regroup`, phase-two responses (a stopped cast each in the
    treatment), `off`."""
    moves1 = 100 if spacing else 0
    moves2 = (100 if spacing else 0) if p2_moves is None else p2_moves
    total = moves1 + moves2 if moves is None else moves
    rate1 = (8.0 if spacing else 0.0) if per_bot_min is None else per_bot_min
    rate2 = (8.0 if spacing else 0.0) if p2_per_bot_min is None else p2_per_bot_min
    response = ("mechanic_response id=icc.deathwhisper.death_and_decay spell=71001 kind=avoid_ground members=1 "
                f"map=631 instance={instance} cancelled=0 inside={{}} stopped={{}}")
    extra = "" if stopcasts is None else f" stopcasts={stopcasts}"
    out = [f"mechanic_spacing on map=631 instance={instance} boss={DW} responders=10 spacing={spacing}{extra}"] * ons
    out += [response.format(1, 0)] * p1_responses
    if regroup:
        out.append(f"mechanic_spacing regroup map=631 instance={instance} seconds={regroup_seconds} moves={moves1} "
                   f"reissues=0 cut=0 members=6 bots=6 per_bot_min={rate1:.1f}")
    out += [response.format(0, spacing if stopped is None else stopped)] * p2_responses
    if off:
        out.append(f"mechanic_spacing off map=631 instance={instance} moves={total} reissues=0 members=6 "
                   f"seconds={regroup_seconds + p2_seconds} cut={p2_cut} bots=6 per_bot_min={rate1:.1f} "
                   f"p2_seconds={p2_seconds} p2_moves={moves2} p2_reissues=0 p2_cut={p2_cut} p2_bots=6 "
                   f"p2_per_bot_min={rate2:.1f}")
    return out


def lines(spacing, **changes):
    """A run's Server.log with one pull: a Marrowgar response before it, a D&D that ended after her death after it."""
    out = ["mechanic_response id=icc.marrowgar.bone_storm spell=69076 kind=spread members=3 map=631 instance=1 "
           "cancelled=0 inside=0 stopped=0"]
    out += segment(spacing, **changes)
    out.append("mechanic_response id=icc.deathwhisper.death_and_decay spell=71001 kind=avoid_ground members=1 "
               "map=631 instance=1 cancelled=0 inside=0 stopped=0")
    return "\n".join(out) + "\n"


def landing(seq, at_ms, health, hits, *, landed=1, bodies=1, cast=True, spell=71001, entry=DW):
    return dict(seq=seq, spell=spell, at_ms=at_ms, caster_entry=entry, caster_health=health, caster_max_health=1000,
                caster_mana=0, cast=cast, applications=bodies, bodies=bodies, landed=landed, hits=hits)


def casts(p1_hits=(4, 4), p2_hits=(6,)):
    """Phase-one casts at full health, phase-two casts at 90%, each landing at its own second."""
    out = [landing(i + 1, (PRE + 2 + 4 * i) * 1000, 1000, h) for i, h in enumerate(p1_hits)]
    out += [landing(len(out) + i + 1, (PRE + P1 + 2 + 4 * i) * 1000, 900, h) for i, h in enumerate(p2_hits)]
    return out


def rows(*, landings=None, deaths=(0, 0), wipes=0, health_split_at=PRE + P1, readout=True, unattributed=0,
         unjoined=0, dropped=0, boss=True, missing=(), death_row=PRE + P1 + 2):
    """One observation a second: before the pull, phase one (barrier up), phase two (from 95%), then her death. Her
    row is absent at the `missing` row indices (nobody who saw her was on the map); phase-two deaths at `death_row`."""
    landings = casts() if landings is None else landings
    out, dead = [], set()
    end = PRE + P1 + P2
    for i in range(end + 3):
        if i == PRE + 2:
            dead |= set(range(1, deaths[0] + 1))
        if i == death_row:
            dead |= set(range(10, 10 - deaths[1], -1))
        if i < PRE:
            state = dict(alive=True, combat=False, health=1000, mana=500)
        elif i < health_split_at:
            state = dict(alive=True, combat=True, health=1000, mana=max(0, 500 - 10 * i))
        elif i < end:
            state = dict(alive=True, combat=True, health=950 - 10 * (i - health_split_at), mana=0)
        else:
            state = dict(alive=False, combat=False, health=0, mana=0)
        row = dict(observed_at=1000.0 + i, token="dojo-x",
                   native=dict(active=i < end + 2, stage="running",
                               event=dict(id="dojo-x", instance_id=1, wipes=wipes)),
                   bodies=[dict(slot=s, alive=s not in dead) for s in range(1, 11)])
        if boss and i not in missing:
            row["boss_health"] = [dict(entry=DW, guid=77, instance=1, max_health=1000, max_mana=500, **state)]
        if readout:
            row["spell_hits"] = dict(format=1, clock_ms=i * 1000, slots=[], casts=[],
                                     landings=[l for l in landings if l["at_ms"] <= i * 1000],
                                     landings_dropped=dropped, unjoined_casts=unjoined, unattributed_ticks=unattributed)
        out.append(row)
    return out


WIPE_P2, GAP = 10, 8


def two_pulls(spacing, *, new_instance=False, hits=((50, 50), (50, 50), (50, 50), (50, 50)), p2_moves=10,
              reset_seen=True, gap=GAP, late_death=None, late_wipe=None, death_at_b=False, straggler=False):
    """A wipe ten seconds into phase two (every member dies, she resets out of combat, the job counts the wipe), then
    a kill on the re-pull: in the same instance, or in a new one after the job's restart (her row absent between;
    without `reset_seen`, also her reset row: the members left before a row saw her out of combat). In the `gap`
    between them (the re-clear to her room): slot 1 dying `late_death` rows after the wipe, a second wipe counted
    `late_wipe` rows after it; slot 2 dying on the re-pull's first row (`death_at_b`); a member left in the old
    instance still seeing her there, out of combat, through the re-pull (`straggler`).
    Returns the Server.log text and the rows."""
    second = 2 if new_instance else 1
    a = PRE
    a_end = a + P1 + WIPE_P2
    b = a_end + 1 + gap
    b_end = b + P1 + P2
    landings, seq = [], 0
    for start, (p1_hits, p2_hits) in ((a, hits[:2]), (b, hits[2:])):
        for i, h in enumerate(p1_hits):
            seq += 1
            landings.append(landing(seq, (start + 2 + 4 * i) * 1000, 1000, h))
        for i, h in enumerate(p2_hits):
            seq += 1
            landings.append(landing(seq, (start + P1 + 2 + 4 * i) * 1000, 900, h))
    out = []
    for i in range(b_end + 3):
        everyone_dead = a_end - 1 <= i <= a_end + 2
        dead = set(range(1, 11)) if everyone_dead else set()
        if late_death is not None and a_end + late_death <= i < b + 3:
            dead.add(1)
        if death_at_b and b <= i < b + 5:
            dead.add(2)
        wipes = (1 if i > a_end else 0) + (1 if late_wipe is not None and i >= a_end + late_wipe else 0)
        if i < a or a_end <= i < b:
            instance = 1 if i <= a_end else second
            state = dict(alive=True, combat=False, health=1000, mana=500)
        elif i < a + P1 or b <= i < b + P1:
            instance = 1 if i < a_end else second
            state = dict(alive=True, combat=True, health=1000, mana=250)
        elif i < a_end or i < b_end:
            start = a if i < a_end else b
            instance = 1 if i < a_end else second
            state = dict(alive=True, combat=True, health=950 - 10 * (i - start - P1), mana=0)
        else:
            instance = second
            state = dict(alive=False, combat=False, health=0, mana=0)
        row = dict(observed_at=1000.0 + i, token="dojo-x",
                   native=dict(active=True, stage="running",
                               event=dict(id="dojo-x", instance_id=instance, wipes=wipes)),
                   bodies=[dict(slot=s, alive=s not in dead) for s in range(1, 11)],
                   spell_hits=dict(format=1, clock_ms=i * 1000, slots=[], casts=[],
                                   landings=[l for l in landings if l["at_ms"] <= i * 1000],
                                   landings_dropped=0, unjoined_casts=0, unattributed_ticks=0))
        if not (new_instance and (a_end < i < b or (not reset_seen and i == a_end))):
            row["boss_health"] = [dict(entry=DW, guid=77 if instance == 1 else 88, instance=instance, max_health=1000,
                                       max_mana=500, **state)]
            if straggler and instance != 1:
                row["boss_health"].insert(0, dict(entry=DW, guid=77, instance=1, max_health=1000, max_mana=500,
                                                  alive=True, combat=False, health=1000, mana=500))
        out.append(row)
    text = "\n".join(segment(spacing, p2_seconds=WIPE_P2, p2_moves=p2_moves)
                     + segment(spacing, instance=second, p2_moves=p2_moves)) + "\n"
    return text, out


class Receipts:
    def __init__(self, root):
        self.root = Path(root)
        self.count = 0

    def run(self, spacing, *, log=None, observations=None, done=True, source="a", checkpoint="c", target=dw.TARGET,
            configs=None, **line_changes):
        self.count += 1
        out = self.root / f"run{self.count:02d}"
        out.mkdir()
        (out / "Server.log").write_text(lines(spacing, **line_changes) if log is None else log, encoding="utf-8")
        observed = rows() if observations is None else observations
        (out / "observations.jsonl").write_text("".join(json.dumps(r) + "\n" for r in observed), encoding="utf-8")
        build = dict(revisions=dict(source=source), **({} if configs is None else dict(configs=configs)))
        report = dict(kind="dojo-offline-acceptance", format=1, target=target, ok=done, reached=done, stopped=True,
                      cleanup=True, out=str(out), token=f"dojo-test{self.count:04d}", source=build if source else None,
                      fixture_checkpoint_sha256=checkpoint)
        (out / "report.json").write_text(json.dumps(report), encoding="utf-8")
        return out

    def pairs(self, n=4, control=None, treatment=None):
        """n alternating pairs (control first in odd pairs); `control`/`treatment` are run() keyword dicts."""
        out = []
        for pair in range(1, n + 1):
            sides = ("control", "treatment") if pair % 2 else ("treatment", "control")
            for side in sides:
                options = dict((control if side == "control" else treatment) or {})
                if "observations" not in options:
                    options["observations"] = rows(**options.pop("rows", {}))
                out.append(self.run(0 if side == "control" else 1, **options))
        return out


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.receipts = Receipts(self.temp.name)


# The control: 50 hits a cast in each phase (half the raid under ten ticks). The treatment: exactly 20% fewer.
CONTROL = dict(rows=dict(landings=casts((50, 50), (50, 50))))


def treated(p1=(40, 40), p2=(40, 40), **changes):
    return dict(rows=dict(landings=casts(p1, p2), **changes.pop("rows", {})), **changes)


class ReadoutTest(unittest.TestCase):
    def test_hit_totals_sum_each_watched_spell_over_the_members(self):
        readout = dict(slots=[dict(slot=1, spell=66528, ticks=0, hits=3), dict(slot=4, spell=66528, ticks=0, hits=2),
                              dict(slot=4, spell=71001, ticks=7, hits=0), dict(slot=11, spell=66528, ticks=0, hits=9)],
                       casts=[dict(spell=66528, casts=2), dict(spell=28794, casts=1)])
        self.assertEqual(dw.hit_totals(readout), {"66528": dict(ticks=0, hits=5, casts=2),
                                                  "71001": dict(ticks=7, hits=0, casts=0),
                                                  "28794": dict(ticks=0, hits=0, casts=1)})

    def test_a_run_reports_its_whole_readout_by_spell(self):
        with tempfile.TemporaryDirectory() as root:
            observed = rows()
            observed[-1]["spell_hits"]["slots"] = [dict(slot=2, spell=71001, ticks=4, hits=0)]
            record = dw.measure_run(Receipts(root).run(1, observations=observed))
        self.assertEqual(record["readout_totals"], {"71001": dict(ticks=4, hits=0, casts=0)})


class LinesTest(Base):
    def test_lines_are_split_in_order_and_a_response_after_off_is_outside_both_phases(self):
        pulls, orphans = dw.spacing_pulls(lines(1))
        self.assertEqual((len(pulls), orphans), (1, 0))
        parsed = pulls[0]
        self.assertEqual(parsed["on"]["spacing"], "1")
        self.assertEqual([len(parsed["responses"][p]) for p in (1, 2)], [2, 1])
        self.assertEqual(sum(int(r["inside"]) for r in parsed["responses"][1]), 2)
        self.assertEqual(sum(int(r["stopped"]) for r in parsed["responses"][2]), 1)
        self.assertEqual(parsed["after_off"], 1)
        self.assertEqual(parsed["off"][0]["p2_per_bot_min"], "8.0")

    def test_each_on_line_opens_its_own_pull(self):
        text, _ = two_pulls(1, new_instance=True)
        pulls, _ = dw.spacing_pulls(text)
        self.assertEqual([p["on"]["instance"] for p in pulls], ["1", "2"])
        self.assertEqual([p["off"][0]["p2_seconds"] for p in pulls], [str(WIPE_P2), str(P2)])

    def test_another_boss_s_spacing_lines_are_not_hers(self):
        other = ["mechanic_spacing on map=631 instance=1 boss=36612 responders=10 spacing=1",
                 "mechanic_spacing regroup map=631 instance=1 seconds=20 moves=5 reissues=0 cut=0 members=6 bots=6 "
                 "per_bot_min=1.0",
                 "mechanic_spacing off map=631 instance=1 moves=9 reissues=0 members=6 seconds=40 cut=0 bots=6 "
                 "per_bot_min=1.0 p2_seconds=20 p2_moves=4 p2_reissues=0 p2_cut=0 p2_bots=6 p2_per_bot_min=1.0"]
        pulls, orphans = dw.spacing_pulls("\n".join(other) + "\n" + lines(1))
        self.assertEqual((len(pulls), orphans), (1, 0))
        self.assertEqual(pulls[0]["on"]["boss"], str(DW))
        record = dw.measure_run(self.receipts.run(1, log="\n".join(other) + "\n" + lines(1)))
        self.assertEqual(record["plumbing"], [])

    def test_another_mechanic_s_response_is_not_a_death_and_decay(self):
        pulls, _ = dw.spacing_pulls(lines(0, p1_responses=0, p2_responses=0))
        self.assertEqual([len(pulls[0]["responses"][p]) for p in (1, 2)], [0, 0])


class SplitTest(Base):
    def test_a_clean_run_splits_its_casts_hits_and_deaths_at_the_regroup(self):
        out = self.receipts.run(1, observations=rows(landings=casts((3, 5), (7, 1)), deaths=(1, 2)))
        record = dw.measure_run(out)
        self.assertEqual(record["plumbing"], [])
        self.assertEqual(record["arm"], 1)
        one, two = record["phases"]["1"], record["phases"]["2"]
        self.assertEqual((one["casts"], one["hits"], one["deaths"]), (2, 8, 1))
        self.assertEqual((two["casts"], two["hits"], two["deaths"]), (2, 8, 2))
        self.assertEqual((one["responses"], two["responses"]), (2, 1))
        self.assertEqual(len(record["pulls"]), 1)
        self.assertEqual(record["pulls"][0]["health_seconds"], P1)
        self.assertEqual(record["pulls"][0]["line_seconds"], P1)
        self.assertEqual(record["pulls"][0]["outcome"], "killed")
        self.assertEqual(record["phases"]["1"]["wipes"] + record["phases"]["2"]["wipes"], 0)
        self.assertTrue(record["done"])

    def test_the_leader_missing_mid_phase_two_keeps_the_pull_and_the_deaths_after_it(self):
        gone = {PRE + P1 + 5, PRE + P1 + 6, PRE + P1 + 7}  # 3 of 40 phase-two rows
        record = dw.measure_run(self.receipts.run(1, observations=rows(deaths=(0, 2), missing=gone,
                                                                        death_row=PRE + P1 + 10)))
        self.assertEqual(record["plumbing"], [])
        self.assertEqual(len(record["pulls"]), 1)
        self.assertEqual(record["phases"]["2"]["deaths"], 2)

    def test_her_row_missing_over_10_percent_of_a_phase_is_a_plumbing_line(self):
        for count, plumbed in ((4, False), (5, True)):  # of 40 phase-two rows
            with self.subTest(count=count):
                gone = set(range(PRE + P1 + 5, PRE + P1 + 5 + count))
                record = dw.measure_run(self.receipts.run(1, observations=rows(missing=gone)))
                self.assertEqual(any("missing" in p and "phase two" in p for p in record["plumbing"]), plumbed,
                                 record["plumbing"])

    def test_a_pull_left_without_her_reset_closes_when_she_appears_in_the_new_instance(self):
        text, observed = two_pulls(1, new_instance=True, reset_seen=False)
        record = dw.measure_run(self.receipts.run(1, log=text, observations=observed))
        self.assertEqual(record["plumbing"], [])  # the gap after the wipe is not her row missing mid-fight
        self.assertEqual([p["outcome"] for p in record["pulls"]], ["wipe", "killed"])
        self.assertEqual((record["phases"]["1"]["wipes"], record["phases"]["2"]["wipes"]), (0, 1))
        self.assertEqual(record["phases"]["2"]["deaths"], 10)

    def test_a_death_and_a_wipe_in_the_gap_after_a_pull_are_not_hers(self):
        # The re-clear to her room takes 80 s; a member dies and the raid wipes again 70 s and 75 s after her last
        # row, past the wipe's grace; and a member dies on the row that opens the re-pull.
        text, observed = two_pulls(1, new_instance=True, reset_seen=False, gap=80, late_death=70, late_wipe=75,
                                   death_at_b=True)
        record = dw.measure_run(self.receipts.run(1, log=text, observations=observed))
        self.assertEqual(record["plumbing"], [])
        one, two = record["phases"]["1"], record["phases"]["2"]
        self.assertEqual((one["deaths"], two["deaths"]), (1, 10))  # the re-pull's first row is its own phase one
        self.assertEqual((one["wipes"], two["wipes"]), (0, 1))
        self.assertEqual(record["wipes_elsewhere"], 1)
        self.assertEqual(record["deaths_elsewhere"], 1)

    def test_deaths_in_a_gap_before_her_end_row_are_not_hers(self):
        # Nobody sees her for the last 5 rows before the row that shows her dead; two members die in that gap.
        gone = set(range(PRE + P1 + P2 - 5, PRE + P1 + P2))
        record = dw.measure_run(self.receipts.run(1, observations=rows(deaths=(0, 2), missing=gone,
                                                                        death_row=PRE + P1 + P2 - 2)))
        self.assertEqual(record["plumbing"], [])  # a gap that runs into the end is not her row missing mid-fight
        self.assertEqual(record["phases"]["2"]["deaths"], 0)
        self.assertEqual(record["deaths_elsewhere"], 2)

    def test_a_pull_closed_at_once_keeps_its_closing_row_out(self):
        def row(i, instance, health, *, alive=True, combat=True, dead=()):
            return dict(observed_at=1000.0 + i, bodies=[dict(slot=s, alive=s not in dead) for s in range(1, 11)],
                        boss_health=[dict(entry=DW, guid=77, instance=instance, health=health, max_health=1000,
                                          alive=alive, combat=combat, mana=0, max_mana=500)])
        # Her last engaged row in instance 1, then at once her row in instance 2 engaged (the old one gone), on which
        # slot 3 dies: that row is the re-pull's.
        observed = [row(0, 1, 1000), row(1, 1, 900), row(2, 2, 1000, dead=(3,)),
                    row(3, 2, 0, alive=False, combat=False, dead=(3,))]
        pulls = dw.health_pulls(observed, {1, 2})
        self.assertEqual([(p["on"], p["last"], p["closed"], p["stop"]) for p in pulls], [(0, 1, 2, 1), (2, 2, None, 3)])
        self.assertEqual(dw._deaths(observed, pulls), {"1": 1, "2": 0, "elsewhere": 0})

    def test_a_straggler_in_the_old_instance_does_not_close_the_current_pull(self):
        text, observed = two_pulls(1, new_instance=True, straggler=True)
        record = dw.measure_run(self.receipts.run(1, log=text, observations=observed))
        self.assertEqual(record["plumbing"], [])
        self.assertEqual([p["outcome"] for p in record["pulls"]], ["wipe", "killed"])
        self.assertEqual([p["instance"] for p in record["pulls"]], [1, 2])

    def test_a_wipe_in_phase_two_then_a_kill_on_the_re_pull(self):
        for new_instance in (False, True):
            with self.subTest(new_instance=new_instance):
                text, observed = two_pulls(1, new_instance=new_instance)
                record = dw.measure_run(self.receipts.run(1, log=text, observations=observed))
                self.assertEqual(record["plumbing"], [])
                self.assertEqual([p["outcome"] for p in record["pulls"]], ["wipe", "killed"])
                one, two = record["phases"]["1"], record["phases"]["2"]
                # The re-pull's full-health casts are its own phase one.
                self.assertEqual((one["casts"], one["hits"], two["casts"], two["hits"]), (4, 200, 4, 200))
                self.assertEqual((one["wipes"], two["wipes"]), (0, 1))
                self.assertEqual((one["deaths"], two["deaths"]), (0, 10))
                self.assertEqual(record["churn"]["kill_p2_seconds"], P2)
                self.assertEqual(record["churn"]["p2_seconds"], WIPE_P2 + P2)
                self.assertAlmostEqual(record["churn"]["p2_per_bot_min"], 20 / (6 * (WIPE_P2 + P2) / 60))

    def test_a_cast_is_phase_two_at_95_percent_and_phase_one_just_above(self):
        at = (PRE + P1 - 1) * 1000  # in the bracket: between the last full row and the first one at 95%
        ours = [landing(1, at, 951, 3), landing(2, at, 950, 5)]
        record = dw.measure_run(self.receipts.run(1, observations=rows(landings=ours)))
        self.assertEqual(record["plumbing"], [])
        self.assertEqual((record["phases"]["1"]["hits"], record["phases"]["2"]["hits"]), (3, 5))

    def test_the_regroup_line_within_the_tolerance_of_the_health_row_agrees(self):
        record = dw.measure_run(self.receipts.run(1, regroup_seconds=P1 + dw.SPLIT_TOLERANCE_S))
        self.assertEqual(record["plumbing"], [])

    def test_the_regroup_line_beyond_the_tolerance_is_a_plumbing_line(self):
        record = dw.measure_run(self.receipts.run(1, regroup_seconds=P1 + dw.SPLIT_TOLERANCE_S + 1))
        self.assertTrue(any("disagree" in p for p in record["plumbing"]), record["plumbing"])

    def test_a_regroup_line_the_health_row_never_reached_is_a_plumbing_line(self):
        out = self.receipts.run(1, observations=rows(health_split_at=PRE + P1 + P2))
        self.assertTrue(any("never fell to 95%" in p for p in dw.measure_run(out)["plumbing"]))

    def test_a_health_row_at_95_percent_without_a_regroup_line_is_a_plumbing_line(self):
        out = self.receipts.run(1, regroup=False)
        self.assertTrue(any("no mechanic_spacing regroup" in p for p in dw.measure_run(out)["plumbing"]))

    def test_a_cast_the_readout_and_the_health_row_place_apart_is_a_plumbing_line(self):
        # Tagged phase one (full health) but cast well after the health row fell to 95%.
        ours = casts((4,), (5,)) + [landing(9, (PRE + P1 + 10) * 1000, 1000, 2)]
        record = dw.measure_run(self.receipts.run(1, observations=rows(landings=ours)))
        self.assertTrue(any("health row" in p and "cast 9" in p for p in record["plumbing"]), record["plumbing"])

    def test_a_run_without_her_health_row_or_the_readout_is_a_build_before_the_readout(self):
        for changes, words in ((dict(boss=False), "no Lady Deathwhisper health row"),
                               (dict(readout=False), "no spell hit readout")):
            with self.subTest(words=words):
                record = dw.measure_run(self.receipts.run(1, observations=rows(**changes)))
                self.assertTrue(any(words in p for p in record["plumbing"]), record["plumbing"])

    def test_readout_losses_are_plumbing(self):
        for changes, words in ((dict(unattributed=1), "could not be placed"),
                               (dict(unjoined=1), "could not tell apart"), (dict(dropped=2), "dropped")):
            with self.subTest(words=words):
                record = dw.measure_run(self.receipts.run(1, observations=rows(**changes)))
                self.assertTrue(any(words in p for p in record["plumbing"]), record["plumbing"])
        nobody = casts() + [dict(landing(9, (PRE + 3) * 1000, 0, 1), caster_max_health=0)]
        record = dw.measure_run(self.receipts.run(1, observations=rows(landings=nobody)))
        self.assertTrue(any("malformed" in p for p in record["plumbing"]), record["plumbing"])
        unseen = casts() + [landing(9, (PRE + 3) * 1000, 1000, 1, cast=False)]
        record = dw.measure_run(self.receipts.run(1, observations=rows(landings=unseen)))
        self.assertTrue(any("never seen" in p for p in record["plumbing"]), record["plumbing"])

    def test_another_spell_or_caster_is_not_her_death_and_decay(self):
        ours = casts((4,), (6,)) + [landing(8, (PRE + 3) * 1000, 1000, 9, spell=28794),
                                    landing(9, (PRE + 4) * 1000, 1000, 9, entry=12345)]
        record = dw.measure_run(self.receipts.run(1, observations=rows(landings=ours)))
        self.assertEqual(record["plumbing"], [])
        self.assertEqual((record["phases"]["1"]["casts"], record["phases"]["1"]["hits"]), (1, 4))

    def test_the_arm_matches_stop_casts(self):
        cases = ((0, dict(stopped=1), "the control stopped 1 cast"),
                 (1, dict(stopcasts=0), "stopcasts=0, not its spacing=1"))
        for spacing, changes, words in cases:
            with self.subTest(words=words):
                record = dw.measure_run(self.receipts.run(spacing, **changes))
                self.assertTrue(any(words in p for p in record["plumbing"]), record["plumbing"])
        self.assertEqual(dw.measure_run(self.receipts.run(1, stopcasts=1))["plumbing"], [])

    def test_a_receipt_naming_no_build_or_checkpoint_is_plumbing(self):
        for changes, words in ((dict(source=None), "names no build"), (dict(checkpoint=None), "no fixture checkpoint")):
            with self.subTest(words=words):
                record = dw.measure_run(self.receipts.run(1, **changes))
                self.assertTrue(any(words in p for p in record["plumbing"]), record["plumbing"])

    def test_the_gate_s_own_plumbing_lines(self):
        cases = ((0, dict(ons=2), None, "2 mechanic_spacing on lines"),
                 (1, dict(), "control", "spacing=1, not the control's 0"),
                 (0, dict(moves=5), None, "the control logged moves=5"),
                 (1, dict(moves=0, p2_moves=0), None, "the treatment logged moves=0"),
                 (0, dict(off=False), None, "no mechanic_spacing off"))
        for spacing, changes, side, words in cases:
            with self.subTest(words=words):
                record = dw.measure_run(self.receipts.run(spacing, **changes), side=side)
                self.assertTrue(any(words in p for p in record["plumbing"]), record["plumbing"])


class JudgeTest(Base):
    def judge(self, control=CONTROL, treatment=None, n=4):
        return dw.judge(self.receipts.pairs(n, control=control, treatment=treatment or treated()))

    def test_exactly_20_percent_fewer_hits_in_both_phases_keeps(self):
        report = self.judge()
        self.assertEqual(report["decision"], "keep", report["problems"] + report["notes"])
        cut = report["measured"]["cut_percent"]
        self.assertAlmostEqual(cut["1"], 20.0)
        self.assertAlmostEqual(cut["2"], 20.0)

    def test_a_cut_just_short_of_20_percent_in_one_phase_holds(self):
        report = self.judge(treatment=treated(p2=(41, 40)))
        self.assertEqual(report["decision"], "hold")
        self.assertTrue(any("phase two" in m for m in report["misses"]), report["misses"])

    def test_more_hits_in_the_treatment_in_either_phase_kills(self):
        report = self.judge(treatment=treated(p1=(30, 30), p2=(51, 50)))
        self.assertEqual(report["decision"], "kill")
        self.assertTrue(any("sign" in k and "phase two" in k for k in report["kill_reasons"]))

    def test_equal_hits_are_no_sign_disagreement_but_no_cut_either(self):
        report = self.judge(treatment=treated(p1=(50, 50), p2=(50, 50)))
        self.assertEqual(report["decision"], "hold")
        self.assertEqual(report["kill_reasons"], [])

    def test_a_rise_in_deaths_in_a_phase_kills_and_an_equal_count_does_not(self):
        control = dict(rows=dict(landings=casts((50, 50), (50, 50)), deaths=(0, 1)))
        same = self.judge(control=control, treatment=treated(rows=dict(deaths=(0, 1))))
        self.assertEqual(same["decision"], "keep", same["problems"])
        self.receipts = Receipts(Path(self.temp.name) / "more")
        self.receipts.root.mkdir()
        more = self.judge(control=control, treatment=treated(rows=dict(deaths=(1, 1))))
        self.assertEqual(more["decision"], "kill")
        self.assertTrue(any("deaths" in k and "phase one" in k for k in more["kill_reasons"]))

    def test_a_deathwhisper_wipe_kills_in_the_phase_it_happened(self):
        text, observed = two_pulls(1)
        report = self.judge(treatment=dict(log=text, observations=observed))
        self.assertEqual(report["decision"], "kill", report["problems"])
        self.assertTrue(any("wipes rose in phase two" in k for k in report["kill_reasons"]), report["kill_reasons"])
        self.assertFalse(any("phase one" in k and "wipes" in k for k in report["kill_reasons"]))

    def test_more_wipes_elsewhere_in_the_treatment_kill(self):
        report = self.judge(treatment=treated(rows=dict(wipes=1)))
        self.assertEqual(report["decision"], "kill", report["problems"])
        self.assertTrue(any("wipes elsewhere" in k for k in report["kill_reasons"]), report["kill_reasons"])
        self.receipts = Receipts(Path(self.temp.name) / "even")
        self.receipts.root.mkdir()
        even = self.judge(control=dict(CONTROL, rows=dict(CONTROL["rows"], wipes=1)),
                          treatment=treated(rows=dict(wipes=1)))
        self.assertEqual(even["decision"], "keep", even["problems"])

    def test_deaths_elsewhere_are_reported_not_judged(self):
        text, observed = two_pulls(1, new_instance=True, reset_seen=False, gap=80, late_death=70)
        record = dw.measure_run(self.receipts.run(1, log=text, observations=observed))
        self.assertEqual(record["deaths_elsewhere"], 1)
        self.assertTrue(any("deaths elsewhere" in n for n in record["notes"]), record["notes"])

    def test_a_phase_two_kill_time_15_percent_longer_is_kept_and_more_kills(self):
        for p2, decision in ((46, "keep"), (47, "kill")):  # control median 40 s: 46 is +15%, 47 +17.5%
            with self.subTest(p2=p2):
                self.receipts = Receipts(Path(self.temp.name) / f"t{p2}")
                self.receipts.root.mkdir()
                report = self.judge(treatment=treated(p2_seconds=p2))
                self.assertEqual(report["decision"], decision, report["problems"])

    def test_the_churn_lines_at_their_edges(self):
        cases = ((10.0, 0, "keep"), (10.1, 0, "hold"), (20.0, 0, "hold"), (20.1, 0, "kill"),
                 (5.0, 101, "hold"), (5.0, 100, "keep"))  # p2_cut against half of p2_moves (200)
        for rate, cut, decision in cases:
            with self.subTest(rate=rate, cut=cut):
                self.receipts = Receipts(Path(self.temp.name) / f"c{rate}-{cut}")
                self.receipts.root.mkdir()
                report = self.judge(treatment=treated(p2_per_bot_min=rate, p2_moves=200,
                                                      p2_cut=cut))
                self.assertEqual(report["decision"], decision, report["problems"] + report["notes"])

    def test_a_phase_two_under_20_seconds_is_skipped_by_the_churn_lines_with_a_note(self):
        control = dict(rows=dict(landings=casts((50, 50), (50, 50))), p2_seconds=19)
        report = self.judge(control=control,
                            treatment=treated(p2_seconds=19, p2_per_bot_min=30.0))
        self.assertNotIn("kill", report["decision"])
        self.assertTrue(any("under 20 s" in n for n in report["notes"]), report["notes"])
        self.receipts = Receipts(Path(self.temp.name) / "twenty")
        self.receipts.root.mkdir()
        at_floor = self.judge(control=dict(control, p2_seconds=20),
                              treatment=treated(p2_seconds=20, p2_per_bot_min=30.0))
        self.assertEqual(at_floor["decision"], "kill")

    def test_churn_is_unread_when_every_treatment_phase_two_is_under_20_seconds(self):
        report = self.judge(treatment=treated(p2_seconds=19, p2_per_bot_min=5.0))
        self.assertEqual(report["decision"], "hold")
        self.assertTrue(any("churn is unread" in m for m in report["misses"]), report["misses"])

    def test_fewer_than_4_complete_pairs_is_not_exercised_and_sets_its_lines_aside(self):
        report = self.judge(treatment=treated(p1=(90, 90), p2=(90, 90)), n=3)
        self.assertEqual(report["decision"], "not_exercised")
        self.assertEqual(report["kill_reasons"], [])
        self.assertTrue(any("set aside" in n for n in report["notes"]), report["notes"])

    def test_a_run_with_plumbing_leaves_its_pair_incomplete(self):
        paths = self.receipts.pairs(4, control=CONTROL, treatment=treated())
        (paths[3] / "Server.log").write_text(lines(0, ons=2), encoding="utf-8")
        report = dw.judge(paths)
        self.assertEqual(report["decision"], "not_exercised")
        self.assertEqual(report["measured"]["complete_pairs"], 3)
        self.assertTrue(any(p.startswith("pair 2 control") for p in report["plumbing_problems"]))

    def test_pairs_must_alternate_and_hold_one_run_of_each_arm(self):
        paths = self.receipts.pairs(4, control=CONTROL, treatment=treated())
        swapped = paths[:2] + [paths[3], paths[2]] + paths[4:]
        report = dw.judge(swapped)
        self.assertTrue(any("pair 2" in p and "alternate" in p for p in report["plumbing_problems"]))
        same = dw.judge([paths[0], paths[0]] + paths[2:])
        self.assertTrue(any("pair 1" in p and "one control and one treatment" in p for p in same["plumbing_problems"]))

    def test_a_malformed_pair_does_not_set_the_order_the_next_pair_alternates_from(self):
        paths = self.receipts.pairs(4, control=CONTROL, treatment=treated())
        unknown = self.receipts.run(1, log="no spacing lines\n")
        # Pair 1 control first; pair 2 malformed (two treatments, or a treatment and a run of no arm), led by a
        # treatment; pair 3 treatment first is still the alternation from pair 1.
        for second in (paths[1], unknown):
            with self.subTest(second=second.name):
                report = dw.judge(paths[:2] + [paths[2], second] + [paths[5], paths[4], paths[7], paths[6]])
                self.assertTrue(any(p.startswith("pair 2 is not") for p in report["plumbing_problems"]))
                self.assertFalse(any("alternate" in p for p in report["plumbing_problems"]),
                                 report["plumbing_problems"])

    def test_receipts_of_different_builds_are_invalid(self):
        paths = self.receipts.pairs(4, control=CONTROL, treatment=treated())
        report_path = paths[5] / "report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        report["source"] = dict(revisions=dict(source="b"))
        report_path.write_text(json.dumps(report), encoding="utf-8")
        self.assertEqual(dw.judge(paths)["decision"], "invalid")

    def configs(self, paths, change=None):
        """Give the receipts the provenance's per-file fingerprints: one mod_leeroy.conf per arm (its two switches),
        the rest shared; `change(i, configs)` alters receipt i's."""
        arms = ["control", "treatment", "treatment", "control"] * 2
        for i, path in enumerate(paths):
            report = json.loads((path / "report.json").read_text(encoding="utf-8"))
            configs = {"worldserver.conf": "w", "modules/playerbots.conf": "p", "modules/mod_dojo.conf": "d",
                       "modules/mod_leeroy.conf": f"leeroy-{arms[i]}"}
            if change:
                change(i, configs)
            report["source"].update(worldserver_sha256="ws", configs=configs)
            (path / "report.json").write_text(json.dumps(report), encoding="utf-8")
        return paths

    def test_receipts_differing_only_in_the_arms_conf_are_one_build(self):
        report = dw.judge(self.configs(self.receipts.pairs(4, control=CONTROL, treatment=treated())))
        self.assertEqual(report["decision"], "keep", report["problems"])
        self.assertTrue(any("within each arm" in n for n in report["notes"]), report["notes"])

    def test_a_staged_config_differing_outside_the_ab_switches_is_plumbing(self):
        def playerbots(i, configs):
            if i == 5:
                configs["modules/playerbots.conf"] = "p-other"

        def leeroy(i, configs):
            if i == 3:  # a control whose mod_leeroy.conf is not the other controls'
                configs["modules/mod_leeroy.conf"] = "leeroy-control-other"
        for change, words in ((playerbots, "same candidate build"), (leeroy, "mod_leeroy.conf")):
            with self.subTest(words=words):
                self.receipts = Receipts(Path(self.temp.name) / words.replace(" ", "-"))
                self.receipts.root.mkdir()
                paths = self.configs(self.receipts.pairs(4, control=CONTROL, treatment=treated()), change)
                report = dw.judge(paths)
                self.assertEqual(report["decision"], "invalid")
                self.assertTrue(any(words in p for p in report["plumbing_problems"]), report["plumbing_problems"])

    def test_a_reused_receipt_is_plumbing_before_pairs_count(self):
        control, treatment = self.receipts.pairs(1, control=CONTROL, treatment=treated())
        # The same two runs, four times over, alternating: one pair was run, not four.
        report = dw.judge([control, treatment, treatment, control] * 2)
        self.assertEqual(report["decision"], "not_exercised")
        self.assertEqual(report["measured"]["complete_pairs"], 1)
        self.assertTrue(any("pair 2" in p and "the same run as receipt 2" in p for p in report["plumbing_problems"]),
                        report["plumbing_problems"])
        # A copy of a receipt elsewhere is the same run (its run token).
        copy = self.receipts.root / "copy-of-control"
        shutil.copytree(control, copy)
        report = dw.judge([control, treatment, treatment, copy])
        self.assertTrue(any("the same run as receipt 1 (its run token)" in p for p in report["plumbing_problems"]),
                        report["plumbing_problems"])
        # Another path to the same folder is the same run, even for a receipt that names no run token.
        for path in (control, treatment):
            saved = json.loads((path / "report.json").read_text(encoding="utf-8"))
            saved.pop("token")
            (path / "report.json").write_text(json.dumps(saved), encoding="utf-8")
        report = dw.judge([control, treatment, treatment, control / ".." / control.name])
        self.assertTrue(any("the same run as receipt 1 (its folder)" in p for p in report["plumbing_problems"]),
                        report["plumbing_problems"])

    def test_a_treatment_run_with_unreadable_churn_holds_and_names_it(self):
        paths = self.receipts.pairs(4, control=CONTROL, treatment=treated())
        log = paths[1] / "Server.log"
        text = log.read_text(encoding="utf-8")
        log.write_text(text.replace(" p2_per_bot_min=8.0", ""), encoding="utf-8")
        report = dw.judge(paths)
        self.assertEqual(report["decision"], "hold", report["problems"])
        self.assertTrue(any(m.startswith("pair 1 treatment") and "churn" in m for m in report["misses"]),
                        report["misses"])

    def test_another_target_s_receipt_is_plumbing(self):
        out = self.receipts.run(0, target="toc-full")
        self.assertTrue(any("icc-deathwhisper" in p for p in dw.measure_run(out)["plumbing"]))

    def test_the_summary_line_names_the_decision_and_both_phases(self):
        line = dw.summary_line(self.judge())
        self.assertIn("keep", line)
        self.assertIn("phase one", line)
        self.assertIn("phase two", line)


class CliTest(Base):
    def call(self, *args):
        self.data = Path(self.temp.name) / "data"
        with (patch("leeroy_dojo.realm.cli.load", return_value=SimpleNamespace(data=self.data)),
              redirect_stdout(io.StringIO()) as printed):
            code = main(["realm", "--layout", "layout.json", "deathwhisper-ab", *args])
        return code, printed.getvalue()

    def test_receipts_are_judged_and_only_a_keep_exits_0(self):
        code, printed = self.call("--receipts", *map(str, self.receipts.pairs(4, control=CONTROL, treatment=treated())))
        self.assertEqual(code, 0)
        self.assertIn("Deathwhisper A/B (#606): keep", printed)
        saved = list((self.data / "runs").glob("*-deathwhisper-ab-receipts-*/report.json"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(json.loads(saved[0].read_text(encoding="utf-8"))["decision"], "keep")
        self.assertIn(str(saved[0].parent), printed)
        code, printed = self.call("--receipts", *map(str, self.receipts.pairs(4, control=CONTROL,
                                                                             treatment=treated(p2=(41, 40)))))
        self.assertEqual(code, 1)
        self.assertIn("miss: phase two", printed)

    def test_pairs_run_through_the_wrapper(self):
        with patch.object(dw, "run", return_value=dict(decision="not_exercised", ok=False, problems=[], notes=["n"],
                                                       measured={})) as ran:
            code, printed = self.call("--pairs", "4")
        self.assertEqual(code, 1)
        self.assertEqual(ran.call_args.kwargs, dict(pairs=4))
        self.assertIn("note: n", printed)


class PresenceTest(unittest.TestCase):
    def test_the_live_realm_s_server_info_is_read_through_its_own_script(self):
        layout = SimpleNamespace(production=dict(install_root="F:/live"))
        cases = (("AzerothCore rev. x\nConnected players: 0 (peak: 0).\n", 0), ("Connected players: 2 (peak: 3).", 2),
                 ("soap refused", None), ("", None))
        for stdout, want in cases:
            with self.subTest(stdout=stdout), patch.object(dw.subprocess, "run") as ran:
                ran.return_value = SimpleNamespace(stdout=stdout, returncode=0)
                self.assertEqual(dw.connected_players(layout), want)
                command = ran.call_args.args[0]
                self.assertEqual(command[1:], [str(Path("F:/live") / "scripts" / "ac-soap.py"), "server info"])
        for error in (OSError("no python"), dw.subprocess.TimeoutExpired("ac-soap.py", 60)):
            with self.subTest(error=type(error).__name__), patch.object(dw.subprocess, "run", side_effect=error):
                self.assertIsNone(dw.connected_players(layout))


class RunTest(unittest.TestCase):
    PRIOR = "Leeroy.Enable = 0\nLeeroy.Mechanics.Spacing = 1\nLeeroy.Mechanics.StopCasts = 1\n"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / "configs/modules").mkdir(parents=True)
        (root / "data").mkdir()
        self.conf = root / "configs/modules/mod_leeroy.conf"
        self.conf.write_text(self.PRIOR, encoding="utf-8")
        self.layout = SimpleNamespace(configs=root / "configs", data=root / "data",
                                      production=dict(install_root=str(root / "live")))
        self.receipts = Receipts(root)
        self.running = False
        self.seen = []
        self.after_child = None
        # The live realm's presence guard: 0 players unless a test queues other answers (None: no answer).
        self.players, self.asked, self.slept, self.clock = [], 0, [], [0.0]

        def players(layout):
            self.asked += 1
            return self.players.pop(0) if self.players else 0

        def sleep(seconds):
            self.slept.append(seconds)
            self.clock[0] += seconds
        patch.object(dw, "connected_players", side_effect=players).start()
        patch.object(dw, "_sleep", side_effect=sleep).start()
        patch.object(dw, "_now", side_effect=lambda: self.clock[0]).start()
        patch.object(dw.world, "running", side_effect=lambda _: self.running).start()
        patch.object(dw.world, "preflight", return_value={}).start()
        patch.object(dw.offline, "run", side_effect=self.child).start()
        self.addCleanup(patch.stopall)

    def child(self, layout, *, target, log=print):
        values = offline.read_conf(self.conf)
        self.seen.append((target, values["Leeroy.Mechanics.Spacing"], values["Leeroy.Mechanics.StopCasts"]))
        spacing = int(values["Leeroy.Mechanics.Spacing"])
        observed = rows(landings=casts((40, 40), (40, 40)) if spacing else casts((50, 50), (50, 50)))
        out = self.receipts.run(spacing, observations=observed,
                                configs={"modules/mod_leeroy.conf": raids.fingerprint(self.conf),
                                         "modules/playerbots.conf": "p"})
        if self.after_child:
            self.after_child(len(self.seen))
        return json.loads((out / "report.json").read_text(encoding="utf-8"))

    def test_the_wrapper_masks_only_the_ab_switches_in_mod_leeroy_conf(self):
        report = dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual(report["decision"], "keep", report["problems"])
        self.assertFalse(any("within each arm" in n for n in report["notes"]), report["notes"])

        def edit(count):
            if count == 2:  # between runs, something else in mod_leeroy.conf changes
                self.conf.write_text(self.conf.read_text(encoding="utf-8") + "Leeroy.Hazards.Enable = 0\n",
                                     encoding="utf-8")
        self.after_child = edit
        self.seen = []
        report = dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual(report["decision"], "invalid")
        self.assertTrue(any("beyond" in p for p in report["plumbing_problems"]), report["plumbing_problems"])

    def test_the_pairs_alternate_boot_with_their_arm_s_switches_and_the_conf_is_restored(self):
        report = dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual(self.seen, [(dw.TARGET, a, a) for a in "01100110"])
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)
        self.assertEqual([(r["pair"], r["side"]) for r in report["runs"]],
                         [(1, "control"), (1, "treatment"), (2, "treatment"), (2, "control"),
                          (3, "control"), (3, "treatment"), (4, "treatment"), (4, "control")])
        self.assertEqual(report["decision"], "keep", report["problems"])
        saved = json.loads(Path(report["out"], "report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["decision"], "keep")

    def test_the_guard_is_asked_before_every_boot(self):
        dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual((self.asked, len(self.seen)), (8, 8))

    def test_the_owner_coming_online_stops_the_ab_before_the_next_boot(self):
        self.players = [0, 0, 1]
        report = dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual(len(self.seen), 2)
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)
        self.assertEqual(report["decision"], "not_exercised")
        self.assertIn("stopped: owner online", report["notes"])
        self.assertNotIn("error", report)

    def test_a_stop_is_not_exercised_even_after_4_complete_pairs(self):
        self.players = [0] * 8 + [1]
        report = dw.run(self.layout, pairs=5, log=lambda _: None)
        self.assertEqual(len(self.seen), 8)
        self.assertEqual(report["measured"]["complete_pairs"], 4)
        self.assertEqual(report["decision"], "not_exercised")
        self.assertIn("stopped: owner online", report["notes"])

    def test_a_guard_with_no_answer_retries_each_minute_and_goes_on_at_0(self):
        self.players = [None, None, 0]
        report = dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual(self.slept, [60, 60])
        self.assertEqual(len(self.seen), 8)
        self.assertEqual(report["decision"], "keep", report["problems"])

    def test_a_guard_with_no_answer_for_15_minutes_stops_before_the_boot(self):
        self.players = [None] * 100
        report = dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual(self.slept, [60] * 15)
        self.assertEqual(self.seen, [])
        self.assertEqual(report["decision"], "not_exercised")
        self.assertIn("stopped: the live realm did not answer for 15 min", report["notes"])
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)

    def test_a_candidate_without_the_switches_is_refused_before_anything_runs(self):
        self.conf.write_text("Leeroy.Enable = 0\nLeeroy.Mechanics.Spacing = 1\n", encoding="utf-8")
        with self.assertRaises(LayoutError) as caught:
            dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertIn("Leeroy.Mechanics.StopCasts", str(caught.exception))
        self.assertEqual(self.seen, [])

    def test_a_running_realm_is_refused_and_its_conf_left_alone(self):
        self.running = True
        with self.assertRaises(dw.world.WorldError):
            dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)

    def test_a_database_or_subprocess_failure_is_reported_as_itself(self):
        for error in (dw.mysql.MysqlError("dojo mysql went away"), dw.subprocess.SubprocessError("git failed")):
            with self.subTest(error=type(error).__name__):
                patch.object(dw.offline, "run", side_effect=error).start()
                report = dw.run(self.layout, pairs=4, log=lambda _: None)
                self.assertIn(str(error), report["error"])
                self.assertEqual(report["decision"], "invalid")
                self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)

    def test_a_run_that_left_no_receipt_folder_is_plumbing_and_reads_nothing_else(self):
        patch.object(dw.offline, "run", return_value=dict(stopped=True, error="offline admission refused")).start()
        report = dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertTrue(any("no receipt folder" in p for p in report["plumbing_problems"]), report["plumbing_problems"])
        # Never the current directory: an empty folder name reads nothing.
        for out in (None, ""):
            self.assertEqual(dw.measure_run(out)["plumbing"], ["the run left no receipt folder"])

    def test_a_run_the_realm_did_not_stop_from_ends_the_ab_without_touching_the_conf(self):
        def stuck(layout, *, target, log=print):
            self.running = True
            return dict(out=str(self.temp.name), stopped=False, error="world-stop timed out")
        patch.object(dw.offline, "run", side_effect=stuck).start()
        report = dw.run(self.layout, pairs=4, log=lambda _: None)
        self.assertEqual(len(report["runs"]), 1)
        self.assertIn("restore_error", report)
        self.assertEqual(report["decision"], "invalid")


if __name__ == "__main__":
    unittest.main()
