"""His bot-moment flags (signals/flags.py, discord.desk, app._on_owner_flag). Scratch databases
and invented text only."""
import asyncio
import json

import pytest

from conftest import HUMAN, seed_test_cast
from leeroy_mind.awareness import CardContext
from leeroy_mind.awareness import card as awareness_card_fn
from leeroy_mind.discord import store as dstore
from leeroy_mind.protocol import Chat, Group, OwnerFlag
from leeroy_mind.signals import flags

from tests.discord.test_desk_signals import app_with_signals, member_message
from tests.discord.test_discord_desk import ask


def rows(app, table):
    return [tuple(r) for r in app.store.conn.execute(
        {"owner_flag": "SELECT ref, guid, family, source FROM owner_flag ORDER BY id",
         "discord_reaction": "SELECT message, emoji FROM discord_reaction"}[table])]


def react(app, message, emoji="🤖"):
    return ask(app, action="react", message=message, emoji=emoji)


def test_discord_bot_reaction_flags_the_member_line_and_stores_no_reaction(store, clock):
    app = app_with_signals(store, clock)
    mid, _ = member_message(app, "dm:101")
    assert react(app, mid) == {"ok": True, "flagged": True}
    assert rows(app, "discord_reaction") == []
    assert rows(app, "owner_flag") == [(f"d:{mid}", 101, "private", "discord")]
    assert app.signals.calls == []


def test_bot_reaction_on_his_own_or_a_deleted_message_is_refused(store, clock):
    app = app_with_signals(store, clock)
    mine = ask(app, action="post", channel="dm:101", text="invented words of mine")["id"]
    gone, _ = member_message(app, "dm:101")
    with store.transaction():
        dstore.delete(store, gone, author=101, now=clock.now())
    for msg in (mine, gone, 987654):
        assert react(app, msg) == {"ok": False, "error": "The bot flag is for a member's message."}
    assert rows(app, "owner_flag") == [] and rows(app, "discord_reaction") == []


def test_bot_reaction_on_a_server_channel_flags_the_discord_family(store, clock):
    app = app_with_signals(store, clock)
    mid, _ = member_message(app, "general")
    react(app, mid)
    assert rows(app, "owner_flag")[0][2] == "discord"


def test_unreact_removes_the_flag(store, clock):
    app = app_with_signals(store, clock)
    mid, _ = member_message(app, "dm:101")
    react(app, mid)
    assert ask(app, action="unreact", message=mid, emoji="🤖") == {"ok": True}
    assert rows(app, "owner_flag") == []


def test_other_emoji_still_react_and_flag_nothing(store, clock):
    app = app_with_signals(store, clock)
    mid, _ = member_message(app, "dm:101")
    react(app, mid, "❤️")
    assert rows(app, "owner_flag") == [] and rows(app, "discord_reaction") == [(mid, "❤️")]


def test_a_repeated_flag_is_one_row(store, clock):
    app = app_with_signals(store, clock)
    mid, _ = member_message(app, "dm:101")
    react(app, mid)
    react(app, mid)
    assert len(rows(app, "owner_flag")) == 1


# the game side: a session, then member lines at known times
def line(store, t, who, text, channel, to=0, audience=(HUMAN,), origin="mind"):
    return store.insert_chat_line(Chat(0, channel, who, f"M{who}", to, text, 0, 0), session_id=None,
                                  origin=origin, ts=t, audience=audience)


_STORE = [None]


@pytest.fixture
def db(store, clock):
    seed_test_cast(store)
    t = clock.now()
    store.conn.execute("INSERT INTO session(started) VALUES (?)", (t - 7200,))
    store.insert_game_event(Group(0, HUMAN, True, (HUMAN, 101, 102)), session_id=None, ts=t - 3000)
    ids = {
        "old": line(store, t - 200, 101, "invented a", "raid", audience=(101, 102)),
        "new": line(store, t - 30, 102, "invented b", "raid", audience=(101, 102)),
        "named": line(store, t - 400, 101, "invented c", "guild", audience=(101,)),
        "mm": line(store, t - 10, 101, "invented d", "whisper", to=102, audience=(101, 102)),
        "his": line(store, t - 5, HUMAN, "invented e", "raid", audience=(101,), origin="human"),
    }
    _STORE[0] = store
    return store.conn, t, ids


def test_game_flag_named_member_takes_her_newest_visible_line(db):
    conn, t, ids = db
    assert flags.game_target(conn, human=HUMAN, guid=101, now=t) == (f"c:{ids['old']}", 101, "game")


def test_game_flag_without_a_name_takes_the_newest_line_he_saw_within_120_s(db):
    conn, t, ids = db
    assert flags.game_target(conn, human=HUMAN, guid=0, now=t)[0] == f"c:{ids['new']}"
    assert flags.game_target(conn, human=HUMAN, guid=0, now=t + 100) is None


def test_game_flag_ignores_a_whisper_between_two_members(db):
    conn, t, ids = db
    assert flags.game_target(conn, human=HUMAN, guid=0, now=t)[0] != f"c:{ids['mm']}"
    conn.execute("DELETE FROM chat_line WHERE id != ?", (ids["mm"],))
    assert flags.game_target(conn, human=HUMAN, guid=0, now=t) is None
    assert flags.game_target(conn, human=HUMAN, guid=101, now=t) is None


def test_game_flag_takes_a_whisper_to_him_as_private(db):
    conn, t, _ = db
    conn.execute("INSERT INTO chat_line(ts,channel,from_guid,from_name,to_guid,text,origin) "
                 "VALUES (?,?,?,?,?,?,?)", (t - 1, "whisper", 103, "M", HUMAN, "invented", "mind"))
    assert flags.game_target(conn, human=HUMAN, guid=0, now=t) == (
        f"c:{conn.execute('SELECT max(id) FROM chat_line').fetchone()[0]}", 103, "private")


def test_game_flag_with_nothing_recent_records_nothing(db):
    conn, t, _ = db
    assert flags.game_target(conn, human=HUMAN, guid=101, now=t + 601) is None


def test_a_line_said_while_he_was_offline_is_not_one_he_saw(store, clock):
    seed_test_cast(store)
    t = clock.now()
    store.conn.execute("INSERT INTO session(started, ended) VALUES (?,?)", (t - 7200, t - 3600))
    line(store, t - 30, 101, "invented", "guild", audience=(101,))
    assert flags.game_target(store.conn, human=HUMAN, guid=0, now=t) is None


def handler(store, clock):
    from leeroy_mind.app import MindApp
    """A MindApp with only what _on_owner_flag uses."""
    app = object.__new__(MindApp)
    app.store, app._human = store, HUMAN
    return app


def test_the_app_stores_a_matched_flag_and_counts_an_unmatched_one(db, store, clock, caplog):
    conn, t, ids = db
    app = handler(store, clock)
    with caplog.at_level("INFO"):
        app._on_owner_flag(OwnerFlag(0, 0), t)
        app._on_owner_flag(OwnerFlag(0, 0), t + 5000)
    assert flags.flags(conn, start=0, end=t + 9999) == [
        {"ref": f"c:{ids['new']}", "guid": 102, "family": "game", "source": "game", "ts": t}]
    assert flags.unmatched_count(conn, start=0, end=t + 9999) == 1
    assert caplog.text.count("owner_flag: source=game") == 1
    app._on_owner_flag(OwnerFlag(0, 0), t)  # a repeat of the same line: no new row, no log
    app._on_owner_flag(OwnerFlag(0, 0), t + 5000)  # a replay of the unmatched one: counted once
    assert caplog.text.count("owner_flag: source=game") == 1
    assert flags.unmatched_count(conn, start=0, end=t + 9999) == 1
    text = caplog.text
    assert "owner_flag: source=game guid=102" in text and "owner_flag_unmatched: source=game" in text
    assert "invented" not in text
    assert conn.execute("SELECT count(*) FROM game_event WHERE type = 'owner_flag'").fetchone()[0] == 0


def test_a_flag_never_reaches_the_awareness_card(db, store, clock):
    conn, t, ids = db
    handler(store, clock)._on_owner_flag(OwnerFlag(0, 0), t)
    ref = f"c:{ids['new']}"
    result = awareness_card_fn(store_sources(store, clock), 102, context=CardContext(now=t))
    text = json.dumps([p.lines for p in result.parts], default=str)
    assert "Member #102" in text  # the card was really built for her
    assert "🤖" not in text and "flag" not in text.lower() and ref not in text
    assert conn.execute("SELECT count(*) FROM owner_flag").fetchone()[0] == 1


def store_sources(store, clock):
    from types import SimpleNamespace
    return SimpleNamespace(store=store, clock=clock, world=None)


def test_turing_flags_counts_by_source_and_family_with_the_unmatched(store, capsys):
    import time
    from pathlib import Path
    from leeroy_mind.__main__ import main
    now = time.time()
    flags.flag(store.conn, ref="d:1", guid=101, family="private", source="discord", now=now - 10)
    flags.flag(store.conn, ref="c:2", guid=102, family="game", source="game", now=now - 5)
    flags.unmatched(store.conn, source="game", now=now - 1)
    store.conn.commit()
    root = Path(store.conn.execute("PRAGMA database_list").fetchone()[2]).parent
    assert main(["turing", "flags", "--json", "--data-dir", str(root)]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "by": {"discord/private": 1, "game/game": 1}, "days": 14, "members": 2, "total": 2, "unmatched": 1}
    assert main(["turing", "flags", "--data-dir", str(root)]) == 0
    assert "2 on 2 members, 1 unmatched" in capsys.readouterr().out


def test_an_officer_line_said_during_his_session_matches(db):
    conn, t, _ = db
    oid = line(conn_store(conn), t - 3, 103, "invented", "officer", audience=(101,))
    assert flags.game_target(conn, human=HUMAN, guid=0, now=t) == (f"c:{oid}", 103, "game")


def test_a_party_line_relayed_from_another_group_does_not_match(db):
    conn, t, _ = db
    line(conn_store(conn), t - 3, 104, "invented", "party", audience=(104, 105))
    assert flags.game_target(conn, human=HUMAN, guid=104, now=t) is None
    assert flags.game_target(conn, human=HUMAN, guid=0, now=t)[1] == 102


def test_say_yell_and_voice_lines_never_match(db):
    conn, t, ids = db
    for ch in ("say", "yell", "voice:raid"):
        line(conn_store(conn), t - 3, 101, "invented", ch, audience=(101,))
    assert flags.game_target(conn, human=HUMAN, guid=101, now=t)[0] == f"c:{ids['old']}"
    assert conn.execute("SELECT count(*) FROM chat_line WHERE channel IN ('say','yell','voice:raid')").fetchone()[0] == 3
    assert flags.game_target(conn, human=HUMAN, guid=0, now=t)[1] == 102


def conn_store(conn):
    return _STORE[0]


def test_a_negative_guid_is_malformed_not_unnamed(db, store, clock):
    conn, t, _ = db
    with pytest.raises(ValueError):
        flags.game_target(conn, human=HUMAN, guid=-5, now=t)
    handler(store, clock)._on_owner_flag(OwnerFlag(0, -5), t)
    assert conn.execute("SELECT count(*) FROM owner_flag").fetchone()[0] == 0
    assert flags.unmatched_count(conn, start=0, end=t + 1) == 0


def test_party_lines_do_not_match_when_no_group_event_is_stored(store, clock):
    seed_test_cast(store)
    t = clock.now()
    store.conn.execute("INSERT INTO session(started) VALUES (?)", (t - 7200,))
    line(store, t - 5, 101, "invented", "party", audience=(101,))
    assert flags.game_target(store.conn, human=HUMAN, guid=0, now=t) is None


def test_only_the_flag_code_touches_the_owner_flag_tables():
    import pathlib, re
    root = pathlib.Path(__file__).resolve().parents[2] / "leeroy_mind"
    allowed = {"signals/flags.py", "discord/desk.py", "app.py", "turing/cli.py",
               "storage/migrations/0068_owner_flag.sql"}
    pattern = re.compile(r"(FROM|INTO|UPDATE|TABLE)\s+owner_flag|owner_flag_unmatched")
    hits = {p.relative_to(root).as_posix() for p in root.rglob("*")
            if p.suffix in (".py", ".sql") and pattern.search(p.read_text(encoding="utf-8", errors="ignore"))}
    assert hits <= allowed and "signals/flags.py" in hits, hits


def test_the_console_payload_marks_a_flagged_message_for_him_only(store, clock):
    from leeroy_mind.console.discordview import with_reactions
    app = app_with_signals(store, clock)
    mid, _ = member_message(app, "dm:101")
    other, _ = member_message(app, "dm:101")
    react(app, mid)
    rows_ = [dict(r) for r in (dstore.messages(store.conn, "dm:101"))]
    out = {m["id"]: m for m in with_reactions(store.conn, rows_)}
    assert out[mid]["bot_flagged"] is True and "bot_flagged" not in out[other]
    assert out[mid]["reactions"] == []
