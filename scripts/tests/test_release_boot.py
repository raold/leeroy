"""release_checks/boot.py: the new server's start, judged by the judge's own code: this checkout's, as a commit of a
made-up repository. The logs and the rows are made up."""
from __future__ import annotations

import contextlib
import io
import unittest

import release_records as records
import test_release_dungeons as others

AT = "2026-12-31 07:00:00 "
READY = f"{AT}WORLD: World Initialized In 1 Minutes 12 Seconds"


class BootTest(records.JudgedCase):
    def setUp(self):
        super().setUp()
        self.entry = min(records.good.IDS.entries)

    def against(self, errors=(), before=(), server=(READY,), commit=None, dungeon=("brc", 645)):
        paths = []
        for name, lines in (("Server", server), ("Errors", errors), ("before", before)):
            paths.append(path := self.data / f"{name}.log")
            if lines is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            found = records.part("boot").against(self.repo, commit or self.judge, self.data / "data", *dungeon,
                                                 *paths)
        self.said = out.getvalue()
        return "\n".join(found)

    def test_a_start_without_a_line_on_the_dungeon_passes(self):
        self.assertEqual(self.against([f"{AT}something about creature 3"]), "")
        self.assertIn("the judge's G1 on live: pass", self.said)

    def test_a_new_line_that_names_its_rows_its_map_or_its_script_is_told(self):
        for line in (f"creature {self.entry} has no model", "map 645 has no script", "instance_made_up has no code"):
            with self.subTest(line=line):
                self.assertRegex(self.against([AT + line]), "^G1 fail")

    def test_a_line_from_before_counts_only_if_it_names_the_map_or_the_script(self):
        """Live's own rows hold numbers that are the dungeon's too."""
        old = f"creature {self.entry} has no model"
        self.assertEqual(self.against([AT + old], [f"2026-12-30 01:02:03 {old}"]), "")
        self.assertIn("1 older lines left out", self.said)
        for line in ("map 645 has no script", "instance_made_up has no code"):
            with self.subTest(line=line):
                self.assertRegex(self.against([AT + line], [AT + line]), "^G1 fail")

    def test_a_line_that_live_writes_in_its_server_log_alone_is_told_too(self):
        """Live's settings leave warnings out, and one that is in no error log would go by."""
        for line in ("map 645 has no script", "instance_made_up has no code"):
            with self.subTest(line=line):
                self.assertRegex(self.against(server=(READY, AT + line)), "^G1 fail")
                self.assertRegex(self.against(server=(AT + line, READY), before=[AT + line]), "^G1 fail")
        old = f"creature {self.entry} has no model"  # a number of live's own, which that log is full of
        self.assertEqual(self.against([AT + old], [AT + old], server=(READY, AT + old)), "")
        self.assertIn("1 older lines left out", self.said)
        self.assertIn("live writes no warnings, which the judged starts did", self.said)

    def test_what_can_t_be_read_is_no_pass(self):
        self.assertRegex(self.against(server=["starting"]), "^G1 no data")
        for name in ("errors", "before", "server"):
            with self.subTest(name=name):
                self.assertRegex(self.against(**{name: None}), "^the judge can't read it: FileNotFoundError")
        (self.sql / "blackrock-caverns.sql").unlink()
        self.assertRegex(self.against(), "^the judge can't read it")

    def test_the_start_of_every_other_dungeon_can_be_asked_too(self):
        """Not every judge takes the same: the Stonecore's asks for its S5 runs and the ids of its loot as well."""
        for case, on_map in ((others.JadeSerpentTest, 960), (others.StonecoreTest, 725), (others.ThroneTest, 643)):
            with self.subTest(dungeon=case.key):
                for name, text in case.files.items():
                    (self.sql / name).write_text(text, encoding="utf-8")
                self.assertEqual(self.against(dungeon=(case.key, on_map)), "")
                self.assertIn("the judge's G1 on live: pass", self.said)
                self.assertRegex(self.against([f"{AT}map {on_map} has no script"], dungeon=(case.key, on_map)),
                                 "^G1 fail")

    def test_the_judge_s_own_commit_is_asked(self):
        with self.assertRaises(records.part("approvals").Refused):
            self.against(commit="e" * 40)


if __name__ == "__main__":
    unittest.main()
