"""Speech restraint (human-likeness round 1): the detectors of the members' speech tells, each a
pure function over one line's text. The nightly speech panel counts them (turing/speech_panel.py);
the restraint post-pass acts on some of them later. The word lists are generic English.

- an excuse for having been away, opening the line ("just saw this", "sorry just woke up");
- a stage direction in brackets, parentheses or stars ("[sighs]", "(whispering)", "*bites her
  lip*", one stage verb alone included), never an item link ("[Shadowmourne]"), an emoticon, a
  star inside a word ("f*ck", "2*3") or a one-word aside that is no stage verb ("(lol)");
- his name, and the epithets ("my king") members call him;
- hedges ("honestly", "i think"), and "honestly" alone;
- the stance a line opens with: agreeing or disagreeing."""
import re
from functools import lru_cache
from typing import Literal, Sequence

# An excuse that claims she was away, as the line's first clause: "just saw this" (not "just saw
# your parse"), "i was out" (not "out of mana"), and "omg sorry" alone on its line or before such
# a claim (not "omg sorry i pulled").
_AWAY = (r"just\s+(?:saw|seeing|now\s+seeing)\s+(?:this|these|(?:ur|your)\s+(?:msg|message)s?"
         r"|it\s+now)"
         r"|(?:sorry,?\s+)?(?:i\s+)?just\s+woke\s+up"
         r"|(?:sorry,?\s+)?(?:i\s+)?was\s+(?:driving|asleep|at\s+work|in\s+the\s+shower"
         r"|out(?!\s+of\b)|out\s+of\s+(?:town|the\s+house|the\s+office))"
         r"|just\s+got\s+(?:back|home)")
ABSENCE_RE = re.compile(r"^\s*(?:(?:" + _AWAY + r")\b|omg\s+sorry(?:\W*$|[\s,.!]+(?:" + _AWAY
                        + r")\b))", re.I)

# Words that make a bracket, or a one-word parenthesis or starred word, a stage direction.
ASIDE_WORDS = ("sigh", "sighs", "moan", "moans", "moaning", "whisper", "whispers", "whispering",
               "laugh", "laughs", "laughing", "giggle", "giggles", "giggling", "gasp", "gasps",
               "smirk", "smirks", "grin", "grins", "blush", "blushes", "blushing", "wink", "winks",
               "nod", "nods", "smile", "smiles", "pause", "pauses", "softly", "quietly", "aside",
               "note", "ooc", "sends", "attached", "photo", "pic", "selfie", "screenshot")
_WORD = "(?i:" + "|".join(ASIDE_WORDS) + ")"
# An item link's shape: every word capitalised (or a number), joined by small words.
_SMALL = "of|the|a|an|and|or|to|in|into|on|upon|for|from|with|by|at"
_ITEM = r"[A-Z0-9][\w'’:-]*(?:\s+(?:" + _SMALL + r"|[A-Z0-9][\w'’:-]*))*\]"
ASIDE_RE = re.compile(
    # [ ... ]: its content starts lowercase, or it holds an aside word and is no item link
    r"\[(?:(?=[a-z])|(?!" + _ITEM + r")(?=[^\]\n]*?\b" + _WORD + r"\b))[^\]\n]{1,80}\]"
    # ( ... ): lowercase, of two words or more (the first may be one letter); or one aside word
    r"|\((?:(?=[a-z][^)\n]*?\s+[^)\s])[a-z][^)\n]{2,60}|" + _WORD + r")\)"
    # * ... *: two words or more, the stars against them and not inside a word; or one aside word
    r"|(?<![\w*])\*(?:(?=[^\s*][^*\n]*?\s+[^*\s])[^\s*][^*\n]{1,78}[^\s*]|" + _WORD
    + r")\*(?![\w*])")

EPITHETS = ("my king", "my liege", "my lord", "your majesty", "your highness", "sire")
HEDGES = ("honestly", "to be honest", "i mean", "genuinely", "truthfully", "maybe", "i think",
          "kinda", "sort of", "i guess")


def _phrases(phrases: Sequence[str]) -> re.Pattern:
    """Whole words or phrases, any case, any run of spaces between their words."""
    alts = "|".join(r"\s+".join(re.escape(w) for w in p.split()) for p in phrases)
    return re.compile(r"(?<![\w'’])(?:" + alts + r")(?![\w'’])", re.I)


_EPITHET = _phrases(EPITHETS)
_HEDGE = _phrases(HEDGES)
_HONESTLY = _phrases(("honestly", "to be honest"))

_AGREE = ("yeah", "yes", "yep", "true", "fair", "exactly", "agreed", "same", "right", "totally",
          "for sure", "100")
_DISAGREE = ("nah", "no", "nope", "not really", "disagree", "i don'?t think", "idk about that",
             "eh", "hard pass", "that'?s not")
_STANCE = re.compile(r"(?<![\w'])(?:(?P<agree>" + "|".join(_AGREE) + r")|(?P<disagree>"
                     + "|".join(_DISAGREE) + r"))(?![\w'])")
_EDGE = "\"'“”‘’.,!?;:()[]*~-…%"
OPENER_WORDS = 4


def absence_opener(text: str) -> bool:
    """The line opens with an excuse for having been away."""
    return bool(ABSENCE_RE.match(text))


def asides(text: str) -> list[str]:
    """The stage directions in the line, as written."""
    return [m.group(0) for m in ASIDE_RE.finditer(text)]


@lru_cache(maxsize=32)
def _names(names: tuple[str, ...]) -> re.Pattern | None:
    words = sorted({n.strip() for n in names if n and len(n.strip()) >= 2}, key=len, reverse=True)
    if not words:
        return None
    alts = "|".join(re.escape(w) for w in words)
    return re.compile(r"(?<!\w)(?:" + alts + r")(?:['’]?s)?(?!\w)", re.I)


def names_him(text: str, names: Sequence[str]) -> bool:
    """One of his names, as a whole word (any case; "Name's" and "Names" count)."""
    pattern = _names(tuple(names))
    return bool(pattern and pattern.search(text))


def epithet(text: str) -> bool:
    return bool(_EPITHET.search(text))


def hedged(text: str) -> bool:
    return bool(_HEDGE.search(text))


def honestly(text: str) -> bool:
    return bool(_HONESTLY.search(text))


def opener_stance(text: str) -> Literal["agree", "disagree"] | None:
    """The stance of the first agreeing or disagreeing word or phrase within the line's first
    four words, else None."""
    words = [w.strip(_EDGE) for w in text.casefold().replace("’", "'").split()[:OPENER_WORDS]]
    m = _STANCE.search(" ".join(w for w in words if w))
    if m is None:
        return None
    return "agree" if m.group("agree") is not None else "disagree"
