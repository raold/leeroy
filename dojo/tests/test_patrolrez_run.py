"""`realm patrolrez`: the scenarios' session on a fake realm, behind the seams `realm sets` uses. The runner's own
run_one, sessions, guard file and judge are the real ones. No server, database or model runs."""

import argparse
import contextlib
import io
import json
import re
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_falls
import test_patrolrez as lines_of
from leeroy_dojo.realm import cli, falls, patrolrez_run, sets
from leeroy_dojo.realm.layout import LayoutError
from test_realm import note_text, running_worlds

KEY, IN_ENV = "DungeonClear.TestRun.PauseGraceS", "AC_DUNGEON_CLEAR_TEST_RUN_PAUSE_GRACE_S"
HOUR = 3600000


def built(name):
    """What a run runs on, as basis.read has it, with `name` for the build's commit and its Python's."""
    return dict(revisions=dict(source=name), judge=name, rows_sha256="r")


class Clock:
    def __init__(self):
        self.now, self.on_sleep = 1_700_000_000.0, lambda: None

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        self.now += seconds
        self.on_sleep()

    def strftime(self, form, at=None):
        return time.strftime(form, at or time.localtime(self.now))


HELD = ("[DC:Shamana] self_res: held reason=disc discs=3 respawn=0 margin=-9.1 evading=0 inCombat=0 engaged=0 "
        "latched=0")


def moved(line, instance, by):
    """A line of the judge's tests, in another instance and `by` ms later on the wall clock."""
    line = re.sub(r"\binstance=12\b", f"instance={instance}", line)
    return re.sub(r"unix_ms=(\d+)", lambda m: f"unix_ms={int(m.group(1)) + by}", line)


class FakeRealm:
    """dungeon-clear and mod-dojo over RA. `plays[case]` says what each attempt at it does, "pass" once they run out:
    fail (a contact before the raise), setup (the case can't be set up), gaveup (the party wipes), gone (it leaves
    and dungeon-clear ends the run), unknown (an end nobody knows), crash (the world goes down under the run),
    diestop (it goes down at the runner's stop), after (it goes down once the record is written), norecord, nofail (a
    fail without a record), noend (a fail whose plan never writes its END), regroup (the party starts again at the
    entrance, a pass of R1 to R3 without a raise), refused (the command's answer), text (it answers something else) and launch (the plan ends without a run). A world's first
    plan is the read-back: `plays["read-back"]` says launch, norecord, after or diestop of it. `lost` start
    commands get no answer, although they are carried out; `deaf` ones, by their number, are not even that. A case
    takes two polls; a run that ends by itself writes its record a poll later, and its last line and the plan's END
    one after that.
    The control's two members die two polls after each start, and the watch's lines come a poll later: every one with
    "pass", none of the second member's with "blind". "unkilled" fails the second kill, "gone" ends the run after the
    first and "cut" after the second."""

    PARTY = ("Tanka (bear pve tank", "Priesta (holy pve heal", "Magea (fire pve dps", "Shamana (ele pve dps",
             "Knighta (frost pve dps")

    def __init__(self, test):
        self.test, self.plays, self.lost, self.deaf, self.starts = test, {}, 0, (), 0
        self.sent, self.plans, self.instance = [], {}, 0
        self.grace, self.fresh = [], False  # the pause limit of each world, and whether it has had no plan yet
        self.members = 5  # of the party in the log
        self.said = None  # the pause limit the records name, if not the world's

    def dc(self, text):
        self.test.log("DungeonClear.log", self.test.clock.strftime("%Y-%m-%d %H:%M:%S ") + text)

    def command(self, text):
        if text == "server info":  # world.start's
            return "up"
        self.sent.append(text)
        if text.startswith(".dc test plan start "):
            return self.start(text)
        if text.startswith(".dc test plan stop "):
            plan = text.split()[-1]
            play = self.plans[plan]["play"]
            if play == "diestop":
                self.test.running = False
                raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
            if not self.plans[plan]["over"]:
                self.end(plan, result="aborted", failReason=lines_of.STOPPED)
            self.test.running = play != "after"
            return f"stopping {plan}"
        if text.startswith("dojo patrolrez start "):
            return self.scenario(*text.split()[3:])
        if text.startswith("dojo killat start "):
            return self.kill(*text.split()[3:])
        if text == "dojo patrolrez stop":
            return "dojo patrolrez: stopped"
        return "There is no such command"

    def start(self, text):
        fields = dict(word.split("=") for word in text.split()[5:])
        plan = f"tp-{len(self.plans) + 1}"
        self.plans[plan] = p = dict(over=False, ending=False, case=None, play=None, seed=int(fields["seed"]))
        if self.fresh:
            p["play"] = (self.plays.get("read-back") or ["pass"]).pop(0)
        elif self.plays.get("launch"):
            self.plays["launch"] -= 1
            p["play"] = "launch"
        self.fresh = False
        if p["play"] == "launch":
            p["over"] = True
            self.dc(f"TESTPLAN END {plan} result=aborted runs=0/1 ok=0 fail=0 duration=0s")
        else:
            self.instance += 1
            p["instance"] = self.instance
            self.dc(f"TESTPLAN {plan} launched tr-{plan} brc (1/1)")
            for member in self.PARTY[:self.members]:
                self.dc(f"TESTRUN tr-{plan} provisioned {member}, level 82, gear <= ilvl 245 quality rare)")
            self.dc(f"TESTRUN tr-{plan} running: instance {self.instance} with 5 bosses/objectives")
        return (f"Test plan started: {plan} {text.split()[4]} total=1 concurrent=1 gear=ilvl245 "
                f"seedBase={fields['seed']}")

    def scenario(self, instance, case):
        [plan] = [name for name, p in self.plans.items() if not p["over"]]
        p = self.plans[plan]
        self.test.assertEqual(int(instance), p["instance"])
        self.hears()
        if p["case"] is not None:
            return "dojo patrolrez: busy"
        p["play"] = (self.plays.get(case) or ["pass"]).pop(0)
        if p["play"] == "refused":
            return "dojo patrolrez: no such instance"
        if p["play"] == "text":
            return "Tanka is not in the mood"
        p["case"] = case
        self.test.log("Server.log", moved(lines_of.step("waiting", -20000, case=case), p["instance"],
                                          HOUR * p["instance"]))
        self.answers()
        return "dojo patrolrez: started"

    def hears(self):
        self.starts += 1
        if self.starts in self.deaf:
            raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")

    def answers(self):
        if self.lost:
            self.lost -= 1
            raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")

    def kill(self, instance, name, *spot):
        [plan] = [name for name, p in self.plans.items() if not p["over"]]
        p = self.plans[plan]
        self.test.assertEqual(int(instance), p["instance"])
        self.hears()
        if p["case"] is None:
            p["case"], p["kills"], p["play"] = "control", [], (self.plays.get("control") or ["pass"]).pop(0)
        if any(kill["polls"] < 2 for kill in p["kills"]):
            return "dojo killat: busy"
        if name in [kill["name"] for kill in p["kills"]]:
            return "dojo killat: dead"
        p["kills"].append(dict(polls=0, name=name, who=dict(player=(201, 203)[len(p["kills"])], instance=p["instance"],
                                                            z=f"{float(spot[2]):.2f}")))
        self.test.log("Server.log", test_falls.killat("placing", **p["kills"][-1]["who"]))
        self.answers()
        return "dojo killat: started"

    def killing(self, plan, p):
        """The control's lines, a poll at a time: a strike, then what the watch says of the dead."""
        for at, kill in enumerate(p["kills"]):
            kill["polls"] += 1
            who = kill["who"]
            if kill["polls"] == 2:
                bad = p["play"] == "unkilled" and at
                self.test.log("Server.log", *(test_falls.killat(state, **who) for state in (
                    ("failed",) if bad else ("strike", "struck"))))
                if p["play"] == ("cut" if at else "gone"):
                    self.end(plan, result="disabled", failReason="run disabled: Magea died")
            elif kill["polls"] == 3 and not (at and p["play"] == "blind"):
                self.test.log("Server.log", test_falls.under("-489.10", dead=1, **who),
                              *([] if at else [test_falls.fell(dead=1, **who)]))

    def written(self, p):
        """The case's lines, its regroups, and the record's end if the run ended by itself."""
        case, play, once = p["case"], p["play"], []
        ended = {"gaveup": dict(result="wipe", failReason="party wiped out of combat"),
                 "gone": dict(result="disabled",
                              failReason="run disabled: Left the dungeon \u2014 dungeon clear disabled."),
                 "unknown": dict(result="aborted", failReason="leader tank vanished")}.get(play)
        if play == "setup":
            return [lines_of.step("failed", 9000, "boss_pulled", case=case)], [], [], None
        if case == "R4":
            made = lines_of.RegroupTest().case()
            dc = lines_of.joins([lines_of.regrouped(39500), lines_of.contact(200000)])
            once = [dict(t=100, entry=39665, name="Rom'ogg Bonecrusher")]
        elif case == "H":
            made, dc = lines_of.Case("H", dead=lines_of.SHAMAN), [lines_of.dc(1000, HELD)]
        else:
            made, dc = lines_of.Case(case), []
        if play == "regroup":
            made = lines_of.Case(case, more=lambda player, s: dict(at=lines_of.ENTRANCE) if s >= 60 else {})
            dc, once = [lines_of.regrouped(59500)], [dict(t=60, entry=39665, name="Rom'ogg Bonecrusher")]
        if play in ("fail", "nofail", "noend"):
            dc = [*dc, lines_of.contact(5000)]
        if ended:
            made, dc, once = lines_of.Case(case, up=None, seconds=90, end=("done", "party_gone"),
                                           dead=lines_of.SHAMAN if case == "H" else lines_of.TANK), [], []
        return made.lines[1:], dc, once, ended  # the first one came with the start

    def tick(self):
        for plan, p in self.plans.items():
            if p["ending"] and self.test.running:
                p["ending"] = False
                self.test.log("Server.log", *p.pop("last", []))
                self.dc(f"TESTPLAN END {plan} result=completed runs=1/1 ok=1 fail=0 duration=60s")
            if p["over"] or p["case"] is None:
                continue
            if p["case"] == "control":
                self.killing(plan, p)
                continue
            p["polls"] = p.get("polls", 0) + 1
            if p["polls"] == 2:
                self.play(plan, p)
            elif p["polls"] == 3 and p["ended"]:
                self.end(plan, **p["ended"])

    def play(self, plan, p):
        by = HOUR * p["instance"]
        made, dc, p["regroups"], p["ended"] = self.written(p)
        made = [moved(line, p["instance"], by) for line in made]
        if p["ended"] and p["play"] != "gone":  # a party that left is missed before dungeon-clear ends its run
            made, p["last"] = made[:-1], made[-1:]
        self.test.log("Server.log", *made)
        for line in dc:
            at = time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S")) + by / 1000
            self.test.log("DungeonClear.log", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at)) + line[19:])
        if p["play"] == "crash":
            p["over"], self.test.running = True, False

    def end(self, plan, **fields):
        p = self.plans[plan]
        p["over"], p["ending"] = True, p["play"] != "noend"
        found = lines_of.record(planId=plan, runId=f"tr-{plan}", instanceId=p["instance"], compSeed=p["seed"], level=82,
                                gearIlvl=245, gearQuality=4, regroups=p.get("regroups") or [],
                                settings=dict(restManaPct=65, restHealthPct=0, smartRest=False),
                                watchdog=dict(pauseGraceS=self.said or self.grace[-1]), **fields)
        if p["play"] not in ("norecord", "nofail"):
            with (self.test.runtime / "dc_testruns.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(found) + "\n")


class SessionTest(unittest.TestCase):
    stillborn = False  # the world ends while it starts

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        for name in ("build", "data/sql", "data/runs", "logs", "runtime", "configs/modules"):
            (root / name).mkdir(parents=True)
        self.runtime, self.logs = root / "runtime", root / "logs"
        self.conf = root / "configs/modules/mod_dungeon_clear.conf"
        self.conf.write_text(f"# its own limit\n{KEY} = 60\n", encoding="utf-8")
        (root / "configs/modules/mod_leeroy.conf").write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        (root / "configs/modules/playerbots.conf").write_text("Playerbots.Enabled = 1\n", encoding="utf-8")
        (root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 90\n", encoding="utf-8")
        for slug in sets.BRC.slugs:
            (root / "data/sql" / f"{slug}.sql").write_text(
                "INSERT INTO `creature` (`guid`, `id1`) VALUES (1, 39665);\n", encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay="dungeon-gate", configs=root / "configs", data=root / "data",
                                      logs=self.logs, runtime=self.runtime, roots=dict(build=str(root / "build")),
                                      server=SimpleNamespace(root_cnf="x"), schemas={}, run_dir=root / "run",
                                      ports=dict(ra=1), tmp=root)
        self.layout.run_dir.mkdir()
        self.running, self.stuck, self.source, self.owner = False, False, built("abc"), []
        self.files = []  # the realm's file as the preflight finds it, once for each look
        self.clock, self.realm = Clock(), FakeRealm(self)
        self.clock.on_sleep = self.realm.tick
        for target, name, stub in (
                (sets.world, "running", lambda _: self.running), (sets.world, "preflight_report", self.looked_at),
                (sets.world, "_require_mysql", lambda _: None), (sets.world, "_ports_free", lambda _: None),
                (sets.world, "link_exe_configs", lambda *_, **__: None), (sets.world, "worldserver_args", lambda _: ["x"]),
                (sets.world.fggame, "watch", lambda *_: None), (sets.mysql, "spawn_detached", self.spawn),
                (sets.mysql, "port_listening", lambda _: self.running), (sets.mysql, "pid_alive", lambda *_: self.running),
                (sets.world, "stop", self.stop), (sets.world, "ra", self.ra),
                (sets.mysql, "verify_identity", lambda *_: None), (sets.mysql, "Client", lambda *_: None),
                (sets.basis, "read", lambda _: (self.source, {})), (sets.basis, "rows", lambda _: {}),
                (sets.gear, "worn", lambda *_: dict(average=238.0, lowest=236.0, looted=0, above=0, members=[])),
                (sets.offline, "retain_runtime_logs", self.keep_logs),
                (sets.presence, "owner_offline", self.owner_offline),
                (sets.provision, "ensure_accounts", lambda *_, **__: {}),
                (sets, "pool_counts", lambda _: {c: 3 for c in sets.CLASSES}),
                (sets, "refuse_unloaded", lambda *_: None)):
            patch.object(target, name, side_effect=stub).start()
        patch.object(sets, "time", self.clock).start()
        patch.object(patrolrez_run, "time", self.clock).start()
        self.addCleanup(patch.stopall)

    def log(self, name, *lines):
        with (self.logs / name).open("a", encoding="utf-8") as f:
            f.writelines(line + "\n" for line in lines)

    def limit(self):
        return self.conf.read_text(encoding="utf-8").split("=")[-1].strip()

    def looked_at(self, layout):
        """What preflight.ps1 says of the pause limit in the realm's file; test_preflight.py has the real one read it."""
        self.files.append(self.conf.read_text(encoding="utf-8"))
        wrong = [] if self.limit() == "60" else [dict(status="FAIL", check="rest", detail=f"{KEY} is '{self.limit()}'")]
        return len(wrong), dict(ok=not wrong, checks=wrong)

    def spawn(self, args, cwd, stdout, env):
        """The world's start: the core takes a setting from its environment before its files."""
        self.realm.grace.append(int(env.get(IN_ENV, self.limit())))
        self.running, self.realm.fresh = not self.stillborn, True
        for plan in self.realm.plans.values():
            plan["over"], plan["ending"] = True, False
        for name in ("Server.log", "Errors.log"):
            (self.logs / name).write_text("", encoding="utf-8")
        self.log("Server.log", "WORLD: World Initialized In 0 Minutes 41 Seconds")
        return 4242

    def stop(self, layout, log=print):
        if self.stuck:
            raise RuntimeError("the world does not stop")
        self.running = False

    def owner_offline(self, *_, **__):
        said = self.owner.pop(0) if self.owner else None
        return said() if callable(said) else said

    def keep_logs(self, layout, out, started_at):
        kept = [name for name in ("Server.log", "DungeonClear.log") if (self.logs / name).is_file()]
        for name in kept:
            (Path(out) / name).write_bytes((self.logs / name).read_bytes())
        return dict.fromkeys(kept, "sha")

    @contextlib.contextmanager
    def ra(self, layout):
        if not self.running:
            raise ConnectionRefusedError(10061, "No connection could be made")
        yield self.realm

    def scenarios(self, **kw):
        self.clock.now += 5  # a folder of its own second
        return patrolrez_run.run(self.layout, log=lambda _: None, **kw)

    def cases(self, report):
        return [(a["case"], a["verdict"]) for a in report["attempts"]]

    def dressed(self, wears):
        """gear.worn for a session: right for its first run, the read-back, and `wears` from then on."""
        runs = []

        def worn(*args):
            runs.append(args)
            return wears(*args) if len(runs) > 1 else dict(average=238.0, lowest=236.0, looted=0, above=0, members=[])
        return patch.object(sets.gear, "worn", side_effect=worn)

    def started(self):
        return [text.split()[-1] for text in self.realm.sent if text.startswith("dojo patrolrez start ")]


class RunTest(SessionTest):
    def test_every_case_once_in_order_in_one_world_with_the_longer_pause(self):
        report = self.scenarios()
        self.assertEqual(self.cases(report), [(case, "pass") for case in ("control", "H", "R1", "R2", "R3", "R4")],
                         report)
        self.assertEqual(self.started(), ["H", "R1", "R2", "R3", "R4"])
        self.assertEqual((self.realm.grace, self.running), ([300], False))
        self.assertTrue(report["ok"], report)

    def test_only_all_six_cases_make_a_passed_gate(self):
        """Review I-4: one passed case of six said "passed"."""
        report = self.scenarios(only=("R1",))
        self.assertEqual((self.cases(report), report["ok"]), ([("R1", "pass")], False))
        said = patrolrez_run.text(report)
        self.assertNotIn("passed", said.splitlines()[0].replace("NOT passed", ""))
        for case in ("control", "H", "R2", "R3", "R4"):
            self.assertIn(f"  {case}: not run", said)
        report = self.scenarios()  # the others, in a session of their own
        self.assertEqual(([case for case, _ in self.cases(report)], report["ok"]),
                         (["control", "H", "R2", "R3", "R4"], True))
        self.assertTrue(patrolrez_run.text(report).startswith("Patrol scenarios: passed"))

    def test_one_of_the_three_has_to_end_by_a_raise_from_outside(self):
        """PM, 2026-12-31: three regroups show nothing of dungeon-clear 0047, so the PM decides."""
        three = ("R1", "R2", "R3")
        self.realm.plays = {case: ["regroup"] for case in three}
        report = self.scenarios()
        self.assertEqual({v["verdict"] for v in report["cases"].values()}, {"pass"}, report)
        self.assertEqual((report["not_run"], report["ok"], report.get("raised")), ([], False, []))
        said = patrolrez_run.text(report)
        self.assertTrue(said.startswith("Patrol scenarios: NOT passed"), said)
        self.assertIn("  no raise from outside in R1, R2 and R3, so nothing is known of dungeon-clear 0047", said)

    def test_a_raise_of_an_earlier_session_counts(self):
        self.scenarios(only=("R1",))
        self.realm.plays = {case: ["regroup"] for case in ("R2", "R3")}
        report = self.scenarios()
        self.assertEqual((report["ok"], report.get("raised")), (True, ["R1"]), report)
        self.assertIn("  a raise from outside in R1", patrolrez_run.text(report))

    def test_only_a_pass_counts_as_a_raise(self):
        """A world that went down behind a good raise leaves no data."""
        case = lines_of.Case()
        got = lines_of.judge("R1", case.lines, (), lines_of.record(), world_gone=True)
        self.assertEqual((got.verdict, got.crashed, got.raised), ("no data", True, True))
        for verdict, wanted in ((got.verdict, []), ("fail", []), ("pass", ["R1"])):
            self.assertEqual(patrolrez_run._raised([dict(case="R1", verdict=verdict, raised=got.raised)]), wanted)

    def test_a_raise_on_other_rows_does_not_count(self):
        """As its pass doesn't."""
        self.scenarios(only=("R1",))
        self.source = built("abc") | dict(rows_sha256="another")
        self.realm.plays = {case: ["regroup"] for case in ("R1", "R2", "R3")}
        report = self.scenarios()
        self.assertEqual((report["ok"], report.get("raised")), (False, []), report)

    def test_the_report_says_whether_a_used_self_res_was_ever_written(self):
        """Review I-6: "never used inside" is a zero."""
        said = patrolrez_run.text(self.scenarios(only=("H",)))
        self.assertIn("no line of a used self-res in this build", said)
        self.realm.dc = lambda text, dc=self.realm.dc: dc(
            text.replace("provisioned Tanka", "[DC:Shamana] self_res: used discs=3 | provisioned Tanka"))
        said = patrolrez_run.text(self.scenarios(only=("R1",)))
        self.assertRegex(said, r"[1-9]\d* lines of a used self-res in this build")

    def test_a_plan_cut_off_before_its_run_is_in_the_report(self):
        """Review minor 3."""
        def torn():
            self.realm.tick()
            if len(self.realm.plans) > 1:
                raise OSError("the disk is full")
        self.clock.on_sleep, self.realm.plays = torn, {"launch": 1}
        report = self.scenarios(only=("R1",))
        self.assertEqual(self.cases(report), [("R1", "no data")])
        self.assertIn("before its run", report["attempts"][0]["detail"])

    def test_the_run_is_the_registered_one(self):
        self.scenarios(only=("R1",))
        self.assertEqual(self.realm.sent[0], ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 "
                                                 "quality=epic seed=1")

    def test_why_a_run_was_ended_is_kept_before_its_plan_is_stopped(self):
        """#815's review, I2: a runner that dies in the stop must not leave a run that looks like a crash."""
        command, kept = self.realm.command, []

        def on_stop(text):
            if text.startswith(".dc test plan stop "):
                [out] = [d for d in (self.root / "data/runs").iterdir() if "-patrolrez-" in d.name]
                kept.append(json.loads((out / "state.json").read_text(encoding="utf-8"))["runs"][-1].get("ended"))
            return command(text)
        self.realm.command = on_stop
        report = self.scenarios(only=("R1",))
        self.assertEqual(kept, ["its record is enough", "R1 is over"])
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["runs"][-1]["ended"], "R1 is over")

    def test_a_line_the_hook_cannot_read_ends_the_world_with_its_plan(self):
        with patch.object(patrolrez_run, "_case_over", side_effect=ValueError("torn line")):
            report = self.scenarios(only=("R1",))
        self.assertIn("torn line", report["error"])
        self.assertEqual((self.running, report["ok"]), (False, False))

    def test_its_folder_is_no_set_and_no_stimulus_and_the_guard_can_read_it(self):
        out = Path(self.scenarios(only=("R1",))["out"])
        self.assertRegex(out.name, r"^\d{8}_\d{6}-patrolrez-")
        self.assertEqual(sorted(p.name for p in out.glob("*report.json")), ["patrolrez-report.json"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["kind"], "dojo-patrolrez")
        self.assertEqual({(r["set"], r["seed"], r["plan"]) for r in state["runs"]},
                         {("read-back", 1, "tp-1"), ("R1", 1, "tp-2")})
        self.assertIsNone(state["inflight"])

    def test_a_case_that_is_over_is_stopped_and_a_party_that_left_is_not(self):
        for play, stops in (("pass", 1), ("setup", 1), ("gone", 0), ("gaveup", 0)):
            with self.subTest(play):
                self.realm.sent.clear()
                begun = self.clock.now
                self.source = built(play)
                self.realm.plays = {"R1": [play]}
                self.scenarios(only=("R1",))
                begins = next(i for i, text in enumerate(self.realm.sent) if text.startswith("dojo patrolrez start "))
                first = self.realm.sent[begins:self.realm.sent.index("dojo patrolrez stop", begins)]
                self.assertEqual(sum(text.startswith(".dc test plan stop") for text in first), stops)
                self.assertLess(self.clock.now - begun, sets.HARD_CAP_S)

    def test_a_failed_case_is_final_and_the_others_still_run(self):
        self.realm.plays = {"R1": ["fail"]}
        report = self.scenarios()
        self.assertEqual(self.cases(report), [("control", "pass"), ("H", "pass"), ("R1", "fail"), ("R2", "pass"),
                                              ("R3", "pass"), ("R4", "pass")])
        self.assertFalse(report["ok"])
        self.assertEqual(self.realm.grace, [300])

    def test_a_fail_beats_a_pass(self):
        seen = [dict(case="R1", verdict=v) for v in ("pass", "fail", "no data")]
        self.assertEqual(patrolrez_run._verdicts(seen), {"R1": dict(verdict="fail", attempts=3)})

    def test_dungeon_clear_giving_up_is_a_fail(self):
        for play in ("gaveup", "gone"):
            with self.subTest(play):
                self.source = built(play)
                self.realm.plays = {"R2": [play]}
                self.assertEqual(self.cases(self.scenarios(only=("R2",))), [("R2", "fail")])

    def test_no_data_runs_again_and_twice_in_a_row_stops(self):
        self.realm.plays = {"R1": ["setup"]}
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "no data"), ("R1", "pass")])
        self.source = built("other")
        self.realm.plays = {"R1": ["setup", "setup"]}
        report = self.scenarios(only=("R1", "R2"))
        self.assertEqual(self.cases(report), [("R1", "no data"), ("R1", "no data")])
        self.assertIn("R1: no data 2 times in a row", report["error"])

    def test_a_server_that_takes_no_plan_is_an_error_and_no_attempt(self):
        with patch.object(self.realm, "start", return_value="No such dungeon"):
            report = self.scenarios(only=("R1",))
        self.assertIn("no plan started", report["error"])
        self.assertEqual((self.cases(report), report["ok"]), ([], False))

    def test_a_plan_without_a_run_is_no_data_too(self):
        self.realm.plays = {"launch": 1}
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "no data"), ("R1", "pass")])

    def test_a_start_that_is_refused_is_no_data_with_its_reason(self):
        self.realm.plays = {"R1": ["refused"]}
        report = self.scenarios(only=("R1",))
        self.assertEqual(self.cases(report), [("R1", "no data"), ("R1", "pass")])
        self.assertIn("no such instance", report["attempts"][0]["detail"])

    def test_a_start_whose_answer_is_lost_did_start(self):
        self.realm.lost = 1
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "pass")])
        self.assertEqual(self.started(), ["R1"])

    def test_an_answer_of_another_kind_is_counted_and_never_printed(self):
        self.realm.plays = {"R1": ["text"]}
        report = self.scenarios(only=("R1",))
        self.assertIn("an unexpected answer (24 chars)", report["attempts"][0]["detail"])
        self.assertNotIn("mood", json.dumps(report))

    def test_a_start_nobody_heard_is_made_again(self):
        self.realm.deaf = (1,)
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "pass")])
        self.assertEqual(self.started(), ["R1", "R1"])

    def test_two_starts_without_an_answer_end_the_session(self):
        self.realm.deaf = (1, 2)
        report = self.scenarios(only=("R1", "R2"))
        self.assertEqual((self.started(), report["ok"], self.running), (["R1", "R1"], False, False))
        self.assertIn("error", report)
        self.assertNotIn("by itself", report["error"])

    def test_an_end_nobody_knows_stops_everything(self):
        for play in ("unknown", "norecord"):
            with self.subTest(play):
                self.source = built(play)
                self.realm.plays = {"R1": [play]}
                report = self.scenarios()
                self.assertEqual(self.cases(report), [("control", "pass"), ("H", "pass"), ("R1", "no data")])
                self.assertIn("R1: a person looks at it first", report["error"])
                self.assertFalse(report["ok"])

    def test_a_run_in_the_wrong_gear_is_no_data_for_a_person_whatever_it_showed(self):
        """The sets rule such a run out as well: neither its pass nor its fail is one."""
        def unread():
            raise sets.gear.Unread("1 of its 5 characters still online")
        blue = dict(average=196.0, lowest=193.0)
        for play, worn, why in (("pass", blue, "196"), ("fail", blue, "196"), ("pass", unread, "still online")):
            with self.subTest(play=play, why=why):
                self.setUp()
                self.realm.plays = {"R1": [play]}
                wears = (lambda *_: unread()) if worn is unread else (
                    lambda *_, worn=worn: dict(worn, looted=0, above=0, members=[]))
                with self.dressed(wears):
                    report = self.scenarios(only=("R1", "R2"))
                self.assertEqual(self.cases(report), [("R1", "no data")])
                self.assertIn(why, report["attempts"][0]["detail"])
                self.assertIn("R1: a person looks at it first", report.get("error", "no error"))

    def test_a_run_in_the_wrong_gear_whose_world_is_gone_is_a_crash_and_no_fail(self):
        self.realm.plays = {"R1": ["after"]}

        def unread(*_):
            raise sets.gear.Unread("1 of its 5 characters still online")
        with self.dressed(unread):
            report = self.scenarios(only=("R1",))
        self.assertEqual(self.cases(report), [("R1", "no data")])
        self.assertTrue(report["attempts"][0]["crashed"])
        self.assertIn("the world ended by itself after R1", report.get("error", "no error"))

    def test_the_owner_coming_online_pauses_it(self):
        for asked, ran in ((1, []), (2, []), (3, [("control", "pass")])):  # before its start, after its proof, after a case
            with self.subTest(asked):
                self.setUp()
                self.owner = [None] * (asked - 1) + ["the owner is online"]
                report = self.scenarios()
                self.assertEqual((self.cases(report), report["paused"]), (ran, "the owner is online"))
                self.assertNotIn("error", report)
                self.assertEqual((len(self.realm.grace), self.running), (min(asked - 1, 1), False))


class ControlTest(SessionTest):
    """The fall watch's proof: two members killed in one run, where a wrong order once led and 15 yd under the room."""

    def killed(self):
        return [text.split()[4:] for text in self.realm.sent if text.startswith("dojo killat start ")]

    def test_two_damage_dealers_die_at_the_registered_spots(self):
        report = self.scenarios(only=("control",))
        self.assertEqual(self.cases(report), [("control", "pass")], report)
        self.assertEqual(self.killed(), [["Magea", *map(str, falls.CONTROL_SPOT)],
                                         ["Knighta", *map(str, falls.CONTROL_HIGH)]])
        self.assertEqual(self.started(), [])

    def test_a_watch_that_missed_one_of_them_is_a_fail_and_final(self):
        self.realm.plays = {"control": ["blind"]}
        report = self.scenarios(only=("control", "R1"))
        self.assertEqual(self.cases(report), [("control", "fail"), ("R1", "pass")])
        self.assertIn("15 yd under the room", report["attempts"][0]["detail"])
        self.assertFalse(report["ok"])

    def test_a_kill_that_did_not_happen_is_no_data(self):
        for play, missing in (("unkilled", "no member was killed 15 yd under the room"),
                              ("gone", "no member was killed 15 yd under the room"),
                              ("cut", "no counted dojo_under line of the member killed 15 yd under the room")):
            with self.subTest(play):
                self.source = built(play)
                self.realm.plays = {"control": [play]}
                begun = self.clock.now
                report = self.scenarios(only=("control",))
                self.assertEqual(self.cases(report), [("control", "no data"), ("control", "pass")])
                self.assertIn(missing, report["attempts"][0]["detail"])
                self.assertLess(self.clock.now - begun, sets.HARD_CAP_S)

    def test_a_log_without_two_damage_dealers_starts_no_kill(self):
        self.realm.members = 3
        report = self.scenarios(only=("control",))
        self.assertEqual((self.cases(report), self.killed()), ([("control", "no data")] * 2, []))
        self.assertIn("1 damage dealers", report["attempts"][0]["detail"])

    def test_a_kill_whose_answer_is_lost_did_start(self):
        self.realm.lost = 1
        self.assertEqual(self.cases(self.scenarios(only=("control",))), [("control", "pass")])
        self.assertEqual([name for name, *_ in self.killed()], ["Magea", "Knighta"])

    def test_one_unheard_start_at_each_kill_is_not_two_in_a_row(self):
        self.realm.deaf = (1, 3)
        self.assertEqual(self.cases(self.scenarios(only=("control",))), [("control", "pass")])
        self.assertEqual([name for name, *_ in self.killed()], ["Magea", "Magea", "Knighta", "Knighta"])

    def test_a_run_without_a_record_goes_to_a_person(self):
        self.realm.plays = {"control": ["norecord"]}
        report = self.scenarios()
        self.assertEqual(self.cases(report), [("control", "no data")])
        self.assertIn("control: a person looks at it first", report["error"])

    def test_a_world_that_ends_under_it_is_a_crash(self):
        def poll():
            self.realm.tick()
            self.running = self.running and not self.killed()
        self.clock.on_sleep = poll
        report = self.scenarios(only=("control",))
        self.assertEqual((self.cases(report), report["attempts"][0]["crashed"]), ([("control", "no data")], True))
        self.assertIn("the world ended by itself", report["error"])


class CrashTest(SessionTest):
    def guard(self, after, text=None):
        """The guard's file names the first scenario's plan, `after` seconds after the world went down."""
        void = dict(format=1, void=[dict(hold=1, instance="x", reason="wow", at="now", tries=[
            dict(plan="tp-2", set="R1", seed=1, state="launched")])], unreadable=[])
        begun = []

        def poll():
            self.realm.tick()
            if self.running or not self.realm.plans or begun and begun[0] is None:
                return
            begun[:] = begun or [self.clock.now]
            if self.clock.now - begun[0] >= after:
                out = max((self.root / "data/runs").iterdir())  # this session's, by its time
                (out / "guard-void.json").write_text(json.dumps(void) if text is None else text, encoding="utf-8")
                begun[0] = None
        self.clock.on_sleep = poll

    def test_a_world_that_goes_down_by_itself_stops_everything(self):
        for play in ("crash", "after", "diestop"):
            with self.subTest(play):
                self.source = built(play)
                self.realm.plays = {"R1": [play]}
                worlds = len(self.realm.grace)
                report = self.scenarios(go_on="the last one is read")
                self.assertEqual(self.cases(report), [("control", "pass"), ("H", "pass"), ("R1", "no data")])
                self.assertTrue(report["attempts"][-1]["crashed"])
                self.assertIn("the world ended by itself", report["error"])
                self.assertIn(str(Path(report["out"]) / "s1"), report["error"])  # where its last logs are
                self.assertEqual([(end["set"], end["seed"], end["session"], "reason" in end)
                                  for end in self.state(report)["world_ended"]], [("R1", 1, "s1", False)])
                self.assertEqual(len(self.realm.grace), worlds + 1)

    def state(self, report):
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        return dict(world_ended=[]) | state

    def stops_for_a_person(self, *words):
        report = self.scenarios(only=("R1", "R2"))
        for word in ("the world ended by itself", str(Path(report["out"]) / "s"), *words):
            self.assertIn(word, report.get("error", "no error"))
        self.assertFalse(report["ok"])
        with self.assertRaisesRegex(LayoutError, "the world ended by itself.*--go-on"):
            self.scenarios(only=("R1", "R2"))
        return report

    def test_a_world_that_goes_down_between_two_runs(self):
        self.owner = [None, None, lambda: setattr(self, "running", False)]
        self.assertEqual(self.cases(self.stops_for_a_person("after R1")), [("R1", "pass")])

    def test_a_hold_of_a_plan_that_is_over_excuses_no_end_between_two_runs(self):
        """A plan that never became a run leaves no record, and is over all the same."""
        self.realm.plays, self.owner = {"launch": 1}, [None, None, lambda: setattr(self, "running", False)]
        self.guard(after=0)
        self.assertEqual(self.cases(self.stops_for_a_person("after R1")), [("R1", "no data")])

    def test_a_world_that_goes_down_before_a_plan(self):
        real, at = self.realm.start, 2

        def start(text):
            if len(self.realm.plans) == at:
                self.running = False
                raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
            return real(text)
        with patch.object(self.realm, "start", start):
            self.assertEqual(self.cases(self.stops_for_a_person("at R2", "forcibly closed")), [("R1", "pass")])
            self.source, self.running, at = built("def"), False, 3
            self.guard(after=0, text="{")
            report = self.scenarios(only=("R1",), go_on="read")
        self.assertIn("guard-void.json", report.get("void_error", "none"))
        self.assertEqual([end["when"] for end in self.state(report)["world_ended"]], ["at R1"])

    def test_a_world_that_goes_down_as_the_limit_is_read_back(self):
        self.realm.plays = {"read-back": ["diestop"]}
        report = self.stops_for_a_person("read-back")
        self.assertEqual((self.cases(report), self.started()), ([], []))

    def test_a_world_that_goes_down_as_the_owner_comes_online_is_no_pause(self):
        def comes():
            self.running = False
            return "the owner is online"
        self.owner = [None, None, comes]
        self.assertIsNone(self.stops_for_a_person("after R1")["paused"])

    def test_the_end_is_written_down_before_the_guard_s_file_is_read(self):
        """#826: a file nobody can read must not hide that the world ended."""
        self.realm.plays = {"R1": ["crash"]}
        self.guard(after=0, text="{")
        report = self.scenarios(only=("R1",))
        self.assertEqual([end["set"] for end in self.state(report)["world_ended"]], ["R1"])
        (Path(report["out"]) / "guard-void.json").unlink()
        self.clock.on_sleep = self.realm.tick
        self.goes_on_only_with_a_reason("the world ended by itself under R1")

    def goes_on_only_with_a_reason(self, words):
        worlds, refusal = len(self.realm.grace), "it started"
        try:
            self.scenarios(only=("R1",))
        except LayoutError as error:
            refusal = str(error)
        self.assertRegex(refusal, f"{words}.*--go-on")
        self.assertEqual(len(self.realm.grace), worlds)

    def test_a_world_that_was_gone_at_ctrl_c_ended_by_itself(self):
        """Ctrl+C never takes the world along: it is in a process group of its own."""
        def interrupted():
            self.realm.tick()
            if self.started():
                self.running = False
                raise KeyboardInterrupt
        self.clock.on_sleep = interrupted
        with self.assertRaises(KeyboardInterrupt):
            self.scenarios(only=("R1",))
        self.clock.on_sleep = self.realm.tick
        self.goes_on_only_with_a_reason("the world ended by itself at R1")

    def test_a_world_that_hangs_at_its_stop_waits_for_a_person_on_any_build(self):
        """PM, 2026-12-30: a hang holds everything like a crash."""
        self.stuck = True
        report = self.scenarios(only=("R1",))
        self.assertIn(sets.HUNG, report.get("error", ""))
        self.assertEqual(self.cases(report), [("R1", "pass")])
        self.stuck, self.running, self.source = False, False, built("def")  # by a person's hand
        self.goes_on_only_with_a_reason(sets.HUNG)
        self.assertEqual(self.cases(self.scenarios(only=("R1",), go_on="read")), [("R1", "pass")])

    def test_a_world_that_never_came_up_asks_for_no_reason(self):
        self.stillborn = True
        report = self.scenarios(only=("R1",))
        self.assertIn("worldserver exited during start", report["error"])
        self.assertEqual([(end["when"], bool(end.get("reason"))) for end in self.state(report)["world_ended"]],
                         [("while it started for read-back", True)])
        self.stillborn = False
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "pass")])

    def test_the_guards_word_may_come_a_moment_later(self):
        self.realm.plays = {"R1": ["crash"]}
        self.guard(after=sets.GUARD_WAIT_S)
        report = self.scenarios(only=("R1",))
        self.assertEqual(self.cases(report), [("R1", "no data"), ("R1", "pass")])
        self.assertIn("the guard held it: wow", report["attempts"][0]["detail"])
        self.assertFalse(report["attempts"][0]["crashed"])

    def test_the_guards_word_after_the_runner_stopped_asks_for_no_reason(self):
        self.realm.plays = {"R1": ["crash"]}
        out = Path(self.scenarios(only=("R1",))["out"])
        (out / "guard-void.json").write_text(json.dumps(dict(format=1, unreadable=[], void=[dict(
            hold=1, instance="x", reason="wow", at="now", tries=[
                dict(plan="tp-2", set="R1", seed=1, state="launched")])])), encoding="utf-8")
        report = self.scenarios(only=("R1",))
        self.assertEqual(self.cases(report), [("R1", "pass")])
        self.assertIn("held by the guard (wow)", patrolrez_run.text(report))

    def test_a_guard_file_nobody_can_read_is_its_own_error(self):
        self.realm.plays = {"R1": ["crash"]}
        self.guard(after=0, text="{")
        report = self.scenarios(only=("R1",))
        self.assertIn("guard-void.json", report["void_error"])
        self.assertNotIn("by itself", json.dumps(report))
        self.assertFalse(report["ok"])

    def test_a_held_attempt_never_counts_whatever_it_showed(self):
        for case in ("R1", "control"):
            with self.subTest(case):
                self.source, held = built(case), []

                def poll():
                    self.realm.tick()
                    last = max(self.realm.plans, key=lambda plan: int(plan[3:]), default=None)
                    if last and self.realm.plans[last]["case"] == case and not held:
                        self.running = False
                        out = max((self.root / "data/runs").iterdir(), key=lambda p: p.stat().st_mtime)
                        held.append(last)
                        (out / "guard-void.json").write_text(json.dumps(dict(format=1, unreadable=[], void=[dict(
                            hold=1, instance="x", reason="wow", at="now", tries=[
                                dict(plan=held[0], set=case, seed=1, state="launched")])])), encoding="utf-8")
                self.clock.on_sleep = poll
                report = self.scenarios(only=(case,))
                self.assertEqual(self.cases(report), [(case, "no data"), (case, "pass")])
                self.assertFalse(report["attempts"][0]["crashed"])

    def test_a_hold_does_not_excuse_an_end_after_the_record(self):
        """PM, 2026-12-25 and 2026-12-30: the record ends the attempt, and the guard ends the runner before it shuts a
        world down. The held attempt still counts for nothing."""
        self.realm.plays = {"R1": ["after"]}
        self.guard(after=0)
        report = self.scenarios(only=("R1",))
        self.assertEqual(self.cases(report), [("R1", "no data")])
        self.assertIn("the guard held it: wow", report["attempts"][0]["detail"])
        self.assertIn("the world ended by itself after R1", report.get("error", ""))
        self.clock.on_sleep = self.realm.tick
        self.goes_on_only_with_a_reason("the world ended by itself after R1")

    def test_what_broke_before_the_hold_began_counts(self):
        """Review I-2: a contact at second 5 of the watch, in instance 2; the guard names the hold's own second."""
        for held_s, verdicts in ((6, ["fail"]), (4, ["no data", "pass"])):
            with self.subTest(held_s):
                self.setUp()
                self.realm.plays = {"R1": ["fail"]}
                at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime((lines_of.DIED + 2 * HOUR) / 1000 + held_s))

                def poll():
                    self.realm.tick()
                    [out] = (self.root / "data/runs").iterdir()
                    if self.realm.plans.get("tp-2", {}).get("over"):
                        (out / "guard-void.json").write_text(json.dumps(dict(format=1, unreadable=[], void=[dict(
                            hold=1, instance="x", reason="wow", at=at, tries=[
                                dict(plan="tp-2", set="R1", seed=1, state="launched")])])), encoding="utf-8")
                self.clock.on_sleep = poll
                report = self.scenarios(only=("R1",))
                self.assertEqual([v for _, v in self.cases(report)], verdicts, report["attempts"])
                self.assertIn("the guard held it: wow", report["attempts"][0]["detail"])
                self.assertIn("contact with him after 5.0 s", report["attempts"][0]["detail"])

    def test_of_two_holds_of_an_attempt_the_first_one_s_time_counts(self):
        """Break O6. The contact comes at second 5."""
        def hold(held_s):
            at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime((lines_of.DIED + 2 * HOUR) / 1000 + held_s))
            return dict(hold=held_s, instance="x", reason="wow", at=at, tries=[
                dict(plan="tp-2", set="R1", seed=1, state="launched")])
        for one, two, verdicts in ((4, 9, ["no data", "pass"]), (9, 4, ["no data", "pass"]), (6, 9, ["fail"])):
            with self.subTest(one=one, two=two):
                self.setUp()
                self.realm.plays = {"R1": ["fail"]}

                def poll():
                    self.realm.tick()
                    [out] = (self.root / "data/runs").iterdir()
                    if self.realm.plans.get("tp-2", {}).get("over"):
                        (out / "guard-void.json").write_text(json.dumps(dict(format=1, unreadable=[], void=[
                            hold(one), hold(two)])), encoding="utf-8")
                self.clock.on_sleep = poll
                report = self.scenarios(only=("R1",))
                self.assertEqual([v for _, v in self.cases(report)], verdicts, report["attempts"])

    def test_a_hold_named_later_takes_a_pass_back(self):
        def poll():
            self.realm.tick()
            [out] = (self.root / "data/runs").iterdir()
            if "tp-3" in self.realm.plans and not (out / "guard-void.json").exists():
                (out / "guard-void.json").write_text(json.dumps(dict(format=1, unreadable=[], void=[dict(
                    hold=1, instance="x", reason="gap", at="now", tries=[dict(plan="tp-2", set="R1", seed=1,
                                                                             state="ended")])])), encoding="utf-8")
        self.clock.on_sleep = poll
        report = self.scenarios(only=("R1", "R2"))
        self.assertEqual(self.cases(report), [("R1", "no data"), ("R2", "pass"), ("R1", "pass")])

    def test_three_held_attempts_of_a_case_stop_it(self):
        def poll():
            self.realm.tick()
            [out] = (self.root / "data/runs").iterdir()
            (out / "guard-void.json").write_text(json.dumps(dict(format=1, unreadable=[], void=[dict(
                hold=1, instance="x", reason="wow", at="now", tries=[
                    dict(plan=plan, set="R1", seed=1, state="launched") for plan in list(self.realm.plans)[1:]])])),
                encoding="utf-8")
        self.clock.on_sleep = poll
        report = self.scenarios(only=("R1",))
        self.assertEqual(self.cases(report), [("R1", "no data")] * 3)
        self.assertIn("R1: held 3 times", report["error"])

    def test_ctrl_c_is_our_own_stop(self):
        def interrupted():
            self.realm.tick()
            if self.started():
                raise KeyboardInterrupt
        self.clock.on_sleep = interrupted
        with self.assertRaises(KeyboardInterrupt):
            self.scenarios(only=("R1",))
        self.assertFalse(self.running)
        [report] = (self.root / "data/runs").glob("*/patrolrez-report.json")
        self.assertNotIn("by itself", report.read_text(encoding="utf-8"))


class LimitTest(SessionTest):
    """Waiting for Rom'ogg's place can take longer than the 60 s after which a paused run gives up, so this one world is
    told 300 through its environment, and has to show it before the first case (#828's review, C-1)."""

    def test_a_limit_somebody_wrote_into_the_file_refuses_the_start(self):
        for text in (f"{KEY} = 300\n", "Other.Key = 1\n", f"{KEY} = 300\n{KEY} = 60\n"):  # the core takes the first
            with self.subTest(text):
                self.conf.write_text(text, encoding="utf-8")
                refusal = "none"
                try:
                    self.scenarios()
                except LayoutError as error:
                    refusal = str(error)
                self.assertRegex(refusal, rf"mod_dungeon_clear\.conf.*{re.escape(KEY)}.*60")
                self.assertEqual((self.realm.grace, self.conf.read_text(encoding="utf-8")), ([], text))

    def test_the_realm_s_file_says_60_at_every_moment(self):
        text, seen = self.conf.read_text(encoding="utf-8"), set()

        def poll():
            self.realm.tick()
            seen.add(self.conf.read_text(encoding="utf-8"))
        self.clock.on_sleep = poll
        self.realm.plays = {"R1": ["fail"], "R2": ["setup"]}
        self.scenarios()
        self.assertEqual((self.realm.grace, seen, set(self.files)), ([300], {text}, {text}))

    def test_a_world_that_was_not_shown_to_give_300_plays_no_case(self):
        for name, wanted in (("said 60", "60 s"), ("said nothing", "None"), ("norecord", "no record"),
                             ("the wrong gear", "196")):
            with self.subTest(name):
                self.setUp()
                self.realm.said = dict([("said 60", 60), ("said nothing", "none")]).get(name)
                self.realm.plays = {"read-back": [name]}
                worn = 196.0 if name == "the wrong gear" else 238.0
                with patch.object(sets.gear, "worn", return_value=dict(average=worn, lowest=worn, looted=0, above=0,
                                                                       members=[])):
                    report = self.scenarios()
                self.assertEqual((self.started(), self.cases(report), report["ok"]), ([], [], False))
                self.assertRegex(report.get("error", "no error"), f"read-back: a person looks at it first: .*{wanted}")
                self.realm.said, self.realm.plays = None, {}
                with self.assertRaisesRegex(LayoutError, "read-back.*--go-on"):
                    self.scenarios()
                self.assertTrue(self.scenarios(go_on="read")["ok"])

    def test_a_read_back_that_never_ran_is_played_once_more(self):
        self.realm.plays = {"read-back": ["launch"]}
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "pass")])
        self.setUp()
        self.realm.plays = {"read-back": ["launch"], "launch": 1}
        report = self.scenarios(only=("R1",))
        self.assertEqual((self.cases(report), self.started()), ([], []))
        self.assertIn("read-back: no data 2 times in a row", report.get("error", "no error"))

    def test_every_new_world_shows_it_again(self):
        self.realm.plays = {"R1": ["crash"]}
        out = []

        def poll():
            self.realm.tick()
            if not self.running and self.realm.plans and not out:
                out.append(max((self.root / "data/runs").iterdir()))
                (out[0] / "guard-void.json").write_text(json.dumps(dict(format=1, unreadable=[], void=[dict(
                    hold=1, instance="x", reason="wow", at="now", tries=[
                        dict(plan="tp-2", set="R1", seed=1, state="launched")])])), encoding="utf-8")
        self.clock.on_sleep = poll
        report = self.scenarios(only=("R1",))
        self.assertEqual((self.cases(report), self.realm.grace), ([("R1", "no data"), ("R1", "pass")], [300, 300]))
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([run["set"] for run in state["runs"]], ["read-back", "R1", "read-back", "R1"])
        self.assertEqual([(s.get("settings"), s.get("pause_s")) for s in state["sessions"]], [({KEY: 300}, 300)] * 2)
        self.assertIn("read-back", patrolrez_run.text(report))

    def test_a_case_whose_own_record_says_another_limit_is_no_data_for_a_person(self):
        """Break M19."""
        def poll():
            self.realm.tick()
            if len(self.realm.plans) > 1:
                self.realm.said = 60
        self.clock.on_sleep = poll
        report = self.scenarios(only=("R1", "R2"))
        self.assertEqual(self.cases(report), [("R1", "no data")])
        self.assertIn("R1: a person looks at it first", report.get("error", "no error"))
        self.assertIn("60", report["attempts"][0]["detail"])

    def test_a_world_that_does_not_stop_is_no_passed_gate(self):
        """Break M28: all six passed, and still."""
        self.stuck = True
        report = self.scenarios()
        self.assertEqual({v["verdict"] for v in report["cases"].values()}, {"pass"})
        self.assertIn("does not stop", report["shutdown_error"])
        self.assertEqual((report["not_run"], report["ok"]), ([], False))

    def test_a_world_that_runs_already_is_refused_with_what_it_was_given(self):
        """Every start of the scenarios is a new one, so this is the only way to a world they didn't start. The other
        runners' tests ask them the same."""
        self.running = True
        for said in running_worlds(self.layout):
            for more in ({}, dict(go_on="read")):
                with self.subTest(said, **more), self.assertRaisesRegex(sets.world.WorldError, said):
                    self.scenarios(**more)
        (self.layout.run_dir / "worldserver.pid").write_text("4242", encoding="ascii")
        (self.layout.run_dir / sets.world.GIVEN).write_text(note_text(4242, **{KEY: 300}), encoding="utf-8")
        with self.assertRaisesRegex(sets.world.WorldError, rf"stopped.*was started with {re.escape(KEY)} = 300 in its env"):
            self.scenarios()  # one of a runner that was killed
        self.assertEqual((self.realm.grace, [*(self.root / "data").glob("runs/*")]), ([], []))


class CutOffTest(SessionTest):
    """#828's review, I-1: what an attempt's logs show broken counts, whatever ended the attempt."""

    def tearDown(self):
        self.clock.on_sleep = self.realm.tick

    def once_he_was_met(self, then):
        """Do `then` at the first poll after R1's lines are there."""
        done = []

        def poll():
            self.realm.tick()
            log = self.logs / "Server.log"
            if not done and log.exists() and re.search(r"case=R1 .*state=done", log.read_text(encoding="utf-8")):
                done.append(True)
                then()
        self.clock.on_sleep = poll

    def raises(self, error):
        def then():
            raise error
        return then

    def cut_off(self, play, how):
        """A session whose attempt at R1 ends without a result; its report, or None if its runner was killed."""
        self.realm.plays, before = {"R1": [play]}, self.root / "before"
        if how == "Ctrl+C":
            self.once_he_was_met(self.raises(KeyboardInterrupt()))
            with self.assertRaises(KeyboardInterrupt):
                self.scenarios(only=("R1",))
        elif how == "killed":  # the files as they stood then, with the runner's `finally` never run
            self.once_he_was_met(lambda: [shutil.copytree(self.root / name, before / name) for name in (
                "data", "logs", "runtime")])
            self.scenarios(only=("R1",))
            for name in ("data", "logs", "runtime"):
                shutil.rmtree(self.root / name)
                shutil.copytree(before / name, self.root / name)
            return None
        else:
            self.once_he_was_met({"RA": self.raises(ConnectionResetError(10054, "forcibly closed")),
                                  "a line": lambda: self.log("Server.log", "dojo_patrolrez_step instance=2 case=R1 unix"),
                                  "no END": lambda: None}[how])
            self.scenarios(only=("R1",))
        [report] = (self.root / "data/runs").glob("*/patrolrez-report.json")
        return json.loads(report.read_text(encoding="utf-8"))

    def test_a_contact_in_its_logs_is_a_fail_for_good(self):
        for how in ("Ctrl+C", "RA", "no END", "killed"):
            with self.subTest(how):
                self.setUp()
                report = self.cut_off("noend" if how == "no END" else "fail", how)
                if report is not None:
                    self.assertEqual((self.cases(report), report["cases"].get("R1", {}).get("verdict"), report["ok"]),
                                     ([("R1", "fail")], "fail", False))
                    self.assertIn("contact with him after 5.0 s", report["attempts"][0]["detail"])
                self.clock.on_sleep = self.realm.tick
                again = self.scenarios(only=("R1", "R2"), go_on="its runner was killed" if report is None else None)
                self.assertEqual((self.cases(again), again["cases"].get("R1", {}).get("verdict")), ([("R2", "pass")], "fail"))
                self.assertIn("contact with him after 5.0 s", patrolrez_run.text(again))
                first = min((self.root / "data/runs").iterdir())
                [session] = json.loads((first / "state.json").read_text(encoding="utf-8"))["sessions"]
                self.assertEqual(set(session.get("native_logs", ())), {"Server.log", "DungeonClear.log"})

    def test_without_one_it_is_no_data_and_runs_again(self):
        for how in ("Ctrl+C", "RA", "killed"):
            with self.subTest(how):
                self.setUp()
                report = self.cut_off("pass", how)
                if report is not None:
                    self.assertEqual(self.cases(report), [("R1", "no data")])
                self.clock.on_sleep = self.realm.tick
                again = self.scenarios(only=("R1",), go_on="its runner was killed" if report is None else None)
                self.assertEqual(self.cases(again), [("R1", "pass")])
                self.assertIn("cut off before its result", patrolrez_run.text(again))

    def test_a_line_the_hook_cannot_read_goes_to_a_person_and_hides_no_contact(self):
        for play, verdict in (("fail", "fail"), ("pass", "no data")):
            with self.subTest(play):
                self.setUp()
                report = self.cut_off(play, "a line")
                self.assertEqual(self.cases(report), [("R1", verdict)])
                self.clock.on_sleep = self.realm.tick
                with self.assertRaisesRegex(LayoutError, "R1: a person looks at it first: .*--go-on") as refused:
                    self.scenarios(only=("R1",))
                self.assertEqual(str(refused.exception).count("a person looks at it first"), 1)

    def test_a_control_or_a_read_back_that_was_cut_off_just_runs_again(self):
        """They prove nothing without their end, so nobody has to look for their logs."""
        for case in ("control", "read-back"):
            with self.subTest(case):
                run = dict(set=case, plan="tp-1", run="tr-tp-1", session="s1")
                got = patrolrez_run._unjudged(self.layout, self.root, run, True)
                self.assertEqual((got.verdict, got.ask, got.detail), ("no data", False, "cut off before its result"))

    def test_a_run_without_a_record_is_read_from_its_logs(self):
        self.realm.plays = {"R1": ["nofail"]}
        report = self.scenarios(only=("R1", "R2"))
        self.assertEqual(self.cases(report), [("R1", "fail")])
        self.assertIn("R1: a person looks at it first", report.get("error", "no error"))
        self.assertIn("contact with him after 5.0 s", report["attempts"][0]["detail"])

    def stops_in_the_wait_for_its_end(self, how):
        """A session that is over while R1's END line is awaited; its report."""
        if how == "no END":
            self.realm.plays = {"R1": ["noend"]}
            return self.scenarios(only=("R1",))
        self.realm.plays, drain, plans = {"R1": ["fail"]}, sets._drain, []

        def interrupted(*args):
            plans.append(args)
            if len(plans) > 1:  # the read-back's was the first
                [state] = (self.root / "data/runs").glob("*/state.json")
                self.on_disk = json.loads(state.read_text(encoding="utf-8"))["runs"][-1]
                raise KeyboardInterrupt
            return drain(*args)
        with patch.object(sets, "_drain", side_effect=interrupted), self.assertRaises(KeyboardInterrupt):
            self.scenarios(only=("R1",))
        [report] = (self.root / "data/runs").glob("*/patrolrez-report.json")
        return json.loads(report.read_text(encoding="utf-8"))

    def test_a_run_that_is_no_measurement_stays_one_whatever_ends_the_wait_for_its_end(self):
        """Review round 3, I-3. Its logs show a contact at second 5."""
        def gear():
            return self.dressed(lambda *_: dict(average=196.0, lowest=193.0, looted=0, above=0, members=[]))

        def limit():
            def poll():
                self.realm.tick()
                self.realm.said = 60 if len(self.realm.plans) > 1 else None
            self.clock.on_sleep = poll
            return contextlib.nullcontext()
        for how in ("no END", "Ctrl+C"):
            for name, spoil, why in (("gear", gear, "196"), ("limit", limit, "60")):
                with self.subTest(how, name=name):
                    self.setUp()
                    with spoil():
                        report = self.stops_in_the_wait_for_its_end(how)
                    self.assertEqual(self.cases(report), [("R1", "no data")])
                    self.assertIn(why, report["attempts"][0]["detail"])
                    if how == "Ctrl+C":  # a killed runner saves nothing any more
                        self.assertIn(why, self.on_disk["fault"][0])
                    self.clock.on_sleep, self.realm.said = self.realm.tick, None
                    with self.assertRaisesRegex(LayoutError, f"R1: a person looks at it first.*{why}.*--go-on"):
                        self.scenarios(only=("R1",))
                    self.assertEqual(self.cases(self.scenarios(only=("R1",), go_on="read")), [("R1", "pass")])

    def test_a_run_whose_setup_failed_is_none_either(self):
        """A plain fault: the case runs again, and nobody is asked."""
        fault = patch.object(sets, "setup_fault", side_effect=lambda record: (
            "the run's setup failed" if record["planId"] == "tp-2" else None))
        with fault:
            report = self.stops_in_the_wait_for_its_end("no END")
            self.assertEqual(self.cases(report), [("R1", "no data")])
            self.assertIn("the run's setup failed", report["attempts"][0]["detail"])
            self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "pass")])

    def test_logs_that_are_missing_go_to_a_person_who_is_told_which(self):
        for name in ("Server.log", "DungeonClear.log"):
            for how, spoil in (("gone", Path.unlink), ("empty", lambda path: path.write_text("", encoding="utf-8"))):
                with self.subTest(name, how=how):
                    self.setUp()
                    report = self.cut_off("fail", "Ctrl+C")
                    self.clock.on_sleep = self.realm.tick
                    spoil(Path(report["out"]) / "s1" / name)
                    refusal = "it started"
                    try:
                        self.scenarios(only=("R1",))
                    except LayoutError as error:
                        refusal = str(error)
                    self.assertRegex(refusal, rf"{Path(report['out']).name}.*s1/{re.escape(name)}.*--go-on")
                    self.assertEqual(refusal.count("a person looks at it first"), 1)
                    self.assertEqual(self.cases(self.scenarios(only=("R1",), go_on="the disk was full")), [("R1", "pass")])

    def test_a_session_that_kept_no_logs_says_so_itself(self):
        def lost(*_):
            raise OSError("the disk is full")
        with patch.object(sets.offline, "retain_runtime_logs", side_effect=lost):
            report = self.cut_off("fail", "RA")
        self.assertRegex(report.get("error", "no error"), "s1/DungeonClear.log|s1/Server.log")
        with self.assertRaisesRegex(LayoutError, "R1: a person looks at it first.*s1/.*--go-on") as refused:
            self.scenarios(only=("R1",))
        self.assertEqual(str(refused.exception).count("a person looks at it first"), 1)
        # Its world's own logs were still there for the next start.
        again = self.scenarios(only=("R1",), go_on="there is room again")
        self.assertEqual((self.cases(again), again["cases"]["R1"]["verdict"]), ([], "fail"))

    def test_logs_another_world_wrote_over_since_are_asked_for_once(self):
        with patch.object(sets.offline, "retain_runtime_logs", side_effect=OSError("the disk is full")):
            report = self.cut_off("fail", "RA")
        self.assertIn("R1: a person looks at it first", report.get("error", "no error"))
        for name in ("Server.log", "DungeonClear.log"):
            (self.logs / name).write_text("another world's\n", encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, "R1: a person looks at it first.*s1/.*--go-on") as refused:
            self.scenarios(only=("R1",))
        self.assertEqual(str(refused.exception).count("a person looks at it first"), 1)

    def test_of_a_killed_runner_s_held_attempt_what_broke_before_the_hold_counts(self):
        """The guard ends the runner before it shuts the world down."""
        for held_s, verdict in ((6, "fail"), (4, "no data")):
            with self.subTest(held_s):
                self.setUp()
                self.cut_off("fail", "killed")
                self.clock.on_sleep = self.realm.tick
                [out] = (self.root / "data/runs").iterdir()
                at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime((lines_of.DIED + 2 * HOUR) / 1000 + held_s))
                (out / "guard-void.json").write_text(json.dumps(dict(format=1, unreadable=[], void=[dict(
                    hold=1, instance="x", reason="wow", at=at, tries=[
                        dict(plan="tp-2", set="R1", seed=1, state="launched")])])), encoding="utf-8")
                report = self.scenarios(only=("R1",), go_on="the owner played")
                [before] = [a for a in report["earlier"][0]["attempts"] if a["case"] == "R1"]
                self.assertEqual((before["verdict"], before["held"]), (verdict, True), before)
                self.assertIn("contact with him after 5.0 s", before["detail"])
                self.assertEqual(self.cases(report), [] if verdict == "fail" else [("R1", "pass")])


class EarlierTest(SessionTest):
    def test_what_is_settled_on_this_build_never_runs_again(self):
        self.realm.plays = {"R1": ["fail"]}
        self.scenarios(only=("control", "H", "R1"))
        self.realm.sent.clear()
        report = self.scenarios()
        self.assertEqual(self.started(), ["R2", "R3", "R4"])
        self.assertEqual({c: v["verdict"] for c, v in report["cases"].items()},
                         dict(control="pass", H="pass", R1="fail", R2="pass", R3="pass", R4="pass"))
        self.assertFalse(report["ok"])

    def test_another_build_starts_anew(self):
        self.realm.plays = {"R1": ["fail"]}
        self.scenarios(only=("R1",))
        self.source = built("def")
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "pass")])

    def on(self, **other):
        """This build, with something else than its commits changed."""
        self.source = dict(revisions=dict(source="a" * 40), judge="b", worldserver_sha256="1", layout_sha256="2",
                           rows_sha256="3", configs={"a.conf": "4"}) | other

    def test_a_fail_holds_for_the_same_commits_whatever_else_changed(self):
        """As in the sets (#807, #836): no provisioning, build or judge clears a failed case."""
        for other in (dict(judge="c"), dict(worldserver_sha256="x"), dict(rows_sha256="x"),
                      dict(configs={"a.conf": "x"})):
            with self.subTest(**other):
                self.setUp()
                self.on()
                self.realm.plays = {"R1": ["fail"]}
                self.scenarios(only=("R1",))
                self.on(**other)
                report = self.scenarios(only=("R1", "R2"))
                self.assertEqual(self.cases(report), [("R2", "pass")])
                self.assertEqual(report["cases"]["R1"]["verdict"], "fail")

    def test_a_pass_counts_only_where_nothing_else_changed(self):
        self.on()
        self.scenarios(only=("R1",))
        self.on(judge="c", configs={"a.conf": "x"})
        report = self.scenarios(only=("R1", "R2"))
        self.assertEqual(self.cases(report), [("R1", "pass"), ("R2", "pass")])
        self.assertEqual([folder.get("differs") for folder in report["earlier"]], [["judge", "configs"]])
        self.assertIn("other judge, configs than now, so its passes don't count", patrolrez_run.text(report))
        report = self.scenarios()  # what passed on this very source needs no second run
        self.assertEqual([case for case, _ in self.cases(report)], ["control", "H", "R3", "R4"])

    def test_a_pass_that_no_longer_counts_is_no_run_without_data(self):
        self.on()
        self.scenarios(only=("R1",))
        self.on(judge="c")
        self.realm.plays = {"R1": ["setup"]}
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "no data"), ("R1", "pass")])
        self.on(judge="d")
        self.realm.plays = {"R1": ["setup", "setup"]}
        self.assertIn("R1: no data 2 times in a row", self.scenarios(only=("R1",)).get("error", "no error"))

    def test_two_without_data_count_over_what_else_changed(self):
        self.on()
        self.realm.plays, self.owner = {"R1": ["setup", "setup"]}, [None, None, "the owner is online"]
        self.scenarios(only=("R1",))
        self.on(rows_sha256="x")
        self.assertIn("R1: no data 2 times in a row", self.scenarios(only=("R1",)).get("error", "no error"))

    def test_the_report_says_where_and_when_an_earlier_world_ended(self):
        self.realm.plays = {"R1": ["crash"]}
        crashed = self.scenarios(only=("R1",))
        [end] = json.loads((Path(crashed["out"]) / "state.json").read_text(encoding="utf-8")).get("world_ended") or [{}]
        said = patrolrez_run.text(self.scenarios(only=("R1",), go_on="read: an assert in another module"))
        self.assertIn(f"the world ended by itself under R1, {end.get('at')}", said)

    def test_after_a_crash_only_a_written_reason_goes_on(self):
        self.realm.plays = {"R1": ["crash"]}
        self.scenarios(only=("R1",))
        worlds = len(self.realm.grace)
        for reason in (None, " "):
            with self.assertRaisesRegex(LayoutError, "the world ended by itself.*--go-on"):
                self.scenarios(only=("R1",), go_on=reason)
        self.assertEqual(len(self.realm.grace), worlds)
        report = self.scenarios(only=("R1",), go_on="read: an assert in another module")
        self.assertEqual((self.cases(report), report["go_on"]), ([("R1", "pass")], "read: an assert in another module"))
        self.assertIn("read: an assert", patrolrez_run.text(report))

    def test_after_a_crash_another_build_waits_too(self):
        """Review minor 6: nothing runs again before the crash is read."""
        self.realm.plays = {"R1": ["crash"]}
        self.scenarios(only=("R1",))
        self.source = built("def")
        with self.assertRaisesRegex(LayoutError, "the world ended by itself.*--go-on"):
            self.scenarios(only=("R1",))
        self.assertEqual(self.cases(self.scenarios(only=("R1",), go_on="read")), [("R1", "pass")])
        self.source = built("ghi")  # and once it is read, it is
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "pass")])

    def test_a_word_for_another_build_clears_no_stop_of_this_one(self):
        """Review round 2, minor 3. Break M18: the next start knows of a stop."""
        self.realm.plays = {"R1": ["setup", "setup"]}
        self.scenarios(only=("R1",))
        for go_on in (None, "another build's own reason"):
            self.source = built("def" if go_on is None else "ghi")
            self.assertEqual(self.cases(self.scenarios(only=("R1",), go_on=go_on)), [("R1", "pass")])
            self.source = built("abc")
            with self.assertRaisesRegex(LayoutError, "R1: no data 2 times in a row.*--go-on"):
                self.scenarios(only=("R1",))
        self.assertEqual(self.cases(self.scenarios(only=("R1",), go_on="read")), [("R1", "pass")])
        self.assertEqual(self.cases(self.scenarios(only=("R2",))), [("R2", "pass")])

    def test_nothing_else_changed_is_the_sets_own_word(self):
        """Review round 2, minor 6: a source from before the judge had a commit of its own is the build's."""
        self.on(judge="a" * 40)
        self.scenarios(only=("R1",))
        del self.source["judge"]
        report = self.scenarios(only=("R1", "R2"))
        self.assertEqual((self.cases(report), [folder["same"] for folder in report["earlier"]]), ([("R2", "pass")], [True]))
        del self.source["rows_sha256"]  # nobody knows its rows
        self.scenarios(only=("R3",))
        self.assertEqual(self.cases(self.scenarios(only=("R3",))), [("R3", "pass")])

    def test_a_state_that_does_not_say_what_it_must_stops_the_start(self):
        """Review round 2, minor 2: it is neither another build's nor one in which nothing happened."""
        self.realm.plays = {"R1": ["fail"]}
        out = Path(self.scenarios(only=("control", "R1"))["out"])
        good = json.loads((out / "state.json").read_text(encoding="utf-8"))

        def change(state, path, value):
            *way, last = path
            for step in way:
                state = state[step]
            if value is KeyError:
                state.pop(last, None)
            else:
                state[last] = value
        # runs: the read-back, the control, R1
        for field, path, values in (
                ("kind", ("kind",), (None, "x", 3, KeyError)), ("source", ("source",), (None, "x", {}, KeyError)),
                ("source", ("source", "revisions"), (None, {}, "x", KeyError)),
                ("source", ("source", "revisions", "source"), (None, "", 3)),
                ("stopped", ("stopped",), ("", 3, KeyError)), ("go_on", ("go_on",), ("", 3, KeyError)),
                ("runs", ("runs",), (None, {}, KeyError)), ("sessions", ("sessions",), (None, "x", KeyError)),
                ("inflight", ("inflight",), ("x", {}, KeyError)), ("runs", ("runs", 2), (None, "x", {})),
                ("set", ("runs", 2, "set"), (None, "R9", ["R1"], KeyError)), ("plan", ("runs", 2, "plan"), (None, "", KeyError)),
                ("session", ("runs", 2, "session"), (None, "s9", KeyError)), ("run", ("runs", 2, "run"), ("", 3, KeyError)),
                ("result", ("runs", 2, "result"), (None, "fail", {})),
                ("verdict", ("runs", 2, "result", "verdict"), (None, "failed", ["fail"], KeyError)),
                ("broke", ("runs", 2, "result", "broke"), (None, [3], KeyError)),
                ("ask", ("runs", 2, "result", "ask"), (None, KeyError)),
                ("raised", ("runs", 2, "result", "raised"), (None, 1, KeyError)),
                ("crashed", ("runs", 2, "result", "crashed"), (None, "no", KeyError)),
                ("detail", ("runs", 2, "result", "detail"), (None, "", KeyError)),
                ("fault", ("runs", 2, "fault"), (None, "blue", [], ["blue"], ["", True], ["blue", 1], [None, True])),
                ("world_ended", ("world_ended",), (None, "x", [None], [{}], [dict(
                    when="at R1", at="now", log="x", plan=None, session="s1", reason=None)]))):
            for value in values:
                with self.subTest(".".join(map(str, path)), value=value):
                    state = json.loads(json.dumps(good))
                    change(state, path, value)
                    (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
                    refusal = "it started"
                    try:
                        self.scenarios(only=("R1",), go_on="read")
                    except LayoutError as error:
                        refusal = str(error)
                    self.assertRegex(refusal, rf"{out.name}.*\b{field}\b")
                    for folder in (self.root / "data/runs").iterdir():
                        if folder != out:
                            shutil.rmtree(folder)

    def test_a_folder_without_a_state_is_named_with_what_it_holds(self):
        """Review round 2, minor 9: a runner that died before its first word."""
        folder = self.root / "data/runs/20231114_120000-patrolrez-0badf00d"
        for name in (None, "s1", "Server.log"):
            with self.subTest(name):
                folder.mkdir(exist_ok=True)
                if name:
                    (folder / name).mkdir()
                with self.assertRaisesRegex(LayoutError, rf"{folder.name} has no state.json.*{name or 'nothing'}.*--go-on"):
                    self.scenarios(only=("R1",))
        self.assertEqual(self.cases(self.scenarios(only=("R1",), go_on="its runner was killed at once")), [("R1", "pass")])
        self.assertTrue(folder.is_dir())
        self.assertEqual(self.cases(self.scenarios(only=("R2",))), [("R2", "pass")])

    def test_two_without_data_in_a_row_count_over_the_sessions(self):
        """Review I-9, back to the last --go-on."""
        self.realm.plays, self.owner = {"R1": ["setup", "setup", "setup"]}, [None, None, "the owner is online"]
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "no data")])
        report = self.scenarios(only=("R1",))
        self.assertEqual(self.cases(report), [("R1", "no data")])
        self.assertIn("R1: no data 2 times in a row", report.get("error", ""))
        report = self.scenarios(only=("R1",), go_on="read")
        self.assertEqual(self.cases(report), [("R1", "no data"), ("R1", "pass")])

    def test_a_runner_that_died_is_seen_by_the_next_one(self):
        kept = []

        def poll():
            self.realm.tick()
            [out] = (self.root / "data/runs").iterdir()
            kept.append((out / "state.json").read_text(encoding="utf-8"))
        self.clock.on_sleep = poll
        out = Path(self.scenarios(only=("R1",))["out"])
        (out / "state.json").write_text(kept[0], encoding="utf-8")  # as a hard kill leaves it
        with self.assertRaisesRegex(LayoutError, "its runner died.*--go-on"):
            self.scenarios(only=("R1",))

    def test_a_folder_that_cannot_be_read_is_not_passed_over(self):
        folder = self.root / "data/runs/20261224_120000-patrolrez-0badf00d"
        folder.mkdir()
        (folder / "state.json").write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, folder.name):
            self.scenarios()

    def test_a_folder_under_another_name_is_not_passed_over(self):
        """What a folder is stands in its state.json, as with the rounds: under a new name a fail would be forgotten."""
        self.realm.plays = {"R1": ["fail"]}
        out = Path(self.scenarios(only=("R1",))["out"])
        away = out.rename(out.with_name("old-" + out.name.replace("patrolrez", "patrol")))
        torn = (away / "state.json").read_text(encoding="utf-8")[:60]
        for text in (None, torn):
            with self.subTest(text):
                if text is not None:
                    (away / "state.json").write_text(text, encoding="utf-8")
                refusal = "it started"
                try:
                    self.scenarios(only=("R1",), go_on="read")
                except LayoutError as error:
                    refusal = str(error)
                self.assertRegex(refusal, rf"{away.name} .*another name.*<stamp>-patrolrez-<id>")

    def test_another_tool_s_folder_is_none_of_the_scenarios_whatever_it_says(self):
        runs = self.root / "data/runs"
        for name, text in (("20231114_120000-brc-sets-0badf00d", '{"kind": "dojo-brc-sets", "faults": ["dojo-patrolrez"]}'),
                           ("20231114_120001-sota-0badf00d", "{"), ("20231114_120002-x", None), ("notes", "[]")):
            (runs / name).mkdir()
            if text is not None:
                (runs / name / "state.json").write_text(text, encoding="utf-8")
        (runs / "a file").write_text("dojo-patrolrez", encoding="utf-8")
        self.assertEqual(self.cases(self.scenarios(only=("R1",))), [("R1", "pass")])


class CliTest(unittest.TestCase):
    def test_the_command(self):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        args = parser.parse_args(["realm", "--layout", "L", "patrolrez", "--only", "R4", "--go-on", "read"])
        for ok, code in ((True, 0), (False, 1)):
            report = dict(out="o", source={}, go_on="read", attempts=[], earlier=[], cases={}, not_run=[],
                          raised=[], self_res_used=0, read_backs=[], paused=None, ok=ok)
            with patch.object(cli, "load", return_value="layout"), \
                    patch.object(patrolrez_run, "run", return_value=report) as run, \
                    contextlib.redirect_stdout(io.StringIO()) as printed:
                self.assertEqual(cli.run(args), code)
            run.assert_called_once_with("layout", only=("R4",), go_on="read")
            self.assertEqual(printed.getvalue(), patrolrez_run.text(report))


if __name__ == "__main__":
    unittest.main()
