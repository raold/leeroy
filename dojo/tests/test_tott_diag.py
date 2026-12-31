"""The R8 capture (realm tott-diag ghursha, `dojo tottdiag`): a diagnostic run, no gate, that records what each bot's
engine tries while Ghur'sha holds a member under Enslave, and reads it by the readings registered before the run
(.superpowers ghursha-r8-capture-design.md). The registered ToT stimuli and their judge stay byte-identical: a pin
holds their files."""

import dataclasses
import hashlib
import importlib
import json
import pkgutil
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import basis, found_run, gates, stim, tott_diag, tott_stim, trace
from leeroy_dojo.realm.layout import LayoutError
from test_tott_stim import stage_world
from test_trace import configs

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "modules" / "mod-dojo" / "src" / "Runtime"
NATIVE = RUNTIME / "DojoTottDiag.cpp"
FIXTURE = ROOT / "modules" / "mod-dojo" / "tests" / "fixtures" / "tott_diag_lines.jsonl"

# The gate's registered ToT stimuli, their native and their judge, LF-normalised: the capture adds files beside them
# and changes none. A change that means to touch them re-pins here, in its own reviewed PR.
REGISTERED = {
    "dojo/leeroy_dojo/realm/tott.py": "b5d1828ef979d94b05d587e61177a3810ffaa71aa797cf05a9f1cca3bca6817c",
    "dojo/leeroy_dojo/realm/tott_stim.py": "c89f51bf7eef90311b21f4298eeb4839eb5dac727c07d7932e657aadcce15c3c",
    "modules/mod-dojo/src/Runtime/DojoTottStimulus.cpp":
        "d9a7be0e780c1455c851933ace1336b360702a01f7f46185c6e5e3cb5b8a3c16",
    "modules/mod-dojo/src/Runtime/DojoTottStimulus.h":
        "687a60866fddffff06e8dd86c146ed69c34fa53651695d2bc6d8f680a6a1aa73",
    "modules/mod-dojo/src/Runtime/DojoTottObserver.cpp":
        "8bd654cf0d1b232063aa69601ed09c5147e1dc28de80c2e208bf05fd7e8aa921",
    "modules/mod-dojo/src/Runtime/DojoTottObserver.h":
        "b9dbb0d3edacca683b8121014decbe3f80a6babfe15af2295d6930115dbfec7d",
    "modules/mod-dojo/src/Lib/DojoTottStim.cpp": "f7b201a671b8c362292fb04aeba597b308765df4b8f6c126aa115c35ea94d36a",
    "modules/mod-dojo/src/Lib/DojoTottStim.h": "56723a0cdf988db362ebdd2fed3a2c0311969fc4836c864500918c53bcef7af8",
    "modules/mod-dojo/src/Lib/DojoTott.cpp": "32a53a21cffe4dce212c4b4be6d301e15dbe93e33d6f79fd015822adf3c5f863",
    "modules/mod-dojo/src/Lib/DojoTott.h": "ffa301e2ccfe9b0efb59788b6108a0c64a8d901c35a81458035227013fa018ad",
}

TANK, HEALER, MAGE, ROGUE = 4101, 4102, 4103, 4104
ROSTER = [f"dojo_tott_r8_roster bot={TANK} name=Dojotank role=t",
          f"dojo_tott_r8_roster bot={HEALER} name=Dojohealb role=h",
          f"dojo_tott_r8_roster bot={MAGE} name=Dojodpsa role=d",
          f"dojo_tott_r8_roster bot={ROGUE} name=Dojodpsd role=d"]
NAMES = {TANK: "Dojotank", HEALER: "Dojohealb", MAGE: "Dojodpsa", ROGUE: "Dojodpsd"}
ROLES = {TANK: "t", HEALER: "h", MAGE: "d", ROGUE: "d"}
MAX = 20000  # the held member's maximum health on the release line
CASE = "dojo_tott_diag_case case=ghursha held=0"  # the native's first line for the case, before its roster


def sample(ms, enslaved=0, hp=0.0, ctarget=0, victim=0, engaged=1, hostile=1, dead=(), forced=True, reasons=None,
           healer_target=0):
    """One sampler tick: the party line, then each bot's line. A bot holds `ctarget` and `victim` (by default none),
    the healer holds `healer_target`, the enslaved member holds nothing, and every bot but `dead` is alive. R8 forces
    the enslaved member on each non-healer unless `forced` is false; `reasons` overrides the sampled range, los and sel
    (1 for each while a member is held)."""
    out = [f"dojo_tott_r8_party ms={ms} enslaved={enslaved} charmed={int(bool(enslaved))} enslaved_hp={hp:.2f} "
           "ghursha_hp=95.00"]
    seen = dict(range=1, los=1, sel=1) | (reasons or {})
    for bot in (TANK, HEALER, MAGE, ROGUE):
        alive = int(bot not in dead)
        free = bot not in (enslaved, HEALER) and alive
        held = ctarget if free else healer_target if bot == HEALER and alive else 0
        hit = victim if free else healer_target if bot == HEALER and alive else 0
        target = enslaved if forced and bot not in (HEALER, enslaved) else 0
        r = seen if enslaved and bot != enslaved else dict(range=0, los=0, sel=0)
        out.append(f"dojo_tott_r8 ms={ms} bot={bot} role={ROLES[bot]} alive={alive} engine={'c' if alive else 'd'} "
                   f"ctarget={held} victim={hit} forced={target} engaged={engaged} "
                   f"hostile={hostile if bot != enslaved else 0} range={r['range']} los={r['los']} sel={r['sel']}")
    return out


def release(enslaved, held, hp, by=0, by_role="-", cut=0, alive=1, max_hp=MAX):
    """The capture's release line: read on the tick it saw the member free, before the hold healed anyone."""
    return (f"dojo_tott_r8_release ms={10000 + held} enslaved={enslaved} held_ms={held} hp={hp:.2f} max={max_hp} "
            f"alive={alive} by={by} by_role={by_role} cut={cut}")


def damage(enslaved, by, role, amount, hits=1):
    return f"dojo_tott_r8_damage ms=30000 enslaved={enslaved} by={by} role={role} amount={amount} hits={hits}"


def aftermath(enslaved, ms=15000, alive=1, low=45.0, lost=1000, party=200):
    """What became of a member `ms` after its release: by default 15 s on, alive."""
    return (f"dojo_tott_r8_after ms={40000 + ms} enslaved={enslaved} after_ms={ms} alive={alive} low_hp={low:.2f} "
            f"lost={lost} party={party}")


def ends_for(lines):
    """mod-leeroy's own Server.log line for each release the capture wrote whole (cut=0): its ms is the hold's."""
    out = []
    for line in lines:
        if line.startswith("dojo_tott_r8_release ") and line.endswith(" cut=0"):
            fields = dict(word.split("=", 1) for word in line.split()[1:])
            out.append(f"tott_enslave_end player={fields['enslaved']} ms={fields['held_ms']}")
    return out


def act(bot, action, result="OK"):
    return f"{NAMES[bot]} A:{action} - {result}"


def flicker(bots, times):
    """R8's attack, then the invalid-target drop, `times` over for each bot: H1's mechanism in the engine's words."""
    out = []
    for _ in range(times):
        for bot in bots:
            out += [f"{NAMES[bot]} --- AI Tick ---", f"{NAMES[bot]} T:tott forced target",
                    act(bot, "tott attack forced target"), act(bot, "drop target")]
    return out


def ticks(*bots, times=2):
    return [f"{NAMES[bot]} --- AI Tick ---" for bot in bots] * times


def look(ms=20000, bot=None, dead=(), enslaved=0, **on):
    """A sample in which only `bot` has a target or a victim (`on`)."""
    lines = sample(ms, enslaved, 90.0 if enslaved else 0.0, dead=dead)
    for field, guid in on.items():
        lines = [re.sub(rf" {field}=\d+", f" {field}={guid}", x) if f" bot={bot} " in x else x for x in lines]
    return lines


def window(enslaved, hps, between, held=20050, at=None, by=0, by_role="-", cut=0, damages=(), released=True, alive=1,
           max_hp=MAX, after=True, then=None, **kw):
    """A window: one sample per hp, `between` lines after the first, then the capture's release line (held `held` ms,
    the member at `at`, by default its last sampled hp) with its damage lines, then the free sample. By default the
    hold ran its full 20 s. A whole release has its reading 15 s later, here at once (the readings pair the two by
    member): none with `after` False, `after` itself if it is a line. Until then every bot ticks twice and one sample
    sees nobody on the freed member, or `then`."""
    lines = []
    for i, hp in enumerate(hps):
        lines += sample(10000 + 200 * i, enslaved, hp, **kw)
        if i == 0:
            lines += between
    freed = ticks(*NAMES) + sample(10000 + 200 * len(hps)) if then is None else then
    if not released:
        return lines + freed
    lines.append(release(enslaved, held, hps[-1] if at is None else at, by, by_role, cut, alive, max_hp))
    lines += list(damages)
    if after is True and not cut:
        after = aftermath(enslaved) if alive else aftermath(enslaved, ms=0, alive=0, low=0.0, lost=0, party=0)
    read = [after] if isinstance(after, str) else []
    return lines + (freed + read if alive else read + freed)


class RegisteredPinTest(unittest.TestCase):
    def test_the_registered_tott_stimuli_and_judge_are_byte_identical(self):
        for name, digest in REGISTERED.items():
            with self.subTest(file=name):
                data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest, f"{name} changed")


class SpecTest(unittest.TestCase):
    def test_one_session_no_gate_and_the_trace_allowed(self):
        d = tott_diag.DUNGEON
        self.assertEqual(d.key, "tottdiag")
        self.assertEqual(d.sessions, ((("ghursha", None),),))
        self.assertEqual(d.session_names, ("ghursha",))
        self.assertEqual(d.gates, ())
        self.assertEqual(d.judge({}), [])
        self.assertTrue(d.trace)
        self.assertEqual(d.overlay, found_run.OVERLAY)  # mod-leeroy's overlay stays refused, as for the stimuli
        self.assertEqual(d.slugs, tott_stim.DUNGEON.slugs)
        self.assertFalse(tott_stim.DUNGEON.trace)

    def test_a_traced_run_never_carries_a_gate(self):
        """Review r2's N4: the opt-in rests on the Dungeon's trace; a gate given it would boot traced. stim.run refuses
        the two together before it reads anything."""
        gated = dataclasses.replace(tott_diag.DUNGEON, gates=tott_stim.DUNGEON.gates)
        with patch.object(stim, "leeroy_refusal") as first, self.assertRaises(LayoutError) as caught:
            stim.run(SimpleNamespace(), gated, log=lambda _: None)
        self.assertIn("gate", str(caught.exception))
        first.assert_not_called()

    def test_a_run_of_ghursha_alone_is_the_capture_s_own_dungeon(self):
        self.assertEqual(tott_diag.dungeon(("ghursha",)), tott_diag.DUNGEON)
        self.assertEqual(tott_diag.dungeon(), tott_diag.DUNGEON)

    def test_the_capture_is_the_only_traced_dungeon(self):
        realm = importlib.import_module("leeroy_dojo.realm")
        traced = []
        for info in pkgutil.iter_modules(realm.__path__):
            module = importlib.import_module(f"leeroy_dojo.realm.{info.name}")
            traced += [(info.name, name) for name, value in vars(module).items()
                       if isinstance(value, stim.Dungeon) and value.trace]
        self.assertEqual(traced, [("tott_diag", "DUNGEON")])
        written = sorted(p.name for p in Path(realm.__path__[0]).glob("*.py")
                         if "trace=True" in p.read_text(encoding="utf-8"))
        self.assertEqual(written, ["tott_diag.py"])


class ReadingsTest(unittest.TestCase):
    def reading(self, lines, ends=None):
        return tott_diag.readings(ROSTER + lines, ends_for(lines) if ends is None else ends)

    def test_h1_when_every_free_non_healer_flickers_three_times_and_the_member_holds_above_half(self):
        result = self.reading(window(MAGE, [96.0, 90.0, 84.0, 80.0], flicker([TANK, ROGUE], 3)))
        self.assertEqual(result["reading"], "H1")
        w, = result["windows"]
        self.assertEqual((w["enslaved"], w["non_healers"], w["min_hp"]), (MAGE, ["Dojodpsd", "Dojotank"], 80.0))
        self.assertEqual(w["alternations"], {"Dojodpsd": 3, "Dojotank": 3})

    def test_two_flickers_are_not_h1(self):
        result = self.reading(window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 2)))
        self.assertNotEqual(result["reading"], "H1")

    def test_r8_works_when_an_attack_lands_and_the_member_breaks_at_half(self):
        attack = [act(TANK, "tott attack forced target"), act(ROGUE, "tott attack forced target")]
        hits = [damage(MAGE, ROGUE, "d", 6000, 8), damage(MAGE, TANK, "t", 4100, 6)]
        result = self.reading(window(MAGE, [90.0, 70.0, 49.5], attack, ctarget=MAGE, victim=MAGE, held=8000,
                                     by=ROGUE, by_role="d", damages=hits))
        self.assertEqual(result["reading"], "R8 works")

    def test_inconclusive_level_when_r8_holds_its_target_and_the_member_stays_above_half(self):
        attack = [act(TANK, "tott attack forced target"), act(ROGUE, "tott attack forced target")]
        result = self.reading(window(MAGE, [99.0, 97.0, 95.0, 93.0], attack, ctarget=MAGE, victim=MAGE))
        self.assertEqual(result["reading"], "inconclusive: level")

    def test_an_attack_without_a_held_target_and_no_break_is_unexplained(self):
        attack = [act(TANK, "tott attack forced target")]
        result = self.reading(window(MAGE, [99.0, 98.0, 97.0], attack))
        self.assertEqual(result["reading"], "unexplained")

    def test_silent_r8_names_h4_h3_or_h2(self):
        tick = [f"{NAMES[TANK]} --- AI Tick ---", act(TANK, "dps assist")]
        self.assertEqual(self.reading(window(MAGE, [99.0, 98.0], tick, engaged=0))["reading"], "H4")
        self.assertEqual(self.reading(window(MAGE, [99.0, 98.0], tick, hostile=0))["reading"], "H3")
        self.assertEqual(self.reading(window(MAGE, [99.0, 98.0], tick))["reading"], "H2")
        fired = tick + [f"{NAMES[TANK]} T:tott forced target", f"{NAMES[ROGUE]} T:tott forced target"]
        self.assertEqual(self.reading(window(MAGE, [99.0, 98.0], fired))["reading"], "unexplained")

    def test_a_window_without_two_free_non_healers_is_inconclusive_party(self):
        result = self.reading(window(MAGE, [96.0, 90.0], flicker([TANK], 3), dead=(ROGUE,)))
        self.assertEqual(result["windows"][0]["reading"], "inconclusive: party")
        self.assertEqual(result["reading"], "inconclusive")

    def test_no_window_is_inconclusive(self):
        result = self.reading(sample(0) + sample(200))
        self.assertEqual((result["reading"], result["windows"]), ("inconclusive", []))

    def test_windows_that_disagree_are_mixed_and_agreeing_ones_carry(self):
        h1 = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        h4 = window(ROGUE, [99.0, 98.0], [act(TANK, "dps assist")], engaged=0)
        self.assertEqual(self.reading(h1 + h4)["reading"], "mixed")
        again = window(ROGUE, [96.0, 90.0, 84.0], flicker([TANK, MAGE], 3))
        self.assertEqual(self.reading(h1 + again)["reading"], "H1")

    def test_a_trace_line_outside_a_window_counts_for_none(self):
        """Between two free samples, and after a release before the next free one, no hold can claim a line."""
        lines = (sample(0) + flicker([TANK, ROGUE], 3) + sample(200) + sample(10000, MAGE, 96.0)
                 + sample(10200, MAGE, 90.0) + [release(MAGE, 20050, 90.0)] + flicker([TANK, ROGUE], 3) + sample(10400))
        result = self.reading(lines)
        self.assertNotEqual(result["reading"], "H1")
        w, = result["windows"]
        self.assertEqual((w["alternations"], w["attacks"], w["triggered"]),
                         ({"Dojodpsd": 0, "Dojotank": 0}, 0, False))

    def test_r8_s_first_trigger_and_attack_before_the_hold_s_first_sample_count_for_its_window(self):
        """Codex (#728 at 2a96d4df): the native samples after the map update, so R8 can fire and attack before the
        hold's first sample, and an attack that sets a lasting target need not run again. The lines logged since the
        free sample before it belong to the window the first held sample opens."""
        first = [f"{NAMES[b]} T:tott forced target" for b in (TANK, ROGUE)] + [
            act(TANK, "tott attack forced target"), act(ROGUE, "tott attack forced target")]
        hits = [damage(MAGE, ROGUE, "d", 6000, 8), damage(MAGE, TANK, "t", 4200, 6)]  # 10,200 of 20,000
        result = self.reading(sample(0) + first + window(MAGE, [90.0, 70.0], [], held=8000, at=49.5, by=ROGUE,
                                                         by_role="d", damages=hits))
        self.assertEqual(result["reading"], "R8 works")
        w, = result["windows"]
        self.assertEqual((w["attacks"], w["triggered"]), (2, True))

    def test_a_file_appender_s_timestamp_prefix_reads_the_same(self):
        """The dojo's Playerbots and Server appenders write no prefix (flags 0 in the core's .dist, which its configs
        start from); one with the timestamp flag on (the live realm's 17) must not change a reading."""
        lines = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        stamp = "2026-12-23 12:00:00 "
        plain = self.reading(lines)
        stamped = tott_diag.readings([stamp + line for line in ROSTER + lines], [stamp + e for e in ends_for(lines)])
        self.assertEqual(stamped, plain)
        self.assertEqual(stamped["reading"], "H1")

    def test_a_break_between_samples_is_read_from_the_release_line(self):
        """C1: Ghur'sha frees the member within a map step of the hit, before a sample sees it at half; its last sample
        was 55.40, its release line says 49.80 after 12 s."""
        attack = [act(TANK, tott_diag.ATTACK), act(ROGUE, tott_diag.ATTACK)]
        result = self.reading(window(MAGE, [90.0, 75.0, 60.0, 55.4], attack, ctarget=MAGE, victim=MAGE, held=12000,
                                     at=49.8, by=ROGUE, by_role="d", damages=[damage(MAGE, ROGUE, "d", 10040, 9)]))
        self.assertEqual(result["reading"], "R8 works")
        w, = result["windows"]
        self.assertEqual((w["held_ms"], w["release_hp"], w["full"], w["broke"], w["by"]),
                         (12000, 49.8, False, True, "Dojodpsd"))

    def test_a_flicker_that_still_breaks_the_charm_is_not_h1(self):
        result = self.reading(window(MAGE, [96.0, 80.0, 60.0], flicker([TANK, ROGUE], 3), held=9000, at=48.0, by=TANK,
                                     by_role="t", damages=[damage(MAGE, TANK, "t", 10400, 11)]))
        self.assertEqual(result["reading"], "R8 works")

    def test_a_break_counts_for_r8_only_when_non_healers_dealt_half_the_member_s_health(self):
        """I3 as ruled after review r2: under the hold the priest may smite the enslaved member. A break is R8's only if
        the tank's and the damage dealers' damage in the window reached half the member's maximum health (the release
        line's max); the hit that crossed half decides nothing. Otherwise the largest other source names it."""
        attack = [act(TANK, tott_diag.ATTACK)]
        other, adds = "inconclusive: other damage", 987654321
        cases = (("exactly half, the healer crossing", [damage(MAGE, TANK, "t", 6000), damage(MAGE, ROGUE, "d", 4000),
                                                         damage(MAGE, HEALER, "h", 500)], HEALER, "h", "R8 works"),
                 ("one short of half", [damage(MAGE, TANK, "t", 9999), damage(MAGE, HEALER, "h", 200)], TANK, "t",
                  "inconclusive: healer"),
                 ("the adds the largest other", [damage(MAGE, TANK, "t", 3000), damage(MAGE, HEALER, "h", 2000),
                                                 damage(MAGE, adds, "x", 5100)], adds, "x", other),
                 ("nobody else", [damage(MAGE, TANK, "t", 3000)], 0, "-", other))
        for name, hits, by, role, reading in cases:
            with self.subTest(case=name):
                result = self.reading(window(MAGE, [90.0, 60.0], attack, held=9000, at=50.0, by=by, by_role=role,
                                             damages=hits))
                self.assertEqual(result["windows"][0]["reading"], reading)

    def test_a_priest_s_smites_with_a_rogue_s_crossing_swing_are_not_r8_s_break(self):
        """Review r2's N1: the priest deals 11,000 and the rogue 400, and the rogue's swing takes the member across half
        after 12 s. The break is the healer's, never R8's."""
        attack = [act(TANK, tott_diag.ATTACK), act(ROGUE, tott_diag.ATTACK)]
        hits = [damage(MAGE, HEALER, "h", 11000, 9), damage(MAGE, ROGUE, "d", 400)]
        w, = self.reading(window(MAGE, [90.0, 70.0, 55.0], attack, held=12000, at=48.0, by=ROGUE, by_role="d",
                                 damages=hits, max_hp=22000))["windows"]
        self.assertEqual(w["reading"], "inconclusive: healer")
        self.assertEqual((w["max_hp"], w["nonhealer_damage"], w["by_role"]), (22000, 400, "d"))

    def test_a_member_who_died_mid_hold_is_inconclusive_died_and_left_out(self):
        h1 = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        died = window(ROGUE, [99.0, 60.0], flicker([TANK, MAGE], 1), held=6000, at=0.0, alive=0)
        result = self.reading(h1 + died)
        self.assertEqual([w["reading"] for w in result["windows"]], ["H1", "inconclusive: died"])
        self.assertEqual(result["reading"], "H1")

    def test_a_hold_too_short_to_sample_is_inconclusive_unsampled_and_left_out(self):
        """Review r2's N2: a hold shorter than one 200 ms sample has a release and no window: it is read as its own
        unsampled window, never an error that wastes the run."""
        h1 = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        short = [release(ROGUE, 150, 100.0), damage(ROGUE, 77, "x", 120)]
        result = self.reading(h1 + short + sample(11000))
        self.assertEqual([w["reading"] for w in result["windows"]], ["H1", "inconclusive: unsampled"])
        self.assertEqual(result["reading"], "H1")
        self.assertEqual((result["windows"][1]["enslaved"], result["windows"][1]["held_ms"]), (ROGUE, 150))
        self.assertEqual(result["windows"][1]["damage"], {"77": 120})
        self.assertEqual(result["unseen_holds"], [])

    def test_the_same_member_held_again_at_once_is_a_new_window(self):
        n = len(sample(0))
        first = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))[:-n]  # no free sample before the next hold
        result = self.reading(first + window(MAGE, [95.0, 89.0, 83.0], flicker([TANK, ROGUE], 3)))
        self.assertEqual([w["reading"] for w in result["windows"]], ["H1", "H1"])

    def test_an_end_line_with_no_hold_the_capture_saw_is_listed_not_an_error(self):
        """Review r2's N2: a resisted Enslave still logs mod-leeroy's end line at once. Each whole release pairs with
        the next end line of its own member within the slack; the end lines left unpaired are listed."""
        lines = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        ends = [f"tott_enslave_end player={TANK} ms=200", f"tott_enslave_end player={MAGE} ms=20050"]
        result = self.reading(lines, ends)
        self.assertEqual(result["reading"], "H1")
        self.assertEqual(result["unseen_holds"], [{"player": TANK, "ms": 200}])

    def test_a_window_the_fight_or_the_capture_cut_short_is_left_out(self):
        h1 = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        cut = window(ROGUE, [99.0, 98.0], [act(TANK, "dps assist")], held=400, cut=1)
        result = self.reading(h1 + cut)
        self.assertEqual([w["reading"] for w in result["windows"]], ["H1", "inconclusive: cut"])
        self.assertEqual(result["reading"], "H1")
        early = window(ROGUE, [99.0, 98.0], flicker([TANK, MAGE], 1), held=6000, at=97.0)  # freed early, not at half
        self.assertEqual(self.reading(early)["windows"][0]["reading"], "inconclusive: cut")
        self.assertEqual(self.reading(cut)["reading"], "inconclusive")

    def test_each_release_is_checked_against_mod_leeroy_s_end_line(self):
        lines = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        for ends in ([], [f"tott_enslave_end player={ROGUE} ms=20050"], [f"tott_enslave_end player={MAGE} ms=22000"]):
            with self.subTest(ends=ends):
                result = self.reading(lines, ends)
                self.assertEqual(result["windows"][0]["reading"], "error: cross-check")
                self.assertEqual(result["reading"], "error: cross-check")
        ok = self.reading(lines, ["other server lines", f"tott_enslave_end player={MAGE} ms=20700"])
        self.assertEqual(ok["reading"], "H1")
        wrong = self.reading(lines, [f"tott_enslave_end player={ROGUE} ms=20050"])
        self.assertEqual(wrong["unseen_holds"], [{"player": ROGUE, "ms": 20050}])

    def test_a_window_without_its_release_line_is_an_error(self):
        lines = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3), released=False)
        self.assertEqual(self.reading(lines)["reading"], "error: no release")

    def test_r8_refusing_the_target_is_its_own_reading_with_the_sampled_reasons(self):
        """I1: forced stays 0 while engaged and hostile: R8 refuses the member (range, line of sight, selectable), which
        is not the strategy's wiring (H2)."""
        tick = [f"{NAMES[TANK]} --- AI Tick ---", act(TANK, "dps assist")]
        w, = self.reading(window(MAGE, [99.0, 98.0], tick, forced=False, reasons=dict(los=0)))["windows"]
        self.assertEqual(w["reading"], "R8 refuses the target")
        self.assertEqual(w["refusal"], {"range": 0, "los": 4, "selectable": 0, "none": 0})
        far, = self.reading(window(MAGE, [99.0, 98.0], tick, forced=False, reasons=dict(range=0, sel=0)))["windows"]
        self.assertEqual(far["refusal"], {"range": 4, "los": 0, "selectable": 4, "none": 0})
        unknown, = self.reading(window(MAGE, [99.0, 98.0], tick, forced=False))["windows"]
        self.assertEqual((unknown["reading"], unknown["refusal"]),
                         ("R8 refuses the target", {"range": 0, "los": 0, "selectable": 0, "none": 4}))

    def test_r8_s_results_and_the_multipliers_that_made_it_useless_are_kept(self):
        lines = [act(TANK, tott_diag.ATTACK, "FAILED"), act(ROGUE, tott_diag.ATTACK, "IMPOSSIBLE"),
                 act(ROGUE, tott_diag.ATTACK, "FAILED"),
                 f"{NAMES[TANK]} Multiplier tott forced target made action {tott_diag.ATTACK} useless"]
        w, = self.reading(window(MAGE, [99.0, 98.0], lines))["windows"]
        self.assertEqual(w["r8_results"], {"FAILED": 2, "IMPOSSIBLE": 1})
        self.assertEqual(w["useless"], {"tott forced target": 1})

    def test_the_healer_s_hold_on_the_enslaved_and_the_damage_by_source_are_reported(self):
        hits = [damage(MAGE, ROGUE, "d", 3000, 4), damage(MAGE, HEALER, "h", 800, 2), damage(MAGE, 77, "x", 40)]
        w, = self.reading(window(MAGE, [96.0, 90.0], [], healer_target=MAGE, damages=hits))["windows"]
        self.assertEqual(w["healer_on_enslaved"], 2)
        self.assertEqual(w["damage"], {"Dojodpsd": 3000, "Dojohealb": 800, "77": 40})


class AfterReleaseTest(unittest.TestCase):
    """PM 2026-12-24, registered before the repeat capture: for every release, whether the member is alive 15 s later,
    its lowest health in that time and how much of what it lost was the party's doing. A member who dies in that time
    with any party damage in it: the capture is not accepted. Otherwise the numbers are only printed."""

    def result(self, *windows):
        lines = [line for w in windows for line in w]
        return tott_diag.readings(ROSTER + lines, ends_for(lines))

    def one(self, after, **kw):
        return window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3), after=after, **kw)

    def test_each_release_s_numbers_stand_beside_its_window(self):
        result = self.result(self.one(aftermath(MAGE, low=31.25, lost=4200, party=1800)))
        self.assertEqual(result["reading"], "H1")  # the registered readings do not change
        self.assertIs(result["accepted"], True)
        self.assertEqual(result["windows"][0]["after"], dict(ms=15000, alive=True, low_hp=31.25, lost=4200, party=1800))
        self.assertIn("1 of 1 releases read", result["after"])

    def test_a_death_with_party_damage_is_not_accepted(self):
        for party, accepted in ((9000, False), (1, False), (0, True)):
            with self.subTest(party=party):
                result = self.result(self.one(aftermath(MAGE, ms=3000, alive=0, low=0.0, lost=9000, party=party)))
                self.assertIs(result["accepted"], accepted)
                self.assertIn(f"Dojodpsa died 3000 ms after a release, {party} of the 9000 it lost by the party",
                              result["after"])
        fine = self.one(True)
        later = window(ROGUE, [96.0, 90.0], [], after=aftermath(ROGUE, ms=14999, alive=0, low=0.0, lost=5, party=5))
        self.assertIs(self.result(fine, later)["accepted"], False)

    def test_a_member_dead_as_its_release_is_read_died_of_the_hold_s_damage_too(self):
        """Its killing blow may have landed under the Enslave: the hold's own damage lines tell whose it was. PM
        2026-12-24: a member the party killed was not freed, and it is printed as its own case, never as a death after
        the release."""
        dead = aftermath(MAGE, ms=0, alive=0, low=0.0, lost=0, party=0)
        for role, by, accepted, party in (("d", ROGUE, False, 14000), ("h", HEALER, False, 14000), ("x", 77, True, 0)):
            with self.subTest(role=role):
                hold = window(MAGE, [90.0, 70.0], [], held=9000, at=0.0, alive=0, after=dead,
                              damages=[damage(MAGE, by, role, 14000), damage(MAGE, 78, "x", 500)])
                result = self.result(hold)
                self.assertIs(result["accepted"], accepted)
                self.assertIn(f"Dojodpsa dead as its release was read, {party} of the 14500 damage in its hold by the "
                              "party", result["after"])
                self.assertNotIn("after a release", result["after"])
        # Let go and hit again in one map update: the blow counts to the time after, and is the party's all the same.
        same_tick = aftermath(MAGE, ms=0, alive=0, low=0.0, lost=900, party=900)
        self.assertIs(self.result(self.one(same_tick, alive=0, at=0.0))["accepted"], False)

    def test_the_verdict_and_the_healing_left_out_are_said(self):
        """PM 2026-12-24: the line says that a freed member was not healed, as everyone else was."""
        dead = aftermath(MAGE, ms=3000, alive=0, low=0.0, lost=9000, party=9000)
        for after, verdict in ((True, "accepted"), (dead, "not accepted"), (False, "no verdict"),
                               (aftermath(MAGE, ms=4000), "no verdict")):
            with self.subTest(verdict=verdict):
                told = self.result(self.one(after))["after"]
                self.assertTrue(told.startswith(f"{verdict}: "), told)
                self.assertIn("a freed member is not healed", told)

    def test_a_short_reading_is_listed_and_a_missing_one_never_accepted(self):
        short = self.one(aftermath(MAGE, ms=4000))  # Ghur'sha died, or took the same member again
        result = self.result(short)
        self.assertIs(result["accepted"], None)  # no release was read to its 15 s, or to a death
        self.assertIn("0 of 1 releases read", result["after"])
        self.assertIs(self.result(short, window(ROGUE, [96.0, 90.0], []))["accepted"], True)
        missing = self.result(self.one(True), window(ROGUE, [96.0, 90.0], [], after=False))
        self.assertIs(missing["accepted"], None)
        self.assertEqual(missing["after_missing"], 1)
        self.assertIsNone(missing["windows"][1]["after"])
        cut = self.result(self.one(True), window(ROGUE, [96.0, 90.0], [], cut=1))  # the capture's own end: none due
        self.assertEqual((cut["accepted"], cut["after_missing"]), (True, 0))
        self.assertEqual((self.result(sample(0))["accepted"], self.result(sample(0))["after_missing"]), (None, 0))

    def freed(self, then, **kw):
        return self.result(self.one(True, then=then, **kw))

    def test_a_free_bot_still_on_the_freed_member_after_its_second_tick_is_not_accepted(self):
        """Registered with G7's bar on 2026-12-24 (6): from a bot's second tick after a release, no free bot's current
        target or victim is the freed member. The healer is a free bot too."""
        for bot in (TANK, HEALER, ROGUE):
            for field in ("ctarget", "victim"):
                with self.subTest(bot=NAMES[bot], field=field):
                    result = self.freed(ticks(*NAMES) + look() + look(bot=bot, **{field: MAGE}) * 2)
                    self.assertIs(result["accepted"], False)
                    self.assertIn(f"{NAMES[bot]} on Dojodpsa after its second tick since the release (2 samples)",
                                  result["after"])
                    self.assertEqual(result["windows"][0]["freed_target"]["on"], {NAMES[bot]: 2})

    def test_until_its_second_tick_a_bot_may_still_be_on_it(self):
        """Allowed, and told: many such samples mean that its second tick came late."""
        others = ticks(TANK, HEALER, MAGE)
        for name, then, before in (
                ("no tick yet", look(bot=ROGUE, ctarget=MAGE, victim=MAGE) + ticks(*NAMES) + look(), 1),
                ("one tick", others + ticks(ROGUE, times=1) + look(bot=ROGUE, ctarget=MAGE) * 3 + ticks(ROGUE)
                 + look(), 3)):
            with self.subTest(name=name):
                result = self.freed(then)
                self.assertIs(result["accepted"], True)
                self.assertEqual(result["windows"][0]["freed_target"],
                                 dict(read=["Dojodpsd", "Dojohealb", "Dojotank"], unread=[], on={},
                                      before={"Dojodpsd": before}))

    def test_only_free_bots_count_and_only_until_the_member_s_reading(self):
        """An enslaved bot's target is Ghur'sha's doing, and the 15 s end with the member's own line."""
        held = ticks(*NAMES) + look() + look(bot=ROGUE, enslaved=ROGUE, ctarget=MAGE, victim=MAGE)
        self.assertIs(self.freed(held)["accepted"], True)
        self.assertIs(self.freed(ticks(*NAMES) + look() + look(bot=MAGE, ctarget=MAGE))["accepted"], True)
        self.assertIs(self.result(self.one(True), look(bot=ROGUE, ctarget=MAGE))["accepted"], True)
        again = self.result(self.one(False), window(MAGE, [96.0, 90.0], [], ctarget=MAGE, victim=MAGE))
        self.assertEqual((again["accepted"], again["after_missing"]), (None, 1))  # held again: R8's target, not freed

    def test_a_living_bot_never_read_after_a_release_leaves_no_verdict(self):
        short = ticks(TANK, HEALER) + ticks(ROGUE, times=1)
        for name, then, accepted, unread in (("one tick", short + look(), None, ["Dojodpsd"]),
                                             ("no sample", ticks(*NAMES), None, ["Dojodpsd", "Dojohealb", "Dojotank"]),
                                             ("dead", short + look() + look(dead=(ROGUE,)), True, [])):
            with self.subTest(name=name):
                result = self.freed(then)
                self.assertIs(result["accepted"], accepted)
                self.assertEqual(result["windows"][0]["freed_target"]["unread"], unread)
                self.assertEqual(result["target_missing"], int(accepted is None))
                self.assertEqual("1 without every free bot's target read" in result["after"], accepted is None)
        self.assertIs(self.freed(short + look(bot=TANK, victim=MAGE))["accepted"], False)  # a known miss stays one

    def without(self, bot, lines):
        return [line for line in lines if f" bot={bot} " not in line]

    def test_a_living_bot_the_samples_lose_after_a_release_leaves_no_verdict(self):
        """It is due from the release on, not from its first sample after it (review of #801, I1)."""
        gone = [look(dead=(ROGUE,))]  # its last sample before the hold: dead, and none since
        for name, before, then, accepted, unread in (
                ("one bot has no sample", [], self.without(ROGUE, ticks(*NAMES) + look()), None, ["Dojodpsd"]),
                ("nor a tick", [], self.without(ROGUE, ticks(TANK, HEALER) + look()), None, ["Dojodpsd"]),
                ("none after its second tick", [], ticks(TANK, HEALER) + ticks(ROGUE, times=1) + look() + ticks(ROGUE)
                 + self.without(ROGUE, look()), None, ["Dojodpsd"]),
                ("dead before, and gone", gone, self.without(ROGUE, ticks(*NAMES) + look()), True, []),
                ("dead before, alive again", gone, ticks(TANK, HEALER) + ticks(ROGUE, times=1) + look(), None,
                 ["Dojodpsd"]),
                ("alive again and read", gone, ticks(*NAMES) + look(), True, []),
                ("dies after it", [], self.without(ROGUE, ticks(*NAMES)) + look(dead=(ROGUE,)), True, [])):
            with self.subTest(name=name):
                held = self.one(True, then=then)
                at = next(i for i, line in enumerate(held) if line.startswith("dojo_tott_r8_release "))
                if before:
                    held = self.without(ROGUE, held[:at]) + held[at:]
                result = self.result(*before, held)
                self.assertIs(result["accepted"], accepted)
                self.assertEqual(result["windows"][0]["freed_target"]["unread"], unread)

    def test_a_release_at_the_very_end_of_the_capture_leaves_no_verdict(self):
        """Its own line may still come, or not: with no sample after it nobody's target was read."""
        for name, last in {"no line": window(ROGUE, [96.0, 90.0], [], after=False, then=[]),
                           "its line alone": window(ROGUE, [96.0, 90.0], [], then=[])}.items():
            with self.subTest(name=name):
                result = self.result(self.one(True), last)
                self.assertIs(result["accepted"], None)
                self.assertEqual(result["windows"][1]["freed_target"]["unread"], ["Dojodpsa", "Dojohealb", "Dojotank"])

    def test_each_reading_goes_to_its_own_member_s_release(self):
        """The next Enslave can come before the 15 s are over: the lines cross."""
        first = window(MAGE, [96.0, 90.0], [], after=False)
        second = window(ROGUE, [96.0, 90.0], [], after=False)
        late = [aftermath(MAGE, low=11.0), aftermath(ROGUE, low=22.0)]
        result = self.result(first, second, late)
        self.assertEqual([w["after"]["low_hp"] for w in result["windows"]], [11.0, 22.0])
        again = self.result(first, [aftermath(MAGE, ms=9000, low=33.0)], first, [aftermath(MAGE, low=44.0)])
        self.assertEqual([w["after"]["low_hp"] for w in again["windows"]], [33.0, 44.0])

    def test_a_reading_with_no_release_or_with_impossible_numbers_is_malformed(self):
        for name, lines in {"no release": sample(0) + [aftermath(MAGE)],
                            "another member's": window(MAGE, [96.0, 90.0], [], after=aftermath(ROGUE)),
                            "a second one": window(MAGE, [96.0, 90.0], []) + [aftermath(MAGE)],
                            "more by the party than was lost":
                                window(MAGE, [96.0, 90.0], [], after=aftermath(MAGE, lost=10, party=11))}.items():
            with self.subTest(name=name), self.assertRaises(gates.Malformed):
                self.result(lines)


class LinesGoldenTest(unittest.TestCase):
    """modules/mod-dojo/tests/fixtures/tott_diag_lines.jsonl: the C++ tests format each line byte for byte
    (TestTottDiag.cpp); the readings parse them back into the same fields."""

    def test_every_line_reads_back_as_its_fields(self):
        cases = [json.loads(line) for line in FIXTURE.read_bytes().decode("utf-8").split("\n") if line.strip()]
        self.assertGreaterEqual(len(cases), 33)
        self.assertEqual({case["kind"] for case in cases},
                         {"roster", "party", "bot", "release", "damage", "after", "case"} |
                         {"nz_boss", "nz_party", "nz_add",
                          "nz_pull", "nz_shield_raise", "nz_shield_up", "nz_shield_down", "nz_add_died",
                          "nz_add_despawned", "nz_shock_cast", "nz_shock_kicked", "nz_shock_done", "nz_shock_cut",
                          "nz_shock_failed", "nz_death", "nz_end"})
        for case in cases:
            with self.subTest(line=case["line"]):
                self.assertEqual(tott_diag.parse(case["kind"], case["line"]), case["fields"])


class FakeNative:
    """`dojo tottdiag` as the native capture answers it: logs in, then ends done with its facts."""

    def __init__(self, failure=""):
        self.failure = failure
        self.sent = []
        self.trial = None

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo tottdiag start "):
            self.trial = dict(name=words[3], token=words[4], polls=0)
            return "dojo tottdiag: started"
        if text == "dojo tottdiag status":
            t = self.trial
            t["polls"] += 1
            out = dict(kind="dojo-tottdiag", format=1, stimulus=t["name"], token=t["token"], state="login",
                       failure="", notes=[], lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
            if t["polls"] == 1:
                return "dojo-tottdiag " + json.dumps(out)
            return "dojo-tottdiag " + json.dumps(out | dict(state="done", failure=self.failure, cleanup=True,
                                                             facts=dict(ending="windows", windows=3)))
        return ""


class RunHarness(unittest.TestCase):
    """stim.run's world, MySQL and RA faked; the native answered by FakeNative and its logs by `trace_lines`."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ("build", "data", "logs", "source"):
            (root / name).mkdir(parents=True)
        (root / "build/dojo-configure.json").write_text(json.dumps(dict(offline_acceptance=True)), encoding="utf-8")
        self.root = root
        self.layout = self.make_layout(trace.OVERLAY, traced=True)
        self.running = False
        self.native = FakeNative()
        self.calls = []
        self.trace_lines = [CASE] + ROSTER + window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        patches = dict(
            running=patch.object(stim.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(stim.world, "preflight", return_value={"ok": True}),
            identity=patch.object(stim.mysql, "verify_identity"),
            client=patch.object(stim.mysql, "Client"),
            source=patch.object(basis, "read", return_value=(dict(revisions=dict(source="b"), judge="b"), {})),
            merges=patch.object(basis, "merges", return_value=[]),
            rows=patch.object(basis, "rows", return_value={}),
            accounts=patch.object(stim.offline, "_fixture_accounts"),
            fixture=patch.object(stim.offline, "prepare_fixture", side_effect=self.prepare),
            logs=patch.object(stim.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(stim.presence, "owner_offline", return_value=None),
            start=patch.object(stim.world, "start", side_effect=self.start),
            stop=patch.object(stim.world, "stop", side_effect=self.stop),
            ra=patch.object(stim.world, "ra", side_effect=self.ra),
            sleep=patch.object(stim.time, "sleep"))
        for p in patches.values():
            p.start()
        self.addCleanup(patch.stopall)
        stage_world(self.layout, tott_stim.DUNGEON.slugs, tott_stim.DUNGEON.hits)

    def make_layout(self, overlay, traced):
        values = {"worldserver.conf": {"Logger.playerbots": trace.LOGGER_VALUE},
                  "modules/playerbots.conf": {"Playerbots.LogInGroupOnly": "0"}} if traced else {}
        return SimpleNamespace(rules_overlay=overlay, roots=dict(build=str(self.root / "build"),
                               source=str(self.root / "source"), core=str(self.root / "core")),
                               configs=configs(self.root / "configs", values), data=self.root / "data",
                               logs=self.root / "logs", server=SimpleNamespace(root_cnf="x"))

    def prepare(self, layout, log=print, trace_ok=False):
        self.calls.append(("checkpoint", trace_ok))
        return dict(guild=3), "d" * 64

    def start(self, layout, log=print, trace_ok=False):
        self.calls.append(("start", trace_ok))
        self.running = True

    def stop(self, layout, log=print):
        self.calls.append(("stop",))
        self.running = False

    def keep_logs(self, layout, out, started_at):
        if self.trace_lines is not None:
            Path(out, "Playerbots.log").write_text("\n".join(self.trace_lines) + "\n", encoding="utf-8")
        Path(out, "Server.log").write_text("\n".join(ends_for(self.trace_lines or [])) + "\n", encoding="utf-8")
        return {"Playerbots.log": "x"}

    def ra(self, layout):
        native = self.native

        class Ctx:
            def __enter__(self_inner):
                return native

            def __exit__(self_inner, *exc):
                return False
        return Ctx()


class RunTest(RunHarness):
    def test_the_capture_runs_once_and_reads_its_trace(self):
        report = tott_diag.run(self.layout, log=lambda _: None)
        self.assertTrue(report["ok"], report.get("error"))
        self.assertEqual([t.split()[:4] for t in self.native.sent if " start " in t],
                         [["dojo", "tottdiag", "start", "ghursha"]])
        self.assertEqual(self.calls[0], ("checkpoint", True))  # its saved state first; a boot there may opt in too
        self.assertIn(("start", True), self.calls)  # the one runner that opts in to world.start's trace refusal
        self.assertEqual(list(report["readings"]), ["ghursha"])  # one reading per case, keyed by its name
        self.assertEqual(report["readings"]["ghursha"]["reading"], "H1")
        on_disk = json.loads((Path(report["out"]) / "readings.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk, report["readings"])

    def test_the_saved_report_is_the_one_the_run_returns(self):
        """Codex (#728 at 2a96d4df): run_dungeon wrote report.json before the readings and the instrument's status:
        a roster-only log returned ok=false ("no samples") while the saved report said ok=true, without readings."""
        for lines, ok in ((self.trace_lines, True), (ROSTER, False)):
            with self.subTest(ok=ok):
                self.trace_lines = lines
                report = tott_diag.run(self.layout, log=lambda _: None)
                self.assertEqual(report["ok"], ok, report.get("error"))
                on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(on_disk, json.loads(json.dumps(report)))

    def test_a_missing_trace_no_samples_or_a_bad_line_is_an_error_not_a_reading(self):
        """M2: the instrument failed; a re-run for "inconclusive" would hide it."""
        for lines, why in ((None, "error: no log"), ([CASE] + ROSTER, "error: no samples"),
                           ([CASE] + ROSTER + ["dojo_tott_r8_party ms=x"], "error: malformed"),
                           (ROSTER + window(MAGE, [96.0, 90.0], []), "error: no case line")):
            with self.subTest(why=why):
                self.trace_lines = lines
                report = tott_diag.run(self.layout, log=lambda _: None)
                self.assertEqual(report["readings"]["ghursha"]["reading"], why)
                self.assertFalse(report["ok"])
                self.assertIn("ghursha", report["error"])

    def test_a_capture_that_is_not_accepted_does_not_run_clean(self):
        """PM 2026-12-24: it comes back to the PM, so neither the exit code nor the saved report may say it passed."""
        dead = aftermath(MAGE, ms=3000, alive=0, low=0.0, lost=9000, party=9000)
        short = aftermath(MAGE, ms=4000)  # Ghur'sha died, or took the same member again: nothing says it lived
        for after, then, why in ((dead, None, "not accepted"), (False, None, "without its reading"),
                                 (short, None, "read for less than 15 s"),
                                 (True, ticks(*NAMES) + look(bot=ROGUE, victim=MAGE), "after its second tick"),
                                 (True, ticks(*NAMES), "without every free bot's target read")):
            with self.subTest(why=why):
                self.trace_lines = [CASE] + ROSTER + window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3),
                                                            after=after, then=then)
                report = tott_diag.run(self.layout, log=lambda _: None)
                self.assertEqual(report["readings"]["ghursha"]["reading"], "H1")
                self.assertFalse(report["ok"])
                self.assertIn(why, report["error"])
                on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
                self.assertFalse(on_disk["ok"])

    def test_it_refuses_a_realm_without_its_overlay_or_its_keys(self):
        for overlay, traced in (("dungeon-gate", True), (trace.OVERLAY, False), (None, False)):
            with self.subTest(overlay=overlay, traced=traced), self.assertRaises(LayoutError):
                tott_diag.run(self.make_layout(overlay, traced), log=lambda _: None)
        self.assertEqual(self.calls, [])


class NativeDiagTest(unittest.TestCase):
    """`dojo tottdiag` (DojoTottDiag.cpp), which CI compiles only in its disabled build."""

    def native(self):
        self.assertTrue(NATIVE.exists(), "DojoTottDiag.cpp")
        return NATIVE.read_text(encoding="utf-8")

    def method(self, name):
        found = re.search(rf"^    (?:void|bool) {name}\([^)]*\)\n    \{{\n(.*?)^    \}}$", self.native(), re.M | re.S)
        self.assertIsNotNone(found, f"one {name} in DojoTottDiag.cpp")
        return found.group(1)

    def test_the_loader_runs_it_and_it_answers_the_runner_s_words(self):
        loader = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "DojoTottDiag.h"', loader)
        self.assertIn("AddSC_dojo_tott_diag();", loader)
        text = self.native()
        self.assertEqual(text.count("void AddSC_dojo_tott_diag()"), 3)  # the capture, and the disabled builds'
        for word in ('{ "tottdiag", commands }', '"dojo tottdiag: "', '"dojo-tottdiag "',
                     '{ "kind", "dojo-tottdiag" }'):
            self.assertIn(word, text)

    def test_the_hold_writes_health_and_never_touches_the_enslaved_member(self):
        """PM's condition: the full-health hold sets health directly, never through a spell, a heal or anything that
        makes threat or a combat event, and leaves the member under 76207 alone."""
        hold = self.method("Hold")
        self.assertIn("S::HoldsWhole(", hold)
        self.assertIn("HasAura(T::Id::Enslave)", hold)
        self.assertIn("IsCharmed()", hold)
        self.assertLess(hold.index("S::HoldsWhole("), hold.index("SetHealth("))
        for word in ("CastSpell", "CastCustomSpell", "HealBySpell", "DealHeal", "ModifyHealth", "AddThreat",
                     "EngageWithTarget", "SetInCombatWith", "AttackStart", "DealDamage", "SetFullHealth", "Energize"):
            self.assertNotIn(word, hold)
        self.assertIn("Hold(map);", self.method("Watch"))

    def test_each_case_opens_with_its_line_before_its_roster(self):
        """Both cases may share one boot and one Playerbots.log: the readings split it at each case's first line."""
        party = self.method("Party")
        self.assertIn('LOG_INFO("playerbots", "{}", S::CaseLine(start.kind, start.held));', party)
        self.assertLess(party.index("S::CaseLine("), party.index("S::RosterLine("))

    def test_the_fixture_is_a_gm_only_for_the_fight(self):
        """M4: GM comes off on map 0, after the fight; Cleanup runs while Ghur'sha still fights."""
        self.assertIn("SetGameMaster(true)", self.method("Party"))
        cleanup = self.method("Cleanup")
        self.assertNotIn("SetGameMaster(false)", cleanup)
        self.assertIn("RemoveAurasDueToSpell(S::EnslaveBuff)", cleanup)
        home = self.method("Home")
        self.assertIn("SetGameMaster(false)", home)
        self.assertLess(home.index("SetGameMaster(false)"), home.index("Release();"))
        self.assertIn("IsGameMaster()", self.method("Login"))  # a GM fixture at the start is unclean

    def test_a_gm_fixture_after_relogin_fails_the_run(self):
        self.assertIn('"fixture_gm_left"', self.method("Relogin"))

    def test_a_release_is_read_before_the_hold_heals_anyone(self):
        """C1: Ghur'sha frees the member in the map update before the world script runs, and the hold would heal it
        whole before the sampler saw it: the release line reads its health first."""
        watch = self.method("Watch")
        self.assertLess(watch.index("Released(map, since);"), watch.index("After(map, since);"))
        self.assertLess(watch.index("After(map, since);"), watch.index("Hold(map);"))
        self.assertIn("Cut(since);", watch)
        released, write = self.method("Released"), self.method("WriteRelease")
        self.assertIn("clock.Tick(", released)
        for word in ("GetHealthPct()", "GetMaxHealth()", "S::ReleaseLine(", "S::DamageLine(", "tally.CrossedBy()",
                     "tally.Reset()"):
            self.assertIn(word, write)
        for body in (released, write):
            for word in ("SetHealth", "CastSpell", "ModifyHealth"):
                self.assertNotIn(word, body)

    def test_a_freed_member_is_left_alone_and_read_for_its_15_s(self):
        """The hold would heal it whole on the tick it goes free, and nobody could die of what a real party still does
        to it. The capture's end waits for the reading."""
        self.assertIn("after.Watches(RawOf(bot))", self.method("Hold"))
        self.assertIn("after.Open()", self.method("Watch"))
        released = self.method("Released")
        self.assertLess(released.index("WriteRelease("), released.index("after.Freed("))
        self.assertLess(released.index("after.Freed("), released.index("after.Held("))
        self.assertIn("after.Cut(since)", self.method("Cut"))
        body = self.method("After")
        for word in ("after.See(", "IsAlive()", "GetHealthPct()"):
            self.assertIn(word, body)
        for word in ("SetHealth", "CastSpell", "ModifyHealth", "RemoveAura"):
            self.assertNotIn(word, body)
        for name in ("Released", "Cut", "After", "Hold", "Watch", "OnDamage"):  # the hook may run on another thread
            with self.subTest(name=name):
                self.assertIn("std::lock_guard<std::mutex>", self.method(name))
        self.assertIn("after = S::AfterWatch();", self.native())  # each start its own

    def test_the_damage_hook_counts_a_freed_member_s_hits_apart(self):
        body = self.method("OnDamage")
        self.assertLess(body.index("if (!active)"), body.index("after.Hit("))
        self.assertRegex(body, r"S::Counts\(watching, sameInstance, ours, !enslaved\)")
        self.assertRegex(body, r"after\.Hit\(RawOf\(member\), fromParty, damage, member->GetHealth\(\), "
                               r"member->GetMaxHealth\(\)\);")

    def test_the_damage_hook_counts_only_the_capture_s_held_member(self):
        """I3: the hook is inert unless the capture watches, in its own instance, a party member under 76207: the pure
        S::Counts gate (its truth table in TestTottDiag.cpp) comes before anything it records."""
        body = self.method("OnDamage")
        self.assertLess(body.index("if (!active)"), body.index("S::Counts("))
        self.assertLess(body.index("S::Counts("), body.index("tally.Hit("))
        for word in ("GetMapId() == L::MapId", "GetInstanceId() == instance", 'state == "watch"',
                     "HasAura(T::Id::Enslave)"):
            self.assertIn(word, body)
        text = self.native()
        self.assertIn("UNITHOOK_ON_DAMAGE", text)
        self.assertIn("new EnslavedDamage();", text)

    def test_the_sampler_changes_nothing(self):
        """M8: every value it logs is a read."""
        body = self.method("Sample")
        for word in ("->Set(", "SetTarget", "SetSelection", "Attack(", "AttackStart", "AttackStop", "ChangeEngine",
                     "ResetStrategies", "SetHealth", "CastSpell", "RemoveAura", "AddAura"):
            self.assertNotIn(word, body)

    def test_the_sampler_reads_r8_s_reasons_to_refuse_the_member(self):
        """I1: R8's EnslavedMember and Attackable checks, read the way they read them (patch 0094)."""
        body = self.method("Sample")
        for word in ("IsWithinDistInMap(enslaved, S::TargetRangeYards)", "IsWithinLOSInMap(enslaved)",
                     "HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE)"):
            self.assertIn(word, body)

    def test_the_sampler_reads_r8_s_own_values_into_the_bots_log(self):
        body = self.method("Sample")
        for word in ("TottForcedTarget(", "TottEngaged(", '"current target"', "S::BotLine(", "S::PartyLine(",
                     'LOG_INFO("playerbots"'):
            self.assertIn(word, body)

    def test_erunak_s_blow_is_s3_s_with_the_tank_as_attacker(self):
        self.assertIn("Unit::DealDamage(tank, erunak, erunak->GetHealth());", self.method("Pull"))


class CliTest(unittest.TestCase):
    def test_realm_tott_diag_runs_the_capture_and_exits_on_its_run(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            report = {"ok": ok, "out": "x", "readings": {"ghursha": {"reading": "H1", "windows": []}}}
            with self.subTest(ok=ok), patch.object(tott_diag, "run", return_value=report) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tott-diag", "ghursha"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(tott_diag, "run", side_effect=LayoutError("no overlay")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tott-diag", "ghursha"]), 1)

    def test_every_shape_the_readings_take_prints_and_exits_on_the_run(self):
        """Each window reading classify can give, each overall reading and each result run writes, through main(): the
        printout reads only keys every shape carries. Review r2's N2 gave a hold too short to sample no from_ms or
        to_ms."""
        import contextlib
        import io
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = str(synthetic.write())
        attack = [act(ROGUE, "tott attack forced target")]
        tick = [f"{NAMES[TANK]} --- AI Tick ---", act(TANK, "dps assist")]
        h1 = window(MAGE, [96.0, 90.0, 84.0], flicker([TANK, ROGUE], 3))
        windows = {
            "H1": h1,
            "H2": window(MAGE, [99.0, 98.0], tick),
            "H3": window(MAGE, [99.0, 98.0], tick, hostile=0),
            "R8 works": window(MAGE, [80.0, 60.0], attack, held=12000, at=49.0,
                               damages=[damage(MAGE, ROGUE, "d", 10000)]),
            "inconclusive: healer": window(MAGE, [80.0, 60.0], attack, held=12000, at=49.0,
                                           damages=[damage(MAGE, HEALER, "h", 10000)]),
            "inconclusive: other damage": window(MAGE, [90.0, 60.0], attack, held=9000, at=50.0,
                                                 damages=[damage(MAGE, TANK, "t", 3000)]),
            "inconclusive: level": window(MAGE, [99.0, 97.0, 95.0, 93.0], attack, ctarget=MAGE, victim=MAGE),
            "unexplained": window(MAGE, [96.0, 90.0], attack),
            "H4": window(MAGE, [96.0, 90.0], [], engaged=0),
            "R8 refuses the target": window(MAGE, [96.0, 90.0], [], forced=False),
            "inconclusive: party": window(MAGE, [96.0, 90.0], [], dead=(TANK,)),
            "inconclusive: cut": window(MAGE, [96.0, 90.0], [], cut=1),
            "inconclusive: died": window(MAGE, [96.0, 90.0], [], held=12000, at=0.0, alive=0),
            "inconclusive: unsampled": sample(9800) + [release(MAGE, 150, 49.0)] + sample(10000),
            "error: no release": window(MAGE, [96.0, 90.0], [], released=False),
            "not accepted": h1[:-6] + [aftermath(MAGE, ms=3000, alive=0, low=0.0, lost=9000, party=9000)] + sample(9),
            "inconclusive": sample(0) + sample(200),  # the run's own: no window
            "mixed": h1 + window(ROGUE, [99.0, 98.0], [act(TANK, "dps assist")], engaged=0),
        }
        shapes = {name: tott_diag.readings(ROSTER + lines, ends_for(lines)) for name, lines in windows.items()}
        shapes["error: cross-check"] = tott_diag.readings(ROSTER + window(MAGE, [96.0, 90.0], []), [])
        # run's own results when the instrument failed (tott_diag.run): no log, a bad line, an unreadable file,
        # no samples.
        shapes["error: no log"] = dict(reading="error: no log", windows=[])
        shapes["error: malformed"] = dict(reading="error: malformed", error="Malformed: x", windows=[])
        shapes["error: unreadable"] = dict(reading="error: unreadable", error="OSError: x", windows=[])
        shapes["error: no samples"] = dict(tott_diag.readings(ROSTER, []), reading="error: no samples")
        for name, found in shapes.items():
            with self.subTest(shape=name):
                named = [found["reading"]] + [w["reading"] for w in found["windows"]]
                self.assertIn(name, named + ["not accepted"] * (found.get("accepted") is False))
                ok = not found["reading"].startswith("error")
                report = {"ok": ok, "out": "x", "readings": {"ghursha": found}}
                printed = io.StringIO()
                with patch.object(tott_diag, "run", return_value=report), contextlib.redirect_stdout(printed):
                    code = entry.main(["realm", "--layout", layout_path, "tott-diag", "ghursha"])
                self.assertEqual(code, 0 if ok else 1)
                self.assertIn(f"reading: {found['reading']}", printed.getvalue())
                if "after" in found:
                    self.assertIn(f"after a release: {found['after']}", printed.getvalue())
                for w in found["windows"]:
                    self.assertIn(f"enslaved {w['enslaved']}: {w['reading']}", printed.getvalue())
                    if a := w.get("after"):
                        state = "alive" if a["alive"] else "dead"
                        self.assertIn(f"{a['ms']} ms on: {state}, lowest {a['low_hp']:.2f}%, lost {a['lost']}, "
                                      f"{a['party']} of it by the party", printed.getvalue())


if __name__ == "__main__":
    unittest.main()
