"""The trainer. What needs torch runs on a tiny random model on the CPU, and only with `-m model`."""
import json
import math
import random
from collections import Counter

import pytest

from leeroy_picker import score, train
from leeroy_picker.files import Failed, Refused, jsonl, sha256
from leeroy_picker.train import Config, bt_loss

from conftest import check_event
from test_pairs import side

FILLER = ("ok", "sure", "mage", "ready", "pull", "mana", "heal", "tank", "food", "later", "again", "nice")


def test_loss_is_weighted_bradley_terry():
    assert bt_loss(2.0, 0.0, 3.0) == pytest.approx(3 * -math.log(1 / (1 + math.exp(-2.0))))
    assert bt_loss(-1000.0, 1000.0, 1.0) == 2000 and bt_loss(1000.0, -1000.0, 1.0) == 0
    assert bt_loss(0.0, 2.0, 1.0) > bt_loss(0.0, 0.0, 1.0) > bt_loss(2.0, 0.0, 1.0)


def test_the_defaults_are_the_plans():
    assert Config() == Config(max_len=192, epochs=3, lr=2e-5, batch=32, bf16=True, seed=1234, checkpoint_every_min=10.0)


def test_the_rate_warms_up_and_falls_to_nothing():
    rates = [train.lr_at(i, 100, 2e-5) for i in range(100)]
    assert max(rates) == rates[9] == 2e-5 and rates[:10] == sorted(rates[:10]) and rates[0] == pytest.approx(2e-6)
    assert rates[9:] == sorted(rates[9:], reverse=True) and 0 < rates[-1] < 1e-6
    assert train.lr_at(0, 1, 1.0) == 1.0


def test_every_epoch_reads_every_pair_once_in_an_order_of_its_own():
    lengths = [random.Random(i).randint(5, 192) for i in range(1000)]
    first, again, second = (train.batches(lengths, 32, seed=1, epoch=e) for e in (0, 0, 1))
    assert first == again != second
    for got in (first, second):
        assert sorted(i for b in got for i in b) == list(range(1000)) and max(map(len, got)) == 32
    spread = lambda some: sum(max(lengths[i] for i in b) - min(lengths[i] for i in b) for b in some) / len(some)
    assert spread(first) < 30       # little of a batch is padding


def pair(i: int, split="train", source="slot", *, human="lol", bot="honestly", weight=1.0) -> dict:
    rng = random.Random(i)

    def line(word):
        said = rng.choices(FILLER, k=rng.randint(2, 6))
        said.insert(rng.randint(0, len(said)), word)
        return " ".join(said)
    return {"id": f"{source}:{split}:{i}", "source": source, "human": side(f"h:{i}", line(human)),
            "bot": side(f"b:{i}", line(bot)), "weight": weight, "split": split, "context_crosses_cut": False}


class Set:
    def __init__(self, folder, n=200):
        self.train, self.holdouts, self.manifest = (folder / n for n in ("train.jsonl", "holdouts.jsonl", "manifest.json"))
        self.out = folder / "trained"
        self.manifest.write_text("{}", encoding="utf-8")
        self.write([pair(i) for i in range(n)], [pair(1000 + i, s, src) for i in range(20) for s, src in (
            ("after_cut", "slot"), ("holdout_speakers", "public"))])

    def write(self, rows, held):
        self.train.write_bytes(jsonl(rows))
        self.holdouts.write_bytes(jsonl(held))


@pytest.fixture
def pairs_set(tmp_path):
    return Set(tmp_path)


def run(s: Set, base, emit=check_event, cfg=Config(), **over):
    return train.train(cfg, **{"base": base, "train": s.train, "holdouts": s.holdouts, "out": s.out, "emit": emit,
                               "device": "cpu", **over})


def test_nothing_trains_on_what_is_held_out(pairs_set, tmp_path):
    """By its name, by its marks under another name, or by one row of it among the others."""
    renamed = tmp_path / "pairs.jsonl"
    renamed.write_bytes(pairs_set.holdouts.read_bytes())
    upper = tmp_path / "x" / "HOLDOUTS.jsonl"
    upper.parent.mkdir()
    upper.write_bytes(pairs_set.train.read_bytes())
    for path in (pairs_set.holdouts, renamed, upper):
        with pytest.raises(Refused, match="training_on_holdouts"):
            run(pairs_set, tmp_path, train=path)
    held = pair(1000, "after_cut")
    for sneaked in (held, {**held, "split": "train"}):
        pairs_set.write([*(pair(i) for i in range(5)), sneaked], [held])
        with pytest.raises(Refused, match="training_on_holdouts"):
            run(pairs_set, tmp_path)
    assert not pairs_set.out.exists()


def test_an_empty_training_set_is_refused(pairs_set, tmp_path):
    pairs_set.write([], [pair(1, "after_cut")])
    with pytest.raises(Refused, match="no_train_pairs"):
        run(pairs_set, tmp_path)


def trained(s: Set, base, cfg=Config()):
    """What `train` leaves, without its weights."""
    s.out.mkdir()
    (s.out / "version.json").write_text(json.dumps({"version": "v", **train.inputs(cfg, base, s.train, s.holdouts, s.manifest)}),
                                        encoding="utf-8")


def test_a_model_that_is_there_is_kept_and_never_another_ones(pairs_set, tmp_path, events):
    base = tmp_path / "base"
    base.mkdir()
    (base / "config.json").write_text("{}")
    trained(pairs_set, base)
    assert run(pairs_set, base, events.emit) == pairs_set.out and events == [{"type": "eval", "trained_before": 1}]
    run(pairs_set, base, cfg=Config(checkpoint_every_min=1))        # when it is saved is no part of it
    with pytest.raises(Refused, match="output_exists"):
        run(pairs_set, base, cfg=Config(epochs=2))
    pairs_set.write([pair(i) for i in range(5)], [pair(1000, "after_cut")])
    with pytest.raises(Refused, match="output_exists"):
        run(pairs_set, base)


def test_a_model_never_goes_into_a_checkout(pairs_set, tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(Refused, match="output_in_git_checkout"):
        run(pairs_set, tmp_path, out=tmp_path / "repo" / "trained")


# -- on a tiny model ---------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def tiny(tmp_path_factory):
    """A base folder with the files the real one has, in half precision as they are there."""
    import io

    import sentencepiece
    import torch
    from transformers import DebertaV2Config, DebertaV2ForMaskedLM
    base, spm = tmp_path_factory.mktemp("base"), io.BytesIO()
    said = [" ".join(random.Random(i).choices((*FILLER, "lol", "honestly", "hello", "there", "dm", "guild"), k=6)) + " [ ] |"
            for i in range(300)]
    sentencepiece.SentencePieceTrainer.train(
        sentence_iterator=iter(said), model_writer=spm, vocab_size=60, hard_vocab_limit=False, model_type="unigram", minloglevel=2,
        pad_id=0, bos_id=1, eos_id=2, unk_id=3, pad_piece="[PAD]", bos_piece="[CLS]", eos_piece="[SEP]", unk_piece="[UNK]")
    (base / "spm.model").write_bytes(spm.getvalue())
    (base / "tokenizer_config.json").write_text('{"do_lower_case": false, "vocab_type": "spm"}', encoding="utf-8")
    torch.manual_seed(0)
    model = DebertaV2ForMaskedLM(DebertaV2Config(
        vocab_size=64, hidden_size=32, num_hidden_layers=2, num_attention_heads=4, intermediate_size=64,
        relative_attention=True, position_buckets=32, norm_rel_ebd="layer_norm", share_att_key=True,
        pos_att_type=["p2c", "c2p"], position_biased_input=False, type_vocab_size=0, pooler_hidden_size=32,
        max_position_embeddings=512, layer_norm_eps=1e-7)).half()
    model.config.save_pretrained(base)
    torch.save(model.state_dict(), base / "pytorch_model.bin")
    return base


FAST = Config(epochs=6, lr=3e-3, batch=16, checkpoint_every_min=60.0)


def weights(folder) -> bytes:
    return (folder / "model.safetensors").read_bytes()


@pytest.mark.model
def test_tiny_train_step(tiny, pairs_set, events):
    from safetensors import safe_open
    out = run(pairs_set, tiny, events.emit, FAST)
    assert out == pairs_set.out and {p.name for p in out.iterdir()} == {
        "config.json", "model.safetensors", "tokenizer.json", "version.json"}
    about = json.loads((out / "version.json").read_text(encoding="utf-8"))
    assert about["version"] == f"deberta-v3-base-{sha256(out / 'model.safetensors')[:12]}"
    assert (about["trained_on"], about["public"]) == (sha256(pairs_set.manifest), sha256(pairs_set.holdouts))
    assert events[0] == {"type": "loaded", "pairs": 200, "holdouts": 40, "steps": 78, "cut_share": 0.0}
    last = [e for e in events if "auc_after_cut" in e]
    assert len(last) == 6 and last[-1]["auc_after_cut"] > 0.95 and last[-1]["auc_holdout_speakers"] > 0.95
    assert last[-1]["n_after_cut"] == 20 and any(e["type"] == "step" for e in events)
    with safe_open(out / "model.safetensors", "pt") as f:
        assert {str(f.get_tensor(k).dtype) for k in f.keys()} == {"torch.float32"}
    assert [p.name for p in out.parent.iterdir() if p.name.startswith("trained")] == ["trained"]


@pytest.mark.model
def test_a_stopped_training_goes_on_to_the_same_weights(tiny, pairs_set, tmp_path):
    pairs_set.write([pair(i) for i in range(60)], [pair(1000, "after_cut")])
    whole = weights(run(pairs_set, tiny, cfg=FAST, out=tmp_path / "whole"))

    class Login(Exception):
        pass
    seen = []

    def emit(event):
        seen.append(check_event_or_checkpoint(event))
        if event["type"] == "checkpoint" and event["step"] == 10:
            raise Login
    every = Config(**{**vars(FAST), "checkpoint_every_min": 0.0})
    with pytest.raises(Login):
        run(pairs_set, tiny, emit, every)
    assert not pairs_set.out.exists()
    del seen[:]
    assert weights(run(pairs_set, tiny, seen.append, cfg=FAST)) == whole
    assert seen[0]["type"] == "loaded" and seen[1] == {"type": "eval", "resumed_at": 10}


def check_event_or_checkpoint(event):
    if event["type"] != "checkpoint":
        return check_event(event)
    assert set(event) == {"type", "step", "path"} and type(event["step"]) is int and type(event["path"]) is str
    return event


@pytest.mark.model
def test_a_checkpoint_of_other_pairs_is_not_gone_on_with(tiny, pairs_set, events):
    def stop(event):
        if event["type"] == "checkpoint":
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        run(pairs_set, tiny, stop, Config(**{**vars(FAST), "checkpoint_every_min": 0.0}))
    pairs_set.write([pair(i) for i in range(40)], [pair(1000, "after_cut")])
    run(pairs_set, tiny, events.emit, Config(epochs=1, batch=16))
    assert not any("resumed_at" in e for e in events) and events[0]["pairs"] == 40


@pytest.mark.model
def test_a_loss_that_is_no_number_and_a_full_gpu_end_the_training(tiny, pairs_set, monkeypatch):
    import torch
    from transformers import DebertaV2ForSequenceClassification
    with pytest.raises(Failed) as failed:
        run(pairs_set, tiny, cfg=Config(epochs=3, lr=1e30, batch=16))
    assert failed.value.code == "nan_loss"

    def full(*args, **kw):
        raise torch.OutOfMemoryError
    monkeypatch.setattr(DebertaV2ForSequenceClassification, "forward", full)
    with pytest.raises(Failed) as failed:
        run(pairs_set, tiny)
    assert failed.value.code == "oom" and not pairs_set.out.exists()


@pytest.mark.model
def test_a_base_without_all_its_weights_is_refused(tiny, pairs_set, tmp_path):
    import shutil

    import torch
    base = tmp_path / "base"
    shutil.copytree(tiny, base)
    state = torch.load(base / "pytorch_model.bin")
    del state["deberta.encoder.layer.1.output.dense.weight"]
    torch.save(state, base / "pytorch_model.bin")
    with pytest.raises(Refused, match="base_incomplete"):
        run(pairs_set, base)


@pytest.mark.model
def test_training_waits_for_a_gpu(tiny, pairs_set, monkeypatch):
    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    with pytest.raises(Refused, match="no_gpu"):
        run(pairs_set, tiny, device="cuda")


@pytest.mark.model
def test_the_trained_loss_is_bt_loss():
    import torch
    human, bot, weight = [2.0, -1.0, 0.0], [0.0, 3.0, 0.0], [3.0, 1.0, 1.0]
    got = train.batch_loss(torch, torch.tensor(human + bot), torch.tensor(weight))
    assert float(got) == pytest.approx(sum(map(bt_loss, human, bot, weight)) / 3)


def test_the_export_is_checked_with_as_many_tokens_as_the_model_was_trained_with(tmp_path, monkeypatch):
    (tmp_path / "version.json").write_text('{"max_len": 64}', encoding="utf-8")
    made = []
    monkeypatch.setattr(train, "Encoder", lambda path, max_len=192: made.append((path, max_len)) or (lambda lines: [[1]]))
    monkeypatch.setattr(train, "_torch", lambda: None)
    monkeypatch.setattr(train, "load_model", lambda folder: None)
    monkeypatch.setattr(train, "_scores", lambda *args, size: [0.5])
    assert train.encoded_scores(tmp_path, [([], "dm", "ok")]) == [0.5] and made == [(tmp_path / "tokenizer.json", 64)]


# -- what both the trainer and the server read ----------------------------------------------------------

@pytest.fixture
def tokenizers(tiny, tmp_path):
    ours = train.tokenizer(tiny)
    ours.save(str(tmp_path / "tokenizer.json"))
    import sentencepiece
    from transformers import DebertaV2Tokenizer
    pieces = sentencepiece.SentencePieceProcessor(model_file=str(tiny / "spm.model"))
    theirs = DebertaV2Tokenizer(vocab=[(pieces.id_to_piece(i), pieces.get_score(i)) for i in range(pieces.get_piece_size())])
    return score.Encoder(tmp_path / "tokenizer.json"), theirs, pieces


LINES = [(["hello there", "ready lol"], "dm", "sure [NAME] nice"), ([], "guild", "ok"), (["hello"], "dm", "?"),
         (["caf\u00e9 \u2028 again", "\u2665  lol"], "guild", "na\u00efve \u2026 ok"),
         (["mana heal tank food " * 20, "mana heal " * 10], "guild", "later nice"),
         (["mana heal " * 100], "dm", "ok sure " * 20), (["hello there " * 30], "dm", "ok sure " * 900),
         (["na\u00efve \U0001f600 " * 60 + "honestly"], "dm", "ok")]
ASKED = [(context, channel, [reply]) for context, channel, reply in LINES]


@pytest.mark.model
def test_the_server_reads_the_ids_the_tokenizer_of_the_trainer_gives(tokenizers):
    """Those of transformers for what `fit` leaves, which is all of it but for the last four."""
    ours, theirs, pieces = tokenizers
    each, cut = ours.encode(ASKED)
    ids = [ids for [ids] in each]
    for (context, channel, reply), got in zip(LINES, ids):
        first, [left] = ours.fit(context, channel, [reply])
        assert list(got) == theirs(first, left)["input_ids"] and len(got) <= 192
    for (context, channel, reply), got in zip(LINES[:4], ids):
        assert list(got) == theirs(score.first_text(context, channel), reply)["input_ids"]
    assert cut == 4 and ours.encode(ASKED[:4])[1] == 0 and ours(LINES) == ids
    assert ours.fit(LINES[-1][0], "dm", ["ok"])[0].endswith("\U0001f600 honestly")
    assert list(ids[0]) == [1, *pieces.encode("[dm] hello there | ready lol"), 2, *pieces.encode("sure [NAME] nice"), 2]
    assert ours(LINES[1:2]) == ids[1:2]


@pytest.mark.model
def test_the_end_of_the_newest_line_is_always_read(tokenizers):
    ours, _, pieces = tokenizers
    new = "tank heal mana food " * 8 + "honestly"
    assert len(pieces.encode(new)) in range(100, 189)
    newest, tag = pieces.encode(new), pieces.encode("[dm]")
    for context in (["food later again nice " * 27, new], [new], ["ok", "food later " * 60, new]):
        [ids] = ours([(context, "dm", "ok sure")])
        assert list(ids)[1:] == [*tag, *newest, 2, *pieces.encode("ok sure"), 2]        # the older ones are gone, whole
    for context, reply in ((["ok", new * 5], "ok sure"), ([new], "ok sure " * 900), (["ok", new], "lol " * 185)):
        [ids] = ours([(context, "dm", reply)])
        at = list(ids).index(2)
        first = list(ids)[1:at]
        assert first[:len(tag)] == tag and first[-score.CONTEXT_MIN:] == newest[-score.CONTEXT_MIN:] and len(ids) > 180


@pytest.mark.model
def test_compared_replies_are_read_after_the_same_lines(tokenizers):
    ours, _, pieces = tokenizers
    lines = ["tank heal mana food " * 3 + word for word in ("again", "later", "nice", "honestly")]
    drafts = ["ok", "ok sure " * 3, "mana heal " * 8]
    before = lambda ids: list(ids)[:list(ids).index(2)]
    alone = [before(ours([(lines, "dm", d)])[0]) for d in drafts]
    assert len(set(map(tuple, alone))) > 1
    [together], cut = ours.encode([(lines, "dm", drafts)])
    assert [before(ids) for ids in together] == [alone[-1]] * 3 and cut == 3
    assert [list(ids)[len(alone[-1]) + 1:-1] for ids in together] == [pieces.encode(d) for d in drafts]


def test_a_pair_is_trained_on_as_it_will_be_scored():
    """Both replies to the same lines go to the encoder as one request, others each with their own."""
    rows = [pair(0), pair(1), pair(2)]
    rows[1]["bot"]["context"] = ["another one"]
    rows[2]["bot"]["channel"] = "guild"
    seen = []

    class Words:
        def encode(self, asked):
            seen.extend(asked)
            return [[[len(r.split())] for r in replies] for _, _, replies in asked], 1
    ids, cut = train._encode(Words(), rows)
    text = lambda i, side: rows[i][side]["text"]
    assert [replies for _, _, replies in seen] == [
        [text(0, "human"), text(0, "bot")], [text(1, "human")], [text(1, "bot")], [text(2, "human")], [text(2, "bot")]]
    assert seen[2][:2] == (["another one"], "dm") and seen[4][:2] == (["hello there"], "guild") and cut == 1
    assert [list(i) for i in ids] == [[len(text(i, side).split())] for side in ("human", "bot") for i in range(3)]


@pytest.mark.model
def test_every_shortened_side_is_counted(tiny, pairs_set, events):  # noqa: F811
    """One that lost a whole line is far from 192 tokens."""
    rows = [pair(i) for i in range(16)]
    for r in rows[:4]:
        r["human"]["context"] = ["mana heal tank food " * 30, "hello"]
    rows[0]["bot"]["context"] = rows[0]["human"]["context"]
    pairs_set.write(rows, [pair(1000, "after_cut")])
    run(pairs_set, tiny, events.emit, Config(epochs=1, batch=16))
    assert events[0]["cut_share"] == round(5 / 32, 4)
