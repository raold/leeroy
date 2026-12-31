"""The nightly Turing panel (stage `turing_panel`, no model) on the nightly harness, over the
perception harness's invented evening (tests/perception/conftest.py)."""
import asyncio
import json
import threading
from pathlib import Path

from leeroy_mind.__main__ import main
from leeroy_mind.nightly.pipeline import STAGES
from leeroy_mind.nightly.runner import NightRunner
from leeroy_mind.turing import night, panel, play, speech_panel
from nightly.conftest import h  # noqa: F401
from perception.conftest import T0, evening

ON = b"[turing]\nenabled = true\n"


def names(runner):
    return [s.name for s in runner.stages]


def test_panel_stage_attached_after_threads_with_no_model(tmp_path):
    runner = NightRunner(STAGES, lambda n, w: None)
    (tmp_path / "mind.toml").write_bytes(ON)
    assert night.attach(runner, tmp_path) is True
    order = names(runner)
    assert order[order.index("threads") + 1] == panel.STAGE_PANEL == "turing_panel"
    assert next(s for s in runner.stages if s.name == panel.STAGE_PANEL).model is None
    assert "turing" in order  # the judge's stage is still there


def test_panel_stage_off_when_turing_off(tmp_path):
    runner = NightRunner(STAGES, lambda n, w: None)
    (tmp_path / "mind.toml").write_bytes(b"[turing]\nenabled = false\n")
    assert night.attach(runner, tmp_path) is False
    assert panel.attach_panel(runner, tmp_path) is False
    assert panel.STAGE_PANEL not in names(runner)
    (tmp_path / "mind.toml").write_bytes(b"[turing]\nenabled = true\nshout = 1\n")  # invalid: off
    assert panel.attach_panel(runner, tmp_path) is False


def test_panel_unit_writes_one_row_per_metric(h):
    evening(h.store)
    (h.settings.data_dir / "mind.toml").write_bytes(ON)
    h.clock.set(T0 + 86400)
    ctx = h.ctx(window=(T0 - 3600, T0 + 80000))
    asyncio.run(panel.stage_panel(ctx))
    every = {r["metric"]: r for r in h.store.conn.execute(
        "SELECT * FROM turing_panel WHERE night=?", (h.night,))}
    assert not ctx.failures.get(panel.STAGE_PANEL)
    assert set(every) - {k for k in every if k.startswith("perception.")} == (
        set(speech_panel.NAMES) | set(play.NAMES))
    rows = {k: r for k, r in every.items() if k.startswith("perception.")}
    assert set(rows) == {
        "perception.bg_result", "perception.boss_name_block", "perception.kill_time",
        "perception.meter_rank", "perception.his_death", "perception.achievement",
        "perception.location_contradiction", "perception.stale_anchor",
        "perception.combat_unknown", "perception.tokens_raid", "perception.tokens_party",
        "perception.tokens_guild"}
    assert (rows["perception.bg_result"]["value"], rows["perception.bg_result"]["n"]) == (0.0, 1)
    assert (rows["perception.his_death"]["value"], rows["perception.his_death"]["n"]) == (0.5, 2)
    assert (rows["perception.combat_unknown"]["value"], rows["perception.combat_unknown"]["n"]) == (1.0, 9)
    assert rows["perception.tokens_guild"]["n"] == 3 and rows["perception.tokens_raid"]["value"] > 0
    assert all(r["family"] == "" and r["ts"] == h.clock.now() for r in rows.values())
    again = h.ctx(window=(T0 - 3600, T0 + 80000))
    asyncio.run(panel.stage_panel(again))  # a resumed night: the units are done, nothing rewritten
    assert h.store.conn.execute("SELECT count(*) FROM turing_panel").fetchone()[0] == len(every)
    for unit in ("perception", "speech", "play"):
        assert h.store.conn.execute("SELECT count(*) FROM night_step WHERE night=? AND stage=? "
                                    "AND unit=?", (h.night, panel.STAGE_PANEL, unit)).fetchone()[0] == 1


def test_every_unit_takes_the_documented_keywords(h):
    evening(h.store)
    for unit, compute in panel.UNITS.items():
        got = compute(h.store.conn, human=1, start=T0 - 3600, end=T0 + 80000, names=("Testmage",),
                      stop=threading.Event())
        assert got or unit == "picker", unit  # no picker is installed here
        assert all(isinstance(m, panel.Metric) for m in got.values()), unit


def test_the_speech_unit_reads_his_circle_at_the_windows_end(h, monkeypatch):
    from leeroy_mind.talk.circle import CIRCLE_N, close_circle
    evening(h.store)
    seen = {}
    monkeypatch.setattr(speech_panel, "speech_panel", lambda conn, **kw: seen.update(kw) or {})
    panel.speech(h.store.conn, human=1, start=T0 - 3600, end=T0 + 80000, names=("Testmage",))
    assert seen == {"human": 1, "start": T0 - 3600, "end": T0 + 80000, "his_names": ("Testmage",),
                    "circle": close_circle(h.store.conn, human=1, n=CIRCLE_N, now=T0 + 80000)}
    assert len(seen["circle"]) == min(CIRCLE_N, h.store.conn.execute(
        "SELECT count(*) FROM cast_member WHERE guid != 1").fetchone()[0])


def test_a_failing_unit_writes_nothing_and_counts_one_failure(h, monkeypatch):
    def broken(conn, **kw):
        raise ValueError("boom")
    monkeypatch.setitem(panel.UNITS, "perception", broken)
    (h.settings.data_dir / "mind.toml").write_bytes(ON)
    ctx = h.ctx(window=(T0 - 3600, T0 + 80000))
    asyncio.run(panel.stage_panel(ctx))
    assert ctx.failures[panel.STAGE_PANEL] == 1
    assert h.store.conn.execute("SELECT count(*) FROM turing_panel WHERE metric LIKE "
                                "'perception.%'").fetchone()[0] == 0
    assert h.store.conn.execute("SELECT count(*) FROM turing_panel").fetchone()[0] == len(
        speech_panel.NAMES) + len(play.NAMES)  # the other units still run


def test_the_panel_cli_needs_no_panel_table(h, capsys):
    evening(h.store)
    with h.store.transaction():
        h.store.conn.execute("DROP TABLE turing_panel")  # a live mind.db not migrated yet
    root = str(Path(h.store.conn.execute("PRAGMA database_list").fetchone()[2]).parent)
    assert main(["turing", "panel", "--json", "--data-dir", root]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["perception.bg_result"] == {"value": None, "n": 0}  # the evening is in 2027
    assert set(speech_panel.NAMES) <= set(data)
    assert data["dm.ratio_median"] == {"value": None, "n": 0}
    assert main(["turing", "panel", "--data-dir", root]) == 0
    out = capsys.readouterr().out
    assert "perception.combat_unknown" in out and "Testmage" not in out
    lines = out.splitlines()
    assert lines.index("perception:") < lines.index("speech:")
    assert "  perception.bg_result: - (n 0)  P1 baseline 0%, target >= 90%" in lines
    assert "  dm.ratio_median: - (n 0)  S3 baseline 1.9-2.1, target 0.7-1.0" in lines
    assert "  dm.hedged: - (n 0)  S19 baseline 11.5% (his 1.3%), report only" in lines
    assert "  flags.per100: - (n 0)  F1 baseline none yet, trend only" in lines


def test_the_panel_cli_prints_each_value_by_its_kind(capsys, monkeypatch, tmp_path):
    from leeroy_mind.turing import cli
    monkeypatch.setattr(panel, "UNITS", {"one": lambda conn, **kw: {
        "dm.shorter_share": panel.Metric(0.125, 8), "dm.p90_words": panel.Metric(41.256, 8),
        "guild.disagree_per_agree": panel.Metric(0.25, 30),
        "discord.disagree_per_agree": panel.Metric(0.0, 3), "new.metric": panel.Metric(2.5, 1)}})
    monkeypatch.setattr(cli, "_human", lambda conn: 1)
    import sqlite3
    db = tmp_path / "mind.db"
    sqlite3.connect(db).execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)").connection.commit()
    assert main(["turing", "panel", "--data-dir", str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "one:",
        "  dm.shorter_share: 12.5% (n 8)  S4 baseline < 10%, target >= 35%",
        "  dm.p90_words: 41.26 (n 8)  S5 baseline 96, target <= 40",
        "  guild.disagree_per_agree: 1:4 (n 30)  S22 baseline 1:36, target >= 1:6",
        "  discord.disagree_per_agree: 0:1 (n 3)  S23 baseline 1:6, target >= 1:3",
        "  new.metric: 2.5 (n 1)"]
