"""Synthetic installed files only; never native control or general config exposure."""
import json
from pathlib import Path
import re
import time

import pytest

from leeroy_mind.console import native_switches as native, opsview as ops
from leeroy_mind.console.native_switch_keys import LEEROY, LEEROY_GUARDS, PLAYERBOTS, PLAYERBOTS_OURS


def files(root, *, leeroy="", playerbots=""):
    directory = root / "build/bin/RelWithDebInfo/configs/modules"
    directory.mkdir(parents=True)
    (directory / "mod_leeroy.conf").write_text(leeroy, encoding="utf-8")
    (directory / "playerbots.conf").write_text(playerbots, encoding="utf-8")
    return directory


def read(root):
    return ops.OpsView(root, root / "mind-data")._source("switches", time.monotonic() + 10, {})


def rows(value):
    return {row["key"]: row for source in value["native"]["sources"] for row in source["rows"]}


def test_installed_known_boolean_keys_only_and_never_running_state(tmp_path):
    directory = files(tmp_path, leeroy='Leeroy.MemberDungeon.Enable = "yes"\nLeeroy.KeepCast = 1\n'
        'Leeroy.BridgeKey = "PRIVATE_SENTINEL"\nLeeroy.NotAReal.Enable = "PRIVATE_SENTINEL"\n',
        playerbots='Playerbots.Enabled = true\nPlayerbots.AutoAvoidAoe = off\nPlayerbots.MinRandomBots = 1\n'
        'Playerbots.PlayerbotDatabaseInfo = "PRIVATE_SENTINEL"\nPlayerbots.RandomBotAutologin = "PRIVATE_SENTINEL"\n')
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in directory.iterdir()}
    value = read(tmp_path)
    result = rows(value)
    assert result["Leeroy.MemberDungeon.Enable"]["configured"] == "on"
    assert result["Playerbots.AutoAvoidAoe"]["configured"] == "off"
    assert result["Playerbots.RandomBotAutologin"]["configured"] == "invalid"
    assert result["Leeroy.DayPlans.Enable"]["configured"] == "unset"
    assert all(r["effective"] == "unknown" for r in result.values())
    output = json.dumps(value)
    assert "PRIVATE_SENTINEL" not in output and "MinRandomBots" not in output and "BridgeKey" not in output
    assert all(s["status"] == "ok" for s in value["native"]["sources"])
    assert before == {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in directory.iterdir()}
    assert not (tmp_path / "mind-data").exists()


@pytest.mark.parametrize("token,state", [("1", "on"), ('"TRUE"', "on"), ("Y", "on"), ("yes", "on"),
    ("on", "on"), ("0", "off"), ("False", "off"), ("no", "off"), ("N", "off"), ("off", "off"),
    ("2", "invalid"), ("", "invalid"), ("1 # not a core inline comment", "invalid")])
def test_core_boolean_tokens_first_assignment_and_comments(token, state):
    assert native.values(f'# Playerbots.Enabled = 0\n[header]\nPlayerbots.Enabled = {token}\n'
                         'Playerbots.Enabled = 0\n', PLAYERBOTS) == {"Playerbots.Enabled": state}


def test_an_invalid_value_says_what_the_server_makes_of_it(tmp_path):
    files(tmp_path, leeroy="Leeroy.KeepCast = 1 # on\nLeeroy.DayPlans.Enable = maybe\nLeeroy.CastGuard = 0\n",
          playerbots="Playerbots.BrcChainHealer = maybe\nPlayerbots.SotaTactics = maybe\n"
                     "Playerbots.AutoAvoidAoe = maybe\nPlayerbots.Enabled = 1\n")
    result = rows(read(tmp_path))
    said = {key: (result[key]["configured"], result[key].get("invalid_reads")) for key in (
        "Leeroy.KeepCast", "Leeroy.DayPlans.Enable", "Leeroy.CastGuard", "Leeroy.Enable", "Playerbots.BrcChainHealer",
        "Playerbots.SotaTactics", "Playerbots.AutoAvoidAoe", "Playerbots.Enabled")}
    assert said == {
        "Leeroy.KeepCast": ("invalid", "on"),             # a guard
        "Leeroy.DayPlans.Enable": ("invalid", "off"),
        "Leeroy.CastGuard": ("off", None),                # a guard that is told to is off
        "Leeroy.Enable": ("unset", None),
        "Playerbots.BrcChainHealer": ("invalid", "off"),  # ours
        "Playerbots.SotaTactics": ("invalid", "off"),     # ours
        "Playerbots.AutoAvoidAoe": ("invalid", "default"),  # stock's GetOption<bool>
        "Playerbots.Enabled": ("on", None)}


def test_missing_installed_files_do_not_fall_back_to_tracked_defaults(tmp_path):
    tracked = tmp_path / "config/modules"
    tracked.mkdir(parents=True)
    (tracked / "mod_leeroy.conf").write_text("Leeroy.MemberDungeon.Enable = 1")
    value = read(tmp_path)
    assert value["rows"]  # missing native files do not hide the mind's switches
    assert all(s["status"] == "missing" for s in value["native"]["sources"])
    assert all(r["configured"] == "unknown" for r in rows(value).values())


def test_one_bad_file_keeps_the_other_source_and_mind_rows(tmp_path):
    directory = files(tmp_path, playerbots="Playerbots.Enabled = 1")
    (directory / "mod_leeroy.conf").write_bytes(b"\xff")
    value = read(tmp_path)
    assert [s["status"] for s in value["native"]["sources"]] == ["error", "ok"]
    assert rows(value)["Playerbots.Enabled"]["configured"] == "on" and value["rows"]


def test_linked_parent_is_refused_before_any_read(tmp_path, monkeypatch):
    directory = files(tmp_path)
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == directory or original(self))
    def forbidden(*args): pytest.fail("linked private file was read")
    value = native.view(tmp_path, read=forbidden, check=lambda: None)
    assert all(s["status"] == "error" for s in value["sources"])


def test_file_and_deadline_budgets_are_not_bypassed(tmp_path):
    directory = files(tmp_path)
    (directory / "mod_leeroy.conf").write_bytes(b" " * (512*1024 + 1))
    with pytest.raises(ops.Budget): read(tmp_path)
    with pytest.raises(ops.Budget):
        ops.OpsView(tmp_path, tmp_path)._source("switches", time.monotonic() - 1, {})


def leeroy_source():
    source = Path(__file__).resolve().parents[3] / "modules/mod-leeroy/src"
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(source.rglob("*")) if p.suffix in (".cpp", ".h"))


def test_all_literal_leeroy_boolean_switches_are_catalogued():
    found = set(re.findall(r'(?:BoolSwitch|FeatureOn|GuardOn)\s*\(\s*"(Leeroy\.[A-Za-z0-9_.]+)"', leeroy_source()))
    assert found and found == LEEROY
    # What the template offers as 0 or 1 is a switch, however the code reads it, but for these three numbers.
    template = Path(__file__).resolve().parents[3] / "modules/mod-leeroy/conf/mod_leeroy.conf.dist"
    offered = set(re.findall(r'^(Leeroy\.[A-Za-z0-9_.]+)\s*=\s*"?[01]"?\s*$',
                             template.read_text(encoding="utf-8"), re.M))
    assert offered == LEEROY | {"Leeroy.HumanGuid", "Leeroy.Humanizer.ProfileSpread", "Leeroy.Humanizer.SeedSalt"}, (
        "read a switch with FeatureOn (LeeroyConfigSwitch.h)")
    assert {"Playerbots.Enabled", "Playerbots.AutoAvoidAoe", "Playerbots.RaidVehicleSupport",
            "Playerbots.RaidVehicleDiagnostics", "Playerbots.LichKingMechanics",
            "Playerbots.YoggBrainSupport"} <= PLAYERBOTS
    assert "Playerbots.MinRandomBots" not in PLAYERBOTS


def test_only_the_ruled_guards_stay_on_with_an_unreadable_value():
    text = leeroy_source()
    # AGENTS.md: an invalid value means off. GetOption<bool> takes its default for one, and that is on.
    direct = re.findall(r'GetOption<bool>\s*\(\s*"(Leeroy\.[^"]+)"', text)
    assert not direct, "read these with FeatureOn (LeeroyConfigSwitch.h)"
    readers = re.findall(r'\b(BoolSwitch|FeatureOn|GuardOn)\s*\(\s*"(Leeroy\.[A-Za-z0-9_.]+)"\s*,\s*(true|false)\b',
                         text)
    assert sorted(key for _, key, _ in readers) == sorted(LEEROY)  # each is read in one place
    # The guards, by the ruling of 2026-12-30: off itself would let something happen that the switch is there to prevent
    # and that can't simply be taken back. A new one needs a ruling of its own.
    assert {key for reader, key, _ in readers if reader == "GuardOn"} == LEEROY_GUARDS == {
        "Leeroy.Enable", "Leeroy.KeepCast", "Leeroy.CastGuard", "Leeroy.QueueFence.Enable",
        "Leeroy.ExcludeFromOllamaChat"}


def test_every_boolean_switch_the_local_playerbots_patches_add_is_catalogued():
    root = Path(__file__).resolve().parents[3]
    # A switch is read by SwitchOption, or as text through Sota::TacticsOn (for both an invalid value means off).
    # GetOption<bool> stays in the patches from before 0117.
    reader = r'(?:GetOption<bool>|SwitchOption|Sota::TacticsOn\(sConfigMgr->GetOption<std::string>)'
    found = {key for path in (root / "patches/mod-playerbots").glob("*.patch")
             for key in re.findall(rf'^\+.*{reader}\s*\(\s*"(Playerbots\.[A-Za-z0-9_.]+)"',
                                   path.read_text(encoding="utf-8"), re.M)}
    assert "Playerbots.SotaTactics" in found
    assert found <= PLAYERBOTS, sorted(found - PLAYERBOTS)


def added_by_us(series, line):
    """{key: form} for the added lines `line` finds (form, key), the form as the last patch leaves it. A key is ours
    when the first patch with such a line only adds it: a stock line that is moved or changed is removed there too."""
    first, forms = {}, {}
    for path in sorted(series.glob("*.patch")):
        text = path.read_text(encoding="utf-8")
        removed = "\n".join(re.findall(r"^-.*", text, re.M))
        removed = set(re.findall(r"Playerbots\.[A-Za-z0-9_.]*[A-Za-z0-9_]", removed))
        for form, key in re.findall(line, text, re.M):
            first.setdefault(key, key not in removed)
            forms[key] = form
    return {key: form for key, form in forms.items() if first[key]}


def last_readers(series):
    """Which function reads each boolean key our patches add."""
    read = r"(GetOption<bool>|SwitchOption|Sota::TacticsOn\(sConfigMgr->GetOption<std::string>)"
    return added_by_us(series, rf'^\+.*\b{read}\s*\(\s*(?:\+\s*)?"(Playerbots\.[A-Za-z0-9_.]+)"')


def offered_switches(series):
    """What our patches add to the template as 0 or 1: a switch, however the code reads it."""
    return set(added_by_us(series, r'^\+()(Playerbots\.[A-Za-z0-9_.]+)\s*=\s*"?[01]"?\s*$'))


def test_a_stock_line_that_a_patch_of_ours_only_moves_is_not_ours(tmp_path):
    cpp = '    x = {}("Playerbots.{}", true);\n'
    for name, text in (
            ("0001-moves-stock-lines", "-Playerbots.Stock = 1\n+Playerbots.Stock = 1\n"
             + "-" + cpp.format("GetOption<bool>", "Stock") + "+" + cpp.format("GetOption<bool>", "Stock")),
            ("0002-changes-stock-numbers", "-Playerbots.Turned = 1\n+Playerbots.Turned = 0\n"
             "-Playerbots.Count = 5\n+Playerbots.Count = 1\n"),
            ("0003-adds-a-switch", "+Playerbots.Ours = 1\n+" + cpp.format("GetOption<bool>", "Ours")),
            ("0004-moves-ours", "-Playerbots.Ours = 1\n+Playerbots.Ours = 0\n"
             + "-" + cpp.format("GetOption<bool>", "Ours") + "+" + cpp.format("SwitchOption", "Ours"))):
        (tmp_path / f"{name}.patch").write_text(text, encoding="utf-8")
    assert offered_switches(tmp_path) == {"Playerbots.Ours"}
    assert last_readers(tmp_path) == {"Playerbots.Ours": "SwitchOption"}


def test_every_switch_of_the_local_playerbots_patches_reads_an_unreadable_value_as_off():
    # AGENTS.md: an invalid value means off. GetOption<bool> takes its default for one, so a switch of ours goes through
    # patch 0117's SwitchOption. SotaTactics judges its text itself (patch 0096).
    series = Path(__file__).resolve().parents[3] / "patches/mod-playerbots"
    readers = last_readers(series)
    assert set(readers) == PLAYERBOTS_OURS  # the console says of these that an invalid value is off
    offered = offered_switches(series)
    assert len(offered) >= 18
    assert not sorted(offered - set(readers)), "read these with SwitchOption (PlayerbotAIConfig.cpp)"
    assert readers.pop("Playerbots.SotaTactics").startswith("Sota::TacticsOn")
    assert not sorted(key for key, reader in readers.items() if reader != "SwitchOption")
