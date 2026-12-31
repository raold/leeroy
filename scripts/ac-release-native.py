#!/usr/bin/env python3
"""What refuses the release of a judged dungeon: its sets' report (`check_report`), Strand of the Ancients' own test
(`check_strand`) and the patches it ran with (`check_series`), and patch numbers below an installed one
(`check_numbers`). It only reads, and names every reason.

What the machine's guard held and what the stimuli's lines say is asked of the judge's own commit, taken out of the
repository into a folder of its own: never of this checkout's copy, which may be older or newer."""
from __future__ import annotations

import argparse
from functools import partial
import hashlib
import io
import json
from pathlib import Path
from typing import Callable, NamedTuple
import re
import subprocess
import sys
import tarfile
import tempfile

KIND = re.compile(r"dojo-([a-z]+)-sets")
COMMIT = re.compile(r"[0-9a-f]{40}")
MAIN = "refs/remotes/origin/main"
GOOD_GATES = ("pass", "report")
IMPORTED = ("mod-playerbots", "mod-dungeon-clear", "mod-individual-progression")  # the series that the release brings
WORDS = 4  # of a reason, at least
# What no report holds and the PM may allow all the same, each by its id. Any other id refuses, or a typo would look like
# an approval (PM, 2026-12-30).
FINDINGS = {"bots-inside": "bots stand inside a dungeon or raid at the release, but never in the released one"}
NAMES = dict(merges=2, rows_unknown=1, strand=1, strand_patch=2, finding=1)  # the words of a line that name its thing
HALTED = re.compile(r"^Halting process\.\.\.\s*$", re.M)  # the core's last word, at an orderly end alone
# How the runner of Strand's test begins the error of a boot that was refused, before any world.
NO_BOOT = ("the live realm stops SotA acceptance before a boot: ", "fg_game: ", "preflight did not pass: ")
# Runs in the judge's own code: argv is its dojo/, the realm's data folder, the sets' folder and the table's key.
ASK = r'''
import json, sys
from pathlib import Path
from types import SimpleNamespace
dojo, data, run, key = sys.argv[1:]
sys.path.insert(0, dojo)
from leeroy_dojo.realm import sets
source = json.loads((Path(run) / "report.json").read_text(encoding="utf-8"))["source"]
layout, table = SimpleNamespace(data=data), sets.TABLES[key]
def ask(what, *args):
    try:
        return dict(said=what(*args))
    except Exception as error:
        return dict(error=f"{type(error).__name__}: {error}")
def last():
    found = sets.stim_report(layout, table, source)
    return found and found["stimuli_report"]
folders = [run, *sorted(str(p) for p in (Path(data) / "runs").glob(f"*-{key}-stim-*"))]
print(json.dumps(dict(voids={Path(f).name: ask(sets.voids, Path(f)) for f in folders}, last=ask(last),
                      failing=ask(sets.failing, layout, table, source),
                      uncleared=ask(sets.uncleared, layout, table, source))))
'''


class Refused(RuntimeError):
    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


class Need(NamedTuple):
    """What an approval line may sign. `why`: what it is; `required`: refused without one; `proves`: the line names an
    evidence file instead of a reason, and this says what the file lacks."""
    why: str = ""
    required: bool = True
    proves: Callable[[Path], str | None] | None = None


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _on_main_line(repo: Path, commit: str) -> bool:
    """Whether it was main itself once, not only a commit of a branch that was merged."""
    return commit in _git(repo, "rev-list", "--first-parent", MAIN).stdout.decode("ascii", "replace").split()


def _on_main(repo: Path, commit: str) -> bool:
    return _git(repo, "merge-base", "--is-ancestor", commit, MAIN).returncode == 0


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _ask_judge(repo: Path, commit: str, run: Path, key: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="leeroy-release-judge-") as temporary:
        packed = _git(repo, "archive", "--format=tar", commit, "dojo/leeroy_dojo")
        if packed.returncode:
            raise Refused([f"judge: {commit[:8]} has no dojo/ to ask"])
        with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as tar:
            tar.extractall(temporary, filter="data")
        done = subprocess.run([sys.executable, "-I", "-B", "-c", ASK, str(Path(temporary) / "dojo"),
                               str(run.parent.parent), str(run), key],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
    if done.returncode:
        why = (done.stderr.strip().splitlines() or ["no word"])[-1]
        raise Refused([f"judge: {commit[:8]} could not be asked: {why}"])
    return json.loads(done.stdout)


def _plain(report: dict) -> list[str]:
    """What the report says of itself. A field that is missing refuses as a wrong one does."""
    wanted = dict(ok=True, left={}, paused=None, void_error=None)
    bad = [f"{name}: {report.get(name, 'missing')!r}, not {value!r}" for name, value in wanted.items()
           if name not in report or type(report[name]) is not type(value) or report[name] != value]
    bad += [f"{name}: {report[name]!r}" for name in ("partial", "error", "shutdown_error") if name in report]
    bad += [f"{name}: missing or no list" for name in ("voids", "gates", "merges", "rows_unknown")
            if not isinstance(report.get(name), list)]
    gates = report.get("gates") if isinstance(report.get("gates"), list) else []
    if not gates:
        bad.append("gates: none judged")
    bad += [f"gates: {gate.get('name')} {gate.get('verdict')}" for gate in gates
            if gate.get("verdict") not in GOOD_GATES]
    bad += [f"world_ended: no reason for the one {end.get('when')}" for end in report.get("world_ended") or []
            if not str(end.get("reason") or "").strip()]
    return bad


def _commits(repo: Path, report: dict, build: str) -> tuple[str | None, list[str]]:
    """The judge's commit, or None, and what is wrong with it or with the build."""
    source = report.get("source") if isinstance(report.get("source"), dict) else {}
    revisions, bad = source.get("revisions") or {}, []
    if not source:
        bad.append("source: missing")
    if revisions.get("source") != build:
        bad.append(f"the report's build is {revisions.get('source')}, not {build}")
    bad += [f"{name}: {commit} is no clean commit" for name, commit in revisions.items()
            if not COMMIT.fullmatch(str(commit))]
    judge = source.get("judge")
    if judge is None or judge != report.get("judged_by") or not COMMIT.fullmatch(str(judge)):
        return None, [*bad, f"judge: source names {judge}, judged_by {report.get('judged_by')}"]
    if not _on_main(repo, judge):
        return None, [*bad, f"judge: {judge[:8]} is not on origin/main"]
    if _git(repo, "merge-base", "--is-ancestor", build, judge).returncode:
        return None, [*bad, f"judge: {judge[:8]} does not follow the build"]
    return judge, bad


def _runs(report: dict, run: Path, said: dict) -> list[str]:
    """What the judge's own code says of the run's folder and of every stimulus run beside it."""
    listed, bad = {void.get("plan") for void in report.get("voids") or []}, []
    used = report.get("stimuli_report")
    for folder, found in said["voids"].items():
        if "error" in found:
            bad.append(found["error"])
        elif folder == run.name:
            bad += [f"held by the guard and not in the report's voids: {plan}" for plan in found["said"]
                    if plan not in listed]
        elif folder == used and found["said"]:
            bad.append(f"stimuli_report: the guard held {folder}")
    last = said["last"]
    if used is None or last.get("said") != used:
        there = last.get("said") or last.get("error") or "none"
        bad.append(f"stimuli_report: {used}, but the build's last run is {there}")
    try:
        kept = json.loads((run.parent / str(used) / "report.json").read_text(encoding="utf-8"))
        if kept.get("ok") is not True:
            bad.append(f"stimuli_report: {used} did not pass")
    except (OSError, ValueError):
        bad.append(f"stimuli_report: {used} has no report")
    bad += [said[what]["error"] for what in ("failing", "uncleared") if "error" in said[what]]
    bad += [f"failing stimulus line, {gate} in {folder}: {detail}"
            for gate, by in (said["failing"].get("said") or {}).items() for folder, detail in by.items()]
    bad += [f"lines nobody could read and no person cleared, in {folder}"
            for folder in said["uncleared"].get("said") or {}]
    return bad


def _signed(needs: dict[tuple[str, ...], Need], path: Path) -> tuple[dict[str, str], list[str]]:
    """The approval lines that fit, each with what it allows, and what is missing or fits nothing."""
    used, bad, met = {}, [], set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        what, *rest = line.split()
        names = NAMES.get(what, 0)
        key = (what, *rest[:names])
        need = needs.get(key) if names else None
        if need is None:
            wrong = "anything here that it fits"
        elif need.proves is None:
            wrong = None if len(rest) >= names + WORDS else "a reason of at least four words"
        elif len(rest) != names + 2:
            wrong = "one evidence file and its sha256 behind the name"
        else:
            proof = Path(rest[-2])
            wrong = need.proves(proof) if proof.is_file() and _sha(proof) == rest[-1] else (
                f"its evidence {proof.name} with that hash")
        if wrong or key in met:
            bad.append(f"approvals: a line lacks {wrong}: {line}" if wrong else f"approvals: twice: {line}")
        else:
            met.add(key)
            used[line] = need.why
    bad += [f"{key[0]}: no signed line for {' '.join(key[1:])}" + (f" ({need.why})" if need.why else "")
            for key, need in needs.items() if need.required and key not in met]
    return used, bad


def _report_needs(report: dict) -> dict[tuple[str, ...], Need]:
    """What in the sets' report only a person can decide."""
    needs = {("merges", str(m["number"] or "none"), m["commit"]): Need() for m in report.get("merges") or []}
    return needs | {("rows_unknown", folder): Need(proves=lambda proof: None)
                    for folder in report.get("rows_unknown") or []}


def check_report(repo, run, digest: str, strand, approvals, build: str) -> dict[str, str]:
    """The approval lines that were used, each with what it allows. Refused, with every reason, if the report is no
    whole pass of `build` or Strand's runs in `strand` are none."""
    repo, run = Path(repo), Path(run)
    if (found := _sha(run / "report.json")) != digest:
        raise Refused([f"report.json has the sha256 {found}, not {digest}"])
    try:
        return _checked(repo, run, Path(strand), Path(approvals), build)
    except (KeyError, TypeError, AttributeError) as error:
        raise Refused([f"report.json: an entry of it can't be read ({type(error).__name__}: {error})"]) from error


def _checked(repo: Path, run: Path, strand: Path, approvals: Path, build: str) -> dict[str, str]:
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    kind = KIND.fullmatch(str(report.get("kind")))
    bad = _plain(report)
    if not kind or not re.fullmatch(rf"\d{{8}}_\d{{6}}-{kind[1]}-sets-\w+", run.name):
        bad.append(f"kind: {report.get('kind')} in {run.name}")
        kind = None
    judge, wrong = _commits(repo, report, build)
    bad += wrong
    if judge and kind:
        try:
            bad += _runs(report, run, _ask_judge(repo, judge, run, kind[1]))
        except Refused as error:
            bad += error.reasons
    source = report.get("source") if isinstance(report.get("source"), dict) else {}
    wrong, needs, ran = check_strand(strand, source.get("revisions") or {})
    bad += wrong
    if ran:
        wrong, patches = check_series(repo, ran, build)
        bad += wrong
        needs |= patches
    needs |= _report_needs(report) | {("finding", name): Need(what, required=False) for name, what in FINDINGS.items()}
    used, wrong = _signed(needs, approvals)
    if bad + wrong:
        raise Refused(bad + wrong)
    return used


class StrandRun(NamedTuple):
    name: str
    before: str  # when the next run began, as its folder says it
    source: dict
    size: int
    matches: int
    probe: bool
    parts: tuple  # its AB baseline, no-strand control, switch-off control and led case: whether each was in it
    passed: bool
    lost: bool  # a match of it is over that the bots lost
    broke: str | None  # the error that it ended on, or the matches in it that nobody can judge
    booted: bool  # whether that can be a world's doing


def _revisions(record: dict) -> dict:
    """The commits that a record of a run names, each of them clean."""
    said = record["source"]["revisions"]
    if not all(COMMIT.fullmatch(said[name]) for name in {"source", "core", "playerbots", *said}):
        raise ValueError("no clean commits")
    return said


def _strand_run(folder: Path, before: str) -> StrandRun:
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    parts = tuple(report[part] for part in ("ab_baseline", "negative", "switch_off", "led"))
    _revisions(report)
    if (report["kind"] != "dojo-sota-acceptance"
            or any(type(report[count]) is not int for count in ("size", "matches"))
            or any(type(flag) is not bool for flag in (*parts, report["probe"], report["ok"], report["stopped"]))
            or any(type(case[what]) is not list for case in report["cases"]
                   for what in ("plumbing_problems", "behavior_problems"))):
        raise ValueError("no report of Strand's test")
    said = [f"{name}: {report[name]}" for name in ("error", "shutdown_error") if name in report]
    if not report["stopped"]:
        said.append("its world did not stop")
    said += [f"nobody can judge {case['name']}" for case in report["cases"] if case["plumbing_problems"]]
    broke = "; ".join(said) or None
    lost = any(case["behavior_problems"] for case in report["cases"])
    return StrandRun(folder.name, before, report["source"], report["size"], report["matches"], report["probe"], parts,
                     report["ok"] and broke is None and not lost, lost, broke,
                     len(said) != 1 or not str(report.get("error")).startswith(NO_BOOT))


def _another_build(folder: Path, builds: list[dict], proof: Path) -> str | None:
    """What this evidence lacks to show that a run without a readable report was none of these builds'. It is a record
    in the run's own folder, and none there may name one of them. A folder that doesn't show its build is this
    build's."""
    named = {}
    for path in folder.glob("*.json"):
        try:
            named[path.name] = _revisions(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    others = [name for name, said in named.items()
              if all(any(build.get(part, said[part]) != said[part] for part in said) for build in builds)]
    if proof.resolve().parent == folder.resolve() and proof.name in others and len(others) == len(named):
        return None
    return "a record in its own folder that names another build's commits"


def _no_crash(run: StrandRun, proof: Path) -> str | None:
    """What this evidence lacks to call the run's error plumbing. The report never says whether its world crashed, and a
    crash is no plumbing (B14; PM, 2026-12-30). A refused boot had no world. Any other error needs the output of the
    last world that the run started, with the core's last word."""
    if not run.booted:
        return None
    worlds = sorted(path.name for path in proof.parent.glob("worldserver-*.out")
                    if run.name[:15] <= path.name[12:27] < run.before)
    if proof.name not in worlds[-1:]:
        return "the output of the run's last world, worldserver-<its start>.out"
    if not HALTED.search(proof.read_text(encoding="utf-8", errors="replace")):
        return f"an orderly end of the world in {proof.name}, and a crash is no plumbing"
    return None


def check_strand(runs: Path, judged: dict) -> tuple[list[str], dict[tuple[str, ...], Need], str | None]:
    """Why Strand's registered test is no pass (sota-dojo-gate.md, D2), what a signed line can allow, and the commit
    that it ran on. `judged`: the commits of the judged dungeon's build. The build is the last full run's: its last
    probe, its last 7v7 and the last two full runs each passed, and so did every shorter run of the kind since then. A
    run of the build that ended on an error, or with a match that nobody can judge, is none, once a person signs that it
    was plumbing; but if the bots lost another match in it, it is a lost run all the same. A run whose report can't be
    read refuses, unless a person signs that a record in its folder shows another build."""
    bad, needs, found, unread = [], {}, [], {}
    folders = sorted(runs.glob("*-sota-*"))
    for folder, after in zip(folders, [*(later.name[:15] for later in folders[1:]), "9"]):
        try:
            found.append(_strand_run(folder, after))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            unread[folder] = type(error).__name__

    def full(run):
        return run.size == 15 and run.matches >= 3 and all(run.parts) and not run.probe
    counted = [run for run in found if run.broke is None or run.lost]
    pair = [run for run in counted if full(run)][-2:]
    builds = [judged, *(run.source["revisions"] for run in pair[-1:])]
    needs = {("strand", folder.name): Need(f"it can't be read: {what}", proves=partial(_another_build, folder, builds))
             for folder, what in unread.items()}
    if not pair:
        return ["strand: no full run"], needs, None
    source = pair[-1].source
    if source["revisions"]["core"] != judged.get("core"):
        bad.append(f"strand: its core {source['revisions']['core'][:8]} is not the judged build's, "
                   f"{str(judged.get('core'))[:8]}")
    if any(run.source["revisions"] != source["revisions"] for run in pair):
        bad.append("strand: the last two full runs are of two builds")
    for run in found:
        if run.broke is not None and run.source["revisions"] == source["revisions"]:
            needs["strand", run.name] = Need(run.broke, proves=partial(_no_crash, run))
    for what, size, registered, count in (
            ("probe", lambda run: run.probe, lambda run: True, 1),
            ("7v7", lambda run: run.size == 7 and run.matches >= 1, lambda run: all(run.parts[1:]), 1),
            ("full run", lambda run: run.size == 15 and run.matches >= 1, full, 2)):
        ran = [run for run in counted if size(run) and run.source["revisions"] == source["revisions"]]
        whole = [n for n, run in enumerate(ran) if registered(run)][-count:]
        if len(whole) < count:
            bad.append(f"strand: {len(whole)} {what} of the last full run's build, not {count}")
            continue
        bad += [f"strand: {run.name} did not pass" for run in ran[whole[0]:] if not run.passed]
        bad += [f"strand: {ran[n].name} ran under other settings" for n in whole if ran[n].source != source]
    return bad, needs, source["revisions"]["source"]


def _series(repo: Path, commit: str, module: str) -> dict[str, str]:
    """The module's patches in this commit in their order: each one's content, as git names it, and its file."""
    said = _git(repo, "ls-tree", f"{commit}:patches/{module}").stdout.decode("utf-8", "replace")
    rows = [line.split("\t", 1) for line in said.splitlines()]
    return {what.split()[2]: name for what, name in sorted(rows, key=lambda row: row[1]) if name.endswith(".patch")}


def check_series(repo: Path, strand: str, build: str) -> tuple[list[str], dict[tuple[str, ...], Need]]:
    """T3 of Strand's gate: its build, one of main's, had the playerbots and dungeon-clear patches of the judged one, by
    content and in the same order. The reasons against it, and the patches that a signed line can allow, each with its
    content, so that no line serves for another version. The dojo's own series, in patches/dojo, isn't read."""
    if not _on_main_line(repo, strand):
        return [f"strand: {strand[:8]} is not on origin/main's first-parent line"], {}
    bad, needs = [], {}
    for module in ("mod-playerbots", "mod-dungeon-clear"):
        ran, judged = (_series(repo, commit, module) for commit in (strand, build))
        if not ran or not judged:
            bad.append(f"strand: {module} has no series in {(build if ran else strand)[:8]}")
            continue
        for has, lacks, whose in ((ran, judged, "Strand's"), (judged, ran, "the judged")):
            needs |= {("strand_patch", f"{module}/{name}", blob): Need(f"only in {whose} build")
                      for blob, name in has.items() if blob not in lacks}
        if [blob for blob in ran if blob in judged] != [blob for blob in judged if blob in ran]:
            bad.append(f"strand: {module}'s patches stand in another order in its build")
    return bad, needs


def check_numbers(module: str, series: list[str], missing: list[str], live: list[str]) -> list[str]:
    """Why the module's `missing` patches may not go in: `series` is the judged build's, `live` the one live has."""
    bad = [f"{module}: {name} is missing but not in the build's series" for name in missing if name not in series]
    bad += [f"{module}: live has {name}, the judged build does not" for name in live if name not in series]
    installed = sorted(set(series) - set(missing))
    if missing and installed and min(missing) < installed[-1]:
        bad.append(f"{module}: {min(missing)} would go in below {installed[-1]}, which is installed")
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


def _report(args: argparse.Namespace) -> None:
    used = check_report(args.repo, args.run, args.sha, args.strand, args.approvals, args.build)
    print(f"approvals {_sha(Path(args.approvals))}")
    for line, why in used.items():
        print(f"  used: {line}" + (f"\n    for: {why}" if why else ""))


def _numbers(args: argparse.Namespace) -> None:
    for module, names in check_journal(Path(args.repo), Path(args.journal), args.build, args.live).items():
        count = f"{len(names)} patch{'es go' if len(names) > 1 else ' goes'} in: {', '.join(names)}"
        print(f"{module}: {count if names else 'nothing goes in'}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, does, about, wanted in (
            ("report", _report, "the sets' report", ("repo", "run", "sha", "strand", "build", "approvals")),
            ("numbers", _numbers, "the planned patches", ("repo", "journal", "build", "live"))):
        command = commands.add_parser(name, help=about)
        command.set_defaults(does=does)
        for argument in wanted:
            command.add_argument(f"--{argument}", required=True)
    args = parser.parse_args(argv)
    try:
        args.does(args)
    except (Refused, OSError, ValueError) as error:
        for reason in getattr(error, "reasons", [f"{type(error).__name__}: {error}"]):
            print(f"REFUSED: {reason}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
