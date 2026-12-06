"""The night stage `turing` on the nightly harness: the stylometric unit, the switch and where the
stage sits. The forced-choice judge's units are tested in tests/turing/test_night_pairs.py.
Invented lines only; "Quillon" is the fixture's real name, never the owner's."""
import asyncio
import json
from dataclasses import replace

import pytest

from leeroy_mind.nightly.pipeline import STAGES
from leeroy_mind.nightly.runner import NightRunner
from leeroy_mind.turing import night, store as tstore
from leeroy_mind.turing.config import OFF, TuringCfg, load

CFG = TuringCfg(enabled=True, days=3, pairs=0)
SWITCH = b"[turing]\nenabled = true\npairs = 0\ndays = 3\n"
MEMBERS = (101, 102, 103)


def conversations(h, *, his_style="ok sounds good", member_style="Sure, that's lovely."):
    """A night of whispers (his lines and the members') and guild talk, some with him."""
    t = h.T + 3600
    for m in MEMBERS:  # a whisper conversation with each: twelve exchanges, either may open
        t += 3600
        for i in range(12):
            first, second = ((1, m), (m, 1)) if i % 2 else ((m, 1), (1, m))
            for k, (sender, to) in enumerate((first, second)):
                text = his_style if sender == 1 else member_style
                h.say(t + 60 * i + 20 * k, sender, text, channel="whisper", to=to)
    t += 3600
    for i in range(60):  # guild: he speaks every fourth line in the first half
        speaker = 1 if i < 30 and i % 4 == 0 else MEMBERS[i % 3]
        text = ("anyone up for voa" if speaker == 1
                else f"Arkon, Quillon, Testy, jo and Sams said {i}.")  # Jo, Sam: persona names
        h.say(t + 12 * i, speaker, text)
    return t + 800


def ctx_for(h, *, switch=True, **kw):
    if switch:
        (h.settings.data_dir / "mind.toml").write_bytes(SWITCH)
    ctx = h.ctx({}, **kw)
    ctx.settings = replace(ctx.settings, turing_pairs=CFG.pairs)
    return ctx


def run(coro):
    return asyncio.run(coro)


def test_the_stage_scores_style_per_family(h):
    end = conversations(h)
    h.clock.set(end + 7200)
    ctx = ctx_for(h)
    run(night.make_stage(CFG)(ctx))
    fams = {r["family"]: r for r in h.store.conn.execute("SELECT * FROM turing_night")}
    assert set(fams) == {"game", "private", "discord"}
    assert fams["private"]["status"] == "ok" and fams["private"]["auc"] > 0.9
    assert fams["discord"]["status"] == "too_few"
    feats = json.loads(fams["private"]["features"])
    assert {"key", "human", "member", "separation", "higher"} <= set(feats[0])
    # the retired window judge plans and writes nothing
    assert h.store.conn.execute("SELECT count(*) FROM turing_judgement").fetchone()[0] == 0
    assert h.store.get_meta(tstore.PLAN_KEY + h.night) is None
    assert ctx.reasoner.llm.calls == []
    assert all(h.store.conn.execute("SELECT count(*) FROM night_step WHERE night=? AND stage='turing' "
                                    "AND unit=?", (h.night, u)).fetchone()[0] == 1
               for u in ("stylo", "plan"))


def test_no_lines_writes_style_only(h):
    h.clock.set(h.T + 7200)
    ctx = ctx_for(h)
    run(night.make_stage(CFG)(ctx))
    assert ctx.reasoner.llm.calls == []
    assert {r["status"] for r in h.store.conn.execute("SELECT status FROM turing_night")} == {"too_few"}


def test_attached_only_when_switched_on_after_the_last_reflection_stage(tmp_path):
    runner = NightRunner(STAGES, lambda n, w: None)
    (tmp_path / "mind.toml").write_bytes(b"[turing]\nenabled = false\n")
    assert night.attach(runner, tmp_path) is False
    assert "turing" not in [s.name for s in runner.stages]
    (tmp_path / "mind.toml").write_bytes(b"[turing]\nenabled = true\nwindows = 6\n")
    assert night.attach(runner, tmp_path) is True
    names = [s.name for s in runner.stages]
    assert names[names.index("forget") + 1] == "turing"
    assert next(s for s in runner.stages if s.name == "turing").model == "reflection"


@pytest.mark.parametrize("text,expected", [
    (b"", TuringCfg(True, 14, 40)),  # on by default (2026-11-25), 40 pairs (2026-12-06)
    (b"[turing]\nenabled = false\n", TuringCfg(False, 14, 40)),
    (b"[turing]\nenabled = true\n", TuringCfg(True, 14, 40)),
    (b"[turing]\nenabled = true\nwindows = 0\ndays = 90\n", TuringCfg(True, 90, 40)),
    (b"[turing]\nenabled = 1\n", OFF),
    (b"[turing]\nenabled = true\nwindows = 61\n", TuringCfg(True, 14, 40)),  # retired: any value ignored
    (b"[turing]\nenabled = true\nshout = true\n", OFF),
    (b"[turing\n", OFF),
])
def test_config_fails_off(tmp_path, text, expected):
    (tmp_path / "mind.toml").write_bytes(text)
    assert load(tmp_path / "mind.toml") == expected
