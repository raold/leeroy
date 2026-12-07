"""Episode replay (sandbox/replay.py): a recorded reply turn's group, the game events before it and
his line, replayed in a sandbox on invented rows (the test cast, the owner guid 1, FakeLLM)."""
import asyncio
import dataclasses
import http.server
import json
import sqlite3
import threading
import time
from contextlib import closing

import pytest

from dbtemplate import open_migrated
from perception.conftest import HUMAN, Rows, people, prompt
from leeroy_mind.perception.observed import Observed
from leeroy_mind.config import load_config
from leeroy_mind.sandbox import cli, replay
from leeroy_mind.sandbox.cli import fake_llm, replay_main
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
    r.event(base - 55, "login", {"guid": 777, "human": True}, guid=777)  # an alt of his: never him
    r.event(base - 40, "login", {"guid": 103, "human": False}, guid=103)  # a member's: replayed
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
    assert [e["type"] for e in ep.events] == ["zone", "login", "bg_end"]
    assert ep.events[1]["guid"] == 103  # his own login and his alt's are left out
    assert all("v" not in e for e in ep.events)
    assert ep.events[2] == {"type": "bg_end", "ts": int((BASE - 20) * 1000), "bg_type": 3,
                            "winner": "horde", "members": [HUMAN, 101, 104]}
    assert ep.group == [101] and ep.speaker == 101
    his = ep.his_line
    assert (his["id"], his["channel"], his["text"], his["map"], his["zone"]) == (
        ids["his"], "party", "how was that?", 529, 3358)
    assert replay.episode(rows.conn, ids["turn"], human=HUMAN, window_s=10).events == []


def death(r: Rows, ts: float, guid: int) -> None:
    r.event(ts, "death", {"guid": guid, "map": 571, "killer_entry": 0}, guid=guid)


def test_the_window_ends_at_perceptions_cutoff(rows):
    """A row with its composition time ends there: what came after it (here 5 s before the line)
    is not in the episode. An older row, with none, ends at perception's cutoff: its line less
    GUARD_S, but never before his line (30 s before it here, so a death 15 s before it is out)."""
    for at, guid in ((-100, 104), (-15, 102), (-5, 103)):
        death(rows, BASE + at, guid)
    his = rows.chat(BASE - 30, "guild", HUMAN, "anyone up?", origin="human", name="Testmage")
    for composing, deaths, cut in ((10.0, [104, 102], BASE - 10), (None, [104], BASE - 30)):
        turn = rows.turn(BASE, 101, prompt(), channel="guild", composing=composing)
        utterance(rows.store, BASE, 101, "guild", "invented reply", his)
        ep = replay.episode(rows.conn, turn, human=HUMAN)
        assert [e["guid"] for e in ep.events if e["type"] == "death"] == deaths, composing
        assert ep.cutoff == cut, composing
    later = BASE + 1000  # his line 200 s before the reply's: the cut is the line less 90 s
    for at, guid in ((-95, 105), (-85, 103)):
        death(rows, later + at, guid)
    his = rows.chat(later - 200, "guild", HUMAN, "anyone up?", origin="human", name="Testmage")
    turn = rows.turn(later, 101, prompt(), channel="guild", composing=None)
    utterance(rows.store, later, 101, "guild", "invented reply", his)
    ep = replay.episode(rows.conn, turn, human=HUMAN)
    assert ep.cutoff == later - 90
    assert [e["guid"] for e in ep.events if e["type"] == "death"] == [105]


DETAILS = ("Details!: Damage Done for Heigan the Unclean [0:04 EF]",
           "1. Belra .......... 5.13M (327.4k, 91.8%)",
           "2. Arkon .......... 168.0k (10.5k, 3.0%)")


def pasted(r: Rows, base: float, channel: str = "raid") -> list[int]:
    """His Details! paste, a row every half second."""
    return [r.chat(base + i / 2, channel, HUMAN, text, origin="human", name="Testmage", map=533,
                   zone=3456) for i, text in enumerate(DETAILS)]


def test_a_paste_reply_holds_every_row_of_its_burst(rows):
    """The engine's burst (talk/pastes.py): his rows of one paste kind on one channel within 60 s
    of its first. His own words, another channel and a row a burst later are not in it."""
    rows.chat(BASE - 100, "raid", HUMAN, "3. Coros .......... 1.0k (1.0k, 0.1%)", origin="human")
    burst = pasted(rows, BASE)
    rows.chat(BASE + 0.2, "raid", HUMAN, "lol", origin="human", name="Testmage")
    rows.chat(BASE + 0.7, "party", HUMAN, "1. Dunna .......... 9.0k (1.0k, 50%)", origin="human")
    rows.chat(BASE + 61, "raid", HUMAN, "1. Ebbo .......... 2.0k (1.0k, 9%)", origin="human")
    turn = rows.turn(BASE + 6, 101, prompt(), channel="raid")
    utterance(rows.store, BASE + 6, 101, "raid", "invented reply", burst[2])
    ep = replay.episode(rows.conn, turn, human=HUMAN)
    assert ep.his_line["id"] == burst[2]
    assert [r["id"] for r in ep.burst] == burst
    assert [r["text"] for r in ep.burst] == list(DETAILS) and ep.burst[2] == ep.his_line
    assert replay.episode(rows.conn, recorded(rows, BASE + 5000)["turn"], human=HUMAN).burst == []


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
                                  "zone": 3456, "text": "gg"}, speaker=101, cutoff=12.0)
    with_burst = dataclasses.replace(ep, burst=[dict(ep.his_line, id=6, text="1. Arkon"),
                                                ep.his_line])
    replay.save(ep, "p", tmp_path / "a.json")
    assert replay.load(tmp_path / "a.json") == (ep, "p")
    replay.save(ep, "p", tmp_path / "turing" / "cases" / "b.json")  # its folder made on the way
    assert replay.load(tmp_path / "turing" / "cases" / "b.json") == (ep, "p")
    replay.save(with_burst, "p", tmp_path / "c.json")
    assert replay.load(tmp_path / "c.json") == (with_burst, "p")
    data = json.loads((tmp_path / "a.json").read_bytes())
    del data["episode"]["burst"]  # a case saved before bursts were kept
    (tmp_path / "old.json").write_bytes(json.dumps(data).encode())
    assert replay.load(tmp_path / "old.json") == (ep, "p")


def test_load_refuses_a_case_without_a_cutoff_or_with_a_context_that_is_not_zone(tmp_path):
    ep = replay.Episode(group=[101], events=[], speaker=101, cutoff=12.0,
                        his_line={"id": 7, "ts": 12.5, "channel": "raid", "to_guid": 0, "map": 533,
                                  "zone": 3456, "text": "gg"})
    replay.save(ep, "p", tmp_path / "a.json")
    data = json.loads((tmp_path / "a.json").read_bytes())
    for name, edit, code in (("none", lambda e: e.update(cutoff=None), "malformed case: cutoff missing"),
                             ("gone", lambda e: e.pop("cutoff"), "malformed case: cutoff missing"),
                             ("text", lambda e: e.update(cutoff="12"), "malformed case: cutoff missing"),
                             ("group", lambda e: e.update(context=[{"type": "group", "ts": 5}]),
                              "malformed case: context")):
        bad = json.loads(json.dumps(data))
        edit(bad["episode"])
        (tmp_path / f"{name}.json").write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError, match=code):
            replay.load(tmp_path / f"{name}.json")
    ok = json.loads(json.dumps(data))
    ok["episode"]["context"] = [{"type": "zone", "ts": 5, "guid": 101, "zone_id": 1, "zone_name": "x"}]
    (tmp_path / "zone.json").write_text(json.dumps(ok), encoding="utf-8")
    assert replay.load(tmp_path / "zone.json")[0].context[0]["type"] == "zone"


def live_with_episode(tmp_path, *, stranger=False, recent_bg=False):
    """A live-looking data dir holding recorded() an hour ago (the copy's own rows then fall
    outside the window around the sandbox's answer); `stranger`: his group then held a player
    outside the cast (999); `recent_bg`: the copy also holds a match Arkon played seconds ago."""
    live, store = make_live(tmp_path)
    try:
        base = time.time() - 3600
        r = Rows(store)
        if stranger:
            r.event(base - 50, "group", {"leader_guid": HUMAN, "raid": False,
                                         "members": [HUMAN, 101, 999]})
        if recent_bg:
            r.event(time.time() - 20, "bg_end", {"bg_type": 2, "winner": "horde",
                                                 "members": [HUMAN, 101]})
        ids = recorded(r, base)
        store.conn.commit()
        checkpoint(store.conn)
    finally:
        store.close()
    return live, base, ids


def test_replay_posts_the_episode_and_prints_each_category(tmp_path):
    live, base, ids = live_with_episode(tmp_path, stranger=True)
    layout = prepared(tmp_path, live)
    case = live / "turing" / "cases" / "a.json"

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, [
            "--url", api.url, "--data-dir", str(live), "--turn", str(ids["turn"]), "--json",
            "--save", str(case)], out=printed.append)
        assert code == 0
        result = json.loads("\n".join(printed))
        assert result["categories"] == {"bg_result": [False, False]}
        assert (result["turn"], result["speaker"], result["answered_by"], result["events"]) == (
            ids["turn"], 101, 101, 3)  # his zone, Coros's login, the match: no group event
        assert (result["group"], result["left_out"]) == ([101], 1)  # 999 is not in the cast
        ro = sandbox._ro
        assert ro.execute("SELECT count(*) FROM game_event WHERE type='bg_end'").fetchone()[0] == 2
        his = ro.execute("SELECT channel, map, zone, ts FROM chat_line WHERE origin='human' "
                         "ORDER BY id DESC LIMIT 1").fetchone()
        assert tuple(his)[:3] == ("party", 529, 3358) and his[3] > time.time() - 120
        assert list(sandbox.app.world.group.members) == [HUMAN, 101]
        again = []
        code = await asyncio.to_thread(replay_main, ["--url", api.url, "--data-dir", str(live),
                                                     "--from", str(case)], out=again.append)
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
    case = live / "turing" / "cases" / "belra.json"
    replay.save(dataclasses.replace(ep, speaker=102, events=events), before, case)

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, ["--url", api.url, "--data-dir", str(live),
                                                     "--from", str(case), "--json"],
                                       out=printed.append)
        assert code == 0
        result = json.loads("\n".join(printed))
        assert (result["speaker"], result["answered_by"]) == (102, 101)
        assert result["categories"] == {"his_death": [False, False]}
    run(tmp_path, layout, body, real_clock=True, quick=True)


def test_a_replay_says_every_row_of_a_paste_in_time_for_one_answer(tmp_path, monkeypatch):
    """A paste case: every row said within the engine's settle time, so the one answer to the
    paste reads all of it; compared on her row (her rank) and her match."""
    monkeypatch.setattr(cli, "REPLAY_WAIT_S", 20)  # its answer comes 5 s after the first row
    live, base, ids = live_with_episode(tmp_path)
    layout = prepared(tmp_path, live)
    with closing(sqlite3.connect(f"{(live / 'mind.db').resolve().as_uri()}?mode=ro",
                                 uri=True)) as conn:
        ep = replay.episode(conn, ids["turn"], human=HUMAN)
        before = replay.prompt_of(conn, ids["turn"])
    burst = [dict(ep.his_line, id=900 + i, ts=base - 8 + i / 2, text=text)
             for i, text in enumerate(("Details!: Damage Done for Arathi Basin [1:04 EF]",
                                       "1. Arkon .......... 5.13M (327.4k, 91.8%)",
                                       "2. Testmage .......... 168.0k (10.5k, 3.0%)"))]
    case = live / "turing" / "cases" / "paste.json"
    replay.save(dataclasses.replace(ep, his_line=burst[1], burst=burst), before, case)

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, ["--url", api.url, "--data-dir", str(live),
                                                     "--from", str(case), "--json"],
                                       out=printed.append)
        # the paste's one answer is Arkon's, the member it names, unless it was left on read
        # (talk/shape.py: a paste is owed no answer); then the before alone, and exit 1
        result = json.loads("\n".join(printed))
        assert (code, result["answered_by"]) in ((0, 101), (1, None))
        assert result["categories"].keys() == {"bg_result", "meter_rank"}
        assert all(not b for b, _ in result["categories"].values())
        bursts = [e for e in sandbox.tap.since(0) if e.get("event") == "paste_burst"]
        assert int(bursts[-1]["rows"]) == 3  # every row in one paste
        said = [r[0] for r in sandbox._ro.execute(
            "SELECT text FROM chat_line WHERE origin='human' AND ts > ? ORDER BY id",
            (time.time() - 300,))]
        assert said == [r["text"] for r in burst]
        assert sandbox._ro.execute("SELECT count(*) FROM bakeoff_turn WHERE ts > ?",
                                   (time.time() - 300,)).fetchone()[0] == 1 - code  # one answer
    # the replay's model: the test script's small talk would be dropped as off the paste
    run(tmp_path, layout, body, llm=fake_llm(load_config(tmp_path / "defaults.toml")),
        real_clock=True, quick=True)


def test_with_no_answer_the_replay_still_gives_the_before(tmp_path, monkeypatch):
    """Nobody answers a boss-mod announce of his (talk/engine.py): the recorded prompt is still
    measured on what the episode showed, the after is unknown, and the replay exits 1."""
    from leeroy_mind.sandbox import cli
    monkeypatch.setattr(cli, "REPLAY_WAIT_S", 2)
    live, base, ids = live_with_episode(tmp_path)
    layout = prepared(tmp_path, live)
    with closing(sqlite3.connect(f"{(live / 'mind.db').resolve().as_uri()}?mode=ro",
                                 uri=True)) as conn:
        ep = replay.episode(conn, ids["turn"], human=HUMAN)
    case = live / "turing" / "cases" / "dbm.json"
    replay.save(dataclasses.replace(ep, his_line=dict(ep.his_line, text="combat starts in 5")),
                "Arathi Basin: you won 1600-0", case)

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, ["--url", api.url, "--data-dir", str(live),
                                                     "--from", str(case), "--json"],
                                       out=printed.append)
        assert code == 1
        result = json.loads("\n".join(printed))
        assert result["answered_by"] is None
        assert result["categories"] == {"bg_result": [True, None]}
    run(tmp_path, layout, body, real_clock=True, quick=True)


def test_only_a_reply_to_his_line_is_measured():
    """A kill call (or any other turn on his channel) carries the boss and the kill time but is
    never the answer measured; an answer without a user message is none either."""
    prompt_ = {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "p"}]}
    kill = {"line": 1, "guid": 101, "kind": "kill", "prompt": prompt_}
    cheer = {"line": 2, "guid": 102, "kind": "gz"}
    bare = {"line": 3, "guid": 101, "kind": "reply_human",
            "prompt": {"messages": [{"role": "system", "content": "s"}]}}
    other = {"line": 4, "guid": 103, "kind": "reply_human", "prompt": prompt_}
    hers = {"line": 5, "guid": 101, "kind": "reply_human", "prompt": prompt_}
    assert cli._measured([kill, cheer, bare], 101) is None
    assert cli._measured([kill, other], 101) == (other, "p")  # a stand-in, never the kill call
    assert cli._measured([kill, other, hers], 101) == (hers, "p")


def test_cases_are_kept_and_read_only_under_the_data_dirs_cases(tmp_path):
    live, base, ids = live_with_episode(tmp_path)
    cases = live / "turing" / "cases"
    dead = "http://127.0.0.1:9"  # nothing listens: no replay gets that far
    for where in (tmp_path / "a.json", live / "a.json", live / "turing" / "a.json", cases,
                  tmp_path / "elsewhere" / "turing" / "cases" / "a.json"):
        assert replay_main(["--url", dead, "--data-dir", str(live), "--turn", str(ids["turn"]),
                            "--save", str(where)]) == 2, where
        assert not where.is_file()
    inside = cases / "a.json"
    assert replay_main(["--url", dead, "--data-dir", str(live), "--turn", str(ids["turn"]),
                        "--save", str(inside)]) == 1  # saved; then no sandbox there
    assert replay.load(inside)[0].speaker == 101
    outside = tmp_path / "a.json"
    outside.write_bytes(inside.read_bytes())
    assert replay_main(["--url", dead, "--data-dir", str(live), "--from", str(outside)]) == 2
    with pytest.raises(ValueError):
        replay.case_path(outside, live)
    real = tmp_path / "real"
    real.mkdir()
    try:
        (cases / "link").symlink_to(real, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {type(exc).__name__}")
    assert replay_main(["--url", dead, "--data-dir", str(live), "--turn", str(ids["turn"]),
                        "--save", str(cases / "link" / "b.json")]) == 2
    assert not (real / "b.json").exists()


def test_a_malformed_case_or_a_stranger_url_ends_cleanly(tmp_path, capsys):
    live, base, ids = live_with_episode(tmp_path)
    cases = live / "turing" / "cases"
    good = cases / "a.json"
    assert replay_main(["--url", "http://127.0.0.1:9", "--data-dir", str(live), "--turn",
                        str(ids["turn"]), "--save", str(good)]) == 1
    data = json.loads(good.read_bytes())
    for bad in ({**data, "prompt": 5}, {**data, "episode": {**data["episode"], "group": "x"}},
                {**data, "episode": {**data["episode"], "speaker": "101"}},
                {**data, "episode": {**data["episode"], "events": [5]}},
                {**data, "episode": {**data["episode"],
                                     "his_line": {**data["episode"]["his_line"], "channel": 5}}},
                {**data, "episode": {**data["episode"], "burst": [{"text": "1. Arkon"}]}}, []):
        (cases / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
        assert replay_main(["--url", "http://127.0.0.1:9", "--data-dir", str(live), "--from",
                            str(cases / "bad.json")]) == 2, bad
    for url in ("http://192.168.1.5:1234", "https://127.0.0.1:5", "http://example.com:80",
                "http://127.0.0.1", "http://127.0.0.1:99999"):
        assert replay_main(["--url", url, "--data-dir", str(live), "--from", str(good)]) == 2, url
    assert "Traceback" not in capsys.readouterr().err


def test_a_url_that_is_no_sandbox_gets_nothing(tmp_path):
    """A program on this machine answering /status, but no sandbox: no reset, no line of his."""
    live, base, ids = live_with_episode(tmp_path)
    good = live / "turing" / "cases" / "a.json"
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer(self):
            seen.append((self.command, self.path))
            body = json.dumps({"ok": True, "data_dir": str(tmp_path), "resets": 0,
                               "snapshot_taken": 1.0, "human": {"guid": 1}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = _answer

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}"
        assert replay_main(["--url", url, "--data-dir", str(live), "--turn", str(ids["turn"]),
                            "--save", str(good)]) == 1
    finally:
        server.shutdown()
        server.server_close()
    assert seen == [("GET", "/status")]  # its data dir has no sandbox marker beside it


def boss(ts: float, state: str, boss_id: int = 4, members=(HUMAN, 101)) -> dict:
    """A Naxxramas boss event (533: Heigan is boss 4) as the bridge sends it, server ts in ms."""
    return {"map": 533, "instance_id": 7, "boss_id": boss_id, "boss_name": "", "state": state,
            "members": list(members), "ts": int(ts * 1000)}


def test_a_boss_result_brings_its_engage_from_before_the_window(rows):
    """The fight's length needs its engage: kept however long before the window it began (within
    perception's hour); another boss's engage, or an older pull of the same, is not."""
    for ts, state, boss_id in ((BASE - 4000, "engaged", 4), (BASE - 400, "engaged", 4),
                               (BASE - 350, "engaged", 5), (BASE - 200, "engaged", 6),
                               (BASE - 150, "wiped", 6), (BASE - 10, "killed", 4)):
        e = boss(ts, state, boss_id)
        rows.event(ts, "boss", {k: v for k, v in e.items() if k != "ts"}, ms=e["ts"])
    his = rows.chat(BASE - 8, "party", HUMAN, "how was that?", origin="human", name="Testmage")
    turn = rows.turn(BASE, 101, prompt(), channel="party")
    utterance(rows.store, BASE, 101, "party", "invented reply", his)
    ep = replay.episode(rows.conn, turn, human=HUMAN)
    fights = [(e["ts"] // 1000 - int(BASE), e["boss_id"], e["state"]) for e in ep.events
              if e["type"] == "boss"]
    assert fights == [(-400, 4, "engaged"), (-200, 6, "engaged"), (-150, 6, "wiped"),
                      (-10, 4, "killed")]


def test_a_burst_stops_where_the_prompt_was_composed(rows):
    """Rows at 0 s and 1 s, the prompt composed at 7 s, a row of the same paste at 20 s: the
    reply never read it, so the replay does not say it. A row with no composition time stops at
    perception's guard, but never before his own line."""
    first, his, late = [rows.chat(BASE + at, "raid", HUMAN, text, origin="human", name="Testmage")
                        for at, text in ((0, DETAILS[0]), (1, DETAILS[1]), (20, DETAILS[2]))]
    for composing, kept in ((18.0, [first, his]), (None, [first, his]), (2.0, [first, his, late])):
        turn = rows.turn(BASE + 25, 102, prompt(), channel="raid", composing=composing)
        utterance(rows.store, BASE + 25, 102, "raid", "invented reply", his)
        ep = replay.episode(rows.conn, turn, human=HUMAN)
        assert [r["id"] for r in ep.burst] == kept, composing


def test_the_recorded_raid_flag_is_kept_and_an_older_case_reads_one(rows, tmp_path):
    rows.event(BASE - 30, "group", {"leader_guid": HUMAN, "raid": True,
                                    "members": [HUMAN, 101, 102]})
    his = rows.chat(BASE - 8, "raid", HUMAN, "nice", origin="human", name="Testmage")
    turn = rows.turn(BASE, 101, prompt(), channel="raid")
    utterance(rows.store, BASE, 101, "raid", "invented reply", his)
    ep = replay.episode(rows.conn, turn, human=HUMAN)
    assert (ep.group, ep.raid) == ([101, 102], True)
    case = tmp_path / "turing" / "cases" / "raid.json"
    replay.save(ep, "p", case)
    assert replay.load(case) == (ep, "p")
    data = json.loads(case.read_bytes())
    del data["episode"]["raid"]  # a case saved before the flag was kept
    for channel, group, raid in (("raid", [101, 102], True), ("party", [101, 102], False),
                                 ("party", [101, 102, 103, 104, 105], True)):
        data["episode"]["his_line"]["channel"], data["episode"]["group"] = channel, group
        case.write_text(json.dumps(data), encoding="utf-8")
        assert replay.load(case)[0].raid is raid, (channel, group)


def test_the_copys_own_recent_events_are_not_the_episodes(tmp_path):
    """The copy holds a match Arkon played seconds before the replay: it is no part of a boss
    episode an hour old, so it is never measured."""
    live, base, ids = live_with_episode(tmp_path, recent_bg=True)
    layout = prepared(tmp_path, live)
    with closing(sqlite3.connect(f"{(live / 'mind.db').resolve().as_uri()}?mode=ro",
                                 uri=True)) as conn:
        ep = replay.episode(conn, ids["turn"], human=HUMAN)
        before = replay.prompt_of(conn, ids["turn"])
    case = live / "turing" / "cases" / "boss.json"
    replay.save(dataclasses.replace(ep, events=[{"type": "boss", **boss(base - 30, "engaged")},
                                                {"type": "boss", **boss(base - 25, "killed")}]),
                before, case)

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, ["--url", api.url, "--data-dir", str(live),
                                                     "--from", str(case), "--json"],
                                       out=printed.append)
        assert code == 0
        result = json.loads("\n".join(printed))
        assert result["categories"] == {"boss_name_block": [False, False],
                                        "kill_time": [False, False]}
    run(tmp_path, layout, body, real_clock=True, quick=True)


def test_a_small_raid_is_replayed_as_a_raid(tmp_path):
    """A raid of him and two members (a raid by its flag, not its size): his raid line is said
    and answered, not refused as a party's."""
    live, base, ids = live_with_episode(tmp_path)
    layout = prepared(tmp_path, live)
    with closing(sqlite3.connect(f"{(live / 'mind.db').resolve().as_uri()}?mode=ro",
                                 uri=True)) as conn:
        ep = replay.episode(conn, ids["turn"], human=HUMAN)
        before = replay.prompt_of(conn, ids["turn"])
    case = live / "turing" / "cases" / "raid.json"
    replay.save(dataclasses.replace(ep, his_line=dict(ep.his_line, channel="raid"),
                                    group=[101, 102], raid=True), before, case)

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, ["--url", api.url, "--data-dir", str(live),
                                                     "--from", str(case), "--json"],
                                       out=printed.append)
        result = json.loads("\n".join(printed))
        assert code == 0 and result["answered_by"] in (101, 102)
        assert sandbox.app.world.group.raid and sandbox.app.world.group.members == (HUMAN, 101, 102)
    run(tmp_path, layout, body, real_clock=True, quick=True)


def test_an_older_row_keeps_the_paste_rows_its_prompt_shows(rows):
    """No composition time, the 90 s guard cutting at 5 s: a row at 20 s that the recorded prompt
    shows (as the prompt renders a line: whitespace collapsed) was read, so it is kept; a row at
    25 s it does not show is not; a row it shows from after the reply's line is not either. With
    a composition time the cut stays strict."""
    rows_at = ((0, DETAILS[0]), (1, DETAILS[1]), (20, "3. Coros  ..........  9.0k (1.0k, 1%)"),
               (25, "4. Dunna .......... 8.0k (1.0k, 1%)"),
               (40, "5. Ebbo .......... 7.0k (1.0k, 1%)"))
    first, his, at20, at25, at40 = [
        rows.chat(BASE + at, "raid", HUMAN, text, origin="human", name="Testmage")
        for at, text in rows_at]
    shows = prompt(tail="Testy (raid): 3. Coros .......... 9.0k (1.0k, 1%)\n"
                        "Testy (raid): 5. Ebbo .......... 7.0k (1.0k, 1%)")
    for reply_at, composing, kept in ((95, None, [first, his, at20, at40]),  # guard: 95 - 90 = 5 s
                                      (30, None, [first, his, at20]),  # 40 s is after the reply
                                      (95, 88.0, [first, his])):  # composed at 7 s: strict
        turn = rows.turn(BASE + reply_at, 102, shows, channel="raid", composing=composing)
        utterance(rows.store, BASE + reply_at, 102, "raid", "invented reply", his)
        ep = replay.episode(rows.conn, turn, human=HUMAN)
        assert [r["id"] for r in ep.burst] == kept, (reply_at, composing)


def test_rebase_keeps_every_age_at_the_cutoff_and_every_duration():
    """One offset for every server time (its ts, a realm kill's own times; never a duration or
    a zero): each event as old at the new clock's now as it was at the cutoff. An event after
    the cutoff is left out; a case saved before the cutoff was kept is anchored at his line."""
    cut, now = BASE, BASE + 9_000_000.5

    def ms(t: float) -> int:
        return int(t * 1000)
    kill = {"type": "realm_kill", "ts": ms(cut - 5), "killed_at_ms": ms(cut - 7),
            "verified_at_ms": ms(cut - 6), "fight_started_at_ms": ms(cut - 200),
            "fight_ms": 193_000, "last_progress_ts": 0}
    events = [{"type": "boss", **boss(cut - 400, "engaged")},
              {"type": "boss", **boss(cut - 10, "killed")}, kill,
              {"type": "death", "ts": ms(cut + 3), "guid": HUMAN, "map": 571, "killer_entry": 0}]
    zone = {"type": "zone", "ts": ms(cut - 600), "guid": 102, "zone_id": 4812, "zone_name": "ICC"}
    his = {"id": 7, "ts": cut - 8, "channel": "party", "to_guid": 0, "map": 631, "zone": 4812,
           "text": "gg"}
    ep = replay.Episode([101], events, his, 101, cutoff=cut, group_ts=ms(cut - 500), context=[zone])
    r = replay.rebase(ep, now)
    assert r.cutoff == now and len(r.events) == 3  # the death after the cutoff is out
    assert [ms(now) - e["ts"] for e in r.events] == [400_000, 10_000, 5_000]
    assert r.events[1]["ts"] - r.events[0]["ts"] == 390_000  # the fight's length
    k = r.events[2]
    assert (k["killed_at_ms"], k["verified_at_ms"], k["fight_started_at_ms"]) == (
        ms(now) - 7_000, ms(now) - 6_000, ms(now) - 200_000)
    assert (k["fight_ms"], k["last_progress_ts"]) == (193_000, 0)  # a duration, a none
    assert (r.group_ts, r.context[0]["ts"]) == (ms(now) - 500_000, ms(now) - 600_000)
    assert (r.his_line, r.group, r.speaker) == (his, [101], 101)  # his lines are said at now
    old = replay.rebase(dataclasses.replace(ep, cutoff=None), now)
    assert old.events[0]["ts"] == ms(now) - 392_000  # its age at his line, 8 s before the cut
    assert ep.events[0]["ts"] == ms(cut - 400)  # the episode itself is untouched


def live_with_his_death(tmp_path, deaths: dict[str, float], *, zones_s: float | None = None):
    """A live-looking data dir with one recorded reply per entry, an hour apart: his death
    `deaths[name]` seconds before the prompt was composed (1 s before the reply), with a before
    prompt that names it. Without `zones_s`: a party of his with Arkon (in his group: he saw it),
    and Arkon's reply on party. With it: no group, Belra's reply to his whisper, and their zone
    events (Icecrown Citadel, both) `zones_s` before the composition, outside the window."""
    live, store = make_live(tmp_path)
    turns = {}
    try:
        r = Rows(store)
        for n, (name, before_s) in enumerate(deaths.items()):
            base = time.time() - 3600 * (n + 1)
            composed = base - 1.0
            if zones_s is None:
                speaker, channel, to = 101, "party", 0
                r.event(base - 400, "group", {"leader_guid": HUMAN, "raid": False,
                                              "members": [HUMAN, 101]})
            else:
                speaker, channel, to = 102, "whisper", 102
                for guid in (HUMAN, 102):
                    r.event(composed - zones_s, "zone",
                            {"guid": guid, "zone_id": 4812, "zone_name": "Icecrown Citadel"},
                            guid=guid)
            r.event(composed - before_s, "death", {"guid": HUMAN, "map": 631, "killer_entry": 0},
                    guid=HUMAN)
            his = r.chat(base - 8, channel, HUMAN, "that hurt", origin="human", to=to,
                         name="Testmage", map=631, zone=4812)
            turns[name] = r.turn(base, speaker, prompt(recent=("Testmage died a moment ago",)),
                                 channel=channel)
            utterance(store, base, speaker, channel, "invented reply", his)
        store.conn.commit()
        checkpoint(store.conn)
    finally:
        store.close()
    return live, turns


def test_a_replayed_event_keeps_its_age_at_the_composition(tmp_path):
    """His death 240 s before the recorded prompt was composed was past perception's 180 s then,
    and is past it in the replay too (stored at its age on the sandbox's clock, not at its
    arrival); one 100 s before is his death in both prompts' measure."""
    live, turns = live_with_his_death(tmp_path, {"old": 240.0, "fresh": 100.0})
    layout = prepared(tmp_path, live)

    async def body(sandbox, api, call):
        results, ages = {}, {}
        for name, turn in turns.items():
            printed = []
            code = await asyncio.to_thread(replay_main, [
                "--url", api.url, "--data-dir", str(live), "--turn", str(turn), "--json"],
                out=printed.append)
            results[name] = (code, json.loads("\n".join(printed)))
            died = sandbox._ro.execute("SELECT ts FROM game_event WHERE type='death' ORDER BY id "
                                       "DESC LIMIT 1").fetchone()[0]
            ages[name] = sandbox.app.clock.now() - died
        assert results["old"][0] == 0 and "his_death" not in results["old"][1]["categories"]
        code, fresh = results["fresh"]
        assert code == 0 and fresh["answered_by"] == 101
        assert fresh["categories"]["his_death"][0] is True  # the recorded prompt named it
        assert fresh["categories"]["his_death"][1] in (True, False)
        # each stored at its age on the sandbox's clock (older by the seconds the replay took)
        assert 239 <= ages["old"] <= 300 and 99 <= ages["fresh"] <= 160, ages
    run(tmp_path, layout, body, real_clock=True, quick=True)


def test_his_death_keeps_the_zones_that_say_who_saw_it(tmp_path):
    """Belra was not in his group: only their zones (Icecrown Citadel, both, 10 minutes before
    the composition, outside the window) say she saw his death 20 s before it. The episode
    carries them as context: measured, never sent to the mind, never an observation (replayed
    without his death, they give nothing)."""
    live, turns = live_with_his_death(tmp_path, {"whisper": 20.0}, zones_s=600.0)
    layout = prepared(tmp_path, live)

    async def body(sandbox, api, call):
        printed = []
        code = await asyncio.to_thread(replay_main, [
            "--url", api.url, "--data-dir", str(live), "--turn", str(turns["whisper"]), "--json",
            "--save", str(case)], out=printed.append)
        result = json.loads("\n".join(printed))
        assert code == 0 and result["answered_by"] == 102
        assert result["categories"].keys() == {"his_death"}
        assert result["categories"]["his_death"][0] is True
        assert result["categories"]["his_death"][1] in (True, False)
        assert (result["events"], result["context"]) == (1, 2)
        # the copy's own two (the live rows it was taken from), and none the replay sent
        assert sandbox._ro.execute("SELECT count(*) FROM game_event WHERE type='zone' AND "
                                   "payload LIKE '%Icecrown%'").fetchone()[0] == 2
        ep, before = replay.load(case)
        assert [e["type"] for e in ep.events] == ["death"]
        assert sorted(e["guid"] for e in ep.context) == [HUMAN, 102]
        replay.save(dataclasses.replace(ep, events=[]), before, alone)
        printed = []
        code = await asyncio.to_thread(replay_main, [
            "--url", api.url, "--data-dir", str(live), "--from", str(alone), "--json"],
            out=printed.append)
        result = json.loads("\n".join(printed))
        assert (code, result["categories"], result["context"]) == (0, {}, 2)
    case = live / "turing" / "cases" / "zones.json"
    alone = live / "turing" / "cases" / "zones-alone.json"
    run(tmp_path, layout, body, real_clock=True, quick=True)
