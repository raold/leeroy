"""Whether the server stood on a build: it crashed and hung in no world of it, whatever was played there. No signed line
lifts a crash. Each hang needs one with its cause, as in `hangs`, and so has each world that didn't end in order, since
one that was killed in the middle of a hang looks like that (PM, 2027-01-01).

The sets' own rule reads the folders of the dungeon's sets and stimuli, and those that were shown to the judge. A full
run, or a test of another dungeon, was played on the same server, so this looks into every folder of the build. The
simpler rule goes through them all by itself and asks each one here.

What this can't know: a run whose folder is gone, one in the data folder of another realm, and whether a world that no
run claims hung. Nobody looks at the worlds between two runs of other builds, though this one may have been started
there too. Of a run that left no record at all nobody knows how many worlds it had, only what its logs and the outputs
say. A server that lost its database ends like one that crashed: it says ">> ABORTED" and leaves a dump. So that refuses
as well. And for the order of the runs a damaged state's folder names no build, also if the whole report of rounds or of
a control run beside it does."""
from __future__ import annotations

from contextlib import suppress
from pathlib import Path
from typing import NamedTuple

from . import hangs, judge, restart, sets, worlds
from .approvals import Files, Found, Need, Needs, Refused

READINGS = (*sets.OF_SHOWN, "live-report.json")  # other reports that say whose a run was if its state is damaged
SOON = 60  # the seconds after a world's last word in which its dump is written; the two real ones took 3 and 10


class Runs(NamedTuple):
    folders: set[Path]  # each that may be the build's
    dated: list[Path]  # every run's, in their order
    sessions: dict[Path, list[sets.Session]]  # every run's that keeps a state, as far as that can be read
    realms: dict[Path, set[Path]]  # the logs folders of the realm that each was played in, as far as anybody knows
    unknown: dict[Path, str]  # the restart tests whose server no run names, each with what its refusal says of that
    rests: list[str]  # for a yes to say


def _records(files: Files, folder: Path, names: tuple[str, ...]) -> dict[str, dict]:
    """Those that may name a run's build, as far as they can be read. Who rests on them reads them again."""
    found = {}
    for name in names:
        try:
            found[name] = files.record(folder / name) or {}
        except Refused:
            pass
    return found


def _layout(record: dict) -> tuple[Path | None, str]:
    """The logs folder beside the layout that a record names, and the hash of that layout."""
    path, digest = (of.get(key) if isinstance(of := record.get(name), dict) else None
                    for name, key in (("preflight", "layout"), ("source", "layout_sha256")))
    return Path(path).parent / "logs" if isinstance(path, str) else None, str(digest)


def _realms(records: dict[Path, dict[str, dict]]) -> dict[Path, set[Path]]:
    """Where each run was played. A report names its layout by the path, and a state only by the hash of that file. A
    run with both says which realm a hash is. Two for one run are as good as none."""
    said = {folder: [_layout(record) for record in of.values()] for folder, of in records.items()}
    paths = {folder: {path for path, _ in of if path} for folder, of in said.items()}
    hashes = {folder: {digest for _, digest in of if judge.HASH.fullmatch(digest)} for folder, of in said.items()}
    known = {}
    for folder, of in hashes.items():
        for digest in of:
            known.setdefault(digest, set()).update(paths[folder])
    return {folder: paths[folder] or set().union(*(known[digest] for digest in of)) for folder, of in hashes.items()}


def since(files: Files, runs: Path, build: str, by_server: bool = False) -> Runs:
    """Every run's folder that may be the build's, whatever was played in it: from its first one on. One before that
    which names no build is another's only if a run of another build came after it. One without a date in its name has
    no place among them, so it is always looked at.

    A restart test's report names its server and no commit. `by_server`: it is another build's if a run's record names
    that server beside another commit, and none beside this one: a commit that was built twice has two (PM, 2027-01-02).
    The shorter rule has always taken each for this build's, and it goes on to. It doesn't open the readings' reports
    here either: one that only the judge's own code read has to stand out there."""
    names = (*sets.OF_A_BUILD, *READINGS * by_server)
    records = {path: _records(files, path, names) for path in sorted(runs.iterdir()) if path.is_dir()}
    whose, servers, sessions, unknown, others = {}, {}, {}, {}, {}
    for folder, of in records.items():
        whose[folder] = {judge.commit_of(of.get(name)) for name in sets.OF_A_BUILD} - {None}
        for record in of.values():
            if commit := judge.commit_of(record):
                servers.setdefault(str(record["source"].get("worldserver_sha256")), set()).add(commit)
        with suppress(*sets.UNREAD):  # if it is this build's, `of` says so
            sessions[folder] = sets._sessions(of["state.json"])
    for folder, of in records.items() if by_server else ():
        server = of.get("report.json", {}).get("build")
        if whose[folder] or not judge.HASH.fullmatch(str(server)):
            continue
        whose[folder] = servers.get(server, set())
        if not whose[folder]:
            unknown[folder] = (f"; its report names the server {server[:8]} and no build, so it counts as this one's "
                               "until a run in this data folder names that server beside its own")
        elif build not in whose[folder]:
            others[folder] = (f"{folder.name} names the server of build {' and '.join(sorted(whose[folder]))}, and it "
                              "is let go")
    folders = [path for path in records if worlds.FOLDER.match(path.name)]
    first = next((n for n, path in enumerate(folders) if build in whose[path]), len(folders))
    before = folders[:max((n + 1 for n in range(first) if whose[folders[n]]), default=0)]
    return Runs({*records} - {*before} - {*others}, folders, sessions, _realms(records), unknown, [
        f"{path.name} names no build that can be read, and it is taken for another one's: a run of that came after it "
        "and before this build's first. Nobody asked how its worlds ended"
        for path in before if not whose[path]] + [*others.values()])


def _done(folder: Path, ours: bool) -> str:
    """When a run was over, by its records: this build's by the last of them, another's by the first, since somebody may
    judge it anew later. The judge keeps the old report beside the new one."""
    times = [path.stat().st_mtime for path in (*(folder / name for name in (*sets.OF_A_BUILD, *READINGS)),
                                               *folder.glob("report.*.json")) if path.is_file()]
    return worlds.stamp((max if ours else min)(times)) if times else "9"


def _home(records: dict[str, dict], realm: Path) -> Path:
    """The logs folder of the realm in which a run of this build is asked for its worlds."""
    report = next((records[name] for name in ("report.json", *sets.OF_SHOWN) if name in records), None)
    return sets._realm(report, realm)


def _claimed(at: str, done: str, claims: list[tuple[str, str]]) -> bool:
    return at <= done or any(start <= at <= end for start, end in claims)


def _end(world: worlds.World) -> str:
    return "never came up" if not world.up else "in order" if world.ended else "without a last word"


def between(files: Files, runs: Runs, mine: list[sets.Kept], realm: Path,
            behind: bool = False) -> tuple[Found, set[Path]]:
    """The worlds and crash dumps between another build's runs and this one's that no run claims: somebody started those
    without a run's folder. The page names each, and if any crashed, one line signs them all (PM, 2027-01-02). `behind`:
    also those between this build's runs and another's next one. Until now only the shorter rule asked for these, as for
    those of the run before, and there no line lifts a crash. So it leaves them to that run. Whoever asks for them anew
    leaves the paths out that this gives back, and every other check still counts them.

    A run claims each that began before it was over, and what its sessions were played in. Of another build's session
    that no run was played in, that is only the first world, if it came soon and the state says that it booted. This
    build's sets that went on beside another build's run claim every one from there to the next run.

    Only a run of this realm claims anything here. Of another build's that has to be known, or its worlds are named.
    One of this build claims where its own check looks for its worlds, so that somebody asks for each (PM, 2027-01-02).
    """
    try:
        return _between(files, runs, mine, realm, behind)
    except sets.UNREAD as error:
        return Found([f"the worlds between two builds can't be read ({type(error).__name__}: {error})"], {}, []), set()


def _between(files: Files, runs: Runs, mine: list[sets.Kept], realm: Path, behind: bool) -> tuple[Found, set[Path]]:
    said, fallen, claims, apart = [], [], [], set()
    ours, starts = {its.folder for its in mine}, worlds.outputs(realm).values()
    here = {its.folder for its in mine if _home(its.records, realm) == realm} | {
        folder for folder, of in runs.realms.items() if folder not in ours and of == {realm}}
    for folder, of in ((folder, of) for folder in here for of in runs.sessions.get(folder, [])):
        start, soon = (f"{at:{worlds.STAMP}}" for at in (of.start, of.start + worlds.SOON))
        if folder in ours:
            claims.append((start, min(_done(folder, True), worlds.times(folder, [start])[1][1])))
        elif of.played:
            claims.append((start, f"{of.played:{worlds.STAMP}}"))
        elif of.booted:  # a runner that was stopped while the start was held may have had no world
            claims += [(at, at) for at in starts if start <= at <= soon][:1]
    for before, after in zip([None, *runs.dated], [*runs.dated, None]):
        own = before in ours and before in here  # its own check counts every world up to the next run's folder
        if own and (after is None or after in ours or not behind) or before not in ours and after not in ours:
            continue
        done = _done(before, before in ours) if before in here else ""
        span, broke = [(before.name[:15] if before else "", after.name[:15] if after else "9")], set()
        its = worlds.among(files, realm, span)
        for path, at in worlds.fell(realm, span).items():
            whose = next((of for of in reversed(its) if of.began <= at <= worlds.stamp(of.last + SOON)), None)
            if _claimed(whose.began if whose else at, done, claims):
                continue
            apart.add(path)
            broke.add(whose.file if whose else path.name)
            said += [f"{path.name} (a crash without an output)"] * (whose is None)
        for world in its:
            if not _claimed(world.began, done, claims):
                apart.add(realm / world.file)
                broke |= {world.file} if world.broke else set()
                said.append(f"{world.file} ({'CRASHED' if world.file in broke else _end(world)})")
        fallen += sorted(broke)
    return Found([], {("between", str(len(fallen))): Need(
        "crashes of the server between this build's runs and another's, where no run claims them: "
        f"{', '.join(fallen)}; signed only if each was another build's",
        reason="which build it was, and how that is known")} if fallen else {}, [
            f"worlds that no run claims, between this build's runs and another's: {len(said)}: {', '.join(said)}"
        ] if said else []), apart


def of(files: Files, folder: Path, records: dict[str, dict], realm: Path,
       apart=()) -> tuple[Path, list[sets.Session], list[worlds.World], list[str]]:
    """The logs folder of a run's realm, its sessions, every world of its time but for those apart, and what shows a
    crash in one."""
    home, state = _home(records, realm), records.get("state.json")
    sessions = sets._sessions(state) if state is not None else []
    starts = [f"{of.start:{worlds.STAMP}}" for of in sessions]
    its = [world for world in worlds.of(files, folder, home, starts) if home / world.file not in apart]
    return home, sessions, its, worlds.crashed(its, folder, home, starts, apart)


def _by_report(files: Files, folder: Path, records: dict[str, dict], its: list[worlds.World],
               shown: bool) -> tuple[list[str], Needs]:
    """What stands against the worlds of a run that keeps no state, and what those need: stimuli name the logs that they
    kept of each in their report, and a restart test lists each output (PM, 2027-01-02)."""
    report = records.get("report.json") or records.get("progress.json") or {}
    native, listed = report.get("native_logs") or {}, report.get("worlds")
    count, perhaps, until = sets._had(folder, records)
    sessions = {name: of for name, of in native.items() if isinstance(of, dict)}  # an older kind names one world's here
    logs, gone = sets._logs(files, folder, sessions, False, shown) if listed is None else ([], [])
    there = sum(world.began <= until for world in its)
    lost = {f"{folder.name}/{of['out']}": f"{folder.name}: {of['out']} is gone" for of in listed or []
            if of["out"] not in {world.file for world in its}}
    if there + len(lost) < count:
        lost[folder.name] = f"{folder.name}: {there} outputs of its worlds for {count} sessions"
    against, needs = worlds.ended(its + logs, folder)
    needs |= sets._one_more(folder, there, count, perhaps)
    if shown:
        return [*lost.values(), *gone, *against], needs
    return gone + against, needs | {("crash", name, "none"): Need(f"{why}; {worlds.CAUSE}", reason="the cause")
                                    for name, why in lost.items()}


def asked(files: Files, folder: Path, records: dict[str, dict], home: Path, sessions: list[sets.Session],
          its: list[worlds.World], shown: bool = False,
          rests: bool = False) -> tuple[list[worlds.World], list[str], Needs]:
    """The worlds that the runs in a folder were played in, as its state has them, what stands against all the worlds of
    its time, and what those need: one whose output is gone needs a line too. `shown`: a pass rests on that run, and
    then no line helps. `rests`: a log that it kept has to be there all the same, as the shorter rule always asked."""
    if sessions:
        return sets._sets_worlds(files, folder, home, sessions, decides=False, shown=shown, rests=rests)
    return [], *(worlds.ended(its, folder) if "state.json" in records else _by_report(
        files, folder, records, its, shown))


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


def check(files: Files, run: Path, report: dict, dungeon: str, build: str, signed: Path) -> Found:
    """Whether it did in every run of the build, beside the sets in `run`."""
    found, seen, every = Found([], {}, []), [], {}
    try:
        realm, runs = worlds.logs(report), since(files, run.parent, build, by_server=True)
        kept, damaged, rests = sets._kept(files, run, dungeon, build, runs.folders, READINGS)
        shown = {run, *(run.parent / name for name in sets._named(report))}
    except Refused as error:
        return Found(error.reasons, {}, [])
    except sets.UNREAD as error:
        return Found([f"report.json: an entry of it can't be read ({type(error).__name__}: {error})"], {}, [])
    found.bad.extend(damaged)
    mine = [its for its in kept.values() if not its.another]
    newest = newest_test(mine, dungeon)
    free, apart = between(files, runs, mine, realm, behind=True)
    for folder, records, _ in mine:
        try:
            home, sessions, its, crashed = of(files, folder, records, realm, apart)
            against, needs = ([], {}) if folder.name == newest else asked(
                files, folder, records, home, sessions, its, folder in shown or f"-{dungeon}-stim-" in folder.name)[1:]
        except sets.UNREAD as error:
            found.bad.append(unread(folder, error))
            continue
        found.bad.extend([*(why + runs.unknown.get(folder, "") for why in crashed), *against])
        found.needs.update({key: need for key, need in needs.items() if home / key[1] not in apart})
        seen.append((home, its))
        every.update(ends(its, folder.name == newest))
    found.rests.extend([*rests, *runs.rests, told(every, len(mine)), no_dumps(seen)])
    hung = hangs.check(files, seen, signed)
    return Found(found.bad + free.bad + hung.bad, found.needs | free.needs | hung.needs,
                 found.rests + free.rests + hung.rests)
