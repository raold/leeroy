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
    cases = {"the bot said so": "admin", ".gm tele": "admin", "at quillonfarm today": "owner_life",
             "lets meet up friday": "meetup", "a zorbwort ok": "explicit",
             "i'm a woman in tech": "gendered", "send a selfie": "photo", "ok": "one_word",
             "ok sure thing": None, "the zorbwortish ok": None}
    for text, rule in cases.items():
        assert excluded(text, CFG) == rule, text
    assert excluded("bot zorbwort", CFG) == "admin"


def test_masking_is_symmetric():
    assert mask("hey Belra, Dalaran?", ["Belra", "Rab"], [], []) == "hey [NAME], Dalaran?"
    assert mask("Rab's in Springfield with Nightowls", ["Rab"], ["Springfield"],
                ["Nightowls"]) == "[NAME]'s in [PLACE] with [GUILD]"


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
            "--since", "2000-01-01", "--until", "2100-01-01"]
    assert main(argv) == 0
    text = capsys.readouterr().out
    assert "blind set: 60 lines, 10 excerpts" in text and "sounds lovely" not in text
    assert (out / "blind-key.md").is_file()
    assert main(["turing", "blind", "score", "--out", str(out), "--data-dir", str(root)]) == 0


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
