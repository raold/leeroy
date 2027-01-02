"""The proof that a release of rows can be taken back: done once on a copy of live's world, with the installers' own
code, before anything is done on live. Everything goes in there and comes out again, and then each table and each map
file has to be as it was.

The copy is a MySQL of its own, in the release's folder, on a port and with a login that live's hasn't got. The
installers run from copies too, since they keep their records beside themselves. In each copy live's build folder, with
its login, its configs and its map files, is another one. They still read the client's own archives, as on live; only
`--client` writes there, and no part is asked with it."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import time
from typing import Callable

from . import tables
from .approvals import again, Refused
from .machine import BINARIES, DUMPS
from .parts import Parts

PROOF, VERSION = "proof.json", 1
KEPT = (".py", ".json", ".sql")  # of the installers' files; the rest are the client's archives, and backups
WORLD, CHARACTERS = "acore_world", "acore_characters"  # all that the installers read or write
BEGIN_S, END_S, APART_S = 120, 120, 2
LOGS = (".log", ".err")
PID = "mysqld.pid"  # the number of the copy's server, for whoever finds it after this was killed
OWN = "client.cnf"  # the script's own login
NOT_ITS_OWN = ("history", "client")  # of an installer's record: what was done once, and the client's own archive


def _login(host: str, port, user: str, password: str) -> str:
    return f'[client]\nhost={host}\nport={port}\nuser={user}\npassword="{password}"\n'


class Mysql:
    """A MySQL for this proof alone. It gets no word that writes before it has said that it is the copy."""
    def __init__(self, folder: Path, programs: Path, mode: str, run=subprocess.run, popen=subprocess.Popen,
                 wait: Callable[[float], None] = time.sleep):
        self.folder, self.data, self.programs, self.mode = Path(folder), Path(folder) / "data", programs, mode
        self._run, self._popen, self._wait, self.running = run, popen, wait, None
        self._password = secrets.token_hex(24)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]

    def line(self, database: str) -> str:
        """As worldserver.conf has it."""
        return f"127.0.0.1;{self.port};proof;{self._password};{database}"

    def _asked(self, program: str, *args, login: str = OWN, **more) -> subprocess.CompletedProcess:
        return self._run([str(self.programs / program), f"--defaults-extra-file={self.folder / login}", *args],
                         **dict(dict(stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                                     errors="replace"), **more))

    def _does(self, program: str, *args, **more) -> None:
        done = self._asked(program, *args, **more)
        if done.returncode:
            raise Refused([f"the copy: {program} ended with {done.returncode}: "
                           f"{(done.stderr or '').strip()[-300:]}"])

    def start(self) -> None:
        (brief := self.folder / "tmp").mkdir(parents=True)  # else it writes into the system's, on a smaller drive
        (self.folder / OWN).write_text(_login("127.0.0.1", self.port, "proof", self._password), encoding="utf-8")
        (begin := self.folder / "begin.sql").write_text(
            f"CREATE USER 'proof'@'127.0.0.1' IDENTIFIED BY '{self._password}';\n"
            "GRANT ALL ON *.* TO 'proof'@'127.0.0.1';\nDROP USER 'root'@'localhost';\n", encoding="utf-8")
        server, log = str(self.programs / "mysqld.exe"), self.folder / "mysqld.log"
        made = self._run([server, "--no-defaults", "--initialize-insecure", f"--datadir={self.data}",
                          f"--tmpdir={brief}", f"--log-error={log}"], stdin=subprocess.DEVNULL, capture_output=True)
        if made.returncode:
            raise Refused([f"the copy's MySQL couldn't be made: {log}"])
        self.running = self._popen(
            [server, "--no-defaults", "--no-monitor",  # else this is a program that starts the server and watches it
             f"--datadir={self.data}", f"--tmpdir={brief}", f"--log-error={log}", f"--port={self.port}",
             "--bind-address=127.0.0.1", "--mysqlx=0", "--skip-log-bin", "--skip-name-resolve",
             f"--sql-mode={self.mode}", "--innodb-buffer-pool-size=512M", "--innodb-flush-log-at-trx-commit=0",
             f"--init-file={begin.as_posix()}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        (self.folder / PID).write_text(str(self.running.pid), encoding="utf-8")
        for _ in range(BEGIN_S // APART_S):
            if not (said := self._where()).returncode:
                break
            if self.running.poll() is not None:
                raise Refused([f"the copy's MySQL ended at its start: {log}"])
            self._wait(APART_S)
        self._is_the_copy()
        print(f"the copy's own MySQL runs on 127.0.0.1:{self.port}, in {self.data}, as process {self.running.pid}")

    def _where(self, login: str = OWN) -> subprocess.CompletedProcess:
        return self._asked("mysql.exe", "-N", "-B", "-r", "-e", "SELECT @@port, @@datadir", login=login)

    def _is_the_copy(self, login: str = OWN) -> None:
        said = self._where(login)
        port, _, folder = said.stdout.strip("\r\n").partition("\t")
        if said.returncode or port != str(self.port) or not folder or (
                os.path.normcase(os.path.normpath(folder)) != os.path.normcase(os.path.normpath(self.data))):
            whose = f"on port {self.port}" if login == OWN else "that the installers' own login leads to"
            raise Refused([f"the server {whose} isn't the copy, so nothing is written to it"])

    def same(self, conf: Path) -> None:
        """The installers open a connection of their own, by this file. It has to lead here as well."""
        said = dict(re.findall(r'(?m)^(\w+DatabaseInfo)\s*=\s*"([^"]*)"', conf.read_text(encoding="utf-8")))
        for name in ("WorldDatabaseInfo", "CharacterDatabaseInfo"):
            if len(login := said.get(name, "").split(";")) != 5:
                raise Refused([f"{conf} names no {name} that can be read"])
            (self.folder / "installers.cnf").write_text(_login(*login[:4]), encoding="utf-8")
            self._is_the_copy("installers.cnf")

    def load(self, database: str, dump: Path) -> None:
        self._is_the_copy()
        self._does("mysql.exe", "-e", f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        with dump.open("rb") as file:
            self._does("mysql.exe", "--default-character-set=utf8mb4", database, stdin=file)

    def dump(self, database: str, path: Path) -> None:
        with path.open("wb") as file:
            self._does("mysqldump.exe", *DUMPS, database, stdout=file, stderr=subprocess.PIPE, capture_output=False)

    def stop(self) -> None:
        """Only the process that was started here. Whatever goes wrong with it, the proof's own word stands."""
        if self.running is None:
            return
        try:
            self._is_the_copy()
            self._does("mysql.exe", "-e", "SHUTDOWN")
            self.running.wait(timeout=END_S)
        except (Refused, OSError, subprocess.SubprocessError):
            self.running.kill()
            self.running.wait()
        self.running = None


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _kept(folder: Path) -> list[Path]:
    """An installer's own files: no archive of the client, no backup, no test."""
    return [path for path in folder.rglob("*") if path.is_file() and path.suffix in KEPT
            and not path.name.startswith(("backup", "test_")) and not {"backups", "__pycache__"} & set(path.parts)]


def _brought(data: Path) -> list[Path]:
    return [path for path in data.rglob("*") if path.is_file() and path.suffix.lower() not in LOGS]


def _sources(root: Path, rows: dict) -> dict[str, str]:
    """A hash of each file that this dungeon's installers work with."""
    found = {root / name for name in rows["beside"]}
    for part in rows["parts"]:
        its = Path(part["installer"]).parent
        found.update(_kept(its))
        found.update(_kept(its.parent / part["of"] if part["kind"] == "package" else its.parent))
        found.update(_brought(Path(part["data"])) if part["data"] else [])
    return {path.relative_to(root).as_posix(): _sha(path) for path in sorted(found)}


def _holds(said):
    """A record without the tables and keys that hold nothing. A way back leaves them there, and a record that never
    had them says the same."""
    if not isinstance(said, dict):
        return said
    kept = {name: _holds(of) for name, of in said.items()}
    return {name: of for name, of in kept.items() if of is not None and of != {}}


def _record(path: Path) -> str:
    """What an installer's record says is in, whatever it says of earlier times."""
    said = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(said, dict):
        said = {name: of for name, of in said.items() if name not in NOT_ITS_OWN}
    return hashlib.sha256(json.dumps(_holds(said), sort_keys=True).encode()).hexdigest()


def _beside(root: Path, rows: dict, script: Path, text: str) -> list[str]:
    """What this script names, lies in a folder of the files that the settings name, and isn't named there itself. The
    copy wouldn't have it, and a change of it since the proof would go unseen."""
    known = {root / name for name in rows["beside"]}
    return [f"{script.as_posix()} names {name}, and {(folder / name).relative_to(root).as_posix()} isn't in `beside`"
            for name in sorted(set(re.findall(r"""["']([\w.-]+\.(?:py|json|sql))["']""", text)))
            for folder in sorted({path.parent for path in known})
            if (folder / name).is_file() and folder / name not in known]


def _mirror(machine, tree: Path, server) -> list[dict]:
    """The installers and what they read, below another root, and the parts as they are called there."""
    root, rows = machine.root, machine.rows
    bases = {root / Path(part["installer"]).relative_to(root).parts[0] for part in rows["parts"]}
    files = {path for base in bases for path in _kept(base)} | {root / name for name in rows["beside"]}
    data, brought = machine.binaries / "Data", []
    for part in rows["parts"]:
        if part["data"]:
            files.update(its := _brought(Path(part["data"])))
            brought += [data / path.relative_to(part["data"]) for path in its]
    files.update(path for path in (data / "dbc").iterdir() if path.is_file())
    files.update(path for path in brought if path.is_file())  # one that live has already stays as it is
    for path in files:
        (to := tree / path.relative_to(root)).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, to)
    for script in tree.rglob("*.py"):
        text = script.read_bytes().decode("utf-8")
        if bad := _beside(root, rows, script.relative_to(tree), text):
            raise Refused(bad)
        for of in (str, Path.as_posix):
            text = text.replace(of(root / BINARIES), of(tree / BINARIES))
        if re.search(re.escape((root / "build").as_posix()), re.sub(r"[\\/]+", "/", text), re.IGNORECASE):
            raise Refused([f"{script.relative_to(tree).as_posix()} still names live's build folder in its copy"])
        script.write_bytes(text.encode("utf-8"))
    (conf := tree / BINARIES / "configs" / "worldserver.conf").parent.mkdir(parents=True)
    conf.write_text("".join(f'{name} = "{value}"\n' for name, value in (
        ("DataDir", (tree / BINARIES / "Data").as_posix()), ("WorldDatabaseInfo", server.line(WORLD)),
        ("CharacterDatabaseInfo", server.line(CHARACTERS)))), encoding="utf-8")
    return [dict(part, installer=str(tree / Path(part["installer"]).relative_to(root)),
                 data=part["data"] and str(tree / Path(part["data"]).relative_to(root))) for part in rows["parts"]]


def _named(found: dict[str, str]) -> str:
    return ", ".join(f"{name}: {how}" for name, how in found.items())


def prove(machine, dump: Path, out: Path, server=Mysql, run=subprocess.run) -> None:
    """Writes the proof into the release's folder, or refuses with what came otherwise."""
    if (out / PROOF).exists():
        raise Refused([f"{out / PROOF} is there already: another proof needs another folder"])
    folder = out / "proof"
    if (left := folder / "mysql" / PID).is_file():
        if not (pid := left.read_text(encoding="utf-8", errors="replace").strip()).isdecimal():
            print(f"{left} holds no number, so nobody can say here whether an earlier proof's MySQL still runs")
        began = machine.began(int(pid)) if pid.isdecimal() else None
        if began is not None and began <= left.stat().st_mtime:  # a later one only got its number
            raise Refused([f"the MySQL of an earlier proof still runs in {left.parent} (pid {pid}): a proof that is "
                           "killed leaves it. Nobody needs it, so end that program first"])
    was = tables.read(dump / f"{WORLD}.sql")
    tables.read(dump / f"{CHARACTERS}.sql")
    print(f"WILL: put the parts into a copy of {dump.name} in {folder}, take them out again and compare every table "
          "and every map file\nWAY BACK: none needed, live isn't touched")
    if folder.exists():
        again(lambda: shutil.rmtree(folder))  # of a try that was broken off
    [[mode]] = machine.sql("WorldDatabaseInfo", "SELECT @@GLOBAL.sql_mode")
    copy, tree = server(folder / "mysql", programs=Path(machine.mysql).parent, mode=mode), folder / "tree"
    sources = _sources(machine.root, machine.rows)
    named = _mirror(machine, tree, copy)
    try:
        copy.start()
        noted = _in_and_out(copy, tree, named, dump, was, folder, run)
    finally:
        copy.stop()
    records = {name: _record(machine.root / name) for name in noted.pop("records") if name in sources}
    noted.update(version=VERSION, dump=dict(folder=str(dump), sha256=_sha(dump / f"{WORLD}.sql")), records=records,
                 sources={name: sha for name, sha in sources.items() if name not in records})
    (pending := out / f"{PROOF}.tmp").write_text(json.dumps(noted, indent=1) + "\n", encoding="utf-8")
    os.replace(pending, out / PROOF)
    try:
        again(lambda: shutil.rmtree(folder / "mysql"))
    except OSError as error:
        print(f"{folder / 'mysql'} is still there ({type(error).__name__}), and nobody needs it")
    print(f"the way back is proven: {out / PROOF}")


def _in_and_out(copy, tree: Path, named: list[dict], dump: Path, was: dict[str, str], folder: Path, run) -> dict:
    data = tree / BINARIES / "Data"

    def world(name: str) -> dict[str, str]:
        copy.dump(WORLD, path := folder / f"{name}.sql")
        return tables.read(path)

    def files() -> dict[str, str]:
        return {path.relative_to(data).as_posix(): _sha(path) for path in data.rglob("*") if path.is_file()}

    def jsons(of) -> dict[str, str]:
        return {path.relative_to(tree).as_posix(): of(path) for path in tree.rglob("*.json")}
    for database in (WORLD, CHARACTERS):
        copy.load(database, dump / f"{database}.sql")
    copy.same(tree / BINARIES / "configs" / "worldserver.conf")
    if other := tables.differ(was, world("before")):
        raise Refused([f"the copy isn't the dump: {_named(other)}"])
    maps, whole, state = files(), jsons(_sha), jsons(_record)
    parts = Parts(named, None, folder / "sql", run)
    parts.played = parts.write()
    known = parts.look()
    parts.put()
    if not (touched := tables.differ(was, world("in"))):
        raise Refused(["no table of the copy changed, so the parts went somewhere else, or nowhere"])
    parts.take_out(lambda: True)  # a note that isn't settled is no way back that went well
    if other := tables.differ(was, world("after")):
        raise Refused([f"the way back leaves another world: {_named(other)}"])
    if other := tables.differ(maps, files()):
        raise Refused([f"the way back leaves other map files: {_named(other)}"])
    now = jsons(_sha)
    records = [name for name, sha in now.items() if name in whole and sha != whole[name]]
    if gone := sorted(whole.keys() - now.keys()):
        raise Refused([f"the way back deletes a record that was there before: {', '.join(gone)}"])
    if other := [name for name, sha in jsons(_record).items() if name in records and sha != state[name]]:
        raise Refused([f"the way back leaves another record: {', '.join(other)}"])
    print(f"{len(touched)} tables changed and are as before again: {', '.join(touched)}")
    return dict(files=parts.played, known=known, touched={name: was.get(name) for name in touched}, records=records)


def read(out: Path) -> dict:
    try:
        said = json.loads((out / PROOF).read_text(encoding="utf-8"))
        if said["version"] != VERSION or not said["touched"]:
            raise ValueError("another form, or no table: then nothing would be compared")
        return {name: said[name] for name in ("files", "known", "touched", "records", "sources", "dump")}
    except (OSError, ValueError, LookupError, TypeError) as error:
        raise Refused([f"there is no proof of the way back that can be read in {out} ({type(error).__name__}): "
                       "`prove` makes it"]) from error


def against(machine, out: Path, played: dict[str, str]) -> list[str]:
    """Why the proof isn't one of what goes in now."""
    try:
        said = read(out)
    except Refused as error:
        return error.reasons
    bad = [f"{name} was proven as another file" for name in sorted({*played, *said["files"]})
           if played.get(name) != said["files"].get(name)]
    now = {name: sha for name, sha in _sources(machine.root, machine.rows).items() if name not in said["records"]}
    words = dict(new="is new since the proof", gone="is gone since the proof", changed="changed since the proof")
    bad += [f"{name} {words[how]}" for name, how in tables.differ(said["sources"], now).items()]
    bad += [f"{name}: the installer's record isn't the one of the proof" for name, state in said["records"].items()
            if not (path := machine.root / name).is_file() or _record(path) != state]
    dump = Path(said["dump"]["folder"]) / f"{WORLD}.sql"
    if not dump.is_file() or _sha(dump) != said["dump"]["sha256"]:
        bad.append(f"{dump} isn't the dump of the proof")
    return bad


def same_world(out: Path, dump: Path) -> list[str]:
    """Which tables that this release changes aren't in this dump as they were at the proof."""
    now = tables.read(dump)
    return [f"{name} isn't as it was at the proof" for name, sha in read(out)["touched"].items()
            if now.get(name) != sha]
