#!/usr/bin/env python3
"""What refuses the release of a judged dungeon: its sets' report, Strand of the Ancients' own test, the worlds that
both ran in and what the PM signed (`report`), and patch numbers below an installed one (`numbers`). The checks are in
release_checks/.

It only reads, and names every reason. A yes prints everything it rests on."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import NamedTuple

sys.dont_write_bytecode = True  # it is started in the live checkout
sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_checks import approvals, beside, judge, numbers, restart, sets, strand, worlds  # noqa: E402
from release_checks.approvals import Refused  # noqa: E402


class Yes(NamedTuple):
    used: dict[str, str]  # the approval lines, each with what it allows
    rests: list[str]
    judged_rest: bool  # whether live gets the judged rest settings, by the reading of a full run's mana


def _strand(files: approvals.Files, repo: Path, runs: list[Path], report: dict, build: str) -> approvals.Found:
    """Strand's own test, in the folder that was named and in the sets' own."""
    commit = realm = None
    try:
        commit, _ = sets.commits(repo, report, build)
        realm = worlds.logs(report)
    except sets.UNREAD:
        pass  # the sets' own check says so
    return strand.check(files, runs, report.get("source"), realm, lambda folder: judge.ask(
        repo, commit, strand.FINISHED, folder) if commit else dict(error="nobody knows the judge"))


def check_report(repo, run, digest: str, runs, signed, build: str, dungeon: str) -> Yes:
    """What the release of `dungeon` as `build` rests on. Refused, with every reason, if the sets' report in `run`, the
    one with this hash, is no whole pass, if Strand's runs in `runs` are none, or if a line lacks in `signed`."""
    files, run, signed = approvals.Files(), Path(run).resolve(), Path(signed)
    if (found := files.sha(run / "report.json")) != digest:
        raise Refused([f"report.json has the sha256 {found}, not {digest}"])
    report = files.json(run / "report.json")
    if not isinstance(report, dict):
        raise Refused(["report.json holds no report"])
    mine = sets.check(files, Path(repo), run, report, build, dungeon)
    test = _strand(files, Path(repo), [run.parent, Path(runs)], report, build)
    after = restart.check(files, run, report, dungeon)
    more = after.needs | beside.needs(report["source"] if isinstance(report.get("source"), dict) else {})
    used, wrong = approvals.signed(files, approvals.findings() | mine.needs | test.needs | more, signed, build, digest)
    if bad := mine.bad + test.bad + after.bad + wrong:
        raise Refused(bad)
    files.unchanged()
    return Yes(used, [*mine.rests, *test.rests, f"approvals {files.sha(signed)}"],
               any(beside.JUDGED_REST in why for why in used.values()))


def _report(args: argparse.Namespace) -> None:
    yes = check_report(args.repo, args.run, args.sha, args.strand, args.approvals, args.build, args.dungeon)
    print("\n".join(yes.rests))
    for line, why in yes.used.items():
        print(f"  used: {line}\n    for: {why}")


def _numbers(args: argparse.Namespace) -> None:
    for module, names in numbers.check_journal(Path(args.repo), Path(args.journal), args.build, args.live).items():
        count = f"{len(names)} patch{'es go' if len(names) > 1 else ' goes'} in: {', '.join(names)}"
        print(f"{module}: {count if names else 'nothing goes in'}")


COMMANDS = {
    "report": (_report, "the sets' report", dict(
        repo="the repository that holds main", run="the sets' folder", sha="its report's sha256",
        strand="the folder of Strand's runs", build="the judged build's commit",
        dungeon="its key, brc for Blackrock Caverns", approvals="the PM's signed lines")),
    "numbers": (_numbers, "the planned patches", dict(
        repo="the repository that holds main", journal="the plan of ac-release-patches.py",
        build="the judged build's commit", live="live's commit before the import"))}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (does, about, wanted) in COMMANDS.items():
        command = commands.add_parser(name, help=about)
        command.set_defaults(does=does)
        for argument, what in wanted.items():
            command.add_argument(f"--{argument}", required=True, help=what)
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
