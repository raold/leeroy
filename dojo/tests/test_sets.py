"""`realm sets`: a dungeon gate's sets (A, B and S5) as one-run `.dc test plan`s on a stopped dojo realm under the
`dungeon-gate` overlay. Each seed is its own plan (dungeon-clear seeds a launch `seedBase + launched`, so seed=s total=1
is the registered plan's run s), which lets the runner check the owner, the hard cap and the world between runs."""

import argparse
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import brc, cli, gates, ids, sets, tott
from leeroy_dojo.realm.layout import LayoutError

READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
SQL = "INSERT INTO `creature` (`guid`, `id1`) VALUES (1645001, 39665);\n"
SPECS = (sets.SetSpec("A", 82, 245, 1, 3), sets.SetSpec("B", 80, 232, 11, 2), sets.SetSpec("S5", 81, 245, 16, 1))


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.on_sleep = lambda: None

    def monotonic(self):
        return self.now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.on_sleep()

    def strftime(self, fmt, *args):
        return "20261222_120000"


class FakeDc:
    """dungeon-clear over RA: each one-run plan writes its span to Server.log and its record to dc_testruns.jsonl
    after `polls` status polls; seeds in `crash` kill the world instead, and seeds in `hang` never end."""

    def __init__(self, test, polls=2, crash=(), hang=(), pending=0):
        self.test, self.polls = test, polls
        self.crash, self.hang = set(crash), set(hang)
        self.pending = pending  # replies of "driver logging in" before the first start
        self.sent, self.plans, self.instance = [], {}, 100

    def command(self, text):
        self.sent.append(text)
        if text.startswith(".dc test plan start "):
            if self.pending:
                self.pending -= 1
                return "Test plan not started: the test driver is logging in"
            fields = dict(w.split("=") for w in text.split()[5:])
            plan = f"tp-{len(self.plans) + 1}"
            self.instance += 1
            self.plans[plan] = dict(seed=int(fields["seed"]), level=int(fields["level"]), polls=0,
                                    instance=self.instance, done=False)
            self.test.log("DungeonClear.log", f"TESTPLAN {plan} launched tr-{plan} brc (1/1)")
            return f"Test plan started: {plan} brc total=1 concurrent=1 gear=ilvl{fields['ilvl']} seedBase={fields['seed']}"
        if text.startswith(".dc test plan stop "):
            plan = text.split()[-1]
            self.finish(plan, stopped=True)
            return f"stopping {plan}"
        return ""

    def tick(self):
        """One status poll's worth of progress for the plan in flight."""
        for plan, p in self.plans.items():
            if p["done"]:
                continue
            p["polls"] += 1
            if p["seed"] in self.crash and p["polls"] >= 1:
                self.test.running = False
                p["done"] = True
            elif p["seed"] not in self.hang and p["polls"] >= self.polls:
                self.finish(plan)

    def finish(self, plan, stopped=False):
        p = self.plans[plan]
        if p["done"]:
            return
        p["done"] = True
        i = p["instance"]
        self.test.log("Server.log", f"dojo_brc_pool instance={i} pool=900", f"brc_encounter seed={p['seed']}",
                      f"dojo_brc_mech instance={i}")
        record = dict(runId=f"tr-{plan}", planId=plan, instanceId=i, level=p["level"], compSeed=p["seed"],
                      bossesKilled=0 if stopped else 5, durationS=60, deaths=[])
        with (self.test.runtime / "dc_testruns.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")


class SetsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ("build", "data/sql", "data/runs", "logs", "runtime", "configs/modules"):
            (root / name).mkdir(parents=True)
        self.root, self.runtime, self.logs = root, root / "runtime", root / "logs"
        (root / "configs/modules/mod_leeroy.conf").write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        (root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 90\n", encoding="utf-8")
        for slug in ("test-dungeon", "test-dungeon-creatures"):
            (root / "data/sql" / f"{slug}.sql").write_text(SQL, encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay="dungeon-gate", configs=root / "configs", data=root / "data",
                                      logs=self.logs, runtime=self.runtime, roots=dict(build=str(root / "build")),
                                      server=SimpleNamespace(root_cnf="x"), schemas={})
        self.judged = []
        self.table = sets.Sets(key="brc", label="Test", overlay="dungeon-gate", specs=SPECS,
                               tags=("dojo_brc_pool", "dojo_brc_mech"), slugs=("test-dungeon", "test-dungeon-creatures"),
                               stim_kind="dojo-brc-stim", xp_lines=self.xp_lines, judge=self.judge)
        self.running = False
        self.dc = FakeDc(self)
        self.calls = []
        self.live = []  # the live realm's answers, in order; None (empty) once they run out
        self.pool = {c: 3 for c in sets.CLASSES}
        self.clock = Clock()
        self.clock.on_sleep = lambda: self.dc.tick()
        patches = dict(
            running=patch.object(sets.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(sets.world, "preflight", return_value={"ok": True}),
            identity=patch.object(sets.mysql, "verify_identity"),
            client=patch.object(sets.mysql, "Client"),
            prov=patch.object(sets.raids, "provenance", return_value=dict(source="abc")),
            logs=patch.object(sets.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(sets.presence, "owner_offline", side_effect=self.presence),
            start=patch.object(sets.world, "start", side_effect=self.start),
            stop=patch.object(sets.world, "stop", side_effect=self.stop),
            ra=patch.object(sets.world, "ra", side_effect=self.ra),
            pool=patch.object(sets, "pool_counts", side_effect=lambda layout: dict(self.pool)),
            loaded=patch.object(sets, "missing_rows", return_value={}),
            time=patch.object(sets, "time", self.clock))
        for p in patches.values():
            p.start()
        self.addCleanup(patch.stopall)

    def log(self, name, *lines):
        with (self.logs / name).open("a", encoding="utf-8") as f:
            f.writelines(line + "\n" for line in lines)

    def xp_lines(self, runs, cap):
        return [f"xp runs={len(runs)} cap={cap}"], ""

    def judge(self, a, b, stimuli, boots, load_ids):
        self.judged.append(dict(a=a, b=b, stimuli=stimuli, boots=boots, ids=load_ids))
        return [gates.Gate("G1", "pass", "x")]

    def start(self, layout, log=print):
        self.calls.append(("start",))
        self.running = True
        for name in ("Server.log", "Errors.log", "DungeonClear.log"):
            (self.logs / name).write_text("", encoding="utf-8")
        self.log("Server.log", "Using configuration file worldserver.conf", READY)
        self.log("Errors.log", "Table `creature` has creature (GUID: 7) with wrong map")

    def stop(self, layout, log=print):
        self.calls.append(("stop",))
        self.running = False

    def presence(self, layout, log=print, label="A/B"):
        self.calls.append(("presence", self.running))
        return self.live.pop(0) if self.live else None

    def keep_logs(self, layout, out, started_at):
        self.calls.append(("logs", Path(out).name))
        kept = {}
        for name in ("Server.log", "DungeonClear.log"):
            if (self.logs / name).exists():
                (Path(out) / name).write_bytes((self.logs / name).read_bytes())
                kept[name] = "sha"
        return kept

    def ra(self, layout):
        dc = self.dc

        class Ctx:
            def __enter__(self_inner):
                return dc

            def __exit__(self_inner, *exc):
                return False
        return Ctx()

    def run_sets(self, **kw):
        report = sets.run(self.layout, self.table, log=lambda _: None, **kw)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t for t in self.dc.sent if t.startswith(".dc test plan start ")]

    def test_runs_every_seed_as_its_own_one_run_plan_in_order(self):
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.starts(), [
            ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 seed=1",
            ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 seed=2",
            ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 seed=3",
            ".dc test plan start brc total=1 concurrent=1 level=80 ilvl=232 seed=11",
            ".dc test plan start brc total=1 concurrent=1 level=80 ilvl=232 seed=12",
            ".dc test plan start brc total=1 concurrent=1 level=81 ilvl=245 seed=16"])
        self.assertEqual([c[0] for c in self.calls], ["presence", "start"] + ["presence"] * 6 + ["stop", "logs"])

    def test_the_judge_gets_each_set_s_runs_with_their_own_lines_and_the_boot_up_to_the_first_run(self):
        self.run_sets()
        [j] = self.judged
        self.assertEqual([r.record["compSeed"] for r in j["a"]], [1, 2, 3])
        self.assertEqual([r.record["compSeed"] for r in j["b"]], [11, 12])
        self.assertEqual(j["a"][1].lines, ["dojo_brc_pool instance=102 pool=900", "brc_encounter seed=2",
                                           "dojo_brc_mech instance=102"])
        self.assertEqual(j["stimuli"]["xp"], ["xp runs=1 cap=90"])
        [boot] = j["boots"]
        self.assertEqual(boot.lines, ("Using configuration file worldserver.conf", READY))
        self.assertEqual(boot.errors, ("Table `creature` has creature (GUID: 7) with wrong map",))
        self.assertEqual(j["ids"].guids, frozenset({1645001}))

    def test_a_start_refused_while_the_driver_logs_in_is_asked_again(self):
        self.dc.pending = 2
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(self.starts()), 8)

    def test_a_run_past_the_hard_cap_is_stopped_and_marked_manual(self):
        self.dc.hang = {2}
        self.run_sets()
        self.assertIn(".dc test plan stop tp-2", self.dc.sent)
        [j] = self.judged
        self.assertEqual([r.manual for r in j["a"]], [False, True, False])
        self.assertGreaterEqual(self.clock.now - 1000.0, sets.HARD_CAP_S)

    def test_a_crash_fails_its_run_and_the_next_boot_resumes_at_the_next_seed(self):
        self.dc.crash = {2}
        report = self.run_sets()
        self.assertEqual([t.split()[-1] for t in self.starts()],
                         ["seed=1", "seed=2", "seed=3", "seed=11", "seed=12", "seed=16"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        [j] = self.judged
        self.assertEqual([(r.crashed, r.record is None) for r in j["a"]], [(False, False), (True, True), (False, False)])
        self.assertEqual(len(j["boots"]), 2)
        self.assertEqual(report["crashed"], 1)

    def test_the_owner_coming_online_between_runs_pauses_and_a_resume_runs_only_what_is_left(self):
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        self.assertFalse(report["ok"])
        self.assertEqual(report["paused"], "owner online")
        self.assertEqual(len(self.starts()), 2)
        self.assertFalse(self.running)
        self.assertEqual(self.judged, [])
        report = self.run_sets(resume=Path(report["out"]))
        self.assertTrue(report["ok"], report)
        self.assertEqual([t.split()[-1] for t in self.starts()][2:],
                         ["seed=3", "seed=11", "seed=12", "seed=16"])
        [j] = self.judged
        self.assertEqual([r.record["compSeed"] for r in j["a"]], [1, 2, 3])
        self.assertEqual(len(j["boots"]), 2)

    def test_a_resume_under_another_build_is_refused(self):
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        with patch.object(sets.raids, "provenance", return_value=dict(source="other")):
            with self.assertRaises(LayoutError):
                sets.run(self.layout, self.table, resume=Path(report["out"]), log=lambda _: None)

    def test_a_short_add_class_pool_stops_before_any_plan(self):
        self.pool[5] = 1
        report = self.run_sets()
        self.assertFalse(report["ok"])
        self.assertIn("class 5: 1", report["error"])
        self.assertEqual(self.starts(), [])
        self.assertFalse(self.running)

    def test_a_pool_still_being_written_is_counted_again_before_it_is_called_short(self):
        full, counts = dict(self.pool), [{**self.pool, 5: 0}, {**self.pool, 5: 1}]
        with patch.object(sets, "pool_counts", side_effect=lambda layout: counts.pop(0) if counts else full):
            report = self.run_sets()
        self.assertTrue(report["ok"], report)

    def test_a_pool_that_stays_short_is_refused_after_its_last_count(self):
        self.pool[5] = 1
        with patch.object(sets, "pool_counts", side_effect=lambda layout: dict(self.pool)) as counted:
            self.run_sets()
        self.assertEqual(counted.call_count, sets.POOL_TRIES)

    def test_a_world_that_fails_to_start_keeps_its_boot_log_for_g1(self):
        def fail(layout, log=print):
            self.start(layout, log)
            (self.logs / "Server.log").write_text("Using configuration file worldserver.conf\n", encoding="utf-8")
            self.running = False
            raise sets.world.WorldError("worldserver exited during start")
        with patch.object(sets.world, "start", side_effect=fail):
            report = self.run_sets()
        self.assertIn("exited during start", report["error"])
        out = Path(report["out"])
        self.assertEqual((out / "s1" / "boot-Server.log").read_text(encoding="utf-8"),
                         "Using configuration file worldserver.conf\n")
        self.run_sets(resume=out)
        boots = self.judged[0]["boots"]
        self.assertEqual(len(boots), 2)
        self.assertEqual(boots[0].lines, ("Using configuration file worldserver.conf",))

    def test_refused_before_any_change(self):
        cases = (("rules_overlay", "brc-foundation-stim"), ("rules_overlay", None))
        for attr, value in cases:
            with self.subTest(**{attr: value}):
                setattr(self.layout, attr, value)
                with self.assertRaises(LayoutError):
                    sets.run(self.layout, self.table, log=lambda _: None)
                self.layout.rules_overlay = "dungeon-gate"
        for text in ("Leeroy.Enable = 1\n", ""):
            with self.subTest(leeroy=text):
                (self.root / "configs/modules/mod_leeroy.conf").write_text(text, encoding="utf-8")
                with self.assertRaises(LayoutError):
                    sets.run(self.layout, self.table, log=lambda _: None)
        (self.root / "configs/modules/mod_leeroy.conf").write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        (self.root / "data/sql/test-dungeon-creatures.sql").unlink()
        with self.assertRaises(LayoutError):
            sets.run(self.layout, self.table, log=lambda _: None)
        self.assertEqual(self.calls, [])

    def test_rows_missing_from_the_dojo_world_are_refused(self):
        with patch.object(sets, "missing_rows", return_value={"guids": 3}):
            with self.assertRaises(LayoutError):
                sets.run(self.layout, self.table, log=lambda _: None)
        self.assertEqual([c for c in self.calls if c[0] == "start"], [])

    def test_the_dojo_world_is_checked_for_each_source_of_the_sets_sql_files(self):
        with patch.object(sets, "missing_rows", return_value={}) as loaded:
            sets.run(self.layout, self.table, log=lambda _: None)
        paths = tuple(sets.sql_path(self.layout, s) for s in self.table.slugs)
        loaded.assert_called_once_with(self.layout, ids.by_source(paths))

    def test_stimuli_come_from_the_newest_stim_report_of_the_same_build(self):
        runs = self.root / "data/runs"
        for stamp, source, name in (("20261222_090000", "abc", "old"), ("20261222_100000", "abc", "new"),
                                    ("20261222_110000", "other", "foreign")):
            d = runs / f"{stamp}-brc-stim-{name}"
            d.mkdir()
            stimuli = [dict(name="wipe", observation=dict(lines=[f"wipe from {name}"]))]
            (d / "report.json").write_text(json.dumps(dict(kind="dojo-brc-stim", source=dict(source=source),
                                                           stimuli=stimuli)), encoding="utf-8")
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["wipe"], ["wipe from new"])
        self.assertEqual(report["stimuli_report"], "20261222_100000-brc-stim-new")

    def test_without_a_stim_report_of_the_same_build_the_stimuli_are_left_out_with_the_reason(self):
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(set(j["stimuli"]), {"xp"})
        self.assertIn("no dojo-brc-stim report", report["stimuli_report"])

    def test_the_report_carries_ids_and_counts_not_log_text(self):
        report = self.run_sets()
        text = (Path(report["out"]) / "report.json").read_text(encoding="utf-8")
        self.assertNotIn("brc_encounter", text)
        self.assertNotIn("wrong map", text)
        self.assertEqual(report["sql"], {f"{s}.sql": sets.ids.fingerprints(
            (self.root / "data/sql" / f"{s}.sql",))[f"{s}.sql"] for s in self.table.slugs})
        self.assertEqual(report["no_lines"], {})


    def test_only_runs_the_named_sets_and_judges_once_all_are_done(self):
        report = self.run_sets(only=("S5",))
        self.assertEqual([t.split()[-1] for t in self.starts()], ["seed=16"])
        self.assertFalse(report["ok"])
        self.assertEqual(report["left"], {"A": 3, "B": 2})
        self.assertEqual(self.judged, [])
        report = self.run_sets(resume=Path(report["out"]))
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(self.starts()), 6)

    def test_a_finished_run_is_judged_again_from_its_directory_alone(self):
        report = self.run_sets()
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(again["gates"], report["gates"])
        self.assertEqual(len(self.judged), 2)
        self.assertEqual([r.record["compSeed"] for r in self.judged[1]["a"]], [1, 2, 3])

    def stim(self, stamp, name, source="abc"):
        d = self.root / "data/runs" / f"{stamp}-brc-stim-{name}"
        d.mkdir()
        stimuli = [dict(name="wipe", observation=dict(lines=[f"wipe from {name}"]))]
        (d / "report.json").write_text(json.dumps(dict(kind="dojo-brc-stim", source=dict(source=source),
                                                       stimuli=stimuli)), encoding="utf-8")

    def test_judging_again_uses_the_cap_and_the_stimuli_the_run_was_judged_with(self):
        """Codex P2 on #692: a retained run's verdict must not move with the realm's later config or a newer stim
        report; the inputs of its first judgment are kept in its directory."""
        self.stim("20261222_100000", "first")
        report = self.run_sets()
        (self.root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 80\n", encoding="utf-8")
        self.stim("20261222_130000", "later")
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(self.judged[1]["stimuli"]["xp"], ["xp runs=1 cap=90"])
        self.assertEqual(self.judged[1]["stimuli"]["wipe"], ["wipe from first"])
        self.assertEqual(again["stimuli_report"], "20261222_100000-brc-stim-first")
        self.assertEqual(again["gates"], report["gates"])

    def test_a_resume_under_another_cap_is_refused(self):
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        (self.root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 80\n", encoding="utf-8")
        with self.assertRaises(LayoutError):
            sets.run(self.layout, self.table, resume=Path(report["out"]), log=lambda _: None)

    def test_a_start_that_fails_before_the_world_opens_its_logs_borrows_no_other_boot_s_log(self):
        """Codex P2 on #692: the logs a failed start finds are the preceding world's unless written since it began;
        that boot is then empty (no data for G1), never another session's evidence."""
        self.log("Server.log", "Using configuration file worldserver.conf", READY)
        self.log("Errors.log", "Table `creature` has creature (GUID: 1645001) with wrong map")
        for name in ("Server.log", "Errors.log"):
            os.utime(self.logs / name, (500.0, 500.0))
        with patch.object(sets.world, "start", side_effect=sets.world.WorldError("port 8085 in use")):
            report = self.run_sets()
        self.assertIn("port 8085", report["error"])
        out = Path(report["out"])
        self.assertEqual((out / "s1" / "boot-Server.log").read_text(encoding="utf-8"), "")
        self.assertEqual((out / "s1" / "boot-Errors.log").read_text(encoding="utf-8"), "")
        self.run_sets(resume=out)
        boots = self.judged[0]["boots"]
        self.assertEqual((boots[0].lines, boots[0].errors), ((), ()))

    def ra_drops_on_stop(self, after_record):
        command = self.dc.command

        def drop(text):
            if text.startswith(".dc test plan stop "):
                if after_record:
                    command(text)
                raise sets.RaError("RA connection closed")
            return command(text)
        self.dc.command = drop

    def test_a_plan_cut_off_by_ra_while_it_is_stopped_keeps_its_record_and_is_never_run_again(self):
        """Codex P2 on #692: the stop wrote its record, then RA dropped. The attempt stays in the sample as the
        manual run it was; a resume goes on at the next seed."""
        self.dc.hang = {2}
        self.ra_drops_on_stop(after_record=True)
        report = self.run_sets()
        self.assertIn("RA connection closed", report["error"])
        self.dc.command = FakeDc.command.__get__(self.dc)
        self.run_sets(resume=Path(report["out"]))
        self.assertEqual([t.split()[-1] for t in self.starts()], ["seed=1", "seed=2", "seed=3", "seed=11", "seed=12",
                                                                   "seed=16"])
        [j] = self.judged
        self.assertEqual([r.record["compSeed"] for r in j["a"]], [1, 2, 3])
        self.assertEqual([r.manual for r in j["a"]], [False, True, False])

    def test_a_plan_cut_off_by_ra_before_its_record_fails_and_is_never_run_again(self):
        self.dc.hang = {2}
        self.ra_drops_on_stop(after_record=False)
        report = self.run_sets()
        self.assertEqual(json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))["runs"][1]
                         ["plan"], "tp-2")
        self.dc.command = FakeDc.command.__get__(self.dc)
        self.run_sets(resume=Path(report["out"]))
        self.assertEqual(len(self.starts()), 6)
        [j] = self.judged
        self.assertEqual([(r.crashed, r.manual) for r in j["a"]], [(False, False), (True, True), (False, False)])


class BrcTableTest(unittest.TestCase):
    def test_brc_s_table_is_the_registered_sets(self):
        t = sets.BRC
        self.assertEqual([(s.name, s.level, s.ilvl, s.seed, s.total) for s in t.specs],
                         [("A", 82, 245, 1, 10), ("B", 80, 232, 11, 5), ("S5", 81, 245, 16, 1)])
        self.assertEqual((t.key, t.overlay, t.tags, t.slugs, t.stim_kind),
                         ("brc", "dungeon-gate", ("dojo_brc_pool", "dojo_brc_mech"),
                          ("blackrock-caverns", "blackrock-caverns-creatures"), "dojo-brc-stim"))
        self.assertIs(t.xp_lines, brc.xp_lines)

    def test_brc_s_judge_is_brc_judge_over_every_boot(self):
        boot = brc.Boot(lines=(READY,), errors=())
        ids = brc.LoadIds(entries=frozenset(range(39650, 39683)), guids=frozenset(range(1645001, 1645212)),
                          spells=frozenset(range(76400, 76503)), scripts=frozenset({"boss_romogg"}))
        got = sets.BRC.judge([], [], {}, (boot, boot), ids)
        self.assertEqual([g.name for g in got], [g.name for g in brc.judge([], [], {}, (boot, boot), ids)])
        self.assertEqual({g.name: g.verdict for g in got}["G1"], "pass")


class TottTableTest(unittest.TestCase):
    """ToT's sets (tot-creatures-plan.md setup notes 2026-12-22): BRC's specs and overlay, the observer's open and mech
    tags, its two slugs' --sql-out files, its stim kind, and G1 at the counts the staged rows' dry run gave."""

    def test_tott_s_table_is_registered_with_its_sets(self):
        t = sets.TABLES["tott"]
        self.assertIs(t, sets.TOTT)
        self.assertEqual([(s.name, s.level, s.ilvl, s.seed, s.total) for s in t.specs],
                         [("A", 82, 245, 1, 10), ("B", 80, 232, 11, 5), ("S5", 81, 245, 16, 1)])
        self.assertEqual((t.key, t.overlay, t.tags, t.slugs, t.stim_kind),
                         ("tott", "dungeon-gate", ("dojo_tott_open", "dojo_tott_mech"),
                          ("throne-of-the-tides", "throne-of-the-tides-creatures"), "dojo-tott-stim"))
        self.assertIs(t.xp_lines, tott.xp_lines)
        self.assertIs(t.cleared, tott.cleared)
        self.assertEqual(t.specs[2].command(t.key, 16),
                         ".dc test plan start tott total=1 concurrent=1 level=81 ilvl=245 seed=16")

    def test_tott_s_load_counts_are_the_staged_rows(self):
        """Both slugs' rows as load_ids reads them: creature_template 39 + gameobject_template 14 entries; creature 171
        + gameobject 13 guids, 177 numbers (7 are both); spell_dbc 129."""
        self.assertEqual(tott.LOAD_COUNTS, {"entries": 53, "guids": 177, "spells": 129})

    @staticmethod
    def ids(entries=53, guids=177, spells=129):
        return tott.LoadIds(entries=frozenset(range(39600, 39600 + entries)),
                            guids=frozenset(range(5401000, 5401000 + guids)),
                            spells=frozenset(range(74000, 74000 + spells)), scripts=frozenset({"boss_lady_nazjar"}))

    def test_tott_s_judge_is_tott_judge_at_the_pinned_counts_over_every_boot(self):
        boot = tott.Boot(lines=(READY,), errors=())
        hit = tott.Boot(lines=(READY,), errors=("ERROR: Creature (GUID: 5401003) has a broken model",))
        got = sets.TOTT.judge([], [], {}, (boot, boot), self.ids())
        self.assertEqual([g.name for g in got],
                         [g.name for g in tott.judge([], [], {}, (boot, boot), self.ids(), tott.LOAD_COUNTS)])
        self.assertEqual({g.name: g.verdict for g in got}["G1"], "pass")
        self.assertEqual({g.name: g.verdict for g in sets.TOTT.judge([], [], {}, (boot, hit), self.ids())}["G1"],
                         "fail")

    def test_ids_of_other_sizes_are_no_data_for_tott_s_g1(self):
        boot = tott.Boot(lines=(READY,), errors=())
        for wrong in (self.ids(entries=39), self.ids(guids=171), self.ids(guids=184), self.ids(spells=103)):
            with self.subTest(sizes=(len(wrong.entries), len(wrong.guids), len(wrong.spells))):
                got = {g.name: g.verdict for g in sets.TOTT.judge([], [], {}, (boot,), wrong)}
                self.assertEqual(got["G1"], "no data")


class FakeClient:
    """The dojo's mysql.Client: answers by the first key its query contains, and keeps each query and schema."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def query(self, sql, database=None):
        self.asked.append((sql, database))
        for key, rows in self.answers.items():
            if key in sql:
                return rows(sql) if callable(rows) else rows
        raise AssertionError(sql)


class SqlTest(unittest.TestCase):
    """The runner's two reads of the dojo's own schemas (SELECT only)."""

    layout = SimpleNamespace(server=SimpleNamespace(root_cnf="x"),
                             schemas=dict(world="dojo_world", characters="dojo_chars", playerbots="dojo_bots"))

    def client(self, answers):
        fake = FakeClient(answers)
        patcher = patch.object(sets.mysql, "Client", return_value=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    @staticmethod
    def sources(**kinds):
        out = {key: frozenset() for key in ids.NUMBERS}
        out.update({tuple(k.split("__")): frozenset(v) for k, v in kinds.items()})
        return out

    def test_missing_rows_counts_what_the_dojo_world_lacks_of_each_kind(self):
        sources = self.sources(creature_template__entry={1, 2}, creature__guid=range(10, 1210), spell_dbc__ID={7})
        fake = self.client({"FROM `creature_template`": [["2"]], "FROM `creature`": lambda sql: [[str(
            min(500, sql.count(",") + 1) if "`guid`" in sql else 0)]], "FROM `spell_dbc`": [["0"]]})
        got = sets.missing_rows(self.layout, sources)
        self.assertEqual(got, {"spells": 1})
        self.assertTrue(all(db == "dojo_world" for _, db in fake.asked))
        self.assertTrue(all(sql.startswith("SELECT COUNT(*) FROM ") for sql, _ in fake.asked))
        self.assertEqual(sum(1 for sql, _ in fake.asked if "FROM `creature`" in sql), 3)

    def test_missing_guids_are_counted(self):
        sources = self.sources(creature_template__entry={1}, creature__guid={10, 11, 12}, spell_dbc__ID={7})
        self.client({"FROM `creature_template`": [["1"]], "FROM `creature`": [["1"]], "FROM `spell_dbc`": [["1"]]})
        self.assertEqual(sets.missing_rows(self.layout, sources), {"guids": 2})

    def test_a_creature_and_a_gameobject_sharing_a_guid_are_each_counted_in_their_own_table(self):
        """Throne of the Tides: 7 of its creature and gameobject guids share a number. The creature's row being there
        must not count the gameobject's as there too, and a gameobject entry is looked up in gameobject_template."""
        sources = self.sources(creature_template__entry={1}, gameobject_template__entry={204338},
                               creature__guid={5}, gameobject__guid={5}, spell_dbc__ID={7})
        fake = self.client({"FROM `creature_template`": [["1"]], "FROM `gameobject_template`": [["1"]],
                            "FROM `creature`": [["1"]], "FROM `gameobject`": [["0"]], "FROM `spell_dbc`": [["1"]]})
        self.assertEqual(sets.missing_rows(self.layout, sources), {"guids": 1})
        self.assertIn(("SELECT COUNT(*) FROM `gameobject` WHERE `guid` IN (5)", "dojo_world"), fake.asked)
        self.assertIn(("SELECT COUNT(*) FROM `gameobject_template` WHERE `entry` IN (204338)", "dojo_world"),
                      fake.asked)

    def test_the_pool_counts_alliance_characters_of_add_class_accounts_by_class(self):
        fake = self.client({"playerbots_account_type": [["5"], ["6"], ["x7"]],
                            "FROM characters": [["1", "3"], ["5", "1"], ["10", "4"]]})
        got = sets.pool_counts(self.layout)
        self.assertEqual(got, {**{c: 0 for c in sets.CLASSES}, 1: 3, 5: 1})
        (accounts_sql, accounts_db), (chars_sql, chars_db) = fake.asked
        self.assertEqual(accounts_db, "dojo_bots")
        self.assertIn("account_type = 2", accounts_sql)
        self.assertEqual(chars_db, "dojo_chars")
        self.assertIn("account IN (5,6)", chars_sql)
        self.assertIn("race IN (1,3,4,7,11)", chars_sql)

    def test_no_add_class_accounts_is_an_empty_pool(self):
        fake = self.client({"playerbots_account_type": []})
        self.assertEqual(sets.pool_counts(self.layout), {c: 0 for c in sets.CLASSES})
        self.assertEqual(len(fake.asked), 1)

class CliTest(unittest.TestCase):
    @staticmethod
    def parse(*argv):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        return parser.parse_args(["realm", "--layout", "L", "sets", *argv])

    def test_sets_runs_resumes_or_judges_again_a_dungeon_s_table(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None)
        left = dict(ok=False, out="o", gates=[], left={"A": 1}, paused=None)
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=done) as run, \
                patch.object(sets, "rejudge", return_value=left) as rejudge:
            self.assertEqual(cli.run(self.parse("--dungeon", "brc", "--only", "S5", "--only", "A", "--resume", "D")),
                             0)
            run.assert_called_once_with("layout", sets.BRC, only=("S5", "A"), resume=Path("D"))
            self.assertEqual(cli.run(self.parse("--dungeon", "brc", "--judge", "D")), 1)
            rejudge.assert_called_once_with("layout", sets.BRC, Path("D"))

    def test_sets_takes_tott_s_table(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None)
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=done) as run, \
                patch.object(sets, "rejudge", return_value=done) as rejudge:
            self.assertEqual(cli.run(self.parse("--dungeon", "tott", "--only", "S5")), 0)
            run.assert_called_once_with("layout", sets.TOTT, only=("S5",), resume=None)
            self.assertEqual(cli.run(self.parse("--dungeon", "tott", "--judge", "D")), 0)
            rejudge.assert_called_once_with("layout", sets.TOTT, Path("D"))

    def test_unknown_dungeons_and_sets_are_refused_by_the_parser(self):
        for argv in (("--dungeon", "nowhere"), ("--dungeon", "brc", "--only", "C"), ()):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                self.parse(*argv)


if __name__ == "__main__":
    unittest.main()
