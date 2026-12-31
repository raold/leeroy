"""`realm found`: the level 90 foundation's in-world stimuli on a stopped dojo realm, mod-leeroy off for the synthetic
guild's preparation, filled from its rows for the run, off again after; every stimulus in turn, F8's regear sent by
the fake mind while the native trial waits, and the lines and events judged (brc-dojo-gate 2b)."""

import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import conf, fakemind, found_run
from leeroy_dojo.realm.layout import LayoutError
from test_found import CHARTER, MEMBER, arena, equip, lift, regear, regen

GUILD, OWNER = 3, 9
LINES = {
    "regen": [regen(83), regen(84)],
    "equip": [equip(85, 0, 1, item=990085), equip(80, 1, 0, item=990085)],
    "regear": [regear(guid=MEMBER)],
    "arena": [arena(level, 9, kind=kind) for kind in (2, 3, 5) for level in (80, 85)],
    "lift": [lift()],
    "charter": CHARTER,
}
JOB = {"type": "job", "id": "dojo-found-0123456789abcdef", "kind": "gear_up", "state": "done", "guids": [],
       "skipped": [{"guid": MEMBER, "reason": "above_80"}]}


class FakeNative:
    """`dojo found` as the native trial answers it: each stimulus logs in, then ends done with its lines; the regear
    waits at ready until it is finished."""

    def __init__(self, lines=None, refuse=(), fail=(), never_done=(), cleanup_failed=(), keep_lines=(),
                 human_left_online=(), finish_reply="dojo found: finishing", abort_polls=0,
                 abort_end="done"):
        self.lines = LINES if lines is None else lines
        self.refuse, self.fail = dict(refuse), dict(fail)
        self.never_done, self.cleanup_failed = set(never_done), set(cleanup_failed)
        self.keep_lines, self.human_left_online = set(keep_lines), set(human_left_online)
        self.finish_reply = finish_reply
        self.human_online = False
        self.sent = []
        self.trial = None
        self.aborted = False
        self.abort_polls, self.abort_left, self.abort_end = abort_polls, 0, abort_end

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo found start "):
            name, token = words[3], words[4]
            if name in self.refuse:
                return f"dojo found: {self.refuse[name]}"
            if self.trial and self.trial["name"] in self.human_left_online:
                self.human_online = True  # its human cleanup failed: EndHumanFixture left him connected
            if name == "regear" and self.human_online:
                return "dojo found: fixture_human_online"
            self.trial = dict(name=name, token=token, polls=0, finished=False)
            self.aborted = False
            return "dojo found: started"
        if text.startswith("dojo found finish "):
            t = self.trial
            if t and words[3] == t["token"] and t["name"] == "regear" and t["polls"] > 1 and not t["finished"]:
                t["finished"] = True
                return self.finish_reply
            return "dojo found: not_ready"
        if text == "dojo found abort":
            self.aborted = True
            self.abort_left = self.abort_polls
            return "dojo found: cleanup requested"
        if text == "dojo found status":
            return "dojo-found " + json.dumps(self.status())
        return ""

    def status(self):
        t = self.trial
        t["polls"] += 1
        name = t["name"]
        out = dict(kind="dojo-found", format=1, stimulus=name, token=t["token"], state="run", failure="", notes=[],
                   lines=[], guid=MEMBER if name == "regear" else 0, elapsed_ms=t["polls"] * 500, cleanup=False)
        if self.aborted:
            if self.abort_left > 0:
                self.abort_left -= 1
                return out | dict(state="cleanup", failure="aborted")
            if self.abort_end == "cleanup_failed":
                return out | dict(state="cleanup_failed", failure="aborted; bot_cleanup_failed")
            return out | dict(state="done", failure="aborted", cleanup=True)
        if t["polls"] == 1 or name in self.never_done:
            return out | dict(state="login" if t["polls"] == 1 else "run")
        if name == "regear" and not t["finished"]:
            return out | dict(state="ready")
        if name in self.cleanup_failed:
            return out | dict(state="cleanup_failed", failure="x; bot_cleanup_failed")
        return out | dict(state="done", failure=self.fail.get(name, ""), cleanup=True,
                          lines=[] if name in self.fail and name not in self.keep_lines else self.lines[name])


def ticking(step):
    """A monotonic clock that moves `step` seconds at each read."""
    now = [0.0]

    def read():
        now[0] += step
        return now[0]
    return read


class RunTest(unittest.TestCase):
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
        self.leeroy.write_text("Leeroy.Enable = 1\nLeeroy.GuildId = 3\nLeeroy.HumanGuid = 9\n"
                               "Leeroy.Bridge.Host = 127.0.0.1\nLeeroy.Bridge.Port = 13444\n"
                               "Leeroy.LevelFollow.Enable = 1\nLeeroy.LevelFollow.Maps = \"960,645\"\n"
                               "Leeroy.ArenaSignup.Enable = 1\n", encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay="brc-foundation-stim", roots=dict(build=str(root / "build"),
                                      source=str(root / "source")), configs=root / "configs", data=root / "data",
                                      logs=root / "logs", ports=dict(leeroy=13444), server=SimpleNamespace(root_cnf="x"))
        self.root = root
        self.running = False
        self.native = FakeNative()
        self.calls = []
        self.fill = {"Leeroy.Enable": "1", "Leeroy.GuildId": str(GUILD), "Leeroy.HumanGuid": str(OWNER)}
        self.regear_error = None
        patches = dict(
            running=patch.object(found_run.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(found_run.world, "preflight", return_value={"ok": True}),
            identity=patch.object(found_run.mysql, "verify_identity"),
            client=patch.object(found_run.mysql, "Client"),
            prov=patch.object(found_run.raids, "provenance", return_value=dict(revisions={})),
            accounts=patch.object(found_run.offline, "_fixture_accounts"),
            fixture=patch.object(found_run.offline, "prepare_fixture", side_effect=self.prepare),
            write=patch.object(found_run.provision, "write_configs", side_effect=self.write_configs),
            sql=patch.object(found_run.provision, "load_sql", side_effect=self.load_sql),
            logs=patch.object(found_run.offline, "retain_runtime_logs", return_value={}),
            mind=patch.object(found_run.fakemind, "regear", side_effect=self.regear),
            start=patch.object(found_run.world, "start", side_effect=self.start),
            stop=patch.object(found_run.world, "stop", side_effect=self.stop),
            ra=patch.object(found_run.world, "ra", side_effect=self.ra),
            sleep=patch.object(found_run.time, "sleep"))
        self.mocks = {k: v.start() for k, v in patches.items()}
        self.addCleanup(patch.stopall)

    def conf(self):
        return conf.parse(self.leeroy.read_text(encoding="utf-8"))

    def prepare(self, layout, log=print):
        self.calls.append(("prepare", self.conf()["Leeroy.Enable"], self.running))
        return dict(guild=GUILD, owner=OWNER), "d" * 64

    def write_configs(self, layout, manifest=None, only=None, log=print):
        self.calls.append(("provision", frozenset(only or ())))
        self.leeroy.write_text(conf.render(self.leeroy.read_text(encoding="utf-8"), self.fill), encoding="utf-8")

    def load_sql(self, layout, path, schema="world", log=print):
        self.calls.append(("sql", Path(path), schema))

    def regear(self, layout, guid, **kw):
        self.calls.append(("regear", guid, self.native.trial["name"], self.native.trial["finished"]))
        if self.regear_error:
            raise fakemind.FakeMindError(self.regear_error)
        return fakemind.Reply({"type": "hello", "features": ["regear"]}, {"ok": True}, [dict(JOB)])

    def start(self, layout, log=print):
        self.calls.append(("start", dict(self.conf())))
        self.running = True

    def stop(self, layout, log=print):
        self.calls.append(("stop",))
        self.sent_at_stop = len(self.native.sent)
        self.running = False

    def ra(self, layout):
        native = self.native

        class Ctx:
            def __enter__(self_inner):
                return native

            def __exit__(self_inner, *exc):
                return False
        return Ctx()

    def report(self):
        report = found_run.run(self.layout, log=lambda _: None)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t.split()[3:] for t in self.native.sent if t.startswith("dojo found start ")]

    def test_runs_each_stimulus_in_turn_and_judges_their_lines_and_the_regear_s_events(self):
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]},
                         dict.fromkeys(["F4", "F6", "F7", "F8", "F9", "F10"], "pass"))
        starts = self.starts()
        self.assertEqual([s[0] for s in starts], list(found_run.ORDER))
        self.assertEqual([s[2:] for s in starts], [["990085"] if s[0] == "equip" else [] for s in starts])
        tokens = [s[1] for s in starts]
        self.assertEqual(len(set(tokens)), len(tokens))
        self.assertTrue(all(re.fullmatch(r"[a-z0-9-]{1,64}", t) for t in tokens))
        self.assertEqual([s["name"] for s in report["stimuli"]], list(found_run.ORDER))
        self.assertTrue(all(s["observation"]["cleanup"] for s in report["stimuli"]))

    def test_the_regear_is_sent_while_the_trial_waits_then_finished(self):
        self.report()
        self.assertIn(("regear", MEMBER, "regear", False), self.calls)
        regear_token = next(s[1] for s in self.starts() if s[0] == "regear")
        self.assertEqual([t for t in self.native.sent if t.startswith("dojo found finish")],
                         [f"dojo found finish {regear_token}"])

    def test_mod_leeroy_is_off_to_prepare_filled_for_the_run_and_off_after(self):
        self.report()
        order = [c[0] for c in self.calls]
        self.assertEqual(order[:4], ["prepare", "provision", "sql", "start"])
        self.assertEqual(self.calls[0], ("prepare", "0", False))
        self.assertEqual(self.calls[1], ("provision", frozenset({"modules/mod_leeroy.conf"})))
        self.assertEqual(self.calls[2], ("sql", self.root / "source/dojo/sql/found_f6_item.sql", "world"))
        during = self.calls[3][1]
        self.assertEqual((during["Leeroy.Enable"], during["Leeroy.GuildId"], during["Leeroy.HumanGuid"]),
                         ("1", str(GUILD), str(OWNER)))
        after = self.conf()
        self.assertEqual((after["Leeroy.Enable"], after["Leeroy.GuildId"], after["Leeroy.HumanGuid"]), ("0", "0", "0"))
        self.assertFalse(self.running)

    def test_refused_before_any_change(self):
        before = self.leeroy.read_text(encoding="utf-8")
        for edit, error in ((lambda: setattr(self.layout, "rules_overlay", "brc-foundation"), LayoutError),
                            (lambda: setattr(self.layout, "rules_overlay", None), LayoutError),
                            (lambda: setattr(self, "running", True), found_run.world.WorldError),
                            (lambda: (self.root / "build/dojo-configure.json").write_text("{}", encoding="utf-8"),
                             LayoutError)):
            with self.subTest(edit=edit):
                self.setUp()
                before = self.leeroy.read_text(encoding="utf-8")
                edit()
                with self.assertRaises(error):
                    found_run.run(self.layout, log=lambda _: None)
                self.assertEqual(self.leeroy.read_text(encoding="utf-8"), before)
                self.mocks["fixture"].assert_not_called()
                self.mocks["start"].assert_not_called()

    def test_a_fill_that_does_not_name_the_prepared_guild_stops_before_the_world_starts(self):
        for fill in ({"Leeroy.GuildId": "4"}, {"Leeroy.HumanGuid": "10"}, {"Leeroy.Enable": "0"}):
            with self.subTest(fill=fill):
                self.setUp()
                self.fill.update(fill)
                report = self.report()
                self.assertFalse(report["ok"])
                self.assertIn("synthetic guild", report["error"])
                self.mocks["start"].assert_not_called()
                self.assertEqual(self.conf()["Leeroy.Enable"], "0")

    def test_mod_leeroy_s_follow_rule_and_arena_sign_up_must_be_on(self):
        for fill, words in (({"Leeroy.LevelFollow.Enable": "0"}, "LevelFollow"),
                            ({"Leeroy.ArenaSignup.Enable": "0"}, "ArenaSignup"),
                            ({"Leeroy.LevelFollow.Maps": "960"}, "645")):
            with self.subTest(fill=fill):
                self.setUp()
                self.fill.update(fill)
                report = self.report()
                self.assertFalse(report["ok"])
                self.assertIn("mod-leeroy's own rules on", report["error"])
                self.assertIn(words, report["error"])
                self.mocks["start"].assert_not_called()

    def test_a_stimulus_that_fails_in_world_is_kept_and_the_others_still_run(self):
        self.native = FakeNative(fail={"equip": "equip_no_slot"})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual([s[0] for s in self.starts()], list(found_run.ORDER))
        gates = {g["name"]: g["verdict"] for g in report["gates"]}
        self.assertEqual(gates["F6"], "no data")
        self.assertEqual({k for k, v in gates.items() if v == "pass"}, {"F4", "F7", "F8", "F9", "F10"})
        self.assertEqual(next(s for s in report["stimuli"] if s["name"] == "equip")["observation"]["failure"],
                         "equip_no_slot")

    def test_a_failure_note_or_an_unacknowledged_finish_fails_the_run_with_every_gate_passing(self):
        for native in (FakeNative(fail={"arena": "x; human_cleanup_failed"}, keep_lines={"arena"}),
                       FakeNative(finish_reply="dojo found: ")):
            with self.subTest(native=vars(native)):
                self.setUp()
                self.native = native
                report = self.report()
                self.assertEqual({g["verdict"] for g in report["gates"]}, {"pass"})
                self.assertFalse(report["ok"])

    def test_the_regear_runs_before_a_human_stimulus_can_leave_him_online(self):
        self.native = FakeNative(fail={"lift": "; human_cleanup_failed"}, keep_lines={"lift"},
                                 human_left_online={"lift"})
        report = self.report()
        self.assertEqual([s[0] for s in self.starts()], list(found_run.ORDER))
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["F8"], "pass")
        self.assertFalse(report["ok"])

    def test_a_refused_start_or_a_failed_cleanup_stops_the_run(self):
        for native, last in ((FakeNative(refuse={"arena": "fixture_busy"}), "arena"),
                             (FakeNative(cleanup_failed={"regear"}), "regear")):
            with self.subTest(last=last):
                self.setUp()
                self.native = native
                report = self.report()
                self.assertFalse(report["ok"])
                self.assertIn(last, report["error"])
                names = [s[0] for s in self.starts()]
                self.assertEqual(names[-1], last)
                self.assertEqual(names, list(found_run.ORDER[:found_run.ORDER.index(last) + 1]))
                self.assertFalse(self.running)
                self.assertEqual(self.conf()["Leeroy.Enable"], "0")

    def statuses(self, name):
        """`dojo found status` polls from the stimulus's start to its abort, and after the abort."""
        sent = self.native.sent
        start = next(i for i, t in enumerate(sent) if t.startswith(f"dojo found start {name} "))
        abort = sent.index("dojo found abort")
        return sent[start:abort].count("dojo found status"), sent[abort:].count("dojo found status")

    def test_a_stimulus_past_its_deadline_is_aborted(self):
        self.native = FakeNative(never_done={"lift"})
        with patch.object(found_run.time, "monotonic", side_effect=ticking(10.0)):
            report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("lift: the stimulus ran past its deadline", report["error"])
        before, _ = self.statuses("lift")
        self.assertLess(before, found_run.polls(found_run.STIMULUS_DEADLINE_S))   # ended by the clock
        self.assertFalse(self.running)

    def test_an_aborted_stimulus_is_waited_for_until_its_cleanup_is_done(self):
        self.native = FakeNative(never_done={"lift"}, abort_polls=3)
        with patch.object(found_run, "STIMULUS_DEADLINE_S", 2):
            report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], "lift: the stimulus ran past its deadline")
        sent = self.native.sent
        self.assertEqual(self.statuses("lift")[1], 4)   # three in cleanup, then done
        self.assertEqual(self.sent_at_stop, len(sent))   # the world stopped only after that
        lift = next(c for c in report["stimuli"] if c["name"] == "lift")
        self.assertEqual((lift["observation"]["state"], lift["observation"]["cleanup"]), ("done", True))

    def test_an_abort_whose_cleanup_never_ends_is_reported(self):
        self.native = FakeNative(never_done={"lift"}, abort_polls=10 ** 9)
        with patch.object(found_run.time, "monotonic", side_effect=ticking(10.0)):
            report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("lift: the stimulus ran past its deadline, and its cleanup did not end clean", report["error"])
        self.assertLess(self.statuses("lift")[1], found_run.polls(found_run.ABORT_WAIT_S))   # ended by the clock
        self.assertFalse(self.running)

    def test_an_abort_whose_cleanup_fails_is_reported(self):
        self.native = FakeNative(never_done={"lift"}, abort_end="cleanup_failed")
        with patch.object(found_run, "STIMULUS_DEADLINE_S", 2):
            report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("lift: the stimulus ran past its deadline, and its cleanup did not end clean", report["error"])
        self.assertEqual(self.statuses("lift")[1], 1)
        self.assertFalse(self.running)

    def test_a_clock_that_never_moves_still_ends_every_poll_loop(self):
        self.native = FakeNative(never_done={"lift"}, abort_polls=10 ** 9)
        with patch.object(found_run, "STIMULUS_DEADLINE_S", 2), patch.object(found_run, "ABORT_WAIT_S", 2), \
                patch.object(found_run.time, "monotonic", return_value=0.0):
            report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("lift: the stimulus ran past its deadline, and its cleanup did not end clean", report["error"])
        self.assertEqual(self.statuses("lift"), (5, 5))   # 2 s at one poll each 0.5 s, and one more
        self.assertFalse(self.running)

    def test_the_receipt_is_written_whatever_the_teardown_raises(self):
        real = found_run.offline._set
        sets = []

        def restore_fails(layout, rel, values):
            sets.append(rel)
            if len(sets) > 1:
                raise conf.ConfError("mod_leeroy.conf changed under the run")
            return real(layout, rel, values)

        with patch.object(found_run.offline, "_set", side_effect=restore_fails):
            self.mocks["logs"].side_effect = RuntimeError("logs gone")
            report = self.report()   # reads report.json back
        self.assertFalse(report["ok"])
        self.assertIn("ConfError", report["restore_error"])
        self.assertIn("RuntimeError", report["logs_error"])
        self.assertTrue(report["stopped"])

    def test_a_lost_copy_of_the_native_logs_fails_an_otherwise_clean_run(self):
        self.mocks["logs"].side_effect = RuntimeError("logs gone")
        report = self.report()
        self.assertEqual({g["verdict"] for g in report["gates"]}, {"pass"})
        self.assertNotIn("error", report)
        self.assertIn("RuntimeError: logs gone", report["logs_error"])
        self.assertFalse(report["ok"])

    def test_a_fake_mind_failure_still_finishes_the_regear(self):
        self.regear_error = "the bridge closed the connection while waiting for the ack"
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertEqual(len([t for t in self.native.sent if t.startswith("dojo found finish")]), 1)
        stim = next(s for s in report["stimuli"] if s["name"] == "regear")
        self.assertIn("closed", stim["regear_error"])
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["F8"], "no data")



class CliTest(unittest.TestCase):
    def test_realm_found_runs_the_stimuli_and_exits_on_their_verdict(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            with self.subTest(ok=ok), patch.object(found_run, "run", return_value={"ok": ok, "out": "x"}) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "found"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(found_run, "run", side_effect=LayoutError("not under the overlay")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "found"]), 1)


if __name__ == "__main__":
    unittest.main()


class SwitchTest(unittest.TestCase):
    """mod-leeroy's ReadSwitch: a key left out is its default, on; only 1, y, yes, on and true, in any case, are on."""

    def test_a_switch_is_on_only_as_mod_leeroy_reads_it(self):
        for key in ("Leeroy.LevelFollow.Enable", "Leeroy.ArenaSignup.Enable"):
            for value in ("1", "y", "YES", "On", "true"):
                with self.subTest(key=key, value=value):
                    self.assertEqual(found_run.switch_problems({key: value}), [])
            for value in ("0", "false", "off", "No", "2", "", "enabled"):
                with self.subTest(key=key, value=value):
                    self.assertEqual(found_run.switch_problems({key: value}), [f"{key} is off"])
        self.assertEqual(found_run.switch_problems({}), [])
