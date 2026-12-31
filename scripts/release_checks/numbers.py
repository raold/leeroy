"""Which patches a release puts into each module, and why some may not go in: the order of a series is the order that
the judged build had, so none goes in below one that is installed."""
from __future__ import annotations

import json
from pathlib import Path

from release_checks.approvals import Refused
from release_checks.sets import _git

IMPORTED = ("mod-playerbots", "mod-dungeon-clear", "mod-individual-progression")  # the series that the release brings


def _series(repo: Path, commit: str, module: str) -> dict[str, str]:
    """The module's patches in this commit in their order: each one's content, as git names it, and its file."""
    said = _git(repo, "ls-tree", f"{commit}:patches/{module}").stdout.decode("utf-8", "replace")
    rows = [line.split("\t", 1) for line in said.splitlines()]
    return {what.split()[2]: name for what, name in sorted(rows, key=lambda row: row[1]) if name.endswith(".patch")}


def check_numbers(module: str, series: list[str], missing: list[str], live: list[str]) -> list[str]:
    """Why the module's `missing` patches may not go in: `series` is the judged build's, `live` the one live has. Both
    together are the whole series, or nobody knows what is installed."""
    bad = [f"{module}: {name} is missing but not in the build's series" for name in missing if name not in series]
    bad += [f"{module}: live has {name}, the judged build does not" for name in live if name not in series]
    bad += [f"{module}: {name} is neither on live nor missing" for name in series if name not in {*live, *missing}]
    bad += [f"{module}: {name} is both on live and missing" for name in live if name in missing]
    if not series:
        bad.append(f"{module}: the judged build has no series")
    if missing and live and min(missing) < max(live):
        bad.append(f"{module}: {min(missing)} would go in below {max(live)}, which is installed")
    return bad


def _planned(journal: Path) -> dict[str, list[str]]:
    """The patches that each module lacks, as the journal of ac-release-patches.py plans them."""
    try:
        said = json.loads(journal.read_text(encoding="utf-8"))
        planned = {module["name"]: [patch["name"] for patch in module["patches"]] for module in said["modules"]}
        if said["version"] != 1 or len(planned) != len(said["modules"]):
            raise ValueError("another version, or a module twice")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise Refused([f"journal: {journal.name} can't be read ({type(error).__name__}: {error})"]) from error
    return planned


def check_journal(repo: Path, journal: Path, build: str, live: str) -> dict[str, list[str]]:
    """The patches that go into each module. Refused, with every reason, if one goes in below an installed one, or if
    the plan has one for a module that the import doesn't bring. `live`: live's commit before the import."""
    planned, bad = _planned(journal), []
    for module in IMPORTED:
        if module not in planned:
            bad.append(f"{module}: not in the journal")
            continue
        series, had = (list(_series(repo, commit, module).values()) for commit in (build, live))
        if not series or not had:
            bad.append(f"{module}: no series in {(live if series else build)[:8]}")
            continue
        bad += check_numbers(module, series, planned[module], had)
    bad += [f"{module}: {name} would go in, but the import doesn't bring this module"
            for module, names in planned.items() if module not in IMPORTED for name in names]
    if bad:
        raise Refused(bad)
    return {module: planned[module] for module in IMPORTED}
