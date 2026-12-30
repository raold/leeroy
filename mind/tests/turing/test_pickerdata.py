"""The picker's dataset export on invented talk only: him (guid 1) and invented members, one
bank whose test split holds member 105, a cut at CUT. Its rules about what must not happen
(the test lock, the member cap, one split per line and conversation) are each checked against
the stored rows, never against the export's own ids."""
import ast
import hashlib
import json
import os
import random
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import pytest

from leeroy_mind.__main__ import main
from leeroy_mind.bakeoff import capture
from leeroy_mind.config import load_config
from leeroy_mind.llm.presets import LIVE
from leeroy_mind.protocol import Chat
from leeroy_mind.signals import flags as marks
from leeroy_mind.turing import blind
from leeroy_mind.turing import pickerdata as pd
from leeroy_mind.turing.pickertext import Masker

REPO = Path(__file__).parents[3]
HUMAN = 1
LOCKED = 105
LOCKED_TURN = 901
DAY = 86400.0
T0 = datetime(2026, 11, 4, 12).timestamp()   # a Wednesday, local time
CUT = T0 + 2 * DAY                           # the Friday of the same week
LATE = CUT + 3600.0
OPTIONS = {"temperature": 0.9, "num_ctx": 4096}
# words of the invented lines that must never reach a manifest or a terminal
WORDS = ("belra", "around", "zork", "lovely", "quokka", "heard", "hello", "recount")
LOCAL = ('guild_names = ["Nightfall"]\nplaces = ["Ashford"]\nexplicit = ["zork"]\n'
         'owner_life = ["quillonfarm"]\n')


class TEXT_RE:
    @staticmethod
    def search(text):
        return [w for w in WORDS if w in text.casefold()]


class Db:
    """The invented database, its data dir and a fresh output folder per export."""

    def __init__(self, store, root, base):
        self.store, self.conn, self.root, self.base, self.n = store, store.conn, root, base, 0

    def out(self) -> Path:
        self.n += 1
        return self.base / f"set{self.n}"

    def say(self, ts, speaker, text, *, member=0, channel="whisper", session=None, map_=0) -> str:
        """`member`: whom his whisper goes to."""
        to = (member if speaker == HUMAN else HUMAN) if channel == "whisper" else 0
        audience = [speaker] if channel in ("party", "raid") and speaker != HUMAN else None
        return "c:%d" % self.store.insert_chat_line(
            Chat(0, channel, speaker, f"M{speaker}", to, text, map_, 0), session_id=session,
            origin="human" if speaker == HUMAN else "mind", ts=ts, audience=audience)

    def post(self, ts, author, text, *, channel) -> str:
        with self.store.transaction():
            return "d:%d" % self.conn.execute(
                "INSERT INTO discord_message(channel, author, origin, text, ts) VALUES (?,?,?,?,?)",
                (channel, author, "human" if author == HUMAN else "mind", text, ts)).lastrowid

    def draft(self, ref, text, *, sent=None, ident=None, kind="reply_human", channel="whisper") -> str:
        """The captured turn of her line `ref`: its only draft, or with `sent` the first draft
        and the later one that was sent."""
        table, column = ("chat_line", "from_guid") if ref[0] == "c" else ("discord_message", "author")
        ts, guid = self.conn.execute(f"SELECT ts, {column} FROM {table} WHERE id=?",
                                     (ref[2:],)).fetchone()

        def req(reply, index):
            r = capture.request("live", [{"role": "user", "content": f"prompt {ref} {index}"}], OPTIONS,
                                False, reply, max_lines=1, words=0, two_lines=False)
            return {**r, "index": index}
        first, last = (None, req(text, 0)) if sent is None else (req(text, 0), req(sent, 1))
        with self.store.transaction():
            row = capture.record(self.conn, last, first, calls=1 if first is None else 2, ts=ts,
                                 line_id=int(ref[2:]) if ref[0] == "c" else 0,
                                 discord_id=int(ref[2:]) if ref[0] == "d" else None,
                                 guid=guid, channel=channel, kind=kind)
            if ident is not None:
                self.conn.execute("UPDATE bakeoff_turn SET id=? WHERE id=?", (ident, row))
        return f"b:{ident or row}"

    def flag(self, ref, *, ts=None) -> None:
        table, column = ("chat_line", "from_guid") if ref[0] == "c" else ("discord_message", "author")
        at, guid = self.conn.execute(f"SELECT ts, {column} FROM {table} WHERE id=?",
                                     (ref[2:],)).fetchone()
        with self.store.transaction():
            assert marks.flag(self.conn, ref=ref, guid=guid, family="private", source="game",
                              now=at + 5 if ts is None else ts)

    def talk(self, member, ts, *, n=1, channel="whisper") -> list[str]:
        """He opens, then n times she answers him and he answers her: n slot pairs."""
        def line(at, speaker, text):
            if channel == "whisper":
                return self.say(at, speaker, text, member=member)
            return self.post(at, speaker, text, channel=channel)
        refs = [line(ts, HUMAN, "u around")]
        for i in range(n):
            refs.append(line(ts + 40 * i + 20, member, f"Hello, that's lovely {i}!"))
            refs.append(line(ts + 40 * i + 40, HUMAN, f"ok sure {i}"))
        return refs


def write_bank(root: Path, cases, version="v1") -> Path:
    path = root / "eval" / "bank" / version
    path.mkdir(parents=True, exist_ok=True)
    files = {"test.jsonl": cases, "dev.jsonl": [{"turn": 900, "conversation": "private:101"}]}
    raw = {k: "".join(json.dumps(c) + "\n" for c in v).encode() for k, v in files.items()}
    for name, data in raw.items():
        (path / name).write_bytes(data)
    (path / "manifest.json").write_text(json.dumps({
        "format": 1, "version": version, "built": T0, "salt": "s", "counts": {"dev": {}, "test": {}},
        "files": {k: hashlib.sha256(v).hexdigest() for k, v in raw.items()}}), encoding="utf-8")
    return path


@pytest.fixture
def empty(store, tmp_path, tmp_path_factory):
    """No talk yet: his guid, one named member, the word lists and the bank."""
    store.set_meta("human_guid", str(HUMAN))
    store.set_meta("human_name", "Rab")
    with store.transaction():
        store.conn.execute("INSERT INTO cast_member(guid,name,race,class,gender,level,rank,updated) "
                           "VALUES (102,'Belra',1,1,0,80,1,0)")
    (tmp_path / "turing").mkdir()
    (tmp_path / "turing" / "blind.toml").write_text(LOCAL, encoding="utf-8")
    write_bank(tmp_path, [{"turn": LOCKED_TURN, "conversation": f"private:{LOCKED}"}])
    return Db(store, tmp_path, tmp_path_factory.mktemp("picker"))


@pytest.fixture
def bank(empty):
    return empty.root / "eval" / "bank" / "v1"


@pytest.fixture
def db(empty):
    """c:1-3 his machine rows; c:4-6 the locked member's slot pair and draft; c:7-8 draft b:7;
    c:9 and c:13 one member's line and her flagged one; c:10-12 one slot pair."""
    for i, text in enumerate(("Recount - Damage Done", "1. Belra 5000 (50%)", ".gm on")):
        empty.say(T0 + i, HUMAN, text, channel="guild")
    locked = empty.talk(LOCKED, T0 + 100)
    empty.draft(locked[1], "A locked quokka.", ident=LOCKED_TURN)
    empty.say(T0 + 200, HUMAN, "Belra you there?", member=102)
    empty.draft(empty.say(T0 + 220, 102, "I'm here, Rab."), "Belra's quokka!", ident=7)
    empty.say(T0 + 300, 103, "Hello there.")
    empty.say(T0 + 400, HUMAN, "u around", member=101)
    empty.say(T0 + 420, 101, "That's lovely, Belra!")
    empty.say(T0 + 440, HUMAN, "zork lol", member=101)
    empty.flag(empty.say(T0 + 500, 103, "As an old friend, I'd be delighted."))
    return empty


def run_export(db, *, cut=CUT, seed="s"):
    out = db.out()
    masker = Masker(db.conn, human=HUMAN, data_dir=db.root)
    data = pd.export(db.conn, human=HUMAN, cut=cut, bank=db.root / "eval" / "bank" / "v1", out=out,
                     seed=seed, masker=masker)
    return out, data


def read_rows(out: Path):
    side = lambda d: pd.Side(**{**d, "context": tuple(d["context"])})
    rows = [json.loads(x) for x in (out / "pairs_local.jsonl").read_text(encoding="utf-8").splitlines()]
    return [pd.PairRow(**{**r, "human": side(r["human"]), "bot": side(r["bot"])}) for r in rows]


def export_rows(db, **kw):
    return read_rows(run_export(db, **kw)[0])


def export_manifest(db, bank, **kw):
    assert bank == db.root / "eval" / "bank" / "v1"
    out, data = run_export(db, **kw)
    assert json.loads((out / "manifest.json").read_text(encoding="utf-8")) == data
    return data


def pairs(db, source, **kw):
    return [p for p in export_rows(db, **kw) if p.source == source]


def sides(db):
    return [s for p in export_rows(db) for s in (p.human, p.bot)]


def split_counts(db):
    """`db` (three conversations with a pair) and seven more before the cut, then three slot
    pairs and a flag after it."""
    for i in range(7):
        db.talk(111 + i, T0 + 1000 * (i + 1))
    for i in range(3):
        db.talk(121 + i, LATE + 1000 * i)
    db.say(LATE + 9000, 131, "Hello again.")
    db.flag(db.say(LATE + 9100, 131, "As your companion, I am here for you."))
    return dict(Counter(p.split for p in export_rows(db)))


# -- the brief's tests ---------------------------------------------------------------------------

def test_slot_pairs_match_his_reply_with_hers_in_one_segment(db):
    assert {(p.human.ref, p.bot.ref) for p in pairs(db, "slot")} == {("c:12", "c:11")}


def test_raw_drafts_pair_with_his_line_in_the_same_conversation(db):
    assert pairs(db, "draft")[0].bot.ref == "b:7" and pairs(db, "draft")[0].human.conv == pairs(db, "draft")[0].bot.conv


def test_flags_pair_with_her_unflagged_line_that_week_with_weight_three(db):
    p = pairs(db, "flag")[0]
    assert p.weight == 3.0 and p.bot.speaker == p.human.speaker
    assert (p.human.ref, p.bot.ref) == ("c:9", "c:13")


def test_the_bank_test_lock_and_machine_rows_are_excluded(db, bank):
    m = export_manifest(db, bank)
    assert m["excluded"]["test_lock"] == 2 and m["excluded"]["machine"] == 3


def test_splits_by_cut_and_the_newest_twenty_percent(db):
    assert split_counts(db) == {"train": 8, "holdout_time": 2, "after_cut": 3, "holdout_flags": 1}


def test_both_sides_are_masked_and_normalized(db):
    assert all("Belra" not in s.text and s.text == s.text.lower().replace("[name]", "[NAME]") for s in sides(db))
    assert {s.text for s in sides(db)} >= {"[NAME]s quokka", "thats lovely, [NAME]", "[NAME] you there"}


def test_explicit_lines_are_kept_and_marked(db):
    assert any(p.human.explicit for p in export_rows(db))
    assert {s.ref for s in sides(db) if s.explicit} == {"c:12"}


def test_out_inside_a_checkout_or_the_data_dir_is_refused(db, capsys, monkeypatch):
    monkeypatch.setattr(Path, "mkdir", lambda *a, **k: pytest.fail("it made a folder there"))
    for out in (REPO / "x", db.root / "x", db.root):
        assert cli(db, "--out", str(out)) == 2
        assert "picker export: --out" in capsys.readouterr().err
    assert not (REPO / "x").exists() and not (db.root / "x").exists()


def test_manifest_holds_counts_only(db):
    out, _ = run_export(db)
    assert not TEXT_RE.search((out / "manifest.json").read_text())


# -- the splits ----------------------------------------------------------------------------------

def test_the_constants():
    assert (pd.MEMBER_SHARE_MAX, pd.FLAG_WEIGHT, pd.HOLDOUT_TIME, pd.GAP_S, pd.ANSWER_S,
            pd.BENCH_PROMPTS, pd.EVEN_SHARES) == (0.03, 3.0, 0.20, 1800.0, 180.0, 200, 3)


def test_the_newest_conversation_is_the_one_that_began_last(empty):
    """Member 111's chat began first and has the last line of all; 115's began last."""
    for i in range(5):
        empty.talk(111 + i, T0 + 1000 * i)
    empty.talk(111, CUT - 1000)
    held = [p for p in export_rows(empty) if p.split == "holdout_time"]
    assert {member_of(empty, p.bot.ref) for p in held} == {115}


def member_of(db, ref) -> int:
    """Whose conversation with him a private line, or a draft's line, is in; else its channel
    and session, read from the stored rows."""
    if ref.startswith("b:"):
        return member_of(db, json.loads(db.conn.execute("SELECT refs FROM bakeoff_turn WHERE id=?",
                                                        (ref[2:],)).fetchone()[0])[0])
    if ref.startswith("c:"):
        channel, a, b, session = db.conn.execute(
            "SELECT channel, from_guid, to_guid, session_id FROM chat_line WHERE id=?", (ref[2:],)).fetchone()
        return (b if a == HUMAN else a) if channel == "whisper" else (channel, session)
    channel, = db.conn.execute("SELECT channel FROM discord_message WHERE id=?", (ref[2:],)).fetchone()
    return int(channel[3:]) if channel.startswith("dm:") else channel


def time_of(db, ref) -> float:
    if ref.startswith("b:"):
        return db.conn.execute("SELECT ts FROM bakeoff_turn WHERE id=?", (ref[2:],)).fetchone()[0]
    table = "chat_line" if ref.startswith("c:") else "discord_message"
    return db.conn.execute(f"SELECT ts FROM {table} WHERE id=?", (ref[2:],)).fetchone()[0]


@pytest.fixture
def busy(empty):
    """Two weeks of talk that crosses the cut everywhere it can: whispers and DMs with the same
    members, guild sessions, drafts and flags on both sides, a stretch that spans the cut."""
    rng = random.Random(7)
    said = []
    for m in range(110, 122):
        for start in (T0 - 5 * DAY + (m - 110) * 30000, T0 + (m - 110) * 5000, LATE + (m - 110) * 400):
            said += [(m, r) for r in empty.talk(m, start, n=3)]
        said += [(m, r) for r in empty.talk(m, T0 + 90000 + (m - 110) * 300, n=2, channel=f"dm:{m}")]
        said += [(m, r) for r in empty.talk(m, CUT - 60, n=3)]
    for m in (122, 123):  # met just before the cut, in both media
        said += [(m, r) for r in empty.talk(m, CUT - 0.1 * DAY, n=3)]
        said += [(m, r) for r in empty.talk(m, CUT - 0.05 * DAY, n=3, channel=f"dm:{m}")]
    for k in range(8):
        at = T0 - 2 * DAY + k * 0.75 * DAY
        sid = empty.store.start_session(at)
        for i in range(6):
            m = 110 + (k + i) % 12
            empty.say(at + 100 * i, 110 + (k + i + 1) % 12, "Hello all.", channel="guild", session=sid)
            said.append((m, empty.say(at + 100 * i + 10, m, "How lovely.", channel="guild", session=sid)))
            empty.say(at + 100 * i + 20, HUMAN, "yeah", channel="guild", session=sid)
    hers = [r for _, r in said if member_line(empty, r)]
    for r in rng.sample(hers, 80):
        channel = f"dm:{member_of(empty, r)}" if r[0] == "d" else empty.conn.execute(
            "SELECT channel FROM chat_line WHERE id=?", (r[2:],)).fetchone()[0]
        empty.draft(r, "A raw draft.", channel=channel)
    for r in rng.sample(hers, 40):
        empty.flag(r)
    return empty


def member_line(db, ref) -> bool:
    table, column = ("chat_line", "from_guid") if ref[0] == "c" else ("discord_message", "author")
    return db.conn.execute(f"SELECT {column} FROM {table} WHERE id=?", (ref[2:],)).fetchone()[0] != HUMAN


def test_nothing_leaks_between_the_splits(busy):
    rows = export_rows(busy)
    assert {(p.source, p.split) for p in rows} == {
        ("slot", "train"), ("slot", "holdout_time"), ("slot", "after_cut"), ("draft", "train"),
        ("draft", "holdout_time"), ("draft", "gate_only"), ("flag", "train"), ("flag", "holdout_time"),
        ("flag", "holdout_flags")}
    talks, ids, refs = defaultdict(set), defaultdict(set), defaultdict(set)
    for p in rows:
        late = p.split in ("after_cut", "holdout_flags", "gate_only")
        for s in (p.human, p.bot):
            assert (time_of(busy, s.ref) >= CUT) == late, (p.id, p.split)
            assert s.ts == time_of(busy, s.ref)
            talks[p.split].add(member_of(busy, s.ref))
            ids[p.split].add(s.conv)
            # a draft and the line it became are one answer: they share a split too
            refs[s.ref].add(p.split)
            if s.ref.startswith("b:"):
                sent = json.loads(busy.conn.execute("SELECT refs FROM bakeoff_turn WHERE id=?",
                                                    (s.ref[2:],)).fetchone()[0])
                refs[sent[0]].add(p.split)
    assert talks["train"] and talks["holdout_time"]
    assert not talks["train"] & talks["holdout_time"]
    assert not ids["train"] & ids["holdout_time"]
    # a late draft may stand beside a late line that is a side of its own; no late line trains
    assert not {r: s for r, s in refs.items() if len(s - {"gate_only"}) > 1}
    assert len({p.id for p in rows}) == len(rows)


def test_a_flag_is_split_by_its_lines_time(empty):
    """Both lines are from before the cut, the flag from after it."""
    empty.say(T0 + 10, 103, "Hello there.")
    line = empty.say(T0 + 20, 103, "As an old friend, I'd be delighted.")
    empty.flag(line, ts=LATE)
    assert [(p.bot.ref, p.split) for p in pairs(empty, "flag")] == [(line, "train")]


def test_a_flag_takes_no_partner_from_another_split(empty, bank):
    """Her only other line that week opens the newest conversation, which is held out."""
    sid = empty.store.start_session(T0)
    line = empty.say(T0, 103, "As your companion, I am here.", channel="guild", session=sid)
    empty.flag(line)
    for i in range(3):
        empty.talk(111 + i, T0 + 1000 * (i + 1))
    empty.talk(103, T0 + 9000)
    m = export_manifest(empty, bank)
    assert m["counts"] == {"slot": {"train": 3, "holdout_time": 1}} and m["excluded"]["no_partner"] == 1


def test_a_flagged_line_after_the_cut_is_in_no_slot_pair(empty):
    refs = empty.talk(103, LATE, n=3)
    empty.flag(refs[1])
    rows = export_rows(empty)
    flag = next(p for p in rows if p.source == "flag")
    assert flag.split == "holdout_flags" and flag.bot.ref == refs[1]
    slots = [p for p in rows if p.source == "slot"]
    assert len(slots) == 1 and slots[0].split == "after_cut"
    assert not {flag.human.ref, flag.bot.ref} & {s.ref for p in slots for s in (p.human, p.bot)}


def test_late_drafts_are_for_the_gate_only(empty, bank):
    """Against his nearest line from after the cut, whatever he said before it."""
    old = empty.talk(101, T0)
    early = empty.draft(old[1], "A raw draft.")
    refs = empty.talk(101, LATE, n=2)
    late = empty.draft(refs[3], "A later raw draft.")
    alone = empty.say(LATE + 10, 102, "Hello.")
    empty.say(CUT - 10, HUMAN, "ok sure", member=102)
    empty.draft(alone, "Nobody answered this one.")
    rows = {p.bot.ref: p for p in pairs(empty, "draft")}
    assert {r: p.split for r, p in rows.items()} == {early: "train", late: "gate_only"}
    assert rows[late].human.ref in (refs[2], refs[4]) and rows[late].bot.text == "a later raw draft"
    m = export_manifest(empty, bank)
    assert m["counts"]["draft"] == {"train": 1, "gate_only": 1} and m["excluded"]["no_partner"] == 1


def test_a_late_draft_in_the_banks_test_split_is_left_out_too(empty, bank):
    """The lock comes before the cut."""
    empty.draft(empty.talk(LOCKED, LATE)[1], "A raw draft.")
    m = export_manifest(empty, bank)
    assert m["counts"] == {} and m["excluded"]["test_lock"] == 2  # the slot pair and the draft


def test_the_manifest_reports_the_size_of_holdout_time(empty, bank):
    for i in range(4):
        empty.talk(111 + i, T0 + 1000 * i)
    empty.talk(115, T0 + 9000, n=3)
    assert export_manifest(empty, bank)["holdout_time"] == {
        "pairs": 3, "members": 1, "conversations": 1, "began_from": T0 + 9000}


def test_the_manifest_holds_the_seed_and_each_splits_window(busy, bank):
    m = export_manifest(busy, bank)
    times = defaultdict(list)
    for p in export_rows(busy):
        times[p.split] += [time_of(busy, p.human.ref), time_of(busy, p.bot.ref)]
    assert m.get("seed") == "s" and m.get("windows") == {k: [min(v), max(v)] for k, v in times.items()}
    assert m["windows"]["train"][1] < CUT <= m["windows"]["after_cut"][0]


def test_an_empty_split_has_no_window(empty, bank):
    refs = empty.talk(101, T0)
    m = export_manifest(empty, bank)
    assert m.get("windows") == {"train": [time_of(empty, refs[1]), time_of(empty, refs[2])],
                                "holdout_time": None, "after_cut": None, "holdout_flags": None,
                                "gate_only": None}
    assert m["holdout_time"]["began_from"] is None


def test_a_late_pair_whose_context_reaches_back_over_the_cut_is_marked(empty, bank):
    """102 has only talked since; 103's first two answers show a line from before, her later two four
    lines from after it. One side is enough: his second answer to 103 shows late lines only, and so
    does 107's answer, which is paired with an earlier one of his."""
    for m in (101, 103, 107):
        empty.talk(m, T0)
    one, new = empty.talk(101, LATE), empty.talk(102, LATE, n=3)
    old = empty.talk(103, LATE, n=4)
    empty.say(LATE, 107, "Hello again.")
    for i in range(3):
        empty.say(LATE + 10 + i, HUMAN, f"ok sure {i}", member=107)
    his_only = empty.say(LATE + 20, 107, "How lovely.")
    empty.say(T0, 104, "Hello.")
    flagged = []
    for m in (104, 106):
        empty.say(LATE, m, "Hello again.")
        flagged.append(empty.say(LATE + 50, m, "As your companion, I am here."))
        empty.flag(flagged[-1])
    marked = {p.bot.ref: p.context_crosses_cut for p in export_rows(empty)}
    late = {**dict.fromkeys((one[1], old[1], old[3], his_only, flagged[0]), True),
            **dict.fromkeys((*new[1::2], old[5], old[7], flagged[1]), False)}
    assert {r: marked[r] for r in late} == late
    assert not any(v for r, v in marked.items() if r not in late) and len(marked) == len(late) + 3
    assert export_manifest(empty, bank).get("context_crosses_cut") == {
        "after_cut": 4, "holdout_flags": 1, "gate_only": 0}


# -- the bank's test lock ------------------------------------------------------------------------

def test_the_lock_covers_dms_sessions_flags_and_partners(empty, bank):
    sid = empty.store.start_session(T0)
    write_bank(empty.root, [{"turn": 902, "conversation": f"private:{LOCKED}"},
                            {"turn": 903, "conversation": f"guild#{sid}"},
                            {"turn": 904, "conversation": "a key the corpus no longer gives"}])
    locked = empty.talk(LOCKED, T0 + 100, channel=f"dm:{LOCKED}")          # 1: a slot pair
    empty.say(T0 + 200, 101, "Hello all.", channel="guild", session=sid)
    seen = empty.say(T0 + 210, 102, "How lovely.", channel="guild", session=sid)
    empty.say(T0 + 220, HUMAN, "yeah", channel="guild", session=sid)       # 2: a game slot pair
    empty.draft(seen, "A raw draft.", channel="guild")                    # 3: a draft
    empty.flag(locked[1])                                                 # 4: a flagged line
    out = empty.say(T0 + 300, 102, "As your companion, I am here.")       # her only partner is locked
    empty.flag(out)
    empty.say(T0 + 400, HUMAN, "u around", member=101)
    empty.draft(empty.say(T0 + 410, 101, "Hello."), "A raw draft.", ident=904)  # 5: a turn by its id
    empty.say(T0 + 420, HUMAN, "ok sure", member=101)                          # 6: and its slot pair
    m = export_manifest(empty, bank)
    assert m["excluded"]["test_lock"] == 6 and m["excluded"]["no_partner"] == 1
    assert export_rows(empty) == []


def test_the_test_split_must_be_the_one_the_bank_wrote(db, bank, capsys):
    (bank / "test.jsonl").write_text("", encoding="utf-8")
    out = db.out()
    assert cli(db, "--out", str(out)) == 2
    assert "changed since it was built" in capsys.readouterr().err and not out.exists()


# -- the member cap ------------------------------------------------------------------------------

def crowd(db, sizes, held=(1,)):
    """A whisper conversation per number, with that many slot pairs: members 200.. in `train`, then
    `held`, members 500.. who began last (the newest 20%)."""
    assert round(0.2 * (len(sizes) + len(held))) == len(held)
    start = T0 - 3 * DAY
    for i, n in enumerate(sizes):
        db.talk(200 + i, start + 1000 * i, n=n)
    for i, n in enumerate(held):
        db.talk(500 + i, start + 1000 * (len(sizes) + i), n=n)


def bot_side(db, rows, split) -> Counter:
    """member -> her pairs in a split, by the stored rows."""
    return Counter(member_of(db, p.bot.ref) for p in rows if p.split == split)


def test_one_quiet_member_costs_the_others_nothing(empty, bank, capsys):
    crowd(empty, [30] * 33 + [1], held=[1] * 8)
    assert bot_side(empty, export_rows(empty), "train") == {**{200 + i: 30 for i in range(33)}, 233: 1}
    m = export_manifest(empty, bank)
    assert m["excluded"]["member_cap"] == 0
    assert m["member_cap"] == {
        "members": 34, "pairs": 991, "limit": 88, "removed": 0,  # 88 = ceil(3 * 991 / 34)
        "largest_share": {"train": round(30 / 991, 4), "holdout_time": 0.125, "after_cut": 0.0,
                          "holdout_flags": 0.0, "gate_only": 0.0}}
    assert cli(empty) == 0 and "warning" not in capsys.readouterr().err


def test_a_crowds_loudest_member_keeps_three_percent(empty, bank, capsys):
    """151 members, one with 20% of the pairs: she keeps 3% of the count before trimming."""
    crowd(empty, [150] + [4] * 150, held=[1] * 38)
    kept = bot_side(empty, export_rows(empty), "train")
    assert kept == {200: 22, **{201 + i: 4 for i in range(150)}}  # floor(0.03 * 750)
    m = export_manifest(empty, bank)
    assert m["excluded"]["member_cap"] == 128
    assert {k: m["member_cap"][k] for k in ("members", "pairs", "limit", "removed")} == {
        "members": 151, "pairs": 750, "limit": 22, "removed": 128}
    assert m["member_cap"]["largest_share"]["train"] == round(22 / 622, 4)
    assert cli(empty) == 0 and "warning" not in capsys.readouterr().err


def test_among_five_members_three_even_shares_are_kept_newest_first(empty, bank, capsys):
    """Her 30 slot pairs and 10 drafts, against four members with one pair each."""
    crowd(empty, [30, 1, 1, 1, 1])
    hers = [f"c:{i}" for i, in empty.conn.execute("SELECT id FROM chat_line WHERE from_guid=200 ORDER BY ts")]
    drafts = [empty.draft(r, "A raw draft.") for r in hers[:10]]
    rows = [p for p in export_rows(empty) if p.split == "train"]
    assert bot_side(empty, rows, "train") == {200: 27, 201: 1, 202: 1, 203: 1, 204: 1}  # ceil(3 * 44 / 5)
    kept = {p.bot.ref for p in rows}
    assert set(hers[10:]) <= kept and not kept & {*hers[:6], *drafts[:6]}
    m = export_manifest(empty, bank)
    assert m["excluded"]["member_cap"] == 13
    assert m["member_cap"] == {
        "members": 5, "pairs": 44, "limit": 27, "removed": 13,
        "largest_share": {"train": round(27 / 31, 4), "holdout_time": 1.0, "after_cut": 0.0,
                          "holdout_flags": 0.0, "gate_only": 0.0}}
    assert cli(empty) == 0
    err = capsys.readouterr().err
    assert "one of 5 members holds 87.1% of train" in err
    assert "removed 13 of 44 train pairs (29.5%)" in err and not TEXT_RE.search(err)


def test_the_holdouts_are_never_trimmed_and_take_nothing_from_train(empty, bank):
    crowd(empty, [30] + [1] * 11, held=[30, 1, 1])
    late = empty.talk(200, LATE, n=30)
    empty.flag(late[1])
    rows = export_rows(empty)
    assert bot_side(empty, rows, "train") == {200: 11, **{201 + i: 1 for i in range(11)}}  # ceil(3 * 41 / 12)
    assert bot_side(empty, rows, "holdout_time") == {500: 30, 501: 1, 502: 1}
    flag, = (p for p in rows if p.split == "holdout_flags")
    free = {*late[1::2]} - {flag.bot.ref, flag.human.ref}
    assert {p.bot.ref for p in rows if p.split == "after_cut"} == free and len(free) == 28
    m = export_manifest(empty, bank)
    assert m["excluded"]["member_cap"] == m["member_cap"]["removed"] == 19
    assert m["member_cap"]["largest_share"] == {
        "train": 0.5, "holdout_time": 0.9375, "after_cut": 1.0, "holdout_flags": 1.0, "gate_only": 0.0}


@pytest.mark.parametrize("sizes, held, warned", [
    ([2] * 10, 2, []), ([2] * 9, 2, ["holds 11.1%"]),                      # above 10%, not at it
    ([24, 1, 1, 1, 1], 1, ["holds"]), ([26, 1, 1, 1, 1], 1, ["holds", "removed 8 of 30"])])  # 25%: 7 of 28
def test_the_cap_warns_above_its_limits_only(empty, capsys, sizes, held, warned):
    crowd(empty, sizes, held=[1] * held)
    assert cli(empty) == 0
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == len(warned) and all(w in x for w, x in zip(warned, lines))


def test_a_set_without_train_pairs_is_exported(empty, bank):
    empty.talk(101, LATE)
    assert export_manifest(empty, bank)["member_cap"] == {
        "members": 0, "pairs": 0, "limit": 0, "removed": 0,
        "largest_share": {"train": 0.0, "holdout_time": 0.0, "after_cut": 1.0, "holdout_flags": 0.0,
                          "gate_only": 0.0}}


# -- what is paired ------------------------------------------------------------------------------

def game(db, *said, at=T0):
    """(seconds after `at`, speaker) lines in guild chat, one session; their refs."""
    sid = db.store.start_session(at)
    return [db.say(at + s, who, f"line {s}", channel="guild", session=sid) for s, who in said]


def slot_refs(db):
    return {(p.human.ref, p.bot.ref) for p in pairs(db, "slot")}


def test_a_game_slot_answers_the_same_line(empty):
    a = game(empty, (0, 101), (10, 102), (20, HUMAN))              # both after 101's line
    b = game(empty, (1000, 101), (1010, HUMAN), (1020, 102))       # his first
    game(empty, (2000, 101), (2010, 102), (2020, 103), (2030, 104), (2201, HUMAN))  # only 104 is near
    c = game(empty, (3000, 101), (3010, 102), (3020, 103), (3030, HUMAN))  # his and 103's: after 102's
    assert slot_refs(empty) == {(a[2], a[1]), (b[1], b[2]), (c[3], c[2])}


def test_a_game_answer_is_within_three_minutes_and_never_answers_itself(empty):
    game(empty, (0, 101), (10, 102), (181, HUMAN))                 # his is 181 s after 101's line
    game(empty, (1000, HUMAN), (1010, 102), (1020, HUMAN))         # his own line opened it
    game(empty, (2000, 102), (2010, 102), (2020, HUMAN))           # her own line opened it
    assert slot_refs(empty) == set()
    edge = game(empty, (3000, 101), (3010, 102), (3180, HUMAN))    # 180 s is still inside
    assert slot_refs(empty) == {(edge[2], edge[1])}


def test_a_private_slot_needs_one_stretch_and_uses_a_line_once(empty):
    first = empty.talk(101, T0)
    empty.say(T0 + 40 + 1801, 101, "Hello, are you there?")        # another stretch
    refs = empty.talk(102, T0 + 100, n=4)
    assert slot_refs(empty) == {(first[2], first[1])} | {(refs[i + 1], refs[i]) for i in (1, 3, 5, 7)}


def test_no_pair_straddles_the_cut(empty):
    empty.say(CUT - 50, HUMAN, "u around", member=101)
    empty.say(CUT - 20, 101, "Hello.")
    empty.say(CUT + 20, HUMAN, "ok sure", member=101)
    game(empty, (0, 102), (30, 101), (70, HUMAN), at=CUT - 50)
    assert export_rows(empty) == []


def test_a_drafts_partner_is_from_before_the_cut(empty):
    his = empty.say(CUT - 500, HUMAN, "u around", member=101)
    draft = empty.draft(empty.say(CUT - 20, 101, "Hello."), "A raw draft.")
    empty.say(CUT + 10, HUMAN, "ok sure", member=101)
    assert [(p.human.ref, p.bot.ref) for p in export_rows(empty)] == [(his, draft)]


def test_machine_text_is_no_side_and_no_context(empty):
    empty.say(T0, HUMAN, "Recount - Damage Done", member=101)
    empty.say(T0 + 20, 101, "Is that yours?")
    empty.say(T0 + 40, HUMAN, "1. Rab 5000 (50%)", member=101)
    assert export_rows(empty) == []
    empty.say(T0 + 60, HUMAN, "ok sure", member=101)
    empty.say(T0 + 80, 101, "How lovely.")
    p, = pairs(empty, "slot")
    assert (p.human.context, p.bot.context) == (("is that yours",), ("is that yours", "ok sure"))


def test_a_draft_is_the_first_generation_and_never_a_silence(empty):
    one, two = empty.talk(101, T0)[1], empty.talk(102, T0 + 500)[1]
    empty.draft(one, "The first draft.", sent="The sent draft.")
    empty.draft(two, "(nothing)", sent="The sent draft.")
    assert [p.bot.text for p in pairs(empty, "draft")] == ["the first draft"]


def test_a_drafts_partner_is_his_nearest_line(empty):
    refs = empty.talk(101, T0, n=4)
    draft = empty.draft(refs[5], "A raw draft.")
    empty.say(T0 + 101, HUMAN, "someone else", member=102)
    assert [(p.human.ref, p.bot.ref) for p in pairs(empty, "draft")] == [(refs[4], draft)]


def test_a_drafts_context_is_the_lines_before_its_turn(empty):
    """Same-second ties follow corpus.read_lines (c:10 sorts before c:9), and no line of the
    turn itself is shown."""
    for i in range(6):
        empty.say(T0 + i, HUMAN if i % 2 else 101, f"Heard {i}.", member=101)
    empty.say(T0 + 50, 102, "Another chat.")
    empty.say(T0 + 60, 102, "Another chat again.")
    nine = empty.say(T0 + 100, 101, "The line it became.")
    ten = empty.say(T0 + 100, HUMAN, "Typed that second.", member=101)
    own = empty.say(T0 + 100, 101, "Its second line.")
    empty.say(T0 + 130, HUMAN, "Later.", member=101)
    assert (nine, ten, own) == ("c:9", "c:10", "c:11")
    draft = empty.draft(nine, "A raw draft.")
    with empty.store.transaction():
        capture.add_ref(empty.conn, int(draft[2:]), line_id=11, discord_id=None)
    p, = pairs(empty, "draft")
    assert p.bot.context == ("heard 3", "heard 4", "heard 5", "typed that second")
    assert p.bot.channel == "whisper" and p.bot.ts == T0 + 100


def test_a_draft_needs_its_own_line_in_the_corpus(empty, bank):
    """A voiced whisper's draft was written to be spoken; another group's party chat was never
    his to read."""
    voiced = empty.talk(101, T0)[1]
    empty.draft(voiced, "A raw draft.")
    sid = empty.store.start_session(T0)
    empty.say(T0 + 500, HUMAN, "u around", channel="party", session=sid)
    far = empty.say(T0 + 510, 102, "Hello.", channel="party", session=sid)
    empty.draft(far, "A raw draft.", channel="party")
    with empty.store.transaction():
        empty.conn.execute("INSERT INTO voice_line(speak_id, line_id, room, state, ts) "
                           "VALUES ('r.1',?,'whisper','done',?)", (voiced[2:], T0))
        empty.conn.execute("UPDATE chat_line SET audience='[]' WHERE id=?", (far[2:],))
    m = export_manifest(empty, bank)
    assert m["excluded"]["draft_line"] == 2 and "draft" not in m["counts"]


def test_drafts_cover_every_channel_with_its_tag(empty):
    empty.post(T0, HUMAN, "u around", channel="general")
    line = empty.post(T0 + 10, 101, "Hello.", channel="general")
    dm = empty.talk(102, T0 + 100, channel="dm:102")[1]
    empty.draft(line, "A raw draft.", channel="discord:general")
    empty.draft(dm, "A raw draft.", channel="dm:102")
    assert {p.bot.channel for p in pairs(empty, "draft")} == {"discord", "dm"}


def test_a_flags_partner_is_unflagged_that_week_in_her_conversation_first(empty):
    old = empty.say(T0 - 7 * DAY, 103, "Last week's line.")
    sid = empty.store.start_session(T0)
    empty.say(T0 + 5, 103, "Said to the guild.", channel="guild", session=sid)
    near = [empty.say(T0 + 10 + i, 103, f"Hello {i}.") for i in range(3)]
    a, b = empty.say(T0 + 20, 103, "As your companion, yes."), empty.say(T0 + 21, 103, "As a friend, no.")
    empty.flag(a), empty.flag(b)
    seen = set()
    for seed in "abcdefgh":
        rows = pairs(empty, "flag", seed=seed)
        assert {p.bot.ref for p in rows} == {a, b}
        seen |= {p.human.ref for p in rows}
    assert seen == set(near) and old not in seen


def test_no_flags_export_cleanly(empty, bank):
    empty.talk(101, T0)
    m = export_manifest(empty, bank)
    assert m["flags"] == 0 and m["counts"] == {"slot": {"train": 1}}
    empty.conn.execute("DROP TABLE owner_flag")
    assert export_manifest(empty, bank)["flags"] == 0


def test_a_flag_whose_line_is_gone_is_counted(empty, bank):
    empty.talk(101, T0)
    line = empty.post(T0 + 500, 101, "Hello.", channel="general")
    empty.flag(line)
    with empty.store.transaction():
        empty.conn.execute("UPDATE discord_message SET deleted=? WHERE id=?", (T0 + 600, line[2:]))
    m = export_manifest(empty, bank)
    assert m["flags"] == 1 and m["excluded"]["flag_line"] == 1 and "flag" not in m["counts"]


def test_a_line_of_marks_alone_is_no_side(empty, bank):
    empty.say(T0, HUMAN, "u around", member=101)
    empty.say(T0 + 20, 101, "?!")
    empty.say(T0 + 40, HUMAN, "ok", member=101)
    m = export_manifest(empty, bank)
    assert m["excluded"]["empty"] == 1 and m["counts"] == {}


# -- what is written -----------------------------------------------------------------------------

def test_context_is_masked_and_nobody_is_named_by_guid(empty):
    empty.say(T0, HUMAN, "Belra, Nightfall is in Ashford!", member=102)
    empty.say(T0 + 20, 102, "Is it?")
    empty.say(T0 + 40, HUMAN, "Yes.", member=102)
    out, _ = run_export(empty)
    p, = read_rows(out)
    assert p.bot.context == ("[NAME], [GUILD] is in [PLACE]",)
    assert p.human.context == ("[NAME], [GUILD] is in [PLACE]", "is it")
    assert (p.human.words, p.bot.words, p.human.channel, p.weight) == (1, 2, "whisper", 1.0)
    assert p.human.speaker != p.bot.speaker and p.human.conv == p.bot.conv
    assert not p.human.explicit and not p.bot.explicit  # "Yes." breaks another blind rule only
    said = json.loads((out / "pairs_local.jsonl").read_text(encoding="utf-8"))
    assert not any("102" in str(said[s][k]) for s in ("human", "bot") for k in ("conv", "speaker", "channel"))


def test_bench_prompts_are_the_newest_reply_turns(empty, monkeypatch):
    monkeypatch.setattr(pd, "BENCH_PROMPTS", 2)
    lines = [empty.talk(101 + i, T0 + 100 * i)[1] for i in range(4)]
    ids = [empty.draft(r, "A raw draft.") for r in lines]
    empty.draft(empty.talk(106, T0 + 900)[1], "A raw draft.", kind="open")
    empty.draft(empty.talk(LOCKED, T0 + 950)[1], "A raw draft.")
    out, _ = run_export(empty)
    rows = [json.loads(x) for x in (out / "bench_prompts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows == [{"id": ids[i], "messages": [{"role": "user", "content": f"prompt {lines[i]} 0"}],
                     "options": OPTIONS} for i in (3, 2)]


def test_what_the_mask_left_is_counted_and_warned_of(empty, bank, capsys):
    """One pair: c:2 against c:3. A text counts once and a context once, as whole if any name in it
    is; "Rab" is too short to count in "rabbit"."""
    empty.say(T0, HUMAN, "belra2 u around", member=101)
    empty.say(T0 + 20, 101, "Bel'ra is in Nightfallen.")
    empty.say(T0 + 40, HUMAN, "ok ashfordian rabbit, lil'Belra", member=101)
    assert export_manifest(empty, bank).get("unmasked") == {
        "name": {"whole": 2, "glued": 2}, "guild": {"whole": 0, "glued": 2},
        "place": {"whole": 0, "glued": 1}}
    assert cli(empty) == 0
    warning, = (x for x in capsys.readouterr().err.splitlines() if "still hold" in x)
    assert "name 2 whole, 2 glued; guild 0 whole, 2 glued; place 0 whole, 1 glued" in warning
    assert "whole is the number that matters" in warning and "glued is only a hint" in warning
    assert not any(w in warning.casefold() for w in ("belra", "nightfall", "ashford"))


def test_a_clean_set_has_nothing_left_unmasked(db, bank, capsys):
    clean = {"whole": 0, "glued": 0}
    assert export_manifest(db, bank).get("unmasked") == {"name": clean, "guild": clean, "place": clean}
    assert cli(db) == 0 and "still hold" not in capsys.readouterr().err


def test_the_preset_is_the_live_one(empty):
    out, _ = run_export(empty)
    preset = json.loads((out / "preset.json").read_text(encoding="utf-8"))
    assert preset == {"model": load_config(empty.root / "mind.toml").models.live, "think": LIVE.think,
                      "options": {**LIVE.options, "stop": list(LIVE.options["stop"])}}


def test_the_manifest_counts_and_digests(db, bank):
    out, m = run_export(db)
    assert m["version"] == out.name and m["cut"] == CUT and m["bank"] == "v1"
    assert m["counts"] == {"slot": {"holdout_time": 1}, "draft": {"train": 1}, "flag": {"train": 1}}
    assert (m["his_lines"], m["members"], m["flags"]) == (2, 3, 1)
    assert set(m["excluded"]) == {"test_lock", "machine", "member_cap", "draft_line", "flag_line",
                                  "no_partner", "empty"}
    names = {"pairs_local.jsonl", "bench_prompts.jsonl", "preset.json"}
    assert m["files"] == {n: hashlib.sha256((out / n).read_bytes()).hexdigest() for n in names}
    assert {p.name for p in out.iterdir()} == names | {"manifest.json"}


def test_the_same_seed_and_data_give_the_same_files(db):
    assert run_export(db)[1]["files"] == run_export(db)[1]["files"] != run_export(db, seed="t")[1]["files"]


# -- where it may go, and when it refuses --------------------------------------------------------

def cli(db, *args, cut="2026-11-06"):
    extra = [] if "--out" in args else ["--out", str(db.out())]
    return main(["turing", "picker", "export", "--data-dir", str(db.root), "--cut", cut,
                 "--bank-version", "v1", *extra, *args])


def checkout(path: Path, *, worktree=False) -> Path:
    path.mkdir(parents=True)
    if worktree:
        (path / ".git").write_text("gitdir: elsewhere\n")
    else:
        (path / ".git").mkdir()
    return path


def test_a_checkouts_picker_data_is_the_only_place_inside_it(tmp_path):
    repo = checkout(tmp_path / "repo")
    tree = checkout(repo / "worktrees" / "one", worktree=True)
    data = tmp_path / "data"
    for top in (repo, tree):
        assert pd.check_out(top / "picker-data" / "datasets" / "v", data) == \
            (top / "picker-data" / "datasets" / "v").resolve()
        for bad in (top, top / "x", top / "picker-data", top / "picker-data" / ".." / "mind",
                    top / "mind" / "picker-data" / "v", top / "picker-data-2" / "v"):
            with pytest.raises(pd.Refused, match="checkout"):
                pd.check_out(bad, data)


def test_a_link_out_of_picker_data_is_followed(tmp_path):
    repo = checkout(tmp_path / "repo")
    (repo / "mind").mkdir()
    (repo / "picker-data").mkdir()
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(repo / "mind"), str(repo / "picker-data" / "v"))
    else:
        os.symlink(repo / "mind", repo / "picker-data" / "v", target_is_directory=True)
    with pytest.raises(pd.Refused, match="checkout"):
        pd.check_out(repo / "picker-data" / "v", tmp_path / "data")


def test_picker_data_is_ignored_by_git():
    rules = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "/*" in rules and not [r for r in rules if r.startswith("!/picker-data")]


def test_a_folder_with_files_is_left_alone(db, capsys):
    out = db.out()
    out.mkdir()
    (out / "manifest.json").write_text("{}")
    assert cli(db, "--out", str(out)) == 2 and "not empty" in capsys.readouterr().err
    assert (out / "manifest.json").read_text() == "{}"


@pytest.mark.parametrize("local", [None, "guild_names = [", 'explicit = ["zork"]\n',
                                   'guild_names = []\nexplicit = ["zork"]\n',
                                   'guild_names = ["Nightfall"]\n',
                                   'guild_names = ["Nightfall"]\nexplicit = [" "]\n'],
                         ids=["missing", "unreadable", "no_guild_key", "no_guild", "no_explicit_key",
                              "blank_explicit"])
def test_unusable_word_lists_refuse_the_export(db, capsys, local):
    path = db.root / "turing" / "blind.toml"
    path.unlink()
    if local is not None:
        path.write_text(local, encoding="utf-8")
    out = db.out()
    assert cli(db, "--out", str(out)) == 2
    assert "turing/blind.toml" in capsys.readouterr().err and not out.exists()


@pytest.mark.parametrize("places, warned", [("places = []", True), ("", True), ('places = ["Ashford"]', False)],
                         ids=["empty", "no_key", "listed"])
def test_no_listed_places_is_exported_with_a_warning(db, capsys, places, warned):
    (db.root / "turing" / "blind.toml").write_text(
        f'guild_names = ["Nightfall"]\nexplicit = ["zork"]\n{places}\n', encoding="utf-8")
    out = db.out()
    assert cli(db, "--out", str(out)) == 0 and len(read_rows(out)) == 3
    err = capsys.readouterr().err
    assert ("lists no places: only the US members' home states are masked; no town is" in err) == warned
    assert "Ashford" not in err and "home towns" not in err


@pytest.mark.parametrize("listed, warned", [("owner_life = []", True), ("", True),
                                            ('owner_life = ["quillonfarm"]', False)], ids=["empty", "no_key", "listed"])
def test_an_empty_list_of_the_owners_private_life_is_said(db, capsys, listed, warned):
    """The list screens what an outside judge is shown; no pair is left out for it, and the warning says both."""
    (db.root / "turing" / "blind.toml").write_text(
        f'guild_names = ["Nightfall"]\nplaces = ["Ashford"]\nexplicit = ["zork"]\n{listed}\n', encoding="utf-8")
    out = db.out()
    assert cli(db, "--out", str(out)) == 0 and len(read_rows(out)) == 3
    said = [x for x in capsys.readouterr().err.splitlines() if "owner_life" in x]
    assert len(said) == warned
    assert all("the owner's private life" in x and "blind set" in x and "this export" in x
               and "quillonfarm" not in x for x in said)


def test_the_command_prints_counts_and_no_text(db, capsys):
    out = db.out()
    assert cli(db, "--out", str(out)) == 0
    said = capsys.readouterr()
    assert "3 pairs" in said.out and "holdout_time: 1 pairs, 1 members" in said.out
    assert not TEXT_RE.search(said.out + said.err)
    assert len(read_rows(out)) == 3


def test_a_missing_bank_or_database_is_refused(db, capsys, tmp_path_factory):
    assert cli(db, "--bank-version", "v9") == 2 and "no bank version v9" in capsys.readouterr().err
    db.root = tmp_path_factory.mktemp("nothing")
    assert cli(db) == 2 and "no mind.db" in capsys.readouterr().err


def test_the_picker_command_loads_only_when_asked():
    """picker_cli's modules import cli at their top, so cli may import it only inside an action."""
    tree = ast.parse((REPO / "mind/leeroy_mind/turing/cli.py").read_text(encoding="utf-8"))

    def names(nodes):
        return {a.name for n in nodes if isinstance(n, ast.ImportFrom) for a in n.names}
    assert "picker_cli" in names(ast.walk(tree)) and "picker_cli" not in names(tree.body)


def test_one_blind_rule_alone():
    cfg = blind.BlindCfg(explicit=("zork",))
    both = "the bot said zork"
    assert blind.excluded(both, cfg) == "admin" and blind.rule(both, "explicit", cfg)
    assert not blind.rule("the bot said hello", "explicit", cfg)
    with pytest.raises(ValueError):
        blind.rule(both, "nothing", cfg)
