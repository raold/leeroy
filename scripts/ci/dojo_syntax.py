#!/usr/bin/env python3
"""Compiles the dojo's training code for errors only (-fsyntax-only): no objects, no linking.

    dojo_syntax.py CORE BUILD SERIES
        CORE    the core's source with mod-playerbots, mod-dungeon-clear, mod-leeroy and mod-dojo in modules/
        BUILD   its build folder, configured with the dojo's three switches on and CMAKE_EXPORT_COMPILE_COMMANDS=ON
        SERIES  the folder of the dojo's own playerbots patches, applied in CORE

The build workflow's normal build leaves the switches off, so the preprocessor drops nearly all of that code. The files
come from three rules (`choose`). The check fails on any error, and whenever it can't show that it read the training
code: too few files by a rule, a Runtime file without its switches, a control file the compiler accepts, or fewer files
compiled than chosen. Warnings are counted, never failed on. It can't see Windows macros, what only MSVC refuses, or
linker errors."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

SWITCHES = ("DOJO_TRAINING_BUILD", "DOJO_RAID_ACCEPTANCE", "DOJO_OFFLINE_ACCEPTANCE")
# The fewest files each rule may find: those of 2026-12-24. A rule that finds fewer has lost its files, for example to a
# renamed switch. Lower a number only in a pull request that says which file went and why.
FLOORS = {"a DOJO_ switch": 30, "the dojo's playerbots series": 3, "ollama-chat or transmog left out": 2}
CONTROL = f"#if {' && '.join(SWITCHES)}\n#error the control file\n#endif\n"
MESSAGE = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: (?P<kind>fatal error|error|warning): (?P<text>.*)$", re.M)


def series_files(series: Path) -> list[str]:
    """The .cpp files the series changes. Its test scenarios are off in every dojo build."""
    names = {name for patch in sorted(series.glob("*.patch"))
             for name in re.findall(r"^\+\+\+ b/(\S+\.cpp)$", patch.read_text(encoding="utf-8"), re.M)}
    return sorted(n for n in names if not n.startswith("src/Test/"))


def choose(core: Path, entries: dict[Path, dict], series: Path) -> dict[str, list[Path]]:
    """The files that only a dojo build compiles, or compiles differently, by the rule that finds them."""
    playerbots, leeroy = core / "modules" / "mod-playerbots", core / "modules" / "mod-leeroy"
    changed = {playerbots / name for name in series_files(series)}
    rules = (lambda path: re.search(r"-DDOJO_", entries[path]["command"]),
             lambda path: path in changed,
             lambda path: leeroy in path.parents and re.search(r"\bLEEROY_HAS_(OLLAMA_FILTER|TRANSMOG)\b",
                                                               path.read_text(encoding="utf-8")))
    return {name: sorted(filter(rule, entries)) for name, rule in zip(FLOORS, rules)}


def switched_off(path: Path, command: str) -> list[str]:
    """The switches the file's conditionals name, and the training switch in any case, that its command doesn't set."""
    text = path.read_text(encoding="utf-8")
    asked = {name for line in re.findall(r"^[ \t]*#[ \t]*(?:if|ifdef|ifndef|elif)\b(.*)$", text, re.M)
             for name in re.findall(r"\bDOJO_\w+", line)}
    own = set(re.findall(r"^[ \t]*#[ \t]*define[ \t]+(DOJO_\w+)", text, re.M))
    words = shlex.split(command)
    missing = [f"{name} is not 1 for it" for name in sorted(asked - own) if f"-D{name}=1" not in words]
    return missing if SWITCHES[0] in asked else [*missing, f"no conditional of it names {SWITCHES[0]}"]


def problems(core: Path, entries: dict[Path, dict], chosen: dict[str, list[Path]]) -> list[str]:
    """Why a pass would say nothing."""
    out = [f"{name}: {len(chosen[name])} file(s), at least {floor} expected" for name, floor in FLOORS.items()
           if len(chosen[name]) < floor]
    for path in sorted((core / "modules" / "mod-dojo" / "src" / "Runtime").glob("*.cpp")):
        if path not in entries:
            out.append(f"{path.name} is not in the build")
        else:
            out += [f"{path.name}: {why}" for why in switched_off(path, entries[path]["command"])]
    return out


def check(entry: dict, source: Path | None = None) -> subprocess.CompletedProcess:
    """The entry's own compile command, for errors only, on `source` in place of its file."""
    words, argv = iter(shlex.split(entry["command"])), []
    for word in words:
        if word == "-o":
            next(words)
        elif word == "-c":
            argv.append("-fsyntax-only")
        else:
            argv.append(str(source) if source and word == entry["file"] else word)
    if ccache := shutil.which("ccache"):
        argv.insert(0, ccache)
    return subprocess.run([*argv, "-Wno-error"], cwd=entry["directory"], capture_output=True, encoding="utf-8",
                          errors="replace")


def blind(entry: dict) -> bool:
    """Whether the compiler accepts, with the entry's flags, a file that is an error once all three switches are on."""
    with tempfile.TemporaryDirectory() as folder:
        control = Path(folder, "control.cpp")
        control.write_text(CONTROL, encoding="utf-8")
        result = check(entry, control)
    return result.returncode == 0 or "the control file" not in result.stderr


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    core, build, series = (Path(a).resolve() for a in argv)
    listed = build / "compile_commands.json"
    if not listed.is_file():
        print(f"::error::no {listed.name} in {build}")
        return 1
    entries = {Path(e["file"]).resolve(): e for e in json.loads(listed.read_text(encoding="utf-8"))}
    chosen = choose(core, entries, series)
    for name, paths in chosen.items():
        print(f"{name}: {len(paths)}", *(f"  {p.relative_to(core).as_posix()}" for p in paths), sep="\n")
    if found := problems(core, entries, chosen):
        print(*(f"::error::the check would not read the training code: {why}" for why in found), sep="\n")
        return 1
    with_all = next((p for p in chosen["a DOJO_ switch"]
                     if all(f"-D{s}=1" in shlex.split(entries[p]["command"]) for s in SWITCHES)), None)
    if with_all is None or blind(entries[with_all]):
        print("::error::the control file, an error with all three switches on, was accepted: this check sees nothing")
        return 1

    files = sorted({p for paths in chosen.values() for p in paths})
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        results = list(pool.map(lambda p: check(entries[p]), files))
    errors, warnings, compiled = {}, set(), 0
    for path, result in zip(files, results):
        said = list(MESSAGE.finditer(result.stderr))
        warnings.update(m[0] for m in said if m["kind"] == "warning")
        own = [m for m in said if m["kind"] != "warning"]
        if result.returncode == 0 and not own:
            compiled += 1
            continue
        print(f"== {path.name}: exit code {result.returncode}", result.stderr, sep="\n")
        for m in own:
            errors[m[0]] = m
    root = core.as_posix() + "/"
    for m in errors.values():
        name = m["file"].replace("\\", "/").removeprefix(root)
        print(f"::error file={name},line={m['line']}::{m['text']}")
    print(*sorted(warnings), sep="\n")
    line = (f"The dojo's training code: {compiled} of {len(files)} files compile without an error, "
            f"{len(warnings)} different warnings")
    print(line)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8", newline="\n") as out:
            out.write(line + "\n")
    return 0 if compiled == len(files) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
