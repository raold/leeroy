"""#628's proof of dc 0014 (icc-anchor-fall and icc-anchor-fall-dead): the stimulus's admission and plumbing, the run
loop that sends it once, and the verdict read from the run's own observations and DungeonClear.log. Synthetic only:
no world, database or process."""

import copy
import json
import re
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from leeroy_dojo.realm import offline, offline_anchor
from leeroy_dojo.realm.offline import reached
from leeroy_dojo.realm.offline_anchor import (ANCHOR_FALL, ANCHOR_FALL_DEAD, DEAD_WINDOW_S, DROP_MAX_REFUSALS,
                                              REFUSAL_BOUND_S, dc_lines, dead_window_closed, drop_command, drop_due,
                                              drop_refused, lower_spire_passed, verdict)
from test_realm import Synthetic

REPO = Path(__file__).resolve().parents[2]
NATIVE = (REPO / "modules/mod-dojo/src/Runtime/DojoOffline.cpp").read_text(encoding="utf-8")
NAMES = ["Dojomaster", "Dojotank", "Dojoguard", "Dojoheala", "Dojohealb", "Dojohealc", "Dojodpsa", "Dojodpsb",
         "Dojodpsc", "Dojodpsd", "Dojodpse"]
TANK, GUARD = 2, 3            # slot 1 (the leader, the run owner) and slot 2 (the other tank bot)
INSTANCE = 1


def body(slot, *, x=-150.0, z=35.2, alive=True, combat=False, bosses=None):
    return dict(slot=slot, guid=slot + 1, alive=alive, combat=combat, map=631, instance=INSTANCE, owned=True,
                pinned=True, x=x, y=2215.0, z=z, bosses=list(bosses or [0] * 12))


def observation(*, trial="alive", state="none", leader=None, bodies=None, stage="running", restarts=0, token="run",
                **drop):
    rows = bodies or [body(slot) for slot in range(1, 11)]
    if leader:
        rows = [dict(rows[0], **leader)] + rows[1:]
    anchor_drop = dict(trial=trial, state=state, guard=True, tanks=[], landed_z=[], killed=0, restarts_at_drop=0)
    anchor_drop.update(drop)
    return dict(kind="dojo-offline-observation", format=1, token=token, error="", samples=50, bodies=rows,
                anchor_drop=anchor_drop,
                native=dict(active=True, stage=stage, restarts=restarts, map=631, elapsed_ms=1000,
                            event=dict(id=token, instance_id=INSTANCE, state="running")))


class NativeStimulusTest(unittest.TestCase):
    """The native fixture is not built in CI: pin what the Python side relies on in its source."""

    def test_commands_are_console_only_and_named_for_the_driver(self):
        for name, handler in (("drop-tank", "DropTank"), ("drop-tank-dead", "DropTankDead")):
            self.assertIn(f'{{"{name}", {handler}, SEC_CONSOLE, Console::Yes}}', NATIVE)
        self.assertEqual(drop_command(ANCHOR_FALL, "dojo-1"), "dojo offline drop-tank dojo-1")
        self.assertEqual(drop_command(ANCHOR_FALL_DEAD, "dojo-1"), "dojo offline drop-tank-dead dojo-1")
        self.assertIn('return "dropped";', NATIVE)

    def test_the_spot_and_floor_match_the_driver(self):
        numbers = dict(re.findall(r"(Drop[XYZ]|Floor(?:Min|Max)[XZ]) = (-?[0-9.]+)f", NATIVE))
        self.assertEqual((float(numbers["DropX"]), float(numbers["DropY"]), float(numbers["DropZ"])),
                         offline_anchor.DROP_SPOT)
        self.assertEqual((float(numbers["FloorMinX"]), float(numbers["FloorMaxX"])), offline_anchor.FLOOR_X)
        self.assertEqual((float(numbers["FloorMinZ"]), float(numbers["FloorMaxZ"])), offline_anchor.FLOOR_Z)

    def test_each_trial_admits_only_its_own_stimulus_once(self):
        self.assertIn('bool const anchorTrial = scenario == "icc-anchor-fall" || scenario == "icc-anchor-fall-dead";',
                      NATIVE)
        self.assertIn("valithriaTrial || saurfangTrial || anchorTrial ? 631", NATIVE)
        self.assertIn('anchorDrop.state != "none"', NATIVE)
        self.assertIn('anchorDrop.trial != (dead ? "dead" : "alive")', NATIVE)
        body = NATIVE[NATIVE.index("std::string DropTank("):NATIVE.index("void TickAnchorDrop(")]
        for code in ("drop_not_admitted", "drop_not_running", "drop_leader_not_ready", "drop_past_the_lower_spire",
                     "drop_leader_not_on_floor", "drop_actor_not_ready", "drop_raid_in_combat"):
            self.assertIn(f'"{code}"', body)
        # Never during a fight, never a vehicle, only owned and pinned members.
        self.assertIn("p->IsInCombat()", body)
        self.assertIn("p->GetVehicle()", body)
        self.assertIn("OfflineRaidOwns", body)
        # dc's own anchor; dead, the run owner last.
        self.assertIn("DcLeaderSignal::FindLeaderTank(leader)", body)
        self.assertIn("DcLeaderSignal::FindRunOwner(leader)", body)
        self.assertLess(body.index("p != owner && PlayerbotAI::IsTank(p)"), body.index("tanks.push_back(owner);"))
        self.assertIn("GetMotionMaster()->Clear();", body)
        self.assertIn("NearTeleportTo(DropX, DropY, DropZ", body)

    def test_the_kill_waits_for_the_landing_and_declines_a_self_rez(self):
        tick = NATIVE[NATIVE.index("void TickAnchorDrop("):NATIVE.index("json AnchorDropSnapshot(")]
        self.assertLess(tick.index("IsBeingTeleported()"), tick.index("Unit::Kill(nullptr, p);"))
        self.assertIn("p->GetPositionZ() >= 0.f", tick)
        self.assertIn("PLAYER_SELF_RES_SPELL, 0", tick)
        self.assertIn('"anchor_drop_not_landed"', tick)
        self.assertIn("TickAnchorDrop();", NATIVE)
        self.assertIn('{"anchor_drop", AnchorDropSnapshot()}', NATIVE)
        self.assertIn("HasAnchorGuard<DcRunState>::value", NATIVE)
        self.assertIn("strandedRefusedAnchorRaw", NATIVE)


class CliTest(unittest.TestCase):
    def test_the_targets_are_offline_acceptance_choices(self):
        import argparse
        from leeroy_dojo.realm import cli
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        for target in (ANCHOR_FALL, ANCHOR_FALL_DEAD):
            args = parser.parse_args(["realm", "--layout", "x.json", "offline-acceptance", "--target", target])
            self.assertEqual(args.target, target)
            self.assertEqual(offline.TARGETS[target][:2], (target, 631))
        self.assertEqual(offline.TARGETS[ANCHOR_FALL][2], 1)           # Deathwhisper, as icc-deathwhisper


class AdmissionTest(unittest.TestCase):
    def test_due_once_on_the_hall_floor_out_of_combat(self):
        self.assertTrue(drop_due(observation(), target=ANCHOR_FALL))
        self.assertTrue(drop_due(observation(trial="dead"), target=ANCHOR_FALL_DEAD))
        for x, z in ((-117.9, 35.2), (-215.1, 35.2), (-150.0, 33.9), (-150.0, 37.1), (-100.0, 30.1), (-250.0, 42.6)):
            with self.subTest(x=x, z=z):
                self.assertFalse(drop_due(observation(leader=dict(x=x, z=z)), target=ANCHOR_FALL))
        for edge in ((-118.0, 34.0), (-215.0, 37.0)):
            self.assertTrue(drop_due(observation(leader=dict(x=edge[0], z=edge[1])), target=ANCHOR_FALL))

    def test_not_due_in_a_fight_with_a_member_missing_or_past_the_hall(self):
        cases = {
            "member in combat": dict(bodies=[body(s, combat=s == 6) for s in range(1, 11)]),
            "member dead": dict(bodies=[body(s, alive=s != 4) for s in range(1, 11)]),
            "member missing": dict(bodies=[body(s) for s in range(1, 10)]),
            "Marrowgar engaged": dict(bodies=[body(s, bosses=[1] + [0] * 11) for s in range(1, 11)]),
            "restarting": dict(stage="restarting"),
            "already dropped": dict(state="landed"),
            "another trial": dict(trial="dead"),
            "no trial": dict(trial="none"),
        }
        for name, changes in cases.items():
            with self.subTest(name):
                self.assertFalse(drop_due(observation(**changes), target=ANCHOR_FALL))
        other = observation()
        other["bodies"][3]["instance"] = 2
        self.assertFalse(drop_due(other, target=ANCHOR_FALL))
        older = observation()
        del older["anchor_drop"]
        self.assertFalse(drop_due(older, target=ANCHOR_FALL))

    def test_refusals_are_counted_by_code_and_bounded(self):
        refusals = {}
        self.assertEqual(drop_refused(refusals, "dojo offline: drop_raid_in_combat\n"), ("drop_raid_in_combat", True, False))
        self.assertEqual(drop_refused(refusals, ""), ("no_reply", True, False))
        for _ in range(DROP_MAX_REFUSALS - 3):
            self.assertFalse(drop_refused(refusals, "dojo offline: drop_raid_in_combat")[2])
        self.assertTrue(drop_refused(refusals, "dojo offline: drop_raid_in_combat")[2])

    def test_lower_spire_ends_when_marrowgar_moves(self):
        self.assertFalse(lower_spire_passed(observation()))
        self.assertTrue(lower_spire_passed(observation(bodies=[body(s, bosses=[1] + [0] * 11) for s in range(1, 11)])))


class ReachedTest(unittest.TestCase):
    def test_alive_is_deathwhisper_down_after_the_drop_landed_and_dead_is_the_loop_s(self):
        down = [body(s, bosses=[3, 3] + [0] * 10) for s in range(1, 11)]
        self.assertTrue(reached(observation(bodies=down, state="landed"), target=ANCHOR_FALL, token="run"))
        for state in ("none", "teleporting", "failed", "killed"):
            with self.subTest(state=state):
                self.assertFalse(reached(observation(bodies=down, state=state), target=ANCHOR_FALL, token="run"))
        self.assertFalse(reached(observation(bodies=down, state="landed"), target=ANCHOR_FALL, token="other"))
        self.assertFalse(reached(observation(bodies=down, trial="dead", state="killed"), target=ANCHOR_FALL_DEAD,
                                 token="run"))
        # icc-deathwhisper itself is unchanged.
        plain = observation(bodies=down)
        del plain["anchor_drop"]
        self.assertTrue(reached(plain, target="icc-deathwhisper", token="run"))

    def test_the_dead_window_closes_on_the_restart_the_kill_or_its_bound(self):
        killed = dict(trial="dead", state="killed", tanks=[GUARD, TANK], killed=2, restarts_at_drop=0)
        self.assertIsNone(dead_window_closed(observation(**killed), 1000.0, 1010.0))
        self.assertEqual(dead_window_closed(observation(restarts=1, **killed), 1000.0, 1010.0), "restarted")
        self.assertIsNone(dead_window_closed(observation(restarts=1, stage="restarting", **killed), 1000.0, 1010.0))
        down = [body(s, bosses=[3, 3] + [0] * 10) for s in range(1, 11)]
        self.assertEqual(dead_window_closed(observation(bodies=down, **killed), 1000.0, 1010.0), "deathwhisper_done")
        self.assertEqual(dead_window_closed(observation(**killed), 1000.0, 1000.0 + DEAD_WINDOW_S), "window_elapsed")
        self.assertIsNone(dead_window_closed(observation(trial="dead", state="teleporting"), 1000.0, 99999.0))
        self.assertIsNone(dead_window_closed(observation(**killed), None, 99999.0))


def stamp(at):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(at)))


BOOT = 1_800_000_000.0        # a fixed epoch; stamps are rendered in local time like the log's
DROP = BOOT + 600.0


def refusal(at, *, anchor=TANK, alive=1, recovered=1, target=7, instance=INSTANCE, map_id=631, anchor_z=-98.8):
    return (f"{stamp(at)} dc_stranded_anchor_refused map={map_id} instance={instance} anchor={anchor} alive={alive} "
            f"anchor_z={anchor_z} party_z=35.2 movers=9 others=9 recovered={recovered} target={target}\n")


def fan_out(at, member, *, to="tank"):
    return (f"{stamp(at)} [DC:Dojotank] stranded-recovery: no progress past the timeout with {member} out of range "
            f"(131yd from the tank / 40; -1yd from the camp / 0) -> teleported to the {to}"
            + (" (driver Dojodpsa)" if to == "tank's corpse" else "") + "\n")


def transition(at, instance=INSTANCE):
    return f"{stamp(at)} [DC:Dojotank] run-instance transition: last=0 now={instance} clearedAnchors=0 skipped=0 (mask=0x0)\n"


def rows(*, tank_z_after=35.2, member_z=35.2, until=DROP + 400, dead=False, marrowgar_at=None):
    """One observation every 4 s from 100 s before the drop: the tank under the floor from the drop until 70 s after it
    (when the refusal brings it back), then at tank_z_after; dead, the tanks stay down as corpses."""
    out = []
    tanks = [GUARD, TANK] if dead else [TANK]
    at = DROP - 100
    while at <= until:
        after = at >= DROP
        bodies = []
        for slot in range(1, 11):
            guid = slot + 1
            z = member_z if after else 35.2
            alive = True
            if guid in tanks and after:
                z = -98.8 if dead or at < DROP + 70 else tank_z_after
                alive = not dead
            states = [1 if marrowgar_at and at >= marrowgar_at else 0, 0] + [0] * 10
            bodies.append(dict(slot=slot, guid=guid, alive=alive, z=z, x=-150.0, y=2215.0, map=631, bosses=states))
        drop = dict(trial="dead" if dead else "alive", state=("killed" if dead else "landed") if after else "none",
                    guard=True, tanks=tanks if after else [], landed_z=[-98.8] * len(tanks) if after else [],
                    killed=len(tanks) if dead and after else 0, restarts_at_drop=0)
        out.append(dict(observed_at=at, bodies=bodies, anchor_drop=drop,
                        native=dict(stage="running", event=dict(id="run", instance_id=INSTANCE))))
        at += 4
    return out


GOOD_ALIVE = transition(BOOT + 30) + refusal(DROP + 70)
GOOD_DEAD = transition(BOOT + 30) + refusal(DROP + 65, anchor=TANK, alive=0, recovered=0, target=0)


class VerdictTest(unittest.TestCase):
    def judge(self, log, *, target=ANCHOR_FALL, **kw):
        return verdict(kw.pop("observations", None) or rows(dead=target == ANCHOR_FALL_DEAD), log, target=target,
                       since=stamp(BOOT), drop_at=kw.pop("drop_at", DROP))

    def test_alive_passes_with_one_refusal_that_brings_the_tank_back_and_no_fan_out(self):
        result = self.judge(GOOD_ALIVE)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["refusal_lag_s"], 70)
        self.assertEqual(result["refusals"][0]["target"], 7)
        self.assertEqual((result["fan_out_after"], result["anchor"], result["tanks"]), (0, TANK, [TANK]))
        self.assertEqual(result["tank_back_z"], 35.2)

    def test_alive_fails_each_bar(self):
        cases = {
            "two refusals": (GOOD_ALIVE + refusal(DROP + 140), {}, "one_refusal"),
            "a corpse hold": (transition(BOOT + 30) + refusal(DROP + 70, alive=0, recovered=0, target=0), {},
                              "refusal_brings_the_tank_back"),
            "another anchor": (transition(BOOT + 30) + refusal(DROP + 70, anchor=GUARD), {},
                               "refusal_brings_the_tank_back"),
            "onto the anchor itself": (transition(BOOT + 30) + refusal(DROP + 70, target=TANK), {},
                                       "refusal_brings_the_tank_back"),
            "late": (transition(BOOT + 30) + refusal(DROP + REFUSAL_BOUND_S + 1), {}, "refusal_in_time"),
            "none": (transition(BOOT + 30), {}, "one_refusal"),
            "fan-out after the drop": (GOOD_ALIVE + fan_out(DROP + 70, "Dojoheala"), {}, "no_fan_out"),
            "the tank stays down": (GOOD_ALIVE, dict(observations=rows(tank_z_after=-98.8)), "tank_back_on_floor"),
            "a member went down": (GOOD_ALIVE, dict(observations=rows(member_z=-98.8)), "members_on_floor"),
            "a member at the shallowest spot under the floor": (GOOD_ALIVE, dict(observations=rows(member_z=-59.0)),
                                                                "members_on_floor"),
            "the tank brought back is still under the floor": (GOOD_ALIVE, dict(observations=rows(tank_z_after=-59.0)),
                                                               "tank_back_on_floor"),
            "the only refusal saw its anchor above the floor": (transition(BOOT + 30) + refusal(DROP + 70, anchor_z=35.2),
                                                                {}, "one_refusal"),
        }
        for name, (log, kw, bar) in cases.items():
            with self.subTest(name):
                result = self.judge(log, **kw)
                self.assertFalse(result["ok"])
                self.assertIn(bar, result["problems"])

    def test_lines_from_another_instance_boot_or_map_and_fan_outs_before_the_drop_do_not_count(self):
        log = (refusal(BOOT - 60) + transition(BOOT + 30) + fan_out(DROP - 200, "Dojohealc")
               + refusal(DROP + 30, instance=2) + refusal(DROP + 30, map_id=533) + GOOD_ALIVE.split("\n", 1)[1]
               + transition(DROP + 300, instance=2) + fan_out(DROP + 310, "Dojodpsa"))
        result = self.judge(log)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual((result["fan_out_before"], result["fan_out_after"]), (1, 0))
        lines = dc_lines(log, INSTANCE, stamp(BOOT), DROP)
        self.assertEqual(len(lines["refusals"]), 1)

    def test_the_instance_is_the_one_at_the_drop_never_the_job_s_pre_entry_zero(self):
        """The job reports instance 0 until its raid has entered, and the trace starts at admission (Codex P1 on #630);
        a later restart's fresh instance is not the measured one either."""
        for target, log in ((ANCHOR_FALL, GOOD_ALIVE), (ANCHOR_FALL_DEAD, GOOD_DEAD)):
            observations = rows(dead=target == ANCHOR_FALL_DEAD)
            entering = copy.deepcopy(observations[:3])
            for row in entering:
                row["observed_at"] -= 60
                row["native"]["event"]["instance_id"] = 0
            restarted = copy.deepcopy(observations[-1])
            restarted["observed_at"] += 4
            restarted["native"]["event"]["instance_id"] = 2
            with self.subTest(target=target):
                result = self.judge(log, target=target, observations=entering + observations + [restarted])
                self.assertEqual(result["instance"], INSTANCE)
                self.assertTrue(result["ok"], result["problems"])
        self.assertIsNone(offline_anchor.instance_at_drop(entering, DROP))
        self.assertEqual(offline_anchor.instance_at_drop(entering + [restarted], DROP), 2)

    def test_trailing_members_on_the_ramp_and_in_the_corridor_are_on_the_floor(self):
        """When the leader reaches the hall, trailing members are often still in the entrance corridor (z 27.9) or on
        the ramp (up to 34.9): 10 of 16 clean icc-deathwhisper receipts. They are on the floor (z >= 20), and so is a
        tank brought back onto one of them."""
        for target, log in ((ANCHOR_FALL, GOOD_ALIVE), (ANCHOR_FALL_DEAD, GOOD_DEAD)):
            observations = rows(dead=target == ANCHOR_FALL_DEAD, tank_z_after=28.7)
            for row in observations:
                if DROP <= row["observed_at"] < DROP + 12:
                    for b, z in zip(row["bodies"][4:7], (27.9, 28.7, 29.9)):
                        b["z"] = z
            with self.subTest(target=target):
                result = self.judge(log, target=target, observations=observations)
                self.assertTrue(result["ok"], result["problems"])
                self.assertEqual(result["members_below_floor"], [])
        self.assertEqual(self.judge(GOOD_ALIVE, observations=rows(tank_z_after=28.7))["tank_back_z"], 28.7)

    def test_a_refusal_counts_only_with_its_anchor_under_the_floor(self):
        """Minor 2 of #630's review: the drop's refusal saw the anchor below 0; one above it (a shallow stop on a stair,
        a ledge) is not the drop's and does not count, inside the 240 s or not."""
        result = self.judge(GOOD_ALIVE + refusal(DROP + 30, anchor_z=5.0))
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual((len(result["refusals"]), result["refusals_not_under_floor"]), (1, 1))
        above = self.judge(transition(BOOT + 30) + refusal(DROP + 70, anchor_z=0.0))
        self.assertEqual((above["refusals"], above["refusals_not_under_floor"]), ([], 1))
        self.assertIn("one_refusal", above["problems"])
        dead = self.judge(transition(BOOT + 30) + refusal(DROP + 65, alive=0, recovered=0, target=0, anchor_z=12.0),
                          target=ANCHOR_FALL_DEAD)
        self.assertIn("refused", dead["problems"])

    def test_the_floor_window_ends_at_a_restart(self):
        """A restart starts a fresh instance: whatever happens there (a teleport, a release, a fall) is not the hall
        the bar is about. Dead, the window is closed by the restart the loop waits for."""
        for target, log in ((ANCHOR_FALL, GOOD_ALIVE), (ANCHOR_FALL_DEAD, GOOD_DEAD)):
            observations = rows(dead=target == ANCHOR_FALL_DEAD)
            for row in observations:
                row["native"]["restarts"] = 0
                row["anchor_drop"]["restarts_at_drop"] = 0
                if row["observed_at"] >= DROP + 300:
                    row["native"]["restarts"] = 1
                    row["native"]["stage"] = "restarting" if row["observed_at"] < DROP + 320 else "running"
                    for b in row["bodies"]:
                        b["z"] = -98.8
            with self.subTest(target=target):
                result = self.judge(log, target=target, observations=observations)
                self.assertTrue(result["ok"], result["problems"])
                self.assertLess(result["lower_spire_samples"], len([r for r in observations
                                                                    if r["observed_at"] >= DROP]))
        # Inside the measured hall the same spot fails the bar.
        observations = rows()
        for row in observations:
            if DROP + 100 <= row["observed_at"] < DROP + 120:
                row["bodies"][4]["z"] = -98.8
        self.assertIn("members_on_floor", self.judge(GOOD_ALIVE, observations=observations)["problems"])

    def test_the_lower_spire_window_ends_at_marrowgar(self):
        # A member below 30 after Marrowgar is engaged (his room, the stairs beyond) is outside the bar.
        observations = rows(marrowgar_at=DROP + 200)
        for row in observations:
            if row["observed_at"] >= DROP + 200:
                row["bodies"][5]["z"] = 10.0
        result = self.judge(GOOD_ALIVE, observations=observations)
        self.assertTrue(result["ok"], result["problems"])

    def test_dead_passes_with_corpse_holds_only_and_records_the_kills(self):
        result = self.judge(GOOD_DEAD, target=ANCHOR_FALL_DEAD)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual((result["tanks"], result["anchor"], result["killed"]), ([GUARD, TANK], TANK, 2))
        again = self.judge(GOOD_DEAD + refusal(DROP + 130, alive=0, recovered=0, target=0), target=ANCHOR_FALL_DEAD)
        self.assertTrue(again["ok"], again["problems"])

    def test_dead_fails_a_rescue_a_fan_out_or_no_hold(self):
        cases = {
            "recovered": (GOOD_DEAD + refusal(DROP + 130, alive=0, recovered=1, target=7), "refusals_hold_the_corpse"),
            "not the run owner": (transition(BOOT + 30) + refusal(DROP + 65, anchor=GUARD, alive=0, recovered=0,
                                                                  target=0), "refusals_hold_the_corpse"),
            "fan-out to the corpse": (GOOD_DEAD + fan_out(DROP + 66, "Dojoheala", to="tank's corpse"), "no_fan_out"),
            "no refusal": (transition(BOOT + 30), "refused"),
        }
        for name, (log, bar) in cases.items():
            with self.subTest(name):
                result = self.judge(log, target=ANCHOR_FALL_DEAD)
                self.assertFalse(result["ok"])
                self.assertIn(bar, result["problems"])

    def test_a_candidate_without_dc_0014_is_a_baseline_that_never_passes(self):
        observations = rows()
        for row in observations:
            row["anchor_drop"]["guard"] = False
        fanned = transition(BOOT + 30) + "".join(fan_out(DROP + 89, name) for name in NAMES[2:])
        result = self.judge(fanned, observations=observations)
        self.assertFalse(result["ok"])
        self.assertTrue(result["baseline"]["fan_out_reproduced"])
        self.assertEqual(result["fan_out_yards"], [131] * 9)
        self.assertIn("a baseline", result["problems"][0])
        partial = self.judge(transition(BOOT + 30) + fan_out(DROP + 89, "Dojoheala"), observations=observations)
        self.assertFalse(partial["baseline"]["fan_out_reproduced"])
        # Even a clean refusal on a candidate that cannot have made it does not pass.
        self.assertFalse(self.judge(GOOD_ALIVE, observations=observations)["ok"])

    def test_no_stimulus_no_verdict(self):
        result = self.judge(GOOD_ALIVE, drop_at=None)
        self.assertFalse(result["ok"])
        self.assertEqual(result["problems"], ["the stimulus was never applied"])


class FakeClock:
    """offline.py's clock: wall time an hour ago, 4 s a read, so a short test spans minutes of run time and every
    retained log (written now) is newer than the boot."""

    def __init__(self):
        self.now = time.time() - 3600

    def time(self):
        self.now += 4
        return self.now


class FakeWorld:
    """The RA client of a dojo world running icc-anchor-fall(-dead): scripted observations, the native admission's
    reply, and dungeon-clear's lines written to the instance's DungeonClear.log as they would be."""

    def __init__(self, layout, clock, target, *, guard=True, refuse=0):
        self.layout, self.clock, self.target, self.guard = layout, clock, target, guard
        self.dead = target == ANCHOR_FALL_DEAD
        self.token, self.step, self.dropped_at, self.stopped, self.refuse = None, 0, None, False, refuse
        self.sent = []
        (layout.logs).mkdir(parents=True, exist_ok=True)
        self.log = layout.logs / "DungeonClear.log"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def write(self, line):
        with self.log.open("a", encoding="utf-8") as f:
            f.write(f"{stamp(self.clock.now)} {line}\n")

    def command(self, text):
        self.sent.append(text)
        if text.startswith("dojo offline start "):
            self.token = text.split()[-1]
            self.write("[DC:Dojotank] run-instance transition: last=0 now=1 clearedAnchors=0 skipped=0 (mask=0x0)")
            return "dojo offline: started"
        if text.startswith("dojo offline drop-tank"):
            if self.refuse:
                self.refuse -= 1
                return "dojo offline: drop_raid_in_combat"
            self.dropped_at = self.step
            return "dojo offline: dropped"
        if text == "dojo offline stop":
            self.stopped = True
            return "dojo offline: stopping"
        if text == "dojo offline status":
            self.step += 1
            return "dojo-offline " + json.dumps(self.observe())
        return ""

    def observe(self):
        tanks = [GUARD, TANK] if self.dead else [TANK]
        since = None if self.dropped_at is None else self.step - self.dropped_at
        o = observation(trial="dead" if self.dead else "alive", token=self.token)
        o["native"]["elapsed_ms"] = self.step * 4000
        leader_x = -100.0 if self.step < 3 else -150.0          # on the entrance ramp first, then the hall
        o["bodies"][0].update(x=leader_x, z=30.1 if self.step < 3 else 35.2)
        if self.step == 1:                                        # admitted, not yet entered: the job says instance 0
            o["native"]["event"]["instance_id"] = 0
        if since is not None:
            o["anchor_drop"].update(state=("killed" if self.dead else "landed"), tanks=tanks, guard=self.guard,
                                    landed_z=[-98.8] * len(tanks), killed=len(tanks) if self.dead else 0)
            down = since < 16 or self.dead or not self.guard
            for b in o["bodies"]:
                if b["guid"] in tanks:
                    b.update(z=-98.8 if down else 35.2, alive=not self.dead)
            if since == 16:      # ~64 s after the drop: dc's stranded recovery
                if self.guard:
                    hold = "alive=0 anchor_z=-98.8 party_z=35.2 movers=8 others=8 recovered=0 target=0" if self.dead \
                        else "alive=1 anchor_z=-98.8 party_z=35.2 movers=9 others=9 recovered=1 target=7"
                    self.write(f"dc_stranded_anchor_refused map=631 instance=1 anchor={TANK} {hold}")
                else:
                    for name in NAMES[2:]:
                        self.write(f"[DC:Dojotank] stranded-recovery: no progress past the timeout with {name} out of "
                                   "range (131yd from the tank / 40; -1yd from the camp / 0) -> teleported to the tank")
            if not self.guard and since > 16:
                for b in o["bodies"]:
                    b["z"] = -98.8
            if self.dead and since >= 30:
                o["native"]["restarts"] = 1                       # the job's restart, back to running
            if not self.dead and since >= 30:
                for b in o["bodies"]:
                    b["bosses"] = [3, 3] + [0] * 10              # Marrowgar and Deathwhisper down
        if self.stopped:
            o["native"].update(active=False, cleanup=True, stage="done")
            o["native"]["event"].update(state="done", reason="dojo_stop")
        return o


class RunLoopTest(unittest.TestCase):
    def run_target(self, target, **world_kw):
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        lay = synthetic.load(modules=["mod-playerbots", "mod-dojo", "mod-leeroy", "mod-dungeon-clear"],
                             roots__dungeonclear=(synthetic.tmp / "dc").as_posix(), ports__leeroy=13444)
        (Path(lay.roots["build"])).mkdir(parents=True, exist_ok=True)
        (Path(lay.roots["build"]) / "dojo-configure.json").write_text(json.dumps({"offline_acceptance": True}),
                                                                       encoding="utf-8")
        (lay.configs / "modules").mkdir(parents=True)
        (lay.configs / "modules" / "mod_leeroy.conf").write_text(
            "Leeroy.Enable = 0\nLeeroy.Bridge.Host = 127.0.0.1\nLeeroy.Bridge.Port = 13444\n", encoding="utf-8")
        clock = FakeClock()
        fake = FakeWorld(lay, clock, target, **world_kw)
        feed = SimpleNamespace(ready=True, error="", features=[], rules=0, __enter__=lambda: None,
                               __exit__=lambda *a: None)
        fake_time = SimpleNamespace(time=clock.time, monotonic=time.monotonic, sleep=lambda _: None,
                                    strftime=time.strftime, localtime=time.localtime)
        with mock.patch.object(offline, "time", fake_time), \
                mock.patch.object(offline.world, "running", return_value=False), \
                mock.patch.object(offline.world, "preflight", return_value={"ok": True}), \
                mock.patch.object(offline.world, "start"), mock.patch.object(offline.world, "ra", return_value=fake), \
                mock.patch.object(offline.mysql, "verify_identity"), mock.patch.object(offline.mysql, "Client"), \
                mock.patch.object(offline.raids, "provenance", return_value={"revisions": {}}), \
                mock.patch.object(offline, "_fixture_accounts"), mock.patch.object(offline, "_set"), \
                mock.patch.object(offline, "prepare_fixture", return_value=({"guild": 1, "owner": 1}, "sha")), \
                mock.patch.object(offline.provision, "ensure_accounts"), \
                mock.patch.object(offline, "MechanicConnection", return_value=feed):
            report = offline.run(lay, target=target, log=lambda *_: None)
        return report, fake

    def test_alive_sends_the_stimulus_once_on_the_floor_and_passes_on_the_refusal(self):
        report, fake = self.run_target(ANCHOR_FALL)
        drops = [c for c in fake.sent if "drop-tank" in c]
        self.assertEqual(drops, [f"dojo offline drop-tank {report['token']}"])
        self.assertEqual(fake.dropped_at, 3)                     # the first observation with the leader on the floor
        self.assertTrue(report["ok"], json.dumps(report.get("anchor_fall"), indent=1))
        fall = report["anchor_fall"]
        self.assertEqual((fall["fan_out_after"], len(fall["refusals"]), fall["anchor"]), (0, 1, TANK))
        self.assertEqual(fall["measured_s"], report["milestone"]["native"]["elapsed_ms"] // 1000)
        self.assertTrue((Path(report["out"]) / "DungeonClear.log").is_file())
        self.assertEqual(offline_anchor.summary(report), "anchor fall: passed")

    def test_dead_kills_the_tanks_and_records_the_restart_that_followed(self):
        report, fake = self.run_target(ANCHOR_FALL_DEAD)
        self.assertEqual([c for c in fake.sent if "drop-tank" in c], [f"dojo offline drop-tank-dead {report['token']}"])
        self.assertTrue(report["ok"], json.dumps(report.get("anchor_fall"), indent=1))
        self.assertEqual(report["anchor_window"], "restarted")
        self.assertEqual(report["anchor_fall"]["after"], "restarted")
        self.assertEqual(report["anchor_fall"]["refusals"][0]["recovered"], 0)

    def test_a_candidate_without_dc_0014_records_the_fan_out_and_fails(self):
        report, _ = self.run_target(ANCHOR_FALL, guard=False)
        self.assertFalse(report["ok"])
        self.assertTrue(report["anchor_fall"]["baseline"]["fan_out_reproduced"])
        self.assertIn("baseline", offline_anchor.summary(report))

    def test_a_stimulus_refused_every_time_fails_as_plumbing(self):
        report, fake = self.run_target(ANCHOR_FALL, refuse=10_000)
        self.assertFalse(report["ok"])
        self.assertEqual(report["gate_failure"], "anchor_drop_refused")
        self.assertEqual(sum(report["anchor_drop_refusals"].values()), DROP_MAX_REFUSALS)
        self.assertIn("dojo offline stop", fake.sent)
        # Judged even so: the receipt says why there is no verdict.
        self.assertEqual(report["anchor_fall"]["problems"], ["the stimulus was never applied"])


if __name__ == "__main__":
    unittest.main()
