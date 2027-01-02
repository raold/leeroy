"""Whether the server stood on a build: it crashed and hung in no world of it, whatever was played there. No signed line
lifts a crash, and each hang needs one with its cause, as in `hangs` (PM, 2027-01-01).

The sets' own rule reads the folders of the dungeon's sets and stimuli, and those that were shown to the judge. A full
run, or a test of another dungeon, was played on the same server, so this looks into every folder of the build. The
simpler rule goes through them all by itself and asks each one here.

What this can't know: a run whose folder is gone, and one in the data folder of another realm. By the sets' rule also a
world of such another run that ended without a word and left no dump: there nobody asks why."""
from __future__ import annotations

from pathlib import Path

from . import hangs, judge, sets, worlds
from .approvals import Files, Found, Refused


def _commits(files: Files, folder: Path) -> set[str]:
    """The source commits that a run's records name, as far as they can be read. Who rests on them reads them again."""
    found = set()
    for name in sets.OF_A_BUILD:
        try:
            found.add(judge.commit_of(files.record(folder / name)))
        except Refused:
            pass
    return found - {None}


def since(files: Files, runs: Path, build: str) -> set[Path]:
    """Every run's folder that may be the build's, whatever was played in it: from its first one on. One before that
    which names no build is another's only if a run of another build came after it. One without a date in its name has
    no place among them, so it is always looked at."""
    every = sorted(path for path in runs.iterdir() if path.is_dir())
    folders = [path for path in every if worlds.FOLDER.match(path.name)]
    commits = [_commits(files, folder) for folder in folders]
    first = next((n for n, of in enumerate(commits) if build in of), len(folders))
    return {*every} - {*folders[:max((n + 1 for n in range(first) if commits[n]), default=0)]}


def of(files: Files, folder: Path, records: dict[str, dict],
       realm: Path) -> tuple[Path, list[sets.Session], list[worlds.World], list[str]]:
    """The logs folder of a run's realm, its sessions, every world of its time, and what shows a crash in one."""
    report = next((records[name] for name in ("report.json", *sets.OF_SHOWN) if name in records), None)
    home, state = sets._realm(report, realm), records.get("state.json")
    sessions = sets._sessions(state) if state and {"runs", "sessions"} <= state.keys() else []
    starts = [f"{of.start:{worlds.STAMP}}" for of in sessions]
    its = worlds.of(files, folder, home, starts)
    return home, sessions, its, worlds.crashed(its, folder, home, starts)


def unread(folder: Path, error: Exception) -> str:
    return f"{folder.name}: its worlds can't be read ({type(error).__name__}: {error})"


def no_dumps(seen: hangs.Seen) -> str:
    return "crash dumps from the time of this build's runs: none in " + worlds.no_dumps(home for home, _ in seen)


def check(files: Files, run: Path, report: dict, dungeon: str, build: str, signed: Path, told: list[str]) -> Found:
    """Whether it did in every run of the build, beside the sets in `run`. `told`: what the sets' own check says already
    of damaged records that are another build's."""
    found, seen = Found([], {}, []), []
    try:
        realm = worlds.logs(report)
        kept, damaged, rests = sets._kept(files, run, dungeon, build, since(files, run.parent, build))
    except Refused as error:
        return Found(error.reasons, {}, [])
    except sets.UNREAD as error:
        return Found([f"report.json: an entry of it can't be read ({type(error).__name__}: {error})"], {}, [])
    found.bad.extend(damaged)
    found.rests.extend(line for line in rests if line not in told)
    for folder, records, another in kept.values():
        if another:
            continue
        try:
            home, _, its, crashed = of(files, folder, records, realm)
            found.bad.extend(crashed)
            seen.append((home, its))
        except sets.UNREAD as error:
            found.bad.append(unread(folder, error))
    if not found.bad:
        found.rests.append(no_dumps(seen))
    hung = hangs.check(files, seen, signed)
    return Found(found.bad + hung.bad, hung.needs, found.rests + hung.rests)
