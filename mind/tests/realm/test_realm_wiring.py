from conftest import run
from leeroy_mind.__main__ import main
from leeroy_mind.app import MindApp
from leeroy_mind.config import load_config
from leeroy_mind.realm import cli, protocol
from leeroy_mind.testing.fake_llm import FakeLLM


def test_main_routes_realm_before_application_start(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "realm_main", lambda argv: seen.append(argv) or 7)
    assert main(["realm", "status", "--data-dir", "invented"]) == 7
    assert seen == [["status", "--data-dir", "invented"]]


def test_main_help_lists_realm(capsys):
    import pytest
    with pytest.raises(SystemExit) as exited:
        main(["--help"])
    assert exited.value.code == 0 and "realm" in capsys.readouterr().out


def test_root_loader_accepts_realm_extension_without_warning(tmp_path, caplog):
    path = tmp_path / "mind.toml"
    path.write_text("[realm]\nenabled = false\n")
    load_config(path)
    assert not any("unknown" in row.message and "realm" in row.message for row in caplog.records)


def test_real_mindapp_always_attaches_realm_last_and_switched_off(tmp_path, clock):
    from shipped_off import off
    # every switch that defaults on (2026-11-25) off: the server, which attaches after it, too
    (tmp_path / "mind.toml").write_text(off(), encoding="utf-8")
    app = MindApp(load_config(tmp_path / "mind.toml"), tmp_path, llm=FakeLLM(), clock=clock)
    try:
        assert app.realm is not None and not app.realm.enabled
        assert app._background[-1] == app.realm.run
        assert app._shutdown_drains[-2:] == [app.realm.close, app.gpu_runs.close]  # GPU runs attach after
        assert app.skip_event_rows >= protocol.NOISY - {"channel_chat"}
        assert "channel_chat" not in app.skip_event_rows
        assert app._handlers["bg_end"] == [app.realm.on_event]
        assert app.stopping is False
        assert app.bodies is app.realm.bodies
        assert app._before_handlers["hello"][-1] == app.realm.on_presence
        assert app._before_handlers["login"][-1] == app.realm.on_presence
        assert app._shutdown_receipts["realm_job"][-1] == app.realm.on_job
        assert app._shutdown_receipts["job"][-1] == app.realm.on_bot_job
        assert app._shutdown_receipts["realm_pvp"][-1] == app.realm.on_realm_pvp
        assert app._connection_hooks[-1] == app.realm.on_connection
    finally:
        run(app.realm.close())
        app.store.close()
