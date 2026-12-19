# tests/life/test_shape.py
import json
import random, statistics
from collections import Counter
from dataclasses import dataclass, replace
from enum import StrEnum

from leeroy_mind.life.presence import Attention
from leeroy_mind.personas.schema import Typing
from leeroy_mind.talk.shape import Shape, ShapeContext, draw_shape, dm_words_for, shape_line
from leeroy_mind.talk.turns import TurnKind

T = Typing(case="lower", end_punct="none", emoticons=(), emoticon_rate=0.0, abbreviations={},
           typo_rate=0.0, words_per_line=(3, 8), split_rate=0.3, chars_per_sec=5.0)
OWED = ShapeContext(family="whisper", kind=TurnKind.REPLY_HUMAN, owed=True, intent=None, typing=T,
                    attention=None, state=None, late_by=0.0, his_words=12, discord_words=90,
                    dm_words=200, dm_mirror=5, realism=True, two_lines=False)

def test_owed_is_never_left_reacted_or_one_word():   # Review Focus 4
    for fam in ("game", "whisper", "discord", "dm", "group"):
        got = {draw_shape(replace(OWED, family=fam), random.Random(i)).shape for i in range(500)}
        assert not got & {Shape.LEAVE, Shape.REACTION, Shape.ONE_WORD}

def test_non_owed_channel_can_leave_or_react():
    ctx = replace(OWED, family="discord", owed=False)
    got = {draw_shape(ctx, random.Random(i)).shape for i in range(500)}
    assert {Shape.LEAVE, Shape.REACTION} <= got

def test_late_is_forced_in_game():
    assert draw_shape(replace(OWED, late_by=900.0), random.Random(1)).shape is Shape.LATE

def test_dm_mirror_dial():
    rng = random.Random(3)
    assert dm_words_for(28, T, 0, 200, rng) == 200
    tight = [dm_words_for(10, T, 10, 200, random.Random(i)) for i in range(1000)]
    assert sorted(tight)[950] <= 30
    mid = statistics.median(dm_words_for(28, T, 5, 200, random.Random(i)) for i in range(1000))
    assert 8 <= mid <= 16  # round 1 task 15: matches or undershoots his 28

def test_one_word_draws_are_small():
    ctx = replace(OWED, owed=False, family="game", kind=TurnKind.CONTINUE)
    ones = [d for d in (draw_shape(ctx, random.Random(i)) for i in range(300)) if d.shape is Shape.ONE_WORD]
    assert ones and all((d.num_predict, d.lines) == (24, 1) and 1 <= d.words <= 3 for d in ones)

def test_late_line_copy():
    from leeroy_mind.talk.shape import ShapeDraw
    line = shape_line(ShapeDraw(Shape.LATE, 6, 1, None), OWED, forms=("he", "him", "his"), excuse="at work")
    assert line == "You're only now seeing this (you were at work): say so in a few words, then answer."


# Stand-ins for Task 3's State and Task 4's Intent (Task 1's Attention is the real one, #330):
# talk.shape reads them by member name (an enum's `.name`, lower case) and by the `energy` /
# `social` attributes only.
class Intent(StrEnum):
    VENT = "vent"
    ASK = "ask"
    REACT = "react"
    BOUNDARY = "boundary"
    LOGISTICS = "logistics"
    SMALL_TALK = "small_talk"


@dataclass(frozen=True)
class State:
    energy: float = 0.0
    social: float = 0.0


def _shares(ctx, n=2000):
    got = Counter(draw_shape(ctx, random.Random(i)).shape for i in range(n))
    return {s: got[s] / n for s in Shape}


def test_owed_game_matches_its_row():
    s = _shares(replace(OWED, family="game"), 4000)
    assert abs(s[Shape.SHORT] - 0.65 / 0.97) < 0.04  # burst x(0.5 + 0.3): .15 -> .12
    assert abs(s[Shape.QUESTION] - 0.20 / 0.97) < 0.03
    assert s[Shape.PARAGRAPH] == 0


def test_intent_multipliers():
    base = _shares(OWED)[Shape.QUESTION]
    assert _shares(replace(OWED, intent=Intent.ASK))[Shape.QUESTION] > 2 * base
    react = replace(OWED, family="discord", owed=False, intent=Intent.REACT)
    plain = replace(react, intent=Intent.SMALL_TALK)
    assert _shares(react)[Shape.REACTION] > 1.5 * _shares(plain)[Shape.REACTION]
    vent = replace(OWED, family="discord", intent=Intent.VENT)
    assert _shares(vent)[Shape.PARAGRAPH] > _shares(replace(vent, intent=None))[Shape.PARAGRAPH]


def test_a_plain_want_code_counts_as_its_intent():
    from leeroy_mind.talk.beat import WANTS  # think-dm's want codes (#329)
    assert {"react", "ask", "vent", "boundary", "logistics"} <= set(WANTS)
    assert _shares(replace(OWED, intent="ask")) == _shares(replace(OWED, intent=Intent.ASK))


def test_attention_and_state_multipliers():
    ctx = replace(OWED, family="discord")
    glancing = _shares(replace(ctx, attention=Attention.GLANCING))
    full = _shares(replace(ctx, attention=Attention.FULL))
    half = _shares(replace(ctx, attention=Attention.HALF))
    none = _shares(replace(ctx, attention=Attention.NONE))
    assert glancing[Shape.PARAGRAPH] < 0.5 * full[Shape.PARAGRAPH]
    assert glancing[Shape.SHORT] > full[Shape.SHORT]
    assert half[Shape.PARAGRAPH] < 0.8 * full[Shape.PARAGRAPH]
    assert none == full  # only glancing and half move the odds
    chan = replace(ctx, owed=False)
    tired = _shares(replace(chan, state=State(energy=-0.5)))
    rested = _shares(replace(chan, state=State()))
    assert tired[Shape.ONE_WORD] > rested[Shape.ONE_WORD]
    assert tired[Shape.PARAGRAPH] < rested[Shape.PARAGRAPH]
    withdrawn = _shares(replace(chan, state=State(social=-0.5)))
    assert withdrawn[Shape.LEAVE] > rested[Shape.LEAVE]


def test_reaction_in_game_becomes_one_word():
    ctx = replace(OWED, family="game", owed=False, kind=TurnKind.CONTINUE, intent=Intent.REACT)
    assert all(draw_shape(ctx, random.Random(i)).shape is not Shape.REACTION for i in range(500))


def test_discord_burst_needs_realism():
    for fam in ("discord", "dm", "group"):
        ctx = replace(OWED, family=fam, realism=False)
        assert all(draw_shape(ctx, random.Random(i)).shape is not Shape.BURST for i in range(500))
    assert Shape.BURST in {draw_shape(replace(OWED, realism=False), random.Random(i)).shape
                           for i in range(500)}  # the game's two lines need no realism


def test_private_turns_are_never_left_on_read():
    for fam in ("whisper", "dm"):
        ctx = replace(OWED, family=fam, owed=False, kind=TurnKind.CONTINUE)
        got = {draw_shape(ctx, random.Random(i)).shape for i in range(500)}
        assert not got & {Shape.LEAVE, Shape.REACTION, Shape.ONE_WORD}


def test_open_and_flirt_rows():
    opener = {draw_shape(replace(OWED, owed=False, kind=TurnKind.OPEN, family=fam),
                         random.Random(i)).shape for fam in ("game", "discord") for i in range(500)}
    assert not opener & {Shape.LEAVE, Shape.REACTION, Shape.ONE_WORD}
    game_open = {draw_shape(replace(OWED, owed=False, kind=TurnKind.OPEN, family="game"),
                            random.Random(i)).shape for i in range(500)}
    assert Shape.PARAGRAPH not in game_open
    flirt = {draw_shape(replace(OWED, owed=False, kind=TurnKind.FLIRT), random.Random(i)).shape
             for i in range(500)}
    assert flirt == {Shape.SHORT, Shape.BURST, Shape.QUESTION}


def test_other_kinds_keep_one_short_line():
    for kind in (TurnKind.GZ, TurnKind.CALLOUT, TurnKind.GREET):
        ctx = replace(OWED, family="game", owed=False, kind=kind)
        assert {draw_shape(ctx, random.Random(i)).shape for i in range(200)} == {Shape.SHORT}


def test_words_lines_and_num_predict():
    from leeroy_mind.talk.discord_length import num_predict
    for i in range(200):
        d = draw_shape(OWED, random.Random(i))
        if d.shape in (Shape.SHORT, Shape.QUESTION):
            assert d.lines == 1 and 3 <= d.words <= 8 and d.num_predict is None
        if d.shape is Shape.BURST:
            assert d.lines == 2 and 6 <= d.words <= 16 and d.num_predict is None
        c = draw_shape(replace(OWED, family="discord"), random.Random(i))
        if c.shape in (Shape.SHORT, Shape.QUESTION):
            assert (c.words, c.lines, c.num_predict) == (20, 1, num_predict(20))
        if c.shape is Shape.PARAGRAPH:
            assert (c.words, c.lines, c.num_predict) == (90, 1, num_predict(90))
        if c.shape is Shape.BURST:
            assert 2 <= c.lines <= 3 and c.words == 45
        x = draw_shape(replace(OWED, family="discord", owed=False), random.Random(i))
        if x.shape in (Shape.LEAVE, Shape.REACTION):
            assert (x.words, x.lines, x.num_predict) == (0, 0, None)


def test_two_lines_keeps_two_lines():
    ctx = replace(OWED, two_lines=True)
    for i in range(300):
        d = draw_shape(ctx, random.Random(i))
        assert d.lines == 2 and 6 <= d.words <= 16


def test_two_lines_keeps_two_lines_when_late():   # review #331 P2-1
    ctx = replace(OWED, two_lines=True, late_by=900.0)
    for i in range(100):
        d = draw_shape(ctx, random.Random(i))
        assert d.shape is Shape.LATE and d.lines == 2 and 6 <= d.words <= 16
    assert draw_shape(replace(ctx, two_lines=False), random.Random(1)).lines == 1


def test_dm_mirror_zero_is_todays_dm():
    from leeroy_mind.talk.discord_length import num_predict
    from leeroy_mind.talk.prompt import DISCORD_DM
    for owed, kind in ((True, TurnKind.REPLY_HUMAN), (False, TurnKind.OPEN)):
        ctx = replace(OWED, family="dm", dm_mirror=0, owed=owed, kind=kind)
        for i in range(50):
            d = draw_shape(ctx, random.Random(i))
            assert (d.shape, d.words, d.lines, d.num_predict) == (Shape.PARAGRAPH, 200, 1, num_predict(200))
            assert shape_line(d, ctx, forms=("he", "him", "his")) == DISCORD_DM.format(words=200, they="he")


def test_dm_lengths_follow_the_mirror():
    ctx = replace(OWED, family="dm", his_words=10, dm_mirror=10)
    words = [draw_shape(ctx, random.Random(i)).words for i in range(500)]
    assert max(words) <= 50 and min(words) >= 3


def test_dm_mirror_follows_his_length_with_a_spread():   # review #331 ruling
    def spread(his):
        w = sorted(dm_words_for(his, T, 5, 200, random.Random(i)) for i in range(2000))
        return w[200], w[1000], w[1800]
    short, mid, long = spread(3), spread(28), spread(120)
    # his short lines cap her (self-play audit, 2026-11-17; test_short_lines.py)
    # round 1 task 15: she matches or undershoots him instead of inflating
    assert 5 <= short[1] <= 8 and 8 <= mid[1] <= 15 and 12 <= long[1] <= 26
    assert mid[2] / mid[0] >= 1.4  # a distribution for one message, not one length
    assert dm_words_for(28, T, 0, 200, random.Random(1)) == 200


def test_dm_words_for_matches_or_undershoots():
    import math
    rng = random.Random(7)
    his = [max(1, round(random.Random(i).lognormvariate(math.log(13), 0.8))) for i in range(4000)]
    out = [dm_words_for(h, T, 8, 200, rng) for h in his]
    ratios = sorted(o / h for o, h in zip(out, his))
    assert 0.6 <= ratios[len(ratios) // 2] <= 1.0
    assert sum(o < h for o, h in zip(out, his)) / len(out) >= 0.35
    assert sorted(out)[int(0.9 * len(out))] <= 40
    for lo, hi in ((6, 15), (16, 40), (41, 999)):
        pairs = [(o, h) for o, h in zip(out, his) if lo <= h <= hi]
        assert statistics.median(o for o, _ in pairs) <= statistics.median(h for _, h in pairs)


def test_dm_mirror_zero_keeps_the_cap():
    assert dm_words_for(14, T, 0, 200, random.Random(1)) == 200


def test_zero_setting_is_one_short_line():
    for fam, ctx in (("discord", replace(OWED, family="discord", discord_words=0)),
                     ("dm", replace(OWED, family="dm", dm_words=0))):
        for i in range(200):
            d = draw_shape(ctx, random.Random(i))
            assert d.shape is not Shape.PARAGRAPH, fam
            assert d.num_predict is None and d.words <= 16, fam


def test_draws_are_deterministic():
    ctx = replace(OWED, family="discord", owed=False)
    assert ([draw_shape(ctx, random.Random(7)) for _ in range(3)]
            == [draw_shape(ctx, random.Random(7)) for _ in range(3)])


def test_shape_lines():
    from leeroy_mind.talk.prompt import DISCORD_DM, DISCORD_LENGTH
    from leeroy_mind.talk.shape import ShapeDraw
    him = ("he", "him", "his")
    her = ("she", "her", "her")
    dm = replace(OWED, family="dm")
    chan = replace(OWED, family="discord")
    assert shape_line(ShapeDraw(Shape.ONE_WORD, 2, 1, 24), OWED, forms=him) == "Just a word or two this time."
    assert shape_line(ShapeDraw(Shape.SHORT, 7, 1, None), OWED, forms=him) == "One short line, about 7 words."
    assert shape_line(ShapeDraw(Shape.SHORT, 40, 1, 88), dm, forms=him) == (
        "This is your private Discord DM, not the game: a sentence or two (at most about 40 "
        "words). No line breaks.")
    # the plan's copy where the system message states no usual line ([talk] situation on)...
    assert shape_line(ShapeDraw(Shape.BURST, 12, 2, None), OWED, forms=him, usual=False) == (
        "Say it as two quick lines, the way you'd double-text.")
    # ...and the exception to it where comms_rules states one (review of #333, requirement 7)
    assert shape_line(ShapeDraw(Shape.BURST, 12, 2, None), OWED, forms=him) == (
        "Say it as two quick lines, more than your usual one line, the way you'd double-text.")
    # Discord says its medium first and a burst its words (review of #331, P2-2 and P3-3)
    assert shape_line(ShapeDraw(Shape.BURST, 45, 3, 96), chan, forms=him, usual=False) == (
        "This is Discord chat, not the game. Say it as two or three quick messages, the way "
        "you'd double-text: short sentences, about 45 words in all, no line breaks.")
    assert shape_line(ShapeDraw(Shape.BURST, 45, 3, 96), chan, forms=him).startswith(
        "This is Discord chat, not the game, so more than your usual one line. Say it as two")
    assert shape_line(ShapeDraw(Shape.BURST, 40, 2, 88), dm, forms=him) == (
        "This is your private Discord DM, not the game. Say it as two or three quick messages, "
        "the way you'd double-text: short sentences, about 40 words in all, no line breaks.")
    # a DM of more than FEW_WORDS (50) reads in today's DM wording (review of #343, P2-1)
    assert shape_line(ShapeDraw(Shape.BURST, 60, 2, 120), dm, forms=him) == (
        DISCORD_DM.format(words=60, they="he") + " Keep the sentences short, the way you'd double-text.")
    assert shape_line(ShapeDraw(Shape.QUESTION, 7, 1, None), OWED, forms=her) == (
        "Keep it short and ask her something back.")
    assert shape_line(ShapeDraw(Shape.QUESTION, 44, 1, 95), dm, forms=him) == (
        "This is your private Discord DM, not the game. Keep it to about 44 words and ask him "
        "something back. No line breaks.")
    assert shape_line(ShapeDraw(Shape.QUESTION, 64, 1, 127), dm, forms=him) == (
        DISCORD_DM.format(words=64, they="he") + " Ask him something back.")
    assert shape_line(ShapeDraw(Shape.SHORT, 20, 1, 80), chan, forms=him) == (
        "This is Discord chat, not the game. One short line, about 20 words.")
    assert shape_line(ShapeDraw(Shape.ONE_WORD, 2, 1, 24), chan, forms=him) == (
        "This is Discord chat, not the game. Just a word or two this time.")
    assert shape_line(ShapeDraw(Shape.LATE, 6, 1, None), OWED, forms=him) == (
        "You're only now seeing this: say so in a few words, then answer.")
    assert shape_line(ShapeDraw(Shape.PARAGRAPH, 90, 1, 168), chan, forms=him) == (
        DISCORD_LENGTH.format(where="Discord chat", words=90))
    assert "usual one line" not in shape_line(ShapeDraw(Shape.PARAGRAPH, 90, 1, 168), chan,
                                              forms=him, usual=False)
    for shape in (Shape.LEAVE, Shape.REACTION):
        assert shape_line(ShapeDraw(shape, 0, 0, None), chan, forms=him) == ""


def test_two_lines_copy_says_a_line_or_two():
    from leeroy_mind.talk.shape import ShapeDraw
    ctx = replace(OWED, two_lines=True)
    line = shape_line(ShapeDraw(Shape.SHORT, 12, 2, None), ctx, forms=("he", "him", "his"))
    assert line == "Say it in a line or two, more than your usual one line, about 12 words."
    assert "One short line" not in line
    ask = shape_line(ShapeDraw(Shape.QUESTION, 12, 2, None), ctx, forms=("she", "her", "her"))
    assert ask == "Say it in a line or two, more than your usual one line, and ask her something back."
    # [talk] situation on: no usual line is stated, so none is pointed at (review-340 P3-8)
    assert shape_line(ShapeDraw(Shape.SHORT, 12, 2, None), ctx, forms=("he", "him", "his"),
                      usual=False) == "Say it in a line or two, about 12 words."
    late = shape_line(ShapeDraw(Shape.LATE, 12, 2, None), ctx, forms=("he", "him", "his"),
                      excuse="at work", usual=False)
    assert late == ("You're only now seeing this (you were at work): say so in a few words, "
                    "then answer in a line or two.")


def test_late_copy_follows_where_she_is_and_how_often_he_wrote():   # review-336, review-340
    from leeroy_mind.talk.shape import LINE_LATE, LINE_LATE_BARE, ShapeDraw
    him = ("he", "him", "his")
    late = ShapeDraw(Shape.LATE, 6, 1, None)
    assert shape_line(late, OWED, forms=him, excuse="at work") == LINE_LATE.format(excuse="at work")
    assert shape_line(late, OWED, forms=him) == LINE_LATE_BARE
    assert shape_line(late, OWED, forms=him, excuse="at the gym", still=True) == (
        "You're only now seeing this (you're at the gym): say so in a few words, then answer.")
    assert shape_line(late, OWED, forms=him, excuse="asleep", several=True) == (
        "You're only now seeing these (you were asleep): say so in a few words, then answer.")


def test_shapes_cli_prints_numbers_only(store, tmp_path, capsys):
    from conftest import seed_test_cast
    from leeroy_mind.life.cli import life_main
    seed_test_cast(store)
    rc = life_main(["shapes", "--data-dir", str(tmp_path), "--guid", "101", "--family", "dm",
                    "--his-words", "28", "--owed", "--samples", "300"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["guid"] == 101 and out["samples"] == 300 and out["dm_mirror"] == 5
    assert abs(sum(out["shares"].values()) - 1.0) < 1e-3
    assert out["shares"]["leave"] == 0 and out["shares"]["reaction"] == 0
    assert 3 <= out["words"]["p10"] <= out["words"]["p50"] <= out["words"]["p90"] <= 200
    assert life_main(["shapes", "--data-dir", str(tmp_path), "--guid", "999", "--family", "dm",
                      "--his-words", "28"]) == 1


def test_life_is_a_main_subcommand(store, tmp_path, capsys):
    from conftest import seed_test_cast
    from leeroy_mind.__main__ import main
    seed_test_cast(store)
    assert main(["life", "shapes", "--data-dir", str(tmp_path), "--guid", "102", "--family",
                 "game", "--kind", "continue", "--samples", "200"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["shares"]["reaction"] == 0 and out["shares"]["paragraph"] == 0


def test_the_real_intents_states_and_attention_move_their_shapes():   # review #331 P3-2
    """talk.shape reads Task 4's Intent and Task 1's Attention by member name and Task 3's State
    by its floats: each of the real members' multipliers fires."""
    from leeroy_mind.life.state import State as LifeState
    from leeroy_mind.talk.intent import Intent as RealIntent
    from leeroy_mind.talk.shape import weights
    chan = replace(OWED, family="discord", owed=False)
    base = weights(chan)
    for intent, shape, factor in ((RealIntent.REACT, Shape.REACTION, 3.0),
                                  (RealIntent.REACT, Shape.ONE_WORD, 3.0),
                                  (RealIntent.ASK, Shape.QUESTION, 4.0),
                                  (RealIntent.VENT, Shape.BURST, 2.0),
                                  (RealIntent.VENT, Shape.PARAGRAPH, 1.5),
                                  (RealIntent.BOUNDARY, Shape.SHORT, 2.0),
                                  (RealIntent.LOGISTICS, Shape.QUESTION, 1.5)):
        assert weights(replace(chan, intent=intent))[shape] == base[shape] * factor, intent
    assert weights(replace(chan, attention=Attention.GLANCING))[Shape.PARAGRAPH] == (
        base[Shape.PARAGRAPH] * 0.3)
    assert weights(replace(chan, attention=Attention.HALF))[Shape.PARAGRAPH] == (
        base[Shape.PARAGRAPH] * 0.6)
    tired = LifeState(valence=0.0, energy=-0.5, stress=0.0, social=-0.5, toward_him=0.0)
    w = weights(replace(chan, state=tired))
    assert w[Shape.ONE_WORD] == base[Shape.ONE_WORD] * 1.5 and w[Shape.LEAVE] == (
        base[Shape.LEAVE] * 1.5)


T_TERSE = replace(T, words_per_line=(1, 4))


def test_a_terse_typist_is_never_asked_for_one_or_two_words():   # review of #343, P1
    """Where a word or two is never her shape (an answer he is owed, a whisper, her own start) a
    short line holds at least 3 words; elsewhere a draw under 3 reads as a word or two, never
    "about 1 words"."""
    from leeroy_mind.talk.shape import MIN_LINE_WORDS
    him = ("he", "him", "his")
    for ctx in (replace(OWED, typing=T_TERSE), replace(OWED, family="game", typing=T_TERSE),
                replace(OWED, owed=False, kind=TurnKind.WHISPER, typing=T_TERSE),
                replace(OWED, owed=False, family="game", kind=TurnKind.OPEN, typing=T_TERSE)):
        for i in range(400):
            d = draw_shape(ctx, random.Random(i))
            assert d.words >= MIN_LINE_WORDS, (ctx.kind, d)
            line = shape_line(d, ctx, forms=him)
            assert "about 1 " not in line and "about 2 " not in line
    later = replace(OWED, owed=False, family="game", kind=TurnKind.CONTINUE, typing=T_TERSE)
    shorts = [d for d in (draw_shape(later, random.Random(i)) for i in range(400))
              if d.shape is Shape.SHORT and d.words < MIN_LINE_WORDS]
    assert shorts and all(shape_line(d, later, forms=him) == "Just a word or two this time."
                          for d in shorts)


def test_a_long_dm_shape_reads_in_the_dm_wording_and_the_labs_piece():   # review of #343, P2-1
    from leeroy_mind.talk import pieces
    from leeroy_mind.talk.prompt import DISCORD_DM
    from leeroy_mind.talk.shape import ShapeDraw
    dm = replace(OWED, family="dm")
    him = ("he", "him", "his")
    for shape in (Shape.SHORT, Shape.QUESTION, Shape.BURST):
        line = shape_line(ShapeDraw(shape, 80, 2 if shape is Shape.BURST else 1, 152), dm,
                          forms=him)
        assert "a sentence or two" not in line
        assert line.startswith(DISCORD_DM.format(words=80, they="he"))
    assert "a sentence or two (at most about 50 words)" in shape_line(
        ShapeDraw(Shape.SHORT, 50, 1, 104), dm, forms=him)
    variant = DISCORD_DM.replace("Write as much or as little as the moment needs", "take your time and say it all")
    rendered = set()
    with pieces.using({"discord_dm": variant}, rendered):
        line = shape_line(ShapeDraw(Shape.SHORT, 80, 1, 152), dm, forms=him)
    assert "take your time and say it all" in line and "discord_dm" in rendered


def test_the_two_line_band_never_asks_a_terse_typist_for_two_words():   # re-review of #343
    """The explicit band's short line, question and late reply are sized twice her line: from
    the 3-word floor, whatever the row (a non-owed game answer or CONTINUE included)."""
    from leeroy_mind.talk.shape import MIN_LINE_WORDS
    him = ("he", "him", "his")
    for kind in (TurnKind.REPLY_HUMAN, TurnKind.CONTINUE):
        ctx = replace(OWED, owed=False, family="game", kind=kind, typing=T_TERSE,
                      two_lines=True)
        for late in (0.0, 900.0):
            for i in range(400):
                d = draw_shape(replace(ctx, late_by=late), random.Random(i))
                if d.shape in (Shape.SHORT, Shape.QUESTION, Shape.LATE):
                    assert d.lines == 2 and d.words >= 2 * MIN_LINE_WORDS, d
                line = shape_line(d, ctx, forms=him)
                assert "about 1 " not in line and "about 2 " not in line


# -- Task 16: absence only when she was away (KEEP FAST) -----------------------------------------

def test_present_member_is_not_late():
    rng = random.Random(1)
    assert draw_shape(replace(OWED, late_by=900.0, present=True), rng).shape is not Shape.LATE
    assert draw_shape(replace(OWED, family="dm", waited=True, present=True),
                      random.Random(1)).shape is not Shape.LATE


def test_away_is_still_late():
    assert draw_shape(replace(OWED, away=True, present=True), random.Random(1)).shape is Shape.LATE
    assert draw_shape(replace(OWED, family="dm", away=True, present=True),
                      random.Random(1)).shape is Shape.LATE


def test_a_wait_is_late_only_from_ten_minutes_and_when_she_was_not_there():
    from leeroy_mind.talk.shape import LATE_SHAPE_S, PRESENT_S
    assert (LATE_SHAPE_S, PRESENT_S) == (600.0, 1800.0)
    assert draw_shape(replace(OWED, late_by=599.0), random.Random(1)).shape is not Shape.LATE
    assert draw_shape(replace(OWED, late_by=600.0), random.Random(1)).shape is Shape.LATE
    assert draw_shape(replace(OWED, family="dm", waited=True), random.Random(1)).shape is Shape.LATE


def test_presence_is_the_speech_panels():
    """The shape's PRESENT_S is the one the speech panel's S7 counts by."""
    from leeroy_mind.talk.shape import PRESENT_S
    from leeroy_mind.turing.speech_panel import PRESENT_S as PANEL_PRESENT_S
    assert PRESENT_S == PANEL_PRESENT_S


def test_presence_only_takes_a_waits_late_away_seeded():
    """The property test's rule over a seeded grid (Hypothesis is a test extra): presence
    changes a draw only where a wait made it LATE; a step-away stays LATE, and every other draw,
    the rng's order included, is the one it is without presence."""
    import itertools
    rng = random.Random(1616)
    grid = itertools.product(("game", "whisper", "discord", "dm", "group"),
                             (TurnKind.REPLY_HUMAN, TurnKind.CONTINUE, TurnKind.OPEN, TurnKind.FLIRT),
                             (False, True), (0.0, 119.9, 120.0, 599.9, 600.0, 900.0),
                             (False, True), (False, True), (0, 5))
    changed = 0
    for fam, kind, owed, late_by, waited, away, mirror in grid:
        ctx = replace(OWED, family=fam, kind=kind, owed=owed, late_by=late_by, waited=waited,
                      away=away, dm_mirror=mirror, two_lines=fam == "whisper" and rng.random() < .5)
        for seed in range(6):
            absent = draw_shape(replace(ctx, present=False), random.Random(seed))
            there = draw_shape(replace(ctx, present=True), random.Random(seed))
            if away:
                assert absent.shape is there.shape is Shape.LATE
            elif absent.shape is not Shape.LATE:
                assert there == absent
            else:
                assert there.shape is not Shape.LATE
                changed += 1
    assert changed  # the grid holds waits that were LATE
