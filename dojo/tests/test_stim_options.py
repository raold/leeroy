"""The stimulus runner's two options (stim.Dungeon): log_tags, a stimulus's lines taken from its own boot's Server.log
between the two marks the native writes, and carry, one word of the prep's facts handed to the restart. A dungeon that
sets neither is run and judged exactly as before."""

import unittest
from dataclasses import replace
from pathlib import Path

from leeroy_dojo.realm import brc, brc_stim, stim
from test_brc_stim import INSTANCE, LINES, FakeNative, RunHarness

TAGS = ("dojo_brc_stim", "dojo_brc_step", "brc_encounter")
OWN = LINES["wipe"][0]
WORD = "1,12,1,0,5404003,5404009"


def mark(token, at):
    return f"dojo_stim_mark token={token} at={at}"


class OptionsTest(RunHarness):
    def setUp(self):
        super().setUp()
        self.judged = []  # each run's stimuli, as the judge got them
        self.logged = 0  # the native's commands already in a kept log
        self.logs = {}  # each boot's Server.log, edited by `edit` before it is kept
        self.edit = lambda session, lines: lines

    def keep_logs(self, layout, out, started_at):
        """The boot's Server.log: every stimulus between its marks, with a line of the instance's before its own."""
        kept = super().keep_logs(layout, out, started_at)
        lines = ["World initialized", "brc_encounter boss=corla event=wipe"]
        for text in self.native.sent[self.logged:]:
            words = text.split()
            if words[:3] != ["dojo", "brc", "start"]:
                continue
            key = words[3] if words[3] == "restart" else " ".join([words[3]] + words[5:])
            lines += [mark(words[4], "start"), f"brc_encounter boss={words[3]} event=engage", "a line of no tag",
                      "xbrc_encounter is another word", *self.native.lines[key], mark(words[4], "end"),
                      "brc_encounter boss=late event=done"]
        self.logged = len(self.native.sent)
        lines = self.edit(Path(out).name, lines)
        if lines is None:
            return {}
        (Path(out) / "Server.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return kept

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
        self.assertEqual(self.judged[0]["wipe"], [OWN])
        self.assertEqual({key for c in report["stimuli"] for key in c}, {"name", "arg", "token", "observation"})

    def test_the_instances_lines_stand_among_the_stimuluss_own_in_the_logs_order(self):
        report = self.run_with(log_tags=TAGS)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.judged[0]["wipe"], ["brc_encounter boss=wipe event=engage", OWN])
        self.assertEqual(self.judged[0]["restart"], ["brc_encounter boss=restart event=engage", *LINES["restart"]])
        self.assertEqual(self.judged[0]["restart-prep"], ["brc_encounter boss=restart-prep event=engage"])

    def test_a_missing_or_doubled_mark_voids_the_stimulus(self):
        def without(at):
            return lambda lines, i: [line for n, line in enumerate(lines) if n != i[at]]

        def twice(at):
            return lambda lines, i: lines[:i[at]] + [lines[i[at]]] + lines[i[at]:]

        def swapped(lines, i):
            lines[i["start"]], lines[i["end"]] = lines[i["end"]], lines[i["start"]]
            return lines
        for label, change in dict(no_start=without("start"), no_end=without("end"), two_starts=twice("start"),
                                  two_ends=twice("end"), swapped=swapped).items():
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
        self.edit = lambda session, lines: [line for line in lines if line != OWN]
        report = self.run_with(log_tags=TAGS)
        self.assertIn("lacks", self.case(report, "wipe")["void"])
        self.assertNotIn("wipe", self.judged[0])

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
        for word in (None, "", "1,,2", "1,2 3", "1,2;quit", 12):
            with self.subTest(word=word):
                facts = {"instance": INSTANCE} | ({} if word is None else {"carry": word})
                self.native = FakeNative(facts={"restart-prep": facts})
                report = self.run_with(carry=True)
                self.assertIn("carry", report["error"])
                self.assertEqual(self.restarted(), [])


if __name__ == "__main__":
    unittest.main()
