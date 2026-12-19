"""The owner movement tap, the mind's side (telemetry/README.md): the arm on a hello that lists it,
each owner_move batch kept in mind-data/telemetry/move.db and never in mind.db, the [telemetry]
switch, and the read path."""
import asyncio
import dataclasses
import json
import logging
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import run
from leeroy_mind.protocol import Hello, encode_command, event_type, parse_event
from leeroy_mind.telemetry import movedb, protocol as mp
from leeroy_mind.telemetry.config import TelemetryCfg, load_telemetry_config
from leeroy_mind.telemetry.service import OwnerMoveTap
from leeroy_mind.testing.wire import bridge_send

FIXTURE = Path(__file__).resolve().parents[3] / "modules/mod-leeroy/tests/fixtures/owner_move_protocol.jsonl"
COLUMNS = ("t", "ct", "map", "x", "y", "z", "o", "f", "speed", "target", "target_entry", "spell")


def rows():
    return [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line]


def message(name):
    return next(row["msg"] for row in rows() if row["name"] == name)


def batch(**over):
    mp.register()
    return dataclasses.replace(parse_event(json.dumps(message("batch"))), **over)


class Clock:
    def __init__(self, t=1_700_000_000.0):
        self.t = t

    def now(self):
        return self.t


def rig(tmp_path, *, refuse=""):
    mp.register()
    sent = []

    @bridge_send
    async def send(cmd, **kwargs):
        from leeroy_mind.protocol import Ack
        sent.append((cmd, kwargs))
        return Ack(0, cmd.id, not refuse, refuse)
    app = SimpleNamespace(data_dir=tmp_path, clock=Clock(), bridge=SimpleNamespace(send=send),
                          stopping=False)
    return app, OwnerMoveTap(app), sent


async def settle(tap):
    task = asyncio.create_task(tap.run())
    for _ in range(50):
        await asyncio.sleep(0)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


def stored(tmp_path):
    conn = sqlite3.connect(movedb.path_for(tmp_path))
    try:
        return conn.execute("SELECT " + ",".join(COLUMNS) + " FROM sample ORDER BY rowid").fetchall()
    finally:
        conn.close()


def hello(*features):
    return Hello(0, "mod-leeroy", "0.1.0", 21, 1, features=tuple(features))


# -- the wire ------------------------------------------------------------------------------------

def test_the_native_batch_line_parses_into_one_array_per_field():
    ev = batch()
    assert type(ev) is mp.OwnerMove and event_type(ev) == "owner_move"
    assert ev.guid == 1 and ev.seq == 3 and ev.hz == 10 and ev.dropped == 0
    assert ev.t == (1700000000100, 1700000000350, 1700000000900)
    assert ev.f == (24577, 24645, 8192) and ev.target_entry == (0, 36612, 36612)
    assert mp.problem(ev) is None


def test_the_arm_command_is_the_line_native_parses():
    mp.register()
    for row in rows():
        if row["kind"] == "command" and row["valid"]:
            msg = row["msg"]
            cmd = mp.OwnerMoveArm(msg["id"], msg["on"])
            assert json.loads(encode_command(cmd, msg["ts"])) == msg


@pytest.mark.parametrize("change,code", [
    ({"x": (1, 2)}, "shape"),
    ({name: () for name in COLUMNS}, "shape"),
    ({name: (0,) * 65 for name in COLUMNS} | {"t": (1,) * 65}, "shape"),
    ({"o": (0, 6284, 0)}, "range"),
    ({"x": (0, 1 << 31, 0)}, "range"),
    ({"t": (0, 1, 2)}, "range"),
    ({"speed": (0, 65536, 0)}, "range"),
    ({"spell": (0, -1, 0)}, "range"),
    ({"f": (0, True, 0)}, "range"),
    ({"ts": 1 << 63}, "header"),
    ({"ts": -1}, "header"),
    ({"hz": 1}, "header"),
    ({"guid": 0}, "header"),
    ({"seq": 0}, "header"),
    ({"dropped": -1}, "header"),
])
def test_a_malformed_batch_is_named_by_a_code(change, code):
    assert mp.problem(batch(**change)) == code


# -- [telemetry] ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text,on", [
    (None, True), ("", True), ("[telemetry]\n", True), ("[telemetry]\nowner_move = true\n", True),
    ("[telemetry]\nowner_move = false\n", False), ('[telemetry]\nowner_move = "yes"\n', False),
    ("[telemetry]\nowner_move = 1\n", False), ("[telemetry]\nbogus = true\n", False),
    ('telemetry = "on"\n', False), ("[telemetry\n", False),
])
def test_the_switch_is_on_when_missing_and_off_when_invalid(tmp_path, text, on):
    path = tmp_path / "mind.toml"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    assert load_telemetry_config(path) == TelemetryCfg(owner_move=on)


def test_an_invalid_switch_is_logged_once_without_its_value(tmp_path, caplog):
    path = tmp_path / "mind.toml"
    path.write_text('[telemetry]\nowner_move = "banana-7731"\n', encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            assert load_telemetry_config(path).owner_move is False
    lines = [r.getMessage() for r in caplog.records if "telemetry" in r.getMessage()]
    assert lines == ["telemetry_config_invalid key=owner_move"]
    assert "banana" not in caplog.text


# -- move.db ---------------------------------------------------------------------------------------

def test_move_db_is_made_on_demand_with_its_own_version(tmp_path):
    path = movedb.path_for(tmp_path)
    assert path == tmp_path / "telemetry" / "move.db" and not path.parent.exists()
    conn = movedb.open_db(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == movedb.SCHEMA_VERSION == 1
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert tables == {"sample", "batch"}
    finally:
        conn.close()
    movedb.open_db(path).close()   # again: nothing to do
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version=2")
    conn.close()
    with pytest.raises(movedb.MoveDbError, match="schema"):
        movedb.open_db(path)


# -- the service -----------------------------------------------------------------------------------

def test_a_hello_that_lists_it_arms_it_for_the_connection(tmp_path, caplog):
    async def scenario():
        app, tap, sent = rig(tmp_path)
        await tap.connection(True)
        await tap.on_event(hello("playstyle", mp.FEATURE))
        await settle(tap)
        assert [(type(cmd), cmd.on, kw.get("preserve_id")) for cmd, kw in sent] == [(mp.OwnerMoveArm, True, True)]
        await settle(tap)
        assert len(sent) == 1                              # once per hello
        await tap.connection(False)
        await tap.connection(True)
        await tap.on_event(hello(mp.FEATURE))              # a new connection arms it again
        await settle(tap)
        assert len(sent) == 2
    caplog.set_level(logging.INFO, "leeroy_mind")
    run(scenario())
    assert [r.getMessage() for r in caplog.records if "owner_move" in r.getMessage()] == ["owner_move_armed"] * 2


def test_an_older_native_is_never_sent_the_command(tmp_path, caplog):
    async def scenario():
        app, tap, sent = rig(tmp_path)
        await tap.connection(True)
        for _ in range(2):
            await tap.on_event(hello("playstyle"))
            await settle(tap)
        assert sent == []
    caplog.set_level(logging.INFO, "leeroy_mind")
    run(scenario())
    assert [r.getMessage() for r in caplog.records if "owner_move" in r.getMessage()] == [
        "owner_move_native_unsupported"]


@pytest.mark.parametrize("error,code", [
    ("not_connected", "not_connected"), ("disabled", "disabled"), ("bad field: on", "arm_bad_field"),
    ("handler error", "handler_error"), ("unknown type: owner_move", "unknown_type_owner_move"),
    ("", "other"), ("%%%", "other"),
])
def test_a_refused_arm_is_logged_by_a_code_the_ledger_matches(tmp_path, caplog, error, code):
    from leeroy_mind.verify import ledger
    async def scenario():
        app, tap, sent = rig(tmp_path, refuse=error or "x")
        if not error:
            async def send(cmd, **kwargs):
                from leeroy_mind.protocol import Ack
                sent.append((cmd, kwargs))
                return Ack(0, cmd.id, False, "")
            app.bridge = SimpleNamespace(send=send)
        await tap.connection(True)
        await tap.on_event(hello(mp.FEATURE))
        await settle(tap)
        assert len(sent) == 1
    caplog.set_level(logging.INFO, "leeroy_mind")
    run(scenario())
    assert f"owner_move_refused: code={code}" in caplog.text
    feature = next(f for f in ledger.load_features() if f.id == "owner_move")
    refused = next(e for e in feature.evidence if e.id == "refused")
    found = refused.pattern.search(f"owner_move_refused code={code}")
    assert found and found.group("code") == code


def test_each_batch_is_kept_in_move_db(tmp_path, caplog):
    async def scenario():
        app, tap, sent = rig(tmp_path)
        assert not movedb.path_for(tmp_path).exists()
        await tap.on_event(batch())
        await tap.on_event(batch(seq=4, t=(1700000001100, 1700000001200, 1700000001300)))
        await tap.close()
    caplog.set_level(logging.INFO, "leeroy_mind")
    run(scenario())
    got = stored(tmp_path)
    assert len(got) == 6
    msg = message("batch")
    assert got[0] == tuple(msg[name][0] for name in COLUMNS)
    assert got[2] == tuple(msg[name][2] for name in COLUMNS)
    conn = sqlite3.connect(movedb.path_for(tmp_path))
    try:
        assert conn.execute("SELECT guid,seq,hz,samples,dropped FROM batch ORDER BY id").fetchall() == [
            (1, 3, 10, 3, 0), (1, 4, 10, 3, 0)]
        assert conn.execute("SELECT DISTINCT guid FROM sample").fetchall() == [(1,)]
    finally:
        conn.close()
    lines = [r.getMessage() for r in caplog.records if "owner_move" in r.getMessage()]
    assert lines == ["owner_move_stored: batches=1 samples=3 dropped=0 gaps=0 invalid=0 failed=0"]


def test_the_summary_counts_each_ten_minutes_gaps_and_refusals(tmp_path, caplog):
    async def scenario():
        app, tap, sent = rig(tmp_path)
        await tap.on_event(batch(seq=3))
        await tap.on_event(batch(seq=6, dropped=2))      # 4 and 5 never came
        await tap.on_event(batch(seq=1))                 # a restarted worldserver: no gap
        await tap.on_event(batch(x=(1,)))                # refused
        await tap.on_event(batch(x=(1,)))
        app.clock.t += 600
        await tap.on_event(batch(seq=2))
        await tap.close()
    caplog.set_level(logging.INFO, "leeroy_mind")
    run(scenario())
    lines = [r.getMessage() for r in caplog.records if "owner_move" in r.getMessage()]
    assert lines == ["owner_move_stored: batches=1 samples=3 dropped=0 gaps=0 invalid=0 failed=0",
                     "owner_move_batch_invalid: code=shape",
                     "owner_move_stored: batches=3 samples=9 dropped=2 gaps=2 invalid=2 failed=0"]
    assert len(stored(tmp_path)) == 12


def test_a_batch_sqlite_cannot_hold_is_refused_not_a_database_failure(tmp_path, caplog):
    async def scenario():
        app, tap, sent = rig(tmp_path)
        await tap.on_event(batch(seq=3))
        conn = tap.conn
        await tap.on_event(batch(seq=4, ts=1 << 63))
        assert tap.conn is conn and not tap.failing   # the connection stays open
        await tap.on_event(batch(seq=5))
        await tap.close()
    caplog.set_level(logging.INFO, "leeroy_mind")
    run(scenario())
    lines = [r.getMessage() for r in caplog.records if "owner_move" in r.getMessage()]
    assert "owner_move_batch_invalid: code=header" in lines
    assert not any("db_failed" in line for line in lines)
    assert len(stored(tmp_path)) == 6


def test_a_move_db_that_cannot_be_written_is_counted_never_raised(tmp_path, caplog):
    async def scenario():
        app, tap, sent = rig(tmp_path)
        (tmp_path / "telemetry").write_text("not a directory", encoding="utf-8")
        for seq in (3, 4, 5):
            await tap.on_event(batch(seq=seq))
        app.clock.t += 600
        (tmp_path / "telemetry").unlink()
        await tap.on_event(batch(seq=6))
        await tap.close()
    caplog.set_level(logging.INFO, "leeroy_mind")
    run(scenario())
    lines = [r.getMessage() for r in caplog.records if "owner_move" in r.getMessage()]
    assert lines[0].startswith("owner_move_db_failed: code=") and len(lines) == 2
    assert lines[1] == "owner_move_stored: batches=1 samples=3 dropped=0 gaps=0 invalid=0 failed=3"
    assert len(stored(tmp_path)) == 3


def test_a_locked_move_db_fails_the_batch_quickly_and_the_next_one_is_kept(tmp_path, caplog):
    import time
    async def scenario():
        app, tap, sent = rig(tmp_path)
        await tap.on_event(batch(seq=3))
        other = sqlite3.connect(movedb.path_for(tmp_path), timeout=0)
        other.execute("BEGIN EXCLUSIVE")
        started = time.monotonic()
        await tap.on_event(batch(seq=4))
        assert time.monotonic() - started < 3
        other.rollback()
        other.close()
        await tap.on_event(batch(seq=5))
        await tap.close()
    caplog.set_level(logging.INFO, "leeroy_mind")
    run(scenario())
    assert len(stored(tmp_path)) == 6
    assert "owner_move_db_failed: code=OperationalError" in caplog.text


def test_the_app_keeps_batches_out_of_mind_db(tmp_path):
    from selfies.fakes import mind_app
    app = mind_app(tmp_path)
    try:
        assert app.owner_move is not None and "owner_move" in app.skip_event_rows
        run(app.handle(batch()))
        assert app.store.conn.execute("SELECT count(*) FROM game_event WHERE type='owner_move'").fetchone()[0] == 0
        assert len(stored(tmp_path)) == 3
    finally:
        run(app.stop())


def test_the_switch_off_attaches_nothing(tmp_path):
    from selfies.fakes import mind_app
    app = mind_app(tmp_path, toml="[telemetry]\nowner_move = false\n")
    try:
        assert app.owner_move is None and "owner_move" not in app.skip_event_rows
    finally:
        run(app.stop())


# -- the read path ---------------------------------------------------------------------------------

def write(tmp_path, samples, *, guid=1, seqs=None):
    """samples: (t_ms, x, y, o_mrad, f[, ct]) rows, one batch each unless seqs says otherwise; ct is
    his client's ms, 0 (a world-tick read) when left out."""
    conn = movedb.open_db(movedb.path_for(tmp_path))
    try:
        for i, (t, x, y, o, f, *ct) in enumerate(samples):
            ev = batch(guid=guid, seq=(seqs[i] if seqs else i + 1), t=(t,), ct=(ct[0] if ct else 0,), map=(571,),
                       x=(x,), y=(y,), z=(0,), o=(o,), f=(f,), speed=(700,), target=(0,), target_entry=(0,),
                       spell=(0,))
            movedb.insert(conn, ev, received_ms=t)
    finally:
        conn.close()


def cli(tmp_path, *extra):
    from leeroy_mind.__main__ import main
    return main(["telemetry", "move", "--data-dir", str(tmp_path), *extra])


def test_the_read_path_reports_hours_moving_share_turn_rate_and_speed(tmp_path, capsys):
    forward = mp.FORWARD | mp.PACKET
    base = 1_700_000_000_000
    # still 2 s, then running east at 7 yd/s for 2 s while turning 0.3 rad/s, then a 60 s gap
    samples = [(base, 0, 0, 0, 0), (base + 1000, 0, 0, 0, 0), (base + 2000, 0, 0, 0, forward)]
    for i in range(1, 5):
        samples.append((base + 2000 + 500 * i, 350 * i, 0, 150 * i, forward))
    samples.append((base + 64000, 1400, 0, 600, 0))
    write(tmp_path, samples)
    assert cli(tmp_path, "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["samples"] == 8 and out["batches"] == 8 and out["packets"] == 5
    assert out["hours"] == pytest.approx(4000 / 3_600_000)
    assert out["moving_share"] == pytest.approx(0.5)
    assert out["turn_rate_moving_deg_s"]["n"] == out["turn_rate_turning_deg_s"]["n"] == 4
    assert out["turn_rate_moving_deg_s"]["median"] == pytest.approx(17.2, abs=1)
    assert out["turn_rate_turning_deg_s"]["median"] == pytest.approx(17.2, abs=1)
    assert out["speed_yd_s"]["n"] == 4
    assert out["speed_yd_s"]["median"] == pytest.approx(7.0, abs=0.1)
    assert out["gaps"] == 0 and out["dropped"] == 0
    assert cli(tmp_path) == 0
    text = capsys.readouterr().out
    assert "8 samples" in text and "moving 50%" in text
    assert "turn rate over all moving steps" in text and "turn rate over turning steps only" in text


def test_step_rates_are_timed_by_his_client_clock(tmp_path, capsys):
    """The server stamps a packet when its map update runs (one world tick of jitter); his client
    stamps it when he pressed or turned. Steps between two packets use the client's spacing."""
    forward = mp.FORWARD | mp.PACKET
    base, client = 1_700_000_000_000, 5_000_000
    samples, t = [(base, 0, 0, 0, forward, client)], base
    for i, jitter in enumerate((450, 550, 450, 550, 450, 550), start=1):
        t += jitter
        samples.append((t, 350 * i, 0, 150 * i, forward, client + 500 * i))
    # his client restarted: its clock went back, so this step falls back to the server's spacing
    samples.append((t + 500, 350 * 7, 0, 150 * 7, forward, 100))
    write(tmp_path, samples)
    assert cli(tmp_path, "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["speed_yd_s"]["n"] == 7
    assert out["speed_yd_s"]["median"] == out["speed_yd_s"]["p90"] == pytest.approx(7.0, abs=0.1)
    assert out["turn_rate_moving_deg_s"]["p90"] == pytest.approx(17.2, abs=0.5)


def test_packets_the_server_stamped_in_the_same_ms_still_make_a_step(tmp_path, capsys):
    """Two of his packets handled in one map update share the server's ms but not his client's: the
    step is timed by the client, not dropped for a zero server spacing."""
    forward = mp.FORWARD | mp.PACKET
    base, client = 1_700_000_000_000, 5_000_000
    write(tmp_path, [(base, 0, 0, 0, forward, client), (base, 70, 0, 50, forward, client + 100)])
    assert cli(tmp_path, "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["speed_yd_s"]["n"] == 1 and out["speed_yd_s"]["median"] == pytest.approx(7.0, abs=0.05)
    assert out["turn_rate_moving_deg_s"]["n"] == out["turn_rate_turning_deg_s"]["n"] == 1
    assert out["turn_rate_turning_deg_s"]["median"] == pytest.approx(28.6, abs=0.5)


def test_a_step_without_a_usable_clock_is_not_a_step(tmp_path, capsys):
    forward = mp.FORWARD | mp.PACKET
    base = 1_700_000_000_000
    # same server ms and no client clock (0): no duration to time it by
    # and a client spacing over a second is not a step either
    write(tmp_path, [(base, 0, 0, 0, forward, 0), (base, 70, 0, 50, forward, 0),
                     (base + 500, 140, 0, 100, forward, 7000), (base + 900, 210, 0, 150, forward, 8500)])
    assert cli(tmp_path, "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["speed_yd_s"]["n"] == 2   # base -> base+500 by the server, and +500 -> +900 by the server


def test_the_turn_rate_over_moving_steps_and_over_turning_steps(tmp_path, capsys):
    forward = mp.FORWARD | mp.PACKET
    base = 1_700_000_000_000
    rows = [(0, 0, forward), (500, 150, forward), (1000, 300, forward), (1500, 300, forward),
            (2000, 300, mp.PACKET), (2500, 600, mp.PACKET | mp.FACING)]
    write(tmp_path, [(base + t, 0, 0, o, f, 1000 + t) for t, o, f in rows])
    assert cli(tmp_path, "--json") == 0
    out = json.loads(capsys.readouterr().out)
    moving, turning = out["turn_rate_moving_deg_s"], out["turn_rate_turning_deg_s"]
    # every step from a moving packet, a straight one counting as 0: two turns, two straight
    assert moving["n"] == 4 and moving["median"] == pytest.approx(0.25) and moving["p90"] == pytest.approx(17.25)
    # only the steps his facing changed in, moving or standing (the mouse turn at 34 deg/s)
    assert turning["n"] == 3 and turning["median"] == pytest.approx(17.25)
    assert turning["p90"] == pytest.approx(34.25)


def test_the_read_path_counts_only_the_days_asked(tmp_path, capsys):
    import time
    now = int(time.time() * 1000)
    write(tmp_path, [(now - 10 * 86_400_000, 0, 0, 0, 0), (now - 1000, 0, 0, 0, 0), (now, 0, 0, 0, 0)])
    assert cli(tmp_path, "--json", "--since", "2") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["samples"] == 2 and out["hours"] == pytest.approx(1000 / 3_600_000)


@pytest.mark.parametrize("setup,words", [
    ("PRAGMA user_version=2", "schema 2 is newer than 1"),
    ("CREATE TABLE other(x)", "no owner movement tables"),
    ("CREATE TABLE sample(t);PRAGMA user_version=1", "no owner movement tables"),
])
def test_the_read_path_refuses_a_file_it_cannot_read_by_name(tmp_path, capsys, setup, words):
    path = movedb.path_for(tmp_path)
    path.parent.mkdir(parents=True)
    conn = sqlite3.connect(path)
    conn.executescript(setup)
    conn.close()
    assert cli(tmp_path, "--json") == 2
    captured = capsys.readouterr()
    assert captured.out == "" and words in captured.err and "Error" not in captured.err


def test_the_read_path_without_move_db_says_so(tmp_path, capsys):
    assert cli(tmp_path, "--json") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["db"] is False and out["samples"] == 0
    assert cli(tmp_path) == 0
    assert "no move.db" in capsys.readouterr().out
    assert not movedb.path_for(tmp_path).exists()
