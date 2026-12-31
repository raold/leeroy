"""The PM's signed lines: tied to one report, each for one thing that was found, and nothing in them that can't be seen
(PM, 2026-12-31). And the files that an answer rests on, each read once."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest import mock

import release_records as records
from release_records import sha

BUILD, REPORT, MERGED = "a" * 40, "9" * 64, "d" * 40
FIRST = f"release {BUILD} {REPORT}"
MERGE = f"merges 901 {MERGED} it only adds a line"
OLDER = "20261220_090000-brc-stim-cccccccc"


class ApprovalCase(unittest.TestCase):
    def setUp(self):
        self.approvals = records.part("approvals")
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-approvals-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.evidence = self.root / "checksum.txt"
        self.evidence.write_text("the rows' checksum\n", encoding="utf-8")
        self.needs = {("merges", "901", MERGED): self.approvals.Need("the judge may expect its lines")}

    def signed(self, text):
        """The lines that were used and every reason, with the approvals file as these bytes or lines."""
        path = self.root / "approvals.txt"
        path.write_bytes(text if isinstance(text, bytes) else "\n".join(text).encode("utf-8"))
        return self.approvals.signed(self.approvals.Files(), self.needs, path, BUILD, REPORT)

    def goes_on(self, text, *used):
        self.assertEqual(self.signed(text), (dict(used), []))

    def refused(self, words, text):
        reasons = "\n".join(self.signed(text)[1])
        self.assertRegex(reasons, words)
        return reasons


class LineTest(ApprovalCase):
    def test_a_line_that_fits_is_used_with_what_it_allows(self):
        self.goes_on([FIRST, MERGE], (MERGE, "the judge may expect its lines"))
        self.goes_on([FIRST, "", "# for the release of Blackrock", MERGE, ""],
                     (MERGE, "the judge may expect its lines"))
        self.refused(f"merges: no signed line for 901 {MERGED} \\(the judge may expect its lines\\)", [FIRST])

    def test_the_file_begins_with_the_build_and_the_report_it_is_for(self):
        """So none written for another report fits (R2, I6)."""
        for first in (f"release {BUILD} {'8' * 64}", f"release {'b' * 40} {REPORT}", f"report {REPORT}", FIRST + " x",
                      f"# {FIRST}", "", f" {FIRST}", FIRST.replace(" ", "  ", 1)):
            with self.subTest(first=first):
                self.refused("approvals: its first line", [first, MERGE])
        self.refused("approvals: its first line", [MERGE, FIRST])
        self.refused("approvals: its first line", b"")

    def test_a_line_that_fits_nothing_refuses(self):
        for line in (MERGE.replace("901", "902"), MERGE.replace("d", "c"), "approve everything in this report please",
                     "merges", "merges 901", FIRST, "finding x it is only a small thing", "guard"):
            with self.subTest(line=line):
                self.refused("approvals: a line lacks anything here that it fits", [FIRST, MERGE, line])

    def test_a_reason_has_three_words_with_letters(self):
        for reason, on in (("it adds lines", True), ("it is", False), ("", False), (". . . .", False),
                           ("- - - -", False), ("1 2 3 4", False), ("it is 4 .", False), ("the 2nd boss", True)):
            with self.subTest(reason=reason):
                self.assertEqual(self.signed([FIRST, f"merges 901 {MERGED} {reason}"])[1] == [], on)

    def test_the_same_line_twice_refuses(self):
        self.refused("approvals: twice", [FIRST, MERGE, MERGE])
        self.refused("approvals: twice", [FIRST, MERGE, MERGE + " too"])

    def test_nothing_that_can_t_be_seen_is_in_the_file(self):
        """An editor shows a comment and the script read a signature behind it (I5)."""
        for hidden in ("\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\r", "\x00", "\u200b", "\u202e", "\xa0",
                       "\u3164", "\t", "\ufeff", "\u0435"):
            with self.subTest(hidden=repr(hidden)):
                named = f"line 2 .*U\\+{ord(hidden):04X}"
                self.refused(named, [FIRST, f"# not signed yet:{hidden}{MERGE}"])
                self.refused(named, [FIRST, f"merges 901 {MERGED} {hidden} {hidden} {hidden} {hidden}"])
        self.refused("line 1 .*U\\+FEFF", ["\ufeff" + FIRST, MERGE])
        self.refused("line 2 .*U\\+FFFD", f"{FIRST}\n".encode() + b"\xff\xfe\n" + MERGE.encode())

    def test_lines_that_end_as_windows_ends_them_are_read(self):
        self.goes_on(f"{FIRST}\r\n{MERGE}\r\n".encode(), (MERGE, "the judge may expect its lines"))
        self.refused("line 1 .*U\\+000D", f"{FIRST}\r\r\n{MERGE}\r\n".encode())


class EvidenceTest(ApprovalCase):
    def setUp(self):
        super().setUp()
        self.wanted = None
        self.needs = {("rows_unknown", OLDER): self.approvals.Need("its rows", proves=lambda path, data: self.wanted)}

    def line(self, path=None, digest=None):
        path = path or self.evidence
        return f"rows_unknown {OLDER} {path} {digest or sha(path)}"

    def test_evidence_is_a_file_with_its_hash(self):
        self.goes_on([FIRST, self.line()], (self.line(), "its rows"))
        for line in (self.line(digest="0" * 64), self.line() + " more", self.line().rsplit(" ", 1)[0],
                     self.line(self.root / "none.txt", "0" * 64), self.line(self.root, "0" * 64)):
            with self.subTest(line=line):
                self.refused("approvals: a line lacks", [FIRST, line])
        self.wanted = "a word on the rows"
        self.refused("approvals: a line lacks a word on the rows", [FIRST, self.line()])

    def test_evidence_with_a_reason_behind_it(self):
        """A run whose runner was killed needs both."""
        self.needs = {("strand", "x", "none"): self.approvals.Need("it", proves=lambda path, data: self.wanted,
                                                                   reasoned=True)}
        line = f"strand x none {self.evidence} {sha(self.evidence)}"
        self.goes_on([FIRST, f"{line} the power went out"], (f"{line} the power went out", "it"))
        for more in ("", " power", " . . . ."):
            self.refused("a line lacks a reason of at least 3 words", [FIRST, line + more])
        self.refused("write: strand x none <evidence file> <its sha256> <the reason, at least 3 words>", [FIRST])

    def test_empty_evidence_refuses(self):
        for text in ("", " \n\r\n\t"):
            self.evidence.write_text(text, encoding="utf-8")
            self.refused("approvals: a line lacks .*checksum.txt", [FIRST, self.line()])


class FindingTest(ApprovalCase):
    def setUp(self):
        super().setUp()
        self.needs = self.approvals.findings()

    def test_a_finding_is_signed_by_an_id_of_the_script_s_own_list(self):
        """What no report holds. Each id says what it allows; a typo is no approval (PM, 2026-12-30)."""
        line = "finding bots-inside the restart test passed all four cases"
        used, bad = self.signed([FIRST, line])
        self.assertEqual((list(used), bad), ([line], []))
        self.assertIn("never in the released one", used[line])
        self.goes_on([FIRST])  # none has to be there
        for name in ("bots-insde", "Bots-inside", "clash-69-1"):
            with self.subTest(name=name):
                self.refused("approvals.*" + name, [FIRST, line.replace("bots-inside", name)])


class FileTest(ApprovalCase):
    def test_without_the_file_every_line_is_missing(self):
        """And said to be, instead of a word on the file alone (M8)."""
        try:
            used, bad = self.approvals.signed(self.approvals.Files(), self.needs, self.root / "none.txt", BUILD, REPORT)
        except OSError as error:
            self.fail(f"the check stopped: {error!r}")
        self.assertEqual(used, {})
        self.assertRegex("\n".join(bad), "approvals: none.txt can't be read")
        self.assertRegex("\n".join(bad), f"merges: no signed line for 901 {MERGED}")

    def test_a_file_that_was_not_there_and_is_later_refuses(self):
        """The guard may note a hold in the meantime (M12)."""
        files, path = self.approvals.Files(), self.root / "guard-void.json"
        try:
            self.assertIsNone(files.record(path))
        except FileNotFoundError:
            self.fail("what isn't there is an answer")
        files.unchanged()
        path.write_text("{}", encoding="utf-8")
        with self.assertRaises(self.approvals.Refused) as caught:
            files.unchanged()
        self.assertRegex(caught.exception.reasons[0], "guard-void.json is there now")

    def test_a_file_that_changes_after_it_was_read_refuses(self):
        """What was hashed is what decided (M1)."""
        files = self.approvals.Files()
        self.assertEqual(files.read(self.evidence), self.evidence.read_bytes())
        self.assertEqual(files.sha(self.evidence), sha(self.evidence))
        files.unchanged()
        self.evidence.write_text("other rows\n", encoding="utf-8")
        for again in (files.unchanged, lambda: files.read(self.evidence)):
            with self.assertRaises(self.approvals.Refused) as caught:
                again()
            self.assertRegex(caught.exception.reasons[0], "checksum.txt.*changed")
        self.evidence.unlink()
        with self.assertRaises(self.approvals.Refused):
            files.unchanged()

    def test_a_record_that_another_program_holds_open_refuses(self):
        path = self.root / "guard-void.json"
        path.write_text("{}", encoding="utf-8")
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(13, "in use")):
            with self.assertRaises(self.approvals.Refused) as caught:
                self.approvals.Files().record(path)
        self.assertRegex(caught.exception.reasons[0], r"guard-void.json: it can't be read whole \(PermissionError")

    def test_a_record_that_is_there_and_can_t_be_read_whole_refuses_with_its_name(self):
        """Of a key that is there twice the last one would win, also over `"ok": false` (M2)."""
        path = self.root / "20261220_120000-brc-sets-aaaaaaaa" / "report.json"
        path.parent.mkdir()
        for text in ('{"ok": true, "gates": [{"name": "G1"}, {"name": "G2"}]}', '\ufeff{"ok": true}'):
            path.write_text(text, encoding="utf-8")
            self.assertIs(self.approvals.Files().record(path)["ok"], True)
        for text, why in (('{"ok": false, "ok": true}', "twice"), ("", "JSONDecodeError"), ("null", "no record"),
                          ('{"gates": [{"verdict": "fail", "verdict": "pass"}]}', "twice"), ("[]", "no record"),
                          ('{"ok": tr', "JSONDecodeError"), ('"ok"', "no record"), (b'{"ok": "\xff"}', "UnicodeDecode"),
                          (None, "Error")):
            with self.subTest(text=text):
                path.unlink()
                if text is None:
                    path.mkdir()  # nobody can read a folder
                else:
                    path.write_bytes(text if isinstance(text, bytes) else text.encode())
                try:
                    said = self.approvals.Files().record(path)
                except self.approvals.Refused as error:
                    [said] = error.reasons
                except (OSError, ValueError) as error:
                    said = repr(error)
                self.assertRegex(str(said), rf"^{path.parent.name}/report.json: it can't be read whole \(.*{why}")

    def test_a_file_that_is_a_list_is_read_as_one_alone(self):
        """A person's rulings are."""
        path = self.root / "rulings.json"
        path.write_text('[{"plan": "tp-1"}]', encoding="utf-8")
        for kind, text, said in ((list, None, [dict(plan="tp-1")]), (dict, None, None), (list, "{}", None),
                                 (list, "null", None), (list, '[{"plan": 1, "plan": 2}]', None), (list, "[", None)):
            with self.subTest(kind=kind, text=text):
                if text:
                    path.write_text(text, encoding="utf-8")
                try:
                    found = self.approvals.Files().record(path, kind)
                except self.approvals.Refused as error:
                    found = self.assertIn("rulings.json: it can't be read whole", error.reasons[0])
                except TypeError as error:
                    found = repr(error)
                self.assertEqual(found, said)


if __name__ == "__main__":
    unittest.main()
