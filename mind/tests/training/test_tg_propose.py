"""Playbook diff proposals from one raid: synthetic evidence only, no live data."""
from datetime import datetime
import hashlib
import json
import sqlite3

import pytest

from leeroy_mind import raidplay
from leeroy_mind.training import cli, propose as P
from training.test_tg_hurt import save
from training.test_debrief import START, raid

DND = 71001      # Lady Deathwhisper's Death and Decay, 10-man
MECH = "icc.deathwhisper.death_and_decay"
BOSS = "0xF130008FF7000017"


def stamp(at):
    return datetime.fromtimestamp(at).strftime("%m/%d %H:%M:%S.") + f"{int(at * 1000) % 1000:03d}"


def line(at, rest):
    return f"{stamp(at)}  {rest}\n"


def pguid(n):
    return f"0x{n:016X}"


def aura(at, guid, spell, applied=True):
    kind = "SPELL_AURA_APPLIED" if applied else "SPELL_AURA_REMOVED"
    return line(at, f'{kind},{BOSS},"Lady Deathwhisper",0x8000a48,{pguid(guid)},"A",0x514,{spell},"Death and Decay",0x20,DEBUFF')


def tick(at, guid, spell, amount=1000):
    return line(at, f'SPELL_PERIODIC_DAMAGE,{BOSS},"Lady Deathwhisper",0x8000a48,{pguid(guid)},"A",0x514,{spell},"Death and Decay",0x20,{amount},0,32,0,0,0,nil,nil,nil')


def pull(**kw):
    return dict(id="p1", map=631, boss_id=1, difficulty=0, outcome="wiped", start_ms=int((START + 10) * 1000),
                end_ms=int((START + 130) * 1000), complete=1) | kw


def db(roles):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE tg_member(pull TEXT,guid INT,role TEXT)")
    conn.execute("CREATE TABLE tg_death(pull TEXT)")
    conn.execute("CREATE TABLE tg_track(pull TEXT,who INT,entry INT,data TEXT)")
    conn.executemany("INSERT INTO tg_member VALUES('p1',?,?)", roles.items())
    return conn


def write_log(path, episodes, *, spell=DND):
    """episodes: (guid, seconds into the pull, seconds inside)."""
    rows = []
    for guid, at, inside in episodes:
        t = START + 10 + at
        rows += [aura(t, guid, spell), tick(t + 0.05, guid, spell), aura(t + inside, guid, spell, False)]
    path.write_text("".join(sorted(rows)), encoding="utf-8")


def cluster(conn, tmp_path, episodes, **kw):
    log = tmp_path / "log.txt"
    write_log(log, episodes)
    p = pull()
    maps = P.spell_maps([p])
    return P.attribute(conn, dict(started=START, raid_key="icc"), [p], maps=maps, log=log, year=datetime.fromtimestamp(START).year), p


ROLES = {n: ("melee" if n % 2 else "healer") for n in range(101, 113)}


def test_episodes_by_role_and_the_stayed_rule_propose_a_bounded_radius(tmp_path):
    conn = db(ROLES)
    attr, _ = cluster(conn, tmp_path, [(101 + i, 5, 1.6 if i % 2 == 0 else 1.2) for i in range(12)])
    [c] = attr["clusters"]
    f = P.decide(c)
    assert (f["episodes"], f["members"], f["median_s"], f["basis"]) == (12, 12, 1.4, "aura")
    assert f["roles"]["melee"]["n"] == 6 and f["roles"]["healer"]["n"] == 6
    assert f["lever"] == dict(key="radius", old=8, new=9)


def test_a_small_cluster_or_quick_exits_change_nothing(tmp_path):
    conn = db(ROLES)
    attr, _ = cluster(conn, tmp_path, [(101 + i, 5, 1.6) for i in range(6)])
    assert P.decide(attr["clusters"][0])["reason"].startswith("below_min_n")
    attr, _ = cluster(conn, tmp_path, [(101 + i, 5, 0.4) for i in range(12)])
    assert P.decide(attr["clusters"][0])["reason"].startswith("left_in_time")


def test_the_owner_is_never_counted(tmp_path):
    conn = db(ROLES)
    attr, _ = cluster(conn, tmp_path, [(101 + i, 5, 2.0) for i in range(11)])
    attr2 = P.attribute(conn, dict(started=START), [pull()], maps=P.spell_maps([pull()]), log=tmp_path / "log.txt",
                        owner=101, year=datetime.fromtimestamp(START).year)
    assert len(attr["clusters"][0]["episodes"]) == 11 and len(attr2["clusters"][0]["episodes"]) == 10


def test_damage_ticks_stand_in_when_no_aura_is_logged(tmp_path):
    conn = db(ROLES)
    log = tmp_path / "log.txt"
    log.write_text("".join(tick(START + 15 + s, 101, DND) for s in (0, 1, 2)), encoding="utf-8")
    attr = P.attribute(conn, dict(started=START), [pull()], maps=P.spell_maps([pull()]), log=log,
                       year=datetime.fromtimestamp(START).year)
    [c] = attr["clusters"]
    assert c["basis"] == "damage_span" and c["episodes"] == [2.0] and c["hits"] == 3


def test_stock_handled_and_unactionable_mechanics_are_not_levers():
    run_out = raidplay.mechanic("icc.sindragosa.blistering_cold")
    c = dict(id=run_out.id, name="x", kind=run_out.kind, handled_by=run_out.handled_by, boss="b", boss_id=11, map=631,
             difficulty=1, casts=1, hits=50, damage=1, episodes=[3.0] * 30, members=set(range(30)),
             by_role={"healer": [3.0] * 30}, deaths=0, basis="aura")
    assert P.decide(c)["reason"].startswith("stock_playerbots")
    c |= dict(id="icc.lichking.infest", kind="raid_cooldowns", handled_by="none")
    assert P.decide(c)["reason"].startswith("no_responder_lever")


def test_killing_blow_and_unmapped_deaths(tmp_path):
    conn = db(ROLES)
    log = tmp_path / "log.txt"
    t = START + 40
    log.write_text(tick(t, 101, DND, 9000) + line(t + 0.5, f"UNIT_DIED,0x0000000000000000,nil,0x80000000,{pguid(101)},\"A\",0x514")
                   + line(t + 1, f'SWING_DAMAGE,{BOSS},"B",0x1,{pguid(102)},"A",0x514,500,0,1,0,0,0,nil,nil,nil')
                   + line(t + 1.2, f"UNIT_DIED,0x0000000000000000,nil,0x80000000,{pguid(102)},\"A\",0x514"), encoding="utf-8")
    attr = P.attribute(conn, dict(started=START), [pull()], maps=P.spell_maps([pull()]), log=log,
                       year=datetime.fromtimestamp(START).year)
    assert attr["deaths"] == {(1, MECH, "melee"): 1, (1, "melee_or_unmapped", "healer"): 1}


def test_pile_ons_need_three_distinct_kickers_within_1_5_s():
    enemy = [(10.0, "0xF1300001", 72008)]
    e = dict(enemy=enemy, kicks=[(10.5, 1, "0xF1300001", False), (10.7, 2, "0xF1300001", False),
                                 (11.0, 3, "0xF1300001", True), (20.0, 1, "0xF1300001", False),
                                 (20.2, 1, "0xF1300001", False)])
    assert P.pile_ons(e) == [dict(spell=72008, kickers=3, landed=True)]


def test_run_out_seconds_by_role_from_tracks(tmp_path):
    conn = db({101: "healer", 102: "melee"})
    boss = dict(at_s=[1, 2, 3, 4, 5], xs=[0] * 5, ys=[0] * 5)
    near = lambda *x: dict(at_s=[1, 2, 3, 4, 5], xs=list(x), ys=[0] * 5)
    for who, track in ((0, boss), (101, near(100, 100, 100, 300, 300)), (102, near(100, 300, 300, 300, 300))):
        conn.execute("INSERT INTO tg_track VALUES('p1',?,0,?)", (who, json.dumps(track)))
    casts = {"p1": {("0xF1300001", 70117, START + 10 + 1.0)}}
    mech = raidplay.mechanic("icc.sindragosa.blistering_cold")
    p = pull(boss_id=11, difficulty=1)
    [out] = P.run_outs(conn, [p], {"p1": {70117: mech}}, casts, {"p1": {101: "healer", 102: "melee"}}, None)
    assert out["radius"] == 25 and out["roles"]["healer"]["median_s"] == 3.0 and out["roles"]["melee"]["median_s"] == 1.0


def test_edit_playbook_makes_a_per_difficulty_table_and_validates():
    texts = P.playbook_texts()
    f = dict(id=MECH, difficulty="25", lever=dict(key="radius", old=8, new=9))
    diff, edits, notes = P.build_proposal({}, [f], texts)
    assert edits == [dict(id=MECH, file="icc.toml", key="radius", old=8, new=9, difficulty="25")] and not notes
    assert '+radius = { "10" = 8, "25" = 9, "10h" = 8, "25h" = 8 }' in diff and diff.count("\n+") == 2
    assert diff.count("\n-radius = 8") == 1
    new = P.edit_playbook(texts["icc.toml"], MECH, dict(key="radius", new=10), ("10", "25", "10h", "25h"), "25")
    again = P.edit_playbook(new, MECH, dict(key="radius", new=11), ("10", "25", "10h", "25h"), "25")
    assert '"25" = 11' in again
    with pytest.raises(ValueError):
        P.edit_playbook(texts["icc.toml"], "icc.nope.nope", dict(key="radius", new=1), ("25",), "25")


def test_respond_roles_edit_adds_one_role():
    text = 'id = "a.b"\nrespond_roles = ["tank", "melee"]\n[[x]]\n'
    out = P.edit_playbook(text, "a.b", dict(key="respond_roles", add="healer"), (), "25")
    assert 'respond_roles = ["tank", "healer", "melee"]' in out


def test_find_combat_log_matches_the_raid_date(tmp_path):
    folder = tmp_path / "telemetry" / "combatlogs"
    folder.mkdir(parents=True)
    day = datetime.fromtimestamp(START).strftime("%Y-%m-%d")
    (folder / f"{day}-icc10.txt").write_text("x")
    (folder / "2000-01-01-icc10.txt").write_text("x")
    assert P.find_combat_log(tmp_path, dict(started=START, raid_key="icc", size=10)).name == f"{day}-icc10.txt"
    assert P.find_combat_log(tmp_path, dict(started=START - 90 * 86400, raid_key="icc", size=10)) is None


def test_cli_propose_writes_files_and_leaves_the_database_alone(fake, tmp_path, capsys, monkeypatch):
    raid(fake.conn, 1, START, START + 600, offline=0)
    save(fake, "p1", boss=1, start=int((START + 10) * 1000), members=tuple((100 + i, "melee" if i % 2 else "healer", ()) for i in range(1, 13)))
    fake.conn.execute("UPDATE tg_pull SET raid_id=1")
    fake.conn.commit()
    folder = tmp_path / "telemetry" / "combatlogs"
    folder.mkdir(parents=True)
    write_log(folder / f"{datetime.fromtimestamp(START).strftime('%Y-%m-%d')}-icc10.txt",
              [(101 + i, 5, 1.5) for i in range(12)])
    (tmp_path / "native").mkdir()
    before = hashlib.sha256((tmp_path / "mind.db").read_bytes()).digest()
    assert cli.training_main(["debrief", "--propose", "--raid", "1", "--data-dir", str(tmp_path),
                              "--native-log-dir", str(tmp_path / "native")]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["proposals"] == 1 and result["edits"][0]["id"] == MECH and result["combat_log"].endswith("icc10.txt")
    folder = tmp_path / "raidplay" / "proposals"
    day = datetime.fromtimestamp(START).strftime("%Y-%m-%d")
    assert "+radius = " in (folder / f"{day}-raid-1.diff").read_text()
    md = (folder / f"{day}-raid-1.md").read_text()
    assert "Never applied automatically" in md and "12 episodes" in md
    assert hashlib.sha256((tmp_path / "mind.db").read_bytes()).digest() == before
    assert cli.training_main(["debrief", "--propose", "--raid", "1", "--min-episodes", "50",
                              "--data-dir", str(tmp_path), "--native-log-dir", str(tmp_path / "native")]) == 0
    assert json.loads(capsys.readouterr().out)["proposals"] == 0
