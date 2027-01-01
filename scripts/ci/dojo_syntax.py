#!/usr/bin/env python3
"""Compiles the dojo's training code for errors only (-fsyntax-only): no objects, no linking.

    dojo_syntax.py CORE BUILD SERIES
        CORE    the core's source with mod-playerbots, mod-dungeon-clear, mod-leeroy and mod-dojo in modules/
        BUILD   its build folder, configured with the dojo's three switches, PLAYERBOTS_INTEGRATION_TESTS and
                CMAKE_EXPORT_COMPILE_COMMANDS on
        SERIES  the folder of the dojo's own playerbots patches, applied in CORE

The build workflow's normal build leaves the switches off, so the preprocessor drops nearly all of that code. The files
come from four rules (`choose`). The check fails on any error, and whenever it can't show that it read the training
code (`problems`, `blind`), or compiled fewer files than it chose. Warnings are counted, never failed on.

It doesn't see Windows macros, what only MSVC refuses, linker errors, a block whose condition names no DOJO_ switch
(PLAYERBOTS_ in the series' files), or a playerbots file that the series leaves alone and that breaks on a header the
series changes."""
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
# What the playerbots series' test scenarios ask for (configure.ps1 -IntegrationTests): without it they are empty.
SCENARIOS = "PLAYERBOTS_INTEGRATION_TESTS"
# The fewest files each rule may find: those of 2026-12-24, with the series' test scenarios. A rule that finds fewer has
# lost its files. Lower a number only in a pull request that says which file went and why.
FLOORS = {"a DOJO_ switch in Runtime/": 28, "a DOJO_ switch outside Runtime/": 2, "the dojo's playerbots series": 16,
          "ollama-chat or transmog left out": 2}
CONTROL = f"#if {' && '.join(SWITCHES)} && defined({SCENARIOS})\n#error the control file\n#endif\n"
CONDITIONAL = re.compile(r"^[ \t]*#[ \t]*(?:el)?if(?:n?def)?\b(.*)$", re.M)
MESSAGE = re.compile(r"^(?P<file>.+?):(?P<line>\d+):\d+: (?P<kind>fatal error|error|warning): (?P<text>.*)$", re.M)


def series_files(series: Path) -> list[str]:
    """The .cpp files the series changes, its test scenarios among them."""
    return sorted({name for patch in series.glob("*.patch")
                   for name in re.findall(r"^\+\+\+ b/(\S+\.cpp)$", patch.read_text(encoding="utf-8"), re.M)})


def choose(core: Path, entries: dict[Path, dict], series: Path) -> dict[str, list[Path]]:
    """The files that only a dojo build compiles, or compiles differently, by the rule that finds them."""
    playerbots, leeroy = core / "modules" / "mod-playerbots", core / "modules" / "mod-leeroy"
    runtime = core / "modules" / "mod-dojo" / "src" / "Runtime"
    switched = sorted(path for path in entries if "-DDOJO_" in entries[path]["command"])
    return dict(zip(FLOORS, (
        [path for path in switched if runtime in path.parents],
        [path for path in switched if runtime not in path.parents],
        [playerbots / name for name in series_files(series)],
        sorted(path for path in entries if leeroy in path.parents and re.search(
            r"\bLEEROY_HAS_(OLLAMA_FILTER|TRANSMOG)\b", path.read_text(encoding="utf-8"))))))


def conditionals(path: Path) -> list[str]:
    """What the file's conditionals ask, each on one line."""
    return CONDITIONAL.findall(path.read_text(encoding="utf-8").replace("\\\n", " "))


def asked(path: Path, prefix: str = "DOJO_") -> set[str]:
    """The names with this prefix that the file's conditionals ask for, without those it defines itself. The three
    switches count even then: a file that gives one a fallback of 0 would drop its own block."""
    names = {name for line in conditionals(path) for name in re.findall(rf"\b{prefix}\w+", line)}
    own = re.findall(rf"^[ \t]*#[ \t]*define[ \t]+({prefix}\w+)", path.read_text(encoding="utf-8"), re.M)
    return names - (set(own) - set(SWITCHES))


def included(path: Path) -> set[str]:
    """The names, without a folder, of the headers the file includes itself."""
    return {Path(name).name for name in re.findall(r'^[ \t]*#[ \t]*include[ \t]+"([^"]+)"',
                                                   path.read_text(encoding="utf-8"), re.M)}


def folders(entry: dict) -> list[Path]:
    """Where the entry's compiler looks for headers."""
    words = shlex.split(entry["command"])
    after = [word for flag, word in zip(words, words[1:]) if flag in ("-I", "-isystem", "-iquote")]
    return [Path(entry["directory"], name) for name in after + [w[2:] for w in words if re.match("-I.", w)]]


def problems(core: Path, entries: dict[Path, dict], chosen: dict[str, list[Path]]) -> list[str]:
    """Why a pass would say nothing."""
    out = [f"{name}: {len(chosen[name])} file(s), at least {floor} expected" for name, floor in FLOORS.items()
           if len(chosen[name]) < floor]
    files = {path for paths in chosen.values() for path in paths}
    out += [f"{path.name}: it is not in the build" for path in sorted(files - set(entries))]

    # Every file of the two modules that asks for a switch is compiled with it, wherever the file is.
    training, runtime = SWITCHES[0], core / "modules" / "mod-dojo" / "src" / "Runtime"
    on = {path: set(re.findall(r"-D(DOJO_\w+)=1(?!\S)", entries[path]["command"])) for path in entries}
    ours = [path for module in ("mod-dojo", "mod-leeroy")
            for path in sorted((core / "modules" / module / "src").rglob("*"))
            if path.is_file() and path.suffix != ".md"]
    headers = [path for path in ours if path.suffix in (".h", ".hpp")]
    for path in ours:
        names = asked(path)
        if path in headers:
            readers = [p for p in files & set(entries) if path.name in included(p)] if names else []
            out += [f"{path.name}: no file that sets {name} includes it"
                    for name in sorted(names.difference(*(on[p] for p in readers)))]
            continue
        if path in entries:
            out += [f"{path.name}: {name} is not 1 for it" for name in sorted(names - on[path])]
        elif names or runtime in path.parents:
            out.append(f"{path.name}: it is not in the build")
        needs = {training} if runtime in path.parents else on.get(path, set())
        out += [f"{path.name}: no conditional of it names {name}" for name in sorted(needs - names)]

    # A file of the series is compiled with what it asks for: a test scenario is empty without its switch.
    for path in chosen["the dojo's playerbots series"]:
        if path in entries:
            given = set(re.findall(r"-D(PLAYERBOTS_\w+)", entries[path]["command"]))
            out += [f"{path.name}: {name} is not set for it" for name in sorted(asked(path, "PLAYERBOTS_") - given)]

    # A block behind __has_include drops out without a word when its header is gone.
    for path in sorted(files & set(entries)):
        places = folders(entries[path])
        names = included(path)
        for reader in [path, *(header for header in headers if header.name in names)]:
            for name in re.findall(r'__has_include[ \t]*\([ \t]*["<]([^">]+)', "\n".join(conditionals(reader))):
                if not any((place / name).is_file() for place in [reader.parent, *places]):
                    out.append(f"{reader.name}: {name} is not in its include folders, so its block goes unread: "
                               "the patch that brings it goes to main first, or into the same pull request")
    return list(dict.fromkeys(out))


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
    """Whether the compiler accepts, with the entry's flags, a file that is an error once all three switches and the
    scenarios' are on."""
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
    with_all = next((p for p in chosen["a DOJO_ switch in Runtime/"]
                     if all(f"-D{s}=1" in shlex.split(entries[p]["command"]) for s in SWITCHES)), None)
    if with_all is None or blind(entries[with_all]):
        print("::error::this check sees nothing:", "no file gets all three switches" if with_all is None else
              "the compiler accepted the control file, which is an error with the switches on")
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
