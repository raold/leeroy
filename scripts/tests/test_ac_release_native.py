"""What `ac-release-native.py` refuses before a judged dungeon goes live: the judge's result, Strand of the Ancients'
own test and patch numbers below an installed one. Made-up reports, and a scratch repository whose judge is this
checkout's own dojo/, since the script asks the judge's commit and never its own copy."""
from __future__ import annotations

import contextlib
from datetime import datetime
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ac-release-native.py"
spec = importlib.util.spec_from_file_location("release_native", SCRIPT)
assert spec and spec.loader
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

SETS, STIM = "20261220_120000-brc-sets-aaaaaaaa", "20261220_100000-brc-stim-bbbbbbbb"
OLDER = "20261220_090000-brc-stim-cccccccc"
LINES = {"wipe": ["dojo_brc_stim name=wipe obsidius_attackable=1 engaged=1 forced=1"],
         "restart": ["dojo_brc_stim name=restart obsidius_attackable=1 engaged=1 forced=0"]}
FAILS = "dojo_brc_stim name=restart obsidius_attackable=0 engaged=0 forced=0"
MERGE = dict(number=901, commit="d" * 40, title="Both sides", sides="both")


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


def date(path):
    """A run's file as old as its folder's name says: the judge asks whether the last run by name was written last."""
    at = datetime.strptime(path.parent.name[:15], "%Y%m%d_%H%M%S").timestamp()
    os.utime(path, (at, at))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def strand(runs, *reports, source=None):
    """Strand's runs as its runner leaves them, an hour apart; a text is written as it is."""
    for hour, report in enumerate(reports):
        folder = Path(runs) / f"20261220_{hour:02d}0000-sota-{hour:08x}"
        folder.mkdir(parents=True)
        if not isinstance(report, str):
            report = json.dumps(dict(dict(kind="dojo-sota-acceptance", format=1, ok=True, stopped=True, cases=[],
                                          source=source or STRAND_SOURCE), **report))
        (folder / "report.json").write_text(report, encoding="utf-8")


STRAND_SOURCE = dict(revisions=dict(source="a" * 40, core="1" * 40, playerbots="2" * 40, dungeonclear="3" * 40),
                     worldserver_sha256="b" * 64, layout_sha256="c" * 64, configs={})
PROBE = dict(size=7, matches=0, negative=False, ab_baseline=False, probe=True, switch_off=False, led=False)
SMALL = dict(size=7, matches=1, negative=True, ab_baseline=False, probe=False, switch_off=True, led=True)
FULL = dict(SMALL, size=15, matches=3, ab_baseline=True)


def case(name, plumbing=(), behavior=()):
    """A match of Strand's test as its runner reports it."""
    return dict(name=name, ok=not plumbing and not behavior, plumbing_problems=list(plumbing),
                behavior_problems=list(behavior))


class ReportCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-native-release-")
        cls.addClassCleanup(temporary.cleanup)
        cls.repo = repo = Path(temporary.name) / "repo"
        shutil.copytree(ROOT / "dojo" / "leeroy_dojo", repo / "dojo" / "leeroy_dojo",
                        ignore=shutil.ignore_patterns("__pycache__"))
        init(repo)
        for module in ("mod-playerbots", "mod-dungeon-clear"):
            (repo / "patches" / module).mkdir(parents=True)
            (repo / "patches" / module / "0001-A.patch").write_text(module, encoding="utf-8")
        cls.before, cls.build, cls.judge, cls.later = map(cls.commit, ("before", "build", "judge", "later"))
        git(repo, "update-ref", "refs/remotes/origin/main", cls.judge)

    @classmethod
    def commit(cls, name):
        (cls.repo / "note").write_text(name, encoding="utf-8")
        git(cls.repo, "add", ".")
        git(cls.repo, "commit", "-qm", name)
        return git(cls.repo, "rev-parse", "HEAD")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-native-runs-")
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.runs = self.data / "runs"
        self.source = dict(revisions=dict(source=self.build, core="1" * 40, playerbots="2" * 40, dungeonclear="3" * 40),
                           worldserver_sha256="4" * 64, layout_sha256="5" * 64, configs={}, judge=self.judge,
                           rows_sha256="6" * 64)
        self.report = dict(kind="dojo-brc-sets", format=1, ok=True, source=self.source, sql={"a.sql": "7" * 64},
                           left={}, paused=None, void_error=None, voids=[], judged_by=self.judge, merges=[],
                           rows_unknown=[], rows={"creature": "1"}, stimuli_report=STIM,
                           gates=[dict(name="G1", verdict="pass", detail="1 boots"),
                                  dict(name="G4", verdict="report", detail="")])
        self.approvals = []
        self.stim(STIM)
        self.strand = self.data / "strand"
        strand(self.strand, PROBE, SMALL, FULL, FULL, source=dict(STRAND_SOURCE, revisions=dict(
            STRAND_SOURCE["revisions"], source=self.build)))

    def stim(self, folder, lines=LINES, **more):
        (self.runs / folder).mkdir(parents=True)
        cases = [dict(name=name, observation=dict(lines=said)) for name, said in lines.items()]
        said = dict(dict(kind="dojo-brc-stim", format=1, ok=True, source=self.source, stimuli=cases), **more)
        (self.runs / folder / "report.json").write_text(json.dumps(said), encoding="utf-8")
        date(self.runs / folder / "report.json")

    def hold(self, folder, *plans, text=None):
        (self.runs / folder).mkdir(parents=True, exist_ok=True)
        said = dict(rule="r", unreadable=[], void=[dict(hold=1.0, instance="x", reason="game", at="12:00:05", tries=[
            dict(plan=plan, set="A", seed=17, state="open") for plan in plans])])
        (self.runs / folder / "guard-void.json").write_text(text or json.dumps(said), encoding="utf-8")
        date(self.runs / folder / "guard-void.json")

    def check(self, digest=None, build=None):
        """The approval lines that were used; Refused with every reason otherwise."""
        (self.runs / SETS).mkdir(parents=True, exist_ok=True)
        path = self.runs / SETS / "report.json"
        path.write_text(json.dumps(self.report), encoding="utf-8")
        signed = self.data / "approvals.txt"
        signed.write_text("\n".join(self.approvals) + "\n", encoding="utf-8")
        return list(release.check_report(self.repo, self.runs / SETS, digest or sha(path), self.strand, signed,
                                         build or self.build))

    def refused(self, words, **kw):
        with self.assertRaises(release.Refused) as caught:
            self.check(**kw)
        self.assertRegex("\n".join(caught.exception.reasons), words)
        return caught.exception.reasons


class ReportTest(ReportCase):
    def test_a_whole_set_report_of_the_build_goes_on(self):
        self.assertEqual(self.check(), [])

    def test_strand_s_own_test_has_to_have_passed_too(self):
        shutil.rmtree(max(self.strand.iterdir()))
        self.refused("strand: 1 full run")

    def test_strand_ran_with_the_patches_of_the_judged_build(self):
        shutil.rmtree(self.strand)
        strand(self.strand, PROBE, SMALL, FULL, FULL)  # on a commit that nobody knows
        self.refused("strand: " + "a" * 8)

    def test_strand_ran_with_the_core_of_the_judged_build(self):
        self.source["revisions"]["core"] = "9" * 40
        for path in self.runs.glob("*/report.json"):
            path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), source=self.source)),
                            encoding="utf-8")
            date(path)
        self.refused("strand: its core 11111111 is not the judged build's, 99999999")

    def test_the_report_has_to_be_the_one_the_pm_read(self):
        self.refused("sha256", digest="0" * 64)

    def test_a_result_that_is_no_whole_pass_refuses(self):
        for name, value in (("kind", "dojo-brc-stim"), ("kind", "dojo-tott-sets"), ("ok", False), ("ok", "true"),
                            ("paused", "the owner is online"), ("void_error", "unreadable"), ("left", {"A": 1}),
                            ("partial", {"A": 10}), ("gates", []), ("error", "x"), ("shutdown_error", "x"),
                            ("gates", [dict(name="G2", verdict="fail", detail="")]),
                            ("gates", [dict(name="G2", verdict="no data", detail="")])):
            with self.subTest(name=name, value=value):
                self.setUp()
                self.report[name] = value
                self.refused(rf"\b{name}\b")

    def test_a_field_that_is_missing_refuses_as_one_that_is_wrong(self):
        """A report from before a field says nothing about it (four, 2026-12-30). `world_ended` is there only if one
        did."""
        for name in ("ok", "left", "paused", "void_error", "voids", "judged_by", "merges", "rows_unknown",
                     "stimuli_report", "gates", "source"):
            with self.subTest(name=name):
                self.setUp()
                del self.report[name]
                self.refused(rf"\b{name}\b")

    def test_a_damaged_report_refuses_and_stops_nothing(self):
        damaged = [dict(merges=[{}]), dict(merges=["x"]), dict(merges=[dict(MERGE, commit=None)]), dict(gates=["x"]),
                   dict(voids=["x"]), dict(rows_unknown=[{}]), dict(rows_unknown="x"), dict(source="x"),
                   dict(source=dict(self.source, revisions="x")), dict(world_ended="x"), dict(world_ended=["x"]),
                   dict(stimuli_report=["x"]), dict(kind=None)]
        for more in damaged:
            with self.subTest(**more):
                self.setUp()
                self.report.update(more)
                self.approvals = ["merges none None it only adds a line nobody judges"]
                self.stops_nothing()
        for text in ("{", "[]", "null", ""):
            with self.subTest(text=text):
                self.setUp()
                self.stops_nothing(text)

    def stops_nothing(self, text=None):
        """Refused by the command, with a reason in words."""
        try:
            self.check()
        except Exception:  # noqa: BLE001, S110 - only its files are wanted here
            pass
        report = self.runs / SETS / "report.json"
        if text is not None:
            report.write_text(text, encoding="utf-8")
        argv = ["report", "--repo", str(self.repo), "--run", str(report.parent), "--sha", sha(report), "--strand",
                str(self.strand), "--build", self.build, "--approvals", str(self.data / "approvals.txt")]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                self.assertEqual(release.main(argv), 1)
            except Exception as error:  # noqa: BLE001 - a stack trace is no reason
                self.fail(f"the command stopped: {error!r}")
        self.assertRegex(out.getvalue(), "^REFUSED: ")

    def test_every_reason_is_named_at_once(self):
        self.report.update(ok=False, paused="x")
        self.assertGreaterEqual(len(self.refused("ok")), 2)

    # The build and the commit that judged it

    def test_another_build_or_one_with_uncommitted_changes_refuses(self):
        self.refused("build", build=self.before)
        for name in self.source["revisions"]:
            with self.subTest(name=name):
                self.setUp()
                self.source["revisions"][name] += "-dirty"
                self.refused(name)

    def test_the_judge_is_one_commit_of_main_at_or_after_the_build(self):
        for judge, judged_by in ((self.judge, self.build), (self.later, self.later), (self.before, self.before),
                                 (self.judge + "-dirty",) * 2, ("e" * 40,) * 2, (None, None)):
            with self.subTest(judge=judge, judged_by=judged_by):
                self.setUp()
                self.source["judge"], self.report["judged_by"] = judge, judged_by
                self.refused("judge")
        self.setUp()
        self.source["judge"] = self.report["judged_by"] = self.build  # the build judged itself
        self.refused("stimuli_report")  # its stimuli ran under another commit's judge, so they are none of its own
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM)
        self.assertEqual(self.check(), [])

    # What the machine's guard held, and worlds that ended

    def test_a_hold_that_the_report_lists_goes_on_and_any_other_refuses(self):
        self.hold(SETS, "tp-1")
        self.refused("tp-1")
        self.report["voids"] = [dict(plan="tp-1", set="A", seed=17, void="game")]
        self.assertEqual(self.check(), [])

    def test_a_guard_s_file_nobody_can_read_refuses(self):
        for folder in (SETS, STIM):
            with self.subTest(folder=folder):
                self.setUp()
                self.hold(folder, text="{")
                self.refused("guard-void.json")

    def test_the_stimulus_run_that_decided_may_hold_no_held_attempt_at_all(self):
        self.hold(STIM, STIM)
        self.report["voids"] = [dict(plan=STIM, set=None, seed=None, void="game")]
        self.refused(f"the guard held {STIM}")

    def test_every_end_of_a_world_needs_its_reason(self):
        end = dict(session="s1", when="under A seed 17", log="x")
        for more in ({}, dict(hung=True), dict(reason=""), dict(reason="  ")):
            with self.subTest(more=more):
                self.setUp()
                self.report["world_ended"] = [dict(end, reason="read the dump"), dict(end, **more)]
                self.refused("world_ended")
        self.setUp()
        self.report["world_ended"] = [dict(end, reason="read the dump", hung=True)]
        self.assertEqual(self.check(), [])

    # The stimuli

    def test_the_report_s_stimuli_are_the_build_s_last_run(self):
        self.stim(OLDER)
        self.report["stimuli_report"] = OLDER
        self.refused("stimuli_report")
        self.setUp()
        self.report["stimuli_report"] = "no dojo-brc-stim report of this build that did not abort"
        self.refused("stimuli_report")

    def test_the_last_stimulus_run_has_to_have_passed(self):
        for more in (dict(ok=False), dict(error="the world did not come up")):
            with self.subTest(**more):
                self.setUp()
                shutil.rmtree(self.runs / STIM)
                self.stim(STIM, **more)
                self.refused(STIM)

    def test_a_failing_line_in_any_run_of_the_build_refuses(self):
        self.stim(OLDER, dict(LINES, restart=[FAILS]))
        self.assertRegex("\n".join(self.refused("G8")), OLDER)
        self.setUp()
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        self.stim(OLDER, dict(LINES, restart=[FAILS]), source=other)
        self.assertEqual(self.check(), [])  # another build's

    def test_a_run_whose_lines_nobody_could_read_needs_a_person_s_clearing(self):
        lost = [dict(name="wipe", void="its marks are missing", observation=dict(lines=LINES["wipe"]))]
        self.stim(OLDER, stimuli=lost)
        self.refused(OLDER)
        (self.runs / OLDER / "cleared.json").write_text(json.dumps(
            dict(run=OLDER, reason="the log's own count", by="PM")), encoding="utf-8")
        self.assertEqual(self.check(), [])

    def test_the_judge_s_own_code_is_asked_and_not_this_checkout_s(self):
        """A judge whose reader refuses everything refuses here too."""
        sets = self.repo / "dojo" / "leeroy_dojo" / "realm" / "sets.py"
        kept = sets.read_text(encoding="utf-8")
        try:
            sets.write_text(kept + "\n\ndef voids(run_dir):\n    raise VoidsUnread('this judge reads nothing')\n",
                            encoding="utf-8")
            stricter = self.commit("stricter")
            git(self.repo, "update-ref", "refs/remotes/origin/main", stricter)
            self.source["judge"] = self.report["judged_by"] = stricter
            shutil.rmtree(self.runs / STIM)
            self.stim(STIM)
            self.refused("this judge reads nothing")
        finally:
            git(self.repo, "update-ref", "refs/remotes/origin/main", self.judge)
            sets.write_text(kept, encoding="utf-8")


class ApprovalTest(ReportCase):
    """The PM's signed lines: one for each merge and each run on unknown rows, and none for anything else."""

    def setUp(self):
        super().setUp()
        self.evidence = self.data / "checksum.txt"
        self.evidence.write_text("the rows' checksum\n", encoding="utf-8")
        self.merge = f"merges 901 {'d' * 40} it only adds a line nobody judges"
        self.rows = f"rows_unknown {OLDER} {self.evidence} {sha(self.evidence)}"

    def test_a_merge_needs_its_line_and_an_unknown_list_refuses(self):
        self.report["merges"] = None
        self.refused("merges")
        self.report["merges"] = [MERGE]
        self.refused("901")
        self.approvals = [self.merge]
        self.assertEqual(self.check(), [self.merge])

    def test_a_merge_without_a_number_is_named_by_its_commit(self):
        self.report["merges"] = [dict(MERGE, number=None)]
        self.approvals = [self.merge]
        self.refused("d" * 8)
        self.approvals = [self.merge.replace(" 901 ", " none ")]
        self.assertEqual(self.check(), self.approvals)

    def test_a_run_on_unknown_rows_needs_its_line_and_its_evidence(self):
        self.stim(OLDER)
        self.report["rows_unknown"] = [OLDER]
        self.refused(OLDER)
        self.approvals = [self.rows]
        self.assertEqual(self.check(), [self.rows])
        self.evidence.write_text("something else\n", encoding="utf-8")
        self.refused("checksum.txt")
        self.evidence.unlink()
        self.refused("checksum.txt")

    def test_a_line_that_fits_nothing_in_the_report_refuses(self):
        """So a file written for another report is caught."""
        for line in (self.merge, self.rows, "approve everything in this report please", "finding x"):
            with self.subTest(line=line):
                self.approvals = [line]
                self.refused("approvals")

    def test_a_reason_has_at_least_four_words(self):
        self.report["merges"] = [MERGE]
        self.approvals = [f"merges 901 {'d' * 40} it is fine"]
        self.refused("four words")

    def test_the_same_line_twice_or_another_commit_under_the_number_refuses(self):
        self.report["merges"] = [MERGE]
        for lines in ([self.merge] * 2, [self.merge.replace("d" * 40, "c" * 40)]):
            with self.subTest(lines=len(lines)):
                self.approvals = lines
                self.refused("approvals")

    def test_empty_lines_and_comments_are_no_approvals(self):
        self.approvals = ["", "# for the release of Blackrock"]
        self.assertEqual(self.check(), [])

    def test_a_finding_is_signed_by_an_id_of_the_script_s_own_list(self):
        """What no report holds. Each id says what it allows; a typo is no approval (PM, 2026-12-30)."""
        self.approvals = ["finding bots-inside the restart test passed all four cases"]
        self.assertEqual(self.check(), self.approvals)
        for name in ("bots-insde", "Bots-inside", "clash-69-1"):
            with self.subTest(name=name):
                self.approvals = [f"finding {name} the restart test passed all four cases"]
                self.refused("approvals.*" + name)


class StrandTest(unittest.TestCase):
    """Strand of the Ancients goes live on its own registered test (sota-dojo-gate.md, D2): the probe, the 7v7 and the
    last two full runs of one build, each passed. What ended on an error is read by a person (PM, 2026-12-30)."""
    WHOLE = (PROBE, SMALL, FULL, FULL)
    BROKE = dict(FULL, ok=False, error="RA closed the connection")
    OTHER = dict(revisions=dict(STRAND_SOURCE["revisions"], source="c" * 40), worldserver_sha256="b" * 64)
    SETTINGS = dict(STRAND_SOURCE, configs={"modules/playerbots.conf": "e" * 64})  # the same commits, another conf

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-native-strand-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.runs, self.logs, self.approvals = self.root / "runs", self.root / "logs", self.root / "approvals.txt"
        self.logs.mkdir()

    def strand(self, *reports, signed=()):
        """Every reason against these runs, with these lines signed."""
        shutil.rmtree(self.runs, ignore_errors=True)
        strand(self.runs, *reports)
        self.approvals.write_text("\n".join(signed), encoding="utf-8")
        try:
            bad, needs, _ = release.check_strand(self.runs, STRAND_SOURCE["revisions"])
        except Exception as error:  # noqa: BLE001 - a report that stops the check has no reason for the reader
            self.fail(f"the check stopped: {error!r}")
        return bad + release._signed(needs, self.approvals)[1]

    def world(self, at, end="Halting process..."):
        """The output of a world that started at this time, as the dojo's realm names it."""
        path = self.logs / f"worldserver-20261220_{at}.out"
        path.write_text(f"World initialized\n{end}\nAll connections closed.\n", encoding="utf-8")
        return path

    def sign(self, hour, proof):
        return f"strand 20261220_{hour:02d}0000-sota-{hour:08x} {proof} {sha(proof)}"

    def test_the_four_registered_runs_of_one_build_go_on(self):
        self.assertEqual(self.strand(*self.WHOLE), [])

    def test_each_of_them_is_needed(self):
        self.assertTrue(self.strand())
        for left_out in range(4):
            with self.subTest(left_out=left_out):
                self.assertTrue(self.strand(*self.WHOLE[:left_out], *self.WHOLE[left_out + 1:]))
        self.assertTrue(self.strand(PROBE, SMALL, FULL, dict(FULL, matches=1)))

    def test_a_failed_full_run_starts_the_pair_again(self):
        lost = dict(FULL, ok=False)
        for full, goes_on in (((FULL, lost), False), ((FULL, lost, FULL), False),
                              ((FULL, FULL, lost), False), ((lost, FULL, FULL), True)):
            with self.subTest(full=[run.get("ok", True) for run in full]):
                self.assertEqual(self.strand(PROBE, SMALL, *full) == [], goes_on)

    def test_the_build_s_last_probe_and_last_7v7_decide(self):
        """A pass followed by a fail is a fail (PM, 2026-12-30)."""
        for run in (PROBE, SMALL):
            lost = dict(run, ok=False)
            with self.subTest(probe=run["probe"]):
                self.assertRegex(" ".join(self.strand(*self.WHOLE, lost)), "20261220_040000-sota-\\w+ did not pass")
                self.assertTrue(self.strand(*(lost if r is run else r for r in self.WHOLE)))
                self.assertEqual(self.strand(*self.WHOLE, lost, run), [])
                self.assertEqual(self.strand(lost, *self.WHOLE), [])
                self.assertEqual(self.strand(*self.WHOLE, dict(lost, source=self.OTHER)), [])  # another build's

    def test_a_shorter_run_later_takes_the_pass_away_and_never_gives_it(self):
        for run in (dict(SMALL, led=False), dict(SMALL, probe=True, negative=False), dict(FULL, matches=1),
                    dict(FULL, ab_baseline=False)):
            with self.subTest(run=run):
                self.assertEqual(self.strand(*self.WHOLE, run), [])
                self.assertTrue(self.strand(*self.WHOLE, dict(run, ok=False)))
        self.assertTrue(self.strand(PROBE, dict(SMALL, led=False), FULL, FULL))

    def test_a_run_of_the_build_that_ended_on_an_error_needs_a_signed_line(self):
        """A setup or plumbing fault is not a run (the same plan), but only a person can say that it was one."""
        proof = self.world("033000")
        for more in (dict(error="RA closed the connection"), dict(error=""), dict(shutdown_error="still running"),
                     dict(stopped=False)):
            broke = dict(FULL, ok=False, **more)
            with self.subTest(**more):
                runs = (PROBE, SMALL, FULL, broke, FULL)
                self.assertRegex(" ".join(self.strand(*runs)), "strand: no signed line for 20261220_030000-sota-0")
                self.assertEqual(self.strand(*runs, signed=[self.sign(3, proof)]), [])
                self.assertTrue(self.strand(PROBE, SMALL, FULL, broke, signed=[self.sign(3, proof)]))  # it is none
                self.assertTrue(self.strand(*runs, dict(broke), signed=[self.sign(3, proof)]))  # each its own
                self.assertTrue(self.strand(*self.WHOLE, dict(broke, source=self.SETTINGS)))
                self.assertEqual(self.strand(*self.WHOLE, dict(broke, source=self.OTHER)), [])

    def test_a_signed_line_names_a_run_that_ended_on_an_error_and_its_proof(self):
        proof = self.world("033000")
        runs = (PROBE, SMALL, FULL, self.BROKE, FULL)
        good = self.sign(3, proof)
        for line in (self.sign(2, proof), good + " more", good.rsplit(" ", 1)[0], good[:-1] + "0", good + "0",
                     good.replace("strand ", "rows_unknown ")):
            with self.subTest(line=line):
                self.assertRegex(" ".join(self.strand(*runs, signed=[line])), "approvals")
        self.assertRegex(" ".join(self.strand(*runs, signed=[good, good])), "approvals: twice")
        self.assertRegex(" ".join(self.strand(*self.WHOLE, signed=[good])), "approvals")

    def test_a_crash_is_never_plumbing(self):
        """The report doesn't say whether the world crashed. Its output does: the core's last word comes only at an
        orderly end. So the proof is the output of the last world that the run started."""
        runs = (PROBE, SMALL, FULL, self.BROKE, FULL)
        for at, end, goes_on in (("033000", "Halting process...", True), ("033000", "a crash's last line", False),
                                 ("033000", "said: Halting process...", False), ("025959", "Halting process...", False),
                                 ("040000", "Halting process...", False)):
            with self.subTest(at=at, end=end):
                proof = self.world(at, end)
                self.assertEqual(self.strand(*runs, signed=[self.sign(3, proof)]) == [], goes_on)
                proof.unlink()
        first, _ = self.world("031000"), self.world("033000", "a crash's last line")
        self.assertTrue(self.strand(*runs, signed=[self.sign(3, first)]))  # an earlier world's
        note = self.root / "note.txt"
        note.write_text("Halting process...\n", encoding="utf-8")
        self.assertTrue(self.strand(*runs, signed=[self.sign(3, note)]))
        last = self.world("063000")
        self.assertTrue(self.strand(*runs, self.BROKE, signed=[self.sign(3, last), self.sign(5, last)]))
        self.assertEqual(self.strand(*self.WHOLE, self.BROKE, signed=[self.sign(4, last)]), [])

    def test_a_boot_that_was_refused_had_no_world_to_crash(self):
        """The owner came online, say. Any proof will do then, but a line it needs."""
        note = self.root / "note.txt"
        note.write_text("the runner's own output\n", encoding="utf-8")
        for error, goes_on in (("the live realm stops SotA acceptance before a boot: online", True),
                               ("fg_game: busy at the 14400 s cap", True), ("preflight did not pass: ports", True),
                               ("worldserver exited during start; see x", False), ("a fg_game: busy", False)):
            broke = dict(FULL, ok=False, error=error)
            with self.subTest(error=error):
                self.assertTrue(self.strand(*self.WHOLE, broke))
                self.assertEqual(self.strand(*self.WHOLE, broke, signed=[self.sign(4, note)]) == [], goes_on)
                self.assertTrue(self.strand(*self.WHOLE, dict(broke, stopped=False), signed=[self.sign(4, note)]))
                self.assertTrue(self.strand(*self.WHOLE, dict(broke, shutdown_error="x"), signed=[self.sign(4, note)]))

    def test_the_words_of_a_refused_boot_are_the_runner_s(self):
        realm = ROOT / "dojo" / "leeroy_dojo" / "realm"
        text = "".join((realm / name).read_text(encoding="utf-8") for name in ("sota.py", "world.py", "fggame.py"))
        words = getattr(release, "NO_BOOT", ())
        self.assertEqual(len(words), 3)
        for said in words:
            self.assertRegex(text, rf'f?"{said}')

    def test_a_run_that_broke_off_after_the_bots_failed_is_a_failed_run(self):
        """A signed line calls the error plumbing, not the match that was lost before it."""
        proof = self.world("033000")
        lost = dict(self.BROKE, cases=[case("sa-normal-1", behavior=["no demolisher destroyed"])])
        self.assertTrue(self.strand(PROBE, SMALL, FULL, lost, FULL, signed=[self.sign(3, proof)]))
        self.assertEqual(self.strand(PROBE, SMALL, FULL, lost, FULL, FULL, signed=[self.sign(3, proof)]), [])
        self.assertTrue(self.strand(PROBE, SMALL, FULL, lost, FULL, FULL))

    def test_a_report_that_passed_with_a_lost_match_is_no_pass(self):
        lost = dict(FULL, cases=[case("sa-normal-2", behavior=["no winner"])])
        self.assertTrue(self.strand(PROBE, SMALL, FULL, lost))

    def test_a_run_with_a_match_nobody_can_judge_needs_a_signed_line_too(self):
        """The registered counting: a plumbing fault is not a run. But only a person says so (PM, 2026-12-31)."""
        unusable = [case("sa-normal-1"), case("sa-normal-2", plumbing=["invalid rounds"])]
        proof = self.world("043000")
        for run in self.WHOLE[:3]:
            for ok in (False, True):
                with self.subTest(run=run, ok=ok):
                    runs = (*self.WHOLE, dict(run, ok=ok, cases=unusable))
                    self.assertRegex(" ".join(self.strand(*runs)),
                                     "strand: no signed line for 20261220_040000-sota-0+4 .*sa-normal-2")
                    self.assertEqual(self.strand(*runs, signed=[self.sign(4, proof)]), [])
        runs = (*self.WHOLE, dict(FULL, ok=False, cases=unusable))
        self.assertTrue(self.strand(*runs[:3], runs[4], signed=[self.sign(3, self.world("033000"))]))  # it is none
        self.assertEqual(self.strand(*self.WHOLE, dict(runs[4], source=self.OTHER)), [])
        self.assertTrue(self.strand(*runs, signed=[self.sign(4, self.world("044000", "a crash's last line"))]))

    def test_a_lost_match_beside_one_nobody_can_judge_is_still_lost(self):
        proof = self.world("033000")
        runs = (PROBE, SMALL, FULL, dict(FULL, ok=False, cases=[
            case("sa-normal-1", behavior=["no winner"]), case("sa-normal-2", plumbing=["invalid rounds"])]), FULL)
        self.assertEqual(self.strand(*runs, signed=[self.sign(3, proof)]),
                         ["strand: 20261220_030000-sota-00000003 did not pass"])
        self.assertEqual(self.strand(*runs, FULL, signed=[self.sign(3, proof)]), [])

    def test_another_core_than_the_judged_build_s_refuses(self):
        """T4 of Strand's gate."""
        core = dict(STRAND_SOURCE, revisions=dict(STRAND_SOURCE["revisions"], core="9" * 40))
        reasons = self.strand(*(dict(run, source=core) for run in self.WHOLE))
        self.assertEqual(len(reasons), 1)
        self.assertRegex(reasons[0], "strand: its core 99999999 is not the judged build's, 11111111")

    def test_an_unreadable_run_that_shows_another_build_can_be_signed(self):
        """By a record in its own folder (PM, 2026-12-31). A folder that doesn't show its build is this build's."""
        name = "20261220_040000-sota-00000004"
        this, other = STRAND_SOURCE["revisions"], self.OTHER["revisions"]

        def reasons(text, records, proof, runs=self.WHOLE):
            """With these records in the folder of a run whose report says this, and this one named as the proof."""
            shutil.rmtree(self.runs, ignore_errors=True)
            strand(self.runs, *runs, text)
            for file, said in records.items():
                (self.runs / name / file).write_text(said, encoding="utf-8")
            path = self.root / proof[3:] if proof.startswith("../") else self.runs / name / proof
            self.approvals.write_text(f"strand {name} {path} {sha(path)}", encoding="utf-8")
            bad, needs, _ = release.check_strand(self.runs, this)
            return bad + release._signed(needs, self.approvals)[1]

        def record(**revisions):
            return json.dumps(dict(source=dict(revisions=revisions)))
        self.assertEqual(reasons("{", {"source.json": record(**other)}, "source.json"), [])
        self.assertEqual(reasons(record(**other), {}, "report.json"), [])  # the damaged report itself
        for said in (record(**this), record(source="c" * 40), record(**dict(other, core=None)), record(**dict(
                other, source="c" * 40 + "-dirty")), json.dumps(other), "{", "[]", record()):
            with self.subTest(said=said):
                self.assertTrue(reasons("{", {"source.json": said}, "source.json"))
        self.assertTrue(reasons("{", {"source.json": record(**other), "case.json": record(**this)}, "source.json"))
        (self.root / "source.json").write_text(record(**other), encoding="utf-8")
        self.assertTrue(reasons("{", {}, "../source.json"))  # from outside the folder
        # The judged dungeon's build is no other one either, whatever build Strand's last full run had.
        self.assertTrue(reasons("{", {"source.json": record(**this)}, "source.json",
                                [dict(run, source=self.OTHER) for run in self.WHOLE]))

    def test_another_build_s_run_is_no_pass(self):
        other = dict(FULL, source=self.OTHER)
        self.assertTrue(self.strand(PROBE, SMALL, FULL, other))
        # A new build's first full run after the old one's last is no pair.
        self.assertTrue(self.strand(other, PROBE, SMALL, FULL))
        self.assertTrue(self.strand(PROBE, SMALL, FULL, other, FULL))
        self.assertEqual(self.strand(other, *self.WHOLE), [])

    def test_a_pass_under_other_settings_is_none_of_the_build_s(self):
        for n, run in enumerate(self.WHOLE):
            with self.subTest(n=n):
                runs = [dict(r, source=self.SETTINGS) if i == n else r for i, r in enumerate(self.WHOLE)]
                self.assertTrue(self.strand(*runs))

    def test_a_run_nobody_can_read_refuses_and_is_named(self):
        whole = dict(FULL, kind="dojo-sota-acceptance", ok=True, stopped=True, cases=[], source=STRAND_SOURCE)
        damaged = ["{", "[]", "null", "{}"]
        damaged += [json.dumps({k: v for k, v in whole.items() if k != gone}) for gone in whole]
        damaged += [json.dumps(dict(whole, **more)) for more in (
            dict(kind="dojo-brc-sets"), dict(source={}), dict(source=dict(revisions={})), dict(cases=None),
            dict(cases=[{}]), dict(cases=["x"]), dict(cases=[dict(case("x"), plumbing_problems=None)]),
            dict(cases=[dict(name="x", ok=False, behavior_problems=["x"])]), dict(size="15"), dict(matches=None),
            dict(matches=True),
            dict(source=dict(revisions=dict(source="a" * 40 + "-dirty"))), dict(source=dict(revisions="a" * 40)))]
        damaged += [json.dumps(dict(whole, **{flag: 1})) for flag in (
            "ok", "stopped", "negative", "ab_baseline", "probe", "switch_off", "led")]
        for text in damaged:
            with self.subTest(text=text[:200]):
                self.assertRegex(" ".join(self.strand(*self.WHOLE, text)),
                                 "no signed line for 20261220_040000-sota-0+4 .it can't be read")
        both = " ".join(self.strand("{", *self.WHOLE, "{"))
        self.assertRegex(both, "20261220_000000.*20261220_050000")
        (self.runs / "20261220_050000-sota-00000005" / "report.json").unlink()
        self.approvals.write_text("", encoding="utf-8")
        needs = release.check_strand(self.runs, STRAND_SOURCE["revisions"])[1]
        self.assertRegex(" ".join(release._signed(needs, self.approvals)[1]),
                         "20261220_050000-sota-0+5 .it can't be read: FileNotFoundError")


class SeriesTest(unittest.TestCase):
    """T3 of Strand's gate: its build had the patches of the judged one, by content, or a person signs each that
    differs (PM, 2026-12-30). The dojo's own series goes live with neither."""
    PLAYERBOTS, CLEAR = "mod-playerbots", "mod-dungeon-clear"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-native-series-")
        self.addCleanup(temporary.cleanup)
        self.repo, self.approvals = Path(temporary.name) / "repo", Path(temporary.name) / "approvals.txt"
        init(self.repo)
        self.build = self.commit({f"{self.PLAYERBOTS}/0001-A.patch": "a", f"{self.PLAYERBOTS}/0002-B.patch": "b",
                                  f"{self.PLAYERBOTS}/tests/check.py": "t", f"{self.CLEAR}/0001-C.patch": "c",
                                  f"{self.CLEAR}/0002-F.patch": "f",
                                  "dojo/mod-playerbots/0001-D.patch": "d"})

    def commit(self, patches, main=True):
        """A commit with these patches changed, None for one taken away; on main unless told otherwise."""
        for name, text in patches.items():
            path = self.repo / "patches" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink() if text is None else path.write_text(text, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "patches", "--allow-empty")
        if main:
            git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        return git(self.repo, "rev-parse", "HEAD")

    def blob(self, commit, name):
        return git(self.repo, "rev-parse", f"{commit}:patches/{name}")

    def reasons(self, strand, signed=(), build=None):
        self.approvals.write_text("\n".join(signed), encoding="utf-8")
        bad, needs = release.check_series(self.repo, strand, build or self.build)
        return bad + release._signed(needs, self.approvals)[1]

    def test_the_same_patches_go_on(self):
        self.assertEqual(self.reasons(self.build), [])
        later = self.commit({f"{self.PLAYERBOTS}/tests/check.py": "u", "dojo/mod-playerbots/0001-D.patch": "e",
                             "dojo/mod-playerbots/0002-E.patch": "e"})
        self.assertEqual(self.reasons(later), [])

    def test_a_patch_under_another_number_is_the_same_one(self):
        moved = self.commit({f"{self.PLAYERBOTS}/0002-B.patch": None, f"{self.PLAYERBOTS}/0007-B.patch": "b"})
        self.assertEqual(self.reasons(moved), [])

    def test_each_patch_that_only_one_of_them_had_needs_its_line(self):
        for module, name, text in ((self.PLAYERBOTS, "0003-E.patch", "e"), (self.CLEAR, "0003-G.patch", "g"),
                                   (self.CLEAR, "0002-F.patch", None)):
            with self.subTest(module=module, name=name):
                path = f"{module}/{name}"
                other = self.commit({path: text})
                line = f"{path} {self.blob(self.build if text is None else other, path)}"
                for strand, build in ((other, self.build), (self.build, other)):
                    self.assertRegex(" ".join(self.reasons(strand, build=build)), f"no signed line for {line}")
                    signed = f"strand_patch {line} it only touches Blackrock's bosses"
                    self.assertEqual(self.reasons(strand, [signed], build), [])
                self.commit({path: None if text else "f"})

    def test_a_patch_with_other_words_under_the_same_name_needs_both_lines(self):
        path = f"{self.PLAYERBOTS}/0002-B.patch"
        other = self.commit({path: "b, repaired"})
        lines = [f"strand_patch {path} {self.blob(commit, path)} it repairs a line for Blackrock"
                 for commit in (self.build, other)]
        self.assertEqual(len(self.reasons(other)), 2)
        self.assertEqual(len(self.reasons(other, lines[:1])), 1)
        self.assertEqual(self.reasons(other, lines), [])

    def test_a_line_for_a_patch_that_doesn_t_differ_or_without_a_reason_refuses(self):
        path = f"{self.PLAYERBOTS}/0003-E.patch"
        other = self.commit({path: "e"})
        line = f"strand_patch {path} {self.blob(other, path)}"
        same = f"{self.PLAYERBOTS}/0001-A.patch"
        for signed in (line, f"{line} it is fine", f"{line[:-1]}x it only touches Blackrock's bosses",
                       f"{line} it only touches Blackrock's bosses".replace("0003", "0004")):
            with self.subTest(signed=signed):
                self.assertRegex(" ".join(self.reasons(other, [signed])), "approvals")
        self.assertRegex(" ".join(self.reasons(self.build, [
            f"strand_patch {same} {self.blob(self.build, same)} it only touches Blackrock's bosses"])), "approvals")

    def test_the_same_patches_in_another_order_refuse_whatever_is_signed(self):
        turned = self.commit({f"{self.PLAYERBOTS}/0001-A.patch": "b", f"{self.PLAYERBOTS}/0002-B.patch": "a"})
        self.assertRegex(" ".join(self.reasons(turned)), "mod-playerbots.*order")

    def test_a_build_that_is_not_main_s_or_has_no_series_refuses(self):
        """D4: Strand's build is made from main."""
        aside = self.commit({}, main=False)
        self.assertRegex(" ".join(self.reasons(aside)), "not on origin/main")
        # Merged later, it is main's by ancestry, but no build of main was made from it.
        git(self.repo, "reset", "-q", "--soft", self.build)
        self.commit({"note": "x"})
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", aside)
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertRegex(" ".join(self.reasons(aside)), "not on origin/main's first-parent line")
        self.assertEqual(self.reasons(git(self.repo, "rev-parse", "HEAD")), [])
        self.assertTrue(self.reasons("e" * 40))
        for module in (self.PLAYERBOTS, self.CLEAR):
            with self.subTest(module=module):
                tree = [path.name for path in (self.repo / "patches" / module).glob("*.patch")]
                gone = self.commit({f"{module}/{name}": None for name in tree})
                self.assertRegex(" ".join(self.reasons(gone)), f"{module}.*no series")
                self.assertRegex(" ".join(self.reasons(gone, build=gone)), f"{module}.*no series")


class NumberTest(unittest.TestCase):
    """No patch goes in below one that is installed: the order of the series is the order the judged build had."""

    def series(self, *numbers):
        return [f"{n:04d}-A-patch.patch" for n in numbers]

    def check(self, series, missing, live=None):
        if live is None:
            live = [number for number in series if number not in missing]
        return release.check_numbers("mod-playerbots", self.series(*series), self.series(*missing), self.series(*live))

    def test_later_numbers_go_in_with_or_without_a_gap(self):
        self.assertEqual(self.check((90, 91, 92, 94, 118), (92, 94, 118)), [])
        self.assertEqual(self.check((1, 2, 3), (1, 2, 3)), [])  # nothing is installed
        self.assertEqual(self.check((1, 2, 3), ()), [])

    def test_a_late_lower_number_refuses_and_names_both_files(self):
        [why] = self.check((90, 91, 92, 106, 118), (106,))
        self.assertIn("0106-A-patch.patch", why)
        self.assertIn("0118-A-patch.patch", why)
        self.assertEqual(len(self.check((1, 2, 3), (1,))), 1)

    def test_a_patch_that_live_has_and_the_build_lacks_refuses(self):
        [why] = self.check((90, 92), (92,), live=(90, 91))
        self.assertIn("0091-A-patch.patch", why)

    def test_a_missing_patch_that_is_not_in_the_series_refuses(self):
        self.assertTrue(self.check((90, 91), (95,), live=(90, 91)))


class JournalTest(unittest.TestCase):
    """The same rule on a real plan: the journal of ac-release-patches.py, the build's series and the one that live had
    before the import."""
    MODULES = ("mod-playerbots", "mod-dungeon-clear", "mod-individual-progression")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-native-journal-")
        self.addCleanup(temporary.cleanup)
        self.repo, self.path = Path(temporary.name) / "repo", Path(temporary.name) / "modules.json"
        init(self.repo)
        self.live = self.commit(*(f"{module}/000{n}-x.patch" for module in self.MODULES for n in (1, 2)),
                                "mod-ollama-chat/0001-x.patch")
        self.build = self.commit("mod-playerbots/0004-x.patch", "mod-dungeon-clear/0003-x.patch")
        self.missing = {"mod-playerbots": ["0004-x.patch"], "mod-dungeon-clear": ["0003-x.patch"],
                        "mod-individual-progression": [], "mod-ollama-chat": []}

    def commit(self, *patches):
        for name in patches:
            path = self.repo / "patches" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "patches")
        return git(self.repo, "rev-parse", "HEAD")

    def run_it(self, text=None, build=None, live=None):
        """The exit code and what the command said."""
        said = dict(version=1, modules=[dict(name=name, patches=[dict(name=patch) for patch in patches])
                                        for name, patches in self.missing.items()])
        self.path.write_text(json.dumps(said) if text is None else text, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            try:
                code = release.main(["numbers", "--repo", str(self.repo), "--journal", str(self.path),
                                     "--build", build or self.build, "--live", live or self.live])
            except SystemExit:
                self.fail("the command has no such check")
            except Exception as error:  # noqa: BLE001 - a stack trace is no reason
                self.fail(f"the command stopped: {error!r}")
        return code, out.getvalue()

    def refused(self, words, *args, **kw):
        code, said = self.run_it(*args, **kw)
        self.assertEqual(code, 1, said)
        self.assertRegex(said, f"REFUSED: .*{words}")

    def test_later_numbers_go_in_and_are_named(self):
        code, said = self.run_it()
        self.assertEqual(code, 0, said)
        self.assertRegex(said, "mod-playerbots: 1 patch goes in: 0004-x.patch")
        self.assertRegex(said, "mod-individual-progression: nothing goes in")

    def test_a_number_below_an_installed_one_refuses(self):
        self.missing["mod-dungeon-clear"] = ["0001-x.patch", "0003-x.patch"]
        self.refused("0001-x.patch would go in below 0002-x.patch")

    def test_a_patch_that_only_live_has_refuses(self):
        live = self.commit("mod-dungeon-clear/0009-x.patch")
        self.refused("mod-dungeon-clear: live has 0009-x.patch", live=live)

    def test_a_module_that_the_import_doesn_t_bring_gets_nothing(self):
        self.missing["mod-ollama-chat"] = ["0002-x.patch"]
        self.refused("mod-ollama-chat: 0002-x.patch")

    def test_a_module_without_a_plan_or_a_series_refuses(self):
        for module in self.MODULES:
            with self.subTest(module=module):
                kept = self.missing.pop(module)
                self.refused(f"{module}: not in the journal")
                self.missing[module] = kept
        for side in ("build", "live"):
            with self.subTest(side=side):
                self.refused("no series in eeeeeeee", **{side: "e" * 40})

    def test_a_damaged_journal_refuses_in_words(self):
        whole = dict(version=1, modules=[dict(name=name, patches=[]) for name in self.missing])
        for text in ("{", "[]", "null", "{}", json.dumps(dict(whole, version=2)),
                     json.dumps(dict(whole, modules=["x"])),
                     json.dumps(dict(whole, modules=whole["modules"] + [dict(name="mod-playerbots", patches=[])])),
                     json.dumps(dict(whole, modules=[dict(name=name) for name in self.missing])),
                     json.dumps(dict(whole, modules=[dict(name=name, patches=[{}]) for name in self.missing]))):
            with self.subTest(text=text[:90]):
                self.refused("journal", text)


class CommandTest(ReportCase):
    def test_the_release_s_self_test_runs_this_file(self):
        """CI calls ac-release.sh alone."""
        text = (ROOT / "scripts" / "tests" / "ac-release.sh").read_text(encoding="utf-8")
        for path in (ROOT / "scripts" / "tests" / "test_ac_release.py", Path(__file__)):
            self.assertRegex(text, rf'(?m)^(?:exec )?"\$python" "\$scripts/tests/{path.name}"$')

    def argv(self):
        report = self.runs / SETS / "report.json"
        return ["report", "--repo", str(self.repo), "--run", str(report.parent), "--sha", sha(report),
                "--strand", str(self.strand), "--build", self.build,
                "--approvals", str(self.data / "approvals.txt")]

    def test_it_prints_each_reason_and_exits_1(self):
        self.report["ok"] = False
        with self.assertRaises(release.Refused):
            self.check()
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(release.main(self.argv()), 1)
        self.assertRegex(out.getvalue() + err.getvalue(), r"REFUSED.*\bok\b")

    def test_without_the_approvals_file_it_refuses(self):
        self.check()
        argv = self.argv()
        (self.data / "approvals.txt").unlink()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(release.main(argv), 1)
        self.assertRegex(out.getvalue(), "REFUSED: .*approvals.txt")

    def test_it_writes_nothing_into_the_run_s_folders(self):
        def held():
            return {path: (sha(path), path.stat().st_mtime_ns) for path in self.runs.rglob("*") if path.is_file()}
        self.check()
        before = held()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(release.main(self.argv()), 0)
        self.assertEqual(held(), before)

    def test_it_prints_every_line_it_used_and_the_file_s_hash(self):
        self.report["merges"] = [MERGE]
        self.approvals = [f"merges 901 {'d' * 40} it only adds a line nobody judges"]
        self.check()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(release.main(self.argv()), 0)
        self.assertIn(self.approvals[0], out.getvalue())
        self.assertIn(sha(self.data / "approvals.txt"), out.getvalue())


if __name__ == "__main__":
    unittest.main()
