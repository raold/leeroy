"""Strand of the Ancients goes live on its own registered test (sota-dojo-gate.md, D2), played on the judged build
itself: the probe, the 7v7 and the last two full runs, each passed. What broke off is read by a person (PM,
2026-12-31)."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

import release_records as records
from release_records import CRASHED, ENDED, FULL, HALTED, PROBE, SMALL, SOURCE, sha

BUILD, REPORT = SOURCE["revisions"]["source"], "9" * 64
WHOLE = (PROBE, SMALL, FULL, FULL)
OTHER = dict(SOURCE, revisions=dict(SOURCE["revisions"], source="c" * 40))  # another commit
AGAIN = dict(SOURCE, revisions=dict(SOURCE["revisions"], playerbots="7" * 40, dungeonclear="8" * 40),
             worldserver_sha256="b" * 64)  # the same commit built once more: git am gives the patches new hashes
SETTINGS = dict(SOURCE, configs={"modules/playerbots.conf": "e" * 64})  # the same build under another conf
LED = dict(SMALL, matches=0, negative=False, switch_off=False)
BASE = dict(FULL, matches=0, negative=False, switch_off=False, led=False)
CONTROLS = dict(SMALL, matches=0, led=False)
ERROR = "RA closed the connection"
OFFLINE = "the live realm stops SotA acceptance before a boot: online"


def lost(run, **more):
    """The run with its last case lost by the bots."""
    return run, dict(dict(spoil={records.sota.plan(**run)[-1]["name"]: "behavior"}), **more)


def broke(run=FULL, **more):
    return run, dict(dict(error=ERROR, played=2, ok=False), **more)


def gates(yellow, chamber=6):
    """What makes the first matches of a full run lose these gates in so many of their rounds, two a match."""
    def change(match):
        def of(seen):
            for n, played in enumerate(seen["rounds"], 2 * match - 2):
                fell = played["gate_destroyed_ms"]
                played["gate_destroyed_ms"] = [*(-1 if gate == "yellow" and n >= yellow or
                                                 gate == "chamber" and n >= chamber else max(ms, 200000)
                                                 for gate, ms in zip(records.sota.GATES, fell))]
        return of
    return {f"sa-normal-{match}": change(match) for match in (1, 2, 3)}


class StrandCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-strand-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def strand(self, *runs, signed=(), change=lambda realm: None):
        """Every reason against these runs, an hour apart, with these lines signed. A run is its flags, or those and
        what else is special about it; a text is a damaged report."""
        checks, approvals = records.part("strand"), records.part("approvals")
        shutil.rmtree(self.root / "realm", ignore_errors=True)
        self.realm = realm = records.Realm(self.root / "realm")
        for hour, run in enumerate(runs):
            flags, more = run if isinstance(run, tuple) else (run, {})
            if isinstance(flags, str):
                (realm.strand(hour, FULL, **more) / "report.json").write_text(flags, encoding="utf-8")
            else:
                realm.strand(hour, flags, **more)
        change(realm)
        path, files = self.root / "approvals.txt", approvals.Files()
        try:
            found = checks.check(files, [realm.runs], SOURCE, realm.logs, self.finished)
        except Exception as error:  # noqa: BLE001 - a report that stops the check has no reason for the reader
            self.fail(f"the check stopped: {error!r}")
        path.write_text("\n".join([f"release {BUILD} {REPORT}", *(line(realm) for line in signed)]), encoding="utf-8")
        self.used, bad = approvals.signed(files, found.needs, path, BUILD, REPORT)
        self.rests, self.needs = "\n".join(found.rests), found.needs
        return found.bad + bad

    def finished(self, folder):
        return records.part("judge").run(records.ROOT / "dojo", records.part("strand").FINISHED, folder)

    def goes_on(self, *runs, **kw):
        self.assertEqual(self.strand(*runs, **kw), [])

    def refused(self, words, *runs, **kw):
        reasons = "\n".join(self.strand(*runs, **kw))
        self.assertRegex(reasons, words)
        return reasons


def folder(realm, hour):
    return next(realm.runs.glob(f"*_{hour:02d}0000-sota-*"))


def world(realm, hour, n=-1):
    return sorted(realm.logs.glob(f"worldserver-20261220_{hour:02d}*.out"))[n]


def plumbing(hour, proof=lambda realm, hour: world(realm, hour), ending=""):
    """The line that calls a run plumbing; its evidence is the output of its last world unless told otherwise."""
    def line(realm):
        path = proof(realm, hour)
        return (f"strand {folder(realm, hour).name} {sha(folder(realm, hour) / 'report.json')} {path} {sha(path)}"
                + ending)
    return line


def note(text="the runner's own output"):
    def proof(realm, hour):
        path = realm.logs.parent / "note.txt"
        path.write_text(text, encoding="utf-8")
        return path
    return proof


def crash(file):
    """The line that signs a crash with its cause; `file` finds what shows it."""
    def line(realm):
        path = file(realm)
        name = path.name if path.parent == realm.logs else f"{path.parent.name}/{path.name}"
        return f"crash {name} {sha(path)} the maps were unloaded twice"
    return line


class PassTest(StrandCase):
    """Which runs decide."""

    def test_the_made_up_runs_pass_their_runner_s_own_judgment(self):
        self.strand(*WHOLE)
        for run in self.realm.runs.iterdir():
            self.assertIs(json.loads((run / "report.json").read_text(encoding="utf-8"))["ok"], True)

    def test_the_four_registered_runs_of_the_build_go_on_and_are_named(self):
        self.goes_on(*WHOLE)
        for hour, what in enumerate(("probe", "7v7", "full run", "full run")):
            run = folder(self.realm, hour)
            self.assertRegex(self.rests, f"{run.name} {sha(run / 'report.json')}.*{what}")

    def test_each_of_them_is_needed(self):
        self.assertTrue(self.strand())
        for left_out in range(4):
            with self.subTest(left_out=left_out):
                self.assertTrue(self.strand(*WHOLE[:left_out], *WHOLE[left_out + 1:]))
        for less in (dict(matches=1), *({part: False} for part in ("negative", "switch_off", "led", "ab_baseline"))):
            with self.subTest(less=less):
                self.refused("1 full run", PROBE, SMALL, FULL, dict(FULL, **less))
        self.refused("0 7v7", PROBE, dict(SMALL, led=False), FULL, FULL)

    def test_a_lost_full_run_starts_the_pair_again(self):
        gone = lost(FULL)
        for full, on in (((FULL, gone), False), ((FULL, gone, FULL), False), ((FULL, FULL, gone), False),
                         ((gone, FULL, FULL), True), ((FULL, gone, FULL, FULL), True)):
            with self.subTest(full=[isinstance(run, tuple) for run in full]):
                self.assertEqual(self.strand(PROBE, SMALL, *full) == [], on)

    def test_the_build_s_last_probe_and_last_7v7_decide(self):
        """A pass followed by a fail is a fail (PM, 2026-12-30)."""
        for run in (PROBE, SMALL):
            with self.subTest(probe=run["probe"]):
                self.refused("20261220_040000-sota-\\w+ did not pass: (sa-led|probe): a behavior problem", *WHOLE,
                             lost(run))
                self.assertTrue(self.strand(*(lost(run) if r is run else r for r in WHOLE)))
                self.goes_on(lost(run), *WHOLE)

    def test_every_run_after_the_first_of_the_pair_has_passed(self):
        """Whatever its kind: the led case, the controls or the base line alone too (S4, C5)."""
        for run in (PROBE, SMALL, LED, BASE, CONTROLS, dict(LED, size=15), dict(SMALL, led=False),
                    dict(FULL, matches=1), dict(FULL, ab_baseline=False), dict(SMALL, probe=True, negative=False)):
            with self.subTest(run=run):
                self.goes_on(*WHOLE, run)
                self.refused("20261220_040000-sota-\\w+ did not pass", *WHOLE, lost(run))
                self.refused("20261220_030000-sota-\\w+ did not pass", *WHOLE[:3], lost(run), FULL)
        self.assertTrue(self.strand(*WHOLE, lost(PROBE), PROBE))  # the pair is older than the loss

    def test_a_part_of_a_run_that_was_lost_after_the_deciding_one_of_its_size_refuses(self):
        self.refused("20261220_020000-sota-\\w+ did not pass", PROBE, SMALL, lost(LED), FULL, FULL)
        self.goes_on(PROBE, lost(LED), SMALL, FULL, FULL)
        self.goes_on(PROBE, SMALL, lost(PROBE), PROBE, FULL, FULL)  # a probe is of no size

    def test_a_pass_counts_on_the_judged_build_itself_alone(self):
        """The same source commit, core and worldserver."""
        core = dict(SOURCE, revisions=dict(SOURCE["revisions"], core="9" * 40))
        for source in (OTHER, AGAIN, core, dict(SOURCE, worldserver_sha256="b" * 64)):
            for n, words in enumerate(("0 probe", "0 7v7", "1 full run", "1 full run")):
                with self.subTest(n=n, source=source):
                    self.refused(words, *WHOLE[:n], (WHOLE[n], dict(source=source)), *WHOLE[n + 1:])
            self.refused("0 full run", *((run, dict(source=source)) for run in WHOLE))  # all of them on that one

    def test_a_failure_counts_on_the_same_source_commit_whatever_was_built_from_it(self):
        """Or building again would wipe it out."""
        for source in (AGAIN, dict(SOURCE, worldserver_sha256="b" * 64)):
            with self.subTest(source=source):
                self.refused("20261220_040000-sota-\\w+ did not pass", *WHOLE, lost(FULL, source=source))
                self.refused("no signed line for 20261220_040000", *WHOLE, broke(source=source))
                self.goes_on(*WHOLE, (FULL, dict(source=source)))  # a pass that isn't the judged build's, and no loss

    def test_another_build_s_runs_are_named_and_decide_nothing(self):
        for run in ((FULL, dict(source=OTHER)), lost(FULL, source=OTHER), broke(source=OTHER),
                    broke(source=OTHER, worlds=[CRASHED])):
            with self.subTest(run=run):
                self.goes_on(run, *WHOLE)
                self.goes_on(*WHOLE, run)
                self.assertRegex(self.rests, "20261220_040000-sota-00000004.*another build.*cccccccc")
        self.assertTrue(self.strand(PROBE, SMALL, FULL, (FULL, dict(source=OTHER))))

    def test_a_pass_under_other_settings_is_none_of_the_build_s(self):
        for n, run in enumerate(WHOLE):
            with self.subTest(n=n):
                self.refused("other settings", *WHOLE[:n], (run, dict(source=SETTINGS)), *WHOLE[n + 1:])


class LossTest(StrandCase):
    """A run with any loss is a lost one, and no line makes it plumbing."""

    def test_each_kind_of_loss_can_t_be_signed_and_is_named(self):
        whole = dict(played=None, error=ERROR, ok=False)
        cases = {f"{name}: a behavior problem": dict(whole, spoil={name: "behavior"}) for name in (
            "sa-normal-2", "sa-negative", "sa-off", "sa-led", "ab-normal")}
        cases["series: no relic capture"] = dict(whole, series=dict(ok=False, problems=["no relic capture"]))
        cases["cost: SotA costs 1.40 x"] = dict(whole, pmon=dict(
            ok=False, problems=["SotA costs 1.40 x"], sa=1.4, ab=1.0))
        cases["cost: SotA work in pmon's top 5"] = broke(pmon=dict(ok=False, sa=1.4, ab=None, problems=[
            "pmon totals missing for SotA or the AB baseline", "SotA work in pmon's top 5: sota order"]))[1]
        for words, more in cases.items():
            with self.subTest(words=words):
                run = (FULL, more)
                self.refused(words, PROBE, SMALL, FULL, run)
                self.refused("approvals: a line lacks anything here that it fits", PROBE, SMALL, FULL, run, FULL, FULL,
                             signed=[plumbing(3)])
                self.goes_on(PROBE, SMALL, FULL, run, FULL, FULL)

    def test_every_loss_of_a_run_is_named_at_once(self):
        reasons = self.refused("sa-normal-1", *WHOLE, (FULL, dict(
            spoil={"sa-normal-1": "behavior", "sa-led": "behavior"},
            pmon=dict(ok=False, problems=["dear"], sa=2, ab=1))))
        self.assertRegex(reasons, "sa-led.*dear")

    def test_a_series_cut_short_is_no_loss(self):
        """Two matches can't have six rounds."""
        self.goes_on(PROBE, SMALL, broke(), FULL, FULL, signed=[plumbing(2)])
        self.goes_on(PROBE, SMALL, (FULL, dict(spoil={"sa-normal-3": "plumbing"}, ok=False, series=dict(
            ok=False, problems=["4 rounds in the series, fewer than 6"], rounds=4, yellow=2, chamber=2))), FULL, FULL,
            signed=[plumbing(2)])

    def test_a_series_that_nothing_could_win_any_more_is_lost(self):
        """Half of the six rounds: after four without the yellow gate two are the most that is left (T1)."""
        for fell, on in (((0, 6), False), ((1, 6), True), ((6, 0), False), ((6, 1), True)):
            with self.subTest(yellow=fell[0], chamber=fell[1]):
                run = broke(seen=gates(*fell))
                runs = (PROBE, SMALL, FULL, run, FULL)
                reasons = "\n".join(self.strand(*runs, signed=[plumbing(3)]))
                self.assertEqual(reasons == "", on, reasons)
                if on:
                    [need] = [need for key, need in self.needs.items() if key[0] == "strand"]
                    self.assertRegex(need.why, "series: the (yellow gate|chamber) fell in 1 of 4 rounds")
                else:
                    self.assertRegex(reasons, "20261220_030000-sota-0+3 did not pass: series: the .* fell in 0 of 4")
                    self.goes_on(PROBE, SMALL, run, FULL, FULL)

    def test_a_case_with_a_problem_of_the_plumbing_and_a_loss_is_lost(self):
        """The probe's verdict can write both (T4)."""
        def both(realm):
            path = folder(realm, 4) / "report.json"
            report = json.loads(path.read_text(encoding="utf-8"))
            report["cases"][0].update(ok=False, plumbing_problems=["x"], behavior_problems=["no way up"])
            path.write_text(json.dumps(dict(report, ok=False)), encoding="utf-8")
        self.refused("20261220_040000-sota-0+4 did not pass: probe: no way up", *WHOLE, PROBE, change=both,
                     signed=[plumbing(4)])

    def test_a_report_that_failed_without_saying_why_is_lost(self):
        self.refused("did not pass", *WHOLE, (SMALL, dict(ok=False)))
        self.goes_on(PROBE, SMALL, (FULL, dict(ok=False)), FULL, FULL)

    def test_a_report_that_says_ok_beside_a_loss_is_no_pass(self):
        for more in (dict(spoil={"sa-normal-2": "behavior"}, ok=True), dict(series=dict(ok=False, problems=["x"])),
                     dict(pmon=dict(ok=False, problems=["x"], sa=2.0, ab=1.0))):
            with self.subTest(more=more):
                self.refused("did not pass", PROBE, SMALL, FULL, (FULL, more))


class PlumbingTest(StrandCase):
    """What broke off without a loss is no run once a person signs that it was plumbing."""

    def test_each_kind_needs_its_line_and_is_no_run_then(self):
        cost = dict(ok=False, sa=None, ab=1.0, problems=["pmon totals missing for SotA or the AB baseline"])
        for words, more in ((ERROR, broke()[1]), ("error: ", broke(error="")[1]),
                            ("still running", dict(shutdown_error="still running", ok=False)),
                            ("its world did not stop", dict(stopped=False, ok=False)),
                            ("ended after 2 of 7 cases without a word", dict(played=2)),  # Ctrl+C
                            ("nobody can judge sa-normal-2", dict(spoil={"sa-normal-2": "plumbing"}, series=dict(
                                ok=False, problems=["2 of 4 rounds"], rounds=4, yellow=2, chamber=2))),
                            ("nobody can judge its cost", dict(pmon=cost, ok=False))):
            with self.subTest(words=words):
                run = (FULL, more)
                self.refused(f"strand: no signed line for 20261220_030000-sota-00000003 \\w+ \\(.*{words}",
                             PROBE, SMALL, FULL, run, FULL)
                self.goes_on(PROBE, SMALL, FULL, run, FULL, signed=[plumbing(3)])
                self.refused("1 full run", PROBE, SMALL, FULL, run, signed=[plumbing(3)])  # it is none
                self.refused("no signed line for 20261220_040000", PROBE, SMALL, FULL, run, run, FULL,
                             signed=[plumbing(3)])  # each its own

    def test_a_line_names_the_run_its_report_and_an_output_of_its_worlds(self):
        runs = (PROBE, SMALL, FULL, broke(), FULL)
        self.goes_on(*runs, signed=[plumbing(3)])
        self.assertEqual(len(self.used), 1)

        def changed(old, new):
            return lambda realm: plumbing(3)(realm).replace(old, new)
        report = sha(folder(self.realm, 3) / "report.json")
        for line in (plumbing(2), plumbing(3, ending=" more"), plumbing(3, ending="0"), changed(report, "0" * 64),
                     changed(report + " ", ""), changed("strand ", "rows_unknown "),
                     plumbing(3, lambda realm, hour: world(realm, 2)), plumbing(3, note())):
            with self.subTest(line=line(self.realm)):
                self.refused("approvals", *runs, signed=[line])
        self.refused("approvals: twice", *runs, signed=[plumbing(3)] * 2)
        self.refused("approvals", *WHOLE, signed=[plumbing(3)])

    def test_a_boot_that_was_refused_had_no_world(self):
        """The owner came online, say. Then any evidence will do, but it says something."""
        before = dict(played=0, worlds=[], ok=False)
        for error, on in ((OFFLINE, True), ("fg_game: busy at the 14400 s cap", True),
                          ("preflight did not pass: ports", True), (ERROR, False), ("a fg_game: busy", False)):
            with self.subTest(error=error):
                run = (FULL, dict(before, error=error))
                self.assertTrue(self.strand(*WHOLE, run))
                self.assertEqual(self.strand(*WHOLE, run, signed=[plumbing(4, note())]) == [], on)
        for text in ("", " \n\n"):
            self.refused("approvals", *WHOLE, (FULL, dict(before, error=OFFLINE)), signed=[plumbing(4, note(text))])

    def test_where_the_realm_has_no_logs_nobody_knows_that_no_world_ran(self):
        run = (FULL, dict(played=0, worlds=[], ok=False, error=OFFLINE,
                          preflight=dict(ok=True, layout=str(records.ROOT / "gone" / "layout.json"))))
        self.refused("20261220_040000.*no logs folder", *WHOLE, run, signed=[plumbing(4, note())])

    def test_a_refused_boot_after_a_world_of_the_run_takes_no_other_evidence(self):
        """The runner asks before every case, and before the first one it has made the fixture's checkpoint (C4)."""
        for played in (0, 2):
            with self.subTest(played=played):
                run = (FULL, dict(played=played, ok=False, error=OFFLINE))
                self.refused("approvals", *WHOLE, run, signed=[plumbing(4, note())])
                self.goes_on(*WHOLE, run, signed=[plumbing(4)])

    def test_the_words_of_a_refused_boot_and_of_a_failed_start_are_the_runner_s(self):
        checks, realm = records.part("strand"), records.ROOT / "dojo" / "leeroy_dojo" / "realm"
        text = "".join((realm / name).read_text(encoding="utf-8") for name in ("sota.py", "world.py", "fggame.py"))
        self.assertEqual(len(checks.NO_BOOT), 3)
        for said in (*checks.NO_BOOT, checks.NO_START):
            self.assertRegex(text, rf'f?"{said}')


class CrashTest(StrandCase):
    """No report says that a world crashed. Its output does: the core's last word is the close of its auth database."""

    def test_a_crash_under_a_run_that_broke_off_needs_its_own_line_beside_the_plumbing_s(self):
        for ends in ([ENDED, ENDED, CRASHED], [ENDED, ENDED, HALTED], [CRASHED, ENDED, ENDED], [ENDED, CRASHED, ENDED],
                     [ENDED, ENDED, "said: " + ENDED.replace("\n", " ")],
                     [ENDED, ENDED, f"{records.CLOSED}\n{records.HALTING}\nand no more"]):
            with self.subTest(ends=ends):
                run = broke(worlds=ends)
                n = next(n for n, end in enumerate(ends) if end != ENDED)
                cause = crash(lambda realm, n=n: world(realm, 0, n))
                for line in (plumbing(0), plumbing(0, lambda realm, hour, n=n: world(realm, hour, n))):
                    self.refused(r"crash: no signed line for worldserver-20261220_00\S+ \w{64} \(.*20261220_000000-sota"
                                 ".*outside the code that goes live.*all four", run, *WHOLE, signed=[line])
                    self.refused("strand: no signed line for 20261220_000000", run, *WHOLE, signed=[cause])
                    self.goes_on(run, *WHOLE, signed=[line, cause])

    def test_all_four_runs_that_decide_began_after_a_crash(self):
        """Stricter than after plumbing, whatever the run was and however it ended (PM, 2026-12-31)."""
        crashed = dict(broke()[1], worlds=[CRASHED, ENDED, ENDED])
        for run, of in (((FULL, crashed), True), (lost(FULL, worlds=[CRASHED] + [ENDED] * 7), False),
                        ((FULL, dict(crashed, spoil={"sa-normal-1": "behavior"})), False),
                        ((PROBE, dict(worlds=[CRASHED, ENDED])), False)):
            for at in range(5):
                with self.subTest(at=at, run=run):
                    signed = [crash(lambda realm, at=at: world(realm, at, 0)), *[plumbing(at)] * of]
                    runs = [*WHOLE[:at], run, *WHOLE[at:]]
                    if at == 0:
                        self.goes_on(*runs, signed=signed)
                    else:
                        self.refused(rf"20261220_0{at}0000-sota-\w+: .*all four", *runs, signed=signed)

    def test_a_world_that_somebody_started_later_covers_no_crash(self):
        """By hand after the run, or days after the last one (S2, T11, T12)."""
        run = broke(worlds=[ENDED, ENDED, CRASHED])
        for at in ("04:45", "23:30"):
            self.refused("crash: no signed line for worldserver-20261220_041100", *WHOLE, run, signed=[plumbing(4)],
                         change=lambda realm, at=at: realm.world(at))

    def test_the_logs_are_the_realm_s_own_and_not_those_beside_the_evidence(self):
        """A copy of an orderly world in another folder, or another realm's (T13, T14)."""
        def elsewhere(realm, hour):
            path = realm.logs.parent / "copy" / world(realm, hour).name
            path.parent.mkdir()
            path.write_text(f"{records.UP}\n{ENDED}\n", encoding="utf-8")
            return path
        self.refused("approvals", *WHOLE, broke(), signed=[plumbing(4, elsewhere)])
        self.refused("logs", *WHOLE, change=lambda realm: shutil.rmtree(realm.logs))

    def test_a_crash_at_the_shutdown_of_a_run_that_passed_needs_its_line_with_the_cause(self):
        """`stopped` is true for a world that is dead, too (S7, I7)."""
        for ends in ([ENDED] * 2 + [HALTED], [CRASHED, ENDED, ENDED]):
            with self.subTest(ends=ends):
                n = next(n for n, end in enumerate(ends) if end != ENDED)
                runs = ((PROBE, dict(worlds=ends)), *WHOLE)
                self.refused(r"crash: no signed line for worldserver-20261220_00\S+ \w{64} \(.*20261220_000000-sota",
                             *runs)
                self.goes_on(*runs, signed=[crash(lambda realm, n=n: world(realm, 0, n))])
                self.refused("approvals", *runs, signed=[lambda realm, n=n: " ".join(
                    crash(lambda realm: world(realm, 0, n))(realm).split()[:5])])

    def test_the_log_that_a_run_kept_of_a_case_ends_in_order_too(self):
        for n in range(4):
            with self.subTest(n=n):
                runs = [(run, dict(kept=HALTED)) if i == n else run for i, run in enumerate(WHOLE)]
                self.refused(rf"crash: no signed line for 20261220_0{n}0000\S+/\S+-Server.log", *runs)
        self.goes_on((PROBE, dict(kept=HALTED)), *WHOLE, signed=[
            crash(lambda realm: folder(realm, 0) / "probe-Server.log")])
        self.refused("crash: no signed line for 20261220_000000\\S+/sa-normal-1-Server.log", broke(kept=HALTED), *WHOLE,
                     signed=[plumbing(0)])

    def test_a_kept_log_that_is_missing_or_another_one_refuses(self):
        def gone(realm):
            (folder(realm, 2) / "sa-led-Server.log").unlink()

        def other(realm):
            (folder(realm, 2) / "sa-led-Server.log").write_text(f"{records.UP}\n{ENDED}\nmore", encoding="utf-8")

        def never(realm):
            path = folder(realm, 2) / "report.json"
            report = json.loads(path.read_text(encoding="utf-8"))
            report["cases"][1]["logs"] = {}
            path.write_text(json.dumps(report), encoding="utf-8")
        for change, name in ((gone, "sa-led"), (other, "sa-led"), (never, "sa-normal-2")):
            with self.subTest(change=change.__name__):
                self.refused(f"20261220_020000.*{name}-Server.log", *WHOLE, change=change)

    def test_a_run_with_fewer_outputs_than_cases_refuses(self):
        """Somebody cleared the logs, and a crash with them. Also under a run that broke off, whose missing one would
        show it (T2)."""
        for run, cases, outputs in ((FULL, 7, 2), (FULL, 7, 6), (broke(), 2, 1), (broke(played=5), 5, 1),
                                    (broke(error=OFFLINE), 2, 0), (lost(FULL), 7, 6)):
            with self.subTest(run=run, outputs=outputs):
                flags, more = run if isinstance(run, tuple) else (run, {})
                self.refused(f"20261220_000000.*{outputs} outputs of its worlds.*{cases} cases",
                             (flags, dict(more, worlds=[ENDED] * outputs)), *WHOLE, signed=[plumbing(0, note())])

    def test_a_world_that_never_came_up_is_no_output_of_a_case(self):
        self.refused("20261220_000000.*6 outputs of its worlds.*7 cases", (FULL, dict(worlds=[ENDED] * 6)), *WHOLE,
                     change=lambda realm: realm.world("00:50", ENDED, up=False))

    def test_a_case_that_broke_off_without_an_output_of_its_own_is_said_to_the_signer(self):
        """That can be true, so it can be signed (T2)."""
        for worlds, said in ((2, True), (3, False)):
            with self.subTest(worlds=worlds):
                self.goes_on(broke(worlds=[ENDED] * worlds), *WHOLE, signed=[plumbing(0)])
                [need] = self.needs.values()
                self.assertEqual("left no output" in need.why, said, need.why)
        self.goes_on(broke(error=OFFLINE, worlds=[ENDED] * 2), *WHOLE, signed=[plumbing(0)])
        self.assertNotIn("left no output", str(self.needs))

    def test_a_world_that_never_came_up_is_signed_like_a_crash(self):
        """In order or not (PM, 2026-12-31)."""
        for end in (ENDED, CRASHED):
            with self.subTest(end=end[-20:]):
                def change(realm, end=end):
                    realm.world("00:30", end, up=False)
                cause = crash(lambda realm: world(realm, 0))
                self.refused(r"crash: no signed line for worldserver-20261220_003000.out .*never came up", broke(),
                             *WHOLE, signed=[plumbing(0)], change=change)
                self.goes_on(broke(), *WHOLE, signed=[plumbing(0), cause], change=change)
        started = broke(error="worldserver exited during start; see x and y")
        self.refused("20261220_000000.*the output of its world that never came up isn't there", started, *WHOLE,
                     signed=[plumbing(0)])

    def test_a_world_in_the_second_of_the_next_run_s_folder_is_that_one_s(self):
        """T4."""
        self.refused(r"crash: no signed line for worldserver-20261220_010000.out \w{64} \(a world of 20261220_010000",
                     broke(), *WHOLE, signed=[plumbing(0)], change=lambda realm: realm.world("01:00", CRASHED))

    def test_a_later_run_s_worlds_are_none_of_this_one_s(self):
        """Of any kind: the next folder ends a run's window."""
        def later(realm):
            (realm.runs / "20261220_043000-brc-sets-aaaaaaaa").mkdir()
            realm.world("04:31", CRASHED)
        self.goes_on(*WHOLE, PROBE, change=later)
        self.refused("crash", *WHOLE, PROBE, change=lambda realm: realm.world("04:31", CRASHED))


class KilledTest(StrandCase):
    """A power cut or a restart of the PC leaves no report, and `source.json` from before the first world (PM,
    2026-12-31)."""

    def killed(self, run=FULL, played=2, **more):
        return run, dict(killed=True, played=played, **more)

    def line(self, hour, reason="the power went out", proof=lambda realm, hour: world(realm, hour)):
        def text(realm):
            path = proof(realm, hour)
            return f"strand {folder(realm, hour).name} none {path} {sha(path)} {reason}"
        return text

    def test_it_needs_its_line_with_an_output_and_a_reason(self):
        for at in range(5):
            with self.subTest(at=at):
                runs = (*WHOLE[:at], self.killed(), *WHOLE[at:])
                self.refused(rf"strand: no signed line for 20261220_0{at}0000-sota-\w+ none \(.*finished sa-normal-1, "
                             r"sa-normal-2\).*write: strand \S+ none <evidence file> <its sha256> <the reason", *runs)
                self.goes_on(*runs, signed=[self.line(at)])
        for reason in ("", "power", ". . . ."):
            self.refused("a line lacks a reason", *WHOLE, self.killed(), signed=[self.line(4, reason)])
        self.refused("a line lacks the output of one of its worlds", *WHOLE, self.killed(),
                     signed=[self.line(4, proof=note())])

    def test_a_case_that_it_had_finished_and_lost_can_t_be_signed(self):
        """By the judge's own verdict on the last word of its trace."""
        def quiet(seen):
            for played in seen["rounds"]:
                played["first_outer_damage_ms"] = -1
        run = self.killed(seen={"sa-normal-2": quiet})
        self.refused("20261220_040000-sota-0+4.* lost: sa-normal-2: ", *WHOLE, run, signed=[self.line(4)])
        self.refused("20261220_030000-sota-0+3.* lost: sa-normal-2: .*all four", *WHOLE[:3], run, FULL, FULL)
        self.goes_on(run, *WHOLE)
        self.refused("20261220_040000-sota-0+4.* lost: series: the yellow gate fell in 0 of 4", *WHOLE,
                     self.killed(seen=gates(0)), signed=[self.line(4)])

    def test_what_can_t_be_read_of_it_is_said(self):
        def cut(realm):
            (folder(realm, 4) / "sa-normal-2.jsonl").write_text('{"state": "do', encoding="utf-8")
        self.refused("no signed line for 20261220_040000.*finished sa-normal-1; sa-normal-2 can't be read", *WHOLE,
                     self.killed(), change=cut)
        self.goes_on(*WHOLE, self.killed(), change=cut, signed=[self.line(4)])

        def running(realm):
            path = folder(realm, 4) / "sa-normal-2.jsonl"
            path.write_text(path.read_text(encoding="utf-8").split("\n")[0] + "\n", encoding="utf-8")
        self.refused("no signed line for 20261220_040000.*finished sa-normal-1; sa-normal-2 had begun", *WHOLE,
                     self.killed(), change=running)
        self.finished = lambda folder: dict(error="this judge can't")
        self.refused("no signed line for 20261220_040000.*what it finished can't be read", *WHOLE, self.killed())

    def test_a_crash_in_it_needs_its_line_too_and_all_four_after_it(self):
        """A power cut ends a world without its last words."""
        run = self.killed(worlds=[ENDED, ENDED, CRASHED])
        for signed in ([self.line(0)], [crash(lambda realm: world(realm, 0))]):
            self.refused("no signed line for", run, *WHOLE, signed=signed)
        self.goes_on(run, *WHOLE, signed=[self.line(0), crash(lambda realm: world(realm, 0))])
        self.refused("20261220_040000-sota-0+4: .*all four", *WHOLE, run,
                     signed=[self.line(4), crash(lambda realm: world(realm, 4))])
        self.refused("crash: no signed line for 20261220_000000\\S+/sa-normal-1-Server.log",
                     self.killed(kept=HALTED), *WHOLE, signed=[self.line(0)])

    def test_fewer_outputs_than_cases_that_it_finished_refuse(self):
        self.refused("20261220_040000.*1 outputs of its worlds.*2 cases", *WHOLE, self.killed(worlds=[ENDED]),
                     signed=[self.line(4)])

    def test_one_that_was_killed_before_its_first_world_takes_another_evidence(self):
        run = self.killed(played=0, worlds=[])
        self.refused("no signed line for 20261220_040000.*no world of it left an output", *WHOLE, run)
        self.goes_on(*WHOLE, run, signed=[self.line(4, proof=note())])

    def test_without_its_source_there_was_no_world_and_it_is_only_named(self):
        """The runner writes it before anything else. A folder that holds more, or whose time holds a world, had one."""
        def source(text):
            def change(realm):
                path = folder(realm, 4) / "source.json"
                path.unlink()
                if text is not None:
                    path.write_text(text, encoding="utf-8")
            return change
        for text in (None, "", "{", '{"kind": "dojo-sota-sou'):
            with self.subTest(text=text):
                self.goes_on(*WHOLE, self.killed(played=0, worlds=[]), change=source(text))
                self.assertRegex(self.rests, "20261220_040000-sota-0+4.*before its first world")
                for run in (self.killed(played=1, worlds=[]), self.killed(played=0, worlds=[ENDED])):
                    self.refused("20261220_040000-sota-0+4 can't be read", *WHOLE, run, change=source(text),
                                 signed=[self.line(4, proof=note())])
        self.refused("20261220_040000-sota-0+4 can't be read", *WHOLE, self.killed(played=0, worlds=[]),
                     change=source('{"source": 1, "source": 2}'))

    def test_its_worlds_are_looked_for_where_the_build_s_other_runs_beside_it_were(self):
        """Without a report it names no realm. With none beside it, that is the sets' own."""
        self.strand(*WHOLE)
        checks, approvals = records.part("strand"), records.part("approvals")

        def reasons(realm, home):
            files = approvals.Files()
            found = checks.check(files, [self.realm.runs, realm.runs], SOURCE, home, self.finished)
            return "\n".join(found.bad), found.needs
        there = records.Realm(self.root / "there")
        there.strand(5, PROBE)
        run = there.strand(6, FULL, killed=True, played=2, worlds=[ENDED, ENDED, CRASHED])
        bad, needs = reasons(there, self.realm.logs)
        self.assertRegex(bad, f"{run.name}: .*all four")
        self.assertIn("crash", {key[0] for key in needs})
        for home, words in ((self.realm.logs, "0 outputs of its worlds"), (None, "nobody knows its realm")):
            alone = records.Realm(self.root / f"alone-{home is None}")
            run = alone.strand(6, FULL, killed=True, played=2)
            self.assertRegex(reasons(alone, home)[0], f"{run.name}.*{words}")


class SelfTest(StrandCase):
    """A report is checked against itself, and one that can't be read is this build's until a record names another."""

    def report(self, hour, *runs):
        """This run's report, which goes on as it is, also written once more."""
        self.goes_on(*runs)
        text = (folder(self.realm, hour) / "report.json").read_text(encoding="utf-8")
        self.goes_on(*runs[:hour], (text, {}), *runs[hour + 1:])
        return json.loads(text)

    def test_a_report_that_contradicts_itself_refuses(self):
        whole = self.report(3, *WHOLE)
        cases = whole["cases"]
        for name, more in {
                "no case": dict(cases=[]), "two missing": dict(cases=cases[:5]),
                "one twice": dict(cases=[*cases, cases[0]]), "another order": dict(cases=cases[::-1]),
                "planned less": dict(planned=whole["planned"][:-1], cases=cases[:-1]),
                "matches": dict(matches=4), "a flag": dict(led=False),
                "a case that failed": dict(cases=[dict(cases[0], ok=False), *cases[1:]]),
                "a case of another build": dict(cases=[dict(cases[0], source=OTHER), *cases[1:]]),
                "another folder": dict(out="F:\\runs\\20261220_020000-sota-00000002"), "format": dict(format=2),
                "series skipped": dict(series=dict(skipped=True)), "cost skipped": dict(pmon=dict(skipped=True)),
                "no series": dict(series=None), "stopped": dict(stopped=None), "source": dict(source=AGAIN)}.items():
            with self.subTest(name=name):
                self.refused("20261220_030000", *WHOLE[:3], (json.dumps(dict(whole, **more)), {}))

    def test_the_folder_s_own_name_is_read_from_a_windows_path(self):
        out = "F:\\azerothcore\\dojo-data\\runs\\20261220_030000-sota-00000003"
        self.goes_on(*WHOLE[:3], (FULL, dict(out=out)))
        self.refused("20261220_030000", *WHOLE[:3], (FULL, dict(out=out + "x")))

    def test_a_report_without_a_field_or_with_a_wrong_one_refuses_and_nothing_can_sign_it(self):
        whole = self.report(4, *WHOLE, FULL)
        revisions = whole["source"]["revisions"]

        def source(**more):
            return dict(source=dict(whole["source"], revisions=dict(revisions, **more)))
        damaged = ["{", "[]", "null", "{}"]
        damaged += [{k: v for k, v in whole.items() if k != gone} for gone in whole]
        damaged += [dict(whole, **more) for more in (
            dict(kind="dojo-brc-sets"), dict(source={}), dict(source=dict(revisions={})), dict(cases=None),
            dict(cases=[{}]), dict(cases=["x"]), dict(size="15"), dict(matches=None), dict(matches=True),
            source(source=BUILD + "-dirty"), source(playerbots=None), dict(source=dict(revisions=BUILD)),
            dict(source=dict(whole["source"], revisions={k: v for k, v in revisions.items() if k != "dungeonclear"})),
            dict(source=dict(whole["source"], worldserver_sha256=None)), dict(preflight=None),
            dict(preflight=dict(layout=None)))]
        damaged += [dict(whole, cases=[dict(whole["cases"][0], **{what: None}), *whole["cases"][1:]])
                    for what in ("ok", "plumbing_problems", "behavior_problems", "name", "source")]
        damaged += [dict(whole, **{flag: 1}) for flag in ("ok", "stopped", "negative", "ab_baseline", "probe",
                                                          "switch_off", "led")]
        for text in damaged:
            text = text if isinstance(text, str) else json.dumps(text)
            with self.subTest(text=text[:200]):
                self.refused("strand: 20261220_040000-sota-0+4 can't be read", *WHOLE, (text, {}), signed=[plumbing(4)])

    def test_a_run_whose_build_is_not_wholly_known_refuses(self):
        """Its report agrees with its cases and its source.json, and they name the judged source and core."""
        revisions = SOURCE["revisions"]
        for name, source in dict(
                dirty=dict(SOURCE, revisions=dict(revisions, dungeonclear="3" * 40 + "-dirty")),
                without=dict(SOURCE, revisions={k: v for k, v in revisions.items() if k != "dungeonclear"}),
                more=dict(SOURCE, revisions=dict(revisions, x="3" * 40)),
                binary=dict(SOURCE, worldserver_sha256="4" * 63)).items():
            with self.subTest(name=name):
                self.refused("strand: 20261220_040000-sota-0+4 can't be read.*no clean commits", *WHOLE,
                             (FULL, dict(source=source)))

    def test_a_key_that_is_there_twice_refuses(self):
        def twice(realm):
            path = folder(realm, 3) / "report.json"
            path.write_text(path.read_text(encoding="utf-8").replace("{", '{"ok": false, ', 1), encoding="utf-8")
        self.refused("20261220_030000.*can't be read", *WHOLE, change=twice)

    def test_a_report_of_another_build_than_its_run_began_with_refuses(self):
        def change(realm):
            (folder(realm, 3) / "source.json").write_text(
                json.dumps(dict(kind="dojo-sota-source", source=AGAIN)), encoding="utf-8")
        self.refused("20261220_030000.*source.json names another build", *WHOLE, change=change)

    def test_a_run_nobody_can_read_is_another_build_s_only_by_a_record_in_its_folder(self):
        """`source.json` is there from the start, so a killed run has it (#889)."""
        def records_of(report, source):
            def change(realm):
                run = folder(realm, 4)
                for name, text in (("report.json", report), ("source.json", source)):
                    (run / name).unlink()
                    if text is not None:
                        (run / name).write_text(text, encoding="utf-8")
            return change

        def record(source):
            return json.dumps(dict(kind="dojo-sota-source", source=source))
        for report, source, on in ((None, record(OTHER), True), ("{", record(OTHER), True), (record(OTHER), None, True),
                                   ("{", record(SOURCE), False), ("{", record(AGAIN), False), (None, None, False),
                                   ("{", "{", False), (record(OTHER), record(SOURCE), False),
                                   (record(SOURCE), record(OTHER), False),
                                   (None, record(dict(revisions=dict(source="c" * 40 + "-dirty"))), False),
                                   (None, record(dict(revisions=dict(source=None))), False), (None, record({}), False),
                                   (None, "[]", False)):
            with self.subTest(report=report, source=source):
                reasons = self.strand(*WHOLE, FULL, change=records_of(report, source))
                self.assertEqual(reasons == [], on, reasons)
                if on:
                    self.assertEqual("and its report.json is unreadable" in self.rests, report == "{")
                else:
                    self.assertRegex(" ".join(reasons), "strand: 20261220_040000-sota-0+4 can't be read")


if __name__ == "__main__":
    unittest.main()
