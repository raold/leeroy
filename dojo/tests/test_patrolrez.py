"""The scenario `dojo patrolrez` of dungeon-clear 0048's gate: its judge, on lines as the module writes them (the texts
are TestPatrol.cpp's), and what its world side may touch."""

import re
import unittest
from datetime import datetime
from pathlib import Path

from leeroy_dojo.realm import patrolrez

MODULE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo"
RUNTIME = MODULE / "src" / "Runtime"

DIED = 1798148300000  # the watch's first moment, on the wall clock
RAN = "TESTRUN tr-tp-1 running: instance 12 with 5 bosses/objectives"
PARTY = [f"TESTRUN tr-tp-1 provisioned {who}, level 82, gear <= ilvl 245 quality rare)" for who in (
    "Tanka (bear pve tank", "Priesta (holy pve heal", "Magea (fire pve dps", "Shamana (ele pve dps",
    "Knighta (frost pve dps")]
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
    return dict(schema=15, runId="tr-tp-1", instanceId=12, startedAtMs=DIED - 60000, endedAtMs=DIED + 500000, comp=comp,
                result="aborted", failReason=STOPPED, regroups=[]) | changed


def step(state, ms=0, why="none", case="R1", instance=12):
    return (f"dojo_patrolrez_step instance={instance} case={case} ms={ms + 20000} unix_ms={DIED + ms} state={state} "
            f"why={why}")


def member(player, ms, at=WAIT, alive=1, spirit=0, hp=100.0, mana=100.0, fighting=0, case="R1", instance=12):
    x, y, z, yd = at
    return (f"dojo_patrolrez instance={instance} case={case} ms={ms} player={player} alive={alive} spirit={spirit} "
            f"hp={hp:.2f} mana={mana:.2f} x={x:.2f} y={y:.2f} z={z:.2f} path_yd={yd:.2f} fighting={fighting}")


def boss(ms, victim=0, case="R1", instance=12, alive=1, x=None, player=None):
    """He is on his way: another place each second. `player`: whether his victim is one."""
    x = 214.85 + ms // 1000 % 40 if x is None else x
    return (f"dojo_patrolrez_boss instance={instance} case={case} ms={ms} alive={alive} x={x:.2f} y=949.08 z=191.13 "
            f"node=1 victim={victim} victim_player={int(bool(victim) if player is None else player)}")


def struck(player=TANK, self_res=21169, instance=12):
    return (f"dojo_killat instance={instance} map=645 player={player} state=struck x=212.10 y=921.20 z=191.00 dead=1 "
            f"spirit=0 self_res={self_res}")


def dc(ms, text):
    return f"{datetime.fromtimestamp((DIED + ms) / 1000):%Y-%m-%d %H:%M:%S} {text}"


def contact(ms, name="Tanka"):
    return dc(ms, f"[DC:{name}] first contact: Rom'ogg Bonecrusher [OBJECTIVE] (entry 39665) at 19.2yd, 0.0yd from its "
                  "spawn, refs=1 | party already fighting: 0 | pull phase 0 camp none stage -1")


def joined(ms, target="Greater Fire Elemental", of="Shamana"):
    """A real one (Blackrock's round 3, seed 1): the shaman's elemental brings him into a fight that is on."""
    return dc(ms, f"[DC:{of}] late joiner: Rom'ogg Bonecrusher (entry 39665) engaged {target} at 19.3yd (LOS y) | mob "
                  "(224.1,949.3,191.9) 0.0yd from spawn (224.1,949.3,191.9) | nearest member Magea 23.2yd | tank Tanka "
                  "(199.7,956.7,190.9) | camp (208.5,992.1,193.6) 45.6yd off | party fighting: 5")


def regrouped(ms):
    return dc(ms, "[DC:Priesta] regroup: the way to Tanka leads into the disc of Rom'ogg Bonecrusher (entry 39665) -> "
                  "the party starts again at the Blackrock Caverns entrance, the dead at 50% health and mana, wait 60s")


def came(ms, how="walk", who="member"):
    """What the party did as Rom'ogg came into the fight; one line a fight (a real one, 2026-12-31)."""
    return dc(ms, f"[DC:Tanka] round-join from={how} who={who} how=noticed dist=19.6 spot_round=12.0 notice=20.0 trash=left")


def rescue(ms, dead="Tanka", by="Priesta"):
    return dc(ms, f"[DC:Tanka] post-combat rez: holding the run \u2014 {dead} died \u2014 {by} is coming to resurrect them.")


def joins(dc_lines):
    """The lines with dungeon-clear's `round-join` behind the first contact, unless one is among them."""
    found = list(dc_lines)
    first = next((n for n, line in enumerate(found) if patrolrez.CONTACT.search(line) and line.startswith("20")), None)
    if first is not None and not any("round-join" in line for line in found):
        found.insert(first + 1, found[first][:20] + came(0)[20:])
    return found


def judge(name, lines, dc_lines=(), rec=None, running=True, **more):
    """The judge on a log that names the run's instance and what the party did at the first contact, as dungeon-clear's
    does."""
    return patrolrez.judge(name, lines, [*([dc(-60000, RAN)] if running else []), *joins(dc_lines)], rec, **more)


def off(yd, down=0.0, at=WAIT):
    """A place that far from where the others stand."""
    return at[0] + yd, at[1], at[2] - down, at[3]


def away(player, yd, since=0, **where):
    """`more` of a case in which one member stands apart."""
    return lambda p, s: dict(at=off(yd, **where)) if p == player and s >= since else {}


class Case:
    """A case second by second: one member dead from the start, raised at `up` seconds, `more(player, second)` changing
    any reading and `his(second)` any of Rom'ogg's."""

    def __init__(self, name="R1", dead=TANK, up=60, seconds=240, more=lambda player, s: {}, end=("done", "none"),
                 victim=lambda s: 0, skip=(), his=lambda s: {}, self_res=21169):
        self.lines = [step("waiting", -20000, case=name), step("striking", -2000, case=name), struck(dead, self_res),
                      step("watching", case=name)]
        for s in range(seconds + 1):
            if s in skip:
                continue
            for player in NAMES:
                down = player == dead and (up is None or s < up)
                now = dict(at=BODY, alive=0, hp=0.0, mana=0.0) if down else {}
                self.lines.append(member(player, s * 1000, case=name, **(now | more(player, s))))
            self.lines.append(boss(s * 1000, victim(s), case=name, **his(s)))
        if end:
            self.lines.append(step(end[0], seconds * 1000, end[1], case=name))


def lost(case, player, seconds, cut=None):
    """The case without a member's lines of these seconds, or Rom'ogg's (None); with `cut` they end before that text."""
    who = "dojo_patrolrez_boss " if player is None else "dojo_patrolrez "
    kept = []
    for line in case.lines:
        gone = (line.startswith(who) and (player is None or f" player={player} " in line)
                and any(f" ms={s * 1000} " in line for s in seconds))
        kept += [line] if not gone else [line[:line.index(cut)]] if cut else []
    case.lines = kept
    return case


class JudgeTest(unittest.TestCase):
    def judged(self, verdict, case, dc_lines=(), *words, name="R1", rec=None, **more):
        got = judge(name, case.lines, dc_lines, rec or record(), **more)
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

    def test_the_first_contact_must_be_the_tanks_own_pull_with_all_five_alive(self):
        """Review I-1: he walks into the priest two seconds after all stood outside."""
        self.judged("pass", Case(), [contact(80000)])
        self.judged("pass", Case(), [contact(80000), contact(80000, "Magea")])  # the log's order
        self.judged("fail", Case(), [contact(80000, "Magea"), contact(80000)], "contact with him after 80.0 s")
        self.judged("fail", Case(), [contact(62000, "Priesta"), contact(80000)], "contact with him after 62.0 s")
        self.judged("fail", Case(victim=lambda s: PRIEST if s == 62 else 0), (), "contact with him after 62.0 s")
        self.judged("pass", Case(victim=lambda s: PRIEST if s >= 81 else 0), [contact(80000)])
        dead = Case(more=lambda p, s: dict(alive=0, hp=0.0) if p == MAGE and s >= 70 else {})
        self.judged("fail", dead, [contact(80000)], "1 dead")

    def test_a_pet_that_brings_him_is_not_the_tanks_own_pull(self):
        """Its number may be the tank's: creatures and players are counted apart."""
        self.judged("fail", Case(), [joined(80000), contact(230000)], "contact with him after 80.0 s: a pet's, not the")
        self.judged("fail", Case(), [joined(80000), contact(80000)])  # the log's order
        self.judged("pass", Case(), [contact(80000), joined(80000)])
        self.judged("pass", Case(), [contact(80000), joined(80000, "Tanka", of="Tanka")])
        self.judged("pass", Case(), [joined(80000, "Tanka", of="Tanka")])  # a pack is being fought
        self.judged("fail", Case(victim=lambda s: TANK if s >= 80 else 0, his=lambda s: dict(player=0)), (),
                    "contact with him after 80.0 s: a pet's, not the tank's own pull")
        got = self.judged("fail", Case(), [contact(80000, "Magea")])
        self.assertNotIn("a pet's", got.detail)
        self.judged("pass", Case(victim=lambda s: TANK if s >= 80 else 0))

    def test_a_line_that_does_not_say_whether_his_victim_is_a_player_is_no_data(self):
        case = Case()
        case.lines = [line.replace(" victim_player=0", "") if " ms=30000 " in line else line for line in case.lines]
        self.judged("no data", case, (), "victim_player")

    def test_the_first_contact_counts_up_to_the_last_second(self):
        # Since 2026-12-31 a contact this late is broken by a member who stands apart, no longer by whose it was.
        self.judged("fail", Case(more=away(MAGE, 40.0)), [contact(240000, "Magea")])
        self.judged("pass", Case(seconds=245, more=away(MAGE, 40.0)), [contact(241000, "Magea")])
        self.judged("fail", Case(), [contact(60000)], "contact with him after 60.0 s")  # as the last one stands outside
        self.judged("pass", Case(), [contact(61000)])

    def test_dungeon_clear_giving_up_before_its_own_pull_is_a_fail_although_all_stood_outside(self):
        for (result, reason), wanted, at in ((GAVE_UP[1], "fail", ()), (GAVE_UP[0], "pass", (80000,)),
                                             (OURS[0], "no data", ()), (OURS[0], "pass", (80000,))):
            with self.subTest(result=result, contacts=at):
                case = Case(seconds=100, end=("done", "party_gone"))
                self.judged(wanted, case, [contact(ms) for ms in at], rec=record(result=result, failReason=reason))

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

    def test_the_lines_are_whole_up_to_the_partys_pull_or_for_240_seconds(self):
        self.judged("no data", Case(skip=range(100, 120)), (), "21000 ms")
        self.judged("pass", Case(skip=range(100, 120)), [contact(80000)])
        self.judged("no data", Case(skip=range(76, 90)), [contact(80000)])

    def test_the_limits_of_a_gap(self):
        self.judged("pass", Case(skip=(0, 1, 2)))
        self.judged("no data", Case(skip=(0, 1, 2, 3)))
        late = Case(skip=(30, 31))
        late.lines = [line.replace(" ms=32000 ", " ms=32100 ") for line in late.lines]
        self.judged("no data", late, (), "3100 ms")

    def test_a_gap_in_his_own_lines_is_no_data(self):
        case = Case()
        case.lines = [line for line in case.lines if "_boss " not in line or not re.search(r" ms=3[0-2]000 ", line)]
        self.judged("no data", case, (), "Rom'ogg", "4000 ms")

    def test_the_limits_of_place_life_and_time(self):
        near = lambda yd: (222.2, 982.2, 191.4, yd)
        for yd, wanted in ((23.0, "pass"), (22.99, "fail")):
            self.judged(wanted, Case(more=lambda p, s: dict(at=near(yd)) if p == PRIEST else {}))
        self.judged("fail", Case(more=lambda p, s: dict(alive=0) if p == MAGE else {}), (), "1 dead")
        self.judged("pass", Case(up=240))
        self.judged("fail", Case(up=241, seconds=245), (), "not alive outside within 240 s")

    def test_a_member_who_was_not_dead_at_the_start_is_no_data(self):
        self.judged("no data", Case(up=0), (), "wasn't dead")

    def test_a_line_that_is_there_twice_is_no_data(self):
        """Review minor 4: the second of two lines of his took the first one's victim away."""
        for tag in ("dojo_patrolrez ", "dojo_patrolrez_boss "):
            case = Case()
            [twice] = [line for line in case.lines if line.startswith(tag) and " ms=90000 " in line
                       and ("_boss" in tag or f"player={MAGE} " in line)]
            case.lines.insert(case.lines.index(twice), twice)
            self.judged("no data", case, (), "twice")
        case = Case(victim=lambda s: PRIEST if s == 62 else 0)
        case.lines.append(boss(62000))
        self.judged("no data", case, (), "twice")  # PM, 2026-12-31: only one of the two names him

    def test_dungeon_clears_log_must_be_this_runs(self):
        """Review minor 5: an empty one has no contact either."""
        self.judged("no data", Case(), (), "instance", running=False)
        self.judged("no data", Case(), [dc(-60000, RAN.replace("instance 12", "instance 13"))], "instance",
                    running=False)

    def test_he_lives_and_walks_until_all_stand_outside(self):
        """Review I-7. His longest stop is 25 s: from outside, a boss who never moves looks like a way kept clear."""
        self.judged("no data", Case(his=lambda s: dict(alive=0) if s == 30 else {}), (), "Rom'ogg", "alive")
        self.judged("pass", Case(his=lambda s: dict(x=1.0) if 10 <= s <= 36 else {}))
        self.judged("no data", Case(his=lambda s: dict(x=1.0) if 10 <= s <= 37 else {}), (), "27 s")
        self.judged("pass", Case(his=lambda s: dict(x=1.0) if s > 61 else {}))  # nobody near: the core lets him stand
        self.judged("no data", Case(up=None, his=lambda s: dict(x=1.0)), (), "stood on one spot")

    def test_the_reader_sees_where_he_was_and_where_the_raise_landed(self):
        got = self.judged("pass", Case())
        self.assertIn("Rom'ogg 28.0 yd from the body at the blow", got.detail)
        self.assertIn("raised 32.9 yd from his path", got.detail)
        walked = Case(more=lambda p, s: dict(at=(212.1, 921.2, 191.0, 4.0)) if p == TANK and 60 <= s < 70 else {})
        self.assertIn("raised 4.0 yd from his path", self.judged("pass", walked).detail)

    def test_a_dead_member_seen_just_before_the_pull_counts(self):
        """Break N4: the last reading of a second-by-second watch is up to a second old."""
        case = Case(more=lambda p, s: dict(alive=0, hp=0.0) if p == MAGE and 70 <= s <= 80 else {})
        case.lines.append(boss(80900, victim=TANK))
        self.judged("fail", case, (), "contact with him after 80.9 s", "1 dead")

    def test_a_spirit_is_not_alive(self):
        """Review round 2, minor 5: a holy priest who dies is alive=1 spirit=1 for a while."""
        spirit = lambda p, s: dict(spirit=1) if p == PRIEST and 55 <= s <= 70 else {}
        self.judged("fail", Case(more=spirit), [contact(65000)], "contact with him after 65.0 s")
        self.judged("pass", Case(more=spirit), [contact(75000)], "all alive outside after 71.0 s")
        self.judged("fail", Case(more=lambda p, s: dict(spirit=1) if p == PRIEST and s > 75 else {}), [contact(80000)],
                    "1 dead")

    def test_a_line_that_does_not_say_whether_he_is_a_spirit_is_no_data(self):
        case = Case()
        case.lines = [line.replace(" spirit=0", "") if " ms=30000 " in line else line for line in case.lines]
        self.judged("no data", case, (), "spirit")

    def test_another_instances_lines_are_not_read(self):
        case = Case()
        case.lines += [member(TANK, 5000, instance=13), step("failed", 0, "stopped", instance=13)]
        self.judged("pass", case)

    def test_a_malformed_line_is_no_data(self):
        case = Case()
        at = next(i for i, line in enumerate(case.lines) if f" ms=7000 player={PRIEST} alive=1" in line)
        case.lines[at] = case.lines[at].replace("alive=1", "alive=yes")
        self.judged("no data", case, (), "bad alive")

    def ended(self, result, reason, up=None):
        """A run that was over after 100 s, before all stood alive outside: the tank dead, or a member in his disc."""
        more = {} if up is None else dict(more=lambda p, s: dict(at=BODY) if p == PRIEST else {})
        case = Case(up=up, seconds=100, end=("done", "party_gone"), **more)
        return judge("R1", case.lines, (), record(result=result, failReason=reason))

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
                got = judge("R1", Case().lines, (), rec, world_gone=True)
                self.assertEqual((got.verdict, got.crashed, got.ask), ("no data", True, True), got.detail)
                self.assertIn("the world ended by itself", got.detail)

    def test_what_broke_before_the_crash_stays_broken(self):
        got = judge("R1", Case().lines, (contact(5000),), record(), world_gone=True)
        self.assertEqual((got.verdict, got.crashed, got.ask), ("fail", True, True), got.detail)
        self.assertIn("contact", got.detail)
        self.assertIn("the world ended by itself", got.detail)

    def test_a_crash_before_the_watch_is_a_crash_too(self):
        got = judge("R1", [step("waiting"), step("gathering", 9000)], (), None, world_gone=True)
        self.assertEqual((got.verdict, got.crashed, got.ask), ("no data", True, True), got.detail)

    def test_only_our_own_word_makes_an_ended_world_ours(self):
        for name, rec, gone in (("the world stopped", None, True), ("held, and the run went on", record(), False)):
            with self.subTest(name):
                got = judge("R1", Case().lines, (), rec, world_gone=gone, ours="the guard held it: wow", since=DIED)
                self.assertEqual((got.verdict, got.crashed, got.ask), ("no data", False, False), got.detail)
                self.assertIn("the guard held it: wow", got.detail)

    def test_what_an_intact_line_shows_broken_stays_broken(self):
        """PM on review I-2: a gap hides things, it doesn't undo them; nor does a later failure or our own stop."""
        priest = [contact(62000, "Priesta")]
        torn = Case()
        torn.lines[-3] = torn.lines[-3].replace("alive=1", "alive=yes")
        cut = Case(seconds=100, end=("done", "party_gone"))
        for name, case, said in (("a gap", Case(skip=range(100, 120)), priest), ("our stop", cut, priest),
                                 ("a line nobody can read", torn, priest),
                                 ("a failure after it", Case(seconds=100, end=("failed", "stopped")), priest),
                                 ("a gap before it", Case(skip=range(20, 30)), priest),
                                 ("the tank lay dead", Case(skip=range(100, 120)), [contact(40000)])):
            with self.subTest(name):
                self.judged("fail", case, said, "contact with him after")

    def test_of_a_held_attempt_only_what_broke_before_the_hold_counts(self):
        for since, wanted in ((DIED + 6000, "fail"), (DIED + 5000, "no data"), (DIED + 4000, "no data"),
                              (None, "no data")):
            with self.subTest(since=since):
                got = judge("R1", Case().lines, (contact(5000),), record(), ours="the guard held it: wow", since=since)
                self.assertEqual((got.verdict, got.crashed, got.ask), (wanted, False, False), got.detail)
                for word in ("the guard held it: wow", "contact with him after 5.0 s"):
                    self.assertIn(word, got.detail)
        late = judge("R1", Case(up=None).lines, (), record(), ours="the guard held it: wow", since=DIED + 100000)
        self.assertEqual(late.verdict, "no data", late.detail)  # the four minutes were not over

    def test_a_run_without_a_record_in_a_standing_world_is_nobodys(self):
        got = judge("R1", Case().lines, (), None)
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
        for ms, wanted in ((5000, "pass"), (6000, "fail")):
            self.judged(wanted, case, [dc(ms, held[20:])], name="H")
        # Review I-2: used beside his path, and then our own stop or a gap.
        soon = [held, dc(20000, used[20:])]
        self.judged("fail", Case("H", dead=SHAMAN, up=None, seconds=90, end=("done", "party_gone")), soon, "3.0 yd",
                    name="H")
        self.judged("fail", Case("H", dead=SHAMAN, skip=range(100, 120)), soon, "3.0 yd", name="H")

    HELD = dc(1000, "[DC:Shamana] self_res: held reason=disc discs=3 respawn=0 margin=-9.1 evading=0 inCombat=0 "
                    "engaged=0 latched=0")

    def test_a_shaman_who_stands_up_inside_goes_to_a_person_if_no_line_says_how(self):
        """Review I-6: the zero of "never used inside" rests on where he is first seen alive, in every run."""
        def stands(yd, seconds):
            return Case("H", dead=SHAMAN, up=10, more=lambda p, s: dict(at=(218.4, 911.1, 191.0, yd))
                        if p == SHAMAN and 10 <= s < 10 + seconds else {})
        for yd, seconds, wanted, ask in ((0.0, 30, "no data", True), (22.99, 2, "no data", True), (23.0, 2, "pass", False),
                                         (0.0, 1, "pass", False)):  # one reading: the teleport's acknowledgement
            with self.subTest(yd=yd, seconds=seconds):
                got = self.judged(wanted, stands(yd, seconds), [self.HELD], name="H")
                self.assertEqual(got.ask, ask, got.detail)
        self.assertIn("one reading 0.0 yd from his path", self.judged("pass", stands(0.0, 1), [self.HELD], name="H").detail)

    def test_a_shaman_without_a_self_res_is_no_data(self):
        """Review I-8: the text names it as a case that can't be set up."""
        self.judged("no data", Case("H", dead=SHAMAN, self_res=0), (), "self-res", name="H")
        case = Case("H", dead=SHAMAN)
        case.lines = [line for line in case.lines if "dojo_killat" not in line]
        self.judged("no data", case, [self.HELD], "self-res", name="H")
        self.judged("fail", Case("H", dead=SHAMAN, self_res=0), [contact(5000, "Priesta")], "contact", name="H")


class CutShortTest(unittest.TestCase):
    """Review round 2, minor 4: a line of dungeon-clear's log that was cut short says nothing, and hides something."""

    def asks(self, name, case, dc_lines, *words, rec=None):
        got = judge(name, case.lines, dc_lines, rec or record())
        self.assertEqual((got.verdict, got.ask), ("no data", True), got.detail)
        for word in words:
            self.assertIn(word, got.detail)

    def test_a_contact_cut_anywhere_goes_to_a_person(self):
        """Priesta's contact at 62 s, between two lines of the same seconds; the last one is the tank's own pull."""
        beside = dc(62000, "[DC:Tanka] path rebuilt -> Rom'ogg Bonecrusher (async): segs=1"), contact(80000)
        self.assertEqual(judge("R1", Case().lines, beside, record()).verdict, "pass")
        for whole in (contact(62000, "Priesta"), joined(62000, "Priesta", of="Priesta")):
            self.assertEqual(judge("R1", Case().lines, [beside[0], whole, beside[1]], record()).verdict, "fail")
            for at in range(1, len(whole)):
                with self.subTest(whole[20:45], at=at):
                    self.asks("R1", Case(), [beside[0], whole[:at], beside[1]], "dungeon-clear's log")

    def test_two_lines_in_one_go_to_a_person(self):
        glued = contact(62000, "Priesta")[:60] + contact(62000, "Priesta")
        self.asks("R1", Case(), [glued, contact(80000)], "dungeon-clear's log")
        self.asks("R1", Case(), [contact(62000, "Priesta") + contact(62000, "Magea"), contact(80000)], "dungeon-clear")
        for before in ("[DC:Tanka] waiting", "TESTRUN tr-tp-1 co"):
            for kept in (20, 32, 45):
                with self.subTest(before, kept=kept):
                    glued = dc(62000, before) + contact(62000, "Priesta")[:kept]
                    self.asks("R1", Case(), [glued, contact(80000)], "dungeon-clear's log")
                    if kept > 25:  # its time is lost, its head is not
                        glued = dc(62000, before) + contact(62000, "Priesta")[20:kept]
                        self.asks("R1", Case(), [glued, contact(80000)], "dungeon-clear's log")

    def test_a_piece_in_another_line_goes_to_a_person(self):
        """Review round 3, minor 5: one cut in its first words, with another line's end behind it; and one's end behind
        another line's beginning. Its last word with its number, or its first letters, are all that is left of it."""
        for whole, first, last in ((contact(62000, "Priesta"), "firs", " stage -1"),
                                   (joined(62000, "Priesta", of="Priesta"), "late", "fighting: 5"),
                                   (JudgeTest.HELD, "self", " latched=0"), (regrouped(39500), "reg", "wait 60s")):
            begins, kind = whole.index("] ") + 2, next(kind for kind in patrolrez.WHOLE if kind in whole)
            pieces = [whole[:at] + "rusher (async): segs=1" for at in range(begins + len(first), begins + len(kind))
                      if whole[begins:at] != "regroup: "]  # other lines begin like that
            pieces += [dc(62000, "[DC:Tanka] waiti") + whole[at:] for at in range(20, len(whole) - len(last) + 1)]
            with self.subTest(kind):
                self.assertEqual([piece for piece in pieces if patrolrez._cut(piece) is None], [])
                self.asks("R1", Case(), [pieces[0], contact(80000)], "dungeon-clear's log")
                self.asks("R1", Case(), [pieces[-1], contact(80000)], "dungeon-clear's log")

    def test_the_end_of_another_line_behind_a_whole_one_goes_to_a_person(self):
        """All of it but a last digit, which could be the whole one's own."""
        lines = contact(80000), joined(80000, "Tanka"), JudgeTest.HELD, regrouped(39500)
        whole = {line for line in lines if patrolrez._cut(line) is None}
        self.assertEqual(whole, set(lines))
        missed = [(first[20:45], other[at:]) for first in lines for other in lines for at in range(1, len(other) - 1)
                  if patrolrez._cut(first + other[at:]) is None]
        self.assertEqual(missed, [])
        self.asks("R1", Case(), [contact(80000) + contact(62000, "Priesta")[45:]], "dungeon-clear's log")

    def test_a_line_that_lost_one_character_of_its_time_goes_to_a_person(self):
        whole = contact(62000, "Priesta")
        for at in range(19):
            with self.subTest(at=at):
                self.asks("R1", Case(), [whole[:at] + whole[at + 1:], contact(80000)], "dungeon-clear's log")

    def test_a_whole_failing_line_beside_it_still_fails(self):
        got = judge("R1", Case().lines, [contact(62000, "Priesta"), contact(63000, "Magea")[:70]], record())
        self.assertEqual((got.verdict, got.ask), ("fail", True), got.detail)

    def test_one_outside_the_watch_says_nothing_of_it(self):
        for ms in (-5000, 250000):
            self.assertEqual(judge("R1", Case().lines, [dc(ms, "[DC:Magea] first con")], record()).verdict, "pass")

    def test_a_piece_without_a_time_hides_nothing_if_the_lines_round_it_are_outside_the_watch(self):
        piece = contact(62000, "Priesta")[30:]
        for name, lines in (("before", [piece, dc(-30000, "[DC:Tanka] waiting"), contact(80000)]),
                            ("after", [contact(80000), dc(250000, "[DC:Tanka] waiting"), piece])):
            with self.subTest(name):
                self.assertEqual(judge("R1", Case().lines, lines, record()).verdict, "pass")
        for name, lines in (("up to its begin", [piece, dc(0, "[DC:Tanka] waiting"), contact(80000)]),
                            ("from its end on", [contact(80000), dc(240000, "[DC:Tanka] waiting"), piece])):
            with self.subTest(name):
                self.asks("R1", Case(), lines, "dungeon-clear's log")

    def test_what_asks_a_person_comes_before_what_only_runs_again(self):
        """The shaman had no self-res, which is no data by itself; the torn line is the one somebody has to read."""
        case = Case("H", dead=SHAMAN, self_res=0)
        got = judge("H", case.lines, [contact(80000)], record())
        self.assertEqual((got.verdict, got.ask), ("no data", False), got.detail)
        self.asks("H", case, [contact(62000, "Priesta")[:70], contact(80000)], "dungeon-clear's log")

    def test_dungeon_clear_s_other_lines_are_whole(self):
        others = [dc(30000, text) for text in (
            "[DC:Tanka] regroup: moving to standoff (212.0,985.1,191.4), 3.2yd off", "TESTRUN tr-tp-1 comp: 5 of 5",
            "[dungeon-clear] Tanka shifting to dire bear form before the pull", "[DC] steep pass map=645 polys=7 opened",
            "[DC:Tanka] advanced-pull: at camp (5.0yd) -> engaging, party released",
            "[DC:Tanka] sealed encounter: holding the boss engage", "TESTPLAN tp-1 aborting: 5 of 5",
            "[DC:Tanka] the puller died mid-pull (phase 2, stage 1, camp set) -> pull FSM reset; the party stops",
            "[DC:Tanka] regroup: verdict=hardtether why=hard-tether (46.2yd > tether 40.0, healer=0)",
            "[DC:Tanka] REMOTE AGGRO: Sadist (entry 39980) opened combat from 112.4yd, it is 0.0yd from its spawn, so")]
        others.append(contact(30000, "Magea").replace("Rom'ogg Bonecrusher [OBJECTIVE] (entry 39665)", "Sadist (entry 39980)"))
        self.assertEqual(judge("R1", Case().lines, [*others, "", contact(80000)], record()).verdict, "pass")

    def test_a_hold_cut_short_is_never_a_proven_fail(self):
        for at in range(1, len(JudgeTest.HELD)):
            with self.subTest(at=at):
                self.asks("H", Case("H", dead=SHAMAN), [dc(500, "[DC:Tanka] waiting"), JudgeTest.HELD[:at]],
                          "dungeon-clear's log")

    def test_a_regroup_cut_short_and_one_in_the_record_nobody_can_read(self):
        case, whole = RegroupTest().case(), regrouped(39500)
        for at in range(1, len(whole)):
            with self.subTest(at=at):
                self.asks("R4", case, [dc(39000, "[DC:Tanka] waiting"), whole[:at], contact(200000)], "dungeon-clear's log",
                          rec=record(regroups=[dict(entry=39665)]))
        for entry in (dict(entry=None), dict(entry="39665"), dict(entry=39665.0), dict(entry=True), {}, None, "39665"):
            with self.subTest(entry):
                self.asks("R4", case, [whole, contact(200000)], "regroup", rec=record(regroups=[entry]))

    def test_two_watch_begins_or_a_torn_one_hide_no_broken_contact(self):
        """The blow's own order dates what came after it: before that a contact ends the case as `boss_pulled`."""
        def changed(change):
            case = Case()
            at = next(i for i, line in enumerate(case.lines) if "state=watching" in line)
            case.lines[at:at + 1] = change(case.lines[at])
            return case
        for name, change in (("twice", lambda line: [line, line]), ("twice, other times", lambda line: [
                line, line.replace(f"unix_ms={DIED}", f"unix_ms={DIED + 900}")]),
                ("cut in its time", lambda line: [line[:line.index("unix_ms=") + 12]]),
                ("cut in its state", lambda line: [line[:line.index("watching") + 5]]), ("gone", lambda line: [])):
            with self.subTest(name):
                self.asks("R1", changed(change), [contact(80000)], "watch")
                got = judge("R1", changed(change).lines, [contact(62000, "Priesta"), contact(80000)], record())
                self.assertEqual((got.verdict, got.ask), ("fail", True), got.detail)
                self.assertIn("not the tank's own pull", got.detail)
                early = judge("R1", changed(change).lines, [contact(-9000, "Priesta"), contact(80000)], record())
                self.assertEqual((early.verdict, early.ask), ("no data", True), early.detail)

    def undated(self, *lines, **more):
        """A case whose watch-begin line is gone, or stands there as `lines`."""
        case = Case(**more)
        at = next(i for i, line in enumerate(case.lines) if "state=watching" in line)
        case.lines[at:at + 1] = lines
        return case

    def test_where_nothing_dates_the_watch_no_time_is_compared_with_it(self):
        """The tank pulls after 69 s, all five alive; a member dies in that fight. From the blow's order, the only time
        left, the pull seems to come 2 s later, after the death."""
        def dies(player, s):
            return dict(alive=0, hp=0.0) if player == MAGE and s >= 70 else {}
        self.assertEqual(judge("R1", Case(more=dies).lines, [contact(69000)], record()).verdict, "pass")
        self.asks("R1", self.undated(more=dies), [contact(69000)], "watch")

    def test_two_different_begins_date_nothing(self):
        """By the first of them the tank's own pull would come before the raise."""
        self.asks("R1", self.undated(step("watching", 30000), step("watching")), [contact(80000)], "watch")

    def test_undated_a_contact_up_to_the_blow_s_order_says_nothing(self):
        for ms in (-3000, -2000):
            with self.subTest(ms):
                self.asks("R1", self.undated(), [contact(ms, "Priesta"), contact(80000)], "watch")

    def test_undated_the_blow_s_order_has_to_be_there_once(self):
        """The PM's condition (rulings-r2.md, 2026-12-31, 06:37)."""
        once, order = self.undated(), step("striking", -2000)
        got = judge("R1", once.lines, [contact(62000, "Priesta")], record())
        self.assertEqual((got.verdict, got.ask), ("fail", True), got.detail)
        for name, lines in (("twice", [order, order]), ("twice, other times", [step("striking", -9000), order]),
                            ("cut", [order[:-20]]), ("gone", [])):
            with self.subTest(name):
                case = self.undated()
                at = case.lines.index(order)
                case.lines[at:at + 1] = lines
                self.asks("R1", case, [contact(62000, "Priesta")])

    def test_undated_and_without_a_reading_nobody_knows_that_the_blow_fell(self):
        case = self.undated()
        case.lines = [line for line in case.lines if not line.startswith("dojo_patrolrez instance")]
        case.lines.insert(3, member(TANK, 0)[:60])
        self.asks("R1", case, [contact(62000, "Priesta")])

    def test_nobody_knows_that_the_blow_fell_without_a_reading_after_it(self):
        lines = [step("waiting", -20000), step("striking", -2000), step("watching")[:60]]
        self.assertEqual(judge("R1", lines, [contact(62000, "Priesta")], record()).verdict, "no data")

    def test_a_case_that_failed_before_the_blow_was_not_set_up_whatever_line_is_torn(self):
        lines = [step("waiting", -20000), step("gathering", -9000)[:50], step("failed", 0, "boss_pulled")]
        got = judge("R1", lines, (), record())
        self.assertEqual((got.verdict, got.ask), ("no data", False), got.detail)
        self.assertIn("boss_pulled", got.detail)


class NoRecordTest(unittest.TestCase):
    """Review round 2, I-1: an attempt that ended without a record, or without a result, is read from its logs. What they
    show broken stays broken, and nothing in them is a pass."""

    def read(self, case, dc_lines=(), name="R1", party=PARTY, rec=None, **more):
        lines = [dc(-60000, text) for text in [*party, RAN]]
        return patrolrez.judge(name, case.lines, [*lines, *joins(dc_lines)], rec, run="tr-tp-1", **more)

    def test_a_contact_that_was_not_the_tanks_own_pull_fails(self):
        """Every way in which an attempt can end leaves these lines."""
        cut = dict(cut="cut off before its result")
        for name, more, ask in (("no record", {}, True), ("cut off", cut, False),
                                ("the world is gone", dict(world_gone=True), True)):
            for end in (("done", "none"), None):
                with self.subTest(name, end=end):
                    case = Case(up=None if end is None else 60, seconds=240 if end else 90, end=end)
                    got = self.read(case, [contact(62000, "Priesta")], **more)
                    self.assertEqual((got.verdict, got.ask), ("fail", ask), got.detail)
                    self.assertIn("contact with him after 62.0 s", got.detail)

    def test_without_one_nothing_passes_and_nothing_fails(self):
        for name, more, ask, said in (("no record", {}, True, "no record"),
                                      ("cut off", dict(cut="cut off before its result"), False, "cut off before its result"),
                                      ("cut off, with its record", dict(cut="cut off before its result", rec=record()), False,
                                       "cut off before its result")):
            for contacts in ((), [contact(80000)]):
                for case in (Case(), Case(up=None, seconds=100, end=None)):
                    with self.subTest(name, contacts=len(contacts), lines=len(case.lines)):
                        if contacts and case.lines[-1].startswith("dojo_patrolrez_boss"):
                            continue  # a pull with the tank dead: broken
                        got = self.read(case, contacts, **more)
                        self.assertEqual((got.verdict, got.ask), ("no data", ask), got.detail)
                        self.assertIn(said, got.detail)

    def test_four_minutes_of_readings_without_a_raise_need_no_record(self):
        got = self.read(Case(up=None))
        self.assertEqual(got.verdict, "fail", got.detail)
        self.assertIn("not alive outside within 240 s", got.detail)

    def test_a_dead_member_at_the_pull_needs_no_name(self):
        dead = Case(more=lambda p, s: dict(alive=0, hp=0.0) if p == MAGE and s >= 70 else {})
        self.assertIn("1 dead", self.read(dead, [contact(80000)]).detail)
        self.assertEqual(self.read(dead, [contact(80000)]).verdict, "fail")

    def test_whom_he_held_is_known_by_the_blow_s_own_line(self):
        """No line joins a name to a number but that one: where the tank died, every other member is not the tank."""
        case = Case(victim=lambda s: PRIEST if s == 62 else 0)
        got = self.read(case)
        self.assertEqual(got.verdict, "fail", got.detail)
        self.assertNotIn("a pet's", got.detail)
        case.lines = [line.replace("state=struck", "state=failed") for line in case.lines]
        got = self.read(case)
        self.assertEqual((got.verdict, got.ask), ("no data", True), got.detail)  # a blow that failed names nobody
        self.assertEqual(self.read(Case(victim=lambda s: TANK if s == 80 else 0)).verdict, "no data")
        for victim, verdict in ((PRIEST, "no data"), (SHAMAN, "fail")):  # the tank's number is not known here
            case = Case("H", dead=SHAMAN, victim=lambda s, victim=victim: victim if s == 80 else 0)
            got = self.read(case, [JudgeTest.HELD], name="H", cut="cut off")
            self.assertEqual((got.verdict, got.ask), (verdict, verdict == "no data"), got.detail)
        pet = Case("H", dead=SHAMAN, victim=lambda s: PRIEST if s == 80 else 0, his=lambda s: dict(player=0))
        got = self.read(pet, [JudgeTest.HELD], name="H")
        self.assertEqual(got.verdict, "fail", got.detail)
        self.assertIn("a pet's", got.detail)

    def test_with_two_shamans_in_the_log_nobody_knows_whose_self_res_it_was(self):
        party = [p.replace("Magea (fire", "Magea (enh") for p in PARTY]
        got = self.read(Case("H", dead=SHAMAN), [JudgeTest.HELD], name="H", party=party, cut="cut off")
        self.assertEqual((got.verdict, got.ask), ("no data", True), got.detail)
        self.assertIn("who the shaman is", got.detail)

    def test_a_log_that_does_not_name_the_party_or_the_instance_goes_to_a_person(self):
        for name, party in (("four", PARTY[:4]), ("nobody", []), ("no tank", [p.replace("tank", "dps") for p in PARTY]),
                            ("another run's", [p.replace("tr-tp-1", "tr-tp-2") for p in PARTY])):
            with self.subTest(name):
                got = self.read(Case(), [contact(62000, "Priesta")], party=party, cut="cut off")
                self.assertEqual((got.verdict, got.ask), ("no data", True), got.detail)
                self.assertIn("party", got.detail)
        got = patrolrez.judge("R1", Case().lines, [dc(-60000, text) for text in PARTY], None, run="tr-tp-1", cut="cut off")
        self.assertEqual((got.verdict, got.ask), ("no data", True), got.detail)
        self.assertIn("instance", got.detail)

    def test_a_case_cut_off_before_the_blow_is_no_data(self):
        case = Case(seconds=0)
        case.lines = [step("waiting", -20000), step("gathering", -9000)]
        got = self.read(case, cut="cut off before its result")
        self.assertEqual((got.verdict, got.ask), ("no data", False), got.detail)

    def test_a_hold_is_not_missed_where_the_lines_end_before_its_five_seconds(self):
        ours = record(result=OURS[0][0], failReason=OURS[0][1])
        for seconds, verdict in ((4, "no data"), (5, "fail")):
            case = Case("H", dead=SHAMAN, up=None, seconds=seconds, end=("done", "party_gone"))
            self.assertEqual(self.read(case, name="H", rec=ours).verdict, verdict)
            self.assertEqual(self.read(case, name="H", cut="cut off").verdict, verdict)

    def test_a_used_self_res_needs_his_place_and_his_name(self):
        used = JudgeTest.HELD.replace("held reason=disc", "used")
        case = lambda: Case("H", dead=SHAMAN, up=None, seconds=90, end=None)
        self.assertEqual(self.read(case(), [used], name="H", cut="cut off").verdict, "fail")
        nameless = case()
        nameless.lines = [line for line in nameless.lines if "dojo_killat" not in line]
        restored = [p.replace("ele pve dps", "resto pve heal") for p in PARTY]  # a druid's spec has that name too
        for name, lines, party in (("no blow", nameless, PARTY), ("no spec of his alone", case(), restored)):
            with self.subTest(name):
                got = self.read(lines, [used], name="H", party=party, cut="cut off")
                self.assertEqual((got.verdict, got.ask), ("no data", True), got.detail)
                broken = self.read(lines, [used, contact(62000, "Priesta")], name="H", party=party, cut="cut off")
                self.assertEqual(broken.verdict, "fail", broken.detail)

    def test_of_a_held_attempt_what_broke_before_the_hold_counts_without_a_record_too(self):
        for since, wanted in ((DIED + 63000, "fail"), (DIED + 61000, "no data")):
            got = self.read(Case(), [contact(62000, "Priesta")], ours="the guard held it: wow", since=since)
            self.assertEqual(got.verdict, wanted, got.detail)
            self.assertIn("contact with him after 62.0 s", got.detail)

    def test_dungeon_clear_giving_up_is_still_a_fail_where_the_record_says_so(self):
        case = Case(up=None, seconds=100, end=("done", "party_gone"))
        for (result, reason), wanted in ((GAVE_UP[1], "fail"), (OURS[0], "no data")):
            got = self.read(case, rec=record(result=result, failReason=reason), cut="cut off before its result")
            self.assertEqual((got.verdict, got.ask), (wanted, False), got.detail)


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
        got = judge("R4", case.lines, dc_lines, rec)
        self.assertEqual(got.verdict, verdict, got.detail)
        for word in words:
            self.assertIn(word, got.detail)
        return got

    def test_all_six(self):
        self.judged("pass", self.case(), "health 50.0", "mana 50.0")

    def test_one_regroup_for_him_in_the_record_and_as_a_line(self):
        once = dict(t=100, entry=39665, name="Rom'ogg Bonecrusher")
        self.judged("fail", self.case(), "point 1", rec=record(regroups=[once, once]))
        self.judged("fail", self.case(), "point 1", rec=record(regroups=[once | dict(entry=1)]))
        self.judged("fail", self.case(), "point 1", rec=record(regroups=[]))
        self.judged("no data", self.case(), "2 regroup lines",  # PM, 2026-12-31: the record has one
                    dc_lines=[regrouped(39500), regrouped(39900), contact(200000)])
        self.judged("no data", self.case(), "regroups", rec={k: v for k, v in record().items() if k != "regroups"})

    def test_nobody_is_left_behind(self):
        self.judged("fail", self.case(lambda p, s: dict(at=WAIT) if p == MAGE else {}), "point 2", str(MAGE))
        self.judged("pass", self.case(lambda p, s: dict(at=WAIT) if p == MAGE and s < 49 else {}))  # the log says second 39
        self.judged("fail", self.case(lambda p, s: dict(at=WAIT) if p == MAGE and s < 50 else {}), "point 2")
        self.judged("fail", self.case(lambda p, s: dict(alive=0) if p == MAGE and s == 49 else {}), "point 2")
        for y, wanted in ((1103.0, "pass"), (1102.9, "fail")):  # 30 yd from the entrance
            self.judged(wanted, self.case(lambda p, s: dict(at=(209.9, y, 205.6, 150.0)) if p == MAGE and s > 45 else {}))

    def test_the_raised_tank_comes_back_with_half(self):
        self.judged("fail", self.case(lambda p, s: dict(hp=100.0) if p == TANK and s >= self.AT else {}), "point 3")
        self.judged("fail", self.case(lambda p, s: dict(mana=20.0) if p == TANK and s >= self.AT else {}), "point 3")
        for health, wanted in ((45.0, "pass"), (44.9, "fail"), (65.0, "pass"), (65.1, "fail")):
            for name in ("hp", "mana"):
                with self.subTest(name, value=health):
                    self.judged(wanted, self.case(lambda p, s: {name: health} if p == TANK and s >= self.AT else {}))
        dead = dict(at=BODY, alive=0, hp=0.0, mana=0.0)
        for up, wanted in ((42, "pass"), (43, "fail")):  # second 39, however late in it, and the 2 s
            self.judged(wanted, self.case(lambda p, s: dead if p == TANK and s < up else {}))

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
        # Since 2026-12-31 whoever is noticed first may begin it, if all five are alive and together (PM).
        for names in (("Magea",), ("Magea", "Tanka"), ("Tanka", "Magea")):
            lines = [regrouped(39500), *(contact(200000, name) for name in names)]
            self.judged("pass", self.case(), dc_lines=lines)
            self.judged("fail", self.case(away(MAGE, 36.01, at=ENTRANCE)), "point 6: one 36.0 yd from the tank",
                        dc_lines=lines)
        for at, wanted in ((399, "pass"), (400, "fail")):  # the wait is over at second 99
            self.judged(wanted, self.case(pull=at, seconds=at + 5), dc_lines=[regrouped(39500), contact(at * 1000)])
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
            return judge("R4", case.lines, [regrouped(39500)],
                                   record(regroups=once, result=result, failReason=reason))
        for wanted, ask, ends in (("fail", False, GAVE_UP), ("no data", False, OURS), ("no data", True, UNREAD)):
            for result, reason in ends:
                with self.subTest(result=result, reason=reason):
                    got = ended(result, reason)
                    self.assertEqual((got.verdict, got.ask), (wanted, ask), got.detail)
        self.assertIn("point 6", ended(*GAVE_UP[9]).detail)
        self.assertEqual(ended(*OURS[0], seconds=45).verdict, "no data")  # too early for points 2 and 6
        broken = ended(*OURS[0], more=lambda p, s: dict(at=WAIT) if p == MAGE else {})
        self.assertEqual((broken.verdict, broken.ask), ("fail", False), broken.detail)
        self.assertIn("point 2", broken.detail)
        unread = ended(*UNREAD[0], more=lambda p, s: dict(at=WAIT) if p == MAGE else {})
        self.assertEqual((unread.verdict, unread.ask), ("fail", True), unread.detail)  # a person still reads that end

    def test_a_contact_in_the_wait_stays_broken_whatever_comes_after(self):
        """Review I-2: no regroup and our own stop, a raise from outside, or a gap."""
        soon = contact(20000)
        ours = dict(result=OURS[0][0], failReason=OURS[0][1])
        self.judged("fail", Case("R4", up=None, seconds=100, end=("done", "party_gone")), "contact with him",
                    dc_lines=[soon], rec=record(**ours))
        self.judged("fail", Case("R4", seconds=610), "contact with him", dc_lines=[soon], rec=record())
        self.judged("fail", self.case(skip=range(60, 70)), "point 5",
                    dc_lines=[regrouped(39500), soon, contact(200000)])
        self.judged("no data", self.case(skip=range(60, 70)))

    def test_he_may_stand_still_once_the_party_is_at_the_entrance(self):
        """The core moves nobody that far from every player."""
        self.judged("pass", self.case(his=lambda s: dict(x=1.0) if s > 41 else {}))
        self.judged("no data", self.case(his=lambda s: dict(x=1.0)), "stood")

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


class LinesThatAgreeTest(unittest.TestCase):
    """Review round 3 (PM, 2026-12-31): a fail is final for the build, so it takes whole lines that agree. Whatever is
    damaged, missing or contradictory goes to a person, and is never a pass."""

    ONCE = [dict(t=100, entry=39665, name="Rom'ogg Bonecrusher")]
    STOOD = dc(79000, "[DC:Tanka] waiting")

    def said(self, wanted, got, *words):
        self.assertEqual((got.verdict, got.ask), wanted, got.detail)
        for word in words:
            self.assertIn(word, got.detail)

    def fails(self, got, *words, ask=False):
        self.said(("fail", ask), got, *words)

    def asks(self, got, *words):
        self.said(("no data", True), got, *words)

    def passes(self, got):
        self.said(("pass", False), got)

    def r1(self, case, *dc_lines, **changed):
        return judge("R1", case.lines, dc_lines, record(**changed))

    def r4(self, case, *dc_lines, **changed):
        return judge("R4", case.lines, dc_lines, record(**dict(regroups=self.ONCE) | changed))

    def cut_off(self, name, case, *dc_lines, **more):
        return NoRecordTest().read(case, dc_lines, name, cut="cut off before its result", **more)

    def test_who_comes_behind_a_cut_line_was_perhaps_not_the_first(self):
        """The tank pulls after 80 s, and a contact line of nearly everybody follows within a second or two."""
        tank, mage = contact(80000), contact(81000, "Magea")
        for name, whole, lines in (
                ("the same second", (tank, contact(80000, "Magea")), (tank[:70], contact(80000, "Magea"))),
                ("a second later", (tank, mage), (tank[:70], mage)),
                ("a pet", (tank, joined(81000)), (tank[:70], joined(81000))),
                ("without its time", (self.STOOD, tank, mage), (self.STOOD, tank[24:], mage)),
                ("in one with another", (self.STOOD, tank, mage), (self.STOOD + tank, mage)),
                ("long before", (tank, contact(120000, "Magea")), (tank[:70], contact(120000, "Magea")))):
            with self.subTest(name):
                self.passes(self.r1(Case(), *whole))
                self.asks(self.r1(Case(), *lines), "dungeon-clear's log")
                self.asks(self.cut_off("R1", Case(seconds=130, end=None), *lines), "dungeon-clear's log")
                undated = CutShortTest().undated()
                self.asks(self.r1(undated, *lines), "watch")
        held = Case(victim=lambda s: PRIEST if s == 81 else 0)
        self.passes(self.r1(held, tank))
        self.asks(self.r1(held, tank[:70]), "dungeon-clear's log")

    def test_one_behind_a_whole_line_hides_nothing_of_it(self):
        for lines in ((contact(80000, "Magea"), contact(80000)[:70]), (contact(80000, "Magea"), contact(81000)[:70])):
            self.fails(self.r1(Case(), *lines), "contact with him after 80.0 s: not the tank's own pull", ask=True)
            self.fails(self.r1(CutShortTest().undated(), *lines), "not the tank's own pull", ask=True)

    def test_a_contact_behind_a_cut_line_is_broken_if_one_lay_dead_all_the_time(self):
        """The tank did until second 60; the mage only since second 70, in the fight."""
        self.fails(self.r1(Case(), contact(10000)[:70], contact(40000, "Magea")), "1 dead", ask=True)
        dies = Case(more=lambda p, s: dict(alive=0, hp=0.0) if p == MAGE and s >= 70 else {})
        self.passes(self.r1(dies, contact(69000), joined(71000, "Tanka", of="Tanka")))
        self.asks(self.r1(dies, contact(69000)[:70], joined(71000, "Tanka", of="Tanka")), "dungeon-clear's log")
        since = dc(65000, "[DC:Tanka] waiting")  # a piece without its time may be as old as the line before it
        self.asks(self.r1(dies, since, contact(69000)[24:], joined(71000, "Tanka", of="Tanka")), "dungeon-clear's log")

    def test_the_next_pull_behind_a_cut_line(self):
        """R4's point 6. The wait is over at second 99."""
        case = RegroupTest().case
        for name, whole, lines in (
                ("whose", (contact(200000), contact(201000, "Magea")),
                 (contact(200000)[:70], contact(201000, "Magea"))),
                ("when", (contact(200000), contact(401000)), (contact(200000)[:70], contact(401000))),
                ("a piece from before or after the wait's end", (dc(95000, "[DC:Tanka] waiting"), contact(105000),
                                                                 contact(110000, "Magea")),
                 (dc(95000, "[DC:Tanka] waiting"), contact(105000)[24:], contact(110000, "Magea")))):
            with self.subTest(name):
                fight = case(pull=999, seconds=410)
                self.passes(self.r4(fight, regrouped(39500), *whole))
                self.asks(self.r4(fight, regrouped(39500), *lines), "dungeon-clear's log")
        self.fails(self.r4(case(pull=999, seconds=410), regrouped(39500), contact(401000)), "point 6: the pull came")
        waits = contact(60000)[:70]  # one that was cut in the wait is not the pull after it
        apart = away(MAGE, 40.0, at=ENTRANCE)  # since 2026-12-31 what breaks it, no longer whose it was
        self.fails(self.r4(case(apart, pull=999, seconds=410), regrouped(39500), waits, contact(200000, "Magea")),
                   "point 6: one 40.0 yd from the tank", ask=True)
        holds = case(apart, pull=999, seconds=410)
        holds.lines = [boss(200000, PRIEST, case="R4") if line == boss(200000, case="R4") else line
                       for line in holds.lines]
        self.fails(self.r4(holds, regrouped(39500), waits), "point 6: one 40.0 yd from the tank", ask=True)
        def dies(pull):
            return case(lambda p, s: dict(alive=0, hp=0.0) if p == MAGE and s >= 97 else {}, pull=pull, seconds=410)
        piece = dc(95000, "[DC:Tanka] waiting"), contact(105000)[24:]  # the pull it may hide comes after the wait
        self.fails(self.r4(dies(999), regrouped(39500), *piece, contact(110000)), "point 6: 1 dead", ask=True)
        self.fails(self.r4(dies(110), regrouped(39500), *piece), "point 6: 1 dead", ask=True)

    def test_whom_he_held_behind_a_reading_of_his_that_is_not_there(self):
        """He held the tank after 80 s; dungeon-clear's log has no contact at all."""
        def case():
            return Case(victim=lambda s: TANK if s == 80 else PRIEST if s == 81 else 0)
        self.passes(self.r1(case()))
        for cut in (None, " node=", " victim="):
            with self.subTest(cut):
                self.asks(self.r1(lost(case(), None, (80,), cut)))
        twice = Case(victim=lambda s: PRIEST if s in (80, 81) else 0)
        twice.lines.append(boss(80000))
        self.asks(self.r1(twice), "twice")
        self.fails(self.r1(lost(Case(victim=lambda s: PRIEST if s == 81 else 0), None, (79,), " node=")),
                   "contact with him after 81.0 s", ask=True)

    def test_who_dies_behind_a_reading_of_his_that_is_not_there(self):
        """He may have been pulled in it, when nobody was dead yet; in R4 not before the wait's end at second 99."""
        def dead_from(second):
            return lambda p, s: dict(alive=0, hp=0.0) if p == MAGE and s >= second else {}

        def pulled():
            return Case(victim=lambda s: TANK if s == 80 else 0, more=dead_from(79))
        self.fails(self.r1(pulled()), "contact with him after 80.0 s: 1 dead")
        self.asks(self.r1(lost(pulled(), None, (78, 79))), "nobody can say")
        waits = lost(RegroupTest().case(dead_from(99), pull=101), None, (99, 100))
        self.fails(self.r4(waits, regrouped(39500)), "point 6: 1 dead")

    def test_whom_he_held_before_the_first_contact_line(self):
        """That line says whose the contact was only within a second of his reading."""
        for second, line, wanted in ((62, 80, "fail"), (78, 80, "fail"), (79, 80, "pass"), (81, 80, "pass")):
            with self.subTest(second=second, line=line):
                got = self.r1(Case(victim=lambda s: PRIEST if s == second else 0), contact(line * 1000))
                self.assertEqual((got.verdict, got.ask), (wanted, False), got.detail)
                if wanted == "fail":
                    self.assertIn(f"contact with him after {second}.0 s: not the tank's own pull", got.detail)
                cut = self.r1(Case(victim=lambda s: PRIEST if s == second else 0), contact(line * 1000)[:70])
                self.said(("fail" if wanted == "fail" else "no data", True), cut)
        his = Case(up=79, victim=lambda s: TANK if s == 79 else 0)  # the earlier of the two says when
        self.fails(self.r1(his, contact(80000)), "contact with him after 79.0 s, before all stood alive outside")

    def test_his_reading_that_is_there_twice(self):
        """PM: only if both name the same wrong member is it a fail."""
        for one, two in ((PRIEST, 0), (0, PRIEST), (PRIEST, TANK), (TANK, PRIEST), (PRIEST, MAGE), (TANK, TANK),
                         (PRIEST, PRIEST)):
            with self.subTest(one=one, two=two):
                case = Case(victim=lambda s: one if s == 80 else 0)
                case.lines.append(boss(80000, two))
                if (one, two) == (PRIEST, PRIEST):
                    self.fails(self.r1(case), "contact with him after 80.0 s: not the tank's own pull", ask=True)
                else:
                    self.asks(self.r1(case), "twice")

    def blow(self, case, *lines):
        at = next(i for i, line in enumerate(case.lines) if "state=struck" in line)
        case.lines[at:at + 1] = lines
        return case

    def test_without_a_record_the_blow_s_line_has_to_be_there_once(self):
        """Else nobody knows which of the readings are the dead one's. All of them show a good run."""
        whole = struck()
        good = [regrouped(39500), contact(200000)]
        for name, lines in (("gone", ()), ("cut before its state", (whole[:whole.index(" state=")],)),
                            ("cut in its number", (whole[:whole.index("player=") + 8],)), ("twice", (whole, whole)),
                            ("of two members", (struck(PRIEST), whole)),
                            ("of two, the other last", (whole, struck(PRIEST)))):
            with self.subTest(name):
                self.asks(self.cut_off("R4", self.blow(RegroupTest().case(), *lines), *good))
                raised = self.cut_off("R4", self.blow(Case("R4", seconds=100, end=None), *lines), contact(80000))
                self.assertEqual(raised.verdict, "no data", raised.detail)
                self.asks(self.cut_off("R1", self.blow(Case(victim=lambda s: TANK if s == 80 else 0), *lines)))
                self.passes(self.r4(self.blow(RegroupTest().case(), *lines), *good))
        self.said(("no data", False), self.cut_off("R4", RegroupTest().case(), *good))

    def test_two_lines_of_the_blow_say_nothing_of_the_self_res(self):
        for first, second in ((0, 21169), (21169, 0), (21169, 21169)):
            for hold in ((), (JudgeTest.HELD,)):
                with self.subTest(first=first, second=second, held=len(hold)):
                    case = self.blow(Case("H", dead=SHAMAN), struck(SHAMAN, first), struck(SHAMAN, second))
                    self.asks(judge("H", case.lines, hold, record()), "2 lines of the blow")

    def test_the_raised_tank_s_own_lines_decide_point_3(self):
        """Second 42 is the last in which the tank may stand up."""
        dead, good = dict(at=BODY, alive=0, hp=0.0, mana=0.0), (regrouped(39500), contact(200000))

        def up(at, **healed):
            return RegroupTest().case(lambda p, s: {} if p != TANK or s in (at, *range(40)) else
                                      dead if s < at else healed)
        for name, case, gone in (("the last of them", lambda: up(42), (42,)),
                                 ("all three", lambda: up(40), (40, 41, 42)),
                                 ("the one before a heal", lambda: up(40, hp=90.0), (40,))):
            with self.subTest(name):
                self.passes(self.r4(case(), *good))
                self.asks(self.r4(lost(case(), TANK, gone), *good), "raised tank")
                self.asks(self.r4(lost(case(), TANK, gone, " hp="), *good))
                self.asks(self.cut_off("R4", lost(case(), TANK, gone), *good))
        whole = RegroupTest().case(skip=(40, 41, 42))
        self.asks(self.r4(whole, *good), "raised tank")
        self.fails(self.r4(lost(up(43), MAGE, (42,)), *good), "point 3")
        for second in (20, 39, 43, 60):  # before the regroup, or once it is too late
            self.fails(self.r4(lost(up(44), TANK, (second,)), *good), "point 3")
        self.passes(self.r4(lost(up(40), TANK, (41,)), *good))

    def test_the_four_minutes_are_over_at_the_last_second_or_where_the_module_says_so(self):
        """It writes `done none` once the time is over, and no reading any more."""
        for seconds, wanted in ((237, "no data"), (239, "no data"), (240, "fail")):
            with self.subTest(seconds):
                self.assertEqual(self.cut_off("R1", Case(up=None, seconds=seconds, end=None)).verdict, wanted)
                ours = self.r1(Case(up=None, seconds=seconds, end=("done", "party_gone")))
                self.assertEqual(ours.verdict, wanted, ours.detail)
        case = Case(up=None, seconds=239, end=None)
        case.lines.append(step("done", 240000))
        self.fails(self.r1(case), "the watch ended after 239.0 s")
        for limit, up, lines in ((399, 40, [regrouped(39500)]), (610, None, [])):  # R4 with a regroup, and with nothing
            for seconds, wanted in ((limit - 3, "no data"), (limit - 1, "no data"), (limit, "fail")):
                with self.subTest(limit=limit, seconds=seconds):
                    end = dict(seconds=seconds, end=("done", "party_gone"))
                    case = RegroupTest().case(pull=999, **end) if up else Case("R4", up=None, **end)
                    got = self.r4(case, *lines, regroups=self.ONCE if up else [])
                    self.assertEqual(got.verdict, wanted, got.detail)

    def test_a_reading_that_lacks_a_line_may_be_the_one_in_which_all_stood_outside(self):
        """The module leaves a member out whom it can't find, as in a teleport."""
        self.passes(self.r1(Case(up=238)))
        self.asks(self.r1(lost(Case(up=238), PRIEST, (238, 239, 240))), "lacks a line")
        self.asks(self.cut_off("R1", lost(Case(up=238), PRIEST, (238, 239, 240))))
        self.passes(self.r1(Case(), contact(62000)))
        for who in (TANK, PRIEST):
            self.asks(self.r1(lost(Case(), who, (60, 61, 62)), contact(62000)))
            self.asks(self.r1(lost(Case(), who, (60, 61, 62), " hp="), contact(62000)))
        self.asks(self.r1(Case(skip=(60, 61, 62)), contact(62000)))
        ended = Case(up=None, seconds=237, end=None)
        ended.lines.append(step("done", 240000))
        self.asks(self.r1(ended), "lacks a line")
        # One who is seen inside, or dead, in that very reading: nobody's missing line changes that.
        self.fails(self.r1(lost(Case(up=None), PRIEST, (100,))), "not alive outside within 240 s")
        self.fails(self.r1(lost(Case(up=None, seconds=100, end=("done", "party_gone")), TANK, (99, 100)),
                           result=GAVE_UP[1][0], failReason=GAVE_UP[1][1]), "gave up")
        inside = Case(more=lambda p, s: dict(at=BODY) if p == MAGE and s < 100 else {})  # a line that is missing later
        self.fails(self.r1(lost(inside, PRIEST, (150,)), contact(80000)), "before all stood alive outside")
        for name in ("R1", "R4"):  # dungeon-clear gave up; he walks on, and the module sees a little later who has gone
            left = Case(name, up=None, seconds=100, end=None)
            left.lines += [boss(101000, case=name), boss(102000, case=name),
                           step("done", 103000, "party_gone", case=name)]
            self.fails(judge(name, left.lines, (), record(result=GAVE_UP[1][0], failReason=GAVE_UP[1][1])), "gave up")

    def test_the_module_s_own_pace_leaves_no_reading_out(self):
        """The next one comes 1000 ms later, or at the world's next look after that."""
        for gap in (1000, 1050, 1250):
            def paced(case):
                case.lines = [re.sub(r" ms=(\d+) (?=player=|alive=)", lambda m: f" ms={int(m[1]) * gap // 1000} ", line)
                              for line in case.lines] + [step("done", 240000)]
                return case
            with self.subTest(gap):
                self.fails(self.r1(paced(Case(up=None, seconds=240000 // gap, end=None))), "not alive outside")
                pulls = Case(seconds=240000 // gap, end=None, victim=lambda s: TANK if s == 80 else 0)
                self.passes(self.r1(paced(pulls)))

    def test_in_r4_a_raise_may_hide_behind_the_tank_s_missing_lines(self):
        good = Case("R4", up=608, seconds=610)
        self.said(("no data", False), judge("R4", good.lines, (), record()), "from outside")
        self.asks(judge("R4", lost(good, TANK, (608, 609, 610)).lines, (), record()))
        early = Case("R4", seconds=100)
        self.asks(judge("R4", lost(early, TANK, (60, 61, 62)).lines, [contact(62000)], record()))
        self.fails(judge("R4", lost(Case("R4", up=None, seconds=610), MAGE, (100,)).lines, (), record()), "no regroup")

    def test_who_lies_dead_at_the_pull_is_whom_the_newest_reading_shows(self):
        def dies(p, s):
            return dict(alive=0, hp=0.0) if p == MAGE and 70 <= s < 90 else {}
        pull = contact(80000)
        self.fails(self.r1(lost(Case(more=dies), MAGE, (79,)), pull), "1 dead")
        self.asks(self.r1(lost(Case(more=dies), MAGE, (80,)), pull), "alive")
        self.asks(self.r1(Case(more=dies, skip=(80,)), pull), "alive")
        self.passes(self.r1(lost(Case(), MAGE, (80,)), pull))
        self.passes(self.r1(Case(skip=(80,)), pull))
        self.fails(self.r1(Case(more=dies, skip=(81,)), pull), "1 dead")
        self.fails(self.r1(Case(), contact(-1000)), "1 dead")  # logged a second before the first reading
        never = lost(Case(), TANK, range(3))  # nobody has seen it when the pull comes
        self.asks(self.r1(never, contact(2000)), f"whether player {TANK} was alive")

    def test_one_reading_inside_as_the_last_line_may_be_the_teleport_s(self):
        def inside(seconds, end=None, last=100):
            return Case("R4", up=100, seconds=seconds, end=end,
                        more=lambda p, s: dict(at=BODY) if p == TANK and 100 <= s <= last else {})
        self.asks(self.cut_off("R4", inside(100)), "last reading")
        self.asks(judge("R4", inside(100, ("done", "party_gone")).lines, (), record()), "last reading")
        self.asks(self.cut_off("R4", lost(inside(103), TANK, (101, 102, 103))), "last reading")
        self.said(("no data", False), self.cut_off("R4", inside(101)))
        self.fails(self.cut_off("R4", inside(101, last=101)), "a raise from inside his disc after 100.0 s")
        torn = self.cut_off("R4", inside(110, last=110), contact(90000)[:70], contact(105000, "Magea"))
        self.fails(torn, "a raise from inside his disc after 100.0 s", ask=True)
        self.assertNotIn("own pull", torn.detail)

    def test_undated_a_contact_counts_for_four_minutes_after_the_order(self):
        """The order came two seconds before the watch. Nobody is raised here: since 2026-12-31 anybody may begin it once all
        have stood outside for 30 s."""
        undated = CutShortTest().undated
        self.fails(self.r1(undated(up=None), contact(238000, "Priesta")), "240.0 s after the blow was ordered", ask=True)
        self.asks(self.r1(undated(up=None), contact(239000, "Priesta")), "watch")
        r4 = undated(name="R4", seconds=310, up=None)
        self.fails(self.r4(r4, contact(300000, "Priesta")), "302.0 s after the blow was ordered", ask=True)

    def test_undated_a_contact_is_broken_only_while_no_other_than_the_tank_may_begin(self):
        """All stood outside after 60 s of the watch, so at the latest 60 s after the order plus what lies between."""
        undated = CutShortTest().undated
        self.fails(self.r1(undated(), contact(87000, "Priesta")), "89.0 s after the blow was ordered", ask=True)
        self.asks(self.r1(undated(), contact(88000, "Priesta")), "watch")
        self.asks(self.r1(lost(undated(more=lambda p, s: dict(at=BODY) if p == PRIEST and s < 60 else {}, up=30),
                               PRIEST, (30,)), contact(60000, "Magea")), "watch")
        ends = undated(up=None, seconds=50, end=None)  # nobody knows what came after the last reading, second 51
        ends.lines.append(step("done", 200000, "party_gone"))
        self.fails(self.r1(ends, contact(77000, "Priesta")), "79.0 s after the blow was ordered", ask=True)
        self.asks(self.r1(ends, contact(79000, "Priesta")), "watch")

    def test_a_record_nobody_can_use_goes_to_a_person(self):
        """The log would name the party and shows a contact broken: nobody may pass that over."""
        comp = record()["comp"]
        for name, changed in (("no party", dict(comp=None)), ("nobody in it", dict(comp=[])),
                              ("four", dict(comp=comp[:4])), ("a number twice", dict(comp=[*comp[:4], comp[3]])),
                              ("no instance", dict(instanceId=None))):
            with self.subTest(name):
                self.asks(self.r1(Case(), contact(62000, "Priesta"), **changed), "the record")

    def test_four_players_are_no_party(self):
        """Break K20: without a record nobody names the fifth."""
        self.fails(self.cut_off("R1", Case(up=None)), "not alive outside within 240 s")
        self.asks(self.cut_off("R1", lost(Case(up=None), KNIGHT, range(241))), "4 players")

    def test_a_member_s_reading_that_is_there_twice_does_not_count(self):
        """One or two odd lines beside the right one, before it or behind it."""
        good, regroup = dict(at=ENTRANCE), (regrouped(39500), contact(200000))
        body, r4 = dict(at=BODY, alive=0, hp=0.0, mana=0.0), RegroupTest().case
        used = JudgeTest.HELD, dc(90000, JudgeTest.HELD[20:]).replace("held reason=disc", "used")

        def outside():
            return Case("H", dead=SHAMAN, up=91, more=lambda p, s: dict(at=WAIT) if p == SHAMAN else {})
        for name, case, player, s, odd, get in (
                ("point 2", r4, MAGE, 49, dict(at=WAIT), lambda c: self.r4(c, *regroup)),
                ("point 3", r4, TANK, 40, good | dict(hp=90.0, mana=50.0), lambda c: self.r4(c, *regroup)),
                ("point 4", r4, MAGE, 70, good | dict(fighting=1), lambda c: self.r4(c, *regroup)),
                ("where it was used", outside, SHAMAN, 90, body, lambda c: judge("H", c.lines, used, record())),
                ("dead at the pull", Case, MAGE, 80, dict(alive=0, hp=0.0), lambda c: self.r1(c, contact(80000)))):
            for behind, times in ((0, 1), (1, 1), (0, 2), (1, 2)):
                with self.subTest(name, behind=behind, times=times):
                    self.passes(get(case()))
                    made = case()
                    at = next(i for i, line in enumerate(made.lines) if f" ms={s * 1000} player={player} " in line)
                    of = re.search(r"case=(\w+)", made.lines[at])[1]
                    made.lines[at + behind:at + behind] = [member(player, s * 1000, case=of, **odd)] * times
                    self.asks(get(made), f"player {player}: ")

    def test_two_regroup_lines(self):
        """PM: the record and the log have to agree."""
        same, later = (regrouped(39500), regrouped(39500)), (regrouped(39500), regrouped(45000))
        pull, case = contact(200000), RegroupTest().case
        for name, lines in (("one second", same), ("one after the other", later)):
            with self.subTest(name):
                self.asks(self.r4(case(), *lines, pull), "2 regroup lines")
                self.fails(self.r4(case(), *lines, pull, regroups=self.ONCE * 2), "point 1: 2 regroups in the record")
        self.fails(self.cut_off("R4", case(), *later, pull), "point 1: 2 regroup lines")
        self.asks(self.cut_off("R4", case(), *same, pull), "2 regroup lines")


class TogetherTest(unittest.TestCase):
    """The gate's I-1 since 2026-12-31 (PM, before any case had run). In 21 tries of that night the tank made the first
    contact 6 times: Rom'ogg walks his round and goes for whoever is next. All five were alive each time, and nobody on
    the floor stood more than 29.1 yd from the tank."""

    def said(self, wanted, case, *dc_lines, words=(), name="R1", rec=None):
        got = judge(name, case.lines, dc_lines, rec or record())
        self.assertEqual((got.verdict, got.ask), wanted, got.detail)
        for word in words:
            self.assertIn(word, got.detail)
        return got

    def passes(self, case, *dc_lines, **more):
        return self.said(("pass", False), case, *dc_lines, **more)

    def fails(self, case, *dc_lines, **more):
        return self.said(("fail", False), case, *dc_lines, **more)

    def asks(self, case, *dc_lines, **more):
        return self.said(("no data", True), case, *dc_lines, **more)

    def test_for_thirty_seconds_only_the_tanks_own_pull_passes(self):
        """All stand outside after 60 s."""
        for line in (contact(89000, "Magea"), joined(89000)):
            self.fails(Case(), line, words=("contact with him after 89.0 s", "not the tank's own pull"))
        for line in (contact(90000, "Magea"), joined(90000), contact(90000), contact(89000)):
            self.passes(Case(), line)
        self.fails(Case(victim=lambda s: PRIEST if s == 89 else 0))
        self.passes(Case(victim=lambda s: PRIEST if s == 90 else 0), came(90000))

    def test_after_them_all_five_are_alive_and_together(self):
        for who in ("Tanka", "Magea"):
            with self.subTest(who):
                self.passes(Case(more=away(MAGE, 36.0)), contact(90000, who))
                self.fails(Case(more=away(MAGE, 36.01)), contact(90000, who),
                           words=("contact with him after 90.0 s: one 36.0 yd from the tank",))
                self.fails(Case(more=lambda p, s: dict(alive=0, hp=0.0) if p == MAGE and s > 70 else {}),
                           contact(90000, who), words=("contact with him after 90.0 s: ", "1 dead"))
        self.passes(Case(more=away(MAGE, 36.01)), contact(89000))
        self.passes(Case(more=away(MAGE, 40.0, since=91)), contact(90000, "Magea"))
        self.fails(Case(more=away(TANK, 40.0, since=61)), contact(90000, "Magea"), words=("40.0 yd from the tank",))

    def test_one_who_sank_under_the_floor_is_not_beside_the_tank(self):
        """Round 4, seed 36: the healer 28 yd under the floor, 23 yd from the tank by the map alone."""
        self.fails(Case(more=away(PRIEST, 23.0, down=28.0)), contact(90000, "Magea"), words=("36.2 yd from the tank",))

    def test_a_party_that_rested_or_looted_goes_to_a_person(self):
        """0048 is there so that nobody settles down in his way, and all five close together would hide just that."""
        for how, wanted in (("walk", self.passes), ("fight", self.passes), ("rest", self.asks), ("loot", self.asks)):
            with self.subTest(how):
                wanted(Case(), contact(95000, "Magea"), came(95000, how))
                wanted(Case(), contact(95000), came(96000, how))
        got = self.asks(Case(), contact(95000, "Magea"), came(95000, "rest"))
        for word in ("contact with him after 95.0 s", "from=rest", f"player {MAGE}"):
            self.assertIn(word, got.detail)
        self.passes(Case(), contact(80000), came(80000, "rest"))  # the tank's own pull of the first 30 s
        self.fails(Case(more=away(MAGE, 40.0)), contact(95000, "Magea"), came(95000, "rest"))
        self.fails(Case(), contact(80000, "Magea"), came(80000, "rest"))

    def test_without_its_line_nobody_knows_what_the_party_did(self):
        for name, line in (("another fight's", came(105000)), ("one before", came(85000)), ("cut", came(95000)[:44]),
                           ("cut behind its word", came(95000)[:60]), ("unknown", came(95000, "sleep"))):
            with self.subTest(name):
                self.asks(Case(), contact(95000, "Magea"), line, words=("round-join",))
        self.asks(Case(), contact(95000, "Magea"), came(95000), came(95000, "rest"), words=("from=rest",))

    def test_where_a_line_is_missing_nobody_knows_how_far_they_stood(self):
        far = away(MAGE, 40.0)
        self.asks(lost(Case(), MAGE, (95,)), contact(95000, "Magea"), words=("from the tank",))
        self.asks(lost(Case(), TANK, (95,)), contact(95000, "Magea"), words=("from the tank",))
        self.asks(lost(Case(more=far), MAGE, (95,)), contact(95000, "Magea"))
        self.fails(lost(Case(more=far), PRIEST, (95,)), contact(95000, "Magea"), words=("40.0 yd from the tank",))

    def test_a_missing_line_may_hide_when_the_thirty_seconds_began(self):
        """The priest is seen outside after 60 s, and nobody saw them after 41 s: then all five stood outside perhaps."""
        def case(far=0.0):
            def more(p, s):
                return dict(at=BODY) if p == PRIEST and s < 60 else dict(at=off(far)) if p == MAGE and s >= 60 else {}
            return lost(Case(up=40, more=more), PRIEST, (41,))
        self.fails(case(), contact(70000, "Magea"), words=("not the tank's own pull",))
        self.asks(case(), contact(75000, "Magea"), words=("lacks a line",))
        self.passes(case(), contact(75000))
        self.fails(case(40.0), contact(75000, "Magea"), words=("40.0 yd from the tank",))
        self.asks(case(40.0), contact(75000))
        self.passes(case(), contact(90000, "Magea"))

    def test_the_thirty_seconds_begin_again_with_every_raise(self):
        """It may leave a walk behind as the first one did."""
        again = Case(more=lambda p, s: dict(alive=0, hp=0.0) if p == MAGE and 70 <= s < 80 else {})
        self.fails(again, contact(109000, "Priesta"), words=("not the tank's own pull",))
        self.passes(again, contact(110000, "Priesta"))
        self.passes(again, contact(109000))

    def test_r4_by_the_same_rule(self):
        once = dict(name="R4", rec=record(regroups=[dict(t=100, entry=39665, name="Rom'ogg Bonecrusher")]))
        case, line = RegroupTest().case, regrouped(39500)
        self.passes(case(), line, contact(200000, "Magea"), **once)
        self.passes(case(), line, joined(200000), **once)
        self.asks(case(), line, contact(200000), came(200000, "rest"), words=("from=rest",), **once)
        self.asks(case(), line, contact(200000, "Magea"), came(150000), words=("round-join",), **once)
        self.fails(case(away(MAGE, 40.0, at=ENTRANCE)), line, contact(200000), came(200000, "rest"),
                   words=("point 6: one 40.0 yd",), **once)
        for who in ("Tanka", "Magea"):
            self.fails(case(), line, contact(98000, who), came(98000), came(200000), words=("point 5",), **once)

    def test_the_reader_sees_every_contact(self):
        got = self.passes(Case(more=away(MAGE, 12.0)), rescue(3000), contact(80000), contact(82000, "Magea"),
                          contact(83000, "Priesta"), joined(84000), joined(85000, "Magea", of="Tanka"))
        for word in (f"contact after 80.0 s: player {TANK}, the tank and the raised one, 0.0 yd from the tank",
                     f"contact after 82.0 s: player {MAGE}, 12.0 yd from the tank",
                     f"contact after 83.0 s: player {PRIEST}, the raiser, 0.0 yd from the tank",
                     "contact after 84.0 s: a pet", f"contact after 85.0 s: player {MAGE}, 12.0 yd from the tank"):
            self.assertIn(word, got.detail)
        for name in NAMES.values():
            self.assertNotIn(name, got.detail)
        got = self.fails(Case(), rescue(3000), contact(62000, "Priesta"))
        self.assertIn(f"contact after 62.0 s: player {PRIEST}, the raiser, 0.0 yd from the tank", got.detail)
        self.assertIn("? yd from the tank", self.passes(lost(Case(), MAGE, (82,)), contact(80000),
                                                       contact(82000, "Magea")).detail)

    def test_a_pass_says_whether_it_was_a_raise_from_outside(self):
        """At least one of R1 to R3 has to end by one (PM): a regroup shows nothing of dungeon-clear 0047."""
        once = [dict(t=60, entry=39665, name="Rom'ogg Bonecrusher")]
        there = Case(more=lambda p, s: dict(at=ENTRANCE) if s >= 60 else {})
        for name, case, lines, regroups, raised in (("a raise", Case(), (), [], True),
                                                    ("a regroup", there, (regrouped(59500),), once, False),
                                                    ("one in the record alone", there, (), once, False),
                                                    ("one in the log alone", there, (regrouped(59500),), [], False)):
            with self.subTest(name):
                got = self.passes(case, *lines, rec=record(regroups=regroups))
                self.assertIs(getattr(got, "raised", None), raised, got.detail)
        self.assertIs(getattr(self.fails(Case(up=None)), "raised", None), False)


class HisRoundTest(unittest.TestCase):
    def test_the_longest_stop_is_the_installed_one(self):
        """`waypoint_data` path 54000080 of blackrock-caverns-creatures.sql, 5119e42f: 10 s at point 8, 25 s at 16."""
        text = (MODULE / "tests" / "TestPatrol.cpp").read_text(encoding="utf-8")
        stops = re.findall(r"\{ \{ [\d.f, ]+ \}, (\d+) \}", text[text.index("Round{"):text.index("constexpr double Speed")])
        self.assertEqual((len(stops), max(map(int, stops))), (16, getattr(patrolrez, "STOP_MS", None)))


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

    def test_what_the_lines_and_the_blow_rest_on(self):
        """Review r1: six places a wrong word could change without any test noticing."""
        for name, line in (
                ("Lines", "now.alive = player->IsAlive();"),
                ("Lines", "FormatBoss(instance, setup->name, watchedMs, boss->IsAlive(), SpotOf(boss),"),
                ("Lines", "victim ? victim->GetGUID().GetCounter() : 0,"),
                ("Lines", "victim && victim->IsPlayer()));"),
                ("Lines", "now.pathYd = PathYd(round, now.at);"),
                ("Gather", "creature->DespawnOrUnsummon(0ms, PacksAway);")):
            self.assertIn(line, self.body(name))
        for line in ("constexpr Seconds PacksAway = 24h;", "boss->GetSpeed(MOVE_WALK)",
                     "IsPack(round, creature->GetEntry(), { data->posX, data->posY, data->posZ })",
                     "now.killed = one && !one->IsAlive() && Yards(one, setup->spot) <= Dojo::Fell::PutDownYd;",
                     "now.runOn = run.enabled && !run.paused;"):
            self.assertEqual(self.source.count(line), 1, line)

    def test_only_bots_are_taken(self):
        self.assertIn("one = one && GET_PLAYERBOT_AI(player) && player->GetGroup()", self.body("FindParty"))
        self.assertIn("if (one && found.size() == PartySize)", self.body("FindParty"))


if __name__ == "__main__":
    unittest.main()
