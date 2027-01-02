"""release_checks/proof.py: the way back is proven on a copy of live's world, never on live. Here the copy's MySQL and
the installers are made up, and the made-up world is what the installers keep beside themselves."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import types
import unittest

import release_parts
from release_parts import CREATURES, MAP
import release_records as records
from test_release_tables import END, HEAD, TABLE

BIN = Path("build", "bin", "RelWithDebInfo")
NOTED = '''
CONF = r"{live}\\configs\\worldserver.conf"
DATA = Path(r"{live}\\Data")
'''


def dump_of(world: dict, more=()) -> str:
    """What mysqldump would say of this made-up world."""
    rows = dict(creature=world["in"], spell_dbc=[world["scale"] or "0"], map_dbc=[int(world["exit"])], item=[5],
                **dict(more))
    return HEAD.format(host="h") + "".join(TABLE.format(name=name, counter="", column="", rows="".join(
        f"INSERT INTO `{name}` VALUES ('{row}');\n" for row in of)) for name, of in rows.items()) + END.format(
        at="2027-01-01 20:00:00", routines="")


class MadeUpServer:
    """The copy's MySQL: its one database is the world of the copied installers."""
    made: list["MadeUpServer"] = []
    loads, stays = None, None  # a table that the copy has otherwise from the start, and one that the way back changes
    at = Path("patches", "install")  # where the installers are

    def __init__(self, folder: Path, **_):
        self.folder, self.did, self.dumps = folder, [], 0
        self.world = folder.parent / "tree" / self.at / "world.json"
        type(self).made.append(self)

    def start(self):
        self.folder.mkdir(parents=True)
        (self.folder / "ibdata1").write_text("rows", encoding="utf-8")
        self.did.append("start")

    def line(self, database):
        return f"127.0.0.1;3399;proof;its-own;{database}"

    def load(self, database, dump):
        self.did.append(f"load {database} from {dump.name}")

    def dump(self, database, path):
        self.dumps += 1
        more = [(name, [7]) for name in (self.loads, self.stays if self.dumps == 3 else None) if name]
        path.write_text(dump_of(json.loads(self.world.read_text(encoding="utf-8")), more), encoding="utf-8")

    def stop(self):
        self.did.append("stop")


class ProofCase(unittest.TestCase):
    FILES = 3

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-proof-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "live"
        self.installers = self.root / "patches" / "install"
        self.installers.mkdir(parents=True)
        self.proof, self.refused = records.part("proof"), records.part("approvals").Refused
        self.world = release_parts.install(self.installers, self.FILES)
        for script in self.installers.glob("*.py"):
            script.write_text(script.read_text(encoding="utf-8") + NOTED.format(live=self.root / BIN), encoding="utf-8")
        self.put("patches/install/backup-1.sql", "an old backup\n")
        self.put("patches/patch-W.MPQ", "a client's archive\n")
        self.put("patches/map/server-data/maps/7250101.map", "ground\n")
        self.put("patches/map/server-data/vmaps/Rock.m2.vmo", "a rock\n")
        self.put("tools/dungeons.json", "{}")
        self.put(BIN / "Data/dbc/Map.dbc", "maps\n")
        self.put(BIN / "Data/vmaps/Rock.m2.vmo", "a rock\n")
        self.put(BIN / "Data/maps/0000101.map", "live's ground\n")
        self.put(BIN / "configs/worldserver.conf",
                 'WorldDatabaseInfo = "127.0.0.1;3306;acore;LIVE_SECRET;acore_world"\n')
        named = release_parts.named(self.installers)
        named[2]["data"] = str(self.root / "patches/map/server-data")
        self.machine = types.SimpleNamespace(
            root=self.root, binaries=self.root / BIN, mysql="X:/mysql/bin/mysql.exe", sql=lambda *_: [["STRICT"]],
            rows=dict(map_id=725, parts=named, played="", beside=["tools/dungeons.json"]))
        self.dump, self.out = self.root / "db_backup/after_20270101_200000", self.root.parent / "snapshots/release-sc"
        for name in ("acore_world", "acore_characters"):
            self.put(self.dump / f"{name}.sql", dump_of(self.world))
        self.out.mkdir(parents=True)
        MadeUpServer.made, MadeUpServer.loads, MadeUpServer.stays = [], None, None
        self.before = self.files()

    def put(self, name, text):
        (path := self.root / name).parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def files(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in self.root.rglob("*")
                if path.is_file()}

    def prove(self, refuses=None):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                self.proof.prove(self.machine, self.dump, self.out, server=MadeUpServer, run=release_parts.run)
                self.assertIsNone(refuses, "it went on")
            except self.refused as error:
                self.assertRegex("\n".join(error.reasons), refuses or "^$")
        self.said = out.getvalue()
        self.assertNotIn("LIVE_SECRET", self.said)
        self.assertEqual(self.files(), self.before, "live isn't as it was")
        return self.out / "proof.json"

    def noted(self):
        return json.loads((self.out / "proof.json").read_text(encoding="utf-8"))


class ProveTest(ProofCase):
    def test_all_goes_in_and_out_again_on_the_copy_alone(self):
        self.assertTrue(self.prove().is_file())
        noted = self.noted()
        self.assertEqual(noted["files"], {f"{name}.sql": hashlib.sha256(text.encode()).hexdigest()
                                          for name, text in release_parts.SQL.items()})
        self.assertEqual(noted["known"], {"spells.sql": [], "exit.sql": [], f"{MAP}.sql": [],
                                          f"{CREATURES}.sql": [f"needs {MAP} installed first"]})
        self.assertEqual(set(noted["touched"]), {"creature", "spell_dbc", "map_dbc"})
        self.assertEqual(noted["dump"], dict(folder=str(self.dump), sha256=hashlib.sha256(
            (self.dump / "acore_world.sql").read_bytes()).hexdigest()))
        [server] = MadeUpServer.made
        self.assertEqual(server.did, ["start", "load acore_world from acore_world.sql",
                                      "load acore_characters from acore_characters.sql", "stop"])
        self.assertIn("3 tables changed and are as before again", self.said)
        self.assertFalse((self.out / "proof/mysql").exists())  # it is as big as the dumps

    def test_the_copied_installers_know_nothing_of_live_s_world(self):
        self.prove()
        tree = self.out / "proof" / "tree"
        for script in ("package", "scale", "exit"):
            text = (tree / f"patches/install/{script}.py").read_text(encoding="utf-8")
            self.assertNotIn(str(self.root / "build"), text)
            self.assertIn(f'DATA = Path(r"{tree / BIN}', text)
        conf = (tree / BIN / "configs/worldserver.conf").read_text(encoding="utf-8")
        self.assertIn('WorldDatabaseInfo = "127.0.0.1;3399;proof;its-own;acore_world"', conf)
        self.assertIn('CharacterDatabaseInfo = "127.0.0.1;3399;proof;its-own;acore_characters"', conf)
        self.assertIn(f'DataDir = "{(tree / BIN / "Data").as_posix()}"', conf)
        there = {path.relative_to(tree).as_posix() for path in tree.rglob("*") if path.is_file()}
        self.assertLessEqual({"tools/dungeons.json", "patches/map/server-data/maps/7250101.map",
                              (BIN / "Data/dbc/Map.dbc").as_posix(), (BIN / "Data/vmaps/Rock.m2.vmo").as_posix()},
                             there)
        self.assertFalse({"patches/install/backup-1.sql", "patches/patch-W.MPQ",
                          (BIN / "Data/maps/0000101.map").as_posix()} & there)

    def test_an_installer_that_names_live_s_folder_otherwise_refuses(self):
        for written in (lambda: (self.root / "BUILD/bin").as_posix(),
                        lambda: str(self.root / "build").replace("\\", "\\\\")):
            self.setUp()
            with self.subTest(written=written()):
                self.put("patches/install/more.py", f"CONF = '{written()}/x'\n")
                self.before = self.files()
                self.assertFalse(self.prove("more.py still names live's build folder").exists())
                self.assertEqual([server.did for server in MadeUpServer.made], [[]])  # it was never started

    def test_a_table_that_isn_t_as_before_is_no_proof(self):
        MadeUpServer.stays = "pool_template"
        self.assertFalse(self.prove("the way back leaves another world: pool_template: new").exists())
        self.assertEqual(MadeUpServer.made[0].did[-1], "stop")

    def test_a_copy_that_isn_t_the_dump_proves_nothing(self):
        MadeUpServer.loads = "pool_template"
        self.assertFalse(self.prove("the copy isn't the dump: pool_template: new").exists())
        self.assertEqual(MadeUpServer.made[0].did[-1], "stop")

    def change(self, **more):
        (file := self.installers / "world.json").write_text(json.dumps({**self.world, **more}), encoding="utf-8")
        self.before = {**self.files(), **{file.relative_to(self.root).as_posix(): file.read_bytes()}}

    def test_a_part_that_doesn_t_go_in_or_come_out_is_no_proof(self):
        for change, why in ((dict(fails=CREATURES), "a deadlock"), (dict(stuck=True), "still in"),
                            (dict(lazy=True), "left to do")):
            with self.subTest(change=change):
                self.setUp()
                self.change(**change)
                self.assertFalse(self.prove(why).exists())
                self.assertEqual(MadeUpServer.made[0].did[-1], "stop")

    def test_a_map_file_that_stays_behind_is_no_proof(self):
        script = self.installers / "package.py"
        text = script.read_text(encoding="utf-8").replace(
            'world["copied"][slug] = staged\n', 'world["copied"][slug] = staged\n'
            '(Path(__file__).parents[2] / "build/bin/RelWithDebInfo/Data/maps").mkdir(exist_ok=True)\n'
            '(Path(__file__).parents[2] / "build/bin/RelWithDebInfo/Data/maps/left.map").write_text("x")\n')
        self.assertIn("left.map", text)
        script.write_text(text, encoding="utf-8")
        self.before = self.files()
        self.assertFalse(self.prove("the way back leaves other map files: maps/left.map").exists())

    def test_a_record_that_isn_t_as_before_is_no_proof(self):
        """The next release reads it, and no dump shows it."""
        script = self.installers / "package.py"
        text = script.read_text(encoding="utf-8").replace(
            'world["in"].remove(slug)\n', 'world["in"].remove(slug)\n            world["left"] = slug\n')
        self.assertIn('world["left"]', text)
        script.write_text(text, encoding="utf-8")
        self.before = self.files()
        self.assertFalse(self.prove("the way back leaves another record: patches/install/world.json$").exists())

    def test_a_dump_that_isn_t_whole_or_a_proof_that_is_there_refuses(self):
        self.put(self.dump / "acore_characters.sql", "INSERT")
        self.before = self.files()
        self.prove("acore_characters.sql is no whole dump")
        self.assertEqual(MadeUpServer.made, [])
        self.put(self.dump / "acore_characters.sql", dump_of(self.world))
        self.before = self.files()
        self.prove()
        self.prove("proof.json is there already")

    def test_after_a_broken_off_try_it_begins_anew(self):
        (self.out / "proof/mysql").mkdir(parents=True)
        (self.out / "proof/mysql/old").write_text("x", encoding="utf-8")
        self.prove()


class FitsTest(ProofCase):
    """What `go` asks of a proof before it believes it."""
    def setUp(self):
        super().setUp()
        self.prove()

    def against(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return "\n".join(self.proof.against(self.machine, self.out, self.played))

    @property
    def played(self):
        return {f"{name}.sql": hashlib.sha256(text.encode()).hexdigest() for name, text in release_parts.SQL.items()}

    def test_the_same_files_installers_and_dump_fit(self):
        self.assertEqual(self.against(), "")

    def test_what_changed_since_is_named(self):
        for name, text, why in (("patches/install/scale.py", "print()\n", "patches/install/scale.py changed"),
                                ("patches/install/new.py", "print()\n", "patches/install/new.py is new"),
                                ("patches/map/server-data/maps/7250101.map", "other\n", "7250101.map changed"),
                                ("tools/dungeons.json", "[]", "tools/dungeons.json changed"),
                                ("db_backup/after_20270101_200000/acore_world.sql", "other", "isn't the dump")):
            with self.subTest(name=name):
                self.setUp()
                self.put(name, text)
                self.assertRegex(self.against(), why)
        self.setUp()
        (self.installers / "scale.py").unlink()
        self.assertRegex(self.against(), "patches/install/scale.py is gone")

    def test_the_installers_records_may_have_grown_but_not_changed(self):
        """The client's patches go in by hand, and that is noted in the same record."""
        world = json.loads((file := self.installers / "world.json").read_text(encoding="utf-8"))
        file.write_text(json.dumps({**world, "history": ["more"], "history": [1], "client": {"sha256": "W"}}),
                        encoding="utf-8")
        self.assertEqual(self.against(), "")
        file.write_text(json.dumps({**world, "in": ["another"]}), encoding="utf-8")
        self.assertRegex(self.against(), "world.json: the installer's record isn't the one of the proof")

    def test_another_report_than_the_proven_files_refuses(self):
        played = self.played
        self.played_ = {**played, "exit.sql": "0" * 64}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertRegex("\n".join(self.proof.against(self.machine, self.out, self.played_)),
                             "exit.sql was proven as another file")

    def test_without_a_proof_it_says_so(self):
        (self.out / "proof.json").unlink()
        self.assertRegex(self.against(), "there is no proof of the way back")

    def test_live_s_own_tables_have_to_be_those_of_the_proof(self):
        """Only the tables that this release changes: bots and events write others all day."""
        now = self.root / "now.sql"
        now.write_text(dump_of(self.world, [("game_event", [3])]), encoding="utf-8")
        self.assertEqual(self.proof.same_world(self.out, now), [])
        now.write_text(dump_of({**self.world, "in": ["another"]}), encoding="utf-8")
        self.assertEqual(self.proof.same_world(self.out, now), ["creature isn't as it was at the proof"])


class MysqlTest(unittest.TestCase):
    """The copy's own MySQL. Its programs are made up here: nothing is started."""
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-proof-mysql-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve() / "proof" / "mysql"
        self.proof, self.refused = records.part("proof"), records.part("approvals").Refused
        self.ran, self.told, self.ends = [], [], [0]
        self.where = None
        self.server = self.proof.Mysql(self.folder, programs=Path("X:/mysql/bin"), mode="STRICT_TRANS_TABLES",
                                       run=self.run_, popen=self.popen, wait=lambda _: None)

    def run_(self, argv, **kw):
        argv = [str(arg) for arg in argv]
        self.ran.append(argv)
        if (stdin := kw.get("stdin")) not in (None, subprocess.DEVNULL):
            self.told.append(Path(stdin.name).name)
        out = ""
        if "@@port" in argv[-1]:
            out = self.where or f"{self.server.port}\t{self.folder / 'data'}{os.sep}\n"
        return subprocess.CompletedProcess(argv, 0, out, "")

    def popen(self, argv, **kw):
        self.ran.append([str(arg) for arg in argv])
        self.how = kw
        return types.SimpleNamespace(pid=1, poll=lambda: None, wait=lambda timeout=None: 0, kill=lambda: None)

    def start(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.server.start()
        return out.getvalue()

    def test_it_runs_beside_live_s_on_this_machine_alone(self):
        self.start()
        made, runs, *asked = self.ran
        self.assertIn("--initialize-insecure", made)
        for word in ("--no-defaults", f"--datadir={self.folder / 'data'}", "--bind-address=127.0.0.1",
                     f"--port={self.server.port}", "--mysqlx=0", "--skip-log-bin", "--sql-mode=STRICT_TRANS_TABLES"):
            self.assertIn(word, runs)
        self.assertEqual(made[1], "--no-defaults")  # MySQL takes it only as the first word
        self.assertEqual(runs[1], "--no-defaults")
        self.assertNotEqual(self.server.port, 3306)
        self.assertTrue(all(argv[1].startswith("--defaults-extra-file=") for argv in asked), asked)

    def test_what_it_writes_for_a_while_stays_in_its_own_folder(self):
        """The system's folder for such files is on a smaller drive."""
        self.start()
        its = f"--tmpdir={self.folder / 'tmp'}"
        self.assertEqual([its in argv for argv in self.ran if "mysqld" in argv[0]], [True, True])
        self.assertTrue((self.folder / "tmp").is_dir())

    def test_its_password_is_its_own_and_in_no_command(self):
        said = self.start()
        password = self.server.line("acore_world").split(";")[3]
        self.assertGreater(len(password), 20)
        self.assertNotIn(password, said)
        self.assertFalse([argv for argv in self.ran if password in " ".join(argv)])
        begins = (self.folder / "begin.sql").read_text(encoding="utf-8")
        self.assertIn(password, begins)
        self.assertRegex(begins, "(?m)^DROP USER 'root'@'localhost';$")

    def test_a_server_that_isn_t_the_copy_gets_no_word_that_writes(self):
        for port, folder in (("3306", "C:\\ProgramData\\MySQL\\Data"), ("3306", None), (None, "C:\\Data"), (None, "")):
            with self.subTest(port=port, folder=folder):
                self.setUp()
                its = self.folder / "data" if folder is None else folder  # None: the copy's own
                self.where = f"{port or self.server.port}\t{its}{os.sep if its else ''}\n"
                with self.assertRaisesRegex(self.refused, "isn't the copy"):
                    self.start()
                self.assertFalse([argv for argv in self.ran[2:] if "@@port" not in argv[-1]])
                with self.assertRaisesRegex(self.refused, "isn't the copy"):
                    self.server.load("acore_world", self.folder / "begin.sql")
                self.where = "nothing"
                with self.assertRaisesRegex(self.refused, "isn't the copy"):
                    self.server.load("acore_world", self.folder / "begin.sql")

    def test_it_asks_once_more_before_each_load(self):
        self.start()
        (dump := self.folder / "w.sql").write_text("x", encoding="utf-8")
        self.server.load("acore_world", dump)
        self.assertEqual(self.told, ["w.sql"])
        self.assertIn("CREATE DATABASE `acore_world`", self.ran[-2][-1])
        self.where = "3306\tC:\\Data\\\n"
        with self.assertRaisesRegex(self.refused, "isn't the copy"):
            self.server.load("acore_characters", dump)
        self.assertEqual(self.told, ["w.sql"])


if __name__ == "__main__":
    unittest.main()
