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


class Book:
    """The spell book's geometry only: (effect radius, area aura)."""
    def __init__(self, table):
        self.table = table

    def geometry(self, spell):
        return self.table.get(spell)


BOOK = Book({DND: (8.0, True), 72108: (8.0, True)})
YEAR = datetime.fromtimestamp(START).year


def cluster(conn, tmp_path, episodes, book=BOOK, **kw):
    log = tmp_path / "log.txt"
    write_log(log, episodes)
    p = pull()
    return P.attribute(conn, dict(started=START, raid_key="icc"), [p], maps=P.spell_maps([p]), log=log, year=YEAR,
                       book=book, **kw), p


ROLES = {n: ("melee" if n % 2 else "healer") for n in range(101, 113)}


def mk(mech=MECH, *, n=12, members=12, casts=3, pulls=2, secs=1.4, role="melee", difficulty=0, **kw):
    """A cluster as attribute builds it, for decide."""
    m = raidplay.mechanic(mech)
    return dict(id=mech, name=m.name, kind=m.kind, handled_by=m.handled_by, boss="b", boss_id=1, map=631,
                difficulty=difficulty, casts={(f"p{i % pulls}", i) for i in range(casts)},
                cast_pulls={f"p{i}" for i in range(min(pulls, casts))}, hits=n, damage=1, tg_hits=0, tg_members=set(),
                tg_deaths=0, failed=0, deaths=0, re_entries=0, ep_basis={"aura": n},
                eps=[(100 + i % members, role, secs, "aura") for i in range(n)]) | kw


def test_episodes_by_role_come_from_area_auras(tmp_path):
    attr, _ = cluster(db(ROLES), tmp_path, [(101 + i, 5, 1.6 if i % 2 == 0 else 1.2) for i in range(12)])
    [c] = attr["clusters"]
    f = P.decide(c, book=BOOK)
    assert (f["episodes"], f["members"], f["median_s"], f["basis"]) == (12, 12, 1.4, {"aura": 12})
    assert f["roles"]["melee"]["n"] == 6 and f["roles"]["healer"]["n"] == 6 and f["casts"] == 0
    assert f["lever"] is None      # no casts in the synthetic log: the cast gate holds


def test_a_radius_is_widened_only_below_the_spell_radius_and_never_past_it():
    book = Book({DND: (10.0, True)})
    f = P.decide(mk(), book=book)
    assert f["lever"] == dict(key="radius", old=8, new=9, spell_radius=10.0)
    f = P.decide(mk(), book=Book({DND: (8.5, True)}))
    assert f["lever"]["new"] == 8.5          # the cap is the spell's radius, not a multiple of the stored one


def test_a_stored_radius_that_covers_the_spell_is_exit_latency_with_the_evidence_needed():
    f = P.decide(mk(), book=BOOK)
    assert f["lever"] is None and f["reason"].startswith("exit_latency")
    assert any("distance from the zone centre" in x for x in f["evidence_needed"])
    assert P.decide(mk(), book=None)["reason"].startswith("spell_radius_unknown")
    assert P.decide(mk(), book=Book({DND: (9.0, True)}))["lever"]["new"] == 9


def test_min_casts_and_pulls_gate_a_lever():
    book = Book({DND: (10.0, True)})
    f = P.decide(mk(casts=2), book=book)
    assert f["lever"] is None and f["reason"].startswith("below_min_n") and "at least 3 casts" in f["evidence_needed"][0]
    assert P.decide(mk(casts=3, pulls=1), book=book)["lever"] is None
    assert P.decide(mk(casts=2), book=book, min_casts=2)["lever"]["new"] == 9
    assert P.decide(mk(n=6, members=6), book=book)["reason"].startswith("below_min_n")


def test_a_cast_radius_or_cone_mechanic_gets_no_radius_diff():
    slime = "toc.beasts.slime_pool"
    c = mk(slime, difficulty=1)
    f = P.decide(c, book=BOOK)
    assert f["lever"] is None and f["reason"].startswith("no_lever_for_area") and "cast_radius" in f["reason"]


def test_a_debuff_aura_is_not_time_inside(tmp_path):
    attr, _ = cluster(db(ROLES), tmp_path, [(101, 5, 15.0)], book=Book({DND: (8.0, False)}))
    [c] = attr["clusters"]
    assert dict(c["ep_basis"]) == {"damage_span": 1} and c["eps"][0][2] == 0.0
    attr, _ = cluster(db(ROLES), tmp_path, [(101, 5, 15.0)], book=None)
    assert dict(attr["clusters"][0]["ep_basis"]) == {"damage_span": 1}


def test_respond_roles_needs_the_roles_own_time_inside_and_members():
    overload = "uld.iron_council.overload"
    f = P.decide(mk(overload, role="melee", secs=0.5, difficulty=1), book=None)
    assert f["lever"] is None
    f = P.decide(mk(overload, role="melee", secs=1.5, difficulty=1), book=None)
    assert f["lever"] == dict(key="respond_roles", add="melee")
    assert P.decide(mk(overload, role="melee", secs=1.5, members=3, n=12, difficulty=1), book=None)["lever"] is None
    assert P.decide(mk(overload, role="melee", secs=1.5, casts=1, difficulty=1), book=None)["lever"] is None


def test_attribution_works_from_stored_evidence_without_a_combat_log():
    conn = db(ROLES)
    tg = [dict(map=631, boss_id=1, difficulty=0, pulls=1,
               hits=[dict(guid=101, spell=DND, hits=3, requested=900), dict(guid=102, spell=DND, hits=2, requested=600)],
               deaths=[dict(guid=101, spell=DND, count=1)], failures=[dict(guid=101, kind="avoid", key="Death and Decay", count=2)])]
    attr = P.attribute(conn, dict(started=START), [pull()], maps=P.spell_maps([pull()]), tg=tg)
    [c] = attr["clusters"]
    assert (c["tg_hits"], c["tg_damage"], len(c["tg_members"]), c["tg_deaths"], c["failed"]) == (5, 1500, 2, 1, 2)
    assert attr["tg_deaths"] == {(1, MECH, "melee"): 1} and attr["coverage"]["tg_hits"] == 5
    f = P.decide(c, book=BOOK)
    assert f["tg_hits"] == 5 and f["lever"] is None and f["reason"].startswith("no_time_inside")


def test_the_owner_is_never_counted(tmp_path):
    conn = db(ROLES)
    log = tmp_path / "log.txt"
    write_log(log, [(101 + i, 5, 2.0) for i in range(11)])
    kw = dict(maps=P.spell_maps([pull()]), log=log, year=YEAR, book=BOOK)
    both = P.attribute(conn, dict(started=START), [pull()], **kw)["clusters"][0]["eps"]
    none = P.attribute(conn, dict(started=START), [pull()], owner=101, **kw)["clusters"][0]["eps"]
    assert (len(both), len(none)) == (11, 10)


def test_damage_ticks_stand_in_when_no_aura_is_logged(tmp_path):
    log = tmp_path / "log.txt"
    log.write_text("".join(tick(START + 15 + s, 101, DND) for s in (0, 1, 2)), encoding="utf-8")
    attr = P.attribute(db(ROLES), dict(started=START), [pull()], maps=P.spell_maps([pull()]), log=log, year=YEAR, book=BOOK)
    [c] = attr["clusters"]
    assert dict(c["ep_basis"]) == {"damage_span": 1} and c["eps"][0][2] == 2.0 and c["hits"] == 3


def test_killing_blow_and_unmapped_deaths(tmp_path):
    conn = db(ROLES)
    log = tmp_path / "log.txt"
    t = START + 40
    log.write_text(tick(t, 101, DND, 9000) + line(t + 0.5, f"UNIT_DIED,0x0000000000000000,nil,0x80000000,{pguid(101)},\"A\",0x514")
                   + line(t + 1, f'SWING_DAMAGE,{BOSS},"B",0x1,{pguid(102)},"A",0x514,500,0,1,0,0,0,nil,nil,nil')
                   + line(t + 1.2, f"UNIT_DIED,0x0000000000000000,nil,0x80000000,{pguid(102)},\"A\",0x514"), encoding="utf-8")
    attr = P.attribute(conn, dict(started=START), [pull()], maps=P.spell_maps([pull()]), log=log,
                       year=YEAR, book=BOOK)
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


def test_cli_propose_uses_stored_evidence_and_removes_a_stale_diff(fake, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "_spell_book", lambda root: BOOK)
    raid(fake.conn, 1, START, START + 600, offline=0)
    save(fake, "p1", boss=1, start=int((START + 10) * 1000),
         members=tuple((100 + i, "melee" if i % 2 else "healer", ((DND, 900, 3),)) for i in range(1, 13)))
    fake.conn.execute("UPDATE tg_pull SET raid_id=1")
    fake.conn.commit()
    (tmp_path / "native").mkdir()
    day = datetime.fromtimestamp(START).strftime("%Y-%m-%d")
    folder = tmp_path / "raidplay" / "proposals"
    folder.mkdir(parents=True)
    (folder / f"{day}-raid-1.diff").write_text("stale")
    before = hashlib.sha256((tmp_path / "mind.db").read_bytes()).digest()
    args = ["debrief", "--propose", "--raid", "1", "--data-dir", str(tmp_path), "--native-log-dir", str(tmp_path / "native")]
    assert cli.training_main(args + ["--min-casts", "1"]) == 0
    result = json.loads(capsys.readouterr().out)
    [f] = [f for f in result["findings"] if f["id"] == MECH]
    assert result["proposals"] == 0 and f["tg_hits"] == 36 and f["tg_members"] == 12 and result["combat_log"] is None
    assert "at least 1 casts" in f["evidence_needed"][0]
    assert not (folder / f"{day}-raid-1.diff").exists()
    md = (folder / f"{day}-raid-1.md").read_text()
    assert "Never applied automatically" in md and "36 stored hits" in md
    assert hashlib.sha256((tmp_path / "mind.db").read_bytes()).digest() == before
