"""What a run of a dungeon's stimuli or sets runs on beside its build: the commit of its Python and the world's rows
(PM, 2026-12-24). Both are part of its `source`, so a pass counts only on the same ones.

The judges aren't in the binary, so a build may be judged by a later main's Python without holding up any native merge:
from a checkout of the build's own tree with only dojo/ taken from a main commit, while the layout's source stays where
it was built. The checkout's commit names that main commit in a line of its message, "Judge: <commit>", and `judge`
checks it. Its stimuli then run again from there, and its sets start only if the world's rows are the ones every
stimulus run of the build ran on, as far as they are known (sets.py). Stimuli under other configs or another layout
give no pass, but ask for no new build.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

from . import mysql, raids
from .layout import LayoutError

TREE = Path(__file__).resolve().parents[3]  # the checkout this code runs from
DIRTY = "-dirty"
JUDGE = re.compile(r"^Judge: ([0-9a-f]{40})$", re.MULTILINE)
PYTHON, NATIVE = "dojo/leeroy_dojo/", ("modules/", "patches/", "scripts/dojo/")
SERVER_WRITES = {  # the only tables no checksum is taken of
    "updates": "the updater lists what it applied, with its time; what that changed shows in the other tables",
    "version": "the core writes its revision there at every boot",
}
NAMES = ("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
         "AND TABLE_TYPE = 'BASE TABLE' ORDER BY BINARY TABLE_NAME;")


def _git(*args) -> str | None:
    done = subprocess.run(["git", "-C", str(TREE), *args], capture_output=True, text=True, encoding="utf-8")
    return done.stdout.strip() if done.returncode == 0 else None


def running() -> str:
    """The commit this code runs from, marked if its checkout holds changes nobody committed."""
    changed, head = _git("status", "--porcelain", "--untracked-files=normal"), _git("rev-parse", "HEAD")
    if changed is None or head is None:
        raise LayoutError(f"{TREE} is no git checkout, so no report could name the commit that judges")
    if _git("rev-parse", "--show-prefix"):  # git may ignore the copy, and then its changes are nowhere to be seen
        raise LayoutError(f"{TREE} lies inside another checkout, so no report could name the commit that judges")
    return head + DIRTY * bool(changed)


def _trees(commit: str) -> dict[str, str]:
    """Each top folder and file of a commit with its git object."""
    return {name: found for found, name in (line.split("\t") for line in _git("ls-tree", commit).splitlines())}


def _main() -> list[str]:
    """Main's own commits as last fetched: those inside a pull request are not among them."""
    return (_git("rev-list", "--first-parent", "refs/remotes/origin/main") or "").splitlines()


def judge(build: str) -> str:
    """The commit whose dojo/ this code is, if it may run on a build of the commit `build`: that one, or the main commit
    that this checkout, the build's tree but for dojo/, names."""
    head = running()
    if head.endswith(DIRTY):
        raise LayoutError(f"{TREE} holds uncommitted changes, so no report could name the commit that judges")
    if head == build:
        return build
    if not (said := JUDGE.search(_git("log", "-1", "--format=%B", head))):
        raise LayoutError(f"{TREE} at {head[:8]} is neither the build's {build[:8]} nor its tree with the dojo/ of a "
                          'main commit, named in a line "Judge: <commit>" by all 40 digits (dojo/docs/gates.md)')
    main = said[1]
    for commit in (build, main):
        if _git("cat-file", "-e", f"{commit}^{{commit}}") is None:
            raise LayoutError(f"{TREE} does not hold {commit[:8]}: fetch it first")
    if main not in _main():
        raise LayoutError(f"the judge's commit {main[:8]} is not on origin/main's own line as last fetched; a commit "
                          "inside a pull request is not either, its merge is")
    if _git("merge-base", "--is-ancestor", build, main) is None:
        raise LayoutError(f"the judge's commit {main[:8]} does not follow the build's {build[:8]}")
    here, wanted = _trees(head), dict(_trees(build), dojo=_trees(main).get("dojo"))
    if wrong := sorted(name for name in here.keys() | wanted.keys() if here.get(name) != wanted.get(name)):
        raise LayoutError(f"{TREE} is not the build's {build[:8]} with the dojo/ of {main[:8]}: "
                          f"{', '.join(wrong)} differ")
    return main


def named(build: str) -> str:
    """Who reads a run's folder again: `judge`'s commit, or if this checkout may not run on the build, its own."""
    try:
        return judge(build)
    except LayoutError:
        return running()


def merges(build: str, judged: str) -> list[dict] | None:
    """What main merged after the build up to the commit that judges it that changed the binary's side, the oldest
    first, and whether it changed the Python too (`sides`): from there on the judge may expect lines the build's binary
    never writes, at once or by a later merge, which nothing else shows, so a person reads each (PM, 2026-12-24). None
    if this checkout cannot tell, as for a commit that is neither the build's nor main's own."""
    judged = judged.removesuffix(DIRTY)
    if judged != build and judged not in _main() or _git("merge-base", "--is-ancestor", build, judged) is None:
        return None
    log = _git("-c", "core.quotePath=off", "log", "--first-parent", "--diff-merges=first-parent", "--name-only",
               "--no-renames", "--reverse", "--format=%x01%H%x00%s%x00%b%x00", f"{build}..{judged}")
    found = []
    for entry in log.split("\x01")[1:]:
        commit, subject, body, names = entry.split("\0")
        changed = names.split("\n")
        if not any(name.startswith(NATIVE) for name in changed):
            continue
        sides = "both" if any(name.startswith(PYTHON) for name in changed) else "binary only"
        number, title = None, subject
        if request := re.match(r"Merge pull request #(\d+) from ", subject):
            number, title = request[1], body.strip().split("\n")[0] or subject
        elif request := re.fullmatch(r"(.*) \(#(\d+)\)", subject):
            title, number = request.groups()
        found.append(dict(number=number and int(number), commit=commit, title=title, sides=sides))
    return found


def to_read(merges: list[dict] | None) -> list[str]:
    """A line for each of `merges`, for the log at a run's start: a report that lists them can still be ok."""
    return [f"merged since the build: {'#' + str(merge['number']) if merge['number'] else merge['commit'][:8]} "
            f"{merge['title']} ({merge['sides']}); before the sets a person writes why the lines still mean the same"
            for merge in merges or ()]


def rows(layout) -> dict[str, str]:
    """The checksum of each table of the dojo world but SERVER_WRITES (CHECKSUM TABLE, read only)."""
    client, schema = mysql.Client(layout, layout.server.root_cnf), layout.schemas["world"]
    names = [name for name, in client.query(NAMES, database=schema) if name not in SERVER_WRITES]
    if not names or any("`" in name for name in names):
        raise LayoutError(f"no checksum of {schema}: no tables, or a name that cannot be quoted")
    sums = {name.removeprefix(f"{schema}."): value for name, value in client.query(
        "CHECKSUM TABLE " + ", ".join(f"`{name}`" for name in names) + ";", database=schema, timeout=300)}
    if set(sums) != set(names) or "NULL" in sums.values():
        raise LayoutError(f"no checksum of every table of {schema}")
    return sums


def digest(tables: dict[str, str]) -> str:
    return hashlib.sha256("".join(f"{name} {tables[name]}\n" for name in sorted(tables)).encode()).hexdigest()


def read(layout) -> tuple[dict, dict[str, str]]:
    """What a run's `source` names: its build and configs (raids.provenance), the commit that judges, never among the
    build's revisions, and one hash over the rows. The second is each table's checksum."""
    found, tables = raids.provenance(layout), rows(layout)
    return dict(found, judge=judge(found["revisions"]["source"]), rows_sha256=digest(tables)), tables


def moved(before: dict[str, str], after: dict[str, str]) -> str:
    """The tables whose rows are not the same in two readings."""
    return ", ".join(sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name)))


def hold(layout, tables: dict[str, str]) -> None:
    """Refuse a boot on other rows than the run began on."""
    if names := moved(tables, rows(layout)):
        raise LayoutError(f"rows of the dojo world changed since the run began: {names}")
