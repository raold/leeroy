"""`realm brc-stim`: the Blackrock Caverns gate's in-world stimuli (brc-dojo-gate S1-S4) on a stopped dojo realm with
mod-leeroy off: wipe, a quick kill of each boss, the puppy and restart-prep, then the worldserver restarted and the
restart in the instance restart-prep left the fixture in; G8, G9 and C8 judged from their lines."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from instance_lines import boot_log
from leeroy_dojo.realm import brc, brc_stim, stim
from leeroy_dojo.realm.layout import LayoutError
from test_realm import running_worlds
from test_tott_stim import stage_world

INSTANCE = 41
LINES = {
    "wipe": ["dojo_brc_stim name=wipe obsidius_attackable=1 engaged=1 forced=1"],
    "restart": ["dojo_brc_stim name=restart obsidius_attackable=1 engaged=1 forced=0"],
    "puppy": ["dojo_brc_stim name=puppy beauty_out=1 pulls=2"],
    "restart-prep": [],
    **{f"quickkill {b}": [f"dojo_brc_stim name=quickkill boss={b} auras_left=0"] for b in brc.BOSSES},
}


class FakeNative:
    """`dojo brc` as the native stimulus answers it: each logs in, then ends done with its lines and facts."""

    def __init__(self, lines=None, refuse=(), fail=(), never_done=(), cleanup_failed=(), facts=None, abort_polls=0,
                 abort_end="done", notes=(), fail_lines=()):
        self.lines = LINES if lines is None else lines
        self.notes = dict(notes)
        self.fail_lines = dict(fail_lines)  # the line a stimulus writes beside its failure
        self.refuse, self.fail = dict(refuse), dict(fail)
        self.never_done, self.cleanup_failed = set(never_done), set(cleanup_failed)
        self.facts = {"restart-prep": {"instance": INSTANCE}} if facts is None else facts
        self.sent = []
        self.entered = []  # (name, argument, instance) of each stimulus since the last boot's logs were kept
        self.trial = None
        self.aborted = False
        self.abort_polls, self.abort_left, self.abort_end = abort_polls, 0, abort_end

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo brc start "):
            key = words[3] if words[3] == "restart" else " ".join([words[3]] + words[5:])
            if key in self.refuse:
                return f"dojo brc: {self.refuse[key]}"
            arg = words[5] if words[5:] else None
            facts = self.facts.get(key, {} if key == "restart-prep" else
                                   {"instance": int(arg) if key == "restart" else len(self.entered) + 1})
            self.trial = dict(key=key, name=words[3], token=words[4], polls=0, facts=facts)
            self.entered.append((words[3], arg, facts.get("instance", 0)))
            self.aborted = False
            return "dojo brc: started"
        if text == "dojo brc abort":
            self.aborted = True
            self.abort_left = self.abort_polls
            return "dojo brc: cleanup requested"
        if text == "dojo brc status":
            return "dojo-brc " + json.dumps(self.status())
        return ""

    def status(self):
        t = self.trial
        t["polls"] += 1
        key = t["key"]
        out = dict(kind="dojo-brc", format=1, stimulus=t["name"], token=t["token"], state="pull", failure="", notes=[],
                   lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
        if self.aborted:
            if self.abort_left > 0:
                self.abort_left -= 1
                return out | dict(state="cleanup", failure="aborted")
            if self.abort_end == "cleanup_failed":
                return out | dict(state="cleanup_failed", failure="aborted; human_cleanup_failed")
            return out | dict(state="done", failure="aborted", cleanup=True)
        if t["polls"] == 1 or key in self.never_done:
            return out | dict(state="login" if t["polls"] == 1 else "pull")
        if key in self.cleanup_failed:
            return out | dict(state="cleanup_failed", failure="x; human_cleanup_failed",
                              lines=self.fail_lines.get(key, []))
        return out | dict(state="done", failure=self.fail.get(key, ""), cleanup=True, facts=t["facts"],
                          notes=self.notes.get(key, []),
                          lines=self.fail_lines.get(key, []) if key in self.fail else self.lines[key])


def ticking(step):
    now = [0.0]

    def read():
        now[0] += step
        return now[0]
    return read


class RunHarness(unittest.TestCase):
    """The runner on a stopped realm that only exists here; test_stim_options.py runs on it too."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ("build", "data", "logs", "configs/modules", "source"):
            (root / name).mkdir(parents=True)
        # The trace check fails closed: the realm's configs exist, untraced.
        (root / "configs/worldserver.conf").write_text("", encoding="utf-8")
        (root / "configs/modules/playerbots.conf").write_text("Playerbots.Enabled = 1\n", encoding="utf-8")
        (root / "build/dojo-configure.json").write_text(json.dumps(dict(offline_acceptance=True)), encoding="utf-8")
        self.leeroy = root / "configs/modules/mod_leeroy.conf"
        self.leeroy.write_text("Leeroy.Enable = 0\nLeeroy.GuildId = 0\nLeeroy.HumanGuid = 0\n", encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay="brc-foundation", roots=dict(build=str(root / "build"),
                                      source=str(root / "source")), configs=root / "configs", data=root / "data",
                                      logs=root / "logs", run_dir=root / "run", server=SimpleNamespace(root_cnf="x"))
        self.running = False
        self.native = FakeNative()
        self.calls, self.world_rows = [], dict(creature="1")
        self.rows_read = []  # each reading before a boot: whether the world was up, and the boots before it
        self.live = []  # the live realm's answers to each presence check, in order; None (empty) once they run out
        patches = dict(
            running=patch.object(brc_stim.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(brc_stim.world, "preflight", return_value={"ok": True}),
            identity=patch.object(brc_stim.mysql, "verify_identity"),
            client=patch.object(brc_stim.mysql, "Client"),
            source=patch.object(stim.basis, "read", side_effect=lambda _: (
                dict(revisions=dict(source="b" * 40), judge="c" * 40), dict(self.world_rows))),
            merges=patch.object(stim.basis, "merges", side_effect=lambda build, judge: [
                dict(number=None, commit="e" * 40, title=f"{build[0]}..{judge[0]}", sides="both")]),
            rows=patch.object(stim.basis, "rows", side_effect=self.rows),
            accounts=patch.object(brc_stim.offline, "_fixture_accounts"),
            fixture=patch.object(brc_stim.offline, "prepare_fixture", side_effect=self.prepare),
            logs=patch.object(brc_stim.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(brc_stim.presence, "owner_offline", side_effect=self.presence),
            start=patch.object(brc_stim.world, "start", side_effect=self.start),
            stop=patch.object(brc_stim.world, "stop", side_effect=self.stop),
            ra=patch.object(brc_stim.world, "ra", side_effect=self.ra),
            sleep=patch.object(brc_stim.time, "sleep"))
        self.mocks = {k: v.start() for k, v in patches.items()}
        self.addCleanup(patch.stopall)
        stage_world(self.layout, ("blackrock-caverns", "blackrock-caverns-creatures"), brc_stim.DUNGEON.hits)

    def rows(self, layout):
        self.rows_read.append((self.running, self.calls.count(("start",))))
        return dict(self.world_rows)

    def prepare(self, layout, log=print, trace_ok=False):
        self.assertFalse(trace_ok, "a gate's stimuli never pass the trace opt-in to the fixture's boot")
        self.calls.append(("prepare", self.running))
        return dict(guild=3, owner=9), "d" * 64

    def start(self, layout, log=print, trace_ok=False):
        self.assertFalse(trace_ok, "a gate's stimuli never opt in to world.start's trace refusal")
        self.calls.append(("start",))
        self.running = True

    def presence(self, layout, log=print, label="A/B"):
        self.calls.append(("presence", self.running))
        return self.live.pop(0) if self.live else None

    def keep_logs(self, layout, out, started_at):
        self.calls.append(("logs", Path(out).name, self.running, started_at))
        self.assertTrue(Path(out).is_dir())
        entered, self.native.entered = self.native.entered, []
        if (lines := self.server_log(Path(out).name, entered)) is not None:
            (Path(out) / "Server.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return {"Server.log": Path(out).name}

    def server_log(self, session, entered):
        """The boot's log, None for a boot that left none."""
        return boot_log("brc", entered)

    def stop(self, layout, log=print):
        self.calls.append(("stop", len(self.native.sent)))
        self.running = False

    def ra(self, layout):
        native = self.native

        class Ctx:
            def __enter__(self_inner):
                self.calls.append(("ra", self.running))
                return native

            def __exit__(self_inner, *exc):
                return False
        return Ctx()

    def report(self):
        report = brc_stim.run(self.layout, log=lambda _: None)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t.split()[3:4] + t.split()[5:] for t in self.native.sent if t.startswith("dojo brc start ")]


class RunTest(RunHarness):
    def test_runs_every_stimulus_and_judges_g8_g9_and_c8(self):
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.starts(), [["wipe"]] + [["quickkill", b] for b in brc.BOSSES] +
                         [["puppy"], ["restart-prep"], ["restart", str(INSTANCE)]])
        self.assertEqual([(g["name"], g["verdict"]) for g in report["gates"]],
                         [("G8", "pass"), ("G9", "pass"), ("C8", "pass")])
        self.assertIn("G10", report["scope"])
        self.assertEqual(report["hits"], {str(s): "blackrock-caverns-creatures.sql" for s in brc_stim.DUNGEON.hits})
        self.assertTrue(report["stopped"])

    def test_the_world_restarts_between_restart_prep_and_restart(self):
        self.report()
        kinds = [c[0] for c in self.calls]
        self.assertEqual(kinds, ["presence", "prepare", "start", "ra", "stop", "logs",
                                 "presence", "start", "ra", "stop", "logs"])
        prep = next(i for i, t in enumerate(self.native.sent) if t.startswith("dojo brc start restart-prep "))
        restart = next(i for i, t in enumerate(self.native.sent) if t.startswith("dojo brc start restart "))
        stopped_at = self.calls[4][1]
        self.assertLess(prep, stopped_at)
        self.assertLessEqual(stopped_at, restart)

    def test_the_report_names_the_judge_and_the_rows_read_before_each_boot(self):
        report = self.report()
        self.assertEqual((report["source"]["judge"], report["rows"]), ("c" * 40, self.world_rows))
        self.assertEqual([merge["title"] for merge in report["merges"]], ["b..c"])
        self.assertEqual((self.rows_read, self.calls.count(("start",))), ([(False, 0), (False, 1)], 2))

    def test_the_merges_a_person_reads_are_told_at_the_start(self):
        said = []
        brc_stim.run(self.layout, log=said.append)
        self.assertEqual(["eeeeeeee b..c (both)" in line for line in said if "eeeeeeee" in line], [True])

    def test_no_world_boots_on_rows_that_changed_under_the_stimuli(self):
        self.mocks["rows"].side_effect = [dict(self.world_rows), dict(self.world_rows, creature="9")]
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("changed since the run began: creature", report["error"])
        self.assertEqual(len([c for c in self.calls if c[0] == "start"]), 1)

    def test_a_checkout_that_may_not_judge_this_build_changes_nothing(self):
        self.mocks["source"].side_effect = LayoutError("modules/ changed")
        with self.assertRaisesRegex(LayoutError, "modules/ changed"):
            brc_stim.run(self.layout, log=lambda _: None)
        self.assertEqual([c for c in self.calls if c[0] != "presence"], [])
        self.assertFalse((self.layout.data / "runs").exists())

    def test_each_token_is_its_own_and_fits_the_native_rule(self):
        self.report()
        tokens = [t.split()[4] for t in self.native.sent if t.startswith("dojo brc start ")]
        self.assertEqual(len(set(tokens)), len(tokens))
        for token in tokens:
            self.assertRegex(token, r"^[a-z0-9-]{1,64}$")

    def test_refused_with_mod_leeroy_on_or_under_its_overlay_before_any_change(self):
        for overlay, text in (("brc-foundation", "Leeroy.Enable = 1\n"), ("brc-foundation", "Leeroy.Enable = yes\n"),
                              ("brc-foundation", ""), ("brc-foundation-stim", "Leeroy.Enable = 0\n")):
            with self.subTest(overlay=overlay, text=text):
                self.leeroy.write_text(text, encoding="utf-8")
                self.layout.rules_overlay = overlay
                with self.assertRaises(LayoutError):
                    brc_stim.run(self.layout, log=lambda _: None)
                self.assertEqual(self.calls, [])
        self.leeroy.write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        self.layout.rules_overlay = None
        self.assertTrue(self.report()["ok"])

    def test_refused_on_a_running_world_or_without_the_offline_build(self):
        self.running = True
        for refusal in running_worlds(self.layout):
            with self.subTest(refusal), self.assertRaisesRegex(brc_stim.world.WorldError, refusal):
                brc_stim.run(self.layout, log=lambda _: None)
        self.running = False
        (Path(self.layout.roots["build"]) / "dojo-configure.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(LayoutError):
            brc_stim.run(self.layout, log=lambda _: None)
        self.assertEqual(self.calls, [])

    def test_refused_while_a_stimulus_folder_is_named_ahead_of_the_clock(self):
        """Review of #807, N1: the clock was ahead for the whole of that run. A new run would come before it by its
        name, and the sets would go on with the older one."""
        runs = self.layout.data / "runs"
        ahead = "20261222_130000-brc-stim-ahead"
        for name in (ahead, "20261222_110000-brc-stim-before", "20261222_130000-tott-stim-other",
                     "20261222_140000-brc-sets-other"):  # no stimulus: the clock may be behind it
            (runs / name).mkdir(parents=True)
        with patch.object(brc_stim.time, "strftime", lambda fmt, *args: "20261222_120000"):
            with self.assertRaisesRegex(LayoutError, f"{ahead} is named ahead of this PC's clock .20261222_120000."):
                brc_stim.run(self.layout, log=lambda _: None)
            self.assertEqual((self.calls, len(list(runs.iterdir()))), ([], 4))
        with patch.object(brc_stim.time, "strftime", lambda fmt, *args: "20261222_130001"):
            self.assertTrue(self.report()["ok"])

    def test_refused_while_a_stimulus_folder_has_no_date_in_front(self):
        """Review of the unread lines, m4: the clock never passes such a name, so the refusal says what helps."""
        for name in ("backup-brc-stim-x", "old-20261222_110000-brc-stim-x"):
            with self.subTest(name=name):
                folder = self.layout.data / "runs" / name
                folder.mkdir(parents=True)
                with self.assertRaises(LayoutError) as refused:
                    brc_stim.run(self.layout, log=lambda _: None)
                self.assertRegex(str(refused.exception), f"{name} begins with no date.*give it back its old name")
                for other in ("clock", "out of runs"):  # its failing lines would go with it
                    self.assertNotIn(other, str(refused.exception))
                self.assertEqual(self.calls, [])
                folder.rmdir()

    def test_a_gate_that_fails_fails_the_run(self):
        wipe = "dojo_brc_stim name=wipe obsidius_attackable=1 engaged=0 forced=1"
        self.native = FakeNative(lines=LINES | {"wipe": [wipe]})
        report = self.report()
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}, {"G8": "fail", "G9": "pass", "C8": "pass"})
        self.assertFalse(report["ok"])
        self.assertNotIn("error", report)
        self.assertEqual(len(report["stimuli"]), 9)

    def test_the_live_realm_is_asked_before_each_boot_and_a_player_there_stops_it(self):
        self.report()
        self.assertEqual([c for c in self.calls if c[0] == "presence"], [("presence", False), ("presence", False)])
        boots = [i for i, c in enumerate(self.calls) if c[0] == "start"]
        self.assertEqual([self.calls[i - 1][0] for i in boots], ["prepare", "presence"])

        self.calls.clear()
        self.live = ["owner online"]
        with self.assertRaises(brc_stim.world.WorldError):
            brc_stim.run(self.layout, log=lambda _: None)
        self.assertEqual([c[0] for c in self.calls], ["presence"])  # refused before any change

        self.calls.clear()
        self.native = FakeNative()
        self.live = [None, "owner online"]
        report = self.report()
        self.assertIn("owner online", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual([s[0] for s in self.starts()][-1], "restart-prep")
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G8"], "no data")
        self.assertTrue(report["stopped"])
        self.assertEqual(list(report["native_logs"]), ["before-restart"])

    def test_a_run_killed_at_any_time_leaves_its_build_and_every_stimulus_it_began(self):
        """PM, 2026-12-24: a failing line of a run that never wrote its report counts too, and the stimulus under way is
        named, without what it has not reported yet. report.json itself comes only at the end, since the machine's guard
        takes it for the end of the run."""
        left, command = [], self.native.command

        def asked(text):
            if text.startswith("dojo brc start "):
                [folder] = (self.layout.data / "runs").iterdir()
                self.assertFalse((folder / "report.json").exists())
                left.append(json.loads((folder / "progress.json").read_text(encoding="utf-8")))
            return command(text)
        self.native.command = asked
        report = self.report()
        self.assertEqual(len(left), 9)
        for finished, progress in enumerate(left):
            began = [*report["stimuli"][:finished], dict(report["stimuli"][finished], observation=None)]
            self.assertEqual(progress, dict(kind="dojo-brc-stim", source=report["source"], rows=report["rows"],
                                            stimuli=began))

    def test_a_run_killed_as_its_world_stops_leaves_its_last_stimulus_too(self):
        """Its cleanup unproved or its deadline past, a stimulus ends the run at once: what it reported is kept before
        the world is stopped, which takes a while."""
        line = "dojo_brc_stim name=wipe obsidius_attackable=0 engaged=0 forced=0"
        self.native = FakeNative(cleanup_failed=("wipe",), fail_lines={"wipe": [line]})
        left = []

        def stop(layout, log=print):
            [folder] = (self.layout.data / "runs").iterdir()
            left.append(json.loads((folder / "progress.json").read_text(encoding="utf-8")))
            self.running = False
        self.mocks["stop"].side_effect = stop
        self.assertIn("cleanup is unproved", self.report()["error"])
        self.assertEqual([case["observation"]["lines"] for case in left[0]["stimuli"]], [[line]])

    def test_a_run_killed_as_it_keeps_its_progress_leaves_what_it_had_kept_before(self):
        """The file is written beside the last one and then put in its place, never into it."""
        write, saves = stim.Path.write_text, []

        def killed(path, text, *args, **kw):
            if not path.name.startswith("progress.json"):
                return write(path, text, *args, **kw)
            saves.append(path.name)
            if len(saves) < 5:  # the build, then each stimulus as it begins and as it ends
                return write(path, text, *args, **kw)
            write(path, text[:len(text) // 2], *args, **kw)
            raise KeyboardInterrupt
        with patch.object(stim.Path, "write_text", killed), self.assertRaises(KeyboardInterrupt):
            self.report()
        [folder] = (self.layout.data / "runs").iterdir()
        kept = json.loads((folder / "progress.json").read_text(encoding="utf-8"))
        self.assertEqual([(case["name"], case["observation"] is None) for case in kept["stimuli"]],
                         [("wipe", False), ("quickkill", True)])

    def test_its_progress_is_on_the_disk_before_it_takes_the_last_one_s_place(self):
        """PM, 2026-12-25: so that a power loss leaves one of the two whole."""
        sync, replace, order = os.fsync, stim.Path.replace, []

        def synced(handle):
            [written] = (self.layout.data / "runs").glob("*/progress.json.tmp")
            order.append(("on the disk", json.loads(written.read_text(encoding="utf-8"))))
            sync(handle)

        def placed(path, target):
            order.append(("in its place", json.loads(path.read_text(encoding="utf-8"))))
            return replace(path, target)
        with patch.object(os, "fsync", synced), patch.object(stim.Path, "replace", placed):
            report = self.report()
        self.assertEqual([step for step, _ in order], ["on the disk", "in its place"] * (len(order) // 2))
        self.assertEqual([kept for _, kept in order[::2]], [kept for _, kept in order[1::2]])
        self.assertEqual(order[-1][1]["stimuli"], report["stimuli"])

    def test_a_progress_file_that_cannot_be_written_stops_no_run(self):
        with patch.object(stim.Path, "replace", side_effect=PermissionError("another process reads it")) as refused:
            self.assertTrue(self.report()["ok"])
        self.assertTrue(refused.called)

    def test_each_session_keeps_its_own_native_logs_before_the_next_boot(self):
        report = self.report()
        logs = [c for c in self.calls if c[0] == "logs"]
        self.assertEqual([(c[1], c[2]) for c in logs], [("before-restart", False), ("after-restart", False)])
        first_logs, second_boot = self.calls.index(logs[0]), [c[0] for c in self.calls].index("start", 3)
        self.assertLess(first_logs, second_boot)  # the second boot overwrites Server.log
        self.assertLessEqual(logs[0][3], logs[1][3])
        self.assertEqual(report["native_logs"], {"before-restart": {"Server.log": "before-restart"},
                                                 "after-restart": {"Server.log": "after-restart"}})
        for name in ("before-restart", "after-restart"):
            self.assertTrue((Path(report["out"]) / name).is_dir())

    def test_a_stimulus_that_fails_in_world_is_kept_and_the_others_still_run(self):
        self.native = FakeNative(fail={"quickkill corla": "quickkill_no_pull"})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual(len(report["stimuli"]), 9)
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G9"], "no data")
        self.assertNotIn("error", report)

    def test_the_line_a_failed_stimulus_wrote_is_judged(self):
        """Rule B (PM, 2026-12-24): Obsidius never coming back after his wipe is G8's fail, not a missing reading."""
        self.native = FakeNative(fail={"wipe": "obsidius_not_back"}, fail_lines={
            "wipe": ["dojo_brc_stim name=wipe obsidius_attackable=0 engaged=0 forced=0"]})
        report = self.report()
        self.assertFalse(report["ok"])
        g8 = next(g for g in report["gates"] if g["name"] == "G8")
        self.assertEqual(g8["verdict"], "fail")
        self.assertIn("wipe: attackable and engaged in 0/1", g8["detail"])

    def test_a_restart_prep_that_failed_is_never_restarted_into(self):
        self.native = FakeNative(fail={"restart-prep": "prep_unclean"})  # its facts still name instance 41
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("prep_unclean", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual([s[0] for s in self.starts()][-1], "restart-prep")
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G8"], "no data")

    def test_a_restart_prep_without_its_instance_stops_before_the_restart(self):
        for facts in ({}, {"restart-prep": {"instance": 0}}, {"restart-prep": {"instance": "41"}}):
            with self.subTest(facts=facts):
                self.calls.clear()
                self.native = FakeNative(facts=facts)
                report = self.report()
                self.assertFalse(report["ok"])
                self.assertIn("instance", report["error"])
                self.assertEqual([s[0] for s in self.starts()][-1], "restart-prep")
                self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G8"], "no data")

    def test_a_refused_start_or_a_failed_cleanup_stops_the_run(self):
        for native in (FakeNative(refuse={"puppy": "fixture_busy"}), FakeNative(cleanup_failed={"quickkill karsh"})):
            with self.subTest():
                self.native = native
                report = self.report()
                self.assertFalse(report["ok"])
                self.assertIn("error", report)
                self.assertTrue(report["stopped"])

    def test_a_stimulus_past_its_deadline_is_aborted_and_waited_for(self):
        self.native = FakeNative(never_done={"wipe"}, abort_polls=2)
        with patch.object(brc_stim.time, "monotonic", side_effect=ticking(5.0)):
            report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("dojo brc abort", self.native.sent)
        self.assertIn("deadline", report["error"])
        self.assertEqual(report["stimuli"][0]["observation"]["state"], "done")

    def test_an_abort_whose_cleanup_fails_is_reported(self):
        self.native = FakeNative(never_done={"wipe"}, abort_end="cleanup_failed")
        with patch.object(brc_stim.time, "monotonic", side_effect=ticking(5.0)):
            report = self.report()
        self.assertIn("cleanup", report["error"])

    def test_a_clock_that_never_moves_still_ends_every_poll_loop(self):
        self.native = FakeNative(never_done={"wipe"}, abort_polls=10 ** 6)
        with patch.object(brc_stim.time, "monotonic", return_value=0.0):
            report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("error", report)

    def test_the_receipt_is_written_whatever_the_teardown_raises(self):
        planned = self.stop

        def teardown_breaks(layout, log=print):
            if any(c[0] == "stop" for c in self.calls):
                raise RuntimeError("stop broke")
            planned(layout, log)
        self.mocks["stop"].side_effect = teardown_breaks
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("shutdown_error", report)
        self.assertEqual(len(report["stimuli"]), 9)

    def test_a_note_alone_does_not_fail_a_clean_run_but_a_lost_log_copy_does(self):
        self.native = FakeNative(notes={"wipe": ["obsidius_not_back"], "puppy": ["unbound_old_instance"]})
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["stimuli"][0]["observation"]["notes"], ["obsidius_not_back"])
        self.mocks["logs"].side_effect = OSError("copy failed")
        self.assertFalse(self.report()["ok"])


class CliTest(unittest.TestCase):
    def test_realm_brc_stim_runs_the_stimuli_and_exits_on_their_verdict(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            with self.subTest(ok=ok), patch.object(brc_stim, "run", return_value={"ok": ok, "out": "x"}) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "brc-stim"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(brc_stim, "run", side_effect=LayoutError("mod-leeroy on")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "brc-stim"]), 1)



class DeadlineTest(unittest.TestCase):
    def test_every_stimulus_keeps_the_table_s_one_deadline(self):
        self.assertEqual(brc_stim.DUNGEON.deadlines, ())
        for session in brc_stim.DUNGEON.sessions:
            for name, arg in session:
                self.assertEqual(stim.deadline_s(brc_stim.DUNGEON, name, arg), brc_stim.DUNGEON.deadline_s)

if __name__ == "__main__":
    unittest.main()
