"""The picker's text rules: the golden cases picker/ shares, context lines and masking, on
invented data only (owner guid 1, members 101-103)."""
import json
import random
from collections import Counter
from pathlib import Path

import pytest

from leeroy_mind.protocol import Chat
from leeroy_mind.turing.pickerpanel import Reader
from leeroy_mind.turing.pickertext import (CHANNEL_TAGS, CONTEXT_LINES, MASKS, Masker, channel_tag,
                                           context_for, context_hash, normalize, prepared)

T0 = 1_800_000_000.0
FIXTURES = Path(__file__).parents[1] / "fixtures"
REPO = Path(__file__).parents[3]
GOLDEN = json.loads((FIXTURES / "picker_text_golden.json").read_text(encoding="utf-8"))


def chat(store, ts, channel, sender, text, *, to=0, session=None, audience=None):
    return store.insert_chat_line(
        Chat(0, channel, sender, f"M{sender}", to, text, 0, 0), session_id=session,
        origin="human" if sender == 1 else "mind", ts=ts, audience=audience)


def discord(store, ts, channel, author, text, *, deleted=None):
    with store.transaction():
        return store.conn.execute(
            "INSERT INTO discord_message(channel, author, origin, text, ts, deleted) "
            "VALUES (?,?,?,?,?,?)",
            (channel, author, "human" if author == 1 else "mind", text, ts, deleted)).lastrowid


@pytest.fixture
def db(store):
    store.set_meta("human_guid", "1")
    store.set_meta("human_name", "Rab")
    for i in range(1, 10):
        chat(store, T0 + i * 10, "whisper", 1 if i % 2 else 101, f"l{i}", to=101 if i % 2 else 1)
    chat(store, T0 + 75, "whisper", 102, "another pair", to=1)
    chat(store, T0 + 85, "guild", 101, "guild talk")
    with store.transaction():
        store.conn.execute("INSERT INTO cast_member(guid,name,race,class,gender,level,rank,updated) "
                           "VALUES (101,'Belra',1,1,0,80,1,0)")
        store.conn.execute(
            "INSERT INTO persona_core(guid,json,card,card_tokens,version,source,updated) "
            "VALUES (101,?,'',1,1,'seed',0)",
            (json.dumps({"identity": {"real_name": "Jane Roe", "home": "Ashford"},
                         "relationships": [{"other": "Dot"}]}),))
    return store.conn


@pytest.fixture
def data(tmp_path):
    (tmp_path / "turing").mkdir()
    (tmp_path / "turing" / "blind.toml").write_text(
        'guild_names = ["Nightfall"]\nplaces = ["Springfield"]\n', encoding="utf-8")
    return tmp_path


def test_normalize_golden():
    for case in GOLDEN["normalize"]:
        assert normalize(case["in"]) == case["out"], case["in"]


def test_channel_tag_golden():
    assert CHANNEL_TAGS == ("whisper", "dm", "guild", "party", "raid", "discord")
    for case in GOLDEN["channel_tag"]:
        assert channel_tag(case["in"]) == case["out"], case["in"]
    assert {case["out"] for case in GOLDEN["channel_tag"]} == set(CHANNEL_TAGS)


def test_typography_never_separates_two_versions_of_a_line():
    assert normalize("Ok.") == normalize("ok") and normalize("I'm") == normalize("im")


def test_channel_tags():
    assert [channel_tag(c) for c in ("whisper", "dm:101", "gdm:7", "officer", "party",
                                     "raid_warning", "say", "discord:55")] == \
           ["whisper", "dm", "dm", "guild", "party", "raid", "guild", "discord"]


def test_context_is_the_four_lines_before_in_the_same_conversation(db):
    assert CONTEXT_LINES == 4
    assert context_for(db, "c:9", human=1) == ["l5", "l6", "l7", "l8"]
    assert context_for(db, "c:3", human=1) == ["l1", "l2"]
    assert context_for(db, "c:9", human=1, n=2) == ["l7", "l8"]
    assert context_for(db, "c:9", human=1, n=0) == []
    assert context_for(db, "c:999", human=1) == []


def test_context_keeps_sessions_apart_and_leaves_out_what_the_corpus_does(store):
    old, now = store.start_session(T0), store.start_session(T0 + 2)
    chat(store, T0 + 1, "guild", 101, "Old Session.", session=old)
    a = chat(store, T0 + 3, "guild", 101, "Raw, As Typed!!", session=now)
    chat(store, T0 + 3.5, "party", 1, "First!", session=now)
    chat(store, T0 + 4, "guild", 101, "Recount - Damage Done for Thing", session=now)
    chat(store, T0 + 5, "guild", 1, "same second", session=now)
    b = chat(store, T0 + 5, "guild", 101, "asked about", session=now)
    assert context_for(store.conn, f"c:{a}", human=1) == []
    assert context_for(store.conn, f"c:{b}", human=1) == ["Raw, As Typed!!", "same second"]


def test_context_leaves_out_spoken_lines(store):
    chat(store, T0 + 1, "whisper", 1, "typed", to=101)
    heard = chat(store, T0 + 2, "whisper", 1, "push to talk", to=101)
    voiced = chat(store, T0 + 3, "whisper", 101, "read aloud", to=1)
    c = chat(store, T0 + 4, "whisper", 101, "asked about", to=1)
    discord(store, T0 + 1, "general", 101, "posted")
    note = discord(store, T0 + 2, "general", 101, "voice note")
    d = discord(store, T0 + 3, "general", 1, "asked about")
    with store.transaction():
        store.conn.execute("INSERT INTO voice_heard(line_id, raw, confidence, speech_ms, latency_ms) "
                           "VALUES (?,'x',0.9,900,300)", (heard,))
        store.conn.execute("INSERT INTO voice_line(speak_id, line_id, room, state, ts) "
                           "VALUES ('r.1',?,'whisper','done',?)", (voiced, T0 + 3))
        store.conn.execute("INSERT INTO discord_voice(message, origin, ms, bytes, transcript_ok) "
                           "VALUES (?,'mind',900,900,1)", (note,))
    assert context_for(store.conn, f"c:{c}", human=1) == ["typed"]
    assert context_for(store.conn, f"d:{d}", human=1) == ["posted"]


def test_context_of_a_discord_line(store):
    discord(store, T0 + 1, "general", 101, "one")
    discord(store, T0 + 2, "random", 101, "elsewhere")
    discord(store, T0 + 3, "general", 101, "gone", deleted=T0 + 4)
    discord(store, T0 + 5, "general", 1, "two")
    ref = discord(store, T0 + 6, "general", 102, "three")
    assert context_for(store.conn, f"d:{ref}", human=1) == ["one", "two"]


def test_the_gates_reader_gives_a_line_the_context_the_export_does(store, data):
    """Two ways to it: the export asks the database for each line, the judges' reader (the gate, the nightly
    panel) reads the corpus once. On invented talk in every kind of channel, many lines in the same second."""
    rng, ts, sessions = random.Random(4), T0, [store.start_session(T0), store.start_session(T0 + 1)]
    for i in range(400):
        ts += rng.choice((0, 0, 1, 40, 4000))
        who, text = rng.choice((1, 101, 102)), f"line {i}"
        channel = rng.choice(("whisper", "guild", "officer", "party", "raid", "say", "dm:101", "gdm:7", "general"))
        if channel == "whisper":
            chat(store, ts, channel, who, text, to=rng.choice((101, 102)) if who == 1 else 1)
        elif channel in ("dm:101", "gdm:7", "general"):
            discord(store, ts, channel, 101 if channel == "dm:101" and who == 102 else who, text)
        else:
            chat(store, ts, channel, who, text, session=rng.choice((*sessions, None)),
                 audience=[who] if channel in ("party", "raid") and who != 1 else None)
    reader = Reader(store.conn, human=1, cut=0.0, data_dir=data)
    seen, full = Counter(), 0
    for ref, (line, _) in reader.place.items():
        said = reader.said(ref)
        assert list(said.context) == prepared(context_for(store.conn, ref, human=1), reader.masker), ref
        seen[said.channel] += 1
        full += len(said.context) == CONTEXT_LINES
    assert set(seen) == set(CHANNEL_TAGS) and min(seen.values()) > 10 and full > 200


def test_masker_masks_cast_his_names_places_and_guilds(db, data):
    masker = Masker(db, human=1, data_dir=data)
    assert masker("Belra and Rab in Ashford with Nightfall") == \
        "[NAME] and [NAME] in [PLACE] with [GUILD]"
    assert masker("Jane's mate Dot left Springfield") == "[NAME]'s mate [NAME] left [PLACE]"
    assert MASKS == ("[NAME]", "[PLACE]", "[GUILD]")


def test_masker_refresh_sees_a_new_member(db, data):
    masker = Masker(db, human=1, data_dir=data)
    assert masker("hi Orla") == "hi Orla"
    db.execute("INSERT INTO cast_member(guid,name,race,class,gender,level,rank,updated) "
               "VALUES (103,'Orla',1,1,0,80,1,0)")
    masker.refresh(db)
    assert masker("hi Orla") == "hi [NAME]"


def test_prepared_masks_then_normalizes(db, data):
    masker = Masker(db, human=1, data_dir=data)
    assert prepared(["Belra's here!", "In Ashford?"], masker) == ["[NAME]s here", "in [PLACE]"]


def test_context_hash_matches_the_shared_golden():
    """The picker stores it beside each reply; `prepare` compares it with the contexts that are there now."""
    assert [context_hash(c["in"]) for c in GOLDEN["context_hash"]] == [c["out"] for c in GOLDEN["context_hash"]]
    assert context_hash(("hello there",)) == context_hash(["hello there"])


def test_the_picker_golden_is_the_same_file():
    p = REPO / "picker/tests/fixtures/text_golden.json"
    if p.exists():
        assert p.read_bytes() == (FIXTURES / "picker_text_golden.json").read_bytes()
