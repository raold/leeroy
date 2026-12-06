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
