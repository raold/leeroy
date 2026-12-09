"""Speech restraint (human-likeness round 1): the detectors of the members' speech tells, each a
pure function over one line's text, and the restraint post-pass over a line she is about to send
([talk] restraint, Pipeline._style; `restrain`). The nightly speech panel counts the tells
(turing/speech_panel.py). The word lists are generic English.

The post-pass runs its steps in order, each skipped when it would leave the line no letter or digit,
so a line is never emptied; the pipeline never restrains a `plain` line (her brb or back). Steps:

- `record`, on game turns only (the channels the "What just happened" block is on): a kill or clear
  record she claims with no record among what she saw (Turn.facts, that block) loses its clause
  (`drop_unbacked_record`). Words that claim no record ("the fastest way to Dalaran", "for the
  record", "not a record"), a question ("can we beat our record?") or a goal ("let's try for a new
  record") and item links stay; Discord, DMs and voice are never touched.
- `absence`, on every channel (a false "just saw this" is false everywhere): a line that opens on
  excuses for having been away loses them (`drop_false_absence`) unless she was away (`late`: her
  reply's shape is LATE, or her prompt's late note said she is only now seeing his message, and
  she was asked to say so). An excuse with a place, an activity or a question after it ("just
  got back to dalaran, where are u") is a statement, never dropped. KEEP FAST (owner,
  2026-12-05): absence is claimed only when she really was away.

Logs carry the step's code only.

The detectors:

- an excuse for having been away, opening the line ("just saw this", "sorry just woke up");
- a stage direction in brackets, parentheses or stars ("[sighs]", "(whispering)", "*bites her
  lip*", one stage verb alone included), never an item link ("[Shadowmourne]"), an emoticon, a
  star inside a word ("f*ck", "2*3") or a one-word aside that is no stage verb ("(lol)");
- his name, and the epithets ("my king") members call him;
- hedges ("honestly", "i think"), and "honestly" alone;
- the stance a line opens with: agreeing or disagreeing."""
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, Literal, Sequence

log = logging.getLogger("leeroy_mind")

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


# -- the post-pass ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class RestraintCtx:
    """What a restraint step may know of the line: `private` a whisper or a DM; `to_him` the turn
    is his; `late` her reply shape is LATE or her prompt carried a late note (Turn.late_note: she
    was away, and told to say so); `facts` what just happened, as her block showed it
    (Turn.facts); `his_names` the names he goes by; `seed` a stable draw for steps that pick."""
    private: bool
    to_him: bool
    late: bool
    facts: tuple[str, ...]
    his_names: tuple[str, ...]
    seed: str
    # a game turn (awareness.card.GAME_CHANNELS, the block's channels): only there can a fact back
    # a claim, so the record step runs there only
    game: bool = False


# A claimed kill or clear record: "new record", "a server record", "broke the record", "record
# time", "fastest kill", "fastest one yet", "quickest clear", "personal best", "new pb", "pb on
# Heigan". Never a route ("the fastest way to Dalaran", "quickest route"), the idioms ("for the
# record", "off the record"), "a record of" or a bare "pb".
_CLAIM = re.compile(r"""
    \b(?:new|server|guild|world|realm|our|a)\s+(?:new\s+|server\s+|guild\s+|world\s+|kill\s+|clear\s+)?
        records?\b(?!\s+(?:of|for)\b)
  | \b(?:broke|beaten|set|smashed|crushed)\s+(?:the|our|a|that)\s+(?:\w+\s+)?records?\b
  | \brecord[-\s]+(?:time|kill|clear|run|pull|pace|speed)s?\b
  | \b(?:fastest|quickest)\b(?!\s+(?:way|ways|route|routes|path|road|to|mount|flight|flights|portal)\b)
        (?:\s+(?:\w+\s+)?(?:kill|clear|pull|run|one|time|attempt|try)s?\b
         |[^,;.!?\n]{0,30}?\b(?:yet|ever|so\s+far)\b)
  | \bpersonal\s+bests?\b
  | \bnew\s+(?:best|pb)\b
  | \bpbs?\s+(?:on|for|in)\b
""", re.I | re.X)
# A claim the clause denies: a negation up to three words before it ("not a record", "not our
# fastest kill")
_DENIED = re.compile(r"\b(?:not|no|never|nowhere|hardly|isn'?t|wasn'?t|ain'?t|aint|didn'?t|won'?t)\b"
                     r"(?:\s+\S+){0,3}\s*$", re.I)
# A clause that asks (Codex on #571: "can we beat our record? pull when ready" lost its question):
# it holds a question mark, or opens as a question ("can we", "is that", "did you")
_ASKED = re.compile(r"\?|^\W*(?:can|could|should|shall|will|would|do|does|did|is|are|was|were|have|has|am)"
                    r"\s+(?:we|you|u|ya|they|i|he|she|it|that|this|these|those|there|y'?all)\b", re.I)
# A clause about a record still to get, a goal or a plan ("let's try for a new record", "we might
# get a new record", "next time"): no claim that one was had
_GOAL = re.compile(r"\b(?:(?:try|trying|tried|go|going|aim|aiming|shoot|shooting)\s+for|beat|break|breaking"
                   r"|chase|chasing|gonna|going\s+to|let'?s|lets|wants?\s+to|wanna|could\s+get|might\s+get"
                   r"|may\s+get|next\s+time|before\s+the\s+record)\b", re.I)
# A fact that holds a record (episodes: "the fastest Heigan the Unclean kill yet (previous best 21 s)")
_BACKED = re.compile(r"\bfastest\b|\bprevious\s+best\b", re.I)
# An item link, raw ("|Hitem:...|h[Name]|h") or as shown ("[Name]"): never a claim, never split
_LINK = re.compile(r"\|H[^|\n]*\|h\[[^\]\n]*\]\|h|\[[^\]\n]*\]")
# A clause: its words, then the marks that end it (a full stop between two digits is a decimal)
_CLAUSE = re.compile(r"(?:[^,;.!?\n]|\.(?=\d))+(?:[,;!?\n]|\.(?!\d))*\s*|(?:[,;!?\n]|\.(?!\d))+\s*")
_SPOKEN = re.compile(r"[^\W_]")  # a letter or a digit, in any script


def _claims(clause: str) -> bool:
    """The clause (its links masked) asserts a record it does not deny: never a question nor a goal
    (_ASKED, _GOAL)."""
    if _ASKED.search(clause) or _GOAL.search(clause):
        return False
    return any(not _DENIED.search(clause[:m.start()]) for m in _CLAIM.finditer(clause))


def drop_unbacked_record(text: str, facts: Sequence[str]) -> str:
    """`text` without each clause that asserts a kill or clear record (_claims), when no
    fact holds one ("fastest" or "previous best"); the rest as written. Item links are read as
    opaque: their names claim nothing and their commas end no clause. A dropped clause's line break
    stays, so two lines never run into one. With such a fact, or nothing to drop, `text` itself."""
    if any(_BACKED.search(f) for f in facts):
        return text
    masked = _LINK.sub(lambda m: "x" * len(m.group(0)), text)  # same length: spans map back
    out: list[str] = []
    dropped = False
    for m in _CLAUSE.finditer(masked):
        if not _claims(m.group(0)):
            out.append(text[m.start():m.end()])
            continue
        dropped = True
        if "\n" in m.group(0):  # its line break stays, after the kept clause before it
            if out:
                out[-1] = out[-1].rstrip(" \t,;")
            if out and not out[-1].endswith("\n"):
                out.append("\n")
    if not dropped:
        return text
    return "".join(out).strip().strip(",;").strip()


# Where an absence claim's clause ends: its first mark (a full stop between two digits is a
# decimal, no mark) with the marks and spaces after it, or its line's end with the break
_ABSENCE_END = re.compile(r"(?:[,!?]|\.(?!\d))+\s*|[ \t]*\n\s*")
# Words an excuse may run on with and still be only the excuse: "just woke up to this", "just
# seeing these now", "just got home lol"
_CLAIM_TAIL = re.compile(r"(?:\s+(?:to\s+(?:this|these|(?:ur|your)\s+(?:msg|message)s?)|now|lol"
                         r"|lmao|haha)\b)*", re.I)


def _drop_leading_absence(text: str) -> str:
    """`text` without its leading excuse clause (drop_false_absence): the excuse, the words that
    are its own (_CLAIM_TAIL), then the marks or the line break that end it. `text` itself with
    no excuse at its start, or when any other word stands before that end ("just got back to
    dalaran", "i was out farming herbs", "just saw this what time do we start?": a place, an
    activity or a question, never dropped) or a question mark ends it."""
    m = ABSENCE_RE.match(text)
    if m is None:
        return text
    masked = _LINK.sub(lambda x: "x" * len(x.group(0)), text)  # same length: spans map back
    at = _CLAIM_TAIL.match(masked, m.end()).end()
    end = _ABSENCE_END.search(masked, at)
    if _SPOKEN.search(masked[at:len(masked) if end is None else end.start()]):
        return text
    if end is None:
        return ""
    return text if "?" in end.group(0) else text[end.end():]


def drop_false_absence(text: str) -> str:
    """`text` without the excuses for having been away it opens on (ABSENCE_RE): an excuse and
    the words that are its own ("to this", "now", "lol"), up to the ",", ".", "!" or line end
    right after them, with what ends it, and again while the line still opens on one ("just
    saw this, just woke up, yeah" keeps "yeah"); the rest as written. An excuse with any other
    word before that end, or a question mark ending it, is no claim to drop: a place, an
    activity or a question ("just got back to dalaran, where are u"), and the line stays as it
    is from there. Only leading excuses go: one after other words stays. A chain stops before
    the drop that would leave no letter or digit, so its last excuse stays; a line that is one
    excuse comes back empty (restrain then keeps it whole). Item links are words, read whole as
    in drop_unbacked_record. With no excuse at its start, `text` itself."""
    out = _drop_leading_absence(text)
    while ABSENCE_RE.match(out):
        nxt = _drop_leading_absence(out)
        if nxt == out or not _SPOKEN.search(nxt):  # left whole, or it would empty the line
            break
        out = nxt
    return out


# The steps in order, each (its code, the step): Tasks 15-21 add theirs
STEPS: tuple[tuple[str, Callable[[str, RestraintCtx], str]], ...] = (
    ("record", lambda text, ctx: drop_unbacked_record(text, ctx.facts) if ctx.game else text),
    ("absence", lambda text, ctx: text if ctx.late else drop_false_absence(text)),
)


def restrain(text: str, ctx: RestraintCtx) -> str:
    """The line after each step in STEPS; a step that would leave no letter or digit is skipped,
    so the line is never emptied. A step that changed the line is logged by its code alone."""
    for code, step in STEPS:
        out = step(text, ctx)
        if out != text and _SPOKEN.search(out):
            log.info("talk_restrained: step=%s", code)
            text = out
    return text
