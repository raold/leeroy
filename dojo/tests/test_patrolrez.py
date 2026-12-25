"""The scenario `dojo patrolrez` of dungeon-clear 0028's gate: its judge, on lines as the module writes them (the texts
are TestPatrol.cpp's), and what its world side may touch."""

import re
import unittest
from datetime import datetime
from pathlib import Path

from leeroy_dojo.realm import patrolrez

MODULE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo"
RUNTIME = MODULE / "src" / "Runtime"

DIED = 1798148300000  # the watch's first moment, on the wall clock
TANK, PRIEST, MAGE, SHAMAN, KNIGHT = 123, 178, 201, 202, 203
NAMES = {TANK: "Tanka", PRIEST: "Priesta", MAGE: "Magea", SHAMAN: "Shamana", KNIGHT: "Knighta"}
WAIT = (222.2, 982.2, 191.4, 32.9)
ENTRANCE = (209.9, 1130.0, 205.6, 180.0)
BODY = (212.1, 921.2, 191.0, 3.0)

STOPPED = "aborted by .dc test stop"
# Every way dungeon-clear ends a run (DcTestRunVerdict.h, DcTestRunJob.cpp, and each text of DisableDungeonClear and of
# a pause, 2026-12-24), as its record writes it.
GAVE_UP = [
    ("wipe", "party wiped on Rom'ogg Bonecrusher (last standing: Kyna)"),
    ("wipe", "party wiped out of combat"),
    ("wipe", "party wiped to trash: Crazed Mage (last standing: Kyna)"),
    ("disabled", "run disabled: The party wiped \u2014 dungeon clear disabled"),
    ("disabled", "run disabled: Tanka died and no one left alive can resurrect \u2014 killed by Rom'ogg Bonecrusher"),
    ("disabled", "run disabled: Tanka died and no one left alive can resurrect"),
    ("disabled", "run disabled: Couldn't get Tanka resurrected in time \u2014 killed by trash: Crazed Mage"),
    ("disabled", "run disabled: Tanka died"),
    ("disabled", "run disabled: Left the dungeon \u2014 dungeon clear disabled."),
    ("stalled_timeout", "stalled for over 120s: Can't reach Karsh Steelbender: the route dead-ends short of it"),
    ("stalled_timeout", "stalled for over 120s: (no reason)"),
    ("no_progress", "no boss/objective progress for 600s"),
    ("overall_timeout", "exceeded the overall time limit (7200s)"),
    ("paused_timeout", "paused for over 60s: a closed door is blocking the path"),  # a real record's
    ("paused_timeout", "paused for over 300s: waiting at Rom'ogg Bonecrusher \u2014 resume when ready"),
]
OURS = [
    ("aborted", STOPPED),
    ("aborted", "GM logged out mid-run"),
    ("disabled", "run disabled: Dungeon clear disabled."),
    ("paused_timeout", "paused for over 300s: paused at your request"),
]
UNREAD = [
    ("aborted", "leader tank vanished"),
    ("aborted", "aborted"),
    ("disabled", "run disabled: run disabled (no reason captured)"),
    ("disabled", "run disabled: Dungeon clear moved to Magea."),
    ("disabled", "run disabled: Medivh's shield hit 0 \u2014 the Dark Portal event failed"),
    ("paused_timeout", "paused for over 300s: (no reason)"),
    ("paused_timeout", "paused for over 300s: a reason nobody has written yet"),
    ("success", ""),
    ("setup_failed", "tank vanished before start"),
    ("lab_done", ""),
    ("a new result", "a new reason"),
    (None, None),
]


def record(**changed):
    comp = [{"guid": g, "name": n, "role": "tank" if g == TANK else "dps",
             "class": "shaman" if g == SHAMAN else "mage"} for g, n in NAMES.items()]
    return dict(schema=15, instanceId=12, startedAtMs=DIED - 60000, endedAtMs=DIED + 500000, comp=comp,
                result="aborted", failReason=STOPPED, regroups=[]) | changed


def step(state, ms=0, why="none", case="R1", instance=12):
    return (f"dojo_patrolrez_step instance={instance} case={case} ms={ms + 20000} unix_ms={DIED + ms} state={state} "
            f"why={why}")


def member(player, ms, at=WAIT, alive=1, hp=100.0, mana=100.0, fighting=0, case="R1", instance=12):
    x, y, z, yd = at
    return (f"dojo_patrolrez instance={instance} case={case} ms={ms} player={player} alive={alive} spirit=0 "
            f"hp={hp:.2f} mana={mana:.2f} x={x:.2f} y={y:.2f} z={z:.2f} path_yd={yd:.2f} fighting={fighting}")


def boss(ms, victim=0, case="R1", instance=12):
    return (f"dojo_patrolrez_boss instance={instance} case={case} ms={ms} alive=1 x=214.85 y=949.08 z=191.13 node=1 "
            f"victim={victim}")


def dc(ms, text):
    return f"{datetime.fromtimestamp((DIED + ms) / 1000):%Y-%m-%d %H:%M:%S} {text}"


def contact(ms, name="Tanka"):
    return dc(ms, f"[DC:{name}] first contact: Rom'ogg Bonecrusher [OBJECTIVE] (entry 39665) at 19.2yd, 0.0yd from its "
                  "spawn, refs=1 | party already fighting: 0 | pull phase 0 camp none stage -1")


def regrouped(ms):
    return dc(ms, "[DC:Priesta] regroup: the way to Tanka leads into the disc of Rom'ogg Bonecrusher (entry 39665) -> "
                  "the party starts again at the entrance")


class Case:
    """A case second by second: one member dead from the start, raised at `up` seconds, `more(player, second)` changing
    any reading."""

    def __init__(self, name="R1", dead=TANK, up=60, seconds=240, more=lambda player, s: {}, end=("done", "none"),
                 victim=lambda s: 0, skip=()):
        self.lines = [step("waiting", -20000, case=name), step("watching", case=name)]
        for s in range(seconds + 1):
            if s in skip:
                continue
            for player in NAMES:
                down = player == dead and (up is None or s < up)
                now = dict(at=BODY, alive=0, hp=0.0, mana=0.0) if down else {}
                self.lines.append(member(player, s * 1000, case=name, **(now | more(player, s))))
            self.lines.append(boss(s * 1000, victim(s), case=name))
        if end:
            self.lines.append(step(end[0], seconds * 1000, end[1], case=name))


class JudgeTest(unittest.TestCase):
    def judged(self, verdict, case, dc_lines=(), *words, name="R1", rec=None):
        got = patrolrez.judge(name, case.lines, dc_lines, rec or record())
        self.assertEqual(got.verdict, verdict, got.detail)
        for word in words:
            self.assertIn(word, got.detail)
        return got

    def test_a_raise_from_outside_passes(self):
        self.judged("pass", Case(), (), "alive outside after 60.0 s")

    def test_nobody_raised_in_four_minutes_fails(self):
        self.judged("fail", Case(up=None), (), "not alive outside within 240 s")

    def test_all_alive_but_one_in_his_disc_is_not_there_yet(self):
        case = Case(more=lambda p, s: dict(at=BODY) if p == PRIEST and s < 90 else {})
        self.judged("pass", case, (), "after 90.0 s")
        self.judged("fail", Case(more=lambda p, s: dict(at=BODY) if p == PRIEST else {}))

    def test_a_contact_before_it_fails_and_one_after_it_does_not(self):
        self.judged("fail", Case(), [contact(40000)], "contact with him after 40")
        self.judged("fail", Case(victim=lambda s: PRIEST if s == 40 else 0), (), "contact with him after 40")
        self.judged("pass", Case(), [contact(80000)])
        self.judged("pass", Case(), [contact(-900000)])  # an earlier run's

    def test_a_case_that_was_not_set_up_is_no_data(self):
        case = Case(seconds=0)
        case.lines = [step("waiting", -20000), step("failed", 0, "boss_pulled")]
        self.judged("no data", case, (), "boss_pulled")
        case.lines = []
        self.judged("no data", case, (), "no step")

    def test_a_gap_in_the_lines_is_no_data(self):
        self.judged("pass", Case(skip=(30, 31)))
        self.judged("no data", Case(skip=(30, 31, 32)), (), "4000 ms")
        case = Case()
        case.lines = [line for line in case.lines if f"player={MAGE} " not in line or " ms=3" not in line]
        self.judged("no data", case, (), f"player {MAGE}")

    def test_lines_after_the_answer_need_no_care(self):
        self.judged("pass", Case(skip=range(100, 120)))

    def test_another_instances_lines_are_not_read(self):
        case = Case()
        case.lines += [member(TANK, 5000, instance=13), step("failed", 0, "stopped", instance=13)]
        self.judged("pass", case)

    def test_a_malformed_line_is_no_data(self):
        case = Case()
        case.lines[40] = case.lines[40].replace("alive=1", "alive=yes")
        self.judged("no data", case, (), "bad alive")

    def ended(self, result, reason, up=None):
        """A run that was over after 100 s, before all stood alive outside: the tank dead, or a member in his disc."""
        more = {} if up is None else dict(more=lambda p, s: dict(at=BODY) if p == PRIEST else {})
        case = Case(up=up, seconds=100, end=("done", "party_gone"), **more)
        return patrolrez.judge("R1", case.lines, (), record(result=result, failReason=reason))

    def test_who_ended_the_run_early_decides(self):
        """PM 2026-12-24: dungeon-clear giving up is how a fault in the way back would show itself."""
        for up in (None, 60):
            for wanted, ask, ends in (("fail", False, GAVE_UP), ("no data", False, OURS), ("no data", True, UNREAD)):
                for result, reason in ends:
                    with self.subTest(up=up, result=result, reason=reason):
                        got = self.ended(result, reason, up)
                        self.assertEqual((got.verdict, got.ask), (wanted, ask), got.detail)
                        self.assertIn(str(result), got.detail)
                        self.assertNotIn("Tanka", got.detail)  # ids and codes only

    def test_a_contact_before_our_own_stop_is_still_a_fail(self):
        case = Case(up=None, seconds=100, end=("done", "party_gone"))
        self.judged("fail", case, [contact(40000)], "contact with him after 40")

    def test_lines_that_just_stop_are_no_data(self):
        self.judged("no data", Case(up=None, seconds=100, end=None), (), "the lines stop")
        self.judged("no data", Case(up=None, seconds=100, end=("failed", "stopped")), (), "the lines stop")

    def test_only_an_unread_end_asks(self):
        self.assertFalse(self.judged("pass", Case()).ask)
        self.assertFalse(self.judged("no data", Case(skip=(30, 31, 32))).ask)

    def test_a_world_that_ended_by_itself_goes_to_a_person_whatever_the_case_showed(self):
        for name, rec in (("no record", None), ("a passed case's record", record())):
            with self.subTest(name):
                got = patrolrez.judge("R1", Case().lines, (), rec, world_gone=True)
                self.assertEqual((got.verdict, got.crashed, got.ask), ("no data", True, True), got.detail)
                self.assertIn("the world ended by itself", got.detail)

    def test_what_broke_before_the_crash_stays_broken(self):
        got = patrolrez.judge("R1", Case().lines, (contact(5000),), record(), world_gone=True)
        self.assertEqual((got.verdict, got.crashed, got.ask), ("fail", True, True), got.detail)
        self.assertIn("contact", got.detail)
        self.assertIn("the world ended by itself", got.detail)

    def test_a_crash_before_the_watch_is_a_crash_too(self):
        got = patrolrez.judge("R1", [step("waiting"), step("gathering", 9000)], (), None, world_gone=True)
        self.assertEqual((got.verdict, got.crashed, got.ask), ("no data", True, True), got.detail)

    def test_only_our_own_word_makes_an_ended_world_ours(self):
        for name, rec, gone in (("the world stopped", None, True), ("held, and the run went on", record(), False)):
            with self.subTest(name):
                got = patrolrez.judge("R1", Case().lines, (contact(5000),), rec, world_gone=gone,
                                      ours="the guard held it: wow")
                self.assertEqual((got.verdict, got.crashed, got.ask), ("no data", False, False), got.detail)
                self.assertIn("the guard held it: wow", got.detail)

    def test_a_run_without_a_record_in_a_standing_world_is_nobodys(self):
        got = patrolrez.judge("R1", Case().lines, (), None)
        self.assertEqual((got.verdict, got.crashed, got.ask), ("no data", False, True), got.detail)
        self.assertIn("no record", got.detail)

    def test_the_wrong_party_or_record_is_no_data(self):
        self.judged("no data", Case(), rec=record(comp=[]))
        self.judged("no data", Case(), (), "case", name="R2")

    def test_the_hold(self):
        held = dc(1000, "[DC:Shamana] self_res: held reason=disc discs=3 respawn=0 margin=-9.1 evading=0 inCombat=0 "
                        "engaged=0 latched=0")
        case = Case("H", dead=SHAMAN)
        self.judged("pass", case, [held], name="H")
        self.judged("fail", case, (), "not held", name="H")
        self.judged("fail", case, [held.replace("Shamana", "Magea")], "not held", name="H")
        self.judged("fail", case, [held.replace("reason=disc", "reason=respawn")], "not held", name="H")
        late = dc(9000, held[20:])
        self.judged("fail", case, [late], "not held", name="H")
        used = dc(59000, "[DC:Shamana] self_res: used discs=3 respawn=0 margin=4.0 evading=0 inCombat=0 engaged=0 "
                         "latched=0")
        self.judged("fail", case, [held, used], "used", "3.0 yd", name="H")


class RegroupTest(unittest.TestCase):
    """R4's six points."""

    AT = 40  # the regroup's second

    def case(self, more=lambda p, s: {}, pull=200, seconds=220, **changed):
        def reading(player, s):
            now = {} if s < self.AT else dict(at=ENTRANCE, alive=1)
            if player == TANK and self.AT <= s < self.AT + 20:
                now |= dict(hp=50.0, mana=50.0)
            return now | more(player, s)
        return Case("R4", up=self.AT, seconds=seconds, more=reading, victim=lambda s: TANK if s >= pull else 0,
                    **changed)

    def judged(self, verdict, case, *words, dc_lines=None, rec=None):
        dc_lines = [regrouped(self.AT * 1000 - 500), contact(200000)] if dc_lines is None else dc_lines
        rec = rec or record(regroups=[dict(t=100, entry=39665, name="Rom'ogg Bonecrusher")])
        got = patrolrez.judge("R4", case.lines, dc_lines, rec)
        self.assertEqual(got.verdict, verdict, got.detail)
        for word in words:
            self.assertIn(word, got.detail)

    def test_all_six(self):
        self.judged("pass", self.case(), "health 50.0", "mana 50.0")

    def test_one_regroup_for_him_in_the_record_and_as_a_line(self):
        once = dict(t=100, entry=39665, name="Rom'ogg Bonecrusher")
        self.judged("fail", self.case(), "point 1", rec=record(regroups=[once, once]))
        self.judged("fail", self.case(), "point 1", rec=record(regroups=[once | dict(entry=1)]))
        self.judged("fail", self.case(), "point 1", rec=record(regroups=[]))
        self.judged("no data", self.case(), "regroups", rec={k: v for k, v in record().items() if k != "regroups"})

    def test_nobody_is_left_behind(self):
        self.judged("fail", self.case(lambda p, s: dict(at=WAIT) if p == MAGE else {}), "point 2", str(MAGE))
        self.judged("pass", self.case(lambda p, s: dict(at=WAIT) if p == MAGE and s < 45 else {}))

    def test_the_raised_tank_comes_back_with_half(self):
        self.judged("fail", self.case(lambda p, s: dict(hp=100.0) if p == TANK and s >= self.AT else {}), "point 3")
        self.judged("fail", self.case(lambda p, s: dict(mana=20.0) if p == TANK and s >= self.AT else {}), "point 3")
        dead = dict(at=BODY, alive=0, hp=0.0, mana=0.0)
        self.judged("fail", self.case(lambda p, s: dead if p == TANK and s < self.AT + 5 else {}), "point 3")

    def test_a_minutes_wait_at_the_entrance(self):
        self.judged("fail", self.case(lambda p, s: dict(fighting=1) if s == 70 else {}), "point 4")
        self.judged("fail", self.case(lambda p, s: dict(at=(209.9, 1090.0, 205.6, 140.0)) if p == TANK and s == 80
                                      else {}), "point 4")
        self.judged("pass", self.case(lambda p, s: dict(at=(209.9, 1090.0, 205.6, 140.0)) if p == TANK and s == 105
                                      else {}))

    def test_no_contact_before_its_own_pull(self):
        for at in (20000, 90000):
            self.judged("fail", self.case(), "point 5",
                        dc_lines=[regrouped(self.AT * 1000 - 500), contact(at), contact(200000)])

    def test_the_party_goes_on_by_itself(self):
        self.judged("fail", self.case(pull=999, seconds=610), "point 6", dc_lines=[regrouped(39500)])
        self.judged("fail", self.case(), "point 6",
                    dc_lines=[regrouped(39500), contact(200000, "Magea")])  # not its tank
        dead = dict(alive=0, hp=0.0)
        self.judged("fail", self.case(lambda p, s: dead if p == MAGE and s > 190 else {}), "point 6")

    def test_the_regroup_comes_as_soon_as_a_raise_would_have_to(self):
        self.AT = 250
        late = self.case(pull=400, seconds=420)
        self.judged("fail", late, "point 1", "249.0 s", dc_lines=[regrouped(249500), contact(400000)])
        self.assertEqual(patrolrez.WATCH_MS["R4"], patrolrez.ALIVE_MS + patrolrez.WAIT_MS + patrolrez.PULL_MS + 10000)

    def test_who_ended_the_run_after_the_regroup(self):
        """Stalled on the new way back: a fail. Stopped by us: no data, unless a point was already broken."""
        once = [dict(t=100, entry=39665, name="Rom'ogg Bonecrusher")]
        def ended(result, reason, seconds=150, **more):
            case = self.case(pull=999, seconds=seconds, end=("done", "party_gone"), **more)
            return patrolrez.judge("R4", case.lines, [regrouped(39500)],
                                   record(regroups=once, result=result, failReason=reason))
        for wanted, ask, ends in (("fail", False, GAVE_UP), ("no data", False, OURS), ("no data", True, UNREAD)):
            for result, reason in ends:
                with self.subTest(result=result, reason=reason):
                    got = ended(result, reason)
                    self.assertEqual((got.verdict, got.ask), (wanted, ask), got.detail)
        self.assertIn("point 6", ended(*GAVE_UP[9]).detail)
        self.assertEqual(ended(*OURS[0], seconds=45).verdict, "no data")  # too early for points 2 and 6
        broken = ended(*OURS[0], more=lambda p, s: dict(at=WAIT) if p == MAGE else {})
        self.assertEqual(broken.verdict, "fail", broken.detail)
        self.assertIn("point 2", broken.detail)

    def test_who_ended_the_run_before_any_regroup(self):
        for wanted, (result, reason) in (("fail", GAVE_UP[4]), ("no data", OURS[0]), ("no data", UNREAD[0])):
            with self.subTest(result=result, reason=reason):
                case = Case("R4", up=None, seconds=100, end=("done", "party_gone"))
                self.judged(wanted, case, dc_lines=(), rec=record(result=result, failReason=reason))

    def test_a_raise_instead(self):
        # Whoever is raised stands up where the raiser stood.
        inside = Case("R4", more=lambda p, s: dict(at=BODY) if p == TANK and s < 90 else {}, seconds=610)
        self.judged("fail", inside, "from inside", dc_lines=(), rec=record())
        self.judged("no data", Case("R4", seconds=610), "from outside", dc_lines=(), rec=record())

    def test_neither(self):
        self.judged("fail", Case("R4", up=None, seconds=610), "no regroup", dc_lines=(), rec=record())


class WorldSideTest(unittest.TestCase):
    def setUp(self):
        self.source = re.sub(r"//[^\n]*", "", (RUNTIME / "DojoPatrolRez.cpp").read_text(encoding="utf-8"))

    def body(self, name):
        start = self.source.index(f"    void {name}(")
        return self.source[start:self.source.index("\n    }\n", start)]

    def test_it_is_registered(self):
        self.assertIn("AddSC_dojo_patrol_rez();", (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8"))
        self.assertEqual(self.source.count("void AddSC_dojo_patrol_rez()"), 3)  # one for each build

    def test_it_moves_the_party_once_and_only_while_the_run_is_paused(self):
        gather = self.body("Gather")
        self.assertEqual(self.source.count("NearTeleportTo("), 1)
        self.assertEqual(self.source.count("DespawnOrUnsummon("), 1)
        for change in ("NearTeleportTo(", "DespawnOrUnsummon("):
            self.assertLess(gather.index("if (!Pause(true))"), gather.index(change))

    def test_killat_kills_and_nothing_else_does(self):
        self.assertEqual(self.source.count("StartKillAt("), 1)
        self.assertNotRegex(self.source, r"\b(?:Kill|KillSelf|setDeathState|ResurectUsingRequestData|ResurrectPlayer|"
                                         r"SetHealth|SetPower|CastSpell)\(")
        strike = self.body("Strike")
        self.assertLess(strike.index("if (!Pause(false))"), strike.index("StartKillAt("))

    def test_the_pause_never_toggles(self):
        self.assertEqual(self.source.count("DoSpecificAction("), 1)
        self.assertRegex(self.source, r'DoSpecificAction\("dc pause", Event\("dc", on \? "pause" : "resume", ')

    def test_a_failed_or_stopped_case_lets_the_run_go_on(self):
        self.assertRegex(self.body("Step"), r'if \(step == "failed"\)\s*Pause\(false\);')
        self.assertIn('patrol.drive->Fail("stopped");', self.source)

    def test_only_bots_are_taken(self):
        self.assertIn("one = one && GET_PLAYERBOT_AI(player) && player->GetGroup()", self.body("FindParty"))
        self.assertIn("if (one && found.size() == PartySize)", self.body("FindParty"))


if __name__ == "__main__":
    unittest.main()
