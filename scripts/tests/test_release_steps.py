"""release_checks/steps.py: a release's steps, what a failure takes back, and what a killed run leaves behind."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import release_records as records

NAMES = ("edits", "stop", "rows", "start", "watch")


class StepsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.made, self.refused = records.part("steps"), records.part("approvals").Refused
        self.notes = self.made.Notes(Path(temporary.name) / "work" / "phases.json")
        self.did, self.fails, self.said = [], {}, ""

    def _act(self, what: str):
        def act():
            if not what.startswith("undo "):  # it is noted before anything is done
                self.assertEqual(self.notes.steps()[what], "begun")
            self.did.append(what)
            if what in self.fails:
                raise self.fails[what]
        return act

    def steps(self):
        """Five of them; `edits` has nothing to take back, and from `start` on the new server runs."""
        return [self.made.Step(name, f"does {name}", f"way back of {name}", self._act(name),
                               None if name == "edits" else self._act(f"undo {name}"), name in ("start", "watch"))
                for name in NAMES]

    def run_(self, does, *args) -> list[str] | None:
        """The reasons it refused with, or None."""
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                does(self.steps(), self.notes, *args)
        except self.refused as refused:
            return refused.reasons
        except Exception as error:
            self.fail(f"{type(error).__name__} ended it, and nobody was told how it stands")
        finally:
            self.said = out.getvalue()
        return None

    def test_each_step_says_what_it_does_and_its_way_back_first(self):
        self.fails["rows"] = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.run_(self.made.go)
        self.assertRegex(self.said, r"(?s)does edits\n.*way back of edits\n.*does rows\n.*way back of rows\n")
        self.assertNotIn("does start", self.said)
        self.assertEqual(self.did, ["edits", "stop", "rows"])  # a person broke it off: nothing by itself
        self.assertEqual(self.notes.steps(), dict(edits="done", stop="done", rows="begun"))

    def test_all_go_through(self):
        self.assertIsNone(self.run_(self.made.go))
        self.assertEqual(self.did, list(NAMES))
        self.assertEqual(set(self.notes.steps().values()), {"done"})

    def test_a_failure_takes_everything_back_from_its_own_step_on(self):
        for error in (self.refused(["no rows"]), OSError("no rows"), ValueError("no rows")):
            with self.subTest(error=error):
                self.setUp()
                self.fails["rows"] = error
                self.assertRegex("\n".join(self.run_(self.made.go)), "rows: .*no rows")
                self.assertEqual(self.did, ["edits", "stop", "rows", "undo rows", "undo stop"])
                self.assertEqual(self.notes.steps(), dict(edits="done", stop="undone", rows="undone"))

    def test_with_the_new_server_running_nothing_is_taken_back_by_itself(self):
        self.fails["watch"] = self.refused(["a key has its default"])
        why = self.run_(self.made.go)
        self.assertRegex("\n".join(why), r"watch: a key has its default(?s:.*)nothing was taken back")
        self.assertEqual(self.did, list(NAMES))
        self.assertEqual(self.notes.steps()["watch"], "begun")

    def test_a_server_that_does_not_live_takes_everything_back(self):
        for name in ("start", "watch"):
            with self.subTest(step=name):
                self.setUp()
                self.fails[name] = self.made.Dead(["gone after 6 minutes"])
                self.assertRegex("\n".join(self.run_(self.made.go)), f"{name}: gone after 6 minutes")
                did = NAMES[:NAMES.index(name) + 1]
                self.assertEqual(self.did, [*did, *(f"undo {done}" for done in reversed(did) if done != "edits")])

    def test_a_way_back_that_fails_ends_the_taking_back_there(self):
        self.fails = dict(start=self.made.Dead(["not up"]), **{"undo rows": OSError("database gone")})
        why = "\n".join(self.run_(self.made.go))
        self.assertRegex(why, "start: not up")
        self.assertRegex(why, r"taking rows back: .*database gone(?s:.*)still in place: stop, rows")
        self.assertEqual(self.did[-2:], ["undo start", "undo rows"])
        self.assertEqual(self.notes.steps(), dict(edits="done", stop="done", rows="done", start="undone"))
        self.did, self.fails = [], {}
        self.assertIsNone(self.run_(self.made.back))  # again by hand, from the notes
        self.assertEqual(self.did, ["undo rows", "undo stop"])

    def unwritable(self, when, times=99):
        """The notes can't be replaced while `when` is true of what they would say, `times` times."""
        replace, left = self.made.os.replace, [times]

        def held(old, new):
            if left[0] and when(json.loads(Path(old).read_text(encoding="utf-8"))["steps"]):
                left[0] -= 1
                raise PermissionError(13, "Access is denied")
            return replace(old, new)
        return mock.patch.multiple(self.made.os, replace=held), mock.patch("time.sleep")

    def test_notes_that_another_program_holds_for_a_moment_are_written_again(self):
        held, sleep = self.unwritable(lambda steps: steps.get("rows") == "begun", times=2)
        with held, sleep as slept:
            self.assertIsNone(self.run_(self.made.go))
        self.assertEqual(slept.call_count, 2)
        self.assertEqual(set(self.notes.steps().values()), {"done"})

    def test_a_step_that_cannot_be_noted_takes_back_what_was_done(self):
        """Also the one that starts the new server: it hasn't begun, so nothing new runs."""
        for name, how, did in (("rows", "begun", ["edits", "stop"]), ("rows", "done", ["edits", "stop", "rows"]),
                               ("start", "begun", ["edits", "stop", "rows"])):
            with self.subTest(name=name, how=how):
                self.setUp()
                held, sleep = self.unwritable(lambda steps: steps.get(name) == how)
                with held, sleep:
                    self.assertRegex("\n".join(self.run_(self.made.go)), f"{name}: PermissionError(?s:.*)taken back")
                self.assertEqual(self.did, [*did, *(f"undo {done}" for done in reversed(did) if done != "edits")])

    def test_with_the_new_server_running_a_note_takes_nothing_back(self):
        for name, how in (("start", "done"), ("watch", "begun")):
            with self.subTest(name=name, how=how):
                self.setUp()
                held, sleep = self.unwritable(lambda steps: steps.get(name) == how)
                with held, sleep:
                    self.assertRegex("\n".join(self.run_(self.made.go)), "Permission(?s:.*)nothing was taken back")
                self.assertEqual(self.did, list(NAMES[:4]))

    def test_a_way_back_that_cannot_be_noted_goes_on(self):
        """Each part of it can be done again, and what is left would keep the servers down."""
        self.fails["rows"] = self.refused(["THE REASON"])
        held, sleep = self.unwritable(lambda steps: "undone" in steps.values())
        with held, sleep:
            why = "\n".join(self.run_(self.made.go))
        self.assertRegex(why, "rows: THE REASON(?s:.*)everything before it was taken back")
        self.assertEqual(self.did, ["edits", "stop", "rows", "undo rows", "undo stop"])
        self.assertIn("the notes can't say that rows was taken back (PermissionError)", self.said)

    def test_after_a_whole_way_back_no_step_looks_half_done(self):
        """`edits` stays as it was: it lies before everything that can be taken back."""
        self.fails["watch"] = self.made.Dead(["gone"])
        steps = self.steps()
        self.steps = lambda: [step._replace(undo=None) if step.name in ("rows", "watch") else step for step in steps]
        self.run_(self.made.go)
        self.assertEqual(self.notes.steps(), dict(edits="done", stop="undone", rows="undone", start="undone",
                                                  watch="undone"))

    def test_a_killed_run_is_taken_back_from_its_notes(self):
        for name in ("edits", "stop"):
            self.notes.put(name, "done")
        self.notes.put("rows", "begun")
        self.assertIsNone(self.run_(self.made.back))
        self.assertEqual(self.did, ["undo rows", "undo stop"])
        self.did = []
        self.assertIsNone(self.run_(self.made.back))
        self.assertEqual(self.did, [])
        self.assertIn("nothing to take back", self.said)

    def test_a_folder_that_a_run_has_used_is_not_used_again(self):
        self.notes.put("edits", "undone")
        self.assertRegex("\n".join(self.run_(self.made.go)), "another run")
        self.assertEqual(self.did, [])

    def test_notes_that_cannot_be_read_refuse(self):
        self.notes.put("edits", "done")
        whole = json.loads(self.notes.path.read_text(encoding="utf-8"))
        for text in ("", "{", "[]", *(json.dumps(dict(whole, **other)) for other in (
                dict(version=2), dict(steps=dict(edits="gone")), dict(steps=dict(another="done")), dict(kept=[])))):
            with self.subTest(text=text):
                self.notes.path.write_text(text, encoding="utf-8")
                for does in (self.made.go, self.made.back):
                    self.assertTrue(self.run_(does))
                self.assertEqual(self.did, [])

    def test_the_state_names_each_step_that_is_in_place(self):
        for name, how in (("edits", "done"), ("stop", "done"), ("rows", "begun")):
            self.notes.put(name, how)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.made.state(self.steps(), self.notes)
        self.assertRegex(out.getvalue(), r"(?s)edits: done.*stop: done.*rows: begun, so perhaps half done.*"
                                         r"start: not begun")

    def test_notes_that_cannot_be_read_hide_no_other_reason(self):
        """It is printed at every end, also at one that has a reason of its own."""
        self.notes.path.parent.mkdir()
        self.notes.path.write_text("{", encoding="utf-8")
        self.assertIsNone(self.run_(self.made.state))
        self.assertRegex(self.said, "How it stands: .*phases.json can't be read")

    def test_what_a_step_has_to_remember_outlives_the_run(self):
        self.notes.put("edits", "done")
        self.notes.keep("dumps", ["a.sql"])
        self.notes.put("stop", "begun")
        again = self.made.Notes(self.notes.path)
        self.assertEqual((again.kept("dumps"), again.steps()), (["a.sql"], dict(edits="done", stop="begun")))
        with self.assertRaisesRegex(self.refused, "the notes hold no journal"):
            again.kept("journal")


if __name__ == "__main__":
    unittest.main()
