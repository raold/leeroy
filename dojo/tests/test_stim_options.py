"""The stimulus runner's two options (stim.Dungeon): log_tags, a stimulus's lines taken from its own boot's Server.log
between the two marks the native writes, and carry, one word of the prep's facts handed to the restart. A dungeon that
sets neither is run and judged exactly as before."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from instance_lines import PULLED, opened, whole
from leeroy_dojo.realm import brc, brc_stim, sets, stim
from test_brc_stim import INSTANCE, LINES, FakeNative, RunHarness

TAGS = ("dojo_brc_stim", "dojo_brc_step", "brc_encounter")
OWN = LINES["wipe"][0]
WORD = "1,12,1,0,5404003,5404009"
WIPED = opened("brc", 1, "obsidius", "obsidius")  # what the runner reads of the wipe's own instance, log_tags or not


def mark(token, at):
    return f"dojo_stim_mark token={token} at={at}"


class OptionsTest(RunHarness):
    def setUp(self):
        super().setUp()
        self.judged = []  # each run's stimuli, as the judge got them
        self.logged = 0  # the native's commands already in a kept log
        self.logs = {}  # each boot's Server.log, edited by `edit` before it is kept
        self.edit = lambda session, lines: lines

    def server_log(self, session, entered):
        """The boot's Server.log: every stimulus between its marks, with a line of the instance's before its own and all
        of its observer's behind them."""
        lines = ["World initialized", "brc_encounter boss=corla event=wipe"]
        for text in self.native.sent[self.logged:]:
            words = text.split()
            if words[:3] != ["dojo", "brc", "start"]:
                continue
            key = words[3] if words[3] == "restart" else " ".join([words[3]] + words[5:])
            name, arg, instance = entered.pop(0)
            lines += [mark(words[4], "start"), f"brc_encounter boss={words[3]} event=engage", "a line of no tag",
                      "xbrc_encounter is another word", *self.native.lines[key], mark(words[4], "end"),
                      "brc_encounter boss=late event=done",
                      *whole("brc", instance, *PULLED["brc"][name, None if name == "restart" else arg])]
        self.logged = len(self.native.sent)
        return self.edit(session, lines)

    def run_with(self, **options):
        def judge(stimuli):
            self.judged.append(stimuli)
            return brc.stimulus_gates(stimuli)
        return stim.run(self.layout, replace(brc_stim.DUNGEON, judge=judge, **options), log=lambda _: None)

    def case(self, report, name):
        return next(c for c in report["stimuli"] if c["name"] == name)

    # -- log_tags ------------------------------------------------------------------------------------------------------

    def test_a_dungeon_without_tags_is_judged_on_what_the_native_reported(self):
        self.edit = lambda session, lines: [line for line in lines if "dojo_stim_mark" not in line]
        report = self.run_with()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.judged[0]["wipe"], [OWN, *WIPED])
        self.assertEqual({key for c in report["stimuli"] for key in c}, {"name", "arg", "token", "observation"})

    def test_the_instances_lines_stand_among_the_stimuluss_own_in_the_logs_order(self):
        report = self.run_with(log_tags=TAGS)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.judged[0]["wipe"], ["brc_encounter boss=wipe event=engage", OWN, *WIPED])
        self.assertEqual(self.judged[0]["restart"], ["brc_encounter boss=restart event=engage", *LINES["restart"],
                                                     *opened("brc", INSTANCE, "obsidius")])
        self.assertEqual(self.judged[0]["restart-prep"], ["brc_encounter boss=restart-prep event=engage",
                                                          *opened("brc", INSTANCE)])

    def test_a_missing_or_doubled_mark_voids_the_stimulus(self):
        def without(at):
            return lambda lines, i: [line for n, line in enumerate(lines) if n != i[at]]

        def twice(at):
            return lambda lines, i: lines[:i[at]] + [lines[i[at]]] + lines[i[at]:]

        def swapped(lines, i):
            lines[i["start"]], lines[i["end"]] = lines[i["end"]], lines[i["start"]]
            return lines

        def another(lines, i):
            return lines[:i["end"]] + [mark("brc-puppy-0", "start")] + lines[i["end"]:]

        def cut(lines, i):
            return lines[:i["end"]] + ["dojo_stim_mark token=brc-wi"] + lines[i["end"]:]
        for label, change in dict(no_start=without("start"), no_end=without("end"), two_starts=twice("start"),
                                  two_ends=twice("end"), swapped=swapped, another_inside=another,
                                  cut_inside=cut).items():
            with self.subTest(label):
                self.native, self.logged, self.judged = FakeNative(), 0, []

                def edit(session, lines, change=change):
                    at = {word: next((n for n, line in enumerate(lines) if "token=brc-wipe-" in line
                                      and line.endswith(f"at={word}")), None) for word in ("start", "end")}
                    return lines if at["start"] is None else change(lines, at)
                self.edit = edit
                report = self.run_with(log_tags=TAGS)
                self.assertIn("mark", self.case(report, "wipe")["void"])
                self.assertNotIn("wipe", self.judged[0])
                self.assertFalse(report["ok"])
                self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G9"], "pass")  # the others stand

    def test_a_line_the_native_reported_and_the_log_lacks_voids_the_stimulus(self):
        run_together = f"brc_encounter boss=wipe guid=7{OWN}"
        for label, change in dict(gone=lambda line: [], run_together=lambda line: [run_together]).items():
            with self.subTest(label):
                self.native, self.logged, self.judged = FakeNative(), 0, []
                self.edit = lambda session, lines: [new for line in lines for new in (
                    change(line) if line == OWN else [line])]
                report = self.run_with(log_tags=TAGS)
                self.assertIn("lacks", self.case(report, "wipe")["void"])
                self.assertNotIn("wipe", self.judged[0])

    def test_a_void_by_the_log_aborts_the_report_and_prints_the_stimuluss_own_lines(self):
        """A person decides on a failing line in it, so no reader of reports may take this one for a finished run."""
        failing = "dojo_brc_stim name=wipe obsidius_attackable=0 engaged=0 forced=0"
        self.native = FakeNative(fail={"wipe": "obsidius_not_back"}, fail_lines={"wipe": [failing]},
                                 lines=LINES | {"wipe": [failing]})
        self.edit = lambda session, lines: [line for line in lines if "token=brc-puppy-" not in line and
                                            not ("token=brc-wipe-" in line and line.endswith("at=end"))]
        report = self.run_with(log_tags=TAGS)
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G8"], "no data")
        self.assertTrue(set(sets.STIM_ABORTS) & set(report))
        for said in ("wipe", "puppy", failing, LINES["puppy"][0], "its marks in Server.log read start, not start, end"):
            self.assertIn(said, report["logs_error"])
        self.assertNotIn("restart", report["logs_error"])

    def test_a_void_by_the_log_leaves_the_lost_logs_own_error_standing(self):
        self.edit = lambda session, lines: self.fail("no log") if session == "after-restart" else lines
        report = self.run_with(log_tags=TAGS)
        self.assertIn("AssertionError: no log", report["logs_error"])
        self.assertIn("restart", report["logs_error"])

    def test_a_stimulus_whose_log_was_never_read_is_unread_not_without_lines(self):
        """A run killed on the way leaves its stimuli so far (progress.json), and nobody has read a log by then."""
        for tags, expected in ((TAGS, {}), ((), {"wipe": [OWN]})):
            with self.subTest(tags=tags):
                self.native, self.logged, left = FakeNative(), 0, []
                real = stim.run_stimulus

                def killed(client, name, arg, out, cases, *args, **more):
                    case = real(client, name, arg, out, cases, *args, **more)
                    left.append(json.dumps(cases))
                    return case
                with patch.object(stim, "run_stimulus", side_effect=killed):
                    self.run_with(log_tags=tags)
                self.assertEqual(stim.stimuli_of(json.loads(left[0])), expected)

    def test_a_run_killed_in_the_middle_of_a_stimulus_holds_the_sets_by_that_stimulus(self):
        """Review of the unread lines, I1. The file is the runner's own, as a kill leaves it while the stimulus is under
        way: what that one wrote into the world's log nobody has read, and the next boot writes over it. Without
        log_tags only what a stimulus reported counts, so one that reported nothing holds nothing."""
        for tags in (TAGS, ()):
            self.native, self.logged, left = FakeNative(), 0, {}
            command = self.native.command

            def asked(text, command=command, left=left):
                if text == "dojo brc status" and (token := self.native.trial["token"]) not in left:
                    [folder] = (self.layout.data / "runs").iterdir()
                    left[token] = (folder / "progress.json").read_bytes()
                return command(text)
            self.native.command = asked
            report = self.run_with(log_tags=tags)
            folder, source = Path(report["out"]), report["source"]
            (folder / "report.json").unlink()
            self.assertEqual(len(left), 9)
            for before, (token, kept) in enumerate(left.items()):
                with self.subTest(tags=tags, token=token):
                    (folder / "progress.json").write_bytes(kept)
                    held = sets.uncleared(self.layout, sets.BRC, source).get(folder.name, dict(lines=[]))["lines"]
                    self.assertEqual(len(held), before + 1 if tags else 0)
                    self.assertEqual(held[-1:], [f"{token} never read; it reported: no line"] if tags else [])
                    self.assertEqual(sets.failing(self.layout, sets.BRC, source), {})
            folder.rename(self.layout.data / f"over-{len(tags)}")

    def test_logs_that_cannot_be_read_leave_every_stimulus_unread_and_print_its_lines(self):
        """The native's lines are all there is then, so a person finds each in the output, a failing one too."""
        failing = "dojo_brc_stim name=puppy lucky_attackable=0"
        self.native = FakeNative(lines=LINES | {"puppy": [failing]})
        with patch.object(stim, "read_logs", side_effect=PermissionError("locked")):
            report = self.run_with(log_tags=TAGS)
        self.assertEqual(stim.stimuli_of(report["stimuli"]), {})
        self.assertEqual({g["verdict"] for g in report["gates"]}, {"no data"})
        for said in ("PermissionError: locked", "brc-puppy-", failing, OWN, LINES["restart"][0]):
            self.assertIn(said, report["logs_error"])

    def test_a_log_that_breaks_off_the_reading_prints_the_voids_before_it_too(self):
        """The second boot's log is locked: the first boot's void stands in the output beside the lines never read."""
        self.edit = lambda session, lines: [line for line in lines if "token=brc-puppy-" not in line]
        real = Path.read_text

        def locked(path, *args, **kw):
            if path.name == "Server.log" and path.parent.name == "after-restart":
                raise PermissionError("locked")
            return real(path, *args, **kw)
        with patch.object(Path, "read_text", locked):
            report = self.run_with(log_tags=TAGS)
        for said in ("PermissionError: locked", "void: its marks", LINES["puppy"][0], LINES["restart"][0]):
            self.assertIn(said, report["logs_error"])
        self.assertNotIn(OWN, report["logs_error"])  # read and judged
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G8"], "no data")

    def test_a_stimulus_is_read_from_its_own_boots_log_only(self):
        kept = {}

        def edit(session, lines):
            kept[session] = lines
            return lines if session == "before-restart" else kept["before-restart"]
        self.edit = edit
        report = self.run_with(log_tags=TAGS)
        self.assertIn("mark", self.case(report, "restart")["void"])
        self.assertNotIn("void", self.case(report, "wipe"))

    def test_a_boot_without_its_log_voids_its_stimuli(self):
        self.edit = lambda session, lines: None if session == "after-restart" else lines
        report = self.run_with(log_tags=TAGS)
        self.assertTrue(self.case(report, "restart")["void"])
        self.assertNotIn("restart", self.judged[0])

    # -- carry ---------------------------------------------------------------------------------------------------------

    def restarted(self):
        return [s for s in self.starts() if s[0] == "restart"]

    def test_a_dungeon_that_carries_nothing_restarts_on_the_instance_alone(self):
        self.native = FakeNative(facts={"restart-prep": {"instance": INSTANCE, "carry": WORD}})
        report = self.run_with()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.restarted(), [["restart", str(INSTANCE)]])

    def test_the_preps_word_follows_the_instance(self):
        self.native = FakeNative(facts={"restart-prep": {"instance": INSTANCE, "carry": WORD}})
        report = self.run_with(carry=True)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.restarted(), [["restart", str(INSTANCE), WORD]])
        case = self.case(report, "restart")
        self.assertEqual((case["arg"], case["carry"]), (INSTANCE, WORD))
        self.assertRegex(case["token"], rf"^brc-restart-{INSTANCE}-[0-9a-f]{{12}}$")
        self.assertTrue((Path(report["out"]) / f"restart-{INSTANCE}.jsonl").is_file())
        self.assertNotIn("carry", self.case(report, "wipe"))

    def test_a_prep_without_a_sound_word_is_never_restarted_into(self):
        for word in (None, "", "1,,2", "1,2 3", "1,2;quit", 12, "1,\u0662", "1," * 300 + "1"):
            with self.subTest(word=word):
                facts = {"instance": INSTANCE} | ({} if word is None else {"carry": word})
                self.native = FakeNative(facts={"restart-prep": facts})
                report = self.run_with(carry=True)
                self.assertIn("carry", report["error"])
                self.assertEqual(self.restarted(), [])

    def test_only_a_boot_that_starts_in_the_preps_instance_asks_for_it(self):
        boots = ((("wipe", None), ("puppy", None)), (("puppy", None),))
        for carry in (False, True):
            with self.subTest(carry=carry):
                self.native = FakeNative()
                report = self.run_with(carry=carry, sessions=boots)
                self.assertNotIn("error", report)
                self.assertEqual(self.starts(), [["wipe"], ["puppy"], ["puppy"]])


if __name__ == "__main__":
    unittest.main()
