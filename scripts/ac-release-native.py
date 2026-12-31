#!/usr/bin/env python3
"""What refuses the release of a judged dungeon: its sets' report (`check_report`), Strand of the Ancients' own test
(`check_strand`) and patch numbers below an installed one (`check_numbers`). It only reads, and names every reason.

What the machine's guard held and what the stimuli's lines say is asked of the judge's own commit, taken out of the
repository into a folder of its own: never of this checkout's copy, which may be older or newer."""
from __future__ import annotations

import argparse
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
WORDS = 4  # of a reason, at least
# What no report holds and the PM may allow all the same, each by its id. Any other id refuses, or a typo would look like
# an approval (PM, 2026-12-30).
FINDINGS = {"bots-inside": "bots stand inside a dungeon or raid at the release, but never in the released one"}
NAMES = dict(merges=2, rows_unknown=1, finding=1)  # how many words of a line name what it signs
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
    if _git(repo, "merge-base", "--is-ancestor", judge, MAIN).returncode:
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
    wrong, needs = check_strand(repo, Path(strand), build)
    bad += wrong
    needs |= _report_needs(report) | {("finding", name): Need(what, required=False) for name, what in FINDINGS.items()}
    used, wrong = _signed(needs, Path(approvals))
    if bad + wrong:
        raise Refused(bad + wrong)
    return used


def check_strand(repo: Path, runs: Path, build: str) -> tuple[list[str], dict[tuple[str, ...], Need]]:
    """Why Strand's registered test is no pass (sota-dojo-gate.md, D2): of the last full run's build, the probe, the 7v7
    and the last two full runs each passed. A run that broke off is none. And what a signed line can allow."""
    found = []
    for folder in sorted(Path(runs).glob("*-sota-*")):
        try:
            report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
            if "error" not in report:
                keys = ("size", "matches", "negative", "ab_baseline", "probe", "switch_off", "led")
                found.append((folder.name, tuple(report[key] for key in keys), report["source"], report))
        except (OSError, ValueError, KeyError) as error:
            return [f"strand: {folder.name} can't be read ({type(error).__name__})"], {}

    def passed(report):
        return (report.get("kind") == "dojo-sota-acceptance" and report.get("ok") is True
                and report.get("stopped") is True)

    def full(shape):
        return shape[0] == 15 and shape[1] >= 3 and shape[2:] == (True, True, False, True, True)
    whole = [run for run in found if full(run[1])]
    if not whole:
        return ["strand: no full run"], {}
    source = whole[-1][2]
    mine = [run for run in found if run[2] == source]
    bad = [f"strand: {name} did not pass" for name, _, its, report in whole[-2:] if its != source or not passed(report)]
    if len(whole) < 2:
        bad.append("strand: one full run, not two")
    for what, wanted in (("probe", lambda s: s[4] is True),
                         ("7v7", lambda s: s[0] == 7 and s[1] >= 1 and s[2] is True and s[5:] == (True, True))):
        if not any(wanted(shape) and passed(report) for _, shape, _, report in mine):
            bad.append(f"strand: no passed {what} of the last full run's build")
    return bad, {}


def check_numbers(module: str, series: list[str], missing: list[str], live: list[str]) -> list[str]:
    """Why the module's `missing` patches may not go in: `series` is the judged build's, `live` the one live has."""
    bad = [f"{module}: {name} is missing but not in the build's series" for name in missing if name not in series]
    bad += [f"{module}: live has {name}, the judged build does not" for name in live if name not in series]
    installed = sorted(set(series) - set(missing))
    if missing and installed and min(missing) < installed[-1]:
        bad.append(f"{module}: {min(missing)} would go in below {installed[-1]}, which is installed")
    return bad


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    report = parser.add_subparsers(dest="command", required=True).add_parser("report", help="the sets' report")
    for name in ("repo", "run", "sha", "strand", "build", "approvals"):
        report.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)
    try:
        used = check_report(args.repo, args.run, args.sha, args.strand, args.approvals, args.build)
    except (Refused, OSError, ValueError) as error:
        for reason in getattr(error, "reasons", [f"{type(error).__name__}: {error}"]):
            print(f"REFUSED: {reason}")
        return 1
    print(f"approvals {_sha(Path(args.approvals))}")
    for line, why in used.items():
        print(f"  used: {line}" + (f"\n    for: {why}" if why else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
