import dataclasses
import json
import logging
import sqlite3
from types import SimpleNamespace

import pytest

from conftest import make_persona, seed_test_cast, unit
from leeroy_mind.awareness import Card, CardContext, CardSources, ContextItem, Part, card
from leeroy_mind.awareness.card import PRIORITY
from leeroy_mind.bodies import ALL
from leeroy_mind.claims.store import add, supersede
from leeroy_mind.culture.wowcal import BOOT_KEY
from leeroy_mind.personas.io import save_persona
from leeroy_mind.protocol import (Achievement, BgJoin, BgRow, BgScore, BgUpdate, Boss, Chat, Death, Group,
                                  Hello, Login, Logout, LootWon, Member, TextEmote, Zone)
from leeroy_mind.storage.rows import pack_vec
from leeroy_mind.talk import awareness as live
from leeroy_mind.talk.pipeline import TurnMeta
from leeroy_mind.text import estimate_tokens
from guards.test_live import rig, source, turn as live_turn  # noqa: F401 (rig: a fixture)


def section(result, key):
    return "\n".join(
        line for part in result.parts if part.key == key for line in part.lines)


def say(store, who, text, *, channel="guild", to=0):
    return store.insert_chat_line(Chat(0, channel, who, f"Member{who}", to, text, 631, 210),
                                  session_id=None, origin="mind" if who != 1 else "human")


def claim(store, text, *, guid=101, source="chat", source_line=None, embedding=None, kind="opinion", **kw):
    return add(store, guid, kind=kind, subject="invented boss", text=text, polarity=1,
               source=source, source_line=source_line, embedding=embedding or pack_vec(unit(0)), **kw)


@pytest.fixture
def populated(store, clock):
    seed_test_cast(store)
    now = clock.now()
    store.set_meta("human_guid", "1")
    with store.transaction():
        store.conn.execute("UPDATE cast_member SET online=1,map=631,zone=210,updated=?", (now,))
        store.conn.execute("INSERT INTO guild_raid VALUES (7,?,NULL,'icc',10,0,0,101,101,102,3,2,NULL)", (now-100,))
        store.conn.executemany("INSERT INTO guild_attendance VALUES (7,?,?)", [(101,"raided"),(102,"benched")])
        store.conn.executemany("INSERT INTO dkp_ledger(ts,guid,delta,reason) VALUES (?,?,?,'kill')",
                               [(now,101,20),(now,102,30),(now,103,10)])
        store.conn.execute("INSERT INTO realm_calendar(id,kind,creator,at,title,updated,event_id,state) "
                           "VALUES (1,'raid',102,?,'Invented raid night',?,77,'posted')", (now+86400,now))
        store.conn.executemany("INSERT INTO realm_rsvp VALUES (77,?,'signed_up',?)", [(101,now),(102,now)])
        store.conn.execute("INSERT INTO realm_bank(ts,dir,reason,guid,item_id,count,money) "
                           "VALUES (?,'in','supplies',102,123,4,0)", (now,))
    line = say(store, 101, "I like the invented boss")
    claim(store, "I like the invented boss", source_line=line)
    with store.transaction():
        store.conn.execute("INSERT INTO feud(a,b,started,cause,evidence) VALUES (101,102,?,?,?)",
                           (now,"UNRENDERED_CAUSE",json.dumps([f"chat:{line}"])))
    for ev in (Group(0,1,True,(1,101,102)), TextEmote(0,102,"wave",101),
               LootWon(0,101,123,"Invented boots","need"), Death(0,101,631,7),
               Boss(0,631,9,4,"Invented boss","killed",(101,102))):
        store.insert_game_event(ev, session_id=None)
    return store


def context(clock, **kw):
    return CardContext(now=clock.now(), **kw)


def test_all_parts_have_real_sources_and_no_generated_cause(populated, clock):
    result = card(populated, 101, context=context(clock, channel="guild", purpose="Raid planning"))
    # a game channel's name and purpose alone make no Conversation part (card hygiene, R1)
    assert tuple(p.key for p in result.parts) == tuple(k for k in PRIORITY
                                                       if k not in ('here', 'decisions', 'match', 'context'))
    thread = context(clock, channel="guild", purpose="Raid planning", thread=(ContextItem("THREAD_LINE"),))
    assert section(card(populated, 101, context=thread), "context") == (
        "Channel: guild\nPurpose: Raid planning\nThread: THREAD_LINE")
    game = section(result,"game")
    assert "online (last stored observation)" in game
    assert "zone: 210" in game and "instance: 9 (last encounter)" in game
    assert "area: unknown" in game and "Combat:" not in game  # an unknown state is never written
    assert "His raid: #1, #101, #102" in game
    assert "Emote wave" not in section(result,"recent")
    assert "Received item #123" in section(result,"recent") and "Died" in section(result,"recent")
    assert "Boss kill" in section(result,"recent")
    assert "3 kills, 2 wipes" in section(result,"raid")
    assert "Next raid" in section(result,"calendar") and "#102 signed_up" in section(result,"calendar")
    assert "DKP: 20; rank 2" in section(result,"standing") and "1 raided" in section(result,"standing")
    assert "Current balance: unknown" in section(result,"bank")
    assert "Feud #1 with #102: active" in section(result,"drama")
    assert "UNRENDERED_CAUSE" not in result.render(10000)


def test_model_calendar_and_bank_use_names_and_relative_times(populated,clock):
    source = CardSources(populated.conn,bank_snapshot={"money":123,"read_at":clock.now()-180})
    result = card(source,101,context=context(clock,channel="guild",names={1:"Owner",101:"Arkon",102:"Nessa"}))
    assert "in 1 day" in section(result,"calendar") and "Nessa signed_up" in section(result,"calendar")
    assert "observed 3 min ago" in section(result,"bank")
    assert "#" not in result.render(10000)


@pytest.mark.parametrize("channel",["discord:general","dm:101"])
def test_game_encounter_drama_is_not_a_discord_observation(populated,clock,channel):
    with populated.transaction():
        populated.conn.execute("INSERT INTO encounter(id,a,b,private) VALUES (50,101,102,0)")
        populated.conn.execute("UPDATE feud SET evidence='[\"encounter:50\"]'")
    result = card(populated,101,context=context(clock,channel=channel,to_guid=102,readers=(101,102)))
    assert not section(result,"drama")


@pytest.mark.parametrize("key", ["context","recent","claims","raid","calendar","standing","bank","drama"])
def test_parts_absent_without_rows(store, clock, key):
    result = card(store,101,context=context(clock))
    assert not section(result,key)


@pytest.mark.parametrize("table", ["cast_member","meta","persona_core","game_event","chat_line",
    "member_claim","member_claim_vec","guild_raid","realm_calendar","realm_rsvp","guild_attendance",
    "dkp_ledger","realm_bank","feud","realm_action"])
def test_older_database_missing_each_table_still_builds(populated, clock, table):
    # Copy ordinary tables and rows, excluding the specified source and vector
    # shadow tables. Foreign-key enforcement is intentionally off in this old db.
    source = sqlite3.connect(":memory:")
    try:
        for name, sql in populated.conn.execute("SELECT name,sql FROM sqlite_master WHERE type='table'"):
            if name != table and name in {"cast_member","meta","persona_core","game_event","chat_line",
                    "member_claim","guild_raid","realm_calendar","realm_rsvp","guild_attendance","dkp_ledger","realm_bank","feud","realm_action"}:
                source.execute(sql)
                rows = populated.conn.execute(f'SELECT * FROM "{name}"').fetchall()
                if rows:
                    source.executemany(f'INSERT INTO "{name}" VALUES ({",".join("?" for _ in rows[0])})', rows)
        result = card(source,101,context=context(clock))
        assert section(result,"game")
        if table not in {"realm_rsvp", "member_claim_vec"}:
            assert table in result.missing
        missing_parts = {"member_claim":{"claims"}, "chat_line":{"claims","drama"},
                         "guild_raid":{"raid"}, "realm_calendar":{"calendar"},
                         "realm_bank":{"bank"}, "feud":{"drama"}, "game_event":{"recent"}}
        for key in ("claims", "raid", "calendar", "standing", "bank", "drama", "recent"):
            assert bool(section(result,key)) is (key not in missing_parts.get(table,set()))
    finally:
        source.close()


def test_empty_and_partial_legacy_database_are_read_only(tmp_path, clock):
    path = tmp_path / "old.db"
    sqlite3.connect(path).close()
    before = path.read_bytes()
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    try:
        result = card(conn,101,context=context(clock))
        assert "unknown" in result.render() and len(result.parts)==1
        assert conn.execute("PRAGMA user_version").fetchone()[0]==0
    finally:
        conn.close()
    assert path.read_bytes()==before


@pytest.mark.parametrize("table", ["cast_member","meta","persona_core","game_event","chat_line",
    "member_claim","guild_raid","realm_calendar","guild_attendance","dkp_ledger","realm_bank","feud","realm_action"])
def test_old_table_without_current_columns_is_omitted(table,clock):
    conn=sqlite3.connect(":memory:")
    try:
        conn.execute(f'CREATE TABLE "{table}" (legacy_id INTEGER)')
        result=card(conn,101,context=context(clock,channel="whisper",to_guid=1))
        assert "unknown" in section(result,"game")
        assert table in result.missing or table=="chat_line"  # No owner metadata, so no whisper read.
    finally:
        conn.close()


def test_render_keeps_only_a_priority_prefix_and_counts_full_separators():
    result = Card(101,tuple(Part(k,k,("x"*31,)) for k in PRIORITY))
    for budget in range(0,300):
        text = result.render(budget)
        assert estimate_tokens(text)<=budget
        kept=[p for p in result.parts if p.render() in text]
        assert kept==list(result.parts[:len(kept)])
        assert text=="\n\n".join(p.render() for p in kept)
    assert result.render(0)=="" and result.render(1)==""


@pytest.mark.parametrize("budget", [-1,True,1.5,"10"])
def test_bad_budget_is_rejected(budget):
    with pytest.raises(ValueError,match="awareness_budget_invalid"):
        Card(101,()).render(budget)


def test_same_state_is_deterministic_without_committing_caller_work(populated,clock):
    trace=[]
    try:
        with pytest.raises(RuntimeError), populated.transaction():
            populated.conn.execute("INSERT INTO meta VALUES ('uncommitted-card-test','sentinel')")
            # traced from the caller's own uncommitted work on; the unit's opening COMMIT
            # (which ends any earlier read) is not the card's
            populated.conn.set_trace_callback(trace.append)
            first=card(populated,101,context=context(clock))
            assert first==card(populated,101,context=context(clock))
            assert first.render()==card(populated,101,context=context(clock)).render()
            assert not any(sql.startswith(("COMMIT","UPDATE","DELETE")) for sql in trace)
            raise RuntimeError("rollback")
        assert populated.get_meta("uncommitted-card-test") is None
    finally:
        populated.conn.set_trace_callback(None)


@pytest.mark.parametrize('server',[False,True])
def test_whispers_and_claims_stay_with_their_pair(populated,clock,server):
    say(populated,1,"OTHER_PAIR_SECRET",channel="whisper",to=102)
    say(populated,1,"OWN_PAIR_SECRET",channel="whisper",to=101)
    private=say(populated,101,"OWN_PRIVATE_CLAIM",channel="whisper",to=1)
    claim(populated,"OWN_PRIVATE_CLAIM",source_line=private)
    public=card(populated,101,context=context(clock,channel="guild",server=server)).render(10000)
    own=card(populated,101,context=context(clock,channel="whisper",to_guid=1,server=server)).render(10000)
    wrong=card(populated,101,context=context(clock,channel="whisper",to_guid=102,server=server)).render(10000)
    assert "SECRET" not in public and "PRIVATE_CLAIM" not in public
    assert "OWN_PAIR_SECRET" in own and "OWN_PRIVATE_CLAIM" in own
    assert "OTHER_PAIR_SECRET" not in own and "SECRET" not in wrong and "PRIVATE_CLAIM" not in wrong


@pytest.mark.parametrize('server',[False,True])
def test_officer_chat_requires_role_and_current_officer_context(populated,clock,server):
    line=say(populated,101,"OFFICER_SECRET",channel="officer")
    claim(populated,"OFFICER_SECRET",source_line=line)
    ctx=context(clock,channel="officer",thread=(ContextItem("OFFICER_THREAD",channel="officer"),),server=server)
    assert "OFFICER" not in card(populated,101,context=ctx).render(10000)
    save_persona(populated,make_persona(101,"Arkon",guild_role="officer"),race="Human",
                 class_name="Warrior",source="seed",ts=clock.now())
    assert "OFFICER_SECRET" in card(populated,101,context=ctx).render(10000)
    assert "OFFICER_THREAD" in card(populated,101,context=ctx).render(10000)
    assert "OFFICER" not in card(populated,101,context=context(clock,channel="guild",server=server)).render(10000)


def test_context_slots_have_captured_audiences_and_no_implicit_discord_access(store,clock):
    visible=ContextItem("visible",channel="room:17",readers=(101,102))
    hidden=ContextItem("ROOM_SECRET",channel="room:17",readers=(102,103))
    ctx=context(clock,channel="room:17",readers=(101,),purpose="Planning",thread=(visible,hidden),
                reply_to=visible,pins=(visible,),discord_events=(visible,hidden))
    out=card(store,101,context=ctx).render(10000)
    assert all(s in out for s in ("Planning","Thread: visible","Reply to: visible","Pin: visible","Directed at you: visible"))
    assert "ROOM_SECRET" not in out
    assert not section(card(store,101,context=context(clock,channel="room:17",purpose="HIDDEN")),"context")


def test_live_claims_are_nearest_and_filter_expiry_supersession_other_members_and_unknown_source(populated,clock):
    public=say(populated,101,"nearest invented opinion")
    old=claim(populated,"SUPERSEDED",source="owner")
    claim(populated,"EXPIRED",kind="plan",source="owner",expires=clock.now()-1)
    claim(populated,"OTHER_MEMBER",guid=102,source="owner")
    claim(populated,"UNPROVEN_CHAT")
    newest=claim(populated,"nearest invented opinion",source_line=public,embedding=pack_vec(unit(1)))
    supersede(populated,old,newest)
    result=section(card(populated,101,context=context(clock,embedding=pack_vec(unit(1)))),"claims")
    assert result.splitlines()[0]=="opinion: nearest invented opinion"
    assert all(word not in result for word in ("EXPIRED","SUPERSEDED","OTHER_MEMBER","UNPROVEN_CHAT"))


def test_source_snapshots_add_only_known_game_state_and_fresh_bank(populated,clock):
    world=SimpleNamespace(members={101:SimpleNamespace(map=631,zone=99)},online=set(),human_guid=1,
                          group=Group(0,1,False,(1,101,102)))
    source=CardSources(populated.conn,world=world,game={101:{"area":7,"instance_id":88,"combat":False}},
                       bank_snapshot={"money":12345,"read_at":clock.now()},
                       holds=(SimpleNamespace(owner="training",guids=(101,)),
                              SimpleNamespace(owner="PRIVATE_OWNER_TEXT",guids=(101,))))
    result=card(source,101,context=context(clock))
    assert all(x in section(result,"game") for x in ("offline (current observer)","zone: 99","area: 7","instance: 88","Combat: rest","Holds: training"))
    assert "PRIVATE_OWNER_TEXT" not in result.render(10000)
    assert "12345 copper" in section(result,"bank")
    stale=dataclasses.replace(source,bank_snapshot={"money":12345,"read_at":clock.now()-901})
    assert "12345" not in card(stale,101,context=context(clock)).render(10000)


def test_durable_training_hold_exposes_code_only(populated,clock):
    populated.set_meta("tg:lab:owned",json.dumps({"phase":"blocked","guids":[101],"id":"PRIVATE_RUN_ID","secret":"PRIVATE_DATA"}))
    out=card(populated,101,context=context(clock)).render(10000)
    assert "Holds: training" in out and "PRIVATE" not in out


def test_all_body_hold_snapshot_and_finished_training(store,clock):
    source=CardSources(store.conn,holds=(SimpleNamespace(owner="training",guids=ALL),))
    assert "Holds: training" in card(source,101,context=context(clock)).render()
    store.set_meta("tg:lab:owned",json.dumps({"phase":"complete","guids":[101]}))
    store.set_meta("tg:benchmark:active",json.dumps({"members":[102],"owner":"PRIVATE"}))
    assert "Holds:" not in card(store,101,context=context(clock)).render()  # none: no line


def test_durable_realm_hold_codes_ignore_completed_and_other_members(clock):
    conn=sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE TABLE realm_action(owner, reserved_manifest, role, state, transport_state, policy, kind, evidence)")
        conn.executemany("INSERT INTO realm_action VALUES (?,?,?,?,?,'ordinary','walk','{}')",[
            ("realm_day","[101]","root","waiting","entered"),
            ("PRIVATE_OWNER","[101]","root","blocked","entered"),
            ("raid","[101]","root","completed","entered"),
            ("training","[102]","root","waiting","entered"),
            ("benchmark","[101]","root","waiting","not_entered"),
        ])
        out=card(conn,101,context=context(clock)).render()
        assert "Holds: realm, realm_day" in out and "PRIVATE" not in out
    finally:
        conn.close()


def test_durable_realm_hold_codes_leave_out_a_failed_leaves_released_members(clock):
    conn=sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE TABLE realm_action(owner, reserved_manifest, role, state, transport_state, policy, kind, evidence)")
        released=json.dumps({"job":{"state":"failed","released":[101]}})
        conn.execute("INSERT INTO realm_action VALUES ('raid','[101,102]','root','unknown','settled','ordinary','leave_pvp',?)",(released,))
        assert "Holds:" not in card(conn,101,context=context(clock)).render()
        assert "Holds: raid" in card(conn,102,context=context(clock)).render()
        conn.execute("UPDATE realm_action SET kind='rearm'")  # another kind cannot borrow the proof
        assert "Holds: raid" in card(conn,101,context=context(clock)).render()
    finally:
        conn.close()


def test_recent_presence_zone_and_hello_use_receipt_time(populated,clock):
    populated.insert_game_event(Logout(0,101,False),session_id=None,ts=clock.now()+1)
    populated.insert_game_event(Zone(0,101,99,"Invented zone"),session_id=None,ts=clock.now()+1)
    populated.insert_game_event(Hello(0,"test","1",1,1),session_id=None,ts=clock.now()+2)
    game=section(card(populated,101,context=CardContext(now=clock.now()+2)),"game")
    assert "offline" in game and "zone: 99" in game and "His group: unknown" in game
    populated.insert_game_event(Login(0,101,False),session_id=None,ts=clock.now()+3)
    assert "online" in section(card(populated,101,context=CardContext(now=clock.now()+3)),"game")


def test_stale_future_and_malformed_events_cannot_leak_text(store,clock):
    store.insert_game_event(TextEmote(0,102,"STALE",101),session_id=None,ts=clock.now()-901)
    store.insert_game_event(TextEmote(0,102,"FUTURE",101),session_id=None,ts=clock.now()+1)
    with store.transaction():
        store.conn.execute("INSERT INTO game_event(ts,type,guid,payload) VALUES (?,'loot_won',101,?)",
            (clock.now(),json.dumps({"guid":101,"item_id":"PRIVATE_PAYLOAD","name":"PRIVATE_NAME"})))
        store.conn.execute("INSERT INTO game_event(ts,type,guid,payload) VALUES (?,'group',101,'[]')",(clock.now(),))
    out=card(store,101,context=context(clock)).render(10000)
    assert "Received item #unknown" in out
    assert all(word not in out for word in ("STALE","FUTURE","PRIVATE"))


def test_next_raid_survives_a_full_upcoming_calendar(populated,clock):
    with populated.transaction():
        populated.conn.execute("UPDATE realm_calendar SET at=? WHERE id=1",(clock.now()+30*86400,))
        populated.conn.executemany("INSERT INTO realm_calendar(id,kind,creator,at,title,updated,state) "
            "VALUES (?,'event',101,?,'Invented social event',?,'posted')",
            [(i,clock.now()+i,clock.now()) for i in range(2,8)])
        populated.conn.execute("INSERT INTO realm_calendar(id,kind,creator,at,title,updated,state) "
            "VALUES (9,'raid',101,?,'UNPOSTED',?,'pending')",(clock.now(),clock.now()))
    calendar=section(card(populated,101,context=context(clock)),"calendar")
    assert len(calendar.splitlines())==5 and "Next raid #1" in calendar and "#102 signed_up" in calendar
    assert "UNPOSTED" not in calendar


def test_app_adapter_reads_snapshots_without_service_callbacks(populated,clock):
    def forbidden(*args,**kw):
        raise AssertionError("service callback")
    world=SimpleNamespace(members={},group=None,online=set(),human_guid=1,is_officer=forbidden)
    app=SimpleNamespace(store=populated,clock=clock,world=world,
        control=SimpleNamespace(_bank_cache=(0,{"money":123,"read_at":clock.now()}),bank=forbidden),
        bodies=SimpleNamespace(holder=forbidden,holds=forbidden),ollama=forbidden)
    assert "123 copper" in section(card(app,101,context=CardContext()),"bank")


def test_many_signups_do_not_crowd_out_standing_and_bank(populated,clock):
    with populated.transaction():
        populated.conn.executemany("INSERT INTO realm_rsvp VALUES (77,?,'signed_up',?)",
            [(g,clock.now()) for g in range(1000,1200)])
    result = card(populated,101,context=context(clock))
    assert section(result,'calendar').count('signed_up') == 4
    rendered = result.render(600)
    assert 'DKP:' in rendered and 'Current balance:' in rendered


def test_claims_fall_back_if_read_only_connection_has_no_vector_extension(populated,clock):
    # The CLI intentionally loads no extension and supplies no embedding; an API
    # caller can also provide an embedding on an extension-free legacy connection.
    conn=sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE TABLE member_claim (id,guid,kind,subject,text,source,source_line,superseded_by,expires,last_seen,first_seen)")
        conn.execute("INSERT INTO member_claim VALUES (1,101,'opinion','invented','Visible owner claim','owner',1,NULL,NULL,1,1)")
        conn.execute("CREATE TABLE chat_line (id,channel,from_guid,to_guid,audience,ts)")
        conn.execute("INSERT INTO chat_line VALUES (1,'guild',1,0,NULL,1)")
        conn.execute("CREATE TABLE member_claim_vec (legacy_id)")
        result=card(conn,101,context=context(clock,embedding=pack_vec(unit(0))))
        assert "Visible owner claim" in section(result,"claims") and "member_claim_vec" in result.missing
    finally:
        conn.close()


@pytest.mark.parametrize("evidence", ["[]", '["memory:1"]', '["chat:99999"]', '["chat:1","chat:99999"]', '"PRIVATE"'])
def test_unproven_drama_is_omitted(populated,clock,evidence):
    with populated.transaction():
        populated.conn.execute("UPDATE feud SET evidence=?",(evidence,))
    assert not section(card(populated,101,context=context(clock)),"drama")


@pytest.mark.parametrize("private,channel,partner,shown", [(0,"guild",0,True),(1,"guild",0,False),(1,"whisper",102,True),(1,"whisper",103,False)])
def test_encounter_drama_follows_existing_private_scope(populated,clock,private,channel,partner,shown):
    with populated.transaction():
        populated.conn.execute("DELETE FROM feud")
        populated.conn.execute("INSERT INTO encounter(id,a,b,private) VALUES (50,101,102,?)",(private,))
        populated.conn.execute("INSERT INTO feud(a,b,started,cause,evidence) VALUES (101,102,?,'SECRET_CAUSE','[\"encounter:50\"]')",(clock.now(),))
    result=card(populated,101,context=context(clock,channel=channel,to_guid=partner))
    assert bool(section(result,"drama")) is shown
    assert "SECRET_CAUSE" not in result.render(10000)


@pytest.mark.parametrize("root", ["feud:1", "encounter:50"])
def test_ledger_secret_drama_stays_with_its_pair(populated,clock,root):
    with populated.transaction():
        populated.conn.execute("INSERT INTO encounter(id,a,b,private) VALUES (50,101,102,0)")
        populated.conn.execute("UPDATE feud SET evidence='[\"encounter:50\"]'")
        populated.conn.execute("INSERT INTO fact(kind,root,secret,created) VALUES ('feud_cause',?,1,?)",(root,clock.now()))
    assert not section(card(populated,101,context=context(clock,channel="guild")),"drama")
    assert section(card(populated,101,context=context(clock,channel="whisper",to_guid=102)),"drama")
    assert not section(card(populated,101,context=context(clock,channel="whisper",to_guid=103)),"drama")


def test_drama_cannot_reveal_another_private_pair(populated,clock):
    private=say(populated,102,"OTHER_PAIR_PRIVATE",channel="whisper",to=103)
    with populated.transaction():
        populated.conn.execute("UPDATE feud SET evidence=?",(json.dumps([f"chat:{private}"]),))
    assert not section(card(populated,101,context=context(clock,channel="whisper",to_guid=102)),"drama")


def test_no_card_content_is_logged_and_reads_are_bounded(populated,clock,caplog):
    # the worst case: a finished match, a live one and the worldserver's start all to read
    played(populated, clock)
    now = clock.now()
    populated.insert_game_event(BgJoin(0, 12, 3, 101, "horde"), session_id=None, ts=now - 300)
    populated.insert_game_event(BgUpdate(0, 12, 3, 252_000, 430, 1210,
        (BgRow(101, "horde", 2, 9, 0, 0, 0, 0, (0, 0)),)), session_id=None, ts=now)
    populated.set_meta(BOOT_KEY, json.dumps({"started": now - 5000, "seen": now - 4900}))
    statements=[]
    populated.conn.set_trace_callback(statements.append)
    try:
        with caplog.at_level(logging.DEBUG):
            result=card(populated,101,context=context(clock,purpose="CONTEXT_SECRET",channel="guild"))
            result.render()
    finally:
        populated.conn.set_trace_callback(None)
    assert caplog.text==""
    assert "In Arathi Basin" in result.render()
    assert len(statements)<=16
    assert all(sql.lstrip().startswith(("SELECT","WITH")) for sql in statements)


def test_a_claim_that_contradicts_her_persona_is_never_shown_as_hers(populated,clock):
    """Identity audit, 2026-11-15: a stored echo ("is single with no children") was shown to a
    married member as her own claim. The persona outranks it."""
    from engine_rig import save_member
    save_member(populated, 101, player_gender="female", household="Lives with her husband")
    line=say(populated,101,"single, no kids lol")
    claim(populated,"is single with no children",source_line=line)
    shown=section(card(populated,101,context=context(clock,channel="guild")),"claims")
    assert "I like the invented boss" in shown and "single" not in shown


def played(store, clock, *, guids=(1, 101), ago=35 * 60):
    """Him and Arkon won Arathi Basin 1600-0, `ago` seconds before the clock's now."""
    end = clock.now() - ago
    for g in guids:
        store.insert_game_event(BgJoin(0, 9, 3, g, "horde"), session_id=None, ts=end - 298)
    rows = tuple(BgRow(g, "horde", 3, 8, 0, 100, 0, 0, (2, 0)) for g in guids)
    store.insert_game_event(BgScore(0, 9, 3, 529, 298_000, "horde", 0, 1600, rows), session_id=None, ts=end)
    return end


def test_match_part_follows_the_game_part_for_participants_only(populated, clock):
    played(populated, clock)
    names = {1: "Rabbi", 101: "Arkon", 102: "Belra"}
    result = card(populated, 101, context=context(clock, channel="guild", names=names))
    assert [p.key for p in result.parts][:2] == ["game", "match"]
    assert section(result, "match") == ("Last battleground (35 min ago): Arathi Basin with Rabbi, Horde won "
                                        "1600-0 in 4:58, a shutout. You: 3 killing blows, 0 deaths, "
                                        "2 bases assaulted. Rabbi: 3 killing blows, 0 deaths.")
    assert "\n\nBattleground:\n- Last battleground" in result.render(10000)
    assert not section(card(populated, 102, context=context(clock, channel="guild", names=names)), "match")
    # the CLI's diagnostic card (no names) keeps its ids
    assert "Arathi Basin with #1," in section(card(populated, 101, context=context(clock)), "match")


def test_live_match_in_the_card(populated, clock):
    now = clock.now()
    for g in (1, 101):
        populated.insert_game_event(BgJoin(0, 9, 3, g, "horde"), session_id=None, ts=now - 300)
    rows = (BgRow(1, "horde", 31, 40, 0, 0, 0, 0, (1, 0)), BgRow(101, "horde", 2, 9, 0, 0, 0, 0, (0, 0)))
    populated.insert_game_event(BgUpdate(0, 9, 3, 252_000, 430, 1210, rows), session_id=None, ts=now)
    result = card(populated, 101, context=context(clock, channel="party", names={1: "Rabbi"}))
    assert section(result, "match") == ("In Arathi Basin with Rabbi, 4:12 in: Horde 1210, Alliance 430. "
                                        "You: 2 killing blows, 0 deaths. Rabbi: 31 killing blows.")


def test_card_match_meets_the_p1_yardstick(populated, clock):
    from leeroy_mind.perception.coverage import covered
    from leeroy_mind.perception.observed import Observed
    end = played(populated, clock, ago=120)
    text = card(populated, 101, context=context(clock, channel="guild", names={1: "Rabbi"})).render(10000)
    assert covered(Observed("bg_result", ("Arathi Basin",), end), text)



def test_the_world_names_him_over_meta(populated, clock):
    played(populated, clock)
    populated.set_meta("human_guid", "7")
    world = SimpleNamespace(members={}, online=set(), group=None, human_guid=1)
    result = card(CardSources(populated.conn, world=world), 101,
                  context=context(clock, channel="guild", names={1: "Rabbi"}))
    text = section(result, "match")  # meta's guid would make him another member, with no line of his
    assert text.startswith("Last battleground (35 min ago): Arathi Basin with Rabbi, ")
    assert text.endswith(" Rabbi: 3 killing blows, 0 deaths.")


def test_without_his_name_the_card_says_the_guild_master(populated, clock):
    played(populated, clock)
    text = section(card(populated, 101, context=context(clock, channel="guild", names={101: "Arkon"})), "match")
    assert "Arathi Basin with the guild master, Horde won" in text
    assert text.endswith(" The guild master: 3 killing blows, 0 deaths.")


def test_a_discord_card_without_game_events_lists_them_missing(clock):
    conn = sqlite3.connect(":memory:")
    try:
        result = card(conn, 101, context=context(clock, channel="dm:101", to_guid=1, readers=(1, 101)))
        assert "game_event" in result.missing and not section(result, "match")
    finally:
        conn.close()


def test_the_card_takes_the_worldserver_start_from_its_own_meta_read(populated, clock):
    now = clock.now()
    populated.insert_game_event(BgJoin(0, 9, 3, 104, "horde"), session_id=None, ts=now - 300)  # before a restart
    populated.insert_game_event(BgJoin(0, 9, 3, 101, "horde"), session_id=None, ts=now - 250)  # the next match
    populated.insert_game_event(BgUpdate(0, 9, 3, 250_000, 430, 1210,
        (BgRow(101, "horde", 2, 9, 0, 0, 0, 0, (0, 0)),)), session_id=None, ts=now)
    ctx = context(clock, channel="guild", names={1: "Rabbi"})
    assert section(card(populated, 104, context=ctx), "match").startswith("In Arathi Basin")  # no start known
    populated.set_meta(BOOT_KEY, json.dumps({"started": now - 280, "seen": now - 270}))
    assert not section(card(populated, 104, context=ctx), "match")
    assert section(card(populated, 101, context=ctx), "match").startswith("In Arathi Basin, 4:10 in")


@pytest.mark.parametrize("merged", [True, False])
def test_your_standing_reads_whole_on_both_paths(populated, clock, merged):
    """DKP and attendance are one read when both tables exist (the card's bounded reads), two on an
    older database; either way the whole part reads the same."""
    now = clock.now()
    with populated.transaction():
        for raid in (8, 9):
            populated.conn.execute("INSERT INTO guild_raid VALUES (?,?,?,'icc',10,0,0,101,101,102,3,2,NULL)",
                                   (raid, now - 90_000 * raid, now - 89_000 * raid))
        populated.conn.executemany("INSERT INTO guild_attendance VALUES (?,101,?)", [(8, "raided"), (9, "benched")])
        if not merged:
            populated.conn.execute("DROP TABLE dkp_ledger")
    lines = ["Attendance: 1 benched", "Attendance: 2 raided"]
    if merged:
        lines.insert(0, "DKP: 20; rank 2")
    assert section(card(populated, 101, context=context(clock, channel="guild")), "standing") == "\n".join(lines)


# -- card hygiene (human-likeness round 1, Task 13) -------------------------------------------

NAMES = {1: "Testy", 101: "Arkon", 102: "Belra"}
SKEW_S = 3.217  # row times lag the server's ms: a duration from the rows would show it


def at(store, ev, ts):
    store.insert_game_event(ev, session_id=None, ts=ts)


def pvp_kill(store, ts, *, victim=101, killer=9001, map_id=571, zone=2817):
    """The Realm's pvp_kill (realm/protocol.py PvpKill): a row with no guid of its own."""
    with store.transaction():
        store.conn.execute("INSERT INTO game_event(ts,type,guid,payload) VALUES (?,'pvp_kill',NULL,?)",
                           (ts, json.dumps({"ts": int(ts * 1000), "killer": killer, "victim": victim,
                                            "map": map_id, "zone": zone})))


def kill(store, now, boss_id, *, ago, fight=None, map_id=533, members=(1, 101, 102)):
    """A kill `ago` seconds before now; with `fight`, its engage that many server seconds before."""
    end = now - ago
    if fight is not None:
        at(store, Boss(int((end - fight) * 1000), map_id, 7, boss_id, "", "engaged", members),
           end - fight - SKEW_S)
    at(store, Boss(int(end * 1000), map_id, 7, boss_id, "", "killed", members), end)


@pytest.fixture
def cast(store, clock):
    seed_test_cast(store)
    store.set_meta("human_guid", "1")
    with store.transaction():
        store.conn.execute("UPDATE cast_member SET online=1,map=533,zone=3456,updated=? WHERE guid=101",
                           (clock.now() - 1000,))
    at(store, Zone(0, 101, 3456, "Naxxramas", map=533), clock.now() - 1000)
    return store


def named(clock, **kw):
    return CardContext(**{"now": clock.now(), "channel": "guild", "names": NAMES, **kw})


def test_boss_kill_named(cast, clock):
    """The bridge sends boss_name "": the card names the boss from the tables (wow.boss_name),
    never "a boss", with the fight's length by the server's clock."""
    now = clock.now()
    kill(cast, now, 4, ago=180, fight=4)
    result = card(cast, 101, context=named(clock))
    assert section(result, "recent") == "Boss kill: Heigan the Unclean (4 s) 3 min ago"
    assert "a boss" not in result.render(10000)
    kill(cast, now, 2, ago=60, map_id=574)  # a dungeon's: the dungeons' table names it
    assert section(card(cast, 101, context=named(clock)), "recent").startswith(
        "2 boss kills in 2 min: Heigan the Unclean (4 s), Ingvar the Plunderer;")


def test_a_throne_of_the_tides_run_is_named(cast, clock):
    """Throne of the Tides (map 643): its four kills by name, Ozumat's credit among them, and a
    death there in its name."""
    now = clock.now()
    for boss_id, ago in ((0, 600), (1, 480), (2, 300), (3, 120)):
        kill(cast, now, boss_id, ago=ago, map_id=643)
    at(cast, Death(0, 101, 643, 0), now - 420)
    recent = section(card(cast, 101, context=named(clock)), "recent").splitlines()
    assert recent == ["4 boss kills in 8 min: Lady Naz'jar, Commander Ulthok, Mindbender Ghur'sha, "
                      "Ozumat; the last 2 min ago", "Died in Throne of the Tides 7 min ago"]


def test_a_stonecore_run_is_named(cast, clock):
    """The Stonecore (map 725): its four kills by name, the two summoned bosses among them, and a
    death there in its name."""
    now = clock.now()
    for boss_id, ago in ((0, 600), (1, 480), (2, 300), (3, 120)):
        kill(cast, now, boss_id, ago=ago, map_id=725)
    at(cast, Death(0, 101, 725, 0), now - 420)
    recent = section(card(cast, 101, context=named(clock)), "recent").splitlines()
    assert recent == ["4 boss kills in 8 min: Corborus, Slabhide, Ozruk, High Priestess Azil; "
                      "the last 2 min ago", "Died in the Stonecore 7 min ago"]


def test_a_vortex_pinnacle_run_is_named(cast, clock):
    """The Vortex Pinnacle (map 657): its three kills by name, one on each island, and a death
    there in its name."""
    now = clock.now()
    for boss_id, ago in ((0, 600), (1, 360), (2, 120)):
        kill(cast, now, boss_id, ago=ago, map_id=657)
    at(cast, Death(0, 101, 657, 0), now - 420)
    recent = section(card(cast, 101, context=named(clock)), "recent").splitlines()
    assert recent == ["3 boss kills in 8 min: Grand Vizier Ertan, Altairus, Asaad; "
                      "the last 2 min ago", "Died in the Vortex Pinnacle 7 min ago"]


def test_a_temple_of_the_jade_serpent_run_is_named(cast, clock):
    """The Temple of the Jade Serpent (map 960): its four kills by name, Lorewalker Stonestep's
    credit among them, and a death there in its name."""
    now = clock.now()
    for boss_id, ago in ((0, 600), (1, 480), (2, 300), (3, 120)):
        kill(cast, now, boss_id, ago=ago, map_id=960)
    at(cast, Death(0, 101, 960, 0), now - 420)
    recent = section(card(cast, 101, context=named(clock)), "recent").splitlines()
    assert recent == ["4 boss kills in 8 min: Wise Mari, Lorewalker Stonestep, Liu Flameheart, "
                      "the Sha of Doubt; the last 2 min ago", "Died in the Temple of the Jade Serpent 7 min ago"]


def test_duplicate_boss_kills_collapse(cast, clock):
    from leeroy_mind.perception.coverage import covered
    from leeroy_mind.perception.observed import Observed
    now = clock.now()
    kill(cast, now, 4, ago=14 * 60, fight=4)
    kill(cast, now, 5, ago=8 * 60, fight=6)
    kill(cast, now, 9, ago=2 * 60)  # its engage was never seen
    kill(cast, now, 13, ago=60, map_id=631)  # an ICC gauntlet step is not a fight
    result = card(cast, 101, context=named(clock))
    recent = section(result, "recent")
    assert recent.lower().count("boss kill") == 1
    assert recent == ("3 boss kills in 12 min: Heigan the Unclean (4 s), Loatheb (6 s), Thaddius; "
                      "the last 2 min ago")
    assert covered(Observed("boss_name_block", ("Thaddius",), now - 120), result.render(10000))
    assert "the boss" not in recent


def test_no_combat_line_when_unknown(cast, clock):
    assert "Combat:" not in card(cast, 101, context=named(clock)).render(10000)
    known = CardSources(cast.conn, game={101: {"combat": True}})
    assert "Combat: in combat" in section(card(known, 101, context=named(clock)), "game")


def test_location_without_a_stale_continent(cast, clock):
    """A zone event from an older native carries no map: the stored continent no longer goes
    with the zone, so the card names the zone alone; a zone with its map names both."""
    now = clock.now()
    with cast.transaction():
        cast.conn.execute("UPDATE cast_member SET map=571,zone=4395 WHERE guid=101")
    at(cast, Zone(0, 101, 4395, "Dalaran", map=571), now - 1000)
    at(cast, Zone(0, 101, 1637, "Orgrimmar"), now - 60)
    text = card(cast, 101, context=named(clock)).render(10000)
    assert "Location: Orgrimmar\n" in text or text.endswith("Location: Orgrimmar")
    at(cast, Zone(0, 101, 1637, "Orgrimmar", map=1), now - 30)
    assert "- Location: Orgrimmar, Kalimdor\n" in card(cast, 101, context=named(clock)).render(10000)


@pytest.mark.parametrize("place,shown", [((1637, 571, False), "Location: Orgrimmar"),
                                         ((1637, 1, True), "Location: Orgrimmar, Kalimdor"),
                                         ((3456, 533, True), "Location: Naxxramas"),
                                         ((999, 571, True), "Location: Northrend")])
def test_the_live_world_says_whether_the_map_is_current(cast, clock, place, shown):
    """The live card reads her place from the world (WorldView.place_of): a stale map is left
    out, a zone named like its instance is said once, and a zone without a name gives the map."""
    at(cast, Zone(0, 101, 1637, "Orgrimmar"), clock.now() - 60)
    member = Member(101, "Arkon", 2, 1, 0, 80, 3, True, place[1], place[0], -1)
    world = SimpleNamespace(members={101: member}, online={101}, group=None, human_guid=1,
                            place_of={101: place}.get)
    game = section(card(CardSources(cast.conn, world=world), 101, context=named(clock)), "game")
    assert shown in game.splitlines() and "unknown" not in game


@pytest.mark.parametrize("zone_id,zone,map_id", [
    (4987, "The Ruby Sanctum", 724), (4493, "The Obsidian Sanctum", 615),
    (4500, "The Eye of Eternity", 616), (4272, "Halls of Lightning", 602),
    (4264, "Halls of Stone", 599), (4723, "Trial of the Champion", 650),
    (4820, "Halls of Reflection", 668)])
def test_an_instance_zone_is_said_once_whatever_its_the(cast, clock, zone_id, zone, map_id):
    """The zone and the map table can differ by a leading "the" alone ("The Ruby Sanctum" and
    "Ruby Sanctum", "Halls of Lightning" and "the Halls of Lightning"): one place, said once."""
    at(cast, Zone(0, 101, zone_id, zone, map=map_id), clock.now() - 60)
    assert f"Location: {zone}" in section(card(cast, 101, context=named(clock)), "game").splitlines()


def test_no_location_line_when_nothing_is_known(store, clock):
    game = section(card(store, 101, context=named(clock)), "game")
    assert game.splitlines()[0] == "Arkon: unknown" and "Location" not in game
    at(store, Zone(0, 101, 4395, "Dalaran"), clock.now() - 60)  # her zone, on a map not yet seen
    assert "Location: Dalaran" in section(card(store, 101, context=named(clock)), "game").splitlines()


def test_death_has_place_and_cause(cast, clock):
    now = clock.now()
    at(cast, Zone(0, 101, 2817, "Crystalsong Forest", map=571), now - 400)
    at(cast, Death(0, 101, 571, 0), now - 120)
    pvp_kill(cast, now - 121.5)                # hers, within 2 s
    pvp_kill(cast, now - 600, victim=102)      # another member's
    at(cast, Death(0, 101, 533, 0), now - 600)
    pvp_kill(cast, now - 605)                  # 5 s off: not that death
    recent = section(card(cast, 101, context=named(clock)), "recent").splitlines()
    assert recent == ["Died in Crystalsong Forest (killed by a player) 2 min ago",
                      "Died in Naxxramas 10 min ago"]
    diagnostic = section(card(cast, 101, context=CardContext(now=now)), "recent")
    assert "Died in map #571 (killed by a player)" in diagnostic


def test_repeated_deaths_in_one_place_collapse(cast, clock):
    now = clock.now()
    at(cast, Zone(0, 101, 2817, "Crystalsong Forest", map=571), now - 800)
    for ago in (700, 500, 300, 100, 30):
        at(cast, Death(0, 101, 571, 0), now - ago)
        pvp_kill(cast, now - ago + 1)
    at(cast, Death(0, 101, 571, 0), now - 60)  # not by a player: another line
    recent = section(card(cast, 101, context=named(clock)), "recent").splitlines()
    assert recent == ["Died 5 times in Crystalsong Forest (killed by players); the last just now",
                      "Died in Northrend 1 min ago"]


def test_achievement_and_loot_rows_read_by_name(cast, clock):
    now = clock.now()
    at(cast, Achievement(0, 101, 1153, "Arathi Basin Perfection"), now - 30)
    at(cast, LootWon(0, 101, 40384, "Invented Band", "need"), now - 90)
    at(cast, Achievement(0, 102, 1154, "OTHER_MEMBER_ACHIEVEMENT"), now - 20)
    recent = section(card(cast, 101, context=named(clock)), "recent").splitlines()
    assert recent == ["Earned Arathi Basin Perfection just now", "Received Invented Band 1 min ago"]
    diagnostic = section(card(cast, 101, context=CardContext(now=now)), "recent")
    assert "Earned achievement #1153" in diagnostic and "Received item #40384" in diagnostic


def test_a_scoreboard_is_the_match_parts_not_a_recent_line(cast, clock):
    """C7: the Battleground part says her match; Recent events never repeats it."""
    played(cast, clock, ago=120)
    result = card(cast, 101, context=named(clock))
    assert section(result, "match") and not section(result, "recent")


def test_recent_false_drops_only_the_recent_part(cast, clock):
    """With [talk] episodes on, "What just happened" says her boss kills, deaths, loot,
    achievements and battlegrounds: recent=False leaves those out of the card. An emote at her
    and his whispers are no episode, so they stay (C24). Her match that ended in the block's
    window is the block's too (Task 14 wires the block: a game card with recent=False reads
    match_lines with ended_before), so this card, whose match ended 2 min ago, has no
    Battleground part; test_a_live_match_stays_on_the_card_and_a_fresh_one_goes_to_the_block
    covers the live and the older match."""
    now = clock.now()
    kill(cast, now, 4, ago=180, fight=4)
    at(cast, Death(0, 101, 533, 0), now - 200)
    at(cast, LootWon(0, 101, 40384, "Invented Band", "need"), now - 90)
    at(cast, Achievement(0, 101, 1153, "Arathi Basin Perfection"), now - 30)
    played(cast, clock, ago=120)
    whole = card(cast, 101, context=named(clock)).render(10000)
    assert all(s in whole for s in ("Recent events", "Boss kill", "Died", "Received", "Earned"))
    off = card(cast, 101, context=named(clock, recent=False)).render(10000)
    assert "Recent events" not in off and "Location:" in off
    assert "Battleground:" not in off  # ended 2 min ago: the block's (episodes.EPISODE_WINDOW_S)
    at(cast, TextEmote(0, 1, "wave", 101), now - 10)
    say(cast, 1, "HIS_WHISPER_TEXT", channel="whisper", to=101)
    private = dict(channel="whisper", to_guid=1)
    kept = section(card(cast, 101, context=named(clock, recent=False, **private)), "recent")
    assert kept.splitlines() == ["Emote wave from Testy just now", "His whisper: HIS_WHISPER_TEXT"]


def test_game_turn_card_has_no_conversation_copy(rig):
    """A game prompt's Chat shows the chat; its card repeats none of it (no Thread, no Reply
    to) and says no Conversation part of the channel alone. Discord keeps its part."""
    e = rig.engine
    e.cfg = dataclasses.replace(e.cfg, talk=dataclasses.replace(e.cfg.talk, aware=True))
    line = source(rig, "CHAT_LINE_ONCE")  # stored, as the card's thread reads it
    rig.world.add_line(rig.store.chat_lines([line])[0], rig.clock.now())  # and seen, as Chat reads it
    for channel in ("guild", "party", "raid", "whisper"):
        messages, _ = rig.sync(e.compose(live_turn(channel)))
        game_prompt = "\n".join(m["content"] for m in messages)
        assert live.BEGIN in game_prompt and "Conversation:" not in game_prompt, channel
        if channel == "guild":  # the guild line reaches its own prompt once: in Chat
            assert game_prompt.count("CHAT_LINE_ONCE") == 1
    messages, _ = rig.sync(e.compose(live_turn("discord:general")))
    assert "Conversation:\n- Channel: discord:general" in "\n".join(m["content"] for m in messages)


def test_a_busy_whisper_keeps_her_dm_photo_line(rig, monkeypatch):
    """Her Discord DM's photo lines come first in the card's history (no Chat shows them): a
    busy whisper's own lines are left out before the last eight are taken, so they never push
    the photo line out."""
    from leeroy_mind.guards import HistoryLine
    e = rig.engine
    e.cfg = dataclasses.replace(e.cfg, talk=dataclasses.replace(e.cfg.talk, aware=True))
    now = rig.clock.now()
    photo = HistoryLine(1, now - 3600, 101, "Earlier in your Discord DM: PHOTO_LINE", "dm", 1, "101")
    chat = tuple(HistoryLine(10 + i, now - 60 + i, 101 if i % 2 else 1, f"WHISPER_LINE_{i}", "whisper",
                             1 if i % 2 else 101, "whisper") for i in range(10))
    monkeypatch.setattr(e.live_review, "history", lambda *a, **kw: ((photo, *chat), (photo, *chat)))
    block = e.live_review.block(live_turn("whisper"), TurnMeta("test"), close=False)
    assert "PHOTO_LINE" in block and "WHISPER_LINE" not in block


def test_the_live_card_leaves_out_a_stale_continent(rig):
    e = rig.engine
    e.cfg = dataclasses.replace(e.cfg, talk=dataclasses.replace(e.cfg.talk, aware=True))
    for ev in (Zone(0, 101, 1637, "Orgrimmar"), Zone(0, 101, 1637, "Orgrimmar", map=1)):
        rig.store.insert_game_event(ev, session_id=None)
        rig.world.apply(ev, rig.clock.now())
        block = e.live_review.block(live_turn("guild"), TurnMeta("test"), close=False)
        shown = "Orgrimmar, Kalimdor" if ev.map == 1 else "Orgrimmar"
        assert f"- Location: {shown}\n" in block


def test_a_live_match_stays_on_the_card_and_a_fresh_one_goes_to_the_block(cast, clock):
    """C5: with recent=False (the block on) a finished match is the card's only once it ended
    before the block's window (episodes.EPISODE_WINDOW_S); one being played stays on the card
    whatever ended_before says, and the block never shows it (it reads finished matches only)."""
    from leeroy_mind.talk.episodes import happened
    now = clock.now()
    played(cast, clock, ago=120)
    off = dict(channel="guild", recent=False)
    assert section(card(cast, 101, context=named(clock, **off)), "match") == ""
    assert "Arathi Basin" in section(card(cast, 101, context=named(clock)), "match")  # recent=True
    block = happened(cast.conn, guid=101, human=1, now=now, names=NAMES, called="Testy",
                     group=frozenset(), zone=0, trigger="")
    assert sum("Arathi Basin" in x for x in block) == 1
    # a match being played now (its scoreboard 30 s old): the card's, never the block's
    for g in (1, 101):
        at(cast, BgJoin(0, 12, 2, g, "horde"), now - 400)
    at(cast, BgUpdate(0, 12, 2, 300_000, 1, 2, (BgRow(1, "horde", 5, 9, 0, 0, 0, 0, (0, 0)),
                                                 BgRow(101, "horde", 1, 3, 0, 0, 0, 0, (0, 0)))), now - 30)
    live = section(card(cast, 101, context=named(clock, **off)), "match")
    assert live.startswith("In Warsong Gulch with Testy")
    block = happened(cast.conn, guid=101, human=1, now=now, names=NAMES, called="Testy",
                     group=frozenset(), zone=0, trigger="")
    assert not any("Warsong Gulch" in x for x in block)


@pytest.mark.parametrize("extra", [60, 0])
def test_a_match_that_ended_before_the_window_stays_on_the_card(cast, clock, extra):
    """One that ended EPISODE_WINDOW_S ago or longer is the card's (the block takes only those
    that ended inside its window)."""
    from leeroy_mind.talk.episodes import EPISODE_WINDOW_S
    played(cast, clock, ago=EPISODE_WINDOW_S + extra)
    off = section(card(cast, 101, context=named(clock, channel="guild", recent=False)), "match")
    assert off.startswith("Last battleground (") and "Arathi Basin" in off


def test_a_game_cards_calendar_keeps_four_lines_and_the_next_raid(populated, clock):
    now = clock.now()
    with populated.transaction():
        populated.conn.executemany(
            "INSERT INTO realm_calendar(id,kind,creator,at,title,updated,event_id,state) "
            "VALUES (?,'event',102,?,?,?,?,'posted')",
            [(10 + i, now + 3600 * (i + 2), f"Invented evening {i}", now, 90 + i) for i in range(5)])
    names = {1: "Owner", 101: "Arkon", 102: "Nessa"}
    game = card(CardSources(populated.conn), 101, context=context(clock, channel="guild", names=names))
    lines = [x for p in game.parts if p.key == "calendar" for x in p.lines]
    assert len(lines) == 4
    joined = "\n".join(lines)
    assert "Invented evening 3" not in joined and "Invented evening 4" not in joined
    # the next guild raid is never the line that is cut: it keeps its place, the soonest three stay
    assert sum("Next raid" in x for x in lines) == 1
    assert [f"Invented evening {i}" in lines[i] for i in range(3)] == [True] * 3
    assert "Next raid" in lines[3]
