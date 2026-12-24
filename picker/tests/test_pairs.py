import hashlib
import json
from collections import Counter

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
        self.folder = folder / "dataset"
        self.folder.mkdir()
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


def test_merge_may_find_the_files_it_would_write(inputs):
    """A training that is started again merges again; files of other inputs are still another set's."""
    inputs.write(ROWS, CONTEXTS)
    first = inputs.merge()
    with pytest.raises(Refused, match="output_exists"):
        inputs.merge()
    assert inputs.merge(again=True) == first
    (inputs.folder / "holdouts.jsonl").unlink()
    assert inputs.merge(again=True) == first
    with pytest.raises(Refused, match="output_exists"):
        inputs.merge(again=True, seed="t")
    assert inputs.merge(again=True) == first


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
