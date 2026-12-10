"""The speech-tell detectors (talk/restraint.py) the nightly speech panel counts. Invented
lines only; the name of him is the tests' own "Testmage"."""
from leeroy_mind.talk.restraint import (ASIDE_RE, EPITHETS, HEDGES, absence_opener, asides,
                                        epithet, hedged, honestly, names_him, opener_stance)


def test_absence_opener_detector():
    assert all(map(absence_opener, ["just saw this lol", "sorry just woke up", "omg sorry was driving"]))
    assert not any(map(absence_opener, ["i just saw a dragon", "woke up early today you?"]))


def test_absence_opener_forms_and_line_start():
    yes = ["Just seeing this now", "just now seeing your message", "sorry, i was at work",
           "i was in the shower", "  just got home", "I just woke up to this", "just saw these",
           "was driving, what's up"]
    no = ["ok just saw this", "i was there", "i was outside", "just got backup", "omg",
          "you just woke up?", "just saw them"]
    assert all(map(absence_opener, yes)) and not any(map(absence_opener, no))


def test_absence_opener_claims_she_was_away():
    """Review fix round 1: an opener has to claim the member was away."""
    yes = ["just saw ur msg", "just saw your message lol", "just saw it now", "i was out",
           "was out with friends", "i was out of town", "omg sorry", "OMG sorry!!",
           "omg sorry 😅", "omg sorry, just woke up", "omg sorry i was asleep", "just seeing these"]
    no = ["i was out of mana", "i was out of range", "was out of position",
          "just saw your parse, nice", "just saw ur dps lol", "omg sorry i pulled",
          "omg sorry babe that was me", "omg sorry wrong button"]
    assert [t for t in yes if not absence_opener(t)] == []
    assert [t for t in no if absence_opener(t)] == []


def test_asides_are_stage_directions_not_links_or_emoticons():
    assert asides("[sighs] ok") == ["[sighs]"]
    assert asides("*bites her lip* maybe") == ["*bites her lip*"]
    assert asides("ok (whispering) yes") == ["(whispering)"]
    for verb in ("whispering", "sighs", "giggles", "laughs", "blushes", "moans", "winks", "grins",
                 "nods", "smiles"):  # the stage verbs of the pre-flight ruling (C8)
        assert asides(f"sure ({verb})") == [f"({verb})"], verb
    assert asides("[Side note: the raid is at 8] ok") == ["[Side note: the raid is at 8]"]
    assert asides("(back in a sec) brb") == ["(back in a sec)"]
    assert asides("[moans softly] come here [off the record]") == ["[moans softly]",
                                                                    "[off the record]"]
    for kept in ["[Shadowmourne] dropped", "gz on [Plague Scientist's Boots]", "<3", "ok :)",
                 "(lol) fine", "*sigh", "*there", "it was *so* good", "[Kiss of the Spider] lol",
                 "(:", "ok (Fine by me)"]:
        assert asides(kept) == [], kept
    assert ASIDE_RE.search("[sighs]") and not ASIDE_RE.search("[Shadowmourne]")


def test_stars_inside_words_are_no_aside():
    """Review fix round 1: a star inside a word (a masked swear, arithmetic) opens no aside."""
    for kept in ["what the f*ck is this sh*t", "2*3 + 4*5", "f*ck *that* sh*t", "**bold text**"]:
        assert asides(kept) == [], kept
    assert asides("ok *bites her lip*, fine") == ["*bites her lip*"]
    assert asides("*sighs*") == ["*sighs*"]


def test_two_word_asides_may_start_with_a_one_letter_word():
    assert asides("(a pause) ok") == ["(a pause)"]
    assert asides("yes (i think)") == ["(i think)"]
    assert asides("*a smile* hi") == ["*a smile*"]
    assert asides("*i nod*") == ["*i nod*"]
    assert asides("(a)") == [] and asides("*i*") == []


def test_item_links_joined_by_small_words_are_no_aside():
    for link in ["[A Note from Commander Faust]", "[Whispers from the Void]", "[Grin with Teeth]",
                 "[Smile by Moonlight]", "[Gasp at Dawn]", "[Sigh upon the Wind]",
                 "[Note into Dust]", "[Pic or Photo]"]:
        assert asides(f"got {link} today") == [], link
    assert asides("[side note from me: raid at 8]") == ["[side note from me: raid at 8]"]


def test_names_him_whole_words_with_a_possessive():
    names = ["Testmage", "Tess"]
    assert names_him("Testmage, honestly yes", names) and names_him("testmage's raid", names)
    assert names_him("hey TESS", names)
    assert not names_him("testmagery is fun", names) and not names_him("tessellate", names)
    assert not names_him("anything", []) and not names_him("anything", ["", " "])


def test_epithets():
    assert EPITHETS == ("my king", "my liege", "my lord", "your majesty", "your highness", "sire")
    assert epithet("of course, my king") and epithet("Yes, Sire.") and epithet("your  majesty")
    assert not epithet("i desire it") and not epithet("my kingdom for a mount")


def test_hedged_and_honestly():
    assert HEDGES == ("honestly", "to be honest", "i mean", "genuinely", "truthfully", "maybe",
                      "i think", "kinda", "sort of", "i guess")
    assert all(map(hedged, ["Testmage, honestly yes", "I think so", "maybe later", "it's sort of ok"]))
    assert not any(map(hedged, ["of course, my king", "i meant it", "sorted", "sure"]))
    assert honestly("Honestly yes") and honestly("to be honest no")
    assert not honestly("i think so") and not honestly("dishonestly")


def test_opener_stance_reads_the_first_four_words():
    assert opener_stance("yeah lets go") == "agree"
    assert opener_stance("lol true that") == "agree"
    assert opener_stance("100%, do it") == "agree"
    assert opener_stance("for sure") == "agree"
    assert opener_stance("nah wait for heals") == "disagree"
    assert opener_stance("hmm i don't think so") == "disagree"
    assert opener_stance("thats not how it works") == "disagree"
    assert opener_stance("Not really, no") == "disagree"
    assert opener_stance("yeah no") == "agree"  # the first stance wins
    assert opener_stance("the boss is up") is None
    assert opener_stance("the boss is up yeah") is None  # the fifth word
    assert opener_stance("") is None


# -- the restraint post-pass (Task 14): a sent line's claims held to what she saw ------------------

import dataclasses  # noqa: E402

import pytest  # noqa: E402

from leeroy_mind.talk.restraint import RestraintCtx, drop_unbacked_record, restrain  # noqa: E402

RECORD_FACT = "Heigan the Unclean died 60 s ago, 4 s after the pull, the fastest Heigan the Unclean kill yet (previous best 21 s)."


def ctx(**kw) -> RestraintCtx:
    """A game turn's context (the record step runs on game channels only)."""
    base = dict(private=False, to_him=True, late=False, facts=(), his_names=("Testmage", "Testy"), seed="101:t",
                game=True)
    base.update(kw)
    return RestraintCtx(**base)


def test_restraint_ctx_is_frozen_and_ordered():
    c = RestraintCtx(True, False, True, ("f",), ("Testy",), "s")
    assert (c.private, c.to_him, c.late, c.facts, c.his_names, c.seed) == (True, False, True, ("f",), ("Testy",), "s")
    assert c.game is False  # not a game turn unless the caller says so
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.late = False


def test_unbacked_record_is_dropped_and_backed_kept():
    assert "record" not in drop_unbacked_record("new record lol, gg", [])
    assert drop_unbacked_record("new record lol, gg", []) == "gg"
    assert "fastest" in drop_unbacked_record("fastest one yet", ["fastest Heigan yet (previous best 21 s)"])
    assert drop_unbacked_record("new record lol, gg", [RECORD_FACT]) == "new record lol, gg"
    assert drop_unbacked_record("pb on that, gg", ["You died 12 s ago (previous best 9 s)."]) == "pb on that, gg"


@pytest.mark.parametrize("line, kept", [
    ("gg, new record lol", "gg"),
    ("gg! fastest kill ever", "gg!"),
    ("nice. personal best for me; ty heals", "nice. ty heals"),
    ("easy. quickest clear we've had", "easy."),
    ("new best on that boss, grats all", "grats all"),
    ("pb on heigan, ty heals", "ty heals"),
    ("new pb, gg", "gg"),
    ("record time tonight, gz", "gz"),
    ("record kill on that one; nice", "nice"),
    ("fastest one yet!! gg", "gg"),
    ("broke the record lol, gg", "gg"),
    ("fastest heigan yet lol, gg", "gg"),
    ("we did it in 21.5 s, a new record", "we did it in 21.5 s"),
    ("server records lol, gg", "gg"),
    ("gg wp", "gg wp"),  # nothing to drop
    ("i recorded it for you, gg", "i recorded it for you, gg"),  # not a record claim
    ("ok pbj time, brb", "ok pbj time, brb"),
])
def test_the_clause_with_the_claim_goes_and_the_rest_stays(line, kept):
    assert drop_unbacked_record(line, []) == kept


@pytest.mark.parametrize("line", [
    "fastest way to dalaran is the portal, hf",  # review probe: a route, never a record
    "the quickest route is through the gate, ok",
    "fastest to get there is a mage port, ty",
    "not a record, but close",  # review probe: a negated claim
    "no record tonight, sadly",
    "not our fastest kill, but fine",
    "For the record, i was afk",  # review probe: an idiom
    "off the record, i liked it",
    "a record of 21 s would be nice, gl",
    "PB!! ok next pull",  # a bare pb claims nothing about a kill
    "my record player broke lol, brb",
])
def test_words_that_claim_no_record_stay(line):
    assert drop_unbacked_record(line, []) == line


def test_a_dropped_clause_keeps_its_line_break():
    assert drop_unbacked_record("gg, new record\nnext line", []) == "gg\nnext line"
    assert drop_unbacked_record("gg\nnew record\nnext line", []) == "gg\nnext line"
    assert drop_unbacked_record("gg\nok, new record lol\nnext line", []) == "gg\nok\nnext line"
    assert drop_unbacked_record("gg\nnew record", []) == "gg"


@pytest.mark.parametrize("line", [
    "got [Record of the Fallen] from heigan, gg",  # review probe: an item named like a claim
    "got |cffa335ee|Hitem:40384:0:0:0|h[Record of the Fallen]|h|r from heigan, gg",
    "linking [Fastest Kill Yet Trophy], lol",
    "[Personal Best], gz",
])
def test_an_item_link_is_never_a_claim(line):
    assert drop_unbacked_record(line, []) == line


def test_a_link_beside_a_claim_stays_whole():
    assert drop_unbacked_record("[Shiny Helm, Heroic] dropped, new record", []) == "[Shiny Helm, Heroic] dropped"
    link = "|cffa335ee|Hitem:1:0|h[Ring, of Record]|h|r"
    assert drop_unbacked_record(f"won {link}, new record lol", []) == f"won {link}"


def test_a_fact_without_a_record_backs_nothing():
    assert drop_unbacked_record("new record, gg", ["Heigan the Unclean died 60 s ago, 4 s after the pull."]) == "gg"


def test_restrain_never_empties_a_line():
    assert restrain("new record", ctx()).strip()
    assert restrain("new record", ctx()) == "new record"
    assert restrain("new pb!!", ctx()) == "new pb!!"
    assert restrain("new record, :)", ctx()) == "new record, :)"  # nothing but marks would be left


def test_restrain_applies_the_record_step():
    assert restrain("new record lol, gg", ctx()) == "gg"
    assert restrain("new record lol, gg", ctx(facts=(RECORD_FACT,))) == "new record lol, gg"
    assert restrain("gg wp", ctx(private=True, late=True)) == "gg wp"


@pytest.mark.parametrize("line", ["new pb at the gym today, so tired", "new record lol, gg",
                                  "fastest kill ever, gg"])
def test_the_record_step_runs_on_game_turns_only(line):
    """Discord, DMs and voice have no block, so no fact could back a claim there: their lines are
    left alone (review round 1: her real-life "new pb at the gym" on Discord)."""
    assert restrain(line, ctx(game=False)) == line
    assert restrain(line, ctx(game=False, private=True)) == line
    assert restrain(line, ctx()) != line


def test_restrain_logs_the_step_code_only(caplog):
    with caplog.at_level("INFO", logger="leeroy_mind"):
        restrain("new record lol, gg", ctx())
        restrain("gg wp", ctx())
    assert caplog.text.count("talk_restrained") == 1
    assert "step=record" in caplog.text and "gg" not in caplog.text and "record lol" not in caplog.text



# -- Codex round (#571): a question or a goal claims nothing ------------------------------------

@pytest.mark.parametrize("line", [
    "can we beat our record? pull when ready",  # Codex
    "let's try for a new record, pull when ready",  # Codex
    "is that a new record?",
    "new record? gg",
    "could we get a new pb on loatheb tonight, gl",
    "gonna go for a record clear next time, ok",
    "want to chase the fastest kill yet, pull",
    "aim for a new record, go",
    "we might get a new record, pull",
    "next time a new record, gl",
    "one more try before the record, gl",
    "lets break the server record tonight",
    "going to set a new record, ready?",
    "did we just get a new record",
])
def test_a_question_or_a_goal_is_no_claim(line):
    assert drop_unbacked_record(line, []) == line
    assert restrain(line, ctx()) == line


@pytest.mark.parametrize("line, kept", [
    ("new record lol, gg", "gg"),
    ("21.5 s, fastest yet", "21.5 s"),
    ("pb on loatheb, ty heals", "ty heals"),
    ("we set a new record, gg", "gg"),
    ("gg! new record. can we pull?", "gg! can we pull?"),
])
def test_an_asserted_record_still_goes(line, kept):
    assert drop_unbacked_record(line, []) == kept
    assert restrain(line, ctx()) == kept


FUZZ_PARTS = ["new record", "fastest kill ever", "pb on loatheb", "personal best", "gg", "ty heals",
              "can we beat our record?", "let's try for a new record", "fastest way to dalaran",
              "not a record", "for the record", "[Record of the Fallen]", "21.5 s", "lol", ":)", "",
              "|cffa335ee|Hitem:1:0|h[Ring, of Record]|h|r", "nice", "is that a new record?", "brb"]
FUZZ_JOINS = [", ", "; ", ". ", "! ", "\n", " ", "? ", "... "]


def test_the_record_step_fuzz_never_empties_never_adds_and_keeps_every_other_clause():
    """Seeded fuzz over claims, non-claims, links, questions and goals: the result is never empty
    (it has a letter or a digit whenever the line had one), it only deletes (a subsequence of the
    line), every clause that claims nothing is kept whole, and a second pass changes nothing."""
    import random
    import re

    from leeroy_mind.talk.restraint import _CLAUSE, _LINK, _claims
    rng = random.Random(1405)
    for _ in range(3000):
        line = "".join(rng.choice(FUZZ_PARTS) + rng.choice(FUZZ_JOINS) for _ in range(rng.randint(1, 5))).strip()
        out = restrain(line, ctx())
        if re.search(r"[^\W_]", line):
            assert re.search(r"[^\W_]", out), line
        it = iter(line)
        assert all(ch in it for ch in out), (line, out)  # only deletions
        masked = _LINK.sub(lambda m: "x" * len(m.group(0)), line)
        if out != line:
            for m in _CLAUSE.finditer(masked):
                if not _claims(m.group(0)):
                    kept = line[m.start():m.end()].strip().rstrip(",;").strip()
                    assert kept in out, (line, out, kept)
        assert restrain(out, ctx()) == out, (line, out)


# -- Task 16: absence is claimed only when she was away (KEEP FAST) -------------------------------

from leeroy_mind.talk.restraint import drop_false_absence  # noqa: E402


def test_drop_false_absence():
    assert drop_false_absence("just saw this, yeah 8 works") == "yeah 8 works"


@pytest.mark.parametrize("line, kept", [
    ("omg sorry, just woke up, yeah 8 works", "yeah 8 works"),  # the whole claim, not "omg sorry"
    ("sorry i was at work! what's up", "what's up"),
    ("Just seeing this now... sure, 8", "sure, 8"),  # "now" is the claim's own
    ("just got home lol\nyeah 8 works", "yeah 8 works"),  # its line ends the clause
    ("just woke up to this, i want you too", "i want you too"),  # "to this" is the claim's own
    ("i just woke up to these 😅, sure", "sure"),  # no word before the mark
    ("just saw this!\nwait, which boss?\nok 8 works", "wait, which boss?\nok 8 works"),
])
def test_the_leading_claim_goes_up_to_its_first_mark(line, kept):
    assert drop_false_absence(line) == kept


@pytest.mark.parametrize("line", [
    "just saw this what time do we start? i can do 8",  # Codex #571 P2's class: a question
    "just woke up to this?? lol ok so 8 works",  # a question mark ends it: maybe a question
    "i was in the shower?? ok so",
    "just got back 2.5k dps lol, nice",  # words between the claim and its mark
    "just saw this [Ring, of Record] lol. ok",  # an item link is words
    "just saw this between pulls, sure",
])
def test_a_clause_with_a_question_or_other_words_is_left_whole(line):
    """Fix round 1: the drop never takes a question mark or words past the claim's own (a
    question, a place, an activity): the step leaves the line as written instead."""
    assert drop_false_absence(line) == line
    assert restrain(line, ctx()) == line and restrain(line, ctx(game=False, private=True)) == line


@pytest.mark.parametrize("line", [
    "just got back to dalaran, where are u",
    "just got back from ICC, that was rough",
    "i was out farming herbs, whats up",
    "was driving the demolisher, missed ur call out. sorry",
    "i was at work in orgrimmar, ok",
    "just got home from the raid, gg",
])
def test_an_in_world_statement_is_no_absence_claim(line):
    """Fix round 1: a claim with a place or an activity after it is a statement ("just got back
    to dalaran"), never dropped, in game or anywhere else."""
    assert restrain(line, ctx()) == line
    assert restrain(line, ctx(game=False, private=True)) == line


@pytest.mark.parametrize("line, kept", [
    ("just got back, whats up", "whats up"),
    ("was driving, missed ur call out", "missed ur call out"),
    ("i was out, whats up", "whats up"),
    ("just got home, u on?", "u on?"),
])
def test_the_bare_claim_still_goes(line, kept):
    assert restrain(line, ctx()) == kept
    assert restrain(line, ctx(game=False, private=True)) == kept


@pytest.mark.parametrize("line", [
    "yeah 8 works, just saw this",  # not leading
    "i just saw a dragon, cool",
    "just saw your parse, nice",
    "omg sorry i pulled, my bad",
    "ok just saw this",
    "",
])
def test_no_leading_claim_leaves_the_line(line):
    assert drop_false_absence(line) == line


def test_chained_leading_claims_all_go():
    """Task 16 pre-review: while the line still opens on a claim, its next clause goes too."""
    assert drop_false_absence("just saw this, just woke up, yeah 8 works") == "yeah 8 works"
    assert drop_false_absence("just woke up, just saw this, yeah") == "yeah"
    assert drop_false_absence("omg sorry. i was at work! sure, 8") == "sure, 8"
    assert restrain("just saw this, just woke up, yeah 8 works", ctx()) == "yeah 8 works"


def test_only_leading_claims_go():
    """A claim after other words stays: only the claims the line opens on go."""
    assert drop_false_absence("just saw this, yeah, i was at work earlier") == (
        "yeah, i was at work earlier")
    assert drop_false_absence("yeah, just saw this") == "yeah, just saw this"


def test_a_chain_stops_before_it_would_empty_the_line():
    """The last claim of a line that is all claims stays (never emptied): the chain stops before
    the drop that would leave no letter or digit."""
    assert drop_false_absence("just saw this, i was asleep") == "i was asleep"
    assert restrain("just saw this, i was asleep", ctx()) == "i was asleep"
    assert restrain("just saw this, i was asleep!!", ctx()) == "i was asleep!!"


def test_a_claim_with_no_mark_after_it_stays_whole():
    """A claim with words after it and no mark ("just saw this yeah 8 works") is left whole: its
    words are not bounded at the claim's own ("i was out with friends", "i was asleep but")."""
    assert drop_false_absence("just saw this yeah 8 works") == "just saw this yeah 8 works"
    assert restrain("just saw this yeah 8 works", ctx()) == "just saw this yeah 8 works"


def test_a_line_that_is_only_a_claim_is_never_emptied():
    """drop_false_absence may leave nothing; restrain then skips the step (an owed answer is never
    dropped)."""
    assert drop_false_absence("just woke up lol") == ""
    for line in ("just woke up lol", "just saw this!!", "omg sorry", "just got back :)"):
        assert restrain(line, ctx()) == line


def test_absence_kept_when_late():
    assert restrain("just woke up, yeah", ctx(late=True)) == "just woke up, yeah"


@pytest.mark.parametrize("kw", [dict(), dict(game=False), dict(game=False, private=True),
                                dict(private=True), dict(to_him=False)])
def test_a_false_absence_goes_on_every_channel(kw):
    """A false "just saw this" is false in game, on Discord, in a whisper and in a DM alike."""
    assert restrain("just saw this, yeah 8 works", ctx(**kw)) == "yeah 8 works"


def test_the_absence_step_logs_its_code_only(caplog):
    with caplog.at_level("INFO", logger="leeroy_mind"):
        restrain("just saw this, yeah 8 works", ctx(game=False, private=True))
    assert "step=absence" in caplog.text and "yeah" not in caplog.text and "saw" not in caplog.text


def test_the_absence_step_fuzz_only_deletes_and_never_empties():
    import random
    import re
    rng = random.Random(1606)
    claims = ["just saw this", "omg sorry", "sorry just woke up", "i was at work", "just got back",
              "Just seeing this now", "was driving"]
    rest = ["yeah 8 works", "lol", ":)", "2.5k dps", "[Shadowmourne] dropped", "", "ok", "sure"]
    joins = [", ", ". ", "! ", "? ", "\n", " ", "... ", "!! "]
    for _ in range(2000):
        line = ("".join(rng.choice(claims) + rng.choice(joins) for _ in range(rng.randint(1, 3)))
                + "".join(rng.choice(rest) + rng.choice(joins) for _ in range(rng.randint(0, 3)))).strip()
        out = restrain(line, ctx(game=False, private=True))
        assert re.search(r"[^\W_]", out), line
        it = iter(line)
        assert all(ch in it for ch in out), (line, out)  # only deletions
        assert out == line or out == drop_false_absence(line)
        assert restrain(out, ctx(game=False, private=True)) == out  # a second pass: nothing more
        assert restrain(line, ctx(game=False, private=True, late=True)) == line


# -- Task 14 deferred to Task 19: a goal before the claim, a "!?" or a next line's "?" ------------

@pytest.mark.parametrize("line, kept", [
    ("LETS GOOO new record!! gg", "gg"),  # a cheer, not a goal: "let's" alone plans nothing
    ("new record lol gonna screenshot it, gg", "gg"),  # the goal word comes after the claim
    ("we beat our record, gg", "gg"),  # "beat" alone is no goal
    ("new record!? gg", "gg"),  # a "?" in a "!?" run asks nothing
    ("new record?! gg", "gg"),
    ("new record\n? gg", "gg"),  # the "?" starting the next line is that line's
])
def test_an_assertion_is_no_goal_or_question_by_words_after_it(line, kept):
    assert drop_unbacked_record(line, []) == kept
    assert restrain(line, ctx()) == kept


@pytest.mark.parametrize("line", [
    "let's try for a new record",
    "lets go for a new record, pull",
    "let's get a new record tonight",
    "can we beat our record?",
    "can we beat our record? pull when ready",
    "we need to beat our record, gl",
    "trying to beat our record tonight",
    "hope we beat our record, gl",
    "we can't beat our record lol",
    "we haven't beaten our record yet",
    "new record?? gg",
    "is that a new record?!",
])
def test_a_goal_before_the_claim_or_a_question_still_keeps_it(line):
    assert drop_unbacked_record(line, []) == line
    assert restrain(line, ctx()) == line


# -- Task 16 deferred to Task 19: a lead-in before the excuse ------------------------------------

@pytest.mark.parametrize("line, kept", [
    ("sorry just saw this, yeah 8 works", "yeah 8 works"),
    ("omg just saw this, sure", "sure"),
    ("oops just woke up lol, yeah", "yeah"),
    ("Sorry, just got back! u on?", "u on?"),
    ("oh just saw this\nok 8 works", "ok 8 works"),
])
def test_an_excuse_behind_a_lead_in_goes_too(line, kept):
    assert drop_false_absence(line) == kept
    assert restrain(line, ctx(game=False, private=True)) == kept
    assert restrain(line, ctx(late=True)) == line


@pytest.mark.parametrize("line", [
    "sorry i pulled, my bad",
    "omg just saw your parse, nice",
    "omg wait just saw this, ok",  # one lead-in word only
    "so sorry just saw this, yeah",
    "sorry just got back to dalaran, where are u",  # a place: a statement
    "oh just saw this what time do we start? i can do 8",  # a question
    "sorry, just saw this?? lol",
    "sorry",
    "omg",
])
def test_a_lead_in_never_makes_a_statement_an_excuse(line):
    assert drop_false_absence(line) == line
    assert restrain(line, ctx(game=False, private=True)) == line


def test_the_detector_reads_the_line_own_start():
    """The S6 detector is unchanged: only the drop reads past a lead-in."""
    assert not absence_opener("sorry just saw this, yeah") and not absence_opener("omg just saw this")


# -- Task 19: no stage directions, fewer vocatives and hedges --------------------------------------

import random  # noqa: E402
import re  # noqa: E402

from leeroy_mind.talk import restraint as R  # noqa: E402
from leeroy_mind.talk.restraint import (KEEP_HEDGE_P, KEEP_VOCATIVE_P, drop_hedges,  # noqa: E402
                                        drop_vocatives, strip_asides)

NAMES = ("Testmage", "Testy")
# an invented line with the owner's kind of words outside the brackets: never touched
EXPLICIT_LINE = "get naked and come to bed, i want you so bad"


@pytest.fixture
def no_keeps(monkeypatch):
    """Every vocative and hedge goes (the keep draws never keep)."""
    monkeypatch.setattr(R, "KEEP_VOCATIVE_P", 0.0)
    monkeypatch.setattr(R, "KEEP_HEDGE_P", 0.0)


def test_strip_keeps_item_links_and_emoticons():  # Review Focus 1
    for t in ["[Shadowmourne] dropped", "gz on [Plague Scientist's Boots]", "<3", "ok :)", "(lol) fine"]:
        assert strip_asides(t) == t


def test_strip_removes_stage_directions():
    assert strip_asides("[moans softly] come here") == "come here"
    assert strip_asides("ok (whispering) yes") == "ok yes" and strip_asides("*bites her lip* maybe") == "maybe"


def test_explicit_words_outside_brackets_untouched():
    assert strip_asides(EXPLICIT_LINE) == EXPLICIT_LINE
    assert strip_asides("[moans softly] " + EXPLICIT_LINE) == EXPLICIT_LINE
    assert strip_asides(EXPLICIT_LINE + " *bites her lip*") == EXPLICIT_LINE


@pytest.mark.parametrize("line, kept", [
    ("sure (smiles)", "sure"),
    ("ok *bites her lip*, fine", "ok, fine"),
    ("ok, *sighs*, fine", "ok, fine"),
    ("*sighs*... ok", "ok"),
    ("hmm *sighs*...", "hmm..."),
    ("[sighs]\nok", "ok"),
    ("hi\n*smiles*\nok", "hi\nok"),
    ("ok\n[laughs]", "ok"),
    ("ok, (giggles)", "ok"),
    ("[sighs] [moans softly] come here", "come here"),
    ("got [Shadowmourne] [laughs] lol", "got [Shadowmourne] lol"),
    ("(whispering) :) ok", ":) ok"),  # an emoticon's marks are no marks to tidy
    ("ok *sighs* :) fine", "ok :) fine"),
])
def test_an_aside_goes_with_the_spaces_and_marks_it_would_leave(line, kept):
    assert strip_asides(line) == kept


@pytest.mark.parametrize("line", [
    "got |cffa335ee|Hitem:49623:0|h[Shadowmourne]|h|r lol",
    "look |cffa335ee|Hitem:1:0|h[sighs softly]|h|r",  # a raw link's bracket is no aside
    "(got [Shadowmourne] today) lol",  # an aside holding an item link stays whole
    "*waves [Plague Scientist's Boots] at you* ok",
    "(got |cffa335ee|Hitem:1:0|h[Ring, of Record]|h|r today) lol",
    "[Record of the Fallen] dropped",
    "it was *so* good", "f*ck that", "2*3", "**bold text**", "(:", "ok (Fine by me)",
    "ok(whispering)yes",  # no space to keep the words apart: left as written
])
def test_strip_leaves_links_and_what_is_no_aside(line):
    assert strip_asides(line) == line


def test_vocatives_dropped():
    assert drop_vocatives("hey Testmage, how was it", ["Testmage"], keep=False) == "hey, how was it"


def test_epithet_dropped():
    assert drop_vocatives("of course, my king", [], keep=False) == "of course"


@pytest.mark.parametrize("line, kept", [
    ("hey Testmage, how was it", "hey, how was it"),
    ("Testmage, how was it", "how was it"),
    ("testmage, how was it", "how was it"),  # any case
    ("hey Testy! you're back", "hey! you're back"),
    ("hey Testmage", "hey"),
    ("hey Testmage you're back", "hey you're back"),
    ("Testmage i missed you", "i missed you"),  # before a pronoun a leading name is no subject
    ("see you tonight, Testmage!", "see you tonight!"),
    ("ok, Testy. see you at 8", "ok. see you at 8"),
    ("love you, Testmage <3", "love you <3"),
    ("miss you, testmage 😘", "miss you 😘"),
    ("of course, my king", "of course"),
    ("Yes, Sire.", "Yes."),
    ("of course, my king, i'll be there", "of course, i'll be there"),
    ("yes, my lord i will", "yes, i will"),
    ("My king, you're back", "you're back"),
    ("hey my king, how was it", "hey, how was it"),
    ("as you wish, your  majesty", "as you wish"),
    ("ok\nTestmage, how was it", "ok\nhow was it"),
    ("omg Testmage, you're back", "omg, you're back"),
    ("thanks Testmage!", "thanks!"),
    ("hi, Testmage, how are you", "hi, how are you"),
    ("ok, Testmage :D", "ok :D"),
    ("for you, my king? sure", "for you? sure"),
])
def test_vocative_forms_go(line, kept):
    assert drop_vocatives(line, NAMES, keep=False) == kept


@pytest.mark.parametrize("line", [
    "Testmage pulled too early",  # the subject
    "tell Testmage the raid is at 8",  # the object
    "ask testmage, he knows",
    "Testmage's raid was fun",
    "Testmage and i went",
    "me and Testy, then the rest",
    "gz Testmage",
    "lol Testmage pulled again",  # after an interjection, the subject
    "anything for my king",  # an object
    "my kingdom for a mount",
    "i desire it",
    "Testmagery, lol",
    "[Ring, My Lord] dropped",  # inside an item link
    "|cffa335ee|Hitem:1:0|h[Ring, Testmage]|h|r",
])
def test_names_and_epithets_that_are_no_vocative_stay(line):
    assert drop_vocatives(line, NAMES, keep=False) == line


def test_keep_leaves_the_vocatives():
    assert drop_vocatives("hey Testmage, of course, my king", NAMES, keep=True) == "hey Testmage, of course, my king"


def test_hedges_dropped_but_meaningful_ones_kept():
    assert drop_hedges("honestly, that was fun", keep=False) == "that was fun"
    assert drop_hedges("maybe tomorrow", keep=False) == "maybe tomorrow"


@pytest.mark.parametrize("line, kept", [
    ("Honestly that was fun", "that was fun"),
    ("to be honest, i forgot", "i forgot"),
    ("to be honest with you, i forgot", "i forgot"),
    ("i mean, it was ok", "it was ok"),
    ("genuinely, thank you", "thank you"),
    ("truthfully, no idea", "no idea"),
    ("but honestly i loved it", "but i loved it"),
    ("and honestly, it was fun", "and it was fun"),
    ("ok. honestly, it was fun", "ok. it was fun"),
    ("it was fun, honestly, see you", "it was fun, see you"),
    ("it was fun, honestly.", "it was fun."),
    ("it was fun, to be honest", "it was fun"),
    ("it was fun, i mean, mostly", "it was fun, mostly"),
    ("lol honestly same", "lol same"),
    ("honestly speaking, no", "no"),
    ("maybe, honestly, tomorrow", "maybe, tomorrow"),
    ("fun, honestly 😂", "fun 😂"),
])
def test_filler_hedges_go(line, kept):
    assert drop_hedges(line, keep=False) == kept


@pytest.mark.parametrize("line", [
    "maybe tomorrow", "i think so", "kinda tired", "sort of", "i guess so",
    "i mean it", "that's what i mean, ok", "genuinely curious", "truthfully speaking",
    "answer me honestly", "tell me honestly, was it bad?", "we won that honestly",
    "honestly?", "wait, honestly?", "i want you to be honest with me", "be honest",
    "dishonestly", "to be honest is hard", "[Honestly, the Ring] dropped", "not honestly",
])
def test_hedges_that_carry_meaning_stay(line):
    assert drop_hedges(line, keep=False) == line


def test_keep_leaves_the_hedges():
    assert drop_hedges("honestly, that was fun", keep=True) == "honestly, that was fun"


def test_keep_draw_rates():
    n = 4000
    line, hedge = "hey Testmage, how was it", "honestly, that was fun"
    kept_vocatives = sum("Testmage" in restrain(line, ctx(private=True, seed=f"{i}:dm:101:x"))
                         for i in range(n))
    kept_hedges = sum("honestly" in restrain(hedge, ctx(private=True, seed=f"{i}:dm:101:x"))
                      for i in range(n))
    assert (KEEP_VOCATIVE_P, KEEP_HEDGE_P) == (0.05, 0.08)  # S20's 5.7% x 0.08: about 0.46%
    assert 0.03 <= kept_vocatives / n <= 0.07
    assert 0.055 <= kept_hedges / n <= 0.105


def test_the_draws_are_the_seed_s_own():
    """Draws come from ctx.seed alone: the same seed always draws the same, and the shared rng
    (timing's) is never touched."""
    line = "hey Testmage, honestly, how was it"
    outs = {restrain(line, ctx(private=True, seed="101:dm:101:x")) for _ in range(5)}
    assert len(outs) == 1
    random.seed(1919)
    before = random.random()
    random.seed(1919)
    for i in range(50):
        restrain(line, ctx(private=True, seed=f"{i}"))
    assert random.random() == before


def test_names_go_only_in_private_lines_and_epithets_everywhere(no_keeps):
    line = "hey Testmage, of course, my king"
    assert restrain(line, ctx(private=True, game=False)) == "hey, of course"
    assert restrain(line, ctx(private=False)) == "hey Testmage, of course"
    assert restrain("Testmage, of course", ctx(private=False, game=False)) == "Testmage, of course"


def test_restrain_order_asides_vocatives_hedges(no_keeps):
    line = "Testmage, [moans softly] honestly, that was fun"
    assert restrain(line, ctx(private=True, game=False)) == "that was fun"
    assert restrain("[sighs] just saw this, yeah 8 works", ctx(private=True, game=False)) == "yeah 8 works"
    assert restrain("Testy, just saw this, sure", ctx(private=True, game=False)) == "sure"


def test_the_new_steps_never_empty_a_line(no_keeps):
    for line in ("*smiles*", "[moans softly]", "Testmage!", "hey Testmage", "honestly", "honestly!!",
                 "my king", "(whispering) :)"):
        out = restrain(line, ctx(private=True, game=False))
        assert re.search(r"[^\W_]", out), line


def test_the_new_steps_log_their_codes_only(caplog, no_keeps):
    with caplog.at_level("INFO", logger="leeroy_mind"):
        restrain("Testmage, [moans softly] honestly, that was fun", ctx(private=True, game=False))
    for code in ("asides", "vocatives", "hedges"):
        assert f"step={code}" in caplog.text
    assert "fun" not in caplog.text and "moans" not in caplog.text and "Testmage" not in caplog.text


def test_restraint_steps_are_in_order():
    assert [code for code, _ in R.STEPS] == ["record", "absence", "asides", "vocatives", "hedges"]


CHAIN_PARTS = ["[moans softly]", "(whispering)", "*bites her lip*", "[sighs]", "(lol)", "<3", ":)",
               "[Shadowmourne]", "[Plague Scientist's Boots]", "[Record of the Fallen]",
               "|cffa335ee|Hitem:1:0|h[Ring, of Record]|h|r", "|cffa335ee|Hitem:2:0|h[sighs softly]|h|r",
               "Testmage,", "hey Testmage,", "Testy", "my king", ", my lord", "honestly,", "to be honest",
               "i mean,", "maybe", "i think", "kinda", "just saw this,", "sorry just woke up,", "new record",
               "gg", "come here", EXPLICIT_LINE, "ok", "8 works", "tell Testmage", "lol", "", "😘"]
CHAIN_JOINS = [", ", " ", ". ", "! ", "? ", "\n", "... ", ""]
ITEM_LINK = re.compile(r"\|H[^|\n]*\|h\[[^\]\n]*\]\|h|\[[A-Z0-9][\w'’:-]*(?:\s+(?:of|the|[A-Z0-9][\w'’:-]*))*\]")


@pytest.mark.parametrize("kw", [dict(private=True, game=False), dict(private=True), dict(private=False),
                                dict(private=False, game=False, late=True)])
def test_the_whole_chain_fuzz(kw):
    """Seeded fuzz over the whole chain: never empties a line, only deletes (the output is a
    subsequence of the line), keeps every item link whole, and a second pass changes nothing. Off
    game turns every link stays; on them the record step may drop a claim's whole clause, a link
    in it too (Task 14), but no link is ever cut into."""
    rng = random.Random(1919)
    for i in range(2500):
        line = "".join(rng.choice(CHAIN_PARTS) + rng.choice(CHAIN_JOINS)
                       for _ in range(rng.randint(1, 6))).strip()
        c = ctx(seed=f"{i}", **kw)
        out = restrain(line, c)
        if re.search(r"[^\W_]", line):
            assert re.search(r"[^\W_]", out), (line, out)
        it = iter(line)
        assert all(ch in it for ch in out), (line, out)
        if c.game:
            raw = [x for x in ITEM_LINK.findall(out) if x.startswith("|H")]
            assert out.count("|H") == out.count("|h[") == len(raw), (line, out)
            assert all(b in line for b in re.findall(r"\[[^\]\n]*\]", out)), (line, out)
        else:
            for link in ITEM_LINK.findall(line):
                assert out.count(link) == line.count(link), (line, out, link)
        assert restrain(out, c) == out, (line, out)


# -- pre-review round: only stage directions go; her words in parentheses stay ------------------

@pytest.mark.parametrize("line", [
    "ok (back in a sec)", "lol (jk)", "sure (not really)", "yes (i think)", "ok (brb)",
    "ok (well, sort of)", "(side note: the raid is at 8) ok", "(off the record) i liked it",
    "(note: raid at 8) ok", "ok (going to bed soon)", "fine (thats it)", "thank you (means a lot)",
    "(heals on me pls) pull", "(something like that) yes", "(morning babe) hi", "(as always) ok",
    "(this is fine) lol", "(you know what i mean)", "(details later) ok", "(lots of love) bye",
    "(i nod) ok", "(works for me) sure", "(seems a bit off) hm", "(takes a while) ok",
    "(adds at the door) careful", "(runs to the bank) brb",
    "(whispering (back in a sec) ok",  # a direction around her own words: left whole
])
def test_her_words_in_parentheses_stay(line):
    """Speech in parentheses or brackets is hers: no nanny edit, only a stage direction is
    typography. The detector still counts these (S16); the strip leaves them."""
    assert strip_asides(line) == line
    assert restrain(line, ctx(private=True, game=False)) == line


@pytest.mark.parametrize("line, kept", [
    ("ok (whispering) yes", "ok yes"),
    ("(leans in close) hey", "hey"),
    ("[moans softly] come here", "come here"),
    ("*bites her lip* maybe", "maybe"),
    ("hi (she smiles)", "hi"),
    ("(a soft moan) yes", "yes"),
    ("[sends a selfie] cute?", "cute?"),
    ("(giggling softly) stop", "stop"),
    ("ugh (rolls her eyes) fine", "ugh fine"),
    ("*hugs you tight* missed you", "missed you"),
    ("(a pause) ok", "ok"),
    ("(smiles softly) hi", "hi"),
    ("[Moans softly] come here", "come here"),
    ("*sips coffee*", ""),  # alone on its line, a direction by its form (strip_asides may empty)
    ("ok (laughs nervously)", "ok"),
    ("[soft giggle] stop", "stop"),
])
def test_stage_directions_still_go(line, kept):
    assert strip_asides(line) == kept


# -- S16 ruling: square brackets are no chat speech unless they hold a person word ----------------

@pytest.mark.parametrize("line, kept", [
    ("[soft voice] come here", "come here"),
    ("ok [sleepy]", "ok"),
    ("[long pause] fine", "fine"),
    ("[off the record] i liked it", "i liked it"),
    ("[heavy breathing]\nhi", "hi"),
])
def test_a_lowercase_bracket_with_no_person_word_goes(line, kept):
    """People type parentheses for asides, almost never square brackets but item links (which are
    capitalised and protected): a lowercase bracket that holds no first- or second-person word is
    a label or a direction."""
    assert strip_asides(line) == kept


@pytest.mark.parametrize("line", [
    "[Shadowmourne] dropped", "gz on [Plague Scientist's Boots]", "[i think so] ok",
    "[i'm not sure you want that] hm", "[ur turn] go", "(back in a sec) ok", "[Side note: raid at 8] ok",
    "got |cffa335ee|Hitem:1:0|h[soft voice]|h|r",  # a raw link's bracket is never read
])
def test_a_bracket_with_a_person_word_a_capital_or_a_link_stays(line):
    assert strip_asides(line) == line


@pytest.mark.parametrize("line", [
    "[side note: the raid is at 8] ok", "[ooc: brb 5 min]", "[edit: 2 more]", "[ps: bring flasks] ok",
    "[fyi: summons up] go", "[note: gear check] ok", "[raid at 8] ok", "[2 more] then", "[soft voice?] hm",
    "[moans softly 2x] ok",  # a digit keeps even a direction's bracket whole
])
def test_a_bracket_with_a_label_colon_a_digit_or_a_question_stays(line):
    """A square bracket that opens on a label and a colon, or holds a digit or a question mark,
    carries information (the raid's time, a count, a question): it stays whole."""
    assert strip_asides(line) == line
    assert restrain(line, ctx(private=True, game=False)) == line


def test_brackets_with_none_of_those_still_go():
    assert strip_asides("[soft voice] come here") == "come here" and strip_asides("ok [sleepy]") == "ok"
    assert strip_asides("[off the record] i liked it") == "i liked it"


# -- fix round 1 (Task 19 review): no rule takes words that are no direction, vocative or filler --

@pytest.mark.parametrize("line", [
    "raid tonight (starts at 8)", "(logging off at 10)", "(heading out in 5)", "(coming with us?)",
    "(missing you)", "(loving it)", "(beats me)", "(reminds me of you)", "ok (coming back soon)",
    "(opens at 9) ok", "(note: raid at 8) ok",
    "(whispers in your ear) hi",  # a person word: she speaks to him
])
def test_speech_in_parentheses_is_never_cut(line):
    """A parenthesis with a digit, a question mark, a label's colon or a first- or second-person
    word is her speech, and so is one that opens on a common speech verb (_NOT_VERBS)."""
    assert strip_asides(line) == line
    assert restrain(line, ctx(private=True, game=False)) == line


@pytest.mark.parametrize("line", [
    "ok, my king is here, let's go",  # the subject
    "well, my king said no",
    "who do i serve, my king or the guild?",  # the object
    "oh my lord, that was close",  # an exclamation
    "the guild, my king, and the raid",  # one of a list
    "Testmage lol pulled again",  # "lol" is no sign that a leading name is calling him
])
def test_an_epithet_or_a_name_that_is_no_vocative_stays(line):
    assert drop_vocatives(line, NAMES, keep=False) == line


def test_a_vocative_epithet_before_her_next_words_still_goes():
    assert drop_vocatives("yes, my lord i will", NAMES, keep=False) == "yes, i will"
    assert drop_vocatives("i'd die for you, my king, truly", NAMES, keep=False) == "i'd die for you, truly"


@pytest.mark.parametrize("line", [
    "to be honest with you about the raid, i hated it",
    "promise me one thing, to be honest with me",
    "honestly speaking",
])
def test_a_hedge_phrase_that_carries_its_clause_stays(line):
    assert drop_hedges(line, keep=False) == line


def test_a_hedge_phrase_alone_before_its_comma_still_goes():
    assert drop_hedges("to be honest with you, i hated it", keep=False) == "i hated it"


@pytest.mark.parametrize("line", ["i *do not* care", "you *have to* come", "that was *really really* good",
                                  "that is *not my fault*", "*you know who* did it", "*so damn* good",
                                  "(pic in a sec)", "ok (selfie later)", "(screenshot pls) ok"])
def test_emphasis_in_her_sentence_and_her_photo_words_stay(line):
    """A star span with a word beside it on its line is emphasis in her sentence unless its words
    read as a direction ("ok *bites her lip*, fine" still loses it; "*sips coffee*" alone on its
    line too); a parenthesis opening on a photo's noun before more words is what she will send,
    in her words."""
    assert strip_asides(line) == line
    assert strip_asides("ok *bites her lip*, fine") == "ok, fine"
    assert strip_asides("(photo)") == ""


def test_the_predicate_the_item_linker_asks():
    """restraint.stage_bracket: a bracket that is a true stage direction (fix round 2: never a
    label), for ItemLinker.canonical to keep its brackets until restraint takes it."""
    from leeroy_mind.talk.restraint import stage_bracket
    assert all(map(stage_bracket, ["[moans softly]", "[sighs]", "[leans in close]"]))
    assert not any(map(stage_bracket, ["[Shadowmourne]", "[i think so]", "[side note: raid at 8]",
                                       "[raid at 8]", "[soft voice?]", "(whispering)", "*sighs*",
                                       "[Epic Sword of Doom]", "[a [b]"]))


# -- ruling: a physical action is a direction even with "you" or "me" in it ----------------------

@pytest.mark.parametrize("line, kept", [
    ("(pulls you closer) hey", "hey"),
    ("(kisses you softly) night", "night"),
    ("*hugs you*\nmissed you", "missed you"),
    ("ok (leans against you)", "ok"),
    ("(she wraps her arms around you) hi", "hi"),
    ("(runs her fingers through your hair) mm", "mm"),
    ("(nuzzling into you) ok", "ok"),
    ("[presses closer to you] hi", "hi"),
])
def test_a_physical_action_is_a_direction_even_with_a_person_word(line, kept):
    assert strip_asides(line) == kept


@pytest.mark.parametrize("line", [
    "(missing you)", "(reminds me of you)", "(loving it)", "(back in a sec)", "(runs to the bank) brb",
    "(hugs you 2x)", "(kisses?) ok", "(holds: 3 pots) ok",  # the information guard comes first
])
def test_speech_and_information_stay_beside_the_physical_rule(line):
    assert strip_asides(line) == line
    assert strip_asides("*hugs you*") == ""


# -- fix round 2: a physical verb only lifts the person guard; chat tokens are speech -----------

@pytest.mark.parametrize("line", [
    "(pulling now)", "(pulls when ready)", "(holds aggro)", "(grabs adds)", "(grabbing food)",
    "(grabbing food brb)", "(touching grass)", "(holds up, brb)", "(lol jk)", "[afk 5] ok", "[brb] ok",
    "(gtg sorry)", "*grabbing food brb*",
])
def test_game_talk_and_chat_tokens_in_asides_stay(line):
    """A physical verb lifts the person-word guard only for what reads as a direction (_directs);
    a span holding a chat token (brb, afk, lol, tbh, jk, pls, idk, rn, omw, gtg) is speech."""
    assert strip_asides(line) == line
    assert restrain(line, ctx(private=True, game=False)) == line


@pytest.mark.parametrize("line, kept", [
    ("(pulls you closer) hey", "hey"), ("(kisses you softly) night", "night"), ("*hugs you*\nhi", "hi"),
    ("ok (leans against you)", "ok"), ("(she wraps her arms around you) hi", "hi"),
    ("(runs her fingers through your hair) mm", "mm"), ("(nuzzling into you) ok", "ok"),
])
def test_the_rulings_physical_directions_still_go(line, kept):
    assert strip_asides(line) == kept


@pytest.mark.parametrize("line", ["we wiped on [heigan] lol", "meet me in [dalaran]", "pop [bloodlust] on pull",
                                  "gz on [shadowmorne]", "need [frost orb] x2", "[icc] at 8?", "need [boots] tho",
                                  "[soft voice] hi"])
def test_game_turns_cut_no_label_only_directions(line):
    """On game turns (the whisper and the game's channels) a lowercase bracket is no label to cut:
    the item linker already took a non-item's brackets there, and with no item table the words
    stay too (round 2 ruling). Only a direction goes: "[moans softly]"."""
    assert restrain(line, ctx(private=True, game=True)) == line
    assert restrain(line, ctx(private=False, game=True)) == line
    assert restrain("[moans softly] come here", ctx(game=True)) == "come here"
    assert restrain("[soft voice] hi", ctx(private=True, game=False)) == "hi"  # Discord and DMs: a label


def test_the_linker_keeps_only_a_true_directions_brackets():
    from leeroy_mind.talk.restraint import stage_bracket
    assert stage_bracket("[moans softly]") and stage_bracket("[sighs]")
    assert not any(map(stage_bracket, ["[soft voice]", "[sleepy]", "[heigan]", "[boots]", "[ok lol]", "[x]",
                                       "[frost orb]", "[drums]"]))


# -- Codex round (#577): when a rule is not sure, it keeps the words -----------------------------

@pytest.mark.parametrize("line", [
    "Testmage, Alice and Bob are coming", "Testmage, Alice, and Bob all died",
    "invite Alice, Bob, Testmage", "i invited Alice, Bob, Testmage", "Testmage, alice or bob can tank",
])
def test_his_name_in_a_list_stays(line):
    assert drop_vocatives(line, ["Testmage"], keep=False) == line


@pytest.mark.parametrize("line, kept", [
    ("Testmage, you coming?", "you coming?"), ("ok see you, Testmage", "ok see you"),
    ("Testmage, ok, see you", "ok, see you"), ("see you soon, love you, Testmage", "see you soon, love you"),
])
def test_his_name_calling_him_still_goes(line, kept):
    assert drop_vocatives(line, ["Testmage"], keep=False) == kept


@pytest.mark.parametrize("line", ["i will *whisper the password* to you", "that is *laughing stock* material",
                                  "it *moans softly* in the wind tonight"])
def test_a_star_span_in_mid_sentence_stays_unless_one_stage_word_or_a_physical_action(line):
    assert strip_asides(line) == line


@pytest.mark.parametrize("line, kept", [
    ("ok *laughs* sure", "ok sure"), ("ok *hugs you* sure", "ok sure"), ("ok *bites her lip*, fine", "ok, fine"),
    ("*bites her lip* maybe", "maybe"), ("ok *hugs you*", "ok"),
])
def test_a_star_direction_still_goes(line, kept):
    assert strip_asides(line) == kept


@pytest.mark.parametrize("line", [
    "we can beat our record, pull now", "let us beat our record", "we should beat our record tonight",
    "we will beat our record next pull", "we can beat our record, ready?", "we'll beat our record",
    "we can totally beat our record", "beat our record tonight, go",
])
def test_a_modal_or_an_imperative_beat_is_a_goal(line):
    assert drop_unbacked_record(line, []) == line
    assert restrain(line, ctx()) == line


@pytest.mark.parametrize("line, kept", [
    ("we beat our record, gg", "gg"), ("just beat the record lol, gg", "gg"),
])
def test_a_past_beat_still_goes(line, kept):
    assert drop_unbacked_record(line, []) == kept


@pytest.mark.parametrize("line", [
    "i didn't answer the question honestly", "speak to me honestly", "that was fun honestly",
    "she answered honestly and quickly", "i was honestly earned it",
])
def test_honestly_inside_a_clause_stays(line):
    """But for the narrow cases of the re-review (test_the_narrow_honestly_cases_go): after "be"
    before what is no participle, and after a subject before "don't", "can't", "think", "believe"."""
    assert drop_hedges(line, keep=False) == line


@pytest.mark.parametrize("line, kept", [
    ("honestly, that was fun", "that was fun"), ("honestly that was fun", "that was fun"),
    ("it was fun, honestly.", "it was fun."), ("it was fun, tbh", "it was fun"), ("ok, tbh!", "ok!"),
])
def test_honestly_as_clause_filler_still_goes(line, kept):
    assert drop_hedges(line, keep=False) == kept


@pytest.mark.parametrize("line", [
    "(looking for a healer) come join", "(waiting for the tank) ready", "(saving for a mount) not yet",
    "(takes a seat at the back) so", "[looking for a healer] come join",
])
def test_status_in_parentheses_stays(line):
    """A parenthesis or a bracket directs only on strong evidence: a stage word, a physical action,
    a gesture (never any -ing word before a preposition)."""
    assert strip_asides(line, labels=False) == line
    assert restrain(line, ctx(private=False, game=True)) == line


@pytest.mark.parametrize("line, kept", [
    ("we won and honestly i'm proud", "we won and i'm proud"),
    ("it was long but honestly, it was fun", "it was long but it was fun"),
])
def test_honestly_opening_a_clause_after_a_conjunction_goes(line, kept):
    assert drop_hedges(line, keep=False) == kept


# -- re-review of e2f5b1c9: conditional, near-miss and "go" beats; narrow safe cases ------------

@pytest.mark.parametrize("line", [
    "if we beat the record, drinks on me", "when we beat the record, i'm buying",
    "until we beat the record, no breaks", "once we beat the record, we can rest",
    "unless we beat the record, no loot", "let's go beat the record, ok", "go beat the record, guys",
    "tryna beat the record, ok", "we almost beat the record, gg", "we nearly beat our record, gg",
])
def test_a_condition_a_near_miss_or_a_go_is_no_claim(line):
    assert drop_unbacked_record(line, []) == line
    assert restrain(line, ctx()) == line


@pytest.mark.parametrize("line, kept", [
    ("just beat the record lol, gg", "gg"), ("we beat the record, gg", "gg"),
    ("omg we beat the record, gg", "gg"), ("LETS GOOO new record!! gg", "gg"),
])
def test_a_beat_that_happened_still_goes(line, kept):
    assert drop_unbacked_record(line, []) == kept


@pytest.mark.parametrize("line", [
    "you can lie or honestly admit it", "answer quickly and honestly for once", "ok and honestly lol",
    "it was honestly earned", "it was honestly won", "we played clean and honestly won",
])
def test_honestly_after_a_conjunction_or_before_a_participle_stays(line):
    assert drop_hedges(line, keep=False) == line


@pytest.mark.parametrize("line, kept", [
    ("and honestly i'm proud", "and i'm proud"), ("we lost and honestly, it's fine", "we lost and it's fine"),
    ("so honestly what now", "so what now"),
    ("it was honestly great", "it was great"), ("you were honestly amazing", "you were amazing"),
    ("that's honestly the best", "that's the best"), ("thats honestly fine", "thats fine"),
    ("i honestly don't know", "i don't know"), ("we honestly can't wait", "we can't wait"),
    ("i honestly think so", "i think so"), ("they honestly believe it", "they believe it"),
])
def test_the_narrow_honestly_cases_go(line, kept):
    assert drop_hedges(line, keep=False) == kept


@pytest.mark.parametrize("line, kept", [
    ("*takes a sip* yeah", "yeah"), ("(takes a sip) so", "so"), ("*twirls her hair* maybe", "maybe"),
    ("ok (sits down)", "ok"), ("(walks over) hey", "hey"), ("mm (steps closer)", "mm"),
    ("(turns around to look) what", "what"), ("(plays with her hair) hm", "hm"), ("ugh *rolls her eyes*", "ugh"),
    ("(sips her tea) mm", "mm"),  # a lone "*sips*" is no aside to ASIDE_RE (one word, no stage word)
])
def test_a_roleplay_verb_at_a_line_end_or_in_parentheses_goes(line, kept):
    assert strip_asides(line) == kept


@pytest.mark.parametrize("line", [
    "she takes a sip of coffee every morning", "ok *takes a sip* sure", "i *sit down* every time",
])
def test_a_roleplay_verb_in_her_sentence_stays(line):
    assert strip_asides(line) == line


def test_a_pronoun_before_and_is_no_list():
    assert drop_vocatives("Testmage, you and me tonight?", ["Testmage"], keep=False) == "you and me tonight?"
    assert drop_vocatives("Testmage, Alice and Bob are coming", ["Testmage"], keep=False) == (
        "Testmage, Alice and Bob are coming")


def test_the_trailing_form_is_named_not_counted():
    """The list guard follows the trailing ", Name" form wherever _vocatives puts it."""
    forms = R._vocatives(("Testmage",))
    assert sum(1 for _, trailing in forms if trailing) == 1
    trailing = next(p for p, t in forms if t)
    assert trailing.search("ok see you, Testmage") and not trailing.search("Testmage, how was it")


def test_a_question_word_opening_the_clause_asks():
    """"who beat the record, lol" asks, with or without its question mark."""
    assert drop_unbacked_record("who beat the record, lol", []) == "who beat the record, lol"


def test_rolls_in_her_sentence_stays():
    assert strip_asides("she *rolls her eyes* at me") == "she *rolls her eyes* at me"
    assert strip_asides("ugh *rolls her eyes*") == "ugh"


def test_a_determiner_after_honestly_opens_the_clause():
    assert drop_hedges("we wiped and honestly the raid was fine", keep=False) == "we wiped and the raid was fine"
    assert drop_hedges("you can lie or honestly admit it", keep=False) == "you can lie or honestly admit it"


# -- final re-review: "sits" and "turns around" need their direction's shape --------------------

@pytest.mark.parametrize("line", [
    "Alice (sits out next raid)", "(sits this one out) sorry", "ok (sits on the fence)", "my luck (turns around soon)",
    "ok *turns around soon* lol",
])
def test_game_status_with_sits_or_turns_stays(line):
    assert strip_asides(line) == line
    assert restrain(line, ctx(private=True, game=False)) == line


@pytest.mark.parametrize("line", ["[sits out] next raid", "[sits this one out] sorry"])
def test_a_sits_out_bracket_keeps_its_words_on_game_turns(line):
    from leeroy_mind.talk.restraint import stage_bracket
    assert not stage_bracket(line[:line.index("]") + 1])
    assert restrain(line, ctx(private=False, game=True)) == line


@pytest.mark.parametrize("line, kept", [
    ("ok (sits down)", "ok"), ("hi *sits next to you*", "hi"), ("(sits beside the fire) mm", "mm"),
    ("(sits closer) hey", "hey"), ("hi *sits on your lap*", "hi"), ("*turns around* hi", "hi"),
    ("hey *turns around*", "hey"), ("(turns around to look) what", "what"),
])
def test_sits_and_turns_around_as_directions_still_go(line, kept):
    assert strip_asides(line) == kept


@pytest.mark.parametrize("line", [
    "it was honestly fought", "it was honestly dealt", "it was honestly drawn", "let's honestly talk about it",
    "tell me straight and honestly, ok",
])
def test_the_last_honestly_guards(line):
    assert drop_hedges(line, keep=False) == line


# -- Codex P2 on b633f5a5: "once" and "go" only in their goal shapes ----------------------------

@pytest.mark.parametrize("line, kept", [
    ("we once set a record, gg", "gg"), ("our first go was our fastest kill, gg", "gg"),
    ("we had a go and set a new record, gg", "gg"),
])
def test_once_and_go_inside_a_past_claim_still_drop(line, kept):
    assert drop_unbacked_record(line, []) == kept


@pytest.mark.parametrize("line", [
    "once we beat the record, drinks on me", "and once we beat the record, drinks on me",
    "let's go beat the record, ok", "lets go beat the record!! ok", "go beat the record, guys",
    "go for a new record", "gonna go beat the record, ok", "let us go beat the record",
])
def test_once_and_go_in_their_goal_shapes_keep_the_line(line):
    assert drop_unbacked_record(line, []) == line
