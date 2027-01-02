"""What the release of a dungeon's rows rests on outside its runs: that the installers still give the rows that were
played, and that live runs the build that they were played on. Nobody takes either for granted (PM, 2027-01-01)."""
from __future__ import annotations

from pathlib import Path
import re

from .approvals import Files, Found, Refused

BUILDS = "builds"  # the word in the place of a folder: this release builds it
NOTES, NOTED = "phases.json", "worldserver.sha256"  # of a release's folder: its steps, and the server that it built
EXE = "build/bin/RelWithDebInfo/worldserver.exe"  # below live's own checkout
PUT = "release"  # the step that builds it and starts it


def rows(files: Files, folder: Path | None, played: dict[str, str], by: str = "full run") -> Found:
    """The installers' files of today, in `folder`, against those that the full runs, or the sets, were `played` on."""
    found = Found([], {}, [])
    if folder is None:
        found.bad.append("rows: name the folder with the installers' files of today (--sql-out)")
        return found
    there = {path.name for path in folder.iterdir()} if folder.is_dir() else set()
    for name, digest in played.items():
        if name not in there:
            found.bad.append(f"rows: the installers gave no {name}")
        elif (now := files.sha(folder / name)) != digest:
            found.bad.append(f"rows: {name} of the installers has the sha256 {now}, and the {by}s were played on "
                             f"{digest}")
    if played:  # else no full run counts, or the sets name none, which is said already
        found.bad.extend(f"rows: {name} lies with the installers' files, and no {by} was played on it"
                         for name in sorted(there - played.keys()))
        found.rests.append(f"rows: the installers give the {len(played)} files that the {by}s were played on: "
                           + ", ".join(f"{name} {digest}" for name, digest in played.items()))
    return found


def _noted(files: Files, folder: Path) -> str:
    """The hash of the server that this release left running."""
    noted = re.findall(r"\b[0-9a-f]{64}\b", files.read(folder / NOTED).decode("utf-8", "replace"))
    if len(noted) != 1:
        raise Refused([f"{folder.name}: its {NOTED} holds no one hash"])
    return noted[0]


def note(folder: Path, running: str | Path | None, root: Path) -> str:
    """Notes the server that a release left running. `running`: the file of its process. What is noted already is never
    written over."""
    if running is None:
        raise ValueError("the file of live's server can't be seen")
    if Path(running).resolve() != (root / EXE).resolve():
        raise ValueError(f"live's server runs from {running}")
    files = Files()
    now = files.sha(Path(running))
    try:
        with (folder / NOTED).open("x", encoding="utf-8", newline="\n") as file:
            file.write(f"{now}\n")
    except FileExistsError:
        if (noted := _noted(files, folder)) != now:
            raise Refused([f"{folder.name}: its {NOTED} names {noted}, and the server that runs is {now}"]) from None
    return f"{NOTED}: {now}"


def _put_there(files: Files, root: Path, folder: Path, build: str) -> str:
    """Why live runs this build, by the notes of the release that put it there and by its server's own file. Refused, if
    they don't say so. The hash was noted once the new server had been looked at, and any later build has another."""
    name = folder.name
    if (notes := files.record(folder / NOTES)) is None:
        raise Refused([f"{name} has no {NOTES}"])
    steps, kept = notes.get("steps"), notes.get("kept")
    judged = kept.get("judged") if isinstance(kept, dict) else None
    if not isinstance(steps, dict) or not isinstance(judged, dict) or not judged.get("build"):
        raise Refused([f"{name}: its notes don't say which build it put onto live"])
    if judged["build"] != build:
        raise Refused([f"{name} put the build {judged['build']} onto live, not {build}"])
    if undone := [step for step, how in steps.items() if how == "undone"]:
        raise Refused([f"{name}: its step {undone[0]} is undone"])
    if steps.get(PUT) != "done":
        raise Refused([f"{name}: its step {PUT} " + (f"is {steps[PUT]}" if PUT in steps else "never began")])
    try:
        noted = _noted(files, folder)
    except FileNotFoundError:
        raise Refused([f"{name}: no {NOTED}, which is written once its `after` is good"]) from None
    try:
        now = files.sha(root / EXE)
    except OSError as error:
        raise Refused([f"its worldserver.exe can't be read ({type(error).__name__})"]) from error
    if now != noted:
        raise Refused([f"its worldserver.exe is {now}, and {name} noted {noted}"])
    return f"live runs this build: its worldserver.exe {now} is the one that was noted after the release in {name}"


def runs(files: Files, root: Path, said: str | Path | None, build: str) -> Found:
    """Whether live, whose checkout is `root`, runs this build. `said`: the folder of the release that put it there, or
    `builds`."""
    if said is None:
        return Found([f"live: does it run this build? Name the folder of the release that put it there (--live), or "
                      f"`--live {BUILDS}` if this release builds it"], {}, [])
    if str(said) == BUILDS:
        return Found([], {}, ["live does NOT run this build yet: this release has to build it"])
    try:
        return Found([], {}, [_put_there(files, root, Path(said).resolve(), build)])
    except Refused as error:
        return Found([f"live: {why}" for why in error.reasons], {}, [])
