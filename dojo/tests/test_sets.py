"""`realm sets`: a dungeon gate's sets (A, B and S5) as one-run `.dc test plan`s on a stopped dojo realm under the
`dungeon-gate` overlay. Each seed is its own plan (dungeon-clear seeds a launch `seedBase + launched`, so seed=s total=1
is the registered plan's run s), which lets the runner check the owner, the hard cap and the world between runs."""

import argparse
import contextlib
import dataclasses
import hashlib
import io
import itertools
import json
import os
import re
import shutil
import socket
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_stonecore_judge
import test_vortex_pinnacle_judge
from leeroy_dojo.realm import brc, brc_stim, cli, gates, gear, ids, rest, runs, sets, stonecore, stonecore_stim, tjs
from leeroy_dojo.realm import tjs_stim, tott, tott_stim, vortex_pinnacle
from leeroy_dojo.realm.layout import LayoutError
from test_realm import running_worlds
from test_tott_stim import damage_rows, spell_dbc

REPLACE = os.replace  # before any test patches it
READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
SQL = "INSERT INTO `creature` (`guid`, `id1`) VALUES (1645001, 39665);\n"
SPECS = (sets.SetSpec("A", 82, 245, 1, 3), sets.SetSpec("B", 80, 232, 11, 2), sets.SetSpec("S5", 81, 245, 16, 1))
FULL = (sets.SetSpec("A", 82, 245, 1, 10), sets.SetSpec("B", 80, 232, 11, 5), sets.SetSpec("S5", 81, 245, 16, 1))
TJS_WORDS = ["suns"] * 5 + ["trial"] * 5 + ["suns", "trial", "suns", "trial", "suns"]
ORDERS = {"brc": brc.ORDER, "tott": tott.ORDER, "tjs": tjs.ORDER, "sc": stonecore.ORDER,
          "vp": vortex_pinnacle.ORDER}  # each judge's gates
TJS_SEEDS = (1, 2, 3, 19, 22, 24, 7, 8, 25, 10)  # A24: set A's ten, five suns then five trial


def comp(*members):
    """A record's party, each member as "class spec role" (dungeon-clear names every spec "<spec> pve")."""
    return [{"class": c, "spec": f"{spec} pve", "role": role} for c, spec, role in (m.split() for m in members)]


# A24's table: the party dungeon-clear draws for each of set A's seeds, and for the four seeds A24 replaced.
A24_PARTIES = {
    1: comp("druid bear tank", "priest holy heal", "mage fire dps", "shaman ele dps", "deathknight frost dps"),
    2: comp("paladin prot tank", "priest holy heal", "hunter bm dps", "druid balance dps", "rogue as dps"),
    3: comp("druid bear tank", "priest disc heal", "hunter bm dps", "warrior arms dps", "deathknight unholy dps"),
    19: comp("warrior prot tank", "priest disc heal", "mage fire dps", "druid cat dps", "deathknight unholy dps"),
    22: comp("warrior prot tank", "priest holy heal", "deathknight unholy dps", "mage frost dps", "hunter surv dps"),
    24: comp("deathknight blood tank", "priest disc heal", "hunter surv dps", "shaman enh dps", "rogue as dps"),
    7: comp("paladin prot tank", "priest disc heal", "rogue combat dps", "warlock affli dps", "hunter surv dps"),
    8: comp("druid bear tank", "paladin holy heal", "warrior arms dps", "shaman enh dps", "hunter mm dps"),
    25: comp("deathknight blood tank", "paladin holy heal", "druid balance dps", "warrior fury dps",
             "mage arcane dps"),
    10: comp("druid bear tank", "paladin holy heal", "warrior arms dps", "mage frost dps", "shaman enh dps")}
A24_REPLACED = {
    4: comp("deathknight blood tank", "druid resto heal", "warlock affli dps", "hunter surv dps", "mage frost dps"),
    5: comp("paladin prot tank", "druid resto heal", "hunter bm dps", "warlock demo dps", "warrior fury dps"),
    6: comp("warrior prot tank", "druid resto heal", "warlock affli dps", "priest shadow dps", "mage frost dps"),
    9: comp("druid bear tank", "shaman resto heal", "rogue subtlety dps", "hunter bm dps", "deathknight frost dps")}
# dungeon-clear's stages in their order (DcTestRunJob::StageName): a setup that fails in one of the first three fails
# before anybody of its party is sent to the instance. The tank goes in alone during `teleporting`, the others after it.
BEFORE_ENTRY = ("spawning_bots", "provisioning", "grouping")
FROM_ENTRY = ("teleporting", "starting", "monitoring", "lab", "tearing_down")
NO_STAGE = ("?", "", "Grouping", "grouping ", "resurrecting", ["grouping"], None)  # none it names; None: no key
LOGIN = ("spawning_bots", "bots did not finish logging in")
DEAD = ("starting", "dc on did not take (look for 'DC command refused' in the DC log)")
GEO_SQL = ("INSERT INTO `map_dbc` VALUES (960, 'TempleoftheJadeSerpent', 1);\n"
           "INSERT INTO `instance_template` (`map`, `parent`, `script`, `allowMount`) VALUES (960, 0, '', 0);\n"
           "UPDATE `instance_template` SET `parent` = 571, `script` = 'instance_temple_of_the_jade_serpent' "
           "WHERE `map` = 960;\n")
SPELLS_SQL = ("INSERT INTO `spellradius_dbc` VALUES (26, 8, 0, 8);\n"
              "INSERT INTO `spell_dbc` (`ID`, `SpellName_Lang_enUS`) VALUES (106105, 'Hydrolance');\n"
              "UPDATE `spell_dbc` SET `EffectBasePoints_1` = 9 WHERE `ID` = 106105;\n")


class Clock:
    def __init__(self):
        self.now, self.last = 1000.0, None
        self.on_sleep = lambda: None

    def monotonic(self):
        return self.now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now, self.last = self.now + seconds, seconds
        self.on_sleep()

    def strftime(self, fmt, *args):
        return "20261222_120000"


class FakeDc:
    """dungeon-clear over RA: each one-run plan logs `TESTPLAN <plan> launched <run>` to DungeonClear.log, writes its
    span to Server.log and its record to dc_testruns.jsonl after `polls` status polls, then `TESTPLAN END <plan>`
    (`drain` polls later). Seeds in `crash` kill the world after the launch, seeds in `hang` never end; both, and
    `lose`, take a plan's id too, for one attempt of a seed. The fault modes take a count of plans per seed: `refuse`
    ends the plan with no launch (BadRoster), `die` kills the world before the launch, `idle` never launches until the
    plan is stopped; `wrong` gives the record another compSeed, and `blue` a server that dresses the seed in blue gear
    whatever its plan asks.
    `late` launches a seed's plan only after that many polls; a plan in `slow_stop` writes nothing on its stop.
    A record's party is the seed's in `comps`, else seed 1's of A24. A seed in `lose` ends with two bosses dead, one in
    `unread` with a record that names no kill count. A seed's plans in `setup` launch a run whose setup fails: the
    record says `setup_failed` with the seed's stage and reason in `stages` (LOGIN by default) and holds the party
    listed for it, as far as it got; before `starting` no instance is made, so the force stays pending. `setup_kills`
    takes the world down with that record, and so does a seed or a plan's id in `fall` with a run's.
    `.dojo tjs force suns|trial|clear` answers as the TJS observer does (#719): a force still pending refuses the
    next (`refused force_pending`), the instance a launch makes consumes it (kept as the plan's `forced`), and a new
    world has none; `force_refuse` refuses every force (`refused bad_force`), `force_other` applies and answers the
    other variant, `clear_garbled` answers a clear with something else, and `clear_kills` takes the world down at the
    clear (RA drops). `told` names the lines a seed's run writes to DungeonClear.log before its record, `bots` those it
    writes to Playerbots.log."""

    def __init__(self, test, polls=2, crash=(), hang=(), pending=0):
        self.test, self.polls = test, polls
        self.crash, self.hang = set(crash), set(hang)
        self.pending = pending  # replies of "driver logging in" before the first start
        self.refuse, self.die, self.idle, self.slow, self.wrong = {}, {}, {}, {}, {}
        self.blue = set()
        self.rested = {}  # a plan's record fields when its run rested otherwise than registered
        self.drain = 0
        self.late, self.slow_stop = {}, set()
        self.comps, self.lose, self.unread = {}, set(), set()
        self.setup, self.stages, self.setup_kills, self.fall = {}, {}, False, set()
        self.overlaps = 0  # plans started while another plan of the same world had not ended
        self.sent, self.plans, self.instance = [], {}, 100
        self.force, self.force_refuse, self.force_other, self.clear_garbled = None, False, False, False
        self.clear_kills = False
        self.told, self.bots = {}, {}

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
            quality = 4 if fields.get("quality") == "epic" and seed not in self.blue else 3
            self.plans[plan] = dict(seed=seed, level=int(fields["level"]), ilvl=int(fields["ilvl"]), quality=quality,
                                    polls=0, instance=self.instance, done=False, ended=False, mode=mode, drain=None,
                                    late=late)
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
            fated = {p["seed"], plan}
            if p["mode"] == "die" or (fated & self.crash and p["polls"] >= 1):
                self.test.running = False
                p["done"] = p["ended"] = True
            elif p["mode"] == "idle":
                continue
            elif not fated & self.hang and p["polls"] >= self.slow.get(p["seed"], self.polls):
                self.finish(plan)

    def launch(self, plan):
        """The run's instance is made: it takes the pending force, once. A setup that fails before `starting` makes
        none."""
        p = self.plans[plan]
        if parties := self.setup.get(p["seed"]):
            p.update(setup=parties.pop(0), stage=self.stages.get(p["seed"], LOGIN))
            if p["stage"][0] not in FROM_ENTRY[1:]:
                return
        p["forced"], self.force = self.force, None

    def finish(self, plan, stopped=False):
        p = self.plans[plan]
        if p["done"]:
            return
        p["done"] = True
        self.test.log("DungeonClear.log", *self.told.get(p["seed"], ()))
        self.test.log("Playerbots.log", *self.bots.get(p["seed"], ()))
        i = p["instance"]
        killed = None if p["seed"] in self.unread else 0 if stopped else 2 if {p["seed"], plan} & self.lose else 5
        record = dict(runId=f"tr-{plan}", planId=plan, instanceId=i, level=p["level"], gearIlvl=p["ilvl"],
                      gearQuality=p["quality"],
                      compSeed=self.wrong.get(p["seed"], p["seed"]), bossesKilled=killed, durationS=60,
                      deaths=[], comp=self.comps.get(p["seed"], A24_PARTIES[1]),
                      settings=dict(restManaPct=65, restHealthPct=0, smartRest=False), watchdog=dict(pauseGraceS=60),
                      result="aborted" if stopped else "success" if killed == 5 else "wipe")
        record.update(self.rested.get(plan, {}))
        if "setup" in p:
            stage, reason = p["stage"]
            record.update(instanceId=i if stage in FROM_ENTRY[1:] else 0, bossesKilled=killed and 0, comp=p["setup"],
                          result="setup_failed", failReason=reason)
            if stage is not None:
                record["setupStage"] = stage
        else:
            self.test.log("Server.log", f"dojo_brc_pool instance={i} pool=900", f"brc_encounter seed={p['seed']}",
                          f"dojo_brc_mech instance={i}")
        with (self.test.runtime / "dc_testruns.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        if "setup" in p and self.setup_kills or {p["seed"], plan} & self.fall:
            self.test.running, p["ended"] = False, True
            return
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


    def spans(self, text, *plans):
        self.path.write_bytes(text.encode("utf-8"))
        return sets.dc_spans(self.path, plans)

    def test_a_plan_s_part_of_the_log_runs_from_its_launch_line_through_its_end_line(self):
        """What other components wrote in between belongs to it; the line that refused a launch before it doesn't."""
        text = self.WORLD_1 + self.WORLD_2
        lines = text.splitlines()
        self.assertEqual(self.spans(text, "tp-20261222-090000", "tp-10"),
                         {"tp-20261222-090000": (tuple(lines[2:5]), None), "tp-10": (tuple(lines[5:7]), None)})

    def test_a_plan_without_both_of_its_lines_has_no_part_and_the_missing_one_is_named(self):
        """tp-1's END line isn't there, and tp-10's is no stand-in for it."""
        refused = self.WORLD_1 + self.WORLD_2.rsplit("2026-12-22 10:00:07", 1)[0]
        self.assertEqual(self.spans(self.WORLD_1 + self.WORLD_2, "tp-1", "tp-20261222-100000", "tp-20261222-110000"),
                         {"tp-1": (None, "no END line"), "tp-20261222-100000": (None, "no END line"),
                          "tp-20261222-110000": (None, "no launch line")})
        self.assertEqual(self.spans(refused, "tp-20261222-100000"), {"tp-20261222-100000": (None, "no launch line")})
        ended = "2026-12-22 09:00:00 TESTPLAN END tp-3 result=stopped runs=0/1 ok=0 fail=0 duration=0s\n"
        self.assertEqual(self.spans(ended, "tp-3"), {"tp-3": (None, "no launch line")})

    def test_a_plan_s_first_launch_and_first_end_bound_its_part(self):
        again = "2026-12-22 09:40:03 TESTPLAN END tp-10 result=completed runs=1/1 ok=1 fail=0 duration=1s\n"
        lines = (self.WORLD_1 + again).splitlines()
        self.assertEqual(self.spans(self.WORLD_1 + again, "tp-10"), {"tp-10": (tuple(lines[5:7]), None)})
        launch = lines[5] + "\n"
        self.assertEqual(self.spans(launch + self.WORLD_1, "tp-10"),
                         {"tp-10": ((lines[5], *lines[:7]), None)})

    def test_without_the_log_no_plan_has_a_part(self):
        self.assertEqual(sets.dc_spans(self.path, ("tp-1", "tp-10")),
                         dict.fromkeys(("tp-1", "tp-10"), (None, "no DungeonClear.log")))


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


ROWS = dict(creature="1", spell_dbc="2")


def built(name, judge="b", rows=ROWS):
    """What a run runs on (basis.read), with `name` for the build's core and binary and `judge` for the Python's
    commit."""
    return dict(revisions=dict(source="b" * 40, core=name), worldserver_sha256=name, layout_sha256="l",
                configs={"modules/a.conf": "1"}, judge=judge * 40, rows_sha256=sets.basis.digest(rows))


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
        self.limit = root / "configs/modules/mod_dungeon_clear.conf"
        self.limit.write_text("DungeonClear.TestRun.PauseGraceS = 60\n", encoding="utf-8")
        # The trace check fails closed: the realm's configs exist, untraced.
        (root / "configs/modules/playerbots.conf").write_text("Playerbots.Enabled = 1\n", encoding="utf-8")
        for slug in ("test-dungeon", "test-dungeon-creatures"):
            (root / "data/sql" / f"{slug}.sql").write_text(SQL, encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay="dungeon-gate", configs=root / "configs", data=root / "data",
                                      logs=self.logs, runtime=self.runtime, roots=dict(build=str(root / "build")),
                                      run_dir=root / "run", server=SimpleNamespace(root_cnf="x"), schemas={})
        self.judged = []
        self.table = sets.Sets(key="brc", label="Test", overlay="dungeon-gate", specs=SPECS,
                               tags=("dojo_brc_pool", "dojo_brc_mech"), slugs=("test-dungeon", "test-dungeon-creatures"),
                               stim_kind="dojo-brc-stim", xp_lines=self.xp_lines, judge=self.judge,
                               cleared=self.cleared, stim_gates=brc.stimulus_gates, hits=())
        self.running = False
        self.source, self.rows = built("abc"), dict(ROWS)
        self.rows_read = []  # each reading before a boot: whether the world was up, and the boots before it
        self.dc = FakeDc(self)
        self.calls = []
        self.live = []  # the live realm's answers, in order; None (empty) once they run out
        self.ra_calls, self.ra_refused = 0, set()  # RA connects counted; those in ra_refused find the world dead
        self.ra_sessions = []  # each RA session's commands, in order
        self.pool = {c: 3 for c in sets.CLASSES}
        self.wear = {}  # what a plan's group wore, (average, lowest member) or the error its reading raises
        self.gear_read = []  # the plans whose group was read, in order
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
            source=patch.object(sets.basis, "read", side_effect=lambda _: (
                dict(self.source, rows_sha256=sets.basis.digest(self.rows)), dict(self.rows))),
            rows=patch.object(sets.basis, "rows", side_effect=self.read_rows),
            judge=patch.object(sets.basis, "named", side_effect=lambda build: self.source["judge"]),
            merges=patch.object(sets.basis, "merges", side_effect=self.merged),
            logs=patch.object(sets.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(sets.presence, "owner_offline", side_effect=self.presence),
            start=patch.object(sets.world, "start", side_effect=self.start),
            stop=patch.object(sets.world, "stop", side_effect=self.stop),
            ra=patch.object(sets.world, "ra", side_effect=self.ra),
            pool=patch.object(sets, "pool_counts", side_effect=lambda layout: dict(self.pool)),
            loaded=patch.object(sets, "missing_rows", return_value={}),
            accounts=patch.object(sets.provision, "ensure_accounts", side_effect=self.accounts),
            gear=patch.object(gear, "worn", side_effect=self.worn),
            time=patch.object(sets, "time", self.clock))
        for p in patches.values():
            p.start()
        self.patches = patches
        self.addCleanup(patch.stopall)

    def worn(self, layout, record, cap):
        """A little below the asked item level, as real groups are, unless `wear` says otherwise."""
        self.gear_read.append(record["planId"])
        found = self.wear.get(record["planId"], (record["gearIlvl"] - 7.0, record["gearIlvl"] - 9.0))
        if callable(found):
            found()
        if isinstance(found, Exception):
            raise found
        return dict(average=found[0], lowest=found[1], looted=0, above=0, members=[])

    def log(self, name, *lines):
        with (self.logs / name).open("a", encoding="utf-8") as f:
            f.writelines(line + "\n" for line in lines)

    def run_through(self, **kw):
        """run_sets, and after each world that ended by itself the resume a person gives with its reason."""
        report = self.run_sets(**kw)
        while "the world ended by itself" in str(report.get("error")):
            report = self.run_sets(resume=Path(report["out"]), reason="read its log")
        return report

    def xp_lines(self, runs, cap):
        return [f"xp runs={len(runs)} cap={cap}"], ""

    @staticmethod
    def cleared(run):
        if run.record is not None and run.record["bossesKilled"] is None:
            return None
        return not run.manual and not run.crashed and run.record["bossesKilled"] == 5

    def judge(self, a, b, stimuli, boots, load_ids):
        self.judged.append(dict(a=a, b=b, stimuli=stimuli, boots=boots, ids=load_ids))
        return [gates.Gate("G1", "pass", "x")]

    def read_rows(self, layout):
        self.rows_read.append((self.running, self.calls.count(("start",))))
        return dict(self.rows)

    def start(self, layout, log=print):
        self.calls.append(("start",))
        self.running = True
        self.dc.force = None  # a new world: no force pending, and no plan of the last one is still running
        for p in self.dc.plans.values():
            p["done"] = p["ended"] = True
        for name in ("Server.log", "Errors.log", "DungeonClear.log", "Playerbots.log"):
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
        for name in ("Server.log", "DungeonClear.log", "Playerbots.log"):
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

    @staticmethod
    def merged(build, judge):
        return [] if build == judge else [dict(number=7, commit="e" * 40, title=f"{build[0]}..{judge[0]}",
                                               sides="binary only")]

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
                                         world_rows=sets.TJS.world_rows, party=sets.TJS.party, limit=sets.TJS.limit,
                                         **kw)
        patch.object(sets, "missing_world_rows", return_value=[]).start()
        return self.table

    def forces_and_starts(self):
        return [t for t in self.dc.sent if t.startswith((".dojo tjs force ", ".dc test plan start "))]

    def test_tjs_forces_each_seed_s_variant_before_its_plan(self):
        """D3 (PM 2026-12-23): set A forces the suns in its first five seeds and the trial in the rest, set B alternates
        from the suns; each force is sent, and answered exactly, before its seed's plan, and its run's instance takes
        it."""
        self.tjs()
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        want = []
        for spec in sets.TJS.specs:
            for seed in spec.seeds():
                want += [f".dojo tjs force {sets.TJS.variants(spec, seed)}", spec.command("tjs", seed)]
        self.assertEqual(self.forces_and_starts(), want)
        self.assertEqual([p["forced"] for p in self.dc.plans.values()], TJS_WORDS)

    def test_tjs_runs_a24_s_seeds_in_their_order_and_the_judge_gets_them_so(self):
        """A24 (PM 2026-12-24): the forces and plans as the console gets them, seed by seed, and set A judged in the
        list's order, which numbers its runs."""
        self.tjs()
        report = self.run_sets()
        self.assertEqual(self.forces_and_starts(), [
            line for word, level, ilvl, seed in
            [("suns", 86, 308, s) for s in (1, 2, 3, 19, 22)] + [("trial", 86, 308, s) for s in (24, 7, 8, 25, 10)]
            + [("suns", 85, 264, 11), ("trial", 85, 264, 12), ("suns", 85, 264, 13), ("trial", 85, 264, 14),
               ("suns", 85, 264, 15)]
            for line in (f".dojo tjs force {word}", f".dc test plan start tjs total=1 concurrent=1 level={level} "
                                                    f"ilvl={ilvl} quality=epic seed={seed}")])
        self.assertTrue(report["ok"], report)
        [judged] = self.judged
        self.assertEqual([r.record["compSeed"] for r in judged["a"]], [1, 2, 3, 19, 22, 24, 7, 8, 25, 10])
        self.assertEqual([r.record["compSeed"] for r in judged["b"]], [11, 12, 13, 14, 15])

    def test_a_partial_tjs_run_takes_the_first_seeds_of_the_list(self):
        self.tjs()
        self.run_sets(seeds={"A": 4})
        self.assertEqual(self.seeds_started(), [1, 2, 3, 19])

    def test_a_run_whose_party_breaks_the_set_s_rule_is_not_the_registered_run(self):
        """A24: dungeon-clear substitutes a class its pool lacks, so the recorded party can differ from the seed's. A
        break stops the sets as another compSeed does: no run of the sample, no verdict from it, and its seed is
        left to run again; its clear is never kept."""
        for seed, party, word in ((1, A24_REPLACED[4], "healer"), (2, A24_REPLACED[9], "healer"),
                                  (3, comp("warrior prot tank", "priest holy heal", "mage fire dps", "hunter bm dps",
                                           "shaman ele dps"), "melee"), (24, A24_REPLACED[6], "healer")):
            with self.subTest(seed=seed, word=word):
                self.setUp()
                self.tjs()
                self.dc.comps = {seed: party}
                report = self.run_sets()
                self.assertFalse(report["ok"])
                self.assertIn("is not the seed's run", report.get("error", ""))
                self.assertIn(word, report["error"])
                ran = TJS_SEEDS[:TJS_SEEDS.index(seed)]
                self.assertEqual(self.seeds_started(), [*ran, seed])
                state = self.state_of(report)
                self.assertEqual([r["seed"] for r in state["runs"]], list(ran))
                self.assertEqual([f["seed"] for f in state["faults"]], [seed])
                self.assertEqual((self.judged, report.get("gates")), ([], None))
                self.assertEqual(report["left"], {"A": 10 - len(ran), "B": 5})
                self.dc.comps = {}
                report = self.run_sets(resume=Path(report["out"]))
                self.assertTrue(report["ok"], report)
                self.assertEqual(self.seeds_started()[len(ran) + 1], seed)

    def test_a_stopped_or_cut_off_run_s_party_is_checked_too(self):
        """A24: the record of a run stopped at the hard cap, and one read only when the sets settle."""
        with self.subTest("stopped at the cap"):
            self.tjs()
            self.dc.hang, self.dc.comps = {2}, {2: A24_REPLACED[4]}
            report = self.run_sets()
            self.assertIn("healer", report.get("error", ""))
            self.assertEqual([r["seed"] for r in self.state_of(report)["runs"]], [1])
        with self.subTest("cut off"):
            self.setUp()
            self.tjs()
            self.dc.hang, self.dc.comps = {2}, {2: A24_REPLACED[4]}
            out = self.run_killed(lambda: self.dc.plans.get("tp-2", {}).get("polls", 0) >= 1)
            self.dc.finish("tp-2")
            self.live = ["owner online"]
            report = self.run_sets(resume=out)
            state = self.state_of(report)
            self.assertEqual([r["seed"] for r in state["runs"]], [1])
            self.assertIn("healer", state["faults"][-1]["why"])

    def test_the_party_rule_holds_set_a_alone(self):
        """Set B's seed 11 draws a druid healer, and its clear is judged; BRC and ToT name no rule."""
        self.tjs()
        self.dc.comps = {11: A24_REPLACED[4], 12: A24_REPLACED[9]}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(self.judged[0]["b"]), 5)
        self.setUp()
        self.dc.comps = {seed: A24_REPLACED[4] for seed in (1, 2, 3, 11, 12, 16)}
        self.assertTrue(self.run_sets()["ok"])

    @staticmethod
    def as_before(out):
        """The run's state as a runner from before the seed lists and the modes left it."""
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        for key in ("set_seeds", "mode"):
            state.pop(key, None)
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        return (out / "state.json").read_bytes()

    def test_a_state_from_before_the_seed_lists_resumes_on_the_seeds_it_began_with(self):
        table = sets.TOTT
        self.table = dataclasses.replace(self.table, key=table.key, label=table.label, specs=FULL)
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        self.as_before(out)
        report = self.run_sets(resume=out)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started(), list(range(1, 17)))
        self.as_before(out)
        self.assertEqual(sets.rejudge(self.layout, self.table, out)["gates"], report["gates"])

    def test_a_brc_or_tott_state_from_before_the_seed_lists_is_refused(self):
        """Round 3 judges parties 17 to 31 (PM 2026-12-24): rounds 1 and 2 ran 1 to 15, and their fixes were built from
        those deaths. No finished or half-run round goes on, or is judged, as round 3. The judge of a round's own commit
        still reads it. The same for ToT's runs on seeds 1 to 3, since its set A moved to 17 to 26."""
        for shipped, live in itertools.product((sets.BRC, sets.TOTT), ([None, None, "owner online"], [])):
            self.setUp()
            self.table = dataclasses.replace(self.table, key=shipped.key, label=shipped.label, specs=FULL)
            self.live = list(live)
            out = Path(self.run_sets()["out"])
            before = self.as_before(out)
            table = dataclasses.replace(self.table, specs=shipped.specs)
            for judge_again in (False, True):
                with self.subTest(table=shipped.key, finished=not live, judge_again=judge_again):
                    self.live = ["owner online"]  # a version that takes the state starts nothing
                    with self.assertRaisesRegex(LayoutError, "began with set A's seeds 1, .*17, 18, .*start a new one"):
                        if judge_again:
                            sets.rejudge(self.layout, table, out)
                        else:
                            sets.run(self.layout, table, resume=out, log=lambda _: None)
                    self.assertEqual((out / "state.json").read_bytes(), before)

    def test_a_state_that_names_no_seeds_began_on_the_old_ones_whatever_its_table_holds_now(self):
        """Re-review R2: every set before the seed lists ran 1 to 10, 11 to 15 and 16. A table whose range moved since
        never takes such a run for its own, though the state holds the same number of runs."""
        a, b, s5 = (sets.SetSpec("A", 82, 245, 1, 10), sets.SetSpec("B", 80, 232, 11, 5),
                    sets.SetSpec("S5", 81, 245, 16, 1))
        self.table = dataclasses.replace(self.table, specs=(a, b, s5))
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        before = self.as_before(out)
        for specs, began in (((dataclasses.replace(a, seed=17), b, s5), "set A's seeds 1, 2, 3, 4, 5, 6, 7, 8, 9, 10;"),
                             ((a, dataclasses.replace(b, seed=27), s5), "set B's seeds 11, 12, 13, 14, 15;"),
                             ((a, b, dataclasses.replace(s5, seed=17)), "set S5's seeds 16;")):
            table = dataclasses.replace(self.table, specs=specs)
            for judge_again in (False, True):
                with self.subTest(began=began, judge_again=judge_again):
                    (out / "state.json").write_bytes(before)
                    self.live = ["owner online"]  # a version that takes the state starts nothing
                    with self.assertRaisesRegex(LayoutError, began):
                        if judge_again:
                            sets.rejudge(self.layout, table, out)
                        else:
                            sets.run(self.layout, table, resume=out, log=lambda _: None)
                    self.assertEqual((out / "state.json").read_bytes(), before)
        self.live = []
        self.assertTrue(self.run_sets(resume=out)["ok"])
        self.assertEqual(self.seeds_started(), list(range(1, 17)))

    def test_a_tjs_state_with_other_seeds_is_refused(self):
        """A24: a run begun on seeds 1 to 10 never goes on as the listed set, though the seeds it ran so far are in
        both; nor does one that holds the same seeds in another order."""
        self.tjs()
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        out = Path(report["out"])
        self.assertEqual([r["seed"] for r in self.state_of(report)["runs"]], [1, 2])
        self.live = ["owner online"]
        self.assertEqual(self.run_sets(resume=out)["paused"], "owner online")
        listed = json.loads((out / "state.json").read_text(encoding="utf-8"))
        cases = {"from before the lists": self.as_before(out)}
        for name, seeds in (("another order", [1, 2, 3, 19, 22, 24, 7, 8, 10, 25]), ("fewer", [1, 2, 3])):
            cases[name] = json.dumps(dict(listed, set_seeds={"A": seeds, "B": [11, 12, 13, 14, 15]})).encode()
        cases["set B's"] = json.dumps(dict(listed, set_seeds={"A": list(TJS_SEEDS), "B": [11, 12]})).encode()
        for name, state in cases.items():
            for judge_again in (False, True):
                with self.subTest(state=name, judge_again=judge_again):
                    (out / "state.json").write_bytes(state)
                    self.live = ["owner online"]  # a version that takes the state starts nothing
                    with self.assertRaisesRegex(LayoutError, "seeds.*start a new one"):
                        if judge_again:
                            sets.rejudge(self.layout, self.table, out)
                        else:
                            sets.run(self.layout, self.table, resume=out, log=lambda _: None)
                    self.assertEqual((out / "state.json").read_bytes(), state)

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
        drops mid-clear or the connect is refused: the session ends, a resume with its reason runs the seed again, and
        the fault says why no clear came."""
        for how in ("RA drops mid-clear", "the connect is refused"):
            with self.subTest(how=how):
                self.setUp()
                self.tjs()
                self.dc.refuse = {1: 1}
                if how == "RA drops mid-clear":
                    self.dc.clear_kills = True
                else:
                    self.ra_refused = {3}  # seed 1's force, plan and clear each open their own session (#721)
                report = self.run_through()
                self.assertTrue(report["ok"], report)
                self.assertEqual([c[0] for c in self.calls].count("start"), 2)
                self.assertEqual(len(self.starts()), 16)
                state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
                self.assertEqual([(f["seed"], f["force"]) for f in state["faults"]], [(1, "world down")])

    def test_a_world_that_went_down_before_the_launch_needs_no_clear(self):
        """A new world holds no force: the seed's rerun in it forces again, with no clear sent to either world."""
        self.tjs()
        self.dc.die = {1: 1}
        report = self.run_through()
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

    def test_a_pause_limit_the_scenarios_left_behind_is_refused_before_any_boot(self):
        for text in ("DungeonClear.TestRun.PauseGraceS = 300\n", "DungeonClear.Other = 60\n", None):
            with self.subTest(text):
                self.limit.write_text(text, encoding="utf-8") if text else self.limit.unlink()
                with self.assertRaisesRegex(LayoutError, r"mod_dungeon_clear\.conf.*DungeonClear\.TestRun\.PauseGraceS"
                                                         r".*60"):
                    self.run_sets()
                self.assertFalse(self.running)
                self.assertEqual(list((self.root / "data/runs").iterdir()), [])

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
            ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 quality=epic seed=1",
            ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 quality=epic seed=2",
            ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 quality=epic seed=3",
            ".dc test plan start brc total=1 concurrent=1 level=80 ilvl=232 quality=epic seed=11",
            ".dc test plan start brc total=1 concurrent=1 level=80 ilvl=232 quality=epic seed=12",
            ".dc test plan start brc total=1 concurrent=1 level=81 ilvl=245 quality=epic seed=16"])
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
        patch.object(sets.world.mysql, "pid_alive", side_effect=lambda pid, image="": self.running and pid == 4242).start()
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

    def one(self, until=lambda plan, run: None, seed=1, **on):
        """One run of set A by run_one itself, as a caller with a hook of its own has it, in a world that is up."""
        self.start(self.layout)
        return sets.run_one(lambda: self.ra(self.layout), self.layout, self.table, SPECS[0], seed, lambda _: None,
                            until=until, **on)

    def test_every_way_a_launched_run_ends_is_told_apart(self):
        """The table of #815's review (I2): the hook's end had no name, and without a record it read as a crash."""
        self.dc.hang, self.dc.slow_stop, self.dc.crash = {"tp-2", "tp-3", "tp-4"}, {"tp-3"}, {"tp-5"}
        hook = dict(until=lambda plan, run: "seen enough")
        for name, on, want in (("a normal end", {}, (None, True, False, False, False)),
                               ("the hook, with a record", hook, ("seen enough", True, False, False, False)),
                               ("the hook, without one", hook, ("seen enough", False, False, True, False)),
                               ("the cap", {}, (None, True, True, False, False)),
                               ("a crash", {}, (None, False, False, True, True))):
            with self.subTest(name):
                got = self.one(**on)
                self.assertEqual((got.get("ended"), got["record"] is not None, got["manual"], got["crashed"],
                                  got["world_gone"]), want)

    def test_a_set_s_run_keeps_the_fields_it_had(self):
        report = self.run_sets()
        [first, *_] = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))["runs"]
        self.assertEqual(set(first), {"set", "seed", "session", "plan", "run", "record", "gear", "manual", "crashed",
                                      "bots"})

    def test_the_caller_knows_the_hook_s_reason_before_the_stop(self):
        self.dc.hang, told = {1}, []
        self.one(lambda plan, run: f"{plan} {run} is over", on_stop=lambda plan: told.append("the cap"),
                 on_end=lambda plan, why: told.append((plan, why, [t for t in self.dc.sent if " stop " in t])))
        self.assertEqual(told, [("tp-1", "tp-1 tr-tp-1 is over", [])])
        self.assertIn(".dc test plan stop tp-1", self.dc.sent)

    def test_the_cap_is_no_end_of_the_hook_s(self):
        self.dc.hang, told = {1}, []
        self.one(on_stop=lambda plan: told.append(plan), on_end=lambda plan, why: told.append("the hook"))
        self.assertEqual(told, ["tp-1"])

    def test_the_hook_is_asked_of_a_launched_run_only_and_never_of_one_that_is_over(self):
        asked = []
        self.dc.late = {1: 3}
        self.one(lambda plan, run: asked.append((plan, run, self.dc.plans["tp-1"]["polls"])))
        self.assertEqual(asked, [("tp-1", "tr-tp-1", 0), ("tp-1", "tr-tp-1", 1)])

    def test_a_hook_that_raises_leaves_the_plan_to_its_caller(self):
        self.dc.hang = {1}

        def broken(plan, run):
            raise ValueError("torn line")
        with self.assertRaisesRegex(ValueError, "torn line"):
            self.one(broken)
        self.assertEqual([t for t in self.dc.sent if " stop " in t], [])
        self.assertTrue(self.running)

    def test_a_crash_fails_its_run_and_the_next_boot_resumes_at_the_next_seed(self):
        self.dc.crash = {2}
        report = self.run_through()
        self.assertEqual([t.split()[-1] for t in self.starts()],
                         ["seed=1", "seed=2", "seed=3", "seed=11", "seed=12", "seed=16"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        [j] = self.judged
        self.assertEqual([(r.crashed, r.record is None) for r in j["a"]], [(False, False), (True, True), (False, False)])
        self.assertEqual(len(j["boots"]), 2)
        self.assertEqual(report["crashed"], 1)

    # A world that ends by itself (PM, 2026-12-24)

    BY_GUARD = "held by the guard (wow)"

    @staticmethod
    def ends(doc):
        """Each world that ended by itself in a report or a state: where it did, and its reason."""
        return [(end["when"], end.get("reason")) for end in doc.get("world_ended", [])]

    def gone_after(self, runs, then=lambda: None):
        """The world goes down once `runs` runs have started and the last of them is over."""
        presence, gone = self.presence, []

        def online(*args, **kw):
            if len(self.starts()) == runs and self.running and not gone:
                gone.append(runs)
                self.running = False
                then()
            return presence(*args, **kw)
        return patch.object(sets.presence, "owner_offline", side_effect=online)

    def spoil_void_file(self, *_):
        [path] = self.set_folders()
        (path.parent / sets.VOID_FILE).write_text("{", encoding="utf-8")

    def assert_needs_a_reason(self, out, when):
        with self.assertRaisesRegex(LayoutError, f"the world ended by itself {when}.*--reason"):
            self.run_sets(resume=out)
        with self.assertRaisesRegex(LayoutError, f"the world ended by itself {when}.*--reason"):
            sets.rejudge(self.layout, self.table, out)

    def assert_ended_by_itself(self, report, when, seeds):
        """The sets stopped there: nothing more started, the world is named with its place and its last log, and nothing
        but a resume with a written reason goes on, whose reason every later report has."""
        out = Path(report["out"])
        self.assertRegex(report["error"], rf"the world ended by itself {when}; its last log: .*[\\/]s1[\\/]Server\.log")
        self.assertEqual(report["error"].count("its last log"), 1)
        self.assertTrue((out / "s1/Server.log").is_file())
        self.assertEqual((self.seeds_started(), report["ok"], report["paused"]), (seeds, False, None))
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        before = {path: path.read_bytes() for path in (out / "state.json", out / "report.json")}
        for reason in (None, "", "  "):
            with self.assertRaisesRegex(LayoutError, f"the world ended by itself {when}.*--reason"):
                self.run_sets(resume=out, reason=reason)
        with self.assertRaisesRegex(LayoutError, f"the world ended by itself {when}.*--reason"):
            sets.rejudge(self.layout, self.table, out)
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        report = self.run_sets(resume=out, reason=" a stack overflow in the map thread ")
        self.assertNotIn("error", report)
        self.assertEqual(report["left"], {})
        for judged in (report, sets.rejudge(self.layout, self.table, out)):
            [crash] = judged["world_ended"]
            self.assertEqual(crash["reason"], "a stack overflow in the map thread")
        return report

    def test_a_world_gone_under_a_run_stops_the_sets_and_the_run_stays_lost(self):
        self.dc.crash = {2}
        report = self.assert_ended_by_itself(self.run_sets(), "under set A seed 2", [1, 2])
        self.assertEqual((self.seeds_started(), report["crashed"]), ([1, 2, 3, 11, 12, 16], 1))
        [crash] = report["world_ended"]
        self.assertEqual({key: crash[key] for key in ("set", "seed", "plan", "session")},
                         dict(set="A", seed=2, plan="tp-2", session="s1"))

    def test_a_world_gone_before_a_launch_stops_the_sets_and_the_seed_runs_again(self):
        self.dc.die = {2: 1}
        report = self.assert_ended_by_itself(self.run_sets(), "before set A seed 2 launched", [1, 2])
        self.assertEqual((self.seeds_started(), report["faults"], report["crashed"]), ([1, 2, 2, 3, 11, 12, 16], 1, 0))

    def test_a_world_gone_between_two_runs_stops_the_sets(self):
        self.live = [None, None]
        presence = self.presence

        def after_the_second(*args, **kw):
            if len(self.starts()) == 2:
                self.running = False
            return presence(*args, **kw)
        with patch.object(sets.presence, "owner_offline", side_effect=after_the_second):
            report = self.run_sets()
        report = self.assert_ended_by_itself(report, "after set A seed 2", [1, 2])
        self.assertEqual((self.seeds_started(), report["crashed"]), ([1, 2, 3, 11, 12, 16], 0))

    def test_a_world_that_dies_under_one_of_the_runner_s_own_commands_stops_the_sets_too(self):
        self.ra_refused = {2}  # seed 2's start
        report = self.run_sets()
        self.assertIn("No connection could be made", report["error"])
        self.assert_ended_by_itself(report, "at set A seed 2", [1])

    def test_new_sets_name_an_earlier_run_whose_world_ended_by_itself(self):
        """PM, 2026-12-30: a person starts them, so they may; but every report says of the earlier folder that its world
        ended by itself, where and when, and why once somebody has written it."""
        self.dc.crash = {"tp-2"}
        first = self.run_sets()
        name, said = Path(first["out"]).name, []
        self.assertNotIn("earlier_ends", first)
        self.live = [None, "owner online"]
        paused = sets.run(self.layout, self.table, log=said.append)
        ended = dict(folder=name, when="under set A seed 2", at="20261222_120000")
        self.assertEqual((paused["paused"], paused.get("earlier_ends")), ("owner online", [ended]))
        self.assertTrue([line for line in said if name in line and "ended by itself under set A seed 2" in line], said)
        report = self.run_sets(resume=Path(paused["out"]))
        self.assertTrue(report["ok"], report)
        [listed] = [a for a in report["attempts"] if a["folder"] == name]
        self.assertEqual((report.get("earlier_ends"), self.ends(listed)), ([ended], [("under set A seed 2", None)]))
        self.run_sets(resume=Path(first["out"]), reason="read its log")
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(again.get("earlier_ends"), [dict(ended, reason="read its log")])

    def without_a_raw_error(self):
        try:
            return self.run_sets()
        except (OSError, KeyError, TypeError) as error:
            self.fail(f"a raw {type(error).__name__}: {error}")

    def test_an_earlier_run_whose_world_s_end_nobody_can_read_is_named_as_unread(self):
        """M3 of #826's third review: it stopped every new set of the build with a raw error."""
        sound = dict(when="under set A seed 2", at="20261222_120000", session="s1", log="x")
        for name, ended in (("no list", 5), ("a string", "x"), ("no entry", ["x"]), ("no place", [dict(sound, when=None)]),
                            ("no time", [{k: v for k, v in sound.items() if k != "at"}]),
                            ("no word", [dict(sound, reason=None)]), ("the second", [sound, {}])):
            with self.subTest(name=name):
                self.setUp()
                self.dc.crash = {"tp-2"}
                first = Path(self.run_sets()["out"])
                state = json.loads((first / "state.json").read_text(encoding="utf-8"))
                (first / "state.json").write_text(json.dumps(dict(state, world_ended=ended)), encoding="utf-8")
                self.dc.crash = set()
                report = self.without_a_raw_error()
                self.assertTrue(report["ok"], report.get("error"))
                self.assertEqual([a for a in report["attempts"] if a["folder"] == first.name],
                                 [dict(folder=first.name, unread="state.json unreadable")])
                self.assertNotIn("earlier_ends", report)

    def test_a_world_s_end_is_written_down_though_the_records_cannot_be_read_then(self):
        """M1 of #826's third review: whether the run was over is asked first, and that error hid the end."""
        find, self.dc.crash = sets.find_record, {"tp-2"}

        def locked(layout, plan):
            if not self.running:
                raise PermissionError(13, "Permission denied")
            return find(layout, plan)
        with patch.object(sets, "find_record", side_effect=locked):
            report = self.without_a_raw_error()
        self.assertIn("the world ended by itself after set A seed 2", report["error"])
        self.assertEqual(self.ends(report), [("after set A seed 2", None)])
        self.assert_needs_a_reason(Path(report["out"]), "after set A seed 2")
        self.run_sets(resume=Path(report["out"]), reason="read its log")
        self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])

    def test_a_world_that_ended_under_the_last_run_is_not_judged_before_its_reason_is_written(self):
        self.dc.crash = {16}
        report = self.run_sets()
        self.assertEqual((report["left"], self.judged), ({}, []))
        self.assert_ended_by_itself(report, "under set S5 seed 16", [1, 2, 3, 11, 12, 16])

    def test_each_world_that_ends_by_itself_needs_a_reason_of_its_own(self):
        self.dc.crash = {2, 12}
        out = Path(self.run_sets()["out"])
        report = self.run_sets(resume=out, reason="first")
        self.assertRegex(report["error"], r"by itself under set B seed 12; its last log: .*s2")
        with self.assertRaisesRegex(LayoutError, "under set B seed 12.*--reason"):
            self.run_sets(resume=out)
        report = self.run_sets(resume=out, reason="second")
        self.assertEqual([(c["seed"], c["reason"]) for c in report["world_ended"]], [(2, "first"), (12, "second")])

    def test_a_reason_without_such_an_end_is_refused(self):
        with self.assertRaisesRegex(LayoutError, "no world of this run ended by itself"):
            self.run_sets(reason="why not")
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        with self.assertRaisesRegex(LayoutError, "no world of this run ended by itself"):
            self.run_sets(resume=out, reason="why not")

    def named_late(self, plan, seed=2, state="run launched"):
        """The guard names an attempt while the runner waits, its world gone."""
        tick, named = self.clock.on_sleep, []

        def on_sleep():
            tick()
            if not self.running and self.clock.last == sets.GUARD_WAIT_S and not named:
                named.append(plan)
                [path] = self.set_folders()
                self.note(path.parent, dict(plan=plan, set="A", seed=seed, state=state))
        self.clock.on_sleep = on_sleep

    def test_a_world_the_guard_held_is_no_crash_even_if_it_says_so_a_moment_later(self):
        """Its end is kept with the guard's word as its reason, and every report lists it (PM, 2026-12-25)."""
        self.assertEqual(sets.GUARD_WAIT_S, 10)
        for mode, when in (("crash", "under set A seed 2"), ("die", "before set A seed 2 launched")):
            with self.subTest(mode):
                self.setUp()
                self.dc.crash, self.dc.die = ({"tp-2"}, {}) if mode == "crash" else (set(), {2: 1})
                self.named_late("tp-2")
                report = self.run_sets()
                self.assertNotIn("error", report)
                for doc in (report, self.state_of(report), sets.rejudge(self.layout, self.table, Path(report["out"]))):
                    self.assertEqual(self.ends(doc), [(when, self.BY_GUARD)])
                self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])

    def test_a_hold_of_a_plan_the_runner_never_read_excuses_its_world_s_end(self):
        """The world went away under the command that starts the plan; the guard read the plan in the world's log."""
        self.ra_refused = {2}  # seed 2's start
        self.named_late("tp-2b", state=self.NOT_NOTED)
        report = self.run_sets()
        self.assertIn("No connection could be made", report["error"])
        self.assertNotIn("by itself", report["error"])
        self.assertEqual(self.ends(report), [("at set A seed 2", self.BY_GUARD)])
        self.assertEqual(self.run_sets(resume=Path(report["out"]))["left"], {})

    def test_a_late_void_of_another_attempt_excuses_no_end(self):
        self.dc.crash = {"tp-2"}
        self.named_late("tp-1", seed=1)
        report = self.run_sets()
        self.assertIn("the world ended by itself under set A seed 2", report["error"])
        self.assertEqual(self.seeds_started(), [1, 2])

    def test_a_world_gone_when_the_owner_comes_online_is_no_mere_pause(self):
        def online(*args, **kw):
            if len(self.starts()) == 2:
                self.running = False
                return "owner online"
        with patch.object(sets.presence, "owner_offline", side_effect=online):
            report = self.run_sets()
        self.assert_ended_by_itself(report, "after set A seed 2", [1, 2])

    def test_any_runner_s_sessions_go_by_the_same_rule(self):
        """The Blackrock Caverns diagnosis has sessions and a state of its own, with no voids in it."""
        for held, plan, attempt, goes_on in (("tp-1", "tp-1", True, True), ("tp-1", None, False, False),
                                             ("tp-2", None, True, True), ("tp-1", None, True, False),
                                             (None, "tp-1", True, False)):
            with self.subTest(held=held, plan=plan, attempt=attempt):
                self.setUp()
                out = self.root / "data/runs/x-brc-diag-1"
                out.mkdir(parents=True)
                state = dict(sessions=[], runs=[dict(set="karsh", seed=1, plan="tp-1")], faults=[])
                sessions = sets.Sessions(self.layout, out, state, "BRC diagnosis", lambda _: None)
                sessions.live, sessions.up = dict(name="s1", started_at=0.0), True
                if held:
                    self.note(out, dict(plan=held, set="karsh", seed=1, state="launched"))
                at = dict(when="under Karsh seed 1", set="karsh", seed=1, plan=plan)
                if goes_on:
                    sessions.by_itself(at, attempt)
                    self.assertIsNone(sessions.live)
                else:
                    with self.assertRaisesRegex(sets.WorldEnded, "ended by itself under Karsh seed 1"):
                        sessions.by_itself(at, attempt)
                [end] = json.loads((out / "state.json").read_text(encoding="utf-8"))["world_ended"]
                self.assertEqual((end["session"], "held by the guard" in end.get("reason", "")), ("s1", goes_on))

    def test_a_world_that_dies_while_its_bot_pool_is_counted_ended_by_itself(self):
        def dies(layout):
            self.running = False
            return {1: 0}
        with patch.object(sets, "pool_counts", side_effect=dies):
            report = self.run_sets()
        self.assertRegex(report["error"], "the world ended by itself at set A seed 1; .*add-class pool")
        self.assertEqual((len(report["world_ended"]), self.starts()), (1, []))

    def test_a_later_boot_that_never_came_up_is_no_crash_either(self):
        self.dc.crash = {"tp-2"}
        self.hold("tp-2")
        start, boots = sets.world.start, []

        def once(*args, **kw):
            boots.append(1)
            if len(boots) > 1:
                raise sets.world.WorldError("it did not start")
            return start(*args, **kw)
        with patch.object(sets.world, "start", side_effect=once):
            report = self.run_sets()
        self.assertEqual((report["error"], self.ends(report), len(boots)),
                         ("it did not start", [("under set A seed 2", self.BY_GUARD)], 2))

    def test_a_seed_held_too_often_whose_world_is_gone_stops_for_the_voids_alone(self):
        """The guard says why the world is gone; the cap has its own words, and no reason is asked for."""
        for fate in (dict(crash={"tp-2", "tp-3", "tp-4"}), dict(die={2: 3})):  # under its run, or before the launch
            with self.subTest(**fate):
                self.setUp()
                for mode, value in fate.items():
                    setattr(self.dc, mode, value)
                self.hold("tp-2", "tp-3", "tp-4")
                report = self.run_sets()
                self.assertIn("3 void attempts", report["error"])
                self.assertNotIn("by itself", report["error"])
                self.assertEqual([reason for _, reason in self.ends(report)], [self.BY_GUARD] * 3)

    def test_a_guard_file_nobody_can_read_is_its_own_error_and_the_end_is_not_forgotten(self):
        self.dc.crash = {"tp-2"}
        report = self.run_killed_guard_file()
        self.assertIn("unreadable", report["void_error"])
        self.assertNotIn("by itself", str(report.get("error")))
        out = Path(report["out"])
        (out / sets.VOID_FILE).unlink()
        with self.assertRaisesRegex(LayoutError, "the world ended by itself under set A seed 2.*--reason"):
            self.run_sets(resume=out)
        self.note(out, dict(plan="tp-2", set="A", seed=2, state="run launched"))
        report = self.run_sets(resume=out)  # held, as the mended file says: no reason to give
        for doc in (report, self.state_of(report)):
            self.assertEqual(self.ends(doc), [("under set A seed 2", self.BY_GUARD)])
        self.assertEqual((self.seeds_started(), report["left"]), ([1, 2, 2, 3, 11, 12, 16], {}))

    def test_a_crash_beside_a_guard_file_nobody_can_read_is_written_down_too(self):
        """Review I1: the guard writes such a file itself when it cannot name an attempt, so it says nothing of a crash."""
        for runs, when in ((2, "after set A seed 2"), (6, "after set S5 seed 16")):
            with self.subTest(runs=runs):
                self.setUp()
                with self.gone_after(runs, self.spoil_void_file):
                    report = self.run_sets()
                out = Path(report["out"])
                self.assertIn("unreadable", report["void_error"])
                self.assertEqual((self.ends(report), report["ok"], self.judged), ([(when, None)], False, []))
                (out / sets.VOID_FILE).unlink()
                self.assert_needs_a_reason(out, when)
                self.assertTrue(self.run_sets(resume=out, reason="read its log")["ok"])

    def test_a_crash_before_a_launch_beside_a_guard_file_nobody_can_read_is_written_down_too(self):
        self.dc.die = {2: 1}
        self.hold("tp-2", write=self.spoil_void_file)
        report = self.run_sets()
        self.assertIn("unreadable", report["void_error"])
        self.assertEqual(self.ends(report), [("at set A seed 2", None)])
        out = Path(report["out"])
        (out / sets.VOID_FILE).unlink()
        self.assert_needs_a_reason(out, "at set A seed 2")

    def test_ctrl_c_in_the_wait_after_the_last_run_writes_no_pass(self):
        """Review I2: nothing is left and nothing was an error, but the world's end has no reason yet."""
        self.dc.crash = {16}
        tick = self.clock.on_sleep

        def on_sleep():
            tick()
            if not self.running and self.clock.last == sets.GUARD_WAIT_S:
                raise KeyboardInterrupt
        self.clock.on_sleep = on_sleep
        with self.assertRaises(KeyboardInterrupt):
            sets.run(self.layout, self.table, log=lambda _: None)
        self.clock.on_sleep = tick
        [path] = self.set_folders()
        report = json.loads((path.parent / "report.json").read_text(encoding="utf-8"))
        self.assertEqual((report["ok"], self.ends(report), self.judged), (False, [("under set S5 seed 16", None)], []))
        self.assert_needs_a_reason(path.parent, "under set S5 seed 16")
        self.assertTrue(self.run_sets(resume=path.parent, reason="read its log")["ok"])

    def test_a_hold_excuses_no_end_once_its_attempt_is_over(self):
        """PM, 2026-12-25: the guard ends the runner before it shuts a world down, so this one crashed."""
        self.hold("tp-2")
        with self.gone_after(2):
            report = self.run_sets()
        self.assertIn("the world ended by itself after set A seed 2", report.get("error", ""))
        self.assertEqual([end["plan"] for end in report["world_ended"]], [None])
        self.assertEqual(self.named(report), self.listed(("tp-2", "A", 2)))
        self.assert_needs_a_reason(Path(report["out"]), "after set A seed 2")
        report = self.run_sets(resume=Path(report["out"]), reason="read its log")
        self.assertEqual((self.seeds_started(), report["left"]), ([1, 2, 2, 3, 11, 12, 16], {}))

    def test_a_hold_excuses_no_end_once_its_attempt_was_a_fault_either(self):
        def online(*args, **kw):
            if len(self.dc.plans) == 2 and self.running:
                self.running = False
        self.dc.refuse = {2: 1}
        self.hold("tp-2")
        with patch.object(sets.presence, "owner_offline", side_effect=online):
            report = self.run_sets()
        self.assertEqual([(end["when"], end["plan"], end.get("reason")) for end in report.get("world_ended", [])],
                         [("after set A seed 2", None, None)])
        self.assertIn("the world ended by itself after set A seed 2", report.get("error", ""))

    def test_a_hold_excuses_no_end_that_came_with_the_run_s_record(self):
        """PM, 2026-12-30: the run was over, also where its record and the end fall into one poll of the runner's: a run
        of the sample, a failed setup, and one its group's gear ruled out."""
        for how in ("run", "setup", "gear"):
            with self.subTest(how):
                self.setUp()
                if how == "setup":
                    self.tjs()
                    self.dc.setup, self.dc.setup_kills = {2: [[]]}, True
                else:
                    self.dc.fall, self.wear = {"tp-2"}, {"tp-2": (196.0, 193.0)} if how == "gear" else {}
                self.named_late("tp-2")
                report = self.run_sets()
                self.assertEqual([(end["when"], end["plan"], end.get("reason")) for end in report["world_ended"]],
                                 [("after set A seed 2", None, None)])
                self.assertIn("the world ended by itself after set A seed 2", report.get("error", ""))
                self.assertEqual((self.seeds_started(), self.named(report)), ([1, 2], self.listed(("tp-2", "A", 2))))
                self.assert_needs_a_reason(Path(report["out"]), "after set A seed 2")
                self.dc.setup_kills = False
                self.run_sets(resume=Path(report["out"]), reason="read its log")
                self.assertEqual(self.seeds_started()[:4], [1, 2, 2, 3])

    def test_nor_does_a_hold_of_a_plan_the_run_never_had(self):
        self.dc.fall = {"tp-2"}
        self.named_late("tp-2b", state=self.NOT_NOTED)
        report = self.run_sets()
        self.assertEqual(self.ends(report), [("after set A seed 2", None)])
        self.assertIn("the world ended by itself after set A seed 2", report.get("error", ""))

    def test_before_a_plan_is_known_only_a_name_that_is_new_to_the_run_excuses_an_end(self):
        """Review M1: neither a hold taken long ago nor one of the attempt before that the guard names late."""
        self.ra_refused = {2}  # seed 2's start
        self.named_late("tp-1", seed=1)
        report = self.run_sets()
        self.assertEqual(self.ends(report), [("at set A seed 2", None)])
        self.assertIn("the world ended by itself at set A seed 2", report["error"])
        self.setUp()
        self.ra_refused = {4}  # seed 3's start: seed 2 ran twice
        self.hold("tp-2")
        report = self.run_sets()
        self.assertEqual(self.ends(report), [("at set A seed 3", None)])
        self.assertIn("the world ended by itself at set A seed 3", report["error"])

    def test_nor_does_the_name_of_an_attempt_that_was_a_fault(self):
        self.dc.refuse, self.ra_refused = {2: 1}, {3}  # tp-2 never launched, and seed 2's next start finds no world
        self.named_late("tp-2", state="plan started")
        report = self.run_sets()
        self.assertEqual(self.ends(report), [("at set A seed 2", None)])

    def test_an_error_between_two_runs_names_the_run_that_was_over(self):
        def broken(*args, **kw):
            if len(self.starts()) == 2 and self.running:
                self.running = False
                raise OSError("no answer")
        with patch.object(sets.presence, "owner_offline", side_effect=broken):
            report = self.run_sets()
        self.assertEqual(self.ends(report), [("after set A seed 2", None)])
        self.assertIn("no answer", report["error"])

    def test_the_guard_s_word_goes_to_the_end_it_is_about(self):
        self.dc.crash = {2, "tp-4"}
        self.hold("tp-4")
        out = Path(self.run_sets()["out"])
        report = self.run_sets(resume=out, reason="first")
        self.assertEqual(self.ends(report), [("under set A seed 2", "first"), ("under set B seed 11", self.BY_GUARD)])

    def test_a_world_gone_before_the_next_seed_is_decided_names_the_last_one(self):
        """Review M2: seed 3 never started, since the bar was lost by then."""
        self.gated()
        self.dc.lose = {1, 2}
        drain = sets._drain

        def dies(layout, plan):
            if len(self.starts()) == 2:
                self.running = False
            return drain(layout, plan)
        with patch.object(sets, "_drain", side_effect=dies):
            report = self.run_sets(mode="proof")
        self.assertIn("the world ended by itself after set A seed 2", report["error"])
        self.assertEqual((self.seeds_started(), [end["seed"] for end in report["world_ended"]]), ([1, 2], [2]))

    def test_an_end_whose_note_is_not_saved_at_the_first_try_is_kept_once(self):
        """Review M3: two notes of one end would need two reasons."""
        save, refused = sets._save, []

        def busy(out, state):
            if state.get("world_ended") and not refused:
                refused.append(1)
                raise PermissionError("in use")
            return save(out, state)
        self.dc.crash = {2}
        with patch.object(sets, "_save", side_effect=busy):
            report = self.run_sets()
        self.assertEqual((refused, self.ends(report)), ([1], [("under set A seed 2", None)]))
        report = self.run_sets(resume=Path(report["out"]), reason="read its log")
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.ends(sets.rejudge(self.layout, self.table, Path(report["out"]))),
                         [("under set A seed 2", "read its log")])

    def test_a_world_that_ends_while_it_starts_is_listed_and_no_reason_is_asked(self):
        """Review M4: no run was in it, and its own error stops the sets."""
        exited = getattr(sets.world, "StartExited", sets.world.WorldError)("worldserver exited during start")
        with patch.object(sets.world, "start", side_effect=exited):
            report = self.run_sets()
        self.assertEqual(report["error"], "worldserver exited during start")
        listed = [("while it started for set A seed 1", "it never came up; no reason asked")]
        self.assertEqual(self.ends(report), listed)
        report = self.run_sets(resume=Path(report["out"]))
        self.assertEqual((self.ends(report), report["ok"]), (listed, True))

    def test_a_file_mended_after_the_last_run_leaves_no_end_to_explain_when_judged(self):
        self.dc.crash = {16}
        out = Path(self.run_sets()["out"])
        self.note(out, dict(plan="tp-6", set="S5", seed=16, state="run launched"))
        with self.assertRaisesRegex(LayoutError, "not finished .*S5 1 left"):  # held: its seed runs again
            sets.rejudge(self.layout, self.table, out)

    def run_killed_guard_file(self):
        tick = self.clock.on_sleep

        def on_sleep():
            tick()
            if not self.running:
                [folder] = [d for d in (self.root / "data/runs").iterdir() if "-brc-sets-" in d.name]
                (folder / sets.VOID_FILE).write_text("{", encoding="utf-8")
        self.clock.on_sleep = on_sleep
        report = self.run_sets()
        self.clock.on_sleep = tick
        return report

    def test_a_world_s_end_is_explained_before_changed_rows_refuse_the_run(self):
        """Or the run is left behind with nobody asked: a new one starts without a reason (section 7, 7)."""
        self.dc.crash = {2}
        out = Path(self.run_sets()["out"])
        for change in (lambda: self.rows.update(creature="9"), lambda: setattr(self, "source", built("abc", "c"))):
            change()
            with self.assertRaisesRegex(LayoutError, "the world ended by itself under set A seed 2.*--reason"):
                self.run_sets(resume=out)
        with self.assertRaisesRegex(LayoutError, "rows of creature changed since the run began.*start a new one"):
            self.run_sets(resume=out, reason="read its log")
        [end] = json.loads((out / "state.json").read_text(encoding="utf-8"))["world_ended"]
        self.assertEqual(end["reason"], "read its log")
        self.rows["creature"] = ROWS["creature"]
        with self.assertRaisesRegex(LayoutError, "another commit's; start a new one"):
            self.run_sets(resume=out)

    def test_judging_a_run_whose_world_s_end_has_no_reason_asks_for_it_before_any_git(self):
        self.dc.crash = {2}
        out = Path(self.run_sets()["out"])
        with patch.object(sets.basis, "named", side_effect=LayoutError("no git checkout")):
            with self.assertRaisesRegex(LayoutError, "the world ended by itself under set A seed 2"):
                sets.rejudge(self.layout, self.table, out)

    def test_a_runner_killed_right_after_the_world_s_end_leaves_it_to_be_explained(self):
        self.dc.crash = {2}
        self.run_killed_at_the_wait()
        [out] = [d for d in (self.root / "data/runs").iterdir() if "-brc-sets-" in d.name]
        self.running = False
        shutil.rmtree(out / "s1", ignore_errors=True)  # a real kill keeps no logs either
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        del state["sessions"][0]["native_logs"]
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, "the world ended by itself under set A seed 2.*--reason") as refused:
            self.run_sets(resume=out)
        log = Path(re.search(r"its last log: (.*?Server\.log)", str(refused.exception))[1])
        self.assertTrue(log.is_file(), log)  # whoever has to say why needs it now
        self.assertEqual(self.run_sets(resume=out, reason="read its log")["left"], {})

    def run_killed_at_the_wait(self):
        """The end is in the file by then: a real kill leaves no time to write it."""
        tick = self.clock.on_sleep

        def on_sleep():
            tick()
            if not self.running and self.clock.last == sets.GUARD_WAIT_S:
                [path] = self.set_folders()
                [end] = json.loads(path.read_text(encoding="utf-8"))["world_ended"]
                self.assertEqual((end["set"], end["seed"], end["plan"]), ("A", 2, "tp-2"))
                raise Killed()
        self.clock.on_sleep = on_sleep
        with self.assertRaises(Killed):
            sets.run(self.layout, self.table, log=lambda _: None)
        self.clock.on_sleep = tick

    def test_the_sets_own_early_stop_is_no_crash(self):
        self.gated()
        self.dc.lose = {1, 2}
        report = self.run_sets(mode="proof")
        self.assertFalse(self.running)
        self.assertEqual((report.get("error"), report.get("world_ended")), (None, None))
        self.assertIn("stopped_early", report)

    def test_the_end_of_a_session_is_no_crash(self):
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        self.assertFalse(self.running)
        self.assertEqual((report["paused"], report.get("error"), report.get("world_ended")), ("owner online", None, None))
        report = self.run_sets(resume=Path(report["out"]))
        self.assertEqual((report.get("error"), report.get("world_ended"), report["left"]), (None, None, {}))

    def cut_off(self, starts, error=KeyboardInterrupt, gone=True, recorded=False):
        """The runner is cut off in its wait after `starts` plans, its world gone by then or not, and leaves its run;
        `recorded` waits until the world has gone down with that run's record."""
        tick = self.clock.on_sleep

        def on_sleep():
            tick()
            if len(self.starts()) == starts and not (recorded and self.running):
                self.running = self.running and not gone
                raise error
        self.clock.on_sleep = on_sleep
        with self.assertRaises(error):
            sets.run(self.layout, self.table, log=lambda _: None)
        self.clock.on_sleep, self.dc.hang = tick, set()
        [path] = self.set_folders()
        return path.parent, json.loads((path.parent / "report.json").read_text(encoding="utf-8"))

    def test_ctrl_c_in_a_world_that_runs_is_no_crash(self):
        self.dc.hang = {2}
        out, _ = self.cut_off(2, gone=False)
        report = self.run_sets(resume=out)
        self.assertEqual((report.get("error"), report.get("world_ended"), report["left"]), (None, None, {}))

    def test_ctrl_c_or_an_unlisted_error_after_a_crash_hides_no_end(self):
        """PM, 2026-12-30: the world has a process group of its own, so Ctrl+C never takes it along. This turns round
        what stood here until then, that Ctrl+C beside a dead world is no crash."""
        for error in (KeyboardInterrupt, KeyError):
            for starts, seeds in ((2, [1, 2, 3, 11, 12, 16]), (6, [1, 2, 3, 11, 12, 16])):
                with self.subTest(error=error, starts=starts):
                    self.setUp()
                    self.dc.hang = {2 if starts == 2 else 16}
                    out, report = self.cut_off(starts, error)
                    when = "at set A seed 2" if starts == 2 else "at set S5 seed 16"
                    self.assertEqual((self.ends(report), report["ok"], self.judged), ([(when, None)], False, []))
                    self.assert_needs_a_reason(out, when)
                    self.assertEqual(self.run_sets(resume=out, reason="read its log")["crashed"], 1)
                    self.assertEqual(self.seeds_started(), seeds)

    def test_ctrl_c_after_a_run_s_end_names_no_attempt(self):
        """Its record is there, so a hold of that run's explains nothing."""
        self.dc.fall = {"tp-2"}
        out, report = self.cut_off(2, recorded=True)
        self.note(out, dict(plan="tp-2", set="A", seed=2, state="launched"))
        self.assertEqual([(end["when"], end["plan"]) for end in report.get("world_ended", [])],
                         [("after set A seed 2", None)])
        self.assert_needs_a_reason(out, "after set A seed 2")

    def test_a_world_that_never_came_up_is_no_crash(self):
        with patch.object(sets.world, "start", side_effect=sets.world.WorldError("it did not start")):
            report = self.run_sets()
        self.assertEqual((report["error"], report.get("world_ended")), ("it did not start", None))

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
        for other in (built("other"), built("abc", judge="c")):
            self.source = other
            with self.assertRaisesRegex(LayoutError, "another build's or another commit's"):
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

    def test_a_dungeon_gate_table_runs_under_the_pulltrace_overlay_too(self):
        """B's gate (PM 2026-12-24, Q-A): dungeon-gate-pulltrace is dungeon-gate plus two logging keys, so a table
        pinned to dungeon-gate accepts it; every other overlay, and none, is still refused."""
        self.assertIsNone(sets.refusal(self.layout, self.table))
        self.layout.rules_overlay = sets.PULLTRACE
        self.assertIsNone(sets.refusal(self.layout, self.table))
        for overlay in ("tott-r8-trace", "brc-foundation", "brc-foundation-stim", "sota-switch-off", None):
            with self.subTest(overlay=overlay):
                self.layout.rules_overlay = overlay
                self.assertIn("overlay", sets.refusal(self.layout, self.table))
        other = sets.Sets(key="brc", label="Other", overlay="brc-foundation", specs=SPECS, tags=self.table.tags,
                          slugs=self.table.slugs, stim_kind="dojo-brc-stim", xp_lines=self.xp_lines,
                          judge=self.judge, cleared=self.cleared, stim_gates=brc.stimulus_gates, hits=())
        self.layout.rules_overlay = sets.PULLTRACE
        self.assertIn("overlay", sets.refusal(self.layout, other))
        self.layout.rules_overlay = "dungeon-gate"

    def test_the_report_names_the_overlay_the_layout_ran_under(self):
        """B's receipts read which overlay a gate's sets ran under: the layout's, never only the table's pin."""
        self.layout.rules_overlay = sets.PULLTRACE
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["overlay"], sets.PULLTRACE)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["overlay"], sets.PULLTRACE)

    def test_every_shipped_table_accepts_the_pulltrace_overlay(self):
        for key, table in sets.TABLES.items():
            with self.subTest(table=key):
                self.assertEqual(table.overlay, "dungeon-gate")
                self.assertIn(sets.PULLTRACE, sets.accepted_overlays(table))
                self.assertEqual(sets.accepted_overlays(table), ("dungeon-gate", sets.PULLTRACE))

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

    def test_a_running_world_is_refused_and_said_to_be_one_with_settings_of_its_own(self):
        self.running = True
        for refusal in running_worlds(self.layout):
            with self.subTest(refusal), self.assertRaisesRegex(sets.world.WorldError, refusal):
                sets.run(self.layout, self.table, log=lambda _: None)
        self.assertEqual(self.calls, [])

    def test_rows_missing_from_the_dojo_world_are_refused(self):
        with patch.object(sets, "missing_rows", return_value={"guids": 3}):
            with self.assertRaises(LayoutError):
                sets.run(self.layout, self.table, log=lambda _: None)
        self.assertEqual([c for c in self.calls if c[0] == "start"], [])

    def with_hits(self, **files):
        """The runner over a table that counts 91001's hits, with these spell_dbc rows added to its files: the slugs', a
        map layer without a spell, as the Temple's is, and a spell layer. The world's own Spell.dbc holds none."""
        self.layout.assets = str(self.root / "assets")
        dbc = self.root / "assets/dbc/Spell.dbc"
        dbc.parent.mkdir(parents=True, exist_ok=True)
        dbc.write_bytes(spell_dbc({17: {}}))
        for name, sql in (("test-dungeon", SQL + damage_rows((91002,))), ("test-dungeon-creatures", SQL),
                          ("a-map", GEO_SQL), ("a-layer", damage_rows((91003,)))):
            (self.root / "data/sql" / f"{name}.sql").write_text(sql + files.get(name.replace("-", "_"), ""),
                                                                encoding="utf-8")
        self.table = dataclasses.replace(self.table, hits=(91001,), layers=("a-map", "a-layer"))

    def test_a_spell_counted_as_a_hit_that_can_hit_nobody_is_refused_before_any_boot(self):
        """The bar over its hits would read none and pass: the Stonecore's judge once counted a missile (#777)."""
        only_triggers = "INSERT INTO `spell_dbc` (`ID`, `Effect_1`) VALUES (91001, 32);\n"
        until_the_map = dict(test_dungeon=damage_rows((91001,)),
                             a_map="UPDATE `spell_dbc` SET `Effect_1` = 32 WHERE `ID` = 91001;\n")
        for files, why in ((dict(test_dungeon_creatures=only_triggers),
                            r"91001 does no damage \(test-dungeon-creatures"),
                           (dict(a_layer=only_triggers), r"91001 does no damage \(a-layer"),
                           (until_the_map, r"91001 does no damage \(a-map"),
                           (dict(), "91001 is neither in its --sql-out files nor in Spell.dbc")):
            with self.subTest(files=files):
                self.with_hits(**files)
                with self.assertRaisesRegex(LayoutError, f"the Test judge or observer counts hits .*: {why}"):
                    sets.run(self.layout, self.table, log=lambda _: None)
                self.assertEqual((self.calls, list((self.root / "data/runs").iterdir())), ([], []))
        for name in ("test_dungeon", "a_layer"):
            with self.subTest(hurts=name):
                self.with_hits(**{name: damage_rows((91001,))})
                self.assertTrue(self.run_sets()["ok"])

    def test_the_rows_that_no_id_tells_from_older_ones_are_asked_for_by_themselves(self):
        """PM, 2026-12-31: with them the sets start; without any one of them they don't, and the refusal names it."""
        self.layout.schemas = dict(world="dojo_world")
        lacking = []
        sets.mysql.Client.return_value.query.side_effect = lambda sql, schema: [
            ("0" if any(all(f"`{c}` = " in sql and str(v) in sql for c, v in row) for row in lacking) else "1",)]
        for key, table in sets.TABLES.items():
            self.table = dataclasses.replace(self.table, world_rows=table.world_rows)
            self.assertTrue(table.world_rows, key)
            for name, row in table.world_rows:
                with self.subTest(table=key, row=name):
                    lacking[:], before = [row], len(self.calls)
                    with self.assertRaisesRegex(LayoutError, f"lacks rows .*{name} .*{row[0][1]}"):
                        sets.run(self.layout, self.table, log=lambda _: None)
                    self.assertEqual(len(self.calls), before)
            lacking.clear()
            self.assertTrue(self.run_sets()["ok"], key)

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
            (d / "report.json").write_text(json.dumps(dict(kind="dojo-brc-stim", source=built(source),
                                                           stimuli=stimuli, gates=[])), encoding="utf-8")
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
        source = source if isinstance(source, dict) else built(source)
        report = dict(dict(kind=kind, source=source, stimuli=stimuli, gates=[]), **extra)  # stim.run writes all four
        (d / "report.json").write_text(json.dumps(report), encoding="utf-8")
        self.date(d / "report.json")

    def date(self, path):
        """A stimulus run's file as old as its folder's name says, since the runner's clock stands at 12:00 there."""
        at = datetime.strptime(path.parent.name[:15], "%Y%m%d_%H%M%S").timestamp()
        os.utime(path, (at, at))

    def stim_of(self, stamp, name, judge="b", rows=ROWS, gates=(), **changed):
        """A stimulus run of this build from another commit's Python, or on something else that `changed` names; rows
        None is a report from before they were kept."""
        self.stim(stamp, name, gates=list(gates), **({} if rows is None else dict(rows=rows)))
        path = self.root / "data/runs" / f"{stamp}-brc-stim-{name}" / "report.json"
        source = dict(built("abc", judge, rows or {}), **changed)
        if rows is None:
            del source["judge"], source["rows_sha256"]
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), source=source)),
                        encoding="utf-8")
        self.date(path)

    def starts_nothing(self, why):
        def there():
            return sorted(p.name for p in (self.root / "data/runs").iterdir()), self.starts()
        before = there()
        with self.assertRaisesRegex(LayoutError, why):
            self.run_sets()
        self.assertEqual(there(), before)

    def no_folders(self):
        shutil.rmtree(self.root / "data/runs")
        (self.root / "data/runs").mkdir()

    def no_folders_but(self, out):
        for folder in (self.root / "data/runs").iterdir():
            if folder != out:
                shutil.rmtree(folder)

    def test_a_later_commits_sets_wait_for_the_stimuli_to_run_from_it(self):
        self.source = built("abc", judge="c")
        self.starts_nothing("the stimuli have not run from commit cccccccc")
        self.stim_of("20261222_090000", "tonight", rows=None)
        self.starts_nothing("-brc-stim-tonight: ran from commit bbbbbbbb.*once the stimuli have run again")
        self.stim_of("20261222_100000", "again", "c")
        self.assertEqual(self.run_sets()["stimuli_report"], "20261222_100000-brc-stim-again")
        self.stim_of("20261222_110000", "older-python")
        self.starts_nothing("-brc-stim-older-python: ran from commit bbbbbbbb.*once the stimuli have run again")
        self.stim_of("20261222_113000", "last", "c")
        report = self.run_sets()
        self.assertEqual((report["stimuli_report"], report["left"]), ("20261222_113000-brc-stim-last", {}))
        self.assertEqual((report["source"]["revisions"]["source"], report["source"]["judge"]), ("b" * 40, "c" * 40))

    def test_a_later_commits_sets_run_only_on_the_rows_of_every_stimulus_run_of_the_build(self):
        self.source = built("abc", judge="c")
        self.stim_of("20261222_090000", "tonight", rows=dict(creature="9", spell_dbc="2", old="3"))
        self.stim_of("20261222_100000", "again", "c")
        self.starts_nothing("rows of creature, old changed since .*-brc-stim-tonight: .*new build")

    def test_stimuli_under_another_configuration_ask_a_later_commit_for_no_new_build(self):
        """As for the build's own Python (#807): its passes are none here, and it is marked."""
        self.source = built("abc", judge="c")
        for changed, named in ((dict(configs={"modules/a.conf": "0"}), "configs"), (dict(layout_sha256="k"), "layout")):
            with self.subTest(named):
                self.no_folders()
                self.dc = FakeDc(self)
                self.stim_of("20261222_090000", "tonight", "c", **changed)
                self.starts_nothing("the stimuli have not run from commit cccccccc")
                self.stim_of("20261222_100000", "again", "c")
                self.stim_of("20261222_110000", "last", "c", **changed)
                report = self.run_sets()
                self.assertEqual(report["stimuli_report"], "20261222_100000-brc-stim-again")
                self.assertEqual([a.get("differs") for a in report["attempts"]], [[named], None, [named]])

    def test_stimuli_on_other_rows_do_not_count_and_the_tables_are_named(self):
        self.stim_of("20261222_090000", "before", rows=dict(creature="9", spell_dbc="2"))
        self.starts_nothing("-brc-stim-before: on other rows of creature.*once the stimuli have run again")
        self.stim_of("20261222_100000", "after")
        self.assertEqual(self.run_sets()["stimuli_report"], "20261222_100000-brc-stim-after")

    def test_no_older_pass_stands_in_for_a_last_stimulus_run_on_other_rows(self):
        """Review I1: the rows went there and back again. However that run ended, all stimuli run again."""
        for ending in ("whole", "void", "error", "killed"):
            with self.subTest(ending):
                self.no_folders()
                self.dc = FakeDc(self)
                self.stim_of("20261222_090000", "first")
                self.stim_of("20261222_100000", "moved", rows=dict(creature="9", spell_dbc="2"))
                folder = self.root / "data/runs/20261222_100000-brc-stim-moved"
                if ending == "void":
                    self.note_stim(folder.name)
                elif ending == "error":
                    text = json.loads((folder / "report.json").read_text(encoding="utf-8"))
                    (folder / "report.json").write_text(json.dumps(dict(text, error="x")), encoding="utf-8")
                    self.date(folder / "report.json")
                elif ending == "killed":
                    (folder / "report.json").rename(folder / "progress.json")
                self.starts_nothing("-brc-stim-moved: .*on other rows of creature.*once the stimuli have run again")
                self.stim_of("20261222_110000", "last")
                self.assertEqual(self.run_sets()["stimuli_report"], "20261222_110000-brc-stim-last")

    def test_a_resume_asks_for_the_last_stimulus_run_too(self):
        """Also in a run an earlier judgment of which has kept its report."""
        self.stim_of("20261222_090000", "first")
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        begun = self.starts()
        for kept in (False, True):
            with self.subTest(kept=kept):
                if kept:
                    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
                    state["judged_with"] = dict(stimuli_report="20261222_090000-brc-stim-first", stimuli={})
                    (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
                self.stim_of(f"20261222_10000{int(kept)}", "moved", rows=dict(creature="9", spell_dbc="2"))
                self.assertRegex(self.run_sets(resume=out)["paused"] or "", "-brc-stim-moved: on other rows of creature")
                self.assertEqual(self.starts(), begun)
        self.stim_of("20261222_110000", "last")
        self.assertEqual(self.run_sets(resume=out)["left"], {})

    def test_a_run_whose_rows_nobody_knows_gives_no_pass_and_is_named(self):
        """Review I5 (PM, 2026-12-24): from before the rows were kept, or killed with nothing left. It does not stop the
        sets for good, its failing lines count, and a person signs for each."""
        for judge in "bc":
            with self.subTest(judge):
                self.no_folders()
                self.source, self.dc = built("abc", judge), FakeDc(self)
                self.stim_of("20261222_080000", "older", rows=None)
                (self.root / "data/runs/20261222_083000-brc-stim-empty").mkdir()
                self.starts_nothing("-brc-stim-empty: no report.json")
                self.stim_of("20261222_090000", "tonight", rows=None)
                self.starts_nothing("-brc-stim-tonight: .*its rows are not known.*once the stimuli have run again")
                self.stim_of("20261222_100000", "again", judge)
                said = []
                report = sets.run(self.layout, self.table, log=said.append)
                unknown = [f"20261222_{at}-brc-stim-{name}" for at, name in (("080000", "older"), ("083000", "empty"),
                                                                            ("090000", "tonight"))]
                self.assertEqual((report["stimuli_report"], report["rows_unknown"]),
                                 ("20261222_100000-brc-stim-again", unknown))
                self.assertEqual([[name for name in unknown if name in line] for line in said if "rows" in line],
                                 [[name] for name in unknown])
                self.assertEqual(sets.rejudge(self.layout, self.table, Path(report["out"]))["rows_unknown"], unknown)

    def test_a_judgment_of_a_folder_without_rows_takes_no_pass_from_stimuli_without_them(self):
        """Second review, minor 1 (PM, 2026-12-31): the rows of both are unknown, so nothing says they were the same.
        The run is named, also where an earlier judgment kept its report. What fails in it still fails."""
        for kept, own in itertools.product((False, True), ("pass", "fail")):
            with self.subTest(kept=kept, own=own):
                self.no_folders()
                self.source, self.dc = built("abc"), FakeDc(self)
                self.gated()

                def judge(a, b, stimuli, boots, load_ids, whole=self.table.judge):
                    lost = () if "wipe" in stimuli else ("G8", "G9")
                    return [dataclasses.replace(gate, verdict="no data") if gate.name in lost else gate
                            for gate in whole(a, b, stimuli, boots, load_ids)]
                self.table = dataclasses.replace(self.table, judge=judge)
                self.stim_of("20261222_100000", "since")
                out = Path(self.run_sets()["out"])
                before = self.state_of(dict(out=out))["judged_with"]
                self.no_folders_but(out)
                self.stim_of("20261222_090000", "first", rows=None, gates=self.read_gates(G8=own))
                self.written_by_the_build(out, "judged_with")
                if kept:
                    state = self.state_of(dict(out=out))
                    state["judged_with"] = dict(before, stimuli_report="20261222_090000-brc-stim-first")
                    (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
                with patch.object(sets.basis, "named", return_value="c" * 40):
                    report = sets.rejudge(self.layout, self.table, out)
                read = {name: verdict for name, (verdict, _) in self.verdicts(report).items() if verdict != "pass"}
                self.assertEqual(read, dict(G8="fail" if own == "fail" else "no data", G9="no data"))
                self.assertRegex(report["stimuli_report"], "^none found: .*-brc-stim-first: its rows are not known")
                self.assertEqual((report["ok"], report["rows_unknown"]), (False, ["20261222_090000-brc-stim-first"]))
                self.assertEqual([a.get("differs") for a in report["attempts"]], [["rows unknown"]])

    def test_no_older_pass_stands_in_for_a_last_run_on_unknown_rows_under_another_configuration(self):
        """Second review, minor 4 (PM, 2026-12-31): as where its rows are known to be others."""
        for changed in (dict(configs={"modules/a.conf": "0"}), dict(layout_sha256="k"), dict(worldserver_sha256="w2")):
            with self.subTest(changed=changed):
                self.no_folders()
                self.dc = FakeDc(self)
                self.stim_of("20261222_090000", "sound")
                self.stim_of("20261222_100000", "unknown", rows=None, **changed)
                self.starts_nothing("-brc-stim-unknown: its rows are not known.*once the stimuli have run again")
                self.stim_of("20261222_110000", "last")
                self.assertEqual(self.run_sets()["stimuli_report"], "20261222_110000-brc-stim-last")

    def test_a_gate_nobody_can_read_hides_no_fail_beside_it_and_holds_the_sets(self):
        """Second review, minor 5 (PM, 2026-12-31): the fails that can be read count, and what can't be read may be one,
        so a person has to look, as for a line nobody could judge."""
        fail = dict(name="G8", verdict="fail", detail="door")
        said = "nobody could judge: .*-brc-stim-own .no cleared.json.: a gate of its own judge that can't be read: "
        for bad in (dict(name="G9"), dict(name="G9", verdict="maybe"), dict(verdict="fail", detail="x"),
                    dict(name=9, verdict="fail"), 3, None, "G9"):
            for gated, why in (([fail, bad], f"-stim-own: G8 .its own judge: door.; only a new build.*{said}"),
                               ([bad, fail], f"-stim-own: G8 .its own judge: door.; only a new build.*{said}"),
                               ([dict(fail, verdict="pass"), bad], said)):
                with self.subTest(gated=gated):
                    self.no_folders()
                    self.dc = FakeDc(self)
                    self.stim_of("20261222_090000", "own", gates=gated)
                    self.stim_of("20261222_100000", "sound")
                    self.starts_nothing(why)
            with self.subTest(bad=bad):  # the last of them once a person has read it
                (self.root / "data/runs/20261222_090000-brc-stim-own/cleared.json").write_text(json.dumps(
                    dict(run="20261222_090000-brc-stim-own", reason="G9 passed in its log", by="PM")), encoding="utf-8")
                self.assertEqual(self.run_sets()["left"], {})

    def left_by(self, change, killed=False):
        """A stimulus run before a sound one, whose files hold what `change` makes of them."""
        self.no_folders()
        self.dc = FakeDc(self)
        self.stim_of("20261222_090000", "own")
        path = self.root / "data/runs/20261222_090000-brc-stim-own/report.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        change(report)
        path.write_text(json.dumps(report), encoding="utf-8")
        if killed:
            path = path.rename(path.with_name("progress.json"))
        self.date(path)
        self.stim_of("20261222_100000", "sound")

    def test_a_finished_report_without_its_gates_or_its_stimuli_holds_the_sets(self):
        """PM, 2026-12-31: stim.run always writes both, so what is missing there can't be read, and may be a fail."""
        for change, said in ((lambda r: r.pop("gates"), "its own judge's gates are missing"),
                             (lambda r: r.update(gates=None), "its own judge's gates are missing"),
                             (lambda r: r["stimuli"].append(3), "a stimulus that can't be read: 3"),
                             (lambda r: r["stimuli"].insert(0, None), "a stimulus that can't be read: None"),
                             (lambda r: r.update(stimuli="wipe"), "a stimulus that can't be read: wipe"),
                             (lambda r: r.pop("stimuli"), "its stimuli are missing")):
            with self.subTest(said=said):
                self.left_by(change)
                self.starts_nothing(f"nobody could judge: .*-brc-stim-own .no cleared.json.: {said}")

    def test_a_stimulus_that_is_no_record_holds_the_sets_in_a_killed_run_too(self):
        self.left_by(lambda r: (r.pop("gates"), r["stimuli"].append(3)), killed=True)
        self.starts_nothing("-brc-stim-own .no cleared.json.: a stimulus that can't be read: 3; no")

    def test_a_run_that_has_no_gates_by_nature_holds_nothing_for_that(self):
        """One killed before its report, and one whose judge raised."""
        for killed in (True, False):
            with self.subTest(killed=killed):
                self.left_by(lambda r, raised=not killed: (r.pop("gates"), raised and r.update(verdict_error="x")),
                             killed)
                report = self.run_sets()
                self.assertEqual((report["stimuli_report"], report["left"]), ("20261222_100000-brc-stim-sound", {}))
                self.assertNotIn("unread_lines", report["attempts"][0])

    def test_a_fail_of_a_run_s_own_judge_without_a_detail_counts(self):
        self.stim_of("20261222_090000", "own", gates=[dict(name="G8", verdict="fail")])
        self.stim_of("20261222_100000", "sound")
        self.starts_nothing("-brc-stim-own: G8 .its own judge: no detail.; only a new build")

    def test_the_failing_lines_of_a_run_whose_rows_nobody_knows_count(self):
        self.gated()
        self.stim_of("20261222_090000", "tonight", rows=None)
        path = self.root / "data/runs/20261222_090000-brc-stim-tonight/report.json"
        text = json.loads(path.read_text(encoding="utf-8"))
        text["stimuli"][0]["observation"]["lines"] = ["dojo_brc_stim name=wipe obsidius_attackable=0 engaged=0 forced=1"]
        path.write_text(json.dumps(text), encoding="utf-8")
        self.stim_of("20261222_100000", "again")
        self.starts_nothing("-brc-stim-tonight: G8 .*only a new build")

    def test_a_gate_that_a_stimulus_run_s_own_judge_failed_counts_whatever_today_s_reads(self):
        """PM, 2026-12-24: a fail by either holds the sets, or a later commit's judge could clear a failing line."""
        for judge in "bc":
            with self.subTest(judge):
                self.no_folders()
                self.source, self.dc = built("abc", judge), FakeDc(self)
                self.stim_of("20261222_100000", "again", judge)
                out = Path(self.run_sets()["out"])
                self.stim_of("20261222_110000", "tonight", gates=self.read_gates(G8="fail", G9="no_data"))
                self.starts_nothing("-brc-stim-tonight: G8 .its own judge: d.; only a new build")
                report = sets.rejudge(self.layout, self.table, out)
                self.assertEqual([name for name, (verdict, _) in self.verdicts(report).items() if verdict == "fail"],
                                 ["G8"])
                self.assertEqual([a.get("failing") for a in report["attempts"]], [None, {"G8": "its own judge: d"}])
                self.source = built("next", judge)
                self.stim("20261222_113000", "next", source=self.source)
                self.assertEqual(self.run_sets()["left"], {})

    def test_the_merges_a_person_reads_are_told_at_the_start(self):
        self.source, said = built("abc", judge="c"), []
        self.stim_of("20261222_100000", "again", "c")
        sets.run(self.layout, self.table, log=said.append)
        self.assertEqual(["#7 b..c (binary only)" in line for line in said if "#7" in line], [True])

    def test_an_earlier_set_run_of_the_build_is_listed_with_what_differs(self):
        """Review I2: by the build alone, so that a repeat after a row or the judge changed is seen."""
        self.gated()
        self.dc.lose = {2, 3}
        first = self.run_sets(mode="proof")
        self.assertIn("stopped_early", first)
        self.dc.lose = set()
        self.rows["creature"] = "9"
        self.source = built("abc", judge="c")
        self.stim_of("20261222_110000", "again", "c", rows=self.rows)
        report = self.run_sets()
        self.assertEqual([(a["runs"]["A"], a["differs"]) for a in report["attempts"]
                          if a["folder"] == Path(first["out"]).name], [(3, ["judge", "rows"])])

    def test_what_a_run_from_before_the_rows_were_kept_differs_in_is_listed(self):
        self.stim_of("20261222_090000", "tonight", rows=None)
        self.stim_of("20261222_100000", "again")
        self.assertEqual([a.get("differs") for a in self.run_sets()["attempts"]], [["rows unknown"], None])

    def written_by_the_build(self, out, *without):
        """A folder as main's own sets wrote it before they named a judge and rows, `without` some of its fields."""
        path = out / "state.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        del state["rows"], state["source"]["rows_sha256"], state["source"]["judge"]
        for field in without:
            state.pop(field, None)
            for session in state["sessions"]:
                session.pop(field, None)
        path.write_text(json.dumps(state), encoding="utf-8")
        self.rewrite_report(out, source=state["source"])

    def test_a_later_judge_reads_how_a_world_ended_in_a_folder_of_the_build_s_own_python(self):
        """PM, 2026-12-30: the sets wrote ends, hangs and closed sessions down before they named a judge."""
        for how, when in (("crash", "under set S5 seed 16"), ("hang", "after set S5 seed 16")):
            with self.subTest(how):
                self.setUp()
                self.dc.crash = {16} if how == "crash" else set()
                with patch.object(sets.world, "stop", side_effect=self.HANGS if how == "hang" else self.stop):
                    first = Path(self.run_sets()["out"])
                self.running, self.dc.crash = False, set()
                self.written_by_the_build(first)
                with self.assertRaisesRegex(LayoutError, f"{when}.*--reason"):
                    sets.rejudge(self.layout, self.table, first)
                self.source = built("abc", judge="c")
                with self.assertRaisesRegex(LayoutError, "another build's or another commit's"):
                    self.run_sets(resume=first, reason="read its log")  # it takes the reason, and nothing starts
                with patch.object(sets.basis, "named", return_value="c" * 40):
                    again = sets.rejudge(self.layout, self.table, first)
                self.assertEqual((self.ends(again), again["judged_by"], again["rows"]),
                                 ([(when, "read its log")], "c" * 40, None))
                self.assertEqual([bool(end.get("hung")) for end in again["world_ended"]], [how == "hang"])
                self.stim_of("20261222_110000", "again", "c")
                report = self.run_sets()
                [listed] = [a for a in report["attempts"] if a["folder"] == first.name]
                self.assertEqual((listed["differs"], self.ends(listed)),
                                 (["judge", "rows unknown"], [(when, "read its log")]))
                self.assertEqual([(end["folder"], end["when"]) for end in report["earlier_ends"]], [(first.name, when)])

    def test_a_later_judge_reads_a_folder_from_before_the_ends_were_written_down(self):
        first = Path(self.run_sets()["out"])
        whole = sets.rejudge(self.layout, self.table, first)
        self.written_by_the_build(first, "closed", "world_ended", "faults_in_row")
        with patch.object(sets.basis, "named", return_value="c" * 40):
            again = sets.rejudge(self.layout, self.table, first)
        self.assertEqual({k: again.get(k) for k in ("ok", "failed_setups", "world_ended", "left", "gates")},
                         {k: whole.get(k) for k in ("ok", "failed_setups", "world_ended", "left", "gates")})

    def test_a_run_goes_on_only_on_its_own_rows(self):
        self.stim_of("20261222_100000", "ran")
        self.live = [None, None, "owner online"]
        out, begun = Path(self.run_sets()["out"]), len(self.starts())
        self.rows["spell_dbc"] = "7"
        with self.assertRaisesRegex(LayoutError, "rows of spell_dbc changed since the run began"):
            self.run_sets(resume=out)
        self.assertEqual(len(self.starts()), begun)
        self.rows["spell_dbc"] = "2"
        self.assertEqual(self.run_sets(resume=out)["left"], {})

    def test_a_run_from_before_the_rows_were_kept_does_not_go_on(self):
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        del state["rows"], state["source"]["rows_sha256"], state["source"]["judge"]
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, "another build's or another commit's"):
            self.run_sets(resume=out)

    def test_no_world_boots_on_rows_that_changed_while_the_run_was_on(self):
        self.stim_of("20261222_100000", "ran")
        self.patches["rows"].stop()
        with patch.object(sets.basis, "rows", return_value=dict(ROWS, creature="9")):
            report = self.run_sets()
        self.assertIn("changed since the run began: creature", report["error"])
        self.assertNotIn(("start",), self.calls)

    def test_the_rows_are_read_with_the_world_down_before_each_boot(self):
        self.live = [None, None, "owner online"]
        self.run_sets(resume=Path(self.run_sets()["out"]))
        self.assertEqual((self.rows_read, self.calls.count(("start",))), ([(False, 0), (False, 1)], 2))

    def test_another_builds_stimuli_say_nothing_about_this_one(self):
        for judge in "bc":
            with self.subTest(judge):
                self.no_folders()
                self.source, self.dc = built("abc", judge), FakeDc(self)
                self.stim_of("20261222_100000", "again", judge)
                self.stim_of("20261222_110000", "binary", worldserver_sha256="v", configs={"modules/a.conf": "0"})
                self.stim_of("20261222_120000", "commit", revisions=dict(source="d" * 40), layout_sha256="k")
                self.assertEqual(self.run_sets()["stimuli_report"], "20261222_100000-brc-stim-again")

    def test_a_report_names_the_commit_that_judged_it(self):
        report = self.run_sets()
        self.assertEqual(report["judged_by"], "b" * 40)
        with patch.object(sets.basis, "named", side_effect=lambda build: build.replace("b", "d")):
            again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual((again["judged_by"], again["source"]["judge"]), ("d" * 40, "b" * 40))
        self.assertEqual((report["merges"], again["merges"]), ([], self.merged("b", "d")))

    def test_a_report_has_each_tables_checksum_beside_the_hash_over_them(self):
        report = self.run_sets()
        out = Path(report["out"])
        for said in (report, sets.rejudge(self.layout, self.table, out)):
            self.assertEqual((said["rows"], said["source"]["rows_sha256"]), (ROWS, sets.basis.digest(ROWS)))
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        del state["rows"]  # begun before they were kept
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.assertIsNone(sets.rejudge(self.layout, self.table, out)["rows"])

    def test_a_builds_own_sets_with_other_configs_since_its_stimuli_run_without_them_as_before(self):
        self.stim_of("20261222_100000", "ran", configs={"modules/a.conf": "0"}, layout_sha256="k")
        self.assertEqual(self.run_sets()["left"], {})

    def test_a_report_of_another_kind_in_a_stimulus_folder_says_nothing(self):
        self.source = built("abc", judge="c")
        self.stim_of("20261222_090000", "other", configs={"modules/a.conf": "0"})
        path = self.root / "data/runs/20261222_090000-brc-stim-other/report.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), kind="dojo-tott-stim")),
                        encoding="utf-8")
        self.stim_of("20261222_100000", "again", "c")
        self.assertEqual(self.run_sets()["left"], {})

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

    def test_a_judgment_without_a_stim_report_is_not_kept_for_the_next(self):
        """The gate audit (2026-12-24): the stimuli can run after the sets, so judging again looks for their report once
        more instead of keeping "none found"."""
        report = self.run_sets()
        self.assertIn("no dojo-brc-stim report", report["stimuli_report"])
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertNotIn("judged_with", state)
        self.stim("20261222_130000", "later")
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(self.judged[1]["stimuli"]["wipe"], ["wipe from later"])
        self.assertEqual(again["stimuli_report"], "20261222_130000-brc-stim-later")
        self.stim("20261222_140000", "newest")  # found once, kept from then on
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(again["stimuli_report"], "20261222_130000-brc-stim-later")

    G8_LINES = [dict(name=name, observation=dict(lines=[f"dojo_brc_stim name={name} obsidius_attackable=1 engaged=1 "
                                                          "forced=0"]))
                for name in ("wipe", "restart")]

    def test_a_run_judged_before_any_stim_report_takes_the_first_one_made_since(self):
        """An audit's find (2026-12-24): the first judgment kept "none" too, so G8, G9 and G11 read no data for good.
        Nothing is kept until a report is found; an aborted one, or another build's, is not found."""
        self.table = dataclasses.replace(self.table, specs=sets.BRC.specs, judge=brc.judge)
        report = self.run_sets()
        out = Path(report["out"])
        self.assertEqual(self.verdicts(report)["G8"], ("no data", "no wipe stimulus; no restart stimulus"))
        self.assertNotIn("judged_with", self.state_of(report))
        self.assertTrue(report["stimuli_report"].startswith("none found"), report["stimuli_report"])
        self.stim("20261222_130000", "aborted", error="worldserver exited", stimuli=self.G8_LINES)
        self.stim("20261222_140000", "foreign", source="other", stimuli=self.G8_LINES)
        again = sets.rejudge(self.layout, self.table, out)
        self.assertEqual(self.verdicts(again)["G8"], ("no data", "no wipe stimulus; no restart stimulus"))
        self.assertTrue(again["stimuli_report"].startswith("none found"), again["stimuli_report"])
        self.assertNotIn("judged_with", self.state_of(report))
        self.stim("20261222_150000", "since", stimuli=self.G8_LINES)
        again = sets.rejudge(self.layout, self.table, out)
        self.assertEqual(self.verdicts(again)["G8"][0], "pass")
        self.assertEqual(again["stimuli_report"], "20261222_150000-brc-stim-since")
        on_disk = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["stimuli_report"], "20261222_150000-brc-stim-since")
        self.assertEqual(self.state_of(report)["judged_with"]["stimuli_report"], "20261222_150000-brc-stim-since")

    def test_a_stim_report_found_by_a_later_judgment_is_kept_over_a_newer_one(self):
        """Found late or at the first judgment, the report is the run's: a newer one, better or worse, never replaces
        it, and the judge's report goes on naming the one it used."""
        for late in (False, True):
            with self.subTest(late=late):
                self.setUp()
                if not late:
                    self.stim("20261222_100000", "kept")
                out = Path(self.run_sets()["out"])
                if late:
                    self.stim("20261222_100000", "kept")
                for newer in ("20261222_160000", "20261222_170000"):
                    again = sets.rejudge(self.layout, self.table, out)
                    self.assertEqual(self.judged[-1]["stimuli"].get("wipe"), ["wipe from kept"])
                    self.assertEqual(again["stimuli_report"], "20261222_100000-brc-stim-kept")
                    self.stim(newer, "newer")
                again = self.run_sets(resume=out)
                self.assertEqual(self.judged[-1]["stimuli"].get("wipe"), ["wipe from kept"])
                self.assertEqual(again["stimuli_report"], "20261222_100000-brc-stim-kept")

    def test_a_none_kept_by_an_earlier_runner_is_not_kept(self):
        """A state.json already judged with none, as the runner wrote it until now, needs no edit by hand."""
        out = Path(self.run_sets()["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        state["judged_with"] = dict(stimuli={},
                                    stimuli_report="no dojo-brc-stim report of this build that did not abort")
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        sets.rejudge(self.layout, self.table, out)
        self.assertNotIn("judged_with", self.state_of(dict(out=out)))
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.stim("20261222_150000", "since")
        again = sets.rejudge(self.layout, self.table, out)
        self.assertEqual(self.judged[-1]["stimuli"].get("wipe"), ["wipe from since"])
        self.assertEqual(again["stimuli_report"], "20261222_150000-brc-stim-since")

    # Review of 2026-12-24: a repeat is visible, and what a judgment used is kept at once

    @staticmethod
    def read_gates(**verdicts):
        return [dict(name=name, verdict=verdict.replace("_", " "), detail="d") for name, verdict in verdicts.items()]

    def test_every_judgment_lists_each_stimulus_folder_of_the_build(self):
        """I1: a stimulus that failed, aborted or was killed, then run again until it passes, is named beside the
        report the judge used, with its gates' verdicts, its failure codes and its abort. The choice is as before."""
        observed = [dict(name="wipe", arg=None, observation=dict(failure="phase2_not_reached", lines=["wipe line"])),
                    dict(name="quickkill", arg="nazjar", observation=dict(failure="", lines=[])),
                    dict(name="restart", arg=6, observation=dict(failure="defense_not_used")),
                    dict(name="elevator", arg=None, observation=None)]
        self.stim("20261222_090000", "failed", stimuli=observed, gates=self.read_gates(G8="no_data", G9="pass"))
        self.stim("20261222_091000", "aborted", error="secret words", verdict_error="more", gates=[])
        (self.root / "data/runs/20261222_092000-brc-stim-killed").mkdir()
        (self.root / "data/runs/20261222_092000-brc-stim-killed/wipe.jsonl").write_text("{}", encoding="utf-8")
        cut = self.root / "data/runs/20261222_093000-brc-stim-cut"
        cut.mkdir()
        (cut / "report.json").write_text('{"kind": "dojo-brc-stim", "sou', encoding="utf-8")
        self.date(cut / "report.json")
        self.stim("20261222_094000", "foreign", source="other", gates=self.read_gates(G8="fail"))
        self.stim("20261222_094500", "kind", kind="dojo-other-stim", gates=self.read_gates(G8="fail"))
        (self.root / "data/runs/20261222_095000-tott-stim-another").mkdir()
        self.stim("20261222_100000", "good", gates=self.read_gates(G8="pass", G9="pass"))
        listed = [dict(folder="20261222_090000-brc-stim-failed", gates=dict(G8="no data", G9="pass"),
                       failures=["wipe: phase2_not_reached", "restart-6: defense_not_used"], aborted=[]),
                  dict(folder="20261222_091000-brc-stim-aborted", gates={}, failures=[],
                       aborted=["error", "verdict_error"]),
                  dict(folder="20261222_092000-brc-stim-killed", unread="no report.json"),
                  dict(folder="20261222_093000-brc-stim-cut", unread="report.json unreadable"),
                  dict(folder="20261222_100000-brc-stim-good", gates=dict(G8="pass", G9="pass"), failures=[],
                       aborted=[])]
        report = self.run_sets()
        self.assertEqual(report.get("attempts"), listed)
        self.assertEqual(report["stimuli_report"], "20261222_100000-brc-stim-good")
        self.assertTrue(report["ok"], report)
        text = (Path(report["out"]) / "report.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(text)["attempts"], listed)
        self.assertNotIn("secret words", text)
        self.stim("20261222_160000", "later", gates=self.read_gates(G8="fail"))
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(again["attempts"], [*listed, dict(folder="20261222_160000-brc-stim-later",
                                                          gates=dict(G8="fail"), failures=[], aborted=[],
                                                          failing=dict(G8="its own judge: d"))])
        self.assertEqual(again["stimuli_report"], "20261222_100000-brc-stim-good")

    def test_every_judgment_names_the_build_s_other_set_folders_and_how_far_each_got(self):
        """M4: whole sets run again until they pass are named too. A run paused before another began, and judged after
        it, names it as well."""
        self.gated()
        self.live = [None, None, "owner online"]
        paused = Path(self.run_sets()["out"])
        self.assertNotIn("attempts", json.loads((paused / "report.json").read_text(encoding="utf-8")))
        self.dc.lose = {2, 3}
        stopped = self.run_sets(mode="proof")
        self.dc.lose = set()
        partial = self.run_sets(seeds={"A": 1, "B": 1})
        self.dc.refuse = {4: 1}
        foreign = self.root / "data/runs/20261222_010000-brc-sets-foreign"
        foreign.mkdir()
        (foreign / "state.json").write_text(json.dumps(dict(self.state_of(stopped), source="other")),
                                            encoding="utf-8")
        (self.root / "data/runs/20261222_020000-brc-sets-killed").mkdir()
        (self.root / "data/runs/20261222_030000-tott-sets-another").mkdir()
        passed = self.run_sets()
        self.assertTrue(passed["ok"], passed)
        failed = {name: verdict for name, (verdict, _) in self.verdicts(stopped).items()}
        every = {paused.name: dict(runs={"A": 2, "B": 0, "S5": 0}, faults=0, gates={}),
                 Path(stopped["out"]).name: dict(runs={"A": 3, "B": 0, "S5": 0}, faults=0, gates=failed,
                                                 stopped_early={"A": dict(clears=1, runs=3, needed=9)}),
                 Path(partial["out"]).name: dict(runs={"A": 1, "B": 1, "S5": 0}, faults=0, partial={"A": 1, "B": 1},
                                                 gates=dict.fromkeys(brc.ORDER, "partial")),
                 "20261222_020000-brc-sets-killed": dict(unread="no state.json")}
        self.assertEqual(passed.get("attempts"), [dict(folder=name, **every[name]) for name in sorted(every)])
        resumed = self.run_sets(resume=paused)
        whole = dict(runs={"A": 10, "B": 5, "S5": 1}, faults=1, gates=dict.fromkeys(brc.ORDER, "pass"))
        others = {**every, Path(passed["out"]).name: whole}
        others.pop(paused.name)
        self.assertEqual(resumed["attempts"], [dict(folder=name, **others[name]) for name in sorted(others)])

    def test_a_folder_that_cannot_be_read_costs_no_verdict(self):
        """The list is for the reader: nothing in it can stop a judgment. Gates that can't be read may hold a fail, so
        since 2026-12-31 a person clears them first."""
        for name, text in (("stim-list", "[]"), ("stim-bare", "{}"), ("sets-list", "[]"), ("sets-bare", "{}"),
                           ("stim-odd", json.dumps(dict(kind="dojo-brc-stim", source=built("abc"), stimuli=[], gates=3))),
                           ("sets-odd", json.dumps(dict(kind="dojo-brc-sets", source=built("abc"), runs=[1])))):
            folder = self.root / f"data/runs/20261222_010000-brc-{name}"
            folder.mkdir()
            (folder / ("report.json" if name.startswith("stim") else "state.json")).write_text(text, encoding="utf-8")
        said = dict(reason="its log has every gate", by="PM")
        self.starts_nothing("-brc-stim-odd .no cleared.json.: a gate of its own judge that can't be read: 3")
        (folder.parent / "20261222_010000-brc-stim-odd/cleared.json").write_text(
            json.dumps(dict(said, run="20261222_010000-brc-stim-odd")), encoding="utf-8")
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        odd = dict(unread_lines=["a gate of its own judge that can't be read: 3"], clearing=said)
        self.assertEqual(report.get("attempts"), [
            dict(folder=f"20261222_010000-brc-{name}", unread=f"{file} unreadable", **more)
            for name, file, more in (("sets-bare", "state.json", {}), ("sets-list", "state.json", {}),
                                     ("sets-odd", "state.json", {}), ("stim-bare", "report.json", {}),
                                     ("stim-list", "report.json", {}), ("stim-odd", "report.json", odd))])

    def test_a_stim_report_used_by_a_judge_that_raised_is_still_the_run_s(self):
        """I2: X is found, the judge raises, Y is made: the next judgment uses X, as the report already said."""
        for late in (False, True):
            with self.subTest(late=late):
                self.setUp()
                working, self.broken = self.table.judge, True

                def judge(*args, working=working):
                    if self.broken:
                        raise ValueError("a malformed observation")
                    return working(*args)
                self.table = dataclasses.replace(self.table, judge=judge)
                if late:  # the judgment that finds X is a --judge of a run that found none
                    self.broken = False
                    out = Path(self.run_sets()["out"])
                    self.broken = True
                    self.stim("20261222_100000", "x")
                    with self.assertRaises(ValueError):
                        sets.rejudge(self.layout, self.table, out)
                else:
                    self.stim("20261222_100000", "x")
                    report = self.run_sets()
                    self.assertIn("malformed", report["judge_error"])
                    self.assertEqual(report["stimuli_report"], "20261222_100000-brc-stim-x")
                    out = Path(report["out"])
                self.broken = False
                self.stim("20261222_130000", "y")
                again = sets.rejudge(self.layout, self.table, out)
                self.assertEqual(self.judged[-1]["stimuli"].get("wipe"), ["wipe from x"])
                self.assertEqual(again["stimuli_report"], "20261222_100000-brc-stim-x")

    def test_judging_beside_a_living_runner_is_refused(self):
        """M1: the last run or a stop leaves nothing to run while the runner still closes its world. A --judge then
        would read a log not kept yet, and the runner would write over what it stored."""
        for mode, lost in (("read", ()), ("proof", (1, 2))):
            with self.subTest(mode=mode):
                self.setUp()
                self.gated()
                self.dc.lose = set(lost)
                self.stim("20261222_100000", "x")
                seen = []

                def stop(layout, log=print, seen=seen):
                    [out] = (self.root / "data/runs").glob("*-brc-sets-*")
                    before = (out / "state.json").read_bytes()
                    self.assertEqual(sets._left(self.table, json.loads(before)), {})
                    try:
                        sets.rejudge(self.layout, self.table, out)
                    except LayoutError as error:
                        seen.append(str(error))
                    self.assertEqual((out / "state.json").read_bytes(), before)
                    self.assertFalse((out / "report.json").exists())
                    self.stop(layout)
                self.patches["stop"].stop()
                patch.object(sets.world, "stop", side_effect=stop).start()
                report = self.run_sets(mode=mode)
                self.assertEqual(len(seen), 1)
                self.assertIn("--resume", seen[0])
                self.assertNotIn("judge_error", report)
                again = sets.rejudge(self.layout, self.table, Path(report["out"]))
                self.assertEqual((again["gates"], again["ok"]), (report["gates"], report["ok"]))

    def test_a_finished_run_whose_runner_died_closing_its_world_is_judged_after_a_resume(self):
        self.dc.die = {2: 1}  # its first session kept its logs; the last one is what counts
        report = self.run_through()
        out, state = Path(report["out"]), self.state_of(report)
        self.assertEqual(len(state["sessions"]), 2)
        del state["sessions"][-1]["native_logs"]
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        before = (out / "report.json").read_bytes()
        with self.assertRaisesRegex(LayoutError, "--resume"):
            sets.rejudge(self.layout, self.table, out)
        self.assertEqual((out / "report.json").read_bytes(), before)
        self.assertTrue(self.run_sets(resume=out)["ok"])
        self.assertTrue(sets.rejudge(self.layout, self.table, out)["ok"])
        self.assertEqual(len(self.starts()), 7)

    # PM, 2026-12-31: what only the runner saw of a run's end was lost when `--judge` wrote the next report

    RUNNERS = ("stopped", "preflight", "sessions", "error", "shutdown_error", "settle_error", "judge_error")

    def taken_over(self, judged):
        """The runner's own fields in a judgment's report, and what the report says of where they come from."""
        return {key: judged[key] for key in self.RUNNERS if key in judged}, judged.get("taken_over")

    @staticmethod
    def sha256(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    @staticmethod
    def rewrite_report(out, /, drop=(), **fields):
        path = out / "report.json"
        report = dict(json.loads(path.read_text(encoding="utf-8")), **fields)
        path.write_text(json.dumps({k: v for k, v in report.items() if k not in drop}), encoding="utf-8")

    def test_a_run_judged_again_keeps_what_only_its_runner_saw(self):
        out = Path(self.run_sets()["out"])
        kept = dict(stopped=True, preflight={"ok": True}, sessions=1)
        for judgment in ("first", "second"):  # which takes it from the first one's report
            with self.subTest(judgment):
                before = self.sha256(out / "report.json")
                again = sets.rejudge(self.layout, self.table, out)
                self.assertEqual(self.taken_over(again), (kept, dict(sha256=before, fields=[*kept])))
                self.assertTrue(again["ok"])
                on_disk = json.loads((out / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(self.taken_over(on_disk), self.taken_over(again))
                self.assertIn(before, [self.sha256(path) for path in out.glob("report.*.json")])

    def test_an_error_of_the_run_stays_until_a_resume_when_it_is_judged_again(self):
        for key in ("error", "shutdown_error", "settle_error"):
            with self.subTest(key=key):
                self.setUp()
                out = Path(self.run_sets()["out"])
                self.rewrite_report(out, **{key: "OSError: disk gone"})
                for _ in range(2):
                    again = sets.rejudge(self.layout, self.table, out)
                    self.assertEqual((again.get(key), again["ok"]), ("OSError: disk gone", False))
                    self.assertIn(key, (again.get("taken_over") or {}).get("fields", []))
                    self.assertEqual([gate["verdict"] for gate in again["gates"]], ["pass"])
                again = self.run_sets(resume=out)
                self.assertEqual((again.get(key), again["ok"]), (None, True))
                self.assertTrue(sets.rejudge(self.layout, self.table, out)["ok"])

    def test_a_run_whose_attempts_could_not_be_settled_is_no_pass_when_it_is_judged_again(self):
        with patch.object(sets, "_settle", side_effect=OSError("disk gone")):
            out = Path(self.run_sets()["out"])
        again = sets.rejudge(self.layout, self.table, out)
        self.assertIn("disk gone", again.get("settle_error", ""))
        self.assertFalse(again["ok"])

    def test_a_run_whose_world_was_not_seen_down_is_no_pass_when_it_is_judged_again(self):
        out = Path(self.run_sets()["out"])
        self.rewrite_report(out, stopped=False)
        again = sets.rejudge(self.layout, self.table, out)
        self.assertEqual((again.get("stopped"), again["ok"]), (False, False))

    def test_a_judgment_that_finds_no_word_of_the_run_s_end_is_never_ok(self):
        """Nor does the report of an earlier session speak for a runner that was killed before it wrote its own."""
        missing = "report.json names no "
        for why, spoil in (("no report.json", lambda path: path.unlink()),
                           ("report.json unreadable", lambda path: path.write_text("{", encoding="utf-8")),
                           ("report.json unreadable", lambda path: path.write_text("[]", encoding="utf-8")),
                           (missing + "stopped", lambda path: self.rewrite_report(path.parent, drop=self.RUNNERS)),
                           (missing + "preflight", lambda path: self.rewrite_report(path.parent, drop=("preflight",))),
                           (missing + "sessions", lambda path: self.rewrite_report(path.parent, drop=("sessions",))),
                           ("report.json is from before the run's last session",
                            lambda path: self.rewrite_report(path.parent, sessions=0, error="OSError: x"))):
            with self.subTest(why=why):
                self.setUp()
                out = Path(self.run_sets()["out"])
                spoil(out / "report.json")
                again = sets.rejudge(self.layout, self.table, out)
                self.assertEqual((self.taken_over(again), again["ok"]), (({}, dict(unread=why)), False))
                self.assertEqual([gate["verdict"] for gate in again["gates"]], ["pass"])
                self.assertTrue(self.run_sets(resume=out)["ok"])
                self.assertTrue(sets.rejudge(self.layout, self.table, out)["ok"])

    def test_another_run_s_report_never_speaks_for_this_one(self):
        """A good run's, copied into the folder of one that ended with an error, says nothing of how that one ended."""
        bad, good = (Path(self.run_sets()["out"]) for _ in range(2))
        for why, spoil in (
                ("report.json is another run's", lambda: shutil.copyfile(good / "report.json", bad / "report.json")),
                ("report.json is another run's", lambda: self.rewrite_report(
                    bad, source=built("abc") | dict(worldserver_sha256="9" * 64))),
                ("report.json names no out", lambda: self.rewrite_report(bad, drop=("out",))),
                ("report.json names no source", lambda: self.rewrite_report(bad, drop=("source",)))):
            with self.subTest(why=why):
                own = (bad / "report.json").read_bytes()
                self.rewrite_report(bad, settle_error="OSError: disk gone")
                self.assertFalse(sets.rejudge(self.layout, self.table, bad)["ok"])
                spoil()
                again = sets.rejudge(self.layout, self.table, bad)
                self.assertEqual((self.taken_over(again), again["ok"]), (({}, dict(unread=why)), False))
                (bad / "report.json").write_bytes(own)
                self.assertTrue(sets.rejudge(self.layout, self.table, bad)["ok"])

    def test_a_run_s_own_report_is_known_by_its_folder_s_name_from_wherever_it_is_judged(self):
        out = Path(self.run_sets()["out"])
        self.rewrite_report(out, out=str(out.parent / "elsewhere" / out.name))  # the runs were moved since
        self.assertTrue(sets.rejudge(self.layout, self.table, out)["ok"])
        for beside in (lambda: sets.rejudge(self.layout, self.table, "."), lambda: self.run_sets(resume=".")):
            with contextlib.chdir(out):
                self.assertEqual(Path(beside()["out"]).name, out.name)
            self.assertTrue(sets.rejudge(self.layout, self.table, out)["ok"])

    def test_a_judgment_cut_off_at_any_step_of_its_writing_leaves_a_whole_report(self):
        """The one before it or its own, so that the next one still knows how the run ended."""
        class Cut(BaseException):
            """As a kill: nothing of the judgment's own takes it."""
        write = Path.write_text
        steps = {name: getattr(os, name) for name in ("link", "rename", "replace")} | dict(write_text=write)
        for last in itertools.count(1):
            self.setUp()
            out, done = Path(self.run_sets()["out"]), []
            before = (out / "report.json").read_bytes()

            def step(does):
                def act(*args, **kwargs):
                    if any(isinstance(arg, Path) and arg.name.startswith("report") for arg in args):
                        done.append(does)
                        if len(done) == last:
                            does(*((args[0], args[1][:99]) if does is write else args), **kwargs)
                            raise Cut
                    return does(*args, **kwargs)
                return act
            acts = {name: step(does) for name, does in steps.items()}
            with patch.object(Path, "write_text", acts.pop("write_text")), patch.multiple(os, **acts), \
                    contextlib.suppress(Cut):
                sets.rejudge(self.layout, self.table, out)
            if len(done) < last:
                break
            with self.subTest(f"cut off at step {last}"):
                again = sets.rejudge(self.layout, self.table, out)
                self.assertEqual((again["taken_over"].get("unread"), again["ok"]), (None, True))
                self.assertIn(before, [path.read_bytes() for path in out.glob("report.*.json")])
        self.assertGreater(last, 2)

    def test_a_judge_that_raised_is_named_by_the_judgment_that_takes_its_place(self):
        """No error of the run: a resume under the judge that repairs it is refused, so only --judge could clear it."""
        def judge(*args):
            raise ValueError("a malformed observation")
        working = self.table
        self.table = dataclasses.replace(working, judge=judge)
        report = self.run_sets()
        self.table, out = working, Path(report["out"])
        before = self.sha256(out / "report.json")
        again = sets.rejudge(self.layout, self.table, out)
        kept, said = self.taken_over(again)
        self.assertEqual((again["ok"], [*kept]), (True, ["stopped", "preflight", "sessions"]))
        self.assertEqual(said, dict(sha256=before, fields=[*kept], judge_error="ValueError: a malformed observation"))

    def test_judging_a_run_never_settled_is_refused(self):
        """M1's other half: the logs are kept and the last run's record is not read yet, for the runner died there or
        could not settle. The record may be another seed's, as here, so nothing judges it before a resume reads it."""
        self.gated()
        self.dc.wrong = {16: 9}
        find, reads = sets.find_record, []

        def cut(layout, plan):
            reads.append(plan)
            if reads.count("tp-16") > 1:  # from its second read on: its launch is kept
                raise OSError("the ledger is locked")
            return find(layout, plan)
        with patch.object(sets, "find_record", side_effect=cut):
            report = self.run_sets()
        self.assertIn("settle_error", report)
        out, state = Path(report["out"]), self.state_of(report)
        self.assertEqual((sets._left(self.table, state), "native_logs" in state["sessions"][-1]), ({}, True))
        with self.assertRaisesRegex(LayoutError, "--resume"):
            sets.rejudge(self.layout, self.table, out)
        self.assertEqual(self.state_of(report), state)
        self.dc.wrong = {}
        report = self.run_sets(resume=out)
        self.assertEqual((report["ok"], report["faults"], self.seeds_started()[-2:]), (True, 1, [16, 16]))
        self.assertTrue(sets.rejudge(self.layout, self.table, out)["ok"])

    def test_a_state_that_names_its_seeds_and_no_mode_is_refused(self):
        """M3: only a hand edit makes one. A state from before both names neither, and still goes on."""
        self.gated()
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets(mode="proof")["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        del state["mode"]
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        before = (out / "state.json").read_bytes()
        for mode in (None, "read", "proof"):
            with self.subTest(mode=mode):
                self.live = ["owner online"]  # a version that takes the state starts nothing
                with self.assertRaisesRegex(LayoutError, "no mode"):
                    self.run_sets(resume=out, mode=mode)
        with self.assertRaisesRegex(LayoutError, "no mode"):
            sets.rejudge(self.layout, self.table, out)
        self.assertEqual((out / "state.json").read_bytes(), before)

    def test_the_jade_serpent_s_report_states_a24_s_limit(self):
        """M5: A24's own words, in every judgment's report; BRC and ToT have none."""
        self.tjs()
        report = self.run_sets()
        for judged in (report, sets.rejudge(self.layout, self.table, Path(report["out"]))):
            self.assertEqual(judged.get("limit"), "set A says nothing about parties with a druid or shaman healer; set "
                                                  "B's seed 11 has a druid, and only its clear is judged (A24)")
        self.setUp()
        self.assertNotIn("limit", self.run_sets())
        self.assertEqual((sets.BRC.limit, sets.TOTT.limit), ("", ""))

    def test_a_resume_under_another_cap_is_refused(self):
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        (self.root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 80\n", encoding="utf-8")
        with self.assertRaises(LayoutError):
            sets.run(self.layout, self.table, resume=Path(report["out"]), log=lambda _: None)

    def paused_run(self, overlay) -> Path:
        """A run begun under `overlay` and paused by the owner after two seeds."""
        self.layout.rules_overlay = overlay
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        self.assertEqual(report["paused"], "owner online")
        return Path(report["out"])

    def test_a_resume_under_another_overlay_is_refused(self):
        """#752 r1 I-1: one run, one overlay, so no run mixes traced and untraced seeds: a run begun under dungeon-gate
        never resumes under the pull trace's, nor the reverse; under its own it does, and says so."""
        for began, other in (("dungeon-gate", sets.PULLTRACE), (sets.PULLTRACE, "dungeon-gate")):
            with self.subTest(began=began):
                out = self.paused_run(began)
                state = (out / "state.json").read_text(encoding="utf-8")
                self.layout.rules_overlay = other
                with self.assertRaisesRegex(LayoutError, f"began under the {began} overlay"):
                    sets.run(self.layout, self.table, resume=out, log=lambda _: None)
                self.assertEqual((out / "state.json").read_text(encoding="utf-8"), state)
                self.layout.rules_overlay = began
                report = self.run_sets(resume=out)
                self.assertTrue(report["ok"], report)
                self.assertEqual(report["overlay"], began)
        self.layout.rules_overlay = "dungeon-gate"

    def test_a_run_from_before_the_overlay_was_kept_began_under_its_table_s(self):
        """A state.json written before #752 names no overlay: its table's pin was the only one the sets accepted."""
        out = self.paused_run("dungeon-gate")
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        del state["overlay"]
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.layout.rules_overlay = sets.PULLTRACE
        with self.assertRaisesRegex(LayoutError, "began under the dungeon-gate overlay"):
            sets.run(self.layout, self.table, resume=out, log=lambda _: None)
        self.layout.rules_overlay = "dungeon-gate"
        report = self.run_sets(resume=out)
        self.assertEqual(report["overlay"], "dungeon-gate")
        self.assertEqual(json.loads((out / "state.json").read_text(encoding="utf-8"))["overlay"], "dungeon-gate")
        # #752 r2 M-6: judging such a run again names its table's overlay, whatever the layout names now.
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        del state["overlay"]
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.layout.rules_overlay = sets.PULLTRACE
        self.assertEqual(sets.rejudge(self.layout, self.table, out)["overlay"], "dungeon-gate")
        self.layout.rules_overlay = "dungeon-gate"

    def test_judging_again_names_the_overlay_the_run_ran_under(self):
        """#752 r1 I-1: the chain provisions dungeon-gate again after B's runs; a later rejudge still says pulltrace."""
        self.layout.rules_overlay = sets.PULLTRACE
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.layout.rules_overlay = "dungeon-gate"
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(again["overlay"], sets.PULLTRACE)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["overlay"], sets.PULLTRACE)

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

    def one_run(self, until):
        """One seed's plan on a started world, with a hook that may end its run: the result, and what was logged."""
        self.start(self.layout)
        said = []
        result = sets.run_one(lambda: self.ra(self.layout), self.layout, self.table, SPECS[0], 1, said.append,
                              on_stop=lambda plan: said.append(f"on_stop {plan}"), until=until)
        return result, said

    def test_a_hook_that_ends_a_run_has_its_reason_logged_and_the_run_is_not_manual(self):
        """#815: the log line is the only place that keeps the reason."""
        self.dc.hang = {1}
        result, said = self.one_run(lambda plan, run: "his pull has ended")
        self.assertEqual(said, ["Test set A seed 1: plan tp-1",
                                "Test set A seed 1: his pull has ended, stopping plan tp-1"])
        self.assertEqual([t for t in self.dc.sent if " stop " in t], [".dc test plan stop tp-1"])
        self.assertEqual((result["record"]["result"], result["manual"], result["crashed"]), ("aborted", False, False))

    def test_a_hook_is_not_asked_before_the_run_has_launched(self):
        self.dc.late = {1: 3}
        asked = []
        result, said = self.one_run(lambda plan, run: asked.append((plan, run)))
        self.assertEqual(set(asked), {("tp-1", "tr-tp-1")})
        self.assertEqual((result["record"]["result"], result["manual"], said),
                         ("success", False, ["Test set A seed 1: plan tp-1"]))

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
                [out] = [d for d in (self.root / "data/runs").iterdir() if f"-{self.table.key}-sets-" in d.name]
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
        report = self.run_through()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        self.assertEqual((report["faults"], report["crashed"]), (1, 0))

    # A reason says why a world ended by itself; it is no word on a second plan that never launches (PM, 2026-12-24)

    def test_faults_in_a_row_count_on_over_a_world_s_own_end(self):
        self.dc.die = {2: 1}
        out = Path(self.run_sets()["out"])
        self.dc.refuse = {2: 1}
        report = self.run_sets(resume=out, reason="read its log")
        self.assertIn("2 plans in a row", report.get("error", ""))
        self.assertEqual(self.seeds_started(), [1, 2, 2])
        self.dc.refuse = {2: 1}  # that stop was a person's to lift, and the count begins again
        report = self.run_sets(resume=out)
        self.assertTrue(report["ok"], report)

    def test_a_fault_counts_on_when_the_world_ends_between_two_plans(self):
        def online(*args, **kw):
            if len(self.dc.plans) == 2 and self.running:
                self.running = False
        self.dc.refuse = {2: 2}
        with patch.object(sets.presence, "owner_offline", side_effect=online):
            report = self.run_sets()
        self.assertIn("the world ended by itself", report["error"])
        report = self.run_sets(resume=Path(report["out"]), reason="read its log")
        self.assertIn("2 plans in a row", report.get("error", ""))

    def test_a_held_end_carries_no_count_over_a_pause(self):
        """The sets went on after it, so a later pause starts the count again, as it always did."""
        self.dc.refuse, self.dc.die = {2: 1}, {2: 1}  # tp-2 is a fault, and the guard held tp-3
        self.hold("tp-3")
        self.live = [None, None, None, "owner online"]
        report = self.run_sets()
        self.assertEqual((report["paused"], self.ends(report)),
                         ("owner online", [("before set A seed 2 launched", self.BY_GUARD)]))
        self.dc.refuse = {2: 1}
        report = self.run_sets(resume=Path(report["out"]))
        self.assertTrue(report["ok"], report)

    def test_the_count_survives_a_guard_file_nobody_can_read(self):
        self.dc.refuse, self.dc.die = {2: 1}, {2: 1}  # tp-2 is a fault, and the world dies under tp-3
        self.hold("tp-3", write=self.spoil_void_file)
        report = self.run_sets()
        self.assertIn("unreadable", report["void_error"])
        out = Path(report["out"])
        (out / sets.VOID_FILE).unlink()
        self.dc.refuse = {2: 1}
        self.assertIn("2 plans in a row", self.run_sets(resume=out, reason="read its log").get("error", ""))

    def test_the_count_survives_ctrl_c(self):
        self.dc.refuse, self.dc.late = {2: 1}, {2: 9}  # tp-2 is a fault, and tp-3 has not launched yet
        out, report = self.cut_off(3)
        self.assertEqual(self.ends(report), [("at set A seed 2", None)])
        self.dc.refuse, self.dc.late = {2: 1}, {}
        self.assertIn("2 plans in a row", self.run_sets(resume=out, reason="read its log").get("error", ""))

    def test_the_count_survives_a_hang(self):
        self.dc.refuse, self.dc.late = {2: 1}, {2: 9}
        with patch.object(sets.world, "stop", side_effect=self.HANGS):
            out, report = self.cut_off(3, gone=False)
        self.running = False
        self.assertEqual(self.ends(report), [("at set A seed 2", None)])
        self.dc.refuse, self.dc.late = {2: 1}, {}
        self.assertIn("2 plans in a row", self.run_sets(resume=out, reason="a deadlock").get("error", ""))

    def test_the_count_survives_a_second_resume(self):
        self.dc.die = {2: 1}
        out = Path(self.run_sets()["out"])
        self.live = ["owner online"]
        self.assertEqual(self.run_sets(resume=out, reason="read its log")["paused"], "owner online")
        self.dc.refuse = {2: 1}
        self.assertIn("2 plans in a row", self.run_sets(resume=out).get("error", ""))

    def test_a_world_that_ends_at_the_second_fault_in_a_row_names_both_and_the_count_begins_again(self):
        self.dc.refuse, self.dc.die = {2: 1}, {2: 1}
        report = self.run_sets()
        for said in ("the world ended by itself", "2 plans in a row"):
            self.assertIn(said, report["error"])
        self.dc.refuse = {2: 1}
        self.assertTrue(self.run_sets(resume=Path(report["out"]), reason="read its log")["ok"])

    def test_a_launched_run_ends_the_row_even_if_its_world_ended_under_it(self):
        self.dc.refuse, self.dc.crash = {2: 1}, {2}
        out = Path(self.run_sets()["out"])
        self.dc.refuse = {3: 1}
        self.assertNotIn("error", self.run_sets(resume=out, reason="read its log"))

    def test_a_launched_run_that_the_report_settles_ends_the_row_too(self):
        """Codex on #826: the error that says why skipped the loop's own word on it, and the old count came back."""
        wrong = {"tp-3": dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=False))}
        for how, again, counted in (("never saved", 3, "lost run"), ("cut off", 3, None),
                                    ("in blue gear", 2, "gear fault"), ("under another setting", 2, "settings fault")):
            with self.subTest(how=how):
                self.setUp()
                self.dc.refuse = {2: 1}  # tp-2 is a fault, and the world ends under or after tp-3
                if how == "cut off":
                    out, report = self.cut_off(3)
                else:
                    self.dc.fall, self.dc.rested = {"tp-3"}, wrong if how == "under another setting" else {}
                    worn = {"never saved": self.UNSAVED, "in blue gear": (196.0, 193.0)}.get(how)
                    self.wear = {"tp-3": worn} if worn else {}
                    report = self.run_sets()
                    out = Path(report["out"])
                    self.assertEqual(report["failed_setups"][-1]["counted"], counted)
                self.dc.refuse, self.dc.rested = {again: 1}, {}
                report = self.run_sets(resume=out, reason="read its log")
                self.assertIsNone(report.get("error"))
                self.assertEqual(self.seeds_started(), [1, 2, 2, *([2, 2] if again == 2 else [3]), 3, 11, 12, 16])

    def test_a_launched_run_whose_setup_failed_ends_no_row(self):
        self.dc.refuse, self.dc.setup, self.dc.setup_kills = {2: 1}, {2: [[]]}, True
        out, report = self.cut_off(3, recorded=True)
        self.assertEqual([f["seed"] for f in self.state_of(report)["faults"]], [2, 2])
        self.dc.refuse = {2: 1}
        self.assertIn("2 plans in a row", self.run_sets(resume=out, reason="read its log").get("error", ""))

    def test_a_run_after_the_resume_ends_the_row(self):
        self.dc.die = {2: 1}
        out = Path(self.run_sets()["out"])
        self.live = [None, "owner online"]  # it pauses after seed 2's run
        self.assertEqual(self.run_sets(resume=out, reason="read its log")["paused"], "owner online")
        self.dc.refuse = {3: 1}
        self.assertNotIn("error", self.run_sets(resume=out))

    def test_a_plan_that_has_not_launched_within_the_launch_wait_is_stopped_and_run_again(self):
        self.dc.idle = {2: 1}
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertIn(".dc test plan stop tp-2", self.dc.sent)
        self.assertLess(self.clock.now - 1000.0, sets.HARD_CAP_S)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
        self.assertEqual((report["faults"], report["manual"]), (1, 0))

    # Review M2 (PM, 2026-12-24): a launched run whose setup failed is a setup fault too

    def test_a_run_whose_setup_failed_is_a_setup_fault_whatever_party_its_record_holds(self):
        """dungeon-clear logs the launch before its bots log in and fills `comp` one member at a time: a login that
        times out leaves none of it, or a part. Never a party mismatch and never a lost run, in a suns seed as in a
        trial seed; the pending force is cleared and the seed runs again."""
        for seed, word in ((3, "suns"), (24, "trial")):
            whole = A24_PARTIES[seed]
            for party in ([], whole[:1], whole[:2], whole):
                with self.subTest(seed=seed, members=len(party)):
                    self.setUp()
                    self.tjs()
                    self.dc.setup = {seed: [party]}
                    report = self.run_sets()
                    self.assertNotIn("error", report)
                    self.assertTrue(report["ok"], report)
                    at = TJS_SEEDS.index(seed)
                    self.assertEqual(self.seeds_started(),
                                     [*TJS_SEEDS[:at + 1], *TJS_SEEDS[at:], 11, 12, 13, 14, 15])
                    self.assertEqual([r.record["compSeed"] for r in self.judged[0]["a"]], list(TJS_SEEDS))
                    self.assertEqual({r.record["result"] for r in self.judged[0]["a"]}, {"success"})
                    self.assertEqual((report["faults"], report["crashed"], report["manual"]), (1, 0, 0))
                    [fault] = self.state_of(report)["faults"]
                    self.assertEqual((fault["set"], fault["seed"], fault["variant"], fault["force"]),
                                     ("A", seed, word, "cleared"))
                    self.assertIn("setup_failed", fault["why"])
                    self.assertNotIn("pending", fault)

    def test_brc_s_failed_setups_are_faults_too_and_two_in_a_row_stop_the_sets(self):
        self.dc.setup = {2: [[]], 11: [[], A24_PARTIES[1][:3]]}
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 11])
        self.assertIn("setup_failed", report.get("error", ""))
        self.assertIn("2 plans in a row", report["error"])
        state = self.state_of(report)
        self.assertEqual([r["seed"] for r in state["runs"]], [1, 2, 3])
        self.assertEqual([f["seed"] for f in state["faults"]], [2, 11, 11])
        self.assertEqual((report["left"], self.judged), ({"B": 2, "S5": 1}, []))
        report = self.run_sets(resume=Path(report["out"]))
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started()[6:], [11, 12, 16])

    def test_a_plan_that_never_launched_and_a_failed_setup_count_in_the_same_row(self):
        self.dc.refuse, self.dc.setup = {2: 1}, {2: [[]]}
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2, 2])
        self.assertIn("2 plans in a row", report["error"])

    def test_no_plan_starts_while_a_failed_setup_s_plan_has_not_ended(self):
        self.dc.setup, self.dc.drain = {2: [[]], 12: [[]]}, 3
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        self.assertEqual((report["faults"], self.dc.overlaps), (2, 0))
        self.assertEqual([(f["plan"], f["run"]) for f in self.state_of(report)["faults"]],
                         [("tp-2", "tr-tp-2"), ("tp-6", "tr-tp-6")])

    def test_proof_never_counts_a_failed_setup_as_lost(self):
        self.gated("tjs")
        self.dc.setup, self.dc.lose = {2: [[]], 24: [A24_PARTIES[24][:2]], 11: [[]]}, {3}
        report = self.run_sets(mode="proof")
        self.assertTrue(report["ok"], report)
        self.assertNotIn("stopped_early", report)
        self.assertEqual((len(self.starts()), report["faults"]), (18, 3))

    def test_a_failed_setup_read_only_when_the_sets_settle_is_a_fault_and_its_seed_runs_again(self):
        self.dc.setup = {2: [A24_PARTIES[1][:2]]}
        out = self.run_killed(lambda: self.dc.plans.get("tp-2", {}).get("polls", 0) >= 1)
        self.dc.finish("tp-2")
        report = self.run_sets(resume=out)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
        self.assertTrue(report["ok"], report)
        [fault] = self.state_of(report)["faults"]
        self.assertEqual((fault["seed"], "setup_failed" in fault["why"]), (2, True))
        self.assertEqual((fault.get("setupStage"), fault.get("failReason")), LOGIN)

    def test_a_world_that_goes_down_with_a_failed_setup_boots_again_at_the_same_seed(self):
        self.tjs()
        self.dc.setup, self.dc.setup_kills = {2: [[]]}, True
        report = self.run_through()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started()[:4], [1, 2, 2, 3])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        self.assertEqual([(f["seed"], f["force"]) for f in self.state_of(report)["faults"]], [(2, "world down")])

    def test_only_a_failed_setup_is_a_setup_fault(self):
        """The other way round a lost run would run again until it clears: a wipe and a run stopped at the cap stay the
        sample's, whatever party their records hold, and a party that breaks the rule still stops the sets, with its
        result. So does a failed setup of another seed."""
        self.dc.lose, self.dc.hang, self.dc.comps = {1}, {2}, {1: [], 2: [], 3: []}
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])
        self.assertEqual([r.record["result"] for r in self.judged[0]["a"]], ["wipe", "aborted", "success"])
        self.assertEqual((report["faults"], report["manual"]), (0, 1))
        self.setUp()
        self.tjs()
        self.dc.lose, self.dc.comps = {2}, {2: A24_PARTIES[2][:2]}
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2])
        self.assertIn("is not the seed's run", report["error"])
        self.assertIn("result wipe", report["error"])
        self.setUp()
        self.dc.setup, self.dc.wrong = {2: [[]]}, {2: 9}
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2])
        self.assertIn("compSeed 9", report["error"])

    # Re-review R1 (PM, 2026-12-24): a setup that failed once its party may stand in the instance is a lost run

    def test_each_stage_is_a_setup_fault_only_before_anybody_can_be_in_the_instance(self):
        """Doubt never hides a loss: a stage from the tank's teleport on, one dungeon-clear does not name, and none at
        all leave a lost run, never a party mismatch, whatever party the record holds. Either way the force is cleared,
        since the record can't show whether an instance took it."""
        for stage, fault in ([(s, True) for s in BEFORE_ENTRY] + [(s, False) for s in FROM_ENTRY + NO_STAGE]):
            for party in ([], A24_PARTIES[2]):
                with self.subTest(stage=stage, members=len(party)):
                    self.setUp()
                    self.tjs()
                    self.dc.setup, self.dc.stages = {2: [party]}, {2: (stage, "why it failed")}
                    report = self.run_sets()
                    self.assertNotIn("error", report)
                    self.assertEqual(self.seeds_started(),
                                     [1, 2, *([2] if fault else []), *TJS_SEEDS[2:], 11, 12, 13, 14, 15])
                    a = self.judged[0]["a"]
                    self.assertEqual([r.record["compSeed"] for r in a], list(TJS_SEEDS))
                    self.assertEqual([r.record["compSeed"] for r in a if r.record["result"] == "setup_failed"],
                                     [] if fault else [2])
                    self.assertEqual((report["faults"], report["crashed"], report["manual"]), (int(fault), 0, 0))
                    self.assertEqual(self.dc.sent.count(".dojo tjs force clear"), 1)

    def test_a_failed_setup_s_stage_and_reason_are_in_the_state_and_in_every_report(self):
        """Nobody has to dig for a rerun's cause, nor for what a lost run's setup failed at."""
        self.dc.refuse, self.dc.setup = {3: 1}, {2: [[]], 12: [A24_PARTIES[1]]}
        self.dc.stages = {2: ("grouping", "group did not form"), 12: DEAD}
        self.live = [None] * 7 + ["owner online"]
        report = self.run_sets()
        self.assertEqual((report["paused"], self.seeds_started()), ("owner online", [1, 2, 2, 3, 3, 11, 12]))
        state = self.state_of(report)
        self.assertEqual([(f["seed"], f.get("setupStage"), f.get("failReason")) for f in state["faults"]],
                         [(2, "grouping", "group did not form"), (3, None, None)])
        listed = [
            dict(set="A", seed=2, counted="setup fault", setupStage="grouping", failReason="group did not form",
                 why="Test set A seed 2: plan tp-2: the run's setup failed, result setup_failed, stage grouping"),
            dict(set="A", seed=3, counted="setup fault", why="Test set A seed 3: plan tp-4 ended with no launch"),
            dict(set="B", seed=12, counted="lost run", setupStage=DEAD[0], failReason=DEAD[1])]
        self.assertEqual(report.get("failed_setups"), listed)
        out = Path(report["out"])
        report = self.run_sets(resume=out)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report.get("failed_setups"), listed)
        self.assertEqual(sets.rejudge(self.layout, self.table, out).get("failed_setups"), listed)
        self.assertEqual(json.loads((out / "report.json").read_text(encoding="utf-8")).get("failed_setups"), listed)

    def test_two_faults_in_a_row_name_the_last_one_s_stage(self):
        self.dc.setup, self.dc.stages = {2: [[], []]}, {2: ("provisioning", "provisioning timed out")}
        report = self.run_sets()
        self.assertIn("2 plans in a row", report["error"])
        self.assertIn("stage provisioning", report["error"])

    def test_proof_counts_a_setup_lost_in_the_instance_though_its_lines_cannot_be_read(self):
        """Its table reads no clear from it, None: an unread run never counts as lost, this one always does. In read
        mode it ends nothing, however many come in a row."""
        for mode, ran in (("proof", [1, 2, 3, 19, 22, 24]), ("read", [*TJS_SEEDS, 11, 12, 13, 14, 15])):
            with self.subTest(mode=mode):
                self.setUp()
                self.gated("tjs")
                self.dc.setup = {seed: [A24_PARTIES[seed]] for seed in (2, 24)}
                self.dc.stages = {2: DEAD, 24: (None, "no stage")}
                self.dc.unread = {2, 24} | ({7, 8} if mode == "read" else set())
                report = self.run_sets(mode=mode)
                self.assertNotIn("error", report)
                self.assertEqual((self.seeds_started(), report["faults"]), (ran, 0))
                if mode == "proof":
                    self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 4 clears in 6 runs, 9 needed"))
                else:
                    self.assertEqual(self.verdicts(report)["G2"], ("pass", "judged"))

    def test_setups_lost_in_the_instance_are_no_faults_in_a_row(self):
        self.dc.setup, self.dc.stages = {2: [[]], 3: [[]], 11: [[]]}, {2: DEAD, 3: DEAD, 11: DEAD}
        report = self.run_sets()
        self.assertNotIn("error", report)
        self.assertEqual((self.seeds_started(), report["faults"]), ([1, 2, 3, 11, 12, 16], 0))
        self.setUp()
        self.dc.refuse, self.dc.setup, self.dc.stages = {2: 1, 3: 1}, {2: [[]]}, {2: DEAD}
        report = self.run_sets()
        self.assertNotIn("error", report)
        self.assertEqual((self.seeds_started(), report["faults"]), ([1, 2, 2, 3, 3, 11, 12, 16], 2))

    def test_a_setup_lost_in_the_instance_and_read_only_when_the_sets_settle_never_runs_again(self):
        for stage in (DEAD, ("teleporting", "tank did not arrive at the dungeon entrance"), (None, "no stage")):
            with self.subTest(stage=stage[0]):
                self.setUp()
                self.tjs()
                self.dc.setup, self.dc.stages = {2: [[]]}, {2: stage}
                out = self.run_killed(lambda: self.dc.plans.get("tp-2", {}).get("polls", 0) >= 1)
                self.dc.finish("tp-2")
                report = self.run_sets(resume=out)
                self.assertNotIn("error", report)
                self.assertEqual((self.seeds_started(), report["faults"]), ([*TJS_SEEDS, 11, 12, 13, 14, 15], 0))
                self.assertEqual([r.record["result"] for r in self.judged[0]["a"]][:3],
                                 ["success", "setup_failed", "success"])

    def test_a_world_that_goes_down_with_a_setup_lost_in_the_instance_boots_again_at_the_next_seed(self):
        self.tjs()
        self.dc.setup, self.dc.stages, self.dc.setup_kills = {2: [A24_PARTIES[2]]}, {2: DEAD}, True
        report = self.run_through()
        self.assertNotIn("error", report)
        self.assertEqual((self.seeds_started()[:4], report["faults"]), ([1, 2, 3, 19], 0))
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        self.assertNotIn(".dojo tjs force clear", self.dc.sent)

    def test_a_lost_setup_s_clear_is_held_to_its_answer_and_the_run_stays_lost(self):
        """The tank that never arrived made no instance, so its force is pending. A clear not answered `cleared` stops
        the sets, one that takes the world down boots it again, and neither runs the seed again."""
        for fault in ("clear_garbled", "clear_kills"):
            with self.subTest(fault=fault):
                self.setUp()
                self.tjs()
                self.dc.setup = {2: [A24_PARTIES[2]]}
                self.dc.stages = {2: ("teleporting", "tank did not arrive at the dungeon entrance")}
                setattr(self.dc, fault, True)
                report = self.run_through()
                if fault == "clear_garbled":
                    self.assertIn("force clear got an unexpected answer", report.get("error", ""))
                    state = self.state_of(report)
                    self.assertEqual([(r["seed"], r["record"]["result"]) for r in state["runs"]],
                                     [(1, "success"), (2, "setup_failed")])
                    self.dc.clear_garbled = False
                    report = self.run_sets(resume=Path(report["out"]))
                self.assertNotIn("error", report)
                self.assertEqual((self.seeds_started(), report["faults"]), ([*TJS_SEEDS, 11, 12, 13, 14, 15], 0))
                self.assertEqual([c[0] for c in self.calls].count("start"), 2)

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
        """Codex P2 on #692: the run is not ok while its world may still be running. Nor is it judged before a person
        said why the server stopped answering, as after a crash (PM, 2026-12-30)."""
        for live, left in (([], {}), ([None] * 2 + ["owner online"], dict(A=1, B=2, S5=1))):  # done, or in a pause
            with self.subTest(left=left):
                self.setUp()
                self.live = live
                with patch.object(sets.world, "stop", side_effect=self.HANGS):
                    report = self.run_sets()
                self.assertEqual((self.judged, report.get("gates", []), report["left"]), ([], [], left))
                self.assertFalse(report["stopped"])
                self.assertIn("did not exit", report["shutdown_error"])
                self.assertFalse(report["ok"])
                self.running, self.live = False, []
                self.assert_hung(report, "after set S5 seed 16" if not left else "after set A seed 2")
                again = self.run_sets(resume=Path(report["out"]), reason="a deadlock")
                self.assertTrue(again["ok"], again)
                self.assertEqual((self.ends(again), self.seeds_started()),
                                 ([("after set S5 seed 16" if not left else "after set A seed 2", "a deadlock")],
                                  [1, 2, 3, 11, 12, 16]))

    HANGS = sets.world.WorldError("worldserver did not exit")

    def assert_hung(self, report, when):
        """The server stopped answering there: the report's error and list say so, and neither a plain resume nor a
        judgment goes on."""
        said, out = f"the server stopped answering {when}; its last log: ", Path(report["out"])
        self.assertIn(said, report.get("error", ""))
        self.assertEqual((report["paused"], self.ends(report)), (None, [(when, None)]))
        for refused in (lambda: self.run_sets(resume=out), lambda: sets.rejudge(self.layout, self.table, out)):
            with self.assertRaisesRegex(LayoutError, f"{re.escape(said)}.*--reason"):
                refused()

    def test_new_sets_name_an_earlier_run_whose_server_hung(self):
        self.live = [None, "owner online"]
        said = []
        with patch.object(sets.world, "stop", side_effect=self.HANGS):
            first = Path(self.run_sets()["out"])
        self.running, self.live = False, ["owner online"]
        report = sets.run(self.layout, self.table, log=said.append)
        [end] = report.get("earlier_ends", [{}])
        self.assertEqual((end.get("folder"), end.get("when")), (first.name, "after set A seed 1"))
        self.assertTrue([line for line in said if first.name in line and "stopped answering after set A seed 1" in line],
                        said)

    def test_a_session_closed_properly_says_so_before_its_logs_are_copied(self):
        """M3 of #847's second review: a runner killed in the copying left a closed world that read as never closed."""
        retain = sets.offline.retain_runtime_logs

        def killed(*args):
            raise Killed()
        self.wear = {"tp-2": self.UNSAVED}
        with patch.object(sets.offline, "retain_runtime_logs", side_effect=killed), self.assertRaises(Killed):
            self.run_sets()
        [path] = self.set_folders()
        self.assertEqual([s.get("closed") for s in json.loads(path.read_text(encoding="utf-8"))["sessions"]], [True])
        self.assertIs(sets.offline.retain_runtime_logs, retain)
        report = self.run_sets(resume=path.parent)
        self.assertEqual([f["counted"] for f in report["failed_setups"]], ["gear fault"])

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
        report = self.run_through()
        self.assertEqual(report["paused"], "owner online")
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual(self.seeds_started(), [1, 2])
        self.assert_presence_before_each_start()

    def test_every_boot_follows_an_owner_check_of_its_own(self):
        self.dc.crash = {2, 12}
        self.run_through()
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

    # What the groups wear (PM 2026-12-25): until then every one wore blue gear, item level 196, whatever its set named

    def test_a_record_of_blue_gear_is_not_the_seed_s_run(self):
        self.dc.blue = {2}
        report = self.run_sets()
        self.assertIn("gearQuality 3", report.get("error", ""))
        self.assertEqual((self.seeds_started(), self.judged), ([1, 2], []))

    def test_a_group_dressed_otherwise_stops_the_sets_and_its_run_counts_for_nothing(self):
        for worn, why in (((196.0, 193.0), "average 196.0, more than 15 below the 245"),
                          ((246.0, 240.0), "average 246.0, above the cap of 245"),
                          ((238.0, 204.0), "lowest member 204.0, more than 30 below the 245")):
            with self.subTest(worn=worn):
                self.setUp()
                self.wear = {"tp-2": worn}
                report = self.run_sets()
                self.assertIn(why, report.get("error", ""))
                self.assertEqual((report["ok"], self.seeds_started(), self.judged), (False, [1, 2], []))
                state = self.state_of(report)
                self.assertEqual([r["seed"] for r in state["runs"]], [1])
                self.assertEqual([(f["seed"], why in f["why"]) for f in state["faults"]], [(2, True)])
                self.wear = {}
                report = self.run_sets(resume=report["out"])
                self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
                self.assertEqual([r.record["planId"] for r in self.judged[0]["a"]], ["tp-1", "tp-3", "tp-4"])
                self.assertTrue(report["ok"], report)

    def test_every_run_its_gear_ruled_out_is_listed_with_its_result(self):
        """Won or lost, and for good: nobody can suspect later that only the bad ones ran again."""
        for lose, result in ((set(), "success"), ({2}, "wipe")):
            for worn, why in (((196.0, 193.0), "average 196.0"),
                              (gear.Unread("1 of its 5 missing"), "1 of its 5 missing")):
                with self.subTest(result=result, why=why):
                    self.setUp()
                    self.dc.lose, self.wear = lose, {"tp-2": worn}
                    report = self.run_sets()
                    [listed] = report["failed_setups"]
                    self.assertIn(why, listed.pop("why"))
                    want = dict(set="A", seed=2, counted="gear fault", result=result)
                    self.assertEqual(listed, want)
                    self.dc.lose = set()
                    report = self.run_sets(resume=report["out"])
                    [listed] = report["failed_setups"]
                    self.assertEqual({k: v for k, v in listed.items() if k != "why"}, want)

    def test_a_group_that_cannot_be_read_stops_the_sets_too(self):
        self.wear = {"tp-2": gear.Unread("1 of its 5 characters still online")}
        report = self.run_sets()
        self.assertIn("1 of its 5 characters still online", report.get("error", ""))
        state = self.state_of(report)
        self.assertEqual(([r["seed"] for r in state["runs"]], [f["seed"] for f in state["faults"]]), ([1], [2]))

    UNSAVED = gear.Unread("1 of its 5 characters still online")

    def test_a_run_whose_world_ended_before_its_characters_were_saved_is_a_crash(self):
        """PM, 2026-12-30: it stays lost and its seed never runs again, whatever its record says, or a lost run would
        get a second chance. The world is gone as the record is found, or goes during the reading, or the runner is cut
        off in it."""
        unread = self.UNSAVED
        for lose, result in ((set(), "success"), ({2}, "wipe")):
            for how in ("one poll", "in the reading", "cut off"):
                with self.subTest(result=result, how=how):
                    self.setUp()

                    def falls():
                        self.running, self.wear = False, {"tp-2": unread}
                        raise KeyboardInterrupt if how == "cut off" else unread
                    self.dc.lose, self.dc.fall = lose, {"tp-2"} if how == "one poll" else set()
                    self.wear = {"tp-2": unread if how == "one poll" else falls}
                    if how == "cut off":
                        with self.assertRaises(KeyboardInterrupt):
                            sets.run(self.layout, self.table, log=lambda _: None)
                    else:
                        self.run_sets()
                    [path] = self.set_folders()
                    out, state = path.parent, json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual(([(r["seed"], r["crashed"]) for r in state["runs"]], state["faults"]),
                                     ([(1, False), (2, True)], []))
                    self.assertEqual(self.ends(state), [("after set A seed 2", None)])
                    self.assert_needs_a_reason(out, "after set A seed 2")
                    self.dc.lose = set()
                    report = self.run_sets(resume=out, reason="read its log")
                    self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])
                    lost = self.judged[0]["a"][1]
                    self.assertEqual((lost.crashed, lost.record, lost.lines, report["crashed"]), (True, None, [], 1))
                    [listed] = report["failed_setups"]
                    self.assertIn("1 of its 5 characters still online", listed.pop("why"))
                    self.assertEqual(listed, dict(set="A", seed=2, counted="lost run", result=result))
                    self.assertEqual([g["seed"] for g in report["gear"]], [1, 3, 11, 12, 16])
                    kept = [r.lines for r in self.judged[0]["a"]]
                    self.assertEqual([bool(lines) for lines in kept], [True, False, True])  # no other run has its lines

    def never_closed(self, how):
        """Seed 2's run has its record, and its world goes before anybody closes it: its runner is killed hard while it
        reads the group, or the world hangs and ends by a person's hand. The sets' folder."""
        kept = {}

        def reads():
            [path] = self.set_folders()
            if how == "killed":
                self.running = False
                kept.setdefault(path, path.read_text(encoding="utf-8"))
                raise Killed()
            raise self.UNSAVED
        self.wear = {"tp-2": reads}
        hangs = sets.world.WorldError("worldserver pid 1 still running 180 s after shutdown")
        if how == "killed":
            with self.assertRaises(Killed):
                self.run_sets()
            [(path, text)] = kept.items()
            path.write_text(text, encoding="utf-8")  # as the kill left it
        else:
            with patch.object(sets.world, "stop", side_effect=hangs):
                self.run_sets()
            [path] = self.set_folders()
        self.running, self.wear = False, {"tp-2": self.UNSAVED}
        return path.parent

    @staticmethod
    def report_of(out):
        return json.loads((out / "report.json").read_text(encoding="utf-8"))

    @staticmethod
    def why(how):
        """The reason a resume needs after `never_closed`: nobody saw a killed runner's world end."""
        return "a deadlock" if how == "hangs" else None

    def test_a_run_never_saved_is_lost_too_if_its_runner_never_closed_its_world(self):
        """PM, 2026-12-30 (M2 of #826's third review): both of these gave a finished, lost run a second chance."""
        for how in ("killed", "hangs"):
            for lose, result in ((set(), "success"), ({2}, "wipe")):
                with self.subTest(how=how, result=result):
                    self.setUp()
                    self.dc.lose = lose
                    out = self.never_closed(how)
                    self.dc.lose = set()
                    if how == "hangs":
                        self.assert_hung(self.report_of(out), "after set A seed 2")
                    report = self.run_sets(resume=out, reason=self.why(how))
                    self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])
                    [listed] = report["failed_setups"]
                    self.assertEqual(listed.pop("why"), "its runner never closed its world, and what its group wore can't "
                                                        "be read: 1 of its 5 characters still online")
                    self.assertEqual(listed, dict(set="A", seed=2, counted="lost run", result=result))

    def test_a_session_closed_as_usual_says_nothing_about_one_that_was_not(self):
        """A resume before this one closed its world; the run's own world nobody closed."""
        self.live = [None, "owner online"]
        first = Path(self.run_sets()["out"])
        self.assertEqual(self.seeds_started(), [1])
        self.live = []

        def reads():
            self.running = False
            raise Killed()
        self.wear = {"tp-2": reads}
        kept = []
        with (patch.object(sets.Sessions, "end", lambda sessions, *_: kept.append(sessions)),
              self.assertRaises(Killed)):
            self.run_sets(resume=first)
        state = json.loads((first / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([bool(s.get("closed")) for s in state["sessions"]], [True, False])
        self.wear = {"tp-2": self.UNSAVED}
        report = self.run_sets(resume=first, reason="read its log")
        self.assertEqual((self.seeds_started(), [f["counted"] for f in report["failed_setups"]]),
                         ([1, 2, 3, 11, 12, 16], ["lost run"]))

    def test_a_group_read_in_blue_is_a_gear_fault_whoever_closed_its_world(self):
        out = self.never_closed("killed")
        self.wear = {"tp-2": (196.0, 193.0)}
        report = self.run_sets(resume=out)
        self.assertEqual([f["counted"] for f in report["failed_setups"]], ["gear fault"])

    def test_nor_does_that_hide_another_rest_setting(self):
        for how in ("killed", "hangs"):
            with self.subTest(how=how):
                self.setUp()
                self.dc.rested = {"tp-2": dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=False))}
                out = self.never_closed(how)
                if how == "hangs":
                    self.assert_hung(self.report_of(out), "after set A seed 2")
                report = self.run_sets(resume=out, reason=self.why(how))
                self.assertEqual([f["counted"] for f in report["failed_setups"]], ["gear and settings fault"])

    def test_a_record_that_names_another_rest_setting_is_a_fault_though_its_group_was_never_saved(self):
        """PM, 2026-12-30: the proof was saved, whatever the equipment says, so the run says nothing either way."""
        for named in (dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=False)),
                      dict(settings=dict(smartRest=True))):  # beside one it doesn't name
            for lose, result in ((set(), "success"), ({2}, "wipe")):
                with self.subTest(named=named, result=result):
                    self.setUp()
                    self.dc.lose, self.dc.fall, self.dc.rested = lose, {"tp-2"}, {"tp-2": named}
                    self.wear = {"tp-2": self.UNSAVED}
                    report = self.run_sets()
                    state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
                    self.assertEqual((self.ends(report), [r["seed"] for r in state["runs"]]),
                                     ([("after set A seed 2", None)], [1]))
                    [listed] = report["failed_setups"]
                    self.assertRegex(listed.pop("why"), "1 of its 5 characters still online; its group's rest settings: "
                                                        "(restManaPct 0, not 65|.*smartRest True, not False)")
                    self.assertEqual(listed, dict(set="A", seed=2, counted="gear and settings fault", result=result))
                    self.dc.lose, self.dc.rested = set(), {}
                    self.run_sets(resume=Path(report["out"]), reason="read its log")
                    self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])

    def test_a_record_that_names_no_rest_settings_proves_nothing_about_a_group_never_saved(self):
        """PM, 2026-12-30: that run stays lost, as one with the right settings does."""
        for lose, result in ((set(), "success"), ({2}, "wipe")):
            with self.subTest(result=result):
                self.setUp()
                self.dc.lose, self.dc.fall, self.dc.rested = lose, {"tp-2"}, {"tp-2": dict(settings=None)}
                self.wear = {"tp-2": self.UNSAVED}
                report = self.run_sets()
                [listed] = report["failed_setups"]
                self.assertRegex(listed.pop("why"), "^its world ended before its characters were saved: "
                                                    ".*1 of its 5 characters still online$")
                self.assertEqual(listed, dict(set="A", seed=2, counted="lost run", result=result))
                self.dc.lose, self.dc.rested = set(), {}
                self.run_sets(resume=Path(report["out"]), reason="read its log")
                self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])

    def test_a_group_read_as_dressed_otherwise_stays_a_fault_though_its_world_ended(self):
        """What it wore was saved, so the end cost the run nothing."""
        self.dc.fall, self.wear = {"tp-2"}, {"tp-2": (196.0, 193.0)}
        report = self.run_sets()
        self.assertEqual((self.ends(report), [f["counted"] for f in report["failed_setups"]]),
                         ([("after set A seed 2", None)], ["gear fault"]))
        self.run_sets(resume=Path(report["out"]), reason="read its log")
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])

    def test_a_group_that_cannot_be_read_is_no_crash_for_an_end_of_an_earlier_session(self):
        self.dc.crash, self.wear = {"tp-1"}, {"tp-2": gear.Unread("1 of its 5 missing")}
        out = Path(self.run_sets()["out"])
        report = self.run_sets(resume=out, reason="read its log")
        self.assertEqual([(f["seed"], f["counted"]) for f in report["failed_setups"]], [(2, "gear fault")])
        self.run_sets(resume=out)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])

    def test_every_run_keeps_what_its_group_wore(self):
        report = self.run_sets()
        self.assertEqual([r.get("gear") for r in self.state_of(report)["runs"]],
                         [dict(average=a, lowest=a - 2, looted=0, above=0, members=[])
                          for a in (238.0,) * 3 + (225.0,) * 2 + (238.0,)])
        self.assertEqual(report.get("gear"), [dict(set=s, seed=n, average=a, lowest=a - 2, looted=0, above=0)
                                              for s, n, a in
                                              [("A", 1, 238.0), ("A", 2, 238.0), ("A", 3, 238.0), ("B", 11, 225.0),
                                               ("B", 12, 225.0), ("S5", 16, 238.0)]])

    def test_the_jade_serpent_s_set_a_expects_277_under_its_cap_of_308(self):
        """The database holds 51 pieces at 308 and epics to 284, so no group reaches the cap. Set B is as every other
        set: its cap is what it expects."""
        for plan, worn, seeds in ((1, (262.0, 250.0), 15), (1, (261.9, 250.0), 1), (1, (308.1, 300.0), 1),
                                  (11, (249.0, 240.0), 15), (11, (248.9, 240.0), 11), (11, (264.1, 260.0), 11)):
            with self.subTest(plan=plan, worn=worn):
                self.setUp()
                self.tjs()
                self.wear = {f"tp-{plan}": worn}
                self.run_sets()
                self.assertEqual(len(self.seeds_started()), seeds)

    def test_a_failed_setup_s_party_is_not_read(self):
        """It holds the party as far as it got; lost in the instance, it stays the sample's."""
        self.dc.setup, self.dc.stages = {2: [A24_PARTIES[1][:2]]}, {2: DEAD}
        self.wear = {"tp-2": (0.0, 0.0)}
        report = self.run_sets()
        self.assertNotIn("error", report)
        self.assertEqual(self.gear_read, ["tp-1", "tp-3", "tp-4", "tp-5", "tp-6"])
        self.assertEqual(self.judged[0]["a"][1].record["result"], "setup_failed")

    def test_a_runner_that_died_before_the_reading_reads_it_at_the_resume(self):
        for worn, kept in (((238.0, 236.0), [1, 2]), ((196.0, 193.0), [1])):
            with self.subTest(worn=worn):
                self.setUp()
                self.live = [None, None, "owner online"]
                report = self.run_sets()
                state = self.state_of(report)
                self.assertEqual([r["seed"] for r in state["runs"]], [1, 2])
                state["runs"][-1].pop("gear", None)
                state["runs"][-1].update(record=None, pending=True)
                (Path(report["out"]) / "state.json").write_text(json.dumps(state), encoding="utf-8")
                self.wear, self.live = {"tp-2": worn}, ["owner online"]
                state = self.state_of(self.run_sets(resume=report["out"]))
                self.assertEqual([r["seed"] for r in state["runs"]], kept)
                self.assertEqual([(r.get("gear") or {}).get("average") for r in state["runs"]], [238.0] * len(kept))
                self.assertEqual([f["seed"] for f in state["faults"]], [2][:2 - len(kept)])

    def test_sets_begun_in_blue_gear_take_no_new_run_and_are_judged_as_they_were(self):
        """Theirs and the new ones never count together. A state from before 2026-12-25 names no quality."""
        self.live = [None, None, "owner online"]
        report = self.run_sets()
        out = Path(report["out"])

        def began_before(out):
            state = json.loads((out / "state.json").read_text(encoding="utf-8"))
            state.pop("quality", None)
            for r in state["runs"]:
                r["record"]["gearQuality"] = 3
                r.pop("gear", None)
            (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        began_before(out)
        with self.assertRaisesRegex(LayoutError, "quality"):
            sets.run(self.layout, self.table, resume=out, log=lambda _: None)
        self.assertEqual(self.seeds_started(), [1, 2])
        self.setUp()
        out = Path(self.run_sets()["out"])
        began_before(out)
        self.assertTrue(sets.rejudge(self.layout, self.table, out)["ok"])

    # How the groups rest (PM 2026-12-25 03:08): 65 % mana from then on, and the record says what applied

    def test_a_run_under_other_rest_settings_stops_the_sets_and_counts_for_nothing(self):
        for rested, why in ((dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=False)),
                             "restManaPct 0, not 65"),
                            (dict(watchdog=dict(pauseGraceS=300)), "pauseGraceS 300, not 60"),
                            (dict(settings=None), "restManaPct not in the record")):
            for lose, result in ((set(), "success"), ({2}, "wipe")):
                with self.subTest(why=why, result=result):
                    self.setUp()
                    self.dc.lose, self.dc.rested = lose, {"tp-2": rested}
                    report = self.run_sets()
                    self.assertIn(why, report.get("error", ""))
                    self.assertEqual((report["ok"], self.seeds_started(), self.judged), (False, [1, 2], []))
                    state = self.state_of(report)
                    self.assertEqual(([r["seed"] for r in state["runs"]], [f["seed"] for f in state["faults"]]),
                                     ([1], [2]))
                    [listed] = report["failed_setups"]
                    self.assertIn(why, listed.pop("why"))
                    self.assertEqual(listed, dict(set="A", seed=2, counted="settings fault", result=result))
                    self.dc.lose, self.dc.rested = set(), {}
                    report = self.run_sets(resume=report["out"])
                    self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
                    self.assertTrue(report["ok"], report)

    def test_gear_and_settings_that_are_both_wrong_are_named_together(self):
        """Else the next run stops on the second one."""
        self.wear = {"tp-2": (196.0, 193.0)}
        self.dc.rested = {"tp-2": dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=False))}
        report = self.run_sets()
        [listed] = report["failed_setups"]
        for said in (report.get("error", ""), listed.pop("why")):
            self.assertIn("average 196.0", said)
            self.assertIn("restManaPct 0, not 65", said)
        self.assertEqual(listed, dict(set="A", seed=2, counted="gear and settings fault", result="success"))

    def test_a_settings_fault_keeps_what_the_group_wore(self):
        self.dc.rested = {"tp-2": dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=False))}
        report = self.run_sets()
        [fault] = self.state_of(report)["faults"]
        self.assertEqual((fault.get("gear") or {}).get("average"), 238.0)
        self.assertEqual((fault.get("settings") or {}).get("restManaPct"), 0)
        self.assertEqual([listed["counted"] for listed in report["failed_setups"]], ["settings fault"])

    def test_a_fault_from_before_reads_as_it_did(self):
        """An older folder's fault names no `counted` of its own."""
        state = dict(runs=[], faults=[dict(set="A", seed=2, why="x", gear=dict(average=196.0), result="success"),
                                      dict(set="A", seed=3, why="y")])
        self.assertEqual([f["counted"] for f in sets._failed_setups(state)], ["gear fault", "setup fault"])

    def test_a_table_that_registers_another_pause_is_held_to_its_own(self):
        self.table = dataclasses.replace(self.table, rest=dict(rest.GATE, pauseGraceS=300))
        report = self.run_sets()
        self.assertIn("pauseGraceS 60, not 300", report.get("error", ""))
        self.setUp()
        self.table = dataclasses.replace(self.table, rest=dict(rest.GATE, pauseGraceS=300))
        self.dc.rested = {f"tp-{n}": dict(watchdog=dict(pauseGraceS=300)) for n in range(1, 7)}
        self.limit.write_text("DungeonClear.TestRun.PauseGraceS = 300\n", encoding="utf-8")
        with patch.object(sets.runs, "PAUSE_GRACE_S", 300):  # the gates' reader has one number for every dungeon
            report = self.run_sets()
        self.assertEqual((report["ok"], report["settings"]["pauseGraceS"]), (True, 300))

    def test_every_dungeon_registers_the_gates_values(self):
        tables = [table for table in vars(sets).values() if isinstance(table, sets.Sets)]
        self.assertGreaterEqual(len(tables), 3)
        for table in tables:
            with self.subTest(table=table.key):
                self.assertEqual(table.rest, rest.GATE)

    def test_the_report_names_the_settings_every_counted_run_had(self):
        report = self.run_sets()
        self.assertEqual((report.get("settings"), self.state_of(report).get("settings")), (rest.GATE, rest.GATE))

    def test_a_failed_setup_s_settings_are_not_read(self):
        """It never began, so its record holds none; lost in the instance, it stays the sample's."""
        self.dc.setup, self.dc.stages = {2: [A24_PARTIES[1][:2]]}, {2: DEAD}
        self.dc.rested = {"tp-2": dict(settings=None)}
        report = self.run_sets()
        self.assertNotIn("error", report)
        self.assertEqual(self.judged[0]["a"][1].record["result"], "setup_failed")

    def test_sets_begun_before_the_settings_were_measured_take_no_new_run_and_are_judged_as_they_were(self):
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])

        def began_before(out):
            state = json.loads((out / "state.json").read_text(encoding="utf-8"))
            state.pop("settings", None)
            for r in state["runs"]:
                r["record"].pop("settings", None)
            (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        began_before(out)
        with self.assertRaisesRegex(LayoutError, "rest settings"):
            sets.run(self.layout, self.table, resume=out, log=lambda _: None)
        self.assertEqual(self.seeds_started(), [1, 2])
        self.setUp()
        out = Path(self.run_sets()["out"])
        began_before(out)
        report = sets.rejudge(self.layout, self.table, out)
        self.assertEqual((report["ok"], report.get("settings")), (True, "not measured"))

    def test_a_record_that_is_not_the_seed_s_run_is_refused(self):
        """M3: the record must be the run the runner asked for: its seed, level and gear."""
        self.dc.wrong = {2: 99}
        report = self.run_sets()
        self.assertIn("compSeed 99", report["error"])
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([r["seed"] for r in state["runs"]], [1])
        self.assertEqual([f["seed"] for f in state["faults"]], [2])

    def test_a_world_that_went_down_between_runs_is_booted_again_at_the_next_seed(self):
        """M4, after the resume its reason allows (PM, 2026-12-24)."""
        answers = iter([None, "down"])

        def presence(layout, log=print, label=""):
            self.calls.append(("presence", self.running))
            if next(answers, None) == "down":
                self.running = False
            return None
        with patch.object(sets.presence, "owner_offline", side_effect=presence):
            report = self.run_through()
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

    def refuse_replaces(self, refused):
        """Windows refuses to replace a file another process has open: os.replace's calls numbered in `refused` fail."""
        calls = []

        def replace(source, target):
            calls.append(Path(target).name)
            if len(calls) in refused:
                raise PermissionError(13, "Access is denied", str(source), 5, str(target))
            REPLACE(source, target)
        patch.object(sets.os, "replace", side_effect=replace).start()
        return calls

    def test_a_save_refused_for_a_moment_is_tried_again(self):
        """Re-review R3: another run's --judge, or the guard, has state.json open for a moment while the runner saves
        its first launch (the sixth save), or that run's record."""
        for refused in ((6, 7), (7, 8, 9)):
            with self.subTest(refused=refused):
                self.setUp()
                calls = self.refuse_replaces(refused)
                report = self.run_sets()
                self.assertNotIn("error", report)
                self.assertTrue(report["ok"], report)
                self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16])
                self.assertEqual([r["seed"] for r in self.state_of(report)["runs"]], [1, 2, 3, 11, 12, 16])
                self.assertGreater(len(calls), max(refused))

    def test_a_save_that_stays_refused_fails_loudly_after_a_few_tries(self):
        self.live = [None, None, "owner online"]
        out = Path(self.run_sets()["out"])
        before, began = (out / "state.json").read_bytes(), self.clock.now
        calls = self.refuse_replaces(range(1, 10 ** 6))
        with self.assertRaisesRegex(PermissionError, "state.json"):
            sets._save(out, dict(json.loads(before), runs=[]))
        self.assertIn(len(calls), range(3, 11))
        self.assertTrue(0 < self.clock.now - began <= 10, self.clock.now - began)
        self.assertEqual((out / "state.json").read_bytes(), before)
        self.setUp()
        calls = self.refuse_replaces(range(6, 10 ** 6))
        report = self.run_sets()
        self.assertIn("state.json", report["error"])
        self.assertIn("state.json", report["settle_error"])
        self.assertEqual((report["ok"], self.running, self.seeds_started()), (False, False, [1]))

    def test_another_kind_s_stim_report_is_passed_over_and_an_aborted_one_is_not(self):
        """M6; since 2026-12-24 (PM) no older report stands in for one that aborted, and no set starts over it."""
        self.stim("20261222_090000", "complete")
        self.stim("20261222_110000", "other-kind", kind="dojo-tott-stim")
        report = self.run_sets()
        [j] = self.judged
        self.assertEqual(j["stimuli"]["wipe"], ["wipe from complete"])
        self.assertEqual(report["stimuli_report"], "20261222_090000-brc-stim-complete")
        self.stim("20261222_100000", "aborted", error="worldserver exited")
        with self.assertRaisesRegex(LayoutError, "20261222_100000-brc-stim-aborted: ended with error.*have run again"):
            self.run_sets()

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

    def test_no_older_report_stands_in_for_one_that_did_not_finish_cleanly(self):
        """N3: stim.passed's error keys each mark a report that did not finish cleanly. PM, 2026-12-24: the stimuli run
        again then."""
        for key, why in dict(verdict_error="KeyError: G8", logs_error="OSError: Server.log",
                             shutdown_error="WorldError: did not exit").items():
            with self.subTest(key=key):
                self.setUp()
                out = Path(self.run_sets()["out"])
                self.stim("20261222_090000", "complete")
                self.stim("20261222_100000", "unclean", **{key: why})
                report = sets.rejudge(self.layout, self.table, out)
                self.assertNotIn("wipe", self.judged[-1]["stimuli"])
                self.assertRegex(report["stimuli_report"], f"^none found: .*-unclean: ended with {key}")
                self.stim("20261222_110000", "since")
                self.assertEqual(sets.rejudge(self.layout, self.table, out)["stimuli_report"],
                                 "20261222_110000-brc-stim-since")

    def test_a_stim_report_whose_own_gates_failed_is_still_the_newest_of_its_build(self):
        """N3: a failed verdict is an observation. Reaching past it for an older report would loosen G8, G9 and G11.
        By `--judge`, since no set starts over it (PM, 2026-12-24)."""
        out = Path(self.run_sets()["out"])
        self.stim("20261222_090000", "older")
        self.stim("20261222_100000", "failed", ok=False, gates=self.read_gates(G8="fail"))
        self.starts_nothing("-brc-stim-failed: G8 .its own judge: d.; only a new build")
        report = sets.rejudge(self.layout, self.table, out)
        self.assertEqual(self.judged[-1]["stimuli"]["wipe"], ["wipe from failed"])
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
        report = self.run_through()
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

    # The set's mode (2026-12-24 brief, part 2): `read` runs everything; `proof` starts no run once the set's clear bar
    # is out of reach.

    EARLY = ("no data", "stopped early")

    @staticmethod
    def runner_specs(table):
        """A table's sets for the tests of the runner. They name the seeds they lose, so BRC's and ToT's run on FULL,
        whatever seeds their round's sets moved to."""
        if table.xp_lines is None:
            return table.specs
        assert [(s.name, s.level, s.ilvl, s.total) for s in table.specs] == [(s.name, s.level, s.ilvl, s.total)
                                                                             for s in FULL]
        return FULL

    def gated(self, key="brc"):
        """The runner over a dungeon's registered sets, under a judge that passes every one of its gates: what reads
        otherwise in the report is the runner's doing."""
        shipped = sets.TABLES[key]
        if key == "tjs":
            self.tjs()
        if shipped.s5_runs:
            self.stonecore()

        def judge(a, b, *rest):
            self.judged.append(dict(a=a, b=b))
            return [gates.Gate(name, "pass", "judged") for name in ORDERS[key]]
        self.table = dataclasses.replace(self.table, key=key, label=shipped.label, specs=self.runner_specs(shipped),
                                         judge=judge, clears=shipped.clears, runless=shipped.runless)
        return self.table

    @staticmethod
    def verdicts(report):
        return {g["name"]: (g["verdict"], g["detail"]) for g in report["gates"]}

    def assert_gates(self, report, **said):
        """The report's gates: as `said` for those named, the judge's pass for every other."""
        self.assertEqual(self.verdicts(report), {name: said.get(name, ("pass", "judged"))
                                                 for name in ORDERS[self.table.key]})

    def early(self, *names):
        return dict.fromkeys(names, self.EARLY)

    A_GATES = ("G4", "G5", "G6", "G7", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C9")  # BRC's over set A's runs

    def test_the_mode_is_read_unless_named_and_the_state_and_the_report_keep_it(self):
        for mode, kept in ((None, "read"), ("read", "read"), ("proof", "proof")):
            with self.subTest(mode=mode):
                self.setUp()
                self.gated()
                self.live = [None, "owner online"]
                report = self.run_sets(mode=mode)
                self.assertEqual((report.get("mode"), self.state_of(report).get("mode")), (kept, kept))
                out = Path(report["out"])
                report = self.run_sets(resume=out)
                self.assertTrue(report["ok"], report)
                self.assertEqual(report.get("mode"), kept)
                self.assertEqual(sets.rejudge(self.layout, self.table, out).get("mode"), kept)
                on_disk = json.loads((out / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(on_disk.get("mode"), kept)

    def test_in_read_mode_every_seed_runs_whatever_is_lost(self):
        for mode in (None, "read"):
            with self.subTest(mode=mode):
                self.setUp()
                self.gated()
                self.dc.lose = set(range(1, 17))
                report = self.run_sets(mode=mode)
                self.assertEqual(self.seeds_started(), list(range(1, 17)))
                self.assert_gates(report)

    def test_proof_starts_no_run_once_set_a_s_bar_is_out_of_reach(self):
        """9 of 10 are needed: the second lost run ends set A, and neither set B nor S5 starts. The gates over runs that
        did not happen are no data though this judge passes them; the boot's and the stimuli's keep their verdicts."""
        self.gated()
        self.dc.lose = {2, 4}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 2, 3, 4])
        self.assertFalse(report["ok"])
        self.assertNotIn("error", report)
        self.assertEqual((report["left"], report["paused"]), ({}, None))
        self.assert_gates(report, G2=("fail", "stopped: 2 clears in 4 runs, 9 needed"),
                          **self.early("G3", "G10", *self.A_GATES))
        self.assertFalse(self.running)
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["gates"], report["gates"])

    def test_proof_goes_on_while_the_bar_can_still_be_met(self):
        """One run lost of set A's ten and two of set B's five leave 9 and 3: every seed runs, as it does lost early
        or late."""
        for lose in ((1, 11, 12), (10, 14, 15), (5, 12, 14, 16)):
            with self.subTest(lose=lose):
                self.setUp()
                self.gated()
                self.dc.lose = set(lose)
                report = self.run_sets(mode="proof")
                self.assertEqual(self.seeds_started(), list(range(1, 17)))
                self.assertTrue(report["ok"], report)
                self.assert_gates(report)

    def test_proof_s_stop_in_set_b_keeps_s5_from_starting_and_set_a_s_verdicts(self):
        """3 of 5 are needed: the third lost run ends set B. Set A's ten runs happened, so its gates stand."""
        self.gated()
        self.dc.lose = {7, 11, 12, 14}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), list(range(1, 15)))
        self.assertFalse(report["ok"])
        self.assert_gates(report, G3=("fail", "stopped: 1 clears in 4 runs, 3 needed"), G10=self.EARLY)

    def test_an_unread_run_is_no_clear_and_never_stops_a_set(self):
        """A reading of None is counted neither as a clear nor as lost: ten unread runs stop nothing, one lost beside
        them stops nothing, and the second lost one does."""
        for lose, unread, ran in (((), range(1, 16), 16), ((3,), (1, 2, 4, 5, 6, 7, 8, 9, 10), 16),
                                  ((11, 12), (13, 14, 15), 16), ((3, 6), (1, 2, 4), 6)):
            with self.subTest(lose=lose, unread=tuple(unread)):
                self.setUp()
                self.gated()
                self.dc.lose, self.dc.unread = set(lose), set(unread)
                report = self.run_sets(mode="proof")
                self.assertEqual(self.seeds_started(), list(range(1, ran + 1)))
                if ran == 6:
                    self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 1 clears in 6 runs, 9 needed"))
                else:
                    self.assert_gates(report)

    def test_a_crashed_run_and_one_stopped_at_the_cap_are_lost_and_a_setup_fault_is_not(self):
        self.gated()
        self.dc.refuse = {1: 1}
        self.dc.crash, self.dc.hang = {2}, {4}
        report = self.run_through(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 1, 2, 3, 4])
        self.assertEqual((report["faults"], report["crashed"], report["manual"]), (1, 1, 1))
        self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 2 clears in 4 runs, 9 needed"))

    def test_a_world_that_dies_under_the_losing_run_is_not_booted_again(self):
        self.gated()
        self.dc.lose, self.dc.crash = {1}, {2}
        report = self.run_through(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 2])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 0 clears in 2 runs, 9 needed"))

    def test_a_bar_lost_on_a_set_s_last_run_still_keeps_the_later_sets_from_starting(self):
        """The set's own runs all happened, so its other gates stand; only what did not run is no data."""
        self.gated()
        self.dc.lose = {1, 10}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), list(range(1, 11)))
        self.assertFalse(report["ok"])
        self.assert_gates(report, G2=("fail", "stopped: 8 clears in 10 runs, 9 needed"), **self.early("G3", "G10"))
        self.setUp()
        self.gated()
        self.dc.lose = {11, 13, 15}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), list(range(1, 16)))
        self.assert_gates(report, G3=("fail", "stopped: 2 clears in 5 runs, 3 needed"), G10=self.EARLY)

    def test_the_jade_serpent_s_set_a_stops_by_its_listed_seeds(self):
        """No S5: G10 reads set A's own lines, and its C8 set A's runs where BRC's C8 is a stimulus."""
        self.gated("tjs")
        self.dc.lose = {19, 22}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 2, 3, 19, 22])
        self.assert_gates(report, G2=("fail", "stopped: 3 clears in 5 runs, 9 needed"), **self.early(
            "G3", "G4", "G5", "G6", "G7", "G10", "G12", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8"))

    def written(self, mode, **faults):
        """The bytes of the report a whole run under BRC's own judge writes, its folder's name aside."""
        self.setUp()
        table = sets.TABLES[faults.pop("key", "brc")]
        if table.key == "tjs":
            self.tjs()
        self.table = dataclasses.replace(self.table, key=table.key, label=table.label, specs=self.runner_specs(table),
                                         judge=table.judge, clears=table.clears, runless=table.runless)
        only = faults.pop("first", None)
        for name, seeds in faults.items():
            setattr(self.dc, name, set(seeds))
        with patch.object(sets.uuid, "uuid4", return_value=SimpleNamespace(hex="0" * 32)):
            report = self.run_through(mode=mode, only=only)
        if only:
            report = self.run_sets(resume=Path(report["out"]))
        self.assertEqual(len(self.starts()), sum(spec.total for spec in table.specs))
        self.assertEqual(report["left"], {})
        text = (Path(report["out"]) / "report.json").read_bytes()
        return text.replace(json.dumps(str(self.root)).strip('"').encode(), b"ROOT")

    def test_a_set_that_was_not_stopped_gives_the_same_report_in_both_modes_but_for_the_mode_s_line(self):
        """Nothing held back, nothing changed: a lost run the bar can take, unread runs, a crash, and a bar lost on the
        last run of all, with nothing left to stop (the Jade Serpent's set B; BRC's when S5 ran first)."""
        for faults in ({}, dict(lose=(2, 11, 15)), dict(unread=(1, 4, 12), lose=(3,)), dict(crash=(6,), hang=(12,)),
                       dict(key="tjs", lose=(12, 13, 15)), dict(first=("S5",), lose=(11, 14, 15))):
            with self.subTest(**faults):
                read, proof = (self.written(mode, **faults).splitlines(keepends=True) for mode in ("read", "proof"))
                self.assertEqual(len(read), len(proof))
                self.assertEqual([(a.strip(), b.strip()) for a, b in zip(read, proof) if a != b],
                                 [(b'"mode": "read",', b'"mode": "proof",')])

    def test_a_resume_never_changes_the_mode(self):
        """Nor does a state from before the modes, which began as every run then did, become a proof."""
        for began, other in (("read", "proof"), ("proof", "read"), (None, "proof")):
            with self.subTest(began=began):
                self.setUp()
                self.gated()
                self.dc.lose = {1}
                self.live = [None, "owner online"]
                out = Path(self.run_sets(mode=began)["out"])
                state = self.as_before(out) if began is None else (out / "state.json").read_bytes()
                self.live = ["owner online"]
                with self.assertRaisesRegex(LayoutError, f"began in {began or 'read'} mode"):
                    sets.run(self.layout, self.table, resume=out, mode=other, log=lambda _: None)
                self.assertEqual((out / "state.json").read_bytes(), state)
                self.live = []
                self.dc.lose = {1, 2}
                report = self.run_sets(resume=out, mode=began)
                self.assertEqual(report["mode"], began or "read")
                self.assertEqual(self.seeds_started(), [1, 2] if began == "proof" else list(range(1, 17)))

    def test_a_stopped_run_starts_nothing_more_on_resume_and_is_judged_the_same_again(self):
        self.gated()
        self.dc.lose = {2, 4}
        report = self.run_sets(mode="proof")
        out = Path(report["out"])
        self.calls.clear()
        again = self.run_sets(resume=out)
        self.assertEqual(self.seeds_started(), [1, 2, 3, 4])
        self.assertEqual([c for c in self.calls if c[0] == "start"], [])
        self.assertEqual((again["gates"], again["ok"], again["left"]), (report["gates"], False, {}))
        for only in (("A",), ("B",), ("S5",)):
            with self.subTest(only=only):
                self.assertEqual(self.run_sets(resume=out, only=only)["gates"], report["gates"])
        self.assertEqual(self.seeds_started(), [1, 2, 3, 4])
        judged = sets.rejudge(self.layout, self.table, out)
        self.assertEqual((judged["gates"], judged["ok"], judged["left"]), (report["gates"], False, {}))

    def test_a_runner_that_died_before_it_kept_its_stop_stops_on_resume_with_no_boot(self):
        self.gated()
        self.dc.lose = {2, 4}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 2, 3, 4])
        out = Path(report["out"])
        state = self.state_of(report)
        for key in ("stopped_early", "judged_with"):
            state.pop(key, None)
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, "not finished"):
            sets.rejudge(self.layout, self.table, out)
        self.calls.clear()
        self.assertEqual(self.run_sets(resume=out)["gates"], report["gates"])
        self.assertEqual([c for c in self.calls if c[0] == "start"], [])
        self.assertEqual(self.seeds_started(), [1, 2, 3, 4])

    def test_the_owner_online_after_the_losing_run_is_no_pause(self):
        self.gated()
        self.dc.lose = {1, 2}
        self.live = [None, None, "owner online"]
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 2])
        self.assertIsNone(report["paused"])
        self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 0 clears in 2 runs, 9 needed"))

    def test_a_set_stopped_first_leaves_an_earlier_one_to_run_and_one_already_run_keeps_its_gate(self):
        """--only can run the sets out of order: a stop holds back its own set and the later ones, and a gate whose
        runs all happened keeps its verdict."""
        self.gated()
        self.dc.lose = {11, 12, 13}
        report = self.run_sets(mode="proof", only=("B",))
        self.assertEqual((self.seeds_started(), report["left"]), ([11, 12, 13], {"A": 10}))
        self.assertNotIn("gates", report)
        report = self.run_sets(resume=Path(report["out"]))
        self.assertEqual(self.seeds_started(), [11, 12, 13, *range(1, 11)])
        self.assertFalse(report["ok"])
        self.assert_gates(report, G3=("fail", "stopped: 0 clears in 3 runs, 3 needed"), G10=self.EARLY)
        self.setUp()
        self.gated()
        self.dc.lose = {1, 2}
        out = Path(self.run_sets(mode="proof", only=("S5",))["out"])
        report = self.run_sets(resume=out)
        self.assertEqual(self.seeds_started(), [16, 1, 2])
        self.assert_gates(report, G2=("fail", "stopped: 0 clears in 2 runs, 9 needed"),
                          **self.early("G3", *self.A_GATES))

    def test_a_run_that_was_not_the_registered_one_is_never_counted_as_lost(self):
        self.gated("tjs")
        self.dc.lose, self.dc.comps = {1, 2}, {2: A24_REPLACED[4]}
        report = self.run_sets(mode="proof")
        self.assertIn("healer", report["error"])
        self.assertEqual(report["left"], {"A": 9, "B": 5})
        self.dc.lose, self.dc.comps = set(), {}
        report = self.run_sets(resume=Path(report["out"]))
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.seeds_started(), [1, 2, *TJS_SEEDS[1:], 11, 12, 13, 14, 15])

    def test_the_stop_reads_the_lines_of_the_world_that_still_runs(self):
        """ToT's and the Jade Serpent's clears are read from the run's lines, which are only in the running world's
        Server.log until its session ends."""
        def cleared(run):
            seeds = [int(line.split("seed=")[1]) for line in run.lines if "seed=" in line]
            return seeds[0] not in (2, 4) if len(seeds) == 1 else None
        self.gated()
        self.table = dataclasses.replace(self.table, cleared=cleared)
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 2, 3, 4])
        self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 2 clears in 4 runs, 9 needed"))

    def test_a_stopped_run_is_never_ok_whatever_its_judge_names(self):
        self.gated()
        self.table = dataclasses.replace(self.table, judge=lambda *args: [gates.Gate("G1", "pass", "x")])
        self.dc.lose = {1, 2}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 2])
        self.assertFalse(report["ok"])
        self.assertFalse(sets.rejudge(self.layout, self.table, Path(report["out"]))["ok"])

    def test_a_mode_the_run_cannot_hold_is_refused_before_any_change(self):
        """A --seeds run gives no verdict, so it is no proof; a table that names no bars has nothing to stop by."""
        self.gated()
        for table, kw in ((self.table, dict(mode="prove")), (self.table, dict(mode="proof", seeds={"A": 3})),
                          (dataclasses.replace(self.table, clears=()), dict(mode="proof"))):
            with self.subTest(**kw), self.assertRaisesRegex(LayoutError, "mode"):
                self.live = ["owner online"]  # a version that takes it starts nothing
                sets.run(self.layout, table, log=lambda _: None, **kw)
        self.assertEqual(self.calls, [])
        self.assertEqual(list((self.root / "data/runs").iterdir()), [])

    def test_every_table_s_bars_are_its_judge_s_and_its_runs_too(self):
        for key, module, runs, clears in (("brc", brc, (brc.SET_82, brc.SET_80), (brc.CLEARS_82, brc.CLEARS_80)),
                                          ("tott", tott, (tott.SET_82, tott.SET_80), (tott.CLEARS_82, tott.CLEARS_80)),
                                          ("tjs", tjs, (tjs.SET_86, tjs.SET_85), (tjs.CLEARS_86, tjs.CLEARS_85)),
                                          ("sc", stonecore, (stonecore.SET_84, stonecore.SET_82),
                                           (stonecore.CLEARS_84, stonecore.CLEARS_82)),
                                          ("vp", vortex_pinnacle, (vortex_pinnacle.SET_84, vortex_pinnacle.SET_82),
                                           (vortex_pinnacle.CLEARS_84, vortex_pinnacle.CLEARS_82))):
            with self.subTest(table=key):
                self.assertIn(key, sets.TABLES)
                self.assertEqual(sets.TABLES[key].clears, clears)
                self.assertEqual(clears, (9, 3))
                self.assertEqual(tuple(spec.total for spec in sets.TABLES[key].specs[:2]), runs)

    def test_the_gates_that_need_no_run_are_the_ones_the_judge_does_not_ask_runs_of(self):
        """Each judge, given empty sets, names the gates that miss runs; stopped at set A's second run, those (and S5's
        G10) are no data for the stop, and every other gate is the judge's own word."""
        for key, table in sets.TABLES.items():
            with self.subTest(table=key):
                self.setUp()
                self.gated(key)
                self.table = dataclasses.replace(self.table, judge=table.judge)
                s5, items = ([[]], [frozenset()]) if table.s5_runs else ([], [])
                bare = {g.name: g for g in table.judge([], [], *s5, {}, (), gates.LoadIds(*[frozenset()] * 4), *items)}
                needs = {name for name, g in bare.items()
                         if "0 runs; the bar needs" in g.detail or g.verdict == "report"}
                self.assertTrue({"G2", "G3", "G4", "C1"} <= needs)
                self.dc.lose = set(self.table.specs[0].seeds()[:2])
                report = self.run_sets(mode="proof")
                said = self.verdicts(report)
                early = needs - {"G2"} | ({"G10"} if len(table.specs) == 3 else set())
                self.assertEqual({name for name, v in said.items() if v == self.EARLY}, early)
                self.assertEqual(said["G2"], ("fail", "stopped: 0 clears in 2 runs, 9 needed"))
                for name in set(bare) - early - {"G1", "G2"}:
                    self.assertEqual(said[name], (bare[name].verdict, bare[name].detail))

    # The machine's guard (PM, 2026-12-24; review V1 to V6 of #776): an attempt it held is void whatever its result, is
    # listed, and its seed runs again

    def note(self, folder, *tries, reason="wow", unreadable=False):
        """world_guard.py's guard-void.json with one hold more, as its mark_void writes it before it suspends anything:
        a try's fields are its in_flight's."""
        path = Path(folder) / "guard-void.json"
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(
            rule="An attempt in flight while the guard held its world is void whatever its result; its seed runs "
                 "again.", void=[], unreadable=[])
        doc["void"].append(dict(hold=1766577600.0 + len(doc["void"]), instance="claude-brc", reason=reason,
                                at=f"2026-12-24 12:{len(doc['void']):02}:00", tries=list(tries)))
        if unreadable or any(tried["plan"] is None for tried in tries):
            doc["unreadable"] = [path.parent.name]
        path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")

    def note_stim(self, name, **hold):
        """A hold during a stimulus run: one attempt, named by its folder."""
        folder = self.root / "data/runs" / name
        self.note(folder, dict(plan=name, set=None, seed=None, state="stimuli"), **hold)
        self.date(folder / "guard-void.json")

    def set_folders(self):
        return sorted((self.root / "data/runs").glob(f"*-{self.table.key}-sets-*/state.json"))

    def hold(self, *plans, write=None, **hold):
        """The guard holds the world once while each of `plans` is in flight: at its first status poll, or at its first
        one as a launched run for a plan named with a `+`. It reads the tries from state.json, each with its plan."""
        waiting = set(plans)

        def poll():
            for path in self.set_folders() if waiting else ():
                state = json.loads(path.read_text(encoding="utf-8"))
                tries = [dict(plan=r["plan"], set=r["set"], seed=r["seed"], state="launched")
                         for r in state["runs"] if r.get("pending")]
                if cut := state["inflight"]:
                    tries.append(dict(plan=cut["plan"], set=cut["set"], seed=cut["seed"], state="plan started"))
                due = {t["plan"] + ("+" if t["state"] == "launched" else "") for t in tries} & waiting
                if due:
                    waiting.difference_update(due)
                    (write or self.note)(path.parent, *tries, **hold)
            self.dc.tick()
        self.clock.on_sleep = poll

    def own_judge(self, key="brc"):
        """The runner over a dungeon's registered sets under its own judge and its own rule for a clear."""
        self.gated(key)
        self.table = dataclasses.replace(self.table, judge=sets.TABLES[key].judge, cleared=sets.TABLES[key].cleared)

    def listed(self, *plans, reason="wow"):
        """What `attempts` lists of a folder's voids: each (plan, set, seed)."""
        return [dict(plan=plan, set=name, seed=seed, void=reason) for plan, name, seed in plans]

    @staticmethod
    def named(report):
        """A report's voids, each by what `listed` has of it."""
        return [{key: void[key] for key in ("plan", "set", "seed", "void")} for void in report.get("voids", [])]

    def void_fields(self, report):
        """The two fields a release step asks each report of a set run for, as report.json has them."""
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        fields = tuple(on_disk.get(key, "missing") for key in ("voids", "void_error"))
        self.assertEqual(tuple(report.get(key, "missing") for key in ("voids", "void_error")), fields)
        return fields

    def test_every_report_of_a_set_run_has_both_void_fields_when_nothing_was_held(self):
        """Finished, judged again, paused, resumed, partial, stopped by proof or by an error: an empty list and null, so
        that a release step takes a missing field for a report from before them."""
        def paused():
            self.live = [None, "owner online"]
            return self.run_sets()

        def refused():
            self.pool = {c: 0 for c in sets.CLASSES}
            return self.run_sets()

        def stopped():
            self.gated()
            self.dc.lose = {1, 2}
            return self.run_sets(mode="proof")
        ways = dict(finished=(self.run_sets, "gates"), paused=(paused, "paused"), stopped=(stopped, "stopped_early"),
                    refused=(refused, "error"), partial=(lambda: self.run_sets(seeds={"A": 1}), "partial"))
        for way, (report_of, sign) in ways.items():
            with self.subTest(way=way):
                self.setUp()
                report = report_of()
                self.assertTrue(report[sign])
                self.assertEqual(self.void_fields(report), ([], None))
                if way == "paused":
                    report = self.run_sets(resume=Path(report["out"]))
                    self.assertEqual((report["ok"], self.void_fields(report)), (True, ([], None)))
                if not report["left"]:
                    again = sets.rejudge(self.layout, self.table, Path(report["out"]))
                    self.assertEqual(self.void_fields(again), ([], None))

    def test_a_guard_file_that_cannot_be_read_leaves_the_voids_known_before_in_the_report(self):
        self.hold("tp-2")
        report = self.run_sets()
        out, known = Path(report["out"]), report["voids"]
        (out / "guard-void.json").write_text("{", encoding="utf-8")
        for report in (sets.rejudge(self.layout, self.table, out), self.run_sets(resume=out)):
            voided, error = self.void_fields(report)
            self.assertEqual((voided, report["ok"]), (known, False))
            self.assertIn("guard-void.json: unreadable", str(error))

    def test_each_void_says_when_it_was_held_and_what_its_result_was(self):
        """The list is all that shows an attempt held until it passes. The result is the table's own reading, from the
        run's own lines; one it cannot read, or that makes it raise, is `unread` and costs no report."""
        dead = {2: ("starting", "why it failed")}
        for result, fate in (("clear", {}), ("lost", dict(lose={"tp-2"})), ("crashed", dict(crash={"tp-2"})),
                             ("manual", dict(hang={"tp-2"})), ("fault", dict(idle={2: 1})),
                             ("fault", dict(setup={2: [[]]})), ("lost", dict(setup={2: [[]]}, stages=dead)),
                             ("unread", dict(unread={2})), ("unread", None)):
            with self.subTest(result=result, fate=fate):
                self.setUp()

                def cleared(run, raises=fate is None):
                    if raises and run.record["planId"] == "tp-2":
                        raise ValueError("a malformed record")
                    return self.cleared(run) if run.lines else None
                self.table = dataclasses.replace(self.table, cleared=cleared)
                for mode, value in (fate or {}).items():
                    setattr(self.dc, mode, value)
                self.hold("tp-2")
                report = self.run_sets()
                self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
                for judged in (report, sets.rejudge(self.layout, self.table, Path(report["out"]))):
                    self.assertEqual(judged.get("voids"), [
                        dict(plan="tp-2", set="A", seed=2, void="wow", at="2026-12-24 12:00:00", state="plan started",
                             result=result)])

    def test_an_attempt_held_more_than_once_keeps_every_reason_and_time(self):
        """One of them may be named after the void was taken, of a run or of a fault."""
        ended = dict(plan="tp-2", set="A", seed=2, state="ended while nobody looked")
        for idle in ({}, {2: 1}):
            with self.subTest(idle=dict(idle)):
                self.setUp()
                self.dc.idle = idle
                self.hold("tp-2", write=lambda folder, *tries: [self.note(folder, *tries, reason=why)
                                                                for why in ("wow", "memory")])
                report = self.run_sets()
                self.assertEqual(self.named(report), self.listed(("tp-2", "A", 2), reason="wow; memory"))
                self.assertEqual(report["voids"][0].get("at"), "2026-12-24 12:00:00; 2026-12-24 12:01:00")
                self.note(report["out"], ended, reason="live")
                [void] = sets.rejudge(self.layout, self.table, Path(report["out"]))["voids"]
                self.assertEqual((void["void"], void.get("state")), ("wow; memory; live", "ended while nobody looked"))

    # What a judgment leaves in the run's folder (review C1 and I2)

    def test_judging_again_writes_the_state_only_when_it_changed(self):
        """The guard takes every run of this start of the world that has an open attempt; judging a finished one touches
        its state for nothing."""
        self.stim("20261222_100000", "x")
        self.hold("tp-2")
        out = Path(self.run_sets()["out"])
        path = out / "state.json"

        def written():
            before = path.read_bytes()
            os.utime(path, (1e9, 1e9))
            sets.rejudge(self.layout, self.table, out)
            return path.stat().st_mtime != 1e9, path.read_bytes() != before
        self.assertEqual(written(), (False, False))
        guard = (out / "guard-void.json").read_bytes()
        (out / "guard-void.json").write_text("{", encoding="utf-8")
        self.assertEqual(written(), (False, False))
        (out / "guard-void.json").write_bytes(guard)
        state = json.loads(path.read_text(encoding="utf-8"))
        del state["voids"][0]["void"]
        path.write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(written(), (True, True))
        self.assertEqual(self.state_of(dict(out=out))["voids"][0]["void"], "wow")

    def test_a_judgment_keeps_the_report_before_it_under_its_time(self):
        """A proof's fail, then a guard file that cannot be read: the fail is still in the folder. Two reports of one
        second stay two, a resume keeps the last one too, and another run's `attempts` has the folder once."""
        self.gated()
        self.dc.lose = {1, 2}
        first = self.run_sets(mode="proof")
        self.assertEqual(self.verdicts(first)["G2"][0], "fail")
        out = Path(first["out"])
        path, at, written = out / "report.json", time.mktime((2026, 12, 24, 12, 0, 0, 0, 0, -1)), []
        (out / "guard-void.json").write_text("{", encoding="utf-8")
        for judge_it in (lambda: sets.rejudge(self.layout, self.table, out),) * 2 + (
                lambda: self.run_sets(resume=out),):
            os.utime(path, (at, at))
            written.append(path.read_bytes())
            judge_it()
        self.assertEqual({p.name: p.read_bytes() for p in out.glob("report.*.json")}, dict(zip(
            [f"report.20261224_120000{n}.json" for n in ("", "-2", "-3")], written)))
        last = path.read_bytes()
        [said] = [a for a in self.run_sets()["attempts"] if a["folder"] == out.name]
        self.assertEqual(said["gates"], {g["name"]: g["verdict"] for g in json.loads(last)["gates"]})
        self.assertEqual(path.read_bytes(), last)

    def test_a_judgment_whose_older_report_cannot_be_put_aside_leaves_it(self):
        """Another process may have it open for a moment; one that keeps it loses nothing either."""
        for refused in (sets.SAVE_TRIES, 2):
            self.setUp()
            out = Path(self.run_sets()["out"])
            path, refusals = out / "report.json", [PermissionError(13, "Access is denied")] * refused
            before = path.read_bytes()

            def held(does):
                def act(source, target):
                    if path in (source, target) and refusals:
                        raise refusals.pop()
                    does(source, target)
                return act
            with self.subTest(refused=refused), patch.multiple(
                    sets.os, rename=held(os.rename), replace=held(os.replace)):
                if refused == 2:
                    sets.rejudge(self.layout, self.table, out)
                    self.assertEqual([p.read_bytes() for p in out.glob("report.*.json")], [before])
                    continue
                with self.assertRaises(PermissionError):
                    sets.rejudge(self.layout, self.table, out)
                self.assertEqual(path.read_bytes(), before)
                self.assertLessEqual({p.read_bytes() for p in out.glob("report.*.json")}, {before})
            self.assertTrue(sets.rejudge(self.layout, self.table, out)["ok"])

    # V1: no verdict, count or stop reads a voided run

    def test_a_voided_clear_gives_no_pass_and_its_seed_s_rerun_is_what_counts(self):
        """Seed 3's held run cleared and its rerun is lost, as seed 10 is: 8 of 10, which is no pass."""
        self.own_judge()
        self.hold("tp-3")
        self.dc.lose = {"tp-4", "tp-11"}
        report = self.run_sets()
        self.assertEqual(self.verdicts(report)["G2"][0], "fail", self.verdicts(report)["G2"])
        self.assertEqual(self.seeds_started(), [1, 2, 3, 3, *range(4, 17)])
        self.assertFalse(report["ok"])

    def test_a_voided_loss_crash_or_manual_stop_counts_against_nothing(self):
        for fate, plans in (("lose", ("tp-2", "tp-4")), ("crash", ("tp-2", "tp-4")), ("hang", ("tp-2", "tp-4")),
                            ("hang", ("tp-2+", "tp-4+"))):
            with self.subTest(fate=fate, plans=plans):
                self.setUp()
                self.own_judge()
                self.hold(*plans)
                setattr(self.dc, fate, {"tp-2", "tp-4"})
                report = self.run_sets()
                self.assertEqual(self.verdicts(report)["G2"][0], "pass", self.verdicts(report)["G2"])
                self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 3, *range(4, 17)])
                self.assertEqual((report["crashed"], report["manual"], report["faults"]), (0, 0, 0))
                self.assertEqual(self.named(report), self.listed(("tp-2", "A", 2), ("tp-4", "A", 3)))

    def test_a_voided_s5_clear_gives_no_xp(self):
        self.hold("tp-6")
        self.dc.lose = {"tp-7"}
        report = self.run_sets()
        self.assertEqual((report["xp"], self.judged[0]["stimuli"]["xp"]), ("S5's run was not a clear", []))
        self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16, 16])

    def test_a_voided_run_s_lines_are_never_another_run_s(self):
        """An instance id seen twice in one session, once by a void run: its span may be either's."""
        folder = self.root / "data/runs/x/s1"
        folder.mkdir(parents=True)
        (folder / "Server.log").write_text("dojo_brc_pool instance=7 pool=900\ndojo_brc_mech instance=7\n",
                                           encoding="utf-8")

        def attempt(seed, **more):
            return dict(set="A", seed=seed, session="s1", plan=f"tp-{seed}", manual=False, crashed=False,
                        record=dict(instanceId=7, compSeed=seed), **more)
        for void, lines in (([], 2), ([attempt(2, void="wow")], 0)):
            state = dict(sessions=[dict(name="s1")], runs=[attempt(1)], voids=void)
            [run] = sets.assemble(folder.parent, state, self.table)[0]["A"]
            self.assertEqual((run.record["compSeed"], len(run.lines)), (1, lines))

    def test_proof_counts_a_voided_run_neither_as_lost_nor_as_a_clear(self):
        self.gated()
        self.hold("tp-2", "tp-4")
        self.dc.lose = {"tp-2", "tp-4"}
        report = self.run_sets(mode="proof")
        self.assertNotIn("stopped_early", report)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 3, *range(4, 17)])
        self.assertTrue(report["ok"], report)
        self.setUp()
        self.gated()
        self.hold("tp-1")
        self.dc.lose = {"tp-2", "tp-3"}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.seeds_started(), [1, 1, 2])
        self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 0 clears in 2 runs, 9 needed"))

    def test_a_stop_decided_on_a_run_since_known_void_is_decided_again(self):
        """A proof stopped by a runner that did not read the guard's file: its losing run was held. The seeds left run
        again; with the bar out of reach all the same, the stop stands on the runs that count."""
        for lost, starts in (((2, 4), [1, 2, 3, 4, 2, *range(5, 17)]), ((2, 3, 4), None)):
            with self.subTest(lost=lost):
                self.setUp()
                self.gated()
                self.dc.lose = set(lost)
                with patch.object(self, "table", dataclasses.replace(self.table, clears=(11 - len(lost), 3))):
                    out = Path(self.run_sets(mode="proof")["out"])
                self.assertEqual(self.seeds_started(), [1, 2, 3, 4])
                self.dc.lose = set()
                self.note(out, dict(plan="tp-2", set="A", seed=2, state="launched"))
                if starts:
                    with self.assertRaisesRegex(LayoutError, "not finished"):
                        sets.rejudge(self.layout, self.table, out)
                    report = self.run_sets(resume=out)
                    self.assertTrue(report["ok"], report)
                    self.assertEqual(self.seeds_started(), starts)
                    continue
                for report in (sets.rejudge(self.layout, self.table, out), self.run_sets(resume=out)):
                    self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 1 clears in 3 runs, 9 needed"))
                    self.assertEqual(len(self.starts()), 4)

    # V2: a voided stimulus run. No older one stands in for it, and no set starts until the stimuli have run again
    # (brc-dojo-gate.md, "Void runs"; PM, 2026-12-24)

    HELD = "20261222_100000-brc-stim-held"

    def held_stim(self, left="whole", reason="wow", **extra):
        """A stimulus run the guard held, after a sound one of 09:00, and what it left: a whole report, one with its
        error, one cut short, or none."""
        self.stim("20261222_090000", "sound", **extra)
        self.stim("20261222_100000", "held", **dict(extra, error="RA timed out") if left == "aborted" else extra)
        report = self.root / "data/runs" / self.HELD / "report.json"
        if left == "cut short":
            report.write_text(report.read_text(encoding="utf-8")[:40], encoding="utf-8")
            self.date(report)
        if left == "none":
            report.unlink()
        self.note_stim(self.HELD, reason=reason)

    def test_a_judgment_after_a_voided_stimulus_run_has_no_stimuli_and_names_it(self):
        """Whatever the held run left, and though one that did not finish came after it. The next sound one counts."""
        for left in ("whole", "aborted", "cut short", "none"):
            with self.subTest(left=left):
                self.setUp()
                self.table = dataclasses.replace(self.table, specs=sets.BRC.specs, judge=brc.judge)
                report = self.run_sets()
                self.held_stim(left, reason="wow+memory", stimuli=self.G8_LINES)
                self.stim("20261222_103000", "aborted", error="worldserver exited", stimuli=self.G8_LINES)
                again = sets.rejudge(self.layout, self.table, Path(report["out"]))
                self.assertEqual(self.verdicts(again)["G8"], ("no data", "no wipe stimulus; no restart stimulus"))
                self.assertFalse(again["ok"])
                self.assertRegex(again["stimuli_report"], rf"^none found: .*{self.HELD}.* void \(wow\+memory\)")
                self.assertNotIn("judged_with", self.state_of(report))
                self.assertEqual([(a["folder"][16:], a.get("voids")) for a in again["attempts"]],
                                 [("brc-stim-sound", None),
                                  ("brc-stim-held", self.listed((self.HELD, None, None), reason="wow+memory")),
                                  ("brc-stim-aborted", None)])
                self.stim("20261222_110000", "since", stimuli=self.G8_LINES)
                again = sets.rejudge(self.layout, self.table, Path(report["out"]))
                self.assertEqual(self.verdicts(again)["G8"][0], "pass")
                self.assertEqual(again["stimuli_report"], "20261222_110000-brc-stim-since")

    def test_a_voided_stimulus_run_before_a_sound_one_or_of_another_build_or_kind_changes_nothing(self):
        for stamp, extra in (("20261222_080000", {}), ("20261222_100000", dict(source="other")),
                             ("20261222_100000", dict(kind="dojo-tott-stim"))):
            with self.subTest(stamp=stamp, **extra):
                self.setUp()
                for at, name, more in sorted((("20261222_090000", "sound", {}), (stamp, "held", extra)),
                                             key=lambda run: run[0]):  # each written in its turn, as its name says
                    self.stim(at, name, **more)
                self.note_stim(f"{stamp}-brc-stim-held")
                report = self.run_sets()
                self.assertEqual(self.judged[0]["stimuli"]["wipe"], ["wipe from sound"])
                self.assertEqual((report["ok"], report["stimuli_report"]), (True, "20261222_090000-brc-stim-sound"))

    def test_no_set_starts_over_a_voided_stimulus_run(self):
        """Nor over one whose guard file leaves that open, and nor does a partial run. Refused before anything changes,
        until the stimuli have run again."""
        for left, content in (("whole", None), ("aborted", None), ("none", None), ("whole", "{")):
            with self.subTest(left=left, content=content):
                self.setUp()
                runs = self.root / "data/runs"
                self.held_stim(left)
                if content:
                    (runs / self.HELD / "guard-void.json").write_text(content, encoding="utf-8")
                before = sorted(runs.iterdir())
                for kw in ({}, dict(only=("A",)), dict(seeds={"A": 1})):
                    with self.subTest(**kw):
                        with self.assertRaisesRegex(LayoutError, f"{self.HELD}.*the Test sets start once the stimuli "
                                                                 "have run again"):
                            sets.run(self.layout, self.table, log=lambda _: None, **kw)
                        self.assertEqual((self.calls, sorted(runs.iterdir())), ([], before))
                self.stim("20261222_110000", "since")
                self.assertTrue(self.run_sets()["ok"])
                self.assertEqual(self.judged[-1]["stimuli"].get("wipe"), ["wipe from since"])

    def test_a_resume_over_a_voided_stimulus_run_keeps_what_was_run_and_starts_nothing(self):
        """The new stimulus run overwrites the realm's logs, so the dead runner's are kept first."""
        out = self.run_killed(lambda: "tp-3" in self.dc.plans)
        self.held_stim()
        report = self.run_sets(resume=out)
        self.assertEqual((self.calls, self.seeds_started()), ([("logs", "s1")], [1, 2, 3]))
        self.assertRegex(report["paused"] or "", f"{self.HELD}.*the Test sets start once the stimuli have run again")
        self.assertEqual((report["ok"], report["left"], self.judged), (False, {"B": 2, "S5": 1}, []))
        self.stim("20261222_110000", "since")
        report = self.run_sets(resume=out)
        self.assertEqual((report["ok"], self.seeds_started()), (True, [1, 2, 3, 11, 12, 16]))
        self.assertEqual([(len(r.lines), r.crashed) for r in self.judged[0]["a"]], [(3, False), (3, False), (0, True)])
        self.assertEqual(self.judged[0]["stimuli"].get("wipe"), ["wipe from since"])

    def test_a_resume_with_nothing_left_to_start_is_judged_without_the_stimuli(self):
        out = Path(self.run_sets()["out"])
        self.held_stim()
        report = self.run_sets(resume=out)
        self.assertEqual((len(self.starts()), report["paused"], report["left"]), (6, None, {}))
        self.assertNotIn("wipe", self.judged[-1]["stimuli"])
        self.assertRegex(report["stimuli_report"], f"^none found: .*{self.HELD}")

    def test_a_voided_stimulus_run_an_earlier_judgment_kept_is_given_up(self):
        """The one before it does not stand in either."""
        self.stim("20261222_090000", "sound")
        self.stim("20261222_100000", "held")
        report = self.run_sets()
        self.assertEqual(report["stimuli_report"], self.HELD)
        self.note_stim(self.HELD)
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertRegex(again["stimuli_report"], f"^none found: .*{self.HELD}")
        self.assertNotIn("wipe", self.judged[-1]["stimuli"])
        self.assertNotIn("judged_with", self.state_of(report))
        self.stim("20261222_110000", "since")
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertEqual(self.judged[-1]["stimuli"]["wipe"], ["wipe from since"])
        self.assertEqual(self.state_of(report)["judged_with"]["stimuli_report"], "20261222_110000-brc-stim-since")

    def test_a_sound_stimulus_run_an_earlier_judgment_kept_stays_the_run_s_over_a_newer_voided_one(self):
        """A run's evidence never moves with a newer stimulus run; one of its own seeds may still run again."""
        self.stim("20261222_090000", "sound")
        out = Path(self.run_sets()["out"])
        self.stim("20261222_100000", "held")
        self.note_stim(self.HELD)
        self.note(out, dict(plan="tp-5", set="B", seed=12, state="launched"))
        report = self.run_sets(resume=out)
        self.assertEqual((report["ok"], self.seeds_started()[6:]), (True, [12]))
        self.assertEqual(self.judged[-1]["stimuli"]["wipe"], ["wipe from sound"])

    def test_a_stimulus_run_whose_guard_file_cannot_be_read_is_not_used_and_no_older_one_stands_in(self):
        """Whether it was void is unknown: without stimuli the gates over them are no data. So it is when the guard says
        itself that a file before this one was damaged. Read again once the file is put right, and one an earlier
        judgment kept is then still the run's, over a newer one."""
        name = "20261222_100000-brc-stim-newest"
        path = self.root / "data/runs" / name / "guard-void.json"
        spoiled = {"cut short": lambda: path.write_text("{", encoding="utf-8"),
                   "damaged before": lambda: self.note_stim(name, unreadable=True)}
        for how, spoil in spoiled.items():
            for kept in (False, True):
                with self.subTest(how=how, kept=kept):
                    self.setUp()
                    path = self.root / "data/runs" / name / "guard-void.json"
                    if not kept:
                        report = self.run_sets()
                    self.stim("20261222_090000", "older")
                    self.stim("20261222_100000", "newest")
                    if kept:
                        report = self.run_sets()
                        self.stim("20261222_110000", "since")
                    spoil()
                    again = sets.rejudge(self.layout, self.table, Path(report["out"]))
                    self.assertNotIn("wipe", self.judged[-1]["stimuli"])
                    self.assertRegex(again["stimuli_report"], "^none found: .*brc-stim-newest.*guard-void.json")
                    [a] = [a for a in again["attempts"] if a["folder"] == name]
                    self.assertIn("guard-void.json", a.get("void_error", ""))
                    path.unlink()
                    again = sets.rejudge(self.layout, self.table, Path(report["out"]))
                    self.assertEqual(again["stimuli_report"], name)

    def test_stimulus_runs_whose_names_and_files_disagree_on_the_last_one_are_none(self):
        """The clock went back between them (review M3): the one named last was written first, so it does not stand in
        for the other, held or not, and no set starts. One of another build changes nothing."""
        first, second = "20261222_103000-brc-stim-first", "20261222_100000-brc-stim-second"
        for way in ("sound", "held", "killed", "other build"):
            with self.subTest(way=way):
                self.setUp()
                report = self.run_sets()
                self.stim("20261222_103000", "first")
                self.stim("20261222_100000", "second", source="other" if way == "other build" else "abc")
                runs = self.root / "data/runs"
                if way in ("held", "killed"):
                    self.note_stim(second)
                if way == "killed":
                    (runs / second / "report.json").unlink()
                os.utime(runs / first / "report.json", (1e9, 1e9))
                os.utime(runs / second / ("guard-void.json" if way == "killed" else "report.json"), (1e9 + 9, 1e9 + 9))
                again = sets.rejudge(self.layout, self.table, Path(report["out"]))
                if way == "other build":
                    self.assertEqual(again["stimuli_report"], first)
                    continue
                self.assertRegex(again["stimuli_report"], f"^none found: .*{second}.*{first}")
                self.assertNotIn("wipe", self.judged[-1]["stimuli"])
                self.assertNotIn("judged_with", self.state_of(report))
                with self.assertRaisesRegex(LayoutError, f"{second}.*{first}.*start once the stimuli have run again"):
                    self.run_sets()
                self.stim("20261222_110000", "since")
                self.assertEqual(self.run_sets()["stimuli_report"], "20261222_110000-brc-stim-since")

    def test_the_other_set_folders_say_what_was_void_and_do_not_count_it(self):
        """So does a stimulus folder the guard's hold ended before its report. A folder whose runner never read the
        guard's file counts the same."""
        killed = self.root / "data/runs/20261222_080000-brc-stim-killed"
        killed.mkdir()
        self.note_stim(killed.name)
        self.stim("20261222_090000", "sound")
        self.hold("tp-2")
        first = Path(self.run_sets()["out"])
        second = Path(self.run_sets()["out"])
        self.note(second, dict(plan="tp-8", set="A", seed=1, state="launched"))
        report = self.run_sets()
        said = {a["folder"]: a for a in report["attempts"]}
        self.assertEqual(said[killed.name], dict(folder=killed.name, unread="no report.json",
                                                 voids=self.listed((killed.name, None, None))))
        self.assertEqual((said[first.name]["runs"], said[first.name].get("voids")),
                         ({"A": 3, "B": 2, "S5": 1}, self.listed(("tp-2", "A", 2))))
        self.assertEqual((said[second.name]["runs"], said[second.name].get("voids")),
                         ({"A": 2, "B": 2, "S5": 1}, self.listed(("tp-8", "A", 1))))

    # V3: a void names an attempt, never its seed

    def test_a_void_hits_the_attempt_it_names_and_the_seed_s_sound_rerun_counts(self):
        """Seeds 3 and 5 are lost and 9 of 10 are needed: the proof ends with seed 5, whether seed 3's held attempt
        launched a run or not."""
        for launched in (True, False):
            with self.subTest(launched=launched):
                self.setUp()
                self.gated()
                self.hold("tp-3")
                self.dc.lose = {"tp-4", 5, 7}
                if not launched:
                    self.dc.idle = {3: 1}
                report = self.run_sets(mode="proof")
                self.assertEqual(self.seeds_started(), [1, 2, 3, 3, 4, 5])
                self.assertEqual(self.verdicts(report)["G2"], ("fail", "stopped: 3 clears in 5 runs, 9 needed"))
                self.assertEqual(self.named(report), self.listed(("tp-3", "A", 3)))
                self.assertEqual(report["faults"], int(not launched))

    def test_a_void_may_name_an_attempt_that_has_its_result(self):
        """The runner polls every 30 s, so the guard still finds an attempt open that has ended, and one hold can name
        the attempt whose result was just kept beside the next. A clear is void all the same, and so is a loss."""
        for lose in ((), ("tp-2",)):
            with self.subTest(ended="not read yet", lose=lose):
                self.setUp()
                self.gated()
                self.dc.lose = {*lose, "tp-5"}
                noted = []

                def poll(noted=noted):
                    self.dc.tick()
                    if self.dc.plans.get("tp-2", {}).get("done") and not noted:
                        [path] = self.set_folders()
                        [run] = [r for r in json.loads(path.read_text(encoding="utf-8"))["runs"] if r.get("pending")]
                        noted.append(run)
                        self.note(path.parent, dict(plan=run["plan"], set="A", seed=2, state="launched"))
                self.clock.on_sleep = poll
                report = self.run_sets(mode="proof")
                self.assertEqual([r["plan"] for r in noted], ["tp-2"])
                self.assertEqual(self.seeds_started(), [1, 2, 2, *range(3, 17)])
                self.assertTrue(report["ok"], report)
                self.assertEqual(self.named(report), self.listed(("tp-2", "A", 2)))
        for lose in ((), ("tp-1", "tp-2")):
            with self.subTest(ended="kept", lose=lose):
                self.setUp()
                self.gated()
                self.dc.lose = set(lose)
                self.hold("tp-2", write=lambda folder, tried: self.note(
                    folder, dict(plan="tp-1", set="A", seed=1, state="launched"), tried))
                report = self.run_sets(mode="proof")
                self.assertEqual(self.seeds_started(), [1, 2, 1, 2, *range(3, 17)])
                self.assertTrue(report["ok"], report)
                self.assertEqual(self.named(report), self.listed(("tp-1", "A", 1), ("tp-2", "A", 2)))

    NOT_NOTED = "plan started, not in state.json"

    def test_a_plan_held_before_the_runner_noted_it_is_void_and_blocks_nothing(self):
        """The guard reads it in the world's log. Whether RA's answer still comes after the hold or not, its seed runs
        again. A plan of nobody's set is listed and changes nothing."""
        for answered in (False, True):
            with self.subTest(answered=answered):
                self.setUp()
                command = self.dc.command

                def held(text, command=command, answered=answered):
                    said = command(text)
                    if "Test plan started: tp-2 " in said:
                        [path] = self.set_folders()
                        self.note(path.parent, dict(plan="tp-2", set="A", seed=2, state=self.NOT_NOTED))
                        if not answered:
                            raise sets.RaError("RA timed out")
                    return said
                self.dc.command = held
                report = self.run_sets()
                if not answered:
                    self.assertIn("RA timed out", report["error"])
                    self.assertEqual((self.seeds_started(), report["left"]), ([1, 2], {"A": 2, "B": 2, "S5": 1}))
                    self.assertEqual(self.named(report), self.listed(("tp-2", "A", 2)))
                    report = self.run_sets(resume=Path(report["out"]))
                self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
                for judged in (report, sets.rejudge(self.layout, self.table, Path(report["out"]))):
                    self.assertTrue(judged["ok"], judged)
                    self.assertEqual(self.named(judged), self.listed(("tp-2", "A", 2)))
                    self.assertEqual(judged["faults"], int(not answered))
        self.note(report["out"], dict(plan="tp-99", set=None, seed=99, state=self.NOT_NOTED))
        again = sets.rejudge(self.layout, self.table, Path(report["out"]))
        self.assertTrue(again["ok"], again)
        self.assertEqual(self.named(again)[-1:], self.listed(("tp-99", None, 99)))

    # V4: the seed of a void runs again

    def test_a_voided_run_s_seed_runs_again_after_a_resume(self):
        """A long hold ends the runner; the held run may still have left its record, a clear or a loss."""
        for lose in ((), ("tp-2",)):
            with self.subTest(lose=lose):
                self.setUp()
                self.dc.lose = set(lose)
                out = self.run_killed(lambda: self.dc.plans.get("tp-2", {}).get("polls", 0) >= 1)
                self.note(out, dict(plan="tp-2", set="A", seed=2, state="launched"))
                self.dc.finish("tp-2")
                report = self.run_sets(resume=out)
                self.assertEqual(self.seeds_started(), [1, 2, 2, 3, 11, 12, 16])
                self.assertTrue(report["ok"], report)
                self.assertEqual({r.record["result"] for r in self.judged[0]["a"]}, {"success"})
                state = self.state_of(report)
                self.assertEqual([r["plan"] for r in state["runs"]], [f"tp-{n}" for n in (1, 3, 4, 5, 6, 7)])
                self.assertEqual(self.named(report), self.listed(("tp-2", "A", 2)))

    def test_a_finished_run_with_a_void_is_not_finished(self):
        """A run finished by a runner that did not read the guard's file: --judge refuses it and leaves its files as
        they were, and a resume runs the void's seed alone. Then it is judged without the void."""
        report = self.run_sets()
        out = Path(report["out"])
        self.note(out, dict(plan="tp-5", set="B", seed=12, state="launched"))
        before = {name: (out / name).read_bytes() for name in ("state.json", "report.json")}
        with self.assertRaisesRegex(LayoutError, r"not finished \(B 1 left.*void"):
            sets.rejudge(self.layout, self.table, out)
        self.assertEqual({name: (out / name).read_bytes() for name in before}, before)
        report = self.run_sets(resume=out)
        self.assertEqual(self.seeds_started()[6:], [12])
        for judged in (report, sets.rejudge(self.layout, self.table, out)):
            self.assertTrue(judged["ok"], judged)
            self.assertEqual(self.named(judged), self.listed(("tp-5", "B", 12)))
            self.assertEqual([r.record["planId"] for r in self.judged[-1]["b"]], ["tp-4", "tp-7"])

    def refused(self, out) -> str:
        """--judge's refusal, which leaves the run's files as they were."""
        files = {path: path.read_bytes() for path in (out / "state.json", out / "report.json") if path.exists()}
        with self.assertRaises(LayoutError) as said:
            sets.rejudge(self.layout, self.table, out)
        self.assertEqual({path: path.read_bytes() for path in files}, files)
        return str(said.exception)

    STALE = "The report.json on disk is out of date"

    def test_a_refused_judgment_says_that_an_older_report_is_out_of_date_and_names_its_voids(self):
        """The report on disk says ok, and the void came after it: whatever --judge refuses the run for, its message
        says so, until the report lists the void."""
        sql = self.root / "data/sql/test-dungeon.sql"
        report = self.run_sets()
        out = Path(report["out"])
        ok = (out / "report.json").read_bytes()
        sql.write_text(SQL + "-- another\n", encoding="utf-8")
        self.assertNotIn(self.STALE, self.refused(out))
        self.note(out, dict(plan="tp-5", set="B", seed=12, state="launched"),
                  dict(plan="tp-6", set="S5", seed=16, state="launched"), reason="wow+memory")
        named = r".*tp-5 \(set B seed 12: wow\+memory\), tp-6 \(set S5 seed 16: wow\+memory\)"
        self.assertRegex(self.refused(out), "--sql-out files changed.*" + self.STALE + named)
        sql.write_text(SQL, encoding="utf-8")
        self.assertRegex(self.refused(out), r"not finished \(B 1, S5 1 left, 2 void.*--resume it.*" + self.STALE
                         + named)
        report = self.run_sets(resume=out)
        self.assertTrue(report["ok"], report)
        state = self.state_of(report)
        del state["sessions"][-1]["native_logs"]
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        said = self.refused(out)
        self.assertIn("has not kept its logs", said)
        self.assertNotIn(self.STALE, said)
        (out / "report.json").write_bytes(ok)  # its runner died before it wrote the new one
        self.assertRegex(self.refused(out), "has not kept its logs.*" + self.STALE + named)
        (out / "report.json").unlink()
        self.assertNotIn(self.STALE, self.refused(out))

    def test_a_refused_judgment_says_so_too_when_the_guard_s_file_leaves_open_what_was_held(self):
        out = Path(self.run_sets()["out"])
        sql = self.root / "data/sql/test-dungeon.sql"
        (out / "guard-void.json").write_text("{", encoding="utf-8")
        sql.write_text(SQL + "-- another\n", encoding="utf-8")
        self.assertRegex(self.refused(out), "--sql-out files changed.*" + self.STALE + ".*guard-void.json: unreadable")
        sql.write_text(SQL, encoding="utf-8")
        self.assertIn("guard-void.json", sets.rejudge(self.layout, self.table, out)["void_error"])
        sql.write_text(SQL + "-- another\n", encoding="utf-8")
        self.assertNotIn(self.STALE, self.refused(out))  # that report says it itself

    def test_a_refused_judgment_names_the_report_s_stimulus_run_when_that_is_void(self):
        self.stim("20261222_100000", "held")
        out = Path(self.run_sets()["out"])
        (self.root / "data/sql/test-dungeon.sql").write_text(SQL + "-- another\n", encoding="utf-8")
        self.assertNotIn(self.STALE, self.refused(out))
        self.note_stim(self.HELD, reason="wow+memory")
        held = self.STALE + rf".*{self.HELD}.* void \(wow\+memory\)"
        self.assertRegex(self.refused(out), held)
        self.note(out, dict(plan="tp-5", set="B", seed=12, state="launched"))
        said = self.refused(out)
        self.assertRegex(said, held)
        self.assertIn("tp-5 (set B seed 12: wow)", said)
        (self.root / "data/runs" / self.HELD / "guard-void.json").write_text("{", encoding="utf-8")
        self.assertRegex(self.refused(out), self.STALE + f".*{self.HELD}/guard-void.json: unreadable")

    def test_a_refused_judgment_of_a_paused_run_whose_report_lists_its_void_says_nothing_of_it(self):
        self.hold("tp-2")
        self.live = [None, None, None, "owner online"]
        report = self.run_sets()
        self.assertEqual((report["paused"], self.named(report)), ("owner online", self.listed(("tp-2", "A", 2))))
        said = self.refused(Path(report["out"]))
        self.assertIn("1 void in guard-void.json", said)
        self.assertNotIn(self.STALE, said)

    def test_a_finished_run_from_before_the_modes_with_a_void_is_not_finished_either(self):
        self.gated()
        out = Path(self.run_sets()["out"])
        self.as_before(out)
        self.note(out, dict(plan="tp-2", set="A", seed=2, state="launched"))
        with self.assertRaisesRegex(LayoutError, r"not finished \(A 1 left, 1 void"):
            sets.rejudge(self.layout, self.table, out)
        report = self.run_sets(resume=out)
        self.assertEqual((self.seeds_started()[16:], report["ok"]), ([2], True))

    def test_a_held_run_whose_result_is_not_read_yet_stays_its_runner_s(self):
        """--judge beside the runner of a held last run: refused as ever. The runner reads the result, then finds the
        void, and the seed runs again."""
        out = Path(self.run_sets()["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        state["runs"][-1].update(record=None, pending=True)
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.note(out, dict(plan="tp-6", set="S5", seed=16, state="launched"))
        with self.assertRaisesRegex(LayoutError, "a run's record is not read yet"):
            sets.rejudge(self.layout, self.table, out)
        report = self.run_sets(resume=out)
        self.assertEqual((self.seeds_started()[6:], report["ok"]), ([16], True))
        [void] = self.state_of(report)["voids"]
        self.assertEqual((void["record"]["planId"], "pending" in void), ("tp-6", False))

    def test_a_void_on_the_last_run_of_all_runs_its_seed_again(self):
        self.hold("tp-6", "tp-7+")
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2, 3, 11, 12, 16, 16, 16])
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(self.judged), 1)

    def test_a_partial_run_s_void_runs_again_too(self):
        self.hold("tp-1")
        report = self.run_sets(seeds={"A": 1, "B": 1})
        self.assertEqual(self.seeds_started(), [1, 1, 11])
        self.assertEqual(report["gates"], self.PARTIAL)

    # V4, V5 and V6: a voided setup

    def test_a_voided_setup_runs_again_and_is_listed_as_void_at_whatever_stage_it_failed(self):
        """In `grouping` it is a fault, as ever; in `starting` it would be a lost run. The force is cleared for both."""
        for stage, fault in (("grouping", True), ("starting", False)):
            with self.subTest(stage=stage):
                self.setUp()
                self.tjs()
                self.hold("tp-2", reason="memory")
                self.dc.setup, self.dc.stages = {2: [[]]}, {2: (stage, "why it failed")}
                report = self.run_sets()
                self.assertEqual(self.seeds_started(), [1, 2, 2, *TJS_SEEDS[2:], 11, 12, 13, 14, 15])
                self.assertTrue(report["ok"], report)
                self.assertEqual({r.record["result"] for r in self.judged[0]["a"]}, {"success"})
                [failed] = report["failed_setups"]
                self.assertEqual((failed["counted"], failed.get("void")), ("void", "memory"))
                self.assertEqual((failed["set"], failed["seed"], failed["setupStage"], failed["failReason"]),
                                 ("A", 2, stage, "why it failed"))
                self.assertEqual(self.named(report), self.listed(("tp-2", "A", 2), reason="memory"))
                self.assertEqual(report["faults"], int(fault))
                self.assertEqual(self.dc.sent.count(".dojo tjs force clear"), 1)

    def test_a_voided_fault_does_not_count_for_two_in_a_row(self):
        """Whatever ended the held attempt: a failed setup, no launch within 600 s (the clock runs on while the runner
        is suspended), an ended plan, a world gone. The faults that count still do, on both sides of a void."""
        for kind, twice in (("setup", [[], []]), ("idle", 2), ("refuse", 2), ("die", 2)):
            with self.subTest(kind=kind):
                self.setUp()
                self.hold("tp-3")
                setattr(self.dc, kind, {2: twice})
                report = self.run_through()  # a world gone before a launch that nobody held stops the sets by itself
                self.assertEqual(self.seeds_started(), [1, 2, 2, 2, 3, 11, 12, 16])
                self.assertTrue(report["ok"], report)
                self.assertEqual([f.get("void") for f in self.state_of(report)["faults"]], [None, "wow"])
        self.setUp()
        self.hold("tp-3")
        self.dc.refuse = {2: 3}
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2, 2, 2])
        self.assertIn("2 plans in a row", report["error"])
        self.setUp()  # another attempt's void found at the same time takes nothing from this one
        self.hold("tp-2", write=lambda folder, tried: self.note(
            folder, dict(plan="tp-1b", set="A", seed=1, state=self.NOT_NOTED)))
        self.dc.refuse = {2: 3}
        report = self.run_sets()
        self.assertEqual((self.seeds_started(), self.named(report)), ([1, 2, 2], self.listed(("tp-1b", "A", 1))))

    # Three voids of one seed

    def test_three_voids_of_one_seed_stop_the_sets_and_say_so(self):
        """For the PM: a --resume is their word for one try more. Runs and faults count alike."""
        self.hold("tp-2", "tp-3", "tp-4")
        self.dc.idle = {2: 1}
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2, 2, 2])
        self.assertIn("set A seed 2: 3 void attempts", report.get("error", ""))
        self.assertIn("set A seed 2: 3 void attempts", report["void_cap"])
        self.assertEqual((report["ok"], self.running, self.judged), (False, False, []))
        self.assertEqual(report["left"], {"A": 2, "B": 2, "S5": 1})
        out = Path(report["out"])
        self.hold("tp-5")
        report = self.run_sets(resume=out)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 2, 2])
        self.assertIn("set A seed 2: 4 void attempts", report["error"])
        report = self.run_sets(resume=out)
        self.assertEqual(self.seeds_started(), [1, 2, 2, 2, 2, 2, 3, 11, 12, 16])
        self.assertTrue(report["ok"], report)
        self.assertNotIn("void_cap", report)
        self.assertEqual(len(report["voids"]), 4)

    def test_a_seed_with_three_voids_does_not_stop_another_set_for_a_void_of_its_own(self):
        self.hold("tp-2", "tp-3", "tp-4", "tp-5")
        out = Path(self.run_sets()["out"])
        report = self.run_sets(resume=out, only=("B",))
        self.assertEqual(self.seeds_started(), [1, 2, 2, 2, 11, 11, 12])
        self.assertNotIn("error", report)
        self.assertEqual((report["left"], report["void_cap"]), ({"A": 2, "S5": 1}, "set A seed 2: 3 void attempts"))

    def test_a_third_void_found_at_a_resume_stops_the_sets_before_a_boot(self):
        """The guard's long hold ended the runner, so nobody was there to say so."""
        noted = []

        def held():
            for plan in ("tp-2", "tp-3", "tp-4"):
                if plan in self.dc.plans and plan not in noted:
                    noted.append(plan)
                    self.note(self.set_folders()[0].parent, dict(plan=plan, set="A", seed=2, state="plan started"))
            return "tp-4" in noted
        out = self.run_killed(held)
        report = self.run_sets(resume=out)
        self.assertIn("set A seed 2: 3 void attempts", report.get("error", ""))
        self.assertEqual(self.seeds_started(), [1, 2, 2, 2])
        self.assertNotIn(("start",), self.calls)

    def test_a_third_void_of_a_run_that_ended_with_the_owner_online_is_a_stop_and_no_pause(self):
        """Only the settle takes it. Read as a pause, the next ordinary --resume would try the seed a fourth time."""
        self.hold("tp-2", "tp-3", "tp-4")
        self.live = [None] * 4 + ["owner online"]
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2, 2, 2])
        self.assertRegex(report.get("error", ""), "set A seed 2: 3 void attempts in guard-void.json, the last: wow")
        self.assertIsNone(report["paused"])
        self.setUp()  # nor does it hide what else ended the sets
        self.hold("tp-2", "tp-3")
        command = self.dc.command

        def held(text):
            said = command(text)
            if "Test plan started: tp-4 " in said:
                self.note(self.set_folders()[0].parent, dict(plan="tp-4", set="A", seed=2, state=self.NOT_NOTED))
                raise sets.RaError("RA timed out")
            return said
        self.dc.command = held
        self.assertRegex(self.run_sets()["error"], "RA timed out.*; set A seed 2: 3 void attempts")
        self.setUp()
        self.hold("tp-2", "tp-3")
        self.live = [None] * 3 + ["owner online"]
        report = self.run_sets()
        self.assertEqual((report["paused"], "error" in report, len(report["voids"])), ("owner online", False, 2))

    def test_two_voids_of_a_seed_each_stop_nothing(self):
        self.hold("tp-2", "tp-3", "tp-5", "tp-6")
        report = self.run_sets()
        self.assertEqual(self.seeds_started(), [1, 2, 2, 2, 3, 3, 3, 11, 12, 16])
        self.assertTrue(report["ok"], report)

    # A guard file that can't be read, or doesn't fit its format

    @staticmethod
    def misfits(plan="tp-2", name="A", seed=2):
        """The guard's file in each shape that leaves open which attempts were held, as its bytes: what the guard itself
        writes when it could not tell (`unnamed`, `damaged_before`), and what it never writes."""
        good = dict(plan=plan, set=name, seed=seed, state="launched")
        unnamed = dict(plan=None, set=None, seed=None, state="unknown: JSONDecodeError: Expecting value")
        tries = dict(text="the whole run", no_plan=dict(set=name, seed=seed, state="launched"),
                     null_plan=dict(good, plan=None), empty_plan=dict(good, plan=""), number_plan=dict(good, plan=2),
                     unknown_plan=dict(good, plan="tp-99"), other_seed=dict(good, seed=seed + 1),
                     other_set=dict(good, set="B"), list_set=dict(good, set=[name]),
                     text_seed=dict(good, seed=str(seed)), no_seed=dict(plan=plan, set=name, state="launched"),
                     list_seed_not_noted=dict(plan="tp-99", set=name, seed=[seed],
                                              state="plan started, not in state.json"))

        def doc(*holds, unreadable=()):
            return dict(rule="x", void=[dict(hold=1.0, instance="claude-brc", reason="wow", at="x", tries=held)
                                        for held in holds], unreadable=list(unreadable))
        files = dict({key: doc([tried]) for key, tried in tries.items()}, unnamed=doc([unnamed], unreadable=["run"]),
                     unnamed_beside_one=doc([good], [unnamed, good], unreadable=["run"]),
                     damaged_before=doc([good], unreadable=["run"]), second_try=doc([good, "x"]), tries_text=doc(plan),
                     second_hold=dict(void=[dict(tries=[good], reason="wow"), {}]), hold_text=dict(void=["wow"]),
                     a_list=[], no_holds={}, holds_object=dict(void={}),
                     lost_alone=dict(doc([good]), lost="an earlier guard-void.json could not be read"))
        return dict({key: json.dumps(value).encode() for key, value in files.items()}, cut_short=b'{"void": [',
                    empty=b"", not_text=b"\xff\xfe\x00")

    def spoil(self, content):
        return lambda folder, *tries: (folder / "guard-void.json").write_bytes(content)

    def test_a_guard_file_that_does_not_say_what_was_held_stops_the_sets_by_name_with_no_verdict(self):
        """Never a loss: the proof decides nothing on runs that may be void, though seeds 1 and 2 are lost. A resume
        starts nothing either, until the file is put right, the original beside it."""
        for shape, content in self.misfits().items():
            with self.subTest(shape=shape):
                self.setUp()
                self.gated()
                self.dc.lose = {1, "tp-2"}
                self.hold("tp-2", write=self.spoil(content))
                report = self.run_sets(mode="proof")
                self.assertEqual(self.seeds_started(), [1, 2])
                self.assertIn("guard-void.json", report.get("void_error", ""))
                self.assertFalse(report["ok"])
                self.assertEqual((report.get("gates"), report.get("stopped_early"), self.judged), (None, None, []))
                self.assertNotIn("stopped_early", self.state_of(report))
                self.assertFalse(self.running)
                out = Path(report["out"])
                self.calls.clear()
                report = self.run_sets(resume=out)
                self.assertIn("guard-void.json", report["void_error"])
                self.assertEqual((len(self.starts()), self.calls.count(("start",))), (2, 0))
                self.dc.lose = {1}
                (out / "guard-void.json").rename(out / "guard-void.original.json")
                self.note(out, dict(plan="tp-2", set="A", seed=2, state="launched"))
                report = self.run_sets(resume=out)
                self.assertEqual(self.seeds_started(), [1, 2, 2, *range(3, 17)])
                self.assertTrue(report["ok"], report)
                self.assertEqual((self.named(report), self.void_fields(report)[1]), (self.listed(("tp-2", "A", 2)), None))

    def test_a_guard_file_unread_when_the_runs_are_done_leaves_every_gate_no_data_by_name(self):
        """In the runner's own judgment and in --judge, whether the judge says pass or proof had stopped the sets: never
        a pass, never a loss. The file put right gives the verdict back."""
        for mode, lost, last, name, seed in (("read", (), 16, "S5", 16), ("proof", (1, 2), 2, "A", 2)):
            with self.subTest(mode=mode):
                self.setUp()
                self.gated()
                self.dc.lose = set(lost)
                report = self.run_sets(mode=mode)
                sound, out = self.verdicts(report), Path(report["out"])
                self.assertEqual(len(self.starts()), last)
                state = (out / "state.json").read_bytes()
                for shape, content in self.misfits(f"tp-{last}", name, seed).items():
                    with self.subTest(shape=shape):
                        (out / "guard-void.json").write_bytes(content)
                        again = sets.rejudge(self.layout, self.table, out)
                        self.assertEqual({v for v, _ in self.verdicts(again).values()}, {"no data"})
                        self.assertEqual(set(self.verdicts(again)), set(sound))
                        for _, why in self.verdicts(again).values():
                            self.assertIn("guard-void.json", why)
                        self.assertFalse(again["ok"])
                        on_disk = json.loads((out / "report.json").read_text(encoding="utf-8"))
                        self.assertEqual((on_disk["gates"], on_disk["ok"]), (again["gates"], False))
                (out / "guard-void.json").unlink()
                self.assertEqual(json.loads((out / "state.json").read_bytes()), json.loads(state))
                self.assertEqual(self.verdicts(sets.rejudge(self.layout, self.table, out)), sound)
        self.setUp()
        self.gated()
        self.hold("tp-16", write=self.spoil(b"{"))
        report = self.run_sets()
        self.assertEqual({v for v, _ in self.verdicts(report).values()}, {"no data"})
        self.assertFalse(report["ok"])
        self.assertIn("guard-void.json", report["void_error"])

    def test_a_guard_file_unread_after_a_last_run_that_ended_with_the_owner_online_gives_no_verdict(self):
        """Only the settle reads the file then (review I5): nothing is left to run, so the sets are judged."""
        self.gated()
        self.hold("tp-16", write=self.spoil(b"{"))
        self.live = [None] * 16 + ["owner online"]
        report = self.run_sets()
        self.assertEqual((len(self.starts()), report["left"], report["ok"]), (16, {}, False))
        self.assertEqual({v for v, _ in self.verdicts(report).values()}, {"no data"})
        self.assertIn("guard-void.json: unreadable", str(self.void_fields(report)[1]))

    def test_a_guard_file_another_process_holds_for_a_moment_is_read_again(self):
        """Windows refuses a read while the guard puts its file in place. One refused for good is unread."""
        real = Path.read_bytes
        for refusals, starts in ((3, [1, 2, 2, 3, 11, 12, 16]), (10 ** 6, [1])):
            with self.subTest(refusals=refusals):
                self.setUp()
                self.hold("tp-2" if refusals == 3 else "tp-1")
                left = [refusals]

                def read(path, left=left):
                    if path.name == "guard-void.json" and path.exists() and left[0]:
                        left[0] -= 1
                        raise PermissionError(13, "Permission denied", str(path))
                    return real(path)
                with patch.object(Path, "read_bytes", read):
                    report = self.run_sets()
                self.assertEqual(self.seeds_started(), starts)
                self.assertEqual((report["ok"], self.void_fields(report)[1] is None), (refusals == 3, refusals == 3))
        for held, starts, left in (("tp-1", [1], {"A": 3, "B": 2, "S5": 1}),
                                   ("tp-6", [1, 2, 3, 11, 12, 16], {"S5": 1})):
            with self.subTest(read_again_at_the_settle=held):  # the report says all the same why nothing more started
                self.setUp()
                self.hold(held)
                left_out = [sets.SAVE_TRIES]
                with patch.object(Path, "read_bytes", lambda path, left_out=left_out: read(path, left_out)):
                    report = self.run_sets()
                self.assertIn("guard-void.json: unreadable (PermissionError)", report.get("void_error", ""))
                self.assertEqual((self.seeds_started(), report["left"], report["ok"]), (starts, left, False))

    def test_only_the_guard_s_own_file_voids_a_run(self):
        """brc_void.py's guard-notes.json comes after the run and names seeds: it is not read. Nor does a guard file
        change anything whose holds found nothing open."""
        self.stim("20261222_100000", "x")
        report = self.run_sets()
        out = Path(report["out"])
        notes = json.dumps(dict(void=[dict(set="A", seed=2)], unreadable="ValueError", guard_lines=["x"]))
        for folder in (out, self.root / "data/runs/20261222_100000-brc-stim-x"):
            (folder / "guard-notes.json").write_text(notes, encoding="utf-8")
            self.note(folder)
        again = sets.rejudge(self.layout, self.table, out)
        self.assertEqual({k: v for k, v in again.items() if k not in ("left", "taken_over")},
                         {k: v for k, v in json.loads(json.dumps(report)).items() if k in again and k != "left"})
        self.assertEqual((again["ok"], again["left"], self.void_fields(again)), (True, {}, ([], None)))
        self.assertNotIn("void", again)

    def test_notes_of_a_void_with_no_file_of_the_guard_s_give_no_verdict(self):
        """Only world_guard.py writes guard-void.json. Under an older guard brc_void.py's notes are all there is: one
        that names a void, the whole run, or a suspend nobody could place, or that is not of its format, leaves open
        what was held, for the run and for its stimulus run alike. Notes of nothing change nothing."""
        self.stim("20261222_100000", "x")
        report = self.run_sets()
        out, stim = Path(report["out"]), self.root / "data/runs/20261222_100000-brc-stim-x"
        seen = [dict(set="A", seed=3, guard_lines=["x"])]
        for text, stops in ((json.dumps(dict(void=seen, unreadable=[])), True),
                            (json.dumps(dict(void=True, guard_lines=["x"])), True),
                            (json.dumps(dict(void=[], unreadable=["one"])), True),
                            (json.dumps(dict(void=False, unreadable=["one"])), True),
                            (json.dumps(dict(rule="x")), True), (json.dumps(dict(void=None)), True), ("[]", True),
                            ("{", True),
                            (json.dumps(dict(rule="x", void=[], unreadable=[])), False),
                            (json.dumps(dict(void=False, guard_lines=[])), False)):
            with self.subTest(text=text):
                (out / "guard-notes.json").write_text(text, encoding="utf-8")
                again = sets.rejudge(self.layout, self.table, out)
                self.assertEqual((again["ok"], [g["verdict"] for g in again["gates"]]),
                                 (not stops, ["no data" if stops else "pass"]))
                self.assertEqual("guard-notes.json" in str(again.get("void_error")), stops)
                (out / "guard-notes.json").rename(stim / "guard-notes.json")
                again = sets.rejudge(self.layout, self.table, out)
                self.assertEqual(("wipe" in self.judged[-1]["stimuli"], again.get("void_error")), (not stops, None))
                self.assertEqual("guard-notes.json" in again["stimuli_report"], stops)
                if stops:
                    with self.assertRaisesRegex(LayoutError, "guard-notes.json.*start once the stimuli have run"):
                        self.run_sets()
                (stim / "guard-notes.json").unlink()
        (out / "guard-notes.json").write_text(json.dumps(dict(void=[], unreadable=[])), encoding="utf-8")
        real, refusals = Path.read_bytes, [PermissionError(13, "Permission denied")] * 2

        def read(path):  # another process has the notes open for a moment
            if path.name == "guard-notes.json" and refusals:
                raise refusals.pop()
            return real(path)
        with patch.object(Path, "read_bytes", read):
            self.assertIsNone(sets.rejudge(self.layout, self.table, out).get("void_error"))
        self.assertEqual(refusals, [])


    # The Stonecore's shape (PM, 2026-12-31): S5's runs go to the judge whole, its loot's items are asked for before the
    # first boot, each run has its part of DungeonClear.log, and G1's counts are bound to the files they came from.

    LOOT = (55794, 55792, 55793)

    def stonecore(self, **kw):
        """The runner over a table of that shape, with the fixture's two files counted and its items in the world."""
        self.in_world, self.items_asked = set(self.LOOT), []
        self.rows["item_template"] = "3"

        def missing(layout, asked):
            self.items_asked.append((tuple(asked), self.calls.count(("start",))))
            return sorted(set(asked) - self.in_world)
        self.missing_items = patch.object(sets, "missing_items", side_effect=missing).start()
        self.table = dataclasses.replace(self.table, **{**dict(
            key="sc", label="Stonecore", token="stonecore", xp_lines=None, s5_runs=True, item_ids=self.LOOT,
            judge=self.judge_whole, counted=self.fingerprints()), **kw})
        return self.table

    def fingerprints(self):
        return ids.fingerprints(sorted((self.root / "data/sql").glob("*.sql")))

    def judge_whole(self, *args, **kw):
        self.judged.append(args)
        self.assertEqual(kw, {})
        return [gates.Gate("G1", "pass", "x")]

    def state(self, report):
        return json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))

    def files(self, report):
        return {p.name: p.read_bytes() for p in Path(report["out"]).iterdir() if p.is_file()}

    def judge_again(self, report):
        return sets.rejudge(self.layout, self.table, Path(report["out"]))

    def refused_again(self, report, pattern):
        """Judging again is refused by name: no judge asked, and the run's folder as it was."""
        before, judged = self.files(report), len(self.judged)
        with self.assertRaisesRegex(LayoutError, pattern):
            self.judge_again(report)
        self.assertEqual((self.files(report), len(self.judged)), (before, judged))

    def test_s5_s_runs_go_to_the_judge_whole_and_everything_in_its_place(self):
        """Each of the seven is told from every other, so that no two can change places."""
        self.stonecore()
        report = self.run_sets()
        [args] = self.judged
        self.assertEqual(len(args), 7)
        a, b, s5, stimuli, boots, load_ids, items = args
        self.assertEqual([[r.record["compSeed"] for r in runs] for runs in (a, b, s5)], [[1, 2, 3], [11, 12], [16]])
        self.assertEqual(stimuli, {})
        self.assertEqual([boot.lines[-1] for boot in boots], [READY])
        self.assertEqual(load_ids.guids, frozenset({1645001}))
        self.assertEqual(items, frozenset(self.LOOT))
        self.assertEqual(report["xp"], "S5's runs go to the judge, whose G10 reads them")

    def test_an_s5_run_that_is_no_clear_goes_to_the_judge_too(self):
        self.stonecore()
        self.dc.lose = {16}
        self.run_sets()
        [s5] = self.judged[0][2]
        self.assertEqual((s5.record["compSeed"], self.cleared(s5)), (16, False))

    def test_a_table_without_that_shape_gets_its_judge_asked_as_before_and_no_items(self):
        for prepare in (lambda: None, self.tjs):
            with self.subTest(prepare=prepare):
                self.setUp()
                prepare()
                calls = []

                def judge(*args, **kw):
                    calls.append((len(args), kw))
                    return [gates.Gate("G1", "pass", "x")]
                self.table = dataclasses.replace(self.table, judge=judge)
                with patch.object(sets, "missing_items") as missing:
                    state = self.state(self.run_sets())
                self.assertEqual(calls, [(5, {})])
                missing.assert_not_called()
                self.assertNotIn("items", state)

    def test_lines_that_other_runs_show_go_to_the_judge_by_name(self):
        """PM, 2026-12-31: its places are taken by S5 and the items, which not every judge gets."""
        for prepare, places in ((lambda: None, 5), (self.stonecore, 7)):
            with self.subTest(places=places):
                self.setUp()
                prepare()
                calls = []

                def judge(*args, calls=calls, **kw):
                    calls.append((len(args), kw))
                    return [gates.Gate("G1", "pass", "x")]
                self.table = dataclasses.replace(self.table, judge=judge, shown_by=lambda folders, source: (
                    ["a line"], [dict(folder=folder) for folder in folders]))
                out = Path(self.run_sets()["out"])
                report = sets.rejudge(self.layout, self.table, out, shown_by=("other",))
                self.assertEqual(calls, [(places, {}), (places, dict(named=["a line"]))])
                self.assertEqual(report["shown_by"], [dict(folder="other")])

    def test_plans_start_under_dungeon_clear_s_own_name(self):
        self.stonecore()
        self.run_sets()
        self.assertEqual([start.split(" total=")[0] for start in self.starts()],
                         [".dc test plan start stonecore"] * 6)

    def test_g10_is_no_data_for_the_stop_when_proof_stops_before_s5(self):
        self.stonecore(judge=lambda *args: [gates.Gate(name, "pass", "judged") for name in ("G2", "G3", "G10")],
                       clears=(3, 2))
        self.dc.lose = {11}
        report = self.run_sets(mode="proof")
        self.assertEqual(self.verdicts(report), dict(
            G2=("pass", "judged"), G3=("fail", "stopped: 0 clears in 1 runs, 2 needed"), G10=self.EARLY))

    # Each run's part of DungeonClear.log

    HOOK = "[DC:Tank] Stonecore \u2014 hook 76 fired: areatrigger 6076 from (1.0,2.0,3.0), progress 0 -> 1"

    def parts(self, args):
        """Each run the judge got, by its seed: its first and last line and how many, or why it has none."""
        return {r.record["compSeed"] if r.record else None:
                (r.dc_lines[0].split()[1:3], r.dc_lines[-1].split()[1:3], len(r.dc_lines)) if r.dc_lines
                else r.no_dc_lines for runs in args[:3] for r in runs}

    def dc_log(self, report, *without):
        """The run's one session's DungeonClear.log, without the lines that begin so."""
        [session] = self.state(report)["sessions"]
        path = Path(report["out"]) / session["name"] / "DungeonClear.log"
        kept = [line for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith(without)]
        path.write_text("".join(f"{line}\n" for line in kept), encoding="utf-8")
        return path

    def test_each_run_has_its_own_part_of_dungeon_clear_s_log(self):
        self.stonecore()
        self.dc.told = {2: [self.HOOK]}
        self.run_sets()
        [args] = self.judged
        self.assertEqual(self.parts(args), {
            seed: ([f"tp-{n}", "launched"], ["END", f"tp-{n}"], 3 if seed == 2 else 2)
            for n, seed in enumerate((1, 2, 3, 11, 12, 16), 1)})
        self.assertEqual([stonecore.stalls(r) for r in args[0]], [[], [76], []])

    def test_a_run_without_one_of_its_lines_has_no_part_and_says_which(self):
        self.stonecore()
        report = self.run_sets()
        self.dc_log(report, "TESTPLAN tp-1 launched ", "TESTPLAN END tp-2 ")
        self.judge_again(report)
        parts = self.parts(self.judged[-1])
        self.assertEqual((parts[1], parts[2]), ("no launch line", "no END line"))
        self.assertEqual(parts[3], (["tp-3", "launched"], ["END", "tp-3"], 2))
        self.dc_log(report).unlink()
        self.judge_again(report)
        self.assertEqual(set(self.parts(self.judged[-1]).values()), {"no DungeonClear.log"})

    def test_a_crashed_run_is_told_by_its_missing_end_line_and_the_next_world_s_runs_have_theirs(self):
        self.stonecore()
        self.dc.crash = {2}
        self.run_through()
        parts = self.parts(self.judged[-1])
        self.assertEqual(parts[None], "no END line")
        self.assertEqual({seed: part[0] for seed, part in parts.items() if seed}, {
            1: ["tp-1", "launched"], 3: ["tp-3", "launched"], 11: ["tp-4", "launched"], 12: ["tp-5", "launched"],
            16: ["tp-6", "launched"]})

    def test_proof_reads_the_running_world_s_log_too(self):
        """A dungeon whose clear needs those lines would otherwise have no lost run before its last world is down."""
        self.stonecore(cleared=lambda run: None if run.dc_lines is None else self.cleared(run), clears=(3, 1))
        self.dc.lose = {1}
        report = self.run_sets(mode="proof")
        self.assertEqual(report["stopped_early"], {"A": dict(clears=0, runs=1, needed=3)})
        self.assertEqual(len(self.starts()), 1)

    # Each run's part of Playerbots.log, which has no times and no plan's lines: by its size before and after the run

    def bot_parts(self, args):
        return {r.record["compSeed"] if r.record else None: r.bot_lines for runs in args[:3] for r in runs}

    def test_each_run_has_what_the_bots_logged_while_it_ran(self):
        self.stonecore()
        self.dc.bots = {1: ["one"], 2: ["vp_radius_fallback spell=88308 effect=0", "\u00e4 second"], 12: ["twelve"]}
        report = self.run_sets()
        want = {1: ("one",), 2: tuple(self.dc.bots[2]), 3: (), 11: (), 12: ("twelve",), 16: ()}
        self.assertEqual(self.bot_parts(self.judged[-1]), want)
        self.judge_again(report)
        self.assertEqual(self.bot_parts(self.judged[-1]), want)

    def test_what_the_bots_log_between_two_runs_is_no_run_s(self):
        self.stonecore()
        self.dc.bots = {1: ["one"], 2: ["two"]}
        self.live = []
        real = self.presence

        def between(*args, **kw):  # asked after every run
            self.log("Playerbots.log", "between")
            return real(*args, **kw)
        self.patches["presence"].stop()
        patch.object(sets.presence, "owner_offline", side_effect=between).start()
        self.run_sets()
        parts = self.bot_parts(self.judged[-1])
        self.assertEqual((parts[1], parts[2], parts[3]), (("one",), ("two",), ()))

    def test_a_run_whose_part_of_the_bots_log_is_not_known_has_none(self):
        """Never an empty one: a state from before, a log that is gone and one shorter than the run's part."""
        self.stonecore()
        self.dc.bots = {1: ["one"], 2: ["two"]}
        report = self.run_sets()
        [session] = self.state(report)["sessions"]
        log = Path(report["out"]) / session["name"] / "Playerbots.log"
        whole = log.read_bytes()
        log.write_bytes(whole[:-1])
        self.judge_again(report)
        parts = self.bot_parts(self.judged[-1])
        self.assertEqual((parts[1], parts[2]), (("one",), None))
        log.unlink()
        self.judge_again(report)
        self.assertEqual(set(self.bot_parts(self.judged[-1]).values()), {None})
        log.write_bytes(whole)
        state = self.state(report)
        for run in state["runs"]:
            run.pop("bots", None)
        (Path(report["out"]) / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.judge_again(report)
        self.assertEqual(set(self.bot_parts(self.judged[-1]).values()), {None})

    def test_a_run_whose_world_died_keeps_what_the_bots_logged_until_then(self):
        self.stonecore()
        self.dc.bots, self.dc.crash = {1: ["one"], 3: ["three"]}, {2}
        self.run_through()
        parts = self.bot_parts(self.judged[-1])
        self.assertEqual((parts[1], parts[None], parts[3]), (("one",), (), ("three",)))

    def test_a_run_whose_runner_was_cut_off_under_it_has_none(self):
        """Where its part began was known to that runner alone."""
        self.stonecore()
        self.dc.bots, self.dc.fall = {1: ["one"], 2: ["two"], 3: ["three"]}, {"tp-2"}
        out, _ = self.cut_off(2, recorded=True)
        self.run_sets(resume=out, reason="read its log")
        parts = self.bot_parts(self.judged[-1])
        self.assertEqual((parts[1], parts[2], parts[3]), (("one",), None, ("three",)))

    # The loot's items

    def test_the_items_are_asked_for_once_before_the_first_boot_and_kept(self):
        self.stonecore()
        report = self.run_sets()
        self.assertEqual(self.items_asked, [(self.LOOT, 0)])
        self.assertEqual(self.state(report)["items"], sorted(self.LOOT))

    def test_sets_do_not_start_while_the_world_lacks_an_item_of_the_loot(self):
        """The core skips the loot of an item without a row, so no kill would ever show C8 that it is missing."""
        self.stonecore()
        self.in_world -= {55793, 55792}
        with self.assertRaisesRegex(LayoutError, "item_template lacks .*Stonecore's loot: 55792, 55793"):
            sets.run(self.layout, self.table, log=lambda _: None)
        self.assertEqual((self.calls, list((self.root / "data/runs").iterdir())), ([], []))

    def test_judging_again_goes_by_the_items_the_run_began_with(self):
        """Whatever the world holds by then, and for a shorter list too."""
        self.stonecore()
        report = self.run_sets()
        self.in_world, self.rows["item_template"] = set(), "4"
        for loot in (self.LOOT, self.LOOT[:2]):
            self.table = dataclasses.replace(self.table, item_ids=loot)
            self.judge_again(report)
            self.assertEqual(self.judged[-1][6], frozenset(self.LOOT))
        self.assertEqual(len(self.items_asked), 1)

    def test_a_loot_list_that_has_grown_since_is_asked_for_again_while_the_items_are_the_run_s(self):
        """Once: what was found then is kept as the run's."""
        self.stonecore()
        report = self.run_sets()
        self.table = dataclasses.replace(self.table, item_ids=(*self.LOOT, 55795))
        self.in_world.add(55795)
        self.rows["creature"] = "9"  # another table may have changed
        self.judge_again(report)
        self.assertEqual(self.judged[-1][6], {*self.LOOT, 55795})
        self.assertEqual(self.state(report)["items"], sorted((*self.LOOT, 55795)))
        self.rows["item_template"] = "4"
        self.judge_again(report)
        self.assertEqual((self.judged[-1][6], len(self.items_asked)), ({*self.LOOT, 55795}, 2))

    def test_a_loot_list_that_has_grown_since_is_refused_once_the_items_are_others(self):
        self.stonecore()
        report = self.run_sets()
        self.table = dataclasses.replace(self.table, item_ids=(*self.LOOT, 55795))
        self.in_world.add(55795)
        for now in ("4", None):
            with self.subTest(now=now):
                self.rows["item_template"] = now
                self.refused_again(report, "item_template has changed since the run began, and .* 55795")
        self.rows["item_template"] = "3"
        self.in_world.discard(55795)
        self.refused_again(report, "item_template lacks .*: 55795")

    def test_the_items_are_asked_for_before_the_first_report_found_is_kept(self):
        """Review of #735, B4: a judgment that they refuse keeps nothing, not even the stimuli it found first."""
        self.stonecore(key="brc")  # as the fixture names its stimulus runs
        report = self.run_sets()
        self.assertNotIn("judged_with", self.state(report))
        self.stim("20261222_100000", "x", source=built("abc", rows=self.rows))
        whole, self.table = self.table, dataclasses.replace(self.table, item_ids=(*self.LOOT, 55795))
        self.rows["item_template"] = "4"
        self.refused_again(report, "item_template has changed since the run began, and .* 55795")
        self.table = whole
        self.judge_again(report)
        self.assertIn("judged_with", self.state(report))

    def test_a_checksum_nobody_knows_on_either_side_is_not_the_run_s(self):
        self.stonecore()
        report = self.run_sets()
        state = self.state(report)
        del state["rows"], self.rows["item_template"]
        (Path(report["out"]) / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.table = dataclasses.replace(self.table, item_ids=(*self.LOOT, 55795))
        self.in_world.add(55795)
        self.refused_again(report, "item_template has changed since the run began, and .* 55795")

    # G1's counts and the files they came from

    def refused_uncounted(self, pattern):
        with self.assertRaisesRegex(LayoutError, pattern):
            sets.run(self.layout, self.table, log=lambda _: None)
        self.assertEqual((self.calls, self.items_asked, list((self.root / "data/runs").iterdir())), ([], [], []))

    def test_sets_whose_files_nobody_has_counted_do_not_start(self):
        self.stonecore(counted={})
        self.refused_uncounted("nobody has counted the Stonecore's --sql-out files yet")

    def test_sets_do_not_start_on_other_files_than_the_counted_ones(self):
        self.stonecore()
        for name in ("test-dungeon.sql", "test-dungeon-creatures.sql"):
            with self.subTest(name=name):
                path = self.root / "data/sql" / name
                path.write_text(SQL + "-- staged anew\n", encoding="utf-8")
                self.refused_uncounted(f"G1's counts .*Stonecore.* other files than here: {name}$")
                path.write_text(SQL, encoding="utf-8")
        whole = self.table.counted
        self.table = dataclasses.replace(self.table, counted={"test-dungeon.sql": whole["test-dungeon.sql"]})
        self.refused_uncounted("other files than here: test-dungeon-creatures.sql$")
        self.table = dataclasses.replace(self.table, counted=dict(whole, **{"third.sql": "0"}))
        self.refused_uncounted("other files than here: third.sql$")
        self.table = dataclasses.replace(self.table, counted=whole)
        self.assertTrue(self.run_sets()["ok"])

    def test_a_layer_s_file_is_one_of_the_counted_ones(self):
        """Review of #735, B15: the Stonecore has no layers, the next such table may have some."""
        path = self.root / "data/sql/a-layer.sql"
        path.write_text(GEO_SQL, encoding="utf-8")
        self.stonecore(layers=("a-layer",))
        self.assertIn("a-layer.sql", self.table.counted)
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        path.write_text(GEO_SQL + "-- staged anew\n", encoding="utf-8")
        self.assertRegex(sets.refusal(self.layout, self.table) or "", "other files than here: a-layer.sql$")

    def test_no_run_is_judged_again_with_the_counts_of_other_files(self):
        self.stonecore()
        report = self.run_sets()
        whole = self.table.counted
        for counted, why in (({}, "nobody has counted"), (dict(whole, **{"test-dungeon.sql": "0" * 64}),
                                                          "other files than here: test-dungeon.sql")):
            with self.subTest(why=why):
                self.table = dataclasses.replace(self.table, counted=counted)
                self.refused_again(report, why)

    def test_a_table_that_binds_no_counts_is_not_asked_for_them(self):
        self.assertIsNone(self.table.counted)
        self.assertIsNone(sets.refusal(self.layout, self.table))

    def test_a_missing_file_is_named_before_any_count(self):
        self.stonecore(counted={})
        (self.root / "data/sql/test-dungeon.sql").unlink()
        self.refused_uncounted("no --sql-out file for test-dungeon under")


class BrcTableTest(unittest.TestCase):
    def test_brc_s_table_is_the_registered_sets(self):
        """Round 3's third pre-data entry (PM 2026-12-24, 14:59): the next 15 seeds in order, none left out. S5 keeps 16."""
        t = sets.BRC
        self.assertEqual([(s.name, s.level, s.ilvl, s.seeds()) for s in t.specs],
                         [("A", 82, 245, tuple(range(17, 27))), ("B", 80, 232, tuple(range(27, 32))),
                          ("S5", 81, 245, (16,))])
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
    """ToT's sets (tot-creatures-plan.md setup notes 2026-12-22): BRC's levels, gear and overlay, the observer's open
    and mech tags, its two slugs' --sql-out files, its stim kind, and G1 at the counts the staged rows' dry run gave."""

    def test_tott_s_table_is_registered_with_its_sets(self):
        t = sets.TABLES["tott"]
        self.assertIs(t, sets.TOTT)
        self.assertEqual([(s.name, s.level, s.ilvl, s.seed, s.total) for s in t.specs],
                         [("A", 82, 245, 17, 10), ("B", 80, 232, 11, 5), ("S5", 81, 245, 16, 1)])
        self.assertEqual((t.key, t.overlay, t.tags, t.slugs, t.stim_kind),
                         ("tott", "dungeon-gate", ("dojo_tott_open", "dojo_tott_mech"),
                          ("throne-of-the-tides", "throne-of-the-tides-creatures"), "dojo-tott-stim"))
        self.assertIs(t.xp_lines, tott.xp_lines)
        self.assertIs(t.cleared, tott.cleared)
        self.assertEqual(t.specs[2].command(t.key, 16),
                         ".dc test plan start tott total=1 concurrent=1 level=81 ilvl=245 quality=epic seed=16")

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
    """TJS's sets (jade-serpent-plan.md; task10d design D1, PM 2026-12-23; A24): set A at 86/308 (A24's ten seeds, five
    suns then five trial), set B at 85/264 (seeds 11-15, from the suns, alternating), no S5; the observer's tags; two
    install_cata slugs and two layers; G1 at the staged rows' counts."""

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
                         ".dc test plan start tjs total=1 concurrent=1 level=85 ilvl=264 quality=epic seed=15")

    def test_tjs_forces_the_suns_then_the_trial_in_a_and_alternates_in_b(self):
        t = sets.TJS
        self.assertEqual([t.variants(spec, seed) for spec in t.specs for seed in spec.seeds()], TJS_WORDS)
        self.assertEqual(sum(w == "suns" for w in TJS_WORDS[:10]), tjs.SUNS_RUNS)

    def test_tjs_s_seeds_are_a24_s(self):
        """A24 (PM 2026-12-24, before any set run): four seeds of 1 to 10 are replaced, in place."""
        a, b = sets.TJS.specs
        self.assertEqual(a.seeds(), (1, 2, 3, 19, 22, 24, 7, 8, 25, 10))
        self.assertEqual(b.seeds(), (11, 12, 13, 14, 15))

    def test_tjs_s_force_goes_by_the_seed_s_place_in_the_list(self):
        a, b = sets.TJS.specs
        self.assertEqual({seed: sets.TJS.variants(a, seed) for seed in a.seeds()},
                         {1: "suns", 2: "suns", 3: "suns", 19: "suns", 22: "suns",
                          24: "trial", 7: "trial", 8: "trial", 25: "trial", 10: "trial"})
        self.assertEqual([sets.TJS.variants(b, seed) for seed in (11, 12, 13, 14, 15)],
                         ["suns", "trial", "suns", "trial", "suns"])

    @staticmethod
    def broken(seed, party, spec=None):
        spec = spec or sets.TJS.specs[0]
        record = dict(compSeed=seed, level=spec.level, gearIlvl=spec.ilvl, gearQuality=4, comp=party)
        return sets.mismatch(record, sets.TJS, spec, seed)

    def test_the_party_rule_takes_every_party_of_a24_and_none_of_the_four_it_replaced(self):
        for seed, party in A24_PARTIES.items():
            with self.subTest(seed=seed):
                self.assertIsNone(self.broken(seed, party))
        for seed, party in A24_REPLACED.items():
            for place in (1, 24):  # in a suns run and in a trial run
                with self.subTest(replaced=seed, place=place):
                    self.assertRegex(self.broken(place, party) or "", "healer")

    def test_a_suns_run_needs_a_melee_damage_dealer_and_a_trial_run_does_not(self):
        """The rule reads class, spec and role: a tank or healer of a melee class is no damage dealer, nor is a caster
        of a class that has a melee spec."""
        ranged = ("hunter surv dps", "mage frost dps")
        for one in ("warrior arms", "warrior fury", "paladin ret", "rogue as", "rogue combat", "rogue subtlety",
                    "deathknight frost", "deathknight unholy", "shaman enh", "druid cat"):
            with self.subTest(melee=one):
                self.assertIsNone(self.broken(1, comp("warrior prot tank", "priest holy heal", *ranged, f"{one} dps")))
        for tank in ("warrior prot", "paladin prot", "druid bear", "deathknight blood"):
            for one in ("shaman ele", "druid balance", "warlock demo", "priest shadow"):
                party = comp(f"{tank} tank", "paladin holy heal", *ranged, f"{one} dps")
                with self.subTest(tank=tank, ranged=one):
                    for seed in TJS_SEEDS[:5]:
                        self.assertRegex(self.broken(seed, party) or "", "melee")
                    for seed in TJS_SEEDS[5:]:
                        self.assertIsNone(self.broken(seed, party))

    def test_a_record_that_does_not_show_the_party_breaks_the_rule(self):
        """Never taken as read: no comp, a comp of another shape, no healer, or two."""
        shown = A24_PARTIES[24]
        for party in (None, [], "priest", {"class": "priest", "role": "heal"}, ["priest holy heal"], [None],
                      [m for m in shown if m["role"] != "heal"], shown + comp("druid resto heal"),
                      [{k: v for k, v in m.items() if k != "class"} for m in shown]):
            with self.subTest(party=party):
                self.assertRegex(self.broken(24, party) or "", "healer")

    def test_another_seed_level_or_gear_reads_as_before(self):
        """A record that is not the seed's run at all says so first, in the words BRC's and ToT's have."""
        record = dict(compSeed=99, level=86, gearIlvl=300, gearQuality=4, comp=A24_REPLACED[4])
        self.assertEqual(sets.mismatch(record, sets.TJS, sets.TJS.specs[0], 1),
                         "compSeed 99, gearIlvl 300, asked seed 1 level 86 ilvl 308 quality 4")
        for table in (sets.BRC, sets.TOTT):
            spec = table.specs[0]
            record = dict(compSeed=1, level=80, gearIlvl=245, gearQuality=4, comp=A24_REPLACED[4])
            self.assertEqual(sets.mismatch(record, table, spec, 1),
                             "level 80, asked seed 1 level 82 ilvl 245 quality 4")
            self.assertIsNone(sets.mismatch(dict(record, level=82), table, spec, 1))
            for blue in (dict(gearQuality=3), dict(gearQuality=None)):  # every run before 2026-12-25, or none named
                self.assertEqual(sets.mismatch(dict(record, level=82, **blue), table, spec, 1),
                                 f"gearQuality {blue['gearQuality']}, asked seed 1 level 82 ilvl 245 quality 4")

    def test_brc_s_and_tott_s_seeds_and_commands(self):
        """Byte for byte, in order: the seed list is the Jade Serpent's alone. BRC's are round 3's, and ToT's set A
        has left the seeds its fixes came from."""
        for table, key, a, b in ((sets.BRC, "brc", (17, 18, 19, 20, 21, 22, 23, 24, 25, 26), (27, 28, 29, 30, 31)),
                                 (sets.TOTT, "tott", (17, 18, 19, 20, 21, 22, 23, 24, 25, 26), (11, 12, 13, 14, 15))):
            start = f".dc test plan start {key} total=1 concurrent=1 "
            want = ([f"{start}level=82 ilvl=245 quality=epic seed={s}" for s in a]
                    + [f"{start}level=80 ilvl=232 quality=epic seed={s}" for s in b]
                    + [f"{start}level=81 ilvl=245 quality=epic seed=16"])
            with self.subTest(table=key):
                self.assertEqual([spec.command(table.key, s) for spec in table.specs for s in spec.seeds()], want)
                self.assertIsNone(table.party)

    def test_a_table_that_names_a_seed_twice_is_refused_when_it_is_built(self):
        a, b = sets.TJS.specs
        spec = sets.SetSpec
        for name, specs in (("twice in a list", (spec("A", 86, 308, 1, 3, (1, 2, 1)), b)),
                            ("in two lists", (spec("A", 86, 308, 1, 3, (1, 2, 12)), spec("B", 85, 264, 12, 1, (12,)))),
                            ("a list and a range", (spec("A", 86, 308, 1, 3, (1, 2, 15)), b)),
                            ("two ranges", (spec("A", 86, 308, 1, 11), b))):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "twice"):
                dataclasses.replace(sets.TJS, specs=specs)
        for table in sets.TABLES.values():
            seeds = [seed for s in table.specs for seed in s.seeds()]
            self.assertEqual(len(set(seeds)), len(seeds))
        dataclasses.replace(sets.TJS, specs=(spec("A", 86, 308, 1, 3, (1, 2, 16)), b))

    def test_a_list_that_disagrees_with_its_set_s_first_seed_or_count_is_refused(self):
        for seed, total, listed in ((1, 10, (1, 2, 3)), (1, 2, (1, 2, 3)), (2, 3, (1, 2, 3))):
            with self.subTest(seed=seed, total=total, listed=listed), self.assertRaises(ValueError):
                sets.SetSpec("A", 86, 308, seed, total, listed)

    def test_brc_and_tott_still_hold_three_sets_with_s5_s_xp_and_no_forces_or_layers(self):
        """D2: S5 is optional for TJS only."""
        for t in (sets.BRC, sets.TOTT):
            with self.subTest(table=t.key):
                self.assertEqual([s.name for s in t.specs], ["A", "B", "S5"])
                self.assertIsNotNone(t.xp_lines)
                self.assertIsNone(t.variants)
                self.assertEqual(t.layers, ())
        self.assertEqual(brc.LOAD_COUNTS, {"entries": 33, "guids": 211, "spells": 103})
        self.assertEqual(tott.LOAD_COUNTS, {"entries": 53, "guids": 177, "spells": 129})

    def test_brc_and_tott_ask_the_dojo_world_for_a_row_that_only_today_s_files_have(self):
        """The mark that lets each caster of a spell put its own on a target, on the one of its spells that its dungeon
        needs it for: Obsidius's Crepuscular Veil, Ozumat's Blight. The rows before 2026-12-31 have the same ids."""
        for t, spell in ((sets.BRC, 76189), (sets.TOTT, 83561)):
            self.assertEqual(t.world_rows, (("spell_custom_attr", (("spell_id", spell), ("attributes", 0x00400000))),))

    def test_each_table_counts_the_hits_of_its_stimuli_on_the_same_files(self):
        """Held there to what the judge or the observer counts (test_stim_hits). The Pinnacle's stimuli aren't here yet:
        its table is held to its judge's own."""
        stimuli = dict(brc=brc_stim, tott=tott_stim, tjs=tjs_stim, sc=stonecore_stim)
        self.assertEqual(set(stimuli) | {"vp"}, set(sets.TABLES))
        self.assertEqual(set(sets.TABLES["vp"].hits), set(vortex_pinnacle.HIT_SPELLS))
        for key, module in stimuli.items():
            with self.subTest(key):
                table, dungeon = sets.TABLES[key], module.DUNGEON
                self.assertTrue(table.hits)
                self.assertEqual((table.hits, table.slugs, table.stim_kind),
                                 (dungeon.hits, dungeon.slugs, f"dojo-{dungeon.key}-stim"))
                self.assertLessEqual(set(dungeon.spell_slugs), set(table.layers))

    def test_a_table_can_t_leave_its_hits_out(self):
        with self.assertRaisesRegex(TypeError, "hits"):
            sets.Sets(**{f.name: getattr(sets.BRC, f.name) for f in dataclasses.fields(sets.Sets) if f.name != "hits"})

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
    """The Stonecore's sets (stonecore-plan.md Q8; PM, 2026-12-23 and 12-31): A at 84/245 on seeds 1 to 10, B at 82/232
    on 11 to 15 and S5 at 83/245 on 16, whose run goes to the judge whole; dungeon-clear calls the dungeon `stonecore`,
    the dojo `sc`."""

    def test_the_stonecore_s_table_is_registered_with_its_three_sets(self):
        t = sets.TABLES["sc"]
        self.assertIs(t, sets.STONECORE)
        self.assertEqual([(s.name, s.level, s.ilvl, s.seed, s.total, s.listed) for s in t.specs],
                         [("A", 84, 245, 1, 10, ()), ("B", 82, 232, 11, 5, ()), ("S5", 83, 245, 16, 1, ())])
        self.assertEqual((t.key, t.token, t.overlay, t.tags, t.slugs, t.layers, t.stim_kind),
                         (stonecore_stim.DUNGEON.key, "stonecore", "dungeon-gate", ("dojo_sc_open", "dojo_sc_mech"),
                          stonecore_stim.SLUGS, (), f"dojo-{stonecore_stim.DUNGEON.key}-stim"))
        self.assertEqual((t.xp_lines, t.s5_runs, t.variants, t.party), (None, True, None, None))
        self.assertIs(t.cleared, stonecore.cleared)
        self.assertIs(t.stim_gates, stonecore.stimulus_gates)

    def test_it_asks_the_dojo_world_for_the_rows_no_id_tells_from_older_ones(self):
        """Review of #735, M2. The rows of 2026-12-24 have the same ids, but not the mark on eight spells of which each
        caster puts its own on a target. One of the eight stands for its file, and the map's two rows for the other."""
        self.assertEqual(sets.TABLES["sc"].world_rows,
                         (("map_dbc", (("ID", 725),)),
                          ("instance_template", (("map", 725), ("script", "instance_stonecore"))),
                          ("spell_custom_attr", (("spell_id", 78859), ("attributes", 0x00400000)))))

    def test_its_items_are_the_loot_its_judge_reads(self):
        loot = [i for found in stonecore.LOOT.values() for i in found]
        self.assertEqual((sorted(sets.TABLES["sc"].item_ids), len(set(loot))), (sorted(loot), 19))

    def test_its_counts_are_those_of_the_rows_staged_on_2026_12_31_and_bound_to_both_files(self):
        """Counted by ids.load_ids over the two files: the map's own share is one entry and one guid, its teleporter's.
        Rows staged anew change these numbers and the hashes in one commit."""
        self.assertIs(sets.TABLES["sc"].counted, stonecore.LOAD_FILES)
        self.assertEqual(stonecore.LOAD_COUNTS, {"entries": 31, "guids": 292, "spells": 107})
        self.assertEqual(set(stonecore.LOAD_FILES), {f"{slug}.sql" for slug in stonecore_stim.SLUGS})
        for name, found in stonecore.LOAD_FILES.items():
            self.assertRegex(found, "^[0-9a-f]{64}$", name)

    def judged(self, *runs, items=frozenset(), counts=None):
        boot = gates.Boot(lines=(READY,), errors=())
        found = gates.LoadIds(entries=frozenset({1}), guids=frozenset({2, 3}), spells=frozenset({4}),
                              scripts=frozenset({"instance_stonecore"}))
        with patch.object(stonecore, "LOAD_COUNTS", counts or {}):
            return {g.name: g for g in sets.TABLES["sc"].judge(*runs, {}, (boot,), found, items)}

    def test_its_judge_is_the_stonecore_s_at_the_pinned_counts(self):
        counted = self.judged([], [], [], counts=dict(entries=1, guids=2, spells=1))
        self.assertEqual((tuple(counted), counted["G1"].verdict), (stonecore.ORDER, "pass"))
        for counts in ({}, dict(entries=1, guids=2, spells=2)):
            self.assertEqual(self.judged([], [], [], counts=counts)["G1"].verdict, "no data")

    def test_its_judge_gets_each_set_and_the_items_in_their_places(self):
        t = test_stonecore_judge
        loot = frozenset(i for found in stonecore.LOOT.values() for i in found)
        got = self.judged(t.set_a(), t.set_b(), t.clear_83(), items=loot)
        self.assertEqual({name: got[name].verdict for name in ("G2", "G3", "G10", "C8")},
                         dict.fromkeys(("G2", "G3", "G10", "C8"), "pass"))
        self.assertEqual(self.judged(t.set_a(), t.set_b(), t.clear_83())["C8"].verdict, "fail")

    def test_a_table_takes_s5_s_runs_one_way_and_names_its_items(self):
        t = sets.TABLES["sc"]
        with self.assertRaisesRegex(ValueError, "never both"):
            dataclasses.replace(t, xp_lines=brc.xp_lines)
        with self.assertRaisesRegex(ValueError, "items"):
            dataclasses.replace(t, item_ids=())
        with self.assertRaisesRegex(ValueError, "items"):
            dataclasses.replace(sets.TJS, item_ids=(55792,))
        with self.assertRaisesRegex(ValueError, "A, B and S5"):
            dataclasses.replace(t, specs=t.specs[:2])


class VortexPinnacleTableTest(unittest.TestCase):
    """The Pinnacle's sets (vortex-pinnacle-plan.md, "Dojo gate", registered on 2026-12-24): A at 84/245 on seeds 1 to
    10, B at 82/232 on 11 to 15, and the clear at 83/245 on 16, which its judge calls S6 and the runner S5."""

    def setUp(self):
        self.assertIn("vp", sets.TABLES)
        self.table = sets.TABLES["vp"]

    def test_it_is_registered_with_its_three_sets(self):
        t = self.table
        self.assertEqual([(s.name, s.level, s.ilvl, s.seed, s.total, s.listed) for s in t.specs],
                         [("A", 84, 245, 1, 10, ()), ("B", 82, 232, 11, 5, ()), ("S5", 83, 245, 16, 1, ())])
        self.assertEqual((t.key, t.token, t.overlay, t.tags, t.slugs, t.layers, t.stim_kind),
                         ("vp", "vortex-pinnacle", "dungeon-gate", ("dojo_vp_open", "dojo_vp_mech"),
                          ("vortex-pinnacle", "vortex-pinnacle-creatures"), (), "dojo-vp-stim"))
        self.assertEqual((t.xp_lines, t.s5_runs, t.variants, t.party), (None, True, None, None))
        self.assertIs(t.cleared, vortex_pinnacle.cleared)
        self.assertIs(t.stim_gates, vortex_pinnacle.stimulus_gates)

    def test_its_plan_names_the_dungeon_as_dungeon_clear_does(self):
        self.assertTrue(self.table.specs[2].command(self.table.token, 16).startswith(
            ".dc test plan start vortex-pinnacle total=1 concurrent=1 level=83 ilvl=245 "))

    def test_its_items_are_the_loot_its_judge_reads(self):
        loot = [i for found in vortex_pinnacle.LOOT.values() for i in found]
        self.assertEqual((sorted(self.table.item_ids), len(set(loot))), (sorted(loot), 19))

    def test_the_gates_that_read_no_run_are_the_stimuli_s_own(self):
        """C2 and C3 have a half over the sets."""
        self.assertEqual(set(self.table.runless), {"G1", *vortex_pinnacle.STIM_GATES} - {"C2", "C3"})

    def test_it_asks_the_dojo_world_for_the_map_s_own_rows(self):
        self.assertEqual(self.table.world_rows,
                         (("map_dbc", (("ID", 657),)),
                          ("instance_template", (("map", 657), ("script", "instance_vortex_pinnacle")))))

    def test_nothing_starts_before_its_rows_are_staged_and_counted(self):
        self.assertIs(self.table.counted, vortex_pinnacle.LOAD_FILES)
        self.assertEqual((vortex_pinnacle.LOAD_COUNTS, vortex_pinnacle.LOAD_FILES), ({}, {}))
        self.assertIn("nobody has counted the Vortex Pinnacle's --sql-out files yet",
                      sets._uncounted(SimpleNamespace(), self.table))

    def judged(self, *runs, items=frozenset(), counts=None):
        t = test_vortex_pinnacle_judge
        with patch.object(vortex_pinnacle, "LOAD_COUNTS", counts or {}):
            return {g.name: g for g in self.table.judge(*runs, {}, (t.BOOT,), t.IDS, items)}

    def test_its_judge_is_the_pinnacle_s_at_the_pinned_counts(self):
        """The bosses' three spawn groups are the judge's own, beside the counted guids."""
        whole = dict(entries=100, guids=300, spells=200)
        counted = self.judged([], [], [], counts=whole)
        self.assertEqual((tuple(counted), counted["G1"].verdict), (vortex_pinnacle.ORDER, "pass"))
        for counts in ({}, whole | dict(spells=201)):
            self.assertEqual(self.judged([], [], [], counts=counts)["G1"].verdict, "no data")

    def test_its_judge_gets_each_set_and_the_items_in_their_places(self):
        t = test_vortex_pinnacle_judge
        loot = frozenset(i for found in vortex_pinnacle.LOOT.values() for i in found)
        got = self.judged(t.set_a(), t.set_b(), t.clear_83(), items=loot)
        self.assertEqual({name: got[name].verdict for name in ("G2", "G3", "G10", "C6")},
                         dict.fromkeys(("G2", "G3", "G10", "C6"), "pass"))
        self.assertEqual(self.judged(t.set_a(), t.set_b(), t.clear_83())["C6"].verdict, "fail")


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

    def test_the_items_without_a_row_in_the_dojo_world_are_named(self):
        fake = self.client({"FROM `item_template`": [["55792"], ["55801"]]})
        self.assertEqual(sets.missing_items(self.layout, (55801, 55793, 55792, 55799)), [55793, 55799])
        self.assertEqual(fake.asked, [("SELECT `entry` FROM `item_template` WHERE `entry` IN "
                                       "(55792, 55793, 55799, 55801)", "dojo_world")])

    def test_an_item_id_that_is_no_number_is_refused_before_any_query(self):
        fake = self.client({})
        for wrong in ("55792", True, 0, -1, None):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                sets.missing_items(self.layout, (55792, wrong))
        self.assertEqual(fake.asked, [])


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
            run.assert_called_once_with("layout", sets.BRC, only=("S5", "A"), resume=Path("D"), seeds=None, mode=None,
                                        reason=None)
            self.assertEqual(cli.run(self.parse("--dungeon", "brc", "--judge", "D")), 1)
            rejudge.assert_called_once_with("layout", sets.BRC, Path("D"))

    def test_sets_prints_the_run_s_errors_and_a_run_s_end_that_nobody_knows(self):
        done = dict(ok=False, out="o", gates=[], left={}, paused=None)
        said = {f"     {key}: OSError: disk gone": {key: "OSError: disk gone"}
                for key in ("error", "shutdown_error", "settle_error", "judge_error")}
        said["     its world was not seen down"] = dict(stopped=False)
        said["     how the run ended is not known (no report.json); only --resume can say it"] = dict(
            taken_over=dict(unread="no report.json"))
        for line, fields in said.items():
            for how in ("--judge", "--resume"):
                with self.subTest(line=line, how=how), patch.object(cli, "load", return_value="layout"), \
                        patch.object(sets, "rejudge", return_value=dict(done, **fields)), \
                        patch.object(sets, "run", return_value=dict(done, **fields)), \
                        patch("builtins.print") as printed:
                    self.assertEqual(cli.run(self.parse("--dungeon", "brc", how, "D")), 1)
                    self.assertEqual([call.args[0] for call in printed.call_args_list][1:], [line])

    def test_sets_takes_each_set_s_seed_count(self):
        partial = dict(ok=False, out="o", gates=[dict(name="G1", verdict="partial", detail="d")], left={},
                       paused=None, partial={"A": 5, "B": 2})
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=partial) as run, \
                patch("builtins.print") as printed:
            self.assertEqual(cli.run(self.parse("--dungeon", "brc", "--seeds", "A=5", "--seeds", "B=2")), 1)
        run.assert_called_once_with("layout", sets.BRC, only=None, resume=None, seeds={"A": 5, "B": 2}, mode=None,
                                    reason=None)
        self.assertIn("partial run (A 5, B 2): no gate verdict", printed.call_args_list[0].args[0])

    def test_sets_takes_the_run_s_mode_and_prints_it_on_its_own_line(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None, mode="proof")
        for argv, mode in ((("--mode", "proof"), "proof"), (("--mode", "read"), "read"), ((), None)):
            with self.subTest(argv=argv), patch.object(cli, "load", return_value="layout"), \
                    patch.object(sets, "run", return_value=done) as run, patch("builtins.print") as printed:
                self.assertEqual(cli.run(self.parse("--dungeon", "brc", *argv)), 0)
                run.assert_called_once_with("layout", sets.BRC, only=None, resume=None, seeds=None, mode=mode,
                                            reason=None)
                self.assertEqual([c.args[0] for c in printed.call_args_list],
                                 ["BRC sets: passed (o)", "     mode: proof"])

    def test_sets_prints_the_table_s_limit_and_names_the_build_s_other_folders(self):
        done = dict(ok=True, out="o", gates=[dict(name="G1", verdict="pass", detail="d")], left={}, paused=None,
                    mode="read", limit="set A says nothing", stimuli_report="s2",
                    attempts=[dict(folder="s1", unread="no report.json"), dict(folder="s2", gates={}, failures=[],
                                                                              aborted=[])])
        for report, lines in ((done, ["     limit: set A says nothing",
                                      "     other attempts of this build (report.json): s1"]),
                              (dict(done, limit="", attempts=done["attempts"][1:]), []),
                              (dict(done, limit="", stimuli_report="none found", attempts=[dict(folder="a-sets")]),
                               ["     stimuli: none found", "     other attempts of this build (report.json): a-sets"]),
                              ({k: v for k, v in done.items() if k not in ("limit", "stimuli_report")},  # a judge_error
                               ["     other attempts of this build (report.json): s1, s2"])):
            with self.subTest(lines=lines), patch.object(cli, "load", return_value="layout"), \
                    patch.object(sets, "rejudge", return_value=report), patch("builtins.print") as printed:
                self.assertEqual(cli.run(self.parse("--dungeon", "tjs", "--judge", "D")), 0)
                self.assertEqual([c.args[0] for c in printed.call_args_list],
                                 ["TJS sets: passed (o)", "     mode: read", *lines, "     G1: pass (d)"])

    def test_sets_prints_what_the_guard_voided_and_why_the_sets_stopped_for_it(self):
        done = dict(ok=False, out="o", gates=[], left={"A": 1}, paused=None, void_cap="set A seed 2: 3 void attempts",
                    void_error="guard-void.json: hold 2 names no try",
                    voids=[dict(plan=f"tp-{seed}", set=name, seed=seed, void=void, at="x", state="launched",
                                result=result)
                           for name, seed, void, result in (
                               ("A", 2, "wow", "lost"), ("A", 3, "wow", "crashed"), ("A", 4, "wow", "manual"),
                               ("B", 11, "memory", "clear"), ("B", 12, "wow", "fault"), ("B", 13, "wow", "unread"))])
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=done), patch("builtins.print") as printed:
            self.assertEqual(cli.run(self.parse("--dungeon", "brc")), 1)
        self.assertEqual([c.args[0] for c in printed.call_args_list],
                         ["BRC sets: NOT passed (o)", "     left: A 1",
                          "     void: A 2 lost (wow), A 3 crashed (wow), A 4 manual (wow), B 11 clear (memory), "
                          "B 12 fault (wow), B 13 unread (wow); losses: 3 of 6",
                          "     set A seed 2: 3 void attempts", "     guard-void.json: hold 2 names no try"])

    def test_sets_takes_a_reason_with_a_resume_and_prints_each_world_that_ended_by_itself(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None, world_ended=[
            dict(when="under set A seed 2", log="s1/Server.log", reason="a stack overflow"),
            dict(when="after set B seed 11", log="s2/Server.log"),
            dict(when="after set B seed 12", log="s3/Server.log", hung=True)])
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=done) as run, patch("builtins.print") as printed:
            self.assertEqual(cli.run(self.parse("--dungeon", "brc", "--resume", "D", "--reason", "a stack overflow")),
                             0)
        run.assert_called_once_with("layout", sets.BRC, only=None, resume=Path("D"), seeds=None, mode=None,
                                    reason="a stack overflow")
        self.assertEqual([call.args[0] for call in printed.call_args_list], [
            "BRC sets: passed (o)",
            "     the world ended by itself under set A seed 2: a stack overflow (s1/Server.log)",
            "     the world ended by itself after set B seed 11: no reason yet (s2/Server.log)",
            "     the server stopped answering after set B seed 12: no reason yet (s3/Server.log)"])

    def test_sets_prints_each_earlier_run_whose_world_ended_by_itself(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None, mode="read", earlier_ends=[
            dict(folder="f1", when="under set A seed 2", at="2026-12-30 14:00:00"),
            dict(folder="f2", when="after set B seed 11", at="2026-12-30 15:00:00", reason="a loose cable"),
            dict(folder="f3", when="after set B seed 12", at="2026-12-30 16:00:00", hung=True)])
        with patch.object(cli, "load", return_value="layout"), patch.object(sets, "run", return_value=done), \
                patch("builtins.print") as printed:
            self.assertEqual(cli.run(self.parse("--dungeon", "brc")), 0)
        self.assertEqual([call.args[0] for call in printed.call_args_list], [
            "BRC sets: passed (o)",
            "     an earlier run's world ended by itself: f1, under set A seed 2, 2026-12-30 14:00:00: no reason yet",
            "     an earlier run's world ended by itself: f2, after set B seed 11, 2026-12-30 15:00:00: a loose cable",
            "     an earlier run's server stopped answering: f3, after set B seed 12, 2026-12-30 16:00:00: no reason yet",
            "     mode: read"])

    def test_a_reason_without_a_resume_is_refused(self):
        """A judgment runs nothing, so it would drop the reason unread."""
        for argv in ((), ("--judge", "D")):
            with self.subTest(argv=argv), patch.object(cli, "load", return_value="layout"), \
                    patch.object(sets, "run") as run, patch.object(sets, "rejudge") as rejudge, \
                    patch("sys.stderr", new_callable=io.StringIO) as said:
                self.assertEqual(cli.run(self.parse("--dungeon", "brc", "--reason", "why", *argv)), 1)
            self.assertIn("--reason goes with --resume", said.getvalue())
            self.assertFalse(run.called or rejudge.called)

    def test_an_unknown_mode_or_one_beside_judge_or_seeds_is_refused_by_the_parser(self):
        for argv in (("--mode", "prove"), ("--mode", "proof", "--judge", "D"), ("--mode", "proof", "--seeds", "A=1")):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), patch("sys.stderr"):
                self.parse("--dungeon", "brc", *argv)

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
            run.assert_called_once_with("layout", sets.TOTT, only=("S5",), resume=None, seeds=None, mode=None,
                                        reason=None)
            self.assertEqual(cli.run(self.parse("--dungeon", "tott", "--judge", "D")), 0)
            rejudge.assert_called_once_with("layout", sets.TOTT, Path("D"))

    def test_sets_takes_tjs_s_table(self):
        done = dict(ok=True, out="o", gates=[], left={}, paused=None)
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(sets, "run", return_value=done) as run:
            self.assertEqual(cli.run(self.parse("--dungeon", "tjs", "--only", "B")), 0)
            run.assert_called_once_with("layout", sets.TJS, only=("B",), resume=None, seeds=None, mode=None,
                                        reason=None)

    def test_unknown_dungeons_and_sets_are_refused_by_the_parser(self):
        for argv in (("--dungeon", "nowhere"), ("--dungeon", "brc", "--only", "C"), ()):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                self.parse(*argv)


if __name__ == "__main__":
    unittest.main()
