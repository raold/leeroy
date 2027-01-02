#!/usr/bin/env python3
"""Which suites of the ci workflow a pull request needs, and the check that the table below is complete.

    suites.py plan          ci.yml's first job: writes the suites this pull request can skip to GITHUB_OUTPUT
    suites.py mark          before a suite's tests: makes every tracked file and folder look unread
    suites.py check SUITE   after them: exits 1 when the suite read a file whose change would not run it
    suites.py narrowed FILE names each path that runs fewer suites by the table in FILE than by this one
    suites.py passed SUITE...  for a required job that waits for others: exits 1 unless each passed or was left out

A pull request runs a suite when it changes a path the suite reads, and every suite when it changes a path in
EVERYTHING, a path the table does not know, or carries the full-ci label. A push to main always runs every suite.
When a suite starts to read another file, `check` fails in its job and prints the path: add it to the suite below."""
import functools
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

LABEL = "full-ci"

# A change here runs every suite: the workflows, this table, every conftest.py, and the fixtures that suites share.
# mod-dojo's fixtures are not among them: only the three dojo suites read those, and `check` fails any other that does.
EVERYTHING = [".github/**", "scripts/ci/**", "scripts/tests/test_ci_suites.py", "**/conftest.py",
              "mind/tests/fixtures/**", "modules/mod-leeroy/tests/fixtures/**", "selfie/tests/fixtures/**",
              "voice/tests/fixtures/**"]

# Known, and read by no suite unless one names it below. The shellcheck job lints and tests scripts/ and always runs, as
# does the secrets scan; the patches, build and verify workflows check patches/ and choose by path themselves.
NOBODY = ["README.md", "AGENTS.md", "LICENSE", "references.bib", "config/**", "scripts/**",
          "patches/mod-playerbots/**", "patches/mod-dungeon-clear/**", "patches/mod-ollama-chat/**",
          "patches/mod-individual-progression/**", "patches/dojo/**"]

# The mind's own code, and what it or its test doubles read: the fake bridge accepts only the command types that
# mod-leeroy's source registers, the Realm's places and items come from the module's templates, the fake selfie
# worker answers with the real protocol, and the picker's run needs the packages its project file pins.
MIND = ["mind/**", "modules/mod-leeroy/src/**", "modules/mod-leeroy/conf/**", "selfie/leeroy_selfie/**",
        "picker/pyproject.toml"]

# One of the dojo's tests scans every module source and every patch.
DOJO = ["dojo/**", "modules/mod-dojo/**", "modules/mod-leeroy/**", "patches/dojo/**",
        "patches/mod-playerbots/**/*.patch", "patches/mod-dungeon-clear/**/*.patch",
        "patches/mod-ollama-chat/**/*.patch", "patches/mod-individual-progression/**/*.patch",
        "scripts/dojo/**", "scripts/ac-soap.py"]
# Another wants the dojo's own series to stay out of the playerbots one. A path that is absent is never read, so `check`
# cannot find it; the table's test looks for such tests.
DOJO_ABSENT = ["patches/mod-playerbots/dojo**"]

# The release scripts ask the dojo's own judge about its runs, and their tests borrow the dojo's made-up ones.
RELEASE = ["scripts/**", "dojo/leeroy_dojo/**", "dojo/tests/**", "dojo/lab/**"]

# suite (its job in ci.yml): (the paths it reads, the paths it only looks for: a change runs it when they come or go)
SUITES = {
    "release-tests": (RELEASE, []),
    "release-checks": (RELEASE, []),
    "release-sets": (RELEASE, []),
    "leeroy-tests": (["modules/mod-leeroy/**"], []),
    "mind": ([*MIND, "modules/mod-leeroy/tests/*.cpp", "patches/mod-playerbots/*.patch", "scripts/ac-mind.py",
              "scripts/ac-soap.py", "scripts/ac-console-schedule.ps1",
              "scripts/release_checks/*.py",  # what a release asks the mind's own code
              "picker/leeroy_picker/**", "picker/tests/fixtures/**", "picker/tests/standin.py"],  # both in one chain
             ["scripts/*", "dojo/README.md"]),  # the console guide's links
    "console-e2e": (MIND, ["scripts/*"]),
    "voice": (["voice/**"], []),
    "selfie": (["selfie/**"], []),
    "picker": (["picker/**"], []),
    "dojo-tests": (["modules/mod-dojo/**", "dojo/scenarios/**"], []),
    "dojo": (DOJO, DOJO_ABSENT),
    "dojo-microsim": (DOJO, DOJO_ABSENT),
    "voice-rehearsal": ([*MIND, "voice/**"], ["scripts/*"]),
}

UNREAD_NS = 946_684_800 * 10**9  # 2000-01-01, the access time `mark` gives


@functools.cache
def _regex(pattern: str) -> re.Pattern:
    text = re.escape(pattern).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.compile(text + r"\Z", re.DOTALL)


def match(pattern: str, path: str) -> bool:
    """`*` stays inside one folder, `**` does not."""
    return _regex(pattern).match(path) is not None


def _any(patterns, path: str) -> bool:
    return any(match(p, path) for p in patterns)


def needed(changes: dict[str, str]) -> dict[str, str]:
    """The suites a change needs, each with the first path that asks for it. `changes` maps a path to git's status
    letter (A added, D deleted, M and the rest changed)."""
    out = {}
    for path, status in changes.items():
        asks = [s for s, (reads, looks) in SUITES.items()
                if _any(reads, path) or status in "AD" and _any(looks, path)]
        if _any(EVERYTHING, path) or not asks and not _any(NOBODY, path):
            asks = SUITES
        for suite in asks:
            out.setdefault(suite, path)
    return out


def _git(repo, *args) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, encoding="utf-8").stdout


def changes(repo) -> dict[str, str]:
    """What the merge commit checked out in `repo` brings to its first parent, the target branch. A rename counts as
    a deletion and an addition."""
    fields = _git(repo, "diff", "--name-status", "--no-renames", "-z", "HEAD^1", "HEAD").split("\0")[:-1]
    return {path: status[0] for status, path in zip(fields[::2], fields[1::2])}


def plan(repo, event: str, payload: dict) -> tuple[list[str], dict[str, str]]:
    """The suites to skip, and why each other one runs."""
    pull = payload.get("pull_request") or {}
    if event != "pull_request":
        why = f"every suite runs on {event}"
    elif pull["base"]["ref"] != "main":
        why = f"every suite runs on a pull request to {pull['base']['ref']}"
    elif LABEL in (label["name"] for label in pull["labels"]):
        why = f"every suite runs with the label {LABEL}"
    elif len(_git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()) != 3:
        why = "every suite runs: the checkout is not a pull request's merge commit"
    elif not (changed := changes(repo)):
        why = "every suite runs: the merge commit changes nothing"
    else:
        found = needed(changed)
        return [s for s in SUITES if s not in found], found
    return [], dict.fromkeys(SUITES, why)


def tracked(repo) -> list[str]:
    return _git(repo, "ls-files", "-z").split("\0")[:-1]


def folders(files) -> list[str]:
    """Every folder above `files`, the root as an empty string."""
    return sorted({"/".join(f.split("/")[:n]) for f in files for n in range(f.count("/") + 1)})


def mark(repo) -> None:
    # Setting an access time moves the inode's change time, by which git would reread every file at its next status.
    # Only on a runner: elsewhere the config belongs to a repository that people work in.
    if os.environ.get("GITHUB_ACTIONS"):
        _git(repo, "config", "core.trustctime", "false")
    files = tracked(repo)
    for name in [*files, *folders(files)]:
        path = Path(repo, name)
        os.utime(path, ns=(UNREAD_NS, path.stat().st_mtime_ns))


def records_reads(repo) -> bool:
    """Whether this filesystem moves a marked file's access time when it is read (ext4 with relatime does)."""
    path = Path(repo, tracked(repo)[0])
    path.read_bytes()
    seen = path.stat()
    os.utime(path, ns=(UNREAD_NS, seen.st_mtime_ns))
    return seen.st_atime_ns != UNREAD_NS


def names_inside(suite: str, folder: str) -> bool:
    """Whether the suite's own patterns reach into `folder`, or any new file there would run it."""
    reads, looks = SUITES[suite]
    inside = folder + "/" if folder else ""
    heads = [(p.split("*")[0], "**" in p) for p in (*reads, *looks)]
    return (suite in needed({inside + "x": "A"})
            or any(head.startswith(inside) or deep and inside.startswith(head) for head, deep in heads))


def missing(repo, suite: str) -> list[str]:
    """What was read since `mark` without the table saying so: files whose change would not run the suite, and folders
    (with a / at the end) that were listed although the table names nothing in them for the suite."""
    files = tracked(repo)
    read = [p for p in [*files, *folders(files)] if Path(repo, p).exists()
            and Path(repo, p).stat().st_atime_ns != UNREAD_NS]
    known = set(files)
    return sorted([p for p in read if p in known and suite not in needed({p: "M"})]
                  + [p + "/" for p in read if p not in known and not names_inside(suite, p)])


def narrowed(repo, table: Path) -> dict[str, list[str]]:
    """The paths that no longer run a suite by the table in `table`, for each suite. Every tracked file, changed or new,
    and for the patterns that match none, a new file by an invented name."""
    spec = importlib.util.spec_from_file_location("proposed", table)
    new = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(new)
    patterns = {p for t in (SUITES, new.SUITES) for lists in t.values() for some in lists for p in some}
    patterns.update(EVERYTHING, NOBODY, new.EVERYTHING, new.NOBODY)
    files = tracked(repo)
    invented = {p.replace("**/", "").replace("**", "x").replace("*", "x") for p in patterns}
    out = {}
    for path, status in [*((f, s) for f in files for s in "MA"), *((p, "A") for p in sorted(invented - set(files)))]:
        for suite in needed({path: status}).keys() - new.needed({path: status}).keys():
            if path not in out.setdefault(suite, []):
                out[suite].append(path)
    return dict(sorted(out.items()))


def unproven(needs: dict, names: list[str]) -> list[str]:
    """Each of these suites that neither passed nor was left out by a plan that ended well. `needs` is what GitHub says
    of the jobs that this one waited for."""
    plan = needs.get("plan") or {}
    if plan.get("result") != "success":
        return [f"plan ended with {plan.get('result') or 'nothing'}, so nobody knows what had to run"]
    results = {name: (needs.get(name) or {}).get("result") for name in names}
    skip = (plan.get("outputs") or {}).get("skip") or ""
    return [f"{name} ended with {result or 'nothing'}" for name, result in results.items()
            if result != "success" and not (result == "skipped" and f"[{name}]" in skip)]


def main(argv: list[str]) -> int:
    command, *rest = argv or ["help"]
    if command == "plan" and not rest:
        event = os.environ["GITHUB_EVENT_NAME"]
        payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        skip, why = plan(".", event, payload)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8", newline="\n") as out:
            out.write("skip=" + "".join(f"[{s}]" for s in skip) + "\n")
        lines = ["| Suite | |", "|---|---|",
                 *(f"| {s} | skipped |" if s in skip else f"| {s} | runs: `{why[s]}` |" for s in SUITES)]
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8", newline="\n") as out:
            out.write("\n".join(lines) + "\n")
        print("\n".join(lines[2:]))
        return 0
    if command == "passed" and rest and set(rest) <= SUITES.keys():
        bad = unproven(json.loads(os.environ["NEEDS"]), rest)
        for why in bad:
            print(f"::error::{why}")
        return 1 if bad else 0
    repo = _git(".", "rev-parse", "--show-toplevel").strip()
    if command == "mark" and not rest:
        mark(repo)
        if records_reads(repo):
            return 0
        print("::error::this runner's filesystem does not record reads, so `check` would miss them")
        return 1
    if command == "check" and len(rest) == 1 and rest[0] in SUITES:
        found = missing(repo, rest[0])
        for path in found:
            print(f"::error file=scripts/ci/suites.py::{rest[0]} read {path}, which the table does not list for it")
        return 1 if found else 0
    if command == "narrowed" and len(rest) == 1:
        try:
            lost = narrowed(repo, Path(rest[0]).resolve())
        except (Exception, SystemExit) as e:  # a rewrite may drop these names, and must still be able to merge
            print(f"::warning file=scripts/ci/suites.py::could not compare the table with the target branch's: {e!r}")
            return 0
        for suite, paths in lost.items():
            print(f"::warning file=scripts/ci/suites.py::{suite} would no longer run for {len(paths)} path(s), such as "
                  f"{paths[0]}; the job's log lists them", *paths, sep="\n")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
