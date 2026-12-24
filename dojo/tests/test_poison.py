import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from leeroy_dojo.realm import campaign, poison
from leeroy_dojo.realm.layout import LayoutError

REAL_START = poison.world.start  # before any test patches it: the trace refusal lives in world.start

LOG = """\
mod-leeroy: living_poison_minute map=533 instance=7 window_ms=60000 hit_events=0 bot_samples=900 hazard_samples=120
living_poison_minute hazard_samples=60 bot_samples=400 hit_events=0 window_ms=30000 instance=7 map=533
living_poison_minute map=533 instance=8 window_ms=60000 hit_events=9 bot_samples=1 hazard_samples=1
group_rez_blocked reason=hazard dead=1 casters=3
group_rez_blocked dead=1 reason=hazard casters=3
group_rez_blocked reason=combat
"""


def observation(case="cross", token="run"):
    # As the native fixture's final status: `done` comes after cleanup logged the members out, so it has no bodies;
    # each member's crossing evidence is the snapshot kept through cleanup.
    members = [dict(slot=i, crossed=True, crossed_ms=40000 + 500 * i, dead_at_end=False, guid=100 + i) for i in range(9)]
    return dict(kind="dojo-poison-observation", format=1, token=token, state="done", case=case, failure="",
                ready=True, cleanup=True, acted=True, elapsed_ms=90000, observe_ms=60000, samples=900, max_gap_ms=120,
                instance=7, poison_hit_events=0, poison_damage=0, exposure_samples=0, slime_seen_samples=300,
                min_slime_yards=9.0, crossed=True, cross_ms=40000, max_spread=14.0, park=[3108.0, -3141.0],
                park_samples=5000, in_park_samples=4950, raised=1, rez_starts_unsafe=0, rez_starts=[], rez_attempts=0,
                deaths=[], bodies=[], members=members, corridor_cleared=40, setup_boss_states=[3 if i in poison.SETUP_DONE else 0 for i in range(15)],
                setup_completed_mask=poison.SETUP_MASK, rest_latched=case == "rest", rest_latch_ms=3000, latched_samples=900,
                first_rest_ms=25000 if case == "rest" else 0, first_rest_samples=900 if case == "rest" else 0,
                patchwerk_dead=True, solo=dict(dc_off=case in ("rez", "rez-solo"), rezzer_yards=0.0,
                                               stock_rez_reach=57.0, body=[3151.5, -3147.0], party=[3201.0, -3190.0]))


REZ_START = "dojo_poison_rez_start id={id} caster_guid=4 body_guid=10 spell=48950 caster_unsafe={unsafe}\n"


def counts(text=LOG):
    return poison.log_counts(text, 7)


class LogCountsTest(unittest.TestCase):
    def test_counts_only_the_measured_instance_whatever_the_field_order_or_prefix(self):
        found = counts()
        self.assertEqual((found["windows"], found["hit_events"], found["bot_samples"], found["hazard_samples"]),
                         (2, 0, 1300, 180))
        self.assertEqual(found["group_rez_blocked"], {"hazard": 2, "combat": 1})

    def test_hits_are_summed_per_window(self):
        found = poison.log_counts(LOG, 8)
        self.assertEqual((found["windows"], found["hit_events"]), (1, 9))

    def test_a_log_without_lines_or_with_a_torn_line_counts_nothing(self):
        self.assertEqual(poison.log_counts("", 7)["windows"], 0)
        self.assertEqual(poison.log_counts("living_poison_minute map=533 instance=7 window_ms=", 7)["windows"], 0)
        self.assertEqual(poison.log_counts("living_poison_minute map=649 instance=7 window_ms=1 hit_events=1 bot_samples=1 hazard_samples=1", 7)["windows"], 0)


class VerdictTest(unittest.TestCase):
    def judge(self, case="cross", log=None, **changes):
        o = observation(case)
        o.update(changes)
        return poison.verdict(o, log if log is not None else counts(), token="run", case=case)

    def test_a_clean_crossing_passes(self):
        self.assertTrue(self.judge()["ok"])

    def test_a_hit_in_either_count_fails_the_candidate_not_the_plumbing(self):
        result = self.judge(poison_hit_events=1)
        self.assertFalse(result["ok"])
        self.assertTrue(result["behavior_problems"])
        self.assertFalse(result["plumbing_problems"])
        hit = poison.log_counts(LOG.replace("hit_events=0 bot_samples=900", "hit_events=3 bot_samples=900"), 7)
        self.assertFalse(self.judge(log=hit)["ok"])

    def test_a_death_to_the_poison_fails_even_beside_other_deaths(self):
        other = dict(slot=1, killer_entry=16018, at_ms=90, by_living_poison=False)
        poisoned = dict(slot=2, killer_entry=16027, at_ms=100, by_living_poison=True)
        result = self.judge(deaths=[other, poisoned])
        self.assertFalse(result["ok"])
        self.assertEqual((result["measured"]["member_deaths"], result["measured"]["poison_deaths"]), (2, 1))

    def test_any_death_fails_every_case_but_is_not_blamed_on_the_poison(self):
        # The ruling is 0 deaths: a fall or a stray pull fails too. The rez case's staged death comes before observation
        # and is never listed, so an empty list is what a clean rez run reports.
        for case in ("cross", "rest", "rez"):
            with self.subTest(case=case):
                result = self.judge(case, deaths=[dict(slot=2, killer_entry=16018, at_ms=100, by_living_poison=False)])
                self.assertFalse(result["ok"])
                self.assertEqual(result["behavior_problems"], ["a member died"])
                self.assertEqual((result["measured"]["member_deaths"], result["measured"]["poison_deaths"]), (1, 0))

    def test_missing_evidence_is_a_plumbing_failure_never_a_pass(self):
        for change in (dict(slime_seen_samples=0), dict(samples=5), dict(max_gap_ms=5000), dict(failure="x"),
                       dict(cleanup=False), dict(token="other"), dict(state="cleanup_failed"), dict(acted=False),
                       dict(ready=False), dict(corridor_cleared=0), dict(setup_completed_mask=0x7F),
                       dict(setup_boss_states=[0] * 15), dict(setup_boss_states=[3] * 15)):
            with self.subTest(change=change):
                result = self.judge(**change)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])

    def test_the_mod_leeroy_log_must_show_aware_bots_that_met_a_slime(self):
        for text in (LOG.replace("bot_samples=900", "bot_samples=0").replace("bot_samples=400", "bot_samples=0"),
                     LOG.replace("hazard_samples=120", "hazard_samples=0").replace("hazard_samples=60", "hazard_samples=0"),
                     ""):
            with self.subTest(text=text[:40]):
                result = self.judge(log=poison.log_counts(text, 7))
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])
        none = poison.verdict(observation(), None, token="run", case="cross")
        self.assertFalse(none["ok"])
        self.assertTrue(none["plumbing_problems"])

    def test_the_wrong_case_is_a_plumbing_failure(self):
        other = poison.verdict(observation("rest"), counts(), token="run", case="cross")
        self.assertFalse(other["ok"])
        self.assertTrue(other["plumbing_problems"])

    def test_every_living_member_must_finish_within_the_window_after_the_leader(self):
        self.assertTrue(self.judge()["ok"])
        self.assertFalse(self.judge(crossed=False)["ok"])
        # The window's last moment passes, a moment later fails (the leader reached the end at 40 s).
        o = observation()
        o["members"][4].update(crossed_ms=40000 + poison.CROSS_WINDOW_MS)
        self.assertTrue(poison.verdict(o, counts(), token="run", case="cross")["ok"])
        o["members"][4].update(crossed_ms=40001 + poison.CROSS_WINDOW_MS)
        late = poison.verdict(o, counts(), token="run", case="cross")
        self.assertFalse(late["ok"])
        self.assertTrue(late["behavior_problems"])
        # Never reached the end: fails; dead at the end is not finished either (every member finishes, alive).
        o["members"][4].update(crossed=False, crossed_ms=-1)
        self.assertFalse(poison.verdict(o, counts(), token="run", case="cross")["ok"])
        o["members"][4].update(dead_at_end=True)
        self.assertFalse(poison.verdict(o, counts(), token="run", case="cross")["ok"])
        o["members"][4].update(crossed=True, crossed_ms=41000)
        dead = poison.verdict(o, counts(), token="run", case="cross")
        self.assertFalse(dead["ok"])
        self.assertEqual(dead["measured"]["members_finished"], 8)
        # A snapshot that is short, torn or self-contradictory is plumbing.
        for broken in (observation()["members"][:8], None, [dict(m, crossed_ms="x") for m in observation()["members"]],
                       [dict(m, crossed=False) for m in observation()["members"]]):
            with self.subTest(broken=str(broken)[:30]):
                result = self.judge(members=broken)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])

    def test_a_hit_fails_every_case(self):
        for case in ("cross", "rest", "rez", "rez-dc"):
            with self.subTest(case=case):
                self.assertTrue(self.judge(case)["ok"])
                self.assertFalse(self.judge(case, poison_hit_events=1)["ok"])

    def test_finish_snapshot_rule_matches_the_native_one(self):
        # The cases of TestPoisonGeometry.cpp's a_member_finishes_a_crossing_only_within_the_window_after_the_leader.
        header = (Path(__file__).resolve().parents[2] / "modules/mod-dojo/src/Lib/DojoPoisonGeometry.h").read_text(encoding="utf-8")
        self.assertIn(f"CrossWindowMs = {poison.CROSS_WINDOW_MS};", header)
        for crossed, leader, expected in ((40000, 40000, True), (10000, 40000, True), (85000, 40000, True),
                                          (85001, 40000, False), (-1, 40000, False), (0, 0, True)):
            with self.subTest(crossed=crossed, leader=leader):
                self.assertIs(poison.finished_in_window(crossed, leader), expected)
        # The native status carries the snapshot the verdict reads, under the same names.
        source = (Path(__file__).resolve().parents[2] / "modules/mod-dojo/src/Runtime/DojoPoison.cpp").read_text(encoding="utf-8")
        for field in ('{"crossed", memberCrossed[i]}', '{"crossed_ms", crossedAtMs[i]}', '{"dead_at_end", wasDead[i]}',
                      '{"members", members}', "Dojo::Poison::CrossWindowMs"):
            self.assertIn(field, source)

    def test_rest_needs_a_latched_party_that_stays_at_the_park_it_latched(self):
        self.assertTrue(self.judge("rest")["ok"])
        for change in (dict(rest_latched=False), dict(first_rest_samples=3), dict(first_rest_ms=poison.REST_MIN_MS - 1)):
            with self.subTest(change=change):
                result = self.judge("rest", **change)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])
        self.assertFalse(self.judge("rest", in_park_samples=2000)["ok"])
        self.assertFalse(self.judge("rest", park_samples=50, in_park_samples=50)["ok"])
        # The first rest's floor passes at exactly REST_MIN_MS; later rests never count (latched_samples is any rest).
        self.assertTrue(self.judge("rest", first_rest_ms=poison.REST_MIN_MS)["ok"])
        self.assertFalse(self.judge("rest", first_rest_samples=3, latched_samples=900)["ok"])
        # Exactly 90% passes; a sample below it does not.
        self.assertTrue(self.judge("rest", park_samples=1000, in_park_samples=900)["ok"])
        self.assertFalse(self.judge("rest", park_samples=1000, in_park_samples=899)["ok"])

    def test_the_rez_case_judges_group_rez_starts_at_the_caster(self):
        self.assertTrue(self.judge("rez")["ok"])
        self.assertFalse(self.judge("rez", raised=0)["ok"])
        # No `reason=hazard` hold is required any more: the refusals are reported by reason instead.
        unheld = poison.log_counts(LOG.replace("reason=hazard", "reason=combat"), 7)
        self.assertTrue(self.judge("rez", log=unheld)["ok"])
        unsafe = dict(id=1, caster=2, target=7, spell=48950, at_ms=5000, cast_ms=8183, caster_unsafe=True, body_reached=True)
        started = LOG + REZ_START.format(id=1, unsafe=1) + "group_rez_cast guid=4 body=10 spell=48950\n"
        group = poison.log_counts(started, 7)
        self.assertEqual(group["group_rez_start_ids"], [1])
        # A started group rez cast with its caster in a slime's blast path for its cast time: FAIL.
        result = self.judge("rez", log=group, rez_starts=[unsafe], rez_starts_unsafe=1)
        self.assertFalse(result["ok"])
        self.assertEqual(result["measured"]["group_rez_unsafe_starts"], 1)
        self.assertIs(result["measured"]["group_rez_exercised"], True)
        # The same start by dungeon-clear's or playerbots' own rez (no group_rez_cast for it): counted, not judged, and
        # the run says group rez's start check was not exercised.
        other = poison.log_counts(LOG + REZ_START.format(id=1, unsafe=1), 7)
        result = self.judge("rez", log=other, rez_starts=[unsafe], rez_starts_unsafe=1)
        self.assertTrue(result["ok"])
        self.assertEqual((result["measured"]["group_rez_starts"], result["measured"]["dc_rez_starts"]), (0, 1))
        self.assertIs(result["measured"]["group_rez_exercised"], False)
        # A group rez start whose caster stands clear: passes, whatever happens at the body.
        clear = dict(unsafe, caster_unsafe=False)
        self.assertTrue(self.judge("rez", log=group, rez_starts=[clear])["ok"])

    def test_the_rez_case_runs_with_the_clear_off_once_the_body_lies(self):
        # dungeon-clear's own rez reaches the body first while it leads: the run then says nothing of group rez's start.
        self.assertIs(self.judge("rez")["measured"]["dc_off"], True)
        for solo in (dict(dc_off=False), {}, None):
            with self.subTest(solo=solo):
                result = self.judge("rez", solo=solo)
                self.assertFalse(result["ok"])
                self.assertIn("dungeon-clear was still on once the body lay: its own rez could race group rez",
                              result["plumbing_problems"])

    def test_rez_dc_is_outcome_only(self):
        # The old rez case, dungeon-clear leading throughout: the body raised and no slime hit, whoever cast. It does
        # not gate group rez's start check, so an unsafe group rez start there is counted, not failed.
        unsafe = dict(id=1, caster=2, target=7, spell=48950, at_ms=5000, cast_ms=8183, caster_unsafe=True, body_reached=True)
        group = poison.log_counts(LOG + REZ_START.format(id=1, unsafe=1) + "group_rez_cast guid=4 body=10 spell=48950\n", 7)
        result = self.judge("rez-dc", log=group, rez_starts=[unsafe], rez_starts_unsafe=1, solo=dict(dc_off=False))
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["measured"]["group_rez_unsafe_starts"], 1)
        self.assertIsNone(result["measured"]["dc_off"])
        self.assertFalse(self.judge("rez-dc", raised=0)["ok"])
        self.assertFalse(self.judge("rez-dc", poison_hit_events=1)["ok"])

    def test_the_gate_and_campaign_lines_say_whether_group_rez_was_exercised(self):
        def runs(*flags):
            return dict(runs=[dict(measured=dict(group_rez_exercised=f)) for f in flags])
        self.assertEqual(poison.group_rez_note(runs(False, False, False) | dict(group_rez_exercised_runs=0)),
                         "; group rez start check: not exercised")
        self.assertEqual(poison.group_rez_note(runs(True, False, True) | dict(group_rez_exercised_runs=2)),
                         "; group rez start check: exercised in 2/3 runs")
        self.assertEqual(poison.group_rez_note(dict(runs=[])), "")
        self.assertEqual(poison.group_rez_note(runs(True, False, False) | dict(group_rez_exercised_runs=1,
                                                                            group_rez_exercised_needed=2)),
                         "; group rez start check: exercised in 1/3 runs, at least 2 needed")

    def test_a_refused_prepare_alone_is_not_an_unsafe_start(self):
        refused = poison.log_counts(LOG + "group_rez_cast_refused guid=4 body=10 result=67\n", 7)
        result = self.judge("rez", log=refused, rez_attempts=3, rez_starts=[])
        self.assertTrue(result["ok"])
        self.assertEqual(result["measured"]["group_rez_refused"], {"67": 1})
        self.assertEqual((result["measured"]["rez_attempts"], result["measured"]["rez_starts"]), (3, 0))

    def test_a_group_rez_cast_pairs_with_its_start_by_ids_never_by_distance(self):
        # The latest earlier start with the same caster guid, body guid and spell, however many lines lie between.
        text = (REZ_START.format(id=1, unsafe=0) + "something else\n" + REZ_START.format(id=2, unsafe=0)
                + "x\n" * 40 + "group_rez_cast guid=4 body=10 spell=48950\n")
        found = poison.log_counts(text, 7)
        self.assertEqual((found["group_rez_start_ids"], found["rez_start_ids"], found["group_rez_unpaired"]), ([2], [1, 2], 0))
        # A cast line with no start of its ids (another caster, spell or body) is unpaired: plumbing, never "other".
        for line in ("group_rez_cast guid=6 body=10 spell=48950\n", "group_rez_cast guid=4 body=10 spell=49277\n",
                     "group_rez_cast guid=4 body=11 spell=48950\n"):
            with self.subTest(line=line):
                self.assertEqual(poison.log_counts(REZ_START.format(id=4, unsafe=0) + line, 7)["group_rez_unpaired"], 1)
        unpaired = poison.log_counts(LOG + "group_rez_cast guid=4 body=10 spell=48950\n", 7)
        result = self.judge("rez", log=unpaired)
        self.assertFalse(result["ok"])
        self.assertTrue(result["plumbing_problems"])

    def test_rez_starts_must_be_in_both_the_log_and_the_observation(self):
        start = dict(id=1, caster=2, target=7, spell=48950, at_ms=5000, cast_ms=8183, caster_unsafe=False, body_reached=False)
        logged = poison.log_counts(LOG + REZ_START.format(id=1, unsafe=0), 7)
        self.assertTrue(self.judge("rez", log=logged, rez_starts=[start])["ok"])
        for log, starts in ((counts(), [start]), (logged, []), (logged, [dict(start, id=2)])):
            with self.subTest(starts=starts):
                result = self.judge("rez", log=log, rez_starts=starts)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])

    def test_patchwerk_must_be_dead_after_setup(self):
        for value in (False, None, 1):
            with self.subTest(value=value):
                result = self.judge(patchwerk_dead=value)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])

    def test_malformed_observations_never_raise(self):
        for broken in ({}, None, "text", dict(observation(), deaths=None), dict(observation(), in_park_samples="x"),
                       dict(observation(), park_samples=True), dict(observation(), bodies=[None]),
                       dict(observation(), setup_boss_states=[1, 2]), dict(observation(), rest_latched=1)):
            with self.subTest(broken=str(broken)[:40]):
                result = poison.verdict(broken, counts(), token="run", case="cross")
                self.assertFalse(result["ok"])
        o = copy.deepcopy(observation())
        del o["in_park_samples"]
        self.assertFalse(poison.verdict(o, counts(), token="run", case="rest")["ok"])


class FakeClient:
    def __init__(self, states):
        self.states = list(states)
        self.sent = []

    def command(self, text):
        self.sent.append(text)
        if text.startswith("dojo poison start"):
            return "dojo poison: started"
        if text == "dojo poison status":
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            return "dojo-poison " + json.dumps(state)
        return ""


class RunTest(unittest.TestCase):
    """run() against a stopped fake realm: the order of its steps, what it restores, the receipt it always writes."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ("build", "data", "logs", "configs/modules"):
            (root / name).mkdir(parents=True)
        (root / "build/dojo-configure.json").write_text(json.dumps(dict(offline_acceptance=True)), encoding="utf-8")
        (root / "configs/modules/mod_leeroy.conf").write_text(
            "Leeroy.Enable = 0\nLeeroy.GuildId = 0\nLeeroy.HumanGuid = 0\nLeeroy.Mechanics.Enable = 1\n"
            "Leeroy.Hazards.Enable = 0\nLeeroy.Bridge.Host = 127.0.0.1\nLeeroy.Bridge.Port = 5\n", encoding="utf-8")
        (root / "configs/modules/mod_dungeon_clear.conf").write_text("DungeonClear.SmartRest = 1\n", encoding="utf-8")
        self.layout = SimpleNamespace(roots=dict(build=str(root / "build"), dungeonclear="x"), configs=root / "configs",
                                      data=root / "data", logs=root / "logs", ports=dict(leeroy=5),
                                      server=SimpleNamespace(root_cnf="x"))
        self.root = root
        self.running = False
        self.token = None
        self.state = None
        patches = dict(
            running=patch.object(poison.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(poison.world, "preflight", return_value={}),
            identity=patch.object(poison.mysql, "verify_identity"),
            client=patch.object(poison.mysql, "Client"),
            prov=patch.object(poison.raids, "provenance", return_value=dict(revisions={})),
            accounts=patch.object(poison.offline, "_fixture_accounts"),
            fixture=patch.object(poison.offline, "prepare_fixture", return_value=(dict(guild=3, owner=9), "d" * 64)),
            logs=patch.object(poison.offline, "retain_runtime_logs", side_effect=self.retain),
            feed=patch.object(poison, "MechanicConnection"),
            start=patch.object(poison.world, "start", side_effect=self.start),
            stop=patch.object(poison.world, "stop", side_effect=self.stop),
            ra=patch.object(poison.world, "ra", side_effect=self.ra),
            sleep=patch.object(poison.time, "sleep"))
        self.mocks = {k: v.start() for k, v in patches.items()}
        self.addCleanup(patch.stopall)
        self.mocks["feed"].return_value.ready = True
        self.mocks["feed"].return_value.error = None
        self.seen = {}

    def start(self, layout, log=print):
        self.running = True
        text = (self.root / "configs/modules/mod_leeroy.conf").read_text(encoding="utf-8")
        self.seen["during"] = text

    def stop(self, layout, log=print):
        self.running = False

    def retain(self, layout, out, started):
        (out / "Server.log").write_text(self.log_text, encoding="utf-8")
        return {}

    def ra(self, layout):
        outer = self

        class Ctx:
            def __enter__(self_inner):
                return outer.client

            def __exit__(self_inner, *a):
                return False
        return Ctx()

    def go(self, case="cross", log_text=LOG, **changes):
        self.log_text = log_text
        o = observation(case, token="dojo-x")
        o.update(changes)
        self.client = FakeClient([o])
        real = poison.uuid.uuid4
        with patch.object(poison.uuid, "uuid4", return_value=SimpleNamespace(hex="x")):
            report = poison.run(self.layout, case=case, log=lambda _: None)
        poison.uuid.uuid4 = real
        return report

    def test_a_traced_realm_never_boots(self):
        """I2: poison has no trace check of its own; world.start refuses for it, after preflight."""
        (self.root / "configs/worldserver.conf").write_text('Logger.playerbots = "5,Playerbots"\n', encoding="utf-8")
        (self.root / "configs/modules/playerbots.conf").write_text('Playerbots.LogInGroupOnly = "1"\n',
                                                                   encoding="utf-8")
        self.log_text = ""
        spawn, mysql_up = MagicMock(), MagicMock()
        with patch.object(poison.world, "start", REAL_START), patch.object(poison.world, "_require_mysql", mysql_up), \
                patch.object(poison.world, "_ports_free"), patch.object(poison.world, "link_exe_configs"), \
                patch.object(poison.world, "worldserver_args", return_value=[]), \
                patch.object(poison.world, "child_env", return_value={}), \
                patch.object(poison.world.mysql, "spawn_detached", spawn):
            try:
                result = poison.run(self.layout, case="cross", log=lambda _: None)
            except (LayoutError, poison.world.WorldError) as error:
                text = str(error)
            else:
                text = json.dumps(result, default=str)
        self.assertIn("Logger.playerbots", text)
        spawn.assert_not_called()
        mysql_up.assert_not_called()

    def test_a_clean_run_passes_writes_its_receipt_and_restores_the_config(self):
        report = self.go()
        self.assertTrue(report["ok"], report.get("problems"))
        saved = json.loads(Path(report["out"], "report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["ok"], True)
        self.assertEqual(saved["cases"][0]["name"], "cross")
        during = self.seen["during"]
        self.assertIn("Leeroy.Enable = 1", during)
        self.assertIn("Leeroy.Hazards.Enable = 1", during)
        after = (self.root / "configs/modules/mod_leeroy.conf").read_text(encoding="utf-8")
        # Back to what it held before, including the two switches the run turned on, not to a guessed default.
        self.assertIn("Leeroy.Enable = 0", after)
        self.assertIn("Leeroy.Mechanics.Enable = 1", after)
        self.assertIn("Leeroy.Hazards.Enable = 0", after)
        self.assertIn("SmartRest = 1", (self.root / "configs/modules/mod_dungeon_clear.conf").read_text(encoding="utf-8"))
        self.assertTrue(any(c.startswith("dojo poison start") for c in self.client.sent))

    def test_profile_samples_pmon_from_the_start_command_through_cleanup(self):
        self.go()
        self.assertFalse(any("pmon" in c for c in self.client.sent))
        logs = self.layout.logs
        stats = dict(enabled=True, generatedAt=4_000_000_000, fullTickCount=5, timeUnit="microseconds", metrics=[])

        class Client(FakeClient):
            def command(inner, text):
                if text == "playerbots pmon stack":
                    (logs / "pmon_total.json").write_text(json.dumps(stats), encoding="utf-8")
                return super().command(text)
        self.client = Client([observation("cross", token="dojo-y")])
        with patch.object(poison.uuid, "uuid4", return_value=SimpleNamespace(hex="y")):
            report = poison.run(self.layout, case="cross", profile=True, log=lambda _: None)
        sent = self.client.sent
        start = next(i for i, c in enumerate(sent) if c.startswith("dojo poison start"))
        self.assertLess(sent.index("playerbots pmon reset"), start)
        self.assertEqual(sent[-1], "playerbots pmon stack")
        self.assertEqual(report["performance_file"], "pmon_total.json")
        self.assertTrue(Path(report["out"], "pmon_total.json").is_file())
        self.assertTrue(report["ok"], report.get("problems"))

    def test_smart_rest_is_on_only_in_the_rest_case(self):
        seen = {}

        def start(layout, log=print):
            seen[len(seen)] = (self.root / "configs/modules/mod_dungeon_clear.conf").read_text(encoding="utf-8")
            self.start(layout)
        self.mocks["start"].side_effect = start
        self.go("cross")
        self.go("rest")
        self.assertIn("SmartRest = 0", seen[0])
        self.assertIn("SmartRest = 1", seen[1])
        self.assertIn("SmartRest = 1", (self.root / "configs/modules/mod_dungeon_clear.conf").read_text(encoding="utf-8"))

    def test_a_malformed_observation_still_leaves_a_receipt_and_a_failed_run(self):
        report = self.go(in_park_samples=None, park_samples=5)
        self.assertFalse(report["ok"])
        self.assertTrue(Path(report["out"], "report.json").is_file())

    def test_a_fixture_that_fails_to_clean_up_is_not_a_pass(self):
        report = self.go(state="cleanup_failed", cleanup=False)
        self.assertFalse(report["ok"])
        self.assertTrue(Path(report["out"], "report.json").is_file())

    def test_a_realm_that_will_not_stop_is_not_a_pass(self):
        self.mocks["stop"].side_effect = lambda layout, log=print: None
        report = self.go()
        self.assertFalse(report["ok"])
        self.assertFalse(report["stopped"])

    def test_a_running_realm_or_an_unknown_case_is_refused_before_anything_starts(self):
        with self.assertRaises(LayoutError):
            poison.run(self.layout, case="walk")
        self.running = True
        with self.assertRaises(poison.world.WorldError):
            poison.run(self.layout, case="cross")
        self.mocks["start"].assert_not_called()


class GateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.layout = SimpleNamespace(data=Path(self.temp.name))
        self.results = []

    def fake(self, layout, *, case, log=print):
        ok = self.results.pop(0)
        return dict(out=f"out{len(self.results)}", ok=ok, stopped=True, problems=[] if ok else ["x"], measured={}, error=None)

    def gate(self, results, runs=3):
        self.results = list(results)
        with patch.object(poison, "run", side_effect=self.fake):
            return poison.gate(self.layout, case="cross", runs=runs, log=lambda _: None)

    def test_a_case_passes_only_if_all_its_runs_pass(self):
        self.assertTrue(self.gate([True, True, True])["ok"])
        for results in ([True, True, False], [False, True, True], [True, False, True]):
            with self.subTest(results=results):
                report = self.gate(results)
                self.assertFalse(report["ok"])
                self.assertEqual(report["passed_runs"], 2)

    def test_fewer_than_three_runs_is_a_sample_never_a_pass(self):
        report = self.gate([True], runs=1)
        self.assertFalse(report["ok"])
        self.assertTrue(report["sample_only"])

    def test_an_infrastructure_failure_stops_the_gate(self):
        self.results = [True, True]
        calls = []

        def stuck(layout, *, case, log=print):
            calls.append(1)
            return dict(out="o", ok=False, stopped=False, problems=[], measured=None, error=None)
        with patch.object(poison, "run", side_effect=stuck):
            report = poison.gate(self.layout, case="rez", runs=3, log=lambda _: None)
        self.assertFalse(report["ok"])
        self.assertEqual(len(calls), 1)

    def test_bad_arguments_are_refused(self):
        with self.assertRaises(LayoutError):
            poison.gate(self.layout, case="walk")
        with self.assertRaises(LayoutError):
            poison.gate(self.layout, case="cross", runs=0)


class NativeSourceTest(unittest.TestCase):
    """The native fixture is not built in CI; these pin what a review found wrong in its source."""
    source = (Path(__file__).resolve().parents[2] / "modules/mod-dojo/src/Runtime/DojoPoison.cpp").read_text(encoding="utf-8")

    def test_no_condition_hides_behind_a_trailing_comment(self):
        for line in self.source.splitlines():
            code, _, comment = line.partition("//")
            self.assertFalse(comment and "&&" in comment and code.strip().startswith("&&"), line)

    def test_the_corridor_clear_goes_through_the_pure_bounds_rule_and_never_a_boss(self):
        body = self.source[self.source.index("void ClearCorridor"):self.source.index("void FollowOwner") if "void FollowOwner" in self.source else None]
        self.assertIn("KillableAsTrash(", body)
        self.assertIn("IsDungeonBoss()", body)
        geometry = (Path(__file__).resolve().parents[2] / "modules/mod-dojo/src/Lib/DojoPoisonGeometry.h").read_text(encoding="utf-8")
        for edge in ("CorridorMinX", "CorridorMaxX", "CorridorMinY", "CorridorMaxY"):
            self.assertIn(edge, geometry)
        for boss in ("Patchwerk", "Grobbulus", "Gluth"):
            self.assertIn(f"entry == {boss}", geometry)

    def test_the_setup_states_match_what_the_verdict_requires(self):
        # Patchwerk (0, mask bit 9) is dead when a live clear crosses the hall for Grobbulus (2026-12-05).
        self.assertIn("{0u, 3u, 4u, 5u, 6u, 7u, 8u, 10u, 11u}", self.source)
        self.assertEqual(poison.SETUP_DONE, (0, 3, 4, 5, 6, 7, 8, 10, 11))
        self.assertIn("SetCompletedEncountersMask(0x2ff", self.source)
        self.assertEqual(poison.SETUP_MASK, 0x2FF)
        self.assertIn("patchwerkDead = KillPatchwerk(human->GetMap());", self.source)
        self.assertIn('{"patchwerk_dead", patchwerkDead}', self.source)
        # Only the first rest is judged, and its length is the window the floor applies to.
        self.assertIn('{"first_rest_ms", firstRestMs}, {"first_rest_samples", firstRestSamples}', self.source)
        self.assertRegex(self.source, r"if \(parkOpen\)\s*\{\s*\+\+firstRestSamples;")

    def test_a_rez_is_judged_when_it_starts(self):
        # Started: the prepare succeeded (OnSpellPrepare); a refused prepare only counts as an attempt.
        self.assertIn("ALLSPELLHOOK_ON_PREPARE", self.source)
        self.assertIn("void OnSpellPrepare(", self.source)
        self.assertIn("++trial.rezAttempts", self.source)
        self.assertNotIn("PLAYERHOOK_ON_SPELL_CAST", self.source)
        # The spell's own cast time (N1: GetCastTime() is 0 in the CanPrepare hook).
        self.assertIn("info->CalcCastTime(spell->GetCaster(), spell)", self.source)
        self.assertNotIn("spell->GetCastTime()", self.source)
        # Judged at the caster only; the start line the verdict attributes by.
        self.assertIn("start.casterUnsafe = start.casterUnsafe || atCaster.reaches;", self.source)
        self.assertIn('"dojo_poison_rez_start id={} caster_guid={} body_guid={} spell={} caster_unsafe={} slimes={} walking={}"',
                      self.source)


SOLO = dict(dc_off=True, rezzer_yards=66.0, stock_rez_reach=57.0, body=[3151.5, -3147.0], party=[3201.0, -3190.0])
SOLO_START = dict(id=1, caster=2, target=7, spell=48950, at_ms=6000, cast_ms=10000, caster_unsafe=False,
                  body_reached=False, walked_yards=38.5, caster_body_yards=27.0)
SOLO_LOG = (LOG + "group_rez_spot guid=4 body=10 yards=12\n" + REZ_START.format(id=1, unsafe=0)
            + "group_rez_cast guid=4 body=10 spell=48950\n")


class RezSoloTest(unittest.TestCase):
    """rez-solo: only group rez can raise the body; it must start a safe cast and have the body up within the bound."""

    def judge(self, log=SOLO_LOG, **changes):
        o = observation("rez-solo")
        o.update(solo=dict(SOLO), raised_ms=16100, rez_starts=[dict(SOLO_START)], rez_attempts=1)
        o.update(changes)
        return poison.verdict(o, poison.log_counts(log, 7), token="run", case="rez-solo")

    def test_a_safe_group_rez_start_that_raises_the_body_in_time_passes(self):
        result = self.judge()
        self.assertTrue(result["ok"], result["problems"])
        measured = result["measured"]
        self.assertIs(measured["group_rez_exercised"], True)
        self.assertEqual((measured["group_rez_starts"], measured["dc_rez_starts"]), (1, 0))
        self.assertEqual(measured["group_rez_spot_yards"], [12])
        self.assertEqual((measured["raised_ms"], measured["group_rez_walked_yards"], measured["group_rez_caster_body_yards"]),
                         (16100, [38.5], [27.0]))
        self.assertEqual(measured["group_raise_lag_ms"], 100)
        self.assertEqual(measured["solo"], SOLO)

    def test_not_exercised_fails_the_candidate(self):
        # Nobody started a cast, whether or not something raised the body: group rez's start check never ran.
        for raised in (0, 1):
            with self.subTest(raised=raised):
                result = self.judge(log=LOG, rez_starts=[], raised=raised)
                self.assertFalse(result["ok"])
                self.assertIn("group rez never started a cast: its start check was not exercised", result["behavior_problems"])
                self.assertIs(result["measured"]["group_rez_exercised"], False)

    def test_the_body_must_be_raised_within_the_bound(self):
        # A group rez cast that completes at the bound: on time at the bound, late one millisecond after it.
        at_bound = dict(SOLO_START, at_ms=poison.RAISE_BOUND_MS - SOLO_START["cast_ms"])
        self.assertTrue(self.judge(raised_ms=poison.RAISE_BOUND_MS, rez_starts=[at_bound])["ok"])
        late = self.judge(raised_ms=poison.RAISE_BOUND_MS + 1, rez_starts=[at_bound])
        self.assertFalse(late["ok"])
        self.assertTrue(any("over the 35 s bound" in p for p in late["behavior_problems"]))
        never = self.judge(raised=0, raised_ms=0)
        self.assertIn("the dead member's body was never raised", never["behavior_problems"])

    def test_the_raise_must_be_the_completion_of_a_group_rez_cast_on_the_body(self):
        completes = SOLO_START["at_ms"] + SOLO_START["cast_ms"]
        for lag in (-poison.RAISE_EARLY_MS, 0, 100, poison.RAISE_LATE_MS):
            with self.subTest(lag=lag):
                self.assertTrue(self.judge(raised_ms=completes + lag)["ok"])
        # Up before the cast could finish (it was interrupted or refused, and the body came up another way), or long
        # after it: not group rez's raise.
        for lag in (-poison.RAISE_EARLY_MS - 1, -4000, poison.RAISE_LATE_MS + 1, 9000):
            with self.subTest(lag=lag):
                result = self.judge(raised_ms=completes + lag)
                self.assertFalse(result["ok"])
                self.assertIn("the body came up, but no group rez cast on it completed just before: the raise was not group rez's",
                              result["behavior_problems"])
                self.assertIsNone(result["measured"]["group_raise_lag_ms"])
        # A group rez cast aimed at another member never explains this body's raise.
        other_body = self.judge(rez_starts=[dict(SOLO_START, target=3)])
        self.assertFalse(other_body["ok"])
        # Of several group rez starts (an interrupted one, then one that landed), the one that completed explains it.
        interrupted = dict(SOLO_START, at_ms=1000)
        landed = dict(SOLO_START, id=2)
        log = SOLO_LOG + REZ_START.format(id=2, unsafe=0) + "group_rez_cast guid=4 body=10 spell=48950\n"
        result = self.judge(log=log, rez_starts=[interrupted, landed])
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["measured"]["group_raise_lag_ms"], 100)
        # The body is the fixture's victim.
        self.assertIn("constexpr std::size_t Wounded = 5, Victim = 7;", NativeSourceTest.source)
        self.assertEqual(poison.VICTIM_SLOT, 7)

    def test_a_raise_held_for_the_reclaim_delay_is_not_explained_by_the_cast(self):
        """2026-12-17 on core 020e207d with the stock PvE delay (20261217_051507-...f5c63508): group rez's only cast
        completed at 14 654 ms and the body came up at 29 090 ms, when the delay ended. The gate keeps its meaning (the
        cast caused the raise) and its windows; the dojo runs live's PvE 0 instead, so the raise follows the cast."""
        self.assertEqual((poison.RAISE_EARLY_MS, poison.RAISE_LATE_MS), (500, 3000))
        start = dict(SOLO_START, at_ms=5864, cast_ms=8790)
        held = self.judge(raised_ms=29090, rez_starts=[start])
        self.assertFalse(held["ok"])
        self.assertIn("the body came up, but no group rez cast on it completed just before: the raise was not group rez's",
                      held["behavior_problems"])
        self.assertIsNone(held["measured"]["group_raise_lag_ms"])
        live = self.judge(raised_ms=5864 + 8790 + 100, rez_starts=[start])
        self.assertTrue(live["ok"], live["problems"])
        self.assertEqual(live["measured"]["group_raise_lag_ms"], 100)
        # No cast at all before the raise still fails, at any time.
        for raised in (14754, 29090):
            with self.subTest(raised=raised):
                none = self.judge(raised_ms=raised, rez_starts=[], log=LOG)
                self.assertFalse(none["ok"])

    def test_an_unsafe_group_rez_start_fails_as_in_the_rez_case(self):
        unsafe = dict(SOLO_START, caster_unsafe=True)
        result = self.judge(rez_starts=[unsafe], rez_starts_unsafe=1, log=SOLO_LOG.replace("caster_unsafe=0", "caster_unsafe=1"))
        self.assertFalse(result["ok"])
        self.assertIn("a group rez cast started with its caster in a slime's blast path for its cast time", result["behavior_problems"])

    def test_a_broken_solo_staging_is_plumbing_never_a_verdict_on_group_rez(self):
        other = dict(SOLO_START, id=2, caster=4, spell=49277)
        cases = {
            "dc still on": dict(solo=dict(SOLO, dc_off=False)),
            "rezzer in stock reach": dict(solo=dict(SOLO, rezzer_yards=56.9)),
            "reach unknown": dict(solo=dict(SOLO, stock_rez_reach=None)),
            "no solo record": dict(solo=None),
            "raise time missing": dict(raised_ms=None),
        }
        for name, changes in cases.items():
            with self.subTest(name=name):
                result = self.judge(**changes)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])
        # Another rezzer's start (dungeon-clear's or playerbots' own) means the staging did not keep them out.
        log = SOLO_LOG + "dojo_poison_rez_start id=2 caster_guid=6 body_guid=10 spell=49277 caster_unsafe=0\n"
        result = self.judge(log=log, rez_starts=[dict(SOLO_START), other])
        self.assertIn("a rez cast that was not group rez's started (dungeon-clear's or playerbots' own): group rez was not alone", result["plumbing_problems"])

    def test_a_rez_run_without_a_group_rez_cast_passes_unexercised(self):
        # Playerbots' own rez can reach the body first with the party this near: the run passes, and the set counts
        # it as not exercised (gate: at least two thirds of the runs must be).
        result = poison.verdict(observation("rez"), counts(), token="run", case="rez")
        self.assertTrue(result["ok"])
        self.assertIs(result["measured"]["group_rez_exercised"], False)
        self.assertIsNone(result["measured"]["solo"])

    def test_spot_lines_are_counted_with_their_yards(self):
        found = poison.log_counts(LOG + "group_rez_spot guid=4 body=10 yards=7\ngroup_rez_spot guid=2 body=10 yards=0\n"
                                  "group_rez_spot guid=2 body=10 yards=\n", 7)
        self.assertEqual(found["group_rez_spot_yards"], [7, 0])

    def test_the_gate_counts_exercised_runs_for_rez_solo(self):
        with tempfile.TemporaryDirectory() as folder:
            layout = SimpleNamespace(data=Path(folder))
            (layout.data / "runs").mkdir()
            results = iter([dict(ok=True, stopped=True, out="a", measured=dict(group_rez_exercised=True))] * 3)
            with patch.object(poison, "run", lambda layout, *, case, log=print: next(results)):
                report = poison.gate(layout, case="rez-solo", runs=3, log=lambda *_: None)
        self.assertTrue(report["ok"])
        self.assertEqual(report["group_rez_exercised_runs"], 3)

    def test_the_rez_set_passes_only_with_two_thirds_of_its_runs_exercised(self):
        def gate(case, exercised):
            with tempfile.TemporaryDirectory() as folder:
                layout = SimpleNamespace(data=Path(folder))
                (layout.data / "runs").mkdir()
                results = iter([dict(ok=True, stopped=True, out="a", measured=dict(group_rez_exercised=e)) for e in exercised])
                with patch.object(poison, "run", lambda layout, *, case, log=print: next(results)):
                    return poison.gate(layout, case=case, runs=len(exercised), log=lambda *_: None)
        self.assertEqual([poison.rez_exercised_needed(n) for n in (3, 4, 5, 6, 9)], [2, 3, 4, 4, 6])
        self.assertTrue(gate("rez", [True, False, True])["ok"])
        short = gate("rez", [True, False, False])
        self.assertFalse(short["ok"])
        self.assertEqual((short["group_rez_exercised_runs"], short["group_rez_exercised_needed"]), (1, 2))
        self.assertTrue(gate("rez", [True, True, False, True, False, True])["ok"])
        self.assertFalse(gate("rez", [True, True, False, True, False, False])["ok"])
        # rez-dc gates no start check; rez-solo holds every run to a cast on its own (behaviour, per run).
        dc = gate("rez-dc", [False, False, False])
        self.assertTrue(dc["ok"])
        self.assertNotIn("group_rez_exercised_runs", dc)
        self.assertNotIn("group_rez_exercised_needed", gate("rez-solo", [True, True, True]))

    def test_the_native_fixture_switches_the_clear_off_once_the_rez_body_lies_and_rez_dc_keeps_it(self):
        source = NativeSourceTest.source
        self.assertIn('how != "rez-dc"', source)
        primed = source[source.index('else if (state == "primed")'):source.index('else if (state == "stage")')]
        rez = primed[primed.index('scenario == "rez" || scenario == "rez-dc"'):primed.index('scenario == "rez-solo"')]
        self.assertLess(rez.index("p->KillPlayer();"), rez.index("DungeonClear(human, false);"))
        self.assertIn('if (scenario == "rez")', rez)
        self.assertIn("soloDcOff = Leader() == nullptr;", rez)
        self.assertIn('(scenario == "rez" || scenario == "rez-dc" || scenario == "rez-solo")', source)
        self.assertIn("cross|rest|rez|rez-dc|rez-solo|clouds", source)

    def test_the_native_fixture_stages_the_solo_body_and_switches_the_clear_off(self):
        source = NativeSourceTest.source
        self.assertIn('how != "rez-solo"', source)
        stage = source[source.index('else if (state == "stage")'):source.index('else if (state == "observe")')]
        self.assertLess(stage.index("p->KillPlayer();"), stage.index("DungeonClear(human, false);"))
        self.assertIn("soloDcOff = Leader() == nullptr;", stage)
        self.assertIn("member->GetDistance(p)", stage)
        self.assertIn('{"raised_ms", raisedMs}', source)
        self.assertIn('{"stock_rez_reach", sPlayerbotAIConfig.SpellDistance * 2}', source)


class CampaignWiringTest(unittest.TestCase):
    def test_the_three_cases_are_campaign_gates_that_recheck_the_saved_verdict(self):
        self.assertTrue({"poison-cross", "poison-rest", "poison-rez", "poison-rez-solo", "poison-lead-cross"}
                        <= set(campaign.GATES))
        self.assertEqual(campaign.GATES["poison-lead-cross"], ("poison", ("lead-cross",)))
        self.assertEqual(campaign.GATES["poison-rez-solo"], ("poison", ("rez-solo",)))
        self.assertEqual(campaign.GATES["poison-rez-dc"], ("poison", ("rez-dc",)))
        source = dict(revisions={"source": "c"})
        o = observation("rez", token="t")
        checked = poison.verdict(o, counts(), token="t", case="rez")
        child = dict(checked, kind="dojo-poison-acceptance", format=1, stopped=True, source=source,
                     log_counts=counts(), cases=[dict(name="rez", observation=o)])
        self.assertEqual(campaign._assess(child, "poison-rez", source), ([], []))
        forged = dict(child, ok=True, problems=[], plumbing_problems=[], behavior_problems=[])
        forged["cases"] = [dict(name="rez", observation=dict(o, raised=0))]
        plumbing, behavior = campaign._assess(forged, "poison-rez", source)
        self.assertTrue(plumbing or behavior)
        self.assertTrue(any("saved verdict" in p for p in plumbing))
        wrong_source = campaign._assess(dict(child, source=dict(revisions={"source": "other"})), "poison-rez", source)
        self.assertTrue(wrong_source[0])
        missing = campaign._assess(dict(child, cases=[]), "poison-rez", source)
        self.assertTrue(missing[0])

    def test_a_rez_campaign_needs_two_thirds_of_its_runs_exercised(self):
        source = dict(revisions={"source": "c"})
        started = dict(id=1, caster=2, target=7, spell=48950, at_ms=5000, cast_ms=8183, caster_unsafe=False, body_reached=True)
        group = LOG + REZ_START.format(id=1, unsafe=0) + "group_rez_cast guid=4 body=10 spell=48950\n"

        def campaign_of(exercised):
            flags, made = iter(exercised), []
            with tempfile.TemporaryDirectory() as folder:
                layout = SimpleNamespace(data=Path(folder))

                def child(layout, gate, log):
                    flag = next(flags)
                    made.append(flag)
                    o = observation("rez", token=f"t{len(made)}")
                    o.update(rez_starts=[dict(started)] if flag else [])
                    found = poison.log_counts(group if flag else LOG, 7)
                    checked = poison.verdict(o, found, token=o["token"], case="rez")
                    out = layout.data / "runs" / f"child-{len(made)}"
                    out.mkdir(parents=True)
                    report = json.loads(json.dumps(dict(checked, kind="dojo-poison-acceptance", format=1, stopped=True,
                                                        source=source, log_counts=found, out=str(out),
                                                        cases=[dict(name="rez", observation=o)])))
                    (out / "report.json").write_text(json.dumps(report), encoding="utf-8")
                    return report
                with (patch.object(campaign.world, "running", return_value=False),
                      patch.object(campaign.raids, "provenance", return_value=source),
                      patch.object(campaign, "_execute", side_effect=child)):
                    return campaign.run(layout, gate="poison-rez", runs=len(exercised), log=lambda _: None)
        passed = campaign_of([True, False, True])
        self.assertTrue(passed["ok"], passed["plumbing_problems"] + passed["behavior_problems"])
        short = campaign_of([True, False, False])
        self.assertFalse(short["ok"])
        self.assertIn("group rez cast in 1 of 3 runs, under the 2 needed: the rez case did not exercise its start check",
                      short["plumbing_problems"])


def with_moves(member, moves=None):
    """A member's movement counts: unless given, every exposure it began inside and did not lose moved (at 500 ms),
    and every exit of those has an estimate of 500 ms."""
    member.setdefault("still", 0)
    member.setdefault("moving_at_start", 0)
    member.setdefault("moved", member["started_inside"] - member["lost"] - member["still"] - member["moving_at_start"])
    member["moves"] = list(moves) if moves is not None else [500] * member["moved"]
    member.setdefault("estimates", [500] * min(member["answered"], member["moved"] + member["still"]))
    return member


def cloud_member(i, answers=None, moves=None, **changes):
    """One member's native clouds counts: 8 exposures, each begun inside and answered (the given exits, ms), each
    moved (the given first movements, else 500 ms)."""
    answers = list(answers if answers is not None else [900] * 8)
    member = dict(slot=i, guid=100 + i, exposures=len(answers), answered=len(answers), stayed=0, lost=0, died=0,
                  clear=0, unstarted=0, started_inside=len(answers), entries=0, answer_ms=sum(answers),
                  answer_ms2=sum(a * a for a in answers), answers=answers, inside_ms=950 * len(answers), hits=2)
    member.update(changes)
    return with_moves(member, moves)


def clouds(members=None, **changes):
    """The native clouds block of a clean run: 8 rounds of a cloud under each of the 9 members, every one answered."""
    members = members if members is not None else [cloud_member(i) for i in range(9)]
    block = dict(rounds=8, placed=sum(m["exposures"] for m in members), missing=0, aura_seen=True, hits=18,
                 damage=36000, member_ticks=9000, combat_ticks=6000, dummy_ticks=4000, round_ms=10000, life_ms=8000,
                 members=members)
    block.update(changes)
    return block


def clouds_observation(**changes):
    o = observation("clouds")
    o.update(slime_seen_samples=0, clouds=clouds())
    o.update(changes)
    return o


class CloudsTest(unittest.TestCase):
    """The humanizer's urgent case: clouds under every member of the owner's party while it fights a dummy."""

    def judge(self, o, text=""):
        return poison.verdict(o, poison.log_counts(text, 7), token="run", case="clouds")

    def test_a_clean_clouds_run_passes_with_no_slime_and_no_living_poison_window(self):
        result = self.judge(clouds_observation())
        self.assertTrue(result["ok"], result["problems"])
        summary = result["measured"]["clouds"]
        self.assertEqual((summary["exposures"], summary["answered"], summary["exposed_members"]), (72, 72, 9))
        self.assertAlmostEqual(summary["answer_ms"], 900.0)
        self.assertEqual((summary["answer_median_ms"], summary["answer_p90_ms"]), (900, 900))
        self.assertEqual((summary["move_median_ms"], summary["move_p90_ms"], summary["moving_at_start"]), (500, 500, 0))
        self.assertAlmostEqual(summary["inside_ms_per_exposure"], 950.0)
        # The fight is a covariate in the receipt, never a gate (M2, R-C).
        self.assertAlmostEqual(summary["combat_share"], 6000 / 9000)
        self.assertAlmostEqual(summary["dummy_share"], 4000 / 9000)
        idle = self.judge(clouds_observation(clouds=clouds(combat_ticks=0, dummy_ticks=0)))
        self.assertTrue(idle["ok"], idle["problems"])

    def test_members_staying_in_fail_the_candidate_only_over_the_share(self):
        # One stayed exposure in 72 (1.4%) is a channel that held its member, not the case's failure (M1).
        one = [cloud_member(i) for i in range(9)]
        one[3] = cloud_member(3, [900] * 7, exposures=8, stayed=1, started_inside=8)
        result = self.judge(clouds_observation(clouds=clouds(one)))
        self.assertTrue(result["ok"], result["problems"])
        two = [cloud_member(i) for i in range(9)]
        two[3] = cloud_member(3, [900] * 6, exposures=8, stayed=2, started_inside=8)
        result = self.judge(clouds_observation(clouds=clouds(two)))
        self.assertEqual(result["plumbing_problems"], [])
        self.assertTrue(any("stayed in a cloud until it went in 2 of 72" in p for p in result["behavior_problems"]),
                        result["behavior_problems"])
        died = self.judge(clouds_observation(deaths=[dict(slot=2, killer_entry=16363, at_ms=40000)]))
        self.assertIn("a member died", died["behavior_problems"])

    def test_a_cloud_lost_early_has_no_verdict_and_a_member_out_at_the_start_is_not_exposed(self):
        members = [cloud_member(i) for i in range(9)]
        members[0] = cloud_member(0, [900] * 7, exposures=8, lost=1, started_inside=8)
        members[1] = cloud_member(1, [], exposures=8, clear=8, inside_ms=0)
        summary = poison.clouds_summary(clouds(members))
        self.assertEqual((summary["exposures"], summary["lost"], summary["clear"]), (63, 1, 8))
        self.assertEqual(summary["exposed_members"], 8)
        # A member out at the start gives no answer of 0 to the quantiles.
        self.assertEqual(summary["answer_median_ms"], 900)

    def test_quantiles_are_nearest_rank(self):
        self.assertIsNone(poison._quantile([], 0.5))
        self.assertEqual(poison._quantile([5], 0.9), 5)
        values = list(range(1, 11))
        self.assertEqual((poison._quantile(values, 0.5), poison._quantile(values, 0.9)), (5, 9))
        self.assertEqual(poison._quantile(list(range(1, 101)), 0.9), 90)

    def test_a_case_that_did_not_happen_is_plumbing(self):
        unstarted = [cloud_member(i) for i in range(9)]
        for i in range(3):
            unstarted[i] = cloud_member(i, [900] * 7, exposures=8, unstarted=1)
        five = [cloud_member(i, [900] * 5) for i in range(9)]
        for changes, words in ((dict(rounds=5, members=five), "placed 45 clouds in 5 rounds"),
                               (dict(missing=3), "3 cloud summons were refused"),
                               (dict(aura_seen=False), "ever started its poison"),
                               (dict(members=unstarted), "3 clouds never started their poison")):
            block = clouds(changes.pop("members", None), **changes)
            result = self.judge(clouds_observation(clouds=block))
            self.assertFalse(result["ok"])
            self.assertTrue(any(words in p for p in result["plumbing_problems"]),
                            (changes, result["plumbing_problems"]))
        broken = clouds_observation()
        broken["clouds"]["members"] = broken["clouds"]["members"][:8]
        self.assertIn("invalid clouds", self.judge(broken)["plumbing_problems"])

    def test_an_inconsistent_clouds_block_is_invalid(self):
        # Outcomes must add up to exposures, exposures to the clouds placed, kept answers to the answered count (M3).
        self.assertTrue(poison.clouds_valid(clouds()))
        short = [cloud_member(i) for i in range(9)]
        short[2] = cloud_member(2, exposures=9)
        self.assertFalse(poison.clouds_valid(clouds(short, placed=72)))
        self.assertFalse(poison.clouds_valid(clouds(placed=70)))
        answers = [cloud_member(i) for i in range(9)]
        answers[4]["answers"] = [900] * 7
        self.assertFalse(poison.clouds_valid(clouds(answers)))
        self.assertFalse(poison.clouds_valid(clouds(combat_ticks=9001)))
        inside = [cloud_member(i) for i in range(9)]
        inside[5]["started_inside"] = 7
        self.assertFalse(poison.clouds_valid(clouds(inside)))
        clear = [cloud_member(i) for i in range(9)]
        clear[6] = cloud_member(6, [900] * 7, exposures=8, clear=1)
        self.assertTrue(poison.clouds_valid(clouds(clear)))
        # Movement counts add up to the exposures begun inside and not lost, the kept moves to the moved count.
        moving = [cloud_member(i) for i in range(9)]
        moving[1] = cloud_member(1, moved=6, still=1, moving_at_start=1, moves=[500] * 6)
        self.assertTrue(poison.clouds_valid(clouds(moving)))
        short = [cloud_member(i) for i in range(9)]
        short[1] = cloud_member(1, moved=6, still=1, moves=[500] * 6)
        self.assertFalse(poison.clouds_valid(clouds(short)))
        kept = [cloud_member(i) for i in range(9)]
        kept[1]["moves"] = [500] * 7
        self.assertFalse(poison.clouds_valid(clouds(kept)))

    def test_the_lanes_rules_still_hold_for_the_other_cases(self):
        o = observation("cross")
        o["slime_seen_samples"] = 0
        result = poison.verdict(o, counts(), token="run", case="cross")
        self.assertIn("no Living Poison slime was ever present near the party", result["plumbing_problems"])

    def test_the_native_fixture_sets_the_real_cloud_under_every_member_and_fights_a_dummy(self):
        source = NativeSourceTest.source
        geometry = (Path(__file__).resolve().parents[2] / "modules/mod-dojo/src/Lib/DojoPoisonGeometry.h").read_text(
            encoding="utf-8")
        self.assertIn("Cloud = 16363, CloudAura = 28158, CloudPoison = 28241, TrainingDummy = 31146", geometry)
        self.assertIn('how != "clouds"', source)
        self.assertIn("constexpr uint32 CloudRounds = 8,", source)
        self.assertEqual(poison.CLOUD_ROUNDS, 8)
        self.assertIn("DummyAttack(GET_PLAYERBOT_AI(p)).Begin(target)", source)
        # The case starts on every member present, alive and placed; the fight is a covariate (R-C).
        self.assertIn('Fail("clouds_party_not_placed")', source)
        self.assertNotIn("EngagedMembers", source)
        self.assertIn("dummyTicks += p->GetVictim() == target", source)
        self.assertIn("CloseCloud(track, Dojo::Poison::CloudClose::CloudGone)", source)
        # The reaction is the first move out: a new spline that ends outside the reach, or farther from the centre.
        self.assertIn("p->movespline->GetId() != track.startSpline", source)
        self.assertIn("Dojo::Poison::MovesOut(track.startDist, nowDist,", source)
        self.assertIn("Dojo::Poison::MovingOut(splineActive, destDist, reach)", source)
        self.assertIn("if (Dojo::Poison::CloudJudged(e, outcome))", source)
        # Inside is the cloud's own hit test (its spell script's IsWithinDist3d with no extra distance).
        self.assertIn("cloud->IsWithinDist3d(p, 0.f)", source)
        self.assertIn('{"clouds", cloudsJson}', source)
        self.assertIn("attacker->GetEntry() == Dojo::Poison::Cloud", source)


class CloudsRunTest(unittest.TestCase):
    setUp, start, stop, retain, ra = RunTest.setUp, RunTest.start, RunTest.stop, RunTest.retain, RunTest.ra

    def test_the_clouds_case_loads_no_mechanic_table(self):
        self.log_text = ""
        o = clouds_observation(token="dojo-x")
        self.client = FakeClient([o])
        with patch.object(poison.uuid, "uuid4", return_value=SimpleNamespace(hex="x")):
            report = poison.run(self.layout, case="clouds", log=lambda _: None)
        self.assertTrue(report["ok"], report.get("problems"))
        self.mocks["feed"].assert_not_called()
        self.assertTrue(any(c == "dojo poison start dojo-x clouds" for c in self.client.sent))



def follow_member(i, moves=None, still=0, moving=0, lost=0):
    """One member's native follow counts: 8 legs, each begun at rest and followed (the given first moves, else 600 ms)."""
    moves = list(moves if moves is not None else [600] * (8 - still - moving - lost))
    return dict(slot=i, guid=100 + i, starts=len(moves) + still + moving + lost, moved=len(moves), still=still,
                moving=moving, lost=lost, open=False, moves=moves)


def follow_block(members=None, **changes):
    """The native follow block of a clean run: 8 legs walked, every member followed every one."""
    block = dict(legs=8, planned=8, leg_walk_ms=[2200] * 8, leg_window_ms=[10250] * 8, stop_ms=8000,
                 member_ticks=9000, combat_ticks=0,
                 members=members if members is not None else [follow_member(i) for i in range(9)])
    block.update(changes)
    return block


def follow_observation(**changes):
    o = observation("follow")
    o.update(slime_seen_samples=0, follow=follow_block())
    o.update(changes)
    return o


class FollowTest(unittest.TestCase):
    """The humanizer's follow case: the owner walks his addN party a leg at a time, away from every hazard."""

    def judge(self, o, text=""):
        return poison.verdict(o, poison.log_counts(text, 7), token="run", case="follow")

    def test_a_clean_walk_passes_with_no_slime_and_no_living_poison_window(self):
        result = self.judge(follow_observation())
        self.assertTrue(result["ok"], result["problems"])
        summary = result["measured"]["follow"]
        self.assertEqual((summary["legs"], summary["starts"], summary["moved"], summary["timed"]), (8, 72, 72, 72))
        self.assertEqual((summary["start_median_ms"], summary["start_p90_ms"], summary["still"]), (600, 600, 0))
        self.assertEqual(summary["combat_share"], 0)

    def test_a_member_still_walking_in_is_not_timed_and_a_never_moved_start_sorts_above_every_measured_one(self):
        members = [follow_member(i) for i in range(9)]
        members[0] = follow_member(0, [600] * 6, moving=2)
        members[1] = follow_member(1, [600] * 6 + [10240], still=1)
        windows = [10250, 10200, 10230, 10210, 10260, 10190, 10220, 10240]
        summary = poison.follow_summary(follow_block(members, leg_window_ms=windows), tick_ms=50)
        self.assertEqual((summary["starts"], summary["moving"], summary["still"], summary["timed"]), (72, 2, 1, 70))
        # The longest leg window (walk + stop, as observed) plus one world tick: above every measured start, each of
        # which ends inside its own leg's window, never at a guessed constant.
        self.assertEqual(summary["still_ms"], 10260 + 50)
        self.assertGreater(summary["still_ms"], max(summary["moves"]))
        self.assertEqual(summary["start_p90_ms"], 600)
        self.assertEqual(poison.follow_summary(follow_block(members, leg_window_ms=windows), tick_ms=None)["still_ms"],
                         10261)
        self.assertFalse(hasattr(poison, "FOLLOW_STILL_MS"))

    def test_members_that_never_follow_fail_the_candidate_only_over_the_share(self):
        one = [follow_member(i) for i in range(9)]
        one[3] = follow_member(3, [600] * 7, still=1)
        self.assertTrue(self.judge(follow_observation(follow=follow_block(one)))["ok"])
        two = [follow_member(i) for i in range(9)]
        two[3] = follow_member(3, [600] * 6, still=2)
        result = self.judge(follow_observation(follow=follow_block(two)))
        self.assertEqual(result["plumbing_problems"], [])
        self.assertTrue(any("never followed the owner's leg in 2 of 72" in p for p in result["behavior_problems"]),
                        result["behavior_problems"])
        died = self.judge(follow_observation(deaths=[dict(slot=2, killer_entry=0, at_ms=40000)]))
        self.assertIn("a member died", died["behavior_problems"])

    def test_a_walk_that_did_not_happen_where_the_hold_can_act_is_plumbing(self):
        for changes, words in ((dict(follow=follow_block(legs=5, leg_walk_ms=[2200] * 5, leg_window_ms=[10250] * 5,
                                                          members=[follow_member(i, [600] * 5) for i in range(9)])),
                                "walked 5 of 8 legs"),
                               (dict(follow=follow_block(combat_ticks=40)), "fought on the walk"),
                               (dict(slime_seen_samples=3), "came within 70 yards of the walk"),
                               (dict(follow=follow_block([follow_member(i, [], moving=8) for i in range(9)])),
                                "no member stood at rest")):
            result = self.judge(follow_observation(**changes))
            self.assertFalse(result["ok"])
            self.assertTrue(any(words in p for p in result["plumbing_problems"]), (words, result["plumbing_problems"]))
        broken = follow_observation()
        broken["follow"]["members"] = broken["follow"]["members"][:8]
        self.assertIn("invalid follow", self.judge(broken)["plumbing_problems"])
        self.assertIn("invalid follow", self.judge(follow_observation(follow=None))["plumbing_problems"])

    def test_an_inconsistent_follow_block_is_invalid(self):
        self.assertTrue(poison.follow_valid(follow_block()))
        starts = [follow_member(i) for i in range(9)]
        starts[2]["starts"] = 7
        self.assertFalse(poison.follow_valid(follow_block(starts)))
        kept = [follow_member(i) for i in range(9)]
        kept[4]["moves"] = [600] * 7
        self.assertFalse(poison.follow_valid(follow_block(kept)))
        self.assertFalse(poison.follow_valid(follow_block(combat_ticks=9001)))
        self.assertFalse(poison.follow_valid(follow_block(leg_walk_ms=[2200] * 6)))
        self.assertFalse(poison.follow_valid(follow_block(leg_window_ms=[10250] * 6)))
        self.assertFalse(poison.follow_valid(follow_block(leg_window_ms=None)))
        self.assertFalse(poison.follow_valid(follow_block(legs=9)))
        # A leg under way (a mid-run status): one leg not yet walked, and each member's leg still open.
        open_legs = [dict(follow_member(i, [600] * 7), starts=8, open=True) for i in range(9)]
        self.assertTrue(poison.follow_valid(follow_block(open_legs, leg_walk_ms=[2200] * 7, leg_window_ms=[10250] * 7)))
        # Walked and standing, before the next leg sets out: all 8 walks, 7 windows closed.
        self.assertTrue(poison.follow_valid(follow_block(open_legs, leg_window_ms=[10250] * 7)))
        self.assertFalse(poison.follow_valid(follow_block([dict(m, open="no") for m in open_legs])))

    def test_the_lanes_rules_still_hold_for_the_crossing(self):
        o = observation("cross")
        o["slime_seen_samples"] = 0
        self.assertIn("no Living Poison slime was ever present near the party",
                      poison.verdict(o, counts(), token="run", case="cross")["plumbing_problems"])

    def test_the_native_fixture_walks_the_owner_with_stock_follow_under_him(self):
        source = NativeSourceTest.source
        geometry = (Path(__file__).resolve().parents[2] / "modules/mod-dojo/src/Lib/DojoPoisonGeometry.h").read_text(
            encoding="utf-8")
        self.assertIn('how != "follow"', source)
        # His addN habits (stock follow under him, the arrow formation), never the filled raid's `-follow`.
        self.assertIn('if (scenario == "follow" || scenario == "lead-cross") Leeroy::Guild::RaidHabits(p, human);',
                      source)
        self.assertIn('#include "Guild/RaidAssembly.h"', source)
        # No clear in this case, and the owner walks by the server's own movement, not a teleport.
        follow_branch = source[source.index('if (scenario == "follow")\n'):source.index("DungeonClear(human, true);")]
        self.assertIn("PlaceWalk(human);", follow_branch)
        self.assertIn("human->GetMotionMaster()->MovePoint(0, to.x, to.y, to.z, FORCED_MOVEMENT_RUN);", source)
        # A start is timed from his first step to the member's first move; a facing turn is no move.
        self.assertIn("FollowBegin(FollowAtRest(splineActive, p->GetExactDist2d(dest.x, dest.y)), now.away, now.busy,",
                      source)
        self.assertIn("FollowMoves(splineActive && p->movespline->GetId() != legSpline[i],", source)
        # And from the member's own fall-behind: stock follow's own test on its formation spot, unfiltered (the hazard
        # filter's call would arm the humanizer's gate), every tick until its first move.
        self.assertIn('GetValue<Formation*>("formation")->Get()', source)
        self.assertIn("p->GetDistance(loc.GetPositionX(), loc.GetPositionY(), loc.GetPositionZ()) > "
                      "formation->GetMaxDistance()", source)
        self.assertNotIn("SafeFollowSpot", source)
        self.assertIn("FollowSample(legs[i], FollowNow(p, FollowMoves(", source)
        # What kept it busy: seated, a drink's aura (which a stand removes), a cast, a channel.
        self.assertIn("AURA_INTERRUPT_FLAG_NOT_SEATED", source)
        self.assertIn("FollowBusy(!p->IsStandState(), drinking, casting, channel != nullptr)", source)
        # Each closed start's record and the arrived count reach the block; last_action is the buffer's tail.
        self.assertIn('{"arrived", followArrived[i]}', source)
        self.assertIn('{"records", records}', source)
        self.assertIn('{"fall_ms", r.fallMs}', source)
        self.assertIn('{"carried", r.carried}', source)
        self.assertIn('{"busy_hold", r.busyHold}, {"busy_last_ms", r.busyLastMs}', source)
        self.assertNotIn("busy_start", source)
        self.assertIn("Dojo::Poison::LastActionTail(ai->GetCurrentEngine()->GetLastAction(), 80)", source)
        self.assertNotIn(".substr(0, 80)", source)
        self.assertIn('{"follow", followJson}', source)
        self.assertIn("inline constexpr std::uint32_t WalkLegs = 8;", geometry)
        self.assertEqual(poison.FOLLOW_LEGS, 8)
        self.assertIn("constexpr uint32 WalkFirstMs = 5000, WalkStopMs = 8000,", source)
        # Each closed leg's full observed window, from his set-out to the next (or the end).
        self.assertIn("legWindowMs.push_back(observeMs - legStartMs);", source)
        self.assertIn('{"leg_window_ms", legWindowMs}', source)


def follow_record(leg, end="moved", setout=600, fall=430, busy_fall=0, busy_hold=0, busy_last=-1, casts=(),
                  carried=False):
    """One closed start in the fall-behind format, as DojoPoison.cpp's Status writes it: by default the member's spot
    passed the stop 430 ms after his set-out and it moved at 600 (170 ms after its own fall-behind), free throughout."""
    return dict(leg=leg, end=end, setout_ms=setout, fall_ms=fall, carried=carried, busy_fall=busy_fall,
                busy_hold=busy_hold, busy_last_ms=busy_last, casts=[dict(spell=s, at_ms=a) for s, a in casts],
                cast_count=len(casts))


def follow_member_fb(i, records=None):
    """One member in the fall-behind format: its records (default 8 legs, each followed) and the counts they make."""
    records = records if records is not None else [follow_record(leg) for leg in range(8)]
    ends = {e: sum(1 for r in records if r["end"] == e) for e in ("moved", "still", "arrived", "moving", "lost")}
    return dict(slot=i, guid=100 + i, starts=len(records), open=False,
                moves=[r["setout_ms"] for r in records if r["end"] == "moved"], records=records, **ends)


def fb_members(changes=None):
    """Nine members in the fall-behind format, with `changes[(slot, leg)]` in place of the default record."""
    return [follow_member_fb(i, [(changes or {}).get((i, leg)) or follow_record(leg) for leg in range(8)])
            for i in range(9)]


class FollowFallBehindTest(unittest.TestCase):
    """The instrument fix (PM, after 1215b): each start timed from the member's own fall-behind, arrived legs apart,
    busy starts and casts begun in the hold recorded; the set-out timing kept beside it."""

    def test_each_start_is_read_from_its_own_fall_behind_with_the_set_out_beside_it(self):
        members = fb_members({
            # The turnaround: re-armed, timed from the last fall-behind.
            (0, 4): follow_record(4, setout=2300, fall=2050),
            # The tank drinks through the leg: never moved, busy at its fall-behind and at the close.
            (1, 3): follow_record(3, end="still", setout=10250, fall=430, busy_fall=3, busy_hold=3, busy_last=10250),
            # A healer's spot came back inside the stop and stayed: arrived, not timed.
            (2, 5): follow_record(5, end="arrived", setout=10250, fall=-1),
            # The warlock conjures inside its hold and moves once it is done.
            (3, 2): follow_record(2, setout=4630, fall=430, busy_hold=4, busy_last=3580, casts=[(47878, 600)]),
            # The priest never reached its spot in the last leg: carried over, its outcome counted, never timed.
            (6, 6): follow_record(6, setout=2200, fall=0, carried=True),
        })
        summary = poison.follow_summary(follow_block(members), tick_ms=50)
        self.assertEqual(summary["format"], "fall_behind")
        self.assertEqual((summary["moved"], summary["still"], summary["arrived"], summary["carried"]), (70, 1, 1, 1))
        # The set-out readout, beside it: arrived is not a start, still sorts above every measured one.
        self.assertEqual((summary["timed"], summary["start_median_ms"]), (71, 600))
        # From the member's own fall-behind: 170 ms for the default starts, 250 for the turnaround, the drinking
        # tank's hold to the close (9820), the warlock's 4200; the carried start is not timed.
        self.assertEqual(summary["own_timed"], 70)
        self.assertNotIn(2200, summary["own"])
        self.assertIn(250, summary["own"])
        self.assertIn(9820, summary["own"])
        self.assertIn(4200, summary["own"])
        self.assertEqual((summary["own_median_ms"], summary["members_own_timed"]), (170, 9))
        self.assertEqual((summary["busy"], summary["casts_in_hold"]), (2, 1))
        record = next(r for r in summary["records"] if r["guid"] == 103 and r["leg"] == 2)
        # Busy in its hold (casting until 3580), free on the tick that saw it move: a busy start.
        self.assertEqual((record["own_ms"], record["busy"], record["cast_count"]), (4200, True, 1))
        carried = next(r for r in summary["records"] if r["guid"] == 106 and r["leg"] == 6)
        self.assertEqual((carried["end"], carried["own_ms"]), ("moved", None))
        arrived = next(r for r in summary["records"] if r["end"] == "arrived")
        self.assertIsNone(arrived["own_ms"])

    def test_an_arrived_leg_is_not_a_never_moved_start_in_the_case_s_own_rule(self):
        members = fb_members({(2, 5): follow_record(5, end="arrived", setout=10250, fall=-1),
                              (4, 5): follow_record(5, end="arrived", setout=10250, fall=-1),
                              (1, 3): follow_record(3, end="still", setout=10250)})
        result = poison.verdict(follow_observation(follow=follow_block(members)), poison.log_counts("", 7), token="run",
                                case="follow")
        self.assertTrue(result["ok"], result["problems"])  # 1 never moved of 70, not 3 of 72
        self.assertEqual(result["measured"]["follow"]["still"], 1)

    def test_a_move_whose_spot_never_left_the_stop_has_no_fall_behind_to_time_it_from(self):
        members = fb_members({(5, 0): follow_record(0, setout=90, fall=-1)})
        summary = poison.follow_summary(follow_block(members), tick_ms=50)
        self.assertEqual((summary["moved"], summary["own_timed"], summary["moved_unanchored"]), (72, 71, 1))
        self.assertIn(90, summary["moves"])  # still timed from his set-out

    def test_a_block_from_before_the_fix_is_read_from_his_set_out_only(self):
        summary = poison.follow_summary(follow_block(), tick_ms=50)
        self.assertEqual(summary["format"], "setout")
        self.assertEqual((summary["own_timed"], summary["own"], summary["records"], summary["arrived"]),
                         (0, [], [], None))
        self.assertEqual(summary["start_median_ms"], 600)

    def test_an_inconsistent_fall_behind_block_is_invalid(self):
        self.assertTrue(poison.follow_valid(follow_block(fb_members())))
        self.assertTrue(poison.follow_valid(follow_block()))  # before the fix: no records, no arrived
        for broken in (
                # an end the fixture never writes
                lambda m: m[0]["records"][0].update(end="late"),
                # the records do not add up to the closed starts
                lambda m: m[1]["records"].pop(),
                # the counts disagree with the records
                lambda m: m[2].update(moved=7, still=1),
                # a fall-behind after the start it times
                lambda m: m[3]["records"][0].update(fall_ms=700),
                # a fall-behind below -1, a busy value past its bits, a cast count under the casts kept
                lambda m: m[4]["records"][0].update(fall_ms=-2),
                lambda m: m[5]["records"][0].update(busy_hold=16),
                # a busy hold with no last busy tick, a last busy tick with nothing seen, one before the fall-behind,
                # and one on or after the tick that saw the move
                lambda m: m[5]["records"][1].update(busy_hold=4),
                lambda m: m[5]["records"][2].update(busy_last_ms=500),
                lambda m: m[5]["records"][3].update(busy_hold=4, busy_last_ms=400),
                lambda m: m[5]["records"][4].update(busy_hold=4, busy_last_ms=600),
                # carried over, but with a fall-behind inside this leg, or arrived
                lambda m: m[6]["records"][1].update(carried=True),
                lambda m: m[6]["records"][2].update(carried=True, fall_ms=0, end="arrived"),
                # a record from round 0's format (busy at the start)
                lambda m: [r.update(busy_start=0) or r.pop("busy_hold") for r in m[2]["records"]],
                lambda m: m[6]["records"][0].update(casts=[dict(spell=1, at_ms=500)], cast_count=0),
                # a member from before the fix among members after it
                lambda m: m.__setitem__(7, follow_member(7)),
                # the kept first moves disagree with the moved records
                lambda m: m[8]["records"][0].update(setout_ms=650)):
            members = fb_members()
            broken(members)
            self.assertFalse(poison.follow_valid(follow_block(members)), broken)


class FollowRunTest(unittest.TestCase):
    setUp, start, stop, retain, ra = RunTest.setUp, RunTest.start, RunTest.stop, RunTest.retain, RunTest.ra

    def test_the_follow_case_loads_no_mechanic_table(self):
        self.log_text = ""
        self.client = FakeClient([follow_observation(token="dojo-x")])
        with patch.object(poison.uuid, "uuid4", return_value=SimpleNamespace(hex="x")):
            report = poison.run(self.layout, case="follow", log=lambda _: None)
        self.assertTrue(report["ok"], report.get("problems"))
        self.mocks["feed"].assert_not_called()
        self.assertTrue(any(c == "dojo poison start dojo-x follow" for c in self.client.sent))


ROUTES = ("living_poison_routes map=533 instance=7 attempts=40 path_rejected=12 end_rejected=0 collision_rejected=0 "
          "budget_rejected=0 waits=6 rejected_types=4 max_height_error_mm=310 held_refused=0 held_shut=4 held_threat=2 "
          "hold_max_ms={hold} held_members=3 hold_at=3165,-3172,294 yielded=30 yielded_shut=6 ray_skipped=55\n")
# The routes line of a build from before the hold counters (fc56544b, the red baseline): its refusals only.
OLDER_ROUTES = ("living_poison_routes map=533 instance=7 attempts=40 path_rejected=12 end_rejected=0 "
                "collision_rejected=0 budget_rejected=0 waits=6 rejected_types=4 max_height_error_mm=310\n")


def lead_track():
    """A member's first two samples in the lead: at rest on its clamp while follow wants it on with a lane 1 slime 14
    yards off, then a walk round with it 16 yards off."""
    return [dict(ms=50, at=[3113.3, -3162.3], spline=False, dest=None, motion=0, busy=0, away=True, slime=14.2, lane=1,
                 slimes_near=1),
            dict(ms=1050, at=[3112.1, -3163.0], spline=True, dest=[3097.0, -3173.0], motion=8, busy=0, away=True,
                 slime=16.0, lane=1, slimes_near=1)]


def lead_member(i, ledge=True, hold=900, near=4000, cut=600, combat=0, combat_from=-1):
    return dict(slot=i, guid=100 + i, ledge=ledge, hold_max_ms=hold, hold_at=[3165.0, -3172.0], near_ms=near,
                cut_ms=cut, combat_ms=combat, combat_from_ms=combat_from, track=lead_track())


def lead_route(**changes):
    """The lead route's clear: his own path of 14 points (PATHFIND_NORMAL) in the instance's spawn mode 0 (10-player),
    two of the trash in its band killed at set-down, none alive when the lead began."""
    route = dict(band_yards=25.0, stop_yards=40.0, path_type=1, path_points=14, spawn_mode=0,
                 cleared=[dict(entry=16018, guid=128082, spawn_mask=3), dict(entry=16022, guid=128098, spawn_mask=3)],
                 live=[])
    route.update(changes)
    return route


def lead_block(members=None, **changes):
    """The native lead block of a clean run: the party was set down 14.5 s into the wait for the lanes, with a lane 1
    slime 31.2 yards down its walk and 6 slimes seen at once; the lead began with every member clamped against the
    trench's ledge and him across it, he stood there 10 s, walked once to his stop, and every member stood near him 4 s
    after it, none held longer than 0.9 s; in the lead, the navmesh cut short the leg toward a member's follow spot
    while stock follow wanted it on for 0.6 s of each member's lead."""
    members = members if members is not None else [lead_member(i) for i in range(9)]
    block = dict(set_out=True, stop_ms=21000, moves=1, walk_ms=10000, ledge_members=sum(m["ledge"] for m in members),
                 stop=[3050.0, -3136.0], probe_yards=4.0, hold_limit_ms=3000, near_yards=10.0, near_within_ms=15000,
                 slime_wait_ms=14500, slime_along=31.2, slimes_seen=6, slime_from_yards=30.0, slime_to_yards=33.0,
                 combat=[], route=lead_route(), members=members)
    block.update(changes)
    return block


def lead_observation(token="run", **changes):
    o = observation("lead-cross", token=token)
    o.update(lead=lead_block())
    o.update(changes)
    return o


class LeadCrossTest(unittest.TestCase):
    """The owner's own lead from the hall's ledge across the lanes' ends: a hold is for a slime, never the navmesh."""

    def judge(self, o, text=LOG + ROUTES.format(hold=1800)):
        return poison.verdict(o, poison.log_counts(text, 7), token="run", case="lead-cross")

    def test_a_clean_lead_passes_and_reports_the_filter_s_own_holds(self):
        result = self.judge(lead_observation())
        self.assertTrue(result["ok"], result["problems"])
        summary = result["measured"]["lead"]
        self.assertEqual((summary["ledge_members"], summary["hold_max_ms"], summary["held_over_limit"],
                          summary["near_max_ms"], summary["not_near"], summary["cut_ms"], summary["cut_members"]),
                         (9, 900, 0, 4000, 0, 5400, 9))
        # Each member's track of the lead reaches the report as the fixture took it, with the wait for the lanes and
        # the members a slime was within the moving leg's 20 yards of when the lead began.
        self.assertEqual([m["track"] for m in summary["members"]], [lead_track()] * 9)
        self.assertEqual((summary["slime_wait_ms"], summary["slime_along"], summary["slimes_seen"],
                          summary["slime_reach_members"]), (14500, 31.2, 6, 9))
        members = [lead_member(i) for i in range(9)]
        for m in members[:3]:
            m["track"][0].update(slime=24.0, slimes_near=0)
        members[3]["track"][0].update(slime=None, lane=0, slimes_near=0)
        self.assertEqual(poison.lead_summary(lead_block(members))["slime_reach_members"], 5)
        self.assertEqual(result["measured"]["routes"], dict(
            routes_windows=1, hold_max_ms=1800, rejected_types=4, path_rejected=12, waits=6, held_refused=0,
            held_shut=4, held_threat=2, yielded=30, yielded_shut=6, ray_skipped=55))
        # A build from before the counters logs only its refusals: the cut-short paths are the evidence, and the
        # fixture's own hold rule stands.
        older = self.judge(lead_observation(), text=LOG + OLDER_ROUTES)
        self.assertTrue(older["ok"], older["problems"])
        self.assertIsNone(older["measured"]["routes"]["hold_max_ms"])

    def test_a_member_held_over_three_seconds_fails_the_candidate(self):
        members = [lead_member(i) for i in range(9)]
        members[4] = lead_member(4, hold=3001)
        result = self.judge(lead_observation(lead=lead_block(members)))
        self.assertEqual(result["plumbing_problems"], [])
        self.assertTrue(any("1 members stood still" in p and "3001 ms" in p for p in result["behavior_problems"]),
                        result["behavior_problems"])
        self.assertTrue(self.judge(lead_observation(lead=lead_block([lead_member(i, hold=3000) for i in range(9)])))["ok"])
        # mod-leeroy's own count of a filter hold fails it too, whatever the fixture saw.
        filtered = self.judge(lead_observation(), text=LOG + ROUTES.format(hold=3400))
        self.assertTrue(any("hazard filter held a member 3400 ms" in p for p in filtered["behavior_problems"]),
                        filtered["behavior_problems"])

    def test_every_member_must_come_near_him_within_fifteen_seconds_of_his_stop(self):
        members = [lead_member(i) for i in range(9)]
        members[2] = lead_member(2, near=15001)
        members[7] = lead_member(7, near=-1)
        result = self.judge(lead_observation(lead=lead_block(members)))
        self.assertEqual(result["plumbing_problems"], [])
        self.assertIn("2 members were not within 10 yards of him within 15 s of his stop", result["behavior_problems"])
        self.assertIsNone(result["measured"]["lead"]["near_max_ms"])
        edge = [lead_member(i, near=15000) for i in range(9)]
        self.assertTrue(self.judge(lead_observation(lead=lead_block(edge)))["ok"])

    def test_a_hit_or_a_death_fails_the_lead(self):
        hit = self.judge(lead_observation(poison_hit_events=1))
        self.assertIn("a member took Living Poison damage", hit["behavior_problems"])
        died = self.judge(lead_observation(deaths=[dict(slot=3, killer_entry=16027, at_ms=9000, by_living_poison=True)]))
        self.assertIn("a member died to the Living Poison", died["behavior_problems"])

    def test_a_fight_in_the_lead_is_plumbing_never_a_verdict(self):
        # 2026-12-22: on 05b95829 every member's "hold" was a fight with Construct-quarter trash the lead route crossed
        # (Sludge Belcher 16029, Bile Retcher 16018), and LeadHeld has no combat term: a fight says nothing of follow.
        fights = [dict(entry=16029, guid=97736, first_ms=28100), dict(entry=16018, guid=128082, first_ms=32200)]
        members = [lead_member(i, hold=14000, near=-1, combat=16500, combat_from=25500 + 500 * i) for i in range(9)]
        result = self.judge(lead_observation(lead=lead_block(members, combat=fights)))
        self.assertFalse(result["ok"])
        self.assertEqual([p for p in result["plumbing_problems"] if p.startswith("lead_combat")],
                         ["lead_combat: 9 members fought in the lead, the first from 25.5 s (16029 guid 97736 at 28.1 s, "
                          "16018 guid 128082 at 32.2 s): a fight is never a verdict on follow"])
        self.assertEqual(result["behavior_problems"], [])
        # The readout carries each member's combat time, the members that fought and what they fought.
        summary = result["measured"]["lead"]
        self.assertEqual([m["combat_ms"] for m in summary["members"]], [16500] * 9)
        self.assertEqual([m["combat_from_ms"] for m in summary["members"]], [25500 + 500 * i for i in range(9)])
        self.assertEqual((summary["combat_ms"], summary["combat_members"], summary["combat"]), (148500, 9, fights))
        # One member's one tick is a fight too.
        one = [lead_member(i) for i in range(9)]
        one[6] = lead_member(6, combat=17, combat_from=40000)
        single = self.judge(lead_observation(lead=lead_block(one, combat=[dict(entry=16022, guid=128098,
                                                                            first_ms=40000)])))
        self.assertIn("lead_combat: 1 members fought in the lead, the first from 40.0 s (16022 guid 128098 at 40.0 s): "
                      "a fight is never a verdict on follow", single["plumbing_problems"])
        # A clean lead reports no fight.
        clean = self.judge(lead_observation())
        self.assertTrue(clean["ok"], clean["problems"])
        self.assertEqual((clean["measured"]["lead"]["combat_ms"], clean["measured"]["lead"]["combat_members"],
                          clean["measured"]["lead"]["combat"]), (0, 0, []))

    def test_the_lead_route_s_clear_is_reported_and_a_survivor_or_a_foreign_spawn_is_plumbing(self):
        result = self.judge(lead_observation())
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["measured"]["lead"]["route"], lead_route())
        # A trash creature alive in the band when the lead began: the native run fails, with what lived.
        live = lead_route(live=[dict(entry=16029, guid=128136), dict(entry=16022, guid=128097)])
        unset = [lead_member(i, ledge=False, near=-1, cut=0) for i in range(9)]
        failed = self.judge(lead_observation(failure="lead_route_live", lead=lead_block(
            unset, set_out=False, stop_ms=-1, moves=0, walk_ms=-1, route=live)))
        self.assertEqual(failed["plumbing_problems"], ["native fixture failure: lead_route_live (16029 guid 128136, "
                                                       "16022 guid 128097)"])
        # A creature the clear killed that is no spawn of this instance's difficulty (spawnMask checked, not assumed).
        foreign = lead_route(cleared=[dict(entry=16018, guid=361320, spawn_mask=4)])
        result = self.judge(lead_observation(lead=lead_block(route=foreign)))
        self.assertIn("lead_route_spawn_mask: 16018 guid 361320 (spawn mask 4) is no spawn of the instance's spawn mode 0",
                      result["plumbing_problems"])
        # A clear that killed nothing did not run where the trash is.
        nothing = self.judge(lead_observation(lead=lead_block(route=lead_route(cleared=[]))))
        self.assertIn("the lead route's clear killed no trash", nothing["plumbing_problems"])

    def test_a_run_that_met_no_ledge_or_never_reached_his_stop_is_plumbing(self):
        few = [lead_member(i, ledge=i < 4) for i in range(9)]
        cases = ((dict(lead=lead_block(few)), "4 of 9 members stood against the ledge"),
                 (dict(lead=lead_block([lead_member(i, near=-1) for i in range(9)], stop_ms=-1, moves=3)),
                  "never reached his stop"),
                 (dict(lead=lead_block([lead_member(i, cut=0) for i in range(9)])),
                  "no member met a navmesh refusal in the lead"),
                 (dict(lead=lead_block([lead_member(i, ledge=False, near=-1, cut=0) for i in range(9)], set_out=False,
                                       stop_ms=-1, moves=0, walk_ms=-1)), "lead never began"),
                 (dict(lead=lead_block([lead_member(i, near=-1) for i in range(9)], stop_ms=-1, moves=0, walk_ms=-1)),
                  "never reached his stop"),
                 (dict(slime_seen_samples=0), "no Living Poison slime"),
                 (dict(lead=None), "invalid lead"))
        for changes, words in cases:
            result = self.judge(lead_observation(**changes))
            self.assertFalse(result["ok"])
            self.assertTrue(any(words in p for p in result["plumbing_problems"]), (words, result["plumbing_problems"]))
        windowless = self.judge(lead_observation(), text="")
        self.assertTrue(any("never logged living_poison_minute" in p for p in windowless["plumbing_problems"]))

    def test_a_run_mod_leeroy_saw_no_navmesh_refusal_in_is_plumbing(self):
        # Review r1 I3: the fixture probes toward his stop only; the filter tests each member's formation spot as he
        # runs, so its own lines must show the refusal too.
        fixed = ROUTES.format(hold=1800)
        cases = ((LOG, "logged no living_poison_routes"),
                 (LOG + OLDER_ROUTES.replace("rejected_types=4", "rejected_types=8"), "show no navmesh refusal"),
                 (LOG + OLDER_ROUTES.replace("path_rejected=12", "path_rejected=0"), "show no navmesh refusal"),
                 (LOG + fixed.replace("rejected_types=4", "rejected_types=8").replace("yielded=30", "yielded=0"),
                  "show no navmesh refusal"),
                 (LOG + fixed.replace("held_shut=4", "held_shut=0").replace("held_threat=2", "held_threat=0")
                  .replace("yielded=30", "yielded=0"), "never gave a walk back"),
                 # The PM's bar for #659 (2026-12-20): on a build that logs yields, both kinds are needed. A walk
                 # given back with no cut-short path counted, or holds with no walk given back, is not the fix seen.
                 (LOG + fixed.replace("path_rejected=12", "path_rejected=0"), "show no navmesh refusal"),
                 (LOG + fixed.replace("rejected_types=4", "rejected_types=8"), "show no navmesh refusal"),
                 (LOG + fixed.replace("held_shut=4", "held_shut=0").replace("held_threat=2", "held_threat=0")
                  .replace("yielded=30", "yielded=0").replace("held_refused=0", "held_refused=3"),
                  "never gave a walk back"),
                 (LOG + fixed.replace("yielded=30", "yielded=0"), "never gave a walk back"))
        for text, words in cases:
            result = self.judge(lead_observation(), text=text)
            self.assertFalse(result["ok"])
            self.assertTrue(any(words in p for p in result["plumbing_problems"]), (words, result["plumbing_problems"]))
        # A cut-short path and a walk given back together are the evidence; a build from before the yield counters
        # (the red baseline) has only the cut to show.
        self.assertTrue(self.judge(lead_observation(), text=LOG + fixed)["ok"])
        self.assertTrue(self.judge(lead_observation(), text=LOG + OLDER_ROUTES)["ok"])

    def test_an_inconsistent_lead_block_is_invalid(self):
        self.assertTrue(poison.lead_valid(lead_block()))
        for broken in (
                lambda b: b.update(ledge_members=8),                       # the count disagrees with the rows
                lambda b: b.update(hold_limit_ms=5000),                    # the native limit drifted from the verdict's
                lambda b: b.update(near_yards=12.0),
                lambda b: b["members"].pop(),
                lambda b: b["members"][0].update(slot=4),
                lambda b: b["members"][1].update(hold_max_ms=-5),
                lambda b: b["members"][2].update(near_ms=-2),
                lambda b: b["members"][3].update(hold_at=[1.0]),
                lambda b: b["members"][4].update(ledge="yes"),
                lambda b: b["members"][5].update(cut_ms=-1),
                lambda b: b["members"][6].update(cut_ms=0.5),
                lambda b: b["members"][6].update(combat_ms=-1),
                lambda b: b["members"][6].update(combat_ms=0.5),
                lambda b: b["members"][6].pop("combat_ms"),
                lambda b: b["members"][6].update(combat_from_ms=-2),
                lambda b: b["members"][6].update(combat_ms=500),            # combat time with no time it began
                lambda b: b["members"][6].update(combat_from_ms=3000),      # a time it began with no combat time
                lambda b: b.pop("combat"),
                lambda b: b.update(combat={}),
                lambda b: b.update(combat=[dict(entry=16029, guid=97736)]),
                lambda b: b.update(combat=[dict(entry=0, guid=97736, first_ms=100)]),
                lambda b: b.update(combat=[dict(entry=16029, guid=97736, first_ms=-1)]),
                lambda b: b.update(combat=[dict(entry=16029, guid="97736", first_ms=100)]),
                # a creature fought with no member in combat
                lambda b: b.update(combat=[dict(entry=16029, guid=97736, first_ms=100)]),
                lambda b: b.pop("route"),
                lambda b: b["route"].update(band_yards=30.0),              # the native band drifted from the verdict's
                lambda b: b["route"].update(stop_yards=25.0),
                lambda b: b["route"].update(path_points=1),                 # a lead with no path of his to clear round
                lambda b: b["route"].update(path_type=-1),
                lambda b: b["route"].update(path_type=5),                   # a lead begun on no whole navmesh path
                lambda b: b["route"].update(path_type=17),
                lambda b: b["route"].update(spawn_mode=-1),
                lambda b: b["route"].update(path_points=14.0),
                lambda b: b["route"].update(cleared={}),
                lambda b: b["route"].update(cleared=[dict(entry=16018, guid=128082)]),
                lambda b: b["route"].update(cleared=[dict(entry=16018, guid=128082, spawn_mask=256)]),
                lambda b: b["route"].update(cleared=[dict(entry=0, guid=128082, spawn_mask=3)]),
                lambda b: b["route"].update(live=[dict(entry=16029)]),
                lambda b: b["route"].update(live=[dict(entry=16029, guid=128136)]),  # a lead begun with trash alive
                lambda b: b.update(stop_ms=-1),                            # near before his stop
                lambda b: b.update(set_out=False),                         # walks and a stop with no lead
                lambda b: b.update(moves=True),
                lambda b: b.update(walk_ms=9999),                          # he stood under LEAD_STAND_MS
                lambda b: b.update(walk_ms=-1),                            # a walk with no time it began
                lambda b: b.update(walk_ms=10000.0),
                lambda b: b.update(walk_ms=22000),                         # his stop before his walk
                lambda b: b.update(moves=0, walk_ms=-1),                   # a stop with no walk
                lambda b: b.pop("walk_ms"),
                lambda b: b["members"][7].pop("track"),
                lambda b: b["members"][7].update(track={}),
                # 112 samples, one a second from 0 to 111 s: more than the track's 111
                lambda b: b["members"][7].update(track=[dict(lead_track()[0], ms=1000 * k) for k in range(112)]),
                lambda b: b["members"][8]["track"][1].update(ms=50),        # not after the sample before
                lambda b: b["members"][8]["track"][1].update(ms=111001),    # past the track's window
                lambda b: b["members"][8]["track"][0].update(slime="near"),
                lambda b: b["members"][8]["track"][0].update(slime=-1.0),
                lambda b: b["members"][8]["track"][0].update(lane=4),       # three lanes
                lambda b: b["members"][8]["track"][0].update(lane=1.0),
                lambda b: b["members"][8]["track"][0].update(slimes_near=-1),
                lambda b: b["members"][8]["track"][0].pop("slimes_near"),
                lambda b: b["members"][8]["track"][0].update(slime=None),   # a slime within 20 yards, none nearest
                lambda b: b["members"][8]["track"][0].update(slime=None, slimes_near=0),  # a lane with no slime
                lambda b: b.update(slime_from_yards=29.0),                  # the native window drifted
                lambda b: b.update(slime_to_yards=34.0),
                lambda b: b.update(slime_wait_ms=-1),                       # set down with no wait for the lanes
                lambda b: b.update(slime_wait_ms=14500.0),
                lambda b: b.update(slime_along=29.9),                       # set down for a slime out of the window
                lambda b: b.update(slime_along="31"),
                lambda b: b.update(slimes_seen=0),                          # set down for a slime it never saw
                lambda b: b.pop("slime_along"),
                lambda b: b["members"][8]["track"][0].update(ms=50.0),
                lambda b: b["members"][8]["track"][1].update(dest=None),    # a spline with no destination
                lambda b: b["members"][8]["track"][0].update(dest=[3100.0, -3170.0]),  # a destination, no spline
                lambda b: b["members"][8]["track"][1].update(dest=[3097.0]),
                lambda b: b["members"][8]["track"][0].update(busy=16),      # FollowBusy has four bits
                lambda b: b["members"][8]["track"][0].update(away=1),
                lambda b: b["members"][8]["track"][0].update(at=[3113.3]),
                lambda b: b["members"][8]["track"][0].update(motion=-1),
                lambda b: b["members"][8]["track"][0].pop("spline")):
            block = lead_block()
            broken(block)
            self.assertFalse(poison.lead_valid(block), broken)

    def test_routes_lines_count_only_the_measured_instance(self):
        text = (ROUTES.format(hold=1200) + ROUTES.format(hold=2600)
                + ROUTES.format(hold=9000).replace("instance=7", "instance=8")
                + ROUTES.format(hold=9000).replace("map=533", "map=649"))
        found = poison.log_counts(text, 7)
        self.assertEqual((found["routes_windows"], found["hold_max_ms"], found["held_shut"], found["yielded"],
                          found["yielded_shut"], found["ray_skipped"], found["path_rejected"], found["waits"]),
                         (2, 2600, 8, 60, 12, 110, 24, 12))
        self.assertEqual(found["rejected_types"], 4)
        mixed = poison.log_counts(OLDER_ROUTES + OLDER_ROUTES.replace("rejected_types=4", "rejected_types=8"), 7)
        self.assertEqual((mixed["rejected_types"], mixed["path_rejected"], mixed["yielded"]), (12, 24, None))
        none = poison.log_counts(LOG, 7)
        self.assertEqual((none["routes_windows"], none["hold_max_ms"], none["held_refused"], none["rejected_types"]),
                         (0, None, None, None))

    def test_the_routes_lines_between_the_lead_marks_count_the_lead_alone(self):
        # The fixture flushes mod-leeroy's minute counts at each edge of the lead and marks it after the flush, so the
        # lines between the marks hold the lead and nothing of the setup or the cleanup (the PM, 2026-12-20: no
        # setup-time yields).
        mark = "dojo_poison_lead_mark map=533 instance={instance} at={at}\n"
        before = ROUTES.format(hold=9500).replace("yielded=30", "yielded=7").replace("rejected_types=4", "rejected_types=8")
        text = (before + mark.format(instance=8, at="begin") + mark.format(instance=7, at="begin")
                + ROUTES.format(hold=1200) + ROUTES.format(hold=2600).replace("instance=7", "instance=8")
                + ROUTES.format(hold=2600) + mark.format(instance=7, at="end") + before)
        found = poison.log_counts(text, 7)
        self.assertEqual((found["routes_windows"], found["hold_max_ms"], found["yielded"]), (4, 9500, 74))
        lead = found["lead_routes"]
        self.assertEqual((lead["routes_windows"], lead["hold_max_ms"], lead["yielded"], lead["path_rejected"],
                          lead["rejected_types"], lead["waits"]), (2, 2600, 60, 24, 4, 12))
        self.assertEqual(set(lead), set(poison.ROUTE_KEYS))
        # Only a begin and then an end of the measured instance scope the lead: otherwise there is no lead count.
        for broken in (ROUTES.format(hold=1200),
                       mark.format(instance=7, at="begin") + ROUTES.format(hold=1200),
                       mark.format(instance=8, at="begin") + ROUTES.format(hold=1200) + mark.format(instance=8, at="end"),
                       mark.format(instance=7, at="end") + ROUTES.format(hold=1200) + mark.format(instance=7, at="begin"),
                       (mark.format(instance=7, at="begin") + mark.format(instance=7, at="end")) * 2):
            self.assertIsNone(poison.log_counts(broken, 7)["lead_routes"], broken)
        # A lead whose minutes logged no routes line is a count of none, not a missing one.
        empty = poison.log_counts(mark.format(instance=7, at="begin") + mark.format(instance=7, at="end"), 7)
        self.assertEqual((empty["lead_routes"]["routes_windows"], empty["lead_routes"]["yielded"]), (0, None))

    def test_the_lead_cross_readout_carries_the_lead_scoped_routes(self):
        mark = "dojo_poison_lead_mark map=533 instance=7 at={at}\n"
        text = LOG + ROUTES.format(hold=9000) + mark.format(at="begin") + ROUTES.format(hold=1800) + mark.format(at="end")
        measured = self.judge(lead_observation(), text=text)["measured"]
        self.assertEqual((measured["routes"]["routes_windows"], measured["routes_lead"]["routes_windows"],
                          measured["routes_lead"]["hold_max_ms"]), (2, 1, 1800))
        self.assertIsNone(self.judge(lead_observation(), text=LOG + ROUTES.format(hold=1800))["measured"]["routes_lead"])

    def test_the_native_lead_flushes_mod_leeroy_s_minute_and_marks_each_edge(self):
        source = NativeSourceTest.source
        self.assertIn('#include "Guild/HazardJob.h"', source)
        mark = source[source.index("void LeadMark(char const* at)"):]
        mark = mark[:mark.index("\n    }\n")]
        # The flush comes before the mark, so the lines after a mark are windows of that side of the edge only.
        self.assertLess(mark.index("Leeroy::Guild::FlushHazardSummary();"),
                        mark.index('LOG_INFO("module.dojo", "dojo_poison_lead_mark map=533 instance={} at={}", '
                                   'instance, at);'))
        begin = source[source.index("void LeadBegin()"):source.index("// He walks for his stop")]
        self.assertLess(begin.index("leadSetOut = true;"), begin.index('LeadMark("begin");'))
        # The end is marked once, on the way to cleanup from any phase of the lead (its own end, or a failure).
        phase = source[source.index("void Phase(std::string const& next)"):source.index("void Fail(")]
        self.assertIn('if (leadSetOut && !leadEnded && next == "cleanup") { leadEnded = true; LeadMark("end"); }', phase)
        self.assertIn("leadSetOut = false; leadEnded = false;", source)

    def test_the_native_lead_records_each_member_s_combat_and_what_it_fought(self):
        source = NativeSourceTest.source
        tick = source[source.index("void LeadTick(Player* human, uint32 diff)"):source.index(
            "// The owner walks with his party")]
        # Each living member's combat time in the lead, when it began, and each creature it was in combat with, once,
        # with when a member first was (its spawn id: the world database's guid).
        fight = tick[tick.index("if (p->IsInCombat())"):]
        self.assertIn("leadCombatMs[i] += diff;", fight)
        self.assertIn("if (leadCombatFrom[i] < 0) leadCombatFrom[i] = int32(observeMs);", fight)
        self.assertIn("for (auto const& [other, ref] : p->GetCombatManager().GetPvECombatRefs())", fight)
        self.assertIn("leadFought.try_emplace(other, LeadFought{c->GetEntry(), c->GetSpawnId(), observeMs});", fight)
        self.assertLess(tick.index("if (!p || !p->IsAlive())"), tick.index("if (p->IsInCombat())"))
        self.assertIn("leadCombatMs = {}; leadCombatFrom.fill(-1); leadFought.clear();", source)
        self.assertIn('{"combat_ms", leadCombatMs[i]}, {"combat_from_ms", leadCombatFrom[i]}', source)
        self.assertIn('{"combat", leadFoughtJson}', source)

    def test_the_native_lead_route_clear_kills_the_band_at_set_down_and_checks_it_when_the_lead_begins(self):
        source = NativeSourceTest.source
        clear = source[source.index("bool ClearLeadRoute(Player* human)"):source.index("bool LeadRouteDead(Player* human)")]
        # His own path from his stand to his stop, as his MovePoint's PathGenerator gives it, with the grids (and their
        # navmesh tiles) of both ends loaded first: without a tile the generator gives a straight shortcut, and the band
        # would shrink to the segment. Anything but a whole navmesh path fails the run.
        compute = clear.index("path.CalculatePath(LedgeOwner.x, LedgeOwner.y, LedgeOwner.z, LedgeStop.x, LedgeStop.y,"
                              " LedgeStop.z, false);")
        self.assertLess(clear.index("LoadBox(map, minX, maxX, minY, maxY);"), compute)
        self.assertIn('if (path.GetPathType() != PATHFIND_NORMAL || path.GetPath().size() < 2) { Fail("lead_route_path"); '
                      'return false; }', clear)
        self.assertIn("RouteTrash(c) && AnyInLeadBand(CreaturePlaces(c), leadRoute)", clear)
        self.assertIn("Unit::Kill(c, c, false);", clear)
        places = source[source.index("static std::vector<Dojo::Poison::PlanePoint> CreaturePlaces(Creature* c)"):]
        places = places[:places.index("\n    }\n")]
        for where in ("c->GetPositionX(), c->GetPositionY()", "data->posX, data->posY", "node.X, node.Y"):
            self.assertIn(where, places)
        trash = source[source.index("static bool RouteTrash(Creature* c)"):]
        trash = trash[:trash.index("\n    }\n")]
        self.assertIn("KillableOnRoute(c->GetEntry(), c->IsDungeonBoss())", trash)
        self.assertIn("!c->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE)", trash)
        # At set-down, before the party is placed; checked again on the tick the lead begins.
        stream = source[source.index('else if (state == "stream")'):source.index('else if (state == "ledge")')]
        self.assertLess(stream.index("if (!ClearLeadRoute(human)) return;"), stream.index("if (!PlaceLedge(human)) return;"))
        ledge = source[source.index('else if (state == "ledge")'):source.index('else if (state == "engage")')]
        self.assertLess(ledge.index("if (!LeadRouteDead(human)) return;"), ledge.index("LeadBegin();"))
        self.assertIn('Fail("lead_route_live");', source)
        self.assertIn('{"route", leadRouteJson}', source)

    def test_the_native_lead_block_tracks_each_member_each_second_of_the_whole_lead(self):
        source = NativeSourceTest.source
        self.assertEqual((poison.LEAD_TRACK_MS, poison.LEAD_TRACK_EVERY_MS), (110000, 1000))
        self.assertIn("LeadTrackMs = %d, LeadTrackEveryMs = %d;" % (poison.LEAD_TRACK_MS, poison.LEAD_TRACK_EVERY_MS),
                      source)
        self.assertIn("static_assert(LeadTrackMs >= LeadDeadlineMs + LeadAfterStopMs);", source)
        tick = source[source.index("void LeadTick(Player* human, uint32 diff)"):source.index(
            "// The owner walks with his party")]
        # One sample a second while the window lasts, taken from the tick's own view of the member.
        self.assertIn("bool const track = leadTrackNextMs <= LeadTrackMs && observeMs >= leadTrackNextMs;", tick)
        self.assertIn("if (track)" + chr(10) + "            leadTrackNextMs += LeadTrackEveryMs;", tick)
        for field in ('{"ms", observeMs}', '{"at", {Tenth(p->GetPositionX()), Tenth(p->GetPositionY())}}',
                      '{"spline", spline}', "p->movespline->FinalDestination()", "dest = {Tenth(to.x), Tenth(to.y)};",
                      '{"motion", int(p->GetMotionMaster()->GetCurrentMovementGeneratorType())}',
                      '{"busy", now.busy}', '{"away", now.away}', '{"slime", nearest}', '{"lane", lane}',
                      '{"slimes_near", slimesNear}'):
            self.assertIn(field, tick)
        # The nearest living slime (its lane by the walk it stands on) and the living slimes within the moving leg's
        # 20 yards, in the plane, as the filter's own test reads them.
        self.assertIn("p->FindNearestCreature(LivingPoison, LeadSlimeYards)", tick)
        self.assertIn("lane = Dojo::Poison::SlimeLane(slime->GetPositionX(), slime->GetPositionY()) + 1;", tick)
        self.assertIn("p->GetCreatureListWithEntryInGrid(within, LivingPoison, LeadSlimeNearYards + 1.f);", tick)
        self.assertIn("c && c->IsAlive() && p->GetExactDist2d(c) <= LeadSlimeNearYards", tick)
        self.assertIn("LeadSlimeNearYards = 20.f", source)
        self.assertIn('{"track", leadTrack[i]}', source)
        self.assertIn("leadTrack.fill(json::array()); leadTrackNextMs = 0;", source)

    def test_the_native_fixture_clamps_the_party_to_the_ledge_and_he_stands_across_it_before_he_walks(self):
        source = NativeSourceTest.source
        geometry = (Path(__file__).resolve().parents[2] / "modules/mod-dojo/src/Lib/DojoPoisonGeometry.h").read_text(
            encoding="utf-8")
        self.assertIn('&& how != "lead-cross")', source)
        # His addN habits, no clear: the arrive branch waits for the lanes and leaves before `dc on`.
        branch = source[source.index('if (scenario == "lead-cross")\n'):source.index("DungeonClear(human, true);")]
        self.assertIn('Phase("stream");', branch)
        self.assertNotIn("PlaceLedge", branch)
        # The wait for the lanes: the party is set down once a living slime walks lane 1 in the window, topped up
        # first, and the run fails if none comes in time.
        stream = source[source.index('else if (state == "stream")'):source.index('else if (state == "ledge")')]
        self.assertIn('if (phaseMs >= LeadSlimeWaitMs) { Fail("lead_slime_not_seen"); return; }', stream)
        self.assertIn("human->GetCreatureListWithEntryInGrid(slimes, LivingPoison, LeadSlimeSearchYards);", stream)
        self.assertIn("Dojo::Poison::LedgeSlimeDue(slime->GetPositionX(), slime->GetPositionY())", stream)
        self.assertIn("leadSlimesSeen = std::max(leadSlimesSeen, alive);", stream)
        self.assertIn("leadSlimeWaitMs = int32(phaseMs);", stream)
        self.assertLess(stream.index("TopUp();"), stream.index("if (!PlaceLedge(human)) return;"))
        self.assertLess(stream.index("if (!PlaceLedge(human)) return;"), stream.index('Phase("ledge");'))
        for field in ('{"slime_wait_ms", leadSlimeWaitMs}', '{"slime_along", leadSlimeAlong}',
                      '{"slimes_seen", leadSlimesSeen}', '{"slime_from_yards", Dojo::Poison::LedgeSlimeFromYards}',
                      '{"slime_to_yards", Dojo::Poison::LedgeSlimeToYards}'):
            self.assertIn(field, source)
        self.assertIn("leadSlimeWaitMs = -1; leadSlimeAlong = -1.f; leadSlimesSeen = 0;", source)
        self.assertIn("LedgeSlimeFromYards = %g.f, LedgeSlimeToYards = %g.f;" % (poison.LEDGE_SLIME_FROM_YARDS,
                                                                                poison.LEDGE_SLIME_TO_YARDS), geometry)
        self.assertNotIn('DungeonClear(human, true)', source[source.index("void LeadTick"):source.index(
            "void FollowOwner")])
        # He is unattackable for the case and restored at cleanup; he walks by the server's own movement.
        self.assertIn("human->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE);", source)
        self.assertIn('if (scenario == "lead-cross") human->RemoveUnitFlag(UNIT_FLAG_NON_ATTACKABLE);', source)
        self.assertIn("MovePoint(0, LedgeStop.x, LedgeStop.y, LedgeStop.z, FORCED_MOVEMENT_RUN);", source)
        # Each member stands where the core's own clamp puts it (live's spot pickers), from its start toward him across
        # the trench, and the run fails if the clamp fails or lands out of the lanes' rule.
        place = source[source.index("bool PlaceLedge(Player* human)"):source.index("static bool AgainstLedge")]
        self.assertIn("->CheckCollisionAndGetValidCoords(p, start.x, start.y, start.z, x, y, z)", place)
        self.assertIn('Fail("lead_clamp_failed")', place)
        self.assertIn('if (!LedgeClampOk(x, y)) { Fail("lead_clamp_unsafe"); return false; }', place)
        # He stands across the trench LeadStandMs before he walks; the lead and its counts begin with the stand.
        tick = source[source.index("void LeadTick"):source.index("void FollowOwner")]
        self.assertIn("if (observeMs < LeadStandMs) return;", tick)
        self.assertIn("leadWalkMs = int32(observeMs);", source)
        self.assertIn('{"walk_ms", leadWalkMs}', source)
        # Against the ledge as the filter meets it: the leg toward the member's own follow spot (the filter's first
        # candidate; the 2026-12-20 baseline runs probed toward his stop and missed it), a straight navmesh raycast
        # cut short.
        probe = source[source.index("static bool AgainstLedge"):source.index("void LeadBegin")]
        self.assertIn("if (!FollowSpot(p, spot))", probe)
        self.assertNotIn("LedgeStop", probe)
        self.assertIn("path.SetUseRaycast(true);", probe)
        self.assertIn("(path.GetPathType() & PATHFIND_INCOMPLETE) != 0", probe)
        # A hold: no move while stock follow's own test wants one and nothing keeps it busy.
        self.assertIn("LeadSample(leadHolds[i], LeadHeld(moving, now.away, now.busy), diff)", source)
        # The refusal in the lead itself (review r1fix M11): each tick of the lead, stock follow wanting the member on
        # and the leg toward its follow spot cut short.
        self.assertIn("if (now.away && AgainstLedge(p))\n                leadCutMs[i] += diff;", source)
        self.assertIn('{"cut_ms", leadCutMs[i]}', source)
        self.assertIn("LeadNear(leadNear[i], observeMs - uint32(leadStopMs), p->GetExactDist2d(human));", source)
        self.assertIn('{"lead", leadJson}', source)
        # The native limits are the verdict's.
        self.assertIn("LeadHoldLimitMs = %d, LeadNearWithinMs = %d;" % (poison.LEAD_HOLD_LIMIT_MS,
                                                                       poison.LEAD_NEAR_WITHIN_MS), geometry)
        self.assertIn("LeadNearYards = %g.f;" % poison.LEAD_NEAR_YARDS, geometry)
        self.assertIn("inline constexpr std::array<WalkPoint, 9> LedgeStarts", geometry)
        self.assertIn("LeadStandMs = %d;" % poison.LEAD_STAND_MS, geometry)
        self.assertGreaterEqual(poison.LEAD_STAND_MS, 10000)


class LeadCrossBaselineTest(unittest.TestCase):
    """The red baseline (review r1 I3): on a build without the fix (fc56544b) lead-cross must meet the ledge's hold and
    fail on it, before 3/3 passes on the candidate count."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.layout = SimpleNamespace(data=Path(self.temp.name))

    @staticmethod
    def record(o, text=LOG + OLDER_ROUTES):
        return dict(out="o", stopped=True, error=None,
                    **poison.verdict(o, poison.log_counts(text, 7), token="run", case="lead-cross"))

    def held(self):
        members = [lead_member(i) for i in range(9)]
        members[4] = lead_member(4, hold=45000, near=-1)
        return lead_observation(lead=lead_block(members))

    def test_only_a_run_that_met_the_hold_and_failed_on_it_is_red(self):
        self.assertTrue(poison.lead_red(self.record(self.held())))
        far = [lead_member(i, near=20000) for i in range(9)]
        self.assertTrue(poison.lead_red(self.record(lead_observation(lead=lead_block(far)))))
        self.assertTrue(poison.lead_red(self.record(lead_observation(), text=LOG + ROUTES.format(hold=3400))))
        self.assertFalse(poison.lead_red(self.record(lead_observation())))                   # it passed
        self.assertFalse(poison.lead_red(self.record(lead_observation(poison_hit_events=1))))  # a hit is no hold
        self.assertFalse(poison.lead_red(self.record(self.held(), text=LOG)))                 # no refusal: plumbing
        uncut = [lead_member(i, cut=0) for i in range(9)]
        uncut[4] = lead_member(4, hold=45000, near=-1, cut=0)
        self.assertFalse(poison.lead_red(self.record(lead_observation(lead=lead_block(uncut)))))  # only the settle
        self.assertFalse(poison.lead_red(self.record(self.held(), text=LOG + OLDER_ROUTES.replace("waits=6", "waits=0"))))
        stuck = dict(self.record(self.held()), stopped=False)
        self.assertFalse(poison.lead_red(stuck))

    def test_a_death_is_never_red(self):
        # Review r1fix M8: a dead member never comes near him, so `not_near` alone would make a death red.
        members = [lead_member(i) for i in range(9)]
        members[3] = lead_member(3, near=-1)
        death = [dict(slot=3, killer_entry=16029, at_ms=9000, by_living_poison=False)]
        record = self.record(lead_observation(lead=lead_block(members), deaths=death))
        self.assertEqual((record["measured"]["lead"]["not_near"], record["measured"]["member_deaths"]), (1, 1))
        self.assertFalse(poison.lead_red(record))
        # Not even with a hold over the limit beside it: the run is no clean receipt of the hold.
        held = self.held()
        held["deaths"] = death
        self.assertFalse(poison.lead_red(self.record(held)))
        self.assertTrue(poison.lead_red(self.record(self.held())))

    def test_the_baseline_gate_passes_only_when_every_run_is_red(self):
        def gate(records, runs):
            with patch.object(poison, "run", side_effect=list(records)):
                return poison.gate(self.layout, case="lead-cross", runs=runs, baseline=True, log=lambda _: None)
        red = self.record(self.held())
        report = gate([red], 1)
        self.assertEqual((report["ok"], report["red_runs"], report["sample_only"], report["baseline"]),
                         (True, 1, False, True))
        self.assertEqual(report["runs"][0]["plumbing_problems"], [])
        self.assertFalse(gate([red, self.record(lead_observation())], 2)["ok"])
        with self.assertRaises(LayoutError):
            poison.gate(self.layout, case="follow", runs=1, baseline=True)


class LeadCrossRunTest(unittest.TestCase):
    setUp, start, stop, retain, ra = RunTest.setUp, RunTest.start, RunTest.stop, RunTest.retain, RunTest.ra

    def test_the_lead_case_runs_with_the_mechanic_feed_and_without_smart_rest(self):
        seen = {}

        def start(layout, log=print):
            seen["dc"] = (self.root / "configs/modules/mod_dungeon_clear.conf").read_text(encoding="utf-8")
            self.start(layout)
        self.mocks["start"].side_effect = start
        self.log_text = LOG + ROUTES.format(hold=1500)
        self.client = FakeClient([lead_observation(token="dojo-x")])
        with patch.object(poison.uuid, "uuid4", return_value=SimpleNamespace(hex="x")):
            report = poison.run(self.layout, case="lead-cross", log=lambda _: None)
        self.assertTrue(report["ok"], report.get("problems"))
        self.mocks["feed"].assert_called_once()
        self.assertTrue(any(c == "dojo poison start dojo-x lead-cross" for c in self.client.sent))
        self.assertIn("SmartRest = 0", seen["dc"])
        self.assertEqual(report["log_counts"]["hold_max_ms"], 1500)


if __name__ == "__main__":
    unittest.main()
