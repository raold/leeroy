"""Whole courses of a dungeon's sets, played by their own runner (`sets.run`) on a made-up world and clock. A game stops
the runner while it holds the start of a world, and what the runner leaves then has to end in a yes (PM, 2026-12-31)."""
from __future__ import annotations

import contextlib
from datetime import datetime, timedelta
import functools
import io
import json
import os
import shutil
import time
from types import SimpleNamespace
import unittest
from unittest import mock

import release_records as records
from release_records import DAY, ENDED, JudgedCase, UP, sha
from leeroy_dojo.realm import basis, ids, sets

GAME = "the owner is online"


class Stopped(BaseException):
    """The runner's process was ended, and nothing of its own ran after that."""


@functools.cache
def _played():
    return {(name, seed): run for name, seed, run in records.seeds()}


class CourseTest(JudgedCase):
    AFTER = 24  # some courses last until the evening

    def setUp(self):
        super().setUp()
        self.now, self.up, self.tries = (DAY + timedelta(hours=12)).timestamp(), False, 0
        self.starts, self.game, self.cut = [], [], None  # how each start goes; when a game runs; the attempt it ends
        self.layout = SimpleNamespace(
            rules_overlay="dungeon-gate", data=self.data / "data", logs=self.realm.logs, roots={}, server=None,
            schemas={}, configs=self.data / "configs", runtime=self.data / "runtime", run_dir=self.data / "run")
        self.layout.runtime.mkdir()
        clock = SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now, sleep=self.passes,
                                localtime=lambda t=None: time.localtime(self.now if t is None else t),
                                strftime=lambda form, t=None: time.strftime(form, t or time.localtime(self.now)))
        checked = sets.Checked(ids.load_ids(sets._paths(self.layout, sets.BRC)[0]), self.preflight, self.source,
                               self.state["sql"], 85, dict(records.ROWS))
        for of, name, fake in (
                (sets, "time", clock), (sets, "check", lambda *_: checked), (sets, "run_one", self.run_one),
                (sets, "pool_counts", lambda _: dict.fromkeys(sets.CLASSES, 3)), (basis, "TREE", self.repo),
                (basis, "hold", lambda *_: None), (basis, "named", lambda _: self.judge),
                (sets.world, "start", self.start), (sets.world, "stop", self.stop),
                (sets.world, "running", lambda _: self.up),
                (sets.presence, "owner_offline", lambda *_, **__: self.game.pop(0) if self.game else None),
                (sets.provision, "ensure_accounts", lambda *_, **__: None),
                (sets.gear, "checked", lambda *_: (None, None)), (sets.rest, "fault", lambda *_: None)):
            patch = mock.patch.object(of, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def passes(self, seconds):
        self.now += seconds

    def write(self, name, *lines, new=False):
        path = self.realm.logs / name
        with path.open("w" if new else "a", encoding="utf-8") as log:
            log.writelines(f"{line}\n" for line in lines)
        os.utime(path, (self.now, self.now))

    def start(self, *_, **__):
        """The world comes up after so many minutes that a game held it, or the runner is stopped before it does."""
        held, stops = self.starts.pop(0) if self.starts else (0, False)
        self.passes(60 * held + 3)
        if stops:
            self.end_the_runner()
        self.output = f"worldserver-{datetime.fromtimestamp(self.now):{records.STAMP}}.out"
        self.write(self.output, UP, new=True)
        self.passes(60)
        self.realm.tick(datetime.fromtimestamp(int(self.now) + 12), 541)  # every real one has such a line
        for name, lines in (("Server.log", records.good.BOOT.lines), ("Errors.log", records.ERRORS),
                            ("DungeonClear.log", ())):
            self.write(name, *lines, new=True)
        self.up = True

    def stop(self, *_, **__):
        if self.up:
            self.passes(15)
            self.write(self.output, ENDED)
            self.write("Server.log", ENDED)
            self.up = False

    def end_the_runner(self):
        """Its folder stays as it is now: what Python does on its way out, a process that was ended doesn't."""
        self.left = self.data / "left"
        shutil.copytree(self.newest(), self.left)
        raise Stopped

    def newest(self):
        return max(self.runs.glob("*-brc-sets-*"))

    def run_one(self, ra, layout, table, spec, seed, log, on_start, on_launch, on_stop, **_):
        self.tries += 1
        plan, run = f"tp-{self.tries}", f"run-{self.tries}"
        self.passes(20)
        on_start(plan)
        self.passes(20)
        on_launch(plan, run)
        self.write("DungeonClear.log", f"TESTPLAN {plan} launched {run}")
        if self.tries == self.cut:
            self.stop()
            self.end_the_runner()
        began, played = self.now, _played()[spec.name, seed]
        self.write("Server.log", *records.in_instance(played, self.tries))
        self.passes(600)
        record = dict(played.record, instanceId=self.tries, planId=plan, startedAtMs=int(began * 1000))
        with (layout.runtime / "dc_testruns.jsonl").open("a", encoding="utf-8") as found:
            found.write(json.dumps(record) + "\n")
        self.write("DungeonClear.log", f"TESTPLAN END {plan} done")
        return dict(plan=plan, record=record, gear=None, manual=False, crashed=False, world_gone=False)

    def play(self, resume=None):
        """The runner, once: its folder, and its report if it came to one."""
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                report = sets.run(self.layout, sets.BRC, resume=resume, log=lambda *_: None)
            except Stopped:
                out, report, self.up = self.newest(), None, False
                shutil.rmtree(out)
                self.left.rename(out)
        self.passes(600)
        return self.newest(), report

    def asked(self, out, *signed):
        """The release's answer to these sets, with these lines signed."""
        covered, approvals = self.data / "covered.txt", self.data / "approvals.txt"
        covered.write_text("watched from 2026-12-20 00:00:00 to 2026-12-25 00:00:00: claude-brc\n", encoding="utf-8")
        report = sha(out / "report.json")
        approvals.write_text("\n".join([f"release {self.build} {report}", f"guard {covered} {sha(covered)}",
                                        *(line() for line in self.beside.values()), *signed]), encoding="utf-8")
        return self.command(["report", "--repo", str(self.repo), "--run", str(out), "--sha", report, "--strand",
                             str(self.runs), "--build", self.build, "--dungeon", "brc", "--approvals", str(approvals)])

    def passed_whole(self, out, report):
        self.assertIsNotNone(report)
        self.assertEqual((report["ok"], report["left"]), (True, {}), report)
        code, said = self.asked(out)
        self.assertEqual(code, 0, said)

    def test_sets_that_nothing_stopped_end_in_a_yes(self):
        self.passed_whole(*self.play())

    def test_so_do_those_whose_runner_was_stopped_while_a_start_was_held(self):
        """In the first start, or in one after a break; the start behind it is held as well, or it isn't."""
        for breaks, held in ((0, 0), (0, 90), (3, 0), (3, 239)):
            with self.subTest(breaks=breaks, held=held):
                self.setUp()
                if breaks:
                    self.game = [None] * breaks + [GAME]
                    self.assertEqual(self.play()[1]["paused"], GAME)
                self.starts = [(20, True), (held, False)]
                out, report = self.play(resume=self.newest() if breaks else None)
                self.assertIsNone(report)
                self.assertNotIn("booted", json.loads((out / "state.json").read_text("utf-8"))["sessions"][-1])
                self.passed_whole(*self.play(resume=out))

    def given_up(self, *needs):
        """New sets passed after these. Each needs its line, and with those it is a yes."""
        old = self.newest()
        out, report = self.play()
        self.assertNotEqual(out, old)
        code, said = self.asked(out)
        self.assertEqual(code, 1, said)
        asks = [line.split("; write: ")[1].split(" <")[0] for line in said.splitlines() if "; write: " in line]
        self.assertEqual([ask.split()[:2] for ask in asks], [[what, f"{old.name}{of}"] for what, of in needs], said)
        code, said = self.asked(out, *(f"{ask} the owner played, and new ones were begun" for ask in asks))
        self.assertEqual(code, 0, said)

    def test_given_up_ones_can_be_signed_wherever_their_runner_was_stopped(self):
        """No line had been enough for these (I19)."""
        for where, breaks, start, cut in (("in the first held start", 0, (20, True), None),
                                          ("in one after a break", 3, (20, True), None),
                                          ("in the first run behind one", 3, (90, False), 1)):
            with self.subTest(where):
                self.setUp()
                if breaks:
                    self.game = [None] * breaks + [GAME]
                    self.play()
                self.starts, self.cut = [start], cut and self.tries + cut
                self.assertIsNone(self.play(resume=self.newest() if breaks else None)[1])
                self.given_up(("set_run", ""), ("crash", "/s2" if breaks else "/s1"))


if __name__ == "__main__":
    unittest.main()
