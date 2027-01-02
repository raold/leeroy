"""Made-up records of a judged dungeon, as the real writers leave them, for the tests of the release's checks: a realm's
folders, the output of its worlds as the core ends it, runs of Strand's test by its runner's own plan, verdicts and
judgment, and a dungeon's sets with their stimuli. Nothing here comes from a real run."""
from __future__ import annotations

import contextlib
import copy
from datetime import datetime, timedelta
import functools
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "dojo"), str(ROOT / "dojo" / "tests")]
import test_brc_judge as good  # noqa: E402 - the dojo's own whole runs of Blackrock
import test_sota as match  # noqa: E402 - and its made-up matches
from instance_lines import pulls_of, told  # noqa: E402 - what the stimuli's own instances write
from leeroy_dojo.realm import basis, brc, ids, sets, sota, stim  # noqa: E402

DAY = datetime(2026, 12, 20)
STAMP = "%Y%m%d_%H%M%S"
UP = "WORLD: World Initialized In 2 Minutes 11 Seconds"
HALTING = "Halting process..."
TICK = """Update time diff: {ms}ms with 0 players online
Last 2 diffs summary:
|- Mean: 279ms
|- Median: 11ms
|- Percentiles (95, 99, max): 20ms, 33ms, {ms}ms"""
CLOSED = "All connections on DatabasePool 'dojobrc_auth' closed."
# The last ten lines and more of a real output, 2026-12-25.
ENDED = "\n".join(["Server shutdown in 1 second(s).", "Logging out all bots...", HALTING, *(
    line for name in ("characters", "world", "auth") for line in (
        f"Closing down DatabasePool 'dojobrc_{name}'. Waiting for 0 queries to finish...",
        f"Asynchronous connections on DatabasePool 'dojobrc_{name}' terminated. "
        "Proceeding with synchronous connections.",
        f"All connections on DatabasePool 'dojobrc_{name}' closed."))])
assert ENDED.endswith(CLOSED)
HALTED = ENDED.split(HALTING)[0] + HALTING  # it crashed while it unloaded its maps, as on 2026-12-24
CRASHED = "the last line before a crash"
ERRORS = ("Table `creature` has a wrong map", "a second one of the core's own", "and a third")  # none names Blackrock

SOURCE = dict(revisions=dict(source="a" * 40, core="1" * 40, playerbots="2" * 40, dungeonclear="3" * 40),
              worldserver_sha256="4" * 64, layout_sha256="5" * 64, configs={})
PROBE = dict(size=7, matches=0, negative=False, ab_baseline=False, probe=True, switch_off=False, led=False)
SMALL = dict(size=7, matches=1, negative=True, ab_baseline=False, probe=False, switch_off=True, led=True)
FULL = dict(SMALL, size=15, matches=3, ab_baseline=True)


def part(name):
    """A module of the release's checks; a test without it fails and doesn't stop."""
    folder = ROOT / "scripts" / "release_checks"
    if not (folder / f"{name}.py").is_file():
        raise AssertionError(f"there is no scripts/release_checks/{name}.py")
    if str(folder.parent) not in sys.path:
        sys.path.insert(0, str(folder.parent))
    return importlib.import_module(f"release_checks.{name}")


def command():
    spec = importlib.util.spec_from_file_location("release_native", ROOT / "scripts" / "ac-release-native.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise AssertionError((args, done.stderr))
    return done.stdout.strip()


def init(repo):
    git(repo.parent, "init", "-q", "-b", "main", str(repo))
    for key, value in (("user.name", "Release test"), ("user.email", "release@example.invalid"),
                       ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
        git(repo, "config", key, value)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dated(path, at):
    """The file as old as the run it belongs to."""
    os.utime(path, (at.timestamp(),) * 2)
    return path


@functools.cache
def _case(name, size, bg, mode, control):
    """A case that passes, by the runner's own verdict on the dojo tests' own match."""
    if mode == "probe":
        seen = match.probed()
    elif mode == "led":
        seen = match.led_match(size)
    elif bg == "ab":
        seen = dict(match.observation(bg="ab"), rounds=[match.quiet(1)])
    elif control or mode == "negative":
        seen = match.stranded(match.observation(size, mode))
    elif size == 7:
        seen = match.smoke(match.observation(7))
    else:
        seen = match.series()[int(name[-1]) - 1]["observation"]  # the three make one series
    said = sota.verdict(seen, token=match.TOKEN, mode=mode, size=size, bg=bg, control=bool(control))
    case = dict(name=name, bg=bg, mode=mode, **(dict(control=control) if control else {}), size=size,
                token=match.TOKEN, fixture_checkpoint_sha256="f" * 64, observation=seen, **said)
    if mode != "probe":
        case["pmon"] = dict(total_s=42.0, bot_seconds=sota.bot_seconds(seen), rate=sota.pmon_rate(42.0, seen),
                            top=["health", "melee"], sample="ok")
    return case


class Realm:
    """A dojo realm: the folder of its runs, the one of its worlds' outputs, and the layout that every report names."""

    def __init__(self, root, name="claude-brc"):
        self.runs, home = Path(root) / "data" / "runs", Path(root) / "instances" / name
        self.logs, self.layout = home / "logs", home / "layout.json"
        self.runs.mkdir(parents=True)
        self.logs.mkdir(parents=True)
        self.server = home / "bin" / "worldserver.exe"
        self.server.parent.mkdir()
        self.server.write_bytes(b"MZ")
        self.ticks = set()

    def tick(self, at, ms):
        """A tick in the realm's own log, as the core writes it once it is over: at this time, or at "hh:mm:ss"."""
        if isinstance(at, str):
            at = datetime.fromisoformat(f"{DAY:%Y-%m-%d} {at}")
        self.ticks.add((at, ms))
        (self.logs / "Ticks.log").write_text("".join(f"{at:%Y-%m-%d %H:%M:%S} {line}\n" for at, ms in sorted(self.ticks)
                                                     for line in TICK.format(ms=ms).splitlines()), encoding="utf-8")

    def world(self, at, end=ENDED, up=True, minutes=5):
        """The output of a world that started at this time, a datetime or "hh:mm", and what it ended with."""
        if isinstance(at, str):
            at = DAY + timedelta(hours=int(at[:2]), minutes=int(at[3:]))
        path = self.logs / f"worldserver-{at:{STAMP}}.out"
        path.write_text("\n".join([*[UP] * up, "a line of the world's own", end, ""]), encoding="utf-8")
        if up:
            self.tick(at + timedelta(minutes=2, seconds=12), 541)  # every real one has such a line
        return dated(path, at + timedelta(minutes=minutes))

    def dump(self, at, name="020e207d73eb_worldserver.exe_[20-12_18-50-0].dmp"):
        """What the core leaves of a crash at this hour, in the folder that it makes at the first one."""
        folder = self.server.parent / "Crashes"
        folder.mkdir(exist_ok=True)
        (folder / name).write_bytes(b"MDMP")
        return dated(folder / name, DAY + timedelta(hours=at))

    def strand(self, hour, run, *, source=None, spoil=None, played=None, worlds=None, kept=None, seen=None,
               killed=False, **more):
        """A run of Strand's test that began at this hour. `spoil`: what a case failed on, by its name, "behavior" or
        "plumbing"; `played`: how many cases were, if not all; `worlds`: each one's end; `seen` changes a case's
        observation before it is judged, by its name; a `killed` runner left no report; `more` goes over the report
        after its judgment."""
        at = DAY + timedelta(hours=hour)
        folder = self.runs / f"{at:{STAMP}}-sota-{hour:08x}"
        folder.mkdir()
        source = source or SOURCE
        (folder / "source.json").write_text(json.dumps(dict(kind="dojo-sota-source", source=source)),
                                            encoding="utf-8")
        specs = sota.plan(**run)
        cases = []
        for spec in specs[:played]:
            size = 15 if spec["bg"] == "ab" else run["size"]
            case = copy.deepcopy(_case(spec["name"], size, spec["bg"], spec["mode"], spec.get("control")))
            if change := (seen or {}).get(spec["name"]):
                change(case["observation"])
                case.update(sota.verdict(case["observation"], token=match.TOKEN, mode=spec["mode"], size=size,
                                         bg=spec["bg"], control=bool(spec.get("control"))))
            (folder / f"{spec['name']}.jsonl").write_text("".join(json.dumps(dict(
                case["observation"], state=state, observed_at=1.0)) + "\n" for state in ("running", "done")),
                encoding="utf-8")
            if what := (spoil or {}).get(spec["name"]):
                case.update(ok=False, problems=[f"a {what} problem"], **{f"{what}_problems": [f"a {what} problem"]})
            log = folder / f"{spec['name']}-Server.log"
            log.write_text(f"{UP}\n{kept or ENDED}\n", encoding="utf-8")
            cases.append(dict(case, source=source, logs={"Server.log": sha(log)}))
        for n, end in enumerate([ENDED] * (len(cases) + 1) if worlds is None else worlds):
            self.world(at + timedelta(minutes=5 * n + 1), end, minutes=4)
        report = dict(kind="dojo-sota-acceptance", format=1, ok=False, source=source,
                      preflight=dict(ok=True, layout=str(self.layout), failed=0, checks=[]), **run,
                      planned=[spec["name"] for spec in specs], cases=cases, stopped=True, out=str(folder))
        sota.judge(report)
        report.update(more)
        if not killed:
            (folder / "report.json").write_text(json.dumps({k: v for k, v in report.items() if v is not ...}),
                                                encoding="utf-8")
        return folder


BEFORE, TESTED = "20261219_150000-brc-control-77777777", "20261220_173000-tjs-restart"  # another build's
FOLLOWS, THRONE = "20261221_100000-brc-control-88888888", "20261220_060000-tott-stim-99999999"
SETS, STIM = "20261220_120000-brc-sets-aaaaaaaa", "20261220_100000-brc-stim-bbbbbbbb"
OLDER = "20261220_090000-brc-stim-cccccccc"
LINES = {name: lines for name, lines in good.STIMULI.items() if name != "xp"} | {"restart-prep": []}  # xp: from S5
PULLS = {name: dict(pulls=lines, shows=[]) for name, lines in pulls_of("brc").items()}
WATCHED = "watched from 2026-12-20 10:00:00 to 2026-12-20 14:00:00: claude-brc\n"
ROWS = {"creature": "1", "spell_dbc": "2"}
# What was played beside the sets, each by its approval line: the folder, the report's file and what it says of itself.
BESIDE = {
    "rounds": ("20261220_080000-brc-rounds-dddddddd", "rounds-report.json",
               dict(kind="dojo-brc-rounds", plan="r5-rows", finished=True, may_start="yes", because=[], beside=[],
                    rounds=[dict(name="obsidius", tries=[dict(plan="tp-rounds-1")])], full=dict(plan="tp-rounds-2"))),
    **{f"reading {what}": (f"20261220_{hour}0000-brc-live-{name}-eeeeeeee", "live-report.json", dict(
        kind="dojo-brc-live", reading=name, answer=answer, aside=None, left=[], held=[], world_ended=[],
        tries=[dict(plan=f"tp-{name}-1")], bosses=bosses and dict(read=["Corla", "Beauty"], unread=[], never=[])))
       for what, hour, name, answer, bosses in (
           ("corla", 15, "corla-human", "the release goes on, with a note on the beams for the owner", False),
           ("rest", 16, "like-live", "no pull was lost with too little mana at Corla and Beauty", True),
           ("clash", 17, "clash", "no line of a clash at Corla and Beauty", True))}}
RESTARTED = """The restart test with bots inside, on the judged build {build}
R1 passed: five bots inside, shut down between two fights, {0}
R2 passed: the same in the fight with Corla, {1}
R3 passed: the process was killed, {2}
R4 passed: stopped without the rows, {3}, started with them, {4}
"""


def began(folder):
    return datetime.strptime(folder[:15], STAMP)


def _inserts(table, column, numbers):
    return "".join(f"INSERT INTO `{table}` (`{column}`) VALUES ({n});\n" for n in sorted(numbers))


# The rows' files as the installer writes them, with the ids that Blackrock's first gate counts.
SQL = {"blackrock-caverns.sql": _inserts("spell_dbc", "ID", good.IDS.spells)
       + "INSERT INTO `instance_template` (`map`, `script`) VALUES (645, 'instance_made_up');\n",
       "blackrock-caverns-creatures.sql": _inserts("creature_template", "entry", good.IDS.entries)
       + _inserts("creature", "guid", good.IDS.guids)}


@functools.cache
def _whole():
    """Whole sets that Blackrock's own judge passes: the state's runs, and each session's lines."""
    ran, lines = [], dict(s1=[], s2=[])
    for name, seed, run in seeds():
        session, number = "s1" if name == "A" else "s2", len(ran) + 1
        lines[session] += in_instance(run, number)
        ran.append(dict(set=name, seed=seed, session=session, plan=f"tp-{name}-{seed}",
                        record=dict(run.record, instanceId=number), manual=False, crashed=False))
    return ran, lines


def seeds():
    """Every set's seeds in their order, each with a run that passes."""
    for spec, played in zip(sets.BRC.specs, ([good.run() for _ in range(10)], good.five(),
                                             [good.run(level=81, extra=good.STIMULI["xp"])])):
        yield from ((spec.name, seed, run) for seed, run in zip(spec.seeds(), played))


def in_instance(run, number):
    """What this run writes in the instance of this number."""
    of = [line if not line.startswith("dojo_") else re.sub("instance=[0-9]+", f"instance={number}", line)
          if "instance=" in line else f"{line} instance={number}" for line in run.lines]
    order = dict(dojo_brc_pool=0, dojo_brc_mech=2)  # an instance's span is from its pools to its mech line
    return sorted(of, key=lambda line: order.get(line.split()[0], 1))


class JudgedCase(unittest.TestCase):
    """Blackrock's sets, passed on a made-up build of a scratch repository, whose judge is this checkout's own dojo/:
    the script asks the judge's commit and never its own copy."""
    AFTER = 0  # by how many hours the three readings and the restart test, which follow the sets, come later than usual

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-judged-")
        cls.addClassCleanup(temporary.cleanup)
        cls.repo = repo = Path(temporary.name) / "repo"
        shutil.copytree(ROOT / "dojo" / "leeroy_dojo", repo / "dojo" / "leeroy_dojo",
                        ignore=shutil.ignore_patterns("__pycache__"))
        init(repo)
        cls.before, cls.build, cls.judge = map(cls.commit, ("before", "build", "judge"))
        git(repo, "checkout", "-qb", "request")
        cls.inside = cls.commit("inside", "modules/native.cpp", "dojo/leeroy_dojo/note.py")  # a pull request's commit
        git(repo, "checkout", "-q", "main")
        git(repo, "merge", "-q", "--no-ff", "-m", "Merge pull request #901 from x/both\n\nBoth sides", "request")
        cls.merged = git(repo, "rev-parse", "HEAD")
        cls.later = cls.commit("later")
        git(repo, "update-ref", "refs/remotes/origin/main", cls.merged)

    @classmethod
    def commit(cls, text, *names, title=None):
        for name in names or ("note",):
            (cls.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (cls.repo / name).write_text(text, encoding="utf-8")
        git(cls.repo, "add", ".")
        git(cls.repo, "commit", "-qm", title or text)
        return git(cls.repo, "rev-parse", "HEAD")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-judged-runs-")
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.realm = Realm(self.data)
        self.runs = self.realm.runs
        built = dict(SOURCE, revisions=dict(SOURCE["revisions"], source=self.build))
        self.source = dict(built, judge=self.judge, rows_sha256=basis.digest(ROWS))
        self.sql = self.data / "data" / "sql"
        self.sql.mkdir()
        for name, text in SQL.items():
            (self.sql / name).write_text(text, encoding="utf-8")
        self.preflight = dict(ok=True, layout=str(self.realm.layout), failed=0, checks=[])
        self.report, self.state = self.passed(self.source)
        self.ends, self.approvals, self.guard, self.dungeon = {}, [], WATCHED, "brc"
        self.errors = ERRORS
        self.waits = {}  # the minutes that a session's world start was held for a game, by folder and number
        for hour, run in enumerate((PROBE, SMALL, FULL, FULL)):
            self.realm.strand(hour, run, source=built)
        self.stim(STIM)
        self.beside_file, self.beside = {}, {}
        for line, (folder, name, said) in BESIDE.items():
            if line != "rounds":
                folder = f"{began(folder) + timedelta(hours=self.AFTER):{STAMP}}{folder[15:]}"
            self.sessions(folder)
            self.put_beside(line, self.runs / folder / name, self.runs / folder,
                            json.dumps(dict(said, format=1, source=self.source, paused=None)))
        proof = self.restarted(18 + self.AFTER)
        self.put_beside("restart", proof, proof.parent, proof.read_text(encoding="utf-8"))
        self.whole = dict(self.beside)

    def put_beside(self, line, path, named, text):
        """The file of something played beside the sets, and its approval line, with the hash of the file as it is
        when the command is asked."""
        path.write_text(text, encoding="utf-8")
        what = line.split()[-1]
        self.beside_file[what], self.beside[what] = path, lambda: f"{line} {named} {sha(path)}"

    def sessions(self, folder, ends=(ENDED,), booted=True, source=None):
        """The state of something that was played beside the sets: a session for each of these ends, 20 minutes apart,
        with its world's output and the log that it kept of it."""
        run, ran = self.runs / folder, []
        for n, end in enumerate(ends, 1):
            start = began(folder) + timedelta(minutes=20 * (n - 1), seconds=20)
            self.realm.world(start + timedelta(seconds=40), end, minutes=15)
            ran.append(dict(name=f"s{n}", started_at=start.timestamp(), booted=booted, closed=True,
                            native_logs=self.log(run / f"s{n}", end)))
        (run / "state.json").write_text(json.dumps(dict(
            source=source or self.source, sessions=ran, faults=[], inflight=None,
            runs=[dict(set="corla-human", session="s1", seed=61, plan="tp-1", record=dict(
                instance=7, startedAtMs=int(ran[0]["started_at"] + 90) * 1000))])), encoding="utf-8")
        return run

    def another(self, folder, ends=(ENDED,), **more):
        """A run of another build, with more in its source, and its state as old as it."""
        source = dict(self.source, revisions=dict(self.source["revisions"], source="c" * 40), **more)
        run = self.sessions(folder, ends, source=source)
        dated(run / "state.json", began(folder) + timedelta(minutes=30))
        return run

    def server_named(self, folder, end=ENDED, build="9" * 64, worlds=()):
        """What another dungeon's restart test leaves: a world, and a report that names its server and no commit."""
        run = self.runs / folder
        run.mkdir(exist_ok=True)
        (run / "report.json").write_text(json.dumps(dict(
            kind="dojo-tjs-restart", format=1, build=build, sets=None, end="passed", proof=[], worlds=list(worlds))),
            encoding="utf-8")
        dated(run / "report.json", began(folder) + timedelta(minutes=30))
        self.realm.world(began(folder) + timedelta(minutes=5), end)
        return run

    def restarted(self, hour=18, ends=(ENDED, ENDED, CRASHED, ENDED, ENDED), up=()):
        """The evidence of a restart test that began at this hour, in its folder, with its worlds: these ends, the third
        one killed, and those in `up`, by their number, never up."""
        at = DAY + timedelta(hours=hour)
        folder = self.runs / f"{at:{STAMP}}-brc-restart"
        folder.mkdir()
        its = [self.realm.world(at + timedelta(minutes=20 * n + 1), end, up=n not in up, minutes=18)
               for n, end in enumerate(ends)]
        (folder / "restart.txt").write_text(RESTARTED.format(
            *(world.name for world in its), build=self.source["worldserver_sha256"]), encoding="utf-8")
        (folder / "steps.txt").write_text("".join(
            f"{at + timedelta(minutes=minutes, seconds=seconds)} {text}\n" for minutes, seconds, text in sorted((
                *((20 * n + 2, 0, f"w{n + 1}: up, {world.name}") for n, world in enumerate(its)),
                (18, 27, "w1 +1040 s: server shutdown 30"), (19, 0, "not running"),
                (19, 0, "w1 +1073 s: ended in order"),
                (38, 27, "w2 +1040 s: server shutdown 30"), (39, 0, "not running"),
                (45, 0, "w3 +240 s: the boss in instance 2: pulled and killed"),
                (59, 8, "w3 +1088 s: the process is killed; its output was last written at +1080 s"),
                (59, 10, "not running"),
                (78, 27, "w4 +1040 s: server shutdown 30"), (79, 0, "not running"),
                (98, 27, "w5 +1040 s: server shutdown 30"), (99, 0, "not running")), key=lambda line: line[:2])),
            encoding="utf-8")
        return folder / "restart.txt"

    def passed(self, source):
        """What the runner and the judge write of whole sets that passed."""
        both = dict(kind="dojo-brc-sets", format=1, source=source, overlay="dungeon-gate", mode="read", rows=ROWS,
                    sql=ids.fingerprints(self.sql / name for name in SQL))
        state = dict(both, cap=85, set_seeds={spec.name: list(spec.seeds()) for spec in sets.BRC.specs}, quality="epic",
                     settings={}, sessions=[], faults=[], voids=[], inflight=None,
                     judged_with=dict(stimuli_report=STIM, stimuli=told("brc", LINES)),
                     runs=copy.deepcopy(_whole()[0]))
        report = dict(both, ok=True, preflight=self.preflight, paused=None, void_error=None, judged_by=source["judge"],
                      merges=[], left={}, stopped=True, faults=0, voids=[], not_booted=0, rows_unknown=[],
                      stimuli_report=STIM, crashed=0, manual=0, boots=2,
                      gates=[dict(name=name, verdict="report" if name == "C6" else "pass", detail="")
                             for name in brc.ORDER])
        return report, state

    def log(self, folder, end=None, up=True):
        """The Server.log that a run kept of a session, and its hash as the runner writes it down."""
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "Server.log").write_text("\n".join([*[UP] * up, *self.played(folder), end or ENDED, ""]),
                                           encoding="utf-8")
        return {"Server.log": sha(folder / "Server.log")}

    def played(self, session):
        """The lines of the runs that were played in this session's folder."""
        return _whole()[1].get(session.name, []) if "-sets-" in session.parent.name else []

    def stim(self, folder, lines=None, ends=(ENDED, ENDED), kept=None, **more):
        """A stimulus run, with its two boots."""
        run, at = self.runs / folder, began(folder)
        run.mkdir()
        logs = {}
        for n, end in enumerate(ends):
            self.realm.world(at + timedelta(minutes=10 * n + 1), end)
            session = ("before-restart", "after-restart")[n]
            logs[session] = self.log(run / session, kept)
        said = dict(kind="dojo-brc-stim", format=1, ok=True, source=self.source, rows=ROWS, merges=[],
                    preflight=self.preflight, out=str(run), stopped=True, native_logs=logs,
                    gates=[dict(name="G8", verdict="pass", detail="")],
                    stimuli=[dict(name=name, token=name, observation=dict(lines=of))
                             for name, of in (lines or LINES).items()], instances=PULLS)
        (run / "report.json").write_text(json.dumps(dict(said, **more)), encoding="utf-8")
        return dated(run / "report.json", at + timedelta(minutes=30))

    def stopped(self, folder):
        """A stimulus run whose runner was stopped under its second world: what it writes down as it goes, by its own
        code, and no log of that world."""
        report = self.stim(folder)
        stim.save_progress(report.parent, json.loads(report.read_text(encoding="utf-8")))
        report.unlink()
        shutil.rmtree(report.parent / "after-restart")
        return dated(report.with_name("progress.json"), began(folder) + timedelta(minutes=12))

    def judged_by(self, commit):
        """These sets and their stimuli, judged by another commit."""
        self.source["judge"] = self.report["judged_by"] = commit
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM)

    def hold(self, folder, *plans, text=None):
        """What the machine's guard held in a run's folder. An attempt of the named sets leaves their runs for it."""
        if folder == SETS:
            self.state["voids"] += [dict(set="A", seed=17, session="s1", plan=plan, record=None, manual=False,
                                         crashed=False, void="game", at="12:00:05", state="open") for plan in plans]
        (self.runs / folder).mkdir(exist_ok=True)
        said = dict(rule="r", unreadable=[], void=[dict(hold=1.0, instance="x", reason="game", at="12:00:05", tries=[
            dict(plan=plan, set="A", seed=17, state="open") for plan in plans])])
        path = self.runs / folder / "guard-void.json"
        path.write_text(text or json.dumps(said), encoding="utf-8")
        dated(path, began(folder))

    def play(self, folder, report, state, sessions=2, minutes=50):
        """The folder of a sets' run with its sessions, an hour apart, and its worlds; no report for None."""
        run, at = self.runs / folder, began(folder)
        run.mkdir(exist_ok=True)
        ran, plays = [], {}
        for n in range(1, sessions + 1):
            start = at + timedelta(minutes=60 * (n - 1), seconds=20)
            up = start + timedelta(minutes=self.waits.get((folder, n), 0), seconds=40)
            self.realm.world(up, self.ends.get((folder, n), ENDED), minutes=minutes)
            plays[f"s{n}"] = (up + timedelta(minutes=1)).timestamp()
            ran.append(dict(name=f"s{n}", started_at=start.timestamp(), booted=True, closed=True,
                            boot_server_lines=len(good.BOOT.lines), boot_errors_lines=len(self.errors),
                            native_logs=self.log(run / f"s{n}", self.ends.get((folder, f"s{n}")))))
            for name, lines in (("Server", good.BOOT.lines), ("Errors", self.errors)):
                (run / f"s{n}" / f"boot-{name}.log").write_text("".join(f"{line}\n" for line in lines),
                                                                encoding="utf-8")
        if state is not None:
            state = copy.deepcopy(dict(state, sessions=state["sessions"] or ran))
            plays.update({session["name"]: session["started_at"] + 100 for session in state["sessions"]
                          if session not in ran})
            for n, played in enumerate(state["runs"]):
                if played["record"] and played["session"] in plays:
                    played["record"].setdefault("startedAtMs", int(plays[played["session"]] + 60 * n) * 1000)
            (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
        if report is not None:
            given = dict(out=str(run), sessions=len(state["sessions"] if state else ran))
            (run / "report.json").write_text(json.dumps({k: v for k, v in dict(given, **report).items()
                                                         if v is not ...}), encoding="utf-8")
        return run

    def answer(self, change=lambda: None):
        """What the command says of the sets, and its exit code."""
        if "attempts" not in self.report:
            layout = SimpleNamespace(data=self.data / "data")
            try:
                self.report["attempts"] = sets.attempts(layout, sets.BRC, self.runs / SETS, self.source)
            except Exception:  # noqa: BLE001 - a source that is damaged on purpose
                self.report["attempts"] = []
        return self.ask(self.play(SETS, self.report, self.state), change)

    def ask(self, run, change=lambda: None):
        """What the command says of the report in this folder, with the lines that are signed."""
        covered, signed = self.data / "covered.txt", self.data / "approvals.txt"
        covered.write_text(self.guard or "", encoding="utf-8")
        lines = [f"release {self.build} {sha(run / 'report.json')}"]
        lines += [f"guard {covered} {sha(covered)}"] if self.guard is not None else []
        signed.write_text("\n".join([*lines, *(line() if callable(line) else line
                                               for line in [*self.beside.values(), *self.approvals]), ""]),
                          encoding="utf-8")
        self.argv = ["report", "--repo", str(self.repo), "--run", str(run), "--sha", sha(run / "report.json"),
                     "--strand", str(self.runs), "--build", self.build, "--dungeon", self.dungeon,
                     "--approvals", str(signed)]
        change()
        return self.command(self.argv)

    def command(self, argv):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            try:
                code = command().main(argv)
            except SystemExit as error:
                code = error.code
            except Exception as error:  # noqa: BLE001 - a stack trace is no reason
                self.fail(f"the command stopped: {error!r}")
        return code, out.getvalue()

    def goes_on(self, **kw):
        code, said = self.answer(**kw)
        self.assertEqual(code, 0, said)
        return said

    def refused(self, words, **kw):
        code, said = self.answer(**kw)
        self.assertEqual(code, 1, said)
        self.assertRegex(said, words)
        self.assertRegex(said, "(?m)^REFUSED: ")
        return said
