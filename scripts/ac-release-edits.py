#!/usr/bin/env python3
"""The owner's uncommitted edits, set aside for a release and brought back byte for byte.

`aside` copies each edited file, checks the copies, and only then lets git stash clear the checkout. `back` writes from
the copies, never from the stash, since git may turn line ends round; the stash stays as a second copy. Both can be run
again after a kill, and neither writes over anything that isn't in the copies. The folder itself says whether its
copies came home whole: until then no other folder stands in for it."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ac_release_import", SCRIPTS / "ac-release-import.py")
release = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = release
spec.loader.exec_module(release)
Refused, tell, _git = release.Refused, release.tell, release._git

RECORD = "edits.json"
CONFLICTS = ("DD", "AU", "UD", "UA", "DU", "AA", "UU")


def _status(root: Path) -> dict[str, str]:
    """Each edited path with git's two letters for it."""
    said = _git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames")
    return {row[3:]: row[:2] for row in said.split("\0") if row}


def _sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _index(root: Path, path: str) -> str:
    """The path's row in the index, in the form that update-index takes; the one that removes it if there is none."""
    return _git(root, "--literal-pathspecs", "ls-files", "-s", "-z", "--", path).rstrip("\0") or f"0 {'0' * 40}\t{path}"


def _keep(out: Path, record: dict) -> None:
    pending = out / f"{RECORD}.tmp"
    with pending.open("w", encoding="utf-8") as file:
        json.dump(record, file, indent=1)
        file.flush()
        os.fsync(file.fileno())
    os.replace(pending, out / RECORD)


def state(out: Path) -> str | None:
    """`away`: the checkout may lack these edits. `home`: they came home whole once. None: nothing was cleared for them,
    since the record is written before that."""
    if not (out / RECORD).exists():
        return None
    return "home" if _read(out)["home"] else "away"


def changed(root: Path, out: Path) -> list[str]:
    """The files that aren't as they were set aside."""
    return [row["path"] for row in _read(out)["files"] if _sha(root / row["path"]) != row["sha"]]


def _linked(root: Path, file: Path) -> bool:
    """Whether it is a link, or git looked through one to find it."""
    parts = [file, *file.parents]
    return any(part.is_symlink() or part.is_junction() for part in parts[:parts.index(root)])


def _late(root: Path, out: Path, record: dict) -> list[str]:
    """What the stash holds otherwise than the copies do: it was saved behind the last look at them. Git keeps a file's
    bytes as they are or with plain line ends."""
    def held(commit):
        rows = _git(root, "ls-tree", "-r", "-z", commit).split("\0")
        return {row.split("\t", 1)[1]: row.split()[2] for row in rows if row}

    def ours(row):
        data = (out / row["copy"]).read_bytes()
        return [hashlib.sha1(b"blob %d\0" % len(form) + form).hexdigest()
                for form in (data, data.replace(b"\r\n", b"\n"))]
    head, stash = held(record["head"]), held(record["stash"])
    new = held(f"{record['stash']}^3") if _git(root, "rev-parse", f"{record['stash']}^@").count("\n") > 2 else {}
    files = {row["path"]: row for row in record["files"]}
    bad = []
    for path in sorted(files.keys() | new.keys() | {path for path in head.keys() | stash.keys()
                                                    if head.get(path) != stash.get(path)}):
        blob, row = new.get(path, stash.get(path)), files.get(path)
        if (blob is not None) if not row or row["sha"] is None else blob not in ours(row):
            bad.append(f"{path} was saved as git stash cleared the checkout: only stash {record['stash'][:9]} has it, "
                       f"git show {record['stash'][:9]}{'^3' * (path in new)}:{path}")
    return bad


def _unfit(root: Path, status: dict[str, str]) -> list[str]:
    """Edits that couldn't be brought back as they are, and those where the release itself will write."""
    bad = []
    for path, state in status.items():
        file = root / path
        why = ("in a conflict" if state in CONFLICTS else "added to the index by name alone" if state == " A" else
               "a link" if _linked(root, file) else "a repository of its own" if file.is_dir() else
               "in a folder that the release brings" if release._native(path) else None)
        bad += [f"{path}: {why}"] if why else []
    return bad


def aside(root: Path, out: Path) -> dict:
    status = _status(root)
    tell(f"copy {len(status)} edited files of {root} into {out}, then clear the checkout with git stash",
         "`back` with the same folder; the stash is a second copy")
    if (out / RECORD).exists():
        raise Refused([f"{out / RECORD} is there already: these edits need another folder"])
    if out.resolve().is_relative_to(root.resolve()) and subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", str(out.resolve() / RECORD)]).returncode:
        raise Refused([f"git would see the copies in {out}"])
    if bad := _unfit(root, status):
        raise Refused(bad)
    out.mkdir(parents=True, exist_ok=True)
    record = dict(version=1, head=release._commit(root, "HEAD"), stash=None, home=False, files=[])
    for number, (path, state) in enumerate(sorted(status.items())):
        file, row = root / path, dict(path=path, state=state, sha=None, index=None)
        if file.is_file():
            row.update(copy=f"{number:04d}", sha=_sha(file), mode=stat.S_IMODE(file.stat().st_mode))
            shutil.copyfile(file, out / row["copy"])
        if state[0] not in " ?":
            row["index"] = _index(root, path)
        record["files"].append(row)
    _keep(out, record)
    if _status(root) != status or not all(row["sha"] == _sha(root / row["path"]) for row in record["files"]):
        raise Refused(["somebody edits files right now; nothing is cleared"])
    _read(out)
    if status:
        _git(root, "stash", "push", "--quiet", "--include-untracked", "-m", f"ac-release: edits kept in {out.name}")
        record["stash"] = release._commit(root, "refs/stash")
        _keep(out, record)
        if left := _status(root):
            back(root, out)
            raise Refused([f"git stash left {', '.join(sorted(left)[:5])}; everything is back"])
        if late := _late(root, out, record):
            back(root, out)
            raise Refused([*late, "everything else is back, and there is what was there before it"])
    print(f"set aside: {len(status)} edited files, stash {(record['stash'] or 'none')[:9]}")
    return record


def _read(out: Path) -> dict:
    """The record, if each copy still is what was copied."""
    try:
        record = json.loads((out / RECORD).read_text(encoding="utf-8"))
        files = [(row["path"], row["state"], row["sha"], row["index"]) for row in record["files"]]
        if record["version"] != 1 or not release.COMMIT.fullmatch(record["head"]) or type(record["home"]) is not bool:
            raise ValueError("not in its form")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused([f"no edits that can be read in {out} ({type(error).__name__})"]) from error
    if bad := [row["path"] for row in record["files"] if row["sha"] and _sha(out / row["copy"]) != row["sha"]]:
        raise Refused([f"the copy of {path} isn't what was copied" for path in bad])
    return record


def _others(root: Path, record: dict, status: dict[str, str]) -> list[str]:
    """What bringing back would write over: work that is neither the checkout's own state nor the copies'."""
    ours = {row["path"]: row for row in record["files"]}
    bad = [f"{path} was edited since" for path, state in status.items()
           if path not in ours or _sha(root / path) != ours[path]["sha"]]
    changed = _git(root, "diff", "--no-renames", "--name-only", "-z", record["head"], "HEAD").split("\0")
    return bad + [f"the release changed {path}, which the owner edited" for path in changed if path in ours]


def back(root: Path, out: Path) -> None:
    record = _read(out)
    wanted = {row["path"]: row["state"] for row in record["files"]}
    tell(f"write the owner's {len(wanted)} edited files back into {root}", f"none needed: the copies stay in {out}, "
         f"and stash {(record['stash'] or 'none')[:9]} too")
    status = _status(root)
    if bad := _others(root, record, status):
        raise Refused([*bad, "nothing was written: with these moved out of the checkout, the same command goes on"])
    if status == wanted:
        _keep(out, dict(record, home=True))
        print("already back: each file is identical to its copy")
        return
    for row in record["files"]:
        file = root / row["path"]
        if row["sha"] is None:
            file.unlink(missing_ok=True)
        elif _sha(file) != row["sha"]:
            file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(out / row["copy"], out / "pending")
            os.chmod(out / "pending", row["mode"])
            os.replace(out / "pending", file)
    if rows := [row["index"] for row in record["files"] if row["index"]]:
        _git(root, "update-index", "-z", "--index-info", data="".join(f"{row}\0" for row in rows))
    bad = [f"{path} isn't as it was" for path in _status(root).items() ^ wanted.items()]
    bad += [f"{row['path']} differs from its copy" for row in record["files"] if _sha(root / row["path"]) != row["sha"]]
    if bad:
        raise Refused(bad)
    _keep(out, dict(record, home=True))
    print(f"back: {len(wanted)} edited files, each identical to its copy")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for does, about in ((aside, "out of the checkout, into a folder"), (back, "from that folder into the checkout")):
        command = commands.add_parser(does.__name__, help=about)
        command.set_defaults(does=does)
        for argument in ("root", "out"):
            command.add_argument(f"--{argument}", required=True, type=Path)
    args = parser.parse_args(argv)
    return release.answer(args.does, args.root, args.out)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
