"""The forced-choice judge in the night stage `turing`, on the nightly harness with a scripted
FakeLLM judge. Invented lines only; "Quillon" is the fixture's real name, never the owner's."""
import asyncio
import json
import logging
import re
from dataclasses import replace

import pytest

from leeroy_mind.llm.client import GpuPaused
from leeroy_mind.nightly import budget
from leeroy_mind.nightly.llm import ReflectionError
from leeroy_mind.turing import night, pairs, store as tstore
from leeroy_mind.turing.config import PAIRS_MAX, TuringCfg, load
from nightly.conftest import h  # noqa: F401

PAIRS = 6
CFG = TuringCfg(enabled=True, days=3, pairs=PAIRS)
SWITCH = b"[turing]\nenabled = true\npairs = 6\ndays = 3\n"
MEMBERS = (101, 102, 103)
NAMES = ("Arkon", "Belra", "Coros", "Dunna", "Testy", "Testmage", "Quillon")
DRAFT = "As your devoted companion I would simply adore that"


def draft(h, ref, guid, ts, channel, *, reply=DRAFT, first=None):
    """A captured turn (bakeoff_turn) whose first line is `ref`; `first` makes it a retried one."""
    retried = first is not None
    with h.store.transaction():
        return h.store.conn.execute(
            "INSERT INTO bakeoff_turn(ts, line_id, refs, guid, channel, kind, calls, attempt, model, "
            "options, messages, reply, first_model, first_options, first_messages, first_reply, "
            "shape) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ts, int(ref[2:]), json.dumps([ref]), guid, channel, "reply_human", 2 if retried else 1,
             1 if retried else 0, "m", "{}", "[]", reply, "m" if retried else None,
             "{}" if retried else None, "[]" if retried else None, first, "{}")).lastrowid


def chats(h, t0: float, *, drafts: bool = True) -> float:
    """Whispers with each member and a Discord DM with 104: sixteen lines each, she opens and
    they take turns; each of her lines that answers his has a captured draft. Returns the end."""
    t = t0
    for m in MEMBERS:
        t += 3600
        for i in range(16):
            ts = t + 40 * i
            if i % 2:
                h.say(ts, 1, f"ok sure Belra {i}", channel="whisper", to=m)
            else:
                line = h.say(ts, m, f"Arkon here, Testy that sounds lovely {i}.", channel="whisper",
                             to=1)
                if drafts and i:
                    draft(h, f"c:{line}", m, ts, "whisper")
    t += 3600
    with h.store.transaction():
        for i in range(16):
            author = 1 if i % 2 else 104
            text = f"ok sure Coros {i}" if author == 1 else f"Dunna here, Quillon how lovely {i}."
            mid = h.store.conn.execute(
                "INSERT INTO discord_message(channel, author, origin, text, ts) VALUES (?,?,?,?,?)",
                ("dm:104", author, "human" if author == 1 else "mind", text, t + 40 * i)).lastrowid
            if drafts and author == 104 and i:
                h.store.conn.execute(
                    "INSERT INTO bakeoff_turn(ts, line_id, refs, guid, channel, kind, calls, attempt, "
                    "model, options, messages, reply, shape) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (t + 40 * i, mid, json.dumps([f"d:{mid}"]), 104, "dm:104", "reply_human", 1, 0,
                     "m", "{}", "[]", DRAFT, "{}"))
    for i in range(3):  # his whispers to 105, answered once and never again: in no pair, so
        h.say(t + 700 + 20 * i, 1, f"ok sure anyone up {i}", channel="whisper", to=105)  # examples
    line = h.say(t + 780, 105, "Ebbo here, sounds lovely", channel="whisper", to=1)
    if drafts:
        draft(h, f"c:{line}", 105, t + 780, "whisper")
    return t + 800


def marked(prompt):
    return re.findall(r"^>> \[[^\]]+\] X: (.*)$", prompt, re.MULTILINE)


def judge_reply(prompt):
    """Picks the marked line that reads like him; a coin toss on position when both or neither do."""
    first, second = marked(prompt.split("matching this schema:")[0])[:2]
    his = [x.startswith("ok sure") for x in (first, second)]
    choice = "2" if his == [False, True] else "1"
    return {"why": "terse", "human": choice}


def ctx_for(h, *, switch=SWITCH, pairs_=PAIRS, default=judge_reply, **kw):
    if switch is not None:
        (h.settings.data_dir / "mind.toml").write_bytes(switch)
    ctx = h.ctx({}, default=default, **kw)
    ctx.settings = replace(ctx.settings, turing_pairs=pairs_)
    return ctx


def run(coro):
    return asyncio.run(coro)


def rows(h, where="1"):
    return h.store.conn.execute(f"SELECT * FROM turing_pair WHERE {where} ORDER BY night, unit").fetchall()


def planned_units(h, night_="2026-10-29"):
    saved = json.loads(h.store.get_meta(tstore.PAIRS_KEY + night_))
    return sorted(p["unit"] for p in saved["pairs"])


def judged_units(h, night_="2026-10-29"):
    return sorted(r["unit"] for r in rows(h, f"night='{night_}' AND unit LIKE 'p%'"))


def test_the_stage_judges_each_pair_in_both_orders(h, caplog):
    end = chats(h, h.T)
    h.clock.set(end + 7200)
    ctx = ctx_for(h)
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(night.make_stage(CFG)(ctx))
    # this judge answers "1" on every pair of his own lines: 24 of 36 answers, so the night
    # does not count, and says why in numbers only
    night_line = [r.getMessage() for r in caplog.records
                  if r.getMessage().startswith("turing_pairs_night")]
    assert len(night_line) == 1 and "status=invalid_controls reason=position_bias" in night_line[0]
    assert "answers=36" in night_line[0] and "drafts=6" in night_line[0]
    got = rows(h, "unit LIKE 'p%'")
    kinds = [r["kind"] for r in got]
    assert kinds.count("test") == PAIRS
    assert kinds.count("negative") == pairs.CONTROL_PAIRS // 2
    assert kinds.count("positive") == pairs.CONTROL_PAIRS - pairs.CONTROL_PAIRS // 2
    assert len(ctx.reasoner.llm.calls) == 2 * len(got) and not ctx.failures
    assert all(r["first"] in ("his", "other") and r["second"] in ("his", "other") for r in got)
    # he reads human to this judge: members and drafts lose both orders, his own pairs tie
    assert {r["score"] for r in got if r["kind"] in ("test", "negative")} == {0.0}
    assert {r["score"] for r in got if r["kind"] == "positive"} == {0.5}
    assert all(r["other_ref"].startswith("b:") for r in got if r["kind"] == "negative")
    for call in ctx.reasoner.llm.calls:
        body = call["messages"][-1]["content"].split("matching this schema:")[0]
        assert call["messages"][0]["content"] == pairs.SYSTEM_PAIRS
        for name in NAMES:
            assert name not in body
        assert len(marked(body)) == 2 and "Excerpt 1" in body and "Excerpt 2" in body
    # the examples: two of his lines and two raw drafts, never from tonight's pairs
    saved = json.loads(h.store.get_meta(tstore.PAIRS_KEY + h.night))
    shown = {r for p in saved["pairs"] for r in p["his"] + p["other"]}
    assert len(saved["examples"]) == pairs.EXAMPLES
    assert not shown & {ref for ref, _ in saved["examples"]}
    body = ctx.reasoner.llm.calls[0]["messages"][-1]["content"]
    assert body.count("- a person: ") == 2 and body.count("- an AI: ") == 2


def test_a_retried_turn_shows_its_first_draft_and_silence_is_never_a_draft(h):
    t = h.T + 3600
    for i in range(16):
        ts = t + 40 * i
        if i % 2:
            h.say(ts, 1, f"ok sure {i}", channel="whisper", to=101)
        else:
            line = h.say(ts, 101, f"sounds lovely {i}", channel="whisper", to=1)
            if i:
                first = "(nothing)" if i == 2 else f"FIRSTDRAFT words {i}"
                draft(h, f"c:{line}", 101, ts, "whisper", reply=f"SENTDRAFT {i}", first=first)
    with h.store.transaction():
        found = pairs.read_drafts(h.store.conn, human=1, start=0, end=t + 9999)
        texts = pairs.read_shown(h.store.conn, [f"b:{i}" for i in found.values()], human=1)
    assert len(found) == 6  # seven of her answers, one whose first draft was silence
    assert all(v[0].startswith("FIRSTDRAFT") and v[2] == 101 for v in texts.values())


def test_resumed_night_judges_the_same_pairs(h):
    end = chats(h, h.T)
    h.clock.set(end + 7200)
    calls = []

    def stop_after_three_units(prompt):
        calls.append(1)
        if len(calls) > 6:
            raise GpuPaused("paused")
        return judge_reply(prompt)
    with pytest.raises(GpuPaused):
        run(night.make_stage(CFG)(ctx_for(h, default=stop_after_three_units)))
    plan = h.store.get_meta(tstore.PAIRS_KEY + h.night)
    assert 0 < len(judged_units(h)) < len(planned_units(h))
    again = ctx_for(h)
    left = len(planned_units(h)) - len(judged_units(h))
    assert night.count(again) == left + len(json.loads(
        h.store.get_meta(tstore.BASELINE_KEY + h.night) or '{"pairs": []}')["pairs"])
    run(night.make_stage(CFG)(again))
    assert len(again.reasoner.llm.calls) == 2 * left and not again.failures
    assert h.store.get_meta(tstore.PAIRS_KEY + h.night) == plan
    assert judged_units(h) == planned_units(h)
    third = ctx_for(h)
    run(night.make_stage(CFG)(third))
    assert third.reasoner.llm.calls == [] and night.count(third) == 0


def test_a_failed_call_fails_its_unit_only(h):
    end = chats(h, h.T)
    h.clock.set(end + 7200)
    ctx = ctx_for(h)
    ctx.reasoner.llm.fail_next(1)
    run(night.make_stage(CFG)(ctx))
    assert ctx.failures["turing"] == 1
    assert len(judged_units(h)) == len(planned_units(h)) - 1


def test_an_answer_off_the_schema_fails_its_unit_with_a_code_and_the_night_goes_on(h, caplog):
    end = chats(h, h.T)
    h.clock.set(end + 7200)

    def off_schema_for_the_dm(prompt):
        # every pair from the Discord DM gets an answer the schema refuses, retry included
        if "how lovely" in prompt.split("matching this schema:")[0]:
            return {"why": "no idea", "human": "3"}
        return judge_reply(prompt)
    ctx = ctx_for(h, default=off_schema_for_the_dm)
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(night.make_stage(CFG)(ctx))  # nothing raised: the night goes on
    saved = json.loads(h.store.get_meta(tstore.PAIRS_KEY + h.night))["pairs"]
    failed = {p["unit"] for p in saved} - set(judged_units(h))
    assert failed and failed == {p["unit"] for p in saved if p["conv"] == "dm:104"}
    assert ctx.failures["turing"] == len(failed)  # each one a counted unit failure
    logged = [r.getMessage() for r in caplog.records
              if r.getMessage().startswith("nightly_unit_failed")]
    assert len(logged) == len(failed)
    assert all("stage=turing" in m and "error=ReflectionError" in m
               and "message=turing_pair_failed" in m for m in logged)
    assert all(r["score"] is not None for r in rows(h))  # the other units were judged
    again = ctx_for(h)  # a resumed night asks them again
    assert night.count(again) == len(failed)


def test_gpu_pause_passes_through_untouched(h):
    end = chats(h, h.T)
    h.clock.set(end + 7200)
    ctx = ctx_for(h)

    async def paused(*a, **kw):
        raise ReflectionError("gpu_paused", fatal=True)
    ctx.reasoner.json = paused
    with pytest.raises(ReflectionError) as e:
        run(night.make_stage(CFG)(ctx))
    assert e.value.fatal and not ctx.failures
    assert rows(h) == []


def test_the_owners_gpu_pause_stops_the_night_without_a_unit_failure(h):
    end = chats(h, h.T)
    h.clock.set(end + 7200)
    ctx = ctx_for(h)

    async def paused(*a, **kw):
        raise GpuPaused("paused")
    ctx.reasoner.json = paused
    with pytest.raises(GpuPaused):
        run(night.make_stage(CFG)(ctx))
    assert not ctx.failures and rows(h) == []


def baseline_chats(h):
    """Whispers with 101 and 102 on 2026-11-02 (inside the baseline's fortnight)."""
    t0 = h.T + 4 * 86400
    for k, m in enumerate((101, 102)):
        for i in range(12):
            ts = t0 + 3600 * k + 40 * i
            if i % 2:
                h.say(ts, 1, f"ok sure {i}", channel="whisper", to=m)
            else:
                h.say(ts, m, f"oh lovely {i}", channel="whisper", to=1)


def test_baseline_is_scored_once(h):
    baseline_chats(h)
    end = chats(h, h.T)
    h.clock.set(end + 7200)
    run(night.make_stage(CFG)(ctx_for(h)))
    saved = json.loads(h.store.get_meta(tstore.BASELINE_KEY + h.night))["pairs"]
    baseline_pairs = len(saved)
    assert 0 < baseline_pairs <= pairs.TEST_PAIRS
    assert sorted(p["unit"] for p in saved) == sorted(f"b{i}" for i in range(1, baseline_pairs + 1))
    base = rows(h, "kind='baseline'")
    assert len(base) == baseline_pairs and {r["unit"][0] for r in base} == {"b"}
    assert all(r["score"] == 0.0 for r in base)
    h.clock.set(end + 9000)
    later = ctx_for(h, night="2026-10-30")
    assert night.count(later) == PAIRS + pairs.CONTROL_PAIRS  # no baseline left to score
    run(night.make_stage(CFG)(later))
    assert h.count("turing_pair WHERE kind='baseline'") == baseline_pairs
    assert json.loads(h.store.get_meta(tstore.BASELINE_KEY + "2026-10-30"))["pairs"] == []
    # a member line judged once is never judged again
    first = {r["other_ref"] for r in rows(h, "night='2026-10-29' AND kind IN ('test','negative')")}
    second = {r["other_ref"] for r in rows(h, "night='2026-10-30' AND kind IN ('test','negative')")}
    assert not first & second


def test_pairs_zero_judges_nothing(h):
    end = chats(h, h.T)
    h.clock.set(end + 7200)
    ctx = ctx_for(h, switch=b"[turing]\nenabled = true\npairs = 0\ndays = 3\n", pairs_=0)
    assert night.count(ctx) == 0
    run(night.make_stage(TuringCfg(enabled=True, days=3, pairs=0))(ctx))
    assert ctx.reasoner.llm.calls == [] and rows(h) == []
    assert h.count("turing_night") == 3  # the stylometry still runs
    assert json.loads(h.store.get_meta(tstore.PAIRS_KEY + h.night))["pairs"] == []


def test_the_budget_counts_two_calls_a_pair_and_cuts_to_twenty(h):
    assert budget.unit_calls("turing") == 2 and "turing" in budget.EXTENSION_STAGES
    step = next(s for s in budget.DEGRADE if s.name == "turing")
    assert step.cuts == (budget.Cut("turing_pairs", "fit", 20),
                         budget.Cut("turing_baseline_pairs", "fit", 20))
    assert h.settings.turing_pairs == pairs.TEST_PAIRS == 40 == h.settings.turing_baseline_pairs
    assert night.count(ctx_for(h, switch=None)) == 0  # [turing] is off in this data dir
    ctx = ctx_for(h)
    # before the plan: the test pairs, the controls and, while none is complete, the baseline
    assert night.count(ctx) == PAIRS + pairs.CONTROL_PAIRS + pairs.TEST_PAIRS
    ctx.settings = replace(ctx.settings, turing_baseline_pairs=20)  # the budget's cut
    assert night.count(ctx) == PAIRS + pairs.CONTROL_PAIRS + 20

    def stored(night_, planned, written):
        h.store.set_meta(tstore.BASELINE_KEY + night_,
                         json.dumps({"pairs": [{"unit": f"b{i}"} for i in range(planned)]}))
        with h.store.transaction():
            for i in range(written):
                h.store.conn.execute(
                    "INSERT INTO turing_pair(night, unit, kind, conv, his_ref, other_ref, ts) "
                    "VALUES (?,?,'baseline','w:101','c:1','c:2',0)", (night_, f"b{i}"))
    stored("2026-10-01", 2, 1)  # a baseline partly scored and never resumed blocks nothing
    assert night.count(ctx) == PAIRS + pairs.CONTROL_PAIRS + 20
    stored("2026-10-02", 2, 2)
    assert night.count(ctx) == PAIRS + pairs.CONTROL_PAIRS
    assert budget._counts(ctx, set(), frozenset({"turing"}))["turing"] == night.count(ctx)


@pytest.mark.parametrize("text,expected", [
    (b"", TuringCfg(True, 14, 40)),  # on by default, 40 pairs
    (b"[turing]\nenabled = true\nwindows = 3\n", TuringCfg(True, 14, 40)),  # accepted and ignored
    (b"[turing]\nwindows = \"eight\"\n", TuringCfg(True, 14, 40)),  # any value, ignored
    (b"[turing]\npairs = 120\n", TuringCfg(True, 14, PAIRS_MAX)),
    (b"[turing]\npairs = 0\n", TuringCfg(True, 14, 0)),
    (b"[turing]\npairs = 121\n", TuringCfg(True, 14, 0)),  # invalid: the judge is off
    (b"[turing]\npairs = true\n", TuringCfg(True, 14, 0)),
    (b"[turing]\npairs = \"40\"\n", TuringCfg(True, 14, 0)),
])
def test_pairs_config(tmp_path, text, expected):
    (tmp_path / "mind.toml").write_bytes(text)
    assert load(tmp_path / "mind.toml") == expected
    assert TuringCfg().pairs == pairs.TEST_PAIRS


def test_an_invalid_pairs_value_is_logged_once(tmp_path, caplog):
    (tmp_path / "mind.toml").write_bytes(b"[turing]\npairs = -1\n")
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        for _ in range(3):
            assert load(tmp_path / "mind.toml").pairs == 0
    hits = [r for r in caplog.records if "turing_config_invalid" in r.getMessage()]
    assert len(hits) == 1 and "key=pairs" in hits[0].getMessage()
