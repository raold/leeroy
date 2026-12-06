"""Episode replay (sandbox/replay.py): a recorded reply turn's group, the game events before it and
his line, replayed in a sandbox on invented rows (the test cast, the owner guid 1, FakeLLM)."""
import asyncio
import dataclasses
import json
import sqlite3
import time
from contextlib import closing

import pytest

from dbtemplate import open_migrated
from perception.conftest import HUMAN, Rows, people, prompt
from leeroy_mind.perception.observed import Observed
from leeroy_mind.sandbox import replay
from leeroy_mind.sandbox.cli import replay_main
from leeroy_mind.storage.db import checkpoint
from leeroy_mind.storage.store import Store
from sandbox.test_sandbox import make_live, prepared, run

BASE = 1_800_000_000.0


def utterance(store: Store, ts: float, guid: int, channel: str, text: str, trigger: int) -> None:
    with store.transaction():
        store.conn.execute(
            "INSERT INTO utterance(ts, guid, channel, kind, text, trigger_line, turn_id) "
            "VALUES (?,?,?,?,?,?,?)", (ts, guid, channel, "reply_human", text, trigger,
                                       f"reply-{trigger}-0"))


def recorded(r: Rows, base: float) -> dict:
    """A party reply of Arkon's to his line 8 s after an Arathi Basin they both played, with what
    an episode leaves out around it. The ids of what was written."""
    r.event(base - 400, "group", {"leader_guid": HUMAN, "raid": False, "members": [HUMAN, 101]})
    r.event(base - 100, "zone", {"guid": HUMAN, "zone_id": 3358, "zone_name": "Arathi Basin"},
            guid=HUMAN)
    r.event(base - 60, "login", {"guid": HUMAN, "human": True}, guid=HUMAN)  # the replay sets it
    r.event(base - 30, "guild_mvp", {"winner": 101}, guid=101)  # the mind's own: no bridge event
    r.event(base - 20, "bg_end", {"bg_type": 3, "winner": "horde", "members": [HUMAN, 101, 104]})
    r.event(base - 2, "zone", {"guid": 104, "zone_id": 1637, "zone_name": "Orgrimmar"}, guid=104,
            ms=(base + 30) * 1000)  # stored before the turn, sent by the server after it
    his = r.chat(base - 8, "party", HUMAN, "how was that?", origin="human", name="Testmage",
                 map=529, zone=3358)
    turn = r.turn(base, 101, prompt(location="Arathi Basin, Northrend"), channel="party")
    line = r.conn.execute("SELECT line_id FROM bakeoff_turn WHERE id=?", (turn,)).fetchone()[0]
    utterance(r.store, base, 101, "party", "invented reply", his)
    r.event(base + 5, "death", {"guid": HUMAN, "map": 529, "killer_entry": 0}, guid=HUMAN)
    return {"his": his, "turn": turn, "line": line}


@pytest.fixture
def rows(tmp_path, clock):
    s = Store(open_migrated(tmp_path / "mind.db"), clock=clock)
    people(s)
    yield Rows(s)
    s.close()


def test_episode_reads_only_events_before_the_turn(rows):
    ids = recorded(rows, BASE)
    ep = replay.episode(rows.conn, ids["turn"], human=HUMAN)
    turn_ts_ms = BASE * 1000
    assert ep.events and all(e["ts"] <= turn_ts_ms for e in ep.events)
    assert [e["type"] for e in ep.events] == ["zone", "bg_end"]
    assert all("v" not in e for e in ep.events)
    assert ep.events[1] == {"type": "bg_end", "ts": int((BASE - 20) * 1000), "bg_type": 3,
                            "winner": "horde", "members": [HUMAN, 101, 104]}
    assert ep.group == [101] and ep.speaker == 101
    his = ep.his_line
    assert (his["id"], his["channel"], his["text"], his["map"], his["zone"]) == (
        ids["his"], "party", "how was that?", 529, 3358)
    assert replay.episode(rows.conn, ids["turn"], human=HUMAN, window_s=10).events == []


def test_a_member_line_finds_its_turn_and_a_pruned_turn_says_so(rows):
    ids = recorded(rows, BASE)
    assert replay.turn_of_line(rows.conn, ids["line"]) == ids["turn"]
    assert replay.prompt_of(rows.conn, ids["turn"]).startswith("People here:")
    with pytest.raises(LookupError):
        replay.turn_of_line(rows.conn, ids["his"])
    with pytest.raises(LookupError):
        replay.episode(rows.conn, ids["turn"] + 99, human=HUMAN)


def test_compare_reports_each_category_before_and_after():
    obs = [Observed("bg_result", ("Arathi Basin",), 0.0), Observed("his_death", ("Testmage",), 0.0)]
    b = "Chat:\nTestmage: how was that?"
    a = "What just happened:\n- Arathi Basin: you won 1600-0"
    assert replay.compare(b, a, obs)["bg_result"] == (False, True)
    assert replay.compare(b, a, obs) == {"bg_result": (False, True), "his_death": (False, False)}
    assert replay.compare(a, b, []) == {}


def test_save_and_load_round_trip(tmp_path):
    ep = replay.Episode(group=[101, 102], events=[{"type": "boss", "ts": 1, "map": 533,
                                                  "instance_id": 9, "boss_id": 3, "boss_name": "",
                                                  "state": "killed", "members": [1, 101]}],
                        his_line={"id": 7, "ts": 12.5, "channel": "raid", "to_guid": 0, "map": 533,
                                  "zone": 3456, "text": "gg"}, speaker=101)
    replay.save(ep, "p", tmp_path / "a.json")
    assert replay.load(tmp_path / "a.json") == (ep, "p")
    replay.save(ep, "p", tmp_path / "turing" / "cases" / "b.json")  # its folder made on the way
    assert replay.load(tmp_path / "turing" / "cases" / "b.json") == (ep, "p")


def live_with_episode(tmp_path):
    """A live-looking data dir holding recorded() an hour ago (the copy's own rows then fall
    outside the window around the sandbox's answer)."""
    live, store = make_live(tmp_path)
    try:
        base = time.time() - 3600
        ids = recorded(Rows(store), base)
        store.conn.commit()
        checkpoint(store.conn)
    finally:
        store.close()
    return live, base, ids


def test_replay_posts_the_episode_and_prints_each_category(tmp_path):
    live, base, ids = live_with_episode(tmp_path)
    layout = prepared(tmp_path, live)
    case = tmp_path / "cases" / "a.json"

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, [
            "--url", api.url, "--data-dir", str(live), "--turn", str(ids["turn"]), "--json",
            "--save", str(case)], out=printed.append)
        assert code == 0
        result = json.loads("\n".join(printed))
        assert result["categories"] == {"bg_result": [False, False]}
        assert (result["turn"], result["speaker"], result["answered_by"], result["events"]) == (
            ids["turn"], 101, 101, 2)
        ro = sandbox._ro
        assert ro.execute("SELECT count(*) FROM game_event WHERE type='bg_end'").fetchone()[0] == 2
        his = ro.execute("SELECT channel, map, zone, ts FROM chat_line WHERE origin='human' "
                         "ORDER BY id DESC LIMIT 1").fetchone()
        assert tuple(his)[:3] == ("party", 529, 3358) and his[3] > time.time() - 120
        assert list(sandbox.app.world.group.members) == [HUMAN, 101]
        again = []
        code = await asyncio.to_thread(replay_main, ["--url", api.url, "--from", str(case)],
                                       out=again.append)
        assert code == 0 and "bg_result (False, False)" in again
        assert sandbox.resets == 2  # each replay starts from the copy as it was taken
    run(tmp_path, layout, body, real_clock=True, quick=True)
    saved, before = replay.load(case)
    assert saved.speaker == 101 and before.startswith("People here:")


def test_a_member_who_answers_in_her_place_is_compared_on_what_both_saw(tmp_path):
    """Belra spoke in the record but Arkon, alone in his party, answers in the sandbox: his death
    (Arkon in his group, Belra in his zone) both saw and is compared; the match only Belra played
    is not."""
    live, base, ids = live_with_episode(tmp_path)
    layout = prepared(tmp_path, live)
    with closing(sqlite3.connect(f"{(live / 'mind.db').resolve().as_uri()}?mode=ro",
                                 uri=True)) as conn:
        ep = replay.episode(conn, ids["turn"], human=HUMAN)
        before = replay.prompt_of(conn, ids["turn"])
    ms = int((base - 10) * 1000)
    events = [dict(e, members=[HUMAN, 102, 104]) if e["type"] == "bg_end" else e
              for e in ep.events]
    events += [{"type": "zone", "ts": ms, "guid": 102, "zone_id": 3358,
                "zone_name": "Arathi Basin"},
               {"type": "death", "ts": ms + 1, "guid": HUMAN, "map": 529, "killer_entry": 0}]
    case = tmp_path / "belra.json"
    replay.save(dataclasses.replace(ep, speaker=102, events=events), before, case)

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, ["--url", api.url, "--from", str(case),
                                                     "--json"], out=printed.append)
        assert code == 0
        result = json.loads("\n".join(printed))
        assert (result["speaker"], result["answered_by"]) == (102, 101)
        assert result["categories"] == {"his_death": [False, False]}
    run(tmp_path, layout, body, real_clock=True, quick=True)
