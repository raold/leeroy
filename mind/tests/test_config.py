import re
import tomllib

import pytest

from leeroy_mind import config
from leeroy_mind.__main__ import main
from leeroy_mind.config import DEFAULT_TOML, ConfigError, load_config, write_default_config


def test_defaults_match_roadmap(tmp_path):
    cfg = load_config(tmp_path / "missing.toml")
    assert (cfg.models.live, cfg.models.live_fallback, cfg.models.reflection, cfg.models.embedding) == (
        "hf.co/bartowski/TheDrummer_Orion-26B-A4B-v1.1-GGUF:IQ4_XS",
        "hf.co/bartowski/TheDrummer_Cydonia-24B-v4.3-GGUF:IQ4_XS", "qwen3.8:27b-q4_K_M", "qwen3-embedding:0.6b")
    assert (cfg.talk.chattiness, cfg.talk.raid_rule) == (4, "leaders_and_urgent")
    assert (cfg.romance.dial, cfg.romance.jealousy) == (3, 5)
    assert (cfg.cast.female_share, cfg.cast.introvert_share) == (0.7, 0.7)
    assert (cfg.memory.depth_days, cfg.memory.relationship_speed) == (5, 10)
    assert (cfg.bridge.host, cfg.bridge.port) == ("127.0.0.1", 7878)
    assert (cfg.ollama.url, cfg.ollama.max_inflight) == ("http://127.0.0.1:11434", 3)


def test_written_default_round_trips_and_never_overwrites(tmp_path):
    p = tmp_path / "mind.toml"; write_default_config(p)
    assert load_config(p) == load_config(tmp_path / "missing.toml")
    with pytest.raises(FileExistsError): write_default_config(p)


def test_the_public_default_dial_is_three_and_the_template_says_so(tmp_path):
    """Fix wave G4: the template `init` writes (and a mind.toml without the key) is the public
    dial, 3; the owner's own mind.toml keeps whatever he set."""
    assert re.search(r"^dial = 3 +# 1 milquetoast \.\. 10 filth$", DEFAULT_TOML, re.MULTILINE)
    assert main(["init", "--data-dir", str(tmp_path)]) == 0
    written = tmp_path / "mind.toml"
    assert tomllib.loads(written.read_text(encoding="utf-8"))["romance"]["dial"] == 3
    assert load_config(written).romance.dial == 3
    (tmp_path / "bare.toml").write_text("[romance]\njealousy = 7\n", encoding="utf-8")
    assert load_config(tmp_path / "bare.toml").romance.dial == 3


def test_init_never_rewrites_an_existing_dial(tmp_path):
    own = "[romance]\ndial = 9\n"
    (tmp_path / "mind.toml").write_text(own, encoding="utf-8")
    assert main(["init", "--data-dir", str(tmp_path)]) == 0
    assert (tmp_path / "mind.toml").read_text(encoding="utf-8") == own
    assert load_config(tmp_path / "mind.toml").romance.dial == 9


@pytest.mark.parametrize("snippet,key", [
    ("[talk]\nchattiness = 11", "talk.chattiness"), ("[romance]\ndial = 0", "romance.dial"),
    ("[romance]\njealousy = -1", "romance.jealousy"), ("[cast]\nfemale_share = 1.5", "cast.female_share"),
    ("[memory]\ndepth_days = 0", "memory.depth_days"), ('[talk]\nraid_rule = "chaos"', "talk.raid_rule"),
    ('[bridge]\nhost = "0.0.0.0"', "bridge.host"), ("[ollama]\nmax_inflight = 5", "ollama.max_inflight")])
def test_bad_value_names_the_key(tmp_path, snippet, key):
    p = tmp_path / "m.toml"; p.write_text(snippet)
    with pytest.raises(ConfigError, match=re.escape(key)): load_config(p)


def test_unknown_key_warns(tmp_path, caplog):
    p = tmp_path / "m.toml"; p.write_text("[talk]\nchatiness = 3")
    assert load_config(p).talk.chattiness == 4 and "talk.chatiness" in caplog.text


def test_extension_sections_are_not_warned(tmp_path, caplog):
    p = tmp_path / "m.toml"; p.write_text("[guild]\nfriends_cap = 30\n[dkp]\nkill = 12.0\n")
    load_config(p); assert "guild" not in caplog.text and "dkp" not in caplog.text


def test_init_creates_data_dir_and_keeps_existing_toml(tmp_path):
    assert main(["init", "--data-dir", str(tmp_path)]) == 0
    assert {p.name for p in tmp_path.iterdir()} == {"mind.toml", "personas", "prompts", "logs", "snapshots"}
    (tmp_path / "mind.toml").write_text("[talk]\nchattiness = 2\n")
    main(["init", "--data-dir", str(tmp_path)])
    assert load_config(tmp_path / "mind.toml").talk.chattiness == 2


@pytest.mark.parametrize("key", ["real_name", "nickname", "pronouns"])
def test_a_bad_human_value_is_never_echoed(tmp_path, key):
    """Privacy minor 1: doctor, the service log and the login reload print this error."""
    value = "Zebulon Quintavius Montgomery"  # invented, over the 24-character limit
    p = tmp_path / "m.toml"
    p.write_text(f'[human]\n{key} = "{value}"\n', encoding="utf-8")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert f"human.{key}" in str(e.value) and "Zebulon" not in str(e.value)
    p.write_text(f"[human]\n{key} = 7\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=rf"human\.{key}"):
        load_config(p)


def test_an_unreadable_or_undecodable_file_is_a_config_error(tmp_path):
    """Correctness minor 1: the login reload catches only ConfigError."""
    p = tmp_path / "m.toml"
    p.write_bytes('[human]\nnickname = "Zo\xe9"\n'.encode("cp1252"))  # saved in a legacy code page
    with pytest.raises(ConfigError, match="UTF-8"):
        load_config(p)
    d = tmp_path / "dir.toml"
    d.mkdir()
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(d)


@pytest.mark.parametrize("url", ["https://127.0.0.1:11434", "http://192.0.2.10:11434",
                                 "http://ollama.example:11434", "127.0.0.1:11434", "http://"])
def test_ollama_must_be_plain_http_on_loopback(tmp_path, url):
    """Carry L61: the client's select-based reads are wrong for TLS, and chat must not leave
    the machine."""
    p = tmp_path / "m.toml"
    p.write_text(f'[ollama]\nurl = "{url}"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="ollama.url"):
        load_config(p)


@pytest.mark.parametrize("url", ["http://127.0.0.1:11434", "http://localhost:11434",
                                 "http://[::1]:11434", "http://127.0.0.1:11434/"])
def test_loopback_ollama_urls_pass(tmp_path, url):
    p = tmp_path / "m.toml"
    p.write_text(f'[ollama]\nurl = "{url}"\n', encoding="utf-8")
    assert load_config(p).ollama.url == url


def test_talk_selfies_defaults_to_three_and_refuses_eleven(tmp_path):
    assert load_config(tmp_path / "missing.toml").talk.selfies == 3
    assert re.search(r"^selfies = 3 +# 0-10, member photos in your DMs and guild channels \(rendered at night\)$",
                     DEFAULT_TOML, re.MULTILINE)
    p = tmp_path / "bad.toml"
    p.write_text("[talk]\nselfies = 11\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="talk.selfies:"):
        load_config(p)


def test_talk_recall_diversity_is_on_by_default_and_a_non_boolean_reads_off(tmp_path):
    """[talk] recall_diversity (memory/diversity.py): on unless set false; anything else is off."""
    assert load_config(tmp_path / "missing.toml").talk.recall_diversity is True
    assert "\nrecall_diversity = true " in DEFAULT_TOML
    for raw, want in (("true", True), ("false", False), ('"yes"', False), ("1", False)):
        p = tmp_path / "m.toml"
        p.write_text(f"[talk]\nrecall_diversity = {raw}\n", encoding="utf-8")
        assert load_config(p).talk.recall_diversity is want


def test_the_raidplay_table_is_read_by_its_own_module_without_a_warning(tmp_path, caplog):
    p = tmp_path / "m.toml"
    p.write_text("[raidplay]\nrespond = true\n", encoding="utf-8")
    load_config(p)
    assert "unknown section" not in caplog.text


SWITCHES = [(section, key) for section in ("talk", "romance")
            for key, (_, want) in config._RULES[section].items() if want == "a boolean"]


@pytest.mark.parametrize("section, key", SWITCHES)
def test_a_switch_that_is_no_boolean_is_off_and_says_so_once(tmp_path, caplog, monkeypatch, section, key):
    """Each login reads mind.toml again: one line for a value, which is named by its key and never shown."""
    monkeypatch.setattr(config, "_WARNED", set())
    p = tmp_path / "m.toml"
    p.write_text(f'[{section}]\n{key} = "PRIVATE_VALUE"\n', encoding="utf-8")
    with caplog.at_level("WARNING"):
        for _ in range(2):
            assert getattr(getattr(load_config(p), section), key) is False
    assert caplog.messages == [f"{section}_{key}_invalid key={key} want=a boolean default=false"]


def test_switches_of_the_same_name_in_two_tables_each_say_so(tmp_path, caplog, monkeypatch):
    assert {("talk", "realism"), ("romance", "realism")} <= set(SWITCHES)
    monkeypatch.setattr(config, "_WARNED", set())
    p = tmp_path / "m.toml"
    p.write_text("[talk]\nrealism = 1\n[romance]\nrealism = 1\n", encoding="utf-8")
    with caplog.at_level("WARNING"):
        load_config(p)
    assert sorted(m.split()[0] for m in caplog.messages) == ["romance_realism_invalid", "talk_realism_invalid"]


def test_episodes_switch(tmp_path, caplog):
    """[talk] episodes (the "What just happened" block; shipped, so on): on when the key is
    missing, as written, off for an explicit false, and off for anything else, logged once."""
    assert load_config(tmp_path / "missing.toml").talk.episodes is True
    assert "\nepisodes = true " in DEFAULT_TOML
    p = tmp_path / "m.toml"
    for raw, want in (("true", True), ("false", False)):
        p.write_text(f"[talk]\nepisodes = {raw}\n", encoding="utf-8")
        assert load_config(p).talk.episodes is want
    p.write_text('[talk]\nepisodes = "episodes-test-on"\n', encoding="utf-8")
    with caplog.at_level("WARNING"):
        assert load_config(p).talk.episodes is False
        assert load_config(p).talk.episodes is False
    assert caplog.text.count("talk_episodes_invalid key=episodes") == 1
    assert "episodes-test-on" not in caplog.text


def test_restraint_switch(tmp_path, caplog):
    """[talk] restraint (the post-pass over sent lines, talk/restraint.py; shipped, so on): on when
    the key is missing, as written, off for an explicit false, and off for anything else, logged
    once."""
    assert load_config(tmp_path / "missing.toml").talk.restraint is True
    assert "\nrestraint = true " in DEFAULT_TOML
    p = tmp_path / "m.toml"
    for raw, want in (("true", True), ("false", False)):
        p.write_text(f"[talk]\nrestraint = {raw}\n", encoding="utf-8")
        assert load_config(p).talk.restraint is want
    p.write_text('[talk]\nrestraint = "restraint-test-on"\n', encoding="utf-8")
    with caplog.at_level("WARNING"):
        assert load_config(p).talk.restraint is False
        assert load_config(p).talk.restraint is False
    assert caplog.text.count("talk_restraint_invalid key=restraint") == 1
    assert "restraint-test-on" not in caplog.text


def test_close_circle_config(tmp_path, caplog):
    """[talk] close_circle (his few close members, the only ones who open private talk with him;
    shipped, so on): CIRCLE_N when the key is missing, as written from 0 to 20, and 0 (anyone may
    open, as before) for anything else, logged once a value, never echoing it. The members' own
    whispers come at 1 an hour of his play by default (owner ruling 2026-12-05)."""
    from leeroy_mind.talk.circle import CIRCLE_N
    missing = load_config(tmp_path / "missing.toml").talk
    assert missing.close_circle == CIRCLE_N == 8 and missing.whispers_per_hour == 1
    assert "\nclose_circle = 8 " in DEFAULT_TOML and "\nwhispers_per_hour = 1 " in DEFAULT_TOML
    p = tmp_path / "m.toml"
    for raw in ("0", "5", "20"):
        p.write_text(f"[talk]\nclose_circle = {raw}\n", encoding="utf-8")
        assert load_config(p).talk.close_circle == int(raw)
    with caplog.at_level("WARNING"):
        for raw in ("21", "-1", "true", "8.0", '"circle-test-on"'):
            p.write_text(f"[talk]\nclose_circle = {raw}\n", encoding="utf-8")
            assert load_config(p).talk.close_circle == 0
            assert load_config(p).talk.close_circle == 0
    assert caplog.text.count("talk_close_circle_invalid key=close_circle") == 5
    assert "circle-test-on" not in caplog.text
