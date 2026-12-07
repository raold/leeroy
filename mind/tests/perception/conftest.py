"""Invented rows for the perception harness: the test cast (101 Arkon, 102 Belra, 103 Coros,
104 Dunna, 105 Ebbo), the owner (guid 1, "Testmage", called "Testy" in a prompt), times from T0.
No persona content; his only lines are invented addon rows."""
import json
from dataclasses import dataclass, field

import pytest

from conftest import seed_test_cast
from leeroy_mind.protocol import Member
from leeroy_mind.storage.store import Store
from dbtemplate import open_migrated

T0 = 1_800_000_000.0
HUMAN = 1
CARD_HEAD = "Raid and guild (facts; keep to them, never invent more):"


def prompt(*, location="Dalaran, Northrend", combat="unknown", recent=(), card=True,
           grounding=(), tail="Reply to Testy's last line.") -> str:
    """A reply prompt shaped like the live one: chat, the awareness card, the grounding card."""
    parts = ["People here: Arkon, Belra.", "Chat:\nTesty: nice one"]
    if card:
        game = f"In game:\n- Location: {location}\n- Combat: {combat}"
        events = ("\n\nRecent events:\n" + "\n".join("- " + r for r in recent)) if recent else ""
        parts.append(f"<awareness_observations>\n{game}{events}\n</awareness_observations>")
    if grounding:
        parts.append(CARD_HEAD + "\n" + "\n".join("- " + g for g in grounding))
    parts.append(tail)
    return "\n\n".join(parts)


class Rows:
    """Writes the invented rows a measurement reads. Times are unix seconds; a payload's ts is
    the server's milliseconds, by default the row's own time."""

    def __init__(self, store: Store):
        self.store = store
        self.conn = store.conn

    def _write(self, sql, args) -> int:
        with self.store.transaction():
            return self.conn.execute(sql, args).lastrowid

    def event(self, ts, kind, payload, *, guid=None, ms=None) -> int:
        body = {"ts": int(ts * 1000) if ms is None else int(ms), **payload}
        return self._write("INSERT INTO game_event(ts, type, guid, payload) VALUES (?,?,?,?)",
                           (ts, kind, guid, json.dumps(body)))

    def chat(self, ts, channel, sender, text, *, origin="mind", to=0, map=0, zone=0, name="") -> int:
        return self._write(
            "INSERT INTO chat_line(ts, channel, from_guid, from_name, to_guid, text, map, zone, "
            "origin) VALUES (?,?,?,?,?,?,?,?,?)",
            (ts, channel, sender, name or f"P{sender}", to, text, map, zone, origin))

    def turn(self, ts, guid, user, *, channel="raid", kind="reply_human",
             system="You are a member of the guild.", retry=False, composing=1.0,
             answers: int | None = None) -> int:
        """A captured prompt whose line was recorded at `ts`, composed `composing` seconds
        before (None: an older row, with no composition time); `answers`, his chat_line it
        answers (the trigger of the speaker's utterance that became the line)."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        shape = {"max_lines": 1, "words": 0, "two_lines": False}
        if composing is not None:
            shape["composed"] = ts - composing
        if retry:
            messages += [{"role": "assistant", "content": "draft"},
                         {"role": "user", "content": "Shorter, please."}]
        line = self.chat(ts, channel, guid, "invented reply")
        if answers is not None:
            self.utterance(ts, guid, channel, "invented reply", answers, kind=kind)
        return self._write(
            "INSERT INTO bakeoff_turn(ts, line_id, refs, guid, channel, kind, calls, attempt, model, "
            "options, messages, reply, shape) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ts, line, json.dumps([f"c:{line}"]), guid, channel, kind, 1, 0, "fake", "{}",
             json.dumps(messages), "invented reply", json.dumps(shape)))

    def utterance(self, ts, guid, channel, text, trigger, *, kind="reply_human") -> int:
        """A member's said line as talk logs it (whole seconds), answering `trigger`."""
        return self._write("INSERT INTO utterance(ts, guid, channel, kind, text, trigger_line) "
                           "VALUES (?,?,?,?,?,?)", (int(ts), guid, channel, kind, text, trigger))

    def raid(self, started, ended, *, raid_id=1) -> None:
        self._write("INSERT INTO guild_raid(raid_id, started, ended, raid_key, size, heroic, offline, "
                    "lead_guid, tank_guid, loot_guid) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (raid_id, started, ended, "ulduar", 25, 0, 0, HUMAN, 101, HUMAN))

    def pull(self, pid, start, end, damage: dict[int, int]) -> None:
        """A training pull of his (tg_pull) and its meter (tg_member)."""
        self._write(
            "INSERT INTO tg_pull(id, context, map, instance_id, boss_id, difficulty, size, outcome, "
            "start_ms, end_ms, members, assisted, boss_entry, upd_mean_ms, kind, complete, scoreable, "
            "received) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, "his", 533, 7, 4, 0, 10, "killed", int(start * 1000), int(end * 1000),
             len(damage), 0, 15936, 500, "his", 1, 1, end))
        for guid, dealt in damage.items():
            self._write(
                "INSERT INTO tg_member(pull, guid, class, spec_tab, role, ilvl, damage, damage_boss, "
                "healing, overheal, taken, deaths, interrupts, active_ms, detail) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, guid, 1, 0, "melee", 245, dealt, dealt, 0, 0, 0, 0, 0, 4000, "{}"))


@dataclass
class Evening:
    """One invented evening; `ids` names each reply turn."""
    conn: object
    rows: Rows
    ids: dict[str, int] = field(default_factory=dict)


def people(store: Store) -> None:
    seed_test_cast(store)
    store.upsert_cast([Member(guid=HUMAN, name="Testmage", race=10, class_=8, gender=0, level=80,
                              rank=0, online=True, map=0, zone=0, spec_tab=-1)], T0)
    store.set_meta("human_guid", str(HUMAN))
    store.set_meta("human_name", "Testmage")


def evening(store: Store) -> Evening:
    r = Rows(store)
    ev = Evening(store.conn, r)
    # Where the zones are: the bridge's own (map, zone) on game lines; the mind's lines carry a
    # stale map and must not outvote them.
    for zone_id, name in ((1637, "Orgrimmar"), (4395, "Dalaran"), (3456, "Naxxramas")):
        r.event(T0 - 900, "zone", {"guid": 104, "zone_id": zone_id, "zone_name": name}, guid=104)
    r.chat(T0 - 800, "say", 104, "for the horde", origin="game", map=1, zone=1637)
    r.chat(T0 - 790, "say", 104, "nice view", origin="game", map=571, zone=4395)
    for i in range(3):
        r.chat(T0 - 700 + i, "guild", 104, "invented line", map=571, zone=1637)
    # Case A: an Arathi Basin win with Arkon 12 s before his reply, which talks Ulduar, the raid
    # that ended 2,100 s before it, as "facts; keep to them".
    r.raid(T0 - 6000, T0 - 1100)
    r.event(T0 + 988, "bg_end", {"bg_type": 3, "winner": "alliance", "members": [HUMAN, 101, 104]})
    ev.ids["bg"] = r.turn(T0 + 1000, 101, prompt(
        location="Arathi Basin, Northrend",
        grounding=("Ulduar 25-player: 4 kills, 1 wipe; you're in it",)), channel="party")
    # Heigan: engaged, then killed 4 s later by the server's clock (the mind got it 6 s later).
    r.event(T0 + 2000, "boss", {"map": 533, "instance_id": 7, "boss_id": 4, "boss_name": "",
                                "state": "engaged", "members": [HUMAN, 101, 102, 103]})
    r.event(T0 + 2006, "boss", {"map": 533, "instance_id": 7, "boss_id": 4, "boss_name": "",
                                "state": "killed", "members": [HUMAN, 101, 102, 103]},
            ms=(T0 + 2004) * 1000)
    r.pull("p1", T0 + 2000, T0 + 2004, {101: 900, 102: 50, HUMAN: 40})  # Arkon tops tg_member
    # His Details! paste a few seconds after: Belra first, Arkon second.
    for i, text in enumerate(("Details!: Damage Done for Heigan the Unclean [0:04 EF]",
                              "1. Belra .......... 5.13M (327.4k, 91.8%)",
                              "2. Arkon .......... 168.0k (10.5k, 3.0%)")):
        r.chat(T0 + 2010 + i, "raid", HUMAN, text, origin="human", name="Testmage", map=533, zone=3456)
    ev.ids["boss"] = r.turn(T0 + 2030, 102, prompt(
        location="Naxxramas, Naxxramas", recent=("Boss kill: a boss just now",)))
    ev.ids["meter"] = r.turn(T0 + 2040, 101, prompt(
        location="Naxxramas, Naxxramas", tail="Testy pasted damage; you were 2nd at 3.0%."))
    # His death: Belra and Dunna are in his group, Coros only in his zone, Ebbo far away.
    r.event(T0 + 2500, "zone", {"guid": HUMAN, "zone_id": 4395, "zone_name": "Dalaran"}, guid=HUMAN)
    r.event(T0 + 2600, "zone", {"guid": 103, "zone_id": 4395, "zone_name": "Dalaran"}, guid=103)
    r.event(T0 + 2600, "zone", {"guid": 105, "zone_id": 1637, "zone_name": "Orgrimmar"}, guid=105)
    r.event(T0 + 2900, "group", {"leader_guid": HUMAN, "raid": False, "members": [HUMAN, 102, 104]})
    r.event(T0 + 3000, "death", {"guid": HUMAN, "map": 571, "killer_entry": 0}, guid=HUMAN)
    ev.ids["stranger"] = r.turn(T0 + 3030, 105, prompt(location="Orgrimmar, Kalimdor"))
    ev.ids["group"] = r.turn(T0 + 3031, 102, prompt(tail="Testmage died just now, say something."))
    ev.ids["zone"] = r.turn(T0 + 3040, 103, prompt())
    # An achievement with a guild gz after it, and one with none.
    r.event(T0 + 4000, "achievement", {"guid": 104, "achievement_id": 1, "name": "Explore Testland"},
            guid=104)
    r.chat(T0 + 4010, "guild", 103, "gz Dunna")
    ev.ids["gz"] = r.turn(T0 + 4020, 101, prompt(tail="Dunna got Explore Testland."), channel="guild")
    r.event(T0 + 5000, "achievement", {"guid": 105, "achievement_id": 2, "name": "Quiet Deed"},
            guid=105)
    ev.ids["no_gz"] = r.turn(T0 + 5030, 101, prompt(), channel="guild")
    # A member's own opener: a game prompt of another kind (card hygiene counts it).
    r.turn(T0 + 6000, 104, prompt(location="Orgrimmar, Northrend"), kind="open", channel="guild")
    return ev


@pytest.fixture
def store(tmp_path, clock):
    s = Store(open_migrated(tmp_path / "mind.db"), clock=clock)
    people(s)
    yield s
    s.close()


@pytest.fixture
def night(store) -> Evening:
    return evening(store)


@pytest.fixture
def db(night):
    return night.conn
