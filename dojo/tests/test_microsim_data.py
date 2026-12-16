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


HALION_LOG = """01/02 03:04:05.000  SPELL_AURA_APPLIED,0xF130000001000001,"Boss",0x10a48,0x0000000000000ABC,"Alice",0x511,74562,"Fiery Combustion",0x4,DEBUFF
01/02 03:04:05.000  SPELL_AURA_APPLIED,0x0000000000000ABC,"Alice",0x511,0x0000000000000ABC,"Alice",0x511,74567,"Mark of Combustion",0x4,DEBUFF
01/02 03:04:07.000  SPELL_PERIODIC_DAMAGE,0xF130000001000001,"Boss",0x10a48,0x0000000000000ABC,"Alice",0x511,74562,"Fiery Combustion",0x4,4000,0,4,0,0,0,nil,nil,nil
01/02 03:04:07.000  SPELL_AURA_APPLIED_DOSE,0x0000000000000ABC,"Alice",0x511,0x0000000000000ABC,"Alice",0x511,74567,"Mark of Combustion",0x4,DEBUFF,2
01/02 03:04:07.500  SPELL_DISPEL,0x0000000000000DEF,"Bob",0x512,0x0000000000000ABC,"Alice",0x511,4987,"Cleanse",0x2,74562,"Fiery Combustion",4,DEBUFF
01/02 03:04:07.500  SPELL_AURA_REMOVED,0xF130000001000001,"Boss",0x10a48,0x0000000000000ABC,"Alice",0x511,74562,"Fiery Combustion",0x4,DEBUFF
01/02 03:04:07.500  SPELL_DAMAGE,0x0000000000000ABC,"Alice",0x511,0x0000000000000DEF,"Bob",0x512,74607,"Fiery Combustion",0x4,5000,0,4,0,0,0,nil,nil,nil
01/02 03:04:07.550  SPELL_AURA_APPLIED,0xF130009C41000123,"Combustion",0xa48,0xF130009C41000123,"Combustion",0xa48,74629,"Combustion Periodic",0x1,BUFF
01/02 03:04:07.550  SPELL_AURA_APPLIED_DOSE,0xF130009C41000123,"Combustion",0xa48,0xF130009C41000123,"Combustion",0xa48,70507,"Scale",0x1,BUFF,2
01/02 03:04:08.600  SPELL_DAMAGE,0xF130009C41000123,"Combustion",0xa48,0x0000000000000DEF,"Bob",0x512,75882,"Combustion",0x4,4000,0,4,0,0,0,nil,nil,nil
01/02 03:04:09.000  SPELL_CAST_SUCCESS,0xF130000001000001,"Boss",0x10a48,0x0000000000000DEF,"Bob",0x512,74637,"Meteor Strike",0x4
01/02 03:04:09.100  SPELL_AURA_APPLIED,0xF130000001000001,"Boss",0x10a48,0x0000000000000DEF,"Bob",0x512,74807,"Twilight Realm",0x1,BUFF
01/02 03:04:09.200  SPELL_DAMAGE,0xF130000001000001,"Boss",0x10a48,0x0000000000000DEF,"Bob",0x512,74528,"Flame Breath",0x4,9000,0,4,0,0,0,nil,nil,nil
01/02 03:04:09.250  SPELL_AURA_APPLIED,0xF130000001000001,"Boss",0x10a48,0xF130000001000001,"Boss",0x10a48,74808,"Twilight Phasing",0x20,BUFF
01/02 03:04:09.300  UNIT_DIED,0x0000000000000000,nil,0x80000000,0x0000000000000DEF,"Bob",0x512
01/02 03:04:09.400  UNIT_DIED,0x0000000000000000,nil,0x80000000,0xF130000003000003,"Add",0xa48
"""


def test_parse_log_halion_keeps_ids_times_stacks_and_fire_npcs(tmp_path):
    path = tmp_path / "log.txt"
    path.write_text(HALION_LOG, encoding="utf-8")
    out = D.parse_log_halion(path, 2026, utc_offset_h=0)
    t0 = D._log_ms("01/02 03:04:05.000", 2026, 0)
    ev = [[e[0] - t0, *e[1:]] for e in out["events"]]
    boss = -1  # a creature source keeps its spawn counter, negated
    assert ev == [[0, "AURA_APPLIED", 74562, boss, 0xABC, 0], [0, "AURA_APPLIED", 74567, 0xABC, 0xABC, 0],
                  [2000, "PERIODIC_DAMAGE", 74562, boss, 0xABC, 0],
                  [2000, "AURA_APPLIED_DOSE", 74567, 0xABC, 0xABC, 2],
                  [2500, "DISPEL", 4987, 0xDEF, 0xABC, 74562], [2500, "AURA_REMOVED", 74562, boss, 0xABC, 0],
                  [2500, "DAMAGE", 74607, 0xABC, 0xDEF, 0],
                  [2550, "AURA_APPLIED", 74629, -0x000123, -0x000123, 0],  # the fire npc's own birth auras
                  [2550, "AURA_APPLIED_DOSE", 70507, -0x000123, -0x000123, 2],
                  [3600, "DAMAGE", 75882, -0x000123, 0xDEF, 0],
                  [4000, "CAST_SUCCESS", 74637, boss, 0xDEF, 0], [4100, "AURA_APPLIED", 74807, boss, 0xDEF, 0],
                  [4250, "AURA_APPLIED", 74808, boss, boss, 0],  # phase 2: the physical Halion phases out
                  [4300, "UNIT_DIED", 0, 0, 0xDEF, 0]]  # a player's death; the add's is not kept
    assert "Alice" not in json.dumps(out) and "Bob" not in json.dumps(out)


def make_halion_db(path):
    make_mind_db(path)
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE tg_death (id INTEGER PRIMARY KEY, pull TEXT, guid INTEGER, at_ms INTEGER, spell INTEGER,"
               " source INTEGER, x INTEGER, y INTEGER, hits TEXT, cause TEXT)")
    db.execute("INSERT INTO tg_pull VALUES ('h1', '724:6:3', 724, 9, 6, 3, 25, 'wiped', 5000, 95000, 'his', 30)")
    detail = {"taken_by": [{"spell": 74562, "source": 39863, "amount": 8000, "hits": 2},
                           {"spell": 75884, "source": 40001, "amount": 30000, "hits": 3},
                           {"spell": 75884, "source": 0, "amount": 10000, "hits": 1},
                           {"spell": 74607, "source": 0, "amount": 5000, "hits": 1}],
              "debuffs": [{"spell": 74562, "count": 1, "max_stack": 1}, {"spell": 75884, "count": 4, "max_stack": 3}],
              "casts": [{"spell": 74567, "count": 3}, {"spell": 133, "count": 9}]}
    db.execute("INSERT INTO tg_member VALUES ('h1', 7, 'ranged', 8, 1, ?)", (json.dumps(detail),))
    db.execute("INSERT INTO tg_track VALUES ('h1', 0, 39863, ?)",
               (json.dumps({"at_s": [0, 1], "xs": [31560, 31560], "ys": [5338, 5338], "target": [9, 9],
                            "casts": [{"spell": 74531, "at_s": 9}, {"spell": 74562, "at_s": 16},
                                      {"spell": 74637, "at_s": 20}, {"spell": 74528, "at_s": 12}]}),))
    db.execute("INSERT INTO tg_track VALUES ('h1', 7, 0, ?)",
               (json.dumps({"at_s": [0, 1], "xs": [31700, 31710], "ys": [5300, 5300], "hp": [100, 90]}),))
    db.execute("INSERT INTO tg_death VALUES (1, 'h1', 7, 40500, 75884, 40001, 31710, 5300, ?, 'unknown')",
               (json.dumps([{"at_ms": 40000, "spell": 75884, "source": 40001, "amount": 9000, "hp": 1}]),))
    db.commit()
    db.close()


def test_extract_halion_pulls_sums_every_source_and_keeps_the_cast_list(tmp_path):
    path = tmp_path / "mind.db"
    make_halion_db(path)
    pulls = D.extract_halion_pulls(path)
    assert [p["id"] for p in pulls] == ["h1"]
    p = pulls[0]
    assert p["members"]["7"] == {"role": "ranged", "class": 8, "deaths": 1, "comb_apps": 1, "comb_ticks": 2,
                                 "mark_casts": 3, "expl_hits": 1, "fire_hits": 4, "fire_damage": 40000,
                                 "fire_debuffs": 4, "fire_max_stack": 3}
    assert p["boss_casts"] == 4 and p["comb_casts"] == [16] and p["meteor_casts"] == [20]
    assert p["breath_casts"] == [12] and p["boss_target"] == [9, 9]
    assert p["deaths"] == [[40.5, "7", 75884, 3171.0, 530.0, [75884]]]
    assert p["tracks"]["7"] == [[0, 3170.0, 530.0, 100], [1, 3171.0, 530.0, 90]]


def test_extract_halion_writes_its_own_files(tmp_path):
    mind = tmp_path / "mind.db"
    make_halion_db(mind)
    log = tmp_path / "log.txt"
    log.write_text(HALION_LOG, encoding="utf-8")
    out = D.extract(tmp_path / "out", mind_db=mind, log_path=log, arena="halion")
    assert set(out) == {"pulls", "log"}
    assert (tmp_path / "out" / "halion_pulls.json").exists() and (tmp_path / "out" / "log_halion.json").exists()
    assert not (tmp_path / "out" / "pulls.json").exists()


def test_extract_writes_into_the_data_dir(tmp_path):
    mind = tmp_path / "mind.db"
    make_mind_db(mind)
    move = tmp_path / "move.db"
    sqlite3.connect(move).execute("CREATE TABLE sample (t INTEGER)").connection.commit()
    out = D.extract(tmp_path / "out", mind_db=mind, move_db=move)
    assert set(out) == {"pulls", "tap"}
    assert (tmp_path / "out" / "pulls.json").exists() and (tmp_path / "out" / "move.db").exists()
