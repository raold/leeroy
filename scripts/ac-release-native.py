#!/usr/bin/env python3
"""What refuses the release of a judged dungeon: its sets' report, Strand of the Ancients' own test, the worlds that
both ran in and what the PM signed (`report`), and patch numbers below an installed one (`numbers`). `restart` reads
only a restart test, right after it ended. The checks are in release_checks/.

A dungeon can also go live by a simpler rule, if the PM signs it: then `report` gets the stimuli's report, and
release_checks/simple.py asks for three cleared full runs in the place of the sets' verdict and the readings. For any
dungeon but Blackrock Caverns it then also asks for the installers' files of today (`--sql-out`) and which release put
the build onto live (`--live`), if this one doesn't build it.

It only reads, and names every reason. A yes prints everything it rests on."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import NamedTuple

sys.dont_write_bytecode = True  # it is started in the live checkout
sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_checks import (approvals, beside, dungeons, judge, live as lives, numbers, restart, sets,  # noqa: E402
                            simple, stood, strand, worlds)
from release_checks.approvals import Refused  # noqa: E402


class Yes(NamedTuple):
    used: dict[str, str]  # the approval lines, each with what it allows
    rests: list[str]
    judged_rest: bool  # whether live gets the judged rest settings: by the reading of a run's mana, or the PM's word
    strand_off: bool  # whether Strand's tactics go live switched off, before their own test has passed
    core: str
    judge: str
    sql: dict[str, str]  # the files of the dungeon's rows, each with its hash, as they were played


def _strand(files: approvals.Files, repo: Path, runs: list[Path], report: dict, build: str,
            without: bool) -> approvals.Found:
    """Strand's own test, in the folder that was named and in the sets' own."""
    commit = realm = None
    try:
        commit, _ = sets.commits(repo, report, build)
        realm = worlds.logs(report)
    except sets.UNREAD:
        pass  # the sets' own check says so
    return strand.check(files, runs, report.get("source"), realm, lambda *asked: judge.ask(
        repo, commit, strand.FINISHED, *asked) if commit else dict(error="nobody knows the judge"), without)


def check_report(repo, run, digest: str, runs, signed, build: str, dungeon: str, sql_out=None, live=None) -> Yes:
    """What the release of `dungeon` as `build` rests on. Refused, with every reason, if the sets' report in `run`, the
    one with this hash, is no whole pass, if Strand's runs in `runs` are none, or if a line lacks in `signed`. Where
    that is the stimuli's report, the simpler rule is asked in the place of the sets and the readings, and it takes a
    line of its own (`simple`). `sql_out` and `live`: as in `lives`. That rule needs both for every dungeon but
    Blackrock Caverns, and whoever gives one of them is asked for both, whatever the report is. Where live runs the
    build already no native code goes in with the rows, so that rule doesn't ask for Strand's test."""
    files, run, signed = approvals.Files(), Path(run).resolve(), Path(signed)
    if (found := files.sha(run / "report.json")) != digest:
        raise Refused([f"report.json has the sha256 {found}, not {digest}"])
    report = files.record(run / "report.json")
    without = bool(approvals.said(files, signed, "without", "strand"))
    other = str(report.get("kind")).endswith("-stim") and dungeon != dungeons.FIRST
    if str(report.get("kind")).endswith("-stim"):
        words = approvals.said(files, signed, "simple")
        mine, sql = simple.check(files, Path(repo), run, report, build, dungeon, signed, words)
        parts, report, played = [mine], simple.named(report), "full run"
    else:
        every = stood.check(files, run, report, dungeon, build, signed)  # first: it finds the worlds that are no run's
        parts, sql = [sets.check(files, Path(repo), run, report, build, dungeon), restart.check(
            files, run, report, dungeon), beside.check(files, run, report, dungeon, signed)], report.get("sql")
        said = [line for part in parts for line in part.rests]
        parts.append(every._replace(rests=[line for line in every.rests if line not in said]))
        played = "set"
    if other or sql_out or live:
        parts += [lives.rows(files, sql_out and Path(sql_out), sql or {}, played),
                  lives.runs(files, Path(repo), live, build)]
    if not other or live in (None, lives.BUILDS):
        parts.insert(1, _strand(files, Path(repo), [run.parent, Path(runs)], report, build, without))
    needs = approvals.findings()
    for part in parts:
        needs |= part.needs
    used, wrong = approvals.signed(files, needs, signed, build, digest)
    if bad := [*dict.fromkeys(why for part in parts for why in part.bad), *wrong]:
        raise Refused(bad)
    files.unchanged()
    return Yes(used, [*(line for part in parts for line in part.rests), f"approvals {files.sha(signed)}"],
               any(beside.JUDGED_REST in why for why in used.values()) or ("simple", "judged-rest") in {
                   tuple(line.split()[:2]) for line in used}, without,
               report["source"]["revisions"]["core"], report["source"]["judge"], sql)


def _report(args: argparse.Namespace) -> None:
    yes = check_report(args.repo, args.run, args.sha, args.strand, args.approvals, args.build, args.dungeon,
                       args.sql_out, args.live)
    print("\n".join(yes.rests))
    for line, why in yes.used.items():
        print(f"  used: {line}\n    for: {why}")


def _restart(args: argparse.Namespace) -> None:
    files, folder = approvals.Files(), Path(args.run).resolve()
    found = restart.read(files, folder, Path(args.of).resolve())
    if found.bad:
        raise Refused(found.bad)
    files.unchanged()
    print("\n".join(found.rests))
    for key, need in found.needs.items():
        print(f"needs its line too: {' '.join(key)} {need.rest} ({need.why})")
    print(f"nothing lacks in it; its line: restart {folder} {files.sha(folder / restart.FILE)}")
    print("NOT asked here: a long tick, a world without its first line, and a damaged Ticks.log outside the killed "
          "world's time. The release asks for those, too")


def _numbers(args: argparse.Namespace) -> None:
    for module, names in numbers.check_journal(Path(args.repo), Path(args.journal), args.build, args.live).items():
        count = f"{len(names)} patch{'es go' if len(names) > 1 else ' goes'} in: {', '.join(names)}"
        print(f"{module}: {count if names else 'nothing goes in'}")


COMMANDS = {
    "report": (_report, "the sets' report", dict(
        repo="the repository that holds main", run="the sets' folder, or the stimuli's by the simpler rule",
        sha="its report's sha256",
        strand="the folder of Strand's runs", build="the judged build's commit",
        dungeon="its key, brc for Blackrock Caverns", approvals="the PM's signed lines"), dict(
        sql_out="the folder with what the rows' installers write with their own --sql-out today. The simpler rule "
                "needs it and --live, and whoever gives one of them needs the other",
        live=f"the folder of the release that put this build onto live, or {lives.BUILDS} if this release builds it")),
    "restart": (_restart, "a finished restart test, as `report` will read it: what lacks in it", dict(
        run="the restart test's folder",
        of="the stimuli's folder of the same build. With the sets' one, a test from before them isn't named"), {}),
    "numbers": (_numbers, "the planned patches", dict(
        repo="the repository that holds main", journal="the plan of ac-release-patches.py",
        build="the judged build's commit", live="live's commit before the import"), {})}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (does, about, wanted, more) in COMMANDS.items():
        command = commands.add_parser(name, help=about)
        command.set_defaults(does=does)
        for argument, what in wanted.items():
            command.add_argument(f"--{argument}", required=True, help=what)
        for argument, what in more.items():
            command.add_argument(f"--{argument.replace('_', '-')}", help=what)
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
