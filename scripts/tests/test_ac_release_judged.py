"""The whole release of a judged dungeon and its way back, on the made-up installation: the real ac-release.sh with its
helpers, the real import, edits and configs. The servers, the databases, the rows' installer and the judge are made
up; no install, database or server is asked."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

import release_records as records
from test_ac_release import BASH
import test_ac_release_config
from test_ac_release_import import load
from test_release_rows import CREATURES, INSTALLER, MAP

DUMP = '''#!/usr/bin/env bash
printf 'backup %s\\n' "$1" >> "$AC_ROOT/actions.log"
out="$AC_ROOT/db_backup/$1_20261231_070000"
mkdir -p "$out"
for name in acore_auth acore_characters acore_world acore_playerbots; do
    printf 'INSERT;\\n-- Dump completed on 2026-12-31  7:00:00\\n' > "$out/$name.sql"
done
[[ -z ${CUT:-} ]] || printf 'INSERT' > "$out/$CUT.sql"
printf '\\033[1;34m==>\\033[0m done: %s\\n' "$out"
'''


SET = "pre-brc_20261231_070000"  # the folder that it makes
MYSQLDUMP = "#!/usr/bin/env bash\nprintf 'INSERT;\\n-- Dump completed on 2026-12-31  7:00:00\\n'\n"


class MadeUpMachine:
    """Live's two servers and its mind are up or down as the scripts' own log of what they did says."""
    def __init__(self, case):
        self.case, self.root, self.data = case, case.root, case.db.parent
        self.binaries, self.worldserver = case.bin, str(case.bin / "worldserver.exe")
        self.client, self.owner, self.open, self.health = str(case.client), 1, [], []
        self.rows = dict(installer=str(case.installer), map=MAP, creatures=CREATURES, map_id=645)
        self.patches = [dict(name=name, file=str(file := case.client / f"patch-{name}.MPQ"), command=f"put.py {name}",
                             sha256=hashlib.sha256(file.read_bytes()).hexdigest()) for name in "SWY"]
        self.clock, self.pids, self.inside, self.last_login = 1_798_700_000.0, 100, [], "5"
        self.commits, self.dead_after, self.env, self.scripts = [case.later], None, {}, {}
        self.runs_from = self.worldserver  # the file of the world's own process

    def now(self):
        return self.clock

    def wait(self, seconds):
        self.clock += seconds

    def actions(self):
        return self.case.actions().splitlines()

    def servers(self):
        done = [line for line in self.actions() if line in ("server start", "server stop", "mind restart", "mind stop")]
        servers = [line for line in done if not line.startswith("mind")]
        up = not servers or servers[-1] == "server start"
        if up and self.dead_after is not None and "server start" in done and self.clock > self.dead_after:
            return dict(auth=1, world=None, mind=2)
        return {name: number + len(done) if up and (name != "mind" or done[-1:] != ["mind stop"]) else None
                for name, number in dict(auth=100, world=200, mind=300).items()}

    def file_of(self, pid):
        return self.runs_from if pid and pid == self.servers()["world"] else None

    def players(self):
        return 0

    def sql(self, database, query):
        for part, rows in (("instance_template", [["645"], ["533"]]), ("COUNT(*)", self.inside),
                           ("SELECT account", [["7"]]), ("last_login", [[self.last_login]])):
            if part in query:
                return rows
        raise AssertionError(query)

    script, bash = records.part("machine").Machine.script, BASH  # the real one: its log grows as a script speaks

    def _env(self, **more):
        return {**self.case.env, **self.env, **more}

    def began(self, pid):
        """When a script that a killed run started began, by its number."""
        return self.scripts.get(pid)

    def mysql_runs(self):
        return False

    def restart_console(self):
        self.case.write(self.root / "actions.log", self.case.actions() + "the guild console again\n")

    def stop_mind(self):
        self.case.write(self.root / "actions.log", self.case.actions() + "mind stop\n")

    def restart_mind(self):
        self.case.write(self.root / "actions.log", self.case.actions() + "mind restart\n")
        return self.servers()["mind"]

    def green(self):
        return self.commits


class ReleaseCase(test_ac_release_config.ConfigTest):
    """Everything up to the driver is real; what the judge said is written down as it would be."""
    def setUp(self):
        super().setUp()
        self.tool("Playerbots.Old", "Playerbots.Old")
        self.installer = self.root.parent / "install.py"
        self.write(self.installer, INSTALLER)
        self.world = dict(asked=[], sql={MAP: "the map\n", CREATURES: "its creatures\n"}, pending=None, conflicts=0,
                          problems="", kept=[], online=False, fails="", cut="", live=False, lazy=False, mute=False)
        self.world.update({"in": [MAP], "old": [MAP]})
        self.installer.with_name("world.json").write_text(json.dumps(self.world), encoding="utf-8")
        self.client = self.root.parent / "game"
        for name in "SWY":
            self.write(self.client / f"patch-{name}.MPQ", f"the client's {name}\n")
        self.write(self.root / "scripts/ac-backup.sh", DUMP)
        self.write(self.root / ".git/info/exclude", "/db_backup/\n")  # live's .gitignore leaves it out
        self.write(self.bin / "Errors.log", "an old error\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "The backup script")
        self.live = self.git("rev-parse", "HEAD")
        self.write(self.root / "mind/app.py", "the owner's\n")
        self.write(self.root / "mind/new.py", "the owner's own file\n")
        self.edited = self.git("status", "--porcelain")
        core = self.git_at(self.core, "rev-parse", "HEAD")
        self.judged_as = dict(core=core, judge="j" * 40, sql={
            f"{slug}.sql": hashlib.sha256(text.encode()).hexdigest() for slug, text in self.world["sql"].items()})
        self.stand_in()

    def stand_in(self):
        """What is made up in the process of the driver itself."""
        self.judged, self.refused_ = load("ac-release-judged"), records.part("approvals").Refused
        self.machine = MadeUpMachine(self)
        self.out = self.machine.data / "snapshots" / "judged-1"
        args = types.SimpleNamespace(run=self.root.parent / "runs/sets", sha="", strand="", approvals="",
                                     build=self.build, dungeon="brc", settings=self.settings)
        self.release = self.judged.Release(self.machine, self.out, args, self.machine.wait)
        self.yes = types.SimpleNamespace(used={}, rests=["sets: passed"], judged_rest=False, strand_off=False,
                                         **self.judged_as)
        self.found, self.shut = [], []
        self.patch(self.judged.native, "check_report", lambda *_: self.yes)
        self.looks = []
        self.patch(self.judged.gate, "look", lambda *_, **how: self.looks.append(how) or self.shut)
        self.patch(self.judged.gate, "twice", lambda *_: None)
        self.patch(self.judged.running, "look", lambda *_: self.found)

    def argv(self, command, out=None):
        """What somebody types for it, but for the word that lets it start."""
        args = [command, "--settings", str(self.settings), "--out", str(out or self.out)]
        if command in ("check", "go"):
            args += ["--run", str(self.root.parent / "runs/sets"), "--sha", "s", "--strand", "x", "--approvals", "a",
                     "--build", self.build, "--dungeon", "brc"]
        return args

    def patch(self, module, name, value):
        patched = mock.patch.object(module, name, value)
        patched.start()
        self.addCleanup(patched.stop)

    def run_(self, command="go", refuses=None):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                self.judged._run(command, self.release)
                self.assertIsNone(refuses, "it went on")
            except self.refused_ as error:
                self.why = "\n".join(error.reasons)
                self.assertRegex(self.why, refuses or "^$")
        self.assertNotIn("SECRET_SENTINEL", out.getvalue())
        self.said = out.getvalue()
        return self.said

    def sets(self):
        return sorted(folder.name for folder in (self.root / "db_backup").iterdir())

    def in_world(self):
        return json.loads(self.installer.with_name("world.json").read_text(encoding="utf-8"))["in"]

    def heads(self):
        return {name: self.git_at(repo, "rev-parse", "HEAD") for name, repo in self.repos.items()}

    def untouched(self, restarted):
        """Everything is as it was before the release, and the servers and the mind run."""
        self.assertEqual(self.git("rev-parse", "HEAD^{tree}"), self.git("rev-parse", f"{self.live}^{{tree}}"))
        self.assertEqual(self.git("status", "--porcelain"), self.edited)
        self.assertEqual((self.root / "mind/app.py").read_text(), "the owner's\n")
        self.assertEqual(self.bytes(), self.before)
        self.assertEqual(self.in_world(), [MAP])
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "old binary")
        for name, repo in self.repos.items():
            self.assertEqual((repo / "payload.txt").read_text(), "one\n", name)
        self.assertTrue(all(self.machine.servers().values()))
        self.assertEqual("server stop" in self.machine.actions(), restarted)


# The config's own tests are not this file's.
for _name in [name for name in dir(ReleaseCase) if name.startswith("test_")]:
    setattr(ReleaseCase, _name, None)


class GoTest(ReleaseCase):
    def test_a_release_goes_from_the_report_to_the_running_server(self):
        said = self.run_()
        done = [line for line in self.machine.actions() if not line.startswith("console")]
        self.assertEqual(done, ["backup pre-brc", "server stop", "server stop", "build jobs=4", "migrate",
                                "server start", "started binary: new binary", "health", "mind restart",
                                "the guild console again"], done)
        for name, repo in self.repos.items():
            self.assertEqual((repo / "payload.txt").read_text(), "two\n", name)
        self.assertEqual(self.in_world(), [MAP, CREATURES])
        self.assertIn(b"Playerbots.New = 1", self.bytes()["playerbots.conf"])
        self.assertEqual(self.git("diff", "--name-only", self.build, "HEAD", "--", "modules/mod-leeroy", "patches"), "")
        self.assertEqual(self.git("status", "--porcelain"), self.edited)
        self.assertEqual((self.root / "mind/app.py").read_text(), "the owner's\n")
        self.assertEqual(set(self.release.notes.steps().values()), {"done"})
        self.assertEqual((self.out / "errors-before.log").read_text(), "an old error\n")
        for words in ("Still to do by hand: the mind's own release", "way back: ", "the client's patches stay"):
            self.assertIn(words, said)
        self.assertEqual(said.count("the client's patches: all three are the noted ones"), 4)

    def test_a_build_that_brings_no_module_patch_is_built_all_the_same(self):
        """The import is on the branch by then, so ac-release.sh finds nothing that is missing."""
        for name, text in self.patches(2).items():
            self.write(self.root / name, text)
        self.git("add", "patches")
        self.git("commit", "-qm", "Live has each second patch")
        for name, repo in self.repos.items():
            self.install(repo, name, 2)
        self.assertRegex(self.run_(), "(?s)Plan: .*although nothing is missing.*ok: dry-run complete.*Plan: .*although "
                                      "nothing is missing.*ok: release complete")
        self.assertIn("started binary: new binary", self.machine.actions())
        self.assertEqual((self.root / "modules/mod-leeroy/src/changed.cpp").read_text(), "new\n")
        self.run_("back")
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "old binary")
        self.assertEqual((self.root / "modules/mod-leeroy/src/changed.cpp").read_text(), "old\n")
        self.assertEqual({(repo / "payload.txt").read_text() for repo in self.repos.values()}, {"two\n"})

    def test_check_changes_nothing(self):
        for name in ("mod-transmog", "mod-ah-bot-plus"):
            self.write(self.core / "modules" / name / "src/other.cpp", "other\n")
        self.assertIn("not part of the tested build: mod-ah-bot-plus, mod-transmog (nothing to compare them with); "
                      "mod-individual-progression, mod-ollama-chat (as the build has them, but its test world has "
                      "neither)\n", self.run_("check"))
        self.untouched(restarted=False)
        self.assertEqual(self.machine.actions(), [])
        self.assertEqual(list(self.release.notes.steps()), ["report", "rehearsal", "gate"])
        self.run_("go", refuses="notes of another run")

    def test_check_looks_at_the_gate_once_and_says_that_it_is_open(self):
        self.patch(self.judged.gate, "twice", mock.Mock(side_effect=self.refused_(["gate: shut"])))
        self.assertIn("the gate is open now, and `go` looks at it again", self.run_("check"))

    def test_check_can_be_asked_while_sets_are_played(self):
        """Their world shuts the gate, and a check starts nothing that it could disturb: it tells, and `go` refuses."""
        self.shut = ["machine: worldserver.exe runs, another world than live's", "client: wow.exe runs"]
        self.assertIn("the gate is shut now, and `go` would refuse: machine: worldserver.exe runs, another world than "
                      "live's; client: wow.exe runs", self.run_("check"))
        self.untouched(restarted=False)


class StrandTest(ReleaseCase):
    """A build that brings Strand's tactics."""
    KEYS = test_ac_release_config.StrandTest.KEYS

    def test_its_tactics_go_live_on_or_off_and_neither_later_look_nor_way_back_minds(self):
        for off, value in ((False, b"1"), (True, b"0")):
            with self.subTest(off=off):
                self.setUp()
                self.yes.strand_off = off
                self.run_()
                self.assertIn(b"\nPlayerbots.SotaTactics = " + value, self.bytes()["playerbots.conf"])
                self.assertIn("Playerbots.SotaTactics", self.release.judged().keys)
                self.run_("after")
                self.run_("back")
                self.untouched(restarted=True)
                self.doCleanups()


class StrandLaterTest(ReleaseCase):
    """A build after that one, whose Strand's test has passed."""
    KEYS = test_ac_release_config.StrandLaterTest.KEYS

    def test_what_the_release_before_left_switched_off_goes_on_and_comes_back_as_it_was(self):
        self.put(self.bots, "Playerbots.Old = 7\r\nPlayerbots.SotaTactics = 0\r\n"
                            f"{test_ac_release_config.ITEMS}1,2,3\r\n")
        self.before = self.bytes()
        self.run_()
        self.assertIn(b"\nPlayerbots.SotaTactics = 1\r\n", self.bytes()["playerbots.conf"])
        self.run_("after")
        self.run_("back")
        self.untouched(restarted=True)


class RehearsalTest(ReleaseCase):
    def refuses(self, words):
        self.run_(refuses=words)
        self.untouched(restarted=False)
        self.assertEqual(self.machine.actions(), [])

    def test_no_whole_ci_run_of_the_build_refuses(self):
        for commits in ([], [self.native], ["f" * 40]):
            with self.subTest(commits=commits):
                self.release.out = self.release.out.with_name(f"judged-{len(commits)}{commits[:1]}"[:12])
                self.release.notes = records.part("steps").Notes(self.release.out / "phases.json")
                self.machine.commits = commits
                self.refuses("rehearsal: no finished green ci run")

    def test_a_gate_that_is_shut_refuses(self):
        self.patch(self.judged.gate, "twice", mock.Mock(side_effect=self.refused_(["gate: the owner is in the game"])))
        self.refuses("gate: the owner is in the game")

    def test_too_little_room_on_the_disk_refuses(self):
        self.patch(self.judged.shutil, "disk_usage", lambda _: types.SimpleNamespace(free=9.4 * 2 ** 30))
        self.refuses("rehearsal: 9 GB are free, not 10")

    def test_a_client_s_patch_that_isn_t_the_noted_one_refuses(self):
        """Before the first step does anything else, and once more behind the gate."""
        for name in "SWY":
            file = self.client / f"patch-{name}.MPQ"
            whole, noted = file.read_bytes(), hashlib.sha256(file.read_bytes()).hexdigest()
            for now, found in ((b"another\n", hashlib.sha256(b"another\n").hexdigest()), (None, "not there")):
                file.unlink() if now is None else file.write_bytes(now)
                for step in (self.release.judge, self.release.gate):
                    with self.subTest(name=name, now=now, step=step.__name__):
                        with self.assertRaises(self.refused_) as raised, contextlib.redirect_stdout(io.StringIO()):
                            step()
                        self.assertEqual(raised.exception.reasons, [
                            f"patch {name}: {file} is {found}, not {noted}; with the game closed: put.py {name}"])
            file.write_bytes(whole)
        self.write(self.client / "patch-S.MPQ", "another\n")
        self.patch(self.judged.native, "check_report", mock.Mock(side_effect=AssertionError("it read on")))
        self.refuses("report: patch S: ")

    def test_a_module_s_patch_that_brings_sql_refuses(self):
        (kept := self.out).mkdir(parents=True)
        plan = [dict(name="mod-playerbots", patches=[dict(name="0002", data="KysrIGIvZGF0YS9zcWwvYS5zcWwK")])]
        self.write(kept / "modules.json", json.dumps(dict(modules=plan)))
        with self.assertRaisesRegex(self.refused_, "mod-playerbots: 0002 brings SQL"):
            self.release._new_sql(dict(live=self.live, build=self.build))

    def test_the_new_item_files_are_noted_as_the_updater_hashes_them(self):
        (self.out).mkdir(parents=True)
        self.write(self.out / "modules.json", json.dumps(dict(modules=[])))
        name = "modules/mod-leeroy/data/sql/db-world/items_a.sql"
        build = self.publish({name: "INSERT 1;\r\n"}, parent=self.build)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.release._new_sql(dict(live=self.live, build=build)),
                             {"items_a.sql": hashlib.sha1(b"INSERT 1;\n").hexdigest().upper()})
            self.assertEqual(self.release._new_sql(dict(live=build, build=build)), {})
            with self.assertRaisesRegex(self.refused_, "the build has no .*items_a.sql"):
                self.release._new_sql(dict(live=build, build=self.build))


class DryRunTest(ReleaseCase):
    def test_the_dry_run_names_the_patches_of_the_rehearsal(self):
        self.patch(self.judged.imported, "_rehearsed", lambda _: dict(merge="m", patches=dict(a=[1, 2], b=[3])))
        whole = "Plan: x; apply 3 missing module patch(es); build\nok: dry-run complete; no release changes"
        for code, said, goes in ((0, whole, True), (1, whole, False), (0, whole.replace("3", "2"), False),
                                 (0, whole.replace("ok: dry-run complete", "ok: all commits already applied"), False),
                                 (0, "", False)):
            with self.subTest(code=code, said=said):
                self.machine.script = lambda name, *args, **_: (code, said)
                if goes:
                    self.release.dry_run()
                else:
                    self.assertRaises(self.refused_, self.release.dry_run)

    def test_only_a_build_without_a_missing_patch_is_asked_for_by_its_word(self):
        """Live's own ac-release.sh may be one that doesn't know it yet."""
        self.release.notes.keep("since", 0)
        for patches, more in ((dict(a=[1], b=[]), []), (dict(a=[], b=[]), ["--build"])):
            with self.subTest(patches=patches):
                self.patch(self.judged.imported, "_rehearsed", lambda _: dict(merge="m", patches=patches))
                asked = []
                self.machine.script = lambda *args, **_: asked.append(args) or (
                    0, f"Plan: apply {len(patches['a'])} missing module patch(es);\nok: dry-run complete\n"
                       "ok: release complete")
                with contextlib.redirect_stdout(io.StringIO()):
                    self.release.dry_run()
                    self.release.release()
                self.assertEqual(asked, [("ac-release.sh", "--native", "--dry-run", *more, "m"),
                                         ("ac-release.sh", "--native", *more, "m")])


class BackTest(ReleaseCase):
    """A step that fails takes itself and everything before it back."""
    def test_a_dump_that_is_cut_refuses(self):
        self.machine.env = dict(CUT="acore_world")
        self.run_(refuses="dumps: acore_world: its dump isn't whole\neverything before it was taken back$")
        self.untouched(restarted=False)

    def test_a_whole_dump_is_kept_when_later_ones_push_the_others_out(self):
        """ac-backup.sh deletes all but its newest five, by their names."""
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.release.dump()
        self.assertNotIn("earlier", said.getvalue())
        [folder] = (self.root / "db_backup").iterdir()
        self.assertEqual((folder.name, self.release.notes.kept("dumps")), (f"{SET}-keep", str(folder)))
        its = re.search(r"grep -E '(.*)'", (Path(__file__).parents[1] / "ac-backup.sh").read_text(encoding="utf-8"))[1]
        self.assertRegex(f"db_backup/{SET}/", its)
        self.assertNotRegex(f"db_backup/{folder.name}/", its)

    def test_dumps_that_earlier_releases_kept_are_named(self):
        """No script deletes them, so somebody has to."""
        for name in ("pre-sota_20261201_070000-keep", "pre-brc_20261230_070000", "pre-brc_20261230_080000-keep"):
            (self.root / "db_backup" / name).mkdir(parents=True)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.release.dump()
        self.assertRegex(said.getvalue(), "earlier releases.*: pre-brc_20261230_080000-keep, "
                                          "pre-sota_20261201_070000-keep\n")

    def test_a_gate_that_shuts_before_the_stop_leaves_the_servers_up(self):
        self.shut = ["owner: the account is logged in"]
        self.run_(refuses="stop: gate: owner: the account is logged in")
        self.untouched(restarted=False)

    def test_everything_that_the_release_rests_on_is_asked_once_more_right_before_the_stop(self):
        """An hour of rehearsals and dumps lies between the first question and the stop (PM, 2026-12-31)."""
        def refuses():
            raise self.refused_(["the guard held an attempt of the sets"])

        def another(**changed):
            return lambda: types.SimpleNamespace(**{**vars(self.yes), **changed})
        bots = {"finding bots-inside R1 to R4 passed": "bots"}
        differs = "stop: the signed lines allow something else than at the start"
        for then, words in ((refuses, "stop: the guard held an attempt of the sets"),
                            (another(judged_rest=True), differs), (another(used=bots), differs),
                            (another(strand_off=True), differs), (another(sql={"other.sql": "1"}), differs)):
            with self.subTest(words=words):
                self.setUp()
                asked = []

                def check(*args):
                    asked.append(self.machine.actions())
                    return self.yes if len(asked) == 1 else then()
                self.patch(self.judged.native, "check_report", check)
                self.run_(refuses=words)
                self.assertEqual(asked, [[], ["backup pre-brc"]])
                self.untouched(restarted=False)
                self.doCleanups()

    def test_whoever_went_into_a_dungeon_meanwhile_is_waited_for(self):
        asked = []

        def check(*args):
            asked.append(self.machine.clock)
            self.machine.inside = [["533", "10"]] * (len(asked) == 2)
            return self.yes
        self.patch(self.judged.native, "check_report", check)
        self.run_(refuses="stop: inside after 15 minutes: 10 on map 533")
        self.assertEqual(len(asked), 2)
        self.untouched(restarted=False)

    def test_nobody_may_stand_in_a_dungeon(self):
        for inside, signed, words in (([["533", "10"]], False, "10 on map 533"),
                                      ([["645", "1"]], True, "1 on map 645")):
            with self.subTest(inside=inside):
                self.setUp()
                self.machine.inside = inside
                self.yes.used = {"finding bots-inside R1 to R4 passed": "bots"} if signed else {}
                self.run_(refuses=f"stop: inside after 15 minutes: {words}")
                self.untouched(restarted=False)
                self.doCleanups()

    def test_bots_in_battlegrounds_and_arenas_stand_in_no_dungeon(self):
        """`instance_template` lists these too. The list is the core's own, and on live hundreds of bots queue."""
        listed = ("30 33 34 36 43 44 47 48 70 90 109 129 169 189 209 229 230 249 269 289 309 329 349 389 409 429 "
                  "469 489 509 529 531 532 533 534 540 542 543 544 545 546 547 548 550 552 553 554 555 556 557 558 "
                  "559 560 562 564 565 566 568 572 574 575 576 578 580 585 595 599 600 601 602 603 604 607 608 615 "
                  "616 619 624 628 631 632 649 650 658 668 724").split()
        fields = set("30 489 529 559 562 566 572 607 628".split())
        there = {**dict.fromkeys(fields, "80"), "571": "776"}
        sql = self.machine.sql

        def asks(database, query):
            if "instance_template" in query:
                return [[name] for name in listed]
            if "COUNT(*)" in query:
                asked = re.search(r"IN \((.*?)\)", query)[1].split(", ")
                self.assertEqual(set(listed) - set(asked), fields)
                return [[name, there[name]] for name in asked if name in there]
            return sql(database, query)
        self.machine.sql = asks
        self.assertEqual(self.release._inside(), {})
        there["533"] = "10"
        self.assertEqual(self.release._inside(), {533: 10})

    def test_bots_elsewhere_than_here_may_be_signed(self):
        self.machine.inside = [["533", "10"]]
        self.yes.used = {"finding bots-inside R1 to R4 passed": "bots"}
        self.assertIn("10 on map 533; signed", self.run_())

    def test_rows_that_don_t_go_in_start_the_old_servers_again(self):
        self.world["fails"] = CREATURES
        self.installer.with_name("world.json").write_text(json.dumps(self.world), encoding="utf-8")
        self.run_(refuses="rows: .*a deadlock")
        self.untouched(restarted=True)

    def test_a_server_that_doesn_t_stop_refuses(self):
        servers = self.machine.servers
        self.machine.servers = lambda: dict(auth=None, world=200, mind=None) if (
            self.machine.actions()[-1:] == ["server stop"]) else servers()
        self.run_(refuses="stop: world still runs after the stop")
        self.untouched(restarted=True)

    def test_a_build_that_fails_takes_everything_back(self):
        self.machine.env = dict(FAIL_BUILD="1")
        self.run_(refuses="release: .*left the old server's files as they were(.|\n)*was taken back")
        self.untouched(restarted=True)
        self.assertIn("the old modules and binaries are in place already", self.said)
        self.assertEqual(self.sets(), [f"{SET}-keep"])

    def test_a_new_server_that_dies_is_taken_back_with_the_saved_binaries(self):
        self.machine.dead_after = self.machine.clock + 60
        up = self.judged.running.up

        def alive(machine, wait):
            self.machine.dead_after = None if "server start" in self.machine.actions()[-1:] else self.machine.dead_after
            return up(machine, wait)
        self.patch(self.judged.running, "up", alive)
        self.patch(self.judged.running, "stays", mock.Mock(side_effect=self.judged.Dead(["the new server is gone"])))
        self.run_(refuses="server: the new server is gone")
        self.machine.dead_after = None
        self.untouched(restarted=True)
        self.assertEqual([line for line in self.machine.actions() if line.startswith("build")], ["build jobs=4"])
        self.assertIn("ac-release-data.py restore-binaries: done", self.said)
        self.assertRegex(self.said, "aren't restored.*hasn't been in the game")

    def test_a_health_line_leaves_the_new_server_and_a_finding_is_the_pm_s(self):
        self.machine.env = dict(FAIL_HEALTH="1")
        self.found = ["health: FAIL something"]
        self.run_(refuses="look: health: FAIL something(.|\n)*nothing was taken back")
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "new binary")
        self.assertEqual(self.git("status", "--porcelain"), self.edited)

    def test_a_client_s_patch_that_changed_during_the_release_is_the_pm_s(self):
        self.patch(self.judged.running, "stays", lambda *_: self.write(self.client / "patch-W.MPQ", "another\n"))
        self.run_(refuses="look: client: patch W: (.|\n)*nothing was taken back")
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "new binary")
        self.run_("after", refuses="client: patch W: ")

    def test_a_config_that_was_edited_after_the_plan_is_named_before_the_stop(self):
        self.patch(self.judged.gate, "twice", lambda *_: self.put(self.bots, "newer\n"))
        self.run_(refuses="stop: .*playerbots.conf was edited since(.|\n)*everything before it was taken back")
        self.assertNotIn("server stop", self.machine.actions())
        self.assertIn(b"newer", self.bytes()["playerbots.conf"])

    def test_a_finished_release_can_be_taken_back_later(self):
        self.run_()
        self.machine.last_login = str(self.machine.clock + 1)
        self.shut = ["owner: the account is logged in"]
        self.run_("back", refuses="gate: owner")
        self.assertNotIn("rmdir", self.why)
        self.assertEqual(self.sets(), [f"{SET}-keep"])
        self.assertEqual(self.in_world(), [MAP, CREATURES])
        self.shut = []
        self.assertRegex(self.run_("back"), "The owner HAS been in the game(.|\n)*the client's patches stay(.|\n)*"
                                            "the old server answers")
        self.assertEqual(self.machine.actions()[-2:], ["started binary: old binary", "the guild console again"])
        self.assertEqual((self.client / "patch-S.MPQ").read_text(), "the client's S\n")
        self.untouched(restarted=True)
        self.assertEqual(self.sets(), [f"{SET}-keep"])
        self.assertRegex(self.said, f"(?s)the old server answers.*{SET}-keep keeps its name, so no script deletes it: "
                                    "ac-release.sh was started")
        self.assertEqual(self.run_("back").strip(), "nothing to take back")

    def rows_later(self, at):
        """The notes of a release of rows."""
        notes = records.part("steps").Notes(self.machine.data / "snapshots/rows-1/phases.json")
        notes.keep("rows at", at)
        notes.keep("way back", "python ac-release-rows.py back --go --out rows-1")
        notes.put("rows", "done")
        return notes

    def stands(self):
        """The release is in, whole, and its server runs."""
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "new binary")
        self.assertEqual(self.in_world(), [MAP, CREATURES])
        self.assertTrue(all(self.machine.servers().values()))

    def test_it_waits_until_every_later_release_of_rows_is_out(self):
        """The old server would meet creatures whose scripts only this build has."""
        self.run_()
        notes = self.rows_later(self.machine.clock + 5)
        for how in ("done", "begun"):
            notes.put("rows", how)
            self.run_("back", refuses="^rows-1 came later and stands\nfirst take that release back: python "
                                      "ac-release-rows.py back --go --out rows-1$")
            self.stands()
        notes.put("rows", "undone")
        self.run_("back")
        self.untouched(restarted=True)

    def test_rows_from_before_it_are_no_hindrance(self):
        """The old server had them, too."""
        self.rows_later(self.machine.clock - 5)
        self.run_()
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_release_that_never_started_its_server_asks_for_no_later_one(self):
        self.rows_later(self.machine.clock + 10 ** 6)
        self.broken_off()
        self.run_("back")
        self.untouched(restarted=False)

    def test_an_installer_that_outlives_a_killed_release_holds_every_other_command(self):
        """It may still write, whichever release started it, and only the file that it has open says so."""
        self.assertTrue(hasattr(self.judged, "HELD"), "its installer gets no such file")
        ran, seen, held = self.release.installers, set(), self.machine.data / self.judged.HELD

        def sees(argv, **how):
            seen.add(how["stdin"].name)
            return ran(argv, **how)
        self.release.installers = sees
        self.run_()
        self.assertEqual(seen, {str(held)})
        self.patch(records.part("approvals").time, "sleep", lambda _: None)
        with records.part("parts").holding(held):
            for command in ("back", "check", "go"):
                with self.subTest(command=command):
                    self.run_(command, refuses="still open. An installer that an earlier run started may have it")
                    self.stands()
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_config_that_was_edited_since_is_named_before_the_stop(self):
        """Nothing overwrites it, and the same command goes on once it is one of the two again."""
        self.run_()
        planned = self.bots.read_bytes()
        self.put(self.bots, "newer\n")
        self.run_("back", refuses="^[^:]*playerbots.conf was edited since: ")
        self.stands()
        self.bots.write_bytes(planned)
        self.run_("back")
        self.untouched(restarted=True)

    def test_a_way_back_that_fails_ends_there_and_says_what_is_left(self):
        self.run_()
        [helper] = (self.machine.data / "snapshots").glob("pre-release-*-recovery/ac-release-patches.py")
        self.write(helper, "raise SystemExit('FAIL: mod-playerbots isn\\'t at its commit')\n")
        self.run_("back", refuses="taking release back: ac-release-patches.py rollback: mod-playerbots isn't at its "
                                  "commit(.|\n)*still in place: .*import.*release")
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "new binary")
        self.assertEqual(self.sets(), [f"{SET}-keep"])

    def broken_off(self):
        """A release that ends before ac-release.sh starts, and whose own way back ends at the old servers."""
        self.shut = ["owner: the account is logged in"]
        with mock.patch.object(self.judged.running, "up", side_effect=self.refused_(["the world doesn't answer"])):
            self.run_(refuses="stop: gate: owner(.|\n)*taking old server back: the world doesn't answer(.|\n)*"
                              "still in place: dumps, old server$")
        self.assertEqual(self.sets(), [f"{SET}-keep"])
        self.shut = []

    def test_the_dumps_keep_their_name_until_the_old_servers_run(self):
        """They are what somebody reads if the way back leaves something behind."""
        self.broken_off()
        self.assertRegex(self.run_("back"), f"(?s)the old server answers.*{SET}: ac-backup.sh deletes it in its turn")
        self.assertEqual(self.sets(), [SET])

    def test_dumps_that_can_t_be_renamed_hold_up_nothing(self):
        self.broken_off()
        with mock.patch.object(self.judged, "again", side_effect=PermissionError(13, "in use by another program")):
            self.assertRegex(self.run_("back"), f"{SET}-keep keeps its name .PermissionError")
        self.untouched(restarted=False)
        self.assertEqual(self.sets(), [f"{SET}-keep"])

    def test_a_log_that_doesn_t_name_what_was_saved_takes_nothing_back(self):
        """It isn't the same as a release that never came so far."""
        self.run_()
        log = self.out / "release.log"
        whole = log.read_text(encoding="utf-8")
        for said in (whole.replace("Plan: stop services; snapshot", "Plan: stop serv"), whole + whole.replace(
                "/pre-release-2", "/pre-release-3"), "Plan"):
            with self.subTest(said=said[:200]):
                self.assertNotEqual(said, whole)
                log.write_text(said, encoding="utf-8")
                self.run_("back", refuses="doesn't name the one folder that ac-release.sh saved the old server in")
                self.assertEqual((self.bin / "worldserver.exe").read_text(), "new binary")
        log.write_text(whole, encoding="utf-8")
        [recovery] = (self.machine.data / "snapshots").glob("pre-release-*-recovery")
        (recovery / "modules.json").unlink()
        self.run_("back", refuses="has no journal of the modules")
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "new binary")

    def test_an_end_that_says_nothing_clear_takes_nothing_back(self):
        script = self.machine.script
        self.machine.script = lambda name, *args, **more: script(name, *args, **more) if (
            name != "ac-release.sh" or "--dry-run" in args) else (2, "FAIL: attempting rollback\nFAIL: binary rollback")
        self.run_(refuses="release: ac-release.sh ended with 2, and its words don't say(.|\n)*nothing was taken back")
        self.assertFalse(any(self.machine.servers().values()))

    def test_a_release_that_still_runs_is_not_taken_back(self):
        self.run_()
        (self.root / ".git/ac-release.lock").mkdir()
        self.run_("back", refuses="ac-release.sh still runs, or was killed")
        self.assertEqual((self.bin / "worldserver.exe").read_text(), "new binary")


class DumpsTest(ReleaseCase):
    """The real ac-backup.sh with a stand-in for mysqldump: which sets are there once it has deleted others."""
    def setUp(self):
        super().setUp()
        self.write(self.root / "scripts/ac-backup.sh",
                   (Path(__file__).parents[1] / "ac-backup.sh").read_text(encoding="utf-8"))
        self.write(dump := self.root.parent / "mysqldump", MYSQLDUMP)
        dump.chmod(0o755)
        self.write(self.bin / "configs/worldserver.conf",
                   'WorldDatabaseInfo = "127.0.0.1;3306;fake;SECRET_SENTINEL;acore_world"\n')
        self.env.update(AC_MYSQLDUMP=dump.as_posix(), MYSQL_DIR=(self.root.parent / "none").as_posix())
        self.env.pop("AC_KEEP", None)
        self.dated = []

    def date(self):
        """The newest set gets a name of its own day: two that are made in one second would share one."""
        [new] = {name for name in self.sets() if not name.endswith("-keep")} - set(self.dated)
        self.dated.append(f"{new.split('_')[0]}_202612{len(self.dated) + 10}_070000")
        (self.root / "db_backup" / new).rename(self.root / "db_backup" / self.dated[-1])

    def backup(self, days=0):
        """One that somebody makes, some days ago."""
        done = subprocess.run([BASH, (self.root / "scripts/ac-backup.sh").as_posix(), "by-hand"], env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout.decode("utf-8", "replace"))
        self.date()
        os.utime(self.root / "db_backup" / self.dated[-1], (then := time.time() - days * 86400, then))

    def try_(self, *steps):
        """The release's own dumps, then what else is named."""
        dumps = [step for step in self.release.steps() if step.name == "dumps"]
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                self.judged.go([*dumps, *steps], self.release.notes)
            except self.refused_ as error:
                self.assertEqual(error.reasons, ["later: it fails", "everything before it was taken back"])
        return dumps

    def test_dumps_of_a_release_that_was_started_outlast_every_later_backup(self):
        """Somebody may have played on it, and whether a database is restored from them is decided later."""
        started = self.judged.Step("started", "", "", lambda: self.release.notes.keep("since", 1), lambda: None)
        dumps = self.try_(started)
        kept = Path(self.release.notes.kept("dumps")).name
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.judged.back([*dumps, started], self.release.notes)
        self.assertEqual(self.sets(), [kept])
        self.assertIn(f"  {kept} keeps its name, so no script deletes it: ac-release.sh was started", said.getvalue())
        for _ in range(5):
            self.backup()
        self.assertEqual(self.sets(), sorted([kept, *self.dated]))

    def test_repeated_tries_push_out_no_set_that_was_there_before(self):
        for days in range(9, 4, -1):
            self.backup(days)

        def fails():
            raise self.refused_(["it fails"])
        for number in range(6):
            self.release = self.judged.Release(self.machine, self.out.with_name(f"try-{number}"), self.release.args,
                                               self.machine.wait)
            self.try_(self.judged.Step("later", "", "", fails))
            self.date()
        self.assertEqual(self.sets(), sorted(self.dated))
        self.assertEqual(len(self.dated), 11)

    def test_only_a_higher_number_of_sets_from_outside_stays(self):
        """One that is no number goes on as it is: ac-backup.sh refuses it."""
        for outside, hears in ((None, "12"), ("", "12"), ("3", "12"), ("13", "13"), ("100", "100"), ("all", "all")):
            with self.subTest(outside=outside), mock.patch.dict(os.environ):
                os.environ.pop("AC_KEEP", None)
                os.environ.update({} if outside is None else dict(AC_KEEP=outside))
                heard = []
                self.machine.script = lambda name, *_, **more: heard.append((name, more.get("AC_KEEP"))) or (1, "")
                self.assertRaises(self.refused_, self.release.dump)
                self.assertEqual(heard, [("ac-backup.sh", hears)])


class MainCase(ReleaseCase):
    def main(self, command="check", *more, out=None, go=()):
        self.patch(self.judged.machines, "read", lambda _: self.machine)
        with contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(said):
            try:
                self.ended = self.judged.main([*self.argv(command, out), *go], self.machine.wait)
            except SystemExit as error:
                self.ended = error.code
        return said.getvalue()


class NotedTest(MainCase):
    """Which server a release left running: the next one that needs this build asks for that note (`--live`)."""
    def setUp(self):
        super().setUp()
        self.noted, self.exe = self.out / "worldserver.sha256", self.bin / "worldserver.exe"

    def go(self):
        said = self.main("go", go=["--go"])
        self.assertEqual(self.exe.read_text(), "new binary", said)
        self.assertEqual(set(self.release.notes.steps().values()), {"done"})
        return said

    def sha(self):
        return hashlib.sha256(self.exe.read_bytes()).hexdigest()

    def change(self, step, how):
        """How a step of this release stands, or that it never began."""
        said = json.loads((notes := self.out / "phases.json").read_text(encoding="utf-8"))
        said["steps"][step] = how
        if how is None:
            del said["steps"][step]
        notes.write_text(json.dumps(said), encoding="utf-8")

    def last(self, said):
        return said.rstrip().splitlines()[-1]

    def test_go_notes_it_and_the_next_release_takes_that(self):
        said = self.go()
        self.assertEqual(self.ended, 0)
        self.assertIn(f"  worldserver.sha256: {self.sha()}\n", said)
        self.assertEqual(self.noted.read_bytes().decode(), f"{self.sha()}\n")
        found = records.part("live").runs(records.part("approvals").Files(), self.root, self.out, self.build)
        self.assertEqual(found.bad, [])
        self.assertIn(f"live runs this build: its worldserver.exe {self.sha()}", found.rests[0])

    def test_what_is_noted_already_stays_if_it_is_the_same(self):
        self.write(self.noted, text := f"{hashlib.sha256(b'new binary').hexdigest()} *worldserver.exe\n")
        self.go()
        self.assertEqual((self.ended, self.noted.read_text(encoding="utf-8")), (0, text))
        self.main("after")
        self.assertEqual((self.ended, self.noted.read_text(encoding="utf-8")), (0, text))

    def test_another_hash_refuses_and_is_never_written_over(self):
        for text, why in ((f"{'a' * 64}\n", f"its worldserver.sha256 names {'a' * 64}, and the server that runs is "),
                          ("no hash\n", "its worldserver.sha256 holds no one hash")):
            with self.subTest(text=text):
                self.setUp()
                self.write(self.noted, text)
                said = self.go()
                self.assertEqual(self.ended, 1)
                self.assertIn(f"REFUSED: {self.out.name}: {why}", said)
                self.change("look", "undone")  # what is there is compared, however the release stands
                self.assertIn(f"REFUSED: {self.out.name}: {why}", self.main("after"))
                self.assertEqual((self.ended, self.noted.read_text(encoding="utf-8")), (1, text))

    def test_one_that_can_t_be_written_is_the_last_line_and_takes_nothing_back(self):
        other = self.root.parent / "elsewhere/worldserver.exe"
        self.write(other, "another binary")
        for runs_from, why in ((str(other), f"live's server runs from {other}"), (None, "the file of live's server ")):
            with self.subTest(why=why):
                self.setUp()
                self.machine.runs_from = runs_from
                said = self.go()
                self.assertEqual(self.ended, 0)
                self.assertRegex(self.last(said), rf"^worldserver.sha256 wasn't written .*{re.escape(why)}")
                self.assertFalse(self.noted.exists())
        self.setUp()
        self.noted.mkdir(parents=True)
        self.assertRegex(self.last(self.go()), "^worldserver.sha256 wasn't written ")
        self.assertEqual(self.ended, 0)

    def test_after_adds_it_to_a_finished_release_that_is_well(self):
        self.go()
        for step, how in (("look", "done"), ("look", "begun")):  # `after` is that step's own look
            with self.subTest(how=how):
                self.noted.unlink()
                self.change(step, how)
                self.main("after")
                self.assertEqual((self.ended, self.noted.read_text(encoding="utf-8")), (0, f"{self.sha()}\n"))

    def test_after_only_says_that_it_is_missing_otherwise(self):
        self.go()
        self.noted.unlink()
        for step, how, why in (("release", "undone", "release is undone"), ("server", "begun", "server is begun"),
                               ("edits home", None, "edits home never began"), ("look", "undone", "look is undone"),
                               ("look", None, "look never began")):
            with self.subTest(why=why):
                notes = (self.out / "phases.json").read_bytes()
                self.change(step, how)
                said = self.main("after")
                self.assertEqual(self.ended, 0)
                self.assertRegex(self.last(said), f"^worldserver.sha256 is missing, and .* its step {why}$")
                self.assertFalse(self.noted.exists())
                (self.out / "phases.json").write_bytes(notes)
        built = (log := self.out / "release.log").stat().st_mtime
        os.utime(self.exe, (built + 60, built + 60))  # as a later release leaves it that changes none of its modules
        self.assertEqual(self.last(self.main("after")), "worldserver.sha256 is missing, and the server that live has "
                                                        "now was built after this release")
        os.utime(self.exe, (built, built))
        log.rename(log.with_name("another.log"))
        self.assertRegex(self.last(self.main("after")), "^worldserver.sha256 wasn't written ")
        self.assertEqual((self.ended, self.noted.exists()), (0, False))
        self.found = ["health: FAIL something"]
        said = self.main("after")
        self.assertEqual(self.ended, 1)
        self.assertIn("worldserver.sha256 is missing, and only a look that finds nothing writes it\n", said)
        self.assertFalse(self.noted.exists())


class MainTest(MainCase):
    def test_every_end_prints_how_each_step_stands(self):
        said = self.main()
        self.assertEqual(self.ended, 0, said)
        for line in ("  report: done", "  gate: done", "  dumps: not begun", "  look: not begun"):
            self.assertIn(line, said)
        self.shut = ["owner: the account is logged in"]
        said = self.main("back", go=["--go"])
        self.assertIn("REFUSED: gate: owner: the account is logged in", said)
        self.assertIn("  report: done", said)
        self.assertEqual(self.ended, 1)

    def test_nothing_starts_without_go(self):
        for command in ("go", "back"):
            with self.subTest(command=command):
                self.assertIn("--go", self.main(command))
                self.assertEqual(self.ended, 2)
        self.untouched(restarted=False)

    def test_its_folder_lies_right_in_the_mind_s_snapshots(self):
        """In a deeper one the next release wouldn't find the owner's edits that an unfinished one holds."""
        for out in (self.root.parent / "out", self.machine.data / "snapshots/../out", self.machine.data / "snapshots",
                    self.machine.data / "snapshots/releases/brc"):
            with self.subTest(out=out):
                self.assertIn("isn't right in the mind's snapshots", self.main(out=out))
                self.assertEqual(self.ended, 1)
                self.assertFalse(out.exists())

    def test_it_doesn_t_run_from_the_live_checkout(self):
        self.patch(self.judged, "SCRIPTS", (self.root / "scripts").resolve())
        self.assertIn("REFUSED: it was started in the live checkout", self.main())
        self.assertFalse(self.out.exists())

    def test_one_run_at_a_time(self):
        with self.judged.Lock(self.machine):
            self.assertIn("REFUSED: another run of this script holds the release", self.main())
            self.assertEqual(self.ended, 1)
        self.main()
        self.assertEqual(self.ended, 0)


class EndTest(unittest.TestCase):
    def test_only_its_own_whole_words_say_how_it_ended(self):
        ended = load("ac-release-judged")._ended
        back = "FAIL: release failed after changes; attempting rollback to x\n"
        for want, code, said in (
                ("runs", 0, "ok: synthetic health\nok: release complete\nRollback"),
                ("runs", 2, "FAIL: post-release health; inspect summary"),
                ("as before", 1, "FAIL: owner online\n  no release changes; no rollback required"),
                ("as before", 2, back + "ok: checkout and database rolled back; old services restarted\n"),
                ("unclear", 2, back + "FAIL: old services did not restart; follow the rollback line"),
                ("unclear", 2, back), ("unclear", 0, "ok: all commits already applied; no release changes"),
                ("unclear", 1, "ok: release complete"), ("unclear", 2, "ok: release complete"), ("unclear", 0, ""),
                ("unclear", 0, "FAIL: post-release health"), ("unclear", 0, "health: ok: release complete"),
                ("unclear", 2, "FAIL: owner online\n  no release changes; no rollback required")):
            with self.subTest(said=said, code=code):
                self.assertEqual(ended(code, said), want)


if __name__ == "__main__":
    unittest.main()
