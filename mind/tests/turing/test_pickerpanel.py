"""The picker as a nightly judge, on the nightly harness with an invented picker that likes "lol" and
not "honestly". The data dir is a folder of its own, so picker-data/ beside it is the test's."""
import asyncio
import json
import logging
import statistics
import threading
import time
from collections import Counter

import pytest

from dbtemplate import open_migrated
from leeroy_mind.config import load_config
from leeroy_mind.nightly.pipeline import STAGES
from leeroy_mind.nightly.runner import NightRunner
from leeroy_mind.nightly.settings import load_settings
from leeroy_mind.protocol import Member
from leeroy_mind.selfies.job import pid_alive
from leeroy_mind.storage.store import Store
from leeroy_mind.talk import pickclient
from leeroy_mind.turing import blind, night, pairs, panel, pickerbase, pickergate, pickerpanel, store as tstore
from nightly.conftest import START, NightHarness, StepClock
from conftest import seed_test_cast
from turing.pickerkit import BETTER, GOOD, Files, planted_pairs, serve_command
from turing.test_night_pairs import draft
from turing.test_pickerdata import Db

T0 = START.timestamp()
DAY = 86400.0
WINDOW = (T0 - DAY, T0)
CUT = T0 - 10 * DAY
JUDGED = T0 - 1000.0     # when last night's judge read its pairs: inside tonight's window


class Rig:
    def __init__(self, root):
        self.root, self.data = root, root / "mind-data"
        self.data.mkdir()
        self.store = Store(open_migrated(self.data / "mind.db"), clock=StepClock(START))
        seed_test_cast(self.store)
        self.store.upsert_cast([Member(guid=1, name="Testmage", race=10, class_=8, gender=0, level=83, rank=0,
                                       online=False, map=0, zone=0, spec_tab=-1)], T0)
        self.store.set_meta("human_guid", "1")
        (self.data / "mind.toml").write_bytes(b"[turing]\nenabled = true\n")
        (self.data / "turing").mkdir()
        (self.data / "turing" / "blind.toml").write_text('guild_names = ["Nightfall"]\n', encoding="utf-8")
        self.h = NightHarness(self.store, load_settings(load_config(self.data / "mind.toml"), self.data),
                              self.store.clock)
        self.units, self.ctx = 0, None

    def install(self, *, decision="baseline", cut=CUT):
        files = Files(self.root, onnx=BETTER if decision == "onnx" else None, base=GOOD, cut=cut)
        files.run()
        pickergate.install(self.root, files.gate)
        return files

    def say(self, ts, guid, text, *, member=102, channel="whisper") -> str:
        to = 0 if channel != "whisper" else member if guid == 1 else 1
        return f"c:{self.h.say(ts, guid, text, channel=channel, to=to)}"

    def pair(self, kind, his, other, *, ts=JUDGED):
        self.units += 1
        pair = pairs.Pair(f"p{self.units}", kind, "w:102", pairs.Excerpt((his,), his),
                          pairs.Excerpt((other,), other), None)
        with self.store.transaction():
            tstore.put_pair(self.store.conn, "2026-10-28", pair, "his", "his", 0.0, now=ts)

    def talk(self, ts):
        """(his line, her answer, her raw draft of it, his other line)."""
        his = self.say(ts, 1, "lol ok Belra")
        hers = self.say(ts + 20, 102, "honestly, that is fine")
        raw = f"b:{draft(self.h, hers, 102, ts + 20, 'whisper', reply='honestly I adore that')}"
        return his, hers, raw, self.say(ts + 40, 1, "sure")

    def judged(self, ts=T0 - 3 * DAY):
        his, hers, raw, other = self.talk(ts)
        self.pair("test", his, hers)
        self.pair("negative", his, raw)
        self.pair("positive", his, other)
        self.pair("positive", other, his)
        self.pair("positive", his, other)

    async def night(self):
        self.h.clock.set(T0)
        self.ctx = self.h.ctx(window=WINDOW)
        await panel.stage_panel(self.ctx)

    def rows(self):
        return {r["metric"]: (r["value"], r["n"]) for r in self.store.conn.execute(
            "SELECT metric, value, n FROM turing_panel WHERE metric LIKE 'picker.%'")}

    def panel_metrics(self):
        return set(self.rows())

    def stage_model(self, name):
        runner = NightRunner(STAGES, lambda n, w: None)
        assert night.attach(runner, self.data)
        return next(s for s in runner.stages if s.name == name).model


@pytest.fixture
def rig(tmp_path):
    got = Rig(tmp_path)
    yield got
    got.store.close()


def run_night(rig):
    asyncio.run(rig.night())
    return rig.rows()


# -- the unit ------------------------------------------------------------------------------------

def test_panel_unit_writes_picker_metrics_with_no_model(rig):
    rig.install()
    rig.judged()
    asyncio.run(rig.night())
    assert {"picker.pair_auc", "picker.neg_caught", "picker.pos_rate"} <= rig.panel_metrics()
    assert rig.stage_model("turing_panel") is None


def test_the_metrics_are_the_pickers_choices_in_the_judged_pairs(rig):
    rig.install()
    rig.judged()
    rows = run_night(rig)
    assert rows.pop("picker.sent_score_median") == (None, 0)  # her line is older than the window
    assert rows == {"picker.pair_auc": (1.0, 1), "picker.neg_caught": (1.0, 1),
                    "picker.pos_rate": (pytest.approx(1 / 3), 3)}


def test_the_unit_is_on_by_default_and_writes_nothing_with_no_picker(rig):
    assert "picker" in panel.UNITS
    rig.judged()
    assert run_night(rig) == {}
    assert not rig.ctx.failures.get(panel.STAGE_PANEL)
    assert rig.store.conn.execute("SELECT count(*) FROM turing_panel").fetchone()[0] > 0  # the other units ran
    rig.install()
    rig.store.conn.execute("DELETE FROM night_step WHERE unit='picker'")
    assert run_night(rig)  # the same night with one installed


def test_only_the_windows_judged_pairs_count_and_never_the_baselines(rig):
    rig.install()
    his, hers, *_ = rig.talk(T0 - 3 * DAY)
    for kind, ts in (("test", WINDOW[0] - 1), ("test", WINDOW[1]), ("baseline", JUDGED)):
        rig.pair(kind, hers, his, ts=ts)     # each of them would be a miss
    rig.pair("test", his, hers, ts=WINDOW[0])
    assert run_night(rig)["picker.pair_auc"] == (1.0, 1)


def test_lines_from_before_the_cut_are_no_test(rig):
    """The picker may have trained on them: a pair with one such side is left out."""
    rig.install(cut=T0 - 5 * DAY)
    old_his, old_hers, old_raw, _ = rig.talk(T0 - 6 * DAY)
    his, hers, raw, _ = rig.talk(T0 - 3 * DAY)
    for a, b in ((old_his, hers), (his, old_hers), (old_his, old_hers), (his, hers)):
        rig.pair("test", a, b)
    for a, b in ((his, old_raw), (his, raw)):
        rig.pair("negative", a, b)
    rows = run_night(rig)
    assert rows["picker.pair_auc"][1] == 1 and rows["picker.neg_caught"][1] == 1


def test_a_pair_whose_line_is_gone_or_empty_is_left_out(rig):
    rig.install()
    his, hers, *_ = rig.talk(T0 - 3 * DAY)
    rig.pair("test", his, "c:99999")
    rig.pair("test", his, rig.say(T0 - 3 * DAY + 60, 102, "?!"))
    rig.pair("negative", his, "b:99999")
    rig.pair("test", his, hers)
    rows = run_night(rig)
    assert rows["picker.pair_auc"] == (1.0, 1) and rows["picker.neg_caught"] == (None, 0)


def test_the_picker_reads_masked_text_with_its_context_and_channel(rig, monkeypatch):
    rig.install()
    rig.judged()
    rig.say(T0 - 500, 102, "I'm in Nightfall, Testmage!", channel="guild")
    seen = []
    monkeypatch.setattr(pickerbase, "score", lambda model, context, channel, reply: seen.append(
        (tuple(context), channel, reply)) or 1.0)
    run_night(rig)
    assert set(seen) == {
        ((), "whisper", "lol ok [NAME]"), (("lol ok [NAME]",), "whisper", "honestly, that is fine"),
        (("lol ok [NAME]",), "whisper", "honestly i adore that"),
        (("lol ok [NAME]", "honestly, that is fine"), "whisper", "sure"),
        ((), "guild", "im in [GUILD], [NAME]")}


def test_both_sides_of_a_pair_are_read_together_when_they_answer_the_same_lines(rig, monkeypatch):
    """As the gate reads them: the longer one says how much of the context there is room for."""
    rig.install()
    his = rig.say(T0 - 3 * DAY, 1, "lol ok")
    sure = rig.say(T0 - 3 * DAY + 20, 1, "sure")
    hers = rig.say(T0 - 3 * DAY + 40, 103, "honestly, no", member=103)
    guild = rig.say(T0 - 3 * DAY + 60, 1, "lol", channel="guild")
    for kind, other in (("test", hers), ("test", hers), ("positive", sure), ("positive", guild)):
        rig.pair(kind, his, other)
    asked, real = [], pickclient.BaselineScorer.score

    async def score(self, context, channel, drafts):
        asked.append((tuple(context), channel, tuple(drafts)))
        return await real(self, context, channel, drafts)
    monkeypatch.setattr(pickclient.BaselineScorer, "score", score)
    rows = run_night(rig)
    assert sorted(asked) == [((), "guild", ("lol",)), ((), "whisper", ("lol ok",)),
                             ((), "whisper", ("lol ok", "honestly, no")), (("lol ok",), "whisper", ("sure",))]
    assert rows["picker.pair_auc"] == (1.0, 2) and rows["picker.pos_rate"][1] == 2


def test_the_sent_score_is_the_median_of_the_members_lines_in_the_window(rig):
    files = rig.install()
    said = ["honestly yes", "lol", "ok then", "honestly honestly", "mage food"]
    for i, text in enumerate(said):
        rig.say(T0 - 5000 + 10 * i, 101 + i, text, channel="guild")
    rig.say(T0 - 4000, 1, "lol lol lol", channel="guild")
    rig.say(WINDOW[0] - 50, 102, "honestly not in it", channel="guild")
    rig.say(WINDOW[1] + 50, 102, "honestly not in it", channel="guild")
    model = pickerbase.load(files.model("baseline"))
    want = statistics.median(pickerbase.score(model, (), "guild", t) for t in said)
    assert run_night(rig)["picker.sent_score_median"] == (pytest.approx(want), 5)


# -- the blind set -------------------------------------------------------------------------------

def blind_set(rig, name, until, items):
    """A set as `turing blind build` writes it, of (side, ref, text): a private line is a whisper or, on Discord, a dm."""
    blind.write(rig.data / blind.BLIND_DIR / name, blind.BlindSet(
        [blind.Item(ref, who, "dm" if ref[0] == "d" else "whisper", text) for who, ref, text in items],
        [], "s", 0.0, until, {}))


def test_the_latest_blind_set_is_scored_when_one_exists(rig):
    rig.install()
    his, hers, _, other = rig.talk(T0 - 3 * DAY)
    assert "picker.blind_auc" not in run_night(rig)
    blind_set(rig, "z-old", 1.0, [("him", his, "honestly"), ("bot", hers, "lol")])
    blind_set(rig, "a-new", 2.0, [("him", his, "Lol, [NAME]."), ("him", other, "honestly"), ("bot", hers, "Sure")])
    (rig.data / blind.BLIND_DIR / "unfinished").mkdir()
    rig.store.conn.execute("DELETE FROM night_step WHERE unit='picker'")
    assert run_night(rig)["picker.blind_auc"] == (0.5, 3)


def test_a_blind_line_is_read_in_the_channel_it_was_said_in(rig, monkeypatch):
    """A set of `turing blind build` itself: it names whispers and DMs, and neither is a public channel."""
    rig.install()
    db = Db(rig.store, rig.data, rig.root)
    for i in range(6):
        rig.talk(T0 - 3 * DAY + 1000 * i)
        for who in (1, 103):
            db.post(T0 - 3 * DAY + 1000 * i + who, who, f"lol number {i} of {who}", channel="dm:103")
    made = blind.build(rig.store.conn, human=1, start=CUT, end=T0, seed="s", cfg=blind.load_local(rig.data), lines=8,
                       convos=0)
    blind.write(rig.data / blind.BLIND_DIR / "s1", made)
    seen = []
    monkeypatch.setattr(pickerbase, "score", lambda model, context, channel, reply: seen.append(channel) or 1.0)
    assert run_night(rig)["picker.blind_auc"] == (0.5, len(made.lines))
    assert Counter(seen) == Counter(x.channel for x in made.lines) and set(seen) == {"whisper", "dm"}


SPOILED = {
    "a line gone": lambda d: (d / "blind-lines.md").write_text("# Blind lines\n\nL1 (whisper): lol\n"),
    "no lines": lambda d: (d / "blind-lines.md").unlink(),
    "a key row gone": lambda d: (d / "blind-key.md").write_text(
        (d / "blind-key.md").read_text().replace("| 2 | AI |", "| 2 | who |")),
    "no until": lambda d: (d / "manifest.json").write_text('{"lines": 2}'),
    "until no number": lambda d: (d / "manifest.json").write_text('{"until": "soon", "lines": 2}'),
    "no json": lambda d: (d / "manifest.json").write_text("{"),
    "a list": lambda d: (d / "manifest.json").write_text("[]"),
    "no text": lambda d: (d / "blind-lines.md").write_bytes(b"L1 (whisper): \xff\n"),
    "no channel of ours": lambda d: (d / "blind-key.md").write_text(
        (d / "blind-key.md").read_text().replace("| AI | whisper |", "| AI | letter |"))}


@pytest.mark.parametrize("spoil", SPOILED.values(), ids=SPOILED)
def test_a_malformed_blind_set_is_skipped_and_counted(rig, caplog, spoil):
    """The set before it is scored instead."""
    rig.install()
    his, hers, *_ = rig.talk(T0 - 3 * DAY)
    for name, until in (("good", 1.0), ("bad", 2.0)):
        blind_set(rig, name, until, [("him", his, "lol"), ("bot", hers, "honestly")])
    spoil(rig.data / blind.BLIND_DIR / "bad")
    with caplog.at_level(logging.INFO):
        assert run_night(rig)["picker.blind_auc"] == (1.0, 2)
    assert "turing_picker_blind_skipped: n=1" in caplog.text


def test_a_judged_draft_whose_turn_is_damaged_is_left_out(rig):
    rig.install()
    rig.judged()
    for i, refs in enumerate(["[]", "{", "null", "[3]", "{}"]):
        raw = rig.talk(T0 - 3 * DAY + 1000 * (i + 1))[2]
        rig.store.conn.execute("UPDATE bakeoff_turn SET refs = ? WHERE id = ?", (refs, int(raw[2:])))
        rig.pair("negative", rig.say(T0 - 3 * DAY + 1000 * (i + 1) + 60, 1, "lol yes"), raw)
    assert run_night(rig)["picker.neg_caught"] == (1.0, 1)


def test_a_blind_line_from_before_the_cut_is_left_out(rig):
    rig.install(cut=T0 - 5 * DAY)
    old_his, old_hers, *_ = rig.talk(T0 - 6 * DAY)
    his, hers, *_ = rig.talk(T0 - 3 * DAY)
    blind_set(rig, "s", 1.0, [("him", his, "lol"), ("bot", hers, "honestly"), ("him", old_his, "honestly"),
                              ("bot", old_hers, "lol"), ("bot", "c:99999", "lol")])
    assert run_night(rig)["picker.blind_auc"] == (1.0, 2)


# -- what is installed ---------------------------------------------------------------------------

@pytest.mark.parametrize("spoil", [
    lambda f: f.current.write_text("{"),
    lambda f: pickerbase.save(pickerbase.train(planted_pairs(n=9), seed="other"), f.model("baseline")),
    lambda f: (f.model("baseline")).unlink()], ids=["current.json", "another model", "no model"])
def test_a_broken_install_is_a_failed_unit_and_writes_nothing(rig, spoil):
    files = rig.install()
    rig.judged()
    spoil(files)
    assert run_night(rig) == {} and rig.ctx.failures[panel.STAGE_PANEL] == 1


@pytest.fixture
def onnx(rig, monkeypatch):
    """onnx(how): an ONNX picker installed, its process the stand-in doing `how`."""
    def go(how=""):
        files = rig.install(decision="onnx")
        monkeypatch.setattr(pickclient, "command", lambda root, model: serve_command(model, "onnx-1", how))
        return files
    return go


def no_client(caplog):
    return [r.getMessage() for r in caplog.records if "no_client" in r.getMessage()] == [
        "turing_picker_no_client: kind=onnx"]


def test_an_onnx_picker_judges_through_its_process(rig, onnx, caplog):
    files = onnx()
    rig.judged()
    with caplog.at_level(logging.INFO):
        rows = run_night(rig)
    assert rows.pop("picker.sent_score_median") == (None, 0)
    assert rows == {"picker.pair_auc": (1.0, 1), "picker.neg_caught": (1.0, 1),
                    "picker.pos_rate": (pytest.approx(1 / 3), 3)}
    assert not no_client(caplog)
    pid = int((files.models / "starts").read_text().split("|")[0])
    assert not pid_alive(pid)


@pytest.mark.parametrize("how", ["no model", "noise", "dies", "dies later", "nan"])
def test_a_picker_process_that_fails_writes_nothing_and_says_so(rig, onnx, caplog, how):
    """Also one that goes in the middle: no metric of half the lines."""
    onnx(how)
    rig.judged()
    with caplog.at_level(logging.INFO):
        assert run_night(rig) == {}
    assert no_client(caplog) and panel.STAGE_PANEL not in rig.ctx.failures


def lines_in_the_window(rig, n):
    for i in range(n):
        rig.say(T0 - 5000 + 10 * i, 102, f"lol number {i}", channel="guild")


@pytest.mark.parametrize("how", ["takes 0.1", "hangs", "loads"])
def test_a_cancelled_night_ends_the_scoring_and_its_process(rig, onnx, how):
    """His login, or the mind stopping: between two lines, within one, and while the model loads."""
    files = onnx(how)
    lines_in_the_window(rig, 60)

    async def go():
        night_task = asyncio.create_task(rig.night())
        async with asyncio.timeout(20):
            while not (files.models / "starts").exists():
                await asyncio.sleep(0.02)
        await asyncio.sleep(0.3)
        night_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await night_task
        return time.monotonic()
    cancelled = asyncio.run(go())  # which waits for the unit's thread
    assert time.monotonic() - cancelled < 1.5
    assert not pid_alive(int((files.models / "starts").read_text().split("|")[0])) and rig.rows() == {}


def unit(rig, **kw):
    return pickerpanel.picker_panel(rig.store.conn, human=1, start=WINDOW[0], end=WINDOW[1], data_dir=rig.data, **kw)


def test_a_stop_ends_the_unit_between_two_lines(rig, monkeypatch):
    """The baseline too, which never waits for anything."""
    rig.install()
    lines_in_the_window(rig, 200)
    stop, scored = threading.Event(), []

    def slow(*args):
        scored.append(1)
        if len(scored) == 3:
            stop.set()
        time.sleep(0.02)
        return 1.0
    monkeypatch.setattr(pickerbase, "score", slow)
    assert unit(rig, stop=stop) == {} and len(scored) < 40


def test_a_stop_while_the_lines_are_read_starts_no_process(rig, onnx, monkeypatch):
    files = onnx()
    lines_in_the_window(rig, 50)
    stop, read = threading.Event(), []
    real = pickerpanel.prepared

    def prepared(texts, masker):
        read.append(1)
        stop.set()
        return real(texts, masker)
    monkeypatch.setattr(pickerpanel, "prepared", prepared)
    assert unit(rig, stop=stop) == {} and len(read) == 1 and not (files.models / "starts").exists()


def test_the_unit_has_a_time_limit(rig, onnx, monkeypatch, caplog):
    files = onnx("takes 0.1")
    lines_in_the_window(rig, 60)
    monkeypatch.setattr(pickerpanel, "UNIT_S", 1.0)
    began = time.monotonic()
    with caplog.at_level(logging.INFO):
        assert unit(rig) == {}
    assert time.monotonic() - began < 2.5 and "turing_picker_stopped: reason=time" in caplog.text
    assert not pid_alive(int((files.models / "starts").read_text().split("|")[0])) and not no_client(caplog)


def test_the_members_lines_are_sampled_over_the_cap(rig, monkeypatch):
    """The same ones each time, from the whole window and not its beginning."""
    rig.install()
    lines_in_the_window(rig, 40)
    monkeypatch.setattr(pickerpanel, "SENT_MAX", 7)
    seen, real = [], pickerbase.score
    monkeypatch.setattr(pickerbase, "score", lambda *args: seen.append((args[-1], real(*args))) or seen[-1][1])
    got = unit(rig)["picker.sent_score_median"]
    first, seen[:] = list(seen), []
    assert got.n == 7 == len(first) and unit(rig)["picker.sent_score_median"] == got and seen == first
    assert not {text for text, _ in first} <= {f"lol number {i}" for i in range(20)}
    assert got.value == statistics.median(score for _, score in first)


def test_the_limits():
    assert (pickerpanel.UNIT_S, pickerpanel.SENT_MAX) == (180.0, 400)


def test_a_missing_picker_process_writes_nothing_and_says_so(rig, caplog):
    """There is no <root>/picker/.venv here, as on a machine without the picker package."""
    rig.install(decision="onnx")
    rig.judged()
    with caplog.at_level(logging.INFO):
        assert run_night(rig) == {}
    assert no_client(caplog) and panel.STAGE_PANEL not in rig.ctx.failures


def test_the_log_holds_no_text(rig, caplog, capsys):
    rig.install()
    rig.judged()
    with caplog.at_level(logging.DEBUG):
        assert run_night(rig)
    said = caplog.text + "".join(capsys.readouterr())
    assert "unit=picker" in said and not [w for w in ("honestly", "lol", "Belra", "adore") if w in said]


def test_the_panel_command_prints_the_picker_unit(rig, capsys):
    from leeroy_mind.__main__ import main
    rig.install()
    assert main(["turing", "panel", "--data-dir", str(rig.data)]) == 0
    out = capsys.readouterr().out
    assert "picker:" in out.splitlines() and "  picker.pair_auc: - (n 0)" in out.splitlines()
    assert main(["turing", "panel", "--json", "--data-dir", str(rig.data)]) == 0
    assert json.loads(capsys.readouterr().out)["picker.neg_caught"] == {"value": None, "n": 0}
