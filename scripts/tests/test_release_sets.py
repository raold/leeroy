"""What refuses a judged dungeon's sets: their report, asked against itself, the repository, the judge's own code and
the run's folders; the worlds they ran in; the machine's guard; and the build's other sets' runs (PM, 2026-12-31)."""
from __future__ import annotations

from datetime import timedelta
import json
import os
import re
import shutil
import unittest
from unittest import mock

import release_records as records
from release_records import (CLOSED, CRASHED, ENDED, ERRORS, HALTED, HALTING, JudgedCase, LINES, OLDER, SETS, STIM,
                             WATCHED, began, git, sha)

FAILS = "dojo_brc_stim name=restart obsidius_attackable=0 engaged=0 forced=0"
EARLIER, LATER = "20261220_110000-brc-sets-dddddddd", "20261220_200000-brc-sets-eeeeeeee"
AFTER = "20261220_210000-brc-stim-99999999"


class ReportTest(JudgedCase):
    def test_whole_sets_of_the_build_go_on(self):
        self.goes_on()

    def test_the_report_has_to_be_the_one_the_pm_read(self):
        self.goes_on()
        self.argv[self.argv.index("--sha") + 1] = "0" * 64
        code, said = self.command(self.argv)
        self.assertEqual(code, 1)
        self.assertRegex(said, "sha256")

    def test_a_report_of_another_dungeon_in_this_one_s_folder_refuses(self):
        self.report["kind"] = self.state["kind"] = "dojo-tott-sets"
        self.refused("dungeon: brc was asked for")

    def test_another_dungeon_s_report_refuses(self):
        """A passed Throne would open Blackrock's release (C6)."""
        self.dungeon = "tott"
        self.refused("dungeon: .*brc")

    def test_a_result_that_is_no_whole_pass_refuses(self):
        for name, value in (("kind", "dojo-brc-stim"), ("kind", "dojo-tott-sets"), ("format", 2), ("ok", False),
                            ("ok", "true"), ("paused", "the owner is online"), ("void_error", "unreadable"),
                            ("left", {"A": 1}), ("partial", {"A": 10}), ("stopped", False), ("error", "x"),
                            ("shutdown_error", "x"), ("settle_error", "x"), ("judge_error", "x"), ("error", None),
                            ("stopped_early", {"A": {"clears": 1}}), ("void_cap", "set A seed 17: 3 void attempts"),
                            ("rows", {}), ("rows", None), ("world_ended", None), ("attempts", None), ("overlay", None),
                            ("logs_error", "x"), ("some_error", None), ("preflight", dict(ok=False, layout="x")),
                            ("sessions", 3), ("sessions", True),
                            ("out", "F:\\runs\\20261220_130000-brc-sets-aaaaaaaa")):
            with self.subTest(name=name, value=value):
                self.setUp()
                self.report[name] = value
                self.refused(rf"\b{name}\b")

    def test_a_field_that_neither_the_report_nor_its_state_has_refuses(self):
        """Missing in one alone the two contradict each other already."""
        for name in ("rows", "overlay", "mode"):
            with self.subTest(name=name):
                self.setUp()
                self.report[name] = ...
                del self.state[name]
                self.refused(f"{name}: missing or empty")

    def test_a_field_that_is_missing_refuses_as_one_that_is_wrong(self):
        """A report from before a field says nothing about it (four, 2026-12-30). `world_ended` is there only if one
        did."""
        for name in ("ok", "left", "paused", "void_error", "voids", "judged_by", "merges", "rows_unknown", "attempts",
                     "stimuli_report", "gates", "source", "stopped", "rows", "format", "overlay", "out", "preflight",
                     "mode", "sessions"):
            with self.subTest(name=name):
                self.setUp()
                self.report[name] = ...
                self.refused(rf"\b{name}\b")

    def test_a_number_is_no_yes_or_no(self):
        """1 and true are equal to Python; the runner writes true and false."""
        for name, value in (("ok", 1), ("ok", 1.0), ("stopped", 1), ("format", True), ("format", 1.0)):
            with self.subTest(name=name, value=value):
                self.setUp()
                self.report[name] = value
                self.refused(rf"\b{name}\b")

    def test_a_damaged_report_refuses_and_stops_nothing(self):
        merge = dict(number=901, commit=None, title="x", sides="both")
        for more in (dict(merges=[{}]), dict(merges=["x"]), dict(merges=[merge]), dict(gates=["x"]), dict(voids=["x"]),
                     dict(rows_unknown=[{}]), dict(rows_unknown="x"), dict(source="x"), dict(kind=None),
                     dict(source=dict(self.source, revisions="x")), dict(world_ended="x"), dict(world_ended=["x"]),
                     dict(stimuli_report=["x"]), dict(attempts=["x"]), dict(preflight="x")):
            with self.subTest(**more):
                self.setUp()
                self.report.update(more)
                self.refused("REFUSED")
        for text in ("{", "[]", "null", "", '{"ok": false, "ok": true}'):
            with self.subTest(text=text):
                self.setUp()
                self.answer()
                (self.runs / SETS / "report.json").write_text(text, encoding="utf-8")
                self.argv[self.argv.index("--sha") + 1] = sha(self.runs / SETS / "report.json")
                code, said = self.command(self.argv)
                self.assertEqual(code, 1)
                self.assertRegex(said, f"{SETS}/report.json: it can't be read whole")

    def test_every_reason_is_named_at_once(self):
        self.report.update(ok=False, paused="x")
        self.assertGreaterEqual(self.refused("ok").count("REFUSED"), 2)

    def test_the_gates_are_those_of_a_full_judgment(self):
        """One gate alone that says "report" was a pass (S06a, S06c)."""
        gates = self.report["gates"]
        for changed in ([], gates[:1], [g for g in gates if g["name"] not in ("G2", "G3")], [*gates, gates[0]],
                        [*gates, dict(name="C99", verdict="pass", detail="")]):
            with self.subTest(names=[g["name"] for g in changed]):
                self.setUp()
                self.report["gates"] = changed
                self.refused("gates: ")
        for verdict in ("fail", "no data", "partial", "void", None):
            with self.subTest(verdict=verdict):
                self.setUp()
                self.report["gates"] = [dict(gates[0], verdict=verdict), *gates[1:]]
                self.refused(f"gates: G1 {verdict}")

    def test_a_bar_that_failed_refuses_though_the_judge_says_the_same_and_the_report_is_ok(self):
        for run in self.state["runs"][:3]:
            run["record"].update(completed=False, result="wiped", bossesKilled=4)
        next(gate for gate in self.report["gates"] if gate["name"] == "G2")["verdict"] = "fail"
        self.refused("(?m)gates: G2 fail$")

    def test_the_folder_is_judged_again_and_gives_the_same_verdicts(self):
        """One that was changed by hand has the hash that the PM read (I11)."""
        gates = self.report["gates"]
        for changed, words in (([dict(gate, verdict="report") for gate in gates], "gates: G1 report, .*again.* pass"),
                               ([dict(gate, verdict="pass") for gate in gates], "gates: C6 pass, .*again.* report")):
            with self.subTest(words=words):
                self.setUp()
                self.report["gates"] = changed
                self.refused(words)
        self.setUp()
        runs = self.state["runs"]  # three of set A's ten without a clear, and the report says that G2 passed
        for run in runs[:3]:
            run["record"].update(completed=False, result="wiped", bossesKilled=4)
        self.refused("gates: G2 pass, .*again.* fail")

    def test_the_counts_beside_the_verdicts_are_the_judge_s_too(self):
        """M17."""
        for name, value in (("crashed", 1), ("manual", 9), ("boots", 0), ("crashed", ...)):
            with self.subTest(name=name, value=value):
                self.setUp()
                self.report[name] = value
                self.refused(f"{name}: {'missing' if value is ... else value}, .*again gives {2 * (name == 'boots')}")

    def test_the_passes_rest_on_the_stimulus_run_itself(self):
        """Not on the copy of its lines that the state keeps, which anything may have changed since (I16)."""
        path = self.runs / STIM / "report.json"
        said = json.loads(path.read_text(encoding="utf-8"))
        said["stimuli"] = [case for case in said["stimuli"] if case["name"] != "wipe"]
        path.write_text(json.dumps(said), encoding="utf-8")
        self.refused("gates: G8 pass, .*again gives G8 no data")

    def test_the_state_was_judged_with_the_stimulus_run_that_the_report_names(self):
        self.stim(OLDER)
        for kept in (dict(stimuli_report=OLDER, stimuli=LINES), None):
            with self.subTest(kept=kept and OLDER):
                self.state["judged_with"] = kept
                self.refused(f"state.json: it was judged with {kept and OLDER}, and the report names {STIM}")

    def test_lines_of_other_runs_that_the_judge_was_shown_are_named(self):
        """Else the second judgment gives another verdict, as if somebody had changed one (M16)."""
        shown = "20261220_170000-brc-control-eeeeeeee"
        self.report["shown_by"] = [dict(folder=shown, counters={}, nothing=[], differs=[], logs={},
                                        worldserver_sha256="4" * 64)]
        self.refused(f"judge, again: .*{shown}")

    def test_a_judge_that_can_t_judge_the_folder_again_refuses(self):
        for change, words in ((lambda: (self.sql / "blackrock-caverns.sql").unlink(), "judge, again: "),
                              (lambda: (self.sql / "blackrock-caverns.sql").write_text(
                                  records.SQL["blackrock-caverns.sql"] + "-- another", encoding="utf-8"),
                               "judge, again: .*rows' files"),
                              (lambda: (self.runs / SETS / "s1" / "boot-Server.log").unlink(), "G1 pass, .*again")):
            with self.subTest(words=words):
                self.setUp()
                self.refused(words, change=change)

    def test_the_rows_are_those_that_the_source_was_hashed_from(self):
        self.report["rows"] = self.state["rows"] = dict(records.ROWS, creature="2")
        self.refused("rows: .*hash")

    def test_every_seed_of_every_set_was_played(self):
        """`ok` and `left` alone say so in the report (I3)."""
        runs = self.state["runs"]
        for changed, named in ((runs[1:], "A 17"), ([r for r in runs if r["set"] != "B"], "B 27.*B 31"),
                               ([r for r in runs if r["set"] != "S5"], "S5 16"), ([], "A 17"),
                               ([*runs[1:], dict(runs[0], seed=1)], "A 17")):
            with self.subTest(named=named):
                self.setUp()
                self.state["runs"] = changed
                self.refused(f"state.json: .*{named}")

    def test_the_state_beside_the_report_is_of_the_same_run(self):
        self.state["source"] = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        self.refused("state.json")
        self.setUp()
        self.answer()
        self.refused("state.json", change=(self.runs / SETS / "state.json").unlink)

    def test_the_state_says_what_the_report_says(self):
        """A yes though it held a part of the sets, an end without a reason or a run nobody settled (I10)."""
        runs = self.state["runs"]
        for name, more in (("kind", dict(kind="dojo-tott-sets")), ("format", dict(format=9)), ("sql", dict(sql={})),
                           ("overlay", dict(overlay="none")), ("mode", dict(mode="proof")),
                           ("rows", dict(rows={"creature": "2"})), ("partial", dict(partial={"A": 1})),
                           ("stopped_early", dict(stopped_early={"A": dict(clears=1, runs=9, needed=8)})),
                           ("world_ended", dict(world_ended=[dict(session="s1", when="under A seed 17", at="x")])),
                           ("settled", dict(inflight=dict(set="A", seed=17))),
                           ("settled", dict(runs=[dict(runs[0], pending=True), *runs[1:]]))):
            with self.subTest(name=name, more=list(more)):
                self.setUp()
                self.state.update(more)
                self.refused(rf"state.json: .*\b{name}\b")

    def test_a_damaged_state_is_called_by_its_name_and_the_guard_s_line_still_fits(self):
        for text in ("{", "[]", '{"sessions": 1, "sessions": 2}', None):
            with self.subTest(text=text):
                self.setUp()
                self.answer()
                path = self.runs / SETS / "state.json"
                state = json.loads(path.read_text(encoding="utf-8"))
                state["sessions"][0]["started_at"] = None
                said = self.refused("state.json: ", change=lambda: path.write_text(
                    text or json.dumps(state), encoding="utf-8"))
                self.assertNotRegex(said, "guard|report.json")

    def test_only_this_dungeon_s_sets_folder_will_do(self):
        """Its name says when the sets began, which other runs came before them and whose worlds are theirs."""
        self.answer()
        for name in ("brc-sets-aaaaaaaa", "20261220_120000-brc-stim-aaaaaaaa", "20261220_120000-tott-sets-aaaaaaaa",
                     "20261220_120000-brc-sets-aaaaaaaa-kept"):
            with self.subTest(name=name):
                self.report["out"] = name
                self.play(SETS, self.report, self.state)
                (self.runs / SETS).rename(self.runs / name)
                self.argv[self.argv.index("--run") + 1] = str(self.runs / name)
                self.argv[self.argv.index("--sha") + 1] = sha(self.runs / name / "report.json")
                code, said = self.command(self.argv)
                (self.runs / name).rename(self.runs / SETS)
                self.assertEqual(code, 1)
                self.assertRegex(said, f"dungeon: brc was asked for, and {name} ")

    def test_sets_that_were_judged_again_are_told_the_way_out(self):
        """`--judge` leaves these three out, and nothing but `--resume` writes them again (I13)."""
        self.report.update(stopped=..., preflight=..., sessions=...)
        self.refused("--judge.*--resume")

    def test_a_key_that_is_there_twice_refuses_in_every_file_that_the_judge_reads(self):
        """Its own code takes the last of the two (C7)."""
        def twice(path, first):
            path.write_text(path.read_text(encoding="utf-8").replace("{", "{" + first, 1), encoding="utf-8")
        for folder, name, first in ((STIM, "report.json", '"ok": false, '), (OLDER, "report.json", '"ok": false, '),
                                    (OLDER, "report.json", '"gates": [{"name": "G8", "verdict": "fail"}], '),
                                    (SETS, "guard-void.json", '"void": [{"tries": [{"plan": "tp-1"}]}], '),
                                    (OLDER, "cleared.json", '"by": "x", '), (STIM, "progress.json", '"by": "x", '),
                                    (EARLIER, "guard-void.json", '"void": [], ')):
            with self.subTest(folder=folder, name=name):
                self.setUp()
                self.stim(OLDER)
                (self.runs / EARLIER).mkdir()
                path = self.runs / folder / name
                if name != "report.json":
                    text = dict({"guard-void.json": dict(rule="r", unreadable=[], void=[])}.get(name, {}), by="PM")
                    path.parent.mkdir(exist_ok=True)
                    path.write_text(json.dumps(text), encoding="utf-8")
                twice(path, first)
                records.dated(path, began(folder))
                self.refused(f"{folder}/{name}: .*twice")


class LiveTest(JudgedCase):
    """A release without a build names the one that put this build onto live, and what the installers write today. By
    the normal rule nobody else would notice that live runs another server."""
    def setUp(self):
        super().setUp()
        self.exe = self.repo / "build/bin/RelWithDebInfo/worldserver.exe"
        self.exe.parent.mkdir(parents=True, exist_ok=True)
        self.exe.write_bytes(b"the server that was built from it")
        self.live, self.out = self.data / "release-brc", self.data / "sql-out"
        self.live.mkdir()
        (self.live / "phases.json").write_text(json.dumps(dict(
            version=1, steps=dict(release="done"), kept=dict(judged=dict(build=self.build)))), encoding="utf-8")
        (self.live / "worldserver.sha256").write_text(sha(self.exe), encoding="utf-8")
        shutil.copytree(self.sql, self.out)
        self.named = {"--live": str(self.live), "--sql-out": str(self.out)}

    def command(self, argv):
        return super().command([*argv, *(word for pair in self.named.items() for word in pair)])

    def test_it_is_told_that_live_runs_the_build(self):
        said = self.goes_on()
        self.assertIn(f"live runs this build: its worldserver.exe {sha(self.exe)} is the one that was noted after the "
                      "release in release-brc\n", said)
        self.assertIn("rows: the installers give the 2 files that the sets were played on: ", said)

    def test_another_server_or_no_such_release_refuses(self):
        self.exe.write_bytes(b"another one")
        self.refused("live: its worldserver.exe is .*, and release-brc noted ")
        self.named["--live"] = str(self.data / "nowhere")
        self.refused("live: nowhere has no phases.json")

    def test_other_rows_than_the_played_ones_refuse(self):
        name = sorted(path.name for path in self.out.iterdir())[0]
        (self.out / name).write_text("-- other\n", encoding="utf-8")
        self.refused(f"rows: {name} of the installers has the sha256 .*, and the sets were played on ")
        (self.out / name).write_bytes((self.sql / name).read_bytes())
        (self.out / "another.sql").write_text("-- nothing\n", encoding="utf-8")
        self.refused("rows: another.sql lies with the installers' files, and no set was played on it")

    def test_one_of_the_two_alone_asks_for_the_other(self):
        for left, why in (("--live", "rows: name the folder with the installers' files of today"),
                          ("--sql-out", "live: does it run this build")):
            with self.subTest(left=left):
                self.named = {left: str(self.live if left == "--live" else self.out)}
                self.refused(why)

    def test_a_report_that_names_no_rows_refuses(self):
        self.report["sql"] = self.state["sql"] = {}
        self.refused("judge, again: ValueError: the rows' files are not those that the sets were played on")
        self.report["sql"] = ...
        del self.state["sql"]
        self.refused("judge, again: ")

    def test_strand_is_asked_for_as_ever(self):
        """Only the simpler rule lets that go where live runs the build already."""
        for path in self.runs.glob("*-sota-*"):
            shutil.rmtree(path)
        self.refused("(?i)strand")


class CommitTest(JudgedCase):
    """The build and the commit that judged it."""

    def test_another_build_or_one_with_uncommitted_changes_refuses(self):
        for name in self.source["revisions"]:
            for wrong in ("9" * 39, None, self.source["revisions"][name] + "-dirty", ...):
                with self.subTest(name=name, wrong=wrong):
                    self.setUp()
                    self.source["revisions"][name] = wrong
                    if wrong is ...:
                        del self.source["revisions"][name]
                    self.refused(name)

    def test_a_build_without_the_hash_of_its_worldserver_refuses(self):
        for wrong in (None, "4" * 63, ...):
            with self.subTest(wrong=wrong):
                self.setUp()
                self.source["worldserver_sha256"] = wrong
                if wrong is ...:
                    del self.source["worldserver_sha256"]
                self.refused("source: no hash of its worldserver")

    def test_the_build_is_the_one_that_was_asked_for(self):
        self.goes_on()
        self.argv[self.argv.index("--build") + 1] = self.before
        code, said = self.command(self.argv)
        self.assertEqual(code, 1)
        self.assertRegex(said, "build")

    def test_the_build_was_main_itself_once(self):
        """Not only a commit inside a pull request (M6)."""
        type(self).kept = self.build
        try:
            type(self).build = self.inside
            self.setUp()
            self.source["judge"] = self.report["judged_by"] = self.merged
            self.refused("build: .*first-parent line")
        finally:
            type(self).build = self.kept

    def test_the_judge_is_one_commit_of_main_at_or_after_the_build(self):
        for judge, judged_by in ((self.judge, self.build), (self.later, self.later), (self.before, self.before),
                                 (self.inside, self.inside), (self.judge + "-dirty",) * 2, ("e" * 40,) * 2,
                                 (None, None)):
            with self.subTest(judge=judge, judged_by=judged_by):
                self.setUp()
                self.source["judge"], self.report["judged_by"] = judge, judged_by
                self.refused("judge: ")
        self.setUp()
        self.source["judge"] = self.report["judged_by"] = self.build  # the build judged itself
        self.refused("stimuli_report")  # its stimuli ran under another commit's judge, so they are none of its own
        self.setUp()
        self.judged_by(self.build)
        self.goes_on()


class SignedTest(JudgedCase):
    """What only a person can decide."""

    def test_a_native_merge_between_the_build_and_its_judge_needs_its_line(self):
        """Worked out again in the repository: `merges: []` was believed (S10)."""
        line = f"merges 901 {self.merged} it only adds a line"
        whole = dict(number=901, commit=self.merged, title="Both sides", sides="both")
        for listed, signed, words in (([whole], [], f"merges: no signed line for 901 {self.merged}"),
                                      ([], [line], "merges: .*901"), ([whole], [line], None), (None, [line], "merges"),
                                      ([whole, dict(whole, number=902, commit="c" * 40)], [line], "merges: .*902")):
            with self.subTest(listed=listed, signed=signed):
                self.setUp()
                self.judged_by(self.merged)
                self.report["merges"], self.approvals = listed, signed
                self.assertRegex(self.goes_on() if words is None else self.refused(words), words or line)

    def test_a_merge_without_a_number_is_named_by_its_commit(self):
        try:
            bare = self.commit("a native change", "modules/bare.cpp")
            git(self.repo, "update-ref", "refs/remotes/origin/main", bare)
            self.judged_by(bare)
            self.report["merges"] = [dict(number=901, commit=self.merged, title="Both sides", sides="both"),
                                     dict(number=None, commit=bare, title="a native change", sides="binary only")]
            self.approvals = [f"merges {of} it only adds a line" for of in (f"901 {self.merged}", f"none {bare}")]
            self.goes_on()
        finally:
            git(self.repo, "update-ref", "refs/remotes/origin/main", self.merged)

    def unknown_rows(self):
        old = {k: v for k, v in self.source.items() if k not in ("judge", "rows_sha256")}
        self.stim(OLDER, source=old, rows=None)

    def test_a_run_on_unknown_rows_needs_its_line_and_its_evidence(self):
        """Also if the report doesn't name it (S14)."""
        evidence = self.data / "checksum.txt"
        for listed in ([OLDER], []):
            with self.subTest(listed=listed):
                self.setUp()
                self.unknown_rows()
                evidence = self.data / "checksum.txt"
                evidence.write_text("the rows' checksum\n", encoding="utf-8")
                self.report["rows_unknown"] = listed
                self.refused(f"rows_unknown: no signed line for {OLDER}")
                self.approvals = [f"rows_unknown {OLDER} {evidence} {sha(evidence)}"]
                self.goes_on()

    def test_a_line_that_fits_nothing_refuses(self):
        self.approvals = [f"merges 901 {self.merged} it only adds a line"]
        self.refused("approvals: a line lacks anything here that it fits")


class HeldTest(JudgedCase):
    """What the machine's guard held, and worlds that ended."""

    def test_a_hold_that_the_report_lists_goes_on_and_any_other_refuses(self):
        self.hold(SETS, "tp-1")
        self.refused("tp-1")
        self.report["voids"] = [dict(plan="tp-1", set="A", seed=17, void="game")]
        self.goes_on()

    def test_an_attempt_that_the_guard_held_counts_for_nothing(self):
        """The judge takes it out before it judges; a state that still has it among its runs was changed (I16)."""
        self.hold(SETS, "tp-1")
        voids = [dict(plan="tp-1", set="A", seed=17, void="game"), dict(plan="tp-A-17", set="A", seed=17, void="game")]
        self.report["voids"] = voids
        self.refused("state.json: tp-A-17 still counts, and the report says that the guard held it")
        self.setUp()
        self.state["faults"] = [dict(set="A", seed=17, plan="tp-0", why="its group never came")]
        path = self.runs / SETS / "guard-void.json"
        self.hold(SETS, "tp-1")
        self.report.update(voids=[*voids[:1], dict(plan="tp-0", set="A", seed=17, void="game")], faults=1)
        path.write_text(path.read_text(encoding="utf-8").replace('"tp-1"', '"tp-0"'), encoding="utf-8")
        self.refused("judge, again: .*the guard held tp-0, and the state doesn't say so")

    def test_a_guard_s_file_of_another_set_run_is_asked_too(self):
        """M14."""
        report, state = self.passed(self.source)
        self.play(EARLIER, dict(report, attempts=[]), state, sessions=1, minutes=10)
        self.goes_on()
        self.hold(EARLIER, text=json.dumps(dict(void=5)))
        del self.report["attempts"]
        self.refused(f"{EARLIER}/guard-void.json: not a list of holds")

    def test_a_guard_s_file_nobody_can_read_refuses(self):
        for folder in (SETS, STIM):
            with self.subTest(folder=folder):
                self.setUp()
                self.hold(folder, text="{")
                self.refused("guard-void.json")

    def test_the_stimulus_run_that_decided_may_hold_no_held_attempt_at_all(self):
        self.hold(STIM, STIM)
        self.report["voids"] = [dict(plan=STIM, set=None, seed=None, void="game")]
        self.refused(f"the guard held {STIM}")

    def test_an_older_stimulus_run_that_the_guard_held_is_in_the_report(self):
        """The design's point 4 (S13)."""
        self.stim(OLDER)
        self.hold(OLDER, OLDER)
        self.assertRegex(self.goes_on(), rf"stimuli {OLDER} \w{{64}} older, held by the guard, passed")
        self.report["attempts"] = []
        self.refused(f"attempts: .*{OLDER}")

    def test_so_is_one_that_left_no_report(self):
        self.stopped(OLDER)
        self.assertRegex(self.goes_on(), f"stimuli {OLDER} none older, without a report")
        self.hold(OLDER, OLDER)
        self.report.pop("attempts")
        self.assertRegex(self.goes_on(), f"stimuli {OLDER} none older, held by the guard, without a report")

    def test_held_attempts_in_the_report_need_the_guard_s_file(self):
        self.report["voids"] = [dict(plan="tp-1", set="A", seed=17, void="game")]
        self.refused("voids: .*guard-void.json")

    def test_a_hold_that_is_noted_while_the_judge_is_asked_refuses(self):
        """A new file as well as another one (M12)."""
        checks = records.part("sets")
        for before in ((), ("tp-1",)):
            with self.subTest(before=before):
                self.setUp()
                if before:
                    self.hold(SETS, *before)
                    self.report["voids"] = [dict(plan="tp-1", set="A", seed=17, void="game")]

                def ask(*args, asked=checks.ask):
                    said = asked(*args)
                    self.hold(SETS, "tp-1", "tp-2")
                    return said
                with mock.patch.object(checks, "ask", ask):
                    self.refused("guard-void.json (changed|is there now)")

    def test_a_run_that_the_report_lists_has_to_be_there(self):
        """Lost sets, deleted or renamed, or a stimulus run with a failing line, asked for nothing (C8)."""
        for folder in (EARLIER, OLDER):
            for gone in (shutil.rmtree, lambda path: path.rename(path.with_name(f"aside-{path.name[-8:]}")),
                         lambda path: path.rename(path.with_name(path.name + ".old"))):
                with self.subTest(folder=folder):
                    self.setUp()
                    if folder == OLDER:
                        self.stim(OLDER, dict(LINES, restart=[FAILS]))
                    else:
                        report, state = self.passed(self.source)
                        self.play(EARLIER, dict(report, ok=False, attempts=[]), state, sessions=1, minutes=10)
                    self.answer()
                    self.refused(f"attempts: the report lists {folder}, and it isn't there",
                                 change=lambda: gone(self.runs / folder))

    def test_every_end_of_a_world_needs_its_reason(self):
        end = dict(session="s1", when="under A seed 17", at="2026-12-20 12:30:00", log="x")
        for more in ({}, dict(hung=True), dict(reason=""), dict(reason="  ")):
            with self.subTest(more=more):
                self.setUp()
                self.report["world_ended"] = self.state["world_ended"] = [
                    dict(end, reason="read the dump"), dict(end, **more)]
                self.refused("world_ended: no reason")
        self.setUp()
        self.report["world_ended"] = self.state["world_ended"] = [dict(end, reason="read the dump", hung=True)]
        self.goes_on()


class StimulusTest(JudgedCase):
    """The runs whose lines G8 and G9 rest on, and the judge's own code, which reads them."""

    def test_the_report_s_stimuli_are_the_build_s_last_run(self):
        self.stim(OLDER)
        self.report["stimuli_report"] = OLDER
        self.refused("stimuli_report")
        self.setUp()
        self.report["stimuli_report"] = "no dojo-brc-stim report of this build that did not abort"
        self.refused("stimuli_report")

    def test_no_stimulus_run_may_follow_the_sets(self):
        """The build's last one decides, so a later one takes the sets their ground (gate rule F). Held or not."""
        for held in (False, True):
            with self.subTest(held=held):
                self.setUp()
                self.stim(AFTER)
                if held:
                    self.hold(AFTER, AFTER)
                self.refused(f"{AFTER}: a stimulus run after the sets had begun")

    def test_the_last_stimulus_run_has_to_have_passed_by_everything_that_its_report_says(self):
        gate = dict(name="G8", verdict="no data", detail="")
        for name, more in (("ok", dict(ok=False)), ("error", dict(error="the world did not come up")),
                           ("logs_error", dict(logs_error="x")), ("stopped", dict(stopped=False)),
                           ("stopped", dict(stopped=1)), ("gates", dict(gates=[])),
                           ("gates: G8 no data", dict(gates=[gate])),
                           ("gates: G8 report", dict(gates=[dict(gate, verdict="report")])), ("format", dict(format=9)),
                           ("kind", dict(kind="dojo-tott-stim")), ("out", dict(out="F:/x/another")),
                           ("rows: .*hash", dict(rows={"creature": "9"})),
                           ("preflight", dict(preflight=dict(self.preflight, ok=False)))):
            with self.subTest(name=name, more=str(more)):
                self.setUp()
                shutil.rmtree(self.runs / STIM)
                self.stim(STIM, **more)
                self.refused(rf"{STIM}: {name}")

    def test_the_last_stimulus_run_can_be_read(self):
        self.answer()
        path = self.runs / STIM / "report.json"
        self.refused(f"{STIM}/report.json: it can't be read whole",
                     change=lambda: path.write_text("{", encoding="utf-8"))
        self.refused(f"{STIM}: its report.json is missing", change=path.unlink)

    def test_merges_that_nobody_can_tell_are_not_none(self):
        """The judge's own code says so where git can't answer, and the report then lists none."""
        checks = records.part("sets")

        def ask(*args, asked=checks.ask):
            return dict(asked(*args), merges={"said": None})
        with mock.patch.object(checks, "ask", ask):
            self.refused("merges: nobody can tell")

    def test_a_failing_line_in_any_run_of_the_build_refuses(self):
        self.stim(OLDER, dict(LINES, restart=[FAILS]))
        self.refused(f"G8.*{OLDER}")
        self.setUp()
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        self.stim(OLDER, dict(LINES, restart=[FAILS]), source=other)
        self.goes_on()  # another build's

    def test_a_cut_report_never_hides_what_its_own_judge_had_failed(self):
        """What it kept as it went stood in for it, and that says nothing of a gate (C10)."""
        self.stim(OLDER, ok=False, gates=[dict(name="G8", verdict="fail", detail="restart: not attackable")])
        folder = self.runs / OLDER
        (folder / "progress.json").write_text(json.dumps(dict(
            kind="dojo-brc-stim", source=self.source, rows=self.report["rows"], stimuli=[])), encoding="utf-8")
        self.refused(f"failing stimulus line, G8 in {OLDER}")
        text = (folder / "report.json").read_text(encoding="utf-8")
        (folder / "report.json").write_text(text[:-40], encoding="utf-8")
        self.refused(f"{OLDER}/report.json: it can't be read whole")

    def test_a_run_whose_lines_nobody_could_read_needs_a_person_s_clearing(self):
        self.stim(OLDER, stimuli=[dict(name="wipe", void="its marks are missing",
                                       observation=dict(lines=LINES["wipe"]))])
        self.refused(OLDER)
        (self.runs / OLDER / "cleared.json").write_text(json.dumps(
            dict(run=OLDER, reason="the log's own count", by="PM")), encoding="utf-8")
        self.goes_on()

    def test_a_clearing_nobody_can_read_refuses_beside_a_run_that_needs_none(self):
        self.stim(OLDER)
        self.goes_on()
        for text in ("{", "[]", ""):
            with self.subTest(text=text):
                (self.runs / OLDER / "cleared.json").write_text(text, encoding="utf-8")
                self.refused(f"{OLDER}/cleared.json: it can't be read whole")

    def test_the_judge_s_own_code_is_asked_and_what_it_can_t_say_refuses(self):
        """Never this checkout's: a judge whose reader raises refuses here too. An error read as "no failing line"."""
        path = self.repo / "dojo" / "leeroy_dojo" / "realm" / "sets.py"
        kept = path.read_text(encoding="utf-8")
        try:
            for name in ("voids", "failing", "uncleared", "rows_unknown", "stim_report", "attempts", "judge"):
                with self.subTest(name=name):
                    self.setUp()
                    raises = f"\n\ndef {name}(*args, **kw):\n    raise VoidsUnread('this judge reads nothing')\n"
                    stricter = self.commit(kept + raises, "dojo/leeroy_dojo/realm/sets.py", title=name)
                    git(self.repo, "update-ref", "refs/remotes/origin/main", stricter)
                    self.judged_by(stricter)
                    self.approvals = [f"merges 901 {self.merged} it only adds a line"]
                    self.report["merges"] = [dict(number=901, commit=self.merged, title="Both sides", sides="both")]
                    self.refused("this judge reads nothing")
        finally:
            git(self.repo, "update-ref", "refs/remotes/origin/main", self.merged)
            path.write_text(kept, encoding="utf-8")

    def test_a_judge_that_would_write_into_the_folder_refuses(self):
        """Its judgment may keep something in the folder that this command doesn't know of."""
        path = self.repo / "dojo" / "leeroy_dojo" / "realm" / "sets.py"
        kept = path.read_text(encoding="utf-8")
        try:
            for writes in ("(out / 'x.json').write_text('x')", "os.replace(out / 'state.json', out / 'x.json')",
                           "(out / 'x').mkdir()", "os.remove(out / 'report.json')"):
                with self.subTest(writes=writes):
                    self.setUp()
                    more = f"\n\nof = judge\n\n\ndef judge(layout, table, out, *rest):\n    {writes}\n" \
                           "    return of(layout, table, out, *rest)\n"
                    other = self.commit(kept + more, "dojo/leeroy_dojo/realm/sets.py", title=writes)
                    git(self.repo, "update-ref", "refs/remotes/origin/main", other)
                    self.judged_by(other)
                    self.approvals = [f"merges 901 {self.merged} it only adds a line"]
                    self.report["merges"] = [dict(number=901, commit=self.merged, title="Both sides", sides="both")]
                    self.refused("judge, again: .*may not write")
                    self.assertEqual({p.name for p in (self.runs / SETS).iterdir()},
                                     {"report.json", "state.json", "s1", "s2"})
        finally:
            git(self.repo, "update-ref", "refs/remotes/origin/main", self.merged)
            path.write_text(kept, encoding="utf-8")


BEFORE, TESTED, FOLLOWS, THRONE = records.BEFORE, records.TESTED, records.FOLLOWS, records.THRONE
FULL_RUN, ELSEWHERE = "20261220_070000-brc-full-99999999", "20261220_070000-tott-tries-x-1234abcd"


class WorldTest(JudgedCase):
    """Every world of the sets and of the build's stimuli ended in order, or the PM signs the crash with its cause."""

    def crash(self, name, path):
        return lambda: f"crash {name} {sha(path)} the maps were unloaded twice"

    def test_a_world_of_the_sets_that_did_not_end_in_order_needs_its_line(self):
        """The report says nothing of a crash at its shutdown (I7)."""
        no_auth = ENDED.rsplit("Closing down DatabasePool 'dojobrc_auth'", 1)[0].strip()
        for n, out in ((1, "worldserver-20261220_120100.out"), (2, "worldserver-20261220_130100.out")):
            for end in (HALTED, CRASHED, f"{CLOSED}\n{HALTING}",  # both lines, in the other order
                        no_auth, f"one said: {HALTING}\n{CLOSED}", f"{HALTING}\none said: {CLOSED}"):
                with self.subTest(n=n, end=end[-20:]):
                    self.setUp()
                    self.ends[SETS, n] = end
                    self.refused(rf"crash: no signed line for {out} \w{{64}} \(.*{SETS}.*outside the code that")
                    self.approvals = [self.crash(out, self.realm.logs / out)]
                    self.assertIn(out, self.goes_on())

    def test_a_crash_of_the_server_refuses_whatever_is_signed(self):
        """As by the simpler rule: a `crash` line is for a world whose end was none (PM, 2027-01-01)."""
        for folder, n, out in ((SETS, 1, "worldserver-20261220_120100.out"),
                               (STIM, 0, "worldserver-20261220_100100.out")):
            for word in ("ABORTED", "ASSERTION FAILED", "FATAL ERROR"):
                with self.subTest(folder=folder, word=word):
                    self.setUp()
                    end = f"a line before it\n>> {word}\n\nand where it was"
                    if n:
                        self.ends[folder, n] = end
                    else:
                        shutil.rmtree(self.runs / folder)
                        self.stim(folder, ends=(end, ENDED))
                    self.approvals = [self.crash(out, self.realm.logs / out)]
                    self.refused(f"{folder}: the server crashed, and no signed line lifts that: {out} says itself why "
                                 "it ended")

    def test_so_does_one_in_any_run_of_the_build_whatever_was_played(self):
        """No line names a full run or another dungeon's test here, and it was the same server."""
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        for folder in (FULL_RUN, ELSEWHERE):
            with self.subTest(folder=folder):
                self.setUp()
                self.sessions(folder, ends=(ENDED, ">> ABORTED"))
                self.refused(f"{folder}: the server crashed, and no signed line lifts that: worldserver-20261220_072100"
                             ".out says itself why it ended")
                self.sessions(folder, ends=(ENDED, ENDED))
                self.assertIn("crash dumps from the time of this build's runs: none in ", self.goes_on())
                dump = self.realm.dump(7.5)  # an access violation leaves no word in the output
                self.refused(f"{folder}: the server crashed, and no signed line lifts that: {re.escape(dump.name)}")
                dump.unlink()
                self.sessions(folder, ends=(ENDED, ">> ABORTED"), source=other)
                self.goes_on()  # another build's

    def test_a_world_that_ended_without_a_word_in_any_run_of_the_build_needs_its_line(self):
        """One that somebody killed in the middle of a hang looks like that (PM, 2027-01-01)."""
        for folder in (FULL_RUN, ELSEWHERE):
            for end, up, how in ((CRASHED, True, "did not end in order"), (HALTED, True, "did not end in order"),
                                 (ENDED, False, "never came up")):
                with self.subTest(folder=folder, end=end[-20:], up=up):
                    self.setUp()
                    self.sessions(folder)
                    out = self.realm.world("07:30", end, up=up)
                    self.refused(f"crash: no signed line for {out.name} {sha(out)} [(]a world of {folder} that {how}; "
                                 ".*outside the code that")
                    self.approvals = [f"crash {out.name} {sha(out)} the power went out here"]
                    self.assertIn(f"  used: {self.approvals[0]}\n    for: a world of {folder} that {how}; ",
                                  self.goes_on())

    def test_only_the_newest_restart_test_explains_the_world_that_it_killed(self):
        older, newest = self.beside_file["restart"].parent.name, self.restarted(20)
        self.put_beside("restart", newest, newest.parent, newest.read_text(encoding="utf-8"))
        self.approvals = [f"restart_run {older} a bot was missing and we tried again"]
        out = self.realm.logs / "worldserver-20261220_184100.out"
        self.assertNotIn("worldserver-20261220_204100.out", self.refused(f"crash: no signed line for {out.name} "))
        self.approvals.append(f"crash {out.name} {sha(out)} that test killed it on purpose")
        self.assertIn(f"not in order: {out.name}, worldserver-20261220_204100.out, by the restart test\n",
                      self.goes_on())

    def test_a_world_that_hung_in_any_run_of_the_build_needs_its_line(self):
        """It ends in order all the same, so nothing else asks about it (PM, 2027-01-01)."""
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        for at, out, source in (("12:20:00", "worldserver-20261220_120100.out", None),
                                ("10:04:00", "worldserver-20261220_100100.out", None),
                                ("07:10:00", "worldserver-20261220_070100.out", None),
                                ("07:10:00", "worldserver-20261220_070100.out", other)):
            with self.subTest(out=out, other=bool(source)):
                self.setUp()
                self.sessions(ELSEWHERE, source=source)
                self.assertRegex(self.goes_on(), r"(?m)^ticks above 1 s in the \d+ worlds of this build: none$")
                self.realm.tick(at, 23832)
                if source is None:
                    self.refused(f"hang: no signed line for {out} 2026-12-20 {at} 23832ms [(]a tick of 23.8 s")
                    self.approvals = [f"hang {out} 2026-12-20 {at} 23832ms a setting that live has off"]
                self.goes_on()

    def test_ticks_nobody_can_read_refuse(self):
        self.refused("claude-brc: whether a world of it hung can't be told from its Ticks.log [(]FileNotFoundError",
                     change=(self.realm.logs / "Ticks.log").unlink)

    def test_what_the_guard_held_is_no_hang(self):
        """By a copy of its own events, which a signed line names."""
        events = self.data / "events.jsonl"
        events.write_text("".join(json.dumps(dict(
            t=(began(SETS) + timedelta(minutes=minute)).timestamp(), at=f"12:{minute}:00", event=what, reason="a game",
            procs=[dict(pid=1, instance="claude-brc", kind="world", name="a.exe")])) + "\n"
            for minute, what in ((10, "suspend"), (20, "resume"))), encoding="utf-8")
        self.realm.tick("12:20:01", 601000)
        self.refused("hang: no signed line for worldserver-20261220_120100.out 2026-12-20 12:20:01 601000ms")
        self.approvals = [f"holds {events} {sha(events)}"]
        self.assertIn("ticks above 5 s that the guard's hold explains: 2026-12-20 12:20:01 601 s in worldserver-"
                      "20261220_120100.out\n", self.goes_on())

    def test_a_run_of_any_kind_that_nobody_can_read_may_be_the_build_s(self):
        run = self.sessions(ELSEWHERE)
        self.goes_on()
        (run / "state.json").write_text("{", encoding="utf-8")
        self.refused(f"{ELSEWHERE}/state.json: it can't be read whole")
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        for name in ("progress.json", "live-report.json", "rounds-report.json", "control-report.json"):
            with self.subTest(name=name):
                (run / name).write_text(json.dumps(dict(source=other)), encoding="utf-8")
                self.assertIn(f"{ELSEWHERE} is another build's, and its state.json can't be read", self.goes_on())
                (run / name).unlink()

    def test_a_world_of_any_run_whose_output_is_gone_needs_its_line(self):
        """Nobody knows how it ended any more."""
        for folder in (FULL_RUN, ELSEWHERE):
            with self.subTest(folder=folder):
                self.setUp()
                self.sessions(folder)
                (self.realm.logs / "worldserver-20261220_070100.out").unlink()
                self.refused(f"crash: no signed line for {folder}/s1 none [(]{folder}: s1: no output of its world is "
                             "there; signed only with a cause")
                self.approvals = [f"crash {folder}/s1 none somebody cleaned up the disk"]
                self.goes_on()
                (self.runs / folder / "s1" / "Server.log").write_text(CRASHED, encoding="utf-8")
                self.refused(f"{folder}: its s1/Server.log is another one than it kept")

    def test_a_kept_log_that_is_gone_says_nothing_that_the_output_does_not(self):
        """Where no pass rests on the run: it could never go live again."""
        for folder in (FULL_RUN, ELSEWHERE, THRONE):
            with self.subTest(folder=folder):
                self.setUp()
                if folder == THRONE:
                    self.stim(folder)
                else:
                    self.sessions(folder)
                next((self.runs / folder).glob("*/Server.log")).unlink()
                self.goes_on()
                for out in self.realm.logs.glob("worldserver-20261220_0[67]*.out"):
                    out.unlink()
                self.refused(f"crash: no signed line for {folder}(/s1)? none ")

    def test_the_stimuli_of_another_dungeon_are_asked_for_their_worlds_too(self):
        """They keep no state. Three dungeons were played on one build in one night (2027-01-02)."""
        self.stim(THRONE)
        self.goes_on()
        (self.realm.logs / "worldserver-20261220_060100.out").unlink()
        self.refused(f"crash: no signed line for {THRONE} none [(]{THRONE}: 1 outputs of its worlds for 2 sessions; "
                     "signed only with a cause")
        self.approvals = [f"crash {THRONE} none somebody cleaned up the disk"]
        self.goes_on()
        self.realm.world("06:40")  # somebody's, after its report
        self.goes_on()
        log = self.runs / THRONE / "after-restart" / "Server.log"
        log.write_text(CRASHED, encoding="utf-8")
        self.refused(f"{THRONE}: its after-restart/Server.log is another one than it kept")
        self.approvals = []
        shutil.rmtree(self.runs / THRONE)
        self.stim(THRONE, kept=CRASHED)
        self.refused(f"crash: no signed line for {THRONE}/after-restart/Server.log")

    def test_a_runner_that_was_stopped_leaves_one_world_without_a_log(self):
        """It lists its logs only in its report, and it keeps one when the world has ended. Perhaps there was no such
        world: between two it may wait for hours until nobody plays. And none that began after its last record stands
        in for it."""
        for run in (THRONE, OLDER):
            with self.subTest(run=run):
                self.setUp()
                self.stopped(run)
                self.realm.world(began(run) + timedelta(minutes=40))  # somebody's
                self.goes_on()
                first, last = (self.realm.logs / f"worldserver-{began(run) + timedelta(minutes=n):{records.STAMP}}.out"
                               for n in (1, 11))
                last.unlink()
                unknown = f"crash: no signed line for {run} none [(]nobody knows whether {run} had one world more"
                self.refused(unknown)
                self.approvals = [f"crash {run} none it was stopped while it waited for a game to end"]
                self.goes_on()
                self.approvals = []
                first.unlink()
                self.assertNotIn("nobody knows", self.refused(f"{run}: 0 outputs of its worlds for 1 sessions"))
                (self.runs / run / "before-restart" / "Server.log").unlink()
                self.refused(unknown)

    def test_one_that_wrote_its_report_had_no_more_than_that_says(self):
        """What it wrote down as it went stays beside it."""
        for run in (THRONE, OLDER):
            report = self.stim(run)
            records.stim.save_progress(report.parent, json.loads(report.read_text(encoding="utf-8")))
        self.goes_on()

    def test_a_list_of_logs_that_says_nothing_of_one_refuses(self):
        for name, of in (("before-restart", None), ("before-restart", "0" * 64), ("Server.log", None)):
            with self.subTest(name=name, of=of):
                self.setUp()
                self.stim(THRONE, native_logs={name: of})
                self.refused(f"{THRONE}: its worlds can't be read [(]ValueError: .*{name}")

    def test_a_boot_that_was_refused_had_no_world(self):
        """As the first one of 20261224_135519-tjs-stim-3e7f985c."""
        path = self.stim(THRONE)
        report = json.loads(path.read_text(encoding="utf-8"))
        report["native_logs"]["refused"] = {}
        path.write_text(json.dumps(report), encoding="utf-8")
        records.dated(path, began(THRONE) + timedelta(minutes=30))
        self.goes_on()

    def test_an_older_kind_of_run_names_its_one_world_s_logs_alone(self):
        self.stim(THRONE, ends=(ENDED,), native_logs={"Server.log": "0" * 64, "Ticks.log": "1" * 64})
        shutil.rmtree(self.runs / THRONE / "before-restart")  # it kept no log
        self.goes_on()
        (self.realm.logs / "worldserver-20261220_060100.out").unlink()
        self.refused(f"crash: no signed line for {THRONE} none [(]{THRONE}: 0 outputs of its worlds for 1 sessions")

    def test_the_restart_test_of_another_dungeon_lists_its_worlds(self):
        its = [dict(name=name, out=f"worldserver-20261220_{at}.out")
               for name, at in (("w1", 173500), ("w2", 174000))]
        self.server_named(TESTED, build=self.source["worldserver_sha256"], worlds=its[:1])
        self.log(self.runs / TESTED / "w1", end="cut")  # its copy of a world's log, and one line for that is enough
        self.goes_on()
        self.server_named(TESTED, build=self.source["worldserver_sha256"], worlds=its)
        self.refused(f"crash: no signed line for {TESTED}/{its[1]['out']} none [(]{TESTED}: {its[1]['out']} is gone; "
                     "signed only with a cause")
        self.approvals = [f"crash {TESTED}/{its[1]['out']} none somebody cleaned up the disk"]
        self.goes_on()

    def test_the_logs_that_such_a_restart_test_kept_are_counted_too(self):
        """Its list may lack a world."""
        its = [dict(name="w1", out="worldserver-20261220_173500.out")]
        for listed in ([], its):
            with self.subTest(listed=len(listed)):
                self.setUp()
                self.server_named(TESTED, build=self.source["worldserver_sha256"], worlds=listed)
                self.log(self.runs / TESTED / "w1")
                self.goes_on()
                self.log(self.runs / TESTED / "w2")
                self.refused(f"crash: no signed line for {TESTED} none [(]{TESTED}: 1 outputs of its worlds for 2 ")
        shutil.rmtree(self.runs / TESTED / "w2")
        (self.realm.logs / its[0]["out"]).unlink()
        self.approvals = [f"crash {TESTED}/{its[0]['out']} none somebody cleaned up the disk"]
        self.goes_on()  # one line for one world

    def test_no_line_is_asked_for_where_none_helps(self):
        """The sets' own check refuses for good, and so does that of their stimuli."""
        for out in ("20261220_120100", "20261220_100100"):
            with self.subTest(out=out):
                self.setUp()
                said = self.refused("outputs? of its world", change=(self.realm.logs / f"worldserver-{out}.out").unlink)
                self.assertNotIn(" none ", said)

    def test_a_run_whose_state_lacks_its_sessions_refuses(self):
        """It may have gone on beside later runs."""
        path = self.sessions(ELSEWHERE) / "state.json"
        whole = json.loads(path.read_text(encoding="utf-8"))
        for name, state in (*((gone, {key: of for key, of in whole.items() if key != gone})
                              for gone in ("runs", "sessions")), ("runs", {})):
            with self.subTest(name=name, empty=not state):
                path.write_text(json.dumps(state), encoding="utf-8")
                self.refused(f"{ELSEWHERE}: its worlds can't be read [(]KeyError: '{name}'[)]")

    def test_a_dump_in_the_time_of_an_empty_folder_refuses(self):
        """Nothing in it says whose run it was, so it may be this build's."""
        (self.runs / "20261220_173000-brc-something").mkdir()
        self.goes_on()
        dump = self.realm.dump(17.6)
        self.refused(f"20261220_173000-brc-something: the server crashed, and .* lifts that: {re.escape(dump.name)}")

    def test_another_build_s_restart_test_is_known_by_its_server(self):
        """A run's record has to name that server beside another commit, and none beside this one: the same commit can
        be built twice, and its servers have two hashes (PM, 2027-01-02)."""
        crashed = f"{TESTED}: the server crashed, and no signed line lifts that"
        self.server_named(TESTED, ">> ABORTED")
        whose = (f"; its report names the server {'9' * 8} and no build, so it counts as this one's until a run in "
                 "this data folder names that server beside its own")
        self.assertIn(whose, self.refused(crashed))
        self.another(BEFORE, worldserver_sha256="9" * 64)
        self.approvals = ["between 1 that build's own restart test, and it names no realm"]
        self.assertIn(f"{TESTED} names the server of build {'c' * 40}, and it is let go\n", self.goes_on())
        self.approvals = []
        for build in (self.source["worldserver_sha256"], "8" * 64, None, ["9" * 64]):
            with self.subTest(build=build):
                self.server_named(TESTED, ">> ABORTED", build=build)
                self.refused(crashed)
        self.server_named(TESTED, ">> ABORTED")
        self.sessions(ELSEWHERE, source=dict(self.source, worldserver_sha256="9" * 64))
        self.assertNotIn("its report names", self.refused(crashed))  # this build's too

    def test_one_that_names_no_server_is_nobody_s(self):
        for server in (None, ["9" * 64]):
            with self.subTest(server=server):
                self.setUp()
                self.server_named(TESTED, ">> ABORTED", build=None)
                self.another(BEFORE, worldserver_sha256=server)
                self.refused(f"{TESTED}: the server crashed, and no signed line lifts that")

    def test_any_record_of_a_run_may_name_that_server(self):
        self.server_named(TESTED, ">> ABORTED")
        run = self.another(BEFORE, worldserver_sha256="9" * 64)
        (run / "state.json").rename(run / "rounds-report.json")
        (run / "state.json").write_text("{", encoding="utf-8")
        self.approvals = ["between 1 that build's own restart test, and it names no realm"]
        self.assertIn(f"{BEFORE} is another build's, and its state.json can't be read", self.goes_on())

    def test_a_run_s_own_commit_counts_before_a_server_that_it_names(self):
        """Then it is no restart test."""
        self.another(BEFORE, worldserver_sha256="9" * 64)
        run = self.sessions(ELSEWHERE, ends=(">> ABORTED",))
        (run / "report.json").write_text(json.dumps(dict(build="9" * 64)), encoding="utf-8")
        self.refused(f"{ELSEWHERE}: the server crashed, and no signed line lifts that")

    def test_a_folder_that_is_taken_for_another_build_s_is_named(self):
        """It names no build, and a run of another one came after it, which may be a restart test."""
        lost = "20261219_170000-brc-something"
        (self.runs / lost).mkdir()
        (self.runs / lost / "state.json").write_text("{", encoding="utf-8")
        self.another(BEFORE, worldserver_sha256="9" * 64)
        self.refused(f"{lost}/state.json: it can't be read whole")
        self.server_named("20261219_200000-tjs-restart")
        self.assertIn(f"{lost} names no build that can be read, and it is taken for another one's: a run of that came "
                      "after it and before this build's first. Nobody asked how its worlds ended\n", self.goes_on())

    def free(self, *its):
        """What the page says of the worlds that are no run's."""
        return f"worlds that no run claims, between this build's runs and another's: {len(its)}: {', '.join(its)}\n"

    def whose(self, crashes, *its):
        """What is refused without the one line for all of them."""
        return (f"between: no signed line for {crashes} [(]crashes of the server between this build's runs and "
                f"another's, where no run claims them: {', '.join(map(re.escape, its))}; signed only if each was "
                f"another build's[)]; write: between {crashes} <which build it was, and how that is known, at least")

    def test_a_world_between_two_builds_is_named_and_a_crash_there_needs_one_line(self):
        """Somebody started it without a run's folder, and it may have been either build's (PM, 2027-01-02)."""
        again = self.another(BEFORE, ends=(CRASHED,)) / "progress.json"
        self.assertNotIn("no run claims", self.goes_on())  # the run's own
        late = began(BEFORE) + timedelta(hours=7)
        last = self.realm.world(late + timedelta(hours=1)).name
        again.write_text(json.dumps(dict(source=dict(revisions=dict(source="c" * 40)))), encoding="utf-8")
        records.dated(again, late + timedelta(hours=1, minutes=30))  # somebody judged the run anew
        for end, up, how in ((ENDED, True, "in order"), (CRASHED, True, "without a last word"),
                             (CRASHED, False, "never came up"), (">> ABORTED", True, "CRASHED")):
            with self.subTest(how=how):
                out = self.realm.world(late, end, up=up)
                if how == "CRASHED":
                    self.refused(self.whose(1, out.name))
                    self.approvals = ["between 1 the older build, its own first lines say so"]
                self.assertIn(self.free(f"{out.name} ({how})", f"{last} (in order)"), self.goes_on())
        self.realm.dump(-0.95)  # 23:03, and the last one ended at 23:05
        self.refused("approvals: a line lacks anything here that it fits: between 1 ")
        self.approvals = ["between 2 the older build, its own first lines say so"]
        self.assertIn(self.free(f"{out.name} (CRASHED)", f"{last} (CRASHED)"), self.goes_on())

    def test_a_dump_there_without_its_output_counts_as_well(self):
        self.another(BEFORE)
        dump = self.realm.dump(-6, "one.dmp")
        self.refused(self.whose(1, dump.name))
        self.approvals = ["between 1 the older build, its own first lines say so"]
        self.assertIn(self.free(f"{dump.name} (a crash without an output)"), self.goes_on())
        self.realm.dump(-8.78, "two.dmp")  # 15:13, when the run's own world was up
        self.goes_on()
        self.realm.world(began(BEFORE) + timedelta(minutes=25), minutes=6)
        records.dated(self.realm.dump(0, "three.dmp"), began(BEFORE) + timedelta(minutes=31, seconds=5))
        self.goes_on()  # its last world crashed as it was stopped, after the report

    def test_a_dump_is_the_world_s_that_was_up(self):
        self.another(BEFORE)
        first = self.realm.world(began(BEFORE) + timedelta(hours=7)).name
        second = self.realm.world(began(BEFORE) + timedelta(hours=7, minutes=5, seconds=30)).name
        records.dated(self.realm.dump(0), began(BEFORE) + timedelta(hours=7, minutes=5, seconds=50))
        self.approvals = ["between 1 the older build, its own first lines say so"]
        self.assertIn(self.free(f"{first} (in order)", f"{second} (CRASHED)"), self.goes_on())
        self.approvals = []
        records.dated(self.realm.dump(0), began(BEFORE) + timedelta(minutes=13))  # the run's own, from before both
        self.assertIn(self.free(f"{first} (in order)", f"{second} (in order)"), self.goes_on())

    def test_a_run_that_was_judged_anew_was_over_by_its_first_report(self):
        run = self.another(BEFORE)
        out = self.realm.world(began(BEFORE) + timedelta(hours=7), ">> ABORTED")
        for name, hours in (("report.20261219_153000.json", 0.5), ("report.json", 8), ("state.json", 8)):
            if name != "state.json":
                (run / name).write_text((run / "state.json").read_text(encoding="utf-8"), encoding="utf-8")
            records.dated(run / name, began(BEFORE) + timedelta(hours=hours))
        self.refused(self.whose(1, out.name))

    def test_a_run_s_own_session_is_its_own_after_its_report_too(self):
        """As 20261223_083856-tott-sets-49ef6247 had one."""
        run = self.another(BEFORE, ends=(ENDED, CRASHED))
        (run / "report.json").write_text((run / "state.json").read_text(encoding="utf-8"), encoding="utf-8")
        records.dated(run / "report.json", began(BEFORE) + timedelta(minutes=17))
        self.assertNotIn("no run claims", self.goes_on())
        state = json.loads((run / "state.json").read_text(encoding="utf-8"))
        held = began(BEFORE) + timedelta(minutes=40)  # a game held its start
        state["sessions"].append(dict(state["sessions"][0], name="s3", native_logs={}, started_at=held.timestamp()))
        state["runs"].append(dict(state["runs"][0], session="s3", record=dict(
            instance=8, startedAtMs=int((held + timedelta(minutes=17)).timestamp()) * 1000)))
        (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
        records.dated(run / "state.json", held + timedelta(minutes=30))
        self.realm.world(held + timedelta(minutes=15))
        self.assertNotIn("no run claims", self.goes_on())
        self.realm.world(began(BEFORE) + timedelta(hours=1), ">> ABORTED")
        self.refused("between: no signed line for 1 ")
        state = dict(source=dict(revisions=dict(source="c" * 40)), runs=None, sessions=None)  # nobody can read those
        (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.assertIn("worldserver-20261219_152100.out (without a last word)", self.sign_between())

    def test_another_build_s_session_without_a_run_claims_no_more_than_its_first_world(self):
        """And none if it never booted, as s3 of 20261224_231753-brc-diag-cec8970d, or if nobody knows it, since its
        runner was stopped while that start was held. What came after may have been this build's, started by hand."""
        hand = began(BEFORE) + timedelta(hours=7)
        for booted, before, own in ((False, 8, None), (True, 8, 1), (None, 8, None), (True, 11, None)):
            with self.subTest(booted=booted, before=before):
                self.setUp()
                run, start = self.another(BEFORE), hand - timedelta(minutes=before)
                state = json.loads((run / "state.json").read_text(encoding="utf-8"))
                state["sessions"].append(dict(state["sessions"][0], name="s2", native_logs={}, booted=booted,
                                              started_at=start.timestamp()))
                (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
                records.dated(run / "state.json", began(BEFORE) + timedelta(minutes=30))
                if own:
                    self.realm.world(start + timedelta(minutes=own))
                self.assertNotIn("no run claims", self.goes_on())
                out = self.realm.world(hand, ">> ABORTED")
                self.refused(self.whose(1, out.name))
                self.assertIn(self.free(f"{out.name} (CRASHED)"), self.sign_between())

    def elsewhere(self):
        """Another realm, and what a report says of a run there."""
        there = records.Realm(self.data / "elsewhere", "claude-brc-2")
        return there, dict(self.preflight, layout=str(there.layout))

    def test_another_build_s_run_claims_a_world_only_if_it_was_played_in_this_realm(self):
        """By its sessions or by the time of its records. Its report names its layout by the path, its state only by
        the hash of that file, and a run with both says which realm a hash is. If nobody knows, the world is named."""
        here, other, both = self.source["layout_sha256"], "6" * 64, "8" * 64
        for name, digest, preflight in (
                ("this one's hash", here, None), ("this one's path", None, lambda there: self.preflight),
                ("another's path", here, lambda there: there),
                ("another's hash", other, None), ("nobody's hash", "7" * 64, None), ("no hash", None, None),
                ("the hash of both", both, None),
                ("a hash of no form", [here], None), ("a path of no form", "7" * 64, lambda there: dict(layout=5)),
                ("a preflight of no form", "7" * 64, lambda there: "x")):
            with self.subTest(name=name):
                self.setUp()
                _, there = self.elsewhere()
                for day, (its, of) in enumerate(((other, there), (both, there), (both, self.preflight),
                                                 (None, self.preflight)), 15):  # what older runs say of each
                    known = self.another(f"202612{day}_090000-brc-control-88888888", layout_sha256=its)
                    source = json.loads((known / "state.json").read_text(encoding="utf-8"))["source"]
                    (known / "report.json").write_text(json.dumps(dict(source=source, preflight=of)), encoding="utf-8")
                run, second = self.another(BEFORE, layout_sha256=digest), began(BEFORE) + timedelta(minutes=40)
                state = json.loads((run / "state.json").read_text(encoding="utf-8"))
                state["sessions"].append(dict(state["sessions"][0], name="s2", native_logs={},
                                              started_at=second.timestamp()))
                state["runs"].append(dict(state["runs"][0], session="s2", record=dict(
                    instance=8, startedAtMs=int((second + timedelta(seconds=90)).timestamp()) * 1000)))
                (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
                if preflight:
                    (run / "report.json").write_text(json.dumps(dict(
                        source=state["source"], preflight=preflight(there))), encoding="utf-8")
                for path in run.glob("*.json"):
                    records.dated(path, began(BEFORE) + timedelta(minutes=30))
                outs = [self.realm.world(began(BEFORE) + timedelta(minutes=n), ">> ABORTED").name for n in (20, 41)]
                if name.startswith("this one's"):
                    self.assertNotIn("no run claims", self.goes_on())
                else:
                    self.refused(self.whose(2, *outs))

    def test_a_run_of_this_build_in_another_realm_answers_for_no_world_of_this_one(self):
        """Its own check looks for its worlds there. So somebody else has to ask for those here, whatever came next."""
        last = "20261220_200000-tott-tries-x-1234abcd"
        for name, after in (("nothing", None), ("its own", self.sessions), ("another's", self.another)):
            with self.subTest(name=name):
                self.setUp()
                realm, there = self.elsewhere()
                run = self.sessions(last)
                (self.realm.logs / "worldserver-20261220_200100.out").unlink()
                realm.world("20:01", minutes=15)
                (run / "report.json").write_text(json.dumps(dict(source=self.source, preflight=there)),
                                                 encoding="utf-8")
                for path in run.glob("*.json"):
                    records.dated(path, began(last) + timedelta(minutes=30))
                if after:
                    after(FOLLOWS)
                self.assertNotIn("no run claims", self.goes_on())
                out = self.realm.world("20:05", ">> ABORTED")
                self.refused(self.whose(1, out.name))
                self.assertIn(self.free(f"{out.name} (CRASHED)"), self.sign_between())

    def sign_between(self):
        self.approvals = ["between 1 the older build, its own first lines say so"]
        return self.goes_on()

    def test_without_an_older_build_everything_before_the_first_run_is_asked(self):
        out = self.realm.world(began(BEFORE), ">> ABORTED")
        self.refused(self.whose(1, out.name))
        self.assertIn(self.free(f"{out.name} (CRASHED)"), self.sign_between())

    def test_a_crash_behind_this_build_s_last_run_is_not_its_own_either(self):
        """The next build was started in the same realm while this one waited for its release."""
        last = "20261220_200000-tott-tries-x-1234abcd"
        records.dated(self.sessions(last) / "state.json", began(last) + timedelta(minutes=30))
        out = self.realm.world(began(SETS) + timedelta(hours=10), ">> ABORTED")
        dump = self.realm.dump(22.03)
        against = f"{last}: the server crashed, and no signed line lifts that"
        self.refused(against)  # no other build's run came after it
        self.another(FOLLOWS)
        self.refused(self.whose(1, out.name))
        self.assertIn(self.free(f"{out.name} (CRASHED)"), self.sign_between())
        out.unlink()
        self.assertIn(self.free(f"{dump.name} (a crash without an output)"), self.sign_between())
        early = self.realm.world(began(BEFORE), ">> ABORTED")
        self.refused(self.whose(2, early.name, dump.name))
        report = self.runs / last / "live-report.json"
        report.write_text("{}", encoding="utf-8")
        records.dated(report, began(SETS) + timedelta(hours=11))  # this build's run wasn't over
        self.approvals = []
        self.refused(against)

    def test_one_between_two_runs_of_this_build_stays_with_the_first(self):
        last = "20261220_200000-tott-tries-x-1234abcd"
        records.dated(self.sessions(last) / "state.json", began(last) + timedelta(minutes=30))
        self.realm.world(began(SETS) + timedelta(hours=10), ">> ABORTED")
        self.sessions("20261221_000000-tott-tries-x-5678abcd")
        self.assertNotIn("between:", self.refused(f"{last}: the server crashed, and no signed line lifts that"))

    def test_what_was_asked_of_such_a_world_before_is_still_asked(self):
        """The sets' own checks count every world up to the next run's folder, and the one line takes none from them."""
        between = "between 1 the older build, its own first lines say so"
        self.stim(OLDER)
        for at, after, run in (("14:40", "20261220_144500-tott-stim-88888888", SETS),
                               ("09:40", "20261220_094500-tott-stim-88888888", OLDER)):
            for end, lines in ((CRASHED, []), (">> ABORTED", [between])):
                with self.subTest(run=run, end=end):
                    out = self.realm.world(at, end)
                    dates = lambda: [records.dated(self.runs / run / name, began(run) + timedelta(
                        hours=2, minutes=30)) for name in ("report.json", "state.json") if run == SETS]
                    self.another(after)
                    self.approvals = [*lines]
                    self.refused(f"crash: no signed line for {out.name} {sha(out)} ", change=dates)
                    self.approvals = [*lines, self.crash(out.name, out)]
                    self.goes_on(change=dates)
                    out.unlink()
                    shutil.rmtree(self.runs / after)
        self.another(FOLLOWS)
        dump = self.realm.dump(22.03)
        self.approvals = [between]
        self.refused(f"a time in which no world crashed: {re.escape(dump.name)}")  # the newest restart test's own

    def test_a_session_of_this_build_that_runs_on_beside_another_s_is_its_own(self):
        """And so is every world until that run was over."""
        run = self.sessions(ELSEWHERE)
        state = json.loads((run / "state.json").read_text(encoding="utf-8"))
        start = began(BEFORE) + timedelta(days=3)
        state["sessions"].append(dict(state["sessions"][0], name="s2", native_logs={}, started_at=start.timestamp()))
        (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.realm.world(start + timedelta(minutes=1))
        self.another("20261222_120000-brc-control-88888888")
        self.sessions("20261223_120000-tott-tries-x-1234abcd")
        self.assertNotIn("no run claims", self.goes_on())
        self.realm.world(start + timedelta(hours=1), ">> ABORTED")
        self.refused(f"{ELSEWHERE}: the server crashed, and no signed line lifts that")

    def test_without_the_server_s_own_folder_nobody_knows_of_a_dump(self):
        self.another(BEFORE)
        self.realm.server.unlink()
        said = self.refused(f"{SETS}: its worlds can't be read [(]ValueError: no worldserver.exe in ")
        self.assertIn("the worlds between two builds can't be read (ValueError: no worldserver.exe in ", said)

    def test_so_does_the_log_that_the_sets_kept_of_a_session(self):
        self.ends[SETS, "s2"] = HALTED
        self.refused(f"crash: no signed line for {SETS}/s2/Server.log")
        self.approvals = [self.crash(f"{SETS}/s2/Server.log", self.runs / SETS / "s2" / "Server.log")]
        self.goes_on()

    def test_and_every_world_of_the_build_s_stimuli(self):
        for folder, more in ((STIM, dict(ends=(ENDED, HALTED))), (STIM, dict(kept=HALTED)),
                             (OLDER, dict(ends=(CRASHED, ENDED)))):
            with self.subTest(folder=folder, more=list(more)):
                self.setUp()
                shutil.rmtree(self.runs / folder, ignore_errors=True)
                self.stim(folder, **more)
                self.refused(f"crash: no signed line for .*{folder}")
        self.setUp()
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        self.stim(OLDER, ends=(CRASHED, ENDED), source=other)
        self.goes_on()  # another build's

    def test_the_deciding_stimulus_run_has_an_output_for_each_of_its_worlds(self):
        """The logs that it kept say how they ended too, but a world that isn't there may have ended in any way."""
        first, second = (self.realm.logs / f"worldserver-20261220_10{minute}100.out" for minute in ("0", "1"))
        for gone in ((first,), (second,), (first, second)):
            with self.subTest(gone=len(gone), first=gone[0].name):
                self.setUp()
                self.refused(rf"{STIM}: {2 - len(gone)} outputs of its worlds for 2 sessions",
                             change=lambda: [(self.realm.logs / path.name).unlink() for path in gone])
        self.setUp()
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM, native_logs={})
        self.refused(rf"{STIM}: 2 outputs of its worlds for 0 sessions")

    def test_an_older_stimulus_run_s_worlds_are_all_asked_too(self):
        """Its kept log shows a crash though the output is gone or whole (C9)."""
        outs = [self.realm.logs / f"worldserver-20261220_09{minute}100.out" for minute in ("0", "1")]
        for gone in ((), outs[:1], outs):
            with self.subTest(gone=len(gone)):
                self.setUp()
                self.stim(OLDER, kept=HALTED)
                said = self.refused(rf"crash: no signed line for {OLDER}/before-restart/Server.log", change=lambda: [
                    (self.realm.logs / path.name).unlink() for path in gone])
                self.assertEqual(f"{OLDER}: {2 - len(gone)} outputs of its worlds for 2 sessions" in said, bool(gone))
        self.setUp()
        self.stim(OLDER, native_logs={})  # killed before it wrote down which logs it had kept
        self.goes_on()
        self.log(self.runs / OLDER / "after-restart", HALTED)
        self.refused(rf"crash: no signed line for {OLDER}/after-restart/Server.log")
        self.setUp()
        self.stim(OLDER)
        self.refused(f"{OLDER}: its before-restart/Server.log is missing",
                     change=(self.runs / OLDER / "before-restart" / "Server.log").unlink)

    def test_a_run_in_another_realm_is_looked_for_there(self):
        """Its own report names it (C9)."""
        there = records.Realm(self.data / "elsewhere", "claude-brc-2")
        there.world("09:01", CRASHED)
        there.world("09:11")
        preflight = dict(self.preflight, layout=str(there.layout))
        self.stim(OLDER, ends=(), preflight=preflight)
        self.refused(rf"crash: no signed line for worldserver-20261220_090100.out \w{{64}} \(.*{OLDER}")

    def test_a_run_without_a_build_in_one_of_its_records_may_be_this_one_s(self):
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        self.stim(OLDER, ends=(CRASHED, ENDED), source=other)
        self.goes_on()
        (self.runs / OLDER / "progress.json").write_text(json.dumps(dict(kind="dojo-brc-stim")), encoding="utf-8")
        self.refused(f"crash: no signed line for .*{OLDER}")

    def test_a_stimulus_run_nobody_can_read_hides_no_crash(self):
        """Unless its folder says that it was another build's."""
        self.stim(OLDER, ends=(CRASHED, ENDED))
        self.refused(f"crash: no signed line for .*{OLDER}")
        report = self.runs / OLDER / "report.json"
        report.write_text("{", encoding="utf-8")
        self.refused(f"{OLDER}/report.json: it can't be read whole")
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        (self.runs / OLDER / "progress.json").write_text(json.dumps(dict(
            kind="dojo-brc-stim", source=other, rows={"creature": "1"}, stimuli=[])), encoding="utf-8")
        del self.report["attempts"]  # the judge finds none of its there now
        self.assertIn(f"{OLDER} is another build's, and its report.json can't be read", self.goes_on())

    def test_an_output_whose_name_tells_no_time_refuses(self):
        """Its world may be any run's, and it may have crashed."""
        for name in ("worldserver-20261220_18.out", "worldserver-.out"):
            with self.subTest(name=name):
                self.setUp()
                (self.realm.logs / name).write_text(CRASHED, encoding="utf-8")
                self.refused(f"nobody knows when the world of {name} began")

    def test_a_boot_that_was_refused_had_no_world(self):
        """The runner keeps its session all the same, without a Server.log (I18)."""
        gone = dict(ok=False, error="fg_game: busy at the 14400 s cap", gates=[dict(name="G8", verdict="no data")])
        for ends, logs, more in (((), {"before-restart": {"Ticks.log": "0" * 64}}, dict(stimuli=[])),
                                 ((ENDED,), {"after-restart": {}}, {})):
            with self.subTest(ends=len(ends)):
                self.setUp()
                self.stim(OLDER, ends=ends, **gone, **more)
                path = self.runs / OLDER / "report.json"
                said = json.loads(path.read_text(encoding="utf-8"))
                said["native_logs"].update(logs)
                path.write_text(json.dumps(said), encoding="utf-8")
                records.dated(path, began(OLDER) + timedelta(minutes=30))
                self.goes_on()

    def test_a_crash_after_the_stimuli_s_report_is_asked_too(self):
        """Somebody started that world by hand, and it is none of the run's own."""
        self.refused("crash: no signed line for worldserver-20261220_104500.out",
                     change=lambda: self.realm.world("10:45", CRASHED))

    def test_an_older_stimulus_run_without_its_list_goes_by_the_logs_it_kept(self):
        self.stim(OLDER, native_logs={})
        self.refused(f"{OLDER}: 1 outputs of its worlds for 2 sessions",
                     change=(self.realm.logs / "worldserver-20261220_090100.out").unlink)

    def test_a_world_that_somebody_started_by_hand_in_the_run_s_time_counts_too(self):
        self.refused("crash: no signed line for worldserver-20261220_123000.out",
                     change=lambda: self.realm.world("12:30", CRASHED))

    def test_a_world_that_never_came_up_is_signed_like_a_crash(self):
        """In any run of the build, in order or not: it played nothing, so it hides no result (PM, 2026-12-31)."""
        def world(at, end):
            return lambda: self.realm.world(at, end, up=False)
        for at, folder in (("12:30", SETS), ("10:30", STIM), ("09:30", OLDER), ("11:30", EARLIER)):
            for end in (ENDED, CRASHED):
                with self.subTest(folder=folder, end=end[-20:]):
                    self.setUp()
                    self.stim(OLDER)
                    self.play(EARLIER, dict(self.passed(self.source)[0], attempts=[]), self.passed(self.source)[1],
                              sessions=1, minutes=10)
                    out = f"worldserver-20261220_{at.replace(':', '')}00.out"
                    self.refused(rf"crash: no signed line for {out} \w{{64}} \(.*{folder} that never came up",
                                 change=world(at, end))
                    self.approvals = [self.crash(out, self.realm.logs / out)]
                    self.goes_on(change=world(at, end))

    def test_an_output_that_is_older_than_its_own_start_refuses(self):
        out = self.realm.logs / "worldserver-20261220_120100.out"
        self.refused(f"{out.name} was last written before it began",
                     change=lambda: records.dated(out, began(SETS)))
        self.sessions(ELSEWHERE)
        out = self.realm.logs / "worldserver-20261220_070100.out"
        self.refused(f"{ELSEWHERE}: {out.name} was last written before it began",
                     change=lambda: records.dated(out, began(ELSEWHERE)))

    def test_worlds_after_the_next_run_s_folder_are_none_of_this_one_s_but_for_its_own_sessions(self):
        """Sets that go on after a break run on beside later folders. That one's own world needs a line as its."""
        def between():
            (self.runs / "20261220_123000-brc-rounds-ffffffff").mkdir()
        said = self.refused("crash: no signed line for worldserver-20261220_124000.out .*a world of 20261220_123000-brc"
                            "-rounds-ffffffff ", change=lambda: (between(), self.realm.world("12:40", CRASHED)))
        self.assertNotIn(f"a world of {SETS}", said)
        self.setUp()
        self.ends[SETS, 2] = CRASHED
        self.refused("crash: no signed line for worldserver-20261220_130100.out", change=between)

    def test_the_world_of_a_resume_that_followed_soon_never_stands_for_the_session_before(self):
        """Their number doesn't show it: somebody started another one by hand."""
        self.play(SETS, None, self.state)
        self.state["sessions"] = [
            dict(name=f"s{n}", started_at=(began(SETS) + timedelta(minutes=5 * (n - 1), seconds=20)).timestamp(),
                 booted=True, native_logs=self.log(self.runs / SETS / f"s{n}")) for n in (1, 2)]

        def change():
            for at in ("120100", "130100"):
                (self.realm.logs / f"worldserver-20261220_{at}.out").unlink()
            self.realm.world("12:06")
            self.realm.world("12:30")
        self.refused("s1: no output of its world", change=change)

    def test_somebody_s_own_world_never_stands_for_a_session_s(self):
        """The first output of the session's time was taken for its world, however late it began (M11)."""
        def change():
            (self.realm.logs / "worldserver-20261220_120100.out").unlink()
            self.realm.world("12:30")
        self.refused("s1: no output of its world", change=change)

    def test_a_start_that_was_held_for_a_game_still_has_its_world(self):
        """Up to four hours. The world came up before the session's first run (I17)."""
        for minutes in (9, 45):
            with self.subTest(minutes=minutes):
                self.setUp()
                self.waits[SETS, 1] = minutes
                self.goes_on()

    def test_a_world_that_began_after_the_first_run_is_not_the_session_s(self):
        """However soon (M15)."""
        def change():
            (self.realm.logs / "worldserver-20261220_120100.out").unlink()
            self.realm.world("12:08", minutes=40)
        self.refused("s1: no output of its world", change=change)

    def test_the_guard_watched_the_world_that_the_runs_were_played_in(self):
        """Somebody had started another one while the session's own start was held."""
        self.waits[SETS, 1] = 45
        self.guard = WATCHED.replace("14:00:00", "12:30:00") + WATCHED.replace("10:00:00", "12:59:00")
        self.refused("the guard's watch over claude-brc's worldserver-20261220_124600.out",
                     change=lambda: self.realm.world("12:20"))

    def test_a_session_without_a_run_s_start_is_asked_for_a_world_that_began_soon(self):
        """Without any run nothing rests on its world, and how it ended is asked all the same."""
        for played, on in ((True, False), (False, True)):
            with self.subTest(played=played):
                self.setUp()
                self.waits[EARLIER, 1] = 20
                report, state = self.passed(self.source)
                runs = [dict(run, record=None) for run in state["runs"]] if played else []
                self.play(EARLIER, dict(report, ok=False, attempts=[]), dict(state, runs=runs), sessions=1, minutes=10)
                self.approvals = [
                    lambda: f"set_run {EARLIER} {sha(self.runs / EARLIER / 'report.json')} none its bots never came"]
                if on:
                    self.goes_on()
                    continue
                self.refused(rf"crash: no signed line for {EARLIER}/s1 none \({EARLIER}: s1: no output of its world")
                self.approvals.append(f"crash {EARLIER}/s1 none the start was held for a game")
                self.goes_on()  # nothing rests on that run, and nobody can bring its world back

    def test_sets_without_any_world_refuse(self):
        def none():
            for path in self.realm.logs.glob("worldserver-20261220_1[23]*.out"):
                path.unlink()
        self.state["sessions"] = [dict(name="s1", started_at=began(SETS).timestamp(), booted=False, native_logs={})]
        self.refused("sessions: none had a world", change=none)

    def test_logs_that_are_gone_refuse(self):
        for change, words in ((lambda: shutil.rmtree(self.realm.logs), "logs"),
                              ((self.realm.logs / "worldserver-20261220_130100.out").unlink, "s2.*no output"),
                              ((self.runs / SETS / "s1" / "Server.log").unlink, "s1/Server.log is missing"),
                              (lambda: self.log(self.runs / SETS / "s1", ENDED + "\nmore"),
                               "s1/Server.log is .*another"),
                              ((self.runs / STIM / "after-restart" / "Server.log").unlink, "after-restart/Server.log")):
            with self.subTest(words=words):
                self.answer()
                kept = self.keep()
                try:
                    self.refused(words, change=change)
                finally:
                    self.restore(kept)

    def keep(self):
        return {path: path.read_bytes() for path in self.data.rglob("*") if path.is_file()}

    def restore(self, kept):
        for path, data in kept.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def test_a_session_that_kept_no_log_refuses_unless_it_never_had_a_world(self):
        at = began(SETS)
        ran = [dict(name=f"s{n}", started_at=(at + timedelta(hours=n - 1, seconds=20)).timestamp(), booted=True,
                    boot_server_lines=2, boot_errors_lines=3, native_logs={}) for n in (1, 2)]
        self.state["sessions"] = ran
        self.refused("s1/Server.log")
        self.setUp()
        self.play(SETS, None, self.state)
        logs = {n: self.log(self.runs / SETS / f"s{n}") for n in (1, 2)}
        third = dict(name="s3", started_at=(at + timedelta(hours=2)).timestamp(), booted=False, native_logs={})
        self.state["sessions"] = [*(dict(s, native_logs=logs[n]) for n, s in enumerate(ran, 1)), third]
        self.goes_on()

    def third(self, **more):
        """These sets with a third session whose runner never wrote down whether its world came up."""
        run = self.play(SETS, None, self.state)
        shutil.copytree(run / "s1", run / "s3", ignore=shutil.ignore_patterns("Server.log"))
        ran = json.loads((run / "state.json").read_text(encoding="utf-8"))["sessions"]
        at = (began(SETS) + timedelta(hours=2)).timestamp()
        self.state["sessions"] = [*ran, dict(dict(name="s3", started_at=at, native_logs={}), **more)]
        self.report["boots"] += "booted" not in more  # as the judge counts them

    def test_a_session_of_which_nobody_knows_that_it_had_a_world_needs_its_line(self):
        """Its runner was stopped before it wrote that down. What isn't there is no "no" (PM, 2026-12-31)."""
        line = f"crash {SETS}/s3 none the runner was stopped while the start was held"
        for of in ({}, dict(booted=None)):
            for world in (None, "14:01"):
                with self.subTest(of=of, world=world):
                    self.setUp()
                    self.third(**of)
                    if world:  # one began in its time, and nobody knows whose it was
                        self.realm.world(world)
                    self.guard = WATCHED.replace("14:00:00", "20:00:00")
                    self.refused(f"crash: no signed line for {SETS}/s3 none \\(nobody knows whether s3 .*had a world"
                                 rf".*write: crash {SETS}/s3 none <.*, at least 3 words>")
                    self.approvals = [line]
                    self.goes_on()

    def test_one_that_a_run_was_begun_in_had_a_world(self):
        run = dict(set="A", seed=1, session="s3", plan="tp-99", record=None, manual=False, crashed=False)
        for more, of in ((dict(runs=[run]), {}), (dict(voids=[dict(run, void="game")]), {}), (dict(faults=[run]), {}),
                         (dict(inflight=run), {}), (dict(inflight=run), dict(booted=False))):  # whatever that says
            with self.subTest(more=[*more], of=of):
                self.setUp()
                self.third(**of)
                self.state.update({name: self.state[name] + said if isinstance(said, list) else said
                                   for name, said in more.items()})
                self.refused(f"REFUSED: {SETS}: s3: no output of its world is there")  # and no line signs that

    def test_a_word_on_the_start_that_is_no_yes_or_no_refuses(self):
        self.third(booted="yes")
        self.refused("state.json: an entry of it can't be read")


class BootTest(JudgedCase):
    """G1 reads the errors of every boot, and a file that is gone reads like a boot without one (C11)."""

    def boot(self, change, session="s1", name="Errors"):
        def of():
            path = self.runs / SETS / session / f"boot-{name}.log"
            data = path.read_bytes()
            path.unlink()
            if (now := change(data)) is None:
                return
            path.mkdir() if now == "folder" else path.write_bytes(now)
        return of

    def test_a_boot_log_that_is_not_as_it_was_kept_refuses(self):
        for name, how, change in (
                ("Errors", "gone", lambda data: None), ("Errors", "a folder", lambda data: "folder"),
                ("Errors", "cut to one line", lambda data: data.split(b"\n")[0] + b"\n"),
                ("Errors", "empty", lambda data: b""), ("Errors", "its last line cut", lambda data: data[:-3]),
                ("Errors", "without its last end", lambda data: data.rstrip()),
                ("Errors", "one line more", lambda data: data + b"x\n"), ("Server", "gone", lambda data: None),
                ("Server", "one line more", lambda data: data + b"x\n")):
            for session in ("s1", "s2"):
                with self.subTest(name=name, how=how, session=session):
                    self.setUp()
                    self.refused(f"{SETS}: its {session}/boot-{name}.log", change=self.boot(change, session, name))

    def test_an_error_that_g1_had_failed_on_never_goes_with_its_file(self):
        self.errors = ("Creature (Entry: 39665) has no model", *ERRORS[1:])
        self.refused("G1")
        self.assertRegex(self.refused("s1/boot-Errors.log", change=lambda: [
            self.boot(lambda data: None, session)() for session in ("s1", "s2")]), "s2/boot-Errors.log")

    def test_a_boot_without_an_error_kept_an_empty_log(self):
        self.errors = ()
        self.goes_on()
        self.refused("s2/boot-Errors.log", change=self.boot(lambda data: None, "s2"))

    def test_a_boot_that_the_judge_never_read_refuses_if_a_run_was_begun_in_it(self):
        """The judge leaves out a session that says it never booted. One that says nothing about it is read."""
        for booted in (False, None, ...):
            with self.subTest(booted=booted):
                self.setUp()
                self.play(SETS, None, self.state)
                ran = json.loads((self.runs / SETS / "state.json").read_text(encoding="utf-8"))["sessions"]
                said = dict(ran[0], booted=booted)
                self.state["sessions"] = [{k: v for k, v in said.items() if v is not ...}, ran[1]]
                if booted is ...:
                    self.goes_on()
                    continue
                self.report.update(boots=1, not_booted=1)
                self.refused(f"REFUSED: {SETS}: its state says that s1 never booted, and a run was begun in it")

    def test_a_state_that_counted_no_lines_refuses(self):
        self.play(SETS, None, self.state)
        ran = json.loads((self.runs / SETS / "state.json").read_text(encoding="utf-8"))["sessions"]
        self.state["sessions"] = [{k: v for k, v in session.items() if k != "boot_errors_lines"} for session in ran]
        self.refused("s1/boot-Errors.log")


class GuardTest(JudgedCase):
    """No file of the guard says that it held nothing or that it wasn't there. So its own `covered` has to say that it
    watched, for each world of the sets and of their stimuli from its start to its end."""

    def test_its_word_is_needed(self):
        self.guard = None
        self.refused("guard: no signed line")

    def test_it_watched_each_world_from_its_start_to_its_end(self):
        """The sets' ran from 12:01 to 12:51 and from 13:01 to 13:51."""
        watched = self.watched
        for said, on in ((watched("12:01:00", "13:51:00"), True), (watched("12:01:01", "13:51:00"), False),
                         (watched("12:01:00", "13:50:59"), False),
                         (watched("12:00:00", "12:51:00") + watched("13:01:00", "14:00:00"), True),
                         (watched("12:00:00", "12:50:00") + watched("12:50:30", "14:00:00"), False),
                         (watched("12:00:00", "12:51:00"), False),
                         (watched("12:00:00", "14:00:00", "claude-brc-2"), False),
                         (watched("12:00:00", "14:00:00", "claude-brc-2, claude-brc"), True),
                         (watched("12:00:00", "14:00:00") + "NOT WATCHED 2026-12-20 12:10:00 to 2026-12-20 12:20:00, "
                          "10.0 min\n", False), ("it watched all the time\n", False), ("", False), ("\n", False),
                         ("not " + watched("12:00:00", "14:00:00"), False)):
            with self.subTest(said=said):
                self.setUp()
                self.guard = said and said + watched("10:00:00", "11:00:00")
                self.assertEqual(self.answer()[0], 0 if on else 1)
                if not on:
                    self.refused("approvals: a line lacks .*guard|approvals: a line lacks its evidence")

    def watched(self, start, end, names="claude-brc"):
        return f"watched from 2026-12-20 {start} to 2026-12-20 {end}: {names}\n"

    def test_it_watched_the_stimuli_s_worlds_too(self):
        """From 10:01 to 10:06 and from 10:11 to 10:16. Some of their bars measure time (PM, 2026-12-31)."""
        for start, end, on in (("10:01:00", "10:16:00", True), ("10:01:01", "10:16:00", False),
                               ("10:01:00", "10:15:59", False), ("10:11:00", "10:16:00", False)):
            with self.subTest(start=start, end=end):
                self.setUp()
                self.guard = self.watched("12:00:00", "14:00:00") + self.watched(start, end)
                self.assertEqual(self.answer()[0], 0 if on else 1)
                if not on:
                    self.refused("approvals: a line lacks .*claude-brc's worldserver-20261220_10")

    def test_a_stimulus_run_in_another_realm_was_watched_there(self):
        there = records.Realm(self.data / "elsewhere", "claude-brc-2")
        there.world("10:01")
        there.world("10:11")
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM, ends=(), preflight=dict(self.preflight, layout=str(there.layout)))
        report = self.runs / STIM / "report.json"
        text = json.loads(report.read_text(encoding="utf-8"))
        text["native_logs"] = {name: self.log(self.runs / STIM / name) for name in ("before-restart", "after-restart")}
        report.write_text(json.dumps(text), encoding="utf-8")
        records.dated(report, began(STIM) + timedelta(minutes=30))
        self.refused("approvals: a line lacks .*claude-brc-2's worldserver-20261220_100100")
        self.guard = WATCHED + self.watched("10:00:00", "11:00:00", "claude-brc-2")
        self.goes_on()

    def test_the_line_that_is_missing_names_every_world_with_its_start_and_end(self):
        """A wrong file was told about one of them a try (M7)."""
        spans = ("worldserver-20261220_100100.out, 2026-12-20 10:01:00 to 2026-12-20 10:06:00",
                 "worldserver-20261220_120100.out, 2026-12-20 12:01:00 to 2026-12-20 12:51:00",
                 "worldserver-20261220_130100.out, 2026-12-20 13:01:00 to 2026-12-20 13:51:00")
        for guard in (None, self.watched("08:00:00", "09:00:00")):
            with self.subTest(guard=guard):
                self.setUp()
                self.guard = guard
                said = self.refused("guard")
                for span in spans:
                    self.assertIn(span, said)

    def test_a_date_that_can_t_be_is_a_reason_beside_the_others(self):
        self.guard = "watched from 2026-13-45 12:00:00 to 2026-12-20 14:00:00: claude-brc\n"
        self.report["paused"] = "x"
        self.assertRegex(self.refused("approvals: a line lacks .*date"), "paused")

    def test_a_world_that_is_none_of_the_sets_needs_no_watch(self):
        """Somebody's own, hours later or after the stimuli's report was written."""
        self.guard = self.watched("10:00:00", "10:20:00") + self.watched("12:00:00", "14:00:00")
        self.goes_on(change=lambda: (self.realm.world("20:00"), self.realm.world("10:40")))


class OtherRunTest(JudgedCase):
    """Sets that were lost and played again until they passed (R1, I1): every other run of the build that didn't pass
    needs its line, one before the named run and one after it."""

    def other(self, folder=EARLIER, report=None, state=None, sessions=1, **kw):
        whole, kept = self.passed(self.source)
        said = report if isinstance(report, dict) else {}
        both = {name: said[name] for name in ("partial", "world_ended") if name in said}
        return self.play(folder, {**whole, "attempts": [], **(report or {})} if report is not ... else None,
                         {**kept, **both, **(state or {})} if state is not ... else None, sessions=sessions,
                         minutes=10, **kw)

    def lost(self, *names):
        return dict(ok=False, gates=[dict(g, verdict="fail" if g["name"] in names else g["verdict"])
                                     for g in self.report["gates"]])

    def line(self, folder, bars, digest=None):
        report = self.runs / folder / "report.json"
        return lambda: f"set_run {folder} {digest or sha(report)} {bars} the bots had no healer"

    def test_a_run_that_failed_needs_a_line_with_its_bars(self):
        for folder in (EARLIER, LATER):
            with self.subTest(folder=folder):
                self.setUp()
                self.other(folder, self.lost("G2", "G7"))
                self.refused(rf"set_run: no signed line for {folder} \w{{64}} G2,G7 \(.*G2 fail.*G7 fail")
                for wrong in (self.line(folder, "G2"), self.line(folder, "G2,G7", "0" * 64), self.line(SETS, "G2,G7")):
                    self.approvals = [wrong]
                    self.refused("approvals")
                self.approvals = [self.line(folder, "G2,G7")]
                self.goes_on()

    def test_a_run_that_did_not_end_or_ended_wrong_needs_one_without_a_bar(self):
        for named, more in (("paused", dict(ok=False, paused="the owner is online", left={"B": 5}, gates=...)),
                            ("error", dict(ok=False, error="x", gates=...)),
                            ("partial", dict(ok=False, partial={"A": 1})),
                            ("world_ended", dict(ok=True, world_ended=[dict(when="after A seed 17", at="x")])),
                            ("stopped", dict(ok=True, stopped=False))):
            with self.subTest(named=named):
                self.setUp()
                self.other(report=more)
                self.refused(rf"set_run: no signed line for {EARLIER} \w{{64}} none \(.*{named}")
                self.approvals = [self.line(EARLIER, "none")]
                self.goes_on()

    def test_a_run_that_left_no_report_or_no_state_needs_one_too(self):
        for report, state, digest in ((..., None, "none"), (None, ..., None), (..., ..., "none")):
            with self.subTest(report=report, state=state):
                self.setUp()
                self.other(report=report, state=state)
                self.refused(rf"set_run: no signed line for {EARLIER} {digest or '[0-9a-f]{64}'} unread \(")
                self.approvals = [self.line(EARLIER, "unread", digest)]
                self.goes_on()

    def test_one_whose_entries_nobody_can_read_refuses(self):
        for report, state in ((dict(gates=["x"]), None), (dict(voids=5), None), (None, dict(sessions=["x"])),
                              (None, dict(runs=5))):
            with self.subTest(report=report, state=state):
                self.setUp()
                self.other()
                for name, more in (("report", report), ("state", state)):
                    path = self.runs / EARLIER / f"{name}.json"
                    path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), **(more or {}))),
                                    encoding="utf-8")
                self.refused(f"{EARLIER}: an entry of its report.json or its state.json can't be read")

    def test_another_build_s_run_with_a_record_nobody_can_read_is_named(self):
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        for name in ("report", "state"):
            with self.subTest(name=name):
                self.setUp()
                run = self.other(report=dict(source=other), state=dict(source=other))
                self.assertNotIn("can't be read", self.goes_on())
                (run / f"{name}.json").write_text("{", encoding="utf-8")
                self.assertIn(f"{EARLIER} is another build's, and its {name}.json can't be read", self.goes_on())
                (run / f"{name}.json").unlink()
                self.assertNotIn("can't be read", self.goes_on())  # it never wrote one

    def test_the_line_of_a_run_that_can_t_be_read_names_what_it_lost_too(self):
        """Else whoever signs it never sees that (PM, 2026-12-31)."""
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        for report, more in (({}, dict(state=dict(source=other))), ({}, dict(state=...)), (dict(source=other), {})):
            with self.subTest(report=[*report], more=[*more]):
                self.setUp()
                self.other(report={**self.lost("G2", "G7"), **report}, **more)
                self.refused(rf"set_run: no signed line for {EARLIER} \w{{64}} unread,G2,G7 \(")
                self.approvals = [self.line(EARLIER, "unread")]
                self.refused(f"set_run: no signed line for {EARLIER}")
                self.approvals = [self.line(EARLIER, "unread,G2,G7")]
                self.goes_on()

    def test_a_state_of_another_build_beside_this_one_s_report_is_unread(self):
        """Either of the two may be the wrong one."""
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        for more in (dict(state=dict(source=other)), dict(report=dict(source=other))):
            with self.subTest(other=list(more)):
                self.setUp()
                self.other(**more)
                self.refused(rf"set_run: no signed line for {EARLIER} \w{{64}} unread \(.*state of one build")
                self.approvals = [self.line(EARLIER, "unread")]
                self.goes_on()

    def test_a_crash_in_one_needs_its_own_line(self):
        for passed in (True, False):
            with self.subTest(passed=passed):
                self.setUp()
                self.ends[EARLIER, 1] = CRASHED
                self.other(report={} if passed else self.lost("G2"))
                out = self.realm.logs / "worldserver-20261220_110100.out"
                self.approvals = [] if passed else [self.line(EARLIER, "G2")]
                self.refused(rf"crash: no signed line for {out.name} \w{{64}} \(.*{EARLIER}")
                self.approvals.append(lambda out=out: f"crash {out.name} {sha(out)} the maps were unloaded twice")
                self.goes_on()

    def test_its_kept_logs_and_the_worlds_of_all_its_sessions_are_asked(self):
        """The crash is in the kept log alone, or in a session after a later folder; or its output is gone (C9)."""
        for passed in (True, False):
            with self.subTest(passed=passed):
                self.setUp()
                self.ends[EARLIER, "s1"] = CRASHED
                self.other(report={} if passed else self.lost("G2"))
                self.approvals = [] if passed else [self.line(EARLIER, "G2")]
                self.refused(rf"crash: no signed line for {EARLIER}/s1/Server.log")
        self.setUp()
        self.ends[LATER, 2] = CRASHED
        self.other(LATER, sessions=2)
        (self.runs / "20261220_203000-brc-rounds-ffffffff").mkdir()
        self.refused(r"crash: no signed line for worldserver-20261220_210100.out")
        self.setUp()
        self.other()
        self.refused(f"crash: no signed line for {EARLIER}/s1 none .*{EARLIER}: s1: no output of its world",
                     change=(self.realm.logs / "worldserver-20261220_110100.out").unlink)
        self.approvals = [f"crash {EARLIER}/s1 none somebody deleted the output"]
        self.goes_on()  # its kept log asks for no second line

    def test_a_signed_world_hides_no_other_one_that_is_gone(self):
        """The first session's output is gone, and so is that of a session that the state doesn't know."""
        run = self.other(LATER, sessions=3)
        self.state_of(run, lambda sessions: (sessions.pop(), sessions[0].update(native_logs={})))
        (run / "s1" / "Server.log").unlink()

        def gone(*hours):
            return lambda: [(self.realm.logs / f"worldserver-20261220_{hour}0100.out").unlink(missing_ok=True)
                            for hour in hours]
        self.approvals = [self.line(LATER, "none"), f"crash {LATER}/s1 none somebody deleted the output"]
        self.assertNotIn("outputs of its worlds", self.answer(change=gone(20))[1])
        self.refused(f"{LATER}: 1 outputs of its worlds for 2 sessions", change=gone(20, 22))

    def test_a_run_that_can_t_be_read_is_asked_for_its_sessions_worlds_too(self):
        """It has no report, or its state names another build."""
        other = dict(self.source, revisions=dict(self.source["revisions"], source="b" * 40))
        for more in (dict(report=...), dict(state=dict(source=other))):
            with self.subTest(more=[*more]):
                self.setUp()
                self.other(**more)
                self.approvals = [self.line(EARLIER, "unread", *["none"] * ("report" in more))]
                self.goes_on()
                self.refused(f"crash: no signed line for {EARLIER}/s1 none",
                             change=(self.realm.logs / "worldserver-20261220_110100.out").unlink)

    def test_the_next_session_s_world_is_none_of_a_session_without_a_run(self):
        """That one kept no log either, so nothing else would say that its output is gone."""
        report, state = self.passed(self.source)
        run = self.play(EARLIER, dict(report, ok=False, attempts=[]), dict(state, runs=[]), sessions=2, minutes=10)
        self.state_of(run, lambda sessions: sessions[0].update(native_logs={}))
        (run / "s1" / "Server.log").unlink()
        self.approvals = [lambda: f"set_run {EARLIER} {sha(run / 'report.json')} none its bots never came"]
        self.goes_on()
        self.refused(f"crash: no signed line for {EARLIER}/s1 none .*{EARLIER}: s1: no output of its world",
                     change=(self.realm.logs / "worldserver-20261220_110100.out").unlink)

    def state_of(self, run, change):
        """Its state.json with this change."""
        state = json.loads((run / "state.json").read_text(encoding="utf-8"))
        change(state["sessions"])
        (run / "state.json").write_text(json.dumps(state), encoding="utf-8")

    def test_a_session_that_kept_no_log_goes_by_its_world_s_output(self):
        """Its runner died before it kept one, and somebody resumed the run or left it without a report."""
        for report, signed in ((None, []), (..., [self.line(EARLIER, "unread", "none")])):
            with self.subTest(report=report):
                self.setUp()
                run = self.other(report=report)
                self.state_of(run, lambda sessions: sessions[0].update(native_logs={}))
                (run / "s1" / "Server.log").unlink()
                self.approvals = signed
                self.goes_on()
                self.refused("crash: no signed line for worldserver-20261220_110100.out", change=lambda: (
                    self.realm.logs / "worldserver-20261220_110100.out").write_text(CRASHED, encoding="utf-8"))

    def test_the_log_of_a_session_that_the_state_does_not_know_needs_an_output_too(self):
        run = self.other(LATER, sessions=2)
        self.state_of(run, lambda sessions: sessions.pop())
        self.assertNotIn("outputs of its worlds", self.refused(f"set_run: no signed line for {LATER}"))
        self.refused(f"{LATER}: 1 outputs of its worlds for 2 sessions",
                     change=(self.realm.logs / "worldserver-20261220_210100.out").unlink)

    def test_one_whose_state_says_something_else_needs_a_line(self):
        self.other(state=dict(partial={"A": 1}))
        self.refused(rf"set_run: no signed line for {EARLIER} \w{{64}} none \(.*partial")

    def test_another_run_that_passed_needs_none_and_is_named(self):
        self.other()
        self.assertRegex(self.goes_on(), f"{EARLIER} {sha(self.runs / EARLIER / 'report.json')}")

    def test_a_run_is_the_build_s_by_its_source_commit(self):
        """The same commit built once more is no other build here: git am gives the patches new hashes."""
        revisions = self.source["revisions"]
        for other, on in ((dict(revisions, playerbots="7" * 40), False), (dict(revisions, source=self.before), True)):
            with self.subTest(other=other):
                self.setUp()
                source = dict(self.source, revisions=other)
                self.other(report=dict(self.lost("G2"), source=source), state=dict(source=source))
                self.assertEqual(self.answer()[0], 0 if on else 1)

    def test_another_dungeon_s_sets_are_not_asked(self):
        self.other("20261220_110000-tott-sets-dddddddd", self.lost("G2"))
        self.goes_on()


KILLED = "worldserver-20261220_184100.out"


class DamagedTest(JudgedCase):
    """A file that is there and can't be read whole refuses with its name, whoever would have read it. Three times a
    caller had gone on without one (PM, 2026-12-31). So no list here says which files there are: a yes says what it
    rests on, and each of those is damaged."""
    OTHERS = "20261220_070000-brc-stim-dddddddd"
    CUTS = dict(cut=lambda data: data[:len(data) // 2], empty=lambda data: b"")
    GONE = dict(CUTS, gone=lambda data: None)
    WRONG = dict(CUTS, twice=lambda data: data.replace(b"{", b'{"by": 1, "by": 2, ', 1), null=lambda data: b"null",
                 a_list=lambda data: b"[]")

    def setUp(self):
        """Every kind of a run's folder, with every record that may lie in it."""
        super().setUp()
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        self.stim(OLDER)
        self.stim(self.OTHERS, source=other)
        report, state = self.passed(self.source)
        self.play(EARLIER, dict(report, attempts=[]), state, sessions=1, minutes=10)
        for folder in (STIM, OLDER, self.OTHERS, SETS, EARLIER):
            lies = {"guard-void": dict(rule="r", unreadable=[], void=[]), "guard-notes": dict(unreadable=[], void=[])}
            if "-stim-" in folder:
                lies["cleared"] = dict(run=folder, reason="the log's own count", by="PM")
                lies["progress"] = dict(kind="dojo-brc-stim", source=other if folder == self.OTHERS else self.source,
                                        rows=self.report["rows"], stimuli=[])
            else:
                lies["report.20261220_140000"] = dict(ok=False, gates=[dict(name="G2", verdict="fail")])
            (self.runs / folder).mkdir(exist_ok=True)
            for name, said in lies.items():
                path = self.runs / folder / f"{name}.json"
                path.write_text(json.dumps(said), encoding="utf-8")
                records.dated(path, began(folder))

    def rests_on(self):
        """Every file that a yes rests on, but for those of Strand's runs: its own tests damage them."""
        files, found = records.part("approvals").Files, []

        def unchanged(looked, asked=files.unchanged):
            found.extend(looked.shas)
            asked(looked)
        with mock.patch.object(files, "unchanged", unchanged):
            self.goes_on()
        strand = {path for run in self.runs.glob("*-sota-*") for path in run.iterdir()}
        return sorted(path for path in found if path not in strand and not path.name.startswith(
            tuple(f"worldserver-20261220_0{hour}" for hour in range(4))))

    def damaged(self, path, damage):
        """What the command says with this file damaged, or gone."""
        kept, times = path.read_bytes(), path.stat()
        self.assertNotEqual(data := damage(kept), kept, "this file can't be damaged so, and nothing would be tested")
        if data is None:
            path.unlink()
        else:
            path.write_bytes(data)
            os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
        argv = [*self.argv]
        if path == self.runs / SETS / "report.json":
            argv[argv.index("--sha") + 1] = sha(path)
        try:
            return self.command(argv)
        finally:
            path.write_bytes(kept)
            os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))

    def test_every_record_that_is_there_refuses_with_its_name(self):
        rests = [path for path in self.rests_on() if path.suffix == ".json"]
        there = sorted(path for folder in self.runs.glob("*-brc-*") for path in folder.glob("*.json"))
        self.assertEqual(rests, there)
        self.assertEqual(len(there), 33)  # those of the sets and stimuli, the rounds and the three readings
        for path in there:
            folder, name = path.parent.name, path.name
            for how, damage in self.WRONG.items():
                with self.subTest(folder=folder, name=name, how=how):
                    code, said = self.damaged(path, damage)
                    if folder == self.OTHERS:
                        self.assertEqual(code, 0, said)
                        self.assertIn(f"{folder} is another build's, and its {name} can't be read", said)
                    else:
                        self.assertEqual(code, 1, said)
                        self.assertRegex(said, f"REFUSED: {folder}/{name}: it can't be read whole")

    def test_a_report_that_was_put_aside_with_an_entry_nobody_can_read_refuses(self):
        for folder in (SETS, EARLIER):
            with self.subTest(folder=folder):
                self.setUp()
                name = f"{folder}/report.20261220_140000.json"
                (self.runs / name).write_text(json.dumps(dict(gates=["x"])), encoding="utf-8")
                self.refused(f"{name}: an entry of it can't be read")

    def test_so_does_every_other_file_that_a_yes_rests_on(self):
        rests = [path for path in self.rests_on() if path.suffix != ".json"]
        names = {path.name for path in rests}
        self.assertLessEqual({"Server.log", "boot-Server.log", "boot-Errors.log", "blackrock-caverns.sql",
                              "blackrock-caverns-creatures.sql", "covered.txt", "approvals.txt",
                              "worldserver-20261220_120100.out", "restart.txt", KILLED}, names)
        others = {f"worldserver-{self.OTHERS[:11]}{minute}00.out" for minute in ("01", "11")}
        self.assertLessEqual(others, names)
        for path in rests:
            for how, damage in self.GONE.items():
                with self.subTest(folder=path.parent.name, name=path.name, how=how):
                    code, said = self.damaged(path, damage)
                    # The world that the restart test killed left its output cut, wherever that was. Those of another
                    # build's run are only read to see whose they are.
                    self.assertEqual(code, 0 if (path.name, how) == (KILLED, "cut") or path.name in others else 1, said)

    def test_a_record_that_only_the_judge_s_own_code_reads_refuses(self):
        """A later judge may read one that nothing here knows of yet."""
        code = self.repo / "dojo" / "leeroy_dojo" / "realm" / "sets.py"
        kept = code.read_text(encoding="utf-8")
        try:
            more = "\n\nof = judge\n\n\ndef judge(layout, table, out, *rest):\n" \
                   "    for name in ('readings.json', 'live-report.json'):\n" \
                   "        [path.read_text() for path in out.glob(name)]\n" \
                   "    return of(layout, table, out, *rest)\n"
            other = self.commit(kept + more, "dojo/leeroy_dojo/realm/sets.py", title="a judge that reads more")
            git(self.repo, "update-ref", "refs/remotes/origin/main", other)
            self.source["judge"] = self.report["judged_by"] = other
            self.approvals = [f"merges 901 {self.merged} it only adds a line"]
            self.report["merges"] = [dict(number=901, commit=self.merged, title="Both sides", sides="both")]
            for folder in (STIM, OLDER):
                path = self.runs / folder / "report.json"
                said = json.loads(path.read_text(encoding="utf-8"))
                path.write_text(json.dumps(dict(said, source=self.source)), encoding="utf-8")
            for name in ("readings.json", "live-report.json"):  # the look at every run opens the second one, later
                (path := self.runs / SETS / name).write_text("{}", encoding="utf-8")
                self.refused(f"judge: its own code also read {SETS}/{name}, and nothing here looked at it")
                path.unlink()
        finally:
            git(self.repo, "update-ref", "refs/remotes/origin/main", self.merged)
            code.write_text(kept, encoding="utf-8")


class WordsTest(JudgedCase):
    """What the PM reads, before a signature and after it."""

    def test_a_missing_line_is_written_out_with_its_last_part_in_words(self):
        """M7."""
        self.guard, self.ends[SETS, 1] = None, HALTED
        self.judged_by(self.merged)
        self.report["merges"] = [dict(number=901, commit=self.merged, title="Both sides", sides="both")]
        self.stim(OLDER, source={k: v for k, v in self.source.items() if k not in ("judge", "rows_sha256")}, rows=None)
        whole, state = self.passed(self.source)
        self.play(EARLIER, dict(whole, ok=False, attempts=[]), state, sessions=1, minutes=10)
        said = self.refused("REFUSED")
        out, words = "worldserver-20261220_120100.out", "at least 3 words>"
        for line in ("guard <evidence file> <its sha256>",
                     f"crash {out} {sha(self.realm.logs / out)} <the cause, {words}",
                     f"merges 901 {self.merged} <the reason, {words}",
                     f"rows_unknown {OLDER} <evidence file> <its sha256>",
                     f"set_run {EARLIER} {sha(self.runs / EARLIER / 'report.json')} none <the reason, {words}"):
            self.assertIn(f"write: {line}", said)

    def test_a_yes_names_what_a_person_decided_and_what_is_odd(self):
        """M9."""
        self.stim(OLDER, stimuli=[dict(name="wipe", void="its marks are missing",
                                       observation=dict(lines=LINES["wipe"]))])
        (self.runs / OLDER / "cleared.json").write_text(json.dumps(
            dict(run=OLDER, reason="the log's own count", by="PM")), encoding="utf-8")
        self.hold(SETS, "tp-1")
        self.report["voids"] = [dict(plan="tp-1", set="A", seed=17, void="game")]
        self.report["world_ended"] = self.state["world_ended"] = [
            dict(session="s1", when="under A seed 17", at="2026-12-20 12:30:00", log="x", reason="read the dump")]

        def earlier():
            (self.runs / SETS / "report.20261220_140000.json").write_text(json.dumps(dict(ok=False, gates=[
                dict(name="G2", verdict="fail"), dict(name="G3", verdict="pass")])), encoding="utf-8")
        said = self.goes_on(change=earlier)
        for words in (rf"stimuli {OLDER} {sha(self.runs / OLDER / 'report.json')} older",
                      f"cleared {OLDER}: the log's own count", "world ended under A seed 17.*: read the dump",
                      "held A 17 tp-1: game", rf"earlier report {SETS}/report.20261220_140000.json \w{{64}} .*G2 fail"):
            self.assertRegex(said, words)


if __name__ == "__main__":
    unittest.main()
