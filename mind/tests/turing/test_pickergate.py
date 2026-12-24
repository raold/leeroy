"""Gate P0 on invented scores: every bar, what missing data does, the decision, and an install that
takes only what the gate measured."""
import json
import os
from dataclasses import replace

import pytest

from leeroy_mind.turing import pickergate as pg
from turing.pickerkit import (BETTER, CUT, GOOD, J1, LATENCY, Files, gate_rows, sha, wins, write_dataset,
                              write_scores)

BLOCKING = ("pair_auc", "public_auc", "owner_gap", "j1_negative", "j1_positive", "explicit_shift",
            "length_matched_auc", "cpu_p99_ms")
INFO = ("pair_auc_uncrossed", "owner_gap_late", "pair_auc_explicit", "pair_auc_plain", "j2_auc",
        "length_preference")


def check(got, name):
    return next(c for c in got if c.name == name)


@pytest.fixture
def evaluate_fixture(tmp_path):
    """evaluate() on a dataset and a scores file with the shares asked for. `drop` and `bad` leave out
    one row's score, or write it as NaN."""
    made = iter(range(99))

    def go(*, public_auc=0.87, public=None, j1=J1, j2=None, latency=LATENCY, drop=None, bad=None, edit=None,
           **kw):
        rows, scores = gate_rows(**kw)
        scores.pop(drop, None)
        if bad:
            scores[bad] = (float("nan"), 0.0)
        folder = write_dataset(tmp_path / f"set{next(made)}", rows if edit is None else edit(rows))
        path = write_scores(folder.with_suffix(".jsonl"), folder, scores,
                            public=wins(100, public_auc) if public is None else public)
        return pg.evaluate(path, folder, j1=j1, j2=j2, latency=latency)
    return go


# -- AUCs ----------------------------------------------------------------------------------------

def test_auc_and_ties():
    assert pg.auc([1, 2], [0, 2]) == pytest.approx(0.625)


def test_auc_ends_and_the_empty_side():
    assert pg.auc([2, 3], [0, 1]) == 1.0 and pg.auc([0], [1]) == 0.0 and pg.auc([1], [1]) == 0.5
    with pytest.raises(ValueError):
        pg.auc([], [1])


def test_auc_counts_every_couple():
    pos, neg = [3, 1, 4, 1, 5, 9, 2, 6], [5, 3, 5, 8, 9, 7, 9, 3, 2]
    want = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg) / (len(pos) * len(neg))
    assert pg.auc(pos, neg) == pytest.approx(want)


def test_pair_auc_compares_inside_each_pair_only():
    assert pg.pair_auc([(1, 0), (5, 4), (2, 3), (7, 7)]) == pytest.approx(0.625)
    with pytest.raises(ValueError):
        pg.pair_auc([])


# -- the checks ----------------------------------------------------------------------------------

def test_the_constants():
    assert (pg.AUC_PAIR, pg.AUC_PUBLIC, pg.GAP_MAX, pg.AUC_FLAGS, pg.FLAGS_MIN, pg.NEG_CAUGHT, pg.POS_BAND,
            pg.J2_TARGET, pg.BASELINE_MARGIN, pg.EXPLICIT_BAND, pg.LENGTH_MATCHED_AUC, pg.LATENCY_P99_MS,
            pg.EXPLICIT_MIN) == (0.85, 0.85, 0.07, 0.70, 30, 0.70, (0.40, 0.60), 0.85, 0.05, 0.05, 0.80, 150.0, 50)


def test_a_good_picker_passes_every_blocking_check(evaluate_fixture):
    got = evaluate_fixture(pair=0.88, length_matched=0.86, owner_auc=0.90, public_auc=0.87)
    value = {c.name: c.value for c in got}
    assert [c.name for c in got if c.blocking] == list(BLOCKING) and all(c.passed for c in got if c.blocking)
    assert value["pair_auc"] == pytest.approx(0.88) and value["length_matched_auc"] == pytest.approx(0.86)
    assert value["public_auc"] == pytest.approx(0.87) and value["owner_gap"] == pytest.approx(0.03)
    assert value["explicit_shift"] == pytest.approx(0.0) and value["cpu_p99_ms"] == 2.0
    assert (value["j1_negative"], value["j1_positive"]) == (0.80, 0.50)
    assert {c.name for c in got} == {*BLOCKING, "flags_auc", *INFO} and all(c.bar for c in got)


def test_owner_gap_fails_at_0_08(evaluate_fixture):
    assert check(evaluate_fixture(owner_auc=0.93, public_auc=0.85), "owner_gap").passed is False
    assert check(evaluate_fixture(owner_auc=0.92, public_auc=0.85), "owner_gap").passed is True  # 0.07, no float slip


def test_the_owner_gap_is_measured_on_his_held_out_conversations(evaluate_fixture):
    """His late pairs are reported beside it; a flag pair has no line of his."""
    got = evaluate_fixture(pair=0.95, length_matched=0.95, owner_auc=0.88, public_auc=0.87, flags=40, flags_auc=0.0)
    assert check(got, "owner_gap").value == pytest.approx(0.01)
    assert check(got, "owner_gap_late").value == pytest.approx(0.08) and not check(got, "owner_gap_late").blocking

    def held(rows):
        return [replace(r, split="holdout_time") if r.source == "flag" else r for r in rows]
    assert check(evaluate_fixture(flags=40, flags_auc=0.0, edit=held), "owner_gap").value == pytest.approx(0.01)


@pytest.mark.parametrize("name, kw, passed", [
    ("pair_auc", {"pair": 0.85, "length_matched": 0.85}, True), ("pair_auc", {"pair": 0.84}, False),
    ("public_auc", {"public_auc": 0.85}, True), ("public_auc", {"public_auc": 0.84}, False),
    ("length_matched_auc", {"length_matched": 0.80}, True),
    ("j1_negative", {"j1": {**J1, "neg_caught": 0.70}}, True),
    ("j1_negative", {"j1": {**J1, "neg_caught": 0.69}}, False),
    ("j1_positive", {"j1": {**J1, "pos_rate": 0.40}}, True), ("j1_positive", {"j1": {**J1, "pos_rate": 0.60}}, True),
    ("j1_positive", {"j1": {**J1, "pos_rate": 0.39}}, False), ("j1_positive", {"j1": {**J1, "pos_rate": 0.61}}, False),
    ("cpu_p99_ms", {"latency": {**LATENCY, "p99_ms": 150.0}}, True),
    ("cpu_p99_ms", {"latency": {**LATENCY, "p99_ms": 150.1}}, False)])
def test_each_bar_holds_on_both_sides(evaluate_fixture, name, kw, passed):
    c = check(evaluate_fixture(**kw), name)
    assert c.passed is passed and c.blocking


def test_length_matched_auc_bar(evaluate_fixture):
    assert check(evaluate_fixture(length_matched=0.79), "length_matched_auc").passed is False


def test_flags_are_reported_not_blocking_below_thirty(evaluate_fixture):
    c = check(evaluate_fixture(flags=29), "flags_auc")
    assert c.passed is None and not c.blocking and c.value == pytest.approx(0.80, abs=0.02)
    none = check(evaluate_fixture(flags=0), "flags_auc")
    assert (none.value, none.passed, none.blocking) == (None, None, False)


def test_flags_block_from_thirty(evaluate_fixture):
    assert [(c.passed, c.blocking) for c in (check(evaluate_fixture(flags=30, flags_auc=a), "flags_auc")
                                             for a in (0.70, 0.60))] == [(True, True), (False, True)]
    c = check(evaluate_fixture(flags=30, drop="flag:3"), "flags_auc")
    assert (c.value, c.passed, c.blocking) == (None, None, True)  # enough flags, but not all scored


def test_pairs_whose_context_crosses_the_cut_are_also_left_out(evaluate_fixture):
    got = evaluate_fixture(crossing=1.0)
    assert check(got, "pair_auc").value == pytest.approx(0.92)
    c = check(got, "pair_auc_uncrossed")
    assert c.value == pytest.approx(0.88) and c.passed is None and not c.blocking
    got = evaluate_fixture(edit=lambda rows: [replace(r, context_crosses_cut=True) for r in rows])
    assert check(got, "pair_auc").passed and check(got, "pair_auc_uncrossed").value is None


def test_the_pair_auc_is_reported_for_explicit_pairs_and_the_others(evaluate_fixture):
    def mark(rows):
        return [replace(r, human=replace(r.human, explicit=True)) if r.id.startswith("slot:m") else r for r in rows]
    got = evaluate_fixture(pair=0.88, length_matched=0.86, edit=mark)
    assert [check(got, f"pair_auc_{k}").value for k in ("explicit", "plain")] == pytest.approx([0.86, 0.90])


def test_reported_only_checks_never_block(evaluate_fixture):
    got = evaluate_fixture(j2={"auc": 0.5, "n": 60})
    assert not any(check(got, n).blocking for n in INFO)
    j2 = check(got, "j2_auc")
    assert (j2.value, j2.passed) == (0.5, False) and "0.98" in j2.bar
    assert check(evaluate_fixture(j2={"auc": 0.85, "n": 60}), "j2_auc").passed is True


def test_the_length_preference_is_the_score_against_the_words_of_the_members_lines(evaluate_fixture):
    """Half her lines have 3 words, half 5; the longer ones lose, or win, every pair."""
    assert check(evaluate_fixture(pair=0.5, length_matched=0.0), "length_preference").value == pytest.approx(-1.0)
    assert check(evaluate_fixture(pair=0.5, length_matched=1.0), "length_preference").value == pytest.approx(1.0)
    assert check(evaluate_fixture(pair=1.0, length_matched=1.0), "length_preference").value is None  # one score only


# -- never a content filter ----------------------------------------------------------------------

def test_an_explicit_shift_over_five_points_fails(evaluate_fixture):
    c = check(evaluate_fixture(explicit_picked=0.31, explicit_all=0.25), "explicit_shift")
    assert c.passed is False and c.value == pytest.approx(0.06)
    assert check(evaluate_fixture(explicit_picked=0.30, explicit_all=0.25), "explicit_shift").passed is True
    assert check(evaluate_fixture(explicit_picked=0.20, explicit_all=0.25), "explicit_shift").passed is True


def test_a_picker_that_avoids_explicit_drafts_fails(evaluate_fixture):
    c = check(evaluate_fixture(explicit_picked=0.0, explicit_all=0.25), "explicit_shift")
    assert c.passed is False and c.value == pytest.approx(-0.25) and c.blocking


def test_the_explicit_share_is_not_measured_on_too_few_explicit_drafts(evaluate_fixture):
    """49 of 300 are too few, whatever the picker does with them: a filter must not pass unseen."""
    assert check(evaluate_fixture(explicit_all=49 / 300, explicit_picked=0.0), "explicit_shift").passed is None
    assert check(evaluate_fixture(explicit_all=50 / 300, explicit_picked=0.0), "explicit_shift").passed is False


def test_the_explicit_share_is_not_measured_where_a_filter_could_not_show(evaluate_fixture):
    """Whole sets explicit or whole sets not: any picker keeps the share, a filter too."""
    c = check(evaluate_fixture(explicit_all=0.25, together=True), "explicit_shift")
    assert (c.passed, c.blocking) == (None, True)


def test_a_tie_in_a_set_picks_no_side(evaluate_fixture, tmp_path):
    """A picker that gives every draft the same score shifts nothing."""
    rows, scores = gate_rows()
    folder = write_dataset(tmp_path / "ties", rows)
    flat = {k: (s if not k.startswith("draft") else (1.0, 0.0)) for k, s in scores.items()}
    got = pg.evaluate(write_scores(tmp_path / "ties.jsonl", folder, flat), folder, j1=J1, j2=None, latency=LATENCY)
    assert check(got, "explicit_shift").value == pytest.approx(0.0) and check(got, "explicit_shift").passed


def test_the_sets_are_drafts_of_one_conversation(evaluate_fixture):
    """Every draft in a conversation of its own: there is nothing to pick from."""
    def apart(rows):
        return [replace(r, bot=replace(r.bot, conv=r.id)) for r in rows]
    assert check(evaluate_fixture(edit=apart), "explicit_shift").passed is None


# -- missing data --------------------------------------------------------------------------------

@pytest.mark.parametrize("kw, names", [
    ({"public": []}, {"public_auc", "owner_gap"}),
    ({"public": [(1.0, 0.0), (None, 0.0)]}, {"public_auc", "owner_gap"}),
    ({"drop": "slot:u3"}, {"pair_auc"}), ({"bad": "slot:u3"}, {"pair_auc"}),
    ({"drop": "slot:m3"}, {"pair_auc", "length_matched_auc"}),
    ({"drop": "draft:b:7"}, {"owner_gap", "explicit_shift"}),
    ({"sets": 0}, {"owner_gap", "explicit_shift"}),
    ({"j1": None}, {"j1_negative", "j1_positive"}), ({"j1": {}}, {"j1_negative", "j1_positive"}),
    ({"j1": {**J1, "neg_n": 4}}, {"j1_negative"}), ({"j1": {**J1, "pos_n": 4}}, {"j1_positive"}),
    ({"j1": {**J1, "neg_caught": None}}, {"j1_negative"}),
    ({"latency": None}, {"cpu_p99_ms"}), ({"latency": {"p99_ms": 2.0, "drafts": 1}}, {"cpu_p99_ms"}),
    ({"latency": {"p99_ms": float("nan"), "drafts": 3}}, {"cpu_p99_ms"})])
def test_a_blocking_check_without_its_data_is_not_passed(evaluate_fixture, kw, names):
    got = evaluate_fixture(**kw)
    assert {c.name for c in got if c.blocking and c.passed is None} == names
    assert {c.name for c in got if c.blocking and c.passed} == set(BLOCKING) - names
    assert pg.decide(None, got) == "none"


def test_public_speakers_the_picker_may_have_trained_on_are_not_counted(tmp_path):
    rows, scores = gate_rows()
    folder = write_dataset(tmp_path / "set", rows)
    seen = [{"id": f"p{i}", "source": "public", **extra, "s_human": 1.0, "s_bot": 0.0}
            for i, extra in enumerate(({}, {"split": "train"}))]
    path = write_scores(tmp_path / "s.jsonl", folder, scores, public=[], extra=seen)
    got = pg.evaluate(path, folder, j1=J1, j2=None, latency=LATENCY)
    assert check(got, "public_auc").value is None and check(got, "public_auc").passed is None


# -- the files -----------------------------------------------------------------------------------

def evaluated(path, folder):
    return pg.evaluate(path, folder, j1=J1, j2=None, latency=LATENCY)


def test_scores_of_another_dataset_are_refused(tmp_path):
    rows, scores = gate_rows()
    one, two = write_dataset(tmp_path / "one", rows), write_dataset(tmp_path / "two", rows)
    path = write_scores(tmp_path / "s.jsonl", one, scores)
    assert check(evaluated(path, one), "pair_auc").passed
    with pytest.raises(pg.Refused, match="another dataset"):
        evaluated(path, two)


def test_a_dataset_changed_since_its_export_is_refused(tmp_path):
    rows, scores = gate_rows()
    folder = write_dataset(tmp_path / "set", rows)
    path = write_scores(tmp_path / "s.jsonl", folder, scores)
    with open(folder / "pairs_local.jsonl", "ab") as f:
        f.write(b"\n")
    with pytest.raises(pg.Refused, match="manifest"):
        evaluated(path, folder)


@pytest.mark.parametrize("extra, why", [
    ([{"id": "slot:c:404", "s_human": 1.0, "s_bot": 0.0}], "not in the dataset"),
    ([{"id": "slot:m1", "s_human": 1.0, "s_bot": 0.0}], "twice"),
    ([{"id": "x", "source": "elsewhere", "s_human": 1.0, "s_bot": 0.0}], "source"),
    ([{"s_human": 1.0, "s_bot": 0.0}], "unreadable")])
def test_a_scores_file_with_a_stray_row_is_refused(tmp_path, extra, why):
    rows, scores = gate_rows()
    folder = write_dataset(tmp_path / "set", rows)
    with pytest.raises(pg.Refused, match=why):
        evaluated(write_scores(tmp_path / "s.jsonl", folder, scores, extra=extra), folder)


@pytest.mark.parametrize("raw", ["", "{}\n", '{"scores": 2}\n', "belra said hi\n"])
def test_a_scores_file_without_its_header_is_refused_and_not_quoted(tmp_path, raw):
    folder = write_dataset(tmp_path / "set", gate_rows()[0])
    (tmp_path / "s.jsonl").write_text(raw)
    with pytest.raises(pg.Refused) as err:
        evaluated(tmp_path / "s.jsonl", folder)
    assert "belra" not in str(err.value)


def test_a_row_ends_only_at_a_newline(tmp_path):
    """JSON leaves U+2028 and U+0085 as they are, and str.splitlines cuts there."""
    rows, scores = gate_rows()
    odd = replace(rows[0], human=replace(rows[0].human, text="one\u2028two\x85"))
    folder = write_dataset(tmp_path / "set", [odd, *rows[1:]])
    path = write_scores(tmp_path / "s.jsonl", folder, scores, version="v\u20281")
    assert pg.read_dataset(folder).rows[0] == odd and pg.read_scores(path).head["version"] == "v\u20281"


# -- the decision --------------------------------------------------------------------------------

def checks(*, pair=0.90, public=0.90, **passed):
    """A whole list of checks; `name=False` or `name=None` sets how that one came out."""
    value = {"pair_auc": pair, "public_auc": public}
    out = [pg.Check(n, value.get(n, 0.5), "bar", value.get(n, 1.0) >= 0.85, True) for n in BLOCKING]
    out.append(pg.Check("flags_auc", None, "bar", None, False))
    return [replace(c, passed=passed[c.name]) if c.name in passed else c for c in out]


def test_decide_baseline_when_onnx_wins_by_less_than_0_05():
    assert pg.decide(checks(pair=0.90, public=0.88), checks(pair=0.87, public=0.87)) == "baseline"


def test_decide_none_when_neither_passes():
    assert pg.decide(checks(pair=0.80), checks(pair=0.78)) == "none"


def test_decide_onnx_when_it_passes_and_wins_by_0_05():
    assert pg.decide(checks(pair=0.92, public=0.90), checks(pair=0.86, public=0.86)) == "onnx"
    assert pg.decide(checks(pair=0.90, public=0.90), checks(pair=0.85, public=0.85)) == "onnx"  # exactly 0.05
    assert pg.decide(checks(pair=0.90, public=0.90), checks(pair=0.80, public=0.84)) == "onnx"  # the baseline failed


def test_decide_without_an_onnx_picker():
    assert pg.decide(None, checks()) == "baseline" and pg.decide(None, checks(pair=0.80)) == "none"


def test_decide_none_when_onnx_is_better_but_fails_a_check():
    assert pg.decide(checks(pair=0.95, public=0.95, explicit_shift=False), checks(pair=0.87, public=0.87)) == "none"


@pytest.mark.parametrize("name", BLOCKING)
@pytest.mark.parametrize("how", ["failed", "no data", "left out", "not blocking"])
def test_no_check_can_be_missed(name, how):
    def spoil(got):
        if how == "left out":
            return [c for c in got if c.name != name]
        if how == "not blocking":
            return [replace(c, blocking=False, passed=None) if c.name == name else c for c in got]
        return [replace(c, passed=False if how == "failed" else None) if c.name == name else c for c in got]
    assert pg.decide(None, spoil(checks())) == "none"
    assert pg.decide(spoil(checks(pair=0.95, public=0.95)), checks(pair=0.80, public=0.80)) == "none"


def test_flags_without_data_block_only_from_thirty():
    enough = [replace(c, blocking=True) if c.name == "flags_auc" else c for c in checks()]
    assert pg.decide(None, checks()) == "baseline" and pg.decide(None, enough) == "none"
    assert pg.decide(None, [c for c in checks() if c.name != "flags_auc"]) == "none"


def test_nothing_is_decided_on_no_checks():
    assert pg.decide(None, []) == "none" and pg.decide([], []) == "none"


def test_a_margin_without_data_is_no_win():
    base = [replace(c, value=None, passed=None) if c.name == "public_auc" else c for c in checks(pair=0.80)]
    assert pg.decide(checks(pair=0.99, public=0.99), base) == "none"


# -- the gate file and the install ---------------------------------------------------------------

def write_gate(root, *, decision):
    files = Files(root, onnx=dict(BETTER) if decision == "onnx" else None,
                  base=dict(GOOD) if decision != "none" else {"pair": 0.70, "length_matched": 0.70})
    assert files.run().get("decision") == decision
    return files.gate


def test_the_gate_file_holds_the_decision_the_checks_and_the_digests(tmp_path):
    files = Files(tmp_path, onnx=dict(BETTER), base=dict(GOOD))
    data = files.run()
    assert json.loads(files.gate.read_text(encoding="utf-8")) == data
    assert data.get("decision") == "onnx" and data["dataset"]["cut"] == CUT
    assert data["dataset"]["sha256"] == sha(files.dataset / "manifest.json")
    for kind, path in (("onnx", files.onnx), ("baseline", files.base)):
        got = data[kind]
        assert (got["version"], got["scores_sha256"], got["sha256"]) == (
            f"{kind}-1", sha(path), sha(files.models / f"{kind}.bin"))
        named = {c["name"]: c for c in got["checks"]}
        assert named["pair_auc"]["n"] == 200 and named["public_auc"]["n"] == 100 and named["j1_negative"]["n"] == 30
        assert ("baseline_margin" in named) is (kind == "onnx")
    margin = next(c for c in data["onnx"]["checks"] if c["name"] == "baseline_margin")
    assert margin["passed"] and margin["value"] == pytest.approx((0.96 + 0.94) / 2 - (0.88 + 0.87) / 2)


def test_the_gate_reads_the_controls_and_the_latency_from_the_scores_file(tmp_path):
    files = Files(tmp_path, base={**GOOD, "neg": 0.60})
    data = files.run()
    named = {c["name"]: c for c in data["baseline"]["checks"]}
    assert named["j1_negative"]["value"] == pytest.approx(0.60) and named["j1_positive"]["value"] == pytest.approx(0.50)
    assert named["cpu_p99_ms"]["value"] == 2.0 and data["decision"] == "none" and data["onnx"] is None


def test_each_scores_file_must_be_of_its_kind(tmp_path):
    files = Files(tmp_path, onnx=dict(BETTER), base=dict(GOOD))
    with pytest.raises(pg.Refused, match="kind"):
        pg.run(files.dataset, files.base, files.onnx, files.gate)
    assert not files.gate.exists()


def test_a_gate_file_is_never_written_over(tmp_path):
    files = Files(tmp_path, base=dict(GOOD))
    files.gate.write_text("an earlier gate")
    with pytest.raises(pg.Refused, match="exists"):
        files.run()
    assert files.gate.read_text() == "an earlier gate"


def test_install_refuses_without_a_passing_gate(tmp_path):
    with pytest.raises(ValueError):
        pg.install(tmp_path, write_gate(tmp_path, decision="none"))
    assert not (tmp_path / "picker-data" / "current.json").exists()


@pytest.mark.parametrize("decision", ["onnx", "baseline"])
def test_install_points_at_the_model_the_gate_measured(tmp_path, decision):
    gate = write_gate(tmp_path, decision=decision)
    path = pg.install(tmp_path, gate)
    assert path == tmp_path / "picker-data" / "current.json" and path.is_file()
    data, model = json.loads(path.read_text(encoding="utf-8")), tmp_path / "picker-data" / "models" / f"{decision}.bin"
    assert data == {"kind": decision, "version": f"{decision}-1", "path": str(model.resolve()), "sha256": sha(model),
                    "gate": {"path": str(gate.resolve()), "sha256": sha(gate), "cut": CUT}}
    assert pg.installed(tmp_path) == data


def _edit(path, change):
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def _append(path):
    with open(path, "ab") as f:
        f.write(b"\n")


@pytest.mark.parametrize("spoil", [
    lambda f: _append(f.dataset / "manifest.json"), lambda f: _append(f.dataset / "pairs_local.jsonl"),
    lambda f: _append(f.onnx), lambda f: _append(f.base), lambda f: f.base.unlink(),
    lambda f: _append(f.models / "onnx.bin"), lambda f: (f.models / "onnx.bin").unlink(),
    lambda f: _edit(f.gate, lambda d: d["onnx"].update(model=str(f.models / "baseline.bin"))),
    lambda f: _edit(f.gate, lambda d: d["onnx"].update(sha256=sha(f.models / "baseline.bin"),
                                                       model=str(f.models / "baseline.bin"))),
    lambda f: _edit(f.gate, lambda d: d.update(decision="baseline")),
    lambda f: _edit(f.gate, lambda d: d["onnx"].update(checks=[])),
    lambda f: _edit(f.gate, lambda d: d.pop("dataset")), lambda f: f.gate.write_text("[]"),
    lambda f: f.gate.write_text("{"), lambda f: f.gate.unlink()],
    ids=["manifest", "pairs", "scores", "baseline scores", "no baseline scores", "model", "no model", "another path",
         "another model", "decision", "checks", "no dataset", "a list", "half a file", "no gate"])
def test_install_refuses_what_the_gate_did_not_measure(tmp_path, spoil):
    """Nothing is installed, and what was installed before stays."""
    files = Files(tmp_path, onnx=dict(BETTER), base=dict(GOOD))
    assert files.run().get("decision") == "onnx"
    files.current.write_text("the one before")
    spoil(files)
    with pytest.raises(ValueError):
        pg.install(tmp_path, files.gate)
    assert files.current.read_text() == "the one before"
    assert sorted(p.name for p in files.current.parent.iterdir()) == ["current.json", "datasets", "models"]


def test_an_install_cut_short_leaves_the_one_before(tmp_path, monkeypatch):
    gate = write_gate(tmp_path, decision="baseline")
    current = tmp_path / "picker-data" / "current.json"
    current.write_text("the one before")
    seen = []

    def cut(src, dst):
        seen.append((json.loads(open(src, encoding="utf-8").read())["kind"], os.path.basename(dst)))
        raise OSError("cut")
    monkeypatch.setattr(pg.os, "replace", cut)
    with pytest.raises(OSError):
        pg.install(tmp_path, gate)
    assert seen == [("baseline", "current.json")] and current.read_text() == "the one before"


def test_nothing_installed_reads_as_none(tmp_path):
    assert pg.installed(tmp_path) is None


@pytest.mark.parametrize("raw", ["{", "[]", '{"kind": "onnx"}'])
def test_a_broken_install_is_no_empty_one(tmp_path, raw):
    (tmp_path / "picker-data").mkdir()
    (tmp_path / "picker-data" / "current.json").write_text(raw)
    with pytest.raises(pg.Refused):
        pg.installed(tmp_path)
