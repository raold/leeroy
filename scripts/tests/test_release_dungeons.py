"""The simpler rule for the dungeons after Blackrock Caverns, which has its own tests (test_release_simple.py). A full
run that `realm full-run` played counts there as one of the three clears, but only if every boss of the dungeon fell by
the server's own lines and by dungeon-clear's record; the rows are the installers' own, and nobody takes for granted
which build live runs."""
from __future__ import annotations

import json
import re
import shutil
import unittest

import release_records as records
from release_records import FULL, PROBE, ROWS, SMALL, sha
import test_stonecore_judge as stonecore_runs  # the dojo's own whole runs of the Stonecore
import test_tjs_judge as tjs_runs  # of the Temple of the Jade Serpent
import test_tott_judge as tott_runs  # and of the Throne of the Tides
from instance_lines import pulls_of
from leeroy_dojo.realm import gates, ids, sets, stonecore, tjs, tott, tott_stim

REASON = "the owner takes the simpler rule"
SETTINGS = dict(restManaPct=65, restHealthPct=0, smartRest=False, pauseGraceS=60)
EXE = "build/bin/RelWithDebInfo/worldserver.exe"
STEPS = ("report", "rehearsal", "gate", "dumps", "old server", "edits", "import", "dry run", "stop", "configs", "rows",
         "release", "server", "edits home", "look")
OTHERS = "Blackrock|Corla|Obsidius|Rom'ogg|rounds|reading|clash|of 5 bosses"  # words of Blackrock's page alone


def _inserts(table, column, first, count):
    return "".join(f"INSERT INTO `{table}` (`{column}`) VALUES ({n});\n" for n in range(first, first + count))


class DungeonCase(records.JudgedCase):
    """The stimuli of a dungeon, three full runs of it for a person to read, and its restart test, on a build that live
    runs already."""
    key = made = rules = None
    files: dict[str, str] = {}  # the rows' files, with as many ids as the judge counts

    def setUp(self):
        if self.key is None:
            self.skipTest("the cases for every dungeon")
        self.lines, self.more = {}, []
        temporary = self.enterContext(records.tempfile.TemporaryDirectory(prefix="leeroy-dungeon-runs-"))
        self.data = records.Path(temporary)
        self.realm = records.Realm(self.data)
        self.runs = self.realm.runs
        built = dict(records.SOURCE, revisions=dict(records.SOURCE["revisions"], source=self.build))
        self.source = dict(built, judge=self.judge, rows_sha256=records.basis.digest(ROWS))
        self.table = sets.TABLES[self.key]
        self.sql, self.out = self.data / "data" / "sql", self.data / "sql-out"
        for folder in (self.sql, self.out):
            folder.mkdir()
            for name, text in self.files.items():
                (folder / name).write_text(text, encoding="utf-8")
        self.preflight = dict(ok=True, layout=str(self.realm.layout), failed=0, checks=[])
        self.ends, self.waits, self.errors, self.dungeon = {}, {}, records.ERRORS, self.key
        self.guard = "watched from 2026-12-20 07:00:00 to 2026-12-20 18:00:00: claude-brc\n"
        self.stim_folder = f"20261220_100000-{self.key}-stim-bbbbbbbb"
        self.stim(self.stim_folder)
        self.fulls = [f"20261220_{hour}0000-{self.key}-full-{hour}aaaaaa" for hour in (12, 13, 14)]
        for n, folder in enumerate(self.fulls):
            self.full(folder, self.run_of(), seed=101 + n)
        self.beside, self.approvals = {}, [f"simple live-rest {REASON}"]
        self.restart()
        self.live = self.released()
        self.named = {"--sql-out": str(self.out), "--live": str(self.live)}

    # what was played

    def run_of(self, **kw):
        return self.made.set_run(**kw)

    def clean(self):
        return self.made.clean()

    def played(self, session):
        return self.lines.get(session.parent.name, [])

    def in_instance(self, run, number):
        """What this run writes in the instance of this number, from its first line to its mech line."""
        of = [line if not line.startswith("dojo_") else re.sub("instance=[0-9]+", f"instance={number}", line)
              if "instance=" in line else f"{line} instance={number}" for line in run.lines]
        order = {self.table.tags[0]: 0, self.table.tags[1]: 2}
        return sorted(of, key=lambda line: order.get(line.split()[0], 1))

    def stim(self, folder, lines=None, **more):
        stimuli = self.clean() if lines is None else lines
        pulls = {name: dict(pulls=of, shows=[]) for name, of in pulls_of(self.key).items()} if self.PULLS else {}
        stimuli = {**stimuli, **{name: [] for name in pulls if name not in stimuli}}
        cases = [dict(name=name, token=name, observation=dict(lines=of)) for name, of in stimuli.items()]
        told = {name: [*of, *pulls.get(name, {}).get("pulls", ())] for name, of in stimuli.items()}
        gates = [dict(name=gate.name, verdict=gate.verdict, detail="") for gate in self.table.stim_gates(told)
                 if gate.name in self.STIM_GATES]
        return super().stim(folder, **dict(dict(kind=f"dojo-{self.key}-stim", stimuli=cases, instances=pulls,
                                                gates=gates), **more))

    def full(self, folder, run, seed=101, change=None, report=..., **more):
        """The folder of one `realm full-run`: its state, and the report that it leaves."""
        plan, record = f"tp-{folder[9:15]}", None if run.crashed else dict(run.record, instanceId=1)
        self.lines[folder] = [] if run.crashed else self.in_instance(run, 1)
        entry = dict(set="A", seed=seed, session="s1", plan=plan, run="r1", record=record, manual=run.manual,
                     crashed=run.crashed)
        state = dict(kind=f"dojo-{self.key}-full", format=1, source=self.source, rows=ROWS, settings=SETTINGS,
                     sessions=[], runs=[entry], faults=[], inflight=None, overlay="dungeon-gate",
                     sql=ids.fingerprints(self.sql / name for name in self.files))
        state.update(more)
        if change:
            change(state)
        said = dict(kind=state["kind"], format=1, ok=True, source=state["source"], preflight=self.preflight,
                    seed=seed, paused=None, void=None) if report is ... else report
        (self.runs / folder / "report.json").unlink(missing_ok=True)
        return self.play(folder, said, state, sessions=1)

    def plan(self, folder):
        return f"tp-{folder[9:15]}"

    def restart(self, folder=None):
        its = self.restarted(18)
        its.parent.rename(self.runs / (folder or f"20261220_180000-{self.key}-restart"))
        proof = self.runs / (folder or f"20261220_180000-{self.key}-restart") / "restart.txt"
        proof.write_text(proof.read_text(encoding="utf-8").replace("Corla", "the second boss"), encoding="utf-8")
        self.beside["restart"] = lambda: f"restart {proof.parent} {sha(proof)}"
        return proof

    def released(self, change=lambda said: None, noted=...):
        """The folder of the release that put this build onto live, and the server that live has now."""
        exe = self.repo / EXE
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"the server that was built from it")
        folder = self.data / "snapshots" / "release-brc"
        folder.mkdir(parents=True, exist_ok=True)
        said = dict(version=1, steps=dict.fromkeys(STEPS, "done"),
                    kept=dict(judged=dict(build=self.build, dungeon="brc"), since=1.0))
        change(said)
        (folder / "phases.json").write_text(json.dumps(said), encoding="utf-8")
        (folder / "worldserver.sha256").unlink(missing_ok=True)
        if noted is ...:
            self.assertTrue(hasattr(live := records.part("live"), "note"), "no release notes the server that it built")
            live.note(folder, exe, self.repo)  # as `go` of that release does
        elif noted is not None:
            (folder / "worldserver.sha256").write_text(noted, encoding="utf-8")
        return folder

    # what is asked

    def command(self, argv):
        return super().command([*argv, *(word for pair in self.named.items() for word in pair)])

    def answer(self, change=lambda: None):
        return self.ask(self.runs / self.stim_folder, change)

    def first(self, change):
        """The first full run once more, with this done to its record."""
        run = self.run_of()
        change(run.record)
        self.full(self.fulls[0], run)


class Cases:
    """Every dungeon's, each with its own rows, lines and bosses."""

    def test_the_yes_says_what_was_asked_and_nothing_of_blackrock(self):
        said = self.goes_on()
        level, seconds, stimuli = self.table.specs[0].level, 2400, sha(self.runs / self.stim_folder / "report.json")
        self.assertIn(f"{self.key}: build {self.build} by the SIMPLE rule, for the PM's reason: {REASON}\n", said)
        self.assertIn(f"NOT asked: whether sets would pass ({', '.join(self.NOT_ASKED)})\n", said)
        self.assertIn("NOT known: how often a group wins. 3 cleared and 0 lost says little about that\n", said)
        self.assertIn("NOT measured by anybody on this build: a person in the group; mod-leeroy's rules in a boss "
                      f"fight; a group at level {self.table.specs[1].level}\n", said)
        self.assertIn(f"stimuli {self.stim_folder} {stimuli} passed: {', '.join(self.STIM_GATES)}, by the judge "
                      f"{self.source['judge']}; they are the build's last ones\n", said)
        self.assertIn("full runs on this build and these rows: 3 cleared, 0 lost, 0 held, 0 broken off\n", said)
        for n, folder in enumerate(self.fulls):
            self.assertIn(f"  cleared {folder} A {101 + n} {self.plan(folder)}: 4 of 4 bosses dead in {seconds} s, 0 "
                          f"deaths, level {level}\n", said)
            self.assertIn(f"G1 pass, by the judge's own code, in the boots of {folder}: ", said)
        self.assertIn("restart test: R1 passed: five bots inside", said)
        self.assertIn("rest settings: live's own, by the PM's word; the full runs were played with 65 % mana", said)
        self.assertNotRegex(said.replace("release-brc", "").replace("claude-brc", ""), OTHERS)

    def test_what_the_release_takes_from_it_comes_from_the_full_runs(self):
        self.goes_on()
        named = dict(zip(self.argv[1::2], self.argv[2::2]))
        yes = records.command().check_report(*(named[f"--{name}"] for name in (
            "repo", "run", "sha", "strand", "approvals", "build", "dungeon")), sql_out=self.out, live=self.live)
        self.assertEqual(yes.sql, ids.fingerprints(self.sql / name for name in self.files))
        self.assertEqual((yes.core, yes.judge, yes.judged_rest), ("1" * 40, self.source["judge"], False))

    def test_it_takes_three(self):
        shutil.rmtree(self.runs / self.fulls[0])
        (self.realm.logs / "worldserver-20261220_120100.out").unlink()
        self.refused("full runs: 2 cleared on this build and these rows before the restart test, and it takes 3")

    def test_a_clear_whose_folder_was_copied_counts_once(self):
        """Each run has a number of its own."""
        copy = f"20261220_170000-{self.key}-full-17aaaaaa"
        shutil.copytree(self.runs / self.fulls[0], self.runs / copy)
        said = self.goes_on()
        self.assertIn("full runs on this build and these rows: 3 cleared, 0 lost", said)
        self.assertIn(f"  cleared, not counted {copy} A 101 {self.plan(self.fulls[0])}: a copy of the one in "
                      f"{self.fulls[0]}, 4 of 4 bosses dead in 2400 s", said)
        shutil.rmtree(self.runs / self.fulls[1])
        (self.realm.logs / "worldserver-20261220_130100.out").unlink()
        self.refused("full runs: 2 cleared on this build and these rows before the restart test, and it takes 3")

    def test_the_owner_s_rule_names_no_time_so_only_the_runner_s_own_limit_counts(self):
        """The judge's own, for its sets, is shorter: a clear above it is marked (PM, 2027-01-01)."""
        judges, runners = self.rules.CLEAR_LIMIT_S, sets.HARD_CAP_S
        mark = f"; over the judge's own limit of {judges} s, which is for sets"
        for seconds, marked in ((judges, False), (judges + 1, True), (runners, True)):
            with self.subTest(seconds=seconds):
                self.first(lambda record: record.update(durationS=seconds))
                said = self.goes_on()
                self.assertIn("full runs on this build and these rows: 3 cleared, 0 lost", said)
                self.assertRegex(said, f"(?m)^  cleared {self.fulls[0]} A 101 {self.plan(self.fulls[0])}: 4 of 4 "
                                       f"bosses dead in {seconds} s, 0 deaths, level [0-9]+{mark if marked else ''}$")
                self.assertEqual(said.count(mark), marked)
        self.first(lambda record: record.update(durationS=runners + 1))
        self.assertRegex(self.refused("full runs: 2 cleared"), f"lost_run: no signed line for {self.fulls[0]} .*"
                         f"4 of 4 bosses dead in {runners + 1} s.*; over the runner's own limit of {runners} s")

    def test_one_that_dungeon_clear_calls_no_success_is_no_clear_though_every_boss_is_dead(self):
        """first.sh counts the same way, and both have to say the same (PM, 2027-01-01)."""
        folder, line = f"20261220_150000-{self.key}-full-15aaaaaa", "the group died on the way out"
        for word, by in (("wipe", "wipe"), (None, "nothing"), ("", "nothing"), (..., "nothing")):
            with self.subTest(word=word):
                run = self.run_of()
                run.record["result"] = word
                if word is ...:
                    del run.record["result"]
                self.full(folder, run, seed=104)
                text = f"NO CLEAR, though every boss is dead: dungeon-clear calls it {by}; 4 of 4 bosses dead in 2400 s"
                self.refused(f"lost_run: no signed line for {folder} tp-150000 .*lost: {text}")
                self.approvals.append(f"lost_run {folder} tp-150000 {line}")
                said = self.goes_on()
                self.assertIn("full runs on this build and these rows: 3 cleared, 1 lost", said)
                self.assertIn(f"  lost {folder} A 104 tp-150000: {text}", said)
                self.approvals.pop()
        shutil.rmtree(self.runs / self.fulls[1])
        (self.realm.logs / "worldserver-20261220_130100.out").unlink()
        self.approvals.append(f"lost_run {folder} tp-150000 {line}")
        self.refused("full runs: 2 cleared")

    def test_one_whose_party_regrouped_is_no_clear_though_it_is_a_success(self):
        """A group that gave up its dead and began again at the entrance didn't get through (PM, 2027-01-01)."""
        folder, unknown = f"20261220_150000-{self.key}-full-15aaaaaa", "nobody can read whether its party regrouped"
        boss = next(of["entry"] for of in self.run_of().record["bossTimeline"] if of.get("entry"))
        for its, seconds, why in (  # of a record with a part that it can't read, the judge takes no number at all
                ({}, None, unknown), (dict(regroups=None), None, unknown), (dict(regroups={}), None, unknown),
                (dict(regroups=[dict(t=60, entry=boss)]), 2400, "the party regrouped at 60 s")):
            with self.subTest(its=its):
                run = self.run_of()
                run.record.update(schema=15, **its)
                self.full(folder, run, seed=104)
                self.refused(f"lost_run: no signed line for {folder} tp-150000 .*"
                             f"lost: 4 of 4 bosses dead in {seconds} s, [^;]*; {why}, so it is no clear[)]")
        self.approvals.append(f"lost_run {folder} tp-150000 its party regrouped")
        self.assertIn("full runs on this build and these rows: 3 cleared, 1 lost", self.goes_on())

    def test_the_first_record_that_tells_of_a_regroup_is_the_judges_own(self):
        self.assertEqual(records.part("simple").REGROUP_SCHEMA, gates.REGROUP_SCHEMA)

    def test_a_clear_without_every_boss_is_not_proven(self):
        """`success` is dungeon-clear's word alone, and its roster doesn't say that a boss of it is missing."""
        bosses = self.rules.BOSSES
        last, entry = bosses[-1], self.rules.ENTRIES[bosses[-1]]

        def without(record):
            record["bossTimeline"] = [row for row in record["bossTimeline"] if row["entry"] != entry]

        def doubled(record):
            record["bossTimeline"].append(dict(record["bossTimeline"][-1]))

        def unread(record):
            record["bossTimeline"] = None
        key = f"{self.fulls[0]} {self.plan(self.fulls[0])}"
        every = ", ".join(bosses)
        for change, by in ((without, ", ".join(bosses[:-1])), (doubled, f"{every}, {last}"), (unread, "nobody knows")):
            with self.subTest(change=change.__name__):
                self.first(change)
                said = self.refused("full runs: 2 cleared")
                self.assertRegex(said, f"lost_run: no signed line for {key} .*NOT PROVEN, though dungeon-clear calls "
                                       f"it a success: dead by the server's lines: {every}; by its record: {by}")

    def test_nor_is_one_whose_kill_the_server_s_lines_lack_or_tell_twice(self):
        bosses = self.rules.BOSSES
        for spoil, by in ((lambda of: [line for line in of if not self.done(line, bosses[1])],
                           ", ".join(boss for boss in bosses if boss != bosses[1])),
                          (lambda of: [line for line in of for _ in range(1 + self.done(line, bosses[1]))],
                           "nobody knows")):
            run = self.run_of()
            run.lines = spoil(run.lines)
            self.full(self.fulls[0], run)
            said = self.refused("full runs: 2 cleared")
            self.assertRegex(said, f"lost_run: no signed line for {self.fulls[0]} .*NOT PROVEN, though dungeon-clear "
                                   f"calls it a success: dead by the server's lines: {by}; by its record: "
                                   f"{', '.join(bosses)}")

    def done(self, line, boss):
        return line.startswith(f"{self.key}_encounter boss={boss} event=done")

    def test_a_signed_word_makes_no_clear_of_it(self):
        self.first(lambda record: record["bossTimeline"].pop())
        self.approvals.append(f"lost_run {self.fulls[0]} {self.plan(self.fulls[0])} the record has one boss less")
        said = self.refused("full runs: 2 cleared")
        self.assertNotIn("lost_run", said)

    def test_a_lost_one_needs_a_line_of_its_own(self):
        folder, boss = f"20261220_150000-{self.key}-full-15aaaaaa", self.rules.BOSSES[2]
        self.full(folder, self.run_of(**self.ended(boss), deaths=5), seed=104)
        text = f"2 of 4 bosses dead in 2400 s, 5 deaths, level {self.table.specs[0].level}"
        self.refused(f"lost_run: no signed line for {folder} tp-150000 .*lost: {text}")
        self.approvals.append(f"lost_run {folder} tp-150000 the group pulled two packs at once")
        said = self.goes_on()
        self.assertIn("3 cleared, 1 lost, 0 held, 0 broken off", said)
        self.assertIn(f"  lost {folder} A 104 tp-150000: {text}", said)

    def test_one_whose_own_report_says_that_it_is_no_result_doesn_t_count(self):
        """It wore or rested otherwise than asked, or Ctrl+C ended it: its record may still say that it cleared."""
        folder = self.fulls[2]
        report = self.runs / folder / "report.json"
        good = json.loads(report.read_text(encoding="utf-8"))
        for bad, why in ((dict(good, ok=False, error="its group wore item level 200"), "its group wore item level 200"),
                         (dict(good, ok=False, error="cut off by Ctrl[+]C"), "cut off by Ctrl"),
                         (dict(good, ok=False), "it says no"), (None, "it left none")):
            with self.subTest(why=why):
                report.unlink(missing_ok=True)
                if bad:
                    report.write_text(json.dumps(bad), encoding="utf-8")
                self.refused("full runs: 2 cleared")
                self.full(f"20261220_150000-{self.key}-full-15aaaaaa", self.run_of(), seed=104)
                self.assertRegex(self.goes_on(), f"  cleared, not counted {folder} A 103 {self.plan(folder)}: its own "
                                                 f"report is no result [(]{why}")
                shutil.rmtree(self.runs / f"20261220_150000-{self.key}-full-15aaaaaa")
                (self.realm.logs / "worldserver-20261220_150100.out").unlink()

    def test_one_on_other_rows_or_after_the_restart_test_began_doesn_t_count(self):
        other = dict(self.source, rows_sha256=records.basis.digest({"creature": "9"}))
        self.full(self.fulls[0], self.run_of(), source=other, rows={"creature": "9"})
        said = self.refused("full runs: 2 cleared")
        self.assertNotIn("lost_run", said)

    def test_one_that_the_guard_held_doesn_t_count(self):
        self.hold(self.fulls[0], self.plan(self.fulls[0]))
        self.refused("full runs: 2 cleared")

    def test_sets_of_it_are_asked_as_blackrock_s_are(self):
        folder = f"20261220_150000-{self.key}-sets-99999999"
        self.full(folder, self.run_of(), report=dict(source=self.source, ok=False, preflight=self.preflight, gates=[
            dict(name="G6", verdict="fail", detail="two bosses")]), kind=f"dojo-{self.key}-sets", voids=[])
        self.refused(f"failed_bar: no signed line for {folder} G6 [(]a bar of the sets that says fail: two bosses[)]")
        self.approvals.append(f"failed_bar {folder} G6 the owner knows it")
        self.assertTrue(self.goes_on().startswith(f"THE NORMAL TESTS FAILED, {folder}. 1 check failed: G6"))

    def test_a_crash_of_the_server_refuses_whatever_is_signed(self):
        """Also one in its stimuli or in a full run that it had cleared by then."""
        for hour, folder in ((10.5, self.stim_folder), (13.5, self.fulls[1])):
            dump = self.realm.dump(hour)
            self.refused(f"{folder}: the server crashed, and no signed line lifts that: {re.escape(dump.name)}")
            dump.unlink()

    def test_only_its_own_restart_test_is_one(self):
        """One of another dungeon killed a world too, and that one needs its line like any."""
        other = self.runs / "20261220_180000-brc-restart"
        (self.runs / f"20261220_180000-{self.key}-restart").rename(other)
        self.beside["restart"] = lambda: f"restart {other} {sha(other / 'restart.txt')}"
        said = self.refused(f"a line lacks a folder <date>_<time>-{self.key}-restart beside the stimuli's")
        self.assertRegex(said, "crash: no signed line for worldserver-20261220_184100.out .*a world of "
                               "20261220_180000-brc-restart")

    def test_its_own_trial_or_broken_off_restart_test_is_none(self):
        """Its runner gives the folder one of these names. What it wrote down before doesn't count either."""
        test = self.runs / f"20261220_180000-{self.key}-restart"
        for what in ("trial", "broken-off"):
            with self.subTest(what=what):
                other = test.rename(test.with_name(f"20261220_180000-{self.key}-{what}"))
                self.beside["restart"] = lambda: f"restart {other} {sha(other / 'restart.txt')}"
                said = self.refused(f"a line lacks a folder <date>_<time>-{self.key}-restart beside the stimuli's")
                self.assertRegex(said, "crash: no signed line for worldserver-20261220_184100.out .*a world of "
                                       f"{other.name}")
                other.rename(test)

    def test_what_the_restart_test_leaves_open_names_no_boss_of_blackrock(self):
        self.beside = {}
        said = self.refused("restart: no signed line .*NOT checked by this script: that no bot was loaded twice, the "
                            "way to the first boss, and whether a world was held")
        self.assertNotIn("Rom'ogg", said)

    def test_every_kind_that_is_played_on_the_machine_is_known_and_any_other_refuses(self):
        known = [f"{kind}-12345678" for kind in (
            *(f"{key}-{what}" for key in ("tjs", "sc", "tott") for what in ("stim", "full") if key != self.key),
            "brc-stim", "brc-full", "brc-sets", "brc-rounds", "brc-diag", "brc-control", "brc-live-clash",
            "brc-karsh-armour", "brc-karsh-first", "brc-karsh-ramp", "tott-reading-ozumat", "tott-tries-ghursha",
            "tottdiag-stim", "sota", "beside")]
        known += [f"{key}-{what}" for key in ("brc", "tjs", "sc", "tott") for what in ("broken-off", "trial")]
        known += [f"{key}-restart" for key in ("brc", "tjs", "sc", "tott") if key != self.key]
        for kind in known:
            (self.runs / f"20261220_170000-{kind}").mkdir()
        said = self.goes_on()
        for kind in known:
            self.assertIn(f"20261220_170000-{kind}", said)  # named, since nothing here read what was played there
            (self.runs / f"20261220_170000-{kind}").rmdir()
        for kind in (f"{self.key}-again-12345678", f"{self.key}-full", f"{self.key}-rounds-12345678", "x",
                     f"{'sc' if self.key == 'tjs' else 'tjs'}-sets-12345678", "brc-restart-2nd",
                     f"{self.key}-trial-2", "brc-broken-off-12345678"):
            with self.subTest(kind=kind):
                (self.runs / f"20261220_170000-{kind}").mkdir()
                self.refused(f"20261220_170000-{kind}: nobody here knows what is played in a folder of this kind")
                (self.runs / f"20261220_170000-{kind}").rmdir()

    def test_the_rows_are_those_that_the_installers_give_now(self):
        name = sorted(self.files)[-1]
        path, text = self.out / name, self.files[name]
        path.write_text(text + "-- one line more\n", encoding="utf-8")
        self.refused(f"rows: {name} of the installers has the sha256 {sha(path)}, and the full runs were played on ")
        path.unlink()
        self.refused(f"rows: the installers gave no {name}")
        path.write_text(text, encoding="utf-8")
        (self.out / "another.sql").write_text("-- nothing\n", encoding="utf-8")
        self.refused("rows: another.sql lies with the installers' files, and no full run was played on it")
        (self.out / "another.sql").unlink()
        self.assertIn(f"rows: the installers give the {len(self.files)} files that the full runs were played on: ",
                      self.goes_on())
        self.named.pop("--sql-out")
        self.refused("rows: name the folder with the installers' files of today [(]--sql-out[)]")

    def test_nobody_takes_for_granted_that_live_runs_the_build(self):
        said = self.goes_on()
        self.assertIn(f"live runs this build: its worldserver.exe {sha(self.repo / EXE)} is the one that was noted "
                      "after the release in release-brc\n", said)
        self.assertNotIn("Strand of the Ancients", said)  # no native code goes live with these rows
        self.named.pop("--live")
        self.refused("live: does it run this build[?] Name the folder of the release that put it there [(]--live[)], "
                     "or `--live builds` if this release builds it")

    def test_live_runs_another_server_if_its_file_isn_t_the_noted_one(self):
        (self.repo / EXE).write_bytes(b"another one")
        self.refused("live: its worldserver.exe is .*, and release-brc noted ")
        (self.repo / EXE).unlink()
        self.refused("live: its worldserver.exe can't be read")

    def test_a_release_that_wasn_t_finished_says_nothing_of_live(self):
        def undone(said):
            said["steps"]["release"] = "undone"

        def another(said):
            said["kept"]["judged"]["build"] = "f" * 40

        def open_still(said):
            said["steps"] = dict(list(said["steps"].items())[:8])

        def bare(said):
            said["kept"] = {}
        for change, noted, why in (
                (undone, ..., "release-brc: its step release is undone"),
                (open_still, ..., "release-brc: its step release never began"),
                (another, ..., f"release-brc put the build {'f' * 40} onto live, not {self.build}"),
                (bare, ..., "release-brc: its notes don't say which build it put onto live"),
                (lambda said: None, None, "release-brc: no worldserver.sha256, which is written once its `after` is "
                                          "good"),
                (lambda said: None, "no hash\n", "release-brc: its worldserver.sha256 holds no one hash")):
            with self.subTest(why=why):
                self.released(change, noted)
                self.refused(f"live: {re.escape(why)}")
        (self.live / "phases.json").unlink()
        self.refused("live: release-brc has no phases.json")

    def test_a_release_that_builds_it_says_so_and_is_asked_for_strand(self):
        self.named["--live"] = "builds"
        self.refused("strand")
        for hour, run in enumerate((PROBE, SMALL, FULL, FULL)):
            self.realm.strand(hour, run, source={k: v for k, v in self.source.items() if k not in (
                "judge", "rows_sha256")})
        self.assertIn("live does NOT run this build yet: this release has to build it\n", self.goes_on())

    def of_december(self, folder, void=False):
        """A stimulus run in the form that those of December 2026 left on the disk: of another build, whose commit it
        names, but neither its rows nor a judge, and with the notes of a guard that wrote no voids yet."""
        said = json.loads((self.runs / self.stim_folder / "report.json").read_text(encoding="utf-8"))
        said = {name: of for name, of in said.items() if name not in ("rows", "rows_unknown", "merges", "instances")}
        said["source"] = {name: of for name, of in said["source"].items() if name not in ("judge", "rows_sha256")}
        said["source"]["revisions"] = dict(said["source"]["revisions"], source=self.before)
        (self.runs / folder).mkdir()
        (self.runs / folder / "report.json").write_text(json.dumps(dict(said, ok=False)), encoding="utf-8")
        (self.runs / folder / "guard-notes.json").write_text(json.dumps(dict(void=void, guard_lines=[])),
                                                             encoding="utf-8")

    def test_an_old_stimulus_run_that_names_another_build_is_passed_over(self):
        """Whatever else is missing in it, and wherever it stands among those of the build."""
        said = self.goes_on()
        for folder in ("20261210_011513-{}-stim-41ab60e4", "20261220_113000-{}-stim-3e7f985c",
                       "20261220_210000-{}-stim-edd9bdf5"):
            self.of_december(folder.format(self.key))
        self.assertEqual(self.goes_on(), said)

    def test_what_the_guard_held_of_another_build_is_passed_over_too(self):
        """The judge can't read the voids of such a run, and nobody can ever write them for it."""
        said = self.goes_on()
        self.of_december(f"20261210_011513-{self.key}-stim-41ab60e4", void=[dict(seed=17)])
        self.assertEqual(self.goes_on(), said)

    def test_what_it_held_of_this_build_refuses_if_nobody_can_read_it(self):
        older = f"20261220_090000-{self.key}-stim-aaaaaaaa"
        self.stim(older)
        self.goes_on()
        (self.runs / older / "guard-notes.json").write_text(json.dumps(dict(void=[dict(seed=17)])), encoding="utf-8")
        self.refused(f"judge, voids of {older}: ")

    def test_another_dungeon_s_stimuli_are_none_of_its_own(self):
        self.dungeon = "sc" if self.key == "tjs" else "tjs"
        self.refused(f"kind: {self.stim_folder} ")
        self.dungeon = "vp"
        self.refused("dungeon: the simpler rule is for brc, sc, tjs, tott, not for vp")


class JadeSerpentTest(Cases, DungeonCase):
    PULLS = True
    key, made, rules = "tjs", tjs_runs, tjs
    NOT_ASKED = ("G2", "G3", "G4", "G5", "G6", "G7", "G10", "G12", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8")
    STIM_GATES = tjs.STIM_GATES
    files = {"temple-of-the-jade-serpent.sql":
             _inserts("creature_template", "entry", 56400, tjs.LOAD_COUNTS["entries"]),
             "temple-of-the-jade-serpent-creatures.sql":
             _inserts("creature", "guid", 4960001, tjs.LOAD_COUNTS["guids"]),
             "jade-serpent-960.sql":
             f"INSERT INTO `instance_template` (`map`, `script`) VALUES ({tjs.MAP}, '{tjs.INSTANCE_SCRIPT}');\n",
             "jade-serpent-spells.sql": _inserts("spell_dbc", "ID", 106000, tjs.LOAD_COUNTS["spells"])}

    def ended(self, boss):
        return dict(skip=tjs.BOSSES[tjs.BOSSES.index(boss):])


class StonecoreTest(Cases, DungeonCase):
    PULLS = False
    key, made, rules = "sc", stonecore_runs, stonecore
    NOT_ASKED = ("G2", "G3", "G4", "G5", "G6", "G7", "G10", "C1", "C2", "C3", "C4", "C5", "C6", "C8", "C9", "C10", "W")
    STIM_GATES = stonecore.STIM_GATES
    files = {"stonecore.sql":
             "INSERT INTO `instance_template` (`map`, `script`) VALUES (725, 'instance_stonecore');\n",
             "stonecore-creatures.sql":
             _inserts("creature_template", "entry", 42100, stonecore.LOAD_COUNTS["entries"])
             + _inserts("creature", "guid", 5403001, stonecore.LOAD_COUNTS["guids"])
             + _inserts("spell_dbc", "ID", 79000, stonecore.LOAD_COUNTS["spells"])}

    def ended(self, boss):
        return stonecore_runs.ended(boss)


class ThroneTest(Cases, DungeonCase):
    PULLS = True
    key, made, rules = "tott", tott_runs, tott
    NOT_ASKED = ("G2", "G3", "G4", "G5", "G6", "G7", "G10", "G12", "C1", "C2", "C3", "C4", "C5", "C6", "C7")
    STIM_GATES = tott_stim.GATES
    files = {"throne-of-the-tides.sql":
             f"INSERT INTO `instance_template` (`map`, `script`) VALUES ({tott.MAP}, 'instance_throne');\n",
             "throne-of-the-tides-creatures.sql":
             _inserts("creature_template", "entry", 40580, tott.LOAD_COUNTS["entries"])
             + _inserts("creature", "guid", 1643001, tott.LOAD_COUNTS["guids"])
             + _inserts("spell_dbc", "ID", 75680, tott.LOAD_COUNTS["spells"])}

    def run_of(self, **kw):
        return self.made.run(**kw)

    def clean(self):
        return self.made.STIMULI

    def in_instance(self, run, number):
        """Its encounter and fight lines name no instance: the first line and the mech line say whose they are."""
        *lines, mech = sorted(run.lines, key=lambda line: line.startswith("dojo_tott_mech"))
        return [f"dojo_tott_open instance={number}", *lines, re.sub("instance=[0-9]+", f"instance={number}", mech)]

    def ended(self, boss):
        return dict(skip=tott.BOSSES[tott.BOSSES.index(boss):])


if __name__ == "__main__":
    unittest.main()
