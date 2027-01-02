"""Whether the server stood on a build: it crashed and hung in no world of it, whatever was played there. No signed line
lifts a crash. Each hang needs one with its cause, as in `hangs`, and so has each world that didn't end in order, since
one that was killed in the middle of a hang looks like that (PM, 2027-01-01).

The sets' own rule reads the folders of the dungeon's sets and stimuli, and those that were shown to the judge. A full
run, or a test of another dungeon, was played on the same server, so this looks into every folder of the build. The
simpler rule goes through them all by itself and asks each one here.

What this can't know: a run whose folder is gone, one in the data folder of another realm, and whether a world that
began between two builds hung. And a server that lost its database ends like one that crashed: it says ">> ABORTED" and
leaves a dump. So that refuses as well."""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from . import hangs, judge, restart, sets, worlds
from .approvals import Files, Found, Need, Needs, Refused

READINGS = (*sets.OF_SHOWN, "live-report.json")  # other reports that say whose a run was if its state is damaged


class Runs(NamedTuple):
    folders: set[Path]  # each that may be the build's
    last: Path | None  # the last one of another build before the build's first
    rests: list[str]  # for a yes to say


def _records(files: Files, folder: Path) -> dict[str, dict]:
    """Those that may name a run's build, as far as they can be read. Who rests on them reads them again."""
    found = {}
    for name in (*sets.OF_A_BUILD, *READINGS):
        try:
            found[name] = files.record(folder / name) or {}
        except Refused:
            pass
    return found


def since(files: Files, runs: Path, build: str) -> Runs:
    """Every run's folder that may be the build's, whatever was played in it: from its first one on. One before that
    which names no build is another's only if a run of another build came after it. One without a date in its name has
    no place among them, so it is always looked at.

    A restart test's report names its server and no commit. It is another build's only if a run's record names that
    server beside another commit, and none beside this one: a commit that was built twice has two (PM, 2027-01-02)."""
    records = {path: _records(files, path) for path in sorted(runs.iterdir()) if path.is_dir()}
    whose, servers, others = {}, {}, set()
    for folder, of in records.items():
        whose[folder] = {judge.commit_of(of.get(name)) for name in sets.OF_A_BUILD} - {None}
        for record in of.values():
            if commit := judge.commit_of(record):
                servers.setdefault(str(record["source"].get("worldserver_sha256")), set()).add(commit)
    for folder, of in records.items():
        server = of.get("report.json", {}).get("build")
        if not whose[folder] and judge.HASH.fullmatch(str(server)) and server in servers:
            whose[folder] = servers[server]
            if build not in servers[server]:
                others.add(folder)
    folders = [path for path in records if worlds.FOLDER.match(path.name)]
    first = next((n for n, path in enumerate(folders) if build in whose[path]), len(folders))
    before = folders[:max((n + 1 for n in range(first) if whose[folders[n]]), default=0)]
    return Runs({*records} - {*before} - others, before[-1] if before else None, [
        f"{path.name} names no build that can be read, and it is taken for another one's: a run of that came after it "
        "and before this build's first. Nobody asked how its worlds ended"
        for path in before if not whose[path]])


def between(files: Files, last: Path | None, realm: Path, found: Found) -> None:
    """Into `found`: the worlds that began once the last run of another build had its records, and before this build's
    first one. Somebody started them without a run's folder, on either build (PM, 2027-01-02)."""
    if last is None:
        return
    written = worlds.stamp(min(path.stat().st_mtime for name in (*sets.OF_A_BUILD, *READINGS)
                               if (path := last / name).is_file()))
    its, (_, end), told = worlds.of(files, last, realm), worlds.times(last)[0], []
    dumps = [worlds.stamp(path.stat().st_mtime) for path in worlds.crashes(realm).glob("*.dmp")]
    for world, until in zip(its, [*(world.began for world in its[1:]), end]):
        if world.began <= written:
            continue
        how = "crashed" if world.broke or any(world.began <= at < until for at in dumps) else (
            "" if world.up and world.ended else worlds.how(world))
        told.append(world.file + f" ({how})" * bool(how))
        if how:
            found.needs["crash", world.file, world.sha] = Need(
                f"a world that {how} after {last.name}, another build's last run, and before this build's first; "
                "signed only if it was another build's", reason="which build it was, and how that is known")
    if told:
        found.rests.append(f"worlds after {last.name}, another build's last run, and before this build's first: no "
                           f"record says whose: {len(told)}: {', '.join(told)}")


def of(files: Files, folder: Path, records: dict[str, dict],
       realm: Path) -> tuple[Path, list[sets.Session], list[worlds.World], list[str]]:
    """The logs folder of a run's realm, its sessions, every world of its time, and what shows a crash in one."""
    report = next((records[name] for name in ("report.json", *sets.OF_SHOWN) if name in records), None)
    home, state = sets._realm(report, realm), records.get("state.json")
    sessions = sets._sessions(state) if state is not None else []
    starts = [f"{of.start:{worlds.STAMP}}" for of in sessions]
    its = worlds.of(files, folder, home, starts)
    return home, sessions, its, worlds.crashed(its, folder, home, starts)


def asked(files: Files, folder: Path, home: Path, sessions: list[sets.Session], its: list[worlds.World],
          shown: bool = False) -> tuple[list[worlds.World], list[str], Needs]:
    """The worlds that the runs in a folder were played in, where no pass rests on them, what stands against all the
    worlds of its time, and what those need: one whose output is gone needs a line too."""
    return sets._sets_worlds(files, folder, home, sessions, decides=False, shown=shown) if sessions else (
        [], *worlds.ended(its, folder))


def unread(folder: Path, error: Exception) -> str:
    return f"{folder.name}: its worlds can't be read ({type(error).__name__}: {error})"


def newest_test(mine: list[sets.Kept], dungeon: str) -> str:
    """The folder of the newest restart test, which has its own check of how its worlds ended. An older one's killed
    world needs its line like any."""
    return max((its.folder.name for its in mine if restart.is_one(its.folder, dungeon)), default="")


def ends(its: list[worlds.World], tests: bool) -> dict[str, str]:
    """What a yes says of each world that didn't end in order, by its output. `tests`: the newest restart test's."""
    return {world.file: "" if world.up and world.ended else f"{world.file}{', by the restart test' * tests}"
            for world in its}


def told(every: dict[str, str], folders: int) -> str:
    return (f"worlds of this build: {len(every)}, in {folders} run folders; not in order: "
            + (", ".join(filter(None, every.values())) or "none"))


def no_dumps(seen: hangs.Seen) -> str:
    return "crash dumps from the time of this build's runs: none in " + worlds.no_dumps(home for home, _ in seen)


def check(files: Files, run: Path, report: dict, dungeon: str, build: str, signed: Path, said: list[str]) -> Found:
    """Whether it did in every run of the build, beside the sets in `run`. `said`: what a yes says already, also of
    damaged records that are another build's."""
    found, seen, every = Found([], {}, []), [], {}
    try:
        realm, runs = worlds.logs(report), since(files, run.parent, build)
        kept, damaged, rests = sets._kept(files, run, dungeon, build, runs.folders, READINGS)
    except Refused as error:
        return Found(error.reasons, {}, [])
    except sets.UNREAD as error:
        return Found([f"report.json: an entry of it can't be read ({type(error).__name__}: {error})"], {}, [])
    found.bad.extend(damaged)
    mine = [its for its in kept.values() if not its.another]
    newest = newest_test(mine, dungeon)
    for folder, records, _ in mine:
        try:
            home, sessions, its, crashed = of(files, folder, records, realm)
            against, needs = ([], {}) if folder.name == newest else asked(files, folder, home, sessions, its)[1:]
        except sets.UNREAD as error:
            found.bad.append(unread(folder, error))
            continue
        found.bad.extend(crashed + against)
        found.needs.update(needs)
        seen.append((home, its))
        every.update(ends(its, folder.name == newest))
    found.rests.extend([*(line for line in rests if line not in said), *runs.rests, told(every, len(mine)),
                        no_dumps(seen)])
    try:
        between(files, runs.last, realm, found)
    except sets.UNREAD as error:
        found.bad.append(unread(runs.last, error))
    hung = hangs.check(files, seen, signed)
    return Found(found.bad + hung.bad, found.needs | hung.needs, found.rests + hung.rests)
