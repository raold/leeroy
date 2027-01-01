"""release_checks/rows.py: only the judged package goes in, and the creatures come out again."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

import release_records as records

MAP, CREATURES = "made-up-caverns", "made-up-caverns-creatures"
# Says what the real one says, and keeps its world in a file beside it. As the real one it writes its note before it
# asks MySQL, and leaves it there if MySQL refuses (`fails`) or if it ends before it has read its rows back (`cut`).
INSTALLER = '''import json, sys
from pathlib import Path
file = Path(__file__).with_name("world.json")
world = json.loads(file.read_text())
def leave(code=0):
    file.write_text(json.dumps(world))
    sys.exit(code)
args = sys.argv[1:]
world["asked"].append(" ".join(a for a in args if not a.endswith(".sql")))
if args == ["--status"]:
    rows = {"creature": {str(n): dict(owners=[slug]) for n, slug in enumerate(world["in"])}}
    print(json.dumps(dict(rows=rows, pending=world["pending"])) if not world["mute"] else "no ledger")
    leave()
note = world["pending"]
cut_short = f"the install of {note and note['slug']} was cut short; re-run `{note and note['slug']} --go` first"
if args[0] == "--clear-pending":
    print(f"pending: {note}")
    if world["live"]:
        print(f"refusing: the pending note's rows are live: creature [7]; {cut_short}", file=sys.stderr)
        leave(1)
    if "--go" in args and note:
        world["pending"] = None
        print("cleared")
    leave()
slug = args[0]
if "--sql-out" in args:
    Path(args[args.index("--sql-out") + 1]).write_bytes(world["sql"][slug].encode())
    leave()
if "--rollback" in args:
    if note:
        print(f"refusing: unsettled pending note: {cut_short}", file=sys.stderr)
        leave(1)
    print(f"{slug}: would delete rows")
    print(f"  kept: {world['kept'] or 'none'}")
    if "--go" in args:
        if world["online"]:
            print("refusing: the owner is online; nothing was changed", file=sys.stderr)
            leave(1)
        world["in"].remove(slug)
    leave()
new = slug not in world["in"] or slug in world["old"]
print(f"CONFLICT {world['conflicts']}")
if "--go" not in args:
    print(f"problems: {world['problems'] or 'none'}")
    print(f"dry run: would back up creature, copy 0 files, then run {int(new)} statements in one transaction:")
    leave()
if note and note["slug"] != slug:
    print(f"refusing: problems: unsettled pending note for {note['slug']}", file=sys.stderr)
    leave(1)
world["pending"] = dict(slug=slug, ts="now", rows=dict(creature=["7"]))
if world["fails"] == slug:
    print("mysql.exe failed: a deadlock", file=sys.stderr)
    leave(1)
if world["cut"] == slug:
    world["live"], world["cut"] = True, ""
    leave(1)
world["pending"], world["live"] = None, False
if not world["lazy"]:
    world["in"] = sorted({*world["in"], slug})
    world["old"] = [old for old in world["old"] if old != slug]
leave()
'''


class RowsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder, self.said, self.asking = Path(temporary.name), "", False
        self.refused = records.part("approvals").Refused
        (self.folder / "install.py").write_text(INSTALLER, encoding="utf-8")
        self.world = dict(asked=[], sql={MAP: "the map\n", CREATURES: "its creatures\n"}, pending=None, conflicts=0,
                          problems="", kept=[], online=False, fails="", cut="", live=False, lazy=False, mute=False)
        self.world.update({"in": [MAP], "old": [MAP]})  # the map is live already, its script is new
        self.judged = {f"{slug}.sql": hashlib.sha256(sql.encode()).hexdigest()
                       for slug, sql in self.world["sql"].items()}

    def ask(self, what: str) -> list[str]:
        """What it refused with; what the installer was asked is in `asked`."""
        self.world["asked"] = []
        (file := self.folder / "world.json").write_text(json.dumps(self.world), encoding="utf-8")
        rows = records.part("rows").Rows(self.folder / "install.py", MAP, CREATURES, self.judged, self.folder / "sql")
        out, why = io.StringIO(), []
        try:
            with contextlib.redirect_stdout(out):
                rows.take_out(lambda: self.asking) if what == "take_out" else getattr(rows, what)()
        except self.refused as refused:
            why = refused.reasons
        self.world, self.said = json.loads(file.read_text(encoding="utf-8")), out.getvalue()
        return why

    def gone_in(self) -> list[str]:
        return [asked for asked in self.world["asked"] if "--go" in asked]

    def test_the_check_reads_the_package_and_both_dry_runs_and_changes_nothing(self):
        self.assertEqual(self.ask("check"), [])
        self.assertEqual(self.gone_in(), [])
        self.assertIn(f"{MAP} --revise", self.world["asked"])
        self.assertIn(CREATURES, self.world["asked"])
        self.assertRegex(self.said, rf"(?s){MAP}: .*run 1 statements.*{CREATURES}: .*run 1 statements")

    def test_the_map_goes_in_first_then_the_creatures(self):
        self.assertEqual(self.ask("put"), [])
        self.assertEqual(self.gone_in(), [f"{MAP} --revise --go", f"{CREATURES} --go"])
        self.assertEqual((self.world["in"], self.world["old"]), ([MAP, CREATURES], []))

    def test_another_package_than_the_judged_one_refuses(self):
        for slug in (MAP, CREATURES):
            with self.subTest(slug=slug):
                self.setUp()
                self.world["sql"][slug] += "one more row\n"
                for what in ("check", "put"):
                    self.assertRegex("\n".join(self.ask(what)), f"{slug}: .*not the judged")
                self.assertNotIn(CREATURES, self.world["in"])

    def test_a_report_on_other_files_refuses(self):
        whole = self.judged
        for judged in ({}, None, {f"{MAP}.sql": whole[f"{MAP}.sql"]}, dict(whole, **{"spells.sql": "0" * 64})):
            with self.subTest(judged=judged):
                self.setUp()
                self.judged = judged
                for what in ("check", "put"):
                    self.assertRegex("\n".join(self.ask(what)), "the report names other files")
                self.assertEqual(self.gone_in(), [])

    def test_a_conflict_a_problem_an_open_note_or_creatures_that_are_in_refuse(self):
        for change, why in ((dict(conflicts=2), "CONFLICT 2"), (dict(problems="['no loot 7']"), "no loot 7"),
                            (dict(pending=dict(slug="another", ts="then")), "another.*isn't settled"),
                            (dict(mute=True), "ledger can't be read"),
                            ({"in": [MAP, CREATURES]}, "creatures are in already")):
            with self.subTest(change=change):
                self.setUp()
                self.world.update(change)
                for what in ("check", "put"):
                    self.assertRegex("\n".join(self.ask(what)), why)
                    self.assertEqual(self.gone_in(), [])

    def test_a_second_word_on_conflicts_or_problems_refuses(self):
        """Both hold for the whole plan, so another one, cut or not, says that a part of it is missing here."""
        said = """print(f"CONFLICT {world['conflicts']}")\n"""
        self.assertIn(said, INSTALLER)
        for more in ("CONFLICT 3", "CONFLICT", "problems: ['no lo", "dry run: would"):
            with self.subTest(more=more):
                self.setUp()
                (self.folder / "install.py").write_text(INSTALLER.replace(said, f"{said}print({more!r})\n"),
                                                        encoding="utf-8")
                self.assertRegex("\n".join(self.ask("check")), re.escape(more))
                self.assertEqual(self.gone_in(), [])

    def test_a_package_that_changes_between_the_two_refuses_the_second(self):
        text = INSTALLER.replace('    world["old"] =', f'    world["sql"]["{CREATURES}"] += "late"\n    world["old"] =')
        self.assertNotEqual(text, INSTALLER)
        (self.folder / "install.py").write_text(text, encoding="utf-8")
        self.assertRegex("\n".join(self.ask("put")), f"{CREATURES}: .*not the judged")
        self.assertEqual(self.gone_in(), [f"{MAP} --revise --go"])

    def test_a_go_that_fails_or_does_nothing_refuses(self):
        for slug in (MAP, CREATURES):
            with self.subTest(slug=slug):
                self.setUp()
                self.world["fails"] = slug
                self.assertRegex("\n".join(self.ask("put")), f"{slug}.*a deadlock")
        self.setUp()
        self.world["lazy"] = True
        self.assertRegex("\n".join(self.ask("put")), f"{MAP}: .*1 statements? left")

    def test_the_way_back_takes_the_creatures_out_and_leaves_the_map(self):
        self.ask("put")
        self.assertEqual(self.ask("take_out"), [])
        self.assertEqual(self.gone_in(), [f"{CREATURES} --rollback --go"])
        self.assertEqual(self.world["in"], [MAP])
        self.assertRegex(self.said, "the map's script stays set")
        self.assertEqual(self.ask("take_out"), [])  # again after a kill
        self.assertEqual(self.gone_in(), [])

    def test_a_way_back_that_cannot_be_whole_says_so(self):
        for change, why in ((dict(online=True), "the owner is online"),
                            (dict(kept=["creature 7 (2 live rows)"]), "creature 7"),
                            (dict(pending=dict(slug="another", ts="now")), "another.*isn't settled"),
                            (dict(mute=True), "ledger can't be read")):
            with self.subTest(change=change):
                self.setUp()
                self.world["in"] = [MAP, CREATURES]
                self.world.update(change)
                self.assertRegex("\n".join(self.ask("take_out")), why)
                self.assertIn(CREATURES, self.world["in"])

    def test_a_note_of_rows_that_never_went_in_is_cleared_on_the_way_back(self):
        """The installer leaves it when MySQL refuses, and it would block every way back."""
        for slug in (MAP, CREATURES):
            with self.subTest(slug=slug):
                self.setUp()
                self.world["fails"] = slug
                self.assertRegex("\n".join(self.ask("put")), "a deadlock")
                self.assertEqual(self.world["pending"]["slug"], slug)
                self.assertEqual(self.ask("take_out"), [])
                self.assertEqual(self.gone_in(), ["--clear-pending --go"])
                self.assertEqual((self.world["in"], self.world["pending"]), ([MAP], None))
                self.assertIn(f"the installer's note on {slug} is settled: no new row of it is live", self.said)

    def test_a_note_of_rows_that_did_go_in_is_settled_and_they_come_out(self):
        for slug, asked in ((MAP, [f"{MAP} --go"]), (CREATURES, [f"{CREATURES} --go", f"{CREATURES} --rollback --go"])):
            with self.subTest(slug=slug):
                self.setUp()
                self.world["cut"] = slug
                self.ask("put")
                self.assertTrue(self.world["live"])
                self.assertEqual(self.ask("take_out"), [])
                self.assertEqual(self.gone_in(), asked)
                self.assertEqual((self.world["in"], self.world["pending"]), ([MAP], None))

    def test_a_note_isn_t_settled_while_mysql_may_still_put_its_rows_in(self):
        """The installer was killed and its mysql.exe wasn't."""
        self.world["fails"], self.asking = CREATURES, True
        self.ask("put")
        self.assertRegex("\n".join(self.ask("take_out")), "a mysql.exe still runs.*once it has ended")
        self.assertEqual(self.gone_in(), [])
        self.assertEqual(self.world["pending"]["slug"], CREATURES)

    def test_characters_that_a_dead_server_left_online_are_named(self):
        self.world.update({"in": [MAP, CREATURES], "online": True})
        self.assertRegex("\n".join(self.ask("take_out")), "(?s)the owner is online.*a server that died leaves them "
                                                          "marked as online until one has started again")

    def test_rows_that_another_dungeon_brought_or_nobody_has_may_stay(self):
        self.world["in"] = [MAP, CREATURES]
        self.world["kept"] = ["spell_dbc 5 (shared with ['another'])", "creature 7 (gone already)"]
        self.assertEqual(self.ask("take_out"), [])
        self.assertEqual(self.world["in"], [MAP])
        self.assertIn("spell_dbc 5", self.said)


if __name__ == "__main__":
    unittest.main()
