#!/usr/bin/env python3
"""The native tree of a judged dungeon's build, brought onto the live release branch as one commit.

`rehearse` does it in a scratch clone and notes what came of it, `import` does the same on the branch and only if it is
the same, and `undo` takes it back. ac-release.sh itself stays as it is: it gets a merge that the import already holds,
skips it, and goes on because patches are missing. Each command says what it will do, and the way back, before it does
it."""
from __future__ import annotations

import argparse
from collections import Counter
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ac_release_native", SCRIPTS / "ac-release-native.py")
native = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = native
spec.loader.exec_module(native)
Refused = native.Refused

FOLDERS = ("modules/mod-leeroy", *(f"patches/{module}" for module in native.IMPORTED))
VERIFY = ".github/workflows/verify.yml"  # where a commit pins the bases that its series were checked on
PIN = "VERIFY_UPSTREAM_{}_REF"
RECORD, JOURNAL = "import.json", "modules.json"


def tell(what: str, back: str) -> None:
    print(f"WILL: {what}\nWAY BACK: {back}", flush=True)


def _git(repo: Path, *args: str, data: str | None = None, index: Path | None = None) -> str:
    """What git said; refused with its last word if it failed. Odd bytes in a file's name survive both ways."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true")
    if index:
        env["GIT_INDEX_FILE"] = str(index)
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=env,
                          input=None if data is None else data.encode("utf-8", "surrogateescape"))
    if done.returncode:
        why = (done.stderr.decode("utf-8", "replace").strip().splitlines() or ["no word"])[-1]
        raise Refused([f"git {args[0]}: {why}"])
    return done.stdout.decode("utf-8", "surrogateescape")


def _commit(repo: Path, revision: str) -> str:
    return _git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").strip()


def _tree(repo: Path, revision: str) -> str:
    return _git(repo, "rev-parse", "--verify", f"{revision}^{{tree}}").strip()


def _branch(repo: Path) -> str:
    return _git(repo, "symbolic-ref", "--short", "HEAD").strip()


def _clean(repo: Path) -> None:
    """Refused, with some of the names, if a tracked file is changed or a new one lies there."""
    if said := [row for row in _git(repo, "status", "--porcelain", "-z", "--untracked-files=all").split("\0") if row]:
        raise Refused([f"the checkout isn't clean: {', '.join(row[3:] for row in said[:5])}"
                       + (f" and {len(said) - 5} more" if len(said) > 5 else "")])


def _native(name: str) -> bool:
    return name.startswith(tuple(f"{folder}/" for folder in FOLDERS))


def _write(repo: Path, live: str, build: str) -> str:
    """The import as a commit on `live`, in the repository alone: no branch, no index and no file changes. It holds the
    build's four folders, and live's own version of everything else."""
    def rows(commit, *paths):
        return [row for row in _git(repo, "ls-tree", "-r", "-z", commit, "--", *paths).split("\0") if row]
    brought = rows(build, *FOLDERS)
    names = [row.split("\t", 1)[1] for row in brought]
    if lacks := [folder for folder in FOLDERS if not any(name.startswith(f"{folder}/") for name in names)]:
        raise Refused([f"the build has no {folder}" for folder in lacks])
    kept = [row for row in rows(live) if not _native(row.split("\t", 1)[1])]
    with tempfile.TemporaryDirectory(prefix="ac-release-index-") as temporary:
        index = Path(temporary) / "index"
        _git(repo, "update-index", "-z", "--index-info", data="".join(f"{row}\0" for row in kept + brought),
             index=index)
        tree = _git(repo, "write-tree", index=index).strip()
    if tree == _tree(repo, live):
        raise Refused(["nothing to bring: live has the build's four folders already"])
    message = f"Import the native tree of {build[:9]}\n\nThe judged build's own, for ac-release.sh --native:\n"
    return _git(repo, "commit-tree", tree, "-p", live, "-m", message + "\n".join(FOLDERS)).strip()


def _bases(root: Path, build: str, core: str) -> list[str]:
    """Why live's core and modules don't stand where the build's did. `core`: the commit that the sets' report names."""
    checkout, bad = root / "azerothcore-wotlk", []
    if (at := _commit(checkout, "HEAD")) != core:
        bad.append(f"core: live is at {at[:8]}, the judged build ran on {core[:8]}")
    pins = _git(root, "show", f"{build}:{VERIFY}")
    for module in native.IMPORTED:
        name = PIN.format(module.removeprefix("mod-").replace("-", "_").upper())
        found = set(re.findall(rf"^\s*{name}: ([0-9a-f]{{40}})\s*$", pins, re.M))
        if len(found) != 1:
            bad.append(f"the build names no base for {module} in {VERIFY}")
            continue
        repo = checkout / "modules" / module
        upstream = _git(repo, "for-each-ref", "--format=%(refname)", "refs/remotes/origin/HEAD",
                        "refs/remotes/origin/master", "refs/remotes/origin/main").split()
        base = _git(repo, "merge-base", "HEAD", upstream[0]).strip() if upstream else "none"
        if {base} != found:
            bad.append(f"{module}: live stands on {base[:8]}, the build's series on {found.pop()[:8]}")
    return bad


def _helper(root: Path, name: str, *args: str) -> None:
    """One of the helpers that ac-release.sh will use: live's own copy."""
    done = subprocess.run([sys.executable, "-B", str(root / "scripts" / name), *args], capture_output=True)
    if done.returncode:
        why = (done.stderr.decode("utf-8", "replace").strip().splitlines() or ["no word"])[-1]
        raise Refused([f"{name}: {why.removeprefix('FAIL: ')}"])


def _merge(root: Path, clone: Path, live: str, build: str, plan: Path) -> str:
    """The commit to name to ac-release.sh: main's newest one up to the build that changes the four folders alone, so
    that it is allowed there, and that it finds already on the branch."""
    main = _commit(root, native.MAIN)
    for commit in _git(root, "rev-list", "--first-parent", f"{live}..{build}").split():
        names = _git(root, "diff-tree", "-r", "--no-renames", "--no-commit-id", "--name-only", "-z", f"{commit}^1",
                     commit).split("\0")[:-1]
        if names and all(map(_native, names)):
            _helper(root, "ac-release-git.py", "plan", str(clone), main, str(plan), "0", commit)
            if not json.loads(plan.read_text(encoding="utf-8"))["commits"][0]["changed"]:
                return commit
    raise Refused(["no merge up to the build that ac-release.sh would take and find already on the branch"])


def rehearse(root: Path, out: Path, build: str, core: str) -> dict:
    """The import in a clone, with the merge to name to ac-release.sh, the patches that would go into each module and
    the tree that each module has afterwards. The checkout may hold the owner's edits; they aren't in it."""
    tell(f"rehearse the import of {build[:9]} in a scratch clone of {root} and delete the clone; the notes go into "
         f"{out}", "none needed: nothing in the checkout or in a module changes")
    if (out / RECORD).exists():
        raise Refused([f"{out / RECORD} is there already: another rehearsal needs another folder"])
    live, branch = _commit(root, "HEAD"), _branch(root)
    if not native._on_main_line(root, build):
        raise Refused([f"{build[:9]} is not on origin/main's first-parent line"])
    if bad := _bases(root, build, core):
        raise Refused(bad)
    with tempfile.TemporaryDirectory(prefix="ac-release-rehearsal-") as temporary:
        clone, journal = Path(temporary) / "checkout", Path(temporary) / JOURNAL
        _git(root, "clone", "--quiet", "--shared", "--no-checkout", str(root), str(clone))
        for key, value in (("user.name", "Release rehearsal"), ("user.email", "release@example.invalid"),
                           ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
            _git(clone, "config", key, value)
        _git(clone, "checkout", "--quiet", branch)
        _git(clone, "merge", "--quiet", "--ff-only", _write(clone, live, build))
        _helper(root, "ac-release-patches.py", "prepare", str(root / "azerothcore-wotlk/modules"),
                str(clone / "patches"), str(journal))
        patches = native.check_journal(clone, journal, build, live)
        planned = {module["name"]: module for module in json.loads(journal.read_text(encoding="utf-8"))["modules"]}
        record = dict(version=1, branch=branch, live=live, build=build, tree=_tree(clone, "HEAD"),
                      merge=_merge(root, clone, live, build, Path(temporary) / "plan.json"), patches=patches,
                      modules={name: planned[name]["patches"][-1]["tree"] if patches[name]
                               else _tree(Path(planned[name]["path"]), planned[name]["head"]) for name in patches})
        changed = _git(clone, "diff", "--no-renames", "--name-status", "-z", live, "HEAD").split("\0")[:-1]
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(journal, out / JOURNAL)
    pending = out / f"{RECORD}.tmp"
    pending.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.replace(pending, out / RECORD)
    count = Counter((folder, how) for how, name in zip(changed[::2], changed[1::2]) for folder in FOLDERS
                    if name.startswith(f"{folder}/"))
    for folder in FOLDERS:
        print(f"{folder}: " + ", ".join(f"{count[folder, how]} {word}" for how, word in
                                        (("A", "added"), ("M", "changed"), ("D", "deleted"))))
    for module, names in patches.items():
        print(f"{module}: {len(names)} patch(es) would go in{': ' if names else ''}{', '.join(names)}")
    print(f"for ac-release.sh --native: {record['merge']}")
    return record


def _rehearsed(out: Path) -> dict:
    try:
        record = json.loads((out / RECORD).read_text(encoding="utf-8"))
        if record["version"] != 1 or not all(native.COMMIT.fullmatch(record[key]) for key in ("live", "build", "tree")):
            raise ValueError("not in its form")
        return dict(record, branch=str(record["branch"]))
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused([f"no rehearsal that can be read in {out} ({type(error).__name__})"]) from error


def _moved(root: Path, record: dict) -> Refused:
    return Refused([f"the branch has moved since the rehearsal: {record['branch']} was at {record['live'][:9]}, the "
                    f"checkout is at {_commit(root, 'HEAD')[:9]}"])


def bring(root: Path, out: Path) -> str:
    """The rehearsed import on the branch itself."""
    record = _rehearsed(out)
    tell(f"put one commit onto {record['branch']} in {root}: the four native folders of {record['build'][:9]}, "
         "everything else as it is", "`undo` with the same folder: git revert of that commit")
    if _commit(root, "HEAD") != record["live"] or _branch(root) != record["branch"]:
        raise _moved(root, record)
    _clean(root)
    commit = _write(root, record["live"], record["build"])
    if _tree(root, commit) != record["tree"]:
        raise Refused(["the import comes to another tree than its rehearsal; nothing changed"])
    _git(root, "merge", "--quiet", "--ff-only", commit)
    _clean(root)
    print(f"imported: {commit}")
    return commit


def take_back(root: Path, out: Path) -> str | None:
    """Live's tree as it was before the import, by a commit of its own. Nothing where the import isn't there."""
    record = _rehearsed(out)
    tell(f"take the import of {record['build'][:9]} back from {record['branch']} in {root}, if it is there: git revert",
         "a new rehearsal and import")
    _clean(root)
    if _tree(root, "HEAD") == _tree(root, record["live"]):
        print("nothing to take back: the checkout has the tree from before the import")
        return None
    parents = _git(root, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
    if parents != [record["live"]] or _tree(root, "HEAD") != record["tree"]:
        raise _moved(root, record)
    _git(root, "revert", "--no-edit", "HEAD")
    if _tree(root, "HEAD") != _tree(root, record["live"]):
        raise Refused(["the revert left another tree than the one from before the import"])
    _clean(root)
    print(f"taken back: {_commit(root, 'HEAD')}")
    return _commit(root, "HEAD")


def answer(does, *args) -> int:
    """A command's exit code: 0, or 1 with each reason for refusing on a line of its own."""
    try:
        does(*args)
    except (Refused, OSError, ValueError) as error:
        for reason in getattr(error, "reasons", [f"{type(error).__name__}: {error}"]):
            print(f"REFUSED: {reason}")
        return 1
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, does, about, wanted in (
            ("rehearse", rehearse, "in a scratch clone; changes nothing", ("build", "core")),
            ("import", bring, "the rehearsed import, on the release branch", ()),
            ("undo", take_back, "the import back", ())):
        command = commands.add_parser(name, help=about)
        command.set_defaults(does=does, wanted=wanted)
        for argument in ("root", "out", *wanted):
            command.add_argument(f"--{argument}", required=True)
    args = parser.parse_args(argv)
    return answer(args.does, Path(args.root), Path(args.out), *(getattr(args, name) for name in args.wanted))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
