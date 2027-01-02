#!/usr/bin/env python3
"""The keys that a judged dungeon's build brings, put into the live configs.

`plan` works on copies: it takes each key that the build's `.conf.dist` files have and live's haven't, with the build's
default, and runs the tools that open the dungeon's items. Strand's tactics go back to the default once their own test
has passed. It prints every key with its file, its old and its new value.
`write` puts the planned files in place, `undo` the files from before, byte for byte."""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import NamedTuple

SCRIPTS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ac_release_import", SCRIPTS / "ac-release-import.py")
release = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = release
spec.loader.exec_module(release)
Refused, tell, _git = release.Refused, release.tell, release._git

CONFIGS = "build/bin/RelWithDebInfo/configs"
PLAN = "config.json"
STATE = "state"  # beside the copies: "written" from before the first one is put in place, "untouched" if it refused
SECRET = ("DatabaseInfo", "Secret", "Token", "ApiKey", "Password")
LEEROY = "modules/mod-leeroy"
RULES, OVERLAY = "scripts/dojo/training-rules.json", "dungeon-gate"  # what the judged sets' realm was set to
REST = ("DungeonClear.SmartRest", "DungeonClear.RestManaPct", "DungeonClear.RestHealthPct")
STRAND = ("modules/playerbots.conf", "Playerbots.SotaTactics")  # a build that has the tactics switches them on
SWITCH = "[01]|y|yes|on|true|n|no|off|false"  # how the game reads it, in any case; any other word is off as well
LINE = re.compile(r"[ \t]*([^\s#\[=][^=\r\n]*?)[ \t]*=[ \t]*(.*?)[ \t]*\r?")


class Key(NamedTuple):
    file: str  # below the configs folder
    name: str


def _text(path: Path) -> str:
    """The file, every byte a character of its own, so that writing it back changes none."""
    return path.read_bytes().decode("latin-1")


def _values(text: str, name: str | None = None) -> dict[str, list[str]]:
    """Each key's values, as they stand there."""
    found: dict[str, list[str]] = {}
    for line in text.split("\n"):
        if (match := LINE.fullmatch(line)) and name in (None, match[1]):
            found.setdefault(match[1], []).append(match[2])
    return found


def _same(one: str, other: str) -> bool:
    return one.replace('"', "") == other.replace('"', "")  # the core drops the quotes too


def _shown(name: str, value: str | None) -> str:
    return "absent" if value is None else "(not shown)" if name.endswith(SECRET) else value


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _defaults(repo: Path, tree: str, folder: str) -> dict[Key, str]:
    names = [name for name in _git(repo, "ls-tree", "--name-only", "-z", tree, f"{folder}conf/").split("\0")
             if name.endswith(".conf.dist")]
    return {Key(f"modules/{Path(name).stem}", key): values[-1] for name in names
            for key, values in _values(_git(repo, "show", f"{tree}:{name}")).items()}


def _patched(module: dict, tree: str) -> tuple[dict[Key, str], dict[Key, str]]:
    """A module's defaults as they are and with its missing patches, which must lead to the tree of the rehearsal."""
    real = Path(module["path"])
    with tempfile.TemporaryDirectory(prefix="ac-release-config-") as temporary:
        clone, index = Path(temporary) / "module", Path(temporary) / "index"
        _git(real, "clone", "--quiet", "--shared", "--no-checkout", str(real), str(clone))
        _git(clone, "config", "core.autocrlf", "false")
        _git(clone, "read-tree", module["head"], index=index)
        for patch in module["patches"]:
            _git(clone, "apply", "--cached", "--whitespace=nowarn", index=index,
                 data=base64.b64decode(patch["data"]).decode("utf-8", "surrogateescape"))
        if _git(clone, "write-tree", index=index).strip() != tree:
            raise Refused([f"{module['name']}: the patches come to another tree than its rehearsal"])
        return _defaults(clone, module["head"], ""), _defaults(clone, tree, "")


def _wanted(root: Path, out: Path, rest: bool, strand_off: bool) -> tuple[dict[Key, str], dict[Key, str]]:
    """The keys to write with their values, and those that may replace a value that is there, with its form."""
    record = release._rehearsed(out)
    old, new = _defaults(root, record["live"], f"{LEEROY}/"), _defaults(root, record["build"], f"{LEEROY}/")
    for module in json.loads((out / release.JOURNAL).read_text(encoding="utf-8"))["modules"]:
        before, after = _patched(module, record["modules"][module["name"]])
        old, new = {**old, **before}, {**new, **after}
    wanted, free, tactics = {key: value for key, value in new.items() if key not in old}, {}, Key(*STRAND)
    if strand_off:
        if tactics not in new:
            raise Refused([f"the build has no {STRAND[1]} to switch off"])
        wanted[tactics] = "0"
    elif tactics in new:  # their own test has passed, and the release before may have left them switched off
        wanted[tactics], free[tactics] = new[tactics], SWITCH
    if not rest:
        return wanted, free
    judged = json.loads(_git(root, "show", f"{record['build']}:{RULES}"))["overlays"][OVERLAY]["files"]
    file = "modules/mod_dungeon_clear.conf"
    keys = {Key(file, name): judged.get(file, {}).get(name, {}).get("value", new.get(Key(file, name))) for name in REST}
    if bad := [f"the build has no judged value for {key.name}" for key, value in keys.items() if value is None]:
        raise Refused(bad)
    return {**wanted, **keys}, {**free, **dict.fromkeys(keys, ".*")}


def _put(text: str, keys: dict[Key, str], free: dict[Key, str]) -> str:
    """The config with these keys: a line of its own at the end for each that is absent."""
    end, bad = "\r\n" if "\r\n" in text else "\n", []
    for key, value in keys.items():
        there = _values(text, key.name).get(key.name, [])
        if len(there) > 1:
            bad.append(f"{key.file}: {key.name} stands there {len(there)} times")
        elif not there:
            text += ("" if text.endswith("\n") or not text else end) + f"{key.name} = {value}{end}"
        elif not _same(there[0], value):
            if key not in free or not re.fullmatch(free[key], there[0].replace('"', ""), re.I):
                bad.append(f"{key.file}: {key.name} is there with another value than the one to write, "
                           f"{_shown(key.name, value)}")
            text = re.sub(rf"(?m)^([ \t]*{re.escape(key.name)}[ \t]*=[ \t]*)[^\r\n]*", lambda hit: hit[1] + value, text)
    if bad:
        raise Refused(bad)
    return text


def _opened(copy: Path, name: str, tool: dict) -> None:
    """One of the tools of the settings file, on the copy. Only its own keys' lines may change."""
    before = _text(copy)
    done = subprocess.run([word.replace("{file}", str(copy)) for word in tool["command"]], capture_output=True)
    if done.returncode:
        said = (done.stderr + done.stdout).decode("utf-8", "replace").strip().splitlines() or ["no word"]
        raise Refused([f"{name}: {said[0].removeprefix('REFUSED: ')}"])
    old, new = before.split("\n"), _text(copy).split("\n")
    changed = [(one, other) for one, other in zip(old, new) if one != other]
    if not changed and len(old) == len(new):
        raise Refused([f"{name}: the tool for {', '.join(tool['keys'])} changed nothing"])
    lines = [LINE.fullmatch(line) for pair in changed for line in pair]
    if len(old) != len(new) or not all(line and line[1] in tool["keys"] for line in lines):
        raise Refused([f"{name}: the tool changed more than {', '.join(tool['keys'])}"])


def other_rest(root: Path, build: str) -> list[str]:
    """Which of live's rest settings aren't those that the judged runs were played with."""
    file = "modules/mod_dungeon_clear.conf"
    judged = json.loads(_git(root, "show", f"{build}:{RULES}"))["overlays"][OVERLAY]["files"].get(file, {})
    usual = _defaults(root / "azerothcore-wotlk/modules/mod-dungeon-clear", "HEAD", "")
    bad = []
    for name in REST:
        usually = usual.get(Key(file, name))
        want = judged.get(name, {}).get("value", usually)
        there = _values(_text(root / CONFIGS / file), name).get(name, [usually])
        if len(there) > 1:
            bad.append(f"{name} stands there {len(there)} times")  # the core takes the first
        elif want is None or there[0] is None:
            bad.append(f"the build has no judged value for {name}")
        elif not _same(there[0], want):
            bad.append(f"{name} is {there[0]}, not {want}")
    return bad


def plan(root: Path, out: Path, settings: Path, rest: bool, strand_off: bool) -> None:
    _plan(root, out, settings, lambda: _wanted(root, out, rest, strand_off))


def plan_open(root: Path, out: Path, settings: Path) -> None:
    """Without a build there are no new keys: only the settings file's tools have something to write."""
    _plan(root, out, settings, lambda: ({}, {}))


def _plan(root: Path, out: Path, settings: Path, asked) -> None:
    tell(f"plan the new keys of the configs below {root / CONFIGS} on copies in {out / 'config'}",
         "none needed: no config changes")
    if (out / PLAN).exists():
        raise Refused([f"{out / PLAN} is there already: another plan needs another folder"])
    wanted, free = asked()
    tools = json.loads(settings.read_text(encoding="utf-8"))["open"]
    copies, files, keys = out / "config", [], set()
    shutil.rmtree(copies, ignore_errors=True)  # of a plan that was refused
    copies.mkdir(parents=True)
    for number, name in enumerate(sorted({key.file for key in wanted} | {tool["file"] for tool in tools})):
        old, new = copies / f"{number}.old", copies / f"{number}.new"
        if not (root / CONFIGS / name).is_file():
            raise Refused([f"live has no {name}"])
        shutil.copyfile(root / CONFIGS / name, old)
        shutil.copyfile(old, new)
        for tool in tools:
            if tool["file"] == name:
                _opened(new, name, tool)
        new.write_bytes(_put(_text(new), {key: value for key, value in wanted.items() if key.file == name},
                             free).encode("latin-1"))
        before, after = _values(_text(old)), _values(_text(new))
        for key in after:
            if before.get(key) != after[key]:
                print(f"{name}: {key}: {_shown(key, before.get(key, [None])[0])} -> {_shown(key, after[key][0])}")
                if (name, key) == STRAND and key in before:
                    print(f"{name}: {key} was {before[key][0]}, its test has passed: it takes the build's default "
                          f"again, {after[key][0]}")
                keys.add(key)
        files.append(dict(name=name, copies=[old.name, new.name],
                          shas=[_sha(path.read_bytes()) for path in (old, new)]))
    pending = out / f"{PLAN}.tmp"
    pending.write_text(json.dumps(dict(version=1, files=files, keys=sorted(keys)), indent=1) + "\n", encoding="utf-8")
    os.replace(pending, out / PLAN)


def _looked(root: Path, out: Path) -> list[tuple[Path, bytes, list[bytes]]]:
    """Each planned file's place, what it holds now, and what it held before and after. Refuses if one is in neither
    state."""
    try:
        files = json.loads((out / PLAN).read_text(encoding="utf-8"))["files"]
        states = [[(out / "config" / copy).read_bytes() for copy in file["copies"]] for file in files]
        bad = [f"the copy of {file['name']} isn't the planned one" for file, both in zip(files, states)
               if [_sha(raw) for raw in both] != file["shas"]]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused([f"no plan that can be read in {out} ({type(error).__name__})"]) from error
    places = [root / CONFIGS / file["name"] for file in files]
    now = [place.read_bytes() if place.is_file() else None for place in places]
    bad += [f"{file['name']} was edited since: it has to be as planned or as before, {file['copies'][1]} or "
            f"{file['copies'][0]} in {out / 'config'}. Keep your own version first: a later release may have "
            "changed it"
            for file, raw, both in zip(files, now, states) if raw not in both]
    if bad:
        raise Refused(bad)
    return list(zip(places, now, states))


def _state(out: Path) -> str:
    """Nothing in the folder of an older release, which may have been written all the same."""
    return path.read_text(encoding="utf-8") if (path := out / "config" / STATE).is_file() else ""


def _move(out: Path, files: list[tuple[Path, bytes, list[bytes]]], to: int, done: str) -> None:
    """Every planned file to its state before (0) or after (1)."""
    moved = [(place, both[to]) for place, raw, both in files if raw != both[to]]
    for number, (place, raw) in enumerate(moved):
        pending = out / "config" / f"{number}.pending"
        pending.write_bytes(raw)
        os.replace(pending, place)
        if place.read_bytes() != raw:
            raise Refused([f"{place.name} didn't read back as written"])
    print("\n".join(f"{done}: {place.name}" for place, _ in moved) or
          ("already written" if to else "nothing to take back"))


def ready(root: Path, out: Path, back: bool = False) -> None:
    """Refuses as `write` would, or `undo`, and changes nothing. It is asked while the servers still run."""
    if not back or _state(out) != "untouched":
        _looked(root, out)


def write(root: Path, out: Path) -> None:
    tell(f"put the planned configs in place below {root / CONFIGS}",
         "`undo` with the same folder: the files from before, byte for byte")
    try:
        files = _looked(root, out)
    except Refused:
        if (out / "config").is_dir() and not _state(out):
            (out / "config" / STATE).write_text("untouched", encoding="utf-8")
        raise
    (out / "config" / STATE).write_text("written", encoding="utf-8")
    _move(out, files, 1, "written")


def undo(root: Path, out: Path) -> None:
    """What was never written needs no way back, whatever somebody has made of the configs since."""
    tell(f"put the configs from before back below {root / CONFIGS}", "`write` with the same folder")
    if _state(out) == "untouched":
        return print("nothing to take back: none was written")
    _move(out, _looked(root, out), 0, "as before")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for does, about in ((plan, "on copies; changes no config"), (write, "the planned files"), (undo, "back to before")):
        command = commands.add_parser(does.__name__, help=about)
        command.set_defaults(does=does)
        for argument in ("root", "out", *(("settings",) if does is plan else ())):
            command.add_argument(f"--{argument}", required=True, type=Path)
        if does is plan:
            command.add_argument("--judged-rest", action="store_true",
                                 help="the judged sets' rest settings in place of live's; on the PM's word alone")
            command.add_argument("--strand-off", action="store_true",
                                 help="Strand's tactics switched off: their own test hasn't passed yet; else it has")
    args = parser.parse_args(argv)
    more = (args.settings, args.judged_rest, args.strand_off) if args.does is plan else ()
    return release.answer(args.does, args.root, args.out, *more)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
