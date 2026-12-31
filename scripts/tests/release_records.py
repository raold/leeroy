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
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "dojo"), str(ROOT / "dojo" / "tests")]
import test_sota as match  # noqa: E402 - the dojo's own made-up matches
from leeroy_dojo.realm import brc, sets, sota  # noqa: E402

DAY = datetime(2026, 12, 20)
STAMP = "%Y%m%d_%H%M%S"
UP = "WORLD: World Initialized In 2 Minutes 11 Seconds"
HALTING = "Halting process..."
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

    def world(self, at, end=ENDED, up=True, minutes=5):
        """The output of a world that started at this time, a datetime or "hh:mm", and what it ended with."""
        if isinstance(at, str):
            at = DAY + timedelta(hours=int(at[:2]), minutes=int(at[3:]))
        path = self.logs / f"worldserver-{at:{STAMP}}.out"
        path.write_text("\n".join([*[UP] * up, "a line of the world's own", end, ""]), encoding="utf-8")
        return dated(path, at + timedelta(minutes=minutes))

    def strand(self, hour, run, *, source=None, spoil=None, played=None, worlds=None, kept=None, **more):
        """A run of Strand's test that began at this hour. `spoil`: what a case failed on, by its name, "behavior" or
        "plumbing"; `played`: how many cases were, if not all; `worlds`: each one's end; `more` goes over the report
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
            case = copy.deepcopy(_case(spec["name"], 15 if spec["bg"] == "ab" else run["size"], spec["bg"],
                                       spec["mode"], spec.get("control")))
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
        (folder / "report.json").write_text(json.dumps({k: v for k, v in report.items() if v is not ...}),
                                            encoding="utf-8")
        return folder


SETS, STIM = "20261220_120000-brc-sets-aaaaaaaa", "20261220_100000-brc-stim-bbbbbbbb"
OLDER = "20261220_090000-brc-stim-cccccccc"
LINES = {"wipe": ["dojo_brc_stim name=wipe obsidius_attackable=1 engaged=1 forced=1"],
         "restart": ["dojo_brc_stim name=restart obsidius_attackable=1 engaged=1 forced=0"]}
WATCHED = "watched from 2026-12-20 12:00:00 to 2026-12-20 14:00:00: claude-brc\n"
# What was played beside the sets, each by its approval line: the folder, the report's file and what it says of itself.
BESIDE = {
    "rounds": ("20261220_080000-brc-rounds-dddddddd", "rounds-report.json",
               dict(kind="dojo-brc-rounds", may_start="yes", because=[], beside=[])),
    **{f"reading {what}": (f"20261220_{hour}0000-brc-live-{name}-eeeeeeee", "live-report.json", dict(
        kind="dojo-brc-live", reading=name, answer=answer, aside=None, left=[], held=[],
        bosses=bosses and dict(read=["Corla", "Beauty"], unread=[], never=[])))
       for what, hour, name, answer, bosses in (
           ("corla", 15, "corla-human", "the release goes on, with a note on the beams for the owner", False),
           ("rest", 16, "like-live", "no pull was lost with too little mana at Corla and Beauty", True),
           ("clash", 17, "clash", "no line of a clash at Corla and Beauty", True))}}
RESTARTED = """The restart test with bots inside, on the judged build {build}
R1 passed: five bots inside, shut down between two fights
R2 passed: the same in the fight with Corla
R3 passed: the process was killed
R4 passed: stopped without the rows, started with them
"""


def began(folder):
    return datetime.strptime(folder[:15], STAMP)


class JudgedCase(unittest.TestCase):
    """Blackrock's sets, passed on a made-up build of a scratch repository, whose judge is this checkout's own dojo/:
    the script asks the judge's commit and never its own copy."""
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
        self.source = dict(built, judge=self.judge, rows_sha256="6" * 64)
        self.preflight = dict(ok=True, layout=str(self.realm.layout), failed=0, checks=[])
        self.report, self.state = self.passed(self.source)
        self.ends, self.approvals, self.guard, self.dungeon = {}, [], WATCHED, "brc"
        for hour, run in enumerate((PROBE, SMALL, FULL, FULL)):
            self.realm.strand(hour, run, source=built)
        self.stim(STIM)
        self.beside_file, self.beside = {}, {}
        for line, (folder, name, said) in BESIDE.items():
            (self.runs / folder).mkdir()
            self.put_beside(line, self.runs / folder / name, self.runs / folder,
                            json.dumps(dict(said, format=1, source=self.source, paused=None)))
        proof = self.data / "restart.txt"
        self.put_beside("restart", proof, proof, RESTARTED.format(build=self.source["worldserver_sha256"]))
        self.whole = dict(self.beside)

    def put_beside(self, line, path, named, text):
        """The file of something played beside the sets, and its approval line, with the hash of the file as it is
        when the command is asked."""
        path.write_text(text, encoding="utf-8")
        what = line.split()[-1]
        self.beside_file[what], self.beside[what] = path, lambda: f"{line} {named} {sha(path)}"

    def passed(self, source):
        """What the runner and the judge write of whole sets that passed."""
        both = dict(kind="dojo-brc-sets", format=1, source=source, sql={"a.sql": "7" * 64}, overlay="dungeon-gate",
                    mode="read", rows={"creature": "1"})
        state = dict(both, cap=85, set_seeds={spec.name: list(spec.seeds()) for spec in sets.BRC.specs}, quality="epic",
                     settings={}, sessions=[], faults=[], inflight=None,
                     runs=[dict(set=spec.name, seed=seed, session="s1", plan=f"tp-{spec.name}-{seed}",
                                record={}, manual=False, crashed=False)
                           for spec in sets.BRC.specs for seed in spec.seeds()])
        report = dict(both, ok=True, preflight=self.preflight, paused=None, void_error=None, judged_by=source["judge"],
                      merges=[], left={}, stopped=True, sessions=2, faults=0, voids=[], not_booted=0, rows_unknown=[],
                      stimuli_report=STIM, crashed=0, manual=0, boots=2,
                      gates=[dict(name=name, verdict="report" if name == "G10" else "pass", detail="")
                             for name in brc.ORDER])
        return report, state

    def log(self, folder, end=None):
        """The Server.log that a run kept of a session, and its hash as the runner writes it down."""
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "Server.log").write_text(f"{UP}\n{end or ENDED}\n", encoding="utf-8")
        return {"Server.log": sha(folder / "Server.log")}

    def stim(self, folder, lines=None, ends=(ENDED, ENDED), kept=None, **more):
        """A stimulus run, with its two boots."""
        run, at = self.runs / folder, began(folder)
        run.mkdir()
        logs = {}
        for n, end in enumerate(ends):
            self.realm.world(at + timedelta(minutes=10 * n + 1), end)
            session = ("before-restart", "after-restart")[n]
            logs[session] = self.log(run / session, kept)
        said = dict(kind="dojo-brc-stim", format=1, ok=True, source=self.source, rows={"creature": "1"},
                    preflight=self.preflight, out=str(run), stopped=True, native_logs=logs,
                    gates=[dict(name="G8", verdict="pass", detail="")],
                    stimuli=[dict(name=name, observation=dict(lines=of)) for name, of in (lines or LINES).items()])
        (run / "report.json").write_text(json.dumps(dict(said, **more)), encoding="utf-8")
        return dated(run / "report.json", at + timedelta(minutes=30))

    def judged_by(self, commit):
        """These sets and their stimuli, judged by another commit."""
        self.source["judge"] = self.report["judged_by"] = commit
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM)

    def hold(self, folder, *plans, text=None):
        """What the machine's guard held in a run's folder."""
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
        ran = []
        for n in range(1, sessions + 1):
            start = at + timedelta(minutes=60 * (n - 1), seconds=20)
            self.realm.world(start + timedelta(seconds=40), self.ends.get((folder, n), ENDED), minutes=minutes)
            ran.append(dict(name=f"s{n}", started_at=start.timestamp(), booted=True, closed=True,
                            native_logs=self.log(run / f"s{n}", self.ends.get((folder, f"s{n}")))))
        if state is not None:
            (run / "state.json").write_text(json.dumps(dict(state, sessions=state["sessions"] or ran)),
                                            encoding="utf-8")
        if report is not None:
            (run / "report.json").write_text(json.dumps({k: v for k, v in dict(dict(out=str(run)), **report).items()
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
        run = self.play(SETS, self.report, self.state)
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
