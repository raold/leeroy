#!/usr/bin/env python3
"""The native release of a judged dungeon, from the sets' report to the running server.

`check` does what changes nothing: it reads the report and the signed lines, rehearses, and tells how the gate is, also
while sets are played. `go` does the whole release and takes itself back if a step fails before the new server runs, or
if that server dies. `back` takes a release back from the notes in its folder, and `after` looks at the running server
once more. Every end prints how each step stands, and a bad one also what runs now and the whole command that takes the
release back.

It is started from a checkout of main, never from the live one, whose own scripts it uses. The client's patches are in
place before it starts: it looks at them four times, copies none, and its way back leaves them."""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import time
import traceback

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from release_checks import boot, gate, live, machine as machines, parts, running  # noqa: E402
from release_checks.approvals import again, Refused  # noqa: E402
from release_checks.rows import Rows  # noqa: E402
from release_checks.steps import Dead, FAILURES, Notes, Step, back, go, in_place, state  # noqa: E402


def _part(name: str):
    """A script beside this one, as a module."""
    if (known := name.replace("-", "_")) in sys.modules:
        return sys.modules[known]
    spec = importlib.util.spec_from_file_location(known, SCRIPTS / f"{name}.py")
    module = sys.modules[known] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


native, imported, edits, config = map(_part, ("ac-release-native", "ac-release-import", "ac-release-edits",
                                              "ac-release-config"))
DATABASES = ("acore_auth", "acore_characters", "acore_world", "acore_playerbots")
FREE_GB = 10
KEEP = 12  # sets that ac-backup.sh leaves at a release: its usual five would all be new ones after a few tries
INSIDE_S = 900
# The core's battlegrounds and arenas. `instance_template` lists them too, and bots always queue for one.
FIELDS = frozenset((30, 489, 529, 559, 562, 566, 572, 607, 617, 618, 628))
TRIES, APART_S = 3, 5  # a scanner or a crash reporter holds a server's file for a moment
NOTHING = "none needed: it changes nothing"
SQL = "modules/mod-leeroy/data/sql/"
HELD = "ac-release-rows.installer"  # in the mind's data: what each installer of rows has open while it runs
RECOVERY = re.compile(r"Plan: stop services; snapshot .*/(pre-release-\d{8}-\d{6}-\d+)\.db;")


def _line(*words) -> str:
    """A command as a person types it in Git Bash."""
    return shlex.join([word.as_posix() if isinstance(word, Path) else Path(word).as_posix() if word == sys.executable
                       else str(word) for word in words])


def _reasons(error: BaseException) -> list[str]:
    if isinstance(error, KeyboardInterrupt):
        return ["broken off by hand, and nothing was taken back by itself"]
    return getattr(error, "reasons", [f"{type(error).__name__}: {error}"])


def _ended(code: int, said: str) -> str:
    """How ac-release.sh ended, by its own words: `runs`, the new server was started; `as before`, it changed nothing or
    took itself back; `unclear`, anything else."""
    def line(words):
        return re.search(rf"(?m)^{re.escape(words)}", said) is not None
    if "attempting rollback" in said:
        return "as before" if code == 2 and line("ok: checkout and database rolled back; old services restarted") \
            else "unclear"
    if code == 0 and line("ok: release complete") or code == 2 and line("FAIL: post-release health"):
        return "runs"
    return "as before" if code == 1 and line("  no release changes; no rollback required") else "unclear"


class Release:
    """The steps of one release. `machine` is this one, `out` the folder for everything that it notes and keeps."""
    AT = "since"  # the note of when it changed what runs

    def __init__(self, machine, out: Path, args: argparse.Namespace, wait=time.sleep):
        self.machine, self.out, self.args, self.wait = machine, Path(out), args, wait
        self.root, self.notes, self.log = machine.root, Notes(self.out / "phases.json"), self.out / "release.log"
        self.map_id = machine.rows["map_id"]
        self.unnoted = ""  # why nobody noted the server that runs, for the end
        self.installers = subprocess.run

    # what every step may need

    def _live(self, name: str, *args, log: Path | None = None, **more) -> tuple[int, str]:
        """One of live's own scripts. It goes on when this process is killed, so the notes name it while it runs."""
        what = " ".join([name, *map(str, args)])
        ran = self.machine.script(name, *args, log=log,
                                  begun=lambda pid: self._names([what, pid, self.machine.now()]), **more)
        self._names(None)
        return ran

    def _names(self, script: list | None) -> None:
        try:
            self.notes.keep("script", script)
        except FAILURES as error:  # the script runs all the same, and a way back mustn't end over a note
            print(f"  the notes can't say which script runs ({type(error).__name__})")

    def _installer(self, argv: list[str], **how) -> subprocess.CompletedProcess:
        with parts.holding(self.machine.data / HELD) as file:
            return self.installers(argv, **{**how, "stdin": file})

    def alone(self) -> None:
        """Nothing that an earlier run started still works on live: no script of it, and no installer of any release."""
        self._no_script()
        try:
            still = parts.is_open(held := self.machine.data / HELD)
        except OSError as error:
            raise Refused([f"whether an installer of an earlier run still runs can't be said ({type(error).__name__}), "
                           "and nothing was changed"]) from error
        if still:
            raise Refused([f"{held} is still open. An installer that an earlier run started may have it, and may still "
                           "write; or a program that looks through every file. Nothing was changed: the same command "
                           "in a moment, and once that python.exe has ended if it says this again"])

    def _no_script(self) -> None:
        """Only ac-release.sh has a lock that would say so."""
        if not self.notes.holds("script") or not (script := self.notes.kept("script")):
            return
        what, pid, since = script
        try:
            began = self.machine.began(pid)
        except running.UNREADABLE as error:
            raise Refused([f"whether {what} (pid {pid}) still runs can't be read ({type(error).__name__})"]) from error
        if began is not None and began <= since:  # a later one only got its number
            raise Refused([f"{what} (pid {pid}), which an earlier run began, still runs: take it back once it has "
                           "ended. Wait for it. Ending that program alone doesn't end the script."])

    def newest(self) -> None:
        """A later release of rows goes out first: it wrote the same line of a config and the same ledger, and its rows
        name scripts that the server from before this release may not have."""
        if not self.notes.holds(self.AT):
            return
        for path in sorted((self.machine.data / "snapshots").glob("*/phases.json")):
            other = Notes(path)
            if (path.parent.resolve() != self.out.resolve() and other.holds("rows at")
                    and other.steps().get("rows") in ("begun", "done")
                    and other.kept("rows at") > self.notes.kept(self.AT)):
                raise Refused([f"{path.parent.name} came later and stands",
                               f"first take that release back: {other.kept('way back')}"])

    def config_fits(self) -> None:
        """Asked while the servers still run: a config that somebody edited since would hold up the way back later."""
        if self.notes.steps().get("configs") in ("begun", "done"):
            config.ready(self.root, self.out, back=True)

    def _script(self, name: str, *args, log: Path | None = None, **more) -> str:
        code, said = self._live(name, *args, log=log, **more)
        if code:
            raise Refused([f"{name} {' '.join(map(str, args))} ended with {code}"])
        return said

    def _rows(self) -> Rows:
        named = self.machine.rows
        return Rows(Path(named["installer"]), named["map"], named["creatures"], self.notes.kept("judged")["sql"],
                    self.out / "rows", self._installer)

    def _stopped(self) -> None:
        """Live's two servers and its mind are down."""
        self._script("ac-server.sh", "stop")
        if up := [name for name, pid in self.machine.servers().items() if pid]:
            raise Refused([f"{', '.join(up)} still runs after the stop"])

    # before anything changes

    def _asked(self) -> dict:
        """What the release rests on, as everything that says so is now."""
        args = self.args
        self.client_fits()
        yes = native.check_report(self.root, args.run, args.sha, args.strand, args.approvals, args.build, args.dungeon)
        print("\n".join([*yes.rests, imported.untested(self.root),
                         *(f"used: {line}\n  for: {why}" for line, why in yes.used.items())]))
        return dict(
            build=args.build, core=yes.core, judge=yes.judge, sql=yes.sql, strand_off=yes.strand_off,
            data=str(Path(args.run).resolve().parent.parent), rest=yes.judged_rest,
            bots_inside=any(line.split()[:2] == ["finding", "bots-inside"] for line in yes.used), dungeon=args.dungeon)

    def judge(self) -> None:
        self._held()
        self.notes.keep("judged", self._asked())

    def _held(self) -> None:
        """A run that was stopped may still hold the owner's edits. Another one would find a clean checkout, set nothing
        aside, and say at its end that they are there."""
        for record in sorted((self.machine.data / "snapshots").glob(f"*/edits-*/{edits.RECORD}")):
            if edits.state(kept := record.parent) == "away":
                raise Refused([f"{kept} holds the owner's edits, and they haven't come home",
                               f"first take that release back: {self.command('back', kept.parent)}",
                               "or, if it stands, bring only them home: " + _line(
                                   sys.executable, SCRIPTS / "ac-release-edits.py", "back", "--root", self.root,
                                   "--out", kept)])

    def command(self, name: str, out: Path) -> str:
        """As it is typed, from whatever folder."""
        return _line(sys.executable, SCRIPTS / "ac-release-judged.py", name, *["--go"] * (name in ("go", "back")),
                     "--settings", Path(self.args.settings).absolute(), "--out", Path(out).absolute())

    def rehearse(self) -> None:
        judged = self.notes.kept("judged")
        self._tested(judged["build"])
        if (free := shutil.disk_usage(self.root).free / 2 ** 30) < FREE_GB:
            raise Refused([f"{free:.0f} GB are free, not {FREE_GB}"])
        record = imported.rehearse(self.root, self.out, judged["build"], judged["core"])
        self.notes.keep("sql", self._new_sql(record))
        config.plan(self.root, self.out, self.args.settings, judged["rest"], judged["strand_off"])
        self._rows().check()

    def _tested(self, build: str) -> None:
        for commit in self.machine.green():
            if native.sets.git(self.root, "merge-base", "--is-ancestor", build, commit).returncode == 0:
                print(f"tested: the whole ci run of {commit[:9]} on main, which holds the build, ended well")
                return
        raise Refused(["no finished green ci run on main at or after the build"])

    def client(self) -> list[str]:
        """What stands against the client's own patches. The rows' installer compares S with the rows at each `--go`, so
        an old one would stop the release in its middle."""
        bad = []
        for name, file, sha, command in (map(patch.get, machines.PATCH) for patch in self.machine.patches):
            found = hashlib.sha256(Path(file).read_bytes()).hexdigest() if Path(file).is_file() else "not there"
            if found != sha:
                bad.append(f"patch {name}: {file} is {found}, not {sha}; with the game closed: {command}")
        print(f"  the client's patches: {f'{len(bad)} not as noted' if bad else 'all three are the noted ones'}")
        return bad

    def client_fits(self) -> None:
        if bad := self.client():
            raise Refused(bad)

    def _new_sql(self, record: dict) -> dict[str, str]:
        """The item files that the build brings, each with its hash as the server's updater notes it. A module's patch
        that brings SQL would be applied without anybody looking at it afterwards."""
        for module in json.loads((self.out / imported.JOURNAL).read_text(encoding="utf-8"))["modules"]:
            for patch in module["patches"]:
                if re.search(rb"(?m)^\+\+\+ b/\S+\.sql\s*$", base64.b64decode(patch["data"])):
                    raise Refused([f"{module['name']}: {patch.get('name', 'a patch')} brings SQL, and no check of this "
                                   "release looks at it"])

        def files(commit):
            rows = imported._git(self.root, "ls-tree", "-r", "-z", commit, "--", SQL).split("\0")
            return {row.split("\t", 1)[1]: row.split()[2] for row in rows if row.endswith(".sql")}
        old, new = files(record["live"]), files(record["build"])
        if gone := [name for name in old if name not in new]:
            raise Refused([f"the build has no {name}, which live has" for name in gone])
        found = {}
        for name, blob in new.items():
            if old.get(name) != blob:
                data = native.sets.git(self.root, "cat-file", "blob", blob).stdout.replace(b"\r\n", b"\n")
                found[Path(name).name] = hashlib.sha1(data).hexdigest().upper()
        print(f"new SQL of mod-leeroy: {', '.join(sorted(found)) or 'none'}")
        return found

    def gate(self) -> None:
        gate.twice(self.machine, self.wait)
        self.client_fits()

    def tell_the_gate(self) -> None:
        """A check changes nothing that a shut gate protects, and the world of sets that are played shuts it."""
        found = gate.look(self.machine)
        print(f"the gate is shut now, and `go` would refuse: {'; '.join(found)}" if found else
              "the gate is open now, and `go` looks at it again")
        self.client_fits()

    # the release

    def dump(self) -> None:
        keep = os.environ.get("AC_KEEP") or str(KEEP)
        if re.fullmatch("[1-9][0-9]*", keep):  # anything else it refuses itself
            keep = str(max(KEEP, int(keep)))
        said = self._script("ac-backup.sh", f"pre-{self.args.dungeon}", AC_KEEP=keep)
        named = re.findall(r"done: .*/([^/\s]+)\s*$", said)
        folder = self.root / "db_backup" / (named[-1] if named else "")
        bad = [name for name in DATABASES if not named or not self._whole(folder / f"{name}.sql")]
        if bad:
            raise Refused([f"{name}: its dump isn't whole" for name in bad])
        kept = folder.with_name(f"{folder.name}-keep")
        self.notes.keep("dumps", str(kept))  # first: a way back has to find a set that got this name
        again(lambda: folder.rename(kept))  # that script deletes by the names that it gives, this release's own set too
        print(f"  four whole dumps in {kept}")
        if older := sorted(path.name for path in folder.parent.glob("*-keep") if path != kept):
            print(f"  from earlier releases, and no script deletes them: {', '.join(older)}")

    def dumps_back(self) -> None:
        """The last of a way back. Until the old servers run again the set keeps the name that no script deletes. It
        keeps it for good if the new one may have run: whoever played on it may still want a database from before."""
        if not self.notes.holds("dumps") or not (kept := Path(self.notes.kept("dumps"))).is_dir():
            return
        if self.notes.holds("since"):
            return print(f"  {kept.name} keeps its name, so no script deletes it: ac-release.sh was started, and "
                         "somebody may still want a database from before")
        folder = kept.with_name(kept.name.removesuffix("-keep"))
        try:
            again(lambda: kept.rename(folder))
        except OSError as error:
            return print(f"  {kept.name} keeps its name ({type(error).__name__}), so no script deletes it")
        print(f"  the four dumps are in {folder}: ac-backup.sh deletes it in its turn")

    @staticmethod
    def _whole(path: Path) -> bool:
        """mysqldump writes its last line only when it has written everything."""
        if not path.is_file():
            return False
        with path.open("rb") as file:
            file.seek(max(0, path.stat().st_size - 200))
            return re.search(rb"-- Dump completed[^\n]*\s*$", file.read()) is not None

    def running_now(self) -> None:
        if down := [name for name, pid in self.machine.servers().items() if not pid]:
            raise Refused([f"{', '.join(down)} is down already, so nobody could say that it ran before"])

    def start_old(self) -> None:
        if not all(self.machine.servers().values()):
            self._script("ac-server.sh", "start")
        running.up(self.machine, self.wait, "the old server")
        if down := [name for name, pid in self.machine.servers().items() if not pid]:
            raise Refused([f"{', '.join(down)} didn't start"])
        self.machine.restart_console()

    def without_the_mind(self) -> None:
        """A way back that stops at the import or at the owner's edits has brought back all that the old servers read,
        so they needn't wait for the rest. The mind does: it would run without the edits."""
        try:
            there = {name for name, how in self.notes.steps().items() if how in ("begun", "done")}
            if "stop" not in there or there & {"configs", "rows", "release"} or all(self.machine.servers().values()):
                return
            if "import" in there and (brings := self.notes.kept("sql")):
                return print(f"the old servers stay down: the import is still in place and brings {', '.join(brings)}, "
                             "which their updater would put into the world at the start")
            self._script("ac-server.sh", "start")
            self.machine.stop_mind()  # that script has no way to leave it out
            running.up(self.machine, self.wait, "the old server")
            print("the old servers run again, on everything that was theirs; the mind stays down until the owner's "
                  "edits are home")
        except FAILURES as error:
            print(f"the old servers weren't started: {'; '.join(_reasons(error))}")

    def _edits(self) -> dict[Path, str | None]:
        """The folders that hold the owner's edits, one for each time they were set aside, and how each stands."""
        found = sorted(self.out.glob("edits-*"), key=lambda folder: int(folder.name.removeprefix("edits-")))
        return {folder: edits.state(folder) for folder in found}

    def aside(self) -> None:
        """Into a new folder, but only once every earlier one has come home whole: the new copies are to hold all."""
        found = self._edits()
        if "away" in found.values():
            if not edits._status(self.root):
                return print("  they are set aside already, and nothing else is edited")
            self.edits_back()
        edits.aside(self.root, self.out / f"edits-{len(found) + 1}")

    def edits_back(self) -> None:
        """Home is said of the first set, which holds all that the owner had when the release began."""
        found = {folder: how for folder, how in self._edits().items() if how}
        for folder in [folder for folder, how in found.items() if how == "away"]:
            edits.back(self.root, folder)
        for first in list(found)[:1]:
            newer = edits.changed(self.root, first)
            print(f"  edited since they came home, so not as in {first.name}: {', '.join(newer)}" if newer else
                  f"  every file of {first.name} is as it was set aside")

    def bring(self) -> None:
        imported.bring(self.root, self.out)

    def take_back(self) -> None:
        imported.take_back(self.root, self.out)

    @staticmethod
    def _asks(record: dict) -> list[str]:
        """What ac-release.sh is told to release. If no patch is missing it builds only on a word of its own, which
        live's may be too old to know: so it hears it only then."""
        return [*["--build"] * (not any(record["patches"].values())), record["merge"]]

    def dry_run(self) -> None:
        record = imported._rehearsed(self.out)
        said = self._script("ac-release.sh", "--native", "--dry-run", *self._asks(record))
        planned = sum(map(len, record["patches"].values()))
        if not re.search(r"(?m)^ok: dry-run complete", said) or f"apply {planned} missing module patch(es)" not in said:
            raise Refused([f"its dry run doesn't name the {planned} patches of the rehearsal"])

    def _inside(self) -> dict[int, int]:
        """How many characters stand in a dungeon or a raid, by map. Battlegrounds are no such map."""
        listed = self.machine.sql("WorldDatabaseInfo", "SELECT map FROM instance_template")
        if not (maps := [map_id for map_id, in listed if int(map_id) not in FIELDS]):
            raise ValueError("no dungeon is listed")
        return {int(map_id): int(count) for map_id, count in self.machine.sql(
            "CharacterDatabaseInfo", "SELECT map, COUNT(*) FROM characters WHERE online <> 0 AND map IN "
                                     f"({', '.join(maps)}) GROUP BY map")}

    def _wait_for_those_inside(self) -> None:
        end = self.machine.now() + INSIDE_S
        while inside := self._inside():
            said = ", ".join(f"{count} on map {map_id}" for map_id, count in sorted(inside.items()))
            if self.map_id not in inside and self.notes.kept("judged")["bots_inside"]:
                print(f"  inside: {said}; signed as bots-inside")
                break
            if self.machine.now() >= end:
                raise Refused([f"inside after {INSIDE_S // 60} minutes: {said}"])
            self.wait(30)

    def stop(self) -> None:
        self._wait_for_those_inside()
        print("Everything that the release rests on, once more:")
        if self._asked() != self.notes.kept("judged"):
            raise Refused(["the signed lines allow something else than at the start, so the plan isn't theirs"])
        self._wait_for_those_inside()  # the question took a while
        print("The gate, right before the stop:")
        if found := gate.look(self.machine):
            raise Refused([f"gate: {why}" for why in found])
        config.ready(self.root, self.out)  # the plan is some minutes old
        shutil.copyfile(self.machine.binaries / "Errors.log", self.out / "errors-before.log")
        self._stopped()

    def configs(self) -> None:
        config.write(self.root, self.out)

    def configs_back(self) -> None:
        config.undo(self.root, self.out)

    def rows(self) -> None:
        self._rows().put()

    def rows_back(self) -> None:
        self._rows().take_out(self.machine.mysql_runs)

    def _saved(self) -> list[str]:
        """What ac-release.sh has saved of old servers, at this release and at earlier ones."""
        return sorted(path.name for path in (self.machine.data / "snapshots").glob("pre-release-*"))

    def release(self) -> None:
        self.notes.keep("saved before", self._saved())
        self.notes.keep("since", self.machine.now())  # the last word before it starts
        code, said = self._live("ac-release.sh", "--native", *self._asks(imported._rehearsed(self.out)), log=self.log)
        how = _ended(code, said)
        if how == "as before":
            raise Dead([f"ac-release.sh ended with {code} and left the old server's files as they were"])
        if how == "unclear":
            raise Refused([f"ac-release.sh ended with {code}, and its words don't say what is in place: {self.log}"])

    def _databases(self) -> str:
        """What the way back does with the four game databases, before and after somebody has played."""
        since = self.notes.kept("since")
        try:
            (account,), = self.machine.sql("CharacterDatabaseInfo",
                                           f"SELECT account FROM characters WHERE guid = {self.machine.owner}")
            (last,), = self.machine.sql("LoginDatabaseInfo",
                                        f"SELECT UNIX_TIMESTAMP(last_login) FROM account WHERE id = {int(account)}")
            played = last != "NULL" and float(last) >= since
        except running.UNREADABLE as error:  # a server also dies because MySQL went away
            played = error
        return ("the four game databases aren't restored. The dungeon's rows go out by their installer; those of the "
                f"item files stay in acore_world, where nothing uses them. {self.notes.kept('dumps')} holds all four. "
                + (f"Whether the owner has been in the game since the release began can't be read "
                   f"({type(played).__name__}), so restoring them is the PM's decision alone"
                   if isinstance(played, Exception) else
                   "The owner HAS been in the game since the release began: restoring them would lose that, so it is "
                   "the PM's decision alone" if played else
                   "The owner hasn't been in the game since the release began"))

    def locked(self) -> list[str]:
        """What ac-release.sh's locks say, and how somebody gets rid of them."""
        held = [name for name in (".git/ac-release.lock", ".superpowers/live-build.lock")
                if (self.root / name).exists()]
        return [f"{', '.join(held)}: ac-release.sh still runs, or was killed",
                "Git Bash shows whether it runs: ps -ef | grep -E 'ac-(release|build)' | grep -v judged",
                "if it doesn't, and no cl.exe does: "
                + _line("rmdir", *(self.root / name for name in held))] if held else []

    def release_back(self) -> None:
        """What ac-release.sh's own way back does, but with the saved binaries in place of a second build. The mind's
        database stays: the release brings the mind nothing, and it has written since."""
        if held := self.locked():
            raise Refused(held)
        if self.notes.holds("since"):
            print(f"  {self._databases()}")
        self._stopped()
        said = self.log.read_text(encoding="utf-8", errors="replace") if self.log.exists() else ""
        # It names its folder before its first change, so without the name and a new folder nothing was changed.
        if (not self.notes.holds("since") or "as before" in (_ended(1, said), _ended(2, said))
                or not RECOVERY.search(said) and set(self._saved()) <= set(self.notes.kept("saved before"))):
            print("  the old modules and binaries are in place already")
            return
        if len(stamps := set(RECOVERY.findall(said))) != 1:
            raise Refused([f"{self.log} doesn't name the one folder that ac-release.sh saved the old server in, so "
                           "nobody knows what is in place"])
        [stamp], kept = stamps, self.machine.data / "snapshots"
        recovery, binaries = (kept / f"{stamp}-{name}" for name in ("recovery", "binaries"))
        if not (recovery / "modules.json").is_file():
            if binaries.exists():
                raise Refused([f"{recovery} has no journal of the modules, and {binaries.name} is there"])
            print("  the old modules and binaries are in place already: it ended before it had saved them")
            return
        for helper, *args in (("ac-release-patches.py", "rollback", recovery / "modules.json"),
                              ("ac-release-data.py", "restore-binaries", binaries, self.machine.binaries)):
            if args[0] == "restore-binaries" and not (binaries / "manifest.json").exists():  # the last that it saves
                print("  the binaries weren't saved whole, so nothing was built")
                continue
            for left in reversed(range(TRIES)):
                done = subprocess.run([sys.executable, "-B", str(recovery / helper), *map(str, args)],
                                      capture_output=True)
                if not done.returncode or not left:
                    break
                self.wait(APART_S)
            if done.returncode:
                why = (done.stderr.decode("utf-8", "replace").strip().splitlines() or ["no word"])[-1]
                raise Refused([f"{helper} {args[0]}: {why.removeprefix('FAIL: ')}"])
            print(f"  {helper} {args[0]}: done")

    # on the new server

    def watch(self) -> None:
        pid = running.up(self.machine, self.wait)
        running.stays(self.machine, pid, self.machine.now(), self.wait)

    def edits_home(self) -> None:
        """The owner's edits, and the mind and the guild console on them."""
        self.edits_back()
        print(f"  the mind runs on the owner's edits (pid {self.machine.restart_mind()})")
        self.machine.restart_console()

    def judged(self) -> running.Judged:
        kept, record = self.notes.kept("judged"), imported._rehearsed(self.out)
        modules, logs = self.root / "azerothcore-wotlk/modules", self.machine.binaries
        return running.Judged(
            since=self.notes.kept("since"), trees=record["modules"],
            tree_of=lambda name: imported._tree(modules / name, "HEAD"),
            keys=json.loads((self.out / config.PLAN).read_text(encoding="utf-8"))["keys"], sql=self.notes.kept("sql"),
            rows_left=self._rows().left, key=kept["dungeon"], map_id=self.map_id,
            boot=lambda: boot.against(self.root, kept["judge"], Path(kept["data"]), kept["dungeon"], self.map_id,
                                      logs / "Server.log", logs / "Errors.log", self.out / "errors-before.log"),
            health=lambda: self.machine.script("ac-health.sh"))

    def look(self) -> None:
        if found := running.look(self.machine, self.judged()) + [f"client: {why}" for why in self.client()]:
            raise Refused(found)

    def _unsure(self) -> str:
        """Why the server that runs may be another than the one that this release left, or nothing. The step `look` may
        have begun only: `after` is the same look."""
        stands = self.notes.steps()
        for name in (step.name for step in self.steps()):
            if (how := stands.get(name)) != "done" and (name, how) != ("look", "begun"):
                return ("nobody notes a release that isn't finished: its step "
                        f"{name} {f'is {how}' if how else 'never began'}")
        if (self.root / live.EXE).stat().st_mtime > self.log.stat().st_mtime:
            return "the server that live has now was built after this release"
        return ""

    def note_server(self, later: bool = False) -> None:
        """For a later release that needs this build: which server this one left running. It stands without that."""
        try:
            if later and not (self.out / live.NOTED).exists() and (why := self._unsure()):
                self.unnoted = f"{live.NOTED} is missing, and {why}"
                return
            print(f"  {live.note(self.out, self.machine.file_of(self.machine.servers()['world']), self.root)}")
        except Refused:
            raise
        except FAILURES as error:
            self.unnoted = (f"{live.NOTED} wasn't written ({type(error).__name__}: {error}). The release stands, but a "
                            "later one that needs this build asks for it, and `after` writes it once all is well")

    def after(self) -> None:
        try:
            self.look()
        except FAILURES:
            if not (self.out / live.NOTED).exists():
                self.unnoted = f"{live.NOTED} is missing, and only a look that finds nothing writes it"
            raise
        self.note_server(later=True)

    def steps(self) -> list[Step]:
        after = "nothing by itself: the PM says what follows, and `back` takes the release back"
        return [
            Step("report", "look at the client's patches, read the sets' report, Strand's runs and the signed lines",
                 NOTHING, self.judge),
            Step("rehearsal", "rehearse the import in a clone, plan the configs on copies, ask for the rows' dry runs",
                 NOTHING, self.rehearse),
            Step("gate", "look twice, five minutes apart: the owner is out of the game and the machine is free",
                 NOTHING, self.gate),
            Step("dumps", f"dump the four game databases; ac-backup.sh leaves its newest {KEEP} sets or more, and "
                 "this one gets a name that it never deletes",
                 "the dumps stay, and last of all they get their old name back, unless ac-release.sh was started",
                 self.dump, self.dumps_back),
            Step("old server", "note that live's servers and its mind run", "start them, if they are down",
                 self.running_now, self.start_old),
            Step("edits", "set the owner's edits aside", "write them back from the copies", self.aside,
                 self.edits_back),
            Step("import", "put the build's native folders onto the release branch", "git revert", self.bring,
                 self.take_back),
            Step("dry run", "ac-release.sh --native --dry-run", NOTHING, self.dry_run),
            Step("stop", "wait until nobody stands in a dungeon, read the report, the runs and the signed lines once "
                 "more, look at the gate, stop the servers and the mind",
                 "they start last, on everything that was there before", self.stop),
            Step("configs", "write the planned configs", "the files from before", self.configs, self.configs_back),
            Step("rows", "put the dungeon's rows in",
                 "the installer's own way back for the creatures; the client's patches stay as they are", self.rows,
                 self.rows_back),
            Step("release", "ac-release.sh --native: patch, build, start",
                 "stop, then the modules and the binaries from before", self.release, self.release_back,
                 new_server=True),
            Step("server", "watch the new server for 15 minutes", NOTHING, self.watch, new_server=True),
            Step("edits home", "write the owner's edits back, restart the mind and the guild console on them",
                 "set them aside again",
                 self.edits_home, self.aside, new_server=True),
            Step("look", "compare the running server with the judged one", after, self.look, new_server=True)]

    def end(self, bad: list[str]) -> None:
        """What stands on the screen last. After a bad end somebody has to know what runs and how to get back."""
        for reason in bad:
            print(f"REFUSED: {reason}")
        state(self.steps(), self.notes)
        if self.unnoted:
            print(self.unnoted)
        if not bad:
            return
        try:
            now = self.machine.servers()
            print("runs now: " + ", ".join(f"{name} (pid {pid})" if pid else f"{name} DOWN"
                                           for name, pid in now.items()))
        except FAILURES as error:
            print(f"what runs now can't be read ({type(error).__name__})")
        if in_place(self.steps(), self.notes):
            print(f"To take it back: {self.command('back', self.out)}")


class Lock:
    """One run at a time. The database's own lock ends with the process, however that ends."""
    def __init__(self, machine):
        self.path = machine.data / "ac-release-judged.lock"

    def __enter__(self):
        self.db = sqlite3.connect(self.path, timeout=0, isolation_level=None)
        try:
            self.db.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            self.db.close()
            raise Refused(["another run of this script holds the release"]) from error

    def __exit__(self, *_):
        self.db.close()


def _run(command: str, release: Release) -> None:
    steps, notes = release.steps(), release.notes
    if command == "after":
        return release.after()
    release.alone()
    if command == "back":
        release.newest()
        release.config_fits()
        now = release.machine.servers()
        if any(now.values()) and (found := gate.look(release.machine, mind_down=not now["mind"])):
            raise Refused([*(f"gate: {why}" for why in found), *release.locked()])
    if command == "check":
        steps = [*steps[:2], steps[2]._replace(does="look once, and tell", do=release.tell_the_gate)]
    try:
        if command == "back":
            return back(steps, notes)
        go(steps, notes)
    except Refused:
        release.without_the_mind()
        raise
    if command == "go":
        release.note_server()
        print("Done. Still to do by hand: the mind's own release")


def main(argv: list[str], wait=time.sleep) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, about in (("check", "read, rehearse, tell how the gate is; changes nothing on live"),
                        ("go", "the release"), ("back", "take a release back"),
                        ("after", "look at the running server once more")):
        command = commands.add_parser(name, help=about)
        for argument, kind, what in (("settings", Path, "this machine's settings file"),
                                     ("out", Path, "the release's own folder, right in the mind's snapshots")):
            command.add_argument(f"--{argument}", required=True, type=kind, help=what)
        if name in ("check", "go"):
            for argument, kind, what in (
                    ("run", Path, "the sets' folder, or the stimuli's by the simpler rule"),
                    ("sha", str, "its report's sha256"),
                    ("strand", Path, "the folder of Strand's runs"), ("approvals", Path, "the PM's signed lines"),
                    ("build", str, "the judged build's commit"), ("dungeon", str, "its key, brc for Blackrock")):
                command.add_argument(f"--{argument}", required=True, type=kind, help=what)
        if name in ("go", "back"):
            command.add_argument("--go", action="store_true", required=True, help="nothing starts without it")
    args, bad = parser.parse_args(argv), []
    try:
        release = Release(machines.read(args.settings), args.out, args, wait)
        if release.out.resolve().parent != (release.machine.data / "snapshots").resolve():
            raise Refused([f"{release.out} isn't right in the mind's snapshots: it holds copies of configs, and the "
                           "next release looks there for the owner's edits"])
        if SCRIPTS.is_relative_to(release.root.resolve() / "scripts"):
            raise Refused(["it was started in the live checkout, which changes under it"])
        with Lock(release.machine):
            try:
                _run(args.command, release)
            except (Exception, KeyboardInterrupt) as error:
                if not isinstance(error, (*FAILURES, KeyboardInterrupt)):
                    traceback.print_exc()  # nobody expected it, but the way back has to stand there all the same
                bad = _reasons(error)
            release.end(bad)
    except (*FAILURES, KeyboardInterrupt) as error:
        bad = _reasons(error)
        print("\n".join(f"REFUSED: {reason}" for reason in bad))
    return int(bool(bad))


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a script's odd character must not end a release
    raise SystemExit(main(sys.argv[1:]))
