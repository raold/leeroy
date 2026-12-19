import threading

from conftest import run
from realm.test_realm_night import rig, roster  # noqa: F401
from leeroy_mind.realm import night


def test_fresh_facts_are_read_off_loop(rig, monkeypatch):
    rig.facts(1)
    main, seen = threading.get_ident(), []
    original = night._Night._fresh_facts
    def checked(self, need):
        seen.append(threading.get_ident())
        assert self.store.conn is not rig.store.conn
        return original(self, need)
    monkeypatch.setattr(night._Night, '_fresh_facts', checked)
    ctx = rig.ctx()
    run(night.stage_realm(ctx))
    assert seen and main not in seen and not ctx.failures
