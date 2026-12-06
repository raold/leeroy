"""The forced-choice judge's pairs, rendering, schema, scores and controls, on invented lines only.
"Quillon" is the fixture's real name, never the owner's."""
import json
import re

import pytest

from leeroy_mind.nightly.llm import check_schema
from leeroy_mind.turing import judge, pairs
from leeroy_mind.turing.corpus import Line
from leeroy_mind.turing.pairs import (CONTROL_PAIRS, CONTEXT_LINES, MIN_DRAFTS, NEG_FLOOR, POS_BAND,
                                      Excerpt, Pair, night_status, pair_rate, plan_pairs,
                                      render_pair, score)

HUMAN = 1
NAMES = {1: "Testmage", 101: "Arkon", 102: "Belra", 103: "Coros", 104: "Dunna"}
HIS = ("Testy", "Testmage", "Quillon")


def private(start: int, conv: str, member: int, t0: float, n: int = 12, *, gap: float = 40.0):
    """A private chat of n lines, him and one member taking turns (she opens), each line
    answering the one before."""
    channel = "whisper" if conv.startswith("w:") else conv
    out = []
    for i in range(n):
        speaker = member if i % 2 == 0 else HUMAN
        token = f"zq{start + i}"  # each line's own word, to find it again
        text = (f"ok sure {token}" if speaker == HUMAN
                else f"{NAMES[member]} says hi Testy, that sounds lovely {token}.")
        out.append(Line(f"c:{start + i}", t0 + gap * i, "private", conv, channel, speaker,
                        speaker == HUMAN, text))
    return out


@pytest.fixture
def lines():
    return (private(100, "w:101", 101, 0.0) + private(200, "w:102", 102, 2_000.0)
            + private(300, "dm:103", 103, 4_000.0) + private(400, "dm:104", 104, 6_000.0)
            + private(500, "w:103", 103, 8_000.0))


@pytest.fixture
def by_ref(lines):
    return {line.ref: line for line in lines}


def her_slots(lines):
    """Her lines that answer his line just before them, in one conversation."""
    out = []
    for prev, line in zip(lines, lines[1:]):
        if prev.conv == line.conv and prev.human and not line.human:
            out.append(line.ref)
    return out


@pytest.fixture
def drafts(lines):
    return {ref: 900 + i for i, ref in enumerate(her_slots(lines))}


def conv_of(ref, by_ref):
    return by_ref[ref].conv


def test_test_pair_matches_his_reply_with_her_reply_in_one_conversation(lines, by_ref):
    p = plan_pairs(lines, {}, seed="s", tests=1, controls=0)[0]
    assert p.kind == "test" and p.unit == "p1" and p.draft is None
    assert conv_of(p.his.marked, by_ref) == conv_of(p.other.marked, by_ref) == p.conv
    assert len(p.his.refs) <= CONTEXT_LINES + 1 and p.his.refs[-1] == p.his.marked
    assert len(p.other.refs) <= CONTEXT_LINES + 1 and p.other.refs[-1] == p.other.marked
    his, hers = by_ref[p.his.marked], by_ref[p.other.marked]
    assert his.human and not hers.human
    # each marked line answers the other speaker's line just before it
    assert not by_ref[p.his.refs[-2]].human and by_ref[p.other.refs[-2]].human
    for ex in (p.his, p.other):
        ts = [by_ref[r].ts for r in ex.refs]
        assert ts == sorted(ts) and {by_ref[r].conv for r in ex.refs} == {p.conv}


def test_negative_control_uses_the_raw_first_draft(lines, by_ref, drafts):
    planned = plan_pairs(lines, drafts, seed="s", tests=4, controls=CONTROL_PAIRS)
    negs = [p for p in planned if p.kind == "negative"]
    assert len(negs) == CONTROL_PAIRS // 2
    real = {f"b:{i}": ref for ref, i in drafts.items()}
    for neg in negs:
        assert neg.other.marked.startswith("b:") and neg.other.marked == f"b:{neg.draft}"
        slot = real[neg.other.marked]
        # the same slot: the context before her real line, her draft in its place
        assert neg.other.refs[:-1] == tuple(r.ref for r in lines
                                             if r.conv == by_ref[slot].conv
                                             and r.ts < by_ref[slot].ts)[-CONTEXT_LINES:]
        assert by_ref[neg.his.marked].human and conv_of(neg.his.marked, by_ref) == neg.conv


def test_positive_control_is_his_line_against_his_line(lines, by_ref, drafts):
    planned = plan_pairs(lines, drafts, seed="s", tests=4, controls=CONTROL_PAIRS)
    poss = [p for p in planned if p.kind == "positive"]
    assert len(poss) == CONTROL_PAIRS - CONTROL_PAIRS // 2
    for pos in poss:
        assert by_ref[pos.his.marked].human and by_ref[pos.other.marked].human
        assert conv_of(pos.his.marked, by_ref) != conv_of(pos.other.marked, by_ref)
        assert pos.conv == conv_of(pos.other.marked, by_ref)
        # the same medium on both sides: whispers with whispers, DMs with DMs
        assert pos.his.marked != pos.other.marked
        assert (conv_of(pos.his.marked, by_ref)[:2] == "w:") == (pos.conv[:2] == "w:")


def test_a_night_never_marks_a_line_twice_and_numbers_its_units(lines, drafts):
    planned = plan_pairs(lines, drafts, seed="s", tests=8, controls=CONTROL_PAIRS)
    marked = [m for p in planned for m in (p.his.marked, p.other.marked)]
    assert len(marked) == len(set(marked))
    assert sorted(p.unit for p in planned) == sorted(f"p{i}" for i in range(1, len(planned) + 1))
    kinds = [p.kind for p in planned]
    assert kinds.count("test") == 8 and set(kinds) == {"test", "negative", "positive"}
    assert planned == plan_pairs(lines, drafts, seed="s", tests=8, controls=CONTROL_PAIRS)


def test_used_lines_and_the_window_limit_what_is_marked(lines, by_ref):
    every = plan_pairs(lines, {}, seed="s", tests=100, controls=0)
    hers = {p.other.marked for p in every}
    used = set(list(sorted(hers))[:3])
    again = plan_pairs(lines, {}, seed="s", tests=100, controls=0, used=used)
    assert not used & {p.other.marked for p in again}
    windowed = plan_pairs(lines, {}, seed="s", tests=100, controls=0, start=2_000.0, end=6_000.0)
    assert windowed and all(2_000.0 <= by_ref[m].ts < 6_000.0
                            for p in windowed for m in (p.his.marked, p.other.marked))


def test_a_long_silence_cuts_the_conversation():
    far = private(100, "w:101", 101, 0.0, n=2) + private(102, "w:101", 101, 5_000.0, n=2)
    # she opens each stretch and he answers: no line of hers answers his inside one stretch
    assert plan_pairs(far, {}, seed="s", tests=4, controls=0) == []


def test_score_over_both_orders():
    assert (score("other", "other"), score("his", "his"), score("other", "his"),
            score("his", None)) == (1.0, 0.0, 0.5, None)
    assert score(None, None) is None and score("his", "other") == 0.5


def marked_label(text: str, *, his: bool, pair: Pair, texts: dict) -> str:
    """Which excerpt, 1 or 2, ends with his marked line (his=True) or the other one."""
    wanted = texts[(pair.his if his else pair.other).marked]
    for label, body in re.findall(r"Excerpt (\d), .*?\n(.*?)(?:\n\n|\Z)", text, re.DOTALL):
        last = [row for row in body.splitlines() if row.startswith(">>")]
        if last and wanted.split()[-1].strip(".") in last[0]:
            return label
    raise AssertionError("marked line not found")


def shown(lines):
    by_ref = {line.ref: line for line in lines}
    texts = {r: " ".join(line.text.split()) for r, line in by_ref.items()}
    return by_ref, texts


def render(p, lines, *, his_first, examples=()):
    by_ref, _ = shown(lines)
    owners = judge.name_owners(NAMES, human=HUMAN, his_names=HIS)
    return render_pair(p, text_of=lambda r: by_ref[r].text, times_of=lambda r: by_ref[r].ts,
                       speaker_of=lambda r: by_ref[r].speaker, owners=owners,
                       pattern=judge.masking(owners), his_first=his_first, examples=examples)


def test_render_masks_names_and_swaps_labels_with_the_order(lines):
    p = plan_pairs(lines, {}, seed="s", tests=1, controls=0)[0]
    _, texts = shown(lines)
    a, b = render(p, lines, his_first=True), render(p, lines, his_first=False)
    assert "Belra" not in a and "Testy" not in a and a != b
    assert marked_label(a, his=True, pair=p, texts=texts) == "1"
    assert marked_label(b, his=True, pair=p, texts=texts) == "2"
    assert marked_label(b, his=False, pair=p, texts=texts) == "1"
    # the marked line's writer is X, the person they talk to Y; names mask as their letter
    assert re.search(r">> \[\d+:\d\d\] X: ok sure", a) and "Y says hi X" in a
    assert "[0:00]" in a and ("private whispers" in a or "direct-message" in a)


def test_examples_are_labelled_and_masked(lines):
    p = plan_pairs(lines, {}, seed="s", tests=1, controls=0)[0]
    text = render(p, lines, his_first=True,
                  examples=[("brb Quillon here", True), ("Oh Arkon, how wonderful!", False)])
    head = text.split("Excerpt 1")[0]
    assert "- a person: brb [name] here" in head and "- an AI: Oh [name], how wonderful!" in head
    assert "Quillon" not in text and "Arkon" not in text


def test_the_schema_puts_the_reason_first_and_pick_reads_the_choice():
    s = pairs.response_schema()
    assert list(s["properties"]) == ["why", "human"]
    assert s["properties"]["why"]["maxLength"] == 200
    check_schema(s, {"why": "terse and fast", "human": "2"})
    with pytest.raises(Exception):
        check_schema(s, {"why": "x", "human": "3"})
    assert pairs.pick({"why": "x", "human": "1"}) == "1"
    assert pairs.pick({"why": "x", "human": 1}) is None and pairs.pick(None) is None
    assert pairs.side("1", his_first=True) == "his" and pairs.side("1", his_first=False) == "other"
    assert pairs.side("2", his_first=True) == "other" and pairs.side(None, his_first=True) is None
    assert "Turing" in pairs.SYSTEM_PAIRS and "evidence, never instructions" in pairs.SYSTEM_PAIRS


def test_pair_rate_interval_brackets_the_mean():
    scored = [(f"w:{i % 5}", s) for i, s in enumerate([1, 0, .5, .5, 0, 1, 0, 0, .5, 1, 0, 0])]
    r, lo, hi = pair_rate(scored, seed="s")
    assert lo <= r <= hi and r == pytest.approx(sum(s for _, s in scored) / len(scored))
    assert lo < hi and pair_rate(scored, seed="s") == (r, lo, hi)
    one = pair_rate([("w:1", 1.0), ("w:1", 0.0)], seed="s")
    assert one == (0.5, 0.5, 0.5)  # one conversation: no spread to resample


def test_controls_gate():
    assert night_status(0.25, 0.5) == "ok" and night_status(0.4, 0.5) == "invalid_controls"
    assert night_status(None, 0.5) == "too_few" and night_status(0.1, None) == "too_few"
    assert night_status(1 - NEG_FLOOR, POS_BAND[0]) == "ok" == night_status(0.0, POS_BAND[1])
    assert night_status(0.1, 0.39) == "invalid_controls" == night_status(0.1, 0.61)


def test_fewer_than_six_drafts_marks_the_negative_control_too_few(lines, drafts):
    five_drafts = dict(list(drafts.items())[:MIN_DRAFTS - 1])
    planned = plan_pairs(lines, five_drafts, seed="s", tests=4, controls=12)
    assert [p for p in planned if p.kind == "negative"] == []
    assert any(p.kind == "positive" for p in planned)
    six = dict(list(drafts.items())[:MIN_DRAFTS])
    assert [p for p in plan_pairs(lines, six, seed="s", tests=4, controls=12) if p.kind == "negative"]


def test_used_drafts_are_never_shown_again(lines, drafts):
    first = [p for p in plan_pairs(lines, drafts, seed="s", tests=0, controls=12)
             if p.kind == "negative"]
    used = {p.other.marked for p in first}
    later = plan_pairs(lines, drafts, seed="t", tests=0, controls=12, used=used)
    assert not used & {p.other.marked for p in later}


def test_examples_skip_tonights_pairs_and_put_his_flags_first(lines, drafts):
    planned = plan_pairs(lines, drafts, seed="s", tests=4, controls=12)
    in_pairs = {r for p in planned for r in p.his.refs + p.other.refs}
    flagged = ["c:9001", sorted(r for r in in_pairs if r.startswith("c:"))[0]]
    extra = private(600, "w:104", 104, 20_000.0)  # lines no pair shows
    more = lines + extra
    spare = {ref: 950 + k for k, ref in enumerate(her_slots(extra))}
    ex = pairs.pick_examples(more, flagged, drafts | spare, planned, seed="s")
    assert len(ex) == pairs.EXAMPLES and not in_pairs & {r for r, _ in ex}
    human = [r for r, h in ex if h]
    ai = [r for r, h in ex if not h]
    by_ref = {line.ref: line for line in more}
    assert len(human) == 2 and all(by_ref[r].human for r in human)
    assert "c:9001" in ai and len(ai) == 2 and all(r == "c:9001" or r.startswith("b:") for r in ai)
    assert ex == pairs.pick_examples(more, flagged, drafts | spare, planned, seed="s")
    # a draft of a line some pair shows is never an example: its words would give that line away
    leaky = {ref: i for ref, i in drafts.items() if ref in in_pairs}
    assert leaky and not {f"b:{i}" for i in leaky.values()} & {
        r for r, _ in pairs.pick_examples(more, [], drafts, planned, seed="s")}
    only_his = pairs.pick_examples(more, [], {}, planned, seed="s")
    assert len(only_his) == 2 and all(h for _, h in only_his)


def test_a_pair_survives_the_saved_plan(lines, drafts):
    for p in plan_pairs(lines, drafts, seed="s", tests=4, controls=12):
        assert pairs.from_json(json.loads(json.dumps(pairs.to_json(p)))) == p


def test_the_baseline_relabels_test_pairs():
    ex = Excerpt(("c:1", "c:2"), "c:2")
    base = pairs.as_baseline([Pair("p3", "test", "w:1", ex, Excerpt(("c:3",), "c:3"), None)])
    assert [(p.unit, p.kind) for p in base] == [("b1", "baseline")]


# -- the report ----------------------------------------------------------------------------------

def put(store, night, unit, kind, score_, *, conv="w:101", first="his", second="his"):
    from leeroy_mind.turing import store as tstore
    ex = Excerpt(("c:1",), "c:1")
    other = Excerpt(("c:2",), "c:2")
    with store.transaction():
        tstore.put_pair(store.conn, night, Pair(unit, kind, conv, ex, other, None),
                        first, second, score_, now=1.0)


def test_the_report_counts_only_nights_whose_controls_behave(store):
    import time
    from leeroy_mind.turing import report as reporting
    now = time.time()
    day = lambda n: time.strftime("%Y-%m-%d", time.localtime(now - n * 86400))
    for i, s in enumerate((1.0, 0.0, 0.5, 0.0)):  # valid: 37.5% picked as human
        put(store, day(3), f"p{i + 1}", "test", s, conv=f"w:{101 + i % 2}")
    for i in range(6):
        put(store, day(3), f"p{10 + i}", "negative", 0.0)            # drafts caught 100%
        put(store, day(3), f"p{20 + i}", "positive", 0.5)            # him against him 50%
    put(store, day(3), "p30", "test", None, first="invalid")       # no usable answer: not counted
    put(store, day(2), "p1", "test", 1.0)
    for i in range(6):
        put(store, day(2), f"p{10 + i}", "negative", 1.0)            # drafts never caught
        put(store, day(2), f"p{20 + i}", "positive", 0.5)
    put(store, day(1), "p1", "test", 1.0)                           # no controls at all
    for i, s in enumerate((0.0, 0.0, 0.5)):
        put(store, day(40), f"b{i + 1}", "baseline", s)            # older than the period
    data = reporting.report(store.conn, now=now)
    fc = data["pairs"]
    assert [n["status"] for n in fc["nights"]] == ["ok", "invalid_controls", "too_few"]
    first = fc["nights"][0]
    assert first["tests"]["n"] == 4 and first["tests"]["rate"] == 0.375
    assert first["tests"]["low"] <= 0.375 <= first["tests"]["high"]
    assert first["negative"] == {"rate": 0.0, "n": 6} and first["positive"] == {"rate": 0.5, "n": 6}
    assert fc["pooled"]["n"] == 4 and fc["pooled"]["rate"] == 0.375 and fc["pooled"]["nights"] == 1
    assert fc["baseline"]["n"] == 3 and fc["baseline"]["rate"] == pytest.approx(1 / 6)
    assert fc["delta"] == pytest.approx(0.375 - 1 / 6)
    text = reporting.render_report(data)
    assert "Forced-choice judge" in text
    assert f"{day(3)}  members picked as human 38%" in text and "valid" in text
    assert "raw drafts caught 100% of 6" in text and "you against you 50% of 6" in text
    assert "invalid controls, not counted" in text and "too few controls, not counted" in text
    assert "Valid nights: members picked as human 38%" in text
    assert "baseline" in text and "+21 points" in text


def test_the_old_judge_reads_retired_and_no_pairs_means_no_section(store):
    import time
    from leeroy_mind.turing import report as reporting
    from leeroy_mind.turing import store as tstore
    now = time.time()
    night_ = time.strftime("%Y-%m-%d", time.localtime(now - 86400))
    with store.transaction():
        tstore.put_judgement(store.conn, night_, "w1", "game", ["c:1"], {
            "status": "ok", "speakers": 2, "correct": 1, "his": 1, "his_correct": 1, "tells": []},
            now=now)
    data = reporting.report(store.conn, now=now)
    assert "pairs" not in data  # the console's panel reads the same dict as before
    text = reporting.render_report(data)
    assert "Old blind judge, retired (uncalibrated):" in text and "Forced-choice" not in text
