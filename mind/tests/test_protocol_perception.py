"""The perception wire (mod-leeroy's battleground capture, the zone's map and his `.bot`): every row of
modules/mod-leeroy/tests/fixtures/perception_protocol.jsonl, which TestBattleground.cpp checks against the
native encoders, parses to its type here; bg_end keeps its shape; an older native's zone reads map -1."""
import json
from dataclasses import fields, replace
from pathlib import Path

import pytest

from conftest import run
from leeroy_mind.protocol import (CORE_EVENT_TYPES, BgEnd, BgJoin, BgLeave, BgRow, BgScore, BgStart,
                                  BgUpdate, OwnerFlag, ProtocolError, Zone, event_type, parse_event)
from leeroy_mind.storage import prune
from test_app import CAST, HUMAN, hello, running

FIXTURE_PATH = (Path(__file__).resolve().parents[1].parent / "modules" / "mod-leeroy" / "tests" / "fixtures"
                / "perception_protocol.jsonl")
ROWS = [json.loads(line) for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
FIXTURE = [json.dumps(row["msg"]) for row in ROWS]
ZONE_OLD = next(json.dumps(r["msg"]) for r in ROWS if r["name"] == "zone_older_native")
NEW_TYPES = ("bg_start", "bg_join", "bg_leave", "bg_update", "bg_score")


def msg(name: str) -> dict:
    return next(r["msg"] for r in ROWS if r["name"] == name)


def test_every_fixture_line_parses_to_its_type():
    assert [type(parse_event(line)).__name__ for line in FIXTURE] == [
        "BgStart", "BgJoin", "BgLeave", "BgUpdate", "BgScore", "BgScore", "Zone", "Zone", "OwnerFlag", "OwnerFlag"]
    assert all(r["kind"] == "event" and r["valid"] is True for r in ROWS)


def test_zone_without_map_reads_minus_one():
    assert parse_event(ZONE_OLD).map == -1
    assert parse_event(json.dumps(msg("zone_with_map"))).map == 529
    assert Zone(0, 101, 3358, "Arathi Basin").map == -1  # built by hand, as the tests do


def test_bg_end_shape_unchanged():
    assert {f.name for f in fields(BgEnd)} == {"ts", "bg_type", "winner", "members"}


def test_the_scoreboard_rows_read_as_written():
    score = parse_event(json.dumps(msg("bg_score")))
    assert score == BgScore(ts=1700000000000, instance_id=9, bg_type=3, map=529, duration_ms=298000,
                            winner="horde", alliance=0, horde=1600, rows=(
        BgRow(guid=1, team="horde", kb=3, hk=12, deaths=0, honor=180, damage=64000, healing=3500,
              objectives=(2, 1)),
        BgRow(guid=101, team="horde", kb=31, hk=40, deaths=1, honor=260, damage=412000, healing=0,
              objectives=(0, 3))))
    update = parse_event(json.dumps(msg("bg_update")))
    assert isinstance(update, BgUpdate) and (update.elapsed_ms, update.alliance, update.horde) == (252000, 430, 1210)
    assert update.rows[0].objectives == (1, 0)
    assert parse_event(json.dumps(msg("bg_start"))) == BgStart(1700000000000, 9, 3, 529)
    assert parse_event(json.dumps(msg("bg_join"))) == BgJoin(1700000000000, 9, 3, 101, "horde")
    assert parse_event(json.dumps(msg("bg_leave"))) == BgLeave(1700000000000, 9, 101)
    assert parse_event(json.dumps(msg("owner_flag_no_name"))) == OwnerFlag(1700000000000, 0)


def test_team_scores_the_core_keeps_apart_read_unknown():
    av = parse_event(json.dumps(msg("bg_score_av_unknown_scores")))
    assert (av.bg_type, av.alliance, av.horde) == (1, -1, -1)
    assert av.rows[0].objectives == (1, 0, 2, 0, 0)


def test_a_row_without_objectives_reads_empty_and_a_bad_row_is_refused():
    line = msg("bg_update")
    bare = {k: v for k, v in line["rows"][0].items() if k != "objectives"}
    assert parse_event(json.dumps(line | {"rows": [bare]})).rows[0].objectives == ()
    with pytest.raises(ProtocolError, match="rows"):
        parse_event(json.dumps(line | {"rows": [line["rows"][0] | {"kb": "3"}]}))
    with pytest.raises(ProtocolError, match="guid"):
        parse_event(json.dumps(line | {"rows": [bare | {"guid": None}]}))


def test_the_new_types_are_core_events_named_as_on_the_wire():
    assert set(NEW_TYPES) <= CORE_EVENT_TYPES
    for line in FIXTURE:
        assert event_type(parse_event(line)) == json.loads(line)["type"]


def test_an_update_is_kept_two_days_and_the_scoreboard_for_good():
    assert prune.KEEP_DAYS["bg_update"] == 2
    assert not {"bg_start", "bg_join", "bg_leave", "bg_score", "bg_end"} & set(prune.KEEP_DAYS)


def update(instance_id: int, ts: int, kb: int = 0) -> BgUpdate:
    base = parse_event(json.dumps(msg("bg_update")))
    return replace(base, ts=ts, instance_id=instance_id, rows=(replace(base.rows[0], kb=kb),))


def stored_updates(store) -> list[tuple[int, int]]:
    return [(json.loads(r["payload"])["instance_id"], json.loads(r["payload"])["ts"]) for r in store.conn.execute(
        "SELECT payload FROM game_event WHERE type = 'bg_update' ORDER BY id")]


def test_only_the_newest_update_of_a_battleground_is_kept(store):
    for n in range(3):
        store.insert_game_event(update(9, 1000 + n, kb=n), session_id=None)
    assert stored_updates(store) == [(9, 1002)]
    newest = json.loads(store.conn.execute("SELECT payload FROM game_event WHERE type = 'bg_update'")
                        .fetchone()["payload"])
    assert newest["rows"][0]["kb"] == 2


def test_each_battleground_keeps_its_own_newest_update(store):
    store.insert_game_event(update(9, 1000), session_id=None)
    store.insert_game_event(update(10, 1001), session_id=None)
    store.insert_game_event(update(9, 1002), session_id=None)
    assert stored_updates(store) == [(10, 1001), (9, 1002)]


def test_the_update_that_arrived_last_is_kept_whatever_its_ts(store):
    """Arrival order is native's emission order (one outbox, one stream, dispatched and replayed in
    order), so the later-arriving update wins even when its server ts is older."""
    store.insert_game_event(update(9, 2000, kb=1), session_id=None)
    store.insert_game_event(update(9, 1000, kb=2), session_id=None)
    assert stored_updates(store) == [(9, 1000)]
    newest = json.loads(store.conn.execute("SELECT payload FROM game_event WHERE type = 'bg_update'")
                        .fetchone()["payload"])
    assert newest["rows"][0]["kb"] == 2


def test_other_events_are_untouched_by_an_update(store):
    others = [parse_event(json.dumps(msg(name))) for name in
              ("bg_start", "bg_join", "bg_score", "bg_leave", "zone_with_map", "owner_flag")]
    ids = [store.insert_game_event(ev, session_id=None) for ev in others]
    store.insert_game_event(update(9, 1000), session_id=None)
    store.insert_game_event(update(9, 1001), session_id=None)
    kept = [r["id"] for r in store.conn.execute("SELECT id FROM game_event WHERE type != 'bg_update' ORDER BY id")]
    assert kept == ids and stored_updates(store) == [(9, 1001)]


def test_battleground_events_are_stored_through_the_real_dispatch(tmp_path, clock):
    """Each new type goes the generic core way: one game_event row of its own type, the score's
    rows kept whole; the bridge rejects none of them."""
    async def main():
        async with running(tmp_path, clock, events=[hello(HUMAN), CAST]) as h:
            await h.wait(lambda: h.app.world.online)
            for name in ("bg_start", "bg_join", "bg_update", "bg_score", "bg_leave", "zone_with_map"):
                await h.bridge.push({k: v for k, v in msg(name).items() if k not in ("v", "ts")})
            await h.wait(lambda: h.count("game_event", "WHERE type = 'zone'") == 1)
            kinds = [r["type"] for r in h.rows("SELECT type FROM game_event WHERE type LIKE 'bg_%' ORDER BY id")]
            assert kinds == ["bg_start", "bg_join", "bg_update", "bg_score", "bg_leave"]
            score = json.loads(h.rows("SELECT payload FROM game_event WHERE type = 'bg_score'")[0]["payload"])
            assert [r["guid"] for r in score["rows"]] == [1, 101] and score["rows"][0]["objectives"] == [2, 1]
            assert h.rows("SELECT guid FROM game_event WHERE type = 'bg_join'")[0]["guid"] == 101
            zone = json.loads(h.rows("SELECT payload FROM game_event WHERE type = 'zone'")[0]["payload"])
            assert zone["map"] == 529
    run(main())
