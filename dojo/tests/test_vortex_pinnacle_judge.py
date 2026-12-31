"""The Vortex Pinnacle gate's judge (realm/vortex_pinnacle.py): the bars registered on 2026-12-24
(vortex-pinnacle-plan.md "Dojo gate", with its addendum entries 1-12), read as task9-prereg.md pins them. No data is
never a pass, and a known fail beats no data."""

import json
import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import gates
from leeroy_dojo.realm import vortex_pinnacle as vp

ROOT = Path(__file__).resolve().parents[2]
ITEMS = ROOT / "modules" / "mod-leeroy" / "tools" / "level90_items" / "vortex_pinnacle.json"

BOSSES = ("ertan", "altairus", "asaad")
PARTY = (101, 102, 103, 104, 105)  # low guids


# -- the stimuli (S1-S5, S7-S10) ---------------------------------------------------------------------------------------

def stim(name, **fields):
    return f"dojo_vp_stim name={name} " + " ".join(f"{k}={v}" for k, v in fields.items())


def step(name, which, result="ok"):
    return f"dojo_vp_step name={name} step={which} result={result}"


def slip(trigger, guid, verdict="live"):
    return f"vp_slipstream trigger={trigger} guid={guid} verdict={verdict}"


def fallback(guid, trigger=30005, reason="stuck"):
    """dungeon-clear's line for a member TeleportParty moved (Task 7's contract)."""
    return f"[DC:Tank] VortexPinnacle \u2014 hook 90 fallback: trigger={trigger} guid={guid} reason={reason}"


def wipe(boss, **over):
    """S1 (Ertan), S2 (Altairus) and S3 (Asaad, inside a Supremacy of the Storm)."""
    base = {"boss": boss, "by": "blow", "into_ms": 26000, "in_supremacy": 1 if boss == "asaad" else "na",
            "supremacy_hits": 3 if boss == "asaad" else "na", "back_ms": 21000, "back_dist": "1.50",
            "attackable": 1, "forced": 0, "killed": 1, "summon_alive_before_max": 0, "alive_max": 1}
    return stim("wipe", **(base | over))


def left(boss, into_ms, **over):
    """The wipe line of a boss who left his fight before anybody died: nobody made the wipe, and he was never home."""
    asaad = {"in_supremacy": 0, "supremacy_hits": 0} if boss == "asaad" else {}
    return wipe(boss, **({"by": "na", "into_ms": into_ms, "back_ms": "na", "back_dist": "na", "attackable": 0,
                          "killed": 0, "alive_max": 0} | asaad | over))


def end(boss, number=1, result="kill"):
    """The observer's line at a pull's end; nobody sampled an unknown one."""
    seen = "hp_pct=na alive=na" if result == "unknown" else "hp_pct=0.50 alive=5"
    return f"dojo_vp_end boss={boss} pull={number} result={result} ms=26000 {seen}"


def pull(boss, number=1, result="kill"):
    """One pull of a stimulus: the instance's two lines and the observer's."""
    return [enc(boss, "engage"), enc(boss, "done" if result == "kill" else "wipe", 26000), end(boss, number, result)]


# The bosses each stimulus pulls in its own span, in order, the clears before a boss left out; S5's pulls are its prep's
PULLS = {"wipe": [(b, n, r) for b in BOSSES for n, r in ((1, "wipe"), (2, "kill"))],
         "quickkill": [(b, 1, "kill") for b in BOSSES], "restart-prep": [("ertan", 1, "kill")],
         "box": [("ertan", 1, "kill"), ("altairus", 1, "kill")], "gale": [("ertan", 1, "kill")],
         "followers": [("ertan", 1, "kill")], "reentry": [("asaad", 1, "wipe"), ("asaad", 2, "kill")]}


def pulls(name):
    return [line for one in PULLS.get(name, ()) for line in pull(*one)]


HELD = {"ertan": "86292", "altairus": "88282,88350", "asaad": "87474"}


def quickkill(boss, **over):
    return stim("quickkill", **({"boss": boss, "kill_ms": 21000, "forced": 0, "held": HELD[boss],
                                   "auras_left": ""} | over))


def restart(point, **over):
    """S5: after Ertan's done the leg to B (30004), with a bot left on C, whose leg is shut; after Altairus's the leg
    to C (30005)."""
    first = point == "ertan"
    base = {"point": point, "trigger": 30004 if first else 30005, "landed": "b" if first else "c", "dist": "0.80",
            "misplaced": int(first), "relocated": int(first), "relocated_dist": "0.60" if first else "na",
            "trash_dead": 20, "trash_alive": 6, "trash_up": 0, "late_dead": 1, "late_due": 0}
    return stim("restart", **(base | over))


def followers(**over):
    return stim("followers", **({"members": 4, "box_bots": 2, "first_ports": 0, "first_moves": 0, "on_b": 4,
                                 "last_ms": 9000} | over))


def gale(spot=1, **over):
    return stim("gale", **({"spot": spot, "phase": "strong", "hit": 1, "over_void": 1, "caught_ms": 3000,
                            "island": "b", "dist": "0.40"} | over))


def reentry(**over):
    return stim("reentry", **({"members": 5, "on_c": 5, "killed": 1, "manual": 0} | over))


def back_in(trigger=30008, guids=PARTY, verdict="live"):
    return [slip(trigger, guid, verdict) for guid in guids]


def box(trigger, path, vias=("box",), by=None, lands=None, **over):
    """One placement's lines: what the instance said (a vp_catch line for each of `vias`, about member `by`), then the
    stimulus's own. The client's trigger is forged for the fixture, 9, and the poll catches a bot, 101."""
    client = path == "client"
    row = {"trigger": trigger, "path": path, "guid": 9 if client else 101, "in_box": 1, "handled": int(client),
           "live": 1, "in_call": 1 if client else "na", "caught_ms": 0 if client else 900,
           "void_ms": 0 if client else 400, "island": {6477: "a", 6652: "b", 6663: "c"}[trigger], "dist": "0.40"} | over
    if row["island"] == "na":
        vias = ()
    return [catch(by or row["guid"], lands or row["island"], via) for via in vias] + [stim("box", **row)]


BOXES = [(t, p) for t in (6477, 6652, 6663) for p in ("client", "poll")]


def own_lines():
    """What each stimulus and the instance write in a clean run, the pulls' lines left out."""
    return {"wipe": [wipe(b) for b in BOSSES], "quickkill": [quickkill(b) for b in BOSSES],
            "restart": [slip(30004, 9), restart("ertan"), slip(30005, 9), restart("altairus")], "restart-prep": [],
            "box": [line for t, p in BOXES for line in box(t, p)], "gale": [gale()],
            "reentry": [step("reentry", "wipe"), *back_in(), reentry()], "reentry-dc": ["[DC:Tank] queued"],
            "followers": [slip(30004, 9, "blocked"), followers()]}


def clean(**over):
    """Clean stimuli, each with its pulls' lines; over: a stimulus -> its own lines instead."""
    return {name: pulls(name) + list(lines) for name, lines in (own_lines() | over).items()}


def verdicts(stimuli):
    return {g.name: g.verdict for g in vp.stimulus_gates(stimuli)}


class StimulusGatesTest(unittest.TestCase):
    def test_clean_lines_pass_every_stimulus_gate_in_order(self):
        self.assertEqual(vp.STIM_GATES, ("G8", "G9", "G11", "C2", "C3", "C4", "C9"))
        self.assertEqual([(g.name, g.verdict) for g in vp.stimulus_gates(clean())],
                         [(name, "pass") for name in vp.STIM_GATES])

    def test_no_lines_at_all_is_no_data_never_a_pass(self):
        self.assertEqual(verdicts({}), {name: "no data" for name in vp.STIM_GATES})

    def test_a_clean_line_judged_alone_fails_nothing(self):
        """The sets judge each line of a sound stimulus run alone, too: what is missing then is no data."""
        for name, lines in clean().items():
            for line in lines:
                with self.subTest(stimulus=name, line=line):
                    self.assertNotIn("fail", verdicts({name: [line]}).values())

    def test_a_malformed_line_or_another_stimulus_s_is_no_data_for_its_gate(self):
        self.assertEqual(verdicts(clean(followers=[followers(on_b="x")]))["C9"], "no data")
        self.assertEqual(verdicts(clean(gale=[followers()]))["C3"], "no data")

    def test_verdicts_carry_no_line_text_and_no_name(self):
        for g in vp.stimulus_gates(clean(wipe=[wipe("ertan", back_ms=99999)], **{"reentry-dc": [fallback(101)]})):
            self.assertNotIn("dojo_vp_", g.detail)
            self.assertNotIn("Tank", g.detail)


class StimStepTest(unittest.TestCase):
    """R11: a step that never completes names itself; its gate is no data unless another part of it fails."""

    def g8(self, *lines):
        return {g.name: g for g in vp.stimulus_gates(clean(wipe=lines))}["G8"]

    def test_a_timed_out_step_is_named_and_leaves_its_gate_no_data(self):
        got = self.g8(step("wipe", "pull", "timeout"), *clean()["wipe"])
        self.assertEqual(got.verdict, "no data")
        self.assertIn("pull", got.detail)

    def test_ok_steps_change_nothing_and_a_known_fail_stands(self):
        self.assertEqual(self.g8(step("wipe", "pull"), *clean()["wipe"]).verdict, "pass")
        self.assertEqual(self.g8(step("wipe", "kill", "timeout"), wipe("ertan", alive_max=2), wipe("altairus"),
                                 wipe("asaad")).verdict, "fail")

    def test_a_step_line_of_another_stimulus_is_no_data(self):
        self.assertEqual(self.g8(step("gale", "pull"), *clean()["wipe"]).verdict, "no data")


class G8Test(unittest.TestCase):
    """S1-S3: the boss home within 40 s and 5 yd, attackable, then a kill; never two alive copies for 60 s. S3 counts
    only at least 20 s in and inside a Supremacy of the Storm."""

    def g8(self, **over):
        """over: a boss -> its wipe line's own fields, or None to leave the line out."""
        lines = [wipe(b, **(over.get(b) or {})) for b in BOSSES if over.get(b, {}) is not None]
        return verdicts(clean(wipe=lines))["G8"]

    def test_each_reading_at_its_edge(self):
        for boss in BOSSES:
            for good, bad in ((dict(back_ms=40000), dict(back_ms=40001)),
                              (dict(back_dist="5.00"), dict(back_dist="5.01")),
                              (dict(attackable=1), dict(attackable=0)), (dict(killed=1), dict(killed=0)),
                              (dict(summon_alive_before_max=0), dict(summon_alive_before_max=1)),
                              (dict(alive_max=1), dict(alive_max=2)),
                              (dict(alive_max=1), dict(alive_max=0))):
                with self.subTest(boss=boss, bad=bad):
                    self.assertEqual(self.g8(**{boss: good}), "pass")
                    self.assertEqual(self.g8(**{boss: bad}), "fail")

    def test_all_three_wipes_are_needed_and_a_known_fail_beats_a_missing_one(self):
        for boss in BOSSES:
            self.assertEqual(self.g8(**{boss: None}), "no data", boss)
        self.assertEqual(self.g8(ertan=None, asaad=dict(killed=0)), "fail")

    def test_s3_is_a_wipe_20_s_in_inside_a_supremacy(self):
        self.assertEqual(self.g8(asaad=dict(into_ms=20000)), "pass")
        self.assertEqual(self.g8(asaad=dict(into_ms=19999)), "no data")
        self.assertEqual(self.g8(asaad=dict(in_supremacy=0)), "no data")
        self.assertEqual(self.g8(asaad=dict(in_supremacy=0, alive_max=2)), "no data")
        self.assertEqual(self.g8(ertan=dict(into_ms=3000)), "pass")  # S1 and S2 have no such rule

    def test_s3_s_supremacy_hits_somebody(self):
        """G7 counts that nobody is hit; only here must 87553 land."""
        self.assertEqual(self.g8(asaad=dict(supremacy_hits=1)), "pass")
        self.assertEqual(self.g8(asaad=dict(supremacy_hits=0)), "no data")
        self.assertEqual(self.g8(asaad=dict(supremacy_hits="na")), "no data")
        self.assertEqual(self.g8(ertan=dict(supremacy_hits=0)), "no data")

    def test_an_s3_wipe_whose_supremacy_hit_nobody_still_fails_its_bar(self):
        """R7: a floor gates only a pass."""
        for over in (dict(alive_max=2), dict(alive_max=0), dict(summon_alive_before_max=1), dict(killed=0),
                     dict(attackable=0), dict(back_ms=40001), dict(back_dist="na")):
            with self.subTest(over=over):
                self.assertEqual(self.g8(asaad=dict(supremacy_hits=0) | over), "fail")

    def test_one_s3_wipe_that_hit_somebody_is_enough(self):
        lines = [wipe("ertan"), wipe("altairus"), wipe("asaad"), wipe("asaad", supremacy_hits=0)]
        self.assertEqual(verdicts(clean(wipe=lines))["G8"], "pass")
        lines[-1] = wipe("asaad", supremacy_hits=0, alive_max=2)
        self.assertEqual(verdicts(clean(wipe=lines))["G8"], "fail")

    def test_a_boss_that_never_comes_home_fails_never_no_data(self):
        """Rule B: what never happened is written na, and na fails."""
        for boss in BOSSES:
            self.assertEqual(self.g8(**{boss: dict(back_ms="na", back_dist="na", attackable=0, killed=0)}), "fail")
            self.assertEqual(self.g8(**{boss: dict(back_ms="na")}), "fail")
            self.assertEqual(self.g8(**{boss: dict(back_dist="na")}), "fail")

    def test_a_forced_pull_is_printed_and_judges_nothing(self):
        """Rule G."""
        got = {g.name: g for g in vp.stimulus_gates(clean(
            wipe=[wipe("ertan"), wipe("altairus", forced=1), wipe("asaad")],
            quickkill=[quickkill("ertan", forced=1), quickkill("altairus"), quickkill("asaad", forced=1)]))}
        self.assertEqual((got["G8"].verdict, got["G9"].verdict), ("pass", "pass"))
        self.assertIn("forced pulls: altairus", got["G8"].detail)
        self.assertIn("forced pulls: ertan, asaad", got["G9"].detail)

    def test_the_supremacy_is_read_at_asaad_only(self):
        self.assertEqual(self.g8(ertan=dict(in_supremacy=0)), "no data")
        self.assertEqual(self.g8(asaad=dict(in_supremacy="na")), "no data")


    def test_asaad_s_own_fault_fails_whatever_wipe_it_was(self):
        """A boss who leaves, fights unseen by his instance or can't be killed is at fault himself: S1 and S2 fail by
        such a line, and so does S3, before anybody asks for 20 s and a Supremacy."""
        for case, line in (("he leaves at 8 s", left("asaad", 8000)),
                           ("he leaves at 25 s, outside a Supremacy", left("asaad", 25000)),
                           ("he fights unseen", left("asaad", 0)),
                           ("never home after a wipe at 8 s", wipe("asaad", into_ms=8000, back_ms="na")),
                           ("not killed after a wipe at 8 s", wipe("asaad", into_ms=8000, killed=0))):
            with self.subTest(case=case):
                self.assertEqual(verdicts(clean(wipe=[wipe("ertan"), wipe("altairus"), line]))["G8"], "fail")
                self.assertEqual(verdicts(clean(wipe=[*own_lines()["wipe"], line]))["G8"], "fail")

    def test_an_early_wipe_of_asaad_s_that_ends_well_stays_no_data(self):
        for over in ({}, dict(by="boss"), dict(back_ms=40001), dict(attackable=0)):
            with self.subTest(over=over):
                self.assertEqual(self.g8(asaad=dict(into_ms=8000, in_supremacy=0, supremacy_hits=0) | over), "no data")

    def test_who_made_the_wipe_is_printed_and_judges_nothing(self):
        got = {g.name: g for g in vp.stimulus_gates(clean(
            wipe=[wipe("ertan"), wipe("altairus", by="boss"), wipe("asaad", by="na")]))}["G8"]
        self.assertEqual(got.verdict, "pass")
        self.assertIn("wiped by: ertan blow, altairus boss, asaad na", got.detail)

    def test_a_wipe_line_must_say_who_made_it(self):
        self.assertEqual(self.g8(altairus=dict(by="trash")), "no data")
        lines = [line.replace(" by=blow", "") for line in own_lines()["wipe"]]
        self.assertEqual(verdicts(clean(wipe=lines))["G8"], "no data")


class StimPullsTest(unittest.TestCase):
    """A pull without its end line is unknown, never a pass. In a stimulus's lines each engage is paired with the next
    end line of its own boss, before he is pulled again; they are never counted."""
    GATES = {"wipe": "G8", "quickkill": "G9", "restart-prep": "G11", "box": "C2", "gale": "C3", "reentry": "C4",
             "followers": "C9"}

    def judged(self, name, lines, **own):
        """The stimulus's gate with these lines for its pulls, before its own."""
        stimuli = clean(**own)
        stimuli[name] = [*lines, *(own_lines() | own)[name]]
        return {g.name: g for g in vp.stimulus_gates(stimuli)}[self.GATES[name]]

    def test_an_engage_without_an_end_line(self):
        for name in self.GATES:
            for i, line in enumerate(pulls(name)):
                if not line.startswith("dojo_vp_end"):
                    continue
                with self.subTest(name=name, line=i):
                    got = self.judged(name, pulls(name)[:i] + pulls(name)[i + 1:])
                    self.assertEqual(got.verdict, "no data")
                    self.assertIn("has no end line", got.detail)

    def test_an_end_line_of_another_boss(self):
        for name in self.GATES:
            boss, number, result = PULLS[name][-1]
            other = BOSSES[BOSSES.index(boss) - 1]
            with self.subTest(name=name):
                got = self.judged(name, [*pulls(name)[:-1], end(other, number, result)])
                self.assertEqual(got.verdict, "no data")
                self.assertIn(f"{boss}'s pull {number} has no end line", got.detail)

    def test_pull_reset_pull_again_in_one_span(self):
        first, second = pull("ertan", 1, "reset"), pull("ertan", 2)
        self.assertEqual(self.judged("followers", first + second).verdict, "pass")
        for lines, number in ((first[:-1] + second, 1), (first + second[:-1], 2)):
            with self.subTest(missing=number):
                got = self.judged("followers", lines)
                self.assertEqual(got.verdict, "no data")
                self.assertIn(f"ertan's pull {number} has no end line", got.detail)

    def test_the_lines_are_paired_in_their_order_never_counted(self):
        first, second = pull("ertan", 1, "reset"), pull("ertan", 2)
        got = self.judged("followers", [*first[:-1], *second[:-1], first[-1], second[-1]])
        self.assertEqual(got.verdict, "no data")
        self.assertIn("ertan's pull 1 has no end line", got.detail)

    def test_an_end_line_without_a_pull_before_it(self):
        """Its engage is lost, and with it whatever else that pull wrote."""
        for lines in (pull("ertan") + [end("ertan", 2)], [end("ertan")] + pull("ertan")):
            got = self.judged("followers", lines)
            self.assertEqual(got.verdict, "no data")
            self.assertIn("an end line of ertan's without a pull", got.detail)

    def test_an_end_line_s_own_number_tells_of_a_pull_lost_whole(self):
        """A boss's pulls are numbered from 1 in each instance, and one stimulus's lines may be several instances'."""
        lines = pulls("wipe")
        for lost, said in ((lines[3:], "ertan's pull 2 comes after none"),
                           (pull("ertan") + pull("ertan", 3), "ertan's pull 3 comes after pull 1")):
            with self.subTest(said=said):
                got = self.judged("wipe", lost)
                self.assertEqual(got.verdict, "no data")
                self.assertIn(said, got.detail)
        self.assertEqual(self.judged("wipe", lines + pull("ertan") + lines).verdict, "pass")

    def test_a_pull_open_in_the_restart_s_own_lines(self):
        restarts = own_lines()["restart"]
        got = {g.name: g for g in vp.stimulus_gates(clean(restart=[*pull("altairus")[:-1], *restarts]))}["G11"]
        self.assertEqual(got.verdict, "no data")
        self.assertIn("restart: altairus's pull 1 has no end line", got.detail)

    def test_two_bosses_pulls_may_overlap(self):
        a, b = pull("ertan"), pull("altairus")
        self.assertEqual(self.judged("box", [a[0], b[0], a[1], b[1], b[2], a[2]]).verdict, "pass")

    def test_an_end_line_that_says_unknown_says_nothing(self):
        for name in self.GATES:
            with self.subTest(name=name):
                boss, number, result = PULLS[name][-1]
                got = self.judged(name, [*pulls(name)[:-1], end(boss, number, "unknown")])
                self.assertEqual(got.verdict, "no data")
                self.assertIn(f"the end line of {boss}'s pull {number} says unknown", got.detail)
        for result in ("wipe", "reset", "lost"):
            self.assertEqual(self.judged("followers", pull("ertan", 1, result)).verdict, "pass", result)

    def test_a_stimulus_without_any_pull_shows_nothing(self):
        """Every one of them pulls a boss, S5 in its prep: no line of a pull is a log without its words."""
        for name in self.GATES:
            with self.subTest(name=name):
                got = self.judged(name, [])
                self.assertEqual(got.verdict, "no data")
                self.assertIn("no pull", got.detail)

    def test_a_line_out_of_the_contract_is_no_data(self):
        good = pull("ertan")
        for bad in (end("ertan").replace("result=kill", "result=won"), end("ertan").replace(" alive=5", ""),
                    end("ertan").replace("hp_pct=0.50", "hp_pct=x"), end("ertan").replace("pull=1", "pull=0"),
                    end("ertan").replace("boss=ertan", "boss=slabhide")):
            with self.subTest(bad=bad):
                self.assertEqual(self.judged("followers", [*good[:-1], bad]).verdict, "no data")
        self.assertEqual(self.judged("followers", [good[0].replace("alive=5", "alive=x"), *good]).verdict, "no data")

    def test_a_known_fail_stands_beside_a_pull_without_its_end(self):
        for name, own in (("wipe", [wipe("ertan", alive_max=2)]), ("quickkill", [quickkill("ertan", auras_left=86292)]),
                          ("box", box(6477, "poll", caught_ms=9000)), ("gale", [gale(island="a")]),
                          ("reentry", [step("reentry", "wipe"), *back_in(), reentry(killed=0)]),
                          ("followers", [slip(30004, 9, "blocked"), followers(on_b=2)])):
            with self.subTest(name=name):
                self.assertEqual(self.judged(name, pulls(name)[:-1], **{name: own}).verdict, "fail")
        restarts = [slip(30004, 9), restart("ertan", trash_up=1), slip(30005, 9), restart("altairus")]
        self.assertEqual(self.judged("restart-prep", pulls("restart-prep")[:-1], restart=restarts).verdict, "fail")


class PrintedOnlyTest(unittest.TestCase):
    """Review of #879, I2: a field that is printed and never judged is read on its own. One that can't be read takes a
    pass away, and hides nothing that its line fails."""
    LINES = {"wipe": lambda **own: [wipe("ertan", **own), wipe("altairus"), wipe("asaad")],
             "quickkill": lambda **own: [quickkill("ertan", **own), quickkill("altairus"), quickkill("asaad")],
             "gale": lambda **own: [gale(**own)]}
    CASES = (("G8", "wipe", "by", dict(alive_max=2)), ("G8", "wipe", "by", dict(killed=0)),
             ("G8", "wipe", "by", dict(back_ms="na")), ("G8", "wipe", "forced", dict(alive_max=2)),
             ("G9", "quickkill", "forced", dict(auras_left=86292)), ("C3", "gale", "phase", dict(island="a")))

    def judged(self, name, field, put, own):
        first, *rest = self.LINES[name](**own)
        torn = re.sub(rf" {field}=\S*", put, first)
        self.assertNotEqual(torn, first)
        return {g.name: g for g in vp.stimulus_gates(clean(**{name: [torn, *rest]}))}

    def test_it_takes_a_pass_away_and_leaves_a_fail(self):
        for gate, name, field, fault in self.CASES:
            for put in ("", f" {field}=", f" {field}=x"):
                for own, want in (({}, "no data"), (fault, "fail")):
                    with self.subTest(name=name, field=field, put=put, own=own):
                        got = self.judged(name, field, put, own)[gate]
                        self.assertEqual(got.verdict, want, got.detail)
                        self.assertIn(f"{name}: {field} can't be read", got.detail)

    def test_a_judged_field_that_cannot_be_read_still_takes_the_whole_stimulus(self):
        for gate, name, field in (("G8", "wipe", "alive_max"), ("G9", "quickkill", "held"), ("C3", "gale", "hit")):
            with self.subTest(name=name, field=field):
                got = self.judged(name, field, f" {field}=x", {})[gate]
                self.assertEqual(got.verdict, "no data")
                self.assertIn(f"bad {field}", got.detail)


class G9Test(unittest.TestCase):
    """S4 (addendum 9, P1 and P2): one kill of each boss on a tick the fixture holds every entry of the boss's list,
    within 60 s of the pull; one second later no player holds any of them."""

    def g9(self, **over):
        lines = [quickkill(b, **(over.get(b) or {})) for b in BOSSES if over.get(b, {}) is not None]
        return verdicts(clean(quickkill=lines))["G9"]

    def test_the_lists(self):
        self.assertEqual(vp.PLAYER_AURAS, {"ertan": ((86292,),), "altairus": ((88282, 88286), (88350,)),
                                           "asaad": ((87474,),)})

    def test_any_aura_of_the_boss_s_list_left_fails(self):
        for boss, auras in (("ertan", (86292,)), ("altairus", (88282, 88286, 88350)), ("asaad", (87474,))):
            for aura in auras:
                self.assertEqual(self.g9(**{boss: dict(auras_left=f"1459,{aura}")}), "fail", aura)

    def test_an_aura_outside_the_boss_s_list_passes(self):
        self.assertEqual(self.g9(ertan=dict(auras_left="1459,87474")), "pass")

    def test_held_must_show_every_entry_of_the_list(self):
        self.assertEqual(self.g9(ertan=dict(held="")), "no data")
        self.assertEqual(self.g9(altairus=dict(held="88282")), "no data")
        self.assertEqual(self.g9(altairus=dict(held="88350")), "no data")
        self.assertEqual(self.g9(asaad=dict(held="86292")), "no data")

    def test_upwind_and_downwind_are_one_entry(self):
        self.assertEqual(self.g9(altairus=dict(held="88286,88350")), "pass")
        self.assertEqual(self.g9(altairus=dict(held="88282,88286")), "no data")

    def test_a_kill_past_60_s_reads_nothing(self):
        self.assertEqual(self.g9(asaad=dict(kill_ms=60000)), "pass")
        self.assertEqual(self.g9(asaad=dict(kill_ms=60001)), "no data")

    def test_one_kill_of_each_boss(self):
        for boss in BOSSES:
            self.assertEqual(self.g9(**{boss: None}), "no data", boss)
        for extra in (quickkill("ertan"), quickkill("ertan", held="")):
            lines = own_lines()["quickkill"] + [extra]
            self.assertEqual(verdicts(clean(quickkill=lines))["G9"], "no data")

    def test_an_aura_left_fails_whatever_else_is_missing(self):
        self.assertEqual(self.g9(ertan=None, asaad=dict(auras_left="87474")), "fail")
        self.assertEqual(self.g9(asaad=dict(held="", auras_left="87474")), "fail")

    def test_the_kill_times_are_reported(self):
        got = {g.name: g for g in vp.stimulus_gates(clean())}["G9"]
        self.assertIn("21.0 s", got.detail)


class G11Test(unittest.TestCase):
    """S5: after each restart the leg's trigger reads live and lands the fixture on the leg's island within 5 yd; a
    misplaced member is relocated; none of the dead boss's trash stands again."""

    def g11(self, ertan=None, altairus=None, slips=((30004, "live"), (30005, "live"))):
        lines = [slip(t, 9, v) for t, v in slips]
        lines += [restart(p, **over) for p, over in (("ertan", ertan or {}), ("altairus", altairus or {}))
                  if over is not False and over != "none"]
        return verdicts(clean(restart=lines))["G11"]

    def test_each_reading(self):
        self.assertEqual(self.g11(), "pass")
        self.assertEqual(self.g11(ertan=dict(dist="5.00")), "pass")
        self.assertEqual(self.g11(ertan=dict(dist="5.01")), "fail")
        self.assertEqual(self.g11(ertan=dict(landed="c")), "fail")
        self.assertEqual(self.g11(altairus=dict(landed="b")), "fail")
        self.assertEqual(self.g11(altairus=dict(landed="na", dist="na")), "fail")
        self.assertEqual(self.g11(ertan=dict(trash_up=1)), "fail")

    def test_every_misplaced_member_is_relocated(self):
        self.assertEqual(self.g11(ertan=dict(misplaced=2, relocated=2)), "pass")
        self.assertEqual(self.g11(ertan=dict(misplaced=2, relocated=1)), "fail")
        self.assertEqual(self.g11(altairus=dict(misplaced=0, relocated=1)), "fail")

    def test_a_relocated_member_stands_at_the_arrival(self):
        """The instance writes vp_relocate before the teleport, so its line alone moves nobody."""
        self.assertEqual(self.g11(ertan=dict(relocated_dist="5.00")), "pass")
        self.assertEqual(self.g11(ertan=dict(relocated_dist="5.01")), "fail")
        self.assertEqual(self.g11(ertan=dict(relocated_dist="na")), "fail")
        self.assertEqual(self.g11(altairus=dict(misplaced=1, relocated=1)), "fail")

    def test_the_leg_s_trigger_must_read_live(self):
        self.assertEqual(self.g11(slips=((30004, "live"), (30005, "blocked"))), "fail")
        self.assertEqual(self.g11(slips=((30004, "live"),)), "no data")
        self.assertEqual(self.g11(ertan=dict(trigger=30007)), "no data")  # not the leg's trigger: malformed

    def test_a_trigger_that_never_answers_fails(self):
        """Rule B: the forged trigger ran no script, so nobody landed."""
        self.assertEqual(self.g11(altairus=dict(landed="na", dist="na"), slips=((30004, "live"),)), "fail")

    def test_the_floors_are_trash_dead_and_alive_and_one_member_misplaced(self):
        """Rule A: only the group's living could stand again, and only a member on a shut leg's island is moved."""
        for point in ("ertan", "altairus"):
            for floor in ("trash_dead", "trash_alive"):
                self.assertEqual(self.g11(**{point: {floor: 0}}), "no data", (point, floor))
                self.assertEqual(self.g11(**{point: {floor: 0, "trash_up": 1}}), "fail", (point, floor))
        self.assertEqual(self.g11(ertan=dict(misplaced=0, relocated=0)), "no data")
        self.assertEqual(self.g11(altairus=dict(misplaced=0, relocated=0)), "pass")  # no leg is shut by then

    def test_both_restarts_are_needed(self):
        self.assertEqual(self.g11(altairus="none"), "no data")
        self.assertEqual(self.g11(ertan="none", altairus=dict(trash_up=2)), "fail")


class S10Test(unittest.TestCase):
    """C2's S10: one box an island, each through the client's trigger and the instance's poll, caught to the box's
    island's spot within 5 s."""

    def c2(self, change=None, drop=None, extra=()):
        lines = [line for t, p in BOXES if (t, p) != drop for line in box(t, p, **((change or {}).get((t, p), {})))]
        return verdicts(clean(box=lines + list(extra)))["C2"]

    def test_each_reading_in_each_of_the_six(self):
        for key in BOXES:
            with self.subTest(key=key):
                self.assertEqual(self.c2({key: dict(caught_ms=5000, dist="5.00")}), "pass")
                self.assertEqual(self.c2({key: dict(caught_ms=5001)}), "fail")
                self.assertEqual(self.c2({key: dict(caught_ms="na", island="na", dist="na")}), "fail")
                self.assertEqual(self.c2({key: dict(dist="5.01")}), "fail")
                self.assertEqual(self.c2({key: dict(island="a" if key[0] != 6477 else "b")}), "fail")
                self.assertEqual(self.c2(drop=key), "no data")

    def test_a_placement_the_hang_rule_rescued_fails(self):
        """The hang rule puts a member back on their last grounded island inside the same 5 s, so with every box broken
        only the instance's own word tells the two apart."""
        for key in BOXES:
            with self.subTest(key=key):
                self.assertEqual(self.c2({key: dict(vias=("hang",))}), "fail")
                self.assertEqual(self.c2({key: dict(vias=("hang", "box"))}), "fail")

    def test_a_placement_needs_its_own_member_s_one_box_line(self):
        for key in BOXES:
            with self.subTest(key=key):
                self.assertEqual(self.c2({key: dict(vias=("box", "box"))}), "fail")
                self.assertEqual(self.c2({key: dict(lands="b" if key[0] == 6477 else "a")}), "fail")

    def test_a_caught_member_without_a_catch_line_is_no_data(self):
        """The box line says caught, so a line is missing and not a catch (PM 2026-12-31)."""
        for key in BOXES:
            with self.subTest(key=key):
                self.assertEqual(self.c2({key: dict(vias=())}), "no data")
                self.assertEqual(self.c2({key: dict(by=102)}), "no data")  # another member's catch
                self.assertEqual(verdicts({"box": box(*key)[-1:]})["C2"], "no data")

    def test_the_verdict_says_how_many_catch_lines_are_missing(self):
        lines = [line for t, p in BOXES for line in box(t, p, vias=() if (t, p) == (6652, "poll") else ("box",))]
        detail = {g.name: g.detail for g in vp.stimulus_gates(clean(box=lines))}["C2"]
        self.assertIn("S10 6652 poll: caught to b by its own path in 0/1, 1 without a catch line", detail)
        self.assertEqual(detail.count("without a catch line"), 1)

    def test_a_fault_in_the_box_line_fails_with_and_without_the_catch_line(self):
        faults = {"never caught": dict(caught_ms="na", island="na", dist="na"), "too late": dict(caught_ms=5001),
                  "beside the spot": dict(dist="5.01"), "too long over the void": dict(void_ms=5001)}
        for trigger, path in BOXES:
            own = faults | {"another island": dict(island="b" if trigger == 6477 else "a")}
            if path == "client":
                own |= {"outside the call": dict(in_call=0), "not handled": dict(handled=0)}
            for name, fault in own.items():
                for vias in (("box",), ()):
                    with self.subTest(trigger=trigger, path=path, fault=name, vias=vias):
                        self.assertEqual(self.c2({(trigger, path): fault | dict(vias=vias)}), "fail")
                with self.subTest(trigger=trigger, path=path, fault=name, alone=True):
                    self.assertEqual(verdicts({"box": box(trigger, path, **fault)[-1:]})["C2"], "fail")

    def test_a_fault_beside_a_missing_catch_line_fails(self):
        self.assertEqual(self.c2({(6477, "client"): dict(vias=()), (6663, "poll"): dict(vias=("hang",))}), "fail")
        self.assertEqual(self.c2({(6477, "client"): dict(vias=()), (6663, "poll"): dict(caught_ms=9000)}), "fail")
        for key in BOXES:  # the same placement twice
            self.assertEqual(self.c2({key: dict(vias=())}, extra=box(*key, vias=("hang",))), "fail", key)

    def test_a_catch_belongs_to_the_placement_it_came_before(self):
        lines = own_lines()["box"]
        late = lines[1:2] + lines[:1] + lines[2:]  # the first placement's catch only after its line
        self.assertEqual(verdicts(clean(box=late))["C2"], "no data")
        other = [*box(6477, "client", vias=()), *box(6652, "client", vias=("hang", "box"))]  # both catch member 9
        self.assertEqual(verdicts(clean(box=[*other, *lines]))["C2"], "fail")

    def test_a_client_s_catch_comes_inside_the_forge_s_own_call(self):
        """The trigger's script answers true whatever it did, and half a second later the poll would catch them."""
        for trigger in (6477, 6652, 6663):
            self.assertEqual(self.c2({(trigger, "client"): dict(in_call=0, caught_ms=450)}), "fail", trigger)
            self.assertEqual(self.c2({(trigger, "client"): dict(in_call="na")}), "no data", trigger)
            self.assertEqual(self.c2({(trigger, "poll"): dict(in_call=0)}), "no data", trigger)

    def test_a_client_trigger_its_script_does_not_handle_fails(self):
        """Rule B: the member stood in the box and the trigger was sent, so the script is what failed."""
        self.assertEqual(self.c2({(6652, "client"): dict(handled=0)}), "fail")

    def test_a_placement_counts_only_in_the_box_and_a_poll_s_only_without_a_trigger(self):
        for key in BOXES:
            self.assertEqual(self.c2({key: dict(in_box=0, caught_ms="na", island="na", dist="na")}), "no data")
        self.assertEqual(self.c2({(6652, "poll"): dict(handled=1)}), "no data")

    def test_the_void_bar_needs_a_placement_seen_over_the_void(self):
        """Rule A: C2's 5 s bar passes on a zero, so the reading must have seen the void once."""
        blind = {key: dict(void_ms=0) for key in BOXES}
        self.assertEqual(self.c2(blind), "no data")
        self.assertEqual(self.c2(blind | {(6663, "poll"): dict(void_ms=200)}), "pass")
        self.assertEqual(self.c2(blind | {(6663, "poll"): dict(void_ms=0, caught_ms=9000)}), "fail")

    def test_nobody_hangs_over_the_void_for_more_than_5_s_in_s10_either(self):
        """The catch is timed from the trigger, the void from the fall: a late trigger must not hide a long fall."""
        for key in BOXES:
            self.assertEqual(self.c2({key: dict(void_ms=5000)}), "pass")
            self.assertEqual(self.c2({key: dict(void_ms=5001)}), "fail")

    def test_a_placement_on_a_leg_not_live_reads_nothing(self):
        self.assertEqual(self.c2({(6663, "poll"): dict(live=0, island="a")}), "no data")

    def test_a_known_fail_beats_a_missing_placement(self):
        self.assertEqual(self.c2({(6477, "poll"): dict(caught_ms=9000)}, drop=(6663, "client")), "fail")

    def test_a_box_outside_the_three_is_malformed(self):
        self.assertEqual(self.c2(extra=[box(6652, "poll")[-1].replace("6652", "6651")]), "no data")


class S8Test(unittest.TestCase):
    """C3's S8 (addendum 9, P4): a bot hit by an unquieted gale and over the void is caught to L1 within 10 s."""

    def c3(self, *rows):
        return {g.name: g for g in vp.stimulus_gates(clean(gale=rows))}["C3"]

    def test_each_reading(self):
        self.assertEqual(self.c3(gale(caught_ms=10000, dist="5.00")).verdict, "pass")
        self.assertEqual(self.c3(gale(caught_ms=10001)).verdict, "fail")
        self.assertEqual(self.c3(gale(caught_ms="na", island="na", dist="na")).verdict, "fail")
        self.assertEqual(self.c3(gale(island="a")).verdict, "fail")
        self.assertEqual(self.c3(gale(dist="5.01")).verdict, "fail")

    def test_only_a_bot_hit_and_over_the_void_is_read(self):
        self.assertEqual(self.c3(gale(hit=0)).verdict, "no data")
        self.assertEqual(self.c3(gale(over_void=0, caught_ms="na", island="na", dist="na")).verdict, "no data")
        self.assertEqual(self.c3(gale(phase="weak")).verdict, "pass")
        self.assertEqual(self.c3(gale(1, over_void=0), gale(2)).verdict, "pass")

    def test_a_hit_in_the_quiet_phase_is_read_too_and_printed(self):
        lost = gale(2, phase="quiet", caught_ms="na", island="na", dist="na")
        self.assertEqual(self.c3(gale(), lost).verdict, "fail")
        got = self.c3(gale(phase="quiet"), gale(2, phase="quiet", over_void=0))
        self.assertEqual(got.verdict, "pass")
        self.assertIn("2 hits in the quiet phase", got.detail)

    def test_at_most_five_spots_each_reported(self):
        misses = [gale(i, over_void=0, caught_ms="na", island="na", dist="na") for i in range(1, 5)]
        got = self.c3(*misses, gale(5))
        self.assertEqual(got.verdict, "pass")
        self.assertIn("5 spots tried", got.detail)
        self.assertEqual(self.c3(*misses, gale(6)).verdict, "no data")
        self.assertEqual(self.c3(gale(1), gale(1)).verdict, "no data")


class C4Test(unittest.TestCase):
    """S9: after a full wipe at Asaad, every member reaches C through 30008 live, no TeleportParty fallback, then Asaad
    dies with no manual command."""

    def c4(self, lines=None, dc=("[DC:Tank] queued",), **over):
        base = [step("reentry", "wipe"), *back_in(), reentry(**over)] if lines is None else lines
        stimuli = clean(reentry=base)
        if dc is None:
            stimuli.pop("reentry-dc")
        else:
            stimuli["reentry-dc"] = list(dc)
        return verdicts(stimuli)["C4"]

    def test_each_reading(self):
        self.assertEqual(self.c4(), "pass")
        self.assertEqual(self.c4(on_c=4), "fail")
        self.assertEqual(self.c4(killed=0), "fail")  # plan Task 9 step 1: S9 without a kill of Asaad fails C4
        self.assertEqual(self.c4(manual=1), "fail")

    def test_every_member_s_30008_live_after_the_wipe(self):
        self.assertEqual(self.c4([step("reentry", "wipe"), *back_in(guids=PARTY[:4]), reentry()]), "fail")
        self.assertEqual(self.c4([step("reentry", "wipe"), *back_in(guids=PARTY[:4] + PARTY[:1]), reentry()]), "fail")
        self.assertEqual(self.c4([step("reentry", "wipe"), *back_in(verdict="blocked"), reentry()]), "fail")
        self.assertEqual(self.c4([step("reentry", "wipe"), *back_in(trigger=30007), reentry()]), "fail")
        self.assertEqual(self.c4([*back_in(), step("reentry", "wipe"), reentry()]), "fail")

    def test_a_fallback_fails(self):
        self.assertEqual(self.c4(dc=("[DC:Tank] queued", fallback(103, 30008))), "fail")

    def test_what_is_missing_is_no_data(self):
        self.assertEqual(self.c4(dc=None), "no data")
        self.assertEqual(self.c4(dc=()), "no data")
        self.assertEqual(self.c4([*back_in(), reentry()]), "no data")  # no wipe step
        self.assertEqual(self.c4([step("reentry", "wipe", "timeout"), *back_in(), reentry()]), "no data")
        self.assertEqual(self.c4([step("reentry", "wipe"), *back_in()]), "no data")
        self.assertEqual(self.c4([step("reentry", "wipe"), *back_in(guids=PARTY[:4]), reentry(members=4, on_c=4)]),
                         "no data")
        self.assertEqual(self.c4(dc=("[DC:Tank] VortexPinnacle \u2014 hook 90 fallback: guid=x",)), "no data")


class C9Test(unittest.TestCase):
    """S7: on the first try no bot teleports or changes island; after Ertan's death all four are on B within 30 s."""

    def c9(self, tried=(slip(30004, 9, "blocked"),), **over):
        return verdicts(clean(followers=[*tried, followers(**over)]))["C9"]

    def test_bots_that_stand_in_the_consumed_box_pass(self):
        self.assertEqual(self.c9(box_bots=4), "pass")

    def test_each_reading(self):
        self.assertEqual(self.c9(first_moves=1), "fail")
        self.assertEqual(self.c9(first_ports=1), "fail")
        self.assertEqual(self.c9(on_b=3), "fail")
        self.assertEqual(self.c9(last_ms=30000), "pass")
        self.assertEqual(self.c9(last_ms=30001), "fail")
        self.assertEqual(self.c9(on_b=2, last_ms="na"), "fail")
        self.assertEqual(self.c9(last_ms="na"), "fail")

    def test_the_slipstream_must_have_turned_someone_away(self):
        """Rule A: nobody moved on the first try only means something if the first try was made."""
        self.assertEqual(self.c9(tried=()), "no data")
        self.assertEqual(self.c9(tried=(slip(30007, 9, "blocked"),)), "no data")
        self.assertEqual(self.c9(tried=(slip(30004, 9, "live"),)), "no data")
        self.assertEqual(self.c9(tried=(), first_ports=1), "fail")
        self.assertEqual(self.c9(tried=("vp_slipstream trigger=30004 guid=9 verdict=shut",)), "no data")

    def test_the_slipstream_was_never_live_before_it_turned_someone_away(self):
        """A live line first means the leg was open before Ertan died."""
        shut, live = slip(30004, 9, "blocked"), slip(30004, 9)
        self.assertEqual(self.c9(tried=(live, shut)), "fail")
        self.assertEqual(self.c9(tried=(shut, live, shut)), "fail")
        self.assertEqual(self.c9(tried=(shut, shut, live)), "pass")
        self.assertEqual(self.c9(tried=(slip(30007, 9), shut)), "pass")  # C9 reads its own trigger

    def test_the_floor_is_one_bot_in_the_box_and_the_count_is_reported(self):
        self.assertEqual(self.c9(box_bots=1), "pass")
        self.assertEqual(self.c9(box_bots=0), "no data")
        self.assertEqual(self.c9(box_bots=0, on_b=3), "fail")
        lines = [*own_lines()["followers"][:1], followers(box_bots=3)]
        got = {g.name: g for g in vp.stimulus_gates(clean(followers=lines))}["C9"]
        self.assertIn("3 bots in the box", got.detail)

    def test_a_party_of_another_size_is_not_the_registered_stimulus(self):
        self.assertEqual(self.c9(members=3, on_b=3), "no data")


# -- the sets (A: ten runs at 84; B: five at 82; S6's clear at 83) -----------------------------------------------------

KILL_MS = {"ertan": 160000, "altairus": 170000, "asaad": 200000}
RUN_FIELDS = dict(done_mask=7, gale_casts=9, gale_hits=2, gale_quiets=2, void_ms_max=2500, trash_dead_end=91,
                  trash_due_end=0)  # one more dead than at the three dones
KILL = {
    "ertan": dict(ert_visuals=4, ert_auras=4, ert_checks=120, ert_edge_avoidable=0, ert_edge_held=90,
                  ert_vortex_hits=0, summoned_ertan=8, summons_alive_5s_ertan=0, trash_dead_ertan=27,
                  trash_due_ertan=0),
    "altairus": dict(alt_safe_10s=1, alt_breaths=8, alt_breath_casts=8, alt_breath_done=5, alt_winds=9,
                     alt_blast_hits=0, alt_breath_others=0, summoned_altairus=1, summons_alive_5s_altairus=0,
                     trash_dead_altairus=26, trash_due_altairus=0),
    "asaad": dict(asa_fields=5, asa_supremacies=60, asa_supremacy_hits=0, asa_stars=9, summoned_asaad=60,
                  summons_alive_5s_asaad=0, trash_dead_asaad=37, trash_due_asaad=0)}
MECH = {**RUN_FIELDS, **KILL["ertan"], **KILL["altairus"], **KILL["asaad"]}
LOOT = {"ertan": (55830, 55831, 55832, 55833, 55834), "altairus": (55835, 55838, 55839, 55840, 55841),
        "asaad": (55842, 55844, 55846, 55847, 55848, 55849, 55850, 55851, 55853)}
GOOD_LOOT = {"ertan": "55830", "altairus": "55835", "asaad": "55842,55853"}
GOLDS = ("dojo_vp_gold entry=45912 summon=0 copper=5000 items=",
         "dojo_vp_gold entry=45915 summon=0 copper=11000 items=33470")
BREATH = ("dojo_vp_hit spell=88308 victim=101 role=tank src=43873 ms=21000 pct=14.00",)
LEG = {30004: ("l1", "b"), 30007: ("l1", "b"), 30005: ("l2", "c"), 30008: ("l2", "c"), 30006: ("arrival", "a")}


def enc(boss, event, ms=0, alive=5, deaths=0):
    return f"vp_encounter boss={boss} event={event} ms={ms} alive={alive} deaths={deaths}"


def island(guid, where, live=1, ms=1000):
    return f"dojo_vp_island guid={guid} island={where} live={live} ms={ms}"


def port(guid, came_from, spot, inside="na", ms=1000):
    return f"dojo_vp_port guid={guid} from={came_from} box={inside} spot={spot} ms={ms}"


def land(guid, spot, dist="0.40", ms=1200):
    return f"dojo_vp_land guid={guid} spot={spot} dist={dist} ms={ms}"


def catch(guid, where, via):
    """The instance's line, which numbers the landing island 0-2."""
    return f"vp_catch island={'abc'.index(where)} via={via} guid={guid}"


def cross(trigger, guid, came_from="a"):
    """A member's whole crossing through a live slipstream."""
    spot, to = LEG[trigger]
    return [slip(trigger, guid), port(guid, came_from, spot), land(guid, spot), island(guid, to)]


def caught(guid, where, via="box", came_from=None, spot=None, dist="0.40", lands=None):
    """A member's whole catch: the port the observer sees, the instance's line after it, the landing. `where` is the
    island it falls from, `lands` the island the instance's line names."""
    to = lands or where
    spot = spot or {"a": "a", "b": "l1", "c": "l2"}[to]
    return [port(guid, came_from or where, spot, where if via == "box" else "na"), catch(guid, to, via),
            land(guid, spot, dist)]


def currents(pull=1, result="kill", carrying=0, changed=0):
    return f"dojo_vp_currents pull={pull} result={result} carrying={carrying} changed={changed}"


def back(boss, guid=5404001, ms=60000):
    return f"dojo_vp_back boss={boss} guid={guid} ms={ms}"


def mech_line(fields):
    return "dojo_vp_mech instance=7 " + " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)


def xp_line(member, **over):
    fields = {"member": member, "level": 83, "gained": 540000, "gained5": 560000, "dead_kills": 0,
              "paying_kills": 60} | over
    return "dojo_vp_xp " + " ".join(f"{k}={v}" for k, v in fields.items())


def run_lines(kill_ms=None, boss_deaths=None, wipes=(), tank=2.5, mech=None, skip=(), encounter=True, legs=None,
              arrive=None, currents_lines=None, loot=None, golds=GOLDS, hits=(), xp=(), at=None, breaths=("kill",)):
    """One run's Server.log span in order: the open line, everyone on A, then for each boss its pulls, its kill's lines
    and the party's crossing. `at` puts lines at a point: "a" (before Ertan's pull), "ertan" (after his done, before
    the leg), "b" (after the leg, before Altairus's pull), "altairus", "c", "end" (before the mech line). A skipped
    boss is never killed, its kill fields read na, and nobody goes on past it. `breaths` names the pulls of Altairus's,
    his wipe or his kill, in which a finished breath's hit is written."""
    kill, at = {**KILL_MS, **(kill_ms or {})}, at or {}
    out = ["dojo_vp_open instance=7", *(arrive if arrive is not None else [island(m, "a") for m in PARTY]),
           *at.get("a", ())]
    after = {"ertan": (30004, "a", "b"), "altairus": (30005, "b", "c"), "asaad": None}
    for boss in BOSSES:
        if boss in wipes:
            if encounter:
                out += [enc(boss, "engage"), *(BREATH if boss == "altairus" and "wipe" in breaths else ()),
                        enc(boss, "wipe", 40000, 0, 5)]
            out.append(f"dojo_vp_fight boss={boss} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00")
        if boss in skip:
            continue
        d = (boss_deaths or {}).get(boss, 0)
        rate = tank.get(boss, 2.5) if isinstance(tank, dict) else tank
        pull = 2 if boss in wipes else 1
        if encounter:
            out += [enc(boss, "engage"), *(BREATH if boss == "altairus" and "kill" in breaths else ()),
                    enc(boss, "done", kill[boss], 5 - d, d)]
        out += [f"dojo_vp_fight boss={boss} pull={pull} result=kill ms={kill[boss]} tank_loss_pct_s={rate:.2f}",
                f"dojo_vp_loot boss={boss} items={(loot or {}).get(boss, GOOD_LOOT[boss])} credit=5"]
        if boss == "altairus":
            wiped = [currents(1, "wipe")] if boss in wipes else []
            out += [*wiped, currents(pull)] if currents_lines is None else list(currents_lines)
        out += at.get(boss, ())
        if after[boss] and not (boss == "ertan" and "altairus" in skip and "asaad" in skip and "stay" in skip):
            trigger, came_from, to = after[boss]
            out += (legs or {}).get(to, [line for m in PARTY for line in cross(trigger, m, came_from)])
            out += at.get(to, ())
    out += [*golds, *hits, *xp, *at.get("end", ())]
    if mech is not False:
        dead = [b for b in BOSSES if b not in skip]
        fields = dict(MECH) | {"done_mask": sum(1 << BOSSES.index(b) for b in dead),
                               "trash_dead_end": sum(KILL[b][f"trash_dead_{b}"] for b in dead) + bool(dead)}
        for boss in BOSSES:
            if boss in skip:
                fields |= {k: "na" for k in KILL[boss]}
        out.append(mech_line(fields | (mech or {})))
    return out


CRASHED = dict(record=None, crashed=True, log=[])  # a crashed run as the runner has it (runs.py): no line at all


def only_the_mask_names_ertan():
    """A run that killed Ertan and wiped on Altairus, with Ertan's lines lost."""
    log = run_lines(skip=("altairus", "asaad"), wipes=("altairus",))
    return [line for line in log if "boss=ertan" not in line]


def set_run(killed=3, duration=2400, deaths=0, level=84, record=True, manual=False, crashed=False, log=None,
            dc=("[DC:Tank] queued",), bots=(), no_lines=None, **log_kw):
    rec = record if record is not True else {
        "result": "stalled_timeout" if log_kw.get("skip") else "success", "bossesKilled": killed,
        "durationS": duration, "level": level,
        "deaths": [{"name": "b", "opponentEntry": 0} for _ in range(deaths)], "dungeon": "vortex-pinnacle",
        "wipeOpponentEntry": 0, "pulls": [], "pullsElided": 0, "bossTimeline": []}
    return gates.Run(record=rec, lines=log if log is not None else run_lines(**log_kw), manual=manual,
                     crashed=crashed, no_lines=no_lines, dc_lines=dc, bot_lines=bots)


def a_set(size, replace=None, **kw):
    """Good runs; replace maps a 0-based index to that run's own arguments, over the set's."""
    return [set_run(**(kw | (replace or {}).get(i, {}))) for i in range(size)]


def set_a(replace=None, **kw):
    return a_set(10, replace, **kw)


def set_b(replace=None, **kw):
    return a_set(5, replace, level=82, **kw)


def clear_83(**kw):
    return [set_run(**({"level": 83, "xp": [xp_line(m) for m in range(1, 6)]} | kw))]


def every_index(over, indices):
    return {i: over for i in indices}


READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
BOOT = gates.Boot(lines=("Using configuration file worldserver.conf", READY), errors=())
IDS = gates.LoadIds(entries=frozenset(range(45900, 46000)), guids=frozenset(range(5404001, 5404301)),
                    spells=frozenset(range(86200, 86400)), scripts=frozenset({"boss_altairus"}))
COUNTS = {"entries": 100, "guids": 300, "spells": 200}
INSTALLED = frozenset(i for ids in LOOT.values() for i in ids)


def judged(a=None, b=None, c=None, stimuli=None, boot=BOOT, ids=IDS, counts=COUNTS, items=INSTALLED):
    return {g.name: g for g in vp.judge(set_a() if a is None else a, set_b() if b is None else b,
                                        clear_83() if c is None else c, clean() if stimuli is None else stimuli,
                                        boot, ids, counts, items)}


def verdict_of(name, **kw):
    return judged(**kw)[name].verdict


class GateCase(unittest.TestCase):
    """One gate over sets whose first runs differ: check(verdict, how many, set, that run's arguments)."""
    GATE = ""

    def check(self, verdict, count=1, where="a", **over):
        sets = {where: (set_a if where == "a" else set_b)(every_index(over, range(count)))}
        got = judged(**sets)[self.GATE]
        self.assertEqual(got.verdict, verdict, got.detail)
        return got


class SetsEveryGateTest(unittest.TestCase):
    def test_good_runs_pass_every_bar_in_order(self):
        got = vp.judge(set_a(), set_b(), clear_83(), clean(), BOOT, IDS, COUNTS, INSTALLED)
        self.assertEqual(vp.ORDER, tuple(f"G{i}" for i in range(1, 12)) + tuple(f"C{i}" for i in range(1, 11)) + ("W",))
        self.assertEqual({g.name: g.verdict for g in got},
                         {name: "report" if name == "W" else "pass" for name in vp.ORDER}, gates.summary(got))
        self.assertEqual([g.name for g in got], list(vp.ORDER))

    def test_the_shared_judge_picks_the_vortex_pinnacle(self):
        got = gates.judge("vortex-pinnacle", set_a(), set_b(), clear_83(), clean(), BOOT, IDS, COUNTS, INSTALLED)
        self.assertEqual([(g.name, g.verdict) for g in got if g.name != "W"], [(n, "pass") for n in vp.ORDER[:-1]])

    def test_the_stimulus_gates_are_the_same_gates_inside_the_judge(self):
        stimuli = clean(followers=[followers(on_b=2)])
        stim_gates = {g.name: g for g in vp.stimulus_gates(stimuli)}
        got = judged(stimuli=stimuli)
        for name in ("G8", "G9", "G11", "C4", "C9"):
            self.assertEqual((got[name].verdict, got[name].detail), (stim_gates[name].verdict, stim_gates[name].detail))
        self.assertEqual(got["C9"].verdict, "fail")

    def test_c2_and_c3_need_both_their_sets_and_their_stimulus(self):
        for gate, name, bad in (("C2", "box", box(6477, "poll", caught_ms=9000)),
                                ("C3", "gale", [gale(island="a")])):
            with self.subTest(gate=gate):
                self.assertEqual(verdict_of(gate, stimuli=clean(**{name: []})), "no data")
                self.assertEqual(verdict_of(gate, stimuli=clean(**{name: bad})), "fail")

    def test_g1_reads_the_boot_log(self):
        bad = gates.Boot(lines=BOOT.lines, errors=("ERROR: map 657 failed to load",))
        self.assertEqual(verdict_of("G1", boot=bad), "fail")
        self.assertEqual(verdict_of("G1", counts=None), "no data")
        self.assertEqual(verdict_of("G1"), "pass")

    def test_g1_reads_the_spawn_groups(self):
        for group in (65701, 65702, 65703):
            bad = gates.Boot(lines=BOOT.lines, errors=(f"Invalid spawn group flag 8 on group ID {group} (VP - trash)",))
            self.assertEqual(verdict_of("G1", boot=bad), "fail", group)
        other = gates.Boot(lines=BOOT.lines, errors=("Invalid spawn group flag 8 on group ID 65704 (another)",))
        self.assertEqual(verdict_of("G1", boot=other), "pass")
        self.assertEqual(verdict_of("G1", counts=COUNTS | {"guids": 303}), "no data")  # the dry run's own size counts

    def test_verdicts_carry_no_line_text_and_no_bot_name(self):
        odd = dict(at={"b": caught(101, "b") + [island(102, "c")]}, dc=(fallback(103),),
                   bots=("vp_hazard_step reason=least_bad bot=Orion hazard=86311 from=1.0 to=6.0",))
        for g in judged(a=set_a(every_index(odd, (2,)))).values():
            for text in ("Tank", "Orion", "dojo_vp_", "vp_catch"):
                self.assertNotIn(text, g.detail)

    def test_sets_of_the_wrong_size_are_no_data(self):
        got = judged(a=set_a()[:9])
        for name in ("G2", "G4", "G5", "G6", "G7", "C1", "C2", "C3", "C5", "C6", "C7", "C8", "C10"):
            self.assertEqual(got[name].verdict, "no data", name)
        got = judged(b=set_b()[:4])
        for name in ("G3", "C1", "C2", "C5", "C6", "C7", "C8", "C10"):
            self.assertEqual(got[name].verdict, "no data", name)


class UnreadRunTest(unittest.TestCase):
    """Addendum 12: in an "n of 10" bar a run without a reading counts as not clean. The bar passes when it is met
    anyway, and is no data only when reading that run could decide it. Medians and "every run" bars still need all."""
    LOST = dict(log=[], no_lines="instance 7: no span")

    def test_one_unread_run_leaves_the_counted_bars_standing_and_is_named(self):
        got = judged(a=set_a({3: self.LOST}))
        for name in ("G2", "G7", "C3"):
            self.assertEqual(got[name].verdict, "pass", got[name].detail)
            self.assertIn("instance 7: no span", got[name].detail)
        for name in ("G4", "G5", "G6", "C1", "C2", "C5", "C6", "C7", "C8", "C10"):
            self.assertEqual(got[name].verdict, "no data", name)
        self.assertEqual(verdict_of("G3", b=set_b({3: self.LOST})), "pass")

    def test_a_run_that_could_decide_the_bar_is_no_data(self):
        for name, spoilt, met in (("G2", dict(skip=("asaad",)), 1), ("G7", dict(mech={"ert_vortex_hits": 1}), 2),
                                  ("C3", dict(at={"b": caught(102, "b")}), 2)):
            with self.subTest(name=name):
                runs = {9: self.LOST}
                self.assertEqual(verdict_of(name, a=set_a(runs | every_index(spoilt, range(met - 1)))), "pass")
                self.assertEqual(verdict_of(name, a=set_a(runs | every_index(spoilt, range(met)))), "no data")
                self.assertEqual(verdict_of(name, a=set_a(runs | every_index(spoilt, range(met + 1)))), "fail")
        failed = every_index(dict(skip=("asaad",)), (0, 1))
        self.assertEqual(verdict_of("G3", b=set_b(failed | {4: self.LOST})), "no data")

    def test_a_party_that_dies_before_the_first_pull_is_a_run_without_a_kill(self):
        """Rule E allows that run: its open line and its mech line's empty mask say that no boss was reached."""
        early = dict(skip=BOSSES)
        for name, gate in judged(a=set_a({4: early})).items():
            self.assertEqual(gate.verdict, "report" if name == "W" else "pass", f"{name} {gate.detail}")
        got = judged(a=set_a({4: early, 5: early}))
        self.assertEqual(got["G2"].verdict, "fail")
        for name in ("C1", "C5", "C6", "C7", "C8", "C10"):
            self.assertEqual(got[name].verdict, "no data", name)

    def test_a_pull_without_its_encounter_lines_is_still_a_lost_log(self):
        early = run_lines(skip=BOSSES)
        for log in (run_lines(skip=BOSSES, wipes=("ertan",), encounter=False),  # the observer saw a fight
                    run_lines(encounter=False),  # the mask names kills
                    [line for line in early if "dojo_vp_open" not in line], early[:1] + early,
                    [line for line in early if "dojo_vp_mech" not in line]):
            self.assertEqual(verdict_of("G4", a=set_a({0: dict(log=log)})), "no data")


class ClearsTest(unittest.TestCase):
    def test_nine_clears_of_ten_pass_and_eight_fail(self):
        self.assertEqual(verdict_of("G2", a=set_a({0: dict(skip=("asaad",))})), "pass")
        self.assertEqual(verdict_of("G2", a=set_a(every_index(dict(skip=("asaad",)), (0, 1)))), "fail")

    def test_a_clear_is_the_instance_s_three_bosses_done_never_dc_s_count(self):
        self.assertEqual(verdict_of("G2", a=set_a(killed=0)), "pass")
        self.assertEqual(verdict_of("G2", a=set_a(every_index(dict(killed=3, skip=("asaad",)), (0, 1)))), "fail")

    def test_a_steered_crashed_or_slow_run_is_not_a_clear(self):
        for over in (dict(manual=True), dict(crashed=True), dict(duration=3001)):
            with self.subTest(over=over):
                self.assertEqual(verdict_of("G2", a=set_a(every_index(over, (0, 1)))), "fail")
        self.assertEqual(verdict_of("G2", a=set_a(duration=3000)), "pass")

    def test_g3_three_clears_of_five(self):
        self.assertEqual(verdict_of("G3", b=set_b(every_index(dict(skip=("asaad",)), (0, 1)))), "pass")
        self.assertEqual(verdict_of("G3", b=set_b(every_index(dict(skip=("asaad",)), (0, 1, 2)))), "fail")

    def test_the_mask_must_match_the_done_lines(self):
        for mask in (3, 15):
            self.assertEqual(verdict_of("G2", a=set_a(every_index(dict(mech=dict(done_mask=mask)), (0, 1)))), "no data")

    def test_an_unreadable_field_never_hides_a_run_that_did_not_clear(self):
        odd = dict(skip=("asaad",), mech=dict(gale_casts="x"))
        self.assertEqual(verdict_of("G2", a=set_a(every_index(odd, (0, 1)))), "fail")


class FightTest(unittest.TestCase):
    def test_each_window_s_edges(self):
        for boss, (lo, hi) in (("ertan", (95000, 230000)), ("altairus", (100000, 250000)), ("asaad", (125000, 300000))):
            for ms, want in ((lo, "pass"), (lo - 1, "fail"), (hi, "pass"), (hi + 1, "fail")):
                with self.subTest(boss=boss, ms=ms):
                    self.assertEqual(verdict_of("G4", a=set_a(kill_ms={boss: ms})), want)

    def test_an_altairus_kill_under_30_s_fails_beside_an_unread_run_too(self):
        fast = dict(kill_ms={"altairus": 29999})
        self.assertEqual(verdict_of("G4", a=set_a({0: fast})), "fail")
        self.assertEqual(verdict_of("G4", a=set_a({0: dict(kill_ms={"altairus": 30000})})), "pass")
        self.assertEqual(verdict_of("G4", a=set_a({0: fast, 1: dict(encounter=False)})), "fail")

    def test_a_run_without_vp_encounter_lines_is_no_data(self):
        lost = every_index(dict(encounter=False), (0, 1, 2))
        for gate in ("G4", "G5", "G6", "G7", "C1", "C2", "C3", "C5", "C7", "C8", "C10"):
            self.assertEqual(verdict_of(gate, a=set_a(lost)), "no data", gate)

    def test_median_deaths(self):
        self.assertEqual(verdict_of("G5", a=set_a(deaths=2)), "pass")
        self.assertEqual(verdict_of("G5", a=set_a(deaths=3)), "fail")
        self.assertEqual(verdict_of("G5", a=set_a(boss_deaths={"asaad": 1})), "pass")
        self.assertEqual(verdict_of("G5", a=set_a(boss_deaths={"asaad": 2})), "fail")

    def test_a_boss_wiped_in_three_runs_fails_beside_an_unread_run_too(self):
        wiped = dict(wipes=("ertan",))
        self.assertEqual(verdict_of("G5", a=set_a(every_index(wiped, (0, 1)))), "pass")
        self.assertEqual(verdict_of("G5", a=set_a(every_index(wiped, (0, 1, 2)))), "fail")
        self.assertEqual(verdict_of("G5", a=set_a(every_index(wiped, (0, 1, 2)) | {3: dict(mech=False)})), "fail")

    def test_g6_two_bosses_at_2_pct_a_second(self):
        self.assertEqual(verdict_of("G6", a=set_a(tank={"ertan": 2.0, "altairus": 2.0, "asaad": 0.5})), "pass")
        self.assertEqual(verdict_of("G6", a=set_a(tank={"ertan": 2.0, "altairus": 1.99, "asaad": 0.5})), "fail")


class MechanicsTest(GateCase):
    """G7, one count a boss: a run counts when it killed the boss and every clause of its row passes, 8 of 10."""
    GATE = "G7"
    CLAUSES = ("ert_edge_avoidable", "ert_vortex_hits", "alt_blast_hits", "alt_breath_others", "asa_supremacy_hits")

    def test_each_clause_in_eight_of_ten(self):
        for clause in self.CLAUSES:
            with self.subTest(clause=clause):
                self.check("pass", 2, mech={clause: 1})
                self.check("fail", 3, mech={clause: 1})

    def test_two_clauses_of_a_boss_are_one_count(self):
        """Addendum 9, P3: two runs lost to one clause and one to the other are three lost."""
        for one, other in (self.CLAUSES[:2], self.CLAUSES[2:4]):
            runs = every_index(dict(mech={one: 1}), (0, 1)) | {2: dict(mech={other: 1})}
            self.assertEqual(verdict_of("G7", a=set_a(runs)), "fail")
        runs = every_index(dict(mech={"ert_vortex_hits": 1}), (0, 1)) | every_index(
            dict(mech={"asa_supremacy_hits": 1}), (2, 3))
        self.assertEqual(verdict_of("G7", a=set_a(runs)), "pass")

    def test_each_floor_gates_only_a_pass(self):
        for floor, short, clause in (
                ("ert_visuals", 0, "ert_vortex_hits"), ("ert_auras", 0, "ert_vortex_hits"),
                ("ert_checks", 0, "ert_edge_avoidable"), ("summoned_ertan", 7, "ert_vortex_hits"),
                ("ert_edge_held", 0, "ert_edge_avoidable"), ("alt_breath_casts", 0, "alt_breath_others"),
                ("alt_safe_10s", 0, "alt_blast_hits"), ("alt_breaths", 0, "alt_breath_others"),
                ("alt_winds", 0, "alt_blast_hits"), ("summoned_altairus", 0, "alt_blast_hits"),
                ("asa_fields", 0, "asa_supremacy_hits"), ("asa_supremacies", 0, "asa_supremacy_hits"),
                ("summoned_asaad", 0, "asa_supremacy_hits")):
            with self.subTest(floor=floor):
                self.assertIn(f"run A1: {floor} below its floor", self.check("pass", 2, mech={floor: short}).detail)
                self.check("no data", 3, mech={floor: short})
                self.check("fail", 3, mech={floor: short, clause: 1})

    def test_the_least_that_meets_every_floor(self):
        least = dict(ert_visuals=1, ert_auras=1, ert_checks=1, ert_edge_held=1, alt_breaths=1, alt_breath_casts=1,
                     alt_breath_done=1, alt_winds=1, summoned_altairus=1, asa_fields=1, asa_supremacies=1,
                     summoned_asaad=1)
        self.check("pass", 10, mech=least)

    def test_one_breath_of_the_set_must_finish(self):
        """A party may kick every breath of a kill, so the floor on a finished 88308 is the set's."""
        self.check("pass", 9, mech={"alt_breath_done": 0})
        self.check("no data", 10, mech={"alt_breath_done": 0})
        broken = dict(mech={"alt_breath_done": 0, "alt_breath_others": 1})
        rest = every_index(dict(mech={"alt_breath_done": 0}), range(3, 10))
        self.assertEqual(verdict_of("G7", a=set_a(every_index(broken, (0, 1, 2)) | rest)), "fail")

    def test_a_finished_breath_must_have_been_recorded(self):
        """Every clause of the row wants a low number, so the hit hook has to show that it writes at all. Only the kill
        without the line is unread, exactly as one below its floors."""
        got = self.check("pass", 2, breaths=())
        self.assertIn("run A1: 5 finished breaths, no 88308 hit in the kill's pull", got.detail)
        self.assertIn("8 of 10 kills read", got.detail)
        self.assertIn("7 of 10 kills read", self.check("no data", 3, breaths=()).detail)
        self.assertIn("0 of 10 kills read", self.check("no data", 10, breaths=()).detail)

    def test_one_finished_breath_of_the_set_must_have_been_recorded(self):
        """Review of #879, I1: a party that kicks nearly every breath leaves so few finished ones that a dead hook
        would cost no more than the two kills the row can spare."""
        none, silent = dict(mech={"alt_breath_done": 0}, breaths=()), dict(breaths=())
        for finished in range(11):
            with self.subTest(finished=finished):
                got = judged(a=set_a(every_index(none, range(10)) | every_index(silent, range(finished))))["G7"]
                self.assertEqual(got.verdict, "no data", got.detail)
        two = every_index(none, range(10)) | {0: silent, 1: silent}
        self.assertIn("no finished breath's 88308 hit in any kill of the set", judged(a=set_a(two))["G7"].detail)
        self.assertEqual(verdict_of("G7", a=set_a(two | {2: {}})), "pass")
        broken = dict(mech={"alt_breath_done": 0, "alt_breath_others": 1}, breaths=())
        runs = every_index(none, range(10)) | every_index(broken, range(3)) | {9: silent}
        self.assertEqual(verdict_of("G7", a=set_a(runs)), "fail")

    def test_a_hit_without_a_finished_breath_is_no_proof(self):
        """The two are counted by two hooks: a line where none finished contradicts its mech line."""
        runs = every_index(dict(mech={"alt_breath_done": 0}), range(10)) | every_index(dict(breaths=()), (0, 1))
        self.assertEqual(verdict_of("G7", a=set_a(runs)), "no data")

    def test_only_a_hit_inside_the_kill_s_own_pull_counts(self):
        earlier = dict(wipes=("altairus",), breaths=("wipe",))
        self.assertIn("run A1: 5 finished", self.check("pass", 2, **earlier).detail)
        self.assertNotIn("finished", self.check("pass", 2, wipes=("altairus",), breaths=("wipe", "kill")).detail)
        self.check("no data", 3, **earlier)
        self.check("no data", 3, breaths=(), at={"altairus": BREATH})
        self.check("no data", 3, breaths=(), at={"b": BREATH})

    def test_another_spell_s_hit_or_a_torn_one_records_no_breath(self):
        for bad in (BREATH[0].replace("88308", "88357"), BREATH[0].replace("role=tank", "role=pet")):
            log = [bad if line in BREATH else line for line in run_lines()]
            self.check("no data", 3, log=log)

    def test_a_torn_hit_hides_no_good_one_of_the_same_pull(self):
        torn = BREATH[0].replace("role=tank", "role=pet")
        log = [x for line in run_lines() for x in ((torn, line) if line in BREATH else (line,))]
        got = self.check("pass", 2, log=log)
        self.assertNotIn("no 88308 hit", got.detail)

    def test_a_kill_without_a_finished_breath_owes_no_line(self):
        got = self.check("pass", 9, breaths=(), mech={"alt_breath_done": 0})
        self.assertNotIn("88308 hit", got.detail)

    def test_a_broken_clause_fails_without_the_line_too(self):
        for clause in ("alt_blast_hits", "alt_breath_others"):
            got = self.check("fail", 3, breaths=(), mech={clause: 1})
            self.assertIn("10 of 10 kills read", got.detail)

    def test_every_row_says_how_many_kills_were_read(self):
        got = self.check("pass", 2, mech={"asa_fields": 0})
        self.assertEqual(got.detail.count("10 of 10 kills read"), 2)
        self.assertEqual(got.detail.count("8 of 10 kills read"), 1)
        self.assertIn("9 of 9 kills read", self.check("pass", 1, skip=("asaad",)).detail)

    def test_a_run_without_the_kill_counts_against_its_row(self):
        self.check("pass", 2, skip=("asaad",))
        self.check("fail", 3, skip=("asaad",))

    def test_a_known_fail_beats_an_unread_run(self):
        runs = every_index(dict(mech={"asa_supremacy_hits": 1}), (0, 1, 2)) | {3: dict(mech=False)}
        self.assertEqual(verdict_of("G7", a=set_a(runs)), "fail")


class LegsTest(GateCase):
    """C1, every run of A and B: nobody on B before Ertan's done, nobody on C before Altairus's."""
    GATE = "C1"

    def test_a_member_on_b_before_ertan_s_done_fails(self):
        for where in ("a", "b"):
            self.check("fail", where=where, at={"a": [island(103, "b", live=0)]})

    def test_a_member_on_c_before_altairus_s_done_fails(self):
        self.check("fail", at={"a": [island(103, "c", live=0)]})
        self.check("fail", at={"ertan": [island(103, "c", live=0)]})
        self.check("fail", at={"b": [island(103, "c", live=0)]})

    def test_the_judge_reads_the_legs_from_the_done_lines_never_the_line_s_word(self):
        """R14: a line calling a leg live before its boss's done is still early; one calling it shut after is a
        disagreement, no data."""
        self.check("fail", at={"a": [island(103, "b", live=1)]})
        self.check("no data", at={"b": [island(103, "b", live=0)]})

    def test_empty_hulls_are_no_data_never_a_pass(self):
        """With no hulls no member is ever on an island, so no line is written."""
        self.check("no data", 10, arrive=[], legs={"b": [], "c": []})
        self.check("no data", arrive=[], legs={"b": [], "c": []})

    def test_each_member_is_seen_on_a_and_a_clear_on_b_and_c(self):
        self.check("no data", arrive=[island(m, "a") for m in PARTY[:4]], legs={"b": [], "c": []})
        through = [line for m in PARTY for line in (slip(30004, m), port(m, "a", "l1"), land(m, "l1"))]
        self.check("no data", legs={"b": through})
        self.check("pass", skip=("asaad", "altairus", "stay"))

    def test_every_member_seen_must_be_seen_on_a(self):
        four = {"b": [line for m in PARTY[:4] for line in cross(30004, m, "a")],
                "c": [line for m in PARTY[:4] for line in cross(30005, m, "b")]}
        self.check("no data", arrive=[island(m, "a") for m in PARTY[:4]], legs=four)
        self.check("no data", at={"b": [island(106, "b")]})

    def test_a_clear_with_nobody_seen_on_c_is_no_data(self):
        unseen = [line for m in PARTY for line in (slip(30005, m), port(m, "b", "l2"), land(m, "l2"))]
        self.check("no data", legs={"c": unseen})

    def test_b_and_c_are_stood_on_in_nine_of_set_a_s_runs(self):
        """Rule A: runs that never leave A can't show anyone early."""
        self.check("pass", 1, skip=("altairus", "asaad"))
        self.check("no data", 2, skip=("altairus", "asaad"))
        self.check("no data", 10, skip=("asaad", "altairus", "stay"))
        straight = [line for m in PARTY for line in cross(30008, m)]  # from A to C: B is never stood on
        self.check("no data", 2, skip=("asaad",), legs={"b": [], "c": straight})
        self.check("pass", 5, where="b", skip=("altairus", "asaad"))

    def test_a_malformed_position_line_is_no_data_beside_which_a_fail_stands(self):
        self.check("no data", at={"end": ["dojo_vp_island guid=x island=b live=1 ms=1"]})
        self.check("fail", at={"a": ["dojo_vp_island guid=x island=b live=1 ms=1", island(103, "b", live=0)]})

    def test_a_kill_without_its_done_line_leaves_the_legs_unread(self):
        """Nothing says when that leg opened, so nobody can be called early."""
        log = [line for line in run_lines() if not line.startswith("vp_encounter boss=altairus")]
        self.check("no data", log=log)
        self.assertEqual(verdict_of("C10", a=set_a({0: dict(log=log)})), "no data")

    def test_a_known_fail_beats_an_unread_run(self):
        runs = {0: dict(at={"a": [island(103, "b", live=0)]}), 1: dict(mech=False, encounter=False)}
        self.assertEqual(verdict_of("C1", a=set_a(runs)), "fail")

    def test_the_failing_run_is_named(self):
        got = judged(b=set_b({3: dict(at={"a": [island(103, "b", live=0)]})}))["C1"]
        self.assertIn("run B4", got.detail)


class CatchTest(GateCase):
    """C2, every catch of A and B: on the spot of the island the member fell from, or A's while that leg is shut."""
    GATE = "C2"

    def test_a_box_and_a_hang_on_each_island(self):
        for point, where in (("a", "a"), ("b", "b"), ("c", "c")):
            for via in ("box", "hang"):
                with self.subTest(where=where, via=via):
                    self.check("pass", at={point: caught(102, where, via)})

    def test_a_catch_off_its_island_s_spot_fails(self):
        self.check("fail", at={"b": caught(102, "b", spot="l2")})  # the port went elsewhere
        self.check("fail", at={"b": caught(102, "b", lands="a", spot="a")})  # the box is B's, the member lands on A
        self.check("fail", at={"b": caught(102, "b", lands="c", spot="l1")})  # the line and the port disagree
        self.check("pass", at={"b": caught(102, "b", dist="5.00")})
        self.check("fail", at={"b": caught(102, "b", dist="5.01")})
        self.check("fail", at={"b": caught(102, "b", dist="na")})
        self.check("fail", where="b", at={"c": caught(102, "c", dist="9.00")})

    def test_an_island_whose_leg_is_shut_lands_on_a(self):
        self.check("pass", at={"a": caught(102, "b", came_from="a", lands="a")})
        self.check("fail", at={"a": caught(102, "b", came_from="a")})
        self.check("pass", at={"b": caught(102, "c", came_from="b", lands="a")})
        self.check("fail", at={"b": caught(102, "c", came_from="b", lands="b")})

    def test_a_hang_returns_to_the_last_grounded_island_and_a_with_none(self):
        self.check("fail", at={"b": caught(102, "b", "hang", came_from="a")})
        self.check("pass", at={"b": caught(102, "a", "hang", came_from="na")})

    def test_a_box_catch_goes_by_the_box_never_the_last_island(self):
        self.check("pass", at={"c": caught(102, "b", came_from="c")})

    def test_a_catch_without_its_port_or_its_landing_is_no_data(self):
        self.check("no data", at={"b": [catch(102, "b", "box")]})  # its last port is the slipstream's
        self.check("no data", at={"b": caught(102, "b")[:2]})
        self.check("no data", at={"end": caught(102, "c")[:2]})  # and no later port to show it
        self.check("no data", at={"b": [port(102, "b", "l1", "b"), catch(102, "b", "box"), catch(102, "b", "box"),
                                        land(102, "l1")]})
        self.check("no data", at={"b": [port(102, "b", "l1", "b"), land(102, "l1"), catch(102, "b", "box")]})
        self.check("no data", at={"b": [port(102, "b", "l1", "b"), catch(102, "b", "box"), land(102, "l2")]})
        self.check("no data", at={"b": [land(102, "l1")]})  # its port's landing was read already
        self.check("no data", at={"b": [*caught(102, "b"), catch(102, "b", "box")]})  # one port, two catches
        self.check("no data", at={"b": [port(102, "b", "l1"), catch(102, "b", "box"), land(102, "l1")]})  # no box

    def test_nobody_floats_over_the_void_past_5_s(self):
        self.check("pass", mech=dict(void_ms_max=5000))
        self.check("fail", mech=dict(void_ms_max=5001))
        self.check("fail", where="b", mech=dict(void_ms_max=6000))

    def test_sets_without_a_catch_say_so_and_rest_on_s10_s_placements(self):
        """Rule A: a clean set has nobody to catch, so what it shows is S10's. Without S10 it shows nothing, and says it
        by itself, whatever stands beside it."""
        self.assertIn("no catch in the sets, S10 has 6; nobody past 5 s", judged()["C2"].detail)
        one = judged(set_a({0: dict(at={"b": caught(102, "b")})}))["C2"]
        self.assertIn("all 1 catches on their spots; nobody past 5 s", one.detail)
        clean_runs = [vp._Parsed.of(r, f"A{i}") for i, r in enumerate(set_a(), 1)]
        with_one = [vp._Parsed.of(r, f"A{i}") for i, r in enumerate(set_a({0: dict(at={"b": caught(102, "b")})}), 1)]
        past = [vp._Parsed.of(r, f"A{i}") for i, r in enumerate(set_a({0: dict(mech=dict(void_ms_max=5001))}), 1)]
        for stimuli in ({}, {"box": []}, {"box": box(6477, "client", live=0)}, {"box": box(6477, "client", in_box=0)}):
            with self.subTest(stimuli=stimuli):
                self.assertIsNone(vp._catches(clean_runs, stimuli)[0][0])
                self.assertTrue(vp._catches(with_one, stimuli)[0][0])
                self.assertIs(vp._catches(past, stimuli)[0][0], False)
        self.assertTrue(vp._catches(clean_runs, clean())[0][0])

    def test_a_run_without_a_mech_line_is_no_data_and_a_bad_catch_in_it_fails(self):
        self.check("no data", mech=False)
        self.check("fail", mech=False, at={"b": caught(102, "b", dist="9.00")})


class GalesTest(GateCase):
    """C3 over set A: nobody caught from or to B before Altairus's first engage, in 8 of 10."""
    GATE = "C3"

    def test_a_catch_on_b_before_altairus_in_eight_of_ten(self):
        self.check("pass", 2, at={"b": caught(102, "b")})
        self.check("fail", 3, at={"b": caught(102, "b")})
        self.check("fail", 3, at={"b": caught(102, "b", "hang")})

    def test_a_catch_on_a_or_after_the_engage_is_no_gale(self):
        self.check("pass", 10, at={"a": caught(102, "a")})
        self.check("pass", 10, at={"altairus": caught(102, "b")})

    def test_from_b_and_to_b_both_count(self):
        self.check("fail", 3, at={"b": caught(102, "c", came_from="b", lands="a")})  # C's leg is shut: back on A
        self.check("fail", 3, at={"b": caught(102, "b", came_from="a")})
        self.check("fail", 3, at={"b": [catch(102, "b", "box")]})  # its port missing, the island known
        self.check("no data", 3, at={"a": [catch(102, "a", "box")]})  # from where, nothing says

    def test_the_crossing_ends_at_his_first_engage(self):
        late = [enc("altairus", "engage"), enc("altairus", "wipe", 9000, 0, 5), *caught(102, "b")]
        self.check("pass", 10, at={"b": late})

    def test_a_run_that_never_pulled_altairus_did_not_cross(self):
        self.check("pass", 2, skip=("altairus", "asaad"))
        self.check("fail", 3, skip=("altairus", "asaad"))

    def test_the_floors_gate_only_a_pass(self):
        for floor in ("gale_casts", "gale_quiets"):
            self.check("pass", 2, mech={floor: 0})
            self.check("no data", 3, mech={floor: 0})
            self.check("fail", 3, mech={floor: 0}, at={"b": caught(102, "b")})
            self.check("pass", 10, mech={floor: 1})

    def test_set_b_is_not_read(self):
        self.check("pass", 5, where="b", at={"b": caught(102, "b")})


class SummonsTest(GateCase):
    """C5, every kill of A and B: none of the boss's summons alive 5 s after its done."""
    GATE = "C5"

    def test_each_boss_s_summons(self):
        for boss in BOSSES:
            for where in ("a", "b"):
                with self.subTest(boss=boss, where=where):
                    self.check("fail", where=where, mech={f"summons_alive_5s_{boss}": 1})

    def test_the_floors_gate_only_a_pass(self):
        for floor, short, boss in (("summoned_ertan", 7, "ertan"), ("summoned_altairus", 0, "altairus"),
                                   ("summoned_asaad", 0, "asaad"), ("asa_stars", 0, "asaad")):
            with self.subTest(floor=floor):
                self.check("no data", mech={floor: short})
                self.check("fail", mech={floor: short, f"summons_alive_5s_{boss}": 2})

    def test_g7_s_other_floors_say_nothing_about_summons(self):
        for floor in ("alt_safe_10s", "alt_breaths", "alt_winds", "ert_auras", "asa_supremacies"):
            for where in ("a", "b"):
                self.check("pass", where=where, mech={floor: 0})

    def test_a_kill_before_the_first_star_is_due_is_not_read(self):
        """The 39 Storm Targets come at engage, so only the star's own count shows that one came: 10 s in."""
        quick = dict(kill_ms={"asaad": 11999}, mech={"asa_stars": 0})
        self.check("pass", **quick)
        self.check("no data", 2, **quick)  # rule E: nine of set A's must be read
        self.check("no data", kill_ms={"asaad": 12000}, mech={"asa_stars": 0})
        self.check("fail", kill_ms={"asaad": 11999}, mech={"asa_stars": 0, "summons_alive_5s_asaad": 1})

    def test_nine_of_set_a_s_runs_must_have_the_kill(self):
        """Rule E: a run without it is left out, and at most one of set A's may be."""
        self.check("pass", skip=("asaad",))
        self.check("no data", 2, skip=("asaad",))
        self.check("no data", 10, skip=("asaad",))
        self.check("pass", 5, where="b", skip=("asaad",))
        runs = every_index(dict(skip=("asaad",)), (0, 1)) | {2: dict(mech={"summons_alive_5s_asaad": 1})}
        self.assertEqual(verdict_of("C5", a=set_a(runs)), "fail")

    def test_a_kill_whose_lines_are_lost_is_unread_never_a_boss_not_reached(self):
        """Rule E: the run killed Ertan and wiped on Altairus. Only the mask still names the kill."""
        self.check("no data", log=only_the_mask_names_ertan())


class LootTest(GateCase):
    """C6, every kill of A and B: one item from Ertan's and Altairus's lists, two from Asaad's."""
    GATE = "C6"

    def test_the_drop_counts(self):
        for loot in ({"asaad": "55842"}, {"asaad": "55842,55844,55846"}, {"ertan": ""}, {"ertan": "55830,55831"},
                     {"altairus": ""}, {"altairus": "55835,55838"}):
            for where in ("a", "b"):
                with self.subTest(loot=loot, where=where):
                    self.check("fail", where=where, loot=loot)

    def test_an_item_from_another_list_fails(self):
        self.check("fail", loot={"ertan": "55835"})

    def test_a_dropped_id_fails_wherever_it_is_seen(self):
        self.assertEqual(vp.DROPPED, (52078, 52506, 63040, 65660, 71635, 71715))
        for dropped in vp.DROPPED:
            with self.subTest(dropped=dropped):
                self.check("fail", golds=(*GOLDS, f"dojo_vp_gold entry=45915 summon=0 copper=5000 items={dropped}"))
                self.check("fail", golds=(*GOLDS, f"dojo_vp_gold entry=45915 summon=1 copper=0 items={dropped}"))
        self.check("fail", encounter=False, loot={"asaad": "55842,52078"})

    def test_elite_gold_within_its_band_and_summons_set_aside(self):
        for copper, want in ((1673, "pass"), (1672, "fail"), (11712, "pass"), (11713, "fail")):
            self.check(want, golds=(f"dojo_vp_gold entry=45915 summon=0 copper={copper} items=",))
        self.check("pass", golds=(*GOLDS, "dojo_vp_gold entry=45915 summon=1 copper=0 items="))

    def test_the_band_holds_the_elites_that_pay_and_the_others_are_set_aside(self):
        """A Lurking Tempest or a Howling Gale is placed and elite, and pays nothing by design."""
        self.assertEqual(vp.PAYERS, (45477, 45912, 45915, 45917, 45919, 45922, 45924, 45926, 45928, 45930, 45935))
        for entry in vp.PAYERS:
            self.check("fail", golds=(*GOLDS, f"dojo_vp_gold entry={entry} summon=0 copper=0 items="))
        for entry in (45704, 45572):
            other = f"dojo_vp_gold entry={entry} summon=0 copper=0 items="
            got = self.check("pass", golds=(*GOLDS, other))
            self.assertIn("elites that pay nothing set aside 1", got.detail)
            self.check("fail", golds=(*GOLDS, other + "52078"))
            only = [other]
            self.assertEqual(verdict_of("C6", a=set_a(golds=only), b=set_b(golds=only)), "no data")

    def test_an_item_not_installed_fails_and_no_item_table_is_no_data(self):
        self.assertEqual(verdict_of("C6", items=INSTALLED - {55842}), "fail")
        self.assertEqual(verdict_of("C6", items=None), "no data")

    def test_an_empty_population_is_no_data(self):
        self.assertEqual(verdict_of("C6", a=set_a(golds=()), b=set_b(golds=())), "no data")
        self.assertEqual(verdict_of("C6", b=set_b(golds=())), "pass")
        got = judged(a=set_a(golds=()))["C6"]  # with all of set A's lost, set B's passed the bar
        self.assertEqual(got.verdict, "no data", got.detail)
        self.assertIn("no elite gold in set A", got.detail)
        self.assertEqual(verdict_of("C6", a=set_a(golds=(), loot={"ertan": ""})), "fail")
        none = dict(skip=BOSSES, wipes=("ertan",))
        self.assertEqual(verdict_of("C6", a=set_a(**none), b=set_b(**none)), "no data")

    def test_each_boss_s_kill_in_nine_of_set_a_s_runs(self):
        self.check("pass", skip=("asaad",))
        self.check("no data", 2, skip=("asaad",))
        self.check("pass", 5, where="b", skip=("asaad",))

    def test_a_kill_only_the_mask_still_names_is_unread_never_a_boss_not_reached(self):
        """Rule E: all of a boss's lines lost from a whole span is a run that did get there and can't be read."""
        for where in ("a", "b"):
            for boss in BOSSES:
                with self.subTest(where=where, boss=boss):
                    log = [line for line in run_lines() if f"boss={boss}" not in line]
                    self.assertIn("dojo_vp_mech", log[-1])
                    self.assertIn(boss, self.check("no data", where=where, log=log).detail)

    def test_without_its_mask_a_run_may_have_lost_a_boss_s_lines(self):
        """Without a readable done mask nothing tells a loss from a boss not reached."""
        for mech in (False, dict(done_mask="x")):
            with self.subTest(mech=mech):
                gate = judged(a=set_a({4: dict(skip=("asaad",), mech=mech)}))["C6"]
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertIn("no done mask tells whether asaad was killed", gate.detail)
                self.assertEqual(verdict_of("C6", a=set_a({4: dict(mech=mech)})), "pass")

    def test_a_crashed_run_has_no_line_and_leaves_these_bars_no_data(self):
        """It is a failed run, not a missing one, only for G2 and G3."""
        got = judged(a=set_a({4: CRASHED}))
        self.assertEqual({name: got[name].verdict for name in ("G2", "C1", "C5", "C6", "C7", "C8", "C10")},
                         {"G2": "pass", **dict.fromkeys(("C1", "C5", "C6", "C7", "C8", "C10"), "no data")})

    def test_a_wrong_drop_fails_beside_a_kill_whose_lines_are_lost(self):
        log = [line for line in run_lines(loot={"ertan": "1"}) if "boss=asaad" not in line]
        self.check("fail", log=log)
        lost = dict(log=[line for line in run_lines() if "boss=asaad" not in line])
        self.assertEqual(verdict_of("C6", a=set_a({0: lost, 1: dict(loot={"ertan": "1"})})), "fail")

    def test_the_lists_are_the_batch(self):
        batch = json.loads(ITEMS.read_text(encoding="utf-8"))
        self.assertEqual(batch["map"], vp.MAP)
        self.assertEqual({b: tuple(i["id"] for i in row["items"]) for b, row in zip(BOSSES, batch["bosses"])}, vp.LOOT)
        self.assertEqual({b: row["drops"] for b, row in zip(BOSSES, batch["bosses"])}, vp.DROPS)
        self.assertFalse(set(vp.DROPPED) & INSTALLED)


class TrashTest(GateCase):
    """C7, every run of A and B: after a boss's done nothing of its group comes back."""
    GATE = "C7"

    def test_a_new_creature_of_the_dead_boss_s_group_fails(self):
        for boss in BOSSES:
            for where in ("a", "b"):
                self.check("fail", where=where, at={"end": [back(boss)]})

    def test_the_floor_is_dead_trash(self):
        for boss in BOSSES:
            self.check("no data", mech={f"trash_dead_{boss}": 0})
            self.check("fail", mech={f"trash_dead_{boss}": 0}, at={"end": [back(boss)]})
            self.check("pass", mech={f"trash_dead_{boss}": 1})

    def test_a_kill_whose_lines_are_lost_is_unread_never_a_boss_not_reached(self):
        """Rule E, as in C5. A creature of his group that came back still fails."""
        self.check("no data", log=only_the_mask_names_ertan())
        self.check("fail", log=only_the_mask_names_ertan() + [back("ertan")])

    def test_the_dead_must_not_be_due_back(self):
        """Rule A: a respawn takes 2 hours and a run 50 minutes, so the timer is read, not only the guids."""
        for boss in BOSSES:
            for where in ("a", "b"):
                self.check("fail", where=where, mech={f"trash_due_{boss}": 1})

    def test_nine_of_set_a_s_runs_must_have_the_kill(self):
        self.check("pass", skip=("asaad",))
        self.check("no data", 2, skip=("asaad",))

    def test_trash_that_dies_after_its_boss_must_not_be_due_back_either(self):
        """The done handles the trash dead by then; one that dies later has its own code path."""
        for where in ("a", "b"):
            self.check("fail", where=where, mech=dict(trash_due_end=1))
        self.check("fail", skip=("asaad", "altairus"), mech=dict(trash_due_end=1))
        self.check("no data", mech=dict(trash_due_end="na"))

    def c7(self, late=None, stimuli=None, **s5):
        """C7 with `late` deaths after their boss in each run of both sets (one in each by default), and S5's rows."""
        mech = None if late is None else dict(trash_dead_end=90 + late)
        restarts = {"restart": [slip(30004, 9), restart("ertan", **s5), slip(30005, 9), restart("altairus", **s5)]}
        return judged(a=set_a(mech=mech), b=set_b(mech=mech),
                      stimuli=clean(**(restarts if stimuli is None else stimuli)))["C7"]

    def test_the_dead_at_the_end_are_never_fewer_than_at_the_dones(self):
        """27, 26 and 37 were dead at the three dones: fewer at the end is a log that contradicts itself."""
        for where in ("a", "b"):
            self.check("pass", where=where, mech=dict(trash_dead_end=90))
            self.check("no data", where=where, mech=dict(trash_dead_end=89))
            self.check("fail", where=where, mech=dict(trash_dead_end=89, trash_due_end=1))
        self.check("pass", skip=("asaad",), mech=dict(trash_dead_end=53))
        self.check("no data", skip=("asaad",), mech=dict(trash_dead_end=52))

    def test_a_late_death_must_have_been_seen_somewhere(self):
        """Rule A: none due back means nothing when none died after its boss. S5 kills one, however tidy the party."""
        self.assertEqual(self.c7(late=0, late_dead=0).verdict, "no data")
        self.assertEqual(self.c7(late=0).verdict, "pass")
        self.assertEqual(self.c7(late=1, late_dead=0).verdict, "pass")
        for gone in ({"restart": []}, {"restart": [restart("ertan", late_dead="x")]}):
            self.assertEqual(self.c7(late=0, stimuli=gone).verdict, "no data")
            self.assertEqual(self.c7(late=1, stimuli=gone).verdict, "pass")

    def test_the_late_death_s5_makes_is_read_the_same_way(self):
        self.assertEqual(self.c7(late_due=1).verdict, "fail")
        self.assertEqual(self.c7(late=0, late_due=1).verdict, "fail")

    def test_the_late_deaths_are_printed(self):
        self.assertIn("17 died after their boss, 2 of them in S5", self.c7().detail)
        self.assertIn("0 died after their boss, 0 of them in S5", self.c7(late=0, late_dead=0).detail)

    def test_a_run_that_contradicts_itself_adds_no_late_death(self):
        """Fourteen tidy runs and one with 40 dead too few: S5's two are all there is."""
        got = judged(a=set_a({0: dict(mech=dict(trash_dead_end=50))}, mech=dict(trash_dead_end=90)),
                     b=set_b(mech=dict(trash_dead_end=90)))["C7"]
        self.assertEqual(got.verdict, "no data")
        self.assertIn("2 died after their boss", got.detail)

    def test_a_kill_whose_encounter_lines_break_off_is_no_data_not_a_crash(self):
        """The done lines and the mech line are matched only when both are whole."""
        lines = run_lines(skip=("altairus", "asaad"), mech={k: "na" for k in KILL["ertan"]} | dict(done_mask=0))
        self.check("no data", log=[*lines, enc("ertan", "done", 1000)])

    def test_a_line_for_a_boss_without_his_done_is_a_breach(self):
        """The observer writes it only after he died: his lines are lost, and a creature did come back."""
        self.check("fail", skip=("asaad",), at={"end": [back("asaad")]})

    def test_a_creature_back_fails_in_a_run_without_its_mech_line(self):
        self.check("fail", mech=False, at={"end": [back("ertan")]})


class CurrentsTest(GateCase):
    """C8: 10 s after Altairus's fight none of the four Air Currents holds 88244, and all four are the ones he had at
    engage."""
    GATE = "C8"

    def test_the_kill_pull(self):
        self.check("fail", currents_lines=[currents(carrying=1)])
        self.check("fail", currents_lines=[currents(changed=1)])
        self.check("fail", where="b", currents_lines=[currents(changed=4)])

    def test_a_wiped_pull_s_line_fails_too(self):
        wiped = dict(wipes=("altairus",))
        self.check("pass", **wiped, currents_lines=[currents(1, "wipe"), currents(2)])
        self.check("fail", **wiped, currents_lines=[currents(1, "wipe", carrying=1), currents(2)])
        self.check("fail", **wiped, currents_lines=[currents(1, "wipe", changed=1), currents(2)])

    def test_a_wiped_pull_needs_its_line_when_another_pull_follows(self):
        """Registered "after his done or fail". A wipe that ends the run may leave no 10 s to read, and is counted."""
        wiped = dict(wipes=("altairus",))
        self.check("no data", **wiped, currents_lines=[currents(2)])
        self.check("no data", where="b", **wiped, currents_lines=[currents(2)])
        last = dict(skip=("altairus", "asaad"), **wiped)
        self.assertIn("1 wiped pulls without their line", self.check("pass", **last).detail)
        got = self.check("pass", **last, at={"end": [currents(1, "wipe")]})
        self.assertIn("0 wiped pulls without their line", got.detail)
        self.check("fail", **last, at={"end": [currents(1, "wipe", carrying=1)]})

    def test_nine_of_set_a_s_runs_must_have_the_kill(self):
        self.check("pass", skip=("altairus", "asaad"))
        self.check("no data", 2, skip=("altairus", "asaad"))
        self.check("pass", 2, skip=("asaad",))  # Altairus's kill only
        past = self.check("no data", skip=("altairus",))
        self.assertIn("altairus has no kill, but the run got to asaad", past.detail)

    def test_a_kill_whose_lines_are_lost_is_unread_never_a_boss_not_reached(self):
        """Rule E: the mask still names his kill, or there is no mask to tell."""
        lost = [x for x in run_lines() if "boss=altairus" not in x and not x.startswith("dojo_vp_currents")]
        self.check("no data", log=lost)
        self.check("no data", skip=("altairus", "asaad"), mech=False)
        self.check("no data", log=[x for x in lost if not x.startswith("dojo_vp_mech")])

    def test_the_floor_is_a_wind(self):
        self.check("no data", mech=dict(alt_winds=0))
        self.check("fail", mech=dict(alt_winds=0), currents_lines=[currents(carrying=1)])

    def test_a_kill_needs_its_one_line(self):
        self.check("no data", currents_lines=[])
        self.check("no data", currents_lines=[currents(1, "wipe")])
        self.check("no data", currents_lines=[currents(1), currents(2)])
        self.check("no data", currents_lines=[currents(1), currents(1)])
        self.check("no data", skip=("altairus", "asaad"), at={"end": [currents()]})


class CrossingsTest(GateCase):
    """C10 over A and B: every crossing is the member's own live slipstream, or in at most one run a named fallback."""
    GATE = "C10"

    @staticmethod
    def leg(trigger, came_from, last):
        """Four members through the slipstream, the fifth as given."""
        return [line for m in PARTY[:4] for line in cross(trigger, m, came_from)] + list(last)

    def test_the_shortcuts_count(self):
        late = [*cross(30007, 105, "a")]
        self.check("pass", 10, legs={"b": self.leg(30004, "a", late), "c": self.leg(30005, "b", cross(30008, 105))})

    def test_a_crossing_without_its_live_slipstream_fails(self):
        for last in ([island(105, "c")],  # walked, or moved unseen
                     [port(105, "b", "l2"), land(105, "l2"), island(105, "c")],  # a teleport nobody explained
                     [slip(30005, 105, "blocked"), port(105, "b", "l2"), island(105, "c")],
                     [slip(30005, 104), port(105, "b", "l2"), island(105, "c")],  # another member's
                     [slip(30004, 105), port(105, "b", "l2"), island(105, "c")],  # another leg's
                     [slip(30005, 105), port(105, "b", "other"), island(105, "c")],  # live, but it went elsewhere
                     [slip(30005, 105), *caught(105, "c", came_from="b"), island(105, "c")],  # live, then a catch
                     [*caught(105, "c", came_from="b"), island(105, "c")]):  # a box catch forward
            for where in ("a", "b"):
                with self.subTest(last=last, where=where):
                    self.check("fail", where=where, legs={"c": self.leg(30005, "b", last)})

    def test_one_teleport_explains_one_crossing(self):
        again = [*cross(30005, 105, "b"), island(105, "a"), island(105, "c")]
        self.check("fail", legs={"c": self.leg(30005, "b", again)})
        through = [*cross(30005, 105, "b"), island(105, "a"), *cross(30008, 105, "a")]
        self.check("pass", legs={"c": self.leg(30005, "b", through)})

    def test_a_live_line_left_over_explains_no_later_teleport(self):
        left = [slip(30005, 105), port(105, "b", "l2"), slip(30005, 105), land(105, "l2"), island(105, "c"),
                island(105, "a"), port(105, "a", "l2"), land(105, "l2"), island(105, "c")]
        self.check("fail", legs={"c": self.leg(30005, "b", left)})

    def test_a_member_first_seen_past_a_crossed_too(self):
        self.check("fail", arrive=[island(m, "a") for m in PARTY[:4]],
                   legs={"b": self.leg(30004, "a", [island(105, "b")])})

    def test_a_live_line_repeated_in_the_box_is_one_crossing(self):
        twice = [slip(30005, 105), slip(30005, 105), port(105, "b", "l2"), land(105, "l2"), island(105, "c")]
        self.check("pass", legs={"c": self.leg(30005, "b", twice)})

    def test_going_back_is_no_crossing(self):
        self.check("pass", at={"end": [slip(30006, 105), port(105, "c", "arrival"), land(105, "arrival"),
                                       island(105, "a")]})

    def test_one_run_of_the_fifteen_may_have_a_named_fallback(self):
        moved = dict(dc=(fallback(105),), legs={"c": self.leg(30005, "b", [port(105, "b", "l2"), land(105, "l2"),
                                                                           island(105, "c")])})
        got = self.check("pass", **moved)
        self.assertIn("run A1", got.detail)
        self.assertEqual(verdict_of("C10", a=set_a(every_index(moved, (0, 1)))), "fail")
        self.assertEqual(verdict_of("C10", a=set_a({0: moved}), b=set_b({0: moved})), "fail")

    def test_a_fallback_names_its_own_member_and_leg(self):
        last = [port(105, "b", "l2"), land(105, "l2"), island(105, "c")]
        for line in (fallback(104), fallback(105, 30004)):
            self.check("fail", dc=(line,), legs={"c": self.leg(30005, "b", last)})

    def test_one_fallback_names_one_crossing(self):
        last = [port(105, "b", "l2"), land(105, "l2"), island(105, "c")]
        self.check("fail", dc=(fallback(105),), legs={"c": self.leg(30005, "b", [*last, island(105, "a"), *last])})

    def test_never_live_early_needs_a_slipstream_that_turned_someone_away(self):
        """Rule A: S7's blocked line shows it, or one in a run."""
        untried = clean(followers=[followers()])
        self.assertEqual(verdict_of("C10", stimuli=untried), "no data")
        let_in = clean(followers=[slip(30004, 9), followers()])
        self.assertEqual(verdict_of("C10", stimuli=let_in), "no data")
        tried = set_a({4: dict(at={"a": [slip(30004, 101, "blocked")]})})
        self.assertEqual(verdict_of("C10", stimuli=untried, a=tried), "pass")
        self.assertEqual(verdict_of("C10", stimuli=untried, a=set_a({4: dict(at={"a": [slip(30004, 101)]})})), "fail")
        late = set_a({4: dict(at={"end": [slip(30004, 101, "blocked")]})})
        self.assertEqual(verdict_of("C10", stimuli=untried, a=late), "no data")

    def test_a_live_line_before_its_boss_s_done_fails(self):
        for point, trigger in (("a", 30004), ("a", 30007), ("b", 30005), ("b", 30008), ("c", 30006)):
            before = {"c": "altairus"}.get(point, point)  # 30006 opens at Asaad's done, after everyone is on C
            with self.subTest(trigger=trigger):
                self.check("fail", at={before: [slip(trigger, 101)]})
                self.check("pass", at={before: [slip(trigger, 101, "blocked")]})

    def test_nine_of_set_a_s_runs_show_a_crossing_on_each_leg(self):
        self.check("pass", 1, skip=("altairus", "asaad"))
        self.check("no data", 2, skip=("altairus", "asaad"))
        self.check("pass", 5, where="b", skip=("altairus", "asaad"))
        straight = [line for m in PARTY for line in cross(30008, m)]  # from A to C, no crossing to B
        self.check("no data", 2, legs={"b": [], "c": straight})

    def test_how_many_of_the_five_crossed_is_printed_never_judged(self):
        alone = {"b": cross(30004, 101, "a"), "c": cross(30005, 101, "b")}
        got = judged(a=set_a({2: dict(legs=alone)}))
        self.assertEqual((got["C1"].verdict, got["C10"].verdict), ("pass", "pass"))
        self.assertIn("members across to b 1-5, to c 1-5", got["C10"].detail)
        self.assertIn("members on b 1-5, on c 1-5", got["C1"].detail)
        self.assertIn("members across to b 5, to c 5", judged()["C10"].detail)
        self.assertIn("members on b 5, on c 5", judged()["C1"].detail)
        back = {"b": [line for m in PARTY[1:] for line in cross(30004, m)],
                "c": [*cross(30008, PARTY[0]), island(PARTY[0], "b"), *(x for m in PARTY[1:] for x in cross(30005, m))]}
        got = judged(a=set_a({2: dict(legs=back)}))  # one went from A to C, then down to B: on B, never across to it
        self.assertIn("members on b 5, on c 5", got["C1"].detail)
        self.assertIn("members across to b 4-5, to c 5", got["C10"].detail)

    def test_without_dungeon_clear_s_lines_a_run_is_no_data(self):
        self.check("no data", dc=None)
        self.check("no data", dc=("[DC:Tank] VortexPinnacle \u2014 hook 90 fallback: guid=105",))
        self.check("no data", dc=None, legs={"c": self.leg(30005, "b", [island(105, "c")])})
        self.check("fail", dc=None, at={"a": [slip(30004, 101)]})

    def test_an_unknown_slipstream_is_malformed(self):
        self.check("no data", at={"end": [slip(30009, 101)]})


class LinesTest(unittest.TestCase):
    """The contract's shape: what no run can write makes the run unread, never a pass."""

    def test_na_exactly_without_the_kill(self):
        for boss in BOSSES:
            for name in KILL[boss]:
                with self.subTest(name=name):
                    odd = every_index(dict(mech={name: "na"}), (0, 1, 2))
                    self.assertEqual(verdict_of("G7", a=set_a(odd)), "no data")
        odd = dict(skip=("asaad",), mech=dict(asa_fields=1))
        self.assertEqual(verdict_of("G5", a=set_a({0: odd})), "no data")

    def test_the_fields_are_pinned(self):
        self.assertEqual(vp.KILL_FIELDS, {b: tuple(fields) for b, fields in KILL.items()})
        self.assertEqual(tuple(name for name, _ in vp.RUN_FIELDS), tuple(RUN_FIELDS))
        self.assertEqual((vp.OPEN_TAG, vp.MECH_TAG), ("dojo_vp_open", "dojo_vp_mech"))

    def test_two_mech_lines_or_none_is_no_data(self):
        for over in (dict(mech=False), dict(at={"end": [mech_line(MECH)]})):
            self.assertEqual(verdict_of("G2", a=set_a(every_index(over, (0, 1)))), "no data")

    def test_encounter_lines_out_of_order_are_malformed(self):
        for bad in ([enc("ertan", "engage"), enc("ertan", "engage")], [enc("ertan", "wipe")],
                    [enc("ertan", "engage"), enc("ertan", "done", 160000)]):
            self.assertEqual(verdict_of("G4", a=set_a({0: dict(at={"end": bad})})), "no data")

    def test_a_kill_without_its_fight_or_loot_line_is_no_data(self):
        for tag, gate in (("dojo_vp_fight boss=asaad", "G6"), ("dojo_vp_loot boss=asaad", "C6")):
            log = [line for line in run_lines() if not line.startswith(tag)]
            self.assertEqual(verdict_of(gate, a=set_a({0: dict(log=log)})), "no data")

    def test_a_run_the_runner_could_not_assemble_is_named(self):
        got = judged(a=set_a({3: dict(log=[], no_lines="instance 7: no span")}))
        for name in ("G4", "C1", "C2", "C5", "C6", "C7", "C8", "C10"):
            self.assertEqual(got[name].verdict, "no data", name)
        self.assertIn("instance 7: no span", got["C1"].detail)


class XpTest(unittest.TestCase):
    """G10, S6's clear at 83: each judged member's five-member share is 30-36% of 1,738,600."""

    def g10(self, *lines, **kw):
        return verdict_of("G10", c=clear_83(xp=lines, **kw))

    def members(self, **over):
        return [xp_line(1, **over)] + [xp_line(m) for m in range(2, 6)]

    def test_inside_30_to_36_pct(self):
        for gained, want in ((521580, "pass"), (521579, "fail"), (625896, "pass"), (625897, "fail")):
            self.assertEqual(self.g10(*self.members(gained5=gained)), want, gained)

    def test_a_member_dead_at_a_paying_kill_is_not_judged(self):
        self.assertEqual(self.g10(*self.members(gained5=1000, dead_kills=1)), "pass")
        self.assertEqual(self.g10(*[xp_line(m, dead_kills=1) for m in range(1, 6)]), "no data")

    def test_a_line_without_its_member_or_paid_kills_is_damaged(self):
        """The Vortex Pinnacle's lines have always named both. One without them breaks the contract: no data, beside
        which another member's share still fails (2026-12-24)."""
        for name in ("member", "paying_kills", "dead_kills"):
            whole = [xp_line(m) for m in range(1, 6)]
            whole[4] = re.sub(rf" {name}=\S+", "", whole[4])
            self.assertEqual(self.g10(*whole), "no data", name)
            whole[0] = xp_line(1, gained5=100000)
            self.assertEqual(self.g10(*whole), "fail", name)

    def test_a_breach_fails_beside_another_line_that_cannot_be_read(self):
        """Review r1 of #820, M5: whatever is torn in one member's line, another member's share still counts."""
        for over, own in ((dict(dead_kills="x"), "no data"), (dict(gained="x"), "no data"), (dict(level=84), "no data"),
                          (dict(level="x"), "no data"), (dict(gained="1 gained=1"), "no data"),
                          (dict(member="x"), "fail"), (dict(member=1), "fail"), (dict(paying_kills=""), "fail")):
            for low, want in ((None, "no data"), (2, own), (3, "fail")):
                with self.subTest(over=over, low=low):
                    lines = [xp_line(**({"member": m} | ({"gained5": 100000} if m == low else {})
                                        | (over if m == 2 else {}))) for m in range(1, 6)]
                    self.assertEqual(self.g10(*lines), want)

    def test_a_line_too_many_is_no_data(self):
        """Five good lines don't make up for it: it may be one of theirs, written twice with another number."""
        for over in ({}, dict(dead_kills="x"), dict(gained="x"), dict(level=84), dict(level="x"), dict(member="x")):
            lines = [*(xp_line(m) for m in range(1, 6)), xp_line(**({"member": 2} | over))]
            self.assertEqual(self.g10(*lines), "no data", over)

    def test_a_dead_member_s_share_that_cannot_be_read_is_no_data_too(self):
        """Nobody judges it, but its line is damaged, and a damaged line never passes."""
        for torn in ("x", "na", ""):
            lines = [xp_line(m, **({"gained5": torn, "dead_kills": 1} if m == 2 else {})) for m in range(1, 6)]
            self.assertEqual(self.g10(*lines), "no data", torn)

    def test_a_damaged_share_of_five_is_na(self):
        """Coordinator, 2026-12-24: it takes a pass away and never hides another member's fail."""
        for torn in ("x", "", "-1", "56000O", "na", None):
            with self.subTest(torn=torn):
                lines = [xp_line(m, **({"gained5": torn} if m == 2 else {})) for m in range(1, 6)]
                if torn is None:
                    lines = [line.replace(" gained5=None", "") for line in lines]
                got = judged(c=clear_83(xp=lines))["G10"]
                self.assertEqual(got.verdict, "no data")
                self.assertIn("no share of five in 1 of 5 lines", got.detail)
                self.assertEqual(self.g10(*lines[:4], xp_line(5, gained5=100000)), "fail")
                self.assertEqual(self.g10(*lines[:4], xp_line(5, gained5=100000, dead_kills=1)), "no data")

    def test_what_is_missing_is_no_data(self):
        self.assertEqual(self.g10(*self.members()[:4]), "no data")
        self.assertEqual(self.g10(*self.members(), xp_line(5)), "no data")
        self.assertEqual(self.g10(*self.members(level=84)), "no data")
        self.assertEqual(self.g10(*self.members(), skip=("asaad",)), "no data")
        self.assertEqual(verdict_of("G10", c=[]), "no data")


class WatchTest(unittest.TestCase):
    """W reports, and never moves another gate."""

    def test_catches_by_island_and_way(self):
        got = judged(a=set_a({0: dict(at={"b": caught(102, "b") + caught(103, "b", "hang"),
                                          "c": caught(102, "c")})}))["W"]
        self.assertEqual(got.verdict, "report")
        for text in ("b box 1", "b hang 1", "c box 1"):
            self.assertIn(text, got.detail)

    def test_the_instance_s_oddities_are_counted(self):
        odd = ["vp_catch_noisland guid=102", "vp_relocate island=1 guid=103", "vp_relocate island=2 guid=104",
               "vp_save refused code=malformed"]
        got = judged(a=set_a({0: dict(at={"end": odd})}))["W"]
        for text in ("off every island 1", "relocated 2", "saves refused 1"):
            self.assertIn(text, got.detail)

    def test_hits_by_spell_and_role(self):
        hits = [f"dojo_vp_hit spell=88357 victim=2 role={role} src=43873 ms=9000 pct=12.50"
                for role in ("dps", "dps", "healer")]
        got = judged(a=set_a({0: dict(hits=hits)}))["W"]
        self.assertIn("88357 dps 2 healer 1", got.detail)
        odd = judged(a=set_a({0: dict(hits=[hits[0].replace("88357", "133")])}))["W"]
        self.assertIn("run A1", odd.detail)

    def test_the_bots_two_lines(self):
        bots = ("vp_radius_fallback spell=86292 effect=0 radius=50000 ceiling=60",
                "vp_hazard_step reason=least_bad bot=Orion hazard=86311 from=1.0 to=6.0",
                "vp_hazard_step reason=least_bad bot=Orion hazard=86311 from=1.0 to=6.0")
        got = judged(a=set_a({0: dict(bots=bots)}))["W"]
        for text in ("radius fallbacks 86292 1", "least bad steps 86311 2"):
            self.assertIn(text, got.detail)

    def test_no_bot_lines_is_said_never_read_as_none(self):
        got = judged(a=set_a({0: dict(bots=None)}))["W"]
        self.assertIn("run A1: no bot lines", got.detail)

    def test_the_watch_lines_never_change_a_verdict(self):
        odd = dict(bots=("vp_radius_fallback spell=x",),
                   at={"end": ["vp_catch_noisland guid=x", "vp_save refused code=", "vp_relocate island=9 guid=1"]})
        got = judged(a=set_a(every_index(odd, range(10))))
        self.assertEqual({n: g.verdict for n, g in got.items() if n != "W"}, {n: "pass" for n in vp.ORDER[:-1]})


class SoundMaskTest(unittest.TestCase):
    """Review r1 of #820, M8: the done mask leaves a run out of a boss's bars, so it is believed only in a whole mech
    line that agrees with itself and names every boss with a done line."""
    BARS = {"ertan": ("C5", "C6", "C7"), "altairus": ("C5", "C6", "C7", "C8"), "asaad": ("C5", "C6", "C7")}

    @staticmethod
    def lost(boss, mech):
        """A run that killed all three, with every line of this one lost."""
        his = dict(currents_lines=(), breaths=()) if boss == "altairus" else {}
        return dict(log=[x for x in run_lines(mech=mech, **his) if f"boss={boss}" not in x])

    def test_a_done_mask_that_cannot_be_true_tells_nothing(self):
        for boss, names in self.BARS.items():
            denies, none = 7 - (1 << BOSSES.index(boss)), dict.fromkeys(KILL[boss], "na")
            whole = {"done_mask": denies, **none, "trash_dead_end": 91 - KILL[boss][f"trash_dead_{boss}"]}
            for torn in ({k: v for k, v in whole.items() if k not in none}, whole | {"gale_hits": "x"},
                         whole | {"done_mask": denies | 8}, whole | {"done_mask": 0},
                         whole | {f"trash_due_{boss}": 0}):
                got = judged(a=set_a({4: self.lost(boss, torn)}))
                for name in names:
                    with self.subTest(boss=boss, name=name, mech={k: v for k, v in torn.items() if v != "na"}):
                        self.assertEqual(got[name].verdict, "no data", got[name].detail)
                        self.assertIn(f"no done mask tells whether {boss} was killed", got[name].detail)
            behind = BOSSES[BOSSES.index(boss) + 1:]
            for over, want, why in (
                    (self.lost(boss, whole), "no data",
                     f"but the run got to {behind[0]}" if behind else "is a success"),
                    (dict(skip=(boss, *behind)), "pass", "")):
                got = judged(a=set_a({4: over}))
                for name in names:
                    with self.subTest(boss=boss, name=name, want=want):
                        self.assertEqual(got[name].verdict, want, got[name].detail)
                        self.assertIn(why, got[name].detail)

    def test_it_never_hides_a_fail(self):
        torn = self.lost("ertan", {"done_mask": 6})
        self.assertEqual(verdict_of("C6", a=set_a({4: torn, 5: dict(loot={"asaad": "55842"})})), "fail")
        self.assertEqual(verdict_of("C7", a=set_a({4: torn, 5: dict(at={"end": [back("asaad")]})})), "fail")
        self.assertEqual(verdict_of("C5", a=set_a({4: torn, 5: dict(mech={"summons_alive_5s_asaad": 1})})), "fail")
        self.assertEqual(verdict_of("C8", a=set_a({4: self.lost("altairus", {"done_mask": 5}),
                                                   5: dict(currents_lines=[currents(carrying=1)])})), "fail")
        self.assertEqual(verdict_of("G2", a=set_a(every_index(self.lost("asaad", {"done_mask": 3}), (4, 5)))), "fail")


class LooseEndsTest(unittest.TestCase):
    """Gate rule H for G5: a wipe or a death that no line tells of would pass, so each run's lines have to agree."""

    def test_a_wipe_line_and_the_fight_line_s_wipe_have_to_agree(self):
        over = dict(skip=("asaad",), wipes=("asaad",))
        self.assertEqual(verdict_of("G5", a=set_a({0: over})), "pass")
        for gone in (("event=wipe",), ("result=wipe",), ("event=wipe", "result=wipe")):
            with self.subTest(gone=gone):
                log = [x for x in run_lines(**over) if not any(g in x for g in gone)]
                gate = judged(a=set_a({0: dict(log=log)}))["G5"]
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertRegex(gate.detail, "run 1: asaad (wiped|engaged) ")
                self.assertEqual(verdict_of("G5", a=set_a({0: dict(log=log)}, deaths=3)), "fail")

    def test_members_missing_at_a_kill_have_to_be_among_its_deaths(self):
        for deaths, alive, want in ((0, 5, "pass"), (1, 4, "pass"), (0, 4, "no data"), (1, 3, "no data")):
            with self.subTest(deaths=deaths, alive=alive):
                log = [enc("asaad", "done", KILL_MS["asaad"], alive, deaths) if "boss=asaad event=done" in x else x
                       for x in run_lines()]
                self.assertEqual(verdict_of("G5", a=set_a({0: dict(log=log)})), want)


if __name__ == "__main__":
    unittest.main()
