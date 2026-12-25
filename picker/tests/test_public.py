import hashlib
import json
import random
from collections import Counter
from pathlib import Path

import pytest

from leeroy_picker import public
from leeroy_picker.card import CHATTER_CARD
from leeroy_picker.corpora import Corpus
from leeroy_picker.files import Refused
from leeroy_picker.public import Context, Reply, Talk

from conftest import DIGEST, check_event

SAMPLE = Path(__file__).with_name("fixtures") / "irc_sample.txt"
PRESET = {"model": "live", "think": False, "options": {"temperature": 0.9, "min_p": 0.05, "top_p": 1.0,
                                                       "num_predict": 80, "num_ctx": 4096, "stop": ["\n\n"]}}


def talk(corpus: str, people: int, each: int) -> Talk:
    """An invented corpus: every person answers `each` times, one to three lines of other people."""
    rng = random.Random(corpus)
    out = []
    for p in range(people):
        for k in range(each):
            others = tuple(f"{corpus}-{rng.choice([x for x in range(people) if x != p])}" for _ in range(rng.randint(1, 3)))
            out.append(Reply(f"{corpus}:{p}:{k}", f"{corpus}-{p}", tuple(f"line {i} to {p} {k}" for i in range(len(others))),
                             others, f"answer {p} {k}"))
    return Talk(corpus, tuple(out))


FIXTURE_CORPORA = (talk("irc_disentanglement", 700, 4), talk("twitchchat", 500, 5))


def held_out_speaker_share(contexts) -> float:
    held = {c.speaker for c in contexts if c.split == "holdout_speakers"}
    return len(held) / len({c.speaker for c in contexts})


def twitch_share(contexts) -> float:
    return sum(c.corpus == "twitchchat" for c in contexts) / len(contexts)


def test_sample_holds_out_ten_percent_of_speakers_and_caps_twitch():
    ctx = public.sample(FIXTURE_CORPORA, n=500, seed="s")
    assert len(ctx) == 500
    assert 0.08 <= held_out_speaker_share(ctx) <= 0.12 and 0.15 < twitch_share(ctx) <= 0.20
    for split in ("train", "holdout_speakers"):
        assert twitch_share([c for c in ctx if c.split == split]) <= 0.20
    assert not {c.speaker for c in ctx if c.split == "train"} & {c.speaker for c in ctx if c.split != "train"}


def test_twitch_stays_under_its_share_when_the_other_corpus_runs_short():
    ctx = public.sample((talk("irc_disentanglement", 60, 1), FIXTURE_CORPORA[1]), n=2000, seed="s")
    assert 0 < len(ctx) < 100 and 0 < twitch_share(ctx) <= 0.20


def test_a_held_out_speaker_is_not_even_in_a_training_context():
    said_by = {r.id: r for t in FIXTURE_CORPORA for r in t.replies}
    ctx = public.sample(FIXTURE_CORPORA[:1], n=2800, seed="s")
    held = {c.speaker for c in ctx if c.split == "holdout_speakers"}
    train = [c for c in ctx if c.split == "train"]
    assert held and train and not any(held.intersection(said_by[c.id].others) for c in train)


def test_sample_depends_on_the_seed_only():
    flipped = tuple(Talk(t.corpus, t.replies[::-1]) for t in FIXTURE_CORPORA[::-1])
    first = public.sample(FIXTURE_CORPORA, n=300, seed="s")
    assert first == public.sample(flipped, n=300, seed="s")
    assert first != public.sample(FIXTURE_CORPORA, n=300, seed="t")
    # shuffled, so a run that stops early has replies of both splits and both corpora
    assert len({(c.split, c.corpus) for c in first[:150]}) == 4


def test_sample_takes_one_reply_of_everybody_before_a_second_of_anybody():
    loud = Talk("irc_disentanglement", tuple(Reply(f"loud:{k}", "loud", ("hi",), ("quiet",), "yo") for k in range(5000)))
    both = Talk("irc_disentanglement", FIXTURE_CORPORA[0].replies + loud.replies)
    assert max(Counter(c.speaker for c in public.sample([both], n=400, seed="s")).values()) == 1


def test_twitch_contexts_are_the_last_line_alone():
    ctx = public.sample(FIXTURE_CORPORA, n=500, seed="s")
    assert {len(c.lines) for c in ctx if c.corpus == "twitchchat"} == {1}
    assert max(len(c.lines) for c in ctx if c.corpus != "twitchchat") == 3


def test_sample_counts_and_warns_about_too_few_held_out(events):
    public.sample(FIXTURE_CORPORA, n=2000, seed="s", emit=events.emit)
    assert events[0]["contexts"] == 2000 and events[0]["holdout_speakers"] == 200 and events.warnings() == []
    del events[:]
    public.sample(FIXTURE_CORPORA, n=1990, seed="s", emit=events.emit)
    assert events[-1] == {"type": "eval", "few_holdout_pairs": 199, "gate_needs": 200}
    del events[:]
    public.sample(FIXTURE_CORPORA[:1], n=9000, seed="s", emit=events.emit)
    assert events.warnings() == ["fewer_than_asked"]


# -- the IRC reader --------------------------------------------------------------------------------

LINKS = "1 1 -\n1 2 -\n2 3 -\n3 4 -\n4 5 -\n1 6 -\n5 8 -\n8 9 -\n8 11 -\n6 12 -\n8 13 -\n13 14 -\n13 15 -\n11 16 -\n13 16 -\n"
LINKS += "4 7 -\n16 17 -\n17 18 -\n18 19 -\n"
ELSEWHERE = "[09:00] <tib> a printer is a printer\n" + "[09:01] <oona> my printer agrees\n" * 5


def irc_talk(tmp_path, sessions: dict[str, tuple[str, str]]) -> Talk:
    """What the reader makes of invented sessions, a log and its links each."""
    texts = {f"data/{name}.{kind}.txt": text for name, session in sessions.items()
             for kind, text in zip(("ascii", "annotation"), session)}
    folder = tmp_path / "invented" / "r1"
    (folder / "data").mkdir(parents=True)
    for name, text in texts.items():
        (folder / name).write_bytes(text.encode())
    files = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in texts.items()}
    corpus = Corpus(name="invented", enabled=True, format="irc", revision="r1", files=files, bots=("HelpBot",))
    return public.read_talk(corpus, tmp_path)


@pytest.fixture
def session(tmp_path):
    """The invented session of irc_sample.txt, and one whose people use a nick of it as a word."""
    return irc_talk(tmp_path, {"one": (SAMPLE.read_text(encoding="utf-8"), LINKS), "two": (ELSEWHERE, "0 0 -\n0 1 -\n")})


@pytest.fixture
def irc(session):
    return {r.id.partition("one:")[2]: r for r in session.replies if "one:" in r.id}


def test_irc_replies_come_with_the_lines_they_answer(irc):
    assert irc["2"].lines == ("Hi all, my printer makes a grinding sound",)
    assert irc["2"].text == "did you turn it off and on?"
    assert irc["8"].lines == ("did you turn it off and on?", "[NAME] yes twice!",
                              "then open the lid and look for paper", "is that [NAME]'s printer again? lol")
    assert irc["16"].lines[-1] == "ok found it, there was a pen inside"    # the newest line it answers


def test_irc_leaves_out_what_is_no_reply_typed_to_a_person(irc):
    # 3, 17 and 19 open with a name, 6 is a bot's and 7 a command to it, 9 goes on
    # with its own line, 12 answers the bot, 14 is empty once normalized, 15 lost a character in the
    # corpus's ASCII copy
    assert sorted(irc, key=int) == ["2", "4", "5", "8", "11", "13", "16", "18"]


def test_replies_left_out_for_an_opening_nick_are_counted(session, events):
    assert len(session.opened_with_nick) == 3
    public.sample([session, Talk("another", (), session.opened_with_nick)], n=1, seed="s", emit=events.emit)
    assert events[0]["left_out_human_nick"] == 6


def shape(event) -> dict:
    return {k: v for k, v in event.items() if k.startswith(("all_", "kept_"))}


def test_the_counts_show_what_the_rule_of_form_does_to_length_and_place(session, events, tmp_path):
    """Kept: 7, 8, 6, 7, 6, 8, 1, 5 and 3 words; left out, without the nick: 2, 2 and 3. Two of the kept answer
    a line that answers none."""
    public.sample([session], n=9, seed="s", emit=events.emit)
    assert shape(events[0]) == {
        "all_replies": 12, "all_words_median": 5.5, "all_one_word_share": 0.0833, "all_first_answer_share": 0.1667,
        "kept_replies": 9, "kept_words_median": 6, "kept_one_word_share": 0.1111, "kept_first_answer_share": 0.2222}
    del events[:]
    first = irc_talk(tmp_path / "2", {"a": (
        "[10:00] <wrenling> anyone here\n[10:01] <marmot> wrenling: , me\n[10:02] <wrenling> good good\n", "0 1 -\n1 2 -\n")})
    public.sample([first], n=1, seed="s", emit=events.emit)
    assert shape(events[0]) == {
        "all_replies": 2, "all_words_median": 1.5, "all_one_word_share": 0.5, "all_first_answer_share": 0.5,
        "kept_replies": 1, "kept_words_median": 2, "kept_one_word_share": 0.0, "kept_first_answer_share": 0.0}


def test_a_corpus_without_replies_has_no_shape(events):
    public.sample([Talk("another", ())], n=1, seed="s", emit=events.emit)
    assert shape(events[0]) == {"all_replies": 0, "kept_replies": 0}


def test_irc_a_person_who_changes_nick_stays_one_person(tmp_path):
    talk = irc_talk(tmp_path, {
        "a": ("[10:00] <marmot> hi you\n[10:01] <abelard> new nick, who dis\n", "0 1 -\n"),
        "b": ("[10:00] <wrenling> anyone here\n=== wrenling is now known as Ottoline_\n[10:01] <ottoline> hello again\n"
              "[10:02] <marmot> hi you\n", "0 2 -\n2 3 -\n"),
        "c": ("=== Ottoline is now known as abelard\n[10:00] <marmot> any news\n[10:01] <wrenling> none yet\n", "1 2 -\n")})
    by = {r.id.partition(":")[2]: r for r in talk.replies}
    assert sorted(by) == ["a:1", "b:3", "c:2"]          # b:2 goes on under a new nick: no reply to another
    assert by["a:1"].speaker == by["c:2"].speaker == by["b:3"].others[-1] != by["b:3"].speaker


def test_irc_masks_nicks_but_no_ordinary_word_that_is_one(irc):
    assert irc["5"].text == "is that [NAME]'s printer again? lol"
    assert irc["8"].text == "it is always the damn tray, [NAME]"           # marmot, for marmot_
    assert irc["11"].text == "the printer here does the same"
    # zorblat never says a word: an opening "word:" makes a nick too
    assert irc["18"].text == "i think [NAME] went home" and irc["18"].lines[-1] == "[NAME] you here?"


def test_irc_speakers_are_opaque_and_a_nick_in_another_spelling_is_one_person(irc):
    everything = json.dumps([[r.id, r.speaker, *r.others, *r.lines, r.text] for r in irc.values()]).lower()
    assert not any(nick in everything for nick in ("wrenling", "ottoline", "marmot"))
    assert irc["2"].speaker == irc["4"].speaker != irc["5"].speaker
    assert public.person("invented", "Marmot_") == public.person("invented", "marmot|away") == irc["5"].speaker


# -- the live model's replies ----------------------------------------------------------------------

def contexts(n=6) -> list[Context]:
    return [Context(f"ctx-{i}", "irc_disentanglement", f"p{i}", ("anyone awake", f"my cat ate my homework (ctx-{i})"),
                    "same lol", "train") for i in range(1, n + 1)]


class Stopped(Exception):
    pass


def run_generate(server, tmp_path, *, stop_after=None, preset=PRESET, ctx=None, slots=1, emit=print, **more):
    """`stop_after`: the run ends as if its process was killed, that many replies in."""
    seen = []

    def watch(event):
        emit(event)
        seen.append(check_event(event))
        if stop_after and sum(e["type"] == "step" for e in seen) == stop_after:
            raise Stopped
    try:
        public.generate(ctx or contexts(), ollama=server.url, model="live", preset=preset, out=tmp_path / "replies",
                        slots=slots, emit=watch, **more)
    except Stopped:
        pass
    return seen


def replies(tmp_path) -> list[dict]:
    [path] = (tmp_path / "replies").glob("*/replies.jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_generate_sends_the_live_preset_and_the_neutral_card(fake_ollama, tmp_path):
    run_generate(fake_ollama, tmp_path)
    first = fake_ollama.requests[0]
    assert first["options"] == PRESET["options"] and first["messages"][0] == {"role": "system", "content": CHATTER_CARD}
    assert first["think"] is False and first["messages"][1:] == [
        {"role": "user", "content": "anyone awake\nmy cat ate my homework (ctx-1)"}]


def test_generate_leaves_think_out_only_when_the_preset_does(fake_ollama, tmp_path):
    run_generate(fake_ollama, tmp_path, preset={**PRESET, "think": None})
    assert "think" not in fake_ollama.requests[0]
    for bad in ({"model": "live", "options": PRESET["options"]}, {**PRESET, "options": {}}):
        with pytest.raises(Refused):
            run_generate(fake_ollama, tmp_path / "2", preset=bad)


def test_generate_resumes_by_context_id(fake_ollama, tmp_path):
    run_generate(fake_ollama, tmp_path, stop_after=3)
    assert len(replies(tmp_path)) == 3
    run_generate(fake_ollama, tmp_path)
    assert fake_ollama.context_ids_requested.count("ctx-1") == 1
    assert sorted(r["id"] for r in replies(tmp_path)) == [c.id for c in contexts()]
    assert {r["reply"] for r in replies(tmp_path)} == {"Haha yeah, same here!"}


def test_generate_asks_again_for_a_half_written_reply_and_a_changed_context(fake_ollama, tmp_path):
    run_generate(fake_ollama, tmp_path)
    [path] = (tmp_path / "replies").glob("*/replies.jsonl")
    path.write_bytes(path.read_bytes()[:-9])
    run_generate(fake_ollama, tmp_path)
    assert fake_ollama.context_ids_requested.count("ctx-6") == 2 and len(replies(tmp_path)) == 6
    other = [Context("ctx-1", "irc_disentanglement", "p1", ("a new line (ctx-1)",), "same lol", "train")]
    run_generate(fake_ollama, tmp_path, ctx=other)
    assert fake_ollama.context_ids_requested.count("ctx-1") == 2


def test_replies_belong_to_the_live_models_digest(fake_ollama, tmp_path):
    run_generate(fake_ollama, tmp_path)
    fake_ollama.digest = "cd" * 32
    run_generate(fake_ollama, tmp_path)
    assert len(fake_ollama.requests) == 12
    assert {p.name for p in (tmp_path / "replies").iterdir()} == {"ab" * 32, "cd" * 32}


def test_generate_asks_only_the_weights_it_was_told(fake_ollama, tmp_path):
    """`train` reads the folder of the ones its plan was made with, where older replies may be."""
    run_generate(fake_ollama, tmp_path, stop_after=3, digest=DIGEST)
    fake_ollama.digest = "cd" * 32
    with pytest.raises(Refused, match="live_model_changed"):
        run_generate(fake_ollama, tmp_path, digest=DIGEST)
    assert len(fake_ollama.requests) == 3 and [p.name for p in (tmp_path / "replies").iterdir()] == [DIGEST]


def test_a_digest_that_is_none_names_no_folder(fake_ollama, tmp_path):
    fake_ollama.digest = "../elsewhere"
    with pytest.raises(public.OllamaError):
        run_generate(fake_ollama, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_generate_refuses_to_add_to_replies_of_another_preset(fake_ollama, tmp_path):
    run_generate(fake_ollama, tmp_path, stop_after=1)
    with pytest.raises(Refused):
        run_generate(fake_ollama, tmp_path, preset={**PRESET, "options": {**PRESET["options"], "temperature": 0.2}})


def test_generate_refuses_to_add_to_replies_to_another_card(fake_ollama, tmp_path, monkeypatch):
    run_generate(fake_ollama, tmp_path, stop_after=1)
    monkeypatch.setattr(public, "CHATTER_CARD", "another card")
    with pytest.raises(Refused, match="replies_of_another_preset"):
        run_generate(fake_ollama, tmp_path)


def test_replies_are_checked_against_what_would_be_sent_now(fake_ollama, tmp_path, monkeypatch):
    folder = tmp_path / "replies" / DIGEST
    public.check_replies(folder, PRESET)        # none yet
    assert not folder.exists()
    run_generate(fake_ollama, tmp_path, stop_after=3)
    was = {p.name: p.read_bytes() for p in folder.iterdir()}
    public.check_replies(folder, PRESET)
    public.check_replies(folder, {**PRESET, "model": "the same weights under another tag"})
    for other in ({"think": None}, {"options": {**PRESET["options"], "temperature": 0.2}}):
        with pytest.raises(Refused, match="replies_of_another_preset"):
            public.check_replies(folder, {**PRESET, **other})
    with monkeypatch.context() as changed:
        changed.setattr(public, "CHATTER_CARD", "another card")
        with pytest.raises(Refused, match="replies_of_another_preset"):
            public.check_replies(folder, PRESET)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == was


@pytest.mark.parametrize("raw", [None, b"", b'{"card": "You are'])
def test_replies_without_a_setup_are_nobodys(fake_ollama, tmp_path, raw):
    """Killed while it was written, or deleted by hand: the replies would pass for today's."""
    run_generate(fake_ollama, tmp_path)
    setup = tmp_path / "replies" / DIGEST / "setup.json"
    setup.unlink()
    if raw is not None:
        setup.write_bytes(raw)
    with pytest.raises(Refused, match="replies_of_another_preset"):
        run_generate(fake_ollama, tmp_path)
    assert len(fake_ollama.requests) == 6


def test_a_run_killed_while_it_wrote_the_setup_goes_on(fake_ollama, tmp_path, monkeypatch):
    """Half a setup would pass for another preset's, though no reply was asked for yet."""
    with monkeypatch.context() as killed:
        for name in ("write_text", "write_bytes"):
            def half(self, what, *args, real=getattr(Path, name), **kw):
                real(self, what[:20], *args, **kw)
                raise KeyboardInterrupt
            killed.setattr(Path, name, half)
        with pytest.raises(KeyboardInterrupt):
            run_generate(fake_ollama, tmp_path)
    assert fake_ollama.requests == []
    run_generate(fake_ollama, tmp_path)
    assert len(replies(tmp_path)) == 6
    assert sorted(p.name for p in (tmp_path / "replies" / DIGEST).iterdir()) == ["replies.jsonl", "setup.json"]


def test_generate_keeps_its_slots_busy_and_asks_each_context_once(fake_ollama, tmp_path):
    fake_ollama.delay = lambda body: 0.05
    run_generate(fake_ollama, tmp_path, ctx=contexts(25), slots=4)
    assert fake_ollama.most == 4
    assert Counter(fake_ollama.context_ids_requested) == Counter(c.id for c in contexts(25))


def test_a_reply_is_in_the_file_before_its_event(fake_ollama, tmp_path):
    def check(event):
        if event["type"] == "step":
            assert len(replies(tmp_path)) == event["step"]
    run_generate(fake_ollama, tmp_path, emit=check)


def test_generate_goes_on_while_some_replies_come(fake_ollama, tmp_path):
    fake_ollama.broken = lambda body: body["messages"][-1]["content"][-2] in "13579"
    seen = run_generate(fake_ollama, tmp_path, ctx=contexts(60))
    assert {k: v for k, v in seen[-1].items() if "left_out" not in k} == {
        "type": "eval", "written": 30, "failed": 30, "failed_http_500": 30}


def test_generate_skips_a_failed_reply_and_stops_when_the_model_keeps_failing(fake_ollama, tmp_path):
    fake_ollama.broken = lambda body: "(ctx-2)" in body["messages"][-1]["content"]
    seen = run_generate(fake_ollama, tmp_path)
    assert seen[-1]["written"] == 5 and seen[-1]["failed"] == 1
    fake_ollama.broken = lambda body: True
    before = len(fake_ollama.requests)
    with pytest.raises(public.OllamaError):
        run_generate(fake_ollama, tmp_path / "2", ctx=contexts(60), slots=2)
    assert len(fake_ollama.requests) - before < 60


def number(body) -> int:
    return int(body["messages"][-1]["content"].rpartition("-")[2].rstrip(")"))


def test_generate_counts_the_replies_a_merge_will_leave_out(fake_ollama, tmp_path):
    say = {1: "[NAME]: yeah", 2: "yeah <think>and", 3: " ?! ", 4: "<think>a</think>@[NAME] yeah"}
    fake_ollama.reply = lambda body: say.get(number(body), "yeah [NAME]")
    seen = run_generate(fake_ollama, tmp_path, ctx=contexts(12))
    assert seen[-1] == {"type": "eval", "written": 12, "failed": 0, "left_out_model_nick": 2,
                        "left_out_model_think": 1, "left_out_model_empty": 1}
    assert {r["reply"] for r in replies(tmp_path)} == {*say.values(), "yeah [NAME]"}       # kept as they came


def test_generate_warns_when_more_than_a_third_would_be_left_out_cached_ones_too(fake_ollama, tmp_path):
    fake_ollama.reply = lambda body: "[NAME], yeah" if number(body) <= 4 else "yeah"
    run_generate(fake_ollama, tmp_path, ctx=contexts(12))
    asked = len(fake_ollama.requests)
    assert run_generate(fake_ollama, tmp_path, ctx=contexts(12))[-1]["left_out_model_nick"] == 4     # just a third
    seen = run_generate(fake_ollama, tmp_path, ctx=contexts(11))
    assert seen[-1] == {"type": "eval", "many_left_out": 4, "model_replies": 11}
    assert seen[-2]["written"] == 0 and len(fake_ollama.requests) == asked


@pytest.mark.parametrize("url", ["http://192.0.2.1:9", "https://127.0.0.1:9", "http://example.invalid"])
def test_only_this_machines_ollama_is_asked(url, tmp_path):
    with pytest.raises(Refused, match="ollama_not_local"):
        public.generate(contexts(), ollama=url, model="live", preset=PRESET, out=tmp_path, emit=print)


def test_events_and_logs_carry_no_text(fake_ollama, tmp_path, capfd):
    run_generate(fake_ollama, tmp_path)
    fake_ollama.broken = lambda body: True
    with pytest.raises(public.OllamaError):
        run_generate(fake_ollama, tmp_path / "2", ctx=contexts(60))
    said = "".join(capfd.readouterr())
    assert "written" in said and not any(text in said for text in ("regular person", "homework", "awake", "same lol", "Haha"))
