"""The release of a dungeon that needs no build, and its way back, on the made-up installation of the judged release.
The servers, the databases and the installers are made up; the proof of the way back is a real one on a made-up copy."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import types
import unittest

import release_parts
from release_parts import CREATURES, MAP, noted
import release_records as records
from test_ac_release_config import ITEMS
from test_ac_release_import import load
from test_ac_release_judged import DUMP, MadeUpMachine, ReleaseCase
from test_release_proof import dump_of, MadeUpServer

AT = Path("client-patches", "install")
SET = "pre-sc_20261231_070000"  # the dumps' folder
STAYS = "the spells 106104 and 106105, which patch S shows"
WORLD = '''cp "$AC_ROOT/world.sql" "$out/acore_world.sql"
[[ -z ${CUT'''


class RowsMachine(MadeUpMachine):
    """Live's world is what the installers keep beside themselves."""
    def __init__(self, case):
        super().__init__(case)
        self.rows = dict(map_id=725, parts=case.parts, played=str(case.played), beside=[], stays=[STAYS])
        self.mysql, self.left_inside, self.runs = "X:/bin/mysql.exe", [], [("explorer.exe", None)]
        self.instances = 0

    def sql(self, database, query):
        if "sql_mode" in query:
            return [["STRICT"]]
        if "SELECT guid FROM characters WHERE map" in query:
            return self.left_inside
        if "FROM instance WHERE map" in query:
            return [[str(self.instances)]]
        return super().sql(database, query)

    def dump(self, database, path, tables=()):
        path.write_text(dump_of(self.case.now_in(), self.case.more, tables), encoding="utf-8")

    def load(self, database, path):
        """The rows of a dump are the installers' world again. Their record stays as it is."""
        rows = {}
        for name, row in re.findall(r"INSERT INTO `(\w+)` VALUES \('([^']*)'\);", path.read_text(encoding="utf-8")):
            rows.setdefault(name, []).append(row)
        (scale,), (out,) = rows["spell_dbc"], rows["map_dbc"]
        self.case.change(scale=None if scale == "0" else scale, exit=out == "1", **{"in": rows.get("creature", [])})

    def programs(self):
        return self.runs


class RowsCase(ReleaseCase):
    def stand_in(self):
        self.rows, self.refused_ = load("ac-release-rows"), records.part("approvals").Refused
        self.assertIsNotNone(self.rows, "there is no such script")
        self.judged, self.more = self.rows.judged, []
        self.installers = self.root / AT
        self.installers.mkdir(parents=True)
        self.write(self.root / ".git/info/exclude", "/db_backup/\n/client-patches/\n/world.sql\n")
        self.world = release_parts.install(self.installers, live=self.bin / "Data")
        self.write(self.root / "world.sql", dump_of(self.world))
        self.assertEqual(DUMP.count("[[ -z ${CUT"), 1)
        self.write(self.root / "scripts/ac-backup.sh", DUMP.replace("[[ -z ${CUT", WORLD))
        self.git("commit", "-qm", "A dump with tables", "scripts/ac-backup.sh")
        self.live, self.edited = self.git("rev-parse", "HEAD"), self.git("status", "--porcelain")
        self.data, self.played, staged = self.bin / "Data", self.root.parent / "played", self.installers / "data"
        self.write(self.data / "dbc/Map.dbc", "maps\n")
        for root in (staged, self.played):
            self.write(root / "maps/7250101.map", "ground\n")
            self.write(root / "vmaps/725.vmtree", "tree\n")
        self.begins()
        self.parts = release_parts.named(self.installers)
        self.parts[2]["data"] = str(staged)
        self.before = self.bytes()
        self.machine = RowsMachine(self)
        snapshots = self.machine.data / "snapshots"
        self.out, self.proof, self.brc = snapshots / "release-sc", snapshots / "proof-sc", snapshots / "release-brc"
        self.brc.mkdir(parents=True)
        MadeUpServer.made, MadeUpServer.loads, MadeUpServer.stays, MadeUpServer.at = [], None, None, AT
        self.addCleanup(setattr, MadeUpServer, "at", Path("patches", "install"))
        self.proof.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                self.rows.proof.prove(self.machine, self.a_dump(), self.proof, server=MadeUpServer,
                                      run=release_parts.run)
            except self.refused_ as error:
                self.fail(f"there is no proof to begin with: {error}")
        self.args = types.SimpleNamespace(run=self.root.parent / "runs/stim", sha="", approvals="", build=self.build,
                                          dungeon="sc", settings=self.settings, live=self.brc, proof=self.proof)
        self.release = self.a_release(self.out)
        sql = {part["file"]: self.sha(self.world["sql"][Path(part["file"]).stem]) for part in self.parts}
        self.yes = types.SimpleNamespace(used={}, rests=["full runs: three clears"], judged_rest=False,
                                         strand_off=False, core="c" * 40, judge="j" * 40, sql=sql)
        self.found, self.shut, self.looks, self.asked, self.looked = [], [], [], [], []
        self.patch(self.judged.native, "check_report", lambda *args, **how: self.asked.append((args, how)) or self.yes)
        self.patch(self.judged.gate, "look", lambda *_, **how: self.looks.append(how) or self.shut)
        self.patch(self.judged.gate, "twice", lambda *_: None)
        self.patch(self.judged.running, "look", lambda *args: self.looked.append(args) or self.found)
        self.patch(self.judged, "_run", self.rows._run)

    def begins(self):
        """What else live has before the proof is made."""

    def a_release(self, out):
        release = self.rows.Release(self.machine, out, self.args, self.machine.wait)
        release.installers = release_parts.run
        return release

    @staticmethod
    def sha(text):
        return hashlib.sha256(text.encode()).hexdigest()

    def a_dump(self):
        folder = self.root.parent / "dump"
        for name in ("acore_world", "acore_characters"):
            self.write(folder / f"{name}.sql", dump_of(self.world))
        return folder

    def now_in(self):
        return json.loads((self.installers / "world.json").read_text(encoding="utf-8"))

    def change(self, **more):
        (self.installers / "world.json").write_text(json.dumps({**self.now_in(), **more}), encoding="utf-8")

    def done(self):
        return [line for line in self.machine.actions() if not line.startswith("started binary")]

    def untouched(self, restarted):
        now = self.now_in()
        self.assertEqual((now["in"], now["scale"], now["exit"], now["files"]), ([], None, False, {}))
        self.assertEqual(sorted(path.name for path in self.data.rglob("*") if path.is_file()), ["Map.dbc"])
        self.assertEqual(self.bytes(), self.before)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.live)
        self.assertEqual(self.git("status", "--porcelain"), self.edited)
        self.assertTrue(all(self.machine.servers().values()))
        self.assertEqual("server stop" in self.machine.actions(), restarted)


class GoTest(RowsCase):
    def test_a_release_goes_from_the_report_to_the_running_server(self):
        said = self.run_()
        self.assertEqual(self.done(), ["backup pre-sc", "server stop", "server start"])
        now = self.now_in()
        self.assertEqual((now["in"], now["scale"], now["exit"]), ([MAP, CREATURES], "0.22", True))
        self.assertEqual((self.data / "maps/7250101.map").read_text(), "ground\n")
        self.assertIn(f"{ITEMS}3".encode(), self.bytes()["playerbots.conf"])
        self.assertNotIn(b"Playerbots.New = 1", self.bytes()["playerbots.conf"])
        self.assertEqual(set(self.release.notes.steps().values()), {"done"})
        self.assertEqual(list(self.release.notes.steps()), ["report", "rehearsal", "gate", "dumps", "old server",
                                                            "stop", "configs", "rows", "start", "server", "look"])
        self.assertRegex(self.release.command("back", self.out), "ac-release-rows.py back --go --settings .*release-sc")
        self.assertIn("Done.", said)

    def test_the_owner_s_edits_and_the_checkout_stay_where_they_are(self):
        self.run_()
        self.assertEqual(self.git("rev-parse", "HEAD"), self.live)
        self.assertEqual(self.git("status", "--porcelain"), self.edited)
        self.assertEqual((self.root / "mind/app.py").read_text(), "the owner's\n")
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "old binary")
        self.assertFalse(list(self.out.glob("edits-*")))

    def test_the_report_is_asked_for_what_the_installers_write_now_and_for_live_s_build(self):
        self.run_()
        for args, how in self.asked:
            self.assertEqual(args[0], self.root)
            self.assertEqual((how["sql_out"], how["live"]), (self.out / "rows", self.brc))
        self.assertEqual(len(self.asked), 2)  # once more right before the stop
        self.assertEqual({path.name for path in (self.out / "rows").iterdir()}, set(self.yes.sql))

    def test_the_look_compares_the_map_files_that_are_on_live_now(self):
        self.run_()
        played = self.looked[-1][1]
        self.assertEqual(played.maps(), [])
        (self.data / "maps/7250101.map").unlink()
        self.assertEqual(played.maps(), ["maps/7250101.map: only the played map has it"])

    def test_check_changes_nothing(self):
        self.assertIn("the gate is open now", self.run_("check"))
        self.untouched(restarted=False)
        self.assertEqual(self.machine.actions(), [])
        self.assertEqual(list(self.release.notes.steps()), ["report", "rehearsal", "gate"])

    def test_the_installers_records_are_copied_before_anything_goes_in(self):
        """Without them there is no way back, and the installers write them again and again."""
        self.run_()
        self.assertTrue((kept := self.out / "records" / AT / "world.json").is_file())
        kept = json.loads(kept.read_text(encoding="utf-8"))
        self.assertEqual((kept["in"], kept["files"], kept["scale"], kept["exit"]), ([], {}, None, False))

    def test_rest_settings_that_may_differ_are_told(self):
        """The PM has signed that they may, and has to see in what."""
        for name, repo in self.repos.items():
            self.install(repo, name, 2)
        self.assertIn("live's rest settings stay as they are: DungeonClear.SmartRest is 1, not 0; "
                      "DungeonClear.RestManaPct is 0, not 65\n", self.run_("check"))

    def test_the_look_asks_for_this_start_this_program_and_this_map(self):
        self.run_()
        (_, looked, checks), = self.looked
        self.assertIs(checks, self.judged.running.PLAYED)
        self.assertEqual((looked.key, looked.map_id, looked.rows_left(), looked.maps()), ("sc", 725, 0, []))
        self.assertEqual(looked.exe, self.sha("old binary"))
        self.assertEqual(looked.keys, ["Playerbots.UnobtainableItems"])
        self.assertEqual(looked.since, self.release.notes.kept("since"))
        self.found = ["listed: no"]
        self.run_("after", refuses="listed: no")


class RefusesTest(RowsCase):
    """Before the stop nothing is changed, whatever is found."""
    def refuses(self, words, command="go"):
        self.run_(command, refuses=words)
        self.untouched(restarted=False)

    def test_without_a_proof_that_fits(self):
        (self.proof / "proof.json").unlink()
        self.refuses("report: there is no proof of the way back")

    def test_an_installer_that_was_changed_since_the_proof(self):
        script = self.installers / "scale.py"
        script.write_text(script.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.refuses("report: client-patches/install/scale.py changed since the proof")

    def test_rows_that_the_report_doesn_t_name(self):
        self.yes.sql = {**self.yes.sql, "exit.sql": "0" * 64}
        self.refuses("exit.sql was proven as another file")

    def test_something_in_a_part_s_way_that_the_copy_didn_t_say(self):
        self.change(problems={CREATURES: ["no loot 7"]})
        self.proof.joinpath("proof.json").write_text(json.dumps({**json.loads(
            self.proof.joinpath("proof.json").read_text()), "records": {}}), encoding="utf-8")
        self.patch(self.rows.proof, "against", lambda *_: [])
        self.refuses(f"rehearsal: {CREATURES}.sql: no loot 7, which the copy didn't say")

    def test_other_map_files_than_the_played_ones(self):
        self.write(self.played / "maps/7250101.map", "older ground\n")
        self.refuses("rehearsal: maps/7250101.map isn't the played one")

    def test_judged_rest_settings_that_live_hasn_t_got(self):
        """Nothing here writes them. With `live-rest` signed they may differ."""
        self.yes.judged_rest = True
        for name, repo in self.repos.items():
            self.install(repo, name, 2)
        self.refuses("report: DungeonClear.SmartRest is 1, not 0")

    def test_a_world_that_isn_t_the_one_of_the_proof_any_more(self):
        self.write(self.root / "world.sql", dump_of({**self.world, "exit": True}))
        self.refuses("dumps: map_dbc isn't as it was at the proof")
        self.assertEqual(self.sets(), [SET])

    def test_a_config_that_was_edited_after_the_plan(self):
        """Nothing is written yet, so nobody has to go without the server for it."""
        self.patch(self.judged.gate, "twice", lambda *_: self.put(self.bots, "newer\n"))
        self.run_(refuses=r"(?s)stop: .*playerbots.conf was edited since: .*0\.new or 0\.old in .*config.*everything "
                          "before it was taken back")
        self.assertEqual(self.done(), ["backup pre-sc"])
        self.assertIn(b"newer", self.bytes()["playerbots.conf"])

    def test_a_client_s_file_that_isn_t_the_noted_one(self):
        self.write(self.client / "patch-W.MPQ", "another\n")
        self.refuses("report: patch W: ")

    def test_too_little_room_on_the_disk(self):
        self.patch(self.judged.shutil, "disk_usage", lambda _: types.SimpleNamespace(free=9.4 * 2 ** 30))
        self.refuses("rehearsal: 9 GB are free, not 10")

    def test_edits_that_a_release_with_a_build_still_holds(self):
        """That one has another script and other settings, so no command of this one brings them home."""
        self.write(self.brc / "edits-1" / self.judged.edits.RECORD, "{}")
        self.patch(self.judged.edits, "state", lambda _: "away")
        self.refuses("(?s)release-brc.edits-1 holds the owner's edits.*a release with a build, and its own script")
        self.assertNotIn("ac-release-rows.py back", self.why)


class BackTest(RowsCase):
    def test_a_part_that_fails_takes_the_release_back(self):
        for name in ("scale", "exit", MAP, CREATURES):
            with self.subTest(name=name):
                self.setUp()
                self.change(fails=name)
                script = self.proof / "proof.json"
                self.patch(self.rows.proof, "against", lambda *_: [])
                self.run_(refuses="(?s)rows: .*a deadlock.*everything before it was taken back")
                self.assertTrue(script.exists())
                self.untouched(restarted=True)
                self.doCleanups()

    def test_map_files_that_are_not_all_there_never_meet_a_server(self):
        for name in ("7250101.map", "725.vmtree"):
            with self.subTest(name=name):
                self.setUp()
                self.change(halfway=name)
                self.patch(self.rows.proof, "against", lambda *_: [])
                said = self.run_(refuses="(?s)rows: .*No space left.*everything before it was taken back")
                self.assertEqual(self.done(), ["backup pre-sc", "server stop", "server start"])  # the old one, last
                self.assertIn(f"{name}.cata-tmp goes as well: a copy that broke off left it", said)
                self.untouched(restarted=True)
                self.doCleanups()

    def test_a_config_that_is_edited_during_the_stop_keeps_no_server_down(self):
        """It was never written, so there is nothing of it to take back."""
        script = self.machine.script

        def edits(name, *args, **how):
            if (name, args) == ("ac-server.sh", ("stop",)):
                self.put(self.bots, "newer\n")
            return script(name, *args, **how)
        self.machine.script = edits
        self.run_(refuses="(?s)configs: .*playerbots.conf was edited since.*everything before it was taken back")
        self.assertTrue(all(self.machine.servers().values()))
        self.assertIn(b"newer", self.bytes()["playerbots.conf"])
        self.assertEqual(self.now_in()["in"], [])

    def test_nor_does_it_stop_a_way_back_that_goes_on_later(self):
        """The config was never written, and the first way back came to its end elsewhere."""
        script, start_old = self.machine.script, self.release.start_old

        def edits(name, *args, **how):
            if (name, args) == ("ac-server.sh", ("stop",)):
                self.put(self.bots, "newer\n")
            return script(name, *args, **how)

        def fails():
            raise self.refused_(["no database"])
        self.machine.script, self.release.start_old = edits, fails
        self.run_(refuses="(?s)configs: .*edited since.*no database")
        self.release.start_old = start_old
        self.run_("back")
        self.assertTrue(all(self.machine.servers().values()))
        self.assertIn(b"newer", self.bytes()["playerbots.conf"])

    def test_what_can_t_be_deleted_is_told_and_keeps_no_server_down(self):
        self.change(halfway="7250101.map")
        self.patch(self.rows.proof, "against", lambda *_: [])
        unlink = Path.unlink

        def held(path, *args, **how):
            if path.name.endswith(".cata-tmp") and path.is_file():
                raise PermissionError("somebody reads it")
            return unlink(path, *args, **how)
        self.patch(Path, "unlink", held)
        said = self.run_(refuses="(?s)rows: .*No space left.*everything before it was taken back")
        self.assertRegex(said, "7250101.map.cata-tmp stays [(]PermissionError[)]: a copy that broke off left it")
        self.assertTrue(all(self.machine.servers().values()))

    def test_with_one_of_the_servers_down_the_gate_is_asked_for_everything(self):
        self.run_()
        self.machine.dead_after, self.looks[:] = self.machine.clock - 1, []
        self.shut = ["owner: in the game"]
        self.run_("back", refuses="gate: owner: in the game")
        self.assertEqual(self.looks, [dict(mind_down=False)])

    def test_a_server_that_dies_takes_it_back_by_itself(self):
        self.machine.dead_after, start_old = self.machine.clock + 300, self.release.start_old

        def another():  # it is the new one that dies
            self.machine.dead_after = None
            start_old()
        self.release.start_old = another
        self.run_(refuses="(?s)server: .*is gone after.*everything before it was taken back")
        self.untouched(restarted=True)

    def test_a_finding_of_the_look_leaves_the_new_server_to_the_pm(self):
        self.found = ["rows: something"]
        self.run_(refuses="(?s)look: rows: something.*nothing was taken back by itself")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        self.assertTrue(all(self.machine.servers().values()))

    def test_a_client_s_patch_that_changed_during_the_release_is_the_pm_s(self):
        look = self.judged.running.look
        self.patch(self.judged.running, "look", lambda *args: (
            self.write(self.client / "patch-W.MPQ", "another\n"), look(*args))[1])
        self.run_(refuses="(?s)look: client: patch W: .*nothing was taken back by itself")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])

    def test_a_mind_that_isn_t_up_is_left_to_the_pm(self):
        servers = self.machine.servers
        self.machine.servers = lambda: {**servers(), **(
            {"mind": None} if self.release.notes.steps().get("start") == "done" else {})}
        self.run_(refuses="(?s)server: mind didn't start.*nothing was taken back by itself")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])

    def test_back_takes_everything_out_and_says_what_stays(self):
        self.run_()
        self.machine.left_inside, self.machine.instances = [["17"], ["23"]], 4
        said = self.run_("back")
        self.untouched(restarted=True)
        self.assertIn("live's world is as in the dump", said)
        self.assertIn("2 characters were last saved on map 725 (17, 23), which is gone again", said)
        self.assertIn("4 saved instances of map 725 stay in acore_characters", said)
        self.assertIn(f"  stays: the client's patches S, W, Y\n  stays: {STAYS}\n", said)
        self.assertIn(f"{SET}-keep keeps its name", said)
        self.assertNotIn("ac-release.sh", said)
        self.assertIn("nothing to take back", self.run_("back"))

    def test_a_table_that_is_another_one_after_the_way_back_is_told_and_stops_nothing(self):
        """Somebody has played, and the server writes too."""
        self.run_()
        self.more = [("game_event", [3])]
        said = self.run_("back")
        self.assertIn("not as in the dump from before: game_event (new)", said)
        self.assertNotIn("changes that table", said)
        self.untouched(restarted=True)

    def test_one_that_this_release_changes_is_named_as_such(self):
        self.run_()
        self.more, dump, row = [("game_event", [3])], self.machine.dump, "INSERT INTO `map_dbc` VALUES ('{}');"

        def changed(database, path):
            dump(database, path)
            self.assertIn(row.format(0), text := path.read_text(encoding="utf-8"))
            path.write_text(text.replace(row.format(0), row.format(7)), encoding="utf-8")

        self.machine.dump = changed
        self.assertIn("not as in the dump from before: game_event (new), map_dbc (changed, and this release changes "
                      "that table)\n", self.run_("back"))

    def test_nobody_is_said_to_go_to_their_inn_from_a_map_that_stays(self):
        self.run_()
        self.machine.left_inside = [["17"]]
        ran = self.release.installers

        def leaves_the_files(argv, **how):
            there = {path: path.read_bytes() for path in self.data.rglob("*725*")}
            said = ran(argv, **how)
            for path, data in there.items():
                path.write_bytes(data)
            return said

        self.release.installers = leaves_the_files
        said = self.run_("back")
        self.assertIn("map files that stay, and nothing uses them: maps/7250101.map", said)
        self.assertIn("1 characters were last saved on map 725 (17), whose map files stay: they come back into it, "
                      "without what this release had put there", said)
        self.assertNotIn("their inn", said)
        self.assertNotIn("saved instances", said)

    def test_it_waits_until_the_machine_is_free(self):
        self.run_()
        self.shut, self.looks[:] = ["the owner is in the game"], []
        self.run_("back", refuses="^gate: the owner is in the game$")
        self.assertEqual(self.looks, [dict(mind_down=False)])
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        self.assertTrue(all(self.machine.servers().values()))

    def test_with_the_servers_down_it_asks_who_else_works_on_them(self):
        """Nobody plays then, and whoever wrote to the guild a minute ago wants the servers back."""
        self.run_()
        self.machine.script("ac-server.sh", "stop")
        self.shut, self.looks[:] = ["locks: a native build (.superpowers/live-build.lock)"], []
        self.run_("back", refuses="^gate: locks: a native build")
        self.assertEqual(self.looks, [dict(mind_down=True, only=("client", "machine", "locks"))])
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        self.shut = []
        self.run_("back")
        self.untouched(restarted=True)

    def test_another_dungeon_s_settings_take_nothing_out(self):
        """The two files differ in three letters, and each part is asked by what the settings say."""
        self.run_()
        rows = self.machine.rows
        other = [dict(part, of="another") for part in rows["parts"]]
        for change in (dict(map_id=960), dict(parts=rows["parts"][:3]), dict(parts=rows["parts"][::-1]),
                       dict(parts=other)):
            with self.subTest(change=change):
                self.machine.rows = {**rows, **change}
                self.release = self.a_release(self.out)
                for command in ("back", "after"):
                    self.run_(command, refuses="the settings file names another (?:map|dungeon's parts) than the notes")
                self.assertEqual(self.done().count("server stop"), 1)
                self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        self.machine.rows = rows
        self.release = self.a_release(self.out)
        self.run_("back")
        self.untouched(restarted=True)

    def test_it_waits_for_a_script_that_an_earlier_run_left(self):
        self.run_()
        self.release.notes.keep("script", ["ac-server.sh stop", 4711, self.machine.now()])
        self.machine.scripts = {4711: self.machine.now()}
        self.run_("back", refuses=r"ac-server.sh stop \(pid 4711\), which an earlier run began, still runs: ")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        self.machine.scripts = {}
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_way_back_that_was_cut_goes_on_with_the_same_command(self):
        self.run_()
        self.change(online=True)
        self.run_("back", refuses="(?s)taking rows back: .*the owner is online")
        self.assertFalse(all(self.machine.servers().values()))
        self.change(online=False)
        self.machine.script("ac-server.sh", "start")  # as that refusal says, and then somebody forgets to stop them
        self.run_("back")
        self.assertEqual(self.done(), ["backup pre-sc", *["server stop", "server start"] * 3])
        self.untouched(restarted=True)

    def test_a_start_that_fails_takes_it_back_only_if_no_server_runs(self):
        def script(name, *args, **how):
            code, said = type(self.machine).script(self.machine, name, *args, **how)
            return (1 if (name, args) == ("ac-server.sh", ("start",)) and "since" in self.release.notes._read()["kept"]
                    and self.release.notes.steps()["start"] == "begun" else code), said
        self.machine.script = script
        self.run_(refuses="(?s)start: ac-server.sh start ended with 1.*nothing was taken back by itself")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_start_that_leaves_no_server_takes_it_back_by_itself(self):
        def script(name, *args, **how):
            if (name, args) == ("ac-server.sh", ("start",)) and self.release.notes.steps().get("start") == "begun":
                return 1, "no database"
            return type(self.machine).script(self.machine, name, *args, **how)
        self.machine.script = script
        self.run_(refuses="(?s)start: ac-server.sh start ended with 1.*everything before it was taken back")
        self.untouched(restarted=True)

    def test_an_old_map_file_that_is_another_one_after_the_way_back_keeps_the_servers_down(self):
        self.write(self.data / "vmaps/725.vmtree", "tree\n")
        self.run_()
        (self.data / "vmaps/725.vmtree").unlink()
        self.run_("back", refuses="taking rows back: vmaps/725.vmtree isn't there as it was before: .*played.*"
                                  "725.vmtree is that file. Copy it there, then the same command")
        self.assertFalse(all(self.machine.servers().values()))
        self.write(self.data / "vmaps/725.vmtree", (self.played / "vmaps/725.vmtree").read_text(encoding="utf-8"))
        self.run_("back")
        self.assertTrue(all(self.machine.servers().values()))

    def test_a_map_file_that_changed_after_a_server_had_run_is_somebody_s(self):
        self.run_()
        (path := self.data / "maps/7250101.map").write_bytes(b"\0" * 7)
        self.run_("back", refuses="7250101.map was changed since and would stay: .*delete it, then the same command")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        path.unlink()
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_config_that_was_edited_since_is_named_before_the_stop(self):
        """Nothing overwrites it, and the same command goes on once it is one of the two again."""
        self.run_()
        self.put(self.bots, "newer\n")
        self.run_("back", refuses=r"playerbots.conf was edited since: .*0\.new or 0\.old in .*config")
        self.assertEqual(self.done().count("server stop"), 1)
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        self.bots.write_bytes((self.out / "config/0.new").read_bytes())
        self.run_("back")
        self.untouched(restarted=True)


class PowerCut(BaseException):
    """Nothing catches it, since nothing goes on after one."""


class CutTest(RowsCase):
    """The power goes while the parts go in. No server has run on them then, and what an installer wrote last may be
    lost or torn, since none of them flushes it."""
    def cut(self, **then):
        """Right after the last part's rows. `then`: what its record says once the power is back."""
        ran = self.release.installers

        def cuts(argv, **how):
            said = ran(argv, **how)
            if argv[-2:] == [CREATURES, "--go"]:
                raise PowerCut
            return said
        self.release.installers = cuts
        with self.assertRaises(PowerCut):
            self.run_()
        self.release = self.a_release(self.out)
        self.change(**then)
        self.assertFalse(any(self.machine.servers().values()))

    def there(self, command):
        self.assertIn(command, self.rows.COMMANDS, "there is no such command")

    def test_rows_that_no_record_names_keep_the_servers_down_until_their_tables_are_back(self):
        """No installer takes them out any more, so the old servers would start on them."""
        self.cut(rows=noted(MAP))
        self.run_("back", refuses="taking rows back: creature: not as before the first part, and no server has run "
                                  "since then.*ac-release-rows.py'? tables --go --settings .* --out .*release-sc")
        self.assertEqual((self.now_in()["in"], any(self.machine.servers().values())), ([CREATURES], False))
        self.there("tables")
        said = self.run_("tables")
        self.assertRegex(said, "creature, map_dbc, spell_dbc: as before the first part.*ac-release-rows.py'? back --go")
        self.assertEqual((self.now_in()["in"], any(self.machine.servers().values())), ([], False))
        self.run_("back")
        self.untouched(restarted=True)

    def test_the_tables_wait_for_a_mysql_and_for_the_servers(self):
        self.cut(rows=noted(MAP))
        self.run_("back", refuses="creature: not as before the first part")
        self.patch(self.machine, "mysql_runs", lambda: True)
        self.run_("tables", refuses="a mysql.exe still runs that may be writing into them")
        self.assertEqual(self.now_in()["in"], [CREATURES])
        self.patch(self.machine, "mysql_runs", lambda: False)
        self.machine.script("ac-server.sh", "start")  # somebody started them on these rows
        self.run_("tables")
        self.assertEqual((self.now_in()["in"], any(self.machine.servers().values())), ([], False))

    def test_tables_that_aren_t_as_before_even_then_are_no_way_back(self):
        self.cut(rows=noted(MAP))
        self.run_("back", refuses="creature: not as before the first part")
        self.patch(self.machine, "load", lambda *_: None)
        self.run_("tables", refuses="creature: still not as before the first part")

    def test_a_record_that_is_gone_is_shown_by_the_tables(self):
        """It says that nothing is in, and an installer begins a new one."""
        self.cut()
        self.write(self.installers / "state.json", "{}")
        self.release._keep_records()
        (self.installers / "state.json").unlink()
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_config_that_was_edited_after_the_cut_is_named_first(self):
        """Its step only began, so each config may be the old one or the new one."""
        write = self.release.configs
        self.release.configs = lambda: (write(), self.raises())
        with self.assertRaises(PowerCut):
            self.run_()
        self.release = self.a_release(self.out)
        self.put(self.bots, "newer\n")
        self.run_("back", refuses="^modules/playerbots.conf was edited since")

    def test_one_that_was_edited_before_its_step_began_is_no_matter(self):
        """Nothing was written into it, so there is nothing to take back."""
        self.release.stop = self.raises
        with self.assertRaises(PowerCut):
            self.run_()
        self.release = self.a_release(self.out)
        self.put(self.bots, "newer\n")
        self.run_("back")
        self.assertIn(b"newer", self.bytes()["playerbots.conf"])

    @staticmethod
    def raises():
        raise PowerCut

    def test_what_the_old_server_wrote_after_the_dump_is_no_such_difference(self):
        """It runs until the stop. Compared with the dump, its rows would keep the servers down for good."""
        script = self.machine.script

        def writes(name, *args, **how):
            if (name, args) == ("ac-server.sh", ("stop",)):
                self.more = [("creature", ["the server's own"])]
            return script(name, *args, **how)
        self.machine.script = writes
        self.change(fails=CREATURES)
        self.patch(self.rows.proof, "against", lambda *_: [])
        said = self.run_(refuses="(?s)rows: .*a deadlock.*everything before it was taken back")
        self.assertIn("not as in the dump from before: creature (changed", said)
        self.untouched(restarted=True)

    def test_the_tables_come_back_only_where_nothing_else_can_help(self):
        self.there("tables")
        self.run_("tables", refuses="the notes hold no tables before")  # no part has begun
        self.cut()
        self.run_("tables", refuses=f"{MAP}.sql, {CREATURES}.sql: still in by the installers' records, so `back` takes "
                                    "them out")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        self.run_("back")
        self.untouched(restarted=True)

    def test_nor_once_a_server_has_run_on_this_release(self):
        self.there("tables")
        self.run_()
        self.change(rows={}, files={})
        self.run_("tables", refuses="a server has run on this release, so these tables may hold what it wrote")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])

    def test_tables_that_were_kept_badly_are_not_put_back(self):
        self.there("tables")
        for text in ("-- nothing\n", None):
            with self.subTest(text=text):
                self.setUp()
                self.cut(rows=noted(MAP))
                self.run_("back", refuses="creature: not as before the first part")
                kept = self.out / "tables-before.sql"
                kept.unlink() if text is None else kept.write_text(text, encoding="utf-8")
                self.run_("tables", refuses=f"tables-before.sql isn't what it was, and nothing was changed: .*{SET}"
                                            ".*acore_world.sql has these tables as well, from before the stop")
                self.assertEqual(self.now_in()["in"], [CREATURES])
                self.doCleanups()

    def test_a_record_that_the_cut_tore_is_named_with_its_newest_copy(self):
        self.cut()
        (its := self.installers / "world.json").write_bytes(b"\0" * 40)
        self.run_("back", refuses="world.json can't be read whole, and .*world.json is its copy from after the last "
                                  "part that went in or out: put that one in its place, then the same command")
        copy = Path(re.search("whole, and (.*) is its copy", self.why)[1])
        its.write_bytes(copy.read_bytes())
        self.assertEqual(self.now_in()["in"], [MAP])  # here the record is the world, too, and the copy is from then
        self.run_("back")
        self.untouched(restarted=True)

    def test_one_that_was_torn_by_the_first_part_has_its_copy_from_before(self):
        ran = self.release.installers

        def cuts(argv, **how):
            said = ran(argv, **how)
            if "--go" in argv:
                raise PowerCut
            return said
        self.release.installers = cuts
        with self.assertRaises(PowerCut):
            self.run_()
        self.release, before = self.a_release(self.out), (self.out / "records" / AT / "world.json").read_bytes()
        (self.installers / "world.json").write_bytes(b"\0" * 40)
        self.run_("back", refuses="world.json can't be read whole, and .*records-now.*world.json is its copy")
        self.assertEqual((self.out / "records-now" / AT / "world.json").read_bytes(), before)

    def test_the_records_are_copied_after_each_part_in_either_way(self):
        """One that an installer makes only now as well."""
        ran, seen, copies = self.release.installers, [], self.out / "records-now" / AT

        def notes(argv, **how):
            said = ran(argv, **how)
            if "--go" in argv:
                seen.append([json.loads((copies / "world.json").read_text(encoding="utf-8"))[name]
                             for name in ("scale", "exit", "in")] if copies.is_dir() else None)
                self.write(self.installers / "state.json", json.dumps(len(seen)))
            return said
        self.release.installers = notes
        self.run_()
        self.assertEqual(seen, [[None, False, []], ["0.22", False, []], ["0.22", True, []], ["0.22", True, [MAP]]])
        self.assertEqual((copies / "state.json").read_text(encoding="utf-8"), "4")
        seen.clear()
        self.run_("back")
        self.assertEqual(seen, [["0.22", True, [MAP, CREATURES]], ["0.22", True, [MAP]], ["0.22", True, []],
                                ["0.22", False, []]])
        self.assertEqual(json.loads((copies / "world.json").read_text(encoding="utf-8"))["scale"], None)
        before = self.out / "records" / AT
        self.assertEqual(json.loads((before / "world.json").read_text(encoding="utf-8"))["in"], [])
        self.assertFalse((before / "state.json").exists())

    def test_what_the_way_back_rests_on_is_on_the_disk_before_a_part_goes_in(self):
        self.assertTrue(hasattr(self.rows, "flushed"), "nothing flushes it")
        flushed, written = self.rows.flushed, []
        self.patch(self.rows, "flushed", lambda path: (written.append(Path(path).name), flushed(path))[1])
        ran = self.release.installers
        self.release.installers = lambda argv, **how: (written.append("a part") if "--go" in argv else None,
                                                       ran(argv, **how))[1]
        self.run_()
        self.assertLess(written.index("tables-before.sql"), first := written.index("a part"))
        self.assertIn("world.json.tmp", written[:first])
        self.assertIn("world.json.tmp", written[first:])

    def test_a_map_file_that_the_cut_tore_goes_by_itself(self):
        self.cut()
        (self.data / "maps/7250101.map").write_bytes(b"\0" * 7)
        self.assertRegex(self.run_("back"), "7250101.map goes: it isn't what was put there, and no server has read it")
        self.untouched(restarted=True)

    def test_one_that_was_there_before_never_does(self):
        self.cut()
        notes = self.release.notes
        notes.keep("maps before", {**notes.kept("maps before"), "maps/7250101.map": "a" * 64})
        (path := self.data / "maps/7250101.map").write_bytes(b"\0" * 7)
        self.run_("back", refuses="7250101.map was changed since and would stay")
        self.assertTrue(path.is_file())
        path.unlink()
        self.run_("back", refuses="(?m)7250101.map isn't there as it was before$")  # no played file is that one


class SharedTest(RowsCase):
    """One of the map's files came with another dungeon. The proof never plays that: on its copy the record names the
    file by its place on live, so there it is nobody's."""
    def begins(self):
        self.write(path := self.data / "vmaps/725.vmtree", "tree\n")
        self.file = str(path)
        self.change(files={self.file: dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), owners=["another"])})

    def owners(self):
        return {path: file["owners"] for path, file in self.now_in()["files"].items()}

    def test_it_is_noted_as_both_s_and_stays_after_the_way_back(self):
        self.run_()
        self.assertEqual(self.owners()[self.file], ["another", MAP])
        self.assertEqual(len(self.owners()), 2)
        self.assertIn("1 files that another dungeon has too", self.run_("back"))
        self.assertEqual(self.owners(), {self.file: ["another"]})
        self.assertEqual(Path(self.file).read_text(encoding="utf-8"), "tree\n")
        self.assertTrue(all(self.machine.servers().values()))

    def test_it_never_goes_by_itself(self):
        self.change(fails=CREATURES)
        self.patch(self.rows.proof, "against", lambda *_: [])
        back = self.release.rows_back
        self.release.rows_back = lambda: (Path(self.file).write_bytes(b"\0" * 5), back())
        self.run_(refuses="vmaps/725.vmtree isn't there as it was before: .*played.*725.vmtree is that file")
        self.assertEqual(Path(self.file).read_bytes(), b"\0" * 5)
        self.assertFalse(any(self.machine.servers().values()))


class LaterTest(RowsCase):
    """Two releases change the same line of a config, so the newest goes out first."""
    def second(self):
        """The notes that another one leaves."""
        other = self.machine.data / "snapshots" / "release-later"
        notes = records.part("steps").Notes(other / "phases.json")
        notes.keep("judged", dict(live=str(self.brc)))
        notes.keep("rows at", self.machine.clock + 5)
        notes.keep("way back", f"python ac-release-rows.py back --go --settings its-own.json --out {other.as_posix()}")
        notes.put("rows", "done")
        return notes

    def test_an_older_one_waits_until_the_newer_one_is_out(self):
        self.run_()
        notes = self.second()
        self.run_("back", refuses="(?s)release-later.*stands.*first take that release back: .*ac-release-rows.py back "
                                  "--go --settings its-own.json .*release-later")
        self.assertEqual(self.now_in()["in"], [MAP, CREATURES])
        notes.put("rows", "begun")  # some of its parts may be in
        self.run_("back", refuses="release-later came later and stands")
        notes.put("rows", "undone")
        self.run_("back")
        self.untouched(restarted=True)

    def test_an_earlier_one_is_no_hindrance(self):
        notes = self.second()
        notes.keep("rows at", self.machine.clock - 5)
        self.run_()
        self.run_("back")
        self.untouched(restarted=True)


class MainTest(RowsCase):
    """As somebody types it."""
    def main(self, command, *more, out=None):
        args = [command, "--settings", str(self.settings), "--out", str(out or self.out), *more]
        if command == "go":
            args += ["--run", str(self.args.run), "--sha", "s", "--approvals", "a", "--build", self.build, "--dungeon",
                     "sc", "--live", str(self.brc), "--proof", str(self.proof)]
        self.patch(self.judged.machines, "read", lambda *_, **how: self.machine if how == dict(parts=True) else None)
        self.patch(self.rows, "Release", lambda *_: self.release)
        with contextlib.redirect_stdout(io.StringIO()) as out_:
            code = self.rows.main(args, self.machine.wait)
        return code, out_.getvalue()

    def test_a_bad_end_says_what_runs_and_how_to_take_it_back(self):
        self.found = ["rows: something"]
        code, said = self.main("go", "--go")
        self.assertEqual(code, 1)
        self.assertRegex(said, r"(?s)REFUSED: look: rows: something.*  rows: done\n.*runs now: auth \(pid \d+\)")
        self.assertRegex(said, "To take it back: .+ac-release-rows.py'? back --go --settings .+ --out .+release-sc'?\n")
        self.found = []
        self.assertEqual(self.main("after")[0], 0)
        code, said = self.main("back", "--go")
        self.assertEqual((code, "REFUSED" in said, "To take it back" in said), (0, False, False))
        self.untouched(restarted=True)

    def test_it_runs_neither_elsewhere_nor_from_the_live_checkout_nor_twice(self):
        code, said = self.main("after", out=self.root.parent / "elsewhere")
        self.assertEqual((code, "isn't right in the mind's snapshots" in said), (1, True))
        with self.judged.Lock(self.machine):
            code, said = self.main("after")
        self.assertEqual((code, "another run of this script holds the release" in said), (1, True))
        self.patch(self.rows, "SCRIPTS", self.root.resolve() / "scripts")
        code, said = self.main("after")
        self.assertEqual((code, "started in the live checkout" in said), (1, True))

    def test_what_changes_live_needs_its_word(self):
        for command in ("go", "back", "tables"):
            with (self.subTest(command=command), contextlib.redirect_stderr(io.StringIO()) as why,
                  self.assertRaises(SystemExit)):
                self.main(command)
            self.assertRegex(why.getvalue(), "the following arguments are required: --go")


class ProveTest(RowsCase):
    def main(self, *more, out=None):
        args = ["prove", "--settings", str(self.settings), "--out", str(out or self.machine.data / "snapshots/new"),
                "--dump", str(self.a_dump()), *more]
        self.patch(self.judged.machines, "read", lambda *_, **how: self.machine)
        self.proved = []
        self.patch(self.rows.proof, "prove", lambda *args: self.proved.append(args))
        with contextlib.redirect_stdout(io.StringIO()) as out_:
            code = self.rows.main(args)
        self.said = out_.getvalue()
        return code

    def test_it_runs_only_while_nothing_else_needs_the_machine(self):
        for name, path in (("Wow.exe", None), ("worldserver.exe", self.machine.worldserver), ("cl.exe", None),
                           ("other.exe", f"{self.client}/other.exe"), ("MSBuild.exe", None)):
            with self.subTest(name=name):
                self.machine.runs = [("explorer.exe", None), (name, path)]
                self.assertEqual(self.main("--go"), 1)
                self.assertIn(f"REFUSED: {name.lower()} runs", self.said)
                self.assertEqual(self.proved, [])
        self.machine.runs = [("explorer.exe", None)]
        self.assertEqual(self.main("--go"), 0)
        self.assertEqual(self.proved, [(self.machine, self.root.parent / "dump", self.machine.data / "snapshots/new")])

    def test_it_needs_room_and_no_release_or_gpu_run_beside_it(self):
        for name, what in self.judged.gate.LOCKS.items():
            with self.subTest(name=name):
                self.write(self.root / name, "{}")
                self.assertEqual(self.main("--go"), 1)
                self.assertIn(f"REFUSED: {what} ({name})", self.said)
                self.assertEqual(self.proved, [])
                (self.root / name).unlink()
        self.patch(self.judged.shutil, "disk_usage", lambda _: types.SimpleNamespace(free=9.4 * 2 ** 30))
        self.assertEqual(self.main("--go"), 1)
        self.assertIn("REFUSED: 9 GB are free, not 10", self.said)
        self.assertEqual(self.proved, [])

    def test_its_help_names_what_has_to_be_there_before(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()) as out:
            self.rows.main(["prove", "--help"])
        said = " ".join(out.getvalue().split())
        for words in ("the client's patches have to be in place", "made after the owner's logout", "ends in -keep"):
            self.assertIn(words, said)

    def test_its_folder_is_right_in_the_mind_s_snapshots(self):
        self.assertEqual(self.main("--go", out=self.root.parent / "elsewhere"), 1)
        self.assertIn("isn't right in the mind's snapshots", self.said)

    def test_it_needs_its_word(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.main()


if __name__ == "__main__":
    unittest.main()
