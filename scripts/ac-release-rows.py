#!/usr/bin/env python3
"""The release of a dungeon whose build live runs already: rows, map files, settings, and no compiler.

`prove` comes first, by itself: it puts everything into a copy of live's world and takes it out again, and no other
command works without what it writes. `check` does what changes nothing and tells how the gate is. `go` does the whole
release and takes itself back if a step fails before the new server runs, or if that server dies. `back` takes a
release back from the notes in its folder, the newest release first, and `after` looks at the running server once more.
`tables` is for a `back` that asks for it, after a power cut.

The steps are those of ac-release-judged.py without its build, so the owner's edits, the checkout and worldserver.exe
stay as they are. It is started from a checkout of main, never from the live one. The client's patches are in place
before the proof: it copies none, and its way back leaves them."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from release_checks import boot, gate, machine as machines, maps, parts, proof, running, tables  # noqa: E402
from release_checks.approvals import again, Refused  # noqa: E402
from release_checks.steps import Dead, FAILURES, Notes, Step, back, go  # noqa: E402

if "ac_release_judged" not in sys.modules:
    spec = importlib.util.spec_from_file_location("ac_release_judged", SCRIPTS / "ac-release-judged.py")
    sys.modules["ac_release_judged"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sys.modules["ac_release_judged"])
judged = sys.modules["ac_release_judged"]
config, native = judged.config, judged.native

BUSY = (*gate.COMPILERS, "msbuild.exe", "link.exe", "worldserver.exe", "wow.exe")
WORLD = f"{proof.WORLD}.sql"
TABLES, RECORDS = "tables-before.sql", "records-now"  # both in the release's folder
HELD = "ac-release-rows.installer"  # in the mind's data: what each installer has open while it runs
DOWN = ("client", "machine", "locks")  # the gate's signs that count while no server runs: nobody plays then


def flushed(path: Path) -> None:
    """On the disk, and not only on its way there: a power cut must not lose what is read after it."""
    with path.open("rb+") as file:
        os.fsync(file.fileno())


class Release(judged.Release):
    """The steps of a release without a build."""
    def __init__(self, machine, out: Path, args: argparse.Namespace, wait=time.sleep):
        super().__init__(machine, out, args, wait)
        self.installers, self.live = subprocess.run, machine.binaries / "Data"
        self.staged = [Path(part["data"]) for part in machine.rows["parts"] if part["data"]]

    def _rows(self) -> parts.Parts:
        sql = self.notes.kept("judged")["sql"] if self.notes.holds("judged") else None
        return parts.Parts(self.machine.rows["parts"], sql, self.out / "rows", self._installer)

    def _installer(self, argv: list[str], **how) -> subprocess.CompletedProcess:
        with parts.holding(self.machine.data / HELD) as file:
            return self.installers(argv, **{**how, "stdin": file})

    def alone(self) -> None:
        """An installer of any release without a build counts: each of them writes into live's world."""
        super().alone()
        try:
            still = parts.is_open(held := self.machine.data / HELD)
        except OSError as error:
            raise Refused([f"whether an installer of an earlier run still runs can't be said ({type(error).__name__}), "
                           "and nothing was changed"]) from error
        if still:
            raise Refused([f"{held} is still open. An installer that an earlier run started may have it, and may still "
                           "write; or a program that looks through every file. Nothing was changed: the same command "
                           "in a moment, and once that python.exe has ended if it says this again"])

    def command(self, name: str, out: Path) -> str:
        return judged._line(sys.executable, SCRIPTS / "ac-release-rows.py", name,
                            *["--go"] * ("go" in COMMANDS[name][1]),
                            "--settings", Path(self.args.settings).absolute(), "--out", Path(out).absolute())

    # before anything changes

    def _held(self) -> None:
        try:
            super()._held()
        except Refused as error:
            raise Refused([error.reasons[0], "that is a release with a build, and its own script takes it back or "
                           "brings only them home"]) from error

    def _asked(self) -> dict:
        args = self.args
        self.client_fits()
        self._rows().write()  # what the report's rows are compared with
        yes = native.check_report(self.root, args.run, args.sha, Path(args.run).resolve().parent, args.approvals,
                                  args.build, args.dungeon, sql_out=self.out / "rows", live=Path(args.live).resolve())
        bad = proof.against(self.machine, Path(args.proof), yes.sql)
        other = config.other_rest(self.root, args.build)
        if yes.judged_rest:
            bad += other
        if bad:
            raise Refused(bad)
        print("\n".join([*yes.rests, f"the way back is proven: {args.proof}",
                         *[f"live's rest settings stay as they are: {'; '.join(other)}"] * bool(other),
                         *(f"used: {line}\n  for: {why}" for line, why in yes.used.items())]))
        with Path(self.machine.worldserver).open("rb") as file:
            exe = hashlib.file_digest(file, "sha256").hexdigest()
        return dict(
            build=args.build, judge=yes.judge, sql=yes.sql, exe=exe, live=str(Path(args.live).resolve()),
            proof=str(Path(args.proof).resolve()), data=str(Path(args.run).resolve().parent.parent),
            bots_inside=any(line.split()[:2] == ["finding", "bots-inside"] for line in yes.used), dungeon=args.dungeon,
            map_id=self.map_id, parts=self.machine.rows["parts"])

    def its_own(self) -> None:
        """The settings file that is given now has to be that of the release in this folder: each part is asked for by
        what the settings say, and two dungeons' files differ in a few letters."""
        if not self.notes.holds("judged"):
            return
        kept = self.notes.kept("judged")
        if bad := ["map"] * (kept["map_id"] != self.map_id) + (
                ["dungeon's parts"] * (kept["parts"] != self.machine.rows["parts"])):
            raise Refused([f"the settings file names another {what} than the notes in {self.out}" for what in bad])

    def _proven(self) -> Path:
        return Path(self.notes.kept("judged")["proof"])

    def _maps(self, went_in: bool) -> list[str]:
        return maps.against(Path(self.machine.rows["played"]), self.live, self.staged, self.map_id, went_in)

    def rehearse(self) -> None:
        if (free := shutil.disk_usage(self.root).free / 2 ** 30) < judged.FREE_GB:
            raise Refused([f"{free:.0f} GB are free, not {judged.FREE_GB}"])
        config.plan_open(self.root, self.out, self.args.settings)
        self._rows().check(proof.read(self._proven())["known"])
        if bad := self._maps(went_in=False):
            raise Refused(bad)
        self.notes.keep("maps before", found := maps.there(self.live, self.staged, self.map_id))
        print(f"the map files are the played ones; live has {len(found)} of them already")

    # the release

    def dump(self) -> None:
        super().dump()
        if bad := proof.same_world(self._proven(), Path(self.notes.kept("dumps")) / WORLD):
            raise Refused(bad)
        print("  every table that this release changes is as it was at the proof")

    def dumps_back(self) -> None:
        if not self.notes.holds("since"):
            return super().dumps_back()
        print(f"  {Path(self.notes.kept('dumps')).name} keeps its name, so no script deletes it: a server ran on this "
              "release, and somebody may still want a database from before")

    def start_old(self) -> None:
        if not all(self.machine.servers().values()):
            self._script("ac-server.sh", "start")
        running.up(self.machine, self.wait, "the old server")
        self._all_run()

    def _all_run(self) -> None:
        if down := [name for name, pid in self.machine.servers().items() if not pid]:
            raise Refused([f"{', '.join(down)} didn't start"])

    def _keep_records(self, folder: str = RECORDS) -> None:
        """The installers' records. They alone say what may come out again, each part writes them, and no installer
        flushes them. So the newest copy is the one to go back to."""
        named = self.notes.kept("records") if self.notes.holds("records") else []
        for path in sorted(self._beside() | {self.root / name for name in named}):
            (to := self.out / folder / path.relative_to(self.root)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, pending := to.with_name(f"{to.name}.tmp"))
            flushed(pending)
            again(lambda: os.replace(pending, to))

    def _beside(self) -> set[Path]:
        return {path for part in self.machine.rows["parts"] for path in Path(part["installer"]).parent.glob("*.json")}

    def _keep_tables(self) -> None:
        """The tables that this release changes, right before its first part. The servers are down, so nothing but the
        parts changes them from here on. The release's dump is older: a server still ran then, and may have written."""
        self.machine.dump("WorldDatabaseInfo", path := self.out / TABLES, mine := sorted(
            proof.read(self._proven())["touched"]))
        flushed(path)
        found = tables.read(path)
        self.notes.keep("tables before", {name: found[name] for name in mine})

    def rows(self) -> None:
        self.notes.keep("records", sorted(proof.read(self._proven())["records"]))  # weeks later the proof may be gone
        self._keep_records("records")
        self._keep_records()
        print(f"  the installers' records from before are in {self.out / 'records'}")
        self.notes.keep("way back", self.command("back", self.out))
        self.notes.keep("rows at", self.machine.now())  # by this a later release is known, and a later server
        self._keep_tables()
        self._rows().put(self._keep_records)

    def _server_ran(self) -> bool:
        """Whether a worldserver has started since the first part, by whoever's hand. From here on it counts as this
        release's own. It notes its start in the middle of it, so one that runs counts without that, too."""
        if self.notes.holds("since") or not self.notes.holds("rows at"):
            return self.notes.holds("since")
        try:
            (first,), = self.machine.sql("LoginDatabaseInfo", "SELECT MIN(starttime) FROM uptime WHERE starttime >= "
                                         f"{int(self.notes.kept('rows at'))}")
            at = int(first) if first != "NULL" else self.machine.now() if self.machine.servers()["world"] else None
        except FAILURES as error:
            raise Refused([f"whether a server has run since the first part can't be asked ({type(error).__name__}), "
                           "and nothing was changed: the same command, once the database answers"]) from error
        if at is not None:
            self.notes.keep("since", at)
            print("  a server has run since the first part, though this release started none")
        return at is not None

    def _torn(self, path: Path) -> bool:
        """After a power cut a map file may hold anything. Nobody needs it if it is new and no server has read it."""
        return (not self.notes.holds("since") and path.is_relative_to(self.live)
                and path.relative_to(self.live).as_posix() not in self.notes.kept("maps before"))

    def _records_read(self) -> None:
        """One that is missing says that nothing is in. Whether that is so, the tables show. One without a copy came
        with the part that was cut."""
        bad, now = [], self.out / RECORDS
        its = {self.root / copy.relative_to(now) for copy in now.rglob("*.json")}
        for path in sorted(its | (self._beside() if self.notes.holds("rows at") else set())):
            try:
                json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
            except ValueError:
                copy = now / path.relative_to(self.root)
                bad.append(f"{path} can't be read whole, and " + (
                    f"{copy} is its copy from after the last part that went in or out: put that one in its place, then "
                    "the same command" if copy.is_file() else
                    "it is new: before the first part there was none. Rename it, to a name that doesn't end in .json, "
                    "then the same command. The steps page has this case: `back` stops at the map's exit"))
        if bad:
            raise Refused(bad)

    def _other_tables(self) -> list[str]:
        """Those of this release's tables that aren't as they were right before its first part."""
        before = self.notes.kept("tables before")
        self.machine.dump("WorldDatabaseInfo", now := self.out / "tables-now.sql", sorted(before))
        found = tables.read(now)
        again(now.unlink)
        return [name for name, sha in before.items() if found.get(name) != sha]

    def rows_back(self) -> None:
        """A difference in the world is told: whoever played, and the server itself, may have written there. Where no
        server has run on this release, one in its tables isn't. Nor is one in the map files of before: the server
        would run on it."""
        ran = self._server_ran()
        if any(self.machine.servers().values()):  # somebody started them between two ways back
            self._stopped()
        if self._half() and not ran:
            raise Refused([f"the tables are put back only by half: {self.command('tables', self.out)}"])
        self._records_read()
        self._rows().take_out(self.machine.mysql_runs, self._torn, self._keep_records)
        for path in maps.broken_off(self.live, self.staged):
            try:
                again(path.unlink)
                print(f"  {path.name} goes as well: a copy that broke off left it")
            except OSError as error:
                print(f"  {path} stays ({type(error).__name__}): a copy that broke off left it, and nothing uses it")
        was, now = self.notes.kept("maps before"), maps.there(self.live, self.staged, self.map_id)
        if bad := [name for name, sha in was.items() if now.get(name) != sha]:
            raise Refused([f"{name} isn't there as it was before" + self._where(name, was[name]) for name in bad])
        if more := sorted(now.keys() - was.keys()):
            print(f"  map files that stay, and nothing uses them: {', '.join(more)}")
        if self.notes.holds("tables before") and not ran and (other := self._other_tables()):
            raise Refused([f"{', '.join(other)}: not as before the first part, and no server has run since then. So an "
                           "installer's record is older than its rows, and it takes them out no more. This puts these "
                           f"tables back as they were: {self.command('tables', self.out)}"])
        try:
            self._tell_the_world()
        except FAILURES as error:
            print(f"  whether live's world is as in the dump can't be said ({type(error).__name__})")

    def _where(self, name: str, sha: str) -> str:
        """Where that map file still is: the realm that played has each one that live had."""
        played = Path(self.machine.rows["played"]) / name
        if not played.is_file() or hashlib.sha256(played.read_bytes()).hexdigest() != sha:
            return ""
        return f": {played} is that file. Copy it there, then the same command"

    def _half(self) -> str:
        """The file with what the tables held, while only some of them may be back."""
        return self.notes.kept("tables begun") if self.notes.holds("tables begun") else ""

    def _replaced(self, names: list[str]) -> str:
        """What they hold now, should somebody miss it."""
        path = next(path for n in itertools.count(1) if not (
            path := self.out / f"tables-replaced{f'-{n}' * (n > 1)}.sql").exists())
        self.machine.dump("WorldDatabaseInfo", path, names)
        flushed(path)
        tables.read(path)  # refuses one that isn't whole
        return path.name

    def tables_back(self) -> None:
        """For rows that no installer knows any more. Where one still does, its own way back comes first: the exit's
        refuses once the rows aren't those of its record."""
        if (how := self.notes.steps().get("rows", "not begun")) not in ("begun", "done"):
            raise Refused([f"rows: {how}, so nothing of this release is in these tables, and what is may be a later "
                           "one's"])
        if self._server_ran():
            raise Refused(["a server has run since the first part, so these tables may hold what it wrote: this goes "
                           "to the PM"])
        before, path, half = self.notes.kept("tables before"), self.out / TABLES, self._half()
        if not half:  # else they were asked before, and by now one may not find its table
            self._records_read()
            if left := self._rows().still_in():
                raise Refused([f"{', '.join(left)}: still in by the installers' records, so `back` takes them out"])
        if self.machine.mysql_runs():
            raise Refused(["a mysql.exe still runs that may be writing into them: the same command, once it has ended"])
        try:
            whole = (found := tables.read(path)) and all(found.get(name) == sha for name, sha in before.items())
        except FAILURES:
            whole = False
        if not whole:
            raise Refused([f"{path} isn't what it was, and nothing was changed: "
                           f"{Path(self.notes.kept('dumps')) / WORLD} has these tables as well, from before the stop"])
        if any(self.machine.servers().values()):
            self._stopped()
        self.notes.keep("tables begun", half := half or self._replaced(sorted(before)))
        self.machine.load("WorldDatabaseInfo", path)
        if other := self._other_tables():
            raise Refused([f"{', '.join(other)}: still not as before the first part"])
        self.notes.keep("tables begun", "")
        print(f"{', '.join(before)}: as before the first part, and {self.out / half} has what they held until now. Now "
              f"the way back goes on: {self.command('back', self.out)}")

    def _tell_the_world(self) -> None:
        self.machine.dump("WorldDatabaseInfo", now := self.out / "world-after.sql")
        other = tables.differ(tables.read(Path(self.notes.kept("dumps")) / WORLD), tables.read(now))
        now.unlink()  # as big as the one from before
        mine = self.notes.kept("tables before") if self.notes.holds("tables before") else {}
        print("  live's world is not as in the dump from before: " + ", ".join(
            f"{name} ({how}{', and this release changes that table' * (name in mine)})" for name, how in other.items())
            if other else "  live's world is as in the dump from before")

    def newest(self) -> None:
        """Two releases write the same line of a config and the same ledger, so the newest goes out first."""
        if not self.notes.holds("rows at"):
            return
        for path in sorted((self.machine.data / "snapshots").glob("*/phases.json")):
            other = Notes(path)
            if (path.parent.resolve() != self.out.resolve() and other.holds("rows at")
                    and other.steps().get("rows") in ("begun", "done")
                    and other.kept("rows at") > self.notes.kept("rows at")):
                raise Refused([f"{path.parent.name} came later and stands",
                               f"first take that release back: {other.kept('way back')}"])

    def start(self) -> None:
        self.notes.keep("since", self.machine.now())
        code, _ = self._live("ac-server.sh", "start")
        if code:
            raise (Refused if self.machine.servers()["world"] else Dead)([f"ac-server.sh start ended with {code}"])

    def watch(self) -> None:
        super().watch()
        self._all_run()

    def look(self) -> None:
        kept, logs = self.notes.kept("judged"), self.machine.binaries
        found = running.look(self.machine, running.Played(
            since=self.notes.kept("since"), exe=kept["exe"],
            keys=json.loads((self.out / config.PLAN).read_text(encoding="utf-8"))["keys"],
            rows_left=self._rows().left, maps=lambda: self._maps(went_in=True), key=kept["dungeon"],
            map_id=self.map_id,
            boot=lambda: boot.against(self.root, kept["judge"], Path(kept["data"]), kept["dungeon"], self.map_id,
                                      logs / "Server.log", logs / "Errors.log", self.out / "errors-before.log"),
            health=lambda: self.machine.script("ac-health.sh")), running.PLAYED)
        if found := found + [f"client: {why}" for why in self.client()]:
            raise Refused(found)

    def what_stays(self) -> None:
        """What went in before the release, and who was last seen on a map that is gone again."""
        for what in (f"the client's patches {', '.join(sorted(patch['name'] for patch in self.machine.patches))}",
                     *self.machine.rows["stays"]):
            print(f"  stays: {what}")
        where = f"map {self.map_id}"
        try:
            there = maps.files([self.live], self.map_id)
            inside = [guid for guid, in self.machine.sql(
                "CharacterDatabaseInfo", f"SELECT guid FROM characters WHERE map = {self.map_id}")]
            (saved,), = self.machine.sql("CharacterDatabaseInfo",
                                         f"SELECT COUNT(*) FROM instance WHERE map = {self.map_id}")
        except running.UNREADABLE as error:
            return print(f"  who was last saved on {where} can't be read ({type(error).__name__})")
        if inside:
            print(f"  {len(inside)} characters were last saved on {where} ({', '.join(inside)}), " + (
                "whose map files stay: they come back into it, without what this release had put there" if there else
                "which is gone again. By reading the code, not tried: the server moves them to their inn at their "
                "login"))
        if int(saved):
            print(f"  {saved} saved instances of {where} stay in {proof.CHARACTERS}")

    def steps(self) -> list[Step]:
        nothing = judged.NOTHING
        return [
            Step("report", "look at the client's patches, read the full runs' report, the signed lines and the proof "
                 "of the way back", nothing, self.judge),
            Step("rehearsal", "plan the configs on copies, ask for the installers' dry runs, compare the map files "
                 "with the played ones", nothing, self.rehearse),
            Step("gate", "look twice, five minutes apart: the owner is out of the game and the machine is free",
                 nothing, self.gate),
            Step("dumps", f"dump the four game databases; ac-backup.sh leaves its newest {judged.KEEP} sets or more, "
                 "and this one gets a name that it never deletes",
                 "the dumps stay, and last of all they get their old name back, unless the new server was started",
                 self.dump, self.dumps_back),
            Step("old server", "note that live's servers and its mind run", "start them, if they are down",
                 self.running_now, self.start_old),
            Step("stop", "wait until nobody stands in a dungeon, read the report, the signed lines and the proof once "
                 "more, look at the gate, stop the servers and the mind",
                 "they start last, on everything that was there before", self.stop),
            Step("configs", "write the planned configs", "the files from before", self.configs, self.configs_back),
            Step("rows", "put the dungeon's parts in, one after the other, with its map files",
                 "the installers' own ways back, the last part first; the client's patches stay as they are", self.rows,
                 self.rows_back),
            Step("start", "start the servers and the mind", "stop them", self.start, self._stopped, new_server=True),
            Step("server", "watch the new server for 15 minutes", nothing, self.watch, new_server=True),
            Step("look", "compare the running server with the played one",
                 "nothing by itself: the PM says what follows, and `back` takes the release back", self.look,
                 new_server=True)]


def _run(command: str, release: Release) -> None:
    steps = release.steps()
    if command in ("after", "back", "tables"):
        release.its_own()
    if command == "after":
        return release.look()
    release.alone()
    if command in ("back", "tables"):
        release.newest()
        if command == "back" and release.notes.steps().get("configs") in ("begun", "done"):
            config.ready(release.root, release.out, back=True)
        now = release.machine.servers()
        if found := (gate.look(release.machine, mind_down=not now["mind"]) if any(now.values()) else
                     gate.look(release.machine, mind_down=True, only=DOWN)):
            raise Refused([f"gate: {why}" for why in found])
        if command == "tables":
            return release.tables_back()
        back(steps, release.notes)
        return release.what_stays()
    if command == "check":
        steps = [*steps[:2], steps[2]._replace(does="look once, and tell", do=release.tell_the_gate)]
    go(steps, release.notes)
    if command == "go":
        print("Done.")


def _prove(machine, args: argparse.Namespace) -> None:
    """Its MySQL is a heavy job, so it runs only while nothing else needs the machine."""
    folder = gate._path(machine.client) + "\\"
    busy = sorted({f"{name} runs" for name, path in gate._programs(machine)
                   if name in BUSY or path.startswith(folder)}) + gate._locks(machine, True)
    if (free := shutil.disk_usage(machine.root).free / 2 ** 30) < judged.FREE_GB:
        busy.append(f"{free:.0f} GB are free, not {judged.FREE_GB}")
    if busy:
        raise Refused(busy)
    args.out.mkdir(parents=True, exist_ok=True)
    proof.prove(machine, args.dump, args.out)


ABOUT = dict(
    settings=(Path, "this machine's settings file for the dungeon"),
    out=(Path, "the release's own folder, right in the mind's snapshots; the proof has another one"),
    run=(Path, "the folder of the report"), sha=(str, "its report's sha256"), approvals=(Path, "the PM's signed lines"),
    build=(str, "the judged build's commit"), dungeon=(str, "its key, sc for the Stonecore"),
    live=(Path, "the folder of the release that put this build onto live"),
    proof=(Path, "the folder that `prove` wrote"),
    dump=(Path, "a set of ac-backup.sh from after that release, made after the owner's logout. `go` asks for it again, "
                "so give it a name that ends in -keep, which that script never deletes"))
COMMANDS = dict(
    prove=("try everything and its way back on a copy of live's world; the client's patches have to be in place",
           ("go", "dump")),
    check=("read, rehearse, tell how the gate is; changes nothing on live",
           ("run", "sha", "approvals", "build", "dungeon", "live", "proof")),
    go=("the release", ("go", "run", "sha", "approvals", "build", "dungeon", "live", "proof")),
    back=("take a release back", ("go",)),
    tables=("put the tables that the release changed back as they were right before its first part. Only for a `back` "
            "that asks for it: then no installer's record knows their rows any more", ("go",)),
    after=("look at the running server once more", ()))


def main(argv: list[str], wait=time.sleep) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (about, asks) in COMMANDS.items():
        command = commands.add_parser(name, help=about, description=about)
        for argument in ("settings", "out", *asks):
            if argument == "go":
                command.add_argument("--go", action="store_true", required=True, help="nothing starts without it")
                continue
            kind, what = ABOUT[argument]
            command.add_argument(f"--{argument}", required=True, type=kind, help=what)
    args, bad = parser.parse_args(argv), []
    try:
        machine = machines.read(args.settings, parts=True)
        if args.out.resolve().parent != (machine.data / "snapshots").resolve():
            raise Refused([f"{args.out} isn't right in the mind's snapshots: it holds copies of configs, and the next "
                           "release looks there for this one"])
        if SCRIPTS.is_relative_to(machine.root.resolve() / "scripts"):
            raise Refused(["it was started in the live checkout, which changes under it"])
        with judged.Lock(machine):
            if args.command == "prove":
                _prove(machine, args)
                return 0
            release = Release(machine, args.out, args, wait)
            try:
                _run(args.command, release)
            except (Exception, KeyboardInterrupt) as error:
                if not isinstance(error, (*FAILURES, KeyboardInterrupt)):
                    traceback.print_exc()  # nobody expected it, but the way back has to stand there all the same
                bad = judged._reasons(error)
            release.end(bad)
    except (*FAILURES, KeyboardInterrupt) as error:
        bad = judged._reasons(error)
        print("\n".join(f"REFUSED: {reason}" for reason in bad))
    return int(bool(bad))


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a script's odd character must not end a release
    raise SystemExit(main(sys.argv[1:]))
