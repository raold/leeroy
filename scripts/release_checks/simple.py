"""The simpler rule for Blackrock Caverns, by one signed word of the PM's: the build's last stimuli passed, no world of
the build crashed without a line that says why, and at least three full runs on its rows killed every boss before the
restart test. The sets' verdict and the three readings aren't asked, and the yes says so. Sets that failed, or
whose verdict nobody can read, are its first line. Each failed bar needs a line of its own, and so has every other no
(PM, 2027-01-01).

Nobody has to name the full runs: every one that was played on the build is looked for, and a lost one needs a line of
its own, also if the guard held it. Only those of rounds and sets count; one of a reading, or for a person to read, is
named. A folder of a kind that isn't known here refuses, or the next new command would play full runs that nobody asks
for. What counts as cleared is the judge's own code to say, as in the sets (`judge`).

What this can't know: a run whose folder is gone, and one in the data folder of another realm."""
from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
import re
from typing import NamedTuple

from . import beside, judge, restart, sets, worlds
from .approvals import Files, Found, Need, Needs, Refused

DUNGEON = "brc"  # the only one that the rule is for
CLEARS = 3
COUNTED, NAMED = ("sets", "rounds"), ("live", "full")  # the kinds with full runs; those of the last two are only named
# No other kind has one: each try of it is stopped on its way, or it is played somewhere else.
KIND = re.compile(rf"{worlds.FOLDER.pattern}-(?:{DUNGEON}-(?:({'|'.join(COUNTED + NAMED)})|stim|diag|control)-.+|"
                  rf"{DUNGEON}-(?:restart|broken-off|trial)|sota-.+|tott-.+|tottdiag-stim-.+|"
                  r"(?:tjs|sc)-full-.+|beside-.+)")
# What dungeon-clear writes of a won run: of a plan's, and in its lab. There it is the scenario's goal, in the clash
# Obsidius's death. `objective-killed` is a win of a scenario with an objective, and the clash has none (DcLabJob.cpp).
WON, LAB_WON, NEVER_BEGAN = "success", "goal", "setup_failed"
# The stages of a setup at which nobody of the group can be inside yet. One that failed later is a lost run, since a
# death may be why: the dojo's own rule (SETUP_FAULTS).
NOBODY_INSIDE = ("spawning_bots", "provisioning", "grouping")
# What a report of the sets says for a no that isn't its bars'.
OWN_WORDS = ("error", "void_error", "judge_error", "settle_error", "shutdown_error", "paused", "stopped_early", "left")
STOPPED = "its runner stopped before it wrote down how it ended"
REST = {"live-rest": beside.LIVE_REST, "judged-rest": beside.JUDGED_REST}  # the word behind `simple`
WHY = "a release without the sets' verdict and without the three readings"
LATER = "a later stimulus run, and the release has to name the last"
ALL_THE_SAME = "why it may go live all the same"
NO_DATA = "no data"  # what the judge says of a bar that nothing measured
NOT_MEASURED = ("a person in the group at Corla", "mod-leeroy's rules in a boss fight", "a group at level 80")
# Runs in the judge's own code: argv is its dojo/, the repository, the stimuli's folder and, as JSON, the names of the
# folders beside it that full runs may have been played in, and of those on the build's rows.
ASK = r'''
from pathlib import Path
from types import SimpleNamespace
from leeroy_dojo.realm import basis, brc, brc_live, brc_rounds, brc_stim, ids, sets
from leeroy_dojo.realm.stim import stimuli_of
repo, run = sys.argv[2], Path(sys.argv[3])
played, here = ([run.parent / name for name in json.loads(names)] for names in sys.argv[4:])
basis.TREE, table, layout = Path(repo), sets.BRC, SimpleNamespace(data=run.parent.parent)
def read(folder, name="report"):
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
report = read(run)
source = report["source"]
# Each part that a folder with full runs may hold, and whether it is one.
parts = {part.name: not part.boss for part in brc_rounds.BY_NAME.values()} | {spec.name: True for spec in table.specs}
parts |= {name: name != "corla-human" for name in brc_live.READINGS}
def rows(folder, name):
    of = read(folder, name)
    return basis.digest(of["rows"]) == of["source"]["rows_sha256"]
def results(folder):
    said, state = {}, read(folder, "state")
    for entry in [*state["runs"], *state.get("voids", []), *state.get("faults", []), state.get("inflight")]:
        if entry and entry["set"] not in parts:
            raise ValueError(f"nobody knows whether {entry['set']} is a full run")
    # A reading whose runner was stopped never wrote whether it had stopped the run itself.
    runs = [dict(dict(manual=False), **entry) for entry in state["runs"]]
    for entry, its in sets._paired(folder, dict(state, runs=runs), table):
        if parts[entry["set"]]:
            of = brc._Parsed.of(its)
            whole = len(of.done) == len(brc.BOSSES) and "encounter" not in of.bad and not of.torn
            said[entry["plan"]] = dict(cleared=whole and of.cleared() is True, done=len(of.done), killed=of.killed,
                                       seconds=of.duration, deaths=of.deaths)
    return said
def boots(folder):
    state = read(folder, "state")
    paths, layers = sets._paths(layout, table)
    if ids.fingerprints(paths + layers) != state["sql"]:
        raise ValueError("the rows' files are not those that it was played on")
    of = sets.assemble(folder, state, table)[1]
    [gate] = [gate for gate in table.judge([], [], {}, of, ids.load_ids(paths, layers=layers)) if gate.name == "G1"]
    return [gate.verdict, gate.detail]
def gates():
    # A runner that wrote no instances goes with a judge that takes none.
    lines = stimuli_of(report["stimuli"], *[report[name] for name in ("instances",) if name in report])
    judged = {gate.name: gate.verdict for gate in table.stim_gates(lines)}
    return [[name, judged[name]] for name in brc_stim.GATES]
folders = [*sorted(run.parent.glob(f"*-{table.key}-stim-*")), *played]
answer(voids={folder.name: ask(sets.voids, folder) for folder in folders}, parts=ask(lambda: parts), gates=ask(gates),
       results={folder.name: ask(results, folder) for folder in played},
       boots={folder.name: ask(boots, folder) for folder in here},
       rows={folder.name: ask(rows, folder, "state") for folder in here}, stimuli_rows=ask(rows, run, "report"),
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


def named(report: dict) -> dict:
    """The stimuli's report with its judge under the name that the sets' report has for it. It has no other."""
    source = report.get("source")
    return dict(report, judged_by=source.get("judge"), rows_unknown=[]) if isinstance(source, dict) else report


def _word(lines: list[list[str]]) -> tuple[str | None, str, Needs]:
    """Which rest settings go live, the PM's reason, and the line that says it. It has to be there once."""
    words = [line for line in lines if line[1:2] and line[1] in REST]
    if len(words) != 1:
        return None, "", {("simple", f"<{' or '.join(REST)}>"): Need(WHY)}
    _, word, *reason = words[0]
    return word, " ".join(reason), {("simple", word): Need(WHY)}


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


def _worlds(files: Files, kept: list[sets.Kept], realm: Path, source: dict,
            found: Found) -> tuple[list[Played], dict[str, str], list[str]]:
    """How every world of the build ended, whatever was played in it: the folders that full runs may be in, each world
    with what a yes says of its end, and the folders of rounds or sets that are still being played. The stimuli's
    worlds and the newest restart test's have their own checks. An older one's killed world needs its line like any."""
    played, every, going = [], {}, []
    newest = max((its.folder.name for its in kept if restart.is_one(its.folder, DUNGEON)), default="")
    for folder, records, _ in kept:
        state, kind = records.get("state.json"), KIND.fullmatch(folder.name)
        if kind is None:
            found.bad.append(f"{folder.name}: nobody here knows what is played in a folder of this kind, and it may be "
                             "full runs")
        full = kind[1] if kind else None
        if full and state is None and any(folder.iterdir()):
            found.bad.append(f"{folder.name}: no state.json, so nobody knows which full runs it had")
        try:
            home = sets._realm(_report(records), realm)
            sessions = sets._sessions(state) if state and {"runs", "sessions"} <= state.keys() else []
            its = worlds.of(files, folder, home, [f"{of.start:{worlds.STAMP}}" for of in sessions])
            tests = folder.name == newest
            every.update({world.file: "" if world.up and world.ended else
                          f"{world.file}{', by the restart test' * tests}" for world in its})
            if tests or f"-{DUNGEON}-stim-" in folder.name:
                continue
            if sessions and _being_played(state, its, folder, home):
                of = [entry["seed"] for entry in _open(state)]
                found.bad.append(f"{folder.name}: {f'seed {of[-1]}' if of else 'it'} is still being played, so none of "
                                 "its runs are counted yet")
                going += [folder.name] * (full in COUNTED)
                continue
            own, against, needs = sets._sets_worlds(
                files, folder, home, sessions, decides=False, shown=full in COUNTED) if sessions else (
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
                    of["rows_sha256"] != source.get("rows_sha256")), full in NAMED, told, torn))
    return played, every, going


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


def _went(result: dict, record: dict) -> str:
    done, killed, deaths = result["done"], result["killed"], result["deaths"]
    dead = f"{done} of 5 bosses dead" + (f" by its lines and {killed} by its record" if killed != done else "")
    return f"{dead} in {result['seconds']} s, {deaths} death{'' if deaths == 1 else 's'}, level {record.get('level')}"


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
        if lab:
            text = (f"with a person in the group, and dungeon-clear's lab says: {word}"
                    + ", which is Obsidius's death and no word of the other four" * won)
        elif own and result:
            text = _went(result, own)
        elif record:
            text = (f"{STOPPED}, and " * (entry in stopped) + f"dungeon-clear's own list says: {word}"
                    + "; nobody checked what its group wore and how it rested" * won)
        else:
            text = (STOPPED if entry in stopped else "it left no record") + f", and {its.torn}" * bool(its.torn)
        if why := _plain(record.get("failReason")):
            text += f"; {why}"
        if entry.get("manual"):
            text += ", stopped at the runner's own limit"
        full = Full("lost", names, text, name, level=record.get("level"), needs=("lost_run", name, plan))
        if plan in held or "void" in entry:
            began = word != NEVER_BEGAN or record.get("setupStage") not in NOBODY_INSIDE
            full = full._replace(what="held", text=f"by the guard ({by}), {text}",
                                 needs=full.needs if (record or its.torn) and not won and began else ())
        elif entry in stopped and not record and not its.torn:
            full = full._replace(what="broken off", needs=(), text=STOPPED)
        elif (entry.get("crashed") or entry.get("gone") and not own) and _crashed(entry, its):
            full = full._replace(text="its world crashed", needs=())
        elif lab or not own:  # no record that the judge reads
            full = full._replace(what="cleared", needs=()) if won else full
        elif result and result["cleared"]:
            ended = f"{sets._played(record) + timedelta(seconds=record['durationS']):{worlds.STAMP}}"
            why = ("on other rows" if its.elsewhere else
                   "a reading, or a run for a person to read" if its.beside else
                   "not on the stimuli's server, commits and rows" if its.other else
                   "after the restart test had begun" if ended >= until else "")
            full = full._replace(what="cleared", counts=not why, needs=(),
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


def _said(run: Path, report: dict, said: dict) -> list[str]:
    """What the judge's own code has against the stimuli and the folders of full runs."""
    bad = [f"judge, {what}: {its['error']}" for what, its in said.items()
           if what not in ("voids", "results", "boots", "rows") and "error" in its]
    bad += [f"judge, {what} of {name}: {its['error']}" for what in ("voids", "results", "boots", "rows")
            for name, its in said[what].items() if "error" in its]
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


def _not_measured(files: Files, kept: list[sets.Kept], full: list[Full]) -> list[str]:
    seen = [(files.record(its.folder / beside.LIVE_FILE) or {}) for its in kept
            if f"-{DUNGEON}-live-" in its.folder.name]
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
    """Whether the stimuli in `run` and the full runs beside them let Blackrock go live as `build`, by the PM's `words`
    behind `simple`; and the rows' files that those runs were played on."""
    word, reason, needs = _word(words)
    found, sql = Found([], needs | {("guard",): worlds.watch([])}, []), {}
    try:
        if dungeon != DUNGEON:
            raise Refused([f"dungeon: the simpler rule is for {DUNGEON} alone, not for {dungeon}"])
        if f"-{DUNGEON}-stim-" not in run.name:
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
                        (word, reason), signed, found)
    except Refused as error:
        found.bad.extend(error.reasons)
    except sets.UNREAD as error:
        found.bad.append(f"a record of {run.name} or beside it can't be read ({type(error).__name__}: {error})")
    return found, sql


def _look(files: Files, repo: Path, run: Path, report: dict, mine: list[sets.Kept], kept: dict[str, sets.Kept],
          build: str, by: str, word: tuple[str | None, str], signed: Path, found: Found) -> dict[str, str]:
    """What the judge's own code and the build's folders say, into `found`."""
    realm, source = worlds.logs(report), report["source"]
    played, every, going = _worlds(files, mine, realm, source, found)
    judged = [its for its in played if not its.other and not its.beside]
    said = judge.ask(repo, by, ASK, repo, run, json.dumps([its.folder.name for its in played]), json.dumps(
        [its.folder.name for its in judged]))
    found.bad.extend(sets._also_read(files, run.parent.parent, said.pop("opened")))
    found.bad.extend(_said(run, report, said))
    watched, stimuli = sets._stimuli(files, run, kept, DUNGEON, run.name, realm, said, LATER)
    last = max([run.name[:15], *(worlds.stamp(world.last) for world in watched)])
    until = restart.first(run.parent, DUNGEON, last)
    runs = {its.folder.name: _runs(its, said, until) for its in played
            if "said" in said["voids"][its.folder.name] and "said" in said["results"][its.folder.name]
            and "said" in said["parts"]}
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
    for its in (its for its in mine if f"-{DUNGEON}-sets-" in its.folder.name and its.folder.name not in elsewhere):
        first, needs = _failed(its, runs.get(its.folder.name, []))
        found.rests[:0] = first
        found.needs.update(needs)
    found.needs["guard",] = worlds.watch([*watched, *(world for its in counted for world in its.own)])
    bars = ", ".join(str(gate["name"]) for gate in report.get("gates") or [])
    found.rests.extend([
        f"{DUNGEON}: build {build} by the SIMPLE rule, for the PM's reason: {word[1]}",
        "NOT asked: whether the sets passed (G2 to G7, G10, C1 to C7, C9), and the readings of Corla with a person, of "
        "live's rest settings and of a clash",
        f"NOT known: how often a group wins. {clears} cleared and {many['lost']} lost says little about that",
        f"NOT measured by anybody on this build: {'; '.join(_not_measured(files, mine, here))}",
        *(line + (f": {bars}, by the judge {by}; they are the build's last ones"
                  if line.startswith(f"stimuli {run.name} ") else "") for line in stimuli.rests),
        f"full runs on this build and these rows: {clears} cleared, "
        + ", ".join(f"{count} {what}" for what, count in many.items()),
        *(f"  {full.what}{', not counted' * (full.what == 'cleared' and not full.counts)} {full.names}: {full.text}"
          for full in here),
        *(f"not counted, on other rows: {full.names}: {full.text}" for full in there),
        *(_verdict(files, its) for its in mine if f"-{DUNGEON}-sets-" in its.folder.name),
        f"worlds of this build: {len(every)}, in {len(mine)} run folders; not in order: "
        + (", ".join(filter(None, every.values())) or "none"),
        _rest(word[0], counted)])
    for part in (sets._signable(report, said), stimuli._replace(rests=[]),
                 restart.since(files, run.parent, realm, source, DUNGEON, run.name[:15], last, "the stimuli"),
                 beside.check(files, run, report, DUNGEON, signed, simple=True)):
        found.bad.extend(part.bad)
        found.needs.update(part.needs)
        found.rests.extend(part.rests)
    return counted[0].state["sql"] if counted else {}
