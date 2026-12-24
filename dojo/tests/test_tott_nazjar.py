"""The capture's Naz'jar case (realm tott-diag nazjar, `dojo tottdiag start nazjar`): a diagnostic run, no gate, that
records Lady Naz'jar's fight at level 80 (her shields and adds, Shock Blast, the party's health, mana and deaths, and
each bot's targeting beside the engine's trace) and reads it by the readings registered before the run
(.superpowers nazjar-capture-design.md, corrected before any data on 2026-12-23)."""

import json
import re
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from leeroy_dojo.realm import stim, tott_diag
from leeroy_dojo.realm.layout import LayoutError
from test_tott_diag import CASE, NATIVE, ROLES, ROSTER, RunHarness, act, ends_for, window
from test_tott_diag import HEALER, MAGE, ROGUE, TANK

NAZJAR = 17379391646331830000  # her raw guid: a creature's never collides with a player's
GUARD, WITCH, WITCH2 = 17379391646331830001, 17379391646331830002, 17379391646331830003
GUARD2 = 17379391646331830004  # a second wave's Honor Guard
ENTRY = {GUARD: 40633, WITCH: 44404, WITCH2: 44404, GUARD2: 40633}
ADDS = (GUARD, WITCH, WITCH2)
ATTACK, DROP = "tott attack forced target", "drop target"
NZ_CASE = "dojo_tott_diag_case case=nazjar held=0"
HELD_CASE = "dojo_tott_diag_case case=nazjar held=1"


def ev(ms, event, **fields):
    return f"dojo_tott_nz_event ms={ms} event={event}" + "".join(f" {k}={v}" for k, v in fields.items())


def tick(ms, hp=80.0, shield=0, adds=(), targets=None, forced=None, power=None, dead=(), casting=0):
    """One sampler tick: her line, each member's, one per living add, then each bot's. `targets` and `forced` map a
    bot to its current target and R8's forced target (by default none); `power` maps a bot to its power %; `casting`
    is her cast bar."""
    targets, forced, power = targets or {}, forced or {}, power or {}
    out = [f"dojo_tott_nz_boss ms={ms} hp={hp:.2f} shield={shield} casting={casting}"]
    for bot in (TANK, HEALER, MAGE, ROGUE):
        alive = int(bot not in dead)
        out.append(f"dojo_tott_nz_party ms={ms} bot={bot} role={ROLES[bot]} hp={100.0 * alive:.2f} "
                   f"power={power.get(bot, 80.0):.2f} alive={alive}")
    for add in adds:
        on = sum(1 for bot in (TANK, MAGE, ROGUE) if bot not in dead and targets.get(bot) == add)
        out.append(f"dojo_tott_nz_add ms={ms} add={add} entry={ENTRY[add]} hp=90.00 victim={TANK} on={on}")
    for bot in (TANK, HEALER, MAGE, ROGUE):
        alive = int(bot not in dead)
        target = targets.get(bot, 0) if alive else 0
        out.append(f"dojo_tott_r8 ms={ms} bot={bot} role={ROLES[bot]} alive={alive} engine={'c' if alive else 'd'} "
                   f"ctarget={target} victim={target} forced={forced.get(bot, 0) if alive else 0} engaged=1 "
                   "hostile=0 range=0 los=0 sel=0")
    return out


ON_ADDS = {TANK: GUARD, MAGE: WITCH, ROGUE: WITCH}
OFF_ADDS = {TANK: NAZJAR, MAGE: NAZJAR, ROGUE: 0}


def shield(n, up, held, mode="expire", alive=(WITCH,), on=10, of=10, forced=True, between=(), dead=(), power=None):
    """Shield `n`: her raise (wave n) 1.5 s before its up line at `up`, `of` samples while it holds (the first `on`
    with every living non-healer on an add, the rest off them; the dps forced onto the Witch unless `forced` is false),
    `between` after the first sample, the adds not in `alive` dying just before the drop, then its down line, held
    `held` ms, removed by `mode`."""
    lines = [ev(up - 1500, "shield_raise", wave=n), ev(up, "shield_up", shield=n)]
    step = held // (of + 1)
    for i in range(of):
        lines += tick(up + step * (i + 1), shield=1, adds=ADDS, targets=ON_ADDS if i < on else OFF_ADDS,
                      forced={MAGE: WITCH, ROGUE: WITCH} if forced else {}, dead=dead, power=power)
        if i == 0:
            lines += list(between)
    for add in ADDS:
        if add not in alive:
            lines.append(ev(up + held - 100, "add_died", add=add, entry=ENTRY[add], wave=n,
                            since_shield_ms=held - 100))
    lines.append(ev(up + held, "shield_down", shield=n, adds_alive=len(alive), wave_alive=len(alive), held_ms=held,
                    mode=mode))
    return lines


def fight(*parts, early=0, yd="26.40", end="wipe", end_ms=None, case=NZ_CASE, settle=True):
    """A Naz'jar case's slice of Playerbots.log: its roster, the pull line, a first sample, the parts, then the end
    line at `end_ms`, or (the fight going on past its last part) one more sample 2 s on and the end 200 ms after it."""
    lines = ROSTER + [ev(0, "pull", early=early, yd=yd)] + tick(200, hp=100.0)
    for part in parts:
        lines += part
    last = max(int(m.group(1)) for line in lines if (m := re.search(r" ms=(\d+)", line)))
    if end_ms is None and settle:
        last += 2000
        lines += tick(last)
    return lines + [ev(end_ms if end_ms is not None else last + 200, "end", ending=end)]


def evaded(n, up, held, gap=40):
    """Shield `n` up and sampled, then her evade in the fight's last tick, as the native writes it: each living add
    despawned and the drop by default (its hook a tick before, `gap` ms), no sample of hers after them."""
    lines = shield(n, up, held, mode="default", alive=ADDS)[:-1]  # every add alive: no add_died lines
    lines += [ev(up + held + gap, "add_despawned", add=add, entry=ENTRY[add], wave=n) for add in ADDS]
    return lines + [ev(up + held, "shield_down", shield=n, adds_alive=0, wave_alive=0, held_ms=held, mode="default")]


def wave2(deaths, down_ms=None, mode="default", alive=2):
    """After shield 1 ran its timer with GUARD and WITCH alive (WITCH2 died in it): her second raise at 100 s, its
    up at 101.5 s, a sample, then `deaths` as (ms, add, wave) and the drop at `down_ms`, written after the deaths
    (its hook a tick before the tick that named them)."""
    lines = shield(1, 30000, 60010, on=0, alive=(GUARD, WITCH))
    lines += [ev(100000, "shield_raise", wave=2), ev(101500, "shield_up", shield=2)] + tick(102000, shield=1)
    for ms, add, wave in deaths:
        lines.append(ev(ms, "add_died", add=add, entry=ENTRY[add], wave=wave, since_shield_ms=ms - (30000 if wave == 1
                                                                                                  else 101500)))
    if down_ms is not None:
        lines.append(ev(down_ms, "shield_down", shield=2, adds_alive=alive, wave_alive=alive, held_ms=down_ms - 101500,
                        mode=mode))
    return lines + tick(down_ms + 2000 if down_ms else 110000)


def superseding(n, up, held):
    """Shield `n` ended by her next raise: RaiseShield cancels its channel and casts the next in the one update, so the
    raise of wave n+1 carries the down line's ms and comes first in the log (hook lines before shield lines)."""
    lines = shield(n, up, held, mode="cancel")
    return lines[:-1] + [ev(up + held, "shield_raise", wave=n + 1), lines[-1]]


def death(ms, bot, hp=40.0):
    return [ev(ms, "death", bot=bot, nazjar_hp=f"{hp:.2f}")]


def read(lines, held=False):
    return tott_diag.nazjar_readings(lines, held=held)


def one(lines, held=False):
    found = read(lines, held)
    return found["shields"][0]


class ShieldReadingsTest(unittest.TestCase):
    """Readings 1-3, per shield, from the shield's own event lines (PM: never from a 200 ms sample)."""

    def test_a_shield_its_adds_dropped_before_the_timer_is_handled(self):
        s = one(fight(shield(1, 30000, 25000, mode="default", alive=())))
        self.assertEqual(s["reading"], "handled")
        self.assertEqual((s["held_ms"], s["adds_alive"], s["mode"], s["tie"]), (25000, 0, "default", 0))
        self.assertEqual(s["deaths_since_raise"], 3)

    def test_a_shield_that_ran_out_with_the_non_healers_off_the_adds_is_targeting(self):
        s = one(fight(shield(1, 30000, 60010, on=4)))
        self.assertTrue(s["reading"].startswith("targeting: "), s["reading"])
        self.assertEqual(s["share"], 0.4)

    def test_half_or_more_on_the_adds_is_damage_which_reads_inconclusive_level_at_80(self):
        for on in (5, 10):
            with self.subTest(on=on):
                s = one(fight(shield(1, 30000, 60010, on=on)))
                self.assertEqual(s["reading"], "inconclusive: level")
                self.assertEqual(s["cause"], "damage")

    def test_the_timer_that_won_a_tie_with_the_last_add_is_still_the_timer(self):
        """PM: removed by expire with no add alive on the next tick (the last add died on the tick the shield lapsed)
        reads as the timer, tie=1, never as handled."""
        s = one(fight(shield(1, 30000, 60010, alive=(), on=10)))
        self.assertEqual(s["reading"], "inconclusive: level")
        self.assertEqual(s["tie"], 1)
        s = one(fight(shield(1, 30000, 60010, alive=(), on=0)))
        self.assertTrue(s["reading"].startswith("targeting: "), s["reading"])
        found = read(fight(shield(1, 30000, 60010, alive=(), on=0)))
        self.assertIn("tie=1", found["holds"][0])

    def test_held_ms_that_disagrees_with_the_removal_mode_is_an_error(self):
        for mode, held, alive in (("expire", 50000, (WITCH,)), ("default", 60010, ()), ("default", 59000, ())):
            with self.subTest(mode=mode, held=held):
                found = read(fight(shield(1, 30000, held, mode=mode, alive=alive)))
                self.assertEqual(found["shields"][0]["reading"], "error: shield")
                self.assertEqual(found["reading"], "error: shield")

    def test_the_cross_check_edges_sit_at_59000(self):
        self.assertTrue(one(fight(shield(1, 30000, 59000)))["reading"].startswith(("targeting", "inconclusive")))
        self.assertEqual(one(fight(shield(1, 30000, 58999)))["reading"], "error: shield")
        self.assertEqual(one(fight(shield(1, 30000, 58999, mode="default", alive=())))["reading"], "handled")

    def test_a_shield_removed_otherwise_as_the_fight_ended_is_cut(self):
        ended = fight(shield(1, 30000, 30000, mode="default"), end="reset", end_ms=60300)
        self.assertEqual(one(ended)["reading"], "inconclusive: cut")
        ongoing = fight(shield(1, 30000, 30000, mode="default"), tick(70000), end="wipe", end_ms=90000)
        self.assertEqual(one(ongoing)["reading"], "error: shield")
        # C1: the fight's last tick reads cut before handled, even with its three deaths
        last = fight(shield(1, 30000, 25000, mode="default", alive=()), end="wipe", end_ms=55300)
        self.assertEqual(one(last)["reading"], "inconclusive: cut")

    def test_the_cut_s_time_half_alone_with_a_sample_of_hers_after_the_down(self):
        """r2 N4: a sample of hers between the down line and the end rules out the structural half: only CUT_MS can
        cut, 1000 ms after it yes, 1001 no."""
        for gap, reading in ((1000, "inconclusive: cut"), (1001, "error: shield")):
            with self.subTest(gap=gap):
                lines = fight(shield(1, 30000, 30000, mode="default"), tick(60500), end="wipe", end_ms=60000 + gap)
                self.assertEqual(one(lines)["reading"], reading)

    def test_a_shield_still_up_at_the_capture_s_end_is_cut(self):
        lines = fight([ev(28500, "shield_raise", wave=1), ev(30000, "shield_up", shield=1)]
                      + tick(31000, shield=1, adds=ADDS), end="deadline")
        s = one(lines)
        self.assertEqual(s["reading"], "inconclusive: cut")
        self.assertIsNone(s["held_ms"])

    def test_a_timer_with_no_living_non_healer_is_inconclusive_party(self):
        s = one(fight(shield(1, 30000, 60010, dead=(TANK, MAGE, ROGUE))))
        self.assertEqual(s["reading"], "inconclusive: party")

    def test_a_timer_with_no_damage_dealer_sample_is_inconclusive_no_dps_samples(self):
        """I3: the dps dead before its first sample and the tank alive: the share would be the tank's alone and the
        sub-readings would come from nothing."""
        for on in (0, 10):
            with self.subTest(on=on):
                s = one(fight(shield(1, 30000, 60010, on=on, dead=(MAGE, ROGUE))))
                self.assertEqual(s["reading"], "inconclusive: no dps samples")

    def test_her_evade_s_default_removal_with_its_adds_despawned_is_cut_never_handled(self):
        """C1: her evade (the wipe, or a reset) takes the shield off by default and despawns her adds; the native writes
        the despawns, the drop and the end in that one tick, with no sample of hers between, even a tick of 1.5 s."""
        for end in ("wipe", "reset"):
            for gap in (40, 1500):
                with self.subTest(end=end, gap=gap):
                    found = read(fight(evaded(1, 30000, 20000, gap), end=end, end_ms=50000 + gap))
                    s = found["shields"][0]
                    self.assertEqual(s["reading"], "inconclusive: cut")
                    self.assertEqual((s["deaths_since_raise"], s["adds_alive"]), (0, 0))
                    self.assertEqual(found["despawned"], 3)
                    self.assertFalse(found["reading"].startswith("error"), found["reading"])

    def test_a_deadline_is_not_the_fight_s_end(self):
        """M4: at the deadline she still fights, so a drop just before it was not cut by the fight's end."""
        lines = fight(shield(1, 30000, 30000, mode="default"), end="deadline", end_ms=60300)
        self.assertEqual(one(lines)["reading"], "error: shield")
        lines = fight(shield(1, 30000, 25000, mode="default", alive=()), end="deadline", end_ms=55300)
        self.assertEqual(one(lines)["reading"], "handled")

    def test_three_add_deaths_since_her_raise_from_any_wave_are_handled(self):
        """PM's I1 ruling: her script drops the shield on the third death of any add since RaiseShield, so handled
        follows it; each add's own wave and the living count of the shield's own wave are report-only."""
        found = read(fight(wave2([(105000, GUARD, 1), (106000, WITCH, 1), (107000, GUARD2, 2)], down_ms=106960)))
        s = found["shields"][1]
        self.assertEqual(s["reading"], "handled")
        self.assertEqual(s["deaths_since_raise"], 3)
        self.assertEqual([d["wave"] for d in s["add_deaths"]], [1, 1, 2])
        self.assertEqual((s["adds_alive"], s["wave_alive"]), (2, 2))
        self.assertEqual(found["shields"][0]["deaths_since_raise"], 1)

    def test_a_death_before_her_raise_is_not_one_of_the_three(self):
        """Her counter restarts at RaiseShield: a death written before the raise line counts for no later shield."""
        lines = fight(wave2([(105000, WITCH, 1), (106000, GUARD2, 2)], down_ms=105960))
        died = next(i for i, line in enumerate(lines) if "event=shield_raise wave=2" in line)
        lines.insert(died, ev(95000, "add_died", add=GUARD, entry=40633, wave=1, since_shield_ms=65000))
        s = read(lines)["shields"][1]
        self.assertEqual(s["deaths_since_raise"], 2)
        self.assertEqual(s["reading"], "error: shield")

    def test_a_shield_her_next_one_cancelled_is_superseded_never_an_error(self):
        """PM's I1 ruling: melee can cross her next threshold while a shield holds, and RaiseShield's interrupt cancels
        the channel. Its own named inconclusive, apart from cut, even beside the fight's end."""
        second = [ev(43500, "shield_up", shield=2)] + tick(45000, shield=1)
        found = read(fight(superseding(1, 30000, 12000), second))
        self.assertEqual([s["reading"] for s in found["shields"]], ["inconclusive: superseded", "inconclusive: cut"])
        self.assertIn("shield 1: inconclusive: superseded", found["holds"])
        self.assertEqual((found["superseded"], found.get("moved")), (1, 0))
        self.assertFalse(found["reading"].startswith("error"), found["reading"])
        last = fight(superseding(1, 30000, 12000), end="wipe", end_ms=42100)
        self.assertEqual(one(last)["reading"], "inconclusive: superseded")

    def test_a_cancel_with_no_raise_of_her_next_wave_in_its_update_reads_moved(self):
        """r2 N1: her shield's channel breaks on any move of hers (ChannelInterruptFlags 8: a knockback, a script's
        move). Without her next raise in the same update (its ms, before the down line) no next shield cancelled it."""
        cancelled = shield(1, 30000, 12000, mode="cancel")
        cases = dict(none=fight(cancelled), later=fight(cancelled, [ev(42040, "shield_raise", wave=2)]),
                     after=fight(cancelled + [ev(42000, "shield_raise", wave=2)]))
        for name, lines in cases.items():
            with self.subTest(raise_=name):
                found = read(lines)
                self.assertEqual(found["shields"][0]["reading"], "inconclusive: moved")
                self.assertEqual((found.get("moved"), found["superseded"]), (1, 0))
                self.assertIn("shield 1: inconclusive: moved", found["holds"])
                self.assertFalse(found["reading"].startswith("error"), found["reading"])


class TargetingTest(unittest.TestCase):
    """Reading 2's sub-readings, over the damage dealers R8's NazjarAdds rule ranks for (never the tank)."""

    def test_a_dps_alternating_with_drop_target_three_times_is_its_own_finding(self):
        flick = [act(MAGE, ATTACK), act(MAGE, DROP)] * 3
        self.assertEqual(one(fight(shield(1, 30000, 60010, on=0, between=flick)))["reading"],
                         "targeting: drop target")
        twice = [act(MAGE, ATTACK), act(MAGE, DROP)] * 2
        self.assertNotEqual(one(fight(shield(1, 30000, 60010, on=0, between=twice)))["reading"],
                            "targeting: drop target")

    def test_r8_that_named_no_add_half_the_time_or_more(self):
        s = one(fight(shield(1, 30000, 60010, on=0, forced=False)))
        self.assertEqual(s["reading"], "targeting: R8 named no add")
        self.assertEqual(s["dps"]["Dojodpsa"]["forced_empty"], 10)

    def test_r8_that_named_an_add_the_dps_did_not_take_lost_to_another_action(self):
        other = [act(MAGE, "attack anything"), act(MAGE, "attack anything"), act(ROGUE, "melee"), act(MAGE, ATTACK)]
        s = one(fight(shield(1, 30000, 60010, on=0, between=other)))
        self.assertEqual(s["reading"], "targeting: R8 lost to another action")
        self.assertEqual(s["actions"], {"Dojodpsa": {"attack anything": 2}, "Dojodpsd": {"melee": 1}})
        self.assertEqual(s["dps"]["Dojodpsa"]["forced_add"], 10)
        self.assertEqual(s["dps"]["Dojodpsa"]["followed"], 0)

    def test_the_share_counts_the_tank_but_the_sub_readings_do_not(self):
        s = one(fight(shield(1, 30000, 60010, on=0)))
        self.assertEqual(sorted(s["dps"]), ["Dojodpsa", "Dojodpsd"])
        self.assertEqual(s["pairs"], 30)  # three living non-healers, ten samples


class RunReadingsTest(unittest.TestCase):
    """Readings 4-6 and the run's own: Shock Blast, mana, the outcome, no shield reached and the re-run."""

    def test_no_shield_before_the_wipe_is_inconclusive_level_and_allows_one_rerun(self):
        found = read(fight(tick(20000), death(25000, TANK), end="wipe"))
        self.assertEqual(found["reading"], "inconclusive: level")
        self.assertTrue(found["rerun_allowed"])

    def test_no_shield_by_the_deadline_or_before_her_reset_is_named_for_itself(self):
        found = read(fight(tick(20000), end="deadline"))
        self.assertEqual(found["reading"], "inconclusive: deadline")
        self.assertTrue(found["rerun_allowed"])
        found = read(fight(tick(20000), end="reset"))
        self.assertEqual(found["reading"], "inconclusive: reset")
        self.assertFalse(found["rerun_allowed"])

    def test_a_deadline_before_the_second_shield_ends_allows_one_rerun(self):
        found = read(fight(shield(1, 30000, 25000, mode="default", alive=()), tick(60000), end="deadline"))
        self.assertTrue(found["rerun_allowed"])
        self.assertIn("shield 1: handled", found["holds"])
        found = read(fight(shield(1, 30000, 25000, mode="default", alive=()),
                           shield(2, 90000, 25000, mode="default", alive=()), end="deadline"))
        self.assertFalse(found["rerun_allowed"])

    def test_the_shield_in_her_samples_without_its_hook_lines_is_an_error(self):
        """A silent aura hook must not pass for no shield reached."""
        found = read(fight(tick(30000, shield=1, adds=ADDS), tick(31000, shield=1, adds=ADDS)))
        self.assertEqual(found["reading"], "error: shield events")
        self.assertFalse(found["rerun_allowed"])

    def test_a_shield_or_an_add_without_her_raise_is_an_error(self):
        """A silent prepare hook: a shield_up with no raise of its wave before it, or an add of wave 0."""
        lines = [line for line in fight(shield(1, 30000, 25000, mode="default", alive=()))
                 if "event=shield_raise" not in line]
        self.assertEqual(read(lines)["reading"], "error: shield events")
        lines = fight(shield(1, 30000, 25000, mode="default", alive=()))
        self.assertEqual(read([line.replace("wave=1", "wave=2") for line in lines])["reading"], "error: shield events")
        for event in ("add_died", "add_despawned"):
            with self.subTest(event=event):
                extra = {"since_shield_ms": 0} if event == "add_died" else {}
                lines = fight([ev(5000, event, add=GUARD, entry=40633, wave=0, **extra)])
                self.assertEqual(read(lines)["reading"], "error: shield events")

    def test_a_roster_not_of_one_tank_one_healer_and_two_dps_is_an_error(self):
        """M5: without it the tank, the healer and the dps would be read from nothing."""
        lines = fight(shield(1, 30000, 25000, mode="default", alive=()))
        self.assertEqual(read([line for line in lines if line != ROSTER[1]])["reading"], "error: roster")
        self.assertEqual(read([ROSTER[1] if line == ROSTER[0] else line for line in lines])["reading"],
                         "error: roster")

    def test_a_kill_before_her_second_shield_ended_is_an_error(self):
        """C1: NazjarMayDie lets her die only once her second shield ends; a killed end before that is never a kill."""
        first = shield(1, 30000, 25000, mode="default", alive=())
        for parts in ((), (first,)):
            with self.subTest(shields=len(parts)):
                self.assertEqual(read(fight(*parts, end="killed"))["reading"], "error: end")
        both = read(fight(first, shield(2, 90000, 25000, mode="default", alive=()), end="killed"))
        self.assertIn("outcome: kill", both["holds"])
        self.assertEqual(both["reading"], "; ".join(both["holds"]))

    def test_a_slice_without_its_pull_or_end_line_is_an_error(self):
        lines = fight(tick(20000))
        self.assertEqual(read([line for line in lines if "event=pull" not in line])["reading"], "error: no pull")
        self.assertEqual(read([line for line in lines if "event=end" not in line])["reading"], "error: no end")

    def test_an_open_shield_with_no_end_line_reads_no_end_and_never_raises(self):
        """Codex P2 on e19da279: a capture stopped while a shield is up (a native failure, a truncated log) has neither
        a down line nor an end line; its samples run to the log's last, and the case reads error: no end."""
        up = [ev(28500, "shield_raise", wave=1), ev(30000, "shield_up", shield=1)]
        lines = [line for line in fight(tick(20000), up, tick(31000, shield=1, adds=ADDS),
                                         tick(32000, shield=1, adds=ADDS), settle=False)
                 if "event=end" not in line]
        found = read(lines)
        self.assertEqual(found["reading"], "error: no end")
        self.assertEqual(found["shields"][0]["reading"], "inconclusive: cut")
        self.assertEqual(found["shields"][0]["pairs"], 6)  # both samples, each with its 3 living non-healers

    def test_shock_blast_casts_kicks_by_whom_and_completions(self):
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(15100, "shock_cut", kick=1),
                  ev(15100, "shock_kicked", by=ROGUE),
                  ev(30000, "shock_cast", victim=TANK), ev(31000, "shock_cut", kick=1), ev(31000, "shock_kicked", by=0),
                  ev(46000, "shock_cast", victim=TANK), ev(49000, "shock_done", victim=TANK),
                  ev(62000, "shock_cast", victim=MAGE), ev(65000, "shock_done", victim=MAGE),
                  ev(78000, "shock_cast", victim=TANK), ev(79000, "shock_cut", kick=0)]
        found = read(fight(shocks))
        shock = found["shock"]
        self.assertEqual((shock["casts"], shock["kicked"], shock["completed"]), (5, 2, 2))
        self.assertEqual((shock["cut"], shock["failed"], shock["open_at_end"]), (1, 0, 0))
        self.assertIsNone(shock.get("open_at_death", "absent"))  # no tank death: nothing read at it
        self.assertEqual(shock["kicked_by"], {"Dojodpsd": 1, "unnamed": 1})
        self.assertNotIn("kicks", found["holds"])

    def test_two_completed_in_a_row_on_the_tank_before_its_death_reads_kicks(self):
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(17000, "shock_done", victim=TANK),
                  ev(30000, "shock_cast", victim=TANK), ev(33000, "shock_done", victim=TANK)]
        found = read(fight(shocks, death(35000, TANK), end="wipe"))
        self.assertIn("kicks", found["holds"])
        self.assertEqual(found["shock"]["run_before_tank_death"], 2)
        self.assertEqual(found["shock"]["on_tank_within_3s_of_its_death"], 1)

    def test_a_kick_between_them_breaks_the_run(self):
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(17000, "shock_done", victim=TANK),
                  ev(30000, "shock_cast", victim=TANK), ev(31000, "shock_cut", kick=1),
                  ev(31000, "shock_kicked", by=MAGE),
                  ev(46000, "shock_cast", victim=TANK), ev(49000, "shock_done", victim=TANK)]
        found = read(fight(shocks, death(53500, TANK), end="wipe"))
        self.assertNotIn("kicks", found["holds"])
        self.assertEqual(found["shock"]["run_before_tank_death"], 1)
        self.assertEqual(found["shock"]["on_tank_within_3s_of_its_death"], 0)  # 4.5 s before it
        self.assertEqual(found["shock"].get("open_at_death"), 0)

    def test_a_cast_still_open_at_the_tank_s_death_neither_adds_nor_breaks_the_run(self):
        """PM's ruling on Codex's P2 (registered: two or more completed in a row on the tank before its death): each
        cast is read by its state at the death. One still in flight then (failed after it, on its dead victim) neither
        adds nor resets the run, and is counted apart with its cast ms."""
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(17000, "shock_done", victim=TANK),
                  ev(30000, "shock_cast", victim=TANK), ev(33000, "shock_done", victim=TANK),
                  ev(46000, "shock_cast", victim=TANK)]
        found = read(fight(shocks, death(48000, TANK), [ev(49040, "shock_failed", victim=TANK)], end="wipe"))
        shock = found["shock"]
        self.assertEqual((shock["run_before_tank_death"], shock.get("open_at_death"),
                          shock.get("open_at_death_cast_ms")), (2, 1, 46000))
        self.assertIn("kicks", found["holds"])

    def test_a_cast_in_flight_at_the_tank_s_death_that_never_resolves_leaves_the_run_whole(self):
        """r3's R3-2, Codex's shape: the one case the old rule (a cast left open breaks the run) and the ruled one
        read apart, a cast begun before the death with no outcome line before the wipe. The old reader read run 0. Her
        bar shows the cast to the end (an emptied bar would have been its shock_failed line)."""
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(17000, "shock_done", victim=TANK),
                  ev(30000, "shock_cast", victim=TANK), ev(33000, "shock_done", victim=TANK),
                  ev(46000, "shock_cast", victim=TANK)]
        in_flight = tick(47000, casting=tott_diag.SHOCK_BLAST) + death(48000, TANK)
        found = read(fight(shocks, in_flight, tick(48200, casting=tott_diag.SHOCK_BLAST), end="wipe", end_ms=48400))
        shock = found["shock"]
        self.assertEqual((shock["run_before_tank_death"], shock["open_at_death"], shock["open_at_end"]), (2, 1, 1))
        self.assertIn("kicks", found["holds"])
        self.assertFalse(found["reading"].startswith("error"), found["reading"])

    def test_a_kick_after_the_tank_s_death_and_a_cast_begun_after_it_are_not_read_for_the_run(self):
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(17000, "shock_done", victim=TANK),
                  ev(30000, "shock_cast", victim=TANK), ev(33000, "shock_done", victim=TANK),
                  ev(46000, "shock_cast", victim=TANK)]
        after = [ev(49000, "shock_cut", kick=1), ev(49000, "shock_kicked", by=ROGUE),
                 ev(62000, "shock_cast", victim=MAGE), ev(65000, "shock_cut", kick=0)]
        found = read(fight(shocks, death(48000, TANK), after, end="wipe"))
        self.assertEqual((found["shock"]["run_before_tank_death"], found["shock"].get("open_at_death")), (2, 1))
        self.assertIn("kicks", found["holds"])

    def test_a_completion_on_another_victim_before_the_tank_s_death_resets_the_run(self):
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(17000, "shock_done", victim=TANK),
                  ev(30000, "shock_cast", victim=MAGE), ev(33000, "shock_done", victim=MAGE),
                  ev(44000, "shock_cast", victim=TANK), ev(47000, "shock_done", victim=TANK)]
        found = read(fight(shocks, death(48000, TANK), end="wipe"))
        self.assertEqual((found["shock"]["run_before_tank_death"], found["shock"].get("open_at_death")), (1, 0))
        self.assertNotIn("kicks", found["holds"])

    def test_a_cast_her_own_shield_cut_off_breaks_the_run_too(self):
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(17000, "shock_done", victim=TANK),
                  ev(29000, "shock_cast", victim=TANK), ev(30500, "shock_cut", kick=0),
                  ev(44000, "shock_cast", victim=TANK), ev(47000, "shock_done", victim=TANK)]
        found = read(fight(shocks, death(48000, TANK), end="wipe"))
        self.assertEqual(found["shock"]["run_before_tank_death"], 1)

    def test_the_healer_s_mana_at_each_shield_and_at_the_first_death(self):
        low = {HEALER: 9.5}
        lines = fight(shield(1, 30000, 25000, mode="default", alive=(), power={HEALER: 55.0}),
                      tick(80000, power=low), death(81000, ROGUE), end="wipe")
        found = read(lines)
        self.assertEqual(found["mana"]["shields"], [dict(shield=1, up=80.0, down=55.0)])
        self.assertEqual(found["mana"]["first_death"], 9.5)
        self.assertIn("mana", found["holds"])
        for power, holds in ((10.0, True), (10.01, False)):
            with self.subTest(power=power):
                lines = fight(tick(80000, power={HEALER: power}), death(81000, ROGUE), end="wipe")
                self.assertEqual("mana" in read(lines)["holds"], holds)

    def test_a_healer_who_dies_first_reads_mana_from_the_sample_before_the_death(self):
        """I2: the death line and its tick's sample share one ms, and the core zeroes a dead member's power: the mana is
        the last sample's strictly before the death, with the healer alive in it."""
        lines = fight(tick(80000, power={HEALER: 40.0}), death(81000, HEALER),
                      tick(81000, power={HEALER: 0.0}, dead=(HEALER,)), end="wipe")
        found = read(lines)
        self.assertEqual(found["mana"]["first_death"], 40.0)
        self.assertNotIn("mana", found["holds"])

    def test_the_outcome_names_the_kill_or_wipe_and_her_health_at_the_first_death(self):
        lines = fight(shield(1, 30000, 25000, mode="default", alive=()),
                      shield(2, 90000, 25000, mode="default", alive=()), death(130000, TANK, hp=23.5), end="wipe")
        found = read(lines)
        self.assertEqual(found["outcome"], dict(ending="wipe", first_death_ms=130000, nazjar_hp_at_first_death=23.5,
                                                after_second_shield=True))
        self.assertIn("outcome: wipe", found["holds"])
        self.assertEqual(found["reading"], "; ".join(found["holds"]))
        killed = read(fight(shield(1, 30000, 25000, mode="default", alive=()),
                            shield(2, 90000, 25000, mode="default", alive=()), end="killed"))
        self.assertIn("outcome: kill", killed["holds"])
        self.assertIsNone(killed["outcome"]["first_death_ms"])

    def test_a_pull_she_made_before_the_forced_one_still_reads_and_is_named(self):
        found = read(fight(shield(1, 30000, 25000, mode="default", alive=()), early=1, yd="21.75"))
        self.assertEqual(found["pull"], dict(early=1, yd=21.75))
        self.assertIn("pulled early", found["notes"])
        self.assertIn("shield 1: handled", found["holds"])

    def test_the_held_rerun_reads_only_its_shields(self):
        """PM's contingency: the full-health hold until the second shield ends, read for readings 1-3, never mana or
        deaths, and no further re-run."""
        lines = fight(shield(1, 30000, 25000, mode="default", alive=()), shield(2, 90000, 60010, on=0),
                      death(160000, TANK), end="wipe", case=HELD_CASE)
        found = read(lines, held=True)
        self.assertEqual([h.split(":")[0] for h in found["holds"]], ["shield 1", "shield 2"])
        self.assertIsNone(found["shock"])
        self.assertIsNone(found["mana"])
        self.assertIsNone(found["outcome"])
        self.assertFalse(found["rerun_allowed"])
        self.assertTrue(found["held"])


class CastEventsTest(unittest.TestCase):
    """I4: each Shock Blast has one outcome (done, cut, or failed at completion) before her next, each kick's cut its
    kicker line, and her cast bar shows Shock Blast exactly while a cast is open; else error: cast events."""

    def reading(self, *parts, **kw):
        return read(fight(*parts, **kw))["reading"]

    def test_each_outcome_needs_its_cast(self):
        for line in (ev(17000, "shock_done", victim=TANK), ev(17000, "shock_cut", kick=0),
                     ev(17000, "shock_failed", victim=TANK)):
            with self.subTest(line=line):
                self.assertEqual(self.reading([line]), "error: cast events")

    def test_a_cast_while_one_is_open_is_an_error(self):
        self.assertEqual(self.reading([ev(14000, "shock_cast", victim=TANK), ev(30000, "shock_cast", victim=TANK)]),
                         "error: cast events")

    def test_a_kick_needs_its_cut_and_a_kick_s_cut_its_kicker(self):
        cast = ev(14000, "shock_cast", victim=TANK)
        for outcome in ([ev(15100, "shock_cut", kick=0), ev(15100, "shock_kicked", by=ROGUE)],
                        [ev(15100, "shock_cut", kick=1)]):
            with self.subTest(outcome=outcome):
                self.assertEqual(self.reading([cast] + outcome), "error: cast events")
        found = self.reading([cast, ev(15100, "shock_cut", kick=1), ev(15100, "shock_kicked", by=ROGUE)])
        self.assertFalse(found.startswith("error"), found)

    def test_her_cast_bar_shows_shock_blast_exactly_while_a_cast_is_open(self):
        """A silent prepare hook: her samples show the cast and no line opened it; or a line left open as her bar
        emptied."""
        self.assertEqual(self.reading(tick(15000, casting=76008)), "error: cast events")
        cast = [ev(14000, "shock_cast", victim=TANK)]
        ok = cast + tick(15000, casting=76008) + [ev(17000, "shock_done", victim=TANK)] + tick(17200)
        self.assertFalse(self.reading(ok).startswith("error"), self.reading(ok))
        self.assertEqual(self.reading(ok + tick(17400, casting=76008)), "error: cast events")
        self.assertEqual(self.reading(cast + tick(15000)), "error: cast events")
        channel = self.reading(shield(1, 30000, 25000, mode="default", alive=()) + tick(56000, casting=75683))
        self.assertFalse(channel.startswith("error"), channel)

    def test_a_cast_open_at_the_end_is_not_an_error(self):
        found = read(fight([ev(14000, "shock_cast", victim=TANK)] + tick(15000, casting=76008), end="wipe",
                           end_ms=15040))
        self.assertFalse(found["reading"].startswith("error"), found["reading"])
        self.assertEqual(found["shock"]["open_at_end"], 1)

    def test_a_cast_failed_at_completion_closes_and_breaks_the_run(self):
        """Its check failing at completion (its victim dead or out of range), the cast fires neither its cast nor its
        cancel hook; the native closes it from her cast bar as shock_failed."""
        shocks = [ev(14000, "shock_cast", victim=TANK), ev(17000, "shock_done", victim=TANK),
                  ev(30000, "shock_cast", victim=TANK), ev(33040, "shock_failed", victim=TANK),
                  ev(46000, "shock_cast", victim=TANK), ev(49000, "shock_done", victim=TANK)]
        found = read(fight(shocks, death(50000, TANK), end="wipe"))
        self.assertFalse(found["reading"].startswith("error"), found["reading"])
        self.assertEqual((found["shock"]["failed"], found["shock"]["run_before_tank_death"]), (1, 1))

    def test_a_pull_with_no_living_bot_has_no_distance(self):
        """M7: yd=na, never a distance of 0."""
        found = read(fight(shield(1, 30000, 25000, mode="default", alive=()), yd="na"))
        self.assertEqual(found["pull"], dict(early=0, yd=None))
        self.assertIn("shield 1: handled", found["holds"])


class SplitTest(unittest.TestCase):
    """Both cases in one boot share one Playerbots.log: each case's slice opens with its line."""

    def test_the_log_splits_at_each_case_s_line(self):
        ghursha = ROSTER + window(MAGE, [96.0, 90.0, 84.0], [])
        nazjar = fight(shield(1, 30000, 25000, mode="default", alive=()))
        slices = tott_diag.split(["boot noise"] + [CASE] + ghursha + [NZ_CASE] + nazjar)
        self.assertEqual([(case, held) for case, held, _ in slices], [("ghursha", 0), ("nazjar", 0)])
        self.assertEqual(slices[0][2], ghursha)
        self.assertEqual(slices[1][2], nazjar)

    def test_naz_jar_s_bot_lines_never_join_a_ghursha_window(self):
        """Ghur'sha's last window can stay open at its case's end (cut): without the split, Naz'jar's bot lines
        would land in it."""
        ghursha = ROSTER + window(MAGE, [96.0, 90.0, 84.0], [], cut=1)[:-5]  # cut, and no free sample after it
        alone = tott_diag.readings(ghursha, ends_for(ghursha))
        slices = tott_diag.split([CASE] + ghursha + [NZ_CASE] + fight(shield(1, 30000, 60010, on=0)))
        self.assertEqual(tott_diag.readings(slices[0][2], ends_for(ghursha)), alone)


class DungeonTest(unittest.TestCase):
    def test_a_run_s_cases_build_one_boot_from_the_capture_s_dungeon(self):
        d = tott_diag.dungeon(("ghursha", "nazjar"))
        self.assertEqual(d.sessions, ((("ghursha", None), ("nazjar", None)),))
        self.assertEqual(d.session_names, ("ghursha-nazjar",))
        self.assertTrue(d.trace)
        self.assertEqual(d.gates, ())
        self.assertEqual(d.deadlines, ((("nazjar", None), tott_diag.NAZJAR_DEADLINE_S),))
        self.assertEqual(stim.deadline_s(d, "nazjar", None), 720)
        self.assertEqual(stim.deadline_s(d, "ghursha", None), tott_diag.DEADLINE_S)
        held = tott_diag.dungeon(("nazjar-held",))
        self.assertEqual(held.sessions, ((("nazjar", "held"),),))
        self.assertEqual(stim.deadline_s(held, "nazjar", "held"), 720)

    def test_a_case_list_is_refused_when_empty_unknown_repeated_or_beside_its_rerun(self):
        for cases in ((), ("ozumat",), ("nazjar", "nazjar"), ("nazjar", "nazjar-held"), ("nazjar-held", "nazjar")):
            with self.subTest(cases=cases), self.assertRaises(LayoutError):
                tott_diag.dungeon(cases)


class NazjarRunTest(RunHarness):
    def test_the_nazjar_case_runs_its_stimulus_and_reads_its_own_slice(self):
        self.trace_lines = [NZ_CASE] + fight(shield(1, 30000, 25000, mode="default", alive=()))
        report = tott_diag.run(self.layout, cases=("nazjar",), log=lambda _: None)
        self.assertTrue(report["ok"], report.get("error"))
        starts = [t.split() for t in self.native.sent if " start " in t]
        self.assertEqual([s[:4] for s in starts], [["dojo", "tottdiag", "start", "nazjar"]])
        self.assertTrue(starts[0][4].startswith("tottdiag-nazjar-"))
        self.assertEqual(len(starts[0]), 5)
        self.assertEqual(list(report["readings"]), ["nazjar"])
        self.assertIn("shield 1: handled", report["readings"]["nazjar"]["holds"])

    def test_both_cases_share_one_boot_each_reading_its_own_slice(self):
        ghursha = ROSTER + window(MAGE, [96.0, 90.0, 84.0], [])
        self.trace_lines = [CASE] + ghursha + [NZ_CASE] + fight(shield(1, 30000, 25000, mode="default", alive=()))
        report = tott_diag.run(self.layout, cases=("ghursha", "nazjar"), log=lambda _: None)
        self.assertEqual([c for c in self.calls if c[0] == "start"], [("start", True)])
        self.assertEqual([t.split()[3] for t in self.native.sent if " start " in t], ["ghursha", "nazjar"])
        self.assertEqual(list(report["readings"]), ["ghursha", "nazjar"])
        self.assertEqual(report["readings"]["ghursha"], tott_diag.readings(ghursha, ends_for(ghursha)))
        self.assertIn("shield 1: handled", report["readings"]["nazjar"]["holds"])

    def test_the_capture_refuses_an_instance_where_mod_leeroy_may_be_on(self):
        """r2 on (f): mod-leeroy's group rez releases dead bots where Leeroy.Enable is on (its default, compiled and in
        the .dist), which would end a case on party_member_lost. Only an explicit false (the core's spellings) runs."""
        conf = Path(self.layout.configs) / "modules/mod_leeroy.conf"
        # r3's R3-3: the core keeps a key's first value in a file and conf.parse its last, so a repeat is refused
        refused = ('Leeroy.Enable = "1"\n', "Leeroy.Enable = 1\nLeeroy.HumanGuid = 13\n", "Leeroy.Enable = 2\n",
                   "Leeroy.HumanGuid = 0\n", "# Leeroy.Enable = 0\n", None,
                   "Leeroy.Enable = 1\nLeeroy.Enable = 0\n", "Leeroy.Enable = 0\n  Leeroy.Enable = 0\n")
        for text in refused:
            with self.subTest(text=text):
                if text is None:
                    conf.unlink()
                else:
                    conf.write_text(text, encoding="utf-8")
                with patch.object(tott_diag, "run_dungeon", side_effect=AssertionError("the capture ran")) as ran, \
                        self.assertRaises(LayoutError) as caught:
                    tott_diag.run(self.layout, cases=("nazjar",), log=lambda _: None)
                self.assertIn("Leeroy.Enable", str(caught.exception))
                ran.assert_not_called()
        conf.write_text("Leeroy.Enable = Off\n", encoding="utf-8")
        self.trace_lines = [NZ_CASE] + fight(shield(1, 30000, 25000, mode="default", alive=()))
        report = tott_diag.run(self.layout, cases=("nazjar",), log=lambda _: None)
        self.assertTrue(report["ok"], report.get("error"))

    def test_the_held_rerun_sends_its_argument(self):
        self.trace_lines = [HELD_CASE] + fight(shield(1, 30000, 25000, mode="default", alive=()), case=HELD_CASE)
        report = tott_diag.run(self.layout, cases=("nazjar-held",), log=lambda _: None)
        starts = [t.split() for t in self.native.sent if " start " in t]
        self.assertEqual(starts[0][3], "nazjar")
        self.assertTrue(starts[0][4].startswith("tottdiag-nazjar-held-"))
        self.assertEqual(starts[0][5:], ["held"])
        self.assertTrue(report["readings"]["nazjar-held"]["held"])

    def test_a_case_whose_line_is_missing_is_an_error_and_the_others_still_read(self):
        ghursha = ROSTER + window(MAGE, [96.0, 90.0, 84.0], [])
        self.trace_lines = [CASE] + ghursha
        report = tott_diag.run(self.layout, cases=("ghursha", "nazjar"), log=lambda _: None)
        self.assertEqual(report["readings"]["nazjar"]["reading"], "error: no case line")
        self.assertEqual(report["readings"]["ghursha"], tott_diag.readings(ghursha, ends_for(ghursha)))
        self.assertFalse(report["ok"])
        self.assertIn("nazjar", report["error"])

    def test_an_open_shield_with_no_end_line_fails_its_case_only_and_the_readings_are_written(self):
        """Codex P2 on e19da279: run() catches only ValueError around a case's reading, so the open shield's reading
        must never raise; the other case still reads and readings.json is still written."""
        ghursha = ROSTER + window(MAGE, [96.0, 90.0, 84.0], [])
        nazjar = [line for line in fight(tick(20000), [ev(28500, "shield_raise", wave=1),
                                                       ev(30000, "shield_up", shield=1)],
                                          tick(31000, shield=1, adds=ADDS)) if "event=end" not in line]
        self.trace_lines = [CASE] + ghursha + [NZ_CASE] + nazjar
        report = tott_diag.run(self.layout, cases=("ghursha", "nazjar"), log=lambda _: None)
        self.assertEqual(report["readings"]["nazjar"]["reading"], "error: no end")
        self.assertEqual(report["readings"]["ghursha"], tott_diag.readings(ghursha, ends_for(ghursha)))
        self.assertFalse(report["ok"])
        on_disk = json.loads((Path(report["out"]) / "readings.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["nazjar"]["reading"], "error: no end")

    def test_a_bad_naz_jar_line_is_malformed_for_its_case_only(self):
        ghursha = ROSTER + window(MAGE, [96.0, 90.0, 84.0], [])
        self.trace_lines = [CASE] + ghursha + [NZ_CASE] + ROSTER + ["dojo_tott_nz_boss ms=x"]
        report = tott_diag.run(self.layout, cases=("ghursha", "nazjar"), log=lambda _: None)
        self.assertEqual(report["readings"]["nazjar"]["reading"], "error: malformed")
        self.assertNotEqual(report["readings"]["ghursha"]["reading"], "error: malformed")


class NazjarCliTest(unittest.TestCase):
    def test_realm_tott_diag_takes_one_case_or_several(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = str(synthetic.write())
        found = read(fight(shield(1, 30000, 25000, mode="default", alive=()), early=1))
        for cases in (["nazjar"], ["ghursha", "nazjar"], ["nazjar-held"]):
            report = {"ok": True, "out": "x", "readings": {case: found for case in cases}}
            with self.subTest(cases=cases), patch.object(tott_diag, "run", return_value=report) as run:
                self.assertEqual(entry.main(["realm", "--layout", layout_path, "tott-diag", *cases]), 0)
                self.assertEqual(run.call_args.kwargs["cases"], tuple(cases))
        with self.assertRaises(SystemExit):
            entry.main(["realm", "--layout", layout_path, "tott-diag", "ozumat"])


class NativeNazjarTest(unittest.TestCase):
    """The Naz'jar case in DojoTottDiag.cpp, which CI compiles only in its disabled build."""

    def native(self):
        return NATIVE.read_text(encoding="utf-8")

    def method(self, name):
        head = rf"^    (?:void|bool|uint32) {name}\([^)]*\)(?: const)?\n    \{{\n"
        found = re.search(head + r"(.*?)^    \}$", self.native(), re.M | re.S)
        self.assertIsNotNone(found, f"one {name} in DojoTottDiag.cpp")
        return found.group(1)

    def function(self, head):
        found = re.search(rf"^{re.escape(head)}\n\{{\n(.*?)^\}}$", self.native(), re.M | re.S)
        self.assertIsNotNone(found, head)
        return found.group(1)

    def hooks(self, cls):
        body = re.search(rf"^class {cls} : public \w+\n\{{\n(.*?)^\}};", self.native(), re.M | re.S)
        self.assertIsNotNone(body, cls)
        return re.findall(r"    void (On\w+)\([^)]*\) override\n    \{\n(.*?)^    \}", body.group(1), re.M | re.S)

    def test_the_nazjar_case_holds_only_in_the_ruled_rerun_and_only_until_the_second_shield_ends(self):
        """No hold (the PM's ruling (b)): Hold is called only under S::NazjarHolds, which is the held re-run before
        the second shield_down (its truth table in TestTottNazjar.cpp)."""
        watch, pull = self.method("WatchNazjar"), self.method("PullNazjar")
        self.assertIn("if (S::NazjarHolds(start.held, shields.Done()))\n            Hold(map);", watch)
        self.assertIn("if (S::NazjarHolds(start.held, 0))\n            Hold(map);", pull)
        for name in ("WatchNazjar", "PullNazjar"):
            self.assertEqual(self.method(name).count("Hold(map);"), 1, name)
        for name in ("Events", "SampleNazjar", "OnShockPrepare", "OnShockCast", "OnShockCancel", "OnShield",
                     "OnRaise"):
            self.assertNotIn("Hold(", self.method(name), name)

    def test_the_watch_writes_its_events_before_any_hold_and_samples_last(self):
        watch = self.method("WatchNazjar")
        self.assertLess(watch.index("Events(map, nazjar, since);"), watch.index("S::NazjarHolds("))
        self.assertLess(watch.index("S::NazjarHolds("), watch.index("SampleNazjar("))

    def test_her_absence_after_the_pull_is_her_evade_never_a_missing_boss(self):
        """C1: her evade despawns her (dynamic respawn) in the map update before the watch: the events first, null-safe,
        then the end (a kill only with her boss state DONE), before the hold and the sample."""
        watch = self.method("WatchNazjar")
        self.assertNotIn("nazjar_missing", watch)
        self.assertLess(watch.index("Events(map, nazjar, since);"), watch.index("S::NazjarEndOf("))
        self.assertIn("S::NazjarEndOf(NazjarDone(map), nazjar && NazjarInFight(nazjar), wiped, since)", watch)
        self.assertLess(watch.index("S::NazjarEndOf("), watch.index("S::NazjarHolds("))
        self.assertIn("GetBossState(L::DATA_LADY_NAZJAR) == DONE", self.function("bool NazjarDone(Map* map)"))
        self.assertIn('facts["shields_up"] = shields.Raised();', watch)  # r2's nit: applied shields, not raises
        self.assertNotIn("shields_raised", self.native())
        events = self.method("Events")
        self.assertIn("map->GetCreature(ObjectGuid(add))", events)  # the adds already seen, by guid
        self.assertIn("if (nazjar)\n            for (Creature* add : HerAdds(nazjar))", events)  # new ones around her
        self.assertIn("S::AddDespawnedLine(", events)
        body = events.splitlines()
        for i, line in enumerate(body):  # every read of her guarded: she can be gone
            if "nazjar->" in line:
                self.assertTrue("nazjar && " in line or "nazjar ? " in line or body[i - 1].strip() == "if (nazjar)",
                                line)

    def test_the_hook_lines_come_before_this_tick_s_adds_and_the_shield_lines_after(self):
        """Hook lines carry the last tick's clock, the adds this tick's: written in this order the log keeps the game's,
        so her raise precedes the deaths after it, and adds_alive follows this tick's deaths."""
        events = self.method("Events")
        self.assertLess(events.index("for (std::string const& line : lines)"), events.index("adds.Tick("))
        self.assertLess(events.index("adds.Tick("), events.index("S::ShieldDownLine("))
        self.assertIn("adds.AliveIn(drop->shield)", events)
        self.assertIn("S::ShockLine(S::Shock::Failed", events)  # a cast whose bar emptied with no hook
        self.assertIn("CURRENT_GENERIC_SPELL", events)

    def test_the_cast_bookkeeping_and_the_failed_derivation_are_exact(self):
        """r2 N4: a cast opens at its prepare and closes at its done and at every cancel; a failure is read from her
        generic slot alone, and only while it no longer holds Shock Blast."""
        self.assertIn("shockOpen = victim;", self.method("OnShockPrepare"))
        cast = self.method("OnShockCast")
        branch = cast.index("if (info->Id == T::Id::ShockBlast)")  # her own cast's done, before its return
        self.assertLess(branch, cast.index("shockOpen.reset();"))
        self.assertLess(cast.index("shockOpen.reset();"), cast.index("return;", branch))
        cancel = self.method("OnShockCancel")
        self.assertLess(cancel.index("shockOpen.reset();"), cancel.index("if (!kick)"))  # every cancel
        events = self.method("Events")
        self.assertIn("Spell const* bar = nazjar ? nazjar->GetCurrentSpell(CURRENT_GENERIC_SPELL) : nullptr;\n"
                      "        if (nazjar && open && !(bar && bar->GetSpellInfo()->Id == T::Id::ShockBlast))\n"
                      "        {\n"
                      "            LOG_INFO(\"playerbots\", \"{}\", S::ShockLine(S::Shock::Failed, since, *open));\n"
                      "            std::lock_guard<std::mutex> lock(nzMutex);\n"
                      "            shockOpen.reset();\n", events)
        self.assertNotIn("CURRENT_CHANNELED_SPELL", events)

    def test_her_raise_is_marked_from_her_shield_cast_s_prepare(self):
        raise_ = self.method("OnRaise")
        self.assertIn("T::Id::WaterspoutShield", raise_)
        self.assertIn("S::ShieldRaiseLine(NowMs(), ++nzRaises)", raise_)
        prepare = dict(self.hooks("NazjarSpells"))["OnSpellPrepare"]
        self.assertIn("trial.OnRaise(caster, info);", prepare)

    def test_the_pull_gives_up_on_time_and_world_ticks_both(self):
        """M1, the PM's rule: one long tick (a teleport or a grid load) is never a pull nobody answered."""
        pull = self.method("PullNazjar")
        self.assertIn("phaseMs >= ForceAfterMs && phaseTicks >= ForceAfterTicks", pull)
        self.assertIn("phaseMs >= EngageWaitMs && phaseTicks >= EngageWaitTicks", pull)
        self.assertRegex(self.native(), r"void Phase\(std::string const& next\) \{[^}\n]*phaseTicks = 0;")
        self.assertIn("++phaseTicks;", self.method("Update"))
        self.assertIn("std::optional<float> nearest;", pull)  # M7: no living bot, no distance
        # r2 N2: after a long tick her dungeon's next full update can come on the 4th world tick (MapMgr's cycle)
        self.assertIn("constexpr uint32 ForceAfterTicks = 5;", self.native())

    def test_her_cast_bar_reads_her_channel_too_and_an_add_s_on_counts_its_victims(self):
        """M2 and M6: her shield is a self-channel; on= is the members whose victim the add is, as designed."""
        sample = self.method("SampleNazjar")
        self.assertIn("GetCurrentSpell(CURRENT_CHANNELED_SPELL)", sample)
        self.assertIn("bot->GetVictim() == add", sample)
        self.assertNotIn("current == add", sample)

    def test_every_hook_returns_first_unless_the_capture_s_open_nazjar_watch_holds_its_instance(self):
        """The PM's condition: the capture's state first, then the map and the instance, before any other read."""
        hears = self.method("Hears")
        self.assertLess(hears.index("S::Listens(active, start.kind == S::Case::Nazjar, state == \"watch_nz\")"),
                        hears.index("GetMapId() == L::MapId"))
        self.assertLess(hears.index("GetMapId() == L::MapId"), hears.index("GetInstanceId() == instance"))
        found = dict(self.hooks("NazjarSpells") + self.hooks("NazjarShield"))
        self.assertEqual(sorted(found), ["OnAuraApply", "OnAuraRemove", "OnSpellCast", "OnSpellCastCancel",
                                         "OnSpellPrepare"])
        for name, body in found.items():
            with self.subTest(hook=name):
                first = body.strip().splitlines()[0]
                self.assertRegex(first, r"^if \(!trial\.Hears\((caster|unit)\)\)$")
        text = self.native()
        # I4: CALL_ENABLED_HOOKS runs only the hooks listed, so each list is pinned whole, token by token
        self.assertRegex(text, r"AllSpellScript\(\"DojoTottDiagNazjarSpells\", \{ ALLSPELLHOOK_ON_PREPARE, "
                               r"ALLSPELLHOOK_ON_CAST,\s+ALLSPELLHOOK_ON_CAST_CANCEL \}\)")
        self.assertRegex(text, r"UnitScript\(\"DojoTottDiagNazjarShield\", true, \{ UNITHOOK_ON_AURA_APPLY, "
                               r"UNITHOOK_ON_AURA_REMOVE \}\)")
        for word in ("new NazjarSpells();", "new NazjarShield();"):
            self.assertIn(word, text)

    def test_the_hooks_and_the_sampler_only_read(self):
        """M8 and the PM's condition: no cast, heal, threat, damage or state change in anything that watches."""
        for name in ("OnShockPrepare", "OnShockCast", "OnShockCancel", "OnShield", "OnRaise", "SampleNazjar",
                     "Events"):
            body = self.method(name)
            for word in ("CastSpell", "CastCustomSpell", "HealBySpell", "DealHeal", "ModifyHealth", "AddThreat",
                         "SetHealth", "SetPower", "DealDamage", "AttackStart", "AttackStop", "InterruptSpell",
                         "RemoveAura", "AddAura", "Kill(", "->Set(", "SetTarget", "ResetStrategies"):
                self.assertNotIn(word, body, f"{name}: {word}")

    def test_a_kick_is_shock_blast_cut_with_its_school_locked_and_its_kicker_a_landed_interrupt(self):
        cancel, cast = self.method("OnShockCancel"), self.method("OnShockCast")
        for word in ("T::Id::ShockBlast", "S::CutByKick(locked, info->GetSchoolMask())", "kicks.Cancelled("):
            self.assertIn(word, cancel)
        for word in ("SPELL_EFFECT_INTERRUPT_CAST", "SPELL_MISS_NONE", "kicks.Interrupter(", "IsParty(",
                     "S::ShockLine(S::Shock::Done"):
            self.assertIn(word, cast)
        self.assertIn("kicks.Flush(", self.method("Events"))
        self.assertIn("S::ShockLine(S::Shock::Cast", self.method("OnShockPrepare"))

    def test_a_kick_reads_the_cancelled_cast_s_own_schools_never_any_lock(self):
        """PM: a school lock outlasts its kick, so the cancel hook reads the locked schools one at a time and counts a
        kick only when one of the cancelled cast's own is locked (S::CutByKick; its cases in TestTottNazjar.cpp)."""
        cancel = self.method("OnShockCancel")
        self.assertIn("for (uint32 school = SPELL_SCHOOL_NORMAL; school < MAX_SPELL_SCHOOL; ++school)", cancel)
        self.assertIn("IsSchoolLocked(SpellSchoolMask(1u << school))", cancel)
        self.assertIn("S::CutByKick(locked, info->GetSchoolMask())", cancel)
        self.assertLess(cancel.index("IsSchoolLocked("), cancel.index("S::CutByKick("))
        self.assertLess(cancel.index("S::CutByKick("), cancel.index("kicks.Cancelled("))
        # I4: every cancel has its line, a kick's before its kicker
        self.assertLess(cancel.index("S::ShockCutLine(NowMs(), kick)"), cancel.index("if (!kick)"))
        self.assertLess(cancel.index("if (!kick)"), cancel.index("kicks.Cancelled("))
        self.assertEqual(self.native().count("IsSchoolLocked("), 1)  # no other reading of a lock anywhere
        self.assertNotIn("SPELL_SCHOOL_MASK_ALL", cancel)

    def test_the_shield_lines_come_from_the_aura_hooks_with_the_core_s_removal_mode(self):
        on = self.method("OnShield")
        self.assertIn("T::Id::WaterspoutShield", on)
        mode = self.function("char const* ModeName(AuraRemoveMode mode)")
        for word in ("AURA_REMOVE_NONE", "AURA_REMOVE_BY_DEFAULT", "AURA_REMOVE_BY_CANCEL",
                     "AURA_REMOVE_BY_ENEMY_SPELL", "AURA_REMOVE_BY_EXPIRE", "AURA_REMOVE_BY_DEATH"):
            self.assertIn(word, mode)
        events = self.method("Events")
        self.assertLess(events.index("adds.Tick("), events.index("S::ShieldDownLine("))  # adds_alive after the deaths

    def test_the_pull_tops_the_party_up_once_by_setting_and_forces_her_on_the_tank(self):
        pull = self.method("PullNazjar")
        for word in ("SetHealth(", "SetPower(", "AttackStart(tank)", "ForceAfterMs", "S::PullLine("):
            self.assertIn(word, pull)
        for word in ("CastSpell", "Energize", "HealBySpell", "ModifyPower", "ModifyHealth"):
            self.assertNotIn(word, pull)

    def test_her_one_spawn_is_checked_and_her_case_has_its_own_deadline(self):
        self.assertIn("NazjarSpawns().size() != 1", self.native())
        self.assertIn("NazjarTrialMs", self.method("Update"))
        self.assertIn('{ "held", start.held }', self.native())


if __name__ == "__main__":
    unittest.main()
