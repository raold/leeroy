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
    assert one == (0.5, None, None)  # one conversation: no spread to resample, so no bounds


def test_controls_gate():
    full = {"neg_n": 6, "position_n": 104}
    assert night_status(0.25, 0.5, **full) == "ok"
    assert night_status(0.4, 0.5, **full) == "invalid_controls"
    assert night_status(None, 0.5, neg_n=0, position_n=104) == "too_few"
    assert night_status(0.1, None, neg_n=6, position_n=0) == "too_few"
    assert night_status(1 - NEG_FLOOR, POS_BAND[0], **full) == "ok"
    assert night_status(0.0, POS_BAND[1], **full) == "ok"
    assert night_status(0.1, 0.39, **full) == "invalid_controls" == night_status(0.1, 0.61, **full)
    # one scored pair never makes a night: MIN_SCORED drafts and twice that many answers
    assert night_status(0.0, 0.5, neg_n=pairs.MIN_SCORED - 1, position_n=104) == "too_few"
    assert night_status(0.0, 0.5, neg_n=pairs.MIN_SCORED, position_n=104) == "ok"
    assert night_status(0.0, 0.5, neg_n=6, position_n=2 * pairs.MIN_SCORED - 1) == "too_few"
    assert pairs.night_check(0.4, 0.5, **full) == ("invalid_controls", "drafts_missed")
    assert pairs.night_check(0.0, 0.7, **full) == ("invalid_controls", "position_bias")
    assert pairs.night_check(0.0, 0.5, neg_n=1, position_n=104) == ("too_few", "drafts_too_few")
    assert pairs.position_counts("his", "his") == (1, 2)      # read the lines: one "1", one "2"
    assert pairs.position_counts("his", "other") == (2, 2)    # "1" both times
    assert pairs.position_counts("invalid", "other") == (1, 1)


def simulate(lines, drafts, judge, seed):
    """One night planned and judged by `judge(kind, his_first, rng) -> "1" | "2"`: its reading."""
    import random
    rng = random.Random(seed)
    rows = []
    for p in plan_pairs(lines, drafts, seed=seed, tests=20, controls=12):
        sides = [pairs.side(judge(p.kind, his_first, rng), his_first=his_first)
                 for his_first in (True, False)]
        rows.append((p.kind, p.conv, *sides, score(*sides)))
    return pairs.night_reading(rows)


def decisive(kind, his_first, rng):
    """Reads the lines: knows him from members 80% and from raw drafts 90% of the time; on his
    own lines picks either, by the lines, not the place."""
    sure = {"test": 0.8, "negative": 0.9}.get(kind, 0.5)
    his = rng.random() < sure
    return "1" if his == his_first else "2"


def test_simulated_judges_pass_or_fail_the_gate(lines, drafts):
    nights = range(60)
    ok = sum(simulate(lines, drafts, decisive, f"n{i}")["status"] == "ok" for i in nights)
    assert ok >= 0.8 * len(nights)  # a decisive judge with no position bias: valid most nights
    first = [simulate(lines, drafts, lambda k, h, r: "1", f"n{i}") for i in nights]
    assert all(r["status"] == "invalid_controls" and r["reason"] == "position_bias" for r in first)
    blind = [simulate(lines, drafts, lambda k, h, r: ("1" if h else "2") if k != "negative"
                      else ("2" if h else "1"), f"n{i}") for i in nights]
    assert all(r["status"] == "invalid_controls" and r["reason"] == "drafts_missed" for r in blind)
    coin = sum(simulate(lines, drafts, lambda k, h, r: r.choice("12"), f"n{i}")["status"] == "ok"
               for i in nights)
    assert coin <= 0.2 * len(nights)  # a judge that cannot read: rarely catches the drafts
    reading = simulate(lines, drafts, decisive, "n0")
    assert reading["positive"]["n"] == 6 and reading["negative"]["n"] == 6
    assert reading["position"]["n"] == 2 * (len(reading["tests"]) + 12)  # every call answered


def test_a_drafts_partner_never_shows_her_real_line():
    """Realistic timing: she answers about 45 s after him, he about 8 s after her."""
    out, t = [], 0.0
    for k, member in enumerate((101, 102, 103, 104, 105, 106, 107)):
        conv = f"w:{member}"
        for i in range(14):
            human = i % 2 == 0  # he opens
            t += 45.0 if not human else 8.0
            out.append(Line(f"c:{1000 + 20 * k + i}", t, "private", conv, "whisper",
                            1 if human else member, human, f"line {k} {i}"))
        t += 4000.0
    hers = her_slots(out)
    drafts_ = {ref: 7000 + n for n, ref in enumerate(hers)}
    real = {f"b:{i}": ref for ref, i in drafts_.items()}
    by_ref = {line.ref: line for line in out}
    seen = 0
    for seed in range(20):
        planned = plan_pairs(out, drafts_, seed=f"r{seed}", tests=20, controls=12)
        tests = {p.other.marked for p in planned if p.kind == "test"}
        for neg in (p for p in planned if p.kind == "negative"):
            seen += 1
            line = by_ref[real[neg.other.marked]]
            assert line.ref not in neg.his.refs
            assert all(by_ref[r].ts < line.ts for r in neg.his.refs)  # nothing after her line
            assert line.ref not in tests  # her slot is a negative's tonight, never a test too
    assert seen == 20 * (pairs.CONTROL_PAIRS // 2)


def test_a_pair_never_shows_a_line_to_avoid(lines, by_ref):
    every = plan_pairs(lines, {}, seed="s", tests=100, controls=0)
    avoid = {every[0].his.refs[0], every[1].other.refs[-1]}
    again = plan_pairs(lines, {}, seed="s", tests=100, controls=0, avoid=avoid)
    assert again and not avoid & {r for p in again for r in p.his.refs + p.other.refs}


def test_no_flag_behind_a_negatives_draft_is_an_example(lines, drafts):
    planned = plan_pairs(lines, drafts, seed="s", tests=4, controls=12)
    behind = [ref for ref, i in drafts.items()
              if any(p.kind == "negative" and p.draft == i for p in planned)]
    ex = pairs.pick_examples(lines, behind, drafts, planned, seed="s")
    assert behind and not set(behind) & {r for r, _ in ex}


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

def put(store, night, unit, kind, first="his", second="his", *, conv="w:101"):
    from leeroy_mind.turing import store as tstore
    ex = Excerpt(("c:1",), "c:1")
    other = Excerpt(("c:2",), "c:2")
    with store.transaction():
        tstore.put_pair(store.conn, night, Pair(unit, kind, conv, ex, other, None),
                        first, second, score(first, second), now=1.0)


def controls(store, night, *, drafts=("his", "his"), n=6):
    """n negative and n positive pairs: drafts caught as `drafts` says; his own lines read by
    the lines (as many "1" as "2"), four of six tied."""
    for i in range(n):
        put(store, night, f"n{i}", "negative", *drafts)
        put(store, night, f"q{i}", "positive", *(("his", "other"), ("other", "his"),
                                                   ("other", "other"), ("his", "his"))[i % 4])


def baseline(store, night, sides, planned=None):
    from leeroy_mind.turing import store as tstore
    for i, (first, second) in enumerate(sides):
        put(store, night, f"b{i + 1}", "baseline", first, second)
    store.set_meta(tstore.BASELINE_KEY + night, json.dumps(
        {"pairs": [{"unit": f"b{i + 1}"} for i in range(planned or len(sides))]}))


def test_the_report_counts_only_nights_whose_controls_behave(store):
    import time
    from leeroy_mind.turing import report as reporting
    now = time.time()
    day = lambda n: time.strftime("%Y-%m-%d", time.localtime(now - n * 86400))
    tests = [("other", "other"), ("his", "his"), ("his", "other"), ("other", "his")]
    for i, sides in enumerate(tests):  # 1, 0, 0.5, 0.5: 50% picked as human
        put(store, day(3), f"p{i + 1}", "test", *sides, conv=f"w:{101 + i % 2}")
    put(store, day(3), "p9", "test", "invalid", "his")             # no usable answer: not counted
    controls(store, day(3))
    baseline(store, day(3), [("his", "his"), ("his", "his"), ("his", "other"), ("other", "his")])
    put(store, day(2), "p1", "test", "other", "other")
    controls(store, day(2), drafts=("other", "other"))             # drafts never caught
    put(store, day(1), "p1", "test", "other", "other")
    controls(store, day(1), n=3)                                    # three draft pairs: too few
    data = reporting.report(store.conn, now=now)
    fc = data["pairs"]
    assert [(n["status"], n["reason"]) for n in fc["nights"]] == [
        ("ok", None), ("invalid_controls", "drafts_missed"), ("too_few", "drafts_too_few")]
    first = fc["nights"][0]
    assert first["tests"]["n"] == 4 and first["tests"]["rate"] == 0.5
    assert first["tests"]["low"] <= 0.5 <= first["tests"]["high"]
    assert first["negative"] == {"caught": 1.0, "n": 6}
    assert first["position"]["n"] == 2 * (4 + 6 + 6 + 4) + 1 and 0.4 <= first["position"]["first"] <= 0.6
    assert first["positive"]["n"] == 6 and first["positive"]["ties"] == pytest.approx(4 / 6)
    # a night that does not count gives no number
    assert [n["tests"]["rate"] for n in fc["nights"][1:]] == [None, None]
    assert [n["tests"]["n"] for n in fc["nights"][1:]] == [1, 1]
    assert fc["pooled"]["n"] == 4 and fc["pooled"]["rate"] == 0.5 and fc["pooled"]["nights"] == 1
    base = fc["baseline"]
    assert base["night"] == day(3) and base["complete"] and base["status"] == "ok"
    assert base["n"] == 4 and base["rate"] == pytest.approx(0.25) and base["reason"] is None
    assert fc["delta"] == pytest.approx(0.25)
    text = reporting.render_report(data)
    assert "Forced-choice judge" in text and "never a gate" in text
    assert f"{day(3)}  members picked as human 50%" in text and "(valid)" in text
    assert "raw drafts caught 100% of 6" in text and "you against you" in text
    assert f"{day(2)}  members picked as human n/a in 1 pairs" in text
    assert "not counted: raw drafts caught under 70%" in text
    assert "not counted: fewer than 5 scored raw-draft pairs" in text
    assert "Valid nights: members picked as human 50%" in text
    assert f"baseline scored {day(3)}" in text and "+25 points" in text


def test_a_baseline_from_a_night_that_does_not_count_is_flagged(store):
    import time
    from leeroy_mind.turing import report as reporting
    now = time.time()
    day = lambda n: time.strftime("%Y-%m-%d", time.localtime(now - n * 86400))
    put(store, day(2), "p1", "test", "other", "other")
    controls(store, day(2))
    baseline(store, day(40), [("his", "his")] * 3)   # scored on a night with no controls
    fc = reporting.report(store.conn, now=now)["pairs"]
    assert fc["pooled"]["rate"] == 1.0
    assert fc["baseline"]["rate"] is None and fc["baseline"]["reason"] == "drafts_too_few"
    assert fc["delta"] is None
    assert "not counted (fewer than 5 scored raw-draft pairs; 3 pairs scored)" in \
        reporting.render_report(reporting.report(store.conn, now=now))
    baseline(store, day(1), [("his", "his")], planned=4)  # newer, one of four scored
    fc = reporting.report(store.conn, now=now)["pairs"]
    assert fc["baseline"]["night"] == day(40)  # the newest complete one is read
    controls(store, day(5))
    baseline(store, day(5), [("his", "his"), ("other", "other")], planned=4)  # two units failed
    fc = reporting.report(store.conn, now=now)["pairs"]
    # complete but for two failed units, on a valid night: it counts, over the two it has
    assert fc["baseline"]["night"] == day(5) and fc["baseline"]["complete"]
    assert fc["baseline"]["n"] == 2 and fc["baseline"]["rate"] == 0.5 and fc["delta"] == 0.5


def test_only_a_complete_baseline_on_a_valid_night_blocks_a_new_one(store):
    from leeroy_mind.turing import store as tstore
    baseline(store, "2026-10-01", [("his", "his")], planned=4)  # one of four: incomplete
    controls(store, "2026-10-01")
    assert not tstore.has_baseline(store.conn)
    baseline(store, "2026-10-02", [("his", "his")] * 4)  # complete, on a night with no controls
    assert tstore.night_status(store.conn, "2026-10-02") == "too_few"
    assert not tstore.has_baseline(store.conn)
    baseline(store, "2026-10-03", [("his", "his")] * 2, planned=4)  # two failed units
    controls(store, "2026-10-03")
    assert tstore.has_baseline(store.conn)
    assert tstore.baselines(store.conn) == [
        ("2026-10-01", 4, 1), ("2026-10-02", 4, 4), ("2026-10-03", 4, 2)]
    assert [tstore.complete(4, w) for w in (1, 2, 4)] == [False, True, True]
    assert tstore.complete(1, 0) is False  # never complete with nothing scored


def test_a_baseline_whose_rows_have_no_score_is_not_one(store):
    from leeroy_mind.turing import store as tstore
    controls(store, "2026-10-01")
    baseline(store, "2026-10-01", [("invalid", "invalid")] * 4)  # rows, every one unscored
    assert tstore.night_status(store.conn, "2026-10-01") == "ok"
    assert tstore.baselines(store.conn) == [("2026-10-01", 4, 0)]
    assert not tstore.has_baseline(store.conn)
    put(store, "2026-10-01", "b1", "baseline", "his", "his")  # two of four scored: within the
    put(store, "2026-10-01", "b2", "baseline", "his", "his")  # 2-pair slack, so it counts
    assert tstore.has_baseline(store.conn) and tstore.baselines(store.conn)[0][2] == 2


def test_a_drafts_partner_is_never_from_a_later_stretch():
    """A conversation whose only answers of his before her drafted line are in an earlier
    stretch takes its partner there; one whose only ones are in a later stretch (66 minutes on)
    gives no negative at all."""
    out, t, n = [], 0.0, 0

    def stretch(member, conv, speakers):
        nonlocal t, n
        for human in speakers:
            t += 45.0 if not human else 8.0
            out.append(Line(f"c:{n}", t, "private", conv, "whisper", 1 if human else member, human,
                            f"line {n}"))
            n += 1
        t += 3960.0  # 66 minutes of silence
    drafted = {}
    for k in range(8):   # she, he | he, she (drafted): his answer only in the earlier stretch
        stretch(200 + k, f"w:{200 + k}", (False, True))
        stretch(200 + k, f"w:{200 + k}", (True, False))
        drafted[out[-1].ref] = 5000 + k
    for k in range(4):   # he, she (drafted) | she, he: his answer only in the later stretch
        stretch(300 + k, f"w:{300 + k}", (True, False))
        drafted[out[-1].ref] = 6000 + k
        stretch(300 + k, f"w:{300 + k}", (False, True))
    by_ref = {line.ref: line for line in out}
    real = {f"b:{i}": ref for ref, i in drafted.items()}
    for seed in range(20):
        negs = [p for p in plan_pairs(out, drafted, seed=f"s{seed}", tests=0, controls=12)
                if p.kind == "negative"]
        assert len(negs) == pairs.CONTROL_PAIRS // 2
        for neg in negs:
            line = by_ref[real[neg.other.marked]]
            assert line.conv.startswith("w:2")  # never from the later-only conversations
            assert all(by_ref[r].ts < line.ts for r in neg.his.refs)


def test_a_pair_written_again_replaces_its_row(store):
    put(store, "2026-10-01", "p1", "test", "his", "his")
    put(store, "2026-10-01", "p1", "test", "other", "other")
    assert tuple(store.conn.execute("SELECT count(*), max(score) FROM turing_pair").fetchone()) == (1, 1.0)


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
