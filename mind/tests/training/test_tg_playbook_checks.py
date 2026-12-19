"""[training] playbooks: stored pulls checked without the playbooks are rechecked once with the raid
playbooks' version 2 rows; with the switch off nothing is rechecked. Stored checks versions are
CHECKS_VERSION and PLAYBOOK_CHECKS_VERSION (3 and 4 since untanked seconds are exempt)."""

import asyncio
from dataclasses import replace

from leeroy_mind.training import protocol as p, store
from leeroy_mind.training.checks import CHECKS_VERSION, PLAYBOOK_CHECKS_VERSION, rescore
from leeroy_mind.training.ledger import PullContext
from leeroy_mind.training.service import rescore_stored

from training.test_tg_checks import member, record


class Book:
    def ids(self, name):
        return frozenset((7,)) if name == "Mortal Wound" else frozenset((8,))


def _gluth(fake):
    rec = record(member(debuffs=(p.DebuffTotal(7, 1, 9),)), map_id=533, boss=2)
    rec = replace(rec, header=replace(rec.header, boss_entry=15932))
    store.put_pull(fake.conn, rec, PullContext("offline", 0, None, None, None, "", {}), {1101: "tank"}, received=1)


def test_checks_rescore_moves_to_version_two_only_when_on(fake):
    _gluth(fake)
    assert asyncio.run(rescore(fake, Book())) == 1
    row = store.pull_rows(fake.conn)[0]
    assert row["checks_version"] == CHECKS_VERSION and row["failed_mechanics"] == 0
    assert asyncio.run(rescore(fake, Book())) == 0
    assert asyncio.run(rescore(fake, Book(), playbooks=True)) == 1
    row = store.pull_rows(fake.conn)[0]
    assert row["checks_version"] == PLAYBOOK_CHECKS_VERSION and row["failed_mechanics"] == 1
    assert [tuple(r) for r in fake.conn.execute("SELECT kind,key,count FROM tg_failure WHERE count>0")] == [
        ("debuff", "Mortal Wound", 4)]
    assert asyncio.run(rescore(fake, Book(), playbooks=True)) == 0


def test_rescore_stored_follows_the_config(fake):
    _gluth(fake)
    assert asyncio.run(rescore_stored(fake, Book())) == 1
    assert store.pull_rows(fake.conn)[0]["checks_version"] == CHECKS_VERSION
    fake.cfg = replace(fake.cfg, playbooks=True)
    assert asyncio.run(rescore_stored(fake, Book())) == 1
    assert store.pull_rows(fake.conn)[0]["checks_version"] == PLAYBOOK_CHECKS_VERSION
    assert asyncio.run(rescore_stored(fake, Book())) == 0


def test_pulls_checked_before_untanked_seconds_were_exempt_are_rechecked_once(fake):
    # Live pulls carry checks version 2 (playbooks on, behind scored in every second): the next
    # mind start rechecks each once under the current version and scores it again.
    _gluth(fake)
    fake.cfg = replace(fake.cfg, playbooks=True)
    with fake.conn:
        fake.conn.execute("UPDATE tg_pull SET checks_version=2, score=-8, score_basis='deaths_time'")
    assert asyncio.run(rescore_stored(fake, Book())) == 1
    row = store.pull_rows(fake.conn)[0]
    assert row["checks_version"] == PLAYBOOK_CHECKS_VERSION > 2 and row["score"] is not None
    assert asyncio.run(rescore_stored(fake, Book())) == 0


def _other(fake):
    """A second real connection to the same WAL file, as the signals capture thread has."""
    import sqlite3
    path = fake.conn.execute("PRAGMA database_list").fetchone()[2]
    return sqlite3.connect(path, autocommit=True, timeout=5.0)


def test_a_commit_elsewhere_between_the_recheck_reads_and_writes_cannot_fail_it(fake, monkeypatch):
    # 2026-12-02 realm incident: a unit that reads on an older WAL snapshot and then writes fails at
    # once with "database is locked" when another connection commits in between. The recheck of
    # every stored pull at mind start reads (the pull, its parts) before it writes its checks.
    from leeroy_mind.training import service
    _gluth(fake)
    other = _other(fake)
    real = service.run_checks

    def checks_then_another_commit(*args, **kwargs):
        other.execute("INSERT OR REPLACE INTO meta(key,value) VALUES ('tg:probe', 'x')")
        return real(*args, **kwargs)
    monkeypatch.setattr(service, "run_checks", checks_then_another_commit)
    try:
        assert asyncio.run(rescore_stored(fake, Book())) == 1
    finally:
        other.close()
    assert store.pull_rows(fake.conn)[0]["checks_version"] == CHECKS_VERSION


def test_a_pull_whose_lock_stays_taken_is_deferred_not_fatal(fake, caplog):
    # Another connection holds the write lock past busy_timeout: that pull is left as it was and
    # logged, the pass returns, and the next pass rechecks it.
    _gluth(fake)
    fake.conn.execute("PRAGMA busy_timeout=50")
    other = _other(fake)
    other.execute("BEGIN IMMEDIATE")
    try:
        with caplog.at_level("WARNING", logger="leeroy_mind.training.service"):
            assert asyncio.run(rescore_stored(fake, Book())) == 0
    finally:
        other.rollback()
        other.close()
    [line] = [r.getMessage() for r in caplog.records if "training_rescore_deferred" in r.getMessage()]
    assert line == "training_rescore_deferred pull=1000-77-2 error=OperationalError"
    assert store.pull_rows(fake.conn)[0]["checks_version"] == 0
    assert asyncio.run(rescore_stored(fake, Book())) == 1
    assert store.pull_rows(fake.conn)[0]["checks_version"] == CHECKS_VERSION
