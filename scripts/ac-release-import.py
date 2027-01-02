#!/usr/bin/env python3
"""The native tree of a judged dungeon's build, brought onto the live release branch as one commit.

`rehearse` does it in scratch clones and notes what came of it, `import` does the same on the branch and only if it is
the same, and `undo` takes it back. Both refuse native code on live that the judged build doesn't have: no set has
played it. ac-release.sh gets a merge that the import already holds, skips it, and goes on because patches are missing,
or because `--build` tells it to. Each command says what it will do, and the way back, before it does it."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from release_checks import numbers  # noqa: E402
from release_checks.approvals import Refused  # noqa: E402
from release_checks.sets import COMMIT, MAIN, _on_main_line  # noqa: E402

FOLDERS = ("modules/mod-leeroy", *(f"patches/{module}" for module in numbers.IMPORTED))
CORE = "azerothcore-wotlk"
VERIFY, COMPILE = ".github/workflows/verify.yml", ".github/workflows/build.yml"
OLLAMA = "mod-ollama-chat"  # the series of ours that no release brings
PINS = {module: (VERIFY, f"VERIFY_UPSTREAM_{module.removeprefix('mod-').replace('-', '_').upper()}_REF")
        for module in numbers.IMPORTED} | {OLLAMA: (COMPILE, "OLLAMA_SHA")}  # where a commit pins its series' bases
OTHERS = ("mod-ah-bot-plus", "mod-bg-slaveryvalley", "mod-transmog")  # on live without a series of ours
UNPLAYED = ("mod-individual-progression", OLLAMA)  # no test world has them
RECORD, JOURNAL = "import.json", "modules.json"


def tell(what: str, back: str) -> None:
    print(f"WILL: {what}\nWAY BACK: {back}", flush=True)


def _git(repo: Path, *args: str, data: str | None = None, index: Path | None = None) -> str:
    """What git said; refused with its last word if it failed. Odd bytes in a file's name survive both ways."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true", GIT_OPTIONAL_LOCKS="0")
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


def _names(repo: Path, *args: str) -> list[str]:
    return [name for name in _git(repo, *args).split("\0") if name]


def _some(names: list[str]) -> str:
    return ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")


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
    checkout, bad = root / CORE, []
    if (at := _commit(checkout, "HEAD")) != core:
        bad.append(f"core: live is at {at[:8]}, the judged build ran on {core[:8]}")
    for module, (file, name) in PINS.items():
        found = set(re.findall(rf"^[ \t]*{name}:[ \t]*(.*?)[ \t\r]*$", _git(root, "show", f"{build}:{file}"), re.M))
        if len(found) != 1 or not all(map(COMMIT.fullmatch, found)):
            bad.append(f"the build names no base for {module} in {file}")
        elif {base := _base(checkout / "modules" / module)} != found:
            bad.append(f"{module}: live stands on {base[:8]}, the build's series on {found.pop()[:8]}")
    return bad


def _base(repo: Path) -> str:
    """Where a module's own commits begin."""
    upstream = _git(repo, "for-each-ref", "--format=%(refname)", "refs/remotes/origin/HEAD",
                    "refs/remotes/origin/master", "refs/remotes/origin/main").split()
    return _git(repo, "merge-base", "HEAD", upstream[0]).strip() if upstream else "none"


def _loose(root: Path) -> list[str]:
    """What the server's build would take although no commit holds it, ignored or not. ac-release-patches.py itself
    refuses an edit in a module that gets patches, and the owner's in mod-leeroy are set aside before the build."""
    core, bad = root / CORE, []
    status = ("status", "--porcelain", "-z", "--no-renames")
    rows = _names(core, *status, "--untracked-files=all")
    takes = {"core": _names(core, "ls-files", "--others", "-z", "--", "src", "deps", "conf/config.cmake")}
    known = {"mod-leeroy", *PINS, *OTHERS, *(name.split("/")[1] for name in _names(core, "ls-files", "-z", "modules"))}
    takes["core"] += [f"modules/{path.name}" for path in sorted((core / "modules").iterdir()) if path.name not in known]
    own = ("-z", "--", "src", "deps", ":(glob)*.cmake")
    for module in PINS:
        takes[module] = _names(core / "modules" / module, "ls-files", "--others", *own)
    takes["mod-leeroy"] = _names(root / "modules/mod-leeroy", "ls-files", "--others", "--ignored", "--exclude-standard",
                                 *own)
    for name, changed in (("core", [row[3:] for row in rows if row[:2] != "??"]),
                          (OLLAMA, [row[3:] for row in _names(core / "modules" / OLLAMA, *status, "-uno")])):
        if changed:
            bad.append(f"{name}: changed and not committed: {_some(changed)}")
    bad += [f"{name}: not committed, and the build would take it: {_some(files)}" for name, files in takes.items()
            if files]
    if idle := [row[3:] for row in rows if row[:2] == "??" and row[3:] not in takes["core"]
                and not row[3:].startswith("modules/")]:
        print(f"in the core and not committed, where no build takes it: {_some(idle)}")
    return bad


def untested(root: Path) -> str:
    """Live's modules of which the judged sets say nothing, for a yes to name."""
    there = [name for name in OTHERS if (root / CORE / "modules" / name).is_dir()]
    return "not part of the tested build: " + "; ".join(
        [f"{', '.join(there)} (nothing to compare {'them' if len(there) > 1 else 'it'} with)"] * bool(there)
        + [f"{', '.join(UNPLAYED)} (as the build has them, but its test world has neither)"])


def _scratch(repo: Path, clone: Path) -> None:
    """A clone that only reads the repository, and whose commits need nothing of this machine's own settings."""
    _git(repo, "clone", "--quiet", "--shared", "--no-checkout", "-c", "user.name=Release rehearsal",
         "-c", "user.email=release@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
         str(repo), str(clone))


def _differ(root: Path, scratch: Path, build: str, planned: dict, trees: dict[str, str]) -> list[str]:
    """Which files of our modules wouldn't be the tested build's after the release. The build's are its bases with its
    whole series, as the dojo makes them. Live's are `trees`, and a commit beside the series is in them."""
    bad = []
    for module, tree in trees.items():
        repo, clone = root / CORE / "modules" / module, scratch / module
        if not (series := numbers._series(root, build, module)):
            bad.append(f"{module}: no series in {build[:8]}")
            continue
        _scratch(repo, clone)
        _git(clone, "checkout", "--quiet", "--detach", base := _base(repo))
        try:
            _git(clone, "am", "--quiet", "--no-3way",
                 data="".join(_git(root, "cat-file", "blob", blob) for blob in series))
        except Refused:
            went = int(_git(clone, "rev-list", "--count", f"{base}..HEAD"))
            bad.append(f"{module}: the build's series doesn't go onto its base: {[*series.values()][went]} fails")
            continue
        if _tree(clone, "HEAD") == tree:
            continue
        tested = _commit(clone, "HEAD")
        _git(clone, "checkout", "--quiet", "--detach", _commit(repo, "HEAD"))
        for patch in planned[module]["patches"] if module in planned else ():
            _git(clone, "am", "--quiet", "--no-3way",
                 data=base64.b64decode(patch["data"]).decode("utf-8", "surrogateescape"))
        names = _names(clone, "diff", "--no-renames", "--name-only", "-z", tested, "HEAD")
        count = f"{len(names)} files aren't" if len(names) > 1 else "1 file isn't"
        bad.append(f"{module}: after the release {count} the tested build's: {_some(names)}")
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
    main = _commit(root, MAIN)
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
    tell(f"rehearse the import of {build[:9]} in scratch clones of {root} and its modules and delete them; the notes "
         f"go into {out}", "none needed: nothing in the checkout or in a module changes")
    if (out / RECORD).exists():
        raise Refused([f"{out / RECORD} is there already: another rehearsal needs another folder"])
    live, branch = _commit(root, "HEAD"), _branch(root)
    if not _on_main_line(root, build):
        raise Refused([f"{build[:9]} is not on origin/main's first-parent line"])
    if bad := _bases(root, build, core) + _loose(root):
        raise Refused(bad)
    with tempfile.TemporaryDirectory(prefix="ac-release-rehearsal-") as temporary:
        clone, journal = Path(temporary) / "checkout", Path(temporary) / JOURNAL
        _scratch(root, clone)
        _git(clone, "checkout", "--quiet", branch)
        _git(clone, "merge", "--quiet", "--ff-only", _write(clone, live, build))
        _helper(root, "ac-release-patches.py", "prepare", str(root / CORE / "modules"),
                str(clone / "patches"), str(journal))
        patches = numbers.check_journal(clone, journal, build, live)
        planned = {module["name"]: module for module in json.loads(journal.read_text(encoding="utf-8"))["modules"]}
        trees = {name: planned[name]["patches"][-1]["tree"] if patches[name]
                 else _tree(Path(planned[name]["path"]), planned[name]["head"]) for name in patches}
        trees[OLLAMA] = _tree(root / CORE / "modules" / OLLAMA, "HEAD")
        if bad := _differ(root, Path(temporary), build, planned, trees):
            raise Refused(bad)
        record = dict(version=1, branch=branch, live=live, build=build, tree=_tree(clone, "HEAD"),
                      merge=_merge(root, clone, live, build, Path(temporary) / "plan.json"), patches=patches,
                      modules=trees)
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
        if record["version"] != 1 or not all(COMMIT.fullmatch(record[key]) for key in ("live", "build", "tree")):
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
    if bad := _loose(root):
        raise Refused(bad)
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
            ("rehearse", rehearse, "in scratch clones; changes nothing", ("build", "core")),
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
