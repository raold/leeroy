"""What a gate's group really wears, read from the dojo's own database after each run. No server or database runs."""

import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import gear, mysql

ENDED = 1_766_000_000  # the run's end, in seconds
GUIDS = (103, 98, 161, 150, 77)
WORN_SLOTS = [slot for slot in range(18) if slot != 3]  # no shirt, and 18 is the tabard
ONE_HAND, TWO_HAND, HEAD = 21, 17, 1
BATON, RING = 55267, 55776  # two of its bosses' items


def record(guids=GUIDS, **fields):
    comp = [dict(name=f"Bot{g}", guid=g) for g in guids]
    return {**dict(endedAtMs=ENDED * 1000 + 250, comp=comp, loot=[], result="success"), **fields}


def loot(*got):
    """The record's list of what its members received: (guid, item) each, once or `count` times."""
    return [dict(t=820, name=f"Bot{guid}", itemId=item, item="x", quality=3, count=count[0] if count else 1,
                 roll="greed", source="x", sourceEntry=39679) for guid, item, *count in got]


def member(guid, level=238, *, online=0, saved=ENDED, without=(), weapon=ONE_HAND, **slots):
    """The query's rows for one character: every slot at one item level, but for `without` and s<slot>=<level> or
    (level, item)."""
    worn = {slot: slots.get(f"s{slot}", level) for slot in WORN_SLOTS if slot not in without}
    worn = {slot: value if isinstance(value, tuple) else (value, 40000 + slot) for slot, value in worn.items()}
    rows = [(guid, online, saved, slot, value, weapon if slot == 15 else HEAD, item)
            for slot, (value, item) in worn.items()]
    return [[str(v) for v in row] for row in rows or [(guid, online, saved, "NULL", "NULL", "NULL", "NULL")]]


def party(**one):
    """Five characters dressed alike, the first of them with `one`'s differences."""
    return [row for n, guid in enumerate(GUIDS) for row in member(guid, **(one if n == 0 else {}))]


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class WornTest(unittest.TestCase):
    def setUp(self):
        self.layout = SimpleNamespace(server=SimpleNamespace(root_cnf="root.cnf"),
                                      schemas=dict(characters="dojo_characters", world="dojo_world"))
        self.asked, self.clock = [], Clock()
        self.answers = [party()]  # one per query, the last again and again
        patch.object(gear, "time", self.clock, create=True).start()
        patch.object(mysql.Client, "query", side_effect=self.query).start()
        self.addCleanup(patch.stopall)

    def query(self, sql, database=None, **_):
        self.asked.append((sql, database))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def read(self, *answers, cap=245, **fields):
        self.answers = list(answers) or [party()]
        return gear.worn(self.layout, record(**fields), cap)

    def unread(self, *answers, **fields):
        """Why nothing could be read, or what was read all the same."""
        try:
            return f"read {self.read(*answers, **fields)}"
        except gear.Unread as why:
            return str(why)

    def test_the_average_the_lowest_member_and_each_member_are_read(self):
        found = self.read(party(level=200))
        self.assertEqual((found["average"], found["lowest"]), (230.4, 200.0))
        self.assertEqual(found["members"], [dict(guid=103, average=200.0, empty=0)]
                         + [dict(guid=g, average=238.0, empty=0) for g in GUIDS[1:]])
        json.dumps(found)  # state.json keeps it

    def test_an_empty_slot_counts_as_nothing_worn(self):
        found = self.read(party(without=(10,)))
        self.assertEqual((found["lowest"], (found["members"] or [{}])[0].get("empty")), (224.0, 1))
        self.assertEqual(self.read(party(without=WORN_SLOTS))["lowest"], 0.0)

    def test_only_a_two_hander_leaves_the_off_hand_free(self):
        for weapon, lowest, empty in ((TWO_HAND, 238.0, 0), (ONE_HAND, 224.0, 1)):
            with self.subTest(weapon=weapon):
                found = self.read(party(without=(16,), weapon=weapon))
                self.assertEqual((found["lowest"], (found["members"] or [{}])[0].get("empty")), (lowest, empty))
        both = self.read(party(weapon=TWO_HAND, s16=136))  # two two-handers: the off-hand is worn, so it counts
        self.assertEqual(both["lowest"], 232.0)

    def test_the_query_only_reads_the_five_in_the_layout_s_own_schemas(self):
        self.read()
        self.assertEqual(len(self.asked), 1)
        sql, database = self.asked[0]
        self.assertRegex(sql, r"^SELECT ")
        self.assertNotIn(";", sql)
        self.assertEqual(database, "dojo_characters")
        self.assertIn("`dojo_world`.item_template", sql)
        self.assertIn("(103,98,161,150,77)", sql.replace(" ", ""))
        self.assertRegex(sql, r"i\.bag = 0 AND i\.slot < 18 AND i\.slot <> 3")
        self.assertIn("n.itemEntry", sql.split(" FROM ")[0])

    # The bots put on what they win: a cleared run is no harness fault for its loot (PM 2026-12-25)

    def six(self, level=308, base=243):
        """A group with six pieces of its bosses' loot on, two of them on its first member."""
        got = [(GUIDS[0], BATON), (GUIDS[0], RING), *((g, RING) for g in GUIDS[1:])]
        rows = member(GUIDS[0], base, s15=(level, BATON), s10=(level, RING))
        return [*rows, *(row for g in GUIDS[1:] for row in member(g, base, s10=(level, RING)))], loot(*got)

    def test_the_run_s_own_loot_counts_as_at_most_the_cap(self):
        rows, got = self.six()
        found = self.read(rows, loot=got)
        self.assertEqual((found["average"], found.get("looted"), found.get("above")), (243.1, 6, 0))
        self.assertIsNone(gear.fault(found, 245, 245))
        for none in ([], None, "x", [None], [dict(name="Bot103")]):
            with self.subTest(loot=none):
                found = self.read(rows, loot=none)
                self.assertEqual((found["average"], found.get("looted"), found.get("above")), (247.6, 0, 6))
                self.assertIn("average 247.6, above the cap of 245", gear.fault(found, 245, 245) or "")

    def test_the_jade_serpent_s_loot_is_above_its_cap_too(self):
        rows, got = self.six(level=463, base=305)
        for kept, average, why in ((got, 305.2, None), ([], 316.2, "average 316.2, above the cap of 308")):
            with self.subTest(loot=len(kept)):
                found = self.read(rows, cap=308, loot=kept)
                self.assertEqual(found["average"], average)
                self.assertEqual(why is None, gear.fault(found, 308, 277) is None)
                self.assertIn(why or "", gear.fault(found, 308, 277) or "")

    def test_only_the_member_who_got_a_piece_wears_it_as_loot_and_only_as_often(self):
        ring = (415, RING)  # 170 above the cap: 10 more for its member's average, 2 for the group's
        for got, rows, looted, above, average in (
                (loot((103, RING)), party(level=245, s10=ring), 1, 0, 239.4),
                (loot((98, RING)), party(level=245, s10=ring), 0, 1, 241.4),
                (loot((103, BATON)), party(level=245, s10=ring), 0, 1, 241.4),
                (loot((103, RING)), party(level=245, s10=ring, s11=ring), 1, 1, 241.4),
                (loot((103, RING), (103, RING)), party(level=245, s10=ring, s11=ring), 2, 0, 239.4),
                (loot((103, RING, 2)), party(level=245, s10=ring, s11=ring), 2, 0, 239.4)):
            with self.subTest(looted=looted, above=above, average=average):
                found = self.read(rows, loot=got)
                self.assertEqual((found.get("looted"), found.get("above"), found["average"]), (looted, above, average))

    def test_loot_up_to_the_cap_counts_as_what_it_is(self):
        found = self.read(party(s10=(204, RING)), loot=loot((103, RING)))
        self.assertEqual((found.get("looted"), found.get("above"), found["lowest"]), (0, 0, 236.0))

    def test_the_run_s_result_does_not_matter(self):
        """Nobody can suspect later that only the bad runs were repeated."""
        for rows, why in ((party(), None), (self.six()[0], "average 247.6, above the cap of 245")):
            found = set()
            for result in ("success", "wipe", "aborted", "disabled", "stalled", None):
                self.answers = [rows]
                reading, said = gear.checked(self.layout, record(result=result), 245, 245)
                found.add((json.dumps(reading), said))
            self.assertEqual(len(found), 1)
            self.assertIn(why or "None", str(found.pop()[1]))

    def test_it_waits_until_all_five_are_saved_and_logged_out(self):
        """The server saves in the background: until then the database still shows the last run's gear."""
        found = self.read(party(level=196, online=1), party(level=196, saved=ENDED - 1800), party())
        self.assertEqual((found["average"], len(self.asked), self.clock.now), (238.0, 3, 2 * gear.POLL_S))

    def test_a_character_that_never_logs_out_is_not_read(self):
        self.assertRegex(self.unread(party(online=1)), "^1 of its 5 characters still online")
        self.assertEqual(self.clock.now, gear.WAIT_S)

    def test_gear_saved_at_another_time_is_not_this_run_s(self):
        for by, kept in ((-120, True), (120, True), (-121, False), (121, False)):
            with self.subTest(by=by):
                said = self.unread(party(saved=ENDED + by))
                self.assertRegex(said, "^read " if kept else "^1 of its 5 characters saved at another time")

    def test_a_character_the_database_does_not_hold_is_not_read(self):
        self.assertRegex(self.unread([row for g in GUIDS[1:] for row in member(g)]), "^1 of its 5 characters missing")

    def test_an_item_the_world_does_not_know_is_not_read(self):
        self.assertRegex(self.unread(party(s4="NULL")), "^an item without an item level")

    def test_a_database_that_does_not_answer_is_asked_again(self):
        for error in (mysql.MysqlError("mysql exited 1"), OSError("no mysql.exe"),
                      subprocess.TimeoutExpired("mysql", 120)):
            with self.subTest(error=type(error).__name__):
                self.setUp()
                self.assertEqual(self.read(error, party())["average"], 238.0)
                self.assertIn(type(error).__name__, self.unread(error))

    def test_a_record_that_does_not_name_five_characters_and_an_end_is_not_read(self):
        for fields in (dict(guids=GUIDS[:4]), dict(guids=(*GUIDS[:4], 98)), dict(guids=(*GUIDS[:4], "77")),
                       dict(guids=(*GUIDS[:4], True)), dict(comp=None), dict(comp=["x"] * 5),
                       dict(comp=[dict(name="x")] * 5), dict(endedAtMs=None), dict(endedAtMs="x")):
            with self.subTest(**fields):
                self.setUp()
                self.assertRegex(self.unread(**fields), "^its record names ")
                self.assertEqual(self.asked, [])


class FaultTest(unittest.TestCase):
    def test_the_bounds(self):
        """At most 15 below what the set expects and never above its cap; nobody more than 30 below (PM 2026-12-25)."""
        for cap, expected, average, lowest, why in (
                (245, 245, 238.0, 231.0, None), (245, 245, 230.0, 215.0, None), (245, 245, 245.0, 245.0, None),
                (245, 245, 229.9, 220.0, "average 229.9, more than 15 below the 245"),
                (245, 245, 245.1, 240.0, "average 245.1, above the cap of 245"),
                (245, 245, 238.0, 214.9, "lowest member 214.9, more than 30 below the 245"),
                (245, 245, 196.0, 193.0, "average 196.0, more than 15 below the 245"),
                (308, 277, 262.0, 247.0, None), (308, 277, 290.0, 280.0, None),
                (308, 277, 261.9, 255.0, "average 261.9, more than 15 below the 277"),
                (308, 277, 308.1, 300.0, "average 308.1, above the cap of 308")):
            with self.subTest(cap=cap, average=average, lowest=lowest):
                said = gear.fault(dict(average=average, lowest=lowest, members=[]), cap, expected)
                if why is None:
                    self.assertIsNone(said)
                else:
                    self.assertIn(why, said or "")


if __name__ == "__main__":
    unittest.main()
