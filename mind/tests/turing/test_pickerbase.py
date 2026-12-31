"""The picker's standard-library baseline, on invented lines."""
import hashlib
import json
from dataclasses import replace

import pytest

from leeroy_mind.turing import pickerbase as pb
from leeroy_mind.turing.pickergate import pair_auc
from turing.pickerkit import planted_pairs, row, side


def scored(model, rows):
    return [(pb.score(model, r.human.context, r.human.channel, r.human.text),
             pb.score(model, r.bot.context, r.bot.channel, r.bot.text)) for r in rows]


def bucket(gram):
    return int.from_bytes(hashlib.blake2b(gram.encode(), digest_size=8).digest(), "big") % (1 << 18)


def test_baseline_learns_a_planted_marker():
    m = pb.train(planted_pairs(n=400, human_word="lol", bot_word="honestly"), seed="s")
    assert pair_auc(scored(m, planted_pairs(n=100, seed=2))) >= 0.95


def test_the_features_are_the_replys_grams_and_the_channel():
    assert pb.BUCKETS == 1 << 18
    got = pb.features((), "whisper", "ab c")
    grams = ["c" + g for g in (" a", "ab", "b ", " c", "c ", " ab", "ab ", "b c", " c ", " ab ", "ab c", "b c ")]
    assert set(got) == {bucket(g) for g in [*grams, "wab", "wc", "wab c", "twhisper"]}


def test_the_context_adds_nothing_and_the_channel_does():
    assert pb.features(("you there",), "dm", "yes") == pb.features((), "dm", "yes") != {}
    assert pb.features((), "dm", "yes") != pb.features((), "raid", "yes")


def test_a_long_reply_weighs_no_more_than_a_short_one():
    for reply in ("yes", "a much longer answer than that one, with many more words in it"):
        got = pb.features((), "dm", reply)
        got.pop(bucket("tdm"), None)
        assert sum(v * v for v in got.values()) == pytest.approx(1.0, rel=0.02)


def test_an_empty_reply_has_only_its_channel():
    assert pb.features((), "dm", "") == {bucket("tdm"): 1.0}


@pytest.mark.parametrize("heavy, first", [("apple", True), ("pear", False)])
def test_a_pairs_weight_counts(heavy, first):
    """Two pairs that contradict each other: the one with three times the weight wins."""
    a, b = side("c:1", "apple"), side("c:2", "pear")
    rows = [row("x", a, b, split="train", weight=3.0 if heavy == "apple" else 1.0),
            row("y", b, a, split="train", weight=3.0 if heavy == "pear" else 1.0)]
    m = pb.train(rows, seed="s")
    apple, pear = pb.score(m, (), "whisper", "apple"), pb.score(m, (), "whisper", "pear")
    assert apple != pear and (apple > pear) is first


def test_the_same_pairs_and_seed_give_the_same_model():
    rows = planted_pairs(n=40)
    one, two = pb.train(rows, seed="s"), pb.train(iter(rows), seed="s")
    assert one == two and one.weights and one.version
    assert pb.train(rows, seed="t").version != one.version
    assert pb.train([replace(r, weight=2.0) for r in rows], seed="s").version != one.version


def test_a_saved_model_scores_the_same_and_holds_no_words(tmp_path):
    m = pb.train(planted_pairs(n=40), seed="s")
    pb.save(m, tmp_path / "b.json")
    got = pb.load(tmp_path / "b.json")
    assert got == m and pb.score(got, (), "dm", "lol ok") == pb.score(m, (), "dm", "lol ok") != 0.0
    raw = (tmp_path / "b.json").read_text(encoding="utf-8")
    assert raw and not [w for w in ("lol", "honestly", "mage") if w in raw]
    assert [p.name for p in tmp_path.iterdir()] == ["b.json"]


@pytest.mark.parametrize("change", [
    {"format": "other"}, {"buckets": 16}, {"weights": {"262144": 1.0}}, {"weights": {"-1": 1.0}},
    {"weights": {"3": float("nan")}}, {"weights": {"3": "1"}}, {"weights": [1]}, {"version": 3}])
def test_a_damaged_model_is_refused(tmp_path, change):
    path = tmp_path / "b.json"
    pb.save(pb.train(planted_pairs(n=4), seed="s"), path)
    data = json.loads(path.read_text(encoding="utf-8") or "{}")
    path.write_text(json.dumps({**data, **change}), encoding="utf-8")
    with pytest.raises(ValueError):
        pb.load(path)


@pytest.mark.parametrize("split", ["gate_only", "holdout_time", "after_cut", "holdout_flags"])
def test_training_stops_at_a_pair_that_is_no_train_pair(split):
    pairs = planted_pairs(n=4)
    with pytest.raises(ValueError, match=split):
        pb.train([*pairs[:3], replace(pairs[3], split=split)], seed="s")


def test_a_model_names_what_it_was_trained_on(tmp_path):
    """So the gate can tell a model from another dataset, whatever its scores file says."""
    m = pb.train(planted_pairs(n=4), seed="s", trained_on="ab" * 32)
    pb.save(m, tmp_path / "m.json")
    assert m.trained_on == "ab" * 32 == pb.load(tmp_path / "m.json").trained_on
    data = json.loads((tmp_path / "m.json").read_text())
    for bad in ({**data, "trained_on": 1}, {k: v for k, v in data.items() if k != "trained_on"}):
        (tmp_path / "m.json").write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            pb.load(tmp_path / "m.json")
