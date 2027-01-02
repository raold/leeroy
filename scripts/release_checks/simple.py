"""The simpler rule for a dungeon, by one signed word of the PM's: the build's last stimuli passed, the server didn't
crash on the build, each of its worlds that hung or didn't end in order has a line that says why, and at least three
full runs on its rows killed every boss before the restart test. The sets' verdict and the three readings aren't asked,
and the yes says so. Sets that failed, or whose verdict nobody can read, are its first line. Each failed bar needs a
line of its own, and so has every other no (PM, 2027-01-01).

Nobody has to name the full runs: every one that was played on the build is looked for, and a lost one needs a line of
its own, also if the guard held it. Of Blackrock's only those of rounds and sets count; one of a reading, or for a
person to read, is named. Of the other dungeons (`dungeons`) those of `realm full-run` count, if every boss fell once
by the server's own lines and by dungeon-clear's record, and dungeon-clear calls it a `success`: neither alone is a
clear. The owner's rule names no time, so there the runner's own limit counts, and a clear above the judge's, which is
for sets, is marked. A folder of a kind that isn't known here refuses, or the next new command would play full runs that
nobody asks for. What counts as cleared is the judge's own code to say, as in the sets (`judge`). A run whose folder was
copied counts once. One whose party regrouped is none, whatever the judge says: an older judge doesn't know
dungeon-clear's word for it.

What this can't know: a run whose folder is gone, and one in the data folder of another realm."""
from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
import re
from typing import NamedTuple

from . import beside, hangs, judge, restart, sets, worlds
from .approvals import Files, Found, Need, Needs, Refused
from .dungeons import DUNGEONS, FIRST

CLEARS = 3
# What dungeon-clear writes of a won run: of a plan's, and in its lab. There it is the scenario's goal, in the clash
# Obsidius's death. `objective-killed` is a win of a scenario with an objective, and the clash has none (DcLabJob.cpp).
WON, LAB_WON, NEVER_BEGAN = "success", "goal", "setup_failed"
# The stages of a setup at which nobody of the group can be inside yet. One that failed later is a lost run, since a
# death may be why: the dojo's own rule (SETUP_FAULTS).
NOBODY_INSIDE = ("spawning_bots", "provisioning", "grouping")
# What a report of the sets says for a no that isn't its bars'.
OWN_WORDS = ("error", "void_error", "judge_error", "settle_error", "shutdown_error", "paused", "stopped_early", "left")
REGROUPS = 15  # from this form of its record on dungeon-clear says whether the party regrouped
STOPPED = "its runner stopped before it wrote down how it ended"
REGROUP_SCHEMA = 15  # of a record that says whether its party regrouped, as in the judge's own gates.py
REST = {"live-rest": beside.LIVE_REST, "judged-rest": beside.JUDGED_REST}  # the word behind `simple`
WHY = "a release without the sets' verdict"
NO_READINGS = " and without the three readings"  # Blackrock's: no other dungeon has any
LATER = "a later stimulus run, and the release has to name the last"
ALL_THE_SAME = "why it may go live all the same"
NO_DATA = "no data"  # what the judge says of a bar that nothing measured
NOT_MEASURED = ("a person in the group at Corla", "mod-leeroy's rules in a boss fight", "a group at level 80")
# Runs in the judge's own code: argv is its dojo/, the dungeon's key, the repository, the stimuli's folder and, as JSON,
# the names of the folders beside it that full runs may have been played in, and of those on the build's rows.
ASK = r'''
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from leeroy_dojo.realm import basis, ids, sets
from leeroy_dojo.realm.stim import stimuli_of
key, repo, run = sys.argv[2], sys.argv[3], Path(sys.argv[4])
played, here = ([run.parent / name for name in json.loads(names)] for names in sys.argv[5:])
basis.TREE, table, layout = Path(repo), sets.TABLES[key], SimpleNamespace(data=run.parent.parent)
rules = import_module(table.cleared.__module__)  # the dungeon's own judge
def read(folder, name="report"):
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
report = read(run)
source = report["source"]
limits = [] if key == "brc" else [rules.CLEAR_LIMIT_S, sets.HARD_CAP_S]
if limits:
    rules.CLEAR_LIMIT_S = limits[1]
# Each part that a folder with full runs may hold, and whether it is one.
parts = {spec.name: True for spec in table.specs}
if key == "brc":
    from leeroy_dojo.realm import brc_live, brc_rounds
    parts |= {part.name: not part.boss for part in brc_rounds.BY_NAME.values()}
    parts |= {name: name != "corla-human" for name in brc_live.READINGS}
def rows(folder, name):
    of = read(folder, name)
    return basis.digest(of["rows"]) == of["source"]["rows_sha256"]
def fell(record):
    """The bosses whose kill dungeon-clear's own record names, each as often as it does; None if nobody can read it. It
    counts objectives too, and those have no entry."""
    names = {entry: boss for boss, entry in rules.ENTRIES.items()}
    try:
        return [names[of["entry"]] for of in record["bossTimeline"] if of["entry"] in names]
    except (KeyError, TypeError):
        return None
def results(folder):
    said, state = {}, read(folder, "state")
    for entry in [*state["runs"], *state.get("voids", []), *state.get("faults", []), state.get("inflight")]:
        if entry and entry["set"] not in parts:
            raise ValueError(f"nobody knows whether {entry['set']} is a full run")
    # A reading whose runner was stopped never wrote whether it had stopped the run itself.
    runs = [dict(dict(manual=False), **entry) for entry in state["runs"]]
    for entry, its in sets._paired(folder, dict(state, runs=runs), table):
        if parts[entry["set"]]:
            of = rules._Parsed.of(its)
            whole = len(of.done) == len(rules.BOSSES) and "encounter" not in of.bad and not of.torn
            killed, proof = of.killed, None
            if key != "brc":  # every boss once, by the server's lines and by the record
                lines = None if "encounter" in of.bad or of.torn else [boss for boss in rules.BOSSES if boss in of.done]
                proof = [lines, fell(its.record)]
                whole = whole and sorted(proof[1] or []) == sorted(rules.BOSSES)
                killed, proof = len(proof[1] or []), None if whole else proof
            said[entry["plan"]] = dict(cleared=whole and of.cleared() is True, done=len(of.done), killed=killed,
                                       bosses=len(rules.BOSSES), proof=proof, seconds=of.duration, deaths=of.deaths,
                                       every=whole and key != "brc", limits=limits)
    return said
def boots(folder):
    state = read(folder, "state")
    paths, layers = sets._paths(layout, table)
    if ids.fingerprints(paths + layers) != state["sql"]:
        raise ValueError("the rows' files are not those that it was played on")
    of = sets.assemble(folder, state, table)[1]
    s5 = getattr(table, "s5_runs", False)  # then its judge takes those runs too, and the ids of its loot
    [gate] = [gate for gate in table.judge([], [], *[[]] * s5, {}, of, ids.load_ids(paths, layers=layers),
                                           *[frozenset()] * s5) if gate.name == "G1"]
    return [gate.verdict, gate.detail]
def gates():
    # A runner that wrote no instances goes with a judge that takes none.
    lines = stimuli_of(report["stimuli"], *[report[name] for name in ("instances",) if name in report])
    judged = {gate.name: gate.verdict for gate in table.stim_gates(lines)}
    return [[name, judged[name]] for name in import_module(f"{rules.__name__}_stim").DUNGEON.gates]
folders = [*sorted(run.parent.glob(f"*-{table.key}-stim-*")), *played]
answer(voids={folder.name: ask(sets.voids, folder) for folder in folders}, parts=ask(lambda: parts), gates=ask(gates),
       results={folder.name: ask(results, folder) for folder in played},
       boots={folder.name: ask(boots, folder) for folder in here},
       rows={folder.name: ask(rows, folder, "state") for folder in here}, stimuli_rows=ask(rows, run, "report"),
       unasked=ask(lambda: [name for name in rules.ORDER if name not in table.runless]),
       levels=ask(lambda: [spec.level for spec in table.specs]),
       last=ask(lambda: sets.stim_report(layout, table, source, report["rows"])["stimuli_report"]),
       merges=ask(basis.merges, source["revisions"]["source"], source["judge"]),
       **{name: ask(getattr(sets, name), layout, table, source) for name in ("failing", "uncleared", "rows_unknown")})
'''


class Full(NamedTuple):
    """A full run on the build."""
    what: str  # cleared, lost, held, broken off or no run
    names: str  # its folder, set, seed and plan
    text: str  # how it went
    folder: str
    counts: bool = False
    level: int | None = None
    needs: tuple[str, ...] = ()  # the line that it lacks otherwise
    blind: bool = False  # its record is older than dungeon-clear's word on a regroup


class Played(NamedTuple):
    """A folder of the build that full runs are played in."""
    folder: Path
    state: dict
    sessions: list[sets.Session]
    own: list[worlds.World]  # the worlds that its runs were played in
    other: bool  # it isn't the stimuli's build, server and rows in everything
    elsewhere: bool  # it was played on other rows
    beside: bool  # a reading, or a run for a person to read
    told: dict[str, dict]  # dungeon-clear's own record of each run that its runner stopped under
    torn: str  # what nobody can read of those records
    no_result: str = ""  # why the report of a `realm full-run` that could count says that it is none


def named(report: dict) -> dict:
    """The stimuli's report with its judge under the name that the sets' report has for it. It has no other."""
    source = report.get("source")
    return dict(report, judged_by=source.get("judge"), rows_unknown=[]) if isinstance(source, dict) else report


def _word(lines: list[list[str]], dungeon: str) -> tuple[str | None, str, Needs]:
    """Which rest settings go live, the PM's reason, and the line that says it. It has to be there once."""
    words, why = [line for line in lines if line[1:2] and line[1] in REST], WHY + NO_READINGS * (dungeon == FIRST)
    if len(words) != 1:
        return None, "", {("simple", f"<{' or '.join(REST)}>"): Need(why)}
    _, word, *reason = words[0]
    return word, " ".join(reason), {("simple", word): Need(why)}


def _commits(files: Files, folder: Path) -> set[str]:
    """The source commits that a run's records name, as far as they can be read. Who rests on them reads them again."""
    found = set()
    for name in sets.OF_A_BUILD:
        try:
            found.add(judge.commit_of(files.record(folder / name)))
        except Refused:
            pass
    return found - {None}


def _since(files: Files, runs: Path, build: str) -> set[Path]:
    """Every run's folder that may be the build's, whatever was played in it: from its first one on. One before that
    which names no build is another's only if a run of another build came after it. One without a date in its name has
    no place among them, so it is always looked at."""
    every = sorted(path for path in runs.iterdir() if path.is_dir())
    folders = [path for path in every if worlds.FOLDER.match(path.name)]
    commits = [_commits(files, folder) for folder in folders]
    first = next((n for n, of in enumerate(commits) if build in of), len(folders))
    return {*every} - {*folders[:max((n + 1 for n in range(first) if commits[n]), default=0)]}


def _report(records: dict[str, dict]) -> dict | None:
    return next((records[name] for name in ("report.json", *sets.OF_SHOWN) if name in records), None)


def _being_played(state: dict, its: list[worlds.World], folder: Path, realm: Path) -> bool:
    """Nobody wrote an end of its last session, and no other world has started in the realm since. Two can't run at
    once."""
    last = max((world.began for world in its), default=folder.name[:15])
    return bool(state["sessions"]) and "closed" not in state["sessions"][-1] and not worlds.later(realm, last)


def _no_result(report: dict | None) -> str:
    """Why the report of a `realm full-run` is none: its record may say all the same that it cleared."""
    if report is None:
        return "it left none"
    why = "; ".join(_plain(report[word]) for word in (*OWN_WORDS, "void") if report.get(word))
    return why or ("" if report.get("ok") is True else "it says no")


def _worlds(files: Files, kept: list[sets.Kept], realm: Path, source: dict, dungeon: str,
            found: Found) -> tuple[list[Played], dict[str, str], list[str], hangs.Seen]:
    """How every world of the build ended, whatever was played in it: the folders that full runs may be in, each world
    with what a yes says of its end, the folders of rounds or sets that are still being played, and every world for
    whoever asks whether one hung. The stimuli's worlds and the newest restart test's have their own checks of their
    end. An older one's killed world needs its line like any."""
    played, every, going, seen, rule = [], {}, [], [], DUNGEONS[dungeon]
    newest = max((its.folder.name for its in kept if restart.is_one(its.folder, dungeon)), default="")
    for folder, records, _ in kept:
        state, kind = records.get("state.json"), rule.kind.fullmatch(folder.name)
        if kind is None:
            found.bad.append(f"{folder.name}: nobody here knows what is played in a folder of this kind, and it may be "
                             "full runs")
        full = kind["full"] if kind else None
        if full and state is None and any(folder.iterdir()):
            found.bad.append(f"{folder.name}: no state.json, so nobody knows which full runs it had")
        try:
            home = sets._realm(_report(records), realm)
            sessions = sets._sessions(state) if state and {"runs", "sessions"} <= state.keys() else []
            starts = [f"{of.start:{worlds.STAMP}}" for of in sessions]
            its = worlds.of(files, folder, home, starts)
            found.bad.extend(worlds.crashed(its, folder, home, starts))
            seen.append((home, its))
            tests = folder.name == newest
            every.update({world.file: "" if world.up and world.ended else
                          f"{world.file}{', by the restart test' * tests}" for world in its})
            if tests or f"-{dungeon}-stim-" in folder.name:
                continue
            if sessions and _being_played(state, its, folder, home):
                of = [entry["seed"] for entry in _open(state)]
                found.bad.append(f"{folder.name}: {f'seed {of[-1]}' if of else 'it'} is still being played, so none of "
                                 "its runs are counted yet")
                going += [folder.name] * (full in rule.counted)
                continue
            own, against, needs = sets._sets_worlds(
                files, folder, home, sessions, decides=False, shown=full in rule.counted) if sessions else (
                    [], *worlds.ended(its, folder))
            told, torn = _told(files, folder, state, home) if full and state is not None else ({}, "")
        except sets.UNREAD as error:
            found.bad.append(f"{folder.name}: its worlds can't be read ({type(error).__name__}: {error})")
            continue
        found.bad.extend(against)
        found.needs.update(needs)
        if full and state is not None:
            of = state["source"] if isinstance(state.get("source"), dict) else {}
            played.append(Played(folder, state, sessions, own, any(
                of.get(name) != source.get(name) for name in beside.BUILT), bool(of.get("rows_sha256")) and (
                    of["rows_sha256"] != source.get("rows_sha256")), full in rule.named, told, torn,
                _no_result(records.get("report.json")) if full == "full" and full in rule.counted else ""))
    return played, every, going, seen


def _open(state: dict) -> list[dict]:
    """The runs that their runner stopped under. A reading that goes on keeps them as it finds them."""
    return [entry for entry in [*state["runs"], *state.get("faults", [])] if "pending" in entry or "cut" in entry] + [
        state["inflight"]] * bool(state.get("inflight"))


def _told(files: Files, folder: Path, state: dict, realm: Path) -> tuple[dict[str, dict], str]:
    """What dungeon-clear itself wrote down of each run that its runner stopped under or has no record of, by the
    plan: in its list in the realm, or its lab's in the run's folder. That counts (PM, 2026-12-31). And a line of these
    that nobody can read: it may be one of them, and an unknown end is a lost one."""
    bare = [entry for entry in [*state["runs"], *state.get("voids", [])] if not entry.get("record")]
    plans, found, torn = {entry["plan"] for entry in [*_open(state), *bare]}, {}, ""
    for path, key in ((realm.parent / "dc_testruns.jsonl", "planId"),
                      (folder / "lab" / "labruns.jsonl", "batchId")) if plans else ():
        try:
            lines = files.read(path).splitlines()
        except FileNotFoundError:
            continue  # nobody wrote anything there
        for n, line in enumerate(lines, 1):
            try:
                if (record := json.loads(line)).get(key) in plans:
                    found[record[key]] = record
            except (ValueError, TypeError, AttributeError):
                torn = torn or f"{path.name}: its line {n} can't be read"
    return found, torn


def _plain(text: object) -> str:
    """In one line, and in letters that any console prints."""
    return " ".join(str(text or "").replace("\u2014", "-").split()).encode("ascii", "replace").decode()


def _regrouped(record: dict) -> str:
    """What its record says of a regroup, which makes a run with every boss dead none of the clears. The judge's own
    code decides that (gates.regroups)."""
    form = record.get("schema", 0)
    rows = record.get("regroups", [] if type(form) is int and form < REGROUP_SCHEMA else None)
    if rows == []:
        return ""
    return (f"; its party regrouped: {_plain(rows)}" if isinstance(rows, list) else
            "; nobody can tell whether its party regrouped")


def _went(result: dict, record: dict) -> str:
    done, killed, deaths = result["done"], result["killed"], result["deaths"]
    dead = f"{done} of {result['bosses']} bosses dead"
    dead += f" by its lines and {killed} by its record" if killed != done else ""
    over = [f"; over the {whose} own limit of {limit} s{more}" for (whose, more), limit in zip(
        (("judge's", ", which is for sets"), ("runner's", "")), result["limits"])
            if result["every"] and (result["seconds"] or 0) > limit]
    return (f"{dead} in {result['seconds']} s, {deaths} death{'' if deaths == 1 else 's'}, level {record.get('level')}"
            + "".join(over) + _regrouped(record))


def _not_proven(result: dict) -> str:
    lines, record = (", ".join(of) or "none" if of is not None else "nobody knows" for of in result["proof"])
    return (f"NOT PROVEN, though dungeon-clear calls it a success: dead by the server's lines: {lines}; by its record: "
            f"{record}; ")


def _blind(record: dict) -> bool:
    form = record.get("schema")
    return "regroups" not in record and (form is None or type(form) is int and form < REGROUPS)


def _regrouped(record: dict) -> str:
    """Why it is no clear whatever the judge says: the party began again at the entrance, or nobody can read whether it
    did (PM, 2027-01-01)."""
    if _blind(record):
        return ""
    its = record.get("regroups")
    if not isinstance(its, list) or any(not isinstance(of, dict) or type(of.get("t")) is not int for of in its):
        return "; nobody can read whether its party regrouped, so it is no clear"
    at = ", ".join(f"{of['t']} s" for of in its)
    return f"; the party regrouped at {at}, so it is no clear" if its else ""


def _crashed(entry: dict, its: Played) -> bool:
    """Whether a world of its session didn't end in order. That world's own line says why."""
    starts = [f"{of.start:{worlds.STAMP}}" for of in its.sessions if of.name == entry["session"]]
    until = min((of for session in its.sessions if starts and (of := f"{session.start:{worlds.STAMP}}") > starts[0]),
                default="9")
    return any(not (world.up and world.ended) for world in its.own if starts and starts[0] <= world.began < until)


def _runs(its: Played, said: dict, until: str) -> list[Full]:
    """The full runs of this folder. `until`: when the restart test began, which kills a world: a run that ended later
    counts for nothing."""
    name, state, found = its.folder.name, its.state, []
    held = {plan: void["void"] for plan, void in said["voids"][name]["said"].items()}
    parts, results = said["parts"]["said"], said["results"][name]["said"]
    stopped = _open(state)
    for entry in [*(entry for entry in [*state["runs"], *state.get("voids", [])] if entry not in stopped), *stopped]:
        if not parts[entry["set"]]:
            continue
        plan, own = entry["plan"], entry.get("record")
        by = held.get(plan) or entry.get("void")  # why the guard held it
        record, result = own or (its.told.get(plan) if by or entry in stopped else None) or {}, results.get(plan)
        names, lab = f"{name} {entry['set']} {entry['seed']} {plan}", "batchId" in record
        won = (word := record.get("end" if lab else "result")) == (LAB_WON if lab else WON)
        unsaid = bool(result) and result["every"] and not won
        if lab:
            text = (f"with a person in the group, and dungeon-clear's lab says: {word}"
                    + ", which is Obsidius's death and no word of the other four" * won)
        elif own and result:
            text = (_not_proven(result) if won and result["proof"] else
                    f"NO CLEAR, though every boss is dead: dungeon-clear calls it {_plain(word) or 'nothing'}; "
                    if unsaid else "") + _went(result, own)
        elif record:
            text = (f"{STOPPED}, and " * (entry in stopped) + f"dungeon-clear's own list says: {word}"
                    + "; nobody checked what its group wore and how it rested" * won)
        else:
            text = (STOPPED if entry in stopped else "it left no record") + f", and {its.torn}" * bool(its.torn)
        text += (against := _regrouped(record))
        clear = won and not against
        if why := _plain(record.get("failReason")):
            text += f"; {why}"
        if entry.get("manual"):
            text += ", stopped at the runner's own limit"
        full = Full("lost", names, text, name, level=record.get("level"), needs=("lost_run", name, plan))
        if plan in held or "void" in entry:
            began = word != NEVER_BEGAN or record.get("setupStage") not in NOBODY_INSIDE
            full = full._replace(what="held", text=f"by the guard ({by}), {text}",
                                 needs=full.needs if (record or its.torn) and not clear and began else ())
        elif entry in stopped and not record and not its.torn:
            full = full._replace(what="broken off", needs=(), text=STOPPED)
        elif (entry.get("crashed") or entry.get("gone") and not own) and _crashed(entry, its):
            full = full._replace(text="its world crashed", needs=())
        elif lab or not own:  # no record that the judge reads
            full = full._replace(what="cleared", needs=()) if clear else full
        elif result and result["cleared"] and not unsaid and not against:
            ended = f"{sets._played(record) + timedelta(seconds=record['durationS']):{worlds.STAMP}}"
            why = ("on other rows" if its.elsewhere else
                   "a reading, or a run for a person to read" if its.beside else
                   "not on the stimuli's server, commits and rows" if its.other else
                   f"its own report is no result ({its.no_result})" if its.no_result else
                   "after the restart test had begun" if ended >= until else "")
            full = full._replace(what="cleared", counts=not why, needs=(), blind=_blind(record),
                                 text=f"{why}, {text}" if why and not its.elsewhere else text)
        found.append(full)
    for entry in state.get("faults", []):
        if entry in stopped or not parts[entry["set"]]:
            continue
        names, why = f"{name} {entry['set']} {entry['seed']} {entry.get('plan')}", str(entry.get("why"))
        if entry.get("result") == WON or "result" not in entry and (
                "setupStage" in entry or not why.startswith("record: ")):  # only the record of a run says that
            full = Full("no run", names, why, name)
        else:
            full = Full("lost", names, f"{why}; its result: {entry.get('result', 'not kept')}", name,
                        needs=("lost_run", name, str(entry.get("plan"))))
        found.append(full._replace(what="held", text=f"by the guard ({entry['void']}), {full.text}")
                     if "void" in entry else full)
    return found


def _once(runs: dict[str, list[Full]]) -> None:
    """Each run has a number of its own, the plan's. One that counts twice is in a copied folder."""
    first = {}
    for name in sorted(runs):
        for n, full in enumerate(runs[name]):
            if full.counts and name != (of := first.setdefault(full.names.rsplit(" ", 1)[1], name)):
                runs[name][n] = full._replace(counts=False, text=f"a copy of the one in {of}, {full.text}")


def _said(run: Path, report: dict, said: dict, others: set[str]) -> list[str]:
    """What the judge's own code has against the stimuli and the folders of full runs. `others` are other builds'."""
    bad = [f"judge, {what}: {its['error']}" for what, its in said.items()
           if what not in ("voids", "results", "boots", "rows") and "error" in its]
    bad += [f"judge, {what} of {name}: {its['error']}" for what in ("voids", "results", "boots", "rows")
            for name, its in said[what].items() if "error" in its and name not in others]
    bad += [f"{name}: its rows aren't those that its source was hashed from" for name, its in said["rows"].items()
            if its.get("said") is False]
    its, now = ([" ".join(map(str, gate)) for gate in gates] for gates in (
        [[gate.get("name"), gate.get("verdict")] for gate in report.get("gates") or []],
        said["gates"].get("said") or []))
    if its != now:
        bad.append(f"stimuli: its gates are {', '.join(its) or 'none'}, and the judge says {', '.join(now) or 'none'}")
    if said["voids"][run.name].get("said"):
        bad.append(f"stimuli: the guard held {run.name}")
    if said["last"].get("said", run.name) != run.name:
        bad.append(f"stimuli: the build's last are {said['last']['said']}")
    bad += [f"failing stimulus line, {gate} in {folder}: {detail}"
            for gate, by in (said["failing"].get("said") or {}).items() for folder, detail in by.items()]
    return bad + [f"lines nobody could read and no person cleared, in {folder}"
                  for folder in said["uncleared"].get("said") or {}]


def _rest(word: str | None, counted: list[Played]) -> str:
    how = {"{restManaPct} % mana, {restHealthPct} % health and smart rest {}".format(
        "on" if its.state["settings"]["smartRest"] else "off", **its.state["settings"]) for its in counted}
    return (f"{REST[word]}, by the PM's word" if word else "rest settings: nobody said which") + (
        f"; the full runs were played with {' or '.join(sorted(how))}" if how else "")


def _not_measured(files: Files, kept: list[sets.Kept], full: list[Full], dungeon: str, levels: list[int]) -> list[str]:
    if dungeon != FIRST:  # it has no readings
        played = {run.level for run in full if run.what in ("cleared", "lost")}
        return ["a person in the group", NOT_MEASURED[1],
                *(f"a group at level {level}" for level in levels[1:2] if level not in played)]
    seen = [(files.record(its.folder / beside.LIVE_FILE) or {}) for its in kept
            if f"-{FIRST}-live-" in its.folder.name]
    read = {its.get("reading") for its in seen if not (its.get("answer") or beside.EMPTY).startswith(beside.EMPTY)}
    was = (beside.READINGS["corla"] in read, beside.READINGS["clash"] in read,
           any(run.level == 80 and run.what in ("cleared", "lost") for run in full))
    return [what for what, measured in zip(NOT_MEASURED, was) if not measured]


def _verdict(files: Files, its: sets.Kept) -> str:
    """What the sets' own report says, for the yes: this rule doesn't ask it."""
    name, report = its.folder.name, its.records.get("report.json")
    if report is None:
        return f"sets {name}: no report, so no verdict"
    lost = [f"{gate.get('name')} {gate.get('verdict')}" for gate in report.get("gates") or []
            if gate.get("verdict") not in sets.GOOD_GATES]
    return (f"sets {name} {files.sha(its.folder / 'report.json')}, whose verdict was NOT asked: "
            + (", ".join(lost) or ("no bar of it failed" if report.get("gates") else "it has no bar")))


def _failed(its: sets.Kept, full: list[Full]) -> tuple[list[str], Needs]:
    """What the sets' own report has against them, or that nobody can read a verdict: a line for the yes to begin with,
    and what each failed bar needs, and every other no. A bar without data has no line of its own, so the yes names
    it."""
    name, report = its.folder.name, its.records.get("report.json")
    if report is None and not full:
        return [], {}  # nobody played them
    gates, passed = (report or {}).get("gates") or [], (report or {}).get("ok") is True
    names = [gate.get("name") for gate in gates]
    if odd := [str(of) for of in dict.fromkeys(names) if not of or names.count(of) > 1]:
        raise Refused([f"{name}/report.json: a check without a name, or one that is there twice: {', '.join(odd)}"])
    bars = [(str(gate.get("name")), gate.get("verdict"), _plain(gate.get("detail")))
            for gate in gates if gate.get("verdict") not in sets.GOOD_GATES]
    failed = [bar for bar in bars if bar[1] != NO_DATA]
    if passed and gates and not failed:
        return [], {}
    lost, held = sum(run.what == "lost" for run in full), sum(run.what == "held" and bool(run.needs) for run in full)
    said = [f"{len(of)} check{'s' * (len(of) > 1)} {what}: {', '.join(of)}" for what, of in (
        ("failed", [f"{bar} ({detail})" for bar, _, detail in failed]),
        ("measured nothing", [bar for bar, verdict, _ in bars if verdict == NO_DATA])) if of]
    if lost or held:
        said.append(f"{lost} of {sum(run.what in ('cleared', 'lost') for run in full)} full runs "
                    + ("was" if lost == 1 else "were") + " lost" + (
                        f", and {held} more that do{'es' * (held == 1)}n't count because "
                        f"{'it was' if held == 1 else 'they were'} disturbed") * bool(held))
    needs = {("failed_bar", name, bar): Need(f"a bar of the sets that says {verdict}: {detail}", reason=ALL_THE_SAME)
             for bar, verdict, detail in failed}
    own = "; ".join(f"{word}: {_plain(report[word])}" for word in OWN_WORDS if report and report.get(word))
    if why := ("they left no report" if report is None else own or (
            "their report has no check" if not gates else
            "" if failed else "no check failed, and their report says no all the same")):
        said.insert(0, f"Why: {why}")
        needs["no_verdict", name] = Need(f"sets without a yes: {why}", reason=ALL_THE_SAME)
    head = ("THE NORMAL TESTS FAILED" if failed or report and not passed else
            "NOBODY KNOWS WHETHER THE NORMAL TESTS PASSED")
    return [f"{head}, {name}. {'. '.join(said)}. Each loss, each failed check and each missing yes has its own signed "
            "reason below; a check that measured nothing has none."], needs


def check(files: Files, repo: Path, run: Path, report: dict, build: str, dungeon: str, signed: Path,
          words: list[list[str]]) -> tuple[Found, dict[str, str]]:
    """Whether the stimuli in `run` and the full runs beside them let `dungeon` go live as `build`, by the PM's `words`
    behind `simple`; and the rows' files that those runs were played on."""
    word, reason, needs = _word(words, dungeon)
    found, sql = Found([], needs | {("guard",): worlds.watch([])}, []), {}
    try:
        if dungeon not in DUNGEONS:
            raise Refused([f"dungeon: the simpler rule is for {', '.join(DUNGEONS)}, not for {dungeon}"])
        if report.get("kind") != f"dojo-{dungeon}-stim":
            raise Refused([f"kind: {run.name} is of the kind {report.get('kind')}, and {dungeon} was asked for"])
        if f"-{dungeon}-stim-" not in run.name:
            raise Refused([f"kind: {run.name} says that it is {report.get('kind')}, and its name says something else"])
        report = named(report)
        kept, damaged, rests = sets._kept(files, run, dungeon, build, _since(files, run.parent, build))
        found.rests.extend(rests)
        by, wrong = sets.commits(repo, report, build)
        found.bad.extend(wrong)
        if damaged:
            raise Refused(damaged)  # nothing that rests on them can be asked
        if by is not None:
            sql = _look(files, repo, run, report, [its for its in kept.values() if not its.another], kept, build, by,
                        dungeon, (word, reason), signed, found)
    except Refused as error:
        found.bad.extend(error.reasons)
    except sets.UNREAD as error:
        found.bad.append(f"a record of {run.name} or beside it can't be read ({type(error).__name__}: {error})")
    return found, sql


def _look(files: Files, repo: Path, run: Path, report: dict, mine: list[sets.Kept], kept: dict[str, sets.Kept],
          build: str, by: str, dungeon: str, word: tuple[str | None, str], signed: Path,
          found: Found) -> dict[str, str]:
    """What the judge's own code and the build's folders say, into `found`."""
    realm, source = worlds.logs(report), report["source"]
    played, every, going, seen = _worlds(files, mine, realm, source, dungeon, found)
    judged = [its for its in played if not its.other and not its.beside]
    said = judge.ask(repo, by, ASK, dungeon, repo, run, json.dumps([its.folder.name for its in played]), json.dumps(
        [its.folder.name for its in judged]))
    found.bad.extend(sets._also_read(files, run.parent.parent, said.pop("opened")))
    found.bad.extend(_said(run, report, said, {name for name, its in kept.items() if its.another}))
    watched, stimuli = sets._stimuli(files, run, kept, dungeon, run.name, realm, said, LATER)
    last = max([run.name[:15], *(worlds.stamp(world.last) for world in watched)])
    until = restart.first(run.parent, dungeon, last)
    runs = {its.folder.name: _runs(its, said, until) for its in played
            if "said" in said["voids"][its.folder.name] and "said" in said["results"][its.folder.name]
            and "said" in said["parts"]}
    _once(runs)
    here = [full for its in played if not its.elsewhere for full in runs.get(its.folder.name, [])]
    there = [full for its in played if its.elsewhere for full in runs.get(its.folder.name, [])]
    counted = [its for its in played if any(full.counts for full in runs.get(its.folder.name, []))]
    for its in (its for its in judged if any(of.booted for of in its.sessions)):
        found.bad.extend(sets._boot_logs(files, its.folder, its.state, its.sessions))
        verdict, detail = said["boots"][its.folder.name].get("said") or ("unread", "see above")
        if verdict != "pass":
            found.bad.append(f"G1 {verdict} in the boots of {its.folder.name}: {detail}")
        stimuli.rests.append(f"G1 {verdict}, by the judge's own code, in the boots of {its.folder.name}: {detail}")
    if len({json.dumps(its.state["sql"], sort_keys=True) for its in counted}) > 1:
        found.bad.append("full runs: they were played on different files of the rows")
    many = {what: sum(full.what == what for full in here) for what in ("lost", "held", "broken off")}
    clears = sum(full.counts for full in here)
    if clears < CLEARS:
        found.bad.append(f"full runs: {clears} cleared on this build and these rows before the restart test, and it "
                         f"takes {CLEARS}" + (f"; those of {' and '.join(going)}, which is still being played, aren't "
                                              "counted yet" if going else ""))
    found.needs.update({full.needs: Need("a full run on this build and these rows that was lost"
                                         f"{' and held ' if full.what == 'held' else ': '}{full.text}",
                                         reason=ALL_THE_SAME) for full in here if full.needs})
    elsewhere = {its.folder.name for its in played if its.elsewhere}
    for its in (its for its in mine if f"-{dungeon}-sets-" in its.folder.name and its.folder.name not in elsewhere):
        first, needs = _failed(its, runs.get(its.folder.name, []))
        found.rests[:0] = first
        found.needs.update(needs)
    found.needs["guard",] = worlds.watch([*watched, *(world for its in counted for world in its.own)])
    bars = ", ".join(str(gate["name"]) for gate in report.get("gates") or [])
    found.rests.extend([
        f"{dungeon}: build {build} by the SIMPLE rule, for the PM's reason: {word[1]}",
        "NOT asked: whether the sets passed (G2 to G7, G10, C1 to C7, C9), and the readings of Corla with a person, of "
        "live's rest settings and of a clash" if dungeon == FIRST else
        f"NOT asked: whether sets would pass ({', '.join(said['unasked'].get('said') or ['nobody knows which bars'])})",
        f"NOT known: how often a group wins. {clears} cleared and {many['lost']} lost says little about that",
        *["NOT known: whether the party of a cleared run regrouped. This build doesn't record it"] * any(
            full.counts and full.blind for full in here),
        f"NOT measured by anybody on this build: "
        + "; ".join(_not_measured(files, mine, here, dungeon, said["levels"].get("said") or [])),
        *(line + (f": {bars}, by the judge {by}; they are the build's last ones"
                  if line.startswith(f"stimuli {run.name} ") else "") for line in stimuli.rests),
        f"full runs on this build and these rows: {clears} cleared, "
        + ", ".join(f"{count} {what}" for what, count in many.items()),
        *(f"  {full.what}{', not counted' * (full.what == 'cleared' and not full.counts)} {full.names}: {full.text}"
          for full in here),
        *(f"not counted, on other rows: {full.names}: {full.text}" for full in there),
        *(_verdict(files, its) for its in mine if f"-{dungeon}-sets-" in its.folder.name),
        f"worlds of this build: {len(every)}, in {len(mine)} run folders; not in order: "
        + (", ".join(filter(None, every.values())) or "none"),
        _rest(word[0], counted)])
    if others := [its.folder.name for its in mine
                  if (kind := DUNGEONS[dungeon].kind.fullmatch(its.folder.name)) and kind["other"]]:
        found.rests.append(f"played on this build and NOT read here, but for how its worlds ended: {', '.join(others)}")
    found.rests.append("crash dumps from the time of this build's runs: none in "
                       + worlds.no_dumps(home for home, _ in seen))
    for part in (sets._signable(report, said), stimuli._replace(rests=[]), hangs.check(files, seen, signed),
                 restart.since(files, run.parent, realm, source, dungeon, run.name[:15], last, "the stimuli"),
                 *([beside.check(files, run, report, dungeon, signed, simple=True)] if dungeon == FIRST else [])):
        found.bad.extend(part.bad)
        found.needs.update(part.needs)
        found.rests.extend(part.rests)
    return counted[0].state["sql"] if counted else {}
