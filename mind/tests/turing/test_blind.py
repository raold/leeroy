"""The external blind set: selection, exclusion rules, masking, files and scoring, on invented
data only (members 101-180, owner guid 1, a made-up token as the "explicit" word)."""
import json
import re
from pathlib import Path

import pytest

from leeroy_mind.__main__ import main
from leeroy_mind.protocol import Chat
from leeroy_mind.turing import blind, corpus
from leeroy_mind.turing.blind import BlindCfg, build, excluded, mask, score_dir, write

T0 = 1_800_000_000.0
CFG = BlindCfg(owner_life=("quillonfarm",), guild_names=("Nightowls",), places=("Springfield",),
               explicit=("zorbwort",))
WHISPER = range(101, 141)
DM = range(141, 181)


def data_dir(store) -> Path:
    return Path(store.conn.execute("PRAGMA database_list").fetchone()[2]).parent


def chat(store, sender, to, text, ts, origin):
    store.insert_chat_line(Chat(0, "whisper", sender, f"M{sender}", to, text, 0, 0),
                           session_id=None, origin=origin, ts=ts)


def dm(store, guid, text, ts, origin):
    store.conn.execute("INSERT INTO discord_message(channel,author,origin,bot,text,ts) "
                       "VALUES(?,?,?,NULL,?,?)", (f"dm:{guid}", 1 if origin == "human" else guid,
                                              origin, text, ts))


@pytest.fixture
def db(store):
    store.set_meta("human_guid", "1")
    n = 0
    with store.transaction():
        for m in (*WHISPER, *DM):
            for i in range(8):
                n += 1
                t = T0 + m * 1000 + i * 60
                bot = i % 2 == 0
                text = (f"Honestly that sounds lovely zq{n}" if bot else f"ok sure thing zq{n}")
                if m == 101 and i == 3:
                    text = "ok zorbwort thing"
                if m == 102 and i == 0:
                    text = "Honestly zorbwort lovely"
                if m in WHISPER:
                    chat(store, m if bot else 1, 1 if bot else m, text, t, "mind" if bot else "human")
                else:
                    dm(store, m, text, t, "mind" if bot else "human")
    return store.conn


def make(db, seed="x", **kw):
    return build(db, human=1, start=T0 - 1, end=T0 + 1e6, seed=seed, cfg=CFG, **kw)


def read(out: Path) -> dict:
    return {p.name: p.read_bytes() for p in sorted(out.iterdir())}


def test_build_is_balanced_and_seeded(db, tmp_path):
    s = make(db)
    assert blind.manifest(s)["counts"] == {"him.whisper": 15, "him.dm": 15, "bot.whisper": 15,
                                           "bot.dm": 15}
    assert len(s.convos) == 10 and sum(e.channel == "whisper" for e in s.convos) == 2
    assert all(4 <= len(e.rows) <= 8 for e in s.convos)
    by_ref = {x.ref: x for x in corpus.read_lines(db, human=1, start=T0 - 1, end=T0 + 1e6)}
    for side in ("him", "bot"):
        partners = [blind._partner(by_ref[x.ref]) for x in s.lines if x.side == side]
        assert len(partners) == len(set(partners)) == 30
    inside = {r[3] for e in s.convos for r in e.rows}
    assert not inside & {x.ref for x in s.lines}
    write(tmp_path / "a", s)
    write(tmp_path / "b", make(db))
    write(tmp_path / "c", make(db, seed="y"))
    assert read(tmp_path / "a") == read(tmp_path / "b") != read(tmp_path / "c")


def test_exclusion_rules_apply_to_both_sides(db, tmp_path):
    s = make(db)
    write(tmp_path / "a", s)
    manifest = json.loads((tmp_path / "a" / "manifest.json").read_text())
    assert manifest["excluded"]["explicit"] == {"him": 1, "bot": 1}
    assert not any("zorbwort" in x.text for x in s.lines)
    assert not any("zorbwort" in r[2] for e in s.convos for r in e.rows)


def test_each_rule_and_their_order():
    assert blind.RULES == ("admin", "owner_life", "meetup", "explicit", "gendered", "photo",
                           "one_word")
    cases = {"the bot said so": "admin", ".gm tele": "admin", "!roll 20": "admin",
             "the mind is busy": "admin", "ask ollama": "admin", "... ok sure thing": None,
             "my mind is made up": None, "gm all": None,
             "prompt me when ready": None, "i miss you": None, "at quillonfarm today": "owner_life",
             "lets meet up friday": "meetup", "a zorbwort ok": "explicit",
             "i'm a woman in tech": "gendered", "send a selfie": "photo", "ok": "one_word",
             "ok sure thing": None, "the zorbwortish ok": None}
    for text, rule in cases.items():
        assert excluded(text, CFG) == rule, text
    assert excluded("the bot zorbwort", CFG) == "admin"


def test_masking_is_symmetric():
    assert mask("hey Belra, Dalaran?", ["Belra", "Rab"], [], []) == "hey [NAME], Dalaran?"
    assert mask("Rab's in Springfield with Nightowls", ["Rab"], ["Springfield"],
                ["Nightowls"]) == "[NAME]'s in [PLACE] with [GUILD]"


CAST = ["Belra", "Ana", "Zoë", "Andre", "Bjørn", "Strauß", "Zul", "Kel", "Anub", "Arak", "Val"]
GUILDS = ["Night's Fall"]


@pytest.mark.parametrize("text, masked", [
    ("_Belra_ hi", "_[NAME]_ hi"), ("ask __belra__ or main_belra_alt", "ask __[NAME]__ or main_[NAME]_alt"),
    ("Belra\u02bcs ok", "[NAME]\u02bcs ok"), ("belra`s, belra\u00b4s", "[NAME]`s, [NAME]\u00b4s"),
    ("Belra\u2019s and BELRAS", "[NAME]\u2019s and [NAME]S"),
    ("belra'll come, belra\u2019d know", "[NAME]'ll come, [NAME]\u2019d know"),
    ("'Belra' and ana'n'zoe", "'[NAME]' and [NAME]'n'[NAME]"),
    ("zoe hi", "[NAME] hi"), ("ZOË's", "[NAME]'s"), ("Zoe\u0308 hi", "[NAME] hi"), ("andré", "[NAME]"),
    ("bjorn, BJØRN, strauss, Strauß", "[NAME], [NAME], [NAME], [NAME]"),
    ("night\u2019s fall", "[GUILD]"), ("nights fall?", "[GUILD]?"), ("NIGHT\u02bcS  FALL!", "[GUILD]!"),
    ("in Night`s Fall's bank", "in [GUILD]'s bank")])
def test_a_name_is_masked_however_it_is_typed(text, masked):
    assert mask(text, CAST, [], GUILDS) == masked


MANY = (["Zelda Quartz", "Anne-Marie"], ["New Ashford"], ["Night Falls", "Night's Fall"])


@pytest.mark.parametrize("text, masked", [
    ("in new-ashford", "in [PLACE]"), ("NewAshford's bank", "[PLACE]'s bank"), ("new_ashford", "[PLACE]"),
    ("new   ashford", "[PLACE]"), ("_new_ashford_", "_[PLACE]_"), ("New\u2010Ashford", "[PLACE]"),
    ("nightsfall, night\u2019s-fall", "[GUILD], [GUILD]"), ("the nightfalls bank", "the [GUILD] bank"),
    ("zelda_quartz and zeldaquartz", "[NAME] and [NAME]"),
    ("anne marie, annemarie, Anne_Marie, anne-marie", "[NAME], [NAME], [NAME], [NAME]")])
def test_a_name_of_several_words_is_masked_however_they_are_joined(text, masked):
    assert mask(text, *MANY) == masked


@pytest.mark.parametrize("text", [
    "the night. Falls are next", "that night, falls hurt", "all night... falls again", "night - falls",
    "late night! falls", "midnight falls", "renew ashford", "newashfordian", "night's falling"])
def test_words_that_only_together_look_like_a_name_are_left_alone(text):
    assert mask(text, *MANY) == text


def test_the_masked_span_is_right_when_folding_changes_the_length():
    """Each of these letters folds to two, or to one and a dropped mark, before and after the name."""
    odd = "ß ﬁ İ æ e\u0301"
    assert mask(f"{odd} Zoe\u0308! {odd} night\u2019s fall {odd}", CAST, [], GUILDS) == \
        f"{odd} [NAME]! {odd} [GUILD] {odd}"


@pytest.mark.parametrize("text", [
    "banana bananas Anastasia montana", "belrabot belra2", "nightfall, night falls",
    "Zul'Gurub then Zul\u2019Drak", "Anub'arak, Anub\u02bcRekhan and Kel'Thuzad", "the Val'kyr twins",
    "Ulduar, Dalaran and Sindragosa", "[NAME] of [GUILD] in [PLACE]"])
def test_other_words_wow_names_and_mask_tokens_are_left_alone(text):
    assert mask(text, [*CAST, "Name", "Place"], ["Guild", "Name"], [*GUILDS, "Guild"]) == text


def test_a_listed_word_of_marks_alone_masks_nothing():
    assert mask("it's a line -- ok", ["''", " ", "--"], ["'"], [""]) == "it's a line -- ok"


@pytest.mark.parametrize("text, left", [
    ("belra hi", "whole"), ("_belra_ hi", "whole"), ("belras", "whole"), ("zoe", "whole"),
    ("nights fall", "whole"), ("zul`gurub", "whole"), ("belrabot and belra", "whole"),
    ("belrabot", "glued"), ("hi belra2", "glued"), ("nights fallen", "glued"),
    ("nightsfall", "whole"), ("nights-fall", "whole"), ("nights_fallen", "glued"),
    ("mybelra", "glued"), ("lilbelras hi", "glued"), ("mybelra and belra", "whole"), ("midnights fall", "glued"),
    ("nights. fall", None), ("zulgurub anabel", None), ("banana", None), ("[NAME] hi", None), ("", None)])
def test_what_is_left_of_a_listed_word_is_found(text, left):
    """`zulgurub`: only a word of four letters or more counts where it begins or ends a longer one."""
    assert blind.leftover(text, [*CAST, *GUILDS, "Name"]) == left


def test_judge_files_hold_no_truth_or_refs(db, tmp_path):
    write(tmp_path / "a", make(db))
    lines_md = (tmp_path / "a" / "blind-lines.md").read_text()
    convos_md = (tmp_path / "a" / "blind-convos.md").read_text()
    assert not re.search(r"HUMAN|\bAI\b|c:\d|d:\d", lines_md + convos_md)
    assert re.search(r"^L1 \((whisper|dm)\): ", lines_md, re.M)
    assert re.search(r"^\(\d+:\d\d\) [AB]: ", convos_md, re.M)
    assert "L<n> | H|A | confidence | tell" in (tmp_path / "a" / "JUDGE.md").read_text()


def test_out_inside_a_checkout_is_refused(db, store, tmp_path, capsys):
    root = data_dir(store)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    for bad in (repo, root / "elsewhere", root / "turing" / "blind"):
        assert main(["turing", "blind", "build", "--out", str(bad), "--data-dir", str(root)]) == 2
    assert not list(repo.glob("blind-*"))


def test_cli_builds_under_the_data_dir_and_prints_no_text(db, store, capsys):
    root = data_dir(store)
    out = root / "turing" / "blind" / "set1"
    argv = ["turing", "blind", "build", "--out", str(out), "--data-dir", str(root),
            "--since", "2000-01-01", "--until", "2100-01-01", "--allow-empty-lists"]
    assert main(argv) == 0
    text = capsys.readouterr().out
    assert "blind set: 60 lines, 10 excerpts" in text and "sounds lovely" not in text
    assert (out / "blind-key.md").is_file()
    assert main(["turing", "blind", "score", "--out", str(out), "--data-dir", str(root)]) == 1  # no judge files yet


def test_load_local_missing_warns_and_reads(tmp_path, capsys):
    assert blind.load_local(tmp_path) == BlindCfg()
    assert "no readable turing/blind.toml" in capsys.readouterr().err
    (tmp_path / "turing").mkdir()
    (tmp_path / "turing" / "blind.toml").write_text('places = ["Springfield"]\nexplicit = ["zorbwort"]\n')
    cfg = blind.load_local(tmp_path)
    assert cfg.places == ("Springfield",) and cfg.explicit == ("zorbwort",) and not cfg.owner_life


def test_score_dir_matches_the_prototype(tmp_path):
    (tmp_path / "blind-key.md").write_text(
        "# key\n\n## blind-lines.md\n\n| n | truth | channel | ref |\n|---|---|---|---|\n"
        "| 1 | AI | dm | d:1 |\n| 2 | AI | whisper | c:2 |\n| 3 | HUMAN | dm | d:3 |\n"
        "| 4 | HUMAN | whisper | c:4 |\n\n## blind-convos.md\n\n| n | human | channel | refs |\n"
        "|---|---|---|---|\n| 1 | A | dm | d:1 |\n| 2 | B | dm | d:3 |\n\n## How to read\n")
    (tmp_path / "judge-a.md").write_text(
        "L1 | A | 0.9 | polished\nL2 | H | 0.6 | terse\nL3 | H | 0.8 | typo\n"
        "L4 | A | confidence 0.7 | stock\nC1 | human=A | 0.8 | x\nC2 | human=A | 0.6 | y\n")
    (tmp_path / "judge-b.md").write_text("L1 | A | 0.9 | a\nL2 | A | 0.9 | b\nL3 | H | 0.9 | c\n"
                                         "L4 | A | 0.9 | d\n")
    r = score_dir(tmp_path)
    a = r["judges"]["judge-a.md"]
    assert a["auc"] == pytest.approx(0.75) and a["lines_correct"] == 2
    assert a["balanced"] == pytest.approx(0.5) and a["convos_correct"] == 1
    assert a["by_channel"] == {"dm": [2, 2], "whisper": [0, 2]}
    assert r["judges"]["judge-b.md"]["accuracy"] == 0.75
    assert r["items"]["all_right"] == [1, 3] and r["items"]["all_wrong"] == [4]
    assert r["items"]["all_wrong_human"] == [4]


@pytest.mark.parametrize("text", [
    "hey babe how are you", "ok baby", "the girls are here", "yes ma'am", "yes ma’am",
    "thanks sir", "sup bro", "hey dude", "thanks, man", "hey man", "man!", "yes miss",
    "hello, miss", "you look handsome", "so beautiful today", "gorgeous", "my gf is out",
    "your husband called", "my hubby cooks", "I’m a woman in tech", "i'm a mum of two"])
def test_gendered_address_and_reference_terms(text):
    assert excluded(text, CFG) == "gendered", text


@pytest.mark.parametrize("text", ["i miss you all", "manage the boss pull", "the man in the story ran",
                                  "missing a healer today"])
def test_gendered_does_not_overreach(text):
    assert excluded(text, CFG) is None, text


def test_gendered_extra_terms_from_the_local_list():
    cfg = BlindCfg(gendered=("princess",))
    assert excluded("hello princess", cfg) == "gendered" and excluded("hello there", cfg) is None


def test_persona_names_and_homes_are_masked_through_the_db(db, store):
    persona = {"identity": {"real_name": "Zelda Quartz", "home": "Wyoming"},
               "relationships": [{"other": "Fidobert", "kind": "friend", "note": "x"}]}
    store.put_persona(101, json.dumps(persona), "card", 1, "seed", T0)
    store.conn.execute("UPDATE chat_line SET text='ok Zelda from Wyoming and Fidobert thing' "
                       "WHERE origin='mind'")
    store.conn.commit()
    s = make(db)
    text = blind.render_lines(s) + blind.render_convos(s)
    assert "[NAME] from [PLACE] and [NAME] thing" in text
    assert "Zelda" not in text and "Wyoming" not in text and "Fidobert" not in text


def test_skip_leaves_lines_out_and_no_excerpt_crosses_them(db):
    first = make(db)
    skip = frozenset({x.ref for x in first.lines} | {r[3] for e in first.convos for r in e.rows})
    second = make(db, skip=skip)
    refs = {x.ref for x in second.lines} | {r[3] for e in second.convos for r in e.rows}
    assert not refs & skip
    every = corpus.read_lines(db, human=1, start=T0 - 1, end=T0 + 1e6)
    order = {x.ref: i for i, x in enumerate(every)}
    for e in second.convos:
        ids = [order[r[3]] for r in e.rows]
        conv = every[ids[0]].conv
        between = [x.ref for x in every[min(ids):max(ids) + 1] if x.conv == conv]
        assert not set(between) & skip


def test_out_through_a_symlink_is_refused(store, tmp_path):
    root = data_dir(store)
    real = tmp_path / "real"
    real.mkdir()
    (root / "turing" / "blind").mkdir(parents=True)
    link = root / "turing" / "blind" / "link"
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not available")
    with pytest.raises(ValueError):
        blind.out_path(link / "set", root)
    assert main(["turing", "blind", "build", "--out", str(link / "set"), "--data-dir", str(root)]) == 2


def test_build_guards(db, store, capsys):
    root = data_dir(store)
    out = root / "turing" / "blind" / "g"
    base = ["turing", "blind", "build", "--out", str(out), "--data-dir", str(root),
            "--since", "2000-01-01", "--until", "2100-01-01"]
    assert main(base) == 2 and "blind.toml" in capsys.readouterr().err and not out.exists()
    assert main(base + ["--allow-empty-lists", "--lines", "10"]) == 2 and not out.exists()
    assert main(base + ["--allow-empty-lists"]) == 0
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["since"] < manifest["until"] and manifest["seed"] == "blind"
    assert main(base + ["--allow-empty-lists"]) == 2 and "--replace" in capsys.readouterr().err
    assert main(base + ["--allow-empty-lists", "--replace"]) == 0


def test_score_survives_malformed_judge_files(tmp_path, capsys):
    root = tmp_path / "data"
    out = root / "turing" / "blind" / "s"
    out.mkdir(parents=True)
    (out / "blind-key.md").write_text(
        "## blind-lines.md\n\n| n | truth | channel | ref |\n|---|---|---|---|\n"
        "| 1 | AI | dm | d:1 |\n| 2 | HUMAN | whisper | c:2 |\n\n## blind-convos.md\n\n"
        "| n | human | channel | refs |\n|---|---|---|---|\n| 1 | A | dm | d:1 |\n\n## How to read\n")
    assert main(["turing", "blind", "score", "--out", str(out), "--data-dir", str(root)]) == 1
    assert "no judge" in capsys.readouterr().err
    (out / "judge-a.md").write_text(
        "L1 | A | 1.7 | x\nL1 | H | 0.5 | dup\nL2 | H | 0.8 | ok\nL99 | A | 0.9 | ghost\n"
        "L3 | A | 1.2.3 | junk\nC1 | human=A | 0.6 | z\n")
    (out / "judge-bad.md").write_bytes(b"\xff\xfe not utf8 \x80")
    r = score_dir(out)
    a = r["judges"]["judge-a.md"]
    assert (a["lines_answered"], a["lines_correct"], a["duplicates"], a["clamped"],
            a["unparsed"], a["unknown_ids"]) == (2, 2, 1, 1, 1, [99])
    assert a["convos_correct"] == 1
    assert r["errors"] == {"judge-bad.md": "unreadable"} and "judge-bad.md" not in r["judges"]
    assert main(["turing", "blind", "score", "--out", str(out), "--data-dir", str(root)]) == 0
    assert "judge-bad.md: unreadable" in capsys.readouterr().out


@pytest.mark.parametrize("text", [
    "are you a bot?", "this bot is slow", "my bots are in raid", "he is a bot", "are you an AI",
    "you are an ai or what", "what model are you", "server is down", "ask a gm",
    "the prompt is wrong", "reboot it", "the console is stuck", "restart the server",
    "meet me in gm island"])
def test_admin_covers_fourth_wall_talk(text):
    assert excluded(text, CFG) == "admin", text


@pytest.mark.parametrize("text", ["never mind that", "gm all", "don't mind me", "good morning all",
                                  "... ok sure thing", "miss you too", "ok miss you", "i miss you"])
def test_admin_and_gendered_do_not_overreach(text):
    assert excluded(text, CFG) is None, text


def test_unreadable_blind_toml_fails_closed(db, store, capsys):
    root = data_dir(store)
    (root / "turing").mkdir(exist_ok=True)
    (root / "turing" / "blind.toml").write_text("this is [not toml")
    out = root / "turing" / "blind" / "t"
    base = ["turing", "blind", "build", "--out", str(out), "--data-dir", str(root),
            "--since", "2000-01-01", "--until", "2100-01-01"]
    assert main(base) == 2 and not out.exists()
    assert main(base + ["--allow-empty-lists"]) == 0


def test_bulleted_answer_rows_are_counted_unparsed(tmp_path):
    (tmp_path / "blind-key.md").write_text(
        "## blind-lines.md\n\n| n | truth | channel | ref |\n|---|---|---|---|\n"
        "| 1 | AI | dm | d:1 |\n\n## blind-convos.md\n\n| n | human | channel | refs |\n"
        "|---|---|---|---|\n| 1 | A | dm | d:1 |\n\n## How to read\n")
    (tmp_path / "judge-a.md").write_text("- L1 | A | 0.9 | x\n**C1** | human=A | 0.6 | y\nL1 | A | 0.9 | x\n")
    a = score_dir(tmp_path)["judges"]["judge-a.md"]
    assert a["unparsed"] == 2 and a["lines_answered"] == 1


def test_replace_archives_old_answers_and_key(db, store):
    root = data_dir(store)
    out = root / "turing" / "blind" / "r"
    base = ["turing", "blind", "build", "--out", str(out), "--data-dir", str(root),
            "--since", "2000-01-01", "--until", "2100-01-01", "--allow-empty-lists"]
    assert main(base) == 0
    (out / "judge-a.md").write_text("L1 | A | 0.9 | x\n")
    assert main(base + ["--replace", "--seed", "again"]) == 0
    assert not list(out.glob("judge-*.md"))
    archived = list((out / "archive").glob("*/judge-a.md"))
    assert len(archived) == 1 and archived[0].parent.joinpath("blind-key.md").is_file()
    assert (out / "blind-key.md").is_file()
    with pytest.raises(ValueError):
        score_dir(out)


def test_all_right_counts_only_items_every_participating_judge_answered(tmp_path):
    (tmp_path / "blind-key.md").write_text(
        "## blind-lines.md\n\n| n | truth | channel | ref |\n|---|---|---|---|\n"
        "| 1 | AI | dm | d:1 |\n| 2 | HUMAN | dm | d:2 |\n\n## blind-convos.md\n\n"
        "| n | human | channel | refs |\n|---|---|---|---|\n\n## How to read\n")
    (tmp_path / "judge-a.md").write_text("L1 | A | 0.9 | x\n")
    (tmp_path / "judge-b.md").write_text("L2 | H | 0.9 | y\n")
    (tmp_path / "judge-empty.md").write_text("nothing parsable\n")
    r = score_dir(tmp_path)
    assert r["items"]["judges"] == 2
    assert r["items"]["all_right"] == [] and r["items"]["all_wrong"] == []


def test_write_refuses_a_linked_destination_and_never_follows_it(db, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("keep")
    out = tmp_path / "set"
    out.mkdir()
    try:
        (out / "blind-lines.md").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks not available")
    with pytest.raises(blind.LinkInSet):
        write(out, make(db))
    assert outside.read_text() == "keep"


def test_partners_are_allocated_jointly_across_media(store):
    store.set_meta("human_guid", "1")
    n = 0
    with store.transaction():
        for m in range(101, 131):          # 30 whisper partners; 101-115 also have DMs
            for i in range(2):
                n += 1
                chat(store, m if i == 0 else 1, 1 if i == 0 else m, f"ok sure thing zq{n}",
                     T0 + m * 1000 + i * 60, "mind" if i == 0 else "human")
        for m in range(101, 116):
            for i in range(2):
                n += 1
                dm(store, m, f"ok sure thing zq{n}", T0 + m * 1000 + 500 + i * 60,
                   "mind" if i == 0 else "human")
    s = build(store.conn, human=1, start=T0 - 1, end=T0 + 1e6, seed="j", cfg=CFG, convos=0)
    assert blind.manifest(s)["counts"] == {"him.whisper": 15, "him.dm": 15, "bot.whisper": 15,
                                           "bot.dm": 15}
    assert not s.short
    again = build(store.conn, human=1, start=T0 - 1, end=T0 + 1e6, seed="j", cfg=CFG, convos=0)
    assert [(x.ref, x.side) for x in s.lines] == [(x.ref, x.side) for x in again.lines]


def _make_link(link: Path, target: Path, junction: bool) -> None:
    if junction:
        import subprocess
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                           capture_output=True)
        if r.returncode:
            pytest.skip("junctions not available")
    else:
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            pytest.skip("symlinks not available")


@pytest.mark.parametrize("junction", [False, True])
def test_replace_refuses_an_archive_link_and_moves_nothing(db, store, tmp_path, capsys, junction):
    import sys
    if junction and sys.platform != "win32":
        pytest.skip("junctions are a Windows thing")
    root = data_dir(store)
    out = root / "turing" / "blind" / "L"
    base = ["turing", "blind", "build", "--out", str(out), "--data-dir", str(root),
            "--since", "2000-01-01", "--until", "2100-01-01", "--allow-empty-lists"]
    assert main(base) == 0
    (out / "judge-a.md").write_text("L1 | A | 0.9 | x\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    _make_link(out / "archive", outside, junction)
    capsys.readouterr()
    assert main(base + ["--replace"]) == 2
    assert "link_in_set" in capsys.readouterr().err
    assert not list(outside.iterdir()) and (out / "judge-a.md").is_file()
    assert (out / "blind-key.md").is_file()


def test_a_stale_tmp_file_is_removed_and_a_linked_one_refused(db, tmp_path):
    out = tmp_path / "set"
    out.mkdir()
    (out / "blind-lines.md.tmp").write_text("stale")
    write(out, make(db))
    assert not (out / "blind-lines.md.tmp").exists()
    outside = tmp_path / "o.txt"
    outside.write_text("keep")
    try:
        (out / "JUDGE.md.tmp").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks not available")
    with pytest.raises(blind.LinkInSet):
        write(out, make(db))
    assert outside.read_text() == "keep"
