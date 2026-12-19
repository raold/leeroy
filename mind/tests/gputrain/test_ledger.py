from dataclasses import replace

import pytest

from leeroy_mind.gputrain.ledger import (LEDGER, OUTCOMES, Receipt, clear_active, go_digest,
                                         next_attempt, plans, read_active, record_go, write_active,
                                         write_receipt)
from leeroy_mind.gputrain.plan import PlanError

from .conftest import PICKER_1, replace_plan, write_plan

RECEIPT = Receipt(
    id="picker-1", attempt=1, track="picker", digest="ab" * 32, outcome="login_abort", code="login",
    started=100.0, ended=160.0, phases=[{"name": "bench", "state": "stopped"}], quiet_s=60.0,
    vram_peak_mb=18000, last_checkpoint=None, outputs={"model": "cd" * 32}, metrics={"auc": 0.8},
    kill_ms=3200, restore_ms=11000, live_gpu=True, by="console")


def ledger_lines(tmp_path):
    return (tmp_path / LEDGER).read_text(encoding="utf-8").splitlines()


def test_go_is_recorded_against_the_digest(tmp_path):
    record_go(tmp_path, "picker-1", "ab" * 32, by="console", now=1.0)
    assert go_digest(tmp_path, "picker-1") == "ab" * 32 and go_digest(tmp_path, "photo-pilot") is None


def test_the_newest_go_wins_so_a_changed_plan_needs_a_new_go(tmp_path):
    record_go(tmp_path, "picker-1", "ab" * 32, by="console", now=1.0)
    record_go(tmp_path, "picker-1", "cd" * 32, by="cli", now=2.0)
    assert go_digest(tmp_path, "picker-1") == "cd" * 32


@pytest.mark.parametrize("pid, dig", [("../x", "ab" * 32), ("picker-1", "xyz")])
def test_go_refuses_a_bad_id_or_digest(tmp_path, pid, dig):
    with pytest.raises(ValueError):
        record_go(tmp_path, pid, dig, by="cli", now=1.0)


def test_receipt_writes_file_ledger_line_and_row(tmp_path, migrated_db):
    write_receipt(tmp_path, RECEIPT, migrated_db)
    assert (tmp_path / "gputrain/runs/picker-1/1/receipt.json").is_file()
    assert migrated_db.execute("SELECT run, attempt, outcome FROM gpu_run").fetchall() == [("picker-1", 1, "login_abort")]
    assert len(ledger_lines(tmp_path)) == 1


def test_receipt_without_a_table_or_connection_still_writes_the_file(tmp_path):
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(":memory:")) as conn:
        write_receipt(tmp_path, RECEIPT, conn)
    write_receipt(tmp_path, replace(RECEIPT, attempt=2))
    assert len(ledger_lines(tmp_path)) == 2


@pytest.mark.parametrize("bad", [dict(metrics={"auc": "high"}), dict(metrics={"auc": float("nan")}),
                                 dict(metrics={"auc": float("inf")}), dict(metrics={"auc": True}),
                                 dict(outputs={"model": "not-a-digest"}), dict(outcome="crashed"),
                                 dict(attempt=0), dict(id="../evil")])
def test_receipt_refuses_text_or_unknown_outcomes(tmp_path, bad):
    with pytest.raises(ValueError):
        write_receipt(tmp_path, replace(RECEIPT, **bad))
    assert not (tmp_path / LEDGER).exists()


def test_every_outcome_is_accepted_including_the_owner_stop(tmp_path, migrated_db):
    assert "stopped_by_owner" in OUTCOMES
    for n, outcome in enumerate(OUTCOMES, 1):
        write_receipt(tmp_path, replace(RECEIPT, attempt=n, outcome=outcome), migrated_db)
    assert migrated_db.execute("SELECT count(*) FROM gpu_run").fetchone() == (len(OUTCOMES),)


def test_a_receipt_is_never_overwritten(tmp_path):
    write_receipt(tmp_path, RECEIPT)
    with pytest.raises(FileExistsError):
        write_receipt(tmp_path, replace(RECEIPT, outcome="done"))
    assert len(ledger_lines(tmp_path)) == 1


def test_ledger_is_append_only(tmp_path):
    write_receipt(tmp_path, RECEIPT)
    first = ledger_lines(tmp_path)
    write_receipt(tmp_path, replace(RECEIPT, attempt=2))
    assert ledger_lines(tmp_path)[:1] == first and len(ledger_lines(tmp_path)) == 2


def test_next_attempt_counts_past_receipts(tmp_path):
    assert next_attempt(tmp_path, "picker-1") == 1
    write_receipt(tmp_path, RECEIPT)
    assert next_attempt(tmp_path, "picker-1") == 2 and next_attempt(tmp_path, "photo-pilot") == 1


def test_active_round_trip_and_clear(tmp_path):
    write_active(tmp_path, {"id": "picker-1", "state": "RUNNING"})
    assert read_active(tmp_path)["state"] == "RUNNING"
    clear_active(tmp_path)
    assert read_active(tmp_path) is None
    clear_active(tmp_path)


def test_plans_lists_good_and_refused_files(tmp_path):
    good = write_plan(tmp_path, PICKER_1)
    bad = write_plan(tmp_path, replace_plan(PICKER_1, dict(id="no-checks", checks=())))
    found = dict(plans(tmp_path))
    assert found[good] == PICKER_1 and isinstance(found[bad], PlanError) and found[bad].code == "no_checks"


def test_receipt_records_a_failed_kill_apart_from_its_outcome(tmp_path):
    assert RECEIPT.kill_failed is False
    path = write_receipt(tmp_path, replace(RECEIPT, kill_failed=True))
    import json
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["kill_failed"] is True and data["outcome"] == "login_abort"


def test_plans_lists_a_file_whose_inputs_are_not_a_list(tmp_path):
    good = write_plan(tmp_path, PICKER_1)
    bad = tmp_path / "gputrain" / "plans" / "bad-inputs.toml"
    bad.write_text("inputs = 3\n" + good.read_text(encoding="utf-8").split("\n[[inputs]]\n")[0] + "\n",
                   encoding="utf-8")
    found = dict(plans(tmp_path))
    assert found[good] == PICKER_1 and isinstance(found[bad], PlanError) and found[bad].code == "bad_plan"


def _locked_retry(tmp_path, conn):
    import sqlite3
    other = sqlite3.connect(tmp_path / "mind.db", autocommit=True)
    try:
        other.execute("BEGIN IMMEDIATE")
        conn.execute("PRAGMA busy_timeout=0")
        with pytest.raises(sqlite3.OperationalError):
            write_receipt(tmp_path, RECEIPT, conn)
        other.execute(
            "INSERT INTO gpu_run(run,attempt,track,digest,outcome,code,started,ended,quiet_s,vram_peak_mb,"
            "receipt) VALUES('photo-pilot',1,'photo',?,'done','',1.0,2.0,1.0,NULL,'x')", ("ef" * 32,))
        other.execute("COMMIT")
    finally:
        other.close()


def test_a_receipt_whose_row_failed_transiently_completes_on_an_identical_retry(tmp_path, migrated_db):
    _locked_retry(tmp_path, migrated_db)
    path = tmp_path / "gputrain/runs/picker-1/1/receipt.json"
    before = path.read_bytes()
    assert len(ledger_lines(tmp_path)) == 1
    assert write_receipt(tmp_path, RECEIPT, migrated_db) == path
    assert migrated_db.execute(
        "SELECT run, attempt, outcome FROM gpu_run WHERE run='picker-1'").fetchall() == [("picker-1", 1, "login_abort")]
    assert path.read_bytes() == before and len(ledger_lines(tmp_path)) == 1
    write_receipt(tmp_path, RECEIPT, migrated_db)
    assert len(ledger_lines(tmp_path)) == 1
    assert migrated_db.execute("SELECT count(*) FROM gpu_run WHERE run='picker-1'").fetchone() == (1,)


def test_a_retry_completes_a_missing_ledger_line_once(tmp_path, migrated_db):
    write_receipt(tmp_path, RECEIPT)
    (tmp_path / LEDGER).unlink()
    write_receipt(tmp_path, RECEIPT, migrated_db)
    write_receipt(tmp_path, RECEIPT, migrated_db)
    assert len(ledger_lines(tmp_path)) == 1
    assert migrated_db.execute("SELECT count(*) FROM gpu_run").fetchone() == (1,)


def test_a_different_receipt_after_a_transient_failure_is_still_refused(tmp_path, migrated_db):
    _locked_retry(tmp_path, migrated_db)
    path = tmp_path / "gputrain/runs/picker-1/1/receipt.json"
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        write_receipt(tmp_path, replace(RECEIPT, outcome="done"), migrated_db)
    assert path.read_bytes() == before and len(ledger_lines(tmp_path)) == 1
    assert migrated_db.execute("SELECT count(*) FROM gpu_run WHERE run='picker-1'").fetchone() == (0,)


def test_a_read_snapshot_left_open_on_the_shared_connection_does_not_fail_the_write(tmp_path, migrated_db):
    """The mind's connection (open_db: WAL, autocommit=False) keeps the snapshot of a read made outside a write
    unit; once another connection commits, an INSERT in that snapshot fails at once with "database is locked".
    write_receipt starts its write as Store.transaction does, by ending that snapshot first."""
    import sqlite3
    assert migrated_db.autocommit is False
    migrated_db.execute("SELECT count(*) FROM gpu_run").fetchone()
    other = sqlite3.connect(tmp_path / "mind.db", autocommit=True)
    try:
        other.execute(
            "INSERT INTO gpu_run(run,attempt,track,digest,outcome,code,started,ended,quiet_s,vram_peak_mb,"
            "receipt) VALUES('photo-pilot',1,'photo',?,'done','',1.0,2.0,1.0,NULL,'x')", ("ef" * 32,))
    finally:
        other.close()
    write_receipt(tmp_path, RECEIPT, migrated_db)
    assert migrated_db.execute(
        "SELECT run, attempt FROM gpu_run ORDER BY run").fetchall() == [("photo-pilot", 1), ("picker-1", 1)]
    assert len(ledger_lines(tmp_path)) == 1


def test_a_receipt_file_from_before_a_defaulted_field_counts_as_the_same_receipt(tmp_path, migrated_db):
    import json
    from dataclasses import asdict
    path = tmp_path / "gputrain/runs/picker-1/1/receipt.json"
    path.parent.mkdir(parents=True)
    old = asdict(RECEIPT)
    del old["kill_failed"]                                  # the format before that field existed
    path.write_text(json.dumps(old, sort_keys=True, indent=2), encoding="utf-8")
    before = path.read_bytes()
    assert write_receipt(tmp_path, RECEIPT, migrated_db) == path
    assert path.read_bytes() == before and len(ledger_lines(tmp_path)) == 1          # left as it is, completed
    assert migrated_db.execute("SELECT count(*) FROM gpu_run WHERE run='picker-1'").fetchone() == (1,)
    with pytest.raises(FileExistsError):                    # a different receipt is still refused
        write_receipt(tmp_path, replace(RECEIPT, outcome="done"), migrated_db)


# -- claiming active.json (Codex round 2b on #562) ------------------------------------------------------------

STATE = {"id": "picker-1", "attempt": 1, "state": "PLANNED", "mode": "cli", "owner_pid": 4321}


class Crash(BaseException):
    """The process dies here: nothing after it in claim_active runs (not even its cleanup's OSError guard)."""


def test_a_claim_is_exclusive_and_lands_whole(tmp_path):
    from leeroy_mind.gputrain.ledger import ACTIVE, CLAIM_SUFFIX, claim_active
    assert claim_active(tmp_path, STATE) is True and read_active(tmp_path) == STATE
    assert claim_active(tmp_path, dict(STATE, id="photo-pilot")) is False and read_active(tmp_path) == STATE
    assert not list((tmp_path / ACTIVE).parent.glob(f"*{CLAIM_SUFFIX}"))        # its temporary is gone


def test_a_crash_before_the_link_leaves_no_active_json(tmp_path, monkeypatch):
    from leeroy_mind.gputrain import ledger

    def crash(*args, **kwargs):
        raise Crash()
    monkeypatch.setattr(ledger.os, "link", crash)
    with pytest.raises(Crash):
        ledger.claim_active(tmp_path, STATE)
    assert not (tmp_path / ledger.ACTIVE).exists()                         # never an empty one
    monkeypatch.undo()
    assert ledger.claim_active(tmp_path, STATE) is True                    # the next claim goes through


def test_a_crash_after_the_link_leaves_a_whole_active_json(tmp_path, monkeypatch):
    from pathlib import Path

    from leeroy_mind.gputrain import ledger
    real = Path.unlink

    def crash(self, *args, **kwargs):
        if self.name.endswith(ledger.CLAIM_SUFFIX):
            raise Crash()
        return real(self, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", crash)
    with pytest.raises(Crash):
        ledger.claim_active(tmp_path, STATE)
    monkeypatch.undo()
    assert read_active(tmp_path) == STATE                                  # whole, not empty
    left = list((tmp_path / ledger.ACTIVE).parent.glob(f"*{ledger.CLAIM_SUFFIX}"))
    assert len(left) == 1
    clear_active(tmp_path)
    assert ledger.set_aside_active(tmp_path, 1.0) is None and not left[0].exists()   # the temporary is swept


@pytest.mark.parametrize("body", [b"", b'{"id": "picker-1", "atte', b"[1, 2]"], ids=["empty", "torn", "not_object"])
def test_an_active_json_that_cannot_be_read_is_set_aside_and_marked(tmp_path, body):
    import json

    from leeroy_mind.gputrain.ledger import ACTIVE, ACTIVE_UNREADABLE, claim_active, read_marker, set_aside_active
    (tmp_path / ACTIVE).parent.mkdir(parents=True)
    (tmp_path / ACTIVE).write_bytes(body)
    assert claim_active(tmp_path, STATE) is False                          # it blocks every claim
    moved = set_aside_active(tmp_path, 1_800_000_000.5)
    assert moved == "active.json.unreadable-1800000000500" and not (tmp_path / ACTIVE).exists()
    assert (tmp_path / ACTIVE).with_name(moved).read_bytes() == body       # kept as it was, for him
    assert read_marker(tmp_path, ACTIVE_UNREADABLE)["code"] == "active_unreadable"
    assert json.loads((tmp_path / ACTIVE_UNREADABLE).read_text(encoding="utf-8"))["moved"] == moved
    assert claim_active(tmp_path, STATE) is True                           # claims go through again


def test_a_readable_active_json_is_never_set_aside(tmp_path):
    from leeroy_mind.gputrain.ledger import ACTIVE_UNREADABLE, claim_active, set_aside_active
    claim_active(tmp_path, STATE)
    assert set_aside_active(tmp_path, 1.0) is None and read_active(tmp_path) == STATE
    assert not (tmp_path / ACTIVE_UNREADABLE).exists()
