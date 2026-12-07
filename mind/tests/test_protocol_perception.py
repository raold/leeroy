"""The perception wire (mod-leeroy's battleground capture, the zone's map and his `.bot`): every row of
modules/mod-leeroy/tests/fixtures/perception_protocol.jsonl, which TestBattleground.cpp checks against the
native encoders, parses to its type here; bg_end keeps its shape; an older native's zone reads map -1."""
import json
from dataclasses import fields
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
        "BgStart", "BgJoin", "BgLeave", "BgUpdate", "BgScore", "Zone", "Zone", "OwnerFlag", "OwnerFlag"]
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
