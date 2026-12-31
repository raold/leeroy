"""What refuses a judged dungeon's sets: their report, asked against itself, the repository, the judge's own code and
the run's folders; the worlds they ran in; the machine's guard; and the build's other sets' runs (PM, 2026-12-31)."""
from __future__ import annotations

from datetime import timedelta
import json
import shutil
import unittest
from unittest import mock

import release_records as records
from release_records import (CLOSED, CRASHED, ENDED, HALTED, HALTING, JudgedCase, LINES, OLDER, SETS, STIM, began, git,
                             sha)

FAILS = "dojo_brc_stim name=restart obsidius_attackable=0 engaged=0 forced=0"
EARLIER, LATER = "20261220_110000-brc-sets-dddddddd", "20261220_200000-brc-sets-eeeeeeee"


class ReportTest(JudgedCase):
    def test_whole_sets_of_the_build_go_on(self):
        self.goes_on()

    def test_the_report_has_to_be_the_one_the_pm_read(self):
        self.goes_on()
        self.argv[self.argv.index("--sha") + 1] = "0" * 64
        code, said = self.command(self.argv)
        self.assertEqual(code, 1)
        self.assertRegex(said, "sha256")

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
                            ("out", "F:\\runs\\20261220_130000-brc-sets-aaaaaaaa")):
            with self.subTest(name=name, value=value):
                self.setUp()
                self.report[name] = value
                self.refused(rf"\b{name}\b")

    def test_a_field_that_is_missing_refuses_as_one_that_is_wrong(self):
        """A report from before a field says nothing about it (four, 2026-12-30). `world_ended` is there only if one
        did."""
        for name in ("ok", "left", "paused", "void_error", "voids", "judged_by", "merges", "rows_unknown", "attempts",
                     "stimuli_report", "gates", "source", "stopped", "rows", "format", "overlay", "out", "preflight"):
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
                self.assertEqual(self.command(self.argv)[0], 1)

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
        self.refused("state.json", change=(self.runs / SETS / "state.json").unlink)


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
        self.goes_on()
        self.report["attempts"] = []
        self.refused(f"attempts: .*{OLDER}")

    def test_every_end_of_a_world_needs_its_reason(self):
        end = dict(session="s1", when="under A seed 17", at="2026-12-20 12:30:00", log="x")
        for more in ({}, dict(hung=True), dict(reason=""), dict(reason="  ")):
            with self.subTest(more=more):
                self.setUp()
                self.report["world_ended"] = [dict(end, reason="read the dump"), dict(end, **more)]
                self.refused("world_ended")
        self.setUp()
        self.report["world_ended"] = [dict(end, reason="read the dump", hung=True)]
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

    def test_the_last_stimulus_run_has_to_have_passed(self):
        for more in (dict(ok=False), dict(error="the world did not come up")):
            with self.subTest(**more):
                self.setUp()
                shutil.rmtree(self.runs / STIM)
                self.stim(STIM, **more)
                self.refused(STIM)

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

    def test_a_run_whose_lines_nobody_could_read_needs_a_person_s_clearing(self):
        self.stim(OLDER, stimuli=[dict(name="wipe", void="its marks are missing",
                                       observation=dict(lines=LINES["wipe"]))])
        self.refused(OLDER)
        (self.runs / OLDER / "cleared.json").write_text(json.dumps(
            dict(run=OLDER, reason="the log's own count", by="PM")), encoding="utf-8")
        self.goes_on()

    def test_the_judge_s_own_code_is_asked_and_what_it_can_t_say_refuses(self):
        """Never this checkout's: a judge whose reader raises refuses here too. An error read as "no failing line"."""
        path = self.repo / "dojo" / "leeroy_dojo" / "realm" / "sets.py"
        kept = path.read_text(encoding="utf-8")
        try:
            for name in ("voids", "failing", "uncleared", "rows_unknown", "stim_report", "attempts"):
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


class WorldTest(JudgedCase):
    """Every world of the sets and of the build's stimuli ended in order, or the PM signs the crash with its cause."""

    def crash(self, name, path):
        return lambda: f"crash {name} {sha(path)} the maps were unloaded twice"

    def test_a_world_of_the_sets_that_did_not_end_in_order_needs_its_line(self):
        """The report says nothing of a crash at its shutdown (I7)."""
        for n, out in ((1, "worldserver-20261220_120100.out"), (2, "worldserver-20261220_130100.out")):
            for end in (HALTED, CRASHED, f"{CLOSED}\n{HALTING}"):  # the last has both lines, in the other order
                with self.subTest(n=n, end=end[-20:]):
                    self.setUp()
                    self.ends[SETS, n] = end
                    self.refused(rf"crash: no signed line for {out} \w{{64}} \(.*{SETS}")
                    self.approvals = [self.crash(out, self.realm.logs / out)]
                    self.assertIn(out, self.goes_on())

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

    def test_a_stimulus_run_nobody_can_read_hides_no_crash(self):
        """Unless its folder says that it was another build's."""
        self.stim(OLDER, ends=(CRASHED, ENDED))
        report = self.runs / OLDER / "report.json"
        report.write_text("{", encoding="utf-8")
        self.refused(f"crash: no signed line for .*{OLDER}")
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        (self.runs / OLDER / "progress.json").write_text(json.dumps(dict(
            kind="dojo-brc-stim", source=other, rows={"creature": "1"}, stimuli=[])), encoding="utf-8")
        self.assertNotIn("crash", self.answer()[1])

    def test_a_world_that_somebody_started_by_hand_in_the_run_s_time_counts_too(self):
        self.refused("crash: no signed line for worldserver-20261220_123000.out",
                     change=lambda: self.realm.world("12:30", CRASHED))

    def test_a_world_that_ended_while_it_started_can_t_be_signed(self):
        for end in (ENDED, CRASHED):
            with self.subTest(end=end[-20:]):
                self.setUp()
                self.refused("worldserver-20261220_123000.out ended while it started",
                             change=lambda end=end: self.realm.world("12:30", end, up=False))

    def test_worlds_after_the_next_run_s_folder_are_none_of_this_one_s_but_for_its_own_sessions(self):
        """Sets that go on after a break run on beside later folders."""
        def between():
            (self.runs / "20261220_123000-brc-rounds-ffffffff").mkdir()
        self.goes_on(change=lambda: (between(), self.realm.world("12:40", CRASHED)))
        self.setUp()
        self.ends[SETS, 2] = CRASHED
        self.refused("crash: no signed line for worldserver-20261220_130100.out", change=between)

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
                    native_logs={}) for n in (1, 2)]
        self.state["sessions"] = ran
        self.refused("s1/Server.log")
        self.setUp()
        self.play(SETS, None, self.state)
        logs = {n: self.log(self.runs / SETS / f"s{n}") for n in (1, 2)}
        third = dict(name="s3", started_at=(at + timedelta(hours=3)).timestamp(), booted=False, native_logs={})
        self.state["sessions"] = [*(dict(s, native_logs=logs[n]) for n, s in enumerate(ran, 1)), third]
        self.goes_on()


class GuardTest(JudgedCase):
    """No file of the guard says that it held nothing or that it wasn't there. So its own `covered` has to say that it
    watched, for each of the sets' worlds from its start to its end."""

    def test_its_word_is_needed(self):
        self.guard = None
        self.refused("guard: no signed line")

    def test_it_watched_each_world_from_its_start_to_its_end(self):
        """They ran from 12:01 to 12:51 and from 13:01 to 13:51."""
        def watched(start, end, names="claude-brc"):
            return f"watched from 2026-12-20 {start} to 2026-12-20 {end}: {names}\n"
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
                self.guard = said
                self.assertEqual(self.answer()[0], 0 if on else 1)
                if not on:
                    self.refused("approvals: a line lacks .*guard|approvals: a line lacks its evidence")

    def test_a_world_that_is_none_of_the_sets_needs_no_watch(self):
        """Somebody's own, hours later."""
        self.goes_on(change=lambda: self.realm.world("20:00"))


class OtherRunTest(JudgedCase):
    """Sets that were lost and played again until they passed (R1, I1): every other run of the build that didn't pass
    needs its line, one before the named run and one after it."""

    def other(self, folder=EARLIER, report=None, state=None, **kw):
        whole, kept = self.passed(self.source)
        return self.play(folder, {**whole, "attempts": [], **(report or {})} if report is not ... else None,
                         {**kept, **(state or {})} if state is not ... else None, sessions=1, minutes=10, **kw)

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

    def test_a_run_nobody_can_read_needs_one_too(self):
        def cut(name):
            def change(run):
                (run / name).write_text("{", encoding="utf-8")
            return change
        for report, state, change, digest in ((..., None, None, "none"), (None, ..., None, None),
                                              (None, None, cut("report.json"), None),
                                              (None, None, cut("state.json"), None), (..., ..., None, "none")):
            with self.subTest(report=report, state=state, change=change):
                self.setUp()
                run = self.other(report=report, state=state)
                if change:
                    change(run)
                self.refused(rf"set_run: no signed line for {EARLIER} {digest or '[0-9a-f]{64}'} unread \(")
                self.approvals = [self.line(EARLIER, "unread", digest)]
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


if __name__ == "__main__":
    unittest.main()
