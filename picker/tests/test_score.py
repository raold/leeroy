"""The scorer and its file. The ONNX model itself is tried with `-m model`, where onnxruntime is there."""
import json
import re
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from leeroy_picker import onnx_export, score
from leeroy_picker.files import Failed, Refused, jsonl, sha256

from test_pairs import side
from test_train import LINES, FAST, Set, pairs_set, run, tiny  # noqa: F401 (fixtures)

GOLDEN = Path(__file__).with_name("fixtures") / "scores_golden.jsonl"
# what tests/turing/test_picker_prepare.py expects of the mind's digest of the same folder
FOLDER = {"model.int8.onnx": b"an onnx model", "tokenizer.json": b"its tokenizer", "more/a.txt": b""}
DIGEST = "dded8c1517b4b35567aa549cf3b504d4902022b4c08effb4e3e95c57552e3118"


class FakeScorer:
    """Higher for more words, in order; keeps what it was asked."""
    version, sha256 = "deberta-v3-base-0123456789ab", "ab" * 32

    def __init__(self, folder):
        self.folder, self.asked = Path(folder).resolve(), []

    def score(self, context, channel, drafts):
        assert channel in ("dm", "discord", "whisper", "guild") and all(type(x) is str for x in (*context, *drafts))
        self.asked.append(list(drafts))
        return [len(d.split()) + 0.25 * len(context) for d in drafts]


def held(ident, source, split, human, bot, channel="dm"):
    return {"id": ident, "source": source, "human": side("h", human, channel), "bot": side("b", bot, channel),
            "weight": 1.0, "split": split, "context_crosses_cut": False}


def said(text, channel="whisper"):
    return {"context": ["hello there"], "channel": channel, "text": text}


ROWS = [held("slot:c:1", "slot", "after_cut", "one two", "one"),
        held("draft:b:2", "draft", "gate_only", "one", "one two three"),
        held("flag:3", "flag", "holdout_flags", "one", "two"),
        held("public:irc:1:2", "public", "holdout_speakers", "one two", "one two three", "discord")]
JUDGED = [{"id": "j1:2026-12-20:n1", "source": "j1", "kind": "negative", "human": said("one"), "bot": said("one two")},
          {"id": "j1:2026-12-20:p1", "source": "j1", "kind": "positive", "human": said("one two"), "bot": said("one")},
          {"id": "j2:20261201:1", "source": "j2", "human": said("one two three")},
          {"id": "j2:20261201:2", "source": "j2", "bot": said("one")}]


class Files:
    def __init__(self, folder):
        self.model, self.rows, self.judged, self.manifest, self.out = (folder / n for n in (
            "onnx", "holdouts.jsonl", "judged.jsonl", "manifest.json", "scores.jsonl"))
        self.model.mkdir()
        self.rows.write_bytes(jsonl(ROWS))
        self.judged.write_bytes(jsonl(JUDGED))
        self.manifest.write_text("{}", encoding="utf-8")
        self.says(trained_on=sha256(self.manifest), public=sha256(self.rows))

    def says(self, **what):
        (self.model / "version.json").write_text(json.dumps({"version": FakeScorer.version, **what}), encoding="utf-8")

    def score(self, **over):
        return score.score_file(self.model, self.rows, self.out,
                                **{"judged": self.judged, "manifest": self.manifest, **over})

    def lines(self):
        return [json.loads(line) for line in self.out.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def files(tmp_path, monkeypatch):
    f = Files(tmp_path)
    f.scorers = []

    def load(model, *, threads):
        f.scorers.append(FakeScorer(model))
        return f.scorers[-1]
    monkeypatch.setattr(score, "Scorer", load)
    return f


def test_the_scores_file_is_the_one_the_gate_reads(files):
    """The golden file is read by the mind's pickergate.read_scores in its own tests."""
    assert files.score() == files.out
    head, *rows = files.lines()
    golden, *golden_rows = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines()]
    assert rows == golden_rows
    assert head["model"] == str(files.model.resolve()) and head["sha256"] == FakeScorer.sha256
    assert (head["dataset"], head["trained_on"], head["public"]) == (sha256(files.manifest),) * 2 + (sha256(files.rows),)
    assert head["rows"] == {"local": 3, "public": 1, "j1": 2, "j2": 2}
    assert (head["latency"]["runs"], head["latency"]["drafts"]) == (300, 3)
    assert 0 <= head["latency"]["p50_ms"] <= head["latency"]["p99_ms"]
    same = ("model", "latency", "dataset", "trained_on", "public")
    assert {k: v for k, v in head.items() if k not in same} == {k: v for k, v in golden.items() if k not in same}
    assert head.keys() == golden.keys() and head["latency"].keys() == golden["latency"].keys()


def test_the_wait_is_measured_on_three_drafts_of_held_out_pairs(files):
    files.score(judged=None)
    threes = [d for d in files.scorers[0].asked if len(d) == 3]
    assert len(threes) == 301 and set(sum(threes[1:], [])) == {"one", "two", "one two three"}   # the first warms up
    assert files.lines()[0]["rows"] == {"local": 3, "public": 1, "j1": 0, "j2": 0}


def test_percentiles_are_the_minds():
    assert score.percentile(list(range(1, 301)), 0.99) == 297 and score.percentile([5.0], 0.5) == 5.0


def test_a_model_is_scored_on_its_own_holdouts_only(files):
    """The gate would refuse them too, ten minutes later."""
    for says, why in (({"trained_on": "0" * 64, "public": sha256(files.rows)}, "trained_on_another_dataset"),
                      ({"trained_on": sha256(files.manifest), "public": "0" * 64}, "holdouts_of_another_model")):
        files.says(**says)
        with pytest.raises(Refused, match=why):
            files.score()
    files.rows.write_bytes(jsonl([*ROWS, held("slot:c:9", "slot", "train", "one", "two")]))
    files.says(trained_on=sha256(files.manifest), public=sha256(files.rows))
    with pytest.raises(Refused, match="not_holdouts"):
        files.score()
    assert not files.out.exists() and files.scorers == []


def test_scores_that_are_there_are_kept_and_never_another_models(files, monkeypatch):
    first = files.score().read_bytes()
    assert files.score().read_bytes() == first and files.scorers[-1].asked == []
    files.judged.write_bytes(jsonl(JUDGED[:1]))
    with pytest.raises(Refused, match="output_exists"):
        files.score()
    files.judged.write_bytes(jsonl(JUDGED))
    monkeypatch.setattr(FakeScorer, "sha256", "cd" * 32)
    with pytest.raises(Refused, match="output_exists"):
        files.score()
    assert files.out.read_bytes() == first


def folder_with(path, files):
    for name, raw in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(raw)
    return path


def test_a_folders_digest_is_the_minds(tmp_path):
    assert score.digest(folder_with(tmp_path / "m", FOLDER)) == DIGEST


def test_a_model_that_is_not_the_one_its_version_names_is_not_loaded(tmp_path):
    folder = folder_with(tmp_path / "m", FOLDER)
    for about in ({"version": "v", "sha256": "0" * 64}, {"version": "v"}):
        (folder / "version.json").write_text(json.dumps(about), encoding="utf-8")
        with pytest.raises(Refused, match="model_changed"):
            score.Scorer(folder)


def test_what_is_read_before_the_reply():
    assert score.first_text(["hello there", "ready?"], "dm") == "[dm] hello there | ready?"
    assert score.first_text([], "guild") == "[guild] "


def test_the_latency_is_in_milliseconds(monkeypatch):
    """The gate's bar is 150 of them: in seconds every picker would pass it."""
    monkeypatch.setattr(score, "LATENCY_RUNS", 20)
    took = score.latency(lambda context, channel, drafts: time.sleep(0.03),
                         [{"context": ["hello there"], "channel": "dm", "text": "one"}])
    assert 25 <= took["p50_ms"] <= took["p99_ms"] < 3000


# -- what is left of a context that is too long --------------------------------------------------------

def words(text: str) -> list[tuple[int, int]]:
    """A tokenizer: every word is a token, but a mask is three."""
    out = []
    for m in re.finditer(r"\S+", text):
        at = m.start()
        for part in re.split(r"(\[|\])", m[0]) if score.MASK.search(m[0]) else [m[0]]:
            if part:
                out.append((at, at + len(part)))
                at += len(part)
    return out


def said_in(word: str, n: int) -> str:
    return " ".join(f"{word}{i}" for i in range(n))


def fitted_for(context, replies, channel="dm"):
    first, replies = score.fit(context, channel, replies, words)
    assert max(len(words(first)) + len(words(r)) for r in replies) <= 192 - 3 and first.startswith(f"[{channel}] ")
    return first.removeprefix(f"[{channel}] "), replies


def fitted(context, reply, channel="dm"):
    context, [reply] = fitted_for(context, [reply], channel)
    return context, reply


def test_what_fits_is_left_alone():
    old, new = said_in("old", 90), said_in("new", 90)
    assert fitted([old, new], said_in("r", 7)) == (f"{old} | {new}", said_in("r", 7))       # 189 with the tag and the bar
    assert fitted([], said_in("r", 188)) == ("", said_in("r", 188))


def test_the_older_lines_go_first_and_whole():
    """The newest line is the one that is answered."""
    old, new = said_in("old", 110), said_in("new", 110)
    assert fitted([old, new], "sure") == (new, "sure")
    a, b, c, d = (said_in(x, 60) for x in "abcd")
    assert fitted([a, b, c, d], "sure") == (f"{b} | {c} | {d}", "sure")
    a, b, c = (said_in(x, 62) for x in "abc")
    assert fitted(["short", a, b, c], "sure") == (f"{b} | {c}", "sure")     # no short one from before a gap


def test_a_newest_line_that_is_too_long_itself_keeps_its_end():
    new = said_in("new", 300)
    kept, reply = fitted(["an older one", new], "sure thing")
    assert reply == "sure thing" and new.endswith(" " + kept) and len(kept.split()) == 186


def test_a_reply_that_leaves_no_room_is_cut_and_the_end_of_the_newest_line_stays():
    new = said_in("new", 40)
    for n in (150, 172, 180, 188, 189, 400):
        reply = said_in("r", n)
        kept, left = fitted(["an older one", new], reply)
        assert new.endswith(kept) and len(kept.split()) >= score.CONTEXT_MIN and reply.startswith(left)
        assert len(kept.split()) + len(left.split()) == 188
    assert fitted(["an older one", "ok"], said_in("r", 400)) == ("ok", said_in("r", 187))   # a short one takes no more
    assert fitted([], said_in("r", 400)) == ("", said_in("r", 188))


def test_no_mask_is_cut_in_two():
    for shift in range(6):
        filler = " ".join(["ok"] * shift)
        kept, reply = fitted([f"{'[NAME] at [PLACE] ' * 60}{filler}".strip()], "sure")
        assert set(kept.split()) <= {"[NAME]", "at", "[PLACE]", "ok"} and len(words(kept)) >= 180
        kept, reply = fitted(["hello there"], f"{filler} {'[GUILD] ' * 100}".strip())
        assert kept == "hello there" and set(reply.split()) <= {"[GUILD]", "ok"} and len(words(reply)) >= 180


def test_a_word_that_is_more_tokens_once_cut_still_fits():
    """A piece of a word is read as a word of its own: "abcd" is two tokens here, and so is its "cd"."""
    def spelled(text):
        return [span for a, b in words(text) for span in (
            [(a, a + 2), (a + 2, b)] if text[a:b] == "abcd" else [(i, i + 1) for i in range(a, b)])]
    line = " ".join(["abcd"] * 100)
    for reply in ("sure", "surely"):
        first, [left] = score.fit([line], "dm", [reply], spelled)
        kept = first.removeprefix("[dm] ")
        assert left == reply and line.endswith(kept) and 187 <= len(spelled(first)) + len(spelled(left)) <= 189
    for tag in ("dm", "raid", "guild"):
        first, [left] = score.fit([], tag, [line], spelled)
        assert first == f"[{tag}] " and line.startswith(left) and 187 <= len(spelled(first)) + len(spelled(left)) <= 189


def test_replies_that_are_compared_are_read_after_the_same_lines():
    """Those the longest leaves room for: lines go whole, so a few words decide over one."""
    lines = [said_in(x, 45) for x in "abcd"]
    short, middle, long = (said_in("r", n) for n in (4, 8, 60))
    alone = [fitted(lines, r)[0].count("|") + 1 for r in (short, middle, long)]
    assert alone == [4, 3, 2]
    for some in ([short, middle, long], [long, short], [middle, long, long]):
        context, replies = fitted_for(lines, some)
        assert (context, replies) == (" | ".join(lines[2:]), some)
    new = said_in("new", 40)
    context, replies = fitted_for(["an older one", new], [short, said_in("r", 400)])
    assert replies[0] == short and len(replies[1].split()) == 172 and new.endswith(context) and len(context.split()) == 16


def scorer_of(encode):
    """A Scorer without its model: a line's score is the sum of its ids."""
    made = score.Scorer.__new__(score.Scorer)
    made._encoder = SimpleNamespace(encode=encode)
    made._np = SimpleNamespace(array=lambda rows, dtype: rows, ones_like=lambda rows: None, int64=int)
    made._session = SimpleNamespace(run=lambda names, inputs: [[sum(ids) for ids in inputs["input_ids"]]])
    return made


def test_a_request_is_read_as_one_and_each_draft_scored_on_its_own():
    seen = []

    def encode(asked):
        seen.append(asked)
        return [[[1, 2, 3], [4]]], 0
    assert scorer_of(encode).score(["hello there"], "dm", ["one", "two"]) == [6.0, 4.0]
    assert seen == [[(["hello there"], "dm", ["one", "two"])]]


def test_both_replies_of_a_pair_are_scored_in_one_request_when_they_answer_the_same_lines(files):
    """Two lines from two conversations have contexts of their own."""
    other = held("slot:c:5", "slot", "after_cut", "one two", "one")
    other["bot"]["context"] = ["hello there", "ready?"]
    files.rows.write_bytes(jsonl([*ROWS, other]))
    files.says(trained_on=sha256(files.manifest), public=sha256(files.rows))
    files.score()
    asked = Counter(map(tuple, files.scorers[0].asked))
    assert asked["one two", "one two three"] == 1 and asked["one", "one two three"] == 1 and asked["one", "two"] == 1
    rows = {r["id"]: r for r in files.lines()[1:]}
    assert (rows["slot:c:5"]["s_human"], rows["slot:c:5"]["s_bot"]) == (2.25, 1.5)
    assert [set(r) & {"s_human", "s_bot"} for k, r in rows.items() if k.startswith("j2")] == [{"s_human"}, {"s_bot"}]


# -- the export ---------------------------------------------------------------------------------------

def test_an_export_that_is_there_is_kept_and_never_another_models(tmp_path):
    trained, out = tmp_path / "trained", tmp_path / "onnx"
    folder_with(trained, {"model.safetensors": b"w", "version.json": b'{"version": "v1", "trained_on": "t"}'})
    folder_with(out, {"model.int8.onnx": b"m", "version.json": json.dumps(
        {"version": "v1", "trained_on": "t", "sha256": sha256(folder_with(tmp_path / "x", {"m": b"m"}) / "m")}).encode()})
    assert onnx_export.export(trained, out) == out
    (out / "model.int8.onnx").write_bytes(b"other")
    with pytest.raises(Refused, match="output_exists"):
        onnx_export.export(trained, out)
    folder_with(trained, {"version.json": b'{"version": "v2", "trained_on": "t"}'})
    with pytest.raises(Refused, match="output_exists"):
        onnx_export.export(trained, out)


@pytest.mark.parametrize("at", [0, -1])
@pytest.mark.parametrize("model, off", [("model.onnx", float("nan")), ("model.onnx", float("inf")), ("model.onnx", 0.02),
                                        ("model.int8.onnx", float("nan"))])
def test_an_export_that_differs_or_gives_no_number_is_none(tmp_path, monkeypatch, events, at, model, off):
    trained, asked = folder_with(tmp_path / "trained", {"version.json": b'{"max_len": 192}', "tokenizer.json": b"t"}), []

    def ran(path, ids):
        asked.append(path.name)
        got = [0.5] * len(ids)
        got[at] += off if path.name == model else 0.005
        return got
    monkeypatch.setattr(onnx_export, "_to_onnx", lambda model_dir, path, opset: path.write_bytes(b"x"))
    monkeypatch.setattr(onnx_export, "_to_int8", lambda exact, path: path.write_bytes(b"x"))
    monkeypatch.setattr(onnx_export, "Encoder", lambda path, max_len: lambda lines: [[1]] * len(lines))
    monkeypatch.setattr(onnx_export, "encoded_scores", lambda folder, lines: [0.5] * len(lines))
    monkeypatch.setattr(onnx_export, "_run", ran)
    with pytest.raises(Failed, match="export_differs"):
        onnx_export.export(trained, tmp_path / "onnx", emit=events.emit)
    assert asked[-1] == model and events == [] and [p.name for p in tmp_path.iterdir()] == ["trained"]


@pytest.mark.model
def test_tiny_train_step_and_onnx_export(tiny, pairs_set, tmp_path, events):  # noqa: F811
    from leeroy_picker.train import encoded_scores
    trained = run(pairs_set, tiny, cfg=FAST)
    out = onnx_export.export(trained, tmp_path / "onnx", emit=events.emit)
    assert {p.name for p in out.iterdir()} == {"model.int8.onnx", "tokenizer.json", "version.json"}
    about = json.loads((out / "version.json").read_text(encoding="utf-8"))
    assert about["sha256"] == sha256(out / "model.int8.onnx") and about["public"] == sha256(pairs_set.holdouts)
    scorer = score.Scorer(out)
    assert scorer.version == about["version"] and scorer.sha256 == score.digest(out)
    [context, channel, reply] = LINES[0]
    alone, first = scorer.score(context, channel, [reply]), scorer.score(context, channel, [reply, "ok " * 20])
    assert alone[0] == first[0]         # whatever else is asked with it, while the lines before it are the same
    exact = encoded_scores(trained, LINES)
    got = [scorer.score(c, ch, [r])[0] for c, ch, r in LINES]
    assert max(abs(a - b) for a, b in zip(exact, got)) < 0.5
    score.score_file(out, pairs_set.holdouts, tmp_path / "scores.jsonl", manifest=pairs_set.manifest)
    head, *rows = [json.loads(line) for line in (tmp_path / "scores.jsonl").read_text(encoding="utf-8").splitlines()]
    assert head["rows"] == {"local": 20, "public": 20, "j1": 0, "j2": 0}
    assert sum(r["s_human"] > r["s_bot"] for r in rows) >= 38
