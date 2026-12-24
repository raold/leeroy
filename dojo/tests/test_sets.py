"""`realm sets`: a dungeon gate's sets (A, B and S5) as one-run `.dc test plan`s on a stopped dojo realm under the
`dungeon-gate` overlay. Each seed is its own plan (dungeon-clear seeds a launch `seedBase + launched`, so seed=s total=1
is the registered plan's run s), which lets the runner check the owner, the hard cap and the world between runs."""

import argparse
import contextlib
import dataclasses
import io
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import brc, cli, gates, ids, runs, sets, stonecore, stonecore_stim, tjs, tott
from leeroy_dojo.realm.layout import LayoutError

READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
SQL = "INSERT INTO `creature` (`guid`, `id1`) VALUES (1645001, 39665);\n"
SPECS = (sets.SetSpec("A", 82, 245, 1, 3), sets.SetSpec("B", 80, 232, 11, 2), sets.SetSpec("S5", 81, 245, 16, 1))
TJS_WORDS = ["suns"] * 5 + ["trial"] * 5 + ["suns", "trial", "suns", "trial", "suns"]
GEO_SQL = ("INSERT INTO `map_dbc` VALUES (960, 'TempleoftheJadeSerpent', 1);\n"
           "INSERT INTO `instance_template` (`map`, `parent`, `script`, `allowMount`) VALUES (960, 0, '', 0);\n"
           "UPDATE `instance_template` SET `parent` = 571, `script` = 'instance_temple_of_the_jade_serpent' "
           "WHERE `map` = 960;\n")
SPELLS_SQL = ("INSERT INTO `spellradius_dbc` VALUES (26, 8, 0, 8);\n"
              "INSERT INTO `spell_dbc` (`ID`, `SpellName_Lang_enUS`) VALUES (106105, 'Hydrolance');\n"
              "UPDATE `spell_dbc` SET `EffectBasePoints_1` = 9 WHERE `ID` = 106105;\n")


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
    """dungeon-clear over RA: each one-run plan logs `TESTPLAN <plan> launched <run>` to DungeonClear.log, writes its
    span to Server.log and its record to dc_testruns.jsonl after `polls` status polls, then `TESTPLAN END <plan>`
    (`drain` polls later). Seeds in `crash` kill the world after the launch, seeds in `hang` never end. The fault
    modes take a count of plans per seed: `refuse` ends the plan with no launch (BadRoster), `die` kills the world
    before the launch, `idle` never launches until the plan is stopped; `wrong` gives the record another compSeed.
    `late` launches a seed's plan only after that many polls; a plan in `slow_stop` writes nothing on its stop.
    `.dojo tjs force suns|trial|clear` answers as the TJS observer does (#719): a force still pending refuses the
    next (`refused force_pending`), the instance a launch makes consumes it (kept as the plan's `forced`), and a new
    world has none; `force_refuse` refuses every force (`refused bad_force`), `force_other` applies and answers the
    other variant, `clear_garbled` answers a clear with something else, and `clear_kills` takes the world down at the
    clear (RA drops). `dc_extra` maps a seed to the lines its run writes to DungeonClear.log before its record."""

    def __init__(self, test, polls=2, crash=(), hang=(), pending=0):
        self.test, self.polls = test, polls
        self.crash, self.hang = set(crash), set(hang)
        self.pending = pending  # replies of "driver logging in" before the first start
        self.refuse, self.die, self.idle, self.slow, self.wrong = {}, {}, {}, {}, {}
        self.drain = 0
        self.late, self.slow_stop = {}, set()
        self.overlaps = 0  # plans started while another plan of the same world had not ended
        self.sent, self.plans, self.instance = [], {}, 100
        self.force, self.force_refuse, self.force_other, self.clear_garbled = None, False, False, False
        self.clear_kills = False
        self.dc_extra = {}

    def command(self, text):
        self.sent.append(text)
        if text.startswith(".dojo tjs force "):
            word = text.split()[-1]
            if word == "clear":
                if self.clear_kills:
                    self.test.running = False
                    raise sets.RaError("RA connection closed")
                if self.clear_garbled:
                    return "There is no such command"
                self.force = None
                return "dojo tjs force: cleared"
            if self.force_refuse:
                return "dojo tjs force: refused bad_force"
            if self.force is not None:
                return "dojo tjs force: refused force_pending"
            if self.force_other:
                word = {"suns": "trial", "trial": "suns"}[word]
            self.force = word
            return f"dojo tjs force: {word}"
        if text.startswith(".dc test plan start "):
            if self.pending:
                self.pending -= 1
                return "Test plan not started: the test driver is logging in"
            fields = dict(w.split("=") for w in text.split()[5:])
            seed = int(fields["seed"])
            if any(not p["ended"] for p in self.plans.values()):
                self.overlaps += 1
            mode = next((m for m in ("refuse", "die", "idle") if getattr(self, m).get(seed, 0) > 0), None)
            if mode:
                getattr(self, mode)[seed] -= 1
            plan = f"tp-{len(self.plans) + 1}"
            self.instance += 1
            late = self.late.get(seed, 0) if mode is None else 0
            self.plans[plan] = dict(seed=seed, level=int(fields["level"]), ilvl=int(fields["ilvl"]), polls=0,
                                    instance=self.instance, done=False, ended=False, mode=mode, drain=None, late=late)
            if mode == "refuse":
                self.test.log("DungeonClear.log", f"TESTPLAN {plan} aborting: BadRoster")
                self.end(plan, "aborted", 0)
            elif mode is None and not late:
                self.test.log("DungeonClear.log", f"TESTPLAN {plan} launched tr-{plan} brc (1/1)")
                self.launch(plan)
            return f"Test plan started: {plan} brc total=1 concurrent=1 gear=ilvl{fields['ilvl']} seedBase={seed}"
        if text.startswith(".dc test plan stop "):
            plan = text.split()[-1]
            if plan in self.slow_stop:
                pass
            elif plan in self.plans and (self.plans[plan]["mode"] == "idle" or self.plans[plan]["late"]):
                self.end(plan, "stopped", 0)
            elif plan in self.plans:
                self.finish(plan, stopped=True)
            return f"stopping {plan}"
        return ""

    def tick(self):
        """One status poll's worth of progress for the plans in flight."""
        for plan, p in self.plans.items():
            if p["ended"]:
                continue
            if p["done"]:
                if p["drain"] is not None:
                    p["drain"] -= 1
                    if p["drain"] <= 0:
                        self.end(plan, "completed", 1)
                continue
            if p["late"]:
                p["late"] -= 1
                if not p["late"]:
                    self.test.log("DungeonClear.log", f"TESTPLAN {plan} launched tr-{plan} brc (1/1)")
                    self.launch(plan)
                continue
            p["polls"] += 1
            if p["mode"] == "die" or (p["seed"] in self.crash and p["polls"] >= 1):
                self.test.running = False
                p["done"] = p["ended"] = True
            elif p["mode"] == "idle":
                continue
            elif p["seed"] not in self.hang and p["polls"] >= self.slow.get(p["seed"], self.polls):
                self.finish(plan)

    def launch(self, plan):
        """The run's instance is made: it takes the pending force, once."""
        self.plans[plan]["forced"], self.force = self.force, None

    def finish(self, plan, stopped=False):
        p = self.plans[plan]
        if p["done"]:
            return
        p["done"] = True
        i = p["instance"]
        if lines := self.dc_extra.get(p["seed"]):
            self.test.log("DungeonClear.log", *lines)
        self.test.log("Server.log", f"dojo_brc_pool instance={i} pool=900", f"brc_encounter seed={p['seed']}",
                      f"dojo_brc_mech instance={i}")
        record = dict(runId=f"tr-{plan}", planId=plan, instanceId=i, level=p["level"], gearIlvl=p["ilvl"],
                      compSeed=self.wrong.get(p["seed"], p["seed"]), bossesKilled=0 if stopped else 5, durationS=60,
                      deaths=[])
        with (self.test.runtime / "dc_testruns.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        if self.drain and not stopped:
            p["drain"] = self.drain
        else:
            self.end(plan, "stopped" if stopped else "completed", 1)

    def end(self, plan, result, launched):
        self.plans[plan]["done"] = self.plans[plan]["ended"] = True
        self.test.log("DungeonClear.log", f"TESTPLAN END {plan} result={result} runs={launched}/1 ok={launched} "
                                          f"fail=0 duration=60s")


class PlanEventsTest(unittest.TestCase):
    """N4: DungeonClear.log as dungeon-clear writes it (DcTestPlanManager.cpp:211, 656, 702, 831): appended across
    worlds with no rotation, other plans' and other components' lines between, and a last line still being written."""

    WORLD_1 = (
        "2026-12-22 09:00:00 TESTPLAN START tp-20261222-090000 dungeon=brc total=1 concurrent=1 level=82 heroic=0 "
        "seedBase=1 gear=ilvl245 gm=Dojogm\n"
        "2026-12-22 09:00:01 [DC:Dojotank] run-instance transition: last=0 now=1 clearedAnchors=0 skipped=0 "
        "(mask=0x0)\n"
        "2026-12-22 09:00:05 TESTPLAN tp-20261222-090000 launched tr-20261222-090005-7 brc (1/1)\n"
        "2026-12-22 09:00:06 TESTPLAN tp-1 launched tr-1 brc (1/\u221e)\n"
        "2026-12-22 09:40:00 TESTPLAN END tp-20261222-090000 result=completed runs=1/1 ok=1 fail=0 duration=2400s\n"
        "2026-12-22 09:40:01 TESTPLAN tp-10 launched tr-10 brc (1/1)\n"
        "2026-12-22 09:40:02 TESTPLAN END tp-10 result=completed runs=1/1 ok=1 fail=0 duration=1s\n")
    WORLD_2 = (
        "2026-12-22 10:00:00 TESTPLAN START tp-20261222-100000 dungeon=brc total=1 concurrent=1 level=80 heroic=0 "
        "seedBase=11 gear=ilvl232 gm=Dojogm\n"
        "2026-12-22 10:00:02 TESTPLAN tp-20261222-100000 launch refused: CapHit\n"
        "2026-12-22 10:00:07 TESTPLAN tp-20261222-100000 launched tr-20261222-100007-1 brc (1/1)\n")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "DungeonClear.log"

    def events(self, text, plan):
        self.path.write_bytes(text.encode("utf-8"))
        return sets.plan_events((self.path, self.path.parent / "missing.log"), plan)

    def test_each_plan_reads_only_its_own_lines_across_appended_worlds(self):
        text = self.WORLD_1 + self.WORLD_2
        self.assertEqual(self.events(text, "tp-20261222-090000"), ("tr-20261222-090005-7", True))
        self.assertEqual(self.events(text, "tp-20261222-100000"), ("tr-20261222-100007-1", False))
        self.assertEqual(self.events(text, "tp-20261222-110000"), (None, False))

    def test_a_plan_id_that_is_another_s_prefix_never_reads_the_other_s_lines(self):
        text = self.WORLD_1 + self.WORLD_2
        self.assertEqual(self.events(text, "tp-1"), ("tr-1", False))
        self.assertEqual(self.events(text, "tp-10"), ("tr-10", True))
        self.assertEqual(self.events(self.WORLD_1.replace("tp-1 launched tr-1 brc (1/\u221e)\n", ""), "tp-1"),
                         (None, False))

    def test_a_refused_launch_is_not_a_launch(self):
        refused = self.WORLD_2.rsplit("2026-12-22 10:00:07", 1)[0]
        self.assertEqual(self.events(refused, "tp-20261222-100000"), (None, False))

    def test_a_run_s_dc_span_is_its_plan_s_launch_line_through_its_end_line(self):
        """#735 Codex P2 (PM 2026-12-23): plan_events' two lines bound the run's DungeonClear.log span (R11's hook
        pairs), other components' lines between included; a plan id that is another's prefix never takes the other's
        lines; a missing line is named by its code."""
        lines = (self.WORLD_1 + self.WORLD_2).splitlines()
        self.assertEqual(sets.dc_span(lines, "tp-20261222-090000"), (tuple(lines[2:5]), None))
        self.assertEqual(sets.dc_span(lines, "tp-10"), (tuple(lines[5:7]), None))
        self.assertEqual(sets.dc_span(lines, "tp-1"), (None, "no END line"))
        self.assertEqual(sets.dc_span(lines, "tp-20261222-100000"), (None, "no END line"))
        self.assertEqual(sets.dc_span(lines, "tp-20261222-110000"), (None, "no launch line"))
        refused = self.WORLD_2.rsplit("2026-12-22 10:00:07", 1)[0].splitlines()
        self.assertEqual(sets.dc_span(refused, "tp-20261222-100000"), (None, "no launch line"))

    def test_a_last_line_still_being_written_counts_once_its_marker_is_whole(self):
        """The launch line is written after the launch and END after the plan ended, so a line cut after its marker is
        the fact; one cut inside its marker is not yet. A world killed mid-line leaves it so for good: a launch must
        never be missed then, or a launched seed would run again."""
        base = self.WORLD_1 + self.WORLD_2.rsplit("2026-12-22 10:00:07", 1)[0]
        plan = "tp-20261222-100000"
        for tail, want in (("2026-12-22 10:00:07 TESTPLAN tp-20261222-100000 launc", (None, False)),
                           ("2026-12-22 10:00:07 TESTPLAN tp-20261222-100000 launched ", (None, False)),
                           ("2026-12-22 10:00:07 TESTPLAN tp-20261222-100000 launched tr-2", ("tr-2", False))):
            with self.subTest(tail=tail):
                self.assertEqual(self.events(base + tail, plan), want)
        launched = base + "2026-12-22 10:00:07 TESTPLAN tp-20261222-100000 launched tr-20261222-100007-1 brc (1/1)\n"
        for tail, ended in (("2026-12-22 10:41:00 TESTPLAN END tp-20261222-100000", False),
                            ("2026-12-22 10:41:00 TESTPLAN END tp-20261222-100000 res", True)):
            with self.subTest(tail=tail):
                self.assertEqual(self.events(launched + tail, plan), ("tr-20261222-100007-1", ended))


class OneSessionRa:
    """The core's RA acceptor on loopback: it arms its next accept only once a session ends, so connections queue in the
    backlog and are served one at a time, in order. Each session first waits out its telnet negotiation window
    (RASession::Start), whether or not the client is still there, before its Username prompt. A port probe that
    connected and left still costs that wait, ahead of whoever queued behind it. The port listens only from the world's
    start (`listen`) to its stop (`close`). Commands go to dungeon-clear.

    The accept polls, so `close` can end it: on Linux a socket closed under a thread blocked in accept() keeps
    listening until that accept returns."""

    def __init__(self, dc, negotiation_s=0.2):
        self.dc, self.negotiation_s = dc, negotiation_s
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.closing = threading.Event()
        self.thread = None

    def listen(self):
        if self.thread is not None:  # review M5 on #721: close() ends the socket for good
            raise RuntimeError("OneSessionRa serves one boot: make another for the next")
        self.sock.listen(128)
        self.sock.settimeout(0.05)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def close(self):
        self.closing.set()
        if self.thread is not None:
            self.thread.join(10)
        self.sock.close()

    def _serve(self):
        while not self.closing.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            conn.settimeout(None)
            with conn:
                time.sleep(self.negotiation_s)
                try:
                    self._session(conn)
                except OSError:
                    pass

    def _session(self, conn):
        f = conn.makefile("rb")
        conn.sendall(b"Username: ")
        if not f.readline():
            return
        conn.sendall(b"Password: ")
        if not f.readline():
            return
        conn.sendall(b"motd\r\nAC>")
        for line in f:
            conn.sendall(f"{self.dc.command(line.strip().decode())}\r\nAC>".encode())


class Killed(BaseException):
    """A hard kill of the runner: nothing after it is the runner's own doing."""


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
                               stim_kind="dojo-brc-stim", xp_lines=self.xp_lines, judge=self.judge,
                               cleared=self.cleared)
        self.running = False
        self.dc = FakeDc(self)
        self.calls = []
        self.live = []  # the live realm's answers, in order; None (empty) once they run out
        self.ra_calls, self.ra_refused = 0, set()  # RA connects counted; those in ra_refused find the world dead
        self.ra_sessions = []  # each RA session's commands, in order
        self.pool = {c: 3 for c in sets.CLASSES}
        self.clock = Clock()
        self.ra_open, self.ra_held_at_sleep = 0, []  # RA sessions open now; how many were open at each poll
        # RaHeld is process-wide (review M6 on #721): each test starts with no session held and no probe counted.
        sets.world.RaHeld.sessions = sets.world.RaHeld.probes = 0
        self.addCleanup(setattr, sets.world.RaHeld, "probes", 0)
        self.clock.on_sleep = lambda: (self.ra_held_at_sleep.append(self.ra_open), self.dc.tick())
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
            accounts=patch.object(sets.provision, "ensure_accounts", side_effect=self.accounts),
            time=patch.object(sets, "time", self.clock))
        for p in patches.values():
            p.start()
        self.patches = patches
        self.addCleanup(patch.stopall)

    def log(self, name, *lines):
        with (self.logs / name).open("a", encoding="utf-8") as f:
            f.writelines(line + "\n" for line in lines)

    def xp_lines(self, runs, cap):
        return [f"xp runs={len(runs)} cap={cap}"], ""

    @staticmethod
    def cleared(run):
        return not run.manual and not run.crashed and run.record["bossesKilled"] == 5

    def judge(self, a, b, stimuli, boots, load_ids):
        self.judged.append(dict(a=a, b=b, stimuli=stimuli, boots=boots, ids=load_ids))
        return [gates.Gate("G1", "pass", "x")]

    def start(self, layout, log=print):
        self.calls.append(("start",))
        self.running = True
        self.dc.force = None  # a new world: no force pending, and no plan of the last one is still running
        for p in self.dc.plans.values():
            p["done"] = p["ended"] = True
        for name in ("Server.log", "Errors.log", "DungeonClear.log"):
            (self.logs / name).write_text("", encoding="utf-8")
        self.log("Server.log", "Using configuration file worldserver.conf", READY)
        self.log("Errors.log", "Table `creature` has creature (GUID: 7) with wrong map")

    def stop(self, layout, log=print):
        self.calls.append(("stop",))
        self.running = False

    def accounts(self, layout, fixture_account, log=print):
        self.calls.append(("accounts", fixture_account, self.running))
        return {"DOJOADMIN": 1, fixture_account: 27}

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
        self.ra_calls += 1
        if self.ra_calls in self.ra_refused:  # the world died: its RA port refuses the connect
            self.running = False
            raise ConnectionRefusedError(10061, "No connection could be made")
        dc, test = self.dc, self

        class Session:  # one RA session: the commands sent in it, in order (ra_sessions)
            def __init__(self_inner):
                self_inner.sent = []
                test.ra_sessions.append(self_inner.sent)

            def command(self_inner, text):
                self_inner.sent.append(text)
                return dc.command(text)

        class Ctx:
            def __enter__(self_inner):
                test.ra_open += 1
                return Session()

            def __exit__(self_inner, *exc):
                test.ra_open -= 1
                return False
        return Ctx()

    def run_sets(self, **kw):
        report = sets.run(self.layout, self.table, log=lambda _: None, **kw)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t for t in self.dc.sent if t.startswith(".dc test plan start ")]

    def tjs(self, **kw):
        """The runner over TJS's two sets and forces, with its four files staged: the two install_cata slugs (the
        fixture's) and the two layers, positional DBC rows among them."""
        for slug, sql in (("jade-serpent-960", GEO_SQL), ("jade-serpent-spells", SPELLS_SQL)):
            (self.root / "data/sql" / f"{slug}.sql").write_text(sql, encoding="utf-8", newline="\n")
        self.table = dataclasses.replace(self.table, key="tjs", label="TJS", specs=sets.TJS.specs, xp_lines=None,
                                         variants=sets.TJS.variants, layers=sets.TJS.layers,
                                         world_rows=sets.TJS.world_rows, **kw)
        patch.object(sets, "missing_world_rows", return_value=[]).start()
        return self.table

    def forces_and_starts(self):
        return [t for t in self.dc.sent if t.startswith((".dojo tjs force ", ".dc test plan start "))]

    def test_tjs_forces_each_seed_s_variant_before_its_plan(self):
        """D3 (PM 2026-12-23): set A forces the suns in seeds 1-5 and the trial in 6-10, set B alternates from the
        suns; each force is sent, and answered exactly, before its seed's plan, and its run's instance takes it."""
        self.tjs()
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        want = []
        for spec in sets.TJS.specs:
            for seed in spec.seeds():
                want += [f".dojo tjs force {sets.TJS.variants(spec, seed)}", spec.command("tjs", seed)]
        self.assertEqual(self.forces_and_starts(), want)
        self.assertEqual([p["forced"] for p in self.dc.plans.values()], TJS_WORDS)

    def test_a_force_not_answered_exactly_stops_the_sets_before_its_plan(self):
        """D3: a refused force, or any other answer (an observer not built in), stops the sets with no plan sent."""
        for setting, code in (("force_refuse", "refused bad_force"),
                              ("force_garbled", "an unexpected answer (24 chars)"), ("force_other", "answered trial")):
            with self.subTest(setting=setting):
                self.setUp()
                self.tjs()
                if setting == "force_garbled":
                    self.dc.command = lambda text, inner=self.dc.command: (
                        "There is no such command" if text.startswith(".dojo tjs force ") else inner(text))
                else:
                    setattr(self.dc, setting, True)
                report = self.run_sets()
                self.assertFalse(report["ok"])
                self.assertIn("TJS set A seed 1", report["error"])
                self.assertIn("dojo tjs force: suns", report["error"])
                self.assertIn(code, report["error"])
                self.assertNotIn("no such command", report["error"])
                self.assertEqual(self.starts(), [])

    def test_a_plan_that_never_launched_clears_its_force_and_logs_it_before_the_seed_runs_again(self):
        """D3 and Q-D3: a setup fault leaves its force pending in a living world; `.dojo tjs force clear` must answer
        `cleared`, the clear is logged, and the seed's rerun forces again."""
        self.tjs()
        self.dc.refuse = {1: 1}
        logged = []
        report = sets.run(self.layout, self.table, log=logged.append)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.forces_and_starts()[:6], [
            ".dojo tjs force suns", sets.TJS.specs[0].command("tjs", 1), ".dojo tjs force clear",
            ".dojo tjs force suns", sets.TJS.specs[0].command("tjs", 1), ".dojo tjs force suns"])
        self.assertEqual(sum("force clear" in t for t in self.dc.sent), 1)
        self.assertTrue(any("TJS set A seed 1: cleared the pending force" in line for line in logged), logged)
        self.assertEqual(report["faults"], 1)
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([(f["seed"], f["variant"], f["force"]) for f in state["faults"]], [(1, "suns", "cleared")])

    def test_a_clear_not_answered_cleared_stops_the_sets(self):
        self.tjs()
        self.dc.refuse = {1: 1}
        self.dc.clear_garbled = True
        report = self.run_sets()
        self.assertFalse(report["ok"])
        self.assertIn("force clear", report["error"])
        self.assertIn("an unexpected answer (24 chars)", report["error"])
        self.assertEqual(len(self.starts()), 1)

    def test_a_world_that_dies_at_the_clear_boots_again_as_brc_and_tott_do(self):
        """#723 r1 M6 and r2 M1: the world down between the running check and the clear holds no force, whether RA
        drops mid-clear or the connect is refused: the session ends, the next boot runs the seed again, and the fault
        says why no clear came."""
        for how in ("RA drops mid-clear", "the connect is refused"):
            with self.subTest(how=how):
                self.setUp()
                self.tjs()
                self.dc.refuse = {1: 1}
                if how == "RA drops mid-clear":
                    self.dc.clear_kills = True
                else:
                    self.ra_refused = {3}  # seed 1's force, plan and clear each open their own session (#721)
                report = self.run_sets()
                self.assertTrue(report["ok"], report)
                self.assertEqual([c[0] for c in self.calls].count("start"), 2)
                self.assertEqual(len(self.starts()), 16)
                state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
                self.assertEqual([(f["seed"], f["force"]) for f in state["faults"]], [(1, "world down")])

    def test_a_world_that_went_down_before_the_launch_needs_no_clear(self):
        """A new world holds no force: the seed's rerun in it forces again, with no clear sent to either world."""
        self.tjs()
        self.dc.die = {1: 1}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertFalse(any("force clear" in t for t in self.dc.sent))
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([(f["seed"], f["force"]) for f in state["faults"]], [(1, "world down")])
        self.assertEqual(self.forces_and_starts()[:4], [
            ".dojo tjs force suns", sets.TJS.specs[0].command("tjs", 1),
            ".dojo tjs force suns", sets.TJS.specs[0].command("tjs", 1)])

    def test_tjs_s_two_sets_build_no_xp_stimuli(self):
        """D2: with no S5 set and no xp_lines, the judge gets A and B and no `xp` stimuli; G10 is set A's own."""
        self.tjs()
        report = self.run_sets()
        [judged] = self.judged
        self.assertEqual((len(judged["a"]), len(judged["b"])), (10, 5))
        self.assertNotIn("xp", judged["stimuli"])
        self.assertEqual(report["xp"], "no S5: G10 reads set A's own dojo_tjs_xp lines")

    def test_each_tjs_seed_keeps_its_planned_variant_in_state(self):
        """#723 r1 M5 (design D4): the variant the runner forced, kept with each seed; BRC's runs carry none."""
        self.tjs()
        report = self.run_sets()
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([(r["set"], r["seed"], r["variant"]) for r in state["runs"]],
                         [(spec.name, seed, sets.TJS.variants(spec, seed)) for spec in sets.TJS.specs
                          for seed in spec.seeds()])

    def test_brc_s_state_is_as_before(self):
        report = self.run_sets()
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertFalse(any("variant" in r for r in state["runs"]))
        self.assertEqual((self.judged[0]["stimuli"]["xp"], report["xp"]), (["xp runs=1 cap=90"], ""))

    def test_a_set_the_table_does_not_hold_is_refused(self):
        self.tjs()
        with self.assertRaises(LayoutError) as caught:
            sets.run(self.layout, self.table, only=("S5",), log=lambda _: None)
        self.assertIn("S5", str(caught.exception))
        self.assertEqual(self.calls, [])

    def test_a_tjs_record_of_another_comp_seed_is_refused(self):
        """M11 (forward, D): the record must be the seed's run."""
        self.tjs()
        self.dc.wrong = {3: 99}
        report = self.run_sets()
        self.assertFalse(report["ok"])
        self.assertIn("compSeed 99", report["error"])

    def test_g1_reads_the_layers_through_its_id_tables_and_the_instance_script_of_their_update(self):
        """Q-D2 and D8 (PM 2026-12-23): G1's ids come from all four files; the layers are fingerprinted with the slugs,
        and the dojo world is checked for their rows too."""
        self.tjs()
        seen = []
        with patch.object(sets, "missing_rows", side_effect=lambda layout, sources: seen.append(sources) or {}):
            report = self.run_sets()
        self.assertTrue(report["ok"], report)
        [judged] = self.judged
        self.assertIn(106105, judged["ids"].spells)
        self.assertIn(1645001, judged["ids"].guids)
        self.assertIn("instance_temple_of_the_jade_serpent", judged["ids"].scripts)
        self.assertEqual(set(report["sql"]), {"test-dungeon.sql", "test-dungeon-creatures.sql", "jade-serpent-960.sql",
                                              "jade-serpent-spells.sql"})
        self.assertIn(106105, seen[0][("spell_dbc", "ID")])
        self.assertEqual(sets.rejudge(self.layout, self.table, Path(report["out"]))["gates"], report["gates"])

    def test_a_missing_layer_file_or_rows_are_refused_before_any_boot(self):
        """D6: the spell layer (and the map layer) is refused when its file is gone or the dojo world lacks its rows."""
        self.tjs()
        with patch.object(sets, "missing_rows", return_value={"spells": 1}):
            with self.assertRaises(LayoutError) as caught:
                sets.run(self.layout, self.table, log=lambda _: None)
        self.assertIn("lacks rows", str(caught.exception))
        (self.root / "data/sql/jade-serpent-spells.sql").unlink()
        with self.assertRaises(LayoutError) as caught:
            sets.run(self.layout, self.table, log=lambda _: None)
        self.assertIn("no --sql-out file for jade-serpent-spells", str(caught.exception))
        self.assertEqual([c for c in self.calls if c[0] == "start"], [])

    def test_the_refusal_names_each_missing_layer_file(self):
        """#723 r1 M2: D6's own path, for either layer."""
        self.tjs()
        self.assertIsNone(sets.refusal(self.layout, self.table))
        for slug in ("jade-serpent-spells", "jade-serpent-960"):
            with self.subTest(slug=slug):
                path = self.root / "data/sql" / f"{slug}.sql"
                saved = path.read_bytes()
                path.unlink()
                self.assertIn(f"no --sql-out file for {slug}", sets.refusal(self.layout, self.table))
                path.write_bytes(saved)

    def test_a_dojo_world_without_the_map_layer_s_rows_is_refused_before_any_boot(self):
        """#723 r1 M1: jade-serpent-960 names no G1 number, so its rows are asked for by themselves: map_dbc 960 and
        instance_template 960 with the instance script its UPDATE sets."""
        self.tjs()
        with patch.object(sets, "missing_world_rows", return_value=["map_dbc ID=960"]) as asked:
            with self.assertRaises(LayoutError) as caught:
                sets.run(self.layout, self.table, log=lambda _: None)
        asked.assert_called_once_with(self.layout, sets.TJS.world_rows)
        self.assertIn("map_dbc ID=960", str(caught.exception))
        self.assertEqual([c for c in self.calls if c[0] == "start"], [])

    def test_a_changed_layer_refuses_a_resume(self):
        self.tjs()
        self.live = [None, "owner online"]
        report = self.run_sets()
        self.assertEqual(report["paused"], "owner online")
        (self.root / "data/sql/jade-serpent-960.sql").write_text(GEO_SQL + GEO_SQL, encoding="utf-8")
        with self.assertRaises(LayoutError) as caught:
            sets.run(self.layout, self.table, resume=Path(report["out"]), log=lambda _: None)
        self.assertIn("changed", str(caught.exception))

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
        self.assertEqual([c[0] for c in self.calls],
                         ["presence", "accounts", "start"] + ["presence"] * 6 + ["stop", "logs"])

    def test_no_ra_session_is_held_across_a_poll(self):
        # The core serves RA one session at a time: a session held through the polls queues every other connection.
        self.dc.slow = {1: 4}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertTrue(self.ra_held_at_sleep)
        self.assertEqual(max(self.ra_held_at_sleep), 0)

    def test_tjs_s_forces_and_clear_each_open_their_own_ra_session_and_none_is_held_across_a_poll(self):
        """#723 on #721: the variant force, the plan and the clear of a force no instance took each go in an RA session
        of their own, one command long, and no session is open at any poll."""
        self.tjs()
        self.dc.refuse = {1: 1}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertTrue(self.ra_held_at_sleep)
        self.assertEqual(max(self.ra_held_at_sleep), 0)
        self.assertEqual({len(sent) for sent in self.ra_sessions}, {1})
        plan = sets.TJS.specs[0].command("tjs", 1)  # seed 1 again, on the same world
        self.assertEqual([sent[0] for sent in self.ra_sessions[:5]],
                         [".dojo tjs force suns", plan, ".dojo tjs force clear", ".dojo tjs force suns", plan])

    def test_a_twenty_minute_run_leaves_the_next_seed_s_ra_greeting_under_5_s(self):
        # Sets 20261223_040753: a 1059 s run's port probes queued behind its held RA session, and the next seed's
        # connection timed out behind them. Here: the real world.running and world.ra against the one-session acceptor.
        server = OneSessionRa(self.dc)
        self.addCleanup(server.close)
        self.patches["running"].stop()
        self.patches["ra"].stop()
        self.layout.ports = {"ra": server.port}
        real_ra, greetings = sets.world.ra, []

        def timed_ra(layout):
            began = time.perf_counter()
            client = real_ra(layout)
            greetings.append(time.perf_counter() - began)
            return client

        def start(layout, log=print):
            self.start(layout, log)
            server.listen()

        def stop(layout, log=print):
            self.stop(layout, log)
            server.close()

        patch.object(sets.world, "ra", side_effect=timed_ra).start()
        patch.object(sets.world, "start", side_effect=start).start()
        patch.object(sets.world, "stop", side_effect=stop).start()
        patch.object(sets.world, "ra_credentials", return_value=("DOJOADMIN", "PW")).start()
        patch.object(sets.world, "pid", return_value=4242).start()
        patch.object(sets.world.mysql, "pid_alive", side_effect=lambda pid: self.running and pid == 4242).start()
        self.dc.slow = {1: int(20 * 60 / sets.POLL_S)}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(self.starts()), 6)
        self.assertLess(max(greetings), 5.0)

    def test_an_ra_timeout_after_probes_behind_a_held_session_is_named_ra_backlog(self):
        self.addCleanup(setattr, sets.world.RaHeld, "probes", 0)
        seen = []

        def ra(layout):
            seen.append(layout)
            if len(seen) == 3:
                sets.world.RaHeld.probes = 7
                raise TimeoutError("timed out")
            return self.ra(layout)
        self.patches["ra"].stop()
        patch.object(sets.world, "ra", side_effect=ra).start()
        report = self.run_sets()
        self.assertFalse(report["ok"])
        self.assertTrue(report["error"].startswith("RA backlog: timed out"), report["error"])
        self.assertIn("7", report["error"])

    def test_an_ra_timeout_with_no_probes_behind_a_held_session_keeps_its_own_words(self):
        seen = []

        def ra(layout):
            seen.append(layout)
            if len(seen) == 3:
                raise TimeoutError("timed out")
            return self.ra(layout)
        self.patches["ra"].stop()
        patch.object(sets.world, "ra", side_effect=ra).start()
        report = self.run_sets()
        self.assertEqual(report["error"], "timed out")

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

    def test_the_driver_account_is_ensured_with_the_world_stopped_before_each_boot_resumes_included(self):
        # A stim's fixture restore puts back an auth schema without it, and the native driver's own account creation
        # is an async write whose lookup can fail.
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        self.assertEqual(report["paused"], "owner online")
        self.run_sets(resume=Path(report["out"]))
        ensured = [c for c in self.calls if c[0] == "accounts"]
        self.assertEqual(ensured, [("accounts", "DOJODRIVER", False)] * 2)
        for i, call in enumerate(self.calls):
            if call == ("start",):
                self.assertEqual(self.calls[i - 1], ("accounts", "DOJODRIVER", False), self.calls)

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

    PARTIAL = [dict(name="G1", verdict="partial", detail="partial run: no gate verdict")]

    def state_of(self, report):
        return json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))

    def test_seeds_runs_each_named_set_s_first_seeds_and_no_gate_gives_a_verdict(self):
        """PM 2026-12-22 (BRC round 0): a --seeds run is partial in its state and its report, and every gate says so,
        not a quiet no data, even where the judge would have passed it."""
        report = self.run_sets(seeds={"A": 2, "B": 1})
        self.assertEqual([t.split()[-1] for t in self.starts()], ["seed=1", "seed=2", "seed=11"])
        self.assertEqual(report["left"], {})
        self.assertEqual(report["partial"], {"A": 2, "B": 1})
        self.assertEqual(self.state_of(report)["partial"], {"A": 2, "B": 1})
        self.assertEqual(report["gates"], self.PARTIAL)
        self.assertFalse(report["ok"])
        self.assertEqual([r.record["compSeed"] for r in self.judged[0]["a"]], [1, 2])

    def test_a_partial_run_resumes_with_its_own_seeds_and_says_partial_while_paused(self):
        self.live = [None, "owner online"]
        report = self.run_sets(seeds={"A": 2, "B": 1})
        self.assertEqual(report["paused"], "owner online")
        self.assertEqual(report["left"], {"A": 1, "B": 1})
        self.assertEqual(report["partial"], {"A": 2, "B": 1})
        out = Path(report["out"])
        for seeds in ({"A": 3}, {"A": 2}):
            with self.subTest(seeds=seeds), self.assertRaises(LayoutError):
                sets.run(self.layout, self.table, resume=out, seeds=seeds, log=lambda _: None)
        with self.assertRaises(LayoutError):
            sets.run(self.layout, self.table, resume=out, only=("A",), log=lambda _: None)
        report = self.run_sets(resume=out)
        self.assertEqual([t.split()[-1] for t in self.starts()], ["seed=1", "seed=2", "seed=11"])
        self.assertEqual(report["gates"], self.PARTIAL)
        self.assertEqual(report["partial"], {"A": 2, "B": 1})
        self.assertEqual(self.run_sets(resume=out, seeds={"A": 2, "B": 1})["gates"], self.PARTIAL)

    def test_a_full_run_never_resumes_as_a_partial_one(self):
        self.live = [None, "owner online"]
        out = Path(self.run_sets()["out"])
        with self.assertRaises(LayoutError):
            sets.run(self.layout, self.table, resume=out, seeds={"A": 1}, log=lambda _: None)
        self.assertNotIn("partial", self.state_of(dict(out=str(out))))

    def test_a_partial_run_judged_again_is_still_partial(self):
        report = self.run_sets(seeds={"S5": 1})
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(again["gates"], self.PARTIAL)
        self.assertEqual(again["partial"], {"S5": 1})
        self.assertFalse(again["ok"])
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["partial"], {"S5": 1})

    def test_seeds_outside_a_set_s_count_or_beside_only_are_refused_before_any_change(self):
        for kw in (dict(seeds={"C": 1}), dict(seeds={"A": 0}), dict(seeds={"A": 4}), dict(seeds={}),
                   dict(seeds={"A": 1}, only=("A",))):
            with self.subTest(**kw), self.assertRaises(LayoutError):
                sets.run(self.layout, self.table, log=lambda _: None, **kw)
        self.assertEqual(self.calls, [])
        self.assertEqual(list((self.root / "data/runs").iterdir()), [])

    def test_a_finished_run_is_judged_again_from_its_directory_alone(self):
        report = self.run_sets()
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(again["gates"], report["gates"])
        self.assertEqual(len(self.judged), 2)
        self.assertEqual([r.record["compSeed"] for r in self.judged[1]["a"]], [1, 2, 3])

    def stim(self, stamp, name, source="abc", kind="dojo-brc-stim", stimuli=None, **extra):
        d = self.root / "data/runs" / f"{stamp}-brc-stim-{name}"
        d.mkdir()
        stimuli = stimuli or [dict(name="wipe", observation=dict(lines=[f"wipe from {name}"]))]
        (d / "report.json").write_text(json.dumps(dict(kind=kind, source=dict(source=source), stimuli=stimuli,
                                                       **extra)), encoding="utf-8")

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
        self.assertFalse(json.loads((out / "state.json").read_text(encoding="utf-8"))["sessions"][0]["booted"])
        report = self.run_sets(resume=out)
        boots = self.judged[0]["boots"]
        self.assertEqual(len(boots), 1)
        self.assertEqual(boots[0].lines, ("Using configuration file worldserver.conf", READY))
        self.assertEqual(report["not_booted"], 1)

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


    def run_killed(self, when):
        """Run until `when()` holds after a status poll, then die as a hard kill does: state.json as it stood then,
        no log kept, and the world stopped by hand."""
        snap = {}

        def poll():
            self.dc.tick()
            if when():
                [out] = [d for d in (self.root / "data/runs").iterdir() if "-brc-sets-" in d.name]
                snap["out"], snap["state"] = out, (out / "state.json").read_bytes()
                raise Killed()
        self.clock.on_sleep = poll
        with self.assertRaises(Killed):
            sets.run(self.layout, self.table, log=lambda _: None)
        self.clock.on_sleep = lambda: self.dc.tick()
        out = snap["out"]
        (out / "state.json").write_bytes(snap["state"])
        for kept in out.glob("s*/*.log"):
            if not kept.name.startswith("boot-"):
                kept.unlink()
        self.running = False
        self.calls.clear()
        return out

    def seeds_started(self):
        return [int(t.split("seed=")[1]) for t in self.starts()]

    # C1: a plan that never launches a run is a setup fault, never a run

    def test_a_plan_that_ends_without_launching_is_a_setup_fault_and_its_seed_runs_again(self):
        self.dc.refuse = {2: 1}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
        self.assertNotIn(".dc test plan stop tp-2", self.dc.sent)
        self.assertLess(self.clock.now - 1000.0, 600)
        [j] = self.judged
        self.assertEqual([(r.record["compSeed"], r.crashed, r.manual) for r in j["a"]],
                         [(1, False, False), (2, False, False), (3, False, False)])
        self.assertEqual((report["faults"], report["crashed"], report["manual"]), (1, 0, 0))

    def test_two_plans_in_a_row_that_never_launch_stop_the_sets_and_leave_the_seed_to_run_again(self):
        self.dc.refuse = {2: 2}
        report = self.run_sets()
        self.assertIn("never launched", report["error"])
        self.assertEqual(self.seeds_started(), [1, 2, 2])
        self.assertFalse(self.running)
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([r["seed"] for r in state["runs"]], [1])
        self.assertEqual([f["seed"] for f in state["faults"]], [2, 2])
        report = self.run_sets(resume=Path(report["out"]))
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started()[3:], [2, 3, 11, 12, 16])

    def test_faults_apart_are_not_in_a_row(self):
        self.dc.refuse = {2: 1, 3: 1}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 3, 11, 12, 16])
        self.assertEqual(report["faults"], 2)

    def test_a_world_that_dies_before_the_launch_is_a_setup_fault_not_a_crashed_run(self):
        self.dc.die = {2: 1}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        self.assertEqual((report["faults"], report["crashed"]), (1, 0))

    def test_a_plan_that_has_not_launched_within_the_launch_wait_is_stopped_and_run_again(self):
        self.dc.idle = {2: 1}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertIn(".dc test plan stop tp-2", self.dc.sent)
        self.assertLess(self.clock.now - 1000.0, sets.HARD_CAP_S)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
        self.assertEqual((report["faults"], report["manual"]), (1, 0))

    def test_no_plan_starts_while_the_last_one_has_not_ended(self):
        self.dc.drain = 3
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.dc.overlaps, 0)

    def test_a_plan_that_never_ends_after_its_record_stops_the_sets(self):
        self.dc.drain = 10 ** 6
        report = self.run_sets()
        self.assertIn("has not ended", report["error"])
        self.assertEqual(self.seeds_started(), [1])
        self.assertEqual(self.dc.overlaps, 0)
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([(r["seed"], r["record"]["compSeed"]) for r in state["runs"]], [(1, 1)])

    # I1: a seed is the sample's once it launched, never before

    def test_a_seed_cut_off_before_its_launch_runs_again_on_resume(self):
        self.dc.idle = {2: 1}
        out = self.run_killed(lambda: self.dc.plans.get("tp-2", {}).get("polls", 0) >= 1)
        report = self.run_sets(resume=out)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
        [j] = self.judged
        self.assertEqual([(r.record["compSeed"], r.crashed) for r in j["a"]], [(1, False), (2, False), (3, False)])
        self.assertEqual(report["faults"], 1)

    def test_a_launched_seed_cut_off_by_a_kill_is_a_crashed_run_on_resume_never_run_again(self):
        self.dc.hang = {2}
        out = self.run_killed(lambda: self.dc.plans.get("tp-2", {}).get("polls", 0) >= 1)
        report = self.run_sets(resume=out)
        self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])
        [j] = self.judged
        self.assertEqual([(r.crashed, r.record is None) for r in j["a"]], [(False, False), (True, True), (False, False)])
        self.assertEqual((report["crashed"], report["faults"]), (1, 0))

    # I3: a session's native logs survive a kill or a failed stop

    def test_a_killed_session_keeps_its_logs_at_resume_before_the_next_boot(self):
        out = self.run_killed(lambda: "tp-3" in self.dc.plans)
        self.run_sets(resume=out)
        self.assertEqual(self.calls[:4],
                         [("logs", "s1"), ("presence", False), ("accounts", "DOJODRIVER", False), ("start",)])
        [j] = self.judged
        self.assertEqual([len(r.lines) for r in j["a"][:2]], [3, 3])

    def test_a_killed_session_never_takes_another_world_s_logs_at_resume(self):
        out = self.run_killed(lambda: "tp-3" in self.dc.plans)
        (self.logs / "Server.log").write_text("Using configuration file other.conf\nanother world\n", encoding="utf-8")
        self.run_sets(resume=out)
        self.assertNotIn(("logs", "s1"), self.calls)
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["sessions"][0]["native_logs_lost"], "Server.log is another world's")

    def test_a_session_whose_stop_fails_still_keeps_its_logs(self):
        stops = [sets.world.WorldError("worldserver did not exit")]

        def stop(layout, log=print):
            self.calls.append(("stop",))
            if stops:
                raise stops.pop()
            self.running = False
        with patch.object(sets.world, "stop", side_effect=stop):
            report = self.run_sets()
        self.assertIn("did not exit", report["shutdown_error"])
        self.assertIn(("logs", "s1"), self.calls)

    def test_a_shutdown_timeout_after_probes_behind_a_held_session_is_named_ra_backlog(self):
        """Review M2 on #721: the stop's own RA timing out is named as the run's error is."""
        def stop(layout, log=print):
            self.calls.append(("stop",))
            sets.world.RaHeld.probes = 4
            raise TimeoutError("timed out")
        with patch.object(sets.world, "stop", side_effect=stop):
            report = self.run_sets()
        self.assertEqual(report["shutdown_error"],
                         "TimeoutError: RA backlog: timed out (4 RA-port probes queued behind a held RA session)")

    def test_a_run_whose_world_did_not_stop_is_never_a_pass(self):
        """Codex P2 on #692: the gates are still judged, but the run is not ok while its world may still be running."""
        def stop(layout, log=print):
            self.calls.append(("stop",))
            raise sets.world.WorldError("worldserver did not exit")
        with patch.object(sets.world, "stop", side_effect=stop):
            report = self.run_sets()
        self.assertEqual(len(self.judged), 1)
        self.assertEqual([g["verdict"] for g in report["gates"]], ["pass"])
        self.assertFalse(report["stopped"])
        self.assertIn("did not exit", report["shutdown_error"])
        self.assertFalse(report["ok"])

    def test_a_run_whose_attempts_could_not_be_settled_is_never_a_pass(self):
        with patch.object(sets, "_settle", side_effect=OSError("disk gone")):
            report = self.run_sets()
        self.assertIn("disk gone", report["settle_error"])
        self.assertFalse(report["ok"])

    # I4: G10 reads S5's xp only from a clear

    def test_s5_s_xp_comes_only_from_a_cleared_run(self):
        self.dc.hang = {16}
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["xp"], [])
        self.assertIn("not a clear", report["xp"])

    def test_s5_s_cleared_run_gives_its_xp(self):
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["xp"], ["xp runs=1 cap=90"])
        self.assertEqual(report["xp"], "")

    # I5: the owner check before a boot has teeth

    def assert_presence_before_each_start(self):
        for i, call in enumerate(self.calls):
            if call == ("start",):
                self.assertEqual(self.calls[i - 2:i], [("presence", False), ("accounts", "DOJODRIVER", False)],
                                 self.calls)

    def test_the_owner_online_at_the_first_boot_starts_nothing(self):
        for answer in ("owner online", "the live realm did not answer for 10 min"):
            with self.subTest(answer=answer):
                self.calls.clear()
                self.dc.sent.clear()
                self.live = [answer]
                report = self.run_sets()
                self.assertEqual(report["paused"], answer)
                self.assertEqual(self.calls, [("presence", False)])
                self.assertEqual(self.starts(), [])
                self.assertEqual(report["left"], {"A": 3, "B": 2, "S5": 1})

    def test_the_owner_online_before_the_reboot_after_a_crash_starts_nothing_more(self):
        self.dc.crash = {2}
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        self.assertEqual(report["paused"], "owner online")
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual(self.seeds_started(), [1, 2])
        self.assert_presence_before_each_start()

    def test_every_boot_follows_an_owner_check_of_its_own(self):
        self.dc.crash = {2, 12}
        self.run_sets()
        self.assertEqual([c[0] for c in self.calls].count("start"), 3)
        self.assert_presence_before_each_start()

    # Minors

    def test_the_boot_log_is_kept_as_it_stood_before_the_first_plan(self):
        """M1: the pool's wait is part of the boot G1 reads."""
        full = dict(self.pool)

        def counted(layout):
            self.log("Server.log", "Loaded 30 add-class characters")
            return full
        with patch.object(sets, "pool_counts", side_effect=counted):
            report = self.run_sets()
        boot = (Path(report["out"]) / "s1" / "boot-Server.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(boot[-1], "Loaded 30 add-class characters")

    def test_the_hard_cap_is_an_hour_from_the_plan(self):
        """M2: a record at 3570 s is the run's own; a plan still running at 3600 s is stopped and marked manual."""
        self.assertEqual(sets.HARD_CAP_S, 3600)
        self.dc.slow = {1: 119, 2: 121}
        stops = []
        command = self.dc.command

        def timed(text):
            if text.startswith(".dc test plan stop "):
                stops.append((text.split()[-1], self.clock.now))
            return command(text)
        self.dc.command = timed
        self.run_sets()
        [j] = self.judged
        self.assertEqual([r.manual for r in j["a"]], [False, True, False])
        self.assertEqual([s[0] for s in stops], ["tp-2"])
        self.assertEqual(stops[0][1] - (1000.0 + 119 * sets.POLL_S), sets.HARD_CAP_S)

    def test_a_record_that_is_not_the_seed_s_run_is_refused(self):
        """M3: the record must be the run the runner asked for: its seed, level and gear."""
        self.dc.wrong = {2: 99}
        report = self.run_sets()
        self.assertIn("compSeed 99", report["error"])
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([r["seed"] for r in state["runs"]], [1])
        self.assertEqual([f["seed"] for f in state["faults"]], [2])

    def test_a_world_that_went_down_between_runs_is_booted_again_at_the_next_seed(self):
        """M4."""
        answers = iter([None, "down"])

        def presence(layout, log=print, label=""):
            self.calls.append(("presence", self.running))
            if next(answers, None) == "down":
                self.running = False
            return None
        with patch.object(sets.presence, "owner_offline", side_effect=presence):
            report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        [j] = self.judged
        self.assertEqual([r.crashed for r in j["a"]], [False, False, False])

    def test_a_save_cut_off_before_it_lands_leaves_the_last_state_whole(self):
        """M5."""
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        before = (out / "state.json").read_bytes()
        with patch.object(sets.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                sets._save(out, dict(json.loads(before), runs=[]))
        self.assertEqual((out / "state.json").read_bytes(), before)

    def test_an_aborted_or_another_kind_s_stim_report_is_passed_over(self):
        """M6."""
        self.stim("20261222_090000", "complete")
        self.stim("20261222_100000", "aborted", error="worldserver exited")
        self.stim("20261222_110000", "other-kind", kind="dojo-tott-stim")
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["wipe"], ["wipe from complete"])
        self.assertEqual(report["stimuli_report"], "20261222_090000-brc-stim-complete")

    # review r2 of #692
    def test_a_record_that_lands_between_the_record_read_and_the_log_read_is_never_lost(self):
        """N1: dungeon-clear writes the record, then END; both land after a poll read no record and before it read the
        log. A crashed seed is never run again, so this clear must not be lost."""
        self.dc.hang = {2}
        real = sets.plan_events

        def events(paths, plan):
            p = self.dc.plans.get(plan)
            if plan == "tp-2" and p and not p["done"] and p["polls"] >= 2:
                self.dc.finish(plan)
            return real(paths, plan)
        with patch.object(sets, "plan_events", side_effect=events):
            report = self.run_sets()
        self.assertTrue(report["ok"], report)
        [j] = self.judged
        self.assertEqual([(r.crashed, r.record["compSeed"]) for r in j["a"]], [(False, 1), (False, 2), (False, 3)])
        self.assertEqual(report["crashed"], 0)

    def test_a_stopped_run_s_record_that_lands_between_the_two_reads_is_never_lost(self):
        """N1, the stop path: the record and END of a run stopped at the cap land between its two reads."""
        self.dc.hang, self.dc.slow_stop = {2}, {"tp-2"}
        real = sets.plan_events

        def events(paths, plan):
            p = self.dc.plans.get(plan)
            if plan == "tp-2" and p and not p["done"] and ".dc test plan stop tp-2" in self.dc.sent:
                self.dc.finish(plan, stopped=True)
            return real(paths, plan)
        with patch.object(sets, "plan_events", side_effect=events):
            report = self.run_sets()
        [j] = self.judged
        self.assertEqual([(r.manual, r.crashed) for r in j["a"]], [(False, False), (True, False), (False, False)])
        self.assertEqual((report["manual"], report["crashed"]), (1, 0))

    def test_a_cut_off_run_s_record_that_lands_just_after_its_read_at_resume_is_never_lost(self):
        """N1, the settle: the runner died after the launch; at resume the record lands just after the first read."""
        self.dc.hang = {2}
        out = self.run_killed(lambda: "tp-2" in self.dc.plans and self.dc.plans["tp-2"]["polls"] >= 2)
        self.assertEqual([r["seed"] for r in json.loads((out / "state.json").read_text())["runs"]], [1, 2])
        real, landed = sets.find_record, []

        def find(layout, plan):
            got = real(layout, plan)
            if plan == "tp-2" and not landed:
                landed.append(plan)
                self.dc.finish(plan)
            return got
        with patch.object(sets, "find_record", side_effect=find):
            report = self.run_sets(resume=out)
        self.assertEqual(landed, ["tp-2"])
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["crashed"], 0)
        self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])

    def test_the_launch_wait_is_dungeon_clear_s_longest_driver_wait(self):
        """N2: dungeon-clear's driver wait is 120 s by default and at most 600 s (DcSettingsRegistry.h); a driver that
        is not ready ends the plan, which the runner sees at once. The wait only bounds a plan that hangs with no END."""
        self.assertEqual(sets.LAUNCH_WAIT_S, 600)

    def test_a_launch_after_dungeon_clear_s_default_driver_wait_is_not_stopped(self):
        """N2: the launch comes at about 150 s, past dc's default 120 s driver wait."""
        self.dc.late = {2: 5}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertNotIn(".dc test plan stop tp-2", self.dc.sent)
        self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])
        self.assertEqual((report["faults"], report["manual"]), (0, 0))

    def test_a_stim_report_that_did_not_finish_cleanly_is_passed_over(self):
        """N3: stim.passed's error keys each mark a report that did not finish cleanly."""
        self.stim("20261222_090000", "complete")
        self.stim("20261222_100000", "verdict", verdict_error="KeyError: G8")
        self.stim("20261222_110000", "logs", logs_error="OSError: Server.log")
        self.stim("20261222_120000", "shutdown", shutdown_error="WorldError: did not exit")
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["wipe"], ["wipe from complete"])
        self.assertEqual(report["stimuli_report"], "20261222_090000-brc-stim-complete")

    def test_a_stim_report_whose_own_gates_failed_is_still_the_newest_of_its_build(self):
        """N3: a failed verdict is an observation. Reaching past it for an older report would loosen G8, G9 and G11."""
        self.stim("20261222_090000", "older")
        self.stim("20261222_100000", "failed", ok=False, gates=[dict(name="G8", verdict="fail")])
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["wipe"], ["wipe from failed"])
        self.assertEqual(report["stimuli_report"], "20261222_100000-brc-stim-failed")

    def test_s5_s_cleared_xp_overrides_a_stim_report_s_own_xp(self):
        self.stim("20261222_100000", "with-xp", stimuli=[
            dict(name="wipe", observation=dict(lines=["wipe from with-xp"])),
            dict(name="xp", observation=dict(lines=["xp from the stim run"]))])
        self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["xp"], ["xp runs=1 cap=90"])
        self.assertEqual(j["stimuli"]["wipe"], ["wipe from with-xp"])

    def test_a_stim_report_s_own_xp_never_stands_in_for_an_s5_that_did_not_clear(self):
        self.stim("20261222_100000", "with-xp", stimuli=[
            dict(name="xp", observation=dict(lines=["xp from the stim run"]))])
        self.dc.crash = {16}
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["xp"], [])
        self.assertEqual(report["xp"], "S5's run was not a clear")

    def test_the_owner_online_after_the_last_seed_is_no_pause(self):
        """M7."""
        self.live = [None] * 6 + ["owner online"]
        report = self.run_sets()
        self.assertIsNone(report["paused"])
        self.assertTrue(report["ok"], report)

    def test_judging_an_unfinished_run_is_refused_and_keeps_its_report(self):
        """M10."""
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        before = (out / "report.json").read_bytes()
        with self.assertRaises(LayoutError):
            sets.rejudge(self.layout, self.table, out)
        self.assertEqual((out / "report.json").read_bytes(), before)

    def test_changed_sql_out_files_are_refused_on_resume_and_on_judging_again(self):
        """M11."""
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        (self.root / "data/sql/test-dungeon.sql").write_text(SQL + SQL, encoding="utf-8")
        with self.assertRaises(LayoutError):
            sets.run(self.layout, self.table, resume=out, log=lambda _: None)
        (self.root / "data/sql/test-dungeon.sql").write_text(SQL, encoding="utf-8")
        report = self.run_sets(resume=out)
        (self.root / "data/sql/test-dungeon.sql").write_text(SQL + SQL, encoding="utf-8")
        with self.assertRaises(LayoutError):
            sets.rejudge(self.layout, self.table, Path(report["out"]))

    def test_a_redirected_dungeon_clear_ledger_is_refused_before_any_change(self):
        """M12: records or plan summaries written elsewhere would never be found."""
        for name in ("DC_TESTRUNS_FILE", "DC_TESTPLANS_FILE"):
            with self.subTest(name=name), patch.dict(os.environ, {name: "elsewhere.jsonl"}):
                with self.assertRaises(LayoutError):
                    sets.run(self.layout, self.table, log=lambda _: None)
        self.assertEqual(self.calls, [])

    # The Stonecore's shape (PM, #733 follow-up): S5's runs go to the judge as a set of their own, G10 reading their
    # clear, with C8's installed item ids read from the dojo world once and kept with their provenance.

    def stonecore(self, **kw):
        """The runner over a table of the Stonecore's shape: three sets, S5's runs to the judge, no xp_lines, its loot
        ids read through installed_items (two of three installed)."""
        self.items_read, self.installed = [], frozenset({55792, 55793})

        def read(layout, asked):
            self.items_read.append(tuple(asked))
            return self.installed
        patch.object(sets, "installed_items", side_effect=read).start()
        self.layout.instance, self.layout.schemas = "dojo-test", {"world": "dojo_world"}
        self.table = dataclasses.replace(self.table, key="sc", label="Stonecore", token="stonecore", xp_lines=None,
                                         s5_runs=True, item_ids=(55794, 55792, 55793), judge=self.judge_s5, **kw)

    def judge_s5(self, a, b, s5, stimuli, boots, load_ids, items):
        self.judged.append(dict(a=a, b=b, s5=s5, stimuli=stimuli, boots=boots, ids=load_ids, items=items))
        return [gates.Gate("G1", "pass", "x")]

    def state(self, report):
        return json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))

    def stim_sc(self, stamp, name):
        """A stim report the Stonecore's table finds: its key in the directory, its kind and this build's source."""
        d = self.root / "data/runs" / f"{stamp}-sc-stim-{name}"
        d.mkdir()
        (d / "report.json").write_text(json.dumps(dict(
            kind=self.table.stim_kind, source=dict(source="abc"),
            stimuli=[dict(name="softlock", observation=dict(lines=[f"softlock from {name}"]))])), encoding="utf-8")

    def stored_items(self, report, change):
        """state.json's stored item read rewritten by `change`, as a hand edit or a partial restore leaves it."""
        state = self.state(report)
        state["judged_with"]["items"] = change(state["judged_with"]["items"])
        (Path(report["out"]) / "state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")

    def rejudge_refused(self, report, pattern):
        """Judging again refused by name: the judge not called, nothing read again, report.json as it was."""
        out = Path(report["out"])
        before = (out / "report.json").read_text(encoding="utf-8")
        judged, read = len(self.judged), list(self.items_read)
        with self.assertRaisesRegex(LayoutError, pattern):
            sets.rejudge(self.layout, self.table, out)
        self.assertEqual(len(self.judged), judged)
        self.assertEqual(self.items_read, read)
        self.assertEqual((out / "report.json").read_text(encoding="utf-8"), before)

    def test_s5_s_runs_go_to_the_judge_as_their_own_set_with_the_installed_items(self):
        self.stonecore()
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual([r.record["compSeed"] for r in j["a"]], [1, 2, 3])
        self.assertEqual([r.record["compSeed"] for r in j["b"]], [11, 12])
        self.assertEqual([r.record["compSeed"] for r in j["s5"]], [16])
        self.assertNotIn("xp", j["stimuli"])
        self.assertEqual(j["items"], frozenset({55792, 55793}))
        self.assertEqual(self.items_read, [(55792, 55793, 55794)])
        self.assertEqual(report["items"], dict(realm="dojo-test", db="dojo_world", read_at="20261222_120000",
                                               asked=3, read=2, reused=False))
        self.assertTrue(report["ok"])
        self.assertEqual(self.state(report)["realm"], "dojo-test")  # M1: the realm C8 may read, kept at creation

    def test_the_judge_gets_all_seven_arguments_in_their_places(self):
        """#735 r1 I2: A, B, S5, stimuli, boots, load_ids and items by position, each told from every other, so any
        swap fails: a stim report really written, a boot's READY line, the staged rows' guids."""
        self.stonecore()
        self.stim_sc("20261222_100000", "first")
        calls = []

        def judge(*args, **kw):
            calls.append((args, kw))
            return [gates.Gate("G1", "pass", "x")]
        self.table = dataclasses.replace(self.table, judge=judge)
        self.run_sets()
        [(args, kw)] = calls
        self.assertEqual(kw, {})
        self.assertEqual(len(args), 7)
        a, b, s5, stimuli, boots, load_ids, items = args
        self.assertEqual([r.record["compSeed"] for r in a], [1, 2, 3])
        self.assertEqual([r.record["compSeed"] for r in b], [11, 12])
        self.assertEqual([r.record["compSeed"] for r in s5], [16])
        self.assertEqual(stimuli, {"softlock": ["softlock from first"]})
        self.assertIsInstance(boots, tuple)
        self.assertTrue(boots and all(isinstance(boot, gates.Boot) for boot in boots))
        self.assertEqual(boots[0].lines, ("Using configuration file worldserver.conf", READY))
        self.assertEqual(load_ids.guids, frozenset({1645001}))
        self.assertEqual(items, frozenset({55792, 55793}))

    def test_the_plans_start_under_dungeon_clear_s_own_token(self):
        self.stonecore()
        self.run_sets()
        self.assertEqual(len(self.starts()), 6)
        self.assertTrue(all(t.startswith(".dc test plan start stonecore total=1 ") for t in self.starts()),
                        self.starts())

    # R11 (#735 Codex P2, PM 2026-12-23): each run's DungeonClear.log span, from its plan's launch line to its END
    # line (plan_events' lines), reaches the judge in Run.dc_lines, so a stall names itself.

    HOOK76 = "[DC:Tank] Stonecore \u2014 hook 76 fired: areatrigger 6076 from (1.0,2.0,3.0), progress 0 -> 1"

    def parsed(self, set_runs):
        return [stonecore._Parsed(run=r, number=n) for n, r in enumerate(set_runs, 1)]

    def session_dc_log(self, report) -> Path:
        [session] = self.state(report)["sessions"]
        return Path(report["out"]) / session["name"] / "DungeonClear.log"

    def test_each_run_takes_its_own_dungeon_clear_span_so_c1_names_its_stall(self):
        """A hook 76 fired with no done in seed 2's run: C1's note names run 2's stall, and W says no run lacks its
        dc lines."""
        self.stonecore()
        self.dc.dc_extra = {2: [self.HOOK76]}
        self.run_sets()
        [j] = self.judged
        every = j["a"] + j["b"] + j["s5"]
        for run in every:
            plan = run.record["planId"]
            with self.subTest(plan=plan):
                self.assertIsNotNone(run.dc_lines)
                self.assertRegex(run.dc_lines[0], rf"^TESTPLAN {plan} launched tr-{plan} ")
                self.assertRegex(run.dc_lines[-1], rf"^TESTPLAN END {plan} ")
                self.assertIsNone(run.no_dc_lines)
        self.assertEqual(j["a"][1].record["compSeed"], 2)
        self.assertEqual([stonecore.stalls(r) for r in every], [[], [76], [], [], [], []])
        self.assertEqual(stonecore._stall_note(self.parsed(j["a"]), 76), "; run 2: stall=hook76")
        watch = stonecore._hook_watch(self.parsed(j["a"]))
        self.assertIn("run 2: stall=hook76", watch)
        self.assertNotIn("no dc lines", watch)

    def test_a_run_without_its_launch_or_end_line_has_no_dc_lines_and_w_says_which(self):
        """The span needs both of its plan's lines: a run whose launch line or END line is not in its session's
        DungeonClear.log keeps None, with the code W prints; the other runs keep theirs."""
        self.stonecore()
        report = self.run_sets()
        [j] = self.judged
        first, second = (r.record["planId"] for r in j["a"][:2])
        path = self.session_dc_log(report)
        gone = (f"TESTPLAN {first} launched ", f"TESTPLAN END {second} ")
        kept = [x for x in path.read_text(encoding="utf-8").splitlines() if not x.startswith(gone)]
        path.write_text("".join(f"{x}\n" for x in kept), encoding="utf-8")
        sets.rejudge(self.layout, self.table, Path(report["out"]))
        a = self.judged[-1]["a"]
        self.assertEqual([(r.dc_lines, r.no_dc_lines) for r in a[:2]],
                         [(None, "no launch line"), (None, "no END line")])
        self.assertIsNotNone(a[2].dc_lines)
        watch = stonecore._hook_watch(self.parsed(a))
        self.assertIn("run 1: no dc lines (no launch line)", watch)
        self.assertIn("run 2: no dc lines (no END line)", watch)
        self.assertNotIn("run 3: no dc lines", watch)

    def test_a_session_without_its_dungeon_clear_log_gives_no_run_dc_lines_and_w_says_so(self):
        self.stonecore()
        report = self.run_sets()
        self.session_dc_log(report).unlink()
        sets.rejudge(self.layout, self.table, Path(report["out"]))
        j = self.judged[-1]
        self.assertEqual({(r.dc_lines, r.no_dc_lines) for r in j["a"] + j["b"] + j["s5"]},
                         {(None, "no DungeonClear.log")})
        self.assertIn("run 1: no dc lines (no DungeonClear.log)", stonecore._hook_watch(self.parsed(j["a"])))

    def test_a_crashed_run_is_sliced_too_and_named_by_its_missing_end_line(self):
        """A world that died under seed 2's run wrote its launch line and never its END line."""
        self.stonecore()
        self.dc.crash = {2}
        self.run_sets()
        [j] = self.judged
        crashed = j["a"][1]
        self.assertTrue(crashed.crashed)
        self.assertEqual((crashed.dc_lines, crashed.no_dc_lines), (None, "no END line"))
        self.assertIsNotNone(j["a"][0].dc_lines)
        self.assertIsNotNone(j["a"][2].dc_lines)

    def test_an_s5_run_that_is_not_a_clear_still_goes_to_the_judge_whose_g10_reads_it(self):
        self.stonecore()
        self.dc.hang = {16}
        self.run_sets()
        [j] = self.judged
        [s5] = j["s5"]
        self.assertEqual(s5.record["compSeed"], 16)
        self.assertFalse(self.cleared(s5))

    def test_judging_again_reuses_the_stored_item_read_and_says_so(self):
        self.stonecore()
        report = self.run_sets()
        self.installed = frozenset({55792})  # the realm changed after the run
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(self.items_read, [(55792, 55793, 55794)])
        self.assertEqual(self.judged[1]["items"], frozenset({55792, 55793}))
        self.assertEqual(again["items"], dict(report["items"], reused=True))
        self.assertEqual(self.state(report)["judged_with"]["items"],
                         dict(realm="dojo-test", db="dojo_world", read_at="20261222_120000", asked=3, read=2,
                              ids=[55792, 55793], asked_ids=[55792, 55793, 55794]))

    def test_a_stored_item_read_that_is_malformed_is_never_reused(self):
        """#735 r1 I1: a stored read is reused only whole and consistent with itself; anything else refuses the
        judgment by name and never reads again in its place."""
        self.stonecore()
        report = self.run_sets()
        kept = self.state(report)["judged_with"]["items"]
        shapes = {f"{key} missing": (lambda s, key=key: {k: v for k, v in s.items() if k != key})
                  for key in ("realm", "db", "read_at", "asked", "read", "ids", "asked_ids")}
        shapes.update({
            "not a record": lambda s: [55792, 55793],
            "realm not text": lambda s: dict(s, realm=7),
            "read as text": lambda s: dict(s, read="2"),
            "ids not a list": lambda s: dict(s, ids="55792,55793"),
            "an id as text": lambda s: dict(s, ids=["55792", 55793]),
            "an id a bool": lambda s: dict(s, ids=[True, 55793]),
            "ids widened past read": lambda s: dict(s, ids=[55792, 55793, 55794]),
            "a duplicate id": lambda s: dict(s, ids=[55792, 55792]),
            "an id never asked": lambda s: dict(s, ids=[55792, 55799]),
            "asked not its list's length": lambda s: dict(s, asked=4),
            "a duplicate asked id": lambda s: dict(s, asked_ids=[55792, 55792, 55794]),
        })
        for name, change in shapes.items():
            with self.subTest(name):
                self.stored_items(report, lambda s: dict(kept))
                self.stored_items(report, change)
                self.rejudge_refused(report,
                                     r"^state\.json's stored item read is malformed \(.+\); C8 cannot reuse it: "
                                     r"--judge --reread-items reads it afresh$")

    def test_a_loot_list_changed_since_the_read_needs_a_fresh_read_never_the_stored_one(self):
        """#735 r1 I1: the stored read covers the ids asked then; a table that asks others now is refused, named, and
        nothing is read in its place."""
        self.stonecore()
        report = self.run_sets()
        self.table = dataclasses.replace(self.table, item_ids=(55792, 55793, 55795))
        self.rejudge_refused(report, r"^state\.json's stored item read asked other loot ids than the table's now "
                                     r"\(\[55792, 55793, 55794\] then, \[55792, 55793, 55795\] now\); C8 needs a "
                                     r"fresh read, never the stored one: --judge --reread-items takes one$")

    def test_a_resume_on_another_realm_is_refused_before_anything_is_settled_or_saved(self):
        """#735 r2 N1: a Stonecore run resumes only on the realm it was made on, refused with the other resume checks,
        before its logs are recovered, its runs settled or its state saved."""
        self.stonecore()
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        self.assertTrue(report["left"])
        out = Path(report["out"])
        before = (out / "state.json").read_bytes()
        self.calls.clear()
        self.layout.instance = "another-realm"
        with self.assertRaisesRegex(LayoutError, "^the run was made on realm dojo-test; the layout names "
                                                 "another-realm; resume it on its own realm$"):
            sets.run(self.layout, self.table, resume=out, log=lambda _: None)
        self.assertEqual(self.calls, [])
        self.assertEqual((out / "state.json").read_bytes(), before)
        self.layout.instance = "dojo-test"
        self.assertEqual(self.run_sets(resume=out)["left"], {})

    def test_reread_items_reads_the_run_s_realm_afresh_and_keeps_the_read_it_replaces(self):
        """#735 r2 N2: `--judge --reread-items` reads the run's own realm again, stores that read with its provenance,
        keeps the one it replaces under judged_with.items_previous and says it re-read: state.json is never edited by
        hand. Judging again after it reuses the new read."""
        self.stonecore()
        report = self.run_sets()
        first = self.state(report)["judged_with"]["items"]
        self.installed = frozenset({55792})
        again = sets.rejudge(self.layout, self.table, Path(report["out"]), reread_items=True)
        self.assertEqual(self.items_read, [(55792, 55793, 55794)] * 2)
        self.assertEqual(self.judged[1]["items"], frozenset({55792}))
        self.assertEqual(again["items"], dict(realm="dojo-test", db="dojo_world", read_at="20261222_120000",
                                              asked=3, read=1, reused=False, reread=True))
        kept = self.state(report)["judged_with"]
        self.assertEqual(kept["items_previous"], first)
        self.assertEqual(kept["items"], dict(first, read=1, ids=[55792]))
        later = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(len(self.items_read), 2)
        self.assertEqual(later["items"], dict(realm="dojo-test", db="dojo_world", read_at="20261222_120000",
                                              asked=3, read=1, reused=True))

    def test_reread_items_takes_the_fresh_read_a_changed_loot_list_or_a_malformed_read_needs(self):
        """#735 r2 N2: the two refusals' way out. A loot list changed since the read is read afresh for the ids asked
        now; a malformed stored read is kept as it was under items_previous and read afresh."""
        self.stonecore()
        report = self.run_sets()
        self.table = dataclasses.replace(self.table, item_ids=(55792, 55793, 55795))
        sets.rejudge(self.layout, self.table, Path(report["out"]), reread_items=True)
        self.assertEqual(self.items_read[-1], (55792, 55793, 55795))
        kept = self.state(report)["judged_with"]
        self.assertEqual(kept["items"]["asked_ids"], [55792, 55793, 55795])
        self.assertEqual(kept["items_previous"]["asked_ids"], [55792, 55793, 55794])
        self.stored_items(report, lambda s: None)
        sets.rejudge(self.layout, self.table, Path(report["out"]), reread_items=True)
        self.assertEqual(len(self.items_read), 3)
        kept = self.state(report)["judged_with"]
        self.assertIsNone(kept["items_previous"])
        self.assertEqual(kept["items"]["asked_ids"], [55792, 55793, 55795])

    def test_a_reread_is_refused_on_another_realm_and_a_failed_one_keeps_the_stored_read(self):
        """#735 r2 N2: a re-read is realm-checked as a first read is, and nothing changes unless it succeeds: the
        stored read stays, state.json byte for byte, and the judge is not called."""
        self.stonecore()
        report = self.run_sets()
        out = Path(report["out"])
        before = (out / "state.json").read_bytes()
        self.layout.instance = "another-realm"
        with self.assertRaisesRegex(LayoutError, "^the run was made on realm dojo-test; the layout names "
                                                 "another-realm: C8 reads the installed items only from the run's own "
                                                 "realm$"):
            sets.rejudge(self.layout, self.table, out, reread_items=True)
        self.layout.instance = "dojo-test"
        sets.installed_items.side_effect = sets.mysql.MysqlError("the query failed")
        with self.assertRaisesRegex(LayoutError,
                                    "^C8's installed item ids could not be read from dojo_world: the query failed$"):
            sets.rejudge(self.layout, self.table, out, reread_items=True)
        self.assertEqual((out / "state.json").read_bytes(), before)
        self.assertEqual(len(self.judged), 1)

    def test_reread_items_is_refused_for_a_table_that_reads_no_items(self):
        """#735 r2 N2: only C8 reads items; another table's --judge --reread-items is refused before anything."""
        report = self.run_sets()
        out = Path(report["out"])
        before = (out / "state.json").read_bytes()
        with self.assertRaisesRegex(LayoutError, "^--reread-items re-reads C8's installed items; the .+ sets read "
                                                 "none$"):
            sets.rejudge(self.layout, self.table, out, reread_items=True)
        self.assertEqual((out / "state.json").read_bytes(), before)

    def test_a_fresh_read_on_judging_again_reads_only_the_run_s_own_realm(self):
        """#735 r1 M1: a run whose first read failed is read again only from the realm it was made on."""
        self.stonecore()
        sets.installed_items.side_effect = sets.mysql.MysqlError("the query failed")
        report = self.run_sets()
        sets.installed_items.side_effect = lambda layout, asked: frozenset({55792})
        self.layout.instance = "another-realm"
        with self.assertRaisesRegex(LayoutError, "^the run was made on realm dojo-test; the layout names "
                                                 "another-realm: C8 reads the installed items only from the run's own "
                                                 "realm$"):
            sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(sets.installed_items.call_count, 1)
        self.layout.instance = "dojo-test"
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(sets.installed_items.call_count, 2)
        self.assertEqual(again["items"]["realm"], "dojo-test")

    def test_a_read_that_times_out_or_fails_any_other_way_is_the_named_c8_read_failure(self):
        """#735 r1 M3: a hung server (TimeoutExpired), a missing mysql.exe or anything else the read raises ends as the
        named C8 read failure, in a run and in judging again, never a traceback."""
        self.stonecore()
        sets.installed_items.side_effect = subprocess.TimeoutExpired(["mysql"], 120)
        report = self.run_sets()
        self.assertEqual(self.judged, [])
        self.assertTrue(report["judge_error"].startswith(
            "LayoutError: C8's installed item ids could not be read from dojo_world: "), report["judge_error"])
        for error in (subprocess.TimeoutExpired(["mysql"], 120), FileNotFoundError("mysql.exe"),
                      RuntimeError("something else")):
            with self.subTest(type(error).__name__):
                sets.installed_items.side_effect = error
                with self.assertRaisesRegex(LayoutError,
                                            "^C8's installed item ids could not be read from dojo_world: "):
                    sets.rejudge(self.layout, self.table, Path(report["out"]))
                self.assertNotIn("items", self.state(report).get("judged_with", {}))

    def test_a_good_read_survives_a_judge_that_raises_and_judging_again_keeps_its_stimuli(self):
        """#735 r1 M4: the read and the stimuli choice are kept before the judge runs, so a judge that raises loses
        neither: judging again reuses the read and the stim report, a newer one notwithstanding."""
        self.stonecore()
        self.stim_sc("20261222_100000", "first")
        calls = []

        def judge(*args):
            calls.append(args)
            if len(calls) == 1:
                raise ValueError("a malformed observation")
            return [gates.Gate("G1", "pass", "x")]
        self.table = dataclasses.replace(self.table, judge=judge)
        report = self.run_sets()
        self.assertEqual(report["judge_error"], "ValueError: a malformed observation")
        kept = self.state(report)["judged_with"]
        self.assertEqual(kept["items"]["ids"], [55792, 55793])
        self.assertEqual(kept["stimuli_report"], "20261222_100000-sc-stim-first")
        self.installed = frozenset({55792})
        self.stim_sc("20261222_130000", "later")
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(self.items_read, [(55792, 55793, 55794)])
        self.assertTrue(again["items"]["reused"])
        self.assertEqual(again["stimuli_report"], "20261222_100000-sc-stim-first")
        self.assertEqual(calls[1][3], {"softlock": ["softlock from first"]})
        self.assertEqual(calls[1][6], frozenset({55792, 55793}))

    def test_an_item_read_that_fails_stops_the_judgment_by_name_and_stores_nothing(self):
        self.stonecore()
        sets.installed_items.side_effect = sets.mysql.MysqlError("the query failed")
        report = self.run_sets()
        self.assertEqual(self.judged, [])
        self.assertEqual(report["judge_error"],
                         "LayoutError: C8's installed item ids could not be read from dojo_world: the query failed")
        self.assertNotIn("gates", report)
        self.assertFalse(report["ok"])
        self.assertNotIn("items", self.state(report).get("judged_with", {}))
        with self.assertRaisesRegex(LayoutError, "C8's installed item ids could not be read"):
            sets.rejudge(self.layout, self.table, Path(report["out"]))
        sets.installed_items.side_effect = lambda layout, asked: frozenset({55792})
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(again["items"]["reused"], False)
        self.assertEqual(self.judged[0]["items"], frozenset({55792}))

    def test_a_table_s_refusal_stops_the_run_before_any_change(self):
        self.stonecore(refuse=lambda: "the counts are not defined yet")
        with self.assertRaisesRegex(LayoutError, "^the counts are not defined yet$"):
            sets.run(self.layout, self.table, log=lambda _: None)
        self.assertEqual(self.calls, [])
        self.assertEqual(list((self.root / "data/runs").iterdir()), [])
        self.assertEqual(self.items_read, [])
        sets.mysql.Client.assert_not_called()

    def test_a_table_s_refusal_stops_judging_again_and_keeps_the_report(self):
        self.stonecore()
        report = self.run_sets()
        before = (Path(report["out"]) / "report.json").read_text(encoding="utf-8")
        self.table = dataclasses.replace(self.table, refuse=lambda: "the counts are not defined yet")
        with self.assertRaisesRegex(LayoutError, "^the counts are not defined yet$"):
            sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual((Path(report["out"]) / "report.json").read_text(encoding="utf-8"), before)
        self.assertEqual(len(self.judged), 1)

    # BRC, ToT and TJS: their judges are called exactly as before, and no item is read for them

    def record_judge(self):
        calls = []

        def judge(*args, **kw):
            calls.append((len(args), kw))
            return [gates.Gate("G1", "pass", "x")]
        self.table = dataclasses.replace(self.table, judge=judge)
        return calls

    def test_a_table_with_xp_lines_calls_its_judge_as_before_and_reads_no_items(self):
        read = patch.object(sets, "installed_items").start()
        calls = self.record_judge()
        report = self.run_sets()
        self.assertEqual(calls, [(5, {})])
        read.assert_not_called()
        self.assertNotIn("items", report)
        self.assertNotIn("items", self.state(report)["judged_with"])
        self.assertNotIn("realm", self.state(report))  # #735 r2 N3

    def test_a_two_set_table_calls_its_judge_as_before_and_reads_no_items(self):
        read = patch.object(sets, "installed_items").start()
        self.tjs()
        calls = self.record_judge()
        report = self.run_sets()
        self.assertEqual(calls, [(5, {})])
        read.assert_not_called()
        self.assertNotIn("items", report)
        self.assertNotIn("items", self.state(report)["judged_with"])
        self.assertNotIn("realm", self.state(report))


class BrcTableTest(unittest.TestCase):
    def test_brc_s_table_is_the_registered_sets(self):
        t = sets.BRC
        self.assertEqual([(s.name, s.level, s.ilvl, s.seed, s.total) for s in t.specs],
                         [("A", 82, 245, 1, 10), ("B", 80, 232, 11, 5), ("S5", 81, 245, 16, 1)])
        self.assertEqual((t.key, t.overlay, t.tags, t.slugs, t.stim_kind),
                         ("brc", "dungeon-gate", ("dojo_brc_pool", "dojo_brc_mech"),
                          ("blackrock-caverns", "blackrock-caverns-creatures"), "dojo-brc-stim"))
        self.assertIs(t.xp_lines, brc.xp_lines)
        self.assertIs(t.cleared, brc.cleared)

    def test_a_crashed_or_manual_run_is_never_a_brc_clear(self):
        record = dict(bossesKilled=5, durationS=600, deaths=[])
        for run in (gates.Run(record=None, lines=[], manual=False, crashed=True),
                    gates.Run(record=record, lines=[], manual=True, crashed=False)):
            with self.subTest(manual=run.manual, crashed=run.crashed):
                self.assertFalse(brc.cleared(run))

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


class TjsTableTest(unittest.TestCase):
    """TJS's sets (jade-serpent-plan.md; task10d design D1, PM 2026-12-23): set A at 86/308 (seeds 1-10, five suns then
    five trial), set B at 85/264 (seeds 11-15, from the suns, alternating), no S5; the observer's tags; two install_cata
    slugs and two layers; G1 at the staged rows' counts."""

    def test_tjs_s_table_is_registered_with_its_two_sets(self):
        t = sets.TABLES["tjs"]
        self.assertIs(t, sets.TJS)
        self.assertEqual([(s.name, s.level, s.ilvl, s.seed, s.total) for s in t.specs],
                         [("A", 86, 308, 1, 10), ("B", 85, 264, 11, 5)])
        self.assertEqual((t.key, t.overlay, t.tags, t.slugs, t.layers, t.stim_kind),
                         ("tjs", "dungeon-gate", ("dojo_tjs_open", "dojo_tjs_mech"),
                          ("temple-of-the-jade-serpent", "temple-of-the-jade-serpent-creatures"),
                          ("jade-serpent-960", "jade-serpent-spells"), "dojo-tjs-stim"))
        self.assertIsNone(t.xp_lines)
        self.assertIs(t.cleared, tjs.cleared)
        self.assertEqual(t.specs[1].command(t.key, 15),
                         ".dc test plan start tjs total=1 concurrent=1 level=85 ilvl=264 seed=15")

    def test_tjs_forces_the_suns_then_the_trial_in_a_and_alternates_in_b(self):
        t = sets.TJS
        self.assertEqual([t.variants(spec, seed) for spec in t.specs for seed in spec.seeds()], TJS_WORDS)
        self.assertEqual(sum(w == "suns" for w in TJS_WORDS[:10]), tjs.SUNS_RUNS)

    def test_brc_and_tott_still_hold_three_sets_with_s5_s_xp_and_no_forces_or_layers(self):
        """D2: S5 is optional for TJS only."""
        for t in (sets.BRC, sets.TOTT):
            with self.subTest(table=t.key):
                self.assertEqual([s.name for s in t.specs], ["A", "B", "S5"])
                self.assertIsNotNone(t.xp_lines)
                self.assertIsNone(t.variants)
                self.assertEqual((t.layers, t.world_rows), ((), ()))
        self.assertEqual(brc.LOAD_COUNTS, {"entries": 33, "guids": 211, "spells": 103})
        self.assertEqual(tott.LOAD_COUNTS, {"entries": 53, "guids": 177, "spells": 129})

    def test_tjs_asks_the_dojo_world_for_its_map_layer_s_rows(self):
        self.assertEqual(tjs.INSTANCE_SCRIPT, "instance_temple_of_the_jade_serpent")
        self.assertEqual(sets.TJS.world_rows, (("map_dbc", (("ID", 960),)),
                                               ("instance_template", (("map", 960), ("script", tjs.INSTANCE_SCRIPT)))))

    def test_a_table_s_sets_match_its_xp(self):
        """Three sets (A, B, S5) with xp_lines, or two (A, B) without: nothing else is a table."""
        a, b, s5 = sets.BRC.specs
        for specs, xp in (((a, b), sets.BRC.xp_lines), ((a, b, s5), None), ((a,), None), ((a, s5), None),
                          ((b, a, s5), sets.BRC.xp_lines)):
            with self.subTest(specs=[s.name for s in specs], xp=xp is not None):
                with self.assertRaises(ValueError):
                    dataclasses.replace(sets.BRC, specs=specs, xp_lines=xp)

    def test_tjs_s_load_counts_are_the_staged_rows(self):
        """The four files' rows as load_ids reads them: creature_template 46 + gameobject_template 9 entries; creature
        150 + gameobject 9 guids, 151 numbers (8 are both); spell_dbc 147, all from the spell layer."""
        self.assertEqual(tjs.LOAD_COUNTS, {"entries": 55, "guids": 151, "spells": 147})

    @staticmethod
    def ids(entries=55, guids=151, spells=147):
        return tjs.LoadIds(entries=frozenset(range(56000, 56000 + entries)),
                           guids=frozenset(range(9601000, 9601000 + guids)),
                           spells=frozenset(range(106000, 106000 + spells)),
                           scripts=frozenset({"instance_temple_of_the_jade_serpent"}))

    def test_tjs_s_judge_is_tjs_judge_at_the_pinned_counts_over_every_boot(self):
        boot = tjs.Boot(lines=(READY,), errors=())
        hit = tjs.Boot(lines=(READY,), errors=("ERROR: Creature (GUID: 9601003) has a broken model",))
        got = sets.TJS.judge([], [], {}, (boot, boot), self.ids())
        self.assertEqual([g.name for g in got],
                         [g.name for g in tjs.judge([], [], {}, (boot, boot), self.ids(), tjs.LOAD_COUNTS)])
        self.assertEqual({g.name: g.verdict for g in got}["G1"], "pass")
        self.assertEqual({g.name: g.verdict for g in sets.TJS.judge([], [], {}, (boot, hit), self.ids())}["G1"],
                         "fail")

    def test_ids_without_the_instance_script_are_no_data_for_tjs_s_g1(self):
        """#723 r1 I1: the instance script comes only from jade-serpent-960's UPDATE; ids without it were read from the
        wrong rows, and G1 is no data, never a pass."""
        boot = tjs.Boot(lines=(READY,), errors=())
        lacking = dataclasses.replace(self.ids(), scripts=frozenset({"boss_wise_mari"}))
        got = {g.name: g for g in sets.TJS.judge([], [], {}, (boot,), lacking)}
        self.assertEqual(got["G1"].verdict, "no data")
        self.assertIn(tjs.INSTANCE_SCRIPT, got["G1"].detail)
        self.assertEqual({g.name: g.verdict for g in sets.TJS.judge([], [], {}, (boot,), self.ids())}["G1"], "pass")

    def test_ids_of_other_sizes_are_no_data_for_tjs_s_g1(self):
        boot = tjs.Boot(lines=(READY,), errors=())
        for wrong in (self.ids(entries=46), self.ids(guids=159), self.ids(spells=0)):
            with self.subTest(sizes=(len(wrong.entries), len(wrong.guids), len(wrong.spells))):
                got = {g.name: g.verdict for g in sets.TJS.judge([], [], {}, (boot,), wrong)}
                self.assertEqual(got["G1"], "no data")


class StonecoreTableTest(unittest.TestCase):
    """The Stonecore's sets (stonecore-plan.md Q8; PM, #733 follow-up): set A at 84/245 (seeds 1-10), set B at 82/232
    (seeds 11-15), S5 at 83 (seed 16) whose runs go to the judge as a set of their own; dungeon-clear's row is
    `stonecore`, the dojo's key `sc`; C8 reads the installed item_template rows of LOOT's ids. G1 needs the staged rows'
    counts, which only the 80511 re-stage defines: until stonecore.LOAD_COUNTS exists the table neither runs nor
    judges."""

    def ids(self):
        return gates.LoadIds(entries=frozenset({1}), guids=frozenset({2}), spells=frozenset(), scripts=frozenset())

    def test_stonecore_s_table_is_registered_with_its_three_sets(self):
        t = sets.TABLES["sc"]
        self.assertIs(t, sets.STONECORE)
        self.assertEqual([(s.name, s.level, s.ilvl, s.seed, s.total) for s in t.specs],
                         [("A", 84, 245, 1, 10), ("B", 82, 232, 11, 5), ("S5", 83, 245, 16, 1)])
        self.assertEqual((t.key, t.token, t.overlay, t.tags, t.slugs, t.layers, t.stim_kind),
                         ("sc", "stonecore", "dungeon-gate", ("dojo_sc_open", "dojo_sc_mech"), stonecore_stim.SLUGS,
                          (), f"dojo-{stonecore_stim.DUNGEON.key}-stim"))
        self.assertEqual(t.key, stonecore_stim.DUNGEON.key)
        self.assertEqual((stonecore.OPEN_TAG, stonecore.MECH_TAG), t.tags)
        self.assertIsNone(t.xp_lines)
        self.assertTrue(t.s5_runs)
        self.assertIs(t.cleared, stonecore.cleared)
        self.assertEqual(t.item_ids, tuple(sorted(i for loot in stonecore.LOOT.values() for i in loot)))
        self.assertEqual(len(t.item_ids), 19)
        self.assertEqual(t.specs[2].command(t.token, 16),
                         ".dc test plan start stonecore total=1 concurrent=1 level=83 ilvl=245 seed=16")

    def test_brc_tott_and_tjs_keep_their_shape(self):
        for t in (sets.BRC, sets.TOTT, sets.TJS):
            with self.subTest(t.key):
                self.assertEqual((t.s5_runs, t.item_ids, t.refuse, t.token), (False, (), None, None))

    def test_without_load_counts_the_table_refuses_before_reading_the_layout(self):
        with patch.object(stonecore, "LOAD_COUNTS", None, create=True):
            why = sets.refusal(SimpleNamespace(), sets.STONECORE)
        self.assertIn("stonecore.LOAD_COUNTS", why)
        self.assertIn("80511", why)

    COUNTS = {"entries": 1, "guids": 2, "spells": 3}

    def test_with_load_counts_the_table_no_longer_refuses(self):
        with patch.object(stonecore, "LOAD_COUNTS", dict(self.COUNTS), create=True):
            self.assertIsNone(sets.STONECORE.refuse())

    def test_load_counts_without_every_count_g1_needs_still_refuses(self):
        """#735 r1 M5: G1 compares the staged rows' entries, guids and spells with these; counts that are empty, short
        of a kind, not whole numbers above 0 or of a kind G1 never reads would burn a whole set run for no data."""
        boot = gates.Boot(lines=(READY,), errors=())
        for bad in ({}, {"entries": 1, "guids": 2}, dict(self.COUNTS, spells=0), dict(self.COUNTS, guids="2"),
                    dict(self.COUNTS, guids=True), dict(self.COUNTS, scripts=1), [1, 2, 3], 0):
            with self.subTest(bad=bad), patch.object(stonecore, "LOAD_COUNTS", bad, create=True):
                why = sets.STONECORE.refuse()
                self.assertIsNotNone(why)
                self.assertIn("stonecore.LOAD_COUNTS", why)
                with self.assertRaisesRegex(LayoutError, "stonecore.LOAD_COUNTS"):
                    sets.STONECORE.judge([], [], [], {}, (boot,), self.ids(), frozenset())

    def test_its_judge_fails_closed_without_load_counts(self):
        boot = gates.Boot(lines=(READY,), errors=())
        with patch.object(stonecore, "LOAD_COUNTS", None, create=True), \
                self.assertRaisesRegex(LayoutError, "stonecore.LOAD_COUNTS"):
            sets.STONECORE.judge([], [], [], {}, (boot,), self.ids(), frozenset())

    def test_its_judge_is_stonecore_judge_at_the_counts_with_s5_s_runs_and_the_installed_items(self):
        boot = gates.Boot(lines=(READY,), errors=())
        counts = dict(self.COUNTS)
        with patch.object(stonecore, "LOAD_COUNTS", counts, create=True), \
                patch.object(stonecore, "judge", wraps=stonecore.judge) as judge:
            got = sets.STONECORE.judge([], [], [], {}, (boot, boot), self.ids(), frozenset({55792}))
        judge.assert_called_once_with([], [], [], {}, (boot, boot), self.ids(), counts, frozenset({55792}))
        want = stonecore.judge([], [], [], {}, (boot, boot), self.ids(), counts, frozenset({55792}))
        self.assertEqual([(g.name, g.verdict, g.detail) for g in got], [(g.name, g.verdict, g.detail) for g in want])

    def test_a_table_holds_s5_runs_or_xp_lines_never_both_and_s5_runs_name_their_items(self):
        base = dict(key="x", label="X", overlay="o", tags=(), slugs=(), stim_kind="k", judge=print, cleared=print)
        three = (sets.SetSpec("A", 1, 1, 1, 1), sets.SetSpec("B", 1, 1, 2, 1), sets.SetSpec("S5", 1, 1, 3, 1))
        with self.assertRaises(ValueError):
            sets.Sets(specs=three, xp_lines=print, s5_runs=True, item_ids=(1,), **base)
        with self.assertRaises(ValueError):
            sets.Sets(specs=three[:2], xp_lines=None, s5_runs=True, item_ids=(1,), **base)
        with self.assertRaises(ValueError):
            sets.Sets(specs=three, xp_lines=None, s5_runs=True, **base)
        self.assertTrue(sets.Sets(specs=three, xp_lines=None, s5_runs=True, item_ids=(1,), **base).s5_runs)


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

class WorldRowsTest(unittest.TestCase):
    """#723 r1 M1: rows of the dojo world that name no G1 number, each asked for exactly once (SELECT only)."""

    layout = SqlTest.layout

    def test_each_check_selects_exactly_one_row_of_the_dojo_world(self):
        fake = FakeClient({"FROM `map_dbc`": [(1,)], "FROM `instance_template`": [(0,)]})
        with patch.object(sets.mysql, "Client", return_value=fake):
            self.assertEqual(sets.missing_world_rows(self.layout, sets.TJS.world_rows),
                             ["instance_template map=960 script=instance_temple_of_the_jade_serpent"])
        self.assertEqual(fake.asked, [
            ("SELECT COUNT(*) FROM `map_dbc` WHERE `ID` = 960", "dojo_world"),
            ("SELECT COUNT(*) FROM `instance_template` WHERE `map` = 960 AND "
             "`script` = 'instance_temple_of_the_jade_serpent'", "dojo_world")])

    def test_a_value_that_is_not_a_plain_name_or_number_is_refused(self):
        for value in ("x'; DROP", "a b", 1.5, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                sets.missing_world_rows(self.layout, (("map_dbc", (("ID", value),)),))


class InstalledItemsTest(unittest.TestCase):
    """C8's read of the dojo world's item_template (SELECT only, its own schema): the asked ids it holds."""

    layout = SimpleNamespace(server=SimpleNamespace(root_cnf="x"), schemas=dict(world="dojo_world"))

    def test_it_selects_the_asked_ids_from_the_dojo_world_and_gives_those_installed(self):
        fake = FakeClient({"item_template": [["55792"], ["55801"]]})
        with patch.object(sets.mysql, "Client", return_value=fake):
            got = sets.installed_items(self.layout, (55801, 55792, 55799))
        self.assertEqual(got, frozenset({55792, 55801}))
        self.assertEqual(fake.asked, [("SELECT `entry` FROM `item_template` WHERE `entry` IN (55792, 55799, 55801)",
                                       "dojo_world")])

    def test_an_id_that_is_not_a_whole_number_is_refused_before_any_query(self):
        fake = FakeClient({})
        class Sneaky(int):  # #735 r1 M6: an int whose text is not its number
            def __str__(self):
                return "1) OR (1=1"

        for bad in ("1) OR (1=1", True, 0, 2.5, Sneaky(5)):
            with self.subTest(bad=bad), patch.object(sets.mysql, "Client", return_value=fake), \
                    self.assertRaises(ValueError):
                sets.installed_items(self.layout, (55792, bad))
        self.assertEqual(fake.asked, [])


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
            run.assert_called_once_with("layout", sets.BRC, only=("S5", "A"), resume=Path("D"), seeds=None)
            self.assertEqual(cli.run(self.parse("--dungeon", "brc", "--judge", "D")), 1)
            rejudge.assert_called_once_with("layout", sets.BRC, Path("D"), reread_items=False)

    def test_sets_takes_each_set_s_seed_count(self):
        partial = dict(ok=False, out="o", gates=[dict(name="G1", verdict="partial", detail="d")], left={},
                       paused=None, partial={"A": 5, "B": 2})
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=partial) as run, \
                patch("builtins.print") as printed:
            self.assertEqual(cli.run(self.parse("--dungeon", "brc", "--seeds", "A=5", "--seeds", "B=2")), 1)
        run.assert_called_once_with("layout", sets.BRC, only=None, resume=None, seeds={"A": 5, "B": 2})
        self.assertIn("partial run (A 5, B 2): no gate verdict", printed.call_args_list[0].args[0])

    def test_malformed_or_repeated_seed_counts_are_refused_by_the_parser(self):
        for argv in (("--seeds", "A"), ("--seeds", "A=x"), ("--seeds", "C=1"), ("--seeds", "A=1", "--seeds", "A=2"),
                     ("--seeds", "A=1", "--judge", "D")):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), patch("sys.stderr"):
                self.parse("--dungeon", "brc", *argv)

    def test_sets_takes_tott_s_table(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None)
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=done) as run, \
                patch.object(sets, "rejudge", return_value=done) as rejudge:
            self.assertEqual(cli.run(self.parse("--dungeon", "tott", "--only", "S5")), 0)
            run.assert_called_once_with("layout", sets.TOTT, only=("S5",), resume=None, seeds=None)
            self.assertEqual(cli.run(self.parse("--dungeon", "tott", "--judge", "D")), 0)
            rejudge.assert_called_once_with("layout", sets.TOTT, Path("D"), reread_items=False)

    def test_sets_takes_tjs_s_table(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None)
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=done) as run:
            self.assertEqual(cli.run(self.parse("--dungeon", "tjs", "--only", "B")), 0)
            run.assert_called_once_with("layout", sets.TJS, only=("B",), resume=None, seeds=None)

    def test_unknown_dungeons_and_sets_are_refused_by_the_parser(self):
        for argv in (("--dungeon", "nowhere"), ("--dungeon", "brc", "--only", "C"), ()):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                self.parse(*argv)

    def test_sets_prints_the_item_read_and_the_judge_s_error(self):
        """#735 r1 M2: the console says how many of the asked items the read found, from where and when, whether it
        was reused, and why a judgment failed."""
        items = dict(realm="claude-brc", db="dojo_world", read_at="2026-12-23 10:00:00", asked=19, read=17,
                     reused=True)
        cases = (
            (dict(items, reused=True), None,
             "     items: 17/19 installed, claude-brc/dojo_world at 2026-12-23 10:00:00 (reused)"),
            (dict(items, reused=False), "LayoutError: C8's installed item ids could not be read from dojo_world: down",
             "     items: 17/19 installed, claude-brc/dojo_world at 2026-12-23 10:00:00 (read now)"),
        )
        for got, error, line in cases:
            with self.subTest(reused=got["reused"]):
                report = dict(ok=False, out="o", gates=[], left={}, paused=None, items=got)
                if error:
                    report["judge_error"] = error
                with patch.object(cli, "load", return_value="layout"), \
                        patch.object(sets, "rejudge", return_value=report), \
                        contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(cli.run(self.parse("--dungeon", "sc", "--judge", "D")), 1)
                lines = out.getvalue().splitlines()
                self.assertIn(line, lines)
                if error:
                    self.assertIn(f"     judge_error: {error}", lines)
                else:
                    self.assertFalse(any("judge_error" in x for x in lines))

    def test_sets_rereads_the_items_only_with_judge_and_says_it_re_read(self):
        """#735 r2 N2: `--reread-items` goes to the judgment again, the console says the read was taken afresh and the
        previous one kept, and without --judge it is refused before anything runs."""
        items = dict(realm="claude-sc", db="dojo_world", read_at="2026-12-23 10:00:00", asked=19, read=18,
                     reused=False, reread=True)
        report = dict(ok=True, out="o", gates=[], left={}, paused=None, items=items)
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "rejudge", return_value=report) as rejudge, \
                patch.object(sets, "run") as run, \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli.run(self.parse("--dungeon", "sc", "--judge", "D", "--reread-items")), 0)
            rejudge.assert_called_once_with("layout", sets.STONECORE, Path("D"), reread_items=True)
            self.assertIn("     items: 18/19 installed, claude-sc/dojo_world at 2026-12-23 10:00:00 (re-read; the "
                          "previous read kept as items_previous)", out.getvalue().splitlines())
            self.assertEqual(cli.run(self.parse("--dungeon", "sc", "--reread-items")), 1)
            run.assert_not_called()
            self.assertIn("realm sets: --reread-items goes with --judge", err.getvalue())

    def test_sets_takes_the_stonecore_s_table(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None)
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=done) as run:
            self.assertEqual(cli.run(self.parse("--dungeon", "sc", "--only", "S5")), 0)
            run.assert_called_once_with("layout", sets.STONECORE, only=("S5",), resume=None, seeds=None)


if __name__ == "__main__":
    unittest.main()
