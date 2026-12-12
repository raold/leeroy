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
    assert c["eps"] == [] and c["hits"] == 1       # counted as a hit, never as time inside


def test_a_dots_periodic_ticks_never_span_time_inside_but_direct_hits_do(tmp_path):
    log = tmp_path / "log.txt"
    direct = lambda at: line(at, f'SPELL_DAMAGE,{BOSS},"B",0x1,{pguid(101)},"A",0x514,{DND},"Death and Decay",0x20,500,0,32,0,0,0,nil,nil,nil')
    log.write_text("".join(tick(START + 15 + s, 101, DND) for s in range(6)), encoding="utf-8")
    kw = dict(maps=P.spell_maps([pull()]), log=log, year=YEAR)
    off = P.attribute(db(ROLES), dict(started=START), [pull()], book=Book({DND: (8.0, False)}), **kw)
    assert off["clusters"][0]["eps"] == [] and off["clusters"][0]["hits"] == 6
    on = P.attribute(db(ROLES), dict(started=START), [pull()], book=BOOK, **kw)    # an area aura's ticks may span
    assert on["clusters"][0]["eps"][0][2] == 5.0
    log.write_text("".join(direct(START + 15 + s) for s in (0, 1, 2)), encoding="utf-8")
    hit = P.attribute(db(ROLES), dict(started=START), [pull()], book=Book({DND: (8.0, False)}), **kw)
    assert hit["clusters"][0]["eps"][0][2] == 2.0


def test_several_cast_ids_of_one_mechanic_are_one_cast():
    p = lambda at, spell: ("p1", BOSS, spell, at)
    assert len(P._merge_casts({p(10.0, 1), p(10.3, 2), p(10.6, 1)})) == 1
    assert len(P._merge_casts({p(10.0, 1), p(10.3, 2), p(30.0, 1)})) == 2
    assert len(P._merge_casts({p(10.0, 1), ("p2", BOSS, 1, 10.1)})) == 2


def test_a_radius_lever_kind_reason_is_separate_from_no_responder():
    spread = next(m for m in raidplay.load().mechanics() if m.kind in ("spread", "stack") and m.responder_roles()
                  and m.handled_by != "playerbots")
    d = next(i for i, k in enumerate(raidplay.DIFFICULTY_KEYS) if k in spread.only)
    f = P.decide(mk(spread.id, difficulty=d), book=BOOK)
    assert f["lever"] is None and f["reason"].startswith("no_radius_lever_for_kind")
    f = P.decide(mk("icc.lichking.infest", difficulty=1), book=BOOK)
    assert f["reason"].startswith("no_responder_lever")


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
    casts = {"p1": {("0xF1300001", 70117, START + 10 + 1.0, False)}}
    mech = raidplay.mechanic("icc.sindragosa.blistering_cold")
    p = pull(boss_id=11, difficulty=1)
    [out] = P.run_outs(conn, [p], {"p1": {70117: mech}}, casts, {"p1": {101: "healer", 102: "melee"}}, None)
    assert out["radius"] == 25 and out["roles"]["healer"]["median_s"] == 3.0 and out["roles"]["melee"]["median_s"] == 1.0
    targeted = {"p1": {("0xF1300001", 70117, START + 10 + 1.0, True)}}      # a debuff on a player is not boss-centred
    assert P.run_outs(conn, [p], {"p1": {70117: mech}}, targeted, {"p1": {101: "healer", 102: "melee"}}, None) == []


def test_run_out_wording_follows_handled_by_and_never_claims_playerbots_falsely():
    rep = dict(findings=[], deaths={}, tg_deaths={}, pile_ons=[], coverage=dict(pulls=1, pulls_with_log=1, log_events=1, tg_hits=0, tg_deaths=0),
               run_outs=[dict(id="x", name="N", boss="B", radius=25.0, handled_by=h, casts=1, roles={}) for h in ("playerbots", "partial", "none")])
    md = P.render(dict(raid_id=1, raid_key="icc", size=25), rep)
    assert md.count("Stock playerbots handles it") == 1 and "covers only part" in md and "does nothing here" in md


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


def test_combat_log_reader_is_bounded_and_noted(tmp_path):
    log = tmp_path / "log.txt"
    write_log(log, [(101 + i, 5, 1.0) for i in range(6)])
    for kw, key in ((dict(byte_limit=200), "read_budget"), (dict(event_limit=3), "read_budget")):
        issues = P.Counter()
        P.read_log(log, [pull()], P.spell_maps([pull()]), YEAR, area=BOOK.geometry and (lambda s: True), issues=issues, **kw)
        assert issues[key] == 1
    issues = P.Counter()
    P.read_log(log, [pull()], P.spell_maps([pull()]), YEAR, deadline=0.0, issues=issues)
    assert issues["read_budget"] in (0, 1)       # the deadline is checked every 4096 lines
    huge = tmp_path / "huge.txt"
    huge.write_text("x" * (P.MAX_LINE + 50) + "\n" + aura(START + 12, 101, DND), encoding="utf-8")
    issues = P.Counter()
    ev, seen = P.read_log(huge, [pull()], P.spell_maps([pull()]), YEAR, issues=issues)
    assert issues["oversized_line"] == 1 and seen == 1


def test_combat_log_path_must_be_a_plain_bounded_file(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("x")
    assert P.check_log_path(f) == f
    with pytest.raises(ValueError, match="not a file"):
        P.check_log_path(tmp_path)
    monkeypatch.setattr(P, "_linked", lambda path: True)
    with pytest.raises(ValueError, match="link or junction"):
        P.check_log_path(f)
    monkeypatch.undo()
    monkeypatch.setattr(P, "LOG_MAX_BYTES", 0)
    with pytest.raises(ValueError, match="MiB"):
        P.check_log_path(f)


def test_cli_validates_propose_flags(fake, tmp_path, capsys):
    base = ["debrief", "--data-dir", str(tmp_path)]
    for bad in (base + ["--propose", "--min-casts", "0"], base + ["--min-members", "3"],
                base + ["--propose", "--combat-log", str(tmp_path / "missing.txt")]):
        with pytest.raises(SystemExit) as exit_:
            cli.training_main(bad)
        assert exit_.value.code == 2
    err = capsys.readouterr().err
    assert "must be 1 or more" in err and "only work with --propose" in err and "--combat-log: combat log is not a file" in err


def test_a_rerun_says_which_proposal_files_it_overwrote(fake, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "_spell_book", lambda root: BOOK)
    raid(fake.conn, 1, START, START + 600, offline=0)
    save(fake, "p1", boss=1, start=int((START + 10) * 1000), members=((101, "melee", ((DND, 900, 3),)),))
    fake.conn.execute("UPDATE tg_pull SET raid_id=1")
    fake.conn.commit()
    (tmp_path / "native").mkdir()
    args = ["debrief", "--propose", "--raid", "1", "--data-dir", str(tmp_path), "--native-log-dir", str(tmp_path / "native")]
    assert cli.training_main(args) == 0
    assert json.loads(capsys.readouterr().out)["overwrote"] == []
    assert cli.training_main(args) == 0
    assert json.loads(capsys.readouterr().out)["overwrote"][0].endswith("-raid-1.md")


def test_unpadded_months_and_days_parse():
    assert P._stamp("1/2", "20:00:00.000", 2027, None) == datetime(2027, 1, 2, 20, 0, 0).timestamp()
    assert P._stamp("12/12", "9:05:07.250", 2026, None) == datetime(2026, 12, 12, 9, 5, 7, 250000).timestamp()
    p = pull()
    assert P._stamp("12/12", "10:18:44.622", 2026, None) == datetime(2026, 12, 12, 10, 18, 44, 622000).timestamp()
    assert p["map"] == 631


def test_open_auras_stop_at_the_last_time_read_when_a_budget_ends_the_read(tmp_path):
    log = tmp_path / "log.txt"
    t = START + 20
    log.write_text(aura(t, 101, DND) + tick(t + 0.5, 101, DND) + tick(t + 0.6, 102, DND)
                   + aura(t + 90, 101, DND, False), encoding="utf-8")
    issues = P.Counter()
    ev, _ = P.read_log(log, [pull()], P.spell_maps([pull()]), YEAR, area=lambda s: True, issues=issues, event_limit=3)
    [(guid, spell, began, ended, cut)] = ev["p1"]["episodes"]
    assert issues["read_budget"] == 1 and cut and ended - began < 1.0     # not the 120 s to the pull's end
    ev, _ = P.read_log(log, [pull()], P.spell_maps([pull()]), YEAR, area=lambda s: True, issues=P.Counter())
    assert ev["p1"]["episodes"][0][3] - ev["p1"]["episodes"][0][2] == 90.0
    attr = P.attribute(db(ROLES), dict(started=START), [pull()], maps=P.spell_maps([pull()]), log=log, year=YEAR,
                       book=BOOK, deadline=0.0)
    assert all(e[3] in ("aura", "aura_censored", "damage_span") for c in attr["clusters"] for e in c["eps"])


def test_a_stored_failure_goes_to_one_mechanic_once():
    conn = db({101: "tank"})
    p = dict(id="p1", map=603, boss_id=4, difficulty=1, outcome="wiped", start_ms=0, end_ms=1000, complete=1)
    tg = [dict(map=603, boss_id=4, difficulty=1, pulls=1, hits=[], deaths=[],
               failures=[dict(guid=101, kind="avoid", key="Overload", count=1)])]
    attr = P.attribute(conn, dict(started=START), [p], maps=P.spell_maps([p]), tg=tg)
    assert {c["id"]: c["failed"] for c in attr["clusters"]} == {"uld.iron_council.overload": 1}


def test_a_pile_on_window_is_bounded_by_its_first_kick():
    unit = "0xF1300001"
    chain = dict(enemy=[], kicks=[(0.5, 1, unit, False), (1.9, 2, unit, False), (3.3, 3, unit, False)])
    assert P.pile_ons(chain) == []                      # each gap is under 1.5 s, but no window holds all three
    split = dict(enemy=[(0.0, unit, 7), (1.0, unit, 8)],
                 kicks=[(0.5, 1, unit, False), (0.7, 2, unit, False), (1.1, 3, unit, False)])
    assert P.pile_ons(split) == []                      # the third kick belongs to the next cast
    inside = dict(enemy=[(0.0, unit, 7)], kicks=[(0.5, 1, unit, False), (1.0, 2, unit, False), (1.9, 3, unit, True)])
    assert P.pile_ons(inside) == [dict(spell=7, kickers=3, landed=True)]


def test_a_role_that_never_leaves_the_run_out_radius_is_reported():
    conn = db({101: "healer", 102: "melee"})
    boss = dict(at_s=[1, 2, 3, 4, 5], xs=[0] * 5, ys=[0] * 5)
    track = lambda *x: dict(at_s=[1, 2, 3, 4, 5], xs=list(x), ys=[0] * 5)
    for who, t in ((0, boss), (101, track(100, 100, 100, 100, 100)), (102, track(100, 300, 300, 300, 300))):
        conn.execute("INSERT INTO tg_track VALUES('p1',?,0,?)", (who, json.dumps(t)))
    mech = raidplay.mechanic("icc.sindragosa.blistering_cold")
    p = pull(boss_id=11, difficulty=1)
    casts = {"p1": {("0xF1300001", 70117, START + 10 + 1.0, False)}}
    [out] = P.run_outs(conn, [p], {"p1": {70117: mech}}, casts, {"p1": {101: "healer", 102: "melee"}}, None)
    assert out["roles"]["healer"] == dict(n=0, median_s=None, not_left=1)
    assert out["roles"]["melee"]["n"] == 1
    md = P.render(dict(raid_id=1, raid_key="icc", size=25), dict(
        findings=[], deaths={}, tg_deaths={}, pile_ons=[], run_outs=[dict(out, handled_by="playerbots")],
        coverage=dict(pulls=1, pulls_with_log=1, log_events=1, tg_hits=0, tg_deaths=0)))
    assert "healer never left" in md
