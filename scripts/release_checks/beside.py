"""What was played beside the sets, each with a line of the PM's: the rounds, without whose yes no set should have
started, and after the sets the three readings (PM, 2026-12-31). The restart test is in restart.py.

A line names a folder and the hash of the report in it, and the report's own fields are asked, never its prose. What
its runner leaves to the PM needs a reason behind the hash. A world that crashed under any of them needs its own line,
as one of the sets' does, and so does each other folder of rounds of the same build that says no yes. Another reading
of the build is named."""
from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Callable

from . import approvals, sets, worlds
from .approvals import Files, Found, Need, Needs, Refused, Told

ROUNDS, LIVE = "dojo-brc-rounds", "dojo-brc-live"
READINGS = dict(corla="corla-human", rest="like-live", clash="clash")  # by the word in the approval line
# How the runner's answers begin. Any other one is the PM's.
WAITS, GOES_ON = "the release waits", "the release goes on, with a note on the beams for the owner"
TO_PM = "two disturbed tries, for the PM"
SHORT_OF_MANA, MANA_HELD = "lost with too little mana", "no pull was lost with too little mana"
CLASH, NO_CLASH = "places to read for a clash", "no line of a clash"
EMPTY = "empty: no proof"  # the clash was played, and nobody knows whether mod-leeroy's rules were on
GOOD = dict(corla=(GOES_ON,), rest=(MANA_HELD, SHORT_OF_MANA), clash=(NO_CLASH,))
FOR_PM = "for the PM"  # what the runner writes behind an answer that doesn't hold for everything
BUILT = ("revisions", "worldserver_sha256", "rows_sha256")  # what makes two runs one build's, on the same rows
STOPPED = ("error", "paused", "shutdown_error")
JUDGED_REST, LIVE_REST = "rest settings: the judged ones", "rest settings: live's own"
CHOSEN = "judged-rest"  # the word by which the PM chooses them, whatever the reading says
ROUNDS_FILE, LIVE_FILE = "rounds-report.json", "live-report.json"
UNASKED = ("NOT read: how the worlds of this build's other runs ended, as tries, diagnosis and control runs; a crash "
           "in a run that no signed line names goes by in silence")


def _over(report: dict) -> bool:
    """Whether a run was over when it paused: every seed was played, or its runner itself leaves the rest to the PM."""
    return report.get("left") == [] or report["paused"] == report.get("answer") == TO_PM


def _report(kind: str, source: dict, reads: Callable[[dict], Told], report: dict, built=BUILT) -> Told:
    """What `reads` finds in a report of this kind that was played on the judged build and came to its end."""
    try:
        if report["kind"] != kind:
            return Told("", f"a report of the kind {kind}, not {report['kind']}")
        if other := [name for name in built if not source.get(name) or report["source"].get(name) != source[name]]:
            return Told("", f"a report of the judged build: another {', '.join(other)}")
        if stopped := [f"{name}: {report[name]}" for name in STOPPED
                       if report.get(name) and not (name == "paused" and _over(report))]:
            return Told("", f"a report of a run that came to its end ({'; '.join(stopped)})")
        ends = _list(report, "world_ended") if "world_ended" in report else []
        told = reads(report)
        return told._replace(says="; ".join([told.says, *(
            f"its world ended {end['when']}: {end.get('reason') or 'no reason given'}" for end in ends)]))
    except (KeyError, TypeError, AttributeError) as error:
        return Told("", f"a report that can be read ({type(error).__name__}: {error})")


def _list(report: dict, name: str) -> list:
    if not isinstance(report[name], list):
        raise TypeError(f"its {name} is no list")
    return report[name]


def _rounds(report: dict) -> Told:
    because, beside = _list(report, "because"), _list(report, "beside")
    says = f"plan {report.get('plan') or 'without a name'}: May the sets start? {report['may_start']}"
    if report["finished"] is not True:
        return Told(says, f"a report of rounds that finished: finished is {report['finished']}")
    if report["may_start"] != "yes" or because:
        return Told(says, f"a yes in its first line, which says {report['may_start']}: {'; '.join(because)}")
    return Told(says + (f" ({'; '.join(beside)})" if beside else ""))


def _reading(what: str, report: dict, judged: bool = False) -> Told:
    """`judged`: the PM chose the judged rest settings in the line itself."""
    if report["reading"] != READINGS[what]:
        return Told("", f"a report of the reading {READINGS[what]}, not {report['reading']}")
    left, held = _list(report, "left"), _list(report, "held")
    answer, aside, bosses = (report[name] for name in ("answer", "aside", "bosses"))
    if what != "corla" and not any([_list(bosses, key) for key in ("read", "unread", "never")]):
        return Told("", "a report that names a boss, read or not")
    if answer is None and left:
        return Told("", f"a reading that is over: the seeds {', '.join(map(str, left))} are left, and it has no answer")
    if what == "corla" and answer == WAITS:
        return Told("", f"an answer that lets the release go on: {answer}")
    unmet = [f"{name}: {', '.join(bosses[key])}" for key, name in (("unread", "not readable"), ("never", "never met"))
             if bosses[key]] if bosses else []
    unplayed = [f"{name}: seeds {', '.join(map(str, of))}" for name, of in (
        ("never played", left), ("held by the guard", held)) if of]
    says = "; ".join(filter(None, [answer or "no answer", aside, *unmet, *unplayed]))
    asks = [answer or "it has no answer"] * (answer is None or not answer.startswith(GOOD[what]) or FOR_PM in answer)
    asks += [aside] if aside else []
    if what == "rest":
        says += f". {JUDGED_REST if judged or (answer or '').startswith(SHORT_OF_MANA) else LIVE_REST}"
    return Told(says, None, "; ".join(asks + unmet) or None)


def needs(source: dict) -> Needs:
    """The lines that a release of the build with this `source` needs beside its sets."""
    found = {("rounds",): Need("the rounds before the sets", tells=partial(_report, ROUNDS, source, _rounds),
                               file=ROUNDS_FILE)}
    found |= {("reading", what): Need(f"the reading {name}", file=LIVE_FILE, tells=partial(
        _report, LIVE, source, partial(_reading, what))) for what, name in READINGS.items()}
    found["reading", "rest"] = found["reading", "rest"]._replace(choice=(CHOSEN, partial(
        _report, LIVE, source, partial(_reading, "rest", judged=True))))
    return found


def _revisions(record: dict) -> dict | None:
    """The commits that a record names, if it does: one without them may be this build's."""
    source = record.get("source")
    named = source.get("revisions") if isinstance(source, dict) else None
    return named if isinstance(named, dict) and named.get("source") else None


def _counted_though_held(files: Files, folder: Path, report: dict) -> list[str]:
    """The guard's word counts whatever became of the attempt, and a report that was written before it doesn't know."""
    if (void := files.record(folder / "guard-void.json")) is None:
        return []
    try:
        held = {one["plan"] for hold in void["void"] for one in hold["tries"]}
        tries = [one for of in report.get("rounds") or [] for one in of["tries"]] + (report.get("tries") or [])
        counted = {one["plan"] for one in [*tries, *([report["full"]] if report.get("full") else [])]}
    except sets.UNREAD as error:
        return [f"{folder.name}: which attempts the guard held can't be read ({type(error).__name__}: {error})"]
    return [f"{folder.name}: the guard held {plan}, and its report counts it" for plan in sorted(held & counted)]


def _unnamed(files: Files, folder: Path, report: str, source: dict, found: Found) -> dict[str, dict] | None:
    """What stands in a folder that no line names, by file: its `report` and its state. None for another build's, and
    for a damaged one, which `found` then says."""
    records, damaged = {}, {}
    for name in (report, "state.json"):
        try:
            if (record := files.record(folder / name)) is not None:
                records[name] = record
        except Refused as error:
            damaged[name] = error.reasons
    named = [_revisions(record) for record in records.values()]
    if named and None not in named and source.get("revisions") not in named:
        found.rests.extend(f"{folder.name} is another build's, and its {name} can't be read" for name in damaged)
        return None
    found.bad.extend(why for reasons in damaged.values() for why in reasons)
    return None if damaged else records


def _other_reading(files: Files, folder: Path, source: dict, found: Found, simple: bool) -> None:
    """A folder of a reading that no line names, into `found`. The runner plays none twice on a build, so somebody made
    it by hand, and the line names the one they chose (PM, 2026-12-31). By the simpler rule none has to be there, and
    one that says that the release waits needs a line with the PM's reason, whether it came to its end or not."""
    if (records := _unnamed(files, folder, LIVE_FILE, source, found)) is None:
        return
    report = records.get(LIVE_FILE)
    told = Told("", f"a report: no {LIVE_FILE}") if report is None else _report(
        LIVE, source, lambda said: Told(f"{said['reading']}: {said['answer'] or 'no answer'}"), report,
        built=("revisions",))
    said = f"lacks {told.lacks}" if told.lacks else told.says
    if simple and report and report.get("answer") == WAITS:
        found.needs["reading_run", folder.name, files.sha(folder / LIVE_FILE)] = Need(
            f"the reading {report.get('reading')} of this build, whose answer is: {WAITS}" + (
                f"; it {said}" if told.lacks else ""), reason="why it goes on all the same")
        return
    found.rests.append(f"another reading of this build, which no line names: {folder.name}: {said}")


def _other_rounds(files: Files, folder: Path, source: dict, realm: Path, found: Found) -> None:
    """A folder of rounds that no line of the kind `rounds` names, into `found`. Which plans a build needs stands in no
    file, so a yes names each one that was played on it, on whatever rows."""
    if (records := _unnamed(files, folder, ROUNDS_FILE, source, found)) is None:
        return
    if not any(folder.iterdir()):
        found.rests.append(f"rounds {folder.name}: empty")
        return
    report, state = records.get(ROUNDS_FILE), records.get("state.json")
    told = Told("", f"a report: no {ROUNDS_FILE}") if report is None else _report(
        ROUNDS, source, _rounds, report, built=("revisions",))
    if told.lacks:
        found.needs["rounds_run", folder.name] = Need(f"other rounds of this build, which lack {told.lacks}",
                                                      reason="why they don't count")
    else:
        found.rests.append(f"rounds {folder.name} {files.sha(folder / ROUNDS_FILE)} {told.says}")
    _evidence(files, folder, report, state, realm, found)


def _evidence(files: Files, folder: Path, report: dict | None, state: dict | None, realm: Path, found: Found) -> None:
    against, needs = sets.worlds_under(files, folder, report, state, realm)
    found.bad.extend(against + _counted_though_held(files, folder, report or {}))
    found.needs.update(needs)


def check(files: Files, run: Path, report: dict, dungeon: str, signed: Path, simple: bool = False) -> Found:
    """The lines that a release on the sets in `run` needs beside them, how the worlds under each run ended that one of
    the lines in `signed` names, and every other folder of rounds or of a reading of the same build. By the simpler
    rule there are no sets and no readings to sign, and every world of the build is asked elsewhere."""
    source = report["source"] if isinstance(report.get("source"), dict) else {}
    found = Found([], needs(source), [UNASKED])
    if simple:
        found = Found([], {key: need for key, need in found.needs.items() if key == ("rounds",)}, [])
    try:
        realm = worlds.logs(report)
    except sets.UNREAD:
        return found  # the sets' own check says so
    named = dict.fromkeys(approvals.folders(files, found.needs, signed))
    for what, folder, name in named:
        try:
            if (said := files.record(folder / name)) is None:
                continue  # its line says so
            if folder.parent != run.parent:
                found.bad.append(f"{folder.name}: it doesn't lie beside the sets, so nobody knows which worlds it had")
                continue
            state = files.record(folder / "state.json")
            _evidence(files, folder, said, state, realm, found)
            if not simple and what == "rounds" and any(worlds.stamp(session["started_at"]) >= run.name[:15]
                                        for session in (state or {}).get("sessions", [])):
                found.bad.append(f"{folder.name}: these rounds went on after the sets had begun")
        except Refused as error:
            found.bad.extend(error.reasons)
        except sets.UNREAD:
            pass  # `_evidence` says so
    folders = {folder for _, folder, _ in named}
    for folder in sorted(run.parent.glob(f"*-{dungeon}-rounds-*")):
        if folder not in folders:
            _other_rounds(files, folder, source, realm, found)
    for folder in sorted(run.parent.glob(f"*-{dungeon}-live-*")):
        if folder not in folders:
            _other_reading(files, folder, source, found, simple)
    return found
