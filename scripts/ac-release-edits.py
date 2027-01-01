#!/usr/bin/env python3
"""The owner's uncommitted edits, set aside for a release and brought back byte for byte.

`aside` copies each edited file, checks the copies, and only then lets git stash clear the checkout. `back` writes from
the copies, never from the stash, since git may turn line ends round; the stash stays as a second copy. Both can be run
again after a kill, and neither writes over anything that isn't in the copies. The folder itself says whether its
copies came home whole: until then no other folder stands in for it.

A mind release may change a file that the owner edited too. That is decided before it: `check` merges each one in a
scratch clone, runs the tests that name it there, and keeps the results; `aside --merge` takes them along, and `back`
then writes them if the checkout holds exactly that release. Without them it refuses such a file. For the way back from
such a release, `aside --undo` has `back` write the copies from before the merge. A conflict is never decided here."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

SCRIPTS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ac_release_import", SCRIPTS / "ac-release-import.py")
release = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = release
spec.loader.exec_module(release)
Refused, tell, _git = release.Refused, release.tell, release._git

RECORD, MERGE, FAILED = "edits.json", "merge.json", "failed.json"
COUNTS = re.compile(r"\d+ [a-z]+(?:, \d+ [a-z]+)* in [\d.]+s(?: \([\d:]+\))?")  # pytest's last line
SUITES = ("mind", "selfie", "voice", "picker")  # the folders with tests and an environment of their own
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


def _keep(out: Path, record: dict | list, name: str = RECORD) -> None:
    pending = out / f"{name}.tmp"
    with pending.open("w", encoding="utf-8") as file:
        json.dump(record, file, indent=1)
        file.flush()
        os.fsync(file.fileno())
    os.replace(pending, out / name)


def state(out: Path) -> str | None:
    """`away`: the checkout may lack these edits. `home`: they came home whole once. None: nothing was cleared for them,
    since the record is written before that."""
    if not (out / RECORD).exists():
        return None
    return "home" if _read(out)["home"] else "away"


def changed(root: Path, out: Path) -> list[str]:
    """The files that aren't as they were set aside, or as they were merged."""
    return [path for path, row in _wanted(root, _read(out)).items() if _sha(root / path) != row["sha"]]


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


def _hidden(root: Path, out: Path, name: str) -> None:
    if out.resolve().is_relative_to(root.resolve()) and subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", str(out.resolve() / name)]).returncode:
        raise Refused([f"git would see the copies in {out}"])


def _released(repo: Path, before: str, after: str) -> list[str]:
    return [path for path in _git(repo, "diff", "--no-renames", "--name-only", "-z", before, after).split("\0") if path]


def _blob(repo: Path, commit: str, path: str) -> bytes | None:
    row = _git(repo, "--literal-pathspecs", "ls-tree", "-z", commit, "--", path)
    return _git(repo, "cat-file", "blob", row.split()[2]).encode("utf-8", "surrogateescape") if row else None


def _merged(base: bytes | None, theirs: bytes | None, mine: bytes | None) -> bytes | None:
    """The owner's file on the release's, and the release's own if it brings the same text. ValueError says why there is
    no sure answer."""
    plain = mine and mine.replace(b"\r\n", b"\n")
    if plain == theirs:
        return theirs
    for text, why in ((mine, "the owner deleted it, and the release changed it"), (theirs, "the release deletes it"),
                      (base, "both added it, each otherwise")):
        if text is None:
            raise ValueError(why)
    if b"\0" in base + theirs + mine:
        raise ValueError("no text")
    ends = b"\r\n" if b"\r\n" in mine else b"\n"
    if mine.count(b"\n") != mine.count(ends):
        raise ValueError("its line ends are of both sorts")
    with tempfile.TemporaryDirectory(prefix="ac-release-merge-") as temporary:
        files = [Path(temporary) / name for name in ("release", "base", "owner")]
        for file, text in zip(files, (theirs, base, plain)):
            file.write_bytes(text)
        done = subprocess.run(["git", "merge-file", "-p", *map(str, files)], capture_output=True)
    if done.returncode:
        raise ValueError("a conflict" if 0 < done.returncode < 128 else "git merge-file failed")
    b, r, o, both = (Counter(text.split(b"\n")) for text in (base, theirs, plain, done.stdout))
    if (o - b, b - o, r - b, b - r) != (both - r, r - both, both - o, o - both):
        raise ValueError("the count of lines can't show that none was lost: both sides changed some alike")
    return done.stdout.replace(b"\n", ends)


def _named(tree: Path, path: str) -> list[str]:
    """The tests that name this file, as their own suite calls them; a test names itself."""
    top, _, name = path.partition("/")
    if top not in SUITES:
        return []
    file = Path(name)
    words = re.escape(file.name)
    if file.suffix == ".py":
        package, module = re.escape(file.parent.name), re.escape(file.stem)
        words = (rf"\b{package}[./]{module}\b|"
                 rf"\b{package}\s+import\s*(?:\([^)]*?|[^\n(]*?)(?<![\w.]){module}\b")
    return sorted(test.relative_to(tree / top).as_posix() for test in (tree / top / "tests").rglob("test_*.py")
                  if test == tree / path or re.search(words, test.read_text(encoding="utf-8", errors="replace")))


def _python(root: Path, top: str) -> Path:
    return root / top / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _short(test: str) -> str:
    """A test's name for the log: what it was given stands in brackets, and can be a text."""
    return test.partition("[")[0] + "[...]" * ("[" in test)


def _prove(root: Path, tree: Path, top: str, tests: list[str], known: list[str], out: Path) -> dict:
    """What these tests say on the merged tree. The environment's own package is the live checkout's, so the first
    question is which one they would read. `known` are failures that a person has read. What a test says can hold a
    prompt or a persona, so the log gets only short names and counts. The exact names, which `known` needs, are from
    pytest's own list of failures and go into `out`."""
    python, package = _python(root, top), f"leeroy_{top}"
    if not python.exists():
        raise Refused([f"{python} is missing, so the tests of {top} can't run"])
    asked = subprocess.run([python, "-c", f"import {package}; print({package}.__file__)"], cwd=tree / top,
                           capture_output=True, text=True)
    if asked.returncode or not Path(asked.stdout.strip()).resolve().is_relative_to(tree.resolve()):
        where = asked.stdout.strip() or (asked.stderr.strip().splitlines() or ["nowhere"])[-1].partition(":")[0]
        raise Refused([f"{package} is not from the merged tree: {where}"])
    print(f"  {len(tests)} test files of {top} on the merged tree: {' '.join(tests)}", flush=True)
    cache = tree.parent / f"cache-{top}"
    done = subprocess.run([python, "-B", "-m", "pytest", "-q", "--color=no", "--maxfail=0", "-o", f"cache_dir={cache}",
                           *tests], cwd=tree / top, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env={key: value for key, value in os.environ.items() if key != "PYTEST_ADDOPTS"})
    last = (done.stdout.decode("utf-8", "replace").strip().splitlines() or [""])[-1]
    said = last if COUNTS.fullmatch(last) else None
    kept = cache / "v/cache/lastfailed"
    failed = list(json.loads(kept.read_text(encoding="utf-8"))) if kept.is_file() else []
    left, met = [test for test in failed if test not in known], [test for test in failed if test in known]
    if left or not said or done.returncode and not (done.returncode == 1 and met):
        if left:
            out.mkdir(parents=True, exist_ok=True)
            _keep(out, left, FAILED)
        raise Refused([*(f"{_short(test)} fails" for test in left),
                       *([f"their exact names, for --known, are in {out / FAILED}"] if left else []),
                       f"the tests of {top} fail on the merged tree: {said or f'no count, exit {done.returncode}'}"])
    return dict(files=tests, said=said, known=met)


def _count(before: bytes | None, after: bytes | None) -> str:
    old, new = (Counter((text or b"").replace(b"\r\n", b"\n").split(b"\n")) for text in (before, after))
    return f"+{(new - old).total()} -{(old - new).total()}"


def check(root: Path, onto: Path, out: Path, known: list[str] = []) -> None:
    tell(f"merge the edits of {root} that meet the release in {onto}, and run the tests that name them, in a scratch "
         f"clone; the results go into {out}", "none needed: neither the checkout nor the clone changes")
    if (out / MERGE).exists():
        raise Refused([f"{out / MERGE} is there already: another check needs another folder"])
    _hidden(root, out, MERGE)
    if (temporary := Path(tempfile.gettempdir()).resolve()).is_relative_to(root.resolve()):
        raise Refused([f"the temporary folder {temporary} is inside the checkout, where tests refuse to write: set TMP "
                       "and TEMP to another"])
    status, live, target = _status(root), release._commit(root, "HEAD"), release._commit(onto, "HEAD")
    if bad := _unfit(root, status):
        raise Refused(bad)
    if subprocess.run(["git", "-C", str(onto), "merge-base", "--is-ancestor", live, target],
                      capture_output=True).returncode:
        raise Refused([f"{onto} isn't on top of live's {live[:9]}"])
    plan = dict(version=1, live=live, tree=release._tree(onto, target), released=_released(onto, live, target),
                files=[], unnamed=[], tests={})
    texts, bad = {}, []
    for path in sorted(status.keys() & set(plan["released"])):
        file, base, theirs = root / path, _blob(onto, live, path), _blob(onto, target, path)
        mine = file.read_bytes() if file.is_file() else None
        try:
            if status[path][0] not in " ?":
                raise ValueError("a part of it is in the index")
            texts[path] = merged = _merged(base, theirs, mine)
        except ValueError as error:
            bad.append(f"{path}: {error}")
            continue
        same = merged == theirs  # no edit any more: the file is the release's, and nobody writes it
        row = dict(path=path, state="" if same else " M", was=status[path], sha=None, index=None,
                   owner=None if mine is None else hashlib.sha256(mine).hexdigest())  # of what was merged, not of now
        if merged is not None and not same:
            row.update(copy=f"{len(plan['files']):04d}", sha=hashlib.sha256(merged).hexdigest(),
                       mode=stat.S_IMODE(file.stat().st_mode))
        plan["files"].append(row)
        print(f"  {path}: owner {_count(base, mine)}, release {_count(base, theirs)}"
              + (", and the release brings the same" if same else ""))
    if bad:
        raise Refused([*bad, "a person merges these, in a commit or in the checkout, before the release"])
    with tempfile.TemporaryDirectory(prefix="ac-release-merge-") as temporary:
        tree, tests = Path(temporary) / "checkout", {}
        release._scratch(onto, tree)
        _git(tree, "checkout", "--quiet", "--detach", target)
        for path in status:
            text = texts[path] if path in texts else (root / path).read_bytes() if (root / path).is_file() else None
            if text is None:
                (tree / path).unlink(missing_ok=True)
            else:
                (tree / path).parent.mkdir(parents=True, exist_ok=True)
                (tree / path).write_bytes(text)
        for path in texts:
            if named := _named(tree, path):
                tests.setdefault(path.partition("/")[0], set()).update(named)
            else:
                plan["unnamed"].append(path)
        for top, files in tests.items():
            plan["tests"][top] = _prove(root, tree, top, sorted(files), known, out)
        met = [test for ran in plan["tests"].values() for test in ran["known"]]
        if bad := [f"{_short(test)} doesn't fail, so it needs no --known" for test in known if test not in met]:
            raise Refused(bad)
    out.mkdir(parents=True, exist_ok=True)
    for row in plan["files"]:
        if row["sha"]:
            (out / row["copy"]).write_bytes(texts[row["path"]])
    _keep(out, plan, MERGE)
    (out / FAILED).unlink(missing_ok=True)
    _tell_tests(plan)
    print(f"checked: {len(texts)} of {len(status)} edited files meet the release, and each has one answer")


def _tell_tests(plan: dict) -> None:
    for top, ran in plan["tests"].items():
        print(f"  tests of {top} on the merged tree: {ran['said']}")
        for test in ran["known"]:
            print(f"  fails, and that is known: {_short(test)}")
    for path in plan["unnamed"]:
        print(f"  no test names {path}: read it yourself")


def _checked(root: Path, status: dict[str, str], folder: Path) -> tuple[str, list[dict]]:
    """The tree of the checked release, and how each merged file is to come home to it."""
    try:
        plan = json.loads((folder / MERGE).read_text(encoding="utf-8"))
        files = {row["path"]: row for row in plan["files"]}
        if plan["version"] != 1 or any(row["sha"] and not row["copy"] or type(row["was"]) is not str
                                       for row in files.values()):
            raise ValueError("not in its form")
        ran = {path: path in plan["unnamed"] or plan["tests"].get(path.partition("/")[0], {}).get("said")
               for path in files}
        live, tree, released = plan["live"], plan["tree"], set(plan["released"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise Refused([f"no plan that can be read in {folder} ({type(error).__name__})"]) from error
    if live != release._commit(root, "HEAD"):
        raise Refused([f"live has moved since the check: it was at {live[:9]}"])
    bad = [f"{path} was edited since the check" for path in sorted(files.keys() | status.keys() & released)
           if path not in files or _sha(root / path) != files[path]["owner"] or status.get(path) != files[path]["was"]]
    bad += [f"no test ran on the merged tree for {path}" for path, said in ran.items() if not said]
    bad += [f"the copy of {path} isn't what was merged" for path, row in files.items()
            if row["sha"] and _sha(folder / row["copy"]) != row["sha"]]
    if bad:
        raise Refused(bad)
    _tell_tests(plan)
    return tree, list(files.values())


def _undone(root: Path, status: dict[str, str], folder: Path) -> tuple[str, list[dict]]:
    """The tree from before the release, and how each merged file was then. Whoever edited one since has lines in it
    that the first copy lacks."""
    record = _read(folder)
    if not (onto := record.get("onto")):
        raise Refused([f"nothing was merged from {folder}: set the edits aside without it"])
    if release._tree(root, "HEAD") != onto["tree"]:
        raise Refused([f"the checkout doesn't hold the release that {folder} was merged onto"])
    first, files = {row["path"]: row for row in record["files"]}, {row["path"]: row for row in onto["files"]}
    bad = [f"{path} was edited since it was merged, and {folder} lacks that" for path, row in files.items()
           if status.get(path, "") != row["state"] or row["state"] and _sha(root / path) != row["sha"]]
    bad += [f"{path} was edited since the release, which changed it too"
            for path in _released(root, record["head"], "HEAD") if path in status and path not in files]
    if bad:
        raise Refused(bad)
    return release._tree(root, record["head"]), [first[path] for path in files]


def aside(root: Path, out: Path, merge: Path | None = None, undo: Path | None = None) -> dict:
    status = _status(root)
    tell(f"copy {len(status)} edited files of {root} into {out}, then clear the checkout with git stash",
         "`back` with the same folder; the stash is a second copy")
    if (out / RECORD).exists():
        raise Refused([f"{out / RECORD} is there already: these edits need another folder"])
    _hidden(root, out, RECORD)
    if bad := _unfit(root, status):
        raise Refused(bad)
    tree, met = (_checked(root, status, merge) if merge else _undone(root, status, undo) if undo else (None, []))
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
    if tree:
        record["onto"] = dict(tree=tree, files=[])
        for row in met:
            row = {key: row.get(key) for key in ("path", "state", "sha", "index", "copy", "mode")}
            if row["sha"]:
                shutil.copyfile((merge or undo) / row["copy"], out / f"{row['copy']}.onto")
                row["copy"] += ".onto"
            record["onto"]["files"].append(row)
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
        rows = record["files"] + (record["onto"]["files"] if "onto" in record else [])
        files = [(row["path"], row["state"], row["sha"], row["index"]) for row in rows]
        if record["version"] != 1 or not release.COMMIT.fullmatch(record["head"]) or type(record["home"]) is not bool:
            raise ValueError("not in its form")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused([f"no edits that can be read in {out} ({type(error).__name__})"]) from error
    if bad := [row["path"] for row in rows if row["sha"] and _sha(out / row["copy"]) != row["sha"]]:
        raise Refused([f"the copy of {path} isn't what was copied" for path in bad])
    return record


def _onto(root: Path, record: dict) -> dict[str, dict]:
    """The files that come home otherwise than they were set aside, if the checkout is at the tree that this is for."""
    onto = record.get("onto")
    if not onto or release._commit(root, "HEAD") == record["head"] or release._tree(root, "HEAD") != onto["tree"]:
        return {}
    return {row["path"]: row for row in onto["files"]}


def _wanted(root: Path, record: dict) -> dict[str, dict]:
    """What comes home. An edit that the release brings itself doesn't: git would call other line ends an edit."""
    rows = {row["path"]: row for row in record["files"]} | _onto(root, record)
    return {path: row for path, row in rows.items() if row["state"]}


def _others(root: Path, record: dict, status: dict[str, str]) -> list[str]:
    """What bringing back would write over: work that is neither the checkout's own state nor what comes home."""
    ours, met = _wanted(root, record), _onto(root, record)
    bad = [f"{path} was edited since" for path, state in status.items()
           if path not in ours or _sha(root / path) != ours[path]["sha"]]
    return bad + [f"the release changed {path}, which the owner edited"
                  for path in _released(root, record["head"], "HEAD") if path in ours and path not in met]


def back(root: Path, out: Path) -> None:
    record = _read(out)
    rows, met = _wanted(root, record), _onto(root, record)
    wanted = {path: row["state"] for path, row in rows.items()}
    tell(f"write the owner's {len(wanted)} edited files back into {root}", f"none needed: the copies stay in {out}, "
         f"and stash {(record['stash'] or 'none')[:9]} too")
    status = _status(root)
    if bad := _others(root, record, status):
        raise Refused([*bad, "nothing was written: with these moved out of the checkout, the same command goes on"])
    if status == wanted:
        _keep(out, dict(record, home=True))
        print("already back: each file is identical to its copy")
        return
    for row in rows.values():
        file = root / row["path"]
        if row["sha"] is None:
            file.unlink(missing_ok=True)
        elif _sha(file) != row["sha"]:
            file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(out / row["copy"], out / "pending")
            os.chmod(out / "pending", row["mode"])
            os.replace(out / "pending", file)
    if index := [row["index"] for row in rows.values() if row["index"]]:
        _git(root, "update-index", "-z", "--index-info", data="".join(f"{row}\0" for row in index))
    bad = [f"{path} isn't as it was" for path in _status(root).items() ^ wanted.items()]
    bad += [f"{row['path']} differs from its copy" for row in rows.values() if _sha(root / row["path"]) != row["sha"]]
    if bad:
        raise Refused(bad)
    _keep(out, dict(record, home=True))
    print(f"back: {len(wanted)} edited files, each identical to its copy"
          + (f"; {len(met)} files differ from what was set aside, as agreed for this commit" if met else ""))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for does, about, wanted in (
            (check, "merge what the release changes too, in a scratch clone", ("onto",)),
            (aside, "out of the checkout, into a folder", ()), (back, "from that folder into the checkout", ())):
        command = commands.add_parser(does.__name__, help=about)
        command.set_defaults(does=does)
        for argument in ("root", *wanted, "out"):
            command.add_argument(f"--{argument}", required=True, type=Path)
        if does is check:
            command.add_argument("--known", action="append", default=[], metavar="TEST",
                                 help="a test that fails there, by pytest's name, for a reason somebody has read")
        if does is aside:
            either = command.add_mutually_exclusive_group()
            either.add_argument("--merge", type=Path, help="the folder of a check: its results come home")
            either.add_argument("--undo", type=Path, help="the folder that was merged: its copies come home")
    args = vars(parser.parse_args(argv))
    args.pop("command")
    return release.answer(args.pop("does"), *args.values())


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
