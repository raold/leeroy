import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from leeroy_picker import pairs, public
from leeroy_picker.files import Refused
from leeroy_picker.public import Context

HOLDOUTS = ("holdout_time", "after_cut", "holdout_flags", "gate_only")


def side(ref: str, text: str, channel="dm", **over) -> dict:
    return {"ref": ref, "conv": "c1", "ts": 1.0, "channel": channel, "context": ["hello there"], "text": text,
            "speaker": "s1", "explicit": False, "words": len(text.split()), **over}


def row(source: str, i: int, split="train", *, his=None, channel="dm") -> dict:
    """A row of the mind's export (turing/pickerdata.PairRow), invented."""
    his = i if his is None else his
    return {"id": f"{source}:c:{i}", "source": source, "human": side(f"d:{his}", f"typed {his}", channel),
            "bot": side(f"c:{i}", f"made up {i}", channel), "weight": 3.0 if source == "flag" else 1.0,
            "split": split, "context_crosses_cut": False}


def context(i: int, split="train", corpus="irc_disentanglement", **over) -> Context:
    return Context(**{"id": f"{corpus}:{i}", "corpus": corpus, "speaker": f"{split}-{corpus}-{i}",
                      "lines": ("Anyone there?", f"I'm stuck {i}"), "human_reply": f"Me too {i}!", "split": split, **over})


class Inputs:
    def __init__(self, folder):
        (folder / "dataset").mkdir()
        self.at(folder)

    def at(self, folder):
        self.folder = folder / "dataset"
        self.local, self.replies, self.contexts = (self.folder / "pairs_local.jsonl", folder / "replies.jsonl",
                                                   folder / "contexts.jsonl")

    def write(self, rows, contexts, *, replies=None):
        raw = "".join(json.dumps(r) + "\n" for r in rows).encode()
        self.local.write_bytes(raw)
        (self.folder / "manifest.json").write_text(
            json.dumps({"files": {"pairs_local.jsonl": hashlib.sha256(raw).hexdigest()}}), encoding="utf-8")
        self.contexts.write_bytes(public.contexts_file(contexts))
        said = {c.id: "Yeah, SAME here." for c in contexts} if replies is None else replies
        self.write_replies([{"id": c.id, "context": public.asked(c), "reply": said[c.id]} for c in contexts if c.id in said])

    def write_replies(self, rows):
        self.replies.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def merge(self, **over):
        train, holdouts = pairs.merge(self.local, self.replies, self.contexts, **{"seed": "s", **over})
        return tuple([json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()] for p in (train, holdouts))


@pytest.fixture
def inputs(tmp_path):
    return Inputs(tmp_path)


ROWS = ([row("slot", i) for i in range(40)] + [row("draft", 100 + i, his=i % 5) for i in range(60)]
        + [row("flag", 200 + i) for i in range(4)] + [row("slot", 300 + i, split) for i, split in enumerate(HOLDOUTS)])
CONTEXTS = [context(i) for i in range(56)] + [context(1000 + i, "holdout_speakers") for i in range(8)]


def his_share(train) -> float:
    return sum(r["source"] in ("slot", "draft") for r in train) / len(train)


def test_merge_caps_his_lines_at_a_quarter_of_the_human_side(inputs):
    inputs.write(ROWS, CONTEXTS)
    train, _ = inputs.merge()
    assert his_share(train) == 0.25 and len(train) == 80
    assert sum(r["source"] == "public" for r in train) == 56 and sum(r["source"] == "flag" for r in train) == 4
    # as many different lines of his as fit, not one of them over and over
    assert len({r["human"]["ref"] for r in train if r["source"] in ("slot", "draft")}) == 20


def test_merge_leaves_him_alone_under_the_cap(inputs):
    inputs.write(ROWS[:3], CONTEXTS)
    train, _ = inputs.merge()
    assert sum(r["source"] == "slot" for r in train) == 3


def test_no_row_the_export_holds_out_is_trained_on(inputs):
    inputs.write(ROWS, CONTEXTS)
    train, holdouts = inputs.merge()
    assert {r["split"] for r in train} == {"train"}
    assert Counter(r["split"] for r in holdouts) == {**dict.fromkeys(HOLDOUTS, 1), "holdout_speakers": 8}
    assert not {r["id"] for r in train} & {r["id"] for r in holdouts}


def test_merge_refuses_a_split_or_source_it_does_not_know(inputs):
    for odd in (row("slot", 1, "trian"), {**row("slot", 1), "source": "poll"}, row("slot", 1, channel="gdm:7")):
        inputs.write([*ROWS, odd], CONTEXTS)
        with pytest.raises(Refused):
            inputs.merge()


def test_a_local_row_goes_in_as_it_was_exported(inputs):
    """Its channel is a tag already (tagged again, "dm" would be "discord") and its text is normalized."""
    rows = [row("slot", i, channel=c) for i, c in enumerate(("dm", "whisper", "guild", "party", "raid"))]
    inputs.write(rows, CONTEXTS)
    train, _ = inputs.merge()
    assert sorted((r for r in train if r["source"] == "slot"), key=lambda r: r["id"]) == rows


def test_a_public_pair_is_the_persons_reply_against_the_live_models(inputs):
    inputs.write(ROWS, CONTEXTS)
    train, holdouts = inputs.merge()
    [pair] = [r for r in holdouts if r["id"] == "public:irc_disentanglement:1000"]
    assert (pair["source"], pair["split"], pair["weight"]) == ("public", "holdout_speakers", 1.0)
    assert pair["human"]["text"] == "me too 1000" and pair["bot"]["text"] == "yeah, same here"
    for s in (pair["human"], pair["bot"]):
        assert s["context"] == ["anyone there", "im stuck 1000"] and s["channel"] == "discord"
        assert set(s) == set(side("", "")) and s["words"] == len(s["text"].split()) and s["explicit"] is None
    assert set(pair) == set(ROWS[0]) and pair["human"]["speaker"] != pair["bot"]["speaker"]


def test_merge_is_one_result_for_one_seed_and_one_set_of_inputs(inputs, tmp_path):
    inputs.write(ROWS, CONTEXTS)
    first = [p.read_bytes() for p in pairs.merge(inputs.local, inputs.replies, inputs.contexts, seed="s", out=tmp_path / "1")]
    lines = inputs.replies.read_text(encoding="utf-8").splitlines(keepends=True)
    inputs.replies.write_text("".join(reversed(lines)), encoding="utf-8")   # written as the replies came in
    again = [p.read_bytes() for p in pairs.merge(inputs.local, inputs.replies, inputs.contexts, seed="s", out=tmp_path / "2")]
    other = [p.read_bytes() for p in pairs.merge(inputs.local, inputs.replies, inputs.contexts, seed="t", out=tmp_path / "3")]
    assert first == again and first[0] != other[0] and first[1] == other[1]


@pytest.mark.parametrize("name", ["train.jsonl", "holdouts.jsonl"])
def test_merge_never_writes_over_a_file(inputs, name):
    inputs.write(ROWS, CONTEXTS)
    (inputs.folder / name).write_bytes(b"kept")
    with pytest.raises(Refused):
        inputs.merge()
    assert (inputs.folder / name).read_bytes() == b"kept"
    assert sorted(p.name for p in inputs.folder.iterdir()) == sorted(["manifest.json", "pairs_local.jsonl", name])


@pytest.fixture
def small_gate(monkeypatch):
    """The invented contexts have eight people held out."""
    monkeypatch.setattr(public, "PUBLIC_MIN", 8)


def once(inputs, emit=None, **over):
    return pairs.merge_once(inputs.local, inputs.replies, inputs.contexts,
                            **{"seed": "s", "out": inputs.folder.parent / "run", "emit": emit, **over})


def all_but(n: int) -> dict:
    return {c.id: "Yeah, SAME here." for c in CONTEXTS[n:]}


@pytest.mark.parametrize("held_out, nicks, codes", [
    (8, 21, []), (7, 21, ["few_holdout_pairs_7_of_8"]),
    (8, 22, ["many_left_out_22_of_64"]), (7, 22, ["many_left_out_22_of_64", "few_holdout_pairs_7_of_8"])])
def test_a_run_refuses_a_set_no_picker_should_come_of(inputs, events, small_gate, held_out, nicks, codes):
    """By hand the same set is merged, with a warning. `check` says the same without writing."""
    many = [c for c in CONTEXTS if c.split == "train"][:nicks]
    replies = {c.id: "yeah" for c in CONTEXTS} | {c.id: "[NAME]: yeah" for c in many}
    contexts = CONTEXTS[:56 + held_out] + [context(500 + i) for i in range(8 - held_out)]
    inputs.write(ROWS, contexts, replies=replies | {c.id: "yeah" for c in contexts[56:]})
    run = inputs.folder.parent / "run"
    if codes:
        for attempt in (once, lambda i, emit: pairs.check(i.local, i.replies, i.contexts, seed="s", emit=emit)):
            del events[:]
            with pytest.raises(Refused, match=f"^{codes[0]}$"):
                attempt(inputs, events.emit)
            assert events.warnings() == [c.partition("_7_")[0].partition("_22_")[0] for c in codes]
            assert events[0]["train_public"] and not run.exists()
    else:
        pairs.check(inputs.local, inputs.replies, inputs.contexts, seed="s", emit=events.emit)
        assert not run.exists() and events.warnings() == [] and len(once(inputs)) == 2
    del events[:]
    inputs.merge(emit=events.emit)
    assert len(events.warnings()) == len(codes)


def test_a_run_keeps_the_set_it_merged_whatever_replies_come_later(inputs, events, small_gate):
    inputs.write(ROWS, CONTEXTS, replies=all_but(1))
    paths = once(inputs)
    was = [p.read_bytes() for p in paths]
    inputs.write(ROWS, CONTEXTS)
    assert once(inputs, events.emit) == paths and [p.read_bytes() for p in paths] == was
    assert events == [{"type": "eval", "merged_before": 1}]
    inputs.replies.unlink()
    assert once(inputs) == paths
    inputs.write(ROWS, CONTEXTS)
    assert [p.read_bytes() for p in once(inputs, out=inputs.folder.parent / "2")] != was     # they do change a set


def test_a_run_does_not_go_on_with_a_set_of_other_inputs(inputs, small_gate):
    inputs.write(ROWS, CONTEXTS)
    was = [p.read_bytes() for p in once(inputs)]
    with pytest.raises(Refused, match="merged_from_other_inputs"):
        once(inputs, seed="t")
    inputs.write(ROWS, CONTEXTS[:-1])
    with pytest.raises(Refused, match="merged_from_other_inputs"):
        once(inputs)
    inputs.write(ROWS[:-1], CONTEXTS)
    with pytest.raises(Refused, match="merged_from_other_inputs"):
        once(inputs)
    inputs.write(ROWS, CONTEXTS)
    assert [p.read_bytes() for p in once(inputs)] == was


@pytest.mark.parametrize("name", ["train.jsonl", "holdouts.jsonl"])
def test_a_run_never_takes_or_replaces_a_file_it_did_not_write(inputs, small_gate, name):
    inputs.write(ROWS, CONTEXTS)
    path = inputs.folder.parent / "run" / name
    path.parent.mkdir()
    path.write_bytes(b"kept")
    with pytest.raises(Refused, match="output_exists"):
        once(inputs)
    assert path.read_bytes() == b"kept" and [p.name for p in path.parent.iterdir()] == [name]
    path.unlink()
    for other in once(inputs):
        if other.name != name:
            other.unlink()          # as a stopped merge would leave it, but for its bytes
    path.write_bytes(b"changed")
    with pytest.raises(Refused, match="merged_set_changed"):
        once(inputs)
    assert path.read_bytes() == b"changed"


KILLED = """
import os, sys
sys.path[:0] = sys.argv[1:3]
from pathlib import Path
from leeroy_picker import files, public
from test_pairs import Inputs, once
public.PUBLIC_MIN = 8
real, left = os.replace, [int(sys.argv[4])]
def replace(src, dst):
    if not left[0]:
        os._exit(9)
    left[0] -= 1
    real(src, dst)
files.os.replace = replace
inputs = Inputs.__new__(Inputs)
inputs.at(Path(sys.argv[3]))
once(inputs)
"""


@pytest.mark.parametrize("placed", [0, 1, 2])
def test_a_merge_killed_between_its_files_is_made_again(inputs, small_gate, tmp_path, placed):
    """Killed for real, so nothing tidies up. Another reply has come before the next go."""
    inputs.write(ROWS, CONTEXTS, replies=all_but(1))
    tests = Path(__file__).parent
    done = subprocess.run([sys.executable, "-c", KILLED, str(tests), str(tests.parent), str(tmp_path), str(placed)],
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, timeout=60)
    run = tmp_path / "run"
    assert done.returncode == 9 and not (run / "holdouts.jsonl").exists()
    assert (run / "train.jsonl").exists() == (placed == 2)
    inputs.write(ROWS, CONTEXTS)
    whole = [p.read_bytes() for p in once(inputs, out=tmp_path / "whole")]
    assert [p.read_bytes() for p in once(inputs)] == whole and [p.read_bytes() for p in once(inputs)] == whole
    assert not list(run.glob("*.new"))


def test_merge_writes_both_files_or_none(inputs, monkeypatch):
    from leeroy_picker import files
    inputs.write(ROWS, CONTEXTS)
    real, calls = files.os.replace, []

    def second_fails(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError
        real(src, dst)
    monkeypatch.setattr(files.os, "replace", second_fails)
    with pytest.raises(OSError):
        inputs.merge()
    assert sorted(p.name for p in inputs.folder.iterdir()) == ["manifest.json", "pairs_local.jsonl"]


def test_merge_keeps_twitch_under_its_share_of_the_public_pairs(inputs):
    contexts = [*CONTEXTS, *(context(2000 + i, "train", "twitchchat") for i in range(90)),
                *(context(3000 + i, "holdout_speakers", "twitchchat") for i in range(90))]
    inputs.write(ROWS, contexts)
    for rows, irc in zip(inputs.merge(), (56, 8)):
        by = Counter(r["id"].split(":")[1] for r in rows if r["source"] == "public")
        assert by == {"irc_disentanglement": irc, "twitchchat": irc // 4}


def test_merge_leaves_out_contexts_without_a_usable_reply_and_counts_them(inputs, events):
    inputs.write(ROWS, CONTEXTS)
    kept = [json.loads(line) for line in inputs.replies.read_text(encoding="utf-8").splitlines()]
    kept[0]["reply"], kept[1]["context"] = " ?! ", "of other lines"
    inputs.write_replies(kept[:-1])
    train, holdouts = inputs.merge(emit=events.emit)
    assert sum(r["source"] == "public" for r in train) == 54 and sum(r["source"] == "public" for r in holdouts) == 7
    left_out = {k.removeprefix("left_out_"): v for k, v in events[0].items() if k.startswith("left_out_")}
    assert left_out == {"no_reply": 2, "human_nick": 0, "human_empty": 0, "model_nick": 0, "model_think": 0,
                        "model_empty": 1, "twitch_share": 0,
                        "his_share": 100 - sum(r["source"] in ("slot", "draft") for r in train)}


def test_one_rule_of_form_holds_for_both_sides_of_a_public_pair(inputs, events):
    """If it held for the people only, an opening nick would give the model away."""
    said = {c.id: "Yeah, SAME here." for c in CONTEXTS}
    ids = list(said)
    said |= {ids[0]: "[NAME]: yeah", ids[1]: "@[name] yeah", ids[2]: "<think>hm</think>[NAME] yeah",
             ids[3]: "yeah <think>and", ids[4]: "<think>hm</think>\nYeah, [NAME]!", ids[-1]: "[NAME], yeah"}
    people = [CONTEXTS[5], CONTEXTS[-2]]
    contexts = [context(int(c.id.partition(":")[2]), c.split, human_reply="[NAME], me too") if c in people else c
                for c in CONTEXTS]
    inputs.write(ROWS, contexts, replies=said)
    train, holdouts = inputs.merge(emit=events.emit)
    public_rows = {r["id"].partition(":")[2]: r for r in train + holdouts if r["source"] == "public"}
    assert public_rows.keys() == set(ids) - {*ids[:4], ids[5], ids[-1], ids[-2]}
    assert public_rows[ids[4]]["bot"]["text"] == "yeah, [NAME]"
    assert events[0]["left_out_model_nick"] == 4 and events[0]["left_out_model_think"] == 1
    assert events[0]["left_out_human_nick"] == 2 and events[-1]["few_holdout_pairs"] == 6


def test_merge_reports_counts_and_warns_about_few_held_out(inputs, events):
    inputs.write(ROWS, CONTEXTS)
    inputs.merge(emit=events.emit)
    counts = events[0]
    assert counts["train_public"] == 56 and counts["holdouts_holdout_speakers"] == 8 and counts["his_share"] == 0.25
    assert events[1:] == [{"type": "eval", "few_holdout_pairs": 8, "gate_needs": 200}]
    assert not any(text in json.dumps(events) for text in ("typed", "stuck", "same here"))


def test_merge_reports_how_long_either_side_of_the_public_pairs_is(inputs, events):
    """The gap is what a picker could learn instead of tone. "me too 7" has three words."""
    said = {c.id: "well, I had the very same one" if i % 3 else "same" for i, c in enumerate(CONTEXTS)}
    inputs.write(ROWS, CONTEXTS, replies=said)
    inputs.merge(emit=events.emit)
    assert (events[0]["public_words_human"], events[0]["public_words_model"]) == (3, 7)


def test_enough_held_out_pairs_give_no_warning(inputs, events):
    inputs.write(ROWS, [context(i) for i in range(300)] + [context(1000 + i, "holdout_speakers") for i in range(200)])
    inputs.merge(emit=events.emit)
    assert events.warnings() == []


def test_merge_refuses_a_changed_or_unfinished_dataset(inputs):
    inputs.write(ROWS, CONTEXTS)
    inputs.local.write_bytes(inputs.local.read_bytes() + b"\n")
    with pytest.raises(Refused):
        inputs.merge()
    (inputs.folder / "manifest.json").unlink()
    with pytest.raises(Refused):
        inputs.merge()


def test_merge_refuses_a_speaker_on_both_sides_and_a_set_without_public_pairs(inputs):
    inputs.write(ROWS, [*CONTEXTS, context(7000, "holdout_speakers", speaker=CONTEXTS[0].speaker)])
    with pytest.raises(Refused):
        inputs.merge()
    inputs.write(ROWS, CONTEXTS, replies={})
    with pytest.raises(Refused):
        inputs.merge()


def test_nothing_is_written_into_a_git_checkout_but_its_picker_data(inputs, tmp_path):
    inputs.write(ROWS, CONTEXTS)
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(Refused):
        inputs.merge(out=tmp_path / "repo" / "picker" / "x")
    assert len(inputs.merge(out=tmp_path / "repo" / "picker-data" / "datasets" / "x")) == 2
