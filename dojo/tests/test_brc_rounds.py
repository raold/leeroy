"""`realm brc-rounds`: the registered rounds on a new Blackrock Caverns build, before its sets. Its rules are tested on
tries alone, its session on the diagnosis' fake realm (test_brc_diag). No server, database or model runs."""

import argparse
import contextlib
import io
import json
import re
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

import test_brc_diag as diag
import test_brc_judge as judged
from leeroy_dojo.realm import brc, brc_diag, brc_live, brc_rounds, cli, gates, gear, rest, sets
from leeroy_dojo.realm.brc_diag import Try
from leeroy_dojo.realm.layout import LayoutError
from test_realm import running_worlds

# The PM's table, word for word (2026-12-25 03:51).
RULING = """| Rom'ogg, readings on the new build | 1 to 5 | after all five; no verdict |
| Rom'ogg, fresh tries | 32 to 41 | **all ten run**, since the count decides: 8 or more = sets may start, 4 to 7 = improve, 3 or fewer = question the approach |
| Corla | 1 to 5 | three wins or three losses |
| Beauty | 42 to 46 | three wins or three losses |
| Full run from the entrance | 47 | after one; no verdict |"""
# The PM's table for the build after it (2026-12-31 03:51; Beauty's round 04:14, Corla's 04:38).
RULING_R5 = """| `romogg-again` | brc | 48 to 52 | all five | 4 or 5 wins: may start. 3: play the next round. 0 to 2: \
stop, to the PM |
| `romogg-more` | brc | 53 to 57 | all five, only if the first five are settled at exactly 3 wins | 8 or more of the \
ten: may start. Else: to the PM |
| `corla-again` | brc-corla | 77 to 81 | three wins or three losses | her rules unchanged |
| `beauty-again` | brc-beauty | 72 to 76 | three wins or three losses | her rules unchanged |
| `full-again` | brc | 58 | one run | no verdict, read as seed 47's is; one that doesn't clear goes to the PM |"""
# The PM's for the same build on new rows (2026-12-31 07:31).
RULING_ROWS = """| `obsidius-rows` | brc-obsidius | 82 to 86 | all five | 4 or 5 wins: go on. Anything else: to the PM |
| `full-rows` | brc | 59 | one run | no verdict |"""
ROUNDS = {part.name: part for plan in brc_rounds.PLANS.values() for part in plan}
NAMES = ("romogg-readings", "romogg", "corla", "beauty", "full")
NAMES_R5 = ("romogg-again", "romogg-more", "corla-again", "beauty-again", "full-again")
NAMES_ROWS = ("obsidius-rows", "full-rows")
TEN = tuple(range(32, 42))
FIVE, MORE = tuple(range(48, 53)), tuple(range(53, 58))
CORLAS, BEAUTYS = (77, 78, 79), (72, 73, 74)  # with three wins in a row
THREES = (*CORLAS, *BEAUTYS)
HIS = tuple(range(82, 87))  # Obsidius' on the new rows
# What dungeon-clear 0039 leaves in a run's record, in its native tests' words: her three puppies one at a time, then she
# alone; and she with a puppy that nobody had pulled before her.
ALONE = dict(roomPulls=4, roomPull1="meant=40011 in=40011 boss=0 left=na", roomPull2="meant=40008 in=40008 boss=0 left=na",
             roomPull3="meant=40013 in=40013 boss=0 left=na", roomPull4="meant=none in=none boss=1 left=0")
ONE_LEFT = dict(roomPulls=2, roomPull1="meant=40011 in=40011,40008 boss=0 left=na",
                roomPull2="meant=none in=40013 boss=1 left=1")


def part(name):
    """A round; where the table has none, a test fails on what it asks of it."""
    return ROUNDS.get(name) or brc_rounds.Round(name, "brc", "romogg", "Rom'ogg", name, (), brc_rounds.ALL)


def played(text, seeds):
    """Tries by letter, in the seeds' order: w a win, l a loss, o an open one, d the party died on its way, h a harness
    fault, s a win with a puppy alive."""
    made = dict(w=dict(pull="kill"), l=dict(pull="lost"), o=dict(pull="lost", look=["?"]), d=dict(died="Mad Prisoner"),
                h=dict(harness=["no stage line"]), s=dict(pull="kill", spoiled="one alive"))
    return [Try(seed, **made[letter]) for letter, seed in zip(text, seeds)]


def at_engage(extras):
    """How many puppies the run's record has alive as she came."""
    told = [re.search(r"boss=1 left=(\d+)", str(value)) for value in (extras or {}).values()]
    return next((int(found.group(1)) for found in told if found), 0)


# Rom'ogg's own line of a full run, with bots told to run and bots told that they are stuck.
TOLD = judged.ROMOGG.replace(" instance=1 ", " instance=? ")


def counting(line, pups):
    return re.sub(r"pups_at_engage=\S+", f"pups_at_engage={pups}", line)


class RulesTest(unittest.TestCase):
    def test_the_table_is_the_ruling_s(self):
        rows = [[cell.strip() for cell in line.strip("| ").split("|")] for line in RULING.splitlines()]
        self.assertEqual(tuple(p.name for p in brc_rounds.ROUNDS), NAMES)
        for name, (_, seeds, _) in zip(NAMES, rows):
            first, last = (int(n) for n in (re.findall(r"\d+", seeds) * 2)[:2])
            self.assertEqual(part(name).seeds, tuple(range(first, last + 1)), name)
        self.assertEqual({p.name: (p.key, p.boss) for p in brc_rounds.ROUNDS},
                         {"romogg-readings": ("brc", "romogg"), "romogg": ("brc", "romogg"), "corla": ("brc-corla", "corla"),
                          "beauty": ("brc-beauty", "beauty"), "full": ("brc", "")})

    def test_no_fresh_seed_is_one_of_a_set_s(self):
        fresh = {seed for name in ("romogg", "beauty", "full") for seed in part(name).seeds}
        self.assertEqual(len(fresh), 16)
        self.assertFalse(fresh & {seed for spec in sets.BRC.specs for seed in spec.seeds()})

    def test_rom_ogg_s_ten_have_an_answer_once_no_open_try_can_change_it(self):
        start, improve, question = "the sets may start", "improve first", "question the approach"
        for text, want in (("w" * 10, start), ("w" * 8, start), ("w" * 8 + "ll", start), ("w" * 7 + "ooo", None),
                           ("w" * 7 + "lll", improve), ("wwww" + "lll" + "ooo", improve), ("wwww" + "ll" + "oooo", None),
                           ("www" + "l" * 7, question), ("www" + "l" * 6 + "o", None), ("l" * 7, question),
                           ("w" * 7 + "lld", None), ("w" * 7 + "llh", None), ("", None)):
            with self.subTest(text=text):
                self.assertEqual(brc_rounds.answer(part("romogg"), played(text, TEN)), want)

    def test_all_ten_run_whatever_the_first_ones_did(self):
        for text in ("w" * 8, "l" * 8, "lllwwwoo"):
            self.assertIsNone(brc_rounds.ended(part("romogg"), played(text, TEN)), text)
        self.assertEqual(brc_rounds.ended(part("romogg"), played("w" * 10, TEN)), "all its seeds have run")
        self.assertIsNone(brc_rounds.ended(part("romogg-readings"), played("wwww", range(1, 6))))
        self.assertIsNone(brc_rounds.answer(part("romogg-readings"), played("wwwww", range(1, 6))))

    def test_corla_and_beauty_end_at_three_wins_or_three_losses(self):
        for name, seeds in (("corla", range(1, 6)), ("beauty", range(42, 47))):
            for text, ended, answer in (("www", "three wins", "three wins"), ("lwlww", "three wins", "three wins"),
                                        ("lll", "three losses", "three losses"), ("ww", None, None), ("wwllo", "all its seeds have run", None),
                                        ("wloo", None, None)):
                with self.subTest(name=name, text=text):
                    tries = played(text, seeds)
                    self.assertEqual((brc_rounds.ended(part(name), tries), brc_rounds.answer(part(name), tries)),
                                     (ended, answer))

    def test_two_disturbed_tries_or_two_harness_faults_in_a_row_stop_a_round(self):
        for name, seeds in (("romogg", TEN), ("corla", range(1, 6)), ("beauty", range(42, 47))):
            for text, why in (("dwd", "two disturbed tries"), ("whh", "two harness faults in a row")):
                with self.subTest(name=name, text=text):
                    self.assertIn(why, brc_rounds.ended(part(name), played(text, seeds)) or "")
            self.assertIsNone(brc_rounds.ended(part(name), played("hwh"[:2], seeds)))


    def test_no_path_in_a_try_the_harness_spoiled_is_no_fault_of_the_build(self):
        tries = {p.name: [] for p in brc_rounds.ROUNDS}
        tries["corla"] = [Try(1, fault1="no path"), Try(2, fault1="no path", harness=["no stage line"])]
        self.assertEqual(brc_rounds._other_faults(tries), ["fault 1: Corla, seed 1"])


class PuppiesTest(unittest.TestCase):
    """PM, 2026-12-25 03:55: with a living puppy at her engage a win says nothing and a loss stays a loss, and both count
    towards the two that stop her."""

    def read(self, extras, result="kill", start="beauty", pups=None):
        """`pups` is the harness' own count of them; it agrees with the record unless told otherwise."""
        kill = result == "kill"
        run = diag.entry(start, diag.record(bossesKilled=int(kill), result="success" if kill else "wipe",
                                            failReason="" if kill else "party wiped on Beauty", extras=extras))
        server = [diag.made(diag.STAGE, **{"from": "brc-beauty"}), *diag.pull_lines("beauty", 77, result),
                  diag.made(diag.MECH, instance=77)]
        server = [counting(line, at_engage(extras) if pups is None else pups) for line in server]
        return (brc_rounds if start == "beauty" else brc_diag).read_try(diag.PARTS["beauty"], run, server, [], [])

    def test_a_win_with_a_living_puppy_says_nothing_and_a_loss_stays_one(self):
        for extras, result, counted, disturbed in ((ALONE, "kill", "kill", False), (ALONE, "wipe", "lost", False),
                                                   (ONE_LEFT, "kill", None, True), (ONE_LEFT, "wipe", "lost", True)):
            with self.subTest(extras=extras, result=result):
                t = self.read(extras, result)
                self.assertEqual((t.counted, t.disturbed, t.open, t.harness), (counted, disturbed, False, []))

    def test_the_first_of_her_pulls_counts(self):
        later = dict(ALONE, roomPulls=5, roomPull5="meant=none in=40011,40013,40008 boss=1 left=3")
        self.assertEqual(self.read(later).counted, "kill")
        early = dict(roomPulls=2, roomPull1="meant=40011 in=40011 boss=1 left=3", roomPull2=ALONE["roomPull4"])
        self.assertTrue(self.read(early).disturbed)

    def test_a_pull_that_was_given_up_leaves_the_others_readable(self):
        """dungeon-clear 0039 counts them in a field of its own beside the numbered pulls (two, 2026-12-30)."""
        self.assertEqual(self.read(dict(ALONE, roomPullGivenUp=2)).counted, "kill")
        self.assertTrue(self.read(dict(ONE_LEFT, roomPullGivenUp=3, roomClearGaveUp=1, roomClearLeft39700=1)).disturbed)
        self.assertTrue(self.read(dict(ALONE, roomPulls=5, roomPullGivenUp=1)).open)  # and stands in for none

    def test_where_nobody_can_tell_a_win_waits_for_a_person_and_a_loss_stands(self):
        for name, extras in (("no key", {}), ("none", None), ("no boss", dict(ALONE, roomPull4=ALONE["roomPull3"])),
                             ("torn", dict(ALONE, roomPull4="meant=none in=none bo")), ("a pull short", dict(ALONE, roomPulls=5)),
                             ("no count", {k: v for k, v in ALONE.items() if k != "roomPulls"}),
                             ("her pull without a number", dict(ALONE, roomPull4="meant=none in=none boss=1 left=na")),
                             ("a number without her", dict(ALONE, roomPull3="meant=40013 in=40013 boss=0 left=0"))):
            with self.subTest(name=name):
                win, loss = self.read(extras), self.read(extras, "wipe")
                self.assertEqual((win.counted, win.open), (None, True))
                self.assertIn("nobody can tell whether a puppy", " ".join(win.look))
                self.assertIn("kill", brc_diag.rulable(win))
                self.assertEqual((loss.counted, loss.open), ("lost", False))

    def test_no_ruling_makes_such_a_win_a_kill(self):
        self.assertEqual(brc_diag.rulable(Try(42, pull="kill", spoiled="one alive", look=["?"])), ("disturbed",))
        self.assertIn("lost", brc_diag.rulable(Try(42, pull="lost", spoiled="one alive", look=["?"])))
        self.assertIn("kill", brc_diag.rulable(Try(42, pull="kill", look=["?"])))

    def test_two_of_them_stop_her_won_or_lost(self):
        tries = played("sws", range(42, 47))
        self.assertIn("two disturbed tries (seeds 42, 44: one alive; one alive)", brc_rounds.ended(part("beauty"), tries) or "")
        self.assertEqual(brc_diag.counts(tries), (1, 0))

    def test_a_loss_with_a_named_mob_beside_her_puppy_counts_as_neither(self):
        t = Try(42, pull="lost", spoiled="one alive", named=[dict(entry=39994, spawn=5400120)])
        self.assertEqual((t.counted, t.disturbed, brc_diag.verdict(t)), (None, True, "disturbed"))
        self.assertEqual(brc_diag.verdict(Try(42, pull="lost", spoiled="one alive")), "lost pull, disturbed")

    def test_where_the_harness_counts_otherwise_a_win_waits_for_a_person_and_a_loss_stands(self):
        """PM, 2026-12-30: 0039 says none was alive and the harness counted some, or the other way round."""
        for extras, pups in ((ALONE, 2), (ONE_LEFT, 0)):
            with self.subTest(pups=pups):
                win, loss = self.read(extras, pups=pups), self.read(extras, "wipe", pups=pups)
                self.assertEqual((win.counted, win.open, win.disturbed), (None, True, False))
                self.assertIn(f"the harness counts {pups}", " ".join(win.look))
                self.assertIn(f", but the harness counts {pups}", brc_rounds._puppies_text(loss.shown["puppies"]))
                self.assertEqual(set(brc_diag.rulable(win)), {"kill", "lost", "disturbed", "none"})
                self.assertEqual((loss.counted, loss.open, loss.disturbed), ("lost", False, False))

    def test_two_counts_that_say_the_same_of_her_win_are_no_contradiction(self):
        t = self.read(ONE_LEFT, pups=2)  # one or two: alive either way
        self.assertEqual((t.counted, t.open, t.disturbed), (None, False, True))
        self.assertEqual(self.read(ALONE, pups="na").counted, "kill")  # no count, no contradiction

    def test_the_diagnosis_reads_her_as_before(self):
        self.assertEqual(self.read(ONE_LEFT, start="other").counted, "kill")


class GivenUpTest(unittest.TestCase):
    """PM, 2026-12-30: whether a pull that the tank gave up before Rom'ogg brought him along. dungeon-clear has no record
    field for it; the lines are its own words (DcPullActions, DcFirstContact, DungeonClearRoomTrashValue)."""
    START = ("TESTPLAN START tp-1 dungeon=brc total=1", "TESTRUN START tr-tp-1 dungeon=brc map=645",
             "TESTRUN tr-tp-1 provisioned Melelor (bear pve tank, level 82, gear <= ilvl 245 quality epic)",
             "TESTRUN tr-tp-1 provisioned Irnath (holy pve heal, level 82, gear <= ilvl 245 quality epic)",
             "TESTRUN tr-tp-1 running: instance 77 with 5 bosses/objectives")
    END = ("TESTRUN END tr-tp-1 result=wipe", "TESTPLAN END tp-1 result=completed")
    UP = "[DC:Melelor] advanced-pull: tag timed out (target Creature-1 at 31.2yd) -> normal engage"
    ROOM = "[DC:Melelor] room-clear gave up on Rom'ogg Bonecrusher (3 left after 180s) -> pulling boss"

    @staticmethod
    def kept(n):
        return f"[DC:Melelor] room-trash Rom'ogg Bonecrusher: kept={n} of cand=87 (boss 39665 r=81.0 sphere=8.0 atBoss=0)"

    @staticmethod
    def he(who="Melelor", fighting=0, name="Rom'ogg Bonecrusher [OBJECTIVE]", phase=0):
        return (f"[DC:{who}] first contact: {name} (entry 39665) at 29.3yd, 0.0yd from its spawn, refs=1 | "
                f"party already fighting: {fighting} | pull phase {phase} camp none stage -1")

    def read(self, *lines, before=(), after=None):
        return brc_rounds._given_up([f"2026-12-30 15:00:00 {line}" for line in
                                     (*before, *self.START, *lines, *(self.END if after is None else after))], "tr-tp-1")

    def test_all_four_ways_to_give_a_pull_up_count(self):
        ways = (self.UP, "[DC:Melelor] advanced-pull: Creature-1 kept walking away from the spot we planned the pull against "
                         "(41.0yd out) -> normal engage",
                "[DC:Melelor] advanced-pull: tag navmesh-wedged (30.1yd to target, 4.2yd short of the aim point) -> normal "
                "engage",
                "[DC:Melelor] advanced-pull: pull of Creature-1 fizzled 2x (alive and idle after the camp fight, 100% hp, "
                "33.0yd) -> handing to normal engage")
        self.assertEqual(self.read(*ways), dict(times=4, named=False, joined=None))
        other = "[DC:Melelor] pull trigger: target Creature-1 is the abort target -> defer to normal engage"
        self.assertEqual(self.read(other), dict(times=0, named=False, joined=None))

    def test_he_was_named_only_if_all_three_lines_say_so(self):
        for name, lines, named, joined in (
                ("all three", (self.UP, self.kept(9), self.he()), True, None),
                ("the count came before", (self.kept(9), self.UP, self.he()), True, None),
                ("the last count is empty", (self.UP, self.kept(9), self.kept(0), self.he()), False, None),
                ("no count", (self.UP, self.he()), False, None),
                ("the room was given up", (self.UP, self.kept(3), self.ROOM, self.he()), False, None),
                ("the room was given up before", (self.ROOM, self.UP, self.kept(3), self.he()), True, None),
                ("another member", (self.UP, self.kept(9), self.he("Irnath")), False, None),
                ("a mob of the room", (self.UP, self.kept(9), self.he(name="Twilight Flame Caller")), False, None),
                ("he joined a fight", (self.UP, self.kept(9), self.he(fighting=3)), False, "3 already fighting"),
                ("he joined a pull of the tank's", (self.UP, self.kept(9), self.he(phase=2)), False,
                 "the tank in pull phase 2"),
                ("he joined, and was named at a later pull",
                 (self.UP, self.kept(9), self.he(fighting=3), self.UP, self.he()), True, "3 already fighting"),
                ("he joined, and came again with no pull given up in between",
                 (self.UP, self.kept(9), self.he(fighting=3), self.he()), False, "3 already fighting"),
                ("no pull was given up", (self.kept(9), self.he()), False, None),
                ("given up after him", (self.kept(9), self.he(), self.UP), False, None)):
            with self.subTest(name=name):
                self.assertEqual({k: v for k, v in self.read(*lines).items() if k != "times"}, dict(named=named, joined=joined))

    def test_only_the_try_s_own_lines_count(self):
        """The log is appended across worlds, and a crashed run has no END."""
        others = (self.UP, self.kept(9), self.he())
        self.assertEqual(self.read(before=others), dict(times=0, named=False, joined=None))
        for end in (self.END, ()):
            later = (*end, "TESTPLAN START tp-2 dungeon=brc total=1", *others)
            self.assertEqual(self.read(after=later), dict(times=0, named=False, joined=None))
        self.assertIsNone(brc_rounds._given_up(["2026-12-30 15:00:00 " + self.UP], "tr-tp-1"))


class TornTest(unittest.TestCase):
    """PM, 2026-12-30: a damaged line of his pull holds a try open. The readers skip one whose name they don't find, so it
    looked as if it had never been written."""
    WHY = "a line of its log can't be read"
    FIRST = "dojo_brc_pool instance=77 pool=645001 spawned=1 limit=1 entries=39980"
    LAST = "dojo_fell_watch instance=77 map=645 player=103 from_ms=1 to_ms=9 readings=9 gap_ms=1 blind_ms=1"
    WAYS = (("its head glued to other text", lambda line: "0.0 yd" + line),
            ("half its name", lambda line: line[len("dojo_br"):]),
            ("its name and its instance gone", lambda line: line.split(" ", 2)[2]),
            ("cut in the middle", lambda line: line[:len(line) // 2]),
            ("cut before the last field that is read", lambda line: line[:line.rindex(" ", 0, line.rindex("="))]))

    def lines(self, boss, result):
        stage = [diag.made(diag.STAGE, **{"from": f"brc-{boss}"})] if boss != "romogg" else []
        beam = [diag.made(diag.BEAM, instance=77)] if boss == "corla" else []
        mob = diag.joined(boss, 1645012, 39982)
        return [counting(line, 0) for line in (self.FIRST, *stage, mob, *diag.pull_lines(boss, 77, result), *beam,
                                               diag.made(diag.MECH, instance=77), self.LAST)]

    def read(self, boss, result, server):
        kill = result == "kill"
        rec = diag.record(bossesKilled=int(kill), result="success" if kill else "wipe",
                          failReason="" if kill else "party wiped on him", extras=ALONE)
        return brc_rounds.read_try(part(boss), diag.entry(boss, rec), server, [], [])

    def test_a_damaged_line_holds_a_try_open_won_or_lost(self):
        for boss in ("romogg", "corla", "beauty"):
            for result, counted in (("kill", "kill"), ("wipe", "lost")):
                whole = self.lines(boss, result)
                self.assertEqual((self.read(boss, result, whole).counted, self.read(boss, result, whole).look), (counted, []))
                kinds = {line.split()[0]: i for i, line in enumerate(whole) if line not in (self.FIRST, self.LAST)}
                for (kind, at), (how, damage) in ((k, w) for k in kinds.items() for w in self.WAYS):
                    with self.subTest(boss=boss, result=result, line=kind, how=how):
                        t = self.read(boss, result, [*whole[:at], damage(whole[at]), *whole[at + 1:]])
                        self.assertEqual((t.counted, t.open), (None, True))
                        self.assertIn(self.WHY, t.look)

    def test_no_whole_line_of_the_module_s_reads_as_damaged(self):
        """The module's own tests hold its lines word for word. If it wrote one of the fields asked for here no longer, every
        try would wait for a person."""
        tests = Path(__file__).resolve().parents[2] / "modules/mod-dojo/tests"
        lines = [json.loads(case)["line"] for name in ("brc_lines", "brc_diag_lines")
                 for case in (tests / f"fixtures/{name}.jsonl").read_text(encoding="utf-8").splitlines()]
        held = re.findall(r'"dojo_brc_[^"\n]*"(?:\s*"[^"\n]*")*', (tests / "TestBrc.cpp").read_text(encoding="utf-8"))
        told = ["".join(re.findall(r'"([^"]*)"', text)) for text in held]
        lines += [line for line in told if line.count("=") > 1 and not line.endswith((" ", "="))]  # not a line's start alone
        self.assertEqual({name for name in brc_rounds.LINES if name.startswith("dojo_")} - {x.split()[0] for x in lines}, set())
        self.assertEqual([line for line in lines if gates.torn([line], "brc", brc.BOSSES, brc_rounds.LINES)], [])

    def test_another_run_s_damaged_line_is_not_his(self):
        torn = "0.0 yd" + diag.made(diag.END, instance=76)
        for server in ([torn, *self.lines("romogg", "kill")], [*self.lines("romogg", "kill"), torn]):
            self.assertEqual(self.read("romogg", "kill", server).counted, "kill")

    def test_a_person_can_still_say_what_the_try_was(self):
        for result, rulings in (("kill", ("kill", "lost", "disturbed", "none")), ("wipe", ("lost", "disturbed", "none"))):
            whole = self.lines("romogg", result)
            t = self.read("romogg", result, [*whole[:9], "0.0 yd" + whole[9], *whole[10:]])
            self.assertEqual((t.look, brc_diag.rulable(t)), ([self.WHY], rulings))


class Realm(diag.FakeRealm):
    """The diagnosis' realm on the new build: Beauty's record tells of her puppies (`rooms`, by seed), and FULL's seeds
    from the entrance play to the end, five bosses dead or lost at `lost_at`."""
    FULL = (47, 58, 59)

    def __init__(self, test):
        super().__init__(test)
        self.rooms, self.lost_at, self.extra, self.took = {}, None, [], 1800
        self.engaged, self.counted = True, None  # the boss he lost at was pulled; the record's own number of the dead
        self.said = {}  # by seed, what dungeon-clear's log holds of a run beside its frame
        self.errors = []  # what Errors.log holds of a full run
        self.noted = set()  # the seeds with a line in Errors.log that a person has to read
        self.regroups = []  # what its record says of them
        self.plays.update({("brc", seed): "hang" for seed in self.FULL})

    def tick(self):
        super().tick()
        for plan, p in self.plans.items():
            if p["seed"] not in self.FULL or p["play"] != "hang" or p["over"] or p["polls"] == "played":
                continue
            p["waited"] = p.get("waited", 0) + 1
            if p["waited"] < 3:
                continue
            bosses, i = list(brc.BOSSES), p["instance"]
            dead = bosses[:bosses.index(self.lost_at)] if self.lost_at else bosses
            self.test.log("Errors.log", *self.errors)
            self.test.log("Server.log", *(line.replace("dojo_brc_pool ", f"dojo_brc_pool instance={i} ") for line in judged.POOLS),
                          *judged.lines(mech=False, pools=(), wipes=(self.lost_at,) if self.lost_at and self.engaged else (),
                                        skip=set(bosses) - set(dead)),
                          *(line.replace("instance=?", f"instance={i}") for line in self.extra))
            with patch.object(diag, "MECH", diag.MECH + " raz_near_samples=6 stall_samples=2"):  # both for C1
                self.end(plan, result="wipe" if self.lost_at else "success", durationS=self.took,
                         bossesKilled=len(dead) if self.counted is None else self.counted, regroups=self.regroups)

    def end(self, plan, **fields):
        p = self.plans[plan]
        self.dc(f"TESTRUN START tr-{plan} dungeon=brc map=645 level=82 heroic=0")
        self.dc(f"TESTRUN tr-{plan} provisioned Melelor (bear pve tank, level 82, gear <= ilvl 245 quality epic)")
        for line in self.said.get(p["seed"], ()):
            self.dc(line)
        if p["token"] == "brc-beauty":
            fields.setdefault("extras", self.rooms.get(p["seed"], ALONE))
        if p["seed"] in self.noted:
            self.test.log("Errors.log", "Something nobody has read")
        super().end(plan, **fields)


Base = type("Base", (unittest.TestCase,), {name: member for name, member in vars(diag.SessionTest).items()
                                           if not name.startswith(("test_", "__"))})


class Played(Base):
    plan = "r4"  # as a new start types it

    def setUp(self):
        super().setUp()
        self.realm = Realm(self)
        self.clock.on_sleep = self.realm.tick
        self.source = dict(source="abc")

    def log(self, name, *lines):
        """The harness counts her puppies as the run's own record does."""
        seed = next((p["seed"] for p in reversed(self.realm.plans.values())), None)
        super().log(name, *(counting(line, at_engage(self.realm.rooms.get(seed))) for line in lines))

    def typed(self, kw):
        return kw if "resume" in kw or "plan" in kw else dict(kw, plan=self.plan)

    def play(self, **kw):
        report = brc_rounds.run(self.layout, log=lambda _: None, **self.typed(kw))
        self.assertIn("out", report)
        return report

    def refused(self, words, **kw):
        """No world starts and no plan either."""
        starts, sent = self.starts, len(self.realm.sent)
        with self.assertRaisesRegex(LayoutError, words):
            brc_rounds.run(self.layout, log=lambda _: None, **self.typed(kw))
        self.assertEqual((self.starts, len(self.realm.sent)), (starts, sent))

    def round(self, report, name):
        return next((r for r in report.get("rounds", []) if r["round"] == name),
                    dict(tries=[], wins=None, losses=None, answer=None, ended=None))

    def seeds(self, token):
        return [seed for start, seed in self.ran() if start == token]

    def lose(self, token, *seeds):
        self.realm.plays.update({(token, seed): "wipe" for seed in seeds})

    def rules(self, report, name, seeds, ruling):
        """A person's rulings on tries of a round; the report as it reads then."""
        plans = {t["seed"]: t["plan"] for t in self.round(report, name)["tries"]}
        self.write(report, "rulings.json", [dict(plan=plans[seed], seed=seed, ruling=ruling, reason="read", by="PM")
                                            for seed in seeds])
        return brc_rounds.reread(report["out"])


class SessionTest(Played):
    def test_a_running_world_is_refused_and_said_to_be_one_with_settings_of_its_own(self):
        """Whatever plan is typed, and on a resume (PM, 2026-12-31)."""
        out, self.source = {}, dict(revisions="a", configs={})
        for plan in brc_rounds.PLANS:
            self.rows = dict(self.rows, spell_custom_attr=plan)  # r5-rows wants others than r5's
            out[plan] = self.play(plan=plan)["out"]
        starts, sent, self.running = self.starts, len(self.realm.sent), True
        for refusal in running_worlds(self.layout):
            for plan, folder in out.items():
                for kw in (dict(plan=plan), dict(resume=folder, reason="x")):
                    with self.subTest(refusal, plan=plan, kw=[*kw]), self.assertRaisesRegex(sets.world.WorldError, refusal):
                        self.play(**kw)
        self.assertEqual((self.starts, len(self.realm.sent)), (starts, sent))

    # The whole call

    def test_one_call_plays_every_round_in_one_world_in_the_table_s_order(self):
        report = self.play()
        self.assertEqual(self.ran(), [*(("brc", s) for s in (*range(1, 6), *TEN)), *(("brc-corla", s) for s in (1, 2, 3)),
                                      *(("brc-beauty", s) for s in (42, 43, 44)), ("brc", 47)])
        self.assertEqual((self.starts, report["left"], report["finished"]), (1, [], True))
        self.assertEqual(report["may_start"], "yes")
        self.assertRegex(brc_rounds.text(report).splitlines()[0], r"^May the sets start\? yes\b.*the rounds only")

    def test_every_party_is_the_sets_level_and_gear(self):
        self.play()
        starts = [text for text in self.realm.sent if text.startswith(".dc test plan start ")]
        self.assertEqual({re.sub(r"start \S+|seed=\d+", "", text) for text in starts},
                         {".dc test plan  total=1 concurrent=1 level=82 ilvl=245 quality=epic "})

    def test_rom_ogg_s_tries_end_with_his_first_pull_and_the_full_run_doesn_t(self):
        self.play()
        stopped = {text.split()[-1] for text in self.realm.sent if text.startswith(".dc test plan stop ")}
        by_seed = {p["seed"]: plan for plan, p in self.realm.plans.items() if p["token"] == "brc"}
        self.assertEqual(stopped, {plan for seed, plan in by_seed.items() if seed != 47})

    def test_a_round_that_is_lost_or_undecided_keeps_the_sets_from_starting(self):
        for token, seeds, words in (("brc", (32, 33, 34), "Rom'ogg.*7 wins.*improve first"),
                                    ("brc", range(32, 39), "Rom'ogg.*3 wins.*question the approach"),
                                    ("brc-corla", (1, 2, 3), "Corla.*three losses"),
                                    ("brc-beauty", (42, 44, 46), "Beauty.*three losses")):
            with self.subTest(token=token, seeds=seeds):
                self.setUp()
                self.lose(token, *seeds)
                report = self.play()
                self.assertEqual((report["may_start"], report["left"]), ("no", []))
                self.assertRegex(brc_rounds.text(report).splitlines()[0], rf"^May the sets start\? no: .*{words}")
                self.assertEqual(self.ran()[-1], ("brc", 47))
                self.doCleanups()

    def test_enough_wins_do_not_open_the_sets_while_a_harness_fault_or_a_reset_waits_for_a_person(self):
        self.realm.plays.update({("brc", 40): "noend", ("brc", 41): "wipe"})
        self.assertEqual(self.play()["because"], ["Rom'ogg: the sets may start, to rule on: seed 40"])
        self.doCleanups()
        self.setUp()
        self.realm.plays.update({("brc", 36): "reset", ("brc", 41): "reset"})
        report = self.play()
        self.assertEqual((report["may_start"], self.round(report, "romogg")["answer"]), ("no", "the sets may start"))
        self.assertEqual(report["because"], ["Rom'ogg: the sets may start, to rule on: seeds 36, 41"])

    def test_an_answer_that_holds_the_sets_names_what_waits_for_a_person_too(self):
        self.lose("brc", *range(32, 37))
        self.realm.plays[("brc", 41)] = "reset"
        self.assertEqual(self.play()["because"], ["Rom'ogg: 4 wins, 5 losses, improve first, to rule on: seed 41"])

    def test_the_readings_give_no_verdict(self):
        self.lose("brc", *range(1, 6))
        report = self.play()
        self.assertEqual((report["may_start"], self.round(report, "romogg-readings")["losses"]), ("yes", 5))

    def test_no_sets_start_while_any_try_waits_for_a_person(self):
        """PM, 2026-12-30: the readings' too. The answer said yes before the rulings that took it back."""
        for name, token, seeds, said in (
                ("romogg-readings", "brc", (1, 2, 3, 4, 5), "Rom'ogg, readings: to rule on: seeds 1, 2, 3, 4, 5"),
                ("romogg-readings", "brc", (3,), "Rom'ogg, readings: to rule on: seed 3"),
                ("romogg", "brc", (36,), "Rom'ogg: the sets may start, to rule on: seed 36"),
                ("corla", "brc-corla", (1,), "Corla: three wins, to rule on: seed 1")):
            for play in ("reset", "trash"):
                if play == "trash" and len(seeds) > 1:
                    continue
                with self.subTest(name=name, seeds=seeds, play=play):
                    self.setUp()
                    self.realm.plays.update({(token, seed): play for seed in seeds})
                    report = self.play()
                    self.assertEqual((report["may_start"], report["left"], report["because"]), ("no", [], [said]))
                    ruled = self.rules(report, name, seeds, "lost" if play == "reset" else "disturbed")
                    self.assertEqual((ruled["may_start"], ruled["because"]), ("yes", []))
                    self.doCleanups()

    def test_a_ruling_on_the_readings_can_stop_him_after_all_ten_have_run(self):
        self.realm.plays.update({("brc", 1): "reset", ("brc", 2): "reset"})
        report = self.rules(self.play(), "romogg-readings", (1, 2), "disturbed")
        self.assertEqual((report["may_start"], len(report["because"])), ("no", 1))
        self.assertEqual(self.round(report, "romogg")["wins"], 10)
        self.assertRegex(report["because"][0], r"^Rom'ogg stopped: two disturbed tries \(seeds 1, 2: .*to the PM$")
        self.assertNotIn("fresh seed", brc_rounds.text(report))

    def test_eight_wins_are_the_answer_and_the_other_two_still_run(self):
        self.lose("brc", 40, 41)
        report = self.play()
        self.assertEqual(self.seeds("brc"), [*range(1, 6), *TEN, 47])
        self.assertEqual({k: self.round(report, "romogg")[k] for k in ("wins", "losses", "answer")},
                         dict(wins=8, losses=2, answer="the sets may start"))
        self.assertIn("10 of 10 settled", brc_rounds.text(report))

    def test_a_boss_that_stops_early_stops_neither_the_others_nor_the_full_run(self):
        self.realm.plays.update({("brc-corla", 1): "trash", ("brc-corla", 2): "trash"})
        report = self.play()
        self.assertEqual((self.seeds("brc-corla"), self.seeds("brc-beauty"), self.seeds("brc")[-1]),
                         ([1, 2], [42, 43, 44], 47))
        self.assertEqual(report["may_start"], "no")
        self.assertRegex(report["because"][0], "Corla stopped: two disturbed tries.*to the PM")

    def test_rom_ogg_s_fresh_seeds_are_not_spent_after_his_readings_stopped(self):
        self.realm.plays.update({("brc", 1): "stall", ("brc", 2): "stall"})
        report = self.play()
        self.assertEqual(self.seeds("brc"), [1, 2, 47])
        self.assertIn("the same fault 1", self.round(report, "romogg")["ended"] or "")
        self.assertEqual((report["may_start"], report["left"]), ("no", []))
        self.assertEqual([why for why in report["because"] if "Rom'ogg" in why],
                         ["Rom'ogg stopped: its first two tries ended in the same fault 1 (no path), to the PM"])

    def test_what_stops_rom_ogg_counts_over_both_his_rounds(self):
        """PM, 2026-12-30: two disturbed tries stop the boss, not the round; and seed 32 comes right after seed 5."""
        for play, seeds, ran, why in (("trash", (3, 33), (32, 33), r"two disturbed tries \(seeds 3, 33: "),
                                      ("abort", (5, 32), (32,), r"two harness faults in a row \(seeds 5 and 32\)"),
                                      ("stall", (32, 33), (32, 33), r"its first two tries ended in the same fault 1 ")):
            with self.subTest(play=play):
                self.setUp()
                self.realm.plays.update({("brc", seed): play for seed in seeds})
                report = self.play()
                self.assertEqual(self.seeds("brc"), [*range(1, 6), *ran, 47])
                self.assertEqual((report["may_start"], report["left"], len(report["because"])), ("no", [], 1))
                self.assertRegex(report["because"][0], f"^Rom'ogg stopped: {why}.*to the PM$")
                self.assertRegex(self.round(report, "romogg")["ended"] or "", why)
                for name in ("romogg-readings", "romogg"):  # he stopped, not one round of his
                    self.assertRegex(self.round(report, name)["stopped"] or "", why)
                self.doCleanups()

    def test_what_stops_rom_ogg_counts_in_the_order_his_tries_were_launched_in(self):
        """PM, 2026-12-30: his fresh tries first and then his readings, seed 41 comes right before seed 1, and seed 5 is far
        from seed 32."""
        for play, seeds, ran, why in (("abort", (41, 1), (1,), r"two harness faults in a row \(seeds 41 and 1\)"),
                                      ("abort", (5, 32), range(1, 6), None),
                                      ("trash", (33, 41), (), r"two disturbed tries \(seeds 33, 41: "),
                                      ("trash", (41, 2), (1, 2), r"two disturbed tries \(seeds 41, 2: ")):
            with self.subTest(play=play, seeds=seeds):
                self.setUp()
                self.realm.plays.update({("brc", seed): play for seed in seeds})
                fresh = self.play(only=("romogg",))
                report = self.play(only=("romogg-readings",), resume=fresh["out"], reason="his readings are left")
                self.assertEqual(self.seeds("brc"), [*TEN, *ran])
                for name in ("romogg-readings", "romogg"):
                    stopped = self.round(report, name)["stopped"]
                    self.assertRegex(stopped or "", why) if why else self.assertIsNone(stopped)
                self.assertEqual([row["seed"] for row in self.round(report, "romogg")["tries"]], [*TEN])
                self.doCleanups()

    def test_a_seed_that_the_guard_took_later_counts_where_it_was_played_again(self):
        """Seed 1's first attempt is void, and it was played again after seed 3: its fault comes right after that one's,
        not before seed 2's."""
        for faults, why in (((1, 3), r"two harness faults in a row \(seeds 3 and 1\)"), ((1, 2), None)):
            with self.subTest(faults=faults):
                tries = {p.name: [] for p in brc_rounds.ROUNDS}
                tries["corla"] = [Try(seed, shown=dict(launched=at), **(dict(harness=["x"]) if seed in faults else
                                                                        dict(pull="kill")))
                                  for seed, at in ((1, 4), (2, 2), (3, 3))]
                over = brc_rounds._over(part("corla"), tries)
                self.assertRegex(over or "", why) if why else self.assertIsNone(over)

    def test_a_win_with_a_living_puppy_is_shown_and_not_counted(self):
        self.realm.rooms[42] = ONE_LEFT
        report = self.play()
        self.assertEqual((self.seeds("brc-beauty"), self.round(report, "beauty")["wins"]), ([42, 43, 44, 45], 3))
        self.assertRegex(brc_rounds.text(report), r"seed 42.*1 of her puppies was alive")

    def test_the_report_counts_the_given_up_pulls_of_every_try_at_him(self):
        self.realm.said = {2: (GivenUpTest.UP, GivenUpTest.kept(9), GivenUpTest.he()),
                           33: (GivenUpTest.UP, GivenUpTest.UP, GivenUpTest.kept(9), GivenUpTest.he(fighting=2))}
        report = self.play()
        said = brc_rounds.text(report)
        for line in ("seed 1: 0 pulls given up", "seed 2: 1 pull given up, Rom'ogg was named after it",
                     "seed 33: 2 pulls given up, Rom'ogg was not named, but he came with 2 already fighting",
                     "seed 41: 0 pulls given up"):
            self.assertIn(f"  {line}\n", said)
        self.assertEqual(said.count("given up"), 5 + 10)  # his tries alone
        self.assertIn("Rom'ogg was named after a given-up pull in seed 2, for the PM", said.splitlines()[0])
        self.assertEqual(report["may_start"], "yes")

    def test_a_named_one_is_in_the_first_line_before_the_full_run_too(self):
        self.realm.said = {2: (GivenUpTest.UP, GivenUpTest.kept(9), GivenUpTest.he())}
        self.assertIn("in seed 2, for the PM", brc_rounds.text(self.play(only=["romogg-readings"])).splitlines()[0])

    def test_the_report_shows_her_room_as_the_record_has_it(self):
        """Whether 0039 took effect is a person's to say (PM, 2026-12-30): each puppy with boss=0, she with left=0."""
        self.realm.rooms.update({42: dict(ALONE, roomPullGivenUp=1, other=5), 43: {}})
        said = brc_rounds.text(self.play())
        self.assertIn("  seed 42, her room: roomPulls 4, roomPull1 meant=40011 in=40011 boss=0 left=na, roomPull2 meant=40008 "
                      "in=40008 boss=0 left=na, roomPull3 meant=40013 in=40013 boss=0 left=na, roomPull4 meant=none in=none "
                      "boss=1 left=0, roomPullGivenUp 1\n", said)
        self.assertNotIn("seed 43, her room", said)

    def test_with_a_guard_file_nobody_can_read_a_living_puppy_is_no_disturbed_try(self):
        """The machine may have been paused under it: only a person can say what it was."""
        self.realm.rooms.update({42: ONE_LEFT, 43: ONE_LEFT})
        report = self.play(only=("beauty",))
        self.assertIn("two disturbed tries", " ".join(report["because"]))
        self.write(report, sets.VOID_FILE, "{")
        again = brc_rounds.reread(report["out"])
        self.assertNotIn("Beauty stopped", " ".join(again["because"]))
        said = brc_rounds.text(again)
        self.assertNotIn("None", said)
        self.assertIn("  seed 42: 1 of her puppies was alive as she was engaged\n", said)
        self.assertRegex(again["because"][0], r"guard-void\.json: unreadable")

    def test_an_error_after_the_last_round_keeps_the_answer_at_no(self):
        self.play()
        self.dies_as_asked(2 * len(self.ran()))
        with patch.object(brc_rounds, "_played", return_value=([], [])):
            report = self.play()
        self.assertEqual((report["left"], report["may_start"], len(report["because"])), ([], "no", 1))
        self.assertRegex(report["because"][0], "^the session stopped on an error: the world ended by itself after ")
        self.assertEqual(brc_rounds.reread(report["out"])["because"], report["because"])

    def test_only_the_rounds_asked_for_run_and_the_rest_keeps_the_answer_at_no(self):
        report = self.play(only=("corla", "beauty"))
        self.assertEqual(sorted({token for token, _ in self.ran()}), ["brc-beauty", "brc-corla"])
        self.assertEqual((report["may_start"], report["left"]), ("no", ["romogg-readings", "romogg", "full"]))
        self.refused("no round karsh", only=("karsh",))

    def test_a_single_round_that_was_not_played_keeps_the_answer_at_no(self):
        names = [part.name for part in brc_rounds.ROUNDS]
        for part in brc_rounds.ROUNDS:
            with self.subTest(left=part.name):
                self.setUp()
                report = self.play(only=[name for name in names if name != part.name])
                self.assertEqual((report["may_start"], report["left"]), ("no", [part.name]))
                self.assertEqual(report["because"], ["the full run: not played" if part.name == "full" else
                                                     f"{part.called}: not played to the end"])
                self.doCleanups()

    # A fault

    def test_a_crash_under_a_try_goes_to_the_pm_whatever_came_after(self):
        """PM, 2026-12-30: it said yes, and seven lines below that a fault was to be repaired first."""
        self.realm.plays[("brc-corla", 1)] = "crash"
        report = self.play(resume=self.play()["out"], reason="a loose cable")
        self.assertEqual((self.round(report, "corla")["wins"], report["left"]), (3, []))
        crash = "Corla seed 1: the server went down, to the PM"
        self.assertEqual((report["may_start"], report["because"]),
                         ("no", ["Corla: three wins, to rule on: seed 1", crash]))
        for ruling in ("none", "lost"):
            ruled = self.rules(report, "corla", (1,), ruling)
            self.assertEqual((ruled["may_start"], ruled["because"]), ("no", [crash]))
            self.assertNotIn("outside a try", brc_rounds.text(ruled).splitlines()[0])

    def test_a_hang_under_a_try_goes_to_the_pm_too(self):
        self.realm.plays[("brc-corla", 1)] = "wipe"
        report = self.play(resume=self.hangs("tp-1", only=("corla",))["out"], reason="it hung")
        self.assertEqual((self.round(report, "corla")["answer"], report["left"]), ("three wins", []))
        self.assertEqual((report["may_start"], report["because"]),
                         ("no", ["Corla seed 1: the server stopped answering, to the PM"]))

    def test_any_other_fault_is_named_in_the_first_line_and_keeps_nothing_once_ruled(self):
        self.realm.plays.update({("brc", 4): "stall", ("brc-corla", 2): "stall", ("brc-beauty", 42): "script"})
        self.realm.errors = ["Script: `boss_x` Spell: `1` AuraScript::GetTarget called in a hook"]
        report = self.play()
        self.assertEqual((report["may_start"], len(report["because"])), ("no", 3))  # each waits for a person
        plans = {(t["seed"], t["plan"]) for name in ("romogg-readings", "corla", "beauty")
                 for t in self.round(report, name)["tries"] if t["open"]}
        self.write(report, "rulings.json", [dict(plan=plan, seed=seed, ruling="none", reason="read", by="PM")
                                            for seed, plan in plans])
        report = brc_rounds.reread(report["out"])
        self.assertEqual((report["may_start"], report["because"]), ("yes", []))
        told = brc_rounds.text(report)
        self.assertIn("fault 1: Rom'ogg, readings, seed 4; fault 1: Corla, seed 2; a script's error: Beauty, seed 42; "
                      "a script's error: the full run, seed 47", told.splitlines()[0])
        self.assertIn("\nFaults: Rom'ogg, readings seed 4: ", told)  # none that has to be repaired before the sets run
        self.assertNotIn("before the sets run", told)

    # One call, one world

    def test_a_crash_stops_the_call_and_a_resume_needs_its_reason(self):
        self.realm.plays[("brc", 33)] = "crash"
        report = self.play()
        self.assertIn("the world ended by itself", report["error"])
        self.assertEqual((self.starts, report["may_start"]), (1, "no"))
        self.refused("--reason", resume=report["out"])
        again = self.play(resume=report["out"], reason="a loose cable")
        self.assertEqual((self.starts, self.seeds("brc").count(33), again["left"]), (2, 1, []))
        self.assertIn("a loose cable", brc_rounds.text(again))

    def test_a_world_that_ended_under_no_try_is_named_and_holds_nothing_once_explained(self):
        """PM, 2026-12-30: a person has read why, but the first line shall not keep quiet about it."""
        self.realm.plays[("brc-corla", 1)] = "early"
        report = self.play()
        self.assertRegex(report.get("error", ""), "by itself before Corla seed 1 launched")
        del self.realm.plays[("brc-corla", 1)]
        again = self.play(resume=report["out"], reason="a loose cable")
        self.assertEqual((again["may_start"], again["because"], again["left"]), ("yes", [], []))
        self.assertIn("the world ended or hung once outside a try, see below", brc_rounds.text(again).splitlines()[0])

    def test_a_world_that_the_guard_took_before_a_launch_is_no_such_end(self):
        """Also where the runner never read the plan, so that the end names none."""
        for play, state in (("early", "launched"), ("unread", sets.VOID_NOT_NOTED)):
            with self.subTest(play):
                self.setUp()
                self.realm.plays[("brc-corla", 2)] = play
                self.named_late("tp-2", 2, json.dumps(dict(void=[dict(reason="game", tries=[
                    dict(plan="tp-2", set="corla", seed=2, state=state)])])))
                report = self.play(only=("corla",))
                self.assertEqual([end["reason"] for end in report["world_ended"]], ["held by the guard (game)"])
                self.assertNotIn("outside a try", brc_rounds.text(report).splitlines()[0])
                self.doCleanups()

    def test_a_world_that_the_guard_took_is_not_booted_again_in_the_same_call(self):
        self.realm.plays[("brc", 1)] = "crash"
        self.pause("tp-1")
        report = self.play()
        self.assertEqual(self.starts, 1)
        self.assertRegex(report["error"], "one call starts one world.*--resume.*--reason")
        self.realm.plays.clear()
        self.realm.plays[("brc", 47)] = "hang"
        self.clock.on_sleep = self.realm.tick
        again = self.play(resume=report["out"], reason="the owner played")
        self.assertEqual((self.starts, self.seeds("brc")[:3], again["may_start"]), (2, [1, 1, 2], "yes"))
        self.assertNotIn("outside a try", brc_rounds.text(again).splitlines()[0])

    def test_every_resume_needs_a_reason_and_keeps_it_with_its_time(self):
        self.owner = [None, "the owner is online"]
        report = self.play()
        self.assertEqual((report["paused"], report["may_start"]), ("the owner is online", "no"))
        self.refused("--reason", resume=report["out"])
        self.refused("--reason", resume=report["out"], reason="  ")
        again = self.play(resume=report["out"], reason="the owner has left")
        self.assertEqual([r["reason"] for r in again.get("resumed", [])], ["the owner has left"])
        self.assertRegex(again["resumed"][0]["at"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertEqual(self.seeds("brc"), [*range(1, 6), *TEN, 47])

    # A seed is played once on a build

    def test_a_round_does_not_start_where_another_folder_of_the_build_has_played_its_seeds(self):
        old = self.diag(only=("corla",))
        name = Path(old["out"]).name
        self.refused(f"Corla.*seeds 1, 2, 3.*{name}")
        self.refused(f"Corla.*{name}", reason="again")
        report = self.play(only=("beauty",))
        self.assertEqual(self.round(report, "beauty")["wins"], 3)
        self.refused(f"Beauty.*{Path(report['out']).name}", only=("beauty",))

    def test_rom_ogg_from_the_entrance_and_the_full_run_are_one_start(self):
        self.diag(only=("romogg",))
        self.refused("Rom'ogg, readings.*seeds 1, 2, 3, 4, 5", only=("romogg-readings",))
        self.assertEqual(self.round(self.play(only=("romogg",)), "romogg")["wins"], 10)

    def test_another_build_s_seeds_are_free_and_another_configuration_s_need_a_reason(self):
        build = dict(revisions="a", worldserver_sha256="a")
        self.source = dict(build, configs={"a.conf": "old"})
        old = self.diag(only=("corla",))
        self.source = dict(build, configs={"a.conf": "new"})
        self.refused("another configuration.*--reason", only=("corla",))
        self.refused("which names what changed: a.conf$", only=("corla",), reason="the mana value was wrong")
        report = self.play(only=("corla",), reason="the mana value in a.conf was wrong")
        self.assertEqual(self.round(report, "corla")["wins"], 3)
        self.assertRegex(brc_rounds.text(report),
                         rf"{Path(old['out']).name}.*a\.conf.*the mana value in a.conf was wrong")
        self.source = dict(build, configs={}, worldserver_sha256="b")  # built again without a new commit
        self.refused("another configuration.*--reason", only=("corla",))
        self.source = dict(build, revisions="b")
        self.assertEqual(self.round(self.play(only=("corla",)), "corla")["wins"], 3)

    def test_a_resume_names_only_the_seeds_it_plays_again_itself(self):
        build = dict(revisions="a", worldserver_sha256="a")
        self.source = dict(build, configs={"a.conf": "old"})
        self.diag(only=("corla",))
        self.source, self.owner = dict(build, configs={"a.conf": "new"}), [None, None, "the owner is online"]
        report = self.play(only=("corla",), reason="the mana value in a.conf was wrong")
        self.assertEqual(self.seeds("brc-corla"), [1, 2, 3, 4, 5, 1, 2])
        again = self.play(resume=report["out"], only=("corla",), reason="the owner has left")
        self.assertEqual([(p["what"], p["reason"]) for p in again["played_before"]],
                         [("Corla, seeds 1, 2, 3, 4, 5", "the mana value in a.conf was wrong")])  # not the resume's

    def test_a_resume_that_plays_more_seeds_again_has_to_name_what_changed_too(self):
        """Its reason stood beside them as if it were one: "the owner has left" (#878's review)."""
        self.source = dict(revisions="a", configs={"a.conf": "old"})
        self.diag(only=("corla",))
        self.source = dict(revisions="a", configs={"a.conf": "new"})
        out = self.play(only=("beauty",))["out"]
        self.refused("which names what changed: a.conf$", resume=out, only=("corla",), reason="the owner has left")
        again = self.play(resume=out, only=("corla",), reason="the owner has left; the mana value in A.CONF was wrong")
        self.assertEqual([p["what"] for p in again["played_before"]], ["Corla, seeds 1, 2, 3, 4, 5"])

    def replay(self, *lost, source=({"a.conf": "old"}, {"a.conf": "new"}), **kw):
        """Corla's round on a configuration that lost these seeds, then every round on another one."""
        build = dict(revisions="a", worldserver_sha256="a")
        self.source = dict(build, configs=source[0])
        self.lose("brc-corla", *lost)
        old = self.play(only=("corla",))
        self.source = dict(build, configs=source[1])
        for seed in lost:
            del self.realm.plays["brc-corla", seed]
        return Path(old["out"]), self.play(**dict(reason="the mana value in a.conf was wrong") | kw)

    def test_seeds_played_again_under_another_configuration_never_say_yes(self):
        old, report = self.replay(1, 3, 4)
        self.assertEqual(self.round(report, "corla")["answer"], "three wins")
        self.assertEqual(report["may_start"], "to the PM")
        self.assertRegex(brc_rounds.text(report).splitlines()[0],
                         rf"^May the sets start\? to the PM: Corla, seeds 1, 2, 3, 4 .*played before.*{old.name}")
        self.assertEqual(brc_rounds.reread(report["out"])["may_start"], "to the PM")

    def test_a_no_stays_a_no_beside_seeds_played_again(self):
        _, report = self.replay(1, 3, 4, only=("corla",))
        self.assertEqual(report["may_start"], "no")
        self.assertRegex("; ".join(report["because"]),
                         "the full run: not played.*Corla, seeds 1, 2, 3, 4 .*played before")

    def test_the_older_tries_keep_their_place_and_their_result(self):
        old, report = self.replay(1, 3, 4, only=("corla",))
        shutil.rmtree(old)
        [before] = brc_rounds.reread(report["out"])["played_before"]
        self.assertEqual([(t["seed"], t["counted"]) for t in before.get("tries", [])],
                         [(1, "lost"), (2, "kill"), (3, "lost"), (4, "lost")])
        self.assertRegex(brc_rounds.text(report),
                         "(?s)the mana value in a.conf was wrong.*seed 1: lost pull.*seed 2: kill.*seed 4: lost")

    def test_an_older_result_is_the_one_a_person_gave_it(self):
        self.source, self.realm.plays["brc-corla", 1] = dict(revisions="a", configs={"a.conf": "old"}), "noend"
        old = self.play(only=("corla",))
        plan = next(t["plan"] for t in self.round(old, "corla")["tries"] if t["seed"] == 1)
        self.write(old, "rulings.json", [dict(plan=plan, seed=1, ruling="lost", reason="read", by="PM")])
        self.source, self.realm.plays["brc-corla", 1] = dict(revisions="a", configs={"a.conf": "new"}), "kill"
        [before] = self.play(only=("corla",), reason="the mana value in a.conf was wrong")["played_before"]
        self.assertEqual([(t["seed"], t["counted"]) for t in before.get("tries", [])],
                         [(1, "lost"), (2, "kill"), (3, "kill"), (4, "kill")])

    def test_an_older_result_is_that_boss_s_own(self):
        self.source = dict(revisions="a", configs={"a.conf": "old"})
        self.lose("brc-corla", 1)
        self.diag(only=("corla", "karsh"))  # Karsh was won on the same seed
        self.source = dict(revisions="a", configs={"a.conf": "new"})
        [before] = self.play(only=("corla",), reason="the mana value in a.conf was wrong")["played_before"]
        self.assertEqual([t["counted"] for t in before["tries"]][:2], ["lost", "kill"])

    def test_an_older_full_run_keeps_its_end_too(self):
        for lost_at, play, said in ((None, "hang", "all five killed"), ("beauty", "hang", "lost at Beauty"),
                                    (None, "crash", brc_diag.WENT_DOWN)):
            with self.subTest(said):
                self.setUp()
                self.source = dict(revisions="a", configs={"a.conf": "old"})
                self.realm.lost_at, self.realm.plays["brc", 47] = lost_at, play
                self.play(only=("full",))
                self.source = dict(revisions="a", configs={"a.conf": "new"})
                self.realm.lost_at, self.realm.plays["brc", 47] = None, "hang"
                [before] = self.play(only=("full",), reason="the mana value in a.conf was wrong")["played_before"]
                self.assertEqual([(t["seed"], t["verdict"]) for t in before.get("tries", [])], [(47, said)])

    def test_an_older_folder_whose_tries_nobody_can_read_says_so(self):
        self.source = dict(revisions="a", configs={"a.conf": "old"})
        self.write(self.play(only=("corla",)), "rulings.json", "no list")
        self.source = dict(revisions="a", configs={"a.conf": "new"})
        report = self.play(only=("corla",), reason="the mana value in a.conf was wrong")
        [before] = report["played_before"]
        self.assertEqual([(t["seed"], t["counted"]) for t in before.get("tries", [])],
                         [(1, None), (2, None), (3, None)])
        self.assertRegex(brc_rounds.text(report), "seed 1: can't be read .*rulings.json")
        self.assertEqual(self.round(report, "corla")["wins"], 3)

    def test_an_older_run_that_the_guard_held_is_no_try_and_says_so(self):
        self.source = dict(revisions="a", configs={"a.conf": "old"})
        old = self.play(only=("corla",))
        plan = next(t["plan"] for t in self.round(old, "corla")["tries"] if t["seed"] == 1)
        self.write(old, sets.VOID_FILE, dict(void=[dict(reason="game", tries=[
            dict(plan=plan, set="corla", seed=1, state="done")])]))
        self.source = dict(revisions="a", configs={"a.conf": "new"})
        [before] = self.play(only=("corla",), reason="the mana value in a.conf was wrong")["played_before"]
        self.assertEqual([(t["seed"], t["counted"], t["verdict"]) for t in before.get("tries", [])],
                         [(1, None, "no try: held by the guard or cut off"), (2, "kill", "kill"), (3, "kill", "kill")])

    def test_what_changed_is_measured_and_named_file_by_file(self):
        old = {"worldserver.conf": "1", "modules/mod_dungeon_clear.conf": "2"}
        _, report = self.replay(source=(old, {**old, "modules/mod_dungeon_clear.conf": "3"}), only=("corla",),
                                reason="mod_dungeon_clear.conf had the old camp")
        [before] = report["played_before"]
        self.assertEqual(before.get("changed"), ["modules/mod_dungeon_clear.conf"])
        self.source = dict(self.source, worldserver_sha256="b")
        self.refused("what changed: the worldserver, modules/mod_dungeon_clear.conf$", only=("corla",))

    def test_other_rows_and_another_judge_are_named_as_what_changed(self):
        self.source = dict(revisions="a", configs={}, judge="a")
        self.play(only=("corla",))
        for judge, creature, said in (("a", "9", "the world's rows"), ("b", "1", "the judge's commit")):
            with self.subTest(said):
                self.source["judge"], self.rows["creature"] = judge, creature
                self.refused(f"what changed: {said}$", only=("corla",))

    def test_a_reason_without_anything_to_explain_is_refused(self):
        self.refused("--reason", reason="because")

    def test_a_folder_that_cannot_be_read_blocks_every_round(self):
        for name in ("20261225_000000-brc-diag-aaaaaaaa", "20261225_000000-brc-rounds-aaaaaaaa"):
            with self.subTest(name=name):
                folder = self.root / "data/runs" / name
                folder.mkdir()
                self.refused(f"{name}.*can't be read", only=("corla",))
                (folder / "state.json").write_text("{", encoding="utf-8")
                self.refused(f"{name}.*can't be read", only=("corla",))
                (folder / "state.json").unlink()
                folder.rmdir()

    def test_a_renamed_folder_still_tells_of_its_tries(self):
        """#878's review: a folder called old-corla was passed over, and three lost seeds ran again without a word."""
        for played in ("diag", "play"):
            with self.subTest(played=played):
                self.setUp()
                out = Path(getattr(self, played)(only=("corla",))["out"])
                out.rename(out.with_name("old-corla"))
                self.refused("Corla, seeds 1, 2, 3.* in old-corla", only=("corla",))
                self.doCleanups()

    def test_a_folder_that_looks_like_one_of_these_and_cannot_be_read_blocks_whatever_its_name(self):
        for name, files, blocks in (
                ("torn", {"state.json": '{"kind": "dojo-brc-rounds", "format"'}, True),
                ("torn-diag", {"state.json": '{"kind": "dojo-brc-diag", "format"'}, True),
                ("only-its-report", {"rounds-report.json": "{}"}, True),
                ("only-a-diagnosis", {"diag-report.json": "{}", "state.json": "[]"}, True),
                ("without-its-kind", {"diag-report.json": "{}", "state.json": "{}"}, True),
                ("a-set-torn", {"state.json": '{"kind": "dojo-brc-sets", "format"'}, False),
                ("20261225_000000-brc-diag-aaaaaaaa", {"state.json": '{"kind": "dojo-brc-sets"}'}, False),
                ("empty", {}, False), ("notes", {"state.json": "[]"}, False)):
            with self.subTest(name=name):
                self.setUp()
                folder = self.root / "data/runs" / name
                folder.mkdir()
                for file, text in files.items():
                    (folder / file).write_text(text, encoding="utf-8")
                if blocks:
                    self.refused(f"{name} can't be read", only=("corla",))
                else:
                    try:
                        self.play(only=("corla",))
                    except LayoutError as error:
                        self.fail(str(error))
                    self.assertEqual(self.seeds("brc-corla"), [1, 2, 3])
                self.doCleanups()

    def test_a_copy_of_a_folder_does_not_hide_what_the_folder_has_played_since(self):
        self.owner = [None, None, "the owner is online"]
        out = Path(self.play(only=("corla",))["out"])
        copy = self.root / "backup" / out.name
        shutil.copytree(out, copy)
        self.lose("brc-corla", 3, 4, 5)
        self.assertEqual(self.round(self.play(resume=out, reason="they left", only=("corla",)), "corla")["losses"], 3)
        self.refused(f"Corla, seeds 3, 4, 5 in {out.name}", resume=copy, reason="they left", only=("corla",))

    def test_a_runner_killed_before_its_launch_can_go_on_in_its_own_folder(self):
        self.owner = [None, "the owner is online"]
        out = Path(self.play(only=("corla",))["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([(run["set"], run["seed"]) for run in state["runs"]], [("corla", 1)])
        state["inflight"] = dict(state["runs"][0], seed=2, plan="tp-77", run=None)
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        report = self.play(resume=out, reason="its runner was killed", only=("corla",))
        self.assertEqual((self.seeds("brc-corla"), self.round(report, "corla")["wins"]), ([1, 2, 3], 3))

    # Held by the guard

    def test_a_held_try_is_listed_with_what_it_read(self):
        """#878's review: a full run lost at Karsh, then held, was played again and nothing said that it was lost."""
        self.realm.lost_at = "karsh"
        self.lose("brc-corla", 1)
        report = self.play(only=("corla", "full"))
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        held = [dict(plan=e["plan"], set=e["set"], seed=e["seed"], state="done") for e in state["runs"]
                if (e["set"], e["seed"]) in (("corla", 1), ("full", 47))]
        self.write(report, sets.VOID_FILE, dict(void=[dict(reason="game", tries=held)]))
        again = brc_rounds.reread(report["out"])
        self.assertEqual({(v["set"], v["seed"]): v.get("read") for v in again["voids"]},
                         {("corla", 1): "lost pull", ("full", 47): "lost at Karsh"})
        self.assertRegex(brc_rounds.text(again),
                         "corla seed 1 .*read as: lost pull.*full seed 47 .*read as: lost at Karsh")

    # The full run

    def full(self, report):
        return report.get("full") or dict(bars={}, unreadable={}, problem=None, killed=None, seconds=None)

    def test_the_full_run_says_per_bar_whether_the_judge_could_read_it(self):
        self.realm.extra = [TOLD]
        full = self.full(self.play(only=("full",)))
        self.assertEqual(tuple(full["bars"]), brc.ORDER)
        self.assertEqual({name for name, said in full["bars"].items() if said == "not from this run"},
                         {"G8", "G9", "G10", "C8"})
        self.assertEqual({name for name, said in full["bars"].items() if said == "readable"},
                         set(brc.ORDER) - {"G1", "G8", "G9", "G10", "C8"})  # the fake realm's rows are too few for G1
        self.assertIn("ids entries=0/33", full["bars"]["G1"])
        self.assertEqual((full["unreadable"], full["problem"], full["killed"], full["seconds"]), ({}, None, 5, 1800))

    def test_a_line_the_judge_can_t_read_is_named_beside_the_bars(self):
        self.realm.extra = ["dojo_brc_flat spell=x amount=1"]
        full = self.full(self.play(only=("full",)))
        self.assertEqual(list(full["unreadable"]), ["flat"])

    def test_the_full_run_s_part_says_neither_pass_nor_fail(self):
        for lost_at in (None, "karsh"):
            with self.subTest(lost_at=lost_at):
                self.setUp()
                self.realm.lost_at, self.realm.took = lost_at, 9000
                report = self.play(only=("full",))
                told = brc_rounds.text(report) + json.dumps(report.get("full"))
                self.assertIn("The full run", told)
                self.assertNotRegex(told.lower(), r"\bpass|\bfail")
                self.doCleanups()

    def test_it_prints_the_run_s_own_readings(self):
        told = brc_rounds.text(self.play(only=("full",)))
        for words in ("5 bosses dead", "1800 s", "restManaPct 65", "average 238.0", "zealots_evolved 2",
                      "obsidius: pull 2 kill in 65.0 s"):
            self.assertIn(words, told)

    def test_a_full_run_that_does_not_clear_the_dungeon_goes_to_the_pm_wherever_it_is_lost(self):
        """PM, 2026-12-30: lost at Rom'ogg it said yes, although nobody had seen Karsh and Obsidius on the build."""
        for lost_at, label in brc_rounds.LABELS.items():
            with self.subTest(lost_at=lost_at):
                self.setUp()
                self.realm.lost_at = lost_at
                report = self.play()
                self.assertEqual((report["may_start"], report["because"]),
                                 ("no", [f"the full run was lost at {label}, to the PM before the first judged run"]))
                self.doCleanups()

    def test_a_full_run_slower_than_a_set_s_clear_goes_to_the_pm(self):
        """The runner lets a run go on for an hour, but the sets' judge counts a clear up to 2700 s."""
        for took, because in ((2700, []), (2701, ["the full run has no usable result: all five died, but it took 2701 s, "
                                                  "and a clear takes 2700 s at most, to the PM"])):
            with self.subTest(took=took):
                self.setUp()
                self.realm.took = took
                report = self.play()
                self.assertEqual((report["may_start"], report["because"]), ("no" if because else "yes", because))
                self.doCleanups()

    def test_a_full_run_whose_party_regrouped_goes_to_the_pm(self):
        """PM, 2027-01-01: it is no clear, and not because of its time."""
        self.realm.regroups = [{"t": 60, "entry": brc.ENTRIES["romogg"]}]
        report = self.play()
        self.assertEqual((report["may_start"], report["because"]),
                         ("no", ["the full run has no usable result: all five died, but the party had regrouped, and "
                                 "such a run is no clear, to the PM"]))

    def test_a_full_run_with_an_encounter_line_nobody_can_read_goes_to_the_pm_won_or_lost(self):
        """PM, 2026-12-30: whatever its record counts."""
        for lost_at in (None, "karsh"):
            with self.subTest(lost_at=lost_at):
                self.setUp()
                self.realm.lost_at, self.realm.extra = lost_at, ["brc_encounter boss=x"]
                report = self.play()
                self.assertEqual((report["may_start"], len(report["because"])), ("no", 1))
                self.assertRegex(report["because"][0], r"^the full run has no usable result: its encounter lines can't be "
                                                       r"read \(brc_encounter: .*\), to the PM$")
                self.doCleanups()

    def test_a_full_run_with_a_torn_line_goes_to_the_pm_won_or_lost(self):
        """PM, 2026-12-30: whatever its record counts. The readers skip a line whose name they don't find, so nothing said
        that one was lost."""
        for line in ("stuckbrc_encounter boss=karsh event=wipe ms=1000 alive=0 deaths=5",
                     "0.0 yddojo_brc_end instance=? pull=1 boss=karsh result=wipe ms=1000 boss_pct=1.00 alive=0 raz=1",
                     "brc_encoun", "dojo_brc_end instance=? pull=1 boss=karsh res"):
            for lost_at in (None, "karsh"):
                with self.subTest(line=line, lost_at=lost_at):
                    self.setUp()
                    self.realm.lost_at, self.realm.extra = lost_at, [line]
                    report = self.play()
                    self.assertEqual((report["may_start"], report["because"]),
                                     ("no", ["the full run has no usable result: a line of its log can't be read, to the PM"]))
                    self.assertIsNone(self.full(report)["lost"])
                    self.doCleanups()

    def test_a_party_lost_on_its_way_to_karsh_goes_to_the_pm_too(self):
        self.realm.lost_at, self.realm.engaged = "karsh", False
        self.assertEqual(self.play()["because"], ["the full run was lost on the way to Karsh, to the PM before the first "
                                                  "judged run"])

    def test_a_record_that_counts_other_bosses_than_the_lines_is_no_result(self):
        for counted in (4, 5):
            with self.subTest(counted=counted):
                self.setUp()
                self.realm.counted, self.realm.lost_at = counted, "beauty" if counted == 5 else None
                self.assertIn(f"its record counts {counted} bosses dead, its lines {3 if counted == 5 else 5}",
                              self.full(self.play())["problem"] or "")
                self.doCleanups()

    def test_a_crash_in_the_full_run_is_no_result_and_it_does_not_run_again(self):
        self.realm.plays[("brc", 47)] = "crash"
        report = self.play(only=("full",))
        self.assertEqual(self.full(report)["problem"], "the server went down")
        again = self.play(resume=report["out"], reason="a loose cable")
        self.assertEqual((self.seeds("brc").count(47), again["may_start"]), (1, "no"))
        self.assertEqual([why for why in again["because"] if "went down" in why],
                         ["the full run has no usable result: the server went down, to the PM"])  # once

    def test_a_bar_that_the_judge_can_t_read_stands_in_the_first_line(self):
        """C5 too, where no line of the run tells of a bot to run and a bot that is stuck (PM, 2026-12-31)."""
        for extra, unread in (([TOLD], "G1"), ([], "G1, C5")):
            with self.subTest(unread):
                self.setUp()
                self.realm.extra = extra
                first = brc_rounds.text(self.play()).splitlines()[0]
                self.assertIn(f"yes (the judge could not read {unread} from the full run). ", first)
                self.doCleanups()

    def test_what_a_person_should_read_of_the_full_run_stands_in_the_first_line_and_holds_nothing(self):
        self.realm.errors = ["Something nobody has read"]
        report = self.play()
        self.assertEqual((report["may_start"], report["because"]), ("yes", []))
        self.assertIn("the full run has something to look at", brc_rounds.text(report).splitlines()[0])

    def test_a_full_run_without_a_usable_result_keeps_the_answer_at_no(self):
        for name, spoil in (("gear", lambda: self.wear.update({"tp-22": (196.0, 193.0)})),
                            ("settings", lambda: self.realm.rested.update({"tp-22": dict(settings=dict(rest.GATE, restManaPct=0))})),
                            ("setup", lambda: self.realm.plays.update({("brc", 47): "setup"}))):
            with self.subTest(name=name):
                self.setUp()
                spoil()
                report = self.play()
                self.assertEqual((self.ran()[-1], report["may_start"]), (("brc", 47), "no"))
                self.assertRegex(" ".join(report["because"]), "the full run has no usable result|stopped on an error")
                self.assertTrue(self.full(report)["problem"])
                self.doCleanups()

    def hangs(self, plan, **kw):
        """That plan's world hangs after its record, so nobody can read what its group wore (PM, 2026-12-30)."""
        def unread():
            raise gear.Unread("1 of its 5 characters still online")
        self.wear = {plan: unread}
        with patch.object(sets.world, "stop", side_effect=sets.world.WorldError("still running 180 s after shutdown")):
            report = self.play(**kw)
        self.running = False  # by a person's hand
        return report

    def test_a_full_run_whose_group_was_never_saved_is_no_result_won_or_lost(self):
        for lost_at in (None, "beauty"):
            with self.subTest(lost_at=lost_at):
                self.setUp()
                self.realm.lost_at = lost_at
                report = self.hangs("tp-1", only=("full",))
                self.assertRegex(self.full(report)["problem"] or "", "^what its group wore can't be read: .*still online; the "
                                                                     "server stopped answering$")
                self.doCleanups()

    def test_a_win_whose_group_was_never_saved_counts_for_nothing_and_a_loss_stays_one(self):
        for play, counts in (("kill", (3, 0, [1])), ("wipe", (3, 1, []))):
            with self.subTest(play=play):
                self.setUp()
                self.realm.plays[("brc-corla", 1)] = play
                hung = self.hangs("tp-1", only=("corla",))["out"]
                with self.assertRaisesRegex(LayoutError, "the server stopped answering after Corla seed 1; .*--reason"):
                    self.play(resume=hung, only=("corla",))
                report = self.play(resume=hung, only=("corla",), reason="it hung")
                corla = self.round(report, "corla")
                self.assertEqual((corla["wins"], corla["losses"], [t["seed"] for t in corla["tries"] if t["harness"]]), counts)
                self.assertEqual(self.seeds("brc-corla").count(1), 1)
                self.doCleanups()

    def test_the_full_run_runs_once_and_a_ruling_on_it_is_refused(self):
        report = self.play(only=("full",))
        self.write(report, "rulings.json", [dict(plan="tp-1", seed=47, ruling="lost", reason="x", by="PM")])
        with self.assertRaisesRegex(LayoutError, "the full run: nothing to rule on"):
            brc_rounds.reread(report["out"])

    # Read again, and by nobody else

    def test_the_report_is_written_again_from_the_folder_alone_with_the_rulings(self):
        self.lose("brc", 32, 33)
        self.realm.plays[("brc", 34)] = "noend"
        report = self.play()
        self.assertEqual((report["may_start"], self.round(report, "romogg")["answer"]), ("no", None))
        plan = next(t["plan"] for t in self.round(report, "romogg")["tries"] if t["seed"] == 34)
        self.write(report, "rulings.json", [dict(plan=plan, seed=34, ruling="lost", reason="read", by="PM")])
        again = brc_rounds.reread(report["out"])
        self.assertEqual(self.round(again, "romogg")["answer"], "improve first")
        kept = json.loads((Path(report["out"]) / "rounds-report.json").read_text(encoding="utf-8"))
        self.assertEqual(kept["because"], again["because"])
        self.assertEqual((Path(report["out"]) / "rounds-report.txt").read_text(encoding="utf-8"), brc_rounds.text(again))

    def test_the_diagnosis_and_the_rounds_do_not_take_each_other_s_folders(self):
        rounds, old = self.play(only=("beauty",)), self.diag(only=("karsh",))
        for read in (lambda: brc_diag.reread(rounds["out"]), lambda: brc_rounds.reread(old["out"]),
                     lambda: brc_diag.run(self.layout, resume=rounds["out"], log=lambda _: None),
                     lambda: brc_rounds.run(self.layout, resume=old["out"], reason="x", log=lambda _: None)):
            with self.assertRaisesRegex(LayoutError, " is no "):
                read()

    def test_realm_sets_never_takes_the_full_run_s_folder_for_its_own(self):
        out = Path(self.play(only=("full",))["out"])
        self.assertRegex(out.name, r"^\d{8}_\d{6}-brc-rounds-[0-9a-f]{8}$")
        self.assertFalse((out / "report.json").exists())
        real = self.root / "data/runs/20261225_000000-brc-sets-aaaaaaaa"
        real.mkdir()
        (real / "state.json").write_text(json.dumps(dict(kind="dojo-brc-sets", source=self.source, runs=[], faults=[])),
                                         encoding="utf-8")
        found = {a["folder"] for a in sets.attempts(self.layout, sets.BRC, self.root / "elsewhere", self.source)}
        self.assertEqual(found, {real.name})
        self.assertEqual([run["folder"] for run in sets._stim_runs(self.layout, sets.BRC, self.source)], [])
        for take in (lambda: sets.run(self.layout, sets.BRC, resume=out, log=lambda _: None),
                     lambda: sets.rejudge(self.layout, sets.BRC, out, log=lambda _: None)):
            with self.assertRaises(LayoutError):
                take()


class AgainRulesTest(unittest.TestCase):
    """The second plan's table (PM, 2026-12-31 03:51)."""

    def test_the_table_is_the_order_s(self):
        self.assertEqual(tuple(brc_rounds.PLANS), ("r4", "r5", "r5-rows"))
        self.assertEqual(tuple(p.name for p in brc_rounds.PLANS["r5"]), NAMES_R5)
        self.assertEqual({part(name).ends for name in NAMES_R5 if name not in ("corla-again", "beauty-again")},
                         {brc_rounds.ALL})
        for name in ("corla", "beauty"):
            self.assertEqual((part(f"{name}-again").ends, part(f"{name}-again").answers), (part(name).ends, ()))
        for line, boss in zip(RULING_R5.splitlines(), ("romogg", "romogg", "corla", "beauty", "")):
            name, start, seeds, *_ = (cell.strip(" `") for cell in line.strip("| ").split("|"))
            with self.subTest(name=name):
                first, last = (int(n) for n in (re.findall(r"\d+", seeds) * 2)[:2])
                self.assertEqual((part(name).key, part(name).boss, part(name).seeds),
                                 (start, boss, tuple(range(first, last + 1))))

    def test_no_seed_of_it_is_used_by_anything_else(self):
        seeds = [seed for p in brc_rounds.PLANS["r5"] for seed in p.seeds]
        self.assertEqual(seeds, [*FIVE, *MORE, *range(77, 82), *range(72, 77), 58])
        used = {seed for p in brc_rounds.PLANS["r4"] for seed in p.seeds}
        used |= {seed for spec in sets.BRC.specs for seed in spec.seeds()} | set(range(1, brc_diag.LAST_SEED + 1))
        used |= {seed for reading in brc_live.READINGS.values() for seed in reading.seeds} | {71}  # 71: tried beside them
        self.assertFalse(used & set(seeds))

    def test_a_round_s_name_belongs_to_one_plan(self):
        """`--only` and a folder's tries go by it."""
        names = [p.name for plan in brc_rounds.PLANS.values() for p in plan]
        self.assertEqual((len(names), len(set(names))), (12, 12))
        self.assertEqual(set(brc_rounds.NAMES), set(names))


class RowsRulesTest(unittest.TestCase):
    """The table for new rows on the same build (PM, 2026-12-31 07:31)."""

    def test_the_table_is_the_order_s(self):
        self.assertEqual(tuple(p.name for p in brc_rounds.PLANS.get("r5-rows", ())), NAMES_ROWS)
        for line, boss in zip(RULING_ROWS.splitlines(), ("obsidius", "")):
            name, start, seeds, *_ = (cell.strip(" `") for cell in line.strip("| ").split("|"))
            with self.subTest(name=name):
                first, last = (int(n) for n in (re.findall(r"\d+", seeds) * 2)[:2])
                self.assertEqual((part(name).key, part(name).boss, part(name).seeds, part(name).ends),
                                 (start, boss, tuple(range(first, last + 1)), brc_rounds.ALL))

    def test_no_seed_of_it_is_used_by_anything_else(self):
        seeds = [seed for p in brc_rounds.PLANS.get("r5-rows", ()) for seed in p.seeds]
        self.assertEqual(seeds, [*HIS, 59])
        used = {seed for plan in ("r4", "r5") for p in brc_rounds.PLANS[plan] for seed in p.seeds}
        used |= {seed for spec in sets.BRC.specs for seed in spec.seeds()} | set(range(1, brc_diag.LAST_SEED + 1))
        used |= {seed for reading in brc_live.READINGS.values() for seed in reading.seeds} | {71, *range(91, 100)}
        self.assertFalse(used & set(seeds))  # 71: tried beside them; 91-99: the control runs'

    def test_four_or_five_wins_go_on(self):
        for text, said in (("wwwww", "go"), ("wwlww", "go"), ("wwwwo", "go"), ("wwwow", "go"), ("wwwoo", None),
                           ("wwwlo", None), ("wwwll", "stop"), ("lloww", "stop"), ("lllll", "stop"), ("wwwld", None)):
            with self.subTest(text):
                found = brc_rounds.answer(part("obsidius-rows"), played(text, HIS))
                self.assertEqual(found, dict(go=brc_rounds.PLAY_ON, stop=brc_rounds.STOP).get(said))


class Lettered(Played):
    """Rounds played by letters."""
    plan = "r5"
    LETTERS = dict(w="kill", n="kill", l="wipe", o="reset", d="trash")
    NOT_DUE = "Rom'ogg, five more: played, and as the folder reads now it was not needed, to the PM"

    def play(self, **kw):
        try:
            return super().play(**kw)
        except LayoutError as error:
            self.fail(str(error))

    def again(self, first, second="wwwww", **kw):
        """Both fives by letter: w a win, l a loss, o an open one that is no win, d the party dead on its way, n a win
        that waits for a person."""
        for seed, letter in zip((*FIVE, *MORE), first + second):
            self.realm.plays["brc", seed] = self.LETTERS[letter]
            self.realm.noted |= {seed} if letter == "n" else set()
        return self.play(**kw)

    def says(self, report, because, left=(), ran=None):
        self.assertEqual((report["because"], report["may_start"], report["left"]),
                         (because, "no" if because else "yes", list(left)))
        if ran is not None:
            self.assertEqual(self.ran(), [("brc-corla" if seed > 76 else "brc-beauty" if seed > 70 else "brc", seed)
                                          for seed in ran])

    @contextlib.contextmanager
    def case(self, *case):
        """A realm of its own for each case."""
        with self.subTest(case=case):
            self.setUp()
            try:
                yield
            finally:
                self.doCleanups()


class AgainTest(Lettered):
    """The second plan: five fresh tries at Rom'ogg, five more only after exactly three wins, Corla and Beauty once
    more, one full run."""

    # Every way the two fives can end

    def test_the_first_five_decide_whether_the_second_runs(self):
        for wins in range(6):
            with self.case(wins):
                report = self.again("w" * wins + "l" * (5 - wins))
                stop = [f"Rom'ogg, again: {wins} wins, {5 - wins} losses, stop, to the PM"]
                self.says(report, stop if wins < 3 else [], ran=[*FIVE, *(MORE if wins == 3 else ()), *THREES, 58])
                self.assertEqual((self.starts, report["finished"]), (1, True))
                said = brc_rounds.text(report)
                self.assertNotIn("not played to the end", said)
                waits = ("\nRom'ogg, five more (brc, seeds 53, 54, 55, 56, 57; ends after all its seeds): not needed\n"
                         f"  it plays only where Rom'ogg, again is settled at exactly 3 wins, and that has {wins} "
                         f"wins, {5 - wins} losses\n")
                (self.assertNotIn if wins == 3 else self.assertIn)(waits, said)

    def test_after_three_wins_all_five_more_have_to_be_won(self):
        for wins in range(6):
            with self.case(wins):
                report = self.again("lwwlw", "l" * (5 - wins) + "w" * wins)
                self.says(report, [f"Rom'ogg, five more: {3 + wins} wins, {7 - wins} losses of both fives, to the PM"]
                          if wins < 5 else [], ran=[*FIVE, *MORE, *THREES, 58])
                self.assertEqual(self.round(report, "romogg-more")["answer"],
                                 "to the PM" if wins < 5 else "the sets may start")
                self.assertIn(f"  with Rom'ogg, again: {3 + wins} wins, {7 - wins} losses of 10\n",
                              brc_rounds.text(report))

    def test_one_open_or_disturbed_try_of_the_first_five_keeps_the_second_from_running(self):
        for letter, wins in [(letter, wins) for letter in "od" for wins in range(5)]:
            with self.case(letter, wins):
                seed = 48 + wins
                report = self.again("w" * wins + letter + "l" * (4 - wins))
                count = f"{wins} wins, {4 - wins} losses"
                holds = (f"Rom'ogg, again: {count}, stop, to the PM" if wins < 2 else
                         f"Rom'ogg, again is undecided: {count}" if wins < 4 else "Rom'ogg, again: the sets may start")
                self.says(report, [f"{holds}, to rule on: seed {seed}"], ran=[*FIVE, *THREES, 58])
                self.assertIn(f"and that has {count}, to rule on: seed {seed}\n", brc_rounds.text(report))
                if letter == "d":
                    ruled = self.rules(report, "romogg-again", (seed,), "disturbed")
                    self.says(ruled, [holds] if wins < 4 else [])
                    self.assertIn(f"and that has {count}, counted as neither: seed {seed}\n", brc_rounds.text(ruled))

    def test_one_open_or_disturbed_try_of_the_second_five(self):
        for letter, wins in [(letter, wins) for letter in "od" for wins in range(5)]:
            with self.case(letter, wins):
                seed = 53 + wins
                report = self.again("wwwll", "w" * wins + letter + "l" * (4 - wins))
                count = f"{3 + wins} wins, {6 - wins} losses of both fives"
                holds = (f"Rom'ogg, five more: {count}, to the PM" if wins < 4 else
                         f"Rom'ogg, five more is undecided: {count}")
                self.says(report, [f"{holds}, to rule on: seed {seed}"], ran=[*FIVE, *MORE, *THREES, 58])
                if letter == "d":
                    self.says(self.rules(report, "romogg-more", (seed,), "disturbed"), [holds])

    def test_two_disturbed_tries_stop_him(self):
        for first, second in (("dd", ""), ("wdd", ""), ("dwwd", ""), ("wwwdd", ""), ("ldlld", ""),
                              ("wwwll", "dd"), ("lwlww", "wdwd"), ("wwwll", "wwwdd")):
            with self.case(first, second):
                report = self.again(first.ljust(5, "w"), second.ljust(5, "w"))
                tries = [*zip(FIVE, first), *zip(MORE, second)]
                self.assertEqual(self.seeds("brc"), [*(seed for seed, _ in tries), 58])
                self.assertEqual((report["may_start"], report["left"], len(report["because"])), ("no", [], 1))
                spent = ", ".join(str(seed) for seed, letter in tries if letter == "d")
                self.assertRegex(report["because"][0],
                                 rf"^Rom'ogg stopped: two disturbed tries \(seeds {spent}: .*to the PM$")

    # Due or not by the rulings as they are

    def test_a_ruling_that_makes_it_three_wins_makes_the_second_five_due(self):
        report = self.again("wwnll")
        self.says(report, ["Rom'ogg, again is undecided: 2 wins, 2 losses, to rule on: seed 50"], ran=[*FIVE, *THREES, 58])
        ruled = self.rules(report, "romogg-again", (50,), "kill")
        self.says(ruled, ["Rom'ogg, five more: not played to the end"], left=["romogg-more"])
        self.assertFalse(ruled["finished"])
        self.says(self.play(resume=report["out"], reason="seed 50 was a kill"), [], ran=[*FIVE, *THREES, 58, *MORE])

    def test_a_ruling_that_takes_the_fourth_win_back_makes_it_due_again(self):
        report = self.again("wwnwl")
        self.says(report, ["Rom'ogg, again is undecided: 3 wins, 1 losses, to rule on: seed 50"], ran=[*FIVE, *THREES, 58])
        self.says(self.rules(report, "romogg-again", (50,), "kill"), [])
        self.says(self.rules(report, "romogg-again", (50,), "lost"), ["Rom'ogg, five more: not played to the end"],
                  left=["romogg-more"])
        self.says(self.play(resume=report["out"], reason="seed 50 was lost"), [], ran=[*FIVE, *THREES, 58, *MORE])

    def test_five_that_ran_and_are_not_due_any_more_go_to_the_pm(self):
        """Else a changed ruling would turn a lost second five into a yes."""
        for ruling, holds in (("kill", []),
                              ("disturbed", ["Rom'ogg, again is undecided: 3 wins, 1 losses"])):
            with self.case(ruling, holds):
                report = self.again("wwnwl", "lllll")
                self.assertEqual(self.seeds("brc"), [*FIVE, 58])
                self.rules(report, "romogg-again", (50,), "lost")
                report = self.play(resume=report["out"], reason="seed 50 was lost")
                self.says(report, ["Rom'ogg, five more: 3 wins, 7 losses of both fives, to the PM"],
                          ran=[*FIVE, *THREES, 58, *MORE])
                ruled = self.rules(report, "romogg-again", (50,), ruling)
                self.says(ruled, [*holds, self.NOT_DUE])
                self.assertIsNone(self.round(ruled, "romogg-more")["answer"])
                self.assertIn("\n  0 wins, 5 losses, 5 of 5 settled", brc_rounds.text(ruled))

    def test_a_ruling_can_make_it_two_disturbed_tries_over_both_fives(self):
        report = self.again("wwnwl", "dwwww")
        self.rules(report, "romogg-again", (50,), "lost")
        report = self.play(resume=report["out"], reason="seed 50 was lost")
        self.says(report, ["Rom'ogg, five more is undecided: 7 wins, 2 losses of both fives, to rule on: seed 53"],
                  ran=[*FIVE, *THREES, 58, *MORE])
        ruled = self.rules(report, "romogg-again", (50,), "disturbed")
        self.assertRegex("; ".join(ruled["because"]), r"^Rom'ogg stopped: two disturbed tries \(seeds 50, 53: .*to the PM$")

    def test_a_first_try_that_the_guard_takes_back_runs_again_before_anything_else(self):
        report = self.again("wwwll", "wwwww")
        plan = next(t["plan"] for t in self.round(report, "romogg-again")["tries"] if t["seed"] == 49)
        self.write(report, sets.VOID_FILE, dict(void=[dict(reason="game", tries=[
            dict(plan=plan, set="romogg-again", seed=49, state="done")])]))
        again = brc_rounds.reread(report["out"])
        self.says(again, ["Rom'ogg, again: not played to the end", self.NOT_DUE], left=["romogg-again"])
        self.assertIn("and that has 2 wins, 2 losses, not played: seed 49\n", brc_rounds.text(again))
        self.assertEqual([v.get("read") for v in again["voids"]], ["kill"])
        self.says(self.play(resume=report["out"], reason="the owner played"), [], ran=[*FIVE, *MORE, *THREES, 58, 49])

    # Between the rounds

    def test_a_pause_between_the_fives_changes_nothing(self):
        for first, then in (("wwwll", (*MORE, 58)), ("wwwwl", (58,)), ("wwlll", (58,))):
            with self.case(first, then):
                self.owner = [None] * 5 + ["the owner is online"]
                report = self.again(first)
                self.assertEqual((report["paused"], self.seeds("brc")), ("the owner is online", [*FIVE]))
                self.assertEqual(report["left"], [*(["romogg-more"] if first == "wwwll" else []), "corla-again",
                                                  "beauty-again", "full-again"])
                again = self.play(resume=report["out"], reason="the owner has left")
                self.assertEqual((self.seeds("brc"), again["left"]), ([*FIVE, *then], []))

    def test_a_runner_killed_between_the_fives_can_go_on(self):
        self.owner = [None] * 5 + ["the owner is online"]
        out = Path(self.again("wwwll")["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([run["seed"] for run in state["runs"]], [*FIVE])
        state["inflight"] = dict(state["runs"][-1], set="romogg-more", seed=53, plan="tp-77", run=None)
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.says(self.play(resume=out, reason="its runner was killed"), [], ran=[*FIVE, *MORE, *THREES, 58])

    def test_only_the_full_run(self):
        report = self.play(only=("full-again",))
        self.says(report, [f"{who}, again: not played to the end" for who in ("Rom'ogg", "Corla", "Beauty")],
                  left=["romogg-again", "corla-again", "beauty-again"], ran=[58])
        self.assertIn("and that has 0 wins, 0 losses, not played: seeds 48, 49, 50, 51, 52\n", brc_rounds.text(report))
        self.says(self.again("wwwll", resume=report["out"], reason="the rest"), [], ran=[58, *FIVE, *MORE, *THREES])

    def test_the_second_five_alone_play_nothing_before_the_first(self):
        report = self.play(only=("romogg-more",))
        self.says(report, [*(f"{who}, again: not played to the end" for who in ("Rom'ogg", "Corla", "Beauty")),
                           "the full run: not played"], left=["romogg-again", *NAMES_R5[2:]], ran=[])
        self.assertEqual(self.starts, 0)

    def test_one_full_run_that_does_not_clear_goes_to_the_pm(self):
        for lost_at, extra, because in (
                ("karsh", [], "the full run was lost at Karsh, to the PM before the first judged run"),
                (None, ["brc_encoun"],
                 "the full run has no usable result: a line of its log can't be read, to the PM")):
            with self.case(lost_at, extra, because):
                self.realm.lost_at, self.realm.extra = lost_at, extra
                report = self.again("wwwww")
                self.says(report, [because], ran=[*FIVE, *THREES, 58])
                self.assertEqual((report["full"] or {}).get("seed"), 58)

    def test_corla_s_round_has_all_her_rules(self):
        """Her room has a steep way down as well (PM, 2026-12-31)."""
        for plays, ran, because in (
                ({}, CORLAS, []),
                ({77: "wipe", 79: "wipe"}, range(77, 82), []),
                ({77: "wipe", 78: "wipe", 79: "wipe"}, CORLAS, ["Corla, again: 0 wins, 3 losses, three losses"]),
                ({78: "reset"}, (77, 78, 79, 80), ["Corla, again: three wins, to rule on: seed 78"]),
                ({78: "trash", 79: "trash"}, CORLAS, ["Corla stopped: two disturbed tries"])):
            with self.case(plays, ran, because):
                self.realm.plays.update({("brc-corla", seed): play for seed, play in plays.items()})
                report = self.again("wwwww")
                self.assertEqual([why[:len(told)] for why, told in zip(report["because"], because)], because)
                self.says(report, report["because"][:len(because)], ran=[*FIVE, *ran, *BEAUTYS, 58])
                self.assertIn("beams", self.round(report, "corla-again"))

    def test_beauty_s_round_has_all_her_rules(self):
        """Her result on r4 doesn't carry over: two members sank through the floor there (PM, 2026-12-31)."""
        left = "1 of her puppies was alive as she was engaged"
        for lost, rooms, ran, because in (
                ((), {}, BEAUTYS, []),
                ((72, 74), {}, (72, 73, 74, 75, 76), []),
                ((72, 73, 74), {}, BEAUTYS, ["Beauty, again: 0 wins, 3 losses, three losses"]),
                ((), {73: ONE_LEFT}, (72, 73, 74, 75), []),  # that win says nothing
                ((73,), {72: ONE_LEFT, 73: ONE_LEFT}, (72, 73),
                 [f"Beauty stopped: two disturbed tries (seeds 72, 73: {'; '.join([left] * 2)}), to the PM"]),
                ((74,), {75: {}}, (72, 73, 74, 75, 76), ["Beauty, again: three wins, to rule on: seed 75"])):
            with self.case(lost, rooms, ran, because):
                self.lose("brc-beauty", *lost)
                self.realm.rooms.update(rooms)
                self.says(self.again("wwwww"), because, ran=[*FIVE, *CORLAS, *ran, 58])

    def test_a_held_full_run_is_listed_with_what_it_read(self):
        self.realm.lost_at = "karsh"
        report = self.play(only=("full-again",))
        self.write(report, sets.VOID_FILE, dict(void=[dict(reason="game", tries=[
            dict(plan="tp-1", set="full-again", seed=58, state="done")])]))
        self.assertEqual([(v["set"], v.get("read")) for v in brc_rounds.reread(report["out"])["voids"]],
                         [("full-again", "lost at Karsh")])

    def test_a_crash_and_the_other_faults_are_named_as_before(self):
        self.realm.plays["brc", 50] = "stall"
        self.realm.plays["brc", 49] = "crash"
        self.realm.said = {51: (GivenUpTest.UP, GivenUpTest.kept(9), GivenUpTest.he())}
        report = self.play(resume=self.play()["out"], reason="a loose cable")
        self.says(report, ["Rom'ogg, again is undecided: 3 wins, 0 losses, to rule on: seeds 49, 50",
                           "Rom'ogg, again seed 49: the server went down, to the PM"], ran=[*FIVE, *THREES, 58])
        first = brc_rounds.text(report).splitlines()[0]
        self.assertIn("fault 1: Rom'ogg, again, seed 50", first)
        self.assertIn("Rom'ogg was named after a given-up pull in seed 51, for the PM", first)

    # The plan

    def test_the_first_line_says_the_same_for_both_plans(self):
        """No answer of r5 comes from r4 (PM, 2026-12-31 04:38)."""
        for plan in ("r4", "r5"):
            with self.case(plan):
                first = brc_rounds.text(self.play(plan=plan)).splitlines()[0]
                self.assertRegex(first, r"^May the sets start\? yes\b.*\. This covers the rounds only: Karsh and Obsidius "
                                        r"have none of their own in this plan\.$")

    def test_a_new_start_needs_its_plan(self):
        for plan in (None, "r6"):
            with self.subTest(plan=plan):
                self.refused(r"--plan r4 \(romogg-readings, romogg, corla, beauty, full\) or --plan r5 \(romogg-again, "
                             r"romogg-more, corla-again, beauty-again, full-again\)", plan=plan)
        self.assertEqual(list((self.root / "data/runs").iterdir()), [])

    def test_only_picks_inside_the_plan(self):
        self.refused("plan r5 has no round corla, full", only=("corla", "romogg-again", "full"))
        self.refused("plan r4 has no round romogg-again", plan="r4", only=("romogg-again",))

    def test_the_state_and_the_report_name_the_plan_and_a_resume_takes_it_from_there(self):
        for plan, other, only, rest in (("r5", "r4", "full-again", "romogg-again"), ("r4", "r5", "full", "corla")):
            with self.case(plan, other, only, rest):
                out = Path(self.play(plan=plan, only=(only,))["out"])
                state = json.loads((out / "state.json").read_text(encoding="utf-8"))
                self.assertEqual(state.get("plan"), plan)
                self.refused(f"{out.name} plays plan {plan}, not {other}", resume=out, reason="x", plan=other)
                for typed in ({}, dict(plan=plan)):
                    report = self.play(resume=out, reason="the rest", only=(rest,), **typed)
                    self.assertEqual((report.get("plan"), len(self.round(report, rest)["tries"])),
                                     (plan, 3 if plan == "r4" else 5))
                self.assertIn(f"\nBRC rounds, plan {plan}: not finished (", brc_rounds.text(report))
                self.assertEqual(json.loads((out / "rounds-report.json").read_text(encoding="utf-8")).get("plan"), plan)

    def test_a_folder_without_a_plan_is_the_first_one_s(self):
        """Tonight's, begun before there was a second."""
        report = self.play(plan="r4")
        out = Path(report["out"])
        before = (out / "rounds-report.txt").read_text(encoding="utf-8")
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state.pop("plan", None), "r4")
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        again = brc_rounds.reread(out)
        self.assertEqual((again.get("plan"), again["may_start"]), ("r4", "yes"))
        self.assertEqual(before, (out / "rounds-report.txt").read_text(encoding="utf-8"))
        self.refused("plays plan r4, not r5", resume=out, reason="x", plan="r5")

    def test_a_plan_nobody_knows_stops_every_reader(self):
        out = Path(self.play(only=("full-again",))["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        for plan in ("r6", None, ["r5"], ""):
            with self.subTest(plan=plan):
                (out / "state.json").write_text(json.dumps(dict(state, plan=plan)), encoding="utf-8")
                self.refused(f"{out.name}.*state.json names no plan", resume=out, reason="x")
                with self.assertRaisesRegex(LayoutError, "state.json names no plan"):
                    brc_rounds.reread(out)
                self.refused(f"{out.name} can't be read", only=("romogg-again",))  # which seeds has it played?

    # A seed is played once on a build, whatever the plan

    def test_seeds_another_folder_of_the_build_has_played_do_not_run_again(self):
        self.play(plan="r4", only=("romogg-readings", "full"))  # none of its seeds is one of this plan's
        name = Path(self.again("wwwll", only=("romogg-again", "romogg-more"))["out"]).name
        self.refused(f"Rom'ogg, again, seeds 48, 49, 50, 51, 52 in {name}; Rom'ogg, five more, seeds 53, 54, 55, 56, "
                     f"57 in {name}")
        self.says(self.play(only=NAMES_R5[2:]), ["Rom'ogg, again: not played to the end"], left=["romogg-again"])

    def test_the_seeds_of_a_folder_from_before_there_were_two_plans_are_known(self):
        """It names no plan, and its seeds are the first one's; of one with a plan nobody knows nothing is known."""
        out = Path(self.play(plan="r4", only=("full",))["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state.pop("plan"), "r4")
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.refused(f"The full run, seed 47 in {out.name}", plan="r4", only=("full",))
        self.assertEqual(self.round(self.play(only=("corla-again",)), "corla-again")["wins"], 3)
        (out / "state.json").write_text(json.dumps(dict(state, plan="r6")), encoding="utf-8")
        self.refused(f"{out.name} can't be read", only=("beauty-again",))

    def test_the_older_tries_of_this_plan_are_kept_with_their_results(self):
        self.source = dict(revisions="a", configs={"a.conf": "old"})
        self.realm.lost_at = "beauty"
        self.again("wwlll", only=("romogg-again", "full-again"))
        self.source, self.realm.lost_at = dict(revisions="a", configs={"a.conf": "new"}), None
        report = self.again("wwwww", reason="the mana value in a.conf was wrong")
        self.assertEqual([[t["verdict"] for t in before["tries"]] for before in report["played_before"]],
                         [["kill", "kill", *["lost pull"] * 3], ["lost at Beauty"]])
        self.assertEqual(report["may_start"], "to the PM")


class RowsTest(Lettered):
    """The third plan, for new rows on r5's build: Obsidius alone, then one full run, once everything due in r5 is over."""
    plan = "r5-rows"

    def setUp(self):
        super().setUp()
        self.source = dict(revisions="a", configs={})
        self.before = 0  # how many runs there were

    def new_rows(self):
        self.rows, self.before = dict(self.rows, spell_custom_attr="3"), len(self.ran())

    def r5(self, *letters, **kw):
        """Plan r5 as a whole, or as the arguments say, and then other rows in the world."""
        report = self.again(*letters or ("wwwww",), plan="r5", **kw)
        self.new_rows()
        return report

    def rows_plan(self, letters="wwwww", **kw):
        for seed, letter in zip(HIS, letters):
            self.realm.plays["brc-obsidius", seed] = self.LETTERS[letter]
            self.realm.noted |= {seed} if letter == "n" else set()
        return self.play(**kw)

    def has(self, report, because, ran, left=()):
        """The new plan's runs since the rows changed, and its answer."""
        self.assertEqual((report["because"], report["may_start"], report["left"]),
                         (because, "no" if because else "yes", list(left)))
        self.assertEqual(self.ran()[self.before:], [("brc" if seed == 59 else "brc-obsidius", seed) for seed in ran])

    def waits(self, words, **kw):
        """The new plan is refused, no world starts, and it leaves no folder."""
        folders = sorted((self.root / "data/runs").iterdir())
        self.refused(rf"plan r5-rows starts only once plan r5 is over on this build.*{words}", **kw)
        self.assertEqual(sorted((self.root / "data/runs").iterdir()), folders)

    # The five and the full run

    def test_four_or_five_wins_go_on_to_the_full_run_and_anything_else_stops(self):
        for wins in range(6):
            with self.case(wins):
                self.r5()
                report = self.rows_plan("w" * wins + "l" * (5 - wins))
                count = f"{wins} wins, {5 - wins} losses"
                stop = [f"Obsidius, new rows: {count}, stop, to the PM",
                        "the full run: not played, since it plays only where Obsidius, new rows is settled at exactly 4 or "
                        f"5 wins, and that has {count}"]
                self.has(report, *(([], (*HIS, 59)) if wins > 3 else (stop, HIS)))
                self.assertEqual((self.starts, report["finished"]), (2, True))  # r5's world and this one

    def test_the_report_says_what_this_plan_covers(self):
        self.r5()
        said = brc_rounds.text(self.rows_plan())
        self.assertRegex(said.splitlines()[0], r"^May the sets start\? yes\b.*\. This covers Obsidius and one full run on "
                         r"new rows: Rom'ogg, Corla and Beauty had their rounds in plan r5, and Karsh has none\.$")
        self.assertIn("\nObsidius, new rows (brc-obsidius, seeds 82, 83, 84, 85, 86; ends after all its seeds): play the "
                      "next round\n", said)
        self.assertIn("\nThe full run (seed 59, ", said)

    def test_four_wins_and_an_open_try_go_on_and_still_wait_for_the_ruling(self):
        self.r5()
        report = self.rows_plan("wwoww")
        self.has(report, ["Obsidius, new rows: play the next round, to rule on: seed 84"], (*HIS, 59))
        self.assertEqual(self.rules(report, "obsidius-rows", (84,), "lost")["because"], [])

    def test_an_open_try_that_could_be_the_fourth_win_keeps_the_full_run_waiting(self):
        self.r5()
        report = self.rows_plan("wwnwl")
        self.has(report, ["Obsidius, new rows is undecided: 3 wins, 1 losses, to rule on: seed 84",
                          "the full run: not played, since it plays only where Obsidius, new rows is settled at exactly 4 or "
                          "5 wins, and that has 3 wins, 1 losses, to rule on: seed 84"], HIS)
        ruled = self.rules(report, "obsidius-rows", (84,), "kill")
        self.assertEqual((ruled["because"], ruled["left"]), (["the full run: not played"], ["full-rows"]))
        self.has(self.play(resume=report["out"], reason="seed 84 is ruled a win"), [], (*HIS, 59))

    def test_two_disturbed_tries_stop_him_and_the_full_run_is_not_spent(self):
        self.r5()
        report = self.rows_plan("wdwdw")
        self.assertRegex(report["because"][0], r"^Obsidius stopped: two disturbed tries \(seeds 83, 85: .*, to the PM$")
        self.assertRegex(report["because"][1], "^the full run: not played, since ")
        self.assertEqual((self.ran()[self.before:], report["may_start"], report["left"]),
                         ([("brc-obsidius", seed) for seed in HIS[:4]], "no", []))

    def test_a_try_without_raz_waits_for_a_person(self):
        self.r5()
        self.realm.plays["brc-obsidius", 83] = "noraz"
        report = self.play()
        self.assertIn("without Raz", str(self.round(report, "obsidius-rows")["tries"][1]["harness"]))
        self.assertEqual((report["may_start"], report["because"]),
                         ("no", ["Obsidius, new rows: play the next round, to rule on: seed 83"]))

    def test_a_cut_line_of_his_counts_leaves_the_try_open(self):
        whole = diag.pull_lines("obsidius", 7, "kill")
        his = next(i for i, line in enumerate(whole) if "dojo_brc_obsidius " in line)
        cut = [*whole[:his], whole[his].split(" veil_max_d=")[0], *whole[his + 1:]]
        for lines, torn in ((whole, []), (cut, [gates.TORN])):
            with self.subTest(torn=torn):
                entry = dict(plan="tp-7", run="tr-tp-7", set="obsidius-rows", seed=82, session="s1", manual=False,
                             gear=dict(average=238.0, lowest=236.0),
                             record=diag.record("tp-7", instance=7, seed=82, bossesKilled=1, result="success"))
                dc = ["TESTRUN tr-tp-7 running: instance 7 with 1 bosses/objectives"]
                stage = diag.made(diag.STAGE, instance=7, **{"from": "brc-obsidius"})
                found = brc_rounds.read_try(part("obsidius-rows"), entry, [stage, *lines], dc, [])
                self.assertEqual([why for why in found.look if why == gates.TORN], torn)

    # Once everything due in r5 is over, on other rows

    def test_without_r5_on_this_build_it_does_not_start(self):
        self.new_rows()
        self.waits("no folder of that plan is there")
        self.source = dict(revisions="b", configs={})
        self.r5()
        self.source = dict(revisions="a", configs={})
        self.waits("no folder of that plan is there")

    def test_a_round_of_r5_that_is_left_keeps_it_from_starting(self):
        out = Path(self.r5("wwwww", only=("romogg-again", "corla-again", "full-again"))["out"])
        self.waits(f"{out.name} isn't finished: Beauty, again: not played to the end")

    def test_five_more_at_rom_ogg_that_are_due_keep_it_from_starting(self):
        out = Path(self.r5("wwwll", only=("romogg-again", *NAMES_R5[2:]))["out"])
        self.waits(f"{out.name} isn't finished: Rom'ogg, five more: not played to the end")

    def test_a_ruling_that_could_make_them_due_has_to_come_first(self):
        report = self.r5("wwnll")
        name = Path(report["out"]).name
        self.waits(f"in {name} a ruling on Rom'ogg, again, seed 50 decides whether Rom'ogg, five more is due")
        self.rules(report, "romogg-again", (50,), "kill")
        self.waits(f"{name} isn't finished: Rom'ogg, five more: not played to the end")
        self.rules(report, "romogg-again", (50,), "lost")
        self.has(self.rows_plan(), [], (*HIS, 59))

    def test_an_open_try_that_can_t_make_them_due_does_not_hold_it(self):
        self.r5("wwnww")
        self.has(self.rows_plan(), [], (*HIS, 59))

    def test_r5_is_over_whatever_it_said(self):
        """What its answer means is the PM's, and the order to change the rows as well."""
        self.assertEqual(self.r5("lllll")["may_start"], "no")
        self.has(self.rows_plan(), [], (*HIS, 59))

    def test_an_end_of_r5_s_world_that_nobody_has_explained_keeps_it_from_starting(self):
        self.realm.plays["brc-beauty", 74] = "fall"
        report = self.r5("wwwww", only=("romogg-again", "corla-again", "beauty-again"))
        self.waits(f"{Path(report['out']).name} isn't finished: .*the world ended by itself")

    def test_a_folder_whose_runner_was_killed_keeps_it_from_starting(self):
        out = Path(self.r5()["out"])
        whole = json.loads((out / "state.json").read_text(encoding="utf-8"))
        last = whole["runs"][-1]
        killed = (dict(runs=whole["runs"][:-1], inflight=last), dict(runs=[*whole["runs"][:-1], dict(last, pending=True)]),
                  dict(sessions=[{k: v for k, v in s.items() if k != "native_logs"} for s in whole["sessions"]]))
        for changed in killed:
            with self.subTest([*changed]):
                (out / "state.json").write_text(json.dumps(whole | changed), encoding="utf-8")
                self.waits(f"{out.name} is not settled")

    def test_the_same_rows_are_refused(self):
        old = dict(self.rows)
        out = Path(self.r5()["out"])
        self.rows = old
        self.waits(f"the world's rows are still those of {out.name}")

    def test_the_newest_folder_of_r5_decides(self):
        self.r5()
        self.source = dict(self.source, configs={"a.conf": "new"})
        newest = Path(self.again("wwwww", plan="r5", only=("full-again",), reason="a.conf was wrong")["out"])
        self.new_rows()
        self.waits(f"{newest.name} isn't finished")

    def test_it_writes_nothing_into_r5_s_folder(self):
        out = Path(self.r5()["out"])
        before = {path: path.read_bytes() for path in out.rglob("*") if path.is_file()}
        self.rows_plan()
        self.assertEqual({path: path.read_bytes() for path in out.rglob("*") if path.is_file()}, before)

    def test_a_resume_does_not_ask_for_r5_again(self):
        r5 = Path(self.r5()["out"])
        out = self.rows_plan(only=("obsidius-rows",))["out"]
        shutil.rmtree(r5)
        self.waits("no folder of that plan is there")
        self.has(self.play(resume=out, reason="the full run is left"), [], (*HIS, 59))

    def test_the_other_plans_ask_for_nothing_before_them(self):
        for plan in ("r4", "r5"):
            with self.case(plan):
                self.assertEqual(self.play(plan=plan)["may_start"], "yes")

    def test_a_folder_of_it_is_another_plan_s_and_its_seeds_are_known(self):
        self.r5()
        out = Path(self.rows_plan()["out"])
        self.refused("plays plan r5-rows, not r5", resume=out, reason="x", plan="r5")
        self.refused(f"Obsidius, new rows, seeds 82, 83, 84, 85, 86 in {out.name}; The full run, seed 59 in {out.name}")


class CliTest(unittest.TestCase):
    def call(self, *argv, **report):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        report = dict(left=[], may_start="no") | report
        with patch.object(cli, "load", return_value="layout"), contextlib.redirect_stdout(io.StringIO()) as printed, \
                patch.object(brc_rounds, "run", return_value=report) as run, \
                patch.object(brc_rounds, "reread", return_value=report) as reread, \
                patch.object(brc_rounds, "text", return_value="told\n"):
            code = cli.run(parser.parse_args(["realm", "--layout", "L", "brc-rounds", *argv]))
        return run, reread, code, printed.getvalue()

    def test_it_plays_and_reads_again(self):
        run, reread, code, printed = self.call("--only", "corla", "--resume", "D", "--reason", "why")
        run.assert_called_once_with("layout", plan=None, only=("corla",), resume=Path("D"), reason="why")
        self.assertEqual((reread.called, code, printed), (False, 0, "told\n"))
        run, reread, _, _ = self.call("--report", "D")
        reread.assert_called_once_with(Path("D"))
        self.assertFalse(run.called)

    def test_a_round_left_or_an_error_is_exit_code_1(self):
        self.assertEqual(self.call(left=["full"])[2], 1)
        self.assertEqual(self.call("--only", "corla", left=["full"])[2], 0)
        self.assertEqual(self.call(error="x")[2], 1)

    def test_the_plan_is_typed_and_a_round_of_it_that_is_left_is_exit_code_1(self):
        run, _, code, _ = self.call("--plan", "r5", "--only", "full-again", left=["romogg-again"])
        run.assert_called_once_with("layout", plan="r5", only=("full-again",), resume=None, reason=None)
        self.assertEqual(code, 0)
        self.assertEqual(self.call("--plan", "r5", left=["romogg-more"])[2], 1)

    def test_a_report_takes_neither_rounds_nor_a_reason_nor_a_plan(self):
        for extra in (("--only", "corla"), ("--reason", "x"), ("--plan", "r4")):
            with self.subTest(extra=extra), contextlib.redirect_stderr(io.StringIO()) as told:
                _, reread, code, _ = self.call("--report", "D", *extra)
                self.assertEqual((reread.called, code), (False, 1))
                self.assertIn("--report reads the whole folder again", told.getvalue())

    def test_no_seed_and_no_end_can_be_typed(self):
        for extra in (("--seeds", "32=1"), ("--at-once", "2"), ("--only", "karsh"), ("--plan", "r6")):
            with self.subTest(extra=extra), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.call(*extra)


if __name__ == "__main__":
    unittest.main()
