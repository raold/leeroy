"""The nightly Turing panel (stage `turing_panel`, no model) on the nightly harness, over the
perception harness's invented evening (tests/perception/conftest.py)."""
import asyncio
import json
from pathlib import Path

from leeroy_mind.__main__ import main
from leeroy_mind.nightly.pipeline import STAGES
from leeroy_mind.nightly.runner import NightRunner
from leeroy_mind.turing import night, panel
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
    rows = {r["metric"]: r for r in h.store.conn.execute(
        "SELECT * FROM turing_panel WHERE night=?", (h.night,))}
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
    asyncio.run(panel.stage_panel(again))  # a resumed night: the unit is done, nothing rewritten
    assert h.store.conn.execute("SELECT count(*) FROM turing_panel").fetchone()[0] == len(rows)
    assert h.store.conn.execute("SELECT count(*) FROM night_step WHERE night=? AND stage=? "
                                "AND unit='perception'", (h.night, panel.STAGE_PANEL)).fetchone()[0] == 1


def test_a_failing_unit_writes_nothing_and_counts_one_failure(h, monkeypatch):
    def broken(conn, **kw):
        raise ValueError("boom")
    monkeypatch.setitem(panel.UNITS, "perception", broken)
    (h.settings.data_dir / "mind.toml").write_bytes(ON)
    ctx = h.ctx(window=(T0 - 3600, T0 + 80000))
    asyncio.run(panel.stage_panel(ctx))
    assert ctx.failures[panel.STAGE_PANEL] == 1
    assert h.store.conn.execute("SELECT count(*) FROM turing_panel").fetchone()[0] == 0


def test_the_panel_cli_needs_no_panel_table(h, capsys):
    evening(h.store)
    with h.store.transaction():
        h.store.conn.execute("DROP TABLE turing_panel")  # a live mind.db not migrated yet
    root = str(Path(h.store.conn.execute("PRAGMA database_list").fetchone()[2]).parent)
    assert main(["turing", "panel", "--json", "--data-dir", root]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["perception.bg_result"] == {"value": None, "n": 0}  # the evening is in 2027
    assert main(["turing", "panel", "--data-dir", root]) == 0
    out = capsys.readouterr().out
    assert "perception.combat_unknown" in out and "Testmage" not in out
