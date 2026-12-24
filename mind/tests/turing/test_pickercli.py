"""`turing picker baseline|gate|install|status` on invented pairs, from the training to the night that
reads what was installed. His lines say "lol", hers and the drafts "honestly"."""
import asyncio
import json

import pytest

from leeroy_mind.__main__ import main
from leeroy_mind.turing import pickerbase, pickergate
from turing.pickerkit import BETTER, GOOD, Files, planted_pairs, row, sha, side, write_dataset, write_lines
from turing.test_pickerpanel import CUT, T0, blind_set, rig  # noqa: F401

DAY = 86400.0


def picker(rig, action, *args):  # noqa: F811
    return main(["turing", "picker", action, *map(str, args), "--data-dir", str(rig.data)])


def held_out():
    """Pairs a picker that learned the marker gets right; every raw draft reads the same to it."""
    out = [row(f"slot:c:{i}", side(f"c:{i}", "lol mage food"), side(f"c:9{i}", "honestly mage food"))
           for i in range(40)]
    return out + [row(f"draft:b:{i}", side(f"c:4{i}", "lol ok"), side(f"b:{i}", "honestly fine", ts=CUT - 1000 + i,
                                                                      explicit=i % 3 == 0),
                      source="draft", split="holdout_time") for i in range(180)]


class Made:
    """A mind with judged pairs, a dataset cut before them, and the public pairs' file."""

    def __init__(self, rig):  # noqa: F811
        self.rig = rig
        for i in range(6):
            _, hers, _, other = rig.talk(T0 - 3 * DAY + 100 * i)
            his = rig.say(T0 - 3 * DAY + 100 * i + 50, 1, "lol nice")
            rig.pair("negative", his, rig_draft(rig, hers))
            rig.pair("positive", *((his, other) if i % 2 else (other, his)))
        self.folder = rig.root / "picker-data"
        self.dataset = write_dataset(self.folder / "datasets" / "d1", planted_pairs(n=200) + held_out(), cut=CUT)
        self.model, self.scores = self.folder / "base.json", self.folder / "base-scores.jsonl"
        self.gate = self.folder / "gate.json"
        self.public = write_lines(self.folder / "holdouts.jsonl", [
            {"id": f"irc:{i}", "source": "public", "split": split,
             "human": {"context": ["hi"], "channel": "discord", "text": "lol right"},
             "bot": {"context": ["hi"], "channel": "discord", "text": "honestly right"}}
            for i, split in enumerate(["holdout_speakers"] * 20 + ["train"])]
            + [{"id": "slot:c:1", "source": "slot", "split": "after_cut", "human": {}, "bot": {}}])

    def baseline(self, *args):
        return picker(self.rig, "baseline", "--dataset", self.dataset, "--out", self.model,
                      "--score", self.public, "--score-out", self.scores, *args)

    def gated(self, *args):
        return picker(self.rig, "gate", "--dataset", self.dataset, "--baseline-scores", self.scores,
                      "--out", self.gate, *args)


def rig_draft(rig, ref):  # noqa: F811
    from turing.test_night_pairs import draft
    return f"b:{draft(rig.h, ref, 102, T0 - 3 * DAY, 'whisper', reply='honestly I adore that')}"


@pytest.fixture
def made(rig):  # noqa: F811
    return Made(rig)


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_from_the_dataset_to_the_night(made, capsys):
    """baseline, gate, install, status, and the panel unit the night after."""
    assert made.baseline() == 0 and made.gated() == 0
    assert "decision: baseline" in capsys.readouterr().out
    assert picker(made.rig, "status") == 0 and "none installed" in capsys.readouterr().out
    assert picker(made.rig, "install", "--gate", made.gate) == 0
    version = pickerbase.load(made.model).version
    assert version in capsys.readouterr().out
    assert pickergate.installed(made.rig.root)["sha256"] == sha(made.model)
    assert picker(made.rig, "status") == 0
    out = capsys.readouterr().out
    assert version in out and "baseline" in out
    asyncio.run(made.rig.night())
    assert made.rig.rows()["picker.neg_caught"] == (1.0, 6) and made.rig.rows()["picker.pos_rate"] == (0.5, 6)


def test_the_baseline_trains_on_train_only_and_scores_the_rest(made):
    his, hers, *_ = made.rig.talk(T0 - 2 * DAY)
    blind_set(made.rig, "s1", 1.0, [("him", his, "lol, [NAME]"), ("bot", hers, "Honestly.")])
    made.rig.pair("baseline", his, hers)
    assert made.baseline() == 0
    want = pickerbase.train(planted_pairs(n=200), seed="picker")
    assert pickerbase.load(made.model) == want
    head, *rows = lines(made.scores)
    assert (head["kind"], head["version"], head["model"], head["sha256"], head["dataset"]) == (
        "baseline", want.version, str(made.model.resolve()), sha(made.model), sha(made.dataset / "manifest.json"))
    assert head["latency"]["drafts"] == 3 and 0 < head["latency"]["p50_ms"] <= head["latency"]["p99_ms"]
    by = {}
    for r in rows:
        by.setdefault(r.get("source", "local"), []).append(r)
    assert {k: len(v) for k, v in by.items()} == {"local": 220, "public": 21, "j1": 12, "j2": 2}
    assert {r["id"] for r in by["local"]} == {r.id for r in held_out()}
    first = next(r for r in rows if r["id"] == "slot:c:0")
    assert first["s_human"] == pytest.approx(pickerbase.score(want, (), "whisper", "lol mage food"))
    assert first["s_bot"] == pytest.approx(pickerbase.score(want, (), "whisper", "honestly mage food"))
    assert sorted(r["split"] for r in by["public"]) == ["holdout_speakers"] * 20 + ["train"]
    assert all(r["s_human"] > r["s_bot"] for r in by["public"] + by["j1"] if r.get("kind") != "positive")
    assert [set(r) - {"id", "source"} for r in by["j2"]] == [{"s_human"}, {"s_bot"}]


def test_the_baselines_scores_land_beside_it_and_the_public_pairs_are_optional(made, capsys):
    assert picker(made.rig, "baseline", "--dataset", made.dataset, "--out", made.model) == 0
    made.scores = made.folder / "base.scores.jsonl"
    assert {r.get("source", "local") for r in lines(made.scores)[1:]} == {"local", "j1"}
    assert made.gated() == 0
    out = capsys.readouterr().out
    assert "decision: none" in out and "public_auc" in next(x for x in out.splitlines() if "no data" in x)
    assert picker(made.rig, "install", "--gate", made.gate) == 2
    assert "let no picker through" in capsys.readouterr().err and not (made.folder / "current.json").exists()


def test_nothing_is_written_over(made, capsys):
    made.scores.write_text("earlier scores")
    assert made.baseline() == 2 and not made.model.exists()
    assert "exists" in capsys.readouterr().err and made.scores.read_text() == "earlier scores"
    made.scores.unlink()
    made.model.write_text("an earlier model")
    assert made.baseline() == 2 and made.model.read_text() == "an earlier model" and not made.scores.exists()


def test_a_model_of_private_lines_stays_out_of_a_checkout_and_the_data_dir(made, tmp_path, capsys):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    for place in (tmp_path / "repo" / "base.json", made.rig.data / "base.json"):
        assert made.baseline("--out", place) == 2 and not place.exists()
        assert "--out is inside" in capsys.readouterr().err


def test_a_dataset_with_nothing_to_train_on_is_refused(made, capsys):
    made.dataset = write_dataset(made.folder / "datasets" / "d2", held_out(), cut=CUT)
    assert made.baseline() == 2 and "train" in capsys.readouterr().err and not made.model.exists()


def test_the_gate_prints_each_check_and_its_sample(rig, capsys):  # noqa: F811
    files = Files(rig.root, onnx=dict(BETTER), base=dict(GOOD))
    assert picker(rig, "gate", "--dataset", files.dataset, "--scores", files.onnx, "--baseline-scores", files.base,
                  "--out", files.gate) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "decision: onnx"
    assert any(x.split()[:3] == ["pass", "pair_auc", "0.9600"] and "(n 200)" in x for x in out)
    assert any(x.split()[:3] == ["info", "flags_auc", "-"] for x in out)
    assert any(x.split()[:2] == ["pass", "baseline_margin"] for x in out)
    assert json.loads(files.gate.read_text(encoding="utf-8"))["decision"] == "onnx"


def test_a_refused_gate_or_install_says_why(rig, capsys):  # noqa: F811
    files = Files(rig.root, base=dict(GOOD))
    other = write_dataset(rig.root / "other", planted_pairs(n=5))
    assert picker(rig, "gate", "--dataset", other, "--baseline-scores", files.base, "--out", files.gate) == 2
    assert "another dataset" in capsys.readouterr().err and not files.gate.exists()
    assert picker(rig, "install", "--gate", files.gate) == 2
    assert "gate file is missing" in capsys.readouterr().err


def test_a_damaged_install_shows_in_the_status(rig, capsys):  # noqa: F811
    files = rig.install()
    assert picker(rig, "status") == 0
    capsys.readouterr()
    (files.models / "baseline.bin").write_bytes(b"another model")
    assert picker(rig, "status") == 1 and "not the one installed" in capsys.readouterr().out
    files.current.write_text("{")
    assert picker(rig, "status") == 1 and "unreadable" in capsys.readouterr().err


def test_a_folder_with_no_mind_is_no_place_to_install(rig, tmp_path, capsys):  # noqa: F811
    files = Files(rig.root, base=dict(GOOD))
    files.run()
    for action, args in (("install", ["--gate", str(files.gate)]), ("status", [])):
        assert main(["turing", "picker", action, *args, "--data-dir", str(tmp_path / "elsewhere" / "mind-data")]) == 2
        assert "no mind.db" in capsys.readouterr().err
    assert not (tmp_path / "elsewhere").exists()


def test_the_commands_print_no_text(made, capsys):
    assert made.baseline() == 0 and made.gated() == 0 and picker(made.rig, "install", "--gate", made.gate) == 0
    said = "".join(capsys.readouterr())
    assert said and not [w for w in ("honestly", "lol", "mage", "adore", "Belra") if w in said]
    held = "".join(p.read_text(encoding="utf-8") for p in (made.model, made.scores, made.gate))
    assert not [w for w in ("honestly", "lol", "mage", "adore", "Belra") if w in held]
