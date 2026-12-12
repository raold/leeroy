"""Reference data extraction (stdlib) and the fidelity gate, on synthetic data only."""

import json
import sqlite3

import pytest

from leeroy_dojo.microsim import data as D

LOG = """01/02 03:04:04.900  SPELL_CAST_SUCCESS,0x0000000000000ABC,"Alice",0x511,0x0000000000000000,nil,0x80000000,133,"Fireball",0x4
01/02 03:04:05.000  SPELL_CAST_SUCCESS,0xF130000001000001,"Boss",0x10a48,0xF140000002000002,"Pet",0x1111,72108,"Death and Decay",0x20
01/02 03:04:05.050  SPELL_AURA_APPLIED,0xF130000001000001,"Boss",0x10a48,0x0000000000000ABC,"Alice",0x511,72108,"Death and Decay",0x20,DEBUFF
01/02 03:04:05.300  SPELL_PERIODIC_DAMAGE,0xF130000001000001,"Boss",0x10a48,0x0000000000000ABC,"Alice",0x511,72108,"Death and Decay",0x20,1111,0,32,0,0,0,nil,nil,nil
01/02 03:04:05.300  SPELL_PERIODIC_DAMAGE,0xF130000001000001,"Boss",0x10a48,0xF130000003000003,"Add",0xa48,72108,"Death and Decay",0x20,222,0,32,0,0,0,nil,nil,nil
01/02 03:04:05.600  SPELL_AURA_REMOVED,0xF130000001000001,"Boss",0x10a48,0x0000000000000ABC,"Alice",0x511,72108,"Death and Decay",0x20,DEBUFF
"""


def test_parse_log_keeps_ids_and_times_never_names(tmp_path):
    path = tmp_path / "log.txt"
    path.write_text(LOG, encoding="utf-8")
    out = D.parse_log(path, 2026, utc_offset_h=0)
    assert len(out["casts"]) == 1
    cast = out["casts"][0]
    assert cast["spell"] == 72108
    kinds = [(e[0] - cast["ms"], e[1], e[2]) for e in cast["events"]]
    assert kinds == [(50, "AURA_APPLIED", 0xABC), (300, "PERIODIC_DAMAGE", 0xABC), (300, "PERIODIC_DAMAGE", 0),
                     (600, "AURA_REMOVED", 0xABC)]
    assert "Alice" not in json.dumps(out)
    assert cast["ms"] == D._log_ms("01/02 03:04:05.000", 2026, 0)


def make_mind_db(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE tg_pull (id TEXT, context TEXT, map INTEGER, instance_id INTEGER, boss_id INTEGER,"
               " difficulty INTEGER, size INTEGER, outcome TEXT, start_ms INTEGER, end_ms INTEGER, kind TEXT,"
               " upd_mean_ms INTEGER)")
    db.execute("CREATE TABLE tg_member (pull TEXT, guid INTEGER, role TEXT, class INTEGER, deaths INTEGER,"
               " detail TEXT)")
    db.execute("CREATE TABLE tg_track (pull TEXT, who INTEGER, entry INTEGER, data TEXT)")
    db.execute("INSERT INTO tg_pull VALUES ('p1', '631:1:1', 631, 7, 1, 1, 25, 'killed', 1000, 61000, 'his', 40)")
    db.execute("INSERT INTO tg_pull VALUES ('p2', '631:2:1', 631, 7, 2, 1, 25, 'killed', 1000, 61000, 'his', 40)")
    detail = {"taken_by": [{"spell": 72108, "source": 1, "amount": 9000, "hits": 3},
                           {"spell": 133, "source": 2, "amount": 10, "hits": 9}],
              "debuffs": [{"spell": 72108, "count": 2, "max_stack": 1}, {"spell": 133, "count": 5, "max_stack": 1}]}
    db.execute("INSERT INTO tg_member VALUES ('p1', 5, 'healer', 5, 0, ?)", (json.dumps(detail),))
    db.execute("INSERT INTO tg_track VALUES ('p1', 0, 99999, ?)",
               (json.dumps({"at_s": [0, 1], "xs": [0, 0], "ys": [0, 0], "casts": [{"spell": 72108, "at_s": 9},
                                                                                 {"spell": 12345, "at_s": 3}]}),))
    db.execute("INSERT INTO tg_track VALUES ('p1', 5, 0, ?)",
               (json.dumps({"at_s": [0, 1], "xs": [100, 110], "ys": [-50, -50], "hp": [100, 90]}),))
    db.commit()
    db.close()


def test_extract_pulls_reads_only_deathwhisper_read_only(tmp_path):
    path = tmp_path / "mind.db"
    make_mind_db(path)
    pulls = D.extract_pulls(path)
    assert [p["id"] for p in pulls] == ["p1"]
    p = pulls[0]
    assert p["members"]["5"] == {"role": "healer", "class": 5, "deaths": 0, "dnd_hits": 3, "dnd_stays": 2}
    assert p["dnd_casts"] == [9] and p["boss_casts"] == 2
    assert p["tracks"]["5"] == [[0, 10.0, -5.0, 100], [1, 11.0, -5.0, 90]]
    with pytest.raises(sqlite3.OperationalError):
        D.connect_ro(path).execute("CREATE TABLE x (a)")


def test_extract_writes_into_the_data_dir(tmp_path):
    mind = tmp_path / "mind.db"
    make_mind_db(mind)
    move = tmp_path / "move.db"
    sqlite3.connect(move).execute("CREATE TABLE sample (t INTEGER)").connection.commit()
    out = D.extract(tmp_path / "out", mind_db=mind, move_db=move)
    assert set(out) == {"pulls", "tap"}
    assert (tmp_path / "out" / "pulls.json").exists() and (tmp_path / "out" / "move.db").exists()
