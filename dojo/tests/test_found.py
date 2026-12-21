"""The level 90 foundation's in-world checks: F4 in world, F6, F7, F8, F9's in-world half and F10 (brc-dojo-gate 2b),
judged from the `dojo found` stimulus lines and the regear job's events as the fake mind received them."""

import unittest

from leeroy_dojo.realm import found

MEMBER = 4100
MAGE_GUID, EQUIPPER = 4200, 4300


def regen(level, spirit=180.0, intellect=420.0, ratio=0.003345, mp5=0.0, pct=0, guid=MAGE_GUID):
    spirit_part = (intellect ** 0.5) * spirit * ratio
    return (f"dojo_found_regen guid={guid} class=8 level={level} spirit={spirit:.6f} intellect={intellect:.6f} "
            f"regen={mp5 + spirit_part:.6f} interrupted={mp5 + spirit_part * pct / 100:.6f} interrupt_pct={pct}")


def equip(level, error, equipped, item=900085, required=85, guid=EQUIPPER):
    return (f"dojo_found_equip guid={guid} level={level} item={item} required={required} error={error} "
            f"equipped={equipped}")


def lift(**kw):
    f = dict(guid=MEMBER, **{"from": 80}, to=85, journal=1, items=17, items_same=1, talents=41, talents_same=1,
             guild_same=1, map_same=1, moved="0.000000")
    f.update(kw)
    return "dojo_found_lift " + " ".join(f"{k}={v}" for k, v in f.items())


def regear(level=81, items_same=1, mail_same=1, guid=MEMBER):
    return f"dojo_found_regear guid={guid} level={level} items_same={items_same} mail_same={mail_same}"


def arena(level, bracket, queued=1, kind=2):
    return f"dojo_found_arena level={level} type={kind} queued={queued} bracket={bracket}"


def charter(step, level=85, path="client", effect=1, too_low=0, cap=90):
    return f"dojo_found_charter step={step} path={path} level={level} effect={effect} too_low={too_low} cap={cap}"


CHARTER = [charter("buy"), charter("sign"), charter("offer"), charter("invite"), charter("buy", level=79, effect=0, too_low=1),
           charter("sign", path="bot")]


def job(reason="above_80", guid=MEMBER, kind="gear_up"):
    return {"type": "job", "id": "found-regear-1", "kind": kind, "state": "done", "guids": [guid],
            "skipped": [{"guid": guid, "reason": reason}] if reason else []}


ARENAS = [arena(level, 9, kind=kind) for kind in (2, 3, 5) for level in (80, 85)]
GOOD = [regen(83), regen(84), equip(85, 0, 1), equip(80, 1, 0), lift(), regear()] + ARENAS + CHARTER
NAMES = ["F4", "F6", "F7", "F8", "F9", "F10"]


def verdicts(lines=None, events=None):
    got = found.judge(GOOD if lines is None else lines, [job()] if events is None else events)
    return {g.name: g for g in got}


def without(prefix_or_line):
    return [line for line in GOOD if not line.startswith(prefix_or_line)]


class AllTest(unittest.TestCase):
    def test_the_good_case_passes_every_check_in_registered_order(self):
        got = found.judge(GOOD, [job()])
        self.assertEqual([g.name for g in got], NAMES)
        self.assertEqual({g.name: g.verdict for g in got}, dict.fromkeys(NAMES, "pass"))

    def test_no_lines_is_no_data_everywhere(self):
        self.assertEqual({k: g.verdict for k, g in verdicts([], []).items()},
                         dict.fromkeys(NAMES, "no data"))

    def test_a_malformed_line_is_no_data_for_its_check(self):
        bad = {"F4": "dojo_found_regen guid=4200 class=8 level=83 spirit=x intellect=1 regen=1 interrupted=0 "
                     "interrupt_pct=0",
               "F6": "dojo_found_equip guid=4300 level=85 item=900085 required=85 error=0",
               "F7": "dojo_found_lift guid=4100 from=80 to=85 journal=2",
               "F8": "dojo_found_regear guid=4100 level=81 items_same=1 mail_same=1 mail_same=1",
               "F9": "dojo_found_arena level=85 type=2 queued=1 bracket=-1",
               "F10": "dojo_found_charter step=turn_in path=client level=85 effect=1 too_low=0 cap=90"}
        for name, line in bad.items():
            with self.subTest(name):
                self.assertEqual(verdicts(GOOD + [line])[name].verdict, "no data")


class RegenTest(unittest.TestCase):
    def test_the_same_per_spirit_rate_at_83_and_84_passes_whatever_the_stats(self):
        lines = without("dojo_found_regen") + [regen(83, spirit=170, intellect=400), regen(84, spirit=175,
                                                                                         intellect=410)]
        self.assertEqual(verdicts(lines)["F4"].verdict, "pass")

    def test_a_different_rate_fails(self):
        lines = without("dojo_found_regen") + [regen(83), regen(84, ratio=0.000054)]
        self.assertEqual(verdicts(lines)["F4"].verdict, "fail")

    def test_float32_rounding_in_the_core_s_fields_still_passes(self):
        # regen and interrupted are float fields: a float32 sum near 60, written with six places, moves the rebuilt
        # rate by 4.4e-6 here, over the old 1e-6 bar and well inside 1e-4
        lines = without("dojo_found_regen") + [
            "dojo_found_regen guid=4200 class=8 level=83 spirit=40.000000 intellect=340.000000 regen=62.467152 "
            "interrupted=61.233574 interrupt_pct=50",
            "dojo_found_regen guid=4200 class=8 level=84 spirit=42.000000 intellect=343.000000 regen=62.601910 "
            "interrupted=61.300957 interrupt_pct=50"]
        self.assertEqual(verdicts(lines)["F4"].verdict, "pass")

    def test_a_step_in_the_regen_table_still_fails(self):
        # a real data error moves the per-Spirit rate by 1e-3 or more
        lines = without("dojo_found_regen") + [regen(83), regen(84, ratio=0.003345 * 1.001)]
        self.assertEqual(verdicts(lines)["F4"].verdict, "fail")
        lines = without("dojo_found_regen") + [regen(83), regen(84, ratio=0.003345 * 1.00005)]
        self.assertEqual(verdicts(lines)["F4"].verdict, "pass")

    def test_mp5_is_taken_out_before_the_rate(self):
        lines = without("dojo_found_regen") + [regen(83), regen(84, mp5=12.5)]
        self.assertEqual(verdicts(lines)["F4"].verdict, "pass")

    def test_the_in_combat_share_is_taken_out_exactly(self):
        for low, high in ((50, 50), (50, 0), (0, 30)):
            with self.subTest(pct=(low, high)):
                lines = without("dojo_found_regen") + [regen(83, mp5=8.0, pct=low), regen(84, mp5=8.0, pct=high)]
                self.assertEqual(verdicts(lines)["F4"].verdict, "pass")
        lines = without("dojo_found_regen") + [regen(83, mp5=8.0, pct=50), regen(84, mp5=8.0, pct=50, ratio=0.003)]
        self.assertEqual(verdicts(lines)["F4"].verdict, "fail")

    def test_a_missing_level_a_repeated_level_another_class_or_zero_stats_is_no_data(self):
        cases = {"no 84": [regen(83)], "twice 83": [regen(83), regen(83), regen(84)],
                 "a priest": [regen(83), regen(84).replace("class=8", "class=5")],
                 "no spirit": [regen(83), regen(84, spirit=0.0)], "no intellect": [regen(83), regen(84, intellect=0.0)],
                 "no Spirit regen at either level": [regen(83, ratio=0.0), regen(84, ratio=0.0)],
                 "all of it in combat too": [regen(83), regen(84, pct=100)],
                 "more than all of it": [regen(83), regen(84).replace("interrupt_pct=0", "interrupt_pct=101")],
                 "two mages": [regen(83), regen(84, guid=MAGE_GUID + 1)]}
        for name, regen_lines in cases.items():
            with self.subTest(name):
                self.assertEqual(verdicts(without("dojo_found_regen") + regen_lines)["F4"].verdict, "no data")


class EquipTest(unittest.TestCase):
    def test_85_equips_and_80_is_refused_for_its_level(self):
        for lines, want in (([equip(85, 0, 1), equip(80, 1, 0)], "pass"),
                            ([equip(85, 0, 0), equip(80, 1, 0)], "fail"),   # allowed but never equipped
                            ([equip(85, 1, 0), equip(80, 1, 0)], "fail"),   # refused at 85
                            ([equip(85, 0, 1), equip(80, 0, 1)], "fail"),   # 80 wears it
                            ([equip(85, 0, 1), equip(80, 3, 0)], "fail")):  # refused, but not for its level
            with self.subTest(lines=lines):
                self.assertEqual(verdicts(without("dojo_found_equip") + lines)["F6"].verdict, want)

    def test_another_item_a_lower_requirement_or_a_missing_level_is_no_data(self):
        for lines in ([equip(85, 0, 1)], [equip(85, 0, 1), equip(80, 1, 0, item=900086)],
                      [equip(85, 0, 1, required=80), equip(80, 1, 0, required=80)],
                      [equip(85, 0, 1), equip(85, 0, 1), equip(80, 1, 0)],
                      [equip(85, 0, 1), equip(80, 1, 0, guid=EQUIPPER + 1)]):
            with self.subTest(lines=lines):
                self.assertEqual(verdicts(without("dojo_found_equip") + lines)["F6"].verdict, "no data")


class LiftTest(unittest.TestCase):
    def test_a_lift_that_keeps_everything_passes(self):
        self.assertEqual(verdicts()["F7"].verdict, "pass")
        self.assertEqual(verdicts(without("dojo_found_lift") + [lift(moved="1.000000")])["F7"].verdict, "pass")

    def test_anything_lost_or_moved_fails(self):
        for change in (dict(items_same=0), dict(talents_same=0), dict(guild_same=0), dict(map_same=0),
                       dict(moved="1.000001"), dict(journal=0)):
            with self.subTest(change=change):
                self.assertEqual(verdicts(without("dojo_found_lift") + [lift(**change)])["F7"].verdict, "fail")

    def test_the_wrong_levels_or_nothing_to_keep_is_no_data(self):
        for change in ({"from": 81}, dict(to=84), dict(items=0), dict(talents=0)):
            with self.subTest(change=change):
                self.assertEqual(verdicts(without("dojo_found_lift") + [lift(**change)])["F7"].verdict, "no data")
        self.assertEqual(verdicts(GOOD + [lift(guid=4101)])["F7"].verdict, "no data")  # one lift, not two


class RegearTest(unittest.TestCase):
    def test_a_refused_regear_that_changed_nothing_passes(self):
        self.assertEqual(verdicts()["F8"].verdict, "pass")

    def test_a_regear_that_touched_the_member_fails(self):
        for lines, events in (([regear(items_same=0)], [job()]), ([regear(mail_same=0)], [job()]),
                              ([regear()], [job(reason="gear_above_level")]), ([regear()], [job(reason=None)])):
            with self.subTest(lines=lines, events=events):
                self.assertEqual(verdicts(without("dojo_found_regear") + lines, events)["F8"].verdict, "fail")

    def test_the_wrong_member_level_or_job_is_no_data(self):
        for lines, events in (([regear(level=80)], [job()]), ([], [job()]), ([regear()], []),
                              ([regear()], [job(kind="dungeon")]), ([regear()], [job(guid=4101)]),
                              ([regear(), regear()], [job()])):
            with self.subTest(lines=lines, events=events):
                self.assertEqual(verdicts(without("dojo_found_regear") + lines, events)["F8"].verdict, "no data")


class ArenaTest(unittest.TestCase):
    def test_85_signs_up_in_the_bracket_of_80_for_every_type(self):
        self.assertEqual(verdicts()["F9"].verdict, "pass")

    def test_another_bracket_or_a_refused_sign_up_fails(self):
        for kind in (2, 3, 5):
            for change in (arena(85, 10, kind=kind), arena(85, 9, queued=0, kind=kind)):
                with self.subTest(kind=kind, change=change):
                    lines = [line for line in ARENAS if line != arena(85, 9, kind=kind)] + [change]
                    self.assertEqual(verdicts(without("dojo_found_arena") + lines)["F9"].verdict, "fail")

    def test_a_type_without_both_levels_or_twice_is_no_data(self):
        for lines in (ARENAS[1:], ARENAS[:-1], ARENAS + [arena(85, 9)]):
            with self.subTest(lines=lines):
                self.assertEqual(verdicts(without("dojo_found_arena") + lines)["F9"].verdict, "no data")

    def test_every_arena_type_and_only_those_is_needed(self):
        cases = {"no 5v5": [arena(level, 9, kind=kind) for kind in (2, 3) for level in (80, 85)],
                 "2v2 alone": [arena(80, 9), arena(85, 9)],
                 "an unknown type": ARENAS + [arena(80, 9, kind=4), arena(85, 9, kind=4)]}
        for name, lines in cases.items():
            with self.subTest(name):
                self.assertEqual(verdicts(without("dojo_found_arena") + lines)["F9"].verdict, "no data")


def charters(*replace, drop=(), add=()):
    lines = [line for i, line in enumerate(CHARTER) if i not in drop] + list(add)
    for i, line in replace:
        lines[i] = line
    return [line for line in GOOD if not line.startswith("dojo_found_charter")] + lines


class CharterTest(unittest.TestCase):
    def test_all_four_at_85_the_refusal_at_79_and_the_bot_signature_pass(self):
        self.assertEqual(verdicts()["F10"].verdict, "pass")
        self.assertEqual(verdicts(charters(*[(i, line) for i, line in enumerate(reversed(CHARTER))]))["F10"].verdict,
                         "pass")

    def test_a_missing_effect_a_wrong_refusal_or_a_cap_left_lowered_fails(self):
        for i, line in ((0, charter("buy", effect=0)), (1, charter("sign", too_low=1)), (2, charter("offer", cap=80)),
                        (3, charter("invite", effect=0, too_low=1)), (4, charter("buy", level=79, effect=1, too_low=0)),
                        (4, charter("buy", level=79, effect=0, too_low=0)), (4, charter("buy", level=79, effect=0,
                                                                                        too_low=1, cap=89)),
                        (5, charter("sign", path="bot", effect=0))):
            with self.subTest(line=line):
                self.assertEqual(verdicts(charters((i, line)))["F10"].verdict, "fail")

    def test_a_missing_repeated_or_unregistered_line_is_no_data(self):
        for case in (dict(drop=(0,)), dict(drop=(4,)), dict(drop=(5,)), dict(add=(charter("offer"),)),
                     dict(add=(charter("sign", level=79, effect=0, too_low=1),)),
                     dict(add=(charter("invite", path="bot"),))):
            with self.subTest(case=case):
                self.assertEqual(verdicts(charters(**case))["F10"].verdict, "no data")
        self.assertEqual(verdicts(charters((0, charter("buy", level=84))))["F10"].verdict, "no data")


class DetailTest(unittest.TestCase):
    def test_details_carry_ids_and_counts_only(self):
        for lines, events in ((GOOD, [job()]), ([], []), (GOOD + ["chat text from a member"], [job()])):
            for g in found.judge(lines, events):
                with self.subTest(gate=g.name):
                    self.assertNotIn("chat", g.detail)
                    self.assertRegex(g.detail, r"^[A-Za-z0-9 .,;:=/()<>_-]*$")


if __name__ == "__main__":
    unittest.main()
